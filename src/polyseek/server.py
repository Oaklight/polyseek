"""Polyseek server exposure — thin layer over ``toolregistry-server``.

This module is **optional**: it is not imported at ``import polyseek`` time
and is only used when the ``[server]`` extra is installed. The core package
(``WebSearch`` + engines) stays zero-dependency; this file delegates serving
to ``toolregistry-server`` (OpenAPI + MCP, optionally via the unified
gateway) without duplicating routing, auth or source-manager logic.

Usage (library)::

    from polyseek.server import build_registry, build_app

    registry = build_registry()          # pre-built ToolRegistry
    app = build_app(registry=registry)   # toolregistry-server App
    app.serve_openapi(host="127.0.0.1", port=8000)
    # or: app.serve_mcp(transport="stdio")
    # or: app.serve_gateway(host="0.0.0.0", port=8000)

Usage (CLI)::

    polyseek-server openapi --host 0.0.0.0 --port 8000
    polyseek-server mcp --transport stdio
    polyseek-server gateway --host 0.0.0.0 --port 8000 --mcp

The Hub continues to expose polyseek through its own
``toolregistry_hub.polyseek_tool.WebSearch`` wrapper and
``toolregistry_hub.server.registry.build_hub_registry`` path — this module
is **not** on that path and does not change Hub behaviour.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

try:
    from toolregistry import (
        ToolRegistry,
        ToolTag,  # noqa: F401 — re-exported for convenience
    )
    from toolregistry_server import RouteTable, ServerIdentity
    from toolregistry_server.app import App

    _SERVER_AVAILABLE = True
except ImportError:  # pragma: no cover — exercised in CI without server extra
    _SERVER_AVAILABLE = False
    ToolRegistry = None  # type: ignore[assignment,misc]
    ServerIdentity = None  # type: ignore[assignment,misc]
    App = object  # type: ignore[assignment,misc]
    RouteTable = None  # type: ignore[assignment,misc]


if TYPE_CHECKING:
    from toolregistry import ToolRegistry as _ToolRegistry
    from toolregistry_server import ServerIdentity as _ServerIdentity
    from toolregistry_server.app import App as _App


def _require_server_deps() -> None:
    if not _SERVER_AVAILABLE:
        raise ImportError(
            "polyseek server layer requires the [server] extra: "
            "pip install 'polyseek[server]' (pulls toolregistry + toolregistry-server)"
        )


def build_registry(**kwargs) -> _ToolRegistry:
    """Build a standalone :class:`ToolRegistry` populated with Polyseek tools.

    Any extra ``kwargs`` are forwarded to :class:`WebSearch` (e.g.
    ``priority``, ``rerank_enabled``, ...). The registry is ready to be
    handed to :func:`build_app` or to ``toolregistry_server`` directly.

    Returns:
        A registry with ``WebSearch`` (namespace ``web``) registered. No
        source-manager or profile filtering is applied — callers that need
        those should build via a ``SourceManager`` themselves.
    """
    _require_server_deps()
    from toolregistry import (
        ToolRegistry as _TR,  # local import to keep type checker happy
    )

    from .unified import WebSearch

    registry = _TR(name="polyseek")
    # Namespace + tags match hub's tools.yaml entry; defer semantics are
    # left to the caller (RouteTable hides deferred tools by default).
    registry.register(WebSearch, namespace="web")
    # Apply the same boundary metadata the Hub uses, so standalone exposure
    # has identical tool contracts. We decorate at registry-build time rather
    # than at import time to avoid mutating the class globally for hub users
    # that import polyseek as a submodule.
    try:
        from toolregistry import ToolTag as _Tag

        from ._metadata import tool_metadata  # type: ignore[import-not-found]

        _has_metadata = True
    except ImportError:
        _has_metadata = False

    if _has_metadata:
        # Mirror toolregistry_hub.polyseek_tool declarations — keep in sync.
        tool_metadata(
            defer=True,
            tags={_Tag.NETWORK, _Tag.READ_ONLY},
            read_only_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        )(WebSearch.list_engines)
        tool_metadata(
            tags={_Tag.NETWORK, _Tag.READ_ONLY},
            read_only_hint=True,
            idempotent_hint=False,
            open_world_hint=True,
            title="Web Search",
        )(WebSearch.search)

    return registry


class PolyseekApp(App):  # type: ignore[valid-type,misc]
    """Standalone server app for Polyseek.

    Subclasses :class:`toolregistry_server.app.App` so callers get the
    standard ``serve_openapi`` / ``serve_mcp`` / ``serve_gateway`` surface.

    Example::

        app = PolyseekApp()
        app.serve_openapi(host="127.0.0.1", port=8000)
    """

    def __init__(self, identity: _ServerIdentity | None = None, **kwargs) -> None:
        _require_server_deps()
        from . import __version__ as _ver

        ident = identity or ServerIdentity(
            name="Polyseek",
            version=_ver,
            description="Unified web search (10 engines) — standalone server",
        )
        super().__init__(identity=ident)
        self._polyseek_kwargs = kwargs

    def prepare_registry(self, **kwargs) -> _ToolRegistry:  # type: ignore[override]
        # Allow direct registry injection (e.g. build_registry() result).
        if "registry" in kwargs and kwargs["registry"] is not None:
            return kwargs["registry"]
        # Otherwise build one, forwarding any WebSearch kwargs.
        merged = {
            **self._polyseek_kwargs,
            **{
                k: v
                for k, v in kwargs.items()
                if k
                not in ("config_path", "profile", "write_config", "strict_spec_regex")
            },
        }
        return build_registry(**merged)


def build_app(**kwargs) -> _App:
    """Create a :class:`PolyseekApp` ready to serve.

    Args:
        **kwargs: Forwarded to :class:`PolyseekApp` (and thus to
            :class:`WebSearch` — e.g. ``priority``, ``rerank_enabled``).

    Returns:
        A :class:`PolyseekApp` with ``polyseek`` identity.
    """
    return PolyseekApp(**kwargs)


# ---------------------------------------------------------------------------
# CLI entry point (``polyseek-server`` console script).
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    """CLI: ``polyseek-server openapi|mcp|gateway [options]``.

    Delegates to ``toolregistry-server``'s CLI via :class:`PolyseekApp`
    so flags stay in sync. Hub flags (``--admin-port`` etc.) are not
    exposed here — this is the standalone surface only.
    """
    _require_server_deps()
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        prog="polyseek-server", description="Polyseek standalone server"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_openapi = sub.add_parser("openapi", help="Serve OpenAPI (REST)")
    p_openapi.add_argument("--host", default="127.0.0.1")
    p_openapi.add_argument("--port", type=int, default=8000)
    p_openapi.add_argument(
        "--reload", action="store_true", help="Auto-reload on code changes"
    )

    p_mcp = sub.add_parser("mcp", help="Serve MCP")
    p_mcp.add_argument(
        "--transport", choices=["stdio", "sse", "streamable-http"], default="stdio"
    )
    p_mcp.add_argument("--host", default="127.0.0.1")
    p_mcp.add_argument("--port", type=int, default=8000)

    p_gateway = sub.add_parser("gateway", help="Serve unified gateway (OpenAPI + MCP)")
    p_gateway.add_argument("--host", default="0.0.0.0")
    p_gateway.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    app = PolyseekApp()

    if args.command == "openapi":
        app.serve_openapi(host=args.host, port=args.port, reload=args.reload)
    elif args.command == "mcp":
        app.serve_mcp(transport=args.transport, host=args.host, port=args.port)
    elif args.command == "gateway":
        app.serve_gateway(host=args.host, port=args.port)
    else:  # pragma: no cover
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":  # pragma: no cover
    main()
