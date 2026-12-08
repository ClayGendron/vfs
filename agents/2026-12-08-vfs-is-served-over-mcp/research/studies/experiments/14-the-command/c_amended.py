"""Probe C: the amendments of the first review, run on the parser of probe A.

Questions, each answered by a section of c_amended.out:
1. With the help string of --tools changed, what does `vfs serve --help` print at COLUMNS=80,
   and is it the same with NO_COLOR=1 and FORCE_COLOR=1 both set as with neither?
2. Is --tools left out told from --tools cli (the parsed default is None)?
3. Is a served folder's database told by where it lies (a `.vfs` directory holding `lock`),
   with no database opened, for a path, a relative path, a symbolic link and a sqlite URL;
   and how many file-system calls does the check make?
Run: COLUMNS=80 uv run python c_amended.py > c_amended.out 2>&1
     and once more with NO_COLOR=1 FORCE_COLOR=1, on Python 3.13 and 3.14.
"""

import contextlib
import hashlib
import io
import os
import sqlite3
import sys
import tempfile
from unittest import mock

from sqlalchemy.engine import make_url


STATE_DIRECTORY = ".vfs"
LOCK_NAME = "lock"
_SOURCE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "a_parser.py")).read()
a_parser = type(sys)("a_parser")
exec(_SOURCE.split("\ndef run(")[0], a_parser.__dict__)

TOOLS_HELP = "over stdio, the tool list served (default: cli); http serves both"


def build():
    top = a_parser.build()
    serve = top._subparsers._group_actions[0].choices["serve"]
    for action in serve._actions:
        if action.dest == "tools":
            action.help = TOOLS_HELP
    return top


def help_text():
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        build().parse_args(["serve", "--help"])
    return out.getvalue()


def served_folder_of(value):
    """The served folder whose own database `value` names, or None."""
    if "://" in value:
        url = make_url(value)
        if url.get_backend_name() != "sqlite" or not url.database:
            return None
        value = url.database
    path = os.path.realpath(value)
    state = os.path.dirname(path)
    if os.path.basename(state) != STATE_DIRECTORY:
        return None
    if not os.path.isfile(os.path.join(state, LOCK_NAME)):
        return None
    return os.path.dirname(state)


print(f"python {sys.version.split()[0]}, COLUMNS={os.environ.get('COLUMNS')}, "
      f"NO_COLOR={os.environ.get('NO_COLOR')}, FORCE_COLOR={os.environ.get('FORCE_COLOR')}")

print("== 1. vfs serve --help")
text = help_text()
print(f"sha256 {hashlib.sha256(text.encode()).hexdigest()[:12]}, lines {len(text.splitlines())}, "
      f"widest {max(len(line) for line in text.splitlines())}, escape sequences {text.count(chr(27))}")
for line in text.splitlines():
    print(f"  | {line}")

print("== 2. --tools left out and given")
for argv in (["serve", "app:fs", "--transport", "http"], ["serve", "app:fs", "--transport", "http", "--tools", "cli"]):
    print(f"  {' '.join(argv)}: tools={build().parse_args(argv).tools!r}")

print("== 3. a served folder's database")
with tempfile.TemporaryDirectory() as root:
    folder = os.path.join(root, "handbook")
    state = os.path.join(folder, STATE_DIRECTORY)
    os.makedirs(state)
    open(os.path.join(state, LOCK_NAME), "w").close()
    db = os.path.join(state, "storage.db")
    sqlite3.connect(db).close()
    other = os.path.join(root, "files.db")
    sqlite3.connect(other).close()
    bare = os.path.join(root, "bare", STATE_DIRECTORY)
    os.makedirs(bare)
    sqlite3.connect(os.path.join(bare, "storage.db")).close()
    os.symlink(db, os.path.join(root, "link.db"))
    os.chdir(folder)
    cases = [
        ("the folder's database by its path", db),
        ("the same, relative, from the folder", ".vfs/storage.db"),
        ("a symbolic link to it", os.path.join(root, "link.db")),
        ("a sqlite URL to it", f"sqlite+aiosqlite:///{db}"),
        ("a relative sqlite URL", "sqlite+aiosqlite:///.vfs/storage.db"),
        ("another SQLite file", other),
        ("a .vfs directory with no lock", os.path.join(bare, "storage.db")),
        ("a postgres URL", "postgresql+asyncpg://u@h/db"),
    ]
    for name, value in cases:
        calls = {"n": 0}
        real_lstat, real_stat = os.lstat, os.stat

        def lstat(*a, **k):
            calls["n"] += 1
            return real_lstat(*a, **k)

        def stat(*a, **k):
            calls["n"] += 1
            return real_stat(*a, **k)

        with mock.patch("os.lstat", lstat), mock.patch("os.stat", stat), \
             mock.patch("sqlite3.connect", side_effect=AssertionError("opened")):
            found = served_folder_of(value)
        shown = None if found is None else os.path.relpath(found, root)
        print(f"  {name}: served folder {shown}, stat calls {calls['n']}")
