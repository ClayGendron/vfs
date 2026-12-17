"""The serialized-verb kit — what delete, restore, destroy, move and copy share.

A serialized verb rewrites or hides part of the namespace that other
rows depend on — a subtree's path caches, the tombstone over a whole
tree, the rows a purge destroys — so it cannot interleave with another
such verb. The first statement of each one's body takes the per-mount
serialization point (:func:`serialize`: a locking read of the one-row lock table,
which nothing else reads, so a verb never holds up a write, a read or a
rights compile), and every read runs after it inside the same
transaction, so refusal checks judge post-rival state and later targets
see earlier targets' effects.

Writes are deliberately *not* serialized with these verbs, so every
claim a verb makes on a row is guarded on the version it read at the
probe that judged it (:func:`claim`): a rival write committing inside
the window bumps the row and flips the guard, and the verb redrives
whole from a fresh snapshot — re-collection is correctness by
construction. The same discipline covers a destination-address claim
lost to an unserialized rival: the unique violation redrives, and the
fresh ladder returns the honest per-pair refusal with the caller's own
attribution — never a classification off mid-race state, never raw
driver text. Every guard proves it matched through what the dialect
verifiably reports (rowcount where sane, RETURNING where modeled) or
refuses ``unsupported``.

A verb that claims many rows at once uses :func:`claim_rows`: one
guarded update over the whole claim set, set-based where the dialect
runs a VALUES join, verified executemany elsewhere, so the claim costs
one statement per chunk whatever the batch size. :func:`bump_many` is
the set form of the bump.

The rest of the kit is the shared shape of such a verb: one bounded
pre-batch snapshot of the live rows at the targets and their ancestors
(:func:`fetch_snapshot`), a point read on the side it names
(:func:`point_row`), the live parent gate a destination must pass
(:func:`dest_parent_id`), the unguarded bump a namespace change owes
its holder (:func:`bump`), and the change of each executed target
re-read after the batch (:class:`PendingRow`, :func:`final_rows`,
:func:`observe_final`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, cast

from pydantic_core import PydanticUndefined
from sqlalchemy import Update, bindparam, column, select, update, values

from vfs.models import CONTENT_KINDS, Change
from vfs.models.rows import vid_at
from vfs.results import ErrorKind, ResultError, classified
from vfs.storage.backends.database.descent import (
    ancestor_chain,
    classify_miss,
    hinted,
    rows_by_path,
    targets_with_ancestors,
    tombstone_side,
)
from vfs.storage.backends.database.dialects import (
    StaleSnapshot,
    chunked,
    lock_rows,
    statement_budget,
    supports_values_update,
)
from vfs.storage.backends.database.membership import membership

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from sqlalchemy import Column, ColumnElement, Delete, Table
    from sqlalchemy.engine import CursorResult, RowMapping
    from sqlalchemy.ext.asyncio import AsyncSession

    from vfs.paths import ObjectKind, Path
    from vfs.storage.backends.database.descent import Admits
    from vfs.storage.backends.database.dialects import DialectProfile
    from vfs.storage.backends.database.staging import StagedEntry
    from vfs.vid import VidMint

# The pre-batch committed snapshot: classification and observation state.
SNAPSHOT_COLUMNS: Final[tuple[str, ...]] = (
    "entry_id",
    "parent_id",
    "path",
    "name",
    "kind",
    "version",
    "size_bytes",
    "deleted_at",
)

# A live-occupant probe adds rights and hash columns for read-gated exists/dest records.
OCCUPANT_COLUMNS: Final[tuple[str, ...]] = (*SNAPSHOT_COLUMNS, "owner_id", "everyone_level", "content_hash")


class Claim(NamedTuple):
    """One row a verb claims: its id and the version the verb judged it at."""

    entry_id: str
    version: int


class PendingRow(NamedTuple):
    """One executed target's change, captured at execution time.

    The captured values are the fallback: after the loop every pending
    path is re-read in one chunked pass and the final values win — a
    later target may have bumped an earlier one — but a path a later
    target moved away falls back to these. *content_hash* is the hash
    recorded on the body a transfer carried; a restore leaves it unset.
    """

    path: Path
    status: Literal["created", "updated", "unchanged"]
    kind: ObjectKind
    version: int
    size_bytes: int
    entry_id: str
    content_hash: str | None = None


# ---------------------------------------------------------------------------
# The serialization point and the guarded claim
# ---------------------------------------------------------------------------


async def serialize(session: AsyncSession, lock: Table) -> None:
    """Take the serialization point — always the first statement of the verb's body.

    A change through a session takes its life's point and confirms its
    session before its body, where it holds nothing another caller needs,
    so a verb waiting there holds up no other verb.

    One locking read of the mount's single lock row, held to the end of
    the transaction: rival serialized verbs queue on it, and nothing
    else ever reads that row, so no write, read or rights compile waits
    behind a verb on any engine. Spelled as the kit's locking read,
    ``FOR UPDATE``; on SQLite, whose writer transaction is the lock, the
    read is inert.
    """
    await session.execute(lock_rows(select(lock.c.id).where(lock.c.id == 1)))


async def claim(
    session: AsyncSession,
    profile: DialectProfile,
    stmt: Update | Delete,
    proof: Column[Any],
    *,
    miss: str,
) -> ResultError | None:
    """Execute a single-row guarded statement and prove exactly one row matched.

    The evidence ladder mirrors the write family's refusal doctrine:
    rowcount where the dialect declares it sane, RETURNING *proof* where
    the dialect models it, else a classified ``unsupported`` — an
    unverifiable guarded claim never proceeds. A proven zero-row outcome
    raises :class:`StaleSnapshot` with *miss* as its context.
    """
    dialect = session.get_bind().dialect
    returning = dialect.update_returning if isinstance(stmt, Update) else dialect.delete_returning
    if dialect.supports_sane_rowcount:
        matched = cast("CursorResult[Any]", await session.execute(stmt)).rowcount
    elif returning:
        matched = len((await session.execute(stmt.returning(proof))).all())
    else:
        detail = f"guarded claims cannot be verified on {profile.name}: no RETURNING, no sane rowcount"
        return classified(ErrorKind.unsupported, detail=detail)
    if matched == 0:
        raise StaleSnapshot(miss)
    return None


async def claim_rows(
    session: AsyncSession,
    entry: Table,
    profile: DialectProfile,
    parameter_budget: int,
    membership_budget: int,
    claims: Sequence[Claim],
    *,
    side: ColumnElement[bool],
    assign: Mapping[str, Any],
    miss: str,
) -> ResultError | None:
    """One guarded update over every claim, proving each matched.

    The statement sets *assign* on each claimed row where its id, its
    judged version and the tombstone *side* all hold. It runs set-based
    over a VALUES join with RETURNING where the dialect runs one,
    executemany verified by the aggregate rowcount where that is sane,
    the per-row floor where only single rowcounts are, else a
    classified ``unsupported`` — an unverifiable guarded claim never
    proceeds. Any shortfall raises :class:`StaleSnapshot` with *miss*
    as its context: the verb redrives whole.
    """
    if not claims:
        return None
    dialect = session.get_bind().dialect
    if supports_values_update(profile, dialect):

        def build(rows: Sequence[Claim]) -> Update:
            return _claim_values_stmt(entry, rows, side, assign)

        per_statement = statement_budget(
            build,
            claims[0],
            dialect,
            parameter_budget=parameter_budget,
            row_width=len(claims[0]),
            row_cap=membership_budget,
        )
        for chunk in chunked(claims, per_statement):
            matched = len((await session.execute(build(chunk))).all())
            _prove(matched, len(chunk), miss)
        return None
    if not dialect.supports_sane_rowcount:
        detail = f"guarded claims cannot be verified on {profile.name}: no RETURNING, no sane rowcount"
        return classified(ErrorKind.unsupported, detail=detail)
    stmt = (
        update(entry)
        .where(entry.c.entry_id == bindparam("b_id"), entry.c.version == bindparam("b_ver"), side)
        .values(**assign)
    )
    for chunk in chunked(claims, membership_budget):
        params = [{"b_id": claim_.entry_id, "b_ver": claim_.version} for claim_ in chunk]
        if dialect.supports_sane_multi_rowcount:
            matched = cast("CursorResult[Any]", await session.execute(stmt, params)).rowcount
        else:
            matched = 0
            for row_params in params:
                matched += cast("CursorResult[Any]", await session.execute(stmt, row_params)).rowcount
        _prove(matched, len(params), miss)
    return None


async def bump(session: AsyncSession, entry: Table, entry_id: str) -> None:
    """One unguarded SQL-side increment — a namespace change bumps its holder."""
    await session.execute(update(entry).where(entry.c.entry_id == entry_id).values(version=entry.c.version + 1))


async def bump_many(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, entry_ids: Iterable[str]
) -> None:
    """The set form of :func:`bump`: each distinct holder once, one statement per chunk."""
    for chunk in chunked(sorted(set(entry_ids)), membership_budget):
        stmt = update(entry).where(membership(entry.c.entry_id, chunk, profile)).values(version=entry.c.version + 1)
        await session.execute(stmt)


# ---------------------------------------------------------------------------
# Reads a serialized verb judges by
# ---------------------------------------------------------------------------


async def fetch_snapshot(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, targets: list[Path]
) -> dict[str, RowMapping]:
    """One bounded fetch of the live rows: targets, their ancestors, the root."""
    columns = snapshot_columns(entry)
    paths = targets_with_ancestors(targets)
    return await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live")


async def point_row(
    session: AsyncSession, entry: Table, path: str, names: Sequence[str] = SNAPSHOT_COLUMNS
) -> RowMapping | None:
    """The live row at *path*, which the key holds to one, with the columns *names* select."""
    stmt = select(*snapshot_columns(entry, names)).where(entry.c.path == path, tombstone_side(entry, trashed=False))
    return (await session.execute(stmt)).mappings().first()


def snapshot_columns(entry: Table, names: Sequence[str] = SNAPSHOT_COLUMNS) -> list[Column[Any]]:
    """The entry columns *names* select — the snapshot's by default."""
    return [entry.c[name] for name in names]


