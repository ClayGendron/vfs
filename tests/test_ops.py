"""Drift tests pinning the op vocabulary to its consumers.

The vocabulary in ``vfs.ops`` is the single source of truth for verb names
and dispatch classes; these tests hold the router surface, the permission
gate, and the projection table to it so the sets can never drift apart the
way the three hand-copies once did.
"""

from __future__ import annotations

import inspect
from typing import get_args

import pytest

import vfs.storage
from tests.support.base_doubles import BindableStorage, RecorderFS, RecorderStorage
from vfs import mounts, ops, permissions
from vfs.base import AsyncVirtualFileSystem
from vfs.ops import (
    ADDITIVE_WRITE,
    ALL_OPS,
    DEVELOPER_OPS,
    EXEC_OPS,
    FRONT_METHODS,
    GRANT_OPS,
    GRANT_WRITE_OPS,
    MANAGEMENT_METHODS,
    MODE_OPS,
    MUTATING_OPS,
    READ_OPS,
    RUNGS,
    TWO_PATH_OPS,
    VERB_RUNGS,
    WRITE_GATED_OPS,
    Needs,
    Op,
    Rung,
)
from vfs.params import PARAMS
from vfs.results import projection
from vfs.session import AsyncSession
from vfs.shell.host import library_programs
from vfs.storage import SupportsExec, SupportsMutation
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.grants import LEVEL_RANK
from vfs.sync import VirtualFileSystem
from vfs.sync_session import Session

# ---------------------------------------------------------------------------
# Set invariants
# ---------------------------------------------------------------------------


def test_all_ops_is_the_union_of_dispatch_classes() -> None:
    assert ALL_OPS == MUTATING_OPS | READ_OPS | EXEC_OPS | GRANT_OPS


def test_dispatch_classes_are_pairwise_disjoint() -> None:
    classes = (MUTATING_OPS, READ_OPS, EXEC_OPS, GRANT_OPS)
    for i, left in enumerate(classes):
        for right in classes[i + 1 :]:
            assert not left & right


def test_the_write_gate_covers_the_mutations_and_the_grant_writes() -> None:
    # Listing grants is the one grant op a read-only mount still answers.
    assert GRANT_OPS - {"grants"} == GRANT_WRITE_OPS
    assert WRITE_GATED_OPS == MUTATING_OPS | GRANT_WRITE_OPS


def test_two_path_ops_are_mutations() -> None:
    assert TWO_PATH_OPS <= MUTATING_OPS


def test_chmod_is_a_mutation_at_contribute_and_no_developer_op() -> None:
    assert {"chmod"} == MODE_OPS
    assert MODE_OPS <= MUTATING_OPS
    assert VERB_RUNGS["chmod"] == Needs("contribute")
    assert "chmod" not in DEVELOPER_OPS


def test_cli_and_rm_are_not_ops() -> None:
    # cli is a meta-verb (parses into real ops); rm lost to delete.
    for banned in ("cli", "rm"):
        assert banned not in ALL_OPS
        assert banned not in TWO_PATH_OPS


def test_expected_vocabulary() -> None:
    assert (
        frozenset(
            {
                "read",
                "write",
                "edit",
                "delete",
                "restore",
                "destroy",
                "accept_body",
                "stat",
                "versions",
                "mkdir",
                "mkedge",
                "rmedge",
                "move",
                "copy",
                "chmod",
                "ls",
                "tree",
                "glob",
                "grep",
                "search",
                "traverse",
                "exec",
                "grant",
                "revoke",
                "grants",
                "set_posture",
                "add_member",
                "remove_member",
            },
        )
        == ALL_OPS
    )


def test_search_and_traverse_are_the_ranked_and_walking_read_ops() -> None:
    # Mutant: keep an old op literal beside the new one, or drop a new one from READ_OPS.
    vocabulary = frozenset(get_args(Op))
    assert {"search", "traverse"} <= vocabulary and {"search", "traverse"} <= READ_OPS
    assert VERB_RUNGS["search"] == Needs("read")
    assert VERB_RUNGS["traverse"] == Needs("read", passing="list")
    assert not {"glean", "graph"} & (vocabulary | ALL_OPS | READ_OPS)


# ---------------------------------------------------------------------------
# The verb-to-rung table
# ---------------------------------------------------------------------------


def test_the_ladder_is_the_declared_order_and_the_ranks_are_dense() -> None:
    assert RUNGS == ("none", "list", "read", "add", "contribute", "read_write")
    assert get_args(Rung) == RUNGS
    assert [LEVEL_RANK[rung] for rung in RUNGS] == list(range(len(RUNGS)))


def test_every_op_has_exactly_one_rung_entry() -> None:
    assert frozenset(VERB_RUNGS) == ALL_OPS
    for needs in VERB_RUNGS.values():
        assert needs.primary in RUNGS and needs.primary != "none"
        assert needs.create is None or needs.create in RUNGS
        assert needs.passing is None or needs.passing in RUNGS


