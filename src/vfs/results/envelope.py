"""Composable result envelope for VFS — evidence in, verdict derived.

Every VFS operation returns an :class:`Outcome` or a subclass of it. The
``Outcome`` is the envelope every answer shares: the ``ops`` that produced
it and its structured errors. It has no truth of its own: ``bool()`` of an
answer raises, ``success`` says whether the call failed, and ``len()`` of
an answer of rows says what it found.

:class:`Rows` is the answer of rows. It carries ``rows`` — frozen rows
of the one type its verb names, an entry row for a read and a change for
a write — beside the envelope.
Set algebra and ``.filter`` operate in memory. One step hands the next
its paths, and never its rows, so no answer depends on what an earlier
step fetched:

    found = await vfs.glob("**/*.py")
    hits = await vfs.grep("auth", paths=found.paths)
    print(hits)                             # CLI text render
    hit = hits.first()                      # GrepHit | None

The envelope carries **evidence**: frozen error values with severity,
provenance (``source``), and pinned locus semantics. Every verdict —
``success``, ``is_error``, retry class, rendering — is **derived** from
that evidence, so a verdict that disagrees with its evidence is
unrepresentable. ``success`` is a property (no fatal-severity errors),
serialized outbound for ``isError``-checking MCP clients and ignored
inbound.

Wire contract: ``to_payload(include_bytes=True)`` / ``from_payload()``
round-trip losslessly, so a result can cross an MCP boundary as
``structured_content`` and reconstruct intact on the far side (``is_error``
maps to ``not success``). The default payload leaves every row's bytes
behind: a body crosses only when the caller asks for it.
Both models are open (``extra='allow'``): fields this client predates ride
through a hop instead of being stripped, and ``from_payload`` validates
per item — one malformed row quarantines as a warning, never poisons its
siblings, and never raises. Between mounts only the structured payload
travels; text is rendered once, at the final human/agent boundary, via
``to_str()`` / ``str(result)``.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Final, Generic, Self, TypeVar, cast, get_args, overload

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from vfs.models import Row
from vfs.paths import (
    MAX_PATH_LENGTH,
    ROOT,
    Path,
    is_face_trash_path,
    is_trash_path,
    rebase_face_overflows,
    rebase_face_path,
    rebase_overflows,
    unrebase_face_path,
)
from vfs.result_errors import (
    KIND_CONTRACTS,
    TARGET_KEY,
    TRASH_PATH_KEY,
    ErrorKind,
    KindContract,
    ResultError,
    RetryClass,
    Severity,
    classified,
    kind_family,
)
from vfs.results.cut import checked_budget
from vfs.results.projection import validate_projection
from vfs.results.render import render_errors, render_result

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator

    from vfs.vid import Vid

# The vocabulary, the error value and its construction live in vfs.result_errors, beneath
# identity; re-exported here as the envelope's one import surface.
__all__ = [
    "KIND_CONTRACTS",
    "ErrorKind",
    "KindContract",
    "Outcome",
    "ResultError",
    "RetryClass",
    "Rows",
    "Severity",
    "classified",
    "kind_family",
]

# ---------------------------------------------------------------------------
# Structured errors
# ---------------------------------------------------------------------------


def already_exists(path: Path, *, target: Path | None = None) -> ResultError:
    """The occupied-site ``exists`` fact.

    *target* attributes the refusal to the caller's requested row when it
    differs from the occupied *path* — a trash-side restore, a batch pair.
    """
    return classified(ErrorKind.exists, path, target=target)


def wrong_kind(kind: str, path: Path, *, target: Path | None = None) -> ResultError:
    """The ``wrong_kind`` fact naming the occupant's actual *kind* as its detail and its field."""
    return classified(ErrorKind.wrong_kind, path, target=target, detail=kind, data={"kind": kind})


STALE_VID_DETAIL: Final = "the vid required is not the vid of what is stored"
"""The words of every refusal of a required vid, whatever names the row there now."""


def stale_vid(path: Path, version: int | None, vid: Vid | None) -> ResultError:
    """The ``conflict`` of a change whose required vid is not the vid of the live row at *path*.

    It names the row there now by its ``version`` and its ``vid``, and is
    not retryable: the same call would carry the same stale vid, so the
    caller reads the row again first. A storage, a ladder and the kernel
    all build this refusal here, so each answers it word for word alike.
    Given neither, it names nothing: the row now at the path was not read.
    """
    data = None if version is None and vid is None else {"version": version, "vid": vid}
    return classified(ErrorKind.conflict, path, detail=STALE_VID_DETAIL, data=data)


def changed_since_read(path: Path) -> ResultError:
    """The ``conflict.changed`` of a change through a session whose file at *path* is not the version it was shown.

    It carries no version and no vid: a caller handed the file's current
    vid could send it straight back and write over what it has not read.
    """
    return classified(ErrorKind.changed, path)


def validation_message(exc: ValidationError) -> str:
    """Flatten a pydantic ``ValidationError`` into one agent-facing line.

    Every failure reports — deduplicated, caller order — so a multi-field
    rejection reads whole instead of surfacing one arbitrary first error.
    """
    return "; ".join(dict.fromkeys(error["msg"] for error in exc.errors()))


# ---------------------------------------------------------------------------
# Outcome — the envelope every answer shares
# ---------------------------------------------------------------------------

AMBIGUOUS_TRUTH: Final = (
    "the truth of an answer is ambiguous: use .success for whether the call failed, "
    "or len() for whether it found anything"
)
"""What ``bool()`` of an answer raises with."""

OLD_SHAPE: Final = (
    "an answer of the old shape: it holds its rows under `observations`, and an answer holds them under `rows`"
)
"""Why an answer that holds the key ``observations`` is refused: unread, its rows would be lost as an extra."""


