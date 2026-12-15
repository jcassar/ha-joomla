"""Event entities: what the Joomla plugin reports to the webhook, one entity per kind (sign-ins, content, users,
contact form, system).

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import EVENT_GROUPS, EVENT_TYPE_GROUP, SIGNAL_WEBHOOK
from .coordinator import JoomlaConfigEntry
from .entity import site_device


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JoomlaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One event entity per kind of site event."""
    async_add_entities(JoomlaEvent(entry, group) for group in EVENT_GROUPS)


class JoomlaEvent(EventEntity):
    """The latest site event of one kind; its attributes are the event's details."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: JoomlaConfigEntry, group: str) -> None:
        self._entry_id = entry.entry_id
        self._group = group
        self._attr_unique_id = f"{entry.entry_id}_event_{group}"
        self._attr_translation_key = f"event_{group}"
        self._attr_event_types = list(EVENT_GROUPS[group])
        self._attr_device_info = site_device(entry)

    async def async_added_to_hass(self) -> None:
        """Listens to the webhook."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_WEBHOOK.format(self._entry_id), self._handle)
        )

    @callback
    def _handle(self, event_type: str, attributes: dict[str, Any]) -> None:
        if EVENT_TYPE_GROUP.get(event_type) != self._group:
            return
        self._trigger_event(event_type, attributes)
        self.async_write_ha_state()
