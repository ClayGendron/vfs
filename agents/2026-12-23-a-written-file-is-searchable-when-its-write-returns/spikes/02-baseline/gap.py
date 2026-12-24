"""The freshness gap and today's write, refresh and rebuild costs, through the real public API.

    uv run python gap.py sqlite   <scratch dir>  [base files]
    uv run python gap.py postgres <scratch dir>  [base files]     # database spike_02 on localhost:15419

Writes ``gap-<engine>.json`` beside this file after every step.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import resource
import statistics
import sys
import time

from corpus import document
from meter import POOL, Meter
from sqlalchemy import event, func, select, text

from vfs import AsyncVirtualFileSystem, Entry, Path, PostgresStorage, SQLiteStorage
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.storage.backends.database import search as search_module

HERE = pathlib.Path(__file__).parent
URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_02"
# One base file of seed 0 is too rich in grams to index, so it stands dirty for good and every count is one higher.
LEVELS = (1, 10, 100, 500, 501, 2_500, 10_000, 24_999, 25_000)
SUFFIX = ""
if len(sys.argv) > 4:  # a short run that proves the script
    LEVELS, SUFFIX = (1, 10, 100), "-short"
PHRASE = "seventeen lanterns drifted under the copper bridge"
FIRST, LAST = "/aaa/first.md", "/zzz/last.md"
EDITED = document(3, seed=0)
LEGS: dict[str, dict] = {}


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def capture_legs() -> None:
    """Record which paths each leg of a search answered, off the module's own functions."""
    overlay, vector = search_module._overlay, search_module._vector_leg

    async def seen_overlay(session, tables, profile, budget, executor, admitted, terms, stats, deadline):
        hits, completed = await overlay(
            session, tables, profile, budget, executor, admitted, terms, stats, deadline
        )
        LEGS["overlay"] = {"paths": {m["path"] for m in admitted if m["entry_id"] in hits}, "admitted": len(admitted)}
        return hits, completed

    async def seen_vector(*args, **kwargs):
        hits, rows, completed = await vector(*args, **kwargs)
        LEGS["vector"] = {"paths": {rows[eid]["path"] for eid in hits}}
        return hits, rows, completed

    search_module._overlay, search_module._vector_leg = seen_overlay, seen_vector


def entries_of(start: int, count: int, seed: int) -> list[Entry]:
    return [Entry(path=Path(p), content=t) for p, t in (document(i, seed) for i in range(start, start + count))]


