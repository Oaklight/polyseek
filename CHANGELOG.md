# Changelog

All notable changes to **polyseek** are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

Polyseek was extracted from [toolregistry-hub](https://github.com/Oaklight/toolregistry-hub)
at hub **v0.13.0** (2026-11-10). The entries below for versions `<= 0.13.0` are
carried forward from the hub changelog (with search-related items only), so the
version lineage remains continuous: this package is the same code, now released
on its own. Tags `v0.1.0`–`v0.4.0` on this repository were pre-release tags made
under its earlier names (`websearch` → `searchweb` → `polyseek`); the first
published release of the standalone package is **0.14.0**.

## [Unreleased]

### Added

- **Producer-side search paging**: `WebSearch.search` now accepts `offset`
  (0-based result index), `limit` (page size, overriding legacy `count`) and
  `max_bytes` (hard UTF-8 cap on the returned JSON array). Results are paged
  before serialization and returned as `SearchResultPage`, a
  `list[SearchResult]` subclass that carries `offset`, `limit`, `returned`,
  `next_offset`, `has_more`, `total`, `max_bytes`, `byte_length` and
  `truncated_bytes` metadata. All modes (`auto`, `parallel`, specific engine,
  fallback) page consistently; `offset`/`limit` are validated as non-negative
  integers and existing calls keep returning the head of the result list.
- **Academic search (`polyseek.academics`)**: the academic search subsystem
  moved here from `toolregistry-hub`. `AcademicSearch` dispatches to the
  OpenAlex and arXiv engines (`OpenAlexSearch`, `ArxivSearch`) with the same
  `engine` / `count` / `fallback` / `timeout` options and
  `ACADEMIC_SEARCH_PRIORITY` environment variable as before. `PaperResult` and
  `AcademicSearchBackendError` are exported from `polyseek`. OpenAlex works
  without a key via the polite pool (`OPENALEX_API_KEY` and `OPENALEX_MAILTO`
  are optional). Core stays zero-dependency.
- **Standalone server academic tools**: `polyseek.server.build_registry()`
  now also registers `AcademicSearch` under the `academics` namespace, so
  `polyseek-server` exposes `academics-search` and
  `academics-list_engines`. `@tool_metadata` is applied before
  `registry.register`: `academics-search` is `network` + `read_only`
  (`openWorldHint: true`, title `Academic Search`), and
  `academics-list_engines` is `read_only` only (`defer`, `openWorldHint:
  false`), matching the hub declarations and the tag audit.

### Changed

- **Server layer on toolregistry-server 0.13**: `polyseek-server` now uses
  `toolregistry_server.cli.CLI` with `openapi` / `mcp` / `gateway` / `keys`
  (plus `local-hub` / `hub-shim`) subcommands, so gateway authentication
  (`--tokens`, `--keys-db`) and the server admin panel (`gateway --admin
  --admin-token-file`) are available. Polyseek search flags (`--priority`,
  `--rerank-enabled`, `--rerank-*`) are accepted by the serving subcommands.
  A packaged empty default config (`src/polyseek/data/default.yaml`) is used
  when `--config` is omitted. Programmatic `build_registry` / `build_app` /
  `PolyseekApp` APIs are unchanged.
- **Breaking — CLI**: the old standalone flags are removed. `--reload` on
  `openapi` no longer exists (use `--config-reload` to watch the config
  file), and `openapi` now binds `0.0.0.0` by default (was `127.0.0.1`),
  matching `toolregistry-server`.
- **Breaking — Dependencies**: `polyseek[server]` now requires
  `toolregistry>=0.24.0,<1.0.0` and `toolregistry-server>=0.13.0`; all server
  extras share the same floor.
- **Breaking — Docker**: the image is built on
  `oaklight/toolregistry-server:0.13.0` and installs only `polyseek`. The
  default command is `polyseek-server gateway --host=0.0.0.0 --port=8000`.
  Compose runs one gateway service on port 8000 (`PORT`, default `8000`)
  instead of the three-service Caddy stack; `Caddyfile` and `GATEWAY_PORT`
  are removed.

### Fixed

- **Standalone server tool metadata**: `build_registry` now applies
  `@tool_metadata` before `registry.register(WebSearch, namespace="web")`.
  Previously the decoration ran after registration and was a no-op, so
  `web-search` and `web-list_engines` shipped without tags, hints or defer
  flags: `--profile local` did not disable `web-search`, and MCP tools
  carried no annotations. `web-list_engines` is local introspection only and
  now carries `READ_ONLY` without `NETWORK`, so the `local` profile disables
  `web-search` and keeps `web-list_engines` available.

## [0.16.1] - 2026-12-17

### Added

- BM25F + engine-rank fusion re-ranking for parallel search (`rerank.py`):
  URL normalization, deduplication, CJK tokenizer, BM25F scoring and RRF
  fusion (``RRF_K=60``). Configurable via ``WebSearch(rerank_*)`` kwargs or
  ``POLYSEEK_RERANK_*`` env vars; global kill switch
  ``POLYSEEK_RERANK_ENABLED`` read lazily per call.
- Standalone server layer (`server.py`, ``[server]`` extra): ``build_registry``,
  ``PolyseekApp`` and ``polyseek-server openapi|mcp|gateway`` expose
  ``web/search`` + ``web/list_engines`` via ``toolregistry-server``. Core
  stays zero-deps; ``[server]``, ``[server-openapi]``, ``[server-mcp]`` and
  ``[server-all]`` pull ``toolregistry`` + ``toolregistry-server``.
- Docker image now installs ``.[server]`` and serves ``polyseek-server openapi``.

### Fixed

- ``POLYSEEK_RERANK_ENABLED`` evaluated at import time — deployment env
  toggles set after import (e.g. Docker) had no effect. Now read lazily in
  ``resolve_rerank_params``.

## [0.14.0] - 2026-12-14

### Added

- Extracted the web search subsystem from toolregistry-hub into a standalone,
  zero-runtime-dependency package. Hub now mounts this repository as a git
  submodule (`src/toolregistry_hub/polyseek`) and attaches tool metadata at its
  boundary; the package itself has no `toolregistry` dependency.
- `polyseek.engines` subpackage: providers grouped as
  `engines.{brave, brightdata, github, marginalia, mwmbl, reddit, scrapeless, searxng, serper, tavily}`.
- `websearch_unified` module folded into `polyseek.unified` (lazy engine loading via
  package-relative imports).
- URL-normalising, BM25-fused deduplication (`dedup.deduplicate_results`):
  normalization (www-strip, trailing-slash strip, tracking-parameter removal),
  per-URL longest-content retention, and BM25 re-ranking.
- `py.typed` marker; full type coverage for the public API.

### Changed

- Package renamed `websearch` → `polyseek`; distribution renamed `searchweb` → `polyseek`;
  import package is `polyseek`.
- Providers export in connection-priority order (mwmbl, marginalia, searxng, brave,
  tavily, serper, brightdata, scrapeless, reddit, github).
- YaCy provider removed: no reliable public HTTP instance for programmatic use.
- Tool engine registry moved to lazy, package-relative imports; works both as a
  top-level install and mounted inside hub.

### Removed

- `registry` paths referencing `toolregistry_hub.websearch.*` (hub-side wiring replaced
  by the submodule mount and `toolregistry_hub.polyseek_tool` wrapper).

## Carried over from toolregistry-hub

### [0.12.0] — 2026-11-08

- **Tool names are client-safe and consistent** (#186, **breaking**): namespaces no longer
  contain `/` and redundant prefixes are gone. `web/websearch-search` → `web-search`,
  `web/websearch-list_engines` → `web-list_engines`, `web/fetch-fetch_content` →
  `web-fetch_content`; the individual providers register as `brave-search`,
  `tavily-search`, `searxng-search`, `brightdata-search`, `scrapeless-search` and
  `serper-search`. Every name now matches `[A-Za-z0-9_.-]{1,64}`.
- Config hot-reload, `--backend` flag pass-through (server-side items; listed for
  completeness of the era).

### [0.11.0] — 2026-10-23

- **Declared result schemas for structured tools** (#189): tools now publish an MCP
  `outputSchema` and return `structuredContent` alongside the text block.
- **MCP execution hints for the built-in tool set** (#280): `readOnlyHint`,
  `destructiveHint`, `idempotentHint`, `openWorldHint` and titles are declared, so
  MCP hosts can auto-approve read-only calls such as `websearch-search`.
- **SearXNG and Bright Data timeouts are errors, not empty results** (#211): a timeout
  now raises `SearchBackendError` ("timed out after Ns") instead of `[]`, matching the
  other engines; a genuinely empty result still returns `[]`.
- **Server floor is `toolregistry-server>=0.7.0`** (#187): typed tool results — web search
  returns real JSON objects.
- **A failing search engine is now an error, not an empty list** (#193): brave, tavily,
  serper, github and scrapeless raise `SearchBackendError` on HTTP errors, timeouts and
  exhausted keys; `auto`/`parallel` still fall back to other engines.

### [0.10.0] — 2026-09-16

- **GitHub search engine**: repository search via the REST API; unauthenticated for
  public repos, optional `GITHUB_TOKEN` for higher rate limits with multi-key rotation.
- **Reddit search engine**: Arctic Shift API (free, no auth); `r/<sub>` scoping in the query.

### [0.9.0] — 2026-06-21

- **Parallel multi-engine search with BM25 dedup** (#142): `engine="parallel"` fans out
  concurrently, dedupes by URL, re-ranks with BM25; engines configurable via
  `WEBSEARCH_PARALLEL_ENGINES`; unconfigured/failing engines auto-skipped with fallback
  to `auto`. `search()` signature: `max_results` renamed to `count`; `**kwargs` removed.
- **URL normalization for deduplication** (#143): strips `www.`, trailing slashes, and
  tracking parameters (`utm_*`, `fbclid`, `gclid`, `msclkid`, `mc_*`).
- New `dedup.py` module with `_normalize_url()`, `_tokenize()`, `_bm25_score()` and
  `deduplicate_results()`.

### [0.8.3] — 2026-06-03

- **SearXNG: JSON API requests now POST** (#115): SearXNG instances with `limiter: true`
  block GET for `format=json`; POST matches upstream docs. Silent `return []` on HTTP
  errors replaced with typed `SearchBackendError`.
- **Bright Data** aligned with the official MCP package interface; timeout increased.
- **Scrapeless**: timeout increased; `cast()` for type checker compatibility.

### [0.8.0] — 2026-04-06

- **Unified entry point**: `WebSearch` class with `engine=` selector registered as the
  single `web` tool; the individual provider tools deferred behind `discover_tools`.
- **Priority via `WEBSEARCH_PRIORITY`** (comma-separated; default paid-providers-first).
- **`websearch_legacy` removed**: Bing/Google HTML-scraping providers archived; all
  search now served by API-based providers.
- **SearXNG**: optional `api_key` parameter and `SEARXNG_API_KEY` env var for protected
  instances.
- API-key failover: automatic retry on 401/403/429 across all key-based engines.
- `_vendor` introduced: `httpclient` and `soup` replace httpx/bs4/beautifulsoup4.

### [0.7.0] — 2026-03-18

- **Serper provider** (`serper.dev`): Google SERP results, 2,500 free queries/month;
  country/language/location targeting.
- **Brave pricing note**: free plan removed (Feb 2026).

### [0.6.0] — 2026-03-10

- `@requires_env` decorator and `Configurable` protocol for deferred validation
  (`is_configured`), so engines initialise without keys and fail cleanly at call time.
- API-key management unified into `APIKeyParser` with round-robin rotation and cooldown.
- Nested namespaces for search tools (`web/brave_search`, …) ahead of the client-safe
  rename in 0.12.0.

### [0.5.4] — 2026-01-13

- Time-sensitive query guidance in tool docstrings (agents told to check the clock first).

### [0.5.2] — 2025-12-12

- **Scrapeless DeepSERP** (Google SERP) and **Bright Data search** (Google SERP) added.
- Universal Google results parser (`google_parser`), handling multiple SERP layouts.
- Bing search deprecated (bot-detection issues).

### [0.5.0] — 2025-11-11

- Initial release of the web search subsystem: Brave, Tavily, SearXNG providers;
  `/websearch` endpoint; moved into `websearch/` (legacy Bing/Google scrapers moved to
  `websearch_legacy/`, later removed).

## [0.5.3] — 2025-12-13 (not search-specific)

- Centralized API-key handling across engines via `APIKeyParser` (rotation, cooldown);
  see hub changelog for details.
