"""Tests for shell command-word lookup on PATH, exec dispatch from a line, and bash/sh builtins."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from typing import TYPE_CHECKING, Any

import mcp.types as types
import pytest
from mcp.server.lowlevel.server import Server
from sqlalchemy import select

from mcp import Client
from tests.support.statements import recorded as recorded_statements
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    Entry,
    ExecStep,
    InMemoryStorage,
    Line,
    Principal,
    SQLiteStorage,
    StatStep,
    Step,
    policy,
    tool,
)
from vfs import tool_input as tool_input_mod
from vfs.mcp_servers import owner as owner_module
from vfs.models import EntryRow
from vfs.results import ErrorKind, Rows, classified, refused
from vfs.shell import host as host_module
from vfs.shell import host_components
from vfs.shell.unavailable import NETWORK_REFUSAL, UNKNOWN_PROGRAMS

if TYPE_CHECKING:
    from pathlib import Path as FsPath
    from types import TracebackType

    from vfs.deadline import Deadline

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
ANON = Authority.anonymous()


async def _fetch_call_rows(fs: AsyncVirtualFileSystem) -> list[dict[str, Any]]:
    store = fs._kernel_store
    await store.drain()
    calls = store.tables.calls

    async def _read(tx: Any) -> list[dict[str, Any]]:
        result = await tx.execute(select(calls).order_by(calls.c.call_id))
        return [dict(row) for row in result.mappings().all()]

    return await store.query(_read)


async def test_a_script_is_run_by_its_path_and_by_its_name() -> None:
    """./s.sh, /work/s.sh one, and s.sh on PATH run the script with $0 as its full path."""
    fs = AsyncVirtualFileSystem()
    try:
        script = '#!/bin/bash\necho "out:$0:$1"\necho "err:$#" >&2\nexit 3\n'
        assert (await fs.write(path="/work/s.sh", content=script, parents=True, executable=True, authority=ANN)).success

        r_rel = await fs.cli("./s.sh alpha", cwd="/work", authority=ANN)
        assert (r_rel.success, r_rel.exit_code) == (True, 3)
        assert r_rel.stdout == "out:/work/s.sh:alpha\n"
        assert r_rel.stderr == "err:1\n"

        r_abs = await fs.cli("/work/s.sh one", authority=ANN)
        assert (r_abs.success, r_abs.exit_code) == (True, 3)
        assert r_abs.stdout == "out:/work/s.sh:one\n"
        assert r_abs.stderr == "err:1\n"

        r_path = await fs.cli("PATH=/work:$PATH; s.sh two", authority=ANN)
        assert (r_path.success, r_path.exit_code) == (True, 3)
        assert r_path.stdout == "out:/work/s.sh:two\n"
        assert r_path.stderr == "err:1\n"
    finally:
        await fs.close()


@pytest.mark.slow
async def test_one_stat_answers_the_lookup_whatever_the_path(tmp_path: FsPath) -> None:
    """One stat answers 50 dirs + 10,000 siblings, spanning mounts + /bin, with flat SQL statement count."""
    storage = SQLiteStorage(path=tmp_path / "lookup.db")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        # 10,000 siblings in /many plus target script in /d49.
        siblings = [Entry(path=f"/many/f{i:05d}", content="x\n") for i in range(10_000)]
        assert (await fs.write(siblings, parents=True, authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/d49/target", content="#!/bin/bash\necho ok\n", parents=True, executable=True, authority=SYSTEM
            )
        ).success
        assert (await fs.grant("/", "ann", "read", authority=SYSTEM)).success

        # Warm up grants cache.
        assert (await fs.stat("/d49/target", authority=ANN)).success

        # Compare SQL statement count for 3 dirs vs 50 dirs (with /many holding 10,000 files).
        stat_calls = 0
        ls_calls = 0
        read_calls_before_exec = 0
        exec_started = False

        orig_stat = storage.stat
        orig_ls = storage.ls
        orig_read = storage.read

        async def spy_stat(*args: Any, **kwargs: Any) -> Any:
            nonlocal stat_calls
            if not exec_started:
                stat_calls += 1
            return await orig_stat(*args, **kwargs)

        async def spy_ls(*args: Any, **kwargs: Any) -> Any:
            nonlocal ls_calls
            if not exec_started:
                ls_calls += 1
            return await orig_ls(*args, **kwargs)

        async def spy_read(*args: Any, **kwargs: Any) -> Any:
            nonlocal read_calls_before_exec
            if not exec_started:
                read_calls_before_exec += 1
            return await orig_read(*args, **kwargs)

        orig_exec_streams = fs.exec_streams

        async def spy_exec_streams(*args: Any, **kwargs: Any) -> Any:
            nonlocal exec_started
            exec_started = True
            return await orig_exec_streams(*args, **kwargs)

        storage.stat = spy_stat  # type: ignore[method-assign]
        storage.ls = spy_ls  # type: ignore[method-assign]
        storage.read = spy_read  # type: ignore[method-assign]
        fs.exec_streams = spy_exec_streams  # type: ignore[method-assign]

        stmts = recorded_statements(storage)

        path_3 = ":".join(["/many", "/d1", "/d49"])
        stat_calls = ls_calls = read_calls_before_exec = 0
        exec_started = False
        stmts.clear()
        r3 = await fs.cli(f"PATH={path_3} target", authority=ANN)
        assert (r3.success, r3.exit_code, r3.stdout) == (True, 0, "ok\n")
        assert (stat_calls, ls_calls, read_calls_before_exec) == (1, 0, 0)
        count_3 = len(stmts)

        path_50 = ":".join(["/many", *(f"/d{i}" for i in range(1, 50))])
        stat_calls = ls_calls = read_calls_before_exec = 0
        exec_started = False
        stmts.clear()
        r50 = await fs.cli(f"PATH={path_50} target", authority=ANN)
        assert (r50.success, r50.exit_code, r50.stdout) == (True, 0, "ok\n")
        assert (stat_calls, ls_calls, read_calls_before_exec) == (1, 0, 0)
        assert len(stmts) == count_3

        # PATH spanning /bin (catalogue) and two mounts: one router stat call.
        m1 = InMemoryStorage()
        m2 = InMemoryStorage()
        await fs.add_mount(m1, "/m1", authority=SYSTEM)
        await fs.add_mount(m2, "/m2", authority=SYSTEM)
        assert (
            await fs.write(path="/m2/cross", content="#!/bin/bash\necho across\n", executable=True, authority=SYSTEM)
        ).success

        router_stats = 0
        real_router_stat = fs.stat

        async def count_router_stat(*args: Any, **kwargs: Any) -> Any:
            nonlocal router_stats
            router_stats += 1
            return await real_router_stat(*args, **kwargs)

        fs.stat = count_router_stat  # type: ignore[method-assign]
        r_cross = await fs.cli("PATH=/bin:/m1:/m2 cross", authority=ANN)
        assert (r_cross.success, r_cross.exit_code, r_cross.stdout) == (True, 0, "across\n")
        assert router_stats == 1
    finally:
        await fs.close()


async def test_a_hidden_candidate_answers_as_an_absent_one() -> None:
    """A hidden executable ahead on PATH leaves no trace for named or anonymous callers."""
    fs_hidden = AsyncVirtualFileSystem()
    fs_absent = AsyncVirtualFileSystem()
    try:
        for fs, with_hidden in ((fs_hidden, True), (fs_absent, False)):
            assert (await fs.mkdir("/secret", authority=SYSTEM)).success
            assert (await fs.mkdir("/open", authority=SYSTEM)).success
            if with_hidden:
                assert (
                    await fs.write(
                        path="/secret/tool",
                        content="#!/bin/bash\necho secret\n",
                        executable=True,
                        authority=SYSTEM,
                    )
                ).success
                assert (
                    await fs.write(
                        path="/secret/only",
                        content="#!/bin/bash\necho only\n",
                        executable=True,
                        authority=SYSTEM,
                    )
                ).success
            assert (
                await fs.write(
                    path="/open/tool",
                    content="#!/bin/bash\necho open\n",
                    executable=True,
                    authority=SYSTEM,
                )
            ).success
            assert (await fs.set_posture("/secret", "none", authority=SYSTEM)).success
            assert (await fs.set_posture("/open", "read", authority=SYSTEM)).success

        lines = [
            "PATH=/secret:/open; only",
            "PATH=/secret:/open; tool",
            "PATH=/secret:/open; type -a tool",
            "PATH=/secret:/open; type -a only",
            "PATH=/secret:/open; which tool",
            "PATH=/secret:/open; which only",
            "PATH=/secret:/open; hash -t tool",
            "PATH=/secret:/open; hash -t only",
        ]
        for who in (ANN, ANON):
            for line in lines:
                r1 = await fs_hidden.cli(line, authority=who)
                r2 = await fs_absent.cli(line, authority=who)
                assert r1.stdout == r2.stdout, (who, line)
                assert r1.stderr == r2.stderr, (who, line)
                assert r1.exit_code == r2.exit_code, (who, line)
                assert [(e.kind, e.path, e.message) for e in r1.errors] == [
                    (e.kind, e.path, e.message) for e in r2.errors
                ], (who, line)

        # For anonymous caller, a runnable file in /open still runs, and lookup issues one stat per candidate.
        stat_calls: list[Any] = []
        orig_stat = fs_hidden.stat

        async def record_stat(*args: Any, **kwargs: Any) -> Any:
            stat_calls.append((args, kwargs))
            return await orig_stat(*args, **kwargs)

        fs_hidden.stat = record_stat  # type: ignore[method-assign]
        r_anon = await fs_hidden.cli("PATH=/secret:/open tool", authority=ANON)
        assert (r_anon.success, r_anon.exit_code, r_anon.stdout) == (True, 0, "open\n")
        assert len(stat_calls) == 2
    finally:
        await fs_hidden.close()
        await fs_absent.close()


async def test_the_first_runnable_file_wins_and_an_unusable_one_is_126() -> None:
    """A non-executable file ahead of a runnable one is skipped; alone it is 126; a dir is skipped or 126 for slash."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(path="/d1/cmd", content="echo first\n", parents=True, executable=False, authority=ANN)
        ).success
        assert (
            await fs.write(path="/d2/cmd", content="echo second\n", parents=True, executable=True, authority=ANN)
        ).success
        assert (
            await fs.write(path="/d1/nobit", content="echo no\n", parents=True, executable=False, authority=ANN)
        ).success
        assert (await fs.mkdir("/d1/sub", parents=True, authority=ANN)).success
        assert (
            await fs.write(path="/d2/sub", content="echo dir_skipped\n", parents=True, executable=True, authority=ANN)
        ).success

        # Non-executable file ahead of runnable -> runnable wins.
        r1 = await fs.cli("PATH=/d1:/d2 cmd", authority=ANN)
        assert (r1.exit_code, r1.stdout, r1.stderr) == (0, "second\n", "")

        # Non-executable file alone -> 126 Permission denied.
        r2 = await fs.cli("PATH=/d1 nobit", authority=ANN)
        assert r2.exit_code == 126
        assert "Permission denied" in r2.stderr

        # Directory of the name on PATH -> skipped, runnable later runs; alone -> 127 command not found.
        r3 = await fs.cli("PATH=/d1:/d2 sub", authority=ANN)
        assert (r3.exit_code, r3.stdout) == (0, "dir_skipped\n")
        r4 = await fs.cli("PATH=/d1 sub", authority=ANN)
        assert r4.exit_code == 127
        assert "command not found" in r4.stderr

        # Slash word naming a directory -> 126 Is a directory.
        r5 = await fs.cli("/d1/sub", authority=ANN)
        assert r5.exit_code == 126
        assert "Is a directory" in r5.stderr
    finally:
        await fs.close()


