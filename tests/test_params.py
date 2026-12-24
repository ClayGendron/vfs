"""Ingress type gates: the params table's drift guard, the per-verb garbage
matrix (invalid, parameter named, zero dispatch), and the precedence pins."""

from __future__ import annotations

import inspect
from collections import UserList
from typing import TYPE_CHECKING, Any, cast, get_args

import pytest

import vfs.params as params_mod
import vfs.steps as steps_mod
from tests.base.test_authority import ALICE, CALLS
from tests.support.base_doubles import RecorderFS, RecorderStorage
from vfs.base import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.ops import (
    ALL_OPS,
    DEVELOPER_OPS,
    EXEC_OPS,
    KEYED_OPS,
    MUTATING_OPS,
    RUNGS,
    TRAVERSE_DEPTH_DEFAULT,
    TRAVERSE_LIMIT_DEFAULT,
    WRITE_GATED_OPS,
)
from vfs.params import GRANTABLE, INT_CEILING, PARAMS, POSTURES, RULES, ParamKind, ParamSpec, param_violation
from vfs.results import ErrorKind, ResultError, Run, classified
from vfs.results.render import _PARENTS_OPS
from vfs.session import AsyncSession
from vfs.session_guard import GuardedVerbs, SessionGuard
from vfs.storage.backends.database.backend import DatabaseStorage
from vfs.storage.grants import GRANTABLE_LEVELS, Posture
from vfs.sync import Session, VirtualFileSystem
from vfs.tool_context import AsyncToolContext, ToolContext, VerbHost
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Iterator

    from vfs.ops import Op

# ----------------------------------------------------------------------
# drift — the table and the public surface may never diverge
# ----------------------------------------------------------------------


def test_table_covers_every_op() -> None:
    assert set(PARAMS) == ALL_OPS
    assert set(RULES) <= ALL_OPS


def test_every_verb_signature_matches_the_table() -> None:
    for op, specs in PARAMS.items():
        verb = getattr(AsyncVirtualFileSystem, op)
        sig_names = {name for name in inspect.signature(verb).parameters if name != "self"}
        table_names = {spec.name for spec in specs}
        assert sig_names == table_names, f"{op}: drift on {sig_names ^ table_names}"


@pytest.mark.parametrize("op", sorted(ALL_OPS))
async def test_a_verb_hands_its_gate_each_argument_of_its_signature_under_its_own_name(
    op: Op, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Breaks if a verb's call dict drops a parameter, renames one, adds one, or holds another's value.

    The dict is written by hand in each verb and is what a policy's step is built from, so it is read
    where the verb hands it to the gate and held to the verb's own signature and to the table.
    """
    handed: list[tuple[str, dict[str, object]]] = []

    def stop_at_the_gate(_self: AsyncVirtualFileSystem, gated: str, /, **params: object) -> ResultError:
        handed.append((gated, params))
        return classified(ErrorKind.invalid, detail="stopped at the gate")

    monkeypatch.setattr(AsyncVirtualFileSystem, "_gate_params", stop_at_the_gate)
    fs = RecorderFS()
    names = [name for name in inspect.signature(getattr(AsyncVirtualFileSystem, op)).parameters if name != "self"]
    given = {name: object() for name in names}
    answer = await getattr(fs, op)(**given)
    assert [error.kind for error in answer.errors] == [ErrorKind.invalid]
    assert fs.calls == []
    ((gated, params),) = handed
    assert gated == op
    assert sorted(params) == sorted(names) == sorted(spec.name for spec in PARAMS[op])
    assert [name for name in names if params[name] is not given[name]] == []


def test_value_checkers_table_covers_every_param_kind() -> None:
    expected = frozenset(get_args(ParamKind))
    assert frozenset(params_mod._VALUE_CHECKERS) == expected


def test_require_all_param_kinds_refuses_incomplete_table() -> None:
    with pytest.raises(ValueError, match="ParamKind"):
        params_mod.require_all_param_kinds("test", {k: v for k, v in params_mod._VALUE_CHECKERS.items() if k != "str"})


def test_check_value_refuses_unknown_param_kind() -> None:
    bad_spec = ParamSpec(name="mystery", kind=cast("Any", "unknown_kind"))
    with pytest.raises(ValueError, match="unknown_kind"):
        params_mod._check_value("read", bad_spec, "anything")


def test_step_field_conversion_refuses_unknown_param_kind() -> None:
    bad_spec = ParamSpec(name="mystery", kind=cast("Any", "unknown_kind"))
    with pytest.raises(AssertionError):
        steps_mod._convert_field(bad_spec, "mystery", "anything")


@pytest.mark.parametrize("kind", ["str", "bytes", "int", "bool", "vid", "authority", "request_key", "version_key"])
def test_step_field_conversion_keeps_a_scalar_kinds_value(kind: ParamKind) -> None:
    value = object()
    assert steps_mod._convert_field(ParamSpec(name="value", kind=kind), "value", value) is value


def test_parents_hint_ops_match_params_table() -> None:
    """Pin ``vfs.results.render._PARENTS_OPS`` to every verb in ``PARAMS`` accepting ``parents``."""
    expected = frozenset(op for op, specs in PARAMS.items() if any(spec.name == "parents" for spec in specs))
    assert expected == _PARENTS_OPS


def test_the_version_preconditions_are_gone_from_every_face_and_the_table() -> None:
    """A version alone names no file, so no face offers it as a precondition."""
    gone = {"if_version", "if_versions"}
    assert all(gone.isdisjoint(spec.name for spec in specs) for specs in PARAMS.values())
    for face in (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session):
        for op in PARAMS:
            verb = getattr(face, op, None)
            if verb is not None:
                assert gone.isdisjoint(inspect.signature(verb).parameters), (face.__name__, op)
    assert {spec.name for spec in PARAMS["write"]} >= {"if_vid", "if_vids", "if_absent"}


def test_columns_is_annotated_alike_on_every_face() -> None:
    """Breaks if one face's type is narrower than the shapes the gate admits, which a type checker then refuses."""
    faces = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session, VerbHost, AsyncToolContext, ToolContext)
    taking = [op for op, specs in PARAMS.items() if any(spec.name == "columns" for spec in specs)]
    assert len(taking) == 8
    for op in taking:
        for face in faces:
            annotation = inspect.signature(getattr(face, op)).parameters["columns"].annotation
            assert annotation == "AbstractSet[str] | Sequence[str] | None", (face.__name__, op)


