"""Binary sensors: whether the site's API answers, and whether debug mode is on.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import SECTION_CONFIG
from .coordinator import JoomlaConfigEntry, JoomlaCoordinator
from .entity import JoomlaEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JoomlaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """The connectivity sensor, and debug mode when the token may read the configuration."""
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [JoomlaReachable(coordinator)]
    if coordinator.data.has(SECTION_CONFIG):
        entities.append(JoomlaDebug(coordinator))
    async_add_entities(entities)


class JoomlaReachable(JoomlaEntity, BinarySensorEntity):
    """On while the site's API answers. It stays available, so it can say the site is down."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: JoomlaCoordinator) -> None:
        super().__init__(coordinator, "api")

    @property
    def available(self) -> bool:
        """Always available."""
        return True

    @property
    def is_on(self) -> bool:
        """True when the last poll worked."""
        return self.coordinator.last_update_success


class JoomlaDebug(JoomlaEntity, BinarySensorEntity):
    """On when Joomla's debug mode is on (it should be off on a live site)."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: JoomlaCoordinator) -> None:
        super().__init__(coordinator, "debug")

    @property
    def available(self) -> bool:
        """Unavailable when the configuration can no longer be read."""
        return super().available and self.coordinator.data.config is not None

    @property
    def is_on(self) -> bool | None:
        """Joomla's debug setting."""
        config = self.coordinator.data.config
        return bool(config.get("debug")) if config is not None else None
