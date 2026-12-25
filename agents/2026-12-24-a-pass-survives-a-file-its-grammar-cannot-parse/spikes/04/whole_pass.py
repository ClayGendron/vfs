"""A rebuild over a hostile corpus in the real vfs, its two parse seams answered by workers. ``whole_pass.py LIBRARY`` in vfs's environment.

Nothing of vfs is edited: the two names are replaced in this process alone.
"""

from __future__ import annotations

import asyncio
import struct
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "01")]

import vfs.models.chunking as chunking  # noqa: E402
import vfs.models.links as links  # noqa: E402
from hostile import PROSE, python_stairs, ruby_heredoc  # noqa: E402
from pool import Fault, GrammarPool, request, spans  # noqa: E402
from vfs import AsyncVirtualFileSystem  # noqa: E402
from vfs.storage.backends.database.backend import DatabaseStorage  # noqa: E402

FILES = {
    "/a.yaml": "- " * 1100,
    "/b.py": python_stairs().decode(),
    "/c.rb": ruby_heredoc(300).decode() * 3,
    "/d.js": "{a:" * 130_000,
    "/e.ml": "let x = 1\n" + "(*" * 600_000,
    "/f.java": "a<" * 16_384,
    "/g.lua": PROSE * 1_300,
    "/h.md": "# Notes\n\n" + "See [the js](d.js).\n\n" * 300,
    "/i.py": (HERE / "pool.py").read_text(),
}


def texts(answer: bytes) -> list[tuple[str, str]]:
    out, at = [], 0
    while at < len(answer):
        size = struct.unpack_from("<I", answer, at)[0]
        out.append(answer[at + 4 : at + 4 + size].decode())
        at += 4 + size
    return list(zip(out[::2], out[1::2], strict=True))


async def main() -> None:
    with tempfile.TemporaryDirectory() as made, GrammarPool(sys.argv[1]) as pool:
        faults: list[str] = []

        def chunk_spans(bodies: list[tuple[bytes, str]], *, chunk_size: int) -> list[object]:
            answers = pool.ask([request("c", chunk_size, grammar, body) for body, grammar in bodies])
            faults.extend(f"{g}: {a.why}" for a, (_, g) in zip(answers, bodies, strict=True) if isinstance(a, Fault))
            return [None if isinstance(a, Fault) else spans(a, len(b)) for a, (b, _) in zip(answers, bodies, strict=True)]

        def markdown_refs(bodies: list[bytes]) -> list[list[tuple[str, str]]]:
            answers = pool.ask([request("r", 0, "", body) for body in bodies])
            return [[] if isinstance(a, Fault) else texts(a) for a in answers]

        chunking.chunk_spans = chunk_spans
        links.native.markdown_refs = markdown_refs
        storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{made}/a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        for n, (path, text) in enumerate(FILES.items()):
            answer = await fs.write(path=path, content=f"{text}\nmarkword{n}x\n")
            assert answer.success, answer.errors
        built = await storage.rebuild()
        print("rebuild success:", built.success, "errors:", [str(e)[:80] for e in built.errors])
        for n, path in enumerate(FILES):
            found = await fs.grep(f"markword{n}x")
            assert [str(row.path) for row in found.rows] == [path], (path, found)
        print("grep finds", len(FILES), "of", len(FILES), "files;", "faults:", sorted(faults))
        print(dict(pool.counts))
        await fs.close()


asyncio.run(main())
