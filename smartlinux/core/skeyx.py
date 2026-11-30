"""Cryptographic MAC-bound key derivation and encrypted `skeyx` key storage.

Implements the SmartLinux <-> Ubuntu Touch key architecture:
- X25519 ECDH shared secret combined with a 256-bit single-use QR nonce
- HKDF-SHA256 salt bound deterministically to the sorted pair of both devices' MAC addresses
- At-rest encryption (AES-256-GCM + Argon2id KDF) inside a restrictive `skeyx/` directory (0700/0600)
- Atomic file writes and HMAC-SHA256 request/ACK authentication helpers
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

try:
    from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

    _HAS_ARGON2ID = True
except ImportError:  # pragma: no cover - fallback for older cryptography versions
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

    _HAS_ARGON2ID = False

SCHEMA_VERSION = "smartlinux.skeyx.v1"
_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}([:-][0-9A-Fa-f]{2}){5}$")


def normalize_mac(mac: str) -> str:
    """Validates and normalizes a MAC address to uppercase colon-separated form."""
    cleaned = mac.strip()
    if not _MAC_RE.match(cleaned):
        raise ValueError(f"Nieprawidłowy format adresu MAC: {mac!r}")
    return cleaned.replace("-", ":").upper()


def canonical_mac_pair(mac_a: str, mac_b: str) -> str:
    """Returns a deterministic, order-independent representation of two MAC addresses."""
    first, second = sorted((normalize_mac(mac_a), normalize_mac(mac_b)))
    return f"{first}|{second}"


def compute_pair_id(mac_a: str, mac_b: str) -> str:
    """Computes a stable 16-hex-character identifier for a paired MAC tuple."""
    pair = canonical_mac_pair(mac_a, mac_b)
    return hashlib.sha256(pair.encode("utf-8")).hexdigest()[:16]


def detect_local_ip() -> str:
    """Returns the primary local LAN IPv4 address (falls back to 127.0.0.1)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        sock.close()
    return "127.0.0.1"


def detect_local_mac() -> str:
    """Detects the primary non-loopback network interface hardware MAC address."""
    net_dir = Path("/sys/class/net")
    candidates: List[Tuple[int, str]] = []

    if net_dir.is_dir():
        try:
            for iface in sorted(net_dir.iterdir()):
                name = iface.name
                if name == "lo" or name.startswith(("docker", "br-", "veth", "virbr", "tun", "tap")):
                    continue
                addr_file = iface / "address"
                state_file = iface / "operstate"
                if not addr_file.is_file():
                    continue
                raw_mac = addr_file.read_text(encoding="utf-8").strip()
                if not _MAC_RE.match(raw_mac) or raw_mac == "00:00:00:00:00:00":
                    continue
                operstate = state_file.read_text(encoding="utf-8").strip() if state_file.is_file() else ""
                # Prefer active (up) physical Wi-Fi/Ethernet interfaces
                priority = 0 if operstate == "up" else 1
                if name.startswith(("wl", "en", "eth")):
                    priority -= 2
                candidates.append((priority, normalize_mac(raw_mac)))
        except OSError:
            pass

    if candidates:
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    # Fallback to uuid.getnode() if /sys/class/net is unavailable (e.g., restricted sandbox)
    node = uuid.getnode()
    octets = [(node >> shift) & 0xFF for shift in range(40, -1, -8)]
    return ":".join(f"{b:02X}" for b in octets)


@dataclass(frozen=True)
class DerivedPairKeys:
    """Derived cryptographic key material bound to both devices' MAC addresses."""

    pair_id: str
    mac_pair: str
    mac_pair_hash: str
    master_key: bytes
    auth_key: bytes
    enc_key: bytes


def derive_pair_keys(
    shared_secret: bytes,
    qr_nonce: bytes,
    mac_pc: str,
    mac_phone: str,
) -> DerivedPairKeys:
    """Derives master, authentication, and encryption keys bound to both MAC addresses.

    Combines:
    - ECDH X25519 shared_secret + single-use 256-bit qr_nonce as IKM
    - Deterministic SHA-256 of both normalized MAC addresses as HKDF salt
    """
    if len(shared_secret) < 16 or len(qr_nonce) < 16:
        raise ValueError("shared_secret i qr_nonce muszą mieć co najmniej 16 bajtów.")

    mac_pair = canonical_mac_pair(mac_pc, mac_phone)
    mac_pair_hash = hashlib.sha256(mac_pair.encode("utf-8")).hexdigest()
    pair_id = mac_pair_hash[:16]
    salt = hashlib.sha256(f"SmartLinux-MAC-BIND|{mac_pair}".encode("utf-8")).digest()

    master_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=b"SmartLinux-skeyx-v1",
    ).derive(shared_secret + qr_nonce)

    auth_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=b"SmartLinux-auth-v1",
    ).derive(master_key)

    enc_key = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=b"SmartLinux-enc-v1",
    ).derive(master_key)

    return DerivedPairKeys(
        pair_id=pair_id,
        mac_pair=mac_pair,
        mac_pair_hash=mac_pair_hash,
        master_key=master_key,
        auth_key=auth_key,
        enc_key=enc_key,
    )


