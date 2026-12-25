"""The GNU forms left, over one tree: GNU grep 3.11, the shell's library, and the served `grep -r`.

Each line runs three times: by `/usr/bin/grep` in a directory, by the library (the served program patched to
hand the line back), and as `dev` serves it. Lines are compared sorted, since the order of a walk is free.
Run from the repository root: `PYTHONPATH=. uv run python <this file>`.
"""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
from pathlib import Path as Disk
from typing import Any
from unittest.mock import patch

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.shell import programs, run_line

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
FILES = {"d/a.md": "ab x\nabb y\na z\nb\n", "d/b.txt": "ab in txt\n", "d/sub/c.md": "ab deep\n"}
LINES = [
    *("grep -nE 'ab{,1} ' d/a.md", r"grep -n 'ab\{,1\} ' d/a.md", "grep -nE 'ab{,} ' d/a.md"),
    *("grep -nE 'ab{,0}' d/a.md", "grep -nE 'ab{,40000}' d/a.md", "grep -nE 'ab{,256}x' d/a.md"),
    *("grep -nE 'ab{,x}' d/a.md", "grep -nE 'ab{,1' d/a.md", "grep -rnE 'ab{,1} ' d", "grep -rnE 'ab{,300} ' d"),
    *("grep ab --include='*.md' d/a.md d/b.txt", "grep ab --exclude='*.md' d/a.md d/b.txt"),
    *("grep ab --exclude=a.md d/a.md", "grep ab --exclude=d/a.md d/a.md", "grep ab --include='d/*' d/a.md"),
    *("grep ab --exclude=sub/c.md d/sub/c.md d/a.md", "grep ab --exclude='d/s*' d/sub/c.md d/a.md"),
    *("grep -r ab --exclude=d/a.md d", "grep -r ab --exclude=sub/c.md d", "grep -r ab --exclude=sub d"),
    *("grep -r ab --include=a.md --exclude='*.md' d", "grep -r ab --exclude='*.md' --include=a.md d"),
    *("grep -r ab --exclude=a.md --include='*.md' d", "grep -r ab --include '*.txt' d"),
    *("grep -rc ab --include='*.md' d", "grep -rL zz --include='*.md' d", "grep -r ab --include='*.md' d/a.md"),
    *("grep -r ab --include='*.md' d d/b.txt", "grep ab --include='*.md' nope.txt d/a.md"),
    *("grep ab --include='*.md' - < d/b.txt", "grep ab --include='*.md' d", "grep -r ab --exclude='[[:lower:]].md' d"),
    *(r"grep -r ab --exclude='\a.md' d", "grep -r ab --exclude='[^a].md' d", "grep -r ab --exclude='{a,c}.md' d"),
    *("grep -r ab d/a.md", "grep -r ab d/a.md d/b.txt", "grep -rH ab d/a.md", "grep -rc ab d/a.md"),
    *("grep -r ab d/a.md nope", "grep -rn -C1 abb d/a.md", "grep -r ab d/sub", "cat d/a.md | grep -r ab -"),
    *("grep -q ab d/a.md nope", "grep -q ab nope d/a.md", "grep -q zz d/a.md nope", "grep -rq ab d nope"),
    *("grep -rq ab nope d", "grep -q ab d d/a.md", "grep -q ab d/a.md d", "grep -Lq zz d/a.md nope"),
    *("grep -Lq ab d/a.md nope", "grep -sq zz nope d/a.md"),
]


def shown(out: str, err: str, status: int) -> str:
    said = " / ".join(sorted(out.splitlines())) or "-"
    wrong = err.replace("/usr/bin/grep: ", "grep: ").strip().split("\n")[0]
    return f"{status} `{said}`" + (f" stderr `{wrong}`" if wrong else "")


async def hand_back(caller: Any, asked: Any) -> None:
    return None


async def main() -> None:
    root = Disk(tempfile.mkdtemp())
    fs = AsyncVirtualFileSystem()
    for name, body in FILES.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(body)
        assert (await fs.write(path=f"/{name}", content=body, parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    env = {"LC_ALL": "C.UTF-8", "PATH": "/usr/bin:/bin"}
    print("# The four GNU forms today\n\nA verdict is `same` where output, error line and status are GNU's.\n")
    same = [0, 0]
    for line in LINES:
        real = subprocess.run(["bash", "-c", line], cwd=root, env=env, capture_output=True, text=True, timeout=60)
        gnu = shown(real.stdout, real.stderr.replace("bash: line 1: ", ""), real.returncode)
        with patch.dict(programs.PROGRAMS, {"grep": hand_back}):
            library = await run_line(fs, line, ADA, cwd="/")
        served = await run_line(fs, line, ADA, cwd="/")
        answers = [shown(one.stdout, one.stderr, one.exit_code) for one in (library, served)]
        print(f"- `{line}`\n  - GNU: {gnu}")
        for at, (who, answer) in enumerate(zip(("library", "as served"), answers, strict=True)):
            same[at] += answer == gnu
            print(f"  - {who}: {'same' if answer == gnu else answer}")
    print(f"\n{len(LINES)} lines; the library agrees on {same[0]}, the served line on {same[1]}.")
    await fs.close()


asyncio.run(main())
