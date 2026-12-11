"""Run the MCP server directly via ``python -m vfs.mcp``."""

from __future__ import annotations

import sys

from vfs.mcp.command import main

if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:], prog="python -m vfs.mcp"))
