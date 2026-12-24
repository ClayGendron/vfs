"""Ranked search over tool manuals: the words leg, the vector leg, their fusion, and the hits.

A connected server's tool is no row of a storage, so nothing chunks its manual, embeds it or posts its
terms. The head of the root at ``/mcp`` ranks the manuals it holds here, in the process, and hands the
kernel's merge one answer of its own beside the mounts'; a manual at ``/bin`` is a file of the root
storage and is ranked by its index. A manual's term counts are made once, when its server's snapshot
is walked, with the index of terms to manuals. A manual's vector is made from its region text by a
task of the file system, off every call, and held under the SHA-256 of that text.

This ranking in the process stands in for the storage's index. It goes once the manuals of connected
servers are stored as entries of the root storage, as those at ``/bin`` are, and ranked with them.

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
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, NamedTuple, TypeVar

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
"""The most distinct region texts of one connected server that hold a vector, and the most sent in one floor."""

MCP_EMBED_FLOOR_MS: Final = 3_600_000
"""The least time between two embeddings of one server's tool, by its name, in milliseconds."""

EMBED_RETRY_FIRST_S: Final = 0.25
"""The wait before a batch is sent again after a provider's first failure, in seconds."""

EMBED_RETRY_LAST_S: Final = 30.0
"""The longest wait between two tries of a provider that keeps failing, and the wait of a refused text, in seconds."""

EMBED_TIMEOUT_SECONDS: Final = 120.0
"""One provider request's wall, as the storage's embed pass sets it; a request that does not return is a failed one."""

EMBED_CANARY: Final = "vfs embedding canary"
"""The fixed text sent once before a run's first refusal is held against its text: refused too, the provider fails."""

SEARCH_WALL_HINT: Final = "narrow the globs to judge fewer tool paths"
"""The hint of the truncation a search carries when the wall cut short the judging of its filters at a head's tools."""

EMBEDDER_SILENT: Final = "the tools were ranked by their words alone; the embedder did not answer"
"""The detail of the record a search carries when the query's vector could not be had."""

K = TypeVar("K")
_FUSION: Final = Convex()
_log: Final = logging.getLogger(__name__)
_INPUT_REFUSAL_STATUSES: Final = frozenset({400, 413, 422})
_META_FIELDS: Final[frozenset[str]] = frozenset({"source", "mime_type", "size_bytes", "executable"})
_HIT_FIELDS: Final[frozenset[str]] = frozenset({"path", "kind", "score", "regions", "region_count"})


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


Doc = tuple[int, int]
"""A manual of a ranking over several snapshots: the snapshot's place among them, and the manual's place in it."""


class _DocsWords(NamedTuple):
    """The words leg over the readable manuals of several snapshots, keyed by :data:`Doc`."""

    scores: dict[Doc, float]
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


@dataclass(frozen=True, slots=True)
class PackedVectors:
    """The vectors of one snapshot's manuals as one buffer, for the generation of the store they were read from."""

    generation: int = -1
    store: int = 0
    ids: tuple[int, ...] = ()
    buffer: bytes = b""


@dataclass(slots=True)
class PackedCell:
    """Where an index keeps the packed vectors read last: replaced whole, so a reader holds one state or the next."""

    held: PackedVectors = field(default_factory=PackedVectors)


@dataclass(frozen=True, slots=True)
class TermIndex:
    """The manuals of one snapshot by position, each term's postings, and the packed vectors read last."""

    paths: tuple[Path, ...]
    facts: tuple[ManualFacts, ...]
    postings: Mapping[str, tuple[int, ...]]
    positions: Mapping[Path, int]
    packed: PackedCell = field(default_factory=PackedCell, compare=False)


@dataclass(slots=True)
class IndexCell:
    """Where a snapshot keeps its term index once a search has built it, and the count of its texts held back."""

    index: TermIndex | None = None
    held_back: int = 0


