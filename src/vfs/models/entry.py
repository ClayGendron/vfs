"""Domain models for the VFS namespace.

The central pair:

- :class:`Entry` — the record of one namespace entity: a file or a directory.
  A pure :class:`pydantic.BaseModel`, never bound to a database session: it
  carries fields, the construction-time validators, and pure-data methods
  (``with_content``, ``to_row``, mount rebasing). Derived per-file
  metadata is not an ``Entry``: chunks, versions, and edges are entry-scoped
  models of their own (:class:`~vfs.models.chunk.Chunk`,
  :class:`~vfs.models.version.Version`, :class:`~vfs.models.edge.Edge`),
  addressed by owning file + discriminator, never by a path. They are minted
  storage-side from staged content (``Chunk.split``, ``Version.create`` —
  each model the single door for its rows); ``Entry`` carries no factories
  for them, because no pipeline caller ever holds an ``Entry`` at minting
  time — the write path holds staged rows, the pack verb holds stored rows.
- :class:`EntryRow` — the frozen, possibly-partial row an operation returns
  about an entry: mirror fields held in type-lockstep with their owning
  model by a drift test (most mirror ``Entry``; ``version`` mirrors
  ``Version.number``). :class:`Change` adds what a changing verb did,
  :class:`GrepHit` the lines ``grep`` matched or their count,
  :class:`SearchHit` the score and the regions ``search`` ranked, and
  :class:`Node` how far a walk went to reach the entry. :class:`EdgeRow`
  is an edge a walk crossed, which mirrors ``Edge``, and
  :class:`EdgeChange` an edge a verb made or removed.

Persistence is a separate artifact entirely. The row definitions — columns,
lengths, indexes, the id backbone — live beside the repository, the only
code that ever holds a ``Session``; a drift test pins every persisted
field to a column. Database identifiers never appear on these models.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Annotated, Any, Final, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    ModelWrapValidatorHandler,
    PrivateAttr,
    ValidationInfo,
    computed_field,
    field_serializer,
    field_validator,
    model_validator,
)

from vfs.authority import Provenance  # noqa: TC001 — Pydantic needs Provenance at runtime
from vfs.models.media import SNIFF_LENGTH, RenderStatus, Source, sniff_mime
from vfs.models.version import BodyMetrics, Version, measure_bytes, measure_text
from vfs.paths import ROOT, ObjectKind, Path, is_reserved_directory, rebase_face_path, unrebase_face_path
from vfs.vid import Vid  # noqa: TC001 — Pydantic needs this at runtime for field resolution

# Stored kinds whose rows carry text content; everything else refuses
# content reads and edits and surfaces no content metrics.
CONTENT_KINDS: Final[frozenset[str]] = frozenset({"file", "chunk", "version"})


def encoded_at_creation(kind: str) -> bool:
    """Whether a row of *kind* is created with nothing awaiting the gram index.

    A directory has no body to index, so nothing of it ever awaits the
    index and it is created ``encoded``; a content row starts pending
    until a publish covers its grams. One rule for every creation site:
    the write, the copy and the provisioned root.
    """
    return kind == "directory"


ContentHash = Annotated[str, "sha-256 hex of the body, 64 lowercase chars"]
"""The SHA-256 of a body, written as 64 lowercase hex characters."""

APPEND_STATES_NO_BIT: Final = "an append keeps the file's executable bit; chmod sets it"
"""Why an append that states ``executable`` is refused: an append is judged at ``add`` on another's
file, so it may not set or clear that file's bit."""


# ---------------------------------------------------------------------------
# The namespace object model
# ---------------------------------------------------------------------------


# Validation-context key: a caller that already measured the body (sha256,
# size, lines) off the event loop hands the result here and vouches for it.
MEASURED_BODY: Final = "measured_body"


def relative_spelling(raw: object) -> str | None:
    """*raw* when it is a relative path a caller spelt as a plain string, else ``None``.

    A plain ``str`` with no leading slash, the empty string included. A
    :class:`~vfs.paths.Path` is absolute wherever it is used, so it is never
    a relative spelling, whatever text it was built from: every ``Path`` starts
    with ``/``, so the ``startswith`` check already answers it.
    """
    if isinstance(raw, str) and not raw.startswith("/"):
        return raw
    return None


