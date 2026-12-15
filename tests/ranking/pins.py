"""The determinism pins: the ordered top-10 per golden query, identical on every engine.

``top10.json`` is recorded on sqlite (``VFS_RANKING_REPIN=1``) from the
lexical driver and asserted by every leg — memory, sqlite and the four
servers — through the driver, and through the ``search`` verb on a mount
with no embedder, which must reproduce the driver's order exactly.
``top10_hybrid.json`` is the same pin for the verb on a mount carrying
the hashing embedder: the vector leg's in-engine cosine, fused with the
lexical leg, must order identically on every engine. A backend whose
float sums drift past the rounding, whose fetch order changes the
engine's accumulation, or whose cosine disagrees with the referee's
fails here. ``top10_merge.json`` pins the router's cross-mount merge:
the corpus split in two, one mount per half, the union reranked under
the order law — recorded on two sqlite mounts and asserted on every
sqlite-plus-server mix.
"""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING, Final

from tests.ranking.corpora import VFS_NATIVE, vfs_native
from tests.ranking.driver import Loaded, entry_ranking, load_corpus, search_ranking
from tests.ranking.merge import halves, merged_ranking
from vfs.base import AsyncVirtualFileSystem

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

TOP10: Final = VFS_NATIVE / "top10.json"
TOP10_HYBRID: Final = VFS_NATIVE / "top10_hybrid.json"
TOP10_MERGE: Final = VFS_NATIVE / "top10_merge.json"
MERGE_MOUNTS: Final = ("/a", "/b")
REPIN_VAR: Final = "VFS_RANKING_REPIN"
WORKER_VAR: Final = "PYTEST_XDIST_WORKER"
HYBRID_PIN_MODEL: Final = "hash/blake2b-tokens-bigrams@64"
EXACT_VECTOR_SCAN: Final = {"connect_args": {"server_settings": {"enable_indexscan": "off"}}}
"""Postgres engine arguments that answer the vector leg by an exact scan.

pgvector's HNSW index orders rows only through an index scan, so with
index scans off the vector leg reads its rows exactly. The setting is the
whole connection's: every other statement on the pin's storage also runs
without plain index scans, which changes plans and no answer. The planner takes
the index once the store's statistics are gathered, by hand or by
autovacuum at any moment of a run, and an approximate index cannot hold an
exact ordered pin; the index's recall is pinned by a test of its own.
"""


def rewriting(var: str) -> bool:
    """Whether *var* asks to rewrite a recorded file; refused under xdist, where workers would race the write."""
    if not os.environ.get(var):
        return False
    if os.environ.get(WORKER_VAR):
        raise RuntimeError(f"{var} rewrites recorded files and needs one process: run pytest with -n 0")
    return True


async def ordered_top10(loaded: Loaded) -> dict[str, list[str]]:
    """Every golden query ranked to ten paths through the driver."""
    return {
        qid: [path for path, _ in await entry_ranking(loaded, query, 10)]
        for qid, query in loaded.corpus.queries.items()
    }


async def ordered_top10_via_search(loaded: Loaded) -> dict[str, list[str]]:
    """Every golden query ranked to ten paths through the ``search`` verb."""
    return {
        qid: [path for path, _ in await search_ranking(loaded, query, 10)]
        for qid, query in loaded.corpus.queries.items()
    }


async def assert_top10_pin(storage: DatabaseStorage, *, analyzed: bool = False) -> None:
    """The ordered top-10 of every golden query equals the recorded pin, through
    the driver (lexical) and through the verb (lexical, or hybrid on a mount with
    the hashing embedder). ``analyzed`` gathers the store's planner statistics by
    hand first: the pin must hold whether or not anyone has analyzed the store."""
    loaded = await load_corpus(storage, vfs_native())
    if analyzed:
        async with storage._host.engine.begin() as conn:
            await conn.exec_driver_sql("ANALYZE")
    actual = await ordered_top10(loaded)
    if rewriting(REPIN_VAR):
        TOP10.write_text(json.dumps(actual, indent=1) + "\n", encoding="utf-8")
    expected = json.loads(TOP10.read_text(encoding="utf-8"))
    assert actual == expected
    via_verb = await ordered_top10_via_search(loaded)
    if storage.embedder is None:
        assert via_verb == expected
        return
    assert storage.embedder.model_id == HYBRID_PIN_MODEL, "the hybrid pin is recorded on the 64-d hashing embedder"
    if rewriting(REPIN_VAR):
        TOP10_HYBRID.write_text(json.dumps(via_verb, indent=1) + "\n", encoding="utf-8")
    assert via_verb == json.loads(TOP10_HYBRID.read_text(encoding="utf-8"))


async def assert_merge_top10_pin(first: DatabaseStorage, second: DatabaseStorage) -> None:
    """The ordered top-10 of every golden query through the router over two
    mounts — one half of the corpus in *first*, the other in *second* — equals
    the recorded pin."""
    corpus = vfs_native()
    for storage, half in zip((first, second), halves(corpus), strict=True):
        await load_corpus(storage, half)
    vfs = AsyncVirtualFileSystem()
    try:
        for storage, mount in zip((first, second), MERGE_MOUNTS, strict=True):
            await vfs.add_mount(storage, mount, owned=False)
        actual = {
            qid: [path for path, _ in await merged_ranking(vfs, query, MERGE_MOUNTS, 10)]
            for qid, query in corpus.queries.items()
        }
    finally:
        await vfs.close()
    if rewriting(REPIN_VAR):
        TOP10_MERGE.write_text(json.dumps(actual, indent=1) + "\n", encoding="utf-8")
    assert actual == json.loads(TOP10_MERGE.read_text(encoding="utf-8"))
