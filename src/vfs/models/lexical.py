"""The lexical index's tokenizer, BM25 formula, block codec, builder and scorer.

The gram index nominates exact matches and carries no term frequencies;
the lexical index is the *ranked* leg beside it, built whole per rebuild
under the gram epoch and stored the way grams are: one row per
``(term, block)`` holding up to :data:`BLOCK_SIZE` postings as three
delta+varint blobs, plus one summary row per term that bounds every
block without touching a posting. This module is the database-agnostic
half — the tokenizer both indexer and query share, the formula with
its constants, the codecs, and the dispatch to the Rust engine
(``crates/vfs-core/src/lexical.rs``) for tokenizing, building and
scoring. The readable reference implementations the engine is pinned
against are test oracles (``tests/support/oracles/lexical.py``).

The tokenizer is code-aware and deliberately plain. Runs of word
characters (letters, numerics, underscore — the engine's generated
Unicode tables) are the identifiers; each identifier is emitted whole
*and* split on underscores and case changes into its parts::

    PostingsBuilder  ->  postingsbuilder, postings, builder
    pthread_create   ->  pthread_create, pthread, create
    HTTPServer       ->  httpserver, http, server

so a query for ``builder`` finds the class and a query for the whole
identifier ranks it above its parts. Every term passes through the search
fold, :func:`fold_content` (Turkic-i pre-fold, then casefold). It is this
index's fold alone: the gram index folds by the matcher's case orbits
(:func:`~vfs.models.code_grams.folded_bytes`), so the two do not share a
fold. There is no
stemming and no stop list: a code corpus's most frequent terms are
language keywords whose low idf already discounts them, and stemming
prose (``indexes`` → ``index``) would merge identifiers a programmer
keeps distinct.

The formula is Lucene's BM25: ``idf = ln(1 + (N - df + 0.5)/(df + 0.5))``
(never negative), exact document length, the ``(k1 + 1)`` numerator
retained so a single-term score reads as ``<= (k1 + 1) * idf``. Weights
are computed at query time from the stored ``tf`` and ``dl``; a block's
summary carries its *true* maximum weight, so a query can tell which
blocks of its common terms could still change its top-k before fetching
them (:func:`select_blocks`, one call per query).
"""

from __future__ import annotations

import math
import struct
from array import array
from typing import TYPE_CHECKING, Final, NamedTuple, Protocol

from vfs.models.postings import encode_postings
from vfs.native import extension

if TYPE_CHECKING:
    from collections.abc import Sequence

# Hand-bumped on any tokenizer change; enters the epoch's options hash so
# a stored index is never read by a tokenizer that did not build it.
TOKENIZER_VERSION: Final = 1

BM25_K1: Final = 1.2
BM25_B: Final = 0.75

# A term's post-fold byte ceiling (longer terms are dropped, never cut)
# and character floor — one-character terms carry no ranking signal.
MAX_TERM_BYTES: Final = 64
MIN_TERM_CHARS: Final = 2

# Postings per block, and the wire format's name in the options hash.
BLOCK_SIZE: Final = 128
BLOCK_CODEC: Final = "ids:count+delta+varint;tfs,dls:varint;summary:delta+varint,le-f64"

_SUMMARY_MAX: Final = struct.Struct("<d")


class SummaryRow(NamedTuple):
    """One term's statistics and its block summary (``blocks`` is the blob)."""

    term: str
    df: int
    idf: float
    max_weight: float
    blocks: bytes


class BlockRow(NamedTuple):
    """One block of a term's postings: three blobs over ``doc_count`` postings."""

    term: str
    block_no: int
    doc_count: int
    doc_ids: bytes
    tfs: bytes
    dls: bytes


class CorpusStats(NamedTuple):
    """The corpus-wide BM25 inputs: document count and mean length."""

    n_docs: int
    avg_dl: float


class ScoreBlock(NamedTuple):
    """A fetched block for the scorer: its query-term index and summary bound."""

    term: int
    bound: float
    doc_ids: bytes
    tfs: bytes
    dls: bytes


