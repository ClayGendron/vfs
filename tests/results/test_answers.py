"""The table that names every verb's answer, and the refusal built from it."""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Any

import pytest

from tests.base.test_authority import CALLS
from vfs import AsyncSession, AsyncVirtualFileSystem, DatabaseStorage, InMemoryStorage, Session, VirtualFileSystem
from vfs.authority import Authority
from vfs.models import Change, EdgeChange, EntryRow, GrepHit, SearchHit, VersionRow
from vfs.ops import ALL_OPS, FRONT_METHODS, GRANT_OPS
from vfs.results import (
    ANSWERS,
    ErrorKind,
    Grants,
    Graph,
    Maintenance,
    Outcome,
    Ranking,
    Rows,
    Run,
    Rungs,
    Versions,
    as_answer,
    classified,
    refused,
)
from vfs.storage import RUNGS_AT, protocol

if TYPE_CHECKING:
    import pathlib

# The methods that answer and are no routed verb: a storage's maintenance and its rights probes.
_UNROUTED = frozenset({"rebuild", "refresh", "install_extensions", "holds", "admits"})
_FACES = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session)
# The names a return annotation may be written in: the answer types and the rows they hold.
_NAMES: dict[str, Any] = {
    "Outcome": Outcome,
    "Rows": Rows,
    "Run": Run,
    "Ranking": Ranking,
    "Graph": Graph,
    "Grants": Grants,
    "Maintenance": Maintenance,
    "Versions": Versions,
    "EntryRow": EntryRow,
    "VersionRow": VersionRow,
    "Change": Change,
    "EdgeChange": EdgeChange,
    "GrepHit": GrepHit,
    "SearchHit": SearchHit,
}

# ---------------------------------------------------------------------------
# The table
# ---------------------------------------------------------------------------


def test_every_verb_has_one_answer_type() -> None:
    """Breaks for a verb added with no answer named, or an answer named for no verb."""
    assert set(ANSWERS) == ALL_OPS | FRONT_METHODS | _UNROUTED
    assert all(issubclass(answer, Outcome) for answer in ANSWERS.values())
    by_answer = {
        Rows[EntryRow]: {"read", "stat", "ls", "tree", "glob"},
        Versions: {"versions"},
        Rows[Change]: {
            "write",
            "edit",
            "chmod",
            "delete",
            "restore",
            "destroy",
            "accept_body",
            "mkdir",
            "move",
            "copy",
        },
        Rows[EdgeChange]: {"mkedge", "rmedge"},
        Rows[GrepHit]: {"grep"},
        Ranking: {"search"},
        Graph: {"traverse"},
        Grants: set(GRANT_OPS),
        Run: {"cli", "exec"},
        Maintenance: {"rebuild", "refresh"},
        Outcome: {"install_extensions", "holds", "admits"},
    }
    for answer, ops in by_answer.items():
        assert {op for op, named in ANSWERS.items() if named is answer} == ops
    assert set().union(*by_answer.values()) == set(ANSWERS)
    assert issubclass(Ranking, Rows[SearchHit]) and Ranking.row_type() is SearchHit
    # An answer that holds no rows is no answer of rows, and has no length.
    for rowless in (Graph, Grants, Run, Maintenance):
        assert not issubclass(rowless, Rows) and "rows" not in rowless.model_fields, rowless
    # No verb answers with an unparametrized Rows: read by it, a row is its path alone.
    assert Rows not in ANSWERS.values()


def test_each_public_verb_declares_its_answer() -> None:
    """Breaks if a face, or the storage protocol, states another type than the one its answers are read by."""
    for face in _FACES:
        stated = {op: _declared(getattr(face, op)) for op in ALL_OPS | FRONT_METHODS}
        assert stated == {op: ANSWERS[op] for op in stated}, face.__name__
    stored = {
        name: _declared(method)
        for shape in vars(protocol).values()
        if inspect.isclass(shape) and getattr(shape, "_is_protocol", False)
        for name, method in vars(shape).items()
        if name in ANSWERS
    }
    assert set(stored) == set(ANSWERS) - FRONT_METHODS
    assert stored == {op: ANSWERS[op] for op in stored}


