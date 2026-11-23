"""Virtual hardware simulator for ESP32 and mobile phone communication."""

import json
from typing import Any, Dict, List, Optional

from backend.core.events import DeviceConnectionEvent, EventBus
from backend.core.time_utils import get_current_epoch
from backend.transports.dispatcher import ActionDispatcher


class MockTransport:
    """
    Simulates a serial hardware interface (ESP32 desk scanner or Mobile phone)
    without requiring physical COM ports or Bluetooth serial RFCOMM channels.
    """

    def __init__(
        self,
        device_name: str,
        dispatcher: ActionDispatcher,
        port: str = "MOCK_PORT",
        event_bus: Optional[EventBus] = None,
    ):
        self.device_name = device_name
        self.dispatcher = dispatcher
        self.port = port
        self.event_bus = event_bus
        self.is_connected = False
        self.is_authenticated = False
        self.history: List[Dict[str, Any]] = []

    def connect(self) -> None:
        """Simulates physical cable plug-in or Bluetooth connection establishment."""
        self.is_connected = True
        self.is_authenticated = False
        if self.event_bus:
            self.event_bus.publish(
                DeviceConnectionEvent(
                    device_name=self.device_name,
                    port=self.port,
                    is_connected=True,
                    timestamp=get_current_epoch(),
                )
            )

    def disconnect(self) -> None:
        """Simulates unplugging cable, walkaway out of range, or link loss."""
        self.is_connected = False
        self.is_authenticated = False
        if self.event_bus:
            self.event_bus.publish(
                DeviceConnectionEvent(
                    device_name=self.device_name,
                    port=self.port,
                    is_connected=False,
                    timestamp=get_current_epoch(),
                )
            )

    def send_raw_line(self, line: str) -> str:
        """
        Simulates receiving a line over serial and returning the response string.
        - Rejects data if the device is currently disconnected.
        - Enforces pre-handshake gating: if not authenticated, any line other
          than a valid CONN_REQ is silently dropped (returns empty string).
        """
        if not self.is_connected:
            err_dict = {
                "status": "ERROR",
                "message": f"Device '{self.device_name}' on port '{self.port}' is disconnected.",
            }
            return json.dumps(err_dict) + "\n"

        # Pre-handshake gating check
        if not self.is_authenticated:
            try:
                parsed = json.loads(line.strip())
                if not isinstance(parsed, dict) or str(parsed.get("action", "")).strip().upper() != "CONN_REQ":
                    # Silently drop unauthorized/premature lines
                    return ""
            except Exception:
                # Malformed non-JSON or bootloader noise before handshake: silently drop
                return ""

        response_str = self.dispatcher.dispatch_raw(line)
        try:
            res_json = json.loads(response_str)
            if res_json.get("status") == "AUTHENTICATED":
                self.is_authenticated = True
            self.history.append({
                "request_raw": line,
                "response_raw": response_str,
                "response_json": res_json,
            })
        except Exception:
            pass

        return response_str

    def send_action(self, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Convenience method: serializes payload to a wire JSON line,
        transmits it via send_raw_line, and parses the returned JSON string.
        Returns None if the transmission was silently dropped.
        """
        raw_in = json.dumps(payload) + "\n"
        raw_out = self.send_raw_line(raw_in)
        if not raw_out or not raw_out.strip():
            return None
        return json.loads(raw_out.strip())

    def simulate_conn_req(
        self, token: str, device_type: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Sends a CONN_REQ authentication handshake message."""
        payload = {
            "action": "CONN_REQ",
            "device_type": device_type or self.device_name,
            "token": token,
        }
        return self.send_action(payload)

    # -------------------------------------------------------------------------
    # High-Level Simulation Helpers
    # -------------------------------------------------------------------------

    def simulate_card_tap(
        self,
        rfid: Optional[str] = None,
        session_id: Optional[str] = None,
        student_serial: Optional[str] = None,
        scan_time: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Simulates a card or student scan originating from an ESP32 or phone scanner."""
        payload: Dict[str, Any] = {
            "action": "SCAN",
            "session_id": session_id,
            "student_serial": student_serial,
            "scan_time": scan_time,
            "source": self.device_name,
        }
        if rfid is not None:
            payload["rfid"] = rfid
        return self.send_action(payload)

    def simulate_student_registration(
        self,
        rfid: str,
        student_serial_number: str,
        student_name: str,
        faculty: str,
    ) -> Dict[str, Any]:
        """Simulates a mobile app registering a student card over connected link."""
        payload = {
            "action": "REGISTER_STUDENT",
            "rfid": rfid,
            "student_serial_number": student_serial_number,
            "student_name": student_name,
            "faculty": faculty,
        }
        return self.send_action(payload)

    def simulate_start_session(
        self, class_id: str, duration_hours: float = 2.0
    ) -> Dict[str, Any]:
        """Simulates a mobile app requesting to start a session."""
        payload = {
            "action": "START_SESSION",
            "class_id": class_id,
            "duration_hours": duration_hours,
        }
        return self.send_action(payload)

    def simulate_select_session(self, session_id: Optional[str]) -> Dict[str, Any]:
        """Simulates switching the selected session."""
        payload = {
            "action": "SELECT_SESSION",
            "session_id": session_id,
        }
        return self.send_action(payload)

    def simulate_phone_sync(self, sync_payload: Dict[str, Any]) -> Dict[str, Any]:
        """Simulates Phase 1 of mobile 2-way sync (SYNC_PUSH)."""
        return self.send_action(sync_payload)

    def simulate_delete_ack(
        self, deleted_confirmed: Dict[str, List[str]]
    ) -> Dict[str, Any]:
        """Simulates Phase 2 of mobile 2-way sync (DELETE_ACK)."""
        payload = {
            "action": "DELETE_ACK",
            "deleted_confirmed": deleted_confirmed,
        }
        return self.send_action(payload)
