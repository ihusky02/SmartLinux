"""Base contract implemented by every pluggable SmartLinux feature module."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from smartlinux.core.registry import AppContext


class SmartModule(ABC):
    """Abstract base class for modular SmartLinux components (SMS, MMS, Calls, Contacts, Emoji)."""

    module_id: str = ""
    title: str = ""
    icon_name: str = "applications-system-symbolic"
    order: int = 100
    show_in_navigation: bool = True

    def __init__(self, context: AppContext) -> None:
        self.context = context

    def on_initialize(self) -> None:
        """Called once after all modules are registered, before the main window renders."""

    def get_title(self) -> str:
        """Returns the localized display title for navigation bars and sidebars."""
        return self.title

    def create_icon_widget(self, size: int = 18) -> Any:
        """Returns a GTK4 widget representing this module's icon in navigation and sidebar."""
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk

        img = Gtk.Image.new_from_icon_name(self.icon_name)
        img.set_pixel_size(size)
        return img

    @abstractmethod
    def build_view(self) -> Any:
        """Creates and returns the module's root GTK4 widget."""

    def on_activated(self) -> None:
        """Called whenever the user switches to this module's tab."""

    def on_shutdown(self) -> None:
        """Called during application shutdown for cleanup."""
