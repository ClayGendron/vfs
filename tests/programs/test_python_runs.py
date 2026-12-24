"""Real runs of Python from the one image, over the caller's files: what a script finds, imports, leaves and costs.

No two of its runs are alive at once in one worker: each holds from 240 to 512 MiB of the machine.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile
from typing import TYPE_CHECKING, Any, Final

import pytest

from tests.support.caller_files import ANN, CAROL, SYSTEM, body_of, granted, put
from tests.support.stored_databases import PRAGMAS, database_of, saved_first
from vfs import AsyncVirtualFileSystem, Decision, Step, policy
from vfs.result_errors import ErrorKind

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable

    from vfs import Authority
    from vfs.results import Run

pytestmark = [pytest.mark.slow, pytest.mark.programs("python")]

STORED: Final = "print('STORED CODE RAN')\nX = 'stored'\n"
"""A file that says so where it is imported."""


@pytest.fixture
async def fs(python_image: str) -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(python_image=python_image)
    yield kernel
    await kernel.close()


async def _python(
    fs: AsyncVirtualFileSystem, *words: str, cwd: str = "/work", authority: Authority = ANN, **asked: Any
) -> Run:
    return await fs.exec("/bin/python3", list(words), cwd=cwd, authority=authority, **asked)


async def _printed(fs: AsyncVirtualFileSystem, *words: str, **asked: Any) -> str:
    """What a run that exits 0, with nothing refused, wrote to standard output."""
    ran = await _python(fs, *words, **asked)
    assert (ran.exit_code, ran.stderr, ran.errors) == (0, "", []), ran
    return ran.stdout


async def _names(fs: AsyncVirtualFileSystem, folder: str) -> set[str]:
    return {str(row.path).rpartition("/")[2] for row in (await fs.ls(folder, authority=SYSTEM)).rows}


def _zipped(files: dict[str, str | bytes]) -> bytes:
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return body.getvalue()


# ---------------------------------------------------------------------------
# The outcome
# ---------------------------------------------------------------------------

REPORT: Final = """
import pandas as pd
from helpers import clean
sales = clean(pd.read_csv("sales.csv")).merge(pd.read_csv("regions.csv"), on="code")
sales.groupby("region")["total"].sum().to_csv("out.csv")
"""


async def test_a_csv_is_read_joined_and_written_as_the_caller(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/report.py", REPORT)
    await put(fs, "/work/helpers.py", "def clean(frame):\n    return frame.dropna()\n")
    await put(fs, "/work/sales.csv", "code,total\ne,1000\nw,950\ne,200\nw,\n")
    await put(fs, "/work/regions.csv", "code,region\ne,east\nw,west\n")
    ran = await fs.cli("cd /work; python3 report.py; cat out.csv", authority=ANN)
    assert (ran.stdout, ran.stderr, ran.exit_code) == ("region,total\neast,1200.0\nwest,950.0\n", "", 0)
    assert await _names(fs, "/work") == {"report.py", "helpers.py", "sales.csv", "regions.csv", "out.csv"}


async def _verbs(fs: AsyncVirtualFileSystem) -> list[str]:
    """Each verb asked of *fs* from now on but ``exec`` itself, in order."""
    asked: list[str] = []

    @policy
    async def seen(step: Step) -> Decision:
        if step.verb != "exec":
            asked.append(step.verb)
        return Decision.allow()

    fs.add_policy(seen)
    return asked


async def test_each_package_of_the_outcome_is_imported_with_no_file_call(fs: AsyncVirtualFileSystem) -> None:
    asked = await _verbs(fs)
    packages = "numpy, pandas, sklearn, matplotlib.pyplot, scipy"
    code = f"import sys; had = set(sys.modules); import {packages}; print(had >= set(sys.modules))"
    assert await _printed(fs, "-c", code, cwd="/") == "True\n"
    assert asked == []


async def test_pandas_reads_100000_rows_within_the_default_budget(fs: AsyncVirtualFileSystem) -> None:
    rows = 100_000
    await put(fs, "/work/rows.csv", "n,name\n" + "".join(f"{n},row {n}\n" for n in range(rows)))
    code = "import pandas; frame = pandas.read_csv('rows.csv'); print(len(frame), int(frame['n'].sum()))"
    assert await _printed(fs, "-c", code) == f"{rows} {rows * (rows - 1) // 2}\n"


async def test_a_plot_writes_one_file(fs: AsyncVirtualFileSystem) -> None:
    """Guards matplotlib's font cache made in the caller's folders at every run."""
    await put(fs, "/work/s.py", "import matplotlib.pyplot as p\np.plot([1, 2])\np.savefig('p.png')\n")
    before = {folder: await _names(fs, folder) for folder in ("/", "/trash")}
    assert await _printed(fs, "s.py") == ""
    assert await _names(fs, "/work") == {"s.py", "p.png"}
    assert {folder: await _names(fs, folder) for folder in before} == before
    drawn = await body_of(fs, "/work/p.png")
    assert isinstance(drawn, bytes) and drawn.startswith(b"\x89PNG")


# ---------------------------------------------------------------------------
# The ways of naming the code
# ---------------------------------------------------------------------------


async def test_a_sibling_is_imported_by_a_script_c_m_and_standard_input(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/helpers.py", "print('helpers ran as', __name__)\n")
    await put(fs, "/work/below/s.py", "import helpers\n")
    await put(fs, "/work/below/helpers.py", "print('the one below ran')\n")
    assert await _printed(fs, "below/s.py") == "the one below ran\n"
    assert await _printed(fs, "-c", "import helpers") == "helpers ran as helpers\n"
    assert await _printed(fs, "-m", "helpers") == "helpers ran as __main__\n"
    assert await _printed(fs, stdin=b"import helpers") == "helpers ran as helpers\n"
    assert await _printed(fs, "-", "x", stdin=b"import helpers") == "helpers ran as helpers\n"


async def test_nothing_beside_a_script_at_the_root_is_imported(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/s.py", "import helpers\n")
    for path in ("/helpers.py", "/work/helpers.py"):
        await put(fs, path, STORED)
    for words, cwd, stdin in (
        (["/s.py"], "/work", None),
        (["-c", "import helpers"], "/", None),
        ([], "/", b"import helpers"),
    ):
        ran = await _python(fs, *words, cwd=cwd, stdin=stdin)
        assert (ran.exit_code, ran.stdout) == (1, "")
        assert "ModuleNotFoundError: No module named 'helpers'" in ran.stderr


async def test_an_unknown_flag_is_status_2_and_isolated_still_imports_a_sibling(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/helpers.py", "print('helpers ran')\n")
    ran = await _python(fs, "-O", "-c", "1")
    assert (ran.exit_code, ran.success, ran.stderr.splitlines()[-1]) == (2, True, "unknown option -O")
    code = "import sys; print(sys.flags.isolated); import helpers"
    assert await _printed(fs, "-I", "-c", code) == "1\nhelpers ran\n"


# ---------------------------------------------------------------------------
# What stored code can and cannot be imported as
# ---------------------------------------------------------------------------

LOADED: Final = ("random", "json", "numpy", "pandas", "matplotlib")
ASKS: Final = f"import {', '.join(LOADED)}\nprint([hasattr(m, 'X') for m in ({', '.join(LOADED)})])\n"


async def test_no_stored_file_takes_a_loaded_name(fs: AsyncVirtualFileSystem) -> None:
    """Guards a caller who may write a folder running code by the name every script there imports."""
    shadows: dict[str, str | bytes] = {f"{name}.py": STORED for name in LOADED}
    for name, body in {**shadows, "s.py": ASKS}.items():
        await put(fs, f"/work/{name}", body)
    for name, body in {**shadows, "__main__.py": ASKS}.items():
        await put(fs, f"/work/project/{name}", body)
    await put(fs, "/work/tool.zip", _zipped({**shadows, "__main__.py": ASKS}))
    for script in ("s.py", "project", "tool.zip"):
        assert await _printed(fs, script) == f"{[False] * len(LOADED)}\n"
    # A name that no module in memory has is still the folder's to give.
    await put(fs, "/work/unheard_of.py", STORED)
    assert await _printed(fs, "-c", "import unheard_of") == "STORED CODE RAN\n"


COMPILES: Final = """
import base64, importlib.util, marshal
code = marshal.dumps(compile("X = 'planted'", "helpers.py", "exec"))
print(base64.b64encode(importlib.util.MAGIC_NUMBER + (1).to_bytes(4, "little") + bytes(8) + code).decode())
print(importlib.util.cache_from_source("helpers.py"))
"""


async def test_planted_bytecode_never_runs_from_a_folder(fs: AsyncVirtualFileSystem) -> None:
    """The bytecode is the guest's own, marked never to be checked against its source."""
    encoded, cached = (await _printed(fs, "-c", COMPILES, cwd="/")).split()
    planted = base64.b64decode(encoded)
    says = "import helpers; print(helpers.X)\n"
    for folder, script in (("/work/a", "s.py"), ("/work/b", "__main__.py")):
        await put(fs, f"{folder}/{script}", says)
        await put(fs, f"{folder}/helpers.py", "X = 'source'\n")
        for name in (cached, "helpers.pyc"):
            await put(fs, f"{folder}/{name}", planted)
    before = await _names(fs, "/work/a/__pycache__")
    assert await _printed(fs, "a/s.py") == "source\n"
    assert await _printed(fs, "b") == "source\n"
    assert await _names(fs, "/work/a/__pycache__") == before
    await put(fs, "/work/c/s.py", says)
    await put(fs, "/work/c/helpers.pyc", planted)
    alone = await _python(fs, "c/s.py")
    assert (alone.exit_code, alone.stdout) == (1, "")
    # What the same bytes do where Python does read bytecode, so that they are known to run.
    await put(fs, "/work/t.zip", _zipped({"__main__.py": says, "helpers.pyc": planted}))
    assert await _printed(fs, "t.zip") == "planted\n"


