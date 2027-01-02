"""Tests for producer-side paging in ``WebSearch.search`` (#277 L1)."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from polyseek.search_result import SearchResult, SearchResultPage
from polyseek.unified import _DEFAULT_PARALLEL_ENGINES, WebSearch


def _rows(
    count: int, *, prefix: str = "r", content: str = "body"
) -> list[SearchResult]:
    return [
        SearchResult(
            title=f"{prefix}{i}",
            url=f"https://example.com/{prefix}{i}",
            content=f"{content}-{i}",
            score=1.0,
        )
        for i in range(count)
    ]


@pytest.fixture
def engines(monkeypatch):
    """Map of fake engine instances; ``search`` slices a fixed result list."""
    state: dict[str, Any] = {}

    def fake_get_engine(self, name: str):
        return state.get(name)

    monkeypatch.setattr(WebSearch, "_get_engine", fake_get_engine)
    return state


def _fake_engine(rows: list[SearchResult]) -> MagicMock:
    engine = MagicMock()

    def search(query: str, *, max_results: int = 5, timeout: float = 10.0, **kw):
        return list(rows[:max_results])

    engine.search.side_effect = search
    return engine


class TestPagingCompatibility:
    def test_default_returns_head_page_and_same_engine_call(self, engines):
        brave = _fake_engine(_rows(10))
        engines["brave"] = brave
        ws = WebSearch()

        results = ws.search("python", engine="brave")

        assert isinstance(results, SearchResultPage)
        assert results == _rows(5)
        assert results.offset == 0
        assert results.limit == 5
        assert results.returned == 5
        assert results.next_offset == 5
        assert results.has_more is True
        brave.search.assert_called_once_with("python", max_results=5, timeout=10.0)

    def test_limit_overrides_count(self, engines):
        brave = _fake_engine(_rows(10))
        engines["brave"] = brave
        ws = WebSearch()

        ws.search("python", engine="brave", count=8, limit=2)

        brave.search.assert_called_once_with("python", max_results=2, timeout=10.0)


class TestPaging:
    def test_first_page(self, engines):
        engines["brave"] = _fake_engine(_rows(10))
        page = WebSearch().search("python", engine="brave", offset=0, limit=3)

        assert [r.title for r in page] == ["r0", "r1", "r2"]
        assert page.next_offset == 3
        assert page.has_more is True
        assert page.truncated_bytes is False

    def test_middle_page(self, engines):
        engines["brave"] = _fake_engine(_rows(10))
        page = WebSearch().search("python", engine="brave", offset=3, limit=3)

        assert [r.title for r in page] == ["r3", "r4", "r5"]
        assert page.offset == 3
        assert page.next_offset == 6
        assert page.has_more is True

    def test_last_page(self, engines):
        engines["brave"] = _fake_engine(_rows(7))
        page = WebSearch().search("python", engine="brave", offset=5, limit=3)

        assert [r.title for r in page] == ["r5", "r6"]
        assert page.next_offset is None
        assert page.has_more is False

    def test_offset_past_end(self, engines):
        engines["brave"] = _fake_engine(_rows(3))
        page = WebSearch().search("python", engine="brave", offset=10, limit=5)

        assert page == []
        assert page.next_offset is None
        assert page.has_more is False
        assert page.returned == 0

    def test_limit_zero_returns_empty_without_engine_call(self, engines):
        brave = _fake_engine(_rows(5))
        engines["brave"] = brave
        page = WebSearch().search("python", engine="brave", offset=2, limit=0)

        assert page == []
        assert page.offset == 2
        assert page.limit == 0
        assert page.next_offset is None
        assert brave.search.call_count == 0

    def test_auto_mode_pages(self, engines):
        # tavily is the first default-priority engine.
        engines["tavily"] = _fake_engine(_rows(10))
        page = WebSearch().search("python", offset=2, limit=3)

        assert [r.title for r in page] == ["r2", "r3", "r4"]
        assert page.next_offset == 5

    def test_parallel_mode_pages_after_merging(self, engines, monkeypatch):
        monkeypatch.setenv("WEBSEARCH_PARALLEL_ENGINES", "brave")
        engines["brave"] = _fake_engine(_rows(10))
        page = WebSearch().search("python", engine="parallel", offset=4, limit=2)

        assert [r.title for r in page] == ["r4", "r5"]
        assert page.next_offset == 6
        assert page.has_more is True

    def test_metadata_dict(self, engines):
        engines["brave"] = _fake_engine(_rows(5))
        page = WebSearch().search("python", engine="brave", offset=1, limit=2)

        meta = page.metadata
        assert meta["offset"] == 1
        assert meta["limit"] == 2
        assert meta["returned"] == 2
        assert meta["next_offset"] == 3
        assert meta["has_more"] is True
        assert meta["total"] is None
        assert meta["byte_length"] == len(
            json.dumps(
                [
                    {
                        "title": r.title,
                        "url": r.url,
                        "content": r.content,
                        "score": r.score,
                    }
                    for r in page
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )


class TestMaxBytes:
    def test_drops_trailing_rows_to_fit(self, engines):
        engines["brave"] = _fake_engine(_rows(5))
        # Each row is ~76 bytes; two rows fit in 200, three do not.
        page = WebSearch().search(
            "python", engine="brave", offset=0, limit=5, max_bytes=200
        )

        assert 0 < len(page) < 5
        assert page.truncated_bytes is True
        assert page.next_offset == len(page)
        assert page.has_more is True
        assert page.byte_length <= 200
        assert page.byte_length == len(
            json.dumps(
                [
                    {
                        "title": r.title,
                        "url": r.url,
                        "content": r.content,
                        "score": r.score,
                    }
                    for r in page
                ],
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        )

    def test_trims_first_row_content_when_single_row_too_large(self, engines):
        engines["brave"] = _fake_engine(
            [SearchResult(title="t", url="https://e.com", content="x" * 500, score=1.0)]
        )
        page = WebSearch().search("python", engine="brave", limit=1, max_bytes=120)

        assert len(page) == 1
        assert len(page[0].content) < 500
        assert page.truncated_bytes is True
        assert page.byte_length <= 120
        # A full page is a continuation hint: the engine may have more rows.
        assert page.next_offset == 1
        assert page.has_more is True

    def test_trims_on_utf8_boundary(self, engines):
        engines["brave"] = _fake_engine(
            [SearchResult(title="t", url="u", content="é" * 200, score=1.0)]
        )
        page = WebSearch().search("python", engine="brave", limit=1, max_bytes=100)

        assert len(page) == 1
        assert page.byte_length <= 100
        # No replacement characters from a split multi-byte sequence.
        assert "\ufffd" not in page[0].content

    @pytest.mark.parametrize("char", ['"', "\\", "\n"])
    def test_trims_first_row_with_json_escaping(self, engines, char):
        engines["brave"] = _fake_engine(
            [SearchResult(title="t", url="u", content=char * 500, score=1.0)]
        )
        page = WebSearch().search("python", engine="brave", limit=1, max_bytes=120)

        assert len(page) == 1
        assert page.truncated_bytes is True
        assert page.byte_length <= 120
        assert page[0].content
        assert set(page[0].content) == {char}

    def test_no_cut_keeps_metadata_clean(self, engines):
        engines["brave"] = _fake_engine(_rows(2))
        page = WebSearch().search("python", engine="brave", limit=3, max_bytes=10_000)

        assert len(page) == 2
        assert page.truncated_bytes is False
        assert page.next_offset is None
        assert page.has_more is False

    def test_full_untrimmed_page_reports_continuation(self, engines):
        engines["brave"] = _fake_engine(_rows(10))
        page = WebSearch().search("python", engine="brave", limit=2, max_bytes=10_000)

        assert len(page) == 2
        assert page.truncated_bytes is False
        assert page.next_offset == 2
        assert page.has_more is True


class TestValidation:
    @pytest.mark.parametrize(
        ("kwargs", "match"),
        [
            ({"offset": -1}, "offset"),
            ({"offset": True}, "offset"),
            ({"offset": 1.5}, "offset"),
            ({"limit": -1}, "limit"),
            ({"limit": True}, "limit"),
            ({"limit": "2"}, "limit"),
            ({"max_bytes": 0}, "max_bytes"),
            ({"max_bytes": 1}, "max_bytes"),
            ({"max_bytes": -10}, "max_bytes"),
            ({"max_bytes": True}, "max_bytes"),
        ],
    )
    def test_invalid_values_raise(self, engines, kwargs, match):
        engines["brave"] = _fake_engine(_rows(3))
        with pytest.raises(ValueError, match=match):
            WebSearch().search("python", engine="brave", **kwargs)

    def test_validation_runs_for_empty_query(self, engines):
        with pytest.raises(ValueError, match="offset"):
            WebSearch().search("", offset=-1)

    def test_empty_query_returns_empty_page(self, engines):
        page = WebSearch().search("", offset=2, limit=3)
        assert page == []
        assert isinstance(page, SearchResultPage)
        assert page.offset == 2
        assert page.limit == 3


def test_parallel_default_engines_unchanged():
    assert _DEFAULT_PARALLEL_ENGINES == ("brightdata", "brave")
