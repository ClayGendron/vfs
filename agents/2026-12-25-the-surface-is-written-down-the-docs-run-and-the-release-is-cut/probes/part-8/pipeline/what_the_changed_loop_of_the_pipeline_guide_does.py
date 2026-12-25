"""Run the pipeline guide's cells with the changed loop, then again with sends that fail, and count what was sent."""

from __future__ import annotations

import contextlib
import io
from typing import Any

from vfs import ErrorKind, VirtualFileSystem
from vfs.result_errors import classified
from vfs.results import Rows

SETUP = '''
from vfs import Authority, VirtualFileSystem

fs = VirtualFileSystem()
loader = Authority.system()
'''
ENTRIES = '''
from vfs import Entry


def tickets():
    for number in range(2_500):
        yield Entry(
            path=f"/tickets/{number // 100:02}/{number}.md",
            content=f"# Ticket {number}\\n\\nFrom the export.",
        )
'''
LOOP = '''
import time

from itertools import islice

from vfs import ErrorKind


def asks_again(answer):
    return not answer.success and any(
        error.retryable or error.kind == ErrorKind.in_doubt
        for error in answer.errors
    )


def write_batch(batch, key):
    for wait in (1, 5, 25, None):
        answer = fs.write(
            entries=batch,
            parents=True,
            request_key=key,
            authority=loader,
        )
        if wait is None or not asks_again(answer):
            return answer
        time.sleep(wait)
'''
LOAD = '''
source = tickets()
number = 0
while batch := list(islice(source, 1_000)):
    key = f"tickets-2026-12-25-{number}"
    answer = write_batch(batch, key)
    if not answer.success:
        raise RuntimeError(str(answer))
    print(answer)
    number += 1
'''
TWICE = '''
first = list(islice(tickets(), 1_000))
again = write_batch(first, "tickets-2026-12-25-0")
print([str(error.kind) for error in again.errors])
print(again.success)
'''
BAD = '''
bad = [
    Entry(path="/tickets/new.md", content="A new ticket."),
    Entry(path="/tickets/00", content="This is a folder."),
]
answer = write_batch(bad, "tickets-2026-12-25-bad")
print(answer.errors[0].path, answer.errors[0].kind)
print(fs.stat("/tickets/new.md").success)
'''
CELLS = [SETUP, ENTRIES, LOOP, LOAD, TWICE, BAD]


def run(cells: list[str], names: dict[str, Any]) -> str:
    shown = io.StringIO()
    with contextlib.redirect_stdout(shown):
        for number, cell in enumerate(cells, 1):
            exec(compile(cell, f"cell {number}", "exec"), names)  # noqa: S102
    return shown.getvalue()


class Between:
    """A file system whose write answers as *script* says: ``refuse``, ``lose`` the reply, or ``pass``."""

    def __init__(self, fs: VirtualFileSystem, script: list[str]) -> None:
        self.fs, self.script, self.keys = fs, script, []

    def write(self, **asked: Any) -> Any:
        self.keys.append(asked["request_key"])
        act = self.script.pop(0) if self.script else "pass"
        if act == "refuse":
            return Rows(ops=("write",), errors=[classified(ErrorKind.unavailable, retryable=True)])
        answer = self.fs.write(**asked)
        if act == "lose":
            return Rows(ops=("write",), errors=[classified(ErrorKind.in_doubt, retryable=False)])
        return answer

    def stat(self, *args: Any, **asked: Any) -> Any:
        return self.fs.stat(*args, **asked)


print("widest line of a cell:", max(len(line) for cell in CELLS for line in cell.splitlines()))
names: dict[str, Any] = {}
print("\n## The page as written\n")
for number, cell in enumerate(CELLS, 1):
    print(f"cell {number}:\n{run([cell], names)}")
names["fs"].close()

for title, script in (
    ("Every send is refused", ["refuse"] * 9),
    ("The first send lands and its reply is lost", ["lose"]),
    ("The second batch is refused every time", ["pass"] + ["refuse"] * 9),
):
    waits: list[float] = []
    names = {}
    run([SETUP, ENTRIES, LOOP], names)
    whole = names["fs"]
    names["fs"] = between = Between(whole, script)
    names["time"] = type("Clock", (), {"sleep": staticmethod(waits.append)})
    print(f"\n## {title}\n")
    try:
        print(run([LOAD], names))
    except RuntimeError as error:
        print("raised RuntimeError:", error)
    print("keys sent:", between.keys)
    print("waits asked for:", waits)
    print("files stored:", len(whole.glob("/tickets/**/*.md").rows))
    whole.close()
