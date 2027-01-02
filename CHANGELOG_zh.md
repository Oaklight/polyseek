# 更新日志

本文件记录 **polyseek** 的所有变更，格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

polyseek 于 hub **v0.13.0**（2026-11-10）时从 [toolregistry-hub](https://github.com/Oaklight/toolregistry-hub) 中抽出。
下方 `<= 0.13.0` 的条目自 hub 的 changelog 迁移而来（仅保留搜索相关内容），版本号因此保持连续：本包就是同一份代码，只是单独发布。`v0.1.0`–`v0.4.0` 是在多次改名（websearch → searchweb → polyseek）过程中打的预发布 tag；独立包首个正式发布版本为 **0.14.0**。

## [未发布]

### 新增

- **搜索端分页（producer-side paging）**：`WebSearch.search` 新增 `offset`
  （结果行起始偏移，0 起）、`limit`（每页行数，覆盖旧的 `count`）与
  `max_bytes`（返回 JSON 数组的 UTF-8 字节硬上限）。结果在序列化前分页，
  返回类型为 `SearchResultPage`（`list[SearchResult]` 子类），附带
  `offset`、`limit`、`returned`、`next_offset`、`has_more`、`total`、
  `max_bytes`、`byte_length`、`truncated_bytes` 元数据。`auto`、`parallel`、
  指定引擎与回退模式均一致分页；`offset`/`limit` 校验为非负整数，现有调用
  仍返回结果列表的头部。
- **学术搜索（`polyseek.academics`）**：学术搜索子系统从
  `toolregistry-hub` 迁入本包。`AcademicSearch` 调度 OpenAlex 与 arXiv 引擎
  （`OpenAlexSearch`、`ArxivSearch`），保留原有的 `engine` / `count` /
  `fallback` / `timeout` 参数与 `ACADEMIC_SEARCH_PRIORITY` 环境变量。
  `PaperResult` 与 `AcademicSearchBackendError` 从 `polyseek` 导出。OpenAlex
  免密钥即可通过 polite pool 使用（`OPENALEX_API_KEY`、`OPENALEX_MAILTO`
  可选）。核心仍保持零依赖。
- **独立 server 的学术搜索工具**：`polyseek.server.build_registry()` 现同时把
  `AcademicSearch` 注册到 `academics` 命名空间，因此 `polyseek-server` 提供
  `academics-search` 与 `academics-list_engines`。`@tool_metadata` 在
  `registry.register` 之前应用：`academics-search` 带 `network` + `read_only`
  （`openWorldHint: true`，标题 `Academic Search`），
  `academics-list_engines` 仅带 `read_only`（`defer`、`openWorldHint: false`），
  与 hub 声明及标签审计保持一致。

### 变更

- **Server 层迁移到 toolregistry-server 0.13**：`polyseek-server` 改用
  `toolregistry_server.cli.CLI`，提供 `openapi` / `mcp` / `gateway` / `keys`
  （以及 `local-hub` / `hub-shim`）子命令，从而支持网关认证（`--tokens`、
  `--keys-db`）和服务端管理面板（`gateway --admin --admin-token-file`）。
  服务子命令接受 polyseek 搜索参数（`--priority`、`--rerank-enabled`、
  `--rerank-*`）。省略 `--config` 时使用包内自带的空配置
  （`src/polyseek/data/default.yaml`）。编程接口 `build_registry` /
  `build_app` / `PolyseekApp` 保持不变。
- **破坏性变更 — CLI**：旧的独立参数已移除。`openapi` 的 `--reload` 不再
  存在（如需监听配置文件请用 `--config-reload`）；`openapi` 默认绑定
  `0.0.0.0`（原为 `127.0.0.1`），与 `toolregistry-server` 一致。
- **破坏性变更 — 依赖**：`polyseek[server]` 现要求
  `toolregistry>=0.24.0,<1.0.0` 与 `toolregistry-server>=0.13.0`；所有
  server extra 使用相同下限。
- **破坏性变更 — Docker**：镜像改为建立在
  `oaklight/toolregistry-server:0.13.0` 之上，只安装 `polyseek`。默认命令为
  `polyseek-server gateway --host=0.0.0.0 --port=8000`。Compose 改为端口 8000
  上的单个网关服务（`PORT`，默认 `8000`），不再使用三服务 Caddy 栈；
  `Caddyfile` 与 `GATEWAY_PORT` 已移除。

### 修复

- **独立 server 的工具元数据**：`build_registry` 现在先在
  `@tool_metadata` 标注之后再执行
  `registry.register(WebSearch, namespace="web")`。此前标注发生在注册之后，
  运行时无效，导致 `web-search` 与 `web-list_engines` 没有 tags、hints 和
  defer 标记：`--profile local` 无法禁用 `web-search`，MCP 也没有 annotations。
  `web-list_engines` 只是本地自省，现仅带 `READ_ONLY`、不带 `NETWORK`，
  因此 `local` profile 会禁用 `web-search` 并保留 `web-list_engines`。

## [0.14.0] - 2026-12-14

### 新增

- 将 web search 子系统从 toolregistry-hub 抽取为独立的、零运行时依赖的包。hub 现以 git
  submodule 方式挂载本仓库（`src/toolregistry_hub/polyseek`），在其边界附加 tool metadata；
  包本体不依赖 `toolregistry`。
- `polyseek.engines` 子包：提供者按 `engines.{brave, brightdata, github, marginalia, mwmbl, reddit, scrapeless, searxng, serper, tavily}` 组织。
- `websearch_unified` 模块并入 `polyseek.unified`（引擎懒加载改为包内相对路径 import）。
- URL 归一化 + BM25 融合去重（`dedup.deduplicate_results`）：归一化（去 www 前缀、去尾斜杠、去跟踪参数）、同 URL 保留最长正文、BM25 重排。
- `py.typed` 标记；公共 API 完整类型覆盖。

### 变更

- 包改名 `websearch` → `polyseek`；dist 名 `searchweb` → `polyseek`；import 包名为 `polyseek`。
- 提供者按接入优先级排序导出（mwmbl, marginalia, searxng, brave, tavily, serper, brightdata, scrapeless, reddit, github）。
- 移除 YaCy 提供者：没有可供程序调用的稳定公共 HTTP 实例。
- 引擎注册改为惰性、包内相对路径 import；既可作为顶层安装，也可以作为子模块嵌套挂载在 hub 中。

### 移除

- `toolregistry_hub.websearch.*` 注册路径（hub 侧改用 submodule + `toolregistry_hub.polyseek_tool` 包装）。

## 自 toolregistry-hub 延续的历史

### [0.12.0] — 2026-11-08

- **工具名对客户端安全且统一**（#186，**破坏性变更**）：命名空间不再含 `/`，冗余前缀被移除。
  `web/websearch-search` → `web-search`，`web/websearch-list_engines` → `web-list_engines`，
  `web/fetch-fetch_content` → `web-fetch_content`；各引擎分别注册为 `brave-search`、`tavily-search`、
  `searxng-search`、`brightdata-search`、`scrapeless-search`、`serper-search`。所有名称匹配
  `[A-Za-z0-9_.-]{1,64}`，客户端可直接透传到各家 API 的函数名字段。

### [0.11.0] — 2026-10-23

- **结构化工具声明结果 schema**（#189）：工具发布 MCP `outputSchema`，并在文本块之外返回
  `structuredContent`。
- **内置工具集声明 MCP 执行提示**（#280）：`readOnlyHint`、`destructiveHint`、`idempotentHint`、
  `openWorldHint`、标题均已声明，宿主可自动放行只读调用（如 `websearch-search`）。
- **SearXNG 与 Bright Data 超时改为报错而非空结果**（#211）：超时抛 `SearchBackendError`
  （"timed out after Ns"），不再返回 `[]`；真正空结果仍返回 `[]`。
- **server 依赖下限 `toolregistry-server>=0.7.0`**（#187）：web search 返回真正的 JSON 对象。
- **搜索引擎失败即报错，不再返回空列表**（#193）：brave、tavily、serper、github、scrapeless
  在 HTTP 错误、超时、key 耗尽时抛 `SearchBackendError`；`auto`/`parallel` 仍回退到其他引擎。

### [0.10.0] — 2026-09-16

- **GitHub 搜索引擎**：通过 REST API 搜代码库；公开仓库免鉴权，`GITHUB_TOKEN` 可提升限额并支持
  多 key 轮换。
- **Reddit 搜索引擎**：Arctic Shift API（免费、无需鉴权）；查询内含 `r/<子版块>` 限定。

### [0.9.0] — 2026-06-21

- **并行多引擎搜索 + BM25 去重**（#142）：新增 `engine="parallel"`，并发查询后按 URL 去重、
  以 BM25 重排；引擎由 `WEBSEARCH_PARALLEL_ENGINES` 配置；未配置/失败的引擎自动跳过并回退 `auto`；
  `search()` 签名中 `max_results` 改名为 `count`，移除 `**kwargs`。
- **去重前 URL 归一化**（#143）：去 `www.` 前缀、去尾斜杠、去跟踪参数（`utm_*`、`fbclid`、`gclid`、`msclkid`、`mc_*`）。
- 新增 `dedup.py`：含 `_normalize_url()`、`_tokenize()`、`_bm25_score()`、`deduplicate_results()`。

### [0.8.3] — 2026-06-03

- **SearXNG：JSON API 改用 POST**（#115）：开启 `limiter: true` 的 SearXNG 会拦截
  `format=json` 的 GET；POST 与上游文档一致；HTTP 错误不再静默返回 `[]`，改为抛类型化
  `SearchBackendError`。
- **Bright Data** 对齐官方 MCP 包接口；增大默认 timeout。
- **Scrapeless**：增大 timeout；`cast()` 以满足类型检查。

### [0.8.0] — 2026-04-06

- **统一入口**：`WebSearch` 类以 `web` 命名空间注册为单一工具；原有独立 provider 工具改为
  deferred，经 `discover_tools` 发现。
- **`WEBSEARCH_PRIORITY` 环境变量**（逗号分隔，默认付费引擎优先）。
- **移除 `websearch_legacy`**：Bing/Google HTML 抓取 provider 归档；所有搜索由 API 型 provider 提供。
- **SearXNG**：支持可选 `api_key` 参数与 `SEARXNG_API_KEY` 环境变量（受保护实例）。
- API key 故障切换：所有 key 型引擎遇 401/403/429 自动换下一个 key。
- 引入 `_vendor`：`httpclient` 与 `soup` 取代 httpx / beautifulsoup4。

### [0.7.0] — 2026-03-18

- **Serper provider**（`serper.dev`）：Google SERP 结果，每月 2,500 次免费查询；支持国家/语言/位置。
- **Brave 定价说明**：免费档 2026-02 起取消。

### [0.6.0] — 2026-03-10

- `@requires_env` 装饰器与 `Configurable` 协议，`is_configured` 延迟到调用时校验，引擎可在无 key 时安全初始化。
- API key 管理统一到 `APIKeyParser`：轮换、冷却、失败转移。
- 搜索工具嵌套命名空间（`web/brave_search` 等），0.12.0 起改为扁平中缀。

### [0.5.4] — 2026-01-13

- 工具 docstring 增加“先确认当前时间”提示。

### [0.5.2] — 2025-12-12

- **Scrapeless DeepSERP**（Google SERP）、**Bright Data**（Google SERP）接入。
- 通用 Google 结果解析器（`google_parser`），覆盖多种 SERP 布局。
- Bing 搜索弃用（反爬问题）。

### [0.5.3] — 2025-12-13

- 各引擎 API key 管理统一收敛到 `APIKeyParser`（轮换 + 冷却）。

### [0.5.0] — 2025-11-11

- Web Search 子系统首发：Brave、Tavily、SearXNG 三个 provider；`/websearch` 端点；
  代码迁入 `websearch/`（旧 Bing/Google 爬虫移至 `websearch_legacy/`，后被删除）。
