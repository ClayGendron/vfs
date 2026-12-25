"""Cut a line where a policy asks, run it again on its replies, and go on, with today's host and a stand-in journal.

Four questions. Does a line that was cut and gone on with print and change what an uncut one does? Does a fallback
after the asked command run at the cut? What can a cancelled line still print? Does a position in the journal alone
name two steps, once a finished script's entries have been folded into one?

The stand-in is a list of replies with the state of the program runners beside each. A step that asks is denied by the
policy and the walk marked stopped, so nothing is changed; the host then ends the machine before it hears the reply.

Run with: uv run python <this file>. In-memory SQLite. Prints states and counts, never a time.
"""

from __future__ import annotations

import asyncio
import copy

from vfs import AsyncVirtualFileSystem, Authority, Decision, Principal, policy
from vfs.shell import host as shell_host
from vfs.steps import Step

ANN = Authority.of(Principal("ann"))
SYS = Authority.system()
Host = shell_host._Host
real_answer, real_init = Host.answer, Host.__init__
CHANGES = {"write", "edit", "delete", "move", "copy", "mkdir", "chmod", "grant"}


class Walk:
    """One run of a line: its journal, where it stands in it, and the frames of the hosts that are answering."""

    def __init__(self, entries=(), answers=None, only_print=False) -> None:
        self.entries, self.at, self.left = list(entries), 0, len(entries)
        self.answers = answers or {}
        self.only_print, self.stopped, self.live = only_print, None, 0
        self.frames: list[list[int]] = []
        self.standing: list[int] = []

    def place(self) -> str:
        return ":".join(".".join(map(str, frame)) for frame in self.frames)


walk: Walk | None = None
places: list[tuple[str, int, str]] = []


class Counted:
    """The router a host calls, counting its verb calls in the frame of the request it is answering."""

    def __init__(self, fs) -> None:
        self._inner = fs._inner if isinstance(fs, Counted) else fs

    def __getattr__(self, name):
        member = getattr(self._inner, name)
        if name not in CHANGES | {"read", "stat", "ls", "glob", "grep", "exec_streams"}:
            return member

        async def counted(*a, **kw):
            if walk is not None and walk.frames:
                walk.frames[-1][1] += 1
                walk.frames[-1][2] = 0
            return await member(*a, **kw)

        return counted


def init(self, fs, *a, **kw):
    real_init(self, Counted(fs), *a, **kw)
    self.asked = 0


def state_of(host):
    return (
        copy.deepcopy([host._programs._running, host._executor._running]),
        host._programs._reading,
        host._executor._reading,
    )


async def answer(self, op, args):
    if walk is None:
        return await real_answer(self, op, args)
    w = walk
    self.asked += 1
    begun = False
    if w.at < len(w.entries):
        key, was, reply, state = w.entries[w.at]
        assert (key, was) == (args["key"], op), (key, was, args["key"], op)
        position, w.at = w.at, w.at + 1
        if was_done := reply is not None:
            self._programs._running, self._executor._running = copy.deepcopy(state[0])
            return reply
        begun = not was_done
    else:
        position = w.at
    if w.only_print:
        raise shell_host._DeadlinePassedError
    if not begun and op in ("start", "execute", "feed"):
        w.entries.append((args["key"], op, None, None))
        w.at += 1
    w.live += 1
    w.frames.append([self.asked, 0, 0])
    w.standing.append(position)
    try:
        reply = await real_answer(self, op, args)
    finally:
        w.frames.pop()
        w.standing.pop()
    if w.stopped is not None:
        # The machine never hears this reply, so nothing after the command that asked can run.
        raise shell_host._DeadlinePassedError
    del w.entries[position:]
    w.entries.append((args["key"], op, reply, state_of(self)))
    w.at = len(w.entries)
    return reply


@policy
async def ask(step: Step) -> Decision:
    w = walk
    if w is None or not w.frames:
        return Decision.allow()
    if step.verb in CHANGES:
        places.append((w.place(), w.standing[-1], f"{step.verb} {step.reach[0]}"))
    if step.verb in CHANGES and any(str(path).startswith("/c") for path in step.reach):
        given = w.answers.get(w.place())
        if given is None:
            w.stopped = w.place()
            return Decision.deny("waits")
        if given == "no":
            return Decision.deny("ann said no")
    w.frames[-1][2] += 1
    return Decision.allow()


