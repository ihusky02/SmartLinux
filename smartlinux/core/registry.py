"""Module registry, typed inter-module EventBus, and shared application context."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Type, TypeVar

from smartlinux.core.bridge import UbuntuTouchBridge
from smartlinux.core.module_base import SmartModule

TModule = TypeVar("TModule", bound=SmartModule)


class EventBus:
    """Lightweight publish/subscribe bus enabling loose coupling between modules."""

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[Callable[..., None]]] = defaultdict(list)

    def subscribe(self, event_name: str, handler: Callable[..., None]) -> None:
        if handler not in self._subscribers[event_name]:
            self._subscribers[event_name].append(handler)

    def publish(self, event_name: str, **payload: Any) -> None:
        for handler in list(self._subscribers.get(event_name, [])):
            handler(**payload)


class ModuleRegistry:
    """Holds all registered SmartLinux modules and resolves cross-module dependencies."""

    def __init__(self) -> None:
        self._modules: Dict[str, SmartModule] = {}

    def register(self, module: SmartModule) -> None:
        if not module.module_id:
            raise ValueError(f"Module {module.__class__.__name__} must define a non-empty module_id.")
        self._modules[module.module_id] = module

    def get(self, module_id: str) -> Optional[SmartModule]:
        return self._modules.get(module_id)

    def get_typed(self, module_type: Type[TModule]) -> Optional[TModule]:
        for module in self._modules.values():
            if isinstance(module, module_type):
                return module
        return None

    def all_modules(self) -> List[SmartModule]:
        return sorted(self._modules.values(), key=lambda m: m.order)

    def navigation_modules(self) -> List[SmartModule]:
        return [m for m in self.all_modules() if m.show_in_navigation]

    def initialize_all(self) -> None:
        for module in self.all_modules():
            module.on_initialize()

    def shutdown_all(self) -> None:
        for module in self.all_modules():
            module.on_shutdown()


@dataclass
class AppContext:
    """Shared dependency container injected into every SmartLinux module."""

    bridge: UbuntuTouchBridge
    events: EventBus
    registry: ModuleRegistry
    notify_toast: Callable[[str], None]
    navigate_to: Callable[[str], None]
    get_window: Callable[[], Any]