async def dest_parent_id(
    session: AsyncSession,
    entry: Table,
    dest: Path,
    profile: DialectProfile,
    membership_budget: int,
    *,
    admits: Admits | None = None,
    owner: str | None = None,
) -> str | ResultError:
    """The destination's parent id after the live POSIX parent gate.

    A missing ancestor, or one that holds only deleted rows, is
    ``not_found`` at that component, with the trashed hint where the
    caller reaches a deleted row there; a non-directory is ``wrong_kind``
    there — the shared descent ladder, read live so a parent minted by an
    earlier target in the batch counts.
    """
    chain = ancestor_chain(dest)
    paths = [*(str(ancestor) for ancestor in chain), "/"]
    columns = [entry.c.entry_id, entry.c.path, entry.c.kind]
    found = await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live")
    kinds = {path: row["kind"] for path, row in found.items()}
    if any(kinds.get(ancestor) != "directory" for ancestor in chain):
        (refused,) = await hinted(
            session, entry, [classify_miss(dest, kinds)], profile, membership_budget, admits=admits, owner=owner
        )
        return refused
    return found[str(dest.parent_dir)]["entry_id"]


# ---------------------------------------------------------------------------
# Observing the executed batch
# ---------------------------------------------------------------------------


async def final_rows(
    session: AsyncSession, entry: Table, profile: DialectProfile, membership_budget: int, paths: list[str]
) -> dict[str, RowMapping]:
    """One bounded re-read of the live row at every pending path after the batch."""
    columns = [entry.c.entry_id, entry.c.path, entry.c.kind, entry.c.version, entry.c.size_bytes, entry.c.content_hash]
    return await rows_by_path(session, entry, paths, columns, profile, membership_budget, side="live")