LINES = {
    "a copy between two commands": "echo one >> /n; cp /d /c/a; echo two >> /n; rm /d",
    "a fallback after it": "cp /d /c/a || echo fell >> /n; echo end",
    "an if around it": "if cp /d /c/a; then echo yes; else echo no; fi",
    "a program's output redirected": "echo out; cat /d > /c/b; echo done",
    "two in a pipeline": "echo x | tee /c/a | tee /c/b | wc -c; echo end",
    "in a nested script": "echo before; bash /s.sh; echo after",
    "the same script twice": "bash /s.sh; bash /s.sh; bash /s.sh",
    "a host program": "echo a; edit /c/old old new; cat /c/old",
    "behind a reader's pipe": "cat /d | while read x; do echo got $x; cp /d /c/$x; done; echo end",
}
TREE = ("/d", "/n", "/c/a", "/c/b", "/c/old", "/c/draft", "/log")


async def seeded() -> AsyncVirtualFileSystem:
    fs = AsyncVirtualFileSystem(policies=[ask])
    for path, text in {
        "/d": "draft\n",
        "/s.sh": "echo in; echo s >> /log; cp /d /c/a\necho out\n",
        "/c/old": "old\n",
    }.items():
        await fs.write(path=path, content=text, parents=True, authority=ANN)
    return fs


async def tree(fs) -> dict[str, str]:
    held = {}
    for path in TREE:
        found = await fs.read(path, authority=ANN)
        if found.success:
            held[path] = found.rows[0].content
    return held


async def through(line: str, say: str):
    """Run *line*, answering each question *say*; the last run, the tree, the stops, and what each cut had printed."""
    global walk
    fs = await seeded()
    answers: dict[str, str] = {}
    stops, printed, at_cut = [], [], []
    entries: list = []
    while True:
        walk = Walk(entries, answers)
        run = await fs.cli(line, authority=ANN)
        stopped, entries = walk.stopped, walk.entries
        if stopped is None:
            walk = None
            return run, await tree(fs), stops, printed, at_cut
        walk = Walk(entries, only_print=True)
        printed.append((await fs.cli(line, authority=ANN)).stdout)
        walk = None
        at_cut.append(await tree(fs))
        assert stopped not in answers, f"asked twice at {stopped}"
        stops.append(stopped)
        answers[stopped] = say


async def uncut(line: str, say: str, script: str = ""):
    """The same line with every question answered *say* at once."""
    global walk

    class Always(dict):
        def get(self, _key, _default=None):
            return say

    fs = await seeded()
    await fs.write(path="/two.sh", content=script, authority=ANN)
    walk = Walk((), Always())
    walk.answers = Always()
    run = await fs.cli(line, authority=ANN)
    walk = None
    return run, await tree(fs)


async def main() -> None:
    Host.answer, Host.__init__ = answer, init
    print(
        "| Line | Answer | Stops | Places | Printed by the cancel walk at each stop | Same output, status and files as uncut | The fallback had run at a stop |"
    )
    print("|---|---|---|---|---|---|---|")
    for name, line in LINES.items():
        for say in ("yes", "no"):
            run, held, stops, printed, at_cut = await through(line, say)
            whole, kept = await uncut(line, say)
            same = (run.stdout, run.stderr, run.exit_code, run.statuses, held) == (
                whole.stdout,
                whole.stderr,
                whole.exit_code,
                whole.statuses,
                kept,
            )
            fell = any("fell" in tree_.get("/n", "") for tree_ in at_cut)
            print(f"| {name} | {say} | {len(stops)} | {', '.join(stops)} | {printed} | {same} | {fell} |")
    print(
        "\nA script of two equal copies and some rounds of `echo x; read z < /d`, run twice in one line, each step answered at once:\n"
    )
    print(
        "| Rounds of `echo` and `read` | Changes | Different places | Their positions in the journal | A position two steps share |"
    )
    print("|---|---|---|---|---|")
    for echoes in range(5):
        places.clear()
        text = "cp /d /c/a\ncp /d /c/a\n" + "echo x; read z < /d\n" * echoes
        await uncut("bash /two.sh; bash /two.sh", "yes", text)
        alone = [position for _, position, _ in places]
        shared = sorted({position for position in alone if alone.count(position) > 1})
        print(f"| {echoes} | {len(places)} | {len({p for p, _, _ in places})} | {alone} | {shared or 'none'} |")


asyncio.run(main())
