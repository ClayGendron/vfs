"""The fresh row of a file awaiting the index: how it is written, what makes it valid, the test, the reclaim.

A write leaves one row of ``vfs_fresh`` beside a file's text, holding what :mod:`vfs.models.fresh` makes of that text.
Until a pass indexes the file, a reader judges it by that row in place of its body.

    derived = await derive(profile, texts)                          # before the transaction, off the loop
    await store_fresh(session, tables, profile, budget, {entry_id: text}, derived)   # with the text, in its own

The row names the text it was made from, and :func:`valid` is the one rule that says it speaks for what an entry holds
now. A row that is missing, or not valid, costs a body read and changes no answer, so a site that fails to write one
is slow and never wrong. The one duty no comparison can stand in for is an entry left with no text at all: its hash may
still be the text's, so every site that takes a text away removes the row with it.

The signature's test runs inside the statement that reads the pending rows. Postgres reads the bits with ``get_bit``;
SQLite, which has no bit test, calls a function each connection registers. Either way the pattern's hashes stand in the
statement as whole numbers the engine computed, and :class:`SignatureTest` keeps such a statement out of SQLAlchemy's
cache, where each new pattern would push out one that is used again.

A profile with no bit test, the generic floor, writes no row and reads none.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, NamedTuple

from sqlalchemy import Boolean, ColumnElement, and_, delete, func, literal_column, or_, select, true
from sqlalchemy.ext.compiler import compiles

from vfs.batching import byte_chunked
from vfs.models.fresh import FreshText, fresh_values, pack_tests, signature_filter, signature_tag, signature_tests
from vfs.offload import call_offloaded, offload_pool
from vfs.storage.backends.database.dialects import chunked, upsert_constructor
from vfs.storage.backends.database.membership import membership

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from sqlalchemy import FromClause, Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import ColumnCollection
    from sqlalchemy.sql.compiler import SQLCompiler

    from vfs.models import Entry
    from vfs.models.fresh import FreshValues, SignatureTests
    from vfs.models.rows import VFSTables
    from vfs.storage.backends.database.dialects import DialectProfile

FRESH_BATCH_ROWS: Final = 1_000
"""The rows one driver call upserts."""

FRESH_BATCH_BYTES: Final = 4 * 1024 * 1024
"""The blob bytes one driver call upserts; a single wider row rides alone."""

FRESH_WALK_ROWS: Final = 1_000
"""The rows one slice of a rebuild's walk judges, in a transaction of its own."""

# The bytes of text one call of the engine is handed, so a batch's bodies are never encoded all at once.
_DERIVE_BATCH_BYTES: Final = 8 * 1024 * 1024

SIGNED_PAGE_BINDS: Final = 4
"""What :func:`signed_page` binds beyond the page it wraps: the tag, the seek, and its limit, an offset beside it."""

# The function a SQLite connection registers: a signature's bits and a pattern's packed tests in, 1 or 0 out.
_REGISTERED_TEST: Final = "vfs_signature_admits"

Derived = dict[tuple[str, "str | None", "str | None"], "FreshValues | None"]
"""Values already made, by :attr:`FreshText.key`; ``None`` for a text that gives no row."""


# ---------------------------------------------------------------------------
# The write
# ---------------------------------------------------------------------------


async def derive(profile: DialectProfile, texts: Sequence[FreshText]) -> Derived:
    """The values of each of *texts*, made on the offload pool; nothing where the profile keeps no rows."""
    if not profile.bit_test or not texts:
        return {}
    distinct = list({text.key: text for text in texts}.values())

    def work() -> Derived:
        made: Derived = {}
        for batch in byte_chunked(distinct, lambda item: len(item.text), _DERIVE_BATCH_BYTES):
            made.update(zip((item.key for item in batch), fresh_values(batch), strict=True))
        return made

    return await call_offloaded(offload_pool(), work)


async def derive_entries(profile: DialectProfile, entries: Sequence[Entry]) -> Derived:
    """The values of the texts a write call carries, for the call to make before its transaction opens."""
    texts = [
        FreshText(entry.content_hash, None, entry.path.ext, entry.content)
        for entry in entries
        if entry.data is None and entry.content is not None and entry.content_hash is not None
    ]
    return await derive(profile, texts)


