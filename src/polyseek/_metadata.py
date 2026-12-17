"""Re-export of :mod:`toolregistry` metadata helpers for the standalone package.

When the ``[server]`` extra is installed this module mirrors
``toolregistry_hub._metadata`` so ``server.py`` can attach the same
declarations without reaching into the Hub package.
"""

from toolregistry import (  # type: ignore[import-not-found]
    copy_tool_metadata,
    tool_metadata,
)

copy_declaration = copy_tool_metadata

__all__ = ["copy_declaration", "tool_metadata"]
