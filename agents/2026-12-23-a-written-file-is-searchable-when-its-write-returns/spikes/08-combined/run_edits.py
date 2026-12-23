"""Ten small edits of one file under the rule that an unchanged chunk keeps its row, against replacing everything.

    uv run python run_edits.py sqlite|postgres [shape ...]
    uv run python run_edits.py derive            # the CPU of deriving the three files again

Files near 4, 27 and 100 KB; edits that change a middle line, insert a line near the top, or append a paragraph. Rules:
``replace``  every chunk row and every lexical row of the file is deleted and written again.
``keep``     chunks are matched by content hash; a kept row has its index and lines updated only where they moved.
``map``      as keep, but order and lines live in one row a file, so a kept chunk row is never touched.
``first``    as map, for the first edit after a fold: the fresh tier holds nothing of the file, so the lexical rows of
             its kept chunks are written too.
A 2,500-file tier stands behind every cell. After its ten edits each cell's fresh postings are checked against the text.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from array import array
from collections import Counter, defaultdict
from itertools import accumulate
from typing import Any

from data import RESULTS, File, derived, load, signature
from kit import CHUNK, Mint, Write, chunk_rows, commit_write, fill, opened, rows_of, schema, settle
from run_churn import SEND, begin_edit, execute, transaction, version_row
from shapes import SHAPES, Block, Bucket, Forward, PerFile, Shape

from vfs.models.chunk import Chunk
from vfs.models.code_grams import distinct_gram_count, folded_bytes, unique_code_grams
from vfs.models.lexical import tokenize
from vfs.paths import Path

ENGINE = sys.argv[1]
SIZES = {"4 KB": 4_096, "27 KB": 27_000, "100 KB": 100_000}
RULES = ("replace", "keep", "map", "first")
PARAGRAPH = "\nParagraph {} was appended by an edit. It holds a few plain sentences about lanterns and bridges.\n" * 3


def edit(kind: str, body: str, i: int) -> str:
    lines = body.splitlines(keepends=True)
    if kind == "middle line changed":
        lines[len(lines) // 2 + i] = f"edit number {i} changes this one line of the file\n"
    elif kind == "line inserted at top":
        lines.insert(2, f"edit number {i} puts this line near the top\n")
    else:
        lines.append(PARAGRAPH.replace("{}", str(i)))
    return "".join(lines)


KINDS = ("middle line changed", "line inserted at top", "paragraph appended")


def scripts(files: list[File]) -> dict[tuple[str, str], list[File]]:
    out = {}
    for name, size in SIZES.items():
        start = min(files, key=lambda f: abs(len(f.body.encode()) - size))
        for kind in KINDS:
            bodies = [start.body]
            for i in range(10):
                bodies.append(edit(kind, bodies[-1], i))
            out[name, kind] = derived([(start.path, b) for b in bodies])
    return out


class Row:
    """One stored chunk row as the writer knows it: its id, its place, its piece."""

    def __init__(self, chunk: int, place: int, piece: Any) -> None:
        self.chunk, self.place, self.piece = chunk, place, piece


def matched(held: list[Row], pieces: list[Any]) -> tuple[list[Row | None], list[Row]]:
    """For each new piece the stored row of the same hash, each used once in order, and the rows nothing matched."""
    by: dict[str, list[Row]] = defaultdict(list)
    for row in reversed(held):
        by[row.piece.digest].append(row)
    found = [by[p.digest].pop() if by[p.digest] else None for p in pieces]
    return found, [r for rows in by.values() for r in rows]


def lexical(shape: Shape, w: Write, pieces: list[tuple[int, Any]], everything: list[tuple[int, Any]]) -> list:
    """The shape's rows for the given (chunk id, piece) pairs; a per-file shape always stores the whole file."""
    if isinstance(shape, PerFile):
        [(table, columns, [row])] = shape.rows(w._replace(file=w.file._replace(pieces=[p for _, p in everything])))
        row = list(row)
        row[columns.index("dls")] += array("q", [c for c, _ in everything]).tobytes()
        return [(table, columns, [tuple(row)])]
    out: dict[tuple[str, tuple], list] = {}
    # Ids run on inside a write except where kept chunks come between: one run is one builder call.
    runs: list[list[tuple[int, Any]]] = []
    for chunk, piece in sorted(pieces, key=lambda p: p[0]):
        if runs and runs[-1][-1][0] == chunk - 1:
            runs[-1].append((chunk, piece))
        else:
            runs.append([(chunk, piece)])
    for n, run in enumerate(runs):
        part = w._replace(first=run[0][0], stamp=w.stamp * 1_000 + n, file=w.file._replace(pieces=[p for _, p in run]))
        for table, columns, rows in shape.rows(part):
            if isinstance(shape, Forward):
                rows = [(r[0], r[2], *r[2:]) for r in rows]
            out.setdefault((table, columns), []).extend(rows)
    return [(t, c, r) for (t, c), r in out.items() if r]


