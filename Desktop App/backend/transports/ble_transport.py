"""Bluetooth Low Energy (BLE) GATT Manager for Multi-Device Wireless Communication.

Provides concurrent, multi-point communication with ESP32 RFID readers and Smartphones
using native Windows/cross-platform BLE (via bleak) without virtual COM ports or kernel locks.
"""

import asyncio
import json
import logging
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

try:
    from bleak import BleakClient, BleakScanner
    from bleak.exc import BleakError
    BLEAK_AVAILABLE = True
except ImportError:
    BLEAK_AVAILABLE = False
    BleakClient = None
    BleakScanner = None
    BleakError = Exception

from backend.core.config import (
    COMMS_CHAR_RX_UUID,
    COMMS_CHAR_TX_UUID,
    COMMS_UUID,
    DEFAULT_BLE_DEV_CHAR_UUID,
    DEFAULT_BLE_DEV_SERVICE_UUID,
    DEFAULT_ROOM,
    LAPTOP_NAME,
    PHONE_BLE_MANUFACTURER_ID,
    PHONE_BLE_MARKER_BYTES,
)
from backend.core.events import DeviceConnectionEvent, EspDiscoveryUpdatedEvent, EventBus
from backend.core.time_utils import get_current_epoch
from backend.transports.dispatcher import ActionDispatcher

logger = logging.getLogger(__name__)


def normalize_ble_uuid(raw_uuid: str, default_fallback: str = DEFAULT_BLE_DEV_SERVICE_UUID) -> str:
    """Validates and normalizes UUID string; falls back to default UUID if placeholder."""
    val = (raw_uuid or "").strip().lower()
    if not val or "<" in val or "uuid_here" in val:
        logger.info(
            f"[BLEManager] Placeholder UUID detected ('{raw_uuid}'). "
            f"Using standard development BLE UUID: {default_fallback}"
        )
        return default_fallback
    try:
        return str(uuid.UUID(val))
    except (ValueError, TypeError):
        logger.warning(
            f"[BLEManager] Invalid UUID format in config: '{raw_uuid}'. "
            f"Falling back to default: {default_fallback}"
        )
        return default_fallback


@dataclass
class BleDeviceContext:
    """Tracks state and characteristics for an authenticated BLE connection."""
    client: Any
    address: str
    port_label: str
    device_type: Optional[str] = None
    device_id: Optional[str] = None
    device_name: Optional[str] = None
    is_authenticated: bool = False
    assigned_session_id: Optional[str] = None
    assigned_session_title: Optional[str] = None
    assigned_session_end: Optional[int] = None
    buffer: str = ""
    rx_char: Optional[str] = None
    tx_char: Optional[str] = None
    auto_sync_enabled: bool = False
    write_response: bool = True
    consecutive_write_failures: int = 0
    write_lock: Optional[asyncio.Lock] = field(default=None, repr=False)


