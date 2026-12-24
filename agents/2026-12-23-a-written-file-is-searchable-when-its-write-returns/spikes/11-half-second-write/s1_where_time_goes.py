"""One write call through the public file system, timed by phase: today, and with the index rows inside its transaction.

    uv run python s1_where_time_goes.py sqlite|postgres [round-trip milliseconds] [name of a case to keep]

A round trip above zero puts a delaying proxy (``wire.py``) between vfs and Postgres. Calls run one at a time.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from collections import Counter, defaultdict
from functools import wraps

import kit
from common import body_of
from meter import Meter
from wire import delayed

from vfs import AsyncVirtualFileSystem, Entry
from vfs.paths import Path
from vfs.embedding import HashEmbeddingProvider
from vfs.storage.backends.database import backend, writes
from vfs.storage.backends.database.engine import EngineHost

PHASES: Counter[str] = Counter()
SIZES = {"4 KB": 4_096, "27 KB": 27_000, "100 KB": 100_000, "1 MB": 1_000_000, "2 MB": 2_000_000}
REPS = {"4 KB": int(os.environ.get("REPS", 400)), "27 KB": 250, "100 KB": 200, "1 MB": 40, "2 MB": 25}


def phase(module, name: str, label: str) -> None:
    inner = getattr(module, name)

    @wraps(inner)
    async def timed(*args, **kwargs):
        began = time.perf_counter()
        try:
            return await inner(*args, **kwargs)
        finally:
            PHASES[label] += time.perf_counter() - began

    setattr(module, name, timed)


for module, name, label in (
    (backend, "measured_entries", "hash the body"),
    (backend, "judge_write", "rights"),
    (backend, "judge_edit", "rights"),
    (writes, "_lock_live_path", "read the old row"),
    (writes, "_fetch_committed", "read the old row"),
    (writes, "stage_edits", "match the edit"),
    (writes, "verify_append_base", "verify the base"),
    (writes, "mint_versions", "history row"),
    (writes, "_replace_bodies", "body rows"),
    (writes, "_apply", "apply, all"),
    (backend, "commit", "commit"),
):
    phase(module, name, label)


phase(EngineHost, "detect_due", "planner check")
phase(backend.DatabaseStorage, "write", "storage call")
phase(backend.DatabaseStorage, "edit", "storage call")
_mutate = backend.DatabaseStorage._mutate


async def opened(self, op, fn, *args, **kwargs):
    """Time from the runner's start to the body's: the connection, BEGIN, and SQLite's wait for its one writer."""
    began, seen = time.perf_counter(), []

    async def body(session):
        if not seen:
            seen.append(PHASES.update({"open the transaction": time.perf_counter() - began}))
        return await fn(session)

    return await _mutate(self, op, body, *args, **kwargs)


backend.DatabaseStorage._mutate = opened


def rotated(base: list[str], k: int) -> str:
    at = (k * 37) % len(base)
    return "".join(base[at:] + base[:at])


