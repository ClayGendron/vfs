"""The added latency of one write by phase: render, chunk, derive grams and terms, rows, embed, land the vectors.

    uv run python s7_latency.py sqlite|postgres [batch]

Phases run in the recommended order: the file commits first (today's write, with chunk rows for a text body); a binary
is then rendered and its text and chunks land in a second transaction; vectors land last. The rows of the two fresh
text tiers are other studies' measure and are not in these figures.
"""

from __future__ import annotations

import asyncio
import sys
import time
from functools import partial

from common import ChunkOnWrite, body_of, corpus, entries_of, save, storage_on
from s4_embed_placement import DIMENSION, Remote, entry_ids, land
from samples import pdf
from sqlalchemy import select, update

from vfs.embedding import HashEmbeddingProvider
from vfs.models import Entry
from vfs.models.chunking import chunk_generation
from vfs.models.code_grams import distinct_gram_count, normalize_content
from vfs.models.lexical import lexical_builder
from vfs.models.postings import postings_builder
from vfs.native import extension
from vfs.offload import call_offloaded, offload_pool
from vfs.rendering import RendererRegistry, RenderLimits, RenderSource
from vfs.storage.backends.database.bulk import bulk_insert
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.embed import EmbedRow, token_batched
from vfs.storage.backends.database.render import Rendered, RenderReport, land_renderings


