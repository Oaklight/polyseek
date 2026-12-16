"""polyseek — standalone search providers for LLM agents.

Install: pip install polyseek
"""

__version__ = "0.15.0.dev1"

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
from .search_result import SearchResult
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
    "WebSearch",
    "__version__",
]