def observe_final(pending: PendingRow, final: RowMapping | None, mint: VidMint, *, hashed: bool = False) -> Change:
    """The change of one executed target: the re-read row where it still stands, else the captured values.

    *hashed* reports the recorded hash beside them, as a transfer does.
    """
    row: Mapping[Any, Any] = pending._asdict() if final is None else final
    fields: dict[str, Any] = {
        "path": pending.path,
        "kind": row["kind"],
        "size_bytes": row["size_bytes"],
        "status": pending.status,
    }
    fields |= {"version": row["version"], "vid": vid_at(mint, row["entry_id"], row["version"])}
    return written(row["content_hash"], **fields) if hashed else Change(**fields)


def observe_staged(path: Path, status: str, staged: StagedEntry, mint: VidMint) -> Change:
    """The change of a write's staged row: its final material, at the version the batch gave it."""
    vid = vid_at(mint, staged.entry_id, staged.version)
    fields = {"kind": staged.kind, "size_bytes": staged.size_bytes, "version": staged.version, "vid": vid}
    return written(staged.content_hash, path=path, status=status, **fields)


def observe_settled(path: Path, status: str, row: RowMapping, version: int, mint: VidMint) -> Change:
    """The change of a write's settled row: the committed row at *version*, a later bump included."""
    vid = vid_at(mint, row["entry_id"], version)
    return written(row["content_hash"], path=path, kind=row["kind"], version=version, vid=vid, status=status)


_CHANGE_DEFAULTS: Final[dict[str, Any]] = {
    name: field.default for name, field in Change.model_fields.items() if field.default is not PydanticUndefined
}


def written(content_hash: str | None, **fields: Any) -> Change:
    """A written row's change: a file carries its recorded hash in its mask, a null one included.

    A directory has no body, so its mask never names the hash. A write,
    an edit, an append, a copy and a move report through this one rule.
    """
    data: dict[str, Any] = dict(fields)
    data["content_hash"] = content_hash
    kind = data.get("kind")
    if kind is not None and kind not in CONTENT_KINDS:
        data["size_bytes"] = None
        data["executable"] = None
    populated = data.get("populated")
    if populated is None:
        populated = frozenset(k for k, v in data.items() if v is not None and k in Change.model_fields)
    if kind in CONTENT_KINDS and "content_hash" not in populated:
        populated = populated | {"content_hash"}
    data["populated"] = populated
    return Change.model_construct(_fields_set=set(data), **{**_CHANGE_DEFAULTS, **data})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _claim_values_stmt(
    entry: Table, rows: Sequence[Claim], side: ColumnElement[bool], assign: Mapping[str, Any]
) -> Update:
    """One guarded claim as a VALUES join over *rows*, RETURNING the ids it matched."""
    incoming = values(
        column("v_id", entry.c.entry_id.type),
        column("v_ver", entry.c.version.type),
        name="incoming",
    ).data(list(rows))
    return (
        update(entry)
        .where(entry.c.entry_id == incoming.c.v_id, entry.c.version == incoming.c.v_ver, side)
        .values(**assign)
        .returning(entry.c.entry_id)
    )


def _prove(matched: int, expected: int, miss: str) -> None:
    """A guarded claim set matched every row, or the snapshot it judged is stale."""
    if matched != expected:
        raise StaleSnapshot(miss)
