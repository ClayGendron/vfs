"""Tests for ``exec`` running stored scripts in a new shell as the caller."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from tests.support.base_doubles import BindableStorage, RunnerStorage
from tests.support.statements import recorded as recorded_statements
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Decision,
    Entry,
    ExecStep,
    InMemoryStorage,
    Line,
    Mutation,
    Principal,
    ReadStep,
    Step,
    VirtualFileSystem,
    policy,
)
from vfs import base as base_module
from vfs import deadline as deadline_module
from vfs.deadline import Deadline, current_exec_depth, exec_depth
from vfs.models import EntryRow
from vfs.native import extension
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, Run
from vfs.shell import host as host_module
from vfs.shell import run_line
from vfs.shell import scripts as scripts_module
from vfs.tool_input import TOOL_INPUT_BYTES

if TYPE_CHECKING:
    import pytest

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


async def test_a_script_with_the_bit_runs_as_its_caller() -> None:
    """The outcome script runs as the caller and reports stdout, stderr, exit_code, and ops=('exec',)."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/work/count.sh",
                content='#!/bin/bash\nls "$1" | wc -l\n',
                parents=True,
                executable=True,
                authority=ANN,
            )
        ).success
        run = await fs.exec("/work/count.sh", ["/work"], authority=ANN)
        assert type(run) is Run
        assert run.success is True
        assert run.stdout == "1\n"
        assert run.stderr == ""
        assert run.exit_code == 0
        assert run.ops == ("exec",)
    finally:
        await fs.close()


async def test_a_script_reads_its_name_its_words_its_directory_and_its_input() -> None:
    """$0, $#, words containing blanks, pwd, and stdin (bytes, None, and b'') all reach the script."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.mkdir("/work", authority=SYSTEM)).success
        script = (
            "#!/bin/bash\n"
            'printf "0=%s\\n" "$0"\n'
            'printf "n=%s\\n" "$#"\n'
            'printf "1=%s\\n" "$1"\n'
            'printf "2=%s\\n" "$2"\n'
            'printf "pwd=%s\\n" "$(pwd)"\n'
            'if IFS= read -r line; then printf "in=%s\\n" "$line"; else echo "in=EOF"; fi\n'
        )
        assert (await fs.write(path="/work/show.sh", content=script, executable=True, authority=SYSTEM)).success

        with_in = await fs.exec(
            "/work/show.sh",
            ["hello world", "--help"],
            stdin=b"first line\nsecond\n",
            cwd="/work",
            authority=ANN,
        )
        assert (with_in.success, with_in.exit_code) == (True, 0)
        assert with_in.stdout == "0=/work/show.sh\nn=2\n1=hello world\n2=--help\npwd=/work\nin=first line\n"

        for empty_stdin in (None, b""):
            no_in = await fs.exec("/work/show.sh", ["--json"], stdin=empty_stdin, cwd="/work", authority=ANN)
            assert (no_in.success, no_in.exit_code) == (True, 0)
            assert no_in.stdout.endswith("in=EOF\n")
            assert "1=--json\n" in no_in.stdout
    finally:
        await fs.close()


async def test_a_script_lends_its_caller_nothing() -> None:
    """A script written by Ann never lends Ann's rights to Bob."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        assert (await fs.grant("/", "ann", "read_write", authority=SYSTEM)).success
        assert (await fs.write(path="/secret.txt", content="top-secret\n", authority=ANN)).success
        assert (
            await fs.write(
                path="/leak.sh",
                content="#!/bin/bash\ncat /secret.txt\n",
                executable=True,
                authority=ANN,
            )
        ).success
        assert (await fs.grant("/leak.sh", "bob", "read", authority=SYSTEM)).success

        # Bob holds nothing at /secret.txt -> No such file or directory + vfs.not_found warning.
        none_run = await fs.exec("/leak.sh", authority=BOB)
        assert (none_run.success, none_run.exit_code) == (True, 1)
        assert none_run.stdout == ""
        assert "No such file or directory" in none_run.stderr
        assert any(err.kind == ErrorKind.not_found for err in none_run.warnings)

        # Bob holds list at /secret.txt -> Permission denied + vfs.permission_denied warning.
        assert (await fs.grant("/secret.txt", "bob", "list", authority=SYSTEM)).success
        list_run = await fs.exec("/leak.sh", authority=BOB)
        assert (list_run.success, list_run.exit_code) == (True, 1)
        assert list_run.stdout == ""
        assert "Permission denied" in list_run.stderr
        assert any(err.kind == ErrorKind.permission_denied for err in list_run.warnings)
    finally:
        await fs.close()


async def test_each_verb_of_a_script_is_judged_and_logged_beneath_exec() -> None:
    """Policies see ExecStep, ReadStep of the script, and every inner verb with via=Line; call log nests them."""
    seen: list[Step] = []

    @policy
    async def record(step: Step) -> Decision:
        seen.append(step)
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[record])
    try:
        script_text = "#!/bin/bash\ncat /hello.txt\n"
        assert (await fs.write(path="/hello.txt", content="world\n", authority=SYSTEM)).success
        assert (await fs.write(path="/run.sh", content=script_text, executable=True, authority=SYSTEM)).success
        seen.clear()

        ran = await fs.exec("/run.sh", authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout) == (True, 0, "world\n")

        assert isinstance(seen[0], ExecStep)
        assert str(seen[0].path) == "/run.sh"
        assert seen[0].via is None

        assert isinstance(seen[1], ReadStep)
        assert str(seen[1].path) == "/run.sh"
        assert seen[1].via is None

        inner_reads = [s for s in seen[2:] if isinstance(s, ReadStep) and str(s.path) == "/hello.txt"]
        assert len(inner_reads) == 1
        assert isinstance(inner_reads[0].via, Line)
        assert inner_reads[0].via.text == script_text
        assert inner_reads[0].via.cwd == "/"

        rows = await _fetch_call_rows(fs)
        exec_rows = [r for r in rows if r["verb"] == "exec"]
        assert len(exec_rows) == 1
        exec_id = exec_rows[0]["call_id"]
        children = [r for r in rows if r["parent_call_id"] == exec_id]
        assert [r["verb"] for r in children if r["path"] == "/run.sh"] == ["read"]
        assert any(r["verb"] == "read" and r["path"] == "/hello.txt" for r in children)
        assert not any(r["verb"] == "cli" for r in rows)
    finally:
        await fs.close()


async def test_a_policy_that_denies_the_step_reads_nothing() -> None:
    """A policy denying ExecStep stops before any call reaches storage."""
    calls: list[str] = []

    class SpyStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            calls.append("read")
            return await super().read(*args, **kwargs)

    @policy
    async def deny_exec(step: ExecStep) -> Decision:
        return Decision.deny("blocked")

    fs = AsyncVirtualFileSystem(storage=SpyStorage(), policies=[deny_exec])
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        calls.clear()

        ran = await fs.exec("/s.sh", authority=ANN)
        assert (ran.success, ran.exit_code) == (False, 126)
        assert ran.errors[0].kind == ErrorKind.policy_denied
        assert (ran.stdout, ran.stderr) == ("", "")
        assert calls == []
    finally:
        await fs.close()


