"""The answers a database storage keeps for keyed calls, so a call sent again gets its first answer back.

A caller names one call with a ``request_key``. The storage keeps the answer
to that call in the transaction of its change, under a request id, the digest
of the caller and the key, beside a fingerprint, the digest of the effective
call. The same call sent again by the same caller with the same key, while
the answer is kept, gets that answer back with one ``vfs.replayed`` record,
and nothing runs again::

    keyed = await replays.prepare(
        "write", "job-7/step-1", authority, arguments, Rows[Change]
    )
    found = await replays.lookup(keyed)  # a hit or a refusal is an answer
    refused = await replays.claim(session, found)  # a miss claims

Each of the three answers with the type the call was prepared with, the one
its verb answers with, so a kept answer comes back as its verb's own type.

The answer is kept as one zlib stream of JSON in pages of at most
:data:`ANSWER_PAGE_BYTES`, with the places of the two kinds of value JSON
cannot hold as themselves: a ``datetime`` where no type is declared, and a
``float`` that is not finite. A shape JSON would give back as another type or
value is refused, and no verb's lawful answer holds one. The retention pass
gives the space of expired answers back in chunks of
:data:`REPLAY_RECLAIM_ROWS`, each a transaction of its own.
"""

from __future__ import annotations

import hashlib
import json
import math
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from types import UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Final,
    Generic,
    Literal,
    NamedTuple,
    Union,
    cast,
    get_args,
    get_origin,
)

from pydantic import BaseModel
from sqlalchemy import and_, delete, exists, insert, select, text, tuple_, update
from sqlalchemy.exc import DBAPIError
from ulid import ULID

from vfs.authority import Authority
from vfs.models import Change, Edge, Entry
from vfs.offload import call_offloaded, offload_pool
from vfs.results import ANSWERS, A, ErrorKind, Outcome, Rows, Severity, classified, refused
from vfs.storage.backends.database.dialects import (
    BLOB_PAGE_BYTES,
    StaleSnapshot,
    driver_origin,
    op_execution_options,
    sqlstate_attribute,
    upsert_constructor,
)
from vfs.storage.backends.database.failures import plain
from vfs.storage.backends.database.seams import seam
from vfs.storage.protocol import ResolvedPair
from vfs.storage.replace import EditOperation
from vfs.storage.request_keys import request_key_violation

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence

    from sqlalchemy.engine import CursorResult
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql import Executable

    from vfs.storage.backends.database.engine import EngineHost

ANSWER_PAGE_BYTES: Final = BLOB_PAGE_BYTES
"""The most bytes of a kept answer one row holds: a body page's size, so no statement grows with the answer."""

REPLAY_RECLAIM_ROWS: Final = 5_000
"""The most expired rows one statement of the retention pass removes, each chunk its own transaction."""

# The domain tags of the two digests: a change to either canonical form moves its tag.
_REPLAY_TAG: Final = "vfs.replay.1"
_CALL_TAG: Final = "vfs.call.1"

# The kept answer's layout; a change to it moves the number, and a reader refuses any other.
_FORMAT: Final = 4

# The fields of an entry the router stamps anew on every call, and its body, which the measured hash stands for.
_UNFINGERPRINTED: Final = frozenset(
    {"created_at", "updated_at", "deleted_at", "lines", "size_bytes", "content", "data"}
)

# The fields of an edge its write and its removal read.
_EDGE_FIELDS: Final = ("source", "target", "edge_type", "weight", "distance")

# Where an attempt's claim waits for its pages: the session's info, beside the attempt's other facts.
_CLAIM_KEY: Final = "vfs_replay_claim"

# Postgres's lock_not_available: the claim's bounded wait ran out.
_LOCK_NOT_AVAILABLE: Final = "55P03"

_UNSUPPORTED: Final = "this storage keeps no answers, so a call to it cannot carry a request_key"
_CHANGED: Final = "request_key was sent before with other arguments, and a key names one call"
_DAMAGED: Final = (
    "the answer kept for this request_key is damaged; the first send committed its change, "
    "so the call must not be sent again under a new key"
)
_RECLAIM_FAILED: Final = "the retention pass ran, and the expired answers were not all removed: "


