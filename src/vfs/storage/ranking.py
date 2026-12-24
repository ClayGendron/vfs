"""Ranking seams — how a mount fuses its legs into one list, declared on the Storage.

A ``search`` answer is one ranked list of entries. Inside a mount it is
built from *legs* — the vector leg's cosine-ranked entries, the lexical
leg's BM25-ranked entries — each already **aggregated to entries** (the
best chunk speaks for its entry) and **normalised to the unit interval**
by the law that fits the leg: cosine by its theoretical range
(:func:`unit_cosine`, ``(cos + 1) / 2``), BM25 by min-max over the leg's
candidate union (:func:`min_max`). A :class:`Fusion` combines those
normalised legs; the mount's :class:`Ranker` names which one, declared
at construction and never chosen per call.

```python
ranker = Ranker(fusion=Convex({"vector": 0.4, "lexical": 0.6}))
DatabaseStorage(url=..., embedder=..., ranker=ranker)
```

:class:`Convex` is the reference — ``a * norm(vec) + (1 - a) * norm(lex)``,
the weights renormalised over the legs actually present so a one-leg
mount ranks exactly as that leg. :class:`RRF` is the rank-only floor for
a leg whose score is not comparable, with a small per-leg ``k``. Fusion
is arithmetic over two short lists and runs in Python inside the
backend; the same seam merges nothing across mounts — the router's
cross-mount merge is a different decision.

A file carries every chunk of it that ranks among the best of the answer,
under one total for the whole answer (:func:`chunks_within`).
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from operator import itemgetter
from typing import TYPE_CHECKING, Final, Protocol, TypeVar, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from vfs.models import SearchHit

# What a caller declaring a mount's ranking needs. The rest serves the backend's own search.
__all__ = [
    "RRF",
    "Convex",
    "Fusion",
    "InDegree",
    "Katz",
    "Linear",
    "Log1p",
    "MaxP",
    "Measure",
    "PageRank",
    "PathShape",
    "Ranker",
    "Saturation",
    "Sigmoid",
    "Signal",
    "Transform",
]

K = TypeVar("K")

LEG_NAMES: Final = ("vector", "lexical")
"""The legs a mount may run, in the order the fused score's terms are summed."""

DEFAULT_RRF_K: Final = 10
"""The rank-only floor's per-leg constant — small, for two shallow legs; 60 is the library cargo."""

CHUNK_FACTOR: Final = 6
"""Chunk regions one answer carries at most for each file it was asked for, whichever files hold them."""

SCORE_DECIMALS: Final = 9
"""Rounding applied before ordering — the last-ulp drift between engines never reorders."""

REFINE_GUIDANCE: Final = "narrow the query, add globs or ext filters, or scope with paths"
"""What a truncated ranked answer tells the caller to do next."""

MAX_SMOOTHING: Final = 0.3
"""The ceiling on a signal's hierarchy share ``gamma`` — past it the tree outranks the references."""

MAX_SIGNAL_WEIGHT: Final = 1.0
"""The ceiling on a signal's ``beta``: the factor ``1 + β·t(v)`` never more than doubles a score."""

_SIGNAL_NAME: Final = re.compile(r"[a-z][a-z0-9_]{0,31}")


# ---------------------------------------------------------------------------
# Per-leg normalisation — the one definition each leg's scores enter fusion under
# ---------------------------------------------------------------------------


def unit_cosine(similarity: float) -> float:
    """Cosine similarity on ``[-1, 1]`` mapped to ``[0, 1]`` by its theoretical range."""
    return (similarity + 1.0) / 2.0


def min_max(scores: Mapping[K, float]) -> dict[K, float]:
    """Every score scaled by the mapping's own range; one value alone, or a flat set, scales to 1."""
    if not scores:
        return {}
    low, high = min(scores.values()), max(scores.values())
    span = high - low
    if span == 0.0:
        return dict.fromkeys(scores, 1.0)
    return {key: (score - low) / span for key, score in scores.items()}


# ---------------------------------------------------------------------------
# The seam and its built-ins
# ---------------------------------------------------------------------------


@runtime_checkable
class Fusion(Protocol):
    """Combine normalised per-leg entry scores into one score per entry."""

    def fuse(self, legs: Mapping[str, Mapping[K, float]]) -> dict[K, float]:
        """Fuse *legs* — ``leg name → entry → score in [0, 1]`` — over the union of their entries.

        A leg absent from *legs* did not run; an entry absent from a
        present leg scored nothing there.
        """
        ...