async def store_fresh(
    session: AsyncSession,
    tables: VFSTables,
    profile: DialectProfile,
    membership_budget: int,
    held: Mapping[str, FreshText | None],
    derived: Derived | None = None,
    *,
    minted: frozenset[str] = frozenset(),
) -> None:
    """Bring the fresh row of each entry of *held* to the text it now holds, ``None`` where it holds no text.

    Called in the transaction that stores the texts. A text *derived* does not cover is derived here, off the loop.
    One upsert of a single row, compiled once, is run by the driver over the rows in ``entry_id`` order, a bounded
    batch a call. An entry whose text gives no row, or that holds none, loses the row it had; one of *minted* never
    had one, so nothing is asked of the table for it.
    """
    if not profile.bit_test or not held:
        return
    known = {} if derived is None else derived
    made = known | await derive(profile, [text for text in held.values() if text is not None and text.key not in known])
    rows: list[dict[str, object]] = []
    gone: list[str] = []
    for entry_id in sorted(held):
        text = held[entry_id]
        values = None if text is None else made[text.key]
        if text is not None and values is not None:
            named = {"entry_id": entry_id, "body_hash": text.body_hash, "render_generation": text.generation}
            rows.append(named | values._asdict())
        elif entry_id not in minted:
            gone.append(entry_id)
    fresh = tables.fresh
    insert = upsert_constructor(profile)(fresh)
    columns = {column.name: insert.excluded[column.name] for column in fresh.c if not column.primary_key}
    upsert = insert.on_conflict_do_update(index_elements=[fresh.c.entry_id], set_=columns)
    for page in byte_chunked(rows, _blob_bytes, FRESH_BATCH_BYTES):
        for batch in chunked(page, FRESH_BATCH_ROWS):
            await session.execute(upsert, list(batch))
    for chunk in chunked(gone, membership_budget):
        await session.execute(delete(fresh).where(membership(fresh.c.entry_id, chunk, profile)))


# ---------------------------------------------------------------------------
# Validity and the signature's test
# ---------------------------------------------------------------------------


def names_text(fresh: ColumnCollection[str, Any], held: ColumnCollection[str, Any]) -> ColumnElement[bool]:
    """The fresh row is this entry's and was made from the text it names: the same hash and the same rendering.

    Two absent generations are equal, since a file written as text has none, and an absent hash equals nothing.
    """
    return and_(
        fresh.entry_id == held.entry_id,
        fresh.body_hash == held.content_hash,
        fresh.render_generation.is_not_distinct_from(held.render_generation),
    )


def valid(fresh: ColumnCollection[str, Any], held: ColumnCollection[str, Any]) -> ColumnElement[bool]:
    """The one rule for a row whose signature speaks for what an entry holds: it names the text, under the running tag.

    A row with no bits at all is a damaged one, and speaks for nothing. *held* is the entries' columns, or those of
    any selection that carries ``entry_id``, ``content_hash`` and ``render_generation``.
    """
    return and_(
        names_text(fresh, held),
        fresh.sig_tag == signature_tag(),
        func.length(fresh.bits) > literal_column("0"),
    )


class SignatureTest(ColumnElement[bool]):
    """Whether a signature admits a pattern's tests, as a term each engine spells its own way.

    It holds the pattern's hashes as literal numbers and takes no place in the statement cache, so the statement that
    carries it is compiled on each call.
    """

    inherit_cache = False
    type = Boolean()

    def __init__(self, bits: ColumnElement[bytes], tests: SignatureTests) -> None:
        self.bits = bits
        self.tests = tests


@compiles(SignatureTest, "postgresql")
def _by_get_bit(element: SignatureTest, compiler: SQLCompiler, **kw: Any) -> str:
    """One ``get_bit`` a hash: the hash scaled onto the value's own length, the groups joined by ``OR``."""
    bits = compiler.process(element.bits, **kw)
    held = f"get_bit({bits}, (({{}}::bigint * octet_length({bits})) >> 29)::int) = 1"
    groups = (" AND ".join(held.format(value) for value in group) for group in element.tests)
    return "(" + " OR ".join(f"({group})" for group in groups) + ")"


@compiles(SignatureTest)
def _by_registered(element: SignatureTest, compiler: SQLCompiler, **kw: Any) -> str:
    """The registered function over the bits and the hashes packed in one value; also how a statement prints."""
    return f"{_REGISTERED_TEST}({compiler.process(element.bits, **kw)}, '{pack_tests(element.tests)}')"