_THE_ELEVEN = frozenset(
    {"write", "edit", "mkdir", "delete", "restore", "copy", "move", "mkedge", "rmedge", "grant", "revoke"}
)
_ROUTER_FACES = (AsyncVirtualFileSystem, VirtualFileSystem)
_SESSION_FACES = (AsyncSession, Session)


def test_request_key_matches_the_keyed_set_on_every_face() -> None:
    """Breaks if one face, one verb or the table drops ``request_key`` or adds it where it does not belong."""
    assert KEYED_OPS == _THE_ELEVEN
    assert {"set_posture", "run", "exec"}.isdisjoint(KEYED_OPS)
    assert KEYED_OPS <= WRITE_GATED_OPS
    assert KEYED_OPS.isdisjoint(DEVELOPER_OPS)
    with_key = without_key = 0
    for face in (*_ROUTER_FACES, *_SESSION_FACES):
        assert "request_key" not in inspect.signature(face.cli).parameters, face.__name__
        for op in ALL_OPS:
            names = list(inspect.signature(getattr(face, op)).parameters)
            if op not in KEYED_OPS:
                assert "request_key" not in names, (face.__name__, op)
                without_key += 1
                continue
            with_key += 1
            param = inspect.signature(getattr(face, op)).parameters["request_key"]
            assert param.kind is inspect.Parameter.KEYWORD_ONLY, (face.__name__, op)
            assert param.default is None and param.annotation == "str | None", (face.__name__, op)
            follower = "authority" if face in _ROUTER_FACES else None
            at = names.index("request_key")
            assert (names[at + 1] if at + 1 < len(names) else None) == follower, (face.__name__, op)
    assert with_key == 44
    assert without_key == 4 * len(ALL_OPS) - 44 == 68
    for op, specs in PARAMS.items():
        names = [spec.name for spec in specs]
        if op not in KEYED_OPS:
            assert "request_key" not in names, op
            continue
        spec = specs[names.index("request_key")]
        assert (spec.kind, spec.nullable, spec.required, spec.default) == ("request_key", True, False, None), op
        assert names[names.index("request_key") + 1] == "authority", op


def test_the_filing_keyword_sits_on_the_twelve_changing_methods_of_a_storage_and_on_no_face() -> None:
    """Breaks if a changing storage method loses ``filing``, another method gains it, or a face offers it."""
    for op in ALL_OPS - EXEC_OPS:
        names = inspect.signature(getattr(DatabaseStorage, op)).parameters
        if op not in MUTATING_OPS:
            assert "filing" not in names, op
            continue
        param = names["filing"]
        assert param.kind is inspect.Parameter.KEYWORD_ONLY, op
        assert param.default is None and param.annotation == "Filing | None", op
    assert len(MUTATING_OPS) == 12
    for face in (*_ROUTER_FACES, *_SESSION_FACES):
        for op in ALL_OPS:
            assert "filing" not in inspect.signature(getattr(face, op)).parameters, (face.__name__, op)
    assert all(spec.name != "filing" for specs in PARAMS.values() for spec in specs)


GUARDED = ("read", "write", "edit", "delete", "move", "copy", "chmod", "restore", "accept_body")
PRECONDITIONS = frozenset({"if_vid", "if_vids", "if_dest_vid", "if_dest_vids"})
GIVEN = frozenset({"write", "delete", "move", "copy"})
"""The verbs a caller of the guard may give a vid of its own, for the one path a call names."""


@pytest.mark.parametrize("op", GUARDED)
def test_a_guarded_verb_takes_the_kernels_arguments_but_the_preconditions_it_fills(op: str) -> None:
    def shape(owner: type, *, without: frozenset[str] | set[str]) -> list[tuple[str, object, object]]:
        taken = inspect.signature(getattr(owner, op)).parameters.values()
        return [(each.name, each.default, each.kind) for each in taken if each.name not in without]

    filled = {"if_vids", "if_dest_vids"} if op in GIVEN else PRECONDITIONS
    assert shape(SessionGuard, without=set()) == shape(AsyncVirtualFileSystem, without=filled)
    session = shape(AsyncSession, without=set())
    assert session == shape(AsyncVirtualFileSystem, without=PRECONDITIONS | {"authority"})
    assert PRECONDITIONS.isdisjoint(name for name, _, _ in session)
    protocol = [each.name for each in inspect.signature(getattr(GuardedVerbs, op)).parameters.values()]
    assert protocol == [name for name, _, _ in shape(AsyncVirtualFileSystem, without=set())]


def test_the_traverse_signature_defaults_equal_the_table_defaults() -> None:
    # The gate never substitutes a ParamSpec default; the verb's own
    # signature carries it, so the two must agree or the wire and the
    # in-process caller see different walks.
    signature = inspect.signature(AsyncVirtualFileSystem.traverse).parameters
    for spec in PARAMS["traverse"]:
        if spec.default is not None and spec.name in signature:
            assert signature[spec.name].default == spec.default, spec.name
    assert signature["depth"].default == 1 and signature["limit"].default == 128
    assert (TRAVERSE_DEPTH_DEFAULT, TRAVERSE_LIMIT_DEFAULT) == (1, 128)


def test_the_grant_choices_derive_from_the_ladder() -> None:
    # A posture takes every rung; a grant every rung but none.
    assert POSTURES == frozenset(get_args(Posture)) == frozenset(RUNGS)
    assert GRANTABLE == frozenset(GRANTABLE_LEVELS) == POSTURES - {"none"}
    assert {"open", "shared", "private"}.isdisjoint(POSTURES)
    assert param_violation("set_posture", {"path": "/", "posture": "private"}) is not None
    assert param_violation("set_posture", {"path": "/", "posture": "list"}) is None
    assert param_violation("grant", {"path": "/", "principal": "bob", "level": "none"}) is not None
    assert param_violation("grant", {"path": "/", "principal": "bob", "level": "contribute"}) is None


