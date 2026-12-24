"""What a wasiverse run is handed of words, environment, input and directory, and what its Completed answers.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 600 uv run --no-sync python <this file>

It sets WASIVERSE_ARTIFACTS itself to a store of hard links it makes under the scratch directory, as part 3's
probes do: Python and Perl at their pinned bytes, and utils and jq at the bytes this build holds. Perl and
Python run through run_async; utils and jq are tried there to confirm whether run_async takes them here.
It counts and prints; it times nothing.
"""

import asyncio
import os
import pathlib
import shutil

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p6store")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
for sub, names in (("perl", ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip")), ("jq", ("jq.wasm",))):
    (STORE / sub).mkdir()
    for name in names:
        os.link(BUILD / "guests" / name, STORE / sub / name)
(STORE / "utils").mkdir()
os.link(
    pathlib.Path("/home/user/wasi-python/guests/utils/target/wasm32-wasip1/release/wasiverse-utils.wasm"),
    STORE / "utils" / "wasiverse-utils.wasm",
)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

SCRIPT = b'print "argv0=$0\\n"; print "argv=", join("|", @ARGV), "\\n"; print "cwd_rel=", (-e "d.txt" ? "yes" : "no"), "\\n";\n'


class Tree:
    """A read-only path provider over two files, recording every path asked for."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []
        self.files = {"/work/s.pl": SCRIPT, "/work/d.txt": b"data\n"}

    def stat(self, path: str) -> Stat:
        self.asked.append(("stat", path))
        if path in self.files:
            return Stat("file", len(self.files[path]))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(2, "No such file", path)

    def list(self, path: str) -> list[str]:
        self.asked.append(("list", path))
        return ["s.pl", "d.txt"] if path == "/work" else ["work"]

    def read(self, path: str) -> bytes:
        self.asked.append(("read", path))
        if path in self.files:
            return self.files[path]
        raise FileNotFoundError(2, "No such file", path)


async def perl(argv: list[str], **kw: object) -> wasiverse.Completed:
    return await wasiverse.run_async(argv, program="perl", deadline_s=120, **kw)


async def main() -> None:
    os.environ["HOST_SECRET_FOR_PROBE"] = "must-not-reach-a-program"

    print("A. words reach the program unchanged, and argv[0] is the script; the program word is perl")
    tree = Tree()
    done = await perl(["/work/s.pl", ";", "$HOME", "*", "--help", "a b"], mounts=[Mount(tree, "/")])
    print("  exit", done.exit_code, "stdout", done.stdout)
    print("  provider paths", sorted({p for _, p in tree.asked}))

    print("B. with PWD in env, the Perl guest reads PWD and resolves a relative name against it (222 decision 4)")
    tree = Tree()
    done = await perl(["-e", 'print((-e "d.txt") ? "found\\n" : "absent\\n")'], mounts=[Mount(tree, "/")], env={"PWD": "/work"})
    print("  stdout", done.stdout, "asked", [a for a in tree.asked if "d.txt" in a[1]])

    print("C. the environment a non-Python program sees is exactly env=, and nothing of the host's")
    done = await perl(["-e", 'print join(",", sort keys %ENV), "\\n"'], env={"FOO": "bar", "HOME": "/"})
    print("  keys with env given:", done.stdout)
    done = await perl(["-e", 'print join(",", sort keys %ENV), "\\n"'])
    print("  keys with env=None:", done.stdout)

    print("D. the environment Python sees: wasiverse adds TMPDIR, PYTHONTZPATH and HOME unless env names them")
    done = await wasiverse.run_async(
        ["-c", "import os; print(sorted(os.environ.items()))"], program="python3", deadline_s=120, env={"FOO": "bar"}
    )
    print("  ", done.stdout.decode().strip()[:400])
    done = await wasiverse.run_async(
        ["-c", "import os; print(os.environ['HOME'], os.environ['TMPDIR'])"],
        program="python3",
        deadline_s=120,
        env={"HOME": "/", "TMPDIR": "/session/tmp"},
    )
    print("  HOME and TMPDIR given:", done.stdout.decode().strip())

    print("E. keys wasiverse refuses before it runs")
    for env in ({"_PYTHON_X": "1"}, {"A": "x\x00y"}):
        try:
            await perl(["-e", "1"], env=env)
            print("  ", list(env), "ran")
        except (ValueError, TypeError) as exc:
            print("  ", list(env), type(exc).__name__, str(exc)[:80])
    for word in ("a\x00b", "\udc80"):
        try:
            await perl(["-e", "1", word])
            print("  word", repr(word), "ran")
        except (ValueError, TypeError) as exc:
            print("  word", repr(word), type(exc).__name__, str(exc)[:80])

    print("F. exit statuses as Completed reports them")
    for code in (0, 3, 255, 256, 300):
        done = await perl(["-e", f"exit {code}"])
        print("  exit", code, "->", done.exit_code, "trapped", done.trapped)

    print("G. output is bytes, kept apart by stream; non-UTF-8 bytes are kept")
    done = await perl(["-e", 'binmode STDOUT; print "\\xff\\xfeok\\n"; print STDERR "err\\n"; print "more\\n"'])
    print("  stdout", done.stdout, "stderr", done.stderr, "fuel_used", done.fuel_used)

    print("H. standard input: None and b'' read nothing; bytes are read whole")
    for stdin in (None, b"", b"line one\nline two\n"):
        done = await perl(["-e", "my $n = () = <STDIN>; print \"$n\\n\""], stdin=stdin)
        print("  stdin", repr(stdin)[:20], "->", done.stdout.strip())

    print("I. a word typed is the program's argv[0]: python3 and python both dispatch")
    for word in ("python", "python3"):
        done = await wasiverse.run_async(["-c", "import sys; print(sys.argv)"], program=word, deadline_s=120)
        print("  ", word, done.stdout.decode().strip())

    print("J. utils and jq through run_async on this build")
    for word, argv in (("rev", []), ("jq", ["."]), ("utils", [])):
        try:
            done = await wasiverse.run_async(argv, program=word, stdin=b"{}\n", deadline_s=60)
            print("  ", word, "exit", done.exit_code, done.stdout[:40])
        except Exception as exc:  # noqa: BLE001
            print("  ", word, type(exc).__name__, str(exc)[:90].replace("/home/user/wasi-python", "<repo>"))


asyncio.run(main())
