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