def test_every_int_channel_enforces_the_shared_ceiling() -> None:
    # The seam sweep: no int channel is unbounded above, so no value
    # the gate admits can overflow an FFI or SQL integer downstream.
    swept = 0
    for op, specs in PARAMS.items():
        for spec in specs:
            if spec.kind != "int":
                continue
            swept += 1
            assert spec.maximum == INT_CEILING, (op, spec.name)
            at_max = param_violation(op, {spec.name: INT_CEILING})
            assert at_max is None or spec.name not in at_max, (op, spec.name, at_max)
            over = param_violation(op, {spec.name: INT_CEILING + 1})
            assert over is not None and spec.name in over and str(INT_CEILING) in over
    assert swept == 13


def test_violation_messages_name_the_parameter() -> None:
    # The invalid KindContract's hint is "fix the flagged parameter" —
    # every type/domain refusal must say which one.
    assert param_violation("tree", {"max_depth": "2"}) == (
        "tree max_depth must be an integer >= 1 and <= 2147483647, got '2'"
    )
    assert param_violation("grep", {"case_mode": "bogus", "pattern": "x"}) == (
        "grep case_mode must be one of ['insensitive', 'sensitive', 'smart'], got 'bogus'"
    )
    assert param_violation("exec", {"path": "/t", "arguments": 5}) == "exec arguments must be a dict, got int"
    assert param_violation("write", {"path": "/f", "data": "x"}) == "write data must be bytes, got str"
    assert param_violation("write", {"path": "/f", "data": b"x"}) is None
    vid = "0123456789abcdef0123"
    must = "the 20 characters a result carries"
    assert param_violation("write", {"path": "/f", "content": "x", "if_vid": 7}) == (
        f"write if_vid must be a vid, {must}, got int"
    )
    assert param_violation("write", {"path": "/f", "content": "x", "if_vid": "x" * 40}) == (
        f"write if_vid must be a vid, {must}, got {'x' * 32!r}"
    )
    assert param_violation("write", {"path": "/f", "content": "x", "if_vid": vid.upper()}) == (
        f"write if_vid must be a vid, {must}, got {vid.upper()!r}"
    )
    assert param_violation("write", {"entries": [], "if_vids": {"/f": 0}}) == (
        f"write if_vids values must be vids, {must}, got int"
    )
    assert (
        param_violation("write", {"entries": [], "if_vids": {7: vid}}) == "write if_vids keys must be strings, got int"
    )
    assert param_violation("write", {"entries": [], "if_vids": ["/f"]}) == (
        "write if_vids must be a mapping of paths to vids, got list"
    )
    assert param_violation("write", {"entries": [], "if_vids": {"/f": vid, "/g": ABSENT}}) is None
    assert param_violation("write", {"path": "/f", "content": "x", "if_vid": ABSENT}) is None
    assert param_violation("write", {"entries": [], "if_vid": vid}) == (
        "write takes if_vid with path, and if_vids with entries"
    )
    assert param_violation("write", {"path": "/f", "content": "x", "if_vids": {"/f": vid}}) == (
        "write takes if_vid with path, and if_vids with entries"
    )
    absent = "write if_absent=True takes no if_vid or if_vids: an absent file has no vid"
    assert param_violation("write", {"path": "/f", "content": "x", "if_absent": True, "if_vid": vid}) == absent
    assert param_violation("write", {"entries": [], "if_absent": True, "if_vids": {"/f": vid}}) == absent
    assert param_violation("write", {"path": "/f", "content": "x", "if_absent": False, "if_vid": vid}) is None
    edit_forms = "edit takes if_vid with path, and if_vids with paths"
    assert param_violation("edit", {"path": "/f", "old": "a", "new": "b", "if_vid": vid}) is None
    assert param_violation("edit", {"paths": [], "edits": [], "if_vids": {"/f": ABSENT}}) is None
    assert param_violation("edit", {"paths": [], "edits": [], "if_vid": vid}) == edit_forms
    assert param_violation("edit", {"path": "/f", "old": "a", "new": "b", "if_vids": {"/f": vid}}) == edit_forms
    assert param_violation("edit", {"path": "/f", "old": "a", "new": "b", "if_vid": 3}) == (
        f"edit if_vid must be a vid, {must}, got int"
    )
    for op, single, batch in (
        ("delete", {"path": "/f"}, {"paths": []}),
        ("restore", {"path": "/f"}, {"paths": []}),
        ("move", {"src": "/f", "dest": "/g"}, {"moves": []}),
        ("copy", {"src": "/f", "dest": "/g"}, {"copies": []}),
    ):
        noun = "src and dest" if op in ("move", "copy") else "path"
        batch_name = "moves" if op == "move" else "copies" if op == "copy" else "paths"
        forms = f"{op} takes if_vid with {noun}, and if_vids with {batch_name}"
        assert param_violation(op, {**single, "if_vid": vid}) is None
        assert param_violation(op, {**batch, "if_vids": {"/f": ABSENT}}) is None
        assert param_violation(op, {**batch, "if_vid": vid}) == forms
        assert param_violation(op, {**single, "if_vids": {"/f": vid}}) == forms
        assert param_violation(op, {**single, "if_vid": 3}) == f"{op} if_vid must be a vid, {must}, got int"
        if op in ("move", "copy"):
            dest_forms = f"{op} takes if_dest_vid with src and dest, and if_dest_vids with {batch_name}"
            assert param_violation(op, {**single, "replace": True, "if_dest_vid": vid}) is None
            assert param_violation(op, {**batch, "replace": True, "if_dest_vids": {"/g": ABSENT}}) is None
            assert param_violation(op, {**batch, "replace": True, "if_dest_vid": vid}) == dest_forms
            assert param_violation(op, {**single, "replace": True, "if_dest_vids": {"/g": vid}}) == dest_forms
            assert (
                param_violation(op, {**single, "replace": True, "if_dest_vid": 3})
                == f"{op} if_dest_vid must be a vid, {must}, got int"
            )
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "if_vid": ABSENT}) == (
        "write takes append or if_absent, not both: an append to an absent path already creates it"
    )
    assert param_violation("write", {"entries": [], "append": True}) == (
        "write append=True takes one file: path with content or data"
    )
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "if_absent": True}) == (
        "write takes append or if_absent, not both: an append to an absent path already creates it"
    )
    # A flag that is left out is a flag that is off, as on a call that arrives without its defaults.
    assert param_violation("write", {"path": "/f", "content": "x", "append": True}) is None
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "if_vid": "0" * 20}) is None
    assert param_violation("write", {"path": "/f", "content": "x", "if_absent": True}) is None


