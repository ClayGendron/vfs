"""Build the measured world on one engine: the corpus, ben's home, and the full index pass.

Run from the repository root, one engine at a time:

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/build_the_corpus.py sqlite many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/build_the_corpus.py postgres many_grants_1m 1000000
    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/build_the_corpus.py sqlite many_grants_vec_100k 100000 --embed

The SQLite file lands in the session scratch directory; the Postgres database is created on the
server at ``PROBE_PG_BASE`` (default the local server) and must not exist yet. Everything is written
through the public verbs (``write``, ``mkdir``, ``grant``) and indexed by ``rebuild``; no grant to ben
on another owner's file is made here, the measurement scripts add them. ``--embed`` configures the
hashing embedder so the vector leg of ``search`` has vectors. The script carries its own deadline.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import world

from vfs.embedding.hashing import HashEmbeddingProvider

DEADLINE_SECONDS = 3 * 3600


async def main(engine: str, name: str, total: int, embed: bool) -> None:
    if engine == "postgres":
        subprocess.run(["psql", "-h", "localhost", "-d", "postgres", "-c", f"CREATE DATABASE {name}"], check=True)
        subprocess.run(["psql", "-h", "localhost", "-d", name, "-c", "CREATE EXTENSION vector"], check=True)
        url = world.pg_url(name)
    else:
        url = world.sqlite_url(name)
    kwargs = {"embedder": HashEmbeddingProvider()} if embed else {}
    fs, storage = world.open_fs(url, **kwargs)
    try:
        print(f"# Build of {name} on {engine}, {total} files requested, embed={embed}\n")
        print(f"- files per leaf directory: {world.files_per_dir(total)}; corpus files: {len(world.corpus_paths(total))}")
        timings = await world.build(fs, total)
        started = time.perf_counter()
        rebuilt = await storage.rebuild()
        timings["rebuild"] = time.perf_counter() - started
        print(f"- rebuild success={rebuilt.success} errors={[str(e) for e in rebuilt.errors[:3]]}")
        if rebuilt.embedding is not None:
            print(f"- embedding report: {rebuilt.embedding}")
        for phase, seconds in timings.items():
            print(f"- {phase}: {seconds:.1f} s")
    finally:
        await fs.close()


if __name__ == "__main__":
    engine_arg, name_arg, total_arg = sys.argv[1], sys.argv[2], int(sys.argv[3])
    asyncio.run(asyncio.wait_for(main(engine_arg, name_arg, total_arg, "--embed" in sys.argv), DEADLINE_SECONDS))
