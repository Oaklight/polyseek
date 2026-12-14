"""Marginalia search provider.

Two modes, selected automatically:

1. **Marginalia Search API v2** (preferred) — used when ``MARGINALIA_API_KEY``
   is set (or ``api_key=`` is passed). Endpoint:
   ``GET https://api2.marginalia-search.com/search?query=...&count=N``
   with an ``API-Key: <key>`` header. Supports the optional ``timeout``,
   ``dc`` and ``page`` query parameters.

2. **Deprecated public endpoint** (fallback) — used when no API key is
   configured. ``GET https://api.marginalia.nu/public/search/{query}?count=N``.
   This endpoint is rate-limited and deprecated; a warning is logged at
   construction time.

Set ``MARGINALIA_BASE_URL`` to override the base URL in either mode.
Response shape (both modes): ``{query, license, results: [{url, title, description, ...}]}``
"""

from __future__ import annotations

import os
import urllib.parse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import cast

from .._vendor.httpclient import Client, HTTPError, HttpTimeoutError, Response
from .._vendor.structlog import get_logger
from ..base import TIMEOUT_DEFAULT, BaseSearch, SearchBackendError
from ..search_result import SearchResult

logger = get_logger()

DEFAULT_BASE_URL = "https://api.marginalia.nu"
V2_BASE_URL = "https://api2.marginalia-search.com"
API_KEY_ENV = "MARGINALIA_API_KEY"
BASE_URL_ENV = "MARGINALIA_BASE_URL"


