import uasyncio as asyncio
import aioble
import bluetooth
import json
import time
from machine import SPI, Pin
from MFRC522 import MFRC522

DEVICE_NAME = "esp32_card_reader"
ADV_INTERVAL_US = 250_000
BLE_MTU = 517

ADD_MANUAL_2902_DESCRIPTOR = True

# Token-ul si tipul dispozitivului conform BLE_setup_2.md / esp_comms_protocol_5.md
AUTH_TOKEN = "er_secure_token_2026"
DEVICE_TYPE = "ESP32"

# Pinii pentru LED-uri pe aceeasi parte cu SPI (TX2=17, RX2=16, D4=4)
# Fiecare LED in serie cu o rezistenta de 220 ohm catre GND
LED_GREEN_PIN = 17   # TX2 - Succes / Sesiune activa
LED_YELLOW_PIN = 16  # RX2 - Duplicat
LED_RED_PIN = 4      # D4  - Orice eroare / Neautorizat / Timestamp invalid / Buffer plin

MAX_QUEUE_BYTES = 4096
TAG_DEBOUNCE_MS = 500
ACK_TIMEOUT_MS = 3000

# MicroPython epoch (2000-01-01) -> Unix epoch (1970-01-01), ajustat initial cu -2h (UTC+2)
UNIX_EPOCH_OFFSET = 946684800 - 7200
time_offset = UNIX_EPOCH_OFFSET

# UUID-uri Custom Transparent UART Service conform BLE_setup_2.md
_UART_SERVICE_UUID = bluetooth.UUID("0e262960-ebfc-4437-9142-ae016b51a917")
_UART_RX_CHAR_UUID = bluetooth.UUID("0e262961-ebfc-4437-9142-ae016b51a917")  # Laptop -> ESP32 (Write)
_UART_TX_CHAR_UUID = bluetooth.UUID("0e262962-ebfc-4437-9142-ae016b51a917")  # ESP32 -> Laptop (Notify)
_UART_TX_DESCRIPTOR_UUID = bluetooth.UUID("00002902-0000-1000-8000-00805f9b34fb")

ble_service = aioble.Service(_UART_SERVICE_UUID)
tx_characteristic = aioble.Characteristic(
    ble_service, _UART_TX_CHAR_UUID, read=True, notify=True
)
if ADD_MANUAL_2902_DESCRIPTOR:
    ble_descriptor = aioble.Descriptor(
        tx_characteristic, _UART_TX_DESCRIPTOR_UUID, write=True, read=True, initial=bytes(2)
    )
rx_characteristic = aioble.Characteristic(
    ble_service, _UART_RX_CHAR_UUID, write=True, write_no_response=True
)
aioble.register_services(ble_service)

# Configuram MTU (517, fallback 256) si buffer RX mare (1024 octeti, append=True)
_ble = bluetooth.BLE()
try:
    _ble.config(mtu=BLE_MTU)
except Exception:
    try:
        _ble.config(mtu=256)
    except Exception:
        pass

try:
    if getattr(rx_characteristic, "_value_handle", None) is not None:
        _ble.gatts_set_buffer(rx_characteristic._value_handle, 1024, True)
except Exception as e:
    print(f"[BLE INIT] Info buffer: {e}")

# Initializare pini LED
led_green = Pin(LED_GREEN_PIN, Pin.OUT, value=0)
led_yellow = Pin(LED_YELLOW_PIN, Pin.OUT, value=0)
led_red = Pin(LED_RED_PIN, Pin.OUT, value=0)
_led_task = None

active_connection = None
is_authenticated = False
is_unauthorized = False
queue_full = False
flush_blocked = False

# Stare in RAM (Zero PII: doar mapare CARD_UID -> student_serial, fara attendances online)
current_session_id = None
last_session_id = None
active_session_info = None
roster = {}  # {"CARD_UID_UPPER": "student_serial"}

announce_event = asyncio.Event()
auth_event = asyncio.Event()
scan_ack_event = asyncio.Event()
flush_ack_event = asyncio.Event()
disconnect_ack_event = asyncio.Event()

last_scan_ack = None
last_flush_ack = None


