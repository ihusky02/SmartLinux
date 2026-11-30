"""Emoji SmartModule providing both a reusable GTK4 picker widget and a dedicated Emoji browser view."""

from __future__ import annotations

from typing import Callable, Optional

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk, Pango

from smartlinux.core.i18n import t
from smartlinux.core.module_base import SmartModule
from smartlinux.core.registry import AppContext
from smartlinux.modules.emoji.service import EmojiService


class EmojiModule(SmartModule):
    """Independent Emoji module consumed by the messaging composer."""

    module_id = "emoji"
    title = "Emoji"
    icon_name = "smartlinux-emoji-symbolic"
    order = 50
    show_in_navigation = False

    def __init__(self, context: AppContext) -> None:
        super().__init__(context)
        self.service = EmojiService()
        self._browser_flow: Optional[Gtk.FlowBox] = None
        self._search_entry: Optional[Gtk.SearchEntry] = None
        self._active_category: str = "Wszystkie"

    def get_title(self) -> str:
        return t("nav.emoji")

    def expand_shortcodes(self, text: str) -> str:
        """Convenience proxy so messaging modules can expand :shortcodes: before sending."""
        return self.service.expand_shortcodes(text)

    def create_picker_button(self, on_selected: Callable[[str], None]) -> Gtk.MenuButton:
        """Builds a reusable GTK4 MenuButton with a rich searchable emoji picker popover."""
        menu_btn = Gtk.MenuButton(icon_name="smartlinux-emoji-symbolic")
        menu_btn.set_tooltip_text(t("emoji.picker_tooltip"))
        menu_btn.add_css_class("flat")
        menu_btn.add_css_class("smart-composer-icon-btn")

        popover = Gtk.Popover()
        popover.set_position(Gtk.PositionType.TOP)
        popover.add_css_class("smart-emoji-popover")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_size_request(360, 380)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)

        hdr = Gtk.Label(label=t("emoji.picker_title"), xalign=0)
        hdr.add_css_class("heading")
        root.append(hdr)

        search = Gtk.SearchEntry(placeholder_text=t("emoji.picker_search"))
        root.append(search)

        # Scrollable category tabs
        cat_scroll = Gtk.ScrolledWindow()
        cat_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        cat_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        cat_scroll.set_child(cat_box)
        root.append(cat_scroll)

        state = {"category": "Wszystkie"}
        cat_buttons: dict[str, Gtk.Button] = {}

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        flow = Gtk.FlowBox()
        flow.set_selection_mode(Gtk.SelectionMode.NONE)
        flow.set_max_children_per_line(7)
        flow.set_row_spacing(4)
        flow.set_column_spacing(4)
        scrolled.set_child(flow)
        root.append(scrolled)

        def populate() -> None:
            while (child := flow.get_first_child()) is not None:
                flow.remove(child)
            query = search.get_text().strip()
            active_cat = state["category"]
            if active_cat == "Ostatnie" and not query:
                entries = self.service.recent_entries()
            else:
                entries = self.service.search(query, "" if active_cat == "Ostatnie" else active_cat)

            if not entries:
                empty_lbl = Gtk.Label(label=t("emoji.no_matches"))
                empty_lbl.add_css_class("smart-muted")
                empty_lbl.set_margin_top(24)
                flow.append(empty_lbl)
                return

            for entry in entries:
                btn = Gtk.Button(label=entry.symbol)
                btn.add_css_class("flat")
                btn.add_css_class("smart-emoji-btn")
                btn.set_tooltip_text(f"{entry.name} ({entry.shortcode})")
                btn.connect("clicked", self._make_pick_handler(entry.symbol, on_selected, popover))
                flow.append(btn)

        def select_category(cat: str) -> None:
            state["category"] = cat
            for cname, cbtn in cat_buttons.items():
                if cname == cat:
                    cbtn.add_css_class("active")
                else:
                    cbtn.remove_css_class("active")
            populate()

        for cat in ["Ostatnie", "Wszystkie", *self.service.categories()]:
            if cat == "Ostatnie":
                cat_label = t("emoji.cat_recent")
            elif cat == "Wszystkie":
                cat_label = t("emoji.cat_all")
            else:
                cat_label = cat
            cbtn = Gtk.Button(label=cat_label)
            cbtn.add_css_class("flat")
            cbtn.add_css_class("smart-emoji-cat-btn")
            cbtn.connect("clicked", lambda _b, c=cat: select_category(c))
            cat_buttons[cat] = cbtn
            cat_box.append(cbtn)

        search.connect("search-changed", lambda _e: populate())
        popover.connect("show", lambda _p: populate())
        select_category("Wszystkie")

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
        title = Gtk.Label(label=t("emoji.browser_title"), xalign=0)
        title.add_css_class("title-2")
        subtitle = Gtk.Label(
            label=t("emoji.browser_subtitle"),
            xalign=0,
            wrap=True,
        )
        subtitle.add_css_class("smart-muted")
        header.append(title)
        header.append(subtitle)
        root.append(header)

        search = Gtk.SearchEntry(placeholder_text=t("emoji.browser_search"))
        search.connect("search-changed", lambda _e: self._refresh_browser())
        self._search_entry = search
        root.append(search)

        # Category filter chips
        cat_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for cat in ["Wszystkie", *self.service.categories()]:
            btn = Gtk.Button(label=t("emoji.cat_all") if cat == "Wszystkie" else cat)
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
        self.context.notify_toast(t("emoji.copied_toast", symbol=symbol, name=name))