class BlockSummary(NamedTuple):
    """A decoded summary: each block's first chunk id and true maximum weight.

    Two packed ``array`` values (``'q'`` and ``'d'``, native byte order):
    indexable and ``tolist()``-able here, and handed back to the engine
    as their ``tobytes()`` without a conversion.
    """

    first_ids: array[int]
    max_weights: array[float]


class OverlayPostings(NamedTuple):
    """What one overlay count returned: the postings per query term, and what the count covered.

    ``postings`` holds, per query term in the caller's order, the
    ``(doc_id, tf, dl)`` of the bodies holding it in the order the bodies
    were given; ``reached`` is how many bodies were counted, ``total_dl``
    their summed token count, and ``completed`` whether every body was
    reached before the budget ran out.
    """

    postings: list[list[tuple[int, int, int]]]
    reached: int
    total_dl: int
    completed: bool


# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------


def fold_content(content: str) -> str:
    """The search fold of *content*: a Turkic-i pre-fold, then ``casefold``.

    The tokenizer's fold and the search preview's. The pre-fold sends U+0131
    (dotless i) and U+0130 (dotted I) to ASCII ``i``, which ``casefold``
    alone does not (U+0130 must map before casefold explodes it to ``i`` +
    U+0307).
    """
    if not content.isascii():
        content = content.replace("\u0131", "i").replace("\u0130", "i")
    return content.casefold()


def tokenize(content: str) -> list[str]:
    """Folded terms in order, duplicates kept — from the engine.

    Each word run is emitted whole; a run with more than one part (split
    on ``_`` and on case change) also emits each part. Digit-led pieces
    stay whole (``0x1f``), one-character terms are dropped, and a term
    over :data:`MAX_TERM_BYTES` after folding is dropped rather than
    truncated. Deterministic across processes and interpreters: the
    character classes are the engine's generated tables.
    """
    return extension().tokenize(content)


def overlay_postings(docs: Sequence[tuple[int, str]], terms: Sequence[str], *, budget: float | None) -> OverlayPostings:
    """Tokenize and count a batch of live bodies for *terms* — from the engine.

    The overlay's query-time postings: each body of *docs* (``(doc_id,
    text)``) is scanned with the tokenizer's own rules and every folded
    token compared against the query terms in place, so no token list and
    no dictionary of the body is built. *budget* is wall seconds from
    call start, read between bodies; a batch that reaches it answers with
    the bodies it did count and ``completed`` false.
    """
    return OverlayPostings(*extension().overlay_postings(list(docs), list(terms), budget=budget))


def options_fingerprint() -> str:
    """The lexical half of the epoch's options hash — read live, so a
    constant change (a retune, a tokenizer bump, a block resize) forces a rebuild."""
    return (
        f"bm25=k1:{BM25_K1},b:{BM25_B};tokenizer={TOKENIZER_VERSION};"
        f"term_bytes={MAX_TERM_BYTES};block={BLOCK_SIZE};codec={BLOCK_CODEC}"
    )


# ---------------------------------------------------------------------------
# The formula
# ---------------------------------------------------------------------------


def idf(df: int, n_docs: int) -> float:
    """Lucene's smoothed idf: positive for every ``df <= n_docs``."""
    return math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))


def term_weight(tf: int, dl: int, avg_dl: float, term_idf: float) -> float:
    """One posting's BM25 contribution: ``idf * tf(k1+1) / (tf + k1(1 - b + b*dl/avg_dl))``; a corpus with
    no mean length takes the length ratio as 1, so the weight is total."""
    norm = BM25_K1 * (1.0 - BM25_B + BM25_B * dl / avg_dl) if avg_dl > 0 else BM25_K1
    return term_idf * tf * (BM25_K1 + 1.0) / (tf + norm)


# ---------------------------------------------------------------------------
# Summary codec
# ---------------------------------------------------------------------------


