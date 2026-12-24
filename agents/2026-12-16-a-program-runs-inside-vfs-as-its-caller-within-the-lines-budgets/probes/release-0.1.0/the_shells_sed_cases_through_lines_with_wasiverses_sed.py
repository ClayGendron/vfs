"""Every case of the shell's corpus that types `sed`, run as a vfs line, with the shell's `sed` and with wasiverse's.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 120 uv run --no-sync python <this file>

Each line is judged as the corpus judges the shell: standard output and status exactly, standard error exactly where
the case says so and as empty or not otherwise, against the shell's answer (`<case>.shell.json` where one stands,
bash's record otherwise). It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
from pathlib import Path

from sed_moved_to_wasiverse_in_this_process import ANN, RUNS, SYSTEM, file_system, without_the_shells_sed

from vfs import AsyncVirtualFileSystem

SHELL = Path(__file__).resolve().parents[4] / "tests/shell"
WORD = re.compile(r"(^|[\s|;&(`$])sed(\s|$)")


def body(raw: bytes) -> dict:
    try:
        return {"content": raw.decode()}
    except UnicodeDecodeError:
        return {"data": raw}


def stream(record: dict, name: str) -> str:
    return record[name] if name in record else base64.b64decode(record.get(f"{name}_base64", "")).decode()


async def ran(fs: AsyncVirtualFileSystem, script: Path) -> tuple[str, str, int]:
    source = script.read_text().rstrip("\n")
    for folder in ("/work", "/home/agent", "/tmp"):
        await fs.mkdir(folder, parents=True, authority=SYSTEM)
    if "# world: seed" in source:
        for path in sorted((SHELL / "world").rglob("*")):
            if path.is_file():
                target = f"/work/{path.relative_to(SHELL / 'world').as_posix()}"
                await fs.write(path=target, **body(path.read_bytes()), parents=True, authority=SYSTEM)
    await fs.grant("/", "ann", "read_write", authority=SYSTEM)
    run = await fs.cli(source, authority=ANN, cwd="/work")
    await fs.close()
    return run.stdout, run.stderr, run.exit_code


def judged(script: Path, got: tuple[str, str, int]) -> str:
    delta = script.with_suffix(".shell.json")
    record = json.loads((delta if delta.exists() else script.with_suffix(".json")).read_text())
    want = stream(record, "stdout"), stream(record, "stderr"), record["status"]
    why = [f"{n}: {w!r} -> {g!r}" for n, w, g in zip(("stdout", "status"), want[::2], got[::2], strict=True) if w != g]
    exact = "# stderr: exact" in script.read_text()
    if (got[1] != want[1]) if exact else (bool(got[1]) != bool(want[1])):
        why.append(f"stderr: {want[1][:160]!r} -> {got[1][:160]!r}")
    return "\n     ".join(why)


async def main() -> None:
    scripts = sorted(
        p for p in (SHELL / "cases").rglob("*.sh")
        if any(WORD.search(line) for line in p.read_text().splitlines() if not line.startswith("#"))
        and p.stem != "names-programs"
    )
    today, moved = {}, {}
    without_the_shells_sed(False)
    for script in scripts:
        today[script] = judged(script, await ran(AsyncVirtualFileSystem(), script))
    for script in scripts:
        moved[script] = judged(script, await ran(file_system(), script))
    print(f"cases that type sed, but for which/names-programs: {len(scripts)}")
    print(f"with the shell's sed, as a vfs line: {sum(not why for why in today.values())} as recorded")
    print(f"with wasiverse's sed, as a vfs line: {sum(not why for why in moved.values())} as recorded, {len(RUNS)} runs")
    for name, answers in (("shell's", today), ("wasiverse's", moved)):
        for script, why in answers.items():
            if why:
                print(f"-- {name}: {script.relative_to(SHELL / 'cases').with_suffix('').as_posix()}\n     {why}")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
