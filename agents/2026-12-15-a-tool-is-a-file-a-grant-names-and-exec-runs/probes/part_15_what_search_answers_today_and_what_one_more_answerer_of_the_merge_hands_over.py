"""What ``search`` answers on ``dev`` near a tool's path, and what one more answerer of the merge hands over.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_15_what_search_answers_today_and_what_one_more_answerer_of_the_merge_hands_over.py

The first three sections drive the public API of ``dev`` as it is, on the default in-memory file system
with a second storage mounted at ``/data``. The last two are a sketch: three manuals held in memory are
ranked with the kernel's own tokenizer, BM25 terms, cosine kernel and fusion, and the answer is handed to
the kernel's own merge beside a storage's answer. The sketch is not the build. Nothing is asserted: the
output is the finding.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal
from vfs.embedding.provider import EmbeddingProvider
from vfs.models import SearchHit, SearchRegion
from vfs.models.lexical import idf, term_weight, tokenize
from vfs.models.vector import cosine_topk, pack_vector
from vfs.paths import Path
from vfs.rerank import BM25Rerank, merge_ranked
from vfs.results import Ranking
from vfs.storage.ranking import Convex, min_max, unit_cosine

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
MANUALS = {
    "/.vfs/bin/publish": "Publish a report to a target.\n\nArguments:\n  target  string  required\n  file  string  required\n",
    "/.vfs/bin/word_count": "Count the words of a text.\n\nArguments:\n  text  string  required\n",
    "/.vfs/mcp/maps/tools/geocode": "geocode\nruns on maps\n\nDescription:\n  Find a place by free text.\n",
}


def hits(result: Any) -> str:
    """One line for a ranking: its success, its failures, and each row's path and score."""
    failures = [(str(failure.kind), str(failure.path)) for failure in getattr(result, "failures", ())]
    rows = [(str(row.path), round(row.score, 4)) for row in getattr(result, "rows", ())]
    return f"success={result.success}, failures={failures}, rows={rows}"


def counted(storage: Any) -> list[str]:
    """Record the first word of every statement *storage* sends from now on."""
    seen: list[str] = []

    @event.listens_for(storage.engine.sync_engine, "before_cursor_execute")
    def _record(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement.split(None, 1)[0].upper())

    return seen


async def what_dev_answers(fs: AsyncVirtualFileSystem) -> None:
    print("## What `search` answers on `dev`\n")
    plain = await fs.search("publish a report", authority=SYSTEM)
    print(f"- search with no paths, as the system: {hits(plain)}")
    print(f"- its legs: {sorted(plain.legs or {})}; lexical_stats on the kernel's answer: {plain.lexical_stats}")
    for scope in ("/.vfs", "/.vfs/bin", "/.vfs/bin/publish", "/.vfs/mcp"):
        scoped = await fs.search("publish a report", paths=(scope,), authority=SYSTEM)
        print(f"- search scoped to {scope}: {hits(scoped)}")
    named = await fs.search("publish a report", authority=ANN)
    print(f"- search with no paths, as ann: {hits(named)}")
    merged_legs = (plain.legs or {}).get("merge")
    print(f"- the merge record of two mounts: {merged_legs}")


async def what_a_storage_keeps(fs: AsyncVirtualFileSystem) -> None:
    print("\n## What the root storage ranks by, and what one search costs it\n")
    root = fs.mounts()[0].storage
    embedder = root.embedder
    print(f"- the root storage's embedder: {type(embedder).__name__}, a provider: {isinstance(embedder, EmbeddingProvider)}")
    print(f"- its model_id and dimension: {embedder.model_id}, {embedder.dimension}")
    print(f"- its ranker: {root.ranker!r}" if hasattr(root, "ranker") else "- the storage has no public `ranker`")
    await fs.search("publish a report", authority=ANN)
    seen = counted(root)
    await fs.search("publish a report", authority=ANN)
    print(f"- statements of one warm search on the root storage, as ann: {len(seen)} ({' '.join(seen)})")
    direct = await root.search(query="publish a report", limit=10, authority=SYSTEM)
    print(f"- the storage's own answer carries lexical_stats: {direct.lexical_stats}")
    print(f"- and legs: {sorted(direct.legs or {})}")


async def the_kernels_own_functions() -> None:
    print("\n## The functions a ranker of manuals would call\n")
    print(f"- tokenize of a manual's first line: {tokenize('Count the words of a text.')}")
    print(f"- idf of a term in 1 of 3 documents: {round(idf(1, 3), 4)}; one posting's weight: {round(term_weight(1, 6, 6.0, idf(1, 3)), 4)}")
    print(f"- unit_cosine(1.0), unit_cosine(-1.0): {unit_cosine(1.0)}, {unit_cosine(-1.0)}")
    print(f"- min_max of two scores: {min_max({'a': 2.0, 'b': 6.0})}")
    print(f"- the default fusion: {Convex()!r}")


