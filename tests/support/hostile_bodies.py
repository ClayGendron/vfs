"""The few bodies that end or stop a grammar's parse, one cheap one for each way it can end.

Each is a text and the grammar it is parsed as. Handed to a parser in the
process that runs the tests, the first two would end that process.
"""

from __future__ import annotations

from typing import Final, NamedTuple

KB: Final = 1 << 10

_PROSE: Final = "It's not the ledger, she said; the clerk hadn't kept one since \"the flood\" of '87. "


class Hostile(NamedTuple):
    """One body and the grammar that cannot take it."""

    grammar: str
    text: str

    @property
    def body(self) -> bytes:
        return self.text.encode()


def prose(size: int) -> str:
    """*size* characters of English prose, which a grammar of code reads again and again."""
    return (_PROSE * (size // len(_PROSE) + 1))[:size]


# The scanner writes its state past the core's buffer, and the core's own check then ends the process.
ABORTS: Final = Hostile("yaml", "- " * 1100)

# The scanner recurses once for each comment that opens inside another.
OVERFLOWS: Final = Hostile("ocaml", "let x = 1\n" + "(*" * (KB * KB))

# Each angle bracket forks the parse, and every fork keeps a stack of its own.
FILLS_THE_HEAP: Final = Hostile("java", "a<" * (16 * KB))

# Prose holds quotes that a grammar of code opens and never closes.
READS_ON: Final = Hostile("lua", prose(16 * KB))

# A parse of seconds, for a worker that is ended while it is in one.
STALLS: Final = Hostile("rst", "a<" * (6 * KB))

# Each emphasis this Markdown opens and never closes forks the parse of its one paragraph.
LINKS_FILL_THE_HEAP: Final = "[a](b.md) " + "*a_ " * (64 * KB)
