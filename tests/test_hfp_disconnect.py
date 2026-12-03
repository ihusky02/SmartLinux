"""Tests for automatic Bluetooth HFP disconnect detection and inactive/unclickable UI switch state."""

from __future__ import annotations

import base64
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

from smartlinux.core.bridge import HttpUbuntuTouchBridge, MockUbuntuTouchBridge
from smartlinux.core.i18n import set_language, t
from smartlinux.core.models import BluetoothHfpStatus
from smartlinux.core.registry import AppContext, EventBus, ModuleRegistry
from smartlinux.core.skeyx import PairedKeyRecord, verify_api_request
from smartlinux.modules.calls.module import CallsModule


class _FakeLabel:
    def __init__(self) -> None:
        self.label: str = ""

    def set_label(self, text: str) -> None:
        self.label = text


class _FakeSwitch:
    def __init__(self) -> None:
        self.active: bool = False
        self.state: bool = False
        self.sensitive: bool = True

    def set_active(self, val: bool) -> None:
        self.active = bool(val)

    def set_state(self, val: bool) -> None:
        self.state = bool(val)

    def set_sensitive(self, val: bool) -> None:
        self.sensitive = bool(val)


class HfpDisconnectDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        set_language("pl")

    def _make_pair_record(self, port: int) -> PairedKeyRecord:
        return PairedKeyRecord(
            pair_id="hfppair123456789",
            role="desktop",
            device_name="ubuntu-phablet",
            device_model="Fairphone 4 · Lomiri",
            peer_ip="127.0.0.1",
            peer_port=port,
            mac_pc="10:20:30:40:50:60",
            mac_phone="D4:6E:0E:24:04:AA",
            mac_pair_hash="deadbeef",
            master_key_b64=base64.b64encode(b"\x11" * 32).decode("ascii"),
            auth_key_b64=base64.b64encode(b"\xAA" * 32).decode("ascii"),
            enc_key_b64=base64.b64encode(b"\x22" * 32).decode("ascii"),
            paired_at="2026-12-03T05:30:00Z",
            confirmed=True,
            key_generation=1,
        )

    def test_http_bridge_unpaired_reports_disconnected_hfp(self) -> None:
        mock = MockUbuntuTouchBridge()
        mock.set_bluetooth_hfp_audio(True)
        bridge = HttpUbuntuTouchBridge(fallback=mock)

        status = bridge.get_bluetooth_hfp_status()
        self.assertFalse(status.phone_connected)
        self.assertFalse(status.connected)
        self.assertFalse(status.audio_routed)

        routed = bridge.set_bluetooth_hfp_audio(True)
        self.assertFalse(routed.phone_connected)
        self.assertFalse(routed.connected)
        self.assertFalse(routed.audio_routed)

    def test_http_bridge_detects_phone_unreachable_and_bt_disconnect(self) -> None:
        auth_key = b"\xAA" * 32
        hfp_state: Dict[str, Any] = {
            "available": True,
            "connected": True,
            "audio_routed": True,
            "device_name": "surface",
            "device_mac": "10:20:30:40:50:60",
        }

        class _HfpStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                ts = self.headers.get("X-SmartLinux-Timestamp", "")
                nonce = self.headers.get("X-SmartLinux-Nonce", "")
                sig = self.headers.get("X-SmartLinux-Signature", "")
                if not verify_api_request(auth_key, "GET", self.path, ts, nonce, b"", sig):
                    self.send_response(401)
                    self.end_headers()
                    return
                raw = json.dumps(hfp_state).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _HfpStubHandler)
        port = int(httpd.server_address[1])
        t_srv = threading.Thread(target=httpd.serve_forever, daemon=True)
        t_srv.start()

        mock = MockUbuntuTouchBridge()
        mock.set_bluetooth_hfp_audio(True)
        bridge = HttpUbuntuTouchBridge(fallback=mock)
        bridge.configure_pair(self._make_pair_record(port), start_websocket=False)

        try:
            # 1. Connected and actively routed
            st = bridge.get_bluetooth_hfp_status()
            self.assertTrue(st.phone_connected)
            self.assertTrue(st.connected)
            self.assertTrue(st.audio_routed)
            self.assertEqual(st.device_name, "surface")

            # 2. Bluetooth disconnects while Wi-Fi is still up (even if phone sent stale audio_routed=True)
            hfp_state["connected"] = False
            hfp_state["audio_routed"] = True
            st_bt_off = bridge.get_bluetooth_hfp_status()
            self.assertTrue(st_bt_off.phone_connected)
            self.assertFalse(st_bt_off.connected)
            self.assertFalse(st_bt_off.audio_routed)
            self.assertEqual(st_bt_off.device_name, "")
        finally:
            httpd.shutdown()
            httpd.server_close()

        # 3. Phone completely unreachable (HTTP server stopped) -> must NOT fall back to active mock
        st_offline = bridge.get_bluetooth_hfp_status()
        self.assertFalse(st_offline.phone_connected)
        self.assertFalse(st_offline.connected)
        self.assertFalse(st_offline.audio_routed)

        # 4. WebSocket state callback wrapper works even when assigned after configure_pair
        ws_events: List[bool] = []
        bridge._on_ws_state = ws_events.append
        bridge._handle_ws_state(False)
        bridge._handle_ws_state(True)
        self.assertEqual(ws_events, [False, True])

    def test_calls_module_switch_becomes_inactive_and_unclickable_on_disconnect(self) -> None:
        events = EventBus()
        registry = ModuleRegistry()
        toasts: List[str] = []
        bridge = MockUbuntuTouchBridge()
        ctx = AppContext(
            bridge=bridge,
            events=events,
            registry=registry,
            notify_toast=toasts.append,
            navigate_to=lambda _mid: None,
            get_window=lambda: None,
        )
        mod = CallsModule(ctx)
        mod.on_initialize()
        try:
            fake_lbl = _FakeLabel()
            fake_sw = _FakeSwitch()
            mod._hfp_status_lbl = fake_lbl  # type: ignore[assignment]
            mod._hfp_switch = fake_sw  # type: ignore[assignment]

            # Active HFP connection -> switch is ON and clickable
            mod._apply_hfp_status(
                BluetoothHfpStatus(
                    available=True,
                    connected=True,
                    audio_routed=True,
                    device_name="surface",
                    device_mac="10:20:30:40:50:60",
                    phone_connected=True,
                ),
                notify_on_disconnect=False,
            )
            self.assertTrue(fake_sw.active)
            self.assertTrue(fake_sw.state)
            self.assertTrue(fake_sw.sensitive)
            self.assertIn("surface", fake_lbl.label)

            # Phone WebSocket disconnects -> switch immediately becomes OFF and unclickable + toast
            events.publish("device.connection_changed", connected=False)
            self.assertFalse(fake_sw.active)
            self.assertFalse(fake_sw.state)
            self.assertFalse(fake_sw.sensitive)
            self.assertEqual(fake_lbl.label, t("calls.hfp_disconnected"))
            self.assertIn(t("calls.hfp_disconnected_toast"), toasts)

            # Phone reconnects over Bluetooth with audio_routed=False -> switch OFF but clickable
            events.publish(
                "bluetooth.hfp_changed",
                payload={
                    "available": True,
                    "connected": True,
                    "audio_routed": False,
                    "device_name": "surface",
                },
            )
            self.assertFalse(fake_sw.active)
            self.assertFalse(fake_sw.state)
            self.assertTrue(fake_sw.sensitive)
            self.assertEqual(fake_lbl.label, t("calls.hfp_connected", device="surface"))

            # Re-enable HFP via push event, then drop Bluetooth only -> OFF and unclickable
            events.publish(
                "bluetooth.hfp_changed",
                payload={
                    "available": True,
                    "connected": True,
                    "audio_routed": True,
                    "device_name": "surface",
                },
            )
            self.assertTrue(fake_sw.active)
            self.assertTrue(fake_sw.sensitive)

            toasts.clear()
            events.publish(
                "bluetooth.hfp_changed",
                payload={
                    "available": True,
                    "connected": False,
                    "audio_routed": False,
                },
            )
            self.assertFalse(fake_sw.active)
            self.assertFalse(fake_sw.state)
            self.assertFalse(fake_sw.sensitive)
            self.assertEqual(fake_lbl.label, t("calls.hfp_ready"))
            self.assertIn(t("calls.hfp_disconnected_toast"), toasts)
        finally:
            mod.on_shutdown()
            self.assertIsNone(mod._hfp_poll_timer_id)

    def test_calls_module_poll_interval_and_generation_guard(self) -> None:
        events = EventBus()
        registry = ModuleRegistry()
        bridge = MockUbuntuTouchBridge()
        ctx = AppContext(
            bridge=bridge,
            events=events,
            registry=registry,
            notify_toast=lambda _m: None,
            navigate_to=lambda _mid: None,
            get_window=lambda: None,
        )
        mod = CallsModule(ctx)
        self.assertGreater(mod.HFP_POLL_INTERVAL_SECONDS, 0)
        self.assertLessEqual(mod.HFP_POLL_INTERVAL_SECONDS, 10)

        fake_sw = _FakeSwitch()
        mod._hfp_switch = fake_sw  # type: ignore[assignment]
        mod._hfp_status_lbl = _FakeLabel()  # type: ignore[assignment]

        # Simulate stale poll result arriving after a newer disconnect event
        stale_gen = mod._hfp_generation
        mod._hfp_poll_in_flight = True
        mod._on_device_connection_changed(connected=False)
        self.assertFalse(fake_sw.sensitive)
        self.assertFalse(fake_sw.active)

        mod._on_hfp_poll_finished(
            BluetoothHfpStatus(
                available=True,
                connected=True,
                audio_routed=True,
                device_name="surface",
                phone_connected=True,
            ),
            stale_gen,
        )
        # Stale poll must be ignored; switch remains inactive & unclickable
        self.assertFalse(mod._hfp_poll_in_flight)
        self.assertFalse(fake_sw.active)
        self.assertFalse(fake_sw.sensitive)


if __name__ == "__main__":
    unittest.main()
