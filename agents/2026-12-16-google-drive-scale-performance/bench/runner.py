"""Command line of the harness: build a snapshot, run workloads against one head, compare two result files.

Started with the interpreter of the head under test, from the directory that holds ``bench/``::

    <checkout>/.venv/bin/python -m bench.runner build --engine sqlite --scale small
    <checkout>/.venv/bin/python -m bench.runner run --engine sqlite --scale small --out results/x.json
    python -m bench.runner compare results/base.json results/x.json --strict-gate
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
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
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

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
from .gate import HARNESS_VERSION, RefusedError, check_comparable
from .meter import compare_results
from .workloads import ALL_FRONTS, run_front_workloads

if TYPE_CHECKING:
    from collections.abc import Generator

ENV_LINUX_DIR = "VFS_BENCH_LINUX_DIR"
ENV_SNAPSHOT_DIR = "VFS_BENCH_SNAPSHOT_DIR"
ENV_PG_URL = "VFS_BENCH_PG_URL"


class UsageError(Exception):
    """A command line the harness refuses, with the reason and what to do instead."""


@dataclass(frozen=True)
class RunningProxy:
    """The proxy child of one run: its process id and its two ports."""

    pid: int
    listen: int
    stats: int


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
    """Run the named fronts against one engine and write one result file."""
    engine = cast("EngineKind", args.engine)
    scale = cast("ScaleKind", args.scale)
    snapshot_dir = _required_dir(args.snapshot_dir, ENV_SNAPSHOT_DIR, "name the directory `build` wrote")
    admin_url = _pg_url(args, engine)
    manifest_path = snapshot_manifest_path(engine, scale, snapshot_dir)
    if not manifest_path.exists():
        raise UsageError(
            f"no snapshot for {engine}/{scale} at schema {SCHEMA_FORMAT_VERSION} ({manifest_path}); run build"
        )
    manifest = CorpusManifest.load(manifest_path)
    records: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="vfs-bench-", dir=snapshot_dir) as tmp:
        for front in _fronts(args.fronts):
            print(f"=== {engine}/{scale} front={front}", flush=True)
            results = await run_front_workloads(
                front=front,
                engine=engine,
                scale=scale,
                manifest=manifest,
                work_dir=pathlib.Path(tmp),
                snapshot_dir=snapshot_dir,
                admin_url=admin_url,
                fast_iters=args.fast,
            )
            records.extend(r.to_dict() for r in results)
    result = {"meta": await result_meta(engine, manifest, admin_url), "workloads": records}
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} workloads to {out}", flush=True)
    return 0


def compare(args: argparse.Namespace) -> int:
    """Print the comparison of two result files; refuse files that measured different things."""
    baseline = _load(args.baseline)
    current = _load(args.current)
    try:
        check_comparable(baseline, current)
    except RefusedError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    table, ok = compare_results(baseline["workloads"], current["workloads"])
    print(table)
    return 0 if ok or not args.strict_gate else 1


@contextmanager
def proxy_for(admin_url: str) -> Generator[RunningProxy, None, None]:
    """Start the latency proxy in front of *admin_url*'s server; stop it by process id however the run ends."""
    url = make_url(admin_url)
    child = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "bench.latency_proxy",
            "--upstream-host",
            url.host or "127.0.0.1",
            "--upstream-port",
            str(url.port or 5432),
        ],
        cwd=pathlib.Path(__file__).resolve().parent.parent,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout is not None
        ports = json.loads(child.stdout.readline() or "{}")
        if "listen" not in ports:
            raise UsageError("the latency proxy did not start; run `python -m bench.latency_proxy` to see why")
        yield RunningProxy(child.pid, ports["listen"], ports["stats"])
    finally:
        _stop(child)


# ---------------------------------------------------------------------------
# Result metadata
# ---------------------------------------------------------------------------


async def result_meta(engine: EngineKind, manifest: CorpusManifest, admin_url: str | None) -> dict[str, Any]:
    """What a result file measured and on what: head, schema, engine, machine, corpus and harness."""
    source = pathlib.Path(vfs.__file__).resolve().parent
    commit = _git(source, "rev-parse", "HEAD")
    dirty = bool(_git(source, "status", "--porcelain", "--untracked-files=no"))
    engine_version, vector_version = await _engine_versions(engine, admin_url)
    pages, page_size = os.sysconf("SC_PHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
    return {
        "vfs_commit": commit,
        "vfs_dirty": dirty,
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
    }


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
    p_run.add_argument("--out", required=True, help="the result file to write")
    p_run.add_argument("--fast", action="store_true", help="fewer timed iterations")

    p_cmp = sub.add_parser("compare", help="compare two result files")
    p_cmp.add_argument("baseline")
    p_cmp.add_argument("current")
    p_cmp.add_argument("--strict-gate", action="store_true", help="exit non-zero on any regression")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "build":
            return asyncio.run(build(args))
        if args.cmd == "run":
            return asyncio.run(run(args))
        return compare(args)
    except UsageError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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


def _stop(child: subprocess.Popen[str]) -> None:
    if child.poll() is None:
        os.kill(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.kill(child.pid, signal.SIGKILL)
            child.wait(timeout=10)
    if child.stdout is not None:
        child.stdout.close()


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