class Outcome(BaseModel):
    """The envelope of every answer: the verbs that made it, its errors, and the verdict derived from them.

    Each verb answers with an ``Outcome`` or a subclass that adds the verb's
    own data: rows, a graph, what a program printed. Success and failure
    share this one envelope, so a caller asks any answer the same questions.

    ``success`` is derived from ``errors`` and never stored, so a verdict
    that disagrees with its evidence cannot be built. ``bool()`` of an
    answer raises ``TypeError``: "did it fail" is ``.success`` and "did it
    find anything" is ``len()``, and a truth test would say neither.

    The model is open (``extra='allow'``), so a field a newer peer sends
    rides through a hop instead of being stripped.

    ```python
    answer = await fs.read("/reports/q2.md")
    answer.success  # no fatal error: the call did not fail
    answer.errors  # the classified facts, fatal or not
    answer.op  # "read"
    ```
    """

    model_config = ConfigDict(extra="allow")

    _envelope_quarantine_severity: ClassVar[Severity] = Severity.warning

    ops: tuple[str, ...] = ()
    errors: list[ResultError] = []

    @model_validator(mode="before")
    @classmethod
    def _drop_stored_verdict(cls, data: Any) -> Any:
        """Drop any stored verdict before validation, and refuse an answer of the old shape.

        ``success`` on inbound data is ignored and re-derived — a wire
        payload cannot assert a verdict its evidence does not support,
        and the emitted key must not ride along as an extra field. The
        key ``observations`` raises: the model is open, so it would
        validate as an extra and its rows would be lost unseen.
        """
        if not isinstance(data, dict):
            return data
        if "observations" in data:
            raise ValueError(OLD_SHAPE)
        if "success" in data:
            data = dict(data)
            data.pop("success")
        return data

    # -------------------------------------------------------------------
    # Verdict and evidence accessors — all derived
    # -------------------------------------------------------------------

    @property
    def success(self) -> bool:
        """Derived verdict: true iff no fatal-severity error entry."""
        return not any(e.is_fatal for e in self.errors)

    @property
    def op(self) -> str | None:
        """The sole producing op, or ``None`` for a cross-op merge."""
        match self.ops:
            case (sole,):
                return sole
        return None

    @property
    def failures(self) -> list[ResultError]:
        """Fatal-severity entries — the evidence behind ``success is False``."""
        return [e for e in self.errors if e.is_fatal]

    @property
    def warnings(self) -> list[ResultError]:
        """Warning-severity entries — loss on record, the answer still trustworthy."""
        return [e for e in self.errors if e.severity == Severity.warning]

    @property
    def error_message(self) -> str:
        """All error messages joined as a single string."""
        return "; ".join(e.message for e in self.errors)

    def __bool__(self) -> bool:
        # "Did not fail" and "found something" are two questions, and a truth test names neither.
        raise TypeError(AMBIGUOUS_TRUTH)

    # -------------------------------------------------------------------
    # Merge policy — the router's seams
    # -------------------------------------------------------------------

    @classmethod
    def merge(cls, results: Iterable[Self], *, op: str | None = None) -> Self:
        """Join *results* into one answer of this type: the ops in order, each once, and each distinct error once.

        *op* seeds the envelope's verb for an empty merge. A subclass joins
        its own data too. Any fatal entry fails the merged answer.
        """
        merged_ops, errors = _merged_envelope(results, op)
        return cls(ops=merged_ops, errors=errors)

    @classmethod
    def merge_branches(cls, results: Iterable[Self], *, op: str | None = None) -> Self:
        """Fan-out merge under the **zero-progress rule** — the only
        demotion seam.

        If any branch produced something or succeeded, failed branches'
        fatal entries demote to warnings — kind, source, data, and retry
        class intact — and the envelope succeeds: one dead mount among live
        ones is loss on record, not failure. If every branch failed,
        errors stay fatal. For unscoped fan-out and tree descent only;
        scoped dispatch never demotes — an entry the caller named fails
        loudly.
        """
        branches = list(results)
        if any(r._produced() or r.success for r in branches):
            branches = [r if r.success else r._demoted() for r in branches]
        return cls.merge(branches, op=op)

    def _produced(self) -> bool:
        """Whether this answer holds any data of its own; the bare envelope holds none."""
        return False

    def _demoted(self) -> Self:
        """Copy with every fatal entry demoted to warning severity."""
        errors = [e.model_copy(update={"severity": Severity.warning}) if e.is_fatal else e for e in self.errors]
        return self.model_copy(update={"errors": errors})

    def _combined_errors(self, other: Outcome) -> list[ResultError]:
        """Concatenate errors, dropping repeats by **value equality**.

        Diamond-shaped chains (``(a | b) & b``) carry the same error fact
        down both arms — equal values collapse to one, on both sides of a
        wire hop. Two mounts failing identically stay two facts because
        their ``source`` differs (provenance is what makes equality-dedup
        lawful). List containment, not a set: ``data`` dicts are
        unhashable.
        """
        combined = list(self.errors)
        for e in other.errors:
            if e not in combined:
                combined.append(e)
        return combined

    def _merged_ops(self, other: Outcome) -> tuple[str, ...]:
        """Ordered union — lossless, both sides' op names survive."""
        return self.ops + tuple(o for o in other.ops if o not in self.ops)

    # -------------------------------------------------------------------
    # Mount rebasing
    # -------------------------------------------------------------------

    def with_mount(self, mount: str) -> Self:
        """New answer re-rooted under *mount*: every error rebases and gains its ``source``.

        The router's outbound rebase. It keeps the answer's own type and
        fields, and a subclass rebases its own data too. An empty *mount*
        is the identity; a root *mount* still stamps provenance.
        """
        if not mount:
            return self
        return self.model_copy(update={"errors": [e.with_mount(Path(mount)) for e in self.errors]})

    def without_mount(self, mount: str) -> Self:
        """New answer with the *mount* prefix stripped from every error; the inbound rebase."""
        if not mount or mount == "/":
            return self
        return self.model_copy(update={"errors": [e.without_mount(mount) for e in self.errors]})

    # -------------------------------------------------------------------
    # Serialization
    # -------------------------------------------------------------------

    def to_payload(
        self, *, include_bytes: bool = False, exclude_none: bool = True, max_errors: int | None = None
    ) -> dict[str, Any]:
        """JSON-safe dict for the wire — MCP ``structured_content``.

        Emits the **derived** ``success`` (so ``is_error = not success``
        can never lie) beside the evidence. No bytes by default: every row
        leaves its ``data`` behind and its mask drops ``"data"``, so
        :meth:`from_payload` restores it as a row whose bytes were not
        fetched. *include_bytes* keeps them as base64, four characters for
        every three bytes with no bound of its own, so a boundary that sends
        them owns the bound. With it the payload is lossless with
        :meth:`from_payload`: dropped ``None`` fields restore as defaults.
        A row whose only sign of a bytes body was its ``data``, as from a
        read with ``columns={"data"}``, restores with neither, so text
        rendered after the hop prints no placeholder for it; a hop that
        renders passes *include_bytes* or projects ``source``.
        One caveat: non-finite floats (``nan`` / ``inf``) serialize as
        ``null`` — JSON has no encoding for them — so a non-finite score
        restores as not-a-number. Built through ``model_dump_json`` so the
        payload is strict-JSON-safe and always agrees with :meth:`to_json`.

        *max_errors* caps the boundary, never the algebra: when the error
        list exceeds it, errors group by ``(kind, severity)`` — each group
        ships its head plus one rollup entry carrying
        ``data["vfs.rollup"] = {count, sources}``. Severity is preserved
        per group, so the derived verdict is invariant under rollup.
        In-process, nothing is ever dropped.

        Any ``bytes``, ``bytearray``, or ``memoryview`` outside ``EntryRow.data``
        (in an error's ``data``, an open extra, or a ``Ranking``'s ``legs`` or
        ``lexical_stats``) crosses as ``"[bytes <n>B]"`` by default and as
        URL-safe base64 under ``include_bytes=True``, and never raises.
        """
        target = (
            (self if include_bytes else self._without_bytes())
            ._errors_rolled_beyond(max_errors)
            ._sanitized_for_payload(include_bytes=include_bytes)
        )
        payload = json.loads(target.model_dump_json(exclude_none=exclude_none))
        payload.pop("success", None)
        return {"success": self.success} | payload

    @classmethod
    def from_payload(cls, payload: Any, *, strict: bool = False) -> Self:
        """Reconstruct an answer of this type from a wire payload — the inbound MCP half.

        Lenient by default and **never raises**: rows and errors
        validate per item, so one malformed row from a peer quarantines
        as a warning-severity ``vfs.internal`` entry (raw item preserved
        in ``data["vfs.quarantine"]``) instead of destroying its
        siblings; a malformed error quarantines at error severity (a
        failure fact was asserted, so the envelope must not silently
        succeed); a malformed envelope-level field quarantines as a
        warning with every validated item salvaged. A structurally
        hopeless payload returns a fatal ``vfs.internal`` answer, and so
        does one of the old shape, which holds the key ``observations``.
        Any ``success`` claim is ignored and
        re-derived — except the one reconciliation rule: a peer claiming
        failure with no classifiable error synthesizes a fatal
        ``vfs.internal`` entry carrying the claim in
        ``data["vfs.claim"]``. *strict=True* restores raise-on-invalid
        for tests.
        """
        if strict:
            return cls.model_validate(payload)
        return cls.from_payload_indexed(payload)[0]

    @classmethod
    def _after_from_payload(cls, result: Any) -> Self:
        """Subclass hook applied to every answer built by lenient :meth:`from_payload`."""
        return result

    @classmethod
    def _validated_items_indexed(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError], dict[int, int]]:
        """Validate item collections and return a wire-to-surviving row index map (empty for non-``Rows``)."""
        items, errors = cls._validated_items(data)
        return items, errors, {}

    @classmethod
    def from_payload_indexed(cls, payload: Any) -> tuple[Self, dict[int, int]]:
        """Read *payload* leniently, as :meth:`from_payload` does, and say where each row that survived came from.

        Returns the answer and a map from a row's position in the payload to its position among the rows
        the answer kept; a row that was quarantined has no entry. An answer that holds no rows maps nothing.
        """
        try:
            if not isinstance(payload, Mapping):
                msg = f"payload is {type(payload).__name__}, not a mapping"
                return cls._after_from_payload(cls._hopeless(payload, msg)), {}
            if "observations" in payload:
                return cls._after_from_payload(cls._hopeless(payload, OLD_SHAPE)), {}
            data = dict(payload)
            items, errors, index_map = cls._validated_items_indexed(data)
            if data.get("success") is False and not any(e.is_fatal for e in errors):
                errors.append(
                    ResultError(
                        kind=ErrorKind.internal,
                        message="Peer payload claimed failure but carried no classifiable error",
                        data={"vfs.claim": {"success": False}},
                    )
                )
            try:
                built = cls.model_validate(data | items | {"errors": errors})
            except ValidationError as exc:
                errors.append(_quarantine(dict(data), exc, cls._envelope_quarantine_severity, "envelope fields"))
                built = cls(**items, errors=errors)
            return cls._after_from_payload(built), index_map
        except Exception as exc:  # the lenient boundary never raises
            return cls._after_from_payload(cls._hopeless(payload, str(exc))), {}

    def to_json(self, *, include_bytes: bool = False, exclude_none: bool = True) -> str:
        """JSON string — ``to_payload`` serialized, never raising on stray byte buffers.

        Any ``bytes``, ``bytearray``, or ``memoryview`` outside ``EntryRow.data``
        crosses as ``"[bytes <n>B]"`` by default and as URL-safe base64 under
        *include_bytes*.
        """
        return json.dumps(self.to_payload(include_bytes=include_bytes, exclude_none=exclude_none))

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """Return the answer as text, which for the bare envelope is its errors section alone.

        *budget* cuts nothing here, since the errors section is never cut.
        It is still checked, so a *budget* that is not a positive ``int``
        raises ``TypeError`` or ``ValueError``, as on every answer. The
        section grows with the distinct failures. When *max_errors* is
        given and the errors outnumber it, they print rolled up as
        :meth:`to_payload` rolls them, at most two lines for each kind,
        severity and retry flag. The answer's own errors are unchanged.
        A bad *projection* raises.
        """
        validate_projection(projection)
        checked_budget(budget)
        return render_errors(self._errors_rolled_beyond(max_errors).errors, ops=self.ops)

    def __str__(self) -> str:
        """Delegate to ``to_str()`` for default text rendering."""
        return self.to_str()

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _without_bytes(self) -> Self:
        """A copy that carries no bytes; the bare envelope carries none."""
        return self

    def _sanitized_for_payload(self, *, include_bytes: bool) -> Self:
        """A copy with byte buffers in error ``data`` and open extras sanitized; ``self`` when none exist."""
        updates: dict[str, Any] = {}
        if self.errors:
            changed = False
            new_errors: list[ResultError] = []
            for err in self.errors:
                clean = sanitize_error_bytes(err, include_bytes=include_bytes)
                if clean is not err:
                    changed = True
                new_errors.append(clean)
            if changed:
                updates["errors"] = new_errors
        if self.model_extra:
            for key, value in self.model_extra.items():
                sanitized = sanitize_bytes(value, include_bytes=include_bytes)
                if sanitized is not value:
                    updates[key] = sanitized
        return self.model_copy(update=updates) if updates else self

    def _errors_rolled_beyond(self, max_errors: int | None) -> Self:
        """``self`` when *max_errors* is ``None`` or not exceeded; else a shallow copy whose errors are rolled up."""
        if max_errors is None or len(self.errors) <= max_errors:
            return self
        return self.model_copy(update={"errors": self._rolled_errors()})

    def _rolled_errors(self) -> list[ResultError]:
        """Group errors by (kind, severity, retryable); keep each head, roll each tail.

        ``retryable`` is part of the key and stamped on the rollup entry —
        the transient signal survives the boundary for every grouped error.
        """
        groups: dict[tuple[str, str, bool], list[ResultError]] = {}
        for e in self.errors:
            groups.setdefault((str(e.kind), str(e.severity), e.retryable), []).append(e)
        rolled: list[ResultError] = []
        for members in groups.values():
            head, *tail = members
            rolled.append(head)
            if tail:
                sources = [str(e.source) for e in tail if e.source is not None]
                rolled.append(
                    ResultError(
                        kind=head.kind,
                        message=f"{len(tail)} more {head.kind} error(s) rolled up at the wire boundary",
                        severity=head.severity,
                        retryable=head.retryable,
                        data={"vfs.rollup": {"count": len(tail), "sources": sources}},
                    )
                )
        return rolled

    @classmethod
    def _validated_items(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError]]:
        """The item lists of *data*, validated one item at a time and popped from it: the fields, and the errors."""
        errors: list[ResultError] = []
        raw_errors = data.pop("errors", None) or []
        if not isinstance(raw_errors, list):
            raw_errors = [raw_errors]
        for item in raw_errors:
            try:
                errors.append(ResultError.model_validate(item))
            except Exception as exc:  # quarantine, never poison siblings
                errors.append(_quarantine(item, exc, Severity.error, "error"))
        return {}, errors

    def _drop_overlong(self) -> Self:
        """Drop rows or keys exceeding ``MAX_PATH_LENGTH`` (overridden on :class:`Rows` and :class:`Graph`)."""
        return self

    @classmethod
    def _hopeless(cls, payload: Any, reason: str) -> Self:
        """Fatal ``vfs.internal`` answer for a structurally unusable payload."""
        return cls(
            errors=[
                ResultError(
                    kind=ErrorKind.internal,
                    message="Peer payload could not be parsed as an answer",
                    data={"vfs.quarantine": {"item": _clip(repr(payload)), "reason": _clip(reason)}},
                )
            ]
        )


