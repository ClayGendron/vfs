"""What the two readers and the shell say today of the patterns the first review of part 8 named. States and counts only."""

from __future__ import annotations

import asyncio
import logging
import warnings

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.authority import Principal
from vfs.native import extension
from vfs.pattern_matching.glob import PatternError
from vfs.pattern_matching.grep import _gate
from vfs.shell import patterns

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
DIGITS = "9" * 5000
ZEROS = "0" * 5000 + "2"
logging.disable(logging.CRITICAL)
warnings.simplefilter("ignore")


def gate(pattern: str) -> str:
    try:
        _gate(pattern)
    except PatternError as exc:
        return f"refuses ({exc})"
    return "admits"


def matcher(pattern: str) -> str:
    try:
        extension().ContentMatcher(pattern, False)
    except ValueError as exc:
        return f"refuses ({str(exc).splitlines()[-1]})"
    return "admits"


def matched(pattern: str, characters: str) -> str:
    compiled = extension().ContentMatcher(pattern, False)
    counts, _ = compiled.count_lines([c.encode() for c in characters], cap=None, invert=False, budget=None)
    return "".join(c for c, n in zip(characters, counts, strict=True) if n)


def read(pattern: str, dialect: str) -> str:
    try:
        return repr(patterns.verb_regex(pattern, dialect))
    except Exception as exc:
        return f"RAISES {type(exc).__name__}"


async def main() -> None:
    print("## A class that holds two hyphens\n")
    for pattern in ("[a-f--c]", "[+--]", "[ --]", "[!--/]", "[*--a]", "[[:alpha:]--b]", "[a--b]", "[--a]", "[^--a]", "[--]"):
        print(f"- `{pattern}`: the gate {gate(pattern)}; the matcher {matcher(pattern)}")
    print(f"- of the characters `+,-./`, `[+--]` matches `{matched('[+--]', '+,-./')}`")
    print("\n## A class that ends empty\n")
    for pattern in (r"[\n&&\s]", r"[\n&&\s]|a", "[a&&b]", "[a&&b]{0}c", r"[^\s\S]", r"[^\s\S]|a", r"[\n]|a"):
        print(f"- `{pattern}`: the gate {gate(pattern)}; the matcher {matcher(pattern)}")
    print("\n## A word that stands late\n")
    for count in (100, 7000):
        plan = extension().ContentMatcher("[0-7][0-7]" + "a." * count + "needle", False).gram_plan()
        print(f"- `[0-7][0-7]`, `a.` {count} times, `needle`: {None if plan is None else len(plan)} branches")
    print("\n## The shell's reader and a count of many digits\n")
    for name, body in (("5,000 nines", DIGITS), ("1 and 5,000 nines", "1," + DIGITS), ("5,000 zeros and a 2", ZEROS), ("256", "256"), ("0002", "0002")):
        print(f"- {name}: extended {read('a{' + body + '}', 'extended')}, basic {read('a' + chr(92) + '{' + body + chr(92) + '}', 'basic')}")
    print("\n## A shell line with that count\n")
    fs = AsyncVirtualFileSystem()
    await fs.write([Entry(path="/kb/a.md", content="aa\n")], parents=True, authority=SYSTEM)
    await fs.grant("/", "ada", "read_write", authority=SYSTEM)
    await fs.cli("true", authority=ADA)
    real = patterns._Reader._interval

    def by_significant_digits(self: patterns._Reader, opening: int, close: str) -> str:
        end = self.text.find(close, self.index + opening)
        body = self.text[self.index + opening : end] if end >= 0 else ""
        if any(len(count.lstrip("0")) > 3 for count in body.split(",")):
            raise patterns._NotServedError
        return real(self, opening, close)

    for when, reader in (("today", real), ("with a count of more than three digits refused", by_significant_digits)):
        patterns._Reader._interval = reader
        for flag, pattern in (("-rE", "a{" + DIGITS + "}"), ("-r", "a\\{" + DIGITS + "\\}")):
            try:
                run = await fs.cli(f"echo before; grep {flag} '{pattern}' /kb; echo after", authority=ADA)
                print(f"- grep {flag}, {when}: stdout {run.stdout!r}, stderr {run.stderr[:120]!r}")
            except BaseException as exc:
                print(f"- grep {flag}, {when}: RAISES {type(exc).__name__}")
    patterns._Reader._interval = real
    await fs.close()


asyncio.run(main())
