from dataclasses import dataclass
from typing import Any


@dataclass
class SearchResult:
    title: str
    url: str
    content: str
    score: float = 1.0

    def get(self, key: str, default: Any | None = None) -> Any:
        """Support dict-like get method for backward compatibility."""
        return getattr(self, key, default)


class SearchResultPage(list[SearchResult]):
    """One page of search results plus paging metadata.

    Behaves like a plain ``list[SearchResult]`` (iteration, indexing, equality
    and JSON encoding as an array), so existing callers keep working.  The
    paging metadata is available as attributes and through :attr:`metadata`:

    - ``offset``: 0-based index of the first result in this page.
    - ``limit``: effective page size requested (``limit`` or legacy ``count``).
    - ``returned``: number of results in this page.
    - ``next_offset``: offset to pass to the next call, or ``None`` at the end.
    - ``has_more``: whether more rows may exist after this page.
    - ``total``: total available results when the backend reports one
      (currently always ``None``; the engines do not expose a total).
    - ``max_bytes``: byte cap that was applied, if any.
    - ``byte_length``: UTF-8 byte length of the compact JSON array payload.
    - ``truncated_bytes``: whether ``max_bytes`` cut or dropped rows.
    """

    def __init__(
        self,
        items: list[SearchResult] | tuple[SearchResult, ...] = (),
        *,
        offset: int = 0,
        limit: int = 0,
        next_offset: int | None = None,
        has_more: bool = False,
        total: int | None = None,
        max_bytes: int | None = None,
        byte_length: int = 0,
        truncated_bytes: bool = False,
    ) -> None:
        super().__init__(items)
        self.offset = offset
        self.limit = limit
        self.returned = len(self)
        self.next_offset = next_offset
        self.has_more = has_more
        self.total = total
        self.max_bytes = max_bytes
        self.byte_length = byte_length
        self.truncated_bytes = truncated_bytes

    @property
    def metadata(self) -> dict[str, Any]:
        """Paging metadata as a plain dict."""
        return {
            "offset": self.offset,
            "limit": self.limit,
            "returned": self.returned,
            "next_offset": self.next_offset,
            "has_more": self.has_more,
            "total": self.total,
            "max_bytes": self.max_bytes,
            "byte_length": self.byte_length,
            "truncated_bytes": self.truncated_bytes,
        }