class Convex:
    """The reference fusion: a weighted sum of the legs' normalised scores.

    The weights are renormalised over the legs present, so fusing one
    leg returns that leg unchanged. Every named leg needs a positive
    weight; the default is the even split the harness tunes from.
    """

    __slots__ = ("_weights",)

    def __init__(self, weights: Mapping[str, float] | None = None) -> None:
        given = dict(weights) if weights is not None else dict.fromkeys(LEG_NAMES, 0.5)
        unknown = set(given) - set(LEG_NAMES)
        if unknown:
            msg = f"Convex weights name unknown legs {sorted(unknown)}; the legs are {list(LEG_NAMES)}"
            raise ValueError(msg)
        if any(weight <= 0.0 for weight in given.values()) or not given:
            msg = f"Convex weights must be positive, got {given}"
            raise ValueError(msg)
        self._weights: tuple[tuple[str, float], ...] = tuple((leg, given[leg]) for leg in LEG_NAMES if leg in given)

    @property
    def weights(self) -> dict[str, float]:
        return dict(self._weights)

    def fuse(self, legs: Mapping[str, Mapping[K, float]]) -> dict[K, float]:
        present = [(leg, weight) for leg, weight in self._weights if leg in legs]
        total = sum(weight for _, weight in present)
        fused: dict[K, float] = {}
        for leg, weight in present:
            share = weight / total
            for key, score in legs[leg].items():
                fused[key] = fused.get(key, 0.0) + share * score
        return fused

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Convex) and other._weights == self._weights

    def __hash__(self) -> int:
        return hash(("Convex", self._weights))

    def __repr__(self) -> str:
        return f"Convex({self.weights!r})"


class RRF:
    """Reciprocal rank fusion — the rank-only floor: ``Σ_leg w_leg / (k + rank)``.

    Ranks are 1-based within each leg, ties broken by key so the answer
    is deterministic. *k* is per leg and small by default; weights
    default to one per leg.
    """

    __slots__ = ("_weights", "k")

    def __init__(self, k: int = DEFAULT_RRF_K, weights: Mapping[str, float] | None = None) -> None:
        if k < 1:
            msg = f"RRF k must be at least 1, got {k}"
            raise ValueError(msg)
        given = dict(weights) if weights is not None else dict.fromkeys(LEG_NAMES, 1.0)
        unknown = set(given) - set(LEG_NAMES)
        if unknown:
            msg = f"RRF weights name unknown legs {sorted(unknown)}; the legs are {list(LEG_NAMES)}"
            raise ValueError(msg)
        if any(weight <= 0.0 for weight in given.values()) or not given:
            msg = f"RRF weights must be positive, got {given}"
            raise ValueError(msg)
        self.k = k
        self._weights: tuple[tuple[str, float], ...] = tuple((leg, given[leg]) for leg in LEG_NAMES if leg in given)

    @property
    def weights(self) -> dict[str, float]:
        return dict(self._weights)

    def fuse(self, legs: Mapping[str, Mapping[K, float]]) -> dict[K, float]:
        fused: dict[K, float] = {}
        for leg, weight in self._weights:
            if leg not in legs:
                continue
            ranked = sorted(legs[leg].items(), key=lambda item: (-item[1], _key_order(item[0])))
            for rank, (key, _score) in enumerate(ranked, start=1):
                fused[key] = fused.get(key, 0.0) + weight / (self.k + rank)
        return fused

    def __eq__(self, other: object) -> bool:
        return isinstance(other, RRF) and (other.k, other._weights) == (self.k, self._weights)

    def __hash__(self) -> int:
        return hash(("RRF", self.k, self._weights))

    def __repr__(self) -> str:
        return f"RRF(k={self.k}, weights={self.weights!r})"


class MaxP:
    """A file's score is its best chunk's, and *chunks_per_entry* may bound the chunks it carries.

    With no *chunks_per_entry*, no number is set for a file. A ``search``
    answer then carries at most six regions for each file it was asked
    for, whichever files hold them. Every file keeps its best region, and
    the rest of that total goes to the regions with the highest scores in
    the whole answer, so one file may carry most of them.

    If *chunks_per_entry* is given, no file carries more than that many
    regions, and the total is shared out after that cut. A value below 1
    raises ``ValueError``.
    """

    __slots__ = ("chunks_per_entry",)

    def __init__(self, chunks_per_entry: int | None = None) -> None:
        if chunks_per_entry is not None and chunks_per_entry < 1:
            msg = f"chunks_per_entry must be at least 1, got {chunks_per_entry}"
            raise ValueError(msg)
        self.chunks_per_entry = chunks_per_entry

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MaxP) and other.chunks_per_entry == self.chunks_per_entry

    def __hash__(self) -> int:
        return hash(("MaxP", self.chunks_per_entry))

    def __repr__(self) -> str:
        return f"MaxP(chunks_per_entry={self.chunks_per_entry})"


