"""Probe the live dev@4cfbc4a shell (post PR #127) and existing adapter.py."""

from __future__ import annotations

import asyncio
import inspect
from typing import Any

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.deadline import WALL_TIME_BUDGET, Deadline
from vfs.mcp.adapter import to_call_tool_result
from vfs.ops import DEVELOPER_OPS
from vfs.shell import budgets as shell_budgets_mod
from vfs.shell import host as shell_host
from vfs.shell import host_components, unavailable

# Minimal valid 1x1 RGBA PNG (68 bytes).
PNG_68 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDATx\x9cc`\x00"
    b"\x02\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


async def main() -> None:
    print("=== 1. Signatures & constants on dev@4cfbc4a ===")
    print("AsyncVirtualFileSystem.cli:", inspect.signature(AsyncVirtualFileSystem.cli))
    print("shell.host.run_cli:", inspect.signature(shell_host.run_cli))
    print("shell.host.run_line:", inspect.signature(shell_host.run_line))
    print("ShellBudgets fields:", shell_budgets_mod.ShellBudgets._fields)
    print("HOST_BUDGETS:", sorted(shell_budgets_mod.HOST_BUDGETS))
    print("LOWERABLE:", sorted(shell_budgets_mod.LOWERABLE))
    print("WALL_TIME_BUDGET:", WALL_TIME_BUDGET)
    print("DEADLINE_SECONDS:", shell_host.DEADLINE_SECONDS)
    print("_BODY columns:", sorted(host_components._BODY))
    print("DEVELOPER_OPS:", sorted(DEVELOPER_OPS))
    print("DEVELOPER_VERBS:", unavailable.DEVELOPER_VERBS)
    print("PNG_68 len:", len(PNG_68))

    mcp_actor = Principal("mcp", "service")
    alice = Authority.on_behalf_of({Principal("alice")}, actor=mcp_actor)
    bob = Authority.on_behalf_of({Principal("bob")}, actor=mcp_actor)

    fs = AsyncVirtualFileSystem()
    try:
        # Set up files under /notes and a private area /secret.
        await fs.set_posture("/", "none", authority=Authority.system())
        await fs.grant("/", "alice", "list", authority=Authority.system())
        await fs.grant("/notes", "alice", "read_write", authority=Authority.system())
        await fs.grant("/secret", "alice", "read_write", authority=Authority.system())
        assert (await fs.mkdir("/notes", authority=Authority.system())).success
        assert (await fs.mkdir("/secret", authority=Authority.system())).success
        assert (await fs.write(path="/notes/a.md", content="hello world\n", authority=alice)).success
        assert (await fs.write(path="/notes/pixel.png", data=PNG_68, authority=alice)).success
        assert (await fs.write(path="/secret/hidden.png", data=PNG_68, authority=alice)).success

        print("\n=== 2. Core cli verdicts & error kinds ===")
        cases = [
            ("false", "false", "/"),
            ("grep nomatch", "grep nomatch /notes/a.md", "/"),
            ("exit 124", "exit 124", "/"),
            ("syntax error", "for x in a; do", "/"),
            ("syntax paren", "echo )", "/"),
            ("refused eval", "eval echo hi", "/"),
            ("destroy literal", "destroy /notes/a.md", "/"),
            ("destroy expanded", "c=destroy; $c /notes/a.md", "/"),
            ("destroy function", "destroy() { echo local_fn; }; destroy", "/"),
            ("sweep literal", "sweep /notes/a.md", "/"),
            ("missing pipe", "cat /notes/nope | wc -c", "/"),
        ]
        for label, line, cwd in cases:
            res = await fs.cli(line, cwd=cwd, authority=alice)
            reply = to_call_tool_result(res, revision="2025-11-25")
            kinds = [(str(e.kind), e.severity.value, e.data) for e in res.errors]
            print(f"[{label}] success={res.success} exit={res.exit_code} statuses={res.statuses} kinds={kinds}")
            print(f"  stdout={res.stdout!r} stderr={res.stderr!r}")
            print(f"  mcp is_error={reply.is_error} text={reply.content[0].text!r}")

        print("\n=== 3. Fresh state & relative cwd ===")
        r1 = await fs.cli("cd /notes && export FOO=bar && pwd", authority=alice)
        r2 = await fs.cli('pwd; echo "FOO=${FOO:-unset}"', authority=alice)
        r3 = await fs.cli("cat a.md", cwd="/notes", authority=alice)
        print("call1:", r1.stdout.strip(), "call2:", repr(r2.stdout), "rel_cwd:", repr(r3.stdout))

        print("\n=== 4. Binary cat, pipe to wc -c, and unauthorized cat ===")
        read_calls: list[tuple[str, Any]] = []
        orig_read = fs.read

        async def spy_read(*args: Any, **kwargs: Any) -> Any:
            read_calls.append((args[0] if args else kwargs.get("path"), kwargs.get("columns")))
            return await orig_read(*args, **kwargs)

        fs.read = spy_read  # type: ignore[method-assign]
        try:
            rc_cat = await fs.cli("cat pixel.png", cwd="/notes", authority=alice)
            cat_reads = list(read_calls)
            read_calls.clear()
            rc_pipe = await fs.cli("cat pixel.png | wc -c", cwd="/notes", authority=alice)
            pipe_reads = list(read_calls)
            read_calls.clear()
            rc_unauth = await fs.cli("cat /secret/hidden.png", authority=bob)
            rc_missing = await fs.cli("cat /secret/does_not_exist.png", authority=bob)
        finally:
            fs.read = orig_read  # type: ignore[method-assign]

        print(
            "cat pixel.png:",
            f"success={rc_cat.success} exit={rc_cat.exit_code} reads={cat_reads}",
            f"stdout_first4={rc_cat.stdout[:4]!r} len={len(rc_cat.stdout)} errors={len(rc_cat.errors)}",
        )
        print(
            "cat pixel.png | wc -c:",
            f"success={rc_pipe.success} exit={rc_pipe.exit_code} reads={pipe_reads}",
            f"stdout={rc_pipe.stdout!r}",
        )
        print(
            "unauth cat:",
            f"success={rc_unauth.success} exit={rc_unauth.exit_code} stdout={rc_unauth.stdout!r}",
            f"stderr={rc_unauth.stderr!r} kinds={[str(e.kind) for e in rc_unauth.errors]}",
        )
        print(
            "missing cat:",
            f"success={rc_missing.success} exit={rc_missing.exit_code} stdout={rc_missing.stdout!r}",
            f"stderr={rc_missing.stderr!r} kinds={[str(e.kind) for e in rc_missing.errors]}",
        )

        print("\n=== 5. rm routes to delete and keeps file restorable ===")
        destroy_calls = 0
        delete_calls = 0
        orig_destroy = fs.destroy
        orig_delete = fs.delete

        async def spy_destroy(*a: Any, **kw: Any) -> Any:
            nonlocal destroy_calls
            destroy_calls += 1
            return await orig_destroy(*a, **kw)

        async def spy_delete(*a: Any, **kw: Any) -> Any:
            nonlocal delete_calls
            delete_calls += 1
            return await orig_delete(*a, **kw)

        fs.destroy = spy_destroy  # type: ignore[method-assign]
        fs.delete = spy_delete  # type: ignore[method-assign]
        try:
            rm_res = await fs.cli("rm /notes/a.md", authority=alice)
            restored = await fs.restore("/notes/a.md", authority=alice)
        finally:
            fs.destroy = orig_destroy  # type: ignore[method-assign]
            fs.delete = orig_delete  # type: ignore[method-assign]
        print(
            f"rm: success={rm_res.success} exit={rm_res.exit_code} delete_calls={delete_calls} "
            f"destroy_calls={destroy_calls} restored={restored.success}"
        )

        print("\n=== 6. Deadlines & deadline_ms gap ===")
        bad_limit = await fs.cli("true", limits={"deadline_ms": 5000}, authority=alice)
        print(
            f"fs.cli(limits=deadline_ms): success={bad_limit.success} exit={bad_limit.exit_code} "
            f"err={[(str(e.kind), e.message) for e in bad_limit.errors]}"
        )
        expired_run = await shell_host.run_line(fs, "true", alice, deadline=Deadline(at=-1.0))
        print(
            f"run_line(expired): success={expired_run.success} exit={expired_run.exit_code} "
            f"err={[(str(e.kind), e.message) for e in expired_run.errors]}"
        )
        sleep_timeout = await shell_host.run_line(fs, "sleep 5", alice, deadline=Deadline.after(0.05))
        print(
            f"run_line(sleep 5, 50ms): success={sleep_timeout.success} exit={sleep_timeout.exit_code} "
            f"err={[(str(e.kind), e.message) for e in sleep_timeout.errors]}"
        )
        # Queued expiry with turns semaphore already held
        sem = asyncio.Semaphore(1)
        await sem.acquire()
        queued_timeout = await shell_host.run_line(fs, "true", alice, deadline=Deadline.after(0.02), turns=sem)
        sem.release()
        print(
            f"run_line(queued, 20ms): success={queued_timeout.success} exit={queued_timeout.exit_code} "
            f"err={[(str(e.kind), e.message) for e in queued_timeout.errors]}"
        )
    finally:
        await fs.close()


if __name__ == "__main__":
    asyncio.run(main())
