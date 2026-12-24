"""One tree's answers to a few thousand random greps over a store of pending files, for `compare.py` to set side by side.

    equality.py sqlite|postgres <scratch dir> <out.jsonl> [pending files] [patterns]

Run it once under each tree (see README.md). The store, the edits, the patterns and the callers are the same in both:
every draw is seeded. Under the slice one signature row in fifty is deleted and one in fifty made stale first.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import pathlib
import random
import re
import sys

from corpus import document
from sqlalchemy import select, text

import vfs
from vfs import AsyncVirtualFileSystem, Entry, Path, PostgresStorage, SQLiteStorage
from vfs.authority import Authority, Principal
from vfs.storage.backends.database import grep as grep_module

URL = "postgresql+asyncpg://vfs:vfs@localhost:15419/spike_10"
SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
BASE = 400
ODD = {
    "/odd/crlf.txt": "alpha\r\nBravo charlie\r\ndelta\recho\r\n",
    "/odd/fold.txt": "\u212aelvin \u017fign Stra\u00dfe \u0130stanbul \ufb01le \u03a3\u03c2\u03c3\n",
    "/odd/two.txt": "ab",
    "/odd/three.txt": "abc",
    "/odd/empty.txt": "",
    "/odd/cjk.txt": "".join(chr(0x4E00 + n) for n in range(9000)) + "\n",
    "/odd/rich.txt": "".join(random.Random(5).choice("abcdefghijklmnopqrstuvwxyz0123456789_ \n") for _ in range(400_000)),
    "/odd/long.txt": "x" * 200_000 + "needleinx" + "x" * 1000,
}
FETCHED = [0]


def count_bodies() -> None:
    inner = grep_module.content_for_entries

    async def counted(session, tables, profile, budget, ids):
        FETCHED[0] += len(ids)
        return await inner(session, tables, profile, budget, ids)

    grep_module.content_for_entries = counted


def patterns(count: int, bodies: list[str]) -> list[dict]:
    rng, out = random.Random(77), []

    def piece(low: int, high: int) -> str:
        while True:
            lines = [line for line in rng.choice(bodies).splitlines() if len(line.strip()) >= 3]
            if lines:
                line = rng.choice(lines).strip()
                size = rng.randint(low, high)
                at = rng.randrange(max(1, len(line) - size + 1))
                if len(got := line[at : at + size]) >= 2:
                    return got

    for n in range(count):
        kind = rng.choice(["fixed", "fixed", "regex", "either", "class", "gap", "absent", "short", "word", "folded", "odd"])
        call: dict = {"case_mode": rng.choice(["sensitive", "insensitive", "smart"])}
        if kind == "fixed":
            call |= {"pattern": piece(3, 30), "fixed_strings": True}
        elif kind == "regex":
            call["pattern"] = re.escape(piece(4, 20)) + rng.choice(["", r"\w*", r"\s", ".*", "$"])
        elif kind == "either":
            call["pattern"] = "|".join(re.escape(piece(3, 14)) for _ in range(rng.choice([2, 3, 12, 60, 600])))
        elif kind == "class":
            word = re.sub(r"\W", "", piece(6, 14)) or "return"
            call["pattern"] = f"[{word[0]}{word[-1]}]{word[1:]}"
        elif kind == "gap":
            call["pattern"] = re.escape(piece(3, 8)) + ".*" + re.escape(piece(3, 8))
        elif kind == "absent":
            call["pattern"] = "".join(rng.choices("qzxjkv", k=8))
        elif kind == "short":
            call |= {"pattern": rng.choice(["x", "ab", r"\d", "^$", ".", "[a-z]{2}"]), "allow_scan": True}
        elif kind == "word":
            call |= {"pattern": re.escape(re.sub(r"\W", "", piece(5, 14)) or "file"), "word_regexp": True}
        elif kind == "folded":
            call |= {"pattern": piece(4, 16).swapcase(), "fixed_strings": True, "case_mode": "insensitive"}
        else:
            call["pattern"] = rng.choice(
                ["kelvin", "sign", "STRASSE", "Stra\u00dfe", "\u03c3\u03c3\u03c3", "\ufb01le", "Bravo charlie", "charlie\\s",
                 "delta.echo", "abc", "needleinx", "delta\necho", "charlie\r", "\u4e8c\u4e8d", "i\u0307stanbul", "echo$"]
            )  # fmt: skip
        if rng.random() < 0.08:
            call["invert_match"] = True
        where = rng.random()
        if where < 0.15:
            call["paths"] = [f"/corpus/s1/a000/b{rng.randrange(8):02d}"]
        elif where < 0.25:
            call["globs"] = (rng.choice(["**/*.py", "/corpus/**/c0?/*", "*.md", "/odd/*"]),)
        elif where < 0.30:
            call["ext"] = (rng.choice(["py", "md", "rs"]),)
        elif where < 0.35:
            call["globs_not"] = ("**/*.md",)
        elif where < 0.42:
            call["paths"] = ["/.vfs/trash"]
        elif where < 0.45:
            call["paths"] = ["/copied", "/moved"]
        call["output_mode"] = rng.choice(["lines", "lines", "files", "count"])
        if call["output_mode"] != "files" and rng.random() < 0.2:
            call["max_count"] = rng.randint(1, 3)
        if call["output_mode"] == "lines" and rng.random() < 0.2:
            call |= {"before_context": 1, "after_context": 2}
        call["who"] = "bob" if rng.random() < 0.3 else "system"
        out.append(call)
    return out


def shape(result) -> dict:
    rows = [
        [str(r.path), r.count, r.content, None if r.lines is None else [[x.number, x.start, x.end, x.content] for x in r.lines]]
        for r in result.rows
    ]
    # The time a path was deleted is the one fact two runs cannot share.
    errors = [
        [str(e.kind), str(e.severity), e.message, re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "<time>", str(e.data))]
        for e in result.errors
    ]
    whole = json.dumps([rows, errors], ensure_ascii=True, sort_keys=True)
    return {"rows": len(rows), "errors": errors, "sha": hashlib.sha256(whole.encode()).hexdigest()}


async def main() -> None:
    engine, scratch, out = sys.argv[1:4]
    pending = int(sys.argv[4]) if len(sys.argv) > 4 else 2_500
    asked = int(sys.argv[5]) if len(sys.argv) > 5 else 600
    print(vfs.__file__, flush=True)
    count_bodies()
    if engine == "sqlite":
        path = pathlib.Path(scratch) / "equality.db"
        for old in path.parent.glob("equality.db*"):
            old.unlink()
        store = SQLiteStorage(path=path)
    else:
        store = PostgresStorage(url=URL, schema="equality")
    fs = AsyncVirtualFileSystem(storage=store)

    async def must(call):
        result = await call
        assert result.success, result.errors
        return result

    base = [Entry(path=Path(p), content=t) for p, t in (document(i, 0) for i in range(BASE))]
    await must(store.write(entries=base, parents=True, authority=SYSTEM))
    await must(store.rebuild())
    texts = dict(document(i, 1) for i in range(pending)) | ODD
    await must(store.write(entries=[Entry(path=Path(p), content=t) for p, t in texts.items()], parents=True, authority=SYSTEM))
    names = sorted(p for p in texts if p.startswith("/corpus"))
    # Edits of pending files and of indexed ones, an append, a copy, a move, and a delete left in the trash.
    for path in [*names[::97], *(str(e.path) for e in base[::41])]:
        body = (await must(fs.read(path, authority=SYSTEM))).one().content
        await must(store.write(entries=[Entry(path=Path(path), content=body + "an edit put quagga here\n")], parents=True, authority=SYSTEM))
    await must(fs.copy("/corpus/s1/a000/b01", "/copied", authority=SYSTEM))
    await must(fs.copy("/corpus/s0/a000/b01", "/copied/indexed", authority=SYSTEM))
    await must(fs.move("/corpus/s1/a000/b02", "/moved", authority=SYSTEM))
    await must(fs.delete(paths=["/corpus/s1/a000/b03", "/corpus/s0/a000/b00"], authority=SYSTEM))
    await must(fs.set_posture("/", "none", authority=SYSTEM))
    for path in ("/corpus/s1/a000/b04", "/corpus/s0/a000/b01", "/odd", "/moved"):
        await must(fs.grant(path, "bob", "read", authority=SYSTEM))
    rows = getattr(store._host.tables, "signatures", None)
    if rows is not None:
        name = f"{rows.schema}.{rows.name}" if rows.schema else rows.name
        async with store.engine.connect() as conn:
            ids = list((await conn.execute(select(rows.c.entry_id).order_by(rows.c.entry_id))).scalars())
        async with store.engine.begin() as conn:
            await conn.execute(rows.delete().where(rows.c.entry_id.in_(ids[::50])))
            stale = rows.update().where(rows.c.entry_id.in_(ids[1::50]))
            await conn.execute(stale.values(body_hash="0" * 64, bits=bytes(64)))
            left = (await conn.execute(text(f"SELECT count(*) FROM {name}"))).scalar_one()
        print("signature rows", len(ids), "left", left, flush=True)
    calls = patterns(asked, list(texts.values()))
    with open(out, "w") as sink:
        for call in calls:
            who = BOB if call.pop("who") == "bob" else SYSTEM
            FETCHED[0] = 0
            got = shape(await fs.grep(**call, authority=who))
            sink.write(json.dumps({"call": call, "bodies": FETCHED[0], **got}) + "\n")
    await store.close()


asyncio.run(main())
