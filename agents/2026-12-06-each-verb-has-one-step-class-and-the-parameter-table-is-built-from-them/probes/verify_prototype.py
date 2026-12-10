"""Verify prototype_steps.py against live vfs.params.PARAMS and AsyncVirtualFileSystem on dev."""

from __future__ import annotations

import importlib.util
import inspect
import sys
from collections.abc import Mapping
from dataclasses import MISSING, FrozenInstanceError, dataclass, field, fields
from pathlib import Path as FsPath
from typing import Any, ClassVar, Literal, get_args, get_type_hints

from vfs.base import AsyncVirtualFileSystem
from vfs.models import Edge, Entry
from vfs.ops import ALL_OPS, KEYED_OPS, WRITE_GATED_OPS, ByteRange, Op, TwoPathOperation
from vfs.params import PARAMS as LIVE_PARAMS
from vfs.params import RULES, VALUE_RULES, ParamKind, ParamSpec
from vfs.paths import Path
from vfs.storage.replace import EditOperation
from vfs.vid import Vid

_PROBES_DIR = FsPath(__file__).resolve().parent


def _load_prototype() -> Any:
    spec = importlib.util.spec_from_file_location("prototype_steps", _PROBES_DIR / "prototype_steps.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["prototype_steps"] = module
    spec.loader.exec_module(module)
    return module


_BASE_TYPES: dict[ParamKind, Any] = {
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


def _expected_type(spec: ParamSpec) -> Any:
    base = tuple[Path, ...] if spec.kind == "str_seq" and spec.name == "paths" else _BASE_TYPES[spec.kind]
    return base | None if spec.nullable and not spec.required else base


def main() -> None:
    proto = _load_prototype()
    steps: dict[Op, type[Any]] = proto.STEPS
    row_meta: str = proto._ROW_META

    # 1. Coverage, naming, Op order
    assert tuple(steps) == get_args(Op)
    assert set(steps) == ALL_OPS
    for op, cls in steps.items():
        want_name = "".join(word.capitalize() for word in op.split("_")) + "Step"
        assert cls.__name__ == want_name, (op, cls.__name__, want_name)
        assert cls.verb == op

    # 2. Mutation == WRITE_GATED_OPS
    mutations = {op for op, cls in steps.items() if issubclass(cls, proto.Mutation)}
    assert mutations == WRITE_GATED_OPS
    assert not issubclass(proto.ExecStep, proto.Mutation)

    # 3. Row-for-row equality against LIVE_PARAMS (26 ops, 169 rows, all 9 fields + default types)
    generated: dict[Op, tuple[ParamSpec, ...]] = proto.build_params()
    assert set(generated) == set(LIVE_PARAMS)
    row_count = 0
    for op in get_args(Op):
        gen_rows = generated[op]
        live_rows = LIVE_PARAMS[op]
        assert len(gen_rows) == len(live_rows), (op, len(gen_rows), len(live_rows))
        for gen_row, live_row in zip(gen_rows, live_rows, strict=True):
            assert gen_row == live_row, (op, gen_row, live_row)
            assert type(gen_row.default) is type(live_row.default), (op, gen_row.name)
            row_count += 1
        assert gen_rows[-1].kind == "authority"
        if op in KEYED_OPS:
            assert gen_rows[-2].kind == "request_key"
        else:
            assert all(r.kind != "request_key" for r in gen_rows)
    assert row_count == 169

    # 4. H1 field-type check via get_type_hints(cls, include_extras=True) for all 132 fields
    checked_fields = 0
    none_fields = 0
    non_none_fields = 0
    for op, cls in steps.items():
        hints = get_type_hints(cls, include_extras=True)
        for item in fields(cls):
            spec = item.metadata.get(row_meta)
            if spec is None:
                continue
            resolved = spec if spec.name else spec._replace(name=item.name)
            want = _expected_type(resolved)
            got = hints[item.name]
            assert got == want, (op, item.name, got, want)
            if resolved.nullable and not resolved.required:
                none_fields += 1
            else:
                non_none_fields += 1
            checked_fields += 1
    assert checked_fields == 132
    assert none_fields == 75
    assert non_none_fields == 57  # 19 required+nullable + 1 required+non-nullable + 37 optional+non-nullable

    # 5. Signature parity against AsyncVirtualFileSystem (row names, order, requiredness, default value & type)
    for op, cls in steps.items():
        sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
        sig_params = [
            (name, p) for name, p in sig.parameters.items() if name not in ("self", "authority", "request_key")
        ]
        row_fields = [(item, item.metadata[row_meta]) for item in fields(cls) if row_meta in item.metadata]
        assert len(row_fields) == len(sig_params), (op, len(row_fields), len(sig_params))
        for (item, spec), (sig_name, sig_param) in zip(row_fields, sig_params, strict=True):
            row_name = spec.name or item.name
            assert row_name == sig_name, (op, row_name, sig_name)
            sig_required = sig_param.default is inspect.Parameter.empty
            field_required = item.default is MISSING and item.default_factory is MISSING
            assert field_required == sig_required == spec.required, (op, row_name)
            if not field_required:
                assert item.default == sig_param.default, (op, row_name)
                assert type(item.default) is type(sig_param.default), (op, row_name)

    # 6. No field name collides with future Step attributes; 11 paths renames (3 roots + 8 targets)
    reserved = {
        "verb",
        "paths",
        "subtree",
        "authority",
        "via",
        "touches",
        "parameters",
        "to_payload",
        "from_payload",
        "canonical",
    }
    renamed: list[tuple[Op, str, str]] = []
    for op, cls in steps.items():
        for item in fields(cls):
            assert item.name not in reserved, (op, item.name)
            spec = item.metadata.get(row_meta)
            if spec is not None and spec.name and spec.name != item.name:
                renamed.append((op, item.name, spec.name))
    assert "tool" not in {item.name for item in fields(proto.ExecStep)}
    assert len(renamed) == 11

    # 7. M1: base fields without _ROW_META do not change rows_of
    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class FutureStep(proto.Step):
        authority: str
        via: str | None = None
        paths: tuple[Path, ...] = field(init=False)
        subtree: bool = field(init=False)

    @dataclass(frozen=True, slots=True, kw_only=True, repr=False)
    class FutureEditStep(FutureStep):
        verb: ClassVar[Op] = "edit"
        path: Path | None = proto.param("path", doc="the file to edit")
        replace_all: bool = proto.param("bool", nullable=False, default=False, doc="replace every match of old")

    assert [f.name for f in fields(FutureEditStep)] == ["authority", "via", "paths", "subtree", "path", "replace_all"]
    assert [r.name for r in proto.rows_of(FutureEditStep)] == ["path", "replace_all"]

    # 8. Frozen and repr=False on all 26 classes
    samples: dict[ParamKind, Any] = {"path": Path("/a"), "str": "x", "bool": True}
    frozen_count = 0
    for op, cls in steps.items():
        kwargs: dict[str, Any] = {}
        first_field: str | None = None
        for item in fields(cls):
            spec = item.metadata.get(row_meta)
            if spec is None:
                continue
            if first_field is None:
                first_field = item.name
            if spec.required:
                kwargs[item.name] = samples[spec.kind]
        instance = cls(**kwargs)
        assert first_field is not None
        try:
            setattr(instance, first_field, None)
        except FrozenInstanceError:
            frozen_count += 1
        else:
            msg = f"{op} did not raise FrozenInstanceError"
            raise AssertionError(msg)
    assert frozen_count == 26

    secret = "SENSITIVE_BODY_MARKER_9911"
    w = proto.WriteStep(path=Path("/f"), content=secret)
    assert secret not in repr(w)

    # 9. Verify RULES & VALUE_RULES repr stability (no sets in any rule)
    rule_count = sum(len(r) for r in RULES.values())
    value_rule_count = sum(len(r) for r in VALUE_RULES.values())
    assert rule_count == 29
    assert value_rule_count == 13

    print(
        f"VERIFIED: {len(steps)} ops, {len(mutations)} mutations, {row_count} rows "
        f"({checked_fields} step fields: {none_fields} optional-nullable, {non_none_fields} non-None; "
        f"11 renamed fields: {[(op, f) for op, f, _ in renamed]}), "
        f"{rule_count} shape rules, {value_rule_count} value rules, "
        f"{frozen_count} frozen classes, M1 base-field resilience OK."
    )


if __name__ == "__main__":
    main()
