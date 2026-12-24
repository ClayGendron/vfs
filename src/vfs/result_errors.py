"""The error vocabulary and the one structured error — what went wrong, on the wire.

The kind vocabulary (:class:`ErrorKind`), the severity trust tiers
(:class:`Severity`), the normative per-kind contract table
(:data:`KIND_CONTRACTS` — phrase, retry class, agent hint, ``path``
referent), the error value itself (:class:`ResultError`) and its one
construction (:func:`classified`) live here, beneath identity and the
models, so the authority can return a classified refusal without reaching
up into the result envelope. The table owns every word a ``vfs.*`` error
carries: :func:`classified` composes ``message`` from the phrase, the
renderer appends the hint and retry directive, and no producer writes
prose. :func:`kind_family` is the normative dispatch rule for the
hierarchical vocabulary. ``vfs.results`` re-exports every name here as the
very same object.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from pydantic import BaseModel, ConfigDict, field_validator

from vfs.paths import (
    Path,
    rebase_face_overflows,
    rebase_face_path,
    rebase_overflows,
    resolve_path,
    unrebase_face_path,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

# The data keys a tombstoned row's refusal carries, so a caller knows ``restore`` applies;
# the third names the root that restores a tree when the refusal is aimed inside it.
TRASHED_KEY: Final = "vfs.trashed"
DELETED_AT_KEY: Final = "vfs.deleted_at"
TRASH_ROOT_KEY: Final = "vfs.trash_root"
TRASH_PATH_KEY: Final = "vfs.trash_path"
# The data key carrying the second entry on a multi-entry refusal, rebased beside ``path``.
TARGET_KEY: Final = "vfs.target"
# The data key a failure classified from a database engine's error carries: the engine's own code, never its text.
ENGINE_ERROR_KEY: Final = "vfs.engine_error"

# ---------------------------------------------------------------------------
# Kind vocabulary
# ---------------------------------------------------------------------------


class ErrorKind(StrEnum):
    """Typed vocabulary for what went wrong — stable on the wire.

    Values are dotted, namespaced strings mapping onto POSIX errno /
    Plan 9 / JSON-RPC families. The vocabulary is **hierarchical**:
    consumers dispatch by longest known dotted prefix (:func:`kind_family`),
    so an unknown child kind from a newer peer (``vfs.unavailable.dns``)
    degrades to its known parent (``vfs.unavailable``) before falling to
    base handling. A kind with no known prefix is preserved as its raw
    string by ``ResultError`` (see ``vfs.results``) and handled at the
    broadest tier — the boundary adapter raises it as base ``VFSError``,
    never a narrower class that would misstate an unknown failure.

    **Namespace partition** (pinned before any independent peer ships):
    ``vfs.*`` is reserved for this core vocabulary; backend- or
    mount-minted kinds must use ``x.<vendor>.*``. Shipped values are never
    renamed or reused — a retired value becomes a permanent inbound alias
    in ``_KIND_ALIASES`` (``vfs.backend_unavailable`` is the first).

    **Producer exclusivity:** only capability gates emit ``unsupported``;
    ``unrecognized`` is emitted by dispatch for a verb name, and by the
    shell's host for a command name it knows and never runs.

    ``unavailable.in_doubt`` answers a change whose commit did not report
    an outcome: it is wholly present or wholly absent, and the caller
    reads state before sending the call again. A producer whose answer has
    a kind of its own, and whose change may already have landed, says so
    with the data key ``in_doubt: true`` on that answer.

    **Per-kind ``data`` records** (absence means "not known", never a
    default): ``busy`` / ``unavailable.*`` / ``timeout`` may carry
    ``retry_after_ms``; ``conflict`` may carry ``version`` and ``vid``
    (the version and the vid of the row there now, which a caller that
    already holds that state may go on from; any other reads it first);
    ``exists`` over a committed live occupant carries the occupant record
    (``kind``, ``version``, ``vid``, and ``content_hash`` when present;
    never ``entry_id``) only when the caller holds ``read`` on that row,
    and is bare otherwise; ``not_found`` from a missed ``move`` whose
    destination holds a live row readable at ``read`` carries
    ``vfs.target`` and ``dest`` (the same occupant record); ``invalid``
    from a missed ``edit`` carries ``new_present: true`` when the
    normalized replacement text is already present in the text that edit saw;
    ``unavailable.integrity`` carries ``reason`` (``mismatch``, ``missing``
    or ``unhashed``), ``expected_hash`` (the recorded hash), ``actual_hash``
    (the hash of the body as stored), ``body`` (the field that failed,
    ``content`` or ``data``), ``version`` and ``vid``, and never a byte of
    the body.
    ``invalid.syntax`` carries ``line``, ``column`` and ``offset`` (the
    place: line from 1, column in bytes from 1, offset in bytes from 0),
    ``expected`` (what the parser wanted there), ``incomplete`` (whether
    the line's text ran out with a construct open), ``text`` (the source
    line around the place) and ``caret`` (the place's index in ``text``).
    ``replayed`` carries ``first_at`` and ``expires_at``, UTC ISO 8601
    text: when the answer was kept, and when it stops being kept.
    ``permission_denied.policy`` carries ``policy`` (the refusing
    policy's name), ``failed`` (``raised``, ``returned`` or ``timeout``,
    when a policy failed rather than returning a denial), and ``paths``
    (the count of paths in the refused step, when more than one).
    A failure of any kind classified from a database engine's error may
    carry ``vfs.engine_error``: ``dialect``, then whichever of
    ``sqlstate``, ``code`` and ``name`` the driver reports, and never
    the driver's message.
    A ``conflict`` is retryable only where the caller required no
    vid, since only then is the same call judged afresh. Envelope machinery writes only
    ``vfs.``-prefixed keys into ``data`` (``vfs.overflow``, ``vfs.rollup``,
    ``vfs.quarantine``, ``vfs.claim``), a key declared in this module is
    prefixed whoever writes it, and a free-form producer key is not.

    Each kind's retry class, agent-facing hint, and ``path`` referent live
    in :data:`KIND_CONTRACTS` — a normative contract table, not wire data.
    """

    # namespace / object existence
    not_found = "vfs.not_found"  # ENOENT: the entry, or an ancestor on its path, does not exist
    exists = "vfs.exists"  # EEXIST: the site is occupied and this verb never replaces an occupant
    wrong_kind = "vfs.wrong_kind"  # ENOTDIR / EISDIR: the entry exists but its kind rejects the verb
    not_empty = "vfs.not_empty"  # ENOTEMPTY: the directory has live children and the verb does not cascade

    # authorization
    unauthenticated = "vfs.unauthenticated"  # 401: the target's posture needs a named authority; who are you
    permission_denied = "vfs.permission_denied"  # EACCES / EPERM / 403: the caller is known and may not
    policy_denied = "vfs.permission_denied.policy"  # 403: a host @policy refused or failed closed on this step
    read_only = "vfs.read_only"  # EROFS: the mount or prefix is read-only, whoever the caller is

    # capability / method discovery
    unsupported = "vfs.unsupported"  # ENOSYS / ENOTSUP: the storage does not declare the verb
    unrecognized = "vfs.unrecognized"  # JSON-RPC METHOD_NOT_FOUND: the verb name is not in the vocabulary

    # request validity
    invalid = "vfs.invalid"  # EINVAL / ENAMETOOLONG: the caller's input is wrong and the caller can fix it
    unindexable_pattern = "vfs.invalid.unindexable_pattern"  # EINVAL: no gram predicate; the scan tier overrides
    syntax = "vfs.invalid.syntax"  # EINVAL: a shell line does not parse; data says where and what was expected
    unaddressable = "vfs.unaddressable"  # ENAMETOOLONG: a real row exceeds MAX_PATH_LENGTH through this mount

    # concurrency / preconditions
    conflict = "vfs.conflict"  # ESTALE: the precondition is stale; read the entry again, then retry
    changed = "vfs.conflict.changed"  # ESTALE: the file is not the version its session was shown; read it again
    busy = "vfs.busy"  # EBUSY: a live mount point that a verb may not change; remove the mount first
    cross_mount = "vfs.cross_mount"  # EXDEV: the verb's endpoints resolve to different mounts
    budget_exhausted = "vfs.budget_exhausted"  # ELOOP: the hop or TTL budget is spent; not retryable
    truncated = "vfs.budget_exhausted.truncated"  # ELOOP: a runtime budget cut the result; refine, do not retry
    authority_budget = "vfs.budget_exhausted.authority"  # ELOOP: an oversize subject set or group nesting

    # runtime liveness
    unavailable = "vfs.unavailable"  # EIO / ECONNREFUSED / ENOSPC: a resource failed; retry shortly
    backend_unavailable = "vfs.unavailable.backend"  # ENOTCONN / ESHUTDOWN: the mount's transport is down
    schema_mismatch = "vfs.unavailable.schema"  # EIO: the database was provisioned by an incompatible schema
    integrity = "vfs.unavailable.integrity"  # EIO: a stored body fails its recorded hash; overwrite it, do not retry
    program_unavailable = "vfs.unavailable.program"  # EIO: a program's files are not on this host; do not retry
    in_doubt = "vfs.unavailable.in_doubt"  # EIO: the commit did not answer; the change may or may not have landed
    timeout = "vfs.timeout"  # ETIMEDOUT: the deadline passed before the work finished
    cancelled = "vfs.cancelled"  # ECANCELED / EINTR: the work was cancelled or interrupted
    internal = "vfs.internal"  # JSON-RPC INTERNAL_ERROR: vfs itself broke; report it

    # replay
    replayed = "vfs.replayed"  # info: the answer kept for this call's key, given back; nothing ran again


# Permanent inbound tombstones: shipped kind strings that were re-parented.
# Never delete an entry; never reuse a retired string for a new meaning.
_KIND_ALIASES: dict[str, str] = {
    "vfs.backend_unavailable": "vfs.unavailable.backend",
}

_KIND_VALUES = frozenset(kind.value for kind in ErrorKind)


class Severity(StrEnum):
    """Trust contract per tier, carried on every ``ResultError``.

    - ``error``: something the caller asked for failed; fails the envelope.
    - ``warning``: loss or caveat on record — rows present are trustworthy
      and ``success`` is unaffected.
    - ``info``: advisory (capability skips, rollups); never a failure.

    An unknown or absent severity **reads as error** — the unknown is never
    silently downgraded (``is_fatal`` treats it as fatal).
    """

    error = "error"
    warning = "warning"
    info = "info"


class RetryClass(StrEnum):
    """What a retry of the same request can achieve — derived, never wired.

    ``never``: no retry of this request can succeed as-is. ``transient``:
    retry after a delay may succeed (honor ``retry_after_ms`` when
    present). ``refresh``: re-read state first, then retry with current
    preconditions (e.g. the ``version`` in ``data``).
    """

    never = "never"
    transient = "transient"
    refresh = "refresh"


class KindContract(NamedTuple):
    """Normative per-kind contract: the phrase, retry class, agent hint, ``path`` referent.

    ``phrase`` is the message every error of the kind carries — composed
    by the envelope's constructor, never written at a producer site. It
    names no locus: the renderer attaches ``path`` and the second entry
    after every rebase has run, so a phrase can never carry the wrong
    coordinates.
    """

    phrase: str
    retry_class: RetryClass
    hint: str
    path_means: str


# The contract table is normative and versioned with the vocabulary — it
# lives in code, not on the wire, so a wrong word is fixable everywhere.
KIND_CONTRACTS: dict[ErrorKind, KindContract] = {
    ErrorKind.not_found: KindContract(
        "Not found",
        RetryClass.never,
        "Check the path with ls or glob, or create the entry first.",
        "the entry that does not exist",
    ),
    ErrorKind.exists: KindContract(
        "Already exists",
        RetryClass.never,
        "Use a different path or remove the existing entry first.",
        "the entry that already exists",
    ),
    ErrorKind.wrong_kind: KindContract(
        "Wrong kind",
        RetryClass.never,
        "Check the entry's kind with stat and use a verb that applies to it.",
        "the entry whose kind rejects the verb",
    ),
    ErrorKind.not_empty: KindContract(
        "Directory not empty",
        RetryClass.never,
        "Empty the directory before removing it.",
        "the non-empty directory",
    ),
    ErrorKind.unauthenticated: KindContract(
        "Unauthenticated",
        RetryClass.never,
        "This mount's posture needs a name: pass an authority, or configure a default.",
        "None — source carries the locus",
    ),
    ErrorKind.permission_denied: KindContract(
        "Permission denied",
        RetryClass.never,
        "Target a path this caller may access, or request access.",
        "the entry access was denied to",
    ),
    ErrorKind.policy_denied: KindContract(
        "Refused by a policy",
        RetryClass.never,
        "A rule of this file system refused this step, so nothing was changed. "
        "Do not retry it or make the change another way.",
        "the one path the refused step names; None when it names several, because the policy judged the step whole",
    ),
    ErrorKind.read_only: KindContract(
        "Read-only",
        RetryClass.never,
        "Target a writable mount; this one is read-only.",
        "the entry on the read-only mount",
    ),
    ErrorKind.unsupported: KindContract(
        "Unsupported",
        RetryClass.never,
        "This mount does not support the verb; target a mount that does.",
        "the mount's path (capability failures anchor to the mount)",
    ),
    ErrorKind.unrecognized: KindContract(
        "Unrecognized verb",
        RetryClass.never,
        "Check the verb name against this server's advertised tools.",
        "None — source carries the locus",
    ),
    ErrorKind.invalid: KindContract(
        "Invalid",
        RetryClass.never,
        "Fix the flagged parameter and retry.",
        "the entry the invalid input named, when one is implicated",
    ),
    ErrorKind.unindexable_pattern: KindContract(
        "Unindexable pattern",
        RetryClass.never,
        "Include a literal of 3+ characters in the pattern, or request the scan tier (`allow_scan`).",
        "None — source carries the locus",
    ),
    ErrorKind.syntax: KindContract(
        "Does not parse",
        RetryClass.never,
        "Fix the line where the caret points; the parser names what it expected there.",
        "None — data carries line, column and offset",
    ),
    ErrorKind.unaddressable: KindContract(
        "Unaddressable",
        RetryClass.never,
        "Access the entry through a shallower mount; its global path exceeds the limit here.",
        "None — reconstruct the locus as source + data['vfs.overflow']['local_path']",
    ),
    ErrorKind.conflict: KindContract(
        "Conflict",
        RetryClass.refresh,
        "Read the entry again, then retry.",
        "the entry whose state is not the one the call expected",
    ),
    ErrorKind.changed: KindContract(
        "Changed since it was read",
        RetryClass.refresh,
        "This file changed after it was last read in this conversation, so nothing was changed. "
        "Read it again, then make the change.",
        "the file that is no longer the version the session holds",
    ),
    ErrorKind.busy: KindContract(
        "Busy",
        RetryClass.transient,
        "Remove the mount first, then retry.",
        "the live mount point that a verb may not change",
    ),
    ErrorKind.cross_mount: KindContract(
        "Crosses a mount boundary",
        RetryClass.never,
        "Only a file copy crosses a mount boundary, as a read and a write that are not one atomic step.",
        "the entry on the far side of the mount boundary",
    ),
    ErrorKind.budget_exhausted: KindContract(
        "Budget exhausted",
        RetryClass.never,
        "Raise the hop budget or shorten the mount chain; a retry will exhaust it again.",
        "None — source carries the locus",
    ),
    ErrorKind.truncated: KindContract(
        "Truncated",
        RetryClass.never,
        "Narrow the pattern, add filters, or scope the call; the result was cut at a runtime budget.",
        "None — source carries the locus",
    ),
    ErrorKind.authority_budget: KindContract(
        "Authority budget exceeded",
        RetryClass.never,
        "Act for fewer subjects at once, or flatten the group nesting; a retry will exceed the bound again.",
        "None — source carries the locus",
    ),
    ErrorKind.unavailable: KindContract(
        "Unavailable",
        RetryClass.transient,
        "Retry shortly; the resource is temporarily unavailable.",
        "the implicated entry, when one is known; otherwise None with source as locus",
    ),
    ErrorKind.backend_unavailable: KindContract(
        "Backend unavailable",
        RetryClass.transient,
        "Check the mount's backend connection, then retry.",
        "the path of the mount whose transport is down",
    ),
    ErrorKind.schema_mismatch: KindContract(
        "Schema mismatch",
        RetryClass.never,
        "This mount's database was provisioned by an incompatible schema version; upgrade or re-provision it.",
        "None — source carries the mount",
    ),
    ErrorKind.integrity: KindContract(
        "Integrity check failed",
        RetryClass.never,
        "The stored body is damaged; do not retry. Overwrite the file from a trusted copy, "
        "or read it with verify=False to salvage what is stored.",
        "the entry whose body failed its check",
    ),
    ErrorKind.program_unavailable: KindContract(
        "Program unavailable",
        RetryClass.never,
        "The application's program store lacks this program's files, so a retry will fail until its host "
        "restores them.",
        "the entry of the program whose files are missing",
    ),
    ErrorKind.in_doubt: KindContract(
        "Outcome unknown",
        RetryClass.refresh,
        "The commit did not answer, so the change may or may not have landed. "
        "Read the affected entries (stat, read) to see which before sending the call again.",
        "None — source carries the mount",
    ),
    ErrorKind.timeout: KindContract(
        "Timed out",
        RetryClass.transient,
        "Retry with a longer deadline or a narrower scope.",
        "the implicated entry, when one is known; otherwise None with source as locus",
    ),
    ErrorKind.cancelled: KindContract(
        "Cancelled",
        RetryClass.transient,
        "Retry if the cancellation was not requested by this caller.",
        "the implicated entry, when one is known; otherwise None with source as locus",
    ),
    ErrorKind.internal: KindContract(
        "Internal error",
        RetryClass.never,
        "Report this failure; retrying the same request is unlikely to help.",
        "the implicated entry, when one is known; otherwise None with source as locus",
    ),
    ErrorKind.replayed: KindContract(
        "Replayed",
        RetryClass.never,
        "This is the answer kept from the first time this call was sent with this key; nothing ran again.",
        "None — source carries the mount",
    ),
}


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------


def kind_family(kind: ErrorKind | str) -> ErrorKind | None:
    """Resolve *kind* to its longest known dotted prefix in the vocabulary.

    The normative dispatch rule for hierarchical kinds: aliases resolve
    first, an exact member returns itself, and an unknown child degrades
    segment by segment (``vfs.unavailable.dns`` → ``vfs.unavailable``).
    Returns ``None`` when no prefix is known — the consumer falls back to
    its broadest handling, assuming nothing.
    """
    value = _KIND_ALIASES.get(str(kind), str(kind))
    while True:
        if value in _KIND_VALUES:
            return ErrorKind(value)
        if "." not in value:
            return None
        value, _ = value.rsplit(".", 1)


# ---------------------------------------------------------------------------
# Structured errors
# ---------------------------------------------------------------------------


class ResultError(BaseModel):
    """One structured failure carried on a result — a frozen fact.

    ``kind`` is for code (dispatch, retry policy, the raise rule);
    ``message`` is the prose an agent reads; ``severity`` is the trust
    tier (:class:`Severity` — unknown reads as error); ``path`` pins the
    failure to an entry when one is implicated, **in the reader's
    namespace, rebased every hop** — ``None`` means "no single entry
    implicated", in which case ``source`` carries the locus. ``source``
    is provenance: the bind path of the producing hop in the reader's
    namespace, stamped structurally by the rebase seam (``with_mount``),
    never by producers. ``data`` carries optional machine-readable detail
    that does not belong in prose — the JSON-RPC / MCP ``error.data``
    analogue; envelope machinery writes only ``vfs.``-prefixed keys.

    **Identity is value identity.** Frozen field equality is the dedup
    key across merges and wire hops; two mounts failing identically stay
    two facts because their ``source`` differs. Producers wanting
    N-occurrence semantics from one source must add a ``data``
    discriminator — distinct facts must differ in some field.

    **No consumer may parse ``message``, and no producer authors it.**
    It is non-load-bearing and truncatable; every load-bearing fact must
    be a structured field. A ``vfs.*`` error is built only by
    :func:`classified` and its two conveniences, which compose
    ``message`` from the kind's contract phrase and a path-free detail;
    the locus and the second entry (``data["vfs.target"]``) are fields
    the renderer attaches last. Rebase seams touch ``path``/``source``/
    ``data``, never ``message`` — which is why a message may never
    carry a path.

    The model is open (``extra='allow'``): fields from a newer peer ride
    through this hop and join value equality. A kind outside this
    client's vocabulary is kept as its raw string (round-trip safe);
    dispatchers degrade it via :func:`kind_family`.
    """

    model_config = ConfigDict(frozen=True, extra="allow")

    kind: ErrorKind | str
    message: str
    severity: Severity | str = Severity.error
    path: Path | None = None
    source: Path | None = None
    data: dict[str, Any] | None = None
    retryable: bool = False

    @field_validator("kind", mode="before")
    @classmethod
    def _coerce_known_kind(cls, value: object) -> object:
        """Resolve aliases, map a known kind to the enum, keep unknowns as-is.

        ``ErrorKind(value)`` rejects any non-member; ``TypeError`` covers
        non-string values, which Pydantic then validates and refuses.
        """
        if isinstance(value, str):
            value = _KIND_ALIASES.get(value, value)
        try:
            return ErrorKind(value)
        except (ValueError, TypeError):
            return value

    @field_validator("severity", mode="before")
    @classmethod
    def _coerce_known_severity(cls, value: object) -> object:
        """Map a known severity to the enum; keep an unknown string as-is."""
        try:
            return Severity(value)
        except (ValueError, TypeError):
            return value

    @property
    def is_fatal(self) -> bool:
        """Whether this entry fails its envelope — unknown severity reads as error."""
        return self.severity not in (Severity.warning, Severity.info)

    @property
    def retry_class(self) -> RetryClass | None:
        """Contract-table retry class via :func:`kind_family`; unknown kind → ``None``."""
        family = kind_family(self.kind)
        return KIND_CONTRACTS[family].retry_class if family is not None else None

    def with_mount(self, mount: str) -> ResultError:
        """Frozen copy re-rooted under *mount* — the outbound rebase, and
        the provenance stamp: always a copy, always transforms.

        The first hop stamps ``source=mount``; every later hop re-roots
        the existing ``source`` — so which mount produced this error
        survives any merge depth and any number of wire crossings, with
        zero producer discipline. A ``path`` whose rebased form would
        exceed ``MAX_PATH_LENGTH`` cannot exist as a ``Path`` (hard
        invariant), so it rebases to ``path=None`` with the producing
        frame's entry-local path (``path`` stripped of ``source``)
        preserved append-once in ``data["vfs.overflow"]`` — recorded
        once, never clobbered; ``source`` keeps rebasing, so the row's
        address reconstructs at any depth as ``source + local_path``. A
        ``source`` that itself overflows clamps to *mount* — the seam
        never raises, and the nearest addressable locus wins. The second
        entry, ``data["vfs.target"]``, and ``data["vfs.trash_path"]``
        rebase by the same rule: an overflowing or already-overlong value
        is dropped from ``data`` and its local form kept once under
        ``data["vfs.overflow"]``. Mount-local seam trash paths
        (``/.vfs/trash/...``) translate to face ``/trash/...`` addresses
        on every mount, ``/`` included.
        """
        mount = Path(mount)
        clamps = self.source is None or rebase_overflows(mount, self.source)
        source = mount if clamps else self.source.with_mount(mount)
        updates: dict[str, Any] = {"source": source}
        data = dict(self.data or {})
        if self.path is not None:
            if rebase_face_overflows(mount, self.path):
                overflow = dict(data.get("vfs.overflow") or {})
                overflow.setdefault("local_path", str(self._local(self.path)))
                data["vfs.overflow"] = overflow
                updates["path"] = None
            else:
                updates["path"] = rebase_face_path(self.path, mount)
        for key, overflow_key in ((TARGET_KEY, "target"), (TRASH_PATH_KEY, "trash_path")):
            raw = data.get(key)
            if raw is not None:
                parsed = resolve_path(raw).path
                if parsed is None or rebase_face_overflows(mount, parsed):
                    overflow = dict(data.get("vfs.overflow") or {})
                    overflow.setdefault(
                        overflow_key, self._local_raw(raw) if parsed is None else str(self._local(parsed))
                    )
                    data["vfs.overflow"] = overflow
                    del data[key]
                else:
                    data[key] = str(rebase_face_path(parsed, mount))
        if data != (self.data or {}):
            updates["data"] = data
        return self.model_copy(update=updates)

    def without_mount(self, mount: str) -> ResultError:
        """Frozen copy with the *mount* prefix stripped from ``path``,
        ``source`` and the second entry — the inbound rebase, inverse of
        :meth:`with_mount`.

        A ``source`` that strips to ``/`` returns to ``None``: in the
        producer's own frame the error has no upstream hop, so the
        round-trip ``e.with_mount(m).without_mount(m) == e`` holds.
        """
        mount_path = Path(mount)
        updates: dict[str, Any] = {}
        if self.path is not None:
            updates["path"] = unrebase_face_path(self.path, mount_path)
        if self.source is not None:
            stripped = self.source.without_mount(mount_path)
            updates["source"] = None if stripped == "/" else stripped
        data = dict(self.data or {})
        changed = False
        target = data.get(TARGET_KEY)
        if target is not None:
            data[TARGET_KEY] = str(unrebase_face_path(Path(target), mount_path))
            changed = True
        trash_path = data.get(TRASH_PATH_KEY)
        if trash_path is not None:
            data[TRASH_PATH_KEY] = str(unrebase_face_path(Path(trash_path), mount_path))
            changed = True
        if changed:
            updates["data"] = data
        return self.model_copy(update=updates) if updates else self

    def _local(self, path: Path) -> Path:
        """*path* in the producing frame — stripped of ``source`` when it has one."""
        if self.source is None:
            return path
        try:
            return path.without_mount(self.source)
        except ValueError:
            return path

    def _local_raw(self, raw: str) -> str:
        """Unparsed *raw* stripped of ``source`` when it names a non-root prefix."""
        if self.source is not None and self.source != "/" and raw.startswith(self.source + "/"):
            return raw[len(self.source) :]
        return raw


# Kinds whose cause is never the kind alone: a producer must say what was wrong.
_DETAIL_REQUIRED = frozenset({ErrorKind.invalid, ErrorKind.internal})


def classified(
    kind: ErrorKind,
    path: Path | None = None,
    *,
    target: Path | None = None,
    detail: str | None = None,
    severity: Severity = Severity.error,
    retryable: bool = False,
    data: Mapping[str, Any] | None = None,
    source: Path | None = None,
) -> ResultError:
    """The one construction of a ``vfs.*`` error: a kind, a locus and fields — never prose.

    *source* is for the router alone: a coverage record it mints above
    the rebase seam stamps its own bind path as provenance, since no seam
    will run for it. Storage producers leave it ``None``.

    ``message`` is composed here from the kind's contract phrase, then
    ``: `` and *detail* when one is given. A detail is a path-free phrase
    for the cause a kind alone cannot carry — a driver's own text, a
    parameter — and never repeats the phrase or names a Python keyword.
    *path* is the locus the renderer prints. *target* is the second
    entry, kept at ``data["vfs.target"]``: rebased with ``path`` by the
    seams, printed by the renderer, and the discriminator that keeps
    value-identical failures from distinct batch rows distinct facts; a
    target equal to the locus is not recorded, since the locus already
    tells the rows apart.
    ``invalid`` and ``internal`` require a detail; a producer that omits
    one has a bug, so the omission raises rather than ships a bare word.
    """
    if detail is None and kind in _DETAIL_REQUIRED:
        msg = f"{kind} needs a detail: its cause is never the kind alone"
        raise ValueError(msg)
    phrase = KIND_CONTRACTS[kind].phrase
    message = phrase if detail is None else f"{phrase}: {detail}"
    fields = dict(data) if data else {}
    if target is not None and target != path:
        fields[TARGET_KEY] = str(target)
    return ResultError(
        kind=kind,
        message=message,
        severity=severity,
        path=path,
        source=source,
        data=fields or None,
        retryable=retryable,
    )
