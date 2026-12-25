"""What the draft shows once a default that names a constant is followed to it, and what stands on no line.

    uv run python <this file>

Each case edits a copy of src/vfs, which is both read and imported, and prints the lines removed and added.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DRAFT = HERE / "draft_public_surface.py"
METHODS = 'frozenset({"inbound", "outbound", "neighborhood", "meet"})'
EDITS = {
    "the constant behind log_lifetime": ("call_log.py", "LOG_LIFETIME: Final = timedelta(days=365)", "LOG_LIFETIME: Final = timedelta(days=30)"),
    "the constant behind session_lifetime": ("session_records.py", "SESSION_LIFETIME: Final = timedelta(days=365)", "SESSION_LIFETIME: Final = timedelta(days=30)"),
    "a value added to GrepOutputMode": ("ops.py", "GrepOutputMode = Literal[", 'GrepOutputMode = Literal["summary", '),
    "a fifth method of traverse": ("ops.py", METHODS, METHODS.replace('"meet"', '"meet", "cycle"')),
    "a field with a default added to ScopeChannel": ("pattern_matching/glob.py", "    arms_not: tuple[str, ...] = ()\n", "    arms_not: tuple[str, ...] = ()\n    deep: bool = True\n"),
    "the keys of a TypedDict made optional": ("permissions.py", "class PermissionsPayload(TypedDict):", "class PermissionsPayload(TypedDict, total=False):"),
    "a switch that takes a value": ("serve_options.py", '"--allow-open", action="store_true", default=False,', '"--allow-open", default=None,'),
}


def draw(source: Path, out: Path) -> tuple[list[str], str]:
    done = subprocess.run([sys.executable, str(DRAFT), "--source", str(source), "--out", str(out)],
                          capture_output=True, text=True, timeout=300, check=False,
                          env={**os.environ, "PYTHONPATH": str(source)})
    if done.returncode:
        return [f"REFUSED {done.stderr.strip().splitlines()[-1]}"], done.stdout
    return out.read_text().splitlines(), done.stdout


work = Path(tempfile.mkdtemp())
vfs = work / "src" / "vfs"
shutil.copytree(ROOT / "src" / "vfs", vfs, ignore=shutil.ignore_patterns("__pycache__"))
before, said = draw(work / "src", work / "before.txt")
print(*[line for line in said.splitlines() if "twice" in line or "bytes" in line], sep="\n")
print("defaults drawn from a source that is no plain value and no name of a private mark:")
sources = [m[1] for line in before if (m := re.search(r"^[\w.]+\(.* = ([A-Za-z_][\w.]*\(.*\)|[A-Za-z_][\w.]*)\)$", line))]
sources += [m[1] for line in before if (m := re.search(r"^[A-Za-z]\w*\.\w+: .* = ([A-Za-z_].*)$", line))]
print(*[f"    {text}" for text in sorted(set(sources) - {"None", "True", "False"})], sep="\n")
print("aliases that stay as written:", *[line for line in before if line.startswith(("GrantLevel", "Posture:", "Posture ="))])
for what, (file, old, new) in EDITS.items():
    path = vfs / file
    kept = path.read_text()
    assert kept.count(old) == 1, (file, old, kept.count(old))
    path.write_text(kept.replace(old, new))
    drawn = difflib.unified_diff(before, draw(work / "src", work / "after.txt")[0], lineterm="", n=0)
    lines = [line for line in drawn if line[0] in "+-" and line[:3] not in ("+++", "---")]
    path.write_text(kept)
    print(f"\n{what}: {sum(l[0] == '-' for l in lines)} removed, {sum(l[0] == '+' for l in lines)} added")
    print(*[f"    {line[:190]}" for line in lines], sep="\n")
shutil.rmtree(work)