def _all_leds_off():
    led_green.off()
    led_yellow.off()
    led_red.off()


def _restore_persistent_led():
    """Pastreaza LED-ul rosu aprins daca dispozitivul este neautorizat sau bufferul e plin."""
    _all_leds_off()
    if is_unauthorized or queue_full:
        led_red.on()


async def _run_led_pattern(kind: str):
    try:
        _all_leds_off()
        if kind == "success":
            led_green.on()
            await asyncio.sleep_ms(500)
        elif kind == "ready":
            for _ in range(2):
                led_green.on()
                await asyncio.sleep_ms(140)
                led_green.off()
                await asyncio.sleep_ms(110)
        elif kind == "duplicate":
            for _ in range(2):
                led_yellow.on()
                await asyncio.sleep_ms(160)
                led_yellow.off()
                await asyncio.sleep_ms(120)
        elif kind == "error":
            led_red.on()
            await asyncio.sleep_ms(500)
        elif kind == "error_solid":
            led_red.on()
            return
        _restore_persistent_led()
    except asyncio.CancelledError:
        pass


def signal_led(kind: str):
    """Declanseaza feedback vizual non-blocking pe cele 3 LED-uri."""
    global _led_task
    if _led_task is not None:
        try:
            _led_task.cancel()
        except Exception:
            pass
    _led_task = asyncio.create_task(_run_led_pattern(kind))


def get_unix_timestamp() -> int:
    return int(time.time() + time_offset)


class OfflineScanBuffer:
    """
    Buffer FIFO compact pentru scanari offline (Sectiunile 1.1 & 3.3).
    Deduplica local strict fata de intrarile din buffer si trimite un singur BUFFER_FLUSH.
    """
    def __init__(self, max_bytes=4096):
        self.max_bytes = max_bytes
        self._items = []
        self.current_bytes = 0

    def is_empty(self):
        return len(self._items) == 0

    def contains(self, rfid: str, student_serial: str) -> bool:
        for item, _ in self._items:
            if item["rfid"] == rfid or (student_serial and item["student_serial"] == student_serial):
                return True
        return False

    def put(self, rfid: str, student_serial: str, scan_time: int, session_id) -> bool:
        entry = {
            "rfid": rfid,
            "student_serial": student_serial,
            "scan_time": scan_time,
            "session_id": session_id,
        }
        pkt_len = len(json.dumps([student_serial, scan_time]).encode("utf-8")) + 2
        if self.current_bytes + pkt_len > self.max_bytes:
            return False
        self._items.append((entry, pkt_len))
        self.current_bytes += pkt_len
        return True

    def build_flush_batch(self, fallback_session_id):
        if self.is_empty():
            return None, []
        target_sid = fallback_session_id
        for item, _ in self._items:
            if item.get("session_id"):
                target_sid = item["session_id"]
                break
        scans = [[item["student_serial"], item["scan_time"]] for item, _ in self._items]
        return target_sid, scans

    def clear(self):
        self._items = []
        self.current_bytes = 0


async def send_json(payload: dict) -> bool:
    global active_connection
    if active_connection is None or not active_connection.is_connected():
        return False

    raw = (json.dumps(payload) + "\n").encode("utf-8")
    max_chunk = max(20, (getattr(active_connection, "mtu", 23) or 23) - 3)
    if max_chunk > 500:
        max_chunk = 500

    try:
        if len(raw) <= max_chunk:
            tx_characteristic.notify(active_connection, raw)
        else:
            for i in range(0, len(raw), max_chunk):
                if active_connection is None or not active_connection.is_connected():
                    return False
                tx_characteristic.notify(active_connection, raw[i : i + max_chunk])
                await asyncio.sleep_ms(15)
        return True
    except ValueError:
        for i in range(0, len(raw), 20):
            if active_connection is None or not active_connection.is_connected():
                return False
            tx_characteristic.notify(active_connection, raw[i : i + 20])
            await asyncio.sleep_ms(20)
        return True
    except Exception as e:
        print(f"[BLE TX] Eroare notify: {e}")
        return False


