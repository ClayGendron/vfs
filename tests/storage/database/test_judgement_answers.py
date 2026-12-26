"""Answer and statement-shape regression pins for the changing verbs' shared judgements.

The checked-in fixture ``tests/fixtures/judgements/answers.json`` holds
each case's answer and statement sequence. Every test here loads that
fixture read-only and pins that each verb still gives the recorded
answer through the recorded statements.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path as FilePath
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import update

from tests.support.statements import recorded
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import ROOT, TRASH_ROOT, Path
from vfs.results import ErrorKind, Grants, Outcome, Rows
from vfs.storage import AcceptBodyCall, CopyCall, DestroyCall, MoveCall, ResolvedPair, RestoreCall
from vfs.storage.backends.database.dialects import GENERIC
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.grants import LEVEL_RANK
from vfs.storage.replace import EditOperation
from vfs.vid import ABSENT

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from vfs.storage.grants import Posture

FIXTURE = FilePath(__file__).resolve().parents[2] / "fixtures" / "judgements" / "answers.json"

SYSTEM = Authority.system()
ANON = Authority.anonymous()
ALICE = Authority.of(Principal("alice"))
BOB = Authority.of(Principal("bob"))


def _row_count(answer: Outcome) -> int:
    if isinstance(answer, Rows):
        return len(answer.rows)
    if isinstance(answer, Grants):
        return len(answer.grants or ()) + len(answer.members or ())
    return 0


def _snapshot_error(err: Any) -> dict[str, Any]:
    data = err.data or {}
    return {
        "kind": str(err.kind),
        "path": None if err.path is None else str(err.path),
        "severity": str(err.severity),
        "message": err.message,
        "retryable": err.retryable,
        "vfs_target": data.get("vfs.target"),
        "data_keys": sorted(data),
    }


def _snapshot_answer(answer: Outcome) -> dict[str, Any]:
    return {
        "success": answer.success,
        "row_count": _row_count(answer),
        "errors": [_snapshot_error(err) for err in answer.errors],
    }


async def _make_world(posture: Posture = "none") -> InMemoryStorage:
    storage = InMemoryStorage()
    await storage.set_posture(path=Path("/"), posture=posture, authority=SYSTEM)
    await storage.mkdir(path=Path("/work"), parents=True, authority=SYSTEM)
    await storage.mkdir(path=Path("/priv"), parents=True, authority=SYSTEM)
    await storage.write(
        entries=[
            Entry(path=Path("/work/a.md"), content="hello world"),
            Entry(path=Path("/work/b.md"), content="second file"),
            Entry(path=Path("/priv/secret.md"), content="secret text"),
        ],
        authority=SYSTEM,
    )
    await storage.mkedge(
        edges=[
            Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="rel"),
            Edge(source=Path("/work/a.md"), target=Path("/priv/secret.md"), edge_type="rel"),
        ],
        authority=SYSTEM,
    )
    await storage.write(entries=[Entry(path=Path("/work/gone.md"), content="deleted")], authority=SYSTEM)
    await storage.delete(path=Path("/work/gone.md"), authority=SYSTEM)
    await storage.write(entries=[Entry(path=Path("/priv/gone.md"), content="hidden")], authority=SYSTEM)
    await storage.delete(path=Path("/priv/gone.md"), authority=SYSTEM)
    if posture == "none":
        await storage.grant(path=Path("/work"), principal="alice", level="read_write", authority=SYSTEM)
        await storage.grant(path=Path("/work"), principal="bob", level="read", authority=SYSTEM)
    return storage


async def _make_expired_head_world(*, below_open: bool) -> InMemoryStorage:
    storage = InMemoryStorage(trash_days=1)
    await storage.set_posture(path=Path("/"), posture="read_write", authority=SYSTEM)
    await storage.write(entries=[Entry(path=Path("/old.md"), content="old")], authority=SYSTEM)
    await storage.delete(path=Path("/old.md"), authority=SYSTEM)
    old_time = datetime.now(UTC) - timedelta(days=5)
    entry = storage._host.tables.entry
    values: dict[str, Any] = {"deleted_at": old_time}
    if below_open:
        values["everyone_level"] = LEVEL_RANK["read"]
    async with storage._host.session_factory() as session, session.begin():
        await session.execute(update(entry).where(entry.c.path == "/old.md").values(**values))
    return storage


async def _run_case(
    setup: Callable[[], Awaitable[InMemoryStorage]],
    call: Callable[[InMemoryStorage], Awaitable[Outcome]],
) -> tuple[dict[str, Any], list[str]]:
    storage = await setup()
    try:
        stmts = recorded(storage)
        answer = await call(storage)
        return _snapshot_answer(answer), stmts.verbs()
    finally:
        await storage.close()


def _cases() -> list[
    tuple[str, Callable[[], Awaitable[InMemoryStorage]], Callable[[InMemoryStorage], Awaitable[Outcome]]]
]:
    cases: list[
        tuple[str, Callable[[], Awaitable[InMemoryStorage]], Callable[[InMemoryStorage], Awaitable[Outcome]]]
    ] = []

    def add(
        name: str,
        call: Callable[[InMemoryStorage], Awaitable[Outcome]],
        posture: Posture = "none",
    ) -> None:
        cases.append((name, lambda p=posture: _make_world(p), call))

    # 14 verbs x (named denied, named admitted, anon closed, anon open) + 2 membership verbs x 3 callers.
    verb_calls: dict[str, Callable[[InMemoryStorage, Authority], Awaitable[Outcome]]] = {
        "write": lambda s, a: s.write(entries=[Entry(path=Path("/work/new.md"), content="hi")], authority=a),
        "edit": lambda s, a: s.edit(path=Path("/work/a.md"), edits=[EditOperation("hello", "hey")], authority=a),
        "chmod": lambda s, a: s.chmod(path=Path("/work/a.md"), executable=True, authority=a),
        "delete": lambda s, a: s.delete(path=Path("/work/a.md"), authority=a),
        "restore": lambda s, a: s.restore(path=Path("/work/gone.md"), authority=a),
        "destroy": lambda s, a: s.destroy(path=Path("/.vfs/trash/work/gone.md"), authority=a),
        "mkdir": lambda s, a: s.mkdir(path=Path("/work/sub"), authority=a),
        "mkedge": lambda s, a: s.mkedge(
            edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="see")], authority=a
        ),
        "rmedge": lambda s, a: s.rmedge(
            edges=[Edge(source=Path("/work/a.md"), target=Path("/work/b.md"), edge_type="rel")], authority=a
        ),
        "move": lambda s, a: s.move(operations=[ResolvedPair(Path("/work/a.md"), Path("/work/a2.md"))], authority=a),
        "copy": lambda s, a: s.copy(operations=[ResolvedPair(Path("/work/a.md"), Path("/work/a3.md"))], authority=a),
        "grant": lambda s, a: s.grant(path=Path("/work"), principal="carol", level="read", authority=a),
        "revoke": lambda s, a: s.revoke(path=Path("/work"), principal="bob", authority=a),
        "set_posture": lambda s, a: s.set_posture(path=Path("/work"), posture="read", authority=a),
    }

    for op, fn in verb_calls.items():
        add(f"{op}_named_denied", lambda s, f=fn: f(s, BOB), "none")
        add(f"{op}_named_admitted", lambda s, f=fn: f(s, ALICE), "none")
        add(f"{op}_anon_closed", lambda s, f=fn: f(s, ANON), "none")
        add(f"{op}_anon_open", lambda s, f=fn: f(s, ANON), "read_write")

    for op, fn in {
        "add_member": lambda s, a: s.add_member(group="group:eng", member="alice", authority=a),
        "remove_member": lambda s, a: s.remove_member(group="group:eng", member="alice", authority=a),
    }.items():
        add(f"{op}_named_denied", lambda s, f=fn: f(s, ALICE), "none")
        add(f"{op}_anon_closed", lambda s, f=fn: f(s, ANON), "none")
        add(f"{op}_anon_open", lambda s, f=fn: f(s, ANON), "read_write")
        add(f"{op}_system_ok", lambda s, f=fn: f(s, SYSTEM), "none")

    # Special cases from the spec: preludes, restore/destroy edge cases, rmedge unnamed target, unlawful grant
    add(
        "write_bodiless_at_unwritable",
        lambda s: s.write(entries=[Entry(path=Path("/priv/x.bin"), source="bytes")], authority=BOB),
    )
    add(
        "write_append_two_files",
        lambda s: s.write(
            entries=[Entry(path=Path("/work/a.md"), content="x"), Entry(path=Path("/work/b.md"), content="y")],
            append=True,
            authority=ALICE,
        ),
    )
    add(
        "write_append_executable",
        lambda s: s.write(
            entries=[Entry(path=Path("/work/a.md"), content="x", executable=True)], append=True, authority=ALICE
        ),
    )
    add(
        "write_append_absent",
        lambda s: s.write(
            entries=[Entry(path=Path("/work/a.md"), content="x")],
            if_vids={Path("/work/a.md"): ABSENT},
            append=True,
            authority=ALICE,
        ),
    )
    add("destroy_bad_address", lambda s: s.destroy(path=Path("/work/a.md"), authority=BOB))
    add("destroy_hidden", lambda s: s.destroy(path=Path("/.vfs/trash/priv/gone.md"), authority=ALICE))
    add("destroy_missing", lambda s: s.destroy(path=Path("/.vfs/trash/priv/never.md"), authority=ALICE))
    add("restore_hidden", lambda s: s.restore(path=Path("/priv/gone.md"), authority=ALICE))
    add("restore_missing", lambda s: s.restore(path=Path("/priv/never.md"), authority=ALICE))
    add(
        "restore_two_row_denied_then_stale",
        lambda s: s.restore(
            paths=[Path("/priv/gone.md"), Path("/work/gone.md")],
            if_vids={Path("/work/gone.md"): "0" * 20},
            authority=ALICE,
        ),
    )
    add(
        "restore_two_row_stale_then_denied",
        lambda s: s.restore(
            paths=[Path("/work/gone.md"), Path("/priv/gone.md")],
            if_vids={Path("/work/gone.md"): "0" * 20},
            authority=ALICE,
        ),
    )
    add(
        "rmedge_unnamed_target",
        lambda s: s.rmedge(
            edges=[Edge(source=Path("/work/a.md"), target=Path("/priv/secret.md"), edge_type="rel")],
            authority=ALICE,
        ),
    )
    add("grant_unlawful_everyone", lambda s: s.grant(path=Path("/work"), principal="*", level="read", authority=ALICE))
    add("destroy_head_closed_posture", lambda s: s.destroy(path=Path(TRASH_ROOT), authority=ALICE), "none")
    cases.append(
        (
            "destroy_head_open_ok",
            lambda: _make_expired_head_world(below_open=False),
            lambda s: s.destroy(path=Path(TRASH_ROOT), authority=ALICE),
        )
    )
    cases.append(
        (
            "destroy_head_expired_below_open",
            lambda: _make_expired_head_world(below_open=True),
            lambda s: s.destroy(path=Path(TRASH_ROOT), authority=ALICE),
        )
    )
    return cases


@pytest.fixture(scope="module")
def runs() -> dict[str, tuple[dict[str, Any], list[str]]]:
    """What :func:`_runs_of_the_cases` keeps between the two tests that read it."""
    return {}


async def _runs_of_the_cases(
    runs: dict[str, tuple[dict[str, Any], list[str]]],
) -> dict[str, tuple[dict[str, Any], list[str]]]:
    """Each case's answer and its statements' verbs, run by whichever test of a process asks first.

    Run in a test's own call and not in the fixture, so the suite's guards watch the cases as they watch any test.
    """
    for name, setup, call in _cases():
        if name not in runs:
            runs[name] = await _run_case(setup, call)
    return runs


async def test_each_verbs_answers_are_unchanged(runs: dict[str, tuple[dict[str, Any], list[str]]]) -> None:
    """Every mutating verb answers identically to the recorded pre-refactor fixture."""
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for name, (answer, _) in (await _runs_of_the_cases(runs)).items():
        assert answer == expected[name]["answer"], name


async def test_each_verbs_statements_are_unchanged(runs: dict[str, tuple[dict[str, Any], list[str]]]) -> None:
    """Every mutating verb issues the exact recorded statement sequence."""
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for name, (_, verbs) in (await _runs_of_the_cases(runs)).items():
        recorded_verbs = expected[name]["statements"]
        assert verbs == recorded_verbs, (name, verbs, recorded_verbs)


async def test_admits_covers_the_verb_preludes(monkeypatch: Any) -> None:
    """``admits`` enforces ``accept_body``, ``restore(to=...)``, and ``move``/``copy`` ``if_dest_vids`` preludes."""
    storage = InMemoryStorage()
    try:
        assert (await storage.first_touch()).success
        # accept_body: explicit system allowed, non-system and None refused, generic floor unsupported.
        assert (await storage.admits(AcceptBodyCall(path=Path("/a.txt")), authority=SYSTEM)).success is True
        for bad_who in (None, ALICE):
            refused = await storage.admits(AcceptBodyCall(path=Path("/a.txt")), authority=bad_who)
            assert not refused.success and refused.errors[0].kind is ErrorKind.permission_denied
        with monkeypatch.context() as mp:
            mp.setattr(storage._host, "_profile", GENERIC)
            unsup = await storage.admits(AcceptBodyCall(path=Path("/a.txt")), authority=SYSTEM)
            assert not unsup.success and unsup.errors[0].kind is ErrorKind.unsupported

        # restore(to=...) prelude checks: paths+to, invalid to, and to=ROOT.
        bad_restores = [
            RestoreCall(paths=[Path("/a.txt")], to=Path("/b.txt")),
            RestoreCall(path=Path("/a.txt"), to=Path("/.vfs/trash/b.txt")),
            RestoreCall(path=Path("/a.txt"), to=ROOT),
        ]
        for call in bad_restores:
            res = await storage.admits(call, authority=ALICE)
            assert not res.success and res.errors[0].kind is ErrorKind.invalid

        # move/copy if_dest_vids without replace=True refused before opening a session.
        pair = [ResolvedPair(src=Path("/a.txt"), dest=Path("/b.txt"))]
        for call in (
            MoveCall(operations=pair, replace=False, if_dest_vids={Path("/b.txt"): ABSENT}),
            CopyCall(operations=pair, replace=False, if_dest_vids={Path("/b.txt"): ABSENT}),
        ):
            res = await storage.admits(call, authority=ALICE)
            assert not res.success and res.errors[0].kind is ErrorKind.invalid

        # system head destroy admits clamps overflowing trash_days to datetime.min UTC.
        assert (await storage.set_trash_days(10_000_000)).success
        assert (await storage.admits(DestroyCall(path=Path(TRASH_ROOT)), authority=SYSTEM)).success is True
    finally:
        await storage.close()
