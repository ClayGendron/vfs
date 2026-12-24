"""Dispatch across the mount boundary: the five shapes, the storage funnel,
the busy guard, the hop budget, backend_unavailable classification, input
hardening, and settled sibling semantics."""

from __future__ import annotations

import asyncio
import hashlib
from collections import UserList
from contextlib import AsyncExitStack
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import update
from sqlalchemy.exc import DBAPIError

from tests.base.test_authority import ALICE
from tests.support.base_doubles import (
    NO_TOOLS,
    BindableEchoStorage,
    BindableStorage,
    BuggyWriteStorage,
    CannedStorage,
    DeepRowStorage,
    EchoStorage,
    FailingWriteStorage,
    ReadFamilyStorage,
    RecorderFS,
    RecorderStorage,
    SlowWriteStorage,
    StrictWriteStorage,
    TransportFailStorage,
    _fan,
)
from tests.support.database_helpers import _url
from tests.support.replay_contract import counted, heads
from tests.support.server_schemas import ENGINE_LEGS, server_storage
from tests.support.statements import recorded
from tests.support.vids import vid_in
from vfs import Decision, Step, policy
from vfs import offload as offload_module
from vfs import steps as steps_module
from vfs.authority import Authority
from vfs.base import AsyncVirtualFileSystem
from vfs.exceptions import WriteConflictError, raise_if_failed
from vfs.models import MEASURE_OFFLOAD_BYTES, Change, Edge, Entry, EntryRow, GrepHit
from vfs.ops import ALL_OPS, ByteRange, Op, TwoPathOperation
from vfs.paths import MAX_PATH_LENGTH, Path
from vfs.pattern_matching import ScopeChannel
from vfs.permissions import read_write
from vfs.results import ANSWERS, ErrorKind, Graph, Outcome, ResultError, RetryClass, Rows, Severity, refused
from vfs.storage import MkdirCall, ResolvedPair, slicing
from vfs.storage.backends.database import DatabaseStorage, seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.replace import EditOperation
from vfs.sync import VirtualFileSystem
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Sequence
    from collections.abc import Set as AbstractSet

# ----------------------------------------------------------------------
# single-shape verbs localize their dispatch
# ----------------------------------------------------------------------


async def test_write_localizes_path_and_passes_kwargs() -> None:
    # The single form is router sugar: storage receives a localized,
    # validated Entry — raw path/content never cross the storage seam.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.write(path="/m/f.txt", content="x", if_absent=True)
    op, kwargs = child.calls[0]
    assert op == "write"
    [entry] = kwargs["entries"]
    assert entry.path == "/f.txt"
    assert entry.content == "x"
    assert entry.kind == "file"
    assert kwargs["if_absent"] is True
    assert kwargs["parents"] is False