def compute_pair_ack(auth_key: bytes, session_id: str, mac_pair: str, role: str) -> str:
    """Computes a role-bound HMAC-SHA256 confirmation tag for pairing ACK verification."""
    msg = f"PAIR-ACK|{role}|{session_id}|{mac_pair}".encode("utf-8")
    return hmac.new(auth_key, msg, hashlib.sha256).hexdigest()


def verify_pair_ack(auth_key: bytes, session_id: str, mac_pair: str, role: str, candidate_hex: str) -> bool:
    """Constant-time verification of a PAIR_ACK HMAC tag."""
    expected = compute_pair_ack(auth_key, session_id, mac_pair, role)
    return hmac.compare_digest(expected, candidate_hex.strip().lower())


def sign_api_request(
    auth_key: bytes,
    method: str,
    path: str,
    timestamp: str,
    nonce: str,
    body: bytes = b"",
) -> str:
    """Computes X-SmartLinux-Signature for authenticated REST/WSS requests."""
    body_hash = hashlib.sha256(body).hexdigest()
    canonical = f"{method.upper()}|{path}|{timestamp}|{nonce}|{body_hash}".encode("utf-8")
    return hmac.new(auth_key, canonical, hashlib.sha256).hexdigest()


def verify_api_request(
    auth_key: bytes,
    method: str,
    path: str,
    timestamp: str,
    nonce: str,
    body: bytes,
    signature_hex: str,
) -> bool:
    """Constant-time verification of X-SmartLinux-Signature."""
    expected = sign_api_request(auth_key, method, path, timestamp, nonce, body)
    return hmac.compare_digest(expected, signature_hex.strip().lower())


@dataclass
class PairedKeyRecord:
    """Decrypted representation of a paired device record stored inside `skeyx/`."""

    pair_id: str
    role: str  # "desktop" or "phone"
    device_name: str
    device_model: str
    peer_ip: str
    peer_port: int
    mac_pc: str
    mac_phone: str
    mac_pair_hash: str
    master_key_b64: str
    auth_key_b64: str
    enc_key_b64: str
    paired_at: str
    confirmed: bool = False
    key_generation: int = 1
    cipher: str = "AES-256-GCM"
    kdf: str = "Argon2id"
    file_path: str = ""

    @property
    def master_key(self) -> bytes:
        return base64.b64decode(self.master_key_b64)

    @property
    def auth_key(self) -> bytes:
        return base64.b64decode(self.auth_key_b64)

    @property
    def enc_key(self) -> bytes:
        return base64.b64decode(self.enc_key_b64)


def default_desktop_skeyx_dir() -> Path:
    """Default `skeyx` folder path on Ubuntu Desktop (respects Snap $HOME automatically)."""
    return Path.home() / ".config" / "smartlinux" / "skeyx"


def default_phone_skeyx_dir() -> Path:
    """Default `skeyx` folder path on Ubuntu Touch."""
    return Path.home() / ".local" / "share" / "smartlinux.ihusky02" / "skeyx"


