"""Linux desktop system-tray notification bridge and local Bluetooth HFP probe."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from smartlinux.core.models import BluetoothHfpStatus, PhoneNotification


class DesktopNotificationSink:
    """Forwards Ubuntu Touch phone notifications to the Linux desktop notification tray.

    Uses Gio.Notification (integrated with GNOME/KDE/Snap desktop portals) with
    automatic withdrawal when notifications are dismissed on either device.
    """

    def __init__(self, gio_app: Optional[Any] = None) -> None:
        self._app = gio_app
        self._active_ids: Dict[str, str] = {}

    def attach_app(self, gio_app: Any) -> None:
        self._app = gio_app

    def show_notification(self, notif: PhoneNotification) -> bool:
        """Publishes a phone notification into the Linux desktop notification tray."""
        if self._app is None:
            return False
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio

            gnotif = Gio.Notification.new(f"{notif.app_name}: {notif.title}")
            gnotif.set_body(notif.body)
            gnotif.set_icon(Gio.ThemedIcon.new("phone-symbolic"))
            gnotif.set_priority(Gio.NotificationPriority.NORMAL)

            desktop_id = f"smartlinux-ut-{notif.id}"
            self._app.send_notification(desktop_id, gnotif)
            self._active_ids[notif.id] = desktop_id
            return True
        except Exception:
            return False

    def show_incoming_call(self, contact_name: str, phone_number: str) -> bool:
        """Publishes a high-priority incoming call notification to the Linux desktop tray."""
        if self._app is None:
            return False
        try:
            import gi

            gi.require_version("Gio", "2.0")
            from gi.repository import Gio

            gnotif = Gio.Notification.new(f"Połączenie przychodzące: {contact_name}")
            gnotif.set_body(phone_number)
            gnotif.set_icon(Gio.ThemedIcon.new("call-start-symbolic"))
            gnotif.set_priority(Gio.NotificationPriority.URGENT)
            self._app.send_notification("smartlinux-ut-incoming-call", gnotif)
            return True
        except Exception:
            return False

    def withdraw_notification(self, notif_id: str) -> None:
        """Removes a previously posted notification from the Linux desktop tray."""
        desktop_id = self._active_ids.pop(notif_id, f"smartlinux-ut-{notif_id}")
        if self._app is None:
            return
        try:
            self._app.withdraw_notification(desktop_id)
        except Exception:
            pass

    def withdraw_incoming_call(self) -> None:
        if self._app is None:
            return
        try:
            self._app.withdraw_notification("smartlinux-ut-incoming-call")
        except Exception:
            pass


def detect_local_bluetooth_hfp() -> BluetoothHfpStatus:
    """Inspects local Linux Bluetooth/PipeWire state for Hands-Free Profile (HFP) readiness."""
    bt_dir = Path("/sys/class/bluetooth")
    has_adapter = bt_dir.is_dir() and any(bt_dir.iterdir())

    if not has_adapter:
        return BluetoothHfpStatus(available=False, connected=False, audio_routed=False)

    # Check if PipeWire/PulseAudio reports an active Bluetooth HFP/HSP card
    pactl = shutil.which("pactl")
    if pactl:
        try:
            res = subprocess.run(
                [pactl, "list", "cards", "short"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            for line in res.stdout.splitlines():
                if "bluez_card." in line:
                    parts = line.split()
                    card_name = parts[1] if len(parts) > 1 else ""
                    mac = card_name.removeprefix("bluez_card.").replace("_", ":").upper()
                    return BluetoothHfpStatus(
                        available=True,
                        connected=True,
                        audio_routed=True,
                        device_name="Bluetooth HFP (Ubuntu Touch)",
                        device_mac=mac,
                    )
        except Exception:
            pass

    return BluetoothHfpStatus(available=True, connected=False, audio_routed=False)
