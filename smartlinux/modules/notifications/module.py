"""GTK4 / Libadwaita Notifications SmartModule synced with Linux desktop notification tray."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from smartlinux.core.desktop_notify import DesktopNotificationSink
from smartlinux.core.i18n import t
from smartlinux.core.icons import create_notifications_circle_image
from smartlinux.core.models import PhoneNotification
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext


class NotificationsModule(SmartModule):
    """Receives Ubuntu Touch app notifications and forwards them to the Linux system tray."""

    module_id = "notifications"
    title = "Powiadomienia"
    icon_name = "preferences-system-notifications-symbolic"
    order = 35
    show_in_navigation = True

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self._sink = DesktopNotificationSink()
        self._forward_to_tray = True
        self._dnd_enabled = False
        self._list_box: Optional[Gtk.Box] = None
        self._count_lbl: Optional[Gtk.Label] = None

    def get_title(self) -> str:
        return t("nav.notifications")

    def create_icon_widget(self, size: int = 22) -> Gtk.Widget:
        return create_notifications_circle_image(size)

    @property
    def sink(self) -> DesktopNotificationSink:
        return self._sink

    def on_initialize(self) -> None:
        self.context.events.subscribe("notification.posted", self._on_notification_posted)
        self.context.events.subscribe("notification.dismissed", self._on_notification_dismissed)

    def _ensure_sink_attached(self) -> None:
        win = self.context.get_window()
        if win is not None:
            app = win.get_application()
            if app is not None:
                self._sink.attach_app(app)

    def _on_notification_posted(self, notification: Optional[PhoneNotification] = None, **_payload: object) -> None:
        self._ensure_sink_attached()
        if notification is not None and self._forward_to_tray and not self._dnd_enabled:
            self._sink.show_notification(notification)
        self._render_notifications()

    def _on_notification_dismissed(self, notif_id: str = "", **_payload: object) -> None:
        self._ensure_sink_attached()
        if notif_id:
            self._sink.withdraw_notification(notif_id)
        self._render_notifications()

    def build_view(self) -> Gtk.Widget:
        self._ensure_sink_attached()

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(24)
        root.set_margin_end(24)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Header row
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_hexpand(True)
        title = Gtk.Label(label=t("notif.header"), xalign=0)
        title.add_css_class("title-2")
        sub = Gtk.Label(label=t("notif.subtitle"), xalign=0, wrap=True)
        sub.add_css_class("smart-muted")
        title_col.append(title)
        title_col.append(sub)
        hdr.append(title_col)

        sim_btn = Gtk.Button(label=t("notif.simulate_btn"))
        sim_btn.add_css_class("suggested-action")
        sim_btn.set_valign(Gtk.Align.CENTER)
        sim_btn.connect("clicked", lambda _b: self._simulate_phone_notification())
        hdr.append(sim_btn)

        clear_btn = Gtk.Button(label=t("notif.clear_all_btn"))
        clear_btn.set_valign(Gtk.Align.CENTER)
        clear_btn.connect("clicked", lambda _b: self._clear_all())
        hdr.append(clear_btn)
        root.append(hdr)

        # Controls card: Linux system tray forwarding & Do Not Disturb
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        controls.add_css_class("smart-card")

        fwd_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fwd_box.set_hexpand(True)
        fwd_lbl = Gtk.Label(label=t("notif.forward_tray_label"), xalign=0, wrap=True)
        fwd_lbl.set_hexpand(True)
        fwd_sw = Gtk.Switch()
        fwd_sw.set_active(self._forward_to_tray)
        fwd_sw.set_valign(Gtk.Align.CENTER)
        fwd_sw.connect("state-set", self._on_forward_toggled)
        fwd_box.append(fwd_lbl)
        fwd_box.append(fwd_sw)
        controls.append(fwd_box)

        dnd_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        dnd_lbl = Gtk.Label(label=t("notif.dnd_label"), xalign=0)
        dnd_sw = Gtk.Switch()
        dnd_sw.set_active(self._dnd_enabled)
        dnd_sw.set_valign(Gtk.Align.CENTER)
        dnd_sw.connect("state-set", self._on_dnd_toggled)
        dnd_box.append(dnd_lbl)
        dnd_box.append(dnd_sw)
        controls.append(dnd_box)

        root.append(controls)

        self._count_lbl = Gtk.Label(label="", xalign=0)
        self._count_lbl.add_css_class("smart-muted")
        root.append(self._count_lbl)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        scroll.set_child(self._list_box)
        root.append(scroll)

        self._render_notifications()
        return root

    def on_activated(self) -> None:
        self._render_notifications()

    def _on_forward_toggled(self, _sw: Gtk.Switch, active: bool) -> bool:
        self._forward_to_tray = active
        return False

    def _on_dnd_toggled(self, _sw: Gtk.Switch, active: bool) -> bool:
        self._dnd_enabled = active
        return False

    def _simulate_phone_notification(self) -> None:
        self._ensure_sink_attached()
        notif = PhoneNotification(
            id=f"sim-{uuid.uuid4().hex[:6]}",
            app_id="ubports.demo",
            app_name="Ubuntu Touch · Lomiri",
            title=t("notif.sim_title"),
            body=t("notif.sim_body"),
            timestamp=datetime.now(),
        )
        # Store in fallback/mock bridge when available
        bridge = self.context.bridge
        if hasattr(bridge, "add_notification"):
            bridge.add_notification(notif)  # type: ignore[attr-defined]
        elif hasattr(bridge, "_fallback") and hasattr(bridge._fallback, "add_notification"):
            bridge._fallback.add_notification(notif)  # type: ignore[attr-defined]

        self.context.events.publish("notification.posted", notification=notif)
        self.context.notify_toast(t("notif.sent_to_tray_toast"))

    def _dismiss_one(self, notif_id: str) -> None:
        self._ensure_sink_attached()
        self.context.bridge.dismiss_notification(notif_id)
        self._sink.withdraw_notification(notif_id)
        self._render_notifications()
        self.context.notify_toast(t("notif.dismissed_toast"))

    def _clear_all(self) -> None:
        self._ensure_sink_attached()
        items = self.context.bridge.list_notifications()
        for item in items:
            self.context.bridge.dismiss_notification(item.id)
            self._sink.withdraw_notification(item.id)
        self._render_notifications()
        if items:
            self.context.notify_toast(t("notif.cleared_all_toast", count=len(items)))

    def _render_notifications(self) -> None:
        if self._list_box is None:
            return
        while (child := self._list_box.get_first_child()) is not None:
            self._list_box.remove(child)

        items = self.context.bridge.list_notifications()
        if self._count_lbl is not None:
            self._count_lbl.set_label(t("notif.active_count", count=len(items)))

        if not items:
            empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            empty_card.add_css_class("smart-subtle-card")
            e1 = Gtk.Label(label=t("notif.empty_title"), xalign=0)
            e1.add_css_class("heading")
            e2 = Gtk.Label(label=t("notif.empty_desc"), xalign=0, wrap=True)
            e2.add_css_class("smart-muted")
            empty_card.append(e1)
            empty_card.append(e2)
            self._list_box.append(empty_card)
            return

        for notif in items:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            card.add_css_class("smart-card")

            icon = Gtk.Image.new_from_icon_name("preferences-system-notifications-symbolic")
            icon.set_pixel_size(24)
            icon.set_valign(Gtk.Align.START)
            card.append(icon)

            body_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            body_col.set_hexpand(True)

            meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            app_lbl = Gtk.Label(label=notif.app_name, xalign=0)
            app_lbl.add_css_class("smart-status-pill")
            ts_lbl = Gtk.Label(label=notif.timestamp.strftime("%H:%M"), xalign=1)
            ts_lbl.add_css_class("smart-muted")
            ts_lbl.set_hexpand(True)
            meta_row.append(app_lbl)
            meta_row.append(ts_lbl)
            body_col.append(meta_row)

            t_lbl = Gtk.Label(label=notif.title, xalign=0, wrap=True)
            t_lbl.add_css_class("heading")
            b_lbl = Gtk.Label(label=notif.body, xalign=0, wrap=True)
            b_lbl.add_css_class("smart-muted")
            body_col.append(t_lbl)
            body_col.append(b_lbl)
            card.append(body_col)

            dismiss_btn = Gtk.Button(label=t("notif.dismiss_btn"))
            dismiss_btn.set_valign(Gtk.Align.CENTER)
            dismiss_btn.connect("clicked", lambda _b, nid=notif.id: self._dismiss_one(nid))
            card.append(dismiss_btn)

            self._list_box.append(card)