class Entry(BaseModel):
    """The full record of one :term:`entry` in the VFS namespace: a file or directory.

    A pure detached value: constructing one runs the validators but never
    touches a database. Both kinds share one row shape — a directory simply
    carries no content — so one model covers them; the genuinely different
    things (chunks, versions, edges) are their own models.

    ``path`` is ``/``-rooted when the model is built: ``Entry(path="x").path``
    is ``/x``. A relative spelling given as a plain string (no leading slash,
    the empty string included; never a :class:`~vfs.paths.Path`) is also kept,
    privately, beside it, for the tool context that receives the
    entry: inside a tool it is read from the tool's working directory, as a
    relative path string is. The kept spelling is no field: it is in no dump
    and no JSON, but it is compared by ``==``, so ``Entry(path="x")`` never
    equals ``Entry(path="/x")``.

    An ``Entry`` is always the whole truth about its object. It exists in two
    ways only: a caller authors one (validators run, recording intent), or the
    repository hydrates one whole from a stored row. There is no partial
    ``Entry`` — partial, query-time views are :class:`EntryRow` rows. Database
    identifiers (the row ``id``, the ``*_id`` references) never appear on it,
    and neither does the per-entry ``version``: like the ids, it is minted and
    guarded inside the persistence layer and reported on observations — a
    caller cannot author one. ``path`` is the model's only identity.

    ``executable`` is the file's executable bit, the one mode bit a file
    stores: ``True`` marks it as meant to be run by naming it. On an entry a
    caller writes, ``None`` states nothing, so the write keeps the bit the
    file holds, and a new file starts without it; ``True`` or ``False`` sets
    or clears it. A directory carries no bit: ``True`` there is refused, and
    ``False`` is dropped to ``None``.

    ``model_fields_set`` semantics, repo-wide: the set records every field
    *assigned* rather than defaulted — and validator assignments count. After
    construction it holds the caller's keys plus everything the validators
    derived (``kind``, ``name``, ``ext``, the content metrics, the timestamps).
    It is a pure record of caller intent only for fields no validator assigns
    (``mime_type``, ``external_id``, ...) — there it still distinguishes an
    explicit ``None`` from an unset default.
    """

    # --- Identity -----------------------------------------------------------

    path: Path
    name: str = ""
    kind: ObjectKind = "file"
    external_id: str | None = None

    # --- Content ------------------------------------------------------------

    content: str | None = None
    data: bytes | None = None
    source: Source = "text"
    render_status: RenderStatus | None = None
    content_hash: ContentHash | None = None
    mime_type: str | None = None
    ext: str | None = None

    # --- Metrics ------------------------------------------------------------

    lines: int = 0
    size_bytes: int = 0

    # --- Mode ---------------------------------------------------------------

    executable: bool | None = None

    # --- Ownership ----------------------------------------------------------

    owner_id: str | None = None

    # --- Timestamps ---------------------------------------------------------

    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None

    # The caller's relative spelling of ``path``, kept for a tool's context; None when absolute.
    _relative_path: str | None = PrivateAttr(default=None)

    # --- Derived relationship paths -----------------------------------------

    @computed_field
    @property
    def parent_dir(self) -> Path:
        """Directory containing this node (every entry has one)."""
        return self.path.parent_dir

    # -----------------------------------------------------------------------
    # Construction and validation
    # -----------------------------------------------------------------------

    @field_validator("content")
    @classmethod
    def _reject_null_bytes(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Reject null bytes in stored text — they are invalid in SQL text columns."""
        if isinstance(value, str) and "\x00" in value:
            msg = f"content contains null bytes (path={info.data.get('path')!r})"
            raise ValueError(msg)
        return value

    @model_validator(mode="wrap")
    @classmethod
    def _keep_relative_spelling(cls, data: Any, handler: ModelWrapValidatorHandler[Entry]) -> Entry:
        """Keep the caller's relative spelling of ``path`` beside the ``/``-rooted path it built."""
        entry = handler(data)
        spelling = relative_spelling(data.get("path")) if isinstance(data, dict) else None
        if spelling is not None:
            entry._relative_path = spelling
        return entry

    @model_validator(mode="before")
    @classmethod
    def _derive_identity(cls, data: Any) -> Any:
        """Derive ``kind`` and ``name`` from the path when the caller omits them.

        Runs before field validation because ``kind`` is required — an absent
        ``kind`` must be filled here or construction fails. This is also the
        only place raw caller intent is readable, so it arbitrates explicitness:
        explicit content is a statement of a content-bearing kind, so it
        overrides a name-lottery inference that would land ``directory`` — and
        an *explicit* ``directory`` alongside explicit content is a
        contradiction that raises rather than destroying either statement.
        Structurally content-free places — the root and the ``/.vfs`` meta
        root — refuse content outright instead of being reclassified.

        Operates on a copy — the caller's mapping is never mutated. Inject
        *only* the identity projections, never a field whose
        caller-explicitness the write path depends on — injected keys count as
        "set" (see the class docstring for the full ``model_fields_set``
        contract).
        """
        if not isinstance(data, dict):
            return data
        raw = data.get("path")
        if not isinstance(raw, str):
            return data
        data = dict(data)
        path = Path(raw)
        data["path"] = path
        kind = data.get("kind")
        content = data.get("content")
        if data.get("data") is not None:
            if content is not None:
                msg = f"content conflicts with data: a body is text or bytes, never both (path={path!r})"
                raise ValueError(msg)
            # A bytes body is a content statement for every gate below.
            content = data["data"]
        if content is not None and path == "/":
            msg = "content conflicts with the root path: '/' carries no content"
            raise ValueError(msg)
        if kind == "directory" and content is not None:
            msg = f"content conflicts with kind='directory': a directory carries no content (path={path!r})"
            raise ValueError(msg)
        # Gate on ``is None``, not truthiness: an explicit "" is a caller value,
        # not an omission — it should reach field validation, not be derived over.
        if kind is None:
            inferred = path.kind
            if content is not None and inferred == "directory":
                # Structural classifications are never the name lottery —
                # content there is a caller error, not a file in disguise.
                if is_reserved_directory(path):
                    msg = f"content conflicts with reserved path {path!r}: it is structurally a directory"
                    raise ValueError(msg)
                data["kind"] = "file"
            else:
                data["kind"] = inferred
        if data.get("name") is None:
            data["name"] = path.name
        return data

    @model_validator(mode="after")
    def _derive_and_measure(self, info: ValidationInfo) -> Entry:
        """Derive ``ext``, enforce content invariants, measure, stamp times.

        Reads the already-canonical ``self.path`` (gated by the ``Path`` field
        type). ``ext`` derives from the path unconditionally, for every kind —
        a directory named ``foo.bar/`` carries ``ext = "bar"`` (POSIX parity),
        and an explicit caller value is normalized away so the stored column
        always agrees with the path-derived read gates.

        The body is measured here unless the validation context carries
        ``MEASURED_BODY``: a :class:`BodyMetrics` a caller computed off the
        event loop for a large body, which is taken as the measurement. Only
        ``model_validate(..., context=...)`` can open that door.
        """
        measured = _measured_body(info)
        if not self.name and self.path != "/":
            msg = f"name must not be empty (path={self.path!r})"
            raise ValueError(msg)

        if self.path == "/" and self.kind != "directory":
            msg = f"the root path is always a directory (kind={self.kind!r})"
            raise ValueError(msg)

        self.ext = self.path.ext

        # Content invariants. The directory null is pure normalization of
        # absence — presence conflicts raise in _derive_identity. A bytes
        # body makes the entry bytes-sourced: its metrics describe the
        # bytes, its text is a rendering storage fills in later, and it
        # starts pending. A bytes-sourced entry hydrated without its body
        # keeps the metrics the row carries.
        if self.kind == "directory":
            if self.executable:
                msg = f"a directory carries no executable bit: whoever may list it may enter it (path={self.path!r})"
                raise ValueError(msg)
            self.content = None
            self.executable = None
        elif self.data is not None:
            self.source = "bytes"
            self.content = None
            self.content_hash, self.size_bytes, self.lines = measured or measure_bytes(self.data)
            self.mime_type = sniff_mime(self.data[:SNIFF_LENGTH], declared=self.mime_type, ext=self.ext)
            if self.render_status is None:
                self.render_status = "pending"
        elif self.source == "text" and self.content is None:
            self.content = ""

        if self.source == "text" and isinstance(self.content, str):
            self.content_hash, self.size_bytes, self.lines = measured or measure_text(self.content)

        now = datetime.now(UTC)
        if self.created_at is None:
            self.created_at = now
        if self.updated_at is None:
            self.updated_at = now

        return self

    # -----------------------------------------------------------------------
    # Projection
    # -----------------------------------------------------------------------

    def to_row(self) -> EntryRow:
        """Project this entry to a frozen :class:`EntryRow`.

        Every Entry-owned mirror is projected, ``content`` included — an Entry
        is the whole truth, so its projection is a complete row, and the mask
        says so: every Entry-owned mirror is populated (a null mirror is a
        true absence on the entry). ``version``, which another model owns,
        stays unpopulated. Rows that should not carry content (listings,
        search hits) are built from column-projected reads, not from entries.
        """
        return EntryRow(
            path=self.path,
            kind=self.kind,
            content=self.content,
            data=self.data,
            source=self.source,
            render_status=self.render_status,
            content_hash=self.content_hash,
            mime_type=self.mime_type,
            size_bytes=self.size_bytes,
            executable=self.executable,
            created_at=self.created_at,
            updated_at=self.updated_at,
            deleted_at=self.deleted_at,
            populated=ENTRY_OWNED_MIRRORS,
        )

    # -----------------------------------------------------------------------
    # Mount rebasing
    # -----------------------------------------------------------------------

    def with_mount(self, mount: str) -> Entry:
        """Copy of this entry re-rooted under *mount* (local → global).

        Delegates to :meth:`Path.with_mount`. Only ``path`` and ``name``
        change — and ``name`` only when the root entry takes the mount's
        leaf. The original is untouched.
        """
        path = self.path.with_mount(mount)
        return self.model_copy(update={"path": path, "name": path.name})

    def without_mount(self, mount: str) -> Entry:
        """Copy of this entry with the *mount* prefix stripped (global → local).

        Boundary-aware and raising, like :meth:`Path.without_mount` — a
        path outside *mount* is a routing bug, not a slice.
        """
        path = self.path.without_mount(mount)
        return self.model_copy(update={"path": path, "name": path.name})

    # -----------------------------------------------------------------------
    # Content replacement
    # -----------------------------------------------------------------------

    def with_content(self, content: str) -> Entry:
        """Copy of this entry with *content* replaced and derived state refreshed.

        Recomputes the content metrics and stamps ``updated_at``. Versioning
        is not this method's job — minting a :class:`Version` belongs to write
        planning. ``model_copy`` bypasses field validation, so the null-byte
        invariant is enforced here.
        """
        if self.kind == "directory":
            msg = f"Cannot set content on a directory: {self.path}"
            raise ValueError(msg)
        if self.source == "bytes":
            msg = f"Cannot set content on a bytes-sourced entry; its text is a rendering: {self.path}"
            raise ValueError(msg)
        if "\x00" in content:
            msg = f"content contains null bytes (path={self.path!r})"
            raise ValueError(msg)
        content_hash, size_bytes, lines = measure_text(content)
        return self.model_copy(
            update={
                "content": content,
                "content_hash": content_hash,
                "size_bytes": size_bytes,
                "lines": lines,
                "updated_at": datetime.now(UTC),
            },
        )


# ---------------------------------------------------------------------------
# Row — what every row of an answer holds
# ---------------------------------------------------------------------------


class Row(BaseModel):
    """One frozen row of an answer of rows: a path, and how the row crosses a mount.

    Every row an answer holds is a subclass. An answer keys its rows by
    ``path``, moves them across a mount boundary with the rebase pair,
    joins two rows of one path with :meth:`fused_with`, and sends them
    without their bytes with :meth:`without_bytes`. A row that holds
    nothing but its path is left whole by each of the four.
    """

    model_config = ConfigDict(frozen=True)

    path: Path

    def with_mount(self, mount: str) -> Self:
        """Frozen copy re-rooted under *mount*, mapping seam ``/.vfs/trash`` paths to face ``/trash`` addresses."""
        return self.model_copy(update={"path": rebase_face_path(self.path, Path(mount))})

    def without_mount(self, mount: str) -> Self:
        """Frozen copy with *mount* stripped, mapping face ``/trash`` addresses back to seam ``/.vfs/trash`` paths."""
        return self.model_copy(update={"path": unrebase_face_path(self.path, Path(mount))})

    def fused_with(self, other: Self) -> Self:
        """This row joined with *other*, a row of the same path: the left row wins whole."""
        return self

    def without_bytes(self) -> Self:
        """A copy that carries no bytes; a row that holds none is returned as it is."""
        return self


# ---------------------------------------------------------------------------
# The rows of an entry — what an operation returned about it
# ---------------------------------------------------------------------------


class GrepLine(BaseModel):
    """One line ``grep`` matched, with the lines of context around it.

    ``number`` is the matching line, 1-indexed. ``start`` and ``end`` are
    the 1-indexed bounds of the line with its context, and ``content`` is
    the text of those lines, so rendering a line never requires fetching
    the file. The lines of one entry never overlap and each holds one
    matching line: a line's context starts after the line before it and
    stops before the next matching line, so a line two windows share
    appears once.
    """

    model_config = ConfigDict(frozen=True)

    number: int
    start: int
    end: int
    content: str


class SearchRegion(BaseModel):
    """One ranked region of an entry ``search`` found: a chunk of it, or the whole body.

    Files are not indexed directly; chunks are. ``start`` and ``end`` are
    the region's 1-indexed line bounds and ``score`` is its own relevance
    on the scale of its entry's score; a ``null`` score from a wire reads
    as not-a-number. No region shows more than its entry. The best one
    may show less: an entry can earn its score by its words in one chunk
    and by its meaning in another, and a mount's signals and a fusion by
    rank raise the entry and not its chunks. ``content`` is a chunk's own
    text, and is ``None`` for a region that is the whole body, since a
    file is not a chunk.

    A file written since its storage's last index pass is cut into chunks
    again for the answer, by lines of prose alone. The pass may cut it by
    the grammar of its language, so its bounds may then differ.

    ``preview`` is the query-biased excerpt of the region — a few lines,
    query terms bolded in Markdown, hard-capped — with its own absolute
    1-indexed bounds ``preview_start`` / ``preview_end``, a sub-range of
    ``start..end``. Two fields, two contracts: ``content`` stays the raw
    region text a caller slices by line number. The three preview fields
    travel together.
    """

    model_config = ConfigDict(frozen=True)

    start: int
    end: int
    score: float
    content: str | None = None
    preview: str | None = None
    preview_start: int | None = None
    preview_end: int | None = None

    @field_validator("score", mode="before")
    @classmethod
    def _null_is_not_a_number(cls, value: Any) -> Any:
        """JSON carries no non-finite number and sends ``null`` in its place, which reads back as not-a-number."""
        return math.nan if value is None else value

    @model_validator(mode="after")
    def _preview_travels_with_its_bounds(self) -> SearchRegion:
        fields = (self.preview, self.preview_start, self.preview_end)
        if any(field is None for field in fields) and any(field is not None for field in fields):
            msg = "preview and its bounds must be set together"
            raise ValueError(msg)
        if (
            self.preview_start is not None
            and self.preview_end is not None
            and not (self.start <= self.preview_start <= self.preview_end <= self.end)
        ):
            msg = f"preview bounds {self.preview_start}..{self.preview_end} fall outside {self.start}..{self.end}"
            raise ValueError(msg)
        return self


class EntryRow(Row):
    """One frozen row of an entry: its path and the stored facts a call fetched.

    The row ``read``, ``stat``, ``ls``, ``tree`` and ``glob`` answer with,
    and the row every other row of an entry is built on. Operations build
    rows; callers never do. **A null field means "not populated by this
    call" — never "absent on the entry."** Mirror fields project persisted
    fields and are held in type-lockstep with their owning model by a drift
    test — most mirror :class:`Entry`; ``version`` mirrors
    :class:`~vfs.models.version.Version`'s ``number`` (one per-entry
    sequence: a stat's ``version`` is the entry's current value, a version
    row's is its label). ``vid`` sits beside ``version``: twenty characters
    a storage mints from the entry and the version the row reports, which
    name that entry at that version and nothing else. It is filled wherever
    ``version`` is, shares its mask, is stored nowhere, and is compared and
    never taken apart. ``range_start`` and ``range_length`` are the byte
    interval a ranged read served, in bytes of the served body's UTF-8 or
    raw form, and are never persisted. ``range_verified`` sits beside them:
    ``True`` when a whole-source hash comparison matched for the version
    supplying the slice, ``False`` when no whole-source hash match backs
    the slice (a proper partial engine slice, a bytes rendering, a storage
    without ``read_check``, or a salvaged fault), and absent when unsliced
    or when no body was delivered. ``executable`` mirrors the entry's
    executable bit; a directory's row, like its ``size_bytes``, carries
    none. ``can_read`` and ``can_write`` are the one fact on a row that
    depends on who asked: whether a ``read`` and an overwrite of a file by
    the caller would pass, and for a directory whether it may be listed and
    whether a fresh name may be created directly beneath it. They are stored
    nowhere, and only ``stat`` and ``ls`` fill them, when ``columns`` names
    them. ``name`` / ``ext`` / ``parent_dir`` need no mirrors: ``path`` is
    a :class:`Path`, so they come free (``row.path.name``).

    ``populated`` is the explicit field mask: the names this call actually
    fetched or supplied. It is what distinguishes "fetched, and null" from
    "not fetched" — consumers assert and narrow by the mask, never by
    null-checking values. Backends stamp it from the requested columns;
    when a constructor omits it, it defaults to the non-None supplied
    fields. The mask itself is not a column: it never renders and cannot
    be projected.

    A row holds no fact about what a verb found or did. A change adds its
    ``status`` (:class:`Change`), a hit adds what was found in it
    (:class:`GrepHit`, :class:`SearchHit`), and a node adds its depth
    (:class:`Node`).
    """

    # Bytes cross the wire as base64 both ways; utf8 would garble a body.
    model_config = ConfigDict(frozen=True, ser_json_bytes="base64", val_json_bytes="base64")

    # --- Model mirrors -------------------------------------------------------

    path: Path
    kind: ObjectKind | None = None
    content: str | None = None
    data: bytes | None = None
    source: Source | None = None
    render_status: RenderStatus | None = None
    content_hash: ContentHash | None = None
    mime_type: str | None = None
    size_bytes: int | None = None
    executable: bool | None = None
    version: int | None = None
    vid: Vid | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    deleted_at: datetime | None = None

    # --- What a ranged read served --------------------------------------------

    range_start: int | None = None
    range_length: int | None = None
    range_verified: bool | None = None

    # --- What the caller may do with it ----------------------------------------

    can_read: bool | None = None
    can_write: bool | None = None

    # --- Populated-field mask ------------------------------------------------

    populated: frozenset[str] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def _shape_row(cls, data: Any) -> Any:
        """Enforce the content-metrics invariant, then default the unstamped mask.

        Content metrics belong only to content-bearing kinds: a storage
        NOT NULL default or a whole-row fetch must never read as a real
        directory size, so a known non-content kind nulls ``size_bytes``
        here — the model, not backend discipline, owns the rule. An
        unfetched (``None``) kind is left alone. The mask then defaults
        to the non-None supplied fields when the caller didn't stamp it,
        so a stamped mask still reports the nulled metric as
        fetched-and-null.
        """
        if not isinstance(data, dict):
            return data
        data = dict(data)
        kind = data.get("kind")
        if kind is not None and kind not in CONTENT_KINDS:
            data["size_bytes"] = None
            data["executable"] = None
        if "populated" not in data:
            data["populated"] = frozenset(k for k, v in data.items() if v is not None and k in cls.model_fields)
        return data

    @field_serializer("populated", when_used="json")
    def _mask_in_order(self, mask: frozenset[str]) -> list[str]:
        """Print the mask sorted: a set has no order, and an answer and its replay must read the same."""
        return sorted(mask)

    # -----------------------------------------------------------------------
    # Joining two rows of one path, and leaving the bytes behind
    # -----------------------------------------------------------------------

    def fused_with(self, other: Self) -> Self:
        """Mask-driven fill: this row wins every field it fetched; *other*
        fills only fields absent from this row's mask; masks union.

        Presence is the ``populated`` mask, never value-nullness — a left
        field fetched-and-null is a fact and is never overwritten (the
        statx/NFS discipline; a null check would be the 9P wstat sentinel
        conflation the mask exists to kill). Filled list fields are copied
        so frozen rows never share a mutable list across answers.

        When either operand is sliced (carries a range bound in its mask),
        the first sliced operand's body and range fields
        (``content``, ``data``, ``range_start``, ``range_length``,
        ``range_verified``) are kept together as one atomic group — both
        their values and their mask membership come from that operand alone —
        so a whole body and a slice's bounds never mix on one row.

        ``version`` is the row's snapshot coordinate, not fillable state:
        when both sides carry differing versions the merged row stamps
        ``version=None`` (still masked) — a composite of two snapshots
        claims no single one, and a version-guarded consumer must re-stat.
        Same-version and one-sided merges keep the value, so the rule is
        agree-or-null: associative, commutative, idempotent. ``vid`` rides
        with it: a vid both sides agree on is kept, and either one's
        disagreement nulls both, since one path at one version under two
        vids is two entries and the version names neither.
        """
        self_sliced = _is_sliced(self)
        other_sliced = _is_sliced(other)
        updates: dict[str, Any] = {}
        if not self_sliced and not other_sliced:
            for name in type(self).model_fields:
                if name == "populated" or name in self.populated or name not in other.populated:
                    continue
                value = getattr(other, name)
                updates[name] = list(value) if isinstance(value, list) else value
            mask = self.populated | other.populated
        else:
            keeper = self if self_sliced else other
            for name in type(self).model_fields:
                if name == "populated":
                    continue
                if name in _SLICE_BODY_FIELDS:
                    value = getattr(keeper, name) if name in keeper.populated else None
                    if value != getattr(self, name):
                        updates[name] = list(value) if isinstance(value, list) else value
                    continue
                if name in self.populated or name not in other.populated:
                    continue
                value = getattr(other, name)
                updates[name] = list(value) if isinstance(value, list) else value
            mask = ((self.populated | other.populated) - _SLICE_BODY_FIELDS) | (keeper.populated & _SLICE_BODY_FIELDS)
        # Two vids of one path at one version are two entries, so either disagreement nulls both.
        both = {"version", "vid"} & self.populated & other.populated
        if any(getattr(self, name) != getattr(other, name) for name in both):
            updates |= dict.fromkeys({"version", "vid"} & (self.populated | other.populated), None)
        if mask != self.populated:
            updates["populated"] = mask
        return self.model_copy(update=updates) if updates else self

    def without_bytes(self) -> Self:
        """A copy with no bytes and no mask naming ``data``; this row when it has neither.

        Dropping ``data`` from a sliced row that carries no ``content`` also
        clears its range fields so a bodiless ghost slice never remains.
        """
        if self.data is None and "data" not in self.populated:
            return self
        updates: dict[str, Any] = {"data": None, "populated": self.populated - {"data"}}
        if self.content is None and (
            self.populated & _RANGE_META_FIELDS
            or self.range_start is not None
            or self.range_length is not None
            or self.range_verified is not None
        ):
            updates |= {
                "range_start": None,
                "range_length": None,
                "range_verified": None,
                "populated": self.populated - {"data"} - _RANGE_META_FIELDS,
            }
        return self.model_copy(update=updates)


ChangeStatus = Literal["created", "updated", "unchanged", "deleted", "destroyed"]
"""What a changing verb did to an entry; ``deleted`` can be restored and ``destroyed`` cannot."""


class Change(EntryRow):
    """One entry a changing verb acted on: an entry row with what was done to it.

    The row ``write``, ``edit``, ``chmod``, ``delete``, ``restore``,
    ``destroy``, ``accept_body``, ``mkdir``, ``move`` and ``copy`` answer
    with. ``status`` says what the verb did: ``created``, ``updated``,
    ``unchanged``, ``deleted`` for a row a restore can bring back, and
    ``destroyed`` for one removed for good. It rides the mask like any
    other field, so two changes of one path joined in a merge keep the
    first one's status.
    """

    status: ChangeStatus | None = None


class VersionRow(EntryRow):
    """One body version of a file: its identity, writer attribution, edit timestamp and text diff size.

    The row ``versions`` answers with. ``version`` is the body-start
    revision label, ``created_at`` is when that version was written,
    ``actor`` / ``subjects`` / ``provenance`` / ``source_identity`` /
    ``grant_revision`` record who wrote it, and ``lines_added`` /
    ``lines_removed`` carry text diff counts (``None`` for binary files,
    source switches, or text replacements above the diff ceiling).
    """

    actor: str | None = None
    subjects: tuple[str, ...] = ()
    provenance: Provenance | None = None
    source_identity: str | None = None
    grant_revision: int | None = None
    lines_added: int | None = None
    lines_removed: int | None = None
    accepted_as_version: int | None = None


class GrepHit(EntryRow):
    """One entry ``grep`` matched: an entry row with the lines it found, or their count.

    The row ``grep`` answers with. In the mode ``lines`` a hit holds
    ``lines``, one :class:`GrepLine` per matching line; in the mode
    ``count`` it holds ``count``, how many lines matched, up to the cap
    the call gave; in the mode ``files`` it holds neither, since the
    row's being there is the answer. A count is a count and never a
    score: a hit has no ``score``.
    """

    lines: tuple[GrepLine, ...] | None = None
    count: int | None = None


class SearchHit(EntryRow):
    """One entry ``search`` ranked: an entry row with its score and the regions that earned it.

    The row ``search`` answers with. ``score`` is the entry's relevance to
    the query, higher is better, on the scale of the one answer it came
    in; ``regions`` are its best regions, best first, each a
    :class:`SearchRegion` with a preview. A file carries every region
    that ranks among the best of the whole answer, so one file may carry
    many. A hit has no ``lines``: what ``grep`` finds in an entry is a
    line, and what ``search`` finds is a region.

    ``region_count`` is how many of the entry's chunks were ranked, of
    which ``regions`` holds the best. It is higher than their number when
    some were left out. It counts the chunks within the depth the search
    ranked, not every chunk that matches the query. An entry that answers
    as one whole body counts 1, and ``None`` means that whatever made the
    hit did not say.

    A score that is not a finite number crosses a wire as
    ``null``, since JSON has no word for it, and reads back as
    not-a-number, so the hit keeps its place in the answer.
    """

    score: float
    regions: tuple[SearchRegion, ...] = ()
    region_count: int | None = None

    @field_validator("score", mode="before")
    @classmethod
    def _null_is_not_a_number(cls, value: Any) -> Any:
        """A ``null`` score, which is how JSON sends a non-finite one, reads back as not-a-number."""
        return math.nan if value is None else value


class Node(EntryRow):
    """One entry a walk reached, with how far the walk went to reach it.

    A node of the :class:`~vfs.results.Graph` that ``traverse`` answers
    with. ``depth`` is the hops from the nearest start, and ``0`` for a
    start. The entry's own facts are the entry row's, under its mask.
    """

    depth: int


class EdgeRow(Row):
    """One edge, named by its source, its type and its target.

    An edge of the :class:`~vfs.results.Graph` that ``traverse`` answers
    with, and the base of an :class:`EdgeChange`. ``weight`` and
    ``distance`` are the edge's measures. ``path`` is the ``source``, so
    edges key, count and hand on by the entry each one leaves. A row
    built with a ``path`` that is not its ``source`` is refused.
    """

    # Never read: a row built without a path takes its source's, and one with another path is refused.
    path: Path = ROOT
    source: Path
    type: str
    target: Path
    weight: float | None = None
    distance: float | None = None

    @model_validator(mode="before")
    @classmethod
    def _addressed_by_its_source(cls, data: Any) -> Any:
        """Fill ``path`` from ``source`` when the row is built without one."""
        if isinstance(data, dict) and "path" not in data and "source" in data:
            return {**data, "path": data["source"]}
        return data

    @model_validator(mode="after")
    def _path_is_the_source(self) -> Self:
        if self.path != self.source:
            msg = f"an edge is addressed by its source: path {self.path} is not source {self.source}"
            raise ValueError(msg)
        return self

    def with_mount(self, mount: str) -> Self:
        """Frozen copy with the source, the target and the path re-rooted under *mount*."""
        source = self.source.with_mount(mount)
        return self.model_copy(update={"path": source, "source": source, "target": self.target.with_mount(mount)})

    def without_mount(self, mount: str) -> Self:
        """Frozen copy with the *mount* prefix stripped from the source, the target and the path."""
        source = self.source.without_mount(mount)
        return self.model_copy(update={"path": source, "source": source, "target": self.target.without_mount(mount)})


class EdgeChange(EdgeRow):
    """One edge ``mkedge`` or ``rmedge`` acted on, addressed by its source.

    The edge is an :class:`EdgeRow`'s, with its measures as the call left
    them. ``status`` is ``created``, ``updated`` for an edge whose
    measures the call replaced, or ``deleted``.
    """

    status: Literal["created", "updated", "deleted"]


CALLER_FIELDS: Final[frozenset[str]] = frozenset({"can_read", "can_write"})
"""What the caller may do with a row: stored nowhere, filled by ``stat`` and ``ls`` when a projection names them."""

_RANGE_BOUND_FIELDS: Final[frozenset[str]] = frozenset({"range_start", "range_length"})
_RANGE_META_FIELDS: Final[frozenset[str]] = _RANGE_BOUND_FIELDS | {"range_verified"}
_SLICE_BODY_FIELDS: Final[frozenset[str]] = frozenset({"content", "data"}) | _RANGE_META_FIELDS

# Mirror/query partition of an entry row's fields. The drift test pins every
# mirror to its owning model's field type; query fields exist on no model.
ENTRY_ROW_QUERY_FIELDS: Final[frozenset[str]] = frozenset(
    {"vid", "range_start", "range_length", "range_verified", "populated"} | CALLER_FIELDS
)
ENTRY_ROW_MIRROR_FIELDS: Final[frozenset[str]] = frozenset(EntryRow.model_fields) - ENTRY_ROW_QUERY_FIELDS

# Which model owns each mirror, and under what field name there. The drift
# test resolves every mirror through this map; ``Entry`` owns the rest.
_NON_ENTRY_MIRROR_OWNERS: Final[dict[str, tuple[type[BaseModel], str]]] = {"version": (Version, "number")}
ENTRY_ROW_MIRROR_OWNERS: Final[dict[str, tuple[type[BaseModel], str]]] = {
    field: _NON_ENTRY_MIRROR_OWNERS.get(field, (Entry, field)) for field in sorted(ENTRY_ROW_MIRROR_FIELDS)
}
ENTRY_OWNED_MIRRORS: Final[frozenset[str]] = frozenset(
    field for field, (owner, _) in ENTRY_ROW_MIRROR_OWNERS.items() if owner is Entry
)

# The field of ``Version`` each version-only field of ``VersionRow`` mirrors.
VERSION_ROW_MIRROR_OWNERS: Final[dict[str, str]] = {
    "actor": "actor",
    "subjects": "subjects",
    "provenance": "provenance",
    "source_identity": "source_identity",
    "grant_revision": "grant_revision",
    "lines_added": "lines_added",
    "lines_removed": "lines_removed",
    "accepted_as_version": "accepted_as_version",
}

# The field of ``Edge`` each field of an edge row mirrors; ``path`` is the source again and mirrors none.
EDGE_ROW_MIRROR_OWNERS: Final[dict[str, str]] = {
    "source": "source",
    "type": "edge_type",
    "target": "target",
    "weight": "weight",
    "distance": "distance",
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _is_sliced(row: EntryRow) -> bool:
    """Whether *row* carries at least one populated, non-null range bound."""
    return any(name in row.populated and getattr(row, name) is not None for name in _RANGE_BOUND_FIELDS)


def _measured_body(info: ValidationInfo) -> BodyMetrics | None:
    """The pre-measured body a caller vouched for through the validation context, if any."""
    context = info.context
    if not context:
        return None
    measured = context.get(MEASURED_BODY)
    return measured if isinstance(measured, BodyMetrics) else None
