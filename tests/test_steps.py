"""Tests for ``vfs.steps`` and the generated ``vfs.params.PARAMS`` table."""

from __future__ import annotations

import inspect
import json
from collections.abc import Mapping
from dataclasses import MISSING, FrozenInstanceError, dataclass, field, fields
from pathlib import Path as FilePath
from typing import Any, Literal, get_args, get_type_hints

import vfs.params as params_module
import vfs.steps as steps_module
from vfs import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.ops import ALL_OPS, KEYED_OPS, WRITE_GATED_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import PARAMS, RULES, VALUE_RULES, ParamSpec
from vfs.paths import Path
from vfs.steps import (
    _ROW_META,
    STEPS,
    ChmodStep,
    ExecStep,
    Mutation,
    Step,
    WriteStep,
    rows_of,
)
from vfs.storage.replace import EditOperation
from vfs.vid import Vid

FIXTURE = FilePath(__file__).resolve().parent / "fixtures" / "params" / "table.json"

_BASE_TYPE_FOR_KIND: dict[str, Any] = {
    "path": Path,
    "str": str,
    "int": int,
    "bool": bool,
    "bytes": bytes,
    "dict": Mapping[str, Any],
    "str_map": Mapping[str, str],
    "vid": Vid | Literal["absent"],
    "vids": Mapping[str, Vid | Literal["absent"]],
    "str_seq": tuple[str, ...],
    "path_seq": tuple[Path, ...],
    "str_set": frozenset[str],
    "range": ByteRange,
    "entries": tuple[Entry, ...],
    "edits": tuple[EditOperation, ...],
    "edges": tuple[Edge, ...],
    "pairs": tuple[TwoPathOperation, ...],
}

_REQUIRED_SAMPLE_FOR_KIND: dict[str, Any] = {
    "path": Path("/x"),
    "str": "x",
    "bool": True,
    "int": 1,
    "bytes": b"x",
}


def _serialize_spec(spec: ParamSpec) -> dict[str, Any]:
    default = list(spec.default) if isinstance(spec.default, tuple) else spec.default
    return {
        "name": spec.name,
        "kind": spec.kind,
        "required": spec.required,
        "nullable": spec.nullable,
        "minimum": spec.minimum,
        "maximum": spec.maximum,
        "choices": sorted(spec.choices) if spec.choices is not None else None,
        "default": default,
        "default_type": type(spec.default).__name__,
        "doc": spec.doc,
    }


def test_every_op_has_one_step_class() -> None:
    assert tuple(STEPS) == get_args(Op)
    assert set(STEPS) == ALL_OPS
    assert len(STEPS) == len(ALL_OPS)
    for op, step_type in STEPS.items():
        assert issubclass(step_type, Step), op
        assert step_type.verb == op
        expected_name = "".join(part.capitalize() for part in op.split("_")) + "Step"
        assert step_type.__name__ == expected_name
    assert not hasattr(steps_module, "RunStep")


def test_mutation_is_the_write_gated_ops() -> None:
    mutations = {op for op, step_type in STEPS.items() if issubclass(step_type, Mutation)}
    assert mutations == WRITE_GATED_OPS
    assert len(mutations) == len(WRITE_GATED_OPS)
    assert issubclass(ChmodStep, Mutation)
    assert issubclass(ExecStep, Step)
    assert not issubclass(ExecStep, Mutation)


def test_the_table_built_equals_the_frozen_table() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    expected_params = fixture["params"]
    assert set(PARAMS) == set(expected_params)
    for op, expected_rows in expected_params.items():
        actual_rows = [_serialize_spec(spec) for spec in PARAMS[op]]
        assert actual_rows == expected_rows, op


def test_the_rules_are_unchanged() -> None:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert {op: [repr(r) for r in rules] for op, rules in RULES.items()} == fixture["rules"]
    assert {op: [repr(r) for r in rules] for op, rules in VALUE_RULES.items()} == fixture["value_rules"]


def test_params_py_writes_no_row() -> None:
    source = FilePath(params_module.__file__).read_text(encoding="utf-8")
    assert source.count("ParamSpec(") == 0


def test_the_call_rows_close_each_verb() -> None:
    for op, specs in PARAMS.items():
        assert specs[-1].name == "authority" and specs[-1].kind == "authority", op
        if op in KEYED_OPS:
            assert specs[-2].name == "request_key" and specs[-2].kind == "request_key", op
        else:
            assert all(spec.name != "request_key" for spec in specs), op