# ---------------------------------------------------------------------------
# Rows — an answer of rows
# ---------------------------------------------------------------------------

R = TypeVar("R", bound=Row)
"""The row an answer of rows holds: :class:`~vfs.models.Row` or a subclass of it."""

S = TypeVar("S", bound=Row)
"""The row of a right side that ``-`` takes: any row, since its path alone is read."""


class Rows(Outcome, Generic[R]):
    """An answer of rows: the envelope, the rows a verb found, and where its listing stopped.

    A verb names the row it answers with, as in ``Rows[EntryRow]``, and that
    type is what reads a payload back: an unparametrized ``Rows`` knows a
    row only as a path.

    - **Envelope:** ``ops`` records every op whose rows were merged in
      (ordered union under ``|``) — one vocabulary with the router's
      ``vfs.ops``, where a front such as ``cli`` also names the call it
      made, kept open ``str`` because a peer may report ops this
      client predates. The ``.op`` property yields the sole op, or
      ``None`` for a cross-op merge — renderers fall back to a generic
      arrangement on ``None``.
    - **Rows:** ``rows`` is the frozen rows, a tuple: ``sorted``, a slice
      and a comprehension order, cut and choose among them.
    - **Errors:** ``errors`` carries structured evidence; ``success`` is a
      **property** — true iff no fatal-severity entry — serialized
      outbound by ``to_payload`` and ignored inbound (``from_payload``
      re-derives it). The lying verdict-beside-evidence state is
      unrepresentable.

    The model is open (``extra='allow'``): unknown fields from newer peers
    round-trip through this hop instead of being stripped.

    Supports:

    - Row access: ``.first()``, ``.one()``, ``.paths``, and the sequence
      protocol (``len``, iteration, indexing, ``in`` by path).
    - Set algebra: ``&`` (intersection), ``|`` (union), ``-`` (difference).
      ``|`` is a pure fold — associative, idempotent over path-distinct
      rows, with the empty answer as identity — and rebase distributes
      over it. Overlapping paths merge **left wins by mask**: the right
      fills only fields the left never fetched, masks union, and a version
      disagreement stamps the merged version null (see
      :meth:`~vfs.models.EntryRow.fused_with`). Each of the three
      answers with a plain ``Rows`` of the left side's row. Policy lives
      outside the algebra: ``merge`` is the plain fold, ``merge_branches``
      adds fan-out demotion.
    - Choosing: ``.filter()`` keeps the rows a function accepts.
    - Routing: ``.with_mount()`` / ``.without_mount()`` rebase every row
      and error across a mount boundary and stamp error provenance.
    - Paging: ``next_after`` is the path of the last row of a listing
      page, passed back as ``after=`` for the next one, and ``None`` when
      the listing is done. ``filter`` and ``model_copy`` keep it, because
      the listing's position is unchanged. Set algebra, ``merge`` and
      ``merge_branches`` clear it, because two listings have no one
      position. The rebase pair moves it like a row path.
    - Serialization: ``.to_payload()`` / ``.from_payload()`` (open,
      per-item-lenient wire dict), ``.to_json()``, ``.to_str()``.
    """

    rows: tuple[R, ...] = ()
    next_after: Path | None = None

    # -------------------------------------------------------------------
    # Row access
    # -------------------------------------------------------------------

    @property
    def paths(self) -> tuple[Path, ...]:
        """The path of every row, in order."""
        return tuple(row.path for row in self.rows)

    def first(self) -> R | None:
        """The first row, or ``None`` when there is none."""
        return next(iter(self.rows), None)

    def one(self) -> R:
        """The sole row. Raises ``ValueError`` unless there is exactly one."""
        match self.rows:
            case (sole,):
                return sole
        fn = f" (op={self.op!r})" if self.op else ""
        msg = f"expected exactly one row, got {len(self.rows)}{fn}"
        raise ValueError(msg)

    # -------------------------------------------------------------------
    # Sequence protocol
    # -------------------------------------------------------------------

    def __iter__(self) -> Iterator[R]:  # ty: ignore[incompatible-method-override]
        # Overrides BaseModel's (key, value) iteration: an answer of rows reads as a
        # sequence of rows. model_dump/model_dump_json are unaffected.
        return iter(self.rows)

    @overload
    def __getitem__(self, index: int) -> R: ...

    @overload
    def __getitem__(self, index: slice) -> tuple[R, ...]: ...

    def __getitem__(self, index: int | slice) -> R | tuple[R, ...]:
        return self.rows[index]

    def __len__(self) -> int:
        return len(self.rows)

    def __contains__(self, path: str) -> bool:
        return path in self.paths

    # -------------------------------------------------------------------
    # Set algebra — left-wins-by-mask merge on overlap
    # -------------------------------------------------------------------
    # Algebra keys rows by path: left rows survive in order; right rows
    # merge first-wins-by-mask where paths overlap, append otherwise.

    def _as_dict(self) -> dict[str, R]:
        """Path → first row with that path."""
        out: dict[str, R] = {}
        for row in self.rows:
            out.setdefault(row.path, row)
        return out

    def __and__(self, other: Rows[R]) -> Rows[R]:
        """Intersection — rows present on both sides, left wins by mask; ``TypeError`` between two row types."""
        self._one_row_type(other, "&")
        right = other._as_dict()
        merged = tuple(row.fused_with(right[row.path]) for row in self.rows if row.path in right)
        return self._plain(self._merged_ops(other), merged, self._combined_errors(other))

    def __or__(self, other: Rows[R]) -> Rows[R]:
        """Union — all rows; left wins by mask on overlap; ``TypeError`` between two row types."""
        self._one_row_type(other, "|")
        right = other._as_dict()
        left_paths = {row.path for row in self.rows}
        merged = [row.fused_with(right[row.path]) if row.path in right else row for row in self.rows]
        merged += [row for row in other.rows if row.path not in left_paths]
        return self._plain(self._merged_ops(other), tuple(merged), self._combined_errors(other))

    def __sub__(self, other: Rows[S]) -> Rows[R]:
        """Difference — rows in left whose path is not in right.

        Only the right side's *paths* are consumed; its errors do not
        propagate (subtracting a failed answer is not a failure). The
        right side may hold any row, since no row of it is joined to one
        of the left.
        """
        right_paths = set(other.paths)
        remaining = tuple(row for row in self.rows if row.path not in right_paths)
        return self._plain(self.ops, remaining, self.errors)

    def _one_row_type(self, other: Rows[R], sign: str) -> None:
        """Raise ``TypeError`` unless *other* is an answer of this answer's row.

        Two rows of one path are joined field by field, and a row of
        another verb holds fields this one has no place for: joined, one
        side's would be dropped without a word.
        """
        mine = self.row_type()
        theirs = other.row_type() if isinstance(other, Rows) else type(other)
        if mine is not theirs:
            msg = (
                f"{sign} joins answers of one row type, and these hold two row types, "
                f"{mine.__name__} and {theirs.__name__}; use - to keep the left side's rows whole"
            )
            raise TypeError(msg)

    def _plain(self, ops: tuple[str, ...], rows: tuple[R, ...], errors: list[ResultError]) -> Rows[R]:
        """A plain answer of this answer's row, which carries no field a subclass adds."""
        made = cast("type[Rows[R]]", Rows.__class_getitem__(self.row_type()))
        return made(ops=ops, rows=rows, errors=errors)

    @classmethod
    def row_type(cls) -> type[R]:
        """The row this answer is parametrized with, or the base row when it names none."""
        (row, *_rest) = get_args(cls.model_fields["rows"].annotation)
        return row if isinstance(row, type) else cast("type[R]", Row)

    # -------------------------------------------------------------------
    # Merge policy — the router's seams over the pure fold
    # -------------------------------------------------------------------

    @classmethod
    def merge(
        cls,
        results: Iterable[Self],
        *,
        op: str | None = None,
    ) -> Self:
        """The ``|`` fold over *results* — no policy, fully lawful.

        For scoped and grouped dispatch, where every branch answers for an
        entry the caller named: any fatal entry fails the merged envelope.
        *op* seeds the envelope's verb for an empty merge. Rows for the
        same global path fuse left-wins by mask. The router's branches
        are disjoint but in two places. A directory above a mount point
        is added bare and its storage's own row then fills it in. A
        named root of a ``glob`` is returned by its probe, and again by
        a storage or as a mount point when it lies beneath another
        named root. The router drops the stored directory at a mount
        point before any merge, so that path carries the mounted root's
        row alone.
        Computed as one linear pass over a running path index,
        equivalent to the pairwise fold without its quadratic rescans.
        """
        branches = list(results)
        merged_ops, errors = _merged_envelope(branches, op)
        rows: list[R] = []
        at: dict[str, list[int]] = {}
        for r in branches:
            fresh = [row for row in r.rows if row.path not in at]
            for path, row in r._as_dict().items():
                for index in at.get(path, ()):
                    rows[index] = rows[index].fused_with(row)
            for row in fresh:
                at.setdefault(row.path, []).append(len(rows))
                rows.append(row)
        return cls(ops=merged_ops, rows=tuple(rows), errors=errors)

    def _produced(self) -> bool:
        """A branch that holds a row has produced something."""
        return bool(self.rows)

    def _demoted(self) -> Self:
        """A copy of the envelope, the rows and the listing's position, every fatal entry a warning."""
        errors = [e.model_copy(update={"severity": Severity.warning}) if e.is_fatal else e for e in self.errors]
        return type(self)(ops=self.ops, rows=self.rows, errors=errors, next_after=self.next_after)

    # -------------------------------------------------------------------
    # Choosing among the rows (local, no backend call)
    # -------------------------------------------------------------------

    def filter(self, fn: Callable[[R], bool]) -> Rows[R]:
        """A plain answer of the rows *fn* accepts, with this answer's envelope and listing position."""
        kept = self._plain(self.ops, tuple(row for row in self.rows if fn(row)), self.errors)
        return kept.model_copy(update={"next_after": self.next_after})

    # -------------------------------------------------------------------
    # Mount rebasing
    # -------------------------------------------------------------------

    def with_mount(self, mount: str) -> Self:
        """New result re-rooted under *mount* — the router's outbound
        rebase and the provenance-stamping seam. It keeps the result's own
        type and every field a subclass adds, so a storage's own answer
        reaches the caller whole.

        Every row rebases; every error rebases **and** gains/re-roots its
        ``source`` (see :meth:`ResultError.with_mount`) — a root *mount*
        is a real hop for provenance even though row paths are unchanged.
        An empty *mount* is the identity. A row whose global path would
        exceed ``MAX_PATH_LENGTH`` cannot exist as a ``Path`` (hard
        invariant), so it is dropped from the rows and recorded as a
        ``vfs.unaddressable`` **warning** — the row exists but is not
        addressable through this mount; loss on record, envelope still
        successful. Its locus is ``source`` plus the append-once
        ``data["vfs.overflow"]`` local path. A listing key rebases like a
        row; one that would overflow ends the listing loudly: the key
        becomes ``None`` and the warning for it carries
        ``data["vfs.overflow"]["next_after"]``. Pure — the original is
        untouched.
        """
        if not mount:
            return self
        return self._rebase(Path(mount))

    def _drop_overlong(self) -> Self:
        """Drop rows or a continuation key exceeding ``MAX_PATH_LENGTH``, with ``source=None`` warnings."""
        return self._rebase(None)

    def _rebase(self, mount: Path | None) -> Self:
        """Rebase rows and keys under *mount* (mapping seam trash to ``/trash``), or sanitize overlong local paths."""
        errors = list(self.errors) if mount is None else [e.with_mount(mount) for e in self.errors]
        overflows = (
            (lambda path: rebase_overflows(ROOT, path))
            if mount is None
            else (lambda path: rebase_face_overflows(mount, path))
        )
        if mount is None:
            if not any(overflows(row.path) for row in self.rows) and (
                self.next_after is None or not overflows(self.next_after)
            ):
                return self
        elif (
            mount == "/"
            and not any(is_trash_path(row.path) or overflows(row.path) for row in self.rows)
            and (self.next_after is None or (not is_trash_path(self.next_after) and not overflows(self.next_after)))
        ):
            return self.model_copy(update={"errors": errors})
        rows: list[R] = []
        overflowed: dict[str, int] = {}
        for row in self.rows:
            if overflows(row.path):
                overflowed[row.path] = len(errors)
                errors.append(_unaddressable(mount, {"local_path": str(row.path)}))
                continue
            rows.append(row if mount is None else row.with_mount(mount))
        key = self.next_after
        if key is not None and overflows(key):
            # The listing ends loudly: the row the key names was dropped above, or never shown.
            index = overflowed.get(key)
            if index is None:
                errors.append(_unaddressable(mount, {"next_after": str(key)}))
            else:
                errors[index] = _unaddressable(mount, {"local_path": str(key), "next_after": str(key)})
            key = None
        elif key is not None and mount is not None:
            key = rebase_face_path(key, mount)
        return self.model_copy(update={"rows": tuple(rows), "errors": errors, "next_after": key})

    def without_mount(self, mount: str) -> Self:
        """New result with the *mount* prefix stripped from every row and error.

        The inbound rebase; raising like :meth:`Path.without_mount` — a
        path outside *mount* is a routing bug, not a slice. It keeps the
        result's own type and fields, as :meth:`with_mount` does.
        """
        if not mount:
            return self
        mount_path = Path(mount)
        if (
            mount_path == "/"
            and not any(is_face_trash_path(row.path) for row in self.rows)
            and (self.next_after is None or not is_face_trash_path(self.next_after))
            and not any(_root_unrebase_needed(e) for e in self.errors)
        ):
            return self
        return self.model_copy(
            update={
                "rows": tuple(row.without_mount(mount_path) for row in self.rows),
                "errors": [e.without_mount(mount_path) for e in self.errors],
                "next_after": None if self.next_after is None else unrebase_face_path(self.next_after, mount_path),
            }
        )

    # -------------------------------------------------------------------
    # Serialization
    # -------------------------------------------------------------------

    def to_str(
        self,
        *,
        projection: tuple[str, ...] | list[str] | None = None,
        budget: int | None = None,
        max_errors: int | None = None,
    ) -> str:
        """Render to text via :func:`vfs.results.render.render_result`.

        *projection* selects the columns of a row; ``None`` uses the
        function's default. Arrangement is function-specific.

        *budget* cuts the body, the rows as drawn, at the end of a line,
        and adds one marker line that names the characters removed, the
        rows remaining and the arguments that narrow the call. The text is
        never longer than the unbudgeted text, and it is at most *budget*
        whenever the marker and the parts that are never cut fit. The
        errors section is never cut, and it grows with the distinct
        failures. When *max_errors* is given and the errors outnumber it,
        they print rolled up as :meth:`to_payload` rolls them, at most two
        lines for each kind, severity and retry flag. The rows, the errors
        and the payload of the answer are unchanged.
        """
        return render_result(self._errors_rolled_beyond(max_errors), projection=projection, budget=budget)

    # -------------------------------------------------------------------
    # Internal helpers
    # -------------------------------------------------------------------

    def _without_bytes(self) -> Self:
        """A copy with no row's bytes and no mask naming ``data``; ``self`` when no row has either."""
        rows = tuple(row.without_bytes() for row in self.rows)
        if all(bare is row for bare, row in zip(rows, self.rows, strict=True)):
            return self
        return self.model_copy(update={"rows": rows})

    @classmethod
    def _validated_items_indexed(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError], dict[int, int]]:
        """Single-pass row validation returning ``(items, errors, wire_to_surviving)``."""
        rows, quarantined, index_map = _validated_indexed(data.pop("rows", None) or [], cls.row_type(), "row")
        _, errors = super()._validated_items(data)
        return {"rows": rows}, quarantined + errors, index_map


