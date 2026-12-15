"""Sensors: the site's articles and users, the newest article, and Joomla's version.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import SECTION_ARTICLES, SECTION_EXTENSIONS, SECTION_USERS
from .coordinator import JoomlaConfigEntry, JoomlaCoordinator, JoomlaData
from .entity import JoomlaEntity


def _article(data: JoomlaData, key: str) -> Any:
    return data.articles.get(key) if data.articles is not None else None


def _user(data: JoomlaData, key: str) -> Any:
    return data.users.get(key) if data.users is not None else None


def _latest(data: JoomlaData) -> dict[str, Any] | None:
    latest = _article(data, "latest")
    return latest if isinstance(latest, dict) else None


def _parse_time(value: Any) -> datetime | None:
    """Joomla's dates are UTC, written "2026-12-15 10:00:00" (or ISO with an offset)."""
    if not value or str(value).startswith("0000"):
        return None
    parsed = dt_util.parse_datetime(str(value).replace(" ", "T"))
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.UTC)
    return parsed


@dataclass(frozen=True, kw_only=True)
class JoomlaSensorDescription(SensorEntityDescription):
    """A sensor, the section it reads, and how it reads it."""

    section: str
    value: Callable[[JoomlaData], Any]
    attributes: Callable[[JoomlaData], dict[str, Any] | None] = lambda data: None


def _latest_attributes(data: JoomlaData) -> dict[str, Any] | None:
    latest = _latest(data)
    if latest is None:
        return None
    return {
        "article_id": latest.get("id"),
        "alias": latest.get("alias"),
        "hits": latest.get("hits"),
        "featured": bool(latest.get("featured")),
    }


SENSORS: tuple[JoomlaSensorDescription, ...] = (
    JoomlaSensorDescription(
        key="articles_published",
        translation_key="articles_published",
        section=SECTION_ARTICLES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _article(data, "published"),
    ),
    JoomlaSensorDescription(
        key="articles_unpublished",
        translation_key="articles_unpublished",
        section=SECTION_ARTICLES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _article(data, "unpublished"),
    ),
    JoomlaSensorDescription(
        key="articles_featured",
        translation_key="articles_featured",
        section=SECTION_ARTICLES,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _article(data, "featured"),
    ),
    JoomlaSensorDescription(
        key="articles_archived",
        translation_key="articles_archived",
        section=SECTION_ARTICLES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda data: _article(data, "archived"),
    ),
    JoomlaSensorDescription(
        key="articles_trashed",
        translation_key="articles_trashed",
        section=SECTION_ARTICLES,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda data: _article(data, "trashed"),
    ),
    JoomlaSensorDescription(
        key="latest_article",
        translation_key="latest_article",
        section=SECTION_ARTICLES,
        value=lambda data: (str((_latest(data) or {}).get("title") or "")[:255] or None),
        attributes=_latest_attributes,
    ),
    JoomlaSensorDescription(
        key="latest_article_published",
        translation_key="latest_article_published",
        section=SECTION_ARTICLES,
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: _parse_time((_latest(data) or {}).get("publish_up")),
    ),
    JoomlaSensorDescription(
        key="users_total",
        translation_key="users_total",
        section=SECTION_USERS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _user(data, "total"),
    ),
    JoomlaSensorDescription(
        key="users_new_24h",
        translation_key="users_new_24h",
        section=SECTION_USERS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _user(data, "new_24h"),
    ),
    JoomlaSensorDescription(
        key="users_visited_24h",
        translation_key="users_visited_24h",
        section=SECTION_USERS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _user(data, "visited_24h"),
    ),
    JoomlaSensorDescription(
        key="users_unactivated",
        translation_key="users_unactivated",
        section=SECTION_USERS,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: _user(data, "unactivated"),
    ),
    JoomlaSensorDescription(
        key="users_blocked",
        translation_key="users_blocked",
        section=SECTION_USERS,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
        value=lambda data: _user(data, "blocked"),
    ),
    JoomlaSensorDescription(
        key="version",
        translation_key="version",
        section=SECTION_EXTENSIONS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda data: data.version,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JoomlaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Makes the sensors of the sections the token can read."""
    coordinator = entry.runtime_data
    async_add_entities(
        JoomlaSensor(coordinator, description)
        for description in SENSORS
        if coordinator.data.has(description.section)
    )


class JoomlaSensor(JoomlaEntity, SensorEntity):
    """One number or text of the site."""

    entity_description: JoomlaSensorDescription

    def __init__(self, coordinator: JoomlaCoordinator, description: JoomlaSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def available(self) -> bool:
        """Unavailable when the poll failed or the section can no longer be read."""
        return super().available and self.coordinator.data.has(self.entity_description.section)

    @property
    def native_value(self) -> Any:
        """The value."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The newest article's details."""
        return self.entity_description.attributes(self.coordinator.data)
