"""Pure-Python RFC 6455 WebSocket client with HMAC-SHA256 authentication for Smart-Linux.

Zero external dependencies so Smart-Linux Desktop can maintain a real-time bidirectional
event stream with Smart-Linux Touch (Ubuntu Touch) on any Ubuntu/Snap environment.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import socket
import struct
import threading
import time
from typing import Any, Callable, Dict, Optional

from smartlinux.core.skeyx import sign_api_request

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket connection closed by peer.")
        buf.extend(chunk)
    return bytes(buf)


def encode_ws_frame(opcode: int, payload: bytes, *, masked: bool = True) -> bytes:
    """Encodes a single RFC 6455 WebSocket frame (client frames are always masked)."""
    first_byte = 0x80 | (opcode & 0x0F)
    length = len(payload)
    mask_bit = 0x80 if masked else 0x00

    header = bytearray([first_byte])
    if length < 126:
        header.append(mask_bit | length)
    elif length < 65536:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))

    if masked:
        mask_key = secrets.token_bytes(4)
        header.extend(mask_key)
        masked_payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
        return bytes(header) + masked_payload
    return bytes(header) + payload


def decode_ws_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Reads and decodes a single RFC 6455 WebSocket frame from a connected socket."""
    b1, b2 = _recv_exact(sock, 2)
    opcode = b1 & 0x0F
    is_masked = bool(b2 & 0x80)
    length = b2 & 0x7F

    if length == 126:
        (length,) = struct.unpack("!H", _recv_exact(sock, 2))
    elif length == 127:
        (length,) = struct.unpack("!Q", _recv_exact(sock, 8))

    if length > 4 * 1024 * 1024:
        raise ValueError(f"WebSocket frame too large ({length} bytes).")

    mask_key = _recv_exact(sock, 4) if is_masked else b""
    payload = _recv_exact(sock, length) if length > 0 else b""
    if is_masked:
        payload = bytes(b ^ mask_key[i & 3] for i, b in enumerate(payload))
    return opcode, payload


class SmartLinuxWebSocketClient:
    """Background reconnecting WebSocket client for `ws://<phone_ip>:<port>/api/v1/events`."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        path: str = "/api/v1/events",
        pair_id: str = "",
        auth_key: bytes = b"",
        on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        on_state_change: Optional[Callable[[bool], None]] = None,
        reconnect_delay: float = 3.0,
    ) -> None:
        self.host = host
        self.port = port
        self.path = path
        self.pair_id = pair_id
        self.auth_key = auth_key
        self._on_event = on_event
        self._on_state_change = on_state_change
        self._reconnect_delay = reconnect_delay

        self._stop_event = threading.Event()
        self._send_lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._connected = False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="smartlinux-ws-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.sendall(encode_ws_frame(0x8, b"", masked=True))
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self._set_connected(False)

    def send_event(self, event_type: str, payload: Optional[Dict[str, Any]] = None) -> bool:
        """Sends a JSON event frame to the Ubuntu Touch companion daemon."""
        sock = self._sock
        if sock is None or not self._connected:
            return False
        raw = json.dumps({"event": event_type, "payload": payload or {}}, ensure_ascii=False).encode("utf-8")
        frame = encode_ws_frame(0x1, raw, masked=True)
        with self._send_lock:
            try:
                sock.sendall(frame)
                return True
            except OSError:
                return False

    def _set_connected(self, connected: bool) -> None:
        if self._connected != connected:
            self._connected = connected
            if self._on_state_change is not None:
                try:
                    self._on_state_change(connected)
                except Exception:
                    pass

    def _connect_once(self) -> socket.socket:
        sock = socket.create_connection((self.host, self.port), timeout=5.0)
        ws_key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        headers = [
            f"GET {self.path} HTTP/1.1",
            f"Host: {self.host}:{self.port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {ws_key}",
            "Sec-WebSocket-Version: 13",
        ]
        if self.pair_id and self.auth_key:
            ts = str(int(time.time()))
            nonce = secrets.token_hex(12)
            sig = sign_api_request(self.auth_key, "GET", self.path, ts, nonce, b"")
            headers.extend(
                [
                    f"X-SmartLinux-Pair-Id: {self.pair_id}",
                    f"X-SmartLinux-Timestamp: {ts}",
                    f"X-SmartLinux-Nonce: {nonce}",
                    f"X-SmartLinux-Signature: {sig}",
                ]
            )

        request_bytes = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii")
        sock.sendall(request_bytes)

        # Read HTTP 101 Switching Protocols response header without consuming WebSocket frame bytes
        resp_buf = bytearray()
        while not resp_buf.endswith(b"\r\n\r\n"):
            chunk = sock.recv(1)
            if not chunk:
                sock.close()
                raise ConnectionError("WebSocket handshake closed before HTTP headers completed.")
            resp_buf.extend(chunk)
            if len(resp_buf) > 16384:
                sock.close()
                raise ValueError("WebSocket handshake response headers too large.")

        header_end = resp_buf.index(b"\r\n\r\n")
        header_text = resp_buf[:header_end].decode("utf-8", errors="replace")
        lines = header_text.split("\r\n")
        if not lines or "101" not in lines[0]:
            sock.close()
            raise ConnectionError(f"WebSocket upgrade rejected: {lines[0] if lines else 'empty'}")

        expected_accept = base64.b64encode(
            hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()
        ).decode("ascii")
        resp_headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()
        if resp_headers.get("sec-websocket-accept") != expected_accept:
            sock.close()
            raise ConnectionError("Invalid Sec-WebSocket-Accept header.")

        sock.settimeout(30.0)
        return sock

    def _run_loop(self) -> None:
        delay = self._reconnect_delay
        while not self._stop_event.is_set():
            sock: Optional[socket.socket] = None
            try:
                sock = self._connect_once()
                self._sock = sock
                self._set_connected(True)
                delay = self._reconnect_delay

                while not self._stop_event.is_set():
                    try:
                        opcode, payload = decode_ws_frame(sock)
                    except socket.timeout:
                        # Send ping keepalive
                        with self._send_lock:
                            sock.sendall(encode_ws_frame(0x9, b"ping", masked=True))
                        continue

                    if opcode == 0x1:  # Text frame (JSON event)
                        self._dispatch_text(payload.decode("utf-8", errors="replace"))
                    elif opcode == 0x9:  # Ping -> Pong
                        with self._send_lock:
                            sock.sendall(encode_ws_frame(0xA, payload, masked=True))
                    elif opcode == 0x8:  # Close
                        break
            except Exception:
                pass
            finally:
                self._sock = None
                self._set_connected(False)
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass

            if not self._stop_event.is_set():
                self._stop_event.wait(timeout=delay)
                delay = min(delay * 1.5, 20.0)

    def _dispatch_text(self, text: str) -> None:
        if self._on_event is None:
            return
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return
        event_type = str(data.get("event") or data.get("type") or "").strip()
        payload = data.get("payload")
        if not isinstance(payload, dict):
            payload = {k: v for k, v in data.items() if k not in ("event", "type")}
        if event_type:
            try:
                self._on_event(event_type, payload)
            except Exception:
                pass
