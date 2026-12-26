"""One store of compiled statements for every engine vfs makes in a process.

SQLAlchemy keeps the statements it has compiled by engine, and each test
makes an engine of its own, so each test compiled the same statements
again. Here every engine reads and fills one store, by the execution
option ``compiled_cache`` that SQLAlchemy documents for the purpose.
``tests/conftest.py`` registers this module as a plugin, which gives the
option to each engine :mod:`vfs.storage.backends.database.core` makes.

SQLAlchemy's key for a statement holds the engine's dialect and the
statement's own parts, its tables themselves among them, so a statement
for another schema or another shape of a table has another key. The
dialect is one object an engine, and here its facts stand in for it: its
class, its version, its budgets, its flags and its hooks. Two engines
share a statement only where every one of those is equal. A helper object,
such as the identifier preparer or the type compiler, is told by its class,
so a test that changes one takes ``statements_of_one_engine``.

A test that counts what one engine keeps takes the fixture
``statements_of_one_engine``, and its engines keep SQLAlchemy's own cache.
"""

from __future__ import annotations

import itertools
from collections.abc import MutableMapping
from typing import TYPE_CHECKING, Any, Final

import pytest
from sqlalchemy.engine import Dialect
from sqlalchemy.util import LRUCache, memoized_instancemethod, memoized_property

from vfs.storage.backends.database import core

if TYPE_CHECKING:
    from collections.abc import Iterator

    from sqlalchemy.ext.asyncio import AsyncEngine

STATEMENTS_KEPT: Final = 6_000
"""Compiled statements the store holds before it drops the oldest: a run of the suite compiles fewer that recur."""

_STORE: MutableMapping[Any, Any] = LRUCache(STATEMENTS_KEPT)
_NUMBERS: Final[dict[tuple[Any, ...], int]] = {}
"""A number for each set of a dialect's facts, so that a key holds the number and not the facts."""
_NEXT: Final = itertools.count()
_OWN: Final = core.create_async_engine
_TIMES: Final = frozenset({"_invalidate_schema_cache_asof"})
"""When asyncpg last saw a table made or changed, which the dialect holds."""
_PLAIN: Final = (str, int, float, tuple, type(None))


class SharedStatements(MutableMapping[Any, Any]):
    """The mapping an engine is given: the shared store, under keys that name a dialect by its facts."""

    def __getitem__(self, key: Any) -> Any:
        return _STORE[_shared_key(key)]

    def __setitem__(self, key: Any, compiled: Any) -> None:
        _STORE[_shared_key(key)] = compiled

    def __delitem__(self, key: Any) -> None:
        del _STORE[_shared_key(key)]

    def __iter__(self) -> Iterator[Any]:
        return iter(_STORE)

    def __len__(self) -> int:
        return len(_STORE)


def pytest_configure() -> None:
    """Give the shared store to each engine vfs makes from now on."""
    vars(core)["create_async_engine"] = _create_async_engine


def facts_of(dialect: Dialect) -> tuple[Any, ...]:
    """Everything that tells *dialect* from another, but what its use leaves on it: a memo, or a time."""
    kind = type(dialect)
    told = ((name, held) for name, held in vars(dialect).items() if not _is_left_by_use(kind, name, held))
    return (kind, *((name, _fact(held)) for name, held in told))


@pytest.fixture
def statements_of_one_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Leave each engine a test makes the cache SQLAlchemy gives it."""
    monkeypatch.setattr(core, "create_async_engine", _OWN)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _create_async_engine(*args: Any, **kwargs: Any) -> AsyncEngine:
    engine = _OWN(*args, **kwargs)
    engine.update_execution_options(compiled_cache=SharedStatements())
    return engine


def _shared_key(key: Any) -> tuple[Any, ...]:
    """SQLAlchemy's *key* with the number of its dialect's facts in the dialect's place."""
    if not isinstance(key, tuple) or not key or not isinstance(key[0], Dialect):
        msg = (
            f"SQLAlchemy's key for a compiled statement no longer begins with the dialect: {key!r:.200}. "
            "Read the new key and change tests/support/shared_statements.py, or engines share what they must not"
        )
        raise RuntimeError(msg)
    facts = facts_of(key[0])
    number = _NUMBERS.get(facts)
    if number is None:
        number = _NUMBERS.setdefault(facts, next(_NEXT))
    return (number, *key[1:])


def _is_left_by_use(kind: type[Dialect], name: str, held: Any) -> bool:
    """Whether an attribute is worked out from the others when first asked for, or is a time."""
    if name in _TIMES or isinstance(getattr(kind, name, None), memoized_property):
        return True
    return getattr(held, "__qualname__", "").startswith(f"{memoized_instancemethod.__name__}.")


def _fact(held: Any) -> Any:
    """What tells one value of a dialect from another: a plain value or a hook itself, and a helper object's class."""
    if isinstance(held, _PLAIN) or callable(held):
        return held
    return repr(held) if isinstance(held, (dict, list, set, frozenset)) else type(held)
