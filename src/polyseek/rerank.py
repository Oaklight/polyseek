"""Deduplication and re-ranking for multi-engine search results.

Pipeline for each call to :func:`deduplicate_results`:

1. **URL normalisation + dedup** — URLs are normalised (strip tracking
   params, ``www.`` prefix, trailing slashes) and results sharing a key are
   collapsed. The result with the longest ``content`` wins; the surviving
   result inherits the *best* (lowest) engine rank among its duplicates.
2. **BM25F scoring** — surviving results are indexed as multi-field
   documents (``title``, ``content``, ``url``) with per-field weights and
   scored against the query with Okapi BM25 (via the vendored, MIT-licensed
   ``sparse_search`` module). Field weights and BM25 parameters are module
   constants.
3. **Fusion** — each result gets a fused score combining the position the
   engine returned it at with its normalised BM25 relevance:

   ``fused = ENGINE_WEIGHT / (RRF_K + engine_rank) + BM25_WEIGHT * bm25_norm``

   where ``engine_rank`` is the 1-based position of the result within its
   engine's output (or within the merged input list when no rank is tagged),
   and ``bm25_norm = bm25 / max(bm25)`` (0 when all scores are 0). This is a
   weighted Reciprocal-Rank-Fusion-style combination of the engine ranking
   and the lexical-relevance ranking, with the BM25 side min-max-normalised
   to [0, 1] so both terms are comparable. With ``BM25_WEIGHT = 0`` the
   output order equals pure engine order; with ``ENGINE_WEIGHT = 0`` it
   equals pure BM25 order. Ties break by engine rank, then by input order,
   so the output is fully deterministic.

Design notes and credits:

- Algorithms (Okapi BM25/BM25F, RRF per Cormack et al., SIGIR 2009, and
  CJK unigram+bigram tokenization) are standard IR techniques. This module
  is an independent implementation written for this project.
- The CJK tokenizer and field-weighting design were inspired by the
  ``searxng-bm25-reranker`` project (AGPL-3.0-or-later). No code from that
  project is used or copied here.
- The inverted index / BM25F implementation is the ``sparse_search`` module
  from zerodep (MIT License, (c) Peng Ding), vendored under
  ``polyseek/_vendor/`` — see ``_vendor/zerodep.lock.json``.
- HTML tags/entities are stripped from title/content before scoring so
  markup does not pollute term frequencies.

No network access, no external services, no environment variables. All
knobs are module-level constants.
"""

from __future__ import annotations

import html
import os as _os
import re
from contextlib import suppress
from urllib.parse import parse_qs, unquote, urlencode, urlsplit, urlunsplit

from ._vendor.sparse_search import SparseIndex
from .search_result import SearchResult


def _env_bool(name: str, default: bool) -> bool:
    raw = _os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off", ""}


def _env_float(name: str, default: float) -> float:
    raw = _os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# ── Tunable constants ─────────────────────────────────────────────────────
# All of these can be overridden per-deployment via env vars
# (POLYSEEK_RERANK_*) or per-instance via WebSearch(...).  The resolver
# order is: constructor arg > env var > this default.
#: Whether re-ranking (dedup + BM25/RRF) is enabled by default.
RERANK_ENABLED_DEFAULT = _env_bool("POLYSEEK_RERANK_ENABLED", True)
#: RRF constant controlling how quickly the engine-rank contribution decays.
RRF_K = 60
#: Weight of the engine-rank term in the fused score.
ENGINE_WEIGHT = 1.0
#: Weight of the normalised BM25 term in the fused score.
BM25_WEIGHT = 1.0
#: BM25F field weights.
TITLE_WEIGHT = 2.0
CONTENT_WEIGHT = 1.0
URL_WEIGHT = 0.5
#: Okapi BM25 parameters.
BM25_K1 = 1.5
BM25_B = 0.75


