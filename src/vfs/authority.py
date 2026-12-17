"""Authority — who a call acts for, who does the work, and how it was proven.

Identity reaches the router as one value, an :class:`Authority`: the
non-empty set of **subjects** whose grants apply, the **actor** doing the
work, the **narrowing** the session has given up, and the **provenance**
of the proof. A person at a keyboard is a subject acting as itself; an
agent in a group chat is a set of subjects with the agent as actor; a
batch job is the system actor with no subject at all; a call that names
nobody runs as the anonymous principal, which holds only what a mount
gives everyone.

    me = Principal("alice")
    Authority.of(me)                                   # alice, as herself
    Authority.on_behalf_of({me, Principal("bob")}, actor=Principal("bot", kind="service"))
    Authority.system()                                 # the marked exception
    Authority.anonymous()                              # nobody in particular, by name
    authority_from_token(verified_claims)              # a verified bearer, proven at the edge
    authority_from_attestation(service_auth, ["a"])    # room members attested by a scoped service

Six construction doors exist, the four classmethods above,
:func:`authority_from_token`, and :func:`authority_from_attestation`, and
no ordinary call builds one otherwise.
The constructor demands the module's own token, which only
the doors pass: called without it, or through ``dataclasses.replace``, it
raises ``TypeError`` naming the doors. A class statement that subclasses
it raises ``TypeError``.
``copy`` and ``pickle`` keep working, since a restore calls no
constructor. The seven invariants below are checked at construction: a
violation is a ``ValueError`` because it can only come from vfs's own
code, never from a caller.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Mapping
from dataclasses import KW_ONLY, InitVar, dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Final, Literal, cast, get_args

from vfs.paths import TMP_ROOT, home_path, normalize_path, validate_path
from vfs.result_errors import ErrorKind, ResultError, classified

if TYPE_CHECKING:
    from vfs.ops import AuthoredProvenance

# ---------------------------------------------------------------------------
# Module constants and shared types
# ---------------------------------------------------------------------------

_log: Final = logging.getLogger(__name__)

PrincipalKind = Literal["user", "service", "system", "anonymous"]
"""``user`` is a person; ``service`` an agent deployed as its own identity;
``system`` the actor of :meth:`Authority.system` and nothing else;
``anonymous`` the named nobody of :meth:`Authority.anonymous`."""

_PRINCIPAL_KINDS: Final[tuple[str, ...]] = get_args(PrincipalKind)

Provenance = Literal["edge", "constructed", "attested", "system"]
"""How the authority was proven: verified at the transport edge,
constructed in process by trusted code, attested for room members by an
edge-verified service carrying :data:`ATTEST_MEMBERS_SCOPE`, or the system
actor itself."""

SYSTEM_NAME: Final = "system"
"""The reserved subject name of the system principal; no other principal
may carry it, so the name can never collide in an ``owner_id`` column."""

ANONYMOUS_NAME: Final = "anon"
"""The reserved subject name of the anonymous principal, reserved the
same way: nobody in particular still has a name in the audit."""

_RESERVED_NAMES: Final[dict[str, PrincipalKind]] = {SYSTEM_NAME: "system", ANONYMOUS_NAME: "anonymous"}

EVERYONE_NAME: Final = "*"
"""The principal id of a mount's posture rows — everyone, never one caller."""

GROUP_NAME_PREFIX: Final = "group:"
"""Group ids carry this prefix; no caller's ``sub`` does, so the two never collide."""

AUDIENCE_NAME_PREFIX: Final = "audience:"
"""A recorded audience's owner id carries this prefix; no principal, grant or group member does."""

MAX_SUBJECTS: Final = 64
"""The declared bound on a subject set. An oversize set is refused at the
edge with a classified error; the type's own check is narrowing only."""

_RESERVED_PREFIXES: Final = (GROUP_NAME_PREFIX, AUDIENCE_NAME_PREFIX)

MAX_PRINCIPAL_ID_LENGTH: Final = 255
"""The widest principal id, in characters: what an owner, actor, subject,
grant or membership column stores, and the most a token's id may carry."""

