"""Probe 3: Prototype authority_from_attestation + inspect mcp_types==2.3.0 RequestParamsMeta & ErrorData."""

from __future__ import annotations

import json
from collections.abc import Mapping

import mcp_types
from mcp_types import (
    INVALID_PARAMS,
    CallToolRequest,
    DiscoverRequest,
    ErrorData,
    InitializeRequest,
    JSONRPCError,
    ListResourcesRequest,
    ListResourceTemplatesRequest,
    ListToolsRequest,
    ReadResourceRequest,
    RequestParamsMeta,
)

from vfs.authority import (
    _DOOR,
    MAX_PRINCIPAL_ID_LENGTH,
    MAX_SUBJECTS,
    Authority,
    Narrowing,
    Principal,
    _principal_id,
    authority_from_token,
)
from vfs.result_errors import ErrorKind, ResultError, classified

ATTEST_MEMBERS_SCOPE = "vfs:attest-members"
ATTEST_MEMBERS_META_KEY = "dev.vfs/members"
INVALID_ATTESTED_MEMBERS = "invalid attested members"


def prototype_authority_from_token_with_default_actor(
    claims: Mapping[str, object],
    *,
    default_actor: Principal | None = None,
) -> Authority | ResultError:
    """Simulate Milestone 1.4 Decision 5's default_actor extension to authority_from_token."""
    base = authority_from_token(claims)
    if isinstance(base, ResultError) or default_actor is None:
        return base
    if "act" in claims:
        return base
    (subject,) = base.subjects
    if subject.kind == "user":
        return Authority(
            subjects=base.subjects,
            actor=default_actor,
            provenance="edge",
            narrowing=base.narrowing,
            source_identity=base.source_identity,
            door=_DOOR,
        )
    return base


def prototype_authority_from_attestation(
    service: Authority,
    members: object,
    *,
    visit_counter: list[int] | None = None,
) -> Authority | ResultError:
    """Prototype of the Decision 2-4 pure attestation door."""
    if (
        not isinstance(service, Authority)
        or service.provenance != "edge"
        or service.actor.kind != "service"
        or service.subjects != frozenset({service.actor})
        or service.source_identity != service.actor.sub
        or ATTEST_MEMBERS_SCOPE not in service.actor.scopes
    ):
        return classified(ErrorKind.permission_denied)

    if not isinstance(members, list):
        return classified(ErrorKind.invalid, detail=INVALID_ATTESTED_MEMBERS)
    if len(members) == 0:
        return classified(ErrorKind.invalid, detail=INVALID_ATTESTED_MEMBERS)
    if len(members) > MAX_SUBJECTS:
        return classified(ErrorKind.authority_budget)

    seen: dict[str, None] = {}
    actor_sub = service.actor.sub
    for item in members:
        if visit_counter is not None:
            visit_counter[0] += 1
        sub = _principal_id(item)
        if sub is None or sub == actor_sub:
            return classified(ErrorKind.invalid, detail=INVALID_ATTESTED_MEMBERS)
        seen[sub] = None

    subjects = frozenset(Principal(sub) for sub in seen)
    # Note: on dev@4cfbc4a Provenance Literal doesn't include "attested" yet,
    # while runtime Authority.__post_init__ checks provenance == "system" only.
    return Authority(
        subjects=subjects,
        actor=service.actor,
        provenance="attested",  # type: ignore[arg-type]
        narrowing=service.narrowing,
        source_identity=service.source_identity,
        door=_DOOR,
    )


