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
    polyseek-server gateway --host 0.0.0.0 --port 8000

The Hub continues to expose polyseek through its own
``toolregistry_hub.polyseek_tool.WebSearch`` wrapper and
``toolregistry_hub.server.registry.build_hub_registry`` path — this module
is **not** on that path and does not change Hub behaviour.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

try:
    from toolregistry import (
        ToolRegistry,
        ToolTag,  # noqa: F401 — re-exported for convenience
    )
    from toolregistry_server import ServerIdentity
    from toolregistry_server.app import App
    from toolregistry_server.cli import CLI
except ImportError as exc:  # pragma: no cover — requires the [server] extra
    raise ImportError(
        "polyseek server layer requires the [server] extra: "
        "pip install 'polyseek[server]' (pulls toolregistry + toolregistry-server)"
    ) from exc

#: :class:`WebSearch` constructor options accepted from Python kwargs and
#: exposed as ``polyseek-server`` CLI flags on the serving subcommands.
_WEBSEARCH_KWARGS = frozenset(
    {
        "priority",
        "rerank_enabled",
        "rerank_rrf_k",
        "rerank_engine_weight",
        "rerank_bm25_weight",
        "rerank_title_weight",
        "rerank_content_weight",
        "rerank_url_weight",
        "rerank_k1",
        "rerank_b",
    }
)

_DEFAULT_CONFIG = Path(__file__).with_name("data") / "default.yaml"


