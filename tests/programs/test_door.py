"""The door of a run called directly: what each tool sends its verb, what it answers, and what it refuses first.

No program runs here, but one double that stands for wasiverse's. ``test_door_runs`` runs the real ones.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import select
from wasiverse import Errno, FileFault, FileRecord
from wasiverse.tools import ToolError

from tests.support.caller_files import ANN, Charge, Provider, body_of, granted, put
from tests.support.programs import Handed, ProgramDouble, completed
from vfs import AsyncToolContext, AsyncVirtualFileSystem, Decision, Step, policy, tool
from vfs.call_ids import current_call
from vfs.deadline import verb_ceilings
from vfs.kernel_store.stamps import stamps_in_turn
from vfs.paths import Path
from vfs.programs.door import (
    DOOR_ASK,
    DOOR_BODY_BYTES,
    DOOR_PROGRAMS,
    DOOR_REQUEST_BYTES,
    DOOR_REQUESTS_PER_VERB_CALL,
    DOOR_ROWS,
    DOOR_SEARCH_ROWS,
    FAULT_CHARACTERS,
    Door,
    door_keywords,
)
from vfs.programs.limits import RunMeter, budget_for
from vfs.programs.store import shared_wasiverse
from vfs.result_errors import ErrorKind, classified
from vfs.results import refused
from vfs.shell.budgets import router_lines
from vfs.shell.host_components import LINE_FACTS
from vfs.storage.backends.memory import InMemoryStorage
from vfs.turns import NO_TURN

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

    from vfs.results import Run
    from vfs.session import AsyncSession

OFFERED: Final = {
    "search": {"query", "limit", "paths", "globs", "globs_not", "ext", "ext_not"},
    "glob": {"pattern", "paths", "kind", "globs_not", "ext", "ext_not", "case_mode", "after", "limit"},
    "grep": {
        "pattern",
        "paths",
        "globs",
        "globs_not",
        "ext",
        "ext_not",
        "case_mode",
        "fixed_strings",
        "word_regexp",
        "invert_match",
        "max_count",
        "output_mode",
    },
    "stat": {"path", "paths"},
    "read": {"path", "paths", "start", "length"},
    "write": {"path", "content", "entries", "if_vid", "if_absent", "append", "parents"},
    "edit": {"path", "old", "new", "replace_all"},
    "delete": {"path", "paths", "cascade", "if_vid"},
}
"""Each tool and its arguments."""

REQUIRED: Final = {"search": ["query"], "glob": ["pattern"], "grep": ["pattern"], "edit": ["path", "old", "new"]}
"""The arguments a tool cannot be called without; a tool not named here has none."""

ARGUMENTS: Final[tuple[tuple[str, dict[str, Any], dict[str, Any]], ...]] = (
    (
        "search",
        {
            "query": "one",
            "limit": 7,
            "paths": ["/w"],
            "globs": ["a"],
            "globs_not": ["b"],
            "ext": ["c"],
            "ext_not": ["d"],
        },
        {"globs": ("a",), "globs_not": ("b",), "ext": ("c",), "ext_not": ("d",)},
    ),
    (
        "glob",
        {
            "pattern": "*",
            "paths": ["/w"],
            "kind": "file",
            "globs_not": ["b"],
            "ext": ["c"],
            "ext_not": ["d"],
            "case_mode": "insensitive",
            "after": "/w/a",
            "limit": 7,
        },
        {"globs_not": ("b",), "ext": ("c",), "ext_not": ("d",)},
    ),
    (
        "grep",
        {
            "pattern": "one",
            "paths": ["/w"],
            "globs": ["a"],
            "globs_not": ["b"],
            "ext": ["c"],
            "ext_not": ["d"],
            "case_mode": "insensitive",
            "fixed_strings": True,
            "word_regexp": True,
            "invert_match": True,
            "max_count": 7,
            "output_mode": "count",
        },
        {"globs": ("a",), "globs_not": ("b",), "ext": ("c",), "ext_not": ("d",)},
    ),
    (
        "write",
        {"path": "/w/a", "content": "x", "if_vid": "v", "if_absent": True, "append": True, "parents": True},
        {"entries": None},
    ),
    ("edit", {"path": "/w/a", "old": "one", "new": "two", "replace_all": True}, {}),
    ("delete", {"path": "/w/a", "cascade": True, "if_vid": "v"}, {"paths": None}),
    ("delete", {"path": "/w/a"}, {"paths": None, "cascade": False, "if_vid": None}),
)
"""Each tool that takes options, a call with none of them at its default, and how the verb is sent what differs."""

BIG: Final = "x" * (DOOR_BODY_BYTES + 1)
"""A text one byte longer than one ``read`` of the door hands over."""


class Router:
    """A router that keeps every verb it is asked for, sends it on where it stands for one, and may answer itself."""

    def __init__(self, fs: Any = None, act: Callable[[str], Awaitable[Any]] | None = None) -> None:
        self._fs = fs
        self._act = act
        self.asked: list[tuple[str, dict[str, Any]]] = []

    def __getattr__(self, verb: str) -> Any:
        if verb not in OFFERED:
            raise AttributeError(verb)

        async def call(*args: Any, **asked: Any) -> Any:
            names = list(inspect.signature(getattr(AsyncVirtualFileSystem, verb)).parameters)[1:]
            sent = {**dict(zip(names, args, strict=False)), **asked}
            assert sent.pop("authority") is ANN
            self.asked.append((verb, sent))
            return await (getattr(self._fs, verb)(**sent, authority=ANN) if self._act is None else self._act(verb))

        return call

    @property
    def verbs(self) -> list[str]:
        return [verb for verb, _ in self.asked]


class Made:
    """A door beside the router and the charge it was handed."""

    def __init__(self, fs: Any = None, *, act: Callable[[str], Awaitable[Any]] | None = None, cwd: str = "/w") -> None:
        self.router = Router(fs, act)
        self.charge = Charge()
        router: Any = self.router
        self.door = Door(router, ANN, Path(cwd), charge=self.charge)

    def none_ran(self) -> bool:
        """Whether nothing was charged and no verb asked for."""
        return (self.charge.count, self.router.asked) == (0, [])


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    yield kernel
    await kernel.close()


@pytest.fixture
def made(fs: AsyncVirtualFileSystem) -> Made:
    return Made(fs)


def kinds(answer: dict[str, Any]) -> list[str]:
    return [error["kind"] for error in answer["errors"]]


def paths(answer: dict[str, Any]) -> list[str]:
    return [row["path"] for row in answer["rows"]]


def refused_first(answer: dict[str, Any], made: Made, *says: str) -> None:
    """*answer* is one invalid ask that says each of *says*, and nothing was charged, called or kept for it."""
    assert (answer["success"], kinds(answer), answer["rows"]) == (False, ["vfs.invalid"], []), answer
    assert all(word in answer["errors"][0]["message"] for word in says), answer
    assert made.none_ran()
    assert (made.door.evidence, made.door.faults) == ([], [])
    json.dumps(answer)


# ---------------------------------------------------------------------------
# What is offered, and to whom
# ---------------------------------------------------------------------------


def test_the_door_offers_eight_tools_named_as_their_verbs(made: Made) -> None:
    offered = {tool.name: tool.input_schema for tool in made.door.tools()}
    assert {name: set(schema["properties"]) for name, schema in offered.items()} == OFFERED
    for name, schema in offered.items():
        verb = inspect.signature(getattr(AsyncVirtualFileSystem, name)).parameters
        assert set(schema["properties"]) - set(verb) <= ({"start", "length"} if name == "read" else set())
        assert schema["additionalProperties"] is False
        assert schema["required"] == REQUIRED.get(name, [])
        assert all(schema["properties"][argument].get("description") for argument in schema["properties"]), name
    assert offered["grep"]["properties"]["output_mode"]["enum"] == ["files", "count"]
    defaults = {
        ("search", "limit"): 10,
        ("glob", "limit"): 1_000,
        ("grep", "output_mode"): "files",
        ("delete", "cascade"): False,
    }
    for (name, argument), default in defaults.items():
        assert offered[name]["properties"][argument]["default"] == default


def test_the_doors_programs_are_the_catalogues() -> None:
    assert {program.name for program in shared_wasiverse().catalog() if program.tools} == DOOR_PROGRAMS


async def test_the_file_system_and_the_guard_are_door_routers(fs: AsyncVirtualFileSystem) -> None:
    """Each of the two takes every keyword the door sends, through a session and through none."""
    await put(fs, "/w/a", "one\n")
    session = await fs.session("s1", principal="ann")
    for router, windows in ((fs, None), (fs._guarded(session._ref, write_guard=True, turn_number=NO_TURN), fs)):
        door = Door(router, ANN, Path("/w"), charge=Charge(), windows=windows)
        for answer in (
            await door.search("one", limit=5, paths=["/w"], globs=["a"], globs_not=["b"], ext_not=["py"]),
            await door.glob("*", paths=["/w"], kind="file", globs_not=["b"], ext_not=["py"], after="/", limit=5),
            await door.grep("one", globs=["a"], globs_not=["b"], ext_not=["py"], fixed_strings=True, max_count=1),
            await door.stat(path="a"),
            await door.read(paths=["a"], start=0, length=10),
            await door.write(path="b", content="x", if_vid="absent", parents=True),
            await door.write(entries={"c": "x"}, if_absent=True),
            await door.write(path="b", content="y", append=True),
            await door.edit("b", "x", "z", replace_all=True),
            await door.delete(paths=["b", "c"]),
        ):
            assert (answer["success"], answer["errors"]) == (True, []), answer
        assert (door.evidence, door.faults) == ([], [])


async def test_door_keywords_by_program_and_ask(made: Made) -> None:
    for program in ("python", "js", "perl"):
        given = door_keywords(program, {DOOR_ASK: "1"}, made.door, 7)
        assert given.keys() == {"tools", "max_tool_requests", "max_tool_request_bytes"}
        assert (given["max_tool_requests"], given["max_tool_request_bytes"]) == (28, DOOR_REQUEST_BYTES)
        assert [tool.name for tool in given["tools"]] == list(OFFERED)
        for env in ({DOOR_ASK: "0"}, {DOOR_ASK: ""}, {DOOR_ASK: "true"}, {}):
            assert door_keywords(program, env, made.door, 7) == {}
    assert door_keywords("jq", {DOOR_ASK: "1"}, made.door, 7) == {}
    assert door_keywords("perl", {DOOR_ASK: "1"}, made.door, 2**63)["max_tool_requests"] == 2**64 - 1
    # With no verb call to make, the program still meets the run's budget and not wasiverse's.
    assert door_keywords("perl", {DOOR_ASK: "1"}, made.door, 0)["max_tool_requests"] == DOOR_REQUESTS_PER_VERB_CALL
    budget = budget_for(router_lines())
    assert not given.keys() & budget.keywords(RunMeter(budget), 1.0).keys()


# ---------------------------------------------------------------------------
# One call
# ---------------------------------------------------------------------------


async def test_a_call_is_one_charge_one_verb_one_step_and_one_row(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/w/a")
    steps: list[str] = []
    parent: list[str] = []
    door = Made(fs)

    @policy
    async def seen(step: Step) -> Decision:
        steps.append(step.verb)
        return Decision.allow()

    @tool
    async def peek(ctx: AsyncToolContext) -> str:
        """Call the door as a program does."""
        call = current_call()
        assert call is not None
        parent.append(call.call_id)
        steps.clear()
        assert (await door.door.stat(path="a"))["success"]
        many = await door.door.stat(paths=["a", *(f"gone{n}" for n in range(DOOR_ROWS - 1))])
        assert paths(many) == ["/w/a"]
        return "done"

    fs.add_policy(seen)
    fs.add_tool(peek)
    assert (await fs.exec("/bin/peek", authority=ANN)).stdout.strip() == "done"
    assert (steps, door.charge.count, door.router.verbs) == (["stat", "stat"], 2, ["stat", "stat"])
    store = fs._kernel_store
    await store.drain()
    calls = store.tables.calls
    rows = await store.query(lambda asked: asked.execute(select(calls).where(calls.c.parent_call_id == parent[0])))
    assert [row.verb for row in rows] == ["stat", "stat"]


async def test_a_relative_path_is_read_from_the_runs_directory(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await put(fs, "/w/a", "one\n")
    door = made.door
    assert paths(await door.stat(path="a")) == ["/w/a"]
    assert paths(await door.stat(paths=["./a", "/w/a", "../w/a"])) == ["/w/a"] * 3
    assert paths(await door.write(entries={"d/b": "x"}, parents=True)) == ["/w/d/b"]
    assert paths(await door.write(path="c", content="x")) == ["/w/c"]
    assert paths(await door.edit("c", "x", "y")) == ["/w/c"]
    assert paths(await door.glob("*", after="a")) == ["/w/c", "/w/d", "/w/d/b"]
    assert paths(await door.glob("*", paths=None, kind="file", limit=1)) == ["/w/a"]
    asked = [sent for verb, sent in made.router.asked if verb == "glob"]
    assert [(sent["pattern"], sent["paths"], sent["after"]) for sent in asked] == [
        ("*", ["/w"], "/w/a"),
        ("*", ["/w"], None),
    ]
    assert paths(await door.grep("one")) == ["/w/a"]
    assert paths(await door.search("one", limit=1)) == ["/w/a"]
    assert "/w/a" in paths(await door.grep("one", paths=["/"]))
    made.router.asked.clear()
    for answer in (await door.glob("*", paths=[]), await door.search("one", paths=[]), await door.stat(paths=[])):
        assert (answer["success"], answer["rows"]) == (True, [])
    assert [sent["paths"] for _, sent in made.router.asked] == [[], [], []]


@pytest.mark.parametrize(("name", "asked", "changed"), ARGUMENTS)
async def test_every_argument_reaches_its_verb(name: str, asked: dict[str, Any], changed: dict[str, Any]) -> None:
    async def answers(verb: str) -> Any:
        return refused(verb, classified(ErrorKind.invalid, detail="none"))

    made = Made(act=answers)
    await getattr(made.door, name)(**asked)
    assert made.router.asked == [(name, {**asked, **changed})]


async def test_an_empty_path_is_refused_with_no_charge_and_no_verb(fs: AsyncVirtualFileSystem, made: Made) -> None:
    """Guards a delete of a variable that was never set, which would remove the run's directory."""
    await put(fs, "/w/a")
    door = made.door
    for answer in (
        await door.delete(path="", cascade=True),
        await door.delete(paths=["a", ""]),
        await door.stat(path=""),
        await door.read(paths=[""]),
        await door.glob("*", after=""),
        await door.glob("*", paths=[""]),
        await door.grep("x", paths=[""]),
        await door.search("x", paths=[""]),
        await door.write(path="", content="x"),
        await door.write(entries={"": "x"}),
        await door.edit("", "a", "b"),
    ):
        refused_first(answer, made, f"{answer['ops'][0]}: a path is empty")
    assert await body_of(fs, "/w/a") == "x\n"


