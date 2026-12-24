"""What a refresh saves if a write stored the grams: extraction's share, in the real engine. Writes results/fold.json."""

from __future__ import annotations

import time
from typing import Any

from common import ms, save
from corpus import load
from shapes import Signature

from vfs.models.code_grams import distinct_gram_count, folded_bytes
from vfs.models.postings import postings_builder


def timed(work: Any, runs: int = 5) -> float:
    took = []
    for _ in range(runs):
        start = time.perf_counter()
        work()
        took.append(time.perf_counter() - start)
    return ms(sorted(took)[runs // 2])


def main() -> None:
    _names, bodies, grams = load()
    out: dict[str, Any] = {"empty_builder_ms": timed(postings_builder)}
    for size in (100, 1000, 2500):
        docs = list(enumerate(bodies[:size], 1))

        def build(docs: list = docs) -> None:
            builder = postings_builder()
            builder.add_raw_docs(docs)
            while builder.next_posting_rows(1, 1, 1 << 22) is not None:
                pass

        out[f"delta_from_bodies_{size}_ms"] = timed(build)
    sample = [b for b in bodies if 3072 <= len(b) < 5120][:500]
    out["extract_one_4KB_body_ms"] = round(
        timed(lambda: [distinct_gram_count(folded_bytes(b), 1 << 20) for b in sample]) / len(sample), 4
    )
    signature = Signature(None)
    out["signature_one_file_python_ms"] = round(timed(lambda: [signature.one(g) for g in grams[:1000]]) / 1000, 4)
    print(out)
    save("fold", out)


if __name__ == "__main__":
    main()