# ---------------------------------------------------------------------------
# Wire error folding
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class ExcessTierCount:
    """Running error and distinct-group counts rolled up for one severity tier at the wire boundary."""

    errors: int = 0
    groups: int = 0


def severity_tier(severity: object) -> Severity:
    """Collapse any severity value to one of the three wire tiers (unknown reads as error)."""
    if severity == Severity.warning:
        return Severity.warning
    if severity == Severity.info:
        return Severity.info
    return Severity.error


def excess_error_summary(sev: Severity, count: int, groups: int) -> ResultError:
    """Compact wire summary folding *count* errors across *groups* distinct kinds of severity *sev*."""
    return ResultError(
        kind=ErrorKind.truncated,
        message=f"{count} more {sev.value}(s) across {groups} additional kind(s) rolled up at the wire boundary",
        severity=sev,
        retryable=False,
        data={"vfs.rollup": {"count": count, "groups": groups}},
    )


def bound_wire_errors(errors: list[ResultError], max_errors: int) -> list[ResultError]:
    """Fold *errors* past *max_errors* into at most ``2 * max_errors + 3`` compact wire entries."""
    if len(errors) <= max_errors:
        return list(errors)
    ordered = sorted(errors, key=lambda e: _WIRE_SEVERITY_RANK.get(e.severity, 0))
    groups: dict[tuple[str, str, bool], list[ResultError]] = {}
    for err in ordered:
        groups.setdefault((str(err.kind), str(err.severity), err.retryable), []).append(err)

    bounded: list[ResultError] = []
    excess: dict[Severity, ExcessTierCount] = {
        Severity.error: ExcessTierCount(),
        Severity.warning: ExcessTierCount(),
        Severity.info: ExcessTierCount(),
    }
    for index, members in enumerate(groups.values()):
        head, *tail = members
        if index < max_errors:
            bounded.append(head)
            if tail:
                bounded.append(
                    ResultError(
                        kind=head.kind,
                        message=f"{len(tail)} more {head.kind} error(s) rolled up at the wire boundary",
                        severity=head.severity,
                        retryable=head.retryable,
                        data={"vfs.rollup": {"count": len(tail)}},
                    )
                )
        else:
            tier = severity_tier(head.severity)
            excess[tier].errors += len(members)
            excess[tier].groups += 1

    for sev in (Severity.error, Severity.warning, Severity.info):
        totals = excess[sev]
        if totals.errors:
            bounded.append(excess_error_summary(sev, totals.errors, totals.groups))
    return bounded