async def test_an_entry_that_cannot_be_made_is_an_answer_and_no_fault(made: Made) -> None:
    door = made.door
    long = "n" * 1_025
    for entries, says in (
        ({"a": "x\0"}, ("write: a: ", "null bytes")),
        ({long: "x"}, ("write: n", "too long")),
        ({"/": "x"}, ("write: /: ", "root")),
        ({"a": "\ud800"}, ("write: a: ",)),
        ({"a": "x", "./a": "y"}, ("write: ./a: ", "twice")),
    ):
        answer = await door.write(entries=entries)
        refused_first(answer, made, *says)
        assert len(json.dumps(answer)) < 4_096
    assert (await door.write(entries={"b": "x", "a": "\0"}))["errors"][0]["path"] == "/w/a"


async def test_an_ask_past_a_bound_is_refused_with_no_charge_and_no_verb(made: Made) -> None:
    door = made.door
    many = [f"f{n}" for n in range(DOOR_ROWS + 1)]
    for call in (door.stat, door.read, door.delete):
        refused_first(await call(paths=many), made, str(DOOR_ROWS))
    refused_first(await door.search("x", paths=many), made, str(DOOR_ROWS))
    refused_first(await door.write(entries=dict.fromkeys(many, "x")), made, str(DOOR_ROWS))
    for limit in (0, DOOR_ROWS + 1):
        refused_first(await door.glob("*", limit=limit), made, "glob: ", "limit", str(DOOR_ROWS))
    for limit in (0, DOOR_SEARCH_ROWS + 1):
        refused_first(await door.search("x", limit=limit), made, "search: ", "limit", str(DOOR_SEARCH_ROWS))
    for length in (0, DOOR_BODY_BYTES + 1):
        refused_first(await door.read(path="a", length=length), made, "read: ", str(DOOR_BODY_BYTES))
    for start in (-1, 2**31, 2**63):
        refused_first(await door.read(path="a", start=start), made, "read: ", "start", str(2**31 - 1))


