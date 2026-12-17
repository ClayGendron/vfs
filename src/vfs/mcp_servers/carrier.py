"""The carrier: what writes a connection's credential in one header, to the one origin the host registered.

A carrier is a connection's HTTP client's ``auth``. The HTTP library hands it
every request the SDK sends on that client, a redirect the SDK follows
included, before a byte of the request is written. The carrier writes the
credential's one header on a request whose own origin (scheme, host and port)
is the origin of the URL the host registered and whose URL holds no user, and
stops every other request before a byte, header or not. No name is resolved,
no trailing dot is removed, and no two spellings of loopback are one.

Each request carries its own operation's credential: the owner sets
:data:`ACTIVE_CREDENTIAL` in the task that sends a request, and a request sent
with it unset (the negotiation, a walk no operation started, the standing
stream and the closing request) carries the credential an operation last
handed the connection.

A reply is searched for every credential the carrier keeps before it becomes a
row or a run: :func:`value_holds_credential` and
:func:`tool_reply_holds_credential` look at every string, key and decoded
block of bytes, and at the text blocks joined, and a reply with a hit is
withheld whole. The search finds the exact text only.

The SDK and the HTTP library log what a connection sends and reads, a reply
before it is searched included. :func:`install_record_filters` puts one filter
on the logger of each module that logs for an HTTP connection, and the filter
drops a record made inside an owner task :func:`mark_credentialed_task` marked;
records of any other use of the SDK in the process pass.

This module is not public.
"""

from __future__ import annotations

import base64
import binascii
import contextvars
import importlib
import logging
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.mcp_servers.reply import BytesReplyBlock, TextReplyBlock
from vfs.mcp_servers.transport import ACTIVE_HTTP_OBS, require_mcp_sdk

if TYPE_CHECKING:
    from vfs.credentials import Credential
    from vfs.mcp_servers.reply import RawToolReply

_log: Final = logging.getLogger(__name__)

# The credential of the operation whose request is being sent, set in the task that sends it.
ACTIVE_CREDENTIAL: Final[contextvars.ContextVar[Credential | None]] = contextvars.ContextVar(
    "vfs_mcp_active_credential", default=None
)
_DEFAULT_PORTS: Final = {"http": 80, "https": 443}
# Set in the task of an owner whose connection carries a credential, and inherited by its subtasks.
_IN_CREDENTIALED: Final[contextvars.ContextVar[bool]] = contextvars.ContextVar(
    "vfs_mcp_in_credentialed_owner", default=False
)

# The modules whose loggers write for an HTTP connection; each logger is the module's own ``logger``.
FILTERED_LOGGER_MODULES: Final = (
    "mcp.client.streamable_http",
    "mcp.client.session",
    "mcp.client.client",
    "mcp.shared.jsonrpc_dispatcher",
    "mcp.shared.dispatcher",
    "httpcore2._async.http11",
    "httpcore2._async.connection",
    "httpx2._client",
)
# The SDK's other modules that hold a logger, each with why no credentialed connection reaches it.
UNFILTERED_LOGGER_MODULES: Final = {
    "mcp.client.stdio": "another transport",
    "mcp.client.sse": "another transport",
    "mcp.client.caching": "off, since every client is made with cache=None",
    "mcp.client.auth.oauth2": "runs only where the SDK's own provider is the client's auth",
    "mcp.client.__main__": "a program",
    "mcp.shared.direct_dispatcher": "serves the in-memory transport",
    "mcp.shared.tool_name_validation": "called by a server",
}

# The fixed words of a reply withheld because it held a credential its connection carried.
ECHO_CALL_DETAIL: Final = "the server's reply held a credential and was withheld; the tool ran"
ECHO_READ_DETAIL: Final = "the server's reply held a credential and was withheld"


class Origin(NamedTuple):
    """The scheme, the host and the port of a URL, with a default port filled in."""

    scheme: str
    host: str
    port: int


class CarrierStoppedError(Exception):
    """Raised by a carrier to stop a request before a byte of it is sent; it holds no request."""


# ---------------------------------------------------------------------------
# The carrier
# ---------------------------------------------------------------------------


