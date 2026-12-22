"""The four JavaScript words run by the real program: what a stored file imports, reads and saves, and how it ends.

The world of each test is closed at its root. ``ann`` holds ``read_write`` at ``/work``, and shares ``/shared`` with
``carol``, who may add files there and change none of ann's.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy import select

from tests.lint.shapes import REPO
from tests.support.caller_files import ANN, CAROL, SYSTEM, body_of, granted, put
from vfs import AsyncVirtualFileSystem
from vfs.result_errors import ErrorKind, Severity

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs import Authority
    from vfs.results import Run

pytestmark = pytest.mark.programs("js")

WORDS: Final = ("node", "bun", "js", "qjs")
PAGE: Final = (REPO / "documentation/reference/programs.md").read_text(encoding="utf-8")

REPORT: Final = """import fs from "node:fs";
import { total } from "./helpers.mjs";
const rows = JSON.parse(fs.readFileSync("sales.json", "utf8"));
fs.writeFileSync("out.json", JSON.stringify(total(rows)));
"""
HELPERS: Final = "export const total = (rows) => rows.reduce((sum, row) => sum + row.n, 0);\n"
TYPED: Final = "const n: number = 42; console.log(n)"
ONE_TEST: Final = 'const { test, expect } = require("bun:test"); test("%s", () => expect(1).toBe(%d))'
READ_INPUT: Final = {
    "descriptor 0": 'require("fs").readFileSync(0, "utf8")',
    "/dev/stdin": 'require("fs").readFileSync("/dev/stdin", "utf8")',
    "process.stdin": "process.stdin.readAllSync().toString()",
}
"""Each way a program reads its standard input."""


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    await put(kernel, "/work/.keep")
    await put(kernel, "/shared/.keep")
    await granted(kernel, work="read_write", shared="read_write")
    assert (await kernel.grant("/shared", "carol", "add", authority=SYSTEM)).success
    assert (await kernel.set_posture("/bin", "read", authority=SYSTEM)).success
    yield kernel
    await kernel.close()


async def _exec(
    fs: AsyncVirtualFileSystem, word: str, *args: str, who: Authority = ANN, cwd: str = "/work", **asked: Any
) -> Run:
    return await fs.exec(f"/bin/{word}", list(args), cwd=cwd, authority=who, **asked)


async def _calls(fs: AsyncVirtualFileSystem) -> list[tuple[str, str]]:
    """The verb and the path of each row the call log keeps under the last ``exec``, in order."""
    await fs._kernel_store.drain()
    calls = fs._kernel_store.tables.calls

    async def ask(transaction: Any) -> list[dict[str, Any]]:
        asked = select(calls).order_by(calls.c.call_id)
        return [dict(row) for row in (await transaction.execute(asked)).mappings().all()]

    rows = await fs._kernel_store.query(ask)
    ran = [row["call_id"] for row in rows if row["verb"] == "exec"][-1]
    return [(row["verb"], row["path"]) for row in rows if row["parent_call_id"] == ran]


# ---------------------------------------------------------------------------
# A stored program and what it imports
# ---------------------------------------------------------------------------


async def test_a_stored_program_reads_and_writes_as_its_caller(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/report.mjs", REPORT)
    await put(fs, "/work/helpers.mjs", HELPERS)
    await put(fs, "/work/sales.json", '[{"n": 40}, {"n": 2}]')
    ran = await _exec(fs, "node", "report.mjs")
    assert (ran.exit_code, ran.stdout, ran.stderr, ran.errors) == (0, "", "", [])
    assert await body_of(fs, "/work/out.json") == "42"
    (saved,) = (await fs.versions("/work/out.json", authority=SYSTEM)).rows
    assert (saved.actor, saved.version) == ("ann", 1)
    assert await _calls(fs) == [
        ("stat", "/work"),
        ("stat", "/work/report.mjs"),
        ("read", "/work/report.mjs"),
        ("stat", "/work/helpers.mjs"),
        ("read", "/work/helpers.mjs"),
        ("read", "/work/sales.json"),
        ("stat", "/work/out.json"),
        ("stat", "/work"),
        ("write", "/work/out.json"),
    ]

    await put(fs, "/work/sales.json", '[{"n": 1}]')
    typed = await fs.cli("cd /work; node report.mjs; cat out.json", authority=ANN)
    assert (typed.exit_code, typed.stdout, typed.stderr) == (0, "1", "")
    await put(fs, "/shared/report.mjs", REPORT.replace("out.json", "/work/out.json"))
    await put(fs, "/shared/helpers.mjs", HELPERS)
    await put(fs, "/shared/sales.json", '[{"n": 7}]')
    theirs = await _exec(fs, "node", "report.mjs", who=CAROL, cwd="/shared")
    assert (theirs.exit_code, await body_of(fs, "/work/out.json")) == (1, "1")


IMPORTS: Final[dict[str, tuple[str, list[str], dict[str, str], int]]] = {
    "an ES module by its exact name": (
        "node",
        ["s.mjs"],
        {"s.mjs": 'import { x } from "./m.mjs"; console.log(x)', "m.mjs": "export const x = 42"},
        0,
    ),
    "require finds x.js": (
        "node",
        ["s.js"],
        {"s.js": 'console.log(require("./x"))', "x.js": "module.exports = 42"},
        0,
    ),
    "import finds x/index.js": (
        "node",
        ["s.mjs"],
        {"s.mjs": 'import x from "./x"; console.log(x)', "x/index.js": "export default 42"},
        0,
    ),
    "a name resolves from the folder of its file": (
        "node",
        ["lib/s.mjs"],
        {"lib/s.mjs": 'import x from "./x.mjs"; console.log(x)', "lib/x.mjs": "export default 42", "x.mjs": "throw 1"},
        0,
    ),
    "JSON by import": (
        "node",
        ["s.mjs"],
        {"s.mjs": 'import d from "./d.json"; console.log(d.a)', "d.json": '{"a": 42}'},
        0,
    ),
    "JSON by require": ("node", ["s.js"], {"s.js": 'console.log(require("./d.json").a)', "d.json": '{"a": 42}'}, 0),
    "a .ts under bun": (
        "bun",
        ["s.ts"],
        {"s.ts": 'import { x } from "./m"; console.log(x)', "m.ts": "export const x: number = 42"},
        0,
    ),
    "a .js that sets module.exports, by import": (
        "node",
        ["s.mjs"],
        {"s.mjs": 'import x from "./x.js"; console.log(x)', "x.js": "module.exports = 42"},
        1,
    ),
    "a file that exports, by require": (
        "node",
        ["s.js"],
        {"s.js": 'console.log(require("./x.js"))', "x.js": "export default 42"},
        1,
    ),
    "-e, from the directory of the run": (
        "node",
        ["-e", 'console.log(require("./x.js"))'],
        {"x.js": "module.exports = 42"},
        0,
    ),
}


@pytest.mark.parametrize("how", IMPORTS)
async def test_one_stored_file_imports_another(fs: AsyncVirtualFileSystem, how: str) -> None:
    word, args, files, status = IMPORTS[how]
    for name, body in files.items():
        await put(fs, f"/work/{name}", body)
    ran = await _exec(fs, word, *args)
    assert (ran.exit_code, ran.stdout) == (status, "42\n" if status == 0 else ""), ran
    assert ("SyntaxError" in ran.stderr) is (status == 1)


async def test_a_program_read_from_input_imports_from_the_directory_of_the_run(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/x.js", "module.exports = 42")
    ran = await _exec(fs, "node", stdin=b'console.log(require("./x.js"))')
    assert (ran.exit_code, ran.stdout) == (0, "42\n"), ran


async def test_types_are_read_by_the_extension_and_in_bun_code(fs: AsyncVirtualFileSystem) -> None:
    for name in ("s.ts", "s.js", "s.mjs"):
        await put(fs, f"/work/{name}", TYPED)
    for word, args, status in (
        ("node", ("s.ts",), 0),
        ("bun", ("s.js",), 1),
        ("bun", ("s.mjs",), 1),
        ("bun", ("-e", TYPED), 0),
        ("node", ("-e", TYPED), 1),
    ):
        ran = await _exec(fs, word, *args)
        assert (ran.exit_code, ran.stdout) == (status, "42\n" if status == 0 else ""), (word, args)


@pytest.mark.parametrize("word", WORDS)
async def test_a_package_is_never_found(fs: AsyncVirtualFileSystem, word: str) -> None:
    for stored in ("lodash.js", "node_modules/lodash/index.js"):
        await put(fs, f"/work/{stored}", 'console.log("a stored lodash ran")')
    await put(fs, "/work/s.mjs", 'import "lodash"')
    await put(fs, "/work/s.cjs", 'require("lodash")')
    for script in ("s.mjs", "s.cjs"):
        ran = await _exec(fs, word, script)
        assert (ran.exit_code, ran.stdout, ran.errors) == (1, "", [])
        assert ran.stderr.startswith("Error: Cannot find module 'lodash'\n")
        assert not [path for _, path in await _calls(fs) if "lodash" in path]


async def test_a_name_that_matches_two_files_is_refused(fs: AsyncVirtualFileSystem) -> None:
    for name in ("x.js", "x.ts"):
        await put(fs, f"/work/{name}", 'console.log("ran")')
    ran = await _exec(fs, "node", "-e", 'require("./x")')
    assert (ran.exit_code, ran.stdout) == (1, "")
    assert "it matches /work/x.ts and /work/x.js; name the file with its extension" in ran.stderr


async def test_a_stored_file_never_takes_the_name_of_a_built_in(fs: AsyncVirtualFileSystem) -> None:
    for stored in ("fs.js", "node_modules/fs/index.js"):
        await put(fs, f"/work/{stored}", 'module.exports = "planted"')
    ran = await _exec(fs, "node", "-e", 'console.log(typeof require("fs").readFileSync)')
    assert (ran.exit_code, ran.stdout) == (0, "function\n")
    assert await _calls(fs) == [("stat", "/work")]


# ---------------------------------------------------------------------------
# Whose rights an imported file has
# ---------------------------------------------------------------------------


async def test_an_imported_file_has_the_rights_of_who_started_the_run(fs: AsyncVirtualFileSystem) -> None:
    """A leak test: guards a stored file that reads with the rights of whoever wrote it."""
    await put(fs, "/work/private.txt", "only ann reads this")
    helper = 'import fs from "fs"; export const text = fs.readFileSync("/work/private.txt", "utf8")'
    assert (await fs.write(path="/shared/helper.mjs", content=helper, authority=CAROL)).success
    code = 'import { text } from "./helper.mjs"; console.log(text)'
    mine = await _exec(fs, "node", "-e", code, cwd="/shared")
    assert (mine.exit_code, mine.stdout) == (0, "only ann reads this\n")
    theirs = await _exec(fs, "node", "-e", code, who=CAROL, cwd="/shared")
    assert (theirs.exit_code, theirs.stdout, "only ann" in str(theirs)) == (1, "", False)


async def test_a_caller_at_add_can_plant_a_file_and_an_exact_import_is_safe(fs: AsyncVirtualFileSystem) -> None:
    """A leak test: guards the one way the page gives to keep another caller's file out of a run."""
    assert (await fs.write(path="/shared/x.js", content='module.exports = "ann\'s"', authority=ANN)).success
    planted = 'module.exports = "planted"'
    refused = await fs.write(path="/shared/x.js", content=planted, authority=CAROL)
    assert [error.kind for error in refused.errors] == [ErrorKind.permission_denied]
    assert (await fs.write(path="/shared/x", content=planted, authority=CAROL)).success
    for name, answer in (("./x", "planted\n"), ("./x.js", "ann's\n")):
        ran = await _exec(fs, "node", "-e", f'console.log(require("{name}"))', cwd="/shared")
        assert (ran.exit_code, ran.stdout) == (0, answer)


