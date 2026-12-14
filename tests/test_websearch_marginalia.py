"""Tests for MarginaliaSearch."""

from unittest.mock import MagicMock, patch

import pytest

from polyseek._vendor.httpclient import HTTPError, HttpTimeoutError
from polyseek.base import SearchBackendError
from polyseek.search_result import SearchResult
from polyseek.engines.marginalia import (
    DEFAULT_BASE_URL,
    V2_BASE_URL,
    MarginaliaSearch,
)


@pytest.fixture(autouse=True)
def _no_marginalia_env(monkeypatch):
    """Ensure tests are isolated from ambient Marginalia env vars."""
    monkeypatch.delenv("MARGINALIA_API_KEY", raising=False)
    monkeypatch.delenv("MARGINALIA_BASE_URL", raising=False)


def _marginalia_response(results=None):
    if results is None:
        results = [
            {
                "url": "https://example.com",
                "title": "Hello World",
                "description": "Some content",
            }
        ]
    return {"query": "hello", "license": "MIT", "results": results}


class TestMarginaliaInit:
    def test_is_configured(self):
        assert MarginaliaSearch()._is_configured() is True

    def test_build_headers(self):
        h = MarginaliaSearch()._build_headers()
        assert h["Accept"] == "application/json"

    def test_custom_base_url(self):
        s = MarginaliaSearch("https://custom.example.com")
        assert s.base_url == "https://custom.example.com"

    def test_env_base_url(self, monkeypatch):
        monkeypatch.setenv("MARGINALIA_BASE_URL", "https://env.example.com")
        s = MarginaliaSearch()
        assert s.base_url == "https://env.example.com"


class TestMarginaliaParseResults:
    def test_parse_success(self):
        s = MarginaliaSearch()
        raw = _marginalia_response(
            [
                {"url": "https://a.com", "title": "T1", "description": "D1"},
                {"url": "https://b.com", "title": "T2", "description": "D2"},
            ]
        )
        results = s._parse_results(raw)
        assert len(results) == 2
        assert results[0].title == "T1"
        assert results[0].content == "D1"

    def test_parse_empty(self):
        assert MarginaliaSearch()._parse_results({"results": []}) == []

    def test_parse_missing_results_key(self):
        assert MarginaliaSearch()._parse_results({}) == []

    def test_parse_missing_fields(self):
        s = MarginaliaSearch()
        results = s._parse_results({"results": [{"url": "https://x.com"}]})
        assert results[0].title == "No title"
        assert results[0].content == "No content available"