def edited_of(entries: list[Entry], r: int) -> list[Entry]:
    """Each file with one line put in its middle, as an agent's edit leaves it."""
    changed = []
    for entry in entries:
        lines = entry.content.splitlines(keepends=True)
        lines.insert(len(lines) // 2, f"An edit {r} put this line here, and nothing else changed.\n")
        changed.append(Entry(path=entry.path, content="".join(lines)))
    return changed


def probe(path: str, word: str, i: int) -> Entry:
    body = document(i, seed=9)[1]
    return Entry(path=Path(path), content=f"{body}\nThe {word} heron: {PHRASE} at dawn.\n")


def records(result) -> list[str]:
    return [f"{e.severity}/{e.kind}: {e.message} {e.data or ''}".strip() for e in result.errors]


class Study:
    def __init__(self, engine: str, scratch: str, base: int) -> None:
        self.engine, self.base = engine, base
        self.path = f"{scratch}/gap.db" if engine == "sqlite" else None
        self.out: dict = {"engine": engine, "base_files": base, "writes": [], "refreshes": [], "levels": []}

    def storage(self, **kwargs):
        kwargs = {"embedder": HashEmbeddingProvider(), **kwargs}
        args = {"pool_size": POOL, "max_overflow": 0}
        if self.engine == "sqlite":
            return SQLiteStorage(path=self.path, engine_arguments=args, **kwargs)
        return PostgresStorage(url=URL, engine_arguments=args, **kwargs)

    def save(self) -> None:
        (HERE / f"gap-{self.engine}{SUFFIX}.json").write_text(json.dumps(self.out, indent=1, default=str))

    async def dirty_count(self) -> int:
        entry = self.store._host.tables.entry
        stmt = select(func.count()).where(~entry.c.encoded, entry.c.deleted_at.is_(None), entry.c.kind == "file")
        async with self.store.engine.connect() as conn:
            return (await conn.execute(stmt)).scalar_one()

    # -- costs --------------------------------------------------------------

    async def write(self, entries: list[Entry], label: str, *, log_sql: bool = False) -> dict:
        size = sum(len(e.content.encode()) for e in entries)
        async with self.meter.call() as cost:
            result = await self.store.write(entries=entries, parents=True)
        assert result.success, records(result)
        row = {"label": label, "files": len(entries), "body_bytes": size, **cost.report(log=log_sql)}
        self.out["writes"].append(row)
        return row

    async def write_series(self, label: str, size: int, reps: int, start: int, seed: int) -> None:
        rows = []
        for r in range(reps):
            entries = entries_of(start + r * size, size, seed)
            entries = edited_of(entries, r) if label == "edit" else entries
            rows.append(await self.write(entries, label, log_sql=r == reps - 1 and size <= 10))
        middle = {k: statistics.median(r[k] for r in rows) for k in ("statements", "rows_written", "seconds")}
        wal = statistics.median(r["wal"]["wal_bytes"] for r in rows)
        log(f"write {label} x{size}: {middle} wal/file={wal / size:.0f} body/file={rows[-1]['body_bytes'] / size:.0f}")
        self.save()

    async def maintenance(self, verb: str, label: str) -> None:
        dirty = await self.dirty_count()
        async with self.meter.call() as cost:
            result = await getattr(self.store, verb)()
        assert result.success, records(result)
        row = {
            "verb": verb, "label": label, "dirty": dirty, **cost.report(),
            "records": records(result), "embedding": str(result.embedding),
            "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
        }  # fmt: skip
        self.out["refreshes"].append(row)
        log(f"{verb} [{label}] dirty={dirty} {row['seconds']:.2f}s stmts={row['statements']} "
            f"rows={row['rows_written']} wal={row['wal']} phases={row.get('phases')}")  # fmt: skip
        self.save()

    # -- the probes ---------------------------------------------------------

    async def ask(self, kernel, verb: str, query: str, wanted: str, **kwargs) -> dict:
        LEGS.clear()
        async with self.meter.call(wal=False) as cost:
            result = await getattr(kernel, verb)(query, **kwargs)
        paths = [str(row.path) for row in result]
        deep, legs = None, dict(LEGS)
        if verb == "search" and wanted and wanted not in paths:  # where it sits past the ten asked for
            further = [str(row.path) for row in await kernel.search(query, limit=1_000)]
            deep = further.index(wanted) + 1 if wanted in further else None
        return {
            "verb": verb, "query": query[:80], "wanted": wanted, "success": result.success,
            "found": wanted in paths, "rank": paths.index(wanted) + 1 if wanted in paths else None,
            "rank_in_1000": deep, "answers": len(paths), "records": records(result), "statements": cost.statements,
            "rows_read": cost.rows_read, "text_bytes_read": cost.bytes_read, "seconds": round(cost.seconds, 4),
            "in_overlay_leg": wanted in legs["overlay"]["paths"] if "overlay" in legs else None,
            "overlay_admitted": legs.get("overlay", {}).get("admitted"),
            "in_vector_leg": wanted in legs["vector"]["paths"] if "vector" in legs else None,
            "leg": "lexical only" if kernel is self.lexical else "both",
        }  # fmt: skip

    async def timed(self, verb: str, query: str, reps: int, **kwargs) -> float:
        spent = []
        for _ in range(reps):
            began = time.perf_counter()
            result = await getattr(self.patient, verb)(query, **kwargs)
            assert result.success
            spent.append(time.perf_counter() - began)
        return round(statistics.median(spent), 4)

    async def level(self, label: str, probes: dict[str, tuple[str, str]]) -> None:
        """*probes* maps a name to ``(path, unique word)``; each is asked for by word, phrase and its own passage."""
        dirty = await self.dirty_count()
        row: dict = {"label": label, "dirty": dirty, "probes": {}, "cost": {}}
        for name, (path, word) in probes.items():
            body = (await self.kernel.read(path)).one().content
            passage = "\n".join(body.splitlines()[1:12])[:1200]
            row["probes"][name] = [
                await self.ask(self.kernel, "grep", word, path, output_mode="files"),
                await self.ask(self.kernel, "grep", f"{word} heron: {PHRASE}", path, output_mode="files"),
                await self.ask(self.kernel, "search", word, path),
                await self.ask(self.kernel, "search", PHRASE, path),
                await self.ask(self.kernel, "search", passage, path),
                await self.ask(self.lexical, "search", word, path),
                await self.ask(self.lexical, "search", PHRASE, path),
                await self.ask(self.lexical, "search", passage, path),
            ]
        reps = 3 if dirty <= 2_500 else 1
        for name, verb, query, kwargs in (
            ("grep, absent word", "grep", "zqabsentword", {"output_mode": "files"}),
            ("grep, common word", "grep", "heartbeat", {"output_mode": "files"}),
            ("search, one absent word", "search", "zqabsentword", {}),
            ("search, two common words", "search", "lease heartbeat", {}),
        ):
            asked = await self.ask(self.patient, verb, query, "", **kwargs)
            kept = ("answers", "statements", "rows_read", "text_bytes_read", "records")
            row["cost"][name] = {k: asked[k] for k in kept} | {"seconds": await self.timed(verb, query, reps, **kwargs)}
        self.out["levels"].append(row)
        found = {n: [(a["verb"], a["leg"][:3], a["rank"], a["rank_in_1000"], a["in_overlay_leg"], a["in_vector_leg"]) for a in v]
                 for n, v in row["probes"].items()}  # fmt: skip
        log(f"level [{label}] dirty={dirty} {found}")
        for name, cost in row["cost"].items():
            log(f"   {name}: {cost}")
        self.save()

    # -- the run ------------------------------------------------------------

    async def run(self) -> None:
        capture_legs()
        self.store = self.storage()
        self.meter = Meter(self.store, self.path)
        self.kernel = AsyncVirtualFileSystem(storage=self.store)
        if self.engine == "postgres":
            assert (await self.store.install_extensions()).success
        touched = await self.store.first_touch()
        assert touched.success, records(touched)
        # A second storage over the same rows with a wall no run meets, so a cost is never a cut-off one.
        long = self.storage(grep_wall_seconds=600, search_wall_seconds=600)
        self.patient = AsyncVirtualFileSystem(storage=long)
        # A third with no embedder: its search is the lexical leg alone.
        plain = self.storage(embedder=None)
        self.lexical = AsyncVirtualFileSystem(storage=plain)
        event.listen(plain.engine.sync_engine, "after_cursor_execute", self.meter._after)
        event.listen(long.engine.sync_engine, "after_cursor_execute", self.meter._after)

        await self.write(entries_of(0, self.base, 0), "new, empty store")
        log(f"base written: {self.out['writes'][-1]}")
        await self.maintenance("rebuild", f"cold, {self.base} files")
        await self.analyze()
        await self.maintenance("refresh", "nothing dirty")
        edited = {"edited": (EDITED[0], EDITED[0].rsplit("/", 1)[1])}
        await self.level("clean", edited)

        await self.write_series("new", 1, 20, 0, 2)
        await self.write_series("edit", 1, 20, 100, 0)
        await self.write_series("new", 10, 10, 1_000, 2)
        await self.write_series("edit", 100, 3, 200, 0)
        await self.write_series("new", 100, 5, 2_000, 2)
        await self.write_series("new", 1_000, 2, 3_000, 2)
        await self.maintenance("refresh", "after the write series")
        at = 10_000
        for size in (1, 100, 1_250, 2_500):
            assert (await self.store.write(entries=entries_of(at, size, 2), parents=True)).success
            at += size
            await self.maintenance("refresh", f"{size} new files")
        await self.maintenance("rebuild", "folding five deltas, nothing dirty")
        await self.level("clean again", edited)

        have, probes = 0, {}
        for want in LEVELS:
            batch: list[Entry] = []
            if want == 1:
                batch.append(probe(LAST, "zqlastprobe", 1))
                probes["last path"] = (LAST, "zqlastprobe")
            if want == 10:
                batch.append(probe(FIRST, "zqfirstprobe", 2))
                probes["first path"] = (FIRST, "zqfirstprobe")
                changed = f"{EDITED[1]}\nThe zqeditprobe heron: {PHRASE} at dawn.\n"
                batch.append(Entry(path=Path(EDITED[0]), content=changed))
                probes["edited"] = (EDITED[0], "zqeditprobe")
            made = have + len(batch)
            batch += entries_of(20_000 + made, want - made, 1)
            if self.engine == "postgres" and want > 10_000:  # the last levels ask only for the cut-off; 1 KB bodies fit
                batch = [Entry(path=e.path, content=e.content[:1_024]) for e in batch]
            for start in range(0, len(batch), 1_000):
                assert (await self.store.write(entries=batch[start : start + 1_000], parents=True)).success
            have = want
            await self.level(f"{want} dirty", probes)
        await self.maintenance("refresh", f"{have} dirty")
        await self.level("after the refresh", probes)
        self.out["sizes"] = await self.sizes()
        log(str(self.out["sizes"]))
        self.save()
        await self.kernel.close()
        await self.patient.close()
        await self.lexical.close()

    async def analyze(self) -> None:
        if self.engine == "postgres":
            async with self.store.engine.connect() as conn:
                auto = await conn.execution_options(isolation_level="AUTOCOMMIT")
                await auto.execute(text("VACUUM ANALYZE"))

    async def sizes(self) -> dict:
        if self.engine == "sqlite":
            return {"file_mb": pathlib.Path(self.path).stat().st_size >> 20}
        async with self.store.engine.connect() as conn:
            stmt = "SELECT relname, pg_total_relation_size(relid) >> 10 FROM pg_stat_user_tables ORDER BY 2 DESC LIMIT 14"
            return {f"{name} kB": size for name, size in (await conn.execute(text(stmt))).all()}


if __name__ == "__main__":
    engine, scratch = sys.argv[1], sys.argv[2]
    base = int(sys.argv[3]) if len(sys.argv) > 3 else 10_000
    asyncio.run(Study(engine, scratch, base).run())
