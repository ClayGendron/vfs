"""What a write derives from a file's text for the readers that serve it before the index does.

A file awaiting the index has one fresh row, and this module owns what the row holds. Its **signature** is a Bloom
filter over the text's distinct folded trigrams: it can say that a pattern cannot stand in the text, and it is never
wrong when it says so. The engine makes the bits and puts the tests to them; this module names the format.

    text = FreshText(content_digest(b"def main(): ..."), None, "py", "def main(): ...")
    (values,) = fresh_values([text])
    tests = signature_tests(verifier.gram_plan())
    signature_filter(pack_tests(tests)).admits(values.bits)   # False: the pattern cannot stand in the text

A signature is a function of the text alone, so one made for a text is right wherever that text is held.
:func:`signature_tag` names everything that moves a bit, so a signature another format made is told apart and read as
absent. The row's word counts have their columns and are not made yet: they are ``None``.
"""

from __future__ import annotations

import hashlib
from functools import cache, lru_cache
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.models.code_grams import GRAM_SIZE, gram_fold_digest
from vfs.native import extension

if TYPE_CHECKING:
    from collections.abc import Sequence

SIGNATURE_FORMAT: Final = "gram-signature-1"
"""The name of the signature's arithmetic: a change to how a trigram sets its bits is a new name."""

# Hexadecimal digits a tag keeps: sixty bits, which every engine's signed 64-bit integer holds.
_TAG_DIGITS: Final = 15

SignatureTests = tuple[tuple[int, ...], ...]
"""The hashes a pattern asks a signature for: a signature admits it when every hash of one group is set."""


class FreshText(NamedTuple):
    """One text and what names it: its entry's body hash and render generation, and the extension that splits it.

    ``text`` is bytes where a stored body was read as it stands, since it need not be valid UTF-8.
    """

    body_hash: str
    generation: str | None
    ext: str | None
    text: str | bytes

    @property
    def key(self) -> tuple[str, str | None, str | None]:
        """What the values made of this text are the same for, whichever entry holds it."""
        return self.body_hash, self.generation, self.ext


class FreshValues(NamedTuple):
    """What one text gives its fresh row, under the names of the row's columns: ``None`` for a part not made."""

    sig_tag: int
    bits: bytes
    words_tag: int | None = None
    words_ext: str | None = None
    chunk_lengths: bytes | None = None
    words: bytes | None = None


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
    return int(hashlib.sha256(facts.encode()).hexdigest()[:_TAG_DIGITS], 16)


def fresh_values(texts: Sequence[FreshText]) -> list[FreshValues | None]:
    """Each text's fresh values, in order; ``None`` for a text with no trigram, which costs less to read than a row."""
    tag = signature_tag()
    bodies = [item.text.encode() if isinstance(item.text, str) else item.text for item in texts]
    # A signature with no bit set is one of no trigram: a text that holds one sets three.
    return [FreshValues(tag, bits) if any(bits) else None for bits in extension().gram_signatures(bodies)]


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