async def test_a_large_body_is_measured_off_the_loop(monkeypatch) -> None:
    # A small body is hashed inline: the thread hop would cost more than
    # the hash. A body at the threshold hops once, and the entry storage
    # receives carries the same metrics the validator would have measured.
    hops: list[str] = []
    real_hop = offload_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(work.func.__name__)
        return await real_hop(executor, work)

    monkeypatch.setattr(offload_module, "call_offloaded", counted)
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")

    small = "x" * (MEASURE_OFFLOAD_BYTES - 1)
    assert (await root.write(path="/m/small.txt", content=small)).success
    assert hops == []

    big = "line\n" * (MEASURE_OFFLOAD_BYTES // 5)
    assert (await root.write(path="/m/big.txt", content=big)).success
    assert hops == ["measure_text"]
    [entry] = child.calls[1][1]["entries"]
    assert entry.content_hash == hashlib.sha256(big.encode()).hexdigest()
    assert (entry.size_bytes, entry.lines) == (len(big), big.count("\n") + 1)

    blob = bytes(range(256)) * (MEASURE_OFFLOAD_BYTES // 256 + 1)
    assert (await root.write(path="/m/big.bin", data=blob)).success
    assert hops == ["measure_text", "measure_bytes"]
    [entry] = child.calls[2][1]["entries"]
    assert entry.content_hash == hashlib.sha256(blob).hexdigest()
    assert (entry.size_bytes, entry.source) == (len(blob), "bytes")


async def test_edit_wraps_old_new_into_edits_list() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.edit(path="/m/f.txt", old="a", new="b")
    assert child.calls == [("edit", {"path": "/f.txt", "edits": [EditOperation(old="a", new="b")]})]


async def test_edit_requires_old_new_or_edits() -> None:
    fs = RecorderFS()
    result = await fs.edit(path="/f.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_write_requires_entries_or_path_and_content() -> None:
    fs = RecorderFS()
    result = await fs.write()
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert "path and content or data, or entries" in result.errors[0].message
    assert fs.calls == []


async def test_write_rechecks_the_form_even_if_the_param_gate_drifts(monkeypatch) -> None:
    # Defense in depth: the param gate refuses first, but the verb owns
    # the requires-both rule and must refuse on its own if the gate drifts.
    fs = RecorderFS()
    monkeypatch.setattr(fs, "_gate_params", lambda *args, **kwargs: None)
    result = await fs.write(path="/f.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert "path and content or data, or entries" in result.errors[0].message
    assert fs.calls == []


async def test_write_data_localizes_a_bytes_entry() -> None:
    # The bytes form is the same sugar: storage receives a bytes-sourced
    # Entry whose text is a rendering, never the raw bytes beside a path.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.write(path="/m/r.pdf", data=b"%PDF-1.4")
    op, kwargs = child.calls[0]
    assert op == "write"
    [entry] = kwargs["entries"]
    assert entry.path == "/r.pdf"
    assert entry.data == b"%PDF-1.4"
    assert entry.content is None
    assert entry.source == "bytes"
    assert entry.render_status == "pending"


async def test_write_refuses_content_beside_data() -> None:
    fs = RecorderFS()
    result = await fs.write(path="/f.txt", content="x", data=b"y")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert "content or data, not both" in result.errors[0].message
    assert fs.calls == []


async def test_write_single_form_rejects_invalid_content_before_dispatch() -> None:
    fs = RecorderFS()
    result = await fs.write(path="/f.txt", content="a\x00b")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_tree_routes_with_depth_passthrough() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.tree("/m/src", max_depth=2)
    assert child.calls == [("tree", {"path": "/src", "max_depth": 2, "columns": None})]


async def test_tree_rejects_a_bad_max_depth_before_dispatch() -> None:
    # The depth rule is the router's: sub-one or non-int classifies
    # invalid before any backend sees the call.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    for bad in (0, -1, "2", 1.5):
        result = await root.tree("/m", max_depth=bad)  # ty: ignore[invalid-argument-type]
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid
    assert child.calls == []


# ----------------------------------------------------------------------
# two-path shape: move / copy
# ----------------------------------------------------------------------


async def test_move_same_terminal_dispatches_localized_pair() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    result = await root.move(src="/m/a.txt", dest="/m/b.txt")
    assert result.success is True
    assert child.calls == [
        ("move", {"operations": [ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))]}),
    ]


async def test_two_path_cross_mount_move_rejected() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await root.move(src="/a/x.txt", dest="/b/y.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.cross_mount
    assert a.calls == [] and b.calls == []


async def test_two_path_batch_one_bad_pair_rejects_all() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await root.move(moves=[TwoPathOperation(src="/a/x.txt", dest="/a/y.txt"), ("/a/z.txt", "/b/w.txt")])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.cross_mount
    assert a.calls == [] and b.calls == []  # nothing half-executes


async def test_move_gates_both_endpoints() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m", permissions=read_write(read=["/frozen"]))
    src_frozen = await root.move(src="/m/frozen/a.txt", dest="/m/b.txt")
    dest_frozen = await root.move(src="/m/a.txt", dest="/m/frozen/b.txt")
    assert src_frozen.errors[0].kind is ErrorKind.read_only
    assert src_frozen.errors[0].path == "/m/frozen/a.txt"
    assert dest_frozen.errors[0].kind is ErrorKind.read_only
    assert dest_frozen.errors[0].path == "/m/frozen/b.txt"
    assert child.calls == []


async def test_copy_gates_dest_only() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m", permissions=read_write(read=["/frozen"]))
    result = await root.copy(src="/m/frozen/a.txt", dest="/m/b.txt")
    assert result.success is True  # read-only source is fine for copy
    assert child.calls == [
        ("copy", {"operations": [ResolvedPair(src=Path("/frozen/a.txt"), dest=Path("/b.txt"))]}),
    ]


async def test_two_path_unrouted_target_is_not_found_from_backend() -> None:
    # No mount catches "/nope" — it routes to the root's own storage, which
    # reports the missing source as not_found (there is no "no mount" state
    # anymore: every path resolves, at worst to the identity entry).
    root = AsyncVirtualFileSystem()
    result = await root.move(src="/nope/a.txt", dest="/nope/b.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.not_found


async def test_two_path_capability_gate_blocks() -> None:
    root = AsyncVirtualFileSystem()
    child = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(child, "/m")
    result = await root.move(src="/m/a.txt", dest="/m/b.txt")
    assert result.errors[0].kind is ErrorKind.unsupported


@pytest.mark.parametrize("op", ["move", "copy"])
async def test_replace_reaches_the_storage_only_when_true(op: str) -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage(transfer_replace="undoable")
    await root.add_mount(child, "/m")
    method = getattr(root, op)
    plain = await method(src="/m/a.txt", dest="/m/b.txt")
    assert plain.success is True
    assert "replace" not in child.calls[-1][1]
    explicit_false = await method(src="/m/a.txt", dest="/m/b.txt", replace=False)
    assert explicit_false.success is True
    assert "replace" not in child.calls[-1][1]
    replacing = await method(src="/m/a.txt", dest="/m/b.txt", replace=True)
    assert replacing.success is True
    assert child.calls[-1][1].get("replace") is True


@pytest.mark.parametrize("op", ["move", "copy"])
@pytest.mark.parametrize("trait_value", [None, "destructive"], ids=["missing", "wrong-value"])
async def test_a_storage_without_the_replace_trait_is_unsupported_and_never_called(
    op: str, trait_value: str | None
) -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage(transfer_replace=trait_value)
    await root.add_mount(child, "/m")
    method = getattr(root, op)
    refused = await method(src="/m/a.txt", dest="/m/b.txt", replace=True)
    assert refused.success is False
    assert [(error.kind, error.path) for error in refused.errors] == [(ErrorKind.unsupported, "/m")]
    assert "replace a file at a transfer's destination" in refused.errors[0].message
    assert child.calls == []


async def test_a_replacing_move_across_mounts_is_cross_mount() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage(transfer_replace="undoable")
    b = RecorderStorage(transfer_replace="undoable")
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await root.move(src="/a/x.txt", dest="/b/y.txt", replace=True)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.cross_mount
    assert a.calls == [] and b.calls == []


async def test_move_and_copy_destination_if_vids_routing_and_refusals() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage(transfer_replace="undoable")
    no_vid = RecorderStorage(vid=False, transfer_replace="undoable")
    await root.add_mount(child, "/m")
    await root.add_mount(no_vid, "/p")
    # 1. Replacing move and copy route if_vids (sources) and if_dest_vids (destinations) separately localized to /m.
    mv_ok = await root.move(
        moves=[("/m/a.txt", "/m/b.txt")],
        replace=True,
        if_vids={"/m/a.txt": VID},
        if_dest_vids={"/m/b.txt": OTHER_VID},
    )
    assert mv_ok.success is True
    assert child.calls[-1][1]["if_vids"] == {Path("/a.txt"): VID}
    assert child.calls[-1][1]["if_dest_vids"] == {Path("/b.txt"): OTHER_VID}
    cp_ok = await root.copy(
        copies=[("/m/a.txt", "/m/b.txt")],
        replace=True,
        if_vids={"/m/a.txt": VID},
        if_dest_vids={"/m/b.txt": OTHER_VID},
    )
    assert cp_ok.success is True
    assert child.calls[-1][1]["if_vids"] == {Path("/a.txt"): VID}
    assert child.calls[-1][1]["if_dest_vids"] == {Path("/b.txt"): OTHER_VID}
    # Single forms also accept both if_vid and if_dest_vid and omit empty kwargs.
    cp_single = await root.copy("/m/a.txt", "/m/b.txt", replace=True, if_vid=VID, if_dest_vid=OTHER_VID)
    assert cp_single.success is True
    assert child.calls[-1][1]["if_vids"] == {Path("/a.txt"): VID}
    assert child.calls[-1][1]["if_dest_vids"] == {Path("/b.txt"): OTHER_VID}
    cp_none = await root.copy(copies=[("/m/a.txt", "/m/b.txt")], replace=True)
    assert cp_none.success is True and "if_vids" not in child.calls[-1][1] and "if_dest_vids" not in child.calls[-1][1]
    # 2. Overlapping source/destination paths (self-pairs and chains) are unambiguous with role-named maps.
    for ok_call in (
        root.move("/m/a.txt", "/m/a.txt", replace=True, if_vid=VID, if_dest_vid=OTHER_VID),
        root.move(
            moves=[("/m/a.txt", "/m/b.txt"), ("/m/b.txt", "/m/c.txt")],
            replace=True,
            if_vids={"/m/b.txt": VID},
            if_dest_vids={"/m/b.txt": OTHER_VID},
        ),
        root.copy(
            copies=[("/m/a.txt", "/m/b.txt"), ("/m/b.txt", "/m/c.txt")],
            replace=True,
            if_vids={"/m/b.txt": VID},
            if_dest_vids={"/m/b.txt": OTHER_VID},
        ),
    ):
        assert (await ok_call).success is True
    child.calls.clear()
    # 3. Unknown source/destination keys name the exact parameter and noun, 0 calls.
    bad_src_mv = await root.move(moves=[("/m/a.txt", "/m/b.txt")], replace=True, if_vids={"/m/b.txt": VID})
    assert bad_src_mv.errors[0].kind is ErrorKind.invalid
    assert bad_src_mv.errors[0].message.endswith("each key of if_vids must be the path of a source in moves")
    bad_dst_mv = await root.move(moves=[("/m/a.txt", "/m/b.txt")], replace=True, if_dest_vids={"/m/a.txt": VID})
    assert bad_dst_mv.errors[0].message.endswith("each key of if_dest_vids must be the path of a destination in moves")
    bad_src_cp = await root.copy(copies=[("/m/a.txt", "/m/b.txt")], replace=True, if_vids={"/m/b.txt": VID})
    assert bad_src_cp.errors[0].message.endswith("each key of if_vids must be the path of a source in copies")
    bad_dst_cp = await root.copy(copies=[("/m/a.txt", "/m/b.txt")], replace=True, if_dest_vids={"/m/a.txt": VID})
    assert bad_dst_cp.errors[0].message.endswith("each key of if_dest_vids must be the path of a destination in copies")
    # 4. Duplicate normalized key -> invalid naming the exact parameter.
    dup = await root.copy(
        copies=[("/m/a.txt", "/m/b.txt")], replace=True, if_dest_vids={"/m/b.txt": VID, "/m//b.txt": OTHER_VID}
    )
    assert dup.success is False and dup.errors[0].message.endswith("if_dest_vids names one path twice")
    # 5. Empty batch with non-empty if_vids or if_dest_vids -> invalid.
    empty_cp = await root.copy(copies=[], replace=True, if_dest_vids={"/m/b.txt": VID})
    assert empty_cp.success is False and empty_cp.errors[0].kind is ErrorKind.invalid
    assert child.calls == []
    # 6. Mount without vid trait -> unsupported at mount path, 0 calls; partial keying of vid mount only succeeds.
    no_vid_res = await root.copy(copies=[("/p/a.txt", "/p/b.txt")], replace=True, if_dest_vids={"/p/b.txt": VID})
    assert [(e.kind, e.path) for e in no_vid_res.errors] == [(ErrorKind.unsupported, "/p")]
    assert no_vid.calls == []
    partial = await root.copy(
        copies=[("/m/a.txt", "/m/b.txt"), ("/p/a.txt", "/p/b.txt")], replace=True, if_dest_vids={"/m/b.txt": VID}
    )
    assert partial.success is True
    assert child.calls[-1][1]["if_dest_vids"] == {Path("/b.txt"): VID}
    assert "if_dest_vids" not in no_vid.calls[-1][1]


# ----------------------------------------------------------------------
# the busy guard: a verb may not change a live mount point
# ----------------------------------------------------------------------


async def test_delete_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.delete("/a")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_restore_addressing_a_bind_site_is_busy() -> None:
    # Restore lands on its address; a live binding there is EBUSY exactly
    # like delete's removal of it.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.restore("/a")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_destroy_at_a_mounts_trash_head_runs_its_pass() -> None:
    # A mount's trash head (/trash/m) dispatches to that mount's retention pass at /.vfs/trash.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/m")
    result = await root.destroy("/trash/m")
    assert result.success is True
    assert a.calls == [("destroy", {"path": "/.vfs/trash"})]


async def test_destroy_region_containing_bind_site_is_busy() -> None:
    # A deleted directory's set may lie above a mount point, so the subtree
    # form of the guard matters: a mount point inside the target refuses busy.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/data/a", parents=True)
    result = await root.destroy("/trash/data")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


@pytest.mark.parametrize("path", ["/m", "/data"])
async def test_destroy_of_a_live_path_holding_a_mount_names_the_trash_address_before_busy(path: str) -> None:
    # A live path is no destroy address whether or not a mount stands there, so the address refusal comes first.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/m")
    await root.add_mount(RecorderStorage(), "/data/a", parents=True)
    result = await root.destroy(path)
    assert result.success is False
    assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.invalid, path)]
    assert "`/trash/<path>`" in (result.errors[0].message or "")
    assert a.calls == []


async def test_delete_region_containing_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/data/a", parents=True)
    result = await root.delete("/data")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy


async def test_cascade_delete_refused_busy_when_region_holds_a_bind() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/data/m", parents=True)
    result = await root.delete("/data", cascade=True)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_grouped_delete_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.delete(paths=["/a"])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_move_onto_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await root.move(src="/a/x.txt", dest="/b")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == [] and b.calls == []


async def test_move_source_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.move(src="/a", dest="/z")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_move_region_containing_bind_site_is_busy() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/data/a", parents=True)
    result = await root.move(src="/data", dest="/moved")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.busy
    assert a.calls == []


async def test_copy_from_bind_site_is_not_busy() -> None:
    # Copy never disturbs its source, so copying *from* a mount point is fine;
    # only the destination is guarded — move guards both endpoints.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.copy(src="/a", dest="/a/backup")
    assert result.success is True
    assert a.calls == [
        ("copy", {"operations": [ResolvedPair(src=Path("/"), dest=Path("/backup"))]}),
    ]


# ----------------------------------------------------------------------
# endpoint-pair shape: mkedge
# ----------------------------------------------------------------------


async def test_mkedge_localizes_endpoints_on_shared_terminal() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    result = await root.mkedge(source="/m/a.py", target="/m/b.py", edge_type="imports")
    assert result.success is True
    expected_edge = Edge(source=Path("/a.py"), target=Path("/b.py"), edge_type="imports")
    assert child.calls == [("mkedge", {"edges": [expected_edge], "provenance": "system"})]


async def test_mkedge_cross_mount_rejected() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await root.mkedge(source="/a/x.py", target="/b/y.py", edge_type="imports")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.cross_mount
    assert a.calls == [] and b.calls == []


async def test_mkedge_rejects_bad_edge_type() -> None:
    fs = RecorderFS()
    result = await fs.mkedge(source="/a.py", target="/b.py", edge_type="im/ports")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_mkedge_missing_endpoints_is_not_found() -> None:
    # The funnel surfaces the backend's own classification untranslated.
    miss = refused("mkedge", ResultError(kind=ErrorKind.not_found, message="No such entry: /nope/a.py"))
    root = AsyncVirtualFileSystem(storage=CannedStorage({"mkedge": miss}))
    result = await root.mkedge(source="/nope/a.py", target="/nope/b.py", edge_type="imports")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.not_found


async def test_mkedge_capability_gate_blocks() -> None:
    root = AsyncVirtualFileSystem()
    child = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(child, "/m")
    result = await root.mkedge(source="/m/a.py", target="/m/b.py", edge_type="imports")
    assert result.errors[0].kind is ErrorKind.unsupported
    assert child.calls == []


async def test_mkedge_invalid_endpoints_rejected() -> None:
    fs = RecorderFS()
    bad_source = await fs.mkedge(source="/a\x00.py", target="/b.py", edge_type="imports")
    bad_target = await fs.mkedge(source="/a.py", target="/b\x00.py", edge_type="imports")
    assert bad_source.errors[0].kind is ErrorKind.invalid
    assert bad_target.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_mkedge_rejects_non_string_edge_type() -> None:
    fs = RecorderFS()
    result = await fs.mkedge(source="/a.py", target="/b.py", edge_type=123)  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_mkedge_refuses_the_reserved_fs_type() -> None:
    # "fs" is minted only at the row layer, mirroring parent_id — no
    # caller, sugar or batch, may ever author one.
    fs = RecorderFS()
    result = await fs.mkedge(source="/a.py", target="/b.py", edge_type="fs")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_mkedge_refuses_extracted_provenance() -> None:
    # 'extracted' is reserved to the rebuild extractor; a caller
    # stamping it directly refuses at the params gate.
    fs = RecorderFS()
    result = await fs.mkedge(
        source="/a.py",
        target="/b.py",
        edge_type="imports",
        provenance="extracted",  # ty: ignore[invalid-argument-type]
    )
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_mkedge_invalid_endpoint_beats_cross_mount() -> None:
    # Endpoint eligibility is a path fact — the same bad endpoint must
    # classify invalid on any topology, never cross_mount.
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m")
    for source in ("/", "/.vfs/ghost.py"):
        result = await root.mkedge(source=source, target="/m/b.py", edge_type="imports")
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid


async def test_mkedge_gates_the_target_endpoint_path() -> None:
    # An edge write mutates both endpoints' metadata sets, so a
    # region-denied target refuses before any dispatch.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m", permissions=read_write(read=["/b.py"]))
    result = await root.mkedge(source="/m/a.py", target="/m/b.py", edge_type="imports")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.read_only
    assert child.calls == []


async def test_mkedge_batch_form_dispatches_the_listed_edges() -> None:
    fs = RecorderFS()
    edge = Edge(source=Path("/a.py"), target=Path("/b.py"), edge_type="imports")
    result = await fs.mkedge(edges=[edge])
    assert result.success is True
    assert fs.calls == [("mkedge", {"edges": [edge], "provenance": "system"})]


async def test_mkedge_batch_rejects_non_edge_items() -> None:
    fs = RecorderFS()
    result = await fs.mkedge(edges=["not an edge"])  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_mkedge_empty_batch_is_a_no_op() -> None:
    fs = RecorderFS()
    result = await fs.mkedge(edges=[])
    assert result.success is True
    assert result.rows == ()
    assert fs.calls == []


async def test_mkedge_duplicate_identity_in_batch_is_refused() -> None:
    fs = RecorderFS()
    edge = Edge(source=Path("/a.py"), target=Path("/b.py"), edge_type="imports")
    result = await fs.mkedge(edges=[edge, edge])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert result.errors[0].message == "Invalid: duplicate imports edge in batch"
    assert (result.errors[0].path, result.errors[0].data) == ("/a.py", {"vfs.target": "/b.py"})
    assert fs.calls == []


async def test_rmedge_requires_edges_or_the_sugar_triple() -> None:
    result = await RecorderFS().rmedge()
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert "requires edges" in result.errors[0].message


# ----------------------------------------------------------------------
# fan-out shape: glob / grep / search
# ----------------------------------------------------------------------


@pytest.mark.parametrize("op", ["glob", "grep", "search"])
async def test_fanout_reaches_every_mount_in_table_order(op: str) -> None:
    root = AsyncVirtualFileSystem()
    a, b = EchoStorage(), EchoStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await _fan(root, op, **_storages_only(op))
    assert result.success is True
    assert result.paths == ("/a/hit.md", "/b/hit.md")  # rebased, mount-table order
    assert a.calls[0][0] == op and b.calls[0][0] == op
    # A child impl sees an unscoped call: no scope paths, and glob's
    # pattern-only seam has no scope channel at all.
    assert a.calls[0][1].get("paths", ()) == ()


@pytest.mark.parametrize("op", ["glob", "grep", "search"])
async def test_fanout_skips_incapable_terminal_with_info_record(op: str) -> None:
    # The incapable entry is never dispatched, and the gap goes on record
    # as an info-severity coverage entry — never a failure.
    root = AsyncVirtualFileSystem()
    a = EchoStorage()
    b = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await _fan(root, op, **_storages_only(op))
    assert result.success is True
    assert result.paths == ("/a/hit.md",)
    assert b.calls == []
    # search also skips the root entry (memory declares no search) — every
    # skip is an info-severity unsupported record anchored at its mount's path.
    assert all(e.kind is ErrorKind.unsupported and e.severity is Severity.info for e in result.errors)
    skip = next(e for e in result.errors if e.path == "/b")
    assert skip.source == "/b"


def _storages_only(op: str) -> dict[str, Any]:
    """The keywords that leave the tools' manuals out of a fanout, so the storages' own rows are compared."""
    return {"globs_not": NO_TOOLS} if op in {"glob", "grep", "search"} else {}


@pytest.mark.parametrize("op", ["glob", "grep", "search"])
async def test_fanout_scoped_routes_only_the_target_terminal(op: str) -> None:
    root = AsyncVirtualFileSystem()
    a, b = EchoStorage(), EchoStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    result = await _fan(root, op, paths=("/a/src",))
    assert result.success is True
    if op == "glob":
        # The root rides beside the uncomposed arm; its assertion rides
        # a stat probe against the same entry, never a sibling's.
        [(_, kwargs)] = [(o, kw) for o, kw in a.calls if o == "glob"]
        assert kwargs["patterns"] == ()
        assert kwargs["scope"] == ScopeChannel(roots=(Path("/src"),), arms=("*.py",), arms_not=())
        assert [o for o, _ in a.calls] == ["stat", "glob"]
    else:
        # Grep's root rides beside the subtree arm, search's too; the root's
        # own literal path (find's operand law) stays entry-wide, probe beside.
        [(_, kwargs)] = [(o, kw) for o, kw in a.calls if o == op]
        assert kwargs["globs"] == ("/src",)
        assert kwargs["scope"] == ScopeChannel(roots=(Path("/src"),), arms=("**",), arms_not=())
        assert kwargs["globs_not"] == ()
        assert [o for o, _ in a.calls] == ["stat", op]
    assert b.calls == []


async def test_fanout_scoped_incapable_terminal_is_unsupported() -> None:
    root = AsyncVirtualFileSystem()
    b = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(b, "/b")
    result = await root.glob("*.py", paths=("/b/src",))
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.unsupported
    assert b.calls == []


async def test_fanout_includes_self_storage_before_mounts() -> None:
    # The identity entry at "/" is an ordinary binding: it participates in
    # an unscoped fan-out alongside every mounted entry, self first.
    root = AsyncVirtualFileSystem()
    await root.write(path="/notes.md", content="alpha")
    child = EchoStorage()
    await root.add_mount(child, "/m")
    result = await root.glob("*.md")
    assert result.paths == ("/notes.md", "/m/hit.md")


async def test_fanout_with_no_capable_terminals_is_empty_success() -> None:
    # A root backend that declares no search, and no mounts: empty
    # success, with the skipped entry on record as info.
    fs = AsyncVirtualFileSystem(storage=EchoStorage(caps=frozenset({"read"})))
    result = await fs.search("anything")
    assert result.success is True
    assert len(result) == 0
    assert result.op == "search"
    [skip] = result.errors
    assert skip.severity is Severity.info
    assert skip.kind is ErrorKind.unsupported


async def test_fanout_rebase_overflow_classifies_instead_of_raising() -> None:
    # A child row valid in local coordinates but over 1024 once rebased is
    # loss on record: an `unaddressable` warning with the entry-local path
    # preserved; the sibling row survives and the envelope stays successful.
    root = AsyncVirtualFileSystem()
    mount = "/" + "m" * 30
    await root.add_mount(DeepRowStorage(), mount)
    result = await root.glob("**/*", paths=(mount,))
    assert result.success is True
    assert result.paths == (f"{mount}/ok.py",)
    [err] = result.errors
    assert err.kind is ErrorKind.unaddressable
    assert err.severity is Severity.warning
    assert err.source == mount
    assert err.data == {"vfs.overflow": {"local_path": DeepRowStorage.DEEP}}
    # re-addressability: every surviving path is valid input to the next request
    assert all(len(p) <= MAX_PATH_LENGTH and Path(p) is p for p in result.paths)


# ----------------------------------------------------------------------
# glob residual routing — namespace patterns crossing the mount seam
# ----------------------------------------------------------------------


async def test_glob_residuates_the_pattern_per_mount() -> None:
    # The worked example: the root entry sees the full pattern, the /data
    # mount sees the derivative with its bind segment consumed; every
    # non-pattern kwarg crosses the seam untouched.
    fs = RecorderFS(BindableStorage())
    data = RecorderStorage()
    await fs.add_mount(data, "/data")
    await fs.glob("/data/**/*.txt", ext=("txt",))
    [(_, root_kwargs)] = [(op, kw) for op, kw in fs.calls if op == "glob"]
    assert root_kwargs["patterns"] == ("/data/**/*.txt",)
    [(op, kwargs)] = data.calls
    assert op == "glob"
    assert kwargs["patterns"] == ("/**/*.txt",)
    assert kwargs["ext"] == ("txt",)


async def test_glob_dead_mount_is_never_dispatched_and_mints_no_record() -> None:
    # Routing, not capability: a mount the pattern cannot reach gets no
    # dispatch and no skip record — unlike a capability gap, which stays
    # on record whenever the mount is reachable.
    root = AsyncVirtualFileSystem()
    other = RecorderStorage()
    await root.add_mount(other, "/other")
    result = await root.glob("/data/**/*.py")
    assert result.success is True
    assert other.calls == []
    assert result.errors == []


async def test_glob_capability_skip_still_records_when_the_mount_is_reachable() -> None:
    root = AsyncVirtualFileSystem()
    incapable = RecorderStorage(caps=frozenset({"read"}))
    await root.add_mount(incapable, "/data")
    reachable = await root.glob("/data/*.py")
    assert incapable.calls == []
    [skip] = reachable.errors
    assert skip.kind is ErrorKind.unsupported and skip.severity is Severity.info
    assert skip.path == "/data"
    unreachable = await root.glob("/elsewhere/*.py")
    assert unreachable.errors == []  # dead and incapable: routing wins, no record


async def test_glob_capability_skip_survives_a_root_inside_the_entry() -> None:
    # A scope root strictly inside an incapable entry names rows that
    # entry holds, so its skip record must survive even though no
    # residual is ever computed for it.
    root = AsyncVirtualFileSystem()
    incapable = BindableStorage(caps=frozenset({"read", "stat", "ls", "mkdir"}))
    deep = EchoStorage()
    await root.add_mount(incapable, "/data")
    await root.add_mount(deep, "/data/sub/deep", parents=True)
    result = await root.glob("**/*.py", paths=("/data/sub",))
    assert result.success is True
    [skip] = [e for e in result.errors if e.kind is ErrorKind.unsupported]
    assert skip.path == "/data"


async def test_glob_multi_residual_members_share_one_dispatch() -> None:
    # ** can either span the nested bind segment or stop before it: both
    # derivatives are live, and they cross as one sorted batched call —
    # never a dispatch per member.
    root = AsyncVirtualFileSystem()
    data, api = BindableEchoStorage(), EchoStorage()
    await root.add_mount(data, "/data")
    await root.add_mount(api, "/data/api")
    result = await root.glob("/data/**/api/*.txt")
    assert [kw["patterns"] for op, kw in data.calls if op == "glob"] == [("/**/api/*.txt",)]
    assert [kw["patterns"] for op, kw in api.calls if op == "glob"] == [("/**/api/*.txt", "/*.txt")]
    assert result.paths.count("/data/api/hit.md") == 1


async def test_glob_scoped_composition_equals_the_absolute_idiom() -> None:
    # glob("src/*.py", paths=("/data",)) and glob("/data/src/*.py")
    # dispatch the same entry-local pattern; the scoped form additionally
    # probes its root for the existence assertion.
    for scope_paths in (("/data",), None):
        root = AsyncVirtualFileSystem()
        data = RecorderStorage()
        await root.add_mount(data, "/data")
        pattern = "src/*.py" if scope_paths else "/data/src/*.py"
        await root.glob(pattern, paths=scope_paths)
        [(_, kwargs)] = [(op, kw) for op, kw in data.calls if op == "glob"]
        assert kwargs["patterns"] == ("/src/*.py",)
        probes = [kw for op, kw in data.calls if op == "stat"]
        assert len(probes) == (1 if scope_paths else 0)


async def test_glob_scope_root_inside_a_mount_reads_root_relative() -> None:
    # The deliberate contract change: a leading slash anchors at the
    # scope root, so "/x/*.py" scoped to /data means /data/x/*.py — and
    # the root's existence assertion rides the entry-local stat probe.
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    await root.glob("/x/*.py", paths=("/data/sub",))
    [(_, kwargs)] = [(op, kw) for op, kw in data.calls if op == "glob"]
    assert kwargs["patterns"] == ()
    assert kwargs["scope"] == ScopeChannel(roots=(Path("/sub"),), arms=("/x/*.py",), arms_not=())
    [(_, probe)] = [(op, kw) for op, kw in data.calls if op == "stat"]
    assert probe["paths"] == [Path("/sub")]


async def test_glob_disjoint_roots_dispatch_their_own_patterns() -> None:
    # One batch, two roots: each mount receives the pattern anchored
    # under its own root, never its sibling's.
    root = AsyncVirtualFileSystem()
    data, logs = RecorderStorage(), RecorderStorage()
    await root.add_mount(data, "/data")
    await root.add_mount(logs, "/logs")
    await root.glob("src/*.py", paths=("/data", "/logs"))
    [(_, data_kwargs)] = [(op, kw) for op, kw in data.calls if op == "glob"]
    [(_, logs_kwargs)] = [(op, kw) for op, kw in logs.calls if op == "glob"]
    assert data_kwargs["patterns"] == ("/src/*.py",)
    assert logs_kwargs["patterns"] == ("/src/*.py",)


async def test_many_roots_into_one_entry_produce_one_batched_call() -> None:
    """The scale shape: N roots resolving into one entry are one storage
    call carrying the deduped roots beside the one arm plus one grouped
    probe — zero per-root glob dispatches."""
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    roots = (*(f"/data/d{i}" for i in range(8)), "/data/d0")
    await root.glob("*.py", paths=roots)
    [glob_call] = [kw for op, kw in data.calls if op == "glob"]
    assert glob_call["patterns"] == ()
    assert glob_call["scope"] == ScopeChannel(
        roots=tuple(Path(f"/d{i}") for i in range(8)), arms=("*.py",), arms_not=()
    )
    [probe] = [kw for op, kw in data.calls if op == "stat"]
    assert sorted(probe["paths"]) == sorted(Path(f"/d{i}") for i in range(8))


async def test_ten_thousand_roots_stay_two_calls() -> None:
    """The ETL scale row: contract-scale root batches reach storage as
    exactly one glob call and one probe call — dispatch count never
    grows with root count. The roots ride beside the arm, uncomposed."""
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    await root.glob("*.parquet", paths=tuple(f"/data/part{i:05}" for i in range(10_000)))
    assert [op for op, _ in data.calls] == ["stat", "glob"]
    [glob_call] = [kw for op, kw in data.calls if op == "glob"]
    assert glob_call["patterns"] == ()
    scope = glob_call["scope"]
    assert len(scope.roots) == 10_000
    assert scope.arms == ("*.parquet",)
    [probe] = [kw for op, kw in data.calls if op == "stat"]
    assert len(probe["paths"]) == 10_000


async def test_cap_expansion_across_many_roots_stays_one_call() -> None:
    """The scale pin for brace expansion: a cap-sized arm fan crossed
    with a large scope still reaches storage as one glob call plus
    one probe — the arms never multiply by the roots: both ride the
    scope channel side by side. The storage-side chunk math is pinned
    by the 1,100-arm dialect row; this row pins the dispatch shape."""
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    pattern = "*.{" + ",".join(f"e{i:02}" for i in range(64)) + "}"
    await root.glob(pattern, paths=tuple(f"/data/part{i:04}" for i in range(1_000)))
    assert [op for op, _ in data.calls] == ["stat", "glob"]
    [glob_call] = [kw for op, kw in data.calls if op == "glob"]
    assert glob_call["patterns"] == ()
    assert (len(glob_call["scope"].roots), len(glob_call["scope"].arms)) == (1_000, 64)
    [probe] = [kw for op, kw in data.calls if op == "stat"]
    assert len(probe["paths"]) == 1_000


async def test_glob_scoped_to_the_namespace_root_reaches_every_entry() -> None:
    # "/" is a region root covering every mount; it composes spatially
    # like any other root but is exempt from the probe — the namespace
    # root is the namespace itself, never a row to assert.
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    await root.glob("*.py", paths=("/",))
    [(op, kwargs)] = data.calls
    assert op == "glob"
    assert kwargs["patterns"] == ("/**/*.py",)


async def test_glob_root_in_a_stat_incapable_entry_is_undeterminable() -> None:
    # The probe's capability-skip posture: inability to answer is its
    # own outcome — a warning on record, never coerced to absent, never
    # a silent pass. The pattern dispatch still serves.
    root = AsyncVirtualFileSystem()
    incapable = RecorderStorage(caps=frozenset({"glob"}))
    await root.add_mount(incapable, "/data")
    result = await root.glob("*.py", paths=("/data/sub",))
    assert result.success is True
    [warning] = [e for e in result.errors if e.severity is Severity.warning]
    assert warning.kind is ErrorKind.unsupported
    assert warning.path == "/data/sub"
    assert [op for op, _ in incapable.calls] == ["glob"]


async def test_glob_missing_scope_root_still_asserts() -> None:
    # Roots are assertions: a pattern matching nothing is clean empty
    # success, but a missing root is a loud per-root error.
    root = AsyncVirtualFileSystem()
    result = await root.glob("**/*.py", paths=("/missing",))
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.not_found


async def test_glob_name_arm_broadcasts_verbatim() -> None:
    # Slash-free patterns are coordinate-free: no anchoring, no
    # residuation, every mount sees the same text.
    root = AsyncVirtualFileSystem()
    data = RecorderStorage()
    await root.add_mount(data, "/data")
    await root.glob("*.py")
    [(_, kwargs)] = data.calls
    assert kwargs["patterns"] == ("*.py",)


async def test_glob_row_cap_applies_once_across_residual_dispatches() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(BindableEchoStorage(), "/data")
    await root.add_mount(EchoStorage(), "/data/api")
    result = await root.glob("/data/**/api/*", max_count=1)
    assert len(result.rows) == 1


async def test_glob_invalid_pattern_refuses_before_any_routing() -> None:
    # The defect gate is the router's own: even a topology where every
    # mount is residual-dead still refuses loudly, and nothing dispatches.
    fs = RecorderFS(BindableStorage())
    data = RecorderStorage()
    await fs.add_mount(data, "/data")
    result = await fs.glob("/data/a**b.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert data.calls == []
    assert all(op != "glob" for op, _ in fs.calls)


# ----------------------------------------------------------------------
# fan-out demotion — the zero-progress rule at the merge seam
# ----------------------------------------------------------------------


async def test_fanout_one_dead_mount_demotes_to_warning() -> None:
    # One dead mount among live ones is loss on record, not failure: live
    # rows ship past the boundary bit, and the dead branch's error demotes
    # to a warning with kind, source, and retry class intact.
    root = AsyncVirtualFileSystem()
    await root.add_mount(EchoStorage(), "/live")
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.glob("*.md")
    assert result.success is True
    assert result.paths == ("/live/hit.md",)
    [warning] = [e for e in result.errors if e.severity is Severity.warning]
    assert warning.kind is ErrorKind.backend_unavailable
    assert warning.source == "/dead"
    assert warning.retry_class is RetryClass.transient


async def test_fanout_all_dead_branches_stay_fatal() -> None:
    # Zero progress across the region's branches: nothing demotes.
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/r/d1", parents=True)
    await root.add_mount(TransportFailStorage(), "/r/d2", parents=True)
    result = await root.glob("*.md", paths=("/r",))
    assert result.success is False
    assert {e.source for e in result.failures} == {"/r/d1", "/r/d2"}


async def test_scoped_dispatch_at_a_dead_mount_never_demotes() -> None:
    # An entry the caller named fails loudly, whatever its siblings produce.
    root = AsyncVirtualFileSystem()
    await root.add_mount(EchoStorage(), "/live")
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.grep("needle", paths=("/dead/src", "/live/src"))
    assert result.success is False
    [fatal] = result.failures
    assert fatal.kind is ErrorKind.backend_unavailable
    assert fatal.source == "/dead"


async def test_named_scope_subsumed_by_a_region_still_fails_loudly() -> None:
    # A sibling region covering a named entry subsumes its dispatch but
    # must not launder its failure into the demotion pool: the caller
    # named /dead/src, so the call fails whatever "/" produced.
    root = AsyncVirtualFileSystem()
    await root.add_mount(EchoStorage(), "/live")
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.grep("needle", paths=("/", "/dead/src"))
    assert result.success is False
    [fatal] = result.failures
    assert fatal.kind is ErrorKind.backend_unavailable
    assert fatal.source == "/dead"


# ----------------------------------------------------------------------
# fan-out result bounds — the caller's cap survives the merge
# ----------------------------------------------------------------------


async def test_glob_max_count_bounds_the_merged_result() -> None:
    # Two matching mounts, max_count=1: the bound holds after the merge
    # instead of multiplying by mount count.
    root = AsyncVirtualFileSystem()
    await root.add_mount(EchoStorage(), "/a")
    await root.add_mount(EchoStorage(), "/b")
    result = await root.glob("*.md", max_count=1)
    assert result.success is True
    assert len(result) == 1


async def test_non_positive_result_bound_is_invalid() -> None:
    root = AsyncVirtualFileSystem()
    for result in (await root.glob("*.md", max_count=0), await root.search("q", limit=-1)):
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid


async def test_non_integer_result_bound_is_invalid() -> None:
    # The bound rule is the router's: type garbage classifies before any
    # dispatch instead of raising at the check or the post-merge trim.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    for bad in ("5", 2.5):
        result = await root.glob("*", max_count=bad)  # ty: ignore[invalid-argument-type]
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid
    assert child.calls == []


async def test_glob_trim_keeps_merge_order_despite_scores() -> None:
    # A stray score on a later mount's row must not jump it past earlier
    # rows at the trim — glob's cap is order-preserving, never ranked.
    root = AsyncVirtualFileSystem()
    plain = CannedStorage({"glob": Rows[EntryRow](ops=("glob",), rows=[EntryRow(path=Path("/f1"))])})
    # A glob row has no score to hold: one a storage sends beside its path is dropped as the answer is read.
    stray = {"ops": ["glob"], "rows": [{"path": "/s1", "score": 9.9}]}
    scored = CannedStorage({"glob": Rows[EntryRow].model_validate(stray)})
    await root.add_mount(plain, "/a")
    await root.add_mount(scored, "/b")
    result = await root.glob("*", paths=("/a", "/b"), max_count=1)
    assert result.paths == ("/a/f1",)


# ----------------------------------------------------------------------
# grouped reads classify per-row; mutations reject the whole batch
# ----------------------------------------------------------------------


async def test_grouped_read_partial_rows_and_error_both_surface() -> None:
    # Reads classify per-row: a backend may answer some rows AND an
    # error for the same call, and the router merges both through as-is.
    partial = Rows[EntryRow](
        ops=("stat",),
        rows=[EntryRow(path=Path("/ok.txt"), kind="file")],
        errors=[ResultError(kind=ErrorKind.not_found, message="gone", path=Path("/missing.txt"))],
    )
    root = AsyncVirtualFileSystem()
    child = CannedStorage({"stat": partial})
    await root.add_mount(child, "/m")
    result = await root.stat(paths=["/m/ok.txt", "/m/missing.txt"])
    assert result.success is False
    assert result.paths == ("/m/ok.txt",)
    assert result.errors[0].kind is ErrorKind.not_found


async def test_path_batch_mutation_gates_capability_before_dispatch() -> None:
    # A delete batch spanning a capable and a capability-limited terminal
    # must dispatch to NEITHER — the capability check runs before any group
    # executes, like every other chokepoint.
    root = AsyncVirtualFileSystem()
    capable = RecorderStorage()
    limited = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(capable, "/cap")
    await root.add_mount(limited, "/lim")
    result = await root.delete(paths=["/cap/a.txt", "/lim/b.txt"])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.unsupported
    assert capable.calls == []  # not dispatched despite being capable


# ----------------------------------------------------------------------
# grouped shape: traverse
# ----------------------------------------------------------------------


async def test_traverse_rejects_unknown_and_centrality_methods() -> None:
    fs = RecorderFS()
    for method in ("pagerank", "not_a_method"):
        result = await fs.traverse(method, path="/a.py")
        assert result.success is False
        assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_traverse_path_routes_to_one_terminal() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.traverse("outbound", path="/m/a.py", depth=None)
    assert child.calls == [
        (
            "traverse",
            {
                "path": "/a.py",
                "method": "outbound",
                "depth": None,
                "edge_types": (),
                "edge_types_not": (),
                "minimal": False,
                "limit": 128,
                "columns": None,
            },
        )
    ]


async def test_traverse_paths_group_per_mount() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    await root.traverse("neighborhood", paths=["/a/x.py", "/b/y.py"], depth=2)
    assert len(a.calls) == 1 and len(b.calls) == 1
    assert a.calls[0][1]["paths"] == [Path("/x.py")]  # each mount walks only its own subgraph
    assert b.calls[0][1]["paths"] == [Path("/y.py")]
    assert a.calls[0][1]["method"] == "neighborhood"
    assert a.calls[0][1]["depth"] == 2


# ----------------------------------------------------------------------
# batch-entry writes
# ----------------------------------------------------------------------


async def test_write_entries_batch_groups_and_localizes() -> None:
    root = AsyncVirtualFileSystem()
    a, b = RecorderStorage(), RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b")
    entries = [Entry(path=Path("/a/f.txt"), content="x"), Entry(path=Path("/b/g.txt"), content="y")]
    result = await root.write(entries)
    assert result.success is True
    assert len(a.calls) == 1 and len(b.calls) == 1
    (a_entry,) = a.calls[0][1]["entries"]
    assert a_entry.path == "/f.txt"
    assert a.calls[0][1]["if_absent"] is False


VID = "0123456789abcdef0123"
OTHER_VID = "fedcba9876543210fedc"


async def test_if_vid_reaches_the_storage_keyed_by_its_own_path() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.write(path="/m/f.txt", content="x", if_vid=VID)
    assert child.calls[0][1]["if_vids"] == {Path("/f.txt"): VID}
    await root.write(path="/m/f.txt", content="x", if_vid=ABSENT)
    assert child.calls[1][1]["if_vids"] == {Path("/f.txt"): ABSENT}


async def test_a_call_that_requires_nothing_passes_no_if_vids() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.write(path="/m/f.txt", content="x")
    await root.write([Entry(path=Path("/m/g.txt"), content="y")])
    assert [("if_vids" in kwargs) for _, kwargs in child.calls] == [False, False]


# One file on the mount at / and one on the mount at /b.
_ON_BOTH_MOUNTS = ("/f.txt", "/b/f.txt")


def _edges() -> list[Edge]:
    return [
        Edge(source=Path("/x.py"), target=Path("/y.py"), edge_type="ref"),
        Edge(source=Path("/b/x.py"), target=Path("/b/y.py"), edge_type="ref"),
    ]


# Each of the nineteen forms of the eleven keyed verbs, with the number of mounts it reaches at / and /b.
KEYED_FORMS: list[tuple[str, int, Callable[..., Any]]] = [
    ("write-path", 1, lambda fs, **kw: fs.write(path="/b/f.txt", content="x", **kw)),
    ("write-entries", 2, lambda fs, **kw: fs.write([Entry(path=Path(p), content="x") for p in _ON_BOTH_MOUNTS], **kw)),
    ("edit-path", 1, lambda fs, **kw: fs.edit("/f.txt", "a", "b", **kw)),
    ("edit-paths", 2, lambda fs, **kw: fs.edit(old="a", new="b", paths=_ON_BOTH_MOUNTS, **kw)),
    ("delete-path", 1, lambda fs, **kw: fs.delete("/f.txt", **kw)),
    ("delete-paths", 2, lambda fs, **kw: fs.delete(paths=_ON_BOTH_MOUNTS, **kw)),
    ("restore-path", 1, lambda fs, **kw: fs.restore("/b/f.txt", **kw)),
    ("restore-paths", 2, lambda fs, **kw: fs.restore(paths=_ON_BOTH_MOUNTS, **kw)),
    ("move-pair", 1, lambda fs, **kw: fs.move("/a", "/c", **kw)),
    ("move-batch", 2, lambda fs, **kw: fs.move(moves=[("/a", "/c"), ("/b/a", "/b/c")], **kw)),
    ("copy-pair", 1, lambda fs, **kw: fs.copy("/b/a", "/b/c", **kw)),
    ("copy-batch", 2, lambda fs, **kw: fs.copy(copies=[("/a", "/c"), ("/b/a", "/b/c")], **kw)),
    ("mkedge-sugar", 1, lambda fs, **kw: fs.mkedge(source="/x.py", target="/y.py", edge_type="ref", **kw)),
    ("mkedge-batch", 2, lambda fs, **kw: fs.mkedge(_edges(), **kw)),
    ("rmedge-sugar", 1, lambda fs, **kw: fs.rmedge(source="/b/x.py", target="/b/y.py", edge_type="ref", **kw)),
    ("rmedge-batch", 2, lambda fs, **kw: fs.rmedge(_edges(), **kw)),
    ("mkdir", 1, lambda fs, **kw: fs.mkdir("/d", **kw)),
    ("grant", 1, lambda fs, **kw: fs.grant("/b/d", "bob", "read", **kw)),
    ("revoke", 1, lambda fs, **kw: fs.revoke("/d", "bob", **kw)),
]


FACES = ("AsyncVirtualFileSystem", "AsyncSession", "VirtualFileSystem", "Session")


def _on_two_replaying_mounts(face: str, call: Callable[..., Any], **kw: Any) -> list[RecorderStorage]:
    """Run *call* on *face* over replaying doubles at ``/`` and ``/b``, as ALICE, and return the two doubles.

    A router face names ALICE on the call and a session holds her; a sync face runs outside any event loop.
    """
    root, child = BindableStorage(replay=True), BindableStorage(replay=True)

    def reset() -> None:
        for storage in (root, child):
            storage.calls.clear()
            storage.authorities.clear()

    async def on_the_async_faces() -> Rows[Any]:
        fs = AsyncVirtualFileSystem(storage=root)
        try:
            await fs.add_mount(child, "/b")
            reset()
            if face == "AsyncVirtualFileSystem":
                return await call(fs, authority=ALICE, **kw)
            return await call(await fs.session(authority=ALICE), **kw)
        finally:
            await fs.close()

    if face.startswith("Async"):
        result = asyncio.run(on_the_async_faces())
    else:
        with VirtualFileSystem(storage=root) as sync_fs:
            sync_fs.add_mount(child, "/b")
            reset()
            if face == "VirtualFileSystem":
                result = call(sync_fs, authority=ALICE, **kw)
            else:
                result = call(sync_fs.session(authority=ALICE), **kw)
    assert result.success is True, (face, result)
    return [root, child]


@pytest.mark.parametrize("face", FACES)
@pytest.mark.parametrize(("label", "mounts", "call"), KEYED_FORMS, ids=[label for label, _, _ in KEYED_FORMS])
def test_each_key_reaches_only_its_mutating_storage_call(
    label: str, mounts: int, call: Callable[..., Any], face: str
) -> None:
    """Breaks if a face, a session or a route drops the key from one slice, sends it elsewhere, or sends a None key."""
    assert len(KEYED_FORMS) == 19
    op = label.split("-")[0]
    doubles = _on_two_replaying_mounts(face, call, request_key="K-1")
    keyed = [(op_, kwargs) for storage in doubles for op_, kwargs in storage.calls]
    authorities = [a for storage in doubles for a in storage.authorities]
    carrying = [kwargs for op_, kwargs in keyed if "request_key" in kwargs]
    assert len(carrying) == mounts, (face, label)
    assert all(op_ == op and kwargs["request_key"] == "K-1" for op_, kwargs in keyed if "request_key" in kwargs)
    assert set(authorities) == {ALICE}, (face, label)
    for extra in ({"request_key": None}, {}):
        bare = _on_two_replaying_mounts(face, call, **extra)
        keyless = [(op_, kwargs) for storage in bare for op_, kwargs in storage.calls]
        assert not any("request_key" in kwargs for _op, kwargs in keyless), label
        # The key rides beside the slice's own local paths and arguments, and changes none of them.
        stripped = [(op_, _timeless(kwargs, drop="request_key")) for op_, kwargs in keyed]
        assert stripped == [(op_, _timeless(kwargs)) for op_, kwargs in keyless], label


def _timeless(kwargs: dict[str, Any], drop: str = "") -> dict[str, Any]:
    """A recorded call's keywords with each entry shown as its path and body, since its stamps are the clock's."""
    shown = {key: value for key, value in kwargs.items() if key != drop}
    if "entries" in shown:
        shown["entries"] = [(entry.path, entry.content) for entry in shown["entries"]]
    return shown


async def test_a_keyless_write_reaches_a_storage_that_takes_no_request_key() -> None:
    storage = StrictWriteStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    assert (await fs.write(path="/f.txt", content="x", request_key=None, authority=ALICE)).success is True
    assert (await fs.write(path="/f.txt", content="x", authority=ALICE)).success is True
    assert [op for op, _kwargs in storage.calls] == ["write", "write"]


class _BarrierStorage(BindableStorage):
    """A replaying double whose write waits at one event, so two writes are in flight at once."""

    def __init__(self) -> None:
        super().__init__(replay=True)
        self.release = asyncio.Event()
        self.both_in = asyncio.Event()
        self.entered = 0

    async def write(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Change]:
        self.entered += 1
        if self.entered == 2:
            self.both_in.set()
        await self.release.wait()
        return self._answer("write", kwargs, authority)


async def test_two_keyed_calls_in_flight_keep_their_own_keys() -> None:
    storage = _BarrierStorage()
    fs = AsyncVirtualFileSystem(storage=storage)

    async def release() -> None:
        await storage.both_in.wait()
        storage.release.set()

    await asyncio.gather(
        fs.write(path="/one.txt", content="1", request_key="K-one", authority=ALICE),
        fs.write(path="/two.txt", content="2", request_key="K-two", authority=ALICE),
        release(),
    )
    keys = {kwargs["entries"][0].path: kwargs["request_key"] for _op, kwargs in storage.calls}
    assert keys == {"/one.txt": "K-one", "/two.txt": "K-two"}


async def test_write_append_reaches_the_storage_with_the_tail_as_its_one_entry() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.write(path="/m/log.txt", content="line\n", append=True, if_vid=VID)
    kwargs = child.calls[0][1]
    assert [(entry.path, entry.content) for entry in kwargs["entries"]] == [("/log.txt", "line\n")]
    assert (kwargs["append"], kwargs["if_absent"], kwargs["if_vids"]) == (True, False, {Path("/log.txt"): VID})
    await root.write(path="/m/log.txt", content="line\n")
    assert child.calls[1][1]["append"] is False


async def test_if_vids_go_to_the_mount_of_each_key() -> None:
    root = AsyncVirtualFileSystem()
    a, b, c = RecorderStorage(), RecorderStorage(), RecorderStorage()
    for storage, path in ((a, "/a"), (b, "/b"), (c, "/c")):
        await root.add_mount(storage, path)
    entries = [Entry(path=Path(f"/{mount}/{name}.txt"), content="x") for mount in "abc" for name in ("f", "g")]
    required = {"/a/f.txt": VID, "/a/g.txt": ABSENT, "/b/g.txt": OTHER_VID}
    assert (await root.write(entries, if_vids=required)).success is True
    assert a.calls[0][1]["if_vids"] == {Path("/f.txt"): VID, Path("/g.txt"): ABSENT}
    assert b.calls[0][1]["if_vids"] == {Path("/g.txt"): OTHER_VID}
    assert "if_vids" not in c.calls[0][1]


@pytest.mark.parametrize(
    "key",
    ["/a/other.txt", "/a/d", "/z/f.txt", "f.txt"],
    ids=["no-entry", "a-directory-entry", "another-mount", "not-a-path"],
)
async def test_a_key_that_names_no_target_of_the_call_is_invalid(key: str) -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    entries = [Entry(path=Path("/a/f.txt"), content="x"), Entry(path=Path("/a/d"), kind="directory")]
    result = await root.write(entries, if_vids={"/a/f.txt": VID, key: VID})
    assert [(error.kind, error.data) for error in result.errors] == [(ErrorKind.invalid, {"raw": key})]
    assert result.errors[0].message.endswith("each key of if_vids must be the path of a file in entries")
    assert a.calls == []


async def test_write_if_vids_with_no_entries_is_invalid() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await root.write([], if_vids={"/a/f.txt": VID})
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    assert "if_vids" in result.errors[0].message
    assert (await root.write([])).success is True
    assert a.calls == []


async def test_if_vids_that_names_one_path_twice_is_invalid() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    entries = [Entry(path=Path("/a/f.txt"), content="x")]
    result = await root.write(entries, if_vids={"/a/f.txt": VID, "/a//f.txt": OTHER_VID})
    assert [(error.kind, error.data) for error in result.errors] == [(ErrorKind.invalid, {"raw": "/a//f.txt"})]
    assert result.errors[0].message.endswith("if_vids names one path twice")
    assert a.calls == []


async def test_a_mount_whose_storage_issues_no_vid_refuses_a_required_change() -> None:
    root = AsyncVirtualFileSystem()
    plain = RecorderStorage(vid=False)
    await root.add_mount(plain, "/p")
    refused = await root.write(path="/p/f.txt", content="x", if_vid=VID)
    assert [(error.kind, error.path) for error in refused.errors] == [(ErrorKind.unsupported, "/p")]
    assert refused.errors[0].message.endswith(
        "the storage mounted here issues no vid, so a change there cannot require one"
    )
    assert plain.calls == []
    assert (await root.write(path="/p/f.txt", content="x")).success is True
    assert len(plain.calls) == 1


# The single and the batch form of each verb that takes a required vid, called at the router.
SINGLE: dict[str, Callable[..., Awaitable[Rows[Change]]]] = {
    "write": lambda root, path, **kw: root.write(path=path, content="x", **kw),
    "edit": lambda root, path, **kw: root.edit(path, old="a", new="b", **kw),
    "delete": lambda root, path, **kw: root.delete(path, **kw),
    "move": lambda root, path, **kw: root.move(path, path + ".moved", **kw),
    "copy": lambda root, path, **kw: root.copy(path, path + ".copied", **kw),
    "restore": lambda root, path, **kw: root.restore(path, **kw),
}
BATCH: dict[str, Callable[..., Awaitable[Rows[Change]]]] = {
    "write": lambda root, paths, **kw: root.write([Entry(path=Path(p), content="x") for p in paths], **kw),
    "edit": lambda root, paths, **kw: root.edit(paths=paths, edits=[EditOperation("a", "b")], **kw),
    "delete": lambda root, paths, **kw: root.delete(paths=paths, **kw),
    "move": lambda root, paths, **kw: root.move(moves=[(p, p + ".moved") for p in paths], **kw),
    "copy": lambda root, paths, **kw: root.copy(copies=[(p, p + ".copied") for p in paths], **kw),
    "restore": lambda root, paths, **kw: root.restore(paths=paths, **kw),
}
NOUNS = {
    "write": "a file in entries",
    "edit": "one of paths",
    "delete": "one of paths",
    "move": "a source in moves",
    "copy": "a source in copies",
    "restore": "one of paths",
}


@pytest.mark.parametrize("verb", list(SINGLE))
async def test_each_verb_hands_its_storage_one_key_without_the_mount(verb: str) -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await SINGLE[verb](root, "/m/f.txt", if_vid=VID)
    await SINGLE[verb](root, "/m/f.txt")
    assert [kwargs.get("if_vids") for _, kwargs in child.calls] == [{Path("/f.txt"): VID}, None]
    assert "if_vids" not in child.calls[1][1]


@pytest.mark.parametrize("verb", list(BATCH))
async def test_each_verb_routes_its_keys_to_the_mount_of_each(verb: str) -> None:
    root = AsyncVirtualFileSystem()
    a, b, c = RecorderStorage(), RecorderStorage(), RecorderStorage()
    for storage, path in ((a, "/a"), (b, "/b"), (c, "/c")):
        await root.add_mount(storage, path)
    paths = [f"/{mount}/{name}.txt" for mount in "abc" for name in ("f", "g")]
    assert (await BATCH[verb](root, paths, if_vids={"/a/f.txt": VID, "/b/g.txt": OTHER_VID})).success is True
    assert a.calls[0][1]["if_vids"] == {Path("/f.txt"): VID}
    assert b.calls[0][1]["if_vids"] == {Path("/g.txt"): OTHER_VID}
    assert "if_vids" not in c.calls[0][1]


@pytest.mark.parametrize("verb", list(BATCH))
async def test_each_verb_refuses_a_key_that_names_no_target(verb: str) -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await BATCH[verb](root, ["/a/f.txt"], if_vids={"/a/f.txt": VID, "/a/other.txt": VID})
    assert [(error.kind, error.data) for error in result.errors] == [(ErrorKind.invalid, {"raw": "/a/other.txt"})]
    assert result.errors[0].message.endswith(f"each key of if_vids must be the path of {NOUNS[verb]}")
    twice = await BATCH[verb](root, ["/a/f.txt"], if_vids={"/a/f.txt": VID, "/a//f.txt": VID})
    assert [error.message.endswith("if_vids names one path twice") for error in twice.errors] == [True]
    assert a.calls == []


@pytest.mark.parametrize("verb", list(BATCH))
async def test_each_verb_refuses_a_key_beside_an_empty_batch(verb: str) -> None:
    """Mutation guarded: an empty batch answered before its keys are matched, which drops a key that names nothing."""
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    result = await BATCH[verb](root, [], if_vids={"/a/f.txt": VID})
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    assert a.calls == []


@pytest.mark.parametrize("verb", list(SINGLE))
async def test_each_verb_refuses_a_required_vid_where_the_storage_issues_none(verb: str) -> None:
    root = AsyncVirtualFileSystem()
    plain = RecorderStorage(vid=False)
    await root.add_mount(plain, "/p")
    refused = await SINGLE[verb](root, "/p/f.txt", if_vid=VID)
    assert [(error.kind, error.path) for error in refused.errors] == [(ErrorKind.unsupported, "/p")]
    assert plain.calls == []
    assert (await SINGLE[verb](root, "/p/f.txt")).success is True
    assert len(plain.calls) == 1


async def test_write_a_stale_key_on_one_mount_refuses_that_mount_and_lands_the_other() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(), "/a")
    await root.add_mount(InMemoryStorage(), "/b")
    seed = [Entry(path=Path(path), content="v1") for path in ("/a/f.txt", "/b/g.txt")]
    assert (await root.write(seed)).success is True
    assert (await root.write(path="/a/f.txt", content="v2")).success is True
    both = [Entry(path=Path(path), content="new") for path in ("/a/f.txt", "/b/g.txt")]
    first = vid_in(await root.stat(path="/b/g.txt"))
    stale = vid_in(await root.stat(path="/a/f.txt"))
    assert (await root.write(path="/a/f.txt", content="v3")).success is True
    result = await root.write(both, if_vids={"/a/f.txt": stale, "/b/g.txt": first})
    stored = (await root.stat(path="/a/f.txt")).rows[0]
    assert [(error.kind, error.path, error.data) for error in result.errors] == [
        (ErrorKind.conflict, "/a/f.txt", {"version": 3, "vid": stored.vid})
    ]
    assert [(o.path, o.status, o.version) for o in result.rows] == [("/b/g.txt", "updated", 2)]
    bodies = [(await root.read(path=path)).rows[0].content for path in ("/a/f.txt", "/b/g.txt")]
    assert bodies == ["v3", "new"]
    await root.close()


async def test_write_entries_dispatch_is_depth_sorted_and_stable() -> None:
    # Parents-before-children dispatch; same-depth entries keep caller order.
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    await root.add_mount(a, "/a")
    entries = [
        Entry(path=Path("/a/d/one.txt"), content="1"),
        Entry(path=Path("/a/top.txt"), content="t"),
        Entry(path=Path("/a/d/two.txt"), content="2"),
    ]
    result = await root.write(entries, parents=True)
    assert result.success is True
    dispatched = [str(e.path) for e in a.calls[0][1]["entries"]]
    assert dispatched == ["/top.txt", "/d/one.txt", "/d/two.txt"]


async def test_write_entries_child_before_parent_adjudicates_as_a_set() -> None:
    # No parents flag: the batch supplies its own parent, in any order.
    root = AsyncVirtualFileSystem()
    entries = [
        Entry(path=Path("/data/new.csv"), content="x"),
        Entry(path=Path("/data"), kind="directory"),
    ]
    result = await root.write(entries)
    assert result.success is True
    statuses = {str(o.path): o.status for o in result.rows}
    assert statuses == {"/data": "created", "/data/new.csv": "created"}


async def test_write_entries_one_read_only_target_rejects_all() -> None:
    root = AsyncVirtualFileSystem()
    a = RecorderStorage()
    b = RecorderStorage()
    await root.add_mount(a, "/a")
    await root.add_mount(b, "/b", permissions="read")
    entries = [Entry(path=Path("/a/f.txt"), content="x"), Entry(path=Path("/b/g.txt"), content="y")]
    result = await root.write(entries)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.read_only
    assert a.calls == [] and b.calls == []  # gated before any dispatch


async def test_write_entries_missing_parent_is_not_found() -> None:
    root = AsyncVirtualFileSystem()
    result = await root.write(entries=[Entry(path=Path("/missing/f.txt"), content="x")])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.not_found


async def test_write_entries_capability_gate_blocks() -> None:
    root = AsyncVirtualFileSystem()
    child = EchoStorage(caps=frozenset({"read"}))
    await root.add_mount(child, "/m")
    result = await root.write(entries=[Entry(path=Path("/m/f.txt"), content="x")])
    assert result.errors[0].kind is ErrorKind.unsupported
    assert child.calls == []


async def test_write_entries_beneath_the_meta_root_are_rejected() -> None:
    # The meta root, the trash view and every other path beneath /.vfs are ingress-refused.
    fs = RecorderFS()
    for path in ("/.vfs", "/.vfs/docs/x.txt"):
        result = await fs.write(entries=[Entry(path=Path(path))])
        assert [(e.kind, e.path) for e in result.errors] == [(ErrorKind.invalid, Path(path))]
    assert fs.calls == []


# ----------------------------------------------------------------------
# hop budget — fan-out and tree answer finitely, never hang
# ----------------------------------------------------------------------


@pytest.mark.parametrize("op", ["glob", "grep", "search"])
async def test_fanout_with_zero_hop_budget_is_budget_exhausted(op: str) -> None:
    root = AsyncVirtualFileSystem(hop_budget=0)
    await root.add_mount(EchoStorage(), "/m")
    result = await _fan(root, op)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.budget_exhausted


async def test_tree_with_zero_hop_budget_is_budget_exhausted() -> None:
    root = AsyncVirtualFileSystem(hop_budget=0)
    result = await root.tree("/")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.budget_exhausted


async def test_hop_budget_charged_once_per_call_not_per_binding() -> None:
    # A single fan-out request costs one hop regardless of how many entries
    # it fans out to.
    root = AsyncVirtualFileSystem(hop_budget=1)
    await root.add_mount(EchoStorage(), "/a")
    await root.add_mount(EchoStorage(), "/b")
    result = await root.glob("*.md")
    assert result.success is True
    assert set(result.paths) == {"/a/hit.md", "/b/hit.md"}


async def test_hop_budget_resets_between_calls() -> None:
    # The budget is per-request (a context var reset on the way out);
    # consuming it on one call must not starve the next.
    root = AsyncVirtualFileSystem(hop_budget=1)
    await root.add_mount(EchoStorage(), "/m")
    first = await root.glob("*.md")
    second = await root.glob("*.md")
    assert first.success is True
    assert second.success is True


# ----------------------------------------------------------------------
# backend_unavailable — a dead wire peer classifies, never raises
# ----------------------------------------------------------------------


async def test_transport_error_classifies_backend_unavailable() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.read("/dead/f.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert result.op == "read"


async def test_transport_error_message_names_the_failure() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.stat("/dead/f.txt")
    assert "peer is gone" in result.errors[0].message


async def test_transport_error_at_root_storage_reports_root_path() -> None:
    fs = AsyncVirtualFileSystem(storage=TransportFailStorage())
    result = await fs.read("/f.txt")
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert result.errors[0].path == "/"


async def test_backend_unavailable_keeps_the_binding_bound() -> None:
    # Keep-and-error: a dead backend never auto-unbinds; a second call still
    # reaches it and classifies the same way.
    root = AsyncVirtualFileSystem()
    dead = TransportFailStorage()
    await root.add_mount(dead, "/dead")
    first = await root.read("/dead/f.txt")
    second = await root.read("/dead/f.txt")
    assert first.errors[0].kind is ErrorKind.backend_unavailable
    assert second.errors[0].kind is ErrorKind.backend_unavailable
    assert len(dead.calls) == 2  # both calls actually reached the backend


async def test_an_in_doubt_commit_names_its_mount_and_renders_the_refresh_directive() -> None:
    """Guards the rebase of an in-doubt answer: the mount is its locus, and the line says to read before a retry."""
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(), "/m")
    with seams.installed("mutate:after-commit", _lost_reply):
        result = await root.write(path="/m/f.txt", content="x")
    [error] = result.errors
    assert (error.kind, error.source, error.path) == (ErrorKind.in_doubt, Path("/m"), None)
    [line] = [line.strip() for line in str(result).splitlines() if line.strip().startswith("ERROR")]
    assert line.startswith("ERROR mount /m: Outcome unknown")
    assert line.endswith("(retry: refresh)")
    await root.close()


async def test_a_two_mount_write_in_doubt_on_one_mount_keeps_the_other_mounts_row() -> None:
    """Guards a doubt on one mount spread to the other: each mount commits its own slice."""
    root = AsyncVirtualFileSystem()
    await root.add_mount(InMemoryStorage(), "/a")
    await root.add_mount(InMemoryStorage(), "/b")
    replies: list[str] = []

    async def first_reply_lost() -> None:
        replies.append("reply")
        if len(replies) == 1:
            await _lost_reply()

    both = [Entry(path=Path("/a/f.txt"), content="x"), Entry(path=Path("/b/g.txt"), content="y")]
    with seams.installed("mutate:after-commit", first_reply_lost):
        result = await root.write(both)
    assert result.success is False
    [row] = result.rows
    [error] = result.errors
    assert error.kind is ErrorKind.in_doubt
    assert {Path("/" + str(row.path).split("/")[1]), error.source} == {Path("/a"), Path("/b")}
    assert len(replies) == 2
    assert [(await root.stat(path=path)).success for path in ("/a/f.txt", "/b/g.txt")] == [True, True]
    await root.close()


# ----------------------------------------------------------------------
# router edge and error branches
# ----------------------------------------------------------------------


async def test_dispatch_reaches_the_backend_method() -> None:
    class PathEchoStorage(RecorderStorage):
        async def read(
            self, *, path: Path | None = None, authority: Authority | None = None, **kwargs: Any
        ) -> Rows[EntryRow]:
            return Rows[EntryRow](ops=("read",), rows=[EntryRow(path=Path(str(path)))])

    result = await AsyncVirtualFileSystem(storage=PathEchoStorage()).read("/f.txt")
    assert result.paths == ("/f.txt",)


async def test_funnel_backstop_answers_unsupported_when_capability_overclaims() -> None:
    # A capability snapshot may overclaim what the backend implements (a
    # policy bug); the funnel's own family check backstops it — unsupported,
    # never a raw AttributeError.
    class OverclaimingStorage(ReadFamilyStorage):
        def capabilities(self) -> frozenset[Op]:
            return ALL_OPS

    fs = AsyncVirtualFileSystem(storage=OverclaimingStorage())
    gated = await fs.write(path="/f.txt", content="x")  # passes the gate (caps lie)
    assert gated.success is False
    assert gated.errors[0].kind is ErrorKind.unsupported
    assert gated.op == "write"


@pytest.mark.parametrize("op", sorted(ALL_OPS - {"read", "stat", "ls", "tree"}))
async def test_every_guarded_funnel_arm_backstops_a_missing_family(op: str) -> None:
    # Each non-read arm's family guard answers unsupported for a backend that
    # only implements the read family — the backstop behind the gate,
    # exercised arm by arm by calling the funnel directly.
    class OverclaimingStorage(ReadFamilyStorage):
        def capabilities(self) -> frozenset[Op]:
            return ALL_OPS

    fs = AsyncVirtualFileSystem(storage=OverclaimingStorage())
    mount = fs._mounts[Path("/")]
    result = await fs._call_storage(mount, op, ANSWERS[op])  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.unsupported
    assert result.op == op


async def test_exec_dispatches_through_the_funnel_to_the_backend() -> None:
    fs = RecorderFS()
    result = await fs.exec("/tool", arguments={"x": 1})
    assert result.success is True
    handed = {"path": "/tool", "args": (), "arguments": {"x": 1}, "stdin": None, "cwd": "/", "env": None}
    assert fs.calls == [("exec", handed)]


async def test_funnel_fails_loud_on_an_unknown_op() -> None:
    # A string outside the Op vocabulary is a router bug: assert_never
    # raises rather than guessing a dispatch.
    fs = AsyncVirtualFileSystem()
    mount = fs._mounts[Path("/")]
    with pytest.raises(AssertionError):
        await fs._call_storage(mount, "bogus", Outcome)  # ty: ignore[invalid-argument-type]


async def test_a_storage_that_answers_a_verb_with_another_type_is_at_fault() -> None:
    # An answer is held to its verb's type where the router receives it, so
    # rows of another verb never reach a caller under the wrong annotation.
    class Mistyped(RecorderStorage):
        async def grep(self, *, authority: Authority | None = None, **kwargs: Any) -> Rows[Any]:
            return Rows[EntryRow](ops=("grep",))

    root = AsyncVirtualFileSystem()
    await root.add_mount(Mistyped(), "/data")
    with pytest.raises(TypeError, match=r"expected an answer of Rows\[GrepHit\], and got one of Rows\[EntryRow\]"):
        await root.grep("x")


async def test_route_single_requires_exactly_one_input() -> None:
    fs = RecorderFS()
    neither = await fs.read()
    both = await fs.read("/f.txt", paths=["/f.txt"])
    assert neither.success is False and neither.errors[0].kind is ErrorKind.invalid
    assert both.success is False and both.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_stat_and_ls_route_and_localize() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.stat("/m/f.txt")
    await root.ls("/m/dir")
    assert child.calls == [
        ("stat", {"path": "/f.txt", "columns": None}),
        ("ls", {"path": "/dir", "columns": None}),
    ]


async def test_grouped_paths_empty_list_is_empty_success() -> None:
    fs = RecorderFS()
    result = await fs.read(paths=[])
    assert result.success is True
    assert len(result) == 0
    assert (result.errors, fs.calls) == ([], [])


async def test_grouped_paths_mutation_gate_rejects_invalid_target() -> None:
    fs = RecorderFS()
    result = await fs.delete(paths=["/"])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


async def test_grouped_paths_respect_read_only_mount() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m", permissions="read")
    result = await root.delete(paths=["/m/f.txt"])
    assert result.errors[0].kind is ErrorKind.read_only
    assert child.calls == []


async def test_grouped_paths_capability_error_is_rebased() -> None:
    root = AsyncVirtualFileSystem()
    child = EchoStorage(caps=frozenset({"glob"}))
    await root.add_mount(child, "/m")
    result = await root.read(paths=["/m/f.txt"])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.unsupported
    assert child.calls == []


async def test_merge_of_nothing_is_empty() -> None:
    merged = Rows[EntryRow].merge([], op="glob")
    assert merged.success is True
    assert len(merged) == 0
    assert merged.op == "glob"


async def test_two_path_empty_batch_is_empty_success() -> None:
    result = await RecorderFS().move(moves=[])
    assert result.success is True
    assert len(result) == 0


async def test_two_path_invalid_src_rejected() -> None:
    result = await RecorderFS().move(src="/a\x00b.txt", dest="/b.txt")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


@pytest.mark.parametrize("op", ["move", "copy"])
async def test_two_path_requires_pair_or_batch(op: str) -> None:
    result = await getattr(RecorderFS(), op)()
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_write_entries_empty_batch_is_empty_success() -> None:
    result = await RecorderFS().write(entries=[])
    assert result.success is True
    assert len(result) == 0


async def test_path_dispatch_unroutable_path_is_not_found() -> None:
    fs = AsyncVirtualFileSystem()
    single = await fs.read("/nope")
    batch = await fs.read(paths=["/nope"])
    assert single.errors[0].kind is ErrorKind.not_found
    assert batch.errors[0].kind is ErrorKind.not_found


async def test_gated_denial_is_a_result_until_the_boundary() -> None:
    # A read-only mount denies as a classified answer; only the
    # caller-applied boundary adapter turns it into an exception.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/c", permissions="read")
    denied = await root.write(path="/c/f.txt", content="x")
    assert denied.success is False
    assert denied.errors[0].kind is ErrorKind.read_only
    assert denied.op == "write"
    with pytest.raises(WriteConflictError):
        raise_if_failed(denied)


# ----------------------------------------------------------------------
# audit hardening — gate ordering, error fan-in, input validation
# ----------------------------------------------------------------------


async def test_grouped_paths_reject_an_element_that_is_no_string() -> None:
    fs = RecorderFS()
    result = await fs.delete(paths=[5])  # ty: ignore[invalid-argument-type]
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    assert result.errors[0].message.endswith("delete paths items must be strings, got int")
    assert fs.calls == []


async def test_merge_preserves_distinct_but_equal_errors_from_different_mounts() -> None:
    # Two mounts failing identically are two real failures: the rebase seam
    # stamps each with its own source, so value-equality dedup keeps both.
    fail = refused("grep", ResultError(kind=ErrorKind.unavailable, message="down"))
    merged = fail.with_mount("/a") | fail.with_mount("/b")
    assert len(merged.errors) == 2
    assert {e.source for e in merged.errors} == {"/a", "/b"}


async def test_merge_still_dedups_the_same_error_object_in_a_diamond() -> None:
    err = ResultError(kind=ErrorKind.unavailable, message="down")
    a = Rows[GrepHit](ops=("grep",), rows=[GrepHit(path=Path("/a"))], errors=[err])
    b = refused("grep", err)
    diamond = (a | b) & b  # same err instance flows down both arms
    assert len(diamond.errors) == 1


@pytest.mark.parametrize("bad", [("/a",), ("/a", "/b", "/c"), ("/a", 123), "ab"])
async def test_two_path_batch_rejects_malformed_pairs(bad: object) -> None:
    result = await RecorderFS().move(moves=[bad])  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_write_entries_rejects_non_entry_element() -> None:
    result = await RecorderFS().write(entries=["notanentry"])  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_write_rejects_entries_and_path_together() -> None:
    fs = RecorderFS()
    result = await fs.write(entries=[Entry(path=Path("/a.txt"))], path="/b.txt", content="x")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_edit_rejects_old_new_and_edits_together() -> None:
    fs = RecorderFS()
    result = await fs.edit(path="/f.txt", old="a", new="b", edits=[EditOperation(old="c", new="d")])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


@pytest.mark.parametrize("op", ["move", "copy"])
async def test_two_path_rejects_pair_and_batch_together(op: str) -> None:
    method = getattr(RecorderFS(), op)
    result = await method(src="/a.txt", dest="/b.txt", **{"moves" if op == "move" else "copies": [("/c", "/d")]})
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


# ----------------------------------------------------------------------
# audit round 2 — batch containers, generators, edit hardening
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("verb", "kwargs"),
    [
        ("delete", {"paths": 5}),
        ("read", {"paths": 5}),
        ("write", {"entries": 5}),
        ("move", {"moves": 5}),
        ("copy", {"copies": 5}),
        ("edit", {"path": "/f.txt", "edits": 5}),
    ],
)
async def test_non_iterable_batch_arg_is_invalid_not_crash(verb: str, kwargs: dict[str, Any]) -> None:
    result = await getattr(RecorderFS(), verb)(**kwargs)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


async def test_a_generator_of_paths_is_refused_and_never_silently_dropped() -> None:
    # paths is a list or a tuple: a single-use generator is refused before it is walked.
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    gen = (p for p in ("/m/a.txt", "/m/b.txt"))
    result = await root.delete(paths=gen)  # ty: ignore[invalid-argument-type]
    assert [error.kind for error in result.errors] == [ErrorKind.invalid]
    assert result.errors[0].message.endswith("delete paths must be a tuple of strings, got generator")
    assert child.calls == []
    assert list(gen) == ["/m/a.txt", "/m/b.txt"]


async def test_generator_entries_survive() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    gen = (Entry(path=Path(p), content="x") for p in ("/m/a.txt", "/m/b.txt"))
    result = await root.write(gen)
    assert result.success is True
    assert len(child.calls[0][1]["entries"]) == 2


@pytest.mark.parametrize("bad", ["foo", [None], ["notanedit"], [EditOperation(old="a", new="b"), None]])
async def test_edit_rejects_malformed_edits(bad: object) -> None:
    result = await RecorderFS().edit(path="/f.txt", edits=bad)  # ty: ignore[invalid-argument-type]
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


# ----------------------------------------------------------------------
# settled dispatch — every sibling finishes before the router reports
# ----------------------------------------------------------------------


async def test_sibling_writes_settle_before_failure_is_reported() -> None:
    # One terminal fails fast, the other writes slowly: the returned answer
    # must already contain the slow sibling's outcome — never a write that
    # lands behind a caller who has already seen the failure.
    root = AsyncVirtualFileSystem()
    ok, bad = SlowWriteStorage(), FailingWriteStorage()
    await root.add_mount(ok, "/ok")
    await root.add_mount(bad, "/bad")
    result = await root.write(
        entries=[Entry(path=Path("/ok/a.txt"), content="A"), Entry(path=Path("/bad/b.txt"), content="B")],
    )
    assert result.success is False
    assert ok.write_log == ["/a.txt"]  # completed before the router returned
    assert "/ok/a.txt" in result.paths  # and its outcome is reported, not dropped
    assert any(e.kind is ErrorKind.unavailable for e in result.errors)


async def test_impl_bug_propagates_only_after_siblings_settle() -> None:
    # A raw exception is an impl bug: it propagates with its traceback, but
    # only after every sibling group has finished mutating.
    root = AsyncVirtualFileSystem()
    ok, buggy = SlowWriteStorage(), BuggyWriteStorage()
    await root.add_mount(ok, "/ok")
    await root.add_mount(buggy, "/bug")
    with pytest.raises(RuntimeError, match="impl bug"):
        await root.write(
            entries=[Entry(path=Path("/ok/a.txt"), content="A"), Entry(path=Path("/bug/b.txt"), content="B")],
        )
    assert ok.write_log == ["/a.txt"]  # the world had settled before the raise


async def test_cancellation_reraises_untouched() -> None:
    # Cancellation is not an impl bug: it re-raises as-is, never collected
    # into an ExceptionGroup, so task teardown semantics stay intact.
    class CancelledWriteStorage(RecorderStorage):
        async def write(self, **_: Any) -> Rows[Change]:
            raise asyncio.CancelledError

    root = AsyncVirtualFileSystem()
    await root.add_mount(CancelledWriteStorage(), "/c")
    with pytest.raises(asyncio.CancelledError):
        await root.write(entries=[Entry(path=Path("/c/a.txt"), content="A")])


async def test_multiple_impl_bugs_raise_an_exception_group() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(BuggyWriteStorage(), "/bug1")
    await root.add_mount(BuggyWriteStorage(), "/bug2")
    with pytest.raises(ExceptionGroup) as exc:
        await root.write(
            entries=[Entry(path=Path("/bug1/a.txt"), content="A"), Entry(path=Path("/bug2/b.txt"), content="B")],
        )
    assert len(exc.value.exceptions) == 2


# ----------------------------------------------------------------------
# the closed filesystem — every verb classifies backend_unavailable
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("verb", "call"),
    [
        ("read", lambda fs: fs.read("/nope")),
        ("stat", lambda fs: fs.stat("/nope")),
        ("ls", lambda fs: fs.ls("/nope")),
        ("tree", lambda fs: fs.tree("/nope")),
        ("write", lambda fs: fs.write(path="/nope", content="x")),
        ("edit", lambda fs: fs.edit(path="/nope", old="a", new="b")),
        ("delete", lambda fs: fs.delete("/nope")),
        ("mkdir", lambda fs: fs.mkdir("/nope/d")),
        ("mkedge", lambda fs: fs.mkedge(source="/a.txt", target="/b.txt", edge_type="ref")),
        ("move", lambda fs: fs.move("/a", "/b")),
        ("copy", lambda fs: fs.copy("/a", "/b")),
        ("traverse", lambda fs: fs.traverse("outbound", "/nope")),
        ("exec", lambda fs: fs.exec("/nope")),
        ("glob", lambda fs: fs.glob("*", paths=("/nope",))),
        ("grep", lambda fs: fs.grep("x", paths=("/nope",))),
        ("search", lambda fs: fs.search("q", paths=("/nope",))),
    ],
)
async def test_closed_filesystem_fails_every_verb_as_backend_unavailable(verb: str, call: Any) -> None:
    # After close(), the table is empty: every verb classifies
    # backend_unavailable and still reports which verb failed.
    fs = AsyncVirtualFileSystem()
    await fs.close()
    result = await call(fs)
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable
    assert result.op == verb


