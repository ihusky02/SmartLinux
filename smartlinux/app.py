"""Main GTK4 / Libadwaita desktop shell assembling all SmartLinux feature modules."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Dict, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from smartlinux.core.bridge import HttpUbuntuTouchBridge, MockUbuntuTouchBridge, UbuntuTouchBridge
from smartlinux.core.i18n import set_language, t
from smartlinux.core.icons import create_linux_phone_image, register_app_icons
from smartlinux.core.models import DeviceInfo, PhoneNotification
from smartlinux.core.registry import AppContext, EventBus, ModuleRegistry
from smartlinux.core.settings import AVAILABLE_THEMES, AppSettings
from smartlinux.modules.calls.module import CallsModule
from smartlinux.modules.contacts.module import ContactsModule
from smartlinux.modules.emoji.module import EmojiModule
from smartlinux.modules.mms.module import MmsModule
from smartlinux.modules.notifications.module import NotificationsModule
from smartlinux.modules.pairing.module import PairingModule
from smartlinux.modules.settings.module import SettingsModule
from smartlinux.modules.sms.module import SmsModule


class SmartLinuxWindow(Adw.ApplicationWindow):
    """Main modular desktop window with left navigation sidebar and live Ubuntu Touch status."""

    BATTERY_POLL_INTERVAL_SECONDS = 60

    def __init__(self, app: Adw.Application, bridge: UbuntuTouchBridge) -> None:
        super().__init__(application=app, title="Smart-Linux")
        self.set_default_size(1140, 720)
        self.add_css_class("smartlinux-window")

        self._bridge = bridge
        self._events = EventBus()
        self._registry = ModuleRegistry()
        self._nav_buttons: Dict[str, Gtk.Button] = {}
        self._is_dark_mode = False
        self._battery_poll_timer_id: Optional[int] = None
        self._device_poll_in_flight = False
        self._last_device_info: Optional[DeviceInfo] = None

        self._toast_overlay = Adw.ToastOverlay()
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_hexpand(True)
        self._stack.set_vexpand(True)

        self._context = AppContext(
            bridge=self._bridge,
            events=self._events,
            registry=self._registry,
            notify_toast=self.show_toast,
            navigate_to=self.navigate_to,
            get_window=lambda: self,
        )

        # Register all independent feature modules
        for module_cls in (
            SmsModule,
            MmsModule,
            CallsModule,
            ContactsModule,
            NotificationsModule,
            EmojiModule,
            PairingModule,
            SettingsModule,
        ):
            self._registry.register(module_cls(self._context))

        self._registry.initialize_all()

        settings_mod = self._registry.get_typed(SettingsModule)
        if settings_mod is not None:
            set_language(settings_mod.current_settings.language)

        if isinstance(self._bridge, HttpUbuntuTouchBridge):
            self._bridge._on_push_event = self.handle_push_event
            self._bridge._on_ws_state = self.handle_ws_state
        self._sync_bridge_with_paired_record()

        self._build_layout()
        self._events.subscribe("device.paired", self._on_device_paired)
        self._events.subscribe("device.unpaired", self._on_device_unpaired)
        self._events.subscribe("appearance.changed", self._on_appearance_changed)
        self._events.subscribe("language.changed", self._on_language_changed)
        Adw.StyleManager.get_default().connect("notify::dark", self._on_system_dark_changed)

        if settings_mod is not None:
            self.apply_appearance(settings_mod.current_settings)
        self._refresh_sidebar_device()
        self._start_battery_polling()

        # Open SMS module by default
        self.navigate_to("sms")

    def _build_layout(self) -> None:
        self._nav_buttons = {}
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_hexpand(True)
        self._stack.set_vexpand(True)

        for module in self._registry.navigation_modules():
            widget = module.build_view()
            self._stack.add_named(widget, module.module_id)

        root_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        header_bar = Adw.HeaderBar()
        header_bar.add_css_class("smart-topbar")
        root_vbox.append(header_bar)

        main_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        main_hbox.set_hexpand(True)
        main_hbox.set_vexpand(True)

        # Left sidebar: brand, Ubuntu Touch device card with Linux phone icon, and vertical navigation
        main_hbox.append(self._build_sidebar())

        # Right workspace: active module surface using full height
        workspace = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        workspace.set_hexpand(True)
        workspace.set_vexpand(True)

        content_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content_wrap.add_css_class("smart-content-surface")
        content_wrap.set_hexpand(True)
        content_wrap.set_vexpand(True)
        content_wrap.append(self._stack)
        workspace.append(content_wrap)

        main_hbox.append(workspace)
        root_vbox.append(main_hbox)

        self._toast_overlay.set_child(root_vbox)
        self.set_content(self._toast_overlay)

    def _build_sidebar(self) -> Gtk.Widget:
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        sidebar.add_css_class("smart-sidebar")
        sidebar.set_size_request(264, -1)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        inner.set_margin_top(16)
        inner.set_margin_bottom(14)
        inner.set_margin_start(14)
        inner.set_margin_end(14)
        inner.set_vexpand(True)

        # Brand Header
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        brand_icon = create_linux_phone_image(30)
        brand_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        b_title = Gtk.Label(label="Smart-Linux", xalign=0)
        b_title.add_css_class("title-3")
        b_sub = Gtk.Label(label=t("app.subtitle"), xalign=0)
        b_sub.add_css_class("smart-muted")
        brand_text.append(b_title)
        brand_text.append(b_sub)
        brand.append(brand_icon)
        brand.append(brand_text)
        inner.append(brand)

        # Connected Ubuntu Touch Device Card with Linux Tux smartphone icon
        device = self._last_device_info or self._bridge.get_device_info()
        self._last_device_info = device

        dev_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dev_card.add_css_class("smart-device-card")

        phone_art = create_linux_phone_image(62)
        phone_art.set_valign(Gtk.Align.CENTER)
        dev_card.append(phone_art)

        dev_meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        dev_meta.set_hexpand(True)
        dev_meta.set_valign(Gtk.Align.CENTER)

        self._dev_name_lbl = Gtk.Label(label=device.device_name, xalign=0)
        self._dev_name_lbl.add_css_class("heading")
        self._dev_name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        dev_meta.append(self._dev_name_lbl)

        self._dev_status_pill = Gtk.Label(
            label=t("app.status.connected") if device.is_connected else t("app.status.disconnected")
        )
        self._dev_status_pill.add_css_class("smart-status-pill")
        self._dev_status_pill.set_halign(Gtk.Align.START)
        dev_meta.append(self._dev_status_pill)

        self._dev_battery_lbl = Gtk.Label(
            label=self._format_battery_label(device.battery_level, device.is_charging),
            xalign=0,
        )
        self._dev_battery_lbl.add_css_class("smart-battery-label")
        dev_meta.append(self._dev_battery_lbl)

        dev_card.append(dev_meta)
        inner.append(dev_card)

        # Left-side vertical navigation menu
        nav_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        nav_box.set_margin_top(2)
        for module in self._registry.navigation_modules():
            btn = Gtk.Button()
            btn.add_css_class("flat")
            btn.add_css_class("smart-nav-btn")
            btn.add_css_class("smart-sidebar-nav-btn")
            btn.set_hexpand(True)

            btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
            btn_box.set_hexpand(True)
            icon_widget = module.create_icon_widget(24)
            btn_box.append(icon_widget)

            lbl = Gtk.Label(label=module.get_title(), xalign=0)
            lbl.set_hexpand(True)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            btn_box.append(lbl)

            btn.set_child(btn_box)
            btn.connect("clicked", lambda _b, mid=module.module_id: self.navigate_to(mid))
            self._nav_buttons[module.module_id] = btn
            nav_box.append(btn)
        inner.append(nav_box)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        inner.append(spacer)

        sidebar.append(inner)
        return sidebar

    def _on_appearance_changed(self, settings: Optional[AppSettings] = None, **_payload: object) -> None:
        if settings is not None:
            self.apply_appearance(settings)

    def _on_language_changed(self, language: str = "", **_payload: object) -> None:
        if not language:
            return
        pack = set_language(language)
        active_tab = self._stack.get_visible_child_name() or "settings"
        self._build_layout()
        self._refresh_sidebar_device()
        self.navigate_to(active_tab)
        self.show_toast(t("settings.language_changed_toast", language=pack.native_name))

    def _on_system_dark_changed(self, style_mgr: Adw.StyleManager, _pspec: object) -> None:
        settings_mod = self._registry.get_typed(SettingsModule)
        if settings_mod is not None and settings_mod.current_settings.color_scheme == "system":
            self._set_dark_css(style_mgr.get_dark())

    def _set_dark_css(self, is_dark: bool) -> None:
        self._is_dark_mode = is_dark
        if is_dark:
            self.add_css_class("dark-mode")
        else:
            self.remove_css_class("dark-mode")

    def apply_appearance(self, settings: AppSettings) -> None:
        """Applies the chosen color theme palette and Light/Dark/System color scheme."""
        clean = settings.normalized()
        for theme in AVAILABLE_THEMES:
            self.remove_css_class(f"theme-{theme.theme_id}")
        self.add_css_class(f"theme-{clean.theme}")

        style_mgr = Adw.StyleManager.get_default()
        if clean.color_scheme == "dark":
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            self._set_dark_css(True)
        elif clean.color_scheme == "system":
            style_mgr.set_color_scheme(Adw.ColorScheme.DEFAULT)
            self._set_dark_css(style_mgr.get_dark())
        else:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
            self._set_dark_css(False)

    def navigate_to(self, module_id: str) -> None:
        module = self._registry.get(module_id)
        if module is None:
            return
        self._stack.set_visible_child_name(module_id)
        for mid, btn in self._nav_buttons.items():
            if mid == module_id:
                btn.add_css_class("active")
            else:
                btn.remove_css_class("active")
        module.on_activated()

    def show_toast(self, message: str) -> None:
        self._toast_overlay.add_toast(Adw.Toast.new(message))

    def _on_device_paired(self, **_payload: object) -> None:
        self._sync_bridge_with_paired_record()
        self._refresh_sidebar_device()
        self._events.publish("bluetooth.hfp_changed", payload={})

    def _on_device_unpaired(self, **_payload: object) -> None:
        self._sync_bridge_with_paired_record()
        self._refresh_sidebar_device()
        self._events.publish("device.connection_changed", connected=False)

    def _sync_bridge_with_paired_record(self) -> None:
        if not isinstance(self._bridge, HttpUbuntuTouchBridge):
            return
        pairing_mod = self._registry.get_typed(PairingModule)
        paired = pairing_mod.get_latest_paired_record() if pairing_mod is not None else None
        self._bridge.configure_pair(paired, start_websocket=True)

    def handle_ws_state(self, connected: bool) -> None:
        """Dispatches WebSocket connection state changes onto the GTK main thread."""
        GLib.idle_add(self._dispatch_ws_state_ui, connected)

    def _dispatch_ws_state_ui(self, connected: bool) -> bool:
        self._events.publish("device.connection_changed", connected=connected)
        if connected:
            self._poll_device_status_async()
        return False

    def handle_push_event(self, event_type: str, payload: dict) -> None:
        """Dispatches real-time WebSocket events from Ubuntu Touch onto the GTK main thread."""
        GLib.idle_add(self._dispatch_push_event_ui, event_type, payload)

    def _dispatch_push_event_ui(self, event_type: str, payload: dict) -> bool:
        if event_type == "call.incoming":
            self._events.publish(
                "calls.incoming",
                phone_number=str(payload.get("phone_number", "")),
                contact_name=str(payload.get("contact_name", "")),
            )
        elif event_type == "call.state_changed":
            self._events.publish("calls.state_changed", state=str(payload.get("state", "")))
        elif event_type in ("sms.received", "sms.sent", "sms.deleted", "thread.deleted", "sms.draft_updated", "mms.received"):
            self._events.publish("sms.updated", event_type=event_type, payload=payload)
        elif event_type == "notification.posted":
            notif = PhoneNotification(
                id=str(payload.get("id", "ut-notif")),
                app_id=str(payload.get("app_id", "ubuntu-touch")),
                app_name=str(payload.get("app_name", "Ubuntu Touch")),
                title=str(payload.get("title", "")),
                body=str(payload.get("body", "")),
            )
            self._events.publish("notification.posted", notification=notif)
        elif event_type == "notification.dismissed":
            self._events.publish("notification.dismissed", notif_id=str(payload.get("id", "")))
        elif event_type == "bluetooth.hfp_changed":
            self._events.publish("bluetooth.hfp_changed", payload=payload)
        elif event_type == "device.status_updated":
            if "battery_level" in payload or "batteryLevel" in payload:
                level = int(payload.get("battery_level", payload.get("batteryLevel", 100)))
                charging = bool(payload.get("is_charging", payload.get("isCharging", False)))
                self._dev_battery_lbl.set_label(self._format_battery_label(level, charging))
                if self._last_device_info is not None:
                    self._last_device_info.battery_level = level
                    self._last_device_info.is_charging = charging
            else:
                self._poll_device_status_async()
        return False

    @staticmethod
    def _format_battery_label(level: int, is_charging: bool) -> str:
        clamped = max(0, min(100, int(level)))
        icon = "⚡" if is_charging else "🔋"
        return f"{icon} {t('app.battery', level=clamped)}"

    def _start_battery_polling(self) -> None:
        self._stop_battery_polling()
        self._battery_poll_timer_id = GLib.timeout_add_seconds(
            self.BATTERY_POLL_INTERVAL_SECONDS,
            self._on_battery_poll_tick,
        )

    def _stop_battery_polling(self) -> None:
        if self._battery_poll_timer_id is not None:
            GLib.source_remove(self._battery_poll_timer_id)
            self._battery_poll_timer_id = None

    def _on_battery_poll_tick(self) -> bool:
        self._poll_device_status_async()
        return True

    def _poll_device_status_async(self) -> None:
        if self._device_poll_in_flight:
            return
        self._device_poll_in_flight = True

        def _worker() -> None:
            try:
                device = self._bridge.get_device_info()
            except Exception:
                device = None
            GLib.idle_add(self._on_device_poll_finished, device)

        threading.Thread(target=_worker, name="smartlinux-battery-poll", daemon=True).start()

    def _on_device_poll_finished(self, device: Optional[DeviceInfo]) -> bool:
        self._device_poll_in_flight = False
        if device is not None:
            self._apply_device_info_ui(device)
        return False

    def _apply_device_info_ui(self, device: DeviceInfo) -> None:
        self._last_device_info = device
        pairing_mod = self._registry.get_typed(PairingModule)
        paired = pairing_mod.get_latest_paired_record() if pairing_mod is not None else None
        if paired is not None:
            name = device.device_name if (not device.is_mock and device.device_name) else paired.device_name
            self._dev_name_lbl.set_label(name)
            self._dev_status_pill.set_label(t("app.status.paired_skeyx"))
        else:
            self._dev_name_lbl.set_label(device.device_name)
            self._dev_status_pill.set_label(
                t("app.status.connected") if device.is_connected else t("app.status.disconnected")
            )
        self._dev_battery_lbl.set_label(
            self._format_battery_label(device.battery_level, device.is_charging)
        )

    def _refresh_sidebar_device(self) -> None:
        if self._last_device_info is not None:
            self._apply_device_info_ui(self._last_device_info)
        self._poll_device_status_async()

    def shutdown_modules(self) -> None:
        self._stop_battery_polling()
        self._bridge.close()
        self._registry.shutdown_all()


class SmartLinuxApp(Adw.Application):
    """Top-level Adw.Application managing CSS loading, theme defaults, and window lifecycle."""

    def __init__(self) -> None:
        super().__init__(
            application_id="io.github.ihusky02.smartlinux",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS,
        )
        self._window: Optional[SmartLinuxWindow] = None

    def do_startup(self) -> None:
        Adw.Application.do_startup(self)
        # Default to warm peachy Light theme
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
        register_app_icons()
        self._load_css()

    def _load_css(self) -> None:
        css_path = Path(__file__).parent / "styles" / "theme.css"
        if not css_path.exists():
            return
        provider = Gtk.CssProvider()
        provider.load_from_path(str(css_path))
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )

    def do_activate(self) -> None:
        if self._window is None:
            bridge = HttpUbuntuTouchBridge(fallback=MockUbuntuTouchBridge())
            self._window = SmartLinuxWindow(self, bridge)
            bridge._on_push_event = self._window.handle_push_event
            bridge._on_ws_state = self._window.handle_ws_state
        self._window.present()

    def do_shutdown(self) -> None:
        if self._window is not None:
            self._window.shutdown_modules()
        Adw.Application.do_shutdown(self)


def main() -> int:
    app = SmartLinuxApp()
    return app.run(None)


if __name__ == "__main__":
    raise SystemExit(main())
