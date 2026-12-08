"""Characters a row draws beyond the text it carries, for the verbs whose rows a reply draws."""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry


def weight(row):
    w = len(str(row.path)) + len(getattr(row, "content", None) or "")
    w += sum(len(str(row.path)) + len(line.content) for line in (getattr(row, "lines", None) or ()))
    w += sum(len(region.content or "") for region in (getattr(row, "regions", None) or ()))
    return w


def report(label, answer):
    drawn = len(answer.to_str(budget=None))
    total = sum(weight(r) for r in answer.rows)
    n = len(answer.rows)
    print(f"{label:46} rows {n:5} drawn {drawn:9} weight {total:9} drawn-weight per row {(drawn - total) / max(n, 1):8.1f}")


async def main():
    fs = AsyncVirtualFileSystem()
    paths = [f"/d/sub-{i % 10}/file-{i:04d}.md" for i in range(1_000)]
    await fs.write([Entry(path=p, content=("needle line\n" * (1 + i % 7)) + "z" * (i % 300)) for i, p in enumerate(paths)], parents=True)
    report("ls default", await fs.ls("/d/sub-1"))
    every = ("path", "kind", "size_bytes", "lines", "mime_type", "ext", "executable", "owner_id", "created_at", "updated_at", "vid", "version", "content_hash")
    report("ls every column", await fs.ls("/d/sub-1", columns=frozenset(every)))
    report("tree default", await fs.tree("/d"))
    report("tree every column", await fs.tree("/d", columns=frozenset(every)))
    report("stat paths, every column", await fs.stat(paths=paths, columns=frozenset(every)))
    report("read paths", await fs.read(paths=paths))
    report("read paths, content and every column", await fs.read(paths=paths, columns=frozenset((*every, "content"))))
    report("grep lines", await fs.grep("needle", paths=["/d"], allow_scan=True))
    report("grep lines with context", await fs.grep("needle", paths=["/d"], allow_scan=True, before_context=2, after_context=2))
    report("glob", await fs.glob("**/*.md", limit=1_000))
    report("search", await fs.search("needle line", limit=1_000))


asyncio.run(main())