def resolve_rerank_params(
    *,
    enabled: bool | None = None,
    rrf_k: float | None = None,
    engine_weight: float | None = None,
    bm25_weight: float | None = None,
    title_weight: float | None = None,
    content_weight: float | None = None,
    url_weight: float | None = None,
    k1: float | None = None,
    b: float | None = None,
) -> dict[str, bool | float]:
    """Resolve effective rerank parameters.

    Priority: explicit arg > ``POLYSEEK_RERANK_*`` env var > module default.
    Callers may pass a subset; ``None`` means "not specified".
    """
    return {
        "enabled": _env_bool("POLYSEEK_RERANK_ENABLED", RERANK_ENABLED_DEFAULT)
        if enabled is None
        else enabled,
        "rrf_k": _env_float("POLYSEEK_RERANK_RRF_K", RRF_K) if rrf_k is None else rrf_k,
        "engine_weight": _env_float("POLYSEEK_RERANK_ENGINE_WEIGHT", ENGINE_WEIGHT)
        if engine_weight is None
        else engine_weight,
        "bm25_weight": _env_float("POLYSEEK_RERANK_BM25_WEIGHT", BM25_WEIGHT)
        if bm25_weight is None
        else bm25_weight,
        "title_weight": _env_float("POLYSEEK_RERANK_TITLE_WEIGHT", TITLE_WEIGHT)
        if title_weight is None
        else title_weight,
        "content_weight": _env_float("POLYSEEK_RERANK_CONTENT_WEIGHT", CONTENT_WEIGHT)
        if content_weight is None
        else content_weight,
        "url_weight": _env_float("POLYSEEK_RERANK_URL_WEIGHT", URL_WEIGHT)
        if url_weight is None
        else url_weight,
        "k1": _env_float("POLYSEEK_RERANK_BM25_K1", BM25_K1) if k1 is None else k1,
        "b": _env_float("POLYSEEK_RERANK_BM25_B", BM25_B) if b is None else b,
    }


# Query parameters injected by analytics / ad platforms.  Stripping these
# prevents the same page from appearing as two different URLs when engines
# return different tracking suffixes.
_TRACKING_PARAMS: frozenset[str] = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "ref",
        "fbclid",
        "gclid",
        "msclkid",
        "mc_cid",
        "mc_eid",
    }
)


def _normalize_url(url: str) -> str:
    """Normalize a URL for deduplication purposes.

    Applies the following transformations:
        1. Strip trailing slashes from the path.
        2. Remove ``www.`` prefix from the hostname.
        3. Strip common tracking query parameters (utm_*, fbclid, etc.).

    The original URL stored in the ``SearchResult`` is never modified —
    this function is only used to build the dedup key.

    Args:
        url: Raw URL string.

    Returns:
        Normalized URL string suitable for equality comparison.
    """
    parts = urlsplit(url)

    # Remove www. prefix
    host = parts.hostname or ""
    if host.startswith("www."):
        host = host[4:]
    # Reconstruct netloc (preserve port if present)
    netloc = host
    if parts.port:
        netloc = f"{host}:{parts.port}"

    # Strip trailing slashes from path
    path = parts.path.rstrip("/")

    # Remove tracking query parameters
    if parts.query:
        params = parse_qs(parts.query, keep_blank_values=True)
        cleaned = {k: v for k, v in params.items() if k not in _TRACKING_PARAMS}
        query = urlencode(cleaned, doseq=True)
    else:
        query = ""

    return urlunsplit((parts.scheme, netloc, path, query, ""))


# ── Tokenizer ─────────────────────────────────────────────────────────────

_WORD_RE = re.compile(r"[\w]+", re.UNICODE)

# CJK Unified Ideographs, extensions A/B, compatibility ideographs,
# Hiragana, Katakana (incl. halfwidth and phonetic extensions), and enclosed
# CJK letters. Hangul is deliberately excluded: Korean separates words with
# spaces, so whole-word tokens beat unigram+bigram there.
_CJK_RANGES: tuple[tuple[int, int], ...] = (
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0x3400, 0x4DBF),  # Extension A
    (0x20000, 0x2A6DF),  # Extension B
    (0xF900, 0xFAFF),  # Compatibility Ideographs
    (0x3040, 0x309F),  # Hiragana
    (0x30A0, 0x30FF),  # Katakana
    (0x31F0, 0x31FF),  # Katakana Phonetic Extensions
    (0xFF66, 0xFF9D),  # Halfwidth Katakana
    (0x31C0, 0x31EF),  # CJK Strokes
    (0x3200, 0x32FF),  # Enclosed CJK Letters and Months
)


