"""What a pattern of nested groups does to each reader of it, and to each verb and word that takes a pattern."""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
import traceback
import warnings
from collections import Counter
from pathlib import Path
from re import _parser as sre_parse

from tests.support.caller_files import NOBODY, SYSTEM, put
from vfs import AsyncVirtualFileSystem
from vfs.native import extension
from vfs.pattern_matching import grep as gate

LOGGED: list[str] = []


class Keep(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        LOGGED.append(f"{record.levelname} {record.name}: {record.getMessage()[:200]}")


def nested(depth: int, opening: str = "(") -> str:
    return opening * depth + "needle" + ")" * depth


def cut(text: object) -> str:
    said = " ".join(str(text).split())
    return said if len(said) < 260 else f"{said[:110]} ... {said[-130:]}  [{len(str(text))} characters]"


def said(call) -> str:
    try:
        call()
    except Exception as exc:
        return f"{type(exc).__name__}: {cut(exc)}"
    return "taken"


def turns(name: str, call) -> None:
    last = None
    for depth in range(1, 1001):
        now = said(lambda d=depth: call(d)).split(":")[0]
        if now != last:
            print(f"  {name}: from depth {depth}: {now}")
            last = now


async def answer(call) -> str:
    try:
        got = await call
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        top = Counter(f"{Path(f.filename).name}:{f.name}" for f in frames).most_common(2)
        return f"RAISES {type(exc).__name__}: {cut(exc)}; frames {top}"
    errors = [f"{e.kind} {e.severity} {cut(e.message)}" for e in got.errors]
    return f"success={got.success} rows={len(got.rows)} errors={errors}"


async def verb_turns(fs, **options) -> None:
    last = None
    for depth in (1, *range(240, 256), *range(480, 500), 600):
        now = (await answer(fs.grep(nested(depth), authority=SYSTEM, **options))).split(";")[0]
        now = " ".join(now.split()[:4])
        if now != last:
            print(f"  grep {options}: from depth {depth}: {now}")
            last = now


async def deeper(frames: int, call):
    return await (deeper(frames - 1, call) if frames else call())


async def main() -> None:
    logging.getLogger().addHandler(Keep())
    warnings.simplefilter("ignore")
    print(f"python {sys.version.split()[0]}, recursion limit {sys.getrecursionlimit()}")
    print("each reader alone, on nested(depth):")
    turns("re._parser.parse", lambda d: sre_parse.parse(nested(d)))

    def walk(d: int) -> None:
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(20_000)
        parsed = sre_parse.parse(nested(d))
        sys.setrecursionlimit(limit)
        gate._walk_newline_capable(parsed)

    turns("_walk_newline_capable", walk)
    turns("the Rust ContentMatcher", lambda d: extension().ContentMatcher(nested(d), False))
    print("  the Rust ContentMatcher says at 251:", said(lambda: extension().ContentMatcher(nested(251), False)))
    fs = AsyncVirtualFileSystem()
    await put(fs, "/f.txt", b"a needle\n")
    await fs.write(path="/g.txt", content=nested(500) + "\n", authority=SYSTEM)
    print("the verb, unindexed store:")
    await verb_turns(fs)
    await verb_turns(fs, word_regexp=True)
    for name, pattern, options in (
        ("250 groups", nested(250), {}),
        ("251 groups", nested(251), {}),
        ("500 groups", nested(500), {}),
        ("500 non-capturing groups", nested(500, "(?:"), {}),
        ("300 nested sets", "[" * 300 + "a" + "]" * 300, {}),
        ("500 groups, fixed_strings", nested(500), {"fixed_strings": True}),
        ("500 groups, never closed", "(" * 500 + "a", {}),
        ("100,000 groups", nested(100_000), {}),
        ("a{99999999999}", "a{99999999999}", {}),
        ("a repeat of 5,000 digits", "a{" + "9" * 5_000 + "}", {}),
        ("a{100000}", "a{100000}", {}),
        ("(?au)a", "(?au)a", {}),
        ("(?L)a", "(?L)a", {}),
        ("a name over the last code point", r"\U00110000", {}),
        ("a lone surrogate", "\ud800", {}),
        ("unclosed", "(a", {}),
    ):
        LOGGED.clear()
        print(f"  {name}: {await answer(fs.grep(pattern, authority=SYSTEM, **options))}; logged {LOGGED}")
    for frames in (0, 200, 400):
        last = None
        for depth in (1, *range(240, 256), *range(480, 500)):
            now = " ".join((await deeper(frames, lambda d=depth: answer(fs.grep(nested(d), authority=SYSTEM)))).split()[:4])
            if now != last:
                print(f"  {frames} frames deeper in the caller, from depth {depth}: {now}")
                last = now
    print("the other verbs that take a pattern:")
    braces = "{a," * 500 + "b" + "}" * 500
    for name, call in (
        ("glob, 500 braces", lambda: fs.glob("/" + braces, authority=SYSTEM)),
        ("glob, 500 groups", lambda: fs.glob("/" + nested(500), authority=SYSTEM)),
        ("grep, globs of 500 braces", lambda: fs.grep("needle", globs=(braces,), authority=SYSTEM)),
        ("search, 500 groups", lambda: fs.search(nested(500), authority=SYSTEM)),
        ("search, globs of 500 braces", lambda: fs.search("needle", globs=(braces,), authority=SYSTEM)),
        ("edit, 500 groups", lambda: fs.edit("/g.txt", nested(500), "x", authority=SYSTEM)),
    ):
        LOGGED.clear()
        print(f"  {name}: {await answer(call())}; logged {LOGGED}")
    await fs.set_posture("/", "read", authority=SYSTEM)
    print("words of a line, over /f.txt:")
    for word in ("grep -E", "grep -rE", "grep -F", "rg", "rg -F", "sed -nE"):
        for depth in (200, 300, 500, 5000):
            pattern = f"/{nested(depth)}/p" if word.startswith("sed") else nested(depth)
            LOGGED.clear()
            target = "/" if word == "grep -rE" else "/f.txt"
            try:
                run = await fs.cli(f"{word} '{pattern}' {target}", authority=NOBODY)
            except Exception as exc:
                print(f"  {word}, {depth}: RAISES {type(exc).__name__}: {cut(exc)}; from {Path(traceback.extract_tb(exc.__traceback__)[-1].filename).name}, logged {LOGGED}")
                continue
            facts = [f"{e.kind} {cut(e.message)}" for e in run.errors]
            print(f"  {word}, {depth}: status {run.exit_code}, stdout {cut(run.stdout)!r}, stderr {cut(run.stderr)!r}, errors {facts}, logged {LOGGED}")
    await fs.close()


def beneath(frames: int, depth: int) -> str:
    """The verb awaited in an event loop that is started *frames* calls deep."""
    if frames:
        return beneath(frames - 1, depth)

    async def one() -> str:
        fs = AsyncVirtualFileSystem()
        await put(fs, "/f.txt", b"a needle\n")
        got = await answer(fs.grep(nested(depth), authority=SYSTEM))
        await fs.close()
        return got.split(";")[0]

    return asyncio.run(one())


asyncio.run(main())
print("an event loop started deep in the host's own calls, 200 groups:")
for frames in (0, 300, 500, 700):
    print(f"  {frames} frames: {beneath(frames, 200)}")