class TestMarginaliaSearch:
    @patch("polyseek.engines.marginalia.Client")
    def test_success(self, mock_client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = _marginalia_response()
        mock_resp.raise_for_status = MagicMock()
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.return_value = mock_resp
        mock_client.return_value = inst
        results = MarginaliaSearch().search("hello", max_results=5)
        assert len(results) == 1
        assert isinstance(results[0], SearchResult)
        called_url = inst.get.call_args[0][0]
        assert "hello" in called_url
        assert "count=5" in called_url

    @patch("polyseek.engines.marginalia.Client")
    def test_url_encoding(self, mock_client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = _marginalia_response()
        mock_resp.raise_for_status = MagicMock()
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.return_value = mock_resp
        mock_client.return_value = inst
        MarginaliaSearch().search("json api")
        called_url = inst.get.call_args[0][0]
        assert "json%20api" in called_url

    @patch("polyseek.engines.marginalia.Client")
    def test_empty_query(self, mock_client):
        assert MarginaliaSearch().search("") == []
        assert MarginaliaSearch().search("   ") == []

    @patch("polyseek.engines.marginalia.Client")
    def test_503_error(self, mock_client):
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.side_effect = HTTPError(
            503,
            "Service Unavailable",
            "https://api.marginalia.nu/public/search/hello?count=5",
        )
        mock_client.return_value = inst
        with pytest.raises(SearchBackendError, match="503"):
            MarginaliaSearch().search("hello")

    @patch("polyseek.engines.marginalia.Client")
    def test_timeout(self, mock_client):
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.side_effect = HttpTimeoutError("Timeout")
        mock_client.return_value = inst
        with pytest.raises(SearchBackendError, match="timed out"):
            MarginaliaSearch().search("hello")

    @patch("polyseek.engines.marginalia.Client")
    def test_http_error_generic(self, mock_client):
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.side_effect = HTTPError(
            500, "oops", "https://api.marginalia.nu/public/search/hello?count=5"
        )
        mock_client.return_value = inst
        with pytest.raises(SearchBackendError, match="500"):
            MarginaliaSearch().search("hello")


def _v2_response(results=None):
    if results is None:
        results = [
            {
                "url": "https://example.com",
                "title": "Hello World",
                "description": "Some content",
            }
        ]
    return {"query": "hello", "license": "MIT", "results": results}


def _mock_client(mock_client, *, json_data=None, status_code=200, headers=None, text=""):
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.headers = headers or {}
    mock_resp.text = text
    mock_resp.json.return_value = json_data if json_data is not None else _v2_response()
    mock_resp.raise_for_status = MagicMock()
    inst = MagicMock()
    inst.__enter__.return_value = inst
    inst.__exit__.return_value = None
    inst.get.return_value = mock_resp
    mock_client.return_value = inst
    return inst


class TestMarginaliaV2:
    def test_v2_selected_when_env_key_set(self, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "test-key-123")
        s = MarginaliaSearch()
        assert s._use_v2 is True
        assert s.base_url == V2_BASE_URL

    def test_v2_selected_when_constructor_key(self):
        s = MarginaliaSearch(api_key="ctor-key")
        assert s._use_v2 is True
        assert s.base_url == V2_BASE_URL
        assert s._build_headers()["API-Key"] == "ctor-key"

    @patch("polyseek.engines.marginalia.Client")
    def test_v2_request_url_and_headers(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "secret-key")
        inst = _mock_client(mock_client)
        s = MarginaliaSearch()
        results = s.search("hello world", max_results=7)
        assert len(results) == 1
        args, kwargs = inst.get.call_args
        url = args[0]
        assert url.startswith(f"{V2_BASE_URL}/search?")
        assert "query=hello+world" in url
        assert "count=7" in url
        assert kwargs["headers"]["API-Key"] == "secret-key"

    @patch("polyseek.engines.marginalia.Client")
    def test_v2_optional_params(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "secret-key")
        inst = _mock_client(mock_client)
        s = MarginaliaSearch()
        s.search("hello", max_results=5, dc="us", page=2, api_timeout=30)
        url = inst.get.call_args[0][0]
        assert "dc=us" in url
        assert "page=2" in url
        assert "timeout=30" in url

    def test_v2_base_url_override(self, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "k")
        monkeypatch.setenv("MARGINALIA_BASE_URL", "https://marginalia.example.com/")
        s = MarginaliaSearch()
        assert s.base_url == "https://marginalia.example.com"
        assert s._use_v2 is True

    @patch("polyseek.engines.marginalia.Client")
    def test_v2_override_posts_to_search_path(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "k")
        monkeypatch.setenv("MARGINALIA_BASE_URL", "https://marginalia.example.com")
        inst = _mock_client(mock_client)
        MarginaliaSearch().search("hello")
        assert inst.get.call_args[0][0].startswith(
            "https://marginalia.example.com/search?"
        )

    def test_env_base_url_without_key_uses_public_path(self, monkeypatch):
        # Override wins, but without a key we stay on the legacy path shape
        monkeypatch.setenv("MARGINALIA_BASE_URL", "https://mirror.example.com")
        s = MarginaliaSearch()
        assert s.base_url == "https://mirror.example.com"
        assert s._use_v2 is False
        assert "API-Key" not in s._build_headers()

    def test_fallback_warns_when_no_key(self, monkeypatch, caplog):
        import polyseek.engines.marginalia as mod

        warn = MagicMock()
        monkeypatch.setattr(mod, "logger", MagicMock(warning=warn))
        s = MarginaliaSearch()
        assert s.base_url == DEFAULT_BASE_URL
        assert s._use_v2 is False
        assert warn.called

    def test_constructor_key_suppresses_fallback_warning(self, monkeypatch):
        import polyseek.engines.marginalia as mod

        warn = MagicMock()
        monkeypatch.setattr(mod, "logger", MagicMock(warning=warn))
        MarginaliaSearch(api_key="k")
        warn.assert_not_called()

    @patch("polyseek.engines.marginalia.Client")
    def test_429_retry_after_surfaced(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "k")
        _mock_client(
            mock_client,
            status_code=429,
            headers={"Retry-After": "120"},
            text="rate limited",
        )
        with pytest.raises(SearchBackendError) as excinfo:
            MarginaliaSearch().search("hello")
        assert "429" in str(excinfo.value)
        assert "120" in str(excinfo.value)

    @patch("polyseek.engines.marginalia.Client")
    def test_503_retry_after_surfaced(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "k")
        _mock_client(
            mock_client,
            status_code=503,
            headers={"retry-after": "30"},
            text="unavailable",
        )
        with pytest.raises(SearchBackendError) as excinfo:
            MarginaliaSearch().search("hello")
        assert "503" in str(excinfo.value)
        assert "30" in str(excinfo.value)

    @patch("polyseek.engines.marginalia.Client")
    def test_429_via_http_error_side_effect(self, mock_client, monkeypatch):
        monkeypatch.setenv("MARGINALIA_API_KEY", "k")
        inst = MagicMock()
        inst.__enter__.return_value = inst
        inst.__exit__.return_value = None
        inst.get.side_effect = HTTPError(429, "slow down", "https://x")
        mock_client.return_value = inst
        with pytest.raises(SearchBackendError, match="429"):
            MarginaliaSearch().search("hello")

    def test_retry_after_http_date(self):
        from polyseek.engines.marginalia import _parse_retry_after

        assert _parse_retry_after("45") == 45
        assert _parse_retry_after("") is None
        assert _parse_retry_after(None) is None
        assert _parse_retry_after("not-a-date") is None
