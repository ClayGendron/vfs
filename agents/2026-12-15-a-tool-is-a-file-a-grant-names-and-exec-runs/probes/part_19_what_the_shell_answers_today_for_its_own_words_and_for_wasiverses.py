"""What the shell and the root answer today for a command word, and where a word's manual is held.

Run with ``uv run --no-sync python <this file>`` from the repository root. It reads and writes one
file system in memory, and prints what each call answered. It asserts nothing.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.native import extension
from vfs.shell.host import library_programs
from vfs.shell.manuals import HOST_MANUALS, SPELLINGS
from vfs.shell.programs import PROGRAMS

WASIVERSE_WORDS = (
    "python python3 js node bun qjs perl jq jaq awk sqlite3 rg ripgrep sed "
    "base64 cmp column comm df diff du less ln md5sum paste readlink realpath rev sha256sum yes"
).split()
LINES = (
    "type grep sort cd",
    "type -a grep",
    "which grep sort; echo status=$?",
    "command -v grep",
    "ls /bin; echo status=$?",
    "/bin/grep x /dev/null; echo status=$?",
    "echo $PATH",
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    ann = Authority.of(Principal("ann"))
    native = extension()

    library = library_programs()
    host = sorted(PROGRAMS)
    print("## the words the shell runs")
    print(f"library programs the machine runs itself: {len(library)}: {' '.join(sorted(library))}")
    print(f"host programs vfs runs: {len(host)}: {' '.join(host)}")
    print(f"short spellings: {dict(SPELLINGS)}")
    print(f"builtins of bash (SHELL_BUILTINS absent from the extension: {not hasattr(native, 'SHELL_BUILTINS')})")

    print("\n## where a word's manual is held")
    host_manuals = dict(HOST_MANUALS)
    words = sorted({*library, *host})
    from_extension = [name for name in words if native.shell_manual(name) is not None]
    from_host = [name for name in words if name in host_manuals]
    neither = [name for name in words if name not in host_manuals and native.shell_manual(name) is None]
    print(f"shell_manual(name) answers a text for {len(from_extension)} of {len(words)} words")
    print(f"HOST_MANUALS holds {len(host_manuals)} texts: {' '.join(sorted(host_manuals))}")
    print(f"of the {len(words)} words, HOST_MANUALS holds {len(from_host)}; held by neither: {neither}")
    total = sum(len((host_manuals.get(name) or native.shell_manual(name) or "").encode()) for name in words)
    print(f"bytes of all {len(words)} manuals: {total}")

    print("\n## does `NAME --help` print the text held")
    for name in ("grep", "sort", "search"):
        held = host_manuals.get(name) or native.shell_manual(name) or ""
        run = await fs.cli(f"{name} --help", authority=ann)
        print(f"{name}: --help exit {run.exit_code}, {len(run.stdout)} chars; equal to the text held: {run.stdout == held}")
        print(f"  first line: {run.stdout.splitlines()[0] if run.stdout else ''!r}")

    print("\n## what a line answers")
    for line in LINES:
        run = await fs.cli(line, authority=ann)
        print(f"$ {line}\n  exit {run.exit_code} stdout {run.stdout!r} stderr {run.stderr!r}")

    print("\n## what the shell answers for each word wasiverse ships")
    run = await fs.cli(
        'for w in "$@"; do printf "%s=%s " "$w" "$(type -t "$w" || echo none)"; done'.replace(
            '"$@"', " ".join(WASIVERSE_WORDS)
        ),
        authority=ann,
    )
    print(run.stdout)

    print("\n## what the verbs answer at /bin/grep")
    for verb in ("stat", "read", "ls"):
        result = await getattr(fs, verb)("/bin/grep", authority=ann)
        print(f"{verb}: {[error.kind for error in result.errors] or 'no error'}")
    result = await fs.exec("/bin/grep", ["x", "/dev/null"], authority=ann)
    print(f"exec: {[error.kind for error in result.errors] or 'no error'} exit {getattr(result, 'exit_code', None)}")

    await fs.close()


asyncio.run(main())
