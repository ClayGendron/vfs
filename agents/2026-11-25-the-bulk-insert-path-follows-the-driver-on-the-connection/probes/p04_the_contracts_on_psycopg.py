"""A pytest plugin that runs dev's Postgres contract class on a psycopg 3 URL, with the spec's taken mode, changing no file.

It stands in for the spec's ``TestPostgresPsycopgConformance`` before
that class exists: it pins the Postgres profile's ``bulk_insert`` to
``"core"`` (what ``bulk_insert_mode`` takes on psycopg), and gives
``TestPostgresConformance`` the two settings decision 14 names, no plan
store and ``engine_proven_by``, so the run is the contract the spec's
class would run. ``VFS_TEST_POSTGRES_URL`` carries the psycopg URL, so
the existing marker and fixtures select it. Run from the repository
root, with psycopg installed into the environment:

    VFS_TEST_POSTGRES_URL=postgresql+psycopg://vfs:vfs@localhost:54320/vfs_bulk \\
      uv run --no-sync pytest -p agents.2026-11-25-...probes.p04_the_contracts_on_psycopg ...

A dotted module name cannot hold the work directory's dashes, so the
review's command puts this directory on ``PYTHONPATH`` and names the
module alone: ``PYTHONPATH=<probes dir> ... -p p04_the_contracts_on_psycopg``.
Set ``PROBE_MODE=copy`` to leave the mode as dev declares it.
"""

from __future__ import annotations

import dataclasses
import os

import pytest

from vfs.storage.backends.database import dialects

MODE = os.environ.get("PROBE_MODE", "core")


def pytest_configure(config: pytest.Config) -> None:  # noqa: ARG001
    if MODE != "copy":
        dialects.PROFILES["postgresql"] = dataclasses.replace(dialects.POSTGRESQL, bulk_insert=MODE)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:  # noqa: ARG001
    for item in items:
        cls = getattr(item, "cls", None)
        if cls is not None and cls.__name__ == "TestPostgresConformance":
            cls.plan_backend = None
            cls.engine_proven_by = "TestPostgresConformance on asyncpg"