MAX_TOKEN_BYTES: Final = 16 * 1024
"""The longest compact bearer token the edge admits, and the longest
``scope`` claim the token door reads; both are checked before any scan."""

ATTEST_MEMBERS_SCOPE: Final = "vfs:attest-members"
"""Exact OAuth scope permitting a direct edge-verified service to attest room members."""

OWNER_KEY_DOMAIN: Final = "vfs.owner.v1"
"""The first item of the text an owner key hashes, so the key of an owner is never another hash's."""

_INVALID_IDENTITY: Final = "invalid token identity"
_INVALID_ATTESTED_MEMBERS: Final = "invalid attested members"
# RFC 6749's scope grammar: tokens of %x21 / %x23-5B / %x5D-7E, each separated by one space.
_SCOPE: Final = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+(?: [\x21\x23-\x5b\x5d-\x7e]+)*")


class Narrowing(Enum):
    """What a session has given up. Opaque here: the only value is *nothing*."""

    NONE = "none"


# ---------------------------------------------------------------------------
# Principal identifiers
# ---------------------------------------------------------------------------

# Fixed Unicode ranges refused in any name: controls, surrogates, line/paragraph separators, non-ASCII spaces,
# and invisible default-ignorable plus interlinear annotation characters (frozen across Python versions).
_REFUSED: Final = re.compile(
    "["
    "\x00-\x1f\x7f-\x9f"
    "\ud800-\udfff"
    "\u2028\u2029"
    "\u00a0\u1680\u2000-\u200a\u202f\u205f\u3000"
    "\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    "\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164"
    "\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff"
    "]"
)


def lawful_name(value: object) -> bool:
    """Return whether ``value`` is a lawful principal name.

    A lawful name is a ``str`` of 1 to :data:`MAX_PRINCIPAL_ID_LENGTH`
    characters that holds no refused character and neither begins nor
    ends with a plain space. Length and edge spaces are checked before
    the pattern runs.
    """
    if not isinstance(value, str):
        return False
    text = str.__str__(value)
    if not text or len(text) > MAX_PRINCIPAL_ID_LENGTH:
        return False
    if text[0] == " " or text[-1] == " ":
        return False
    return _REFUSED.search(text) is None


def describe_name(value: object) -> str:
    """Format a refused name value safely without echoing raw newlines or oversize strings."""
    if not isinstance(value, str):
        return f"a {type(value).__name__}"
    text = str.__str__(value)
    if len(text) > MAX_PRINCIPAL_ID_LENGTH:
        return f"a {len(text)}-character string"
    return repr(text)


def principal_id(value: object) -> str | None:
    """Return ``value`` when it is a lawful, unreserved principal name, else ``None``.

    The name must pass :func:`lawful_name` and may not be ``system``,
    ``anon``, ``*``, a ``group:`` name or an ``audience:`` name.
    """
    if not isinstance(value, str) or not lawful_name(value):
        return None
    text = str.__str__(value)
    if text in _RESERVED_NAMES or text == EVERYONE_NAME or text.startswith(_RESERVED_PREFIXES):
        return None
    return text


