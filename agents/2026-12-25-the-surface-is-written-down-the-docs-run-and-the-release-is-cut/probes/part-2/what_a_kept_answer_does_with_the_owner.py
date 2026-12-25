"""What the codec of a kept answer does once a row holds `owner_id`, over a scratch copy of `src/vfs`.

    uv run python what_a_kept_answer_does_with_the_owner.py

`with_the_owner_served.py` names the edits. An answer kept by the checkout is read back by the copy, and
the rows of one answer are measured with the owner and without it. The copy is removed; nothing is stored.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "pyproject.toml").exists())

KEEP = """
import asyncio, sys
from pathlib import Path
from vfs.models.entry import Entry
from vfs.paths import Path as At
from vfs.storage.backends.database.replays import encode_answer
from vfs.storage.backends.database import DatabaseStorage

async def main():
    storage = DatabaseStorage(url="sqlite+aiosqlite:///" + sys.argv[1] + ".db")
    await storage.first_touch()
    answer = await storage.write(entries=[Entry(path=At(f"/f{n}.md"), content="x") for n in range(int(sys.argv[2]))])
    assert answer.success, answer
    Path(sys.argv[1]).write_bytes(encode_answer(answer))
    await storage.close()

asyncio.run(main())
"""

READ = """
import json, sys, zlib
from pathlib import Path
import vfs.storage.backends.database.replays as replays
from vfs.results import ANSWERS

old, new, rows = Path(sys.argv[1]).read_bytes(), Path(sys.argv[2]).read_bytes(), int(sys.argv[3])
print("- the format number the copy reads:", replays._FORMAT)
back = replays.decode_answer("write", [(0, old)])
row = back.rows[0]
print("- an answer kept before the field reads back:", back is not None, "with", len(back.rows), "rows")
print("- its first row's owner and whether the mask names it:", row.owner_id, "owner_id" in row.populated)
stripped = json.loads(zlib.decompress(new))
for one in stripped["result"]["rows"]:
    assert one.pop("owner_id", "absent") is None
packed = zlib.compress(json.dumps(stripped, separators=(",", ":")).encode(), 1)
print("- an answer of the copy with the key taken out reads back equal:",
      replays.decode_answer("write", [(0, packed)]) == replays.decode_answer("write", [(0, new)]))
with_it = zlib.decompress(new)
print("- bytes one null owner adds to a row, before compression:",
      with_it.count(b'"owner_id":null,') * len(b'"owner_id":null,') / rows)
replays._FORMAT = 5
print("- the same old answer under a moved number:", replays.decode_answer("write", [(0, old)]))
"""

NODE = "tests/storage/database/test_replays.py::test_the_codec_has_a_rule_for_every_field_an_answer_can_carry"


def edits() -> list[tuple[str, str, str]]:
    """The edits of `with_the_owner_served.py`, read from its text, since running the file runs its questions."""
    values: dict[str, object] = {"DATABASE": "storage/backends/database"}
    for node in ast.parse((HERE / "with_the_owner_served.py").read_text()).body:
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in ("ONE_SET", "EDITS"):
            exec(compile(ast.Module([node], []), "edits", "exec"), values)
    return [*values["EDITS"], *values["ONE_SET"]]


def run(code: str, *words: str, over: str | None = None) -> str:
    env = os.environ | {"PYTHONDONTWRITEBYTECODE": "1"} | ({"PYTHONPATH": over} if over else {})
    done = subprocess.run([sys.executable, "-c", code, *words], cwd=ROOT, env=env, check=False, timeout=300,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def main() -> None:
    with tempfile.TemporaryDirectory() as scratch:
        shutil.copytree(ROOT / "src/vfs", Path(scratch) / "vfs", ignore=shutil.ignore_patterns("__pycache__"))
        for name, old, new in edits():
            place = Path(scratch) / "vfs" / name
            text = place.read_text()
            assert text.count(old) == 1, (name, old)
            place.write_text(text.replace(old, new))
        before, after = f"{scratch}/before", f"{scratch}/after"
        run(KEEP, before, "300")
        run(KEEP, after, "300", over=scratch)
        print("# What a kept answer does with the owner, on a SQLite file\n")
        print("The answer is that of a `write` of 300 files.\n")
        print(run(READ, before, after, "300", over=scratch))
        env = os.environ | {"PYTHONPATH": scratch, "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-m", "pytest", "-n", "0", "-q", "-p", "no:cacheprovider", NODE],
                              cwd=ROOT, env=env, check=False, timeout=600, capture_output=True, text=True)
        print("The test of the codec's rules, over the copy:\n")
        for line in done.stdout.splitlines():
            if line.startswith("FAILED") or " failed" in line or " passed" in line:
                print("- " + line.split(" in ")[0].split(" - ")[0].strip("= "))


main()
