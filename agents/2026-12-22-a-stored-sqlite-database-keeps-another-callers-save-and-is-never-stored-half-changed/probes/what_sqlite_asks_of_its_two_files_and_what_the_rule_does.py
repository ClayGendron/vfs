"""What SQLite asks of a stored database and of the journal beside it, today and under a prototype of the rule.

`Traced` is `CallerFiles` as built, with each change of `t.db` and of the files beside it written down. `Ruled` adds the
rule: a `t.db-journal` that a run makes while it has `t.db` open to write is held and never stored, `t.db` is not saved
at a close while that journal holds an unfinished transaction, and such a journal, or a closed one, goes with the last
handle on `t.db`. In a trace `[J]` marks a call made while the journal beside `t.db` begins with SQLite's magic, and `xN` a call repeated.

Programs run one at a time. Export WASIVERSE_STORE and WASIVERSE_CACHE for a store that holds `js`, `sqlite3`, `python`
and `awk`, then:

    cd /home/user/vfs && timeout 600 env PYTHONPATH=. uv run --no-sync python <this file>
"""

import asyncio
import json

from tests.support.caller_files import ANN, CAROL, SYSTEM, body_of, granted, put
from tests.support.stored_databases import database_of
from vfs import AsyncVirtualFileSystem
from vfs.paths import Path, normalize_path
from vfs.programs import words
from vfs.programs.caller_files import CallerFiles
from vfs.result_errors import ErrorKind, classified
from vfs.vid import ABSENT
from wasiverse import Errno

MAGIC = bytes.fromhex("d9d505f920a163d7")
DB = "/work/t.db"
TRACE: list[str] = []
CALLS = [0]


class Traced(CallerFiles):
    def __init__(self, *args, charge, **kw):
        def counted():
            CALLS[0] += 1
            return charge()

        super().__init__(*args, charge=counted, **kw)

    def _note(self, what: str, path: str, answer=None) -> None:
        if not path.startswith(DB):
            return
        body = self._bodies.get(f"{DB}-journal")
        mark = " [J]" if body is not None and bytes((body.data or b"")[:8]) == MAGIC else ""
        said = f"={answer.name}" if isinstance(answer, Errno) else ""
        TRACE.append(f"{what} {path.removeprefix('/work/')}{said}{mark}")

    async def open(self, path, **kw):
        answer = await super().open(path, **kw)
        if kw["create"] or kw["access"] != "ro":
            self._note("open", normalize_path(path), answer)
        return answer

    async def write(self, handle, data, **kw):
        answer = await super().write(handle, data, **kw)
        self._note("write", self._handles[handle].path, answer)
        return answer

    async def set_size(self, handle, size):
        answer = await super().set_size(handle, size)
        self._note(f"cut-to-{size}", self._handles[handle].path, answer)
        return answer

    async def sync(self, handle, **kw):
        path = self._handles[handle].path
        self._note("SYNC", path)
        answer = await super().sync(handle, **kw)
        if isinstance(answer, Errno):
            self._note("SYNC refused", path, answer)
        return answer

    def close(self, handle, *, commit=True):
        if (opened := self._handles.get(handle)) is not None and opened.body is not None:
            self._note("close" if commit else "drop", opened.path)
        return super().close(handle, commit=commit)

    async def remove(self, path):
        self._note("remove", normalize_path(path))
        return await super().remove(path)


class Ruled(Traced):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self._journals, self._refused_at = {}, set()

    async def open(self, path, **kw):
        answer = await super().open(path, **kw)
        key = normalize_path(path)
        body, owner = self._bodies.get(key), self._bodies.get(key.removesuffix("-journal"))
        made = body is not None and body.guard == ABSENT and key.endswith("-journal")
        if made and owner is not None and owner.writers and key not in self._journals:
            self._journals[key] = body
            body.users += 1
        return answer

    def _holds(self, body) -> bool:
        """Whether *body* is a held journal: empty, not begun, or with SQLite's magic."""
        return self._journals.get(body.path) is body and bytes((body.data or b"")[:8]) in (b"", bytes(8), MAGIC)

    async def _saved(self, body):
        if self._holds(body):
            return None
        answer = await super()._saved(body)
        if isinstance(answer, Errno):
            self._refused_at.add(body.path)
        return answer

    async def _last_saved(self, body, handle):
        journal = self._journals.get(f"{body.path}-journal")
        if journal is None or bytes((journal.data or b"")[:8]) != MAGIC:
            return await super()._last_saved(body, handle)
        if body.path not in self._refused_at:
            detail = "the file was not saved, because the program ended inside a transaction of SQLite"
            self._refused_changes.keep(classified(ErrorKind.cancelled, Path(body.path), detail=detail))
        self._let_go(body, handle)
        return Errno.ECANCELED

    def _let_go(self, body, handle):
        super()._let_go(body, handle)
        if self._holds(body) and not body.writers:
            self._bodies[body.path] = body
        journal = self._journals.get(f"{body.path}-journal")
        unfinished = journal is not None and bytes((journal.data or b"")[:8]) == MAGIC
        if journal is not None and not body.writers and (unfinished or not journal.writers):
            self._forget(journal)
            if self._bodies.get(journal.path) is journal:
                del self._bodies[journal.path]

    def _forget(self, journal):
        if self._journals.pop(journal.path, None) is not None:
            journal.users -= 1
            self._recount(journal)

    async def remove(self, path):
        journal = self._journals.get(normalize_path(path))
        answer = await super().remove(path)
        if journal is not None and answer is None:
            self._forget(journal)
        return answer


