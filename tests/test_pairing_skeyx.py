"""End-to-end tests for QR code generation, MAC-bound key derivation, and dual `skeyx` storage."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from smartlinux.core.pairing import (
    DesktopPairingServer,
    PairingProtocolError,
    PhonePairingClient,
    QrPairingPayload,
)
from smartlinux.core.qrcode_svg import encode_qr_matrix, render_qr_svg
from smartlinux.core.skeyx import (
    SkeyxStore,
    canonical_mac_pair,
    derive_pair_keys,
    normalize_mac,
    sign_api_request,
    verify_api_request,
)


class QrAndSkeyxPairingTests(unittest.TestCase):
    def test_mac_normalization_and_order_independence(self) -> None:
        self.assertEqual(normalize_mac("aa-bb-cc-dd-ee-ff"), "AA:BB:CC:DD:EE:FF")
        self.assertEqual(
            canonical_mac_pair("d4:6e:0e:24:04:aa", "00:11:22:33:44:55"),
            canonical_mac_pair("00-11-22-33-44-55", "D4:6E:0E:24:04:AA"),
        )
        with self.assertRaises(ValueError):
            normalize_mac("invalid-mac")

    def test_mac_bound_hkdf_derivation_changes_with_either_mac(self) -> None:
        shared = b"\x11" * 32
        nonce = b"\x22" * 32
        k1 = derive_pair_keys(shared, nonce, "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02")
        k1_reversed = derive_pair_keys(shared, nonce, "AA:BB:CC:DD:EE:02", "AA:BB:CC:DD:EE:01")
        k2_other_mac = derive_pair_keys(shared, nonce, "AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:99")

        self.assertEqual(k1.master_key, k1_reversed.master_key)
        self.assertEqual(k1.auth_key, k1_reversed.auth_key)
        self.assertEqual(k1.pair_id, k1_reversed.pair_id)
        self.assertNotEqual(k1.master_key, k2_other_mac.master_key)
        self.assertNotEqual(k1.pair_id, k2_other_mac.pair_id)

    def test_qr_encoder_generates_valid_matrix_and_svg(self) -> None:
        sample = '{"v":1,"sid":"test-id","name":"pc","ip":"192.168.1.10","port":48721,"mac":"AA:BB:CC:DD:EE:FF","pub":"AAAA","nonce":"BBBB","exp":2000000000}'
        matrix = encode_qr_matrix(sample, ecc="M")
        size = len(matrix)
        self.assertEqual(size, len(matrix[0]))
        self.assertEqual((size - 17) % 4, 0)
        # Verify top-left finder pattern 7x7 outer border
        for i in range(7):
            self.assertEqual(matrix[0][i], 1)
            self.assertEqual(matrix[6][i], 1)
            self.assertEqual(matrix[i][0], 1)
            self.assertEqual(matrix[i][6], 1)

        svg = render_qr_svg(sample, ecc="M", pixel_size=240)
        self.assertTrue(svg.startswith("<svg "))
        self.assertIn('width="240"', svg)
        self.assertIn("<path d=", svg)

    def test_full_end_to_end_qr_pairing_creates_encrypted_skeyx_on_both_devices(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_skeyx_dir = Path(tmp) / "pc_home" / ".config" / "smartlinux" / "skeyx"
            phone_skeyx_dir = Path(tmp) / "phone_home" / ".local" / "share" / "smartlinux.ihusky02" / "skeyx"

            pc_store = SkeyxStore(pc_skeyx_dir)
            phone_store = SkeyxStore(phone_skeyx_dir)

            paired_events = []
            server = DesktopPairingServer(
                store=pc_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_name="Surface-Ubuntu",
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
                on_paired=paired_events.append,
            )
            try:
                session = server.create_session(ttl_seconds=120)
                qr_json = session.payload.to_compact_json()
                parsed = QrPairingPayload.from_json(qr_json)
                self.assertEqual(parsed.pc_mac, "10:20:30:40:50:60")
                self.assertFalse(parsed.is_expired)

                # Also verify SVG rendering of real pairing payload
                svg = session.render_qr_svg(pixel_size=240)
                self.assertIn("<svg", svg)

                phone_client = PhonePairingClient(
                    phone_store=phone_store,
                    phone_name="Fairphone 4 · Ubuntu Touch",
                    phone_model="Fairphone 4 · Lomiri",
                    phone_mac="D4:6E:0E:24:04:AA",
                    phone_ip="127.0.0.1",
                )
                phone_rec = phone_client.pair_from_qr_json(qr_json)

                # Both devices MUST have created their encrypted `skeyx` directories and files
                self.assertTrue(pc_skeyx_dir.is_dir())
                self.assertTrue(phone_skeyx_dir.is_dir())
                self.assertEqual(stat.S_IMODE(os.stat(pc_skeyx_dir).st_mode), 0o700)
                self.assertEqual(stat.S_IMODE(os.stat(phone_skeyx_dir).st_mode), 0o700)

                pc_rec = pc_store.load_record(phone_rec.pair_id)
                self.assertIsNotNone(pc_rec)
                assert pc_rec is not None

                # Both sides must have derived the EXACT same cryptographic keys
                self.assertTrue(pc_rec.confirmed)
                self.assertTrue(phone_rec.confirmed)
                self.assertEqual(pc_rec.pair_id, phone_rec.pair_id)
                self.assertEqual(pc_rec.master_key, phone_rec.master_key)
                self.assertEqual(pc_rec.auth_key, phone_rec.auth_key)
                self.assertEqual(pc_rec.enc_key, phone_rec.enc_key)
                self.assertEqual(pc_rec.mac_pc, "10:20:30:40:50:60")
                self.assertEqual(pc_rec.mac_phone, "D4:6E:0E:24:04:AA")

                # Verify files on disk are genuinely encrypted (master_key never appears in plaintext!)
                for file_path in (Path(pc_rec.file_path), Path(phone_rec.file_path)):
                    self.assertEqual(stat.S_IMODE(os.stat(file_path).st_mode), 0o600)
                    raw_text = file_path.read_text(encoding="utf-8")
                    self.assertNotIn(pc_rec.master_key_b64, raw_text)
                    self.assertNotIn("10:20:30:40:50:60", raw_text)
                    self.assertNotIn("D4:6E:0E:24:04:AA", raw_text)
                    envelope = json.loads(raw_text)
                    self.assertEqual(envelope["schema"], "smartlinux.skeyx.v1")
                    self.assertEqual(envelope["cipher"], "AES-256-GCM")

                # Verify on_paired callback fired once
                self.assertEqual(len(paired_events), 1)
                self.assertEqual(paired_events[0].pair_id, pc_rec.pair_id)

                # Verify HMAC request signing works between phone and PC using derived auth_key
                sig = sign_api_request(phone_rec.auth_key, "POST", "/api/v1/sms/send", "1796020000", "n1", b'{"text":"Hi"}')
                self.assertTrue(
                    verify_api_request(pc_rec.auth_key, "POST", "/api/v1/sms/send", "1796020000", "n1", b'{"text":"Hi"}', sig)
                )
                self.assertFalse(
                    verify_api_request(pc_rec.auth_key, "POST", "/api/v1/sms/send", "1796020000", "n1", b'{"text":"Tampered"}', sig)
                )

                # Reusing the same QR code must be rejected (HTTP 409)
                with self.assertRaises(PairingProtocolError):
                    phone_client.pair_from_qr_json(qr_json)
            finally:
                server.stop()

    def test_expired_qr_code_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_store = SkeyxStore(Path(tmp) / "pc" / "skeyx")
            phone_store = SkeyxStore(Path(tmp) / "phone" / "skeyx")
            server = DesktopPairingServer(
                store=pc_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
            )
            try:
                session = server.create_session(ttl_seconds=-5)
                client = PhonePairingClient(phone_store=phone_store, phone_mac="D4:6E:0E:24:04:AA")
                with self.assertRaises(PairingProtocolError):
                    client.pair_from_qr_json(session.payload.to_compact_json())
            finally:
                server.stop()

    def test_fresh_pc_os_reinstall_allows_clean_re_pairing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_dir_old = Path(tmp) / "pc_old" / "skeyx"
            pc_dir_fresh = Path(tmp) / "pc_fresh" / "skeyx"
            phone_dir = Path(tmp) / "phone" / "skeyx"
            phone_store = SkeyxStore(phone_dir)
            phone_client = PhonePairingClient(phone_store=phone_store, phone_mac="D4:6E:0E:24:04:AA")

            # 1. Initial pairing on old PC
            old_server = DesktopPairingServer(
                store=SkeyxStore(pc_dir_old),
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
            )
            try:
                old_phone_rec = phone_client.pair_from_qr_json(old_server.create_session().payload.to_compact_json())
                self.assertEqual(old_phone_rec.key_generation, 1)
            finally:
                old_server.stop()

            # 2. Fresh OS install on PC (empty skeyx directory, same hardware MAC)
            fresh_pc_store = SkeyxStore(pc_dir_fresh)
            fresh_server = DesktopPairingServer(
                store=fresh_pc_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
            )
            try:
                port = fresh_server.start()
                # Phone verifies old key -> detects PC lost key and requests re-pair
                verify_resp = phone_client.verify_pairing(old_phone_rec, host="127.0.0.1", port=port)
                self.assertEqual(verify_resp["code"], "PAIR_KEY_UNKNOWN")
                self.assertTrue(verify_resp["repair_required"])

                # User scans fresh QR on reinstalled PC -> phone atomically replaces stale key
                new_phone_rec = phone_client.pair_from_qr_json(fresh_server.create_session().payload.to_compact_json())
                new_pc_rec = fresh_pc_store.load_record(new_phone_rec.pair_id)
                self.assertIsNotNone(new_pc_rec)
                assert new_pc_rec is not None

                self.assertEqual(new_phone_rec.key_generation, 2)
                self.assertEqual(new_pc_rec.key_generation, 2)
                self.assertNotEqual(new_phone_rec.master_key, old_phone_rec.master_key)
                self.assertEqual(new_phone_rec.master_key, new_pc_rec.master_key)

                # New key verifies cleanly
                ok_resp = phone_client.verify_pairing(new_phone_rec, host="127.0.0.1", port=port)
                self.assertEqual(ok_resp["status"], "verified")
                self.assertFalse(ok_resp["repair_required"])
            finally:
                fresh_server.stop()

    def test_fresh_phone_os_reinstall_rotates_key_and_invalidates_old(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_store = SkeyxStore(Path(tmp) / "pc" / "skeyx")
            old_phone_store = SkeyxStore(Path(tmp) / "phone_old" / "skeyx")
            fresh_phone_store = SkeyxStore(Path(tmp) / "phone_fresh" / "skeyx")

            server = DesktopPairingServer(
                store=pc_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
            )
            try:
                old_client = PhonePairingClient(phone_store=old_phone_store, phone_mac="D4:6E:0E:24:04:AA")
                old_rec = old_client.pair_from_qr_json(server.create_session().payload.to_compact_json())
                self.assertEqual(old_rec.key_generation, 1)

                # Fresh Ubuntu Touch install (empty skeyx on phone, same phone MAC)
                fresh_client = PhonePairingClient(phone_store=fresh_phone_store, phone_mac="D4:6E:0E:24:04:AA")
                new_rec = fresh_client.pair_from_qr_json(server.create_session().payload.to_compact_json())
                pc_rec = pc_store.load_record(new_rec.pair_id)
                self.assertIsNotNone(pc_rec)
                assert pc_rec is not None

                self.assertEqual(new_rec.key_generation, 2)
                self.assertEqual(pc_rec.key_generation, 2)
                self.assertEqual(new_rec.master_key, pc_rec.master_key)
                self.assertNotEqual(new_rec.master_key, old_rec.master_key)

                # Old phone key is now rejected with PAIR_KEY_MISMATCH
                mismatch = old_client.verify_pairing(old_rec, host="127.0.0.1", port=server.listen_port)
                self.assertEqual(mismatch["code"], "PAIR_KEY_MISMATCH")
                self.assertTrue(mismatch["repair_required"])

                # New phone key passes verification
                verified = fresh_client.verify_pairing(new_rec, host="127.0.0.1", port=server.listen_port)
                self.assertEqual(verified["status"], "verified")
            finally:
                server.stop()

    def test_corrupted_skeyx_from_os_backup_and_remote_unpair_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_dir = Path(tmp) / "pc" / "skeyx"
            phone_dir = Path(tmp) / "phone" / "skeyx"

            # Save key with an old machine secret, then reopen with a different secret (simulating new OS machine-id)
            old_secret_store = SkeyxStore(pc_dir, local_secret=b"old-os-machine-secret-0123456789")
            new_secret_store = SkeyxStore(pc_dir, local_secret=b"new-os-machine-secret-9876543210")
            phone_store = SkeyxStore(phone_dir)

            unpaired_ids = []
            server_old = DesktopPairingServer(
                store=old_secret_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
            )
            try:
                client = PhonePairingClient(phone_store=phone_store, phone_mac="D4:6E:0E:24:04:AA")
                client.pair_from_qr_json(server_old.create_session().payload.to_compact_json())
            finally:
                server_old.stop()

            # Under the new OS secret, the old file is detected as corrupted/undecryptable
            self.assertEqual(len(new_secret_store.list_corrupted_files()), 1)
            self.assertEqual(len(new_secret_store.list_records()), 0)

            # Fresh QR pairing cleanly overwrites the unreadable file
            server_new = DesktopPairingServer(
                store=new_secret_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
                on_unpaired=unpaired_ids.append,
            )
            try:
                client = PhonePairingClient(phone_store=phone_store, phone_mac="D4:6E:0E:24:04:AA")
                rec = client.pair_from_qr_json(server_new.create_session().payload.to_compact_json())
                self.assertEqual(len(new_secret_store.list_corrupted_files()), 0)
                self.assertEqual(len(new_secret_store.list_records()), 1)

                # Remote unpair from Settings wipes both sides cleanly
                notified = client.remote_unpair(rec, host="127.0.0.1", port=server_new.listen_port)
                self.assertTrue(notified)
                self.assertEqual(unpaired_ids, [rec.pair_id])
                self.assertIsNone(new_secret_store.load_record(rec.pair_id))
                self.assertIsNone(phone_store.load_record(rec.pair_id))
            finally:
                server_new.stop()

    def test_allow_repair_false_blocks_key_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pc_store = SkeyxStore(Path(tmp) / "pc" / "skeyx")
            phone_store = SkeyxStore(Path(tmp) / "phone" / "skeyx")
            server = DesktopPairingServer(
                store=pc_store,
                bind_host="127.0.0.1",
                preferred_port=0,
                pc_ip="127.0.0.1",
                pc_mac="10:20:30:40:50:60",
                allow_repair=False,
            )
            try:
                client = PhonePairingClient(phone_store=phone_store, phone_mac="D4:6E:0E:24:04:AA")
                first_rec = client.pair_from_qr_json(server.create_session().payload.to_compact_json())
                with self.assertRaises(PairingProtocolError):
                    client.pair_from_qr_json(server.create_session().payload.to_compact_json())
                # Existing key remains intact
                stored = pc_store.load_record(first_rec.pair_id)
                self.assertIsNotNone(stored)
                assert stored is not None
                self.assertEqual(stored.master_key, first_rec.master_key)
            finally:
                server.stop()


if __name__ == "__main__":
    unittest.main()