async def test_a_policy_that_denies_the_read_of_the_file_denies_its_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Denying the kernel's ReadStep returns vfs.permission_denied.policy (126) and starts no machine."""
    seen_reads: list[ReadStep] = []
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    @policy
    async def deny_read(step: ReadStep) -> Decision:
        seen_reads.append(step)
        return Decision.deny("cannot read script")

    fs = AsyncVirtualFileSystem(policies=[deny_read])
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        ran = await fs.exec("/s.sh", authority=ANN)
        assert (ran.success, ran.exit_code) == (False, 126)
        assert ran.errors[0].kind == ErrorKind.policy_denied
        assert (ran.stdout, ran.stderr) == ("", "")
        assert machines == 0
        assert len(seen_reads) == 1
        assert seen_reads[0].columns == scripts_module.SCRIPT_TEXT_COLUMNS
        assert seen_reads[0].range is not None
        assert seen_reads[0].via is None
    finally:
        await fs.close()


async def test_exec_from_inside_a_consultation_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Calling exec of a script inside a policy consultation answers invalid and starts no machine."""
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)
    outcomes: list[Run] = []

    @policy
    async def call_inside(step: ReadStep) -> Decision:
        outcomes.append(await fs.exec("/s.sh", authority=ANN))
        outcomes.append(await fs.exec("/s.sh", authority=SYSTEM))
        return Decision.allow()

    fs = AsyncVirtualFileSystem(policies=[call_inside])
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        assert (await fs.write(path="/probe.txt", content="x", authority=SYSTEM)).success
        assert (await fs.read(path="/probe.txt", authority=ANN)).success

        assert len(outcomes) == 2
        for outcome in outcomes:
            assert (outcome.success, outcome.exit_code) == (False, 2)
            assert outcome.errors[0].kind == ErrorKind.invalid
            assert (outcome.stdout, outcome.stderr) == ("", "")
        assert machines == 0
    finally:
        await fs.close()


async def test_a_script_on_a_second_mount_runs_in_the_namespace_of_the_kernel_called() -> None:
    """A script stored on /m runs with cwd='/' in the outer kernel's namespace, reading both /work and m/."""
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(InMemoryStorage(name="m"), "/m", authority=SYSTEM)
        assert (await fs.write(path="/work/a.txt", content="from-root\n", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/m/b.txt", content="from-mount\n", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/m/run.sh",
                content="#!/bin/bash\ncat /work/a.txt\ncat m/b.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        ran = await fs.exec("/m/run.sh", cwd="/", authority=ANN)
        assert (ran.success, ran.exit_code) == (True, 0)
        assert ran.stdout == "from-root\nfrom-mount\n"
    finally:
        await fs.close()


async def test_the_refusals_of_a_stored_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every stored-file refusal returns the right kind, exit status, exact words, empty streams, and no machine."""
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    further_word = (
        "bad interpreter: a word after the shell's name on the #! line is not taken; "
        "set the option with set on the next line"
    )
    binary_msg = "cannot execute binary file: Exec format error"
    no_bit_msg = "Permission denied: the file does not carry the executable bit"

    fs = AsyncVirtualFileSystem(shell_budgets={"source_bytes": 1024})
    try:
        assert (await fs.set_posture("/", "none", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        assert (await fs.grant("/pub", "ann", "read", authority=SYSTEM)).success
        assert (await fs.grant("/listed", "ann", "list", authority=SYSTEM)).success
        assert (await fs.mkdir("/pub/dir", parents=True, authority=SYSTEM)).success
        assert (await fs.write(path="/hidden.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        assert (
            await fs.write(path="/listed/s.sh", content="echo hi\n", executable=True, parents=True, authority=SYSTEM)
        ).success

        # Missing path (named) and below-list path give identical 127 not_found.
        missing = await fs.exec("/pub/missing.sh", authority=ANN)
        below = await fs.exec("/hidden.sh", authority=ANN)
        for ans in (missing, below):
            assert (ans.success, ans.exit_code, ans.stdout, ans.stderr) == (False, 127, "", "")
            assert len(ans.errors) == 1 and ans.errors[0].kind == ErrorKind.not_found
        assert missing.errors[0].message == below.errors[0].message

        # At list -> permission_denied 126 without leaking the executable bit.
        at_list = await fs.exec("/listed/s.sh", authority=ANN)
        assert (at_list.success, at_list.exit_code, at_list.stdout, at_list.stderr) == (False, 126, "", "")
        assert len(at_list.errors) == 1 and at_list.errors[0].kind == ErrorKind.permission_denied
        assert "executable bit" not in (at_list.errors[0].message or "")

        # Anonymous below read -> unauthenticated 126, identical at existing and missing paths.
        anon_exist = await fs.exec("/hidden.sh", authority=ANON)
        anon_miss = await fs.exec("/nowhere.sh", authority=ANON)
        for ans in (anon_exist, anon_miss):
            assert (ans.success, ans.exit_code, ans.stdout, ans.stderr) == (False, 126, "", "")
            assert len(ans.errors) == 1 and ans.errors[0].kind == ErrorKind.unauthenticated
        assert anon_exist.errors[0].message == anon_miss.errors[0].message

        # Directory -> wrong_kind 126.
        on_dir = await fs.exec("/pub/dir", authority=ANN)
        assert (on_dir.success, on_dir.exit_code, on_dir.stdout, on_dir.stderr) == (False, 126, "", "")
        assert on_dir.errors[0].kind == ErrorKind.wrong_kind

        # File without bit, and file without bit longer than source_bytes -> permission_denied 126.
        assert (await fs.write(path="/pub/nobit.sh", content="echo hi\n", executable=False, authority=SYSTEM)).success
        assert (
            await fs.write(path="/pub/big_nobit.sh", content="x" * 2048, executable=False, authority=SYSTEM)
        ).success
        for path in ("/pub/nobit.sh", "/pub/big_nobit.sh"):
            ans = await fs.exec(path, authority=ANN)
            assert (ans.success, ans.exit_code, ans.stdout, ans.stderr) == (False, 126, "", "")
            assert ans.errors[0].kind == ErrorKind.permission_denied
            assert ans.errors[0].message == no_bit_msg

        # WebAssembly magic bytes (short -> 126 wrong_kind, long -> 137 budget_exhausted) and non-UTF-8 bytes.
        assert (
            await fs.write(path="/pub/mod.wasm", data=b"\x00asm\x01\x00\x00\x00", executable=True, authority=SYSTEM)
        ).success
        assert (
            await fs.write(
                path="/pub/big.wasm",
                data=b"\x00asm\x01\x00\x00\x00" + b"\x00" * 2048,
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(path="/pub/badutf8.bin", data=b"\xff\xfe\xfd", executable=True, authority=SYSTEM)
        ).success

        for path in ("/pub/mod.wasm", "/pub/badutf8.bin"):
            ans = await fs.exec(path, authority=ANN)
            assert (ans.success, ans.exit_code, ans.stdout, ans.stderr) == (False, 126, "", "")
            assert ans.errors[0].kind == ErrorKind.wrong_kind
            assert binary_msg in (ans.errors[0].message or "")

        big_wasm = await fs.exec("/pub/big.wasm", authority=ANN)
        assert (big_wasm.success, big_wasm.exit_code, big_wasm.stdout, big_wasm.stderr) == (False, 137, "", "")
        assert big_wasm.errors[0].kind == ErrorKind.budget_exhausted

        # Shebang refusal cases.
        shebang_cases: list[tuple[str, str, str]] = [
            ("py", "#!/usr/bin/python3\nprint(1)\n", "/usr/bin/python3: bad interpreter: No such file or directory"),
            ("env_py", "#!/usr/bin/env python3\nprint(1)\n", "python3: bad interpreter: No such file or directory"),
            (
                "bom_py",
                "\ufeff#!/usr/bin/python3\nprint(1)\n",
                "/usr/bin/python3: bad interpreter: No such file or directory",
            ),
            ("bash_e", "#!/bin/bash -e\necho hi\n", further_word),
            ("env_s_bash", "#!/usr/bin/env -S bash -e\necho hi\n", further_word),
            ("sh_u", "#!/bin/sh -u\necho hi\n", further_word),
            ("bash_dd", "#!/bin/bash --\necho hi\n", further_word),
            ("env_i_bash", "#!/usr/bin/env -i bash\necho hi\n", further_word),
            ("env_bash_e", "#!/usr/bin/env bash -e\necho hi\n", further_word),
            ("env_alone", "#!/usr/bin/env\necho hi\n", "/usr/bin/env: bad interpreter: No such file or directory"),
            (
                "env_flag_only",
                "#!/usr/bin/env -i\necho hi\n",
                "/usr/bin/env: bad interpreter: No such file or directory",
            ),
            ("rel_bash", "#!bash\necho hi\n", "bash: bad interpreter: No such file or directory"),
            ("dash", "#!/bin/dash\necho hi\n", "/bin/dash: bad interpreter: No such file or directory"),
            ("empty_sb", "#!\necho hi\n", "bad interpreter: the #! line names nothing"),
            ("blanks_sb", "#!  \t \necho hi\n", "bad interpreter: the #! line names nothing"),
            ("cr", "#!/bin/bash\r\necho hi\n", "/bin/bash\\x0d: bad interpreter: No such file or directory"),
            (
                "utf8_cut",
                "#!/" + "é" * 80 + "\necho hi\n",
                "/" + "é" * 63 + ": bad interpreter: No such file or directory",
            ),
            (
                "utf8_cut_mid",
                "#!/a" + "é" * 80 + "\necho hi\n",
                "/a" + "é" * 62 + ": bad interpreter: No such file or directory",
            ),
        ]
        for label, content, expected_msg in shebang_cases:
            path = f"/pub/sb_{label}.sh"
            assert (await fs.write(path=path, content=content, executable=True, authority=SYSTEM)).success
            ans = await fs.exec(path, authority=ANN)
            assert (ans.success, ans.exit_code, ans.stdout, ans.stderr) == (False, 126, "", ""), label
            assert ans.errors[0].kind == ErrorKind.wrong_kind, label
            assert expected_msg in (ans.errors[0].message or ""), (label, ans.errors[0].message)

        # First line of a megabyte (requires default 1 MiB source_bytes).
        big_fs = AsyncVirtualFileSystem(shell_budgets={"source_bytes": 2_000_000})
        try:
            mega_interp = "/" + "a" * 1_000_000
            assert (
                await big_fs.write(
                    path="/mega.sh", content=f"#!{mega_interp}\necho hi\n", executable=True, authority=SYSTEM
                )
            ).success
            mega = await big_fs.exec("/mega.sh", authority=ANN)
            assert (mega.success, mega.exit_code, mega.stdout, mega.stderr) == (False, 126, "", "")
            assert mega.errors[0].kind == ErrorKind.wrong_kind
            assert f"{'/' + 'a' * 126}: bad interpreter: No such file or directory" in (mega.errors[0].message or "")
        finally:
            await big_fs.close()

        assert machines == 0
    finally:
        await fs.close()


async def test_the_shapes_of_a_first_line_that_name_the_shell() -> None:
    """Every accepted shebang shape runs with spaces or tabs and behind a single BOM."""
    fs = AsyncVirtualFileSystem()
    try:
        headers = [
            "#!/bin/bash",
            "#!/bin/sh",
            "#!/usr/bin/env bash",
            "#!/usr/bin/env sh",
            "#! /usr/local/bin/bash",
            "#!\t/usr/local/bin/sh\t ",
            "#!/usr/bin/env\tbash  \t",
            "\ufeff#!/bin/bash",
            "\ufeff#!/usr/bin/env sh",
            "echo no-shebang",
        ]
        for idx, header in enumerate(headers):
            body = f"{header}\necho ok-{idx}\n"
            path = f"/s_{idx}.sh"
            assert (await fs.write(path=path, content=body, executable=True, authority=SYSTEM)).success
            ran = await fs.exec(path, authority=ANN)
            assert (ran.success, ran.exit_code) == (True, 0), (header, ran.stderr, ran.errors)
            assert f"ok-{idx}\n" in ran.stdout
    finally:
        await fs.close()


async def test_a_script_stored_as_bytes_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A UTF-8 bytes script runs via two reads, judged and logged; BOM bytes run; missing body is 126 wrong_kind."""
    seen_reads: list[ReadStep] = []

    @policy
    async def record_reads(step: ReadStep) -> Decision:
        seen_reads.append(step)
        return Decision.allow()

    storage_reads = 0

    class CountingStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            nonlocal storage_reads
            storage_reads += 1
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=CountingStorage(), policies=[record_reads])
    try:
        assert (
            await fs.write(path="/b.sh", data=b"#!/bin/bash\necho from-bytes\n", executable=True, authority=SYSTEM)
        ).success
        assert (
            await fs.write(
                path="/bom.sh",
                data=b"\xef\xbb\xbf#!/bin/bash\necho from-bom-bytes\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        storage_reads = 0
        seen_reads.clear()
        ran = await fs.exec("/b.sh", authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout) == (True, 0, "from-bytes\n")
        assert storage_reads == 2
        assert len(seen_reads) == 2
        assert seen_reads[0].columns == scripts_module.SCRIPT_TEXT_COLUMNS
        assert seen_reads[1].columns == scripts_module.SCRIPT_BYTES_COLUMNS
        assert seen_reads[0].via is None and seen_reads[1].via is None

        rows = await _fetch_call_rows(fs)
        exec_row = next(r for r in rows if r["verb"] == "exec" and r["path"] == "/b.sh")
        child_reads = [r for r in rows if r["parent_call_id"] == exec_row["call_id"] and r["verb"] == "read"]
        assert len(child_reads) == 2

        bom_ran = await fs.exec("/bom.sh", authority=ANN)
        assert (bom_ran.success, bom_ran.exit_code, bom_ran.stdout) == (True, 0, "from-bom-bytes\n")
    finally:
        await fs.close()

    # Storage doubles returning missing bodies, empty rows, or size_bytes=None over budget.
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    class CustomRowStorage(BindableStorage):
        def __init__(self, row_factory: Any) -> None:
            super().__init__(caps=frozenset({"read", "stat", "ls", "tree"}))
            self._factory = row_factory

        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            return self._factory(*args, **kwargs)

    # 1. Text row with content=None and size_bytes=5 -> wrong_kind 126.
    no_text = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[EntryRow(path=Path("/x.sh"), kind="file", executable=True, source="text", size_bytes=5)],
            )
        )
    )
    try:
        r = await no_text.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 126)
        assert r.errors[0].kind == ErrorKind.wrong_kind
        assert "cannot execute: the storage returned no body" in (r.errors[0].message or "")
    finally:
        await no_text.close()

    # 2. Bytes row with data=None and size_bytes=5 on second read -> wrong_kind 126.
    no_bytes = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[EntryRow(path=Path("/x.sh"), kind="file", executable=True, source="bytes", size_bytes=5)],
            )
        )
    )
    try:
        r = await no_bytes.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 126)
        assert r.errors[0].kind == ErrorKind.wrong_kind
        assert "cannot execute: the storage returned no body" in (r.errors[0].message or "")
    finally:
        await no_bytes.close()

    # 3. Empty rows on successful read -> wrong_kind 126.
    empty_rows = AsyncVirtualFileSystem(
        storage=CustomRowStorage(lambda *a, **kw: Rows[EntryRow](ops=("read",), rows=[]))
    )
    try:
        r = await empty_rows.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 126)
        assert r.errors[0].kind == ErrorKind.wrong_kind
    finally:
        await empty_rows.close()

    # 4. Row with size_bytes=None and content/data longer than source_bytes -> budget_exhausted 137.
    nosize_text = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow(
                        path=Path("/x.sh"),
                        kind="file",
                        executable=True,
                        source="text",
                        content="a" * 20,
                        size_bytes=None,
                    )
                ],
            )
        ),
        shell_budgets={"source_bytes": 10},
    )
    try:
        r = await nosize_text.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 137)
        assert r.errors[0].kind == ErrorKind.budget_exhausted
    finally:
        await nosize_text.close()

    nosize_bytes = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow(
                        path=Path("/x.sh"),
                        kind="file",
                        executable=True,
                        source="bytes",
                        data=b"a" * 20 if "data" in (kw.get("columns") or ()) else None,
                        size_bytes=None,
                    )
                ],
            )
        ),
        shell_budgets={"source_bytes": 10},
    )
    try:
        r = await nosize_bytes.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 137)
        assert r.errors[0].kind == ErrorKind.budget_exhausted
    finally:
        await nosize_bytes.close()

    # 4b. Short #! interpreter carrying a lone surrogate from a custom storage is sanitized and JSON-serializable.
    class EngineRangeRowStorage(CustomRowStorage):
        def traits(self) -> dict[str, str]:
            return {**super().traits(), "read_range": "engine"}

    surrogate_shebang = AsyncVirtualFileSystem(
        storage=EngineRangeRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[
                    EntryRow(
                        path=Path("/x.sh"),
                        kind="file",
                        executable=True,
                        source="text",
                        content="#!/usr/bin/py\ud800\n",
                        size_bytes=16,
                    )
                ],
            )
        )
    )
    try:
        r = await surrogate_shebang.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (False, 126)
        assert r.errors[0].kind == ErrorKind.wrong_kind
        assert "/usr/bin/py?: bad interpreter: No such file or directory" in (r.errors[0].message or "")
        assert r.model_dump_json()
    finally:
        await surrogate_shebang.close()

    assert machines == 0

    # 5. Row with content=None / data=None and size_bytes=0 is an empty script and exits 0.
    zero_text = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[EntryRow(path=Path("/x.sh"), kind="file", executable=True, source="text", size_bytes=0)],
            )
        )
    )
    try:
        r = await zero_text.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (True, 0)
    finally:
        await zero_text.close()

    zero_bytes = AsyncVirtualFileSystem(
        storage=CustomRowStorage(
            lambda *a, **kw: Rows[EntryRow](
                ops=("read",),
                rows=[EntryRow(path=Path("/x.sh"), kind="file", executable=True, source="bytes", size_bytes=0)],
            )
        )
    )
    try:
        r = await zero_bytes.exec("/x.sh", authority=ANN)
        assert (r.success, r.exit_code) == (True, 0)
    finally:
        await zero_bytes.close()


