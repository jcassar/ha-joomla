"""A small client for Joomla's Web Services API (/api/index.php/v1/, Joomla 4 or later; written for 6.2).

It authenticates with a Joomla API token (the user's "Joomla API Token" tab) in the X-Joomla-Token header, which
Apache passes on even where it drops the Authorization header. Answers are JSON:API documents.

Copyright (c) 2026 Cassar & Son Industries L.L.C.
SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import asyncio
import base64
import ssl
from typing import Any
from urllib.parse import urlencode

import aiohttp
from yarl import URL

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=20)
API_PATH = "/api/index.php/v1"
# Enough to hold the whole global configuration in one page (Joomla 6 has about 140 settings).
CONFIG_PAGE = 500
# The most read of the home page (for its look): its head, where the template sets the colours, is at the start.
PAGE_MAX = 1_000_000
# Items asked for on each page of a whole list.
LIST_PAGE = 100


class JoomlaError(Exception):
    """Any failure talking to Joomla."""


class JoomlaConnectionError(JoomlaError):
    """The site could not be reached, or did not answer as Joomla's API."""


class JoomlaSSLError(JoomlaConnectionError):
    """The site's certificate was refused."""


class JoomlaAuthError(JoomlaError):
    """The API token was refused (401)."""


class JoomlaForbiddenError(JoomlaError):
    """The token's user may not do this (403)."""


class JoomlaNotFoundError(JoomlaError):
    """No such route or item (404): for a whole section, its "Web Services" plugin is off."""


class JoomlaRequestError(JoomlaError):
    """Joomla refused the request's data (400, 409, 422...); the message is Joomla's."""


class JoomlaConflictError(JoomlaRequestError):
    """Joomla answered 409: the thing (a file, a folder) is already there."""


def normalize_url(url: str) -> str:
    """The site's root URL without a trailing slash, for example http://192.168.1.10 or https://example.com/site.

    A pasted administrator or API address is cut back to the site root."""
    url = url.strip().rstrip("/")
    for tail in ("/api/index.php/v1", "/api/index.php", "/api", "/administrator/index.php", "/administrator"):
        if url.lower().endswith(tail):
            url = url[: -len(tail)].rstrip("/")
            break
    return url


def _errors(data: Any) -> str:
    """The messages of a JSON:API error document."""
    if isinstance(data, dict) and isinstance(data.get("errors"), list):
        titles = [str(e.get("title") or e.get("detail") or "") for e in data["errors"] if isinstance(e, dict)]
        return "; ".join(t for t in titles if t)
    return ""


def _total(data: Any) -> int:
    """The item count of a list asked for one item per page: its meta's total-pages."""
    try:
        return int(data["meta"]["total-pages"])
    except (KeyError, TypeError, ValueError) as err:
        raise JoomlaConnectionError("the answer has no item count: is this Joomla's API?") from err


def _item(item: dict[str, Any]) -> dict[str, Any]:
    """A JSON:API resource as {"id": ..., **attributes}, with its to-one relationships' IDs under "_rel" (an
    article's category and author, for example)."""
    attrs = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
    out: dict[str, Any] = {"id": item.get("id"), **attrs}
    rels = item.get("relationships")
    if isinstance(rels, dict):
        ids = {
            name: rel["data"]["id"]
            for name, rel in rels.items()
            if isinstance(rel, dict) and isinstance(rel.get("data"), dict) and "id" in rel["data"]
        }
        if ids:
            out["_rel"] = ids
    return out


def _items(data: Any) -> list[dict[str, Any]]:
    """A list's items as {"id": ..., **attributes}."""
    if not isinstance(data, dict) or not isinstance(data.get("data"), list):
        raise JoomlaConnectionError("the answer is not a JSON:API list: is this Joomla's API?")
    return [_item(item) for item in data["data"] if isinstance(item, dict)]


