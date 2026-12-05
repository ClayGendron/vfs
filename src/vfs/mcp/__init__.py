"""The serving edge's optional pieces: the bearer-token verifier and its protocol.

This package needs the ``vfs-py[mcp]`` extra, which brings PyJWT with its
cryptography backend; the core install never imports it. A verifier's
successful result is the only mapping a serving front passes to
:func:`vfs.authority_from_token`::

    from vfs import authority_from_token
    from vfs.mcp import PyJWTVerifier

    verifier = PyJWTVerifier(issuer=ISSUER, audience=RESOURCE, public_key=PEM)
    verified = await verifier.verify_token(bearer)
    authority = (
        verified
        if isinstance(verified, ResultError)
        else authority_from_token(verified)
    )
"""

from vfs.mcp.auth import PyJWTVerifier, TokenVerifier

__all__ = ["PyJWTVerifier", "TokenVerifier"]
