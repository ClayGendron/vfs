"""Command line of the harness: build a snapshot, run workloads against one head, compare two result files.

Started with the interpreter of the head under test, from the directory that holds ``bench/``::

    <checkout>/.venv/bin/python -m bench.runner build --engine sqlite --scale small
    <checkout>/.venv/bin/python -m bench.runner run --engine sqlite --scale small --out results/x.json
    python -m bench.runner compare results/base.json results/x.json --strict-gate
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import datetime as dt
import fnmatch
import hashlib
import importlib.metadata
import json
import os
import pathlib
import platform
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Any, cast

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

import vfs
from vfs.models.rows import SCHEMA_FORMAT_VERSION

from .corpus import (
    CLONE_HINT,
    CorpusManifest,
    EngineKind,
    ScaleKind,
    build_snapshot,
    snapshot_manifest_path,
)
from .gate import HARNESS_VERSION, RefusedError, check_shapes, failed, render, render_run_shapes, snapshot_warning
from .gate import compare as compare_files
from .latency_proxy import proxy_for
from .meter import Front, measure
from .network import PROFILES
from .report import build_report
from .workloads import ALL_FRONTS, FRONTS

ENV_LINUX_DIR = "VFS_BENCH_LINUX_DIR"
ENV_SNAPSHOT_DIR = "VFS_BENCH_SNAPSHOT_DIR"
ENV_PG_URL = "VFS_BENCH_PG_URL"


class UsageError(Exception):
    """A command line the harness refuses, with the reason and what to do instead."""


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


async def build(args: argparse.Namespace) -> int:
    """Build the snapshot of each engine named on the command line."""
    linux_dir = _required_dir(args.linux_dir, ENV_LINUX_DIR, f"clone the corpus with `{CLONE_HINT}`")
    snapshot_dir = _required_dir(args.snapshot_dir, ENV_SNAPSHOT_DIR, "name a directory to hold the snapshots")
    for engine in _engines(args.engine):
        await build_snapshot(
            engine,
            cast("ScaleKind", args.scale),
            linux_dir=linux_dir,
            snapshot_dir=snapshot_dir,
            admin_url=_pg_url(args, engine),
        )
    return 0


async def run(args: argparse.Namespace) -> int:
    """Run the named fronts against one engine and write one result file, rewritten after each front."""
    engine = cast("EngineKind", args.engine)
    scale = cast("ScaleKind", args.scale)
    snapshot_dir = _required_dir(args.snapshot_dir, ENV_SNAPSHOT_DIR, "name the directory `build` wrote")
    admin_url = _pg_url(args, engine)
    manifest_path = snapshot_manifest_path(engine, scale, snapshot_dir)
    if not manifest_path.exists():
        detail = f"{engine}/{scale} at schema {SCHEMA_FORMAT_VERSION} ({manifest_path})"
        raise UsageError(f"no snapshot for {detail}; run build")
    manifest = CorpusManifest.load(manifest_path)
    fronts = _fronts(args.fronts)
    meta = await result_meta(engine, manifest, admin_url)
    meta["snapshot_id"] = snapshot_id(manifest_path)
    meta["front_seconds"] = {}
    if engine == "postgres":
        await _require_pg_stat_statements(admin_url)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, Any]] = []
    with contextlib.ExitStack() as stack:
        proxy = None
        if engine == "postgres":
            url = make_url(admin_url)
            proxy = stack.enter_context(proxy_for(url.host or "127.0.0.1", url.port or 5432))
        work_dir = pathlib.Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="work-", dir=snapshot_dir)))
        for name in fronts:
            plan = FRONTS[name]
            chosen = [w for w in plan.workloads(manifest) if fnmatch.fnmatch(w.name, args.workloads)]
            if not chosen:
                continue
            print(f"=== {engine}/{scale} front={name}", flush=True)
            front = Front(
                engine,
                scale,
                name,
                snapshot_dir=snapshot_dir,
                work_dir=work_dir,
                admin_url=admin_url,
                proxy=proxy,
                embed_dim=plan.embed_dim,
                empty=plan.empty,
            )
            started = time.perf_counter()
            await front.open()
            try:
                if plan.setup is not None:
                    await plan.setup((await front.storage(counted=False, embedder=plan.setup_embedder)).storage)
                for workload in chosen:
                    record = await measure(workload, front)
                    records.append(record)
                    print(_line(record), flush=True)
            finally:
                await front.close()
            meta["front_seconds"][name] = round(time.perf_counter() - started, 1)
            out.write_text(_dumps(meta, records), encoding="utf-8")
    print(f"wrote {len(records)} workloads to {out}", flush=True)
    print("shape checks of this file, without a baseline (printed, never failing):")
    print(render_run_shapes(check_shapes({"meta": meta, "workloads": records})))
    return 0


def compare(args: argparse.Namespace) -> int:
    """Print the rules' verdicts and the current file's shape checks; refuse files that measured different things."""
    baseline = _load(args.baseline)
    current = _load(args.current)
    try:
        verdicts = compare_files(baseline, current, only_common=args.only_common)
    except RefusedError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    shapes = check_shapes(current, baseline)
    if args.only_common:
        names = {w["name"] for w in current["workloads"]}
        names ^= {w["name"] for w in baseline["workloads"]}
        shapes = [v for v in shapes if v.kind != "absent"]
        print(f"only common workloads: {len(names)} present in one file alone were skipped")
    print(f"{_code(baseline)} -> {_code(current)} on {current['meta']['engine']}")
    if warning := snapshot_warning(baseline, current):
        print(warning)
    print(render(verdicts) or "no count moved past its rule")
    print("shape checks of the current file, against the baseline's:")
    print(render(shapes) or "every shape check passed")
    red = failed(verdicts) or failed(shapes)
    return 1 if red and args.strict_gate else 0


def report(args: argparse.Namespace) -> int:
    """Write ``results.md`` from the named result files."""
    results = [_load(path) for path in args.files]
    out = pathlib.Path(args.out)
    out.write_text(build_report(results), encoding="utf-8")
    print(f"wrote {out} from {len(results)} result files")
    return 0


# ---------------------------------------------------------------------------
# Result metadata
# ---------------------------------------------------------------------------


async def result_meta(engine: EngineKind, manifest: CorpusManifest, admin_url: str | None) -> dict[str, Any]:
    """What a result file measured and on what: head, schema, engine, machine, corpus and harness."""
    source = pathlib.Path(vfs.__file__).resolve().parent
    commit = _git(source, "rev-parse", "HEAD")
    root = pathlib.Path(_git(source, "rev-parse", "--show-toplevel"))
    dirty = bool(_git(root, "status", "--porcelain", "--untracked-files=no", "--", "src", "crates"))
    code = _git(root, "log", "-1", "--format=%H", "--", ".", ":(exclude)agents")
    engine_version, vector_version = await _engine_versions(engine, admin_url)
    pages, page_size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
    return {
        "vfs_commit": commit,
        "vfs_dirty": dirty,
        "vfs_code_commit": code,
        "schema_version": SCHEMA_FORMAT_VERSION,
        "engine": engine,
        "engine_version": engine_version,
        "vector_version": vector_version,
        "python": platform.python_version(),
        "cpus": os.cpu_count(),
        "memory_bytes": pages * page_size,
        "utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "kernel_commit": manifest.kernel_commit,
        "scale": manifest.scale,
        "harness_version": HARNESS_VERSION,
        "network_profiles": {name: dataclasses.asdict(profile) for name, profile in PROFILES.items()},
    }


def snapshot_id(manifest_path: pathlib.Path) -> str:
    """The identity of one built snapshot: a hash of its manifest, which names its schema version.

    Two builds of one corpus and schema may still differ in what the engine's planner reads, so a
    file records which build it measured.
    """
    data = manifest_path.read_bytes() + str(SCHEMA_FORMAT_VERSION).encode()
    return hashlib.sha256(data).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    """Parse the command line and run one command."""
    parser = argparse.ArgumentParser(description="vfs scale benchmark: counts the wire and the work")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_build = sub.add_parser("build", help="build the snapshot of one scale")
    p_build.add_argument("--engine", default="both", help="sqlite, postgres or both")
    p_build.add_argument("--scale", default="small", choices=("small", "medium", "large"))
    p_build.add_argument("--linux-dir", default=None, help=f"a Linux kernel checkout, or ${ENV_LINUX_DIR}")
    p_build.add_argument("--snapshot-dir", default=None, help=f"where snapshots go, or ${ENV_SNAPSHOT_DIR}")
    p_build.add_argument("--pg-url", default=None, help=f"the PostgreSQL admin URL, or ${ENV_PG_URL}")

    p_run = sub.add_parser("run", help="run workloads against the head this interpreter imports")
    p_run.add_argument("--engine", required=True, choices=("sqlite", "postgres"))
    p_run.add_argument("--scale", default="small", choices=("small", "medium", "large"))
    p_run.add_argument("--fronts", default="all", help="all, or a comma-separated list of fronts")
    p_run.add_argument("--snapshot-dir", default=None, help=f"where snapshots are, or ${ENV_SNAPSHOT_DIR}")
    p_run.add_argument("--pg-url", default=None, help=f"the PostgreSQL admin URL, or ${ENV_PG_URL}")
    p_run.add_argument("--workloads", default="*", help="run only workloads whose name matches this glob")
    p_run.add_argument("--out", required=True, help="the result file to write")

    p_cmp = sub.add_parser("compare", help="compare two result files")
    p_cmp.add_argument("baseline")
    p_cmp.add_argument("current")
    p_cmp.add_argument("--strict-gate", action="store_true", help="exit non-zero on any regression")
    p_cmp.add_argument("--only-common", action="store_true", help="skip workloads absent from either file")

    p_report = sub.add_parser("report", help="write results.md from result files")
    p_report.add_argument("files", nargs="+")
    p_report.add_argument("--out", required=True, help="the Markdown file to write")

    args = parser.parse_args(argv)
    signal.signal(signal.SIGTERM, _terminated)
    try:
        if args.cmd == "build":
            return asyncio.run(build(args))
        if args.cmd == "run":
            return asyncio.run(run(args))
        if args.cmd == "report":
            return report(args)
        return compare(args)
    except UsageError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _terminated(signum: int, _frame: object) -> None:
    # Raising lets every finally and context manager run: the proxy, the work directory, the clone.
    raise SystemExit(128 + signum)


def _required_dir(given: str | None, env: str, hint: str) -> pathlib.Path:
    raw = given or os.environ.get(env)
    if not raw:
        raise UsageError(f"no directory given: pass it on the command line or set ${env}; {hint}")
    return pathlib.Path(raw)


def _pg_url(args: argparse.Namespace, engine: str) -> str:
    url = args.pg_url or os.environ.get(ENV_PG_URL) or ""
    if engine in ("postgres", "both") and not url:
        raise UsageError(f"no PostgreSQL URL: pass --pg-url or set ${ENV_PG_URL}")
    return url


def _engines(raw: str) -> list[EngineKind]:
    if raw == "both":
        return ["sqlite", "postgres"]
    if raw not in ("sqlite", "postgres"):
        raise UsageError(f"unknown engine {raw!r}")
    return [raw]


def _fronts(raw: str) -> list[str]:
    if raw == "all":
        return list(ALL_FRONTS)
    names = [part.strip() for part in raw.split(",") if part.strip()]
    unknown = [name for name in names if name not in ALL_FRONTS]
    if unknown:
        raise UsageError(f"unknown fronts {unknown}; the fronts are {', '.join(ALL_FRONTS)}")
    return names


async def _require_pg_stat_statements(admin_url: str) -> None:
    control = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with control.connect() as conn:
            loaded = (await conn.execute(text("SHOW shared_preload_libraries"))).scalar_one()
            if "pg_stat_statements" not in str(loaded):
                raise UsageError(
                    "pg_stat_statements is not loaded; add these two lines to postgresql.conf and restart the server:\n"
                    "  shared_preload_libraries = 'pg_stat_statements'\n  pg_stat_statements.track = top"
                )
            track = (await conn.execute(text("SHOW pg_stat_statements.track"))).scalar_one()
            if track != "top":
                raise UsageError(
                    f"pg_stat_statements.track is {track!r}; set it to 'top' in postgresql.conf and restart the "
                    "server, since a nested statement's blocks are already counted in its top-level statement"
                )
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS pg_stat_statements"))
    finally:
        await control.dispose()


def _line(record: dict[str, Any]) -> str:
    counts = record.get("counts", {})
    work = counts.get("blocks", counts.get("vm_steps", "-"))
    ms = record.get("ms", {}).get("median", "-")
    return (
        f"  {record['name']:<48} {record['status']:<5} stmts={counts.get('statements', '-')} "
        f"rt={counts.get('round_trips', '-')} sent={counts.get('bytes_sent', '-')} "
        f"recv={counts.get('bytes_received', '-')} work={work} ms={ms}"
        + (f" error={record['error']}" if "error" in record else "")
    )


def _code(result: dict[str, Any]) -> str:
    # The last commit that touched vfs itself; a harness commit on the same checkout leaves it.
    return str(result["meta"].get("vfs_code_commit") or result["meta"]["vfs_commit"])[:8]


def _dumps(meta: dict[str, Any], records: list[dict[str, Any]]) -> str:
    # One workload a line: small to commit, and a diff names the workloads that moved.
    rows = ",\n".join(json.dumps(r, sort_keys=True) for r in records)
    return f'{{"meta": {json.dumps(meta, sort_keys=True)},\n"workloads": [\n{rows}\n]}}\n'


def _load(path: str) -> dict[str, Any]:
    data = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "meta" not in data:
        raise UsageError(f"{path} carries no metadata; it was written by an older harness and cannot be compared")
    return data


def _git(directory: pathlib.Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(directory), *arguments], capture_output=True, text=True, timeout=30)
    return done.stdout.strip() if done.returncode == 0 else "unknown"


async def _engine_versions(engine: EngineKind, admin_url: str | None) -> tuple[str, str]:
    if engine == "sqlite":
        return sqlite3.sqlite_version, importlib.metadata.version("sqlite-vec")
    assert admin_url is not None
    control = create_async_engine(admin_url)
    try:
        async with control.connect() as conn:
            server = (await conn.execute(text("SHOW server_version"))).scalar_one()
            found = await conn.execute(
                text("SELECT default_version FROM pg_available_extensions WHERE name = 'vector'")
            )
            vector = found.scalar_one_or_none() or "none"
    finally:
        await control.dispose()
    return str(server), str(vector)


if __name__ == "__main__":
    raise SystemExit(main())
