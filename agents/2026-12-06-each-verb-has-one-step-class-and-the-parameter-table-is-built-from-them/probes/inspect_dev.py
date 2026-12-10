"""Inspect live Op, ALL_OPS, PARAMS, RULES, VALUE_RULES, and AsyncVirtualFileSystem signatures on dev."""

from __future__ import annotations

import inspect
from pathlib import Path as FsPath
from typing import get_args

from vfs.base import AsyncVirtualFileSystem
from vfs.ops import (
    ALL_OPS,
    DEVELOPER_OPS,
    EXEC_OPS,
    GRANT_OPS,
    GRANT_WRITE_OPS,
    KEYED_OPS,
    MODE_OPS,
    MUTATING_OPS,
    READ_OPS,
    TWO_PATH_OPS,
    WRITE_GATED_OPS,
    Op,
)
from vfs.params import PARAMS, RULES, VALUE_RULES, ParamKind

op_order = get_args(Op)
params_order = tuple(PARAMS.keys())

print(f"Op count: {len(op_order)}")
print(f"ALL_OPS count: {len(ALL_OPS)}")
print(f"Op order: {op_order}")
print(f"PARAMS order: {params_order}")
print(f"Op order == PARAMS order: {op_order == params_order}")
print()
print(f"MUTATING_OPS ({len(MUTATING_OPS)}): {sorted(MUTATING_OPS)}")
print(f"MODE_OPS ({len(MODE_OPS)}): {sorted(MODE_OPS)}")
print(f"TWO_PATH_OPS ({len(TWO_PATH_OPS)}): {sorted(TWO_PATH_OPS)}")
print(f"READ_OPS ({len(READ_OPS)}): {sorted(READ_OPS)}")
print(f"EXEC_OPS ({len(EXEC_OPS)}): {sorted(EXEC_OPS)}")
print(f"GRANT_OPS ({len(GRANT_OPS)}): {sorted(GRANT_OPS)}")
print(f"GRANT_WRITE_OPS ({len(GRANT_WRITE_OPS)}): {sorted(GRANT_WRITE_OPS)}")
print(f"WRITE_GATED_OPS ({len(WRITE_GATED_OPS)}): {sorted(WRITE_GATED_OPS)}")
print(f"KEYED_OPS ({len(KEYED_OPS)}): {sorted(KEYED_OPS)}")
print(f"DEVELOPER_OPS ({len(DEVELOPER_OPS)}): {sorted(DEVELOPER_OPS)}")
print()

total_rows = sum(len(specs) for specs in PARAMS.values())
total_non_call_rows = sum(
    1 for specs in PARAMS.values() for s in specs if s.kind not in ("authority", "request_key")
)
total_rules = sum(len(r) for r in RULES.values())
total_value_rules = sum(len(r) for r in VALUE_RULES.values())
params_src = FsPath("src/vfs/params.py").read_text()
paramspec_calls = params_src.count("ParamSpec(")

print(f"Total PARAMS verbs: {len(PARAMS)}")
print(f"Total PARAMS rows: {total_rows}")
print(f"Total non-call rows (step fields): {total_non_call_rows}")
print(f"Total RULES ops: {len(RULES)}, total ShapeRules: {total_rules}")
print(f"Total VALUE_RULES ops: {len(VALUE_RULES)}, total ValueRules: {total_value_rules}")
print(f"ParamSpec( calls in src/vfs/params.py: {paramspec_calls}")
print(f"ParamKind values ({len(get_args(ParamKind))}): {get_args(ParamKind)}")
print()

# Check every row against its AsyncVirtualFileSystem signature
print("=== PER-VERB ROWS & SIGNATURE COMPARISON ===")
required_nullable_rows = []
non_nullable_rows = []
paths_rows = []
sig_mismatches = []
default_types = set()