async def test_the_largest_start_is_one_the_verb_takes(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await put(fs, "/w/a")
    answer = await made.door.read(path="a", start=2**31 - 1)
    assert (answer["success"], paths(answer)) == (True, ["/w/a"]), answer


async def test_grep_needs_three_plain_characters_in_a_row_and_says_so(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await put(fs, "/w/a", "hi 123\n")
    asks: tuple[tuple[str, dict[str, Any]], ...] = (
        (r"\d+", {}),
        ("hi", {}),
        ("hi", {"fixed_strings": True}),
        (r"\d+", {"paths": ["/w/a"], "ext": ["md"]}),
    )
    for pattern, asked in asks:
        answer = await made.door.grep(pattern, **asked)
        assert (answer["success"], kinds(answer)) == (False, ["vfs.invalid.unindexable_pattern"]), pattern
    assert paths(await made.door.grep(r"123|hi \d")) == ["/w/a"]
    (schema,) = (tool.input_schema for tool in made.door.tools() if tool.name == "grep")
    assert "at least three plain characters in a row" in schema["properties"]["pattern"]["description"]


async def test_a_refused_charge_is_the_answer(made: Made) -> None:
    made.charge.spent = Errno.EDQUOT
    answer = await made.door.write(path="a", content="x")
    assert (answer["success"], kinds(answer), answer["ops"]) == (False, ["vfs.budget_exhausted"], ["write"])
    assert (made.charge.count, made.router.asked, made.door.evidence) == (1, [], [])


async def test_a_verb_that_raises_is_a_tool_error_and_a_fault() -> None:
    async def breaks(verb: str) -> Any:
        raise RuntimeError("a secret of the host's" + "y" * 10_000)

    made = Made(act=breaks)
    for call in (made.door.stat(path="a"), made.door.write(path="a", content="x")):
        with pytest.raises(ToolError) as raised:
            await call
        assert str(raised.value) in ("stat failed (internal error)", "write failed (internal error)")
    assert [fault.tool for fault in made.door.faults] == ["stat", "write"]
    assert all(fault.error.startswith("RuntimeError: a secret of") for fault in made.door.faults)
    assert all(len(fault.error) <= 1_000 for fault in made.door.faults)


async def test_odd_input_is_never_a_fault_of_vfs(fs: AsyncVirtualFileSystem, made: Made) -> None:
    """Guards a program's own mistake that is told to the host as a fault of vfs.

    A lone surrogate is not among them, since wasiverse refuses one before the door is reached.
    """
    await put(fs, "/w/a", "one\n")
    door, odd = made.door, ("\0", "a\nb", "x" * 2_000)
    for text in odd:
        for answer in (
            await door.stat(path=text),
            await door.read(paths=["a", text]),
            await door.delete(path=text),
            await door.write(path=text, content="x"),
            await door.edit(text, "a", "b"),
            await door.glob(text),
            await door.glob("*", after=text),
            await door.glob("*", paths=[text]),
            await door.grep(text),
            await door.grep("one", globs=[text], ext=[text]),
            await door.search(text, globs=[text]),
        ):
            json.dumps(answer)
    for answer in (
        await door.write(path="a", content="\0"),
        await door.edit("a", "one", "\0"),
        await door.edit("a", "", "x"),
        await door.write(path="a", content="x", if_vid="no vid"),
        await door.write(path="a", content="x", entries={"b": "x"}),
        await door.stat(),
        await door.stat(path="a", paths=["a"]),
        await door.write(),
    ):
        assert answer["success"] is False
    json.dumps(await door.grep("one", max_count=2**70))
    assert door.faults == []


# ---------------------------------------------------------------------------
# What a read hands over
# ---------------------------------------------------------------------------


async def test_a_whole_body_keeps_its_vid(fs: AsyncVirtualFileSystem, made: Made) -> None:
    for body in ("", "é" * 1_500_000, "x" * DOOR_BODY_BYTES):
        row = await put(fs, "/w/a", body)
        asks: tuple[dict[str, Any], ...] = ({}, {"start": 0}, {"length": DOOR_BODY_BYTES})
        for asked in asks:
            answer = await made.door.read(path="a", **asked)
            (read,) = answer["rows"]
            assert (answer["success"], read["vid"], read["content"] == body) == (True, row.vid, True)


async def test_a_part_that_was_asked_for_has_no_vid(fs: AsyncVirtualFileSystem, made: Made) -> None:
    row = await put(fs, "/w/a", "жзий")
    asks: tuple[tuple[dict[str, Any], str, int, int], ...] = (
        ({"length": 5}, "жзи", 0, 6),
        ({"start": 4}, "ий", 4, 4),
        ({"start": 100}, "", 8, 0),
    )
    for asked, body, start, length in asks:
        (read,) = (await made.door.read(path="a", **asked))["rows"]
        assert (read["content"], read["range_length"], "vid" in read) == (body, length, False)
        assert read["range_start"] == start or length == 0
    (whole,) = (await made.door.read(path="a", length=100))["rows"]
    assert whole["vid"] == row.vid
    assert made.door.evidence == []


async def test_a_part_that_was_not_asked_for_is_an_error(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await put(fs, "/w/big", BIG)
    await put(fs, "/w/one", "1")
    await put(fs, "/w/two", "2")
    told = f"read: /w/big is {len(BIG)} bytes; read it with start and length"
    truncated = "vfs.budget_exhausted.truncated"

    alone = await made.door.read(path="big")
    assert (alone["success"], alone["rows"], kinds(alone)) == (False, [], [truncated])
    assert (alone["errors"][0]["path"], alone["errors"][0]["message"].endswith(told)) == ("/w/big", True)
    assert [str(fact.path) for fact in made.door.evidence] == ["/w/big"]

    first = await made.door.read(paths=["big", "one"])
    assert (first["success"], first["rows"]) == (False, [])
    assert sorted((error["kind"], error["severity"]) for error in first["errors"]) == [
        (truncated, "error"),
        (truncated, "warning"),
    ]

    fresh = Made(fs)
    between = await fresh.door.read(paths=["one", "big", "two"])
    assert (between["success"], paths(between), kinds(between)) == (True, ["/w/one"], [truncated])
    assert (between["errors"][0]["severity"], "path" in between["errors"][0]) == ("warning", False)
    assert fresh.door.evidence == []

    parts, start = [], 0
    while start < len(BIG):
        (row,) = (await fresh.door.read(path="big", start=start))["rows"]
        parts.append(row["content"])
        start = row["range_start"] + row["range_length"]
    assert ("".join(parts) == BIG, len(parts)) == (True, 2)


async def test_a_bytes_file_is_a_row_with_its_vid_and_no_content() -> None:
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    made = Made(fs)
    row = await put(fs, "/w/b.csv", b"a,b\n\xff,2\n")
    for _ in ("before", "after"):
        answer = await made.door.read(path="b.csv")
        (read,) = answer["rows"]
        assert (read["source"], read["vid"], "content" in read, "data" in read) == ("bytes", row.vid, False, False)
        assert "content" not in read["populated"]
        assert (await storage.rebuild()).success
    await fs.close()


async def test_the_kernels_own_files_are_read_whole(made: Made) -> None:
    answer = await made.door.read(paths=["/bin/cat"])
    (read,) = answer["rows"]
    assert (answer["success"], read["range_length"]) == (True, len(read["content"].encode()))


async def test_a_refused_verb_is_an_answer(fs: AsyncVirtualFileSystem, made: Made) -> None:
    for path in ("/w/a", "/hidden/a", "/w/denied"):
        await put(fs, path)
    await granted(fs, w="read_write")

    @policy
    async def closed(step: Step) -> Decision:
        return Decision.deny("closed") if step.touches("/w/denied") else Decision.allow()

    fs.add_policy(closed)
    gone, hidden = await made.door.read(path="/hidden/gone"), await made.door.read(path="/hidden/a")
    assert kinds(gone) == kinds(hidden) == ["vfs.not_found"]
    assert gone["errors"][0]["message"] == hidden["errors"][0]["message"]
    assert kinds(await made.door.read(path="denied")) == ["vfs.permission_denied.policy"]
    mixed = await made.door.read(paths=["a", "/hidden/a"])
    assert (mixed["success"], paths(mixed), kinds(mixed)) == (False, ["/w/a"], ["vfs.not_found"])


async def test_150_refused_paths_answer_a_rollup(made: Made) -> None:
    answer = await made.door.read(paths=[f"gone{n}" for n in range(150)])
    assert answer["success"] is False
    assert 1 <= len(answer["errors"]) <= LINE_FACTS + 1
    assert any("vfs.rollup" in error.get("data", {}) for error in answer["errors"])


async def test_a_tighter_ceiling_binds(fs: AsyncVirtualFileSystem, made: Made) -> None:
    for name in ("a", "b"):
        await put(fs, f"/w/{name}", "x" * 80)
    with verb_ceilings(read_bytes=100):
        answer = await made.door.read(paths=["a", "b"])
    assert (paths(answer), kinds(answer)) == (["/w/a"], ["vfs.budget_exhausted.truncated"])


async def test_an_edit_past_the_body_bound_is_refused(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await put(fs, "/w/a", "x" * DOOR_BODY_BYTES)
    answer = await made.door.edit("a", "x", "yy", replace_all=True)
    assert (answer["success"], kinds(answer)) == (False, ["vfs.invalid"])
    assert await body_of(fs, "/w/a") == "x" * DOOR_BODY_BYTES


# ---------------------------------------------------------------------------
# A stop, and what the run is shown
# ---------------------------------------------------------------------------


async def test_settled_waits_for_the_verb() -> None:
    begun, held, ended = asyncio.Event(), asyncio.Event(), []

    async def lands(verb: str) -> Any:
        begun.set()
        try:
            await held.wait()
        except asyncio.CancelledError:
            await held.wait()
            ended.append(verb)
            raise

    made = Made(act=lands)
    await made.door.settled()
    call = asyncio.create_task(made.door.write(path="a", content="x"))
    await begun.wait()
    call.cancel()
    settled = asyncio.create_task(made.door.settled())
    for _ in range(5):
        await asyncio.sleep(0)
    settled.cancel()
    for _ in range(5):
        await asyncio.sleep(0)
    assert (settled.done(), ended) == (False, [])
    held.set()
    with pytest.raises(asyncio.CancelledError):
        await settled
    assert (ended, call.cancelled(), made.door._tasks) == (["write"], True, set())


async def test_a_call_that_ended_is_let_go(fs: AsyncVirtualFileSystem, made: Made) -> None:
    await asyncio.create_task(made.door.stat(path="gone"))
    await asyncio.sleep(0)
    assert made.door._tasks == set()
    await made.door.settled()


async def test_what_the_door_keeps_as_evidence(fs: AsyncVirtualFileSystem, made: Made) -> None:
    vid = (await put(fs, "/w/a")).vid
    await put(fs, "/w/a", "theirs")
    door = made.door
    await door.read(paths=[f"gone{n}" for n in range(150)])
    await door.stat(path="nothing")
    await door.read(path="/etc/x")
    await door.write(path="", content="x")
    await door.glob("*", paths=["/w/none"])
    assert kinds(await door.write(path="a", content="mine", if_vid=vid)) == ["vfs.conflict"]
    assert kinds(await door.edit("a", "never", "x")) == ["vfs.invalid"]
    assert kinds(await door.delete(path="none")) == ["vfs.not_found"]
    changes = [(fact.kind, str(fact.path)) for fact in door.evidence[:3]]
    assert changes == [
        (ErrorKind.conflict, "/w/a"),
        (ErrorKind.invalid, "/w/a"),
        (ErrorKind.not_found, "/w/none"),
    ]
    named = [str(fact.path) for fact in door.evidence[3:]]
    assert (len(named), named[0]) == (LINE_FACTS + 1, "/w/gone0")
    assert {"/w/nothing", "/etc/x"}.isdisjoint(named)
    assert {fact.severity for fact in door.evidence} == {"warning"}


async def test_an_ordinary_miss_is_no_evidence(made: Made) -> None:
    await made.door.stat(path="nothing")
    await made.door.read(path="/etc/x")
    assert made.door.evidence == []


async def test_a_kept_refusal_is_bounded_and_the_programs_answer_is_whole(
    fs: AsyncVirtualFileSystem, made: Made
) -> None:
    """Guards an ``exec`` whose answer holds, as warnings, all the text a program sent in the calls it was refused."""
    await put(fs, "/w/a")
    for n in range(5):
        pattern = f"({n}" + "x" * 100_000
        answer = await made.door.grep(pattern)
        assert pattern in answer["errors"][0]["message"]
    kept = made.door.evidence
    assert (len(kept), {len(fact.message) for fact in kept}) == (5, {FAULT_CHARACTERS})

    long = "n" * 100_000
    assert long in json.dumps(await made.door.read(path=long))
    assert not (await made.door.write(path=long, content="x"))["success"]
    kept = made.door.evidence
    assert len(kept) == 7
    assert all(len(fact.model_dump_json().encode()) < 2 * FAULT_CHARACTERS for fact in kept)


async def test_the_ask_adds_three_keywords_and_its_refusals_join_the_files(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    async def calls(run: Handed) -> Any:
        assert not (await run.tool("write", path="/bin/x", content="x"))["success"]
        with pytest.raises(ToolError):
            await run.tool("stat", path="/w/a")
        return completed(files=FileRecord(faults=(FileFault("open", "/a", "TypeError: a secret"),)))

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("a secret")

    double.act = calls
    kernel: Any = fs
    kernel.stat = broken
    with caplog.at_level(logging.ERROR, "vfs.programs.words"):
        ran = await fs.exec("/bin/perl", env={DOOR_ASK: "1"}, authority=ANN)
    assert (ran.success, len(ran.errors)) == (True, 2), ran
    assert (str(ran.errors[0].path), ran.errors[1].kind) == ("/bin/x", ErrorKind.internal)
    assert "secret" not in str(ran)
    assert caplog.messages == ["perl: the file call open of /a failed inside vfs, and 1 more: TypeError: a secret"]


async def test_a_door_that_failed_alone_is_named_in_the_log(
    fs: AsyncVirtualFileSystem, double: ProgramDouble, caplog: pytest.LogCaptureFixture
) -> None:
    async def calls(run: Handed) -> Any:
        for _ in range(2):
            with pytest.raises(ToolError):
                await run.tool("stat", path="/w/a")
        return completed()

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("a secret")

    double.act = calls
    kernel: Any = fs
    kernel.stat = broken
    with caplog.at_level(logging.ERROR, "vfs.programs.words"):
        ran = await fs.exec("/bin/perl", env={DOOR_ASK: "1"}, authority=ANN)
    assert [error.kind for error in ran.errors] == [ErrorKind.internal]
    assert ran.errors[0].message.endswith("a call through the door failed inside vfs; the host's log holds the cause")
    assert caplog.messages == ["perl: the door's stat failed inside vfs, and 1 more: RuntimeError: a secret"]


# ---------------------------------------------------------------------------
# Through a session, and beside the program's own files
# ---------------------------------------------------------------------------


def _through(fs: AsyncVirtualFileSystem, session: AsyncSession) -> Door:
    """The door of one run called through *session*, as ``exec`` makes it."""
    guard = fs._guarded(session._ref, write_guard=True, turn_number=NO_TURN)
    return Door(guard, ANN, Path("/w"), charge=Charge(), windows=fs)


async def test_through_a_session_a_door_change_is_held_and_can_be_put_back(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    await put(fs, "/w/a", "first")
    await put(fs, "/w/b", "first")
    session = await fs.session("s1", principal="ann")
    answers: list[dict[str, Any]] = []

    async def ran(*calls: tuple[str, dict[str, Any]]) -> Run:
        """One run of the session that makes each of *calls* through its door."""

        async def act(run: Handed) -> Any:
            answers.extend([await run.tool(name, **asked) for name, asked in calls])
            return completed()

        double.act = act
        return await session.exec("/bin/perl", cwd="/w", env={DOOR_ASK: "1"})

    await session.start_turn("t1")
    await ran(("read", {"path": "a"}))
    await put(fs, "/w/a", "theirs")
    refused = await ran(("write", {"path": "a", "content": "mine"}))
    assert kinds(answers[-1]) == ["vfs.conflict.changed"]
    assert [(fact.kind, str(fact.path)) for fact in refused.errors] == [(ErrorKind.changed, "/w/a")]
    await session.start_turn("t2")
    await ran(("write", {"path": "new", "content": "x"}), ("edit", {"path": "b", "old": "first", "new": "second"}))
    assert (await body_of(fs, "/w/new"), await body_of(fs, "/w/b")) == ("x", "second")
    store = fs._kernel_store
    await store.drain()
    calls = store.tables.calls
    rows = await store.query(lambda asked: asked.execute(select(calls).where(calls.c.session_id == "s1")))
    beneath = {(row.turn_id, row.verb) for row in rows if row.parent_call_id is not None}
    assert beneath == {("t1", "read"), ("t1", "write"), ("t2", "write"), ("t2", "edit")}
    await session.rewind(before_turn="t2", files=True)
    assert (await body_of(fs, "/w/new"), await body_of(fs, "/w/b")) == (None, "first")


async def test_a_body_not_handed_over_leaves_no_stamp(fs: AsyncVirtualFileSystem) -> None:
    """Guards a session whose next write lands over a change that no read of it ever showed."""
    session = await fs.session("s1", principal="ann")
    cases: list[tuple[str, str | bytes, dict[str, Any], bool]] = [
        ("whole", "theirs", {}, True),
        ("part", "theirs", {"length": 2}, True),
        ("big", BIG, {}, False),
        ("bytes", b"\xff\0", {}, False),
        ("past", "theirs", {"start": 100}, False),
    ]
    for name, theirs, asked, moves in cases:
        await put(fs, f"/w/{name}", "first")
        await session.read(f"/w/{name}")
        await put(fs, f"/w/{name}", theirs)
        await _through(fs, session).read(path=name, **asked)
        written = await session.write(path=f"/w/{name}", content="mine")
        assert (written.success, [error.kind for error in written.errors]) == (
            (True, []) if moves else (False, [ErrorKind.changed])
        ), name
    gone = await _through(fs, session).read(path="none")
    assert kinds(gone) == ["vfs.not_found"]
    store = fs._kernel_store
    await store.drain()
    held = (await stamps_in_turn(store, session._ref, ["/w/none"], NO_TURN)).stamps
    assert held["/w/none"].vid is None


async def test_a_run_of_a_session_leaves_no_stamp_of_a_body_not_handed_over(
    fs: AsyncVirtualFileSystem, double: ProgramDouble
) -> None:
    session = await fs.session("s1", principal="ann")
    await put(fs, "/w/a", "first")
    await session.read("/w/a")
    await put(fs, "/w/a", BIG)

    async def reads(run: Handed) -> Any:
        await run.tool("read", path="/w/a")
        return completed()

    double.act = reads
    await session.exec("/bin/perl", env={DOOR_ASK: "1"})
    written = await session.write(path="/w/a", content="mine")
    assert [error.kind for error in written.errors] == [ErrorKind.changed]


async def test_a_door_write_beneath_an_open_file_leaves_the_close_estale(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/w/a", "first")
    files, door = Provider(fs, ANN), Made(fs).door
    writing = await files.writing("/w/a", "w")
    await files.files.write(writing, b"mine", offset=0)
    assert (await door.write(path="a", content="the door's"))["success"]
    assert await files.closed(writing) is Errno.ESTALE
    assert await body_of(fs, "/w/a") == "the door's"

    await put(fs, "/w/long", "x" * (3 << 20))
    reading = await files.opened("/w/long")
    assert (await door.write(path="long", content="y" * (3 << 20)))["success"]
    assert await files.files.read_at(reading, 2 << 20, 10) is Errno.ESTALE
