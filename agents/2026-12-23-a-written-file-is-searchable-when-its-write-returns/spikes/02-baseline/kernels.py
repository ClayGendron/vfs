"""CPU cost and derived-row sizes of indexing on the write path, on the real kernels.

    uv run python kernels.py            # writes kernels.json and distributions.json, about ten minutes

Wall is ``perf_counter_ns``; CPU is ``process_time_ns`` over every thread, so a kernel that spreads a
batch over the cores shows a CPU above its wall. A figure is the best of its repetitions, since the machine
is shared and every disturbance adds. The collector is off inside a timed call.
"""

from __future__ import annotations

import asyncio
import gc
import json
import pathlib
import statistics
import sys
import time
from collections import Counter
from types import SimpleNamespace

from corpus import corpus

from vfs.models.chunk import Chunk
from vfs.models.code_grams import folded_bytes
from vfs.models.lexical import lexical_builder, tokenize
from vfs.models.links import extract_links
from vfs.models.postings import encode_postings, postings_builder
from vfs.native import extension
from vfs.offload import call_offloaded, offload_pool
from vfs.paths import Path
from vfs.storage.backends.database.indexing import _assess_and_split, _indexable

HERE = pathlib.Path(__file__).parent
DRAIN_BYTES, DRAIN_ROWS = 1 << 20, 2000


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


# ---------------------------------------------------------------------------
# The kernels, each over a batch of (path, ext, text)
# ---------------------------------------------------------------------------


def split(files):
    return Chunk.split_batch([(path, text, ext) for path, ext, text in files])


def eligible(files):
    return [_indexable(text) for _, _, text in files]


def grams_built(files):
    """The compact form: one posting-set builder for the whole call, fed and drained."""
    builder = postings_builder()
    builder.add_raw_docs([(i, text) for i, (_, _, text) in enumerate(files, 1)])
    while builder.next_posting_rows(1, 1, DRAIN_BYTES) is not None:
        pass


def file_grams(text):
    """One file's distinct gram keys, sorted. No kernel answers this today: the fold is the engine's, the set is not."""
    data = folded_bytes(text)
    return sorted({int.from_bytes(data[i : i + 3]) for i in range(len(data) - 2)})


def tokens_only(files):
    return [tokenize(text) for _, _, text in files]


def terms_counted(files):
    return [Counter(tokenize(text)) for _, _, text in files]


def lexical_built(pieces):
    """The compact form: chunk texts fed to the lexical builder, fixed, and drained."""
    builder = lexical_builder()
    builder.add_docs([(i, text) for i, text in enumerate(pieces, 1)])
    builder.finish()
    while builder.next_df_rows(1, DRAIN_ROWS) is not None:
        pass
    while builder.next_block_rows(1, DRAIN_ROWS) is not None:
        pass


def chunk_terms(pieces):
    return [Counter(tokenize(text)) for text in pieces]


def links(files):
    return extract_links([text for _, ext, text in files if ext == "md"])


def chunk_pass(files):
    """The chunk pass's whole CPU stage as the pass itself calls it: eligibility, split, rows, links."""
    rows = [
        SimpleNamespace(
            entry_id=str(i), version=1, path=str(path), ext=ext, content=text, content_hash="h", chunk_source_hash=None,
            chunk_generation=None, link_source_hash=None, link_generation=None,
        )
        for i, (path, ext, text) in enumerate(files)
    ]  # fmt: skip
    return _assess_and_split(rows, "g", "l")


def timed(fn, arg, reps):
    walls, cpus = [], []
    gc.disable()
    try:
        for _ in range(reps):
            c0, t0 = time.process_time_ns(), time.perf_counter_ns()
            fn(arg)
            walls.append(time.perf_counter_ns() - t0)
            cpus.append(time.process_time_ns() - c0)
    finally:
        gc.enable()
    return min(walls) / 1000, min(cpus) / 1000