# ---------------------------------------------------------------------------
# The principal
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Principal:
    """One verified identity: its name, kind, and scopes.

    ``sub`` must be a lawful name of 1 to :data:`MAX_PRINCIPAL_ID_LENGTH`
    characters with no leading or trailing space and no refused control,
    surrogate, separator, non-ASCII space or invisible character, and
    ``kind`` must be ``user``, ``service``, ``system`` or ``anonymous``.
    ``sub`` is stored unchanged wherever a principal is named, with no
    normalization or trimming.
    """

    sub: str
    kind: PrincipalKind = "user"
    scopes: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not lawful_name(self.sub):
            if isinstance(self.sub, str):
                text = str.__str__(self.sub)
                if not text or (len(text) <= MAX_PRINCIPAL_ID_LENGTH and not text.strip()):
                    msg = "a principal needs a non-empty sub"
                    raise ValueError(msg)
            msg = f"a principal sub {describe_name(self.sub)} is not a lawful name"
            raise ValueError(msg)
        sub = str.__str__(self.sub)
        if not isinstance(self.kind, str) or str.__str__(self.kind) not in _PRINCIPAL_KINDS:
            msg = f"a principal kind must be one of {sorted(_PRINCIPAL_KINDS)}, got {describe_name(self.kind)}"
            raise ValueError(msg)
        kind = str.__str__(self.kind)
        if sub == EVERYONE_NAME or sub.startswith(GROUP_NAME_PREFIX):
            msg = f"a sub may not be {EVERYONE_NAME!r} or start with {GROUP_NAME_PREFIX!r}: those name grant rows"
            raise ValueError(msg)
        if sub.startswith(AUDIENCE_NAME_PREFIX):
            msg = f"a sub may not start with {AUDIENCE_NAME_PREFIX!r}: that names the audience of a session"
            raise ValueError(msg)
        if _RESERVED_NAMES.get(sub) != kind and (sub in _RESERVED_NAMES or kind in _RESERVED_NAMES.values()):
            msg = f"the names {sorted(_RESERVED_NAMES)} are reserved for their own principal kinds, which take no other"
            raise ValueError(msg)

    @property
    def is_system(self) -> bool:
        return self.kind == "system"

    @property
    def is_anonymous(self) -> bool:
        return self.kind == "anonymous"


# ---------------------------------------------------------------------------
# The authority
# ---------------------------------------------------------------------------


_DOOR: Final = object()
_DOORS: Final = (
    "Authority.of",
    "Authority.on_behalf_of",
    "Authority.system",
    "Authority.anonymous",
    "authority_from_token",
    "authority_from_attestation",
)
_REBUILD_DOORS: Final[tuple[str, ...]] = ("Authority.in_session",)

_SESSION_FOLDER_SEGMENTS: Final = 2


def _is_session_folder(folder: str) -> bool:
    """Whether *folder* is the folders' root and exactly two segments, written as a path keeps them."""
    head = TMP_ROOT + "/"
    if not folder.startswith(head) or not validate_path(folder)[0] or normalize_path(folder) != folder:
        return False
    return len(folder[len(head) :].split("/")) == _SESSION_FOLDER_SEGMENTS


