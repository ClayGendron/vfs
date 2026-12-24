"""The answer of a rights verb: typed grants and memberships, and no untyped extra."""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING

import pytest

from vfs import AsyncVirtualFileSystem, Grant, Grants, InMemoryStorage, Membership, RelabelReport
from vfs.authority import Authority
from vfs.paths import Path
from vfs.results import ANSWERS, ErrorKind, Outcome, Rows, Rungs, Severity, classified, refused
from vfs.storage import RUNGS_AT

if TYPE_CHECKING:
    from vfs.ops import Rung

_SYSTEM = Authority.system()
_RIGHTS = ("grant", "revoke", "grants", "set_posture", "add_member", "remove_member")


# ---------------------------------------------------------------------------
# What each rights verb answers
# ---------------------------------------------------------------------------


async def test_the_rights_verbs_answer_typed_rows_and_no_extra() -> None:
    """Breaks if a rights verb carries its rows as an untyped extra again, or answers another type."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await fs.write(path="/docs/a.md", content="a", parents=True, authority=_SYSTEM)).success
    answers = {
        "grant": await fs.grant("/docs", "ann", "read", authority=_SYSTEM),
        "grants": await fs.grants("/docs", authority=_SYSTEM),
        "revoke": await fs.revoke("/docs", "ann", authority=_SYSTEM),
        "set_posture": await fs.set_posture("/docs", "list", authority=_SYSTEM),
        "add_member": await fs.add_member("group:eng", "ann", authority=_SYSTEM),
        "remove_member": await fs.remove_member("group:eng", "ann", authority=_SYSTEM),
    }
    assert set(answers) == set(_RIGHTS)
    for op, answer in answers.items():
        assert ANSWERS[op] is Grants, op
        assert type(answer) is Grants, op
        assert answer.success, (op, answer.error_message)
        assert answer.model_extra == {}, op
        assert not isinstance(answer, Rows) and not hasattr(answer, "rows"), op
    granted = answers["grant"].grants
    assert granted is not None and [type(row) for row in granted] == [Grant]
    assert (granted[0].principal_id, granted[0].path_prefix, granted[0].level) == ("ann", "/docs", "read")
    assert isinstance(granted[0].granted_at, datetime) and granted[0].granted_by is not None
    assert (answers["grant"].members, answers["grant"].relabel) == (None, None)
    listed = answers["grants"].grants
    assert listed is not None and ("ann", "/docs", "read") in [(g.principal_id, g.path_prefix, g.level) for g in listed]
    revoked = answers["revoke"].grants
    assert revoked == (Grant(principal_id="ann", path_prefix="/docs", level=None),)
    postured = answers["set_posture"]
    assert postured.grants is not None and postured.grants[0].level == "list"
    assert type(postured.relabel) is RelabelReport
    added = answers["add_member"].members
    assert added is not None and [type(row) for row in added] == [Membership]
    assert (added[0].principal_id, added[0].group_id) == ("ann", "group:eng")
    assert answers["add_member"].grants is None
    assert answers["remove_member"].members == (Membership(principal_id="ann", group_id="group:eng"),)


def test_a_refusal_of_a_rights_verb_is_an_empty_grants() -> None:
    """Breaks if a refused rights verb answers rows, or a field it did not fill reads as an empty listing."""
    for op in _RIGHTS:
        answer = refused(op, classified(ErrorKind.permission_denied, detail="no"))
        assert type(answer) is Grants, op
        assert (answer.grants, answer.members, answer.relabel, answer.success) == (None, None, None, False), op
    assert set(Grants.model_fields) - set(Outcome.model_fields) == {"grants", "members", "relabel"}


# ---------------------------------------------------------------------------
# Across a mount and a wire
# ---------------------------------------------------------------------------


async def test_a_grant_under_a_mount_names_the_callers_path() -> None:
    """Breaks if a mount's prefix is not put in front of a grant's prefix on the way out."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(InMemoryStorage(), "/m", parents=True)
    assert (await fs.write(path="/m/docs/a.md", content="a", parents=True, authority=_SYSTEM)).success
    granted = await fs.grant("/m/docs", "ann", "read", authority=_SYSTEM)
    assert type(granted) is Grants and granted.success, granted.error_message
    assert granted.grants is not None and [g.path_prefix for g in granted.grants] == ["/m/docs"]
    listed = await fs.grants("/m/docs", authority=_SYSTEM)
    assert listed.grants is not None and {g.path_prefix for g in listed.grants} <= {"/m", "/m/docs"}
    local = Grants(ops=("grants",), grants=(Grant(principal_id="ann", path_prefix="/docs", level="read"),))
    assert local.with_mount("/m").without_mount("/m") == local
    assert local.with_mount("/") == local and local.with_mount("") is local
    # A membership names no path, so a mount leaves it as it is in both directions.
    members = Grants(ops=("add_member",), members=(Membership(principal_id="ann", group_id="group:eng"),))
    assert members.with_mount("/m") == members and members.without_mount("/m") == members
    assert local.without_mount("/") == local


def test_a_refused_rights_verb_prints_its_errors_alone() -> None:
    """Breaks if a refusal prints a table, or a word for no grants, above its error."""
    refusal = refused("grants", classified(ErrorKind.permission_denied, detail="no"))
    assert refusal.to_str() == str(refusal) and refusal.to_str().startswith("ERROR: ")
    assert "No grants" not in refusal.to_str() and "No changes" not in refusal.to_str()


