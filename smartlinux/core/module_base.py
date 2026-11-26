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

    @abstractmethod
    def build_view(self) -> Any:
        """Creates and returns the module's root GTK4 widget."""

    def on_activated(self) -> None:
        """Called whenever the user switches to this module's tab."""

    def on_shutdown(self) -> None:
        """Called during application shutdown for cleanup."""
