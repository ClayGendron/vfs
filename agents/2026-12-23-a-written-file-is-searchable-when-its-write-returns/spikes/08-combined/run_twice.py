"""A chunk that keeps its id across a fold is scored twice when two segments hold it and one call scores both.

    uv run python run_twice.py
"""

from __future__ import annotations

import json

from data import RESULTS
from shapes import blocks_of

from vfs.models.lexical import score_blocks


def main() -> None:
    # Chunk 7 stands in an old segment and, kept by an edit, in the fresh tier. Chunk 9 stands once.
    old, fresh = {0: [(7, 2, 100), (9, 3, 100)]}, {0: [(7, 2, 100)]}
    apart = [dict(score_blocks(blocks_of(part, [2.2]), [1.0], 100.0, 10)) for part in (old, fresh)]
    together = dict(score_blocks([*blocks_of(old, [2.2]), *blocks_of(fresh, [2.2])], [1.0], 100.0, 10))
    out = {"old alone": apart[0], "fresh alone": apart[1], "both in one call": together}
    (RESULTS / "twice.json").write_text(json.dumps(out, indent=1) + "\n")
    print(out)


if __name__ == "__main__":
    main()