for op in op_order:
    specs = PARAMS[op]
    sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
    sig_params = {k: v for k, v in sig.parameters.items() if k != "self"}
    print(f"\n[{op}] ({len(specs)} rows, write_gated={op in WRITE_GATED_OPS}, keyed={op in KEYED_OPS})")
    for s in specs:
        p = sig_params[s.name]
        sig_req = p.default is inspect.Parameter.empty
        sig_ann = p.annotation
        sig_has_none = "None" in str(sig_ann)
        spec_holds_none_rule = s.nullable and not s.required
        default_types.add(type(s.default).__name__)
        if s.required and s.nullable:
            required_nullable_rows.append((op, s.name, s.kind, str(sig_ann)))
        if not s.nullable:
            non_nullable_rows.append((op, s.name, s.kind, s.required, s.default, str(sig_ann)))
        if s.name == "paths":
            paths_rows.append((op, s.kind, s.nullable, s.required, s.default, str(sig_ann)))
        if sig_req != s.required:
            sig_mismatches.append((op, s.name, "required", s.required, sig_req))
        if not sig_req and (p.default != s.default or type(p.default) is not type(s.default)):
            sig_mismatches.append((op, s.name, "default", s.default, p.default))
        if spec_holds_none_rule != sig_has_none:
            sig_mismatches.append((op, s.name, "none_in_ann", spec_holds_none_rule, sig_ann))
        print(
            f"  {s.name:15s} kind={s.kind:11s} req={str(s.required):5s} null={str(s.nullable):5s} "
            f"min={str(s.minimum):4s} max={str(s.maximum):10s} "
            f"default={s.default!r:14s} sig_ann={sig_ann}"
        )

print("\n=== SUMMARY CHECKS ===")
print(f"Rows with required=True and nullable=True ({len(required_nullable_rows)}):")
for r in required_nullable_rows:
    print(" ", r)
print(f"\nRows with nullable=False ({len(non_nullable_rows)}):")
for r in non_nullable_rows:
    print(" ", r)
print(f"\nRows named 'paths' ({len(paths_rows)}):")
for r in paths_rows:
    print(" ", r)
print(f"\nSignature mismatches vs (nullable and not required) rule ({len(sig_mismatches)}):")
for m in sig_mismatches:
    print(" ", m)
print(f"\nDefault value types across all rows: {sorted(default_types)}")

# Check signature parameter order vs PARAMS order (dropping authority and request_key)
print("\n=== SIGNATURE ORDER VS PARAMS ORDER (EXCLUDING CALL ROWS) ===")
order_diffs = []
for op in op_order:
    spec_names = [s.name for s in PARAMS[op] if s.kind not in ("authority", "request_key")]
    sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
    sig_names = [k for k in sig.parameters if k not in ("self", "authority", "request_key")]
    if spec_names != sig_names:
        order_diffs.append((op, spec_names, sig_names))
print(f"Order diffs (excluding authority, request_key): {order_diffs}")

# Also check full order including authority and request_key
full_order_diffs = []
for op in op_order:
    spec_names = [s.name for s in PARAMS[op]]
    sig = inspect.signature(getattr(AsyncVirtualFileSystem, op))
    sig_names = [k for k in sig.parameters if k != "self"]
    if spec_names != sig_names:
        full_order_diffs.append((op, spec_names, sig_names))
print(f"Full order diffs (including call rows): {full_order_diffs}")

# Check authority is always last and request_key is always second-to-last for KEYED_OPS
for op in op_order:
    names = [s.name for s in PARAMS[op]]
    assert names[-1] == "authority", (op, names)
    if op in KEYED_OPS:
        assert names[-2] == "request_key", (op, names)
    else:
        assert "request_key" not in names, (op, names)
print("Call row placement verified for all 26 ops.")

# Check shared module constants in params.py
import vfs.params as vp

shared = [
    (name, getattr(vp, name))
    for name in dir(vp)
    if name.startswith("_") and isinstance(getattr(vp, name), vp.ParamSpec)
]
print(f"\nShared ParamSpec constants in src/vfs/params.py ({len(shared)}):")
for name, spec in shared:
    used_by = [op for op in op_order if any(s is spec for s in PARAMS[op])]
    print(f"  {name:16s} -> {spec.name} ({spec.kind}) used by {len(used_by)} ops: {used_by}")

# Check ParamKind usage across PARAMS
from collections import Counter

kind_counts = Counter(s.kind for specs in PARAMS.values() for s in specs)
print(f"\nParamKind counts across all rows ({len(kind_counts)} kinds):")
for k in get_args(ParamKind):
    print(f"  {k:12s}: {kind_counts[k]}")
