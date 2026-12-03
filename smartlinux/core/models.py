"""Shared data models used across all SmartLinux modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


class CallStatus(str, Enum):
    """Represents the lifecycle state of a voice call."""

    IDLE = "idle"
    DIALING = "dialing"
    RINGING = "ringing"
    ACTIVE = "active"
    ENDED = "ended"


@dataclass
class DeviceInfo:
    """Metadata describing the connected Ubuntu Touch device."""

    device_name: str = "Ubuntu Touch (Tryb demo)"
    model: str = "Fairphone 4 / PinePhone"
    os_version: str = "Ubuntu Touch 24.04"
    ip_address: str = "127.0.0.1"
    battery_level: int = 86
    is_charging: bool = False
    is_connected: bool = True
    is_mock: bool = True


@dataclass
class Contact:
    """Represents a contact entry synchronized from Ubuntu Touch."""

    id: str
    name: str
    phone_numbers: List[str] = field(default_factory=list)
    email: str = ""

    @property
    def primary_number(self) -> str:
        return self.phone_numbers[0] if self.phone_numbers else ""

    @property
    def initials(self) -> str:
        parts = [p for p in self.name.strip().split() if p]
        if len(parts) >= 2:
            return (parts[0][0] + parts[1][0]).upper()
        if parts:
            return parts[0][0].upper()
        return "#"


@dataclass
class SmsMessage:
    """Represents a single chat message (SMS or MMS with attachments) inside a thread."""

    id: str
    phone_number: str
    body: str
    is_outgoing: bool
    timestamp: datetime = field(default_factory=datetime.now)
    attachments: List[MmsAttachment] = field(default_factory=list)
    sender_id: str = ""
    sender_name: str = ""
    subject: str = ""


@dataclass
class SmsThread:
    """Summarizes a messaging conversation thread (1-to-1 or group MMS)."""

    phone_number: str
    contact_name: str
    messages: List[SmsMessage] = field(default_factory=list)
    thread_id: str = ""
    is_group: bool = False
    participants: List[str] = field(default_factory=list)
    participant_names: List[str] = field(default_factory=list)

    @property
    def last_message_preview(self) -> str:
        if not self.messages:
            return ""
        last = self.messages[-1]
        if last.attachments:
            if last.body:
                base = f"📎 {last.body}"
            elif len(last.attachments) == 1:
                base = f"📎 {last.attachments[0].file_name}"
            else:
                base = f"📎 {len(last.attachments)} załączniki"
        elif last.body:
            base = last.body
        elif last.subject:
            base = last.subject
        else:
            base = "[MMS]"
        if self.is_group and not last.is_outgoing and last.sender_name:
            return f"{last.sender_name}: {base}"
        return base


@dataclass
class MmsAttachment:
    """Represents a media attachment sent or received via MMS."""

    file_path: str
    file_name: str
    mime_type: str
    size_bytes: int = 0
    attachment_id: str = ""
    download_url: str = ""


@dataclass
class MmsMessage:
    """Represents a multimedia message (MMS) with optional text and attachments."""

    id: str
    recipients: List[str]
    subject: str
    body: str
    attachments: List[MmsAttachment] = field(default_factory=list)
    is_outgoing: bool = True
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class CallRecord:
    """Represents an active or historical voice call."""

    phone_number: str
    contact_name: str
    status: CallStatus = CallStatus.IDLE
    is_incoming: bool = False
    started_at: datetime = field(default_factory=datetime.now)
    duration_seconds: int = 0


@dataclass
class EmojiEntry:
    """Represents an emoji item managed by the Emoji module."""

    symbol: str
    name: str
    shortcode: str
    category: str
    keywords: List[str] = field(default_factory=list)


@dataclass
class SmsDraft:
    """Represents an unsent editable SMS draft bound to a conversation thread."""

    phone_number: str
    text: str
    updated_at: datetime = field(default_factory=datetime.now)


@dataclass
class PhoneNotification:
    """Represents a notification pushed from an Ubuntu Touch application."""

    id: str
    app_id: str
    app_name: str
    title: str
    body: str
    timestamp: datetime = field(default_factory=datetime.now)
    dismissed: bool = False


@dataclass
class BluetoothHfpStatus:
    """Represents Bluetooth Hands-Free Profile (HFP) voice audio routing state."""

    available: bool = True
    connected: bool = False
    audio_routed: bool = False
    device_name: str = ""
    device_mac: str = ""
    phone_connected: bool = True
