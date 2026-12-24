"""Whether wasiverse bounds one word of argv, which a #! argument up to source_bytes could reach, and what the program echoes of it.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
        WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 300 uv run --no-sync python <this file>

The store is made of hard links under the scratch directory, as the spec's start probe makes it. A path provider at /
serves one script. Each run hands the #! argument Linux would cut at 255 bytes as one word of 200,000 bytes, and prints
the exit, the length of standard error and its head. It counts and prints; it times nothing.
"""

import asyncio
import errno
import os
import pathlib
import shutil

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p10rstore")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)

import wasiverse  # noqa: E402
from wasiverse import Mount, Stat  # noqa: E402

LONG = 200_000
FILES = {
    "/work/s.py": b"print('ran')\n",
    "/work/s.pl": b'print "ran\\n";\n',
}


class Tree:
    def stat(self, path: str) -> Stat:
        if path in FILES:
            return Stat("file", len(FILES[path]))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(errno.ENOENT, "No such file", path)

    def list(self, path: str) -> list[str]:
        return ["s.py", "s.pl"] if path == "/work" else ["work"]

    def read(self, path: str) -> bytes:
        if path in FILES:
            return FILES[path]
        raise FileNotFoundError(errno.ENOENT, "No such file", path)


async def run(label: str, program: str, argv: list[str]) -> None:
    try:
        done = await wasiverse.run_async(argv, program=program, root=False, mounts=[Mount(Tree(), "/")], deadline_s=300)
    except Exception as exc:
        print(f"{label}: raised {type(exc).__name__}: {str(exc)[:120]}")
        return
    err = done.stderr.decode("utf-8", "replace")
    print(f"{label}: exit {done.exit_code} stdout {done.stdout[:40]!r} stderr bytes {len(done.stderr)} head {err[:100]!r}")


async def main() -> None:
    await run("python3, '-u' then 200,000 'x' as one word", "python3", ["-u" + "x" * LONG, "/work/s.py"])
    await run("python3, '-X' then a 200,000-byte value", "python3", ["-X", "k=" + "v" * LONG, "/work/s.py"])
    await run("perl, '-w' then a blank and 200,000 'A' as one word", "perl", ["-w " + "A" * LONG, "/work/s.pl"])


asyncio.run(main())
