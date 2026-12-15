"""A turn of a session, a page of turns, and the text a session's shell state is stored as.

A turn is one message of a conversation and everything done to answer it.
The host names it with an id, and vfs numbers it. A handle that has
started no turn files what it does under :data:`NO_TURN`, which is
outside every turn. A session's shell keeps its working directory and
its exported variables between two lines, as one text:

```python
state = ShellState("/notes", (("HOME", "/"), ("PATH", "/usr/bin:/bin")))
encode_shell_state(
    state
)  # '{"cwd":"/notes","env":{"HOME":"/","PATH":"/usr/bin:/bin"}}'
decode_shell_state(encode_shell_state(state)) == state  # True
```
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from datetime import datetime

NO_TURN: Final = 0
"""The number of everything a session does outside any turn; no turn holds it and no rewind reaches it."""

TURNS_PAGE_DEFAULT: Final = 100
"""The turns one page holds when the caller names no limit."""

_NO_STATE: Final = "no stored shell state"

# ---------------------------------------------------------------------------
# A turn and a page of turns
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Turn:
    """One turn of a session: the id the host gave it, the number vfs gave it, and when it was first stored.

    A later turn has a higher ``number``, and a number is never given
    twice in one session. ``started_at`` is shown and never compared:
    the order of a session's turns is their numbers.
    """

    id: str
    number: int
    started_at: datetime


@dataclass(frozen=True, slots=True)
class TurnPage:
    """One page of a session's turns, oldest first.

    ``next_after`` is the value to pass as ``after`` for the next page,
    and ``None`` on the last page.
    """

    rows: tuple[Turn, ...]
    next_after: str | None


# ---------------------------------------------------------------------------
# The shell's state
# ---------------------------------------------------------------------------


class ShellState(NamedTuple):
    """What a session keeps of its shell between two lines: the directory, and the exported variables by name."""

    cwd: str
    env: tuple[tuple[str, str], ...]


def encode_shell_state(state: ShellState) -> str:
    """The one text *state* is stored as: a JSON object with sorted keys and no spaces.

    Two equal states are one text, whatever order their variables came
    in. A control character is written as an escape, so the text holds
    no NUL, and every other character is written as itself.
    """
    document = {"cwd": state.cwd, "env": dict(state.env)}
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def decode_shell_state(text: str) -> ShellState:
    """The state *text* holds, its variables sorted by name; ``ValueError`` when it is no stored state."""
    try:
        document = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError(_NO_STATE) from None
    if not isinstance(document, dict) or document.keys() != {"cwd", "env"}:
        raise ValueError(_NO_STATE)
    cwd, env = document["cwd"], document["env"]
    if not isinstance(cwd, str) or not isinstance(env, dict):
        raise ValueError(_NO_STATE)
    if not all(isinstance(value, str) for value in env.values()):
        raise ValueError(_NO_STATE)
    return ShellState(cwd, tuple(sorted(env.items())))
