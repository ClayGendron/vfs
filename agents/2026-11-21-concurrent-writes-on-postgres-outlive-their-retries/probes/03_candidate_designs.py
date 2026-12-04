"""Probe 03: the losing cases of probe 01 under two candidate designs, patched in at run time, with their invariants.

Usage: ``uv run python probes/03_candidate_designs.py <rc|nobump|today> [N ...] [--rounds R]``.

- ``today``: the code as it is, for the baseline.
- ``rc``: the write runner's connection is pinned to READ COMMITTED (the profile's topology isolation) in
  place of REPEATABLE READ, with nothing else changed: no serialization point, the same guards.
- ``nobump``: REPEATABLE READ kept, and ``WritePlan.derive_bumps`` returns nothing, so no create bumps
  its parent's version. It measures what is left once the hot row is gone; it drops the parent's address
  proof, so it is a measurement, never a design as it stands.
- ``rc-redrive``: READ COMMITTED as ``rc``, and the profile's ``guard_miss`` set to ``redrive``, so a guarded
  update a rival beat restarts the attempt from a fresh read instead of answering ``conflict``. ``--retries``
  sets the budget, to show how many attempts a queue of N same-row writers needs.

Beside probe 01's counts it checks, per burst: every call that answered success left its file; in
``new-one-dir`` the directory's version rose by exactly the number of creates served (``today``/``rc``);
in ``edit-same`` every served edit's line is in the final body; in ``overwrite-same`` the final body is
one of the bodies sent. A broken invariant prints ``INVARIANT``.

What it printed on ``dev`` at ``bd9bc4d1`` is in ``probes/03_results.txt``.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import sys
import uuid
from dataclasses import replace
from pathlib import Path as FilePath
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs.storage.backends.database import backend as backend_module
from vfs.storage.backends.database.staging import WritePlan
from vfs.storage.backends.postgres import PostgresStorage

sys.path.insert(0, str(FilePath(__file__).parent))
probe01 = importlib.import_module("01_concurrent_writes")

CASES = ("new-one-dir", "new-shared-parent", "new-own-new-dir", "overwrite-same", "edit-same")
_ORIGINAL_OPTIONS = backend_module.op_execution_options


def _read_committed_writes(profile: Any, *, writer: bool) -> dict[str, str | bool]:
    options = _ORIGINAL_OPTIONS(profile, writer=writer)
    if writer:
        options["isolation_level"] = "READ COMMITTED"
    return options


async def parent_version(storage: Any, schema: str, path: str) -> int | None:
    async with storage._host.engine.connect() as conn:
        found = await conn.execute(text(f'SELECT version FROM "{schema}".vfs_entries WHERE path = :p'), {"p": path})
        return found.scalar_one_or_none()


async def body_of(storage: Any, path: str) -> str:
    result = await storage.read(path=probe01.Path(path))
    return result.observations[0].content if result.observations else ""


async def burst(storage: Any, schema: str, case: str, n: int, variant: str) -> tuple[int, int, int, list[str]]:
    root = f"/{case}/r-{uuid.uuid4().hex[:6]}"
    await probe01.setup(storage, case, root, n)
    before = await parent_version(storage, schema, f"{root}/d")
    probe01.CALLS.clear()
    probe01.RECORDING["on"] = True
    results = await asyncio.gather(*(probe01.call(storage, case, root, i) for i in range(n)))
    probe01.RECORDING["on"] = False
    served = [i for i, r in enumerate(results) if r.success]
    refused = n - len(served)
    retries = sum(record["attempts"] - 1 for record in probe01.CALLS)
    broken: list[str] = [
        f"refusal {e.kind}{' retryable' if e.retryable else ''}: {' '.join(e.message.split()[:9])}"
        for r in results[:1] + [r for r in results if not r.success][:1]
        for e in r.errors[:1]
    ]
    if case == "new-one-dir" and variant != "nobump":
        after = await parent_version(storage, schema, f"{root}/d")
        if before is None or after != before + len(served):
            broken.append(f"directory version {before} -> {after} for {len(served)} creates")
    if case == "edit-same":
        final = await body_of(storage, f"{root}/d/same.md")
        missing = [i for i in served if f"LINE{i % probe01.LINES:02d} s{i}" not in final]
        if missing:
            broken.append(f"served edits lost: {missing}")
    if case == "overwrite-same" and served:
        final = await body_of(storage, f"{root}/d/same.md")
        if final not in {probe01.body(f"s{i}") for i in range(n)}:
            broken.append("final body is none of the bodies sent")
    return refused, retries, max((r["attempts"] for r in probe01.CALLS), default=0), broken


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("variant", choices=("today", "rc", "nobump", "rc-redrive"))
    parser.add_argument("sizes", nargs="*", type=int, default=[8, 32])
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--cases", default=",".join(CASES))
    parser.add_argument("--retries", type=int, default=4)
    args = parser.parse_args()
    if args.variant == "rc":
        backend_module.op_execution_options = _read_committed_writes  # ty: ignore[invalid-assignment]
    if args.variant == "nobump":
        WritePlan.derive_bumps = lambda self: {}  # ty: ignore[invalid-assignment]
    schema = f"probe_cand_{uuid.uuid4().hex[:8]}"
    admin = create_async_engine(probe01.PG_URL)
    async with admin.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    pool = max(args.sizes)
    storage = PostgresStorage(
        url=probe01.PG_URL, schema=schema, engine_arguments={"pool_size": pool, "max_overflow": 0}
    )
    if args.variant == "rc-redrive":
        storage._host._profile = replace(storage._host._profile, op_isolation="READ COMMITTED", guard_miss="redrive")
    storage._host._retry_attempts = args.retries
    try:
        for case in args.cases.split(","):
            for n in args.sizes:
                refused = retries = top = 0
                broken: list[str] = []
                for _ in range(args.rounds):
                    r, t, m, b = await burst(storage, schema, case, n, args.variant)
                    refused, retries, top, broken = refused + r, retries + t, max(top, m), broken + b
                print(
                    f"{args.variant:7} {case:18} N={n:<3} calls={n * args.rounds:<4} refused={refused} "
                    f"retries={retries} max_attempts={top}"
                )
                for line in dict.fromkeys(broken):
                    print(f"{'':10}{line if line.startswith('refusal') else 'INVARIANT ' + line}")
                sys.stdout.flush()
    finally:
        await storage.close()
        async with admin.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


if __name__ == "__main__":
    asyncio.run(main())
