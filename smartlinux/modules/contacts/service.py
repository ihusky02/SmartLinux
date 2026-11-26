"""Contacts data service backed by UbuntuTouchBridge."""

from __future__ import annotations

from typing import List, Optional

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.models import Contact


class ContactsService:
    """Fetches, filters, and resolves phone contacts across SmartLinux modules."""

    def __init__(self, bridge: UbuntuTouchBridge) -> None:
        self._bridge = bridge
        self._cache: List[Contact] = []

    def reload(self) -> List[Contact]:
        self._cache = self._bridge.list_contacts()
        return list(self._cache)

    def list_contacts(self, query: str = "") -> List[Contact]:
        if not self._cache:
            self.reload()
        q = query.strip().lower()
        if not q:
            return list(self._cache)
        return [
            c
            for c in self._cache
            if q in c.name.lower()
            or any(q in num.lower() for num in c.phone_numbers)
            or q in c.email.lower()
        ]

    def resolve_name(self, phone_number: str) -> str:
        if not self._cache:
            self.reload()
        clean = "".join(ch for ch in phone_number if ch.isdigit())[-9:]
        for contact in self._cache:
            for num in contact.phone_numbers:
                if clean and "".join(ch for ch in num if ch.isdigit())[-9:] == clean:
                    return contact.name
        return phone_number or "Nieznany kontakt"

    def find_by_id(self, contact_id: str) -> Optional[Contact]:
        if not self._cache:
            self.reload()
        return next((c for c in self._cache if c.id == contact_id), None)
