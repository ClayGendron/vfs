"""The answers of the verb and of a line with decisions 1, 3 and 5 put in place from outside the tree."""

from __future__ import annotations

import asyncio

from tests.support.caller_files import NOBODY, SYSTEM
from vfs import AsyncVirtualFileSystem
from vfs.pattern_matching import PatternError
from vfs.pattern_matching import grep as gate
from vfs.shell import served

real_gate, real_reader = gate._gate, served.verb_regex


def caught_gate(text: str) -> None:
    try:
        real_gate(text)
    except PatternError:
        raise
    except RecursionError as exc:
        raise PatternError("groups nest too deeply") from exc
    except (OverflowError, ValueError) as exc:
        raise PatternError("a number in the pattern is too large") from exc


def caught_reader(pattern: str, dialect):
    try:
        return real_reader(pattern, dialect)
    except RecursionError:
        return None


async def main() -> None:
    gate._gate, served.verb_regex = caught_gate, caught_reader
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/d/f.txt", content="a needle\n", parents=True, authority=SYSTEM)
    await fs.set_posture("/", "read", authority=SYSTEM)
    for name, pattern in (
        ("500 groups", "(" * 500 + "needle" + ")" * 500),
        ("100,000 groups", "(" * 100_000 + "needle" + ")" * 100_000),
        ("a{99999999999}", "a{99999999999}"),
        ("a repeat of 5,000 digits", "a{" + "9" * 5_000 + "}"),
    ):
        got = await fs.grep(pattern, authority=SYSTEM)
        print(f"{name}: success={got.success} rows={len(got.rows)}", [(e.kind.value, e.message[-60:]) for e in got.errors])
    for flag, one, other in (("-rE", "(", ")"), ("-r", "\\(", "\\)")):
        run = await fs.cli(f"echo before; grep {flag} '{one * 500}needle{other * 500}' /d; echo after", authority=NOBODY)
        print(f"grep {flag}: status {run.exit_code}, stdout {run.stdout!r}, stderr {run.stderr!r}, errors {run.errors}")
    await fs.close()


asyncio.run(main())
