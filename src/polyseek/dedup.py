"""Backwards-compatible shim.

The deduplication/re-ranking implementation moved to
:mod:`polyseek.rerank`. This module re-exports the public names so existing
imports keep working. New code should import from ``polyseek.rerank``.
"""

from .rerank import _normalize_url, _tokenize, deduplicate_results

__all__ = ["deduplicate_results", "_normalize_url", "_tokenize"]
