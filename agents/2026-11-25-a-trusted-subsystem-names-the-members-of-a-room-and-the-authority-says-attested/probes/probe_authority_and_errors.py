"""Probe 1: Inspect live vfs.authority, vfs.result_errors, and door-token pins on dev@4cfbc4a."""

from __future__ import annotations

import ast
import inspect
import pathlib
import re
from typing import get_args

import vfs
import vfs.authority as auth_mod
from vfs.authority import (
    _DOOR,
    _DOORS,
    _REBUILD_DOORS,
    ANONYMOUS_NAME,
    EVERYONE_NAME,
    GROUP_NAME_PREFIX,
    MAX_PRINCIPAL_ID_LENGTH,
    MAX_SUBJECTS,
    MAX_TOKEN_BYTES,
    SYSTEM_NAME,
    Authority,
    Principal,
    PrincipalKind,
    Provenance,
    _principal_id,
    authority_from_token,
    owner_for,
    owner_key,
)
from vfs.result_errors import KIND_CONTRACTS, ErrorKind, ResultError, classified


def main() -> None:
    print("=== 1. vfs.authority live state ===")
    print("Provenance args:", get_args(Provenance))
    print("PrincipalKind args:", get_args(PrincipalKind))
    print("_DOORS:", _DOORS)
    print("_REBUILD_DOORS:", _REBUILD_DOORS)
    print("MAX_SUBJECTS:", MAX_SUBJECTS)
    print("MAX_PRINCIPAL_ID_LENGTH:", MAX_PRINCIPAL_ID_LENGTH)
    print("MAX_TOKEN_BYTES:", MAX_TOKEN_BYTES)
    print("Reserved constants:", {
        "SYSTEM_NAME": SYSTEM_NAME,
        "ANONYMOUS_NAME": ANONYMOUS_NAME,
        "EVERYONE_NAME": EVERYONE_NAME,
        "GROUP_NAME_PREFIX": GROUP_NAME_PREFIX,
    })
    print("authority_from_token signature:", inspect.signature(authority_from_token))
    print("authority_from_token exported in vfs.__all__:", "authority_from_token" in vfs.__all__)
    print("Provenance exported in vfs.__all__:", "Provenance" in vfs.__all__)

    source = pathlib.Path(auth_mod.__file__).read_text()
    door_occurrences = len(re.findall(r"\b_DOOR\b", source))
    expected_door_occurrences = len(_DOORS) + len(_REBUILD_DOORS) + 2
    print(f"_DOOR occurrences in src/vfs/authority.py: {door_occurrences} (expected {expected_door_occurrences})")

    tree = ast.parse(source)
    edge_sites = [
        node.value.value
        for node in ast.walk(tree)
        if isinstance(node, ast.keyword) and node.arg == "provenance" and isinstance(node.value, ast.Constant)
    ]
    print("Literal provenance= keyword args in authority.py:", edge_sites)

    print("\n=== 2. _principal_id live behavior ===")
    samples: list[object] = [
        "alice",
        "member-7",
        "bridge",
        "x" * MAX_PRINCIPAL_ID_LENGTH,
        "x" * (MAX_PRINCIPAL_ID_LENGTH + 1),
        "caf\u00e9",
        "cafe\u0301",  # NFD vs NFC preserved
        "",
        "   ",
        None,
        42,
        "a\x00b",
        "a\ud800b",
        SYSTEM_NAME,
        ANONYMOUS_NAME,
        EVERYONE_NAME,
        GROUP_NAME_PREFIX,
        "group:eng",
    ]
    for s in samples:
        res = _principal_id(s)
        label = repr(s) if not isinstance(s, str) or len(s) <= 20 else f"str(len={len(s)})"
        print(f"  _principal_id({label}) -> {'OK' if res is not None else 'None'}"
              + (f" (exact={res == s})" if res is not None else ""))

    print("\n=== 3. ErrorKind & classified live state ===")
    for kind in (
        ErrorKind.unauthenticated,
        ErrorKind.permission_denied,
        ErrorKind.authority_budget,
        ErrorKind.invalid,
        ErrorKind.unavailable,
    ):
        contract = KIND_CONTRACTS[kind]
        print(f"  {kind.name}: value={kind.value!r}, phrase={contract.phrase!r}, retry={contract.retry_class.value!r}")

    err_perm = classified(ErrorKind.permission_denied)
    err_budget = classified(ErrorKind.authority_budget)
    err_invalid = classified(ErrorKind.invalid, detail="invalid attested members")
    err_unauth = classified(ErrorKind.unauthenticated)
    err_unavail = classified(ErrorKind.unavailable, detail="invalid stored job caller")
    for label, err in (
        ("permission_denied", err_perm),
        ("authority_budget", err_budget),
        ("invalid_members", err_invalid),
        ("unauthenticated", err_unauth),
        ("invalid_job_caller", err_unavail),
    ):
        assert isinstance(err, ResultError)
        assert (err.path, err.source, err.data) == (None, None, None)
        print(f"  classified({label}): kind={err.kind.value!r}, message={err.message!r}, retryable={err.retryable}")

    print("\n=== 4. Single vs multi-subject ownership & owner_key ===")
    bridge = Principal("bridge", kind="service", scopes=frozenset({"vfs:attest-members"}))
    one = Authority.on_behalf_of({Principal("a")}, actor=bridge, source_identity="bridge")
    two = Authority.on_behalf_of({Principal("a"), Principal("b")}, actor=bridge, source_identity="bridge")
    two_reordered = Authority.on_behalf_of({Principal("b"), Principal("a")}, actor=Principal("bridge", kind="service"))
    print("  one.owner_subject:", one.owner_subject, "owner_for:", owner_for(one))
    print("  two.owner_subject:", two.owner_subject, "owner_for:", owner_for(two))
    print("  owner_key(two) == owner_key(two_reordered):", owner_key(two) == owner_key(two_reordered))
    print("  owner_key(one) != owner_key(two):", owner_key(one) != owner_key(two))


if __name__ == "__main__":
    main()
