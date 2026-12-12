# Probe outputs (`dev` at `4cfbc4a`, 2026-12-10)

Every command below was run on branch `specs/policy-part-1-and-mcp-serving` at commit `4cfbc4a` using `.venv` (`uv run`), with `ty 0.0.60` and `ruff 0.15.22`.

## 1. Live `Op`, `PARAMS`, `RULES`, `VALUE_RULES`, and signature inspection (`probes/inspect_dev.py`)

Command:

```bash
timeout 30 uv run python agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/probes/inspect_dev.py
```

Key measured facts on `4cfbc4a`:

- `Op` / `ALL_OPS`: **26** verbs (`read`, `write`, `edit`, `delete`, `restore`, `destroy`, `stat`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `chmod`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`).
- `MUTATING_OPS` (11): `chmod`, `copy`, `delete`, `destroy`, `edit`, `mkdir`, `mkedge`, `move`, `restore`, `rmedge`, `write`. `MODE_OPS` (1): `chmod`.
- `READ_OPS` (8): `glob`, `grep`, `ls`, `read`, `search`, `stat`, `traverse`, `tree`.
- `EXEC_OPS` (1): `exec`.
- `GRANT_OPS` (6): `add_member`, `grant`, `grants`, `remove_member`, `revoke`, `set_posture`; `GRANT_WRITE_OPS` (5): all except `grants`.
- `WRITE_GATED_OPS` (16): `MUTATING_OPS | GRANT_WRITE_OPS` (11 + 5 = 16; `chmod` included, `exec` excluded).
- `KEYED_OPS` (11): `copy`, `delete`, `edit`, `grant`, `mkdir`, `mkedge`, `move`, `restore`, `revoke`, `rmedge`, `write` (`chmod` and `exec` not keyed).
- `DEVELOPER_OPS` (4): `add_member`, `destroy`, `remove_member`, `set_posture`.
- `PARAMS`: **26** verbs, **169** total rows (**132** non-call step rows + **26** `authority` + **11** `request_key`).
- `PARAMS` key order (`read, stat, ls, tree, write, chmod, ...`) differs from `Op` order (`read, write, edit, delete, restore, destroy, stat, ...`): `Op order == PARAMS order: False`.
- `ParamSpec(` calls in `src/vfs/params.py`: **107**.
- `RULES`: **15** ops, **29** `ShapeRule`s.
- `VALUE_RULES`: **4** ops, **13** `ValueRule`s.
- `ParamKind`: **19** kinds (`path`: 31, `str`: 22, `bytes`: 2, `int`: 11, `bool`: 14, `dict`: 1, `vid`: 5, `vids`: 5, `str_seq`: 17, `str_set`: 8, `str_map`: 1, `path_seq`: 8, `entries`: 1, `edits`: 1, `pairs`: 2, `edges`: 2, `authority`: 26, `range`: 1, `request_key`: 11). `observations` is gone; `path_seq` is present on 8 batched verbs.
- Shared `ParamSpec` constants in `src/vfs/params.py`: **15** total — 2 call rows (`_AUTHORITY`, `_REQUEST_KEY`) and 13 shared parameter rows (`_AFTER`, `_COLUMNS`, `_EDGES`, `_EDGE_SOURCE`, `_EDGE_TARGET`, `_EDGE_TYPE`, `_GROUP`, `_LIMIT`, `_MEMBER`, `_MOUNT_PATH`, `_PATHS`, `_PRINCIPAL`, `_SCOPE_PATHS`).
- Rows named `paths`: **11** — 8 batched (`path_seq`: `read`, `edit`, `delete`, `restore`, `stat`, `chmod`, `ls`, `traverse`) and 3 scope (`str_seq`: `glob`, `grep`, `search`).
- Rows with `required=True` and `nullable=True`: **19** (`mkdir.path`, `tree.path`, `glob.pattern`, `grep.pattern`, `search.query`, `traverse.method`, `exec.path`, `grant.path`, `grant.principal`, `grant.level`, `revoke.path`, `revoke.principal`, `grants.path`, `set_posture.path`, `set_posture.posture`, `add_member.group`, `add_member.member`, `remove_member.group`, `remove_member.member`).
- Rows with `nullable=False`: **38** (1 required: `chmod.executable`; 37 optional with defaults).
- Signature mismatches against the H1 rule (`holds_none == (spec.nullable and not spec.required)`), requiredness, and default value + type across all 169 rows: **0**.
- Signature parameter order vs `PARAMS` row order excluding `authority` and `request_key`: **0** diffs (when call rows are included, only `read` differs because `AsyncVirtualFileSystem.read` puts `authority` before `range`).
- Default value types across all 169 rows: `['NoneType', 'bool', 'int', 'str', 'tuple']`.

## 2. Full 26-op prototype verification, `ty`, and `ruff` (`probes/prototype_steps.py` + `probes/verify_prototype.py`)

Commands:

```bash
D=agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/probes
timeout 30 uv run python "$D/verify_prototype.py"
timeout 30 uv run ty check "$D/prototype_steps.py" "$D/verify_prototype.py" "$D/dump_table.py"
timeout 30 uv run ruff check "$D/prototype_steps.py" "$D/dump_table.py"
timeout 30 uv run ruff format --check "$D/prototype_steps.py"
timeout 10 wc -l "$D/prototype_steps.py"
```

Observed output:

```text
VERIFIED: 26 ops, 16 mutations, 169 rows (132 step fields: 75 optional-nullable, 57 non-None; 11 renamed fields: [('read', 'targets'), ('edit', 'targets'), ('delete', 'targets'), ('restore', 'targets'), ('stat', 'targets'), ('chmod', 'targets'), ('ls', 'targets'), ('glob', 'roots'), ('grep', 'roots'), ('search', 'roots'), ('traverse', 'targets')]), 29 shape rules, 13 value rules, 26 frozen classes, M1 base-field resilience OK.
=== ty check ===
All checks passed!
=== ruff check (prototype_steps.py) ===
All checks passed!
=== ruff format --check ===
1 file already formatted
=== wc -l ===
628 agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/probes/prototype_steps.py
```

Key findings from running `ruff` on `prototype_steps.py`:

- Without `# ruff: noqa: RUF009`, `ruff 0.15.22` raises 38 `RUF009` (`function-call-in-dataclass-default-argument`) errors on `param(...)` and shared-helper calls for fields typed with non-builtin types (`Path`, `Mapping`, `ByteRange`, `Vid`, `Entry`, `EditOperation`, `Edge`, `TwoPathOperation`). A single file-level `# ruff: noqa: RUF009` resolves all 38.
- Only four import statements need `# noqa: TC001` or `# noqa: TC003` (`Mapping`, `Edge`/`Entry`, `EditOperation`, `Vid`), because `vfs.ops` and `vfs.paths` also import runtime-used constants (`CaseMode`, `ObjectKind`, etc.) in the same statement.
- Zero `# type: ignore` directives are needed anywhere in `prototype_steps.py`.

## 3. `ty 0.0.60` and `griffe` comparison of declaration styles (`probes/probe_ty_variants.py`)

Commands:

```bash
timeout 20 uv run ty check agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/probes/probe_ty_variants.py
```

Observed diagnostics:

1. `Annotated[Path, "meta"] = "/.vfs/trash"` fails `ty`: `error[invalid-assignment]: Object of type Literal["/.vfs/trash"] is not assignable to Path`.
2. Plain `@dataclass` + `def param(...) -> Any` passes `ty` cleanly for `DestroyStep` (`default="/.vfs/trash"`), flags wrong argument types (`MkdirV1(path=123)`), flags `frozen` mutation and positional args on `kw_only`, and allows `griffe` to emit `labels={'dataclass'}` and synthesize `__init__`. It does not statically flag `MkdirV1()` omitting required `path` (which still raises `TypeError` at runtime).
3. `@dataclass_transform(frozen_default=True, kw_only_default=True, field_specifiers=(field, required_param, principal))` catches missing required arguments (`missing-argument`), `init=False` arguments (`unknown-argument`), and wrong types (`invalid-argument-type`) in `ty 0.0.60`. However, putting a single `param` in `field_specifiers` falsely marks optional `param("path", doc=...)` (no explicit `default=`) as required in `ty`, and `griffe` emits `labels=set()` and no `__init__` for a custom decorator wrapper.

## 4. Fixture dump smoke check (`probes/dump_table.py`)

Command:

```bash
timeout 30 uv run python agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/probes/dump_table.py | python3 -c '...'
```

Observed output:

```text
verbs: 26 rows: 169 rules: 29 value_rules: 13 default_types: ['NoneType', 'bool', 'int', 'str', 'tuple']
```