class Clock:
    """Wall and CPU milliseconds by phase, summed over a run's repeats."""

    def __init__(self) -> None:
        self.phases: dict[str, list[tuple[float, float]]] = {}

    async def of(self, name: str, awaitable):
        wall, cpu = time.perf_counter(), time.process_time()
        got = await awaitable
        self.phases.setdefault(name, []).append((time.perf_counter() - wall, time.process_time() - cpu))
        return got

    def report(self) -> dict:
        def mid(values):
            return round(sorted(values)[len(values) // 2] * 1e3, 1)

        return {name: {"wall_ms": mid([w for w, _ in t]), "cpu_ms": mid([c for _, c in t])} for name, t in self.phases.items()}


async def hop(work):
    return await call_offloaded(offload_pool(), work)


def derive(bodies: list[str], pieces: list[str]) -> None:
    """A body's fold and distinct-gram walk, then its chunks' terms. The postings builder is not used for one file:
    making one costs about 17 ms of CPU whatever it is fed."""
    if len(bodies) == 1:
        distinct_gram_count(extension().gram_fold(normalize_content(bodies[0])), 1 << 24)
    else:
        grams = postings_builder()
        grams.add_raw_docs(list(enumerate(bodies, 1)))
        while grams.next_batch(1 << 20) is not None:
            pass
    lexical_builder().add_docs(list(enumerate(pieces, 1)))


async def embedded(storage, items) -> int:
    """*items* embedded under the provider's caps, four requests at a time, as the embed step cuts them."""
    provider, gate, out = storage.embedder, asyncio.Semaphore(4), {}
    rows = [EmbedRow(i, h, text) for i, (_, h, text) in enumerate(items)]
    batches = list(token_batched(rows, provider))

    async def one(batch):
        async with gate:
            got = await provider.embed_documents([row.content for row in batch])
        out.update({row.id: vector for row, vector in zip(batch, got.vectors, strict=True)})

    await asyncio.gather(*(one(batch) for batch in batches))
    items[:] = [(*item[:2], out[i]) for i, item in enumerate(items)]
    return len(batches)


async def land_all(storage, items) -> None:
    for page in chunked(items, 4_096):
        await land(storage, page)


async def text_write(storage, guard, files, clock) -> dict:
    entries = entries_of(files)
    await clock.of("chunk", hop(partial(guard.prepare, entries)))
    rows = [(path, row) for path, held in guard.work.items() for row in held[1]]
    await clock.of("grams and terms", hop(partial(derive, [b for _, b in files], [r["content"] for _, r in rows])))
    answer = await clock.of("write with chunk rows", storage.write(entries=entries, parents=True))
    assert answer.success, answer.errors
    ids: dict[str, str] = {}
    for paths in chunked([path for path, _ in files], 1_000):
        ids |= await entry_ids(storage, list(paths))
    items = [(ids[path], row["content_hash"], row["content"]) for path, row in rows]
    requests = await clock.of("embed", embedded(storage, items))
    # On Postgres every vector is an HNSW insert, minutes for a whole batch, so a batch there lands one page only.
    landed = items[:4_096] if len(files) > 1 and storage._host.profile.name == "postgresql" else items
    await clock.of("land the vectors", land_all(storage, landed))
    return {"chunks": len(items), "requests": requests, "vectors_landed": len(landed)}


async def upload(storage, guard, path, data, clock) -> dict:
    tables, profile, budget = storage._host.tables, storage._host.profile, storage._host.membership_budget
    guard.work = {}
    entry = Entry.model_validate({"path": path, "data": data})
    answer = await clock.of("write of the bytes", storage.write(entries=[entry], parents=True))
    assert answer.success, answer.errors
    entry_id = (await entry_ids(storage, [path]))[path]
    registry = RendererRegistry.bundled()
    source = RenderSource(data, entry.mime_type, path)
    rendering = await clock.of("render", hop(partial(registry.render, source, RenderLimits())))
    text = Entry.model_validate({"path": path + ".txt", "content": rendering.text})
    await clock.of("chunk", hop(partial(guard.prepare, [text])))
    rows = [row | {"entry_id": entry_id} for row in guard.work[path + ".txt"][1]]
    eligible = guard.work[path + ".txt"][0]
    await clock.of("grams and terms", hop(partial(derive, [rendering.text], [r["content"] for r in rows])))
    row_hash = answer.rows[0].content_hash

    async def landing() -> None:
        async with storage._host.session_factory() as session:
            await session.connection(execution_options={"vfs_writer": True})
            item = Rendered(entry_id, row_hash or text.content_hash, registry.generation(entry.mime_type), rendering, False)
            report = RenderReport()
            await land_renderings(session, tables, profile, budget, [item], report)
            assert report.rendered == 1, "the guard missed"
            stamp = update(tables.entry).where(tables.entry.c.entry_id == entry_id)
            await session.execute(
                stamp.values(chunked=True, indexable=eligible, chunk_source_hash=row_hash, chunk_generation=chunk_generation())
            )
            await bulk_insert(session, tables.chunks, rows)
            await session.commit()

    await clock.of("text and chunk rows", landing())
    items = [(entry_id, row["content_hash"], row["content"]) for row in rows]
    requests = await clock.of("embed", embedded(storage, items))
    await clock.of("land the vectors", land_all(storage, items))
    return {"chunks": len(items), "requests": requests, "render_status": rendering.status, "bytes": len(data)}


async def main() -> None:
    engine, batch = sys.argv[1], sys.argv[2:] == ["batch"]
    base = body_of(100 * 1024, ".md")
    big = "\n".join(f"{n} {line}" for n, line in enumerate((base * 21).splitlines()))[: 2 * 1024 * 1024 - 64]
    out: dict = {}
    providers = [("hash", HashEmbeddingProvider(dimension=DIMENSION)), ("remote 200 ms", Remote(0.2))]
    if batch and engine == "postgres":
        providers = providers[1:]
    for name, provider in providers:
        async with storage_on(engine, embedder=provider) as storage:
            with ChunkOnWrite(storage, links=False) as guard:
                guard.prepare(entries_of([("/w/seed.md", "a seed\n")]))
                await storage.write(entries=entries_of([("/w/seed.md", "a seed\n")]), parents=True)
                if batch:
                    clock = Clock()
                    facts = await text_write(storage, guard, list(corpus(10_000, seed=9)), clock)
                    out[f"batch of 10,000, {name}"] = facts | clock.report()
                    print(name, out, flush=True)
                    continue
                texts = {"4 KB": (body_of(4096), 12), "100 KB": (base, 8), "2 MB": (big, 3)}
                for label, (body, repeats) in texts.items():
                    plain, clock = Clock(), Clock()
                    for i in range(repeats):
                        files = [(f"/w/{label[0]}{i}.md", f"<!-- {label} {i} -->\n{body}"[: 2 * 1024 * 1024])]
                        guard.__exit__()
                        same = entries_of([(f"/w/p{label[0]}{i}.md", files[0][1])])
                        await plain.of("today", storage.write(entries=same, parents=True))
                        guard.__enter__()
                        facts = await text_write(storage, guard, files, clock)
                    out[f"{label} text, {name}"] = facts | plain.report() | clock.report()
                for label, data in (
                    ("1 MB PDF, 20 pages with images", pdf(20, words=True, image_bytes=1 << 20)),
                    ("0.3 MB PDF, 100 pages of text", pdf(100, words=True)),
                ):
                    clock = Clock()
                    for i in range(3):
                        facts = await upload(storage, guard, f"/w/{len(data)}-{i}.pdf", data + b"%%%d" % i, clock)
                    out[f"{label}, {name}"] = facts | clock.report()
                guard.__exit__()
                if name == "hash":  # what an upload observes today, before any maintenance pass
                    data = pdf(2, words=True)
                    answer = await storage.write(entries=[Entry.model_validate({"path": "/w/today.pdf", "data": data})])
                    found = await storage.grep(pattern="zqnothing")
                    ranked = await storage.search(query="vfs")
                    out["an upload today"] = {
                        "write_errors": [e.message for e in answer.errors],
                        "grep_records": [(e.kind, str(e.severity), e.message, e.data) for e in found.errors],
                        "search_records": [(e.kind, str(e.severity), e.message, e.data) for e in ranked.errors],
                    }
                guard.__enter__()
    save(f"s7_latency_{engine}{'_batch' if batch else ''}", out)


if __name__ == "__main__":
    asyncio.run(main())
