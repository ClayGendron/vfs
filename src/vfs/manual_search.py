"""Ranked search over tool manuals: the words leg, the vector leg, their fusion, and the hits.

A tool is no row of a storage, so nothing chunks its manual, embeds it or posts its terms. A head of
the root, ``/bin`` or ``/mcp``, ranks the manuals it holds here, in the process, and hands the kernel's
merge one answer of its own beside the mounts'. A manual's term counts are made once, when its tool is
compiled or its server's snapshot is walked; the index of terms to manuals is built once a snapshot,
by the first search that reads it. A manual's vector is made from its region text by a task of the
file system, off every call, and held under the SHA-256 of that text.

```python
facts = manual_facts("count - count the words of a file\\n")
index = build_term_index((Path("/bin/count"),), (facts,))
leg = score_words(index, range(1), ["words"])
```

This module is not public.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs import deadline as vfs_deadline
from vfs.models import SearchHit, SearchRegion
from vfs.models.lexical import idf, term_weight, tokenize
from vfs.models.vector import cosine_topk
from vfs.models.vector_codec import pack_vector
from vfs.offload import MEASURE_OFFLOAD_ITEMS, call_offloaded, offload_pool
from vfs.pattern_matching.grep import split_lines
from vfs.results import ErrorKind, Ranking, ResultError, Severity, classified
from vfs.results.preview import select_preview
from vfs.storage.ranking import SCORE_DECIMALS, Convex, min_max, unit_cosine

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Iterable, Mapping, Sequence

    from vfs.embedding.provider import EmbeddingProvider
    from vfs.paths import Path

TOOL_REGION_BYTES: Final = 4096
"""The most bytes of a manual a hit carries and a vector is made from, cut at a line end."""

MCP_EMBED_MANUALS: Final = 4096
"""The most distinct region texts of one connected server that hold a vector."""

MCP_EMBED_FLOOR_MS: Final = 3_600_000
"""The least time between two embeddings of one server's tool, by its name, in milliseconds."""

EMBED_RETRY_FIRST_S: Final = 0.25
"""The wait before a batch is sent again after a provider's first failure, in seconds."""

EMBED_RETRY_LAST_S: Final = 30.0
"""The longest wait between two tries of a provider that keeps failing, in seconds."""

EMBEDDER_SILENT: Final = "the tools were ranked by their words alone; the embedder did not answer"
"""The detail of the record a search carries when the query's vector could not be had."""

_FUSION: Final = Convex()
_log: Final = logging.getLogger(__name__)
_META_FIELDS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes", "executable"})
_HIT_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind", "score", "regions"})


class ManualFacts(NamedTuple):
    """What a manual is ranked by, made once: its term counts and length, its region text and that text's key."""

    counts: Mapping[str, int]
    length: int
    size: int
    region: str
    key: str
    region_terms: frozenset[str]


class WordsLeg(NamedTuple):
    """The words leg over the readable manuals: each scored manual's BM25, and the statistics it was scored on."""

    scores: dict[int, float]
    n_docs: int
    avg_dl: float
    df: dict[str, int]


# ---------------------------------------------------------------------------
# A manual's facts and its region
# ---------------------------------------------------------------------------


def manual_facts(text: str) -> ManualFacts:
    """Count the terms of *text*, a whole manual, and cut its region text."""
    tokens = tokenize(text)
    counts: dict[str, int] = {}
    for token in tokens:
        counts[token] = counts.get(token, 0) + 1
    region = region_text(text)
    key = hashlib.sha256(region.encode("utf-8")).hexdigest()
    return ManualFacts(counts, len(tokens), len(text.encode("utf-8")), region, key, frozenset(tokenize(region)))


def region_text(text: str) -> str:
    """The manual from its first line to the last whole line inside ``TOOL_REGION_BYTES``, or the whole of it."""
    raw = text.encode("utf-8")
    if len(raw) <= TOOL_REGION_BYTES:
        return text
    head = raw[:TOOL_REGION_BYTES]
    end = head.rfind(b"\n")
    # One line longer than the bound is cut at the bound, on a whole character.
    return head[: end + 1].decode("utf-8") if end >= 0 else head.decode("utf-8", errors="ignore")


