"""Which conformance tests a leg asks beside the SQLite file, and why each one is asked again.

The SQLite file and Postgres on asyncpg run every contract whole. A leg
that sends the same SQL to the same engine asks only the tests whose
answer it can change, and each of those says so where it is written::

    @asked_again_on(
        Leg.ONE_CONNECTION,
        "callers wait for the one connection and meet no busy database",
    )
    async def test_twenty_create_only_writes_of_one_path_admit_one(
        self, storage
    ): ...


    @thinned(Leg.ONE_CONNECTION)
    class TestMemoryConformance(StorageContract, ...): ...

A contract test that sends calls at once, closes a storage, stages a
seam or calls the storage while it holds a session of it is one that a
single connection may answer differently, so it names one side or the
other: :func:`asked_again_on`, or :func:`left_to_the_file` with the
reason asking again shows nothing. ``tests/storage/test_legs.py`` finds
the ones that say neither.

It finds them in the source: the test's body, the contract's methods and
the functions under ``tests`` it names, and theirs, to any depth. Source
does not show all of it. A review looks for what these hide: a fixture,
a method of an object other than ``self``, a function reached through a
value or a string, a session opened by other means than ``async with
<storage>...session_factory()``, and any difference that has no name of
its own, such as a table that only one connection would keep.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from enum import Enum
from typing import TYPE_CHECKING, Any, Final, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

F = TypeVar("F", bound="Callable[..., Any]")
C = TypeVar("C", bound=type)

# The names in a test's body, or in a helper's it reaches, that one connection may answer differently.
ONE_CONNECTION_TELLS: Final = frozenset(
    {
        "gather",
        "create_task",
        "ensure_future",
        "TaskGroup",
        "start_soon",
        "as_completed",
        "wait",
        "close",
        "closed",
        "seams",
        "installed",
    }
)


class Leg(Enum):
    """A leg that repeats another leg's SQL, by the one thing it changes."""

    ONE_CONNECTION = "in-memory SQLite: one connection behind a lock, and no file to open again"
    SECOND_DRIVER = "psycopg on the server asyncpg answers for: binding, row counts, bulk inserts and error codes"


# ---------------------------------------------------------------------------
# What a contract test says of a leg
# ---------------------------------------------------------------------------


def asked_again_on(leg: Leg, why: str) -> Callable[[F], F]:
    """Mark a contract test that *leg* asks too, because of *why* it can answer differently there."""
    return _said("__asked_again__", leg, why)


def left_to_the_file(why: str) -> Callable[[F], F]:
    """Mark a contract test that races, closes or stages a seam and is not asked in memory, and *why* it need not be."""
    return _said("__left_to_the_file__", Leg.ONE_CONNECTION, why)


def reason_asked(test: Any, leg: Leg) -> str | None:
    """Why *leg* asks *test* again, or ``None`` when it does not."""
    return getattr(test, "__asked_again__", {}).get(leg)


# ---------------------------------------------------------------------------
# What a leg asks
# ---------------------------------------------------------------------------


def thinned(leg: Leg, *, whole: tuple[type, ...] = ()) -> Callable[[C], C]:
    """A class decorator that leaves *leg* the tests marked for it, and every test of the contracts in *whole*.

    An inherited test it does not ask is hidden by ``None`` of the same
    name, which pytest does not collect, so nothing is skipped and the
    contract's fixtures and helpers stay. A test the class writes itself
    is its own, and stays too.
    """

    def thin(cls: C) -> C:
        for name, contract in list(contract_tests(*cls.__mro__[1:])):
            if contract not in whole and reason_asked(getattr(cls, name), leg) is None:
                setattr(cls, name, None)
        return cls

    return thin


def contract_tests(*contracts: type) -> Iterator[tuple[str, type]]:
    """Each test the *contracts* define, by name, with the contract that defines it."""
    for contract in contracts:
        for name, member in vars(contract).items():
            if name.startswith("test_") and callable(member):
                yield name, contract


def silent_on_one_connection(contract: type) -> list[str]:
    """The tests of *contract* that reach a tell and say nothing of the in-memory leg.

    A tell is a name of :data:`ONE_CONNECTION_TELLS`, or a call of the
    storage inside a session it opened, which waits for ever on the one
    connection the session holds.
    """
    silent = []
    for name, _ in contract_tests(contract):
        test = vars(contract)[name]
        said = {*getattr(test, "__asked_again__", {}), *getattr(test, "__left_to_the_file__", {})}
        if Leg.ONE_CONNECTION not in said and _tells(test, contract):
            silent.append(name)
    return silent


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _said(attribute: str, leg: Leg, why: str) -> Callable[[F], F]:
    assert why.strip(), "a mark says why"

    def mark(test: F) -> F:
        setattr(test, attribute, {**getattr(test, attribute, {}), leg: why})
        return test

    return mark


def _tells(test: Callable[..., Any], contract: type) -> bool:
    """Whether *test*, a helper it names, or one of theirs at any depth holds a tell."""
    waiting: list[Callable[..., Any]] = [test]
    read: set[Callable[..., Any]] = set()
    while waiting:
        function = inspect.unwrap(waiting.pop())
        if function in read:
            continue
        read.add(function)
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
        if _names(tree) & ONE_CONNECTION_TELLS or _calls_inside_a_session(tree):
            return True
        waiting += _helpers(tree, function, contract)
    return False


def _calls_inside_a_session(tree: ast.AST) -> bool:
    """Whether *tree* calls a storage, or hands one to a helper, inside a session it opened from it."""
    for block in ast.walk(tree):
        if not isinstance(block, ast.AsyncWith):
            continue
        opened = [item.context_expr for item in block.items if "session_factory" in _names(item.context_expr)]
        if not opened:
            continue
        storages = {"storage"}.union(*({n.id for n in ast.walk(e) if isinstance(n, ast.Name)} for e in opened))
        for call in (node for part in block.body for node in ast.walk(part) if isinstance(node, ast.Call)):
            on = call.func.value if isinstance(call.func, ast.Attribute) else None
            given = [on, *call.args, *(keyword.value for keyword in call.keywords)]
            if any(isinstance(value, ast.Name) and value.id in storages for value in given):
                return True
    return False


def _helpers(tree: ast.AST, function: Callable[..., Any], contract: type) -> Iterator[Callable[..., Any]]:
    """The functions of ``tests`` that *tree* names: bare, through a module, or on ``self``."""
    home = inspect.getmodule(function)
    assert home is not None
    module = vars(home)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found = module.get(node.id)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            owner = contract if node.value.id == "self" else module.get(node.value.id)
            found = getattr(owner, node.attr, None) if inspect.ismodule(owner) or owner is contract else None
        else:
            continue
        if inspect.isfunction(found) and found.__module__.startswith("tests."):
            yield found


def _names(tree: ast.AST) -> set[str]:
    """Every name and attribute *tree* reads."""
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)} | {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
    }