def test_a_mutation_never_sits_below_add() -> None:
    for op in MUTATING_OPS | GRANT_WRITE_OPS:
        needs = VERB_RUNGS[op]
        assert LEVEL_RANK[needs.primary] >= LEVEL_RANK["add"], op
        assert needs.create is None or LEVEL_RANK[needs.create] >= LEVEL_RANK["add"], op


def test_the_additive_write_sits_at_add_and_no_lower() -> None:
    # A write that replaces nothing needs what a creation needs, on an occupied target too.
    plain = VERB_RUNGS["write"]
    assert (ADDITIVE_WRITE.primary, ADDITIVE_WRITE.create, ADDITIVE_WRITE.passing) == ("add", plain.create, None)
    assert LEVEL_RANK[ADDITIVE_WRITE.primary] < LEVEL_RANK[plain.primary]


def test_a_read_never_mints() -> None:
    for op in READ_OPS | EXEC_OPS:
        assert VERB_RUNGS[op].create is None, op
    assert VERB_RUNGS["grants"].create is None


def test_creating_is_never_harder_than_modifying() -> None:
    for op, needs in VERB_RUNGS.items():
        if needs.create is not None:
            assert LEVEL_RANK[needs.create] <= LEVEL_RANK[needs.primary], op
        if needs.passing is not None:
            assert LEVEL_RANK[needs.passing] <= LEVEL_RANK[needs.primary], op


def test_the_listing_verbs_name_at_list_and_the_find_verbs_read() -> None:
    assert {op for op in READ_OPS if VERB_RUNGS[op].primary == "list"} == {"stat", "ls", "tree", "glob"}
    assert {op for op in READ_OPS if VERB_RUNGS[op].primary == "read"} == {
        "read",
        "versions",
        "grep",
        "search",
        "traverse",
    }
    assert VERB_RUNGS["traverse"].passing == "list"
    assert VERB_RUNGS["mkedge"].passing == VERB_RUNGS["rmedge"].passing == "list"
    assert VERB_RUNGS["copy"].passing == "read"


def test_the_passing_rung_is_set_where_a_verb_reads_a_row_it_does_not_change() -> None:
    # Mutant: drop the rung from one of the four rows, or set it on a fifth.
    assert VERB_RUNGS["traverse"].passing == "list"
    assert VERB_RUNGS["mkedge"].passing == VERB_RUNGS["rmedge"].passing == "list"
    assert VERB_RUNGS["copy"].passing == "read"
    others = ALL_OPS - {"traverse", "mkedge", "rmedge", "copy"}
    assert all(VERB_RUNGS[op].passing is None for op in others)
    assert Needs._fields == ("primary", "create", "passing", "replaced")


# ---------------------------------------------------------------------------
# Consumers share the one vocabulary
# ---------------------------------------------------------------------------


def test_permission_gate_uses_the_shared_write_gated_set() -> None:
    assert permissions.WRITE_GATED_OPS is ops.WRITE_GATED_OPS


def test_projection_derives_action_functions_from_the_shared_set() -> None:
    assert projection.ACTION_FUNCTIONS is ops.MUTATING_OPS


def test_projection_derives_grant_functions_from_the_shared_set() -> None:
    assert projection.GRANT_FUNCTIONS is ops.GRANT_OPS
    assert all(projection.default_projection(op) == ("path",) for op in GRANT_OPS)


def test_search_and_exec_have_default_projections() -> None:
    assert projection.default_projection("search") == ("path", "rank", "regions")
    assert projection.default_projection("traverse") == ("path", "kind", "depth")
    assert projection.default_projection("exec") == ("path",)
    assert "search" in projection.KNOWN_FUNCTIONS
    assert "exec" in projection.KNOWN_FUNCTIONS
    assert not {"glean", "graph"} & projection.KNOWN_FUNCTIONS


# ---------------------------------------------------------------------------
# exec — the verb that runs the thing at a path, renamed from run
# ---------------------------------------------------------------------------


def test_run_is_gone_from_every_face_and_table() -> None:
    """Eleven absences: the old verb on six faces, in four tables, and its protocol's export."""
    faces = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session, DatabaseStorage, SupportsExec)
    absences = [not hasattr(face, "run") for face in faces]
    absences += [
        "run" not in get_args(Op),
        "run" not in PARAMS,
        "run" not in VERB_RUNGS,
        "run" not in projection.KNOWN_FUNCTIONS,
    ]
    absences.append(not hasattr(vfs.storage, "SupportsRun"))
    assert absences == [True] * 11


def test_exec_sits_at_read_and_is_no_developer_verb() -> None:
    assert VERB_RUNGS["exec"] == Needs("read")
    assert frozenset({"exec"}) == EXEC_OPS
    assert "exec" not in DEVELOPER_OPS