# ---------------------------------------------------------------------------
# The index of one snapshot
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class PackedVectors:
    """The vectors of one snapshot's manuals as one buffer, for the generation of the store they were read from."""

    generation: int = -1
    store: int = 0
    ids: tuple[int, ...] = ()
    buffer: bytes = b""


@dataclass(frozen=True, slots=True)
class TermIndex:
    """The manuals of one snapshot by position, each term's postings, and the packed vectors read last."""

    paths: tuple[Path, ...]
    facts: tuple[ManualFacts, ...]
    postings: Mapping[str, tuple[int, ...]]
    positions: Mapping[Path, int]
    packed: PackedVectors = field(default_factory=PackedVectors, compare=False)


@dataclass(slots=True)
class IndexCell:
    """Where a snapshot keeps its term index once a search has built it."""

    index: TermIndex | None = None


def build_term_index(paths: Sequence[Path], facts: Sequence[ManualFacts]) -> TermIndex:
    """The postings of every manual of a snapshot: for each term, the positions of the manuals that hold it."""
    postings: dict[str, list[int]] = {}
    for position, fact in enumerate(facts):
        for term in fact.counts:
            postings.setdefault(term, []).append(position)
    frozen = {term: tuple(held) for term, held in postings.items()}
    return TermIndex(tuple(paths), tuple(facts), frozen, {path: position for position, path in enumerate(paths)})


async def term_index(cell: IndexCell, manuals: Callable[[], tuple[Sequence[Path], Sequence[ManualFacts]]]) -> TermIndex:
    """The index *cell* keeps, built from *manuals* by the first search, in one hop where it is large.

    Two searches that start together on a new snapshot may each build it; the second's is dropped.
    """
    if cell.index is not None:
        return cell.index
    paths, facts = manuals()
    if len(facts) >= MEASURE_OFFLOAD_ITEMS:
        built = await call_offloaded(offload_pool(), lambda: build_term_index(paths, facts))
    else:
        built = build_term_index(paths, facts)
    if cell.index is None:
        cell.index = built
    return cell.index


# ---------------------------------------------------------------------------
# The two legs and their fusion
# ---------------------------------------------------------------------------


def score_words(index: TermIndex, readable: Iterable[int], terms: Sequence[str]) -> WordsLeg:
    """BM25 of the query's distinct *terms* over the *readable* manuals, by the formula the lexical index uses."""
    kept = set(readable)
    n_docs = len(kept)
    avg_dl = sum(index.facts[position].length for position in kept) / n_docs if n_docs else 0.0
    df: dict[str, int] = {}
    held: dict[str, list[int]] = {}
    for term in dict.fromkeys(terms):
        positions = [position for position in index.postings.get(term, ()) if position in kept]
        df[term] = len(positions)
        held[term] = positions
    scores: dict[int, float] = {}
    for term, positions in held.items():
        weight = idf(df[term], n_docs)
        for position in positions:
            fact = index.facts[position]
            gained = term_weight(fact.counts[term], fact.length, avg_dl, weight)
            scores[position] = scores.get(position, 0.0) + gained
    return WordsLeg(scores, n_docs, avg_dl, df)


def score_vectors(
    query: Sequence[float], ids: Sequence[int], buffer: bytes, readable: Collection[int], *, depth: int
) -> dict[int, float]:
    """The readable manuals nearest *query*, in the kernel's order, to *depth*, each scored by ``unit_cosine``.

    Every vector of the head is scored in one call, and a hidden manual's score is dropped.
    """
    if not ids:
        return {}
    scores: dict[int, float] = {}
    for position, cosine in cosine_topk(query, ids, buffer, len(ids)):
        if position not in readable:
            continue
        scores[position] = unit_cosine(cosine)
        if len(scores) >= depth:
            break
    return scores


def fuse_legs(words: Mapping[int, float], vectors: Mapping[int, float] | None) -> dict[int, float]:
    """The words leg scaled by its range, fused with the vector leg by the even split, scaled and rounded."""
    legs: dict[str, Mapping[int, float]] = {"lexical": min_max(words)}
    if vectors is not None:
        legs["vector"] = vectors
    return {key: round(score, SCORE_DECIMALS) for key, score in min_max(_FUSION.fuse(legs)).items()}


