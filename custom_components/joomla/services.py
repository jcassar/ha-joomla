"""The integration's actions: create an article, publish, unpublish, archive or trash one, read one, and list them.

The token's user needs Joomla's create or edit-state permission in the article's category; Joomla checks it.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import re
from typing import Any, NoReturn

import aiohttp
import voluptuous as vol

from homeassistant.const import ATTR_CONFIG_ENTRY_ID
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import slugify

from .api import JoomlaConnectionError, JoomlaError, JoomlaForbiddenError, JoomlaNotFoundError, JoomlaRequestError
from .const import ACCESS_LEVELS, ARTICLE_STATES, DOMAIN
from .coordinator import JoomlaConfigEntry
from .site import _image, _int

SERVICE_CREATE_ARTICLE = "create_article"
SERVICE_SET_ARTICLE_STATE = "set_article_state"
SERVICE_GET_ARTICLE = "get_article"
SERVICE_GET_ARTICLES = "get_articles"

ATTR_TITLE = "title"
ATTR_TEXT = "text"
ATTR_CATEGORY_ID = "category_id"
ATTR_STATE = "state"
ATTR_FEATURED = "featured"
ATTR_LANGUAGE = "language"
ATTR_ALIAS = "alias"
ATTR_NOTE = "note"
ATTR_ACCESS = "access"
ATTR_ARTICLE_ID = "article_id"
ATTR_IMAGE = "image"
ATTR_IMAGE_ALT = "image_alt"
ATTR_COPY_IMAGE = "copy_image"
ATTR_IMAGE_FOLDER = "image_folder"
ATTR_SEARCH = "search"
ATTR_LIMIT = "limit"

IMAGE_MAX = 10 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}

# Joomla's "Uncategorised" category for articles on a new site.
DEFAULT_CATEGORY = 2

ENTRY = {vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}

CREATE_SCHEMA = vol.Schema(
    {
        **ENTRY,
        vol.Required(ATTR_TITLE): vol.All(cv.string, vol.Length(min=1, max=255)),
        vol.Required(ATTR_TEXT): cv.string,
        vol.Optional(ATTR_CATEGORY_ID, default=DEFAULT_CATEGORY): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Optional(ATTR_STATE, default="published"): vol.In(list(ARTICLE_STATES)),
        vol.Optional(ATTR_FEATURED, default=False): cv.boolean,
        vol.Optional(ATTR_LANGUAGE, default="*"): vol.All(cv.string, vol.Length(min=1, max=7)),
        vol.Optional(ATTR_ALIAS): vol.All(cv.string, vol.Length(max=400)),
        vol.Optional(ATTR_NOTE): vol.All(cv.string, vol.Length(max=255)),
        # A level's name, or its ID for a level of the site's own.
        vol.Optional(ATTR_ACCESS): vol.Any(vol.In(list(ACCESS_LEVELS)), vol.All(vol.Coerce(int), vol.Range(min=1))),
        vol.Optional(ATTR_IMAGE): cv.string,
        vol.Optional(ATTR_IMAGE_ALT): vol.All(cv.string, vol.Length(max=255)),
        vol.Optional(ATTR_COPY_IMAGE, default=True): cv.boolean,
        vol.Optional(ATTR_IMAGE_FOLDER, default="articles"): vol.All(
            cv.string, vol.Match(r"^[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*$")
        ),
    }
)

STATE_SCHEMA = vol.Schema(
    {
        **ENTRY,
        vol.Required(ATTR_ARTICLE_ID): vol.All(vol.Coerce(int), vol.Range(min=1)),
        vol.Required(ATTR_STATE): vol.In(list(ARTICLE_STATES)),
    }
)


GET_SCHEMA = vol.Schema({**ENTRY, vol.Required(ATTR_ARTICLE_ID): vol.All(vol.Coerce(int), vol.Range(min=1))})

GET_LIST_SCHEMA = vol.Schema(
    {
        **ENTRY,
        vol.Optional(ATTR_CATEGORY_ID): vol.All(vol.Coerce(int), vol.Range(min=1)),
        # Published and unpublished when not given, as Joomla's own list.
        vol.Optional(ATTR_STATE): vol.In(list(ARTICLE_STATES)),
        vol.Optional(ATTR_SEARCH): vol.All(cv.string, vol.Length(min=1, max=200)),
        vol.Optional(ATTR_LIMIT, default=100): vol.All(vol.Coerce(int), vol.Range(min=1, max=500)),
    }
)

STATE_NAMES = {value: name for name, value in ARTICLE_STATES.items()}
ACCESS_NAMES = {value: name for name, value in ACCESS_LEVELS.items()}


def _entry(hass: HomeAssistant, call: ServiceCall) -> JoomlaConfigEntry:
    """The site the call names, or the only one."""
    loaded = hass.config_entries.async_loaded_entries(DOMAIN)
    entry_id = call.data.get(ATTR_CONFIG_ENTRY_ID)
    if entry_id:
        for entry in loaded:
            if entry.entry_id == entry_id:
                return entry
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entry_not_loaded",
            translation_placeholders={"entry_id": entry_id},
        )
    if len(loaded) == 1:
        return loaded[0]
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="entry_required")


def _raise(err: JoomlaError) -> NoReturn:
    if isinstance(err, JoomlaForbiddenError):
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="forbidden") from err
    if isinstance(err, JoomlaNotFoundError):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="article_not_found") from err
    if isinstance(err, JoomlaRequestError):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="refused",
            translation_placeholders={"error": str(err)},
        ) from err
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="request_failed",
        translation_placeholders={"error": str(err)},
    ) from err


async def _create_article(call: ServiceCall) -> ServiceResponse:
    entry = _entry(call.hass, call)
    coordinator = entry.runtime_data
    fields: dict[str, Any] = {
        "title": call.data[ATTR_TITLE],
        "articletext": call.data[ATTR_TEXT],
        "catid": call.data[ATTR_CATEGORY_ID],
        "state": ARTICLE_STATES[call.data[ATTR_STATE]],
        "featured": 1 if call.data[ATTR_FEATURED] else 0,
        "language": call.data[ATTR_LANGUAGE],
        # Empty: Joomla makes it from the title (and reads the key without checking it is there).
        "alias": call.data.get(ATTR_ALIAS) or "",
    }
    if call.data.get(ATTR_NOTE):
        fields["note"] = call.data[ATTR_NOTE]
    if (access := call.data.get(ATTR_ACCESS)) is not None:
        fields["access"] = ACCESS_LEVELS.get(access, access) if isinstance(access, str) else access
    text = call.data[ATTR_TEXT]
    if image := (call.data.get(ATTR_IMAGE) or "").strip():
        if call.data[ATTR_COPY_IMAGE] and re.match(r"https?://", image, re.I):
            # A copy on the site: visitors then need not reach where the picture came from.
            copy = await _copy_image(call, coordinator.client, image)
            fields["articletext"] = text.replace(image, copy)
            image = copy
        # The intro image: the one blog and category lists show. A site path (images/x.jpg) or a full URL.
        fields["images"] = {
            "image_intro": image,
            "image_intro_alt": call.data.get(ATTR_IMAGE_ALT) or call.data[ATTR_TITLE],
            "float_intro": "",
            "image_intro_caption": "",
            "image_fulltext": "",
            "image_fulltext_alt": "",
            "float_fulltext": "",
            "image_fulltext_caption": "",
        }
    try:
        article = await coordinator.client.async_create_article(fields)
    except JoomlaError as err:
        _raise(err)
    await coordinator.async_request_refresh()
    article_id = article.get("id")
    return {
        "article_id": int(article_id) if str(article_id).isdigit() else article_id,
        "alias": article.get("alias"),
        "image": image or None,
    }


async def _copy_image(call: ServiceCall, client: Any, url: str) -> str:
    """Downloads the picture (from Home Assistant) and puts it in the site's images/<image_folder>."""
    try:
        async with async_get_clientsession(call.hass).get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            kind = resp.content_type
            if resp.status != 200 or kind not in IMAGE_TYPES:
                raise JoomlaConnectionError(f"{url} answered HTTP {resp.status} ({kind})")
            content = b""
            # To the end: a single read() returns only what has arrived so far.
            async for chunk in resp.content.iter_chunked(65536):
                content += chunk
                if len(content) > IMAGE_MAX:
                    break
    except (aiohttp.ClientError, TimeoutError) as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="image_failed", translation_placeholders={"error": str(err)}
        ) from err
    except JoomlaConnectionError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="image_failed", translation_placeholders={"error": str(err)}
        ) from err
    if len(content) > IMAGE_MAX:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="image_failed",
            translation_placeholders={"error": "larger than 10 MB"},
        )
    base = slugify(call.data.get(ATTR_ALIAS) or call.data[ATTR_TITLE]).replace("_", "-") or "picture"
    try:
        return await client.async_upload_image(call.data[ATTR_IMAGE_FOLDER], f"{base}.{IMAGE_TYPES[kind]}", content)
    except JoomlaError as err:
        _raise(err)