# ----------------------------------------------------------------------
# decomposed routing helpers — direct unit tests
# ----------------------------------------------------------------------


def _live(path: str) -> Rows[GrepHit]:
    return Rows[GrepHit](ops=("grep",), rows=[GrepHit(path=Path(path), kind="file")])


def _dead() -> Rows[GrepHit]:
    return refused("grep", ResultError(kind=ErrorKind.backend_unavailable, message="dead peer"))


def test_merge_fanout_pinned_failure_stays_fatal() -> None:
    # A branch the caller also named merges plain — no demotion pool.
    merged = AsyncVirtualFileSystem._merge_fanout(
        [],
        [(Path("/dead"), _dead()), (Path("/live"), _live("/live/a.txt"))],
        frozenset({Path("/dead")}),
        "grep",
        Rows[GrepHit],
    )
    assert merged.success is False
    [fatal] = merged.failures
    assert fatal.kind is ErrorKind.backend_unavailable


def test_merge_fanout_unpinned_failure_demotes_beside_live_branches() -> None:
    merged = AsyncVirtualFileSystem._merge_fanout(
        [],
        [(Path("/dead"), _dead()), (Path("/live"), _live("/live/a.txt"))],
        frozenset(),
        "grep",
        Rows[GrepHit],
    )
    assert merged.success is True
    [warning] = [e for e in merged.errors if e.severity is Severity.warning]
    assert warning.kind is ErrorKind.backend_unavailable


