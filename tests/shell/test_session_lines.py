"""A line run through a session is one of the session's calls: what it shows is remembered, what it changes held.

Each line is a new shell that starts where the session's last line ended, with what that line had
exported. Every count is of stamps stored, of statements sent, of rows read back and of warnings
kept, and none reads a clock.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any

import pytest

from tests.support.kernel_store import START, Gate, statements_of
from vfs import decisions
from vfs.authority import Authority, Principal
from vfs.base import AsyncVirtualFileSystem
from vfs.kernel_store.store import KernelStoreUnavailable
from vfs.kernel_store.turns import STATE_TURN_REMOVED, TURN_REMOVED
from vfs.native import extension
from vfs.paths import MAX_PATH_LENGTH
from vfs.results import ErrorKind, SavedStream, Severity, classified
from vfs.shell.host import ENVIRONMENT, HOST_SET, START_STATE
from vfs.storage.backends.database import seams
from vfs.storage.backends.memory import InMemoryStorage
from vfs.turns import NO_TURN, ShellState, decode_shell_state

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from vfs.session import AsyncSession

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
SED = "sed -i s/first/mine/ /a.md"


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem(storage=InMemoryStorage(), log=False)
    written = await kernel.write(path="/a.md", content="first\n", authority=SYSTEM)
    assert written.success
    yield kernel
    await kernel.close()


@pytest.fixture
async def session(fs: AsyncVirtualFileSystem) -> AsyncSession:
    return await fs.session("thread-7", principal="ann")


async def rival(fs: AsyncVirtualFileSystem, content: str = "theirs, first\n") -> None:
    assert (await fs.write(path="/a.md", content=content, authority=SYSTEM)).success


async def body(fs: AsyncVirtualFileSystem, path: str = "/a.md") -> str | None:
    read = await fs.read(path, authority=SYSTEM)
    return read.rows[0].content if read.success else None


async def stamped(fs: AsyncVirtualFileSystem) -> list[str]:
    """The path of every stamp stored, once everything that waits is stored."""
    store = fs._kernel_store
    await store.drain()
    if not await store.keeps_records():
        return []
    stamps = store.tables.stamps
    rows = await store.query(lambda transaction: transaction.execute(stamps.select().order_by(stamps.c.path)))
    return [row.path for row in rows]


async def test_a_cat_in_one_line_and_a_redirect_in_the_next_are_one_guarded_write(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    shown = await session.cli("cat /a.md")
    await rival(fs)

    refused = await session.cli("echo mine > /a.md")

    assert (shown.stdout, shown.exit_code) == ("first\n", 0)
    assert refused.exit_code != 0 and "Invalid argument" in refused.stderr
    assert await body(fs) == "theirs, first\n"
    kept = [(error.kind, str(error.path), error.severity) for error in refused.errors]
    assert kept == [(ErrorKind.changed, "/a.md", Severity.warning)]
    assert "Read it again, then make the change." in str(refused)
    again = await session.cli("cat /a.md > /dev/null; echo mine > /a.md")
    assert (again.exit_code, again.errors) == (0, []) and await body(fs) == "mine\n"


async def test_a_sed_in_a_later_line_reads_the_file_itself_and_is_held_to_that_read(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """A ``sed -i`` asks for a read before its write, so it changes the file as that read showed it."""
    await session.cli("cat /a.md")
    await rival(fs)

    edited = await session.cli(SED)

    assert (edited.exit_code, edited.errors) == (0, [])
    assert await body(fs) == "theirs, mine\n"


async def test_a_line_of_cat_then_sed_is_not_refused_for_its_own_read(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    run = await session.cli(f"cat /a.md; {SED}; cat /a.md; sed -i s/mine/more/ /a.md")

    assert (run.exit_code, run.stdout, run.errors) == (0, "first\nmine\n", [])
    assert await body(fs) == "more\n"


async def test_an_mv_and_an_rm_in_a_line_are_held_to_what_a_cat_showed(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.cli("cat /a.md")
    await rival(fs)

    moved = await session.cli("mv /a.md /b.md")
    removed = await session.cli("rm /a.md")

    assert moved.exit_code != 0 and removed.exit_code != 0
    assert [[error.kind for error in run.errors] for run in (moved, removed)] == [[ErrorKind.changed]] * 2
    assert (await body(fs), await body(fs, "/b.md")) == ("theirs, first\n", None)


async def test_an_ls_and_a_grep_in_a_line_leave_no_stamp(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    run = await session.cli("ls /; grep -r first /; test -f /a.md; stat /a.md > /dev/null")
    await rival(fs)

    assert run.exit_code == 0 and "/a.md" in run.stdout
    assert await stamped(fs) == []
    assert (await session.cli(SED)).exit_code == 0
    assert await body(fs) == "theirs, mine\n"


async def test_a_redirect_then_an_append_then_a_redirect_is_never_refused(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    first = await session.cli("echo one > /g.md; echo two >> /g.md; cat /g.md; echo three > /g.md")
    assert (await fs.write(path="/g.md", content="theirs\n", append=True, authority=SYSTEM)).success

    second = await session.cli("echo four >> /g.md; echo five >> /g.md")

    assert (first.exit_code, first.stdout, first.errors) == (0, "one\ntwo\n", [])
    assert (second.exit_code, second.errors) == (0, [])
    assert await body(fs, "/g.md") == "three\ntheirs\nfour\nfive\n"


async def test_a_bare_line_leaves_no_stamp_and_is_not_held(fs: AsyncVirtualFileSystem) -> None:
    shown = await fs.cli("cat /a.md", authority=ANN)
    await rival(fs)

    landed = await fs.cli(SED, authority=ANN)

    assert (shown.stdout, landed.exit_code, landed.errors) == ("first\n", 0, [])
    assert await body(fs) == "theirs, mine\n"
    assert await stamped(fs) == []


async def test_a_line_through_a_handle_with_the_guard_off_is_not_held_and_still_leaves_stamps(
    fs: AsyncVirtualFileSystem,
) -> None:
    unheld = await fs.session("thread-7", principal="ann", write_guard=False)
    await unheld.cli("cat /a.md")
    await rival(fs)

    landed = await unheld.cli(SED)

    assert (landed.exit_code, landed.errors) == (0, [])
    assert await body(fs) == "theirs, mine\n" and await stamped(fs) == ["/a.md"]


# ---------------------------------------------------------------------------
# What a session keeps of its shell
# ---------------------------------------------------------------------------

STATE_CEILING = 7 * extension().SHELL_ENV_BYTES + 2 * MAX_PATH_LENGTH + 19
NOT_KEPT = "the shell's directory and variables were not kept: the session is not stored"
UNREADABLE = "the shell's stored directory and variables could not be read; vfs wrote them, so report this"


@pytest.fixture
async def notes(fs: AsyncVirtualFileSystem) -> None:
    for directory in ("/notes", "/other"):
        assert (await fs.mkdir(directory, authority=SYSTEM)).success


async def states(fs: AsyncVirtualFileSystem) -> dict[int, str]:
    """The text each turn row of the kernel's store keeps of a shell, by the row's number."""
    store = fs._kernel_store
    if not await store.keeps_records():
        return {}
    turns = store.tables.session_turns
    rows = await store.query(lambda transaction: transaction.execute(turns.select().order_by(turns.c.number)))
    return {row.number: row.shell_state for row in rows if row.shell_state is not None}


async def printed(session: AsyncSession, line: str, **options: Any) -> str:
    run = await session.cli(line, **options)
    assert run.exit_code == 0, run
    return run.stdout


def words(sent: list[Any]) -> list[str]:
    return [item.sql.split()[0] for item in sent if not item.sql.startswith("BEGIN")]


def test_the_host_sets_two_variables_and_a_session_with_no_state_starts_at_the_root() -> None:
    assert frozenset({"PWD", "TMPDIR"}) == HOST_SET
    assert ShellState("/", tuple(sorted(ENVIRONMENT))) == START_STATE


@pytest.mark.usefixtures("notes")
async def test_a_line_starts_where_the_last_line_ended(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    assert await printed(session, "pwd") == "/\n"

    assert await printed(session, "cd /notes; pwd") == "/notes\n"

    assert await printed(session, "pwd; echo $PWD") == "/notes\n/notes\n"
    assert await printed(session, "cd ../other") == ""
    assert await printed(await fs.session("thread-7", principal="ann"), "pwd") == "/other\n"
    assert await printed(await fs.session("thread-8", principal="ann"), "pwd") == "/\n"
    assert decode_shell_state((await states(fs))[NO_TURN]) == START_STATE._replace(cwd="/other")


@pytest.mark.usefixtures("notes")
async def test_an_exported_variable_reaches_the_next_line_and_an_unexported_one_a_function_and_oldpwd_do_not(
    session: AsyncSession,
) -> None:
    first = await printed(session, "export K=v; L=w; export L; U=u; f() { echo hi; }; cd /notes; f")

    second = await session.cli('echo "$K|$L|${U-none}|${OLDPWD-none}|$HOME"; type f')

    assert first == "hi\n"
    assert second.stdout == "v|w|none|none|/home/ann\n" and second.exit_code != 0


async def test_an_unset_of_home_lasts_the_line_and_an_unset_of_tz_is_kept(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert await printed(session, 'unset HOME; export -n TZ; echo "[${HOME-unset}]"') == "[unset]\n"

    assert await printed(session, 'echo "[${HOME-unset}][${TZ-unset}][$LC_ALL]"') == "[/home/ann][unset][C.UTF-8]\n"
    kept = dict(decode_shell_state((await states(fs))[NO_TURN]).env)
    assert sorted(kept) == ["LC_ALL", "PATH"]


@pytest.mark.usefixtures("notes")
async def test_pwd_and_tmpdir_are_never_stored(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    assert await printed(session, "export TMPDIR=/x PWD=/y K=v; cd /notes") == ""

    stored = json.loads((await states(fs))[NO_TURN])
    assert stored == {"cwd": "/notes", "env": {**dict(ENVIRONMENT), "K": "v"}}
    assert await printed(session, 'echo "$PWD|${TMPDIR-none}"') == f"/notes|{session.temp_path or 'none'}\n"


@pytest.mark.usefixtures("notes")
async def test_a_subshells_directory_is_not_kept(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    assert await printed(session, "(cd /notes; export K=v; pwd); pwd") == "/notes\n/\n"

    assert await printed(session, 'pwd; echo "${K-none}"') == "/\nnone\n"
    assert await states(fs) == {}


@pytest.mark.usefixtures("notes")
async def test_a_line_that_exits_keeps_its_directory(session: AsyncSession) -> None:
    left = await session.cli("cd /notes; export K=v; exit 3; cd /other")

    assert left.exit_code == 3
    assert await printed(session, "pwd; echo $K") == "/notes\nv\n"


@pytest.mark.usefixtures("notes")
async def test_a_line_a_budget_ended_and_a_line_that_does_not_parse_keep_nothing(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    ended = await session.cli("cd /notes; export K=v; cat /a.md; cat /a.md", limits={"verb_calls": 2})
    unparsed = await session.cli("cd /notes; export K=v; if")

    assert (ended.success, unparsed.success) == (False, False)
    assert ErrorKind.budget_exhausted in {error.kind for error in ended.errors}
    assert await states(fs) == {}
    assert await printed(session, 'pwd; echo "${K-none}"') == "/\nnone\n"


@pytest.mark.usefixtures("notes")
async def test_a_given_cwd_starts_the_line_there_and_moves_the_session_only_when_the_line_leaves_it(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert await printed(session, "pwd; echo $PWD", cwd="/notes") == "/notes\n/notes\n"
    assert await states(fs) == {} and await printed(session, "pwd") == "/\n"

    assert await printed(session, "export K=v", cwd="/notes") == ""
    assert decode_shell_state((await states(fs))[NO_TURN]) == ShellState("/", tuple(sorted([*ENVIRONMENT, ("K", "v")])))
    assert await printed(session, "pwd; echo $K") == "/\nv\n"

    assert await printed(session, "cd /other", cwd="/notes") == ""
    assert await printed(session, "pwd; echo $K") == "/other\nv\n"
    assert await printed(session, "pwd", cwd="/") == "/\n"
    assert await printed(session, "pwd") == "/other\n"


@pytest.mark.usefixtures("notes")
@pytest.mark.parametrize("given", ["/nowhere", "/" + "x" * 5_000, "/notes"])
async def test_a_given_cwd_that_no_cd_reached_is_never_stored(
    fs: AsyncVirtualFileSystem, session: AsyncSession, given: str
) -> None:
    assert await printed(session, "pwd", cwd=given) == f"{given}\n"
    failed = await session.cli("cd sub", cwd=given)
    assert failed.exit_code == 1 and await states(fs) == {}

    assert await printed(session, "export K=v", cwd=given) == ""

    assert decode_shell_state((await states(fs))[NO_TURN]).cwd == "/"
    assert await printed(session, "pwd; echo $K") == "/\nv\n"


@pytest.mark.usefixtures("notes")
@pytest.mark.parametrize("given", ["/notes/", "//notes", "/notes/."])
async def test_a_given_cwd_written_another_way_and_never_left_is_not_stored(
    fs: AsyncVirtualFileSystem, session: AsyncSession, given: str
) -> None:
    """Mutant: compare the directory a line ended in with the given cwd as it was typed."""
    assert await printed(session, "export K=v", cwd=given) == ""

    assert decode_shell_state((await states(fs))[NO_TURN]).cwd == "/"


@pytest.mark.usefixtures("notes")
async def test_another_owners_session_of_the_same_id_starts_its_own_shell(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.cli("cd /notes; export SECRET=hers")
    his = await fs.session("thread-7", principal="bob")

    assert await printed(his, 'pwd; echo "[${SECRET-}]"') == "/\n[]\n"
    assert await printed(session, "pwd; echo $SECRET") == "/notes\nhers\n"


@pytest.mark.parametrize("through", ["fs", "session"])
async def test_a_line_or_a_cwd_that_is_not_unicode_is_refused_as_invalid_and_never_raised(
    fs: AsyncVirtualFileSystem, session: AsyncSession, through: str
) -> None:
    """Guards a lone surrogate that the shell's machine cannot take, raised out of ``cli`` as a ``ValueError``."""
    for line, cwd in (("pwd", "/\ud800"), ("echo \ud800", "/")):
        if through == "fs":
            ran = await fs.cli(line, cwd=cwd, authority=ANN)
        else:
            ran = await session.cli(line, cwd=cwd)

        assert (ran.exit_code, ran.stdout) == (2, "")
        assert [error.kind for error in ran.errors] == [ErrorKind.invalid]