async def _set_article_state(call: ServiceCall) -> None:
    entry = _entry(call.hass, call)
    coordinator = entry.runtime_data
    try:
        await coordinator.client.async_update_article(
            call.data[ATTR_ARTICLE_ID], {"state": ARTICLE_STATES[call.data[ATTR_STATE]]}
        )
    except JoomlaError as err:
        _raise(err)
    await coordinator.async_request_refresh()


async def _get_article(call: ServiceCall) -> ServiceResponse:
    """One article, whole: its title, HTML (intro and full text), pictures, category and link. For an automation
    that sends it on, to Tandoor Recipes for example."""
    entry = _entry(call.hass, call)
    client = entry.runtime_data.client
    try:
        a = await client.async_get_article(call.data[ATTR_ARTICLE_ID])
    except JoomlaError as err:
        _raise(err)
    base = client.url
    article_id = _int(a.get("id"))
    catid = _int(a.get("catid")) or _int((a.get("_rel") or {}).get("category"))
    category = None
    if catid:
        try:
            category = (await client.async_get(f"content/categories/{catid}")).get("title")
        except JoomlaError:
            category = None  # the token may not read categories: the ID is enough
    intro, full = str(a.get("introtext") or ""), str(a.get("fulltext") or "")
    text = f"{intro}\n{full}".strip() if intro or full else str(a.get("text") or "")
    image_intro, image_full = _image(a.get("images"), "intro", base), _image(a.get("images"), "fulltext", base)
    return {
        "article_id": article_id,
        "title": str(a.get("title") or ""),
        "alias": str(a.get("alias") or ""),
        "text": text,
        "state": STATE_NAMES.get(_int(a.get("state")), a.get("state")),
        "featured": bool(_int(a.get("featured"))),
        "category_id": catid,
        "category": category,
        "language": a.get("language") or "*",
        "created": a.get("created"),
        "publish_up": a.get("publish_up"),
        "modified": a.get("modified"),
        "image": (image_full or image_intro or {}).get("src"),
        "image_intro": image_intro["src"] if image_intro else None,
        "image_full": image_full["src"] if image_full else None,
        "link": f"{base}/index.php?option=com_content&view=article&id={article_id}"
        + (f"&catid={catid}" if catid else ""),
    }


