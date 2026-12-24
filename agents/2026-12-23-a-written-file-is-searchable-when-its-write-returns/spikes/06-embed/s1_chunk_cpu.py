"""What chunking costs in CPU and bytes: the chunk pass's own half over the corpus and over fixed sizes."""

from __future__ import annotations

import time

from common import body_of, corpus, entries_of, save, summary

from vfs.models.chunk import Chunk
from vfs.paths import Path
from vfs.storage.backends.database import indexing
from vfs.storage.backends.database.links import extract_link_work
from types import SimpleNamespace


def rows_of(files):
    return [
        SimpleNamespace(
            entry_id=str(i), version=1, path=str(e.path), ext=e.ext, content=e.content, content_hash="n",
            chunk_source_hash=None, chunk_generation=None, link_source_hash=None, link_generation=None,
        )
        for i, e in enumerate(entries_of(files))
    ]  # fmt: skip


def timed(fn, times=1):
    """CPU seconds of the whole process, the engine's threads included: the machine was shared with other studies."""
    out = []
    for _ in range(times):
        began = time.process_time()
        fn()
        out.append(time.process_time() - began)
    return out


def both(fn):
    wall, cpu = time.perf_counter(), time.process_time()
    fn()
    return {"cpu_s": round(time.process_time() - cpu, 3), "wall_s": round(time.perf_counter() - wall, 3)}


files = list(corpus(2_000))
rows = rows_of(files)
indexing._assess_and_split(rows[:50], "g", "l")  # warm the grammars
work = indexing._assess_and_split(rows, "g", "l")
chars = sum(len(r.content) for r in rows)
chunk_chars = [len(c["content"]) for c in work.chunk_rows]
per_file: dict[str, int] = {}
for c in work.chunk_rows:
    per_file[c["entry_id"]] = per_file.get(c["entry_id"], 0) + 1
counts = sorted(per_file.values())
out = {
    "corpus": {
        "files": len(rows),
        "chars": chars,
        "chunks": len(work.chunk_rows),
        "chunks_per_file_mean": round(len(work.chunk_rows) / len(rows), 2),
        "chunks_per_file_p50_p90_p99": [counts[int(len(counts) * q)] for q in (0.5, 0.9, 0.99)],
        "chunk_chars_mean": round(sum(chunk_chars) / len(chunk_chars)),
        "chunk_text_over_body": round(sum(chunk_chars) / chars, 3),
        "ineligible": len(work.ineligible),
    },
    "batch_2000": {
        "assess_and_split": both(lambda: indexing._assess_and_split(rows, "g", "l")),
        "split_only": both(lambda: Chunk.split_batch([(Path(r.path), r.content, r.ext) for r in rows])),
        "eligibility_only": both(lambda: [indexing._indexable(r.content) for r in rows]),
        "links_only": both(lambda: extract_link_work(rows, "l")),
    },
    "one_file_each_of_1000": summary([t for r in rows[:1000] for t in timed(lambda: indexing._assess_and_split([r], "g", "l"))]),
    "one_file_split_only": summary(
        [t for r in rows[:1000] for t in timed(lambda: Chunk.split_batch([(Path(r.path), r.content, r.ext)]))]
    ),
    "fixed": {},
}
for ext in (".md", ".py", ".txt"):
    for size in (4096, 100 * 1024, 2 * 1024 * 1024):
        body = body_of(size, ".md" if ext == ".txt" else ext)
        (row,) = rows_of([(f"/x/f{ext}", body)])
        got = indexing._assess_and_split([row], "g", "l")
        reps = 2 if size > 1 << 20 else 20
        out["fixed"][f"{ext} {size}"] = {
            "chunks": len(got.chunk_rows),
            "eligible": bool(got.eligible),
            "all": summary(timed(lambda: indexing._assess_and_split([row], "g", "l"), reps)),
            "links_only": summary(timed(lambda: extract_link_work([row], "l"), reps)),
            "split_only": summary(timed(lambda: Chunk.split_batch([(Path(row.path), row.content, row.ext)]), reps)),
        }
save("s1_chunk_cpu", out)