async def request_disconnect(timeout_ms: int = 1500) -> bool:
    """Sectiunea 3.4: Deconectare gratioasa cu handshake DISCONNECT -> DISCONNECT_ACK."""
    global active_connection
    if active_connection is None or not active_connection.is_connected():
        return False

    disconnect_ack_event.clear()
    sent = await send_json({"action": "DISCONNECT"})
    if not sent:
        return False

    try:
        await asyncio.wait_for_ms(disconnect_ack_event.wait(), timeout_ms)
        await asyncio.sleep_ms(100)
    except asyncio.TimeoutError:
        print("[BLE] Timeout asteptare DISCONNECT_ACK. Se inchide conexiunea...")

    try:
        await active_connection.disconnect()
    except Exception:
        pass
    return True


def provision_session(session_data):
    """Incarca active_session (dict sau None) din CONN_ACK / START_SESSION in RAM."""
    global current_session_id, last_session_id, active_session_info, roster, flush_blocked

    if not session_data:
        current_session_id = None
        active_session_info = None
        print("[SESSION] active_session este null -> Idle Mode (asteapta START_SESSION).")
        return

    sid = session_data.get("session_id")
    if sid:
        current_session_id = sid
        last_session_id = sid
        flush_blocked = False

    active_session_info = {
        "session_id": current_session_id,
        "display_title": session_data.get("display_title", ""),
        "scheduled_end": session_data.get("scheduled_end", 0),
    }

    if "roster" in session_data and isinstance(session_data["roster"], list):
        roster = {
            str(item["rfid"]).upper(): str(item["serial"])
            for item in session_data["roster"]
            if isinstance(item, dict) and "rfid" in item and "serial" in item
        }

    print(
        f"[SESSION] Sesiune activa: {current_session_id} "
        f"('{active_session_info['display_title']}') | "
        f"Roster: {len(roster)} carduri (Zero PII)"
    )