def encode_summary(first_ids: Sequence[int], max_weights: Sequence[float]) -> bytes:
    """Per block, the varint delta of its first id and its maximum as ``<d``."""
    out = bytearray()
    previous = 0
    for first, weight in zip(first_ids, max_weights, strict=True):
        _append_varint(out, first - previous)
        out += _SUMMARY_MAX.pack(weight)
        previous = first
    return bytes(out)


def encode_block(doc_ids: Sequence[int], tfs: Sequence[int], dls: Sequence[int]) -> tuple[bytes, bytes, bytes]:
    """One block's three blobs in the wire format: count-prefixed delta
    varints for the strictly increasing ``doc_ids``, bare varints for
    ``tfs`` and ``dls`` — what the engine's builder writes, for blocks a
    caller assembles at query time."""
    if not len(doc_ids) == len(tfs) == len(dls):
        raise ValueError("a block's ids, tfs and dls must align")
    if len(doc_ids) > BLOCK_SIZE:
        raise ValueError(f"a block holds at most {BLOCK_SIZE} postings; got {len(doc_ids)}")
    tf_blob, dl_blob = bytearray(), bytearray()
    for tf, dl in zip(tfs, dls, strict=True):
        _append_varint(tf_blob, tf)
        _append_varint(dl_blob, dl)
    return encode_postings(doc_ids), bytes(tf_blob), bytes(dl_blob)


def decode_summary(blob: bytes) -> BlockSummary:
    """The inverse of :func:`encode_summary`, from the engine.

    A torn blob (ending mid-block) or non-monotone first ids raise
    ``ValueError`` — a summary row that fails its own layout is refused,
    never partially served.
    """
    firsts, maxes = extension().decode_summary(blob)
    first_ids = array("q")
    first_ids.frombytes(firsts)
    max_weights = array("d")
    max_weights.frombytes(maxes)
    return BlockSummary(first_ids, max_weights)


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


class LexicalBuilder(Protocol):
    """The builder contract the engine implements.

    ``add_docs`` takes ``(chunk_id, content)`` pairs in strictly increasing
    id order and returns each document's token count; ``finish`` fixes
    the statistics (idempotent; feeding afterwards raises ``ValueError``);
    the two drains yield term-ordered batches of at most ``row_cap``
    summary rows and block rows respectively, ``None`` when exhausted.
    ``vocabulary`` is every term fed with its document count, in term
    order; ``finish_under`` fixes the block maxima under another corpus's
    mean length and one idf per vocabulary term instead, refuses a list of
    another length, and answers the fed documents' own count and length.

    ``next_df_rows`` and ``next_block_rows`` are the drains the build
    calls: the two batch drains with the epoch leading each row, held
    equal to them by a parity test. The oracle mirrors all but these two.
    """

    def add_docs(self, docs: list[tuple[int, str]]) -> list[int]: ...

    def finish(self) -> tuple[int, float]: ...

    def vocabulary(self) -> list[tuple[str, int]]: ...

    def finish_under(self, avg_dl: float, idfs: list[float]) -> tuple[int, float]: ...

    def next_df_batch(self, row_cap: int) -> list[tuple[str, int, float, float, bytes]] | None: ...

    def next_df_rows(self, epoch: int, row_cap: int) -> list[tuple[int, str, int, float, float, bytes]] | None: ...

    def next_batch(self, row_cap: int) -> list[tuple[str, int, int, bytes, bytes, bytes]] | None: ...

    def next_block_rows(
        self, epoch: int, row_cap: int
    ) -> list[tuple[int, str, int, int, bytes, bytes, bytes]] | None: ...


def lexical_builder() -> LexicalBuilder:
    """A fresh lexical builder from the engine."""
    return extension().LexicalBuilder()


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------