@dataclass(frozen=True, slots=True)
class KeyedCall(Generic[A]):
    """One keyed call, ready for its lookup: its verb, its request id, its fingerprint and its verb's answer type."""

    op: str
    request_id: str
    fingerprint: str
    answer: type[A]


class UnkeptAnswerError(ValueError):
    """An answer holds a shape JSON would give back as another type or value; *place* is where, never the value."""

    def __init__(self, shape: str, place: list[str | int]) -> None:
        self.shape = shape
        self.place = place
        super().__init__(f"{shape} at {json.dumps(place)}")


class _Miss(NamedTuple, Generic[A]):
    """A lookup that found no live answer: the call, the clock's reading, and the expired head's answer id."""

    call: KeyedCall[A]
    now: datetime
    seen: str | None


class _Claim(NamedTuple):
    """What an attempt's claim wrote that its pages carry: the fresh answer id and the expiry."""

    answer_id: str
    expires_at: datetime


class _Field(NamedTuple):
    """One field of an answer's model, the rule the codec carries it by, and the model it holds, alone or in a list."""

    name: str
    rule: str
    nested: type[BaseModel] | None


# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


def checked_replay_hours(value: object) -> int:
    """*value* as the hours a storage keeps an answer, or ``ValueError`` naming ``replay_hours``.

    Zero keeps no answer. A value whose expiry from now would pass what a ``datetime`` holds is refused.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"replay_hours must be a whole number of hours, got {type(value).__name__}"
        raise ValueError(msg)
    if value < 0:
        msg = f"replay_hours must be non-negative, got {value}"
        raise ValueError(msg)
    try:
        datetime.now(UTC) + timedelta(hours=value)
    except OverflowError:
        msg = f"replay_hours must keep an expiry a datetime can hold, got {value}"
        raise ValueError(msg) from None
    return value


# ---------------------------------------------------------------------------
# The request id and the fingerprint
# ---------------------------------------------------------------------------


def request_id_of(authority: Authority, request_key: str) -> str:
    """The SHA-256 hex of the caller's owner form and *request_key*: the one name a kept answer has.

    The owner is the actor, the sorted subjects and the narrowing, each principal as its ``sub``, its
    kind and its sorted scopes; how the proof of the identity arrived is left out.
    """
    owner = {
        "actor": _principal(authority.actor),
        "subjects": sorted(_principal(subject) for subject in authority.subjects),
        "narrowing": authority.narrowing.value,
    }
    if authority.session_folder is not None:
        owner["session_folder"] = authority.session_folder
    return _digest([_REPLAY_TAG, owner, plain(request_key)])


def fingerprint_of(op: str, arguments: Mapping[str, object]) -> str:
    """The SHA-256 hex of *op* and the canonical form of its effective *arguments*.

    A path is its text, a float its ``float.hex()``, a map is sorted and an empty one is ``null``; an
    entry is every field but the stamps and the body, whose measured hash stands for it.
    """
    return _digest([_CALL_TAG, op, {name: _canonical(value) for name, value in arguments.items()}])


# ---------------------------------------------------------------------------
# The codec
# ---------------------------------------------------------------------------


def answer_rules(model: type[BaseModel]) -> dict[tuple[str, str], str]:
    """Every field *model* and the models it holds can carry, by model and name, with the codec's rule for it.

    A field that holds one model has that model's name as its rule, and a list of them the name and ``list``.
    An open model's extras are ``(extras)``, carried free-form. A field whose annotation has no rule raises
    ``TypeError`` naming the model and the field.
    """
    rules: dict[tuple[str, str], str] = {}
    for owner, fields in _plans(model).items():
        rules.update({(owner.__name__, field.name): field.rule for field in fields})
        if owner.model_config.get("extra") == "allow":
            rules[(owner.__name__, "(extras)")] = "free-form"
    return rules


def encode_answer(result: Outcome) -> bytes:
    """*result* as one compressed record: its JSON, and the places of what JSON cannot hold as itself.

    Raises :class:`UnkeptAnswerError` for a shape JSON would give back as another type or value, and
    for an answer that is not of the type its one verb answers with: an unparametrized ``Rows`` and a
    bare envelope under a verb of rows among them, since the record is read back by the verb's type.
    """
    if type(result) is not ANSWERS.get(result.op or ""):
        raise UnkeptAnswerError(type(result).__name__, [])
    places: dict[str, list[Any]] = {"datetimes": [], "floats": []}
    _walk(result, [], places)
    record = f'{{"format":{_FORMAT},"places":{_json(places)},"result":{result.model_dump_json()}}}'
    return zlib.compress(record.encode(), 1)


def decode_answer(op: str, pages: Sequence[tuple[int, bytes]]) -> Outcome | None:
    """The answer *pages* hold, numbered from 0, or ``None`` when they are damaged or hold no answer of *op*.

    The record is read by the type *op* answers with, ``ANSWERS[op]``, which names the row its rows
    come back as. A record of another format than the codec's own is damaged: no reader of an
    earlier shape is kept.
    """
    try:
        return _decoded(op, pages)
    except (zlib.error, ValueError, TypeError, LookupError, AttributeError):
        return None


# ---------------------------------------------------------------------------
# The store
# ---------------------------------------------------------------------------


class ReplayStore:
    """One storage's kept answers: the checks of a keyed call, its lookup, its claim, its pages and their reclaim.

    *hours* is how long an answer is kept; zero keeps none. ``_clock`` gives every reading of the time.
    """

    def __init__(self, host: EngineHost, hours: int) -> None:
        self._host = host
        self.hours = hours
        self._clock: Callable[[], datetime] = _now

    @property
    def keeps(self) -> bool:
        """Whether this storage keeps answers: a tuned engine, and hours above zero, both known at construction."""
        return self.hours > 0 and self._host.tuned

    def refusal(self, op: str, request_key: str, authority: Authority | None, answer: type[A]) -> A | None:
        """The refusal of a keyed call before any statement or measurement, or ``None`` when it may go on.

        *answer* is the type *op* answers with, and the refusal is built as it.
        """
        if not self.keeps:
            return _refused(op, ErrorKind.unsupported, _UNSUPPORTED, answer)
        if (problem := request_key_violation(request_key)) is not None:
            return _refused(op, ErrorKind.invalid, f"{op} request_key {problem}", answer)
        if authority is not None and authority.is_anonymous:
            detail = f"{op} request_key needs a named caller: the anonymous caller is shared by everyone"
            return _refused(op, ErrorKind.invalid, detail, answer)
        return None

    async def prepare(
        self, op: str, request_key: str, authority: Authority | None, arguments: Mapping[str, object], answer: type[A]
    ) -> KeyedCall[A] | A:
        """The refusal of a keyed call, or the call with its two digests, computed together in one offloaded hop.

        *answer* is the type *op* answers with: the call carries it, and its lookup, its claim and its
        pages answer with it.
        """
        if (refused := self.refusal(op, request_key, authority, answer)) is not None:
            return refused
        who = Authority.system() if authority is None else authority
        request_id, fingerprint = await call_offloaded(
            offload_pool(), lambda: (request_id_of(who, request_key), fingerprint_of(op, arguments))
        )
        return KeyedCall(op, request_id, fingerprint, answer)

    async def lookup(self, call: KeyedCall[A]) -> A | _Miss[A]:
        """One read, before any writer: the kept answer with its record, a refusal, or a miss to claim."""
        host, now = self._host, self._clock()
        heads, pages = host.tables.replays, host.tables.replay_pages
        live = and_(
            pages.c.answer_id == heads.c.answer_id,
            heads.c.op == call.op,
            heads.c.fingerprint == call.fingerprint,
            heads.c.expires_at > now,
        )
        statement = (
            select(heads.c.answer_id, heads.c.op, heads.c.fingerprint, heads.c.created_at, heads.c.expires_at)
            .add_columns(pages.c.page, pages.c.payload)
            .select_from(heads.outerjoin(pages, live))
            .where(heads.c.request_id == call.request_id)
            .order_by(pages.c.page)
        )
        async with host.session_factory() as session:
            if options := op_execution_options(host.profile, writer=False):
                await session.connection(execution_options=options)
            rows = (await session.execute(statement)).all()
        if not rows or _utc(rows[0].expires_at) <= now:
            await seam("replay:before-writer")
            return _Miss(call, now, rows[0].answer_id if rows else None)
        head = rows[0]
        if (head.op, head.fingerprint) != (call.op, call.fingerprint):
            return _refused(call.op, ErrorKind.invalid, _CHANGED, call.answer)
        kept = [(row.page, row.payload) for row in rows if row.page is not None]
        answer = await call_offloaded(offload_pool(), lambda: decode_answer(call.op, kept))
        # A record that reads back as anything but the answer of the call's verb is damaged.
        if not isinstance(answer, call.answer):
            return _refused(call.op, ErrorKind.internal, _DAMAGED, call.answer)
        data = {"first_at": _utc(head.created_at).isoformat(), "expires_at": _utc(head.expires_at).isoformat()}
        mark = classified(ErrorKind.replayed, severity=Severity.info, data=data)
        return answer.model_copy(update={"errors": [*answer.errors, mark]})

    async def claim(self, session: AsyncSession, miss: _Miss[A]) -> A | None:
        """Claim the request id as the writer's first statement, or answer a send of the key still running.

        A claim that returns no row lost to another send, which committed first: the attempt restarts at its
        lookup. On an engine that bounds the claim's wait, a wait that runs out answers a retryable conflict.
        """
        call, heads = miss.call, self._host.tables.replays
        claim = _Claim(str(ULID()), miss.now + timedelta(hours=self.hours))
        written = {
            "answer_id": claim.answer_id,
            "op": call.op,
            "fingerprint": call.fingerprint,
            "created_at": miss.now,
            "expires_at": claim.expires_at,
        }
        if miss.seen is None:
            insert_head = upsert_constructor(self._host.profile)(heads)
            statement: Executable = (
                insert_head.values(request_id=call.request_id, **written)
                .on_conflict_do_nothing(index_elements=[heads.c.request_id])
                .returning(heads.c.request_id)
            )
        else:
            expired = and_(
                heads.c.request_id == call.request_id, heads.c.answer_id == miss.seen, heads.c.expires_at <= miss.now
            )
            statement = update(heads).where(expired).values(**written).returning(heads.c.request_id)
        await seam("replay:before-claim")
        wait = self._host.profile.claim_lock_wait_ms
        prior = None
        if wait is not None:
            prior = (await session.execute(text("SELECT current_setting('lock_timeout')"))).scalar_one()
            await session.execute(text(f"SET LOCAL lock_timeout = '{int(wait)}ms'"))
        try:
            touched = await self._claimed(session, statement)
        except DBAPIError as exc:
            if wait is None or sqlstate_attribute(driver_origin(exc)) != _LOCK_NOT_AVAILABLE:
                raise
            detail = f"{call.op} request_key: another send of this request_key is still running"
            running = classified(ErrorKind.conflict, detail=detail, retryable=True)
            return refused(call.op, running, answer=call.answer)
        if touched == 0:
            raise StaleSnapshot("another send of this request_key claimed it first")
        if prior is not None:
            await session.execute(text("SELECT set_config('lock_timeout', :prior, true)"), {"prior": prior})
        session.info[_CLAIM_KEY] = claim
        await seam("replay:after-claim")
        return None

    def kept(
        self, fn: Callable[[AsyncSession], Awaitable[A]], call: KeyedCall[A] | None
    ) -> Callable[[AsyncSession], Awaitable[A]]:
        """*fn* followed, for a keyed call that succeeded, by its answer's pages; *fn* itself for a keyless one.

        An answer the codec refuses replaces the call's success, so the change and the claim roll back together.
        """
        if call is None:
            return fn
        pages = self._host.tables.replay_pages

        async def run(session: AsyncSession) -> A:
            result = await fn(session)
            if not result.success:
                return result
            claim: _Claim = session.info[_CLAIM_KEY]
            try:
                packed = await call_offloaded(offload_pool(), lambda: encode_answer(result))
            except UnkeptAnswerError as unkept:
                detail = f"the answer to this call could not be kept: {unkept}"
                return refused(call.op, classified(ErrorKind.internal, detail=detail), answer=call.answer)
            size = ANSWER_PAGE_BYTES
            for page, start in enumerate(range(0, len(packed), size)):
                row = {"answer_id": claim.answer_id, "page": page, "expires_at": claim.expires_at}
                await session.execute(insert(pages).values(**row, payload=packed[start : start + size]))
            return result

        return run

    async def reclaim(
        self,
        outcome: Rows[Change],
        execute: Callable[[str, Callable[[AsyncSession], Awaitable[Rows[Change]]]], Awaitable[Rows[Change]]],
        *,
        op: str = "destroy",
    ) -> Rows[Change]:
        """*outcome*, a successful retention pass, once the expired answers' rows are removed: heads, then pages.

        Each chunk is one statement in a transaction of its own through *execute*, skipping a row another
        transaction holds; a chunk that fails ends the pass with one warning, the chunks before it kept.
        """
        if not outcome.success or not self._host.tuned:
            return outcome
        cutoff = self._clock()
        for statement in (self._expired_heads(cutoff), self._unnamed_pages(cutoff)):
            removed = REPLAY_RECLAIM_ROWS
            while removed >= REPLAY_RECLAIM_ROWS:

                async def chunk(session: AsyncSession, statement: Executable = statement) -> Rows[Change]:
                    nonlocal removed
                    await seam("replay:reclaim-chunk")
                    removed = cast("CursorResult[Any]", await session.execute(statement)).rowcount
                    return Rows[Change](ops=(op,))

                done = await execute(op, chunk)
                if not done.success:
                    detail = _RECLAIM_FAILED + done.errors[0].message
                    warning = classified(ErrorKind.unavailable, severity=Severity.warning, detail=detail)
                    return outcome.model_copy(update={"errors": [*outcome.errors, warning]})
        return outcome

    async def _claimed(self, session: AsyncSession, statement: Executable) -> int:
        """The rows the claim returned: one, or none when another send holds the key.

        Counted from the rows returned, never a rowcount, which no driver reports alike here: SQLite gives
        -1 under ``RETURNING``, psycopg -1 for an insert without it.
        """
        return len((await session.execute(statement)).all())

    def _expired_heads(self, cutoff: datetime) -> Executable:
        """One chunk of expired heads, skipping a head a renewal holds; a head renewed meanwhile is kept."""
        heads = self._host.tables.replays
        candidate = heads.alias("candidate")
        chosen = (
            select(candidate.c.request_id)
            .where(candidate.c.expires_at <= cutoff)
            .order_by(candidate.c.expires_at)
            .limit(REPLAY_RECLAIM_ROWS)
            .with_for_update(skip_locked=True)
        )
        return delete(heads).where(heads.c.request_id.in_(chosen), heads.c.expires_at <= cutoff)

    def _unnamed_pages(self, cutoff: datetime) -> Executable:
        """One chunk of expired pages no head names, so a head a lookup finds always has its pages."""
        heads, pages = self._host.tables.replays, self._host.tables.replay_pages
        candidate = pages.alias("candidate")
        named = exists().where(heads.c.answer_id == candidate.c.answer_id)
        chosen = (
            select(candidate.c.answer_id, candidate.c.page)
            .where(candidate.c.expires_at <= cutoff, ~named)
            .order_by(candidate.c.expires_at)
            .limit(REPLAY_RECLAIM_ROWS)
            .with_for_update(skip_locked=True)
        )
        key = tuple_(pages.c.answer_id, pages.c.page)
        return delete(pages).where(key.in_(chosen), pages.c.expires_at <= cutoff)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(UTC)


def _utc(moment: datetime) -> datetime:
    """*moment* as an aware UTC time: SQLite gives a stored time back naive, and it was written in UTC."""
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def _refused(op: str, kind: ErrorKind, detail: str, answer: type[A]) -> A:
    return refused(op, classified(kind, detail=detail), answer=answer)


def _json(value: object) -> str:
    """The canonical JSON text of *value*: sorted keys, no spaces, ASCII only, and no float that is not finite."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _digest(value: list[object]) -> str:
    """The SHA-256 hex of *value*'s canonical JSON text, fed one list element or map entry at a time."""
    hasher = hashlib.sha256()
    _feed(hasher, value)
    return hasher.hexdigest()


