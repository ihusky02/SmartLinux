"""Persistent user appearance and application settings for SmartLinux."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional, Tuple


from smartlinux.core.i18n import DEFAULT_LANGUAGE, get_language_manager


@dataclass(frozen=True)
class ThemeDefinition:
    """Metadata describing a selectable SmartLinux color theme."""

    theme_id: str
    name: str
    description: str
    light_preview: str
    accent_preview: str
    dark_preview: str


AVAILABLE_THEMES: Tuple[ThemeDefinition, ...] = (
    ThemeDefinition(
        theme_id="peach",
        name="Brzoskwiniowy",
        description="Ciepły, domyślny motyw Smart-Linux",
        light_preview="#FCF4EE",
        accent_preview="#C8552E",
        dark_preview="#262220",
    ),
    ThemeDefinition(
        theme_id="ocean",
        name="Błękit Ubuntu Touch",
        description="Chłodny, nowoczesny motyw niebieski",
        light_preview="#EFF6FC",
        accent_preview="#247FD8",
        dark_preview="#1C242C",
    ),
    ThemeDefinition(
        theme_id="sage",
        name="Szałwiowy",
        description="Spokojna, naturalna paleta zieleni",
        light_preview="#EFF7F2",
        accent_preview="#2B7A4B",
        dark_preview="#1D2621",
    ),
    ThemeDefinition(
        theme_id="slate",
        name="Grafitowy",
        description="Neutralny, minimalistyczny motyw",
        light_preview="#F3F4F6",
        accent_preview="#475569",
        dark_preview="#202226",
    ),
)

VALID_THEME_IDS = frozenset(t.theme_id for t in AVAILABLE_THEMES)
VALID_COLOR_SCHEMES = frozenset(("light", "dark", "system"))


@dataclass
class AppSettings:
    """User-configurable appearance and language preferences persisted across restarts."""

    theme: str = "peach"
    color_scheme: str = "light"  # "light" | "dark" | "system"
    language: str = DEFAULT_LANGUAGE  # "pl" | "en" | "ru"

    def normalized(self) -> AppSettings:
        theme = self.theme if self.theme in VALID_THEME_IDS else "peach"
        scheme = self.color_scheme if self.color_scheme in VALID_COLOR_SCHEMES else "light"
        valid_langs = set(get_language_manager().available_codes())
        lang = self.language.strip().lower()
        if valid_langs and lang not in valid_langs:
            lang = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE in valid_langs else next(iter(valid_langs))
        return AppSettings(theme=theme, color_scheme=scheme, language=lang)


def default_settings_path() -> Path:
    return Path.home() / ".config" / "smartlinux" / "settings.json"


class SettingsStore:
    """Loads and saves AppSettings as JSON under ~/.config/smartlinux/settings.json."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else default_settings_path()

    def load(self) -> AppSettings:
        try:
            if self.path.is_file():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    return AppSettings(
                        theme=str(raw.get("theme", "peach")),
                        color_scheme=str(raw.get("color_scheme", "light")),
                        language=str(raw.get("language", DEFAULT_LANGUAGE)),
                    ).normalized()
        except Exception:
            pass
        return AppSettings().normalized()

    def save(self, settings: AppSettings) -> Path:
        clean = settings.normalized()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(clean), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return self.path


def get_theme_definition(theme_id: str) -> ThemeDefinition:
    for theme in AVAILABLE_THEMES:
        if theme.theme_id == theme_id:
            return theme
    return AVAILABLE_THEMES[0]


def list_themes() -> List[ThemeDefinition]:
    return list(AVAILABLE_THEMES)