# ---------------------------------------------------------------------------
# Bytes on the wire
# ---------------------------------------------------------------------------


def sanitize_bytes(value: Any, *, include_bytes: bool) -> Any:
    """Replace ``bytes``/``bytearray``/``memoryview`` recursively, copying containers only on change."""
    if isinstance(value, memoryview):
        if include_bytes:
            return base64.urlsafe_b64encode(value.tobytes()).decode("ascii")
        return f"[bytes {value.nbytes}B]"
    if isinstance(value, (bytes, bytearray)):
        if include_bytes:
            return base64.urlsafe_b64encode(bytes(value)).decode("ascii")
        return f"[bytes {len(value)}B]"
    if isinstance(value, dict):
        changed = False
        out: dict[Any, Any] = {}
        for key, item in value.items():
            sanitized = sanitize_bytes(item, include_bytes=include_bytes)
            if sanitized is not item:
                changed = True
            out[key] = sanitized
        return out if changed else value
    if isinstance(value, list):
        changed = False
        out_list: list[Any] = []
        for item in value:
            sanitized = sanitize_bytes(item, include_bytes=include_bytes)
            if sanitized is not item:
                changed = True
            out_list.append(sanitized)
        return out_list if changed else value
    if isinstance(value, tuple):
        changed = False
        out_items: list[Any] = []
        for item in value:
            sanitized = sanitize_bytes(item, include_bytes=include_bytes)
            if sanitized is not item:
                changed = True
            out_items.append(sanitized)
        return tuple(out_items) if changed else value
    return value


