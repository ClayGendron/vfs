"""Benchmark workload definitions for all eight vfs performance fronts."""

from __future__ import annotations

import pathlib
from typing import TYPE_CHECKING, Any

from vfs import Authority, ByteRange, Entry, Path, Principal, ScopeChannel

from .corpus import (
    DEFAULT_PG_ADMIN_URL,
    DEFAULT_SNAPSHOT_DIR,
    GDRIVE_PROFILES,
    CorpusManifest,
    EngineKind,
    ScaleKind,
    clone_snapshot,
    drop_pg_clone,
)
from .meter import StorageMeter, WorkloadResult, measure_workload

if TYPE_CHECKING:
    from vfs.results import Graph, Maintenance, Ranking, Rows
    from vfs.storage.backends.database import DatabaseStorage


ALL_FRONTS = ("rights", "read", "write", "index", "glob", "grep", "search", "traverse")


def _auth(profile_name: str) -> Authority:
    if profile_name == "system":
        return Authority.system()
    uid = GDRIVE_PROFILES[profile_name][0]
    return Authority.of(Principal(uid))


def _summarize_rows(res: Rows[Any]) -> dict[str, Any]:
    rows = res.rows
    sample = []
    for row in rows[:50]:
        path = str(getattr(row, "path", ""))
        kind = getattr(row, "kind", None)
        size = getattr(row, "size_bytes", None)
        content = getattr(row, "content", None)
        content_len = len(content) if isinstance(content, str) else None
        status = getattr(row, "status", None)
        sample.append((path, kind, size, content_len, status))
    return {
        "success": res.success,
        "count": len(rows),
        "next_after": str(res.next_after) if getattr(res, "next_after", None) is not None else None,
        "errors": [(str(e.kind), str(e.path) if e.path else None, str(e.severity)) for e in res.errors],
        "first_50": sample,
        "last_path": str(getattr(rows[-1], "path", "")) if rows else None,
    }


def _summarize_grep(res: Rows[Any]) -> dict[str, Any]:
    rows = res.rows
    items = [
        (str(hit.path), getattr(hit, "count", None), len(getattr(hit, "lines", ()) or ()))
        for hit in rows[:100]
    ]
    return {
        "success": res.success,
        "count": len(rows),
        "errors": [(str(e.kind), str(e.severity), e.message[:80] if e.message else None) for e in res.errors],
        "hits": items,
    }


def _summarize_ranking(res: Ranking) -> dict[str, Any]:
    hits = [
        (str(hit.path), round(float(hit.score), 4), len(hit.regions))
        for hit in res.rows
    ]
    return {
        "success": res.success,
        "count": len(res.rows),
        "errors": [(str(e.kind), str(e.severity), e.message[:80] if e.message else None) for e in res.errors],
        "hits": hits,
    }


def _summarize_graph(res: Graph) -> dict[str, Any]:
    nodes = sorted((str(n.path), n.depth, n.kind) for n in res.nodes)
    edges = sorted((str(e.source), str(e.target), e.type) for e in res.edges)
    return {
        "success": res.success,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "errors": [(str(e.kind), str(e.severity)) for e in res.errors],
        "nodes": nodes[:100],
        "edges": edges[:100],
    }


def _summarize_maintenance(res: Maintenance) -> dict[str, Any]:
    return {
        "success": res.success,
        "errors": [(str(e.kind), str(e.severity)) for e in res.errors],
        "ops": list(res.ops),
    }


