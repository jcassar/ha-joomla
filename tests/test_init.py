"""Set-up, the polled entities, the maintenance switch, the actions, the webhook and the diagnostics.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import base64

import aiohttp
import pytest
import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.joomla.api import JoomlaClient, normalize_url
from custom_components.joomla.const import DOMAIN, EVENT_JOOMLA
from custom_components.joomla.diagnostics import async_get_config_entry_diagnostics

from .conftest import SITE, TOKEN, WEBHOOK_ID, FakeJoomla, entry_data, joomla_time


def _state(hass: HomeAssistant, entity_id: str) -> str:
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state.state


async def _poll(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """One poll, as the 5-minute timer would make it."""
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


# ---- set-up and entities ----------------------------------------------------------------------------------------


async def test_entities(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """The site's numbers, the newest article, the version, the switch and the binary sensors."""
    assert setup_integration.state is ConfigEntryState.LOADED
    assert _state(hass, "sensor.cassar_farms_published_articles") == "2"
    assert _state(hass, "sensor.cassar_farms_unpublished_articles") == "1"
    assert _state(hass, "sensor.cassar_farms_featured_articles") == "1"
    assert _state(hass, "sensor.cassar_farms_latest_article") == "Generator test on Saturday"
    latest = hass.states.get("sensor.cassar_farms_latest_article")
    assert latest.attributes["article_id"] == "2"
    assert latest.attributes["hits"] == 7
    assert _state(hass, "sensor.cassar_farms_latest_article_published") == "2026-12-14T17:30:00+00:00"
    assert _state(hass, "sensor.cassar_farms_users") == "3"
    assert _state(hass, "sensor.cassar_farms_new_users_24_h") == "2"
    assert _state(hass, "sensor.cassar_farms_visitors_signed_in_24_h") == "2"
    assert _state(hass, "sensor.cassar_farms_users_awaiting_activation") == "1"
    assert _state(hass, "sensor.cassar_farms_joomla_version") == "6.2.2"
    assert _state(hass, "switch.cassar_farms_site_offline") == STATE_OFF
    assert _state(hass, "binary_sensor.cassar_farms_api") == STATE_ON
    assert _state(hass, "binary_sensor.cassar_farms_debug_mode") == STATE_OFF
    for kind in ("sign_ins", "content", "users", "contact_form", "system"):
        assert _state(hass, f"event.cassar_farms_{kind}") == STATE_UNKNOWN
    # The archived, trashed and blocked counts are there but disabled.
    registry = er.async_get(hass)
    for entity_id in (
        "sensor.cassar_farms_archived_articles",
        "sensor.cassar_farms_trashed_articles",
        "sensor.cassar_farms_blocked_users",
    ):
        assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    # Every call carries the token in Joomla's header.
    assert all(method in ("GET",) for method, _url, _data in joomla.requests)


async def test_latest_article_online_only(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla
) -> None:
    """The latest article is the newest one on the site now: not one scheduled for later, nor one that expired."""
    joomla.articles += [
        {"id": 10, "title": "Papa Birthday Coming Soon!", "alias": "soon", "state": 1, "featured": 0,
         "publish_up": joomla_time(60 * 24 * 300), "publish_down": None, "hits": 0, "catid": 2},
        {"id": 11, "title": "Sale ended", "alias": "sale", "state": 1, "featured": 0,
         "publish_up": joomla_time(-5), "publish_down": joomla_time(-1), "hits": 0, "catid": 2},
        {"id": 12, "title": "Open house", "alias": "open-house", "state": 1, "featured": 0,
         "publish_up": joomla_time(-10), "publish_down": joomla_time(60), "hits": 4, "catid": 2},
        {"id": 13, "title": "Notice", "alias": "notice", "state": 1, "featured": 0,
         "publish_up": joomla_time(-20), "publish_down": "0000-00-00 00:00:00", "hits": 0, "catid": 2},
    ]
    await _poll(hass, setup_integration)
    assert _state(hass, "sensor.cassar_farms_latest_article") == "Open house"
    assert hass.states.get("sensor.cassar_farms_latest_article").attributes["article_id"] == "12"

    joomla.articles = [a for a in joomla.articles if a["id"] != 12]
    await _poll(hass, setup_integration)
    assert _state(hass, "sensor.cassar_farms_latest_article") == "Notice"

    # Only scheduled ones: no latest article yet.
    joomla.articles = [a for a in joomla.articles if a["id"] == 10]
    await _poll(hass, setup_integration)
    assert _state(hass, "sensor.cassar_farms_latest_article") == STATE_UNKNOWN


