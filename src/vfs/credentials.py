"""A credential a connected server is called with, the request a host's store is asked with, and the store.

A host connects a server with one :class:`Credential` of its own, or with a
:class:`CredentialStore` that answers the credential for each caller. vfs keeps
no credential: it holds the one a host handed it for as long as a connection
needs it, writes it in one header to the one origin the host registered, and
shows it nowhere.

.. code-block:: python

    class Vault:
        async def get(self, request: CredentialRequest) -> Credential | None:
            token = await my_vault.lookup(
                request.resource, request.authority.actor.sub
            )
            return None if token is None else Credential.bearer(token)

The module also keeps, for the length of one served request, the token that
request's caller presented to vfs, so that a store which answers that very
token is refused rather than obeyed: a token minted for vfs is never sent on.
"""

from __future__ import annotations

import contextlib
import contextvars
import hmac
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, NoReturn, Protocol
from urllib.parse import urlsplit, urlunsplit

from vfs.authority import MAX_TOKEN_BYTES, Authority

if TYPE_CHECKING:
    from collections.abc import Generator, MutableMapping

# A token or a header's value: printable ASCII with no blank, so no line break can reach a header.
_TOKEN_RE: Final = re.compile(rf"[\x21-\x7e]{{1,{MAX_TOKEN_BYTES}}}")
_HEADER_NAME_RE: Final = re.compile(r"[A-Za-z0-9-]{1,64}")
# Header names the transport or the protocol writes, compared in lower case.
REFUSED_HEADER_NAMES: Final = frozenset(
    {
        "authorization",
        "proxy-authorization",
        "host",
        "cookie",
        "accept",
        "content-type",
        "content-length",
        "transfer-encoding",
        "connection",
        "last-event-id",
    }
)
_REFUSED_HEADER_PREFIX: Final = "mcp-"
_BEARER_HEADER: Final = "Authorization"

_INBOUND: Final[contextvars.ContextVar[Credential | None]] = contextvars.ContextVar(
    "vfs_inbound_credential", default=None
)


# ---------------------------------------------------------------------------
# The credential
# ---------------------------------------------------------------------------


class Credential:
    """A secret a server asks of whoever calls it, with the one header it is sent in.

    Made only by :meth:`bearer` and :meth:`header`; the bare constructor raises
    ``TypeError``. ``repr``, ``str`` and every format show
    ``Credential(bearer=<hidden>)``, or ``Credential(header='X-Api-Key',
    value=<hidden>)`` for a named header, whose name is no secret. It cannot be
    changed, refuses ``pickle``, is returned as itself by ``copy`` and
    ``deepcopy``, and is equal only to itself.

    It has three readers and returns the secret from none: :meth:`write_header`,
    :meth:`found_in` and :meth:`same_as`. The secret sits in one private slot,
    so code of the host's own process that reads the slot reads it: the type
    guards against a mistake, not against the host.
    """

    __slots__ = ("_header", "_secret")

    _header: str | None
    _secret: str

    def __init__(self, *args: object, **kwargs: object) -> None:
        msg = "make a Credential with Credential.bearer or Credential.header"
        raise TypeError(msg)

    @classmethod
    def bearer(cls, token: str) -> Credential:
        """A bearer token, sent as ``Authorization: Bearer <token>``.

        *token* is a nonempty ASCII string with no blank and no control
        character, of at most ``MAX_TOKEN_BYTES`` characters. A value that is no
        ``str`` raises ``TypeError`` and a refused one ``ValueError``; neither
        repeats the value.
        """
        problem = _value_problem(token, "a bearer token")
        if problem is not None:
            del token
            _refuse(problem)
        return cls._made(None, str.__str__(token))

    @classmethod
    def header(cls, name: str, value: str) -> Credential:
        """A value sent under the header *name*, for a server that reads its key from a header of its own.

        *name* matches ``[A-Za-z0-9-]{1,64}`` and is compared without regard
        to case. A name the transport or the protocol writes is refused with
        ``ValueError``: ``Authorization`` (which :meth:`bearer` writes),
        ``Proxy-Authorization``, ``Host``, ``Cookie``, ``Accept``,
        ``Content-Type``, ``Content-Length``, ``Transfer-Encoding``,
        ``Connection``, ``Last-Event-ID``, and any name that begins ``Mcp-``.
        *value* is held to :meth:`bearer`'s rule for a token.
        """
        name_problem = _header_name_problem(name)
        if name_problem is not None:
            del value
            _refuse(name_problem)
        problem = _value_problem(value, "a header's value")
        if problem is not None:
            del value
            _refuse(problem)
        return cls._made(str.__str__(name), str.__str__(value))

    @classmethod
    def _made(cls, header: str | None, secret: str) -> Credential:
        made = object.__new__(cls)
        object.__setattr__(made, "_header", header)
        object.__setattr__(made, "_secret", secret)
        return made

    @property
    def header_name(self) -> str:
        """The name of the one header this credential is sent in; no secret."""
        return _BEARER_HEADER if self._header is None else self._header

    def write_header(self, headers: MutableMapping[str, str]) -> None:
        """Set this credential's one header on *headers*."""
        if self._header is None:
            headers[_BEARER_HEADER] = f"Bearer {self._secret}"
        else:
            headers[self._header] = self._secret

    def found_in(self, data: str | bytes | bytearray) -> bool:
        """Whether *data*, a ``str`` or ``bytes`` value, holds this credential's secret; ``False`` for anything else."""
        if isinstance(data, str):
            return self._secret in data
        if isinstance(data, (bytes, bytearray)):
            return self._secret.encode("ascii") in data
        return False

    def same_as(self, other: Credential) -> bool:
        """Whether *other* holds the same secret, compared in constant time, whatever header each is sent in."""
        if not isinstance(other, Credential):
            return False
        return hmac.compare_digest(self._secret.encode("ascii"), other._secret.encode("ascii"))

    def __repr__(self) -> str:
        if self._header is None:
            return "Credential(bearer=<hidden>)"
        return f"Credential(header={self._header!r}, value=<hidden>)"

    __str__ = __repr__

    def __format__(self, format_spec: str) -> str:
        return repr(self)

    def __setattr__(self, name: str, value: object) -> NoReturn:
        msg = "a Credential cannot be changed"
        raise AttributeError(msg)

    def __delattr__(self, name: str) -> NoReturn:
        msg = "a Credential cannot be changed"
        raise AttributeError(msg)

    def __reduce_ex__(self, protocol: Any) -> NoReturn:
        msg = "a Credential cannot be pickled"
        raise TypeError(msg)

    def __copy__(self) -> Credential:
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Credential:
        return self


