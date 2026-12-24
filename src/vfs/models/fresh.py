"""What a write derives from a file's text for the readers that serve it before the index does.

A file awaiting the index has one fresh row, and this module owns what the row holds. Its **signature** is a Bloom
filter over the text's distinct folded trigrams: it can say that a pattern cannot stand in the text, and it is never
wrong when it says so. The engine makes the bits and puts the tests to them; this module names the format.

Its **words** are each distinct term of the text with its count in each chunk, and each chunk's token count: what BM25
needs to rank the file by its chunks, as the index ranks one, without the text. The chunks are the plain splitter's
whatever the file's extension, since a grammar's time and memory have no bound in the size of the text and a write
serves a caller who waits. A pass cuts a file with a grammar at other lines, so such a file's rank before the pass is
close to its rank after it and not always equal.

    text = FreshText(content_digest(b"def main(): ..."), None, "def main(): ...")
    (values,) = fresh_values([text], words=words_fit([text]))
    tests = signature_tests(verifier.gram_plan())
    signature_filter(pack_tests(tests)).admits(values.bits)   # False: the pattern cannot stand in the text
    overlay_words([WordsRow(1, values.chunk_lengths, values.words)], ["main"], budget=None)   # one posting a chunk

Both are functions of the text alone, so what is made for a text is right wherever that text is held.
:func:`signature_tag` and :func:`words_tag` name everything that moves a bit or a count, so a value another format
made is told apart and read as absent.

Counting words costs more than signing, and a pass counts them again, so words are made only for a call within three
limits (:func:`words_fit`). A row with no words costs a search one body read and changes no answer but its rank.
"""

from __future__ import annotations

import hashlib
from functools import cache, lru_cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.models.chunking import chunk_generation, split_with_line_ranges
from vfs.models.code_grams import GRAM_SIZE, gram_fold_digest
from vfs.models.lexical import MAX_TERM_BYTES, MIN_TERM_CHARS, TOKENIZER_VERSION, OverlayPostings
from vfs.native import extension

if TYPE_CHECKING:
    from collections.abc import Sequence

SIGNATURE_FORMAT: Final = "gram-signature-1"
"""The name of the signature's arithmetic: a change to how a trigram sets its bits is a new name."""

WORDS_FORMAT: Final = "chunk-words-1"
"""The name of the words' byte layout: a change to it is a new name."""

WORDS_SPLITTER: Final = "plain"
"""The name of the splitter whose chunks the words count: a change of splitter is a new name."""

WORDS_FILES: Final = 100
"""The most files with text a call may hold for any of them to have its words counted."""

WORDS_FILE_BYTES: Final = 256 * 1024
"""The largest body, in UTF-8 bytes, a call may hold for any of its files to have its words counted."""

WORDS_CALL_BYTES: Final = 1024 * 1024
"""The most bytes a call's bodies may hold together: the other two limits allow a call of 25 MB."""

# Hexadecimal digits a tag keeps: sixty bits, which every engine's signed 64-bit integer holds.
_TAG_DIGITS: Final = 15

# The bytes a varint goes on after: with them out, one byte is left of each value.
_CONTINUED: Final = bytes(range(0x80, 0x100))

SignatureTests = tuple[tuple[int, ...], ...]
"""The hashes a pattern asks a signature for: a signature admits it when every hash of one group is set."""


class FreshText(NamedTuple):
    """One text and what names it: its entry's body hash and render generation.

    ``text`` is bytes where a stored body was read as it stands, since it need not be valid UTF-8. A body altered
    behind the store is not the text its entry's hash names, so two of one hash can hold two texts.
    """

    body_hash: str
    generation: str | None
    text: str | bytes


class FreshValues(NamedTuple):
    """What one text gives its fresh row, under the names of the row's columns: ``None`` for a part not made."""

    sig_tag: int
    bits: bytes
    words_tag: int | None = None
    chunk_lengths: bytes | None = None
    words: bytes | None = None


class FileWords(NamedTuple):
    """One file's stored words: the count of its chunks and each one's tokens, and its terms with their counts."""

    chunk_lengths: bytes
    words: bytes

    @property
    def chunks(self) -> int:
        """How many chunks the lengths name, never more than their bytes whatever a damaged value says."""
        return max(0, len(self.chunk_lengths.translate(None, _CONTINUED)) - 1)


class WordsRow(NamedTuple):
    """One file's words as a query counts them: chunk *n* of the file is document ``first + n``."""

    first: int
    chunk_lengths: bytes
    words: bytes


# ---------------------------------------------------------------------------
# What a write makes
# ---------------------------------------------------------------------------


@cache
def signature_tag() -> int:
    """Sixty bits of a digest that changes when the format, one of its parameters or the trigram fold does."""
    engine = extension()
    facts = (
        f"{SIGNATURE_FORMAT};gram={GRAM_SIZE};fold=nl+{gram_fold_digest()};bits={engine.SIGNATURE_GRAM_BITS};"
        f"hashes={engine.SIGNATURE_HASHES};floor={engine.SIGNATURE_FLOOR_BITS};cap={engine.SIGNATURE_CAP_BITS};"
        f"step={engine.SIGNATURE_STEP_BITS}"
    )
    return _tag(facts)


