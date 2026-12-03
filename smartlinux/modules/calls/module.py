"""Calls SmartModule with split-view dialer, quick contacts, call log, and active call banner."""

from __future__ import annotations

import threading
from typing import Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from smartlinux.core.i18n import t
from smartlinux.core.icons import create_calls_circle_image
from smartlinux.core.models import BluetoothHfpStatus, CallStatus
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
    HFP_POLL_INTERVAL_SECONDS = 5

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = CallsService(context.bridge)
        self._timer_id: Optional[int] = None
        self._hfp_poll_timer_id: Optional[int] = None
        self._hfp_poll_in_flight: bool = False
        self._hfp_generation: int = 0
        self._last_hfp_status: Optional[BluetoothHfpStatus] = None

        self._number_entry: Optional[Gtk.Entry] = None
        self._active_call_card: Optional[Gtk.Box] = None
        self._call_title_lbl: Optional[Gtk.Label] = None
        self._call_sub_lbl: Optional[Gtk.Label] = None
        self._answer_btn: Optional[Gtk.Button] = None
        self._reject_btn: Optional[Gtk.Button] = None
        self._hangup_btn: Optional[Gtk.Button] = None
        self._hfp_status_lbl: Optional[Gtk.Label] = None
        self._hfp_switch: Optional[Gtk.Switch] = None
        self._syncing_hfp: bool = False
        self._history_box: Optional[Gtk.Box] = None

    def get_title(self) -> str:
        return t("nav.calls")

    def create_icon_widget(self, size: int = 22) -> Gtk.Widget:
        return create_calls_circle_image(size)

    def on_initialize(self) -> None:
        self.context.events.subscribe("calls.dial_number", self._on_dial_event)
        self.context.events.subscribe("calls.incoming", self._on_incoming_event)
        self.context.events.subscribe("calls.state_changed", self._on_call_state_changed)
        self.context.events.subscribe("bluetooth.hfp_changed", self._on_hfp_changed)
        self.context.events.subscribe("device.connection_changed", self._on_device_connection_changed)
        self._start_hfp_polling()

    def _on_call_state_changed(self, state: str = "", **_payload: object) -> None:
        if state in ("ended", "disconnected"):
            self._stop_timer()
            self.service.active_call = None
            self._withdraw_incoming_desktop_notif()
        self._update_call_banner()
        self._render_history()

    def _on_hfp_changed(self, payload: Optional[dict] = None, **_extra: object) -> None:
        if isinstance(payload, dict) and any(k in payload for k in ("available", "connected", "audio_routed")):
            self._hfp_generation += 1
            available = bool(payload.get("available", True))
            connected = bool(payload.get("connected", False)) and available
            audio_routed = bool(payload.get("audio_routed", False)) and connected
            self._apply_hfp_status(
                BluetoothHfpStatus(
                    available=available,
                    connected=connected,
                    audio_routed=audio_routed,
                    device_name=str(payload.get("device_name", "")) if connected else "",
                    device_mac=str(payload.get("device_mac", "")) if connected else "",
                    phone_connected=True,
                ),
                notify_on_disconnect=True,
            )
            return
        self._poll_hfp_status_async()

    def _on_device_connection_changed(self, connected: bool = False, **_payload: object) -> None:
        if not connected:
            self._hfp_generation += 1
            self._apply_hfp_status(
                BluetoothHfpStatus(
                    available=True,
                    connected=False,
                    audio_routed=False,
                    device_name="",
                    device_mac="",
                    phone_connected=False,
                ),
                notify_on_disconnect=True,
            )
            return
        self._poll_hfp_status_async()

    def _notify_incoming_desktop(self, contact_name: str, phone_number: str) -> None:
        from smartlinux.modules.notifications.module import NotificationsModule

        notif_mod = self.context.registry.get_typed(NotificationsModule)
        if notif_mod is not None:
            notif_mod.sink.show_incoming_call(contact_name, phone_number)

    def _withdraw_incoming_desktop_notif(self) -> None:
        from smartlinux.modules.notifications.module import NotificationsModule

        notif_mod = self.context.registry.get_typed(NotificationsModule)
        if notif_mod is not None:
            notif_mod.sink.withdraw_incoming_call()

    def on_shutdown(self) -> None:
        self._stop_timer()
        self._stop_hfp_polling()

    def _on_dial_event(self, phone_number: str, contact_name: str = "") -> None:
        if self._number_entry is not None:
            self._number_entry.set_text(phone_number)
        self._start_outgoing_call(phone_number, contact_name)

    def _on_incoming_event(self, phone_number: str, contact_name: str = "") -> None:
        resolved = contact_name or self._resolve_contact_name(phone_number)
        self.service.receive_incoming(phone_number, resolved)
        self._update_call_banner()
        self._render_history()
        self._notify_incoming_desktop(resolved, phone_number)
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

        reject_btn = Gtk.Button(label=t("calls.reject"))
        reject_btn.add_css_class("smart-hangup-btn")
        reject_btn.connect("clicked", lambda _b: self._on_reject_clicked())
        self._reject_btn = reject_btn
        btn_row.append(reject_btn)

        hangup_btn = Gtk.Button(label=t("calls.hangup_active"))
        hangup_btn.add_css_class("smart-hangup-btn")
        hangup_btn.connect("clicked", lambda _b: self._on_hangup_clicked())
        self._hangup_btn = hangup_btn
        btn_row.append(hangup_btn)
        call_card.append(btn_row)

        self._active_call_card = call_card
        left_col.append(call_card)

        # Bluetooth HFP Audio Routing Card (voice via PC microphone & speakers)
        hfp_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        hfp_card.add_css_class("smart-subtle-card")

        hfp_icon = Gtk.Image.new_from_icon_name("audio-headset-symbolic")
        hfp_icon.set_pixel_size(24)
        hfp_icon.set_valign(Gtk.Align.CENTER)
        hfp_card.append(hfp_icon)

        hfp_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hfp_text.set_hexpand(True)
        hfp_title = Gtk.Label(label=t("calls.hfp_title"), xalign=0)
        hfp_title.add_css_class("heading")
        self._hfp_status_lbl = Gtk.Label(label="", xalign=0, wrap=True)
        self._hfp_status_lbl.add_css_class("smart-muted")
        hfp_text.append(hfp_title)
        hfp_text.append(self._hfp_status_lbl)
        hfp_card.append(hfp_text)

        self._hfp_switch = Gtk.Switch()
        self._hfp_switch.set_valign(Gtk.Align.CENTER)
        self._hfp_switch.set_tooltip_text(t("calls.hfp_toggle_tooltip"))
        self._hfp_switch.connect("state-set", self._on_hfp_switch_toggled)
        hfp_card.append(self._hfp_switch)
        left_col.append(hfp_card)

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
        if self._last_hfp_status is not None:
            self._apply_hfp_status(self._last_hfp_status, notify_on_disconnect=False)
        else:
            self._apply_hfp_status(
                BluetoothHfpStatus(
                    available=True,
                    connected=False,
                    audio_routed=False,
                    phone_connected=False,
                ),
                notify_on_disconnect=False,
            )
        self._poll_hfp_status_async()
        self._render_history()
        return root

    def on_activated(self) -> None:
        self._poll_hfp_status_async()

    def _start_hfp_polling(self) -> None:
        self._stop_hfp_polling()
        self._hfp_poll_timer_id = GLib.timeout_add_seconds(
            self.HFP_POLL_INTERVAL_SECONDS,
            self._on_hfp_poll_tick,
        )

    def _stop_hfp_polling(self) -> None:
        if self._hfp_poll_timer_id is not None:
            GLib.source_remove(self._hfp_poll_timer_id)
            self._hfp_poll_timer_id = None

    def _on_hfp_poll_tick(self) -> bool:
        self._poll_hfp_status_async()
        return True

    def _poll_hfp_status_async(self) -> None:
        if self._hfp_poll_in_flight:
            return
        self._hfp_poll_in_flight = True
        generation = self._hfp_generation

        def _worker() -> None:
            try:
                status = self.service.get_hfp_status()
            except Exception:
                status = BluetoothHfpStatus(
                    available=True,
                    connected=False,
                    audio_routed=False,
                    phone_connected=False,
                )
            GLib.idle_add(self._on_hfp_poll_finished, status, generation)

        threading.Thread(target=_worker, name="smartlinux-hfp-poll", daemon=True).start()

    def _on_hfp_poll_finished(self, status: BluetoothHfpStatus, generation: int) -> bool:
        self._hfp_poll_in_flight = False
        if generation != self._hfp_generation:
            return False
        self._apply_hfp_status(status, notify_on_disconnect=True)
        return False

    def _refresh_hfp_card(self) -> None:
        self._apply_hfp_status(self.service.get_hfp_status(), notify_on_disconnect=True)

    def _apply_hfp_status(
        self,
        status: BluetoothHfpStatus,
        *,
        notify_on_disconnect: bool = False,
    ) -> None:
        was_routed = self._last_hfp_status.audio_routed if self._last_hfp_status is not None else False
        is_connected = status.available and status.phone_connected and status.connected
        is_routed = is_connected and status.audio_routed

        normalized = BluetoothHfpStatus(
            available=status.available,
            connected=is_connected,
            audio_routed=is_routed,
            device_name=status.device_name if is_connected else "",
            device_mac=status.device_mac if is_connected else "",
            phone_connected=status.phone_connected,
        )
        self._last_hfp_status = normalized

        if self._hfp_status_lbl is not None:
            if not normalized.available:
                self._hfp_status_lbl.set_label(t("calls.hfp_unavailable"))
            elif not normalized.phone_connected:
                self._hfp_status_lbl.set_label(t("calls.hfp_disconnected"))
            elif normalized.audio_routed:
                self._hfp_status_lbl.set_label(
                    t("calls.hfp_routed", device=normalized.device_name or "Bluetooth HFP")
                )
            elif normalized.connected:
                self._hfp_status_lbl.set_label(
                    t("calls.hfp_connected", device=normalized.device_name or "Bluetooth HFP")
                )
            else:
                self._hfp_status_lbl.set_label(t("calls.hfp_ready"))
        if self._hfp_switch is not None:
            self._syncing_hfp = True
            try:
                self._hfp_switch.set_active(normalized.audio_routed)
                self._hfp_switch.set_state(normalized.audio_routed)
                self._hfp_switch.set_sensitive(normalized.available and normalized.connected)
            finally:
                self._syncing_hfp = False

        if notify_on_disconnect and was_routed and not normalized.connected:
            self.context.notify_toast(t("calls.hfp_disconnected_toast"))

    def _on_hfp_switch_toggled(self, _sw: Gtk.Switch, active: bool) -> bool:
        if self._syncing_hfp:
            return False
        self._hfp_generation += 1
        status = self.service.set_hfp_audio(active)
        self._apply_hfp_status(status, notify_on_disconnect=False)
        if active and not (status.available and status.phone_connected and status.connected):
            self.context.notify_toast(t("calls.hfp_disconnected_toast"))
        elif status.audio_routed:
            self.context.notify_toast(t("calls.hfp_enabled_toast"))
        else:
            self.context.notify_toast(t("calls.hfp_disabled_toast"))
        return True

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
        try:
            self.service.dial(phone_number, resolved)
        except Exception as exc:
            self.context.notify_toast(str(exc))
            return
        self._update_call_banner()
        self._start_timer()
        self._render_history()
        self.context.notify_toast(t("calls.dialing_toast", name=resolved))

    def _on_answer_clicked(self) -> None:
        if self.service.answer():
            self._withdraw_incoming_desktop_notif()
            self._update_call_banner()
            self._start_timer()
            self.context.notify_toast(t("calls.answered_toast"))

    def _on_reject_clicked(self) -> None:
        self._stop_timer()
        self._withdraw_incoming_desktop_notif()
        self.service.reject()
        self._update_call_banner()
        self._render_history()
        self.context.notify_toast(t("calls.rejected_toast"))

    def _on_hangup_clicked(self) -> None:
        self._stop_timer()
        self._withdraw_incoming_desktop_notif()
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
            if self._reject_btn is not None:
                self._reject_btn.set_visible(True)
            if self._hangup_btn is not None:
                self._hangup_btn.set_visible(False)
        else:
            from datetime import datetime

            secs = max(0, int((datetime.now() - call.started_at).total_seconds()))
            mins, rem = divmod(secs, 60)
            self._call_sub_lbl.set_text(
                t("calls.status_active", duration=f"{mins:02d}:{rem:02d}", number=call.phone_number)
            )
            if self._answer_btn is not None:
                self._answer_btn.set_visible(False)
            if self._reject_btn is not None:
                self._reject_btn.set_visible(False)
            if self._hangup_btn is not None:
                self._hangup_btn.set_visible(True)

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