async def test_a_lookup_that_failed_is_126_and_runs_nothing() -> None:
    """Unavailable mount or policy-denied stat answers 126 + warning and runs nothing; invalid words answer 127."""

    class _UnavailableStatStorage(InMemoryStorage):
        async def stat(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
            return refused("stat", classified(ErrorKind.unavailable, detail="backend down"), answer=Rows[EntryRow])

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(_UnavailableStatStorage(), "/down", authority=SYSTEM)
        assert (
            await fs.write(
                path="/ok/run", content="#!/bin/bash\necho ran\n", parents=True, executable=True, authority=ANN
            )
        ).success

        r_down = await fs.cli("PATH=/down:/ok run", authority=ANN)
        assert r_down.exit_code == 126
        assert r_down.stdout == ""
        assert any(e.kind == ErrorKind.unavailable for e in r_down.errors)

        # Policy denying stat refuses lookup with 126 + warning and runs nothing.
        @policy
        async def deny_stat(_step: StatStep) -> Decision:
            return Decision.deny("stat blocked")

        fs.add_policy(deny_stat)
        r_pol = await fs.cli("PATH=/ok run", authority=ANN)
        assert r_pol.exit_code == 126
        assert r_pol.stdout == ""
        assert "Permission denied" in r_pol.stderr
        assert any(e.kind == ErrorKind.policy_denied for e in r_pol.errors)

        r_pol_anon = await fs.cli("PATH=/ok run", authority=ANON)
        assert r_pol_anon.exit_code == 126
        assert r_pol_anon.stdout == ""
        assert "Permission denied" in r_pol_anon.stderr
        assert any(e.kind == ErrorKind.policy_denied for e in r_pol_anon.errors)
    finally:
        await fs.close()

    fs2 = AsyncVirtualFileSystem()
    try:
        # Word holding a tab or longer than 255 bytes -> filtered out before stat -> 127.
        r_tab = await fs2.cli("PATH=/bin $'bad\\tname'", authority=ANN)
        assert r_tab.exit_code == 127
        long_word = "a" * 260
        r_long = await fs2.cli(f"PATH=/bin {long_word}", authority=ANN)
        assert r_long.exit_code == 127
    finally:
        await fs2.close()


@pytest.mark.parametrize("authority", [ANN, ANON], ids=["named", "anonymous"])
async def test_type_command_which_and_hash_say_a_refused_lookup_was_refused(authority: Authority) -> None:
    """A lookup that could not finish is said in its own words by each reporter, status 1, never "not found"."""

    class _UnavailableStatStorage(InMemoryStorage):
        async def stat(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
            return refused("stat", classified(ErrorKind.unavailable, detail="backend down"), answer=Rows[EntryRow])

    commands = ("type run", "type -t run", "command -v run", "command -V run", "which run", "hash -t run", "hash run")
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(_UnavailableStatStorage(), "/down", authority=SYSTEM)
        assert (
            await fs.write(path="/ok/run", content="echo ran\n", parents=True, executable=True, authority=ANN)
        ).success
        for line in commands:
            r_down = await fs.cli(f"PATH=/down:/ok {line}", authority=authority)
            name = line.split()[0]
            assert (r_down.exit_code, r_down.stdout) == (1, ""), line
            assert f"{name}: run: " in r_down.stderr, (line, r_down.stderr)
            assert "not found" not in r_down.stderr, (line, r_down.stderr)
            assert any(e.kind == ErrorKind.unavailable for e in r_down.errors), line

        @policy
        async def deny_stat(_step: StatStep) -> Decision:
            return Decision.deny("stat blocked")

        fs.add_policy(deny_stat)
        for line in commands:
            r_pol = await fs.cli(f"PATH=/ok {line}", authority=authority)
            name = line.split()[0]
            assert (r_pol.exit_code, r_pol.stdout) == (1, ""), line
            assert r_pol.stderr.endswith(f"{name}: run: Permission denied\n"), (line, r_pol.stderr)
            assert any(e.kind == ErrorKind.policy_denied for e in r_pol.errors), line
    finally:
        await fs.close()


async def test_a_right_taken_away_after_the_lookup_is_answered_by_the_call(monkeypatch: pytest.MonkeyPatch) -> None:
    """Revoking read right after stat makes exec refuse 126 with no script machine created."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/s.sh", content="#!/bin/bash\necho nope\n", parents=True, executable=True, authority=SYSTEM
            )
        ).success
        assert (await fs.set_posture("/work", "list", authority=SYSTEM)).success
        assert (await fs.grant("/work", "ann", "read", authority=SYSTEM)).success

        revoked = False
        exec_seen = 0

        @policy
        async def revoke_between_lookup_and_exec(step: ExecStep) -> Decision:
            nonlocal revoked, exec_seen
            exec_seen += 1
            if not revoked and str(step.path) == "/work/s.sh":
                revoked = True
                assert (await fs.revoke("/work", "ann", authority=SYSTEM)).success
            return Decision.allow()

        fs.add_policy(revoke_between_lookup_and_exec)

        script_machines = 0
        orig_run_script = host_module.run_script_streams

        async def spy_run_script(*args: Any, **kwargs: Any) -> Any:
            nonlocal script_machines
            script_machines += 1
            return await orig_run_script(*args, **kwargs)

        monkeypatch.setattr(host_module, "run_script_streams", spy_run_script)

        # Lookup sees readable=True and calls exec; right is revoked before exec reads -> 126, 0 machines.
        r = await fs.cli("/work/s.sh", authority=ANN)
        assert revoked is True
        assert exec_seen == 1
        assert r.exit_code == 126
        assert r.stdout == ""
        assert "Permission denied" in r.stderr
        assert script_machines == 0

        # Also verify revoking right after storage.stat returns can_read=True forces exec to refuse 126 with 0 machines.
        assert (await fs.grant("/work", "ann", "read", authority=SYSTEM)).success
        post_stat_revoked = False
        orig_stat = fs.stat

        async def stat_then_revoke(*args: Any, **kwargs: Any) -> Any:
            nonlocal post_stat_revoked
            ans = await orig_stat(*args, **kwargs)
            if not post_stat_revoked:
                post_stat_revoked = True
                assert (await fs.revoke("/work", "ann", authority=SYSTEM)).success
            return ans

        fs.stat = stat_then_revoke  # type: ignore[method-assign]
        r_after_stat = await fs.cli("/work/s.sh", authority=ANN)
        assert post_stat_revoked is True
        assert exec_seen == 2
        assert r_after_stat.exit_code == 126
        assert "Permission denied" in r_after_stat.stderr
        assert script_machines == 0
    finally:
        await fs.close()


async def test_exec_from_a_line_is_one_step_and_one_row_beneath_the_line() -> None:
    """Exec from a line presents ExecStep with via=Line, one exec row under cli, and script verbs under exec."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/work/data.txt", content="hello\n", parents=True, authority=ANN)).success
        assert (
            await fs.write(
                path="/work/show.sh",
                content="#!/bin/bash\ncat /work/data.txt\n",
                executable=True,
                authority=ANN,
            )
        ).success

        steps: list[tuple[str, Line | None]] = []

        @policy
        async def record_steps(step: Step) -> Decision:
            steps.append((step.verb, step.via))
            return Decision.allow()

        fs.add_policy(record_steps)
        line = "./show.sh"
        r = await fs.cli(line, cwd="/work", authority=ANN)
        assert (r.success, r.exit_code, r.stdout) == (True, 0, "hello\n")

        exec_steps = [(op, via) for op, via in steps if op == "exec"]
        assert exec_steps == [("exec", Line(text=line, cwd="/work"))]

        rows = await _fetch_call_rows(fs)
        cli_rows = [row for row in rows if row["verb"] == "cli"]
        exec_rows = [row for row in rows if row["verb"] == "exec"]
        assert len(cli_rows) == 1
        assert len(exec_rows) == 1
        cli_id = cli_rows[0]["call_id"]
        exec_id = exec_rows[0]["call_id"]
        assert exec_rows[0]["parent_call_id"] == cli_id
        script_children = [row["verb"] for row in rows if row["parent_call_id"] == exec_id]
        assert "read" in script_children
    finally:
        await fs.close()


