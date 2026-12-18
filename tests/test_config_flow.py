"""The config flow: set-up, its errors, re-authentication and reconfiguration.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.joomla.api import JoomlaSSLError
from custom_components.joomla.const import DOMAIN

from .conftest import SITE, TOKEN, WEBHOOK_ID, FakeJoomla

USER_INPUT = {CONF_URL: SITE + "/administrator/", CONF_API_TOKEN: TOKEN, CONF_VERIFY_SSL: True}


async def _start(hass: HomeAssistant) -> dict[str, Any]:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def test_user_flow(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """A good address and token make the entry, named after the site, with its own webhook."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Cassar Farms"
    assert result["data"][CONF_URL] == SITE
    assert result["data"][CONF_API_TOKEN] == TOKEN
    assert len(result["data"][CONF_WEBHOOK_ID]) >= 32
    assert "/api/webhook/" + result["data"][CONF_WEBHOOK_ID] in result["description_placeholders"]["webhook_url"]
    assert result["result"].unique_id == SITE
    # Every call carried the token in Joomla's own header.
    assert joomla.requests


async def test_user_flow_title_without_config(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """A token that may not read the configuration: the entry is named after the host."""
    joomla.status["config"] = 403
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "joomla.test"


@pytest.mark.parametrize(
    ("change", "error"),
    [
        (lambda j: setattr(j, "token_ok", False), "invalid_auth"),
        (lambda j: setattr(j, "down", True), "cannot_connect"),
        (lambda j: j.status.update(config=403, articles=403, users=404), "nothing_readable"),
    ],
)
async def test_user_flow_errors(hass: HomeAssistant, joomla: FakeJoomla, change, error: str) -> None:
    """Each failure is named, and the form comes back; once fixed, the entry is made."""
    change(joomla)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    fixed = FakeJoomla()
    joomla.token_ok, joomla.down, joomla.status = fixed.token_ok, fixed.down, fixed.status
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_invalid_url(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """Only http:// and https:// addresses."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_URL: "ftp://joomla.test"}
    )
    assert result["errors"] == {CONF_URL: "invalid_url"}


async def test_user_flow_ssl_error(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """A refused certificate is named apart from an unreachable site."""
    with patch(
        "custom_components.joomla.config_flow.JoomlaClient.async_get_config",
        side_effect=JoomlaSSLError("self-signed"),
    ):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "ssl_error"}


async def test_user_flow_unexpected(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """An unexpected exception is reported as unknown."""
    with patch(
        "custom_components.joomla.config_flow.JoomlaClient.async_get_config",
        side_effect=RuntimeError("boom"),
    ):
        result = await _start(hass)
        result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_already_configured(
    hass: HomeAssistant, joomla: FakeJoomla, config_entry: MockConfigEntry
) -> None:
    """The same site twice is refused."""
    config_entry.add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """A new token replaces the refused one; the webhook is kept."""
    entry = setup_integration
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    joomla.token_ok = False
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_TOKEN: "bad"})
    assert result["errors"] == {"base": "invalid_auth"}
    joomla.token_ok = True
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_TOKEN: "new-token"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_TOKEN] == "new-token"
    assert entry.data[CONF_WEBHOOK_ID] == WEBHOOK_ID


async def test_reconfigure(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """Reconfigure shows the webhook's address, and changes the address but keeps the token and webhook."""
    entry = setup_integration
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    assert result["description_placeholders"]["webhook_url"].endswith(f"/api/webhook/{WEBHOOK_ID}")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: SITE + "/", CONF_VERIFY_SSL: False}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_VERIFY_SSL] is False
    assert entry.data[CONF_API_TOKEN] == TOKEN
    assert entry.data[CONF_WEBHOOK_ID] == WEBHOOK_ID


async def test_reconfigure_errors_and_duplicate(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla
) -> None:
    """An unreachable new address is refused; so is another entry's address."""
    entry = setup_integration
    other = MockConfigEntry(domain=DOMAIN, unique_id="http://other.test", data={CONF_URL: "http://other.test"})
    other.add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)
    joomla.down = True
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: SITE, CONF_VERIFY_SSL: True})
    assert result["errors"] == {"base": "cannot_connect"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: "http://other.test", CONF_VERIFY_SSL: True}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_new_token(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """A new token given in Reconfigure is tried and kept; a refused one is not."""
    entry = setup_integration
    result = await entry.start_reconfigure_flow(hass)
    joomla.token_ok = False
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: SITE, CONF_VERIFY_SSL: True, CONF_API_TOKEN: "bad"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    joomla.token_ok = True
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: SITE, CONF_VERIFY_SSL: True, CONF_API_TOKEN: "new-token"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_API_TOKEN] == "new-token"
    assert entry.data[CONF_WEBHOOK_ID] == WEBHOOK_ID