@dataclass(frozen=True, slots=True)
class Authority:
    """The subjects, the actor, the narrowing, and how the proof was made.

    Frozen and hashable: an authority is a value the funnel carries, never
    a session that caches a decision. Rights are re-derived from it on
    every call.

    The constructor is not for callers: an authority is built through
    :meth:`of`, :meth:`on_behalf_of`, :meth:`system` or :meth:`anonymous`,
    from verified token claims by :func:`authority_from_token`, or for
    service-attested room members by :func:`authority_from_attestation`,
    and a call without the module's own token raises ``TypeError`` naming
    them. ``door`` is that token and no caller's argument. A class
    statement that subclasses it raises ``TypeError``.

    ``session_folder`` is the :term:`session folder` of the session a
    call is made through, and ``None`` for a call made through none. No
    caller sets it: a handle that ``fs.session`` returns carries it. It
    is part of the value, so the same people through two sessions are
    two authorities, and each holds its own folder alone.
    """

    subjects: frozenset[Principal]
    actor: Principal
    provenance: Provenance
    narrowing: Narrowing = Narrowing.NONE
    source_identity: str | None = None
    session_folder: str | None = None
    _: KW_ONLY
    door: InitVar[object] = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        """Refuse a subclass when it is defined, with ``TypeError``, so no override of the check builds one."""
        msg = f"Authority takes no subclass; an Authority is built through a door: {', '.join(_DOORS)}"
        raise TypeError(msg)

    def __post_init__(self, door: object) -> None:
        if door is not _DOOR:
            msg = f"an Authority is built through a door, never by its constructor: {', '.join(_DOORS)}"
            raise TypeError(msg)
        if any(p.is_system for p in self.subjects):
            msg = "the system principal is never a subject"
            raise ValueError(msg)
        if not self.subjects and not self.actor.is_system:
            msg = "a subject set is non-empty unless the actor is the system principal"
            raise ValueError(msg)
        if self.actor.is_system and self.subjects:
            msg = "the system actor acts for no subject"
            raise ValueError(msg)
        if len(self.subjects) > MAX_SUBJECTS:
            msg = f"a subject set holds at most {MAX_SUBJECTS} principals, got {len(self.subjects)}"
            raise ValueError(msg)
        if (self.provenance == "system") != self.actor.is_system:
            msg = "the system provenance belongs to the system actor and to nothing else"
            raise ValueError(msg)
        anonymous = self.actor.is_anonymous or any(p.is_anonymous for p in self.subjects)
        if anonymous and (self.subjects != {self.actor} or not self.actor.is_anonymous):
            msg = "the anonymous principal is only ever the sole subject and the actor of Authority.anonymous()"
            raise ValueError(msg)
        if self.source_identity is not None and not lawful_name(self.source_identity):
            msg = f"source_identity {describe_name(self.source_identity)} is not a lawful name"
            raise ValueError(msg)

    @classmethod
    def of(cls, principal: Principal, *, source_identity: str | None = None) -> Authority:
        """*principal* acting as itself — the common case."""
        return cls(
            subjects=frozenset({principal}),
            actor=principal,
            provenance="constructed",
            source_identity=source_identity,
            door=_DOOR,
        )

    @classmethod
    def on_behalf_of(
        cls,
        subjects: frozenset[Principal] | set[Principal],
        *,
        actor: Principal,
        source_identity: str | None = None,
    ) -> Authority:
        """*actor* working for every principal in *subjects* at once."""
        return cls(
            subjects=frozenset(subjects),
            actor=actor,
            provenance="constructed",
            source_identity=source_identity,
            door=_DOOR,
        )

    @classmethod
    def system(cls) -> Authority:
        """The marked exception: the system actor, no subject, no proof needed."""
        return cls(subjects=frozenset(), actor=Principal(SYSTEM_NAME, kind="system"), provenance="system", door=_DOOR)

    @classmethod
    def anonymous(cls) -> Authority:
        """Nobody in particular, by name: holds only what a mount gives everyone."""
        nobody = Principal(ANONYMOUS_NAME, kind="anonymous")
        return cls(subjects=frozenset({nobody}), actor=nobody, provenance="constructed", door=_DOOR)

    def in_session(self, folder: str) -> Authority:
        """Return this authority carrying *folder*, the folder of the session a call is made through.

        The kernel's ``session`` calls it once for each handle, and no other code does. A call
        that carries a folder holds everything beneath it in the root storage, and holds nothing
        else beneath ``/tmp``. Two authorities of the same people through two sessions are not
        equal. It raises ``ValueError`` for a path that is not ``/tmp`` and exactly two segments
        written as a path keeps them.
        """
        if not isinstance(folder, str) or not _is_session_folder(folder):
            msg = f"a session's folder is /tmp, its owner's segment and its id, got {describe_name(folder)}"
            raise ValueError(msg)
        return Authority(
            subjects=self.subjects,
            actor=self.actor,
            provenance=self.provenance,
            narrowing=self.narrowing,
            source_identity=self.source_identity,
            session_folder=folder,
            door=_DOOR,
        )

    @property
    def is_system(self) -> bool:
        return self.actor.is_system

    @property
    def is_anonymous(self) -> bool:
        return self.actor.is_anonymous

    @property
    def subject_names(self) -> tuple[str, ...]:
        """Every distinct subject ``sub``, sorted — the shape attribution rows store."""
        return tuple(sorted({str.__str__(p.sub) for p in self.subjects}))

    @property
    def owner_subject(self) -> str | None:
        """The one subject that owns rows this authority creates, or ``None``.

        A single subject owns what it makes. A set owns nothing: the row's
        container governs it, so ``None``. The system actor owns nothing,
        and so does anonymous — else every anonymous caller would own
        every anonymous row. The subject named here is also the one that
        has a :term:`home`, at :func:`home_of`.
        """
        if len(self.subjects) != 1 or self.is_anonymous:
            return None
        (only,) = self.subjects
        return only.sub