def _feed(hasher: Any, value: object) -> None:
    """Feed *value*'s canonical text: a list one element at a time, a map one sorted entry at a time."""
    if isinstance(value, list):
        hasher.update(b"[")
        for index, item in enumerate(value):
            hasher.update(b"," if index else b"")
            _feed(hasher, item)
        hasher.update(b"]")
    elif isinstance(value, dict):
        hasher.update(b"{")
        for index, key in enumerate(sorted(value)):
            hasher.update(f"{',' if index else ''}{_json(key)}:".encode())
            _feed(hasher, value[key])
        hasher.update(b"}")
    else:
        hasher.update(_json(value).encode())


def _principal(principal: Any) -> list[object]:
    return [plain(principal.sub), principal.kind, sorted(plain(scope) for scope in principal.scopes)]


def _canonical(value: object) -> object:
    """*value*, one argument of a keyed call, as plain JSON values with every float spelled by ``float.hex()``."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return plain(value)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value).hex()
    if isinstance(value, Entry):
        return _entry(value)
    if isinstance(value, Edge):
        return {name: _canonical(getattr(value, name)) for name in _EDGE_FIELDS}
    if isinstance(value, EditOperation):
        return [plain(value.old), plain(value.new), value.replace_all]
    if isinstance(value, ResolvedPair):
        return [plain(value.src), plain(value.dest)]
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if isinstance(value, Mapping):
        return {plain(str(key)): _canonical(item) for key, item in value.items()} or None
    msg = f"a keyed call's argument has no canonical form: {type(value).__name__}"
    raise TypeError(msg)


def _entry(entry: Entry) -> dict[str, object]:
    """An entry as the body sees it: every field but the stamps and the body, and the text's hash beside its bytes."""
    form = {name: _canonical(getattr(entry, name)) for name in type(entry).model_fields if name not in _UNFINGERPRINTED}
    if entry.data is not None and entry.content is not None:
        form["content_text_hash"] = hashlib.sha256(entry.content.encode("utf-8", "surrogatepass")).hexdigest()
    return form