def sanitize_error_bytes(err: ResultError, *, include_bytes: bool) -> ResultError:
    """Return *err* with byte buffers in ``data`` and open extras sanitized; *err* itself when none exist."""
    updates: dict[str, Any] = {}
    if err.data is not None:
        sanitized = sanitize_bytes(err.data, include_bytes=include_bytes)
        if sanitized is not err.data:
            updates["data"] = sanitized
    if err.model_extra:
        for key, value in err.model_extra.items():
            sanitized = sanitize_bytes(value, include_bytes=include_bytes)
            if sanitized is not value:
                updates[key] = sanitized
    return err.model_copy(update=updates) if updates else err


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

_QUARANTINE_CLIP = 512  # bound raw peer junk carried in quarantine records
_WIRE_SEVERITY_RANK: Final[dict[str, int]] = {Severity.warning: 1, Severity.info: 2}


def _merged_envelope(results: Iterable[Outcome], op: str | None) -> tuple[tuple[str, ...], list[ResultError]]:
    """The ops of *results* in order, each once, seeded with *op*, and their errors, each distinct one once."""
    merged_ops: tuple[str, ...] = (op,) if op else ()
    errors: list[ResultError] = []
    # An error's data is a dict, so it cannot hash; equal errors share this key, and only they are compared.
    alike: dict[tuple[ErrorKind | str, str | None, str], list[ResultError]] = {}
    for r in results:
        merged_ops += tuple(o for o in r.ops if o not in merged_ops)
        for e in r.errors:
            seen = alike.setdefault((e.kind, e.path, e.message), [])
            if e not in seen:
                seen.append(e)
                errors.append(e)
    return merged_ops, errors


