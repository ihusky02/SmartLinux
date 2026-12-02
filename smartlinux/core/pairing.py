"""QR-code pairing protocol and local HTTP pairing server for SmartLinux <-> Ubuntu Touch.

Protocol overview (100% aligned with SmartLinux_Ubuntu_Touch_Ramy_Projektu.md):
1. Desktop generates a short-lived PairingSession (TTL=120s) containing:
   PC name, IP, port, hardware MAC, ephemeral X25519 public key, and 256-bit single-use qr_nonce.
2. Ubuntu Touch scans the QR code, verifies TTL, generates its own X25519 keypair,
   and sends POST /api/v1/pair/complete with phone MAC, public key, and HMAC proof of qr_nonce.
3. Both sides independently derive the exact same MAC-bound keys via HKDF-SHA256
   from (X25519_shared_secret || qr_nonce) and salt = SHA256("SmartLinux-MAC-BIND|" + sorted_macs).
4. Desktop atomically saves its encrypted `.skeyx` file in PC `skeyx/` (status pending ACK)
   and returns `pc_ack_hmac`.
5. Phone verifies `pc_ack_hmac`, atomically saves its encrypted `.skeyx` file in phone `skeyx/`,
   and sends POST /api/v1/pair/ack with `phone_ack_hmac` (or POST /api/v1/pair/rollback on failure).
6. Desktop verifies `phone_ack_hmac` and marks the `skeyx` record as confirmed & active.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import socket
import threading
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

from smartlinux.core.qrcode_svg import render_qr_svg
from smartlinux.core.skeyx import (
    PairedKeyRecord,
    SkeyxStore,
    canonical_mac_pair,
    compute_pair_ack,
    derive_pair_keys,
    detect_local_ip,
    detect_local_mac,
    normalize_mac,
    sign_api_request,
    verify_api_request,
    verify_pair_ack,
)

DEFAULT_PAIRING_TTL_SECONDS = 120
DEFAULT_PAIRING_PORT = 48721
AUTH_TIMESTAMP_SKEW_SECONDS = 30


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64u_decode(encoded: str) -> bytes:
    padding = "=" * ((4 - len(encoded) % 4) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _compute_nonce_proof(qr_nonce: bytes, session_id: str, phone_mac: str, phone_pub_b64: str) -> str:
    msg = f"PAIR-PROOF|{session_id}|{normalize_mac(phone_mac)}|{phone_pub_b64}".encode("utf-8")
    return hmac.new(qr_nonce, msg, hashlib.sha256).hexdigest()


def _verify_nonce_proof(
    qr_nonce: bytes,
    session_id: str,
    phone_mac: str,
    phone_pub_b64: str,
    candidate_hex: str,
) -> bool:
    expected = _compute_nonce_proof(qr_nonce, session_id, phone_mac, phone_pub_b64)
    return hmac.compare_digest(expected, candidate_hex.strip().lower())


@dataclass(frozen=True)
class QrPairingPayload:
    """Compact JSON payload embedded inside the SmartLinux pairing QR code."""

    version: int
    session_id: str
    pc_name: str
    pc_ip: str
    pc_port: int
    pc_mac: str
    pc_eph_pub_b64: str
    qr_nonce_b64: str
    expires_at: int

    def to_compact_json(self) -> str:
        obj = {
            "v": self.version,
            "sid": self.session_id,
            "name": self.pc_name,
            "ip": self.pc_ip,
            "port": self.pc_port,
            "mac": self.pc_mac,
            "pub": self.pc_eph_pub_b64,
            "nonce": self.qr_nonce_b64,
            "exp": self.expires_at,
        }
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    @classmethod
    def from_json(cls, raw: str) -> QrPairingPayload:
        data = json.loads(raw)
        if int(data.get("v", 0)) != 1:
            raise ValueError(f"Nieobsługiwana wersja protokołu QR: {data.get('v')!r}")
        return cls(
            version=1,
            session_id=str(data["sid"]),
            pc_name=str(data["name"]),
            pc_ip=str(data["ip"]),
            pc_port=int(data["port"]),
            pc_mac=normalize_mac(str(data["mac"])),
            pc_eph_pub_b64=str(data["pub"]),
            qr_nonce_b64=str(data["nonce"]),
            expires_at=int(data["exp"]),
        )

    @property
    def is_expired(self) -> bool:
        return time.time() > self.expires_at

    @property
    def qr_nonce_bytes(self) -> bytes:
        return _b64u_decode(self.qr_nonce_b64)

    @property
    def pc_eph_pub_bytes(self) -> bytes:
        return _b64u_decode(self.pc_eph_pub_b64)


@dataclass
class ActivePairingSession:
    """Server-side ephemeral pairing session held in memory until completed or expired."""

    payload: QrPairingPayload
    private_key: X25519PrivateKey
    consumed: bool = False
    pending_pair_id: Optional[str] = None
    pending_mac_pair: Optional[str] = None
    pending_auth_key: Optional[bytes] = None
    previous_record: Optional[PairedKeyRecord] = None

    @property
    def remaining_seconds(self) -> int:
        return max(0, int(self.payload.expires_at - time.time()))

    def render_qr_svg(self, pixel_size: int = 320, ecc: str = "L") -> str:
        return render_qr_svg(self.payload.to_compact_json(), ecc=ecc, border=4, pixel_size=pixel_size)


class PairingProtocolError(RuntimeError):
    """Raised when QR pairing validation, crypto handshake, or skeyx persistence fails."""


class DesktopPairingServer:
    """Background HTTPS/HTTP pairing endpoint for SmartLinux Desktop.

    Generates short-lived QR sessions, handles `/api/v1/pair/complete`,
    `/api/v1/pair/ack`, `/api/v1/pair/rollback`, `/api/v1/pair/verify`, and
    `DELETE /api/v1/pair`, supporting seamless key rotation / re-pairing after
    key deletion or fresh OS reinstallation on either device.
    """

    def __init__(
        self,
        store: Optional[SkeyxStore] = None,
        *,
        bind_host: str = "0.0.0.0",
        preferred_port: int = DEFAULT_PAIRING_PORT,
        pc_name: Optional[str] = None,
        pc_ip: Optional[str] = None,
        pc_mac: Optional[str] = None,
        allow_repair: bool = True,
        on_paired: Optional[Callable[[PairedKeyRecord], None]] = None,
        on_unpaired: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.store = store or SkeyxStore()
        self.bind_host = bind_host
        self.preferred_port = preferred_port
        self.pc_name = pc_name or socket.gethostname()
        self.pc_ip = pc_ip or detect_local_ip()
        self.pc_mac = normalize_mac(pc_mac) if pc_mac else detect_local_mac()
        self.allow_repair = allow_repair
        self._on_paired = on_paired
        self._on_unpaired = on_unpaired

        self._lock = threading.Lock()
        self._session: Optional[ActivePairingSession] = None
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._port: int = 0

    @property
    def is_running(self) -> bool:
        return self._httpd is not None

    @property
    def listen_port(self) -> int:
        return self._port

    @property
    def current_session(self) -> Optional[ActivePairingSession]:
        with self._lock:
            return self._session

    def start(self) -> int:
        """Starts the background pairing HTTP server and returns the bound port."""
        if self._httpd is not None:
            return self._port

        handler_cls = self._build_handler_class()
        try:
            httpd = ThreadingHTTPServer((self.bind_host, self.preferred_port), handler_cls)
        except OSError:
            httpd = ThreadingHTTPServer((self.bind_host, 0), handler_cls)
        httpd.daemon_threads = True

        self._httpd = httpd
        self._port = int(httpd.server_address[1])
        self._thread = threading.Thread(target=httpd.serve_forever, name="smartlinux-pairing-http", daemon=True)
        self._thread.start()
        return self._port

    def stop(self) -> None:
        """Cleanly stops the background pairing HTTP server."""
        httpd = self._httpd
        self._httpd = None
        if httpd is not None:
            try:
                httpd.shutdown()
                httpd.server_close()
            except OSError:
                pass

    def create_session(self, ttl_seconds: int = DEFAULT_PAIRING_TTL_SECONDS) -> ActivePairingSession:
        """Creates a new single-use QR pairing session (starts server automatically if needed)."""
        if not self.is_running:
            self.start()

        priv = X25519PrivateKey.generate()
        pub_bytes = priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        qr_nonce = secrets.token_bytes(32)
        now = int(time.time())

        payload = QrPairingPayload(
            version=1,
            session_id=str(uuid.uuid4()),
            pc_name=self.pc_name,
            pc_ip=self.pc_ip,
            pc_port=self._port,
            pc_mac=self.pc_mac,
            pc_eph_pub_b64=_b64u_encode(pub_bytes),
            qr_nonce_b64=_b64u_encode(qr_nonce),
            expires_at=now + ttl_seconds,
        )
        session = ActivePairingSession(payload=payload, private_key=priv)
        with self._lock:
            self._session = session
        return session

    def _handle_pair_complete(self, body: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
        with self._lock:
            session = self._session
            if session is None:
                return 404, {"error": "Brak aktywnej sesji parowania."}
            if session.payload.is_expired:
                return 410, {"error": "Kod QR wygasł. Wygeneruj nowy kod na komputerze."}
            if session.consumed:
                return 409, {"error": "Ten kod QR został już wykorzystany."}

            session_id = str(body.get("session_id", ""))
            if not hmac.compare_digest(session_id, session.payload.session_id):
                return 400, {"error": "Nieprawidłowy identyfikator sesji parowania."}

            try:
                phone_mac = normalize_mac(str(body["phone_mac"]))
                phone_pub_b64 = str(body["phone_eph_pub"])
                nonce_proof = str(body["nonce_proof"])
                phone_name = str(body.get("phone_name", "Ubuntu Touch"))
                phone_model = str(body.get("phone_model", "Ubuntu Touch Device"))
                phone_ip = str(body.get("phone_ip", ""))
                phone_port = int(body.get("phone_port", 0))
                phone_existing_gen = max(0, int(body.get("phone_existing_generation", 0)))
            except (KeyError, ValueError, TypeError) as exc:
                return 400, {"error": f"Niekompletne dane parowania: {exc}"}

            if not _verify_nonce_proof(
                session.payload.qr_nonce_bytes,
                session_id,
                phone_mac,
                phone_pub_b64,
                nonce_proof,
            ):
                return 401, {"error": "Nieprawidłowy podpis tokenu QR (nonce_proof)."}

            try:
                phone_pub = X25519PublicKey.from_public_bytes(_b64u_decode(phone_pub_b64))
                shared_secret = session.private_key.exchange(phone_pub)
                derived = derive_pair_keys(
                    shared_secret=shared_secret,
                    qr_nonce=session.payload.qr_nonce_bytes,
                    mac_pc=session.payload.pc_mac,
                    mac_phone=phone_mac,
                )
            except Exception as exc:
                return 400, {"error": f"Błąd wymiany kluczy X25519/HKDF: {exc}"}

            # Detect existing key (normal re-pairing or corrupted leftover after OS reinstall)
            previous_record: Optional[PairedKeyRecord] = None
            pc_existing_gen = self.store.peek_envelope_generation(derived.pair_id)
            try:
                previous_record = self.store.load_record(derived.pair_id)
            except Exception:
                # Stale/undecryptable key (e.g. copied after OS reinstall) — allow clean overwrite
                previous_record = None

            if previous_record is not None and previous_record.confirmed and not self.allow_repair:
                return 409, {
                    "code": "REPAIR_DISABLED",
                    "error": "Ponowne parowanie istniejącego urządzenia jest wyłączone w ustawieniach.",
                }

            prev_gen = max(
                pc_existing_gen,
                previous_record.key_generation if previous_record is not None else 0,
                phone_existing_gen,
            )
            next_generation = prev_gen + 1 if prev_gen > 0 else 1
            re_paired = prev_gen > 0

            record = PairedKeyRecord(
                pair_id=derived.pair_id,
                role="desktop",
                device_name=phone_name,
                device_model=phone_model,
                peer_ip=phone_ip,
                peer_port=phone_port,
                mac_pc=session.payload.pc_mac,
                mac_phone=phone_mac,
                mac_pair_hash=derived.mac_pair_hash,
                master_key_b64=base64.b64encode(derived.master_key).decode("ascii"),
                auth_key_b64=base64.b64encode(derived.auth_key).decode("ascii"),
                enc_key_b64=base64.b64encode(derived.enc_key).decode("ascii"),
                paired_at=datetime.now(timezone.utc).isoformat(),
                confirmed=False,
                key_generation=next_generation,
            )
            self.store.save_record(record)

            session.consumed = True
            session.pending_pair_id = derived.pair_id
            session.pending_mac_pair = derived.mac_pair
            session.pending_auth_key = derived.auth_key
            session.previous_record = previous_record

            pc_ack = compute_pair_ack(derived.auth_key, session_id, derived.mac_pair, "desktop")
            return 200, {
                "status": "pending_ack",
                "pair_id": derived.pair_id,
                "key_generation": next_generation,
                "re_paired": re_paired,
                "mac_pair_hash": derived.mac_pair_hash,
                "pc_ack_hmac": pc_ack,
                "skeyx_saved": True,
            }

    def _restore_or_delete_pending(self, session: ActivePairingSession, pair_id: str) -> None:
        if session.previous_record is not None and session.previous_record.pair_id == pair_id:
            self.store.save_record(session.previous_record)
        else:
            self.store.delete_record(pair_id)
        session.pending_pair_id = None
        session.pending_auth_key = None
        session.previous_record = None

    def _handle_pair_ack(self, body: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
        callback_record: Optional[PairedKeyRecord] = None
        with self._lock:
            session = self._session
            if session is None or not session.pending_pair_id or not session.pending_auth_key or not session.pending_mac_pair:
                return 404, {"error": "Brak oczekującego parowania do potwierdzenia."}

            session_id = str(body.get("session_id", ""))
            pair_id = str(body.get("pair_id", ""))
            phone_ack = str(body.get("phone_ack_hmac", ""))

            if session_id != session.payload.session_id or pair_id != session.pending_pair_id:
                return 400, {"error": "Niezgodny session_id lub pair_id."}

            if not verify_pair_ack(
                session.pending_auth_key,
                session_id,
                session.pending_mac_pair,
                "phone",
                phone_ack,
            ):
                self._restore_or_delete_pending(session, pair_id)
                return 401, {"error": "Nieprawidłowy podpis PAIR_ACK telefonu — parowanie wycofane."}

            callback_record = self.store.mark_confirmed(pair_id)
            if callback_record is None:
                return 500, {"error": "Nie znaleziono zapisanego rekordu skeyx do potwierdzenia."}

            # Clear pending session state so it cannot be acknowledged twice
            session.pending_pair_id = None
            session.pending_auth_key = None
            session.previous_record = None

        if self._on_paired is not None and callback_record is not None:
            self._on_paired(callback_record)

        return 200, {
            "status": "paired",
            "pair_id": callback_record.pair_id,
            "key_generation": callback_record.key_generation,
            "confirmed": True,
        }

    def _handle_pair_rollback(self, body: Dict[str, Any]) -> tuple[int, Dict[str, Any]]:
        with self._lock:
            session = self._session
            if session is None or not session.pending_pair_id:
                return 200, {"status": "nothing_to_rollback"}
            pair_id = str(body.get("pair_id", ""))
            if pair_id == session.pending_pair_id:
                self._restore_or_delete_pending(session, pair_id)
            return 200, {"status": "rolled_back", "pair_id": pair_id}

    def _authenticate_headers(
        self,
        method: str,
        path: str,
        headers: Any,
        raw_body: bytes,
    ) -> tuple[Optional[PairedKeyRecord], Optional[tuple[int, Dict[str, Any]]]]:
        pair_id = str(headers.get("X-SmartLinux-Pair-Id", "")).strip()
        timestamp = str(headers.get("X-SmartLinux-Timestamp", "")).strip()
        nonce = str(headers.get("X-SmartLinux-Nonce", "")).strip()
        signature = str(headers.get("X-SmartLinux-Signature", "")).strip()

        if not pair_id or not timestamp or not nonce or not signature:
            return None, (401, {"code": "AUTH_HEADERS_MISSING", "error": "Brak nagłówków uwierzytelniających."})

        try:
            ts_int = int(timestamp)
        except ValueError:
            return None, (401, {"code": "AUTH_TIMESTAMP_INVALID", "error": "Nieprawidłowy znacznik czasu."})

        if abs(int(time.time()) - ts_int) > AUTH_TIMESTAMP_SKEW_SECONDS:
            return None, (401, {"code": "AUTH_TIMESTAMP_EXPIRED", "error": "Żądanie wygasło (różnica zegarów > 30 s)."})

        try:
            record = self.store.load_record(pair_id)
        except Exception:
            return None, (
                401,
                {
                    "status": "key_corrupted",
                    "code": "PAIR_KEY_CORRUPTED",
                    "repair_required": True,
                    "error": "Klucz skeyx po stronie komputera jest nieczytelny — wymagane ponowne parowanie QR.",
                },
            )

        if record is None or not record.confirmed:
            return None, (
                401,
                {
                    "status": "unpaired",
                    "code": "PAIR_KEY_UNKNOWN",
                    "repair_required": True,
                    "error": "Komputer nie posiada klucza dla tego urządzenia (usunięto klucz lub przeinstalowano system).",
                },
            )

        if not verify_api_request(record.auth_key, method, path, timestamp, nonce, raw_body, signature):
            return None, (
                401,
                {
                    "status": "key_mismatch",
                    "code": "PAIR_KEY_MISMATCH",
                    "repair_required": True,
                    "error": "Niezgodność klucza skeyx — zeskanuj nowy kod QR, aby sparować urządzenia ponownie.",
                },
            )

        return record, None

    def _handle_pair_verify(self, headers: Any, raw_body: bytes) -> tuple[int, Dict[str, Any]]:
        record, err = self._authenticate_headers("POST", "/api/v1/pair/verify", headers, raw_body)
        if err is not None or record is None:
            return err or (401, {"error": "Unauthorized"})
        return 200, {
            "status": "verified",
            "pair_id": record.pair_id,
            "key_generation": record.key_generation,
            "repair_required": False,
        }

    def _handle_remote_unpair(self, headers: Any, raw_body: bytes) -> tuple[int, Dict[str, Any]]:
        record, err = self._authenticate_headers("DELETE", "/api/v1/pair", headers, raw_body)
        if err is not None or record is None:
            return err or (401, {"error": "Unauthorized"})

        self.store.delete_record(record.pair_id)
        if self._on_unpaired is not None:
            self._on_unpaired(record.pair_id)
        return 200, {
            "status": "unpaired",
            "pair_id": record.pair_id,
            "repair_required": True,
        }

    def notify_peer_unpair_best_effort(self, record: PairedKeyRecord, timeout: float = 2.0) -> bool:
        """Best-effort HMAC-authenticated DELETE /api/v1/pair to notify peer when unpairing."""
        if not record.peer_ip or record.peer_port <= 0:
            return False
        path = "/api/v1/pair"
        url = f"http://{record.peer_ip}:{record.peer_port}{path}"
        ts = str(int(time.time()))
        nonce = secrets.token_hex(12)
        sig = sign_api_request(record.auth_key, "DELETE", path, ts, nonce, b"")
        req = urllib.request.Request(
            url,
            data=b"",
            headers={
                "X-SmartLinux-Pair-Id": record.pair_id,
                "X-SmartLinux-Timestamp": ts,
                "X-SmartLinux-Nonce": nonce,
                "X-SmartLinux-Signature": sig,
            },
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _build_handler_class(self) -> type[BaseHTTPRequestHandler]:
        server_ref = self

        class _PairingHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self) -> None:  # noqa: N802
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send_json(400, {"error": "Invalid Content-Length"})
                    return
                if length < 0 or length > 65536:
                    self._send_json(400, {"error": "Invalid payload size"})
                    return
                raw_body = self.rfile.read(length) if length > 0 else b""

                if self.path == "/api/v1/pair/verify":
                    code, resp = server_ref._handle_pair_verify(self.headers, raw_body)
                    self._send_json(code, resp)
                    return

                if not raw_body:
                    self._send_json(400, {"error": "Empty JSON body"})
                    return
                try:
                    body = json.loads(raw_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send_json(400, {"error": "Invalid JSON body"})
                    return

                if self.path == "/api/v1/pair/complete":
                    code, resp = server_ref._handle_pair_complete(body)
                elif self.path == "/api/v1/pair/ack":
                    code, resp = server_ref._handle_pair_ack(body)
                elif self.path == "/api/v1/pair/rollback":
                    code, resp = server_ref._handle_pair_rollback(body)
                else:
                    code, resp = 404, {"error": "Not Found"}

                self._send_json(code, resp)

            def do_DELETE(self) -> None:  # noqa: N802
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                raw_body = self.rfile.read(length) if 0 < length <= 65536 else b""
                if self.path == "/api/v1/pair":
                    code, resp = server_ref._handle_remote_unpair(self.headers, raw_body)
                else:
                    code, resp = 404, {"error": "Not Found"}
                self._send_json(code, resp)

        return _PairingHandler


class PhonePairingClient:
    """Ubuntu Touch phone-side QR pairing client (reusable in UT companion & desktop demo tests).

    Parses the desktop's QR code, performs X25519 + MAC-HKDF derivation,
    verifies desktop's PAIR_ACK, atomically saves the encrypted key into the phone's `skeyx/`
    directory, and sends final PAIR_ACK back to the desktop.
    """

    def __init__(
        self,
        phone_store: SkeyxStore,
        *,
        phone_name: str = "Fairphone 4 · Ubuntu Touch",
        phone_model: str = "Fairphone 4 · Lomiri",
        phone_mac: Optional[str] = None,
        phone_ip: Optional[str] = None,
        phone_port: int = 48722,
    ) -> None:
        self.phone_store = phone_store
        self.phone_name = phone_name
        self.phone_model = phone_model
        self.phone_mac = normalize_mac(phone_mac) if phone_mac else detect_local_mac()
        self.phone_ip = phone_ip or detect_local_ip()
        self.phone_port = phone_port

    @staticmethod
    def _post_json(url: str, payload: Dict[str, Any], timeout: float = 5.0) -> Dict[str, Any]:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=raw,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            try:
                detail = json.loads(err_body).get("error", err_body)
            except Exception:
                detail = err_body
            raise PairingProtocolError(f"HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise PairingProtocolError(f"Nie udało się połączyć z komputerem ({url}): {exc.reason}") from exc

    def pair_from_qr_json(self, qr_json: str, *, override_host: Optional[str] = None) -> PairedKeyRecord:
        """Executes the full QR pairing handshake and stores the encrypted key in phone `skeyx/`."""
        qr = QrPairingPayload.from_json(qr_json)
        if qr.is_expired:
            raise PairingProtocolError("Zeskanowany kod QR wygasł.")

        phone_priv = X25519PrivateKey.generate()
        phone_pub_bytes = phone_priv.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        phone_pub_b64 = _b64u_encode(phone_pub_bytes)
        nonce_proof = _compute_nonce_proof(qr.qr_nonce_bytes, qr.session_id, self.phone_mac, phone_pub_b64)

        host = override_host or qr.pc_ip
        base_url = f"http://{host}:{qr.pc_port}"

        # Detect any existing phone key generation (handles re-pairing cleanly after PC/phone reinstall)
        expected_pair_id = hashlib.sha256(canonical_mac_pair(qr.pc_mac, self.phone_mac).encode("utf-8")).hexdigest()[:16]
        phone_existing_gen = self.phone_store.peek_envelope_generation(expected_pair_id)

        complete_resp = self._post_json(
            f"{base_url}/api/v1/pair/complete",
            {
                "session_id": qr.session_id,
                "phone_name": self.phone_name,
                "phone_model": self.phone_model,
                "phone_ip": self.phone_ip,
                "phone_port": self.phone_port,
                "phone_mac": self.phone_mac,
                "phone_eph_pub": phone_pub_b64,
                "nonce_proof": nonce_proof,
                "phone_existing_generation": phone_existing_gen,
            },
        )

        # Independently derive the exact same MAC-bound key material
        pc_pub = X25519PublicKey.from_public_bytes(qr.pc_eph_pub_bytes)
        shared_secret = phone_priv.exchange(pc_pub)
        derived = derive_pair_keys(
            shared_secret=shared_secret,
            qr_nonce=qr.qr_nonce_bytes,
            mac_pc=qr.pc_mac,
            mac_phone=self.phone_mac,
        )

        if complete_resp.get("pair_id") != derived.pair_id:
            raise PairingProtocolError("Niezgodność pair_id między telefonem a komputerem.")

        pc_ack_hmac = str(complete_resp.get("pc_ack_hmac", ""))
        if not verify_pair_ack(derived.auth_key, qr.session_id, derived.mac_pair, "desktop", pc_ack_hmac):
            raise PairingProtocolError("Nieprawidłowy podpis PAIR_ACK komputera.")

        key_generation = max(1, int(complete_resp.get("key_generation", phone_existing_gen + 1)))

        # Atomically persist phone-side encrypted key in phone's `skeyx/` directory
        phone_record = PairedKeyRecord(
            pair_id=derived.pair_id,
            role="phone",
            device_name=qr.pc_name,
            device_model="Ubuntu Desktop",
            peer_ip=host,
            peer_port=qr.pc_port,
            mac_pc=qr.pc_mac,
            mac_phone=self.phone_mac,
            mac_pair_hash=derived.mac_pair_hash,
            master_key_b64=base64.b64encode(derived.master_key).decode("ascii"),
            auth_key_b64=base64.b64encode(derived.auth_key).decode("ascii"),
            enc_key_b64=base64.b64encode(derived.enc_key).decode("ascii"),
            paired_at=datetime.now(timezone.utc).isoformat(),
            confirmed=True,
            key_generation=key_generation,
        )
        try:
            self.phone_store.save_record(phone_record)
        except Exception as exc:
            try:
                self._post_json(f"{base_url}/api/v1/pair/rollback", {"pair_id": derived.pair_id})
            except Exception:
                pass
            raise PairingProtocolError(f"Nie udało się zapisać klucza w folderze skeyx telefonu: {exc}") from exc

        # Confirm back to desktop so desktop marks its `skeyx` record as confirmed
        phone_ack = compute_pair_ack(derived.auth_key, qr.session_id, derived.mac_pair, "phone")
        try:
            ack_resp = self._post_json(
                f"{base_url}/api/v1/pair/ack",
                {
                    "session_id": qr.session_id,
                    "pair_id": derived.pair_id,
                    "phone_ack_hmac": phone_ack,
                },
            )
            if not ack_resp.get("confirmed"):
                raise PairingProtocolError("Komputer nie potwierdził zakończenia parowania.")
        except Exception:
            self.phone_store.delete_record(derived.pair_id)
            raise

        return phone_record

    def verify_pairing(
        self,
        record: PairedKeyRecord,
        *,
        host: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 4.0,
    ) -> Dict[str, Any]:
        """Verifies whether the desktop still holds a matching skeyx key (detects fresh OS reinstall)."""
        target_host = host or record.peer_ip
        target_port = port or record.peer_port
        path = "/api/v1/pair/verify"
        url = f"http://{target_host}:{target_port}{path}"
        ts = str(int(time.time()))
        nonce = secrets.token_hex(12)
        sig = sign_api_request(record.auth_key, "POST", path, ts, nonce, b"")
        req = urllib.request.Request(
            url,
            data=b"",
            headers={
                "X-SmartLinux-Pair-Id": record.pair_id,
                "X-SmartLinux-Timestamp": ts,
                "X-SmartLinux-Nonce": nonce,
                "X-SmartLinux-Signature": sig,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")
            finally:
                exc.close()
            try:
                return json.loads(body)
            except Exception:
                return {"status": "error", "code": f"HTTP_{exc.code}", "repair_required": exc.code == 401}

    def remote_unpair(
        self,
        record: PairedKeyRecord,
        *,
        host: Optional[str] = None,
        port: Optional[int] = None,
        timeout: float = 4.0,
    ) -> bool:
        """Deletes the phone's local skeyx key and notifies the desktop via authenticated DELETE /api/v1/pair."""
        target_host = host or record.peer_ip
        target_port = port or record.peer_port
        path = "/api/v1/pair"
        url = f"http://{target_host}:{target_port}{path}"
        ts = str(int(time.time()))
        nonce = secrets.token_hex(12)
        sig = sign_api_request(record.auth_key, "DELETE", path, ts, nonce, b"")
        req = urllib.request.Request(
            url,
            data=b"",
            headers={
                "X-SmartLinux-Pair-Id": record.pair_id,
                "X-SmartLinux-Timestamp": ts,
                "X-SmartLinux-Nonce": nonce,
                "X-SmartLinux-Signature": sig,
            },
            method="DELETE",
        )
        notified = False
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                notified = resp.status == 200
        except Exception:
            notified = False
        finally:
            self.phone_store.delete_record(record.pair_id)
        return notified
