"""What a stored session is named by, and the values a call about one takes and returns.

A session is stored under its owner id and its id together. The owner id is the one principal's id,
``audience:`` and a number for several principals, or ``system``. The actor is no part of it. A
handle holds a :class:`SessionRef`, which is the name and the people as of the call that made the
handle, and never the key of the session's row.

This module holds no statement. The kernel's store reads and writes the rows, and the kernel alone
changes a stored audience's members.

```python
audience_digest(["bob", "ann"]) == audience_digest(
    ["ann", "bob", "ann"]
)  # one set, one digest
use_window(
    timedelta(minutes=30)
)  # fifteen minutes: half of a lifetime shorter than two hours
```
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final, NamedTuple, TypeAlias

from vfs.authority import (
    AUDIENCE_NAME_PREFIX,
    MAX_SUBJECTS,
    SYSTEM_NAME,
    Authority,
    Principal,
    caller_for,
    principal_id,
)
from vfs.results import ErrorKind, classified
from vfs.session_ids import check_session_id, session_error
from vfs.steps import INT_CEILING
from vfs.turns import TURNS_PAGE_DEFAULT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Iterable, Sequence

    from vfs.models import Change
    from vfs.results import Rows


SessionScope: TypeAlias = tuple[str, str]
"""A session's name: its owner id and its id."""

EndingByName: TypeAlias = "Callable[[Sequence[SessionScope]], Awaitable[frozenset[SessionScope]]]"
"""Ends what the names of closing sessions find, and answers the names it could not end."""

EndingByLife: TypeAlias = "Callable[[Sequence[str]], Awaitable[frozenset[str]]]"
"""Ends the rows filed under the lives of freed sessions, and answers the lives it could not end."""

AUDIENCE_DIGEST_DOMAIN: Final = "vfs.audience.v1"
"""The first item of the text a set digest hashes, so the digest of a set is never another hash's."""

SESSION_LIFETIME: Final = timedelta(days=365)
"""How long a session lives after its last use, by default."""

SESSION_USE_WINDOW: Final = timedelta(hours=1)
"""How often, at most, a session's last use is written."""

SESSION_CLOSE_GRACE: Final = timedelta(hours=1)
"""How long a closing row is left to the call that closed it, before another call or a pass takes it on."""

SESSION_EXPIRY_CHUNK: Final = 256
"""The sessions one round of the expiry closes, and the most names one pass's warning writes."""

AUDIENCE_END_CHUNK: Final = 64
"""The audiences one transaction ends or keeps."""

SESSIONS_PAGE_DEFAULT: Final = 100
"""The rows of a page of ``fs.sessions`` when no limit is given."""

FORK_CHUNK: Final = 5_000
"""The rows one commit of a fork copies, so no commit of a fork grows with the session it copies."""

FORK_SYSTEM_DETAIL: Final = "a session of the system is forked only to the system, and no other session is forked to it"
"""What a fork between the system and people is refused with."""

FORK_SHARES_NONE_DETAIL: Final = (
    "a session is forked only to people who share a person with it, and the people named share none"
)
"""What a fork to people who were none of them in the session is refused with."""

FORK_OWN_NAME_DETAIL: Final = "a session is not forked onto its own name: give another id or other people"
"""What a fork to the same people under the same id is refused with."""

# The greatest key a store keeps: a session key is a signed 64-bit integer.
_KEY_CEILING: Final = 2**63 - 1

# A session's key is a signed 64-bit integer, so an audience's number has at most 19 digits.
_KEY_DIGITS: Final = 19

# Every anonymous caller is one principal, so a session it owned would be every anonymous caller's.
ANONYMOUS_OWNER_DETAIL: Final = "an anonymous caller owns no session; pass an authority that names the caller"
_ONLY_THE_SYSTEM: Final = {
    "sessions": "only the system authority lists sessions",
    "remove_session": "only the system authority removes a session",
}

_ONE_PRINCIPAL_DETAIL: Final = (
    "a session of one principal is that principal's own and takes no member; to share it, fork it to an audience"
)
_AUDIENCE_BOUND_DETAIL: Final = f"an audience holds 1 to {MAX_SUBJECTS} members"


