"""What the first line of a stored script names: a word and its option, a use the kernel does not take, or neither.

Nothing here runs a script. ``tests/programs/test_word_scripts.py`` holds which of the names are words.
"""

from __future__ import annotations

import re
from typing import Any, Final

import pytest

from tests.lint.shapes import REPO
from tests.support.caller_files import ANN
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.programs.store import PROGRAM_WORDS
from vfs.results import ErrorKind, ResultError, Rows
from vfs.shell.scripts import FIRST_LINE_BYTES, FirstLine, read_stored_script

SCRIPT: Final = Path("/work/s")
BOUND: Final = 1 << 20


class _Holds:
    """A router whose one file is a script of *body*, as text or as bytes."""

    def __init__(self, body: str | bytes) -> None:
        self._body = body

    async def read(self, path: str, *, columns: frozenset[str], **asked: Any) -> Rows[EntryRow]:
        source: Any = "bytes" if isinstance(self._body, bytes) else "text"
        name = "data" if source == "bytes" else "content"
        body: dict[str, Any] = {name: self._body} if name in columns else {}
        return Rows(ops=("read",), rows=[EntryRow(path=Path(path), executable=True, source=source, **body)])


async def _loaded(body: str | bytes, **asked: Any) -> str | FirstLine | list[ResultError]:
    router: Any = _Holds(body)
    return await read_stored_script(router, SCRIPT, source_bytes=BOUND, authority=ANN, **asked)


async def _named(body: str | bytes) -> FirstLine:
    loaded = await _loaded(body)
    assert isinstance(loaded, FirstLine), loaded
    return loaded


def _said(error: ResultError | None) -> tuple[Any, str, str]:
    assert error is not None
    return error.kind, str(error.path), error.message.partition(": ")[2]


def _missing(shown: str) -> tuple[Any, str, str]:
    return ErrorKind.wrong_kind, str(SCRIPT), f"{shown}: bad interpreter: No such file or directory"


NAMED: Final[dict[str | bytes, tuple[str, str | None, str]]] = {
    "#!/usr/bin/env python3\nprint(1)\n": ("python3", None, "python3"),
    "#!/bin/python3\n": ("python3", None, "/bin/python3"),
    "#! /usr/local/bin/python3\n": ("python3", None, "/usr/local/bin/python3"),
    "#! \t/usr/bin/python3\t -u \t\n": ("python3", "-u", "/usr/bin/python3"),
    "#!/usr/bin/python3 -u -B\n": ("python3", "-u -B", "/usr/bin/python3"),
    "#!/usr/bin/python3 -u \t -B \n": ("python3", "-u \t -B", "/usr/bin/python3"),
    "#!/usr/bin/awk -f\n{ n++ }\n": ("awk", "-f", "/usr/bin/awk"),
    "\ufeff#!/usr/bin/perl -w\n": ("perl", "-w", "/usr/bin/perl"),
    "#!/usr/bin/perl": ("perl", None, "/usr/bin/perl"),
    b"#!/usr/bin/env \t perl \nprint 1;\n": ("perl", None, "perl"),
}
"""Each first line, the word and the option it names, and how the interpreter is shown where no such word is served."""


@pytest.mark.parametrize("body", NAMED)
async def test_what_each_first_line_names(body: str | bytes) -> None:
    word, option, shown = NAMED[body]
    line = await _named(body)
    assert (line.word, line.option, line.misuse) == (word, option, None)
    assert _said(line.absent) == _missing(shown)


async def test_each_first_line_of_the_page_names_a_word_of_its_program() -> None:
    page = (REPO / "documentation/reference/programs.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `(\w+)` \| `(#!.*)` \|$", page, re.MULTILINE)
    assert len(rows) == 5
    for program, line in rows:
        named = await _named(line)
        assert (PROGRAM_WORDS[named.word], named.misuse) == (program, None)


@pytest.mark.parametrize(
    ("body", "word", "shown"),
    [
        ("#!/usr/bin/perl\r\n", "perl\r", r"/usr/bin/perl\x0d"),
        ("#!/usr/bin/env python3\r\n", "python3\r", r"python3\x0d"),
        ("#!/usr/bin/env /usr/bin/perl\n", "/usr/bin/perl", "/usr/bin/perl"),
        ("#!/usr/bin/\n", "", "/usr/bin/"),
    ],
)
async def test_a_name_that_can_be_no_word_keeps_todays_answer(body: str, word: str, shown: str) -> None:
    line = await _named(body)
    assert (line.word, line.option, line.misuse) == (word, None, None)
    assert _said(line.absent) == _missing(shown)