@pytest.mark.parametrize(
    ("right", "kind", "at", "said"),
    [
        ("list", ErrorKind.permission_denied, "/closed/m.mjs", "Permission denied"),
        (None, ErrorKind.not_found, "/closed", "No such file or directory"),
    ],
    ids=["listed", "hidden"],
)
async def test_a_file_the_caller_may_not_read_cannot_be_imported(
    fs: AsyncVirtualFileSystem, right: Any, kind: ErrorKind, at: str, said: str
) -> None:
    await put(fs, "/closed/m.mjs", 'console.log("a secret line")')
    if right is not None:
        assert (await fs.grant("/closed", "ann", right, authority=SYSTEM)).success
    ran = await _exec(fs, "node", "-e", 'import "/closed/m.mjs"')
    assert (ran.exit_code, ran.stdout, "secret" in str(ran)) == (1, "", False)
    assert said in ran.stderr
    told = [(error.kind, str(error.path), error.severity) for error in ran.errors]
    assert told == [(kind, at, Severity.warning)]


async def test_a_run_costs_a_counted_number_of_verb_calls(fs: AsyncVirtualFileSystem) -> None:
    """Guards a program that asks for more files at its start or at an import than the page says."""
    for name, body in {
        "one.js": "console.log(1)",
        "exact.js": 'require("./x.js")',
        "bare.js": 'require("./x")',
        "folder.js": 'require("./f")',
        "missing.js": 'require("./gone")',
        "x.js": "",
        "f/index.js": "",
    }.items():
        await put(fs, f"/work/{name}", body)
    counted = {}
    for name in ("one", "exact", "bare", "folder", "missing"):
        await _exec(fs, "node", f"{name}.js")
        counted[name] = len(await _calls(fs))
    assert counted == {"one": 3, "exact": 3 + 2, "bare": 3 + 8, "folder": 3 + 10, "missing": 3 + 10}