async def live(db: Any, shape: Shape, entry: int, rows: list[Row]) -> bool:
    """Whether the fresh tier's postings of three of the file's words, live chunks alone, equal the text's own."""
    seen = Counter(t for r in rows for t in r.piece.tfs)
    terms = [t for t, _ in seen.most_common(400)[::40]][:3]
    truth = sorted((i, r.chunk, r.piece.tfs[t], r.piece.dl) for i, t in enumerate(terms) for r in rows if t in r.piece.tfs)
    got = []
    fetched = await shape.fetch(db, terms)
    if isinstance(shape, PerFile):
        fetched = [r for r in fetched if len(r[1]) == 10 * len(rows) and array("q", r[1][2 * len(rows) :])[0] == rows[0].chunk]
        ids = array("q", fetched[0][1][2 * len(rows) :]) if fetched else []
        fetched = [(1, r[1][: 2 * len(rows)], r[2]) for r in fetched]  # an id must be above zero
    for block in shape.blocks(fetched, terms, [1.0] * 3):
        chunks = accumulate(varints(block.doc_ids)[1:])
        got += [(block.term, *posting) for posting in zip(chunks, varints(block.tfs), varints(block.dls), strict=True)]
    if isinstance(shape, PerFile):
        got = [(i, ids[c - 1], tf, dl) for i, c, tf, dl in got]
    mine = {r.chunk for r in rows}
    return truth == sorted(g for g in got if g[1] in mine)


def varints(blob: bytes) -> list[int]:
    out, value, shift = [], 0, 0
    for byte in blob:
        value |= (byte & 127) << shift
        shift += 7
        if byte < 128:
            out.append(value)
            value, shift = 0, 0
    return out


async def cell(db: Any, shape: Shape, mint: Mint, versions: list[File], rule: str) -> dict[str, Any]:
    old = mint.new(versions[0])
    rows = [Row(old.first + n, n, p) for n, p in enumerate(old.file.pieces)]
    pairs = lambda: [(r.chunk, r.piece) for r in rows]  # noqa: E731
    made = rows_of(ENGINE, shape, old, "bcg")
    made += lexical(shape, old, pairs(), pairs())
    if rule in ("map", "first"):
        made.append(("chunk_map", ("entry", "map"), [(old.entry, b"")]))
    await commit_write(db, made)
    writes = [old.stamp * 1_000]
    count: Counter[str] = Counter()
    took = []
    for turn, file in enumerate(versions[1:], 2):
        new = mint.new(file, old.entry)
        found, gone = ([None] * len(file.pieces), rows) if rule == "replace" else matched(rows, file.pieces)
        fresh = iter(range(new.first, new.first + len(file.pieces)))
        now, added, moved, was = [], [], [], {}
        for place, (piece, kept) in enumerate(zip(file.pieces, found, strict=True)):
            row = Row(kept.chunk if kept else next(fresh), place, piece)
            now.append(row)
            if kept is None:
                added.append(row)
            elif (kept.place, kept.piece.first, kept.piece.last) != (place, piece.first, piece.last):
                moved.append(row)
                was[row.chunk] = kept.place
        everything = [(r.chunk, r.piece) for r in now]
        first = rule == "first"
        words = lexical(shape, new, everything if first else [(r.chunk, r.piece) for r in added], everything)
        columns, stored = (*CHUNK, *shape.chunk_columns), []
        if added:
            part = new._replace(file=file._replace(pieces=[r.piece for r in added]))
            stored = [
                (r[0], r[1], a.place if rule in ("replace", "keep") else a.chunk, *r[3:])
                for r, a in zip(chunk_rows(ENGINE, shape, part)[2], added, strict=True)
            ]
        if first:
            # Untimed: the fold took the file's lexical rows, whatever the shape.
            for table in shape.tables:
                own = f"seq / 1000 = {writes[-1] // 1_000}" if isinstance(shape, Block | Bucket) else f"entry = {new.entry}"
                await db.run(f"DELETE FROM {table} WHERE {own}")
        base = await db.log_mark()

        async def work() -> None:
            await begin_edit(db, shape, old, new, turn)
            count["statements"] += 3 + (not shape.merged)
            if gone:
                ids = [r.chunk for r in gone]
                await db.execute_in("DELETE FROM vfs_chunks WHERE id", ids)
                count["statements"] += 1
                if isinstance(shape, Forward) and not first:
                    await db.execute_in(f"DELETE FROM fresh_forward WHERE entry = {new.entry} AND chunk_no", ids)
                    count["statements"] += 1
            if isinstance(shape, PerFile):
                await shape.drop_entry(db, new)
                count["statements"] += 1
            if rule == "replace" and shape.name in ("B+ix", "Bk16"):
                await shape.drop_entry(db, old._replace(stamp=writes[-1]))
                count["statements"] += 1
            if rule == "keep" and moved:
                # Down from the front, then up from the back: no row lands on an index its neighbour still holds.
                down = [r for r in moved if r.place <= was[r.chunk]]
                order = [*down, *reversed([r for r in moved if r.place > was[r.chunk]])]
                values = [(r.place, r.piece.first, r.piece.last, r.chunk) for r in order]
                await move(db, values)
                count["statements"] += 1
            if rule in ("map", "first"):
                blob = b"".join(b"%d,%d,%d;" % (r.chunk, r.piece.first, r.piece.last) for r in now)
                await execute(db, "UPDATE chunk_map SET map = $1 WHERE entry = $2", blob, new.entry)
                count["statements"] += 1
            parts = [version_row(new, turn), *([("vfs_chunks", columns, stored)] if stored else []), *words]
            await SEND.send(ENGINE, db.db, parts)
            count["statements"] += len(parts)

        took.append(await transaction(db, work))
        after = await db.log_mark()
        count.update(wal=after[0] - base[0], images=after[1] - base[1], inserted=len(added), deleted=len(gone))
        count.update(moved=len(moved) if rule == "keep" else 0, shifted=len(moved), embed=len(added))
        count.update(lexical=sum(len(r) for _, _, r in words), chunks=len(now))
        if rule == "replace":
            kept_hashes, _ = matched(rows, file.pieces)
            count["embed"] += sum(1 for k in kept_hashes if k is None) - len(added)
        rows, old = now, new
        writes.append(new.stamp * 1_000)
    ok = await live(db, shape, old.entry, rows) if shape.name != "none" and rule != "replace" else None
    n = len(versions) - 1
    return {k: round(count[k] / n, 1) for k in sorted(count)} | {"ms_p50": round(statistics.median(took), 3), "agrees": ok}