def test_chmod_requires_a_boolean_executable() -> None:
    assert param_violation("chmod", {"path": "/f", "executable": True}) is None
    assert param_violation("chmod", {"path": "/f", "executable": False}) is None
    assert param_violation("chmod", {"path": "/f", "executable": None}) == "chmod executable is required"
    assert param_violation("chmod", {"path": "/f", "executable": 1}) == "chmod executable must be a boolean, got int"
    assert param_violation("chmod", {"executable": True}) == "Exactly one of path or paths must be provided"


def test_write_refuses_executable_with_entries() -> None:
    assert param_violation("write", {"path": "/f", "content": "x", "executable": True}) is None
    assert param_violation("write", {"entries": [], "executable": False}) == (
        "write takes executable with path; an entry states its own"
    )
    assert param_violation("write", {"path": "/f", "content": "x", "executable": "yes"}) == (
        "write executable must be a boolean, got str"
    )


def test_write_refuses_executable_with_append() -> None:
    words = "an append keeps the file's executable bit; chmod sets it"
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "executable": True}) == words
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "executable": False}) == words
    assert param_violation("write", {"path": "/f", "content": "x", "append": True, "executable": None}) is None


# ----------------------------------------------------------------------
# the garbage matrix — wrong type, bounds, bogus enum, truthy non-bool
# ----------------------------------------------------------------------