# ---------------------------------------------------------------------------
# The total — which chunks of the ranked files one answer carries
# ---------------------------------------------------------------------------


def best_first(score: float) -> tuple[bool, float]:
    """The sort key that puts the highest score first and a score that is not a number last."""
    return (True, 0.0) if math.isnan(score) else (False, -score)


def chunks_within(scores: Sequence[Sequence[float]], total: int) -> list[int]:
    """Count the chunks each file keeps so that one answer carries at most *total* of them.

    *scores* holds one sequence a file, best first, and the files are in
    the order of the answer. A file keeps its first chunks, so a count
    names them.

    Every file keeps its best chunk. What is left of *total* goes to the
    remaining chunks with the highest scores in the whole answer. Equal
    scores go to the file ranked higher, then to the chunk earlier in its
    file. If the files that hold a chunk outnumber *total*, each keeps one.
    """
    lengths = [len(held) for held in scores]
    if sum(lengths) <= total:
        return lengths
    kept = [min(1, length) for length in lengths]
    rest = [(best_first(score), at) for at, held in enumerate(scores) for score in held[1:]]
    # The sort is stable, so equal scores stay in the order of the files and of their chunks.
    rest.sort(key=itemgetter(0))
    for _key, at in rest[: max(0, total - sum(kept))]:
        kept[at] += 1
    return kept


def regions_within(rows: Sequence[SearchHit], total: int) -> list[SearchHit]:
    """*rows* with the regions :func:`chunks_within` keeps of them; a row that keeps all is the same row."""
    kept = chunks_within([[region.score for region in row.regions] for row in rows], total)
    return [
        row if count == len(row.regions) else row.model_copy(update={"regions": row.regions[:count]})
        for row, count in zip(rows, kept, strict=True)
    ]


# ---------------------------------------------------------------------------
# Signals — a stored prior per entry, computed at rebuild, read at query time
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class InDegree:
    """Incoming reference edges, counted — the default link measure."""

    def kernel_args(self) -> tuple[str, float, float, int]:
        return ("in_degree", 0.0, 0.0, 1)


@dataclass(frozen=True, slots=True)
class PageRank:
    """Power-iterated PageRank over the reference edges, mean rank one."""

    damping: float = 0.85
    iterations: int = 20

    def __post_init__(self) -> None:
        if not 0.0 < self.damping < 1.0:
            msg = f"PageRank damping must lie in (0, 1), got {self.damping}"
            raise ValueError(msg)
        if self.iterations < 1:
            msg = f"PageRank iterations must be at least 1, got {self.iterations}"
            raise ValueError(msg)

    def kernel_args(self) -> tuple[str, float, float, int]:
        return ("pagerank", self.damping, 0.0, self.iterations)


@dataclass(frozen=True, slots=True)
class Katz:
    """Katz centrality over the reference edges: paths of every length, attenuated by ``alpha``.

    Converges only while ``alpha`` is under the reciprocal of the graph's
    largest eigenvalue; a hub of in-degree ``k`` pushes that bound toward
    ``1/√k``. The iteration count keeps the result finite regardless.
    """

    alpha: float = 0.1
    iterations: int = 20

    def __post_init__(self) -> None:
        if not (self.alpha > 0.0 and math.isfinite(self.alpha)):
            msg = f"Katz alpha must be positive, got {self.alpha}"
            raise ValueError(msg)
        if self.iterations < 1:
            msg = f"Katz iterations must be at least 1, got {self.iterations}"
            raise ValueError(msg)

    def kernel_args(self) -> tuple[str, float, float, int]:
        return ("katz", 0.0, self.alpha, self.iterations)


@dataclass(frozen=True, slots=True)
class PathShape:
    """A file's depth as the measure, min-max scaled; ``sign=-1`` favours the shallow.

    The structural prior kept apart from the link measures: it reads no
    edge and takes no smoothing.
    """

    sign: int = -1

    def __post_init__(self) -> None:
        if self.sign not in (-1, 1):
            msg = f"PathShape sign must be -1 or 1, got {self.sign}"
            raise ValueError(msg)


Measure = InDegree | PageRank | Katz | PathShape
"""What the rebuild phase computes for a signal."""


@dataclass(frozen=True, slots=True)
class Linear:
    """The stored value as it is."""

    def apply(self, value: float) -> float:
        return value


