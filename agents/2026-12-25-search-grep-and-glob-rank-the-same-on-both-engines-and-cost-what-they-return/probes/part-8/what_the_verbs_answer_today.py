"""What grep, glob, search and a shell line answer today for the patterns and globs part 8 changes. States and counts."""

from __future__ import annotations

import asyncio
import logging
import warnings

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage
from vfs.authority import Principal
from vfs.shell import patterns, served

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
logging.disable(logging.CRITICAL)
warnings.simplefilter("ignore")


def nested(depth: int) -> str:
    return "(" * depth + "abc" + ")" * depth


def told(answer: object) -> str:
    errors = getattr(answer, "errors", None) or []
    rows = len(getattr(answer, "rows", ()))
    words = [f"{e.kind}: {e.message[:150]}{'...' if len(e.message) > 150 else ''} ({len(e.message)} characters)" for e in errors]
    return f"{'success' if answer.success else 'REFUSED'}, {rows} rows" + "".join(f"; {w}" for w in words)


async def asked(name: str, call: object) -> None:
    try:
        print(f"- {name}: {told(await call)}")
    except BaseException as exc:
        inner = [type(e).__name__ for e in exc.exceptions] if isinstance(exc, BaseExceptionGroup) else ""
        print(f"- {name}: RAISES {type(exc).__name__} {inner} {str(exc)[:90]}")


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write([Entry(path="/kb/a.md", content="abc foo bar\nfoobar\n"), Entry(path="/kb/b.md", content="x\n")], parents=True, authority=SYSTEM)
    print("## grep, one store\n")
    for name, pattern, options in (
        ("248 groups", nested(248), {}), ("249 groups", nested(249), {}), ("500 groups", nested(500), {}),
        ("a{99999999999}", "a{99999999999}", {}), ("a{4000000000}", "a{4000000000}", {}), (r"\w{400}", r"\w{400}", {}),
        ("a{ and 5,000 digits", "a{" + "9" * 5000 + "}", {}), ("(?u)(?a)a", "(?u)(?a)a", {}), ("a lone surrogate", "\ud800", {}),
        ("a{,2}", "a{,2}", {}), ("(?#c)abc", "(?#c)abc", {}), (r"[^\s\S]", r"[^\s\S]", {}), ("(", "(", {}),
        ("(?i)FOO", "(?i)FOO", {}), ("(?i)FOO, word_regexp", "(?i)FOO", {"word_regexp": True}),
        ("foo)(bar", "foo)(bar", {}), ("foo)|(bar, word_regexp", "foo)|(bar", {"word_regexp": True}),
        ("[a-z--aeiou]", "[a-z--aeiou]", {}), (r"\p{L}", r"\p{L}", {}),
    ):  # fmt: skip
        await asked(name, fs.grep(pattern, allow_scan=True, authority=SYSTEM, **options))
    print("\n## the four glob channels, and a dot segment\n")
    for text in ("/kb/../kb/*.md", "../kb/*.md", "..", "/kb/{..,x}/a.md", "/kb/./*.md", "./kb/*.md"):
        await asked(f"glob({text!r})", fs.glob(text, authority=SYSTEM))
    dots = ("/kb/../kb/*.md",)
    await asked("glob globs_not", fs.glob("*.md", globs_not=dots, authority=SYSTEM))
    await asked("grep globs", fs.grep("abc", globs=dots, authority=SYSTEM))
    await asked("grep globs_not", fs.grep("abc", globs_not=dots, authority=SYSTEM))
    await asked("search globs", fs.search("abc", globs=dots, authority=SYSTEM))
    await asked("search globs_not", fs.search("abc", globs_not=dots, authority=SYSTEM))
    print("\n## two mounts\n")
    await fs.add_mount(InMemoryStorage(), "/m", authority=SYSTEM)
    for name, pattern in (("500 groups", nested(500)), ("(", "("), (r"\p{L}", r"\p{L}")):
        await asked(name, fs.grep(pattern, allow_scan=True, authority=SYSTEM))
    print("\n## a shell line\n")
    await fs.grant("/", "ada", "read_write", authority=SYSTEM)
    await fs.cli("true", authority=ADA)  # the first line of a process also makes the shell's machine
    for depth in (90, 120, 300):
        for flag in ("-rE", "-r"):
            pattern = nested(depth) if flag == "-rE" else nested(depth).replace("(", "\\(").replace(")", "\\)")
            line = f"echo before; grep {flag} '{pattern}' /kb; echo after"
            for when in ("today", "with the catch"):
                if when == "with the catch":
                    real = patterns.verb_regex

                    def caught(text: str, dialect: str) -> object:
                        try:
                            return real(text, dialect)
                        except RecursionError:
                            return None

                    served.verb_regex = caught
                try:
                    run = await fs.cli(line, authority=ADA)
                    print(f"- {depth} groups, grep {flag}, {when}: stdout {run.stdout!r}, stderr {run.stderr[:120]!r}")
                except BaseException as exc:
                    print(f"- {depth} groups, grep {flag}, {when}: RAISES {type(exc).__name__}")
                if when == "with the catch":
                    served.verb_regex = real
    await fs.close()


asyncio.run(main())
