"""Rendering time by size, then the caller's table: when each verb first finds what a write stored.

    uv run python s5_binaries_and_table.py render
    uv run python s5_binaries_and_table.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial

import kit
from common import body_of
from corpus import document
from s4_prototype import LEG, id_of, opened
import samples
from samples import deck, pdf, sheet, word
from settler import Settler

from vfs import AsyncVirtualFileSystem, Entry
from vfs.models.media import sniff_mime
from vfs.paths import Path
from vfs.rendering import RendererRegistry, RenderLimits, RenderSource


def render_one(data: bytes, mime: str, name: str):
    began = time.process_time()
    made = RendererRegistry.bundled().render(RenderSource(data, mime, name), RenderLimits())
    return made.status, len(made.text or ""), time.process_time() - began


async def gap_beside(pool, call) -> tuple[object, float, float]:
    """Run *call* on *pool* while the loop ticks each millisecond: its answer, its wall, the loop's worst stall."""
    worst, done, last = 0.0, False, time.perf_counter()

    async def tick() -> None:
        nonlocal worst, last
        while not done:
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            worst, last = max(worst, now - last), now

    beat, began = asyncio.create_task(tick()), time.perf_counter()
    answer = await asyncio.get_running_loop().run_in_executor(pool, call)
    wall, done = time.perf_counter() - began, True
    await beat
    return answer, wall, worst


async def render_grid() -> None:
    made = {f"pdf, {n} pages of text": ("a.pdf", pdf(n, words=True)) for n in (1, 5, 10, 20, 50, 100, 300)}
    made |= {f"pdf, {n} pages, 1 MB of pictures": ("a.pdf", pdf(n, words=True, image_bytes=1_000_000)) for n in (1, 10, 20, 50)}
    made |= {f"docx, {n // 1000} KB of text": ("a.docx", word(n)) for n in (10_000, 100_000, 1_000_000)}
    made |= {f"pptx, {n} slides": ("a.pptx", deck(n)) for n in (10, 50, 200)}
    made |= {f"xlsx, {n} rows": ("a.xlsx", sheet(n)) for n in (100, 1_000, 10_000)}
    out: dict = {"load": os.getloadavg()[0], "samples": {}}
    threads, processes = ThreadPoolExecutor(1), ProcessPoolExecutor(1)
    await gap_beside(processes, partial(render_one, made["pdf, 1 pages of text"][1], "application/pdf", "a.pdf"))
    for label, (name, data) in made.items():
        call = partial(render_one, data, sniff_mime(data[:16], ext=name.rsplit(".", 1)[-1]), name)
        (status, chars, cpu), wall, gap = min([await gap_beside(threads, call) for _ in range(3)], key=lambda r: r[1])
        _, apart, apart_gap = min([await gap_beside(processes, call) for _ in range(3)], key=lambda r: r[1])
        out["samples"][label] = {
            "bytes": len(data), "status": status, "characters": chars, "cpu_ms": round(cpu * 1e3, 1), "thread_wall_ms": round(wall * 1e3, 1),
            "loop_stall_ms, thread": round(gap * 1e3, 1), "process_wall_ms": round(apart * 1e3, 1), "loop_stall_ms, process": round(apart_gap * 1e3, 1),
        }  # fmt: skip
        print(label, out["samples"][label], flush=True)
    processes.shutdown()
    kit.save("s5_render", out)


# ---------------------------------------------------------------------------
# The caller's table
# ---------------------------------------------------------------------------


def lines_from(at: int):
    """The sample makers' lines, taken from another place for each file, so no vector is borrowed from an earlier one."""

    def lines(chars: int) -> list[str]:
        text = " ".join(body_of(chars, ".md", at=at).replace("\\", " ").replace("(", " ").replace(")", " ").split())
        return [f"{at} {text[i : i + 80]}" for i in range(0, len(text), 80)]

    return lines


def documents(case: str, i: int, engine: str) -> list[Entry]:
    samples._lines = lines_from(i)
    folder = f"/t/{case.split()[0]}{i}"
    if case.startswith("a"):
        return [Entry(path=Path(f"{folder}/note.txt"), content=f"zq{i}small\n" + body_of(4_050, ".md", at=i))]
    if case.startswith("b"):
        return [Entry(path=Path(f"{folder}/book.md"), content=f"zq{i}large\n" + body_of(100_000, ".md", at=i))]
    if case.startswith("c"):
        return [Entry(path=Path(f"{folder}/paper.pdf"), data=pdf(20, words=True, image_bytes=1_000_000))]
    texts = [Entry(path=Path(f"{folder}/{k}{document(k, 8)[0][-4:].lstrip('0123456789')}"), content=document(900 + 10 * i + k, 8)[1]) for k in range(10)]
    binary = [("pdf", pdf(2 + k, words=True)) for k in range(4)] + [("docx", word(20_000 + k)) for k in range(3)]
    binary += [("pptx", deck(10 + k)) for k in range(2)] + [("xlsx", sheet(200))]
    return texts + [Entry(path=Path(f"{folder}/b{k}.{ext}"), data=data) for k, (ext, data) in enumerate(binary)]


