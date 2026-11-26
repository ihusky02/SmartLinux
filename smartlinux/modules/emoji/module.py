"""Emoji SmartModule providing both a reusable GTK4 picker widget and a dedicated Emoji browser view."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk, Pango

from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.emoji.service import EmojiService


class EmojiModule(SmartModule):
    """Independent Emoji module consumed by SMS and MMS composers and exposed in navigation."""

    module_id = "emoji"
    title = "Emoji"
    icon_name = "face-smile-symbolic"
    order = 50

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = EmojiService()
        self._browser_flow: Optional[Gtk.FlowBox] = None
        self._search_entry: Optional[Gtk.SearchEntry] = None
        self._active_category: str = "Wszystkie"

    def expand_shortcodes(self, text: str) -> str:
        """Convenience proxy so SMS/MMS modules can expand :shortcodes: before sending."""
        return self.service.expand_shortcodes(text)

    def create_picker_button(self, on_selected: Callable[[str], None]) -> Gtk.MenuButton:
        """Builds a reusable GTK4 MenuButton with a searchable emoji popover for SMS/MMS modules."""
        menu_btn = Gtk.MenuButton(icon_name="face-smile-symbolic")
        menu_btn.set_tooltip_text("Wstaw emoji")
        menu_btn.add_css_class("flat")

        popover = Gtk.Popover()
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_size_request(310, 320)
        root.set_margin_top(10)
        root.set_margin_bottom(10)
        root.set_margin_start(10)
        root.set_margin_end(10)

        search = Gtk.SearchEntry(placeholder_text="Szukaj emoji lub :kod:...")
        root.append(search)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(6)
        flow.set_row_spacing(4)
        flow.set_column_spacing(4)
        scrolled.set_child(flow)
        root.append(scrolled)

        def populate(query: str = "") -> None:
            while (child := flow.get_first_child()) is not None:
                flow.remove(child)
            entries = self.service.search(query)
            for entry in entries:
                btn = Gtk.Button(label=entry.symbol)
                btn.add_css_class("flat")
                btn.add_css_class("smart-emoji-btn")
                btn.set_tooltip_text(f"{entry.name} ({entry.shortcode})")
                btn.connect("clicked", self._make_pick_handler(entry.symbol, on_selected, popover))
                flow.append(btn)

        search.connect("search-changed", lambda entry: populate(entry.get_text()))
        populate()

        popover.set_child(root)
        menu_btn.set_popover(popover)
        return menu_btn

    def _make_pick_handler(
        self,
        symbol: str,
        callback: Callable[[str], None],
        popover: Gtk.Popover,
    ) -> Callable[[Gtk.Button], None]:
        def _on_clicked(_btn: Gtk.Button) -> None:
            self.service.record_usage(symbol)
            callback(symbol)
            popover.popdown()

        return _on_clicked

    def build_view(self) -> Gtk.Widget:
        """Builds the standalone Emoji catalog tab for browsing, searching, and copying emojis."""
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_margin_top(20)
        root.set_margin_bottom(20)
        root.set_margin_start(24)
        root.set_margin_end(24)

        header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title = Gtk.Label(label="Moduł Emoji", xalign=0)
        title.add_css_class("title-2")
        subtitle = Gtk.Label(
            label="Kliknij dowolne emoji, aby skopiować je do schowka. W SMS i MMS działają też skróty np. :penguin: lub :heart:.",
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("smart-muted")
        header.append(title)
        header.append(subtitle)
        root.append(header)

        search = Gtk.SearchEntry(placeholder_text="Szukaj emoji po nazwie lub skrócie (np. serce, linux, :rocket:)...")
        search.connect("search-changed", lambda _e: self._refresh_browser())
        self._search_entry = search
        root.append(search)

        # Category filter chips
        cat_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for cat in ["Wszystkie", *self.service.categories()]:
            btn = Gtk.Button(label=cat)
            btn.add_css_class("smart-nav-btn")
            btn.connect("clicked", self._on_category_selected, cat)
            cat_box.append(btn)
        root.append(cat_box)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_min_children_per_line(4)
        flow.set_max_children_per_line(8)
        flow.set_row_spacing(8)
        flow.set_column_spacing(8)
        self._browser_flow = flow
        scrolled.set_child(flow)
        root.append(scrolled)

        self._refresh_browser()
        return root

    def _on_category_selected(self, _button: Gtk.Button, category: str) -> None:
        self._active_category = category
        self._refresh_browser()

    def _refresh_browser(self) -> None:
        if self._browser_flow is None:
            return
        while (child := self._browser_flow.get_first_child()) is not None:
            self._browser_flow.remove(child)

        query = self._search_entry.get_text() if self._search_entry else ""
        for entry in self.service.search(query, self._active_category):
            card_btn = Gtk.Button()
            card_btn.add_css_class("smart-card")
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            sym = Gtk.Label(label=entry.symbol)
            sym.set_markup(f"<span size='xx-large'>{entry.symbol}</span>")
            name = Gtk.Label(label=entry.name)
            name.set_ellipsize(Pango.EllipsizeMode.END)
            code = Gtk.Label(label=entry.shortcode)
            code.add_css_class("smart-muted")
            box.append(sym)
            box.append(name)
            box.append(code)
            card_btn.set_child(box)
            card_btn.connect("clicked", self._on_copy_emoji, entry.symbol, entry.name)
            self._browser_flow.append(card_btn)

    def _on_copy_emoji(self, _btn: Gtk.Button, symbol: str, name: str) -> None:
        self.service.record_usage(symbol)
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(symbol)
        self.context.notify_toast(f"Skopiowano {symbol} ({name})")
