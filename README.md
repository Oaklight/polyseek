<p align="center">
  <h1 align="center">polyseek</h1>
</p>

<p align="center">
  <a href="https://pypi.org/project/polyseek/"><img src="https://img.shields.io/pypi/v/polyseek?color=green" alt="PyPI"></a>
  <a href="https://test.pypi.org/project/polyseek/"><img src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Ftest.pypi.org%2Fpypi%2Fpolyseek%2Fjson&query=%24.info.version&label=TestPyPI&color=blue" alt="TestPyPI"></a>
  <a href="https://github.com/Oaklight/polyseek/releases/latest"><img src="https://img.shields.io/github/v/release/Oaklight/polyseek?color=green" alt="Release"></a>
  <br>
  <a href="https://github.com/Oaklight/polyseek/actions/workflows/ci.yml"><img src="https://github.com/Oaklight/polyseek/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://hub.docker.com/r/oaklight/polyseek"><img src="https://img.shields.io/docker/v/oaklight/polyseek?sort=semver&label=Docker%20Hub&color=blue" alt="Docker Hub"></a>
</p>

<p align="center">
  <a href="https://opensource.org/licenses/MIT"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-blue.svg" alt="Python 3.10+">
</p>

<p align="center">
  English | <a href="README_zh.md">中文</a>
</p>

**One `search()` call, many engines — grounded web results for LLM agents.**

Polyseek is a standalone library that gives LLM agents a single, uniform
interface to ten web-search backends: mwmbl, Marginalia, SearXNG, Brave,
Tavily, Serper, Bright Data, Scrapeless, Reddit and GitHub, plus academic
paper search over OpenAlex and arXiv (`AcademicSearch`). It has **zero
runtime dependencies** (pure standard library + vendored MIT-licensed
helpers), so it installs anywhere and never forces a dependency upgrade on
your project.

Every call returns structured results (title, URL, content, score). Engine
selection happens per call: pin one engine, ask for `auto` (first configured
engine wins, in priority order), or `parallel` (fan out, dedupe URL, re-rank
with BM25). `auto` and `parallel` need no keys when you pick a free-tier
engine. For tool registries and agent frameworks, export the tool with its
schema and let the model call it.

## Why

LLM agents search the web through many different products, each with its own
auth, rate limits and response shape. Writing a separate integration per
backend is tedious and rots quickly.

- **One interface, ten backends.** Swap engines with one argument; nothing else in your code changes.
- **Zero runtime deps.** Standard library only — no HTTP client wars, no lockfile conflicts.
- **Free-first.** mwmbl, Marginalia and SearXNG need no API key; paid engines kick in only when configured.
- **Ranking built in.** `parallel` mode deduplicates by URL and re-ranks with a BM25 + engine-rank fusion, so the agent sees the best snippet first.

## Providers

| Provider | Engine name | Key | Notes |
|---|---|---|---|
| mwmbl | `mwmbl` | — | Community open index |
| marginalia | `marginalia` | — | Deprecated public API; 503 = rate limit |
| SearXNG | `searxng` | `SEARXNG_URL` | Any SearXNG instance |
| Brave | `brave` | `BRAVE_API_KEY` | |
| Tavily | `tavily` | `TAVILY_API_KEY` | |
| Serper | `serper` | `SERPER_API_KEY` | Google SERP results |
| Bright Data | `brightdata` | `BRIGHTDATA_API_KEY` | SERP API |
| Scrapeless | `scrapeless` | `SCRAPELESS_API_KEY` | |
| Reddit | `reddit` | — | Reddit JSON API |
| GitHub | `github` | `GITHUB_TOKEN` (optional) | |

## Result deduplication and re-ranking

When multiple engines return overlapping results (or `engine="parallel"`
merges several engines), results are deduplicated and re-ranked before being
returned (`polyseek.rerank`):

1. **URL normalization + dedup** — tracking parameters (`utm_*`, `fbclid`,
   …), `www.` prefixes and trailing slashes are stripped for comparison.
   Duplicates collapse into the copy with the longest snippet; the surviving
   result keeps the best (lowest) engine rank among the duplicates.
2. **BM25F scoring** — the query is scored against each surviving result
   with field-weighted BM25: title × 2.0, content × 1.0, URL × 0.5.
   Tokenization is CJK-aware (CJK unigram + bigram; word tokens for Latin
   text). HTML tags/entities are stripped before scoring.
3. **Rank fusion** — BM25 scores are max-normalized to [0, 1] and fused with
   the rank the engine returned the result at:

   `fused = ENGINE_WEIGHT / (RRF_K + engine_rank) + BM25_WEIGHT * bm25_norm`

   Defaults: `RRF_K = 60`, `ENGINE_WEIGHT = 1.0`, `BM25_WEIGHT = 1.0`.
   With `BM25_WEIGHT = 0` the order equals pure engine order. Ties break by
   engine rank, then input order, so output is fully deterministic.

All knobs are module-level constants in `polyseek/rerank.py`
(`RRF_K`, `ENGINE_WEIGHT`, `BM25_WEIGHT`, `TITLE_WEIGHT`, `CONTENT_WEIGHT`,
`URL_WEIGHT`, `BM25_K1`, `BM25_B`); there are no environment variables.
Scoring is fully offline with no external services. The BM25F index is the
MIT-licensed `sparse_search` module from zerodep (vendored under
`polyseek/_vendor/`); the tokenizer and fusion logic are native code —
the algorithms are standard IR techniques (Okapi BM25; Cormack et al. RRF).

