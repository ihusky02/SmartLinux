"""Lightweight modular internationalization (i18n) loader for Smart-Linux.

Each language is distributed as an independent JSON pack under `smartlinux/locales/<code>.json`,
allowing effortless addition of new languages and live runtime switching.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
DEFAULT_LANGUAGE = "pl"


@dataclass(frozen=True)
class LanguagePack:
    """Represents a loaded language pack from `smartlinux/locales/<code>.json`."""

    code: str
    name: str
    native_name: str
    strings: Dict[str, str]

    @property
    def display_label(self) -> str:
        return f"{self.native_name} ({self.code.upper()})"


class LanguageManager:
    """Discovers language packs and resolves localized strings with fallback."""

    def __init__(self, locales_dir: Optional[Path] = None) -> None:
        self.locales_dir = Path(locales_dir) if locales_dir is not None else LOCALES_DIR
        self._packs: Dict[str, LanguagePack] = {}
        self._current_code: str = DEFAULT_LANGUAGE
        self.reload_packs()

    def reload_packs(self) -> None:
        self._packs.clear()
        if not self.locales_dir.is_dir():
            return
        for path in sorted(self.locales_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                code = str(raw.get("code", path.stem)).strip().lower()
                name = str(raw.get("name", code.upper()))
                native_name = str(raw.get("native_name", name))
                strings = {str(k): str(v) for k, v in dict(raw.get("strings", {})).items()}
                self._packs[code] = LanguagePack(
                    code=code,
                    name=name,
                    native_name=native_name,
                    strings=strings,
                )
            except Exception:
                continue
        if self._current_code not in self._packs and self._packs:
            self._current_code = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE in self._packs else next(iter(self._packs))

    @property
    def current_code(self) -> str:
        return self._current_code

    def available_codes(self) -> List[str]:
        preferred = ["pl", "en", "ru"]
        ordered = [c for c in preferred if c in self._packs]
        ordered.extend(sorted(c for c in self._packs if c not in ordered))
        return ordered

    def list_packs(self) -> List[LanguagePack]:
        return [self._packs[c] for c in self.available_codes()]

    def get_pack(self, code: str) -> Optional[LanguagePack]:
        return self._packs.get(code.strip().lower())

    def set_language(self, code: str) -> LanguagePack:
        normalized = code.strip().lower()
        if normalized not in self._packs:
            normalized = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE in self._packs else next(iter(self._packs))
        self._current_code = normalized
        return self._packs[normalized]

    def translate(self, key: str, **kwargs: object) -> str:
        pack = self._packs.get(self._current_code)
        fallback = self._packs.get(DEFAULT_LANGUAGE)
        text = None
        if pack is not None and key in pack.strings:
            text = pack.strings[key]
        elif fallback is not None and key in fallback.strings:
            text = fallback.strings[key]
        else:
            text = key

        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception:
                return text
        return text


_DEFAULT_MANAGER = LanguageManager()


def get_language_manager() -> LanguageManager:
    return _DEFAULT_MANAGER


def get_language() -> str:
    return _DEFAULT_MANAGER.current_code


def set_language(code: str) -> LanguagePack:
    return _DEFAULT_MANAGER.set_language(code)


def list_language_packs() -> List[LanguagePack]:
    return _DEFAULT_MANAGER.list_packs()


def t(key: str, **kwargs: object) -> str:
    """Translates a localization key using the active language pack."""
    return _DEFAULT_MANAGER.translate(key, **kwargs)