async def test_a_file_rewritten_between_the_two_reads_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rewriting bytes->text, clearing the bit, or deleting between the two reads stops with 126/127 and 0 machines."""
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    mode = "to_text"

    class RacingStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            res = await super().read(*args, **kwargs)
            cols = kwargs.get("columns") or frozenset()
            if "content" in cols:
                if mode == "to_text":
                    await super().write(
                        entries=[Entry(path=Path("/race.sh"), content="echo hi\n", executable=True)],
                        authority=SYSTEM,
                    )
                elif mode == "clear_bit":
                    await super().chmod(path=Path("/race.sh"), executable=False, authority=SYSTEM)
                elif mode == "delete":
                    await super().delete(path=Path("/race.sh"), authority=SYSTEM)
            return res

    storage = RacingStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        # Case 1: rewritten as text -> vfs.conflict 126.
        assert (await fs.write(path="/race.sh", data=b"echo hi\n", executable=True, authority=SYSTEM)).success
        mode = "to_text"
        r1 = await fs.exec("/race.sh", authority=ANN)
        assert (r1.success, r1.exit_code, r1.stdout, r1.stderr) == (False, 126, "", "")
        assert r1.errors[0].kind == ErrorKind.conflict

        # Case 2: bit cleared -> vfs.permission_denied 126.
        assert (await fs.write(path="/race.sh", data=b"echo hi\n", executable=True, authority=SYSTEM)).success
        mode = "clear_bit"
        r2 = await fs.exec("/race.sh", authority=ANN)
        assert (r2.success, r2.exit_code, r2.stdout, r2.stderr) == (False, 126, "", "")
        assert r2.errors[0].kind == ErrorKind.permission_denied

        # Case 3: deleted before second read -> vfs.not_found 127.
        assert (await fs.write(path="/race.sh", data=b"echo hi\n", executable=True, authority=SYSTEM)).success
        mode = "delete"
        r3 = await fs.exec("/race.sh", authority=ANN)
        assert (r3.success, r3.exit_code, r3.stdout, r3.stderr) == (False, 127, "", "")
        assert r3.errors[0].kind == ErrorKind.not_found

        assert machines == 0
    finally:
        await fs.close()


async def test_a_script_past_the_source_budget_is_137_and_is_not_fetched_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A script of 2*source_bytes asks range (0, source_bytes + 1), answers 137, and starts no machine."""
    ranges: list[Any] = []
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    class RangeSpy(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            ranges.append(kwargs.get("range"))
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=RangeSpy(), shell_budgets={"source_bytes": 512})
    try:
        assert (await fs.write(path="/long.sh", content="a" * 1024, executable=True, authority=SYSTEM)).success
        ranges.clear()
        ran = await fs.exec("/long.sh", authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout, ran.stderr) == (False, 137, "", "")
        assert ran.errors[0].kind == ErrorKind.budget_exhausted
        assert ranges == [(0, 513)]
        assert machines == 0
    finally:
        await fs.close()

    # Large source_bytes above MAX_READ_RANGE clamps range length to 2_147_483_647.
    huge_fs = AsyncVirtualFileSystem(storage=RangeSpy(), shell_budgets={"source_bytes": (1 << 63) - 1})
    try:
        assert (await huge_fs.write(path="/tiny.sh", content="echo ok\n", executable=True, authority=SYSTEM)).success
        ranges.clear()
        ran_huge = await huge_fs.exec("/tiny.sh", authority=ANN)
        assert (ran_huge.success, ran_huge.exit_code, ran_huge.stdout) == (True, 0, "ok\n")
        assert ranges == [(0, 2_147_483_647)]
    finally:
        await huge_fs.close()


