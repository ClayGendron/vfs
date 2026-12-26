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

A contract test that sends calls at once, closes a storage or stages a
seam is one that a single connection may answer differently, so it
names one side or the other: :func:`asked_again_on`, or
:func:`left_to_the_file` with the reason asking again shows nothing.
``tests/storage/test_legs.py`` finds the ones that say neither.
"""

from __future__ import annotations

import ast
import inspect
from enum import Enum
from typing import TYPE_CHECKING, Any, Final, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

F = TypeVar("F", bound="Callable[..., Any]")
C = TypeVar("C", bound=type)

# The names in a test's body, or in a helper's it calls, that one connection may answer differently.
ONE_CONNECTION_TELLS: Final = frozenset(
    {"gather", "create_task", "ensure_future", "TaskGroup", "start_soon", "close", "closed", "seams"}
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
    contract's fixtures and helpers stay.
    """

    def thin(cls: C) -> C:
        for name, contract in list(contract_tests(*cls.__mro__)):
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
    """The tests of *contract* that hold one of :data:`ONE_CONNECTION_TELLS` and say nothing of the in-memory leg."""
    module = inspect.getmodule(contract)
    assert module is not None
    tree = ast.parse(inspect.getsource(module)).body
    helpers = {node.name: _names(node) for node in tree if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)}
    [body] = [node.body for node in tree if isinstance(node, ast.ClassDef) and node.name == contract.__name__]
    silent = []
    for node in body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) or not node.name.startswith("test_"):
            continue
        reached = _names(node)
        for helper in sorted(reached & helpers.keys()):
            reached |= helpers[helper]
        test = vars(contract)[node.name]
        said = {*getattr(test, "__asked_again__", {}), *getattr(test, "__left_to_the_file__", {})}
        if reached & ONE_CONNECTION_TELLS and Leg.ONE_CONNECTION not in said:
            silent.append(node.name)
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


def _names(tree: ast.AST) -> set[str]:
    """Every name and attribute *tree* reads."""
    return {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)} | {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
    }
