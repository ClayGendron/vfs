"""CLI entry point to build snapshots, execute serial benchmarks, and verify gates."""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
import tempfile
from typing import Any, cast

from .corpus import (
    DEFAULT_LINUX_DIR,
    DEFAULT_PG_ADMIN_URL,
    DEFAULT_SNAPSHOT_DIR,
    CorpusManifest,
    EngineKind,
    ScaleKind,
    build_snapshot,
    snapshot_manifest_path,
)
from .meter import compare_results
from .workloads import ALL_FRONTS, run_front_workloads


def _parse_engines(raw: str) -> list[EngineKind]:
    if raw == "both":
        return ["sqlite", "postgres"]
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    for p in parts:
        if p not in ("sqlite", "postgres"):
            raise ValueError(f"Unsupported engine: {p!r}")
    return cast("list[EngineKind]", parts)


def _parse_fronts(raw: str) -> list[str]:
    if raw == "all":
        return list(ALL_FRONTS)
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    for p in parts:
        if p not in ALL_FRONTS:
            raise ValueError(f"Unsupported front: {p!r}; expected one of {ALL_FRONTS}")
    return parts


async def _cmd_build(args: argparse.Namespace) -> int:
    engines = _parse_engines(args.engine)
    scale = cast("ScaleKind", args.scale)
    for eng in engines:
        await build_snapshot(
            eng,
            scale,
            linux_dir=pathlib.Path(args.linux_dir),
            snapshot_dir=pathlib.Path(args.snapshot_dir),
            admin_url=args.pg_url,
        )
    return 0


async def _cmd_run(args: argparse.Namespace) -> int:
    engines = _parse_engines(args.engine)
    fronts = _parse_fronts(args.fronts)
    scale = cast("ScaleKind", args.scale)
    snapshot_dir = pathlib.Path(args.snapshot_dir)

    all_records: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vfs-bench-work-") as tmp:
        work_dir = pathlib.Path(tmp)
        for eng in engines:
            mpath = snapshot_manifest_path(eng, scale, snapshot_dir)
            if not mpath.exists():
                print(f"Manifest missing for {eng}/{scale} ({mpath}); run `build` first.", file=sys.stderr)
                return 2
            manifest = CorpusManifest.load(mpath)
            for front in fronts:
                print(f"=== Running [{eng}/{scale}] front={front} ===", flush=True)
                res_list = await run_front_workloads(
                    front=front,
                    engine=eng,
                    scale=scale,
                    manifest=manifest,
                    work_dir=work_dir,
                    snapshot_dir=snapshot_dir,
                    admin_url=args.pg_url,
                    profile=args.profile,
                    fast_iters=args.fast,
                )
                for r in res_list:
                    d = r.to_dict()
                    all_records.append(d)
                    print(
                        f"  {r.name:<38} med={r.wall_ms_median:>8.2f}ms "
                        f"p95={r.wall_ms_p95:>8.2f}ms sql={r.sql_statements:>3} "
                        f"(ctrl={r.control_statements:>2}) rows={r.rows_retrieved:>6} "
                        f"bytes={r.bytes_retrieved:>9} fp={r.fingerprint}",
                        flush=True,
                    )
                if args.out:
                    out_path = pathlib.Path(args.out)
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(json.dumps(all_records, indent=2), encoding="utf-8")

    if args.out:
        print(f"Wrote {len(all_records)} records to {args.out}", flush=True)

    if args.baseline:
        base_records = json.loads(pathlib.Path(args.baseline).read_text(encoding="utf-8"))
        table, ok = compare_results(base_records, all_records)
        print("\n" + table, flush=True)
        if not ok and args.strict_gate:
            return 1
    return 0


def _cmd_compare(args: argparse.Namespace) -> int:
    base_records = json.loads(pathlib.Path(args.baseline).read_text(encoding="utf-8"))
    curr_records = json.loads(pathlib.Path(args.current).read_text(encoding="utf-8"))
    table, ok = compare_results(base_records, curr_records)
    print(table)
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="vfs enterprise Google-Drive performance benchmark harness")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="Build and snapshot benchmark database")
    p_build.add_argument("--engine", default="both", help="sqlite, postgres, or both")
    p_build.add_argument("--scale", default="small", choices=("small", "medium", "large"))
    p_build.add_argument("--linux-dir", default=str(DEFAULT_LINUX_DIR))
    p_build.add_argument("--snapshot-dir", default=str(DEFAULT_SNAPSHOT_DIR))
    p_build.add_argument("--pg-url", default=DEFAULT_PG_ADMIN_URL)

    p_run = sub.add_parser("run", help="Run benchmark workloads serially")
    p_run.add_argument("--engine", default="both", help="sqlite, postgres, or both")
    p_run.add_argument("--scale", default="small", choices=("small", "medium", "large"))
    p_run.add_argument("--fronts", default="all", help="all or comma-separated fronts")
    p_run.add_argument("--snapshot-dir", default=str(DEFAULT_SNAPSHOT_DIR))
    p_run.add_argument("--pg-url", default=DEFAULT_PG_ADMIN_URL)
    p_run.add_argument("--out", default="", help="Write JSON results to this file")
    p_run.add_argument("--baseline", default="", help="Compare against baseline JSON")
    p_run.add_argument("--strict-gate", action="store_true", help="Exit non-zero if any SQL/bytes/parity gate fails")
    p_run.add_argument("--profile", action="store_true", help="Capture cProfile top functions on heavy workloads")
    p_run.add_argument("--fast", action="store_true", help="Fewer iterations for rapid iteration")

    p_cmp = sub.add_parser("compare", help="Compare two benchmark JSON result files")
    p_cmp.add_argument("baseline")
    p_cmp.add_argument("current")

    args = parser.parse_args(argv)
    if args.cmd == "build":
        return asyncio.run(_cmd_build(args))
    if args.cmd == "run":
        return asyncio.run(_cmd_run(args))
    if args.cmd == "compare":
        return _cmd_compare(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
