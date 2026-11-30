"""Transport abstraction between SmartLinux Desktop and the future Ubuntu Touch companion daemon."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import List

from smartlinux.core.models import (
    CallRecord,
    CallStatus,
    Contact,
    DeviceInfo,
    MmsAttachment,
    MmsMessage,
    SmsMessage,
    SmsThread,
)


class UbuntuTouchBridge(ABC):
    """Abstract transport interface for communicating with an Ubuntu Touch phone."""

    @abstractmethod
    def get_device_info(self) -> DeviceInfo:
        """Returns hardware and connection status of the paired Ubuntu Touch device."""

    @abstractmethod
    def list_contacts(self) -> List[Contact]:
        """Fetches address book entries from the phone."""

    @abstractmethod
    def list_sms_threads(self) -> List[SmsThread]:
        """Fetches SMS conversation threads."""

    @abstractmethod
    def send_sms(self, phone_number: str, text: str) -> SmsMessage:
        """Sends an SMS via the Ubuntu Touch oFono bridge."""

    @abstractmethod
    def list_mms_messages(self) -> List[MmsMessage]:
        """Fetches MMS history."""

    @abstractmethod
    def send_mms(
        self,
        recipients: List[str],
        subject: str,
        body: str,
        attachments: List[MmsAttachment],
    ) -> MmsMessage:
        """Sends an MMS via the Ubuntu Touch nuntium bridge."""

    @abstractmethod
    def start_call(self, phone_number: str, contact_name: str = "") -> CallRecord:
        """Initiates a voice call through Ubuntu Touch oFono VoiceCallManager."""

    @abstractmethod
    def answer_call(self) -> bool:
        """Answers a currently ringing incoming call."""

    @abstractmethod
    def end_call(self) -> bool:
        """Hangs up or rejects the active call."""


class MockUbuntuTouchBridge(UbuntuTouchBridge):
    """In-memory Ubuntu Touch simulator allowing full offline testing of all desktop modules."""

    def __init__(self) -> None:
        self._device_info = DeviceInfo(
            device_name="Ubuntu Touch (Symulator)",
            model="Fairphone 4 · Lomiri",
            os_version="Ubuntu Touch 24.04",
            ip_address="Tryb lokalny (Demo)",
            battery_level=88,
            is_charging=False,
            is_connected=True,
            is_mock=True,
        )

        self._contacts: List[Contact] = [
            Contact(id="c1", name="Anna Kowalska", phone_numbers=["+48 601 234 567", "+48 502 111 222"], email="anna@example.com"),
            Contact(id="c2", name="Marek Nowak", phone_numbers=["+48 690 888 111"], email="marek@example.com"),
            Contact(id="c3", name="Kasia Wiśniewska", phone_numbers=["+48 515 333 444"]),
            Contact(id="c4", name="Piotr Zieliński", phone_numbers=["+48 721 555 999", "+48 32 100 20 30"]),
            Contact(id="c5", name="Serwis Ubuntu Touch", phone_numbers=["+48 600 000 024"]),
        ]

        now = datetime.now()
        self._threads: List[SmsThread] = [
            SmsThread(
                phone_number="+48 601 234 567",
                contact_name="Anna Kowalska",
                messages=[
                    SmsMessage("m1", "+48 601 234 567", "Cześć! Testujesz już Smart-Linux?", False, now - timedelta(minutes=18)),
                    SmsMessage("m2", "+48 601 234 567", "Tak! Moduły SMS, MMS, Połączenia i Emoji działają super 😊", True, now - timedelta(minutes=15)),
                ],
            ),
            SmsThread(
                phone_number="+48 690 888 111",
                contact_name="Marek Nowak",
                messages=[
                    SmsMessage("m3", "+48 690 888 111", "Jak będziesz miał telefon z Ubuntu Touch, podepniemy prawdziwy mostek oFono!", False, now - timedelta(hours=2)),
                ],
            ),
        ]

        self._mms_messages: List[MmsMessage] = [
            MmsMessage(
                id="mms1",
                recipients=["+48 601 234 567"],
                subject="Zrzut ekranu Smart-Linux",
                body="Przykładowy MMS testowy w module MMS 🚀",
                attachments=[],
                is_outgoing=True,
                timestamp=now - timedelta(hours=1),
            )
        ]

    def get_device_info(self) -> DeviceInfo:
        return self._device_info

    def list_contacts(self) -> List[Contact]:
        return list(self._contacts)

    def list_sms_threads(self) -> List[SmsThread]:
        return list(self._threads)

    def send_sms(self, phone_number: str, text: str) -> SmsMessage:
        msg = SmsMessage(
            id=str(uuid.uuid4())[:8],
            phone_number=phone_number,
            body=text,
            is_outgoing=True,
            timestamp=datetime.now(),
        )
        thread = next((t for t in self._threads if t.phone_number == phone_number), None)
        if thread is None:
            contact = next((c for c in self._contacts if phone_number in c.phone_numbers), None)
            thread = SmsThread(
                phone_number=phone_number,
                contact_name=contact.name if contact else phone_number,
                messages=[],
            )
            self._threads.insert(0, thread)
        thread.messages.append(msg)
        return msg

    def list_mms_messages(self) -> List[MmsMessage]:
        return list(self._mms_messages)

    def send_mms(
        self,
        recipients: List[str],
        subject: str,
        body: str,
        attachments: List[MmsAttachment],
    ) -> MmsMessage:
        now = datetime.now()
        mms = MmsMessage(
            id=str(uuid.uuid4())[:8],
            recipients=list(recipients),
            subject=subject,
            body=body,
            attachments=list(attachments),
            is_outgoing=True,
            timestamp=now,
        )
        self._mms_messages.insert(0, mms)

        for phone_number in recipients:
            msg = SmsMessage(
                id=str(uuid.uuid4())[:8],
                phone_number=phone_number,
                body=body,
                is_outgoing=True,
                timestamp=now,
                attachments=list(attachments),
            )
            thread = next((t for t in self._threads if t.phone_number == phone_number), None)
            if thread is None:
                contact = next((c for c in self._contacts if phone_number in c.phone_numbers), None)
                thread = SmsThread(
                    phone_number=phone_number,
                    contact_name=contact.name if contact else phone_number,
                    messages=[],
                )
                self._threads.insert(0, thread)
            thread.messages.append(msg)

        return mms

    def start_call(self, phone_number: str, contact_name: str = "") -> CallRecord:
        return CallRecord(
            phone_number=phone_number,
            contact_name=contact_name or phone_number,
            status=CallStatus.ACTIVE,
            is_incoming=False,
            started_at=datetime.now(),
        )

    def answer_call(self) -> bool:
        return True

    def end_call(self) -> bool:
        return True


class HttpUbuntuTouchBridge(UbuntuTouchBridge):
    """HTTP/JSON transport stub ready for the future Ubuntu Touch companion bridge daemon."""

    def __init__(self, base_url: str, fallback: UbuntuTouchBridge | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self._fallback = fallback or MockUbuntuTouchBridge()

    def _request_json(self, path: str, payload: dict | None = None) -> dict | list:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data else {}
        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_device_info(self) -> DeviceInfo:
        try:
            raw = self._request_json("/api/v1/device/info")
            if isinstance(raw, dict):
                return DeviceInfo(
                    device_name=raw.get("deviceName", "Ubuntu Touch"),
                    model=raw.get("model", ""),
                    os_version=raw.get("osVersion", "Ubuntu Touch"),
                    ip_address=self.base_url,
                    battery_level=int(raw.get("batteryLevel", 100)),
                    is_charging=bool(raw.get("isCharging", False)),
                    is_connected=True,
                    is_mock=False,
                )
        except (urllib.error.URLError, TimeoutError, ValueError):
            pass
        return self._fallback.get_device_info()

    def list_contacts(self) -> List[Contact]:
        return self._fallback.list_contacts()

    def list_sms_threads(self) -> List[SmsThread]:
        return self._fallback.list_sms_threads()

    def send_sms(self, phone_number: str, text: str) -> SmsMessage:
        try:
            self._request_json("/api/v1/sms/send", {"to": phone_number, "text": text})
        except (urllib.error.URLError, TimeoutError):
            pass
        return self._fallback.send_sms(phone_number, text)

    def list_mms_messages(self) -> List[MmsMessage]:
        return self._fallback.list_mms_messages()

    def send_mms(
        self,
        recipients: List[str],
        subject: str,
        body: str,
        attachments: List[MmsAttachment],
    ) -> MmsMessage:
        try:
            self._request_json(
                "/api/v1/mms/send",
                {
                    "recipients": recipients,
                    "subject": subject,
                    "body": body,
                    "attachments": [a.file_name for a in attachments],
                },
            )
        except (urllib.error.URLError, TimeoutError):
            pass
        return self._fallback.send_mms(recipients, subject, body, attachments)

    def start_call(self, phone_number: str, contact_name: str = "") -> CallRecord:
        try:
            self._request_json("/api/v1/calls/dial", {"number": phone_number})
        except (urllib.error.URLError, TimeoutError):
            pass
        return self._fallback.start_call(phone_number, contact_name)

    def answer_call(self) -> bool:
        try:
            self._request_json("/api/v1/calls/answer", {})
            return True
        except (urllib.error.URLError, TimeoutError):
            return self._fallback.answer_call()

    def end_call(self) -> bool:
        try:
            self._request_json("/api/v1/calls/hangup", {})
            return True
        except (urllib.error.URLError, TimeoutError):
            return self._fallback.end_call()
