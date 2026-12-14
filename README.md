# websearch

Standalone web search providers for LLM agents, extracted from
[toolregistry-hub](https://github.com/Oaklight/toolregistry-hub).

Providers (all usable without an API key except where noted):

| Provider | Engine name | Key | Notes |
|---|---|---|---|
| mwmbl | `mwmbl` | — | Community open index |
| marginalia | `marginalia` | — | Deprecated public API; 503 = rate limit |
| yacy | `yacy` | — | P2P; `YACY_BASE_URL` (comma list), `YACY_USER`/`YACY_PASS` |
| searxng | `searxng` | `SEARXNG_URL` | Any SearXNG instance |
| brave | `brave` | `BRAVE_API_KEY` | |
| tavily | `tavily` | `TAVILY_API_KEY` | |
| serper | `serper` | `SERPER_API_KEY` | |
| brightdata | `brightdata` | `BRIGHTDATA_API_KEY` | |
| scrapeless | `scrapeless` | `SCRAPELESS_API_KEY` | |
| reddit | `reddit` | — | Reddit JSON API |
| github | `github` | `GITHUB_TOKEN` (optional) | |

```python
from websearch import WebSearch
ws = WebSearch()
print(ws.search("hello", count=5))
```

`WebSearch(engine="auto" | "parallel" | <name>)`; select priority with
`WEBSEARCH_PRIORITY=brave,tavily,mwmbl`, or per call with `engine=`.

## Install

```sh
pip install websearch
```

Or from toolregistry-hub: `pip install toolregistry-hub[websearch]`.

## Dev

```sh
pip install -e ".[dev]"
pytest
```