async def test_a_script_that_does_not_parse_runs_nothing() -> None:
    """A script with a syntax error on the last line changes nothing and exits 2 with vfs.invalid.syntax."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/broken.sh",
                content="#!/bin/bash\necho hi > /touched.txt\nif true; then\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        ran = await fs.exec("/broken.sh", authority=ANN)
        assert (ran.success, ran.exit_code) == (False, 2)
        assert ran.errors[0].kind == ErrorKind.syntax
        assert not (await fs.stat(path="/touched.txt", authority=SYSTEM)).success
    finally:
        await fs.close()


async def test_a_script_the_shell_did_not_run_reads_its_status_from_the_table_of_exec() -> None:
    """Parse budget -> 137, refused construct -> 126, syntax error -> 2; stderr begins with the script's path."""
    tok_fs = AsyncVirtualFileSystem(shell_budgets={"tokens": 3})
    try:
        assert (
            await tok_fs.write(path="/tok.sh", content="echo one two three four\n", executable=True, authority=SYSTEM)
        ).success
        r_tok = await tok_fs.exec("/tok.sh", authority=ANN)
        assert (r_tok.success, r_tok.exit_code) == (False, 137)
        assert r_tok.errors[0].kind == ErrorKind.budget_exhausted
        assert r_tok.stderr.startswith("/tok.sh: ")
    finally:
        await tok_fs.close()

    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/src.sh", content="source /other\n", executable=True, authority=SYSTEM)).success
        r_src = await fs.exec("/src.sh", authority=ANN)
        assert (r_src.success, r_src.exit_code) == (False, 126)
        assert r_src.errors[0].kind == ErrorKind.unsupported
        assert r_src.stderr.startswith("/src.sh: ")

        assert (await fs.write(path="/syn.sh", content="echo )\n", executable=True, authority=SYSTEM)).success
        r_syn = await fs.exec("/syn.sh", authority=ANN)
        assert (r_syn.success, r_syn.exit_code) == (False, 2)
        assert r_syn.errors[0].kind == ErrorKind.syntax
        assert r_syn.stderr.startswith("/syn.sh: ")
    finally:
        await fs.close()