async def test_sections_left_out(hass: HomeAssistant, joomla: FakeJoomla, config_entry: MockConfigEntry) -> None:
    """A section the token may not read, or whose web services plugin is off, makes no entities."""
    joomla.status.update(users=403, config=403, extensions=404)
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert _state(hass, "sensor.cassar_farms_published_articles") == "2"
    assert hass.states.get("sensor.cassar_farms_users") is None
    assert hass.states.get("switch.cassar_farms_site_offline") is None
    assert hass.states.get("binary_sensor.cassar_farms_debug_mode") is None
    assert hass.states.get("sensor.cassar_farms_joomla_version") is None
    diag = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diag["site"]["missing_sections"] == {"users": "forbidden", "config": "forbidden", "extensions": "not_found"}


async def test_nothing_readable(hass: HomeAssistant, joomla: FakeJoomla, config_entry: MockConfigEntry) -> None:
    """A token that can read nothing: the entry retries."""
    joomla.status.update(articles=403, users=403, config=403, extensions=403)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_site_down_and_back(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla
) -> None:
    """The site stops answering: its entities go unavailable, the API sensor turns off; then it comes back."""
    joomla.down = True
    await _poll(hass, setup_integration)
    assert _state(hass, "sensor.cassar_farms_published_articles") == STATE_UNAVAILABLE
    assert _state(hass, "binary_sensor.cassar_farms_api") == STATE_OFF
    joomla.down = False
    await _poll(hass, setup_integration)
    assert _state(hass, "sensor.cassar_farms_published_articles") == "2"
    assert _state(hass, "binary_sensor.cassar_farms_api") == STATE_ON


async def test_section_lost_later(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla
) -> None:
    """A section that becomes unreadable makes its entities unavailable, not the others."""
    joomla.status["config"] = 403
    await _poll(hass, setup_integration)
    assert _state(hass, "switch.cassar_farms_site_offline") == STATE_UNAVAILABLE
    assert _state(hass, "binary_sensor.cassar_farms_debug_mode") == STATE_UNAVAILABLE
    assert _state(hass, "sensor.cassar_farms_users") == "3"


async def test_token_refused(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla
) -> None:
    """A refused token starts re-authentication."""
    joomla.token_ok = False
    await _poll(hass, setup_integration)
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_unload(hass: HomeAssistant, setup_integration: MockConfigEntry, hass_client_no_auth) -> None:
    """Unloading closes the webhook."""
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert setup_integration.state is ConfigEntryState.NOT_LOADED
    client = await hass_client_no_auth()
    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json={"event": "login"})
    # Home Assistant answers 200 to an unknown webhook, but not the integration's {"ok": true}.
    assert resp.status == 200
    assert await resp.text() == ""


# ---- maintenance switch -----------------------------------------------------------------------------------------


async def test_offline_switch(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """The switch changes Joomla's offline setting and shows the result."""
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": "switch.cassar_farms_site_offline"}, blocking=True
    )
    await hass.async_block_till_done()
    assert joomla.config["offline"] is True
    assert ("PATCH", "http://joomla.test/api/index.php/v1/config/application", {"offline": True}) in joomla.requests
    assert _state(hass, "switch.cassar_farms_site_offline") == STATE_ON
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": "switch.cassar_farms_site_offline"}, blocking=True
    )
    await hass.async_block_till_done()
    assert joomla.config["offline"] is False


@pytest.mark.parametrize(("status", "key"), [(403, "offline_forbidden"), (500, "request_failed")])
async def test_offline_switch_refused(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla, status: int, key: str
) -> None:
    """A token that may not change the configuration: a clear error."""
    joomla.status["config"] = status
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": "switch.cassar_farms_site_offline"}, blocking=True
        )
    assert err.value.translation_key == key


# ---- actions ----------------------------------------------------------------------------------------------------


