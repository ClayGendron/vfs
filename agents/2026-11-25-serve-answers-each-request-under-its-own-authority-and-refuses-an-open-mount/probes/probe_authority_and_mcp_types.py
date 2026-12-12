"""Probe 1: Authority doors, Ruling 35/71 actor derivation, and mcp_types 2.3.0 resource/list serialization."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import mcp_types
import mcp_types.methods
import mcp_types.version
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

from vfs.authority import (
    Authority,
    MAX_PRINCIPAL_ID_LENGTH,
    Principal,
    _principal_id,
    authority_from_token,
)
from vfs.mcp import PyJWTVerifier, TokenVerifier


async def main() -> None:
    print("=== 1. authority_from_token on dev@4cfbc4a ===")
    base = {"iss": "https://idp.example", "aud": "https://vfs.example/mcp", "sub": "alice", "exp": 4_000_000_000}
    a_plain = authority_from_token(base)
    print("plain user:", a_plain)
    assert isinstance(a_plain, Authority)
    print("  actor == sole subject:", a_plain.actor == next(iter(a_plain.subjects)), "provenance:", a_plain.provenance)

    a_svc = authority_from_token({**base, "sub": "room-bot", "kind": "service", "scope": "vfs:attest-members"})
    print("plain service:", a_svc)

    a_act_svc = authority_from_token({**base, "act": {"sub": "agent-1", "kind": "service"}})
    print("act(kind=service):", a_act_svc)

    a_act_default = authority_from_token({**base, "act": {"sub": "agent-1"}})
    print("act(no kind):", a_act_default)

    a_with_cid = authority_from_token({**base, "client_id": "https://claude.ai/oauth/client"})
    print("user + client_id (ignored today):", a_with_cid)
    print("  _principal_id('https://claude.ai/oauth/client'):", repr(_principal_id("https://claude.ai/oauth/client")))
    print("  _principal_id('service:mcp'):", repr(_principal_id("service:mcp")))
    print("  _principal_id('system'):", repr(_principal_id("system")))
    print("  _principal_id('anon'):", repr(_principal_id("anon")))
    print("  _principal_id('*'):", repr(_principal_id("*")))
    print("  _principal_id('group:eng'):", repr(_principal_id("group:eng")))
    print("  _principal_id('a' * 255) len:", len(_principal_id("a" * MAX_PRINCIPAL_ID_LENGTH) or ""))
    print("  _principal_id('a' * 256):", repr(_principal_id("a" * (MAX_PRINCIPAL_ID_LENGTH + 1))))

    print("\n=== 2. Authority.on_behalf_of vs Authority.anonymous invariants ===")
    obo = Authority.on_behalf_of({Principal("alice")}, actor=Principal("service:mcp", kind="service"))
    print("on_behalf_of provenance:", obo.provenance, "owner_subject:", obo.owner_subject)
    try:
        Authority.on_behalf_of({Principal("anon", kind="anonymous")}, actor=Principal("service:mcp", kind="service"))
    except ValueError as exc:
        print("on_behalf_of(anon) refused:", exc)

    print("\n=== 3. PyJWTVerifier + TokenVerifier protocol ===")
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    verifier = PyJWTVerifier(issuer="https://idp.example", audience="https://vfs.example/mcp", public_key=pem)
    print("isinstance(verifier, TokenVerifier):", isinstance(verifier, TokenVerifier))
    tok = jwt.encode({**base, "client_id": "cli-client-42"}, priv, algorithm="RS256")
    verified = await verifier.verify_token(tok)
    print("verified claims keys:", sorted(verified.keys()) if isinstance(verified, dict) else verified)

    print("\n=== 4. mcp_types 2.3.0 resource & list serialization across all 5 revisions ===")
    revisions = mcp_types.version.KNOWN_PROTOCOL_VERSIONS
    print("KNOWN_PROTOCOL_VERSIONS:", revisions)

    cases: list[tuple[str, Any]] = [
        (
            "tools/list",
            mcp_types.ListToolsResult(tools=[], ttl_ms=0, cache_scope="private"),
        ),
        (
            "resources/list",
            mcp_types.ListResourcesResult(resources=[], ttl_ms=0, cache_scope="private"),
        ),
        (
            "resources/templates/list",
            mcp_types.ListResourceTemplatesResult(
                resource_templates=[
                    mcp_types.ResourceTemplate(uri_template="vfs:///{+path}", name="vfs path")
                ],
                ttl_ms=0,
                cache_scope="private",
            ),
        ),
        (
            "resources/read (text)",
            mcp_types.ReadResourceResult(
                contents=[
                    mcp_types.TextResourceContents(uri="vfs:///notes/a.md", text="hello", mime_type="text/markdown")
                ],
                ttl_ms=0,
                cache_scope="private",
            ),
        ),
        (
            "resources/read (empty text, no mime)",
            mcp_types.ReadResourceResult(
                contents=[mcp_types.TextResourceContents(uri="vfs:///empty.txt", text="")],
                ttl_ms=0,
                cache_scope="private",
            ),
        ),
        (
            "resources/read (blob)",
            mcp_types.ReadResourceResult(
                contents=[
                    mcp_types.BlobResourceContents(
                        uri="vfs:///img.bin", blob="+/8hLg==", mime_type="application/octet-stream"
                    )
                ],
                ttl_ms=0,
                cache_scope="private",
            ),
        ),
    ]
    for label, model in cases:
        method = label.split(" ", 1)[0]
        raw = model.model_dump(by_alias=True, mode="json", exclude_none=True)
        print(f"\nMethod {label}: raw keys = {sorted(raw.keys())}")
        for rev in revisions:
            out = mcp_types.methods.serialize_server_result(method, rev, raw)
            keys = sorted(out.keys())
            print(f"  {rev}: keys={keys} ttlMs={out.get('ttlMs')!r} cacheScope={out.get('cacheScope')!r} resultType={out.get('resultType')!r}")


if __name__ == "__main__":
    asyncio.run(main())
