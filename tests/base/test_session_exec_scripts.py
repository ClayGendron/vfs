"""Tests for stored scripts run through a session handle: guard, turn filing, rewind, saving, and shell isolation."""

from __future__ import annotations

from typing import Any

from tests.support.base_doubles import RunnerStorage
from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.results import ErrorKind, Rows, Run, SavedStream
from vfs.results.execution import REPLY_CHARACTERS
from vfs.storage.backends.memory import InMemoryStorage

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))


class _NoRecordStorage(InMemoryStorage):
    """In-memory storage that declares no ``session_changes`` trait."""

    def traits(self) -> dict[str, str]:
        declared = dict(super().traits())
        declared.pop("session_changes", None)
        return declared


async def test_a_scripts_read_through_a_session_is_remembered_and_its_change_held() -> None:
    """A script's reads leave session stamps, writes are held under write_guard, and the script itself is stamped."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/data.txt", content="v1\n", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/reader.sh",
                content="#!/bin/bash\ncat /data.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(
                path="/writer.sh",
                content="#!/bin/bash\necho from-script > /data.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        # 1. Script reads /data.txt -> another caller writes /data.txt -> second script write held under write_guard.
        guarded = await fs.session("s-guard", principal="ann", write_guard=True)
        r1 = await guarded.exec("/reader.sh")
        assert (r1.success, r1.exit_code, r1.stdout) == (True, 0, "v1\n")

        assert (await fs.write(path="/data.txt", content="v2\n", authority=BOB)).success

        w_refused = await guarded.exec("/writer.sh")
        assert (w_refused.success, w_refused.exit_code) == (True, 1)
        assert any(err.kind == ErrorKind.changed for err in w_refused.warnings), w_refused.errors
        assert (await fs.read(path="/data.txt", authority=SYSTEM)).rows[0].content == "v2\n"

        # Same session with write_guard=False succeeds.
        unguarded = await fs.session("s-guard", principal="ann", write_guard=False)
        w_ok = await unguarded.exec("/writer.sh")
        assert (w_ok.success, w_ok.exit_code) == (True, 0)
        assert (await fs.read(path="/data.txt", authority=SYSTEM)).rows[0].content == "from-script\n"

        # 2. Session directly reads a file -> external write -> script's write is refused.
        assert (await fs.write(path="/other.txt", content="o1\n", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/write_other.sh",
                content="#!/bin/bash\necho overwrite > /other.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        s2 = await fs.session("s-read-first", principal="ann", write_guard=True)
        assert (await s2.read(path="/other.txt")).success
        assert (await fs.write(path="/other.txt", content="o2\n", authority=BOB)).success
        w2 = await s2.exec("/write_other.sh")
        assert (w2.success, w2.exit_code) == (True, 1)
        assert any(err.kind == ErrorKind.changed for err in w2.warnings), w2.errors
        assert (await fs.read(path="/other.txt", authority=SYSTEM)).rows[0].content == "o2\n"

        # 3. Kernel's own read of the script file is remembered by the session guard.
        s3 = await fs.session("s-self-stamp", principal="ann", write_guard=True)
        ran = await s3.exec("/reader.sh")
        assert (ran.success, ran.exit_code) == (True, 0)
        assert (
            await fs.write(
                path="/reader.sh",
                content="#!/bin/bash\necho changed\n",
                executable=True,
                authority=BOB,
            )
        ).success
        edit_script = await s3.write(path="/reader.sh", content="#!/bin/bash\necho stale\n", executable=True)
        assert not edit_script.success
        assert edit_script.failures[0].kind == ErrorKind.changed
    finally:
        await fs.close()


async def test_a_scripts_changes_are_filed_under_the_turn_and_rewound() -> None:
    """After start_turn, a script writing two files has both restored by rewind(..., files=True)."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/a.txt", content="before-a\n", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/mutate.sh",
                content="#!/bin/bash\necho after-a > /a.txt\necho created-b > /b.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        sess = await fs.session("s-rewind", principal="ann")
        turn = await sess.start_turn("t1")
        ran = await sess.exec("/mutate.sh")
        assert (ran.success, ran.exit_code) == (True, 0)
        assert (await fs.read(path="/a.txt", authority=SYSTEM)).rows[0].content == "after-a\n"
        assert (await fs.read(path="/b.txt", authority=SYSTEM)).rows[0].content == "created-b\n"

        await sess.rewind(before_turn=turn.id, files=True)
        assert (await fs.read(path="/a.txt", authority=SYSTEM)).rows[0].content == "before-a\n"
        assert not (await fs.stat(path="/b.txt", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_a_script_through_a_session_cannot_change_a_mount_that_keeps_no_record() -> None:
    """A script's write through a session onto a mount without session_changes is refused vfs.unsupported."""
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(_NoRecordStorage(name="norec"), "/norec", authority=SYSTEM)
        assert (
            await fs.write(
                path="/touch_norec.sh",
                content="#!/bin/bash\necho x > /norec/out.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        sess = await fs.session("s-norec", principal="ann")
        ran = await sess.exec("/touch_norec.sh")
        assert (ran.success, ran.exit_code) == (True, 1)
        assert any(err.kind == ErrorKind.unsupported for err in ran.warnings), ran.errors
        assert not (await fs.stat(path="/norec/out.txt", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_a_scripts_long_output_through_a_session_is_cut_and_saved() -> None:
    """140,000 chars through a session are cut to <= 32,768 and saved whole; inside a line it is not cut."""
    fs = AsyncVirtualFileSystem()
    try:
        # 2,000 lines of 70 characters (69 'a' + '\n') = 140,000 characters.
        body = "#!/bin/bash\nline='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n"
        body += 'i=0\nwhile (( i < 2000 )); do\n  echo "$line"\n  i=$((i + 1))\ndone\n'
        assert (await fs.write(path="/big.sh", content=body, executable=True, authority=SYSTEM)).success
        expected = ("a" * 69 + "\n") * 2000
        assert len(expected) == 140_000

        sess = await fs.session("s-big", principal="ann")
        ran = await sess.exec("/big.sh")
        assert (ran.success, ran.exit_code) == (True, 0)
        assert len(ran.stdout) + len(ran.stderr) <= REPLY_CHARACTERS
        assert len(ran.saved) == 1
        saved = ran.saved[0]
        assert isinstance(saved, SavedStream) and saved.stream == "stdout"
        assert sess.temp_path is not None and saved.path.startswith(sess.temp_path)
        stored = await sess.read(path=saved.path)
        assert stored.success and stored.rows[0].content == expected

        # Same script called from inside a running line through the session is NOT cut by exec.
        inner_runs: list[Run] = []

        class HookStorage(InMemoryStorage):
            async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
                inner_runs.append(await sess.exec("/big.sh"))
                return await super().read(*args, **kwargs)

        await fs.add_mount(HookStorage(name="hook"), "/hook", authority=SYSTEM)
        assert (await fs.write(path="/hook/trigger", content="go\n", authority=SYSTEM)).success
        outer = await sess.cli("cat /hook/trigger")
        assert (outer.success, outer.exit_code) == (True, 0)
        assert len(inner_runs) == 1
        assert inner_runs[0].saved == ()
        assert len(inner_runs[0].stdout) == 140_000
    finally:
        await fs.close()


async def test_a_script_never_moves_the_sessions_shell() -> None:
    """A script running ``cd`` and ``export`` never alters the session's persisted shell state."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.mkdir("/work", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/move.sh",
                content="#!/bin/bash\ncd /work\nexport B=2\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        sess = await fs.session("s-shell", principal="ann")
        first = await sess.cli("export A=1; pwd")
        assert (first.success, first.stdout) == (True, "/\n")

        ran = await sess.exec("/move.sh")
        assert (ran.success, ran.exit_code) == (True, 0)

        after = await sess.cli('printf "%s|%s|%s\\n" "$(pwd)" "$A" "${B:-unset}"')
        assert (after.success, after.stdout) == (True, "/|1|unset\n")
    finally:
        await fs.close()


async def test_a_storage_that_declares_exec_is_handed_the_call_with_no_guard() -> None:
    """A storage declaring exec receives session.exec directly as through no session."""
    fs = AsyncVirtualFileSystem()
    try:
        runner = RunnerStorage(answer=Run(ops=("exec",), stdout="direct\n", exit_code=0))
        await fs.add_mount(runner, "/runners", authority=SYSTEM)

        direct = await fs.exec("/runners/tool", ["arg1"], authority=ANN)
        sess = await fs.session("s-runner", principal="ann")
        via_sess = await sess.exec("/runners/tool", ["arg1"])

        assert (direct.success, direct.stdout) == (True, "direct\n")
        assert (via_sess.success, via_sess.stdout) == (True, "direct\n")
        assert len(runner.calls) == 2
        assert runner.calls[0] == runner.calls[1]
    finally:
        await fs.close()
