"""The Joomla card: the public site it shows (joomla/site), the site's look from its home page, and its registration.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.joomla.api import JoomlaConnectionError
from custom_components.joomla.const import CARD_URL
from custom_components.joomla.frontend import CARD_FILE, async_register_card
from custom_components.joomla import site as site_module
from custom_components.joomla.site import parse_home_page

from .conftest import HOME_HTML, SITE, FakeJoomla, joomla_time


async def _site(client, **kw) -> dict:
    await client.send_json_auto_id({"type": "joomla/site", **kw})
    msg = await client.receive_json()
    assert msg["success"], msg
    return msg["result"]


async def test_site(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    joomla: FakeJoomla,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """The articles on the site now, newest first, with their category, author, text and pictures; the look."""
    joomla.articles += [
        {"id": 20, "title": "Harvest", "alias": "harvest", "state": 1, "featured": 1, "access": 1,
         "publish_up": joomla_time(-60), "created": joomla_time(-90), "hits": 9, "catid": 8, "created_by": 43,
         "created_by_alias": "", "introtext": "<p>Intro <b>bold</b></p>", "fulltext": "<p>More</p>",
         "images": '{"image_intro":"images/harvest.jpg#joomlaImage://local-images/harvest.jpg?width=800",'
                   '"image_intro_alt":"Wheat","image_fulltext":"https://cdn.example/big.jpg","image_fulltext_alt":""}'},
        {"id": 21, "title": "By alias", "alias": "alias", "state": 1, "featured": 0, "access": 2,
         "publish_up": joomla_time(-30), "hits": 0, "catid": 2, "created_by": 42, "created_by_alias": "The Farm",
         "introtext": "x", "fulltext": "", "images": {"image_intro": "javascript:alert(1)"}},
        {"id": 22, "title": "Soon", "alias": "soon", "state": 1, "featured": 0,
         "publish_up": joomla_time(60), "catid": 2},
        {"id": 24, "title": "Ended", "alias": "ended", "state": 1, "featured": 0,
         "publish_up": joomla_time(-60), "publish_down": joomla_time(-5), "catid": 2},
        {"id": 23, "title": "Hidden category", "alias": "hidden", "state": 1, "featured": 0,
         "publish_up": joomla_time(-10), "catid": 9},
    ]
    client = await hass_ws_client(hass)
    site = await _site(client)

    assert site["title"] == "Cassar Farms"
    assert site["url"] == SITE
    assert site["logo"] == {"src": f"{SITE}/images/banners/logo.jpg", "alt": "Cassar Farms"}
    assert site["description"] == "The farm's intranet"
    # Only plain colour values: url() and expression() are left out.
    assert site["colors"] == {"headerbg": "rgb(0, 0, 0)", "headercolor": "rgb(255, 255, 255)", "btnbg": "#82cfff"}
    assert site["content_entity"] == "event.cassar_farms_content"

    titles = [a["title"] for a in site["articles"]]
    assert titles == ["By alias", "Harvest", "Generator test on Saturday", "Welcome"]  # not scheduled, not hidden
    harvest = site["articles"][1]
    assert harvest["category"] == "News"
    assert harvest["catid"] == 8
    assert harvest["author"] == "JP Cassar"
    assert harvest["featured"] is True
    assert harvest["access"] == 1
    assert harvest["intro"] == "<p>Intro <b>bold</b></p>"
    assert harvest["full"] == "<p>More</p>"
    assert harvest["image_intro"] == {"src": f"{SITE}/images/harvest.jpg", "alt": "Wheat"}
    assert harvest["image_full"] == {"src": "https://cdn.example/big.jpg", "alt": ""}
    assert harvest["link"] == f"{SITE}/index.php?option=com_content&view=article&id=20&catid=8"
    by_alias = site["articles"][0]
    assert by_alias["author"] == "The Farm"
    assert by_alias["image_intro"] is None  # not an http(s) address
    assert site["left_out"] == {"scheduled": 1, "expired": 1, "category": 1}
    # Only the categories that have an article shown, in the site's order.
    assert [c["title"] for c in site["categories"]] == ["Uncategorised", "News"]
    # The site's main menu, in its order: what each item opens. Not the unpublished one, the separator, the alias,
    # a javascript: link or the footer menu's.
    assert site["menu"] == [
        {"id": 101, "title": "Home", "level": 1, "access": 1, "home": True, "kind": "featured", "categories": []},
        {"id": 102, "title": "Farming", "level": 2, "access": 1, "home": False, "kind": "featured",
         "categories": [8]},
        {"id": 103, "title": "The news", "level": 1, "access": 2, "home": False, "kind": "category", "target": 8},
        {"id": 113, "title": "Slides", "level": 1, "access": 1, "home": False, "kind": "category", "target": 8,
         "carousel": {"slides": 5, "order": "alpha", "seconds": 7}},
        {"id": 104, "title": "About us", "level": 1, "access": 1, "home": False, "kind": "article", "target": 1},
        {"id": 107, "title": "Contact", "level": 1, "access": 1, "home": False, "kind": "link",
         "url": f"{SITE}/index.php?Itemid=107"},
        {"id": 108, "title": "Weather", "level": 1, "access": 1, "home": False, "kind": "link",
         "url": "https://example.org/wx"},
        {"id": 110, "title": "Everything", "level": 1, "access": 1, "home": False, "kind": "all"},
    ]
    assert site["main_menu"] == "mainmenu"
    assert [i["title"] for i in site["menus"]["footer"]] == ["Privacy"]
    # The modules the card places, by position then order: not the unpublished, unassigned, scheduled, debug or
    # footer-line ones, nor one that cannot be read.
    assert site["modules"] == [
        {"id": 26, "title": "Weather", "show_title": True, "position": "bottom-a", "ordering": 1, "access": 1,
         "pages": "all", "assigned": [], "kind": "other"},
        {"id": 110, "title": "Welcome", "show_title": True, "position": "main-bottom", "ordering": 1, "access": 1,
         "pages": "only", "assigned": [101], "kind": "custom", "html": "<p>Hello</p>"},
        {"id": 16, "title": "Login Form", "show_title": True, "position": "sidebar-left", "ordering": 1, "access": 1,
         "pages": "all", "assigned": [], "kind": "login"},
        {"id": 20, "title": "Latest", "show_title": True, "position": "sidebar-right", "ordering": 1, "access": 2,
         "pages": "all", "assigned": [], "kind": "latest", "count": 3, "categories": [8], "featured": ""},
        {"id": 1, "title": "Main Menu", "show_title": False, "position": "sidebar-right", "ordering": 2,
         "access": 1, "pages": "except", "assigned": [104], "kind": "menu", "menutype": "mainmenu",
         "start_level": 1, "end_level": 0},
    ]


async def test_site_cache(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    joomla: FakeJoomla,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Read again after a minute, or at once when the card asks (a content event came in)."""
    client = await hass_ws_client(hass)
    first = await _site(client)
    joomla.articles.append({"id": 30, "title": "Fresh", "alias": "fresh", "state": 1, "featured": 0,
                            "publish_up": joomla_time(-1), "catid": 2})
    assert await _site(client) == first
    fresh = await _site(client, refresh=True)
    assert fresh["articles"][0]["title"] == "Fresh"