def main() -> None:
    print("=== 1. Milestone 1.4 default_actor compatibility check ===")
    mcp_actor = Principal("service:mcp", kind="service")
    direct_service = prototype_authority_from_token_with_default_actor(
        {"iss": "https://idp.test", "aud": "https://vfs.test/mcp", "exp": 4_000_000_000,
         "sub": "bridge", "kind": "service", "scope": f"read {ATTEST_MEMBERS_SCOPE}"},
        default_actor=mcp_actor,
    )
    assert isinstance(direct_service, Authority)
    print("  direct service under default_actor:",
          f"actor={direct_service.actor.sub}({direct_service.actor.kind})",
          f"subjects={direct_service.subject_names}",
          f"actor_scopes={sorted(direct_service.actor.scopes)}",
          f"provenance={direct_service.provenance}",
          f"subjects=={{actor}}={direct_service.subjects == frozenset({direct_service.actor})}")

    user_with_scope = prototype_authority_from_token_with_default_actor(
        {"iss": "https://idp.test", "aud": "https://vfs.test/mcp", "exp": 4_000_000_000,
         "sub": "alice", "kind": "user", "scope": ATTEST_MEMBERS_SCOPE},
        default_actor=mcp_actor,
    )
    assert isinstance(user_with_scope, Authority)
    print("  user with scope under default_actor:",
          f"actor={user_with_scope.actor.sub}({user_with_scope.actor.kind})",
          f"subjects={user_with_scope.subject_names}",
          f"actor_scopes={sorted(user_with_scope.actor.scopes)}")

    delegated_same_id = prototype_authority_from_token_with_default_actor(
        {"iss": "https://idp.test", "aud": "https://vfs.test/mcp", "exp": 4_000_000_000,
         "sub": "bridge", "kind": "service", "scope": ATTEST_MEMBERS_SCOPE,
         "act": {"sub": "bridge", "kind": "service"}},
        default_actor=mcp_actor,
    )
    assert isinstance(delegated_same_id, Authority)
    print("  delegated same-id service:",
          f"actor={delegated_same_id.actor.sub}",
          f"actor_scopes={sorted(delegated_same_id.actor.scopes)}",
          f"subjects=={{actor}}={delegated_same_id.subjects == frozenset({delegated_same_id.actor})}")

    print("\n=== 2. Prototype authority_from_attestation eligibility & precedence ===")
    attested_ab = prototype_authority_from_attestation(direct_service, ["b", "a", "a"])
    assert isinstance(attested_ab, Authority)
    print("  valid ['b', 'a', 'a'] ->",
          f"provenance={attested_ab.provenance}",
          f"actor={attested_ab.actor}",
          f"subjects={attested_ab.subject_names}",
          f"source_identity={attested_ab.source_identity}",
          f"subject_kinds={sorted({p.kind for p in attested_ab.subjects})}",
          f"subject_scopes={sorted({s for p in attested_ab.subjects for s in p.scopes})}")

    ineligible_cases = {
        "user-with-scope": user_with_scope,
        "delegated-same-id": delegated_same_id,
        "service-without-scope": authority_from_token({"sub": "bridge", "kind": "service"}),
        "service-case-lookalike": authority_from_token({"sub": "bridge", "kind": "service", "scope": "vfs:Attest-Members"}),
        "service-prefix-lookalike": authority_from_token({"sub": "bridge", "kind": "service", "scope": "vfs:attest-members:all"}),
        "constructed-service": Authority.of(Principal("bridge", kind="service", scopes=frozenset({ATTEST_MEMBERS_SCOPE})), source_identity="bridge"),
        "anonymous": Authority.anonymous(),
        "system": Authority.system(),
        "already-attested": attested_ab,
    }
    for name, caller in ineligible_cases.items():
        assert isinstance(caller, Authority)
        # Pass malformed AND oversize data to verify eligibility precedes list validation
        for bad_input in (None, ["x"] * (MAX_SUBJECTS + 1), ["system"]):
            res = prototype_authority_from_attestation(caller, bad_input)
            assert res == classified(ErrorKind.permission_denied), (name, bad_input, res)
    print(f"  All {len(ineligible_cases)} ineligible caller classes returned permission_denied even on bad/oversize lists: OK")

    print("\n=== 3. Prototype authority_from_attestation list validation & budget ===")
    visits = [0]
    over_dups = prototype_authority_from_attestation(direct_service, ["a"] * (MAX_SUBJECTS + 1), visit_counter=visits)
    assert over_dups == classified(ErrorKind.authority_budget)
    assert visits[0] == 0
    print(f"  65 duplicate 'a's -> {over_dups.kind.value}, item visits={visits[0]} (checked before dedup/scan)")

    at_bound_dups = prototype_authority_from_attestation(direct_service, ["a"] * MAX_SUBJECTS)
    assert isinstance(at_bound_dups, Authority) and at_bound_dups.subject_names == ("a",)
    print(f"  64 duplicate 'a's -> admitted, subjects={at_bound_dups.subject_names}, owner_subject={at_bound_dups.owner_subject}")

    bad_lists: dict[str, object] = {
        "null": None,
        "empty": [],
        "string": "alice",
        "dict": {"members": ["a"]},
        "tuple": ("a",),
        "int-item": ["a", 1],
        "obj-item": [{"sub": "a"}],
        "self-id": ["a", "bridge"],
        "system-id": ["system"],
        "anon-id": ["anon"],
        "everyone-id": ["*"],
        "group-prefix": ["group:"],
        "group-id": ["group:eng"],
        "blank": ["   "],
        "nul": ["a\x00b"],
        "surrogate": ["a\ud800b"],
        "over-long": ["x" * (MAX_PRINCIPAL_ID_LENGTH + 1)],
    }
    expected_bad = classified(ErrorKind.invalid, detail=INVALID_ATTESTED_MEMBERS)
    for name, payload in bad_lists.items():
        res = prototype_authority_from_attestation(direct_service, payload)
        assert res == expected_bad, (name, res)
    print(f"  All {len(bad_lists)} bad shapes returned identical {expected_bad.kind.value!r} ({expected_bad.message!r}): OK")

    # Unicode NFC vs NFD spelling preserved
    nfc_nfd = prototype_authority_from_attestation(direct_service, ["caf\u00e9", "cafe\u0301"])
    assert isinstance(nfc_nfd, Authority) and len(nfc_nfd.subjects) == 2
    print("  Unicode spelling preserved (NFC != NFD):", nfc_nfd.subject_names)

    print("\n=== 4. mcp_types==2.3.0 params._meta & ErrorData checks ===")
    request_payloads = [
        ("tools/call", CallToolRequest, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "read", "arguments": {"path": "/shared.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"], "progressToken": "p1"}},
        }),
        ("tools/call (null meta key)", CallToolRequest, {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "read", "arguments": {"path": "/shared.txt"}, "_meta": {ATTEST_MEMBERS_META_KEY: None}},
        }),
        ("tools/list", ListToolsRequest, {
            "jsonrpc": "2.0", "id": 3, "method": "tools/list",
            "params": {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
        }),
        ("resources/list", ListResourcesRequest, {
            "jsonrpc": "2.0", "id": 4, "method": "resources/list",
            "params": {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
        }),
        ("resources/templates/list", ListResourceTemplatesRequest, {
            "jsonrpc": "2.0", "id": 5, "method": "resources/templates/list",
            "params": {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
        }),
        ("resources/read", ReadResourceRequest, {
            "jsonrpc": "2.0", "id": 6, "method": "resources/read",
            "params": {"uri": "vfs:///shared.txt", "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
        }),
        ("server/discover", DiscoverRequest, {
            "jsonrpc": "2.0", "id": 7, "method": "server/discover",
            "params": {"_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]}},
        }),
        ("initialize", InitializeRequest, {
            "jsonrpc": "2.0", "id": 8, "method": "initialize",
            "params": {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "room-bot", "version": "1.0"},
                "_meta": {ATTEST_MEMBERS_META_KEY: ["a", "b"]},
            },
        }),
    ]
    for label, cls, raw in request_payloads:
        parsed = cls.model_validate(raw)
        meta = parsed.params.meta if parsed.params is not None else None
        key_present = meta is not None and ATTEST_MEMBERS_META_KEY in meta
        val = meta[ATTEST_MEMBERS_META_KEY] if key_present else "<ABSENT>"
        print(f"  {label:28s} -> meta type={type(meta).__name__}, present={key_present}, value={val!r}")

    # Check ErrorData / JSONRPCError serialization for Layer 2 refusals
    for label, err in (
        ("unauthenticated", classified(ErrorKind.unauthenticated)),
        ("permission_denied", classified(ErrorKind.permission_denied)),
        ("authority_budget", classified(ErrorKind.authority_budget)),
        ("invalid_members", classified(ErrorKind.invalid, detail=INVALID_ATTESTED_MEMBERS)),
    ):
        ed = ErrorData(code=INVALID_PARAMS, message=err.message, data={"kind": err.kind.value})
        rpc = JSONRPCError(jsonrpc="2.0", id=1, error=ed)
        dumped = json.loads(rpc.model_dump_json())
        print(f"  JSONRPCError({label}): {dumped['error']}")


if __name__ == "__main__":
    main()
