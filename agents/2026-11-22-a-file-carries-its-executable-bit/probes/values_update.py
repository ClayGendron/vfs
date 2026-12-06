"""The rows a Postgres VALUES-join update carries per statement, today and with one column more.

Run from a checkout with its environment built:

    uv run python agents/2026-11-22-a-file-carries-its-executable-bit/probes/values_update.py

It compiles the material update the write path issues on Postgres for an
overwrite, over the asyncpg dialect, and reads the statement budget the
builder charges a chunk at. It prints the row width, the fixed binds, the
rows per statement and the statements a 10,000-file overwrite issues, then
the same arithmetic for a row one bind wider, with the fixed binds unchanged.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql.asyncpg import PGDialect_asyncpg

from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import _STATEMENT_BIND_RESERVE, statement_budget
from vfs.storage.backends.database.writes import _CLOBBER_COLUMNS, _values_update_stmt

FILES = 10_000
BUDGET = PGDialect_asyncpg().insertmanyvalues_max_parameters


def main() -> None:
    entry = build_vfs_tables().entry
    dialect = PGDialect_asyncpg()
    now = datetime.now(UTC)
    probe = ("01H", 1, 2, "/d/f.sh", *(now if "_at" in name else 1 for name in _CLOBBER_COLUMNS))
    width = len(probe)
    for guard in (True, False):
        per = statement_budget(
            lambda rows: _values_update_stmt(entry, rows, guard=guard),
            probe,
            dialect,
            parameter_budget=BUDGET,
            row_width=width,
            row_cap=32_668,
        )
        one = len(_values_update_stmt(entry, [probe], guard=guard).compile(dialect=dialect).bind_names)
        two = len(_values_update_stmt(entry, [probe, probe], guard=guard).compile(dialect=dialect).bind_names)
        fixed = one - (two - one)
        wider = (BUDGET - fixed - _STATEMENT_BIND_RESERVE) // (width + 1)
        print(
            f"guard={guard} budget={BUDGET} width={width} fixed={fixed} reserve={_STATEMENT_BIND_RESERVE}",
            f"rows/statement={per} statements={math.ceil(FILES / per)}",
            f"| width {width + 1}: rows/statement={wider} statements={math.ceil(FILES / wider)}",
        )


main()