def _unaddressable(mount: Path | None, overflow: dict[str, str]) -> ResultError:
    """The warning for a row or a listing key whose path exceeds ``MAX_PATH_LENGTH``."""
    return ResultError(
        kind=ErrorKind.unaddressable,
        message=(
            f"Unaddressable: the path exceeds {MAX_PATH_LENGTH} bytes when rebased "
            "under this mount and cannot be addressed through it"
        ),
        severity=Severity.warning,
        source=mount,
        data={"vfs.overflow": overflow},
    )


_M = TypeVar("_M", bound=BaseModel)


def _validated_indexed(
    raw: Any, model: type[_M], what: str
) -> tuple[tuple[_M, ...], list[ResultError], dict[int, int]]:
    """Validate *raw* items one at a time, returning ``(valid, quarantined, wire_idx -> surviving_idx)``."""
    items = raw if isinstance(raw, list | tuple) else [] if raw is None else [raw]
    valid: list[_M] = []
    quarantined: list[ResultError] = []
    index_map: dict[int, int] = {}
    for wire_idx, item in enumerate(items):
        try:
            valid.append(model.model_validate(item))
            index_map[wire_idx] = len(valid) - 1
        except Exception as exc:  # quarantine, never poison siblings
            quarantined.append(_quarantine(item, exc, Severity.warning, what))
    return tuple(valid), quarantined, index_map


