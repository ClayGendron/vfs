"""Tests for ``run_line(name=..., args=...)`` diagnostics and the active line budget context variable."""

from __future__ import annotations

from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import Deadline
from vfs.results import ErrorKind, Rows
from vfs.shell import host as host_module
from vfs.shell import run_line
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))


async def test_run_line_name_and_args_and_host_printed_lines() -> None:
    """``run_line`` forwards ``name`` and ``args`` and prints all four host-owned lines under ``name``."""
    fs = AsyncVirtualFileSystem()
    try:
        # 1. Positional parameters and $0.
        ran = await run_line(
            fs,
            'printf "%s|%s|%s|%s\\n" "$0" "$#" "$1" "$2"',
            ANN,
            name="/work/demo.sh",
            args=("one two", "three"),
        )
        assert (ran.success, ran.exit_code) == (True, 0)
        assert ran.stdout == "/work/demo.sh|2|one two|three\n"

        # Default name remains bash and args remains empty.
        plain = await run_line(fs, 'printf "%s|%s\\n" "$0" "$#"', ANN)
        assert (plain.success, plain.exit_code, plain.stdout) == (True, 0, "bash|0\n")

        # 2. Syntax error (host-printed).
        syntax_named = await run_line(fs, "echo )", ANN, name="/work/bad.sh")
        assert (syntax_named.success, syntax_named.exit_code) == (False, 2)
        assert syntax_named.stderr.startswith("/work/bad.sh: line 1:")
        syntax_default = await run_line(fs, "echo )", ANN)
        assert syntax_default.stderr.startswith("bash: line 1:")

        # 3. Spent budget: parse budget AND runtime verb_calls budget (both host-printed).
        parse_named = await run_line(fs, "echo a b c d e f", ANN, limits={"tokens": 3}, name="/work/tok.sh")
        assert (parse_named.success, parse_named.exit_code) == (False, 2)
        assert parse_named.errors[0].kind == ErrorKind.budget_exhausted
        assert parse_named.stderr.startswith("/work/tok.sh: ")
        parse_default = await run_line(fs, "echo a b c d e f", ANN, limits={"tokens": 3})
        assert parse_default.stderr.startswith("bash: ")

        verb_named = await run_line(fs, "touch /a; touch /b", ANN, limits={"verb_calls": 1}, name="/work/vc.sh")
        assert (verb_named.success, verb_named.exit_code) == (False, 137)
        assert verb_named.stderr.startswith("/work/vc.sh: the line stopped at its verb_calls budget of 1")
        verb_default = await run_line(fs, "touch /a; touch /b", ANN, limits={"verb_calls": 1})
        assert verb_default.stderr.startswith("bash: the line stopped at its verb_calls budget of 1")

        # 4. Non-Unicode text (host-printed).
        surrogate_named = await run_line(fs, "echo \ud800", ANN, name="/work/uni.sh")
        assert (surrogate_named.success, surrogate_named.exit_code) == (False, 2)
        assert surrogate_named.errors[0].kind == ErrorKind.invalid
        assert surrogate_named.stderr.startswith("/work/uni.sh: ")
        surrogate_default = await run_line(fs, "echo \ud800", ANN)
        assert surrogate_default.stderr.startswith("bash: ")

        # 5. Session folder hint after a refusal beneath /tmp (host-printed).
        sess = await fs.session("s-hint", principal="ann")
        hint_named = await run_line(fs, "echo hi > /tmp/elsewhere", sess.authority, name="/work/tmp.sh")
        assert hint_named.success is True
        hint_lines = hint_named.stderr.splitlines()
        assert any(
            line.startswith("/work/tmp.sh: the temporary directory of this session is ") for line in hint_lines
        ), hint_named.stderr

        hint_default = await run_line(fs, "echo hi > /tmp/elsewhere", sess.authority)
        assert any(
            line.startswith("bash: the temporary directory of this session is ")
            for line in hint_default.stderr.splitlines()
        ), hint_default.stderr
    finally:
        await fs.close()


async def test_active_line_budget_context_var_holds_lowered_ceilings_and_resets() -> None:
    """Inside a line run with lowered limits, the budget context var holds those ceilings and deadline; after, None."""
    seen: list[Any] = []

    class ProbeStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            seen.append(host_module.active_line_budget())
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem()
    try:
        probe = ProbeStorage(name="probe")
        await fs.add_mount(probe, "/probe", authority=SYSTEM)
        assert (await fs.write(path="/probe/x", content="hi\n", authority=SYSTEM)).success

        assert host_module.active_line_budget() is None
        ran = await fs.cli(
            "cat /probe/x",
            limits={"verb_calls": 7, "source_bytes": 4096, "deadline_ms": 5000},
            authority=ANN,
        )
        assert ran.success and ran.stdout == "hi\n"
        assert host_module.active_line_budget() is None

        assert len(seen) == 1
        active = seen[0]
        assert active is not None
        assert active.limits["verb_calls"] == 7
        assert active.limits["source_bytes"] == 4096
        assert isinstance(active.deadline, Deadline)
        assert active.deadline.at is not None
    finally:
        await fs.close()
