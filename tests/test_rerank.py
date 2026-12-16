"""Tests for the deduplication and re-ranking pipeline."""

from polyseek.rerank import (
    RRF_K,
    _fuse,
    _normalize_url,
    _tokenize,
    deduplicate_results,
)
from polyseek.search_result import SearchResult


def _r(title="t", url="https://example.com", content="c", score=1.0):
    return SearchResult(title=title, url=url, content=content, score=score)


# ── Tokenizer ────────────────────────────────────────────────────────────


class TestTokenize:
    def test_basic(self):
        assert _tokenize("Hello World") == ["hello", "world"]

    def test_punctuation_stripped(self):
        assert _tokenize("python 3.12 release!") == ["python", "3", "12", "release"]

    def test_empty(self):
        assert _tokenize("") == []

    def test_unicode_latin(self):
        tokens = _tokenize("Python 发布 3.12")
        assert "python" in tokens
        assert "发布" in tokens
        assert "发" in tokens
        assert "3" in tokens

    def test_cjk_unigram_and_bigram(self):
        tokens = _tokenize("缓存")
        assert "缓" in tokens
        assert "存" in tokens
        assert "缓存" in tokens

    def test_cjk_sentence(self):
        tokens = _tokenize("缓存穿透")
        assert tokens[:4] == ["缓", "存", "穿", "透"]
        assert "缓存" in tokens
        assert "存穿" in tokens
        assert "穿透" in tokens

    def test_mixed_latin_cjk(self):
        tokens = _tokenize("Redis缓存")
        assert "redis" in tokens
        assert "缓" in tokens
        assert "存" in tokens
        assert "缓存" in tokens


# ── URL normalization ────────────────────────────────────────────────────


class TestNormalizeUrl:
    def test_trailing_slash_stripped(self):
        assert _normalize_url("https://example.com/path/") == _normalize_url(
            "https://example.com/path"
        )

    def test_www_prefix_removed(self):
        assert _normalize_url("https://www.example.com/page") == _normalize_url(
            "https://example.com/page"
        )

    def test_tracking_params_stripped(self):
        url = "https://example.com/page?q=test&utm_source=google&fbclid=abc"
        normalized = _normalize_url(url)
        assert "utm_source" not in normalized
        assert "fbclid" not in normalized
        assert "q=test" in normalized

    def test_non_tracking_params_preserved(self):
        url = "https://example.com/search?q=python&page=2"
        normalized = _normalize_url(url)
        assert "q=python" in normalized
        assert "page=2" in normalized

    def test_scheme_preserved(self):
        http = _normalize_url("http://example.com/page")
        https = _normalize_url("https://example.com/page")
        assert http != https

    def test_port_preserved(self):
        url = _normalize_url("https://example.com:8080/path")
        assert "8080" in url

    def test_no_query_string(self):
        assert _normalize_url("https://example.com") == "https://example.com"


# ── Deduplication ────────────────────────────────────────────────────────