class SkeyxStore:
    """Encrypted at-rest key store inside a restrictive `skeyx/` directory.

    Each paired device is stored in `pair_<pair_id>.skeyx` encrypted with AES-256-GCM
    using a per-file random salt and Argon2id-derived key-encryption key (KEK).
    """

    def __init__(self, skeyx_dir: Optional[Path] = None, local_secret: Optional[bytes] = None) -> None:
        self.skeyx_dir = Path(skeyx_dir) if skeyx_dir is not None else default_desktop_skeyx_dir()
        self._explicit_secret = local_secret

    def ensure_dir(self) -> Path:
        self.skeyx_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.skeyx_dir, 0o700)
        except OSError:
            pass
        return self.skeyx_dir

    def _get_or_create_local_secret(self) -> bytes:
        """Returns the local device KEK input (combines machine-id + per-store random seed)."""
        if self._explicit_secret is not None:
            return self._explicit_secret

        self.ensure_dir()
        seed_file = self.skeyx_dir / ".device_vault.seed"
        if seed_file.is_file():
            seed_bytes = seed_file.read_bytes()
        else:
            seed_bytes = secrets.token_bytes(32)
            self._atomic_write_bytes(seed_file, seed_bytes)

        machine_id = b""
        for candidate in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
            try:
                if candidate.is_file():
                    machine_id = candidate.read_text(encoding="utf-8").strip().encode("utf-8")
                    break
            except OSError:
                continue

        return hashlib.sha256(seed_bytes + b"|" + machine_id).digest()

    def _derive_kek(self, salt: bytes, kdf_name: str) -> bytes:
        secret = self._get_or_create_local_secret()
        if kdf_name == "Argon2id" and _HAS_ARGON2ID:
            kdf = Argon2id(
                salt=salt,
                length=32,
                iterations=2,
                lanes=2,
                memory_cost=65536,
            )
            return kdf.derive(secret)
        kdf_scrypt = Scrypt(salt=salt, length=32, n=2**14, r=8, p=1)
        return kdf_scrypt.derive(secret)

    def _record_path(self, pair_id: str) -> Path:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", pair_id)
        if not safe_id:
            raise ValueError("Nieprawidłowy identyfikator pair_id.")
        return self.skeyx_dir / f"pair_{safe_id}.skeyx"

    @staticmethod
    def _atomic_write_bytes(target: Path, data: bytes) -> None:
        tmp_path = target.with_suffix(target.suffix + f".{secrets.token_hex(4)}.tmp")
        fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(tmp_path, 0o600)
            os.replace(tmp_path, target)
            os.chmod(target, 0o600)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def save_record(self, record: PairedKeyRecord) -> Path:
        """Encrypts and atomically saves a PairedKeyRecord into `skeyx/pair_<id>.skeyx`."""
        self.ensure_dir()
        salt = secrets.token_bytes(16)
        nonce = secrets.token_bytes(12)
        kdf_name = "Argon2id" if _HAS_ARGON2ID else "Scrypt"
        kek = self._derive_kek(salt, kdf_name)

        secret_payload: Dict[str, Any] = {
            "pair_id": record.pair_id,
            "role": record.role,
            "device_name": record.device_name,
            "device_model": record.device_model,
            "peer_ip": record.peer_ip,
            "peer_port": record.peer_port,
            "mac_pc": normalize_mac(record.mac_pc),
            "mac_phone": normalize_mac(record.mac_phone),
            "mac_pair_hash": record.mac_pair_hash,
            "master_key_b64": record.master_key_b64,
            "auth_key_b64": record.auth_key_b64,
            "enc_key_b64": record.enc_key_b64,
            "paired_at": record.paired_at,
            "confirmed": record.confirmed,
            "key_generation": int(record.key_generation),
        }
        aad = f"{SCHEMA_VERSION}|{record.pair_id}|{record.mac_pair_hash}".encode("utf-8")
        plaintext = json.dumps(secret_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        encrypted = AESGCM(kek).encrypt(nonce, plaintext, aad)
        ciphertext, tag = encrypted[:-16], encrypted[-16:]

        envelope = {
            "schema": SCHEMA_VERSION,
            "pair_id": record.pair_id,
            "key_generation": int(record.key_generation),
            "created_at": record.paired_at or datetime.now(timezone.utc).isoformat(),
            "confirmed": record.confirmed,
            "cipher": "AES-256-GCM",
            "kdf": kdf_name,
            "salt_b64": base64.b64encode(salt).decode("ascii"),
            "nonce_b64": base64.b64encode(nonce).decode("ascii"),
            "ciphertext_b64": base64.b64encode(ciphertext).decode("ascii"),
            "tag_b64": base64.b64encode(tag).decode("ascii"),
            "peer_hint": {
                "device_name": record.device_name,
                "device_model": record.device_model,
                "mac_pair_hash": f"sha256:{record.mac_pair_hash}",
            },
        }

        target = self._record_path(record.pair_id)
        raw_bytes = (json.dumps(envelope, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        self._atomic_write_bytes(target, raw_bytes)
        record.file_path = str(target)
        record.kdf = kdf_name
        return target

    def load_record(self, pair_id: str) -> Optional[PairedKeyRecord]:
        """Loads and decrypts a paired record from `skeyx/pair_<id>.skeyx`."""
        target = self._record_path(pair_id)
        if not target.is_file():
            return None
        return self._load_from_file(target)

    def _load_from_file(self, path: Path) -> PairedKeyRecord:
        envelope = json.loads(path.read_text(encoding="utf-8"))
        if envelope.get("schema") != SCHEMA_VERSION:
            raise ValueError(f"Nieobsługiwany schemat pliku skeyx: {envelope.get('schema')!r}")

        pair_id = str(envelope["pair_id"])
        kdf_name = str(envelope.get("kdf", "Argon2id"))
        salt = base64.b64decode(envelope["salt_b64"])
        nonce = base64.b64decode(envelope["nonce_b64"])
        ciphertext = base64.b64decode(envelope["ciphertext_b64"])
        tag = base64.b64decode(envelope["tag_b64"])
        mac_pair_hash = str(envelope["peer_hint"]["mac_pair_hash"]).removeprefix("sha256:")

        kek = self._derive_kek(salt, kdf_name)
        aad = f"{SCHEMA_VERSION}|{pair_id}|{mac_pair_hash}".encode("utf-8")
        plaintext = AESGCM(kek).decrypt(nonce, ciphertext + tag, aad)
        data = json.loads(plaintext.decode("utf-8"))

        return PairedKeyRecord(
            pair_id=data["pair_id"],
            role=data["role"],
            device_name=data["device_name"],
            device_model=data["device_model"],
            peer_ip=data["peer_ip"],
            peer_port=int(data["peer_port"]),
            mac_pc=data["mac_pc"],
            mac_phone=data["mac_phone"],
            mac_pair_hash=data["mac_pair_hash"],
            master_key_b64=data["master_key_b64"],
            auth_key_b64=data["auth_key_b64"],
            enc_key_b64=data["enc_key_b64"],
            paired_at=data["paired_at"],
            confirmed=bool(data.get("confirmed", False)),
            key_generation=int(data.get("key_generation", envelope.get("key_generation", 1))),
            cipher=str(envelope.get("cipher", "AES-256-GCM")),
            kdf=kdf_name,
            file_path=str(path),
        )

    def mark_confirmed(self, pair_id: str) -> Optional[PairedKeyRecord]:
        """Marks an existing pending `skeyx` record as mutually confirmed."""
        rec = self.load_record(pair_id)
        if rec is None:
            return None
        rec.confirmed = True
        self.save_record(rec)
        return rec

    @staticmethod
    def _secure_unlink(path: Path) -> bool:
        """Overwrites a key file with random bytes before unlinking it."""
        if not path.is_file():
            return False
        try:
            size = path.stat().st_size
            if size > 0:
                with open(path, "r+b") as handle:
                    handle.write(secrets.token_bytes(size))
                    handle.flush()
                    os.fsync(handle.fileno())
        except OSError:
            pass
        path.unlink(missing_ok=True)
        return True

    def delete_record(self, pair_id: str) -> bool:
        """Securely wipes and removes a paired key file from `skeyx/`."""
        return self._secure_unlink(self._record_path(pair_id))

    def wipe_all_records(self, *, reset_vault_seed: bool = False) -> int:
        """Securely wipes all `.skeyx` files (including corrupted/orphaned ones after OS reinstall)."""
        if not self.skeyx_dir.is_dir():
            return 0
        removed = 0
        for path in sorted(self.skeyx_dir.glob("pair_*.skeyx")):
            if self._secure_unlink(path):
                removed += 1
        if reset_vault_seed:
            self._secure_unlink(self.skeyx_dir / ".device_vault.seed")
        return removed

    def list_corrupted_files(self) -> List[Path]:
        """Returns `.skeyx` files that cannot be decrypted (e.g., copied after a fresh OS reinstall)."""
        if not self.skeyx_dir.is_dir():
            return []
        corrupted: List[Path] = []
        for path in sorted(self.skeyx_dir.glob("pair_*.skeyx")):
            try:
                self._load_from_file(path)
            except Exception:
                corrupted.append(path)
        return corrupted

    def peek_envelope_generation(self, pair_id: str) -> int:
        """Reads the unencrypted `key_generation` header (returns 0 if missing or unreadable)."""
        target = self._record_path(pair_id)
        if not target.is_file():
            return 0
        try:
            envelope = json.loads(target.read_text(encoding="utf-8"))
            return max(0, int(envelope.get("key_generation", 1)))
        except Exception:
            return 0

    def list_records(self) -> List[PairedKeyRecord]:
        """Lists and decrypts all valid `.skeyx` records in `skeyx/`."""
        if not self.skeyx_dir.is_dir():
            return []
        records: List[PairedKeyRecord] = []
        for path in sorted(self.skeyx_dir.glob("pair_*.skeyx")):
            try:
                records.append(self._load_from_file(path))
            except Exception:
                continue
        records.sort(key=lambda r: r.paired_at, reverse=True)
        return records