async def handle_incoming_json(msg: dict):
    global is_authenticated, is_unauthorized, current_session_id, last_session_id
    global active_session_info, roster, last_scan_ack, last_flush_ack, time_offset, flush_blocked

    action = msg.get("action")
    status = msg.get("status")
    reason = msg.get("reason")
    print(f"[BLE JSON RX] Action={action} | Status={status}" + (f" | Reason={reason}" if reason else ""))

    if "server_time" in msg and isinstance(msg["server_time"], int):
        time_offset = msg["server_time"] - time.time()

    # 0. LAPTOP_ANNOUNCE (semnaleaza ca operatorul a dat +Connect si laptopul a facut subscribe)
    if action == "LAPTOP_ANNOUNCE":
        laptop_name = msg.get("laptop_name", "Unknown")
        room = msg.get("room", "Unknown")
        print(f"[BLE] LAPTOP_ANNOUNCE primit: {laptop_name} (Sala {room})")
        announce_event.set()

    # 1. Sectiunea 3.1: CONN_ACK (in versiunea noua active_session este mereu null la conectare)
    elif action == "CONN_ACK":
        if status == "AUTHENTICATED":
            is_authenticated = True
            is_unauthorized = False
            flush_blocked = False
            provision_session(msg.get("active_session"))
            auth_event.set()
            signal_led("ready")
            print("[AUTH] CONN_ACK primit si validat! ESP32 in Idle Mode pana la START_SESSION.")
        else:
            is_authenticated = False
            is_unauthorized = True
            auth_event.set()
            signal_led("error_solid")
            err_detail = reason or msg.get("message") or status
            print(f"[AUTH] Conexiune respinsa ({err_detail})! LED Rosu aprins.")

    # Suport bidirectional daca PC-ul trimite CONN_REQ
    elif action == "CONN_REQ":
        if msg.get("token") == AUTH_TOKEN:
            is_authenticated = True
            is_unauthorized = False
            if "active_session" in msg:
                provision_session(msg.get("active_session"))
            auth_event.set()
            signal_led("ready")
            await send_json({
                "action": "CONN_ACK",
                "status": "AUTHENTICATED",
                "token": AUTH_TOKEN,
                "device_type": DEVICE_TYPE,
                "active_session": active_session_info,
            })
        else:
            is_authenticated = False
            signal_led("error_solid")
            await send_json({"action": "CONN_ACK", "status": "ERROR", "message": "UNAUTHORIZED"})

    # 2. Sectiunea 4.1: START_SESSION (provisioning explicit din Bind ESP / Manage ESPs)
    elif action == "START_SESSION":
        is_authenticated = True
        is_unauthorized = False
        provision_session(msg)
        auth_event.set()
        signal_led("ready")

    # 3. Sectiunea 4.2: END_SESSION (Unbind Session, Unbind ESP, expirare sau inchidere)
    elif action == "END_SESSION":
        ended_sid = msg.get("session_id")
        if ended_sid:
            last_session_id = ended_sid
        current_session_id = None
        active_session_info = None
        _restore_persistent_led()
        print(f"[SESSION] Sesiune inchisa / unbound ({ended_sid}). Idle Mode.")

    # 4. Sectiunea 3.2: SCAN_ACK -> Feedback fizic + auto-calibrare ceas din scan_time al serverului
    elif action == "SCAN_ACK":
        last_scan_ack = msg
        server_ts = msg.get("scan_time")
        if isinstance(server_ts, int) and server_ts > 1_600_000_000:
            time_offset = server_ts - time.time()

        if status == "SUCCESS":
            signal_led("success")
            print(
                f"[SCAN_ACK] SUCCESS (LED Verde) | Serial: {msg.get('student_serial')} "
                f"| Attendance ID: {msg.get('attendance_id', '')}"
            )
        elif status == "ERROR":
            if reason == "DUPLICATE":
                signal_led("duplicate")
                print(f"[SCAN_ACK] DUPLICATE (LED Galben) | Serial: {msg.get('student_serial')}")
            elif reason == "Invalid timestamp":
                signal_led("error")
                print(f"[SCAN_ACK] Invalid timestamp (LED Rosu) | {msg.get('message', '')}")
            else:
                signal_led("error")
                print(f"[SCAN_ACK] ERROR: {reason or 'ERROR'} (LED Rosu) | {msg.get('message', '')}")
        scan_ack_event.set()

    # 5. Sectiunea 3.3: BUFFER_FLUSH_ACK (inclusiv INVALID_TIMESTAMP)
    elif action == "BUFFER_FLUSH_ACK":
        last_flush_ack = msg
        if status == "SUCCESS":
            signal_led("success")
            print(
                f"[BUFFER_FLUSH_ACK] SUCCESS (LED Verde) | "
                f"Procesate: {msg.get('processed_count', 0)}, "
                f"Acceptate: {msg.get('accepted_count', 0)}, "
                f"Duplicate: {msg.get('duplicate_count', 0)}, "
                f"Respinse: {msg.get('rejected_count', 0)}"
            )
        else:
            signal_led("error")
            print(
                f"[BUFFER_FLUSH_ACK] ERROR (LED Rosu) | Reason: {reason} | "
                f"Acceptate: {msg.get('accepted_count', 0)}, "
                f"Respinse: {msg.get('rejected_count', 0)} | {msg.get('message', '')}"
            )
        flush_ack_event.set()

    # 6. Sectiunea 3.4: DISCONNECT_ACK
    elif action == "DISCONNECT_ACK":
        print(f"[BLE] DISCONNECT_ACK primit (status={status}).")
        disconnect_ack_event.set()

    # 7. Sectiunea 4.3: STUDENT_UPDATED (upsert incremental RFID-uri)
    elif action == "STUDENT_UPDATED":
        serial = msg.get("student_serial")
        rfids = msg.get("rfids")
        if serial is not None and isinstance(rfids, list):
            serial_str = str(serial)
            roster = {k: v for k, v in roster.items() if v != serial_str}
            for card_uid in rfids:
                if card_uid:
                    roster[str(card_uid).upper()] = serial_str
            print(
                f"[SYNC] STUDENT_UPDATED: serial={serial_str} -> {len(rfids)} card(uri) "
                f"| Total roster: {len(roster)}"
            )

    # 8. Sectiunea 4.4: STUDENT_DELETED (stergere incremental student sau soft-erase)
    elif action == "STUDENT_DELETED":
        serial = msg.get("student_serial")
        if serial is not None:
            serial_str = str(serial)
            before = len(roster)
            roster = {k: v for k, v in roster.items() if v != serial_str}
            removed = before - len(roster)
            print(
                f"[SYNC] STUDENT_DELETED: serial={serial_str} -> {removed} card(uri) sterse "
                f"| Total roster: {len(roster)}"
            )

    # 9. Sectiunea 2.3: Eroare globala de protocol (fara action)
    elif action is None and status == "ERROR":
        signal_led("error")
        print(f"[PROTOCOL ERROR] Reason={reason} | {msg.get('message', '')}")


