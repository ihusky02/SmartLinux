"""Tests for HMAC-authenticated HttpUbuntuTouchBridge, RFC 6455 WebSocket, SMS drafts/delete, HFP, and Notifications."""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

from smartlinux.core.bridge import HttpUbuntuTouchBridge, MockUbuntuTouchBridge
from smartlinux.core.skeyx import PairedKeyRecord, verify_api_request
from smartlinux.core.ws_client import SmartLinuxWebSocketClient, decode_ws_frame, encode_ws_frame


class RealtimeBridgeTests(unittest.TestCase):
    def _make_pair_record(self, port: int) -> PairedKeyRecord:
        auth_key = b"\xAA" * 32
        return PairedKeyRecord(
            pair_id="testpair12345678",
            role="desktop",
            device_name="Fairphone 4",
            device_model="Fairphone 4 · Lomiri",
            peer_ip="127.0.0.1",
            peer_port=port,
            mac_pc="10:20:30:40:50:60",
            mac_phone="D4:6E:0E:24:04:AA",
            mac_pair_hash="deadbeef",
            master_key_b64=base64.b64encode(b"\x11" * 32).decode("ascii"),
            auth_key_b64=base64.b64encode(auth_key).decode("ascii"),
            enc_key_b64=base64.b64encode(b"\x22" * 32).decode("ascii"),
            paired_at="2026-12-02T07:55:00Z",
            confirmed=True,
            key_generation=1,
        )

    def test_mock_bridge_sms_delete_drafts_notifications_and_hfp(self) -> None:
        bridge = MockUbuntuTouchBridge()

        # Drafts
        bridge.save_draft("+48 601 234 567", "Szkic testowy")
        self.assertEqual(bridge.list_drafts()["+48 601 234 567"].text, "Szkic testowy")
        bridge.send_sms("+48 601 234 567", "Wysłana wiadomość")
        self.assertNotIn("+48 601 234 567", bridge.list_drafts())

        # Delete single SMS & thread
        self.assertTrue(bridge.delete_sms("m1"))
        self.assertFalse(bridge.delete_sms("nonexistent"))
        self.assertTrue(bridge.delete_thread("+48 690 888 111"))

        # Notifications
        notifs = bridge.list_notifications()
        self.assertGreaterEqual(len(notifs), 1)
        self.assertTrue(bridge.dismiss_notification(notifs[0].id))
        self.assertNotIn(notifs[0].id, [n.id for n in bridge.list_notifications()])

        # Calls reject & Bluetooth HFP
        self.assertTrue(bridge.reject_call())
        hfp = bridge.set_bluetooth_hfp_audio(True)
        self.assertTrue(hfp.audio_routed)
        self.assertTrue(hfp.connected)

    def test_http_bridge_signs_hmac_requests_for_sms_calls_hfp_and_notifications(self) -> None:
        recorded_requests: List[Dict[str, Any]] = []
        auth_key = b"\xAA" * 32

        class _PhoneStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b""
                ts = self.headers.get("X-SmartLinux-Timestamp", "")
                nonce = self.headers.get("X-SmartLinux-Nonce", "")
                sig = self.headers.get("X-SmartLinux-Signature", "")
                valid = verify_api_request(auth_key, method, self.path, ts, nonce, raw_body, sig)
                recorded_requests.append({"method": method, "path": self.path, "valid_hmac": valid})

                if not valid:
                    self.send_response(401)
                    self.end_headers()
                    return

                resp: Dict[str, Any] = {"ok": True}
                if self.path == "/api/v1/bluetooth/hfp/route":
                    body = json.loads(raw_body.decode("utf-8"))
                    resp = {
                        "available": True,
                        "connected": True,
                        "audio_routed": bool(body.get("enabled")),
                        "device_name": "Fairphone 4 HFP",
                        "device_mac": "D4:6E:0E:24:04:AA",
                    }
                raw = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                self._handle("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._handle("POST")

            def do_PUT(self) -> None:  # noqa: N802
                self._handle("PUT")

            def do_DELETE(self) -> None:  # noqa: N802
                self._handle("DELETE")

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _PhoneStubHandler)
        port = int(httpd.server_address[1])
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        try:
            rec = self._make_pair_record(port)
            bridge = HttpUbuntuTouchBridge()
            bridge.configure_pair(rec, start_websocket=False)

            bridge.save_draft("+48 601 234 567", "Draft hello")
            bridge.delete_sms("m1")
            bridge.reject_call()
            bridge.dismiss_notification("notif-demo-1")
            hfp = bridge.set_bluetooth_hfp_audio(True)

            self.assertTrue(hfp.audio_routed)
            self.assertEqual(hfp.device_name, "Fairphone 4 HFP")
            self.assertEqual(len(recorded_requests), 5)
            for item in recorded_requests:
                self.assertTrue(item["valid_hmac"], f"Invalid HMAC on {item}")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_websocket_client_handshake_hmac_and_bidirectional_events(self) -> None:
        auth_key = b"\xBB" * 32
        received_on_client: List[tuple[str, Dict[str, Any]]] = []
        received_on_server: List[str] = []
        handshake_valid = {"ok": False}

        srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv_sock.bind(("127.0.0.1", 0))
        srv_sock.listen(1)
        port = srv_sock.getsockname()[1]

        def ws_server_worker() -> None:
            conn, _ = srv_sock.accept()
            try:
                raw = conn.recv(4096).decode("utf-8")
                headers = {}
                for line in raw.split("\r\n")[1:]:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                handshake_valid["ok"] = verify_api_request(
                    auth_key,
                    "GET",
                    "/api/v1/events",
                    headers.get("x-smartlinux-timestamp", ""),
                    headers.get("x-smartlinux-nonce", ""),
                    b"",
                    headers.get("x-smartlinux-signature", ""),
                )
                ws_key = headers["sec-websocket-key"]
                accept = base64.b64encode(
                    hashlib.sha1((ws_key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
                ).decode("ascii")
                resp = (
                    "HTTP/1.1 101 Switching Protocols\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                )
                conn.sendall(resp.encode("ascii"))

                # Push a phone notification event to desktop client (server frames are unmasked)
                push_msg = json.dumps(
                    {
                        "event": "notification.posted",
                        "payload": {"id": "n-99", "app_name": "Ubuntu Touch", "title": "Ping", "body": "Hello PC!"},
                    }
                ).encode("utf-8")
                conn.sendall(encode_ws_frame(0x1, push_msg, masked=False))

                # Read a frame sent back by the client
                opcode, payload = decode_ws_frame(conn)
                if opcode == 0x1:
                    received_on_server.append(payload.decode("utf-8"))
            finally:
                conn.close()
                srv_sock.close()

        t_srv = threading.Thread(target=ws_server_worker, daemon=True)
        t_srv.start()

        connected_evt = threading.Event()
        client = SmartLinuxWebSocketClient(
            host="127.0.0.1",
            port=port,
            pair_id="pair99",
            auth_key=auth_key,
            on_event=lambda et, pl: received_on_client.append((et, pl)),
            on_state_change=lambda st: connected_evt.set() if st else None,
            reconnect_delay=0.2,
        )
        client.start()
        try:
            self.assertTrue(connected_evt.wait(timeout=3.0))
            deadline = time.time() + 3.0
            while not received_on_client and time.time() < deadline:
                time.sleep(0.05)

            self.assertTrue(handshake_valid["ok"])
            self.assertEqual(len(received_on_client), 1)
            self.assertEqual(received_on_client[0][0], "notification.posted")
            self.assertEqual(received_on_client[0][1]["body"], "Hello PC!")

            self.assertTrue(client.send_event("notification.dismissed", {"id": "n-99"}))
            t_srv.join(timeout=3.0)
            self.assertEqual(len(received_on_server), 1)
            self.assertIn("notification.dismissed", received_on_server[0])
        finally:
            client.stop()

    def test_http_bridge_send_sms_surfaces_server_errors_and_parses_success(self) -> None:
        auth_key = b"\xAA" * 32

        class _SmsStubHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b""
                payload = json.loads(raw_body.decode("utf-8"))
                if payload.get("to") == "BAD":
                    err = json.dumps({"error": "oFono SendMessage error: InvalidFormat"}).encode("utf-8")
                    self.send_response(502)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(err)))
                    self.end_headers()
                    self.wfile.write(err)
                    return

                ok = json.dumps(
                    {
                        "id": "sms-real-1",
                        "phone_number": "+48601234567",
                        "body": payload.get("text", ""),
                        "is_outgoing": True,
                        "timestamp": "2026-12-02T11:20:00+00:00",
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(ok)))
                self.end_headers()
                self.wfile.write(ok)

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _SmsStubHandler)
        port = int(httpd.server_address[1])
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            rec = self._make_pair_record(port)
            bridge = HttpUbuntuTouchBridge()
            bridge.configure_pair(rec, start_websocket=False)

            sent = bridge.send_sms("+48 601 234 567", "Cześć z PC!")
            self.assertEqual(sent.id, "sms-real-1")
            self.assertEqual(sent.phone_number, "+48601234567")
            self.assertEqual(sent.body, "Cześć z PC!")

            with self.assertRaises(RuntimeError) as ctx:
                bridge.send_sms("BAD", "Fail")
            self.assertIn("InvalidFormat", str(ctx.exception))
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_http_bridge_parses_group_threads_and_downloads_attachments(self) -> None:
        auth_key = b"\xAA" * 32
        png_bytes = b"\x89PNG\r\n\x1a\nTESTDATA"

        class _GroupStubHandler(BaseHTTPRequestHandler):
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

                if self.path == "/api/v1/sms/threads":
                    body = json.dumps(
                        {
                            "threads": [
                                {
                                    "thread_id": "mms:grp99",
                                    "phone_number": "+48515001755",
                                    "contact_name": "Jan, Anna",
                                    "is_group": True,
                                    "participants": ["+48515001755", "+48601234567"],
                                    "participant_names": ["Jan", "Anna"],
                                    "messages": [
                                        {
                                            "id": "ev-grp-1",
                                            "phone_number": "+48515001755",
                                            "sender_id": "+48515001755",
                                            "sender_name": "Jan",
                                            "body": "Wiadomość grupowa!",
                                            "is_outgoing": False,
                                            "timestamp": "2026-12-02T11:05:00Z",
                                            "attachments": [
                                                {
                                                    "id": "utatt_1",
                                                    "file_name": "pic.png",
                                                    "mime_type": "image/png",
                                                    "size_bytes": len(png_bytes),
                                                    "download_url": "/api/v1/sms/attachments/utatt_1",
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ]
                        }
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/api/v1/sms/attachments/utatt_1":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png_bytes)))
                    self.end_headers()
                    self.wfile.write(png_bytes)
                else:
                    self.send_response(404)
                    self.end_headers()

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _GroupStubHandler)
        port = int(httpd.server_address[1])
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            rec = self._make_pair_record(port)
            bridge = HttpUbuntuTouchBridge()
            bridge.configure_pair(rec, start_websocket=False)

            threads = bridge.list_sms_threads()
            self.assertEqual(len(threads), 1)
            grp = threads[0]
            self.assertTrue(grp.is_group)
            self.assertEqual(grp.thread_id, "mms:grp99")
            self.assertEqual(grp.participant_names, ["Jan", "Anna"])
            self.assertEqual(grp.messages[0].sender_name, "Jan")
            self.assertEqual(grp.messages[0].body, "Wiadomość grupowa!")
            self.assertEqual(len(grp.messages[0].attachments), 1)
            self.assertIn("Jan:", grp.last_message_preview)

            saved = bridge.download_attachment("/api/v1/sms/attachments/utatt_1", "pic.png")
            self.assertIsNotNone(saved)
            assert saved is not None
            with open(saved, "rb") as fh:
                self.assertEqual(fh.read(), png_bytes)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