def quantiles(values):
    ordered = sorted(values)
    at = {f"p{q}": ordered[min(len(ordered) - 1, int(len(ordered) * q / 100))] for q in (10, 50, 90, 99)}
    return {k: round(v, 2) for k, v in {**at, "max": ordered[-1], "mean": sum(ordered) / len(ordered)}.items()}


# ---------------------------------------------------------------------------
# Timings
# ---------------------------------------------------------------------------

FILE_KERNELS = {
    "chunk split": split,
    "eligibility": eligible,
    "gram builder, fed and drained": grams_built,
    "tokenize": tokens_only,
    "tokenize and count": terms_counted,
    "links": links,
    "chunk pass stage": chunk_pass,
}
PIECE_KERNELS = {"chunk terms counted": chunk_terms, "lexical build": lexical_built}


def single_files(files, reps=5):
    """Each file timed alone, the best CPU of *reps* runs: percentiles over files, and a fixed-plus-per-KB fit."""
    out = {}
    sizes = [len(text.encode()) / 1024 for _, _, text in files]
    pieces = [[piece.content for piece in split([file])[0]] for file in files]
    for name, fn in {**FILE_KERNELS, **PIECE_KERNELS}.items():
        args = pieces if name in PIECE_KERNELS else [[file] for file in files]
        if fn is grams_built:  # 15 ms a call whatever the file: a sample is enough
            args = args[:200]
        rows = [timed(fn, arg, reps)[1] for arg in args] if name != "links" else [
            timed(fn, arg, reps)[1] for arg in args if arg[0][1] == "md"
        ]  # fmt: skip
        kb = sizes[: len(args)] if name != "links" else [s for s, (_, ext, _) in zip(sizes, files, strict=True) if ext == "md"]
        slope, fixed = statistics.linear_regression(kb, rows)
        near = [us for us, size in zip(rows, kb, strict=True) if 3 <= size <= 5]
        out[name] = {
            "us_per_file": quantiles(rows),
            "us_total_per_kb": round(sum(rows) / sum(kb), 2),
            "fit_fixed_us": round(fixed, 1),
            "fit_us_per_kb": round(slope, 2),
            "us_at_4kb": round(statistics.median(near), 1),
        }
        log(f"single {name}: {out[name]}")
    return out


def batches(files_all):
    out = {}
    for size, reps in ((10, 15), (100, 9), (1000, 3), (10_000, 1)):
        files = files_all[:size]
        kb = sum(len(text.encode()) for _, _, text in files) / 1024
        pieces = [piece.content for made in split(files) for piece in made]
        row = {"kb": round(kb, 1), "chunks": len(pieces)}
        for name, fn in {**FILE_KERNELS, **PIECE_KERNELS}.items():
            # The chunk pass feeds slices of 1 MiB; a whole batch in one call is the write path's own choice.
            wall, cpu = timed(fn, pieces if name in PIECE_KERNELS else files, reps)
            row[name] = {
                "wall_us_per_file": round(wall / size, 1),
                "cpu_us_per_file": round(cpu / size, 1),
                "cpu_us_per_kb": round(cpu / kb, 2),
            }
        out[size] = row
        log(f"batch {size}: {json.dumps(row)}")
    return out


async def overheads():
    """The price of a call that does nothing: into Rust, and through the pool."""
    empty = [(Path("/a.txt"), "txt", "abc")]
    tiny_md = [(Path("/a.md"), "md", "abc")]

    def loop(fn, n=20_000):
        t0 = time.perf_counter_ns()
        for _ in range(n):
            fn()
        return (time.perf_counter_ns() - t0) / n / 1000

    async def hops(n=5_000):
        pool, found = offload_pool(), []
        for _ in range(n):
            t0 = time.perf_counter_ns()
            await call_offloaded(pool, lambda: None)
            found.append((time.perf_counter_ns() - t0) / 1000)
        return quantiles(found)

    ext = extension()
    return {
        "python_call_us": round(loop(lambda: None), 3),
        "rust_gram_fold_3_bytes_us": round(loop(lambda: ext.gram_fold(b"abc")), 3),
        "rust_tokenize_3_chars_us": round(loop(lambda: ext.tokenize("abc")), 3),
        "gram_builder_new_us": round(loop(postings_builder, 200), 1),
        "lexical_builder_round_trip_us": round(loop(lambda: lexical_built(["abc"]), 2000), 3),
        "split_batch_one_tiny_file_us": round(loop(lambda: split(empty), 3000), 3),
        "split_batch_one_tiny_markdown_us": round(loop(lambda: split(tiny_md), 3000), 3),
        "offload_hop_us": await hops(),
    }


