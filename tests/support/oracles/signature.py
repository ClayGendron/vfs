"""The gram signature's oracle: the filter a kernel makes of a body, bit by bit, and the test a reader puts to it.

It folds a body by the fold table's own entries, over bytes that need not be UTF-8, and it states the arithmetic of
the format once in Python's whole numbers. The kernel is held to it byte for byte.
"""

from __future__ import annotations

from vfs.models.code_grams import gram_fold_entries, iter_byte_trigrams

GRAM_BITS = 6
HASHES = 3
FLOOR_BITS = 512
CAP_BITS = 131_072
GROUP_GRAMS = 16
MULTIPLIER = 0x9E3779B97F4A7C15


def folded(body: bytes) -> bytes:
    """*body* with each line end one newline and each code point its orbit's image; a byte outside UTF-8 stands."""
    text = body.replace(b"\r\n", b"\n").replace(b"\r", b"\n").decode("utf-8", "surrogateescape")
    return text.translate(dict(gram_fold_entries())).encode("utf-8", "surrogateescape")


def hashes(gram: int) -> list[int]:
    """The three 32-bit hashes of one packed trigram: a 64-bit product's high half, stepped by its low half made odd."""
    product = gram * MULTIPLIER % 2**64
    high, step = product >> 32, product % 2**32 | 1
    return [(high + turn * step) % 2**32 for turn in range(HASHES)]


def position(value: int, octets: int) -> int:
    """The bit a hash names in a signature of *octets* bytes."""
    return value * octets >> 29


def signature(body: bytes) -> bytes:
    """The signature of *body*: no bit is set when its folded bytes hold no trigram."""
    grams = set(iter_byte_trigrams(folded(body)))
    wanted = (GRAM_BITS * len(grams) + 63) // 64 * 64
    bits = bytearray(min(CAP_BITS, max(FLOOR_BITS, wanted)) // 8)
    for gram in grams:
        for value in hashes(gram):
            at = position(value, len(bits))
            bits[at >> 3] |= 1 << (at & 7)
    return bytes(bits)


def tested(branch: list[int]) -> list[int]:
    """The trigrams a reader asks for: all of a short branch, sixteen spread evenly along the keys of a long one."""
    keys = sorted(set(branch))
    return keys if len(keys) <= GROUP_GRAMS else [keys[at * len(keys) // GROUP_GRAMS] for at in range(GROUP_GRAMS)]


def admits(bits: bytes, plan: list[list[int]]) -> bool:
    """Whether some branch of *plan* has every bit of its tested trigrams set in *bits*."""

    def held(gram: int) -> bool:
        places = (position(value, len(bits)) for value in hashes(gram))
        return all(bits[at >> 3] >> (at & 7) & 1 for at in places)

    return any(all(held(gram) for gram in tested(branch)) for branch in plan)