class BLEManager:
    """
    Coordinates asynchronous Bluetooth Low Energy connections to multiple devices.
    Dispatches inbound scans and synchronizations to ActionDispatcher and publishes
    connection events onto EventBus for dynamic UI rendering.
    """

    def __init__(
        self,
        dispatcher: ActionDispatcher,
        event_bus: EventBus,
        service_uuid: Optional[str] = None,
        char_rx_uuid: Optional[str] = None,
        char_tx_uuid: Optional[str] = None,
        scan_interval: float = 3.0,
        write_response: bool = True,
        laptop_name: Optional[str] = None,
        current_room: Optional[str] = None,
    ):
        self.dispatcher = dispatcher
        self.event_bus = event_bus
        self.service_uuid = normalize_ble_uuid(service_uuid or COMMS_UUID, DEFAULT_BLE_DEV_SERVICE_UUID)
        self.char_rx_uuid = normalize_ble_uuid(char_rx_uuid or COMMS_CHAR_RX_UUID, DEFAULT_BLE_DEV_CHAR_UUID)
        self.char_tx_uuid = normalize_ble_uuid(char_tx_uuid or COMMS_CHAR_TX_UUID, DEFAULT_BLE_DEV_CHAR_UUID)
        self.scan_interval = scan_interval
        self.write_response = write_response

        # Enable debug logging for bleak BLE internals
        logging.getLogger("bleak").setLevel(logging.DEBUG)

        self.devices: Dict[str, BleDeviceContext] = {}
        self._connecting: set = set()
        self._active_connect_tasks: Dict[str, asyncio.Task] = {}
        self.disconnected_cooldown: Dict[str, float] = {}

        # Unified 'Ready to connect' discovery registry
        self.discovered_devices: Dict[str, Dict[str, Any]] = {}
        self._logged_discovered_devices: set = set()
        self.pending_device_connections: set = set()

        # Backward compatibility aliases
        self.discovered_esps = self.discovered_devices
        self._logged_discovered_esps = self._logged_discovered_devices
        self.pending_esp_connections = self.pending_device_connections
        self.discovered_phones = self.discovered_devices
        self._logged_discovered_phones = self._logged_discovered_devices
        self.pending_phone_connections = self.pending_device_connections
        self.laptop_name: str = (laptop_name or LAPTOP_NAME).strip()
        self.current_room: str = (current_room or DEFAULT_ROOM).strip()
        self._registry_lock = threading.Lock()
        self.stop_event = threading.Event()
        self._loop_ready = threading.Event()

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._is_running = False

    def start(self) -> None:
        """Starts the background BLE async event loop on a daemon thread."""
        if self._is_running:
            return
        self.stop_event.clear()
        self._loop_ready.clear()
        self._is_running = True
        self._thread = threading.Thread(
            target=self._run_event_loop,
            name="BLEManager-Loop",
            daemon=True,
        )
        self._thread.start()
        self._loop_ready.wait(timeout=2.0)
        logger.info(f"BLEManager started with Service UUID: {self.service_uuid}")

    def stop(self) -> None:
        """Stops the BLE scanner and cleanly disconnects all active clients."""
        if not self._is_running:
            return
        logger.info("Stopping BLEManager...")
        self._is_running = False
        self.stop_event.set()

        if self._loop and self._loop.is_running():
            try:
                future = asyncio.run_coroutine_threadsafe(self._disconnect_all(), self._loop)
                future.result(timeout=2.0)
            except Exception:
                pass

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.5)

        with self._registry_lock:
            for task in list(self._active_connect_tasks.values()):
                if not task.done():
                    task.cancel()
            self._active_connect_tasks.clear()
            self.devices.clear()
        logger.info("BLEManager stopped cleanly.")

    def _run_event_loop(self) -> None:
        """Background thread target maintaining the asyncio event loop."""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop_ready.set()
        try:
            self._loop.run_until_complete(self._main_async_supervisor())
        except (Exception, asyncio.CancelledError) as e:
            logger.debug(f"[BLEManager] Supervisor loop exited: {e}")
        finally:
            try:
                # Cancel and await all remaining pending tasks to prevent 'Task was destroyed but it is pending'
                pending = [t for t in asyncio.all_tasks(self._loop) if not t.done()]
                if pending:
                    for t in pending:
                        t.cancel()
                    self._loop.run_until_complete(
                        asyncio.gather(*pending, return_exceptions=True)
                    )
            except Exception:
                pass
            try:
                self._loop.run_until_complete(self._loop.shutdown_asyncgens())
            except Exception:
                pass
            self._loop.close()

    def _has_pending_handshake(self) -> bool:
        """Returns True while any BLE connect or pre-authentication handshake is in flight."""
        with self._registry_lock:
            return bool(
                self._connecting
                or any(not ctx.is_authenticated for ctx in self.devices.values())
            )

    @staticmethod
    def _build_client_kwargs(ble_device: Any, timeout: float = 10.0) -> Dict[str, Any]:
        """Builds BleakClient keyword arguments with uncached Windows GATT discovery."""
        client_kwargs: Dict[str, Any] = {"timeout": timeout}
        if not sys.platform.startswith("win"):
            return client_kwargs

        winrt_kwargs: Dict[str, Any] = {"use_cached_services": False}
        if hasattr(ble_device, "details"):
            raw = getattr(ble_device, "details", None)
            args = getattr(raw, "adv", None) or getattr(raw, "scan", None)
            if args and hasattr(args, "bluetooth_address_type"):
                val = getattr(args.bluetooth_address_type, "value", args.bluetooth_address_type)
                if val == 1:
                    winrt_kwargs["address_type"] = "random"
                elif val == 0:
                    winrt_kwargs["address_type"] = "public"

        client_kwargs["winrt"] = winrt_kwargs
        return client_kwargs

    async def _main_async_supervisor(self) -> None:
        """Periodically scans for target BLE devices and attaches GATT client workers."""
        if not BLEAK_AVAILABLE:
            logger.warning("[BLEManager] 'bleak' library not installed; running in offline BLE mode.")
            return

        while not self.stop_event.is_set():
            # Pause new scans while connecting or awaiting CONN_REQ to avoid radio/WinRT contention
            if self._has_pending_handshake():
                await asyncio.sleep(0.25)
                continue

            try:
                # Run scan in a cancellable task so stopping the manager interrupts the 2.0s scan immediately
                scan_task = asyncio.create_task(self._scan_and_connect())
                while not scan_task.done():
                    if self.stop_event.is_set():
                        scan_task.cancel()
                        break
                    await asyncio.sleep(0.05)
                if not scan_task.cancelled():
                    await scan_task
            except asyncio.CancelledError:
                break
            except (BleakError, OSError) as ble_err:
                logger.debug(f"[BLEManager] BLE radio scan error (adapter may be powered off): {ble_err}")
            except Exception as e:
                logger.debug(f"[BLEManager] Unexpected error during BLE scan: {e}")

            # Sleep between scans using small increments for responsive stop
            for _ in range(int(self.scan_interval * 10)):
                if self.stop_event.is_set():
                    break
                await asyncio.sleep(0.1)

    async def _scan_and_connect(self) -> None:
        """Discovers BLE devices advertising the attendance service."""
        try:
            discovered = await BleakScanner.discover(timeout=2.0, return_adv=True)
            items = [(d, adv) for d, adv in discovered.values()]
        except TypeError:
            discovered = await BleakScanner.discover(timeout=2.0)
            items = [(d, None) for d in discovered]

        for d, adv in items:
            if self.stop_event.is_set():
                break

            addr = getattr(d, "address", "")
            if not addr:
                continue

            now = time.time()
            with self._registry_lock:
                if addr in self.devices or addr in self._connecting:
                    if addr in self.discovered_devices:
                        self.discovered_devices[addr]["last_seen"] = now
                    continue

            # Match strictly by advertised service UUID
            raw_services = []
            if adv and hasattr(adv, "service_uuids"):
                raw_services = adv.service_uuids
            elif hasattr(d, "metadata") and isinstance(d.metadata, dict):
                raw_services = d.metadata.get("uuids", [])

            services = [str(s).lower() for s in raw_services]
            name = (getattr(adv, "local_name", None) or getattr(d, "name", None) or "").strip()

            target_uuid = self.service_uuid.lower()
            is_target = target_uuid in services

            if not is_target:
                continue

            # Parse Busy vs Free state (from manufacturer data or [BUSY] in name)
            is_busy = False
            if adv and adv.manufacturer_data:
                for mfg_id, mfg_bytes in adv.manufacturer_data.items():
                    if len(mfg_bytes) >= 1 and (mfg_bytes[-1] == 0x01 or mfg_bytes[0] == 0x01):
                        is_busy = True
                        break
            if "[BUSY]" in name.upper() or "BUSY" in name.upper():
                is_busy = True

            # All devices advertising COMMS_UUID initially fall into 'Ready to connect'
            prev_name = self.discovered_devices.get(addr, {}).get("name")
            friendly_name = name if (name and name != addr) else (prev_name or (f"BLE Device ({addr[-5:]})" if len(addr) >= 5 else "BLE Device"))

            with self._registry_lock:
                self.discovered_devices[addr] = {
                    "address": addr,
                    "name": friendly_name,
                    "is_busy": is_busy,
                    "rssi": getattr(adv, "rssi", 0) if adv else 0,
                    "last_seen": now,
                    "ble_device": d,
                }

            # Deduplicated discovery logging
            if addr not in self._logged_discovered_devices:
                self._logged_discovered_devices.add(addr)
                status_str = "Busy 🔒" if is_busy else "Ready to connect"
                rssi_val = getattr(adv, "rssi", 0) if adv else 0
                logger.info(
                    f"[BLEManager] Discovered {status_str} device: '{friendly_name}' ({addr}) "
                    f"[RSSI: {rssi_val} dBm]"
                )

            # Check if operator clicked connect for this device (or pre-requested connection)
            should_connect = (
                addr in self.pending_device_connections
                or name in self.pending_device_connections
                or addr in self.pending_esp_connections
                or name in self.pending_esp_connections
                or addr in self.pending_phone_connections
                or name in self.pending_phone_connections
            )
            if should_connect and not is_busy:
                self.pending_device_connections.discard(addr)
                self.pending_device_connections.discard(name)
                self.pending_esp_connections.discard(addr)
                self.pending_esp_connections.discard(name)
                self.pending_phone_connections.discard(addr)
                self.pending_phone_connections.discard(name)
                with self._registry_lock:
                    self._connecting.add(addr)
                logger.info(f"[BLEManager] Connecting to requested device: '{name or addr}' ({addr})")
                asyncio.create_task(self._connect_and_manage_device(d))

        # Prune stale discovered devices not seen for > 10.0 seconds
        # (Preserve devices actively connecting or connected awaiting authentication)
        stale_cutoff = time.time() - 10.0
        with self._registry_lock:
            stale_addrs = [
                a for a, info in self.discovered_devices.items()
                if info.get("last_seen", 0) < stale_cutoff
                and a not in self.devices
                and a not in self._connecting
            ]
            for a in stale_addrs:
                del self.discovered_devices[a]
                self._logged_discovered_devices.discard(a)

        self._publish_esp_discovery()

    def _publish_esp_discovery(self) -> None:
        """Emits EspDiscoveryUpdatedEvent with the latest snapshot of discovered devices."""
        with self._registry_lock:
            ready_snapshot = [
                {
                    "address": info["address"],
                    "name": info["name"],
                    "is_busy": info.get("is_busy", False),
                    "rssi": info.get("rssi", 0),
                    "is_connecting": bool(
                        info["address"] in self._connecting
                        or (
                            info["address"] in self.devices
                            and not self.devices[info["address"]].is_authenticated
                        )
                    ),
                }
                for info in self.discovered_devices.values()
                if info["address"] not in self.devices or not self.devices[info["address"]].is_authenticated
            ]

        self.event_bus.publish(
            EspDiscoveryUpdatedEvent(
                discovered_devices=ready_snapshot,
                discovered_esps=ready_snapshot,
                discovered_phones=ready_snapshot,
                timestamp=get_current_epoch(),
            )
        )

    async def _deduplicate_device_by_name(self, name: str, new_addr: str) -> None:
        """
        Disconnects and prunes stale unauthenticated connections or in-flight tasks
        sharing the same device name to prevent BLE peripheral slot exhaustion on RPA rotation.
        """
        if not name or name.strip().lower() == new_addr.strip().lower():
            return

        target_name = name.strip().lower()
        stale_addrs = []

        with self._registry_lock:
            for addr, ctx in list(self.devices.items()):
                if addr.strip().lower() == new_addr.strip().lower():
                    continue
                dev_name = getattr(ctx, "port_label", "").replace("BLE:", "").strip().lower()
                if dev_name == target_name and not ctx.is_authenticated:
                    stale_addrs.append(addr)

            for c_addr in list(self._connecting):
                if c_addr.strip().lower() == new_addr.strip().lower():
                    continue
                disc_info = self.discovered_esps.get(c_addr, {})
                c_name = str(disc_info.get("name", "")).strip().lower()
                if c_name == target_name and c_addr not in stale_addrs:
                    stale_addrs.append(c_addr)

        for stale_addr in stale_addrs:
            logger.info(
                f"[BLEManager] Deduplicating device '{name}': terminating stale unauthenticated connection "
                f"on {stale_addr} to make room for new address {new_addr}"
            )
            with self._registry_lock:
                task = self._active_connect_tasks.pop(stale_addr, None)
                self._connecting.discard(stale_addr)
                ctx = self.devices.get(stale_addr)

            if task and not task.done():
                task.cancel()

            if ctx and ctx.client:
                try:
                    if getattr(ctx.client, "is_connected", False):
                        await asyncio.wait_for(ctx.client.disconnect(), timeout=1.5)
                except Exception as disc_err:
                    logger.debug(f"[BLEManager] Disconnect error during deduplication of {stale_addr}: {disc_err}")

            self._cleanup_device(stale_addr)

    async def _connect_and_manage_device(self, ble_device: Any) -> None:
        """Connects to a single BLE device, subscribes to notifications, and manages communication."""
        addr = getattr(ble_device, "address", str(ble_device))
        name = getattr(ble_device, "name", None) or addr
        port_label = f"BLE:{name}"
        with self._registry_lock:
            existing_labels = {ctx.port_label for ctx in self.devices.values() if ctx.address != addr}
            if port_label in existing_labels:
                port_label = f"BLE:{name} ({addr[-5:]})" if len(addr) >= 5 else f"BLE:{name} ({addr})"

        # Deduplicate existing unauthenticated connections for the same device name
        await self._deduplicate_device_by_name(name, addr)

        with self._registry_lock:
            if addr not in self._connecting and addr not in self.pending_esp_connections:
                logger.info(f"[BLEManager] Connection to {port_label} ({addr}) was cancelled before starting.")
                return
            curr_task = asyncio.current_task()
            if curr_task:
                self._active_connect_tasks[addr] = curr_task

        client_kwargs = self._build_client_kwargs(ble_device, timeout=10.0)

        client = BleakClient(
            ble_device,
            disconnected_callback=lambda c, a=addr: self._on_device_disconnected_callback(a),
            **client_kwargs,
        )
        ctx = BleDeviceContext(
            client=client,
            address=addr,
            port_label=port_label,
            rx_char=self.char_rx_uuid,
            tx_char=self.char_tx_uuid,
            write_response=self.write_response,
        )

        with self._registry_lock:
            self.devices[addr] = ctx

        try:
            try:
                await client.connect()
            except (BleakError, OSError) as first_err:
                logger.debug(
                    f"[BLEManager] Direct connect to {port_label} ({addr}) encountered error: {first_err}. "
                    "Performing active scan to acquire fresh radio handle..."
                )
                fresh_dev = await BleakScanner.find_device_by_address(addr, timeout=6.0)
                if fresh_dev:
                    f_kwargs = self._build_client_kwargs(fresh_dev, timeout=10.0)
                    client = BleakClient(
                        fresh_dev,
                        disconnected_callback=lambda c, a=addr: self._on_device_disconnected_callback(a),
                        **f_kwargs,
                    )
                    ctx.client = client
                    await client.connect()
                else:
                    raise first_err

            if not client.is_connected:
                logger.debug(f"[BLEManager] Could not establish connection to {addr}")
                self._cleanup_device(addr)
                return

            # Successfully connected; remove from pending connection queue
            self.pending_esp_connections.discard(addr)
            self.pending_esp_connections.discard(name)
            with self._registry_lock:
                self._connecting.discard(addr)

            logger.info(f"[BLEManager] Connected to {port_label}. Subscribing to notifications...")

            # Dump discovered services for clear diagnostic visibility
            services_summary = []
            for s in client.services:
                c_info = [f"{c.uuid} [{','.join(c.properties)}]" for c in s.characteristics]
                services_summary.append(f"{s.uuid} -> {c_info}")
            logger.info(f"[BLEManager] GATT services discovered on {port_label}: {'; '.join(services_summary)}")

            # Automatically resolve TX and RX characteristics from target service
            target_service = None
            for s in client.services:
                if s.uuid.lower() == self.service_uuid.lower():
                    target_service = s
                    break

            tx_char = self.char_tx_uuid
            rx_char = self.char_rx_uuid

            if target_service:
                char_map = {c.uuid.lower(): c for c in target_service.characteristics}
                if tx_char.lower() not in char_map:
                    for c in target_service.characteristics:
                        if "notify" in c.properties or "indicate" in c.properties:
                            tx_char = c.uuid
                            break
                if rx_char.lower() not in char_map:
                    for c in target_service.characteristics:
                        if "write" in c.properties or "write-without-response" in c.properties:
                            rx_char = c.uuid
                            break
            else:
                logger.warning(
                    f"[BLEManager] Service UUID {self.service_uuid} not found in GATT table of {port_label}. "
                    "Searching other custom services for notify/write characteristics..."
                )
                for s in client.services:
                    if s.uuid.lower().startswith("00001800") or s.uuid.lower().startswith("00001801"):
                        continue
                    for c in s.characteristics:
                        if "notify" in c.properties or "indicate" in c.properties:
                            tx_char = c.uuid
                        if "write" in c.properties or "write-without-response" in c.properties:
                            rx_char = c.uuid

            ctx.tx_char = tx_char
            ctx.rx_char = rx_char

            # Automatically resolve write_response mode based on rx_char properties
            rx_obj = None
            for s in client.services:
                for c in s.characteristics:
                    if str(c.uuid).lower() == str(rx_char).lower():
                        rx_obj = c
                        break
                if rx_obj:
                    break

            if rx_obj:
                if "write" in rx_obj.properties:
                    ctx.write_response = True
                    logger.info(f"[BLEManager] Configured write-with-response (ACK required) for {port_label} on {rx_char}")
                elif "write-without-response" in rx_obj.properties:
                    ctx.write_response = False
                    logger.info(f"[BLEManager] Configured write-without-response (no ACK) for {port_label} on {rx_char}")

            # Subscribe to inbound notifications on TX characteristic
            try:
                await client.start_notify(
                    tx_char,
                    lambda char, data, a=addr: self._on_notification_received(a, data),
                )
                logger.info(f"[BLEManager] Subscribed to TX notifications on {tx_char}")
            except Exception as notify_err:
                logger.warning(
                    f"[BLEManager] Could not subscribe to {tx_char} on {port_label}: {notify_err}. "
                    f"Discovered GATT services: {'; '.join(services_summary)}. "
                    "Terminating broken connection to free peripheral slot."
                )
                try:
                    await client.disconnect()
                except Exception:
                    pass
                self._cleanup_device(addr)
                return

            # Outbound LAPTOP_ANNOUNCE (Option B: broadcast laptop name and classroom room to Phone/ESP)
            announce_payload = {
                "action": "LAPTOP_ANNOUNCE",
                "laptop_name": self.laptop_name,
                "room": self.current_room,
                "timestamp": get_current_epoch(),
            }
            logger.info(
                f"[BLEManager] Sending LAPTOP_ANNOUNCE to {port_label}: "
                f"laptop='{self.laptop_name}', room='{self.current_room}'"
            )
            await self._write_payload_async(ctx, json.dumps(announce_payload))

            # Keep alive loop while connected
            while not self.stop_event.is_set() and client.is_connected:
                await asyncio.sleep(0.5)

        except asyncio.CancelledError:
            logger.info(f"[BLEManager] Connection attempt to {port_label} was cancelled by user.")
            if client and client.is_connected:
                try:
                    await client.disconnect()
                except Exception:
                    pass
            raise
        except Exception as conn_err:
            logger.debug(f"[BLEManager] Disconnect / error on {port_label}: {conn_err}")
        finally:
            with self._registry_lock:
                self._active_connect_tasks.pop(addr, None)
                self._connecting.discard(addr)
            self._cleanup_device(addr)

    def _on_notification_received(self, addr: str, data: bytearray) -> None:
        """Handles incoming byte fragments, parses lines, and dispatches JSON actions."""
        with self._registry_lock:
            ctx = self.devices.get(addr)
            if not ctx:
                return

        try:
            chunk = data.decode("utf-8", errors="replace")
        except Exception:
            return

        logger.info(f"[BLEManager] Inbound packet from {addr}: {chunk.strip()!r}")
        ctx.buffer += chunk
        while "\n" in ctx.buffer:
            line, ctx.buffer = ctx.buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            try:
                self._process_inbound_line(ctx, line)
            except Exception as e:
                logger.exception(f"[BLEManager] Error processing inbound line from {ctx.port_label}: {e}")

        # Also support standalone complete JSON payloads sent without a trailing newline (e.g. BLE GATT packets / nRF Connect)
        stripped = ctx.buffer.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            is_valid_json = False
            try:
                json.loads(stripped)
                is_valid_json = True
            except (json.JSONDecodeError, ValueError):
                # Buffer contains an incomplete JSON fragment (e.g. inner object ended with '}');
                # wait for subsequent BLE chunks to arrive without emitting a false-alarm traceback.
                pass

            if is_valid_json:
                ctx.buffer = ""
                try:
                    self._process_inbound_line(ctx, stripped)
                except Exception as e:
                    logger.exception(f"[BLEManager] Error processing standalone inbound JSON from {ctx.port_label}: {e}")

    def _process_inbound_line(self, ctx: BleDeviceContext, line: str) -> None:
        """Processes a single complete JSON line from a BLE client."""
        # 1. Pre-Handshake Gating
        if not ctx.is_authenticated:
            try:
                parsed = json.loads(line)
                if not isinstance(parsed, dict) or str(parsed.get("action", "")).strip().upper() != "CONN_REQ":
                    if isinstance(parsed, dict) and str(parsed.get("action", "")).strip().upper() == "DISCONNECT":
                        logger.info(f"[BLEManager] Unauthenticated device on {ctx.port_label} requested DISCONNECT.")
                        if self._loop and self._loop.is_running() and ctx.client:
                            asyncio.run_coroutine_threadsafe(ctx.client.disconnect(), self._loop)
                        return
                    logger.debug(f"[BLEManager] Dropping pre-handshake non-CONN_REQ packet from {ctx.port_label}: {line}")
                    return
            except Exception:
                return

            parsed["port"] = ctx.port_label
            parsed["address"] = ctx.address
            response = self.dispatcher.dispatch(parsed)
            if response.get("status") == "AUTHENTICATED":
                ctx.is_authenticated = True
                ctx.device_type = str(response.get("device_type", "")).strip().upper()
                ctx.device_id = str(parsed.get("device_id", ctx.port_label))
                raw_name = parsed.get("device_name")
                ctx.device_name = str(raw_name).strip() if raw_name else None

                # Deduplicate by device_id: if an older connection exists with the same device_id, clean it up
                stale_auth_addrs = []
                with self._registry_lock:
                    self.discovered_devices.pop(ctx.address, None)
                    self._logged_discovered_devices.discard(ctx.address)
                    for other_addr, other_ctx in list(self.devices.items()):
                        if other_addr != ctx.address and other_ctx.device_id == ctx.device_id:
                            stale_auth_addrs.append(other_addr)

                for old_addr in stale_auth_addrs:
                    logger.info(
                        f"[BLEManager] Superseding previous connection for device_id '{ctx.device_id}' ({old_addr})"
                    )
                    self._cleanup_device(old_addr)

                active_sess = response.get("active_session")
                if isinstance(active_sess, dict):
                    ctx.assigned_session_id = active_sess.get("session_id")
                    ctx.assigned_session_title = active_sess.get("display_title")
                    ctx.assigned_session_end = active_sess.get("scheduled_end")

                # Send CONN_ACK back over BLE
                self.send_to_port(ctx.port_label, response)

                # Emit device connection event for UI
                self.event_bus.publish(
                    DeviceConnectionEvent(
                        device_name=ctx.device_type,
                        port=ctx.port_label,
                        is_connected=True,
                        timestamp=get_current_epoch(),
                        device_id=ctx.device_id,
                        display_name=ctx.device_name,
                    )
                )
                logger.info(f"[BLEManager] Authenticated {ctx.device_type} on {ctx.port_label}")
                self._publish_esp_discovery()
            else:
                logger.warning(f"[BLEManager] Handshake failed for {ctx.port_label}: status={response.get('status')}")
        else:
            # 2. Authenticated Normal Processing
            try:
                parsed_msg = json.loads(line)
                if isinstance(parsed_msg, dict):
                    act = str(parsed_msg.get("action", "")).strip().upper()
                    if act == "DISCONNECT":
                        logger.info(f"[BLEManager] Client on {ctx.port_label} requested graceful DISCONNECT.")
                        response_str = self.dispatcher.dispatch_raw(line)

                        async def _graceful_disconnect():
                            try:
                                if response_str and ctx.rx_char and ctx.client and ctx.client.is_connected:
                                    payload = (response_str.strip() + "\n").encode("utf-8")
                                    await ctx.client.write_gatt_char(ctx.rx_char, payload, response=ctx.write_response)
                            except Exception as write_err:
                                logger.debug(f"[BLEManager] Error writing DISCONNECT_ACK on {ctx.port_label}: {write_err}")

                            # Brief 100ms pause to ensure radio packet flush
                            await asyncio.sleep(0.1)

                            try:
                                if ctx.client and getattr(ctx.client, "is_connected", False):
                                    await asyncio.wait_for(ctx.client.disconnect(), timeout=1.5)
                            except Exception:
                                pass
                            self._cleanup_device(ctx.address)

                        if self._loop and self._loop.is_running():
                            asyncio.run_coroutine_threadsafe(_graceful_disconnect(), self._loop)
                        return
                    elif act == "AUTO_SYNC_ON":
                        ctx.auto_sync_enabled = True
                        logger.info(f"[BLEManager] AUTO_SYNC enabled for {ctx.port_label}")
                    elif act == "AUTO_SYNC_OFF":
                        ctx.auto_sync_enabled = False
                        logger.info(f"[BLEManager] AUTO_SYNC disabled for {ctx.port_label}")
                    elif act == "SCAN":
                        if not parsed_msg.get("session_id") and ctx.assigned_session_id:
                            parsed_msg["session_id"] = ctx.assigned_session_id
                            line = json.dumps(parsed_msg)
            except Exception:
                pass

            response_str = self.dispatcher.dispatch_raw(line)
            if response_str:
                self._write_raw(ctx, response_str)

    async def _write_payload_async(self, ctx: BleDeviceContext, message: str) -> None:
        """Chunks and writes an outbound JSON payload to a device's RX characteristic."""
        if not ctx.client or not ctx.client.is_connected:
            return
        payload = (message.strip() + "\n").encode("utf-8")

        if ctx.write_lock is None:
            ctx.write_lock = asyncio.Lock()

        try:
            async with ctx.write_lock:
                # BLE ATT MTU chunking:
                # Typically MTU is 247 on Windows/Android, payload size max is MTU - 3.
                # If mtu_size is not available or large, clamp chunk size to max 240 bytes.
                mtu_val = getattr(ctx.client, "mtu_size", 247)
                if not isinstance(mtu_val, int):
                    mtu_val = 247
                chunk_size = max(20, min(mtu_val - 3, 240))

                for offset in range(0, len(payload), chunk_size):
                    chunk = payload[offset : offset + chunk_size]
                    await asyncio.wait_for(
                        ctx.client.write_gatt_char(ctx.rx_char, chunk, response=ctx.write_response),
                        timeout=5.0,
                    )
                    if offset + chunk_size < len(payload):
                        await asyncio.sleep(0.005)

                ctx.consecutive_write_failures = 0
        except Exception as e:
            ctx.consecutive_write_failures += 1
            logger.warning(
                f"[BLEManager] Write error on {ctx.port_label} "
                f"({ctx.consecutive_write_failures}/3): {e}"
            )
            if ctx.consecutive_write_failures >= 3:
                logger.error(
                    f"[BLEManager] Persistent write failures on {ctx.port_label} (threshold 3 reached). "
                    "Terminating broken connection to free peripheral slot."
                )
                try:
                    await asyncio.wait_for(ctx.client.disconnect(), timeout=1.5)
                except Exception:
                    pass
                self._cleanup_device(ctx.address)

    def _write_raw(self, ctx: BleDeviceContext, message: str) -> None:
        """Schedules a thread-safe outbound write to a device's RX characteristic."""
        if not self._loop or not self._loop.is_running() or not ctx.client or not ctx.client.is_connected:
            return
        asyncio.run_coroutine_threadsafe(self._write_payload_async(ctx, message), self._loop)

    def _on_device_disconnected_callback(self, addr: str) -> None:
        """Callback invoked immediately by Bleak/WinRT when a device disconnects at the Link Layer."""
        logger.info(f"[BLEManager] Device {addr} disconnected at Link Layer.")
        self._cleanup_device(addr)

    def _cleanup_device(self, addr: str) -> None:
        """Cleans up disconnected BLE client and emits disconnection event."""
        with self._registry_lock:
            self._connecting.discard(addr)
            self._active_connect_tasks.pop(addr, None)
            ctx = self.devices.pop(addr, None)
            self.discovered_devices.pop(addr, None)
            self._logged_discovered_devices.discard(addr)

        if ctx and ctx.is_authenticated:
            dev_type = ctx.device_type or "BLE_DEVICE"
            self.event_bus.publish(
                DeviceConnectionEvent(
                    device_name=dev_type,
                    port=ctx.port_label,
                    is_connected=False,
                    timestamp=get_current_epoch(),
                    device_id=ctx.device_id,
                    display_name=ctx.device_name,
                )
            )
            logger.info(f"[BLEManager] Disconnected {dev_type} on {ctx.port_label}")

        if ctx and ctx.client and getattr(ctx.client, "is_connected", False):
            try:
                if self._loop and self._loop.is_running():
                    asyncio.run_coroutine_threadsafe(ctx.client.disconnect(), self._loop)
            except Exception:
                pass

        # Publish discovery update so if an ESP connection ended or failed, the UI updates
        self._publish_esp_discovery()

    async def _disconnect_all(self) -> None:
        """Async routine to disconnect all active BLE clients in parallel."""
        with self._registry_lock:
            active_clients = [
                c.client for c in self.devices.values()
                if c.client and getattr(c.client, "is_connected", False)
            ]
        if not active_clients:
            return
        logger.info(f"[BLEManager] Disconnecting {len(active_clients)} active BLE client(s) in parallel...")
        await asyncio.gather(
            *[c.disconnect() for c in active_clients],
            return_exceptions=True
        )
        logger.info("[BLEManager] All active BLE clients disconnected cleanly.")

    def disconnect_device(self, port: str) -> bool:
        """Explicitly disconnects or interrupts connection to a BLE client by port label, address, or device_id."""
        target_addr = None
        cleaned_port = (port or "").strip()
        if cleaned_port.upper().startswith("BLE:"):
            cleaned_port = cleaned_port[4:].strip()

        with self._registry_lock:
            # 1. Match against active connected devices
            for addr, ctx in self.devices.items():
                if ctx.port_label == port or addr == port or ctx.device_id == port or addr == cleaned_port or ctx.port_label == f"BLE:{cleaned_port}":
                    target_addr = addr
                    break

            # 2. Match against in-flight connecting, pending, or discovered devices
            if not target_addr:
                candidates = (
                    list(self._connecting)
                    + list(self.pending_device_connections)
                    + list(self.discovered_devices.keys())
                )
                for addr in candidates:
                    name_dev = self.discovered_devices[addr].get("name", "") if addr in self.discovered_devices else ""
                    if (
                        addr.upper() == port.upper()
                        or addr.upper() == cleaned_port.upper()
                        or (name_dev and str(name_dev).upper() == cleaned_port.upper())
                    ):
                        target_addr = addr
                        break

            if target_addr:
                self.disconnected_cooldown[target_addr] = time.time()
                self.pending_device_connections.discard(target_addr)
                self.pending_device_connections.discard(cleaned_port)
                self.pending_device_connections.discard(port)
                self.pending_esp_connections.discard(target_addr)
                self.pending_esp_connections.discard(cleaned_port)
                self.pending_esp_connections.discard(port)
                self.pending_phone_connections.discard(target_addr)
                self.pending_phone_connections.discard(cleaned_port)
                self.pending_phone_connections.discard(port)
                self._logged_discovered_devices.discard(target_addr)
                self._connecting.discard(target_addr)

                # Cancel in-flight connection task if running
                active_task = self._active_connect_tasks.pop(target_addr, None)
                if active_task and not active_task.done():
                    if self._loop and self._loop.is_running():
                        self._loop.call_soon_threadsafe(active_task.cancel)
                    else:
                        active_task.cancel()

        if target_addr:
            self._cleanup_device(target_addr)
            return True
        return False

    def connect_device(self, address_or_port: str) -> bool:
        """Schedules or initiates a connection to any discovered device by address or name."""
        target_addr = address_or_port.strip()
        if target_addr.upper().startswith("BLE:"):
            target_addr = target_addr[4:].strip()

        with self._registry_lock:
            # Clear any disconnection cooldown for this target so user can reconnect immediately
            self.disconnected_cooldown.pop(target_addr, None)
            for addr in list(self.disconnected_cooldown.keys()):
                if addr.upper() == target_addr.upper():
                    self.disconnected_cooldown.pop(addr, None)

            self.pending_device_connections.add(target_addr)

            target_device = None
            resolved_addr = target_addr
            for addr, info in self.discovered_devices.items():
                if addr.upper() == target_addr.upper() or str(info.get("name", "")).upper() == target_addr.upper():
                    target_device = info.get("ble_device")
                    resolved_addr = addr
                    break

            if resolved_addr not in self.devices and resolved_addr not in self._connecting:
                self._connecting.add(resolved_addr)
                if resolved_addr in self.discovered_devices:
                    self.discovered_devices[resolved_addr]["last_seen"] = time.time()
                if self._loop and self._loop.is_running():
                    device_to_connect = target_device if target_device else resolved_addr
                    asyncio.run_coroutine_threadsafe(
                        self._connect_and_manage_device(device_to_connect),
                        self._loop,
                    )

        # Notify UI immediately so the card transitions to Connecting state without delay
        self._publish_esp_discovery()
        return True

    def connect_to_esp(self, address_or_port: str) -> bool:
        """Backward-compatible alias for connect_device."""
        return self.connect_device(address_or_port)

    def connect_to_phone(self, address_or_port: str) -> bool:
        """Backward-compatible alias for connect_device."""
        return self.connect_device(address_or_port)

    def get_discovered_devices(self) -> List[Dict[str, Any]]:
        """Returns currently discovered nearby devices (ready to connect)."""
        with self._registry_lock:
            return [
                {
                    "address": info["address"],
                    "name": info["name"],
                    "is_busy": info.get("is_busy", False),
                    "rssi": info.get("rssi", 0),
                    "is_connecting": bool(
                        info["address"] in self._connecting
                        or (
                            info["address"] in self.devices
                            and not self.devices[info["address"]].is_authenticated
                        )
                    ),
                }
                for info in self.discovered_devices.values()
                if info["address"] not in self.devices or not self.devices[info["address"]].is_authenticated
            ]

    def get_discovered_esps(self) -> List[Dict[str, Any]]:
        """Backward-compatible alias for get_discovered_devices."""
        return self.get_discovered_devices()

    def get_discovered_phones(self) -> List[Dict[str, Any]]:
        """Backward-compatible alias for get_discovered_devices."""
        return self.get_discovered_devices()

    def set_laptop_name(self, laptop_name: str) -> None:
        """Updates the laptop display name sent in LAPTOP_ANNOUNCE broadcasts."""
        clean = str(laptop_name).strip()
        if clean:
            self.laptop_name = clean

    def set_current_room(self, room: str) -> None:
        """Updates the active room sent in LAPTOP_ANNOUNCE broadcasts."""
        clean = str(room).strip()
        if clean:
            self.current_room = clean

    # -------------------------------------------------------------------------
    # Public Unified Device Transport Interface
    # -------------------------------------------------------------------------

    def send_to_port(self, port: str, payload: Dict[str, Any]) -> bool:
        """Sends a JSON payload to a specific BLE device matching port_label, device_id, or address."""
        msg = json.dumps(payload)
        with self._registry_lock:
            for ctx in self.devices.values():
                if (ctx.port_label == port or ctx.device_id == port or ctx.address == port) and ctx.is_authenticated:
                    self._write_raw(ctx, msg)
                    return True
        return False

    def send_to_device(self, device_type: str, payload: Dict[str, Any]) -> bool:
        """Sends a JSON payload to all connected BLE devices matching device_type."""
        target_type = device_type.strip().upper()
        msg = json.dumps(payload)
        sent = False
        with self._registry_lock:
            for ctx in self.devices.values():
                if ctx.is_authenticated and ctx.device_type == target_type:
                    if target_type == "PHONE" and not getattr(ctx, "auto_sync_enabled", False):
                        continue
                    self._write_raw(ctx, msg)
                    sent = True
        return sent

    def send_to_session_workers(
        self, session_id: str, payload: Dict[str, Any], device_type: str = "ESP32"
    ) -> int:
        """Sends payload to authenticated BLE workers assigned to session_id."""
        target_type = device_type.strip().upper()
        msg = json.dumps(payload)
        sent_count = 0
        has_any_assigned = False

        with self._registry_lock:
            for ctx in self.devices.values():
                if ctx.is_authenticated and ctx.device_type == target_type:
                    if ctx.assigned_session_id is not None:
                        has_any_assigned = True
                    if ctx.assigned_session_id == session_id:
                        self._write_raw(ctx, msg)
                        sent_count += 1
            if not has_any_assigned:
                for ctx in self.devices.values():
                    if ctx.is_authenticated and ctx.device_type == target_type:
                        self._write_raw(ctx, msg)
                        sent_count += 1
        return sent_count

    def assign_session_to_port(
        self,
        port: str,
        session_id: Optional[str],
        title: Optional[str] = None,
        scheduled_end: Optional[int] = None,
    ) -> None:
        """Updates the tracked session running on a specific BLE worker."""
        with self._registry_lock:
            for ctx in self.devices.values():
                if ctx.port_label == port or ctx.device_id == port or ctx.address == port:
                    ctx.assigned_session_id = session_id
                    ctx.assigned_session_title = title
                    ctx.assigned_session_end = scheduled_end

    def get_connected_esps(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated BLE ESP32 devices."""
        esps = []
        with self._registry_lock:
            for ctx in self.devices.values():
                if ctx.is_authenticated and ctx.device_type == "ESP32":
                    esps.append({
                        "device_type": "ESP32",
                        "port": ctx.port_label,
                        "device_id": ctx.device_id,
                        "display_name": ctx.device_name,
                        "is_authenticated": True,
                        "assigned_session_id": ctx.assigned_session_id,
                        "assigned_session_title": ctx.assigned_session_title,
                        "assigned_session_end": ctx.assigned_session_end,
                    })
        return esps

    def get_connected_phones(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated BLE Phone devices."""
        phones = []
        with self._registry_lock:
            for ctx in self.devices.values():
                if ctx.is_authenticated and ctx.device_type == "PHONE":
                    phones.append({
                        "device_type": "PHONE",
                        "port": ctx.port_label,
                        "device_id": ctx.device_id,
                        "display_name": ctx.device_name,
                        "is_authenticated": True,
                    })
        return phones