## Academic search

`AcademicSearch` dispatches to the configured academic engines (`openalex`,
`arxiv`) with the same `engine` / `count` / `fallback` / `timeout` interface:

```python
from polyseek import AcademicSearch

academic = AcademicSearch()
results = academic.search("transformer attention", engine="auto", count=5)
for paper in results:
    print(paper.title, paper.url)
```

Set `ACADEMIC_SEARCH_PRIORITY` to change the engine order (default
`openalex,arxiv`). OpenAlex works without a key via the polite pool; set
`OPENALEX_API_KEY` and/or `OPENALEX_MAILTO` for higher limits. arXiv needs
no key.

## Install

```sh
pip install polyseek
pip install polyseek[server]          # + OpenAPI/MCP exposure via toolregistry-server
pip install polyseek[server-openapi]  # + OpenAPI/gateway transport (feature extra)
pip install polyseek[server-mcp]      # + MCP transports (feature extra)
pip install "polyseek[server-all]"    # + all server transports
```

`server-openapi` and `server-mcp` are feature-marker extras: the OpenAPI and
MCP servers run on `toolregistry-server`'s vendored native implementations,
so they install no third-party packages beyond `toolregistry-server`. They are
kept so each transport stays visible in the dependency list.

[toolregistry-hub](https://github.com/Oaklight/toolregistry-hub) consumes
`polyseek` through its optional `polyseek` / `academics` extras (the Hub
attaches tool metadata itself; the package stays dependency-free).

## Quick start

```python
from polyseek import WebSearch

ws = WebSearch()                     # engines auto-detected from env keys
results = ws.search("rust async runtime", count=5)
for r in results:
    print(r.title, r.url)
```

Pick an engine explicitly, or fan out several:

```python
ws.search("query", engine="brave")   # single engine
ws.search("query", engine="parallel")  # merged + deduplicated + re-ranked
```


### Paging results

`WebSearch.search` accepts `offset` (0-based result index) and `limit`
(page size; defaults to the legacy `count`), plus a hard `max_bytes` cap on
the returned JSON array. The result is a `SearchResultPage` (a
`list[SearchResult]`) that also reports `next_offset`, `has_more`,
`byte_length` and `truncated_bytes`; `has_more` is a continuation hint when
the page is full, since engines do not report a total. Existing calls with
`count` keep their head-of-result behaviour.

```python
page = ws.search("rust async runtime", count=10, offset=0, limit=10)
print(page.next_offset, page.has_more)
next_page = ws.search("rust async runtime", offset=page.next_offset, limit=10)
```

Set a default engine order:

```sh
export WEBSEARCH_PRIORITY="brave,tavily,searxng"
```

## Docker

The Docker image is built on `oaklight/toolregistry-server` and installs only
`polyseek`. The `docker/` directory contains the `Dockerfile`, a `compose.yaml`
that runs the single gateway process, and `.env.sample`:

```sh
cd docker
cp .env.sample .env   # add search provider keys (all optional)
docker compose up -d
```

- OpenAPI docs: `http://localhost:8000/openapi/docs`
- OpenAPI document: `http://localhost:8000/openapi/openapi.json`
- MCP streamable HTTP: `http://localhost:8000/mcp`
- MCP SSE: `http://localhost:8000/sse`

For a local image build: `docker compose -f compose.dev.yaml up --build`.

The standalone server registers the `web` (`web-search`, `web-list_engines`)
and `academics` (`academics-search`, `academics-list_engines`) tools.

`polyseek-server` uses the `toolregistry-server` CLI: `openapi`, `mcp`,
`gateway` and `keys` subcommands are available, including gateway
authentication (`--tokens`, `--keys-db`) and the opt-in admin panel
(`gateway --admin --admin-token-file`). Polyseek search flags (`--priority`,
`--rerank-enabled`, `--rerank-*`) are accepted by `openapi`, `mcp` and
`gateway`; `--config` defaults to the packaged empty config.

```sh
polyseek-server gateway --host 0.0.0.0 --port 8000
polyseek-server openapi --host 0.0.0.0 --port 8000
polyseek-server mcp --transport streamable-http --host 0.0.0.0 --port 8000
polyseek-server mcp --transport sse --host 0.0.0.0 --port 8000
```

> **Breaking (next release):** the old standalone flags are gone.
> `polyseek-server openapi --reload` no longer exists (use `--config-reload`
> to watch the config file), and `openapi` now binds `0.0.0.0` by default
> (was `127.0.0.1`). The server layer now requires
> `toolregistry>=0.24.0,<1.0.0` and `toolregistry-server>=0.13.0`. The
> three-service Caddy Compose stack is replaced by one gateway service on
> port 8000 (`GATEWAY_PORT` -> `PORT`).

## Development


```sh
pip install -e ".[dev]"
pytest
```

Release is by tag (`v*`) through the `release.yml` workflow: verify version,
tag, build, publish to PyPI, create a GitHub release and a Docker Hub image (`oaklight/polyseek`).

## Changelog

See [CHANGELOG.md](CHANGELOG.md) / [CHANGELOG_zh.md](CHANGELOG_zh.md) — history carried over from toolregistry-hub (v0.4.14–0.13.0) plus this package's own releases.

## License

MIT. Vendored modules under `src/polyseek/_vendor/` remain under their own
licenses (MIT). Polyseek does not collect telemetry.
