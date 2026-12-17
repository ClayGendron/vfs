"""The ``skills`` builtin: a line lists each skill its caller may read, and ``skills --check`` judges a path.

A skill is a directory that holds a well-formed ``SKILL.md`` whose ``name`` is the directory's.
The listing is pages of one ``glob`` and one ``read`` as the caller; the check is ``stat`` and
``read`` as the caller. Every count here is of calls, read from a spy, never of time.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from vfs import AsyncVirtualFileSystem
from vfs import offload as offload_module
from vfs.authority import Authority, Principal
from vfs.deadline import verb_ceilings
from vfs.models import Entry
from vfs.paths import Path
from vfs.results import ErrorKind, Rows, classified
from vfs.results.kinds import Severity
from vfs.shell import manuals as shell_manuals
from vfs.shell import programs as programs_module
from vfs.skills import SKILL_FRONTMATTER_BYTES, Skill
from vfs.storage.backends.database import DatabaseStorage

if TYPE_CHECKING:
    from collections.abc import Callable

    import pytest

    from vfs.results import Run

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
BOB = Authority.of(Principal("bob"))
MEMORY = "sqlite+aiosqlite:///:memory:"
MANIFEST = "SKILL.md"


def manifest(name: str, description: str = "") -> str:
    return f"---\nname: {name}\ndescription: {description or f'the {name} skill'}\n---\n\n# {name}\n"


def skill(directory: str, description: str = "") -> Entry:
    return Entry(path=f"{directory}/{MANIFEST}", content=manifest(directory.rsplit("/", 1)[-1], description))


async def world(*, extra: tuple[Entry, ...] = (), hidden: bool = True, listed: bool = True) -> AsyncVirtualFileSystem:
    """Two mounts: skills at three depths, a skill ann holds nothing at and one ann may only list, and strays."""
    fs = AsyncVirtualFileSystem(storage=DatabaseStorage(url=MEMORY))
    await fs.add_mount(DatabaseStorage(url=MEMORY), "/team", authority=SYSTEM)
    entries = [
        skill("/skills/pdf", "Fill forms.\n  Use for PDFs."),
        Entry(path="/skills/pdf/scripts/x.py", content="print('x')\n"),
        skill("/home/ann/notes/deep/review"),
        skill("/team/tools/zed"),
        Entry(path=f"/skills/plain/{MANIFEST}", content="# No frontmatter\n"),
        Entry(path=f"/skills/renamed/{MANIFEST}", content=manifest("another-name")),
        Entry(path=f"/skills/dirshaped/{MANIFEST}/inner.txt", content="the manifest is a directory\n"),
        Entry(path="/skills/lower/skill.md", content=manifest("lower")),
        *extra,
    ]
    if hidden:
        entries.append(skill("/skills/hidden"))
    if listed:
        entries.append(skill("/skills/listonly"))
    ok(await fs.write(entries=entries, parents=True, authority=SYSTEM))
    ok(await fs.set_posture("/", "read", authority=SYSTEM))
    ok(await fs.set_posture("/team", "read", authority=SYSTEM))
    ok(await fs.mkdir("/skills/hidden", exist_ok=True, authority=SYSTEM))
    ok(await fs.set_posture("/skills/hidden", "none", authority=SYSTEM))
    ok(await fs.mkdir("/skills/listonly", exist_ok=True, authority=SYSTEM))
    ok(await fs.set_posture("/skills/listonly", "list", authority=SYSTEM))
    ok(await fs.grant("/", "bob", "read", authority=SYSTEM))
    return fs


def ok(result: Any) -> Any:
    assert result.success, result.errors
    return result


LISTED = (
    "/home/ann/notes/deep/review\tthe review skill\n"
    "/skills/pdf\tFill forms. Use for PDFs.\n"
    "/team/tools/zed\tthe zed skill\n"
)


def spy(monkeypatch: pytest.MonkeyPatch, fs: Any, verbs: tuple[str, ...]) -> list[tuple[str, dict[str, Any]]]:
    """Each call of *verbs* on *fs*, in order, with its keywords."""
    calls: list[tuple[str, dict[str, Any]]] = []
    for verb in verbs:
        original: Callable[..., Any] = getattr(fs, verb)

        def spied(*args: Any, _verb: str = verb, _original: Callable[..., Any] = original, **kwargs: Any) -> Any:
            calls.append((_verb, {"args": args, **kwargs}))
            return _original(*args, **kwargs)

        monkeypatch.setattr(fs, verb, spied)
    return calls


def named(calls: list[tuple[str, dict[str, Any]]], verb: str) -> list[str]:
    """Every path the calls of *verb* named."""
    return [str(path) for name, call in calls if name == verb for path in (call.get("paths") or call["args"][:1])]


def ran(result: Run) -> tuple[str, str, int]:
    return result.stdout, result.stderr, result.exit_code


# ---------------------------------------------------------------------------
# The listing
# ---------------------------------------------------------------------------


async def test_skills_prints_one_line_a_skill_the_caller_may_read() -> None:
    escaped = Entry(path=f"/skills/esc/{MANIFEST}", content='---\nname: esc\ndescription: "one\\x1btwo"\n---\n')
    fs = await world(extra=(escaped,))
    try:
        assert ran(await fs.cli("skills", authority=ANN)) == (
            LISTED.replace("/skills/pdf\t", "/skills/esc\tone two\n/skills/pdf\t"),
            "",
            0,
        )
        out, err, status = ran(await fs.cli("skills", authority=BOB))
        assert (err, status) == ("", 0)
        assert "/skills/hidden\tthe hidden skill\n" in out and "/skills/listonly\tthe listonly skill\n" in out
        assert (await fs.cli("skills", authority=SYSTEM)).exit_code != 0
    finally:
        await fs.close()


DIRECTION_FORMATTING = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"


async def test_skills_prints_a_space_for_each_direction_formatting_character_and_keeps_a_direction_mark() -> None:
    mixed = "".join(letter + mark for letter, mark in zip("abcdefghi", DIRECTION_FORMATTING, strict=True)) + "j"
    hebrew = "\u05e9\u05dc\u05d5\u05dd \u200fabc\u200f \u05e2\u05d5\u05dc\u05dd"
    arabic = "\u0645\u0631\u062d\u0628\u0627\u200f \u0628\u0627\u0644\u0639\u0627\u0644\u0645"
    extra = (
        Entry(path=f"/skills/bidi/{MANIFEST}", content=f'---\nname: bidi\ndescription: "{mixed}"\n---\n'),
        Entry(path=f"/skills/hebrew/{MANIFEST}", content=f'---\nname: hebrew\ndescription: "{hebrew}"\n---\n'),
        Entry(path=f"/skills/arabic/{MANIFEST}", content=f'---\nname: arabic\ndescription: "{arabic}"\n---\n'),
    )
    fs = await world(extra=extra)
    try:
        out, err, status = ran(await fs.cli("skills", authority=ANN))
        assert (err, status) == ("", 0)
        assert "/skills/bidi\ta b c d e f g h i j\n" in out
        assert not set(DIRECTION_FORMATTING) & set(out)
        assert f"/skills/hebrew\t{hebrew}\n" in out and f"/skills/arabic\t{arabic}\n" in out
    finally:
        await fs.close()


async def test_skills_skips_a_candidate_that_is_no_skill(monkeypatch: pytest.MonkeyPatch) -> None:
    extra = (
        Entry(path=f"/{MANIFEST}", content=manifest("root")),
        Entry(path=f"/team/{MANIFEST}", content=manifest("team")),
        Entry(path=f"/skills/bytes/{MANIFEST}", data=manifest("bytes").encode()),
        Entry(path=f"/skills/random/{MANIFEST}", data=bytes(range(256))),
    )
    fs = await world(extra=extra)
    calls = spy(monkeypatch, fs, ("glob", "read"))
    try:
        out, err, status = ran(await fs.cli("skills", authority=ANN))
        assert (out, err, status) == (
            LISTED.replace("/team/tools/zed", "/team\tthe team skill\n/team/tools/zed"),
            "",
            0,
        )
        assert not any("bytes" in path or "random" in path for path in named(calls, "read"))
    finally:
        await fs.close()


async def test_a_skill_the_caller_may_not_see_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    pairs = ((world(), world(hidden=False)), (world(), world(listed=False)))
    for pair in pairs:
        answers = []
        for shown in pair:
            fs = await shown
            calls = spy(monkeypatch, fs, ("glob", "read"))
            answers.append((ran(await fs.cli("skills", authority=ANN)), [verb for verb, _ in calls]))
            await fs.close()
        assert answers[0] == answers[1]


async def test_skills_lists_no_deleted_skill_and_nothing_beneath_a_view(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world(extra=(skill("/skills/gone"),))
    try:
        ok(await fs.delete(f"/skills/gone/{MANIFEST}", authority=SYSTEM))
        assert ran(await fs.cli("skills", authority=ANN)) == (LISTED, "", 0)
        trashed = await fs.glob(MANIFEST, paths=("/trash",), authority=SYSTEM)
        [where] = [str(row.path) for row in trashed.rows if "gone" in str(row.path)]
        calls = spy(monkeypatch, fs, ("glob", "read", "stat"))
        for line in ("skills /trash", f"skills {where.rsplit('/', 1)[0]}", "skills /bin"):
            assert ran(await fs.cli(line, authority=ANN)) == ("", "", 1), line
        assert ran(await fs.cli(f"skills --check {where}", authority=ANN)) == (
            f"{where}: file: is not where a skill is kept\n",
            "",
            1,
        )
        assert calls == []
    finally:
        await fs.close()


async def test_skills_lists_no_skill_in_a_sessions_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world()
    try:
        session = await fs.session("s1", authority=ANN)
        folder = session.temp_path
        assert folder is not None
        ok(await session.write(path=f"{folder}/mine/{MANIFEST}", content=manifest("mine"), parents=True))
        calls = spy(monkeypatch, fs, ("glob", "read", "stat"))
        assert ran(await session.cli("skills")) == (LISTED, "", 0)
        assert ran(await fs.cli("skills", authority=ANN)) == (LISTED, "", 0)
        assert not any(path.startswith("/tmp") for path in named(calls, "read"))
        calls.clear()
        assert ran(await session.cli("skills /tmp")) == ("", "", 1)
        assert ran(await session.cli(f"skills --check {folder}/mine")) == (
            f"{folder}/mine: file: is beneath /tmp, where no skill is kept\n",
            "",
            1,
        )
        assert calls == []
    finally:
        await fs.close()


async def test_skills_is_two_calls_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    many = tuple(skill(f"/many/s{index:03d}") for index in range(250))
    fs = await world(extra=many)
    hops: list[Any] = []
    original = programs_module.call_offloaded

    async def counted(executor: Any, work: Any) -> Any:
        hops.append(executor)
        return await original(executor, work)

    monkeypatch.setattr(programs_module, "call_offloaded", counted)
    loaded_on: list[threading.Thread] = []
    load = programs_module.manifest_head

    def watched(text: str) -> Any:
        loaded_on.append(threading.current_thread())
        return load(text)

    monkeypatch.setattr(programs_module, "manifest_head", watched)
    try:
        calls = spy(monkeypatch, fs, ("glob", "read"))
        out, _err, status = ran(await fs.cli("skills /many", authority=ANN))
        assert (out.count("\n"), status) == (250, 0)
        assert len(loaded_on) >= 250 and threading.current_thread() not in loaded_on
        assert [verb for verb, _ in calls] == ["glob", "read"] * 3
        assert all(len(call["paths"]) == 1 for verb, call in calls if verb == "glob")
        assert hops == [offload_module.shell_pool()] * 3
        calls.clear()
        hops.clear()
        out, _err, status = ran(await fs.cli("skills -n 5 /many", authority=ANN))
        assert (out.count("\n"), status) == (5, 0)
        assert [verb for verb, _ in calls] == ["glob", "read"]
        assert hops == [offload_module.shell_pool()]
    finally:
        await fs.close()


async def test_a_frontmatter_longer_than_the_head_is_read_to_its_bound(monkeypatch: pytest.MonkeyPatch) -> None:
    long = Entry(path=f"/long/big/{MANIFEST}", content=f"---\nname: big\ndescription: b\nx: {'p' * 20_000}\n---\n")
    never = Entry(path=f"/long/never/{MANIFEST}", content="---\nname: never\n" + "#\n" * 500_000)
    fs = await world(extra=(long, never))
    try:
        calls = spy(monkeypatch, fs, ("glob", "read"))
        assert ran(await fs.cli("skills /long", authority=ANN)) == ("/long/big\tb\n", "", 0)
        reads = [call for verb, call in calls if verb == "read"]
        assert [(sorted(call["paths"]), call["range"]) for call in reads] == [
            ([f"/long/big/{MANIFEST}", f"/long/never/{MANIFEST}"], (0, programs_module.SKILL_HEAD_BYTES)),
            ([f"/long/big/{MANIFEST}", f"/long/never/{MANIFEST}"], (0, SKILL_FRONTMATTER_BYTES)),
        ]
    finally:
        await fs.close()


def cut_alone(monkeypatch: pytest.MonkeyPatch, fs: Any, path: str) -> None:
    """Make every ``read`` that names *path* leave it out with a warning that the answer was cut short."""
    original = fs.read

    async def cutting(*args: Any, **kwargs: Any) -> Rows[Any]:
        asked = list(kwargs.get("paths") or ())
        if path not in asked:
            return await original(*args, **kwargs)
        rest = [other for other in asked if other != path]
        answer = await original(*args, **{**kwargs, "paths": rest}) if rest else Rows(ops=("read",))
        detail = "batch read reached the 10-byte wire ceiling; read remaining paths in smaller batches"
        warned = classified(ErrorKind.truncated, detail=detail, severity=Severity.warning)
        return answer.model_copy(update={"errors": [*answer.errors, warned]})

    monkeypatch.setattr(fs, "read", cutting)


async def test_a_read_that_was_cut_is_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    wide = tuple(skill(f"/wide/s{index}", "d" * 1_000) for index in range(6))
    fs = await world(extra=wide)
    try:
        calls = spy(monkeypatch, fs, ("read",))
        with verb_ceilings(read_bytes=3_000):
            out, err, status = ran(await fs.cli("skills /wide", authority=ANN))
        assert (out.count("\n"), err, status) == (6, "", 0)
        assert len(calls) > 1 and sorted(named(calls, "read")[:6]) == [f"/wide/s{i}/{MANIFEST}" for i in range(6)]
        cut_alone(monkeypatch, fs, f"/wide/s5/{MANIFEST}")
        with verb_ceilings(read_bytes=3_000):
            out, err, status = ran(await fs.cli("skills /wide", authority=ANN))
        assert (out.count("\n"), status) == (5, 2)
        assert err.startswith(f"skills: /wide/s5/{MANIFEST}: the answer is incomplete: batch read reached")
    finally:
        await fs.close()


async def test_skills_looks_beneath_the_roots_it_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world()
    try:
        assert ran(await fs.cli("skills /team", authority=ANN)) == ("/team/tools/zed\tthe zed skill\n", "", 0)
        calls = spy(monkeypatch, fs, ("glob",))
        out, err, status = ran(await fs.cli("skills /team /skills /skills/pdf", authority=ANN))
        assert out == (
            "/team/tools/zed\tthe zed skill\n/skills/pdf\tFill forms. Use for PDFs.\n"
            "/skills/pdf\tFill forms. Use for PDFs.\n"
        )
        assert (err, status) == ("", 0)
        assert all(len(call["paths"]) == 1 for _verb, call in calls)
        twice = ("/team/tools/zed\tthe zed skill\n" * 2, "", 0)
        assert ran(await fs.cli("skills /team /team/", authority=ANN)) == twice
        piped = await fs.cli("echo /team | skills --files-from=-", authority=ANN)
        assert ran(piped) == ("/team/tools/zed\tthe zed skill\n", "", 0)
        out, err, status = ran(await fs.cli("skills /nope /team", authority=ANN))
        assert (out, status) == ("/team/tools/zed\tthe zed skill\n", 2)
        assert err == "skills: /nope: No such file or directory\n"
    finally:
        await fs.close()


async def test_skills_follows_a_cut_page_by_its_key_and_says_when_it_cannot(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world()
    original = fs.glob
    keyless = [False]

    async def cut(*args: Any, **kwargs: Any) -> Rows[Any]:
        kwargs["limit"] = 1
        answer = await original(*args, **kwargs)
        if answer.next_after is None:
            return answer
        warned = classified(
            ErrorKind.truncated, detail="the page was cut at its row ceiling", severity=Severity.warning
        )
        update: dict[str, Any] = {"errors": [*answer.errors, warned]}
        if keyless[0]:
            update["next_after"] = None
        return answer.model_copy(update=update)

    monkeypatch.setattr(fs, "glob", cut)
    try:
        assert ran(await fs.cli("skills", authority=ANN)) == (LISTED, "", 0)
        keyless[0] = True
        out, err, status = ran(await fs.cli("skills", authority=ANN))
        assert (out, status) == (LISTED.splitlines(keepends=True)[0], 2)
        assert "the answer is incomplete" in err
    finally:
        await fs.close()


async def test_skills_prints_trouble_and_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world()
    original = fs.glob

    async def failing(*args: Any, **kwargs: Any) -> Rows[Any]:
        if kwargs.get("paths") == ("/team",):
            down = classified(ErrorKind.backend_unavailable, Path("/team"), detail="down")
            return Rows(ops=("glob",), errors=[down])
        return await original(*args, **kwargs)

    monkeypatch.setattr(fs, "glob", failing)
    try:
        out, err, status = ran(await fs.cli("skills /team /skills", authority=ANN))
        assert (out, status) == ("/skills/pdf\tFill forms. Use for PDFs.\n", 2)
        assert err == "skills: /team: Input/output error\n"
    finally:
        await fs.close()


async def test_skills_answers_a_caller_with_no_name_as_glob_does() -> None:
    fs = await world()
    try:
        anonymous = Authority.anonymous()
        out, _err, status = ran(await fs.cli("skills", authority=anonymous))
        globbed = await fs.cli(f"glob -t f {MANIFEST}", authority=anonymous)
        assert (bool(out), status) == (globbed.exit_code == 0, globbed.exit_code)
        ok(await fs.set_posture("/", "none", authority=SYSTEM))
        ok(await fs.set_posture("/team", "none", authority=SYSTEM))
        assert ran(await fs.cli("skills", authority=anonymous))[0] == ""
    finally:
        await fs.close()


async def test_skills_misuse_manual_and_type() -> None:
    fs = await world()
    try:
        usage = programs_module.USAGE["skills"]
        for line in ("skills -x", "skills -n many", "skills -n 0", "skills --check", "skills --check -n 2 /a"):
            out, err, status = ran(await fs.cli(line, authority=ANN))
            assert (out, status) == ("", 2), line
            assert err.endswith(f"{usage}Try 'skills --help' for more information.\n"), line
        text = shell_manuals.manual("skills")
        assert text and text.startswith("Usage: skills [-n MAX] [--files-from=FILE] [PATH]...\n")
        for line in ("skills --help", "help skills", "man skills"):
            assert ran(await fs.cli(line, authority=ANN)) == (text, "", 0), line
        assert ran(await fs.cli("type skills", authority=ANN)) == ("skills is a shell builtin\n", "", 0)
    finally:
        await fs.close()


async def test_skills_with_none_to_print_exits_one() -> None:
    fs = await world()
    try:
        assert ran(await fs.cli("skills /docs-none /skills/plain", authority=ANN))[2] == 2
        ok(await fs.mkdir("/empty", authority=SYSTEM))
        assert ran(await fs.cli("skills /empty", authority=ANN)) == ("", "", 1)
    finally:
        await fs.close()


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------


async def test_skills_check_prints_ok_or_one_line_a_fault(monkeypatch: pytest.MonkeyPatch) -> None:
    extra = (
        Entry(path=f"/home/ann/skills/tidy-notes/{MANIFEST}", content="---\nname: Tidy Notes\n---\n"),
        Entry(path=f"/skills/bytes/{MANIFEST}", data=manifest("bytes").encode()),
        Entry(path="/skills/empty/readme.md", content="x"),
    )
    fs = await world(extra=extra)
    try:
        good = f"/skills/pdf/{MANIFEST}: ok\n"
        assert ran(await fs.cli("skills --check /skills/pdf", authority=ANN)) == (good, "", 0)
        assert ran(await fs.cli(f"skills --check /skills/pdf/{MANIFEST}", authority=ANN)) == (good, "", 0)
        tidy = f"/home/ann/skills/tidy-notes/{MANIFEST}"
        assert ran(await fs.cli("skills --check /home/ann/skills/tidy-notes", authority=ANN)) == (
            f"{tidy}: name: must be lower-case letters, digits and single hyphens\n"
            f"{tidy}: name: must be the name of its directory, `tidy-notes`\n"
            f"{tidy}: description: is missing\n",
            "",
            1,
        )
        calls = spy(monkeypatch, fs, ("read",))
        cases = {
            "/skills/lower/skill.md": "/skills/lower/skill.md: file: is not named SKILL.md\n",
            "/skills/empty": "/skills/empty: file: holds no SKILL.md\n",
            "/skills/dirshaped": "/skills/dirshaped: file: holds no SKILL.md\n",
            "/skills/bytes": f"/skills/bytes/{MANIFEST}: file: is not text; write it as text\n",
            f"/skills/bytes/{MANIFEST}": f"/skills/bytes/{MANIFEST}: file: is not text; write it as text\n",
            "/tmp/x": "/tmp/x: file: is beneath /tmp, where no skill is kept\n",
            "/trash/x": "/trash/x: file: is not where a skill is kept\n",
        }
        for path, line in cases.items():
            assert ran(await fs.cli(f"skills --check {path}", authority=ANN)) == (line, "", 1), path
        assert not any("dirshaped" in path or "bytes" in path for path in named(calls, "read"))
        both = ran(await fs.cli("skills --check /skills/empty /skills/pdf", authority=ANN))
        assert both == (f"/skills/empty: file: holds no SKILL.md\n{good}", "", 1)
    finally:
        await fs.close()


async def test_a_check_answers_a_directory_and_its_manifest_each_in_the_order_given() -> None:
    fs = await world(extra=(Entry(path=f"/skills/bad/{MANIFEST}", content="---\nname: bad\n---\n"),))
    try:
        good, bad = f"/skills/pdf/{MANIFEST}: ok\n", f"/skills/bad/{MANIFEST}: description: is missing\n"
        for line, expected in (
            (f"skills --check /skills/pdf /skills/pdf/{MANIFEST}", (good * 2, "", 0)),
            (f"skills --check /skills/pdf/{MANIFEST} /skills/pdf", (good * 2, "", 0)),
            (
                f"skills --check /skills/pdf/{MANIFEST} /team/tools/zed /skills/pdf",
                (f"{good}/team/tools/zed/{MANIFEST}: ok\n{good}", "", 0),
            ),
            (f"skills --check /skills/bad /skills/pdf /skills/bad/{MANIFEST}", (bad + good + bad, "", 1)),
            ("skills --check /skills/pdf /skills/pdf/", (good * 2, "", 0)),
        ):
            assert ran(await fs.cli(line, authority=ANN)) == expected, line
    finally:
        await fs.close()


async def test_the_listing_and_the_check_agree() -> None:
    texts = {
        "plain": "# none\n",
        "renamed": manifest("other"),
        "blank": "---\nname: blank\ndescription: '  '\n---\n",
        "numeric": "---\nname: 123\ndescription: b\n---\n",
        "angle": "---\nname: angle\ndescription: a <b>\n---\n",
        "rendered": Skill(name="rendered", description="Made by render.", license="MIT").render_manifest(),
        "fine": manifest("fine"),
    }
    extra = tuple(Entry(path=f"/agree/{name}/{MANIFEST}", content=text) for name, text in texts.items())
    fs = await world(extra=extra)
    try:
        listed = {line.split("\t")[0] for line in (await fs.cli("skills /agree", authority=ANN)).stdout.splitlines()}
        for name in texts:
            checked = (await fs.cli(f"skills --check /agree/{name}", authority=ANN)).stdout
            assert (f"/agree/{name}" in listed) == checked.endswith(": ok\n"), name
        assert listed == {"/agree/rendered", "/agree/fine"}
    finally:
        await fs.close()


async def test_a_check_is_three_calls_for_many_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    many = tuple(skill(f"/many/s{index:02d}") for index in range(50))
    body = Entry(path=f"/long/never/{MANIFEST}", content="---\nname: never\n" + "#\n" * 500_000)
    fs = await world(extra=(*many, body))
    try:
        calls = spy(monkeypatch, fs, ("stat", "read"))
        directories = " ".join(f"/many/s{index:02d}" for index in range(50))
        out, err, status = ran(await fs.cli(f"skills --check {directories}", authority=ANN))
        assert (out.count(": ok\n"), err, status) == (50, "", 0)
        assert [verb for verb, _ in calls] == ["stat", "stat", "read"]
        calls.clear()
        out, err, status = ran(
            await fs.cli(f"skills --check {directories.replace(' ', '/SKILL.md ')}/SKILL.md", authority=ANN)
        )
        assert (out.count(": ok\n"), status) == (50, 0)
        assert [verb for verb, _ in calls] == ["stat", "read"]
        calls.clear()
        out, err, status = ran(await fs.cli("skills --check /long/never", authority=ANN))
        assert (out, status) == (f"/long/never/{MANIFEST}: frontmatter: does not close within 65,536 bytes\n", 1)
        assert [call["range"] for verb, call in calls if verb == "read"] == [(0, SKILL_FRONTMATTER_BYTES)]
        calls.clear()
        with verb_ceilings(read_bytes=1_000):
            out, err, status = ran(await fs.cli(f"skills --check {directories}", authority=ANN))
        assert (out.count(": ok\n"), err, status) == (50, "", 0)
        assert len([verb for verb, _ in calls if verb == "read"]) > 1
        cut_alone(monkeypatch, fs, f"/many/s00/{MANIFEST}")
        with verb_ceilings(read_bytes=1_000):
            out, err, status = ran(await fs.cli(f"skills --check {directories}", authority=ANN))
        assert (out.count(": ok\n"), status) == (49, 2)
        assert err.startswith(f"skills: /many/s00/{MANIFEST}: the answer is incomplete")
    finally:
        await fs.close()


async def test_a_check_of_a_path_the_caller_may_not_see_answers_as_an_absent_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for path in ("/skills/hidden", f"/skills/hidden/{MANIFEST}"):
        answers = []
        for shown in (world(), world(hidden=False)):
            fs = await shown
            calls = spy(monkeypatch, fs, ("stat", "read"))
            answers.append((ran(await fs.cli(f"skills --check {path}", authority=ANN)), [verb for verb, _ in calls]))
            await fs.close()
        assert answers[0] == answers[1], path


async def test_skills_check_misuse_and_trouble(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = await world()
    try:
        piped = ran(await fs.cli("echo /skills/pdf | skills --check /skills/pdf", authority=ANN))
        assert piped == ("", f"skills: {programs_module.UNREAD_INPUT}\n", 2)
        out, err, status = ran(await fs.cli("skills --check /nope /skills/pdf", authority=ANN))
        assert (out, err, status) == (f"/skills/pdf/{MANIFEST}: ok\n", "skills: /nope: No such file or directory\n", 2)
        original = fs.read

        async def gone(*args: Any, **kwargs: Any) -> Rows[Any]:
            missing = [classified(ErrorKind.not_found, Path(path)) for path in kwargs["paths"]]
            return Rows(ops=("read",), errors=missing)

        monkeypatch.setattr(fs, "read", gone)
        out, err, status = ran(await fs.cli(f"skills --check /skills/pdf /team/tools/zed/{MANIFEST}", authority=ANN))
        assert (out, status) == ("/skills/pdf: file: holds no SKILL.md\n", 2)
        assert err == f"skills: /team/tools/zed/{MANIFEST}: No such file or directory\n"
        monkeypatch.setattr(fs, "read", original)
    finally:
        await fs.close()
