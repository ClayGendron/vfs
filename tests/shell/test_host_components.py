"""Focused unit and contract tests for shell host collaborators, error mapping, offload shutdown,
caret ownership, and search-bound layering."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest

from vfs import AsyncVirtualFileSystem, ops
from vfs.authority import Authority, Principal
from vfs.native import extension
from vfs.offload import shell_pool, shutdown_shell_pool
from vfs.results import ErrorKind, classified
from vfs.results.execution import CARET_WINDOW, caret_lines, with_caret
from vfs.results.kinds import Severity
from vfs.shell import host as host_module
from vfs.shell import invocation as invocation_module
from vfs.shell import manuals as manuals_module
from vfs.shell import unavailable as unavailable_module
from vfs.shell.host_components import ExecRunner, OpenFileCache, ProgramRunner, RefusalLog
from vfs.shell.invocation import READS, Ran, Reads
from vfs.shell.programs import PROGRAMS

if TYPE_CHECKING:
    from vfs.results.execution import ExecStreams

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


def test_shutdown_shell_pool_resets_and_recreates_pool() -> None:
    first = shell_pool()
    shutdown_shell_pool()
    second = shell_pool()
    assert second is not first
    shutdown_shell_pool()


def test_scan_tier_budget_lives_in_ops_and_served_imports_no_storage_backends() -> None:
    assert ops.SCAN_TIER_BUDGET == 25_000
    served_path = Path(__file__).resolve().parents[2] / "src" / "vfs" / "shell" / "served.py"
    tree = ast.parse(served_path.read_text())
    imported = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module is not None]
    assert not any(mod.startswith("vfs.storage") for mod in imported), imported


def test_refused_and_unknown_programs_live_together_in_unavailable() -> None:
    assert "curl" in unavailable_module.REFUSED_PROGRAMS
    assert "wget" in unavailable_module.REFUSED_PROGRAMS
    assert "git" in unavailable_module.UNKNOWN_PROGRAMS
    assert "docker" in unavailable_module.UNKNOWN_PROGRAMS
    assert host_module.REFUSED_PROGRAMS is unavailable_module.REFUSED_PROGRAMS
    assert host_module.UNKNOWN_PROGRAMS is unavailable_module.UNKNOWN_PROGRAMS


def test_caret_window_and_with_caret_live_beside_caret_lines_in_execution() -> None:
    assert CARET_WINDOW == 80
    fields = with_caret("echo )", {"offset": 5, "line": 1, "column": 6})
    fact = classified(ErrorKind.syntax, detail="unexpected token", data=fields)
    assert caret_lines(fact) == "echo )\n     ^"


def test_invocation_reason_uses_shared_dotted_host_error_mapping() -> None:
    busy = classified(ErrorKind.busy, path=None)
    assert invocation_module.host_error_code(busy.kind) == "busy"
    path_busy = classified(ErrorKind.busy, detail="mount is busy")
    path_busy = path_busy.model_copy(update={"path": "/m"})
    assert invocation_module.reason(path_busy) == "Device or resource busy"
    unavail_child = classified(ErrorKind.backend_unavailable, detail="db down").model_copy(update={"path": "/a"})
    assert invocation_module.host_error_code(unavail_child.kind) == "io"
    assert invocation_module.reason(unavail_child) == "Input/output error"


def test_reads_carries_its_own_max_bytes_for_program_runner() -> None:
    reads = invocation_module.Reads(max_bytes=128)
    assert reads.max_bytes == 128
    assert isinstance(invocation_module.READS, invocation_module.Reads)


async def test_served_grep_uses_report_to_deduplicate_and_mark_non_cut_warnings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/d/a.txt", content="token here\n", parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    real_grep = fs.grep

    async def warned(*args: Any, **kwargs: Any) -> Any:
        answer = await real_grep(*args, **kwargs)
        warn = classified(ErrorKind.unavailable, severity=Severity.warning, detail="1 binary pending")
        return answer.model_copy(update={"errors": [*answer.errors, warn, warn]})

    monkeypatch.setattr(fs, "grep", warned)
    result = await fs.cli("grep -r token /d", authority=ADA)
    assert result.stdout == "/d/a.txt:token here\n"
    assert result.stderr == "grep: warning: 1 binary pending\n"
    assert result.exit_code == 0


def test_refusal_log_deduplicates_and_rolls_up_past_limit() -> None:
    log = RefusalLog(limit=2)
    f1 = classified(ErrorKind.not_found, detail="missing 1")
    f2 = classified(ErrorKind.not_found, detail="missing 2")
    f3 = classified(ErrorKind.not_found, detail="missing 3")
    log.keep(f1)
    log.keep(f1)
    log.keep(f2)
    log.keep(f3)
    facts = log.evidence
    assert len(facts) == 3
    assert facts[2].kind == ErrorKind.truncated
    assert "1 more refusals" in facts[2].message


async def test_open_file_cache_shares_and_evicts_and_program_runner_runs() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/a.txt", content="abcdef", authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    log = RefusalLog()
    cache = OpenFileCache(fs, ADA, log, max_bytes=4)
    kind, payload = await cache.read("/a.txt", "0#1", 0, 3)
    assert (kind, payload) == ("data", (b"abc", False))
    kind2, payload2 = await cache.read("/a.txt", "0#1", 3, 3)
    assert (kind2, payload2) == ("data", (b"def", True))
    assert not cache._opens
    runner = ProgramRunner(log)
    # A name no table of the host holds is not found, whatever words the line was handed.
    no_caller: Any = None
    assert await runner.start(no_caller, {"name": "no-such-program"}) == ("error", "not_found")


async def test_caller_rights_and_copy_move_laws_hold_on_vfs_host() -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.mkdir("/dir", authority=SYSTEM)).success
    assert (await fs.write(path="/dir/f.txt", content="hi\n", authority=SYSTEM)).success
    assert (await fs.mkdir("/dst", authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    # cp without -r refuses directory on vfs host just like MemoryHost
    cp_res = await fs.cli("cp /dir /dir2", authority=ADA)
    assert cp_res.exit_code == 1
    assert "omitting directory" in cp_res.stderr
    # mv onto existing directory moves inside it
    mv_res = await fs.cli("mv /dir/f.txt /dst && cat /dst/f.txt", authority=ADA)
    assert (mv_res.exit_code, mv_res.stdout) == (0, "hi\n")
    # /trash is never reported can_write=True
    assert (await fs.delete("/dst/f.txt", authority=ADA)).success
    ls_trash = await fs.ls("/trash", columns=host_module.LIST_COLUMNS, authority=ADA)
    assert all(not row.can_write for row in ls_trash.rows)


def test_vfs_grep_manual_derives_from_crate_and_does_not_list_served_flags_as_not_served() -> None:
    text = manuals_module.manual("grep")
    assert text is not None
    assert "On vfs, --include, --exclude and --files-from are served" in text
    not_served = text.split("Not served:", 1)[1].split("\n\n", 1)[0]
    items = {item.strip().rstrip(".") for item in not_served.replace("\n", " ").split(",")}
    assert "--include" not in items
    assert "--exclude" not in items
    assert "--perl-regexp" in items
    assert "--exclude-dir" in items
    # Options section is derived directly from the crate's generated grep manual.
    crate_grep = extension().shell_manual("grep")
    assert crate_grep is not None
    crate_opts = crate_grep.split("\nOptions:\n", 1)[1].split("\nNot served:", 1)[0]
    host_opts = text.split("\nOptions:\n", 1)[1].split("\nNot served:", 1)[0]
    assert host_opts == crate_opts.replace("FILE: host index", "FILE: see On vfs")


async def test_exec_runner_reraises_a_timeout_its_own_bound_did_not_cause() -> None:
    """ExecRunner re-raises an inner TimeoutError when its own scope did not expire."""
    fs = AsyncVirtualFileSystem()
    try:
        log = RefusalLog()

        async def _raise_inner_timeout(**_kwargs: object) -> ExecStreams:
            raise TimeoutError

        runner = ExecRunner(fs, ADA, log, run_interpreter=_raise_inner_timeout)
        with pytest.raises(TimeoutError):
            await runner.execute(
                {
                    "key": "0#1",
                    "path": "/work/s.sh",
                    "args": [],
                    "cwd": "/",
                    "piped": False,
                    "env": [],
                    "interpreter": True,
                    "arg0": "s.sh",
                    "timeout_ms": 5_000,
                }
            )
    finally:
        await fs.close()


async def test_a_command_dropped_while_it_gathers_its_input_never_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A script and a program of the host left before their input ends are let go of, and neither is called with it."""
    ran: list[str] = []

    async def script(**_kwargs: object) -> ExecStreams:
        ran.append("script")
        raise AssertionError

    async def program(_caller: object, asked: invocation_module.Invocation) -> Ran | Reads:
        if asked.stdin is None:
            return READS
        ran.append("program")
        return Ran((), 0)

    monkeypatch.setitem(PROGRAMS, "reader", program)
    fs = AsyncVirtualFileSystem()
    try:
        scripts = ExecRunner(fs, ADA, RefusalLog(), run_interpreter=script)
        programs = ProgramRunner(RefusalLog())
        started = {"key": "0#1", "cwd": "/", "args": [], "piped": True}
        fed = {"program": "0#1", "data": b"half", "eof": False}
        asked = {**started, "path": "/work/s.sh", "env": [], "interpreter": True}
        assert await scripts.execute(asked) == ("started", True)
        assert await scripts.feed(fed) == ("output", (b"", b"", None))
        caller: Any = None
        assert await programs.start(caller, {**started, "name": "reader"}) == ("started", True)
        assert await programs.feed(caller, fed) == ("output", (b"", b"", None))
        scripts.drop("0#1")
        programs.drop("0#1")
        assert (scripts.owns("0#1"), scripts._reading, programs._reading, ran) == (False, {}, {}, [])
    finally:
        await fs.close()
