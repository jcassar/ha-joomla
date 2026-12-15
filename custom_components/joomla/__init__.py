"""The Joomla integration: a Joomla site's numbers, maintenance mode and articles in Home Assistant, and its events
(sign-ins, new content, registrations, contact messages, updates) pushed by the Joomla plugin to a webhook.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from http import HTTPStatus
import json
from typing import Any

from aiohttp import web

from homeassistant.components import webhook
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, CONF_WEBHOOK_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .api import JoomlaClient
from .const import (
    DOMAIN,
    EVENT_JOOMLA,
    LOGGER,
    REFRESH_EVENTS,
    SIGNAL_WEBHOOK,
    WEBHOOK_MAX_BYTES,
)
from .coordinator import JoomlaConfigEntry, JoomlaCoordinator
from .frontend import async_register_card
from .services import async_setup_services
from .websocket import async_setup_websocket

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.SENSOR,
    Platform.SWITCH,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# The longest text kept from a webhook value (a contact message, for example).
MAX_TEXT = 1000


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registers the actions, and the Joomla card with its data."""
    async_setup_services(hass)
    async_setup_websocket(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: JoomlaConfigEntry) -> bool:
    """Connects to one Joomla site and opens its webhook."""
    client = JoomlaClient(
        async_get_clientsession(hass, verify_ssl=entry.data.get(CONF_VERIFY_SSL, True)),
        entry.data[CONF_URL],
        entry.data[CONF_API_TOKEN],
        entry.data.get(CONF_VERIFY_SSL, True),
    )
    coordinator = JoomlaCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    webhook_id = entry.data[CONF_WEBHOOK_ID]
    webhook.async_register(
        hass,
        DOMAIN,
        entry.title,
        webhook_id,
        _handle_webhook,
        local_only=True,
        allowed_methods=["POST"],
    )
    entry.async_on_unload(lambda: webhook.async_unregister(hass, webhook_id))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JoomlaConfigEntry) -> bool:
    """Disconnects."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


def _clean(value: Any, depth: int = 0) -> Any:
    """A webhook value made safe to keep: plain types only, texts cut to MAX_TEXT, lists and mappings to 50 items, and
    nothing nested deeper than the details' own lists and mappings (deeper ones become text)."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value[:MAX_TEXT]
    if depth < 2 and isinstance(value, list):
        return [_clean(v, depth + 1) for v in value[:50]]
    if depth < 2 and isinstance(value, dict):
        return {str(k)[:64]: _clean(v, depth + 1) for k, v in list(value.items())[:50]}
    return str(value)[:MAX_TEXT]


def _entry_for_webhook(hass: HomeAssistant, webhook_id: str) -> JoomlaConfigEntry | None:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        if entry.data.get(CONF_WEBHOOK_ID) == webhook_id:
            return entry
    return None


async def _handle_webhook(hass: HomeAssistant, webhook_id: str, request: web.Request) -> web.Response:
    """One event from the Joomla plugin: {"event": "login", "site": ..., "time": ..., "data": {...}}."""
    entry = _entry_for_webhook(hass, webhook_id)
    if entry is None:
        return web.json_response({"ok": False, "error": "not loaded"}, status=HTTPStatus.SERVICE_UNAVAILABLE)
    body = await request.content.read(WEBHOOK_MAX_BYTES + 1)
    if len(body) > WEBHOOK_MAX_BYTES:
        return web.json_response({"ok": False, "error": "too large"}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
    try:
        payload = json.loads(body)
    except ValueError:
        return web.json_response({"ok": False, "error": "not JSON"}, status=HTTPStatus.BAD_REQUEST)
    event_type = payload.get("event") if isinstance(payload, dict) else None
    if not isinstance(event_type, str) or not event_type or len(event_type) > 64:
        return web.json_response({"ok": False, "error": "no event"}, status=HTTPStatus.BAD_REQUEST)
    data = payload.get("data")
    details = _clean(data) if isinstance(data, dict) else {}
    attributes: dict[str, Any] = {
        **details,
        "site": _clean(payload.get("site")),
        "time": _clean(payload.get("time")),
    }
    LOGGER.debug("Joomla event %s from %s: %s", event_type, entry.title, attributes)
    hass.bus.async_fire(EVENT_JOOMLA, {"entry_id": entry.entry_id, "type": event_type, **attributes})
    async_dispatcher_send(hass, SIGNAL_WEBHOOK.format(entry.entry_id), event_type, attributes)
    if event_type in REFRESH_EVENTS:
        coordinator: JoomlaCoordinator = entry.runtime_data
        await coordinator.async_request_refresh()
    return web.json_response({"ok": True})