async def move(db: Any, values: list[tuple]) -> None:
    if ENGINE == "sqlite":
        db.db.executemany("UPDATE vfs_chunks SET chunk_index = ?, line_start = ?, line_end = ? WHERE id = ?", values)
        return
    places, firsts, lasts, ids = (list(c) for c in zip(*values, strict=True))
    await db.db.execute(
        "UPDATE vfs_chunks c SET chunk_index = v.p, line_start = v.f, line_end = v.l"
        " FROM unnest($1::int[], $2::int[], $3::int[], $4::bigint[]) v(p, f, l, id) WHERE c.id = v.id",
        places, firsts, lasts, ids,
    )  # fmt: skip


async def main() -> None:
    files = load()
    versions = scripts(files[:10_000])
    if ENGINE == "derive":
        derive(versions)
        return
    kept = RESULTS / f"edits-{ENGINE}.json"
    report = json.loads(kept.read_text()) if kept.exists() else {}
    for name, shape in SHAPES.items():
        if sys.argv[2:] and name not in sys.argv[2:]:
            continue
        db = await opened(ENGINE, "edits")
        out = report[name] = {}
        try:
            await schema(db, shape)
            # A shifted index meets its neighbour's old one mid-statement, so the unique key gives way to a plain one.
            if ENGINE == "postgres":
                await db.run("ALTER TABLE vfs_chunks DROP CONSTRAINT uq_vfs_chunks_entry_index")
                await db.run("CREATE INDEX plain_entry_index ON vfs_chunks (entry_id, chunk_index)")
            blob = "BYTEA" if ENGINE == "postgres" else "BLOB"
            await db.run(f"CREATE TABLE chunk_map (entry BIGINT PRIMARY KEY, map {blob} NOT NULL)")
            mint = Mint()
            await fill(db, shape, [mint.new(f) for f in files[:2_500]])
            await settle(db)
            for (size, kind), script in versions.items():
                for rule in RULES:
                    got = out[f"{size}, {kind}, {rule}"] = await cell(db, shape, mint, script, rule)
                    print(ENGINE, name, size, kind, rule, got, flush=True)
        finally:
            await db.close()
        kept.write_text(json.dumps(report, indent=1) + "\n")


def derive(versions: dict) -> None:
    """Best of seven, in ms, for each thing derived again from a whole file, and for its one changed chunk."""
    out = {}
    for (size, kind), script in versions.items():
        if kind != KINDS[0]:
            continue
        f = script[1]
        ext = f.path.rsplit(".", 1)[-1]
        folded = folded_bytes(f.body)
        changed = next(p for p, old in zip(f.pieces, [*script[0].pieces, None], strict=False) if old is None or p.digest != old.digest)

        def best(run: Any) -> float:
            took = []
            for _ in range(7):
                start = time.perf_counter()
                run()
                took.append((time.perf_counter() - start) * 1e3)
            return round(min(took), 3)

        out[size] = {
            "bytes": len(f.body.encode()),
            "chunks": len(f.pieces),
            "signature_bytes": len(f.bits),
            "split_whole": best(lambda: Chunk.split_batch([(Path("/x/file"), f.body, ext)])),
            "fold_and_find_grams_kernel": best(lambda: distinct_gram_count(folded_bytes(f.body), 1 << 24)),
            "signature_python": best(lambda: signature(unique_code_grams(f.body))),
            "tokenize_whole": best(lambda: [Counter(tokenize(p.text)) for p in f.pieces]),
            "tokenize_changed_chunk": best(lambda: Counter(tokenize(changed.text))),
        }
        assert folded
    (RESULTS / "derive.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