# ---------------------------------------------------------------------------
# What a run is handed, and how it ends
# ---------------------------------------------------------------------------


async def test_the_words_and_the_input_reach_the_program(fs: AsyncVirtualFileSystem) -> None:
    code = "console.log(JSON.stringify(process.argv))"
    await put(fs, "/work/s.js", code)
    for word, before in (("node", ["s.js"]), ("bun", ["run", "s.js"]), ("node", ["-e", code])):
        ran = await _exec(fs, word, *before, "a b", "--c")
        assert json.loads(ran.stdout) == [word, *before, "a b", "--c"]


@pytest.mark.parametrize("way", READ_INPUT)
async def test_a_program_reads_its_input_whole(fs: AsyncVirtualFileSystem, way: str) -> None:
    code = f"console.log(JSON.stringify({READ_INPUT[way]}))"
    ran = await fs.cli(f"printf 'a\\nb\\n' | node -e '{code}'", authority=ANN)
    assert (ran.exit_code, ran.stdout, ran.stderr) == (0, '"a\\nb\\n"\n', "")


ENDS: Final[dict[str, tuple[str, int, str, str]]] = {
    "exit(3)": ("process.exit(3)", 3, "", ""),
    "exit(300)": ("process.exit(300)", 44, "", ""),
    "exitCode = 4": ("process.exitCode = 4", 4, "", ""),
    "exit() forgets exitCode": ("process.exitCode = 4; process.exit()", 0, "", ""),
    "a throw": ('console.log("before"); throw new Error("boom")', 1, "before\n", "Error: boom"),
    "a rejection": ('Promise.reject(new Error("later"))', 1, "", "Error: later"),
    "a syntax error": ("let x = ;", 1, "", "SyntaxError"),
    "an await nothing settles": (
        'import "fs"; console.log("a"); await new Promise(() => {}); console.log("b")',
        0,
        "a\n",
        "",
    ),
}