def extract_json_objects(buf: bytearray):
    """
    Extrage toate obiectele JSON complete '{...}' din buffer si returneaza
    (lista_obiecte_json, bufferul_ramas) fara a folosi 'del' pe bytearray.
    """
    objects = []
    while True:
        start = buf.find(b"{")
        if start == -1:
            buf = bytearray()
            break
        if start > 0:
            buf = buf[start:]

        depth = 0
        in_str = False
        esc = False
        end_idx = -1

        for i in range(len(buf)):
            b = buf[i]
            if esc:
                esc = False
                continue
            if b == 0x5C:  # '\\'
                esc = True
                continue
            if b == 0x22:  # '"'
                in_str = not in_str
                continue
            if not in_str:
                if b == 0x7B:  # '{'
                    depth += 1
                elif b == 0x7D:  # '}'
                    depth -= 1
                    if depth == 0:
                        end_idx = i
                        break

        if end_idx != -1:
            raw_obj = bytes(buf[: end_idx + 1])
            buf = buf[end_idx + 1 :]
            objects.append(raw_obj)
        else:
            break

    return objects, buf


async def ble_rx_task():
    """Citeste din bufferul RX doar atunci cand Laptopul a scris efectiv date."""
    global active_connection
    rx_buf = bytearray()

    while True:
        if active_connection is None or not active_connection.is_connected():
            rx_buf = bytearray()
            await asyncio.sleep_ms(100)
            continue

        try:
            await rx_characteristic.written(timeout_ms=500)
            while True:
                chunk = rx_characteristic.read()
                if not chunk:
                    break
                rx_buf.extend(chunk)
                await asyncio.sleep_ms(5)

            json_list, rx_buf = extract_json_objects(rx_buf)
            for raw_json in json_list:
                try:
                    msg = json.loads(raw_json.decode("utf-8").strip())
                    await handle_incoming_json(msg)
                except Exception as e:
                    print(f"[BLE RX] Eroare JSON ({e}): {raw_json}")

        except asyncio.TimeoutError:
            pass
        except Exception as e:
            print(f"[BLE RX] Eroare citire: {e}")
            await asyncio.sleep_ms(100)


async def ble_connection_task():
    global active_connection, is_authenticated, is_unauthorized, flush_blocked

    conn_req_payload = {
        "action": "CONN_REQ",
        "device_type": DEVICE_TYPE,
        "device_id": DEVICE_NAME,
        "token": AUTH_TOKEN,
    }

    while True:
        try:
            print(f"[BLE] Advertising activ ca '{DEVICE_NAME}' (UUID custom, fara manufacturer data)...")
            async with await aioble.advertise(
                ADV_INTERVAL_US,
                name=DEVICE_NAME,
                services=[_UART_SERVICE_UUID],
            ) as connection:
                active_connection = connection
                is_authenticated = False
                is_unauthorized = False
                flush_blocked = False
                announce_event.clear()
                auth_event.clear()

                print("[BLE] Laptop conectat! Asteptare LAPTOP_ANNOUNCE / subscribe...")

                # Asteptam LAPTOP_ANNOUNCE sau cel mult 1.2s pentru finalizarea GATT discovery
                try:
                    await asyncio.wait_for_ms(announce_event.wait(), 1200)
                except asyncio.TimeoutError:
                    pass

                while connection.is_connected() and not is_authenticated and not is_unauthorized:
                    sent = await send_json(conn_req_payload)
                    if sent:
                        print("[AUTH] CONN_REQ trimis -> se asteapta CONN_ACK...")
                    for _ in range(20):
                        if is_authenticated or is_unauthorized or not connection.is_connected():
                            break
                        await asyncio.sleep_ms(100)

                await connection.disconnected(timeout_ms=None)
                print("[BLE] Laptop deconectat. Trecere in mod offline autonom.")

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[BLE] Eroare conexiune: {e}")
            await asyncio.sleep_ms(500)
        finally:
            active_connection = None
            is_authenticated = False
            is_unauthorized = False
            announce_event.clear()
            auth_event.clear()
            _restore_persistent_led()
            await asyncio.sleep_ms(100)