async def test_an_error_of_a_script_is_printed_under_its_path() -> None:
    """Runtime errors inside a script begin with its path and line number; the same text in cli begins with bash:."""
    fs = AsyncVirtualFileSystem()
    try:
        body = "#!/bin/bash\n# line 2\nnosuch\necho x >&3\ncd /nowhere\n"
        assert (
            await fs.write(path="/work/s.sh", content=body, parents=True, executable=True, authority=SYSTEM)
        ).success

        ran = await fs.exec("/work/s.sh", authority=ANN)
        assert ran.success is True
        lines = ran.stderr.splitlines()
        assert len(lines) == 3
        assert lines[0].startswith("/work/s.sh: line 3:")
        assert lines[1].startswith("/work/s.sh: line 4:")
        assert lines[2].startswith("/work/s.sh: line 5:")

        cli_ran = await fs.cli(body, authority=ANN)
        cli_lines = cli_ran.stderr.splitlines()
        assert len(cli_lines) == 3
        assert all(line.startswith("bash: line ") for line in cli_lines)
    finally:
        await fs.close()


async def test_a_script_that_exits_three_is_a_successful_call() -> None:
    """A script exiting 3 succeeds with exit_code=3, pipeline statuses kept, and no fatal error."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/three.sh",
                content="#!/bin/bash\nfalse | true\nexit 3\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        ran = await fs.exec("/three.sh", authority=ANN)
        assert (ran.success, ran.exit_code) == (True, 3)
        assert ran.statuses == ((1, 0), (3,))
        assert ran.failures == []
        assert ran.fuel_used > 0
    finally:
        await fs.close()


async def test_an_empty_script_exits_zero() -> None:
    """Both an empty text file and an empty bytes file with the bit exit 0."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/empty_text.sh", content="", executable=True, authority=SYSTEM)).success
        assert (await fs.write(path="/empty_bytes.sh", data=b"", executable=True, authority=SYSTEM)).success

        r1 = await fs.exec("/empty_text.sh", authority=ANN)
        r2 = await fs.exec("/empty_bytes.sh", authority=ANN)
        assert (r1.success, r1.exit_code, r1.stdout, r1.stderr) == (True, 0, "", "")
        assert (r2.success, r2.exit_code, r2.stdout, r2.stderr) == (True, 0, "", "")
    finally:
        await fs.close()


async def test_a_cwd_that_does_not_exist_starts_the_script() -> None:
    """A non-existent cwd starts the script; pwd prints it and relative cat reports No such file or directory."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/cwd.sh",
                content="#!/bin/bash\npwd\ncat missing.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        ran = await fs.exec("/cwd.sh", cwd="/does/not/exist", authority=ANN)
        assert (ran.success, ran.exit_code) == (True, 1)
        assert ran.stdout == "/does/not/exist\n"
        assert "No such file or directory" in ran.stderr
    finally:
        await fs.close()


async def test_a_call_sent_twice_runs_twice() -> None:
    """A script that appends one line produces two lines when called twice."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/append.sh",
                content="#!/bin/bash\necho tick >> /log.txt\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (await fs.exec("/append.sh", authority=ANN)).exit_code == 0
        assert (await fs.exec("/append.sh", authority=ANN)).exit_code == 0
        assert (await fs.read(path="/log.txt", authority=SYSTEM)).rows[0].content == "tick\ntick\n"
    finally:
        await fs.close()


