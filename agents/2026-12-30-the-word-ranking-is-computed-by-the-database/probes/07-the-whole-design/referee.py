"""The answer due, worked out in plain Python from today's blocks: visible-set statistics, integer weights, ties by number."""
import json, math, random, sqlite3
from pathlib import Path
from vfs.models.lexical import ScoreBlock, score_blocks

def varints(b: bytes) -> list[int]:
    out, v, s = [], 0, 0
    for x in b:
        v |= (x & 127) << s; s += 7
        if x < 128: out.append(v); v = s = 0
    return out
def varint(v: int) -> bytes:
    out = bytearray()
    while v > 127: out.append(v & 127 | 128); v >>= 7
    out.append(v); return bytes(out)

class Referee:
    def __init__(self, db: Path) -> None:
        self.db = sqlite3.connect(db)
        self.lengths: dict[int, int] = {}
        for no, blob in self.db.execute("select range_no, dls from ranges"):
            self.lengths.update((no * 16000 + i + 1, d) for i, d in enumerate(memoryview(blob).cast("H")))
        self.dead = {no * 16000 + i + 1 for no, blob in self.db.execute("select range_no, dls from dead") for i, d in enumerate(memoryview(blob).cast("H")) if d}
        self.files = self.db.execute("select path, first_chunk, last_chunk from files").fetchall()
        self.words: dict[str, dict[int, tuple[int, int]]] = {}
    def postings(self, term: str) -> dict[int, tuple[int, int]]:
        if term not in self.words:
            held = self.words[term] = {}
            for ids, tfs, dls in self.db.execute("select doc_ids, tfs, dls from postings where term = ?", (term,)):
                at = 0
                for d, tf, dl in zip(varints(ids)[1:], varints(tfs), varints(dls)): at += d; held[at] = (tf, dl)
        return self.words[term]
    def visible(self, ranges: list[tuple[str, str]] | None) -> set[int]:
        """The live chunk numbers of the files a caller reads, file by file."""
        if ranges is None: return self.lengths.keys() - self.dead
        return {n for path, a, b in self.files if any(lo <= path < hi for lo, hi in ranges) for n in range(a, b + 1)} - self.dead
    def answer(self, terms: list[str], k: int, seen: set[int], counted: set[int] | None = None):
        """The best k of what the caller reads, under the statistics of `counted`, or of what the caller reads when it is not given."""
        whole = seen if counted is None else counted
        n = len(whole); total = sum(self.lengths[x] for x in whole)
        held = [{c: p for c, p in self.postings(t).items() if c in seen} for t in terms]
        dfs = [len(h) for h in held] if counted is None else [len(self.postings(t).keys() & whole) for t in terms]
        if not n: return {"n": 0, "total_dl": 0, "dfs": dfs}, [], []
        avg = total / n
        idfs = [max(1, math.floor(math.log(1 + (n - df + 0.5) / (df + 0.5)) * 1048576 + 0.5)) / 1048576 if df else 0.0 for df in dfs]
        scores: dict[int, int] = {}
        for idf, h in zip(idfs, held):
            for c, (tf, dl) in h.items():
                scores[c] = scores.get(c, 0) + math.floor(idf * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl / avg)) * 4294967296 + 0.5)
        top = sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]
        # The shipped kernel over the same visible postings, encoded as its blocks are.
        blocks = []
        for i, h in enumerate(held):
            ids = sorted(h)
            for j in range(0, len(ids), 128):
                part, last, out = ids[j:j + 128], 0, varint(len(ids[j:j + 128]))
                for c in part: out += varint(c - last); last = c
                blocks.append(ScoreBlock(i, 1e9, out, b"".join(varint(h[c][0]) for c in part), b"".join(varint(h[c][1]) for c in part)))
        return {"n": n, "total_dl": total, "dfs": dfs}, top, score_blocks(blocks, idfs, avg, k) if blocks else []

def same_as_the_kernel(top, kernel) -> tuple[bool, bool]:
    """Whether the ids agree in order where the kernel's scores differ by more than its own rounding, and the scores agree."""
    ids = [c for c, _ in top] == [c for c, _ in kernel]
    return ids, len(top) == len(kernel) and all(abs(s / 2**32 - w) < 1e-8 for (_, s), (_, w) in zip(top, kernel))
def granted(ref: Referee, rng: random.Random, count: int, whole_folders: bool) -> list[tuple[str, str]]:
    """Disjoint readable path ranges: folders, or single files."""
    paths = sorted({p for p, _, _ in ref.files})
    if not whole_folders: return [(p, p + "\x01") for p in sorted(rng.sample(paths, min(count, len(paths))))]
    folders = sorted({p.rsplit("/", i)[0] for p in paths for i in (1, 2) if p.count("/") > i + 1}); chosen: list[str] = []
    for f in sorted(rng.sample(folders, min(count, len(folders)))):
        if not any(f == c or f.startswith(c + "/") for c in chosen): chosen.append(f)
    return [(f + "/", f + "0") for f in chosen]
