"""Voice call state management backed by UbuntuTouchBridge."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.models import BluetoothHfpStatus, CallRecord, CallStatus


class CallsService:
    """Handles outgoing/incoming calls, rejection, Bluetooth HFP audio, and call history."""

    def __init__(self, bridge: UbuntuTouchBridge) -> None:
        self._bridge = bridge
        self.active_call: Optional[CallRecord] = None
        self.history: List[CallRecord] = []

    def dial(self, phone_number: str, contact_name: str = "") -> CallRecord:
        record = self._bridge.start_call(phone_number, contact_name)
        self.active_call = record
        self.history.insert(0, record)
        return record

    def receive_incoming(self, phone_number: str, contact_name: str = "") -> CallRecord:
        record = CallRecord(
            phone_number=phone_number,
            contact_name=contact_name or phone_number,
            status=CallStatus.RINGING,
            is_incoming=True,
            started_at=datetime.now(),
        )
        self.active_call = record
        self.history.insert(0, record)
        return record

    def answer(self) -> bool:
        if self.active_call is None:
            return False
        if self._bridge.answer_call():
            self.active_call.status = CallStatus.ACTIVE
            self.active_call.is_incoming = False
            self.active_call.started_at = datetime.now()
            return True
        return False

    def reject(self) -> bool:
        if self.active_call is None:
            return False
        self._bridge.reject_call()
        self.active_call.status = CallStatus.ENDED
        self.active_call = None
        return True

    def end_call(self) -> bool:
        if self.active_call is None:
            return False
        self._bridge.end_call()
        elapsed = int((datetime.now() - self.active_call.started_at).total_seconds())
        self.active_call.duration_seconds = max(0, elapsed)
        self.active_call.status = CallStatus.ENDED
        self.active_call = None
        return True

    def get_hfp_status(self) -> BluetoothHfpStatus:
        return self._bridge.get_bluetooth_hfp_status()

    def set_hfp_audio(self, enabled: bool) -> BluetoothHfpStatus:
        return self._bridge.set_bluetooth_hfp_audio(enabled)