def unit_vector(values: Sequence[float]) -> list[float]:
    """*values* scaled to unit length; a vector of length zero has no direction and raises ``ValueError``."""
    norm = math.sqrt(sum(value * value for value in values))
    if norm == 0.0 or not math.isfinite(norm):
        msg = "an embedding of length zero has no direction"
        raise ValueError(msg)
    return [value / norm for value in values]


# ---------------------------------------------------------------------------
# The hit
# ---------------------------------------------------------------------------


def manual_hit(
    path: Path,
    facts: ManualFacts,
    score: float,
    terms: Sequence[str],
    *,
    executable: bool,
    columns: Collection[str] | None,
) -> SearchHit:
    """The manual's row at *path* with *score* and one region, its region text, carrying the query's preview."""
    preview = select_preview(facts.region, 1, terms)
    region = SearchRegion(
        start=1,
        end=max(1, len(split_lines(facts.region))),
        score=score,
        content=facts.region,
        preview=preview.text,
        preview_start=preview.start,
        preview_end=preview.end,
    )
    available: dict[str, Any] = {
        "source": "text",
        "mime_type": "text/plain",
        "size_bytes": facts.size,
        "executable": executable,
    }
    chosen = available if columns is None else {name: value for name, value in available.items() if name in columns}
    populated = _HIT_FIELDS | frozenset(chosen)
    return SearchHit.model_validate(
        {"path": path, "kind": "file", **chosen, "score": score, "regions": (region,), "populated": populated}
    )


# ---------------------------------------------------------------------------
# The vectors held by their text
# ---------------------------------------------------------------------------


class ManualVectors:
    """The vectors of manuals made by one provider, each held under its region text's key, and the task that makes them.

    A text with no vector is embedded by one task, started by a search, in batches inside the provider's
    caps. A batch that raises leaves its texts with none, logs one ``WARNING`` for a run of failures, and
    sets an instant before which no batch is sent, 250 ms doubling to 30 s; no timer runs, and the next
    search at or after the instant starts the task again. *clock* reads seconds, by default on the clock
    the deadlines read.
    """

    def __init__(self, provider: EmbeddingProvider, *, clock: Callable[[], float] | None = None) -> None:
        self.provider = provider
        self.generation = 0
        self._held: dict[str, bytes] = {}
        self._clock = _now if clock is None else clock
        self._task: asyncio.Task[None] | None = None
        self._retry_at = 0.0
        self._backoff = 0.0
        self._kept_for: TermIndex | None = None
        self.ran = False

    def held(self, key: str) -> bytes | None:
        """The packed unit vector held for the region text whose key is *key*, or ``None``."""
        return self._held.get(key)

    def __len__(self) -> int:
        return len(self._held)

    def keep(self, keys: Collection[str]) -> None:
        """Drop every vector whose key is not in *keys*, the region texts the snapshot in use names."""
        dropped = [key for key in self._held if key not in keys]
        for key in dropped:
            del self._held[key]
        if dropped:
            self.generation += 1

    def keep_for(self, index: TermIndex) -> None:
        """Drop, once a snapshot, every vector no manual of *index* names: those of a snapshot swapped out."""
        if self._kept_for is not index:
            self._kept_for = index
            self.keep({fact.key for fact in index.facts})

    def want(self, pending: Callable[[], Mapping[str, str]]) -> None:
        """Start the task that embeds the texts *pending* names, unless it runs or the provider's wait is not over."""
        if self._task is not None and not self._task.done():
            return
        if self._clock() < self._retry_at:
            return
        self.ran = True
        self._task = asyncio.get_running_loop().create_task(self._embed(pending))

    def swapped(self, pending: Callable[[], Mapping[str, str]]) -> None:
        """Start the task for a snapshot swapped in, where the task has run before and a loop runs this call."""
        if not self.ran:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        self.want(pending)

    async def settled(self) -> None:
        """Wait for the task that runs, if one does."""
        if self._task is not None:
            await asyncio.shield(self._task)

    def cancel(self) -> None:
        """Cancel the task that runs, if one does."""
        if self._task is not None:
            self._task.cancel()

    async def _embed(self, pending: Callable[[], Mapping[str, str]]) -> None:
        texts = {key: text for key, text in pending().items() if key not in self._held}
        for batch in _batches(self.provider, texts):
            try:
                embedded = await self.provider.embed_documents([text for _key, text in batch])
                if len(embedded.vectors) != len(batch):
                    msg = f"{len(embedded.vectors)} vectors for {len(batch)} texts"
                    raise ValueError(msg)
                packed = [pack_vector(unit_vector(_dimensioned(self.provider, vector))) for vector in embedded.vectors]
            except Exception as exc:
                self._failed(exc)
                return
            for (key, _text), vector in zip(batch, packed, strict=True):
                self._held[key] = vector
            self.generation += 1
        self._backoff = 0.0

    def _failed(self, exc: Exception) -> None:
        if self._backoff == 0.0:
            _log.warning(
                "the tool embedder failed (%s); manuals are ranked by their words until it answers", type(exc).__name__
            )
            self._backoff = EMBED_RETRY_FIRST_S
        else:
            self._backoff = min(self._backoff * 2, EMBED_RETRY_LAST_S)
        self._retry_at = self._clock() + self._backoff