def test_no_step_class_has_a_call_row_as_a_field() -> None:
    for op, step_type in STEPS.items():
        for spec in rows_of(step_type):
            assert spec.kind not in ("authority", "request_key"), (op, spec)


def test_non_row_base_fields_do_not_change_built_rows() -> None:
    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class ExtendedBase(Step):
        authority: object = None
        via: object = None
        paths: tuple[Path, ...] = field(init=False, default=())
        subtree: bool = field(init=False, default=False)

    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class SubStep(ExtendedBase):
        verb = "grants"
        path: Path = steps_module.param(  # noqa: RUF009
            "path", required=True, doc="list the grants on this path and its ancestors"
        )

    assert rows_of(SubStep) == rows_of(STEPS["grants"])


def test_each_class_follows_its_verbs_signature() -> None:
    for op, step_type in STEPS.items():
        sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
        method_params = [
            (name, param.default)
            for name, param in sig.parameters.items()
            if name not in ("self", "authority", "request_key")
        ]
        step_params: list[tuple[str, object]] = []
        for f in fields(step_type):
            spec = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            row_name = spec.name or f.name
            default = inspect.Parameter.empty if f.default is MISSING else f.default
            step_params.append((row_name, default))
        assert [name for name, _ in step_params] == [name for name, _ in method_params], op
        for (s_name, s_default), (m_name, m_default) in zip(step_params, method_params, strict=True):
            assert s_name == m_name, (op, s_name, m_name)
            assert s_default == m_default and type(s_default) is type(m_default), (
                op,
                s_name,
                s_default,
                type(s_default),
                m_default,
                type(m_default),
            )


def test_each_field_type_follows_its_kind() -> None:
    for op, step_type in STEPS.items():
        hints = get_type_hints(step_type, include_extras=True)
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            row_name = spec.name or f.name
            if spec.kind == "str_seq" and row_name == "paths":
                base: Any = tuple[Path, ...]
            else:
                base = _BASE_TYPE_FOR_KIND[spec.kind]
            expected = base | None if (spec.nullable and not spec.required) else base
            assert hints[f.name] == expected, (op, f.name, hints[f.name], expected)


def test_paths_parameters_are_renamed_off_step_paths() -> None:
    scope_verbs = {"glob", "grep", "search"}
    batch_verbs = {"read", "stat", "ls", "chmod", "edit", "delete", "restore", "traverse"}
    found_scope: set[str] = set()
    found_batch: set[str] = set()
    for op, step_type in STEPS.items():
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            assert f.name != "paths", (op, f.name)
            if spec.name == "paths":
                if spec.kind == "str_seq":
                    assert f.name == "roots", (op, f.name)
                    found_scope.add(op)
                elif spec.kind == "path_seq":
                    assert f.name == "targets", (op, f.name)
                    found_batch.add(op)
                else:
                    raise AssertionError(f"unexpected paths kind on {op}: {spec.kind}")
    assert found_scope == scope_verbs
    assert found_batch == batch_verbs


def test_a_step_is_frozen() -> None:
    for op, step_type in STEPS.items():
        kwargs: dict[str, Any] = {}
        first_field: str | None = None
        for f in fields(step_type):
            spec: ParamSpec | None = f.metadata.get(_ROW_META)
            if spec is None:
                continue
            if first_field is None:
                first_field = f.name
            if spec.required:
                kwargs[f.name] = _REQUIRED_SAMPLE_FOR_KIND[spec.kind]
        instance = step_type(**kwargs)
        assert not hasattr(instance, "__dict__"), op
        assert first_field is not None
        try:
            step_type(None)  # ty: ignore[too-many-positional-arguments]
        except TypeError:
            pass
        else:
            raise AssertionError(f"{op} step accepted a positional argument")
        try:
            setattr(instance, first_field, None)
        except FrozenInstanceError:
            pass
        else:
            raise AssertionError(f"{op} step accepted mutation of {first_field}")


def test_a_steps_repr_holds_no_field() -> None:
    marker = "SUPER_SECRET_BODY_MARKER_9911"
    step = WriteStep(path=Path("/f"), content=marker)
    assert marker not in repr(step)
    for op, step_type in STEPS.items():
        assert step_type.__repr__ is object.__repr__, op