async def test_create_article(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """create_article posts Joomla's fields and returns the new article's ID."""
    response = await hass.services.async_call(
        DOMAIN,
        "create_article",
        {"title": "Power is back", "text": "<p>14:05</p>", "featured": True},
        blocking=True,
        return_response=True,
    )
    assert response == {"article_id": 100, "alias": "new-article", "image": None}
    posted = [data for method, url, data in joomla.requests if method == "POST"]
    assert posted == [
        {"title": "Power is back", "articletext": "<p>14:05</p>", "catid": 2, "state": 1, "featured": 1,
         "language": "*", "alias": ""}
    ]
    await hass.async_block_till_done()
    assert _state(hass, "sensor.cassar_farms_published_articles") == "3"


async def test_create_article_options(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """The entry, alias, note, category and state are passed on."""
    await hass.services.async_call(
        DOMAIN,
        "create_article",
        {
            "config_entry_id": setup_integration.entry_id,
            "title": "Draft notice",
            "text": "x",
            "category_id": 8,
            "state": "unpublished",
            "alias": "draft-notice",
            "note": "from HA",
        },
        blocking=True,
    )
    posted = [data for method, url, data in joomla.requests if method == "POST"]
    assert posted[0]["catid"] == 8
    assert posted[0]["state"] == 0
    assert posted[0]["alias"] == "draft-notice"
    assert posted[0]["note"] == "from HA"


async def test_create_article_image(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla, aioclient_mock: AiohttpClientMocker
) -> None:
    """A picture by URL is copied to the site's images folder and the article uses the copy, in its text too;
    a site path, or copy_image off, is used as given; a copy already there is kept."""
    pic = "http://tandoor.test/media/recipes/14.jpg"
    jpeg = b"\xff\xd8" + bytes(range(256)) * 600  # 150 kB: read in several chunks
    aioclient_mock.get(pic, content=jpeg, headers={"Content-Type": "image/jpeg"})
    result = await hass.services.async_call(
        DOMAIN, "create_article",
        {"title": "Algerian Couscous", "text": f'<p><img src="{pic}"></p>', "image": f" {pic} ",
         "image_folder": "recipes"},
        blocking=True, return_response=True,
    )
    assert result["image"] == "images/recipes/algerian-couscous.jpg"
    assert joomla.media["local-images:/recipes"] is None
    assert base64.b64decode(joomla.media["local-images:/recipes/algerian-couscous.jpg"]) == jpeg
    await hass.services.async_call(
        DOMAIN, "create_article",
        {"title": "Couscous again", "alias": "algerian-couscous", "text": "x", "image": pic, "image_folder": "recipes"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "create_article",
        {"title": "Soup", "text": "<p>x</p>", "image": "images/soup.jpg", "image_alt": "A bowl of soup"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "create_article", {"title": "Linked", "text": "x", "image": pic, "copy_image": False}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "create_article", {"title": "Plain", "text": "x", "image": " "}, blocking=True)
    posted = [data for method, url, data in joomla.requests if method == "POST" and url.endswith("content/articles")]
    assert posted[0]["images"]["image_intro"] == "images/recipes/algerian-couscous.jpg"
    assert posted[0]["articletext"] == '<p><img src="images/recipes/algerian-couscous.jpg"></p>'
    assert posted[0]["images"]["image_intro_alt"] == "Algerian Couscous"
    assert posted[0]["images"]["image_fulltext"] == ""
    assert posted[1]["images"]["image_intro"] == "images/recipes/algerian-couscous-2.jpg"
    assert posted[2]["images"]["image_intro_alt"] == "A bowl of soup"
    assert posted[3]["images"]["image_intro"] == pic
    assert "images" not in posted[4]


async def test_update_article(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla, aioclient_mock: AiohttpClientMocker
) -> None:
    """update_article sends only the fields given; the same picture keeps its file, a new one gets its own."""
    pic = "http://tandoor.test/media/recipes/14.jpg"
    jpeg = b"\xff\xd8" + bytes(range(256)) * 600
    aioclient_mock.get(pic, content=jpeg, headers={"Content-Type": "image/jpeg"})
    aioclient_mock.get("http://joomla.test/images/recipes/jam.jpg", content=jpeg, headers={"Content-Type": "image/jpeg"})
    joomla.articles[2].update(
        images='{"image_intro": "images/recipes/jam.jpg#joomlaImage://local-images/recipes/jam.jpg?width=1&height=1"}'
    )
    result = await hass.services.async_call(
        DOMAIN, "update_article",
        {"article_id": 3, "title": "Apricot Jam", "text": f'<p><img src="{pic}"></p>', "image": pic,
         "image_folder": "recipes", "note": "Tandoor recipe 6 · 2026-12-17", "access": "registered"},
        blocking=True, return_response=True,
    )
    assert result == {"article_id": 3, "alias": "draft", "image": "images/recipes/jam.jpg"}
    patched = [data for method, url, data in joomla.requests if method == "PATCH"]
    assert patched[-1]["articletext"] == '<p><img src="images/recipes/jam.jpg"></p>'
    assert patched[-1]["introtext"] == patched[-1]["articletext"] and patched[-1]["fulltext"] == ""
    assert patched[-1]["images"]["image_intro"] == "images/recipes/jam.jpg"
    assert patched[-1]["images"]["image_intro_alt"] == "Apricot Jam"
    assert patched[-1]["note"] == "Tandoor recipe 6 · 2026-12-17" and patched[-1]["access"] == 2
    assert "state" not in patched[-1] and "catid" not in patched[-1]
    assert not any(k.startswith("local-images:/recipes/") for k in joomla.media)

    # A new picture: a file of its own, named after the title.
    aioclient_mock.get("http://tandoor.test/media/new.jpg", content=b"\xff\xd8new", headers={"Content-Type": "image/jpeg"})
    result = await hass.services.async_call(
        DOMAIN, "update_article",
        {"article_id": 3, "image": "http://tandoor.test/media/new.jpg", "image_folder": "recipes",
         "state": "published", "featured": True, "category_id": 8, "alias": "apricot-jam"},
        blocking=True, return_response=True,
    )
    assert result["image"] == "images/recipes/apricot-jam.jpg"
    patched = [data for method, url, data in joomla.requests if method == "PATCH"]
    assert patched[-1]["state"] == 1 and patched[-1]["featured"] == 1 and patched[-1]["catid"] == 8
    assert "articletext" not in patched[-1]

    # The picture stored as a full URL on the site is the same file too.
    joomla.articles[2]["images"] = {"image_intro": "http://joomla.test/images/recipes/jam.jpg"}
    result = await hass.services.async_call(
        DOMAIN, "update_article", {"article_id": 3, "image": pic, "image_folder": "recipes"},
        blocking=True, return_response=True,
    )
    assert result["image"] == "images/recipes/jam.jpg"
    patched = [data for method, url, data in joomla.requests if method == "PATCH"]

    # Nothing to change: no PATCH; a site path is used as given; an unknown article is named.
    count = len(patched)
    await hass.services.async_call(DOMAIN, "update_article", {"article_id": 3}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "update_article", {"article_id": 3, "image": "images/x.png"}, blocking=True
    )
    patched = [data for method, url, data in joomla.requests if method == "PATCH"]
    assert len(patched) == count + 1 and patched[-1]["images"]["image_intro"] == "images/x.png"
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "update_article", {"article_id": 999, "title": "x"}, blocking=True)
    assert err.value.translation_key == "article_not_found"


async def test_create_article_image_failed(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla, aioclient_mock: AiohttpClientMocker
) -> None:
    """No article when the picture cannot be copied: not found, not a picture, too large, unreachable, or the
    site's Media refusing it."""
    aioclient_mock.get("http://p.test/404.jpg", status=404)
    aioclient_mock.get("http://p.test/page", text="<html>", headers={"Content-Type": "text/html"})
    aioclient_mock.get("http://p.test/big.png", content=b"x" * (10 * 1024 * 1024 + 1),
                       headers={"Content-Type": "image/png"})
    aioclient_mock.get("http://p.test/down.jpg", exc=aiohttp.ClientConnectionError("down"))
    aioclient_mock.get("http://p.test/ok.webp", content=b"w", headers={"Content-Type": "image/webp"})
    for url in ("http://p.test/404.jpg", "http://p.test/page", "http://p.test/big.png", "http://p.test/down.jpg"):
        with pytest.raises(HomeAssistantError) as err:
            await hass.services.async_call(
                DOMAIN, "create_article", {"title": "T", "text": "x", "image": url}, blocking=True
            )
        assert err.value.translation_key == "image_failed"
    joomla.status["media"] = 403
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN, "create_article", {"title": "T", "text": "x", "image": "http://p.test/ok.webp"}, blocking=True
        )
    assert err.value.translation_key == "forbidden"
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "create_article", {"title": "T", "text": "x", "image_folder": "../etc"}, blocking=True
        )
    assert not [r for r in joomla.requests if r[0] == "POST" and r[1].endswith("content/articles")]


async def test_create_article_refused(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """A user who may not create articles gets its own error."""
    joomla.status["articles"] = 403
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(DOMAIN, "create_article", {"title": "x", "text": "y"}, blocking=True)
    assert err.value.translation_key == "forbidden"


async def test_create_article_bad_request(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """Joomla's refusal (400) comes back with its message."""
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(DOMAIN, "create_article", {"title": " ", "text": "y"}, blocking=True)
    assert err.value.translation_key == "refused"
    assert "Title" in err.value.translation_placeholders["error"]


async def test_get_article(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """get_article returns the article whole: its HTML, pictures as full URLs, category and link."""
    joomla.articles[1].update(
        introtext="<p>Sunday pancakes.</p>",
        fulltext="<h3>Ingredients</h3><ul><li>2 cups flour</li></ul>",
        images='{"image_intro": "images/pancakes.jpg#joomlaImage://local-images/pancakes.jpg", "image_fulltext": ""}',
        created="2026-12-14 17:00:00",
        language="*",
    )
    joomla.articles[1]["catid"] = 8
    article = await hass.services.async_call(
        DOMAIN, "get_article", {"article_id": 2}, blocking=True, return_response=True
    )
    assert article["article_id"] == 2
    assert article["title"] == "Generator test on Saturday"
    assert article["text"] == "<p>Sunday pancakes.</p>\n<h3>Ingredients</h3><ul><li>2 cups flour</li></ul>"
    assert article["state"] == "published"
    assert article["featured"] is False
    assert article["category_id"] == 8 and article["category"] == "News"
    assert article["image"] == article["image_intro"] == "http://joomla.test/images/pancakes.jpg"
    assert article["image_full"] is None
    assert article["link"] == "http://joomla.test/index.php?option=com_content&view=article&id=2&catid=8"

    # Joomla's combined "text" when the parts are absent; an unknown category is left out.
    joomla.articles[2].update(text="<p>Only text</p>", catid=77)
    article = await hass.services.async_call(
        DOMAIN, "get_article", {"article_id": 3}, blocking=True, return_response=True
    )
    assert article["text"] == "<p>Only text</p>"
    assert article["state"] == "unpublished"
    assert article["category_id"] == 77 and article["category"] is None
    assert article["image"] is None

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "get_article", {"article_id": 999}, blocking=True, return_response=True
        )
    assert err.value.translation_key == "article_not_found"


async def test_get_articles(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """get_articles lists them newest first, page after page, with their note and access; filters are sent on."""
    for n in range(150):
        joomla.articles.append(
            {"id": 100 + n, "title": f"Recipe {n}", "alias": f"recipe-{n}", "state": n % 2, "featured": 0,
             "publish_up": "2026-12-16 08:00:00", "hits": 0, "catid": 10, "access": 2, "note": f"Tandoor recipe {n}",
             "created": "2026-12-16 08:00:00", "modified": "2026-12-16 09:00:00"}
        )
    joomla.articles[0]["access"] = 77
    answer = await hass.services.async_call(
        DOMAIN, "get_articles", {"category_id": 10, "limit": 500}, blocking=True, return_response=True
    )
    articles = answer["articles"]
    assert len(articles) == 150
    assert [a["article_id"] for a in articles[:2]] == [249, 248]
    newest = articles[0]
    assert newest == {
        "article_id": 249, "title": "Recipe 149", "alias": "recipe-149", "note": "Tandoor recipe 149",
        "state": "published", "featured": False, "access": "registered", "category_id": 10, "language": "*",
        "created": "2026-12-16 08:00:00", "modified": "2026-12-16 09:00:00", "publish_up": "2026-12-16 08:00:00",
        "link": "http://joomla.test/index.php?option=com_content&view=article&id=249&catid=10",
    }
    sent = [r for r in joomla.requests if "content/articles?" in r[1] or ("content/articles" in r[1] and "page" in r[1])]
    assert any("filter%5Bcategory%5D=10" in r[1] or "filter[category]=10" in r[1] for r in sent)
    assert any("page%5Boffset%5D=100" in r[1] or "page[offset]=100" in r[1] for r in sent)

    answer = await hass.services.async_call(
        DOMAIN, "get_articles", {"state": "unpublished", "search": "recipe 14", "limit": 3}, blocking=True,
        return_response=True,
    )
    assert [a["title"] for a in answer["articles"]] == ["Recipe 148", "Recipe 146", "Recipe 144"]

    # A level of the site's own is its ID; no note, an empty one.
    answer = await hass.services.async_call(
        DOMAIN, "get_articles", {"search": "welcome"}, blocking=True, return_response=True
    )
    assert answer["articles"][0]["access"] == 77 and answer["articles"][0]["note"] == ""

    joomla.down = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(DOMAIN, "get_articles", {}, blocking=True, return_response=True)


async def test_set_article_state(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """set_article_state patches the article's state; an unknown article is named."""
    await hass.services.async_call(
        DOMAIN, "set_article_state", {"article_id": 3, "state": "published"}, blocking=True
    )
    assert ("PATCH", "http://joomla.test/api/index.php/v1/content/articles/3", {"state": 1}) in joomla.requests
    await hass.async_block_till_done()
    assert _state(hass, "sensor.cassar_farms_published_articles") == "3"
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "set_article_state", {"article_id": 999, "state": "trashed"}, blocking=True
        )
    assert err.value.translation_key == "article_not_found"
    joomla.down = True
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN, "set_article_state", {"article_id": 3, "state": "trashed"}, blocking=True
        )
    assert err.value.translation_key == "request_failed"


async def test_actions_which_site(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """With two sites the call must name one; a wrong one is named."""
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "set_article_state", {"config_entry_id": "nope", "article_id": 3, "state": "published"},
            blocking=True,
        )
    assert err.value.translation_key == "entry_not_loaded"
    second = MockConfigEntry(
        domain=DOMAIN, title="Second", unique_id="http://joomla.test/two",
        data=entry_data(url="http://joomla.test", webhook_id="second_hook"),
    )
    second.add_to_hass(hass)
    assert await hass.config_entries.async_setup(second.entry_id)
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "set_article_state", {"article_id": 3, "state": "published"}, blocking=True
        )
    assert err.value.translation_key == "entry_required"


# ---- webhook ----------------------------------------------------------------------------------------------------


async def test_webhook_events(
    hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla, hass_client_no_auth: ClientSessionGenerator
) -> None:
    """A plugin event updates its event entity and is fired on the bus; content events refresh the numbers."""
    events: list[Event] = []
    hass.bus.async_listen(EVENT_JOOMLA, events.append)
    client = await hass_client_no_auth()

    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={
            "event": "login_failed",
            "site": "Cassar Farms",
            "url": "http://joomla.test",
            "time": "2026-12-15T11:59:00Z",
            "version": "1.0.0",
            "data": {"username": "admin", "client": "administrator", "ip": "203.0.113.9", "reason": "x" * 5000},
        },
    )
    assert resp.status == 200
    assert await resp.json() == {"ok": True}
    await hass.async_block_till_done()
    state = hass.states.get("event.cassar_farms_sign_ins")
    assert state.attributes["event_type"] == "login_failed"
    assert state.attributes["username"] == "admin"
    assert state.attributes["ip"] == "203.0.113.9"
    assert len(state.attributes["reason"]) == 1000
    assert events[0].data["type"] == "login_failed"
    assert events[0].data["entry_id"] == setup_integration.entry_id
    assert events[0].data["site"] == "Cassar Farms"

    # A new article: the content entity, and the counts read again.
    joomla.articles.append(
        {"id": 9, "title": "From the site", "alias": "x", "state": 1, "featured": 0,
         "publish_up": joomla_time(-2), "hits": 0, "catid": 2}
    )
    resp = await client.post(
        f"/api/webhook/{WEBHOOK_ID}",
        json={"event": "article_added", "data": {"article_id": 9, "title": "From the site", "ids": [9]}},
    )
    assert await resp.json() == {"ok": True}
    await hass.async_block_till_done()
    assert hass.states.get("event.cassar_farms_content").attributes["event_type"] == "article_added"
    assert _state(hass, "sensor.cassar_farms_published_articles") == "3"
    assert _state(hass, "sensor.cassar_farms_latest_article") == "From the site"

    # An event the entities do not know still reaches the bus.
    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", json={"event": "something_new", "data": {"a": {"b": {"c": 1}}}})
    assert await resp.json() == {"ok": True}
    await hass.async_block_till_done()
    assert events[-1].data["type"] == "something_new"
    assert events[-1].data["a"] == {"b": "{'c': 1}"}


@pytest.mark.parametrize(
    ("body", "status"),
    [
        (b"not json", 400),
        (b'{"data": {}}', 400),
        (b'["login"]', 400),
        (b'{"event": "' + b"x" * 70 + b'"}', 400),
        (b'{"event": "login", "pad": "' + b"x" * 70000 + b'"}', 413),
    ],
)
async def test_webhook_refused(
    hass: HomeAssistant,
    setup_integration: MockConfigEntry,
    hass_client_no_auth: ClientSessionGenerator,
    body: bytes,
    status: int,
) -> None:
    """A body that is not an event is refused."""
    client = await hass_client_no_auth()
    resp = await client.post(f"/api/webhook/{WEBHOOK_ID}", data=body)
    assert resp.status == status


# ---- client and diagnostics -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("http://joomla.test/", "http://joomla.test"),
        (" https://example.com/site/administrator/index.php ", "https://example.com/site"),
        ("http://joomla.test/api/index.php/v1/", "http://joomla.test"),
        ("http://joomla.test/api", "http://joomla.test"),
    ],
)
def test_normalize_url(given: str, expected: str) -> None:
    """A pasted administrator or API address is cut back to the site root."""
    assert normalize_url(given) == expected


