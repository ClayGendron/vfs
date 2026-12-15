"""Each typed storage call has exactly the fields and defaults of the storage verb and the judgement it stands for.

A call built with a default omitted must equal the call with it written out, or a stored replay is missed;
the defaults are therefore pinned to the verb's own signature, not to the call class alone.
"""

from __future__ import annotations

import dataclasses
import inspect
from typing import TYPE_CHECKING, Any

import pytest

from vfs.ops import KEYED_OPS, WRITE_GATED_OPS
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.backends.database import judgements as judgements_module
from vfs.storage.calls import CHANGING_CALL_TYPES, KEYED_CALL_TYPES

if TYPE_CHECKING:
    from collections.abc import Callable

    from vfs.ops import Op

_REQUIRED = "<required>"


def _call_shape(cls: type[Any]) -> dict[str, object]:
    return {f.name: _REQUIRED if f.default is dataclasses.MISSING else f.default for f in dataclasses.fields(cls)}


def _keyword_shape(fn: Callable[..., object], *, dropped: frozenset[str]) -> dict[str, object]:
    shape: dict[str, object] = {}
    for name, param in inspect.signature(fn).parameters.items():
        if name in dropped or param.kind is not inspect.Parameter.KEYWORD_ONLY:
            continue
        shape[name] = _REQUIRED if param.default is inspect.Parameter.empty else param.default
    return shape


def test_the_call_tables_cover_the_changing_and_the_keyed_verbs() -> None:
    assert set(CHANGING_CALL_TYPES) == set(WRITE_GATED_OPS)
    assert set(KEYED_CALL_TYPES) == set(KEYED_OPS)
    assert all(cls.op == op for op, cls in CHANGING_CALL_TYPES.items())


@pytest.mark.parametrize("op", sorted(CHANGING_CALL_TYPES))
def test_a_calls_fields_and_defaults_equal_the_storage_verbs(op: Op) -> None:
    verb = getattr(DatabaseStorage, op)
    expected = _keyword_shape(verb, dropped=frozenset({"self", "request_key", "authority", "filing"}))
    assert _call_shape(CHANGING_CALL_TYPES[op]) == expected


@pytest.mark.parametrize("op", sorted(op for op in CHANGING_CALL_TYPES if hasattr(judgements_module, f"judge_{op}")))
def test_a_calls_fields_and_defaults_equal_its_judgements(op: Op) -> None:
    judge = getattr(judgements_module, f"judge_{op}")
    assert _call_shape(CHANGING_CALL_TYPES[op]) == _keyword_shape(judge, dropped=frozenset())