async def run_front_workloads(
    *,
    front: str,
    engine: EngineKind,
    scale: ScaleKind,
    manifest: CorpusManifest,
    work_dir: pathlib.Path,
    snapshot_dir: pathlib.Path = DEFAULT_SNAPSHOT_DIR,
    admin_url: str = DEFAULT_PG_ADMIN_URL,
    profile: bool = False,
    fast_iters: bool = False,
) -> list[WorkloadResult]:
    """Run all workloads belonging to *front* serially against a fresh clone of the snapshot."""
    results: list[WorkloadResult] = []
    iters_fast = 3 if fast_iters else 7
    iters_med = 2 if fast_iters else 5
    iters_heavy = 1 if fast_iters else 3

    async def _open_clone(tag: str, *, with_embedder: bool = True) -> tuple[DatabaseStorage, pathlib.Path | None, str | None]:
        return await clone_snapshot(
            engine,
            scale,
            work_dir,
            run_tag=tag,
            snapshot_dir=snapshot_dir,
            admin_url=admin_url,
            with_embedder=with_embedder,
        )

    async def _close_clone(storage: DatabaseStorage, sq: pathlib.Path | None, pg_db: str | None) -> None:
        await storage.close()
        if sq is not None:
            for p in (sq, pathlib.Path(f"{sq}-wal"), pathlib.Path(f"{sq}-shm")):
                if p.exists():
                    p.unlink()
        if pg_db is not None:
            await drop_pg_clone(pg_db, admin_url=admin_url)

    # ------------------------------------------------------------------
    # Front 1: rights (shared Google Drive permissions & cache spine)
    # ------------------------------------------------------------------
    if front == "rights":
        storage, sq, pg_db = await _open_clone("rights")
        meter = StorageMeter(storage)
        try:
            # Cold resolution across the 50 / 250 / 1,000 share ladder
            for pname in ("gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                target = Path(manifest.own_files[pname][0])

                async def _clear_cache() -> None:
                    storage._rights._cached.clear()
                    storage._rights._held = 0

                results.append(
                    await measure_workload(
                        name=f"rights_cold_resolve_{pname}",
                        front="rights",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth, t=target: storage.read(path=t, authority=a),
                        summarize=_summarize_rows,
                        warmup=1,
                        iterations=iters_med,
                        reset_between=_clear_cache,
                        profile=profile and pname == "gdrive_1000",
                    )
                )

            # Warm cache revalidation for heavy 1,000-share caller
            auth_1000 = _auth("gdrive_1000")
            target_1000 = Path(manifest.own_files["gdrive_1000"][0])
            results.append(
                await measure_workload(
                    name="rights_warm_reval_gdrive_1000",
                    front="rights",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(path=target_1000, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=2,
                    iterations=iters_fast,
                    profile=profile,
                )
            )

            # Multi-user cache thrash: 1,250 distinct users doing 2 passes over 1,024-cap cache
            # (pass 1 warms, pass 2 measures cache hit vs eviction thrashing across >1,024 active callers)
            thrash_users = [
                (Authority.of(Principal(f"u{u:04d}")), Path(f"/users/u{u:04d}"))
                for u in range(100, 1_350)
            ]

            async def _thrash_pass() -> dict[str, int]:
                ok = 0
                for u_auth, u_dir in thrash_users:
                    r = await storage.stat(path=u_dir, authority=u_auth)
                    if r.success and len(r.rows) == 1:
                        ok += 1
                return {"ok": ok}

            results.append(
                await measure_workload(
                    name="rights_cache_thrash_1250_users",
                    front="rights",
                    engine=engine,
                    scale=scale,
                    caller="multi_1250",
                    meter=meter,
                    fn=_thrash_pass,
                    summarize=lambda d: d,
                    warmup=1,
                    iterations=1,
                    profile=False,
                )
            )

            # ls /users over 2,500 private user directories across share ladder (road check explosion!)
            for pname in ("gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                results.append(
                    await measure_workload(
                        name=f"rights_ls_users_{pname}",
                        front="rights",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth: storage.ls(path=Path("/users"), authority=a),
                        summarize=_summarize_rows,
                        warmup=1,
                        iterations=iters_med,
                        profile=profile and pname == "gdrive_1000",
                    )
                )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 2: read
    # ------------------------------------------------------------------
    elif front == "read":
        storage, sq, pg_db = await _open_clone("read")
        meter = StorageMeter(storage)
        try:
            auth_1000 = _auth("gdrive_1000")
            sys_auth = _auth("system")
            own_path = Path(manifest.own_files["gdrive_1000"][0])
            shared_one = Path(manifest.shared_files["gdrive_1000"][0])
            shared_50 = [Path(p) for p in manifest.shared_files["gdrive_1000"][:50]]
            large_shared = Path(manifest.large_shared_file["gdrive_1000"])
            hidden_20 = [Path(p) for p in manifest.hidden_files[:20]]

            results.append(
                await measure_workload(
                    name="read_single_system",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="system",
                    meter=meter,
                    fn=lambda: storage.read(path=own_path, authority=sys_auth),
                    summarize=_summarize_rows,
                    warmup=2,
                    iterations=iters_fast,
                )
            )
            results.append(
                await measure_workload(
                    name="read_single_own_gdrive_1000",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(path=own_path, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=2,
                    iterations=iters_fast,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="read_single_shared_gdrive_1000",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(path=shared_one, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=2,
                    iterations=iters_fast,
                )
            )
            results.append(
                await measure_workload(
                    name="read_batch_50_shared_gdrive_1000",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(paths=shared_50, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="read_range_4kb_gdrive_1000",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(path=large_shared, range=ByteRange(0, 4096), authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=2,
                    iterations=iters_fast,
                )
            )
            results.append(
                await measure_workload(
                    name="read_hidden_20_gdrive_1000",
                    front="read",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.read(paths=hidden_20, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 3: write
    # ------------------------------------------------------------------
    elif front == "write":
        auth_1000 = _auth("gdrive_1000")
        sys_auth = _auth("system")
        own_path = Path(manifest.own_files["gdrive_1000"][0])
        team_root = manifest.team_roots["gdrive_1000"][0]
        payload_1 = manifest.write_payload_files[0][1]
        payload_500 = manifest.write_payload_files[:500]
        payload_1000 = manifest.write_payload_files[:1_000]

        # 1. Single-file overwrite (existing file in own home)
        storage, sq, pg_db = await _open_clone("write_ov")
        meter = StorageMeter(storage)
        try:
            ov_seq = [0]

            async def _do_overwrite() -> Rows[Any]:
                ov_seq[0] += 1
                body = f"/* rev {ov_seq[0]} */\n" + payload_1
                return await storage.write(entries=[Entry(path=own_path, content=body)], authority=auth_1000)

            results.append(
                await measure_workload(
                    name="write_single_overwrite_gdrive_1000",
                    front="write",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=_do_overwrite,
                    summarize=lambda r: {"success": r.success, "count": len(r.rows), "statuses": [c.status for c in r.rows]},
                    warmup=2,
                    iterations=iters_fast,
                    profile=profile,
                )
            )

            # 2. Single-file create (new file in own home, exercises label minting & posture hold)
            cr_seq = [0]

            async def _do_create() -> Rows[Any]:
                cr_seq[0] += 1
                p = Path(f"/users/u0003/bench_created_{cr_seq[0]:04d}.c")
                return await storage.write(entries=[Entry(path=p, content=payload_1)], authority=auth_1000)

            results.append(
                await measure_workload(
                    name="write_single_create_gdrive_1000",
                    front="write",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=_do_create,
                    summarize=lambda r: {"success": r.success, "count": len(r.rows), "statuses": [c.status for c in r.rows]},
                    warmup=2,
                    iterations=iters_fast,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

        # 3. Authorized batch write of 500 Linux files into granted team folder
        storage, sq, pg_db = await _open_clone("write_b500")
        meter = StorageMeter(storage)
        try:
            b_seq = [0]

            async def _do_batch_500() -> Rows[Any]:
                b_seq[0] += 1
                ents = [
                    Entry(path=Path(f"{team_root}/batch_{b_seq[0]:02d}/{fname}"), content=body)
                    for fname, body in payload_500
                ]
                return await storage.write(entries=ents, parents=True, authority=auth_1000)

            results.append(
                await measure_workload(
                    name="write_batch_500_gdrive_1000",
                    front="write",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=_do_batch_500,
                    summarize=lambda r: {"success": r.success, "count": len(r.rows)},
                    warmup=1,
                    iterations=iters_heavy,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

        # 4. System bulk ingest of 1,000 Linux files
        storage, sq, pg_db = await _open_clone("write_b1000")
        meter = StorageMeter(storage)
        try:
            s_seq = [0]

            async def _do_batch_1000() -> Rows[Any]:
                s_seq[0] += 1
                ents = [
                    Entry(path=Path(f"/public/ingest_{s_seq[0]:02d}/{fname}"), content=body)
                    for fname, body in payload_1000
                ]
                return await storage.write(entries=ents, parents=True, authority=sys_auth)

            results.append(
                await measure_workload(
                    name="write_batch_1000_system",
                    front="write",
                    engine=engine,
                    scale=scale,
                    caller="system",
                    meter=meter,
                    fn=_do_batch_1000,
                    summarize=lambda r: {"success": r.success, "count": len(r.rows)},
                    warmup=1,
                    iterations=iters_heavy,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 4: index (incremental refresh + full rebuild)
    # ------------------------------------------------------------------
    elif front == "index":
        sys_auth = _auth("system")
        payload_200 = manifest.write_payload_files[:200]

        # 1. Incremental refresh over 200 newly written real Linux files
        storage, sq, pg_db = await _open_clone("idx_ref")
        meter = StorageMeter(storage)
        try:
            # First flush snapshot's existing dirty overlay so refresh measures exactly 200 dirty files
            pre = await storage.refresh()
            assert pre.success, pre.errors
            ref_seq = [0]

            async def _seed_200_dirty() -> None:
                ref_seq[0] += 1
                ents = [
                    Entry(path=Path(f"/public/refresh_{ref_seq[0]:02d}/{fname}"), content=body)
                    for fname, body in payload_200
                ]
                w = await storage.write(entries=ents, parents=True, authority=sys_auth)
                assert w.success, w.errors[:3]

            results.append(
                await measure_workload(
                    name="index_refresh_200_files",
                    front="index",
                    engine=engine,
                    scale=scale,
                    caller="system",
                    meter=meter,
                    fn=lambda: storage.refresh(),
                    summarize=_summarize_maintenance,
                    warmup=0,
                    iterations=iters_heavy,
                    reset_between=_seed_200_dirty,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

        # 2. Full rebuild over entire corpus
        storage, sq, pg_db = await _open_clone("idx_reb")
        meter = StorageMeter(storage)
        try:
            results.append(
                await measure_workload(
                    name="index_rebuild_full",
                    front="index",
                    engine=engine,
                    scale=scale,
                    caller="system",
                    meter=meter,
                    fn=lambda: storage.rebuild(),
                    summarize=_summarize_maintenance,
                    warmup=0,
                    iterations=1,
                    profile=False,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 5: glob
    # ------------------------------------------------------------------
    elif front == "glob":
        storage, sq, pg_db = await _open_clone("glob")
        meter = StorageMeter(storage)
        try:
            for pname in ("gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                results.append(
                    await measure_workload(
                        name=f"glob_users_root_{pname}",
                        front="glob",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth: storage.glob(patterns=("/users/*",), authority=a),
                        summarize=_summarize_rows,
                        warmup=1,
                        iterations=iters_med,
                        profile=profile and pname == "gdrive_1000",
                    )
                )

            auth_1000 = _auth("gdrive_1000")
            team_root = Path(manifest.team_roots["gdrive_1000"][0])
            results.append(
                await measure_workload(
                    name="glob_users_c_files_gdrive_1000",
                    front="glob",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.glob(patterns=("/users/**/*.c",), authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="glob_all_headers_paged_gdrive_1000",
                    front="glob",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.glob(patterns=("/**/*.h",), limit=50, authority=auth_1000),
                    summarize=_summarize_rows,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="glob_team_scoped_gdrive_1000",
                    front="glob",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.glob(
                        patterns=("**/*.c",),
                        scope=ScopeChannel(roots=(team_root,), arms=("**",)),
                        authority=auth_1000,
                    ),
                    summarize=_summarize_rows,
                    warmup=1,
                    iterations=iters_med,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 6: grep
    # ------------------------------------------------------------------
    elif front == "grep":
        storage, sq, pg_db = await _open_clone("grep")
        meter = StorageMeter(storage)
        try:
            for pname in ("system", "gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                results.append(
                    await measure_workload(
                        name=f"grep_rare_symbol_{pname}",
                        front="grep",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth: storage.grep(
                            pattern="EXPORT_SYMBOL_GPL",
                            fixed_strings=True,
                            max_count=50,
                            authority=a,
                        ),
                        summarize=_summarize_grep,
                        warmup=1,
                        iterations=iters_med,
                        profile=profile and pname == "gdrive_1000",
                    )
                )

            auth_1000 = _auth("gdrive_1000")
            team_root = Path(manifest.team_roots["gdrive_1000"][0])
            results.append(
                await measure_workload(
                    name="grep_common_token_gdrive_1000",
                    front="grep",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.grep(
                        pattern="return 0;",
                        fixed_strings=True,
                        max_count=50,
                        authority=auth_1000,
                    ),
                    summarize=_summarize_grep,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="grep_scoped_team_gdrive_1000",
                    front="grep",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.grep(
                        pattern="struct",
                        fixed_strings=True,
                        max_count=50,
                        scope=ScopeChannel(roots=(team_root,), arms=("**",)),
                        authority=auth_1000,
                    ),
                    summarize=_summarize_grep,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 7: search (hybrid BM25 + vector cosine, plus lexical-only)
    # ------------------------------------------------------------------
    elif front == "search":
        storage, sq, pg_db = await _open_clone("search", with_embedder=True)
        meter = StorageMeter(storage)
        query = "memory allocation lock mutex page"
        try:
            for pname in ("system", "gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                results.append(
                    await measure_workload(
                        name=f"search_hybrid_unscoped_{pname}",
                        front="search",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth: storage.search(query=query, limit=10, authority=a),
                        summarize=_summarize_ranking,
                        warmup=1,
                        iterations=iters_med,
                        profile=profile and pname == "gdrive_1000",
                    )
                )

            auth_1000 = _auth("gdrive_1000")
            team_root = Path(manifest.team_roots["gdrive_1000"][0])
            results.append(
                await measure_workload(
                    name="search_scoped_narrow_gdrive_1000",
                    front="search",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.search(
                        query=query,
                        limit=10,
                        scope=ScopeChannel(roots=(team_root,), arms=("**",)),
                        authority=auth_1000,
                    ),
                    summarize=_summarize_ranking,
                    warmup=1,
                    iterations=iters_med,
                )
            )
            results.append(
                await measure_workload(
                    name="search_scoped_wide_gdrive_1000",
                    front="search",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.search(
                        query=query,
                        limit=10,
                        globs=("/teams/**",),
                        authority=auth_1000,
                    ),
                    summarize=_summarize_ranking,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

        # Pure lexical-only search (no embedder) to isolate BM25 leg from vector leg
        storage, sq, pg_db = await _open_clone("search_lex", with_embedder=False)
        meter = StorageMeter(storage)
        try:
            auth_1000 = _auth("gdrive_1000")
            results.append(
                await measure_workload(
                    name="search_lexical_only_gdrive_1000",
                    front="search",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.search(query=query, limit=10, authority=auth_1000),
                    summarize=_summarize_ranking,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    # ------------------------------------------------------------------
    # Front 8: traverse
    # ------------------------------------------------------------------
    elif front == "traverse":
        storage, sq, pg_db = await _open_clone("traverse")
        meter = StorageMeter(storage)
        try:
            for pname in ("gdrive_50", "gdrive_250", "gdrive_1000"):
                auth = _auth(pname)
                seed = Path(manifest.traverse_seeds[pname][0])
                results.append(
                    await measure_workload(
                        name=f"traverse_outbound_d3_{pname}",
                        front="traverse",
                        engine=engine,
                        scale=scale,
                        caller=pname,
                        meter=meter,
                        fn=lambda a=auth, s=seed: storage.traverse(
                            method="outbound",
                            path=s,
                            depth=3,
                            limit=100,
                            authority=a,
                        ),
                        summarize=_summarize_graph,
                        warmup=1,
                        iterations=iters_med,
                        profile=profile and pname == "gdrive_1000",
                    )
                )

            auth_1000 = _auth("gdrive_1000")
            seeds_1000 = [Path(s) for s in manifest.traverse_seeds["gdrive_1000"]]
            results.append(
                await measure_workload(
                    name="traverse_neighborhood_d2_gdrive_1000",
                    front="traverse",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.traverse(
                        method="neighborhood",
                        path=seeds_1000[0],
                        depth=2,
                        limit=100,
                        authority=auth_1000,
                    ),
                    summarize=_summarize_graph,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
            results.append(
                await measure_workload(
                    name="traverse_meet_gdrive_1000",
                    front="traverse",
                    engine=engine,
                    scale=scale,
                    caller="gdrive_1000",
                    meter=meter,
                    fn=lambda: storage.traverse(
                        method="meet",
                        paths=[seeds_1000[0], seeds_1000[2]],
                        depth=4,
                        limit=100,
                        authority=auth_1000,
                    ),
                    summarize=_summarize_graph,
                    warmup=1,
                    iterations=iters_med,
                    profile=profile,
                )
            )
        finally:
            meter.uninstall()
            await _close_clone(storage, sq, pg_db)

    else:
        msg = f"Unknown front: {front!r}; expected one of {ALL_FRONTS}"
        raise ValueError(msg)

    return results
