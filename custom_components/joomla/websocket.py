"""The data of the Joomla card (frontend/joomla-card.js), over Home Assistant's websocket.

joomla/site answers with one site's public face (site.py): its look, categories and the articles on it now. The
card asks when it opens and again when the site's Content event entity changes (an article was added or changed),
so it follows the site without polling.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .api import JoomlaError
from .const import DOMAIN
from .site import async_get_site


@callback
def async_setup_websocket(hass: HomeAssistant) -> None:
    """Registers joomla/site."""
    websocket_api.async_register_command(hass, ws_site)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "joomla/site",
        vol.Optional("site"): str,
        vol.Optional("refresh", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_site(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """One site (by config entry ID or title; the first loaded one otherwise), as the card shows it."""
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    wanted = msg.get("site")
    if wanted:
        entries = [e for e in entries if wanted in (e.entry_id, e.title)]
    if not entries:
        connection.send_error(
            msg["id"],
            "not_found",
            f"No Joomla site {wanted} is set up and loaded" if wanted else "No Joomla site is set up and loaded",
        )
        return
    entry = entries[0]
    try:
        site = await async_get_site(entry.runtime_data, refresh=msg["refresh"])
    except JoomlaError as err:
        connection.send_error(msg["id"], "joomla_error", f"Cannot read the Joomla site: {err}")
        return
    content = er.async_get(hass).async_get_entity_id("event", DOMAIN, f"{entry.entry_id}_event_content")
    connection.send_result(msg["id"], {**site, "content_entity": content})
