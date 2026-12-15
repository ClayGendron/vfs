"""In-memory staging for the write family — the plan half of plan-then-execute.

A ``WritePlan`` overlays the committed snapshot ``writes.py`` fetched with the
rows a batch means to write, runs the POSIX parent/site gates against that
committed-plus-staged world, and accumulates classified per-entry errors. It
holds no session and runs no SQL: every method here is pure Python against
dictionaries, so a batch is fully adjudicated before any mutation statement is
built. Any error fails the batch whole — ``writes.py`` refuses to execute an
errored plan.

``StagedEntry`` is one path's planned final state — a create or a material
update — carrying the persistence bookkeeping a domain ``Entry`` never holds:
the durable ``entry_id`` (minted here for creates, copied from the committed
row for updates), the ``base`` :class:`PreImage` guard, and ``persistence`` — which
execution pass writes the row's material columns. That is why it lives here
beside the plan and not among the session-free models.

The snapshot holds live rows alone. A deleted row holds no name, so a
name that holds only deleted rows is free: a write or a ``mkdir`` there
stages a create, and no staged row lands on a deleted one. A refusal
that blames a path holding no live row is ``not_found``, and
``writes.py`` asks the deleted side for its hint. Nothing is written
into the trash view itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Final, Literal

from ulid import ULID

from vfs.deadline import current_stored_path_budget
from vfs.models.rows import vid_at
from vfs.paths import MAX_STORED_PATH_LENGTH, TRASH_ROOT, byte_length, is_trash_path
from vfs.results import ErrorKind, ResultError, already_exists, classified, stale_vid, wrong_kind
from vfs.storage.backends.database.descent import ancestor_chain
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.engine import RowMapping

    from vfs.authority import Authority
    from vfs.models.media import Source
    from vfs.paths import ObjectKind, Path
    from vfs.storage.backends.database.rights import Rights
    from vfs.vid import Vid, VidMint, VidOrAbsent

Status = Literal["created", "updated", "unchanged"]
# Which execution pass writes a staged row's material columns. Distinct
# vocabulary from Status, which reports what a finished op did.
PersistenceState = Literal["insert", "update", "adopt"]

RIVAL_COLUMNS: Final[tuple[str, ...]] = (
    "entry_id",
    "kind",
    "path",
    "version",
    "content_hash",
    "owner_id",
    "everyone_level",
)
"""Columns probed for an arbitration rival so ``occupant_exists`` can gate on ``read``."""


@dataclass(frozen=True)
class PreImage:
    """Snapshot facts of the live row a staged update replaces.

    A bytes row with a text rendering carries both ``data`` (authoritative
    bytes) and ``content`` (its rendering), so both fields are kept.
    """

    version: int
    body_version: int | None = None
    size_bytes: int | None = None
    source: Source | None = None
    content_hash: str | None = None
    content: str | None = None
    data: bytes | None = None
    lines: int | None = None
    verified: bool = False
    mime_type: str | None = None  # the type the row held, for the record of a session's change
    executable: bool | None = None  # the bit the row held


@dataclass
class StagedEntry:
    """One path's planned final state: a create or a material update.

    ``ext`` is derived from the path here, never accepted — the stored
    column must agree with the path-derived read gates on every row.
    """

    path: Path
    parent: Path
    kind: ObjectKind
    persistence: PersistenceState  # which pass writes this row; arbitration may rewrite it
    entry_id: str  # durable identity: minted for creates; an arbitration clobber adopts the rival's
    content: str | None = None
    data: bytes | None = None  # the bytes body of a bytes-sourced row; its text is a rendering
    source: Source = "text"
    content_hash: str | None = None
    size_bytes: int = 0
    lines: int = 0
    ext: str | None = field(init=False, default=None)
    mime_type: str | None = None
    executable: bool | None = None  # the bit the entry states; None keeps the stored bit, or stores False
    owner_id: str | None = None  # the payload's declared owner; only the system actor honours it
    base: PreImage | None = None  # replaced row's snapshot facts; None for creates
    version: int = 1  # "insert" mints 1; "update" stages base + 1; bumped "adopt" learns post-execution
    expected: Vid | None = None  # the vid the caller said it replaces; settle refuses any other
    exclusive: bool = False  # the entry only creates: arbitration never lands it on a rival's row
    is_append: bool = False  # True when staged by append onto an existing live file

    def __post_init__(self) -> None:
        self.ext = self.path.ext

    def refresh_material(
        self,
        *,
        kind: ObjectKind,
        content: str | None,
        content_hash: str | None,
        size_bytes: int,
        lines: int,
        mime_type: str | None,
        owner_id: str | None = None,
        data: bytes | None = None,
        source: Source = "text",
        executable: bool | None = None,
    ) -> None:
        """Replace material state, preserving identity and persistence bookkeeping.

        A later entry that states no executable bit keeps the bit an earlier one stated, as two writes in turn do.
        """
        self.kind = kind
        self.content = content
        self.data = data
        self.source = source
        self.content_hash = content_hash
        self.size_bytes = size_bytes
        self.lines = lines
        self.mime_type = mime_type
        self.owner_id = owner_id
        if executable is not None:
            self.executable = executable

    def adopt(self, entry_id: str, version: int) -> None:
        """Lose insert arbitration to an equivalent occupant and stand down.

        No material remains to write: the occupant already is what this
        row meant to create, so identity and version become the occupant's
        — the mkdir-p forgiveness the sequential gates grant, applied at
        arbitration. No pass writes its material columns; the bump pass
        may still affirm the row as a parent of surviving inserts,
        refreshing ``version`` from its read-back.
        """
        self.persistence = "adopt"
        self.entry_id = entry_id
        self.version = version


# ---------------------------------------------------------------------------
# Write plan
# ---------------------------------------------------------------------------


class WritePlan:
    """Staged batch state: the committed snapshot, staged rows, errors.

    ``staged`` overlays ``committed`` for every gate, so entries in one
    batch see the parents earlier entries minted. Staging declares facts
    (which rows attach where); execution derives obligations from them —
    :meth:`derive_bumps` after arbitration has settled every row's final
    state, with ``bump_versions`` holding read-back values when an
    observation needs one. Any error fails the batch whole — an errored
    plan is never executed.
    """

    def __init__(
        self,
        committed: dict[str, RowMapping],
        *,
        authority: Authority | None,
        budget: int,
        mint: VidMint,
        read_rights: Rights | None = None,
    ) -> None:
        self.committed = committed
        self.authority = authority
        self.budget = budget
        self.mint = mint
        self.read_rights = read_rights
        self.staged: dict[Path, StagedEntry] = {}
        self.bump_versions: dict[str, int] = {}
        self.errors: list[ResultError] = []
        self.pending: list[tuple[Path, Status]] = []

    def kind_of(self, path: Path) -> str | None:
        """The kind of the live row at *path* through the staged overlay."""
        staged = self.staged.get(path)
        if staged is not None:
            return staged.kind
        row = self.committed.get(str(path))
        return row["kind"] if row is not None else None

    def parent_id_of(self, staged: StagedEntry) -> str:
        """The parent row's ``entry_id`` through the staged overlay.

        Staged-first because a parent minted in this batch has no
        committed row; a parent that loses arbitration fails the batch
        before its children's rows are ever built.
        """
        parent = self.staged.get(staged.parent)
        if parent is not None:
            return parent.entry_id
        return self.committed[str(staged.parent)]["entry_id"]

    def within_budget(self, path: Path) -> bool:
        """A lawful path must fit the stored-path ceiling, any mount reserve, and the engine's key cap."""
        ambient = current_stored_path_budget()
        stored_cap = MAX_STORED_PATH_LENGTH if ambient is None else min(MAX_STORED_PATH_LENGTH, ambient)
        limit = min(stored_cap, self.budget)
        if byte_length(str(path)) <= limit:
            return True
        detail = (
            f"the path exceeds the {stored_cap}-byte stored path limit (reserving '{TRASH_ROOT}')"
            if limit == stored_cap
            else f"the path exceeds this engine's {self.budget}-byte key budget"
        )
        self.errors.append(classified(ErrorKind.unaddressable, path, detail=detail))
        return False

    def within_namespace(self, path: Path) -> bool:
        """The trash view is an address for reading deleted rows, never a place a write lands."""
        if not is_trash_path(str(path)):
            return True
        detail = f"{TRASH_ROOT} is a view over deleted rows; nothing is written there"
        self.errors.append(classified(ErrorKind.invalid, path, detail=detail))
        return False

    def parent_gate(self, path: Path, *, parents: bool, target: Path) -> bool:
        """The POSIX parent rule: wrong_kind is unconditional; absence needs the flag.

        An ancestor that holds only deleted rows is absent: with the flag
        it is made again, a new directory beside them.
        """
        for ancestor in ancestor_chain(path):
            kind = self.kind_of(ancestor)
            if kind is None:
                if parents:
                    return True
                self.errors.append(classified(ErrorKind.not_found, ancestor, target=target))
                return False
            if kind != "directory":
                self.errors.append(wrong_kind(kind, ancestor, target=target))
                return False
        return True

    def put_file(
        self,
        target: Path,
        *,
        kind: ObjectKind,
        content: str | None,
        content_hash: str | None,
        size_bytes: int,
        lines: int,
        mime_type: str | None,
        overwrite: bool,
        parents: bool,
        owner_id: str | None = None,
        data: bytes | None = None,
        source: Source = "text",
        expected: VidOrAbsent | None = None,
        executable: bool | None = None,
    ) -> Status | None:
        """Gate and stage one content-bearing row; ``None`` means an error was appended.

        Deleted rows at the site hold no name: the write stages a create
        beside them. *executable* is the bit the entry states, or ``None``,
        which keeps the stored bit, and stores ``False`` on a create.

        *expected* is the vid the caller requires at the path, or the mark
        ``ABSENT``. A row that is required exists, so nothing is made for
        it: no parent and no file, and a path with no live row is
        ``not_found``; a live directory standing at the path is the file
        changed, so ``conflict``.
        Whether the vid is the row's is judged later, by :meth:`settle`.
        The mark makes this one entry create-only, as ``overwrite`` false
        makes every entry.
        """
        required = expected is not None and expected != ABSENT
        if not self.within_namespace(target) or not self.within_budget(target):
            return None
        if not self.parent_gate(target, parents=parents and not required, target=target):
            return None
        occupant = self.kind_of(target)
        # Occupied is answered before the occupant's kind, as O_EXCL answers EEXIST over a directory.
        if occupant is not None and (not overwrite or expected == ABSENT):
            self.errors.append(self.occupied(target))
            return None
        # A key is judged against the state before the call, never against this batch's own rows.
        stored = self.committed.get(str(target)) if required else None
        if required and stored is None:
            self.errors.append(classified(ErrorKind.not_found, target))
            return None
        if stored is not None and stored["kind"] == "directory":
            self.errors.append(stale_vid(target, stored["version"], self.vid_of(stored)))
            return None
        if occupant == "directory":
            self.errors.append(wrong_kind("directory", target))
            return None
        self.mint_chain(target)
        stage = self.stage_create if occupant is None else self.stage_update
        stage(
            target,
            kind=kind,
            content=content,
            content_hash=content_hash,
            size_bytes=size_bytes,
            lines=lines,
            mime_type=mime_type,
            owner_id=owner_id,
            data=data,
            source=source,
            executable=executable,
        )
        self.staged[target].expected = expected if required else None
        self.staged[target].exclusive = expected == ABSENT or not overwrite
        return "created" if occupant is None else "updated"

    def occupied(self, path: Path) -> ResultError:
        """The ``exists`` of a create-only write or mkdir at *path*, naming the stored occupant when readable.

        A row this batch itself staged is named bare: it is not stored,
        and the refusal means it never will be.
        """
        if path in self.staged:
            return already_exists(path)
        return occupant_exists(path, self.committed[str(path)], self.mint, self.read_rights)

    def put_dir(self, target: Path, *, parents: bool, exclusive: bool = False) -> Status | None:
        """Gate and stage one directory; deleted rows at the site hold no name, so it is made beside them.

        *exclusive* refuses any live occupant with ``exists``, a
        directory too, as ``mkdir`` does without ``exist_ok``.
        """
        if not self.within_namespace(target):
            return None
        occupant = self.kind_of(target)
        if occupant is not None:
            if exclusive:
                self.errors.append(self.occupied(target))
                return None
            if occupant != "directory":
                self.errors.append(wrong_kind(occupant, target))
                return None
            return "unchanged"
        if not self.within_budget(target) or not self.parent_gate(target, parents=parents, target=target):
            return None
        self.mint_chain(target)
        self.stage_create(target, kind="directory")
        return "created"

    def mint_chain(self, path: Path) -> list[Path]:
        """Stage the missing ancestor directories of *path*, shallowest first."""
        minted: list[Path] = []
        for ancestor in ancestor_chain(path):
            if self.kind_of(ancestor) is None:
                self.stage_create(ancestor, kind="directory")
                minted.append(ancestor)
        return minted

    def stage_create(
        self,
        path: Path,
        *,
        kind: ObjectKind,
        content: str | None = None,
        content_hash: str | None = None,
        size_bytes: int = 0,
        lines: int = 0,
        mime_type: str | None = None,
        owner_id: str | None = None,
        data: bytes | None = None,
        source: Source = "text",
        executable: bool | None = None,
    ) -> None:
        prior = self.staged.get(path)
        if prior is not None:  # a repeat target folds into the one staged row
            prior.refresh_material(
                kind=kind,
                content=content,
                content_hash=content_hash,
                size_bytes=size_bytes,
                lines=lines,
                mime_type=mime_type,
                owner_id=owner_id,
                data=data,
                source=source,
                executable=executable,
            )
            return
        self.staged[path] = StagedEntry(
            path=path,
            parent=path.parent_dir,
            kind=kind,
            persistence="insert",
            entry_id=str(ULID()),
            content=content,
            data=data,
            source=source,
            content_hash=content_hash,
            size_bytes=size_bytes,
            lines=lines,
            mime_type=mime_type,
            executable=executable,
            owner_id=owner_id,
        )

    def stage_update(
        self,
        path: Path,
        *,
        kind: ObjectKind,
        content: str | None,
        content_hash: str | None,
        size_bytes: int,
        lines: int,
        mime_type: str | None,
        owner_id: str | None = None,
        data: bytes | None = None,
        source: Source = "text",
        executable: bool | None = None,
    ) -> None:
        prior = self.staged.get(path)
        if prior is not None:
            prior.refresh_material(
                kind=kind,
                content=content,
                content_hash=content_hash,
                size_bytes=size_bytes,
                lines=lines,
                mime_type=mime_type,
                owner_id=owner_id,
                data=data,
                source=source,
                executable=executable,
            )
            return
        row = self.committed[str(path)]
        self.staged[path] = StagedEntry(
            path=path,
            parent=path.parent_dir,
            kind=kind,
            persistence="update",
            entry_id=row["entry_id"],
            content=content,
            data=data,
            source=source,
            content_hash=content_hash,
            size_bytes=size_bytes,
            lines=lines,
            mime_type=mime_type,
            executable=executable,
            owner_id=owner_id,
            base=PreImage(
                version=row["version"],
                body_version=row.get("body_version"),
                size_bytes=row["size_bytes"],
                source=row["source"],
                content_hash=row["content_hash"],
                # A text row's body is its text. A bytes row's is its bytes, with the rendering beside them.
                content=(
                    row["content"]
                    if isinstance(row.get("content"), str) and (row["source"] == "text" or "data" in row)
                    else None
                ),
                data=row.get("data"),
                mime_type=row.get("mime_type"),
                executable=row.get("executable"),
            ),
            version=row["version"] + 1,
        )

    def verify_base(
        self,
        path: Path,
        *,
        body: str | bytes,
        size_bytes: int,
        lines: int,
        is_append: bool = False,
    ) -> None:
        """Record a verified pre-image body on *path*'s staged update (for edit and append)."""
        staged = self.staged[path]
        assert staged.base is not None
        staged.base = replace(
            staged.base,
            content=body if isinstance(body, str) else None,
            data=body if isinstance(body, bytes) else None,
            size_bytes=size_bytes,
            lines=lines,
            verified=True,
        )
        if is_append:
            staged.is_append = True

    def settle(self, *, proven: frozenset[Path] | None = None) -> None:
        """Drop each staged update that would leave its row as it is, then refuse each stale required vid.

        It runs once, after every entry is staged, so a path written twice
        is judged on its last body. A create has no row to equal. A dropped
        row reports ``unchanged`` and writes nothing: its version, its
        stamps and its index marks stay as they were. When *proven* is given,
        only candidates whose actual stored bytes matched are dropped.

        The drop comes first, so a call sent twice meets its own body and
        hears ``unchanged``, whatever vid it required. Every row left
        whose required vid is not the committed row's is a ``conflict``.
        """
        same = (
            proven
            if proven is not None
            else frozenset(
                path
                for path, staged in self.staged.items()
                if staged.persistence == "update" and same_material(staged, self.committed[str(path)])
            )
        )
        for path in same:
            del self.staged[path]
        if same:
            self.pending = [(path, "unchanged" if path in same else status) for path, status in self.pending]
        for path, staged in self.staged.items():
            if staged.expected is None:
                continue
            if (refused := required_refusal(self.mint, path, self.committed[str(path)], staged.expected)) is not None:
                self.errors.append(refused)

    def vid_of(self, row: RowMapping) -> Vid:
        """The vid of a committed row of the snapshot, at the version it was read at."""
        return vid_at(self.mint, row["entry_id"], row["version"])

    def derive_bumps(self) -> dict[str, str]:
        """The directories whose membership this batch changes: path → entry_id.

        Derived from final staged states, after arbitration, so it cannot
        go stale: every surviving insert attaches a child to its parent. A
        parent standing as this batch's own insert already reflects that
        membership in its fresh row; a committed parent — including one
        acquired at arbitration (adopt), whose identity the staged entry
        carries — owes a guarded bump proving it still lives at its
        address. Absorb and adopt rows attach nothing themselves: the
        occupant they resolved to already held the address.
        """
        bumps: dict[str, str] = {}
        for staged in self.staged.values():
            if staged.persistence != "insert":
                continue
            parent = self.staged.get(staged.parent)
            if parent is None:
                bumps[str(staged.parent)] = self.committed[str(staged.parent)]["entry_id"]
            elif parent.persistence != "insert":
                bumps[str(parent.path)] = parent.entry_id
        return bumps