def build_term_index(paths: Sequence[Path], facts: Sequence[ManualFacts]) -> TermIndex:
    """The postings of every manual of a snapshot: for each term, the positions of the manuals that hold it."""
    postings: dict[str, list[int]] = {}
    for position, fact in enumerate(facts):
        for term in fact.counts:
            postings.setdefault(term, []).append(position)
    frozen = {term: tuple(held) for term, held in postings.items()}
    return TermIndex(tuple(paths), tuple(facts), frozen, {path: position for position, path in enumerate(paths)})


# ---------------------------------------------------------------------------
# The two legs and their fusion
# ---------------------------------------------------------------------------


def score_words(index: TermIndex, readable: Iterable[int], terms: Sequence[str]) -> WordsLeg:
    """BM25 of the query's distinct *terms* over the *readable* manuals, by the formula the lexical index uses."""
    over = _words_over([(index, set(readable))], terms)
    return WordsLeg({position: score for (_part, position), score in over.scores.items()}, *over[1:])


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


def fuse_legs(words: Mapping[K, float], vectors: Mapping[K, float] | None) -> dict[K, float]:
    """The words leg scaled by its range, fused with the vector leg by the even split, scaled and rounded."""
    legs: dict[str, Mapping[K, float]] = {"lexical": min_max(words)}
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
    ranked = {"score": score, "regions": (region,), "region_count": 1}
    return SearchHit.model_validate({"path": path, "kind": "file", **chosen, **ranked, "populated": populated})


# ---------------------------------------------------------------------------
# The vectors held by their text
# ---------------------------------------------------------------------------


class ManualVectors:
    """The vectors of manuals made by one provider, each held under its region text's key, and the task that makes them.

    A text with no vector is embedded by one task, started by a search, in batches inside the provider's
    caps. A batch that raises, or does not return within ``EMBED_TIMEOUT_SECONDS``, leaves its texts with
    none, logs one ``WARNING`` for a run of failures, and sets an instant before which no batch is sent,
    250 ms doubling to 30 s until a batch succeeds; no timer runs, and the next search at or after the
    instant starts the task again.

    A batch the provider refuses for its input, an HTTP 400, 413 or 422 with no ``Retry-After``, is halved
    until its other texts are embedded. A text refused alone is skipped, with one ``WARNING`` a run, and is
    not sent again for 30 s. Where a run has had no answer yet, one fixed text is sent first: a provider
    that refuses that too is failing, and no text is held to blame.

    *clock* reads seconds, by default on the clock the deadlines read; *on_answered* is told each key a
    vector is held under and each key whose text was refused.
    """

    def __init__(
        self,
        provider: EmbeddingProvider,
        *,
        clock: Callable[[], float] | None = None,
        on_answered: Callable[[str], None] | None = None,
    ) -> None:
        self.provider = provider
        self._on_answered = on_answered
        self.generation = 0
        self._held: dict[str, bytes] = {}
        self._clock = _now if clock is None else clock
        self._task: asyncio.Task[None] | None = None
        self._retry_at = 0.0
        self._backoff = 0.0
        self._refused_until: dict[str, float] = {}
        self._kept_for: TermIndex | None = None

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
        self._task = asyncio.get_running_loop().create_task(self._embed(pending))

    async def settled(self) -> None:
        """Wait for the task that runs, if one does."""
        if self._task is not None:
            await asyncio.shield(self._task)

    def cancel(self) -> None:
        """Cancel the task that runs, if one does."""
        if self._task is not None:
            self._task.cancel()

    async def _embed(self, pending: Callable[[], Mapping[str, str]]) -> None:
        now = self._clock()
        self._refused_until = {key: until for key, until in self._refused_until.items() if now < until}
        texts = {
            key: text for key, text in pending().items() if key not in self._held and key not in self._refused_until
        }
        try:
            batches = deque(_batches(self.provider, texts))
        except Exception as exc:
            self._failed(exc)
            return
        answers = refused = False
        while batches:
            batch = batches.popleft()
            try:
                packed = await self._packed_vectors([text for _key, text in batch])
            except Exception as exc:
                if not _input_refusal(exc):
                    self._failed(exc)
                    return
                if len(batch) > 1:
                    middle = len(batch) // 2
                    batches.extendleft((batch[middle:], batch[:middle]))
                    continue
                if not answers and not await self._answers():
                    self._failed(exc)
                    return
                if not refused:
                    _log.warning(
                        "the tool embedder refused a manual (%s); it is ranked by its words", type(exc).__name__
                    )
                answers = refused = True
                [(key, _text)] = batch
                self._refused_until[key] = self._clock() + EMBED_RETRY_LAST_S
                self._answered(key)
                continue
            for (key, _text), vector in zip(batch, packed, strict=True):
                self._held[key] = vector
                self._answered(key)
            self.generation += 1
            self._backoff = 0.0
            answers = True

    async def _packed_vectors(self, texts: Sequence[str]) -> list[bytes]:
        """The packed unit vector of each of *texts*, made by one request under its wall."""
        embedded = await asyncio.wait_for(self.provider.embed_documents(texts), EMBED_TIMEOUT_SECONDS)
        if len(embedded.vectors) != len(texts):
            msg = f"{len(embedded.vectors)} vectors for {len(texts)} texts"
            raise ValueError(msg)
        return [pack_vector(unit_vector(_dimensioned(self.provider, vector))) for vector in embedded.vectors]

    async def _answers(self) -> bool:
        """Whether the provider embeds a fixed short text, so that what it refused was the text it was sent."""
        try:
            await self._packed_vectors([EMBED_CANARY])
        except Exception:
            return False
        return True

    def _answered(self, key: str) -> None:
        if self._on_answered is not None:
            self._on_answered(key)

    def _failed(self, exc: Exception) -> None:
        if self._backoff == 0.0:
            _log.warning(
                "the tool embedder failed (%s); manuals are ranked by their words until it answers", type(exc).__name__
            )
            self._backoff = EMBED_RETRY_FIRST_S
        else:
            self._backoff = min(self._backoff * 2, EMBED_RETRY_LAST_S)
        self._retry_at = self._clock() + self._backoff