def _plans(model: type[BaseModel]) -> dict[type[BaseModel], tuple[_Field, ...]]:
    """Each model an answer of *model* can hold, with the rule for each of its fields."""
    found: dict[type[BaseModel], tuple[_Field, ...]] = {}
    pending = [model]
    while pending:
        owner = pending.pop()
        if owner in found:
            continue
        fields = []
        for name, info in owner.model_fields.items():
            try:
                rule, nested = _rule_of(info.annotation)
            except _NoRuleError:
                msg = f"{owner.__name__}.{name} has no rule in the answer codec: {info.annotation!r}"
                raise TypeError(msg) from None
            fields.append(_Field(name, rule, nested))
            pending += [nested] if nested is not None else []
        found[owner] = tuple(fields)
    return found


class _NoRuleError(Exception):
    """An annotation the codec has no rule for."""


def _rule_of(annotation: Any) -> tuple[str, type[BaseModel] | None]:
    """The codec's rule for one annotation, and the model it holds, alone or in a list."""
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is Annotated:
        return _rule_of(args[0])
    if origin is Union or origin is UnionType:
        rules = {_rule_of(arg) for arg in args if arg is not type(None)}
        if len(rules) == 1:
            return rules.pop()
        raise _NoRuleError
    if origin is Literal and all(isinstance(arg, str) for arg in args):
        return "text", None
    if origin in (list, frozenset) or (origin is tuple and args[1:] == (Ellipsis,)):
        if isinstance(args[0], type) and issubclass(args[0], BaseModel):
            return f"{args[0].__name__} list", args[0]
        # A list of what JSON holds as itself, or of such lists; a float or a datetime in one has no place.
        inner, _nested = _rule_of(args[0])
        if inner.removesuffix(" list") in _LISTED_RULES:
            return f"{inner} list", None
        raise _NoRuleError
    if origin is dict and args == (str, Any):
        return "free-form", None
    if origin is dict and len(args) == 2 and isinstance(args[0], type) and issubclass(args[0], str) and args[1] is str:
        return "text map", None
    if annotation is bool:
        return "boolean", None
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation.__name__, annotation
    if isinstance(annotation, type) and issubclass(annotation, str):
        return "text", None
    if annotation in _LEAF_RULES:
        return _LEAF_RULES[annotation], None
    raise _NoRuleError