def test_merge_fanout_all_dead_unpinned_stays_loud() -> None:
    merged = AsyncVirtualFileSystem._merge_fanout(
        [],
        [(Path("/d1"), _dead()), (Path("/d2"), _dead())],
        frozenset(),
        "grep",
        Rows[GrepHit],
    )
    assert merged.success is False


def test_merge_fanout_named_results_merge_plain() -> None:
    merged = AsyncVirtualFileSystem._merge_fanout([_dead()], [], frozenset(), "grep", Rows[GrepHit])
    assert type(merged) is Rows[GrepHit]
    assert merged.success is False


async def test_classify_no_paths_sweeps_table_and_skips_incapable() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/full")
    await root.add_mount(ReadFamilyStorage(), "/thin")
    plan = root._classify_fanout_scopes("glob", (), root._listing)
    assert plan.refusal is None
    assert set(plan.unscoped) == {Path("/"), Path("/full")}
    assert plan.scoped == {}
    [skip] = plan.skips
    assert skip.path == "/thin"
    assert skip.severity is Severity.info


async def test_classify_region_scopes_owner_and_unscopes_deeper_binds() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/a/b", parents=True)
    plan = root._classify_fanout_scopes("glob", ("/a",), root._listing)
    assert plan.refusal is None
    binding, rels = plan.scoped[Path("/")]
    assert binding.path == "/" and rels == [Path("/a")]
    assert set(plan.unscoped) == {Path("/a/b")}