GARBAGE = [
    ("read-columns", lambda fs: fs.read("/f.txt", columns=123)),
    ("read-non-str-column-item", lambda fs: fs.read("/f.txt", columns=frozenset({"path", 7}))),
    ("read-authority", lambda fs: fs.read("/f.txt", authority=123)),
    ("read-both-targets", lambda fs: fs.read("/f.txt", paths=[])),
    ("stat-both-targets", lambda fs: fs.stat("/f.txt", paths=[])),
    ("ls-both-targets", lambda fs: fs.ls("/f.txt", paths=[])),
    ("read-str-paths", lambda fs: fs.read(paths="/f.txt")),
    ("stat-non-str-path-item", lambda fs: fs.stat(paths=["/f.txt", 1])),
    ("ls-paged-batch", lambda fs: fs.ls(paths=["/d"], limit=1)),
    ("tree-bool-depth", lambda fs: fs.tree("/", max_depth=True)),
    ("tree-str-depth", lambda fs: fs.tree("/", max_depth="2")),
    ("tree-missing-path", lambda fs: fs.tree(None)),
    ("write-content-only", lambda fs: fs.write(content="x")),
    ("write-path-only", lambda fs: fs.write(path="/f.txt")),
    ("write-non-str-content", lambda fs: fs.write(path="/f.txt", content=7)),
    ("write-non-bytes-data", lambda fs: fs.write(path="/f.txt", data="x")),
    ("write-content-and-data", lambda fs: fs.write(path="/f.txt", content="x", data=b"y")),
    ("write-both-forms", lambda fs: fs.write(entries=[], path="/f.txt", content="x")),
    ("write-entries-and-data", lambda fs: fs.write(entries=[], data=b"y")),
    ("write-int-vid", lambda fs: fs.write(path="/f.txt", content="x", if_vid=7)),
    ("write-short-vid", lambda fs: fs.write(path="/f.txt", content="x", if_vid="0" * 19)),
    ("write-upper-vid", lambda fs: fs.write(path="/f.txt", content="x", if_vid="A" * 20)),
    ("write-vid-with-entries", lambda fs: fs.write(entries=[], if_vid="0" * 20)),
    ("write-vids-with-path", lambda fs: fs.write(path="/f.txt", content="x", if_vids={"/f.txt": "0" * 20})),
    ("write-vids-not-a-mapping", lambda fs: fs.write(entries=[], if_vids=[("/f.txt", "0" * 20)])),
    ("write-vids-non-str-key", lambda fs: fs.write(entries=[], if_vids={1: "0" * 20})),
    ("write-vids-not-a-vid", lambda fs: fs.write(entries=[], if_vids={"/f.txt": 1})),
    ("write-append-with-the-mark", lambda fs: fs.write(path="/f.txt", content="x", append=True, if_vid=ABSENT)),
    ("write-truthy-append", lambda fs: fs.write(path="/f.txt", content="x", append=1)),
    ("write-append-with-entries", lambda fs: fs.write(entries=[], append=True)),
    ("write-append-with-if-absent", lambda fs: fs.write(path="/f.txt", content="x", append=True, if_absent=True)),
    ("write-truthy-if-absent", lambda fs: fs.write(path="/f.txt", content="x", if_absent="yes")),
    ("write-absent-with-vid", lambda fs: fs.write(path="/f.txt", content="x", if_absent=True, if_vid="0" * 20)),
    ("write-absent-with-vids", lambda fs: fs.write(entries=[], if_absent=True, if_vids={"/f.txt": "0" * 20})),
    ("write-truthy-parents", lambda fs: fs.write(path="/f.txt", content="x", parents=1)),
    ("edit-int-vid", lambda fs: fs.edit("/f.txt", old="a", new="b", if_vid=7)),
    ("edit-vid-with-paths", lambda fs: fs.edit(paths=[], edits=[], if_vid="0" * 20)),
    ("edit-vids-with-path", lambda fs: fs.edit("/f.txt", old="a", new="b", if_vids={"/f.txt": "0" * 20})),
    ("edit-vids-not-a-vid", lambda fs: fs.edit(paths=[], edits=[], if_vids={"/f.txt": "x"})),
    ("edit-partial-pair", lambda fs: fs.edit("/f.txt", old="a")),
    ("edit-non-str-old", lambda fs: fs.edit("/f.txt", old=1, new="b")),
    ("edit-truthy-replace-all", lambda fs: fs.edit("/f.txt", old="a", new="b", replace_all="yes")),
    ("delete-int-vid", lambda fs: fs.delete("/f.txt", if_vid=7)),
    ("delete-vids-with-path", lambda fs: fs.delete("/f.txt", if_vids={"/f.txt": "0" * 20})),
    ("move-vid-with-moves", lambda fs: fs.move(moves=[("/a", "/b")], if_vid="0" * 20)),
    ("move-vids-not-a-vid", lambda fs: fs.move(moves=[("/a", "/b")], if_vids={"/a": 1})),
    ("delete-vids-not-a-vid", lambda fs: fs.delete(paths=["/f.txt"], if_vids={"/f.txt": 1})),
    ("restore-vids-not-a-vid", lambda fs: fs.restore(paths=["/f.txt"], if_vids={"/f.txt": 1})),
    ("restore-vid-with-paths", lambda fs: fs.restore(paths=[], if_vid="0" * 20)),
    ("delete-truthy-cascade", lambda fs: fs.delete("/f.txt", cascade=1)),
    ("restore-both-forms", lambda fs: fs.restore("/f.txt", paths=[])),
    ("destroy-non-str-path", lambda fs: fs.destroy(123)),
    ("destroy-non-authority", lambda fs: fs.destroy("/trash", authority=123)),
    ("accept_body-missing-path", lambda fs: fs.accept_body(None)),
    ("accept_body-non-authority", lambda fs: fs.accept_body("/f.txt", authority=123)),
    ("mkdir-truthy-parents", lambda fs: fs.mkdir("/d", parents="yes")),
    ("mkdir-truthy-exist-ok", lambda fs: fs.mkdir("/d", exist_ok=1)),
    ("mkedge-non-str-type", lambda fs: fs.mkedge(source="/a.py", target="/b.py", edge_type=123)),
    ("move-missing-dest", lambda fs: fs.move(src="/a")),
    ("move-both-forms", lambda fs: fs.move(src="/a", dest="/b", moves=[])),
    ("move-truthy-replace", lambda fs: fs.move(src="/a", dest="/b", replace="yes")),
    ("move-null-replace", lambda fs: fs.move(src="/a", dest="/b", replace=None)),
    ("move-dest-vid-without-replace", lambda fs: fs.move(src="/a", dest="/b", if_dest_vid="0" * 20)),
    ("move-dest-vids-without-replace", lambda fs: fs.move(moves=[("/a", "/b")], if_dest_vids={"/b": "0" * 20})),
    ("move-empty-dest-vids-without-replace", lambda fs: fs.move(moves=[("/a", "/b")], if_dest_vids={})),
    ("copy-missing-src", lambda fs: fs.copy(dest="/b")),
    ("copy-truthy-replace", lambda fs: fs.copy(src="/a", dest="/b", replace=1)),
    ("copy-null-replace", lambda fs: fs.copy(src="/a", dest="/b", replace=None)),
    ("copy-vids-with-src-dest", lambda fs: fs.copy(src="/a", dest="/b", replace=True, if_vids={"/a": "0" * 20})),
    ("copy-dest-vid-without-replace", lambda fs: fs.copy(src="/a", dest="/b", if_dest_vid="0" * 20)),
    ("copy-dest-vids-without-replace", lambda fs: fs.copy(copies=[("/a", "/b")], if_dest_vids={"/b": "0" * 20})),
    ("copy-empty-dest-vids-without-replace", lambda fs: fs.copy(copies=[("/a", "/b")], if_dest_vids={})),
    ("copy-dest-vids-not-a-vid", lambda fs: fs.copy(copies=[("/a", "/b")], replace=True, if_dest_vids={"/b": 1})),
    ("glob-non-str-pattern", lambda fs: fs.glob(123)),
    ("glob-str-paths", lambda fs: fs.glob("*", paths="/m")),
    ("glob-non-str-path-item", lambda fs: fs.glob("*", paths=("/m", 1))),
    ("glob-str-ext", lambda fs: fs.glob("*", ext="py")),
    ("glob-bool-cap", lambda fs: fs.glob("*", max_count=True)),
    ("glob-str-cap", lambda fs: fs.glob("*", max_count="5")),
    ("glob-zero-cap", lambda fs: fs.glob("*", max_count=0)),
    ("glob-columns", lambda fs: fs.glob("*", columns=123)),
    ("grep-bogus-case-mode", lambda fs: fs.grep("x", case_mode="bogus")),
    ("glob-bogus-case-mode", lambda fs: fs.glob("x", case_mode="bogus")),
    ("grep-bogus-output-mode", lambda fs: fs.grep("x", output_mode="bogus")),
    ("grep-negative-context", lambda fs: fs.grep("x", before_context=-1)),
    ("grep-str-context", lambda fs: fs.grep("x", after_context="2")),
    ("grep-zero-per-file-cap", lambda fs: fs.grep("x", max_count=0)),
    ("grep-truthy-flag", lambda fs: fs.grep("x", fixed_strings="yes")),
    ("grep-generator-paths", lambda fs: fs.grep("x", paths=(p for p in ()))),
    ("glob-null-ext", lambda fs: fs.glob("*", ext=None)),
    ("grep-null-context", lambda fs: fs.grep("x", before_context=None)),
    ("grep-null-case-mode", lambda fs: fs.grep("x", case_mode=None)),
    ("glob-null-case-mode", lambda fs: fs.glob("x", case_mode=None)),
    ("delete-null-cascade", lambda fs: fs.delete("/f.txt", cascade=None)),
    ("search-null-limit", lambda fs: fs.search("q", limit=None)),
    ("search-non-str-query", lambda fs: fs.search(123)),
    ("search-bool-limit", lambda fs: fs.search("q", limit=True)),
    ("traverse-bogus-method", lambda fs: fs.traverse("bogus", "/a.py")),
    ("traverse-zero-depth", lambda fs: fs.traverse("outbound", "/a.py", depth=0)),
    ("traverse-zero-limit", lambda fs: fs.traverse("outbound", "/a.py", limit=0)),
    ("traverse-retired-method", lambda fs: fs.traverse("ancestors", "/a.py")),
    ("traverse-minimal-off-meet", lambda fs: fs.traverse("outbound", "/a.py", minimal=True)),
    (
        "traverse-type-in-both-lists",
        lambda fs: fs.traverse("outbound", "/a.py", edge_types=("a",), edge_types_not=("a",)),
    ),
    ("traverse-bad-type-segment", lambda fs: fs.traverse("outbound", "/a.py", edge_types=("a/b",))),
    ("traverse-str-edge-types", lambda fs: fs.traverse("outbound", "/a.py", edge_types="imports")),
    ("traverse-truthy-minimal", lambda fs: fs.traverse("meet", "/a.py", minimal=1)),
    ("exec-non-dict-arguments", lambda fs: fs.exec("/t", arguments=123)),
    ("exec-words-beside-an-object", lambda fs: fs.exec("/t", ["a"], arguments={"q": 1})),
    ("exec-nul-in-a-word", lambda fs: fs.exec("/t", ["a\x00b"])),
    ("exec-env-no-mapping", lambda fs: fs.exec("/t", env=[("K", "v")])),
    ("exec-env-bad-name", lambda fs: fs.exec("/t", env={"K=V": "v"})),
    ("exec-env-nul-in-a-value", lambda fs: fs.exec("/t", env={"K": "a\x00b"})),
    ("exec-str-args", lambda fs: fs.exec("/t", "abc")),
    ("exec-str-stdin", lambda fs: fs.exec("/t", stdin="x")),
    ("exec-nul-in-cwd", lambda fs: fs.exec("/t", cwd="/a\x00b")),
]


