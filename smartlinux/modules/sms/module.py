"""Unified Messages SmartModule (SMS + MMS attachments up to 15 MB + inline Emoji picker)."""

from __future__ import annotations

import mimetypes
import threading
from pathlib import Path
from typing import List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from smartlinux.core.i18n import t
from smartlinux.core.icons import create_message_bubble_circle_image
from smartlinux.core.models import MmsAttachment, SmsThread
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.contacts.module import ContactsModule
from smartlinux.modules.emoji.module import EmojiModule
from smartlinux.modules.mms.module import MmsModule
from smartlinux.modules.mms.service import MmsService
from smartlinux.modules.sms.service import SmsService


def _format_file_size(size_bytes: int) -> str:
    if size_bytes >= 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{max(1, size_bytes // 1024)} KB"


class SmsModule(SmartModule):
    """Unified messaging module supporting text, file attachments up to 15 MB, and emoji picker."""

    module_id = "sms"
    title = "Wiadomości"
    icon_name = "mail-unread-symbolic"
    order = 10

    MAX_ATTACHMENT_BYTES = MmsService.MAX_ATTACHMENT_BYTES  # 15 MB

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = SmsService(context.bridge)
        self._active_thread_id: str = ""
        self._active_number: str = ""
        self._active_name: str = ""
        self._active_is_group: bool = False
        self._active_participants: List[str] = []
        self._active_participant_names: List[str] = []
        self._pending_attachments: List[MmsAttachment] = []
        self._downloading_urls: set[str] = set()
        self._loading_draft: bool = False
        self._draft_timer_id: Optional[int] = None

        self._threads_list: Optional[Gtk.ListBox] = None
        self._search_entry: Optional[Gtk.SearchEntry] = None
        self._messages_box: Optional[Gtk.Box] = None
        self._messages_scroll: Optional[Gtk.ScrolledWindow] = None
        self._header_name: Optional[Gtk.Label] = None
        self._header_number: Optional[Gtk.Label] = None
        self._call_shortcut_btn: Optional[Gtk.Button] = None
        self._input_entry: Optional[Gtk.Entry] = None
        self._attachments_strip: Optional[Gtk.Box] = None
        self._attachments_flow: Optional[Gtk.Box] = None
        self._attachments_size_lbl: Optional[Gtk.Label] = None

    def get_title(self) -> str:
        return t("nav.sms")

    def create_icon_widget(self, size: int = 20) -> Gtk.Widget:
        return create_message_bubble_circle_image(size)

    def on_initialize(self) -> None:
        self.context.events.subscribe("sms.open_recipient", self._on_open_recipient)
        self.context.events.subscribe("sms.updated", self._on_sms_updated)
        self.context.events.subscribe("device.paired", self._on_device_changed)
        self.context.events.subscribe("device.unpaired", self._on_device_changed)

    def on_activated(self) -> None:
        self._refresh_threads()
        self._render_active_chat()

    def _select_thread(self, thread: SmsThread) -> None:
        self._active_thread_id = thread.thread_id
        self._active_number = thread.phone_number
        self._active_name = self._resolve_thread_title(thread)
        self._active_is_group = thread.is_group
        self._active_participants = list(thread.participants)
        self._active_participant_names = list(thread.participant_names)

    def _clear_active_thread(self) -> None:
        self._active_thread_id = ""
        self._active_number = ""
        self._active_name = ""
        self._active_is_group = False
        self._active_participants = []
        self._active_participant_names = []

    def _resolve_contact_label(self, phone_or_name: str, fallback: str = "") -> str:
        raw = (phone_or_name or "").strip()
        if not raw:
            return fallback
        if fallback and fallback.strip() and fallback.strip() != raw:
            return fallback.strip()
        contacts_mod = self.context.registry.get_typed(ContactsModule)
        if contacts_mod is not None:
            resolved = contacts_mod.service.resolve_name(raw)
            if resolved and resolved != raw:
                return resolved
        return fallback or raw

    def _resolve_thread_title(self, thread: SmsThread) -> str:
        if thread.is_group:
            if thread.contact_name and thread.contact_name != thread.phone_number and not thread.contact_name.startswith("mms:"):
                return thread.contact_name
            names = [
                self._resolve_contact_label(p, thread.participant_names[idx] if idx < len(thread.participant_names) else "")
                for idx, p in enumerate(thread.participants)
            ]
            if names:
                head = ", ".join(names[:3])
                extra = len(names) - 3
                return f"{head} (+{extra})" if extra > 0 else head
            return thread.contact_name or thread.thread_id or thread.phone_number
        return self._resolve_contact_label(thread.phone_number, thread.contact_name)

    def _on_device_changed(self, **_payload: object) -> None:
        threads = self.service.list_threads()
        if threads:
            existing = self.service.find_thread_by_key(self._active_thread_id, self._active_number)
            if existing is None:
                self._select_thread(threads[0])
            else:
                self._select_thread(existing)
        else:
            self._clear_active_thread()
        self._refresh_threads()
        self._render_active_chat()

    def _on_sms_updated(self, **_payload: object) -> None:
        self._refresh_threads()
        self._render_active_chat()

    def _on_open_recipient(self, phone_number: str, contact_name: str = "") -> None:
        existing = self.service.find_thread(phone_number)
        if existing is not None:
            self._select_thread(existing)
            if contact_name:
                self._active_name = contact_name
        else:
            self._active_thread_id = ""
            self._active_number = phone_number
            self._active_name = contact_name or phone_number
            self._active_is_group = False
            self._active_participants = [phone_number]
            self._active_participant_names = [self._active_name]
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
        hdr_title = Gtk.Label(label=t("sms.header"), xalign=0)
        hdr_title.add_css_class("title-3")
        hdr_title.set_hexpand(True)
        left_hdr.append(hdr_title)

        new_btn = Gtk.Button(icon_name="list-add-symbolic")
        new_btn.set_tooltip_text(t("sms.new_tooltip"))
        new_btn.connect("clicked", lambda _b: self.context.navigate_to("contacts"))
        left_hdr.append(new_btn)
        left_inner.append(left_hdr)

        search = Gtk.SearchEntry(placeholder_text=t("sms.search_placeholder"))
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
        self._header_name = Gtk.Label(label=t("sms.select_chat"), xalign=0)
        self._header_name.add_css_class("heading")
        self._header_number = Gtk.Label(label=t("sms.select_chat_hint"), xalign=0)
        self._header_number.add_css_class("smart-muted")
        title_stack.append(self._header_name)
        title_stack.append(self._header_number)
        chat_hdr_inner.append(title_stack)

        call_shortcut = Gtk.Button(icon_name="call-start-symbolic")
        call_shortcut.add_css_class("smart-call-circle-btn")
        call_shortcut.set_tooltip_text(t("sms.call_tooltip"))
        call_shortcut.connect("clicked", self._on_call_active)
        self._call_shortcut_btn = call_shortcut
        chat_hdr_inner.append(call_shortcut)

        del_thread_btn = Gtk.Button(icon_name="user-trash-symbolic")
        del_thread_btn.add_css_class("flat")
        del_thread_btn.set_tooltip_text(t("sms.delete_thread_tooltip"))
        del_thread_btn.connect("clicked", lambda _b: self._confirm_delete_thread())
        chat_hdr_inner.append(del_thread_btn)

        chat_hdr.append(chat_hdr_inner)
        right_pane.append(chat_hdr)

        # Messages scroll area
        msg_scroll = Gtk.ScrolledWindow()
        msg_scroll.set_vexpand(True)
        msg_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._messages_scroll = msg_scroll

        messages_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        messages_box.set_margin_top(16)
        messages_box.set_margin_bottom(16)
        messages_box.set_margin_start(20)
        messages_box.set_margin_end(20)
        self._messages_box = messages_box
        msg_scroll.set_child(messages_box)
        right_pane.append(msg_scroll)

        # Composer card with pending attachments preview, paperclip button, emoji button, and text entry
        composer_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        composer_card.add_css_class("smart-card")
        composer_card.add_css_class("smart-composer-card")
        composer_card.set_margin_top(8)
        composer_card.set_margin_bottom(14)
        composer_card.set_margin_start(16)
        composer_card.set_margin_end(16)

        # Pending attachments strip (shown only when files are attached)
        att_strip = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        att_strip.set_visible(False)

        att_meta_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        att_hdr_lbl = Gtk.Label(label=t("sms.attachments"), xalign=0)
        att_hdr_lbl.add_css_class("smart-muted")
        att_hdr_lbl.set_hexpand(True)
        att_size_lbl = Gtk.Label(label="", xalign=1)
        att_size_lbl.add_css_class("smart-muted")
        self._attachments_size_lbl = att_size_lbl
        att_meta_row.append(att_hdr_lbl)
        att_meta_row.append(att_size_lbl)
        att_strip.append(att_meta_row)

        att_scroll = Gtk.ScrolledWindow()
        att_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        att_flow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._attachments_flow = att_flow
        att_scroll.set_child(att_flow)
        att_strip.append(att_scroll)

        self._attachments_strip = att_strip
        composer_card.append(att_strip)

        # Main input row: paperclip + emoji + text field + send
        composer_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        attach_btn = Gtk.Button(icon_name="smartlinux-paperclip-symbolic")
        attach_btn.add_css_class("flat")
        attach_btn.add_css_class("smart-composer-icon-btn")
        attach_btn.set_tooltip_text(t("sms.attach_tooltip"))
        attach_btn.connect("clicked", self._on_attach_clicked)
        composer_row.append(attach_btn)

        emoji_module = self.context.registry.get_typed(EmojiModule)
        if emoji_module is not None:
            composer_row.append(emoji_module.create_picker_button(self._insert_emoji))

        entry = Gtk.Entry(placeholder_text=t("sms.input_placeholder"))
        entry.set_hexpand(True)
        entry.connect("activate", lambda _e: self._on_send_clicked())
        entry.connect("changed", self._on_input_changed)
        self._input_entry = entry
        composer_row.append(entry)

        send_btn = Gtk.Button(label=t("sms.send"))
        send_btn.add_css_class("suggested-action")
        send_btn.connect("clicked", lambda _b: self._on_send_clicked())
        composer_row.append(send_btn)

        composer_card.append(composer_row)
        right_pane.append(composer_card)
        root.append(right_pane)

        self._refresh_threads()
        threads = self.service.list_threads()
        if threads and not self._active_number and not self._active_thread_id:
            self._select_thread(threads[0])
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

    def _on_attach_clicked(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("sms.file_dialog_title"))
        parent = self.context.get_window()
        dialog.open_multiple(parent, None, self._on_files_selected)

    def _on_files_selected(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            files = dialog.open_multiple_finish(result)
            if files is None:
                return
            added_count = 0
            for idx in range(files.get_n_items()):
                gfile = files.get_item(idx)
                if gfile is None:
                    continue
                path = gfile.get_path()
                if not path:
                    continue
                attachment = self._build_attachment(path)
                total_size = sum(a.size_bytes for a in self._pending_attachments) + attachment.size_bytes
                if total_size > self.MAX_ATTACHMENT_BYTES:
                    self.context.notify_toast(
                        t("sms.total_size_exceeded", size=_format_file_size(total_size))
                    )
                    continue
                self._pending_attachments.append(attachment)
                added_count += 1

            if added_count > 0:
                self._render_pending_attachments()
                if added_count == 1:
                    self.context.notify_toast(
                        t("sms.attachment_added", name=self._pending_attachments[-1].file_name)
                    )
                else:
                    self.context.notify_toast(t("sms.attachments_added", count=added_count))
        except Exception as exc:
            if "Dismissed" not in str(exc):
                self.context.notify_toast(str(exc))

    def _build_attachment(self, file_path: str) -> MmsAttachment:
        mms_module = self.context.registry.get_typed(MmsModule)
        if mms_module is not None:
            return mms_module.service.create_attachment_from_path(file_path)

        path = Path(file_path)
        if not path.is_file():
            raise FileNotFoundError(t("sms.file_not_found", path=file_path))
        size = path.stat().st_size
        if size > self.MAX_ATTACHMENT_BYTES:
            raise ValueError(t("sms.file_too_large", name=path.name, size=_format_file_size(size)))
        mime_type, _ = mimetypes.guess_type(str(path))
        return MmsAttachment(
            file_path=str(path),
            file_name=path.name,
            mime_type=mime_type or "application/octet-stream",
            size_bytes=size,
        )

    def _render_pending_attachments(self) -> None:
        if self._attachments_strip is None or self._attachments_flow is None:
            return
        while (child := self._attachments_flow.get_first_child()) is not None:
            self._attachments_flow.remove(child)

        if not self._pending_attachments:
            self._attachments_strip.set_visible(False)
            return

        total_bytes = sum(a.size_bytes for a in self._pending_attachments)
        if self._attachments_size_lbl is not None:
            self._attachments_size_lbl.set_text(f"{_format_file_size(total_bytes)} / 15 MB")

        for idx, att in enumerate(self._pending_attachments):
            chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            chip.add_css_class("smart-attachment-chip")

            if att.mime_type.startswith("image/") and Path(att.file_path).is_file():
                pic = Gtk.Picture.new_for_filename(att.file_path)
                pic.set_size_request(36, 36)
                pic.set_can_shrink(True)
                chip.append(pic)
            else:
                icon = Gtk.Image.new_from_icon_name("smartlinux-paperclip-symbolic")
                icon.set_pixel_size(16)
                chip.append(icon)

            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            meta.set_valign(Gtk.Align.CENTER)
            name_lbl = Gtk.Label(label=att.file_name, xalign=0)
            name_lbl.set_max_width_chars(20)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            size_lbl = Gtk.Label(label=_format_file_size(att.size_bytes), xalign=0)
            size_lbl.add_css_class("smart-muted")
            meta.append(name_lbl)
            meta.append(size_lbl)
            chip.append(meta)

            rm_btn = Gtk.Button(icon_name="window-close-symbolic")
            rm_btn.add_css_class("flat")
            rm_btn.set_valign(Gtk.Align.CENTER)
            rm_btn.set_tooltip_text(t("sms.remove_attachment_tooltip"))
            rm_btn.connect("clicked", self._make_remove_attachment_handler(idx))
            chip.append(rm_btn)

            self._attachments_flow.append(chip)

        self._attachments_strip.set_visible(True)

    def _make_remove_attachment_handler(self, index: int):
        def _remove(_btn: Gtk.Button) -> None:
            if 0 <= index < len(self._pending_attachments):
                self._pending_attachments.pop(index)
                self._render_pending_attachments()

        return _remove

    def _refresh_threads(self) -> None:
        if self._threads_list is None:
            return
        while (row := self._threads_list.get_first_child()) is not None:
            self._threads_list.remove(row)

        query = self._search_entry.get_text() if self._search_entry else ""
        drafts = self.service.list_drafts()
        for thread in self.service.list_threads(query):
            row = Gtk.ListBoxRow()
            row.thread_ref = thread  # type: ignore[attr-defined]

            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            box.set_margin_top(6)
            box.set_margin_bottom(6)
            box.set_margin_start(6)
            box.set_margin_end(6)

            display_name = self._resolve_thread_title(thread)
            if thread.is_group:
                initials = "👥"
            else:
                initials = display_name[0].upper() if display_name else "#"
            avatar = Gtk.Label(label=initials)
            avatar.add_css_class("smart-avatar")
            avatar.set_valign(Gtk.Align.CENTER)
            box.append(avatar)

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_box.set_hexpand(True)
            name_lbl = Gtk.Label(label=display_name, xalign=0)
            name_lbl.add_css_class("heading")
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            draft = drafts.get(thread.thread_id) or drafts.get(thread.phone_number)
            preview_text = (
                t("sms.draft_preview", text=draft.text)
                if draft is not None and draft.text.strip()
                else thread.last_message_preview
            )
            preview_lbl = Gtk.Label(label=preview_text, xalign=0)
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
            self._select_thread(thread)
            self._render_active_chat()

    def _ensure_remote_attachment_async(self, download_url: str, file_name: str) -> None:
        if not download_url or download_url in self._downloading_urls:
            return
        self._downloading_urls.add(download_url)

        def _worker() -> None:
            try:
                saved = self.service.download_attachment(download_url, file_name)
                if saved:
                    GLib.idle_add(self._render_active_chat)
            finally:
                self._downloading_urls.discard(download_url)

        threading.Thread(target=_worker, daemon=True).start()

    def _render_active_chat(self) -> None:
        if self._messages_box is None or self._header_name is None or self._header_number is None:
            return
        while (child := self._messages_box.get_first_child()) is not None:
            self._messages_box.remove(child)

        if not self._active_number and not self._active_thread_id:
            self._header_name.set_text(t("sms.select_chat"))
            self._header_number.set_text(t("sms.select_chat_hint"))
            if self._call_shortcut_btn is not None:
                self._call_shortcut_btn.set_visible(False)
            return

        thread = self.service.find_thread_by_key(self._active_thread_id, self._active_number)
        if thread is not None:
            self._select_thread(thread)

        self._header_name.set_text(self._active_name or self._active_number)
        if self._active_is_group:
            names = self._active_participant_names or self._active_participants
            shown = ", ".join(names[:5])
            if len(names) > 5:
                shown = f"{shown} (+{len(names) - 5})"
            self._header_number.set_text(
                t("sms.group_subtitle", count=max(len(self._active_participants), len(names)), members=shown)
            )
            if self._call_shortcut_btn is not None:
                self._call_shortcut_btn.set_visible(False)
        else:
            self._header_number.set_text(self._active_number)
            if self._call_shortcut_btn is not None:
                self._call_shortcut_btn.set_visible(True)

        self._load_active_draft()

        if thread is None or not thread.messages:
            empty = Gtk.Label(label=t("sms.empty_thread"))
            empty.add_css_class("smart-muted")
            empty.set_margin_top(24)
            self._messages_box.append(empty)
            return

        for msg in thread.messages:
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            row_box.set_halign(Gtk.Align.END if msg.is_outgoing else Gtk.Align.START)

            bubble = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            bubble.add_css_class("smart-bubble-out" if msg.is_outgoing else "smart-bubble-in")

            if thread.is_group and not msg.is_outgoing:
                sender_label = self._resolve_contact_label(msg.sender_id, msg.sender_name)
                if sender_label:
                    sender_lbl = Gtk.Label(label=sender_label, xalign=0)
                    sender_lbl.add_css_class("heading")
                    sender_lbl.set_max_width_chars(46)
                    sender_lbl.set_ellipsize(Pango.EllipsizeMode.END)
                    bubble.append(sender_lbl)

            if msg.subject:
                subj_lbl = Gtk.Label(label=t("mms.subject_label", subject=msg.subject), xalign=0, wrap=True)
                subj_lbl.add_css_class("smart-muted")
                subj_lbl.set_max_width_chars(46)
                bubble.append(subj_lbl)

            if msg.attachments:
                for att in msg.attachments:
                    if not att.file_path and att.download_url:
                        self._ensure_remote_attachment_async(att.download_url, att.file_name)
                    if att.mime_type.startswith("image/") and att.file_path and Path(att.file_path).is_file():
                        img_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
                        pic = Gtk.Picture.new_for_filename(att.file_path)
                        pic.set_size_request(210, 145)
                        pic.set_can_shrink(True)
                        img_box.append(pic)
                        cap = Gtk.Label(label=f"{att.file_name} ({_format_file_size(att.size_bytes)})", xalign=0)
                        cap.add_css_class("smart-muted")
                        cap.set_max_width_chars(32)
                        cap.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                        img_box.append(cap)
                        bubble.append(img_box)
                    else:
                        file_chip = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                        file_chip.add_css_class("smart-attachment-chip")
                        icon = Gtk.Image.new_from_icon_name("smartlinux-paperclip-symbolic")
                        icon.set_pixel_size(15)
                        file_chip.append(icon)
                        flbl = Gtk.Label(label=f"{att.file_name} · {_format_file_size(att.size_bytes)}", xalign=0)
                        flbl.set_max_width_chars(34)
                        flbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
                        file_chip.append(flbl)
                        bubble.append(file_chip)

            if msg.body:
                body_lbl = Gtk.Label(label=msg.body, xalign=0, wrap=True)
                body_lbl.set_max_width_chars(46)
                body_lbl.set_selectable(True)
                bubble.append(body_lbl)
            elif not msg.attachments and not msg.subject:
                empty_mms = Gtk.Label(label=t("sms.empty_mms_placeholder"), xalign=0, wrap=True)
                empty_mms.add_css_class("smart-muted")
                bubble.append(empty_mms)

            footer_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            time_lbl = Gtk.Label(label=msg.timestamp.strftime("%H:%M"), xalign=1 if msg.is_outgoing else 0)
            time_lbl.add_css_class("smart-muted")
            time_lbl.set_hexpand(True)
            footer_row.append(time_lbl)

            del_msg_btn = Gtk.Button(icon_name="user-trash-symbolic")
            del_msg_btn.add_css_class("flat")
            del_msg_btn.set_tooltip_text(t("sms.delete_message_tooltip"))
            del_msg_btn.connect("clicked", lambda _b, mid=msg.id: self._delete_single_message(mid))
            footer_row.append(del_msg_btn)
            bubble.append(footer_row)

            row_box.append(bubble)
            self._messages_box.append(row_box)

        GLib.idle_add(self._scroll_to_bottom)

    def _cancel_draft_timer(self) -> None:
        if self._draft_timer_id is not None:
            GLib.source_remove(self._draft_timer_id)
            self._draft_timer_id = None

    def _active_draft_key(self) -> str:
        if self._active_is_group and self._active_thread_id:
            return self._active_thread_id
        return self._active_number or self._active_thread_id

    def _on_input_changed(self, entry: Gtk.Entry) -> None:
        draft_key = self._active_draft_key()
        if self._loading_draft or not draft_key:
            return
        self._cancel_draft_timer()
        text = entry.get_text()

        def _flush_draft() -> bool:
            self._draft_timer_id = None
            threading.Thread(
                target=self.service.save_draft,
                args=(draft_key, text),
                daemon=True,
            ).start()
            return False

        self._draft_timer_id = GLib.timeout_add(600, _flush_draft)

    def _load_active_draft(self) -> None:
        draft_key = self._active_draft_key()
        if self._input_entry is None or not draft_key:
            return
        draft_text = self.service.get_draft_text(draft_key)
        if self._input_entry.get_text() != draft_text:
            self._loading_draft = True
            try:
                self._input_entry.set_text(draft_text)
            finally:
                self._loading_draft = False

    def _delete_single_message(self, message_id: str) -> None:
        if self.service.delete_message(message_id):
            self._refresh_threads()
            self._render_active_chat()
            self.context.notify_toast(t("sms.message_deleted_toast"))

    def _confirm_delete_thread(self) -> None:
        if not self._active_number:
            return
        target_name = self._active_name or self._active_number
        dialog = Adw.MessageDialog(
            transient_for=self.context.get_window(),
            heading=t("sms.confirm_delete_thread_heading", name=target_name),
            body=t("sms.confirm_delete_thread_body"),
        )
        dialog.add_response("cancel", t("settings.confirm_cancel"))
        dialog.add_response("delete", t("sms.confirm_delete_thread_action"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_dlg: Adw.MessageDialog, response: str) -> None:
            if response == "delete":
                target_key = self._active_thread_id or self._active_number
                if self.service.delete_thread(target_key):
                    self._clear_active_thread()
                    self._refresh_threads()
                    self._render_active_chat()
                    self.context.notify_toast(t("sms.thread_deleted_toast"))

        dialog.connect("response", on_response)
        dialog.present()

    def _scroll_to_bottom(self) -> bool:
        if self._messages_scroll is not None:
            vadj = self._messages_scroll.get_vadjustment()
            if vadj is not None:
                vadj.set_value(vadj.get_upper() - vadj.get_page_size())
        return False

    def _on_send_clicked(self) -> None:
        if self._input_entry is None:
            return
        raw_text = self._input_entry.get_text().strip()
        has_attachments = bool(self._pending_attachments)
        if not raw_text and not has_attachments:
            return
        if not self._active_number and not self._active_thread_id:
            self.context.notify_toast(t("sms.select_recipient_first"))
            return

        emoji_module = self.context.registry.get_typed(EmojiModule)
        final_text = emoji_module.expand_shortcodes(raw_text) if emoji_module else raw_text

        recipient_label = self._active_name or self._active_number
        self._cancel_draft_timer()
        is_group_send = self._active_is_group and len(self._active_participants) > 1
        try:
            if has_attachments or is_group_send:
                recipients = list(self._active_participants) if is_group_send else [self._active_number]
                attachments_to_send = list(self._pending_attachments)
                mms_module = self.context.registry.get_typed(MmsModule)
                if mms_module is not None:
                    mms_module.service.send_mms(recipients, "", final_text, attachments_to_send)
                else:
                    self.context.bridge.send_mms(recipients, "", final_text, attachments_to_send)
                if has_attachments:
                    self._pending_attachments.clear()
                    self._render_pending_attachments()
                    toast_msg = t("sms.sent_with_attachment", recipient=recipient_label)
                else:
                    toast_msg = t("sms.sent_group", count=len(recipients))
            else:
                self.service.send_message(self._active_number, final_text)
                toast_msg = t("sms.sent", recipient=recipient_label)
        except Exception as exc:
            self.context.notify_toast(t("sms.send_error", error=str(exc)))
            return

        self._loading_draft = True
        try:
            self._input_entry.set_text("")
        finally:
            self._loading_draft = False
        self.service.delete_draft(self._active_draft_key())
        self._refresh_threads()
        self._render_active_chat()
        self.context.notify_toast(toast_msg)

    def _on_call_active(self, _btn: Gtk.Button) -> None:
        if not self._active_number:
            return
        self.context.navigate_to("calls")
        self.context.events.publish(
            "calls.dial_number",
            phone_number=self._active_number,
            contact_name=self._active_name,
        )