async def test_classify_plain_path_is_scoped_to_its_terminal() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m")
    plan = root._classify_fanout_scopes("glob", ("/m/sub",), root._listing)
    assert plan.refusal is None
    binding, rels = plan.scoped[Path("/m")]
    assert binding.path == "/m" and rels == [Path("/sub")]
    assert plan.unscoped == {}


async def test_classify_invalid_path_refuses_with_empty_plan() -> None:
    root = AsyncVirtualFileSystem()
    plan = root._classify_fanout_scopes("glob", ("/" + "x" * (MAX_PATH_LENGTH + 1),), root._listing)
    assert plan.refusal is not None
    assert plan.refusal.kind is ErrorKind.invalid
    assert plan.scoped == {} and plan.unscoped == {} and plan.skips == []


async def test_classify_scoped_incapable_refuses_with_empty_plan() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(ReadFamilyStorage(), "/thin")
    plan = root._classify_fanout_scopes("glob", ("/thin/sub",), root._listing)
    assert plan.refusal is not None
    assert plan.refusal.kind is ErrorKind.unsupported
    assert plan.scoped == {} and plan.unscoped == {} and plan.skips == []


async def test_classify_dedups_skips_across_region_paths() -> None:
    root = AsyncVirtualFileSystem()
    await root.add_mount(ReadFamilyStorage(), "/a/thin", parents=True)
    plan = root._classify_fanout_scopes("glob", ("/", "/a"), root._listing)
    assert plan.refusal is None
    assert len(plan.skips) == 1


