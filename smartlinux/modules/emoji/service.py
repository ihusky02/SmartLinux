"""Business logic for searching emojis, expanding shortcodes, and persisting recent picks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import List

from smartlinux.core.models import EmojiEntry
from smartlinux.modules.emoji.catalog import DEFAULT_EMOJIS


class EmojiService:
    """Provides emoji catalog queries, shortcode expansion, and recent usage history."""

    def __init__(self) -> None:
        self._entries: List[EmojiEntry] = list(DEFAULT_EMOJIS)
        self._recent_path = Path.home() / ".config" / "smartlinux" / "recent_emojis.json"
        self._recent_symbols: List[str] = self._load_recent()

    def categories(self) -> List[str]:
        seen: List[str] = []
        for item in self._entries:
            if item.category not in seen:
                seen.append(item.category)
        return seen

    def all_entries(self) -> List[EmojiEntry]:
        return list(self._entries)

    def recent_entries(self) -> List[EmojiEntry]:
        lookup = {e.symbol: e for e in self._entries}
        return [lookup[s] for s in self._recent_symbols if s in lookup]

    def search(self, query: str, category: str = "") -> List[EmojiEntry]:
        q = query.strip().lower()
        results: List[EmojiEntry] = []
        for entry in self._entries:
            if category and category != "Wszystkie" and entry.category != category:
                continue
            if not q:
                results.append(entry)
                continue
            haystack = " ".join([entry.name, entry.shortcode, entry.category, *entry.keywords]).lower()
            if q in haystack or q in entry.symbol:
                results.append(entry)
        return results

    def record_usage(self, symbol: str) -> None:
        if symbol in self._recent_symbols:
            self._recent_symbols.remove(symbol)
        self._recent_symbols.insert(0, symbol)
        self._recent_symbols = self._recent_symbols[:12]
        self._save_recent()

    def expand_shortcodes(self, text: str) -> str:
        """Replaces known :shortcode: tokens with their Unicode emoji symbols."""
        result = text
        for entry in self._entries:
            if entry.shortcode in result:
                result = result.replace(entry.shortcode, entry.symbol)
        return result

    def _load_recent(self) -> List[str]:
        try:
            if self._recent_path.exists():
                data = json.loads(self._recent_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return [str(x) for x in data][:12]
        except Exception:
            pass
        return ["😄", "👍", "❤️", "🐧", "🚀"]

    def _save_recent(self) -> None:
        try:
            self._recent_path.parent.mkdir(parents=True, exist_ok=True)
            self._recent_path.write_text(json.dumps(self._recent_symbols, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
