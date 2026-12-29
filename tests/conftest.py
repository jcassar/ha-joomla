"""Fixtures: a fake Joomla 6 site answering its Web Services API on a mocked HTTP session.

FakeJoomla answers as Joomla's API does (JSON:API documents, meta total-pages, filter[...] and page[limit]
parameters, 401/403/404 errors), from small in-memory tables.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
import math
import re
from typing import Any

import pytest
from yarl import URL



from homeassistant.const import CONF_API_TOKEN, CONF_URL, CONF_VERIFY_SSL, CONF_WEBHOOK_ID
from homeassistant.core import HomeAssistant
try:  # The newest test harness patches habluetooth.util.recover_adapter, which newer habluetooth releases dropped.
    import habluetooth.util as _habluetooth_util

    if not hasattr(_habluetooth_util, "recover_adapter"):  # pragma: no cover
        async def _recover_adapter(*args: Any, **kwargs: Any) -> bool:
            return False

        _habluetooth_util.recover_adapter = _recover_adapter
except ImportError:  # pragma: no cover
    pass
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.joomla.const import DOMAIN

SITE = "http://joomla.test"
API = f"{SITE}/api/index.php/v1/"
TOKEN = "c2hhMjU2OjQyOnRlc3Q="
WEBHOOK_ID = "joomla_test_webhook"


def joomla_time(minutes: float = 0) -> str:
    """A date as Joomla writes it (UTC, "2026-12-15 11:30:08"), minutes from now (negative: before)."""
    return (datetime.now(UTC) + timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")


# The site's home page, as Joomla's Cassiopeia template writes it: what the card takes its look from.
HOME_HTML = """<!DOCTYPE html><html><head><title>Home</title>
<style>:root {
  --headerbg: rgb(0, 0, 0);
  --headercolor: rgb(255, 255, 255);
  --btnbg: #82cfff;
  --link-color: url(javascript:alert(1));
  --footerbg: expression(alert(1));
}</style></head><body>
<header class="header container-header"><div class="navbar-brand">
<a class="brand-logo" href="/"><img src="/images/banners/logo.jpg#joomlaImage://local-images/banners/logo.jpg?width=140" alt="Cassar Farms"></a>
<div class="site-description">The   farm's
  intranet</div></div></header><main>Welcome</main></body></html>"""


def _error(status: int, title: str) -> AiohttpClientMockResponse:
    return AiohttpClientMockResponse(
        "GET", URL(API), status=status, json={"errors": [{"title": title, "code": status}]}
    )


def _resource(kind: str, item: dict[str, Any]) -> dict[str, Any]:
    """An item as Joomla's API renders it: an article's category and author are relationships, not attributes."""
    attrs = {k: v for k, v in item.items() if k != "id"}
    out: dict[str, Any] = {"type": kind, "id": str(item["id"])}
    if kind == "articles":
        rels = {}
        if "catid" in attrs:
            rels["category"] = {"data": {"type": "categories", "id": str(attrs.pop("catid"))}}
        if "created_by" in attrs:
            rels["created_by"] = {"data": {"type": "users", "id": str(attrs.pop("created_by"))}}
        out["relationships"] = rels
    out["attributes"] = attrs
    return out


class FakeJoomla:
    """A Joomla site's API, in memory."""

    def __init__(self) -> None:
        self.articles: list[dict[str, Any]] = [
            {"id": 1, "title": "Welcome", "alias": "welcome", "state": 1, "featured": 1,
             "publish_up": "2026-11-01 08:00:00", "hits": 120, "catid": 2},
            {"id": 2, "title": "Generator test on Saturday", "alias": "generator-test", "state": 1, "featured": 0,
             "publish_up": "2026-12-14 17:30:00", "hits": 7, "catid": 2},
            {"id": 3, "title": "Draft", "alias": "draft", "state": 0, "featured": 0,
             "publish_up": "2026-12-15 09:00:00", "hits": 0, "catid": 2},
            {"id": 4, "title": "Old news", "alias": "old-news", "state": 2, "featured": 0,
             "publish_up": "2025-01-01 00:00:00", "hits": 3, "catid": 2},
            {"id": 5, "title": "Spam", "alias": "spam", "state": -2, "featured": 0,
             "publish_up": "2026-01-01 00:00:00", "hits": 0, "catid": 2},
        ]
        def ago(hours: float) -> str:
            return (datetime.now(UTC) - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")

        self.users: list[dict[str, Any]] = [
            {"id": 42, "username": "homeassistant", "name": "Home Assistant", "block": 0, "activation": "",
             "registerDate": ago(24 * 300), "lastvisitDate": ago(1)},
            {"id": 43, "username": "jp", "name": "JP Cassar", "block": 0, "activation": "",
             "registerDate": ago(6), "lastvisitDate": ago(5.5)},
            {"id": 44, "username": "pending", "name": "Pending User", "block": 1, "activation": "abc123",
             "registerDate": ago(5), "lastvisitDate": None},
        ]
        self.categories: list[dict[str, Any]] = [
            {"id": 2, "title": "Uncategorised", "published": 1, "level": 1, "lft": 1},
            {"id": 8, "title": "News", "published": 1, "level": 1, "lft": 3},
            {"id": 9, "title": "Old stuff", "published": 0, "level": 1, "lft": 5},
        ]
        # The site's menus: the main one (with the home page's item) and a footer menu the card leaves out.
        link = "index.php?option=com_content&view="
        self.menu: list[dict[str, Any]] = [
            {"id": 101, "menutype": "mainmenu", "title": "Home", "type": "component", "link": f"{link}featured",
             "level": 1, "published": 1, "access": 1, "home": 1, "lft": 1, "params": {"featured_categories": [""], "menu_show": 1}},
            {"id": 102, "menutype": "mainmenu", "title": "Farming", "type": "component", "link": f"{link}featured",
             "level": 2, "published": 1, "access": 1, "home": 0, "lft": 2, "params": '{"featured_categories": ["8"]}',
             "params_on_item": True},
            {"id": 112, "menutype": "mainmenu", "title": "Not shown", "type": "component", "link": f"{link}featured",
             "level": 2, "published": 1, "access": 1, "home": 0, "lft": 3, "params": {"menu_show": 0}},
            {"id": 103, "menutype": "mainmenu", "title": "The news", "type": "component",
             "link": f"{link}category&layout=blog&id=8", "level": 1, "published": 1, "access": 2, "home": 0, "lft": 4},
            {"id": 113, "menutype": "mainmenu", "title": "Slides", "type": "component",
             "link": f"{link}category&layout=cassiopeia:carousel&id=8", "level": 1, "published": 1, "access": 1,
             "home": 0, "lft": 4, "params": '{"display_num": "5", "orderby_sec": "alpha", "carousel_interval": "7"}',
             "params_on_item": True},
            {"id": 104, "menutype": "mainmenu", "title": "About us", "type": "component",
             "link": f"{link}article&id=1", "level": 1, "published": 1, "access": 1, "home": 0, "lft": 5},
            {"id": 105, "menutype": "mainmenu", "title": "---", "type": "separator", "link": "", "level": 1,
             "published": 1, "access": 1, "home": 0, "lft": 6},
            {"id": 106, "menutype": "mainmenu", "title": "Hidden", "type": "component", "link": f"{link}featured",
             "level": 1, "published": 0, "access": 1, "home": 0, "lft": 7},
            {"id": 107, "menutype": "mainmenu", "title": "Contact", "type": "component",
             "link": "index.php?option=com_contact&view=contact&id=1", "level": 1, "published": 1, "access": 1,
             "home": 0, "lft": 8},
            {"id": 108, "menutype": "mainmenu", "title": "Weather", "type": "url", "link": "https://example.org/wx",
             "level": 1, "published": 1, "access": 1, "home": 0, "lft": 9},
            {"id": 109, "menutype": "mainmenu", "title": "Bad link", "type": "url", "link": "javascript:alert(1)",
             "level": 1, "published": 1, "access": 1, "home": 0, "lft": 10},
            {"id": 110, "menutype": "mainmenu", "title": "Everything", "type": "component", "link": f"{link}categories",
             "level": 1, "published": 1, "access": 1, "home": 0, "lft": 11},
            {"id": 111, "menutype": "mainmenu", "title": "Same as Home", "type": "alias", "link": "index.php?Itemid=",
             "level": 1, "published": 1, "access": 1, "home": 0, "lft": 12},
            {"id": 201, "menutype": "footer", "title": "Privacy", "type": "component", "link": f"{link}article&id=2",
             "level": 1, "published": 1, "access": 1, "home": 0, "lft": 20},
        ]
        # The site's modules: listed without their text, settings or pages, which are on the module alone.
        self.modules: list[dict[str, Any]] = [
            {"id": 16, "title": "Login Form", "position": "sidebar-left", "module": "mod_login", "published": 1,
             "access": 1, "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": [], "params": {}},
            {"id": 110, "title": "Welcome", "position": "main-bottom", "module": "mod_custom", "published": 1,
             "access": 1, "ordering": 1, "showtitle": 1, "assignment": 1, "assigned": ["101"],
             "content": "<p>Hello</p>", "params": '{"prepare_content":"0"}'},
            {"id": 1, "title": "Main Menu", "position": "sidebar-right", "module": "mod_menu", "published": 1,
             "access": 1, "ordering": 2, "showtitle": 0, "assignment": -1, "assigned": [-104],
             "params": {"menutype": "mainmenu", "startLevel": "1", "endLevel": "0"}},
            {"id": 20, "title": "Latest", "position": "sidebar-right", "module": "mod_articles_latest", "published": 1,
             "access": 2, "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": [],
             "params": {"count": "3", "catid": ["8"], "show_featured": ""}},
            {"id": 21, "title": "Footer", "position": "footer", "module": "mod_footer", "published": 1, "access": 1,
             "ordering": 1, "showtitle": 0, "assignment": 0, "assigned": [], "params": {}},
            {"id": 22, "title": "Nowhere", "position": "sidebar-left", "module": "mod_custom", "published": 1,
             "access": 1, "ordering": 2, "showtitle": 1, "assignment": "-", "assigned": [], "content": "x"},
            {"id": 23, "title": "Off", "position": "sidebar-left", "module": "mod_custom", "published": 0,
             "access": 1, "ordering": 3, "showtitle": 1, "assignment": 0, "assigned": [], "content": "x"},
            {"id": 24, "title": "Later", "position": "top-a", "module": "mod_custom", "published": 1, "access": 1,
             "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": [], "content": "x",
             "publish_up": joomla_time(60)},
            {"id": 25, "title": "Debug", "position": "debug", "module": "mod_custom", "published": 1, "access": 1,
             "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": [], "content": "x"},
            {"id": 26, "title": "Weather", "position": "bottom-a", "module": "mod_weather", "published": 1,
             "access": 1, "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": []},
            {"id": 27, "title": "Gone", "position": "bottom-b", "module": "mod_custom", "published": 1,
             "access": 1, "ordering": 1, "showtitle": 1, "assignment": 0, "assigned": [], "content": "x"},
        ]
        self.config: dict[str, Any] = {"offline": False, "sitename": "Cassar Farms", "debug": False, "caching": 0}
        self.version = "6.2.2"
        self.token = TOKEN
        self.token_ok = True
        self.down = False
        self.status: dict[str, int] = {}  # section ("articles", "users", "config", "extensions") -> forced status
        self.requests: list[tuple[str, str, Any]] = []
        self.next_id = 100
        self.media: dict[str, str | None] = {}  # "local-images:/x/y.jpg" -> base64 content (None for a folder)

    # ---- helpers -------------------------------------------------------------------------------------------------

    def _list(self, method: str, url: URL, items: list[dict[str, Any]], kind: str) -> AiohttpClientMockResponse:
        limit = int(url.query.get("page[limit]", 20)) or 20
        offset = int(url.query.get("page[offset]", 0))
        pages = math.ceil(len(items) / limit)
        data = [_resource(kind, item) for item in items[offset : offset + limit]]
        return AiohttpClientMockResponse(method, url, json={"data": data, "meta": {"total-pages": pages}})

    def _articles(self, url: URL) -> list[dict[str, Any]]:
        q = url.query
        items = list(self.articles)
        if "filter[state]" in q:
            items = [a for a in items if a["state"] == int(q["filter[state]"])]
        else:
            items = [a for a in items if a["state"] in (0, 1)]
        if "filter[featured]" in q:
            items = [a for a in items if a["featured"] == int(q["filter[featured]"])]
        if "filter[category]" in q:
            items = [a for a in items if a.get("catid") == int(q["filter[category]"])]
        if "filter[search]" in q:
            items = [a for a in items if q["filter[search]"].lower() in a["title"].lower()]
        if q.get("list[ordering]") == "a.id":
            items.sort(key=lambda a: a["id"], reverse=q.get("list[direction]", "").upper() == "DESC")
        if q.get("list[ordering]") == "a.publish_up":
            items.sort(key=lambda a: a["publish_up"], reverse=q.get("list[direction]", "").upper() == "DESC")
        return items

    def _users(self, url: URL) -> list[dict[str, Any]]:
        q = url.query
        items = list(self.users)
        if "filter[state]" in q:
            items = [u for u in items if u["block"] == int(q["filter[state]"])]
        if q.get("filter[active]") == "1":
            items = [u for u in items if u["activation"] not in ("", "0")]
        for key, field in (("filter[registrationDateStart]", "registerDate"),
                           ("filter[lastVisitDateStart]", "lastvisitDate")):
            if key in q:
                # Joomla's own check: RFC 3339, with its offset (a "+" that arrives as a space is refused).
                since = datetime.strptime(q[key], "%Y-%m-%dT%H:%M:%S%z").strftime("%Y-%m-%d %H:%M:%S")
                items = [u for u in items if u[field] and u[field] >= since]
        return items

    # ---- the API -------------------------------------------------------------------------------------------------

    async def handle(self, method: str, url: URL, data: Any) -> AiohttpClientMockResponse:
        """One request to /api/index.php/v1/..."""
        self.requests.append((method.upper(), str(url), data))
        if self.down:
            return AiohttpClientMockResponse(method, url, exc=__import__("aiohttp").ClientConnectionError("down"))
        if not self.token_ok:
            return _error(HTTPStatus.UNAUTHORIZED, "Forbidden")
        path = url.path.split("/api/index.php/v1/", 1)[1]
        section = {
            "content": "articles",
            "users": "users",
            "config": "config",
            "extensions": "extensions",
            "menus": "menus",
            "modules": "modules",
            "media": "media",
        }.get(path.split("/", 1)[0], "")
        if section in self.status:
            return _error(self.status[section], "Not allowed" if self.status[section] == 403 else "Not found")
        method = method.upper()
        if path == "content/articles" and method == "GET":
            return self._list(method, url, self._articles(url), "articles")
        if path == "media/files" and method == "POST":
            if data["path"] in self.media:
                # As Joomla 5 answers it.
                return _error(HTTPStatus.BAD_REQUEST, f"File exists and overwriting not requested: {data['path']}")
            self.media[data["path"]] = data.get("content")
            return AiohttpClientMockResponse(method, url, json={"data": {"type": "media", "attributes": {}}})
        if path == "content/articles" and method == "POST":
            if not str(data.get("title", "")).strip() or not data.get("catid"):
                return _error(HTTPStatus.BAD_REQUEST, "Field required: Title")
            article = {"id": self.next_id, "title": data["title"], "alias": data.get("alias") or "new-article",
                       "state": data.get("state", 1), "featured": data.get("featured", 0),
                       "publish_up": joomla_time(), "hits": 0, "catid": data["catid"]}
            self.next_id += 1
            self.articles.append(article)
            return AiohttpClientMockResponse(
                method, url, json={"data": {"type": "articles", "id": str(article["id"]),
                                            "attributes": {k: v for k, v in article.items() if k != "id"}}}
            )
        if (m := re.fullmatch(r"content/articles/(\d+)", path)) and method == "GET":
            for article in self.articles:
                if article["id"] == int(m.group(1)):
                    return AiohttpClientMockResponse(method, url, json={"data": _resource("articles", article)})
            return _error(HTTPStatus.NOT_FOUND, "Resource not found")
        if (m := re.fullmatch(r"content/articles/(\d+)", path)) and method == "PATCH":
            for article in self.articles:
                if article["id"] == int(m.group(1)):
                    article.update(data)
                    return AiohttpClientMockResponse(method, url, json={"data": {"id": m.group(1)}})
            return _error(HTTPStatus.NOT_FOUND, "Resource not found")
        if (m := re.fullmatch(r"content/categories/(\d+)", path)) and method == "GET":
            for category in self.categories:
                if category["id"] == int(m.group(1)):
                    return AiohttpClientMockResponse(method, url, json={"data": _resource("categories", category)})
            return _error(HTTPStatus.NOT_FOUND, "Resource not found")
        if path == "content/categories" and method == "GET":
            return self._list(method, url, self.categories, "categories")
        if path == "menus/site/items" and method == "GET":
            # Joomla 6 lists the parameters; an item marked "params_on_item" only has them on the item alone.
            items = [{k: v for k, v in i.items() if k not in ("params_on_item",) and not (k == "params" and
                      i.get("params_on_item"))} for i in sorted(self.menu, key=lambda i: i["lft"])]
            return self._list(method, url, items, "items")
        if (m := re.fullmatch(r"menus/site/items/(\d+)", path)) and method == "GET":
            for item in self.menu:
                if item["id"] == int(m.group(1)):
                    return AiohttpClientMockResponse(method, url, json={"data": _resource("items", item)})
            return _error(HTTPStatus.NOT_FOUND, "Resource not found")
        if path == "modules/site" and method == "GET":
            listed = ("id", "title", "position", "module", "published", "access", "ordering", "publish_up")
            return self._list(method, url, [{k: m[k] for k in listed if k in m} for m in self.modules], "modules")
        if (m := re.fullmatch(r"modules/site/(\d+)", path)) and method == "GET":
            if m.group(1) == "27":
                return _error(HTTPStatus.NOT_FOUND, "Resource not found")
            for module in self.modules:
                if module["id"] == int(m.group(1)):
                    return AiohttpClientMockResponse(method, url, json={"data": _resource("modules", module)})
            return _error(HTTPStatus.NOT_FOUND, "Resource not found")
        if path == "users" and method == "GET":
            return self._list(method, url, self._users(url), "users")
        if path == "config/application" and method == "GET":
            items = [{"id": None, **{k: v}} for k, v in self.config.items()]
            limit = int(url.query.get("page[limit]", 20))
            return AiohttpClientMockResponse(
                method, url,
                json={"data": [{"type": "application", "attributes": {k: v for k, v in i.items() if k != "id"}}
                               for i in items[:limit]],
                      "meta": {"total-pages": math.ceil(len(items) / limit)}},
            )
        if path == "config/application" and method == "PATCH":
            self.config.update(data)
            return AiohttpClientMockResponse(method, url, status=HTTPStatus.OK, json={"data": []})
        if path == "extensions" and method == "GET":
            assert url.query.get("core") == "true" and url.query.get("type") == "file"
            return self._list(method, url, [{"id": 239, "name": "files_joomla", "version": self.version}], "manage")
        return _error(HTTPStatus.NOT_FOUND, "Resource not found")


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Loads custom_components/ in every test."""


@pytest.fixture
def joomla(aioclient_mock: AiohttpClientMocker) -> FakeJoomla:
    """The fake site, answering every method on its API."""
    fake = FakeJoomla()
    pattern = re.compile(r"^" + re.escape(API))
    for verb in ("get", "post", "patch"):
        getattr(aioclient_mock, verb)(pattern, side_effect=fake.handle)
    aioclient_mock.get(f"{SITE}/", text=HOME_HTML)
    return fake


def entry_data(**kw: Any) -> dict[str, Any]:
    data = {CONF_URL: SITE, CONF_API_TOKEN: TOKEN, CONF_VERIFY_SSL: True, CONF_WEBHOOK_ID: WEBHOOK_ID}
    data.update(kw)
    return data


@pytest.fixture
def config_entry() -> MockConfigEntry:
    """The entry for the fake site (not added to hass yet)."""
    return MockConfigEntry(domain=DOMAIN, title="Cassar Farms", unique_id=SITE, data=entry_data())


@pytest.fixture
async def setup_integration(
    hass: HomeAssistant, joomla: FakeJoomla, config_entry: MockConfigEntry
) -> MockConfigEntry:
    """The integration set up against the fake site."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
