"""polyseek — standalone search providers for LLM agents.

Install: pip install polyseek
"""

__version__ = "0.17.0"

from .academics import (
    AcademicSearch,
    AcademicSearchBackendError,
    ArxivSearch,
    OpenAlexSearch,
    PaperResult,
)
from .base import SearchBackendError
from .engines import (
    BraveSearch,
    BrightDataSearch,
    GitHubSearch,
    MarginaliaSearch,
    MwmblSearch,
    RedditSearch,
    ScrapelessSearch,
    SearXNGSearch,
    SerperSearch,
    TavilySearch,
)
from .search_result import SearchResult, SearchResultPage
from .unified import WebSearch

__all__ = [
    "MwmblSearch",
    "MarginaliaSearch",
    "SearXNGSearch",
    "BraveSearch",
    "TavilySearch",
    "SerperSearch",
    "BrightDataSearch",
    "ScrapelessSearch",
    "RedditSearch",
    "GitHubSearch",
    "SearchBackendError",
    "SearchResult",
    "SearchResultPage",
    "WebSearch",
    "AcademicSearch",
    "AcademicSearchBackendError",
    "ArxivSearch",
    "OpenAlexSearch",
    "PaperResult",
    "__version__",
]