def build_registry(**kwargs) -> ToolRegistry:
    """Build a standalone :class:`ToolRegistry` populated with Polyseek tools.

    Any extra ``kwargs`` are forwarded to :class:`WebSearch` (e.g.
    ``priority``, ``rerank_enabled``, ...). The registry is ready to be
    handed to :func:`build_app` or to ``toolregistry_server`` directly.

    Returns:
        A registry with ``WebSearch`` (namespace ``web``) and
        ``AcademicSearch`` (namespace ``academics``) registered. No
        source-manager or profile filtering is applied — callers that need
        those should build via a ``SourceManager`` themselves.
    """
    # Apply boundary metadata before registration: ``register`` snapshots
    # each method's ``__tool_metadata__`` when it builds the Tool, and
    # ``WebSearch.__init__`` copies it onto the per-instance narrowed
    # ``search`` method. Decorating after ``register`` would be a no-op.
    # Decorate at registry-build time rather than import time to avoid
    # mutating the class globally for hub users that import polyseek as a
    # submodule.
    from toolregistry import ToolTag as _Tag

    from ._metadata import tool_metadata
    from .academics import AcademicSearch
    from .unified import WebSearch

    # Mirror toolregistry_hub.polyseek_tool / academics declarations — keep
    # in sync. ``list_engines`` is local introspection only (no NETWORK tag),
    # so the ``local`` profile (which disables network tools) keeps it
    # available.
    tool_metadata(
        defer=True,
        tags={_Tag.READ_ONLY},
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
    tool_metadata(
        defer=True,
        tags={_Tag.READ_ONLY},
        read_only_hint=True,
        idempotent_hint=True,
        open_world_hint=False,
    )(AcademicSearch.list_engines)
    tool_metadata(
        tags={_Tag.NETWORK, _Tag.READ_ONLY},
        read_only_hint=True,
        idempotent_hint=False,
        open_world_hint=True,
        title="Academic Search",
    )(AcademicSearch.search)

    registry = ToolRegistry(name="polyseek")
    # Namespaces + tags match hub's tools.yaml entries; defer semantics are
    # left to the caller (RouteTable hides deferred tools by default).
    registry.register(WebSearch, namespace="web")
    registry.register(AcademicSearch, namespace="academics")

    return registry


class PolyseekApp(App):
    """Standalone server app for Polyseek.

    Subclasses :class:`toolregistry_server.app.App` so callers get the
    standard ``serve_openapi`` / ``serve_mcp`` / ``serve_gateway`` surface.

    Example::

        app = PolyseekApp()
        app.serve_openapi(host="127.0.0.1", port=8000)
    """

    def __init__(self, identity: ServerIdentity | None = None, **kwargs) -> None:
        from . import __version__ as _ver

        ident = identity or ServerIdentity(
            name="Polyseek",
            version=_ver,
            description="Unified web search (10 engines) — standalone server",
        )
        super().__init__(identity=ident)
        self._polyseek_kwargs: dict[str, Any] = {
            k: v for k, v in kwargs.items() if k in _WEBSEARCH_KWARGS
        }

    def prepare_registry(self, **kwargs) -> ToolRegistry:
        # Allow direct registry injection (e.g. build_registry() result).
        if kwargs.get("registry") is not None:
            return kwargs["registry"]
        # Build a registry from WebSearch kwargs only; serving options
        # (config_path, host, port, oauth, ...) must not reach WebSearch.
        merged = dict(self._polyseek_kwargs)
        for key in _WEBSEARCH_KWARGS:
            value = kwargs.get(key)
            if value is not None:
                merged[key] = value
        return build_registry(**merged)


def build_app(**kwargs) -> PolyseekApp:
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


class PolyseekCLI(CLI):
    """``polyseek-server`` command line on the toolregistry-server CLI.

    Every serving command (``openapi``, ``mcp``, ``gateway``) accepts the
    Polyseek search flags. When ``--config`` is omitted the packaged empty
    config is used; :class:`PolyseekApp` builds its registry directly, so the
    file only supplies OAuth and gateway settings.
    """

    def __init__(self, app: PolyseekApp | None = None) -> None:
        super().__init__(app=app or PolyseekApp())

    def configure_subparsers(
        self, subparsers: dict[str, argparse.ArgumentParser]
    ) -> None:
        for name in ("openapi", "mcp", "gateway"):
            parser = subparsers.get(name)
            if parser is None:
                continue
            parser.set_defaults(config=str(_DEFAULT_CONFIG))
            parser.add_argument(
                "--priority",
                default=None,
                metavar="ENGINES",
                help=(
                    "Comma-separated engine priority, e.g. brave,tavily,searxng "
                    "(overrides WEBSEARCH_PRIORITY)"
                ),
            )
            parser.add_argument(
                "--rerank-enabled",
                dest="rerank_enabled",
                action=argparse.BooleanOptionalAction,
                default=None,
                help=(
                    "Enable or disable deduplication + BM25 re-ranking in "
                    "parallel mode (overrides POLYSEEK_RERANK_ENABLED)"
                ),
            )
            parser.add_argument(
                "--rerank-rrf-k",
                dest="rerank_rrf_k",
                type=float,
                default=None,
                metavar="K",
                help="RRF rank-fusion constant for re-ranking",
            )
            parser.add_argument(
                "--rerank-engine-weight",
                dest="rerank_engine_weight",
                type=float,
                default=None,
                metavar="WEIGHT",
                help="Engine-rank weight for re-ranking",
            )
            parser.add_argument(
                "--rerank-bm25-weight",
                dest="rerank_bm25_weight",
                type=float,
                default=None,
                metavar="WEIGHT",
                help="BM25 score weight for re-ranking",
            )
            parser.add_argument(
                "--rerank-title-weight",
                dest="rerank_title_weight",
                type=float,
                default=None,
                metavar="WEIGHT",
                help="BM25 title field weight for re-ranking",
            )
            parser.add_argument(
                "--rerank-content-weight",
                dest="rerank_content_weight",
                type=float,
                default=None,
                metavar="WEIGHT",
                help="BM25 content field weight for re-ranking",
            )
            parser.add_argument(
                "--rerank-url-weight",
                dest="rerank_url_weight",
                type=float,
                default=None,
                metavar="WEIGHT",
                help="BM25 URL field weight for re-ranking",
            )
            parser.add_argument(
                "--rerank-k1",
                dest="rerank_k1",
                type=float,
                default=None,
                metavar="K1",
                help="BM25 k1 parameter for re-ranking",
            )
            parser.add_argument(
                "--rerank-b",
                dest="rerank_b",
                type=float,
                default=None,
                metavar="B",
                help="BM25 b parameter for re-ranking",
            )

    def dispatch(self, parsed: argparse.Namespace) -> None:
        app = self.app
        if isinstance(app, PolyseekApp):
            updates = {
                name: getattr(parsed, name)
                for name in _WEBSEARCH_KWARGS
                if hasattr(parsed, name) and getattr(parsed, name) is not None
            }
            if updates:
                app._polyseek_kwargs.update(updates)
        super().dispatch(parsed)


def main(argv: list[str] | None = None) -> None:
    """CLI: ``polyseek-server openapi|mcp|gateway|keys ...``.

    Delegates to ``toolregistry-server``'s CLI via :class:`PolyseekCLI`
    so subcommands and flags stay in sync.
    """
    return PolyseekCLI().main(argv)


if __name__ == "__main__":  # pragma: no cover
    main()