def _is_cjk(char: str) -> bool:
    cp = ord(char)
    return any(start <= cp <= end for start, end in _CJK_RANGES)


def _emit_cjk(run: list[str], tokens: list[str]) -> None:
    """Emit unigrams and bigrams for a run of CJK characters."""
    tokens.extend(run)
    tokens.extend(run[i] + run[i + 1] for i in range(len(run) - 1))


def _tokenize(text: str) -> list[str]:
    """Tokenize text with CJK awareness.

    Latin/numeric runs are emitted as lowercase word tokens. Runs of CJK
    characters are decomposed into unigrams and bigrams (better recall for
    unsegmented Chinese/Japanese). Mixed runs such as ``"python3入门"`` are
    split at script boundaries.
    """
    tokens: list[str] = []
    for match in _WORD_RE.finditer(text.lower()):
        word = match.group()
        latin: list[str] = []
        cjk_run: list[str] = []
        for ch in word:
            if _is_cjk(ch):
                if latin:
                    tokens.append("".join(latin))
                    latin.clear()
                cjk_run.append(ch)
            else:
                if cjk_run:
                    _emit_cjk(cjk_run, tokens)
                    cjk_run.clear()
                latin.append(ch)
        if latin:
            tokens.append("".join(latin))
        if cjk_run:
            _emit_cjk(cjk_run, tokens)
    return tokens


# ── Text preparation ──────────────────────────────────────────────────────

_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>")


def _strip_markup(text: str) -> str:
    """Decode HTML entities and drop tags so markup does not pollute terms."""
    return _TAG_RE.sub(" ", html.unescape(text))