async def flush_offline_buffer(offline_buf: OfflineScanBuffer):
    """Trimite intregul buffer offline intr-un singur pachet BUFFER_FLUSH (Sectiunea 3.3)."""
    global queue_full, last_flush_ack, flush_blocked

    if offline_buf.is_empty():
        return

    target_sid, scans = offline_buf.build_flush_batch(current_session_id or last_session_id)
    if not scans:
        return

    flush_packet = {
        "action": "BUFFER_FLUSH",
        "session_id": target_sid,
        "source": DEVICE_TYPE,
        "scans": scans,
    }

    last_flush_ack = None
    flush_ack_event.clear()
    print(f"[BUFFER_FLUSH] Trimitere lot de {len(scans)} scanari offline pentru sesiunea {target_sid}...")
    sent = await send_json(flush_packet)
    if not sent:
        return

    try:
        await asyncio.wait_for_ms(flush_ack_event.wait(), ACK_TIMEOUT_MS)
        status = last_flush_ack.get("status") if last_flush_ack else None
        reason = last_flush_ack.get("reason") if last_flush_ack else "UNKNOWN"

        if status == "SUCCESS":
            offline_buf.clear()
            queue_full = False
            flush_blocked = False
            print("[BUFFER_FLUSH] Buffer offline golit cu succes.")
        elif reason == "INVALID_TIMESTAMP":
            # Scanarile valide din lot au fost deja salvate pe server; golim bufferul ca sa evitam bucla infinita
            offline_buf.clear()
            queue_full = False
            flush_blocked = False
            print("[BUFFER_FLUSH] Lot procesat cu eroare INVALID_TIMESTAMP. Buffer golit.")
        elif reason in ("NO_ACTIVE_SESSION", "MALFORMED_PAYLOAD"):
            # Oprim reincercarile pana la urmatorul START_SESSION / reconectare
            flush_blocked = True
            print(f"[BUFFER_FLUSH] Respins ({reason}). Se asteapta o sesiune valida.")
        else:
            print(f"[BUFFER_FLUSH] Respins de server ({reason}). Bufferul ramane pastrat.")
    except asyncio.TimeoutError:
        signal_led("error")
        print("[BUFFER_FLUSH] Timeout asteptare BUFFER_FLUSH_ACK. Se va reincerca.")