# ---------------------------------------------------------------------------
# Refusals and predicates
# ---------------------------------------------------------------------------


def same_material(staged: StagedEntry, row: RowMapping) -> bool:
    """Whether *staged* would store what *row* already holds: the same kind, source, body hash and type, and bit.

    Every other column a write sets is worked out from these four, or is
    a stamp that stays true while the body does. Text and bytes of the
    same body hash alike, which is why the source is compared. A body
    with no hash equals nothing. The executable bit is compared only
    where the entry states it, since one that states none keeps it.
    """
    return (
        staged.content_hash is not None
        and staged.content_hash == row["content_hash"]
        and staged.kind == row["kind"]
        and staged.source == row["source"]
        and staged.mime_type == row["mime_type"]
        and (staged.executable is None or staged.executable == row["executable"])
    )


def required_refusal(mint: VidMint, path: Path, row: RowMapping, required: VidOrAbsent | None) -> ResultError | None:
    """The ``conflict`` of a row at *path* whose vid is not the *required* one, or nothing where it is or none is.

    The mark ``ABSENT`` is never a row's vid, so a live row under it is refused too.
    The one comparison every ladder that takes a required vid makes.
    """
    if required is None or required == (vid := vid_at(mint, row["entry_id"], row["version"])):
        return None
    return stale_vid(path, row["version"], vid)


def occupant_record(row: Mapping[Any, Any], mint: VidMint) -> dict[str, object]:
    """Flat occupant identity for an ``exists`` or move-``dest`` refusal; never carries ``entry_id``."""
    record: dict[str, object] = {
        "kind": row["kind"],
        "version": row["version"],
        "vid": vid_at(mint, row["entry_id"], row["version"]),
    }
    if row["content_hash"] is not None:
        record["content_hash"] = row["content_hash"]
    return record


def occupant_exists(
    path: Path,
    row: Mapping[Any, Any],
    mint: VidMint,
    rights: Rights | None,
    *,
    target: Path | None = None,
) -> ResultError:
    """The ``exists`` of a live occupant at *path*, naming the occupant record only when *rights* admits ``read``."""
    if rights is None or rights.admits(row["path"], row["owner_id"], row["everyone_level"]):
        return classified(ErrorKind.exists, path, target=target, data=occupant_record(row, mint))
    return already_exists(path, target=target)
