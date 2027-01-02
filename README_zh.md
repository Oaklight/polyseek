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
  <a href="README_en.md">English</a> | 中文
</p>

**一次 `search()` 调用，多个引擎——为 LLM Agent 提供落地的网络搜索结果。**

polyseek 是一个独立库，为 LLM Agent 提供统一的接口访问十种网络搜索后端：
mwmbl、Marginalia、SearXNG、Brave、Tavily、Serper、Bright Data、Scrapeless、
Reddit 和 GitHub，以及基于 OpenAlex 与 arXiv 的学术论文搜索
（`AcademicSearch`）。**零运行时依赖**（纯标准库 + vendored 的 MIT 许可模块），
装到哪里都能用，不会迫使你的项目升级任何依赖。

每次调用返回结构化结果（标题、URL、正文、分数）。引擎选择按调用指定：固定
某个引擎、用 `auto`（按优先级顺序尝试已配置的引擎），或者 `parallel`（并发查询、
URL 去重、BM25 融合重排）。选免费引擎时 `auto`/`parallel` 不需要任何 key。
对接到工具注册表或 Agent 框架时，把它连同 schema 一起导出，让模型直接调用即可。

## 为什么

LLM Agent 的联网搜索要经过各种各样的产品，各自有自己的鉴权、限流和返回结构。
为每个后端各写一套集成，既繁琐又容易腐化。

- **一个接口，十个后端。** 换引擎只需改一个参数，其余代码不动。
- **零运行时依赖。** 只用标准库——没有 HTTP 客户端之争，没有 lockfile 冲突。
- **免费优先。** mwmbl、Marginalia、SearXNG 不需要 key；付费引擎配了 key 才会启用。
- **内置排序。** `parallel` 模式按 URL 去重，并用 BM25 + 引擎排名融合重排，
  让 Agent 先看到最相关的片段。

## 提供商

| 提供商 | 引擎名 | Key | 说明 |
|---|---|---|---|
| mwmbl | `mwmbl` | — | 社区开放索引 |
| marginalia | `marginalia` | — | 已弃用的公开 API；503 = 触发限流 |
| SearXNG | `searxng` | `SEARXNG_URL` | 任意 SearXNG 实例 |
| Brave | `brave` | `BRAVE_API_KEY` | |
| Tavily | `tavily` | `TAVILY_API_KEY` | |
| Serper | `serper` | `SERPER_API_KEY` | Google SERP 结果 |
| Bright Data | `brightdata` | `BRIGHTDATA_API_KEY` | SERP API |
| Scrapeless | `scrapeless` | `SCRAPELESS_API_KEY` | |
| Reddit | `reddit` | — | Reddit JSON API |
| GitHub | `github` | `GITHUB_TOKEN`（可选） | |

## 学术搜索

`AcademicSearch` 按已配置的学术引擎（`openalex`、`arxiv`）调度，参数与网络搜索一致：
`engine` / `count` / `fallback` / `timeout`。

```python
from polyseek import AcademicSearch

academic = AcademicSearch()
results = academic.search("transformer attention", engine="auto", count=5)
for paper in results:
    print(paper.title, paper.url)
```

用 `ACADEMIC_SEARCH_PRIORITY` 调整引擎顺序（默认 `openalex,arxiv`）。OpenAlex
免密钥即可通过 polite pool 使用；设置 `OPENALEX_API_KEY` 和/或
`OPENALEX_MAILTO` 可获得更高额度。arXiv 无需密钥。

## 安装

```sh
pip install polyseek
pip install polyseek[server]          # + 通过 toolregistry-server 暴露 OpenAPI/MCP
pip install polyseek[server-openapi]  # + OpenAPI/网关传输（功能 extra）
pip install polyseek[server-mcp]      # + MCP 传输（功能 extra）
pip install "polyseek[server-all]"    # + 全部服务端传输
```

`server-openapi` 与 `server-mcp` 是功能标记 extra：OpenAPI 与 MCP 服务运行在
`toolregistry-server` 自带的原生实现上，这两个 extra 除 `toolregistry-server`
外不安装任何第三方包。保留它们是为了让每种传输方式在依赖列表中清晰可见。