@pytest.mark.parametrize(
    ("line", "word"), [("env -S awk -f", "awk"), ("env python3 -u", "python3"), ("env -i perl", "perl")]
)
async def test_env_with_an_option_or_a_second_word_is_a_misuse(line: str, word: str) -> None:
    named = await _named(f"#!/usr/bin/{line}\n")
    assert (named.word, named.option) == (word, None)
    detail = (
        "bad interpreter: env is taken here with the program's name alone; "
        f"for an option write #!/usr/bin/{word} <option>"
    )
    assert _said(named.misuse) == (ErrorKind.wrong_kind, str(SCRIPT), detail)
    assert _said(named.absent) == _missing(word)


async def test_an_option_that_ends_in_a_blank_a_path_drops_is_a_misuse() -> None:
    """Guards an awk script with Windows line ends that runs nothing and exits 0: its program is then a folder."""
    returns = "bad interpreter: the #! line ends in a carriage return; save the script with Unix line ends"
    blank = "bad interpreter: the #! line ends in a blank that is no space or tab"
    for option, detail in {
        "-f\r": returns,
        "\r": returns,
        "-f\u00a0\r": returns,
        "-f\u00a0": blank,
        "-f\r\u00a0": blank,
        "-f\u2003": blank,
        "-f\x0b": blank,
    }.items():
        named = await _named(f"#!/usr/bin/awk {option}\n{{ n++ }}\r\n")
        assert (named.word, named.option) == ("awk", option)
        assert _said(named.misuse) == (ErrorKind.wrong_kind, str(SCRIPT), detail)
        assert _said(named.absent) == _missing("/usr/bin/awk")


async def test_the_longest_first_line_taken_and_the_first_refused() -> None:
    """Guards an option cut in silence, which runs something else, and one as long as the script."""
    start = "/usr/bin/perl "
    room = FIRST_LINE_BYTES - len(start)
    assert (FIRST_LINE_BYTES, room) == (253, 239)
    longest = await _named(f"#!{start}{'x' * room}\n{'y' * 500}\n")
    assert (longest.option, longest.misuse) == ("x" * room, None)
    refused = (ErrorKind.wrong_kind, str(SCRIPT), "bad interpreter: the #! line is longer than 253 bytes")
    for long in (
        f"{start}{'x' * (room + 1)}",
        f"{start}{'é' * (room // 2 + 1)}",
        f"/usr/bin/env -S perl {'x' * 253}",
        f"{start}{chr(0xD800) * (room // 3 + 1)}",
    ):
        named = await _named(f"#!{long}\n")
        assert (named.word, _said(named.misuse)) == ("perl", refused)
    short = await _named(f"#!{start}{chr(0xD800)}\n")
    assert (short.option, short.misuse) == (chr(0xD800), None)
    torn = await _named(f"#!/usr/bin/env -i {chr(0xD800)}\n")
    assert (torn.word, torn.misuse is None) == (chr(0xD800), False)


async def test_the_shells_forms_and_the_nameless_lines_answer_as_before() -> None:
    for body in ("echo\n", "#!/bin/bash\n", "#!/usr/bin/env bash\n", f"#!/bin/bash{' ' * 300}\n"):
        assert await _loaded(body) == body
    for body, detail in {
        "#!/bin/bash -e\n": "bad interpreter: a word after the shell's name on the #! line is not taken; "
        "set the option with set on the next line",
        "#!\n": "bad interpreter: the #! line names nothing",
        "#!python3\n": "python3: bad interpreter: No such file or directory",
        "#!/usr/bin/env\n": "/usr/bin/env: bad interpreter: No such file or directory",
        "#!/usr/bin/env -i\n": "/usr/bin/env: bad interpreter: No such file or directory",
    }.items():
        loaded = await _loaded(body)
        assert isinstance(loaded, list)
        assert [_said(error) for error in loaded] == [(ErrorKind.wrong_kind, str(SCRIPT), detail)]
    perl = "#!/usr/bin/perl\nprint 1;\n"
    assert await _loaded(perl, require_executable=False, check_shebang=False) == perl
