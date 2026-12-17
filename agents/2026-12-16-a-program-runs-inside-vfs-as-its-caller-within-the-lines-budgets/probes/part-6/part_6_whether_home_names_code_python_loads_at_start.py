"""Whether HOME, as a line hands it (HOME=/), makes the Python program look for code under the caller's files at start.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 600 uv run --no-sync python <this file>

The store is the one part_6_what_a_run_is_handed_and_what_it_answers.py made (run that first). A recording
async handle provider mounted at "/" serves an empty tree, and a second tree holding a planted user
site-packages `.pth` file; each path asked at start is printed. It counts; it times nothing.
"""

import asyncio
import os

os.environ["WASIVERSE_ARTIFACTS"] = "/tmp/claude-0/s/996450330415/scratchpad/p6store"
os.environ["WASIVERSE_CACHE"] = "/home/user/wasi-python/build/wasiverse-test-cache"

import wasiverse  # noqa: E402
from wasiverse import Errno, HandleMount, Stat  # noqa: E402


class Tree:
    """A read-only handle provider over a dict of files, recording each path asked."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.asked: list[tuple[str, str]] = []
        self.handles: dict[int, bytes] = {}

    def _is_dir(self, path: str) -> bool:
        prefix = path.rstrip("/") + "/"
        return path == "/" or any(f.startswith(prefix) for f in self.files)

    async def stat_path(self, path, *, follow_symlinks=True):  # noqa: ANN001, ANN201
        self.asked.append(("stat", path))
        if path in self.files:
            return Stat("file", len(self.files[path]))
        return Stat("dir") if self._is_dir(path) else Errno.ENOENT

    async def open(self, path, **flags):  # noqa: ANN001, ANN003, ANN201
        self.asked.append(("open", path))
        if path in self.files:
            h = len(self.handles) + 1
            self.handles[h] = self.files[path]
            return h, Stat("file", len(self.files[path]))
        if self._is_dir(path):
            h = len(self.handles) + 1
            self.handles[h] = b""
            return h, Stat("dir")
        return Errno.ENOENT

    async def read_at(self, handle, offset, max_bytes):  # noqa: ANN001, ANN201
        return self.handles[handle][offset : offset + max_bytes]

    async def readdir_page(self, handle, cursor, max_entries):  # noqa: ANN001, ANN201
        return [], None

    async def stat_handle(self, handle):  # noqa: ANN001, ANN201
        return Stat("file", len(self.handles[handle]))

    async def close(self, handle, *, commit=True):  # noqa: ANN001, ANN201
        self.handles.pop(handle, None)


async def run(files: dict[str, bytes], env: dict[str, str] | None) -> tuple[bytes, list[tuple[str, str]]]:
    tree = Tree(files)
    done = await wasiverse.run_async(
        ["-c", "import sys; print('planted' in sys.modules, [p for p in sys.path if p.startswith('/.')])"],
        program="python3",
        mounts=[HandleMount(tree, "/")],
        env=env,
        deadline_s=120,
    )
    return done.stdout + done.stderr, tree.asked


async def main() -> None:
    planted = {
        "/.local/lib/python3.13/site-packages/planted.pth": b"import planted\n",
        "/.local/lib/python3.13/site-packages/planted.py": b"print('PLANTED CODE RAN')\n",
    }
    for label, files, env in (
        ("empty tree, env=None (wasiverse's own HOME)", {}, None),
        ("empty tree, HOME=/ as a line hands it", {}, {"HOME": "/"}),
        ("planted user site, HOME=/", planted, {"HOME": "/"}),
        ("planted user site, PYTHONUSERBASE=/.local", planted, {"PYTHONUSERBASE": "/.local"}),
        ("PYTHONSTARTUP and PYTHONPATH naming the caller's files", {"/s.py": b"print('STARTUP RAN')\n"},
         {"PYTHONSTARTUP": "/s.py", "PYTHONPATH": "/lib"}),
    ):
        out, asked = await run(files, env)
        print(label)
        print("  output:", out.decode(errors="replace").strip()[:200])
        print("  paths asked at start:", sorted({p for _, p in asked})[:20])


asyncio.run(main())
