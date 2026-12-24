"""Files built for the regions of a search answer: one large file whose every chunk matches, and small ones beside it.

Every paragraph holds the word ``lantern`` once and fills one chunk, so a file's size sets how many chunks can rank.
"""

from __future__ import annotations

from typing import Final

LARGE_FILE_BYTES: Final = 2 * 1024 * 1024 - 100
"""Just under the largest body an index pass takes: about a thousand chunks, as many as the lexical leg ranks."""


def lantern_body(size: int, *, seed: int = 1, width: int = 2_000) -> str:
    """Return paragraphs of about *width* characters, each holding the word once, at most *size* characters in all."""
    parts: list[str] = []
    used = 0
    while True:
        count = len(parts)
        words = " ".join(f"w{(seed * 7919 + count * 31 + at) % 997}" for at in range(width // 5))
        paragraph = f"lantern entry {seed}-{count} {words}"[: width - 2] + "\n\n"
        if used + len(paragraph) > size:
            return "".join(parts)
        parts.append(paragraph)
        used += len(paragraph)


def one_large_file() -> dict[str, str]:
    """Return ten files by path: one of :data:`LARGE_FILE_BYTES` and nine of one line."""
    small = {f"/small{n}.md": f"a lantern in note {n} beside other words\n" for n in range(9)}
    return {"/big.md": lantern_body(LARGE_FILE_BYTES), **small}