@dataclass(frozen=True, slots=True)
class Log1p:
    """``ln(1 + v)`` — a gentle compression of the top of the range."""

    def apply(self, value: float) -> float:
        return math.log1p(value)


@dataclass(frozen=True, slots=True)
class Saturation:
    """``v / (v + pivot)`` — saturating toward one past the pivot."""

    pivot: float = 0.5

    def __post_init__(self) -> None:
        if not self.pivot > 0.0:
            msg = f"Saturation pivot must be positive, got {self.pivot}"
            raise ValueError(msg)

    def apply(self, value: float) -> float:
        return value / (value + self.pivot)


@dataclass(frozen=True, slots=True)
class Sigmoid:
    """``vᵉ / (vᵉ + pivotᵉ)`` — a switch around the pivot, steeper with the exponent."""

    pivot: float = 0.5
    exponent: float = 2.0

    def __post_init__(self) -> None:
        if not self.pivot > 0.0 or not self.exponent > 0.0:
            msg = f"Sigmoid pivot and exponent must be positive, got {self.pivot} and {self.exponent}"
            raise ValueError(msg)

    def apply(self, value: float) -> float:
        raised = value**self.exponent
        return raised / (raised + self.pivot**self.exponent)


Transform = Linear | Log1p | Saturation | Sigmoid
"""How a stored value in ``[0, 1]`` shapes the query-time factor ``1 + β·t(v)``."""


@dataclass(frozen=True, slots=True)
class Signal:
    """One declared prior: what rebuild stores under *name*, and how search applies it.

    *measure* and *smoothing* (the hierarchy share ``gamma``) decide the
    stored value and make up its options fingerprint; *transform* and
    *weight* (``beta``) shape the factor at query time and change nothing
    stored. The default weight is the memo's conservative starting point.
    """

    name: str
    measure: Measure = InDegree()
    smoothing: float = 0.2
    transform: Transform = Linear()
    weight: float = 0.15

    def __post_init__(self) -> None:
        if _SIGNAL_NAME.fullmatch(self.name) is None:
            msg = f"signal name {self.name!r} is not a short lowercase token"
            raise ValueError(msg)
        if not 0.0 <= self.smoothing <= MAX_SMOOTHING:
            msg = f"signal smoothing must lie in [0, {MAX_SMOOTHING}], got {self.smoothing}"
            raise ValueError(msg)
        if not 0.0 < self.weight <= MAX_SIGNAL_WEIGHT:
            msg = f"signal weight must lie in (0, {MAX_SIGNAL_WEIGHT}], got {self.weight}"
            raise ValueError(msg)

    def options_hash(self) -> str:
        """The fingerprint of what the stored value depends on: the measure and the smoothing."""
        return hashlib.sha256(f"{self.measure!r}|{self.smoothing!r}".encode()).hexdigest()

    def factor(self, value: float) -> float:
        """The multiplier a stored *value* earns: ``1 + β·t(v)``."""
        return 1.0 + self.weight * self.transform.apply(value)


class Ranker:
    """A mount's ranking declaration: its signals, its fusion, and its chunk-to-entry aggregate.

    The aggregate, a :class:`MaxP`, may bound the regions a file carries.
    With none bounded, an answer holds at most six regions for each file
    asked for: every file keeps its best, and the rest go to the regions
    with the highest scores in the whole answer.
    """

    __slots__ = ("aggregate", "fusion", "signals")

    def __init__(
        self, *, signals: tuple[Signal, ...] = (), fusion: Fusion | None = None, aggregate: MaxP | None = None
    ) -> None:
        names = [signal.name for signal in signals]
        if len(set(names)) != len(names):
            msg = f"Ranker signals repeat a name: {names}"
            raise ValueError(msg)
        self.signals: tuple[Signal, ...] = tuple(signals)
        self.fusion: Fusion = Convex() if fusion is None else fusion
        self.aggregate: MaxP = MaxP() if aggregate is None else aggregate

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Ranker) and (other.signals, other.fusion, other.aggregate) == (
            self.signals,
            self.fusion,
            self.aggregate,
        )

    def __hash__(self) -> int:
        return hash(("Ranker", self.signals, self.fusion, self.aggregate))

    def __repr__(self) -> str:
        return f"Ranker(signals={self.signals!r}, fusion={self.fusion!r}, aggregate={self.aggregate!r})"


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _key_order(key: object) -> tuple[str, str]:
    """A total order over any key type for tie-breaks: by type name, then by its text."""
    return (type(key).__name__, str(key))