async def main() -> None:
    engine = sys.argv[1]
    hop = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    only = sys.argv[3] if len(sys.argv) > 3 else None
    out: dict = {"engine": engine, "round_trip_ms": hop, "load_before": os.getloadavg(), "cases": {}}
    async with delayed(hop) as port:
        kit.PG = kit.PG.replace("15419", str(port))
        for arm in ("today", "index rows", "index rows, plain past 256 KB"):
            storage = await kit.storage_on(engine, embedder=HashEmbeddingProvider(dimension=256))
            storage.indexing, storage.bounded = arm != "today", arm.endswith("KB")
            fs, meter = AsyncVirtualFileSystem(storage=storage), Meter(storage)
            await fs.write(path="/w/seed.md", content="a seed\n", parents=True)
            for label, size in SIZES.items():
                if only and only != label or (arm.endswith("KB") and size < 1_000_000):
                    continue
                base = (body_of(min(size, 200_000), ".md") * (size // 200_000 + 1))[:size].splitlines(keepends=True)
                reps = REPS[label] if hop == 0 else max(15, REPS[label] // 8)
                texts = [f"<!-- body {i} -->\n" + rotated(base, i) for i in range(12)]
                await one_size(fs, storage, meter, out, arm, label, reps, texts)
            for files, reps in ((10, 60), (100, 25), *(((200, 20), (300, 15)) if only else ())):
                if only and only != str(files):
                    continue
                if not arm.endswith("KB"):
                    await batches(fs, storage, meter, out, arm, files, reps if hop == 0 else 10)
            await fs.close()
            kit.save(name(engine, hop), out)
    kit.PG = kit.PG.rsplit(":", 1)[0] + ":15419"
    await kit.drop(engine)
    out["load_after"] = os.getloadavg()
    kit.save(name(engine, hop), out)


def name(engine: str, hop: float) -> str:
    return f"s1_{engine}" + (f"_hop{hop:g}ms" if hop else "") + ("_" + sys.argv[3].replace(" ", "") if len(sys.argv) > 3 else "")


async def one_size(fs, storage, meter, out, arm, label, reps, texts) -> None:
    def fresh(i):
        return f"<!-- file {i} zq{i}marker -->\n" + texts[i % len(texts)] + f"\nthe tail zq{i}edit stands here\n"

    async def write(i):
        return await fs.write(path=f"/w/n{label[:-3]}-{i}.md", content=fresh(i))

    async def overwrite(i):
        return await fs.write(path=f"/w/n{label[:-3]}-{i}.md", content=fresh(i + 1_001))

    async def edit(i):
        return await fs.edit(path=f"/w/n{label[:-3]}-{i}.md", old=f"zq{i + 1_001}edit", new=f"zq{i}twice")

    async def append(i):
        return await fs.write(path=f"/w/n{label[:-3]}-{i}.md", content="One more line at the very end.\n" * 6, append=True)

    for verb, call in (("new", write), ("overwrite", overwrite), ("edit", edit), ("append", append)):
        await timed(storage, meter, out, f"{arm} | {verb} {label}", call, reps)


async def batches(fs, storage, meter, out, arm, files, reps) -> None:
    from corpus import document

    async def batch(i):
        made = (document(50_000 + files * 1_000 + i * files + k, seed=4) for k in range(files))
        entries = [Entry(path=Path(p), content=t) for p, t in made]
        return entries, i

    async def call(prepared):
        return await fs.write(prepared[0], parents=True)

    prepared = [await batch(i) for i in range(reps + 1)]
    await timed(storage, meter, out, f"{arm} | new x{files}", lambda i: call(prepared[i]), reps)


async def timed(storage, meter, out, key, call, reps) -> None:
    totals, phases = [], defaultdict(list)
    for i in range(reps):
        PHASES.clear()
        began = time.perf_counter()
        answer = await call(i)
        totals.append(time.perf_counter() - began)
        assert answer.success, answer.errors
        spent = PHASES + (storage.last.seconds if storage.indexing and storage.last else Counter())
        for name_, value in spent.items():
            phases[name_].append(value)
        phases["router, policy, call log"].append(totals[-1] - spent["storage call"] - spent["derive before"])
        inner = ("hash the body", "open the transaction", "rights", "read the old row", "match the edit", "verify the base",
                 "apply, all", "planner check", "commit")  # fmt: skip
        phases["rest of the storage call"].append(spent["storage call"] - sum(spent[k] for k in inner))
    async with meter.call(wal=False) as cost:  # one more call, on a file of its own, counted and not timed
        answer = await call(reps)
    assert answer.success, answer.errors
    rows = {k: cost.report()[k] for k in ("statements", "control_statements", "rows_written", "executemany_rows")}
    out["cases"][key] = {
        "total": kit.spread(totals),
        "phase_p50_ms": {k: round(sorted(v)[len(v) // 2] * 1e3, 2) for k, v in sorted(phases.items())},
        "counts": rows,
        "index_rows": dict(storage.last.rows) if storage.indexing and storage.last else {},
        "load": round(os.getloadavg()[0], 1),
    }
    print(key, out["cases"][key]["total"], out["cases"][key]["phase_p50_ms"], rows.get("statements"), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