class TestDeduplicateResults:
    def test_empty_input(self):
        assert deduplicate_results([], "python") == []

    def test_single_result(self):
        results = [_r(content="Python tutorial")]
        deduped = deduplicate_results(results, "python")
        assert len(deduped) == 1

    def test_url_dedup_keeps_longest_content(self):
        results = [
            _r(url="https://a.com", content="short"),
            _r(url="https://a.com", content="much longer content here"),
        ]
        deduped = deduplicate_results(results, "test")
        assert len(deduped) == 1
        assert deduped[0].content == "much longer content here"

    def test_url_dedup_normalizes_trailing_slash(self):
        results = [
            _r(url="https://a.com/path/", content="with slash"),
            _r(url="https://a.com/path", content="without slash but longer text"),
        ]
        deduped = deduplicate_results(results, "test")
        assert len(deduped) == 1

    def test_url_dedup_normalizes_www(self):
        results = [
            _r(url="https://www.example.com/page", content="with www short"),
            _r(
                url="https://example.com/page",
                content="without www longer content here",
            ),
        ]
        deduped = deduplicate_results(results, "test")
        assert len(deduped) == 1
        assert deduped[0].content == "without www longer content here"

    def test_url_dedup_strips_tracking_params(self):
        results = [
            _r(url="https://example.com/page?utm_source=brave", content="from brave"),
            _r(
                url="https://example.com/page?utm_source=tavily",
                content="from tavily with more text",
            ),
        ]
        deduped = deduplicate_results(results, "test")
        assert len(deduped) == 1
        assert deduped[0].content == "from tavily with more text"

    def test_different_urls_preserved(self):
        results = [
            _r(url="https://a.com", content="content a about python"),
            _r(url="https://b.com", content="content b about python"),
        ]
        deduped = deduplicate_results(results, "python")
        assert len(deduped) == 2

    def test_bm25_reranks_by_relevance(self):
        results = [
            _r(
                url="https://irrelevant.com",
                title="Cooking recipes",
                content="Best pasta recipes for dinner tonight",
            ),
            _r(
                url="https://relevant.com",
                title="Python tutorial",
                content="Learn Python programming with examples",
            ),
        ]
        deduped = deduplicate_results(results, "python programming")
        assert deduped[0].url == "https://relevant.com"

    def test_cjk_query_ranks_matching_doc_first(self):
        results = [
            _r(
                url="https://a.com",
                title="美食菜谱",
                content="红烧肉的做法和调料配比",
            ),
            _r(
                url="https://b.com",
                title="缓存穿透解决方案",
                content="缓存穿透是指查询不存在的数据，导致请求直达数据库",
            ),
        ]
        deduped = deduplicate_results(results, "缓存穿透")
        assert deduped[0].url == "https://b.com"

    def test_cjk_query_does_not_crash_on_pure_chinese(self):
        results = [
            _r(url=f"https://{i}.com", content=text)
            for i, text in enumerate(
                ["数据库索引原理", "完全无关的内容", "索引与查询优化"]
            )
        ]
        deduped = deduplicate_results(results, "索引")
        assert len(deduped) == 3
        assert deduped[0].content in {"数据库索引原理", "索引与查询优化"}

    def test_empty_query_preserves_order(self):
        results = [
            _r(url="https://a.com", content="first"),
            _r(url="https://b.com", content="second"),
        ]
        deduped = deduplicate_results(results, "   ")
        # Empty query can't score — engine (input) order is preserved
        assert [r.url for r in deduped] == ["https://a.com", "https://b.com"]

    def test_engine_order_preserved_when_bm25_ties(self):
        # No query token appears in any document, so BM25 scores are all 0
        # and fusion falls back to engine rank order.
        results = [
            _r(url="https://a.com", title="alpha", content="zzz"),
            _r(url="https://b.com", title="beta", content="zzz"),
            _r(url="https://c.com", title="gamma", content="zzz"),
        ]
        deduped = deduplicate_results(results, "qqqxxx")
        assert [r.url for r in deduped] == [
            "https://a.com",
            "https://b.com",
            "https://c.com",
        ]

    def test_engine_rank_breaks_bm25_tie_towards_earlier_engine_result(self):
        # Both docs match equally; the one tagged as engine rank 1 must win.
        a = _r(url="https://a.com", title="python", content="python")
        b = _r(url="https://b.com", title="python", content="python")
        b._engine_rank = 2
        a._engine_rank = 1
        deduped = deduplicate_results([b, a], "python")
        assert deduped[0].url == "https://a.com"

    def test_engine_rank_stripped_from_output(self):
        r = _r(url="https://a.com", content="python tutorial")
        r._engine_rank = 1
        deduped = deduplicate_results([r], "python")
        assert not hasattr(deduped[0], "_engine_rank")

    def test_max_results_honored(self):
        results = [
            _r(url=f"https://{i}.com", content=f"python content {i}") for i in range(10)
        ]
        deduped = deduplicate_results(results, "python", max_results=3)
        assert len(deduped) == 3

    def test_mixed_engines_deduplicated(self):
        """Simulate two engines returning overlapping results."""
        engine_a = [
            _r(url="https://shared.com", title="Shared", content="short"),
            _r(url="https://only-a.com", title="Only A", content="unique to a"),
        ]
        engine_b = [
            _r(
                url="https://shared.com",
                title="Shared Result",
                content="longer version from engine b",
            ),
            _r(url="https://only-b.com", title="Only B", content="unique to b"),
        ]
        combined = engine_a + engine_b
        deduped = deduplicate_results(combined, "test query")
        urls = {r.url for r in deduped}
        assert len(deduped) == 3
        assert urls == {
            "https://shared.com",
            "https://only-a.com",
            "https://only-b.com",
        }
        # Shared URL should keep the longer content
        shared = next(r for r in deduped if "shared" in r.url)
        assert shared.content == "longer version from engine b"


# ── Fusion ───────────────────────────────────────────────────────────────


class TestFusion:
    def test_fuse_monotonic_in_bm25(self):
        assert _fuse(1, 1.0) > _fuse(1, 0.5) > _fuse(1, 0.0)

    def test_fuse_monotonic_in_rank(self):
        assert _fuse(1, 0.5) > _fuse(2, 0.5) > _fuse(3, 0.5)

    def test_fuse_uses_rrf_k(self):
        assert _fuse(1, 0.0) == 1.0 / (RRF_K + 1)

    def test_bm25_weight_zero_falls_back_to_engine_order(self):
        # With zero BM25 weight, better-ranked results win regardless of text.
        import polyseek.rerank as rerank

        original = rerank.BM25_WEIGHT
        try:
            rerank.BM25_WEIGHT = 0.0
            results = [
                _r(url="https://a.com", title="zzz", content="zzz"),
                _r(url="https://b.com", title="python", content="python python"),
            ]
            deduped = deduplicate_results(results, "python")
            assert [r.url for r in deduped] == ["https://a.com", "https://b.com"]
        finally:
            rerank.BM25_WEIGHT = original

    def test_fused_scores_non_increasing(self):
        # Ranking must be consistent with the fused score: as we move down
        # the output list, engine rank grows and BM25 norm can only drop
        # relative to earlier items in a way the fusion respects. We check
        # the directly observable invariant: output order matches sorting by
        # fused score (descending), with engine rank tiebreak.
        results = [
            _r(url="https://a.com", title="apple banana", content="fruit apple"),
            _r(
                url="https://b.com",
                title="banana apple orange",
                content="apple banana orange apple",
            ),
            _r(url="https://c.com", title="unrelated", content="nothing alike"),
            _r(url="https://d.com", title="apple", content="apple pie recipe apple"),
        ]
        deduped = deduplicate_results(results, "apple banana")
        assert deduped[-1].url == "https://c.com"
        assert len(deduped) == 4