# ---------------------------------------------------------------------------
# Sizes
# ---------------------------------------------------------------------------


def varint(value):
    return max(1, (value.bit_length() + 6) // 7)


def term_blob(counts):
    """Bytes of one sorted term list: plain ``len, utf-8, tf`` and front-coded ``shared, rest-len, rest, tf``."""
    plain, front, before = 0, 0, b""
    for term, tf in sorted(counts.items()):
        raw = term.encode()
        shared = 0
        while shared < min(len(raw), len(before)) and raw[shared] == before[shared]:
            shared += 1
        plain += varint(len(raw)) + len(raw) + varint(tf)
        front += varint(shared) + varint(len(raw) - shared) + len(raw) - shared + varint(tf)
        before = raw
    return plain, front


def sizes(files):
    """What a write of each file would store: counts, logical bytes as loose rows, bytes as one blob a file."""
    held = {}

    def put(name, value):
        held.setdefault(name, []).append(value)

    for path, ext, text in files:
        grams = file_grams(text)
        made = split([(path, ext, text)])[0]
        per_chunk = [Counter(tokenize(piece.content)) for piece in made]
        whole = Counter(tokenize(text))
        raw = len(text.encode())
        put("file bytes", raw)
        put("distinct grams per file", len(grams))
        put("grams per KB", len(grams) / (raw / 1024))
        put("chunks per file", len(made))
        put("distinct terms per file", len(whole))
        put("tokens per file", sum(whole.values()))
        pairs = sum(len(counts) for counts in per_chunk)
        put("(term, chunk) pairs per file", pairs)
        for piece, counts in zip(made, per_chunk, strict=True):
            put("distinct terms per chunk", len(counts))
            put("tokens per chunk", sum(counts.values()))
            put("chunk bytes", len(piece.content.encode()))
        term_bytes = sum(len(term.encode()) for counts in per_chunk for term in counts)
        # Logical column bytes: gram_key int4 + entry id int8; term text + chunk id int8 + tf int4.
        put("gram rows, logical bytes", 12 * len(grams))
        put("gram blob, bytes", len(encode_postings(grams)))
        put("term rows, logical bytes", term_bytes + 12 * pairs)
        blobs = [term_blob(counts) for counts in per_chunk]
        put("term blob, plain bytes", sum(plain for plain, _ in blobs))
        put("term blob, front-coded bytes", sum(front for _, front in blobs))
        put("term blob of whole file, front-coded bytes", term_blob(whole)[1])
        put("chunk text bytes", sum(len(piece.content.encode()) for piece in made))
    return {name: {"n": len(values), **quantiles(values)} for name, values in held.items()}


def main():
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    files = [(Path(path), path.rsplit(".", 1)[1], text) for path, text in corpus(count)]
    log(f"{len(files)} files")
    for kernel in FILE_KERNELS.values():  # warm the grammars and the pools
        kernel(files[:200])
    found = sizes(files)
    (HERE / "distributions.json").write_text(json.dumps({"files": count, "seed": 0, "measures": found}, indent=1))
    log("sizes done")
    out = {"files": count, "overheads": asyncio.run(overheads())}
    log(json.dumps(out["overheads"]))
    out["single"] = single_files(files[:800])
    out["batches"] = batches(files)
    (HERE / "kernels.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
