"""The base entity: every entity belongs to the site's one device.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from urllib.parse import urlparse

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import JoomlaConfigEntry, JoomlaCoordinator


def site_device(entry: JoomlaConfigEntry, coordinator: JoomlaCoordinator | None = None) -> DeviceInfo:
    """The Joomla site's device."""
    url = entry.runtime_data.client.url if coordinator is None else coordinator.client.url
    data = coordinator.data if coordinator is not None else entry.runtime_data.data
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Joomla!",
        model=urlparse(url).netloc or url,
        sw_version=data.version if data else None,
        configuration_url=f"{url}/administrator/",
        entry_type=DeviceEntryType.SERVICE,
    )


class JoomlaEntity(CoordinatorEntity[JoomlaCoordinator]):
    """A polled entity of the site."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: JoomlaCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = site_device(coordinator.config_entry, coordinator)
