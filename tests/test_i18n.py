"""Tests for Smart-Linux modular language packs (PL, EN, RU) and key parity."""

from __future__ import annotations

import re
import tempfile
import unittest
from pathlib import Path

from smartlinux.core.i18n import LanguageManager, get_language_manager, set_language, t
from smartlinux.core.settings import AppSettings, SettingsStore


class LanguagePacksTests(unittest.TestCase):
    def tearDown(self) -> None:
        set_language("pl")

    def test_pl_en_ru_packs_load_with_exact_key_parity(self) -> None:
        mgr = LanguageManager()
        codes = mgr.available_codes()
        self.assertEqual(codes[:3], ["pl", "en", "ru"])

        pl_pack = mgr.get_pack("pl")
        en_pack = mgr.get_pack("en")
        ru_pack = mgr.get_pack("ru")
        self.assertIsNotNone(pl_pack)
        self.assertIsNotNone(en_pack)
        self.assertIsNotNone(ru_pack)
        assert pl_pack and en_pack and ru_pack

        pl_keys = set(pl_pack.strings.keys())
        en_keys = set(en_pack.strings.keys())
        ru_keys = set(ru_pack.strings.keys())

        self.assertEqual(pl_keys, en_keys, f"PL/EN key mismatch: {pl_keys ^ en_keys}")
        self.assertEqual(pl_keys, ru_keys, f"PL/RU key mismatch: {pl_keys ^ ru_keys}")
        self.assertGreater(len(pl_keys), 80)

        for pack in (pl_pack, en_pack, ru_pack):
            for key, value in pack.strings.items():
                self.assertTrue(value.strip(), f"Empty translation for {pack.code}:{key}")

    def test_all_t_calls_in_source_exist_in_all_language_packs(self) -> None:
        mgr = get_language_manager()
        src_root = Path(__file__).resolve().parent.parent / "smartlinux"
        pattern = re.compile(r'\bt\(\s*"([a-z0-9_.-]+)"')

        referenced_keys = set()
        for py_file in src_root.rglob("*.py"):
            content = py_file.read_text(encoding="utf-8")
            referenced_keys.update(pattern.findall(content))

        self.assertTrue(referenced_keys)
        for code in ("pl", "en", "ru"):
            pack = mgr.get_pack(code)
            assert pack is not None
            missing = referenced_keys - set(pack.strings.keys())
            self.assertEqual(missing, set(), f"Missing keys in {code}.json: {sorted(missing)}")

    def test_runtime_language_switching_and_persistence(self) -> None:
        set_language("pl")
        self.assertEqual(t("nav.settings"), "Ustawienia")
        set_language("en")
        self.assertEqual(t("nav.settings"), "Settings")
        set_language("ru")
        self.assertEqual(t("nav.settings"), "Настройки")
        self.assertEqual(t("app.battery", level=88), "Батарея: 88%")

        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "settings.json")
            store.save(AppSettings(theme="sage", color_scheme="dark", language="ru"))
            loaded = store.load()
            self.assertEqual(loaded.language, "ru")
            self.assertEqual(loaded.theme, "sage")
            self.assertEqual(loaded.color_scheme, "dark")


if __name__ == "__main__":
    unittest.main()