class QueryVector:
    """The query's one vector for every head a search reaches, embedded once, under the wall a search's stage has."""

    def __init__(self, provider: EmbeddingProvider, query: str) -> None:
        self._provider = provider
        self._query = query
        self._task: asyncio.Task[list[float] | None] | None = None

    async def get(self) -> list[float] | None:
        """The query's unit vector, or ``None`` where the embedding raised or the wall passed."""
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._embed())
        return await asyncio.shield(self._task)

    async def _embed(self) -> list[float] | None:
        try:
            vector = await asyncio.wait_for(self._provider.embed_query(self._query), vfs_deadline.WALL_TIME_BUDGET)
            return unit_vector(_dimensioned(self._provider, vector))
        except Exception:
            return None


# ---------------------------------------------------------------------------
# One head's answer
# ---------------------------------------------------------------------------


class _Scored(NamedTuple):
    """The two legs of one head's search, the fused scores, and the order the head answers in."""

    words: WordsLeg
    near: dict[int, float] | None
    fused: dict[int, float]
    order: list[int]


class HeadSearch(NamedTuple):
    """What one search hands a head: the query, how deep it is asked, whether it is merged, and the shared vectors."""

    query: str
    depth: int
    merged: bool
    columns: frozenset[str] | None
    query_vector: QueryVector | None


async def rank_manuals(
    index: TermIndex,
    readable: Mapping[int, bool],
    search: HeadSearch,
    *,
    vectors: ManualVectors | None,
    pending: Callable[[], Mapping[str, str]],
    errors: Sequence[ResultError] = (),
) -> Ranking:
    """Rank the *readable* manuals of *index*, each mapped to whether its caller may run it, for *search*.

    Where *vectors* is given, a readable manual with no vector starts the task that embeds *pending*, and
    the query is embedded once where a readable manual holds one. The legs are scored in one hop to the
    pool where the readable manuals number ``MEASURE_OFFLOAD_ITEMS`` or more.
    """
    terms = list(dict.fromkeys(tokenize(search.query)))
    records = list(errors)
    query_vector: list[float] | None = None
    unembedded = 0
    if vectors is not None:
        unembedded = sum(1 for position in readable if vectors.held(index.facts[position].key) is None)
        if unembedded:
            vectors.want(pending)
        if unembedded < len(readable) and search.query_vector is not None:
            query_vector = await search.query_vector.get()
            if query_vector is None:
                records.append(_embedder_silent())

    def _score() -> _Scored:
        words = score_words(index, readable, terms)
        best = dict(sorted(words.scores.items(), key=lambda item: (-item[1], index.paths[item[0]]))[: search.depth])
        near = None
        if query_vector is not None and vectors is not None:
            packed = _packed(index, vectors)
            near = score_vectors(query_vector, packed.ids, packed.buffer, readable, depth=search.depth)
        fused = fuse_legs(best, near)
        return _Scored(words, near, fused, _ordered(index, fused, terms, merged=search.merged)[: search.depth])

    scored = await call_offloaded(offload_pool(), _score) if len(readable) >= MEASURE_OFFLOAD_ITEMS else _score()
    words, near = scored.words, scored.near
    rows = tuple(
        manual_hit(
            index.paths[position],
            index.facts[position],
            scored.fused[position],
            terms,
            executable=readable[position],
            columns=search.columns,
        )
        for position in scored.order
    )
    present = [term for term in terms if words.df.get(term)]
    stats = {
        "n_docs": words.n_docs,
        "avg_dl": words.avg_dl,
        "terms": {term: {"df": words.df[term], "idf": idf(words.df[term], words.n_docs)} for term in present},
    }
    legs: dict[str, Any] = {
        "lexical": {"hits": len(words.scores), "terms": present},
        "vector": None
        if vectors is None
        else {
            "model": vectors.provider.model_id,
            "hits": None if near is None else len(near),
            "unembedded": unembedded,
        },
        "fusion": repr(_FUSION),
        "fused": "client",
    }
    return Ranking(ops=("search",), rows=rows, errors=records, lexical_stats=stats, legs=legs)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _now() -> float:
    """Read the clock the deadlines read."""
    instant = vfs_deadline.Deadline.after(0.0).at
    assert instant is not None
    return instant


