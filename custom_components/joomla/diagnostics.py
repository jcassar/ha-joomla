"""Diagnostics: the settings without the token or the webhook, and a summary of the last reading.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_TOKEN, CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant

from .coordinator import JoomlaConfigEntry

TO_REDACT = {CONF_API_TOKEN, CONF_WEBHOOK_ID}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: JoomlaConfigEntry
) -> dict[str, Any]:
    """The diagnostics of one site."""
    coordinator = entry.runtime_data
    data = coordinator.data
    articles = dict(data.articles or {})
    articles.pop("latest", None)
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "site": {
            "version": data.version,
            "missing_sections": data.missing,
            "articles": articles or None,
            "users": data.users,
            "offline": data.config.get("offline") if data.config else None,
            "debug": data.config.get("debug") if data.config else None,
        },
    }