async def rfid_and_queue_task(reader: MFRC522, offline_buf: OfflineScanBuffer):
    global active_connection, is_authenticated, is_unauthorized, queue_full
    global current_session_id, last_session_id, roster, last_scan_ack, flush_blocked

    last_tag = None
    last_tag_time = 0
    last_flush_try_ms = 0

    while True:
        # Punem pe pauza SPI-ul in timpul handshake-ului BLE (conectat, dar inca neautentificat)
        if active_connection is not None and active_connection.is_connected() and not is_authenticated and not is_unauthorized:
            await asyncio.sleep_ms(200)
            continue

        is_online = active_connection is not None and active_connection.is_connected() and is_authenticated

        # 1. La reconectare / autentificare, trimitem bufferul offline printr-un singur BUFFER_FLUSH
        if is_online and not offline_buf.is_empty() and not flush_blocked:
            now_ms = time.ticks_ms()
            if time.ticks_diff(now_ms, last_flush_try_ms) > 3000:
                last_flush_try_ms = now_ms
                await flush_offline_buffer(offline_buf)

        # 2. Citire card RFID-RC522
        raw_uid = reader.read_uid()
        if raw_uid:
            rfid_str = raw_uid.decode("ascii").strip().upper()
            now_ms = time.ticks_ms()

            if (
                TAG_DEBOUNCE_MS == 0
                or rfid_str != last_tag
                or time.ticks_diff(now_ms, last_tag_time) > TAG_DEBOUNCE_MS
            ):
                last_tag = rfid_str
                last_tag_time = now_ms
                scan_ts = get_unix_timestamp()
                student_serial = roster.get(rfid_str)

                if is_online:
                    # MOD ONLINE: trimitem current_session_id (None daca ESP-ul este in Idle Mode)
                    scan_packet = {
                        "action": "SCAN",
                        "session_id": current_session_id,
                        "rfid": rfid_str,
                        "scan_time": scan_ts,
                        "source": DEVICE_TYPE,
                    }
                    if student_serial is not None:
                        scan_packet["student_serial"] = student_serial

                    last_scan_ack = None
                    scan_ack_event.clear()
                    sent = await send_json(scan_packet)

                    if sent:
                        try:
                            await asyncio.wait_for_ms(scan_ack_event.wait(), ACK_TIMEOUT_MS)
                        except asyncio.TimeoutError:
                            print("[BLE ACK] Timeout SCAN_ACK! Fallback offline...")
                            if current_session_id and student_serial and not offline_buf.contains(rfid_str, student_serial):
                                if offline_buf.put(rfid_str, student_serial, scan_ts, current_session_id):
                                    signal_led("success")
                                else:
                                    queue_full = True
                                    signal_led("error_solid")
                            else:
                                signal_led("error")
                    else:
                        if current_session_id and student_serial and not offline_buf.contains(rfid_str, student_serial):
                            if offline_buf.put(rfid_str, student_serial, scan_ts, current_session_id):
                                signal_led("success")
                            else:
                                queue_full = True
                                signal_led("error_solid")
                        else:
                            signal_led("error")
                else:
                    # MOD OFFLINE: validare sesiune activa + roster + deduplicare strict in buffer
                    if not current_session_id:
                        signal_led("error")
                        print(f"[RFID OFFLINE] NO_ACTIVE_SESSION (LED Rosu): {rfid_str}")
                    elif student_serial is None:
                        signal_led("error")
                        print(f"[RFID OFFLINE] UNREGISTERED (LED Rosu): {rfid_str}")
                    elif offline_buf.contains(rfid_str, student_serial):
                        signal_led("duplicate")
                        print(f"[RFID OFFLINE] DUPLICATE in buffer (LED Galben): {student_serial} ({rfid_str})")
                    else:
                        stored = offline_buf.put(
                            rfid_str,
                            student_serial,
                            scan_ts,
                            current_session_id,
                        )
                        if stored:
                            signal_led("success")
                            print(f"[RFID OFFLINE] Buffered (LED Verde): serial={student_serial}, t={scan_ts}")
                        else:
                            queue_full = True
                            signal_led("error_solid")
                            print("[RFID OFFLINE] Buffer plin! LED Rosu aprins permanent.")

        await asyncio.sleep_ms(120)


async def main():
    # Self-test scurt la pornire pentru cele 3 LED-uri (Verde -> Galben -> Rosu)
    for led in (led_green, led_yellow, led_red):
        led.on()
        await asyncio.sleep_ms(150)
        led.off()

    spi = SPI(2, baudrate=1_000_000, sck=Pin(18), mosi=Pin(23), miso=Pin(19))
    reader = MFRC522(spi, cs=Pin(5), rst=Pin(22))
    offline_buf = OfflineScanBuffer(max_bytes=MAX_QUEUE_BYTES)

    ver = reader.get_version()
    print(f"[SYSTEM] RC522 VersionReg: 0x{ver:02X} | UTC Timestamp: {get_unix_timestamp()}")

    try:
        await asyncio.gather(
            ble_connection_task(),
            ble_rx_task(),
            rfid_and_queue_task(reader, offline_buf),
        )
    except KeyboardInterrupt:
        await request_disconnect()
        raise


asyncio.run(main())