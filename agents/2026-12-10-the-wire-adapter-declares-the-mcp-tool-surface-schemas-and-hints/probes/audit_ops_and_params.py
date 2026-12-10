"""Audit ALL_OPS, AGENT_OPS, capabilities, PARAMS, ROW_FIELDS, and ANSWERS on dev@4cfbc4a."""

from __future__ import annotations

import asyncio
from typing import get_args

from vfs.base import AsyncVirtualFileSystem
from vfs.models import (
    Change,
    Edge,
    EdgeChange,
    EdgeRow,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Node,
    SearchHit,
    SearchRegion,
)
from vfs.ops import (
    ALL_OPS,
    DEVELOPER_OPS,
    EXEC_OPS,
    FRONT_METHODS,
    GRANT_OPS,
    GRANT_WRITE_OPS,
    KEYED_OPS,
    MANAGEMENT_METHODS,
    MODE_OPS,
    MUTATING_OPS,
    READ_OPS,
    TWO_PATH_OPS,
    WRITE_GATED_OPS,
    Op,
)
from vfs.params import PARAMS, RULES, VALUE_RULES, ParamKind
from vfs.results import ANSWERS, Grant, Grants, Graph, Maintenance, Membership, Outcome, Ranking, RelabelReport, Rows, Run
from vfs.results.maintenance import EmbeddingReport, RenderingReport
from vfs.results.projection import RENDER_ONLY_FIELDS, ROW_FIELDS, ROW_TYPES
from vfs.storage.backends.database import DatabaseStorage
from vfs.storage.replace import EditOperation


async def main() -> None:
    agent_ops = ALL_OPS - DEVELOPER_OPS
    print(f"ALL_OPS ({len(ALL_OPS)}): {sorted(ALL_OPS)}")
    print(f"Op literal ({len(get_args(Op))}): {list(get_args(Op))}")
    print(f"DEVELOPER_OPS ({len(DEVELOPER_OPS)}): {sorted(DEVELOPER_OPS)}")
    print(f"AGENT_OPS = ALL_OPS - DEVELOPER_OPS ({len(agent_ops)}): {sorted(agent_ops)}")
    print(f"READ_OPS ({len(READ_OPS)}): {sorted(READ_OPS)}")
    print(f"MUTATING_OPS ({len(MUTATING_OPS)}): {sorted(MUTATING_OPS)}")
    print(f"MODE_OPS ({len(MODE_OPS)}): {sorted(MODE_OPS)}")
    print(f"TWO_PATH_OPS ({len(TWO_PATH_OPS)}): {sorted(TWO_PATH_OPS)}")
    print(f"EXEC_OPS ({len(EXEC_OPS)}): {sorted(EXEC_OPS)}")
    print(f"GRANT_OPS ({len(GRANT_OPS)}): {sorted(GRANT_OPS)}")
    print(f"GRANT_WRITE_OPS ({len(GRANT_WRITE_OPS)}): {sorted(GRANT_WRITE_OPS)}")
    print(f"WRITE_GATED_OPS ({len(WRITE_GATED_OPS)}): {sorted(WRITE_GATED_OPS)}")
    print(f"KEYED_OPS ({len(KEYED_OPS)}): {sorted(KEYED_OPS)}")
    print(f"FRONT_METHODS ({len(FRONT_METHODS)}): {sorted(FRONT_METHODS)}")
    print(f"MANAGEMENT_METHODS ({len(MANAGEMENT_METHODS)}): {sorted(MANAGEMENT_METHODS)}")

    # Check presence of replay / destructive / agent constants in vfs.ops
    import vfs.ops as ops_mod

    for name in ("AGENT_OPS", "DESTRUCTIVE_OPS", "IDEMPOTENT_OPS", "REPLAY"):
        print(f"vfs.ops has {name}: {hasattr(ops_mod, name)}")

    # Capabilities check on DatabaseStorage (SQLite) and simulated generic floor
    db = DatabaseStorage(url="sqlite+aiosqlite:///:memory:")
    db_caps = db.capabilities()
    fs = AsyncVirtualFileSystem(storage=db)
    fs_caps = fs.capabilities()
    await fs.close()

    print(f"\nDatabaseStorage.capabilities() ({len(db_caps)}): {sorted(db_caps)}")
    print(f"AsyncVirtualFileSystem.capabilities() ({len(fs_caps)}): {sorted(fs_caps)}")
    print(f"AGENT_OPS & db_caps ({len(agent_ops & db_caps)}): {sorted(agent_ops & db_caps)}")
    print(f"AGENT_OPS - db_caps ({len(agent_ops - db_caps)}): {sorted(agent_ops - db_caps)}")
    generic_caps = db_caps - {"search"}
    print(f"AGENT_OPS & generic_caps ({len(agent_ops & generic_caps)}): {sorted(agent_ops & generic_caps)}")
    print(f"AGENT_OPS - generic_caps ({len(agent_ops - generic_caps)}): {sorted(agent_ops - generic_caps)}")

    # Audit ParamKind and every ParamSpec in AGENT_OPS
    print(f"\nParamKind ({len(get_args(ParamKind))}): {list(get_args(ParamKind))}")
    kinds_used: dict[str, list[str]] = {k: [] for k in get_args(ParamKind)}
    print("\n--- PARAMS for AGENT_OPS ---")
    for op in sorted(agent_ops):
        specs = PARAMS[op]
        print(f"\n[{op}] ({len(specs)} params) -> answer={ANSWERS[op]}")
        for s in specs:
            kinds_used[s.kind].append(f"{op}.{s.name}")
            parts = [f"kind={s.kind}"]
            if s.required:
                parts.append("REQUIRED")
            if not s.nullable:
                parts.append("non-null")
            if s.minimum is not None:
                parts.append(f"min={s.minimum}")
            if s.maximum is not None:
                parts.append(f"max={s.maximum}")
            if s.choices is not None:
                parts.append(f"choices={sorted(s.choices)}")
            if s.default is not None:
                parts.append(f"default={s.default!r}")
            print(f"  - {s.name}: {', '.join(parts)} | doc={s.doc!r}")

    print("\n--- ParamKind usage across AGENT_OPS ---")
    for kind, uses in kinds_used.items():
        print(f"  {kind:12s} ({len(uses):2d}): {uses}")

    print("\n--- RULES and VALUE_RULES counts in AGENT_OPS ---")
    for op in sorted(agent_ops):
        r = len(RULES.get(op, ()))
        vr = len(VALUE_RULES.get(op, ()))
        if r or vr:
            print(f"  {op:12s}: {r} shape rule(s), {vr} value rule(s)")

    print("\n--- ROW_FIELDS and models ---")
    print(f"ROW_FIELDS ({len(ROW_FIELDS)}): {sorted(ROW_FIELDS)}")
    print(f"RENDER_ONLY_FIELDS: {sorted(RENDER_ONLY_FIELDS)}")
    for cls in (*ROW_TYPES, EdgeRow, GrepLine, SearchRegion, Entry, Edge, Grant, Membership, RelabelReport, RenderingReport, EmbeddingReport, Outcome, Rows, Ranking, Graph, Grants, Maintenance, Run):
        print(f"  {cls.__name__:16s}: {list(cls.model_fields)}")
    print(f"  {'EditOperation':16s}: {list(EditOperation.__dataclass_fields__)}")


if __name__ == "__main__":
    asyncio.run(main())
