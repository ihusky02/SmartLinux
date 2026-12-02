"""MMS SmartModule with multimedia composer, native GTK4 attachment picker, image previews, and Emoji hook."""

from __future__ import annotations

from typing import List, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk, Pango

from smartlinux.core.i18n import t
from smartlinux.core.models import MmsAttachment
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.emoji.module import EmojiModule
from smartlinux.modules.mms.service import MmsService


class MmsModule(SmartModule):
    """Independent MMS module designed for Ubuntu Touch nuntium multimedia messaging."""

    module_id = "mms"
    title = "Wiadomości MMS"
    icon_name = "mail-attachment-symbolic"
    order = 20
    show_in_navigation = False

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = MmsService(context.bridge)
        self._pending_attachments: List[MmsAttachment] = []

        self._recipient_entry: Optional[Gtk.Entry] = None
        self._subject_entry: Optional[Gtk.Entry] = None
        self._body_entry: Optional[Gtk.Entry] = None
        self._attachments_box: Optional[Gtk.Box] = None
        self._history_box: Optional[Gtk.Box] = None

    def get_title(self) -> str:
        return t("nav.mms")

    def on_initialize(self) -> None:
        self.context.events.subscribe("mms.compose_to", self._on_compose_to)

    def _on_compose_to(self, phone_number: str, contact_name: str = "") -> None:
        if self._recipient_entry is not None:
            self._recipient_entry.set_text(phone_number)
        if self._subject_entry is not None and contact_name:
            self._subject_entry.set_placeholder_text(t("mms.subject_for", name=contact_name))
        if self._body_entry is not None:
            self._body_entry.grab_focus()

    def build_view(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(24)
        root.set_margin_end(24)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Left column: MMS Composer Card
        composer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        composer.add_css_class("smart-card")
        composer.set_size_request(420, -1)

        c_title = Gtk.Label(label=t("mms.new_title"), xalign=0)
        c_title.add_css_class("title-3")
        c_sub = Gtk.Label(label=t("mms.new_subtitle"), xalign=0, wrap=True)
        c_sub.add_css_class("smart-muted")
        composer.append(c_title)
        composer.append(c_sub)

        rec_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._recipient_entry = Gtk.Entry(placeholder_text=t("mms.recipient_placeholder"))
        self._recipient_entry.set_hexpand(True)
        pick_contact_btn = Gtk.Button(label=t("mms.contacts_btn"))
        pick_contact_btn.connect("clicked", lambda _b: self.context.navigate_to("contacts"))
        rec_row.append(self._recipient_entry)
        rec_row.append(pick_contact_btn)
        composer.append(rec_row)

        self._subject_entry = Gtk.Entry(placeholder_text=t("mms.subject_placeholder"))
        composer.append(self._subject_entry)

        body_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._body_entry = Gtk.Entry(placeholder_text=t("mms.body_placeholder"))
        self._body_entry.set_hexpand(True)
        body_row.append(self._body_entry)

        emoji_module = self.context.registry.get_typed(EmojiModule)
        if emoji_module is not None:
            body_row.append(emoji_module.create_picker_button(self._insert_emoji))
        composer.append(body_row)

        # Attachments section
        att_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        att_lbl = Gtk.Label(label=t("mms.attachments"), xalign=0)
        att_lbl.add_css_class("heading")
        att_lbl.set_hexpand(True)
        add_att_btn = Gtk.Button(label=t("mms.add_file_btn"))
        add_att_btn.connect("clicked", self._on_add_attachment_clicked)
        att_hdr.append(att_lbl)
        att_hdr.append(add_att_btn)
        composer.append(att_hdr)

        att_scroll = Gtk.ScrolledWindow()
        att_scroll.set_vexpand(True)
        att_scroll.set_min_content_height(140)
        self._attachments_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        att_scroll.set_child(self._attachments_box)
        composer.append(att_scroll)

        send_btn = Gtk.Button(label=t("mms.send_btn"))
        send_btn.add_css_class("suggested-action")
        send_btn.connect("clicked", lambda _b: self._on_send_mms())
        composer.append(send_btn)

        root.append(composer)

        # Right column: MMS History Feed
        history_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        history_col.set_hexpand(True)
        history_col.set_vexpand(True)

        h_title = Gtk.Label(label=t("mms.history_title"), xalign=0)
        h_title.add_css_class("title-3")
        history_col.append(h_title)

        h_scroll = Gtk.ScrolledWindow()
        h_scroll.set_vexpand(True)
        h_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        h_scroll.set_child(self._history_box)
        history_col.append(h_scroll)

        root.append(history_col)

        self._render_attachments()
        self._render_history()
        return root

    def _insert_emoji(self, symbol: str) -> None:
        if self._body_entry is None:
            return
        pos = self._body_entry.get_position()
        text = self._body_entry.get_text()
        self._body_entry.set_text(text[:pos] + symbol + text[pos:])
        self._body_entry.set_position(pos + len(symbol))
        self._body_entry.grab_focus()

    def _on_add_attachment_clicked(self, _btn: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title=t("mms.file_dialog_title"))
        parent = self.context.get_window()
        dialog.open(parent, None, self._on_file_selected)

    def _on_file_selected(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            gfile = dialog.open_finish(result)
            if gfile is None:
                return
            path = gfile.get_path()
            if not path:
                return
            attachment = self.service.create_attachment_from_path(path)
            self._pending_attachments.append(attachment)
            self._render_attachments()
            self.context.notify_toast(t("sms.attachment_added", name=attachment.file_name))
        except Exception as exc:
            if "Dismissed" not in str(exc):
                self.context.notify_toast(t("mms.attachment_error", error=exc))

    def _render_attachments(self) -> None:
        if self._attachments_box is None:
            return
        while (child := self._attachments_box.get_first_child()) is not None:
            self._attachments_box.remove(child)

        if not self._pending_attachments:
            empty = Gtk.Label(label=t("mms.no_attachments"), xalign=0)
            empty.add_css_class("smart-muted")
            self._attachments_box.append(empty)
            return

        for idx, att in enumerate(self._pending_attachments):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("smart-subtle-card")

            if att.mime_type.startswith("image/"):
                pic = Gtk.Picture.new_for_filename(att.file_path)
                pic.set_size_request(48, 48)
                row.append(pic)
            else:
                icon = Gtk.Image.new_from_icon_name("mail-attachment-symbolic")
                row.append(icon)

            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            meta.set_hexpand(True)
            meta.set_valign(Gtk.Align.CENTER)
            name_lbl = Gtk.Label(label=att.file_name, xalign=0)
            name_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            kb = max(1, att.size_bytes // 1024)
            info_lbl = Gtk.Label(label=f"{att.mime_type} · {kb} KB", xalign=0)
            info_lbl.add_css_class("smart-muted")
            meta.append(name_lbl)
            meta.append(info_lbl)
            row.append(meta)

            rm_btn = Gtk.Button(icon_name="edit-clear-symbolic")
            rm_btn.add_css_class("flat")
            rm_btn.set_tooltip_text(t("sms.remove_attachment_tooltip"))
            rm_btn.connect("clicked", self._make_remove_handler(idx))
            row.append(rm_btn)

            self._attachments_box.append(row)

    def _make_remove_handler(self, index: int):
        def _remove(_btn: Gtk.Button) -> None:
            if 0 <= index < len(self._pending_attachments):
                self._pending_attachments.pop(index)
                self._render_attachments()

        return _remove

    def _on_send_mms(self) -> None:
        if self._recipient_entry is None or self._subject_entry is None or self._body_entry is None:
            return
        recipients = [p.strip() for p in self._recipient_entry.get_text().split(",") if p.strip()]
        subject = self._subject_entry.get_text()
        raw_body = self._body_entry.get_text()

        emoji_module = self.context.registry.get_typed(EmojiModule)
        final_body = emoji_module.expand_shortcodes(raw_body) if emoji_module else raw_body

        try:
            self.service.send_mms(recipients, subject, final_body, self._pending_attachments)
            self._subject_entry.set_text("")
            self._body_entry.set_text("")
            self._pending_attachments.clear()
            self._render_attachments()
            self._render_history()
            self.context.notify_toast(t("mms.sent_toast", recipients=", ".join(recipients)))
        except (ValueError, RuntimeError) as err:
            self.context.notify_toast(str(err))

    def _render_history(self) -> None:
        if self._history_box is None:
            return
        while (child := self._history_box.get_first_child()) is not None:
            self._history_box.remove(child)

        for mms in self.service.list_messages():
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            card.add_css_class("smart-card")

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            rec = Gtk.Label(label=t("mms.to_label", recipients=", ".join(mms.recipients)), xalign=0)
            rec.add_css_class("heading")
            rec.set_hexpand(True)
            ts = Gtk.Label(label=mms.timestamp.strftime("%H:%M"), xalign=1)
            ts.add_css_class("smart-muted")
            top.append(rec)
            top.append(ts)
            card.append(top)

            if mms.subject:
                subj = Gtk.Label(label=t("mms.subject_label", subject=mms.subject), xalign=0, wrap=True)
                subj.add_css_class("smart-muted")
                card.append(subj)

            if mms.body:
                body = Gtk.Label(label=mms.body, xalign=0, wrap=True)
                card.append(body)

            if mms.attachments:
                att_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                for att in mms.attachments:
                    badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    badge.add_css_class("smart-subtle-card")
                    if att.mime_type.startswith("image/"):
                        pic = Gtk.Picture.new_for_filename(att.file_path)
                        pic.set_size_request(56, 56)
                        badge.append(pic)
                    badge.append(Gtk.Label(label=att.file_name))
                    att_row.append(badge)
                card.append(att_row)

            self._history_box.append(card)