async def _get_articles(call: ServiceCall) -> ServiceResponse:
    """A list of articles, newest first, with what tells them apart: alias, note, state, access and dates. No text:
    get_article reads one whole."""
    entry = _entry(call.hass, call)
    client = entry.runtime_data.client
    filters: dict[str, Any] = {}
    if ATTR_CATEGORY_ID in call.data:
        filters["category"] = call.data[ATTR_CATEGORY_ID]
    if ATTR_STATE in call.data:
        filters["state"] = ARTICLE_STATES[call.data[ATTR_STATE]]
    if ATTR_SEARCH in call.data:
        filters["search"] = call.data[ATTR_SEARCH]
    try:
        items = await client.async_list_all(
            "content/articles", filters, most=call.data[ATTR_LIMIT], ordering="a.id", direction="DESC"
        )
    except JoomlaError as err:
        _raise(err)
    base = client.url
    articles = []
    for a in items:
        article_id = _int(a.get("id"))
        catid = _int(a.get("catid")) or _int((a.get("_rel") or {}).get("category"))
        access = _int(a.get("access"))
        articles.append(
            {
                "article_id": article_id,
                "title": str(a.get("title") or ""),
                "alias": str(a.get("alias") or ""),
                "note": str(a.get("note") or ""),
                "state": STATE_NAMES.get(_int(a.get("state")), a.get("state")),
                "featured": bool(_int(a.get("featured"))),
                "access": ACCESS_NAMES.get(access, access),
                "category_id": catid,
                "language": a.get("language") or "*",
                "created": a.get("created"),
                "modified": a.get("modified"),
                "publish_up": a.get("publish_up"),
                "link": f"{base}/index.php?option=com_content&view=article&id={article_id}"
                + (f"&catid={catid}" if catid else ""),
            }
        )
    return {"articles": articles}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Registers the actions (once, for every site)."""
    hass.services.async_register(
        DOMAIN,
        SERVICE_CREATE_ARTICLE,
        _create_article,
        schema=CREATE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(DOMAIN, SERVICE_SET_ARTICLE_STATE, _set_article_state, schema=STATE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_GET_ARTICLE, _get_article, schema=GET_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_GET_ARTICLES, _get_articles, schema=GET_LIST_SCHEMA, supports_response=SupportsResponse.ONLY
    )