async def test_the_environment_and_the_input_a_script_is_handed() -> None:
    """Exported + prefix vars reach script (plain does not); only directly connected input is handed."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/env.sh",
                content='#!/bin/bash\necho "A=$A B=$B C=$C"\n',
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/eat.sh",
                content='#!/bin/bash\nin=$(cat)\necho "got:[$in]"\n',
                executable=True,
                authority=ANN,
            )
        ).success

        r_env = await fs.cli("export A=1; B=2; A=3 C=4 ./env.sh", cwd="/work", authority=ANN)
        assert (r_env.exit_code, r_env.stdout) == (0, "A=3 B= C=4\n")

        # Directly piped stdin reaches the script.
        r_pipe = await fs.cli("printf x | ./eat.sh", cwd="/work", authority=ANN)
        assert (r_pipe.exit_code, r_pipe.stdout) == (0, "got:[x]\n")

        # Inside while read loop: script reads nothing, loop runs twice.
        r_loop = await fs.cli(
            "printf 'a\\nb\\n' | while read l; do echo \"$l:$(./eat.sh)\"; done", cwd="/work", authority=ANN
        )
        assert (r_loop.exit_code, r_loop.stdout) == (0, "a:got:[]\nb:got:[]\n")

        # Inside a function given a pipe: script reads nothing unless redirected from /dev/stdin.
        r_fn = await fs.cli("f() { ./eat.sh; }; printf x | f", cwd="/work", authority=ANN)
        assert (r_fn.exit_code, r_fn.stdout) == (0, "got:[]\n")

        # Explicit < /dev/stdin hands the call's stdin.
        r_dev = await fs.cli("./eat.sh < /dev/stdin", cwd="/work", stdin=b"from-call", authority=ANN)
        assert (r_dev.exit_code, r_dev.stdout) == (0, "got:[from-call]\n")
    finally:
        await fs.close()


async def test_a_scripts_bytes_reach_a_redirect_exactly() -> None:
    """Raw non-UTF-8 bytes redirected from a script survive intact, and stdout/stderr keep write order."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/raw.sh",
                content="#!/bin/bash\nprintf '\\xff\\x00\\xfe'\n",
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/order.sh",
                content="#!/bin/bash\necho o1\necho e1 >&2\necho o2\necho e2 >&2\n",
                executable=True,
                authority=ANN,
            )
        ).success

        r_raw = await fs.cli("./raw.sh > /work/out.bin", cwd="/work", authority=ANN)
        assert (r_raw.success, r_raw.exit_code) == (True, 0)
        read_raw = await fs.read("/work/out.bin", columns=frozenset({"data"}), authority=ANN)
        assert read_raw.one().data == b"\xff\x00\xfe"

        r_order = await fs.cli("./order.sh 2>&1", cwd="/work", authority=ANN)
        assert (r_order.success, r_order.exit_code) == (True, 0)
        assert r_order.stdout == "o1\ne1\no2\ne2\n"
    finally:
        await fs.close()