# ---------------------------------------------------------------------------
# The name of a session
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SessionParent:
    """Where a fork came from: the session it was forked from, and the cut.

    The name is the parent's as it was when the fork was made. A parent
    removed since may have left its name to another session.
    """

    owner_id: str
    """The owner id of the session the fork was made from."""
    id: str
    """The id of that session."""
    before_turn: str | None
    """The turn the fork was cut before, or ``None`` for a fork of every turn."""
    number: int
    """The cut: every turn copied is numbered below it, and the fork's first new turn takes it."""


class SessionRef(NamedTuple):
    """What a handle holds of its session: the name, and the people and the actor of the call that made it."""

    owner_id: str
    id: str
    audience_key: int | None
    members: tuple[str, ...]
    """The people, sorted; empty for the system authority."""
    actor: str
    parent: SessionParent | None = None
    """Where the session was forked from; ``None`` for a session ``fs.session`` made."""

    @property
    def scope(self) -> tuple[str, str]:
        """The session's name, its owner id and its id."""
        return (self.owner_id, self.id)


def audience_id(audience_key: int) -> str:
    """The owner id of the recorded audience whose key is ``audience_key``."""
    return f"{AUDIENCE_NAME_PREFIX}{audience_key}"


def audience_key_of(owner_id: str) -> int | None:
    """The key of the recorded audience ``owner_id`` names, or ``None`` when it names none.

    An audience's owner id is ``audience:`` and a decimal number of 1 to 19 digits, with no sign and
    no leading zero.
    """
    if not owner_id.startswith(AUDIENCE_NAME_PREFIX):
        return None
    digits = owner_id[len(AUDIENCE_NAME_PREFIX) :]
    if not digits.isascii() or not digits.isdigit() or len(digits) > _KEY_DIGITS or digits[0] == "0":
        return None
    return int(digits)


def lawful_owner_id(owner: object) -> bool:
    """Whether ``owner`` is an owner id as a listing shows it: ``system``, a principal's id, or an audience's."""
    if not isinstance(owner, str):
        return False
    if owner == SYSTEM_NAME:
        return True
    if owner.startswith(AUDIENCE_NAME_PREFIX):
        return audience_key_of(owner) is not None
    return principal_id(owner) is not None


