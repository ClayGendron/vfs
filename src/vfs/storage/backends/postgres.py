"""``PostgresStorage`` — the database backend on Postgres, by name.

Postgres is the engine for a shared deployment. vfs is tested on every
major version the PostgreSQL project supports, with pgvector 0.8
installed by a role that may create extensions. vfs proves the
extension at first touch and never creates it.

    PostgresStorage(url="postgresql+asyncpg://app@db/vfs", schema="vfs")

The class only constructs. Every verb and every difference between the
engines comes from ``DatabaseStorage`` and the Postgres profile it reads.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from vfs.deadline import WALL_TIME_BUDGET
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database.drivers import url_of_engine
from vfs.storage.backends.database.embed import EMBED_CONCURRENCY, EMBED_TIMEOUT_SECONDS
from vfs.storage.backends.database.trash_history import DEFAULT_HISTORY_DAYS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    from sqlalchemy.engine import URL

    from vfs.embedding import EmbeddingProvider
    from vfs.models.vector import NativeEmbeddingConfig
    from vfs.rendering.registry import RendererRegistry
    from vfs.rendering.seam import RenderLimits
    from vfs.storage.grants import Posture
    from vfs.storage.ranking import Ranker


class PostgresStorage(DatabaseStorage):
    """A ``DatabaseStorage`` on Postgres, the engine for a shared deployment.

    ``url`` names the server and the driver, as in
    ``postgresql+asyncpg://app@db/vfs`` or
    ``postgresql+psycopg://app@db/vfs`` for psycopg 3. ``schema`` is the
    Postgres schema the storage's tables live in, so several storages can
    share one database. Every other argument is the one
    ``DatabaseStorage`` takes.

    The ``postgres`` extra installs asyncpg and pgvector. An application
    on psycopg 3 still installs the extra, for the pgvector types native
    vectors need, and so has asyncpg beside its own driver.

    A ``url`` of another dialect raises a ``ValueError`` before any
    engine is built, and the error names both dialects.

    When ``schema`` names a schema the database does not have, first
    touch makes it in a transaction of its own and commits it before it
    makes the tables, so a first touch refused at the tables leaves the
    empty schema for the next one to use. A database role that may not
    make the schema, or the tables in it, or may not use it, is answered
    an ``unavailable`` error whose ``retryable`` is false, with
    ``data["schema"]`` naming the schema and, where the missing right is
    to create, ``data["privilege"]`` set to ``CREATE`` and a message that
    names the grant. The engine's own code for the refusal follows them
    under ``data["vfs.engine_error"]``.

    A file system whose root is this storage keeps the kernel's own
    records in the same database and schema, in tables whose names begin
    ``vfs_kernel_``, ``vfs_session`` or ``vfs_job``, on a second pool of
    the same size, built from the same ``engine_arguments`` without
    ``pool``. A listener put on ``storage.engine`` does not reach it. The
    first use makes those tables, so a role that may not create tables is
    refused the records, with the grant it needs named, until a role that
    may has made them and granted it ``SELECT``, ``INSERT``, ``UPDATE``
    and ``DELETE`` on each.

    It takes ``replay_hours`` and keeps the answers to keyed calls in its
    own schema, as ``DatabaseStorage`` says under "Sending a call twice".
    ``trash_days`` seeds the mount's stored trash retention period at first
    touch, and ``history_days`` seeds its trash history lifetime (365 days
    by default, never shorter than ``trash_days``); an existing schema keeps
    its stored values across every process until changed with
    ``set_trash_days()`` or ``set_history_days()``.
    """

    def __init__(
        self,
        *,
        url: str | URL,
        engine_arguments: Mapping[str, Any] | None = None,
        schema: str | None = None,
        name: str = "database",
        description: str | None = None,
        trash_days: int = 90,
        history_days: int = DEFAULT_HISTORY_DAYS,
        replay_hours: int = 24,
        grep_wall_seconds: float = WALL_TIME_BUDGET,
        search_wall_seconds: float = WALL_TIME_BUDGET,
        glob_wall_seconds: float = WALL_TIME_BUDGET,
        embedder: EmbeddingProvider | None = None,
        native_embedding: NativeEmbeddingConfig | None = None,
        embed_concurrency: int = EMBED_CONCURRENCY,
        embed_timeout_seconds: float = EMBED_TIMEOUT_SECONDS,
        ranker: Ranker | None = None,
        renderers: RendererRegistry | None = None,
        render_limits: RenderLimits | None = None,
        posture: Posture = "read_write",
    ) -> None:
        super().__init__(
            url=url_of_engine(url, engine="postgresql", storage=type(self).__name__),
            engine_arguments=engine_arguments,
            schema=schema,
            name=name,
            description=description,
            trash_days=trash_days,
            history_days=history_days,
            replay_hours=replay_hours,
            grep_wall_seconds=grep_wall_seconds,
            search_wall_seconds=search_wall_seconds,
            glob_wall_seconds=glob_wall_seconds,
            embedder=embedder,
            native_embedding=native_embedding,
            embed_concurrency=embed_concurrency,
            embed_timeout_seconds=embed_timeout_seconds,
            ranker=ranker,
            renderers=renderers,
            render_limits=render_limits,
            posture=posture,
        )
