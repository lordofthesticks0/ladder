"""Registry for PLC drivers and unified multi-vendor discovery."""

from __future__ import annotations

from openplc.core.driver import PlcDriver
from openplc.core.models import DiscoveredDevice


class DriverRegistry:
    """Maintains registered PLC driver implementations."""

    def __init__(self) -> None:
        self._drivers: dict[str, type[PlcDriver]] = {}

    def register(self, driver_cls: type[PlcDriver]) -> type[PlcDriver]:
        """Register a PlcDriver subclass under its `name` attribute."""
        self._drivers[driver_cls.name] = driver_cls
        return driver_cls

    def get(self, name: str) -> type[PlcDriver]:
        """Look up a registered driver by name."""
        if name not in self._drivers:
            available = ", ".join(sorted(self._drivers)) or "(none)"
            raise KeyError(f"Unknown PLC driver '{name}'. Registered drivers: {available}")
        return self._drivers[name]

    def list_drivers(self) -> list[type[PlcDriver]]:
        """Return all registered driver classes in registration order."""
        return list(self._drivers.values())

    def discover_all(self) -> list[DiscoveredDevice]:
        """Run discovery across all registered PLC drivers."""
        discovered: list[DiscoveredDevice] = []
        for driver_cls in self._drivers.values():
            discovered.extend(driver_cls.discover())
        return discovered


registry = DriverRegistry()