async def test_hop_grant_exhaustion_refuses_without_token() -> None:
    fs = AsyncVirtualFileSystem(hop_budget=0)
    grant = fs._enter_hop(op="glob")
    assert grant.token is None
    assert grant.refusal is not None
    assert grant.refusal.kind is ErrorKind.budget_exhausted


async def test_hop_grant_exit_restores_the_callers_budget() -> None:
    fs = AsyncVirtualFileSystem(hop_budget=1)
    first = fs._enter_hop(op="glob")
    assert first.refusal is None and first.token is not None
    nested = fs._enter_hop(op="glob")
    assert nested.refusal is not None
    fs._exit_hop(first.token)
    again = fs._enter_hop(op="glob")
    assert again.refusal is None
    fs._exit_hop(again.token)


def test_exit_hop_accepts_none() -> None:
    AsyncVirtualFileSystem._exit_hop(None)


async def test_two_path_invalid_dest_beats_busy_src() -> None:
    # Per-pair precedence is a contract: resolve both endpoints, then
    # busy-guard — a bind-site src with an invalid dest reports invalid.
    root = AsyncVirtualFileSystem()
    await root.add_mount(RecorderStorage(), "/m")
    result = await root.move(src="/m", dest="/" + "x" * (MAX_PATH_LENGTH + 1))
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.invalid


# ----------------------------------------------------------------------
# coverage edges — tree own-failure, closed entry batch, native edits
# ----------------------------------------------------------------------


async def test_tree_named_target_failure_returns_loud() -> None:
    # The named target itself failing is never demoted — no descents run.
    root = AsyncVirtualFileSystem()
    await root.add_mount(TransportFailStorage(), "/dead")
    result = await root.tree("/dead")
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable


async def test_closed_filesystem_rejects_an_entry_batch_write() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.close()
    result = await fs.write(entries=[Entry(path=Path("/f.txt"), content="x")])
    assert result.success is False
    assert result.errors[0].kind is ErrorKind.backend_unavailable


async def test_edit_passes_a_native_edits_list_through() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    edits = [EditOperation(old="a", new="b"), EditOperation(old="c", new="d", replace_all=True)]
    result = await root.edit(path="/m/f.txt", edits=edits)
    assert result.success is True
    assert child.calls == [("edit", {"path": "/f.txt", "edits": edits})]


def _served(result: Rows[EntryRow]) -> list[tuple[str | None, int | None, int | None]]:
    return [(row.content, row.range_start, row.range_length) for row in result.rows]


def test_all_read_faces_serve_the_same_range() -> None:
    with VirtualFileSystem(storage=InMemoryStorage()) as fs:
        assert fs.write(path="/a.txt", content="a😀z").success
        assert _served(fs.read("/a.txt", range=(2, 1))) == [("😀", 1, 4)]
        session = fs.session(authority=Authority.system())
        assert _served(session.read("/a.txt", range=(2, 1))) == [("😀", 1, 4)]


