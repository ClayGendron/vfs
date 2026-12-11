"""Run the MCP server directly via ``python -m vfs.mcp``."""

from __future__ import annotations

import sys

from vfs.cli import _main_serve

if __name__ == "__main__":  # pragma: no cover
    sys.exit(_main_serve(sys.argv[1:], prog="python -m vfs.mcp"))
