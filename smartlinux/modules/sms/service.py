"""SMS messaging service backed by UbuntuTouchBridge."""

from __future__ import annotations

from typing import Dict, List, Optional

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.models import SmsDraft, SmsMessage, SmsThread


class SmsService:
    """Manages SMS conversation threads, editable drafts, message deletion, and dispatch."""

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
            or any(q in p.lower() for p in t.participants)
            or any(q in pn.lower() for pn in t.participant_names)
        ]

    def find_thread(self, phone_number: str) -> Optional[SmsThread]:
        clean = "".join(ch for ch in phone_number if ch.isdigit())[-9:]
        for thread in self._bridge.list_sms_threads():
            if thread.is_group:
                continue
            thread_clean = "".join(ch for ch in thread.phone_number if ch.isdigit())[-9:]
            if (clean and thread_clean == clean) or thread.phone_number == phone_number:
                return thread
        return None

    def find_thread_by_key(self, thread_id: str = "", phone_number: str = "") -> Optional[SmsThread]:
        threads = self._bridge.list_sms_threads()
        if thread_id:
            for thread in threads:
                if thread.thread_id and thread.thread_id == thread_id:
                    return thread
        if phone_number:
            clean = "".join(ch for ch in phone_number if ch.isdigit())[-9:]
            for thread in threads:
                if thread.is_group:
                    continue
                thread_clean = "".join(ch for ch in thread.phone_number if ch.isdigit())[-9:]
                if (clean and thread_clean == clean) or thread.phone_number == phone_number:
                    return thread
        return None

    def download_attachment(self, download_url: str, file_name: str = "") -> Optional[str]:
        return self._bridge.download_attachment(download_url, file_name)

    def send_message(self, phone_number: str, text: str) -> SmsMessage:
        return self._bridge.send_sms(phone_number, text)

    def delete_message(self, message_id: str) -> bool:
        return self._bridge.delete_sms(message_id)

    def delete_thread(self, phone_number: str) -> bool:
        return self._bridge.delete_thread(phone_number)

    def list_drafts(self) -> Dict[str, SmsDraft]:
        return self._bridge.list_drafts()

    def get_draft_text(self, phone_number: str) -> str:
        draft = self._bridge.list_drafts().get(phone_number)
        return draft.text if draft is not None else ""

    def save_draft(self, phone_number: str, text: str) -> SmsDraft:
        return self._bridge.save_draft(phone_number, text)

    def delete_draft(self, phone_number: str) -> bool:
        return self._bridge.delete_draft(phone_number)