@pytest.mark.parametrize(("label", "call"), GARBAGE, ids=[label for label, _ in GARBAGE])
async def test_garbage_classifies_invalid_with_zero_dispatch(label: str, call) -> None:
    fs = RecorderFS()
    result = await call(fs)
    assert result.success is False, label
    assert result.errors[0].kind is ErrorKind.invalid, label
    assert fs.calls == [], label


# ----------------------------------------------------------------------
# precedence — caller-input facts outrank router-state facts
# ----------------------------------------------------------------------


async def test_param_gate_beats_closed_table() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.close()
    result = await fs.tree("/", max_depth="2")  # ty: ignore[invalid-argument-type]
    assert result.errors[0].kind is ErrorKind.invalid


async def test_param_gate_beats_busy() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m/inner", parents=True)
    result = await root.delete("/m", cascade="x")  # ty: ignore[invalid-argument-type]
    assert result.errors[0].kind is ErrorKind.invalid


# Every value the key's rule refuses but None, which the router takes as a keyless call.
_BAD_KEYS: tuple[object, ...] = ("", "!" * 256, "a b", "k\n", "\x7f", "é", b"k", 7, True)
_KEY_TEXTS = (
    "must be a string, got ",
    "must be 1 to 255 characters, got ",
    "must hold only the ASCII characters ! through ~",
)


def _raising_entries() -> Iterator[Entry]:
    msg = "the entries were consumed"
    raise AssertionError(msg)
    yield  # pragma: no cover


@pytest.mark.parametrize("op", sorted(KEYED_OPS))
async def test_request_key_is_validated_before_routing(op: Op) -> None:
    """Breaks if the params row is dropped from a keyed verb, or the verb stops handing the key to the gate."""
    storage = RecorderStorage(replay=True)
    fs = RecorderFS(storage)
    for bad in _BAD_KEYS:
        result = await getattr(fs, op)(**CALLS[op], request_key=bad, authority=ALICE)
        assert result.success is False and len(result.errors) == 1, (op, bad)
        error = result.errors[0]
        assert error.kind is ErrorKind.invalid and error.path is None, (op, bad)
        detail = error.message.split(": ", 1)[1]
        assert detail.startswith(f"{op} request_key "), (op, bad)
        assert any(detail.removeprefix(f"{op} request_key ").startswith(text) for text in _KEY_TEXTS), detail
        assert storage.calls == [] and storage.trait_reads == 0, (op, bad)
    generator = await fs.write(_raising_entries(), request_key="", authority=ALICE)
    assert generator.errors[0].kind is ErrorKind.invalid
    for good in ("!", "~", "!" * 255):
        storage.calls.clear()
        result = await fs.write(path="/f.txt", content="x", request_key=good, authority=ALICE)
        assert result.success is True, good
        assert [kwargs["request_key"] for _op, kwargs in storage.calls] == [good]


# ----------------------------------------------------------------------
# positive controls — well-typed calls pass the gate untouched
# ----------------------------------------------------------------------


async def test_valid_grep_params_dispatch() -> None:
    fs = RecorderFS()
    result = await fs.grep("x", case_mode="smart", output_mode="count", before_context=2, max_count=3)
    assert result.success is True
    op, kwargs = fs.calls[0]
    assert op == "grep"
    assert kwargs["case_mode"] == "smart"


async def test_exec_arguments_dict_passes_through() -> None:
    fs = RecorderFS()
    result = await fs.exec("/tool", arguments={"a": 1})
    assert result.success is True
    op, kwargs = fs.calls[0]
    assert op == "exec"
    assert kwargs["arguments"] == {"a": 1}


# ----------------------------------------------------------------------
# exec — words, an object, input, a directory and an environment
# ----------------------------------------------------------------------


def test_exec_refuses_words_beside_an_object() -> None:
    both = param_violation("exec", {"path": "/t", "args": ["a"], "arguments": {"q": 1}})
    assert both == "exec takes words in args or an object in arguments, not both"
    assert param_violation("exec", {"path": "/t", "args": (), "arguments": {}}) is None
    assert param_violation("exec", {"path": "/t", "args": ["--q", "Paris"]}) is None