def audience_digest(members: Iterable[str]) -> str:
    """Return the set digest of ``members``, 64 lower-case hexadecimal characters.

    The digest is a SHA-256 over a JSON array of two items: :data:`AUDIENCE_DIGEST_DOMAIN` and the
    distinct ids in sorted order. Each character is kept as itself and the text is hashed as UTF-8,
    as an owner key's is. The order of the members and a repeated member change nothing, so the
    audiences of one set are found by one indexed read.
    """
    payload = json.dumps(
        [AUDIENCE_DIGEST_DOMAIN, sorted(set(members))],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8", "surrogatepass")).hexdigest()


def owner_id_of(authority: Authority) -> str | None:
    """The owner id of a session of one principal or of the system authority, or ``None`` for several people.

    The owner id of several people is their audience's, which only the store knows.
    """
    if authority.is_system:
        return SYSTEM_NAME
    names = authority.subject_names
    return names[0] if len(names) == 1 else None


def use_window(lifetime: timedelta | None) -> timedelta:
    """How often a session's last use is written: :data:`SESSION_USE_WINDOW`, or half of a shorter lifetime."""
    if lifetime is None:
        return SESSION_USE_WINDOW
    return min(SESSION_USE_WINDOW, lifetime / 2)


def checked_lifetime(lifetime: object) -> timedelta | None:
    """Return ``lifetime`` when it is ``None`` or a ``timedelta`` above zero, and raise ``ValueError`` when not."""
    if lifetime is None:
        return None
    if not isinstance(lifetime, timedelta) or lifetime <= timedelta(0):
        msg = "session_lifetime must be None or a timedelta greater than zero"
        raise ValueError(msg)
    return lifetime


# ---------------------------------------------------------------------------
# Who a session is for
# ---------------------------------------------------------------------------


def session_caller(
    *,
    authority: Authority | None,
    principal: str | None,
    audience: Sequence[str] | None,
    actor: str | None,
    default: Authority | None,
    op: str = "session",
) -> Authority:
    """Return the authority a session is made or found for, from the arguments of ``fs.session``.

    At most one of ``principal``, ``audience`` and ``authority`` is given. ``principal`` is one
    principal's id, and with no ``actor`` that principal acts for itself. ``audience`` is a list
    or a tuple of 1 to 64 distinct ids and needs an ``actor`` when it names several. A plain id
    is a ``user`` and a plain actor a ``service``. With none of the three the caller is
    ``default``, and the anonymous caller is refused.

    The call raises ``TypeError`` for an ``authority`` of the wrong type, and
    :class:`~vfs.exceptions.ValidationError`, carrying one ``vfs.invalid`` error, for every other
    refusal, in an answer whose one op is ``op``. A refusal names the argument and never its value.
    """
    if authority is not None and not isinstance(authority, Authority):
        msg = f"authority must be an Authority, got {type(authority).__name__}"
        raise TypeError(msg)
    given = sum(value is not None for value in (authority, principal, audience))
    if given > 1:
        raise _invalid("give principal, audience or authority, and only one", op=op)
    if authority is not None or given == 0:
        if actor is not None:
            words = "an authority names its own actor" if given else "actor is given with principal or audience"
            raise _invalid(words, op=op)
        caller = caller_for(authority, default, op=op)
        if caller.is_anonymous:
            raise _invalid(ANONYMOUS_OWNER_DETAIL, op=op)
        return caller
    if principal is not None:
        people: tuple[str, ...] = (_member(principal, "principal", op=op),)
    else:
        people = people_of(audience, "audience", detail="audience is a list of principal ids", op=op)
        if not 1 <= len(people) <= MAX_SUBJECTS:
            raise _invalid(f"an audience holds 1 to {MAX_SUBJECTS} principals", op=op)
    if actor is None:
        if len(people) > 1:
            raise _invalid("a session for several principals names its actor", op=op)
        return Authority.of(Principal(people[0]))
    acting = Principal(_member(actor, "actor", op=op), kind="service")
    return Authority.on_behalf_of({Principal(person) for person in people}, actor=acting)


def check_fork(parent: SessionRef, caller: Authority, id: str) -> None:
    """Raise unless the session of ``parent`` may be forked to the name ``id`` of ``caller``'s people.

    A fork goes to the same people or to people who share at least one person with the parent's,
    since a conversation is carried on by someone who was in it. A session of the system is
    forked only to the system. A fork never takes its parent's own name: the same people under
    the same id. Each refusal is a :class:`~vfs.exceptions.ValidationError` carrying one
    ``vfs.invalid`` error, and is decided from the arguments alone.
    """
    old, new = set(parent.members), set(caller.subject_names)
    if bool(old) != bool(new):
        raise _invalid(FORK_SYSTEM_DETAIL, op="fork")
    if old and not old & new:
        raise _invalid(FORK_SHARES_NONE_DETAIL, op="fork")
    if old == new and id == parent.id:
        raise _invalid(FORK_OWN_NAME_DETAIL, op="fork")


def system_alone(caller: Authority, op: str) -> None:
    """Raise unless ``caller`` is the system authority, with the words of ``op``'s refusal."""
    if not caller.is_system:
        raise session_error(classified(ErrorKind.permission_denied, detail=_ONLY_THE_SYSTEM[op]), op=op)


def checked_owner(owner: object, *, op: str) -> str:
    """Return ``owner`` when it is an owner id as a listing shows it, and raise when it is not."""
    if not lawful_owner_id(owner):
        raise session_error(classified(ErrorKind.invalid, detail="owner is an owner id as a listing shows it"), op=op)
    assert isinstance(owner, str)
    return owner


def checked_page(
    owner: object, subject: object, after: object, limit: object
) -> tuple[str | None, str | None, int, int]:
    """Return the filters, the key to read past and the page's size, each checked; raise for the first unlawful."""
    if owner is not None and subject is not None:
        raise _invalid("give owner or subject, not both", op="sessions")
    lawful_owner = None if owner is None else checked_owner(owner, op="sessions")
    lawful_subject = None
    if subject is not None:
        lawful_subject = principal_id(subject)
        if lawful_subject is None:
            raise _invalid("subject is not a lawful principal id", op="sessions")
    past, size = _page_cut(after, limit, default=SESSIONS_PAGE_DEFAULT, op="sessions")
    return lawful_owner, lawful_subject, past, size


def checked_turns_page(after: object, limit: object) -> tuple[int, int]:
    """Return the number to read past and the size of a page of turns, each checked; raise for the first unlawful."""
    return _page_cut(after, limit, default=TURNS_PAGE_DEFAULT, op="turns")


def checked_removal(owner: object, id: object) -> tuple[str, str]:
    """Return the owner id and the id of a removal, each checked."""
    return checked_owner(owner, op="remove_session"), check_session_id(id)


# ---------------------------------------------------------------------------
# A session's audience
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AudienceChange:
    """What a change of an audience's members did: the members after it, and who was added and removed."""

    id: str
    members: tuple[str, ...]
    """The audience's members after the change, sorted."""
    added: tuple[str, ...]
    removed: tuple[str, ...]


class AsyncSessionAudience:
    """The people a session acts for: the audience's id, its members, and the three calls that change them.

    ``id`` is the session's owner id and ``members`` the people the handle was made for, sorted and
    empty for the system authority. Neither changes after the handle is made. After a change, name
    the new people in the next ``fs.session`` call, which finds the same sessions. A handle made
    before a removal still acts for the people it was made for, so drop it.

    Only a recorded audience, of several people, takes or loses a member. On a session of one
    principal or of the system authority each call raises
    :class:`~vfs.exceptions.ValidationError`. A member is a lawful principal id, and the audience
    is left with 1 to 64 members. A member added can read what every session of the audience
    holds. A change that would leave two audiences of the same members each holding a session of
    one id raises :class:`~vfs.exceptions.WriteConflictError`, and one of an audience whose last
    session was removed raises :class:`~vfs.exceptions.NotFoundError`.
    """

    __slots__ = ("_change", "_ref")

    def __init__(self, change: Callable[..., Awaitable[AudienceChange]], ref: SessionRef) -> None:
        self._change = change
        self._ref = ref

    @property
    def id(self) -> str:
        """The audience's id, which is the session's owner id."""
        return self._ref.owner_id

    @property
    def members(self) -> tuple[str, ...]:
        """The people the handle was made for, sorted; empty for the system authority."""
        return self._ref.members

    async def add_member(self, principal: str) -> AudienceChange:
        """Add ``principal`` to the audience; a member already there changes nothing."""
        return await self._change(self._ref, add=(_member(principal, "principal"),))

    async def remove_member(self, principal: str) -> AudienceChange:
        """Remove ``principal`` from the audience; a principal that is no member changes nothing."""
        return await self._change(self._ref, remove=(_member(principal, "principal"),))

    async def set_members(self, principals: Sequence[str]) -> AudienceChange:
        """Make the audience's members exactly ``principals``, writing only the adds and removes that differ."""
        return await self._change(self._ref, whole=people_of(principals, "principals"))


def audience_refusal(ref: SessionRef) -> None:
    """Raise when ``ref``'s session has no recorded audience: one principal's own, or the system's."""
    if ref.audience_key is None:
        raise session_error(classified(ErrorKind.invalid, detail=_ONE_PRINCIPAL_DETAIL), op="audience")


def audience_bound_refusal(count: int) -> None:
    """Raise when an audience of ``count`` members would be empty or past the bound."""
    if not 1 <= count <= MAX_SUBJECTS:
        raise session_error(classified(ErrorKind.invalid, detail=_AUDIENCE_BOUND_DETAIL), op="audience")


def people_of(people: object, argument: str, *, detail: str | None = None, op: str = "session") -> tuple[str, ...]:
    """Return the distinct lawful ids of ``people``, sorted; raise when it is no list of lawful ids.

    A ``str`` is refused, so a name is never read letter by letter. A refusal names ``argument``
    and never a value.
    """
    if isinstance(people, str) or not isinstance(people, (list, tuple)):
        raise _invalid(detail or f"{argument} is a list of principal ids", op=op)
    return tuple(sorted({_member(person, argument, op=op) for person in people}))


# ---------------------------------------------------------------------------
# A listing
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SessionInfo:
    """One stored session, as the system authority's listing shows it."""

    owner_id: str
    id: str
    actor: str
    """The actor of the call that made the session."""
    members: tuple[str, ...]
    """The one principal, the audience's members now, or nothing for the system authority; sorted."""
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime | None
    """``last_used_at`` and the file system's ``session_lifetime``, or ``None`` where no lifetime is set."""
    parent: SessionParent | None = None
    """Where the session was forked from; ``None`` for a session ``fs.session`` made."""


@dataclass(frozen=True, slots=True)
class SessionPage:
    """One page of sessions in the order they were made, and the value that asks for the next."""

    rows: tuple[SessionInfo, ...]
    next_after: str | None
    """Pass it as ``after`` for the next page; ``None`` on the last page."""


# ---------------------------------------------------------------------------
# What a rewind answers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class Rewind:
    """What a rewind removed: the turn it cut before, and the rows that went.

    Its fields are given by keyword, so a later field never moves an
    earlier one. A preview answers ``turns`` and ``stamps`` as 0, since
    it removes nothing. ``files`` is read as a batch write's answer is:
    each row is one entry with its ``status`` (``deleted`` for one that
    ends in the trash, ``created`` for one live at a path it was not
    live at, ``updated`` for one live where it was with its earlier
    body, and ``unchanged``), and each error is one entry that could not
    be put back, its reason at ``data["vfs.rewind"]["reason"]``.
    """

    before_turn: str
    """The id of the turn the rewind cut before: that turn and every later one were removed."""
    turns: int
    """How many turns were removed; at least one, the turn named."""
    stamps: int
    """How many of the session's remembered file versions went with those turns."""
    files: Rows[Change] | None = None
    """What a rewind with files put back, a row for each entry; ``None`` for a rewind that changed no file."""
    edges: int = 0
    """How many edge changes the removed turns hold; a rewind with files counts them and puts none back."""


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


def unavailable(detail: str, *, retryable: bool, op: str = "session") -> Exception:
    """The exception for a session that cannot be reached now, carrying one ``vfs.unavailable`` error."""
    return session_error(classified(ErrorKind.unavailable, retryable=retryable, detail=detail), op=op)


def not_found(detail: str, *, op: str = "session") -> Exception:
    """The exception for a session or an audience that is not stored, carrying one ``vfs.not_found`` error."""
    return session_error(classified(ErrorKind.not_found, detail=detail), op=op)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _invalid(detail: str, *, op: str = "session") -> Exception:
    return session_error(classified(ErrorKind.invalid, detail=detail), op=op)


def _page_cut(after: object, limit: object, *, default: int, op: str) -> tuple[int, int]:
    """The position a page reads past, 0 with no ``after``, and its size, ``default`` with no ``limit``."""
    past = 0
    if after is not None:
        key = audience_key_of(f"{AUDIENCE_NAME_PREFIX}{after}") if isinstance(after, str) else None
        if key is None or key > _KEY_CEILING:
            raise _invalid("after is a value a page returned", op=op)
        past = key
    if limit is None:
        return past, default
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= INT_CEILING:
        raise _invalid(f"limit is an int from 1 to {INT_CEILING}", op=op)
    return past, limit


def _member(person: object, argument: str, *, op: str = "session") -> str:
    lawful = principal_id(person)
    if lawful is None:
        raise _invalid(f"{argument} is not a lawful principal id", op=op)
    return lawful