def register_signature_test(dbapi_connection: Any) -> None:
    """Give one SQLite connection the function :class:`SignatureTest` calls there."""
    dbapi_connection.create_function(_REGISTERED_TEST, 2, _admits, deterministic=True)


class SignedScan(NamedTuple):
    """A pattern's tests, ready for the scan that reads the pending rows."""

    fresh: FromClause
    tests: SignatureTests


def signed_scan(tables: VFSTables, profile: DialectProfile, plan: Sequence[Sequence[int]] | None) -> SignedScan | None:
    """What narrows a scan for a matcher's gram *plan*; ``None`` where no signature could, or none is kept."""
    tests = signature_tests(plan) if profile.bit_test else None
    return None if tests is None else SignedScan(tables.fresh.alias("fresh"), tests)


def signed_page(page: Select[Any], scan: SignedScan, limit: int) -> Select[Any]:
    """The first *limit* rows of *page* that hold no valid signature or one that admits the pattern, in path order.

    *page* selects a bounded run of entry rows by path, with the three columns :func:`valid` reads. The statement
    always answers a row: ``page_end`` and ``page_rows`` say where the run stopped and how many rows it held, so the
    caller knows whether another follows, and the columns of *page* are all null where it admitted nothing.
    """
    run = page.cte("page")
    edge = select(func.max(run.c.path).label("page_end"), func.count().label("page_rows")).select_from(run).subquery()
    fresh = scan.fresh
    kept = (
        select(run)
        .select_from(run.outerjoin(fresh, valid(fresh.c, run.c)))
        .where(or_(fresh.c.entry_id.is_(None), SignatureTest(fresh.c.bits, scan.tests)))
        .order_by(run.c.path)
        .limit(limit)
        .subquery()
    )
    return select(edge, kept).select_from(edge.outerjoin(kept, true()))


# ---------------------------------------------------------------------------
# The reclaim
# ---------------------------------------------------------------------------


async def reclaim_encoded(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, membership_budget: int, entry_ids: Sequence[str]
) -> None:
    """Delete the fresh rows of those of *entry_ids* a pass has marked, by key, in the transaction that marked them.

    An entry rewritten while the pass ran missed its mark, is pending still, and keeps the row its new write made.
    """
    if not profile.bit_test:
        return
    entry, fresh = tables.entry, tables.fresh
    for chunk in chunked(sorted(entry_ids), membership_budget):
        marked = select(entry.c.entry_id).where(membership(entry.c.entry_id, chunk, profile), entry.c.encoded)
        await session.execute(delete(fresh).where(fresh.c.entry_id.in_(marked)))


async def walk_fresh(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile, after: str | None
) -> str | None:
    """Judge the next slice of rows past the entry *after*, delete the dead ones, and answer where it stopped.

    A row stands while it is valid for a live entry that awaits the index. Any other is dead: its entry is gone,
    deleted, indexed, or holds another text. A row a writer holds is passed over, so the walk waits for nobody and no
    writer waits on more than one slice, and the delete judges each row again. ``None`` when no row was left to judge.
    """
    entry, fresh = tables.entry, tables.fresh
    needed = and_(valid(fresh.c, entry.c), entry.c.deleted_at.is_(None), ~entry.c.encoded)
    dead = ~select(entry.c.entry_id).where(needed).correlate(fresh).exists()
    page = select(fresh.c.entry_id, dead.label("dead")).order_by(fresh.c.entry_id).limit(FRESH_WALK_ROWS)
    rows = (await session.execute(page if after is None else page.where(fresh.c.entry_id > after))).all()
    if doomed := [row.entry_id for row in rows if row.dead]:
        named = membership(fresh.c.entry_id, doomed, profile)
        free = select(fresh.c.entry_id).where(named).order_by(fresh.c.entry_id).with_for_update(skip_locked=True)
        taken = (await session.execute(free)).scalars().all()
        await session.execute(delete(fresh).where(membership(fresh.c.entry_id, taken, profile), dead))
    return rows[-1].entry_id if rows else None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _blob_bytes(row: Mapping[str, object]) -> int:
    """The bytes of the row's blobs, which are what a page of rows is metered by."""
    return sum(len(value) for value in row.values() if isinstance(value, bytes))


def _admits(bits: bytes | None, packed: str) -> bool:
    """The registered function: a row with no bits rules nothing out."""
    return bits is None or signature_filter(packed).admits(bits)
