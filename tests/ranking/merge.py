"""The cross-mount merge: the corpus split into mounts, the router's merge
as a run, and the two floors it must beat.

The floors are the router's former behaviour (one sort over every mount's
native scores) and interleaving by rank, held as the numbers recorded in
``baselines.json``; the real merge is the verb through a
:class:`AsyncVirtualFileSystem` holding one mount per half.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.ranking.corpora import Corpus
from tests.support.base_doubles import NO_TOOLS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from tests.ranking.driver import Run
    from vfs.base import AsyncVirtualFileSystem


def halves(corpus: Corpus) -> list[Corpus]:
    """The corpus split by top-level directory — one mount per half."""
    return [
        Corpus(f"{corpus.name}/{prefix}", docs, {d: corpus.paths[d] for d in docs}, corpus.queries, corpus.qrels)
        for prefix in ("docs", "context")
        if (docs := {d: t for d, t in corpus.docs.items() if d.startswith(prefix + "/")})
    ]


async def merged_search_run(vfs: AsyncVirtualFileSystem, corpus: Corpus, mounts: Sequence[str], k: int = 50) -> Run:
    """Every query through the router over *mounts*, rows mapped back to doc ids."""
    doc_of = corpus.doc_of
    run: Run = {}
    for qid, query in corpus.queries.items():
        run[qid] = {doc_of[path]: score for path, score in await merged_ranking(vfs, query, mounts, k)}
    return run


async def merged_ranking(
    vfs: AsyncVirtualFileSystem, query: str, mounts: Sequence[str], k: int
) -> list[tuple[str, float]]:
    """Top-``k`` entries as ``(mount-local path, score)`` through the router's merge, the tools left out."""
    result = await vfs.search(query, limit=k, globs_not=NO_TOOLS)
    assert result.success is True, result.errors
    return [(_unmounted(str(row.path), mounts), row.score) for row in result.rows]


def _unmounted(path: str, mounts: Sequence[str]) -> str:
    owners = [m for m in mounts if path.startswith(m + "/")]
    assert len(owners) == 1, (path, mounts)
    return path[len(owners[0]) :]