def test_exec_refuses_a_nul_in_a_word() -> None:
    assert param_violation("exec", {"path": "/t", "args": ["ok", "a\x00b"]}) == (
        "exec args items must not hold a NUL character"
    )


def test_exec_refuses_a_bad_environment() -> None:
    shape = "exec env must be a mapping of strings to strings, got"
    assert param_violation("exec", {"path": "/t", "env": [("K", "v")]}) == f"{shape} list"
    assert param_violation("exec", {"path": "/t", "env": {1: "v"}}) == f"{shape} int"
    assert param_violation("exec", {"path": "/t", "env": {"K": b"v"}}) == f"{shape} bytes"
    names = "exec env names must be non-empty and hold no '=' or NUL character, got"
    assert param_violation("exec", {"path": "/t", "env": {"": "v"}}) == f"{names} ''"
    assert param_violation("exec", {"path": "/t", "env": {"A=B": "v"}}) == f"{names} 'A=B'"
    assert param_violation("exec", {"path": "/t", "env": {"A\x00": "v"}}) == f"{names} 'A\\x00'"
    assert param_violation("exec", {"path": "/t", "env": {"=" * 40: "v"}}) == f"{names} {'=' * 32!r}"
    assert param_violation("exec", {"path": "/t", "env": {"K": "a\x00b"}}) == (
        "exec env values must not hold a NUL character"
    )
    assert param_violation("exec", {"path": "/t", "env": {"K": "a=b", "L": ""}}) is None


async def test_exec_refusals_carry_exit_status_2() -> None:
    fs = RecorderFS()
    refused = [
        await fs.exec("/t", ["a"], arguments={"q": 1}),
        await fs.exec("/t", ["a\x00b"]),
        await fs.exec("/t", cwd="/a\x00b"),
    ]
    assert [type(result) for result in refused] == [Run] * 3
    assert [(result.exit_code, result.errors[0].kind) for result in refused] == [(2, ErrorKind.invalid)] * 3
    assert refused[2].errors[0].message == "Invalid: exec cwd: Path contains null bytes"
    assert fs.calls == []


async def test_a_refused_cwd_is_invalid_on_a_closed_kernel_and_where_nothing_serves() -> None:
    unserved = AsyncVirtualFileSystem()
    closed = AsyncVirtualFileSystem()
    await closed.close()
    answers = [await fs.exec("/tool", cwd="/a\x00b") for fs in (unserved, closed)]
    assert [(answer.exit_code, answer.errors[0].kind) for answer in answers] == [(2, ErrorKind.invalid)] * 2
    assert {answer.errors[0].message for answer in answers} == {"Invalid: exec cwd: Path contains null bytes"}


@pytest.mark.parametrize(
    "params",
    [
        {"path": "/a", "range": (1,)},
        {"path": "/a", "range": (True, 1)},
        {"path": "/a", "range": (1, 2.0)},
        {"path": "/a", "range": (-1, 2)},
        {"path": "/a", "range": (0, INT_CEILING + 1)},
        {"path": "/a", "range": "0,4"},
        {"path": "/a", "range": (0, 4), "columns": frozenset({"content", "data"})},
        {"path": "/a", "range": (0, 4), "columns": frozenset({"size_bytes"})},
    ],
)
def test_bad_read_ranges_refuse_before_dispatch(params: dict[str, object]) -> None:
    problem = param_violation("read", params)
    assert problem is not None and "read range" in problem


@pytest.mark.parametrize("value", [(0, 0), [INT_CEILING, INT_CEILING], (3, 4)])
def test_good_read_ranges_pass(value: object) -> None:
    assert param_violation("read", {"path": "/a", "range": value, "columns": frozenset({"data", "size_bytes"})}) is None


async def test_read_version_param_validation() -> None:
    assert param_violation("read", {"path": "/a"}) is None
    assert param_violation("read", {"path": "/a", "version": None}) is None
    assert param_violation("read", {"path": "/a", "version": 1}) is None
    assert param_violation("read", {"path": "/a", "version": INT_CEILING}) is None
    for bad in (
        {"path": "/a", "version": 0},
        {"path": "/a", "version": -1},
        {"path": "/a", "version": INT_CEILING + 1},
        {"path": "/a", "version": True},
        {"path": "/a", "version": "1"},
        {"paths": ["/a"], "version": 1},
        {"paths": [], "version": 1},
        {"path": "/a", "range": (0, 4), "version": 1},
    ):
        assert param_violation("read", bad) is not None, bad
    fs = RecorderFS()
    assert (await fs.read("/a", version=0)).errors[0].kind is ErrorKind.invalid
    assert (await fs.read(paths=["/a"], version=1)).errors[0].kind is ErrorKind.invalid
    assert (await fs.read(paths=[], version=1)).errors[0].kind is ErrorKind.invalid
    assert (await fs.read("/a", range=(0, 4), version=1)).errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