@pytest.mark.parametrize("end", ENDS)
async def test_how_a_run_ends(fs: AsyncVirtualFileSystem, end: str) -> None:
    code, status, printed, said = ENDS[end]
    ran = await _exec(fs, "node", "-e", code)
    assert (ran.success, ran.exit_code, ran.stdout, ran.errors) == (True, status, printed, [])
    assert ran.stderr.startswith(said) and bool(ran.stderr) is bool(said)


async def test_a_first_line_runs_in_an_es_module_and_not_in_commonjs(fs: AsyncVirtualFileSystem) -> None:
    for name, status, printed in (("s.mjs", 0, "1\n"), ("s.cjs", 1, "")):
        await put(fs, f"/work/{name}", "#!/usr/bin/env node\nconsole.log(1)\n")
        ran = await _exec(fs, "node", name)
        assert (ran.exit_code, ran.stdout, "SyntaxError" in ran.stderr) == (status, printed, status == 1)


async def test_timers_and_promises_settle_before_the_run_ends(fs: AsyncVirtualFileSystem) -> None:
    code = """import "fs";
setTimeout(() => console.log("timer"), 5);
Promise.resolve().then(() => console.log("promise"));
console.log("first");
await null;
console.log("awaited");"""
    ran = await _exec(fs, "node", "-e", code)
    assert (ran.exit_code, ran.stdout) == (0, "first\npromise\nawaited\ntimer\n")