_ANONYMOUS_AUTHORITY: Final = Authority.anonymous()


def home_of(authority: Authority) -> str | None:
    """Return the home of *authority* beneath ``/home``, or ``None`` for a caller that has none.

    A caller with exactly one subject that is neither the system nor without a name has a home,
    the callers :attr:`Authority.owner_subject` names, at :func:`~vfs.paths.home_path` of that
    subject. A set of subjects, the system and a caller with no name have none. The call does no
    I/O and says nothing about whether the home stands.
    """
    owner = authority.owner_subject
    return None if owner is None else home_path(owner)


# ---------------------------------------------------------------------------
# The token door
# ---------------------------------------------------------------------------


def authority_from_token(
    claims: Mapping[str, object],
    *,
    default_actor: Principal | None = None,
) -> Authority | ResultError:
    """The authority a verified bearer token proves, or the one ``vfs.invalid`` refusal.

    *claims* is the JSON object a trusted verifier returned on success, and
    nothing else: never request arguments, never an unverified decode. A
    mapping passed here is an assertion by the code that passes it. The door
    decodes nothing, verifies nothing, and makes no I/O or lookup.

    The signed ``sub`` is the one subject, kept exactly as signed, and
    ``source_identity`` is that same string. Its ``kind`` is ``user`` or
    ``service``, ``user`` when absent, and the top-level OAuth ``scope``
    string becomes its scopes. With ``act``, the outer actor object names the
    actor, with empty scopes and none of its own rights; an ``iss`` it carries
    must equal the top-level ``iss``, and actors nested inside it are history
    and never read. With no ``act`` claim, a ``user`` subject runs under
    *default_actor* when supplied (which must be a ``Principal`` with
    ``kind == "service"``, else ``ValueError``) or as itself when
    *default_actor* is ``None``; a direct ``service`` subject always remains
    its own actor with its scopes intact. The authority's provenance is
    ``edge`` and its narrowing is nothing.

    Groups are never read from the token: a ``groups`` claim, a display
    ``name``, a claimed provenance and every other claim are ignored, and
    group membership comes from the mount's own membership rows when the
    call is judged.

    A principal id must pass :func:`lawful_name` (1 to
    :data:`MAX_PRINCIPAL_ID_LENGTH` characters, no leading or trailing space,
    and no refused control, surrogate, separator, non-ASCII space or invisible
    character) and may not be ``system``, ``anon``, ``*`` or a ``group:`` name.
    A ``scope`` is at most :data:`MAX_TOKEN_BYTES` characters of RFC 6749's
    space-delimited grammar. Anything else returns
    ``classified(ErrorKind.invalid, detail="invalid token identity")``,
    which names no claim value.
    """
    if default_actor is not None and (not isinstance(default_actor, Principal) or default_actor.kind != "service"):
        msg = "default_actor must be a Principal with kind='service'"
        raise ValueError(msg)
    if not isinstance(claims, Mapping):
        return _invalid_identity()
    sub = principal_id(claims.get("sub"))
    kind = _token_kind(claims)
    scopes = _scopes(claims)
    if sub is None or kind is None or scopes is None:
        return _invalid_identity()
    subject = Principal(sub, kind=kind, scopes=scopes)
    if "act" in claims:
        actor = _actor(claims)
    elif default_actor is not None and subject.kind == "user":
        actor = default_actor
    else:
        actor = subject
    if actor is None:
        return _invalid_identity()
    return Authority(
        subjects=frozenset({subject}),
        actor=actor,
        provenance="edge",
        source_identity=sub,
        door=_DOOR,
    )


