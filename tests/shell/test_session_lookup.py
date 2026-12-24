"""Tests for running stored scripts from a shell line through a session's guard."""

from __future__ import annotations

from sqlalchemy import select

from vfs import AsyncVirtualFileSystem, Authority, Principal
from vfs.results.execution import REPLY_CHARACTERS

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))


async def test_a_script_typed_in_a_sessions_line_passes_the_guard() -> None:
    """Scripts and bash FILE typed in a session's line pass the session guard, keep PATH, and cut/save once."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/work/f", content="original\n", parents=True, authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/work/s.sh",
                content="#!/bin/bash\necho mine > /work/f\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(
                path="/work/read_me.sh",
                content="echo ok\n",
                executable=False,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(
                path="/work/loud.sh",
                content='#!/bin/bash\nfor i in $(seq 1 2000); do echo "line-$i-0123456789abcdef"; done\n',
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(
                path="/work/bin/deploy",
                content="#!/bin/bash\necho deployed\n",
                parents=True,
                executable=True,
                authority=SYSTEM,
            )
        ).success

        sess = await fs.session("s-lookup", principal="ann")
        turn = await sess.start_turn("t-1")

        # 1. Line reads /work/f; another caller edits /work/f; next line runs ./s.sh -> refused changed.
        r_read = await sess.cli("cat /work/f", cwd="/work")
        assert (r_read.success, r_read.stdout) == (True, "original\n")
        assert (await fs.write(path="/work/f", content="bob-wrote\n", authority=BOB)).success

        r_conflict = await sess.cli("./s.sh", cwd="/work")
        assert r_conflict.exit_code != 0
        assert any(e.kind == "vfs.conflict.changed" for e in r_conflict.errors)
        assert (await fs.read("/work/f", authority=SYSTEM)).one().content == "bob-wrote\n"

        # 2. bash read_me.sh leaves the read of /work/read_me.sh remembered by the session guard.
        r_bash = await sess.cli("bash read_me.sh", cwd="/work")
        assert (r_bash.success, r_bash.exit_code, r_bash.stdout) == (True, 0, "ok\n")
        assert (await fs.write(path="/work/read_me.sh", content="echo bob\n", authority=BOB)).success
        w_after_bash = await sess.write(path="/work/read_me.sh", content="echo ann\n")
        assert not w_after_bash.success
        assert w_after_bash.failures[0].kind == "vfs.conflict.changed"

        # 3. Script's own change is filed under the handle's turn.
        assert (
            await fs.write(
                path="/work/touch_new.sh",
                content="#!/bin/bash\necho fresh > /work/from_script.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        r_write = await sess.cli("./touch_new.sh", cwd="/work")
        assert (r_write.success, r_write.exit_code) == (True, 0)
        assert (await fs.read("/work/from_script.txt", authority=SYSTEM)).one().content == "fresh\n"
        await fs._kernel_store.drain()
        stamps_tbl = fs._kernel_store.tables.stamps
        stamp_rows = await fs._kernel_store.query(
            lambda tx: tx.execute(select(stamps_tbl.c.turn_number).where(stamps_tbl.c.path == "/work/from_script.txt"))
        )
        assert turn.number in [row.turn_number for row in stamp_rows]

        # 4. exec_streams leaves no saved file past 32,768 chars; the line's own reply is cut & saved once.
        assert sess.temp_path is not None
        before_saved = await fs.ls(f"{sess.temp_path}/output", authority=SYSTEM)
        before_count = len(before_saved.rows) if before_saved.success else 0

        r_loud = await sess.cli("./loud.sh", cwd="/work")
        assert (r_loud.success, r_loud.exit_code) == (True, 0)
        assert len(r_loud.stdout) <= REPLY_CHARACTERS
        assert len(r_loud.saved) == 1
        after_saved = await fs.ls(f"{sess.temp_path}/output", authority=SYSTEM)
        assert after_saved.success
        assert len(after_saved.rows) - before_count == 1

        # 5. PATH=/work/bin:$PATH survives across lines in the session (PATH is already exported).
        r_set = await sess.cli("PATH=/work/bin:$PATH")
        assert (r_set.success, r_set.exit_code) == (True, 0)
        r_type = await sess.cli("type deploy")
        assert (r_type.exit_code, r_type.stdout) == (0, "deploy is /work/bin/deploy\n")

        # 6. Piped stdin reaches a script through the session guard (exercises SessionGuard.exec_takes_input).
        assert (
            await fs.write(path="/work/cat_in.sh", content="#!/bin/bash\ncat\n", executable=True, authority=SYSTEM)
        ).success
        r_pipe = await sess.cli("printf 'piped\\n' | ./cat_in.sh", cwd="/work")
        assert (r_pipe.success, r_pipe.exit_code, r_pipe.stdout) == (True, 0, "piped\n")

        # 7. A script refusing /tmp inside a session line prints the session-folder hint only once.
        assert (
            await fs.write(
                path="/work/tmp_fail.sh",
                content="#!/bin/bash\necho nope > /tmp/blocked.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        r_tmp = await sess.cli("./tmp_fail.sh", cwd="/work")
        assert r_tmp.exit_code != 0
        assert r_tmp.stderr.count(sess.temp_path) == 1
    finally:
        await fs.close()