CASES = ("a 4 KB text", "b 100 KB Markdown", "c 1 MB PDF, 20 pages", "d twenty mixed documents")


async def table(engine: str) -> None:
    storage, fs, provider = await opened(engine, "middle")
    provider.quick_queries = True
    out: dict = {"engine": engine, "load": os.getloadavg()[0], "cells": {}, "answers": {}, "legs": {}}
    pool, stamps = ThreadPoolExecutor(2), {}

    async def vectors(ids):
        done = await kit.settle(storage, ids, timeout=10)
        if done.landed:
            stamps["vectors stored"] = time.perf_counter()
        return done

    words = Settler(vectors)

    async def both(ids):
        await kit.settle_binaries(storage, ids, pool)
        stamps["rendered text, chunks and words stored"] = time.perf_counter()
        words.note(ids)

    binaries = Settler(both, lanes=2, page=1)
    storage.on_pending = words.note
    count = 0
    for weather, seconds, reps in (("p50, 200 ms", 0.2, 20), ("p99, 2 s", 2.0, 8), ("outage", None, 5)):
        provider.mode = "hang" if seconds is None else "up"
        provider.mu, provider.sigma = kit.math.log(seconds or 1), 0.0
        for case in CASES:
            marks: dict[str, list[float]] = {}
            for rep in range(reps):
                count += 1
                stamps.clear()
                entries = documents(case, count, engine)
                paths = {str(e.path) for e in entries}
                folder = str(entries[0].path).rsplit("/", 1)[0]
                assert (await fs.mkdir(folder, parents=True)).success
                began = time.perf_counter()

                def mark(label: str, at: float | None = None, began=began, marks=marks) -> None:
                    marks.setdefault(label, []).append((at or time.perf_counter()) - began)

                answer = await fs.write(entries, parents=True)
                mark("the write returns")
                assert answer.success, answer.errors
                ids = {p: await id_of(storage, p) for p in paths}
                binaries.note([ids[str(e.path)] for e in entries if e.data is not None])
                named = {str(r.path) for r in await fs.glob("**/*", paths=[folder])} & {str(r.path) for r in await fs.ls(folder)}
                assert named >= paths
                mark("a glob and an ls that name every file have answered")
                found = await fs.grep("[a-z]", paths=[folder], output_mode="files", allow_scan=True)
                mark("the first grep has answered")
                marks.setdefault("files the first grep found", []).append(len({str(r.path) for r in found}) / 1e3)
                if rep == 0:
                    late = await fs.search("lease heartbeat", paths=[folder])
                    out["answers"][f"{case} | {weather}"] = {
                        "write": [e.model_dump(mode="json") for e in answer.errors],
                        "grep": [e.model_dump(mode="json") for e in found.errors],
                        "search": [e.model_dump(mode="json") for e in late.errors],
                    }  # fmt: skip
                while not binaries.idle or (seconds is not None and not words.idle):
                    await asyncio.sleep(0.002)
                for label, at in stamps.items():
                    mark(label, at)
                again = await fs.grep("[a-z]", paths=[folder], output_mode="files", allow_scan=True)
                assert {str(r.path) for r in again} >= paths
                if seconds is not None:
                    assert await kit.null_vectors(storage) == 0
                if rep == 0:
                    held: dict = {}
                    token = LEG.set(held)
                    await fs.search("a of and to is in", paths=[folder], limit=50)
                    LEG.reset(token)
                    out["legs"][f"{case} | {weather}"] = {k: len(set(ids.values()) & v) for k, v in held.items()} | {"files": len(ids)}
            out["cells"][f"{case} | {weather}"] = {
                k: {"n": len(v), "median_ms": round(sorted(v)[len(v) // 2] * 1e3, 1), "worst_ms": round(max(v) * 1e3, 1)} for k, v in marks.items()
            }  # fmt: skip
            print(case, weather, {k: (v["median_ms"], v["worst_ms"]) for k, v in out["cells"][f"{case} | {weather}"].items()}, flush=True)
            kit.save(f"s5_table_{engine}", out)
    await binaries.close()
    await words.close()
    await fs.close()
    await kit.drop(engine)


if __name__ == "__main__":
    asyncio.run(render_grid() if sys.argv[1] == "render" else table(sys.argv[1]))