async def test_site_parts_left_out(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    joomla: FakeJoomla,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """No users (a Manager's token without them) and no home page: the articles are still shown."""
    joomla.status["users"] = 403
    joomla.status["menus"] = 403
    joomla.status["modules"] = 403
    client = await hass_ws_client(hass)
    with patch(
        "custom_components.joomla.api.JoomlaClient.async_get_page", side_effect=JoomlaConnectionError("HTTP 500")
    ):
        site = await _site(client, refresh=True)
    assert site["logo"] is None
    assert site["colors"] == {}
    assert site["articles"][0]["title"] == "Generator test on Saturday"
    assert site["articles"][0]["author"] is None
    assert site["menu"] == []  # the card makes its menu of the categories
    assert site["modules"] == []
    assert site["main_menu"] is None


async def test_site_errors(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    joomla: FakeJoomla,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """An unknown site, and a site that cannot be read, are errors the card shows."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "joomla/site", "site": "nope"})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"

    assert (await _site(client, site="Cassar Farms"))["title"] == "Cassar Farms"
    assert (await _site(client, site=setup_integration.entry_id))["title"] == "Cassar Farms"

    joomla.down = True
    await client.send_json_auto_id({"type": "joomla/site", "refresh": True})
    msg = await client.receive_json()
    assert not msg["success"]
    assert msg["error"]["code"] == "joomla_error"

    await hass.config_entries.async_unload(setup_integration.entry_id)
    await client.send_json_auto_id({"type": "joomla/site"})
    msg = await client.receive_json()
    assert msg["error"]["code"] == "not_found"


def test_parse_home_page() -> None:
    """The look of a page, and of a page that has none."""
    look = parse_home_page(HOME_HTML, SITE)
    assert look["logo"]["src"] == f"{SITE}/images/banners/logo.jpg"
    assert parse_home_page("", SITE) == {"logo": None, "description": "", "colors": {}}
    assert parse_home_page("<img src='/x.png'><div class='navbar-brand'><span>Site</span></div>", SITE)["logo"] is None
    odd = parse_home_page("<div class='brand-logo'><img src='data:image/png;base64,AAAA'></div><style>", SITE)
    assert odd["logo"] is None


async def test_card_registration(hass: HomeAssistant) -> None:
    """The card's file is served and loaded in every dashboard, with the version in its URL."""
    assert CARD_FILE.is_file()
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await async_register_card(hass)
    [[paths], _] = hass.http.async_register_static_paths.call_args
    assert paths[0].url_path == CARD_URL
    assert paths[0].path == str(CARD_FILE)
    [[_, url], _] = add_js.call_args
    assert url.startswith(f"{CARD_URL}?v=")


async def test_card_not_registered_without_frontend(hass: HomeAssistant) -> None:
    """No web server or no frontend: nothing to register, and no error."""
    hass.http = None
    await async_register_card(hass)
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    assert "frontend" not in hass.config.components
    await async_register_card(hass)
    hass.http.async_register_static_paths.assert_not_called()


def test_carousel_settings() -> None:
    """A Category Carousel's settings, with the defaults of carousel.xml and within its limits."""
    assert site_module._carousel({}) == {"slides": 20, "order": "rdate", "seconds": 10}
    assert site_module._carousel({"display_num": 500, "orderby_sec": "hits", "carousel_interval": 1}) == {
        "slides": 100, "order": "rdate", "seconds": 2}