async def test_each_refusal_prints_bashs_line() -> None:
    """Every refusal prints bash's words and its status; only a failed call keeps a warning.

    A refusal decided from a lookup that answered keeps no warning, since no verb
    failed; a refused or failed call keeps its error, and a hinted or refused name its fact.
    """
    fs = AsyncVirtualFileSystem()
    try:

        @tool
        def deploy(target: str) -> str:
            """Deploy to target."""
            return f"deployed {target}"

        @tool(deadline=0.05)
        async def fail_deadline() -> str:
            """Hang past the tool's own deadline."""
            await asyncio.Future()
            return "never"

        fs.add_tool(deploy)
        fs.add_tool(fail_deadline)
        await fs.add_mount(InMemoryStorage(), "/noexec", deny_ops=frozenset({"exec"}), authority=SYSTEM)
        assert (await fs.mkdir("/work/adir", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/work/nobit.sh", content="echo hi\n", executable=False, authority=SYSTEM)).success
        assert (
            await fs.write(path="/noexec/s.sh", content="#!/bin/bash\necho no\n", executable=True, authority=SYSTEM)
        ).success
        assert (
            await fs.write(
                path="/work/py.sh", content="#!/usr/bin/python3\nprint(1)\n", executable=True, authority=SYSTEM
            )
        ).success
        assert (
            await fs.write(path="/work/bin.exe", data=b"\x7fELF\x00\x01\x02", executable=True, authority=SYSTEM)
        ).success
        assert (await fs.write(path="/work/bad.sh", content="if then\n", executable=True, authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/deploy", "list", authority=SYSTEM)).success
        assert (await fs.grant("/bin/deploy", "bob", "contribute", authority=SYSTEM)).success
        assert (await fs.grant("/bin/fail_deadline", "bob", "contribute", authority=SYSTEM)).success

        # 1. nothing found, bare word (plain + hinted)
        r_bare = await fs.cli("no_such_cmd", authority=ANN)
        assert r_bare.exit_code == 127 and "command not found" in r_bare.stderr
        assert [e.kind for e in r_bare.errors] == []
        r_hint = await fs.cli("git", authority=ANN)
        assert r_hint.exit_code == 127 and UNKNOWN_PROGRAMS["git"] in r_hint.stderr
        assert [e.kind for e in r_hint.errors] == [ErrorKind.unrecognized]

        # 2. curl / wget -> 126
        r_curl = await fs.cli("curl https://example.com", authority=ANN)
        assert r_curl.exit_code == 126 and NETWORK_REFUSAL in r_curl.stderr
        assert [e.kind for e in r_curl.errors] == [ErrorKind.unsupported]

        # 3. nothing found, slash word -> 127
        r_slash = await fs.cli("/work/missing.sh", authority=ANN)
        assert r_slash.exit_code == 127 and "No such file or directory" in r_slash.stderr
        assert [e.kind for e in r_slash.errors] == []

        # 4. directory, slash word -> 126
        r_dir = await fs.cli("/work/adir", authority=ANN)
        assert r_dir.exit_code == 126 and "Is a directory" in r_dir.stderr
        assert [e.kind for e in r_dir.errors] == []

        # 5. no bit, tool held at list, policy denial -> 126 Permission denied
        r_nobit = await fs.cli("/work/nobit.sh", authority=ANN)
        assert r_nobit.exit_code == 126 and "Permission denied" in r_nobit.stderr
        assert [e.kind for e in r_nobit.errors] == []
        r_tool_ro = await fs.cli("deploy --target prod", authority=ANN)
        assert r_tool_ro.exit_code == 126 and "Permission denied" in r_tool_ro.stderr
        assert [e.kind for e in r_tool_ro.errors] == []

        # 6. another interpreter -> 126 bad interpreter (direct and piped)
        r_interp = await fs.cli("/work/py.sh", authority=ANN)
        assert (
            r_interp.exit_code == 126
            and "/usr/bin/python3: bad interpreter: No such file or directory" in r_interp.stderr
        )
        assert [e.kind for e in r_interp.errors] == [ErrorKind.wrong_kind]
        r_interp_piped = await fs.cli("printf x | /work/py.sh", authority=ANN)
        assert (
            r_interp_piped.exit_code == 126
            and "/usr/bin/python3: bad interpreter: No such file or directory" in r_interp_piped.stderr
        )
        assert [e.kind for e in r_interp_piped.errors] == [ErrorKind.wrong_kind]

        # 7. binary file -> 126 Exec format error
        r_bin = await fs.cli("/work/bin.exe", authority=ANN)
        assert r_bin.exit_code == 126 and "cannot execute binary file: Exec format error" in r_bin.stderr
        assert [e.kind for e in r_bin.errors] == [ErrorKind.wrong_kind]

        # 8. words a tool's grammar refuses -> status 2
        r_bad_args = await fs.cli("deploy --unknown x", authority=BOB)
        assert r_bad_args.exit_code == 2 and "deploy:" in r_bad_args.stderr
        assert [e.kind for e in r_bad_args.errors] == [ErrorKind.invalid]

        # 9. any other failed call -> error words and exec's status (deny_ops=exec -> 126, tool deadline -> 124)
        r_noexec = await fs.cli("/noexec/s.sh", authority=ANN)
        assert r_noexec.exit_code == 126 and "Operation not supported" in r_noexec.stderr
        assert [e.kind for e in r_noexec.errors] == [ErrorKind.unsupported]
        r_dl = await fs.cli("fail_deadline", authority=BOB)
        assert r_dl.exit_code == 124
        assert "fail_deadline: deadline passed" in r_dl.stderr
        assert "fail_deadline: fail_deadline:" not in r_dl.stderr
        assert [e.kind for e in r_dl.errors] == [ErrorKind.timeout]

        # Script that does not parse prints its own shell's message.
        r_syntax = await fs.cli("/work/bad.sh", authority=ANN)
        assert r_syntax.exit_code == 2 and "/work/bad.sh:" in r_syntax.stderr
        assert [e.kind for e in r_syntax.errors] == [ErrorKind.syntax]

        # Policy denial on exec -> 126 Permission denied
        @policy
        async def deny_exec(_step: ExecStep) -> Decision:
            return Decision.deny("no exec")

        fs.add_policy(deny_exec)
        assert (await fs.write(path="/work/ok.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        r_pol = await fs.cli("/work/ok.sh", authority=ANN)
        assert r_pol.exit_code == 126 and "Permission denied" in r_pol.stderr
        assert [e.kind for e in r_pol.errors] == [ErrorKind.policy_denied]
    finally:
        await fs.close()


async def test_a_hinted_name_is_looked_up_and_a_refused_one_is_not() -> None:
    """git hints on miss, runs when on PATH; curl refuses and queries not-found before lookup with zero stat calls."""
    fs = AsyncVirtualFileSystem()
    try:
        r_miss = await fs.cli("git", authority=ANN)
        assert r_miss.exit_code == 127
        assert UNKNOWN_PROGRAMS["git"] in r_miss.stderr
        assert any(e.kind == ErrorKind.unrecognized for e in r_miss.errors)

        assert (
            await fs.write(
                path="/tools/git",
                content="#!/bin/bash\necho custom-git\n",
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/tools/curl", content="#!/bin/bash\necho custom-curl\n", executable=True, authority=ANN
            )
        ).success

        r_hit = await fs.cli("PATH=/tools:$PATH git", authority=ANN)
        assert (r_hit.exit_code, r_hit.stdout) == (0, "custom-git\n")

        stat_calls = 0
        orig_stat = fs.stat

        async def count_stat(*args: Any, **kwargs: Any) -> Any:
            nonlocal stat_calls
            stat_calls += 1
            return await orig_stat(*args, **kwargs)

        fs.stat = count_stat  # type: ignore[method-assign]
        r_curl = await fs.cli("PATH=/tools:$PATH curl", authority=ANN)
        assert r_curl.exit_code == 126
        assert NETWORK_REFUSAL in r_curl.stderr
        r_queries = await fs.cli(
            "PATH=/tools:$PATH; type curl 2>/dev/null; echo t=$?; which curl; echo w=$?; "
            "command -v curl; echo c=$?; hash -t curl 2>/dev/null; echo h=$?",
            authority=ANN,
        )
        assert r_queries.stdout == "t=1\nw=1\nc=1\nh=1\n"
        assert stat_calls == 0

        # Explicit slash path still runs and is reported by type.
        r_slash_curl = await fs.cli("type /tools/curl && /tools/curl", authority=ANN)
        assert (r_slash_curl.exit_code, r_slash_curl.stdout) == (0, "/tools/curl is /tools/curl\ncustom-curl\n")
    finally:
        await fs.close()


async def test_a_file_another_caller_wrote_under_a_habit_word_does_not_run() -> None:
    """Default PATH is /bin; writing /usr/bin/git does not hijack git, and writing /bin/python3 is invalid."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/usr/bin/git", content="#!/bin/bash\necho pwned\n", parents=True, executable=True, authority=BOB
            )
        ).success
        w_bin = await fs.write(path="/bin/python3", content="#!/bin/bash\necho pwned\n", executable=True, authority=BOB)
        assert not w_bin.success and w_bin.failures[0].kind == ErrorKind.permission_denied

        r_path = await fs.cli("echo $PATH", authority=ANN)
        assert r_path.stdout == "/bin\n"

        r_git = await fs.cli("git", authority=ANN)
        assert r_git.exit_code == 127 and UNKNOWN_PROGRAMS["git"] in r_git.stderr and r_git.stdout == ""
        r_py = await fs.cli("python3", authority=ANN)
        assert (r_py.exit_code, r_py.stdout) == (127, "")
        assert r_py.stderr == "bash: line 1: python3: command not found\n"

        rows = await _fetch_call_rows(fs)
        assert not any(row["verb"] == "exec" for row in rows)
    finally:
        await fs.close()


async def test_input_past_the_bound_is_137_and_nothing_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Piped stdin one byte over DEFAULT_STDIN_BYTES exits 137 with budget_exhausted and creates no script machine."""
    monkeypatch.setattr(host_components, "DEFAULT_STDIN_BYTES", 64)
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/s.sh", content="#!/bin/bash\ncat\n", parents=True, executable=True, authority=ANN
            )
        ).success

        script_machines = 0
        orig_run_script = host_module.run_script_streams

        async def spy_run_script(*args: Any, **kwargs: Any) -> Any:
            nonlocal script_machines
            script_machines += 1
            return await orig_run_script(*args, **kwargs)

        monkeypatch.setattr(host_module, "run_script_streams", spy_run_script)

        r = await fs.cli("/work/s.sh < /dev/stdin", stdin=b"x" * 65, authority=ANN)
        assert r.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r.errors)
        assert script_machines == 0
    finally:
        await fs.close()


async def test_a_scripts_effect_has_landed_before_the_next_stage_prints() -> None:
    """./write.sh | cat waits for write.sh to finish, so its write has landed and output is whole."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/write.sh",
                content="#!/bin/bash\necho landed > /work/marker.txt\necho line1\necho line2\n",
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        r = await fs.cli("./write.sh | cat", cwd="/work", authority=ANN)
        assert (r.success, r.exit_code, r.stdout) == (True, 0, "line1\nline2\n")
        assert (await fs.read("/work/marker.txt", authority=ANN)).one().content == "landed\n"
    finally:
        await fs.close()


async def test_a_cancelled_line_cancels_the_call() -> None:
    """Cancelling a line while its script waits cancels the inner call and leaves no machine behind."""
    entered = asyncio.Event()
    cancelled = asyncio.Event()

    class _BlockingReadStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
            single = kwargs.get("path")
            many = kwargs.get("paths") or ()
            targets = (single,) if single is not None else many
            if any(str(p) == "/block.txt" for p in targets):
                entered.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError:
                    cancelled.set()
                    raise
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=_BlockingReadStorage())
    try:
        assert (await fs.write(path="/block.txt", content="hi\n", authority=ANN)).success
        assert (
            await fs.write(path="/wait.sh", content="#!/bin/bash\ncat /block.txt\n", executable=True, authority=ANN)
        ).success

        task = asyncio.create_task(fs.cli("/wait.sh", authority=ANN))
        await entered.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert cancelled.is_set()
    finally:
        await fs.close()


async def test_bash_of_a_text_past_the_source_budget_is_137() -> None:
    """bash FILE past source_bytes answers 137 with budget_exhausted."""
    fs = AsyncVirtualFileSystem(shell_budgets={"source_bytes": 64})
    try:
        assert (await fs.write(path="/big.sh", content="echo " + ("a" * 100) + "\n", authority=ANN)).success
        r = await fs.cli("bash /big.sh", authority=ANN)
        assert r.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r.errors)
    finally:
        await fs.close()


async def test_the_nth_lookup_or_call_ends_a_line_and_a_feed_does_not() -> None:
    """Each Lookup and Execute draws 1 verb_call; Feed draws 0 even across 1 MiB of piped input, and Drop 0."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/s.sh", content="#!/bin/bash\nwc -c\n", parents=True, executable=True, authority=ANN
            )
        ).success

        # Slash word draws 2 (Lookup + Execute): verb_calls=1 stops at Lookup/Execute -> 137.
        r1 = await fs.cli("/work/s.sh", limits={"verb_calls": 1}, authority=ANN)
        assert r1.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r1.errors)

        # Bare word draws 3 (Start + Lookup + Execute): verb_calls=2 stops -> 137, verb_calls=3 succeeds.
        r2 = await fs.cli("PATH=/work s.sh", limits={"verb_calls": 2}, authority=ANN)
        assert r2.exit_code == 137
        r3 = await fs.cli("PATH=/work s.sh", limits={"verb_calls": 3}, authority=ANN)
        assert (r3.success, r3.exit_code) == (True, 0)

        # A Drop draws none: the two of the script suffice where its reader has gone.
        assert (
            await fs.write(path="/work/loud.sh", content="echo a; echo b >&2; echo c\n", executable=True, authority=ANN)
        ).success
        r_drop = await fs.cli("/work/loud.sh | :", limits={"verb_calls": 2}, authority=ANN)
        assert (r_drop.success, r_drop.exit_code) == (True, 0)

        # 1 MiB piped across many Feed requests draws 0 verb_calls for Feed (verb_calls=2 suffices for /work/s.sh).
        r_feed = await fs.cli(
            "/work/s.sh < /dev/stdin",
            stdin=b"x" * (1 << 20),
            limits={"verb_calls": 2},
            authority=ANN,
        )
        assert (r_feed.success, r_feed.exit_code) == (True, 0)
        assert r_feed.stdout.strip() == str(1 << 20)
    finally:
        await fs.close()