_LEAF_RULES: Final[dict[type, str]] = {int: "integer", float: "float", bytes: "bytes", datetime: "datetime"}

# The rules a list may hold: values JSON gives back as themselves, with no place to record.
_LISTED_RULES: Final = frozenset({"text", "integer"})

# The walk of every answer a verb names, built once at import: a model with an unruled field fails here.
_PLANS: Final[dict[type[BaseModel], tuple[_Field, ...]]] = {
    owner: fields for answer in ANSWERS.values() for owner, fields in _plans(answer).items()
}


def _walk(model: BaseModel, place: list[str | int], places: dict[str, list[Any]]) -> None:
    """Record the places of *model*'s non-finite floats and free-form datetimes, refusing an unkept shape."""
    plan = _PLANS.get(type(model))
    if plan is None:
        raise UnkeptAnswerError(type(model).__name__, place)
    for field in plan:
        value = getattr(model, field.name)
        here: list[str | int] = [*place, field.name]
        if field.rule == "float" and value is not None and not math.isfinite(value):
            places["floats"].append([here, _spelling(value)])
        elif field.nested is not None and isinstance(value, BaseModel):
            _walk(value, here, places)
        elif field.nested is not None and value is not None:
            for index, item in enumerate(value):
                _walk(item, [*here, index], places)
        elif field.rule == "free-form":
            _free(value, here, places)
    for key, value in (model.model_extra or {}).items():
        _free(value, [*place, key], places)


