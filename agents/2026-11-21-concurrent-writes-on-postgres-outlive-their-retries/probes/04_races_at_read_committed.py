"""Probe 04: the Postgres race suite with the spec's design patched in, as a pytest plugin.

Usage, from the repository root, with ``VFS_TEST_POSTGRES_URL`` set:
``PYTHONPATH=<this folder> uv run pytest tests/storage/database/test_races.py -m postgres -p 04_races_at_read_committed``.
With ``VFS_PROBE_DESIGN=today`` the plugin patches nothing, for the baseline.

The design as the spec's decisions 1 to 3 state it: the five file-write verbs (write without append, edit,
mkdir, mkedge, rmedge) take ``READ COMMITTED`` on their connection; every other ``_execute_write`` caller
(grants, membership, posture) and every other runner keeps its isolation; ``POSTGRESQL.guard_miss`` is
``redrive``. The race suite stages rival commits on the write path's seams (``write:before-snapshot``,
``write:before-apply``, ``write:after-labels``, ``mkedge:before-insert``) and on the topology verbs' seams,
including the revoke, posture and membership races of ``TestRightsAtCommit`` and the label windows. What it
printed is in ``04_results.txt``.
"""

from __future__ import annotations

import os
from dataclasses import replace

from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database import dialects

FILE_WRITE_VERBS = frozenset({"write", "edit", "mkdir", "mkedge", "rmedge"})
SEEN: dict[tuple[str, str], int] = {}

if os.environ.get("VFS_PROBE_DESIGN", "rc") != "today":
    dialects.PROFILES["postgresql"] = replace(dialects.POSTGRESQL, guard_miss="redrive")
    _original = backend_module.DatabaseStorage._execute_write

    async def _execute_write(self, op, fn):  # noqa: ANN001, ANN202
        options = backend_module.op_execution_options(self._host.profile, writer=True)
        if op in FILE_WRITE_VERBS and self._host.profile.name == "postgresql":
            options["isolation_level"] = "READ COMMITTED"
        key = (op, str(options.get("isolation_level")))
        SEEN[key] = SEEN.get(key, 0) + 1
        outcome = await self._mutate(op, backend_module.fenced(fn, self._host), options)
        return self._host.take_advisories(outcome)

    backend_module.DatabaseStorage._execute_write = _execute_write  # ty: ignore[invalid-assignment]


def pytest_terminal_summary(terminalreporter) -> None:  # noqa: ANN001
    design = os.environ.get("VFS_PROBE_DESIGN", "rc")
    terminalreporter.write_line(f"probe 04 design={design} runner isolation per op: {sorted(SEEN.items())}")
