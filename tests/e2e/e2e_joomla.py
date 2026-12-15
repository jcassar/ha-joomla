"""End-to-end: the integration's client and the Joomla plugin against a real Joomla site.

Run by the Joomla end-to-end workflow after setup_joomla.sh: Joomla on http://127.0.0.1 (Apache) with the plugin
enabled, its webhook pointing at the receiver this script runs on 127.0.0.1:8099, and an admin API token in
$RUNNER_TEMP/e2e_token.

    python tests/e2e/e2e_joomla.py

It checks that the integration reads what Joomla really answers (counts, configuration, version, the newest
article, the user filters with their dates), that its changes work (articles, maintenance mode), and that each site
event reaches the webhook as the integration expects it, while Home Assistant's own API calls send nothing.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import sys
import time
from typing import Any

import aiohttp
from aiohttp import web

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from custom_components.joomla.api import (  # noqa: E402
    JoomlaAuthError,
    JoomlaClient,
    JoomlaNotFoundError,
)
from custom_components.joomla.coordinator import _read_articles, _read_users  # noqa: E402
from custom_components.joomla.site import _read_site  # noqa: E402

SITE = "http://127.0.0.1"
EXPECTED_VERSION = os.environ.get("JOOMLA_VERSION", "")
TEMP = Path(os.environ.get("RUNNER_TEMP", "."))
TOKEN = (TEMP / "e2e_token").read_text().strip()
ADMIN_PASSWORD = (TEMP / "e2e_admin_password").read_text().strip()

received: list[dict[str, Any]] = []
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what, flush=True)
    if not ok:
        failures.append(what)


async def webhook(request: web.Request) -> web.Response:
    body = await request.json()
    received.append(body)
    print(f"  webhook <- {body.get('event')}: {body.get('data')}", flush=True)
    return web.json_response({"ok": True})


async def wait_for(event: str, timeout: float = 15, **match: Any) -> dict[str, Any] | None:
    """The first received event of this type whose data has these values."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        for body in received:
            data = body.get("data") or {}
            if body.get("event") == event and all(data.get(k) == v for k, v in match.items()):
                return body
        await asyncio.sleep(0.2)
    return None


async def form_token(session: aiohttp.ClientSession, url: str) -> str:
    """Joomla's form token: the hidden input named with 32 hex digits, valued 1."""
    async with session.get(url) as resp:
        html = await resp.text()
    found = re.search(r'name="([0-9a-f]{32})" value="1"', html)
    assert found, f"no form token on {url}"
    return found.group(1)


async def site_login(session: aiohttp.ClientSession, username: str, password: str) -> None:
    token = await form_token(session, f"{SITE}/index.php?option=com_users&view=login")
    async with session.post(
        f"{SITE}/index.php?option=com_users&task=user.login",
        data={"username": username, "password": password, "return": "", token: "1"},
        allow_redirects=False,
    ) as resp:
        await resp.read()