async def test_both_async_read_faces_serve_the_same_range() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        assert (await fs.write(path="/a.txt", content="a😀z")).success
        assert _served(await fs.read("/a.txt", range=ByteRange(2, 1))) == [("😀", 1, 4)]
        session = await fs.session(authority=Authority.system())
        assert _served(await session.read("/a.txt", range=[2, 1])) == [("😀", 1, 4)]
    finally:
        await fs.close()


async def _lost_reply() -> None:
    """A commit's reply lost: the connection SQLAlchemy reported gone, raised at ``mutate:after-commit``."""
    raise DBAPIError("COMMIT", None, Exception("lost"), connection_invalidated=True)


async def test_a_trash_path_key_reaches_the_storage_as_it_was_named() -> None:
    root = AsyncVirtualFileSystem()
    child = RecorderStorage()
    await root.add_mount(child, "/m")
    await root.restore("/trash/m/f.txt", if_vid=VID)
    [(op, kwargs)] = child.calls
    assert (op, kwargs["path"], kwargs["if_vids"]) == ("restore", "/.vfs/trash/f.txt", {"/.vfs/trash/f.txt": VID})
    mixed = await root.restore(paths=["/trash/m/f.txt"], if_vids={"/m/f.txt": VID})
    assert [error.kind for error in mixed.errors] == [ErrorKind.invalid]
    keyed = await root.delete(paths=["/m/f.txt"], if_vids={"/trash/m/f.txt": VID})
    assert [error.kind for error in keyed.errors] == [ErrorKind.invalid]
    assert len(child.calls) == 1


async def test_a_trash_listing_handed_back_reaches_the_deleted_rows() -> None:
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    assert (await root.mkdir("/d")).success is True
    for name in "abc":
        assert (await root.write(path=f"/d/{name}.txt", content=f"deleted {name}")).success is True
        assert (await root.delete(f"/d/{name}.txt")).success is True
    assert (await root.write(path="/d/a.txt", content="live a")).success is True
    listed = (await root.ls("/trash")).paths
    assert listed == tuple(f"/trash/d/{name}.txt" for name in "abc")

    async def live_version() -> int | None:
        return (await root.stat("/d/a.txt")).one().version

    read = await root.read(paths=listed)
    assert sorted(row.content or "" for row in read.rows) == [f"deleted {name}" for name in "abc"]
    version = await live_version()
    edited = await root.edit(paths=listed, old="deleted", new="changed")
    deleted = await root.delete(paths=listed)
    for refusal in (edited, deleted):
        assert [error.kind for error in refusal.errors] == [ErrorKind.invalid]
        assert refusal.rows == ()
    assert await live_version() == version
    blocked = await root.restore(paths=listed)
    assert [error.kind for error in blocked.errors] == [ErrorKind.exists]
    assert len((await root.ls("/trash")).rows) == 3
    assert (await root.move("/d/a.txt", "/d/aside.txt")).success is True
    restored = await root.restore(paths=listed)
    assert restored.success is True and len(restored.rows) == 3
    assert (await root.read("/d/a.txt")).one().content == "deleted a"


async def test_a_vid_guards_a_restore_named_by_its_trash_path() -> None:
    for mount in ("", "/m"):
        root = AsyncVirtualFileSystem(storage=InMemoryStorage())
        if mount:
            await root.add_mount(InMemoryStorage(), mount)
        own, trash = f"{mount}/f.txt", f"/trash{mount}/f.txt"

        async def alive(path: str = own, face: AsyncVirtualFileSystem = root) -> int:
            return len((await face.stat(path)).rows)

        assert (await root.write(path=own, content="body")).success is True
        deleted = await root.delete(own)
        listed = (await root.stat(trash)).paths
        vid = vid_in(await root.stat(trash))
        assert listed == (trash,)
        refused = await root.restore(trash, if_vid=OTHER_VID)
        assert [error.kind for error in refused.errors] == [ErrorKind.conflict], mount
        handed = await root.restore(paths=listed, if_vids={trash: OTHER_VID})
        assert [error.kind for error in handed.errors] == [ErrorKind.conflict], mount
        crossed = await root.restore(paths=listed, if_vids={own: vid})
        assert [error.kind for error in crossed.errors] == [ErrorKind.invalid], mount
        assert await alive() == 0
        both = await root.restore(paths=[*deleted.paths, *listed])
        assert [error.kind for error in both.errors] == [ErrorKind.exists], mount
        assert await alive() == 0
        assert (await root.restore(trash, if_vid=vid)).success is True, mount
        assert (await root.delete(own)).success is True
        vid = vid_in(await root.stat(trash))
        assert (await root.restore(paths=listed, if_vids={trash: vid})).success is True, mount
        assert await alive() == 1


async def test_the_recorder_answers_admits() -> None:
    recorder = RecorderStorage()
    call = MkdirCall(path=Path("/m"))
    answer = await recorder.admits(call, authority=ALICE)
    assert type(answer) is Outcome
    assert answer.ops == ("mkdir",)
    assert answer.success is True
    assert answer.errors == []
    assert recorder.calls == [("admits", {"op": "mkdir", "call": call})]
    assert recorder.authorities == [ALICE]