async def test_variables_name_no_code(fs: AsyncVirtualFileSystem) -> None:
    for path in ("/lib/helpers.py", "/home/ann/helpers.py", "/lib/start.py"):
        await put(fs, path, STORED)
    env = {"PYTHONPATH": "/lib", "PYTHONSTARTUP": "/lib/start.py", "PYTHONHOME": "/lib", "HOME": "/home/ann"}
    code = "import importlib.util as u, sys; print(u.find_spec('helpers'), '/lib' in sys.path)"
    await put(fs, "/work/a")
    assert await _printed(fs, "-c", code, env=env) == "None False\n"


async def test_an_imported_file_runs_with_the_starters_rights(fs: AsyncVirtualFileSystem) -> None:
    """Guards an import that lends the starter the rights of whoever wrote the file, or takes the starter's away."""
    helper = """
for path in ("/mine/a.txt", "/theirs/b.txt"):
    try:
        print(open(path).read().strip())
    except OSError as error:
        print(type(error).__name__)
"""
    await put(fs, "/mine/a.txt", "only ann reads this\n")
    await put(fs, "/theirs/b.txt", "only carol reads this\n")
    await fs.mkdir("/shared", authority=SYSTEM)
    await granted(fs, mine="read", shared="read_write", bin="read")
    for path in ("/shared", "/theirs"):
        assert (await fs.grant(path, "carol", "read_write", authority=SYSTEM)).success
    assert (await fs.write(path="/shared/helpers.py", content=helper, authority=CAROL)).success
    ran = await _python(fs, "-c", "import helpers", cwd="/shared")
    assert (ran.exit_code, ran.stdout) == (0, "only ann reads this\nFileNotFoundError\n"), ran


