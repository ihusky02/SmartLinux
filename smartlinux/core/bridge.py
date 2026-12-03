"""Bidirectional transport abstraction between Smart-Linux Desktop and Smart-Linux Touch (Ubuntu Touch)."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from smartlinux.core.desktop_notify import detect_local_bluetooth_hfp
from smartlinux.core.models import (
    BluetoothHfpStatus,
    CallRecord,
    CallStatus,
    Contact,
    DeviceInfo,
    MmsAttachment,
    MmsMessage,
    PhoneNotification,
    SmsDraft,
    SmsMessage,
    SmsThread,
)
from smartlinux.core.skeyx import PairedKeyRecord, sign_api_request
from smartlinux.core.ws_client import SmartLinuxWebSocketClient


class UbuntuTouchBridge(ABC):
    """Abstract bidirectional transport interface for communicating with an Ubuntu Touch phone."""

    @abstractmethod
    def get_device_info(self) -> DeviceInfo:
        """Returns hardware and connection status of the paired Ubuntu Touch device."""

    @abstractmethod
    def list_contacts(self) -> List[Contact]:
        """Fetches address book entries from the phone."""

    @abstractmethod
    def list_sms_threads(self) -> List[SmsThread]:
        """Fetches SMS/MMS conversation threads."""

    @abstractmethod
    def send_sms(self, phone_number: str, text: str) -> SmsMessage:
        """Sends an SMS via the Ubuntu Touch oFono bridge."""

    @abstractmethod
    def delete_sms(self, message_id: str) -> bool:
        """Deletes a single SMS/MMS message on the phone and local cache."""

    @abstractmethod
    def delete_thread(self, phone_number: str) -> bool:
        """Deletes an entire conversation thread on the phone and local cache."""

    @abstractmethod
    def list_drafts(self) -> Dict[str, SmsDraft]:
        """Returns saved editable SMS drafts keyed by phone number."""

    @abstractmethod
    def save_draft(self, phone_number: str, text: str) -> SmsDraft:
        """Creates or updates an editable SMS draft for a thread."""

    @abstractmethod
    def delete_draft(self, phone_number: str) -> bool:
        """Removes a saved SMS draft for a thread."""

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
    def reject_call(self) -> bool:
        """Rejects a currently ringing incoming call."""

    @abstractmethod
    def end_call(self) -> bool:
        """Hangs up the active call."""

    @abstractmethod
    def list_notifications(self) -> List[PhoneNotification]:
        """Returns active notifications pushed from Ubuntu Touch apps."""

    @abstractmethod
    def dismiss_notification(self, notif_id: str) -> bool:
        """Dismisses a notification on Ubuntu Touch and locally."""

    @abstractmethod
    def get_bluetooth_hfp_status(self) -> BluetoothHfpStatus:
        """Returns current Bluetooth Hands-Free Profile (HFP) voice routing status."""

    @abstractmethod
    def set_bluetooth_hfp_audio(self, enabled: bool) -> BluetoothHfpStatus:
        """Requests routing voice call audio via Bluetooth HFP to/from the PC."""

    def download_attachment(self, download_url: str, file_name: str = "") -> Optional[str]:
        """Downloads a remote MMS attachment to local cache and returns the file path."""
        return None

    def close(self) -> None:
        """Optional cleanup hook called during application shutdown."""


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

        self._drafts: Dict[str, SmsDraft] = {}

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

        self._notifications: List[PhoneNotification] = [
            PhoneNotification(
                id="notif-demo-1",
                app_id="messaging-app",
                app_name="Ubuntu Touch · Wiadomości",
                title="Anna Kowalska",
                body="Cześć! Testujesz już Smart-Linux?",
                timestamp=now - timedelta(minutes=12),
            ),
            PhoneNotification(
                id="notif-demo-2",
                app_id="teleports.ubports",
                app_name="TELEports",
                title="Grupa Ubuntu Touch PL",
                body="Nowa aktualizacja Lomiri 24.04 jest już dostępna!",
                timestamp=now - timedelta(minutes=4),
            ),
        ]

        local_hfp = detect_local_bluetooth_hfp()
        self._hfp_status = BluetoothHfpStatus(
            available=True,
            connected=local_hfp.connected,
            audio_routed=local_hfp.audio_routed,
            device_name=local_hfp.device_name or "Fairphone 4 · Bluetooth HFP",
            device_mac=local_hfp.device_mac or "D4:6E:0E:24:04:AA",
        )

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
        self._drafts.pop(phone_number, None)
        return msg

    def delete_sms(self, message_id: str) -> bool:
        for thread in self._threads:
            for idx, msg in enumerate(thread.messages):
                if msg.id == message_id:
                    thread.messages.pop(idx)
                    return True
        return False

    def delete_thread(self, phone_number: str) -> bool:
        for idx, thread in enumerate(self._threads):
            if thread.phone_number == phone_number:
                self._threads.pop(idx)
                self._drafts.pop(phone_number, None)
                return True
        return False

    def list_drafts(self) -> Dict[str, SmsDraft]:
        return dict(self._drafts)

    def save_draft(self, phone_number: str, text: str) -> SmsDraft:
        draft = SmsDraft(phone_number=phone_number, text=text, updated_at=datetime.now())
        if text.strip():
            self._drafts[phone_number] = draft
        else:
            self._drafts.pop(phone_number, None)
        return draft

    def delete_draft(self, phone_number: str) -> bool:
        return self._drafts.pop(phone_number, None) is not None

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
            self._drafts.pop(phone_number, None)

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

    def reject_call(self) -> bool:
        return True

    def end_call(self) -> bool:
        return True

    def list_notifications(self) -> List[PhoneNotification]:
        return [n for n in self._notifications if not n.dismissed]

    def add_notification(self, notif: PhoneNotification) -> None:
        self._notifications.insert(0, notif)

    def dismiss_notification(self, notif_id: str) -> bool:
        for notif in self._notifications:
            if notif.id == notif_id:
                notif.dismissed = True
                return True
        return False

    def get_bluetooth_hfp_status(self) -> BluetoothHfpStatus:
        return self._hfp_status

    def set_bluetooth_hfp_audio(self, enabled: bool) -> BluetoothHfpStatus:
        self._hfp_status = BluetoothHfpStatus(
            available=True,
            connected=enabled or self._hfp_status.connected,
            audio_routed=enabled,
            device_name=self._hfp_status.device_name,
            device_mac=self._hfp_status.device_mac,
            phone_connected=True,
        )
        return self._hfp_status

    def reset_hfp_status(self) -> None:
        self._hfp_status = BluetoothHfpStatus(
            available=True,
            connected=False,
            audio_routed=False,
            device_name="",
            device_mac="",
            phone_connected=False,
        )


class HttpUbuntuTouchBridge(UbuntuTouchBridge):
    """HMAC-authenticated HTTP + WebSocket bridge connecting Smart-Linux Desktop to Ubuntu Touch."""

    def __init__(
        self,
        base_url: str = "",
        fallback: Optional[MockUbuntuTouchBridge] = None,
        *,
        pair_record: Optional[PairedKeyRecord] = None,
        on_push_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        on_ws_state: Optional[Callable[[bool], None]] = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._fallback = fallback or MockUbuntuTouchBridge()
        self._pair_record: Optional[PairedKeyRecord] = None
        self._on_push_event = on_push_event
        self._on_ws_state = on_ws_state
        self._ws_client: Optional[SmartLinuxWebSocketClient] = None

        if pair_record is not None:
            self.configure_pair(pair_record)

    @property
    def is_ws_connected(self) -> bool:
        return self._ws_client is not None and self._ws_client.is_connected

    @property
    def has_live_peer(self) -> bool:
        return bool(self.base_url)

    def configure_pair(
        self,
        record: Optional[PairedKeyRecord],
        *,
        start_websocket: bool = True,
    ) -> None:
        """Binds this bridge to a paired `skeyx` record and (re)starts the WebSocket event stream."""
        self.stop_websocket()
        self._pair_record = record
        if record is not None and record.peer_ip and record.peer_port > 0:
            self.base_url = f"http://{record.peer_ip}:{record.peer_port}"
            if start_websocket:
                self._ws_client = SmartLinuxWebSocketClient(
                    host=record.peer_ip,
                    port=record.peer_port,
                    path="/api/v1/events",
                    pair_id=record.pair_id,
                    auth_key=record.auth_key,
                    on_event=self._handle_ws_event,
                    on_state_change=self._handle_ws_state,
                )
                self._ws_client.start()
        else:
            self.base_url = ""
            self._fallback.reset_hfp_status()

    def stop_websocket(self) -> None:
        if self._ws_client is not None:
            self._ws_client.stop()
            self._ws_client = None

    def close(self) -> None:
        self.stop_websocket()

    def _handle_ws_state(self, connected: bool) -> None:
        if self._on_ws_state is not None:
            self._on_ws_state(connected)

    def _handle_ws_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        # Mirror incoming push events into local cache so views stay consistent
        if event_type == "notification.posted":
            notif = PhoneNotification(
                id=str(payload.get("id") or uuid.uuid4().hex[:8]),
                app_id=str(payload.get("app_id", "ubuntu-touch")),
                app_name=str(payload.get("app_name", "Ubuntu Touch")),
                title=str(payload.get("title", "")),
                body=str(payload.get("body", "")),
                timestamp=datetime.now(),
            )
            self._fallback.add_notification(notif)
        elif event_type == "notification.dismissed":
            nid = str(payload.get("id", ""))
            if nid:
                self._fallback.dismiss_notification(nid)
        elif event_type == "sms.deleted":
            mid = str(payload.get("message_id") or payload.get("id") or "")
            if mid:
                self._fallback.delete_sms(mid)
        elif event_type == "thread.deleted":
            phone = str(payload.get("phone_number") or payload.get("thread_id") or "")
            if phone:
                self._fallback.delete_thread(phone)

        if self._on_push_event is not None:
            self._on_push_event(event_type, payload)

    def _request_json(
        self,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        *,
        method: Optional[str] = None,
        timeout: float = 3.0,
    ) -> Any:
        if not self.base_url:
            raise urllib.error.URLError("No paired Ubuntu Touch peer configured.")
        http_method = (method or ("POST" if payload is not None else "GET")).upper()
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else b""
        headers: Dict[str, str] = {}
        if payload is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"

        if self._pair_record is not None:
            ts = str(int(time.time()))
            nonce = secrets.token_hex(12)
            sig = sign_api_request(self._pair_record.auth_key, http_method, path, ts, nonce, body_bytes)
            headers["X-SmartLinux-Pair-Id"] = self._pair_record.pair_id
            headers["X-SmartLinux-Timestamp"] = ts
            headers["X-SmartLinux-Nonce"] = nonce
            headers["X-SmartLinux-Signature"] = sig

        url = f"{self.base_url}{path}"
        req = urllib.request.Request(
            url,
            data=body_bytes if http_method in ("POST", "PUT", "PATCH", "DELETE") else None,
            headers=headers,
            method=http_method,
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else {}

    def get_device_info(self) -> DeviceInfo:
        try:
            raw = self._request_json("/api/v1/device/info")
            if isinstance(raw, dict):
                return DeviceInfo(
                    device_name=raw.get("deviceName", raw.get("device_name", "Ubuntu Touch")),
                    model=raw.get("model", ""),
                    os_version=raw.get("osVersion", raw.get("os_version", "Ubuntu Touch")),
                    ip_address=self.base_url,
                    battery_level=int(raw.get("batteryLevel", raw.get("battery_level", 100))),
                    is_charging=bool(raw.get("isCharging", raw.get("is_charging", False))),
                    is_connected=True,
                    is_mock=False,
                )
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.get_device_info()

    def list_contacts(self) -> List[Contact]:
        try:
            raw = self._request_json("/api/v1/contacts")
            items = raw.get("contacts", raw) if isinstance(raw, dict) else raw
            if isinstance(items, list):
                return [
                    Contact(
                        id=str(c.get("id", idx)),
                        name=str(c.get("name", "")),
                        phone_numbers=[str(p) for p in c.get("phone_numbers", c.get("phones", []))],
                        email=str(c.get("email", "")),
                    )
                    for idx, c in enumerate(items)
                ]
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.list_contacts()

    @staticmethod
    def _parse_timestamp(raw_ts: Any) -> datetime:
        if isinstance(raw_ts, str) and raw_ts.strip():
            try:
                dt = datetime.fromisoformat(raw_ts.strip().replace("Z", "+00:00"))
                if dt.tzinfo is not None:
                    return dt.astimezone().replace(tzinfo=None)
                return dt
            except ValueError:
                pass
        return datetime.now()

    @staticmethod
    def _extract_http_error(exc: Exception) -> str:
        if isinstance(exc, urllib.error.HTTPError):
            detail = exc.reason or f"HTTP {exc.code}"
            try:
                raw = exc.read().decode("utf-8", errors="replace").strip()
                if raw:
                    parsed = json.loads(raw)
                    if isinstance(parsed, dict) and parsed.get("error"):
                        detail = str(parsed["error"])
                    else:
                        detail = raw
            except Exception:
                pass
            return f"HTTP {exc.code}: {detail}"
        return str(exc)

    @staticmethod
    def _attachment_cache_path(download_url: str, file_name: str) -> Path:
        cache_dir = Path.home() / ".cache" / "smartlinux" / "attachments"
        cache_dir.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(download_url.encode("utf-8")).hexdigest()[:16]
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", Path(file_name or "attachment.bin").name)
        return cache_dir / f"{digest}_{safe_name}"

    def download_attachment(self, download_url: str, file_name: str = "") -> Optional[str]:
        if not self.base_url or not download_url:
            return None
        path = download_url if download_url.startswith("/") else f"/{download_url}"
        dest = self._attachment_cache_path(path, file_name)
        if dest.is_file() and dest.stat().st_size > 0:
            return str(dest)
        headers: Dict[str, str] = {}
        if self._pair_record is not None:
            ts = str(int(time.time()))
            nonce = secrets.token_hex(12)
            sig = sign_api_request(self._pair_record.auth_key, "GET", path, ts, nonce, b"")
            headers["X-SmartLinux-Pair-Id"] = self._pair_record.pair_id
            headers["X-SmartLinux-Timestamp"] = ts
            headers["X-SmartLinux-Nonce"] = nonce
            headers["X-SmartLinux-Signature"] = sig
        req = urllib.request.Request(f"{self.base_url}{path}", headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=15.0) as resp:
                data = resp.read()
            tmp = dest.with_suffix(dest.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return str(dest)
        except (urllib.error.URLError, TimeoutError, OSError):
            return None

    def list_sms_threads(self) -> List[SmsThread]:
        try:
            raw = self._request_json("/api/v1/sms/threads", timeout=6.0)
            items = raw.get("threads", raw) if isinstance(raw, dict) else raw
            if isinstance(items, list):
                threads: List[SmsThread] = []
                for t_item in items:
                    tid = str(t_item.get("thread_id", ""))
                    t_phone = str(t_item.get("phone_number", ""))
                    participants = [str(p) for p in (t_item.get("participants") or []) if str(p).strip()]
                    participant_names = [str(p) for p in (t_item.get("participant_names") or []) if str(p).strip()]
                    is_group = bool(t_item.get("is_group", False)) or len(participants) > 1
                    msgs: List[SmsMessage] = []
                    for m in t_item.get("messages", []):
                        atts: List[MmsAttachment] = []
                        for att in m.get("attachments") or []:
                            if not isinstance(att, dict):
                                continue
                            dl_url = str(att.get("download_url", ""))
                            fname = str(att.get("file_name", "attachment"))
                            cached_path = ""
                            if dl_url:
                                cp = self._attachment_cache_path(dl_url, fname)
                                if cp.is_file() and cp.stat().st_size > 0:
                                    cached_path = str(cp)
                            atts.append(
                                MmsAttachment(
                                    file_path=cached_path,
                                    file_name=fname,
                                    mime_type=str(att.get("mime_type", "application/octet-stream")),
                                    size_bytes=int(att.get("size_bytes", 0) or 0),
                                    attachment_id=str(att.get("id", att.get("attachment_id", ""))),
                                    download_url=dl_url,
                                )
                            )
                        msgs.append(
                            SmsMessage(
                                id=str(m.get("id", "")),
                                phone_number=str(m.get("phone_number", t_phone)),
                                body=str(m.get("body", m.get("text", ""))),
                                is_outgoing=bool(m.get("is_outgoing", False)),
                                timestamp=self._parse_timestamp(m.get("timestamp")),
                                attachments=atts,
                                sender_id=str(m.get("sender_id", "")),
                                sender_name=str(m.get("sender_name", "")),
                                subject=str(m.get("subject", "")),
                            )
                        )
                    threads.append(
                        SmsThread(
                            phone_number=t_phone,
                            contact_name=str(t_item.get("contact_name", t_phone)),
                            messages=msgs,
                            thread_id=tid,
                            is_group=is_group,
                            participants=participants,
                            participant_names=participant_names,
                        )
                    )
                return threads
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.list_sms_threads()

    def send_sms(self, phone_number: str, text: str) -> SmsMessage:
        if not self.has_live_peer:
            return self._fallback.send_sms(phone_number, text)
        try:
            raw = self._request_json(
                "/api/v1/sms/send",
                {"to": phone_number, "text": text},
                timeout=15.0,
            )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raise RuntimeError(self._extract_http_error(exc)) from exc

        data = raw if isinstance(raw, dict) else {}
        return SmsMessage(
            id=str(data.get("id") or f"sms_{uuid.uuid4().hex[:8]}"),
            phone_number=str(data.get("phone_number") or phone_number),
            body=str(data.get("body") or text),
            is_outgoing=bool(data.get("is_outgoing", True)),
            timestamp=self._parse_timestamp(data.get("timestamp")),
        )

    def delete_sms(self, message_id: str) -> bool:
        encoded = urllib.parse.quote(message_id, safe="")
        try:
            self._request_json(f"/api/v1/sms/messages/{encoded}", method="DELETE")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.delete_sms(message_id)

    def delete_thread(self, phone_number: str) -> bool:
        encoded = urllib.parse.quote(phone_number, safe="")
        try:
            self._request_json(f"/api/v1/sms/threads/{encoded}", method="DELETE")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.delete_thread(phone_number)

    def list_drafts(self) -> Dict[str, SmsDraft]:
        try:
            raw = self._request_json("/api/v1/sms/drafts")
            items = raw.get("drafts", raw) if isinstance(raw, dict) else []
            if isinstance(items, list):
                return {
                    str(d["phone_number"]): SmsDraft(
                        phone_number=str(d["phone_number"]),
                        text=str(d.get("text", "")),
                    )
                    for d in items
                    if isinstance(d, dict) and d.get("phone_number")
                }
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.list_drafts()

    def save_draft(self, phone_number: str, text: str) -> SmsDraft:
        try:
            self._request_json("/api/v1/sms/drafts", {"phone_number": phone_number, "text": text}, method="PUT")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.save_draft(phone_number, text)

    def delete_draft(self, phone_number: str) -> bool:
        encoded = urllib.parse.quote(phone_number, safe="")
        try:
            self._request_json(f"/api/v1/sms/drafts/{encoded}", method="DELETE")
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.delete_draft(phone_number)

    def list_mms_messages(self) -> List[MmsMessage]:
        return self._fallback.list_mms_messages()

    def send_mms(
        self,
        recipients: List[str],
        subject: str,
        body: str,
        attachments: List[MmsAttachment],
    ) -> MmsMessage:
        if not self.has_live_peer:
            return self._fallback.send_mms(recipients, subject, body, attachments)
        try:
            self._request_json(
                "/api/v1/mms/send",
                {
                    "recipients": recipients,
                    "subject": subject,
                    "body": body,
                    "attachments": [a.file_name for a in attachments],
                },
                timeout=20.0,
            )
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raise RuntimeError(self._extract_http_error(exc)) from exc
        return self._fallback.send_mms(recipients, subject, body, attachments)

    def start_call(self, phone_number: str, contact_name: str = "") -> CallRecord:
        if not self.has_live_peer:
            return self._fallback.start_call(phone_number, contact_name)
        try:
            self._request_json("/api/v1/calls/dial", {"number": phone_number}, timeout=10.0)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            raise RuntimeError(self._extract_http_error(exc)) from exc
        return self._fallback.start_call(phone_number, contact_name)

    def answer_call(self) -> bool:
        try:
            self._request_json("/api/v1/calls/answer", {})
            return True
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return self._fallback.answer_call()

    def reject_call(self) -> bool:
        try:
            self._request_json("/api/v1/calls/reject", {})
            return True
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return self._fallback.reject_call()

    def end_call(self) -> bool:
        try:
            self._request_json("/api/v1/calls/hangup", {})
            return True
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return self._fallback.end_call()

    def list_notifications(self) -> List[PhoneNotification]:
        try:
            raw = self._request_json("/api/v1/notifications")
            items = raw.get("notifications", raw) if isinstance(raw, dict) else raw
            if isinstance(items, list):
                return [
                    PhoneNotification(
                        id=str(n.get("id", idx)),
                        app_id=str(n.get("app_id", "ubuntu-touch")),
                        app_name=str(n.get("app_name", "Ubuntu Touch")),
                        title=str(n.get("title", "")),
                        body=str(n.get("body", "")),
                        dismissed=bool(n.get("dismissed", False)),
                    )
                    for idx, n in enumerate(items)
                ]
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.list_notifications()

    def dismiss_notification(self, notif_id: str) -> bool:
        encoded = urllib.parse.quote(notif_id, safe="")
        try:
            self._request_json(f"/api/v1/notifications/{encoded}/dismiss", {})
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return self._fallback.dismiss_notification(notif_id)

    def get_bluetooth_hfp_status(self) -> BluetoothHfpStatus:
        if not self.has_live_peer:
            return BluetoothHfpStatus(
                available=True,
                connected=False,
                audio_routed=False,
                device_name="",
                device_mac="",
                phone_connected=False,
            )
        try:
            raw = self._request_json("/api/v1/bluetooth/hfp")
            if isinstance(raw, dict):
                available = bool(raw.get("available", True))
                connected = bool(raw.get("connected", False)) and available
                audio_routed = bool(raw.get("audio_routed", False)) and connected
                return BluetoothHfpStatus(
                    available=available,
                    connected=connected,
                    audio_routed=audio_routed,
                    device_name=str(raw.get("device_name", "")) if connected else "",
                    device_mac=str(raw.get("device_mac", "")) if connected else "",
                    phone_connected=True,
                )
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return BluetoothHfpStatus(
            available=True,
            connected=False,
            audio_routed=False,
            device_name="",
            device_mac="",
            phone_connected=False,
        )

    def set_bluetooth_hfp_audio(self, enabled: bool) -> BluetoothHfpStatus:
        if not self.has_live_peer:
            return BluetoothHfpStatus(
                available=True,
                connected=False,
                audio_routed=False,
                device_name="",
                device_mac="",
                phone_connected=False,
            )
        try:
            raw = self._request_json("/api/v1/bluetooth/hfp/route", {"enabled": enabled})
            if isinstance(raw, dict):
                available = bool(raw.get("available", True))
                connected = bool(raw.get("connected", enabled)) and available
                audio_routed = bool(raw.get("audio_routed", enabled)) and connected
                return BluetoothHfpStatus(
                    available=available,
                    connected=connected,
                    audio_routed=audio_routed,
                    device_name=str(raw.get("device_name", "")) if connected else "",
                    device_mac=str(raw.get("device_mac", "")) if connected else "",
                    phone_connected=True,
                )
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            pass
        return BluetoothHfpStatus(
            available=True,
            connected=False,
            audio_routed=False,
            device_name="",
            device_mac="",
            phone_connected=False,
        )
