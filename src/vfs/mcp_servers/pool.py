"""The bounds of the connections one server that acts as its caller holds, and the refusal of a caller's own token.

A server connected with a credential store holds one connection for each
caller, at most ``MCP_CALLER_CONNECTIONS`` of them; one no operation has used
for ``MCP_CALLER_IDLE_MS`` is closed by the next operation that looks. The
distinct snapshots of one such server together hold at most
``MCP_POOL_SNAPSHOTS`` times its ``catalogue_bytes``, and one connection's
carrier keeps at most ``MCP_LIVE_CREDENTIALS`` credentials. The figures rest on
no measurement.

The token a served request's caller presented to vfs is never a credential vfs
sends: :func:`forwards_inbound_token` compares a credential with it, and says
so in one record that names the server and nothing else.

This module is not public.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Final

from vfs.credentials import inbound_credential

if TYPE_CHECKING:
    from vfs.credentials import Credential

_log: Final = logging.getLogger(__name__)

MCP_CALLER_CONNECTIONS: Final = 1_024
MCP_CALLER_IDLE_MS: Final = 3_600_000
MCP_POOL_SNAPSHOTS: Final = 16
MCP_LIVE_CREDENTIALS: Final = 64

# The fixed words of a call or a read refused because the server's credential is the caller's own token.
INBOUND_TOKEN_DETAIL: Final = "this server's credential is the token the caller sent, and it is not forwarded"


# ---------------------------------------------------------------------------
# The token a caller sent
# ---------------------------------------------------------------------------


def forwards_inbound_token(server: str, credential: Credential) -> bool:
    """Whether *credential* is the token the current served request's caller presented, logged once if so.

    From Python and over standard streams no request holds a token, and the answer is ``False``.
    """
    inbound = inbound_credential()
    if inbound is None or not credential.same_as(inbound):
        return False
    _log.warning("mcp server %s: its credential is the token the caller sent, and it is not forwarded", server)
    return True


__all__ = [
    "INBOUND_TOKEN_DETAIL",
    "MCP_CALLER_CONNECTIONS",
    "MCP_CALLER_IDLE_MS",
    "MCP_LIVE_CREDENTIALS",
    "MCP_POOL_SNAPSHOTS",
    "forwards_inbound_token",
]
