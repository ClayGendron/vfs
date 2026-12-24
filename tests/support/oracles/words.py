"""The oracle of a file's words: each distinct term of its chunks with its count in each, and what a query reads there.

Both byte formats are varints and plain term bytes. ``chunk_lengths`` is the count of chunks and then each one's token
count. ``words`` is a run of records in the terms' byte order: the term's length, its bytes, how many chunks hold it,
and for each of those the step from the last such chunk's position (the first from 0) and the count there.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from tests.support.oracles.lexical import pure_tokenize
from vfs.models.lexical import OverlayPostings

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from vfs.models.fresh import WordsRow


def pure_chunk_words(chunks: Sequence[str]) -> tuple[bytes, bytes]:
    """The two values of one file's *chunks*: ``(chunk_lengths, words)``."""
    counts = [Counter(pure_tokenize(chunk)) for chunk in chunks]
    lengths = _varints([len(counts), *(sum(count.values()) for count in counts)])
    words = bytearray()
    for term in sorted({term for count in counts for term in count}, key=str.encode):
        held = [(at, count[term]) for at, count in enumerate(counts) if term in count]
        words += _varints([len(term.encode())]) + term.encode() + _varints([len(held)])
        last = 0
        for at, tf in held:
            words += _varints([at - last, tf])
            last = at
    return lengths, bytes(words)


def read_words(chunk_lengths: bytes, words: bytes) -> tuple[list[int], dict[str, dict[int, int]]]:
    """Each chunk's token count, and each term's count by chunk position."""
    _, *lengths = _numbers(chunk_lengths)
    held: dict[str, dict[int, int]] = {}
    at = 0
    while at < len(words):
        size, at = _number(words, at)
        term, at = words[at : at + size].decode(), at + size
        pairs, at = _number(words, at)
        chunk, held[term] = 0, {}
        for _ in range(pairs):
            step, at = _number(words, at)
            tf, at = _number(words, at)
            chunk += step
            held[term][chunk] = tf
    return lengths, held


def pure_overlay_words(rows: Sequence[WordsRow], terms: Sequence[str]) -> OverlayPostings:
    """The count the slow way: every row read whole, each chunk a document numbered from its row's first id."""
    postings: list[list[tuple[int, int, int]]] = [[] for _ in terms]
    reached = total_dl = 0
    for first, chunk_lengths, words in rows:
        lengths, held = read_words(chunk_lengths, words)
        for position, term in enumerate(terms):
            postings[position] += [(first + at, tf, lengths[at]) for at, tf in held.get(term, {}).items()]
        reached += len(lengths)
        total_dl += sum(lengths)
    return OverlayPostings(postings, reached, total_dl, True)


def _varints(values: Sequence[int]) -> bytes:
    out = bytearray()
    for value in values:
        while value >= 0x80:
            out.append((value & 0x7F) | 0x80)
            value >>= 7
        out.append(value)
    return bytes(out)


def _numbers(blob: bytes) -> Iterator[int]:
    at = 0
    while at < len(blob):
        value, at = _number(blob, at)
        yield value


def _number(blob: bytes, at: int) -> tuple[int, int]:
    """The varint at *at*, and where the next value starts."""
    value = shift = 0
    while True:
        byte = blob[at]
        value |= (byte & 0x7F) << shift
        shift, at = shift + 7, at + 1
        if byte < 0x80:
            return value, at