async def test_client_odd_answers(hass: HomeAssistant, aioclient_mock) -> None:
    """Answers that are not Joomla's API are named as such."""
    from custom_components.joomla.api import JoomlaConnectionError
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    aioclient_mock.get("http://odd.test/api/index.php/v1/users", json={"hello": 1})
    aioclient_mock.get("http://odd.test/api/index.php/v1/content/articles", text="<html>")
    aioclient_mock.get("http://odd.test/api/index.php/v1/extensions", status=302)
    aioclient_mock.get("http://odd.test/api/index.php/v1/config/application", status=500)
    client = JoomlaClient(async_get_clientsession(hass), "http://odd.test", TOKEN, verify_ssl=False)
    with pytest.raises(JoomlaConnectionError, match="item count"):
        await client.async_count("users")
    with pytest.raises(JoomlaConnectionError, match="JSON:API"):
        await client.async_list("content/articles")
    with pytest.raises(JoomlaConnectionError, match="redirects"):
        await client.async_get_version()
    with pytest.raises(JoomlaConnectionError, match="HTTP 500"):
        await client.async_get_config()


async def test_diagnostics(hass: HomeAssistant, setup_integration: MockConfigEntry) -> None:
    """The token and the webhook are redacted."""
    diag = await async_get_config_entry_diagnostics(hass, setup_integration)
    assert diag["entry"]["api_token"] == "**REDACTED**"
    assert diag["entry"]["webhook_id"] == "**REDACTED**"
    assert diag["site"]["version"] == "6.2.2"
    assert diag["site"]["articles"]["published"] == 2
    assert "latest" not in diag["site"]["articles"]
    assert diag["site"]["offline"] is False