# ---------------------------------------------------------------------------
# The request and the store
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CredentialRequest:
    """What a :class:`CredentialStore` is asked with: the server, its resource and the caller's authority.

    ``server`` is the name the host gave ``add_mcp``. ``resource`` is the URL the
    host registered, with its scheme and host in lower case and no fragment, and
    otherwise as written, a query included: the form RFC 8707 gives a resource,
    which a store that mints or exchanges a token names as the token's audience.
    ``authority`` is the caller's authority. A later release adds a fact as a
    field with a default, so a store written for this one does not change.
    """

    server: str
    resource: str
    authority: Authority


class CredentialStore(Protocol):
    """A host's own store of credentials, asked for the credential of one caller on one server.

    ``get`` answers a :class:`Credential`, or ``None`` for a caller the host
    holds nothing for. Its answer may depend on the request's server, resource,
    actor and subjects and on nothing else of the authority. It may be asked by
    many calls at once, and it is the place to cache.

    A store may also have the coroutine ``rejected(request, credential)``,
    called once when the server refuses, with status 401, a request that
    carried a credential ``get`` returned for the operation that sent it and
    that still waits: a call, a read of a body, a walk of the lists the
    operation started, or the open it started. It is handed the request object
    ``get`` was asked with and the credential object it returned, and what it
    returns is not read. An operation that joined another's walk or open, a
    walk nobody waits on, and the standing stream of a live or reconnecting
    connection tell it nothing. A 401 to the standing stream while the caller's
    connection first opens is that open's own refusal, since the stream then
    carries the credential of the open whose operation waits, and tells it
    once. A store with no ``rejected`` is told nothing.
    """

    async def get(self, request: CredentialRequest) -> Credential | None: ...


# ---------------------------------------------------------------------------
# The resource and the token a caller presented
# ---------------------------------------------------------------------------


def resource_of(url: str) -> str:
    """The resource of a server's URL: its scheme and host in lower case, no fragment, otherwise as written."""
    parsed = urlsplit(url)
    return urlunsplit(parsed._replace(scheme=parsed.scheme.lower(), netloc=parsed.netloc.lower(), fragment=""))


@contextlib.contextmanager
def inbound_token(token: str | None) -> Generator[None]:
    """Hold *token*, the verified bearer token of a served request, for the length of the block.

    A token :meth:`Credential.bearer` would refuse, and ``None``, leave nothing
    held; this never raises for the token's sake.
    """
    held = None
    if token is not None and _value_problem(token, "a bearer token") is None:
        held = Credential.bearer(token)
    reset = _INBOUND.set(held)
    try:
        yield
    finally:
        _INBOUND.reset(reset)


def inbound_credential() -> Credential | None:
    """The token the current served request's caller presented to vfs, or ``None``; read by the comparison alone."""
    return _INBOUND.get()


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Refusal:
    """A refused value's error type and words, which never hold the value."""

    __slots__ = ("kind", "words")

    def __init__(self, kind: type[Exception], words: str) -> None:
        self.kind = kind
        self.words = words


def _value_problem(value: object, what: str) -> _Refusal | None:
    if not isinstance(value, str):
        return _Refusal(TypeError, f"{what} must be a str, got {type(value).__name__}")
    if _TOKEN_RE.fullmatch(str.__str__(value)) is None:
        words = f"{what} must be 1 to {MAX_TOKEN_BYTES} printable ASCII characters with no blank or control character"
        return _Refusal(ValueError, words)
    return None


def _header_name_problem(name: object) -> _Refusal | None:
    if not isinstance(name, str):
        return _Refusal(TypeError, f"a credential's header name must be a str, got {type(name).__name__}")
    text = str.__str__(name)
    if _HEADER_NAME_RE.fullmatch(text) is None:
        return _Refusal(ValueError, "a credential's header name must match [A-Za-z0-9-]{1,64}")
    lowered = text.lower()
    if lowered in REFUSED_HEADER_NAMES or lowered.startswith(_REFUSED_HEADER_PREFIX):
        return _Refusal(ValueError, f"the header {text!r} is written by the transport or the protocol")
    return None


def _refuse(problem: _Refusal) -> NoReturn:
    raise problem.kind(problem.words)


__all__ = [
    "REFUSED_HEADER_NAMES",
    "Credential",
    "CredentialRequest",
    "CredentialStore",
    "inbound_credential",
    "inbound_token",
    "resource_of",
]