def shown() -> str:
    runs: list[list] = []
    for each in TRACE:
        if runs and runs[-1][0] == each:
            runs[-1][1] += 1
        else:
            runs.append([each, 1])
    # A long alternation of writes is cut in the middle, and says so.
    said = [text if times == 1 else f"{text} x{times}" for text, times in runs]
    cut = said if len(said) < 34 else [*said[:12], f"... {len(said) - 28} more: {sorted({r[0] for r in runs[12:-16]})}", *said[-16:]]
    return "; ".join(cut)


def bun(*statements: str, then: str = "d.close()") -> tuple[str, list[str]]:
    ran = "".join(f"d.run({json.dumps(s)});" for s in statements)
    return "bun", ["-e", f'const {{Database}}=require("bun:sqlite"); const d=new Database("t.db"); {ran} {then}']


def python(*statements: str, then: str = "db.commit(); db.close()") -> tuple[str, list[str]]:
    ran = "\n".join(f"db.execute({s!r})" for s in statements)
    return "python3", ["-c", f"import os, sqlite3\ndb = sqlite3.connect('t.db')\n{ran}\n{then}"]


def shell(*statements: str) -> tuple[str, list[str]]:
    return "sqlite3", ["t.db", ";".join(statements) + ";"]


ADDS = "insert into t values (9)"
CHANGES = "update t set a = a || 1"
SMALL = database_of("create table t(a)", "insert into t values (1)")
ROWS = "with recursive n(i) as (select 1 union all select i + 1 from n where i < 60000) "
LARGE = database_of("create table t(a)", f"{ROWS} insert into t select i || hex(randomblob(60)) from n")
RETRIES = """
import sqlite3
for turn in range(3):
    db = sqlite3.connect("t.db")
    try:
        db.execute("insert into t values (9)"); db.commit(); print("saved at turn", turn); break
    except sqlite3.OperationalError as error:
        print(error)
    finally:
        db.close()
"""


async def case(name: str, kind: type, base: bytes, *runs, raced: bool = False, trace: bool = False) -> None:
    fs = AsyncVirtualFileSystem()
    await put(fs, DB, base)
    await granted(fs, work="read_write")
    await fs.set_posture("/bin", "read", authority=SYSTEM)
    await fs.grant(DB, "carol", "read_write", authority=SYSTEM)
    write, first = fs.write, [raced]
    theirs = database_of("insert into t values (100)", base=base)

    async def carol_first(**asked):
        if first[0] and str(asked["path"]) == DB:
            first[0] = False
            assert (await write(path=DB, data=theirs, authority=CAROL)).success
        return await write(**asked)

    fs.write = carol_first
    words.CallerFiles = kind
    print(f"\n[{kind.__name__}] {name}")
    for word, args in runs:
        TRACE.clear()
        CALLS[0] = 0
        run = await fs.exec(f"/bin/{word}", args, cwd="/work", authority=ANN)
        facts = [f"{e.severity.value} {e.kind} {e.path}" for e in run.errors]
        said = (run.stdout.strip() or run.stderr.strip()[-110:]).replace("\n", " | ")[:110]
        print(f"  {word}: status {run.exit_code}, {CALLS[0]} verb calls, {said!r}, {facts}")
        if trace:
            print(f"    {shown()}")
    names = sorted(str(row.path).removeprefix("/work/") for row in (await fs.ls("/work", authority=ANN)).rows)
    stored = await body_of(fs, DB)
    same = "the bytes before" if stored == base else "carol's bytes" if stored == theirs else "other bytes"
    print(f"  stored: {names}; t.db holds {same}")
    await fs.close()


async def main() -> None:
    reads = shell("select count(*), group_concat(substr(a,1,4)) from (select a from t limit 4)", "pragma integrity_check")
    for kind in (Traced, Ruled):
        for word in (bun, shell, python):
            await case("one row added", kind, SMALL, word(ADDS), reads, trace=True)
        await case("every row of a large table changed and committed", kind, LARGE, bun("begin", CHANGES, "commit"), reads, trace=True)
        await case("the same, rolled back", kind, LARGE, bun("begin", CHANGES, "rollback"), reads, trace=True)
        await case("a throw inside the large change", kind, LARGE, bun("begin", CHANGES, then="throw 1"), reads, trace=True)
        await case("os._exit inside the large change", kind, LARGE, python(CHANGES, then="os._exit(0)"), reads, trace=True)
        for word in (bun, shell, python):
            await case("carol saves first, then a read", kind, SMALL, word(ADDS), reads, raced=True)
        await case("carol saves first, and the script tries again", kind, SMALL, ("python3", ["-c", RETRIES]), reads, raced=True)
    for mode in ("journal_mode=persist", "journal_mode=truncate", "synchronous=off", "locking_mode=exclusive", "journal_mode=wal"):
        await case(f"pragma {mode}, one row added", Ruled, SMALL, shell(f"pragma {mode}", ADDS), reads, trace=True)
    for word in (bun, python):
        asks = 'console.log(d.query("pragma journal_mode=wal").get()); d.close()' if word is bun else "print(db.execute('pragma journal_mode=wal').fetchall())"
        await case("which mode a request for wal is answered with", Ruled, SMALL, word(then=asks))
    await case("carol saves first under persist, then a read", Ruled, SMALL, shell("pragma journal_mode=persist", ADDS), reads, raced=True)
    await case("a transaction over two databases", Ruled, SMALL,
               shell("attach 'u.db' as u", "create table u.v(b)", "begin", ADDS, "insert into u.v values (5)", "commit"), reads, trace=True)
    awk = ("awk", ['BEGIN { print "one" > "notes"; print "two" > "notes-journal" }'])
    await case("a program that is not SQLite writes notes and notes-journal", Ruled, SMALL, awk)


asyncio.run(main())
