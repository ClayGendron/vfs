"""What a pending file answers today, and what its stored words and the plain splitter would let it carry."""
import asyncio
import functools; print = functools.partial(print, flush=True)
from common import *
from vfs.models.chunking import grammar_for_extension, split_code, split_with_line_ranges
from vfs.models.fresh import WORDS_FILE_BYTES, _chunk_texts
from vfs.storage.backends.database import DatabaseStorage

async def main():
    for f in HERE.glob("pending.sqlite*"): f.unlink()
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{HERE}/pending.sqlite")
    sections = "".join(f"## Section {i}\n\n{'lantern ' * (1 + i % 5)}words in section {i}, plain prose sentence.\n\n" for i in range(400))
    await storage.write(entries=[Entry(path=Path("/big.md"), content=sections), Entry(path=Path("/small.md"), content="no lantern here\n")])
    held = {}
    real = sm._overlay_hits
    def spy(counted, owners, terms, stats):
        blocks, idfs, avg = sm._overlay_blocks(counted, terms, stats)
        first = {}
        for at, owner in enumerate(owners, 1): first.setdefault(owner, at)
        for doc, score in sm.score_blocks(blocks, idfs, avg, len(owners)):
            held.setdefault(owners[doc - 1], []).append((doc - first[owners[doc - 1]], score))
        return real(counted, owners, terms, stats)
    sm._overlay_hits = spy
    meter = Meter(storage)
    for label, cap in (("cap 3", 3), ("no cap", NO_CAP)):
        with arm(storage, cap):
            held.clear(); meter.reset()
            answer = await storage.search(query="lantern")
            [row] = [r for r in answer.rows if str(r.path) == "/big.md"]
            print("pending,", label, [(r.start, r.end, r.content, r.preview_start, r.score) for r in row.regions], "statements", len(meter.sql))
    ranked = max(held.values(), key=len)
    pieces = split_with_line_ranges(sections)
    print("chunks of its words that scored:", len(ranked), "of", len(pieces), "pieces; best five as (position, score, lines):", [(p, round(s, 4), pieces[p][1:]) for p, s in ranked[:5]])
    from vfs.models.lexical import tokenize
    assert all("lantern" in tokenize(pieces[p][0]) for p, _ in ranked)
    await storage.rebuild()
    with arm(storage, NO_CAP):
        [row] = [r for r in (await storage.search(query="lantern")).rows if str(r.path) == "/big.md"]
        print("indexed, no cap:", len(row.regions), "regions; best five:", [(r.start, r.end, r.score) for r in row.regions[:5]])
    await storage.close()

    files = repo_files()
    same = differ = nowords = big = 0
    shared = plain_all = 0
    for path, bodytext in files.items():
        if len(bodytext.encode()) > WORDS_FILE_BYTES: big += 1; continue
        if _chunk_texts(bodytext) is None: nowords += 1; continue
        plain = [(a, b) for _, a, b in split_with_line_ranges(bodytext)]
        ext = path.rsplit(".", 1)[-1]
        grammar = grammar_for_extension(ext)
        indexed = [(a, b) for _, a, b in (split_code(bodytext, language=grammar) if grammar else split_with_line_ranges(bodytext))]
        same += plain == indexed; differ += plain != indexed
        plain_all += len(plain); shared += len(set(plain) & set(indexed))
    print(f"repository files: {len(files)}; over the words' 256 KiB: {big}; cut inside a run, so no words: {nowords}; plain cut same as indexed cut {same}, different {differ}; plain chunks {plain_all}, of them at an indexed chunk's lines {shared}")
asyncio.run(main())
