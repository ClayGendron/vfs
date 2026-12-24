"""How Perl and Python, run by wasiverse, take a script started as Linux starts one from its #! line.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
        timeout 600 uv run --no-sync python <this file>

It makes a store of hard links under the scratch directory, as part 6's run probe does, with Python and
Perl at their pinned bytes. A path provider at / serves the scripts and records every path asked for; it
refuses the paths it is told to with EACCES. The argv is what Linux hands the interpreter: the one word
after the interpreter's path on the #! line, if any, then the script's path, then the caller's words.
It counts and prints; it times nothing.
"""

import asyncio
import errno
import os
import pathlib
import shutil

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p10store")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ.setdefault("WASIVERSE_CACHE", str(BUILD / "wasiverse-test-cache"))

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

SECRET = "TOP-SECRET-LINE"
FILES = {
    "/work/s.pl": b'#!/usr/bin/perl -w\nprint "0=$0 argv=", join("|", @ARGV), "\\n"; my $u; print "u=" . $u . "\\n";\n',
    "/work/env.pl": b'#!/usr/bin/env perl\nprint "env-form ran\\n";\n',
    "/work/s.py": b"#!/usr/bin/python3 -u\nimport sys\nprint('argv', sys.argv, 'file', __file__)\n",
    "/work/boom.py": b"#!/usr/bin/env python3\nx = 1\ny = 0\nprint(x / y)  # " + SECRET.encode() + b"\n",
    "/work/hidden.py": b"#!/usr/bin/env python3\nprint('" + SECRET.encode() + b"')\n",
    "/work/hidden.pl": b'#!/usr/bin/perl\nprint "' + SECRET.encode() + b'\\n";\n',
}


class Tree:
    """A read-only path provider over FILES, recording every call, refusing the paths in `denied` with EACCES."""

    def __init__(self, denied: frozenset[str] = frozenset(), reads_allowed: int | None = None) -> None:
        self.asked: list[tuple[str, str]] = []
        self.denied = denied
        self.reads_allowed = reads_allowed

    def stat(self, path: str) -> Stat:
        self.asked.append(("stat", path))
        if path in FILES:
            return Stat("file", len(FILES[path]))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(errno.ENOENT, "No such file", path)

    def list(self, path: str) -> list[str]:
        self.asked.append(("list", path))
        return sorted(p.rsplit("/", 1)[1] for p in FILES) if path == "/work" else ["work"]

    def read(self, path: str) -> bytes:
        self.asked.append(("read", path))
        reads = sum(1 for kind, _ in self.asked if kind == "read")
        if path in self.denied or (self.reads_allowed is not None and reads > self.reads_allowed):
            raise PermissionError(errno.EACCES, "Permission denied", path)
        if path in FILES:
            return FILES[path]
        raise FileNotFoundError(errno.ENOENT, "No such file", path)


async def run(
    label: str, program: str, argv: list[str], denied: frozenset[str] = frozenset(), reads_allowed: int | None = None
) -> None:
    tree = Tree(denied, reads_allowed)
    done = await wasiverse.run_async(argv, program=program, mounts=[Mount(tree, "/")], deadline_s=300)
    out = done.stdout.decode(errors="replace").strip()
    err = done.stderr.decode(errors="replace").strip()
    print(f"{label}\n  argv {argv}\n  exit {done.exit_code}\n  stdout {out!r}\n  stderr {err[-400:]!r}")
    script_reads = [a for a in tree.asked if a[1].startswith("/work/")]
    print(f"  calls on /work: {script_reads}")
    print(f"  secret in output: {SECRET in out or SECRET in err}")


async def main() -> None:
    await run("A. perl, the #! word -w, then the path, then two words", "perl", ["-w", "/work/s.pl", "x y", "z"])
    await run("B. perl, no word handed: does perl read -w from the #! line itself", "perl", ["/work/s.pl"])
    await run("C. perl, a script whose #! line is the env form", "perl", ["/work/env.pl"])
    await run("D. python3, the #! word -u, then the path, then one word", "python3", ["-u", "/work/s.py", "a"])
    await run("E. python3, two options as Linux hands them, one word '-u -B'", "python3", ["-u -B", "/work/s.py"])
    await run("F. python3, an error in a readable script: its traceback reads the script again", "python3", ["/work/boom.py"])
    await run("G. python3, the script refused EACCES", "python3", ["/work/hidden.py"], frozenset({"/work/hidden.py"}))
    await run("H. perl, the script refused EACCES", "perl", ["/work/hidden.pl"], frozenset({"/work/hidden.pl"}))
    await run(
        "I. python3, an error in a script whose reads after the first four are refused, as if its read was revoked mid-run",
        "python3",
        ["/work/boom.py"],
        reads_allowed=4,
    )


asyncio.run(main())