def _embedder_silent() -> ResultError:
    return classified(ErrorKind.unavailable, severity=Severity.warning, detail=EMBEDDER_SILENT)


def _ordered(index: TermIndex, fused: Mapping[int, float], terms: Sequence[str], *, merged: bool) -> list[int]:
    """The fused manuals best first and then by path; for a merge, those whose region holds a query term first."""
    wanted = frozenset(terms)

    def key(position: int) -> tuple[bool, float, Path]:
        shares = bool(index.facts[position].region_terms & wanted)
        return (merged and not shares, -fused[position], index.paths[position])

    return sorted(fused, key=key)


def _packed(index: TermIndex, vectors: ManualVectors) -> PackedVectors:
    """The held vectors of *index*'s manuals as one buffer, read again only when the store has changed."""
    packed = index.packed
    if packed.generation == vectors.generation and packed.store == id(vectors):
        return packed
    ids: list[int] = []
    parts: list[bytes] = []
    for position, fact in enumerate(index.facts):
        vector = vectors.held(fact.key)
        if vector is not None:
            ids.append(position)
            parts.append(vector)
    packed.generation, packed.store, packed.ids, packed.buffer = (
        vectors.generation,
        id(vectors),
        tuple(ids),
        b"".join(parts),
    )
    return packed


def _dimensioned(provider: EmbeddingProvider, vector: Sequence[float]) -> list[float]:
    """*vector* as floats, refused with ``ValueError`` when it is not of the provider's dimension."""
    if len(vector) != provider.dimension:
        msg = f"a vector of {len(vector)} components from a provider of {provider.dimension}"
        raise ValueError(msg)
    return [float(value) for value in vector]


def _batches(provider: EmbeddingProvider, texts: Mapping[str, str]) -> list[list[tuple[str, str]]]:
    """*texts* in batches inside the provider's caps, each text cut to its input cap."""
    batches: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    tokens = 0
    for key, text in texts.items():
        cut = _cut(provider, text)
        cost = provider.estimate_tokens(cut)
        full = len(current) >= provider.max_batch_inputs or (
            provider.max_batch_tokens is not None and tokens + cost > provider.max_batch_tokens
        )
        if current and full:
            batches.append(current)
            current, tokens = [], 0
        current.append((key, cut))
        tokens += cost
    if current:
        batches.append(current)
    return batches


def _cut(provider: EmbeddingProvider, text: str) -> str:
    """*text* cut to the longest head the provider's estimate keeps inside its input cap."""
    cap = provider.max_input_tokens
    if cap is None or provider.estimate_tokens(text) <= cap:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if provider.estimate_tokens(text[:middle]) <= cap:
            low = middle
        else:
            high = middle - 1
    return text[:low]
