"""BM25 written out plainly over numpy arrays: every posting is scored. It shares no code with the engine, and says what the right rows and scores are."""
import json, math
from collections import defaultdict
from pathlib import Path
import numpy as np
class Reference:
    def __init__(self, at: Path) -> None:
        ids: dict[str, int] = {}; term, chunk, lens, self.paths = [], [], [], []
        with open(at / "words.txt") as f:
            for c, line in enumerate(f, 1): path, text = line.rstrip("\n").split("\t"); w = text.split(" ") if text else []; self.paths.append(path); lens.append(len(w)); term.extend(ids.setdefault(t, len(ids)) for t in w); chunk.extend([c] * len(w))
        key = np.array(term, np.int64) << 32 | np.array(chunk, np.int64); key, tf = np.unique(key, return_counts=True); self.chunks, self.tfs = (key & 0xFFFFFFFF).astype(np.int64), tf.astype(np.float64)
        self.at = np.searchsorted(key >> 32, np.arange(len(ids) + 1)); self.ids = ids; self.dl = np.array([0, *lens], np.float64); self.n = len(lens)
    def held(self, t: str) -> tuple[np.ndarray, np.ndarray]:
        i = self.ids.get(t); return (self.chunks[:0], self.tfs[:0]) if i is None else (self.chunks[self.at[i]:self.at[i + 1]], self.tfs[self.at[i]:self.at[i + 1]])
    @staticmethod
    def idf(n: float, df: float) -> float: return 0.0 if df == 0 else max(math.floor(math.log(1 + (n - df + .5) / (df + .5)) * 1048576 + .5), 1) / 1048576
    def part(self, idf: float, tf: np.ndarray, dl: np.ndarray, avg: float) -> np.ndarray: return np.floor(idf * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl / avg)) * 4294967296.0 + 0.5).astype(np.int64)
    def best(self, score: np.ndarray, k: int) -> list[tuple[int, int]]:
        at = np.flatnonzero(score > 0); at = at[np.lexsort((at, -score[at]))][:k]; return [(int(c), int(score[c])) for c in at]
    def seen(self, runs) -> np.ndarray:
        """Which chunks a caller may read: `runs` are their numbers, first and last, in order, or None for everything."""
        see = np.ones(self.n + 1, bool); see[0] = False
        if runs is not None: see[:] = False; [see.__setitem__(slice(a, b + 1), True) for a, b in runs]
        return see
    def scores(self, terms, runs=None, counted: set[int] | None = None) -> np.ndarray:
        """Every chunk's score, exact. With `counted`, only the words at those places are counted; the others are weighed by a sample of 1,024 of the caller's chunks, as a search with a budget does for a caller of part."""
        see = self.seen(runs); n = float(see.sum()); avg = self.dl[see].sum() / n; score = np.zeros(self.n + 1, np.int64)
        if counted is not None and runs is not None: read = np.flatnonzero(see); s = min(1024, len(read)); some = read[(2 * np.arange(s) + 1) * len(read) // (2 * s)]
        for i, t in enumerate(terms):
            c, tf = self.held(t); m = see[c]; df = float(m.sum())
            if counted is not None and runs is not None and i not in counted: df = min(max(float(np.isin(some, c).sum()), .5) / s * n, float(len(c)))
            score[c[m]] += self.part(self.idf(n, df), tf[m], self.dl[c[m]], avg)
        return score
    def search(self, terms, k, runs=None) -> list[tuple[int, int]]: return self.best(self.scores(terms, runs), k)