def _validated_each(raw: Any, model: type[_M], what: str) -> tuple[tuple[_M, ...], list[ResultError]]:
    """The items of *raw* that validate as *model*, and one warning for each that does not.

    *raw* is a list of items, or one item sent bare; ``None`` is no item.
    A bad item is quarantined under the name *what* and never costs the
    answer its siblings.
    """
    valid, quarantined, _ = _validated_indexed(raw, model, what)
    return valid, quarantined


def _quarantine(item: Any, exc: Exception, severity: Severity, what: str) -> ResultError:
    """One quarantined payload item as a ``vfs.internal`` entry, raw item kept.

    The kept item is bounded by *serialized* size: an oversized or
    unserializable item is carried as a clipped string instead — hostile
    peer junk never rides the envelope unbounded.
    """
    raw: Any = item if isinstance(item, (dict, str, int, float, bool)) or item is None else repr(item)
    if isinstance(raw, str):
        raw = _clip(raw)
    else:
        try:
            serialized = json.dumps(raw)
        except (TypeError, ValueError):
            # Unserializable even as a dict: only its repr may ride the wire.
            raw = _clip(repr(raw))
        else:
            if len(serialized) > _QUARANTINE_CLIP:
                raw = _clip(serialized)
    return ResultError(
        kind=ErrorKind.internal,
        message=f"Quarantined malformed {what} from peer payload",
        severity=severity,
        data={"vfs.quarantine": {"item": raw, "reason": _clip(str(exc))}},
    )


def _clip(text: str) -> str:
    """Bound a string for a quarantine record."""
    return text if len(text) <= _QUARANTINE_CLIP else text[:_QUARANTINE_CLIP] + "…"


def _root_unrebase_needed(error: ResultError) -> bool:
    """Whether ``error.without_mount('/')`` changes *error* (strips a source or unrebases a face trash path)."""
    if error.source is not None or (error.path is not None and is_face_trash_path(error.path)):
        return True
    data = error.data or {}
    return any(
        is_face_trash_path(str(val)) for key in (TARGET_KEY, TRASH_PATH_KEY) if (val := data.get(key)) is not None
    )
