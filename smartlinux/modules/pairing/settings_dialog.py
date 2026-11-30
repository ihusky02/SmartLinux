"""Libadwaita Settings window for managing `skeyx` keys, re-pairing, and OS-reinstall recovery."""

from __future__ import annotations

from typing import TYPE_CHECKING

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

if TYPE_CHECKING:
    from smartlinux.modules.pairing.module import PairingModule


class SmartLinuxSettingsWindow(Adw.Window):
    """Modal Settings window for deleting `skeyx` keys and initiating clean re-pairing."""

    def __init__(self, parent: Gtk.Window, pairing_module: PairingModule) -> None:
        super().__init__(transient_for=parent, modal=True, title="Ustawienia Smart-Linux")
        self.set_default_size(600, 560)
        self._pairing = pairing_module
        self._keys_list_box: Gtk.Box | None = None
        self._summary_lbl: Gtk.Label | None = None
        self._build_ui()
        self._refresh_state()

    def _build_ui(self) -> None:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        header = Adw.HeaderBar()
        header.set_title_widget(Adw.WindowTitle(title="Ustawienia", subtitle="Bezpieczeństwo i parowanie skeyx"))
        root.append(header)

        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_vexpand(True)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        content.set_margin_top(18)
        content.set_margin_bottom(22)
        content.set_margin_start(20)
        content.set_margin_end(20)

        # Section 1: Storage & Re-pairing Policy
        policy_group = Adw.PreferencesGroup(
            title="Odzyskiwanie po reinstalacji systemu",
            description=(
                "Jeśli przeinstalujesz system Ubuntu na komputerze lub Ubuntu Touch na telefonie, "
                "zeskanowanie nowego kodu QR automatycznie wygeneruje nową generację klucza (rotacja klucza) "
                "i bezpiecznie zastąpi nieaktualny plik w folderze skeyx."
            ),
        )

        repair_row = Adw.ActionRow(
            title="Zezwalaj na ponowne parowanie (rotacja klucza)",
            subtitle="Pozwala ponownie sparować znane urządzenie po reinstalacji systemu na PC lub telefonie",
        )
        repair_switch = Gtk.Switch()
        repair_switch.set_valign(Gtk.Align.CENTER)
        repair_switch.set_active(self._pairing.allow_repair)
        repair_switch.connect("state-set", self._on_allow_repair_toggled)
        repair_row.add_suffix(repair_switch)
        repair_row.set_activatable_widget(repair_switch)
        policy_group.add(repair_row)

        folder_row = Adw.ActionRow(
            title="Katalog zaszyfrowanych kluczy (skeyx)",
            subtitle=str(self._pairing.desktop_store.skeyx_dir),
        )
        policy_group.add(folder_row)
        content.append(policy_group)

        # Section 2: Active Keys & Individual Reset
        keys_hdr = Gtk.Label(label="Zapisane klucze urządzeń", xalign=0)
        keys_hdr.add_css_class("heading")
        content.append(keys_hdr)

        self._summary_lbl = Gtk.Label(label="", xalign=0, wrap=True)
        self._summary_lbl.add_css_class("smart-muted")
        content.append(self._summary_lbl)

        self._keys_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        content.append(self._keys_list_box)

        # Section 3: Full Reset / Re-pair
        danger_group = Adw.PreferencesGroup(
            title="Reset parowania",
            description=(
                "Usunięcie kluczy bezpiecznie nadpisuje i usuwa pliki z folderu skeyx "
                "(w tym ewentualne uszkodzone klucze po przywróceniu kopii na nowym systemie) "
                "oraz natychmiast generuje nowy kod QR."
            ),
        )
        wipe_row = Adw.ActionRow(
            title="Wyczyść wszystkie klucze i sparuj ponownie",
            subtitle="Usuwa wszystkie pliki .skeyx i otwiera ekran parowania z nowym kodem QR",
        )
        wipe_btn = Gtk.Button(label="Usuń wszystko i sparuj")
        wipe_btn.set_valign(Gtk.Align.CENTER)
        wipe_btn.add_css_class("destructive-action")
        wipe_btn.connect("clicked", lambda _b: self._confirm_wipe_all())
        wipe_row.add_suffix(wipe_btn)
        danger_group.add(wipe_row)
        content.append(danger_group)

        scroll.set_child(content)
        root.append(scroll)
        self.set_content(root)

    def _on_allow_repair_toggled(self, _switch: Gtk.Switch, active: bool) -> bool:
        self._pairing.set_allow_repair(active)
        return False

    def _refresh_state(self) -> None:
        if self._keys_list_box is None or self._summary_lbl is None:
            return
        while (child := self._keys_list_box.get_first_child()) is not None:
            self._keys_list_box.remove(child)

        records = self._pairing.desktop_store.list_records()
        corrupted = self._pairing.desktop_store.list_corrupted_files()

        summary_parts = [f"Aktywne klucze: {len(records)}"]
        if corrupted:
            summary_parts.append(
                f"Wykryto nieczytelne pliki skeyx: {len(corrupted)} (np. po reinstalacji systemu — użyj resetu lub sparuj ponownie)"
            )
        self._summary_lbl.set_label(" · ".join(summary_parts))

        if not records:
            empty = Gtk.Label(
                label="Brak zapisanych kluczy w folderze skeyx. Przejdź do zakładki Parowanie, aby zeskanować kod QR.",
                xalign=0,
                wrap=True,
            )
            empty.add_css_class("smart-muted")
            self._keys_list_box.append(empty)
            return

        for rec in records:
            row_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row_card.add_css_class("smart-card")

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            title = Gtk.Label(label=f"{rec.device_name} (Gen #{rec.key_generation})", xalign=0)
            title.add_css_class("heading")
            sub = Gtk.Label(
                label=f"Pair ID: {rec.pair_id} · MAC Telefon: {rec.mac_phone}",
                xalign=0,
                wrap=True,
            )
            sub.add_css_class("smart-muted")
            info.append(title)
            info.append(sub)
            row_card.append(info)

            del_btn = Gtk.Button(label="Usuń klucz i sparuj ponownie")
            del_btn.set_valign(Gtk.Align.CENTER)
            del_btn.add_css_class("destructive-action")
            del_btn.connect("clicked", lambda _b, pid=rec.pair_id, name=rec.device_name: self._confirm_delete_one(pid, name))
            row_card.append(del_btn)
            self._keys_list_box.append(row_card)

    def _confirm_delete_one(self, pair_id: str, device_name: str) -> None:
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=f"Usunąć klucz dla „{device_name}”?",
            body=(
                "Klucz w folderze skeyx zostanie bezpiecznie usunięty (a jeśli telefon jest online, "
                "otrzyma powiadomienie o rozparowaniu). Następnie aplikacja automatycznie wygeneruje "
                "nowy kod QR do ponownego sparowania."
            ),
        )
        dialog.add_response("cancel", "Anuluj")
        dialog.add_response("delete", "Usuń i sparuj ponownie")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_dlg: Adw.MessageDialog, response: str) -> None:
            if response == "delete":
                self._pairing.delete_key_and_initiate_repair(pair_id)
                self.close()

        dialog.connect("response", on_response)
        dialog.present()

    def _confirm_wipe_all(self) -> None:
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Wyczyścić wszystkie klucze skeyx?",
            body=(
                "Wszystkie zapisane oraz nieczytelne pliki kluczy z katalogu skeyx zostaną bezpiecznie "
                "usunięte, a aplikacja uruchomi nowe parowanie kodem QR."
            ),
        )
        dialog.add_response("cancel", "Anuluj")
        dialog.add_response("wipe", "Wyczyść i sparuj ponownie")
        dialog.set_response_appearance("wipe", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_dlg: Adw.MessageDialog, response: str) -> None:
            if response == "wipe":
                self._pairing.wipe_all_keys_and_initiate_repair()
                self.close()

        dialog.connect("response", on_response)
        dialog.present()
