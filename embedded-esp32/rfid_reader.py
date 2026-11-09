import uasyncio as asyncio
import aioble
import bluetooth
from machine import UART, Pin
import time
import json

DEVICE_NAME = "esp32_card_reader"
ADV_INTERVAL_US = 250_000 

# Pinii UART2 pentru RDM630 (9600 bps, 8N1)
# Atentie: TX-ul de 5V de la RDM630 trebuie trecut prin divizor rezistiv (3.3V) in GPIO 16!
UART_ID = 2

UART_RX_PIN = 16
UART_TX_PIN = 17
UART_BAUD = 9600

QUEUE_FULL_PIN = 18
MACHINA_STARTED_PIN = 19

MAX_QUEUE_BYTES = 2048

# Debounce optional (in ms) pentru a nu umple coada cu acelasi card tinut lipit de antena.
# Seteaza la 0 daca vrei sa stochezi absolut fiecare cadru brut emis la ~70ms.
TAG_DEBOUNCE_MS = 500

# UUID-uri standard Nordic UART Service (usor de citit de pe laptop cu Bleak / nRF Connect)
_UART_SERVICE_UUID = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
_UART_TX_CHAR_UUID = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E")  # ESP32 -> Laptop (Notify)

ble_service = aioble.Service(_UART_SERVICE_UUID)
tx_characteristic = aioble.Characteristic(
    ble_service, _UART_TX_CHAR_UUID, read=True, notify=True
)
aioble.register_services(ble_service)

active_connection = None
queue_full = False


class ByteBoundQueue:
    def __init__(self, max_bytes=1024):
        self.max_bytes = max_bytes
        self._items = []
        self.current_bytes = 0

    def is_empty(self):
        return len(self._items) == 0

    def put(self, packet: bytes) -> bool:
        pkt_len = len(packet)
        if self.current_bytes + pkt_len > self.max_bytes:
            return False

        self._items.append(packet)
        self.current_bytes += pkt_len
        return True

    def peek(self):
        if not self.is_empty():
            return self._items[0]
        return None

    def get(self):
        if not self.is_empty():
            pkt = self._items.pop(0)
            self.current_bytes -= len(pkt)
            return pkt
        return None



def verify_rdm630_frame(frame: bytes):
    """
    Valideaza un cadru de 14 octeti de la RDM630:
    [0x02] + [10 octeti ASCII HEX Date] + [2 octeti ASCII HEX Checksum] + [0x03]
    Returneaza ID-ul cardului (bytes, 10 caractere + newline) daca e valid, altfel None.
    """
    if len(frame) != 14 or frame[0] != 0x02 or frame[13] != 0x03:
        return None

    try:
        data_ascii = frame[1:11].decode("ascii")
        chk_ascii = frame[11:13].decode("ascii")

        xor_calc = 0
        for i in range(0, 10, 2):
            xor_calc ^= int(data_ascii[i : i + 2], 16)

        xor_expected = int(chk_ascii, 16)
        if xor_calc == xor_expected:
            return (data_ascii + "\n").encode("ascii")
        else:
            print("[UART] Eroare checksum XOR RDM630!")
            return None
    except (ValueError, UnicodeError):
        return None


async def ble_connection_task():
    global active_connection

    while True:
        try:
            async with await aioble.advertise(
                ADV_INTERVAL_US,
                name=DEVICE_NAME,
                services=[_UART_SERVICE_UUID],
            ) as connection:
                active_connection = connection
                
                active_connection.exchange_mtu(256)
                
                packet = {
                        "action":"CONN_REQ",
                        "device_type":"ESP32",
                        "token":"er_secure_token_2026"
                    }
                
                time.sleep(5)
                payload = json.dumps(packet).encode('utf-8')
                
                tx_characteristic.notify(active_connection, payload)
                
                print("Bagami o")

                await connection.disconnected(timeout_ms=None)

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[BLE] Eroare conexiune: {e}")
        finally:
            active_connection = None
            await asyncio.sleep_ms(100)


async def rfid_and_queue_task(uart: UART, queue: ByteBoundQueue, queue_full_pin: Pin):
    global active_connection

    rx_buffer = bytearray()
    last_tag = None
    last_tag_time = 0

    while True:
        while uart.any():
            byte = uart.read(1)
            if not byte:
                break
            b = byte[0]

            if b == 0x02:  # STX (Start of Frame) - resetam bufferul de cadru
                rx_buffer = bytearray([0x02])
            elif len(rx_buffer) > 0:
                rx_buffer.append(b)

                if len(rx_buffer) == 14:
                    if b == 0x03:  # ETX (End of Frame)
                        valid_packet = verify_rdm630_frame(rx_buffer)
                        if valid_packet:
                            now = time.ticks_ms()
                            # Verificare debounce pentru a nu duplica instantaneu acelasi tag
                            if (
                                TAG_DEBOUNCE_MS == 0
                                or valid_packet != last_tag
                                or time.ticks_diff(now, last_tag_time) > TAG_DEBOUNCE_MS
                            ):
                                last_tag = valid_packet
                                last_tag_time = now
                                print(f"[RFID] Card detectat: {valid_packet.decode().strip()}")
                                if not queue.put(valid_packet) and queue_full is False:
                                    queue_full_pin.on()
                                    queue_full = True 

                    rx_buffer = bytearray()

        if active_connection is not None and active_connection.is_connected():
            while not queue.is_empty() and active_connection is not None and active_connection.is_connected():
                packet = queue.peek()
                try:
                    tx_characteristic.notify(active_connection, packet)
                    queue.get()

                    if queue_full:
                        queue_full = False
                        queue_full_pin.off()
                    await asyncio.sleep_ms(25)
                except Exception as e:
                    print(f"[BLE TX] Trimitere intrerupta ({e}). Pachetul ramane in coada.")
                    break

        await asyncio.sleep_ms(20)


async def main():
    uart = UART(UART_ID, baudrate=UART_BAUD, bits=8, parity=None, stop=1, rx=UART_RX_PIN, tx=UART_TX_PIN)
    rfid_queue = ByteBoundQueue(max_bytes=MAX_QUEUE_BYTES)

    led_working, led_queue_full = Pin(MACHINA_STARTED_PIN, Pin.OUT), Pin(QUEUE_FULL_PIN, Pin.OUT)

    led_working.on()

    print("[SYSTEM] Pornire task-uri ESP32 RFID Reader (125 kHz)...")
    await asyncio.gather(
        ble_connection_task(),
        rfid_and_queue_task(uart, rfid_queue, led_queue_full),
    )

try:
    asyncio.run(main())
except Exception:
    print(":(((")

