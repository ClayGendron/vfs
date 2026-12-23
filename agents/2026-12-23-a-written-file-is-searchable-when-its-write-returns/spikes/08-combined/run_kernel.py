"""What a compiled scan of the forward blobs costs, beside the Python stand-in the search runs used.

    uv run python run_kernel.py

Builds ``scan.rs`` with rustc into the scratch directory. The blobs are those of the tier's chunks, in memory; the
fetch is not in these figures. The kernel walks length-prefixed records (length, term, varint count), which is the form a
kernel would store; the Python search looks for a marked term in the text form. Both answers are checked equal.
"""

from __future__ import annotations

import ctypes
import json
import statistics
import subprocess
import time
from itertools import accumulate

from data import RESULTS, SCRATCH, load
from run_tier import query_sets
from shapes import chunk_postings, forward


def records(tfs: dict[str, int]) -> bytes:
    out = bytearray()
    for term, tf in sorted(tfs.items()):
        named = term.encode()
        out += bytes([len(named)]) + named
        while tf >= 128:
            out.append((tf & 127) | 128)
            tf >>= 7
        out.append(tf)
    return bytes(out)


def main() -> None:
    library = SCRATCH / "libscan.so"
    source = RESULTS.parent / "scan.rs"
    subprocess.run(["rustc", "-O", "--crate-type", "cdylib", "-o", library, source], check=True, timeout=120)
    kernel = ctypes.CDLL(str(library)).scan
    kernel.restype = ctypes.c_size_t
    files = load()
    kinds, _ = query_sets(files)
    out: dict = {}
    for tier in (100, 500, 1_000, 2_500, 10_000):
        pieces = [p for f in files[:tier] for p in f.pieces]
        rows = [(i, p.dl, forward(p.tfs)) for i, p in enumerate(pieces)]
        stored = [records(p.tfs) for p in pieces]
        here = out[str(tier)] = {"chunks": len(rows), "bytes": sum(map(len, stored))}
        for kind, queries in kinds.items():
            compiled, python = [], []
            for terms in queries:
                start = time.perf_counter()
                data = b"".join(stored)
                ends = (ctypes.c_uint64 * len(rows))(*accumulate(map(len, stored)))
                named = [t.encode() for t in terms]
                needle_ends = (ctypes.c_uint64 * len(terms))(*accumulate(map(len, named)))
                found = (ctypes.c_uint32 * (len(rows) * len(terms) * 3))()
                count = kernel(data, ends, ctypes.c_size_t(len(rows)), b"".join(named), needle_ends,
                               ctypes.c_size_t(len(terms)), found)  # fmt: skip
                compiled.append((time.perf_counter() - start) * 1e3)
                start = time.perf_counter()
                held = chunk_postings(rows, terms)
                python.append((time.perf_counter() - start) * 1e3)
                triples = found[: count * 3]
                got = sorted(zip(triples[::3], triples[1::3], triples[2::3], strict=True))
                assert got == sorted((i, chunk, tf) for i, ps in held.items() for chunk, tf, _dl in ps)
            here[kind] = {"compiled_ms": round(statistics.median(compiled), 2), "python_ms": round(statistics.median(python), 2)}
        print(tier, here, flush=True)
    (RESULTS / "kernel.json").write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
