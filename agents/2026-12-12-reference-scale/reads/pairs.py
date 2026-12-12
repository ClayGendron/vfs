"""Counterexamples at the storage seam. Compare complete answer objects, retaining mount identity."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import ExitStack, contextmanager
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from sqlalchemy import func, select
from stores import CALLER, GLOB, SYSTEM, TARGET, WORD, emit, grant, must, store, write

from vfs.models.postings import encode_postings
from vfs.paths import Path
from vfs.storage.backends.database import backend, grep, search

if TYPE_CHECKING:
    from collections.abc import Iterator

    from vfs.storage.backends.database import DatabaseStorage

HIDDEN = {f"/scope/a{k}.md": WORD for k in range(6)}
VISIBLE = {
    TARGET: WORD + " haystack",
    "/outside/b.md": WORD + " " + WORD,
    **{f"/scope/z{k}.md": "haystack" for k in range(3)},
}


@contextmanager
def observe(oracle: bool, narrow: bool, project_meta: bool = True) -> Iterator[dict[str, Any]]:
    """Measure the decisions actually taken. The oracle handles live text in these serial fixtures."""
    log = {}
    with ExitStack() as stack:
        if narrow:
            for module, key, value in (
                (grep, "SCAN_TIER_BUDGET", 2),
                (search, "SCOPE_ID_BUDGET", 4),
                (search, "FUSION_K", 1),
            ):
                stack.enter_context(patch.object(module, key, value))
        raw_allow = grep.allow_list_ids
        raw_ladder = grep._ladder_defers
        raw_chunks = search.chunk_ids_for
        native = grep.extension()

        class CandidateFilter:
            def candidate_ids(self, fed: Any, ids: list[int] | None, cap: int) -> tuple[list[int], int]:
                if oracle and ids is None:
                    ids = sorted(visible)
                return native.candidate_ids(fed, ids, cap)

        raw_grep, raw_search = backend.grep_rows, backend.search_rows
        visible = set()

        async def run(function: Any, args: tuple, kw: dict[str, Any]) -> Any:
            session, tables = args[:2]
            if oracle:
                view = kw["view"]
                e = tables.entry.c
                query = select(e.id, e.path, e.owner_id, e.everyone_level).where(
                    e.kind == "file", e.deleted_at.is_(None)
                )
                visible.clear()
                for stmt in view.narrow(query):
                    rows = (await session.execute(stmt)).mappings()
                    visible.update(m["id"] for m in rows if view.holds(m, view.need))
            return await function(*args, **kw)

        async def grep_wrapper(*args: Any, **kw: Any) -> Any:
            return await run(raw_grep, args, kw)

        async def search_wrapper(*args: Any, **kw: Any) -> Any:
            return await run(raw_search, args, kw)

        async def allow(*args: Any, **kw: Any) -> Any:
            ids = await raw_allow(*args, **kw)
            log["allow"] = None if ids is None else len(ids)
            if oracle and ids is not None:
                ids = sorted(visible.intersection(ids))
                log["projected"] = len(ids)
            return ids

        async def projected(*args: Any) -> dict:
            # Dense local ordinals remove gaps caused by rows outside this reader's view.
            eligible = sorted(visible)
            ordinal = {doc: n for n, doc in enumerate(eligible, 1)}
            by_gram = {}
            for (_, gram), blob in (await grep._posting_blobs(*args)).items():
                ids, count = native.candidate_ids([[blob]], eligible, len(eligible))
                if count:
                    old = by_gram.get(gram, grep.PostingMeta(0, 0))
                    size = len(encode_postings(ordinal[i] for i in ids))
                    by_gram[gram] = grep.PostingMeta(old.doc_count + count, old.byte_size + size)
            return by_gram

        if oracle and project_meta:
            stack.enter_context(patch.object(grep, "_posting_meta", projected))

        def ladder(*args: Any) -> bool:
            chosen, meta, _ = args
            log["priced_bytes"] = sum(meta[k].byte_size for group in chosen if group for k in group)
            log["deferred"] = raw_ladder(*args)
            return log["deferred"]

        async def chunks(*args: Any) -> list[int]:
            log["narrow"] = True
            return await raw_chunks(*args)

        for module, key, replacement in (
            (grep, "extension", lambda: CandidateFilter()),
            (backend, "grep_rows", grep_wrapper),
            (backend, "search_rows", search_wrapper),
            (grep, "allow_list_ids", allow),
            (search, "allow_list_ids", allow),
            (grep, "_ladder_defers", ladder),
            (search, "chunk_ids_for", chunks),
        ):
            stack.enter_context(patch.object(module, key, replacement))
        yield log


async def observe_world(storage: DatabaseStorage, narrow: bool, oracle: bool) -> dict:
    answers = {}
    with observe(oracle, narrow) as log:
        for op, word in (("grep", {"pattern": WORD}), ("search", {"query": WORD, "limit": 1})):
            for scope in (GLOB, ()):
                log.clear()
                result = await getattr(storage, op)(**word, globs=scope, authority=CALLER)
                assert result.success, result.errors
                answers[op + ("_scope" if scope else "")] = (
                    result.model_dump(),
                    {
                        **log,
                        "rows": [str(r.path) for r in result.rows],
                        "errors": [[e.kind.value, e.data] for e in result.errors],
                    },
                )
    return answers


async def run(engine: str) -> None:
    async with store(engine) as storage:
        await write(storage, HIDDEN)
        await write(storage, VISIBLE)
        for path in VISIBLE:
            await grant(storage, path)
        await must(storage.rebuild())
        worlds = {}
        counts = {}
        for world in ("indexed", "destroyed", "empty", "dirty"):
            if world == "destroyed":
                await must(storage.delete(paths=[Path(p) for p in HIDDEN], authority=SYSTEM))
                for path in HIDDEN:
                    await must(storage.destroy(path=Path("/.vfs/trash" + path), authority=SYSTEM))
                await must(storage.rebuild())
            if world == "empty":
                await write(storage, {"/unseen/cold.md": "haystack"})
                await must(storage.rebuild())
            if world == "dirty":
                await write(storage, HIDDEN)
            t = storage._host.tables
            async with storage._host.session_factory() as db:
                physical = await db.scalar(select(func.count()).select_from(t.chunks))
                indexed = await db.scalar(select(func.sum(t.lex_stats.c.n_docs)))
                counts[world] = [physical, indexed]
            for mode in ("default", "lowered", "oracle"):
                worlds[mode, world] = await observe_world(storage, mode != "default", mode == "oracle")
        for mode in ("default", "lowered", "oracle"):
            for op in worlds[mode, "empty"]:
                left = worlds[mode, "empty"][op][0]
                row = {"engine": engine, "mode": mode, "op": op}
                for world in ("empty", "indexed", "dirty", "destroyed"):
                    right, trace = worlds[mode, world][op]
                    diff = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
                    row[world] = dict(trace, changed=diff, chunks=counts[world])
                    if mode in ("oracle", "default"):
                        assert left == right, row
                emit(row)


async def price(engine: str) -> None:
    """A constant authorized scope, with extra hidden matches entirely outside it."""
    async with store(engine) as storage:
        await write(storage, {f"/scope/a{i}.md": "haystack" for i in range(6)})
        await write(storage, {TARGET: WORD})
        await grant(storage, "/scope")
        controls = {}
        for hidden in (0, 128):
            if hidden:
                await write(storage, {f"/outside/k{i}.md": WORD for i in range(hidden)})
            await must(storage.rebuild())
            for project in (False, True):
                with observe(True, True, project) as log:
                    answer = await must(storage.grep(pattern=WORD, globs=GLOB, authority=CALLER))
                    fields = answer.model_dump()
                    control = controls.setdefault(project, fields)
                    diff = sorted(k for k in fields if fields[k] != control[k])
                    assert log["allow"] == log["projected"] == 7
                    if project:
                        assert not diff
                    emit(
                        dict(
                            engine=engine,
                            mode="price",
                            hidden=hidden,
                            project_meta=project,
                            rows=[str(r.path) for r in answer.rows],
                            changed=diff,
                            **log,
                        )
                    )


async def all_pairs(engine: str) -> None:
    await run(engine)
    await price(engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["sqlite", "postgres"])
    asyncio.run(all_pairs(parser.parse_args().engine))
