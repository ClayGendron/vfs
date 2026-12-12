"""Vary each graph setting separately on the same physical indexes."""

from __future__ import annotations

import sys
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING, LiteralString, cast

from recall import SETTINGS, SHARES, postgres

if TYPE_CHECKING:
    from collections.abc import Iterator


def combinations() -> Iterator[tuple[str, int, list[LiteralString]]]:
    for ef, mb, budget in product((40, 200), (4, 64), (20_000, 500_000)):
        # Extend the runner's walk controls with the eight combinations of integers.
        mode = f"ef{ef}_mb{mb}_tuples{budget}"
        controls = [
            cast("LiteralString", f"SET LOCAL hnsw.ef_search = {ef}"),
            cast("LiteralString", f"SET LOCAL work_mem = '{mb}MB'"),
            cast("LiteralString", f"SET LOCAL hnsw.max_scan_tuples = {budget}"),
        ]
        yield mode, mb, controls


def sweep(root: Path) -> None:
    for mode, _, controls in combinations():
        SETTINGS[mode] = controls
        for schema, shares in (("vec1m", (1,)), ("model", tuple(SHARES))):
            for share in shares:
                postgres(schema, mode, share, root / f"{schema}-{share}.json")


if __name__ == "__main__":
    sweep(Path(sys.argv[1]))
