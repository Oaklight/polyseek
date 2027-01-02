"""Unified WebSearch entry point.

Wraps all available search providers behind a single ``search()`` method with an
``engine`` selector.  Three modes:

- ``"auto"`` (default) — try engines sequentially in priority order, return
  the first successful result.
- ``"parallel"`` — query multiple engines concurrently and re-rank
  results (BM25F fused with engine rank).
- ``"<name>"`` — use a specific engine directly.

Engines are instantiated lazily and skipped when their API keys are missing.
"""

from __future__ import annotations

import json
import os
import types
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Literal, TypedDict, cast

from ._vendor.structlog import get_logger
from .base import TIMEOUT_DEFAULT, BaseSearch
from .rerank import deduplicate_results
from .search_result import SearchResult, SearchResultPage

logger = get_logger()


#: Minimum byte cap for a JSON result array: ``[]`` is two bytes.
_MIN_JSON_ARRAY_BYTES = 2


def _validate_non_negative_int(value: object, name: str) -> int:
    """Return *value* as a non-negative int, rejecting bool and non-ints."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")
    return value


def _validate_max_bytes(value: int | None) -> int | None:
    """Validate the optional hard byte cap (at least the empty array size)."""
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < _MIN_JSON_ARRAY_BYTES
    ):
        raise ValueError(
            f"max_bytes must be an integer >= {_MIN_JSON_ARRAY_BYTES}, got {value!r}"
        )
    return value


def _result_payload(result: SearchResult) -> dict[str, object]:
    """Return the JSON-offset view of one result row."""
    return {
        "title": result.title,
        "url": result.url,
        "content": result.content,
        "score": result.score,
    }


def _json_byte_length(value: object) -> int:
    """Return the compact UTF-8 JSON byte length of *value*."""
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return len(text.encode("utf-8"))


def _cut_utf8(text: str, cap: int) -> str:
    """Truncate *text* to at most *cap* UTF-8 bytes on a character boundary."""
    raw = text.encode("utf-8")
    if len(raw) <= cap:
        return text
    cut = raw[: max(cap, 0)]
    while cut:
        try:
            return cut.decode("utf-8")
        except UnicodeDecodeError:
            cut = cut[:-1]
    return ""


def _trim_first_row_content(
    result: SearchResult, max_bytes: int, skeleton_bytes: int
) -> str | None:
    """Return the longest prefix of ``result.content`` whose JSON row fits.

    JSON escaping can make a character longer than its UTF-8 bytes (a quote,
    backslash or newline expands), so a raw byte budget is not enough.  The
    encoded row size is checked while binary-searching for the longest
    UTF-8-boundary prefix that fits within *max_bytes*.

    Args:
        result: Row whose content is trimmed.
        max_bytes: Hard cap for the whole JSON array.
        skeleton_bytes: JSON size of the row with empty ``content``.

    Returns:
        The trimmed content, or ``None`` when no non-empty prefix fits.
    """
    budget = max_bytes - _MIN_JSON_ARRAY_BYTES - skeleton_bytes
    if budget <= 0 or not result.content:
        return None
    upper = min(len(result.content.encode("utf-8")), budget)
    best: str | None = None
    low, high = 1, upper
    while low <= high:
        mid = (low + high) // 2
        candidate = _cut_utf8(result.content, mid)
        if not candidate:
            low = mid + 1
            continue
        row = _result_payload(result)
        row["content"] = candidate
        if _MIN_JSON_ARRAY_BYTES + _json_byte_length(row) <= max_bytes:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return best


def _apply_max_bytes(
    results: list[SearchResult], max_bytes: int | None
) -> tuple[list[SearchResult], bool, int]:
    """Cap the JSON-array payload to *max_bytes*.

    Rows are kept in order until the next one would cross the cap; trailing
    rows are dropped.  If even the first row does not fit, its ``content`` is
    trimmed on a UTF-8 boundary and within the JSON-encoded byte budget so at
    least a head of the result is returned.

    Returns:
        ``(kept_rows, truncated, byte_length)`` where *byte_length* is the
        compact JSON array size of *kept_rows* in UTF-8 bytes.
    """
    if max_bytes is None:
        payload = [_result_payload(r) for r in results]
        return list(results), False, _json_byte_length(payload)

    kept: list[SearchResult] = []
    sizes = [_json_byte_length(_result_payload(r)) for r in results]
    used = _MIN_JSON_ARRAY_BYTES  # brackets of the JSON array
    truncated = False
    for index, result in enumerate(results):
        extra = sizes[index] + (1 if kept else 0)  # comma before next row
        if used + extra <= max_bytes:
            kept.append(result)
            used += extra
            continue
        truncated = True
        if not kept:
            # Trim the first row's content to the remaining encoded budget.
            skeleton = _result_payload(result)
            skeleton["content"] = ""
            trimmed = _trim_first_row_content(
                result, max_bytes, _json_byte_length(skeleton)
            )
            if trimmed:
                row = _result_payload(result)
                row["content"] = trimmed
                kept.append(
                    SearchResult(
                        title=result.title,
                        url=result.url,
                        content=trimmed,
                        score=result.score,
                    )
                )
                used = _MIN_JSON_ARRAY_BYTES + _json_byte_length(row)
        break
    return kept, truncated, used


def _build_page(
    all_results: list[SearchResult],
    *,
    offset: int,
    limit: int,
    max_bytes: int | None,
) -> SearchResultPage:
    """Slice one page out of *all_results* and attach paging metadata."""
    raw_page = list(all_results[offset : offset + limit]) if limit > 0 else []
    full_page_hint = limit > 0 and len(raw_page) == limit
    kept, truncated_bytes, byte_length = _apply_max_bytes(raw_page, max_bytes)
    if truncated_bytes:
        if kept:
            has_more = len(raw_page) > len(kept) or full_page_hint
            next_offset = offset + len(kept) if has_more else None
        else:
            has_more = False
            next_offset = None
    else:
        has_more = full_page_hint
        next_offset = offset + len(kept) if has_more else None
    return SearchResultPage(
        kept,
        offset=offset,
        limit=limit,
        next_offset=next_offset,
        has_more=has_more,
        total=None,
        max_bytes=max_bytes,
        byte_length=byte_length,
        truncated_bytes=truncated_bytes,
    )


class _RerankKwargs(TypedDict, total=False):
    """Typed kwargs forwarded from :class:`WebSearch` to ``deduplicate_results``."""

    enabled: bool | None
    rrf_k: float | None
    engine_weight: float | None
    bm25_weight: float | None
    title_weight: float | None
    content_weight: float | None
    url_weight: float | None
    k1: float | None
    b: float | None


# Static type for the ``engine`` parameter. Always exposed in source-level
# tooling and IDE introspection. At instance construction time this may be
# narrowed dynamically to only the actually-configured engines (see
# ``WebSearch.__init__``), so the schema seen by an LLM client reflects the
# real runtime availability.
EngineName = Literal[
    "auto",
    "parallel",
    "brave",
    "tavily",
    "searxng",
    "brightdata",
    "scrapeless",
    "serper",
    "reddit",
    "github",
    "mwmbl",
    "marginalia",
]


# Default engine priority for the "auto" mode. Paid / higher-quality providers
# come first so that "auto" yields the best results when keys are available.
# Override at runtime via the ``WEBSEARCH_PRIORITY`` environment variable
# (comma-separated names, e.g. ``"searxng,brave,tavily"``).
_DEFAULT_PRIORITY: tuple[str, ...] = (
    "tavily",
    "brave",
    "serper",
    "brightdata",
    "scrapeless",
    "searxng",
)

# Default engines to query in parallel mode.
# Override via ``WEBSEARCH_PARALLEL_ENGINES`` env var (comma-separated).
_DEFAULT_PARALLEL_ENGINES: tuple[str, ...] = ("brightdata", "brave")


# Maps engine name -> (module path, class name). Lazily imported so unused
# providers don't pay the import cost.
_ENGINE_REGISTRY: dict[str, tuple[str, str]] = {
    "brave": (".engines.brave", "BraveSearch"),
    "tavily": (".engines.tavily", "TavilySearch"),
    "searxng": (".engines.searxng", "SearXNGSearch"),
    "brightdata": (
        ".engines.brightdata",
        "BrightDataSearch",
    ),
    "scrapeless": (
        ".engines.scrapeless",
        "ScrapelessSearch",
    ),
    "serper": (".engines.serper", "SerperSearch"),
    "reddit": (".engines.reddit", "RedditSearch"),
    "github": (".engines.github", "GitHubSearch"),
    "mwmbl": (".engines.mwmbl", "MwmblSearch"),
    "marginalia": (
        ".engines.marginalia",
        "MarginaliaSearch",
    ),
}


def _load_engine_class(name: str) -> type[BaseSearch]:
    """Import and return the engine class for ``name``.

    Args:
        name: Engine identifier (e.g. ``"brave"``).

    Returns:
        The provider class.

    Raises:
        ValueError: If ``name`` is not a known engine.
        ImportError: If the engine module cannot be imported.
    """
    if name not in _ENGINE_REGISTRY:
        raise ValueError(
            f"Unknown polyseek engine: {name!r}. Available: {sorted(_ENGINE_REGISTRY)}"
        )
    module_path, class_name = _ENGINE_REGISTRY[name]
    import importlib

    module = importlib.import_module(module_path, package=__package__)
    return getattr(module, class_name)


def _resolve_priority(priority: str | None = None) -> list[str]:
    """Resolve the engine priority order.

    Lookup order:
        1. Explicit ``priority`` argument (comma-separated string)
        2. ``WEBSEARCH_PRIORITY`` environment variable
        3. ``_DEFAULT_PRIORITY``

    Unknown engine names are silently dropped with a warning.

    Args:
        priority: Optional comma-separated engine names.

    Returns:
        Ordered list of valid engine names.
    """
    raw = priority or os.getenv("WEBSEARCH_PRIORITY")
    if not raw:
        return list(_DEFAULT_PRIORITY)

    names = [p.strip().lower() for p in raw.split(",") if p.strip()]
    valid: list[str] = []
    for n in names:
        if n in _ENGINE_REGISTRY:
            valid.append(n)
        else:
            logger.warning(
                f"Ignoring unknown engine in WEBSEARCH_PRIORITY: {n!r}. "
                f"Available: {sorted(_ENGINE_REGISTRY)}"
            )
    return valid or list(_DEFAULT_PRIORITY)


def _resolve_parallel_engines() -> list[str]:
    """Resolve which engines to use in parallel mode.

    Reads from ``WEBSEARCH_PARALLEL_ENGINES`` env var (comma-separated),
    falling back to ``_DEFAULT_PARALLEL_ENGINES``.

    Returns:
        List of valid engine names for parallel queries.
    """
    raw = os.getenv("WEBSEARCH_PARALLEL_ENGINES")
    if not raw:
        return list(_DEFAULT_PARALLEL_ENGINES)

    names = [p.strip().lower() for p in raw.split(",") if p.strip()]
    valid = [n for n in names if n in _ENGINE_REGISTRY]
    if not valid:
        logger.warning(
            "WEBSEARCH_PARALLEL_ENGINES contained no valid engines; using defaults"
        )
        return list(_DEFAULT_PARALLEL_ENGINES)
    return valid


class WebSearch:
    """Unified web search entry point that dispatches to multiple providers.

    Users can either let the wrapper auto-select the best configured provider
    (``engine="auto"``), query multiple engines in parallel for higher quality
    results (``engine="parallel"``), or pin a specific engine.  Unconfigured
    engines (missing API keys) are skipped automatically.
    """

    def __init__(
        self,
        priority: str | None = None,
        rerank_enabled: bool | None = None,
        rerank_rrf_k: float | None = None,
        rerank_engine_weight: float | None = None,
        rerank_bm25_weight: float | None = None,
        rerank_title_weight: float | None = None,
        rerank_content_weight: float | None = None,
        rerank_url_weight: float | None = None,
        rerank_k1: float | None = None,
        rerank_b: float | None = None,
    ):
        """Initialize the unified WebSearch wrapper.

        Args:
            priority: Optional comma-separated engine priority. Falls back to
                ``WEBSEARCH_PRIORITY`` env var, then ``_DEFAULT_PRIORITY``.
            rerank_enabled: Master switch for deduplication + BM25 re-ranking
                in ``engine="parallel"``.  ``None`` reads
                ``POLYSEEK_RERANK_ENABLED`` (default enabled).
            rerank_rrf_k, rerank_engine_weight, rerank_bm25_weight,
                rerank_title_weight, rerank_content_weight, rerank_url_weight,
                rerank_k1, rerank_b: Tunables for the reranker.  Priority:
                explicit arg > ``POLYSEEK_RERANK_*`` env var > default.
        """
        self._priority: list[str] = _resolve_priority(priority)
        self._parallel_engines: list[str] = _resolve_parallel_engines()
        # Cache instantiated engines (configured ones only)
        self._engine_cache: dict[str, BaseSearch] = {}
        # Narrow the ``engine`` parameter type to only the configured engines
        self._narrow_engine_annotation()

        # Rerank config: explicit arg wins over POLYSEEK_RERANK_* env vars, then defaults.
        self._rerank_kwargs: _RerankKwargs = {
            "enabled": rerank_enabled,
            "rrf_k": rerank_rrf_k,
            "engine_weight": rerank_engine_weight,
            "bm25_weight": rerank_bm25_weight,
            "title_weight": rerank_title_weight,
            "content_weight": rerank_content_weight,
            "url_weight": rerank_url_weight,
            "k1": rerank_k1,
            "b": rerank_b,
        }

    def _narrow_engine_annotation(self) -> None:
        """Replace ``self.search`` with a per-instance copy whose ``engine``
        annotation is narrowed to ``Literal["auto", "parallel", *configured]``.

        Called from ``__init__``. No-op when no engines are configured.
        """
        configured = self._configured_engine_names()
        if not configured:
            return

        original = type(self).search
        new_func = types.FunctionType(
            original.__code__,
            original.__globals__,
            name=original.__name__,
            argdefs=original.__defaults__,
            closure=original.__closure__,
        )
        new_func.__doc__ = original.__doc__
        new_func.__qualname__ = original.__qualname__
        new_func.__kwdefaults__ = original.__kwdefaults__
        new_func.__annotations__ = dict(original.__annotations__)
        narrowed_literal = Literal.__getitem__(("auto", "parallel", *configured))  # type: ignore[arg-type]
        new_func.__annotations__["engine"] = narrowed_literal
        meta = getattr(original, "__tool_metadata__", None)
        if meta is not None:
            vars(new_func)["__tool_metadata__"] = dict(meta)
        vars(self)["search"] = types.MethodType(new_func, self)

    def _configured_engine_names(self) -> list[str]:
        """Return configured engine names, priority engines first.

        Returns:
            List of engine names with valid API keys. Priority engines
            appear first, followed by any other configured engines
            (e.g. reddit, github) in registry order.
        """
        priority_configured = [
            n for n in self._priority if self._get_engine(n) is not None
        ]
        priority_set = set(self._priority)
        other_configured = [
            n
            for n in _ENGINE_REGISTRY
            if n not in priority_set and self._get_engine(n) is not None
        ]
        return priority_configured + other_configured

    def _is_configured(self) -> bool:
        """Configured iff at least one underlying engine is configured."""
        return bool(self._configured_engine_names())

    def _get_engine(self, name: str) -> BaseSearch | None:
        """Return a configured engine instance for ``name``, or ``None``.

        Lazily instantiates and caches the engine.

        Args:
            name: Engine identifier.

        Returns:
            Configured ``BaseSearch`` instance, or ``None``.
        """
        if name in self._engine_cache:
            return self._engine_cache[name]

        try:
            cls = _load_engine_class(name)
            instance = cls()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"Failed to construct engine {name!r}: {e}")
            return None

        if not instance._is_configured():
            logger.debug(f"Engine {name!r} is not configured (missing API key)")
            return None

        self._engine_cache[name] = instance
        return instance

    def list_engines(self) -> dict[str, bool]:
        """List all known search engines and whether each is currently configured.

        Returns:
            Mapping of engine name -> True if the engine has valid API keys
            and is ready to use, False otherwise.
        """
        result: dict[str, bool] = {}
        for name in _ENGINE_REGISTRY:
            result[name] = self._get_engine(name) is not None
        return result

    def search(
        self,
        query: str,
        *,
        count: int = 5,
        engine: EngineName = "auto",
        fallback: bool = False,
        timeout: float = TIMEOUT_DEFAULT,
        offset: int = 0,
        limit: int | None = None,
        max_bytes: int | None = None,
    ) -> SearchResultPage:
        """Perform a web search via the selected engine.

        This is the primary tool for web search. Just pass a query — the
        engine is selected automatically from configured providers (Brave,
        Tavily, SearXNG, etc.) with built-in fallback. You do NOT need to
        pick a specific engine unless you have a reason to.

        Use ``engine="parallel"`` to query multiple engines simultaneously
        and get deduplicated, re-ranked results for higher quality.

        Results can be paged with ``offset`` and ``limit`` (or the legacy
        ``count``).  The returned :class:`SearchResultPage` is a
        ``list[SearchResult]`` and also reports ``next_offset``, ``has_more``
        and byte-cap metadata.  When a full page is returned
        (``len(results) == limit``), call again with
        ``offset=previous_offset + len(results)`` to fetch the next page.

        IMPORTANT: For time-sensitive queries (e.g., "recent news", "latest
        updates", "today's events"), first obtain the current date/time using
        the datetime tool. You have no inherent sense of current time.

        Args:
            query: The search query string.
            count: Legacy number of results to return (default 5, max 20).
                Used as the page size when ``limit`` is omitted.
            engine: Search provider. Leave as ``"auto"`` (recommended) to let
                the server pick the best available engine. Use ``"parallel"``
                to query multiple engines and merge results. Only set a
                specific engine name if you need a particular provider.
            fallback: If True and the chosen engine fails, automatically try
                the next available engine instead of raising an error.
                Ignored when ``engine="parallel"`` (parallel mode has
                built-in per-engine error handling).
            timeout: Request timeout in seconds.
            offset: 0-based index of the first result row to return.
            limit: Maximum number of result rows to return in this page.
                Overrides ``count`` when given; validated as a non-negative
                integer.  0 returns an empty page.
            max_bytes: Optional hard cap on the UTF-8 byte length of the
                returned compact JSON array.  Rows are dropped from the tail
                (or the first row's ``content`` is trimmed) to fit.

        Returns:
            A :class:`SearchResultPage` (a ``list[SearchResult]``) with
            paging metadata attributes ``offset``, ``limit``, ``returned``,
            ``next_offset``, ``has_more``, ``total``, ``max_bytes``,
            ``byte_length`` and ``truncated_bytes``.  Each result has
            ``title``, ``url``, ``content`` and ``score``.

        Raises:
            ValueError: Unknown engine name, or invalid offset/limit/max_bytes.
            RuntimeError: No engine available (auto mode), or requested engine
                unavailable with ``fallback=False``.
        """
        offset = _validate_non_negative_int(offset, "offset")
        if limit is not None:
            limit = _validate_non_negative_int(limit, "limit")
        max_bytes = _validate_max_bytes(max_bytes)
        effective_limit = limit if limit is not None else count
        if isinstance(effective_limit, bool) or not isinstance(effective_limit, int):
            raise ValueError(
                f"limit must be a non-negative integer, got {effective_limit!r}"
            )
        if effective_limit < 0:
            raise ValueError(
                f"limit must be a non-negative integer, got {effective_limit!r}"
            )

        if not query or not query.strip() or effective_limit == 0:
            return _build_page(
                [], offset=offset, limit=effective_limit, max_bytes=max_bytes
            )

        fetch_count = offset + effective_limit
        engine = cast(EngineName, engine.lower().strip())

        if engine == "auto":
            results = self._search_auto(
                query,
                exclude=None,
                max_results=fetch_count,
                timeout=timeout,
            )
            return _build_page(
                results, offset=offset, limit=effective_limit, max_bytes=max_bytes
            )

        if engine == "parallel":
            results = self._search_parallel(
                query,
                max_results=fetch_count,
                timeout=timeout,
            )
            return _build_page(
                results, offset=offset, limit=effective_limit, max_bytes=max_bytes
            )

        if engine not in _ENGINE_REGISTRY:
            raise ValueError(
                f"Unknown polyseek engine: {engine!r}. "
                f"Available: {sorted(_ENGINE_REGISTRY)} or 'auto' or 'parallel'"
            )

        instance = self._get_engine(engine)
        if instance is None:
            msg = f"Engine {engine!r} is not configured (missing API key)"
            if not fallback:
                raise RuntimeError(msg)
            logger.info(f"{msg}; falling back to auto chain")
            results = self._search_auto(
                query,
                exclude={engine},
                max_results=fetch_count,
                timeout=timeout,
            )
            return _build_page(
                results, offset=offset, limit=effective_limit, max_bytes=max_bytes
            )

        try:
            results = instance.search(query, max_results=fetch_count, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            if not fallback:
                raise
            logger.warning(
                f"Engine {engine!r} raised {type(e).__name__}: {e}; "
                f"falling back to auto chain"
            )
            results = self._search_auto(
                query,
                exclude={engine},
                max_results=fetch_count,
                timeout=timeout,
            )
        return _build_page(
            results, offset=offset, limit=effective_limit, max_bytes=max_bytes
        )

    # ── Internal strategies ──────────────────────────────────────────────

    def _search_auto(
        self,
        query: str,
        *,
        exclude: set[str] | None = None,
        max_results: int = 5,
        timeout: float = TIMEOUT_DEFAULT,
    ) -> list[SearchResult]:
        """Try engines in priority order; return the first successful result.

        Automatically skips unconfigured and failing engines.

        Args:
            query: Search query.
            exclude: Engine names to skip.
            max_results: Result cap.
            timeout: Per-request timeout.

        Returns:
            Search results from the first successful engine.

        Raises:
            RuntimeError: If no configured engine succeeds.
        """
        skip = exclude or set()
        last_error: Exception | None = None
        attempted: list[str] = []

        for name in self._priority:
            if name in skip:
                continue
            instance = self._get_engine(name)
            if instance is None:
                continue
            attempted.append(name)
            try:
                logger.debug(f"Trying engine {name!r} for query {query!r}")
                results = instance.search(
                    query,
                    max_results=max_results,
                    timeout=timeout,
                )
                if results:
                    return results
                logger.debug(f"Engine {name!r} returned no results; trying next")
            except Exception as e:  # noqa: BLE001
                last_error = e
                logger.debug(
                    f"Engine {name!r} raised {type(e).__name__}: {e}; trying next"
                )

        if not attempted:
            raise RuntimeError(
                "No polyseek engines are configured. Set at least one of: "
                f"{sorted(f'{n.upper()}_API_KEY' for n in _ENGINE_REGISTRY)}"
            )

        if last_error is not None:
            raise RuntimeError(
                f"All attempted engines failed ({attempted}). "
                f"Last error: {type(last_error).__name__}: {last_error}"
            ) from last_error

        return []

    def _search_parallel(
        self,
        query: str,
        *,
        max_results: int = 5,
        timeout: float = TIMEOUT_DEFAULT,
    ) -> list[SearchResult]:
        """Query multiple engines concurrently, deduplicate, and re-rank.

        Engines are read from ``WEBSEARCH_PARALLEL_ENGINES`` (default:
        ``brightdata,brave``).  Unconfigured engines are skipped.  Individual
        engine failures are logged but do not abort the search — results from
        successful engines are still returned.

        Args:
            query: Search query.
            max_results: Maximum number of results after deduplication.
            timeout: Per-engine timeout.

        Returns:
            Deduplicated, re-ranked results (engine rank fused with BM25).

        Raises:
            RuntimeError: If no parallel engines are configured.
        """
        # Resolve which engines to use, skipping unconfigured ones.
        engines: list[tuple[str, BaseSearch]] = []
        for name in self._parallel_engines:
            instance = self._get_engine(name)
            if instance is not None:
                engines.append((name, instance))

        if not engines:
            logger.info("No parallel engines configured; falling back to auto")
            return self._search_auto(
                query,
                max_results=max_results,
                timeout=timeout,
            )

        # Query all engines concurrently, keeping each engine's results in
        # the order the engine returned them. The merged list is built in
        # configured-engine order afterwards so downstream re-ranking sees a
        # deterministic order and each result carries its rank within its
        # originating engine.
        per_engine: dict[str, list[SearchResult]] = {}
        engine_names = [name for name, _ in engines]
        logger.debug(f"Parallel search with engines: {engine_names}")

        with ThreadPoolExecutor(max_workers=len(engines)) as pool:
            futures = {
                pool.submit(
                    inst.search,
                    query,
                    max_results=max_results,
                    timeout=timeout,
                ): name
                for name, inst in engines
            }
            for future in as_completed(futures):
                name = futures[future]
                try:
                    results = future.result()
                    if results:
                        per_engine[name] = list(results)
                        logger.debug(f"Engine {name!r} returned {len(results)} results")
                    else:
                        logger.debug(f"Engine {name!r} returned no results")
                except Exception as e:  # noqa: BLE001
                    logger.warning(
                        f"Parallel engine {name!r} failed: {type(e).__name__}: {e}"
                    )

        merged: list[SearchResult] = []
        for name in engine_names:
            for rank, result in enumerate(per_engine.get(name, []), start=1):
                vars(result)["_engine_rank"] = rank  # consumed (and stripped) by rerank
                merged.append(result)

        if not merged:
            logger.info("All parallel engines returned empty; falling back to auto")
            return self._search_auto(
                query,
                max_results=max_results,
                timeout=timeout,
            )

        # Deduplicate and re-rank (engine-rank + BM25 fusion).
        deduped = deduplicate_results(merged, query, **self._rerank_kwargs)
        return deduped[:max_results]
