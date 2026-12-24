"""The world every probe in this directory measures: homes for a few hundred owners, a closed root, one caller.

Not a probe itself: the build and the measurement scripts import it. The layout is the
Drive-like design under study. ``/home/<owner>/p<k>/s<k>/f<k>.md`` for ``OWNERS`` owners, written by
the system actor through the public ``write`` verb in batches of ``BATCH`` entries; the root posture
is ``none``, so only grants and ownership admit. The caller ``ben`` owns ``/home/ben`` (a
``read_write`` grant on it, and ``BEN_FILES`` files he wrote himself) and holds N grants, each at
``read`` on exactly one file in someone else's home. The shared files are the first N of one fixed
shuffle of every corpus file, so each N's set holds every smaller N's set, spread over many owners
and directories.
"""

from __future__ import annotations

import os
import random
import statistics
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, DatabaseStorage, Entry, Principal

# A directory outside the repository for the SQLite files and the baselines; it must be set.
SCRATCH = os.environ["PROBE_SCRATCH"]
PG_BASE = os.environ.get("PROBE_PG_BASE", "postgresql+asyncpg://localhost")
SYSTEM = Authority.system()
BEN = Authority.of(Principal("ben"))
OWNERS = 300
PROJECTS = 10
SUBDIRS = 10
BATCH = 10_000
BEN_FILES = 50
SEED = 20261215
NEEDLE_EVERY = 997
WORDS = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec "
    "romeo sierra tango uniform victor whiskey xray yankee zulu ledger budget roadmap quarter design review "
    "invoice contract meeting minutes draft final summary report forecast audit policy release lantern"
).split()
CONTROL = ("BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE", "PRAGMA", "SET ", "SHOW ")


def files_per_dir(total: int) -> int:
    """Files in each leaf directory so the corpus holds about *total* files."""
    return max(1, total // (OWNERS * PROJECTS * SUBDIRS))


def corpus_paths(total: int) -> list[str]:
    """Every corpus file path, in write order."""
    per = files_per_dir(total)
    return [
        f"/home/u{o:03d}/p{p}/s{s}/f{f}.md"
        for o in range(OWNERS)
        for p in range(PROJECTS)
        for s in range(SUBDIRS)
        for f in range(per)
    ]


def body(index: int, path: str) -> str:
    """A short deterministic text body; one file in ``NEEDLE_EVERY`` carries the word ``needle``."""
    rng = random.Random(index)
    words = " ".join(rng.choice(WORDS) for _ in range(24))
    needle = " needle in the lantern" if index % NEEDLE_EVERY == 0 else ""
    return f"{path} {words}{needle}\n"


def shared_order(total: int) -> list[str]:
    """The fixed shuffle of corpus files whose first N are the files shared with ben."""
    paths = corpus_paths(total)
    random.Random(SEED).shuffle(paths)
    return paths


def sqlite_url(name: str) -> str:
    return f"sqlite+aiosqlite:///{SCRATCH}/{name}.sqlite"


def pg_url(name: str) -> str:
    return f"{PG_BASE}/{name}"


def open_fs(url: str, **kwargs: Any) -> tuple[AsyncVirtualFileSystem, DatabaseStorage]:
    """A kernel over a closed-root database storage at *url*, no call log."""
    storage = DatabaseStorage(url=url, posture="none", **kwargs)
    return AsyncVirtualFileSystem(storage=storage, log=False), storage


async def build(fs: AsyncVirtualFileSystem, total: int, *, log: Any = print) -> dict[str, float]:
    """Write the corpus and ben's home through the public verbs; seconds per phase."""
    timings: dict[str, float] = {}
    paths = corpus_paths(total)
    started = time.perf_counter()
    for start in range(0, len(paths), BATCH):
        chunk = paths[start : start + BATCH]
        entries = [Entry(path=p, content=body(start + i, p)) for i, p in enumerate(chunk)]
        answer = await fs.write(entries=entries, parents=True, authority=SYSTEM)
        assert answer.success, answer.errors[:3]
        if (start // BATCH) % 10 == 0:
            log(f"  wrote {start + len(chunk)} of {len(paths)} in {time.perf_counter() - started:.1f} s")
    timings["corpus write"] = time.perf_counter() - started
    started = time.perf_counter()
    assert (await fs.mkdir("/home/ben", authority=SYSTEM)).success
    assert (await fs.grant("/home/ben", "ben", "read_write", authority=SYSTEM)).success
    mine = [
        Entry(path=f"/home/ben/d{i % 5}/n{i}.md", content=f"ben note {i} needle lantern ledger") for i in range(BEN_FILES)
    ]
    answer = await fs.write(entries=mine, parents=True, authority=BEN)
    assert answer.success, answer.errors[:3]
    timings["ben home"] = time.perf_counter() - started
    return timings


@dataclass
class Counter:
    """Every statement an engine sends while armed: count, bind parameters, SQL text bytes."""

    statements: list[list[Any]] = field(default_factory=list)
    armed: bool = False

    def attach(self, storage: DatabaseStorage) -> None:
        @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
        def record(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            if not self.armed:
                return
            if executemany and isinstance(parameters, (list, tuple)):
                rows = list(parameters)
            else:
                rows = [parameters] if parameters is not None else []
            values = [v for row in rows for v in (row.values() if isinstance(row, dict) else row)]
            self.statements.append([statement, len(values), sum(_bytes(v) for v in values), parameters, 0.0])
            conn.info["probe_started"] = time.perf_counter()

        @event.listens_for(storage.engine.sync_engine, "after_cursor_execute")
        def finish(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
            started = conn.info.pop("probe_started", None)
            if self.armed and started is not None and self.statements:
                self.statements[-1][4] = time.perf_counter() - started

    def reset(self) -> None:
        self.statements.clear()

    def work(self) -> list[list[Any]]:
        return [s for s in self.statements if not s[0].lstrip().upper().startswith(CONTROL)]

    def heaviest(self, count: int = 3) -> list[tuple[float, int, int, str]]:
        """The *count* statements that took longest: ms, binds, bind bytes, the SQL's first 160 characters."""
        work = sorted(self.work(), key=lambda s: -s[4])[:count]
        return [(round(s[4] * 1000, 2), s[1], s[2], " ".join(s[0].split())[:160]) for s in work]

    def summary(self) -> dict[str, int]:
        work = self.work()
        return {
            "statements": len(work),
            "binds": sum(s[1] for s in work),
            "max_binds": max((s[1] for s in work), default=0),
            "bind_bytes": sum(s[2] for s in work),
            "sql_bytes": sum(len(s[0]) for s in work),
            "max_sql": max((len(s[0]) for s in work), default=0),
            "db_ms": round(sum(s[4] for s in work) * 1000, 2),
        }


def _bytes(value: Any) -> int:
    if isinstance(value, (str, bytes)):
        return len(value)
    if isinstance(value, (list, tuple)):
        return sum(_bytes(v) for v in value)
    return 8


def median_ms(samples: list[float]) -> float:
    return round(statistics.median(samples) * 1000, 2)