async def ranked(query: str, embedder: Any) -> Ranking:
    """The sketch: rank the manuals for *query* by words and by vectors, and fuse the two."""
    terms = list(dict.fromkeys(tokenize(query)))
    docs = {path: tokenize(text) for path, text in MANUALS.items()}
    n_docs = len(docs)
    avg_dl = sum(len(tokens) for tokens in docs.values()) / n_docs
    df = {term: sum(term in tokens for tokens in docs.values()) for term in terms}
    lexical = {
        path: sum(term_weight(tokens.count(term), len(tokens), avg_dl, idf(df[term], n_docs)) for term in terms if term in tokens)
        for path, tokens in docs.items()
    }
    lexical = {path: score for path, score in lexical.items() if score > 0.0}
    paths = list(MANUALS)
    embedded = await embedder.embed_documents([MANUALS[path] for path in paths])
    packed = b"".join(pack_vector(vector) for vector in embedded.vectors)
    nearest = cosine_topk(await embedder.embed_query(query), list(range(len(paths))), packed, len(paths))
    vector = {paths[index]: unit_cosine(score) for index, score in nearest}
    fused = Convex().fuse({"lexical": min_max(lexical), "vector": vector})
    order = sorted(fused, key=lambda path: (-fused[path], path))
    rows = [
        SearchHit(
            path=Path(path),
            kind="file",
            score=fused[path],
            regions=(SearchRegion(start=1, end=MANUALS[path].count("\n"), score=fused[path], content=MANUALS[path]),),
        )
        for path in order
    ]
    stats = {"n_docs": n_docs, "avg_dl": avg_dl, "terms": {term: {"df": df[term], "idf": idf(df[term], n_docs)} for term in terms}}
    print(f"- the words leg alone: {[(path, round(score, 4)) for path, score in sorted(lexical.items())]}")
    print(f"- the vector leg alone: {[(path, round(score, 4)) for path, score in sorted(vector.items())]}")
    print(f"- embedding three manuals cost {embedded.tokens} tokens by the provider's own count")
    return Ranking(ops=("search",), rows=tuple(rows), legs={"lexical": {"n_docs": n_docs}, "vector": {"k": len(paths)}}, lexical_stats=stats)


async def one_more_answerer(fs: AsyncVirtualFileSystem) -> None:
    print("\n## A sketch: three manuals ranked in memory, and handed to the kernel's merge\n")
    root = fs.mounts()[0].storage
    query = "publish a report"
    sketch = await ranked(query, root.embedder)
    print(f"- the sketch's own answer: {hits(sketch)}")
    stored = await root.search(query=query, limit=30, authority=SYSTEM)
    print(f"- the root storage's own answer: {hits(stored)}")
    try:
        merge = await merge_ranked(
            query, [(Path("/"), stored), (Path("/.vfs/bin"), sketch)], limit=10, depth=30, rerankers=(BM25Rerank(),)
        )
    except Exception as exc:  # noqa: BLE001 - the probe prints whatever the merge does with a row of no storage
        print(f"- the merge raised {type(exc).__name__}: {exc}")
        return
    print(f"- the merged rows: {[(str(row.path), round(row.score, 4)) for row in merge.rows]}")
    print(f"- the merge's records: {[(str(record.kind), record.detail) for record in merge.records]}")
    print(f"- the merge's legs: {sorted(merge.legs or {})}")
    print(f"- a manual's row carries a content_hash: {[row.content_hash for row in sketch.rows]}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    mounted = InMemoryStorage()
    try:
        await fs.add_mount(mounted, "/data", authority=SYSTEM)
        entries = [
            Entry(path=Path("/docs/publishing.md"), content="# Publishing\n\nHow to publish a report to staging.\n"),
            Entry(path=Path("/docs/notes.md"), content="# Notes\n\nNothing about reports here, only words.\n"),
            Entry(path=Path("/data/reports/q3.md"), content="# Q3 report\n\nThe report to publish this quarter.\n"),
        ]
        wrote = await fs.write(entries=entries, parents=True, authority=SYSTEM)
        print(f"wrote three files: success={wrote.success}\n")
        await what_dev_answers(fs)
        await what_a_storage_keeps(fs)
        await the_kernels_own_functions()
        await one_more_answerer(fs)
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