def score_blocks(
    blocks: Sequence[ScoreBlock],
    idfs: Sequence[float],
    avg_dl: float,
    k: int,
    *,
    candidates: Sequence[int] | None = None,
    visible_intervals: Sequence[tuple[int, int]] | None = None,
) -> list[tuple[int, float]]:
    """BM25 top-``k`` over fetched blocks as ``(chunk_id, score)``,
    ``score DESC, chunk_id ASC`` — from the engine.

    ``idfs`` is indexed by each block's ``term``; ``candidates``, when
    given, is a sorted id sequence the ranking is restricted to;
    ``visible_intervals``, when given, is a sorted, disjoint sequence of
    inclusive ``(lo, hi)`` ordinal ranges the ranking is restricted to.
    The engine accumulates in a fixed order (terms by descending bound,
    then block order, then posting order), so its sums are reproducible
    and the oracle's match them.
    """
    raw = None if candidates is None else _packed("q", candidates)
    packed_intervals = None if visible_intervals is None else _packed_intervals(visible_intervals)
    return extension().lexical_score(list(blocks), list(idfs), avg_dl, k, raw, packed_intervals)


def select_blocks(
    summaries: Sequence[BlockSummary],
    candidates: Sequence[int],
    scores: Sequence[float],
    theta: float,
    *,
    visible_intervals: Sequence[tuple[int, int]] | None = None,
) -> list[list[int]]:
    """Per term, the block numbers that can still change a top-k — from the engine.

    One call per query: ``summaries`` are the overflowing terms', in
    any order, and the answer is one block list per summary in that
    order. A block competes when its maximum plus the summed maxima of
    the terms still to be fetched (the engine takes terms in descending
    maximum) clears ``theta`` — the current k-th score, ``0.0`` while
    fewer than k candidates exist — on its own, or when the best-scored
    candidate inside its id range would cross ``theta`` with that lift.
    When ``visible_intervals`` is given (sorted, disjoint inclusive
    ``(lo, hi)`` ranges), any block whose ordinal span does not overlap
    a visible interval is pruned before checking ``theta``.
    ``candidates`` is sorted with ``scores`` aligned; each lies in at
    most one block per term, so the answer is bounded by their count.
    The arrays cross the seam packed, once per query, and are read in
    place on the other side.
    """
    packed_intervals = None if visible_intervals is None else _packed_intervals(visible_intervals)
    return extension().select_blocks(
        [(summary.first_ids.tobytes(), summary.max_weights.tobytes()) for summary in summaries],
        _packed("q", candidates),
        _packed("d", scores),
        theta,
        packed_intervals,
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _packed(code: str, values: Sequence[int] | Sequence[float]) -> bytes:
    """*values* as native-endian bytes for the seam — one copy, none through a list."""
    if isinstance(values, array) and values.typecode == code:
        return values.tobytes()
    return array(code, values).tobytes()


def _packed_intervals(intervals: Sequence[tuple[int, int]]) -> bytes:
    """Pack ``(lo, hi)`` inclusive int64 ranges as interleaved native-endian bytes."""
    flat = array("q")
    for lo, hi in intervals:
        flat.append(lo)
        flat.append(hi)
    return flat.tobytes()


def _append_varint(out: bytearray, value: int) -> None:
    while value >= 0x80:
        out.append((value & 0x7F) | 0x80)
        value >>= 7
    out.append(value)


__all__ = [
    "BLOCK_CODEC",
    "BLOCK_SIZE",
    "BM25_B",
    "BM25_K1",
    "MAX_TERM_BYTES",
    "MIN_TERM_CHARS",
    "TOKENIZER_VERSION",
    "BlockRow",
    "BlockSummary",
    "CorpusStats",
    "LexicalBuilder",
    "OverlayPostings",
    "ScoreBlock",
    "SummaryRow",
    "decode_summary",
    "encode_block",
    "encode_postings",
    "encode_summary",
    "fold_content",
    "idf",
    "lexical_builder",
    "options_fingerprint",
    "overlay_postings",
    "score_blocks",
    "select_blocks",
    "term_weight",
    "tokenize",
]
