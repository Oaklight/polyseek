# polyseek 服务器

[![Docker Image Version](https://img.shields.io/docker/v/oaklight/polyseek?sort=semver&label=Docker&logo=docker)](https://hub.docker.com/r/oaklight/polyseek)
[![GitHub](https://img.shields.io/badge/GitHub-Oaklight/polyseek-blue?logo=github)](https://github.com/Oaklight/polyseek)

`polyseek-server` 的独立 Docker 部署，建立在 `oaklight/toolregistry-server`
基镜像之上。单个网关进程在端口 8000 上同时提供 OpenAPI、MCP streamable HTTP、
MCP SSE 以及可选的管理面板。

## 快速开始

```sh
cp .env.sample .env             # 填写搜索提供商 key（全部可选）
docker compose up -d
```

入口：

| 路径 | 前端 |
|------|------|
| `/openapi/docs` | OpenAPI 文档 |
| `/openapi/openapi.json` | OpenAPI 文档 JSON |
| `/mcp` | MCP streamable HTTP |
| `/sse` | MCP SSE |
| `/admin` | 管理面板（需 `--admin --admin-token-file` 启用） |

可通过 `PORT` 修改发布端口（默认 `8000`），通过 `IMAGE_TAG` 固定镜像版本
（默认 `latest`）。

## 直接运行容器

```sh
docker run --rm -p 8000:8000 --env-file .env oaklight/polyseek:latest
docker run --rm -p 8000:8000 --env-file .env oaklight/polyseek:latest \
  polyseek-server openapi --host=0.0.0.0 --port=8000
docker run --rm -p 8000:8000 --env-file .env oaklight/polyseek:latest \
  polyseek-server gateway --host=0.0.0.0 --port=8000 --admin \
  --admin-token-file=/config/admin-token
```

## 从源码构建

Dockerfile 会从 `dist/` 复制本地 wheel，请先创建该目录：

```sh
mkdir -p dist
docker build -f docker/Dockerfile -t oaklight/polyseek:latest .
```

可用 `--build-arg SERVER_VERSION=0.13.0` 选择基镜像版本，用 `PACKAGE_VERSION`
从 PyPI 安装指定版本，或用 `LOCAL_WHEEL` 安装 `dist/` 中的 wheel。

## 安全说明

- 容器以非特权用户 `appuser`（uid `10001`）运行 `polyseek-server`。
- 搜索提供商凭据通过 `.env` 中的环境变量提供；未配置 key 的引擎会自动跳过。
- 除非传入 `--tokens`、`--keys-db` 或 OAuth 设置，网关默认不启用入站认证。
  公开部署前请终止 TLS 并添加认证。