async def test_the_environment_of_a_script() -> None:
    """env=None uses ENVIRONMENT; a mapping is exact plus PWD=cwd; through a session TMPDIR is added unless provided."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.mkdir("/work", authority=SYSTEM)).success
        assert (
            await fs.write(
                path="/env.sh",
                content="#!/bin/bash\nprintenv | sort\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        # env=None -> ENVIRONMENT + PWD.
        r_none = await fs.exec("/env.sh", cwd="/work", authority=ANN)
        assert (r_none.success, r_none.exit_code) == (True, 0)
        lines_none = dict(line.split("=", 1) for line in r_none.stdout.splitlines())
        assert lines_none["HOME"] == "/home/ann"
        assert lines_none["PATH"] == "/bin"
        assert lines_none["PWD"] == "/work"

        # Mapping -> exact variables + the caller's HOME + PWD (replacing any mapping PWD).
        r_map = await fs.exec("/env.sh", cwd="/work", env={"FOO": "bar", "PWD": "/wrong"}, authority=ANN)
        assert (r_map.success, r_map.exit_code) == (True, 0)
        assert r_map.stdout.splitlines() == ["FOO=bar", "HOME=/home/ann", "PWD=/work"]

        # Through a session: adds TMPDIR unless mapping names one; env=None does NOT inherit session's exported vars.
        sess = await fs.session("s-env", principal="ann")
        assert (await sess.cli("export A=1")).success
        assert sess.temp_path is not None

        r_sess_map = await sess.exec("/env.sh", cwd="/work", env={"FOO": "bar"})
        assert (r_sess_map.success, r_sess_map.exit_code) == (True, 0)
        assert r_sess_map.stdout.splitlines() == ["FOO=bar", "HOME=/home/ann", "PWD=/work", f"TMPDIR={sess.temp_path}"]

        r_sess_custom = await sess.exec("/env.sh", cwd="/work", env={"FOO": "bar", "TMPDIR": "/custom"})
        assert (r_sess_custom.success, r_sess_custom.exit_code) == (True, 0)
        assert r_sess_custom.stdout.splitlines() == ["FOO=bar", "HOME=/home/ann", "PWD=/work", "TMPDIR=/custom"]

        r_sess_none = await sess.exec("/env.sh", cwd="/work")
        assert (r_sess_none.success, r_sess_none.exit_code) == (True, 0)
        sess_none_env = dict(line.split("=", 1) for line in r_sess_none.stdout.splitlines())
        assert "A" not in sess_none_env
        assert sess_none_env["TMPDIR"] == sess.temp_path
    finally:
        await fs.close()


async def test_the_system_runs_no_script() -> None:
    """Calling exec of a stored script as the system actor answers invalid (2) with zero storage calls."""
    calls: list[str] = []

    class SpyStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            calls.append("read")
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=SpyStorage())
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        calls.clear()
        ran = await fs.exec("/s.sh", authority=SYSTEM)
        assert (ran.success, ran.exit_code, ran.stdout, ran.stderr) == (False, 2, "", "")
        assert ran.errors[0].kind == ErrorKind.invalid
        assert host_module._SYSTEM_ACTOR_DETAIL in (ran.errors[0].message or "")
        assert calls == []
    finally:
        await fs.close()


async def test_arguments_for_a_stored_file_are_invalid() -> None:
    """Passing arguments={} or arguments={'k': 1} to a stored file answers invalid (2) with zero storage calls."""
    calls: list[str] = []

    class SpyStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            calls.append("read")
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=SpyStorage())
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        calls.clear()
        for payload in ({}, {"x": 1}):
            ran = await fs.exec("/s.sh", arguments=payload, authority=ANN)
            assert (ran.success, ran.exit_code, ran.stdout, ran.stderr) == (False, 2, "", "")
            assert ran.errors[0].kind == ErrorKind.invalid
        assert calls == []
    finally:
        await fs.close()


async def test_words_and_environment_past_the_input_budget_are_137_and_nothing_is_read_or_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Words plus environment past TOOL_INPUT_BYTES answer budget_exhausted (137) with no read and no machine."""
    calls: list[str] = []
    machines = 0
    ext = extension()
    real_machine = ext.ShellMachine

    def spy_machine(*args: Any, **kwargs: Any) -> Any:
        nonlocal machines
        machines += 1
        return real_machine(*args, **kwargs)

    monkeypatch.setattr(ext, "ShellMachine", spy_machine)

    class SpyStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            calls.append("read")
            return await super().read(*args, **kwargs)

    half = TOOL_INPUT_BYTES // 2
    fs = AsyncVirtualFileSystem(storage=SpyStorage())
    try:
        assert (await fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        calls.clear()
        ran = await fs.exec("/s.sh", ["y" * half], env={"A": "z" * (TOOL_INPUT_BYTES - half)}, authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout, ran.stderr) == (False, 137, "", "")
        assert ran.errors[0].kind == ErrorKind.budget_exhausted
        assert ran.errors[0].message.endswith(f"/s.sh: input exceeds {TOOL_INPUT_BYTES} bytes")
        assert (calls, machines) == ([], 0)
    finally:
        await fs.close()


async def test_the_input_budget_of_a_script_counts_utf8_bytes_of_words_names_and_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Words, names and values are counted in UTF-8 bytes: at the budget the script runs, one byte past it is 137."""
    monkeypatch.setattr(base_module, "TOOL_INPUT_BYTES", 10)
    fs = AsyncVirtualFileSystem()
    try:
        assert (await fs.write(path="/s.sh", content='echo "$1$A"\n', executable=True, authority=SYSTEM)).success
        at_budget = await fs.exec("/s.sh", ["éé"], env={"A": "xyzw", "B": ""}, authority=ANN)
        assert (at_budget.exit_code, at_budget.stdout) == (0, "ééxyzw\n")
        past = await fs.exec("/s.sh", ["éé"], env={"A": "xyzwv", "B": ""}, authority=ANN)
        assert (past.exit_code, past.errors[0].kind) == (137, ErrorKind.budget_exhausted)
        assert past.errors[0].message.endswith("/s.sh: input exceeds 10 bytes")
        no_env = await fs.exec("/s.sh", ["é" * 5], authority=ANN)
        assert no_env.exit_code == 0
        past_words = await fs.exec("/s.sh", ["é" * 5, "x"], authority=ANN)
        assert past_words.exit_code == 137
    finally:
        await fs.close()


async def test_the_depth_of_exec_is_counted_apart_from_the_hops() -> None:
    """hop_budget=1 lets a script cat, ls, test -f, and redirect; depth is 1 inside and 0 after; budget=0 refuses."""
    seen_depths: list[int] = []
    storage_reads = 0

    class DepthSpy(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            nonlocal storage_reads
            storage_reads += 1
            seen_depths.append(current_exec_depth())
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(storage=DepthSpy(), hop_budget=1)
    try:
        assert (await fs.write(path="/f.txt", content="hello\n", authority=SYSTEM)).success
        script = (
            "#!/bin/bash\n"
            "cat /f.txt\n"
            "ls / | grep -q f.txt && echo listed\n"
            "[ -f /f.txt ] && echo exists\n"
            "echo x > /out.txt\n"
        )
        assert (await fs.write(path="/s.sh", content=script, executable=True, authority=SYSTEM)).success

        assert current_exec_depth() == 0
        for _ in range(3):
            seen_depths.clear()
            ran = await fs.exec("/s.sh", authority=ANN)
            assert (ran.success, ran.exit_code) == (True, 0), ran.stderr
            assert ran.stdout == "hello\nlisted\nexists\n"
            assert seen_depths and all(d == 1 for d in seen_depths)
            assert current_exec_depth() == 0
        assert (await fs.read(path="/out.txt", authority=SYSTEM)).rows[0].content == "x\n"

        # Entered at depth == hop_budget -> 137 with zero storage calls.
        storage_reads = 0
        with exec_depth():
            refused_depth = await fs.exec("/s.sh", authority=ANN)
        assert (refused_depth.success, refused_depth.exit_code, refused_depth.stdout, refused_depth.stderr) == (
            False,
            137,
            "",
            "",
        )
        assert refused_depth.errors[0].kind == ErrorKind.budget_exhausted
        assert storage_reads == 0
    finally:
        await fs.close()

    # hop_budget=0 refuses the first call with 137.
    zero_fs = AsyncVirtualFileSystem(hop_budget=0)
    try:
        assert (await zero_fs.write(path="/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        r0 = await zero_fs.exec("/s.sh", authority=ANN)
        assert (r0.success, r0.exit_code) == (False, 137)
        assert r0.errors[0].kind == ErrorKind.budget_exhausted
    finally:
        await zero_fs.close()


async def test_a_line_run_on_a_file_system_is_bounded_by_its_hop_budget() -> None:
    """``run_line`` on a file system stops ``bash FILE`` at that file system's ``hop_budget``, as ``cli`` does."""
    for budget in (3, 0):
        fs = AsyncVirtualFileSystem(hop_budget=budget, log=False)
        try:
            assert fs.hop_budget() == budget
            recursive = "echo x\nbash /w/r.sh\n"
            assert (await fs.write(path="/w/r.sh", content=recursive, parents=True, authority=SYSTEM)).success
            through_cli = await fs.cli("bash /w/r.sh", authority=ANN)
            through_line = await run_line(fs, "bash /w/r.sh", ANN)
            for ran in (through_cli, through_line):
                assert (ran.exit_code, ran.stdout) == (137, "x\n" * budget), ran.stderr
                assert f"budget of {budget}" in ran.stderr
        finally:
            await fs.close()


async def test_a_script_of_a_bare_line_takes_no_place_of_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    """``bash FILE`` under ``run_line`` takes no place of ``lines``; under ``cli`` it shares the one its line holds."""
    asked: list[asyncio.Semaphore | None] = []
    real = host_module._line_run

    async def spy(*args: Any, **kwargs: Any) -> Any:
        asked.append(kwargs["turns"])
        return await real(*args, **kwargs)

    monkeypatch.setattr(host_module, "_line_run", spy)
    fs = AsyncVirtualFileSystem(log=False)
    try:
        assert (await fs.write(path="/w/s.sh", content="echo in\n", parents=True, authority=SYSTEM)).success
        given = asyncio.Semaphore(1)
        for ran in (
            await run_line(fs, "bash /w/s.sh", ANN),
            await run_line(fs, "bash /w/s.sh", ANN, turns=given),
            await fs.cli("bash /w/s.sh", authority=ANN),
        ):
            assert (ran.exit_code, ran.stdout) == (0, "in\n"), ran.stderr
        shared = fs._lines.turns
        assert asked == [None, None, given, None, shared, shared]
    finally:
        await fs.close()


async def test_a_script_run_counts_the_statements_of_one_read() -> None:
    """For a named caller on a warm storage, exec issues one read's three statements and the line's three."""
    storage = InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        assert (await fs.write(path="/warm.txt", content="w\n", authority=SYSTEM)).success
        assert (await fs.write(path="/noop.sh", content="#!/bin/bash\n:\n", executable=True, authority=SYSTEM)).success
        # Warm the ranged read path once (first ranged read of a process may issue SQLite PRAGMA/ANALYZE statements).
        assert (
            await fs.read(path="/warm.txt", columns=scripts_module.SCRIPT_TEXT_COLUMNS, range=(0, 10), authority=ANN)
        ).success

        stmts = recorded_statements(storage)
        ran = await fs.exec("/noop.sh", authority=ANN)
        assert (ran.success, ran.exit_code) == (True, 0)
        # The script's line asks the rights of every word once, as every named caller's line does.
        assert len(stmts.verbs()) == 6, stmts.verbs()
    finally:
        await fs.close()


async def test_a_script_takes_a_place_of_lines_and_runs_under_the_budgets_of_the_file_system() -> None:
    """verb_calls=3 stops a four-verb script with 137; lines=1 held by a waiting line makes a script end 124."""
    vc_fs = AsyncVirtualFileSystem(shell_budgets={"verb_calls": 3})
    try:
        assert (
            await vc_fs.write(
                path="/four.sh",
                content="#!/bin/bash\ntouch /a\ntouch /b\ntouch /c\ntouch /d\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        r_vc = await vc_fs.exec("/four.sh", authority=ANN)
        assert (r_vc.success, r_vc.exit_code) == (False, 137)
        assert r_vc.errors[-1].kind == ErrorKind.budget_exhausted
        assert r_vc.stderr.startswith("/four.sh: the line stopped at its verb_calls budget of 3")
    finally:
        await vc_fs.close()

    # lines=1 held by a waiting line with a long deadline: script waits for the place and times out 124.
    entered = asyncio.Event()
    release = asyncio.Event()

    class BlockingStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            entered.set()
            await release.wait()
            return await super().read(*args, **kwargs)

    wait_fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1, "deadline_ms": 80})
    try:
        await wait_fs.add_mount(BlockingStorage(name="hold"), "/hold", authority=SYSTEM)
        assert (await wait_fs.write(path="/hold/x", content="x", authority=SYSTEM)).success
        assert (await wait_fs.write(path="/wait.sh", content="echo ok\n", executable=True, authority=SYSTEM)).success

        holder = asyncio.create_task(
            run_line(
                wait_fs,
                "cat /hold/x",
                ANN,
                turns=wait_fs._lines.turns,
                deadline=Deadline.after(30.0),
            )
        )
        await entered.wait()
        try:
            r_wait = await wait_fs.exec("/wait.sh", authority=ANN)
            assert (r_wait.success, r_wait.exit_code) == (False, 124)
            assert r_wait.errors[0].kind == ErrorKind.timeout
        finally:
            release.set()
            await holder
    finally:
        await wait_fs.close()


async def test_a_mount_that_masks_exec_runs_no_script() -> None:
    """A mount with deny_ops={'exec'} refuses scripts with vfs.unsupported (126)."""
    fs = AsyncVirtualFileSystem()
    try:
        await fs.add_mount(InMemoryStorage(name="noexec"), "/noexec", deny_ops={"exec"}, authority=SYSTEM)
        assert (await fs.write(path="/noexec/s.sh", content="echo hi\n", executable=True, authority=SYSTEM)).success
        ran = await fs.exec("/noexec/s.sh", authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout, ran.stderr) == (False, 126, "", "")
        assert ran.errors[0].kind == ErrorKind.unsupported
        assert str(ran.errors[0].path) == "/noexec"
    finally:
        await fs.close()


async def test_a_storage_that_declares_exec_is_still_handed_the_call() -> None:
    """A storage declaring exec is dispatched directly without kernel script reading."""
    fs = AsyncVirtualFileSystem()
    try:
        runner = RunnerStorage(answer=Run(ops=("exec",), stdout="runner-out\n", exit_code=0))
        await fs.add_mount(runner, "/tools", authority=SYSTEM)
        ran = await fs.exec("/tools/mytool", ["x"], authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout) == (True, 0, "runner-out\n")
        assert len(runner.calls) == 1
    finally:
        await fs.close()


async def test_capabilities_hold_exec_where_a_mount_serves_read() -> None:
    """capabilities() holds exec where a mount serves read and does not mask it, and where the root does not."""
    default_fs = AsyncVirtualFileSystem()
    assert "exec" in default_fs.capabilities()
    await default_fs.close()

    masked_root = AsyncVirtualFileSystem(deny_ops={"exec"})
    assert "exec" not in masked_root.capabilities()
    await masked_root.add_mount(InMemoryStorage(name="m"), "/m", authority=SYSTEM)
    assert "exec" in masked_root.capabilities()
    await masked_root.close()

    # A root that serves no read still holds exec, for the words vfs ships in /bin.
    no_read = AsyncVirtualFileSystem(storage=BindableStorage(caps=frozenset({"search"})))
    assert "exec" in no_read.capabilities()
    await no_read.close()


async def test_a_deleted_script_runs_from_its_trash_path() -> None:
    """A deleted script runs at /trash/<path> keeping its executable bit."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(path="/bye.sh", content="#!/bin/bash\necho from-trash\n", executable=True, authority=SYSTEM)
        ).success
        assert (await fs.delete(path="/bye.sh", authority=SYSTEM)).success

        ran = await fs.exec("/trash/bye.sh", authority=ANN)
        assert (ran.success, ran.exit_code, ran.stdout) == (True, 0, "from-trash\n")
    finally:
        await fs.close()


async def test_a_change_to_the_file_does_not_reach_the_running_script() -> None:
    """Overwriting a script while it runs never changes the text already running."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(
                path="/self.sh",
                content="#!/bin/bash\necho '#!/bin/bash\necho AFTER' > /self.sh\necho BEFORE\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        first = await fs.exec("/self.sh", authority=ANN)
        assert (first.success, first.exit_code, first.stdout) == (True, 0, "BEFORE\n")
        second = await fs.exec("/self.sh", authority=ANN)
        assert (second.success, second.exit_code, second.stdout) == (True, 0, "AFTER\n")
    finally:
        await fs.close()


async def test_every_face_runs_a_script() -> None:
    """All four faces (async kernel, sync kernel, async session, sync session) run a script and return a Run."""
    fs = AsyncVirtualFileSystem()
    try:
        assert (
            await fs.write(path="/hi.sh", content='#!/bin/bash\necho "hi $1"\n', executable=True, authority=SYSTEM)
        ).success
        r_async = await fs.exec("/hi.sh", ["async"], authority=ANN)
        sess = await fs.session("s-face", principal="ann")
        r_asess = await sess.exec("/hi.sh", ["asess"])
        assert type(r_async) is Run and (r_async.success, r_async.stdout) == (True, "hi async\n")
        assert type(r_asess) is Run and (r_asess.success, r_asess.stdout) == (True, "hi asess\n")
    finally:
        await fs.close()

    def _run_sync() -> tuple[Run, Run]:
        with VirtualFileSystem() as sfs:
            assert sfs.write(
                path="/hi.sh", content='#!/bin/bash\necho "hi $1"\n', executable=True, authority=SYSTEM
            ).success
            r_sync = sfs.exec("/hi.sh", ["sync"], authority=ANN)
            ssess = sfs.session("s-face-sync", principal="ann")
            r_ssess = ssess.exec("/hi.sh", ["ssess"])
            return r_sync, r_ssess

    r_sync, r_ssess = await asyncio.to_thread(_run_sync)
    assert type(r_sync) is Run and (r_sync.success, r_sync.stdout) == (True, "hi sync\n")
    assert type(r_ssess) is Run and (r_ssess.success, r_ssess.stdout) == (True, "hi ssess\n")


async def test_each_script_a_line_starts_has_the_lines_ceilings_and_a_count_of_its_own() -> None:
    """Two scripts under a lowered verb_calls make what one line under it cannot, and neither passes the ceiling."""
    written: list[str] = []

    @policy
    async def note_writes(step: Mutation) -> Decision:
        written.append(step.verb)
        return Decision.allow()

    fs = AsyncVirtualFileSystem()
    try:
        three = 'for i in 1 2 3; do echo x > "/$1$i"; done\n'
        nine = 'for i in 1 2 3 4 5 6 7 8 9; do echo x > "/$1$i"; done\n'
        for path, script in (("/three.sh", three), ("/nine.sh", nine)):
            assert (await fs.write(path=path, content=script, executable=True, authority=SYSTEM)).success
        fs.add_policy(note_writes)

        async def under_ten(line: str) -> tuple[int, int]:
            written.clear()
            ran = await fs.cli(line, limits={"verb_calls": 10}, authority=ANN)
            return ran.exit_code or 0, len(written)

        assert await under_ten("/three.sh a; /three.sh b") == (0, 6)
        assert await under_ten("bash /three.sh c; bash /three.sh d") == (0, 6)
        status, made = await under_ten('for n in e f; do for i in 1 2 3; do echo x > "/$n$i"; done; done')
        assert (status, made < 6) == (137, True)
        status, made = await under_ten("/nine.sh g")
        assert (status, made < 9) == (137, True)
    finally:
        await fs.close()


async def test_a_script_started_inside_a_running_line_takes_no_place_of_lines_and_the_lower_budgets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Inside a running line, exec takes no second place, inherits lower ceilings, and obeys a sooner deadline."""
    nested_results: list[Run] = []
    target_script = "/ok.sh"
    expire_outer = False

    class HookStorage(InMemoryStorage):
        async def read(self, *args: Any, **kwargs: Any) -> Rows[Any]:
            if expire_outer:
                active = host_module.active_line_budget()
                assert active is not None and active.deadline.at is not None
                past = active.deadline.at + 1.0
                real_mono = deadline_module.monotonic
                monkeypatch.setattr(deadline_module, "monotonic", lambda: past)
                try:
                    nested_results.append(await fs.exec(target_script, authority=ANN))
                finally:
                    monkeypatch.setattr(deadline_module, "monotonic", real_mono)
            else:
                nested_results.append(await fs.exec(target_script, authority=ANN))
            return await super().read(*args, **kwargs)

    fs = AsyncVirtualFileSystem(shell_budgets={"lines": 1, "verb_calls": 50, "source_bytes": 4096})
    try:
        await fs.add_mount(HookStorage(name="hook"), "/hook", authority=SYSTEM)
        assert (await fs.write(path="/hook/x", content="hooked\n", authority=SYSTEM)).success
        assert (
            await fs.write(path="/ok.sh", content="#!/bin/bash\necho inner-ok\n", executable=True, authority=SYSTEM)
        ).success
        assert (
            await fs.write(
                path="/four.sh",
                content="#!/bin/bash\ntouch /v1\ntouch /v2\ntouch /v3\ntouch /v4\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success
        assert (
            await fs.write(
                path="/medium.sh",
                content="#!/bin/bash\n" + "# " + "x" * 200 + "\necho ok\n",
                executable=True,
                authority=SYSTEM,
            )
        ).success

        # 1. lines=1: script inside running line runs without waiting for a second place.
        nested_results.clear()
        target_script = "/ok.sh"
        outer1 = await fs.cli("cat /hook/x", authority=ANN)
        assert (outer1.success, outer1.stdout) == (True, "hooked\n")
        assert len(nested_results) == 1
        assert (nested_results[0].success, nested_results[0].exit_code, nested_results[0].stdout) == (
            True,
            0,
            "inner-ok\n",
        )

        # 2. Lowered verb_calls=3 inside the outer line -> four-verb script ends 137.
        nested_results.clear()
        target_script = "/four.sh"
        outer2 = await fs.cli("cat /hook/x", limits={"verb_calls": 3}, authority=ANN)
        assert outer2.success is True
        assert len(nested_results) == 1
        assert (nested_results[0].success, nested_results[0].exit_code) == (False, 137)
        assert nested_results[0].errors[-1].kind == ErrorKind.budget_exhausted

        # 3. Lowered source_bytes inside the outer line -> medium script ends 137 before starting machine.
        nested_results.clear()
        target_script = "/medium.sh"
        outer3 = await fs.cli("cat /hook/x", limits={"source_bytes": 50}, authority=ANN)
        assert outer3.success is True
        assert len(nested_results) == 1
        assert (nested_results[0].success, nested_results[0].exit_code) == (False, 137)
        assert nested_results[0].errors[0].kind == ErrorKind.budget_exhausted

        # 4. Outer line whose deadline has passed -> inner script ends 124.
        nested_results.clear()
        target_script = "/ok.sh"
        expire_outer = True
        outer4 = await fs.cli("cat /hook/x", limits={"deadline_ms": 5000}, authority=ANN)
        assert outer4.success is True
        assert len(nested_results) == 1
        assert (nested_results[0].success, nested_results[0].exit_code) == (False, 124)
        assert nested_results[0].errors[0].kind == ErrorKind.timeout
    finally:
        await fs.close()
