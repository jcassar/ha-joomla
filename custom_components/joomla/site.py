"""The public site, as the Joomla card (frontend/joomla-card.js) shows it: the newest articles on the site now, their
categories and authors, and the site's look (logo, tagline, colours).

The articles, categories and users come from the API with the token. The look comes from the site's home page, read
as any visitor's browser reads it (no token sent): Joomla's own Cassiopeia template, and templates built on it, set
the logo, the tagline and the colours there. Read on demand when a card asks, and kept for a minute.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from html.parser import HTMLParser
import json
import re
import time
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qs, urljoin, urlsplit

from homeassistant.util import dt as dt_util

from .api import JoomlaAuthError, JoomlaClient, JoomlaError
from .const import LOGGER, SITE_ARTICLES, SITE_CACHE_SECONDS, SITE_TEXT_MAX
from .coordinator import online, parse_time

if TYPE_CHECKING:
    from .coordinator import JoomlaCoordinator

# The colour variables the card takes from the site: Cassiopeia's own, and those of templates built on it.
COLOR_VARS = (
    "headerbg", "headercolor", "footerbg", "footercolor", "body-bg", "body-color", "link-color", "link-hover-color",
    "btnbg", "btncolor", "btnbgh", "btncolorh", "cassiopeia-color-primary", "cassiopeia-color-link",
    "cassiopeia-color-hover",
)  # fmt: skip
# A colour value the card may use: a hex colour, rgb()/rgba()/hsl() with numbers, or a plain name. Anything else
# (url(), var(), expressions) is left out.
_COLOR = re.compile(r"^(#[0-9a-fA-F]{3,8}|(rgb|rgba|hsl|hsla)\(\s*[0-9.,%\s/]+\)|[a-zA-Z]{3,20})$")
# Elements with no end tag: they open nothing, so they do not count in the nesting.
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_VAR = re.compile(r"--([a-z0-9-]+)\s*:\s*([^;{}]+?)\s*(?:;|})")


class _HomePage(HTMLParser):
    """Picks the logo, the tagline, the title and the colour variables out of a Cassiopeia home page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.logo: dict[str, str] | None = None
        self.description = ""
        self.colors: dict[str, str] = {}
        self._in_brand = 0
        self._in_description = 0
        self._in_style = False
        self._style: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        classes = a.get("class", "").split()
        if tag not in _VOID:
            if self._in_brand:
                self._in_brand += 1
            if self._in_description:
                self._in_description += 1
        if "brand-logo" in classes or "navbar-brand" in classes:
            self._in_brand = max(self._in_brand, 1)
        if "site-description" in classes:
            self._in_description = 1
        if tag == "img" and self._in_brand and self.logo is None and a.get("src"):
            self.logo = {"src": a["src"], "alt": a.get("alt", "")}
        if tag == "style":
            self._in_style = True

    def handle_endtag(self, tag: str) -> None:
        if tag in _VOID:
            return
        if self._in_brand:
            self._in_brand -= 1
        if self._in_description:
            self._in_description -= 1
        if tag == "style":
            self._in_style = False

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self._in_description:
            self.description += data
        if self._in_style:
            self._style.append(data)

    def close(self) -> None:
        super().close()
        for name, value in _VAR.findall("".join(self._style)):
            if name in COLOR_VARS and _COLOR.match(value.strip()):
                self.colors.setdefault(name, value.strip())


def parse_home_page(html: str, base: str) -> dict[str, Any]:
    """The look of a site from its home page's HTML: logo (absolute URL), tagline and colours."""
    page = _HomePage()
    try:
        page.feed(html)
        page.close()
    except Exception:  # noqa: BLE001 - a broken page only loses its look
        LOGGER.debug("The site's home page could not be read for its look", exc_info=True)
    logo = None
    if page.logo and (src := _absolute(page.logo["src"], base)):
        logo = {"src": src, "alt": page.logo["alt"][:200]}
    return {
        "logo": logo,
        "description": " ".join(page.description.split())[:300],
        "colors": page.colors,
    }


def _absolute(src: str, base: str) -> str | None:
    """A site path ("images/x.jpg#joomlaImage://...") as an absolute http(s) URL; None for anything else."""
    src = src.split("#", 1)[0].strip()
    if not src:
        return None
    url = urljoin(base.rstrip("/") + "/", src)
    return url if url.startswith(("http://", "https://")) else None


