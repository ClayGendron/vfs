"""VFS storage backends.

``DatabaseStorage`` is the one storage implementation. ``SQLiteStorage``
and ``PostgresStorage`` name it on the two engines vfs supports, and
``InMemoryStorage`` is an ``SQLiteStorage`` over a private in-memory
database. Any other SQLAlchemy dialect is served by ``DatabaseStorage``
on the generic floor, which is fit for testing only. ``SCAN_TIER_BUDGET``
is the most bodies one call reads where no index narrows it.
"""

from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.scope import SCAN_TIER_BUDGET
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

__all__ = ["SCAN_TIER_BUDGET", "DatabaseStorage", "InMemoryStorage", "PostgresStorage", "SQLiteStorage"]