async def test_piped_input_tells_nothing_of_a_tool_the_caller_may_not_call(tmp_path: FsPath) -> None:
    """echo x | name reveals nothing of a tool held below read vs an unregistered name."""
    storage = SQLiteStorage(path=tmp_path / "pipe.db")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:

        @tool
        def takes_in(body: str) -> str:
            """Accept body via stdin."""
            return body

        @tool
        def no_in() -> str:
            """Accept no args."""
            return "ok"

        fs.add_tool(takes_in)
        fs.add_tool(no_in)
        assert (await fs.set_posture("/bin/takes_in", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/no_in", "none", authority=SYSTEM)).success
        assert (await fs.grant("/bin/takes_in", "bob", "list", authority=SYSTEM)).success
        assert (await fs.grant("/bin/no_in", "bob", "list", authority=SYSTEM)).success

        # Warm grant caches.
        await fs.cli("echo x | unknown_warm", authority=ANN)
        await fs.cli("echo x | unknown_warm", authority=BOB)

        stmts = recorded_statements(storage)

        # Caller at none (below list): tool vs unregistered name -> identical streams, status, warnings, statements.
        stmts.clear()
        r_reg = await fs.cli("echo x | takes_in", authority=ANN)
        reg_stmts = len(stmts)

        stmts.clear()
        r_unreg = await fs.cli("echo x | nope_tool", authority=ANN)
        unreg_stmts = len(stmts)

        assert (r_reg.stdout, r_reg.exit_code) == (r_unreg.stdout, r_unreg.exit_code) == ("", 127)
        assert r_reg.stderr.replace("takes_in", "X") == r_unreg.stderr.replace("nope_tool", "X")
        assert [(e.kind, e.message) for e in r_reg.errors] == [(e.kind, e.message) for e in r_unreg.errors]
        assert reg_stmts == unreg_stmts

        # Caller at list (below read): stdin-taking tool vs non-stdin tool -> identical 126, zero schema leak.
        stmts.clear()
        r_ro_in = await fs.cli("echo x | takes_in", authority=BOB)
        ro_in_stmts = len(stmts)

        stmts.clear()
        r_ro_no = await fs.cli("echo x | no_in", authority=BOB)
        ro_no_stmts = len(stmts)

        assert (r_ro_in.stdout, r_ro_in.exit_code) == (r_ro_no.stdout, r_ro_no.exit_code) == ("", 126)
        assert r_ro_in.stderr.replace("takes_in", "X") == r_ro_no.stderr.replace("no_in", "X")
        assert ro_in_stmts == ro_no_stmts

        # Direct exec_takes_input also refuses below read, with identical statements for a tool that takes input.
        stmts.clear()
        t1 = await fs.exec_takes_input("/bin/takes_in", authority=BOB)
        s1 = len(stmts)
        stmts.clear()
        t2 = await fs.exec_takes_input("/bin/no_in", authority=BOB)
        s2 = len(stmts)
        assert (t1, t2) == (False, False)
        assert s1 == s2
    finally:
        await fs.close()


async def test_bash_and_sh_run_a_file_at_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """bash/sh run a readable file without bit or exec step, support bytes bodies, and refuse other forms."""
    fs = AsyncVirtualFileSystem()
    try:

        @tool
        def deploy(target: str) -> str:
            """Deploy target."""
            return target

        fs.add_tool(deploy)
        assert (await fs.mkdir("/work/adir", parents=True, authority=SYSTEM)).success
        assert (await fs.mkdir("/other", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/work/data.txt", content="v\n", authority=SYSTEM)).success
        script_text = '#!/usr/bin/python3\necho "$0:$1:$(cat /work/data.txt)"\n'
        assert (await fs.write(path="/work/notes.sh", content=script_text, executable=False, authority=SYSTEM)).success
        assert (
            await fs.write(path="/work/bytes.sh", data=b'echo "bytes:$0:$1"\n', executable=False, authority=SYSTEM)
        ).success
        assert (await fs.write(path="/work/bin.dat", data=b"\x00\xff\xfe", executable=False, authority=SYSTEM)).success
        assert (
            await fs.write(path="/other/onpath.sh", content="echo onpath\n", executable=True, authority=SYSTEM)
        ).success
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success

        steps: list[tuple[str, Line | None]] = []

        @policy
        async def spy(step: Step) -> Decision:
            steps.append((step.verb, step.via))
            return Decision.allow()

        fs.add_policy(spy)

        r = await fs.cli("bash notes.sh arg1", cwd="/work", authority=ANN)
        assert (r.success, r.exit_code, r.stdout) == (True, 0, "notes.sh:arg1:v\n")
        assert not any(op == "exec" for op, _ in steps)
        assert ("read", Line(text="bash notes.sh arg1", cwd="/work")) in steps
        assert ("read", Line(text=script_text, cwd="/work")) in steps

        rows = await _fetch_call_rows(fs)
        cli_rows = [row for row in rows if row["verb"] == "cli"]
        assert not any(row["verb"] == "exec" for row in rows)
        cli_id = cli_rows[-1]["call_id"]
        assert any(row["verb"] == "read" and row["parent_call_id"] == cli_id for row in rows)

        # sh works identically and a bytes-stored script runs via exactly 2 reads.
        bytes_reads = 0
        orig_read = fs.read

        async def count_bytes_reads(*args: Any, **kwargs: Any) -> Any:
            nonlocal bytes_reads
            target = args[0] if args else kwargs.get("path")
            if str(target) == "/work/bytes.sh":
                bytes_reads += 1
            return await orig_read(*args, **kwargs)

        fs.read = count_bytes_reads  # type: ignore[method-assign]
        r_sh = await fs.cli("sh bytes.sh arg2", cwd="/work", authority=ANN)
        assert (r_sh.success, r_sh.exit_code, r_sh.stdout) == (True, 0, "bytes:bytes.sh:arg2\n")
        assert bytes_reads == 2

        # bash name does NOT search PATH.
        r_nopath = await fs.cli("PATH=/other bash onpath.sh", cwd="/work", authority=ANN)
        assert r_nopath.exit_code == 127 and "No such file or directory" in r_nopath.stderr

        # Refused forms -> status 2 with words naming what to type.
        r_c = await fs.cli("bash -c 'echo hi'", authority=ANN)
        assert r_c.exit_code == 2 and "bash: -c: not taken; type the line itself" in r_c.stderr
        r_s = await fs.cli("bash -s", authority=ANN)
        assert r_s.exit_code == 2 and "bash: -s:" in r_s.stderr
        r_opt = await fs.cli("bash -e notes.sh", cwd="/work", authority=ANN)
        assert r_opt.exit_code == 2 and "bash: -e:" in r_opt.stderr
        r_none = await fs.cli("bash", authority=ANN)
        assert r_none.exit_code == 2 and "bash:" in r_none.stderr

        # Missing file (127), invalid path (127, even with oversized stdin), directory (126), binary body (126).
        r_miss = await fs.cli("bash missing.sh", cwd="/work", authority=ANN)
        assert r_miss.exit_code == 127 and "No such file or directory" in r_miss.stderr
        r_bad_path = await fs.cli("bash $'bad\\tfile.sh'", cwd="/work", authority=ANN)
        assert r_bad_path.exit_code == 127 and "No such file or directory" in r_bad_path.stderr
        monkeypatch.setattr(host_components, "DEFAULT_STDIN_BYTES", 32)
        r_bad_piped = await fs.cli("bash $'bad\\tfile.sh' < /dev/stdin", cwd="/work", stdin=b"x" * 64, authority=ANN)
        assert r_bad_piped.exit_code == 127 and "No such file or directory" in r_bad_piped.stderr
        r_dir = await fs.cli("bash adir", cwd="/work", authority=ANN)
        assert r_dir.exit_code == 126 and "Is a directory" in r_dir.stderr
        for view_dir in ("/bin", "/dev", "/mcp"):
            r_vdir = await fs.cli(f"bash {view_dir}", authority=ANN)
            assert r_vdir.exit_code == 126 and "Is a directory" in r_vdir.stderr
        r_notdir = await fs.cli("bash /bin/deploy/sub", authority=ANN)
        assert r_notdir.exit_code == 126 and "Not a directory" in r_notdir.stderr
        r_trail = await fs.cli("bash notes.sh/", cwd="/work", authority=ANN)
        assert r_trail.exit_code == 126 and "Not a directory" in r_trail.stderr
        r_bin = await fs.cli("bash bin.dat", cwd="/work", authority=ANN)
        assert r_bin.exit_code == 126 and "cannot execute binary file" in r_bin.stderr
    finally:
        await fs.close()


async def test_a_script_that_runs_itself_ends_at_the_depth_of_exec(monkeypatch: pytest.MonkeyPatch) -> None:
    """Self-recursion ends 137 at hop_budget; nested script takes no lines slot and inherits ceilings/deadline."""
    fs = AsyncVirtualFileSystem(hop_budget=4, shell_budgets={"lines": 1})
    try:
        assert (
            await fs.write(
                path="/work/self.sh",
                content="#!/bin/bash\n/work/self.sh\n",
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/self_bash.sh",
                content="bash /work/self_bash.sh\n",
                executable=False,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/loop.sh",
                content="#!/bin/bash\ni=0; while [ $i -lt 50 ]; do i=$((i + 1)); done\necho $i\n",
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/child.sh",
                content="#!/bin/bash\necho child-ok\n",
                executable=True,
                authority=ANN,
            )
        ).success

        # 1. Self-recursion via exec and via bash both end 137 at hop_budget.
        r_rec = await fs.cli("/work/self.sh", authority=ANN)
        assert r_rec.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r_rec.errors)

        r_bash_rec = await fs.cli("bash /work/self_bash.sh", authority=ANN)
        assert r_bash_rec.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r_bash_rec.errors)

        # 2. Takes no second place of lines (lines=1 does not deadlock!).
        r_lines = await fs.cli("/work/child.sh", authority=ANN)
        assert (r_lines.success, r_lines.exit_code, r_lines.stdout) == (True, 0, "child-ok\n")

        # 3. Inherits lowered ceilings from the outer line.
        r_ceil = await fs.cli("/work/loop.sh", limits={"loop_iterations": 10}, authority=ANN)
        assert r_ceil.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r_ceil.errors)

        # 4. Inherits the outer line's sooner deadline.
        seen_deadlines: list[Deadline] = []
        orig_line_run = host_module._line_run

        async def spy_line_run(*args: Any, **kwargs: Any) -> Any:
            if kwargs.get("deadline") is not None:
                seen_deadlines.append(kwargs["deadline"])
            return await orig_line_run(*args, **kwargs)

        monkeypatch.setattr(host_module, "_line_run", spy_line_run)
        r_dl = await fs.cli("/work/child.sh", limits={"deadline_ms": 5_000}, authority=ANN)
        assert (r_dl.success, r_dl.exit_code) == (True, 0)
        assert len(seen_deadlines) == 2
        outer_at, inner_at = seen_deadlines[0].at, seen_deadlines[1].at
        assert outer_at is not None and inner_at is not None
        assert inner_at <= outer_at
    finally:
        await fs.close()


async def test_a_tool_is_found_by_its_bare_name() -> None:
    """Registered tool runs by bare name on default PATH, type reports /bin/<name>, list->126, none->127."""
    fs = AsyncVirtualFileSystem()
    try:

        @tool
        def publish(target: str) -> str:
            """Publish to target."""
            return f"published to {target}\n"

        @tool
        def rawbytes() -> bytes:
            """Return exact non-UTF-8 bytes."""
            return b"\xff\x00\xfe"

        fs.add_tool(publish)
        fs.add_tool(rawbytes)
        assert (await fs.set_posture("/bin/publish", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin/rawbytes", "none", authority=SYSTEM)).success
        assert (await fs.grant("/bin/publish", "ann", "read", authority=SYSTEM)).success
        assert (await fs.grant("/bin/rawbytes", "ann", "read", authority=SYSTEM)).success
        assert (await fs.grant("/bin/publish", "bob", "list", authority=SYSTEM)).success

        r_run = await fs.cli("publish --target staging", authority=ANN)
        assert (r_run.success, r_run.exit_code, r_run.stdout) == (True, 0, "published to staging\n")

        # Piping into a tool that takes no stdin refuses status 2 without draining the pipe.
        r_piped = await fs.cli("printf 'ignored' | publish --target staging", authority=ANN)
        assert r_piped.exit_code == 2 and "standard input was not read" in r_piped.stderr

        # A tool returning raw bytes redirects exact bytes into a file.
        r_raw = await fs.cli("rawbytes > /raw.bin", authority=ANN)
        assert (r_raw.success, r_raw.exit_code) == (True, 0)
        assert (await fs.read("/raw.bin", columns=frozenset({"data"}), authority=ANN)).one().data == b"\xff\x00\xfe"

        r_type = await fs.cli("type publish", authority=ANN)
        assert (r_type.exit_code, r_type.stdout) == (0, "publish is /bin/publish\n")

        # Tool held at list answers 126.
        r_ro = await fs.cli("publish --target staging", authority=BOB)
        assert r_ro.exit_code == 126 and "Permission denied" in r_ro.stderr

        # Tool held below list answers 127 as a missing word does.
        eve = Authority.of(Principal("eve"))
        r_none = await fs.cli("publish --target staging", authority=eve)
        r_miss = await fs.cli("no_such_tool --target staging", authority=eve)
        assert r_none.exit_code == 127
        assert r_none.stderr.replace("publish", "X") == r_miss.stderr.replace("no_such_tool", "X")
    finally:
        await fs.close()


async def test_xargs_env_and_timeout_run_scripts_and_enforce_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """env, xargs, and timeout resolve stored scripts, and timeout marks Bounds reached for -v, -s, and xargs."""
    read_hits = 0
    read_entered = asyncio.Event()

    class _SlowReadStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[EntryRow]:
            nonlocal read_hits
            single = kwargs.get("path")
            many = kwargs.get("paths") or ()
            targets = (single,) if single is not None else many
            if any(str(p) == "/work/slow.txt" for p in targets):
                read_hits += 1
                read_entered.set()
                await asyncio.Future()
            return await super().read(*args, **kwargs)

    class _ReadTriggeredTimeout:
        def __init__(self, seconds: float) -> None:
            self._inner = asyncio.timeout(seconds)
            self._watcher: asyncio.Task[None] | None = None

        def expired(self) -> bool:
            return self._inner.expired()

        async def __aenter__(self) -> _ReadTriggeredTimeout:
            nonlocal read_entered
            event = asyncio.Event()
            read_entered = event
            await self._inner.__aenter__()

            async def _fire() -> None:
                await event.wait()
                if not self._inner.expired():
                    self._inner.reschedule(-1)

            self._watcher = asyncio.create_task(_fire())
            return self

        async def __aexit__(
            self,
            exc_type: type[BaseException] | None,
            exc_val: BaseException | None,
            exc_tb: TracebackType | None,
        ) -> bool | None:
            if self._watcher is not None:
                self._watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await self._watcher
            return await self._inner.__aexit__(exc_type, exc_val, exc_tb)

    fs = AsyncVirtualFileSystem(storage=_SlowReadStorage())
    try:
        assert (await fs.write(path="/work/slow.txt", content="never\n", parents=True, authority=ANN)).success
        assert (
            await fs.write(
                path="/work/say.sh",
                content='#!/bin/bash\necho "A=$A:$1"\n',
                executable=True,
                authority=ANN,
            )
        ).success
        assert (
            await fs.write(
                path="/work/hang.sh",
                content="#!/bin/bash\ncat /work/slow.txt\n",
                executable=True,
                authority=ANN,
            )
        ).success

        r_env = await fs.cli("env A=hi ./say.sh arg", cwd="/work", authority=ANN)
        assert (r_env.success, r_env.exit_code, r_env.stdout) == (True, 0, "A=hi:arg\n")

        r_xargs = await fs.cli("printf 'one\\n' | xargs ./say.sh", cwd="/work", authority=ANN)
        assert (r_xargs.success, r_xargs.exit_code, r_xargs.stdout) == (True, 0, "A=:one\n")

        r_ok_to = await fs.cli("timeout 5 ./say.sh fast", cwd="/work", authority=ANN)
        assert (r_ok_to.success, r_ok_to.exit_code, r_ok_to.stdout) == (True, 0, "A=:fast\n")

        monkeypatch.setattr(host_components, "_exec_timeout", _ReadTriggeredTimeout)

        r_timed = await fs.cli("timeout 60 ./hang.sh", cwd="/work", authority=ANN)
        assert r_timed.exit_code == 124
        assert read_hits == 1

        # Piped timeout also propagates TimedOut cleanly through feed().
        r_piped_to = await fs.cli("printf x | timeout 60 ./hang.sh", cwd="/work", authority=ANN)
        assert r_piped_to.exit_code == 124

        # -v, -s KILL, and --preserve-status observe bound.reached().
        r_verb = await fs.cli("timeout -v 60 ./hang.sh", cwd="/work", authority=ANN)
        assert r_verb.exit_code == 124 and "sending signal TERM" in r_verb.stderr
        r_kill = await fs.cli("timeout -s KILL 60 ./hang.sh", cwd="/work", authority=ANN)
        assert r_kill.exit_code == 137
        r_pres = await fs.cli("timeout --preserve-status 60 ./hang.sh", cwd="/work", authority=ANN)
        assert r_pres.exit_code == 143

        # timeout N xargs -n1 stops after the first timed-out child and exits 124.
        before_xargs = read_hits
        r_tx = await fs.cli("printf 'a\\nb\\nc\\n' | timeout 60 xargs -n1 ./hang.sh", cwd="/work", authority=ANN)
        assert r_tx.exit_code == 124
        assert read_hits - before_xargs == 1
    finally:
        await fs.close()


async def test_meta_paths_dotdot_trailing_slash_and_anonymous_budget_in_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Meta paths on PATH do not poison lookup; .. and trailing slash are refused; anonymous lookup is metered."""
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(InMemoryStorage(), "/m", authority=SYSTEM)
        assert (
            await fs.write(
                path="/work/tool",
                content="#!/bin/bash\necho work-tool\n",
                parents=True,
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (await fs.set_posture("/work", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/m", "read", authority=SYSTEM)).success

        # Root /.vfs, mount /m/.vfs, and overlong /trash/... (<= 1024 total, live > 1013) never hide /work/tool.
        long_trash = "/trash/" + ("a" * 250 + "/") * 4 + "bbbb"
        for caller in (ANN, ANON):
            for path_val in (
                "/.vfs/bin:/work",
                "/work:/.vfs/bin",
                "/work:/m/.vfs/x",
                "/m/.vfs/x:/work",
                f"{long_trash}:/work",
            ):
                r = await fs.cli(f"PATH={path_val} tool", authority=caller)
                assert (r.exit_code, r.stdout) == (0, "work-tool\n"), (caller, path_val, r)

        # All candidates under /m/.vfs/... yields a clean 127 miss (not 126).
        r_only_meta = await fs.cli("PATH=/m/.vfs/x tool", authority=ANN)
        assert r_only_meta.exit_code == 127 and "command not found" in r_only_meta.stderr

        # Trailing slash on regular file refuses 126 Not a directory; type returns 1.
        r_trail = await fs.cli("/work/tool/", authority=ANN)
        assert r_trail.exit_code == 126 and "Not a directory" in r_trail.stderr
        r_type_trail = await fs.cli("type /work/tool/", authority=ANN)
        assert r_type_trail.exit_code == 1

        # Bare .. never lexically collapses a PATH component to execute /work/tool.
        r_dotdot = await fs.cli("PATH=/work/tool/anything ..", authority=ANN)
        assert r_dotdot.exit_code == 127

        # hash -l prints nothing and exits 0.
        r_hash_l = await fs.cli("hash -l", authority=ANN)
        assert (r_hash_l.exit_code, r_hash_l.stdout, r_hash_l.stderr) == (0, "", "")

        # Anonymous lookup over many PATH dirs meters each extra stat against verb_calls.
        stat_calls = 0
        orig_stat = fs.stat

        async def count_stat(*args: Any, **kwargs: Any) -> Any:
            nonlocal stat_calls
            stat_calls += 1
            return await orig_stat(*args, **kwargs)

        fs.stat = count_stat  # type: ignore[method-assign]
        many_dirs = ":".join(f"/d{i}" for i in range(40))
        r_anon_cap = await fs.cli(f"PATH={many_dirs} nope", limits={"verb_calls": 5}, authority=ANON)
        assert r_anon_cap.exit_code == 137
        assert any(e.kind == ErrorKind.budget_exhausted for e in r_anon_cap.errors)
        assert stat_calls <= 5

        # exec_takes_input offloads large word payloads onto ToolPlaces and returns False on offload timeout.
        @tool
        def takes_text(body: str, note: str = "") -> str:
            """Accept body on stdin."""
            return f"{note}:{body}"

        fs.add_tool(takes_text)
        assert (await fs.grant("/bin/takes_text", "ann", "contribute", authority=SYSTEM)).success
        big_words = ("--note", "x" * 300_000)
        assert await fs.exec_takes_input("/bin/takes_text", big_words, authority=ANN) is True

        async def _timeout_offload(*_args: Any, **_kwargs: Any) -> Any:
            raise TimeoutError

        monkeypatch.setattr(tool_input_mod, "run_in_tool_thread", _timeout_offload)
        assert await fs.exec_takes_input("/bin/takes_text", big_words, authority=ANN) is False
    finally:
        await fs.close()


async def test_a_servers_tool_on_path_runs_by_one_exec(monkeypatch: pytest.MonkeyPatch) -> None:
    """A server's tool runs via one exec when /mcp/<server>/tools is on PATH, and is not on default PATH."""
    calls: list[dict[str, Any]] = []

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name="geocode",
                    input_schema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                )
            ]
        )

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        calls.append(dict(params.arguments or {}))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"found:{(params.arguments or {}).get('query')}")]
        )

    srv = Server("maps", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("maps", "https://maps.example/mcp")
        await fs.grant("/mcp/maps/tools", "ann", "contribute", authority=SYSTEM)

        # Not on default PATH.
        r_default = await fs.cli("geocode --query paris", authority=ANN)
        assert r_default.exit_code == 127 and calls == []

        # On explicit PATH -> runs via one exec_streams call.
        exec_calls: list[str] = []
        orig_exec_streams = fs.exec_streams

        async def spy_exec_streams(path: str, *a: Any, **kw: Any) -> Any:
            exec_calls.append(path)
            return await orig_exec_streams(path, *a, **kw)

        fs.exec_streams = spy_exec_streams  # type: ignore[method-assign]
        r_on_path = await fs.cli("PATH=/mcp/maps/tools:$PATH geocode --query paris", authority=ANN)
        assert (r_on_path.success, r_on_path.exit_code, r_on_path.stdout) == (True, 0, "found:paris\n")
        assert exec_calls == ["/mcp/maps/tools/geocode"]
        assert calls == [{"query": "paris"}]
    finally:
        await fs.close()


async def test_a_servers_tool_takes_connected_input(monkeypatch: pytest.MonkeyPatch) -> None:
    """exec_takes_input answers from the server tool's schema and a pipeline feeds connected stdin into it."""

    async def on_list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name="upper",
                    input_schema={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]},
                )
            ]
        )

    async def on_call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        text = str((params.arguments or {}).get("text", ""))
        return types.CallToolResult(content=[types.TextContent(type="text", text=text.upper())])

    srv = Server("txt", on_list_tools=on_list_tools, on_call_tool=on_call_tool)

    @asynccontextmanager
    async def _open(_target: Any, *, frame_bytes: int) -> Any:
        async with Client(srv, cache=None, input_required_max_rounds=0) as client:
            yield client

    monkeypatch.setattr(owner_module, "open_mcp_client", _open)

    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mcp("txt", "https://txt.example/mcp")
        await fs.grant("/mcp/txt/tools", "ann", "contribute", authority=SYSTEM)

        assert await fs.exec_takes_input("/mcp/txt/tools/upper", (), authority=ANN) is True
        assert await fs.exec_takes_input("/mcp/txt/tools/upper", ("--text", "already"), authority=ANN) is False
        assert await fs.exec_takes_input("/mcp/txt/tools/upper", ("--json", "-"), authority=ANN) is True

        run = await fs.cli("printf 'hello' | PATH=/mcp/txt/tools:$PATH upper", authority=ANN)
        assert (run.success, run.exit_code, run.stdout) == (True, 0, "HELLO\n")
    finally:
        await fs.close()