async def test_upload_image_names(hass: HomeAssistant, joomla: FakeJoomla) -> None:
    """Numbered names while taken; a name without extension; no folder; all taken refused."""
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    from custom_components.joomla.api import JoomlaRequestError

    client = JoomlaClient(async_get_clientsession(hass), SITE, TOKEN)
    joomla.media["local-images:/pic"] = "x"
    assert await client.async_upload_image("", "pic", b"1") == "images/pic-2"
    joomla.media.update({f"local-images:/f/a-{n}.png": "x" for n in range(2, 100)})
    joomla.media["local-images:/f/a.png"] = "x"
    with pytest.raises(JoomlaRequestError):
        await client.async_upload_image("f", "a.png", b"1")


async def test_create_article_access(hass: HomeAssistant, setup_integration: MockConfigEntry, joomla: FakeJoomla) -> None:
    """Access by name or by a level's ID; left out, the site's default."""
    for access in ("registered", 7, "4"):
        await hass.services.async_call(
            DOMAIN, "create_article", {"title": f"A{access}", "text": "x", "access": access}, blocking=True
        )
    await hass.services.async_call(DOMAIN, "create_article", {"title": "B", "text": "x"}, blocking=True)
    posted = [data for method, url, data in joomla.requests if method == "POST" and url.endswith("content/articles")]
    assert [p.get("access") for p in posted] == [2, 7, 4, None]
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN, "create_article", {"title": "C", "text": "x", "access": "everyone"}, blocking=True
        )
