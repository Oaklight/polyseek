"""Tests for the standalone server CLI (requires the [server] extra)."""

from __future__ import annotations

import importlib.util

import pytest

HAS_SERVER = (
    importlib.util.find_spec("toolregistry") is not None
    and importlib.util.find_spec("toolregistry_server") is not None
)

pytestmark = pytest.mark.skipif(not HAS_SERVER, reason="requires the [server] extra")


def test_default_config_is_packaged() -> None:
    from polyseek.server import _DEFAULT_CONFIG

    assert _DEFAULT_CONFIG.is_file()
    assert "tools:" in _DEFAULT_CONFIG.read_text()


def test_cli_exposes_server_subcommands() -> None:
    from polyseek.server import PolyseekCLI

    parser = PolyseekCLI().create_parser()
    subparsers = next(
        action
        for action in parser._actions
        if getattr(action, "choices", None) is not None
        and isinstance(action.choices, dict)
    )
    assert {"openapi", "mcp", "gateway", "keys"} <= set(subparsers.choices)


def test_serving_subcommands_default_to_packaged_config() -> None:
    from polyseek.server import _DEFAULT_CONFIG, PolyseekCLI

    parser = PolyseekCLI().create_parser()
    for command in ("openapi", "mcp", "gateway"):
        parsed = parser.parse_args([command])
        assert parsed.config == str(_DEFAULT_CONFIG)


def test_polyseek_flags_reach_app() -> None:
    from polyseek.server import PolyseekCLI

    cli = PolyseekCLI()
    parser = cli.create_parser()
    parsed = parser.parse_args(
        [
            "openapi",
            "--priority",
            "brave,tavily",
            "--no-rerank-enabled",
            "--rerank-rrf-k",
            "30",
        ]
    )
    captured: dict = {}
    cli.app.serve_openapi = lambda **kwargs: captured.update(kwargs)  # type: ignore[method-assign]
    cli.dispatch(parsed)

    assert cli.app._polyseek_kwargs == {
        "priority": "brave,tavily",
        "rerank_enabled": False,
        "rerank_rrf_k": 30.0,
    }
    assert captured["config_path"] == parsed.config


def test_openapi_reload_flag_is_removed() -> None:
    from polyseek.server import PolyseekCLI

    parser = PolyseekCLI().create_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["openapi", "--reload"])


def test_prepare_registry_accepts_injected_registry() -> None:
    from polyseek.server import PolyseekApp, build_registry

    registry = build_registry()
    app = PolyseekApp()
    assert app.prepare_registry(registry=registry) is registry


def test_registered_tool_metadata_is_live() -> None:
    from toolregistry import ToolTag
    from toolregistry_server.registry_builder import PROFILE_DISABLE_REASON

    from polyseek.server import build_registry

    registry = build_registry()
    search = registry.get_tool("web-search")
    list_engines = registry.get_tool("web-list_engines")
    assert search is not None
    assert list_engines is not None

    search_meta = search.metadata
    assert search_meta.tags == {ToolTag.NETWORK, ToolTag.READ_ONLY}
    assert search_meta.title == "Web Search"
    assert search_meta.defer is False
    assert search_meta.read_only_hint is True
    assert search_meta.idempotent_hint is False
    assert search_meta.open_world_hint is True

    list_meta = list_engines.metadata
    assert list_meta.tags == {ToolTag.READ_ONLY}
    assert ToolTag.NETWORK not in list_meta.tags
    assert list_meta.defer is True
    assert list_meta.read_only_hint is True
    assert list_meta.idempotent_hint is True
    assert list_meta.open_world_hint is False

    # ``--profile local`` disables network tools; list_engines is local
    # introspection, so it must stay enabled.
    from toolregistry_server.registry_builder import apply_profile

    apply_profile(registry, "local")
    assert registry.is_enabled("web-search") is False
    assert registry.get_disable_reason("web-search") == PROFILE_DISABLE_REASON
    assert registry.is_enabled("web-list_engines") is True
    assert registry.get_disable_reason("web-list_engines") is None


def test_narrowed_search_preserves_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    from typing import get_args
    from unittest.mock import MagicMock

    from toolregistry import ToolTag

    from polyseek.unified import WebSearch

    def fake_get_engine(self: WebSearch, name: str):
        return MagicMock() if name == "brave" else None

    monkeypatch.setattr(WebSearch, "_get_engine", fake_get_engine)
    ws = WebSearch()

    narrowed = ws.search
    assert "brave" in get_args(narrowed.__func__.__annotations__["engine"])  # type: ignore[union-attr]
    meta = getattr(narrowed.__func__, "__tool_metadata__", None)
    assert meta is not None
    assert meta["tags"] == {ToolTag.NETWORK, ToolTag.READ_ONLY}
    assert meta["title"] == "Web Search"
    assert meta["read_only_hint"] is True
    assert meta["idempotent_hint"] is False
    assert meta["open_world_hint"] is True


def test_registered_academic_tool_metadata_is_live() -> None:
    from toolregistry import ToolTag
    from toolregistry_server.registry_builder import PROFILE_DISABLE_REASON

    from polyseek.server import build_registry

    registry = build_registry()
    search = registry.get_tool("academics-search")
    list_engines = registry.get_tool("academics-list_engines")
    assert search is not None
    assert list_engines is not None

    search_meta = search.metadata
    assert search_meta.tags == {ToolTag.NETWORK, ToolTag.READ_ONLY}
    assert search_meta.title == "Academic Search"
    assert search_meta.defer is False
    assert search_meta.read_only_hint is True
    assert search_meta.idempotent_hint is False
    assert search_meta.open_world_hint is True

    list_meta = list_engines.metadata
    assert list_meta.tags == {ToolTag.READ_ONLY}
    assert ToolTag.NETWORK not in list_meta.tags
    assert list_meta.defer is True
    assert list_meta.read_only_hint is True
    assert list_meta.idempotent_hint is True
    assert list_meta.open_world_hint is False

    from toolregistry_server.registry_builder import apply_profile

    apply_profile(registry, "local")
    assert registry.is_enabled("academics-search") is False
    assert registry.get_disable_reason("academics-search") == PROFILE_DISABLE_REASON
    assert registry.is_enabled("academics-list_engines") is True
    assert registry.get_disable_reason("academics-list_engines") is None


def test_narrowed_academic_search_preserves_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typing import get_args
    from unittest.mock import MagicMock

    from toolregistry import ToolTag

    from polyseek.academics import AcademicSearch
    from polyseek.server import build_registry

    # build_registry applies the tool metadata to the class before it
    # instantiates AcademicSearch.
    build_registry()

    def fake_get_engine(self: AcademicSearch, name: str):
        return MagicMock() if name == "arxiv" else None

    monkeypatch.setattr(AcademicSearch, "_get_engine", fake_get_engine)
    search = AcademicSearch()

    narrowed = search.search
    func = narrowed.__func__  # type: ignore[union-attr]
    assert "arxiv" in get_args(func.__annotations__["engine"])
    meta = getattr(func, "__tool_metadata__", None)
    assert meta is not None
    assert meta["tags"] == {ToolTag.NETWORK, ToolTag.READ_ONLY}
    assert meta["title"] == "Academic Search"
    assert meta["read_only_hint"] is True
    assert meta["idempotent_hint"] is False
    assert meta["open_world_hint"] is True
