"""Constants for the Joomla integration.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from datetime import timedelta
import logging

DOMAIN = "joomla"
LOGGER = logging.getLogger(__package__)

SCAN_INTERVAL = timedelta(minutes=5)
# The newest published articles read to find the latest one already online: Joomla lists scheduled ones (start
# date to come) as published too, and its API cannot filter them out.
LATEST_LOOKAHEAD = 20

# The Joomla card (the public site): the newest published articles it reads, how long they are kept before being
# read again, and the most kept of one article's intro or full text.
SITE_ARTICLES = 50
SITE_CACHE_SECONDS = 60
SITE_TEXT_MAX = 200_000

# The site's sections the integration reads. A section the token may not read (403), or whose web services plugin
# is off (404), is left out: its entities are not made.
SECTION_ARTICLES = "articles"
SECTION_USERS = "users"
SECTION_CONFIG = "config"
SECTION_EXTENSIONS = "extensions"
SECTIONS = (SECTION_ARTICLES, SECTION_USERS, SECTION_CONFIG, SECTION_EXTENSIONS)

# Joomla's article states.
ARTICLE_STATES = {"published": 1, "unpublished": 0, "archived": 2, "trashed": -2}

# Joomla's viewing access levels as a new site has them (System → Viewing Access Levels).
ACCESS_LEVELS = {"public": 1, "registered": 2, "special": 3, "guest": 5, "super_users": 6}

# What the Joomla plugin (plg_system_homeassistant) sends to the webhook, grouped by the event entity that shows
# it. Any other event type still reaches the event bus as EVENT_JOOMLA.
EVENT_GROUPS: dict[str, list[str]] = {
    "sign_in": ["login", "login_failed", "logout"],
    "content": [
        "article_added",
        "article_updated",
        "article_published",
        "article_unpublished",
        "article_archived",
        "article_trashed",
        "article_deleted",
    ],
    "users": ["user_registered", "user_added", "user_deleted"],
    "contact": ["contact_submitted"],
    "system": [
        "joomla_updated",
        "extension_installed",
        "extension_updated",
        "extension_uninstalled",
        "config_saved",
        "test",
    ],
}
EVENT_TYPE_GROUP = {etype: group for group, types in EVENT_GROUPS.items() for etype in types}

# Webhook events after which the site's numbers have changed: the coordinator reads them again.
REFRESH_EVENTS = {
    "article_added",
    "article_updated",
    "article_published",
    "article_unpublished",
    "article_archived",
    "article_trashed",
    "article_deleted",
    "user_registered",
    "user_added",
    "user_deleted",
    "joomla_updated",
    "config_saved",
}

# Fired on Home Assistant's event bus for every webhook call, with the plugin's payload.
EVENT_JOOMLA = f"{DOMAIN}_event"
# Sent to the entry's event entities: (entry_id) signal, args (event_type, attributes).
SIGNAL_WEBHOOK = f"{DOMAIN}_webhook_{{}}"

# Where Home Assistant serves the Joomla card (frontend.py).
CARD_URL = "/joomla/joomla-card.js"

# The largest webhook body accepted, in bytes.
WEBHOOK_MAX_BYTES = 64 * 1024
