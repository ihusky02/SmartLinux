"""SMS SmartModule with split-view conversation list, chat bubbles, and embedded Emoji picker."""

from __future__ import annotations

from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango

from smartlinux.core.models import SmsThread
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.emoji.module import EmojiModule
from smartlinux.modules.sms.service import SmsService


class SmsModule(SmartModule):
    """Independent SMS messaging module integrated with Contacts, Calls, MMS, and Emoji."""

    module_id = "sms"
    title = "Wiadomości SMS"
    icon_name = "mail-unread-symbolic"
    order = 10

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = SmsService(context.bridge)
        self._active_number: str = ""
        self._active_name: str = ""

        self._threads_list: Optional[Gtk.ListBox] = None
        self._search_entry: Optional[Gtk.SearchEntry] = None
        self._messages_box: Optional[Gtk.Box] = None
        self._header_name: Optional[Gtk.Label] = None
        self._header_number: Optional[Gtk.Label] = None
        self._input_entry: Optional[Gtk.Entry] = None

    def on_initialize(self) -> None:
        self.context.events.subscribe("sms.open_recipient", self._on_open_recipient)

    def _on_open_recipient(self, phone_number: str, contact_name: str = "") -> None:
        self._active_number = phone_number
        self._active_name = contact_name or phone_number
        self._refresh_threads()
        self._render_active_chat()
        if self._input_entry is not None:
            self._input_entry.grab_focus()

    def build_view(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Left pane: conversation threads
        left_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left_pane.set_size_request(300, -1)
        left_pane.add_css_class("smart-sidebar")
        left_pane.set_margin_top(0)
        left_pane.set_margin_bottom(0)

        left_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left_inner.set_margin_top(16)
        left_inner.set_margin_bottom(12)
        left_inner.set_margin_start(14)
        left_inner.set_margin_end(14)
        left_inner.set_vexpand(True)

        left_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr_title = Gtk.Label(label="Wiadomości SMS", xalign=0)
        hdr_title.add_css_class("title-3")
        hdr_title.set_hexpand(True)
        left_hdr.append(hdr_title)

        new_btn = Gtk.Button(icon_name="list-add-symbolic")
        new_btn.set_tooltip_text("Wybierz kontakt do nowej wiadomości")
        new_btn.connect("clicked", lambda _b: self.context.navigate_to("contacts"))
        left_hdr.append(new_btn)
        left_inner.append(left_hdr)

        search = Gtk.SearchEntry(placeholder_text="Szukaj w SMS-ach...")
        search.connect("search-changed", lambda _e: self._refresh_threads())
        self._search_entry = search
        left_inner.append(search)

        threads_scroll = Gtk.ScrolledWindow()
        threads_scroll.set_vexpand(True)
        threads_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        threads_list = Gtk.ListBox()
        threads_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        threads_list.add_css_class("navigation-sidebar")
        threads_list.connect("row-selected", self._on_thread_row_selected)
        self._threads_list = threads_list
        threads_scroll.set_child(threads_list)
        left_inner.append(threads_scroll)
        left_pane.append(left_inner)
        root.append(left_pane)

        # Right pane: active thread view
        right_pane = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right_pane.set_hexpand(True)
        right_pane.set_vexpand(True)

        # Chat header
        chat_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chat_hdr.add_css_class("smart-topbar")
        chat_hdr.set_margin_top(0)
        chat_hdr_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        chat_hdr_inner.set_margin_top(12)
        chat_hdr_inner.set_margin_bottom(12)
        chat_hdr_inner.set_margin_start(18)
        chat_hdr_inner.set_margin_end(18)
        chat_hdr_inner.set_hexpand(True)

        title_stack = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_stack.set_hexpand(True)
        self._header_name = Gtk.Label(label="Wybierz rozmowę", xalign=0)
        self._header_name.add_css_class("heading")
        self._header_number = Gtk.Label(label="Kliknij wątek po lewej lub wybierz kontakt", xalign=0)
        self._header_number.add_css_class("smart-muted")
        title_stack.append(self._header_name)
        title_stack.append(self._header_number)
        chat_hdr_inner.append(title_stack)

        mms_shortcut = Gtk.Button(label="Wyślij MMS")
        mms_shortcut.set_tooltip_text("Przejdź do modułu MMS dla tego kontaktu")
        mms_shortcut.connect("clicked", self._on_open_mms_for_active)
        chat_hdr_inner.append(mms_shortcut)

        call_shortcut = Gtk.Button(icon_name="call-start-symbolic")
        call_shortcut.add_css_class("smart-call-btn")
        call_shortcut.set_tooltip_text("Zadzwoń do tego kontaktu")
        call_shortcut.connect("clicked", self._on_call_active)
        chat_hdr_inner.append(call_shortcut)

        chat_hdr.append(chat_hdr_inner)
        right_pane.append(chat_hdr)

        # Messages scroll area
        msg_scroll = Gtk.ScrolledWindow()
        msg_scroll.set_vexpand(True)
        msg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        messages_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        messages_box.set_margin_top(16)
        messages_box.set_margin_bottom(16)
        messages_box.set_margin_start(20)
        messages_box.set_margin_end(20)
        self._messages_box = messages_box
        msg_scroll.set_child(messages_box)
        right_pane.append(msg_scroll)

        # Composer bar with Emoji module hook
        composer_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        composer_wrap.add_css_class("smart-card")
        composer_wrap.set_margin_top(8)
        composer_wrap.set_margin_bottom(14)
        composer_wrap.set_margin_start(16)
        composer_wrap.set_margin_end(16)

        entry = Gtk.Entry(placeholder_text="Wpisz wiadomość SMS (obsługuje też skróty np. :smile:)...")
        entry.set_hexpand(True)
        entry.connect("activate", lambda _e: self._on_send_clicked())
        self._input_entry = entry
        composer_wrap.append(entry)

        emoji_module = self.context.registry.get_typed(EmojiModule)
        if emoji_module is not None:
            composer_wrap.append(emoji_module.create_picker_button(self._insert_emoji))

        send_btn = Gtk.Button(label="Wyślij")
        send_btn.add_css_class("suggested-action")
        send_btn.connect("clicked", lambda _b: self._on_send_clicked())
        composer_wrap.append(send_btn)

        right_pane.append(composer_wrap)
        root.append(right_pane)

        self._refresh_threads()
        threads = self.service.list_threads()
        if threads and not self._active_number:
            self._active_number = threads[0].phone_number
            self._active_name = threads[0].contact_name
        self._render_active_chat()
        return root

    def _insert_emoji(self, symbol: str) -> None:
        if self._input_entry is None:
            return
        pos = self._input_entry.get_position()
        current = self._input_entry.get_text()
        self._input_entry.set_text(current[:pos] + symbol + current[pos:])
        self._input_entry.set_position(pos + len(symbol))
        self._input_entry.grab_focus()

    def _refresh_threads(self) -> None:
        if self._threads_list is None:
            return
        while (row := self._threads_list.get_first_child()) is not None:
            self._threads_list.remove(row)

        query = self._search_entry.get_text() if self._search_entry else ""
        for thread in self.service.list_threads(query):
            row = Gtk.ListBoxRow()
            row.thread_ref = thread  # type: ignore[attr-defined]

            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(6)
            box.set_margin_end(6)

            initials = thread.contact_name[0].upper() if thread.contact_name else "#"
            avatar = Gtk.Label(label=initials)
            avatar.add_css_class("smart-avatar")
            avatar.set_valign(Gtk.Align.CENTER)
            box.append(avatar)

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_box.set_hexpand(True)
            name_lbl = Gtk.Label(label=thread.contact_name, xalign=0)
            name_lbl.add_css_class("heading")
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            preview_lbl = Gtk.Label(label=thread.last_message_preview, xalign=0)
            preview_lbl.add_css_class("smart-muted")
            preview_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            text_box.append(name_lbl)
            text_box.append(preview_lbl)
            box.append(text_box)

            row.set_child(box)
            self._threads_list.append(row)

    def _on_thread_row_selected(self, _list_box: Gtk.ListBox, row: Optional[Gtk.ListBoxRow]) -> None:
        if row is None:
            return
        thread: Optional[SmsThread] = getattr(row, "thread_ref", None)
        if thread is not None:
            self._active_number = thread.phone_number
            self._active_name = thread.contact_name
            self._render_active_chat()

    def _render_active_chat(self) -> None:
        if self._messages_box is None or self._header_name is None or self._header_number is None:
            return
        while (child := self._messages_box.get_first_child()) is not None:
            self._messages_box.remove(child)

        if not self._active_number:
            self._header_name.set_text("Wybierz rozmowę")
            self._header_number.set_text("Kliknij wątek po lewej lub wybierz kontakt")
            return

        self._header_name.set_text(self._active_name or self._active_number)
        self._header_number.set_text(self._active_number)

        thread = self.service.find_thread(self._active_number)
        if thread is None or not thread.messages:
            empty = Gtk.Label(label="Brak wiadomości w tym wątku. Napisz pierwszą wiadomość poniżej!")
            empty.add_css_class("smart-muted")
            empty.set_margin_top(24)
            self._messages_box.append(empty)
            return

        for msg in thread.messages:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            row_box.set_halign(Gtk.Align.END if msg.is_outgoing else Gtk.Align.START)

            bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            bubble.add_css_class("smart-bubble-out" if msg.is_outgoing else "smart-bubble-in")

            body_lbl = Gtk.Label(label=msg.body, xalign=0, wrap=True)
            body_lbl.set_max_width_chars(46)
            body_lbl.set_selectable(True)
            time_lbl = Gtk.Label(label=msg.timestamp.strftime("%H:%M"), xalign=1 if msg.is_outgoing else 0)
            time_lbl.add_css_class("smart-muted")

            bubble.append(body_lbl)
            bubble.append(time_lbl)
            row_box.append(bubble)
            self._messages_box.append(row_box)

    def _on_send_clicked(self) -> None:
        if self._input_entry is None:
            return
        raw_text = self._input_entry.get_text().strip()
        if not raw_text:
            return
        if not self._active_number:
            self.context.notify_toast("Wybierz najpierw odbiorcę z listy lub z modułu Kontakty.")
            return

        emoji_module = self.context.registry.get_typed(EmojiModule)
        final_text = emoji_module.expand_shortcodes(raw_text) if emoji_module else raw_text

        self.service.send_message(self._active_number, final_text)
        self._input_entry.set_text("")
        self._refresh_threads()
        self._render_active_chat()
        self.context.notify_toast(f"Wysłano SMS do {self._active_name or self._active_number}")

    def _on_call_active(self, _btn: Gtk.Button) -> None:
        if not self._active_number:
            return
        self.context.navigate_to("calls")
        self.context.events.publish(
            "calls.dial_number",
            phone_number=self._active_number,
            contact_name=self._active_name,
        )

    def _on_open_mms_for_active(self, _btn: Gtk.Button) -> None:
        if not self._active_number:
            return
        self.context.navigate_to("mms")
        self.context.events.publish(
            "mms.compose_to",
            phone_number=self._active_number,
            contact_name=self._active_name,
        )
