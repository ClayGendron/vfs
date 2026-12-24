"""The forms of `sed` a line types, each run as a vfs line by the shell's `sed` and by wasiverse's, side by side.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync python <this file>

A form whose two answers are equal is listed with no output. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import sys

from sed_moved_to_wasiverse_in_this_process import ANN, SYSTEM, file_system, without_the_shells_sed

from vfs import AsyncVirtualFileSystem

TEXT = "a1 b2\nfoo  bar\nx-y-z\ny TODO\nz\n"
FORMS = (
    "sed -n 2,4p f", "sed -n '2p;4p' f", "sed -n '/foo/,/TODO/p' f", "sed -n '$p' f", "sed -n '$=' f", "sed 2q f",
    "sed -n '3,$p' f", "sed 's/a/A/;s/b/B/g' f", "sed -e 1d -e 's/x/X/' f", "sed -E 's/([a-z])([0-9])/\\2\\1/g' f",
    "sed -r 's/ +/ /' f", "sed 's/-/+/2' f", "sed 's|x|/|' f", "sed '/^z$/d' f", "sed '1!d' f", "sed -n '/x/Ip' f",
    "sed 's/x/X/I' f", "sed 's/\\bfoo\\b/F/' f", "sed 's/\\<foo\\>/F/' f", "sed 's/\\w\\+/W/' f", "sed 's/\\s/_/g' f",
    "sed -E 's/\\d/D/' f", "sed 's/x/\\n/' f", "sed 's/ /\\t/' f", "sed '2,+1d' f", "sed ':a;N;$!ba;s/\\n/,/g' f",
    "sed -e ':a' -e 'N;$!ba' -e 's/\\n/,/g' f", "sed 'n;d' f", "sed '$!N;s/\\n/ /' f", "sed '1!G;h;$!d' f",
    "sed 'y/abc/ABC/' f", "sed = f", "sed -n l f", "sed 's/.*/\"&\"/' f", "sed 's/[^,]*$//' f", "sed '/foo/s/ //g' f",
    "sed -n '/x/{p;q;}' f", "sed -f s.sed f", "printf '1d\\n' | sed -f - f", "cat f | sed -n 1p", "sed -n 1p < f",
    "cat f | sed -n 1p -", "cat f | sed -n 1p /dev/stdin", "sed -n 1p f f", "sed 's/x/X/w out' f; cat out",
    "sed 's/x/X/w /dev/stdout' f", "sed -n '/x/{p;q}' f", "sed '/x/{s/x/X/}' f", "sed '$a end' f", "sed '1i top' f",
    "sed '1i\\\ntop' f", "sed '2c\\\nnew' f", "sed '/foo/a\\  in' f", "sed 's/a/\\U&/' f", "sed 's/.*/\\L\\u&/' f",
    "sed 's/-/+/2g' f", "sed '0,/x/d' f", "sed '1~2d' f", "sed '2,~2d' f", "sed 2q5 f", "sed 2Q f", "sed -s 1d f f",
    "sed -z 's/\\n/,/g' f", "sed --quiet 1p f", "sed --expression=1d f", "sed --in-place 1d f", "sed 1d f --version",
    "sed --sandbox p f", "sed --posix p f", "sed 'N;s/^b/B/M' f", "sed 's/a/b/e' f", "sed '1e date' f", "sed p none f",
    "sed s/a/b", "sed", "sed -i 's/a/A/' f; cat f", "sed -i '' 's/a/A/' f; cat f", "sed -i -e 's/a/A/' f; cat f",
    "sed -ie 's/a/A/' f; ls", "sed -i.bak 's/a/A/' f; cat f.bak f", "sed -Ei 's/a+/A/' f; cat f",
    "sed -i -E 's/a+/A/' f; cat f", "sed -n -i 1p f; cat f", "sed -i 1d f g; cat f g", "sed -i 1d none; echo $?",
    "echo a > n; sed -i s/a/b/ n; cat n", "sed 1d f > n; cat n", "sed -n 1p f | tr a-z A-Z", "sed p f | head -1",
    "ls f g | xargs sed -n 1p", "find . -name f -exec sed -n 1p {} \\;", "find . -name f -exec sed -i 1d {} +; cat f",
    "x=$(sed -n 1p f); echo $x", "timeout 5 sed -n 1p f", "env A=1 sed -n 1p f", "command sed -n 1p f",
    "while read l; do echo $l | sed s/a/A/; done < f", "type -t sed", "which sed; echo $?", "command -v sed",
    "sed --help | head -1", "man sed | head -1", "/bin/sed -n 1p f", "builtin sed p f", "sed() { echo mine; }; sed",
    # What a line with no last newline, an odd count of lines, or an order GNU allows does.
    "sed 'N;s/\\n/ /' f", "sed -i 'N;s/\\n/ /' f; echo $?; cat f", "sed '$!N;s/\\n/ /' f; echo $?", "printf 'a\\nb' | sed '$a\\'",
    "printf 'a\\nb' | sed p", "printf 'a\\nb' | sed s/b/c/", "printf 'caf\\303\\251\\n' | sed -n l", "sed -n 0p f", "sed p .",
    "sed s/a/b/ -i f; echo $?; cat f", "sed s/a/b/ f -i; echo $?; cat f", "sed 1d -n f", "sed ':a;s/-/+/;ta;s/x/X/' f",
    "sed 's/x/X/;t;s/y/Y/' f", "sed '/x/b;s/a/A/' f", "sed '/x/bend;s/a/A/;:end' f", "sed '1d # the first' f",
    "sed '/foo/a\\text' f", "sed -e '/foo/a\\' -e 'text' f", "sed s/a/b/ <(cat f)", "sed 's/x/X/w /dev/stderr' f",
    "printf '1d\\n' | sed -f /dev/stdin f", "sed -n -l 5 l f", "sed F f", "sed 1R\\ g f", "sed 1W\\ out f", "sed 1z f",
    "sed v f", "sed -n '$!p' f", "sed 's/[ \\t]*$//' f", "sed 's/a\\|b/_/g' f", "sed 's/fo\\?/_/' f",
    "sed 's/\\x61/_/' f", "sed 's/\\S/_/' f", "sed 's/x/&&/gp' f", "sed -n 1p <<< hi", "sed 1,3d f",
)


async def answers(fs: AsyncVirtualFileSystem) -> list[tuple[str, str, int]]:
    out = []
    for form in FORMS:
        await fs.delete("/w", cascade=True, authority=SYSTEM)
        for name, text in (("f", TEXT), ("g", "g1\ng2\n"), ("s.sed", "1d\ns/x/X/\n")):
            await fs.write(path=f"/w/{name}", content=text, parents=True, authority=SYSTEM)
        run = await fs.cli(form, authority=ANN, cwd="/w")
        out.append((run.stdout, run.stderr, run.exit_code))
    await fs.close()
    return out


async def main() -> None:
    without_the_shells_sed(False)
    shell = AsyncVirtualFileSystem()
    await shell.grant("/", "ann", "read_write", authority=SYSTEM)
    theirs = await answers(shell)
    moved = file_system()
    await moved.grant("/", "ann", "read_write", authority=SYSTEM)
    ours = await answers(moved)
    same = [f for f, a, b in zip(FORMS, theirs, ours, strict=True) if a == b]
    print(f"{len(FORMS)} forms, {len(same)} answered alike:")
    for form in same:
        print(f"   {form!r}")
    print("answered otherwise, the shell's sed and then wasiverse's:")
    for form, a, b in zip(FORMS, theirs, ours, strict=True):
        if a != b:
            print(f"-- {form!r}")
            for out, err, status in (a, b):
                print(f"     {status} {out[:110]!r} {err.splitlines()[:1]}")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
