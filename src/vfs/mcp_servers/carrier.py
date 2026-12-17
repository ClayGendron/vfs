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

This module is not public.
"""

from __future__ import annotations

import contextvars
import logging
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.mcp_servers.transport import ACTIVE_HTTP_OBS, require_mcp_sdk

if TYPE_CHECKING:
    from vfs.credentials import Credential

_log: Final = logging.getLogger(__name__)

# The credential of the operation whose request is being sent, set in the task that sends it.
ACTIVE_CREDENTIAL: Final[contextvars.ContextVar[Credential | None]] = contextvars.ContextVar(
    "vfs_mcp_active_credential", default=None
)
_DEFAULT_PORTS: Final = {"http": 80, "https": 443}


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
        self._origin = _origin_of(require_mcp_sdk().httpx2.URL(url))
        self._last = credential
        self._stopped = False

    @property
    def last(self) -> Credential:
        """The credential an operation last handed the connection; a static server's one credential."""
        return self._last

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
# Internal helpers
# ---------------------------------------------------------------------------


def _origin_of(url: Any) -> Origin:
    """The origin of an HTTP library URL: its scheme and host in lower case, and its port or the default."""
    scheme = str(url.scheme).lower()
    port = url.port
    return Origin(scheme, str(url.host).lower(), _DEFAULT_PORTS.get(scheme, 0) if port is None else port)


__all__ = [
    "ACTIVE_CREDENTIAL",
    "Carrier",
    "CarrierStoppedError",
    "Origin",
]
