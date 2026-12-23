"""A pytest plugin that asks the vector extension's version question on a cursor of its own, as the spec decides.

Load it with ``-p p03_a_cursor_of_its_own`` and this directory on ``PYTHONPATH``; README.md beside this file has the
whole command. It reaches the connection through a private attribute of the adapter cursor, so it is a probe only.
"""

from __future__ import annotations

from typing import Any

from vfs.storage.backends.database import core

_asked = core.has_sqlite_vec


def _asked_apart(cursor: Any) -> bool:
    return _asked(cursor._adapt_connection.cursor())


core.has_sqlite_vec = _asked_apart
