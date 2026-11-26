"""Contacts SmartModule providing address book browsing, multi-number selection, and quick dispatch."""

from __future__ import annotations

from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from smartlinux.core.models import Contact
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.contacts.service import ContactsService


class ContactsModule(SmartModule):
    """Independent Contacts module integrated with SMS, MMS, and Calls via EventBus."""

    module_id = "contacts"
    title = "Kontakty"
    icon_name = "avatar-default-symbolic"
    order = 40

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = ContactsService(context.bridge)
        self._list_box: Optional[Gtk.ListBox] = None
        self._search_entry: Optional[Gtk.SearchEntry] = None

    def build_view(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(24)
        root.set_margin_end(24)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        title = Gtk.Label(label="Kontakty", xalign=0)
        title.add_css_class("title-2")
        subtitle = Gtk.Label(label="Wybierz kontakt i numer, aby wysłać SMS, MMS lub zadzwonić", xalign=0)
        subtitle.add_css_class("smart-muted")
        title_box.append(title)
        title_box.append(subtitle)
        top_row.append(title_box)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.set_tooltip_text("Odśwież kontakty")
        refresh_btn.connect("clicked", lambda _b: self._reload_and_render())
        top_row.append(refresh_btn)
        root.append(top_row)

        search = Gtk.SearchEntry(placeholder_text="Szukaj po imieniu, nazwisku lub numerze telefonu...")
        search.connect("search-changed", lambda _e: self._render_contacts())
        self._search_entry = search
        root.append(search)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        list_box.add_css_class("background")
        self._list_box = list_box
        scrolled.set_child(list_box)
        root.append(scrolled)

        self._reload_and_render()
        return root

    def _reload_and_render(self) -> None:
        self.service.reload()
        self._render_contacts()

    def _render_contacts(self) -> None:
        if self._list_box is None:
            return
        while (row := self._list_box.get_first_child()) is not None:
            self._list_box.remove(row)

        query = self._search_entry.get_text() if self._search_entry else ""
        for contact in self.service.list_contacts(query):
            self._list_box.append(self._build_contact_row(contact))

    def _build_contact_row(self, contact: Contact) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.set_activatable(False)

        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class("smart-card")
        card.set_margin_bottom(8)

        avatar = Gtk.Label(label=contact.initials)
        avatar.add_css_class("smart-avatar")
        avatar.set_valign(Gtk.Align.CENTER)
        card.append(avatar)

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        info_box.set_hexpand(True)
        info_box.set_valign(Gtk.Align.CENTER)

        name_lbl = Gtk.Label(label=contact.name, xalign=0)
        name_lbl.add_css_class("heading")
        info_box.append(name_lbl)

        selected_number = {"value": contact.primary_number}

        if len(contact.phone_numbers) > 1:
            model = Gtk.StringList.new(contact.phone_numbers)
            dropdown = Gtk.DropDown(model=model)
            dropdown.set_halign(Gtk.Align.START)

            def _on_num_changed(dd: Gtk.DropDown, _param: object) -> None:
                idx = dd.get_selected()
                if 0 <= idx < len(contact.phone_numbers):
                    selected_number["value"] = contact.phone_numbers[idx]

            dropdown.connect("notify::selected", _on_num_changed)
            info_box.append(dropdown)
        else:
            num_lbl = Gtk.Label(label=contact.primary_number, xalign=0)
            num_lbl.add_css_class("smart-muted")
            info_box.append(num_lbl)

        card.append(info_box)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        actions.set_valign(Gtk.Align.CENTER)

        sms_btn = Gtk.Button(label="SMS")
        sms_btn.set_tooltip_text("Napisz wiadomość SMS")
        sms_btn.connect(
            "clicked",
            lambda _b: self._dispatch_sms(contact.name, selected_number["value"]),
        )
        actions.append(sms_btn)

        mms_btn = Gtk.Button(label="MMS")
        mms_btn.set_tooltip_text("Wyślij wiadomość MMS z załącznikiem")
        mms_btn.connect(
            "clicked",
            lambda _b: self._dispatch_mms(contact.name, selected_number["value"]),
        )
        actions.append(mms_btn)

        call_btn = Gtk.Button(icon_name="call-start-symbolic")
        call_btn.add_css_class("smart-call-btn")
        call_btn.set_tooltip_text("Zadzwoń")
        call_btn.connect(
            "clicked",
            lambda _b: self._dispatch_call(contact.name, selected_number["value"]),
        )
        actions.append(call_btn)

        card.append(actions)
        row.set_child(card)
        return row

    def _dispatch_sms(self, contact_name: str, phone_number: str) -> None:
        self.context.navigate_to("sms")
        self.context.events.publish("sms.open_recipient", contact_name=contact_name, phone_number=phone_number)

    def _dispatch_mms(self, contact_name: str, phone_number: str) -> None:
        self.context.navigate_to("mms")
        self.context.events.publish("mms.compose_to", contact_name=contact_name, phone_number=phone_number)

    def _dispatch_call(self, contact_name: str, phone_number: str) -> None:
        self.context.navigate_to("calls")
        self.context.events.publish("calls.dial_number", contact_name=contact_name, phone_number=phone_number)