def _image(images: Any, key: str, base: str) -> dict[str, str] | None:
    """An article's intro or full image ({"src", "alt"}) from its "images" field (JSON text or an object)."""
    if isinstance(images, str):
        try:
            images = json.loads(images)
        except ValueError:
            return None
    if not isinstance(images, dict):
        return None
    src = _absolute(str(images.get(f"image_{key}") or ""), base)
    if not src:
        return None
    return {"src": src, "alt": str(images.get(f"image_{key}_alt") or "")[:300]}


def _iso(value: Any) -> str | None:
    parsed = parse_time(value)
    return parsed.isoformat() if parsed else None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _article(a: dict[str, Any], base: str, categories: dict[int, dict[str, Any]], authors: dict[int, str]) -> dict:
    rel = a.get("_rel") or {}
    catid = _int(a.get("catid")) or _int(rel.get("category"))
    author_id = _int(a.get("created_by")) or _int(rel.get("created_by"))
    category = categories.get(catid or -1)
    return {
        "id": _int(a.get("id")),
        "title": str(a.get("title") or ""),
        "alias": str(a.get("alias") or ""),
        "featured": bool(_int(a.get("featured"))),
        "catid": catid,
        "category": category["title"] if category else None,
        "access": _int(a.get("access")),
        "language": str(a.get("language") or "*"),
        "published": _iso(a.get("publish_up")) or _iso(a.get("created")),
        "modified": _iso(a.get("modified")),
        "author": str(a.get("created_by_alias") or "") or authors.get(author_id or -1) or None,
        "hits": _int(a.get("hits")) or 0,
        "intro": str(a.get("introtext") or "")[:SITE_TEXT_MAX],
        "full": str(a.get("fulltext") or "")[:SITE_TEXT_MAX],
        "image_intro": _image(a.get("images"), "intro", base),
        "image_full": _image(a.get("images"), "fulltext", base),
        "link": f"{base}/index.php?option=com_content&view=article&id={_int(a.get('id'))}"
        + (f"&catid={catid}" if catid else ""),
    }


def _query(link: str) -> dict[str, str]:
    """The query of a menu item's link (index.php?option=com_content&view=category&id=8)."""
    return {k: v[0] for k, v in parse_qs(urlsplit(link).query).items() if v}


def _menu_target(item: dict[str, Any], base: str) -> dict[str, Any] | None:
    """What a menu item opens, in the card's terms; None for what is not a link (separator, heading)."""
    kind = str(item.get("type") or "")
    link = str(item.get("link") or "")
    if kind in ("separator", "heading", "container"):
        return None
    if kind == "url":
        url = _absolute(link, base)
        return {"kind": "link", "url": url} if url else None
    if kind == "alias":
        return None  # points at another item, which the menu shows itself
    query = _query(link)
    if query.get("option") == "com_content":
        view = query.get("view")
        if view == "featured":
            return {"kind": "featured"}
        if view == "category" and _int(query.get("id")):
            target: dict[str, Any] = {"kind": "category", "target": _int(query.get("id"))}
            # A template's own layout is "template:layout"; the carousel is ha-tandoor's Category Carousel.
            if str(query.get("layout") or "").rsplit(":", 1)[-1] == "carousel":
                target["carousel"] = {}
            return target
        if view == "article" and _int(query.get("id")):
            return {"kind": "article", "target": _int(query.get("id"))}
        if view == "categories":
            return {"kind": "all"}
    # Another component (contacts, users, a form...): opened on the site itself.
    return {"kind": "link", "url": f"{base}/index.php?Itemid={_int(item.get('id'))}"}


CAROUSEL_ORDERS = ("rdate", "date", "alpha", "order", "random")


def _carousel(params: dict[str, Any]) -> dict[str, Any]:
    """A Category Carousel menu item's settings: slides (1 to 100, 20), order (newest first) and seconds per slide
    (2 to 60, 10), as carousel.xml in ha-tandoor's Joomla guide sets them."""
    order = str(params.get("orderby_sec") or "rdate")
    return {
        "slides": min(max(_int(params.get("display_num")) or 20, 1), 100),
        "order": order if order in CAROUSEL_ORDERS else "rdate",
        "seconds": min(max(_int(params.get("carousel_interval")) or 10, 2), 60),
    }


