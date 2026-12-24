"""The built change against its parent: one script, run once on each tree, over one store of the repository's files.

Run as ``built.py <label> [index|ordinary|worst|merge ...]`` with ``CHUNKS_DIR`` naming a scratch directory.
"""
import functools; print = functools.partial(print, flush=True)
import asyncio, json, os, sys
from pathlib import Path as Disk

from common import *
from tests.ranking.corpora import vfs_native
from tests.ranking.driver import load_corpus
from tests.ranking.merge import halves
from tests.ranking.metrics import evaluate
from tests.support.base_doubles import NO_TOOLS
from vfs.base import AsyncVirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.mcp import reply as reply_module
from vfs.storage.backends.database import DatabaseStorage

WORK = Disk(os.environ["CHUNKS_DIR"])
TWO_MIB = 2 * 1024 * 1024
FITS = [0]
_real_fit = reply_module.fit_result


def _counted_fit(*args, **kwargs):
    FITS[0] += 1
    return _real_fit(*args, **kwargs)


reply_module.fit_result = _counted_fit


def store(name, embedder=None):
    return DatabaseStorage(url=f"sqlite+aiosqlite:///{WORK}/{name}.sqlite", embedder=embedder)


def reply_facts(answer) -> dict:
    """What the reply of one answer kept: files, regions, and how many fits it took."""
    FITS[0] = 0
    structure = to_call_tool_result(answer, revision=REVISION).structured_content
    return {
        "files": len(answer.rows),
        "regions": sum(len(row.regions) for row in answer.rows),
        "over3": sum(len(row.regions) > 3 for row in answer.rows),
        "kept_files": len(structure["rows"]),
        "kept_regions": sum(len(row["regions"]) for row in structure["rows"]),
        "fits": FITS[0],
    }


async def index() -> None:
    storage = store("repo", HashEmbeddingProvider(64))
    items = entries(repo_files())
    for at in range(0, len(items), 1000):
        done = await storage.write(entries=items[at : at + 1000], parents=True)
        assert done.success, done.errors[:3]
    built = await storage.rebuild()
    assert built.success, built.errors
    print("indexed", len(items), "files")
    await storage.close()


async def ordinary(limits=(10, 20, 50)) -> dict:
    out = {}
    for name, embedder in (("lexical", None), ("both", HashEmbeddingProvider(64))):
        storage = store("repo", embedder)
        meter = Meter(storage)
        for limit in limits:
            facts, read, order = [], [], {}
            for qid, query in queries().items():
                meter.reset()
                answer = await storage.search(query=query, limit=limit)
                assert answer.success, answer.errors
                facts.append(reply_facts(answer))
                read.append(meter.fetched)
                order[qid] = [(str(row.path), row.score) for row in answer.rows]
            out[f"{name}-{limit}"] = order
            regions = [f["regions"] for f in facts]
            print(
                f"{name} limit {limit}: regions an answer median {pct(regions, .5)} p90 {pct(regions, .9)} max {max(regions)};"
                f" files over 3 regions {sum(f['over3'] for f in facts)} of {sum(f['files'] for f in facts)};"
                f" files lost from replies {sum(f['files'] - f['kept_files'] for f in facts)};"
                f" replies that lost a file {sum(f['kept_files'] < f['files'] for f in facts)};"
                f" replies with fewer regions {sum(f['kept_regions'] < f['regions'] for f in facts)};"
                f" regions kept {sum(f['kept_regions'] for f in facts)} of {sum(regions)};"
                f" fits max {max(f['fits'] for f in facts)}; chunk texts read mean {sum(read) / len(read):.1f} max {max(read)}"
            )
        await storage.close()
    return out


def body(seed: int, size: int, width: int) -> str:
    """Paragraphs of about *width* characters, each holding the word, *size* bytes in all."""
    parts, used, i = [], 0, 0
    while True:
        line = f"lantern entry {seed}-{i} " + " ".join(f"w{(seed * 7919 + i * 31 + k) % 997}" for k in range(width // 5))
        para = line[: width - 2] + "\n\n"
        if used + len(para) > size:
            return "".join(parts)
        parts.append(para)
        used += len(para)
        i += 1


async def worst() -> None:
    files = {"/big.md": body(1, TWO_MIB - 100, 2000)}
    files |= {f"/small{i}.md": f"a lantern in note {i} beside other words\n" for i in range(9)}
    for name, embedder in (("lexical", None), ("both", HashEmbeddingProvider(64))):
        for old in WORK.glob("worst.sqlite*"):
            old.unlink()
        storage = store("worst", embedder)
        assert (await storage.write(entries=entries(files), parents=True)).success
        assert (await storage.rebuild()).success
        meter = Meter(storage)
        await storage.search(query="lantern", limit=10)
        meter.reset()
        answer = await storage.search(query="lantern", limit=10)
        big = max(len(row.regions) for row in answer.rows)
        print(f"worst {name}: {reply_facts(answer)} big file {big}, chunk rows read {meter.fetched}, statements {len(meter.sql)}")
        await storage.close()


async def merge() -> None:
    corpus = vfs_native()
    for name, embedder in (("lexical", None), ("both", HashEmbeddingProvider(64))):
        fs, stores, doc_of = AsyncVirtualFileSystem(), [], {}
        for mount, half in zip(("/a", "/b"), halves(corpus)):
            for old in WORK.glob(f"merge{mount[1:]}.sqlite*"):
                old.unlink()
            storage = store(f"merge{mount[1:]}", embedder)
            await load_corpus(storage, half)
            stores.append(storage)
            await fs.add_mount(storage, mount)
            doc_of |= {mount + path: doc for path, doc in half.doc_of.items()}
        run, regions, unsorted_hits = {}, [], 0
        for qid, query in corpus.queries.items():
            answer = await fs.search(query, limit=10, globs_not=NO_TOOLS)
            run[qid] = {doc_of[str(row.path)]: 1 / (at + 1) for at, row in enumerate(answer.rows)}
            regions.append(sum(len(row.regions) for row in answer.rows))
            for row in answer.rows:
                scores = [region.score for region in row.regions]
                unsorted_hits += scores != sorted(scores, reverse=True)
        print(
            f"merge {name}: nDCG@10 {evaluate(corpus.qrels, run)['ndcg@10']:.4f}; regions max {max(regions)};"
            f" hits not best first {unsorted_hits}"
        )
        for storage in stores:
            await storage.close()


async def main() -> None:
    label, *stages = sys.argv[1:]
    for stage in stages or ("ordinary", "worst", "merge"):
        out = await {"index": index, "ordinary": ordinary, "worst": worst, "merge": merge}[stage]()
        if out is not None:
            (WORK / f"order-{label}.json").write_text(json.dumps(out))


asyncio.run(main())
