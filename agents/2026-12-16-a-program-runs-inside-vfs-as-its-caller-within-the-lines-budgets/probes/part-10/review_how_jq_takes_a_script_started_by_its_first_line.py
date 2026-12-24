"""How jq, as wasiverse builds it, takes a script started as Linux starts one from its #! line: `jq -f PATH WORDS`.

Run against the wasiverse build at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 120 uv run --no-sync python <this file>

jq's module is not at its pinned bytes in this build, so it runs through `run_wasm` with a sync path provider at /,
as part 3's probe runs it; argv[0] is the word. It counts and prints; it times nothing.
"""

import errno
import pathlib

import wasiverse
from wasiverse import Mount, Stat

JQ = pathlib.Path("/home/user/wasi-python/build/guests/jq.wasm").read_bytes()
FILES = {
    "/work/s.jq": b"#!/usr/bin/jq -f\n.a + 1\n",
    "/work/bom.jq": b"\xef\xbb\xbf#!/usr/bin/jq -f\n.a + 1\n",
    "/work/d.json": b'{"a": 41}\n',
}


class Tree:
    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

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
        if path in FILES:
            return FILES[path]
        raise FileNotFoundError(errno.ENOENT, "No such file", path)


def run(label: str, argv: list[str], stdin: bytes | None = None) -> None:
    tree = Tree()
    done = wasiverse.run_wasm(JQ, argv, mounts=[Mount(tree, "/")], stdin=stdin, deadline_s=60)
    print(f"{label}: exit {done.exit_code} stdout {done.stdout!r} stderr {done.stderr[:160]!r}")
    print(f"  calls: {tree.asked}")


run("jq -f /work/s.jq, input piped", ["jq", "-f", "/work/s.jq"], stdin=b'{"a": 41}\n')
run("jq -f /work/s.jq /work/d.json, the caller's word an input file", ["jq", "-f", "/work/s.jq", "/work/d.json"])
run("jq -f behind a byte-order mark", ["jq", "-f", "/work/bom.jq"], stdin=b'{"a": 41}\n')