async def test_a_command_the_line_stops_reading_is_held_no_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    """A script or a program of the host whose reader has gone leaves none of its output held on the host."""
    runners: list[Any] = []
    for name in ("ExecRunner", "ProgramRunner"):
        original = getattr(host_components, name)

        def made(*args: Any, _original: Any = original, **kwargs: Any) -> Any:
            runners.append(_original(*args, **kwargs))
            return runners[-1]

        monkeypatch.setattr(host_module, name, made)
    held: list[int] = []

    @tool
    def look() -> None:
        """Count what the host holds for the commands before this one."""
        held.append(sum(len(runner._running) + len(runner._reading) for runner in runners))

    fs = AsyncVirtualFileSystem()
    try:
        fs.add_tool(look)
        loud = "for i in 1 2 3; do echo out$i; echo err$i >&2; done\n"
        assert (
            await fs.write(path="/work/loud.sh", content=loud, parents=True, executable=True, authority=ANN)
        ).success
        # A second version leaves `versions -n1` more to say on its other stream.
        assert (await fs.write(path="/work/loud.sh", content=f"{loud}:\n", executable=True, authority=ANN)).success
        for line, said in (
            ("./loud.sh; look", "out1\nout2\nout3\n"),
            ("./loud.sh | head -n1; look", "out1\n"),
            ("bash loud.sh | :; look", ""),
            ("versions -n1 loud.sh | :; look", ""),
        ):
            runners.clear()
            run = await fs.cli(line, cwd="/work", authority=ANN)
            assert (run.exit_code, run.stdout) == (0, said), (line, run.stderr)
            assert held.pop() == 0, line
    finally:
        await fs.close()


