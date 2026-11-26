"""SMS messaging service backed by UbuntuTouchBridge."""

from __future__ import annotations

from typing import List, Optional

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.models import SmsMessage, SmsThread


class SmsService:
    """Manages SMS conversation threads and message dispatch."""

    def __init__(self, bridge: UbuntuTouchBridge) -> None:
        self._bridge = bridge

    def list_threads(self, query: str = "") -> List[SmsThread]:
        threads = self._bridge.list_sms_threads()
        q = query.strip().lower()
        if not q:
            return threads
        return [
            t
            for t in threads
            if q in t.contact_name.lower()
            or q in t.phone_number.lower()
            or q in t.last_message_preview.lower()
        ]

    def find_thread(self, phone_number: str) -> Optional[SmsThread]:
        clean = "".join(ch for ch in phone_number if ch.isdigit())[-9:]
        for thread in self._bridge.list_sms_threads():
            thread_clean = "".join(ch for ch in thread.phone_number if ch.isdigit())[-9:]
            if (clean and thread_clean == clean) or thread.phone_number == phone_number:
                return thread
        return None

    def send_message(self, phone_number: str, text: str) -> SmsMessage:
        return self._bridge.send_sms(phone_number, text)
