"""MMS business logic handling attachment validation, MIME detection, and dispatch."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import List

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.models import MmsAttachment, MmsMessage


class MmsService:
    """Manages MMS attachments and multimedia message sending through UbuntuTouchBridge."""

    MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB limit

    def __init__(self, bridge: UbuntuTouchBridge) -> None:
        self._bridge = bridge

    def create_attachment_from_path(self, file_path: str) -> MmsAttachment:
        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(f"Nie znaleziono pliku: {file_path}")
        size = path.stat().st_size
        if size > self.MAX_ATTACHMENT_BYTES:
            size_mb = size / (1024 * 1024)
            raise ValueError(f"Plik „{path.name}” ({size_mb:.1f} MB) przekracza maksymalny limit 15 MB.")
        mime_type, _ = mimetypes.guess_type(str(path))
        return MmsAttachment(
            file_path=str(path),
            file_name=path.name,
            mime_type=mime_type or "application/octet-stream",
            size_bytes=size,
        )

    def list_messages(self) -> List[MmsMessage]:
        return self._bridge.list_mms_messages()

    def send_mms(
        self,
        recipients: List[str],
        subject: str,
        body: str,
        attachments: List[MmsAttachment],
    ) -> MmsMessage:
        cleaned = [r.strip() for r in recipients if r.strip()]
        if not cleaned:
            raise ValueError("Podaj przynajmniej jednego odbiorcę MMS.")
        if not body.strip() and not attachments:
            raise ValueError("Dodaj treść wiadomości lub przynajmniej jeden załącznik.")
        return self._bridge.send_mms(cleaned, subject.strip(), body.strip(), attachments)