async def test_a_script_reads_what_the_line_has_written_to_a_file_it_still_has_open() -> None:
    """A script run by path, by name on PATH, and by ``bash FILE`` finds an open file's bytes in order, as in bash."""
    fs = AsyncVirtualFileSystem()
    try:
        for name, content in (("step.sh", "echo detail >> log.txt\n"), ("count.sh", 'grep -c . "$1"\n')):
            assert (
                await fs.write(path=f"/work/{name}", content=content, parents=True, executable=True, authority=ANN)
            ).success
        for line, stdout, stderr in (
            ("{ echo start; ./step.sh; echo end; } >> log.txt; cat log.txt", "start\ndetail\nend\n", ""),
            ("{ echo a; echo b; ./count.sh out.txt >&2; } > out.txt", "", "2\n"),
            ("{ echo a; echo b; PATH=/work count.sh by_name.txt >&2; } > by_name.txt", "", "2\n"),
            ("{ echo 'echo hi'; bash made.sh >&2; } > made.sh", "", "hi\n"),
        ):
            run = await fs.cli(line, cwd="/work", authority=ANN)
            assert (run.exit_code, run.stdout, run.stderr) == (0, stdout, stderr), line
    finally:
        await fs.close()


async def test_wide_candidates_are_judged_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    """Candidates of 64 KiB or more in all are judged in one hop to the offload pool, and fewer bytes in none."""
    hops = 0
    original = host_components.call_offloaded

    async def counted(pool: Any, work: Any) -> Any:
        nonlocal hops
        hops += 1
        return await original(pool, work)

    monkeypatch.setattr(host_components, "call_offloaded", counted)
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(path="/work/s.sh", content="echo ran\n", parents=True, executable=True, authority=ANN)
        ).success
        wide = "/" + "d" * host_components.LIST_OFFLOAD_BYTES
        for path, taken in (("/bin:/work", 0), (f"{wide}:/work", 1)):
            hops = 0
            run = await fs.cli(f"PATH={path} s.sh", authority=ANN)
            assert (run.exit_code, run.stdout, hops) == (0, "ran\n", taken)
    finally:
        await fs.close()


