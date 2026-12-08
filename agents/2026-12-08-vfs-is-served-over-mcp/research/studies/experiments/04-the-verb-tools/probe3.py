"""What each changing verb does to a row that exists, and a page of an answer drawn and converted as one object."""

from __future__ import annotations

import asyncio
import json

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.results import ErrorKind, Severity, classified
from vfs.results.cut import RENDER_CHARACTER_BUDGET


def show(label, got):
    rows = [getattr(r, "status", None) for r in getattr(got, "rows", ())]
    print(f"{label:34} success={got.success} statuses={rows} kinds={[str(e.kind) for e in got.errors]}")


async def main():
    fs = AsyncVirtualFileSystem()
    await fs.write([Entry(path="/a/one.txt", content="1"), Entry(path="/a/two.txt", content="2")], parents=True)
    print("== 1. each changing verb on a row that exists")
    show("mkdir on a held directory", await fs.mkdir("/a"))
    show("mkdir exist_ok on a held one", await fs.mkdir("/a", exist_ok=True))
    show("mkdir on a held file path", await fs.mkdir("/a/one.txt"))
    show("copy onto a held file", await fs.copy("/a/one.txt", "/a/two.txt"))
    show("copies onto a held file", await fs.copy(copies=[("/a/one.txt", "/a/two.txt")]))
    show("copy a directory onto a held one", await fs.copy("/a", "/a"))
    show("move onto a held file", await fs.move("/a/one.txt", "/a/two.txt"))
    await fs.write([Entry(path="/b/one.txt", content="kept"), Entry(path="/c/one.txt", content="src"), Entry(path="/c/new.txt", content="n")], parents=True)
    show("copy a directory onto another held", await fs.copy("/c", "/b"))
    kept = await fs.read("/b/one.txt")
    print("   /b/one.txt after it:", repr(kept.rows[0].content), "| /b/new.txt:", (await fs.stat("/b/new.txt")).success)
    show("move a directory onto another held", await fs.move("/c", "/b"))
    show("copy to a free path", await fs.copy("/a/one.txt", "/a/three.txt"))
    await fs.delete("/a/three.txt")
    await fs.write(path="/a/three.txt", content="again")
    show("restore onto a held path", await fs.restore("/a/three.txt"))
    show("restore a live row", await fs.restore("/a/one.txt"))
    show("mkedge new", await fs.mkedge(source="/a/one.txt", target="/a/two.txt", edge_type="cites"))
    show("mkedge again, same", await fs.mkedge(source="/a/one.txt", target="/a/two.txt", edge_type="cites"))
    from vfs.models.edge import Edge
    show("mkedge again, weight 9", await fs.mkedge(edges=[Edge(source="/a/one.txt", target="/a/two.txt", edge_type="cites", weight=9.0)]))
    show("chmod set", await fs.chmod("/a/one.txt", executable=True))
    show("chmod set again", await fs.chmod("/a/one.txt", executable=True))
    show("write over a held file", await fs.write(path="/a/one.txt", content="new"))
    show("write if_absent on a held file", await fs.write(path="/a/one.txt", content="x", if_absent=True))

    print("== 2. a page of an answer, drawn and converted as one object")
    await fs.write([Entry(path=f"/deep/{'d' * 40}/file-{i:04d}.txt", content="x") for i in range(1_000)], parents=True)
    answer = await fs.ls(f"/deep/{'d' * 40}", limit=1_000)
    whole = answer.to_str(budget=None)
    print("rows", len(answer.rows), "| unbudgeted text", len(whole), "| next_after", answer.next_after)
    draws = 1
    k = len(answer.rows) * 15 * RENDER_CHARACTER_BUDGET // (16 * len(whole))
    while True:
        page = answer.model_copy(update={"rows": answer.rows[:k], "next_after": answer.rows[k - 1].path})
        text = page.to_str(budget=None)
        draws += 1
        if len(text) <= RENDER_CHARACTER_BUDGET:
            break
        k //= 2
    payload = page.to_payload(max_errors=100)
    print("page rows", k, "| draws", draws, "| text", len(text), "| tail:", text[-80:].replace("\n", " / "))
    print("payload rows", len(payload["rows"]), "| next_after", payload["next_after"], "| bytes",
          len(json.dumps(payload, separators=(",", ":")).encode()), "| keys in order", list(payload))
    rest = await fs.ls(f"/deep/{'d' * 40}", after=str(payload["next_after"]), limit=1_000)
    print("continued: rows", len(rest.rows), "| first", rest.rows[0].path[-13:], "| total", k + len(rest.rows))

    print("== 3. a page with no key: the warning rides on the answer")
    hits = await fs.stat(paths=[row.path for row in answer.rows[:1000]])
    print("stat rows:", len(hits.rows))
    warning = classified(ErrorKind.truncated, severity=Severity.warning,
                         detail="990 rows are not in this reply; narrow paths, or send fewer",
                         data={"vfs.elided": {"rows": 990, "first": hits.rows[10].path}})
    page = hits.model_copy(update={"rows": hits.rows[:10], "errors": (*hits.errors, warning)})
    text = page.to_str(budget=None)
    print("success with a warning:", page.success, "| text tail:", repr(text[-230:]))
    print("payload errors:", json.dumps(page.to_payload()["errors"]))


asyncio.run(main())
