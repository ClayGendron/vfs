"""What the pages say of the programs a line can run, held to the code: the words, the names kept, and the errnos."""

from __future__ import annotations

import re
from typing import Final

from tests.lint.shapes import REPO
from vfs import AsyncVirtualFileSystem, Authority
from vfs.paths import Path
from vfs.programs.caller_files import ERRNO_OF
from vfs.programs.door import (
    DOOR_ASK,
    DOOR_BODY_BYTES,
    DOOR_PROGRAMS,
    DOOR_REQUEST_BYTES,
    DOOR_ROWS,
    DOOR_SEARCH_ROWS,
    Door,
)
from vfs.programs.store import PROGRAM_WORDS
from vfs.programs.words import served_words

PAGE: Final = (REPO / "documentation/reference/programs.md").read_text(encoding="utf-8")


def _rows(text: str, heading: str) -> list[list[str]]:
    """The cells of each row of the first table after *heading*, the head of the table left out."""
    table = re.search(r"(?:^\|.*\n)+", text[text.index(heading) :], re.MULTILINE)
    assert table is not None
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[0].splitlines()[2:]]


def _names(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


def test_the_page_lists_each_served_word_beside_its_program() -> None:
    listed = {word: _names(program)[0] for program, words in _rows(PAGE, "## The Words") for word in _names(words)}
    assert listed == served_words(frozenset(PROGRAM_WORDS.values()))


def test_the_tool_page_names_every_word_a_tool_cannot_take() -> None:
    page = (REPO / "documentation/how-to/give-an-agent-a-tool.md").read_text(encoding="utf-8")
    sentence = page[page.index("The names are `awk`") :].partition("[The Programs")[0]
    assert _names(sentence) == sorted(PROGRAM_WORDS)


def test_the_production_page_gives_every_word_that_closes_a_program() -> None:
    page = (REPO / "documentation/how-to/take-vfs-to-production.md").read_text(encoding="utf-8")
    rows = _rows(page, "**To close a program, close each of its words.**")
    served = served_words(frozenset(PROGRAM_WORDS.values()))
    assert {program for programs, _ in rows for program in _names(programs)} == set(served.values())
    for programs, closed in rows:
        if named := _names(closed):
            (program,) = _names(programs)
            assert named == [f"/bin/{word}" for word, of in served.items() if of == program]


def test_the_page_gives_each_kind_the_errno_a_program_sees() -> None:
    told = {kind: _names(errnos) for errnos, kinds in _rows(PAGE, "### What an Error Means") for kind in _names(kinds)}
    for kind, errno in ERRNO_OF.items():
        parent = str(kind.value).rpartition(".")[0]
        assert errno.name in told.get(kind.value, told.get(parent, [])), kind


def test_the_page_gives_each_tool_of_the_door_and_its_arguments() -> None:
    door = Door(AsyncVirtualFileSystem(), Authority.anonymous(), Path("/"), charge=lambda: None)
    schemas = {tool.name: tool.input_schema for tool in door.tools()}
    told = {_names(tool)[0]: arguments for tool, arguments in _rows(PAGE, "### The Eight Tools")}
    assert {name: set(_names(arguments)) for name, arguments in told.items()} == {
        name: set(schema["properties"]) for name, schema in schemas.items()
    }
    for name, arguments in told.items():
        assert re.findall(r"\*\*`(\w+)`\*\*", arguments) == schemas[name]["required"]
    assert {_names(program)[0] for program, _ in _rows(PAGE, "## The Door")} == DOOR_PROGRAMS
    assert f"`{DOOR_ASK}=1`" in PAGE


def test_the_page_gives_the_bounds_of_the_door() -> None:
    bounds = [bound for _, bound in _rows(PAGE, "### Bounds")]
    mebibytes = [f"{size >> 20} MiB" for size in (DOOR_BODY_BYTES, DOOR_REQUEST_BYTES)]
    rows = [f"{DOOR_ROWS:,}", f"{DOOR_SEARCH_ROWS:,}", f"{DOOR_ROWS:,}"]
    assert bounds == [mebibytes[0], *rows, "1 MiB", mebibytes[1], "16 MiB"]