def test_every_face_offers_exec_with_the_same_defaults() -> None:
    expected = {"args": (), "arguments": None, "stdin": None, "cwd": "/", "env": None}
    table = {spec.name: spec.default for spec in PARAMS["exec"] if spec.name in expected}
    assert table == expected
    for face in (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session):
        parameters = inspect.signature(face.exec).parameters
        assert {name: parameters[name].default for name in expected} == expected, face.__name__
        assert parameters["args"].kind is inspect.Parameter.POSITIONAL_OR_KEYWORD, face.__name__


def test_pruned_vocabularies_are_gone() -> None:
    # Centrality left the product scope; per-method search names died with
    # the search redesign (fusion is opaque — no producing method to name).
    assert not hasattr(projection, "CENTRALITY_FUNCTIONS")
    assert not hasattr(projection, "RANKED_SEARCH_FUNCTIONS")
    for stale in ("pagerank", "hits", "vector_search", "semantic_search", "lexical_search", "bm25"):
        assert stale not in projection.KNOWN_FUNCTIONS


# ---------------------------------------------------------------------------
# Developer plane — destroy and the mount-policy verbs never reach an agent surface
# ---------------------------------------------------------------------------


def test_destroy_and_mount_policy_are_developer_plane_ops() -> None:
    assert {"destroy", "accept_body", "set_posture", "add_member", "remove_member"} == DEVELOPER_OPS
    assert DEVELOPER_OPS <= WRITE_GATED_OPS
    assert not DEVELOPER_OPS & READ_OPS
    assert "accept_body" not in library_programs()


def test_destroy_is_a_developer_plane_op_and_sweep_is_gone() -> None:
    assert "destroy" in DEVELOPER_OPS
    assert "sweep" not in get_args(ops.Op)
    faces = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session, DatabaseStorage, SupportsMutation)
    assert [face.__name__ for face in faces if hasattr(face, "sweep")] == []
    assert all(hasattr(face, "destroy") for face in faces)
    assert "sweep" not in PARAMS
    assert "destroy" not in library_programs()


async def test_no_agent_surface_op_ever_dispatches_destroy() -> None:
    # Route every non-developer op — and the unmount path — through a
    # recording backend: none may dispatch the destroy verb on storage.
    fs = RecorderFS(storage=BindableStorage())
    calls = {
        "read": lambda: fs.read("/f.txt"),
        "stat": lambda: fs.stat("/f.txt"),
        "versions": lambda: fs.versions("/f.txt"),
        "ls": lambda: fs.ls("/d"),
        "tree": lambda: fs.tree("/"),
        "glob": lambda: fs.glob("*.py"),
        "grep": lambda: fs.grep("needle"),
        "search": lambda: fs.search("how does auth work"),
        "traverse": lambda: fs.traverse("outbound", "/a.py"),
        "write": lambda: fs.write(path="/f.txt", content="x"),
        "edit": lambda: fs.edit("/f.txt", old="a", new="b"),
        "delete": lambda: fs.delete("/f.txt"),
        "restore": lambda: fs.restore("/f.txt"),
        "mkdir": lambda: fs.mkdir("/d"),
        "mkedge": lambda: fs.mkedge(source="/a.py", target="/b.py", edge_type="imports"),
        "rmedge": lambda: fs.rmedge(source="/a.py", target="/b.py", edge_type="imports"),
        "move": lambda: fs.move(src="/a.txt", dest="/b.txt"),
        "copy": lambda: fs.copy(src="/a.txt", dest="/b.txt"),
        "chmod": lambda: fs.chmod("/f.txt", executable=True),
        "exec": lambda: fs.exec("/tool"),
        "grant": lambda: fs.grant("/d", "bob", "read"),
        "revoke": lambda: fs.revoke("/d", "bob"),
        "grants": lambda: fs.grants("/d"),
    }
    assert frozenset(calls) == ALL_OPS - DEVELOPER_OPS
    for call in calls.values():
        result = await call()
        assert result.success is True
    await fs.add_mount(RecorderStorage(name="m"), "/m")
    await fs.remove_mount("/m")
    assert all(op not in DEVELOPER_OPS for op, _ in fs.calls)
    # The unmount path removed its directory with the trash delete.
    assert any(op == "delete" for op, _ in fs.calls)


# ---------------------------------------------------------------------------
# Router surface ⊆ vocabulary
# ---------------------------------------------------------------------------


def test_router_public_verbs_are_exactly_the_registered_ops() -> None:
    """The full-equality drift test: the router surface *is* the vocabulary.

    A new public coroutine on the router must be a registered op or a
    deliberate addition to the management allowlist; a registered op with
    no router method is an unbuilt verb.
    """
    verbs = {
        name
        for name, _member in inspect.getmembers(AsyncVirtualFileSystem, inspect.iscoroutinefunction)
        if not name.startswith("_")
    }
    assert verbs - MANAGEMENT_METHODS - FRONT_METHODS - ops.LINE_METHODS == ALL_OPS