def _url_text(url: str) -> str:
    """Reduce a URL to ``host path`` (query/fragment dropped, unquoted)."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return f"{host} {unquote(parts.path)}".strip()


# ── Internals ─────────────────────────────────────────────────────────────


def _engine_rank(result: SearchResult, fallback_pos: int) -> int:
    """Return the 1-based engine rank for *result*.

    Reads the private ``_engine_rank`` attribute set by the parallel
    dispatcher. Falls back to ``fallback_pos + 1`` for results that were
    never tagged (e.g. direct callers of ``deduplicate_results``).
    """
    rank = getattr(result, "_engine_rank", None)
    if isinstance(rank, int) and rank > 0:
        return rank
    return fallback_pos + 1


def _strip_engine_rank(results: list[SearchResult]) -> None:
    for r in results:
        with suppress(AttributeError):
            del r._engine_rank  # ty: ignore[missing-attribute]


def _fuse(
    engine_rank: int,
    bm25_normalized: float,
    *,
    rrf_k: float = RRF_K,
    engine_weight: float = ENGINE_WEIGHT,
    bm25_weight: float = BM25_WEIGHT,
) -> float:
    """Fuse engine rank and normalized BM25 score (see module docstring)."""
    return engine_weight / (rrf_k + engine_rank) + bm25_weight * bm25_normalized


def _bm25_scores(
    docs: list[SearchResult],
    query: str,
    *,
    k1: float = BM25_K1,
    b: float = BM25_B,
    title_weight: float = TITLE_WEIGHT,
    content_weight: float = CONTENT_WEIGHT,
    url_weight: float = URL_WEIGHT,
) -> list[float]:
    """BM25F score for each doc, aligned with ``docs`` order (0 for misses)."""
    index = SparseIndex(
        variant="bm25",
        k1=k1,
        b=b,
        delta=0.0,
        field_weights={
            "title": title_weight,
            "content": content_weight,
            "url": url_weight,
        },
        tokenize=_tokenize,
    )
    indexed: list[int] = []
    for i, r in enumerate(docs):
        fields = {
            "title": _strip_markup(r.title or ""),
            "content": _strip_markup(r.content or ""),
            "url": _url_text(r.url),
        }
        if not any(v.strip() for v in fields.values()):
            continue
        index.add(str(i), fields)
        indexed.append(i)

    scores = [0.0] * len(docs)
    if not indexed or not _tokenize(query):
        return scores
    for item in index.search(query, top_k=len(indexed)):
        scores[int(item.doc_id)] = item.score
    return scores


def deduplicate_results(
    results: list[SearchResult],
    query: str,
    *,
    max_results: int | None = None,
    enabled: bool | None = None,
    rrf_k: float | None = None,
    engine_weight: float | None = None,
    bm25_weight: float | None = None,
    title_weight: float | None = None,
    content_weight: float | None = None,
    url_weight: float | None = None,
    k1: float | None = None,
    b: float | None = None,
) -> list[SearchResult]:
    """Deduplicate and re-rank search results.

    Steps:
        1. **URL dedup** — results sharing a normalized URL are collapsed;
           the copy with the longest ``content`` wins and inherits the best
           engine rank seen among the duplicates.
        2. **BM25F re-rank** — surviving results are scored against *query*
           with field-weighted BM25 (title 2.0, content 1.0, url 0.5).
        3. **Fusion** — BM25 is max-normalized and combined with the rank an
           engine returned the result at:
           ``fused = ENGINE_WEIGHT / (RRF_K + engine_rank) + BM25_WEIGHT * norm``.
           Ties break by engine rank, then input order.

    Any private ``_engine_rank`` attribute consumed from the inputs is
    removed before returning, so callers never see it.

    Args:
        results: Combined results from multiple engines (may contain dupes).
        query: The original search query string.
        max_results: Optional cap on the number of returned results.

    Returns:
        Deduplicated results, best first.
    """
    cfg = resolve_rerank_params(
        enabled=enabled,
        rrf_k=rrf_k,
        engine_weight=engine_weight,
        bm25_weight=bm25_weight,
        title_weight=title_weight,
        content_weight=content_weight,
        url_weight=url_weight,
        k1=k1,
        b=b,
    )
    if cfg["enabled"] is False:
        return list(results[:max_results] if max_results is not None else results)

    if not results:
        return []

    # ── Step 1: URL dedup (keep longest content; best engine rank) ───────
    best_by_url: dict[str, SearchResult] = {}
    rank_by_url: dict[str, int] = {}
    order: list[str] = []
    for pos, r in enumerate(results):
        key = _normalize_url(r.url)
        rank = _engine_rank(r, pos)
        existing = best_by_url.get(key)
        if existing is None:
            best_by_url[key] = r
            rank_by_url[key] = rank
            order.append(key)
            continue
        if len(r.content or "") > len(existing.content or ""):
            best_by_url[key] = r
        if rank < rank_by_url[key]:
            rank_by_url[key] = rank

    unique = [best_by_url[key] for key in order]
    engine_ranks = [rank_by_url[key] for key in order]

    if len(unique) <= 1:
        _strip_engine_rank(unique)
        return unique[:max_results] if max_results is not None else unique

    # ── Step 2: BM25F scores ─────────────────────────────────────────────
    raw_scores = _bm25_scores(
        unique,
        query,
        k1=cfg["k1"],
        b=cfg["b"],
        title_weight=cfg["title_weight"],
        content_weight=cfg["content_weight"],
        url_weight=cfg["url_weight"],
    )
    max_score = max(raw_scores, default=0.0)
    normalized = (
        [s / max_score for s in raw_scores] if max_score > 0.0 else [0.0] * len(unique)
    )

    # ── Step 3: fuse and sort ─────────────────────────────────────────────
    fused = [
        (
            _fuse(
                rank,
                norm,
                rrf_k=cfg["rrf_k"],
                engine_weight=cfg["engine_weight"],
                bm25_weight=cfg["bm25_weight"],
            ),
            rank,
            pos,
        )
        for pos, (rank, norm) in enumerate(zip(engine_ranks, normalized, strict=True))
    ]
    order_idx = sorted(range(len(unique)), key=lambda i: (-fused[i][0], fused[i][1], i))
    ranked = [unique[i] for i in order_idx]

    _strip_engine_rank(ranked)
    if max_results is not None:
        return ranked[:max_results]
    return ranked
