"""Config flow: the site's address and a Joomla API token. The entry gets its own webhook, whose address the Joomla
plugin needs: it is shown when the site is added, and again under Reconfigure.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlparse

import voluptuous as vol

from homeassistant.components import webhook
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    JoomlaAuthError,
    JoomlaClient,
    JoomlaConnectionError,
    JoomlaError,
    JoomlaForbiddenError,
    JoomlaNotFoundError,
    JoomlaSSLError,
    normalize_url,
)
from .const import DOMAIN, LOGGER

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _site_schema(defaults: Mapping[str, Any]) -> dict[vol.Marker, Any]:
    return {
        vol.Required(CONF_URL, default=defaults.get(CONF_URL, "")): TextSelector(
            TextSelectorConfig(type=TextSelectorType.URL)
        ),
        vol.Required(CONF_VERIFY_SSL, default=defaults.get(CONF_VERIFY_SSL, True)): bool,
    }


def webhook_url(hass: HomeAssistant, webhook_id: str) -> str:
    """The webhook's address on the LAN, as the Joomla plugin needs it."""
    try:
        return webhook.async_generate_url(
            hass, webhook_id, allow_internal=True, allow_external=False, allow_ip=True, prefer_external=False
        )
    except NoURLAvailableError:
        return f"http://<home-assistant-address>:8123{webhook.async_generate_path(webhook_id)}"


async def validate(hass: HomeAssistant, data: Mapping[str, Any]) -> tuple[dict[str, str], str | None]:
    """(errors, site name): tries the address and token. errors is empty when they work."""
    url = normalize_url(str(data[CONF_URL]))
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return {CONF_URL: "invalid_url"}, None
    verify = bool(data.get(CONF_VERIFY_SSL, True))
    client = JoomlaClient(
        async_get_clientsession(hass, verify_ssl=verify), url, str(data[CONF_API_TOKEN]), verify
    )
    results = await asyncio.gather(
        client.async_get_config(),
        client.async_count("content/articles"),
        client.async_count("users"),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, JoomlaAuthError):
            return {"base": "invalid_auth"}, None
    for result in results:
        if isinstance(result, JoomlaSSLError):
            return {"base": "ssl_error"}, None
        if isinstance(result, JoomlaConnectionError):
            LOGGER.debug("Joomla at %s: %s", url, result)
            return {"base": "cannot_connect"}, None
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, JoomlaError):
            LOGGER.error("Unexpected error checking Joomla at %s", url, exc_info=result)
            return {"base": "unknown"}, None
    if all(isinstance(r, (JoomlaForbiddenError, JoomlaNotFoundError)) for r in results):
        return {"base": "nothing_readable"}, None
    config = results[0]
    name = config.get("sitename") if isinstance(config, dict) else None
    return {}, str(name) if name else None


def _clean(data: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(data)
    out[CONF_URL] = normalize_url(str(out[CONF_URL]))
    return out


class JoomlaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Sets up a Joomla site."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The address and the token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = _clean(user_input)
            await self.async_set_unique_id(data[CONF_URL].lower())
            self._abort_if_unique_id_configured()
            errors, site_name = await validate(self.hass, data)
            if not errors:
                data[CONF_WEBHOOK_ID] = webhook.async_generate_id()
                title = site_name or urlparse(data[CONF_URL]).hostname or data[CONF_URL]
                return self.async_create_entry(
                    title=title,
                    data=data,
                    description_placeholders={"webhook_url": webhook_url(self.hass, data[CONF_WEBHOOK_ID])},
                )
        schema = vol.Schema(
            {
                **_site_schema(user_input or {}),
                vol.Required(CONF_API_TOKEN): TOKEN_SELECTOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The token was refused: ask for a new one."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A new API token."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_API_TOKEN: user_input[CONF_API_TOKEN]}
            errors, _name = await validate(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_TOKEN: user_input[CONF_API_TOKEN]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_TOKEN): TOKEN_SELECTOR}),
            description_placeholders={"url": entry.data[CONF_URL]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """A new address, certificate setting or token (left empty: kept); the webhook is kept. Shows the webhook's
        address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = {k: v for k, v in user_input.items() if not (k == CONF_API_TOKEN and not v)}
            data = _clean({**entry.data, **user_input})
            uid = data[CONF_URL].lower()
            if any(
                e.unique_id == uid and e.entry_id != entry.entry_id
                for e in self._async_current_entries(include_ignore=False)
            ):
                return self.async_abort(reason="already_configured")
            errors, _name = await validate(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(entry, unique_id=uid, data=data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {**_site_schema(user_input or entry.data), vol.Optional(CONF_API_TOKEN): TOKEN_SELECTOR}
            ),
            description_placeholders={"webhook_url": webhook_url(self.hass, entry.data[CONF_WEBHOOK_ID])},
            errors=errors,
        )
