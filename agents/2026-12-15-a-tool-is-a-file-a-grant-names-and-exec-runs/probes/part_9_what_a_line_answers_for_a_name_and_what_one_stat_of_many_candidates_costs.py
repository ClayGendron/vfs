"""What a line on `dev` answers for a command word it does not know, and what one `stat` of many paths costs.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_9_what_a_line_answers_for_a_name_and_what_one_stat_of_many_candidates_costs.py

Written for part 9. Nothing on `dev` searches `PATH`, so the probe shows the answers a search will replace
and the cost of the one call a search is planned to make.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
LINES = (
    "echo $PATH",
    "./s.sh; echo status=$?",
    "/work/s.sh one; echo status=$?",
    "s.sh; echo status=$?",
    "PATH=/work:$PATH s.sh; echo status=$?",
    "type s.sh; echo status=$?",
    "type -a grep; type -t grep; type -P grep; echo status=$?",
    "command -v s.sh; echo status=$?",
    "command -v grep; command -V grep",
    "which grep s.sh; echo status=$?",
    "hash; echo status=$?",
    "hash s.sh; echo status=$?",
    "hash -t grep; echo status=$?",
    "hash -r; echo status=$?",
    "bash s.sh; echo status=$?",
    "sh s.sh; echo status=$?",
    "bash -c 'echo hi'; echo status=$?",
    "python3 s.py; echo status=$?",
    "curl x; echo status=$?",
    "export A=1; B=2; A=3 C=4 env | grep -c '^[ABC]='",
    "cat < /dev/stdin",
    "printf 'a\\n' | { ./s.sh; cat; }",
)
CANDIDATES = ["/.vfs/bin/s.sh", "/usr/bin/s.sh", "/bin/s.sh", "/work/s.sh", "/work", "/work/plain.sh", "/secret/s.sh"]
COLUMNS = frozenset({"path", "kind", "executable", "can_read"})


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    for directory in ("/work", "/secret"):
        await fs.mkdir(directory, authority=SYSTEM)
    await fs.write(path="/work/s.sh", content="echo ran $0 $1\n", executable=True, authority=SYSTEM)
    await fs.write(path="/work/plain.sh", content="echo plain\n", authority=SYSTEM)
    await fs.write(path="/secret/s.sh", content="echo secret\n", executable=True, authority=SYSTEM)
    await fs.set_posture("/", "read_write", authority=SYSTEM)
    await fs.set_posture("/secret", "none", authority=SYSTEM)
    for path in ("/work/s.sh", "/work/plain.sh", "/secret/s.sh"):
        assert (await fs.stat(path, authority=SYSTEM)).rows, path

    print("a line, run in /work:")
    for line in LINES:
        run = await fs.cli(line, cwd="/work", stdin=b"from the call\n", authority=ANN)
        kinds = [error.kind.value for error in run.errors]
        print(f"  {line!r}\n      status {run.exit_code}, out {run.stdout!r}, err {run.stderr[:110]!r}, {kinds}")

    print("\none stat of seven candidates, as a named caller:")
    engine = fs.mounts()[0].storage.engine.sync_engine
    seen: list[str] = []

    def note(conn, cursor, statement, parameters, context, executemany):  # noqa: ANN001, ANN202
        seen.append(statement.split()[0])

    event.listen(engine, "before_cursor_execute", note)
    try:
        answer = await fs.stat(paths=CANDIDATES, columns=COLUMNS, authority=ANN)
        print(f"  success {answer.success}; statements {len(seen)} ({' '.join(seen)})")
        for count in (3, 51, 501):
            seen.clear()
            paths = [f"/d{index}/s.sh" for index in range(count - 1)] + ["/work/s.sh"]
            found = await fs.stat(paths=paths, columns=COLUMNS, authority=ANN)
            print(f"  {count} candidates, one found: {len(found.rows)} row, statements {len(seen)} ({' '.join(seen)})")
    finally:
        event.remove(engine, "before_cursor_execute", note)
    for row in answer.rows:
        print(f"  row {row.path}: kind={row.kind} executable={row.executable} can_read={row.can_read}")
    for error in answer.errors:
        print(f"  error {error.kind.value} at {error.path}")


asyncio.run(main())