class Carrier:
    """The ``auth`` of one connection's HTTP client: one header, one origin, every request.

    The HTTP library calls a carrier with each request before the request is
    sent, and sends what it returns. A request to any other origin, or whose
    URL holds a user, raises :class:`CarrierStoppedError` there, so the
    transport is handed nothing; so does every request once the carrier was
    told to stop.
    """

    __slots__ = ("_last", "_origin", "_stopped")

    def __init__(self, url: str, credential: Credential) -> None:
        install_record_filters()
        self._origin = _origin_of(require_mcp_sdk().httpx2.URL(url))
        self._last = credential
        self._stopped = False

    @property
    def last(self) -> Credential:
        """The credential an operation last handed the connection; a static server's one credential."""
        return self._last

    def kept(self) -> tuple[Credential, ...]:
        """Every credential a reply read on this connection could echo; a static server keeps its one."""
        return (self._last,)

    @property
    def stopped(self) -> bool:
        """Whether this carrier stops every request from now on."""
        return self._stopped

    def stop(self) -> None:
        """Stop every later request of this connection before a byte, the closing request included."""
        self._stopped = True

    def __call__(self, request: Any) -> Any:
        url = request.url
        if self._stopped or url.userinfo or _origin_of(url) != self._origin:
            obs = ACTIVE_HTTP_OBS.get()
            if obs is not None:
                obs.carrier_stopped = True
            msg = "the carrier stopped a request before it was sent"
            raise CarrierStoppedError(msg)
        credential = ACTIVE_CREDENTIAL.get() or self._last
        credential.write_header(request.headers)
        return request


# ---------------------------------------------------------------------------
# The search of a reply
# ---------------------------------------------------------------------------


def value_holds_credential(credentials: tuple[Credential, ...], value: object) -> bool:
    """Whether a decoded JSON value holds any of *credentials* in a string, a key or a block of bytes.

    The walk is iterative, so a deeply nested reply cannot exhaust the stack.
    """
    pending: list[object] = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple)):
            pending.extend(item)
        elif isinstance(item, (str, bytes, bytearray)) and any(cred.found_in(item) for cred in credentials):
            return True
    return False


def tool_reply_holds_credential(credentials: tuple[Credential, ...], dumped: object, reply: RawToolReply) -> bool:
    """Whether a call's reply holds a credential: its decoded JSON, its text blocks joined, or a decoded block."""
    if value_holds_credential(credentials, dumped):
        return True
    joined = "".join(block.text for block in reply.blocks if isinstance(block, TextReplyBlock))
    if any(cred.found_in(joined) for cred in credentials):
        return True
    for block in reply.blocks:
        if isinstance(block, BytesReplyBlock):
            data = _decoded(block.data_b64)
            if data is not None and any(cred.found_in(data) for cred in credentials):
                return True
    return False


def warn_withheld(server: str) -> None:
    """Write the one record of a reply withheld for an echo; it names the server and nothing of the reply."""
    _log.warning("mcp server %s: a reply held a credential and was withheld", server)


# ---------------------------------------------------------------------------
# The records of a credentialed connection
# ---------------------------------------------------------------------------


class _CredentialedRecordFilter(logging.Filter):
    """Drops a record made inside a credentialed owner's task; passes every other."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not _IN_CREDENTIALED.get()


_RECORD_FILTER: Final = _CredentialedRecordFilter()


def install_record_filters() -> None:
    """Put the one filter on the logger of each module of :data:`FILTERED_LOGGER_MODULES`, once."""
    for name in FILTERED_LOGGER_MODULES:
        logger = importlib.import_module(name).logger
        if _RECORD_FILTER not in logger.filters:
            logger.addFilter(_RECORD_FILTER)


def mark_credentialed_task() -> None:
    """Mark the running task, and every task it starts after, as a credentialed owner's."""
    _IN_CREDENTIALED.set(True)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _decoded(data_b64: str) -> bytes | None:
    """The bytes a base64 block decodes to, or ``None`` where it is no valid base64."""
    try:
        return base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        return None


def _origin_of(url: Any) -> Origin:
    """The origin of an HTTP library URL: its scheme and host in lower case, and its port or the default."""
    scheme = str(url.scheme).lower()
    port = url.port
    return Origin(scheme, str(url.host).lower(), _DEFAULT_PORTS.get(scheme, 0) if port is None else port)


__all__ = [
    "ACTIVE_CREDENTIAL",
    "ECHO_CALL_DETAIL",
    "ECHO_READ_DETAIL",
    "FILTERED_LOGGER_MODULES",
    "UNFILTERED_LOGGER_MODULES",
    "Carrier",
    "CarrierStoppedError",
    "Origin",
    "install_record_filters",
    "mark_credentialed_task",
    "tool_reply_holds_credential",
    "value_holds_credential",
    "warn_withheld",
]