def _free(value: object, place: list[str | int], places: dict[str, list[Any]]) -> None:
    """Walk one free-form value: JSON's own types pass, a datetime or a non-finite float is placed, the rest refused."""
    if value is None or isinstance(value, (bool, str, int)):
        return
    if type(value) is float:
        if not math.isfinite(value):
            places["floats"].append([place, _spelling(value)])
        return
    if isinstance(value, datetime):
        places["datetimes"].append(place)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise UnkeptAnswerError(f"a dict key of type {type(key).__name__}", place)
            _free(item, [*place, key], places)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _free(item, [*place, index], places)
        return
    raise UnkeptAnswerError(type(value).__name__, place)


def _spelling(value: float) -> str:
    return "nan" if math.isnan(value) else "inf" if value > 0 else "-inf"


_DECODER: Final = json.JSONDecoder()
_HEAD: Final = '{"format":'


class _DamagedError(ValueError):
    """A kept answer that is not the record the codec wrote."""


def _decoded(op: str, pages: Sequence[tuple[int, bytes]]) -> Outcome:
    """The answer in *pages*, raising for a gap, a stream that does not end at its last byte, or a bad record."""
    if [number for number, _ in pages] != list(range(len(pages))):
        raise _DamagedError
    inflater = zlib.decompressobj()
    record = (inflater.decompress(b"".join(payload for _, payload in pages)) + inflater.flush()).decode()
    if not inflater.eof or inflater.unused_data or not record.startswith(_HEAD) or not record.endswith("}"):
        raise _DamagedError
    version, at = _DECODER.raw_decode(record, len(_HEAD))
    if type(version) is not int or version != _FORMAT or not record.startswith(',"places":', at):
        raise _DamagedError
    places, at = _DECODER.raw_decode(record, at + len(',"places":'))
    if not record.startswith(',"result":', at):
        raise _DamagedError
    body = record[at + len(',"result":') : -1]
    if places["floats"]:
        tree = json.loads(body)
        for place, spelling in places["floats"]:
            if spelling not in ("inf", "-inf", "nan"):
                raise _DamagedError
            _put(tree, place, float(spelling))
        body = json.dumps(tree, separators=(",", ":"))
    answer = ANSWERS[op].model_validate_json(body)
    for place in places["datetimes"]:
        _place_datetime(answer, place)
    if answer.ops != (op,) or not answer.success:
        raise _DamagedError
    return answer


def _put(tree: Any, place: list[str | int], value: object) -> None:
    for step in place[:-1]:
        tree = tree[step]
    tree[place[-1]] = value


def _place_datetime(answer: Outcome, place: list[str | int]) -> None:
    """Put back the datetime recorded at *place*, a free-form place, from the ISO text JSON kept there."""
    current: Any = answer
    for step in place[:-1]:
        current = _step(current, step)
    last = place[-1]
    if isinstance(current, BaseModel):
        if last in type(current).model_fields or current.model_extra is None:
            raise _DamagedError
        current.model_extra[last] = datetime.fromisoformat(current.model_extra[last])
    else:
        current[last] = datetime.fromisoformat(current[last])


def _step(current: Any, step: str | int) -> Any:
    if isinstance(current, BaseModel):
        if isinstance(step, str) and step in type(current).model_fields:
            return getattr(current, step)
        return (current.model_extra or {})[step]
    return current[step]