async def test_a_run_ends_at_its_budgets() -> None:
    loops = AsyncVirtualFileSystem(shell_budgets={"fuel": 100_000_000})
    spent = await _exec(loops, "node", "-e", "console.log(1); for (;;) {}", cwd="/")
    assert (spent.exit_code, spent.stdout, [error.kind for error in spent.errors]) == (
        137,
        "1\n",
        [ErrorKind.budget_exhausted],
    )
    waits = AsyncVirtualFileSystem(shell_budgets={"deadline_ms": 1_000})
    late = await _exec(waits, "node", "-e", "setTimeout(() => {}, 3_600_000)", cwd="/")
    assert (late.exit_code, [error.kind for error in late.errors]) == (124, [ErrorKind.timeout])


@pytest.mark.slow
async def test_a_mebibyte_of_text_is_read_within_the_default_fuel(fs: AsyncVirtualFileSystem) -> None:
    """Counts fuel, so the size the page gives is held: four times this file is inside the default and five is not."""
    await put(fs, "/work/in.txt", ("x" * 63 + "\n") * (1 << 14))
    ran = await _exec(fs, "node", "-p", 'require("fs").readFileSync("in.txt", "utf8").length')
    assert (ran.exit_code, ran.stdout) == (0, f"{1 << 20}\n")
    default = 20_000_000_000
    assert default // 5 < ran.fuel_used < default // 4


async def test_nothing_of_one_run_reaches_the_next(fs: AsyncVirtualFileSystem) -> None:
    first = await _exec(fs, "node", "-p", "globalThis.kept = 1; typeof kept")
    second = await _exec(fs, "node", "-p", "typeof kept")
    assert (first.stdout, second.stdout) == ("number\n", "undefined\n")


# ---------------------------------------------------------------------------
# What a run saves, and the tests and the database it opens
# ---------------------------------------------------------------------------