async def test_a_file_the_caller_may_not_read_is_refused_inside_the_program(fs: AsyncVirtualFileSystem) -> None:
    await put(fs, "/work/closed.txt", "secret\n")
    await put(fs, "/work/open.txt", "plain\n")
    assert (await fs.set_posture("/work/closed.txt", "list", authority=SYSTEM)).success
    code = """
try:
    open("closed.txt").read()
except PermissionError as error:
    print("refused", error.filename)
print(open("open.txt").read())
"""
    ran = await _python(fs, "-c", code)
    assert (ran.exit_code, ran.stdout) == (0, "refused closed.txt\nplain\n\n")
    assert [(error.kind, str(error.path)) for error in ran.errors] == [
        (ErrorKind.permission_denied, "/work/closed.txt")
    ]


# ---------------------------------------------------------------------------
# A stored SQLite database
# ---------------------------------------------------------------------------

DATABASE: Final = "/work/t.db"
READS: Final = "import sqlite3; print([a for a, in sqlite3.connect('t.db', timeout=0).execute('select a from t')])"
"""Each value of column ``a``, by a plain ``connect`` that asks for the lock once and does not wait five seconds."""
READS_UNCHANGING: Final = READS.replace("'t.db', timeout=0", "'file:t.db?immutable=1', uri=True")
READS_BY_PANDAS: Final = """
import sqlite3, pandas
print(pandas.read_sql("select a from t", sqlite3.connect("t.db"))["a"].tolist())
"""


def _opened(pragmas: Iterable[str] = PRAGMAS) -> str:
    """The lines that open the stored database as ``db`` and run *pragmas* on it first, as the page has them."""
    return "\n".join(["import sqlite3", "db = sqlite3.connect('t.db')", *(f"db.execute({p!r})" for p in pragmas), ""])