def authority_from_attestation(service: Authority, members: object) -> Authority | ResultError:
    """Derive an ``attested`` room authority from a direct scoped service bearer and *members*.

    *service* must be a direct, edge-verified service authority carrying
    :data:`ATTEST_MEMBERS_SCOPE` (``provenance == "edge"``, ``actor.kind == "service"``,
    ``subjects == {actor}``, ``source_identity == actor.sub``). Any other caller
    returns ``classified(ErrorKind.permission_denied)`` before inspecting *members*.

    *members* must be a non-empty ``list`` of at most :data:`MAX_SUBJECTS` strings
    (bounded before element inspection or deduplication; overflow returns
    ``classified(ErrorKind.authority_budget)``). Each element must pass
    :func:`lawful_name`, must not be reserved or start with ``group:``, and may
    not equal ``service.actor.sub``; any invalid shape or element returns
    ``classified(ErrorKind.invalid, detail="invalid attested members")`` without
    echoing any member string.
    """
    if (
        not isinstance(service, Authority)
        or service.provenance != "edge"
        or service.actor.kind != "service"
        or service.subjects != frozenset({service.actor})
        or service.source_identity != service.actor.sub
        or ATTEST_MEMBERS_SCOPE not in service.actor.scopes
    ):
        return classified(ErrorKind.permission_denied)
    if not isinstance(members, list) or not members:
        return classified(ErrorKind.invalid, detail=_INVALID_ATTESTED_MEMBERS)
    if len(members) > MAX_SUBJECTS:
        return classified(ErrorKind.authority_budget)
    seen: dict[str, None] = {}
    service_sub = service.actor.sub
    for item in members:
        sub = principal_id(item)
        if sub is None or sub == service_sub:
            return classified(ErrorKind.invalid, detail=_INVALID_ATTESTED_MEMBERS)
        seen[sub] = None
    return Authority(
        subjects=frozenset(Principal(sub) for sub in seen),
        actor=service.actor,
        provenance="attested",
        narrowing=service.narrowing,
        source_identity=service.source_identity,
        door=_DOOR,
    )


# ---------------------------------------------------------------------------
# The caller a call runs as
# ---------------------------------------------------------------------------


def authored_provenance(authority: Authority) -> AuthoredProvenance:
    """Return ``"agent"`` for a service actor and ``"user"`` for any other non-system caller."""
    return "agent" if authority.actor.kind == "service" else "user"


def effective_caller(authority: Authority | None, default: Authority | None) -> Authority:
    """Return the authority a call runs as without emitting any log record.

    Returns ``authority`` when provided, else ``default`` when provided, else
    the anonymous caller.
    """
    if authority is not None:
        return authority
    if default is not None:
        return default
    return _ANONYMOUS_AUTHORITY


def caller_for(authority: Authority | None, default: Authority | None, *, op: str) -> Authority:
    """Return the authority that the call ``op`` runs as.

    It is ``authority`` when the call names one. Otherwise it is ``default``, the kernel's
    ``default_authority``, and one record at ``DEBUG`` on the ``vfs.authority`` logger names ``op``
    and the kind of the default's actor, never its name. Otherwise it is the anonymous caller, who
    holds only what the posture of each mount gives everyone. A call therefore always has a named
    caller, so a storage and its audit always see one.

    The kernel asks once for each storage it calls. A verb that reaches three mounts therefore logs
    three records.
    """
    if authority is None and default is not None:
        _log.debug("%s names no authority and runs as default_authority, a %s actor", op, default.actor.kind)
    return effective_caller(authority, default)


def runs_anonymous(authority: Authority | None, default: Authority | None) -> bool:
    """Whether a call naming ``authority``, on a kernel whose ``default_authority`` is ``default``, runs anonymous.

    It is true when the call names the anonymous caller, or names none and the default is the
    anonymous caller or absent: the caller :func:`caller_for` would return. Unlike it, this logs nothing.
    """
    caller = authority if authority is not None else default
    return caller is None or caller.is_anonymous


def warn_if_system_default(default: Authority | None) -> None:
    """Log one ``WARNING`` on the ``vfs.authority`` logger when ``default`` is the system actor.

    A kernel made with the system actor as its ``default_authority`` runs every call that names no
    authority as the system actor, and the system actor passes every rights check. A host means that
    for a bulk load. Anywhere else, a call that forgot its ``authority`` passes the checks unseen. A
    host that means it silences the warning through the standard ``logging`` configuration.
    """
    if default is not None and default.is_system:
        _log.warning(
            "default_authority is the system actor, so every call that names no authority "
            "passes every rights check and is shown to no policy"
        )


# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------


def owner_refusal(declared: str | None) -> str | None:
    """Return why ``declared`` can own no row, or ``None`` when it can.

    ``*`` names everyone and a ``group:`` name names a group. Both name grant rows and never a
    principal. ``anon`` and ``system`` name the two principals who own nothing. Any name failing
    :func:`lawful_name` is also refused, because no :class:`Principal` carries one. ``None``
    declares no owner, and it is admitted.
    """
    if declared is None:
        return None
    if not lawful_name(declared):
        return f"owner_id {describe_name(declared)} is not a lawful name and can own no row"
    text = str.__str__(declared)
    if text == EVERYONE_NAME or text.startswith(GROUP_NAME_PREFIX) or text in _RESERVED_NAMES:
        return f"owner_id {text!r} is reserved and can own no row"
    return None


def owner_for(authority: Authority | None, declared: str | None = None) -> str | None:
    """The ``owner_id`` a new row takes under *authority*.

    Caller identity is not row ownership: an app-path authority derives
    the owner from its subjects, while the system actor stamps whatever
    the write payload *declared*, unless :func:`owner_refusal` refuses it,
    when it stamps nothing. No authority stamps nothing.
    """
    if authority is None:
        return None
    if authority.is_system:
        return None if owner_refusal(declared) is not None else declared
    return authority.owner_subject


def owner_key(authority: Authority) -> str:
    """Return the owner key of ``authority``, 64 lower-case hexadecimal characters.

    The key is a SHA-256 over a JSON array of three items: :data:`OWNER_KEY_DOMAIN`, the actor's
    ``sub``, and the subjects' distinct ``sub`` values in sorted order. JSON quotes each name, and the
    text is hashed as UTF-8 with each character kept as itself and no Unicode normalization, so two
    different owners never hash the same text.

    Only the names count. A principal's ``kind`` and ``scopes``, the provenance, the source identity
    and the narrowing change nothing, so a token renewed with other scopes is the same owner. The order
    of the subjects changes nothing either. Every authority has a key, the anonymous and the system
    authority included, so a job and a log row can name whoever made the call.

    The key is not secret, since anyone who knows the names can work it out. It is only ever computed
    from an :class:`Authority`, and never accepted from a caller.
    """
    payload = json.dumps(
        [OWNER_KEY_DOMAIN, authority.actor.sub, authority.subject_names],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8", "surrogatepass")).hexdigest()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _invalid_identity() -> ResultError:
    return classified(ErrorKind.invalid, detail=_INVALID_IDENTITY)


def _token_kind(principal: Mapping[str, object]) -> PrincipalKind | None:
    """The ``kind`` of a token principal object: ``user`` when absent, else ``user`` or ``service`` exactly."""
    kind = principal.get("kind", "user")
    if kind == "service":
        return "service"
    return "user" if kind == "user" else None


def _scopes(claims: Mapping[str, object]) -> frozenset[str] | None:
    """The top-level ``scope`` as a set: empty when absent, ``None`` when it breaks the grammar or the bound."""
    if "scope" not in claims:
        return frozenset()
    scope = claims["scope"]
    if not isinstance(scope, str) or len(scope) > MAX_TOKEN_BYTES or _SCOPE.fullmatch(scope) is None:
        return None
    return frozenset(scope.split(" "))


def _actor(claims: Mapping[str, object]) -> Principal | None:
    """The outer ``act`` object's principal, with empty scopes, or ``None`` when it is unusable."""
    if not isinstance(claims["act"], Mapping):
        return None
    act = cast("Mapping[str, object]", claims["act"])
    if "iss" in act and (not isinstance(act["iss"], str) or act["iss"] != claims.get("iss")):
        return None
    sub = principal_id(act.get("sub"))
    kind = _token_kind(act)
    if sub is None or kind is None:
        return None
    return Principal(sub, kind=kind)
