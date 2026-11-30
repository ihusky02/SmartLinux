"""Tests for SmartLinux persistent appearance settings and theme definitions."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from smartlinux.core.settings import (
    AVAILABLE_THEMES,
    AppSettings,
    SettingsStore,
    get_theme_definition,
)


class SettingsStoreTests(unittest.TestCase):
    def test_defaults_when_file_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "settings.json")
            loaded = store.load()
            self.assertEqual(loaded.theme, "peach")
            self.assertEqual(loaded.color_scheme, "light")

    def test_save_and_reload_theme_and_dark_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsStore(Path(tmp) / "nested" / "settings.json")
            store.save(AppSettings(theme="ocean", color_scheme="dark"))
            reloaded = store.load()
            self.assertEqual(reloaded.theme, "ocean")
            self.assertEqual(reloaded.color_scheme, "dark")

    def test_invalid_values_normalize_to_safe_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text('{"theme": "nonexistent", "color_scheme": "neon"}', encoding="utf-8")
            loaded = SettingsStore(path).load()
            self.assertEqual(loaded.theme, "peach")
            self.assertEqual(loaded.color_scheme, "light")

    def test_all_available_themes_have_unique_ids(self) -> None:
        ids = [t.theme_id for t in AVAILABLE_THEMES]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(get_theme_definition("sage").name, "Szałwiowy")
        self.assertEqual(get_theme_definition("unknown").theme_id, "peach")


if __name__ == "__main__":
    unittest.main()