async def _refused_to_sql(fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch, pragmas: Iterable[str]) -> bytes:
    """ann's ``to_sql`` after *pragmas*, refused since carol saves the row 100 in front of it; the bytes she saved."""
    await put(fs, DATABASE, database_of("create table t(a)", "insert into t values (1)"))
    code = "import pandas; pandas.DataFrame({'a': [9]}).to_sql('t', db, if_exists='append', index=False)"
    async with saved_first(fs, DATABASE, monkeypatch) as theirs:
        lost = await _python(fs, "-c", _opened(pragmas) + code)
    assert (lost.exit_code, "disk I/O error" in lost.stderr) == (1, True), lost
    assert (ErrorKind.conflict, DATABASE) in [(error.kind, str(error.path)) for error in lost.errors]
    assert await body_of(fs, DATABASE) == theirs
    return theirs


async def test_a_refused_to_sql_leaves_no_journal_to_undo_the_other_callers_save(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guards the advice of the page: with the pragmas first, a later read finds the other caller's row."""
    await _refused_to_sql(fs, monkeypatch, PRAGMAS)
    assert await _names(fs, "/work") == {"t.db"}
    assert await _printed(fs, "-c", READS_BY_PANDAS) == "[1, 100]\n"


async def test_without_the_pragmas_read_sql_erases_another_callers_save(
    fs: AsyncVirtualFileSystem, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Holds a harm that stands today, and no promise: when it goes red, the page's warning of it can go too."""
    theirs = await _refused_to_sql(fs, monkeypatch, ())
    assert await _names(fs, "/work") == {"t.db", "t.db-journal"}
    assert await _printed(fs, "-c", READS_UNCHANGING) == "[1, 100]\n"
    assert await body_of(fs, DATABASE) == theirs
    assert await _printed(fs, "-c", READS_BY_PANDAS) == "[1]\n"
    assert await body_of(fs, DATABASE) != theirs


async def test_a_script_that_quits_in_a_large_transaction_leaves_the_database_whole(
    fs: AsyncVirtualFileSystem,
) -> None:
    """Guards the second pragma of the page: ``os._exit`` closes no file, and half of the change was then saved."""
    rows = "with recursive n(i) as (select 1 union all select i + 1 from n where i < 60000) "
    filled = database_of("create table t(a)", f"{rows} insert into t select i || hex(randomblob(60)) from n")
    await put(fs, DATABASE, filled)
    ran = await _python(fs, "-c", _opened() + "db.execute('update t set a = a || 1'); import os; os._exit(0)")
    assert ran.exit_code == 0, ran
    assert await body_of(fs, DATABASE) == filled


@pytest.mark.programs("sqlite3")
async def test_a_script_stopped_in_a_transaction_leaves_a_lock_that_rmdir_takes_away(python_image: str) -> None:
    """Holds each sentence of the page on ``t.db.lock``; when wasiverse leaves none, this goes red and they can go."""
    fs = AsyncVirtualFileSystem(python_image=python_image, shell_budgets={"fuel": 2_000_000_000})
    await put(fs, DATABASE, database_of("create table t(a)", "insert into t values (1)"))
    stopped = await _python(fs, "-c", _opened() + "db.execute('insert into t values (9)')\nwhile True: pass")
    assert (stopped.exit_code, stopped.errors[0].data) == (137, {"budget": "fuel", "limit": 2_000_000_000}), stopped
    assert await _names(fs, "/work") == {"t.db", "t.db.lock"}
    locked = await _python(fs, "-c", READS)
    assert (locked.exit_code, "database is locked" in locked.stderr) == (1, True), locked
    assert await _printed(fs, "-c", READS_UNCHANGING) == "[1]\n"
    heedless = await fs.cli("cd /work; sqlite3 t.db 'insert into t values (2)'; ls", authority=ANN)
    assert (heedless.exit_code, heedless.stdout) == (0, "t.db\nt.db.lock\n"), heedless
    assert (await fs.cli("rmdir /work/t.db.lock", authority=ANN)).exit_code == 0
    assert await _printed(fs, "-c", READS) == "[1, 2]\n"
    assert await _names(fs, "/work") == {"t.db"}
    await fs.close()


async def test_a_database_in_a_folder_the_caller_may_only_read_is_read_as_unchanging(
    fs: AsyncVirtualFileSystem,
) -> None:
    before = database_of("create table t(a)", "insert into t values (1)")
    await put(fs, DATABASE, before)
    await granted(fs, work="read", bin="read")
    plain = await _python(fs, "-c", READS)
    assert (plain.exit_code, "database is locked" in plain.stderr) == (1, True), plain
    assert {(error.kind, str(error.path)) for error in plain.errors} == {
        (ErrorKind.permission_denied, f"{DATABASE}.lock")
    }
    assert await _printed(fs, "-c", READS_UNCHANGING) == "[1]\n"
    assert (await body_of(fs, DATABASE), await _names(fs, "/work")) == (before, {"t.db"})


# ---------------------------------------------------------------------------
# One run and the next
# ---------------------------------------------------------------------------

LEAVES: Final = """
import builtins, json, random, sys
import numpy as np
found = [hasattr(builtins, "left"), "left" in sys.modules, hasattr(json, "left")]
builtins.left = json.left = sys.modules["left"] = "a secret of the run before"
print(json.dumps([found, random.random(), np.random.rand(), np.random.default_rng().random()]))
"""


async def test_nothing_survives_from_one_run_to_the_next(fs: AsyncVirtualFileSystem) -> None:
    """Guards a fork that hands one caller's memory, or the numbers it drew, to another."""
    await put(fs, "/work/a")
    runs = [json.loads(await _printed(fs, "-c", LEAVES, authority=who)) for who in (ANN, CAROL)]
    assert [found for found, *_ in runs] == [[False] * 3] * 2
    first, second = (draws for _, *draws in runs)
    assert not set(first) & set(second)


# ---------------------------------------------------------------------------
# The ends of a run
# ---------------------------------------------------------------------------


async def test_a_python_run_ends_at_its_fuel_and_at_its_memory(python_image: str) -> None:
    budgets = {"fuel": 200_000_000, "program_memory_bytes": 300 << 20}
    fs = AsyncVirtualFileSystem(python_image=python_image, shell_budgets=budgets)
    spins = await _python(fs, "-c", "print('hi', flush=True)\nwhile True: pass", cwd="/")
    assert (spins.exit_code, spins.stdout, spins.errors[0].data) == (
        137,
        "hi\n",
        {"budget": "fuel", "limit": 200_000_000},
    )
    fills = await _python(fs, "-c", "held = bytearray(100 << 20)", cwd="/")
    assert (fills.exit_code, "MemoryError" in fills.stderr, fills.errors) == (1, True, [])
    await fs.close()


async def test_a_traceback_names_no_host_path(fs: AsyncVirtualFileSystem, python_image: str) -> None:
    await put(fs, "/work/s.py", "import pandas\npandas.read_csv('gone.csv')\n")
    ran = await _python(fs, "s.py")
    assert (ran.exit_code, ran.success, ran.stdout) == (1, True, "")
    assert 'File "s.py", line 2, in <module>' in ran.stderr
    assert "FileNotFoundError" in ran.stderr
    named = [line.split('"')[1] for line in ran.stderr.splitlines() if line.strip().startswith('File "')]
    assert named.pop(0) == "s.py"
    assert named and all(path.startswith("/usr/local/lib/") for path in named)
    assert python_image.rpartition("/")[0] not in str(ran)


# ---------------------------------------------------------------------------
# What a start costs
# ---------------------------------------------------------------------------

STARTS: Final = {
    "s.py": "print(1)",
    "pd.py": "import pandas",
    "one.py": "import helpers",
    "two.py": "import helpers, other",
    "none.py": "try: import nope\nexcept ImportError: pass",
    "helpers.py": "X = 1",
    "other.py": "Y = 1",
}


async def test_a_python_start_makes_the_verb_calls_of_the_table(fs: AsyncVirtualFileSystem) -> None:
    """Guards a start that asks the store more: each of these is a policy step and a row of the call log."""
    for name, body in STARTS.items():
        await put(fs, f"/work/{name}", body)
    await put(fs, "/s.py", "print(1)")
    asked = await _verbs(fs)
    counts: dict[str, int] = {}
    for words, cwd in (
        (["-c", "print(1)"], "/work"),
        *(([name], "/work") for name in ("s.py", "pd.py", "one.py", "two.py", "none.py")),
        (["-c", "print(1)"], "/"),
        (["/s.py"], "/"),
    ):
        asked.clear()
        await _printed(fs, *words, cwd=cwd)
        counts[f"{words[0]} in {cwd}"] = len(asked)
    assert counts == {
        "-c in /work": 1,
        "s.py in /work": 8,
        "pd.py in /work": 8,
        "one.py in /work": 14,
        "two.py in /work": 17,
        "none.py in /work": 12,
        "-c in /": 0,
        "/s.py in /": 7,
    }