@cache
def words_tag() -> int:
    """Sixty bits of a digest that changes when the words' format, the tokenizer or the splitter does."""
    return _tag(
        f"{WORDS_FORMAT};splitter={WORDS_SPLITTER};tokenizer={TOKENIZER_VERSION};unicode={extension().LEXICAL_UNICODE_VERSION};"
        f"term_bytes={MAX_TERM_BYTES};term_chars={MIN_TERM_CHARS};chunks={chunk_generation()}"
    )


def words_fit(texts: Sequence[FreshText]) -> bool:
    """Whether a call that holds *texts* is small enough for their words to be counted: all of them or none.

    A write is answered while its caller waits, so its files, its largest body and its bodies together each have a
    limit.
    """
    if len(texts) > WORDS_FILES:
        return False
    sizes = [_utf8_size(item.text) for item in texts]
    return max(sizes, default=0) <= WORDS_FILE_BYTES and sum(sizes) <= WORDS_CALL_BYTES


def fresh_values(texts: Sequence[FreshText], *, words: bool) -> list[FreshValues | None]:
    """Each text's fresh values, in order; ``None`` for a text with no trigram, which costs less to read than a row.

    With *words*, each text has its words too, counted over the plain splitter's chunks of it, unless it is not
    valid UTF-8 or the splitter cuts it inside a run.
    """
    tag = signature_tag()
    bodies = [item.text.encode() if isinstance(item.text, str) else item.text for item in texts]
    # A signature with no bit set is one of no trigram: a text that holds one sets three.
    made = [FreshValues(tag, bits) if any(bits) else None for bits in extension().gram_signatures(bodies)]
    return _with_words(texts, made) if words else made


# ---------------------------------------------------------------------------
# What a reader asks
# ---------------------------------------------------------------------------


def signature_tests(plan: Sequence[Sequence[int]] | None) -> SignatureTests | None:
    """The hashes a matcher's gram *plan* asks a signature for, or ``None`` where no signature could rule a text out.

    A branch asks for at most sixteen of its trigrams, spread evenly along their keys. Leaving trigrams out admits
    more texts and never fewer.
    """
    return tuple(map(tuple, extension().signature_tests(plan))) if plan and all(plan) else None


def pack_tests(tests: SignatureTests) -> str:
    """*tests* as one text of whole numbers: hashes by commas, groups by semicolons."""
    return ";".join(",".join(map(str, group)) for group in tests)


@lru_cache(maxsize=64)
def signature_filter(packed: str) -> Any:
    """The engine's filter for tests :func:`pack_tests` spelled; its ``admits(bits)`` judges one signature."""
    return extension().SignatureFilter([[int(value) for value in group.split(",")] for group in packed.split(";")])


def chunk_pieces(text: str) -> list[tuple[str, int, int]]:
    """The chunks a text's words are counted over, in place order: each one's text, first line and last line.

    A chunk's place means something only under this split, which the words' tag names.
    """
    return split_with_line_ranges(text)


def overlay_words(rows: Sequence[WordsRow], terms: Sequence[str], *, budget: float | None) -> OverlayPostings:
    """Count *terms* over files' stored words, each chunk a document.

    The answer is the one :func:`~vfs.models.lexical.overlay_postings` gives for the chunks' own texts, with a file
    counted whole or not at all before *budget* runs out. A row whose bytes break the format raises ``ValueError``.
    """
    return OverlayPostings(*extension().overlay_words(rows, list(terms), budget=budget))


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _tag(facts: str) -> int:
    return int(hashlib.sha256(facts.encode()).hexdigest()[:_TAG_DIGITS], 16)


def _utf8_size(text: str | bytes) -> int:
    return len(text) if isinstance(text, bytes) or text.isascii() else len(text.encode())


def _with_words(texts: Sequence[FreshText], made: Sequence[FreshValues | None]) -> list[FreshValues | None]:
    """*made*, the values of *texts*, with the words of each text that has a row and can be split."""
    out = list(made)
    split = {at: _chunk_texts(texts[at].text) for at, values in enumerate(made) if values is not None}
    chunks = {at: held for at, held in split.items() if held is not None}
    for at, held in zip(chunks, extension().chunk_words(list(chunks.values())), strict=True):
        values, counted = made[at], FileWords(*held)
        assert values is not None
        out[at] = values._replace(words_tag=words_tag(), **counted._asdict())
    return out


def _chunk_texts(text: str | bytes) -> list[str] | None:
    """The texts of the plain splitter's chunks, or ``None`` for a text whose words they would not hold.

    That is bytes that are not UTF-8, which the splitter cannot read, and a text it cuts inside a run with no
    space or line end, where it cuts at a fixed length: a term astride such a cut is in neither chunk's words.
    """
    try:
        whole = text if isinstance(text, str) else text.decode()
    except UnicodeDecodeError:
        return None
    pieces = [piece for piece, _start, _end in chunk_pieces(whole)]
    cut_in_a_run = any(not left[-1].isspace() and not right[0].isspace() for left, right in pairwise(pieces))
    return None if cut_in_a_run else pieces