def _id_list(value: Any) -> list[int]:
    """A menu item parameter holding category IDs: a list, one ID, or a comma-separated string."""
    if isinstance(value, list):
        values = value
    elif isinstance(value, (int, str)):
        values = str(value).split(",")
    else:
        values = []
    return [n for v in values if (n := _int(str(v).strip()))]


def _params(value: Any) -> dict[str, Any] | None:
    """A menu item's parameters, an object or its JSON text; None when not given."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value if isinstance(value, dict) else None


async def _read_menus(client: JoomlaClient, base: str) -> tuple[str | None, dict[str, list[dict[str, Any]]]]:
    """The site's menus, each as its items in their order (published, with what each opens), and which one is the
    main menu (the one holding the home page's item). Empty when the token may not read the menus."""
    items = await client.async_list("menus/site/items", limit=500, ordering="a.lft", direction="ASC")
    items = [i for i in items if _int(i.get("published")) == 1]
    home = next((i for i in items if _int(i.get("home")) == 1), None)
    menus: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        params = _params(item.get("params"))
        if params is not None and _int(params.get("menu_show")) == 0:
            continue  # "Display in Menu: No": the site does not show it
        target = _menu_target(item, base)
        if target is None:
            continue
        if target["kind"] == "featured":
            # Which categories a Featured Articles item shows is in its parameters: in the list (Joomla 6), else on
            # the item alone.
            if params is None:
                full = await _optional(client.async_get(f"menus/site/items/{_int(item.get('id'))}"), {})
                params = _params(full.get("params"))
            target["categories"] = _id_list((params or {}).get("featured_categories"))
        if "carousel" in target:
            # How many slides, in which order, how long each: in the item's parameters (its Carousel tab).
            if params is None or "display_num" not in params:
                full = await _optional(client.async_get(f"menus/site/items/{_int(item.get('id'))}"), {})
                params = _params(full.get("params")) or params
            target["carousel"] = _carousel((params or {}))
        menus.setdefault(str(item.get("menutype") or ""), []).append({
            "id": _int(item.get("id")),
            "title": str(item.get("title") or ""),
            "level": _int(item.get("level")) or 1,
            "access": _int(item.get("access")),
            "home": _int(item.get("home")) == 1,
            **target,
        })
    return (str(home.get("menutype")) if home is not None else None), menus


# Module types the card draws itself; any other is shown by its title, with a link to the site.
MODULE_KINDS = {
    "mod_custom": "custom",
    "mod_menu": "menu",
    "mod_login": "login",
    "mod_articles_latest": "latest",
    "mod_articles_popular": "popular",
    "mod_articles_category": "latest",
    "mod_articles_news": "news",
    "mod_articles": "latest",
}
# Positions the card has no place for (the template's own, or Joomla's debug output).
MODULE_SKIP = {"debug", "error-403", "error-404", "error-500", "offline"}
# Module types that draw nothing the card can show (the footer's own line, breadcrumbs, search boxes...).
MODULE_TYPES_SKIP = {"mod_footer", "mod_breadcrumbs", "mod_finder", "mod_search", "mod_languages"}


def _module(item: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """A site module as the card draws it: where, for whom, on which pages and what. None when it is not shown."""
    if _int(item.get("published")) != 1 or not online(item, now):
        return None
    position = str(item.get("position") or "")
    kind_name = str(item.get("module") or "")
    if not position or position in MODULE_SKIP or kind_name in MODULE_TYPES_SKIP:
        return None
    params = _params(item.get("params")) or {}
    # Which pages: assignment 0 all, 1 only the assigned menu items, -1 all but them; "-" (or nothing) none.
    assignment = item.get("assignment")
    assigned = sorted({abs(n) for v in (item.get("assigned") or []) if (n := _int(v))})
    if assignment in ("-", None, ""):
        return None
    pages = {0: "all", 1: "only", -1: "except"}.get(_int(assignment), "all")
    kind = MODULE_KINDS.get(kind_name, "other")
    module: dict[str, Any] = {
        "id": _int(item.get("id")),
        "title": str(item.get("title") or ""),
        "show_title": _int(item.get("showtitle")) != 0,
        "position": position,
        "ordering": _int(item.get("ordering")) or 0,
        "access": _int(item.get("access")),
        "pages": pages,
        "assigned": assigned,
        "kind": kind,
    }
    if kind == "custom":
        module["html"] = str(item.get("content") or "")[:SITE_TEXT_MAX]
    elif kind == "menu":
        module["menutype"] = str(params.get("menutype") or "")
        module["start_level"] = _int(params.get("startLevel")) or 1
        module["end_level"] = _int(params.get("endLevel")) or 0
    elif kind in ("latest", "popular", "news"):
        module["count"] = _int(params.get("count")) or 5
        module["categories"] = _id_list(params.get("catid"))
        module["featured"] = str(params.get("show_featured") or "")
    return module


async def _read_modules(client: JoomlaClient) -> list[dict[str, Any]]:
    """The site's modules the card can place, in their order: what each shows is on the module alone (its text,
    its settings, its pages), read for the published ones."""
    listed = await client.async_list("modules/site", limit=200, ordering="a.ordering", direction="ASC")
    wanted = [
        m for m in listed
        if _int(m.get("published")) == 1 and str(m.get("position") or "") not in ("", *MODULE_SKIP)
        and str(m.get("module") or "") not in MODULE_TYPES_SKIP
    ]
    items = await asyncio.gather(
        *(_optional(client.async_get(f"modules/site/{_int(m.get('id'))}"), None) for m in wanted)
    )
    now = dt_util.utcnow()
    modules = []
    for listed_item, item in zip(wanted, items, strict=True):
        if item is None:
            continue
        module = _module({**listed_item, **item}, now)
        if module is not None:
            modules.append(module)
    modules.sort(key=lambda m: (m["position"], m["ordering"]))
    return modules


async def _optional(coro: Any, default: Any) -> Any:
    """A part of the site the token may not read (403/404) or that fails: left out, the rest is still shown."""
    try:
        return await coro
    except JoomlaAuthError:
        raise
    except JoomlaError as err:
        LOGGER.debug("Left out of the Joomla card: %s", err)
        return default


async def _read_site(coordinator: JoomlaCoordinator) -> dict[str, Any]:
    client: JoomlaClient = coordinator.client
    base = client.url
    articles, categories, users, home, (main_menu, menus), modules = await asyncio.gather(
        client.async_list(
            "content/articles", {"state": 1}, limit=SITE_ARTICLES, ordering="a.publish_up", direction="DESC"
        ),
        _optional(client.async_list("content/categories", limit=200, ordering="a.lft", direction="ASC"), []),
        _optional(client.async_list("users", limit=200), []),
        _optional(client.async_get_page(), ""),
        _optional(_read_menus(client, base), (None, {})),
        _optional(_read_modules(client), []),
    )
    cats = {
        cid: {"id": cid, "title": str(c.get("title") or ""), "level": _int(c.get("level")) or 1}
        for c in categories
        if (cid := _int(c.get("id"))) is not None and _int(c.get("published")) == 1
    }
    authors = {uid: str(u.get("name") or "") for u in users if (uid := _int(u.get("id"))) is not None}
    now = dt_util.utcnow()
    shown = []
    # Why published articles are not shown, as counts: the card's footer tells, so a missing article is explained.
    left_out = {"scheduled": 0, "expired": 0, "category": 0}
    for raw in articles:
        if not online(raw, now):
            up = parse_time(raw.get("publish_up"))
            left_out["scheduled" if up and up > now else "expired"] += 1
            continue
        article = _article(raw, base, cats, authors)
        # An article of an unpublished category is not on the site either (when the categories can be read).
        if cats and article["catid"] not in cats:
            left_out["category"] += 1
            continue
        shown.append(article)
    used = {a["catid"] for a in shown}
    data = coordinator.data
    return {
        "entry_id": coordinator.config_entry.entry_id,
        "title": (data.site_name if data else None) or coordinator.config_entry.title,
        "url": base,
        **parse_home_page(home, base),
        "categories": [c for c in cats.values() if c["id"] in used],
        "menu": menus.get(main_menu or "", []),
        "menus": menus,
        "main_menu": main_menu,
        "modules": modules,
        "articles": shown,
        "left_out": left_out,
    }


async def async_get_site(coordinator: JoomlaCoordinator, refresh: bool = False) -> dict[str, Any]:
    """The site for the card: read again after a minute, or when asked (a content event came in)."""
    cached = coordinator.site_cache
    if cached and not refresh and time.monotonic() - cached[0] < SITE_CACHE_SECONDS:
        return cached[1]
    site = await _read_site(coordinator)
    coordinator.site_cache = (time.monotonic(), site)
    return site