class ServerBudget:
    """What one connected server's manuals may cost the embedder: at most ``MCP_EMBED_MANUALS`` texts held,
    as many sent within one ``MCP_EMBED_FLOOR_MS``, and a tool whose text changed embedded again no sooner
    than that after its name was. A name older than the floor is forgotten.

    A text counts as sent once the embedder has embedded it or refused it. A request that failed whole
    counts for none of its texts: the provider's own wait bounds how often it is made.

    A text held back is counted, and a ``WARNING`` that names the server and the count is logged each time
    the count of one snapshot's texts held back changes to one that is not zero; it carries no text the
    server sent.
    """

    def __init__(
        self,
        server: str,
        provider: EmbeddingProvider,
        *,
        limit: int = MCP_EMBED_MANUALS,
        floor_ms: int = MCP_EMBED_FLOOR_MS,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.server = server
        self._limit = limit
        self._floor_s = floor_ms / 1000.0
        self._clock = _now if clock is None else clock
        self._sent: dict[str, str] = {}
        self._embedded_at: dict[str, float] = {}
        self.vectors = ManualVectors(provider, clock=clock, on_answered=self._answered)

    def pending(self, tools: Sequence[tuple[str, ManualFacts]], cell: IndexCell) -> dict[str, str]:
        """The region texts of *tools*, each a name and its facts, that may be embedded now.

        *cell* is the snapshot's, which keeps the count of its texts held back last.
        """
        out: dict[str, str] = {}
        skipped = 0
        now = self._clock()
        self._embedded_at = {name: at for name, at in self._embedded_at.items() if now < at + self._floor_s}
        # What an earlier run was given and never answered is asked for anew here.
        self._sent = {}
        # A name is embedded once a floor, so the names kept are the texts sent within it.
        spent = max(len(self.vectors), len(self._embedded_at))
        for name, facts in tools:
            if facts.key in out or self.vectors.held(facts.key) is not None:
                continue
            if name in self._embedded_at or spent + len(out) >= self._limit:
                skipped += 1
                continue
            out[facts.key] = facts.region
            self._sent[facts.key] = name
        if skipped != cell.held_back and skipped:
            _log.warning(
                "%d tool manuals of the server %s were not embedded; they are ranked by words", skipped, self.server
            )
        cell.held_back = skipped
        return out

    def _answered(self, key: str) -> None:
        name = self._sent.pop(key, None)
        if name is not None:
            self._embedded_at[name] = self._clock()


class QueryVector:
    """The query's one vector for every head a search reaches, embedded once, under the wall a search's stage has.

    The embedding is cancelled once every head that waits on it is cancelled, so a cancelled search
    leaves no request to the provider open behind it.
    """

    def __init__(self, provider: EmbeddingProvider, query: str) -> None:
        self._provider = provider
        self._query = query
        self._task: asyncio.Task[list[float] | None] | None = None
        self._waiting = 0

    async def get(self) -> list[float] | None:
        """The query's unit vector, or ``None`` where the embedding raised or the wall passed."""
        if self._task is None or self._task.cancelled():
            self._task = asyncio.get_running_loop().create_task(self._embed())
        task = self._task
        self._waiting += 1
        try:
            return await asyncio.shield(task)
        finally:
            self._waiting -= 1
            if not self._waiting and not task.done():
                task.cancel()
                self._task = None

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

    words: _DocsWords
    near: dict[Doc, float] | None
    fused: dict[Doc, float]
    order: list[Doc]


class HeadSearch(NamedTuple):
    """What one search hands a head: the query, how deep it is asked, whether it is merged, and the shared vectors."""

    query: str
    depth: int
    merged: bool
    columns: frozenset[str] | None
    query_vector: QueryVector | None


class ManualPart(NamedTuple):
    """One snapshot a search ranks: its index, its readable manuals each mapped to whether the caller may run
    it, the vectors held for its texts, and the texts it would have embedded."""

    index: TermIndex
    readable: Mapping[int, bool]
    vectors: ManualVectors | None
    pending: Callable[[], Mapping[str, str]]


async def rank_parts(parts: Sequence[ManualPart], search: HeadSearch, *, errors: Sequence[ResultError] = ()) -> Ranking:
    """Rank the readable manuals of every snapshot of *parts* as one corpus, for *search*.

    The words leg's statistics are of every readable manual of every part. A part whose readable manual
    holds no vector starts the task that embeds its pending texts, and the query is embedded once where a
    readable manual holds one. Each part's vectors are scored by the kernel and the nearest kept across
    the parts. The legs are scored in one hop to the pool where the readable manuals number
    ``MEASURE_OFFLOAD_ITEMS`` or more.
    """
    terms = list(dict.fromkeys(tokenize(search.query)))
    records = list(errors)
    query_vector: list[float] | None = None
    unembedded = 0
    held_any = False
    stores = [part.vectors for part in parts if part.vectors is not None]
    for part in parts:
        if part.vectors is None:
            continue
        missing = sum(1 for position in part.readable if part.vectors.held(part.index.facts[position].key) is None)
        unembedded += missing
        held_any = held_any or missing < len(part.readable)
        if missing:
            part.vectors.want(part.pending)
    if held_any and search.query_vector is not None:
        query_vector = await search.query_vector.get()
        if query_vector is None:
            records.append(_embedder_silent())
    total = sum(len(part.readable) for part in parts)

    def path_of(doc: Doc) -> Path:
        return parts[doc[0]].index.paths[doc[1]]

    def _score() -> _Scored:
        words = _words_over([(part.index, part.readable) for part in parts], terms)
        best = dict(sorted(words.scores.items(), key=lambda item: (-item[1], path_of(item[0])))[: search.depth])
        near = None
        if query_vector is not None:
            near = _nearest(parts, query_vector, search.depth, path_of)
        fused = fuse_legs(best, near)
        return _Scored(words, near, fused, _ordered(parts, fused, terms, merged=search.merged)[: search.depth])

    scored = await call_offloaded(offload_pool(), _score) if total >= MEASURE_OFFLOAD_ITEMS else _score()
    words, near = scored.words, scored.near
    rows = tuple(
        manual_hit(
            path_of(doc),
            parts[doc[0]].index.facts[doc[1]],
            scored.fused[doc],
            terms,
            executable=parts[doc[0]].readable[doc[1]],
            columns=search.columns,
        )
        for doc in scored.order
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
        if not stores
        else {
            "model": stores[0].provider.model_id,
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


def _ordered(
    parts: Sequence[ManualPart], fused: Mapping[Doc, float], terms: Sequence[str], *, merged: bool
) -> list[Doc]:
    """The fused manuals best first and then by path; for a merge, those whose region holds a query term first."""
    wanted = frozenset(terms)

    def key(doc: Doc) -> tuple[bool, float, Path]:
        index = parts[doc[0]].index
        shares = bool(index.facts[doc[1]].region_terms & wanted)
        return (merged and not shares, -fused[doc], index.paths[doc[1]])

    return sorted(fused, key=key)


def _words_over(parts: Sequence[tuple[TermIndex, Collection[int]]], terms: Sequence[str]) -> _DocsWords:
    """BM25 of *terms* over the readable manuals of every part, with one set of statistics for them all."""
    n_docs = sum(len(readable) for _index, readable in parts)
    lengths = sum(index.facts[position].length for index, readable in parts for position in readable)
    avg_dl = lengths / n_docs if n_docs else 0.0
    df: dict[str, int] = {}
    held: dict[str, list[Doc]] = {}
    for term in dict.fromkeys(terms):
        docs = [
            (part, position)
            for part, (index, readable) in enumerate(parts)
            for position in index.postings.get(term, ())
            if position in readable
        ]
        df[term] = len(docs)
        held[term] = docs
    scores: dict[Doc, float] = {}
    for term, docs in held.items():
        weight = idf(df[term], n_docs)
        for doc in docs:
            fact = parts[doc[0]][0].facts[doc[1]]
            scores[doc] = scores.get(doc, 0.0) + term_weight(fact.counts[term], fact.length, avg_dl, weight)
    return _DocsWords(scores, n_docs, avg_dl, df)


def _nearest(
    parts: Sequence[ManualPart], query: Sequence[float], depth: int, path_of: Callable[[Doc], Path]
) -> dict[Doc, float]:
    """The readable manuals nearest *query* across *parts*, each part scored by the kernel, the best *depth* kept."""
    near: dict[Doc, float] = {}
    for number, part in enumerate(parts):
        if part.vectors is None:
            continue
        packed = _packed(part.index, part.vectors)
        scored = score_vectors(query, packed.ids, packed.buffer, part.readable, depth=depth)
        near.update({(number, position): score for position, score in scored.items()})
    return dict(sorted(near.items(), key=lambda item: (-item[1], path_of(item[0])))[:depth])


def _packed(index: TermIndex, vectors: ManualVectors) -> PackedVectors:
    """The held vectors of *index*'s manuals as one buffer, read again only when the store has changed.

    It may run on a pool's thread beside the loop that lands a batch, so the store's generation is read
    first: a batch that lands during the read leaves the buffer behind the store, and it is read again.
    Other threads may read the index meanwhile, so the new state is made whole and published by one assignment.
    """
    packed = index.packed.held
    generation = vectors.generation
    if packed.generation == generation and packed.store == id(vectors):
        return packed
    ids: list[int] = []
    parts: list[bytes] = []
    for position, fact in enumerate(index.facts):
        vector = vectors.held(fact.key)
        if vector is not None:
            ids.append(position)
            parts.append(vector)
    index.packed.held = made = PackedVectors(generation, id(vectors), tuple(ids), b"".join(parts))
    return made


def _dimensioned(provider: EmbeddingProvider, vector: Sequence[float]) -> list[float]:
    """*vector* as floats, refused with ``ValueError`` when it is not of the provider's dimension."""
    if len(vector) != provider.dimension:
        msg = f"a vector of {len(vector)} components from a provider of {provider.dimension}"
        raise ValueError(msg)
    return [float(value) for value in vector]


def _input_refusal(exc: Exception) -> bool:
    """Whether the provider refused the batch's input, by the rule of the storage's embed pass."""
    response = getattr(exc, "response", None)
    status = getattr(exc, "status_code", None) or getattr(response, "status_code", None)
    headers = getattr(response, "headers", None) or {}
    waits = headers.get("retry-after-ms") or headers.get("retry-after")
    return status in _INPUT_REFUSAL_STATUSES and not waits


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