# ---------------------------------------------------------------------------
# A refusal
# ---------------------------------------------------------------------------


async def test_a_refusal_of_a_verb_is_an_empty_answer_of_its_type() -> None:
    """Breaks if the router refuses a verb with another verb's type, or with a row."""
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for op in sorted(ALL_OPS):
        answer = await getattr(fs, op)(**CALLS[op], authority="no authority")
        assert type(answer) is ANSWERS[op], op
        assert (answer.ops, answer.success, [e.kind for e in answer.errors]) == ((op,), False, [ErrorKind.invalid]), op
        assert not isinstance(answer, Rows) or answer.rows == (), op
    line = await fs.cli("ls /", limits=3)  # ty: ignore[invalid-argument-type]
    assert type(line) is Run
    assert (line.ops, line.success, line.stdout) == (("cli",), False, "")


async def test_a_storage_that_cannot_be_reached_refuses_each_verb_as_its_type(tmp_path: pathlib.Path) -> None:
    """Breaks if a storage's own runner refuses a verb with another verb's type: its file's directory is missing."""
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{tmp_path}/no/such/directory/x.sqlite")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        for op in sorted(ALL_OPS):
            answer = await getattr(fs, op)(**CALLS[op], authority=Authority.system())
            assert type(answer) is ANSWERS[op], op
            assert answer.success is False, op
            assert not isinstance(answer, Rows) or answer.rows == (), op
    finally:
        await fs.close()


def test_a_refusal_built_by_hand_is_the_tables_type_or_the_one_it_is_handed() -> None:
    """Breaks if ``refused`` builds a verb's refusal as another type, or answers for a verb the table lacks."""
    missing = classified(ErrorKind.not_found, detail="gone")
    denied = classified(ErrorKind.permission_denied, detail="no")
    answer = refused("read", missing, denied)
    assert type(answer) is Rows[EntryRow]
    assert (answer.ops, answer.errors, answer.rows, answer.success) == (("read",), [missing, denied], (), False)
    ran = refused("exec", missing)
    assert type(ran) is Run
    assert (ran.ops, ran.errors, ran.stdout, ran.success) == (("exec",), [missing], "", False)
    assert {op: type(refused(op, missing)) for op in ANSWERS} == ANSWERS
    with pytest.raises(KeyError):
        refused("no such verb", missing)
    # A helper that serves several verbs hands on the type it was given, and the refusal is that type.
    handed = refused("read", missing, answer=Outcome)
    assert type(handed) is Outcome and handed.errors == [missing]


def test_an_answer_is_held_to_the_type_it_was_asked_for() -> None:
    """Breaks if ``as_answer`` hands on an answer of another type, or refuses one of the type it was asked for."""
    listed = Rows[EntryRow](ops=("ls",))
    assert as_answer(listed, Rows[EntryRow]) is listed
    assert as_answer(listed, Outcome) is listed
    for other in (Rows[GrepHit], Ranking, Run):
        with pytest.raises(TypeError) as wrong:
            as_answer(listed, other)
        assert str(wrong.value) == f"expected an answer of {other.__name__}, and got one of Rows[EntryRow]"
    with pytest.raises(TypeError) as wrong:
        as_answer(Outcome(ops=("ls",)), Rows[EntryRow])
    assert str(wrong.value) == "expected an answer of Rows[EntryRow], and got one of Outcome"


def test_rungs_is_absent_from_answers() -> None:
    """Rungs is asked only in process, never stored or sent on the wire, so ANSWERS omits it."""
    assert RUNGS_AT not in ANSWERS
    assert Rungs not in ANSWERS.values()
    err = classified(ErrorKind.backend_unavailable, detail="offline")
    with pytest.raises(KeyError):
        refused(RUNGS_AT, err)
    answer = refused(RUNGS_AT, err, answer=Rungs)
    assert type(answer) is Rungs and answer.ops == (RUNGS_AT,) and answer.rungs is None and answer.errors == [err]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _declared(method: Any) -> Any:
    """The return annotation *method* states, read as a type from the names an answer is written in."""
    return eval(inspect.signature(method).return_annotation, dict(_NAMES))
