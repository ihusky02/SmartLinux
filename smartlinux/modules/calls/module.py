"""Calls SmartModule with split-view dialer, quick contacts, call log, and active call banner."""

from __future__ import annotations

from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from smartlinux.core.i18n import t
from smartlinux.core.models import CallStatus
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.calls.service import CallsService
from smartlinux.modules.contacts.module import ContactsModule


class CallsModule(SmartModule):
    """Independent Voice Calls module integrating with Ubuntu Touch oFono VoiceCallManager."""

    module_id = "calls"
    title = "Połączenia"
    icon_name = "call-start-symbolic"
    order = 30

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = CallsService(context.bridge)
        self._timer_id: Optional[int] = None

        self._number_entry: Optional[Gtk.Entry] = None
        self._active_call_card: Optional[Gtk.Box] = None
        self._call_title_lbl: Optional[Gtk.Label] = None
        self._call_sub_lbl: Optional[Gtk.Label] = None
        self._answer_btn: Optional[Gtk.Button] = None
        self._history_box: Optional[Gtk.Box] = None

    def get_title(self) -> str:
        return t("nav.calls")

    def on_initialize(self) -> None:
        self.context.events.subscribe("calls.dial_number", self._on_dial_event)
        self.context.events.subscribe("calls.incoming", self._on_incoming_event)

    def on_shutdown(self) -> None:
        self._stop_timer()

    def _on_dial_event(self, phone_number: str, contact_name: str = "") -> None:
        if self._number_entry is not None:
            self._number_entry.set_text(phone_number)
        self._start_outgoing_call(phone_number, contact_name)

    def _on_incoming_event(self, phone_number: str, contact_name: str = "") -> None:
        resolved = contact_name or self._resolve_contact_name(phone_number)
        self.service.receive_incoming(phone_number, resolved)
        self._update_call_banner()
        self._render_history()
        self.context.notify_toast(t("calls.incoming_toast", name=resolved))

    def build_view(self) -> Gtk.Widget:
        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(24)
        root.set_margin_end(24)
        root.set_hexpand(True)
        root.set_vexpand(True)

        # Left column: active call card + call history + incoming call simulator
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        left_col.set_hexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label=t("calls.header"), xalign=0)
        title.add_css_class("title-2")
        title.set_hexpand(True)
        hdr.append(title)

        sim_btn = Gtk.Button(label=t("calls.simulate_btn"))
        sim_btn.set_tooltip_text(t("calls.simulate_tooltip"))
        sim_btn.connect(
            "clicked",
            lambda _b: self.context.events.publish(
                "calls.incoming",
                phone_number="+48 601 234 567",
                contact_name="Anna Kowalska",
            ),
        )
        hdr.append(sim_btn)
        left_col.append(hdr)

        # Active / Incoming Call Card
        call_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        call_card.add_css_class("smart-device-card")
        call_card.set_visible(False)

        self._call_title_lbl = Gtk.Label(label="", xalign=0)
        self._call_title_lbl.add_css_class("title-3")
        self._call_sub_lbl = Gtk.Label(label="", xalign=0)
        self._call_sub_lbl.add_css_class("smart-muted")
        call_card.append(self._call_title_lbl)
        call_card.append(self._call_sub_lbl)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        answer_btn = Gtk.Button(label=t("calls.answer"))
        answer_btn.add_css_class("smart-call-btn")
        answer_btn.connect("clicked", lambda _b: self._on_answer_clicked())
        self._answer_btn = answer_btn
        btn_row.append(answer_btn)

        hangup_btn = Gtk.Button(label=t("calls.hangup"))
        hangup_btn.add_css_class("smart-hangup-btn")
        hangup_btn.connect("clicked", lambda _b: self._on_hangup_clicked())
        btn_row.append(hangup_btn)
        call_card.append(btn_row)

        self._active_call_card = call_card
        left_col.append(call_card)

        hist_title = Gtk.Label(label=t("calls.recent_calls"), xalign=0)
        hist_title.add_css_class("heading")
        left_col.append(hist_title)

        hist_scroll = Gtk.ScrolledWindow()
        hist_scroll.set_vexpand(True)
        hist_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._history_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hist_scroll.set_child(self._history_box)
        left_col.append(hist_scroll)

        root.append(left_col)

        # Right column: full-height T9 dialer card
        dialer_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        dialer_card.add_css_class("smart-card")
        dialer_card.set_size_request(340, -1)
        dialer_card.set_valign(Gtk.Align.FILL)
        dialer_card.set_vexpand(True)

        input_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        num_entry = Gtk.Entry(placeholder_text=t("calls.number_placeholder"))
        num_entry.set_hexpand(True)
        num_entry.connect("activate", lambda _e: self._on_dial_button_clicked())
        self._number_entry = num_entry
        input_row.append(num_entry)

        back_btn = Gtk.Button(icon_name="edit-clear-symbolic")
        back_btn.add_css_class("flat")
        back_btn.set_tooltip_text(t("calls.backspace_tooltip"))
        back_btn.connect("clicked", lambda _b: self._backspace_digit())
        input_row.append(back_btn)
        dialer_card.append(input_row)

        grid = Gtk.Grid()
        grid.set_row_spacing(12)
        grid.set_column_spacing(10)
        grid.set_row_homogeneous(True)
        grid.set_column_homogeneous(True)
        grid.set_hexpand(True)
        grid.set_vexpand(True)
        grid.set_halign(Gtk.Align.FILL)
        grid.set_valign(Gtk.Align.FILL)

        keys = [
            ("1", " "), ("2", "ABC"), ("3", "DEF"),
            ("4", "GHI"), ("5", "JKL"), ("6", "MNO"),
            ("7", "PQRS"), ("8", "TUV"), ("9", "WXYZ"),
            ("*", ""), ("0", "+"), ("#", ""),
        ]
        for idx, (digit, sub) in enumerate(keys):
            btn = Gtk.Button()
            btn.add_css_class("smart-dial-key")
            btn.set_hexpand(True)
            btn.set_vexpand(True)
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            vbox.set_valign(Gtk.Align.CENTER)
            d_lbl = Gtk.Label(label=digit)
            d_lbl.add_css_class("title-2")
            vbox.append(d_lbl)
            if sub:
                s_lbl = Gtk.Label(label=sub)
                s_lbl.add_css_class("smart-muted")
                vbox.append(s_lbl)
            btn.set_child(vbox)
            btn.connect("clicked", self._make_digit_handler(digit))
            grid.attach(btn, idx % 3, idx // 3, 1, 1)

        dialer_card.append(grid)

        dial_btn = Gtk.Button(label=t("calls.dial_btn"))
        dial_btn.add_css_class("smart-call-btn")
        dial_btn.connect("clicked", lambda _b: self._on_dial_button_clicked())
        dialer_card.append(dial_btn)

        root.append(dialer_card)

        self._update_call_banner()
        self._render_history()
        return root

    def _make_digit_handler(self, digit: str):
        def _append(_btn: Gtk.Button) -> None:
            if self._number_entry is not None:
                self._number_entry.set_text(self._number_entry.get_text() + digit)

        return _append

    def _backspace_digit(self) -> None:
        if self._number_entry is None:
            return
        cur = self._number_entry.get_text()
        if cur:
            self._number_entry.set_text(cur[:-1])

    def _resolve_contact_name(self, phone_number: str) -> str:
        contacts_mod = self.context.registry.get_typed(ContactsModule)
        if contacts_mod is not None:
            return contacts_mod.service.resolve_name(phone_number)
        return phone_number

    def _on_dial_button_clicked(self) -> None:
        if self._number_entry is None:
            return
        number = self._number_entry.get_text().strip()
        if not number:
            self.context.notify_toast(t("calls.enter_number_toast"))
            return
        self._start_outgoing_call(number, self._resolve_contact_name(number))

    def _start_outgoing_call(self, phone_number: str, contact_name: str) -> None:
        resolved = contact_name or self._resolve_contact_name(phone_number)
        self.service.dial(phone_number, resolved)
        self._update_call_banner()
        self._start_timer()
        self._render_history()
        self.context.notify_toast(t("calls.dialing_toast", name=resolved))

    def _on_answer_clicked(self) -> None:
        if self.service.answer():
            self._update_call_banner()
            self._start_timer()
            self.context.notify_toast(t("calls.answered_toast"))

    def _on_hangup_clicked(self) -> None:
        self._stop_timer()
        self.service.end_call()
        self._update_call_banner()
        self._render_history()
        self.context.notify_toast(t("calls.ended_toast"))

    def _start_timer(self) -> None:
        self._stop_timer()
        self._timer_id = GLib.timeout_add_seconds(1, self._on_timer_tick)

    def _stop_timer(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _on_timer_tick(self) -> bool:
        if self.service.active_call is None or self.service.active_call.status != CallStatus.ACTIVE:
            self._timer_id = None
            return False
        self._update_call_banner()
        return True

    def _update_call_banner(self) -> None:
        if self._active_call_card is None or self._call_title_lbl is None or self._call_sub_lbl is None:
            return
        call = self.service.active_call
        if call is None:
            self._active_call_card.set_visible(False)
            return

        self._active_call_card.set_visible(True)
        self._call_title_lbl.set_text(call.contact_name)
        if call.status == CallStatus.RINGING:
            self._call_sub_lbl.set_text(t("calls.status_incoming", number=call.phone_number))
            if self._answer_btn is not None:
                self._answer_btn.set_visible(True)
        else:
            from datetime import datetime

            secs = max(0, int((datetime.now() - call.started_at).total_seconds()))
            mins, rem = divmod(secs, 60)
            self._call_sub_lbl.set_text(
                t("calls.status_active", duration=f"{mins:02d}:{rem:02d}", number=call.phone_number)
            )
            if self._answer_btn is not None:
                self._answer_btn.set_visible(False)

    def _render_history(self) -> None:
        if self._history_box is None:
            return
        while (child := self._history_box.get_first_child()) is not None:
            self._history_box.remove(child)

        if not self.service.history:
            empty = Gtk.Label(
                label=t("calls.empty_history"),
                xalign=0,
                wrap=True,
            )
            empty.add_css_class("smart-muted")
            self._history_box.append(empty)
            return

        for rec in self.service.history:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            card.add_css_class("smart-card")

            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            meta.set_hexpand(True)
            name_lbl = Gtk.Label(label=rec.contact_name, xalign=0)
            name_lbl.add_css_class("heading")
            kind = t("calls.kind_incoming") if rec.is_incoming else t("calls.kind_outgoing")
            sub_lbl = Gtk.Label(label=f"{kind} · {rec.phone_number} · {rec.started_at.strftime('%H:%M')}", xalign=0)
            sub_lbl.add_css_class("smart-muted")
            meta.append(name_lbl)
            meta.append(sub_lbl)
            card.append(meta)

            redial_btn = Gtk.Button(icon_name="call-start-symbolic")
            redial_btn.add_css_class("flat")
            redial_btn.set_tooltip_text(t("calls.redial_tooltip"))
            redial_btn.connect(
                "clicked",
                lambda _b, num=rec.phone_number, nm=rec.contact_name: self._start_outgoing_call(num, nm),
            )
            card.append(redial_btn)
            self._history_box.append(card)