def _parse_retry_after(value: str | None) -> int | None:
    """Parse a Retry-After header into seconds (best effort)."""
    if not value:
        return None
    value = str(value).strip()
    try:
        seconds = int(value)
        return max(0, seconds)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int((dt - datetime.now(timezone.utc)).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return None


def _header(headers, name: str) -> str | None:
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if getter is None:
        return None
    value = getter(name)
    if value is None:
        value = getter(name.lower())
    if value is None:
        value = getter(name.title())
    return str(value) if value is not None else None


class MarginaliaSearch(BaseSearch):
    """Marginalia search.

    Uses the Marginalia Search API v2 when an API key is available
    (``MARGINALIA_API_KEY`` env var or ``api_key=``), otherwise falls back
    to the deprecated public endpoint with a warning.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
    ):
        self.api_key = api_key if api_key is not None else (os.getenv(API_KEY_ENV) or None)

        explicit_base = base_url or os.getenv(BASE_URL_ENV)
        if explicit_base:
            self.base_url = explicit_base.rstrip("/")
            self._use_v2 = bool(self.api_key)
        elif self.api_key:
            self.base_url = V2_BASE_URL
            self._use_v2 = True
        else:
            self.base_url = DEFAULT_BASE_URL
            self._use_v2 = False
            logger.warning(
                f"{API_KEY_ENV} is not set; falling back to the deprecated "
                f"public endpoint {DEFAULT_BASE_URL} (rate-limited). "
                f"Set {API_KEY_ENV} to use the Marginalia Search API v2."
            )

    def _is_configured(self) -> bool:
        return True

    def _build_headers(self, api_key: str | None = None) -> dict:
        key = api_key if api_key is not None else self.api_key
        headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }
        if self._use_v2 and key:
            headers["API-Key"] = key
        return headers

    def search(
        self,
        query: str,
        *,
        max_results: int = 5,
        timeout: float = TIMEOUT_DEFAULT,
        dc: str | None = None,
        page: int | None = None,
        api_timeout: int | None = None,
        **kwargs,
    ) -> list[SearchResult]:
        """Search Marginalia.

        Args:
            query: Search query.
            max_results: Maximum number of results (1-100).
            timeout: HTTP client timeout in seconds.
            dc: (v2 only) Marginalia data center to query.
            page: (v2 only) Result page (0-indexed).
            api_timeout: (v2 only) Value for the ``timeout`` query parameter
                sent to the Marginalia API (server-side search time budget,
                in the units documented by Marginalia).
        """
        if not query.strip():
            logger.warning("Empty query provided")
            return []
        count = max(1, min(max_results, 100))
        return self._search_impl(
            query=query,
            count=count,
            timeout=timeout,
            dc=dc,
            page=page,
            api_timeout=api_timeout,
            **kwargs,
        )

    def _build_url(self, query: str, *, count: int, dc: str | None, page: int | None, api_timeout: int | None) -> str:
        if self._use_v2:
            params = {"query": query, "count": str(count)}
            if api_timeout is not None:
                params["timeout"] = str(int(api_timeout))
            if dc is not None:
                params["dc"] = str(dc)
            if page is not None:
                params["page"] = str(int(page))
            return f"{self.base_url}/search?{urllib.parse.urlencode(params)}"
        encoded = urllib.parse.quote(query, safe="")
        return f"{self.base_url}/public/search/{encoded}?count={count}"

    def _search_impl(self, query: str, **kwargs) -> list[SearchResult]:
        if not query.strip():
            logger.warning("Empty query provided")
            return []
        count = kwargs.get("count", 5)
        # clamp 1-100
        count = max(1, min(int(count), 100))
        timeout = kwargs.get("timeout", TIMEOUT_DEFAULT)
        url = self._build_url(
            query,
            count=count,
            dc=kwargs.get("dc"),
            page=kwargs.get("page"),
            api_timeout=kwargs.get("api_timeout"),
        )

        try:
            with Client(timeout=timeout) as client:
                response = cast(
                    Response, client.get(url, headers=self._build_headers())
                )
                self._raise_for_status(response)
                data = response.json()
                results = self._parse_results(data)
                logger.info(
                    f"Marginalia search for '{query}' returned {len(results)} results"
                )
                return results
        except HttpTimeoutError as e:
            raise SearchBackendError(
                f"Marginalia API timed out after {timeout}s"
            ) from e
        except HTTPError as e:
            if e.status_code in (429, 503):
                raise SearchBackendError(
                    f"Marginalia API rate limited ({e.status_code}): {str(e.body)[:200]}"
                ) from e
            raise SearchBackendError(
                f"Marginalia API HTTP {e.status_code}: {str(e.body)[:200]}"
            ) from e
        except SearchBackendError:
            raise
        except Exception as e:
            raise SearchBackendError(f"Marginalia API request failed: {e}") from e

    def _raise_for_status(self, response) -> None:
        """Raise SearchBackendError for error responses, surfacing Retry-After.

        Falls back to ``response.raise_for_status()`` when the response does
        not expose an integer ``status_code`` (e.g. mocked responses in tests).
        """
        status = getattr(response, "status_code", None)
        if not isinstance(status, int) or status < 400:
            response.raise_for_status()
            return
        retry_after = _parse_retry_after(_header(getattr(response, "headers", None), "retry-after"))
        body = ""
        try:
            body = str(getattr(response, "text", "") or "")[:200]
        except Exception:
            body = ""
        if status in (429, 503):
            msg = f"Marginalia API rate limited ({status})"
            if retry_after is not None:
                msg += f"; retry after {retry_after}s"
                logger.warning(f"Marginalia rate limited (HTTP {status}); Retry-After: {retry_after}s")
            else:
                logger.warning(f"Marginalia rate limited (HTTP {status}); no Retry-After header")
            if body:
                msg += f": {body}"
            raise SearchBackendError(msg)
        raise SearchBackendError(f"Marginalia API HTTP {status}: {body}")

    def _parse_results(self, raw_results: dict) -> list[SearchResult]:
        results: list[SearchResult] = []
        for item in raw_results.get("results", []):
            results.append(
                SearchResult(
                    title=item.get("title", "No title") or "No title",
                    url=item.get("url", ""),
                    content=item.get("description", "No content available")
                    or "No content available",
                    score=float(item.get("score", 1.0))
                    if item.get("score") is not None
                    else 1.0,
                )
            )
        return results
