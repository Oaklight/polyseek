# polyseek

Standalone web search providers for LLM agents, extracted from
[toolregistry-hub](https://github.com/Oaklight/toolregistry-hub).

Providers (all usable without an API key except where noted):

| Provider | Engine name | Key | Notes |
|---|---|---|---|
| mwmbl | `mwmbl` | — | Community open index |
| marginalia | `marginalia` | — | Deprecated public API; 503 = rate limit |
| searxng | `searxng` | `SEARXNG_URL` | Any SearXNG instance |
| brave | `brave` | `BRAVE_API_KEY` | |
| tavily | `tavily` | `TAVILY_API_KEY` | |
| serper | `serper` | `SERPER_API_KEY` | |
| brightdata | `brightdata` | `BRIGHTDATA_API_KEY` | |
| scrapeless | `scrapeless` | `SCRAPELESS_API_KEY` | |
| reddit | `reddit` | — | Reddit JSON API |
| github | `github` | `GITHUB_TOKEN` (optional) | |

```python
from polyseek import WebSearch
ws = WebSearch()
print(ws.search("hello", count=5))
```

`WebSearch(engine="auto" | "parallel" | <name>)`; select priority with
`WEBSEARCH_PRIORITY=brave,tavily,mwmbl`, or per call with `engine=`.

## Install

```sh
pip install polyseek
```

Or vendored into [toolregistry-hub](https://github.com/Oaklight/toolregistry-hub) as a git submodule at `src/toolregistry_hub/polyseek` (zero runtime dependencies; the Hub attaches tool metadata itself).

## Dev

```sh
pip install -e ".[dev]"
pytest
```
