"""GTK4 / Libadwaita Settings section embedded in the Smart-Linux main window.

Includes:
- Interface Language dropdown (separate language packs: Polish, Russian, English)
- Appearance: Light / Dark / System mode switch + live color theme picker
- Security & Pairing (`skeyx`): key deletion, full wipe, OS-reinstall rotation policy
- About / Version: application version, ID, stack, and license details
"""

from __future__ import annotations

from typing import Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from smartlinux import __version__
from smartlinux.core.i18n import LanguagePack, list_language_packs, t
from smartlinux.core.icons import create_settings_circle_image
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.core.settings import (
    AVAILABLE_THEMES,
    AppSettings,
    SettingsStore,
    ThemeDefinition,
)
from smartlinux.modules.pairing.module import PairingModule


class SettingsModule(SmartModule):
    """Main-window Settings section managing language packs, themes, `skeyx` keys, and version info."""

    module_id = "settings"
    title = "Ustawienia"
    icon_name = "emblem-system-symbolic"
    order = 50
    show_in_navigation = True

    def __init__(self, context: AppContext, store: Optional[SettingsStore] = None) -> None:
        super().__init__(context)
        self._store = store or SettingsStore()
        self._settings: AppSettings = self._store.load()
        self._syncing_controls = False

        self._language_packs: List[LanguagePack] = []
        self._lang_dropdown: Optional[Gtk.DropDown] = None
        self._dark_switch: Optional[Gtk.Switch] = None
        self._scheme_buttons: Dict[str, Gtk.Button] = {}
        self._theme_buttons: Dict[str, Gtk.Button] = {}
        self._repair_switch: Optional[Gtk.Switch] = None
        self._keys_summary_lbl: Optional[Gtk.Label] = None
        self._keys_list_box: Optional[Gtk.Box] = None

    def get_title(self) -> str:
        return t("nav.settings")

    def create_icon_widget(self, size: int = 22) -> Gtk.Widget:
        return create_settings_circle_image(size)

    @property
    def current_settings(self) -> AppSettings:
        return self._settings

    def on_initialize(self) -> None:
        self.context.events.subscribe("device.paired", self._on_pairing_changed)
        self.context.events.subscribe("device.unpaired", self._on_pairing_changed)

    def build_view(self) -> Gtk.Widget:
        self._scheme_buttons = {}
        self._theme_buttons = {}

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_hexpand(True)
        scroll.set_vexpand(True)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(840)
        clamp.set_tightening_threshold(640)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        content.set_margin_top(22)
        content.set_margin_bottom(28)
        content.set_margin_start(24)
        content.set_margin_end(24)

        # Page Header
        hdr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title_lbl = Gtk.Label(label=t("settings.title"), xalign=0)
        title_lbl.add_css_class("title-2")
        sub_lbl = Gtk.Label(label=t("settings.subtitle"), xalign=0, wrap=True)
        sub_lbl.add_css_class("smart-muted")
        hdr_box.append(title_lbl)
        hdr_box.append(sub_lbl)
        content.append(hdr_box)

        # 1. Interface Language Section (dropdown with standalone language packs)
        content.append(self._build_language_section())

        # 2. Appearance & Themes Section
        content.append(self._build_appearance_section())

        # 3. Security & skeyx Pairing Section
        content.append(self._build_security_section())

        # 4. About & Application Version Section
        content.append(self._build_about_section())

        clamp.set_child(content)
        scroll.set_child(clamp)

        self._sync_appearance_controls()
        self._refresh_keys_list()
        return scroll

    def _build_language_section(self) -> Gtk.Widget:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        sec_hdr = Gtk.Label(label=t("settings.language_section"), xalign=0)
        sec_hdr.add_css_class("title-4")
        section.append(sec_hdr)

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class("smart-card")

        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        txt.set_hexpand(True)
        lbl_title = Gtk.Label(label=t("settings.language_row_title"), xalign=0)
        lbl_title.add_css_class("heading")
        lbl_sub = Gtk.Label(label=t("settings.language_row_sub"), xalign=0, wrap=True)
        lbl_sub.add_css_class("smart-muted")
        txt.append(lbl_title)
        txt.append(lbl_sub)
        card.append(txt)

        self._language_packs = list_language_packs()
        labels = [pack.display_label for pack in self._language_packs]
        model = Gtk.StringList.new(labels)
        dropdown = Gtk.DropDown(model=model)
        dropdown.set_valign(Gtk.Align.CENTER)
        dropdown.set_size_request(190, -1)

        selected_idx = 0
        for idx, pack in enumerate(self._language_packs):
            if pack.code == self._settings.language:
                selected_idx = idx
                break
        dropdown.set_selected(selected_idx)
        dropdown.connect("notify::selected", self._on_language_selected)
        self._lang_dropdown = dropdown
        card.append(dropdown)

        section.append(card)
        return section

    def _on_language_selected(self, dropdown: Gtk.DropDown, _param: object) -> None:
        if self._syncing_controls:
            return
        idx = int(dropdown.get_selected())
        if not (0 <= idx < len(self._language_packs)):
            return
        chosen = self._language_packs[idx]
        if chosen.code == self._settings.language:
            return
        self._settings = AppSettings(
            theme=self._settings.theme,
            color_scheme=self._settings.color_scheme,
            language=chosen.code,
        ).normalized()
        self._store.save(self._settings)
        self.context.events.publish("language.changed", language=chosen.code)

    def _build_appearance_section(self) -> Gtk.Widget:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        sec_hdr = Gtk.Label(label=t("settings.appearance_section"), xalign=0)
        sec_hdr.add_css_class("title-4")
        section.append(sec_hdr)

        # Dark / Light mode card
        mode_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        mode_card.add_css_class("smart-card")

        switch_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        switch_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        switch_text.set_hexpand(True)
        sw_title = Gtk.Label(label=t("settings.dark_mode_title"), xalign=0)
        sw_title.add_css_class("heading")
        sw_sub = Gtk.Label(label=t("settings.dark_mode_sub"), xalign=0, wrap=True)
        sw_sub.add_css_class("smart-muted")
        switch_text.append(sw_title)
        switch_text.append(sw_sub)

        self._dark_switch = Gtk.Switch()
        self._dark_switch.set_valign(Gtk.Align.CENTER)
        self._dark_switch.connect("state-set", self._on_dark_switch_toggled)
        switch_row.append(switch_text)
        switch_row.append(self._dark_switch)
        mode_card.append(switch_row)

        # Quick Light / Dark / System selector pills
        scheme_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        scheme_row.set_homogeneous(True)
        for scheme_id, key in (
            ("light", "settings.scheme_light"),
            ("dark", "settings.scheme_dark"),
            ("system", "settings.scheme_system"),
        ):
            btn = Gtk.Button(label=t(key))
            btn.add_css_class("smart-scheme-btn")
            btn.connect("clicked", lambda _b, sid=scheme_id: self._select_color_scheme(sid))
            self._scheme_buttons[scheme_id] = btn
            scheme_row.append(btn)
        mode_card.append(scheme_row)
        section.append(mode_card)

        # Color Theme Cards Grid
        themes_hdr = Gtk.Label(label=t("settings.color_theme_heading"), xalign=0)
        themes_hdr.add_css_class("heading")
        section.append(themes_hdr)

        grid = Gtk.Grid()
        grid.set_row_spacing(10)
        grid.set_column_spacing(10)
        grid.set_column_homogeneous(True)

        for idx, theme in enumerate(AVAILABLE_THEMES):
            btn = self._create_theme_card_button(theme)
            self._theme_buttons[theme.theme_id] = btn
            grid.attach(btn, idx % 2, idx // 2, 1, 1)

        section.append(grid)
        return section

    def _create_theme_card_button(self, theme: ThemeDefinition) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("smart-theme-card")
        btn.set_hexpand(True)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        box.set_margin_top(4)
        box.set_margin_bottom(4)
        box.set_margin_start(4)
        box.set_margin_end(4)

        swatch_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        swatch_wrap.set_valign(Gtk.Align.CENTER)

        sw_bg = Gtk.Box()
        sw_bg.add_css_class("smart-theme-swatch")
        sw_bg.add_css_class(f"swatch-bg-{theme.theme_id}")

        sw_accent = Gtk.Box()
        sw_accent.add_css_class("smart-theme-swatch")
        sw_accent.add_css_class(f"swatch-accent-{theme.theme_id}")

        swatch_wrap.append(sw_bg)
        swatch_wrap.append(sw_accent)
        box.append(swatch_wrap)

        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        txt.set_hexpand(True)
        name_lbl = Gtk.Label(label=t(f"theme.{theme.theme_id}.name"), xalign=0)
        name_lbl.add_css_class("heading")
        desc_lbl = Gtk.Label(label=t(f"theme.{theme.theme_id}.desc"), xalign=0, wrap=True)
        desc_lbl.add_css_class("smart-muted")
        txt.append(name_lbl)
        txt.append(desc_lbl)
        box.append(txt)

        btn.set_child(box)
        btn.connect("clicked", lambda _b, tid=theme.theme_id: self._select_theme(tid))
        return btn

    def _build_security_section(self) -> Gtk.Widget:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        sec_hdr = Gtk.Label(label=t("settings.security_section"), xalign=0)
        sec_hdr.add_css_class("title-4")
        section.append(sec_hdr)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.add_css_class("smart-card")

        # Key rotation switch
        repair_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        repair_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        repair_txt.set_hexpand(True)
        r_title = Gtk.Label(label=t("settings.repair_title"), xalign=0)
        r_title.add_css_class("heading")
        r_sub = Gtk.Label(label=t("settings.repair_sub"), xalign=0, wrap=True)
        r_sub.add_css_class("smart-muted")
        repair_txt.append(r_title)
        repair_txt.append(r_sub)

        pairing_mod = self._get_pairing_module()
        self._repair_switch = Gtk.Switch()
        self._repair_switch.set_valign(Gtk.Align.CENTER)
        self._repair_switch.set_active(pairing_mod.allow_repair if pairing_mod is not None else True)
        self._repair_switch.connect("state-set", self._on_repair_toggled)
        repair_row.append(repair_txt)
        repair_row.append(self._repair_switch)
        card.append(repair_row)

        skeyx_dir_text = str(pairing_mod.desktop_store.skeyx_dir) if pairing_mod is not None else "~/.config/smartlinux/skeyx"
        path_lbl = Gtk.Label(label=t("settings.skeyx_folder", path=skeyx_dir_text), xalign=0, wrap=True, selectable=True)
        path_lbl.add_css_class("smart-muted")
        card.append(path_lbl)

        self._keys_summary_lbl = Gtk.Label(label="", xalign=0, wrap=True)
        self._keys_summary_lbl.add_css_class("smart-muted")
        card.append(self._keys_summary_lbl)

        self._keys_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        card.append(self._keys_list_box)

        # Reset all keys button row
        reset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        reset_lbl = Gtk.Label(label=t("settings.reset_hint"), xalign=0, wrap=True)
        reset_lbl.add_css_class("smart-muted")
        reset_lbl.set_hexpand(True)

        wipe_btn = Gtk.Button(label=t("settings.wipe_all_btn"))
        wipe_btn.add_css_class("destructive-action")
        wipe_btn.set_valign(Gtk.Align.CENTER)
        wipe_btn.connect("clicked", lambda _b: self._confirm_wipe_all())
        reset_row.append(reset_lbl)
        reset_row.append(wipe_btn)
        card.append(reset_row)

        section.append(card)
        return section

    def _build_about_section(self) -> Gtk.Widget:
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        sec_hdr = Gtk.Label(label=t("settings.about_section"), xalign=0)
        sec_hdr.add_css_class("title-4")
        section.append(sec_hdr)

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card.add_css_class("smart-card")

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        icon = Gtk.Image.new_from_icon_name("phone-symbolic")
        icon.set_pixel_size(36)
        top_row.append(icon)

        title_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_col.set_hexpand(True)
        app_title = Gtk.Label(label="Smart-Linux", xalign=0)
        app_title.add_css_class("title-3")
        app_sub = Gtk.Label(label=t("settings.about_tagline"), xalign=0, wrap=True)
        app_sub.add_css_class("smart-muted")
        title_col.append(app_title)
        title_col.append(app_sub)
        top_row.append(title_col)

        ver_badge = Gtk.Label(label=f"v{__version__}")
        ver_badge.add_css_class("smart-status-pill")
        ver_badge.set_valign(Gtk.Align.CENTER)
        top_row.append(ver_badge)
        card.append(top_row)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        details.add_css_class("smart-subtle-card")
        for label_text in (
            t("settings.about_version", version=__version__),
            t("settings.about_app_id"),
            t("settings.about_env"),
            t("settings.about_license"),
        ):
            row_lbl = Gtk.Label(label=label_text, xalign=0, selectable=True)
            row_lbl.add_css_class("smart-muted")
            details.append(row_lbl)
        card.append(details)

        section.append(card)
        return section

    def on_activated(self) -> None:
        self._sync_appearance_controls()
        self._refresh_keys_list()

    def _get_pairing_module(self) -> Optional[PairingModule]:
        return self.context.registry.get_typed(PairingModule)

    def _on_dark_switch_toggled(self, _switch: Gtk.Switch, is_dark: bool) -> bool:
        if self._syncing_controls:
            return False
        self._select_color_scheme("dark" if is_dark else "light")
        return False

    def _select_color_scheme(self, scheme: str) -> None:
        self._settings = AppSettings(
            theme=self._settings.theme,
            color_scheme=scheme,
            language=self._settings.language,
        ).normalized()
        self._store.save(self._settings)
        self._sync_appearance_controls()
        self.context.events.publish("appearance.changed", settings=self._settings)

    def _select_theme(self, theme_id: str) -> None:
        self._settings = AppSettings(
            theme=theme_id,
            color_scheme=self._settings.color_scheme,
            language=self._settings.language,
        ).normalized()
        self._store.save(self._settings)
        self._sync_appearance_controls()
        self.context.events.publish("appearance.changed", settings=self._settings)

    def _sync_appearance_controls(self) -> None:
        self._syncing_controls = True
        try:
            if self._dark_switch is not None:
                is_dark = self._settings.color_scheme == "dark"
                if self._settings.color_scheme == "system":
                    is_dark = Adw.StyleManager.get_default().get_dark()
                self._dark_switch.set_active(is_dark)

            for sid, btn in self._scheme_buttons.items():
                if sid == self._settings.color_scheme:
                    btn.add_css_class("active")
                else:
                    btn.remove_css_class("active")

            for tid, btn in self._theme_buttons.items():
                if tid == self._settings.theme:
                    btn.add_css_class("active")
                else:
                    btn.remove_css_class("active")
        finally:
            self._syncing_controls = False

    def _on_repair_toggled(self, _switch: Gtk.Switch, active: bool) -> bool:
        pairing_mod = self._get_pairing_module()
        if pairing_mod is not None:
            pairing_mod.set_allow_repair(active)
        return False

    def _on_pairing_changed(self, **_payload: object) -> None:
        self._refresh_keys_list()

    def _refresh_keys_list(self) -> None:
        if self._keys_list_box is None or self._keys_summary_lbl is None:
            return
        while (child := self._keys_list_box.get_first_child()) is not None:
            self._keys_list_box.remove(child)

        pairing_mod = self._get_pairing_module()
        if pairing_mod is None:
            return

        if self._repair_switch is not None:
            self._repair_switch.set_active(pairing_mod.allow_repair)

        records = pairing_mod.desktop_store.list_records()
        corrupted = pairing_mod.desktop_store.list_corrupted_files()

        parts = [t("settings.active_keys_count", count=len(records))]
        if corrupted:
            parts.append(t("settings.corrupted_keys_count", count=len(corrupted)))
        self._keys_summary_lbl.set_label(" · ".join(parts))

        if not records:
            empty = Gtk.Label(label=t("settings.no_keys"), xalign=0, wrap=True)
            empty.add_css_class("smart-muted")
            self._keys_list_box.append(empty)
            return

        for rec in records:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("smart-subtle-card")

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            title = Gtk.Label(label=f"{rec.device_name} (Gen #{rec.key_generation})", xalign=0)
            title.add_css_class("heading")
            sub = Gtk.Label(
                label=t("settings.key_row_sub", pair_id=rec.pair_id, mac=rec.mac_phone),
                xalign=0,
                wrap=True,
            )
            sub.add_css_class("smart-muted")
            info.append(title)
            info.append(sub)
            row.append(info)

            del_btn = Gtk.Button(label=t("settings.delete_and_repair_btn"))
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.add_css_class("destructive-action")
            del_btn.connect("clicked", lambda _b, pid=rec.pair_id, name=rec.device_name: self._confirm_delete_one(pid, name))
            row.append(del_btn)
            self._keys_list_box.append(row)

    def _confirm_delete_one(self, pair_id: str, device_name: str) -> None:
        pairing_mod = self._get_pairing_module()
        if pairing_mod is None:
            return
        dialog = Adw.MessageDialog(
            transient_for=self.context.get_window(),
            heading=t("settings.confirm_delete_heading", name=device_name),
            body=t("settings.confirm_delete_body"),
        )
        dialog.add_response("cancel", t("settings.confirm_cancel"))
        dialog.add_response("delete", t("settings.confirm_delete_action"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_dlg: Adw.MessageDialog, response: str) -> None:
            if response == "delete":
                pairing_mod.delete_key_and_initiate_repair(pair_id)

        dialog.connect("response", on_response)
        dialog.present()

    def _confirm_wipe_all(self) -> None:
        pairing_mod = self._get_pairing_module()
        if pairing_mod is None:
            return
        dialog = Adw.MessageDialog(
            transient_for=self.context.get_window(),
            heading=t("settings.confirm_wipe_heading"),
            body=t("settings.confirm_wipe_body"),
        )
        dialog.add_response("cancel", t("settings.confirm_cancel"))
        dialog.add_response("wipe", t("settings.confirm_wipe_action"))
        dialog.set_response_appearance("wipe", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_dlg: Adw.MessageDialog, response: str) -> None:
            if response == "wipe":
                pairing_mod.wipe_all_keys_and_initiate_repair()

        dialog.connect("response", on_response)
        dialog.present()
