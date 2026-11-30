"""GTK4 / Libadwaita QR Pairing and encrypted `skeyx` device management module."""

from __future__ import annotations

import threading
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from smartlinux.core.module_base import SmartModule
from smartlinux.core.pairing import (
    DEFAULT_PAIRING_TTL_SECONDS,
    ActivePairingSession,
    DesktopPairingServer,
    PairingProtocolError,
    PhonePairingClient,
)
from smartlinux.core.registry import AppContext
from smartlinux.core.skeyx import (
    PairedKeyRecord,
    SkeyxStore,
    default_desktop_skeyx_dir,
    default_phone_skeyx_dir,
)
from smartlinux.modules.pairing.settings_dialog import SmartLinuxSettingsWindow


class PairingModule(SmartModule):
    """Handles QR-code pairing with Ubuntu Touch and manages encrypted `skeyx` keys."""

    module_id = "pairing"
    title = "Parowanie"
    icon_name = "network-wireless-symbolic"
    order = 40
    show_in_navigation = True

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self._desktop_store = SkeyxStore(default_desktop_skeyx_dir())
        self._server = DesktopPairingServer(
            store=self._desktop_store,
            allow_repair=True,
            on_paired=self._on_device_paired_background,
            on_unpaired=self._on_device_unpaired_background,
        )
        self._session: Optional[ActivePairingSession] = None
        self._timer_id: Optional[int] = None

        self._qr_image: Optional[Gtk.Image] = None
        self._countdown_label: Optional[Gtk.Label] = None
        self._endpoint_label: Optional[Gtk.Label] = None
        self._mac_label: Optional[Gtk.Label] = None
        self._skeyx_path_label: Optional[Gtk.Label] = None
        self._paired_list_box: Optional[Gtk.Box] = None
        self._demo_btn: Optional[Gtk.Button] = None

    @property
    def desktop_store(self) -> SkeyxStore:
        return self._desktop_store

    @property
    def allow_repair(self) -> bool:
        return self._server.allow_repair

    def set_allow_repair(self, enabled: bool) -> None:
        self._server.allow_repair = enabled
        state_txt = "włączona" if enabled else "wyłączona"
        self.context.notify_toast(f"Rotacja klucza przy ponownym parowaniu: {state_txt}.")

    def open_settings_dialog(self) -> None:
        if self.context.registry.get("settings") is not None:
            self.context.navigate_to("settings")
            return
        parent = self.context.get_window()
        win = SmartLinuxSettingsWindow(parent, self)
        win.present()

    def on_initialize(self) -> None:
        self._desktop_store.ensure_dir()

    def build_view(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(22)
        root.set_margin_end(22)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Left column: QR Code Pairing Card
        left_scroll = Gtk.ScrolledWindow()
        left_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        left_scroll.set_size_request(390, -1)

        left_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left_card.add_css_class("smart-card")
        left_card.set_margin_end(4)

        hdr = Gtk.Label(label="Parowanie z Ubuntu Touch (Kod QR)", xalign=0)
        hdr.add_css_class("title-4")
        left_card.append(hdr)

        desc = Gtk.Label(
            label=(
                "Zeskanuj ten kod w aplikacji Smart-Linux Touch na telefonie. "
                "Po zeskanowaniu oba urządzenia utworzą wspólny klucz powiązany "
                "z adresami MAC (X25519 + HKDF-SHA256) i zapiszą go w zaszyfrowanej "
                "formie (AES-256-GCM) w folderze skeyx."
            ),
            xalign=0,
            wrap=True,
        )
        desc.add_css_class("smart-muted")
        left_card.append(desc)

        # High-contrast white quiet-zone container for the QR code (even in Dark Mode)
        qr_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        qr_wrap.set_halign(Gtk.Align.CENTER)
        qr_wrap.add_css_class("smart-qr-frame")

        self._qr_image = Gtk.Image()
        self._qr_image.set_pixel_size(240)
        qr_wrap.append(self._qr_image)
        left_card.append(qr_wrap)

        self._countdown_label = Gtk.Label(label="Generowanie sesji parowania...", xalign=0.5)
        self._countdown_label.add_css_class("heading")
        left_card.append(self._countdown_label)

        # Connection / MAC / skeyx details
        info_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info_card.add_css_class("smart-subtle-card")

        self._endpoint_label = Gtk.Label(label="Serwer: uruchamianie...", xalign=0, wrap=True, selectable=True)
        self._endpoint_label.add_css_class("smart-muted")
        info_card.append(self._endpoint_label)

        self._mac_label = Gtk.Label(label=f"MAC komputera: {self._server.pc_mac}", xalign=0, selectable=True)
        self._mac_label.add_css_class("smart-muted")
        info_card.append(self._mac_label)

        self._skeyx_path_label = Gtk.Label(
            label=f"Folder skeyx (PC): {self._desktop_store.skeyx_dir}",
            xalign=0,
            wrap=True,
            selectable=True,
        )
        self._skeyx_path_label.add_css_class("smart-muted")
        info_card.append(self._skeyx_path_label)
        left_card.append(info_card)

        # Action buttons
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_homogeneous(True)

        refresh_btn = Gtk.Button(label="Nowy kod QR")
        refresh_btn.connect("clicked", lambda _b: self._regenerate_qr_session())
        btn_row.append(refresh_btn)

        self._demo_btn = Gtk.Button(label="Symuluj telefon UT")
        self._demo_btn.add_css_class("suggested-action")
        self._demo_btn.set_tooltip_text(
            "Wykonuje pełne parowanie (HTTP + X25519 + MAC-HKDF) i zapisuje zaszyfrowany klucz w skeyx na PC oraz w symulowanym folderze telefonu."
        )
        self._demo_btn.connect("clicked", lambda _b: self._run_demo_phone_pairing())
        btn_row.append(self._demo_btn)
        left_card.append(btn_row)

        left_scroll.set_child(left_card)
        root.append(left_scroll)

        # Right column: Paired Devices stored in `skeyx/`
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right_col.set_hexpand(True)
        right_col.set_vexpand(True)

        right_hdr_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        right_hdr = Gtk.Label(label="Sparowane urządzenia (skeyx)", xalign=0)
        right_hdr.add_css_class("title-4")
        right_hdr.set_hexpand(True)
        right_hdr_row.append(right_hdr)

        settings_btn = Gtk.Button(label="Ustawienia kluczy")
        settings_btn.connect("clicked", lambda _b: self.open_settings_dialog())
        right_hdr_row.append(settings_btn)

        reload_btn = Gtk.Button(label="Odśwież")
        reload_btn.connect("clicked", lambda _b: self._refresh_paired_list())
        right_hdr_row.append(reload_btn)
        right_col.append(right_hdr_row)

        right_sub = Gtk.Label(
            label="Każdy klucz jest powiązany z parą adresów MAC obu urządzeń i przechowywany w zaszyfrowanym pliku .skeyx (chmod 600).",
            xalign=0,
            wrap=True,
        )
        right_sub.add_css_class("smart-muted")
        right_col.append(right_sub)

        right_scroll = Gtk.ScrolledWindow()
        right_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        right_scroll.set_hexpand(True)
        right_scroll.set_vexpand(True)

        self._paired_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        right_scroll.set_child(self._paired_list_box)
        right_col.append(right_scroll)

        root.append(right_col)

        self._refresh_paired_list()
        return root

    def on_activated(self) -> None:
        if self._session is None or self._session.payload.is_expired or self._session.consumed:
            self._regenerate_qr_session()
        else:
            self._update_countdown_label()
        self._refresh_paired_list()

    def _regenerate_qr_session(self) -> None:
        try:
            self._session = self._server.create_session(ttl_seconds=DEFAULT_PAIRING_TTL_SECONDS)
            svg_markup = self._session.render_qr_svg(pixel_size=240)
            texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg_markup.encode("utf-8")))
            if self._qr_image is not None:
                self._qr_image.set_from_paintable(texture)
            if self._endpoint_label is not None:
                p = self._session.payload
                self._endpoint_label.set_label(f"Serwer parowania: http://{p.pc_ip}:{p.pc_port}")
            if self._mac_label is not None:
                self._mac_label.set_label(f"MAC komputera: {self._session.payload.pc_mac}")
            self._update_countdown_label()
            self._ensure_timer_running()
        except Exception as exc:
            self.context.notify_toast(f"Błąd generowania kodu QR: {exc}")

    def _ensure_timer_running(self) -> None:
        if self._timer_id is None:
            self._timer_id = GLib.timeout_add_seconds(1, self._on_timer_tick)

    def _on_timer_tick(self) -> bool:
        self._update_countdown_label()
        return True

    def _update_countdown_label(self) -> None:
        if self._countdown_label is None or self._session is None:
            return
        if self._session.consumed:
            self._countdown_label.set_label("Kod QR wykorzystany — wygeneruj nowy, aby dodać kolejne urządzenie")
            return
        remaining = self._session.remaining_seconds
        if remaining <= 0:
            self._countdown_label.set_label("Kod QR wygasł — kliknij „Nowy kod QR”")
        else:
            self._countdown_label.set_label(f"Kod ważny jeszcze: {remaining} s")

    def _run_demo_phone_pairing(self) -> None:
        if self._session is None or self._session.payload.is_expired or self._session.consumed:
            self._regenerate_qr_session()
        if self._session is None:
            return

        qr_json = self._session.payload.to_compact_json()
        if self._demo_btn is not None:
            self._demo_btn.set_sensitive(False)

        def worker() -> None:
            phone_store = SkeyxStore(default_phone_skeyx_dir())
            client = PhonePairingClient(
                phone_store=phone_store,
                phone_name="Fairphone 4 · Ubuntu Touch",
                phone_model="Fairphone 4 · Lomiri 24.04",
                phone_mac="D4:6E:0E:24:04:AA",
                phone_ip="127.0.0.1",
            )
            try:
                phone_rec = client.pair_from_qr_json(qr_json, override_host="127.0.0.1")
                GLib.idle_add(self._on_demo_pairing_finished, True, phone_rec.file_path)
            except PairingProtocolError as exc:
                GLib.idle_add(self._on_demo_pairing_finished, False, str(exc))
            except Exception as exc:
                GLib.idle_add(self._on_demo_pairing_finished, False, str(exc))

        threading.Thread(target=worker, name="smartlinux-demo-phone-pair", daemon=True).start()

    def _on_demo_pairing_finished(self, ok: bool, detail: str) -> bool:
        if self._demo_btn is not None:
            self._demo_btn.set_sensitive(True)
        if ok:
            self.context.notify_toast("Sparowano! Klucze skeyx zapisano na PC i w folderze telefonu.")
            self._update_countdown_label()
            self._refresh_paired_list()
        else:
            self.context.notify_toast(f"Błąd parowania: {detail}")
        return False

    def _on_device_paired_background(self, record: PairedKeyRecord) -> None:
        GLib.idle_add(self._on_device_paired_ui, record)

    def _on_device_paired_ui(self, record: PairedKeyRecord) -> bool:
        self._update_countdown_label()
        self._refresh_paired_list()
        self.context.events.publish("device.paired", record=record)
        self.context.notify_toast(
            f"Sparowano z {record.device_name} (ID: {record.pair_id}, Gen #{record.key_generation})"
        )
        return False

    def _on_device_unpaired_background(self, pair_id: str) -> None:
        GLib.idle_add(self._on_device_unpaired_ui, pair_id)

    def _on_device_unpaired_ui(self, pair_id: str) -> bool:
        self.context.events.publish("device.unpaired", pair_id=pair_id)
        self._regenerate_qr_session()
        self._refresh_paired_list()
        self.context.notify_toast(f"Telefon rozparował urządzenie ({pair_id}) — wygenerowano nowy kod QR.")
        return False

    def delete_key_and_initiate_repair(self, pair_id: str) -> None:
        """Deletes a paired key (notifying peer best-effort) and immediately starts fresh QR pairing."""
        rec = None
        try:
            rec = self._desktop_store.load_record(pair_id)
        except Exception:
            rec = None

        if rec is not None:
            threading.Thread(
                target=self._server.notify_peer_unpair_best_effort,
                args=(rec,),
                daemon=True,
            ).start()

        self._desktop_store.delete_record(pair_id)
        # Keep local demo phone store synchronized if present
        SkeyxStore(default_phone_skeyx_dir()).delete_record(pair_id)

        self.context.events.publish("device.unpaired", pair_id=pair_id)
        self._regenerate_qr_session()
        self._refresh_paired_list()
        self.context.navigate_to(self.module_id)
        self.context.notify_toast("Usunięto klucz z skeyx i wygenerowano nowy kod QR do ponownego parowania.")

    def wipe_all_keys_and_initiate_repair(self) -> None:
        """Securely wipes all (including corrupted) skeyx files and initiates fresh QR pairing."""
        existing = self._desktop_store.list_records()
        for rec in existing:
            threading.Thread(
                target=self._server.notify_peer_unpair_best_effort,
                args=(rec,),
                daemon=True,
            ).start()

        removed = self._desktop_store.wipe_all_records(reset_vault_seed=True)
        SkeyxStore(default_phone_skeyx_dir()).wipe_all_records(reset_vault_seed=False)

        self.context.events.publish("device.unpaired", pair_id="*")
        self._regenerate_qr_session()
        self._refresh_paired_list()
        self.context.navigate_to(self.module_id)
        self.context.notify_toast(
            f"Wyczyszczono klucze skeyx ({removed}) i rozpoczęto nowe parowanie kodem QR."
        )

    def _refresh_paired_list(self) -> None:
        if self._paired_list_box is None:
            return
        while (child := self._paired_list_box.get_first_child()) is not None:
            self._paired_list_box.remove(child)

        records = self._desktop_store.list_records()
        if not records:
            empty_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            empty_card.add_css_class("smart-subtle-card")
            lbl1 = Gtk.Label(label="Brak sparowanych urządzeń", xalign=0)
            lbl1.add_css_class("heading")
            lbl2 = Gtk.Label(
                label=(
                    "Zeskanuj kod QR telefonem z Ubuntu Touch lub użyj przycisku "
                    "„Symuluj telefon UT”, aby przetestować generowanie szyfrowanych kluczy w skeyx."
                ),
                xalign=0,
                wrap=True,
            )
            lbl2.add_css_class("smart-muted")
            empty_card.append(lbl1)
            empty_card.append(lbl2)
            self._paired_list_box.append(empty_card)
            return

        for rec in records:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("smart-card")

            top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            name_lbl = Gtk.Label(label=rec.device_name, xalign=0)
            name_lbl.add_css_class("heading")
            name_lbl.set_hexpand(True)
            top_row.append(name_lbl)

            status_lbl = Gtk.Label(label="Zweryfikowano" if rec.confirmed else "Oczekuje ACK")
            status_lbl.add_css_class("smart-status-pill")
            top_row.append(status_lbl)

            unpair_btn = Gtk.Button(label="Rozparuj")
            unpair_btn.add_css_class("destructive-action")
            unpair_btn.connect("clicked", lambda _b, pid=rec.pair_id: self._unpair_device(pid))
            top_row.append(unpair_btn)
            card.append(top_row)

            meta_lbl = Gtk.Label(
                label=(
                    f"Model: {rec.device_model} · Pair ID: {rec.pair_id} · Gen #{rec.key_generation}\n"
                    f"MAC PC: {rec.mac_pc}  ↔  MAC Telefon: {rec.mac_phone}\n"
                    f"Szyfrowanie: {rec.cipher} ({rec.kdf}) · Plik: {rec.file_path}"
                ),
                xalign=0,
                wrap=True,
                selectable=True,
            )
            meta_lbl.add_css_class("smart-muted")
            card.append(meta_lbl)
            self._paired_list_box.append(card)

    def _unpair_device(self, pair_id: str) -> None:
        self.delete_key_and_initiate_repair(pair_id)

    def get_latest_paired_record(self) -> Optional[PairedKeyRecord]:
        records = [r for r in self._desktop_store.list_records() if r.confirmed]
        return records[0] if records else None

    def on_shutdown(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        self._server.stop()
