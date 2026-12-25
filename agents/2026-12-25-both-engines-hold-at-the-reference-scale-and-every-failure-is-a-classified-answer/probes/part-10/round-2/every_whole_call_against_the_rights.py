"""The rows probe of round 1 with its whole calls read by ``whole.py``, one statement a stream, and its pages as they were.

    uv run python <this file>
"""

from __future__ import annotations

import runpy
from pathlib import Path as OsPath

import whole
import amended

paged = amended.run


async def run(storage, who, root, *, after=None, limit=11, max_depth=None, reshape=None, fill=None):
    if limit is not None:
        return await paged(storage, who, root, after=after, limit=limit, max_depth=max_depth, reshape=reshape)
    rows, _, work = await whole.whole(storage, who, root, after=after, max_depth=max_depth, reshape=reshape)
    return rows, work


amended.run = run
runpy.run_path(str(OsPath(__file__).resolve().parents[1] / "round-1" / "every_page_against_the_rights.py"), run_name="__main__")