async def test_non_finite_edge_values_are_refused_before_dispatch() -> None:
    """Bypassed non-finite Edge instances are refused at the router before touching storage."""
    fs = RecorderFS()
    valid = Edge(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", weight=1.0, distance=1.0)
    for bad in (float("inf"), float("-inf"), float("nan")):
        bad_edges = (
            Edge.model_construct(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", weight=bad),
            Edge.model_construct(source=Path("/a.md"), target=Path("/b.md"), edge_type="ref", distance=bad),
            valid.model_copy(update={"weight": bad}),
            valid.model_copy(update={"distance": bad}),
        )
        for edge in bad_edges:
            for verb in (fs.mkedge, fs.rmedge):
                res_plain = await verb(edges=[edge], authority=ALICE)
                res_keyed = await verb(edges=[edge], request_key="edge-key-1", authority=ALICE)
                assert res_plain.success is False and res_plain.errors[0].kind is ErrorKind.invalid
                assert res_keyed.success is False and res_keyed.errors[0].kind is ErrorKind.invalid
    assert fs.calls == []


@pytest.mark.parametrize("env_var", [pytest.param(None, id="sqlite"), *ENGINE_LEGS])
async def test_a_keyed_batch_replays_only_its_committed_mounts(
    env_var: str | None, tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A keyed two-mount write rolled back on mount 2 replays mount 1 and commits mount 2 once on resend."""
    async with AsyncExitStack() as stack:
        if env_var is None:
            dir_a, dir_b = tmp_path / "a", tmp_path / "b"
            dir_a.mkdir()
            dir_b.mkdir()
            mount_a = DatabaseStorage(url=_url(dir_a))
            mount_b = DatabaseStorage(url=_url(dir_b))
            stack.push_async_callback(mount_a.close)
            stack.push_async_callback(mount_b.close)
        else:
            mount_a = await stack.enter_async_context(server_storage(env_var))
            mount_b = await stack.enter_async_context(server_storage(env_var))

        root = AsyncVirtualFileSystem(storage=InMemoryStorage())
        stack.push_async_callback(root.close)
        await root.add_mount(mount_a, "/a")
        await root.add_mount(mount_b, "/b")
        assert (await root.grant("/a", "alice", "read_write", authority=Authority.system())).success is True
        assert (await root.grant("/b", "alice", "read_write", authority=Authority.system())).success is True

        real_kept = mount_b._replays.kept
        failed_once = False

        def fail_once(fn: Any, keyed: Any) -> Any:
            wrapped = real_kept(fn, keyed)

            async def run(session: Any) -> Any:
                nonlocal failed_once
                out = await wrapped(session)
                if not failed_once:
                    failed_once = True
                    raise OSError("injected rollback on mount 2")
                return out

            return run

        monkeypatch.setattr(mount_b._replays, "kept", fail_once)

        batch = [Entry(path=Path("/a/f.txt"), content="one"), Entry(path=Path("/b/g.txt"), content="two")]
        first = await root.write(batch, request_key="batch-key-1", authority=ALICE)
        assert first.success is False
        assert [row.path for row in first.rows] == [Path("/a/f.txt")]
        assert [(e.kind, e.source) for e in first.errors] == [(ErrorKind.unavailable, Path("/b"))]
        assert (await root.stat("/a/f.txt")).success is True
        assert (await root.stat("/b/g.txt")).success is False
        assert len(await heads(mount_a)) == 1
        assert await heads(mount_b) == []

        stmts_a_second = recorded(mount_a)
        second = await root.write(batch, request_key="batch-key-1", authority=ALICE)
        assert second.success is True
        assert stmts_a_second.mutations() == []
        by_path_second = {row.path: row for row in second.rows}
        assert sorted(by_path_second) == [Path("/a/f.txt"), Path("/b/g.txt")]
        assert by_path_second[Path("/a/f.txt")] == first.rows[0]
        assert by_path_second[Path("/a/f.txt")].version == 1
        assert by_path_second[Path("/b/g.txt")].version == 1
        replayed_second = [e for e in second.errors if e.kind is ErrorKind.replayed]
        assert len(replayed_second) == 1 and replayed_second[0].source == Path("/a")
        assert (await root.read("/a/f.txt")).one().content == "one"
        assert (await root.read("/b/g.txt")).one().content == "two"

        stmts_a = recorded(mount_a)
        stmts_b = recorded(mount_b)
        third = await root.write(batch, request_key="batch-key-1", authority=ALICE)
        assert third.success is True
        assert third.rows == second.rows
        replayed_third = [e for e in third.errors if e.kind is ErrorKind.replayed]
        assert {e.source for e in replayed_third} == {Path("/a"), Path("/b")}
        assert stmts_a.mutations() == [] and counted(stmts_a) == ["SELECT"]
        assert stmts_b.mutations() == [] and counted(stmts_b) == ["SELECT"]

        # Keyed grant at a child mount preserves rebased path_prefix and original granted_at on replay.
        g1 = await root.grant("/a", "bob", "read", request_key="grant-key-1", authority=Authority.system())
        g2 = await root.grant("/a", "bob", "read", request_key="grant-key-1", authority=Authority.system())
        assert g1.success is True and g2.success is True
        assert g1.grants is not None and g2.grants is not None
        assert len(g1.grants) == 1 and g2.grants == g1.grants
        assert g2.grants[0].path_prefix == Path("/a")
        assert g2.grants[0].granted_at == g1.grants[0].granted_at
        assert [e.kind for e in g2.errors] == [ErrorKind.replayed]


async def test_mixed_mount_ranged_read_accounts_window_bytes_on_both_mounts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """slicing.served_window records pre-cut bytes on both native database mounts and derived mounts."""
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    canned = CannedStorage(
        answers={
            "read": Rows[EntryRow](ops=("read",), rows=[EntryRow(path=Path("/c.txt"), content="0123456789abcdef")])
        }
    )
    await root.add_mount(canned, "/canned")
    assert (await root.write(path="/native.txt", content="abcdefghijklmnopqrstuvwxyz")).success

    recorded_windows: list[bytes] = []
    real = slicing.served_window

    def spy(body: bytes) -> bytes:
        recorded_windows.append(body)
        return real(body)

    monkeypatch.setattr(slicing, "served_window", spy)
    res = await root.read(paths=["/native.txt", "/canned/c.txt"], range=(2, 4))
    assert res.success and len(res.rows) == 2
    by_path = {str(r.path): r for r in res.rows}
    assert by_path["/native.txt"].content == "cdef"
    assert by_path["/canned/c.txt"].content == "2345"
    # Native mount moved [0, 9) = 9 window bytes; derived mount moved its whole 16-byte body before cutting.
    assert sorted(len(w) for w in recorded_windows) == [9, 16]
    await root.close()


async def test_ranged_verification_follows_the_mount_that_supplied_the_bytes() -> None:
    """Native, checked/unchecked derived, unchecked engine-range, and generic floor set range_verified."""

    class _CheckedDerived(RecorderStorage):
        def __init__(self, row: EntryRow, errors: list[ResultError] | None = None) -> None:
            super().__init__()
            self._row = row
            self._errors = errors or []

        def traits(self) -> dict[str, Any]:
            return {"read_check": "content_hash"}

        async def read(self, **kwargs: Any) -> Rows[EntryRow]:
            self.calls.append(("read", kwargs))
            return Rows[EntryRow](ops=("read",), rows=[self._row], errors=list(self._errors))

    class _UncheckedEngineRange(RecorderStorage):
        def __init__(self, row: EntryRow) -> None:
            super().__init__()
            self._row = row

        def traits(self) -> dict[str, Any]:
            return {"read_range": "engine"}

        async def read(self, **kwargs: Any) -> Rows[EntryRow]:
            self.calls.append(("read", kwargs))
            return Rows[EntryRow](ops=("read",), rows=[self._row])

    class _CheckedEngineRange(_UncheckedEngineRange):
        def traits(self) -> dict[str, Any]:
            return {"read_range": "engine", "read_check": "content_hash"}

    class _WrappedCheckedDerived(RecorderStorage):
        """Forwards ordinary reads to a DatabaseStorage without exposing read_range='engine'."""

        def __init__(self, inner: DatabaseStorage) -> None:
            super().__init__()
            self._inner = inner

        def traits(self) -> dict[str, Any]:
            return {"read_check": "content_hash"}

        async def read(self, **kwargs: Any) -> Rows[EntryRow]:
            self.calls.append(("read", kwargs))
            return await self._inner.read(**kwargs)

    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    # 1. Native mount (InMemoryStorage): complete range -> True, proper partial -> False.
    assert (await root.write(path="/native.txt", content="0123456789abcdef")).success
    full_nat = (await root.read("/native.txt", range=(0, 20))).one()
    part_nat = (await root.read("/native.txt", range=(0, 4))).one()
    assert full_nat.range_verified is True
    assert part_nat.range_verified is False

    # 2. Checked derived mount (declares read_check, no read_range):
    #    - healthy source text with narrow projection privately fetches source, stamps True, strips source back off.
    ok_derived = _CheckedDerived(EntryRow(path=Path("/ok.txt"), content="0123456789", source="text"))
    await root.add_mount(ok_derived, "/cd_ok")
    res_ok = await root.read("/cd_ok/ok.txt", columns=frozenset({"content"}), range=(0, 4))
    assert res_ok.success and len(ok_derived.calls) == 1
    assert "source" in ok_derived.calls[0][1]["columns"]
    row_ok = res_ok.one()
    assert (row_ok.content, row_ok.range_verified) == ("0123", True)
    assert "source" not in row_ok.populated and row_ok.source is None

    #    - salvaged integrity warning -> range_verified=False.
    warn_err = ResultError(
        kind=ErrorKind.integrity,
        message="mismatch",
        severity=Severity.warning,
        path=Path("/bad.txt"),
        retryable=False,
    )
    salv_derived = _CheckedDerived(EntryRow(path=Path("/bad.txt"), content="0123456789", source="text"), [warn_err])
    await root.add_mount(salv_derived, "/cd_salv")
    res_salv = await root.read("/cd_salv/bad.txt", range=(0, 4), verify=False)
    assert res_salv.success and res_salv.one().range_verified is False

    #    - bytes rendering on checked derived -> range_verified=False; pending rendering strips private source.
    rend_derived = _CheckedDerived(EntryRow(path=Path("/r.pdf"), content="Page 1", source="bytes"))
    await root.add_mount(rend_derived, "/cd_rend")
    res_rend = await root.read("/cd_rend/r.pdf", columns=frozenset({"content"}), range=(0, 4))
    assert res_rend.one().range_verified is False and "source" not in res_rend.one().populated

    pend_derived = _CheckedDerived(
        EntryRow.model_validate(
            {
                "path": "/p.pdf",
                "content": None,
                "source": "bytes",
                "populated": frozenset({"path", "content", "source"}),
            }
        )
    )
    await root.add_mount(pend_derived, "/cd_pend")
    res_pend = await root.read("/cd_pend/p.pdf", columns=frozenset({"content"}), range=(0, 4))
    assert "source" not in res_pend.one().populated and "range_verified" not in res_pend.one().populated

    # 3. Unchecked derived mount -> range_verified=False.
    canned = CannedStorage(
        answers={"read": Rows[EntryRow](ops=("read",), rows=[EntryRow(path=Path("/u.txt"), content="0123456789")])}
    )
    await root.add_mount(canned, "/unchecked")
    res_unc = await root.read("/unchecked/u.txt", range=(0, 4))
    assert res_unc.one().range_verified is False

    # 4. Unchecked engine-range mount: spoofed range_verified=True forced to False; stray on bodiless row stripped.
    spoof = _UncheckedEngineRange(
        EntryRow(path=Path("/e.txt"), content="0123", range_start=0, range_length=4, range_verified=True)
    )
    await root.add_mount(spoof, "/eng_unc")
    res_spoof = await root.read("/eng_unc/e.txt", range=(0, 4))
    assert res_spoof.one().range_verified is False

    stray_bodiless = _UncheckedEngineRange(
        EntryRow.model_validate(
            {
                "path": "/b.pdf",
                "content": None,
                "range_verified": True,
                "populated": frozenset({"path", "content", "range_verified"}),
            }
        )
    )
    await root.add_mount(stray_bodiless, "/eng_stray")
    res_stray = await root.read("/eng_stray/b.pdf", range=(0, 4))
    assert res_stray.one().range_verified is None and "range_verified" not in res_stray.one().populated

    # 5. Checked engine-range mount returning range_verified=None (even in populated) is normalized to False.
    null_rv = _CheckedEngineRange(
        EntryRow.model_validate(
            {
                "path": "/n.txt",
                "content": "0123",
                "range_start": 0,
                "range_length": 4,
                "range_verified": None,
                "populated": frozenset({"path", "content", "range_start", "range_length", "range_verified"}),
            }
        )
    )
    await root.add_mount(null_rv, "/eng_null")
    res_null = await root.read("/eng_null/n.txt", range=(0, 4))
    assert res_null.one().range_verified is False and "range_verified" in res_null.one().populated

    # 6. Direct generic database floor & checked derived wrapper: damaged suffix refuses/salvages;
    #    columns={"content", "render_status"} without "source" matches whole and native reads on every render_status.
    gen_storage = InMemoryStorage()
    await root.add_mount(gen_storage, "/gen")
    wrapper = _WrappedCheckedDerived(gen_storage)
    await root.add_mount(wrapper, "/wrap")
    assert (await root.write(path="/gen/good.txt", content="0123456789abcdef")).success
    assert (await root.write(path="/gen/dmg.txt", content="0123456789abcdef")).success
    assert (await root.write(path="/gen/r.bin", data=b"\x01\x02")).success
    # Damage suffix of /gen/dmg.txt directly in storage.
    async with gen_storage._host.session_factory() as session:
        tables = gen_storage._host.tables
        dmg_id = await session.execute(
            update(tables.content)
            .where(
                tables.content.c.entry_id.in_(
                    tables.entry.select()
                    .with_only_columns(tables.entry.c.entry_id)
                    .where(tables.entry.c.path == "/dmg.txt")
                )
            )
            .values(content="0123456789abcdeX")
        )
        del dmg_id
        await session.commit()

    # Check whole vs native vs generic floor vs checked derived wrapper on narrow {"content", "render_status"}.
    narrow = frozenset({"content", "render_status"})
    orig_profile = gen_storage._host.profile
    for status in ("empty", "pending", "truncated", "unsupported"):
        async with gen_storage._host.session_factory() as session:
            tables = gen_storage._host.tables
            await session.execute(
                update(tables.entry).where(tables.entry.c.path == "/r.bin").values(render_status=status)
            )
            await session.commit()
        whole_r = await root.read("/gen/r.bin", columns=narrow)
        native_r = await root.read("/gen/r.bin", columns=narrow, range=(0, 4))
        derived_r = await root.read("/wrap/r.bin", columns=narrow, range=(0, 4))
        gen_storage._host._profile = replace(orig_profile, body_slice=None)
        try:
            generic_r = await root.read("/gen/r.bin", columns=narrow, range=(0, 4))
        finally:
            gen_storage._host._profile = orig_profile
        assert [(e.kind, e.severity) for e in native_r.errors] == [(e.kind, e.severity) for e in whole_r.errors]
        assert [(e.kind, e.severity) for e in generic_r.errors] == [(e.kind, e.severity) for e in native_r.errors]
        assert [(e.kind, e.severity) for e in derived_r.errors] == [(e.kind, e.severity) for e in native_r.errors]
        assert native_r.one().content == generic_r.one().content == derived_r.one().content == whole_r.one().content
        for r in (native_r, generic_r, derived_r):
            assert "source" not in r.one().populated and r.one().source is None
            assert ("range_verified" in r.one().populated) == (status == "empty")

    # Generic floor damaged suffix: verify=True refuses integrity, verify=False salvages with range_verified=False.
    gen_storage._host._profile = replace(orig_profile, body_slice=None)
    try:
        g_good = await root.read("/gen/good.txt", columns=frozenset({"content"}), range=(0, 4))
        assert g_good.success and (g_good.one().content, g_good.one().range_verified) == ("0123", True)
        assert "source" not in g_good.one().populated
        g_ref = await root.read("/gen/dmg.txt", range=(0, 4))
        assert g_ref.rows == () and [e.kind for e in g_ref.errors] == [ErrorKind.integrity]
        g_salv = await root.read("/gen/dmg.txt", range=(0, 4), verify=False)
        assert g_salv.success and (g_salv.one().content, g_salv.one().range_verified) == ("0123", False)
        assert [(e.kind, e.severity) for e in g_salv.errors] == [(ErrorKind.integrity, Severity.warning)]
    finally:
        gen_storage._host._profile = orig_profile

    await root.close()


async def test_route_restore_to_guards_every_router_refusal() -> None:
    """Every router-side refusal in _route_restore_to fires before storage dispatch."""
    root = AsyncVirtualFileSystem(storage=InMemoryStorage())
    sub = RecorderStorage(vid=False, replay=False)
    ro = RecorderStorage()
    await root.add_mount(sub, "/sub/m", parents=True)
    await root.add_mount(ro, "/ro", parents=True, permissions="read")

    # Invalid source / destination paths under mutation rules.
    assert (await root.restore("/.vfs/meta", to="/x.txt")).errors[0].kind == ErrorKind.invalid
    assert (await root.restore("/a.txt", to="/")).errors[0].kind == ErrorKind.invalid

    # Busy mount guards on source and destination.
    assert (await root.restore("/sub", to="/out")).errors[0].kind == ErrorKind.busy
    assert (await root.restore("/a.txt", to="/sub")).errors[0].kind == ErrorKind.busy

    # Invalid destination path on read-only sub-mount fires invalid before read_only (matches root mount).
    assert (await root.restore("/ro/a.txt", to="/trash/ro/x")).errors[0].kind == ErrorKind.invalid

    # Read-only mount gate refusal.
    assert (await root.restore("/ro/a.txt", to="/ro/b.txt")).errors[0].kind == ErrorKind.read_only

    # Sub-mount root destination refused as busy (mount point).
    assert (await root.restore("/sub/m/a.txt", to="/sub/m")).errors[0].kind == ErrorKind.busy

    # Storage without vid support refuses if_vid; storage without replay refuses request_key.
    assert (await root.restore("/sub/m/a.txt", to="/sub/m/b.txt", if_vid=VID)).errors[0].kind == ErrorKind.unsupported
    assert (
        await root.restore(
            "/sub/m/a.txt", to="/sub/m/b.txt", request_key="restore-key-router-1", authority=Authority.system()
        )
    ).errors[0].kind == ErrorKind.unsupported

    # Closed VFS refuses restore(to=...).
    await root.close()
    assert (await root.restore("/a.txt", to="/b.txt")).errors[0].kind == ErrorKind.backend_unavailable


def _column_shapes(names: tuple[str, ...]) -> tuple[AbstractSet[str] | Sequence[str], ...]:
    """Every admitted container shape carrying *names*, plus a sequence with duplicates."""
    return (
        frozenset(names),
        set(names),
        dict.fromkeys(names).keys(),
        list(names),
        [*names, names[0]],
        tuple(names),
        UserList(names),
    )


async def test_all_eight_verbs_accept_sequence_and_set_columns_without_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mutant: skip router normalization of columns on any of the eight read verbs or leak TypeError/ExceptionGroup."""
    seen_policy: list[tuple[str, object, type]] = []
    seen_call_columns: list[tuple[str, object, type]] = []
    real_build = steps_module.build

    def spy_build(op: Op, call: Any, **kwargs: Any) -> Step:
        if "columns" in call:
            cols = call["columns"]
            seen_call_columns.append((op, cols, type(cols)))
        return real_build(op, call, **kwargs)

    monkeypatch.setattr(steps_module, "build", spy_build)

    @policy
    async def record_columns(step: Step) -> Decision:
        if hasattr(step, "columns"):
            cols = step.columns
            seen_policy.append((step.verb, cols, type(cols)))
        return Decision.allow()

    system = Authority.system()
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    fs.add_policy(record_columns)
    assert (await fs.set_posture("/", "read_write", authority=system)).success
    assert (await fs.write(path="/d/a.txt", content="alpha needle\n", parents=True, authority=system)).success
    assert (await fs.write(path="/d/a.txt", content="alpha needle v2\n", authority=system)).success
    assert (await fs.write(path="/d/b.txt", content="beta needle\n", authority=system)).success
    assert (await fs.mkedge(source="/d/a.txt", target="/d/b.txt", edge_type="rel", authority=system)).success

    verb_cases: tuple[tuple[str, tuple[str, ...], Callable[[Any], Awaitable[Any]]], ...] = (
        ("read", ("content", "size_bytes"), lambda c: fs.read("/d/a.txt", columns=c, authority=ALICE)),
        ("read", ("content", "size_bytes"), lambda c: fs.read("/d/a.txt", range=(0, 5), columns=c, authority=ALICE)),
        ("read", ("content", "size_bytes"), lambda c: fs.read("/d/a.txt", version=1, columns=c, authority=ALICE)),
        ("read", ("content",), lambda c: fs.read("/dev/null", columns=c, authority=ALICE)),
        ("stat", ("can_read", "size_bytes"), lambda c: fs.stat("/d/a.txt", columns=c, authority=ALICE)),
        ("ls", ("can_read", "size_bytes"), lambda c: fs.ls("/d", columns=c, authority=ALICE)),
        ("tree", ("size_bytes",), lambda c: fs.tree("/d", columns=c, authority=ALICE)),
        ("glob", ("size_bytes",), lambda c: fs.glob("*", columns=c, authority=ALICE)),
        ("glob", ("can_read", "size_bytes"), lambda c: fs.glob("*", paths=["/d"], columns=c, authority=ALICE)),
        ("grep", ("content", "size_bytes"), lambda c: fs.grep("needle", columns=c, authority=ALICE)),
        ("search", ("size_bytes",), lambda c: fs.search("needle", columns=c, authority=ALICE)),
        ("traverse", ("size_bytes",), lambda c: fs.traverse("outbound", "/d/a.txt", columns=c, authority=ALICE)),
    )

    for verb, col_names, invoke in verb_cases:
        expected_set = frozenset(col_names)
        shapes = _column_shapes(col_names)
        seen_policy.clear()
        seen_call_columns.clear()
        baseline = await invoke(shapes[0])
        assert baseline.success is True, (verb, baseline.errors)
        if isinstance(baseline, Graph):
            assert verb == "traverse" and len(baseline.nodes) == 2
        else:
            assert len(baseline.rows) >= 1, verb
        assert seen_call_columns and seen_call_columns[-1] == (verb, expected_set, frozenset)
        assert seen_policy and seen_policy[-1] == (verb, expected_set, frozenset)

        for shape in shapes[1:]:
            seen_policy.clear()
            seen_call_columns.clear()
            got = await invoke(shape)
            assert got.success is True, (verb, type(shape), got.errors)
            assert got.errors == baseline.errors, (verb, type(shape))
            if isinstance(baseline, Graph):
                assert isinstance(got, Graph)
                assert got.nodes == baseline.nodes and got.edges == baseline.edges
            else:
                assert not isinstance(got, Graph)
                assert got.rows == baseline.rows, (verb, type(shape))
            assert seen_call_columns and seen_call_columns[-1] == (verb, expected_set, frozenset), (verb, type(shape))
            assert seen_policy and seen_policy[-1] == (verb, expected_set, frozenset), (verb, type(shape))

        # Refused shapes classify as invalid and never raise on any of the eight verbs.
        bad = await invoke("content")
        assert bad.success is False and bad.errors[0].kind is ErrorKind.invalid, verb

    # AsyncSession forwards widened set/sequence columns cleanly across all eight verbs.
    session = await fs.session("cols-async", principal="alice")
    for cols in _column_shapes(("content", "size_bytes")):
        assert (await session.read("/d/a.txt", columns=cols)).success
        assert (await session.stat("/d/a.txt", columns=cols)).success
        assert (await session.ls("/d", columns=cols)).success
        assert (await session.tree("/d", columns=cols)).success
        assert (await session.glob("*", paths=["/d"], columns=cols)).success
        assert (await session.grep("needle", columns=cols)).success
        assert (await session.search("needle", columns=cols)).success
        walk = await session.traverse("outbound", "/d/a.txt", columns=cols)
        assert isinstance(walk, Graph) and walk.success and len(walk.nodes) == 2

    await fs.close()

    # VirtualFileSystem and sync Session accept all admitted set/sequence shapes across all eight verbs.
    def _check_sync_facades() -> None:
        with VirtualFileSystem(storage=InMemoryStorage()) as sfs:
            assert sfs.set_posture("/", "read_write", authority=system).success
            assert sfs.write(path="/d/a.txt", content="alpha needle\n", parents=True, authority=system).success
            assert sfs.write(path="/d/b.txt", content="beta needle\n", authority=system).success
            assert sfs.mkedge(source="/d/a.txt", target="/d/b.txt", edge_type="rel", authority=system).success
            ssession = sfs.session("cols-sync", principal="alice")
            for cols in _column_shapes(("content", "size_bytes")):
                assert sfs.read("/d/a.txt", columns=cols, authority=ALICE).success
                assert sfs.stat("/d/a.txt", columns=cols, authority=ALICE).success
                assert sfs.ls("/d", columns=cols, authority=ALICE).success
                assert sfs.tree("/d", columns=cols, authority=ALICE).success
                assert sfs.glob("*", paths=["/d"], columns=cols, authority=ALICE).success
                assert sfs.grep("needle", columns=cols, authority=ALICE).success
                assert sfs.search("needle", columns=cols, authority=ALICE).success
                swalk = sfs.traverse("outbound", "/d/a.txt", columns=cols, authority=ALICE)
                assert isinstance(swalk, Graph) and swalk.success and len(swalk.nodes) == 2

                assert ssession.read("/d/a.txt", columns=cols).success
                assert ssession.stat("/d/a.txt", columns=cols).success
                assert ssession.ls("/d", columns=cols).success
                assert ssession.tree("/d", columns=cols).success
                assert ssession.glob("*", paths=["/d"], columns=cols).success
                assert ssession.grep("needle", columns=cols).success
                assert ssession.search("needle", columns=cols).success
                sswalk = ssession.traverse("outbound", "/d/a.txt", columns=cols)
                assert isinstance(sswalk, Graph) and sswalk.success and len(sswalk.nodes) == 2

    await asyncio.to_thread(_check_sync_facades)
