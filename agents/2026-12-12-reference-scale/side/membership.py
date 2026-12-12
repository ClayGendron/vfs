"""Hold content fixed across four real maintenance boundaries. Never mutate a production table by SQL."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path as FilePath
from typing import Any

from sqlalchemy import func, select
from stores import CALLER, SYSTEM, emit, must, store, write

from vfs.paths import Path
from vfs.storage import ResolvedPair
from vfs.storage.backends.database import indexing, seams

WORD = "mariner"
PUBLIC, VAULT = "/public/box", "/vault/box"
SUFFIX = "/nested/leaf.txt"
TRASH = "/.vfs/trash"
ANCHOR_PAIR = ("quiet_deleted", "hidden_rewrite", "rebuilt_deleted")
SCOPES = {
    "live": (),
    "public": ("/public/**",),
    "vault": ("/vault/**",),
    "trash": (TRASH + "/**",),
    "mixed": ("/vault/**", TRASH + "/**"),
}

# Directory, everyone level, tombstone, encoded, indexed_epoch, published epochs, live lexical mappings.
# The retained file is a descendant, never the root claimed by a topology operation.
STATES = {
    "written": (PUBLIC, 2, False, False, None, [1], 0),
    "split": (PUBLIC, 2, False, False, None, [1], 0),
    "moved": (VAULT, 0, False, False, None, [1], 0),
    "move_published": (VAULT, 0, False, True, 2, [1, 2], 1),
    "back": (PUBLIC, 2, False, True, 2, [1, 2], 1),
    "private": (VAULT, 0, False, True, 2, [1, 2], 1),
    "opened": (VAULT, 2, False, True, 2, [1, 2], 1),
    "deleted": (VAULT, 2, True, False, 2, [1, 2], 1),
    "delete_published": (VAULT, 2, True, False, 3, [3], 1),
    "closed_trash": (VAULT, 0, True, False, 3, [3], 1),
    "open_trash": (VAULT, 2, True, False, 3, [3], 1),
    "refresh_deleted": (VAULT, 2, True, False, 3, [3], 1),
    "quiet_deleted": (VAULT, 2, True, False, 3, [3], 1),
    "hidden_rewrite": (VAULT, 2, True, False, 3, [3], 1),
    "rebuilt_deleted": (VAULT, 2, True, False, 3, [4], 0),
    "restored": (VAULT, 2, False, False, 3, [4], 0),
    "restore_published": (VAULT, 2, False, False, 3, [4, 5], 0),
    "caught_up": (VAULT, 2, False, True, 6, [4, 5, 6], 1),
    "purged": (None, None, None, None, None, [4, 5, 6], 1),
    "purge_published": (None, None, None, None, None, [7], 1),
    "quiet_refresh": (None, None, None, None, None, [7], 1),
    "quiet_rebuild": (None, None, None, None, None, [7], 1),
    "fresh": (None, None, None, None, None, [8], 0),
}


def check(r: dict) -> None:
    name = r["state"]
    root, level, deleted, encoded, stamp, live, mappings = STATES[name]
    assert r["epochs"] == live and r["mappings"] == mappings, r
    assert r["chunks"] == int(root is not None and name != "written")
    if root is None:
        assert r["entry"] is None
    else:
        assert r["entry"] == {
            "path": root + SUFFIX,
            "version": 1,
            "body_version": 1,
            "level": level,
            "deleted": deleted,
            "encoded": encoded,
            "chunked": name != "written",
            "stamp": stamp,
        }, r
    for caller in ("system", "named"):
        visible = root is not None and (caller == "system" or level == 2)
        expected = {k: [] for k in SCOPES}
        if visible:
            assert root
            if deleted:
                expected["trash"] = [TRASH + root + SUFFIX]
            else:
                expected["live"] = expected["public" if root == PUBLIC else "vault"] = [root + SUFFIX]
        answers = r[caller]
        assert answers["grep"] == answers["search"] == expected, (name, caller, answers, expected)
        assert answers["invalid"] == answers["mixed_refused"] == 2
        assert answers["vector_unavailable"] == 4
        if visible:
            assert answers["region_content"] == (WORD if encoded else None)
        else:
            assert "region_content" not in answers
        assert answers["df"] == (mappings if caller == "system" or visible else 0)
        if caller == "named":
            assert answers["n_docs"] == answers["df"]
    if root is None:
        assert r["system"]["n_docs"] == {"purged": 3, "fresh": 1}.get(name, 2)
    if name in ANCHOR_PAIR:
        assert r["anchor_hits"] == 0
        diff = {"search." + scope: ["legs", "lexical_stats"] for scope in SCOPES if scope != "mixed"}
        assert r["named"]["changed"] == (diff if name == "rebuilt_deleted" else {})
    elif name in ("move_published", "delete_published", "restore_published", "purge_published", "quiet_rebuild"):
        assert r["named"]["changed"] == {}
    elif name == "caught_up":
        assert r["named"]["changed"]["search.live"] == ["legs", "lexical_stats", "rows"]


async def answers(db: Any, who: Any, current: dict) -> dict:
    observed: dict[str, Any] = {"invalid": 0, "mixed_refused": 0, "vector_unavailable": 0}
    stats = set()
    for verb, args in (("grep", {"pattern": WORD}), ("search", {"query": WORD})):
        paths = {}
        for scope, globs in SCOPES.items():
            out = await getattr(db, verb)(globs=globs, authority=who, **args)
            current[verb + "." + scope] = out.model_dump()
            paths[scope] = [str(row.path) for row in out.rows]
            codes = [e.kind.value for e in out.errors]
            if scope == "mixed":
                observed["mixed_refused"] += int(not out.success)
                observed["invalid"] += int(codes == ["vfs.invalid"])
                continue
            assert out.success
            if verb == "grep":
                assert not codes
                assert all(row.lines[0].content == WORD for row in out.rows)
            else:
                observed["vector_unavailable"] += int(codes == ["vfs.unavailable"])
                for row in out.rows:
                    region = row.regions[0]
                    assert row.score == 1 and region.preview == "**mariner**"
                    assert observed.setdefault("region_content", region.content) == region.content
                answer = current[verb + "." + scope]
                lex = answer["lexical_stats"]
                assert list(answer["legs"]["lexical"]["terms"]) == list(lex["terms"])
                stats.add((lex["n_docs"], lex["terms"].get(WORD, {}).get("df", 0)))
        observed[verb] = paths
    assert len(stats) == 1
    observed["n_docs"], observed["df"] = stats.pop()
    return observed


async def run(engine: str) -> None:
    async with store(engine) as db:
        await write(db, {"/anchor.txt": "shield"})
        for directory in ("/public", "/vault"):
            await must(db.mkdir(path=Path(directory), authority=SYSTEM))
        await must(db.set_posture(path=Path("/public"), posture="read", authority=SYSTEM))
        await must(db.rebuild())
        await write(db, {PUBLIC + SUFFIX: WORD})
        t = db._host.tables
        e, d, c = t.entry.c, t.lex_docs.c, t.chunks.c
        async with db._host.session_factory() as session:
            key, parent, digest = (
                await session.execute(select(e.entry_id, e.parent_id, e.content_hash).where(e.path == PUBLIC + SUFFIX))
            ).one()
        seen = []
        previous: dict = {}
        anchors = []

        async def stage(name: str) -> None:
            seen.append(name)
            r: dict[str, Any] = {"engine": engine, "state": name}
            async with db._host.session_factory() as session:
                base = await indexing.current_epoch(session, t)
                live = await indexing.live_set(session, t, base)
                r["epochs"] = list(live)
                r["mappings"] = await session.scalar(select(func.count()).where(d.entry_id == key, d.epoch.in_(live)))
                r["chunks"] = await session.scalar(select(func.count()).where(c.entry_id == key))
                row = (await session.execute(select(t.entry).where(e.entry_id == key))).one_or_none()
                if row is not None:
                    assert (row.parent_id, row.content_hash) == (parent, digest)
                    assert (row.deleted_at is not None) == (row.trash_root_id is not None) == bool(row.name_generation)
                r["entry"] = (
                    None
                    if row is None
                    else {
                        "path": row.path,
                        "version": row.version,
                        "body_version": row.body_version,
                        "level": row.everyone_level,
                        "deleted": row.deleted_at is not None,
                        "encoded": row.encoded,
                        "chunked": row.chunked,
                        "stamp": row.indexed_epoch,
                    }
                )
            if name in ANCHOR_PAIR:
                anchor = await db.read(path=Path("/anchor.txt"), authority=CALLER)
                r["anchor_hits"] = len(anchor.rows)
                anchors.append(anchor.model_dump())
                assert anchors[0] == anchors[-1]
            for caller, who in (("system", SYSTEM), ("named", CALLER)):
                current: dict = {}
                r[caller] = await answers(db, who, current)
                if caller in previous:
                    changes = {}
                    for op, answer in current.items():
                        old = previous[caller][op]
                        if old != answer:
                            changes[op] = sorted(
                                k
                                for k in old.keys() | answer.keys()
                                if k not in old or k not in answer or old[k] != answer[k]
                            )
                    r[caller]["changed"] = changes
                previous[caller] = current
            check(r)
            emit(r)

        async def move(src: str, dest: str) -> None:
            await must(db.move(operations=[ResolvedPair(src=Path(src), dest=Path(dest))], authority=SYSTEM))

        async def relocate() -> None:
            await stage("split")
            await move(PUBLIC, VAULT)
            await stage("moved")

        async def bury() -> None:
            await must(db.set_posture(path=Path("/vault"), posture="read", authority=SYSTEM))
            await stage("opened")
            await must(db.delete(path=Path(VAULT), authority=SYSTEM))
            await stage("deleted")

        async def restore() -> None:
            await must(db.restore(path=Path(VAULT), authority=SYSTEM))
            await stage("restored")

        async def purge() -> None:
            await must(db.delete(path=Path(VAULT), authority=SYSTEM))
            await must(db.destroy(path=Path(TRASH + VAULT), authority=SYSTEM))
            await stage("purged")

        await stage("written")
        with seams.installed("refresh:before-publish", relocate):
            await must(db.refresh())
        await stage("move_published")
        await move(VAULT, PUBLIC)
        await stage("back")
        await move(PUBLIC, VAULT)
        await stage("private")
        with seams.installed("rebuild:before-publish", bury):
            await must(db.rebuild())
        await stage("delete_published")
        await must(db.set_posture(path=Path("/vault"), posture="none", authority=SYSTEM))
        await stage("closed_trash")
        await must(db.set_posture(path=Path("/vault"), posture="read", authority=SYSTEM))
        await stage("open_trash")
        await must(db.refresh())
        await stage("refresh_deleted")
        await must(db.rebuild())
        await stage("quiet_deleted")
        await write(db, {"/anchor.txt": "shield second"})
        await stage("hidden_rewrite")
        await must(db.rebuild())
        await stage("rebuilt_deleted")
        await write(db, {"/anchor.txt": "shield third"})
        with seams.installed("refresh:before-publish", restore):
            await must(db.refresh())
        await stage("restore_published")
        await must(db.refresh())
        await stage("caught_up")
        with seams.installed("rebuild:before-publish", purge):
            await must(db.rebuild())
        await stage("purge_published")
        await must(db.refresh())
        await stage("quiet_refresh")
        await must(db.rebuild())
        await stage("quiet_rebuild")
        await write(db, {"/anchor.txt": "shield fourth"})
        await must(db.rebuild())
        await stage("fresh")
        assert len(anchors) == len(ANCHOR_PAIR)
        assert seen == list(STATES)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        with FilePath(__file__).with_suffix(".jsonl").open() as source:
            rows = [json.loads(line) for line in source]
        assert len(rows) == len(STATES) * 2
        for row in rows:
            check(row)
        controls = {}
        for engine in ("sqlite", "postgres"):
            arm = [r for r in rows if r["engine"] == engine]
            assert [r["state"] for r in arm] == list(STATES)
            for row in arm:
                normalized = {k: v for k, v in row.items() if k != "engine"}
                assert controls.setdefault(row["state"], normalized) == normalized
    else:
        for engine in ("sqlite", "postgres"):
            async with asyncio.timeout(90):
                await run(engine)


if __name__ == "__main__":
    asyncio.run(main())
