"""Main GTK4 / Libadwaita desktop shell assembling all SmartLinux feature modules."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, Gtk

from smartlinux import __version__
from smartlinux.core.bridge import MockUbuntuTouchBridge, UbuntuTouchBridge
from smartlinux.core.icons import register_app_icons
from smartlinux.core.registry import AppContext, EventBus, ModuleRegistry
from smartlinux.modules.calls.module import CallsModule
from smartlinux.modules.contacts.module import ContactsModule
from smartlinux.modules.emoji.module import EmojiModule
from smartlinux.modules.mms.module import MmsModule
from smartlinux.modules.pairing.module import PairingModule
from smartlinux.modules.sms.module import SmsModule


class SmartLinuxWindow(Adw.ApplicationWindow):
    """Main modular desktop window modeled in a warm peachy Phone Link / Libadwaita layout."""

    def __init__(self, app: Adw.Application, bridge: UbuntuTouchBridge) -> None:
        super().__init__(application=app, title="SmartLinux — Ubuntu Touch")
        self.set_default_size(1140, 720)
        self.add_css_class("smartlinux-window")

        self._bridge = bridge
        self._events = EventBus()
        self._registry = ModuleRegistry()
        self._nav_buttons: Dict[str, Gtk.Button] = {}
        self._is_dark_mode = False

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
        for module_cls in (SmsModule, MmsModule, CallsModule, ContactsModule, EmojiModule, PairingModule):
            self._registry.register(module_cls(self._context))

        self._registry.initialize_all()
        self._build_layout()
        self._events.subscribe("device.paired", self._on_device_paired)
        self._events.subscribe("device.unpaired", self._on_device_unpaired)
        self._refresh_sidebar_device()

        # Open SMS module by default
        self.navigate_to("sms")

    def _build_layout(self) -> None:
        root_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        header_bar = Adw.HeaderBar()
        header_bar.add_css_class("smart-topbar")
        root_vbox.append(header_bar)

        main_hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        main_hbox.set_hexpand(True)
        main_hbox.set_vexpand(True)

        # Left Ubuntu Touch device & modules status sidebar
        main_hbox.append(self._build_sidebar())

        # Right workspace: horizontal top module bar + active module surface
        workspace = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        workspace.set_hexpand(True)
        workspace.set_vexpand(True)

        top_nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        top_nav.add_css_class("smart-topbar")
        top_nav.set_margin_top(0)

        nav_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        nav_inner.set_margin_top(10)
        nav_inner.set_margin_bottom(10)
        nav_inner.set_margin_start(16)
        nav_inner.set_margin_end(16)
        nav_inner.set_hexpand(True)

        for module in self._registry.navigation_modules():
            widget = module.build_view()
            self._stack.add_named(widget, module.module_id)

            btn = Gtk.Button()
            btn.add_css_class("flat")
            btn.add_css_class("smart-nav-btn")
            btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            btn_box.append(module.create_icon_widget(20))
            btn_box.append(Gtk.Label(label=module.title))
            btn.set_child(btn_box)
            btn.connect("clicked", lambda _b, mid=module.module_id: self.navigate_to(mid))
            self._nav_buttons[module.module_id] = btn
            nav_inner.append(btn)

        top_nav.append(nav_inner)
        workspace.append(top_nav)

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
        sidebar.set_size_request(272, -1)

        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        inner.set_margin_top(16)
        inner.set_margin_bottom(14)
        inner.set_margin_start(16)
        inner.set_margin_end(16)
        inner.set_vexpand(True)

        # Brand Header
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        brand_icon = Gtk.Image.new_from_icon_name("phone-symbolic")
        brand_icon.set_pixel_size(26)
        brand_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        b_title = Gtk.Label(label="SmartLinux", xalign=0)
        b_title.add_css_class("title-3")
        b_sub = Gtk.Label(label="Mostek Ubuntu Touch", xalign=0)
        b_sub.add_css_class("smart-muted")
        brand_text.append(b_title)
        brand_text.append(b_sub)
        brand.append(brand_icon)
        brand.append(brand_text)
        inner.append(brand)

        # Connected Ubuntu Touch Device Card
        device = self._bridge.get_device_info()
        dev_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        dev_card.add_css_class("smart-device-card")

        self._dev_name_lbl = Gtk.Label(label=device.device_name, xalign=0, wrap=True)
        self._dev_name_lbl.add_css_class("heading")
        dev_card.append(self._dev_name_lbl)

        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._dev_status_pill = Gtk.Label(label="Połączono" if device.is_connected else "Rozłączono")
        self._dev_status_pill.add_css_class("smart-status-pill")
        batt_lbl = Gtk.Label(label=f"Bateria: {device.battery_level}%")
        batt_lbl.add_css_class("smart-muted")
        status_row.append(self._dev_status_pill)
        status_row.append(batt_lbl)
        dev_card.append(status_row)

        self._dev_os_lbl = Gtk.Label(
            label=f"{device.model}\n{device.os_version} · {device.ip_address}",
            xalign=0,
            wrap=True,
        )
        self._dev_os_lbl.add_css_class("smart-muted")
        dev_card.append(self._dev_os_lbl)
        inner.append(dev_card)

        # Loaded Modules Overview
        mod_hdr = Gtk.Label(label="ZAŁADOWANE MODUŁY", xalign=0)
        mod_hdr.add_css_class("smart-muted")
        inner.append(mod_hdr)

        mod_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        mod_card.add_css_class("smart-card")
        for mod in self._registry.navigation_modules():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.append(mod.create_icon_widget(20))
            lbl = Gtk.Label(label=mod.title, xalign=0)
            lbl.set_hexpand(True)
            state = Gtk.Label(label="Aktywny")
            state.add_css_class("smart-status-pill")
            row.append(lbl)
            row.append(state)
            mod_card.append(row)
        inner.append(mod_card)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        inner.append(spacer)

        # Footer: Settings button + Dark/Light theme switcher + version
        settings_btn = Gtk.Button()
        settings_btn.add_css_class("flat")
        settings_btn.add_css_class("smart-nav-btn")
        settings_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        settings_icon = Gtk.Image.new_from_icon_name("emblem-system-symbolic")
        settings_icon.set_pixel_size(18)
        settings_box.append(settings_icon)
        settings_box.append(Gtk.Label(label="Ustawienia"))
        settings_btn.set_child(settings_box)
        settings_btn.connect("clicked", self._on_open_settings)
        inner.append(settings_btn)

        theme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        theme_lbl = Gtk.Label(label="Tryb ciemny", xalign=0)
        theme_lbl.set_hexpand(True)
        theme_switch = Gtk.Switch()
        theme_switch.connect("state-set", self._on_theme_toggled)
        theme_row.append(theme_lbl)
        theme_row.append(theme_switch)
        inner.append(theme_row)

        ver_lbl = Gtk.Label(label=f"SmartLinux v{__version__}", xalign=0)
        ver_lbl.add_css_class("smart-muted")
        inner.append(ver_lbl)

        sidebar.append(inner)
        return sidebar

    def _on_open_settings(self, _btn: Gtk.Button) -> None:
        pairing_mod = self._registry.get_typed(PairingModule)
        if pairing_mod is not None:
            pairing_mod.open_settings_dialog()

    def _on_theme_toggled(self, _switch: Gtk.Switch, is_dark: bool) -> bool:
        self._is_dark_mode = is_dark
        style_mgr = Adw.StyleManager.get_default()
        if is_dark:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_DARK)
            self.add_css_class("dark-mode")
        else:
            style_mgr.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
            self.remove_css_class("dark-mode")
        return False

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
        self._refresh_sidebar_device()

    def _on_device_unpaired(self, **_payload: object) -> None:
        self._refresh_sidebar_device()

    def _refresh_sidebar_device(self) -> None:
        pairing_mod = self._registry.get_typed(PairingModule)
        paired = pairing_mod.get_latest_paired_record() if pairing_mod is not None else None
        if paired is not None:
            self._dev_name_lbl.set_label(paired.device_name)
            self._dev_status_pill.set_label("Sparowano (skeyx)")
            self._dev_os_lbl.set_label(f"{paired.device_model}\nPair ID: {paired.pair_id} · {paired.mac_phone}")
        else:
            device = self._bridge.get_device_info()
            self._dev_name_lbl.set_label(device.device_name)
            self._dev_status_pill.set_label("Połączono" if device.is_connected else "Rozłączono")
            self._dev_os_lbl.set_label(f"{device.model}\n{device.os_version} · {device.ip_address}")

    def shutdown_modules(self) -> None:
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
            bridge = MockUbuntuTouchBridge()
            self._window = SmartLinuxWindow(self, bridge)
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
