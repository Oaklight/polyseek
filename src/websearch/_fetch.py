"""Minimal content fetch helper for the standalone package.

Only implements what ``BaseSearch._fetch_webpage_content`` needs: a
``fetch_content(url, timeout, proxy)`` returning a dict with a ``content``
key (plain text extracted from HTML). For rich fetches (JS rendering, etc.)
consumers should use the host application's fetch implementation.
"""

from __future__ import annotations

from typing import Any

from typing import cast

from ._vendor.httpclient import Client, Response
from ._vendor.soup import Soup


class Fetch:
    def fetch_content(
        self,
        url: str,
        *,
        timeout: float = 10.0,
        proxy: str | None = None,
        **_: Any,
    ) -> dict:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        }
        client_kwargs: dict[str, Any] = {"timeout": timeout}
        if proxy:
            client_kwargs["proxy"] = proxy
        with Client(**client_kwargs) as client:
            resp = cast(Response, client.get(url, headers=headers))
            resp.raise_for_status()
            html = resp.text
        text = Soup(html).get_text(" ", strip=True)
        return {"content": text, "url": url}