class JoomlaClient:
    """Reads and changes a Joomla site through its Web Services API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        url: str,
        token: str,
        verify_ssl: bool = True,
    ) -> None:
        self._session = session
        self._url = normalize_url(url)
        self._token = token
        self._ssl: ssl.SSLContext | bool = True if verify_ssl else False

    @property
    def url(self) -> str:
        """The site's root URL."""
        return self._url

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> Any:
        """Joomla's JSON answer; raises the matching JoomlaError for anything but a 2xx."""
        url = f"{self._url}{API_PATH}/{path}"
        if params:
            # Encoded here (quote_via the default quote_plus), so a "+" in a date's offset arrives as a "+".
            url = f"{url}?{urlencode(params)}"
        headers = {
            "X-Joomla-Token": self._token,
            "Accept": "application/vnd.api+json",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            async with self._session.request(
                method,
                URL(url, encoded=True),
                headers=headers,
                json=body,
                ssl=self._ssl,
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
            ) as resp:
                try:
                    data = await resp.json(content_type=None)
                except ValueError:
                    data = None
                status = resp.status
        except aiohttp.ClientConnectorCertificateError as err:
            raise JoomlaSSLError(str(err)) from err
        except aiohttp.ClientSSLError as err:
            raise JoomlaSSLError(str(err)) from err
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise JoomlaConnectionError(str(err) or type(err).__name__) from err
        if 200 <= status < 300:
            return data
        message = _errors(data)
        if status == 401:
            raise JoomlaAuthError(message or "the API token was refused")
        if status == 403:
            raise JoomlaForbiddenError(message or "not allowed")
        if status == 404:
            raise JoomlaNotFoundError(message or "not found")
        if status == 409 or (status == 400 and "exists" in message.lower()):
            # Joomla's Media answers 400 "File exists and overwriting not requested" for a file or folder there.
            raise JoomlaConflictError(message or "already there")
        if status in (400, 422) and message:
            raise JoomlaRequestError(message)
        if 300 <= status < 400:
            raise JoomlaConnectionError(
                f"the site redirects (HTTP {status}): use its exact address, with https:// if it has it"
            )
        raise JoomlaConnectionError(f"unexpected answer (HTTP {status}){': ' + message if message else ''}")

    async def async_get_page(self) -> str:
        """The site's home page as any visitor's browser reads it: no token sent. For its look (site.py)."""
        try:
            async with self._session.get(
                f"{self._url}/",
                headers={"Accept": "text/html"},
                ssl=self._ssl,
                timeout=REQUEST_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    raise JoomlaConnectionError(f"the home page answered HTTP {resp.status}")
                return (await resp.content.read(PAGE_MAX)).decode(resp.charset or "utf-8", "replace")
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise JoomlaConnectionError(str(err) or type(err).__name__) from err

    async def async_count(self, path: str, filters: dict[str, Any] | None = None) -> int:
        """How many items a list has, with these filters (filter[...] parameters)."""
        params: dict[str, Any] = {"page[offset]": 0, "page[limit]": 1}
        for key, value in (filters or {}).items():
            params[f"filter[{key}]"] = value
        return _total(await self._request("GET", path, params))

    async def async_list(
        self,
        path: str,
        filters: dict[str, Any] | None = None,
        limit: int = 20,
        ordering: str | None = None,
        direction: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """The first items of a list."""
        # page[offset] given, as Joomla's list view reads it without checking (a PHP warning in its log otherwise).
        params: dict[str, Any] = {"page[offset]": 0, "page[limit]": limit}
        for key, value in (filters or {}).items():
            params[f"filter[{key}]"] = value
        if ordering:
            params["list[ordering]"] = ordering
        if direction:
            params["list[direction]"] = direction
        params.update(extra or {})
        return _items(await self._request("GET", path, params))

    async def async_list_all(
        self,
        path: str,
        filters: dict[str, Any] | None = None,
        most: int = 500,
        ordering: str | None = None,
        direction: str | None = None,
    ) -> list[dict[str, Any]]:
        """Every item of a list, page after page, up to most."""
        items: list[dict[str, Any]] = []
        while len(items) < most:
            limit = min(LIST_PAGE, most - len(items))
            params: dict[str, Any] = {"page[offset]": len(items), "page[limit]": limit}
            for key, value in (filters or {}).items():
                params[f"filter[{key}]"] = value
            if ordering:
                params["list[ordering]"] = ordering
            if direction:
                params["list[direction]"] = direction
            page = _items(await self._request("GET", path, params))
            items.extend(page)
            if len(page) < limit:
                break
        return items[:most]

    async def async_get_config(self) -> dict[str, Any]:
        """The global configuration, without the secrets Joomla never returns (needs a Super User's token)."""
        items = await self.async_list("config/application", limit=CONFIG_PAGE)
        config: dict[str, Any] = {}
        for item in items:
            config.update({k: v for k, v in item.items() if k != "id"})
        return config

    async def async_set_config(self, values: dict[str, Any]) -> None:
        """Changes some global configuration settings (the others are kept)."""
        await self._request("PATCH", "config/application", body=values)

    async def async_get_version(self) -> str | None:
        """Joomla's version: that of the core "files_joomla" extension, the only core extension of type file."""
        items = await self.async_list("extensions", limit=5, extra={"core": "true", "type": "file"})
        for item in items:
            if item.get("version"):
                return str(item["version"])
        return None

    async def async_create_article(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Creates an article; returns it as {"id": ..., **attributes}."""
        data = await self._request("POST", "content/articles", body=fields)
        item = data.get("data") if isinstance(data, dict) else None
        if not isinstance(item, dict):
            raise JoomlaConnectionError("the new article was not returned")
        return {"id": item.get("id"), **(item.get("attributes") or {})}

    async def async_get(self, path: str) -> dict[str, Any]:
        """One item (content/articles/3, templates/styles/site/11...) as {"id": ..., **attributes}."""
        data = await self._request("GET", path)
        item = data.get("data") if isinstance(data, dict) else None
        if not isinstance(item, dict):
            raise JoomlaConnectionError("the item was not returned")
        return _item(item)

    async def async_get_article(self, article_id: int) -> dict[str, Any]:
        """One article as {"id": ..., **attributes}; JoomlaNotFoundError when there is none."""
        return await self.async_get(f"content/articles/{int(article_id)}")

    async def async_update_article(self, article_id: int, fields: dict[str, Any]) -> None:
        """Changes some of an article's fields. The article is looked up first: Joomla answers a PATCH of a missing
        article with a 400 about its check-out, not a 404."""
        await self.async_get_article(article_id)
        await self._request("PATCH", f"content/articles/{int(article_id)}", body=fields)

    async def async_upload_image(self, folder: str, name: str, content: bytes) -> str:
        """Puts a picture in the site's images folder (images/<folder>/<name>) through the Media web service;
        returns its site path. A file already there is left alone: the picture gets the next free name (name-2...)."""
        folder = folder.strip("/")
        if folder:
            try:  # The folder first: Joomla does not make it for a file.
                await self._request("POST", "media/files", body={"path": f"local-images:/{folder}"})
            except JoomlaConflictError:
                pass
        stem, dot, ext = name.rpartition(".")
        if not dot:
            stem, ext = name, ""
        data = base64.b64encode(content).decode()
        for number in range(1, 100):
            file = f"{stem}{'' if number == 1 else f'-{number}'}{dot}{ext}"
            path = f"{folder}/{file}" if folder else file
            try:
                await self._request("POST", "media/files", body={"path": f"local-images:/{path}", "content": data})
            except JoomlaConflictError:
                continue
            return f"images/{path}"
        raise JoomlaRequestError(f"images/{folder}: {name} and its 98 numbered names are all taken")
