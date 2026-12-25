"""The cells of the engine table that code can answer, read off three storages that are never connected.

    PYTHONPATH=. uv run --no-sync python <this file>
"""

from __future__ import annotations

import vfs
from tests.support.floor_dialect import FLOOR_URL
from vfs.storage.backends.database.dialects import GENERIC, PROFILES, membership_budget

STORAGES = {
    "SQLite": vfs.SQLiteStorage(path="never-made.db"),
    "PostgreSQL": vfs.PostgresStorage(url="postgresql+asyncpg://nobody@nowhere/none"),
    "Any other database": vfs.DatabaseStorage(url=FLOOR_URL),
}
WHOLE = vfs.InMemoryStorage().capabilities()
for column, storage in STORAGES.items():
    dialect = storage.engine.dialect
    profile = PROFILES.get(dialect.name, GENERIC)
    cells = {
        "class": type(storage).__name__,
        "exported by vfs": type(storage).__name__ in vfs.__all__,
        "dialect": dialect.name,
        "profile": profile.name,
        "declared list budget": profile.in_list_budget,
        "paths in one statement": membership_budget(profile, dialect.insertmanyvalues_max_parameters),
        "withheld": sorted(WHOLE - storage.capabilities()),
    }
    print(column, cells)
