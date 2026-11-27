"""Physical serial transport layer with dynamic port discovery, resilient workers, and emulator bridge."""

import json
import logging
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import serial
import serial.tools.list_ports

from backend.core.events import DeviceConnectionEvent, EventBus
from backend.core.time_utils import get_current_epoch
from backend.transports.dispatcher import ActionDispatcher

logger = logging.getLogger(__name__)


class SocketSerialAdapter:
    """Adapts a standard TCP socket to the serial.Serial duck-typing interface."""

    def __init__(self, sock: socket.socket, timeout: float = 1.0):
        self.sock = sock
        self.timeout = timeout
        self.sock.settimeout(timeout)
        self.buffer = bytearray()
        self.is_open = True
        self._lock = threading.Lock()

    def readline(self) -> bytes:
        if not self.is_open:
            return b""

        with self._lock:
            nl = self.buffer.find(b"\n")
            if nl != -1:
                line = bytes(self.buffer[: nl + 1])
                del self.buffer[: nl + 1]
                return line

        deadline = time.time() + self.timeout
        while self.is_open:
            remaining = deadline - time.time()
            if remaining <= 0:
                return b""
            try:
                self.sock.settimeout(max(remaining, 0.05))
                chunk = self.sock.recv(4096)
                if not chunk:
                    # Remote end cleanly closed connection
                    self.is_open = False
                    return b""
                with self._lock:
                    self.buffer.extend(chunk)
                    nl = self.buffer.find(b"\n")
                    if nl != -1:
                        line = bytes(self.buffer[: nl + 1])
                        del self.buffer[: nl + 1]
                        return line
            except (socket.timeout, TimeoutError):
                return b""
            except (socket.error, OSError):
                self.is_open = False
                return b""
        return b""

    def write(self, data: bytes) -> int:
        if not self.is_open:
            raise OSError("Socket connection is closed.")
        try:
            self.sock.sendall(data)
            return len(data)
        except (socket.error, OSError):
            self.is_open = False
            raise

    def flush(self) -> None:
        pass

    def cancel_read(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except Exception:
            pass

    def close(self) -> None:
        self.is_open = False
        try:
            self.sock.close()
        except Exception:
            pass


class SerialWorker(threading.Thread):
    """
    Dedicated worker thread managing communication on a single COM or TCP port.
    Enforces pre-handshake silent gating and thread-safe serial writes.
    """

    def __init__(
        self,
        port: str,
        dispatcher: ActionDispatcher,
        event_bus: EventBus,
        baudrate: int = 115200,
        timeout: float = 1.0,
        on_disconnect_callback: Optional[Callable[[str], None]] = None,
        existing_handle: Optional[Any] = None,
    ):
        super().__init__(name=f"SerialWorker-{port}", daemon=True)
        self.port = port
        self.dispatcher = dispatcher
        self.event_bus = event_bus
        self.baudrate = baudrate
        self.timeout = timeout
        self.on_disconnect_callback = on_disconnect_callback

        self.stop_event = threading.Event()
        self._write_lock = threading.Lock()
        self.serial_handle: Optional[Any] = existing_handle

        self.is_authenticated = False
        self.device_type: Optional[str] = None
        self.device_id: Optional[str] = None
        self.device_name: Optional[str] = None
        self.assigned_session_id: Optional[str] = None
        self.assigned_session_title: Optional[str] = None
        self.assigned_session_end: Optional[int] = None
        self.auto_sync_enabled: bool = False

    def run(self) -> None:
        """Main serial loop reading lines and dispatching actions."""
        if self.serial_handle is None:
            logger.info(f"[{self.name}] Attempting to open port {self.port} at {self.baudrate} baud...")
            try:
                self.serial_handle = serial.Serial(
                    self.port,
                    baudrate=self.baudrate,
                    timeout=self.timeout,
                )
            except (serial.SerialException, OSError, PermissionError) as open_err:
                logger.debug(f"[{self.name}] Could not open port {self.port}: {open_err}")
                if self.on_disconnect_callback:
                    self.on_disconnect_callback(self.port)
                return

        logger.info(f"[{self.name}] Port {self.port} opened successfully. Waiting for CONN_REQ...")

        try:
            while not self.stop_event.is_set():
                try:
                    if not self.serial_handle or not self.serial_handle.is_open:
                        break
                    line_bytes = self.serial_handle.readline()
                except (serial.SerialException, OSError, PermissionError, TypeError) as read_err:
                    logger.info(f"[{self.name}] Read error / port disconnect on {self.port}: {read_err}")
                    break

                if not line_bytes:
                    # Timeout reached; loop back to check stop_event
                    continue

                try:
                    line_str = line_bytes.decode("utf-8", errors="replace").strip()
                except Exception:
                    continue

                if not line_str:
                    continue

                # 1. Pre-Handshake Gating Check
                if not self.is_authenticated:
                    try:
                        parsed = json.loads(line_str)
                        if (
                            not isinstance(parsed, dict)
                            or str(parsed.get("action", "")).strip().upper() != "CONN_REQ"
                        ):
                            # Silently drop unauthorized lines or bootloader noise (e.g. rst:0x1...)
                            continue
                    except Exception:
                        # Malformed JSON or raw boot noise: silently drop
                        continue

                    # Process CONN_REQ
                    parsed["port"] = self.port
                    response = self.dispatcher.dispatch(parsed)
                    if response.get("status") == "AUTHENTICATED":
                        self.is_authenticated = True
                        self.device_type = str(response.get("device_type", "")).strip().upper()
                        self.device_id = str(parsed.get("device_id", self.port))
                        raw_name = parsed.get("device_name")
                        self.device_name = str(raw_name).strip() if raw_name else None
                        active_sess = response.get("active_session")
                        if isinstance(active_sess, dict):
                            self.assigned_session_id = active_sess.get("session_id")
                            self.assigned_session_title = active_sess.get("display_title")
                            self.assigned_session_end = active_sess.get("scheduled_end")
                        else:
                            self.assigned_session_id = None
                            self.assigned_session_title = None
                            self.assigned_session_end = None
                        self.event_bus.publish(
                            DeviceConnectionEvent(
                                device_name=self.device_type,
                                port=self.port,
                                is_connected=True,
                                timestamp=get_current_epoch(),
                                device_id=self.device_id,
                                display_name=self.device_name,
                            )
                        )
                        logger.info(
                            f"[{self.name}] Authenticated {self.device_type} on {self.port}."
                        )

                    # Send CONN_ACK back over the wire
                    self.send_line(json.dumps(response))

                else:
                    # 2. Authenticated Normal Processing
                    try:
                        p_msg = json.loads(line_str)
                        if isinstance(p_msg, dict):
                            act = str(p_msg.get("action", "")).strip().upper()
                            if act == "DISCONNECT":
                                response_str = self.dispatcher.dispatch_raw(line_str)
                                self.send_line(response_str)
                                self.stop()
                                break
                            elif act == "AUTO_SYNC_ON":
                                self.auto_sync_enabled = True
                            elif act == "AUTO_SYNC_OFF":
                                self.auto_sync_enabled = False
                            elif act == "SCAN":
                                if not p_msg.get("session_id") and self.assigned_session_id:
                                    p_msg["session_id"] = self.assigned_session_id
                                    line_str = json.dumps(p_msg)
                    except Exception:
                        pass
                    response_str = self.dispatcher.dispatch_raw(line_str)
                    self.send_line(response_str)

        finally:
            self._cleanup()

    def send_line(self, line: str) -> bool:
        """
        Thread-safe outbound write of a string line + newline over serial.
        Returns True if successful, False if port is closed or write failed.
        """
        with self._write_lock:
            if self.serial_handle and self.serial_handle.is_open:
                try:
                    msg = line.strip() + "\n"
                    self.serial_handle.write(msg.encode("utf-8"))
                    self.serial_handle.flush()
                    return True
                except (serial.SerialException, OSError) as err:
                    logger.warning(f"[{self.name}] Error writing to {self.port}: {err}")
                    return False
        return False

    def stop(self) -> None:
        """Signals the worker to stop, closes serial handle, and joins thread."""
        self.stop_event.set()
        if self.serial_handle and self.serial_handle.is_open:
            try:
                self.serial_handle.cancel_read()
            except Exception:
                pass
            try:
                self.serial_handle.close()
            except Exception:
                pass
        self.join(timeout=0.1)

    def _cleanup(self) -> None:
        """Cleans up resources and emits disconnection event if authenticated."""
        if self.serial_handle:
            try:
                if self.serial_handle.is_open:
                    self.serial_handle.close()
            except Exception:
                pass

        was_authenticated = self.is_authenticated
        dev_name = (self.device_type or "UNKNOWN") if was_authenticated else None
        if was_authenticated:
            self.is_authenticated = False
            self.device_type = None
            self.assigned_session_id = None
            self.assigned_session_title = None
            self.assigned_session_end = None

        if self.on_disconnect_callback:
            self.on_disconnect_callback(self.port)

        if was_authenticated and dev_name is not None:
            self.event_bus.publish(
                DeviceConnectionEvent(
                    device_name=dev_name,
                    port=self.port,
                    is_connected=False,
                    timestamp=get_current_epoch(),
                    device_id=self.device_id,
                    display_name=self.device_name,
                )
            )
            logger.info(f"[{self.name}] Disconnected {dev_name} on {self.port}.")


class SerialManager:
    """
    Coordinates serial worker threads across dynamic system COM ports.
    Scans for new ports and routes outbound messages to authenticated devices.
    """

    def __init__(
        self,
        dispatcher: ActionDispatcher,
        event_bus: EventBus,
        baudrate: int = 115200,
        scan_interval: float = 2.0,
        ignored_ports: Optional[List[str]] = None,
        tcp_port: Optional[int] = 8888,
    ):
        self.dispatcher = dispatcher
        self.event_bus = event_bus
        self.baudrate = baudrate
        self.scan_interval = scan_interval
        self.ignored_ports = ignored_ports or ["COM1"]
        self.tcp_port = tcp_port

        self.workers: Dict[str, SerialWorker] = {}
        self.failed_port_cooldown: Dict[str, float] = {}
        self._registry_lock = threading.Lock()
        self.stop_event = threading.Event()
        self.scanner_thread: Optional[threading.Thread] = None
        self.tcp_server_sock: Optional[socket.socket] = None
        self.tcp_thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Starts the background port discovery scanner thread and local TCP emulator bridge."""
        self.stop_event.clear()
        self.scanner_thread = threading.Thread(
            target=self._scan_loop,
            name="SerialManager-Scanner",
            daemon=True,
        )
        self.scanner_thread.start()
        logger.info("SerialManager scanner thread started.")

        if self.tcp_port:
            self._start_tcp_server()

    def _start_tcp_server(self) -> None:
        """Starts a local TCP socket server so emulators can connect without physical COM ports."""
        try:
            self.tcp_server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.tcp_server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.tcp_server_sock.bind(("127.0.0.1", self.tcp_port))
            self.tcp_server_sock.listen(5)
            self.tcp_server_sock.settimeout(1.0)
            self.tcp_thread = threading.Thread(
                target=self._tcp_server_loop,
                name="SerialManager-TCPAcceptor",
                daemon=True,
            )
            self.tcp_thread.start()
            logger.info(f"[SerialManager] Local emulator bridge listening on 127.0.0.1:{self.tcp_port}")
        except Exception as e:
            logger.warning(f"[SerialManager] Could not start TCP emulator bridge: {e}")

    def _tcp_server_loop(self) -> None:
        """Continuously accepts TCP emulator connections and attaches workers."""
        while not self.stop_event.is_set():
            if not self.tcp_server_sock:
                break
            try:
                client_sock, client_addr = self.tcp_server_sock.accept()
            except (socket.timeout, TimeoutError):
                continue
            except Exception:
                break

            port_label = f"TCP:{client_addr[1]}"
            logger.info(f"[SerialManager] Accepted emulator connection from {client_addr} as '{port_label}'")
            adapter = SocketSerialAdapter(client_sock, timeout=1.0)
            worker = SerialWorker(
                port=port_label,
                dispatcher=self.dispatcher,
                event_bus=self.event_bus,
                baudrate=self.baudrate,
                on_disconnect_callback=self._on_worker_disconnect,
                existing_handle=adapter,
            )
            worker.start()
            with self._registry_lock:
                self.workers[port_label] = worker

    def _scan_loop(self) -> None:
        """Periodically scans for newly plugged or paired COM ports."""
        while not self.stop_event.is_set():
            self._scan_and_attach()
            self.stop_event.wait(self.scan_interval)

    def _scan_and_attach(self) -> None:
        """Queries comports and launches a worker for any newly discovered physical USB port."""
        try:
            available_ports_info = list(serial.tools.list_ports.comports())
        except Exception as err:
            logger.debug(f"[SerialManager] Error querying system ports: {err}")
            return

        now = time.time()
        with self._registry_lock:
            for p in available_ports_info:
                port = p.device
                # Skip virtual Bluetooth link ports which cause Windows kernel driver 15s freezes
                hwid_lower = (p.hwid or "").lower()
                desc_lower = (p.description or "").lower()
                if "bthenum" in hwid_lower or "bluetooth" in desc_lower:
                    continue

                if port in self.workers or port in self.ignored_ports:
                    continue
                # Cooldown check prevents spinning on unconnected ports
                if port in self.failed_port_cooldown and (now - self.failed_port_cooldown[port]) < 15.0:
                    continue

                logger.info(f"[SerialManager] Detected new port candidate: {port} ({p.description})")
                worker = SerialWorker(
                    port=port,
                    dispatcher=self.dispatcher,
                    event_bus=self.event_bus,
                    baudrate=self.baudrate,
                    on_disconnect_callback=self._on_worker_disconnect,
                )
                worker.start()
                self.workers[port] = worker

    def _on_worker_disconnect(self, port: str) -> None:
        """Callback from worker when a port disconnects or fails to open."""
        with self._registry_lock:
            if port in self.workers:
                del self.workers[port]
                logger.debug(f"[SerialManager] Released port {port} from registry.")
            self.failed_port_cooldown[port] = time.time()

    def disconnect_port(self, port: str) -> bool:
        """Explicitly disconnects and terminates a worker on a specific port or device_id."""
        target_worker = None
        with self._registry_lock:
            for p, worker in self.workers.items():
                if p == port or getattr(worker, "device_id", None) == port:
                    target_worker = worker
                    break
        if target_worker:
            target_worker.stop()
            return True
        return False

    def send_to_port(self, port: str, payload: Dict[str, Any]) -> bool:
        """Sends a JSON payload to a specific port if connected and authenticated."""
        line = json.dumps(payload)
        with self._registry_lock:
            worker = self.workers.get(port)
            if worker and worker.is_authenticated:
                return worker.send_line(line)
        return False

    def assign_session_to_port(
        self,
        port: str,
        session_id: Optional[str],
        title: Optional[str] = None,
        scheduled_end: Optional[int] = None,
    ) -> None:
        """Updates the tracked session running on a specific worker port."""
        with self._registry_lock:
            worker = self.workers.get(port)
            if worker:
                worker.assigned_session_id = session_id
                worker.assigned_session_title = title
                worker.assigned_session_end = scheduled_end

    def get_connected_esps(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated ESP32 devices."""
        esps = []
        with self._registry_lock:
            for port, worker in self.workers.items():
                if worker.is_authenticated and worker.device_type == "ESP32":
                    esps.append({
                        "device_type": "ESP32",
                        "port": port,
                        "device_id": getattr(worker, "device_id", port),
                        "display_name": getattr(worker, "device_name", None),
                        "is_authenticated": True,
                        "assigned_session_id": getattr(worker, "assigned_session_id", None),
                        "assigned_session_title": getattr(worker, "assigned_session_title", None),
                        "assigned_session_end": getattr(worker, "assigned_session_end", None),
                    })
        return esps

    def get_connected_phones(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated Phone devices."""
        phones = []
        with self._registry_lock:
            for port, worker in self.workers.items():
                if worker.is_authenticated and worker.device_type == "PHONE":
                    phones.append({
                        "device_type": "PHONE",
                        "port": port,
                        "device_id": getattr(worker, "device_id", port),
                        "display_name": getattr(worker, "device_name", None),
                        "is_authenticated": True,
                    })
        return phones

    def send_to_session_workers(
        self, session_id: str, payload: Dict[str, Any], device_type: str = "ESP32"
    ) -> int:
        """
        Sends payload to authenticated workers running the specific session_id.
        If no workers have assigned sessions tracked, falls back to broadcasting to all matching devices.
        Returns the count of workers successfully sent to.
        """
        target_type = device_type.strip().upper()
        line = json.dumps(payload)
        sent_count = 0
        has_any_assigned = False
        with self._registry_lock:
            for worker in self.workers.values():
                if worker.is_authenticated and worker.device_type == target_type:
                    if getattr(worker, "assigned_session_id", None) is not None:
                        has_any_assigned = True
                    if getattr(worker, "assigned_session_id", None) == session_id:
                        if worker.send_line(line):
                            sent_count += 1
            if not has_any_assigned:
                for worker in self.workers.values():
                    if worker.is_authenticated and worker.device_type == target_type:
                        if worker.send_line(line):
                            sent_count += 1
        return sent_count

    def send_to_device(self, device_type: str, payload: Dict[str, Any]) -> bool:
        """
        Sends a JSON payload to the authenticated worker matching device_type.
        Returns True if sent successfully, False if device not found/connected.
        """
        target_type = device_type.strip().upper()
        line = json.dumps(payload)
        sent = False
        with self._registry_lock:
            for worker in self.workers.values():
                if worker.is_authenticated and worker.device_type == target_type:
                    if target_type == "PHONE" and not getattr(worker, "auto_sync_enabled", False):
                        continue
                    if worker.send_line(line):
                        sent = True
        return sent

    def get_connected_devices(self) -> List[Dict[str, Any]]:
        """Returns metadata for all currently authenticated devices."""
        devices = []
        with self._registry_lock:
            for port, worker in self.workers.items():
                if worker.is_authenticated:
                    devices.append({
                        "device_type": worker.device_type,
                        "port": port,
                        "device_id": getattr(worker, "device_id", port),
                        "display_name": getattr(worker, "device_name", None),
                        "is_authenticated": True,
                        "assigned_session_id": getattr(worker, "assigned_session_id", None),
                        "assigned_session_title": getattr(worker, "assigned_session_title", None),
                        "assigned_session_end": getattr(worker, "assigned_session_end", None),
                    })
        return devices

    def stop(self) -> None:
        """Stops the port scanner and cleanly terminates all active workers in parallel."""
        logger.info("Stopping SerialManager...")
        self.stop_event.set()

        with self._registry_lock:
            workers_list = list(self.workers.values())
            for worker in workers_list:
                if hasattr(worker, "stop_event"):
                    worker.stop_event.set()
                serial_h = getattr(worker, "serial_handle", None)
                if serial_h and getattr(serial_h, "is_open", False):
                    try:
                        serial_h.cancel_read()
                    except Exception:
                        pass
                    try:
                        serial_h.close()
                    except Exception:
                        pass

        if self.scanner_thread and self.scanner_thread.is_alive():
            self.scanner_thread.join(timeout=0.1)

        if self.tcp_server_sock:
            try:
                self.tcp_server_sock.close()
            except Exception:
                pass
        if self.tcp_thread and self.tcp_thread.is_alive():
            self.tcp_thread.join(timeout=0.1)

        for worker in workers_list:
            if hasattr(worker, "join") and callable(worker.join):
                try:
                    worker.join(timeout=0.1)
                except Exception:
                    pass

        with self._registry_lock:
            self.workers.clear()
        logger.info("SerialManager stopped successfully.")