def test_grants_have_no_merge() -> None:
    """Guards: two rights answers merged into one whose grants and members are silently gone."""
    held = Grants(ops=("grants",), grants=(Grant(principal_id="ann", path_prefix="/docs"),))
    for merge in (Grants.merge, Grants.merge_branches):
        with pytest.raises(TypeError, match="a Grants is not merged: a rights verb is answered by one mount"):
            merge([held, held])
    with pytest.raises(TypeError, match="a Grants is not merged"):
        Grants.merge([], op="grants")


def test_a_payload_quarantines_a_bad_grant_and_keeps_the_rest() -> None:
    """Breaks if one malformed grant, member or report from a peer drops the others, or passes without a warning."""
    good = Grant(principal_id="ann", path_prefix="/docs", level="read")
    member = Membership(principal_id="ann", group_id="group:eng")
    payload = Grants(ops=("grants",), grants=(good,), members=(member,)).to_payload()
    no_prefix, no_group = {"principal_id": "bob"}, {"principal_id": "bob"}
    payload["grants"] = [no_prefix, *payload["grants"]]
    payload["members"] = [*payload["members"], no_group]
    payload["relabel"] = {"rows": "many"}
    back = Grants.from_payload(payload)
    assert type(back) is Grants and back.success is True and back.model_extra == {}
    assert (back.grants, back.members, back.relabel) == ((good,), (member,), None)
    assert [(e.kind, e.severity, e.message) for e in back.errors] == [
        (ErrorKind.internal, Severity.warning, "Quarantined malformed grant from peer payload"),
        (ErrorKind.internal, Severity.warning, "Quarantined malformed member from peer payload"),
        (ErrorKind.internal, Severity.warning, "Quarantined malformed relabel report from peer payload"),
    ]
    assert [(e.data or {})["vfs.quarantine"]["item"] for e in back.errors] == [no_prefix, no_group, {"rows": "many"}]
    # A field the verb did not fill stays unfilled, and a listing of nobody stays a listing.
    bare = Grants.from_payload({"ops": ["grant"]})
    assert (bare.grants, bare.members, bare.relabel, bare.errors) == (None, None, None, [])
    assert Grants.from_payload({"ops": ["grants"], "grants": []}).grants == ()
    whole = Grants(ops=("set_posture",), grants=(good,), relabel=RelabelReport(rows=3, statements=2))
    assert Grants.from_payload(whole.to_payload()) == whole


def test_grants_survive_the_payload_and_print_their_table() -> None:
    """Breaks if the wire drops a grant's field or moves it to an extra, or the table loses a column."""
    at = datetime.fromisoformat("2026-12-07T00:00:00+00:00")
    listed = Grants(
        ops=("grants",),
        grants=(Grant(principal_id="ann", path_prefix="/docs", level="read", granted_by="root", granted_at=at),),
    )
    back = Grants.from_payload(listed.to_payload(), strict=True)
    assert back == listed and back.model_extra == {}
    table = listed.to_str().splitlines()
    assert [cell.strip() for cell in table[0].strip("|").split("|")] == [
        "path_prefix",
        "principal_id",
        "level",
        "granted_by",
        "granted_at",
    ]
    assert Grants(ops=("grants",), grants=()).to_str() == "No grants"
    assert Grants(ops=("add_member",), members=()).to_str() == "No members"
    assert Grants(ops=("grant",)).to_str() == "No changes"
    revoked = Grants(ops=("revoke",), grants=(Grant(principal_id="ann", path_prefix="/docs"),))
    assert "none" in revoked.to_str()


def test_rungs_round_trips_and_refuses_merge_and_truth() -> None:
    """Rungs round-trips via JSON with its ordered mapping and refuses merge, length, and truth."""
    mapping: dict[Path, Rung] = {
        Path("/.vfs/bin/publish"): "contribute",
        Path("/.vfs/bin/report"): "read",
        Path("/.vfs/bin/other"): "list",
        Path("/.vfs/mcp/x/tools/t"): "none",
    }
    answered = Rungs(ops=(RUNGS_AT,), rungs=mapping)
    assert answered.success is True
    assert not isinstance(answered, Rows) and not hasattr(answered, "rows")
    with pytest.raises(TypeError):
        len(answered)  # ty: ignore[invalid-argument-type]
    back = Rungs.from_payload(json.loads(answered.to_json()))
    assert type(back) is Rungs and back == answered and back.model_extra == {}
    assert back.rungs is not None
    assert list(back.rungs.items()) == list(mapping.items())
    assert all(type(key) is Path for key in back.rungs)
    strict_back = Rungs.from_payload(answered.to_payload(), strict=True)
    assert strict_back == answered

    empty = Rungs(ops=(RUNGS_AT,), rungs={})
    assert Rungs.from_payload(json.loads(empty.to_json())).rungs == {}

    failed = refused(RUNGS_AT, classified(ErrorKind.backend_unavailable, detail="down"), answer=Rungs)
    assert type(failed) is Rungs and failed.success is False and failed.rungs is None
    assert failed.ops == (RUNGS_AT,)
    assert Rungs.from_payload(json.loads(failed.to_json())).rungs is None

    for merge in (Rungs.merge, Rungs.merge_branches):
        with pytest.raises(TypeError, match="Rungs"):
            merge([answered, answered])
    with pytest.raises(TypeError, match="Rungs"):
        Rungs.merge([], op=RUNGS_AT)
    with pytest.raises(TypeError):
        bool(answered)
    with pytest.raises(TypeError):
        bool(failed)

    malformed = Rungs.from_payload({"ops": [RUNGS_AT], "rungs": {"/.vfs/bin/a": "superadmin"}})
    assert type(malformed) is Rungs and malformed.success is False and malformed.rungs is None
    assert [e.kind for e in malformed.failures] == [ErrorKind.internal]