[toolregistry-hub](https://github.com/Oaklight/toolregistry-hub) 通过可选的
`polyseek` / `academics` extra 使用 `polyseek`（Hub 负责附加 tool metadata，
包本身保持无依赖）。

## 快速上手

```python
from polyseek import WebSearch

ws = WebSearch()                     # 从环境变量自动识别可用引擎
results = ws.search("rust async runtime", count=5)
for r in results:
    print(r.title, r.url)
```

指定引擎，或者并发多个引擎：

```python
ws.search("query", engine="brave")     # 单引擎
ws.search("query", engine="parallel")  # 合并 + 去重 + 重排
```


### 结果分页

`WebSearch.search` 支持 `offset`（结果行起始偏移，0 起）与 `limit`（每页行数，
省略时沿用旧的 `count`），以及可选 `max_bytes`（返回 JSON 数组的 UTF-8 字节
硬上限）。返回值是 `SearchResultPage`（`list[SearchResult]` 的子类），同时提供
`next_offset`、`has_more`、`byte_length`、`truncated_bytes` 元数据；由于引擎
不返回总数，`has_more` 在整页返回时作为继续翻页的提示。仅使用 `count` 的
现有调用仍返回结果头部，行为不变。

```python
page = ws.search("rust async runtime", count=10, offset=0, limit=10)
print(page.next_offset, page.has_more)
next_page = ws.search("rust async runtime", offset=page.next_offset, limit=10)
```

设置默认引擎顺序：

```sh
export WEBSEARCH_PRIORITY="brave,tavily,searxng"
```

## Docker

Docker 镜像建立在 `oaklight/toolregistry-server` 基镜像之上，只安装 `polyseek`。
`docker/` 目录包含 `Dockerfile`、运行单个网关进程的 `compose.yaml` 以及
`.env.sample`：

```sh
cd docker
cp .env.sample .env   # 填写搜索提供商 key（全部可选）
docker compose up -d
```

- OpenAPI 文档：`http://localhost:8000/openapi/docs`
- OpenAPI 文档 JSON：`http://localhost:8000/openapi/openapi.json`
- MCP streamable HTTP：`http://localhost:8000/mcp`
- MCP SSE：`http://localhost:8000/sse`

本地构建镜像：`docker compose -f compose.dev.yaml up --build`。

独立服务器注册 `web`（`web-search`、`web-list_engines`）与 `academics`
（`academics-search`、`academics-list_engines`）工具。

`polyseek-server` 使用 `toolregistry-server` 的 CLI：提供 `openapi`、`mcp`、
`gateway`、`keys` 子命令，包含网关认证（`--tokens`、`--keys-db`）和可选管理面板
（`gateway --admin --admin-token-file`）。`openapi`、`mcp`、`gateway` 均接受
polyseek 搜索参数（`--priority`、`--rerank-enabled`、`--rerank-*`）；省略
`--config` 时使用包内自带的空配置。

```sh
polyseek-server gateway --host 0.0.0.0 --port 8000
polyseek-server openapi --host 0.0.0.0 --port 8000
polyseek-server mcp --transport streamable-http --host 0.0.0.0 --port 8000
polyseek-server mcp --transport sse --host 0.0.0.0 --port 8000
```

> **破坏性变更（下一版本）**：旧的独立参数已移除。
> `polyseek-server openapi --reload` 不再存在（如需监听配置文件请用
> `--config-reload`），`openapi` 默认绑定 `0.0.0.0`（原为 `127.0.0.1`）。
> server 层现要求 `toolregistry>=0.24.0,<1.0.0` 与
> `toolregistry-server>=0.13.0`。三服务 Caddy Compose 栈改为端口 8000 上的
> 单个网关服务（`GATEWAY_PORT` 改为 `PORT`）。

## 开发


```sh
pip install -e ".[dev]"
pytest
```

发布由 tag（`v*`）触发 `release.yml`：校验版本号、打 tag、构建、发布到 PyPI、
创建 GitHub Release 并推送 Docker Hub 镜像（`oaklight/polyseek`）。

## 许可证

MIT。`src/polyseek/_vendor/` 下的 vendored 模块保留各自许可证（MIT）。
polyseek 不收集任何遥测数据。