async def main() -> None:
    app = web.Application()
    app.router.add_post("/api/webhook/e2e_hook", webhook)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 8099).start()

    async with aiohttp.ClientSession() as http:
        client = JoomlaClient(http, SITE + "/administrator/", TOKEN, verify_ssl=True)

        # ---- reading ---------------------------------------------------------------------------------------------
        bad = JoomlaClient(http, SITE, "c2hhMjU2OjE6YmFk", verify_ssl=True)
        try:
            await bad.async_count("users")
            check(False, "a wrong token is refused")
        except JoomlaAuthError:
            check(True, "a wrong token is refused (401)")
        except Exception as err:  # noqa: BLE001
            check(False, f"a wrong token is refused with 401, not {type(err).__name__}: {err}")

        version = await client.async_get_version()
        check(version == EXPECTED_VERSION, f"version is {EXPECTED_VERSION} (got {version})")
        config = await client.async_get_config()
        check(config.get("sitename") == "Joomla E2E", f"site name read from the configuration ({config.get('sitename')})")
        check(config.get("offline") in (False, 0, "0"), f"site online at first ({config.get('offline')!r})")
        check("password" not in config and "secret" not in config, "the configuration has no secrets")

        articles = await _read_articles(client)
        check(articles["published"] == 0 and articles["latest"] is None, f"a new site has no articles ({articles})")
        users = await _read_users(client)
        check(users["total"] == 1 and users["blocked"] == 0, f"one user, the admin ({users})")
        check(users["new_24h"] == 1, f"the admin registered within 24 h: the date filter works ({users})")

        # ---- changes ---------------------------------------------------------------------------------------------
        first = await client.async_create_article(
            {"title": "Power is back", "articletext": "<p>14:05</p>", "catid": 2, "state": 1, "featured": 1,
             "language": "*", "alias": ""}
        )
        check(str(first.get("id", "")).isdigit(), f"article created ({first.get('id')})")
        second = await client.async_create_article(
            {"title": "Draft", "articletext": "<p>x</p>", "catid": 2, "state": 0, "featured": 0, "language": "*",
             "alias": ""}
        )
        articles = await _read_articles(client)
        check(articles["published"] == 1 and articles["unpublished"] == 1 and articles["featured"] == 1,
              f"counts follow ({articles})")
        check((articles["latest"] or {}).get("title") == "Power is back", "the newest published article")
        added = await wait_for("article_added", article_id=int(first["id"]))
        check(added is not None and added["data"]["title"] == "Power is back" and added["data"]["by"] == "admin",
              "article_added reached the webhook")
        check(added is not None and added.get("site") == "Joomla E2E", "events carry the site's name")

        await client.async_update_article(int(second["id"]), {"state": 1})
        articles = await _read_articles(client)
        check(articles["published"] == 2, f"article published through PATCH ({articles})")
        check(await wait_for("article_updated", article_id=int(second["id"])) is not None,
              "article_updated reached the webhook")

        # ---- the card's public site ------------------------------------------------------------------------------
        raw = await client.async_list("content/articles", {"state": 1}, limit=5)
        rel = (raw[0] if raw else {}).get("_rel") or {}
        check("category" in rel and "created_by" in rel, f"an article's category and author are relationships ({rel})")
        from types import SimpleNamespace  # noqa: PLC0415
        site = await _read_site(SimpleNamespace(
            client=client, data=None, config_entry=SimpleNamespace(entry_id="e2e", title="Joomla E2E")))
        shown = {a["title"]: a for a in site["articles"]}
        check(set(shown) == {"Power is back", "Draft"}, f"the card shows the published articles ({sorted(shown)})")
        power = shown.get("Power is back") or {}
        check(power.get("category") == "Uncategorised" and power.get("catid") == 2,
              f"the article's category, from the categories ({power.get('category')}, {power.get('catid')})")
        check(bool(power.get("author")), f"the article's author, from the users ({power.get('author')})")
        check("14:05" in (power.get("intro") or ""), f"the article's text ({power.get('intro')!r})")
        check(power.get("featured") is True and power.get("access") == 1, "featured and Public")
        check([c["title"] for c in site["categories"]] == ["Uncategorised"], f"its categories ({site['categories']})")
        home_item = next((m for m in site["menu"] if m.get("home")), None)
        check(home_item is not None and home_item["kind"] == "featured",
              f"the site's main menu, with its Home item ({site['menu']})")
        listed_modules = await client.async_list("modules/site", limit=50)
        print("PROBE modules listed:", [{k: m.get(k) for k in ("id", "title", "position", "module", "published",
                                         "access", "pages", "ordering")} for m in listed_modules])
        if listed_modules:
            probe = next((m for m in listed_modules if m.get("module") == "mod_menu"), listed_modules[0])
            print("PROBE module item:", await client.async_get(f"modules/site/{probe['id']}"))
        print("PROBE card modules:", site.get("modules"))
        check(isinstance(site["colors"], dict) and "description" in site, f"the home page read for its look ({site['logo']}, {site['colors']})")

        await client.async_update_article(int(second["id"]), {"state": -2})
        try:
            await client.async_update_article(999999, {"state": 1})
            check(False, "an unknown article is refused")
        except JoomlaNotFoundError:
            check(True, "an unknown article is refused (404)")

        await client.async_set_config({"offline": True})
        config = await client.async_get_config()
        check(bool(config.get("offline")), "maintenance mode on")
        saved = await wait_for("config_saved", offline=True)
        check(saved is not None, "config_saved (offline) reached the webhook")
        await client.async_set_config({"offline": False})
        config = await client.async_get_config()
        check(not config.get("offline"), "maintenance mode off")

        # ---- site events -----------------------------------------------------------------------------------------
        jar = aiohttp.CookieJar(unsafe=True)
        async with aiohttp.ClientSession(cookie_jar=jar) as visitor:
            await site_login(visitor, "admin", "not-the-password")
            failed = await wait_for("login_failed", username="admin")
            check(failed is not None and failed["data"]["client"] == "site", "login_failed reached the webhook")
            await site_login(visitor, "admin", ADMIN_PASSWORD)
            login = await wait_for("login", username="admin")
            check(login is not None and login["data"]["client"] == "site" and login["data"]["ip"] in ("127.0.0.1", "::1"),
                  "login reached the webhook, with the client and address")

        # A contact, and a message through its form.
        categories = await client.async_list("contacts/categories", limit=5)
        catid = int(categories[0]["id"]) if categories else 4
        contact = await http.post(
            f"{SITE}/api/index.php/v1/contacts",
            json={"name": "Office", "catid": catid, "published": 1, "language": "*", "email_to": "office@example.invalid",
                  "access": 1},
            headers={"X-Joomla-Token": TOKEN, "Accept": "application/vnd.api+json"},
        )
        contact_id = (await contact.json(content_type=None))["data"]["id"]
        async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as visitor:
            page = f"{SITE}/index.php?option=com_contact&view=contact&id={contact_id}&catid={catid}"
            token = await form_token(visitor, page)
            async with visitor.post(
                f"{SITE}/index.php?option=com_contact&task=contact.submit&id={contact_id}",
                data={
                    "jform[contact_name]": "A Neighbour",
                    "jform[contact_email]": "neighbour@example.invalid",
                    "jform[contact_subject]": "Your gate",
                    "jform[contact_message]": "The gate is open.",
                    "id": str(contact_id),
                    token: "1",
                },
                allow_redirects=False,
            ) as resp:
                await resp.read()
        sent = await wait_for("contact_submitted", subject="Your gate")
        check(sent is not None and sent["data"]["from_name"] == "A Neighbour"
              and sent["data"]["message"] == "The gate is open." and sent["data"]["contact"] == "Office",
              "contact_submitted reached the webhook")

        # A user added through the API (an administrator adding one).
        resp = await http.post(
            f"{SITE}/api/index.php/v1/users",
            json={"name": "New Member", "username": "member", "email": "member@example.invalid",
                  "password": "member-Password-2026", "password2": "member-Password-2026", "groups": [2],
                  "block": 0},
            headers={"X-Joomla-Token": TOKEN, "Accept": "application/vnd.api+json"},
        )
        check(resp.status in (200, 201), f"user created through the API (HTTP {resp.status})")
        added_user = await wait_for("user_added", username="member")
        check(added_user is not None and added_user["data"]["by"] == "admin", "user_added reached the webhook")
        users = await _read_users(client)
        check(users["total"] == 2, f"two users now ({users})")

        # ---- Home Assistant's own calls send nothing -----------------------------------------------------------------
        api_logins = [b for b in received if b.get("event") in ("login", "login_failed")
                      and (b.get("data") or {}).get("client") == "api"]
        check(not api_logins, "the API's own sign-ins are never sent")

    await runner.cleanup()
    print(f"\n{len(received)} webhook events received")
    if failures:
        print(f"{len(failures)} check(s) failed:")
        for what in failures:
            print(f"  - {what}")
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    asyncio.run(main())