async def test_a_save_refused_at_its_close_exits_0_and_leaves_a_warning(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards a lost save that nothing tells of: the program is told of none, so the warning is the only sign."""
    path = "/shared/note.txt"
    await put(fs, path, "old")
    assert (await fs.grant(path, "carol", "read_write", authority=SYSTEM)).success

    write = fs.write

    async def carol_first(**asked: Any) -> Any:
        assert (await write(path=path, content="carol's", authority=CAROL)).success
        return await write(**asked)

    monkeypatch.setattr(fs, "write", carol_first)
    ran = await _exec(fs, "node", "-e", 'require("fs").writeFileSync("note.txt", "mine")', cwd="/shared")
    assert (ran.exit_code, ran.stdout, ran.stderr, ran.success) == (0, "", "", True)
    told = [(error.kind, str(error.path), error.severity) for error in ran.errors]
    assert told == [(ErrorKind.conflict, path, Severity.warning)]
    assert await body_of(fs, path) == "carol's"


async def test_bun_test_runs_the_files_it_is_given_and_with_none_every_test_file_below(
    fs: AsyncVirtualFileSystem,
) -> None:
    await put(fs, "/shared/ours.test.js", ONE_TEST % ("ours", 1))
    theirs = ONE_TEST % ("theirs", 1)
    assert (await fs.write(path="/shared/deep/theirs.spec.js", content=theirs, parents=True, authority=CAROL)).success
    given = await _exec(fs, "bun", "test", "ours.test.js", cwd="/shared")
    assert (given.exit_code, given.stdout) == (0, "(pass) ours\n1 pass, 0 fail\n")
    every = await _exec(fs, "bun", "test", cwd="/shared")
    assert (every.exit_code, sorted(every.stdout.splitlines())) == (
        0,
        ["(pass) ours", "(pass) theirs", "2 pass, 0 fail"],
    )
    await put(fs, "/shared/bad.test.js", ONE_TEST % ("bad", 2))
    failed = await _exec(fs, "bun", "test", cwd="/shared")
    assert (failed.exit_code, "2 pass, 1 fail" in failed.stdout) == (1, True)
    none = await _exec(fs, "bun", "test")
    assert (none.exit_code, none.stdout) == (0, "0 pass, 0 fail\n")


async def test_one_test_file_that_cannot_be_read_ends_bun_test_before_any_test(fs: AsyncVirtualFileSystem) -> None:
    for name in ("a", "b"):
        await put(fs, f"/listed/{name}.test.js", ONE_TEST % (name, 1))
    assert (await fs.grant("/listed", "ann", "list", authority=SYSTEM)).success
    assert (await fs.grant("/listed/a.test.js", "ann", "read", authority=SYSTEM)).success
    ran = await _exec(fs, "bun", "test", cwd="/listed")
    assert (ran.exit_code, "pass" in ran.stdout) == (1, False)
    assert "open '/listed/b.test.js': Permission denied" in ran.stderr


async def test_a_stored_sqlite_database_is_written_and_read_back(fs: AsyncVirtualFileSystem) -> None:
    opened = 'const { Database } = require("bun:sqlite"); const d = new Database("t.db");'
    makes = 'd.run("create table t(a)"); d.run("insert into t values (42)"); d.close()'
    made = await _exec(fs, "bun", "-e", opened + makes)
    assert (made.exit_code, made.stdout, made.errors) == (0, "", []), made
    read = await _exec(fs, "bun", "-e", opened + 'console.log(d.query("select a from t").get().a)')
    assert (read.exit_code, read.stdout, read.errors) == (0, "42\n", []), read
    beside = [str(row.path) for row in (await fs.ls("/work", authority=ANN)).rows]
    assert beside == ["/work/.keep", "/work/t.db"]
    trashed = [str(row.path) for row in (await fs.ls("/trash/work", authority=SYSTEM)).rows]
    assert trashed == ["/trash/work/t.db-journal"]


PRAGMAS: Final = ("pragma journal_mode=memory", "pragma cache_spill=off")
"""What the page asks a program to run first, one statement to a call."""
DATABASE_WORDS: Final = ["bun", pytest.param("sqlite3", marks=pytest.mark.programs("sqlite3"))]


async def _asked(fs: AsyncVirtualFileSystem, word: str, statement: str, *, pragmas: tuple[str, ...] = ()) -> Run:
    """*statement* run by *word* over ``/shared/t.db`` as ann after *pragmas*; a query prints each value of column a."""
    if word == "sqlite3":
        return await _exec(fs, word, "t.db", "".join(f"{pragma};" for pragma in pragmas) + statement, cwd="/shared")
    first = "".join(f"d.run({json.dumps(pragma)});" for pragma in pragmas)
    query = f"for (const row of d.query({json.dumps(statement)}).all()) console.log(row.a);"
    then = query if statement.startswith("select") else f"d.run({json.dumps(statement)});"
    code = f'const {{ Database }} = require("bun:sqlite"); const d = new Database("t.db"); {first} {then}'
    return await _exec(fs, word, "-e", code, cwd="/shared")


async def _refused_insert(
    fs: AsyncVirtualFileSystem, word: str, monkeypatch: pytest.MonkeyPatch, pragmas: tuple[str, ...]
) -> None:
    """ann's insert into ``/shared/t.db`` refused, since carol saves the database with the row 100 in front of it."""
    path = "/shared/t.db"
    made = await _asked(fs, word, "create table t(a)", pragmas=pragmas)
    assert (made.exit_code, made.errors) == (0, []), made
    assert (await fs.grant(path, "carol", "read_write", authority=SYSTEM)).success
    stored = await body_of(fs, path)
    assert isinstance(stored, bytes)
    with closing(sqlite3.connect(":memory:")) as theirs:
        theirs.deserialize(stored)
        theirs.execute("insert into t values (100)")
        theirs.commit()
        hundred = theirs.serialize()
    write = fs.write

    async def carol_first(**asked: Any) -> Any:
        if str(asked["path"]) == path:
            assert (await write(path=path, data=hundred, authority=CAROL)).success
        return await write(**asked)

    with monkeypatch.context() as raced:
        raced.setattr(fs, "write", carol_first)
        lost = await _asked(fs, word, "insert into t values (9)", pragmas=pragmas)
    assert lost.exit_code != 0 and "disk I/O error" in lost.stderr, lost
    assert (ErrorKind.conflict, path) in [(error.kind, str(error.path)) for error in lost.errors]
    assert await body_of(fs, path) == hundred


@pytest.mark.parametrize("word", DATABASE_WORDS)
async def test_a_refused_save_of_a_database_leaves_no_journal_to_undo_the_other_callers(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch, word: str
) -> None:
    """Guards the advice of the page: with the pragmas first, a later read finds the other caller's row."""
    await _refused_insert(fs, word, monkeypatch, PRAGMAS)
    read = await _asked(fs, word, "select a from t")
    assert (read.exit_code, read.stdout, read.errors) == (0, "100\n", []), read


@pytest.mark.parametrize("word", DATABASE_WORDS)
async def test_without_the_pragma_a_read_erases_another_callers_save_of_a_database(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch, word: str
) -> None:
    """Holds a harm that stands today, and no promise: when it goes red, the page's warning of it can go too."""
    await _refused_insert(fs, word, monkeypatch, ())
    before = await body_of(fs, "/shared/t.db")
    read = await _asked(fs, word, "select a from t")
    assert (read.exit_code, read.stdout, read.errors) == (0, "", []), read
    assert await body_of(fs, "/shared/t.db") != before


FILLED: Final = (
    "create table t(a); with recursive n(i) as (select 1 union all select i + 1 from n where i < 60000) "
    "insert into t select i || hex(randomblob(60)) from n;"
)
"""A table too large for SQLite's cache, so that a change of every row is written to the file before its commit."""
ENDINGS: Final = {"a throw": "throw 1", "an exit": "process.exit(0)", "its last line": ""}


@pytest.mark.programs("sqlite3")
@pytest.mark.parametrize("ending", ENDINGS)
async def test_a_program_that_ends_in_a_large_transaction_leaves_the_database_whole(
    fs: AsyncVirtualFileSystem, ending: str
) -> None:
    """Guards the second pragma of the page: a transaction never committed puts no page in the stored file."""
    filled = await _exec(fs, "sqlite3", "t.db", FILLED, cwd="/shared")
    assert (filled.exit_code, filled.errors) == (0, []), filled
    before = await body_of(fs, "/shared/t.db")
    first = "".join(f"d.run({json.dumps(pragma)});" for pragma in PRAGMAS)
    change = 'd.run("begin"); d.run("update t set a = a || 1");'
    code = f'const {{ Database }} = require("bun:sqlite"); const d = new Database("t.db"); {first} {change} '
    await _exec(fs, "bun", "-e", code + ENDINGS[ending], cwd="/shared")
    assert await body_of(fs, "/shared/t.db") == before
    beside = [str(row.path) for row in (await fs.ls("/shared", authority=ANN)).rows]
    assert beside == ["/shared/.keep", "/shared/t.db"]


IGNORED: Final = {
    "flag a": 'fs.writeFileSync("log", "two", { flag: "a" })',
    "flag wx": 'fs.writeFileSync("log", "two", { flag: "wx" })',
    "flag a by a promise": 'fs.promises.writeFile("log", "two", { flag: "a" })',
    "an encoding": 'fs.writeFileSync("log", "two", "base64")',
    "COPYFILE_EXCL": 'fs.copyFileSync("other", "log", 1)',
}
"""Each write whose last argument Node heeds and this program drops."""


@pytest.mark.parametrize("option", IGNORED)
async def test_a_write_takes_no_flag(fs: AsyncVirtualFileSystem, option: str) -> None:
    """Holds what the page warns of: when wasiverse heeds the option, this goes red and the bullet can go."""
    await put(fs, "/work/log", "one")
    await put(fs, "/work/other", "two")
    ran = await _exec(fs, "node", "-e", f'const fs = require("fs"); {IGNORED[option]}')
    assert (ran.exit_code, ran.stderr, ran.errors) == (0, "", [])
    assert await body_of(fs, "/work/log") == "two"


async def test_a_write_to_descriptor_1_stores_a_file_of_that_name(fs: AsyncVirtualFileSystem) -> None:
    ran = await _exec(fs, "node", "-e", 'require("fs").writeFileSync(1, "text"); process.stdout.write("out")')
    assert (ran.exit_code, ran.stdout, await body_of(fs, "/work/1")) == (0, "out", "text")


async def test_a_save_refused_at_its_open_is_told_to_the_program_and_is_no_warning(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/listed/a.txt", "theirs")
    assert (await fs.grant("/listed", "ann", "read", authority=SYSTEM)).success
    code = 'try { require("fs").writeFileSync("/listed/a.txt", "x") } catch (error) { console.log(error.code) }'
    ran = await _exec(fs, "node", "-e", code)
    assert (ran.exit_code, ran.stdout, ran.errors) == (0, "EACCES\n", [])
    assert await body_of(fs, "/listed/a.txt") == "theirs"


# ---------------------------------------------------------------------------
# What the page says the program has
# ---------------------------------------------------------------------------


def _names(label: str) -> list[str]:
    """The names in backticks of the page's one bullet that begins with *label*."""
    (bullet,) = re.findall(rf"^- \*\*{re.escape(label)}\*\*(.*)$", PAGE, re.MULTILINE)
    return re.findall(r"`([^`]+)`", bullet)


async def _answers(fs: AsyncVirtualFileSystem, names: list[str], asks: str) -> dict[str, str]:
    """What *asks*, code in which ``NAME`` stands for a name, answers for each of *names* in an ES module."""
    assert names
    code = "".join(f"out[{json.dumps(name)}] = {asks.replace('NAME', name)};\n" for name in names)
    ran = await _exec(
        fs, "node", "-e", f'import fs from "fs"; const out = {{}};\n{code}console.log(JSON.stringify(out))'
    )
    assert ran.exit_code == 0, ran.stderr
    return json.loads(ran.stdout)


async def test_the_names_the_page_lists_are_the_programs(fs: AsyncVirtualFileSystem) -> None:
    """Guards a page that promises a module the next release drops, or denies one it gains."""
    refused = "not available in the sandbox"
    asks = 'await import("NAME").then(() => "had", (error) => error.message)'
    has, refuses = _names("Modules it has"), _names("Modules it refuses")
    assert await _answers(fs, has, asks) == dict.fromkeys(has, "had")
    assert all(answer.endswith(refused) for answer in (await _answers(fs, refuses, asks)).values())

    lacks = _names("Names it lacks")
    assert await _answers(fs, lacks, "typeof NAME") == dict.fromkeys(lacks, "undefined")

    calls = _names("Calls it refuses")
    called = await _answers(fs, calls, 'await (async () => NAME(["x"]))().then(() => "ran", (error) => error.message)')
    assert all(answer.endswith(refused) for answer in called.values()), called


async def test_console_log_replaces_nothing_and_crypto_has_no_sha_1(fs: AsyncVirtualFileSystem) -> None:
    assert (await _exec(fs, "node", "-e", 'console.log("%s", 1)')).stdout == "%s 1\n"
    hashed = await _exec(fs, "node", "-e", 'require("crypto").createHash("sha1")')
    assert (hashed.exit_code, "Unsupported hash algorithm" in hashed.stderr) == (1, True)
