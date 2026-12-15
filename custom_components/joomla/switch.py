"""The site's maintenance mode (Joomla's "Site Offline" setting) as a switch.

Changing it rewrites Joomla's configuration.php through the API, so the token's user must be a Super User and the
file writable by the web server, as for a change in Global Configuration.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import JoomlaError, JoomlaForbiddenError
from .const import DOMAIN, SECTION_CONFIG
from .coordinator import JoomlaConfigEntry, JoomlaCoordinator
from .entity import JoomlaEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JoomlaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """The switch, when the token may read the configuration."""
    coordinator = entry.runtime_data
    if coordinator.data.has(SECTION_CONFIG):
        async_add_entities([JoomlaOfflineSwitch(coordinator)])


class JoomlaOfflineSwitch(JoomlaEntity, SwitchEntity):
    """On while the site is offline: visitors see the offline page, administrators can still sign in."""

    def __init__(self, coordinator: JoomlaCoordinator) -> None:
        super().__init__(coordinator, "offline")

    @property
    def available(self) -> bool:
        """Unavailable when the configuration can no longer be read."""
        return super().available and self.coordinator.data.config is not None

    @property
    def is_on(self) -> bool | None:
        """Joomla's offline setting."""
        config = self.coordinator.data.config
        return bool(config.get("offline")) if config is not None else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Takes the site offline."""
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Puts the site back online."""
        await self._set(False)

    async def _set(self, offline: bool) -> None:
        try:
            await self.coordinator.client.async_set_config({"offline": offline})
        except JoomlaForbiddenError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="offline_forbidden"
            ) from err
        except JoomlaError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="request_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        await self.coordinator.async_request_refresh()
