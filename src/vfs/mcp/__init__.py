"""The serving edge's optional pieces: the bearer-token verifier and its protocol.

This package needs the ``vfs-py[mcp]`` extra, which brings PyJWT with its
cryptography backend; the core install never imports it. A verifier's
successful result is the only mapping a serving front passes to
:func:`vfs.authority_from_token`. :class:`PyJWTVerifier` accepts either a
single ``public_key`` or a rotating ``public_keys`` sequence or ``kid``
mapping, plus an optional clock-skew ``leeway``::

    from vfs import authority_from_token
    from vfs.mcp import PyJWTVerifier

    verifier = PyJWTVerifier(issuer=ISSUER, audience=RESOURCE, public_key=PEM)
    rotating = PyJWTVerifier(
        issuer=ISSUER,
        audience=RESOURCE,
        public_keys={"k2": NEW_PEM, "k1": OLD_PEM},
        leeway=30,
    )
    verified = await verifier.verify_token(bearer)
    authority = (
        verified
        if isinstance(verified, ResultError)
        else authority_from_token(verified)
    )
"""

from vfs.mcp.auth import PyJWTVerifier, TokenVerifier
from vfs.mcp.serve import HttpTransport, StdioTransport, http_app, serve
from vfs.url import router_from_url

__all__ = [
    "HttpTransport",
    "PyJWTVerifier",
    "StdioTransport",
    "TokenVerifier",
    "http_app",
    "router_from_url",
    "serve",
]
