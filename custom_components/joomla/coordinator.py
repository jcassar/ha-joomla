"""The coordinator: one round of API calls feeds every polled entity.

Each section (articles, users, global configuration, extensions) is read on its own. A section the token's user may
not read (403), or whose "Web Services" plugin is off (404), comes back as None, and the entities that need it are
not made, or are unavailable if it goes away later.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    JoomlaAuthError,
    JoomlaClient,
    JoomlaError,
    JoomlaForbiddenError,
    JoomlaNotFoundError,
)
from .const import (
    ARTICLE_STATES,
    DOMAIN,
    LATEST_LOOKAHEAD,
    LOGGER,
    SCAN_INTERVAL,
    SECTION_ARTICLES,
    SECTION_CONFIG,
    SECTION_EXTENSIONS,
    SECTION_USERS,
)

type JoomlaConfigEntry = ConfigEntry[JoomlaCoordinator]


@dataclass
class JoomlaData:
    """One reading of the site. A section is None when it could not be read (see missing)."""

    articles: dict[str, Any] | None = None
    users: dict[str, int] | None = None
    config: dict[str, Any] | None = None
    version: str | None = None
    # section -> why it could not be read ("forbidden" or "not_found")
    missing: dict[str, str] = field(default_factory=dict)

    def has(self, section: str) -> bool:
        """True when this section was read."""
        return section not in self.missing

    @property
    def site_name(self) -> str | None:
        """The site's name, from the global configuration when the token may read it."""
        if self.config and self.config.get("sitename"):
            return str(self.config["sitename"])
        return None


async def _read_articles(client: JoomlaClient) -> dict[str, Any]:
    names = list(ARTICLE_STATES)
    counts = await asyncio.gather(
        *(client.async_count("content/articles", {"state": ARTICLE_STATES[n]}) for n in names),
        client.async_count("content/articles", {"state": 1, "featured": 1}),
        client.async_list(
            "content/articles",
            {"state": 1},
            limit=LATEST_LOOKAHEAD,
            ordering="a.publish_up",
            direction="DESC",
        ),
    )
    out: dict[str, Any] = dict(zip(names, counts[: len(names)], strict=True))
    out["featured"] = counts[len(names)]
    now = dt_util.utcnow()
    out["latest"] = next((a for a in counts[len(names) + 1] if online(a, now)), None)
    return out


def parse_time(value: Any) -> datetime | None:
    """A Joomla date ("2026-12-15 11:30:08", UTC) as an aware datetime; None for none or Joomla's zero date."""
    if not value or str(value).startswith("0000"):
        return None
    parsed = dt_util.parse_datetime(str(value).replace(" ", "T"))
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_util.UTC)


def online(article: dict[str, Any], now: datetime) -> bool:
    """Whether a published article shows on the site now: its start has come (not scheduled for later) and its
    finish, if any, has not passed. Joomla's API has no filter for this, so it is checked here."""
    up = parse_time(article.get("publish_up"))
    down = parse_time(article.get("publish_down"))
    return (up is None or up <= now) and (down is None or down > now)


async def _read_users(client: JoomlaClient) -> dict[str, int]:
    since = (dt_util.utcnow() - timedelta(hours=24)).replace(microsecond=0).isoformat()
    total, blocked, unactivated, new, visited = await asyncio.gather(
        client.async_count("users"),
        client.async_count("users", {"state": 1}),
        client.async_count("users", {"active": 1}),
        client.async_count("users", {"registrationDateStart": since}),
        client.async_count("users", {"lastVisitDateStart": since}),
    )
    return {
        "total": total,
        "blocked": blocked,
        "unactivated": unactivated,
        "new_24h": new,
        "visited_24h": visited,
    }


class JoomlaCoordinator(DataUpdateCoordinator[JoomlaData]):
    """Polls the Joomla site."""

    config_entry: JoomlaConfigEntry

    def __init__(self, hass: HomeAssistant, entry: JoomlaConfigEntry, client: JoomlaClient) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        # The Joomla card's last reading of the public site (site.py): (monotonic time, site).
        self.site_cache: tuple[float, dict[str, Any]] | None = None

    async def _async_update_data(self) -> JoomlaData:
        readers: dict[str, Callable[[], Awaitable[Any]]] = {
            SECTION_ARTICLES: lambda: _read_articles(self.client),
            SECTION_USERS: lambda: _read_users(self.client),
            SECTION_CONFIG: self.client.async_get_config,
            SECTION_EXTENSIONS: self.client.async_get_version,
        }
        results = await asyncio.gather(*(read() for read in readers.values()), return_exceptions=True)
        data = JoomlaData()
        failure: JoomlaError | None = None
        for section, result in zip(readers, results, strict=True):
            if isinstance(result, JoomlaAuthError):
                raise ConfigEntryAuthFailed(
                    translation_domain=DOMAIN, translation_key="invalid_auth"
                ) from result
            if isinstance(result, JoomlaForbiddenError):
                data.missing[section] = "forbidden"
            elif isinstance(result, JoomlaNotFoundError):
                data.missing[section] = "not_found"
            elif isinstance(result, JoomlaError):
                failure = failure or result
            elif isinstance(result, BaseException):
                raise result
            elif section == SECTION_ARTICLES:
                data.articles = result
            elif section == SECTION_USERS:
                data.users = result
            elif section == SECTION_CONFIG:
                data.config = result
            else:
                data.version = result
        if failure is not None:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"error": str(failure)},
            ) from failure
        if len(data.missing) == len(readers):
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="nothing_readable",
            )
        return data