def test_transfer_if_dest_vids_param_rules() -> None:
    vid = "0" * 20
    for op, batch in (("move", "moves"), ("copy", "copies")):
        no_replace_single = (
            f"{op} takes if_dest_vid only with replace=True: a {op} without it lands only on a free path"
        )
        no_replace_batch = (
            f"{op} takes if_dest_vids only with replace=True: a {op} without it lands only on a free path"
        )
        form = f"{op} takes if_dest_vid with src and dest, and if_dest_vids with {batch}"
        assert param_violation(op, {"src": "/a", "dest": "/b", "replace": True, "if_dest_vids": {"/b": vid}}) == form
        assert param_violation(op, {"src": "/a", "dest": "/b", "if_dest_vids": {"/b": vid}}) == form
        assert param_violation(op, {batch: [], "replace": True, "if_dest_vid": vid}) == form
        assert param_violation(op, {"src": "/a", "dest": "/b", "if_dest_vid": vid}) == no_replace_single
        assert param_violation(op, {batch: [], "if_dest_vids": {"/b": vid}}) == no_replace_batch
        assert param_violation(op, {batch: [], "if_dest_vids": {}}) == no_replace_batch
        assert param_violation(op, {batch: [], "replace": False, "if_dest_vids": {}}) == no_replace_batch
        assert param_violation(op, {batch: [], "replace": False, "if_dest_vids": None}) is None
        assert param_violation(op, {batch: [], "replace": True, "if_dest_vids": {"/b": vid}}) is None
        assert param_violation(op, {batch: [], "replace": True, "if_dest_vids": {}}) is None
        assert param_violation(op, {"src": "/a", "dest": "/b", "replace": True, "if_dest_vid": vid}) is None
        # Source if_vid / if_vids is allowed with and without replace=True on both move and copy.
        assert param_violation(op, {"src": "/a", "dest": "/b", "if_vid": vid}) is None
        assert param_violation(op, {batch: [], "if_vids": {"/a": vid}}) is None
        assert param_violation(op, {batch: [], "replace": True, "if_vids": {"/a": vid}}) is None


async def test_columns_accepts_sets_and_sequences_and_refuses_other_shapes() -> None:
    """Mutant: reject Set/Sequence shapes, admit str/bytes/dict/iterators, skip OneBody, or drop normalize_columns."""
    read_ops: tuple[tuple[Op, dict[str, object]], ...] = (
        ("read", {"path": "/a"}),
        ("stat", {"path": "/a"}),
        ("ls", {"path": "/"}),
        ("tree", {"path": "/"}),
        ("glob", {"pattern": "*"}),
        ("grep", {"pattern": "x"}),
        ("search", {"query": "x"}),
        ("traverse", {"method": "outbound", "path": "/a"}),
    )
    admitted: tuple[object, ...] = (
        frozenset({"content", "size_bytes"}),
        {"content", "size_bytes"},
        {"content": 1, "size_bytes": 2}.keys(),
        ["content", "size_bytes"],
        ["content", "content", "size_bytes"],
        ("content", "size_bytes"),
        ("content", "content"),
        UserList(["content", "size_bytes"]),
        UserList(["content", "content"]),
        frozenset(),
        set(),
        {}.keys(),
        [],
        (),
        UserList(),
    )
    for op, base_call in read_ops:
        for cols in admitted:
            assert param_violation(op, {**base_call, "columns": cols}) is None, (op, cols)

    # OneBody rejects both-body and no-body columns across every admitted set/sequence shape.
    bad_body_shapes: tuple[object, ...] = (
        frozenset({"content", "data"}),
        {"content", "data"},
        {"content": 1, "data": 2}.keys(),
        ["content", "data"],
        ("content", "data"),
        UserList(["content", "data"]),
        frozenset({"size_bytes"}),
        {"size_bytes"},
        {"size_bytes": 1}.keys(),
        ["size_bytes"],
        ("size_bytes",),
        UserList(["size_bytes"]),
    )
    for cols in bad_body_shapes:
        problem = param_violation("read", {"path": "/a", "range": (0, 4), "columns": cols})
        assert problem == "read range: a ranged read projects exactly one of content and data", cols

    good_body_shapes: tuple[object, ...] = (
        frozenset({"content", "size_bytes"}),
        {"content", "size_bytes"},
        {"content": 1, "size_bytes": 2}.keys(),
        ["content", "content", "size_bytes"],
        ("content", "size_bytes"),
        UserList(["content", "content"]),
    )
    for cols in good_body_shapes:
        assert param_violation("read", {"path": "/a", "range": (0, 4), "columns": cols}) is None, cols

    refused_containers: tuple[object, ...] = (
        "content",
        b"content",
        bytearray(b"content"),
        memoryview(b"content"),
        {"content": 1},
        {"content": 1}.values(),
        (c for c in ("content",)),
        iter(["content"]),
        123,
    )
    fs = RecorderFS()
    for bad in refused_containers:
        expected = f"read columns must be a set or sequence of strings, got {type(bad).__name__}"
        assert param_violation("read", {"path": "/a", "columns": bad}) == expected, bad
        result = await fs.read("/a", columns=cast("Any", bad))
        assert result.success is False and result.errors[0].kind is ErrorKind.invalid, bad
        assert expected in result.errors[0].message, result.errors[0].message
        assert fs.calls == [], bad

    bad_items: tuple[tuple[object, str], ...] = (
        (["content", 7], "int"),
        (("content", 7), "int"),
        (UserList(["content", 7]), "int"),
        ({"content", 7}, "int"),
        (frozenset({"content", 7}), "int"),
        ({"content": 1, 7: 2}.keys(), "int"),
        ({"content": 1}.items(), "tuple"),
    )
    for bad, item_type in bad_items:
        expected = f"read columns items must be strings, got {item_type}"
        assert param_violation("read", {"path": "/a", "columns": bad}) == expected, bad
        result = await fs.read("/a", columns=cast("Any", bad))
        assert result.success is False and result.errors[0].kind is ErrorKind.invalid, bad
        assert expected in result.errors[0].message, result.errors[0].message
        assert fs.calls == [], bad

    # normalize_columns preserves None and existing frozenset, collapses duplicates, and normalizes admitted shapes.
    assert params_mod.normalize_columns(None) is None
    existing = frozenset({"content", "size_bytes"})
    assert params_mod.normalize_columns(existing) is existing
    for cols, expected_set in (
        ({"content", "size_bytes"}, frozenset({"content", "size_bytes"})),
        ({"content": 1, "size_bytes": 2}.keys(), frozenset({"content", "size_bytes"})),
        (["content", "content", "size_bytes"], frozenset({"content", "size_bytes"})),
        (("content",), frozenset({"content"})),
        (UserList(["content", "content"]), frozenset({"content"})),
        ([], frozenset()),
        ((), frozenset()),
        (set(), frozenset()),
        ({}.keys(), frozenset()),
        (UserList(), frozenset()),
    ):
        normalized = params_mod.normalize_columns(cast("Any", cols))
        assert type(normalized) is frozenset and normalized == expected_set
