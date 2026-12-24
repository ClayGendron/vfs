"""What the built wasiverse does with node, bun, qjs and js where the JavaScript program's files are absent.

The JavaScript program has never been built in this environment; this probe does not build it, fetch it,
or look for it anywhere. Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that
repository's own environment, with the store that holds only the Python set:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 120 uv run --no-sync python <this file>

It counts provider calls and prints each answer; it times nothing.
"""

import asyncio
import socket

import wasiverse
from wasiverse import Mount, Stat
from wasiverse import _artifacts

CONNECTS: list[object] = []
_real_connect = socket.socket.connect


def _spy_connect(self, address):  # noqa: ANN001
    CONNECTS.append(address)
    return _real_connect(self, address)


socket.socket.connect = _spy_connect  # type: ignore[method-assign]


class Recorder:
    """A read-only path provider at / that records every call and holds one script."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def stat(self, path: str) -> Stat:
        self.calls.append(("stat", path))
        if path in ("/", "/work"):
            return Stat("dir")
        if path == "/work/x.js":
            return Stat("file", 16)
        raise FileNotFoundError(2, "No such file", path)

    def list(self, path: str) -> list[str]:
        self.calls.append(("list", path))
        return []

    def read(self, path: str) -> bytes:
        self.calls.append(("read", path))
        return b"console.log(42)\n"


async def main() -> None:
    print("A. canonical program of each word:", {w: _artifacts.canonical_program_name(w) for w in ("js", "node", "bun", "qjs")})
    entry = _artifacts._catalog_index()[1]["node"]
    print("B. catalogue entry:", {k: entry[k] for k in ("name", "aliases", "exec_model", "has_host_door", "supports_sessions", "supports_snapshots", "version")})
    print("C. defaults:", wasiverse.defaults())
    for word in ("node", "bun", "qjs", "js"):
        rec = Recorder()
        try:
            done = await wasiverse.run_async(["x.js"], program=word, mounts=[Mount(rec, "/")], env={})
            print(f"D. {word}: ran", done.exit_code)
        except Exception as exc:  # noqa: BLE001
            print(f"D. {word}: raised {type(exc).__name__}; provider calls {len(rec.calls)}; message names a host path: {'/home/' in str(exc)}")
    for word, argv in (("node", ["-Xhost-results", "x.js"]), ("node", ["-Xhost-results=figures", "-e", "1"]),
                       ("node", ["-e", "1", "-Xhost-results"]), ("node", ["-Xhost-other", "x.js"]),
                       ("perl", ["-Xhost-results", "-e", "1"])):
        rec = Recorder()
        try:
            await wasiverse.run_async(argv, program=word, mounts=[Mount(rec, "/")], env={})
            print(f"E. {word} {argv}: ran")
        except Exception as exc:  # noqa: BLE001
            print(f"E. {word} {argv}: raised {type(exc).__name__}: {str(exc)[:90]!r}; provider calls {len(rec.calls)}")
    for kw in ({"local_imports": True}, {"results": True}):
        try:
            await wasiverse.run_async(["x.js"], program="node", mounts=[Mount(Recorder(), "/")], **kw)
        except Exception as exc:  # noqa: BLE001
            print(f"F. node with {kw}: raised {type(exc).__name__}: {str(exc)[:90]!r}")
    print("G. socket connections:", len(CONNECTS))


asyncio.run(main())
