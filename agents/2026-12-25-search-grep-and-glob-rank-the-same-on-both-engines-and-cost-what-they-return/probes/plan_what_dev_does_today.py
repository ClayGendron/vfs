"""What the finding verbs do on `dev` today, one fact a section. Counts and states only."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path as DiskPath

from sqlalchemy import event, text

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal, SQLiteStorage, VirtualFileSystem
from vfs.embedding import HashEmbeddingProvider
from vfs.pattern_matching.grep import compile_verifier


SYSTEM = Authority.system()


def show(title: str, value: object) -> None:
    print(f"- {title}: {str(value)[:420]}")


def outcome(result: object) -> str:
    kinds = [(e.kind, str(e.message)[:110], str(e.severity)) for e in result.errors]
    return f"success={result.success} rows={[r.path for r in getattr(result, 'rows', [])][:6]} errors={kinds}"


class Counted:
    def __init__(self, storage: object) -> None:
        self.n = 0
        event.listen(storage._host.engine.sync_engine, "before_cursor_execute", self._hit)

    def _hit(self, *_: object) -> None:
        self.n += 1


async def tried(coro: object) -> str:
    try:
        return outcome(await coro)
    except BaseException as exc:
        return f"RAISED {type(exc).__name__}: {str(exc)[:120]}"


async def faces() -> None:
    print("\n## The faces and the index")
    for name in ("rebuild", "refresh"):
        show(f"{name} on the two faces", (hasattr(AsyncVirtualFileSystem, name), hasattr(VirtualFileSystem, name)))
    child = (
        "import asyncio\nfrom vfs import VirtualFileSystem, InMemoryStorage, Entry, Authority\n"
        "s=InMemoryStorage()\nfs=VirtualFileSystem(storage=s)\n"
        "fs.write([Entry(path='/a.md', content='alpha')], authority=Authority.system())\n"
        "print('built', asyncio.run(s.rebuild()).success)\nfs.close()\n"
    )
    for engine in ("InMemoryStorage()", "SQLiteStorage(path=__import__('tempfile').mkdtemp() + '/a.db')"):
        code = child.replace("s=InMemoryStorage()", f"from vfs import SQLiteStorage\ns={engine}")
        try:
            done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=40)
            show(
                f"asyncio.run(storage.rebuild()) beside the sync face, {engine[:15]}",
                (done.returncode, done.stdout, done.stderr[-200:]),
            )
        except subprocess.TimeoutExpired:
            show(
                f"asyncio.run(storage.rebuild()) beside the sync face, {engine[:15]}",
                "no answer; stopped by the probe's deadline",
            )


async def ranking() -> None:
    print("\n## Ranking under the hash embedder")
    storage = InMemoryStorage(embedder=HashEmbeddingProvider())
    fs = AsyncVirtualFileSystem(storage=storage)
    docs = {
        "/pay.md": "refunds are paid within thirty days of the invoice",
        "/cats.md": "whiskers sleeps on the warm windowsill all afternoon",
        "/boats.md": "the harbour ferry leaves at dawn when the tide allows",
        "/rust.md": "a borrow checker rejects two mutable references",
    }
    await fs.write([Entry(path=p, content=c) for p, c in docs.items()], parents=True, authority=SYSTEM)
    await storage.rebuild()
    found = await fs.search("refunds invoice", authority=SYSTEM)
    show("search 'refunds invoice' (path, score)", [(r.path, r.score) for r in found.rows])
    found = await fs.search("zebra quagga", authority=SYSTEM)
    show("search for words no file holds", [(r.path, r.score) for r in found.rows])
    await fs.close()


async def patterns() -> None:
    print("\n## Patterns")
    root, other = InMemoryStorage(), InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=root)
    await fs.add_mount(other, "/m")
    await fs.write(
        [Entry(path="/course/secret.md", content="alpha\nñ_count\n"), Entry(path="/m/b.md", content="alpha\n")],
        parents=True,
        authority=SYSTEM,
    )
    show("glob('/mine/../course/*.md')", await tried(fs.glob("/mine/../course/*.md", authority=SYSTEM)))
    show(
        "grep globs=('/mine/../course/*.md',)",
        await tried(fs.grep("alpha", globs=("/mine/../course/*.md",), authority=SYSTEM)),
    )
    show(
        "search globs=('/mine/../course/*.md',)",
        await tried(fs.search("alpha", globs=("/mine/../course/*.md",), authority=SYSTEM)),
    )
    show(
        "glob('SECRET.MD', case_mode='insensitive')",
        await tried(fs.glob("SECRET.MD", case_mode="insensitive", authority=SYSTEM)),
    )
    show("search globs=('{a',) over two mounts", await tried(fs.search("alpha", globs=("{a",), authority=SYSTEM)))
    show("grep globs=('{a',) over two mounts", await tried(fs.grep("alpha", globs=("{a",), authority=SYSTEM)))
    for paths in (["/"], ["/m"], ["/trash"]):
        show(f"grep paths={paths}", await tried(fs.grep("alpha", paths=paths, authority=SYSTEM)))
        show(f"search paths={paths}", await tried(fs.search("alpha", paths=paths, authority=SYSTEM)))
    show("delete", outcome(await fs.delete("/course/secret.md", authority=SYSTEM)))
    listed = await fs.glob("*.md", paths=["/trash"], authority=SYSTEM)
    trashed = [r.path for r in listed.rows]
    show("trash view paths", trashed)
    show("grep over those paths", await tried(fs.grep("alpha", paths=trashed, authority=SYSTEM)))
    show("search over those paths", await tried(fs.search("alpha", paths=trashed, authority=SYSTEM)))
    for name, pattern in (
        ("p{L}", r"\p{L}_count"),
        ("[[:alpha:]]", r"[[:alpha:]]_count"),
        ("500 groups", "(" * 500 + "a" + ")" * 500),
        ("huge repeat", "a{99999999999}"),
    ):
        with warnings.catch_warnings(record=True) as seen:
            warnings.simplefilter("always")
            show(f"grep {name}", (await tried(fs.grep(pattern, allow_scan=True, authority=SYSTEM)))[:200])
            show("  warnings raised", [str(w.message)[:60] for w in seen])
    verifier = compile_verifier(
        "[0-7][0-7]" + "".join(f"{i:x}" for i in range(9_000)),
        fixed_strings=False,
        word_regexp=False,
        case_mode="sensitive",
    )
    plan = verifier.gram_plan() or []
    show(
        "gram plan of [0-7][0-7] and about 34,000 characters (branches, grams)", (len(plan), sum(len(b) for b in plan))
    )
    await fs.close()


async def bodies() -> None:
    print("\n## Bodies a grep cannot read")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        await fs.write(
            [
                Entry(path="/ok/a.txt", content="needle here"),
                Entry(path="/bad/b.txt", content="needle x"),
            ],
            parents=True,
            authority=SYSTEM,
        )
        written = await fs.write(path="/one.pdf", data=b"%PDF-1.4 needle \xff\xfe", authority=SYSTEM)
        show("the binary is written", outcome(written))
        show("grep with one pending binary in scope", await tried(fs.grep("needle", authority=SYSTEM)))
        show("search with one pending binary in scope", await tried(fs.search("needle", authority=SYSTEM)))
        async with storage._host.engine.begin() as conn:
            planted = await conn.execute(
                text(
                    "UPDATE vfs_content SET content = CAST(x'6e6565646c6520ff' AS TEXT) "
                    "WHERE entry_id = (SELECT entry_id FROM vfs_entries WHERE path = '/bad/b.txt')"
                )
            )
            show("bodies planted", planted.rowcount)
        show("grep lines over planted bytes", await tried(fs.grep("needle", allow_scan=True, authority=SYSTEM)))
        show("search over planted bytes", await tried(fs.search("needle", authority=SYSTEM)))
        show("rebuild over planted bytes", await tried(storage.rebuild()))
        await fs.close()


async def lists() -> None:
    print("\n## A list of files, and a wide directory")
    with tempfile.TemporaryDirectory() as home:
        storage = SQLiteStorage(path=DiskPath(home) / "a.db")
        fs = AsyncVirtualFileSystem(storage=storage)
        n = 6_000
        await fs.write(
            [
                Entry(path=f"/low/d{i % 60}/f{i}.txt", content=f"filler refund words number {i} that go on and on here")
                for i in range(n)
            ]
            + [Entry(path=f"/top/f{i}.txt", content="refund refund refund refund") for i in range(5_000)]
            + [
                Entry(path=f"/tiny/f{i}.txt", content="one long line that says refund once and then goes on")
                for i in range(2)
            ],
            parents=True,
            authority=SYSTEM,
        )
        await storage.rebuild()
        counted = Counted(storage)
        for root in ("/tiny", "/low/d1", "/low"):
            result = await fs.search("refund", paths=[root], authority=SYSTEM)
            show(
                f"search beneath {root} (rows, errors)",
                (len(result.rows), [str(e.message)[:90] for e in result.errors]),
            )
        for size in (100, 300, 1_000, 2_000, 4_000, 5_500):
            paths = [f"/low/d{i % 60}/f{i}.txt" for i in range(size)]
            for verb, call in (
                ("search", lambda p: fs.search("refund", paths=p, authority=SYSTEM)),
                ("grep", lambda p: fs.grep("refund", paths=p, output_mode="files", authority=SYSTEM)),
                ("glob", lambda p: fs.glob("*.txt", paths=p, authority=SYSTEM)),
            ):
                counted.n = 0
                result = await call(paths)
                show(
                    f"{verb} over {size} listed files (statements, rows, errors)",
                    (counted.n, len(result.rows), [str(e.message)[:140] for e in result.errors]),
                )
        await fs.close()


async def shell_forms() -> None:
    print("\n## The library's grep in a line")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    await fs.write(
        [Entry(path="/d/a", content="a x\nab x\nabb x\n"), Entry(path="/d/b.md", content="ab x\n")],
        parents=True,
        authority=SYSTEM,
    )
    for line in (
        "grep -E 'ab{,1} ' /d/a",
        "grep --include='*.md' ab /d/b.md",
        "grep -r ab /d/a",
        "grep -rq ab /d/a /nope; echo $?",
        "grep -rq ab /nope /d/a; echo $?",
        "echo before; grep -rE '" + "(" * 300 + "a" + ")" * 300 + "' /d; echo after",
    ):
        try:
            run = await fs.cli(line, authority=Authority.of(Principal("bob")))
            show(line[:60], (run.stdout, run.stderr, run.exit_code))
        except BaseException as exc:
            show(line[:60], f"RAISED {type(exc).__name__}: {str(exc)[:100]}")
    await fs.close()


def gnu_forms() -> None:
    print("\n## The same forms under GNU grep")
    with tempfile.TemporaryDirectory() as home:
        (DiskPath(home) / "a").write_text("a x\nab x\nabb x\n")
        for args in (
            ["-E", "ab{,1} ", "a"],
            ["--include=*.md", "ab", "a"],
            ["-r", "ab", "a"],
            ["-rq", "ab", "a", "nope"],
            ["-rq", "ab", "nope", "a"],
        ):
            done = subprocess.run(["grep", *args], cwd=home, capture_output=True, text=True, timeout=10)
            show("grep " + " ".join(args), (done.stdout, done.stderr, done.returncode))


async def main() -> None:
    for section in (faces, ranking, patterns, bodies, lists, shell_forms):
        try:
            await section()
        except Exception as exc:
            print("SECTION FAILED", section.__name__, type(exc).__name__, str(exc)[:300])

    gnu_forms()


asyncio.run(main())
