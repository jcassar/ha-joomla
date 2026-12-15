"""Serves the Joomla card (frontend/joomla-card.js) and loads it in every dashboard: no resource to add by hand.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import CARD_URL, DOMAIN, LOGGER

CARD_FILE = Path(__file__).parent / "frontend" / "joomla-card.js"


async def async_register_card(hass: HomeAssistant) -> None:
    """Registers the card's file and adds it to the frontend's extra modules, with the version in its URL so a new
    version is fetched after an update. Does nothing when the web server or the frontend is not set up."""
    if getattr(hass, "http", None) is None or "frontend" not in hass.config.components:
        LOGGER.debug("No web server or frontend: the Joomla card is not registered")
        return
    # Imported here: both are after_dependencies, absent in setups without a frontend.
    from homeassistant.components.frontend import add_extra_js_url  # noqa: PLC0415
    from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415
    from homeassistant.loader import async_get_integration  # noqa: PLC0415

    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(CARD_FILE), True)])
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")