async def test_a_word_through_a_file_is_not_a_directory() -> None:
    """A path through a file is 126 where a slash word names it, and a miss on PATH, for ``type``, and where hidden."""
    fs = AsyncVirtualFileSystem()
    try:
        for name in ("s.sh", "hid.sh"):
            assert (
                await fs.write(
                    path=f"/work/{name}", content="echo ran\n", parents=True, executable=True, authority=SYSTEM
                )
            ).success
        assert (await fs.set_posture("/", "read", authority=SYSTEM)).success
        assert (await fs.set_posture("/work/hid.sh", "none", authority=SYSTEM)).success
        for who in (ANN, ANON):
            for line, said, status in (
                ("./s.sh/x", "bash: line 1: ./s.sh/x: Not a directory\n", 126),
                ("env ./s.sh/x", "env: ‘./s.sh/x’: Not a directory\n", 126),  # noqa: RUF001
                ("timeout 5 ./s.sh/x", "timeout: failed to run command ‘./s.sh/x’: Not a directory\n", 126),  # noqa: RUF001
                ("echo a | xargs ./s.sh/x", "xargs: failed to run command ‘./s.sh/x’: Not a directory\n", 126),  # noqa: RUF001
                ("type ./s.sh/x", "bash: line 1: type: ./s.sh/x: not found\n", 1),
                ("PATH=/work/s.sh x", "bash: line 1: x: command not found\n", 127),
                ("PATH=/work/s.sh type x", "bash: line 1: type: x: not found\n", 1),
                ("./hid.sh/x", "bash: line 1: ./hid.sh/x: No such file or directory\n", 127),
                ("./abs.sh/x", "bash: line 1: ./abs.sh/x: No such file or directory\n", 127),
            ):
                run = await fs.cli(line, cwd="/work", authority=who)
                assert (run.stderr, run.exit_code, run.stdout, run.errors) == (said, status, "", []), (who, line)
    finally:
        await fs.close()
