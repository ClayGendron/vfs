"""Trial: every engine vfs makes in a process shares one cache of compiled statements, keyed by the dialect's facts."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy.util import LRUCache

from vfs.storage.backends.database import core

_STORE: Any = LRUCache(int(os.environ.get("T_COMPILED_SIZE", "6000")))
COUNTS = {"hit": 0, "miss": 0}
_FACTS: dict[tuple[Any, ...], int] = {}
_SCALARS = (str, int, float, bool, type(None), tuple)


def _facts(dialect: Any) -> int:
    facts = (type(dialect), *((k, v) for k, v in vars(dialect).items() if isinstance(v, _SCALARS)))
    try:
        return _FACTS.setdefault(facts, len(_FACTS))
    except TypeError:
        return -id(dialect)


class Shared:
    """The mapping one engine is given: its own dialect in a key stands for that dialect's facts in the store."""

    def __init__(self) -> None:
        self.size_alert = None

    def get(self, key: Any, default: Any = None) -> Any:
        found = _STORE.get((_facts(key[0]), *key[1:]), default)
        COUNTS["miss" if found is None else "hit"] += 1
        return found

    def __setitem__(self, key: Any, value: Any) -> None:
        _STORE[(_facts(key[0]), *key[1:])] = value

    def __getitem__(self, key: Any) -> Any:
        return _STORE[(_facts(key[0]), *key[1:])]

    def __contains__(self, key: Any) -> bool:
        return (_facts(key[0]), *key[1:]) in _STORE

    def __len__(self) -> int:
        return len(_STORE)

    def clear(self) -> None:
        _STORE.clear()


_MAKE = core.create_async_engine


def make(*args: Any, **kwargs: Any) -> Any:
    engine = _MAKE(*args, **kwargs)
    engine.sync_engine._compiled_cache = Shared()
    return engine


core.create_async_engine = make


def pytest_terminal_summary(terminalreporter: Any) -> None:
    terminalreporter.write_line(f"compiled statements in this process: {COUNTS}, facts {len(_FACTS)}, held {len(_STORE)}")