@pytest.mark.usefixtures("notes")
@pytest.mark.parametrize("padding", [" " * 1_000_000, "\t" * 3_000, "\x1c\x1c"], ids=["spaces", "tabs", "fs"])
async def test_a_cd_to_a_padded_path_stores_its_normalized_form(
    fs: AsyncVirtualFileSystem, session: AsyncSession, padding: str
) -> None:
    moved = await session.cli(f"cd '/notes{padding}'; pwd | wc -c")

    assert (moved.exit_code, int(moved.stdout)) == (0, len("/notes") + len(padding) + 1)
    stored = (await states(fs))[NO_TURN]
    assert decode_shell_state(stored) == START_STATE._replace(cwd="/notes")
    assert len(stored.encode()) <= STATE_CEILING
    assert await printed(session, "pwd") == "/notes\n"


async def test_history_is_not_supported_through_a_session(session: AsyncSession) -> None:
    await session.cli("echo one")

    asked = await session.cli("history")

    assert asked.exit_code != 0 and "not supported in this shell" in asked.stderr


@pytest.mark.usefixtures("notes")
async def test_a_line_past_its_reply_through_a_session_is_cut_and_saved_and_its_state_kept(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (await fs.write(path="/long.txt", content="line\n" * 10_000, authority=SYSTEM)).success
    order: list[str] = []
    record_after, write = fs._kernel_store.record_after, fs.write

    async def recorded(*args: Any, **kwargs: Any) -> Any:
        order.append("record")
        return await record_after(*args, **kwargs)

    async def written(*args: Any, **kwargs: Any) -> Any:
        order.append("write")
        return await write(*args, **kwargs)

    monkeypatch.setattr(fs._kernel_store, "record_after", recorded)
    monkeypatch.setattr(fs, "write", written)

    cut = await session.cli("cd /notes; export K=v; cat /long.txt")

    if session.temp_path is None:
        pytest.skip("the root storage keeps no session folders")
    assert (
        cut.exit_code == 0
        and len(cut.stdout) < 50_000
        and [saved.stream for saved in cut.saved if isinstance(saved, SavedStream)] == ["stdout"]
    )
    assert order == ["record", "write"]
    assert await printed(session, "pwd; echo $K") == "/notes\nv\n"


@pytest.mark.usefixtures("notes")
async def test_a_line_that_changes_nothing_sends_one_read_and_no_write(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_4")
    await session.cli("cd /notes")
    sent = statements_of(fs._kernel_store)
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        for line in ("pwd", "cd /notes; U=u", "ls / > /dev/null", "cd /other; cd /notes", "false"):
            await session.cli(line)
        gate.open()

    assert words(sent) == ["SELECT"] * 5
    reads = [item.sql.upper() for item in sent if not item.sql.startswith("BEGIN")]
    assert all("JOIN" not in read and "LIMIT" in read for read in reads)


@pytest.mark.usefixtures("notes")
async def test_a_line_that_changes_its_directory_sends_one_read_and_one_record(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    sent = statements_of(fs._kernel_store)
    gate = Gate()

    with seams.installed("kernel-store:before-flush", gate):
        await session.cli("cd /notes")
        outside = words(sent)
        sent.clear()
        await session.start_turn("msg_4")
        sent.clear()
        await session.cli("cd /other")
        gate.open()

    assert outside == ["SELECT", "SELECT", "INSERT"]
    assert words(sent) == ["SELECT", "SELECT", "UPDATE"]


async def test_a_refused_line_sends_no_statement(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    system = await fs.session("thread-9", authority=SYSTEM)
    sent = statements_of(fs._kernel_store)

    as_system = await system.cli("pwd")
    unknown = await session.cli("pwd", limits={"nope": 1})
    raised = await session.cli("pwd", limits={"verb_calls": 2**40})

    assert [run.exit_code for run in (as_system, unknown, raised)] == [2, 2, 2]
    assert [[error.kind for error in run.errors] for run in (as_system, unknown, raised)] == [[ErrorKind.invalid]] * 3
    assert sent == []


async def test_a_line_through_a_session_while_a_policy_is_consulted_is_refused_and_sends_no_statement(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    """Guards a policy that reaches its file system again through a handle, as a caller that is not the system."""
    sent = statements_of(fs._kernel_store)

    with decisions.consulting(fs):
        refused = await session.cli("pwd")

    assert (refused.exit_code, refused.stdout) == (2, "")
    assert [(error.kind, error.message) for error in refused.errors] == [
        (ErrorKind.invalid, "Invalid: a policy calls its file system as the system authority; this call named another")
    ]
    assert sent == []


@pytest.mark.usefixtures("notes")
async def test_variables_over_the_bound_keep_the_directory_and_warn_truncated(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    bound = extension().SHELL_ENV_BYTES
    assert (await fs.write(path="/big.txt", content="x" * bound, authority=SYSTEM)).success
    assert await printed(session, "export K=v") == ""

    over = await session.cli('cd /notes; export BIG="$(cat /big.txt)"; export K=w')

    # The machine counts the HOME the host sets, though a session keeps none.
    exported = [*ENVIRONMENT, ("HOME", "/home/ann"), ("K", "w"), ("BIG", "x" * bound)]
    counted = sum(len(name) + len(value) for name, value in exported)
    assert over.exit_code == 0 and over.success
    [warning] = over.errors
    assert (warning.kind, warning.severity) == (ErrorKind.truncated, Severity.warning)
    assert warning.message.endswith(
        f"the line left {counted} bytes of exported variables and a session keeps {bound}; "
        "the directory was kept and the variables are as the line found them"
    )
    assert await printed(session, 'pwd; echo "$K|${BIG-none}"') == "/notes\nv|none\n"
    under = await session.cli(f'export BIG="$(head -c {bound - counted + bound - 1} /big.txt)"')
    assert under.errors == [] and len((await states(fs))[NO_TURN].encode()) <= STATE_CEILING


class Held(InMemoryStorage):
    """An in-memory storage whose read of a file under ``/held`` waits until the test lets it go."""

    def __init__(self) -> None:
        super().__init__()
        self.reached: dict[str, asyncio.Event] = {}
        self.released: dict[str, asyncio.Event] = {}

    async def read(self, **kwargs: Any) -> Any:
        for path in map(str, [kwargs.get("path"), *(kwargs.get("paths") or ())]):
            if path.startswith("/held/"):
                self.reached.setdefault(path, asyncio.Event()).set()
                await self.released.setdefault(path, asyncio.Event()).wait()
        return await super().read(**kwargs)


async def test_two_lines_at_once_leave_the_state_of_the_one_that_ended_last() -> None:
    storage = Held()
    kernel = AsyncVirtualFileSystem(storage=storage, log=False)
    try:
        entries = {"/held/a.md": "a\n", "/held/b.md": "b\n", "/one/x": "", "/two/x": ""}
        for path, content in entries.items():
            assert (await kernel.write(path=path, content=content, parents=True, authority=SYSTEM)).success
        one, two = await kernel.session("s", principal="ann"), await kernel.session("s", principal="ann")
        for path in ("/held/a.md", "/held/b.md"):
            storage.reached[path], storage.released[path] = asyncio.Event(), asyncio.Event()

        first = asyncio.ensure_future(one.cli("cd /one; export K=one; cat /held/a.md"))
        await storage.reached["/held/a.md"].wait()
        second = asyncio.ensure_future(two.cli("cd /two; export L=two; cat /held/b.md"))
        await storage.reached["/held/b.md"].wait()
        storage.released["/held/b.md"].set()
        assert (await second).exit_code == 0
        assert await printed(two, 'pwd; echo "${K-none}|${L-none}"') == "/two\nnone|two\n"
        storage.released["/held/a.md"].set()
        assert (await first).exit_code == 0

        assert await printed(two, 'pwd; echo "${K-none}|${L-none}"') == "/one\none|none\n"
    finally:
        await kernel.close()


@pytest.mark.usefixtures("notes")
async def test_a_later_turn_starts_from_the_earlier_turns_state_and_an_earlier_turn_keeps_its_own(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_4")
    await session.cli("cd /notes; export K=four")
    earlier = await fs.session("thread-7", principal="ann")
    await earlier.start_turn("msg_4")

    await session.start_turn("msg_5")
    assert await printed(session, "pwd; echo $K") == "/notes\nfour\n"
    assert sorted(await states(fs)) == [1]
    await session.cli("cd /other; export K=five")

    assert sorted(await states(fs)) == [1, 2]
    assert await printed(earlier, "pwd; echo $K") == "/notes\nfour\n"
    assert await printed(session, "pwd; echo $K") == "/other\nfive\n"
    await session.start_turn("msg_6")
    assert await printed(session, "pwd; echo $K") == "/other\nfive\n"
    assert await printed(await fs.session("thread-7", principal="ann"), 'pwd; echo "${K-none}"') == "/\nnone\n"


@pytest.mark.usefixtures("notes")
async def test_a_line_outside_any_turn_keeps_its_own_shell(fs: AsyncVirtualFileSystem, session: AsyncSession) -> None:
    in_a_turn = await fs.session("thread-7", principal="ann")
    await in_a_turn.start_turn("msg_4")
    await session.cli("cd /notes")

    assert await printed(in_a_turn, "pwd") == "/notes\n"
    await in_a_turn.cli("cd /other")

    assert await printed(session, "pwd") == "/notes\n"
    assert await printed(in_a_turn, "pwd") == "/other\n"
    assert sorted(await states(fs)) == [NO_TURN, 1]
    assert [turn.number for turn in (await session.turns()).rows] == [1]


async def test_a_store_that_cannot_be_read_refuses_the_line(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise away

    monkeypatch.setattr(fs._kernel_store, "query", refuse)

    refused = await session.cli("mkdir /made")

    monkeypatch.undo()
    assert (refused.exit_code, refused.stdout, refused.stderr) == (2, "", "")
    [error] = refused.errors
    assert error.kind is ErrorKind.unavailable and "the store is away" in error.message
    assert not (await fs.stat("/made", authority=SYSTEM)).success


@pytest.mark.usefixtures("notes")
async def test_a_store_that_cannot_be_written_leaves_the_result_with_one_warning(
    fs: AsyncVirtualFileSystem, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = fs._kernel_store
    transact = store._transact
    away = KernelStoreUnavailable(classified(ErrorKind.unavailable, detail="the store is away"))

    async def reads_alone(fn: Any, *, writer: bool, **options: Any) -> Any:
        if writer:
            raise away
        return await transact(fn, writer=writer, **options)

    monkeypatch.setattr(store, "_transact", reads_alone)

    ran = await session.cli("cd /notes; pwd")

    monkeypatch.undo()
    assert (ran.exit_code, ran.stdout, ran.success) == (0, "/notes\n", True)
    [warning] = ran.errors
    assert (warning.kind, warning.severity) == (ErrorKind.unavailable, Severity.warning)
    assert "the store is away" in warning.message
    assert await printed(session, "pwd") == "/\n"


@pytest.mark.usefixtures("notes")
async def test_a_session_removed_under_a_line_keeps_no_state_and_warns(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    assert await fs.remove_session("ann", "thread-7", authority=SYSTEM) is True

    ran = await session.cli("cd /notes; pwd")

    assert (ran.exit_code, ran.stdout, ran.success) == (0, "/notes\n", True)
    [warning] = ran.errors
    assert (warning.kind, warning.severity) == (ErrorKind.not_found, Severity.warning)
    assert warning.message.endswith(NOT_KEPT)
    assert await states(fs) == {}
    assert (await session.cli("pwd")).errors == []


@pytest.mark.usefixtures("notes")
async def test_a_line_of_a_removed_turn_runs_its_reads_refuses_its_changes_and_warns_that_its_state_was_not_kept(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    await session.start_turn("msg_1")
    await session.cli("cd /notes")
    await session.start_turn("msg_2")
    await session.rewind(before_turn="msg_2")

    assert await printed(session, "cat /a.md") == "first\n"
    ran = await session.cli("mkdir /made; cd /other; pwd")

    assert (ran.stdout, ran.stderr) == (
        "/other\n",
        "mkdir: cannot create directory \u2018/made\u2019: No such file or directory\n",
    )
    assert not (await fs.stat("/made", authority=SYSTEM)).success
    refused, warning = ran.errors
    assert (refused.kind, refused.severity) == (ErrorKind.not_found, Severity.warning)
    assert refused.message.endswith(TURN_REMOVED)
    assert (warning.kind, warning.severity) == (ErrorKind.not_found, Severity.warning)
    assert warning.message.endswith(STATE_TURN_REMOVED)
    assert sorted(await states(fs)) == [1]
    assert await printed(session, "pwd") == "/notes\n"


@pytest.mark.usefixtures("notes")
async def test_bare_cli_keeps_nothing(fs: AsyncVirtualFileSystem) -> None:
    sent = statements_of(fs._kernel_store)

    moved = await fs.cli("cd /notes; export K=v; pwd", authority=ANN)
    after = await fs.cli('pwd; echo "${K-none}"', authority=ANN)

    assert (moved.stdout, after.stdout) == ("/notes\n", "/\nnone\n")
    assert sent == [] and await states(fs) == {}


async def test_a_state_that_does_not_decode_refuses_the_line_as_internal(
    fs: AsyncVirtualFileSystem, session: AsyncSession
) -> None:
    store = fs._kernel_store
    sessions, turns = store.tables.sessions, store.tables.session_turns
    key = (await store.query(lambda transaction: transaction.execute(sessions.select()))).one().session_key
    row = {"session_key": key, "number": NO_TURN, "turn_id": None, "shell_state": '{"cwd":7}', "started_at": START}
    await store.commit(lambda transaction: store.insert_rows(transaction, turns, [row]))

    refused = await session.cli("mkdir /made")

    assert (refused.exit_code, refused.stdout, refused.success) == (2, "", False)
    [error] = refused.errors
    assert (error.kind, error.path) == (ErrorKind.internal, None)
    assert error.message.endswith(UNREADABLE)
    assert not (await fs.stat("/made", authority=SYSTEM)).success
