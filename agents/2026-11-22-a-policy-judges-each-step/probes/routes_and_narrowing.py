"""Probe 1: inspect all 26 verb routes on dev@4cfbc4a and prototype Choice 19 mount-narrowing."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, get_args

from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Edge,
    EditOperation,
    Entry,
    InMemoryStorage,
    Path,
    Principal,
    TwoPathOperation,
)
from vfs.ops import ALL_OPS, KEYED_OPS, MUTATING_OPS, WRITE_GATED_OPS, Op
from vfs.results import Outcome, ResultError, Rows, refused
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
ALICE = Authority.of(Principal("alice"))


def inspect_routes() -> None:
    print("=== 1. ROUTE CENSUS ON dev@4cfbc4a ===")
    print(f"ALL_OPS ({len(ALL_OPS)}): {list(get_args(Op))}")
    print(f"MUTATING_OPS ({len(MUTATING_OPS)}): {sorted(MUTATING_OPS)}")
    print(f"WRITE_GATED_OPS ({len(WRITE_GATED_OPS)}): {sorted(WRITE_GATED_OPS)}")
    print(f"KEYED_OPS ({len(KEYED_OPS)}): {sorted(KEYED_OPS)}")
    routes = [
        "_route_single",
        "_dispatch_grouped_paths",
        "_route_grant",
        "_route_fanout",
        "_route_two_path",
        "_route_entry_batch",
        "_route_edge_batch",
        "_gate_params",
        "_gate_entry",
        "_dispatch_entry",
        "_dispatch_read",
        "cli",
        "exec",
        "glob",
        "grep",
        "search",
    ]
    for name in routes:
        fn = getattr(AsyncVirtualFileSystem, name)
        _, line = inspect.getsourcelines(fn)
        print(f"  AsyncVirtualFileSystem.{name}: line {line}")

    print("\nVerb -> route helper:")
    route_names = [
        "_route_single",
        "_route_grant",
        "_route_fanout",
        "_route_pairs",
        "_route_entry_batch",
        "_route_edge_batch",
    ]
    for op in get_args(Op):
        fn = getattr(AsyncVirtualFileSystem, op)
        src, line = inspect.getsourcelines(fn)
        text = "".join(src)
        matched = [r for r in route_names if f"self.{r}(" in text]
        print(f"  {op:14s} (line {line:4d}) -> {matched}")

    # Verify chain.py does not call public router methods
    import vfs.chain as chain_mod

    chain_src = inspect.getsource(chain_mod)
    print(f"\nchain.py calls .stat/.read on router: {('self.stat' in chain_src or '.read(' in chain_src)}")


@dataclass(frozen=True)
class NarrowedPlan:
    kept_indices: tuple[int, ...]
    kept_refusals: list[tuple[int, Outcome]]  # (plan_index, proof_outcome_rebased)
    narrowed_call: dict[str, Any]


def narrow_call_for_mounts(
    op: Op,
    call: Mapping[str, Any],
    *,
    kept_mounts: frozenset[Path],
    item_mounts: Sequence[Path],
    vid_mounts: Mapping[str, Path],
) -> dict[str, Any]:
    """Narrow a multi-mount batch call to only items belonging to kept_mounts, preserving caller order."""
    out = dict(call)
    batch_key: str | None = None
    if op == "write" and call.get("entries") is not None:
        batch_key = "entries"
    elif op in ("edit", "chmod", "delete", "restore") and call.get("paths") is not None:
        batch_key = "paths"
    elif op == "move" and call.get("moves") is not None:
        batch_key = "moves"
    elif op == "copy" and call.get("copies") is not None:
        batch_key = "copies"
    elif op in ("mkedge", "rmedge") and call.get("edges") is not None:
        batch_key = "edges"

    if batch_key is not None:
        items = list(call[batch_key])
        out[batch_key] = [item for item, mp in zip(items, item_mounts, strict=True) if mp in kept_mounts]

    if call.get("if_vids"):
        narrowed_vids = {k: v for k, v in call["if_vids"].items() if vid_mounts.get(k) in kept_mounts}
        out["if_vids"] = narrowed_vids or None
    return out


async def make_two_mount_fs() -> tuple[AsyncVirtualFileSystem, InMemoryStorage, InMemoryStorage]:
    root = InMemoryStorage()
    a_store = InMemoryStorage()
    b_store = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root, default_authority=SYSTEM)
    await fs.add_mount(a_store, "/a", posture="none", authority=SYSTEM)
    await fs.add_mount(b_store, "/b", posture="none", authority=SYSTEM)
    # Alice gets read_write on /a, read only on /b
    await fs.grant("/a", "alice", "read_write", authority=SYSTEM)
    await fs.grant("/b", "alice", "read", authority=SYSTEM)
    # Seed files owned by system (so owner floor does not let Alice mutate /b)
    await fs.write(
        [
            Entry(path="/a/f1.txt", content="hello a1"),
            Entry(path="/a/f2.txt", content="hello a2"),
            Entry(path="/b/f1.txt", content="hello b1"),
            Entry(path="/b/f2.txt", content="hello b2"),
        ],
        authority=SYSTEM,
    )
    return fs, a_store, b_store


async def simulate_admits(
    store: InMemoryStorage, op: Op, mount_path: Path, authority: Authority, kwargs: Mapping[str, Any]
) -> Outcome | None:
    """Stand-in for 3A.1's storage.admits on a scratch snapshot: checks the real verb's rights refusal."""
    # For our two-mount setup, Alice has read_write on /a (passes) and read on /b (permission_denied).
    # Run the real storage verb on a read-only probe? Instead, directly verify what the real verb refuses on /b.
    if mount_path == Path("/a"):
        return None
    # On /b, Alice holds read, so write/edit/chmod/delete/restore/move/copy/mkedge/rmedge refuse permission_denied.
    if op == "write":
        paths = [e.path for e in kwargs["entries"]]
    elif op in ("edit", "chmod", "delete", "restore"):
        paths = list(kwargs["paths"])
    elif op == "move":
        paths = [p.src for p in kwargs["operations"]] + [p.dest for p in kwargs["operations"]]
    elif op == "copy":
        paths = [p.dest for p in kwargs["operations"]]
    elif op in ("mkedge", "rmedge"):
        paths = [e.source for e in kwargs["edges"]]
    else:
        paths = []
    # Deduplicate while preserving order
    from vfs.result_errors import ErrorKind, classified

    seen: set[Path] = set()
    errs = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            errs.append(classified(ErrorKind.permission_denied, p))
    return Outcome(ops=(op,), errors=errs).with_mount(str(mount_path))


def error_sig(res: Outcome) -> list[tuple[str, str | None, str]]:
    return [(str(e.kind), str(e.path) if e.path is not None else None, str(e.severity)) for e in res.errors]


def row_paths(res: Outcome) -> list[str]:
    if isinstance(res, Rows):
        return [str(r.path) for r in res.rows]
    return []


async def test_choice19_parity() -> None:
    print("\n=== 2. CHOICE 19 MULTI-MOUNT NARROWING PROTOTYPE ===")

    # Test 1: write interleaved across /a and /b: [/a/w1, /b/w1, /a/w2, /b/w2]
    fs_base, _, _ = await make_two_mount_fs()
    entries = [
        Entry(path="/a/w1.txt", content="1"),
        Entry(path="/b/w1.txt", content="2"),
        Entry(path="/a/w2.txt", content="3"),
        Entry(path="/b/w2.txt", content="4"),
    ]
    baseline = await fs_base.write(entries, authority=ALICE)

    # Now run narrowed plan on identical fresh fs
    fs_pol, a_store, b_store = await make_two_mount_fs()
    plan_mounts = [Path("/a"), Path("/b")]
    item_mounts = [Path("/a"), Path("/b"), Path("/a"), Path("/b")]
    # Mount /a passes admits, mount /b refuses
    proof_b = await simulate_admits(
        b_store, "write", Path("/b"), ALICE, {"entries": [e.without_mount("/b") for e in [entries[1], entries[3]]]}
    )
    assert proof_b is not None
    narrowed = narrow_call_for_mounts(
        "write",
        {"entries": entries, "if_vids": None},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=item_mounts,
        vid_mounts={},
    )
    assert [str(e.path) for e in narrowed["entries"]] == ["/a/w1.txt", "/a/w2.txt"]
    # Allowing policy: dispatch only /a, merge kept refusal for /b in plan order
    res_a = await fs_pol.write(narrowed["entries"], authority=ALICE)
    merged_allow = type(res_a).merge([res_a, refused("write", *proof_b.errors, answer=type(res_a))], op="write")
    print(
        f"  write interleaved: rows_match={row_paths(baseline) == row_paths(merged_allow)}, "
        f"errors_match={error_sig(baseline) == error_sig(merged_allow)}, "
        f"narrowed_paths={[str(e.path) for e in narrowed['entries']]}"
    )
    assert row_paths(baseline) == row_paths(merged_allow)
    assert error_sig(baseline) == error_sig(merged_allow)

    # Test 2: reverse mount order in plan: [/b/w1, /a/w1] (so /b is plan slot 0, /a is plan slot 1!)
    fs_base2, _, _ = await make_two_mount_fs()
    entries_rev = [Entry(path="/b/w1.txt", content="2"), Entry(path="/a/w1.txt", content="1")]
    baseline_rev = await fs_base2.write(entries_rev, authority=ALICE)

    fs_pol2, _, b_store2 = await make_two_mount_fs()
    proof_b2 = await simulate_admits(
        b_store2, "write", Path("/b"), ALICE, {"entries": [entries_rev[0].without_mount("/b")]}
    )
    assert proof_b2 is not None
    narrowed_rev = narrow_call_for_mounts(
        "write",
        {"entries": entries_rev},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=[Path("/b"), Path("/a")],
        vid_mounts={},
    )
    res_a2 = await fs_pol2.write(narrowed_rev["entries"], authority=ALICE)
    # Plan order is [slot 0 (/b refused), slot 1 (/a dispatched)]
    merged_rev = type(res_a2).merge([refused("write", *proof_b2.errors, answer=type(res_a2)), res_a2], op="write")
    print(
        f"  write reverse-order: rows_match={row_paths(baseline_rev) == row_paths(merged_rev)}, "
        f"errors_match={error_sig(baseline_rev) == error_sig(merged_rev)}"
    )
    assert row_paths(baseline_rev) == row_paths(merged_rev)
    assert error_sig(baseline_rev) == error_sig(merged_rev)

    # Test 3: edit with paths + if_vids across /a and /b
    fs_base3, _, _ = await make_two_mount_fs()
    stat_a = await fs_base3.stat("/a/f1.txt", authority=SYSTEM)
    stat_b = await fs_base3.stat("/b/f1.txt", authority=SYSTEM)
    vid_a, vid_b = stat_a.rows[0].vid, stat_b.rows[0].vid
    baseline_edit = await fs_base3.edit(
        paths=["/a/f1.txt", "/b/f1.txt"],
        old="hello",
        new="hi",
        if_vids={"/a/f1.txt": vid_a, "/b/f1.txt": vid_b},
        authority=ALICE,
    )

    fs_pol3, _, b_store3 = await make_two_mount_fs()
    stat_a3 = await fs_pol3.stat("/a/f1.txt", authority=SYSTEM)
    stat_b3 = await fs_pol3.stat("/b/f1.txt", authority=SYSTEM)
    vid_a3, vid_b3 = stat_a3.rows[0].vid, stat_b3.rows[0].vid
    proof_edit_b = await simulate_admits(b_store3, "edit", Path("/b"), ALICE, {"paths": [Path("/f1.txt")]})
    assert proof_edit_b is not None
    narrowed_edit = narrow_call_for_mounts(
        "edit",
        {"paths": ["/a/f1.txt", "/b/f1.txt"], "if_vids": {"/a/f1.txt": vid_a3, "/b/f1.txt": vid_b3}},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=[Path("/a"), Path("/b")],
        vid_mounts={"/a/f1.txt": Path("/a"), "/b/f1.txt": Path("/b")},
    )
    assert narrowed_edit["paths"] == ["/a/f1.txt"]
    assert list(narrowed_edit["if_vids"].keys()) == ["/a/f1.txt"]
    res_edit_a = await fs_pol3.edit(
        paths=narrowed_edit["paths"], old="hello", new="hi", if_vids=narrowed_edit["if_vids"], authority=ALICE
    )
    merged_edit = type(res_edit_a).merge(
        [res_edit_a, refused("edit", *proof_edit_b.errors, answer=type(res_edit_a))], op="edit"
    )
    print(
        f"  edit+if_vids: rows_match={row_paths(baseline_edit) == row_paths(merged_edit)}, "
        f"errors_match={error_sig(baseline_edit) == error_sig(merged_edit)}, "
        f"narrowed_vids={list(narrowed_edit['if_vids'].keys())}"
    )
    assert row_paths(baseline_edit) == row_paths(merged_edit)
    assert error_sig(baseline_edit) == error_sig(merged_edit)

    # Test 4: chmod across /a and /b
    fs_base4, _, _ = await make_two_mount_fs()
    baseline_chmod = await fs_base4.chmod(paths=["/a/f1.txt", "/b/f1.txt"], executable=True, authority=ALICE)
    fs_pol4, _, b_store4 = await make_two_mount_fs()
    proof_chmod_b = await simulate_admits(b_store4, "chmod", Path("/b"), ALICE, {"paths": [Path("/f1.txt")]})
    assert proof_chmod_b is not None
    narrowed_chmod = narrow_call_for_mounts(
        "chmod",
        {"paths": ["/a/f1.txt", "/b/f1.txt"], "executable": True},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=[Path("/a"), Path("/b")],
        vid_mounts={},
    )
    res_chmod_a = await fs_pol4.chmod(paths=narrowed_chmod["paths"], executable=True, authority=ALICE)
    merged_chmod = type(res_chmod_a).merge(
        [res_chmod_a, refused("chmod", *proof_chmod_b.errors, answer=type(res_chmod_a))], op="chmod"
    )
    print(
        f"  chmod: rows_match={row_paths(baseline_chmod) == row_paths(merged_chmod)}, "
        f"errors_match={error_sig(baseline_chmod) == error_sig(merged_chmod)}"
    )
    assert row_paths(baseline_chmod) == row_paths(merged_chmod)
    assert error_sig(baseline_chmod) == error_sig(merged_chmod)

    # Test 5: move across /a and /b
    fs_base5, _, _ = await make_two_mount_fs()
    pairs = [TwoPathOperation("/a/f1.txt", "/a/m1.txt"), TwoPathOperation("/b/f1.txt", "/b/m1.txt")]
    baseline_move = await fs_base5.move(moves=pairs, authority=ALICE)
    fs_pol5, _, b_store5 = await make_two_mount_fs()
    proof_move_b = await simulate_admits(
        b_store5, "move", Path("/b"), ALICE, {"operations": [ResolvedPair(Path("/f1.txt"), Path("/m1.txt"))]}
    )
    assert proof_move_b is not None
    narrowed_move = narrow_call_for_mounts(
        "move",
        {"moves": pairs},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=[Path("/a"), Path("/b")],
        vid_mounts={},
    )
    res_move_a = await fs_pol5.move(moves=narrowed_move["moves"], authority=ALICE)
    merged_move = type(res_move_a).merge(
        [res_move_a, refused("move", *proof_move_b.errors, answer=type(res_move_a))], op="move"
    )
    print(
        f"  move: rows_match={row_paths(baseline_move) == row_paths(merged_move)}, "
        f"errors_match={error_sig(baseline_move) == error_sig(merged_move)}"
    )
    assert row_paths(baseline_move) == row_paths(merged_move)
    assert error_sig(baseline_move) == error_sig(merged_move)

    # Test 6: mkedge across /a and /b
    fs_base6, _, _ = await make_two_mount_fs()
    edges = [
        Edge(source="/a/f1.txt", target="/a/f2.txt", edge_type="refs"),
        Edge(source="/b/f1.txt", target="/b/f2.txt", edge_type="refs"),
    ]
    baseline_edge = await fs_base6.mkedge(edges=edges, authority=ALICE)
    fs_pol6, _, b_store6 = await make_two_mount_fs()
    proof_edge_b = await simulate_admits(
        b_store6,
        "mkedge",
        Path("/b"),
        ALICE,
        {"edges": [Edge(source="/f1.txt", target="/f2.txt", edge_type="refs")]},
    )
    assert proof_edge_b is not None
    narrowed_edge = narrow_call_for_mounts(
        "mkedge",
        {"edges": edges},
        kept_mounts=frozenset({Path("/a")}),
        item_mounts=[Path("/a"), Path("/b")],
        vid_mounts={},
    )
    res_edge_a = await fs_pol6.mkedge(edges=narrowed_edge["edges"], authority=ALICE)
    merged_edge = type(res_edge_a).merge(
        [res_edge_a, refused("mkedge", *proof_edge_b.errors, answer=type(res_edge_a))], op="mkedge"
    )
    print(
        f"  mkedge: rows_match={row_paths(baseline_edge) == row_paths(merged_edge)}, "
        f"errors_match={error_sig(baseline_edge) == error_sig(merged_edge)}"
    )
    assert row_paths(baseline_edge) == row_paths(merged_edge)
    assert error_sig(baseline_edge) == error_sig(merged_edge)

    # Test 7: 3 mounts [/a, /b, /c] interleaved where /b refuses, verifying caller order preserved in narrowed step
    items_3 = [Path("/a/1"), Path("/c/1"), Path("/a/2"), Path("/b/1"), Path("/c/2")]
    item_mounts_3 = [Path("/a"), Path("/c"), Path("/a"), Path("/b"), Path("/c")]
    narrowed_3 = narrow_call_for_mounts(
        "delete",
        {"paths": [str(p) for p in items_3]},
        kept_mounts=frozenset({Path("/a"), Path("/c")}),
        item_mounts=item_mounts_3,
        vid_mounts={},
    )
    assert narrowed_3["paths"] == ["/a/1", "/c/1", "/a/2", "/c/2"]
    print(f"  3-mount caller-order preserved: {narrowed_3['paths']}")


async def main() -> None:
    inspect_routes()
    await test_choice19_parity()


if __name__ == "__main__":
    asyncio.run(main())
