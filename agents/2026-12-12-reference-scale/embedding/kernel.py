"""Provider-only page benchmark, measured separately from the database pipeline."""

from __future__ import annotations

import asyncio
import hashlib
import json
import struct
import sys
from pathlib import Path
from time import perf_counter, process_time
from typing import Any

from model2vec import StaticModel
from pipeline import Meter, notebook

from vfs.storage.backends.database.embed import EMBED_PAGE_ROWS, EmbedReport, EmbedRow, embed_page


def source_texts(files: int) -> list[str]:
    return [cell["source"] for n in range(files) for cell in json.loads(notebook(n, 1))["cells"]]


async def pages(meter: Meter, sources: list[str], concurrency: int) -> dict[str, Any]:
    report = EmbedReport()
    digest = hashlib.sha256()
    sem = asyncio.Semaphore(concurrency)
    wall = cpu = 0.0
    for start in range(0, len(sources), EMBED_PAGE_ROWS):
        page = [
            EmbedRow(start + i, hashlib.sha256(s.encode()).hexdigest(), s)
            for i, s in enumerate(sources[start : start + EMBED_PAGE_ROWS])
        ]
        known: dict[str, list[float]] = {}
        cpu0, t0 = process_time(), perf_counter()
        result = await embed_page(page, meter, known, report, sem)
        wall += perf_counter() - t0
        cpu += process_time() - cpu0
        assert len(result.vectors) == len(page) and not result.failure
        for _, vector in result.vectors:
            digest.update(struct.pack("<256f", *vector))
        size = sys.getsizeof(vector) + sum(map(sys.getsizeof, vector))
    assert report.embedded == len(sources) and report.cached == 0
    return {
        "concurrency": concurrency,
        "cpu_s": cpu,
        "wall_s": wall,
        "vectors_per_s": len(sources) / wall,
        "provider_requests": report.requests,
        "sha256": digest.hexdigest(),
        "float_list_bytes": size,
    }


async def main() -> None:
    model = StaticModel.from_pretrained(Path(sys.argv[1]))
    meter = Meter(model)
    texts = source_texts(2000)
    lengths = [len(ids) for i in range(0, len(texts), 1024) for ids in model.tokenize(texts[i : i + 1024])]
    assert max(lengths) < 512
    measured = [await pages(meter, texts, c) for c in [1, 4]]
    assert measured[0]["sha256"] == measured[1]["sha256"]
    prefix = "x " * 850
    pair = [prefix + suffix for suffix in ("warehouse", "insurance")]
    rows = [EmbedRow(i, hashlib.sha256(s.encode()).hexdigest(), s) for i, s in enumerate(pair)]
    report = EmbedReport()
    check = await embed_page(rows, meter, {}, report, asyncio.Semaphore(4))
    assert report.embedded == 2 and report.truncated == 0
    assert model.tokenize(pair)[0] != model.tokenize(pair)[1]
    assert check.vectors[0][1] == check.vectors[1][1]
    full = model.encode(pair, max_length=None)
    assert list(full[0]) != list(full[1])
    record = {
        "runs": measured,
        "chunks": len(texts),
        "tokens": sum(lengths),
        "max_tokens": max(lengths),
        "vfs_meter": sum(meter.estimate_tokens(s) for s in texts),
        "tail_pair": {
            "chars": list(map(len, pair)),
            "tokens": list(map(len, model.tokenize(pair))),
            "vfs_truncated": report.truncated,
            "equal": True,
            "equal_without_cut": False,
        },
    }
    sys.stdout.write(json.dumps(record, sort_keys=True) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