def test_the_shell_is_a_front_and_no_op() -> None:
    """``cli`` spans every mount and no storage answers it, so it is in no op table and no mask."""
    assert {"cli"} == FRONT_METHODS
    assert not FRONT_METHODS & (ALL_OPS | MANAGEMENT_METHODS)
    assert "cli" not in AsyncVirtualFileSystem().capabilities()
    assert "cli" not in VERB_RUNGS


def test_a_mount_cannot_mask_the_shell() -> None:
    with pytest.raises(ValueError, match="cli"):
        mounts.validate_deny_ops(frozenset({"cli"}))  # ty: ignore[invalid-argument-type]


def test_agent_ops_excludes_developer_ops() -> None:
    assert ops.AGENT_OPS == ALL_OPS - DEVELOPER_OPS
    assert ops.AGENT_OPS.isdisjoint(DEVELOPER_OPS)
    assert "cli" not in ops.AGENT_OPS


def test_destructive_ops_is_exact_subset_of_write_gated_ops() -> None:
    assert ops.DESTRUCTIVE_OPS <= ops.WRITE_GATED_OPS
    assert set(ops.DESTRUCTIVE_OPS) == {"delete", "destroy", "move", "write", "edit", "revoke", "rmedge"}


def test_the_replaced_rung_is_the_rung_of_the_verb_the_replacement_performs() -> None:
    assert VERB_RUNGS["move"].replaced == VERB_RUNGS["delete"].primary
    assert VERB_RUNGS["copy"].replaced == VERB_RUNGS["write"].primary
    for op, needs in VERB_RUNGS.items():
        if op not in ("move", "copy"):
            assert needs.replaced is None, op


# ---------------------------------------------------------------------------
# Keyless replay table
# ---------------------------------------------------------------------------


def test_every_write_gated_op_has_a_replay_row_and_non_idempotent_ops_are_keyed() -> None:
    assert frozenset(ops.REPLAY) == WRITE_GATED_OPS
    assert frozenset(op for op, row in ops.REPLAY.items() if row.shape == "idempotent") == ops.IDEMPOTENT_OPS
    expected_idempotent = frozenset(
        {
            "destroy",
            "accept_body",
            "chmod",
            "mkedge",
            "rmedge",
            "grant",
            "revoke",
            "set_posture",
            "add_member",
            "remove_member",
        }
    )
    assert expected_idempotent == ops.IDEMPOTENT_OPS
    assert WRITE_GATED_OPS - ops.IDEMPOTENT_OPS <= ops.KEYED_OPS
    assert "REPLAY" not in vfs.__all__
    for op, row in ops.REPLAY.items():
        assert row.answers, op
        forms = [ans.form for ans in row.answers]
        assert len(forms) == len(set(forms)), (op, forms)
        assert row.shape in ("idempotent", "recognisable", "applies_twice"), op
        assert (row.shape == "applies_twice") == any(ans.applies_twice for ans in row.answers), op


# ---------------------------------------------------------------------------
# Logged-text vs body-text parameter declarations
# ---------------------------------------------------------------------------


def test_every_str_parameter_is_declared_kept_or_a_body() -> None:
    """Every kind=='str' parameter in PARAMS belongs to exactly one of LOGGED_TEXT or SIZED_TEXT."""
    for op, specs in PARAMS.items():
        kept = ops.LOGGED_TEXT.get(op, frozenset())
        sized = ops.SIZED_TEXT.get(op, frozenset())
        assert kept.isdisjoint(sized), (op, kept & sized)
        declared = kept | sized
        str_params = {spec.name for spec in specs if spec.kind == "str"}
        assert str_params <= declared, (op, str_params - declared)


def test_no_declared_name_is_missing_from_its_op() -> None:
    """Every (op, name) in LOGGED_TEXT and SIZED_TEXT names a kind=='str' parameter on PARAMS[op]."""
    for table_name, table in (("LOGGED_TEXT", ops.LOGGED_TEXT), ("SIZED_TEXT", ops.SIZED_TEXT)):
        for op, names in table.items():
            assert op in PARAMS, (table_name, op)
            str_params = {spec.name for spec in PARAMS[op] if spec.kind == "str"}
            assert names <= str_params, (table_name, op, names - str_params)
            assert names, (table_name, op)


def test_making_listing_and_removing_sessions_are_management_methods() -> None:
    """Each spans the kernel's own records and no mount, so none is an op a mount masks or a shell runs."""
    assert {"session", "sessions", "remove_session"} <= MANAGEMENT_METHODS
    assert not {"session", "sessions", "remove_session"} & ALL_OPS
