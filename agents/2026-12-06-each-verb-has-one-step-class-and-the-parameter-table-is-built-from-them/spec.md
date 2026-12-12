# Each verb has one step class, and the parameter table is built from them

A specification updated on 2026-12-10 against `dev` at `4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`), amending the 2026-12-06 draft to resolve every finding (one High, three Medium, six Low) of [its review](reviews/2026-12-06-spec-review.md) and to reflect the live tree at `4cfbc4a`, where `exec`, `request_key`, `chmod` (with `write.executable`), and the `path_seq` batch-`paths` parameter (replacing `observations`) are all merged on `dev`. Nothing in `src/` or `tests/` is built yet; a full 26-verb standalone prototype, `ty 0.0.60` check, and `ruff 0.15.22` check were executed in [probes/output.md](probes/output.md), and Python prior art is recorded in [research/prior-art.md](research/prior-art.md). It is the second of three cuts of [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (carrying its decisions 2 and 3, serving roadmap story H3, criterion 1, gate b), and lands immediately ahead of the policy cut rather than standalone. It changes no runtime behaviour: the generated parameter table equals `dev`'s row for row across all 26 verbs and 169 rows. Every `path:line` citation below was checked against `dev` at `4cfbc4a`.

## The outcome wanted

Each verb's arguments are declared once, as the typed fields of a frozen dataclass in `src/vfs/steps.py`, and `src/vfs/params.py` builds `PARAMS` from those classes at import time. A later cut ([the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md)) constructs values of these classes and hands them to policies; this cut writes the classes and builds the table from them without altering any verb signature, rule, or refusal message.

```python
from vfs.steps import STEPS, EditStep

EditStep.verb                       # "edit"
STEPS["edit"] is EditStep           # True
# vfs.params.PARAMS["edit"] holds the exact same ParamSpec rows as dev@4cfbc4a, built from EditStep's fields
```

## Builds on

| What | State on `dev` at `4cfbc4a` | What this spec takes from it |
|---|---|---|
| The operation vocabulary, `src/vfs/ops.py` | built on `dev`: 26 verbs in `Op` (`:38-65`) and `ALL_OPS` (`:129`); 16 in `WRITE_GATED_OPS` (`:113`); 11 in `KEYED_OPS` (`:116-118`); `EXEC_OPS == {"exec"}` (`:104`); `MODE_OPS == {"chmod"}` (`:74`) | Exact verb set, `Op` ordering, `WRITE_GATED_OPS` (for `Mutation`), and `KEYED_OPS` (for `REQUEST_KEY_ROW`). |
| The parameter table, `src/vfs/params.py` | built on `dev`: 26 verbs, 169 rows (132 step rows, 26 `authority`, 11 `request_key`), 19 `ParamKind` values (`:40-60`), 15 shared `ParamSpec` constants (`:182-206`), 107 `ParamSpec(` calls, 29 `ShapeRule`s across 15 ops (`:534-628`), 13 `ValueRule`s across 4 ops (`:634-651`) (EXECUTED, [probes/output.md](probes/output.md)) | Every row's nine fields, default value and type, and order within each verb; `RULES`, `VALUE_RULES`, and `_check_value` untouched. |
| `exec`, `request_key`, `chmod` / `write.executable`, and `paths` (`path_seq`) replacing `observations` | all built and merged on `dev` (`src/vfs/params.py:193`, `:248`, `:252-263`, `:464-478`; `tests/lint/test_code_shape.py:41` bans `Observation` / `.observations`) | `ExecStep`, `ChmodStep`, `WriteStep.executable`, `REQUEST_KEY_ROW`, and the `path_seq` kind on the eight batched verbs. |
| The signature and params tests, `tests/test_params.py` | built on `dev` (`:46-105`, `:130-144`) | Pin every verb's signature names, `request_key` placement immediately before `authority`, and `INT_CEILING` across all 11 `int` channels. |
| The layer ladder, `tests/lint/test_code_shape.py:64-94` | built on `dev` | One new rung `("vfs.steps",)` between `("vfs.storage", ...)` and `("vfs.storage.backends", "vfs.params", ...)`. |

Build order: this cut has no unbuilt dependency and is independent of [the judgement spec](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md); both land before [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md), and this cut lands immediately ahead of the policy cut so it does not sit unread while other branches edit `params.py`.

## Terms

- **Verb.** One of the 26 operations in `Op` (`src/vfs/ops.py:38-65`).
- **Step class.** The frozen dataclass whose fields declare one verb's arguments, such as `EditStep` or `ChmodStep`.
- **Row.** One `ParamSpec` tuple in `PARAMS` (`src/vfs/params.py:81-97`): `name`, `kind`, `required`, `nullable`, `minimum`, `maximum`, `choices`, `default`, and `doc`.
- **Row-carrying field.** A dataclass field on a step class whose `Field.metadata` holds a `ParamSpec` under the internal key `_ROW_META`, distinguishing verb parameter fields from base-class attributes added by later specs.
- **Call row.** A row describing the call envelope rather than what the verb acts on: `authority` and `request_key`.

## What the code does today

| Fact | How it is known |
|---|---|
| Every row is written as a `ParamSpec(...)` call in `src/vfs/params.py` (107 calls; 26 verbs, 169 rows), including 15 module-level constants: 2 call rows (`_AUTHORITY`, `_REQUEST_KEY`) and 13 shared parameter rows (`_EDGES`, `_EDGE_SOURCE`, `_EDGE_TARGET`, `_EDGE_TYPE`, `_COLUMNS`, `_PATHS`, `_SCOPE_PATHS`, `_AFTER`, `_LIMIT`, `_PRINCIPAL`, `_GROUP`, `_MEMBER`, `_MOUNT_PATH`) (`src/vfs/params.py:182-513`). | EXECUTED ([probes/output.md](probes/output.md)); READ. |
| `authority` is the last row of every verb (26 of 26), and `request_key` is second-to-last on exactly the 11 verbs in `KEYED_OPS`. | EXECUTED ([probes/output.md](probes/output.md)); READ (`tests/test_params.py:97-105`). |
| Eleven verbs carry a parameter named `paths`: eight batched verbs (`read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse`) with `_PATHS` (`kind="path_seq"`, `nullable=True`, `default=None`), and three scope verbs (`glob`, `grep`, `search`) with `_SCOPE_PATHS` (`kind="str_seq"`, `nullable=True`, `default=None`). | EXECUTED ([probes/output.md](probes/output.md)); READ (`src/vfs/params.py:193-196`, `tests/base/test_paths_in.py:19-21`, `:81-82`). |
| `PARAMS` key order (`read, stat, ls, tree, write, chmod, ...`) differs from `Op` order (`read, write, edit, delete, restore, destroy, stat, ...`). No consumer in `src/` or `tests/` depends on `PARAMS` key iteration order. | EXECUTED ([probes/output.md](probes/output.md)); READ (`rg` over `src/` and `tests/`). |
| Across all 169 rows, 19 rows have `required=True` and `nullable=True`, 1 row (`chmod.executable`) has `required=True` and `nullable=False`, and 37 rows have `required=False` and `nullable=False`. `_check_value` refuses `None` for any `required=True` row with `"{op} {name} is required"` (`src/vfs/params.py:698-702`), and `AsyncVirtualFileSystem`'s annotations include `None` if and only if `spec.nullable and not spec.required` (0 mismatches across 169 rows). | EXECUTED ([probes/output.md](probes/output.md)); READ (`src/vfs/params.py:698-702`). |
| `RULES` holds 29 `ShapeRule`s across 15 ops (`src/vfs/params.py:534-628`) and `VALUE_RULES` holds 13 `ValueRule`s across 4 ops (`:634-651`). | EXECUTED ([probes/output.md](probes/output.md)). |
| `src/vfs/params.py` imports `vfs.authority`, `vfs.models.entry`, `vfs.ops`, `vfs.paths`, `vfs.results.paging`, `vfs.storage.grants`, `vfs.storage.request_keys`, `vfs.storage.slicing`, and `vfs.vid` (`:21-29`), and sits on rung 9 beside `vfs.storage.backends` (`tests/lint/test_code_shape.py:74-82`). | READ. |
| `tests/lint/allowlist.py` has no `MODULE_LINE_BASELINE` table. | READ (`tests/lint/allowlist.py:1-160`). |

## The problem

A verb's arguments are described only as `ParamSpec` rows today, which the ingress gate reads cleanly but a policy author cannot: a row table provides no typed attributes for editors or static type checkers. Writing typed step classes beside a hand-written `PARAMS` table would create two parallel descriptions that drift. Declaring each verb's arguments once on its step class and building `PARAMS` from those classes keeps one source of truth.

Nothing reads the step classes until [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) lands; on its own this change makes the gate's table no simpler to read, and it is built immediately ahead of the policy spec so that spec's pull request carries the policies without the mechanical table rewrite.

## Decisions

### 1. `src/vfs/steps.py` holds one frozen step class for each verb

- One `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` class for each verb of `Op` (26 on `dev` at `4cfbc4a`), each a subclass of `Step` (decision 5). Its class name is the verb's snake-case segments capitalised with `Step` appended (`EditStep`, `SetPostureStep`, `ChmodStep`, `ExecStep`). Its `verb` attribute is a `ClassVar[Op]`.
- `STEPS: Final[dict[Op, type[Step]]]` maps each verb to its class in `Op`'s exact order (`get_args(Op)`).
- **A verb added later joins** in the commit that adds it to `Op`: that commit writes its step class in `src/vfs/steps.py`, registers it in `STEPS`, and adds its rows to the frozen fixture `tests/fixtures/params/table.json`. `test_every_op_has_one_step_class` and `test_the_table_built_equals_the_frozen_table` fail until all three match. Tests in `tests/test_steps.py` derive verb and mutation counts from `len(ALL_OPS)` and `len(WRITE_GATED_OPS)` rather than hardcoding literals where no fixed number is the contract.
- `repr=False` on every step class so the default `object.__repr__` prints no field and never leaks a file body, `stdin`, or `env`. The policy spec adds `Step.__repr__`.
- Nothing outside `src/vfs/steps.py`, `src/vfs/params.py`, and `tests/` imports a step class in this spec. `src/vfs/__init__.py` exports none of them yet: the policy spec exports them alongside their reference page so no exported name ships undocumented.

Reason: standard `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` gives zero `__dict__` overhead, immutability, safe base-class extension, and direct recognition by `griffe` (`scripts/docs_export.py`) when the policy spec exports the classes (EXECUTED, [research/prior-art.md](research/prior-art.md)).

### 2. A field carries its row through `param(...)`, and shared rows are factory functions

```python
@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class EditStep(Mutation):
    """An ``edit`` that is about to run."""

    verb: ClassVar[Op] = "edit"
    path: Path | None = param("path", doc="the file to edit")
    old: str | None = param("str", doc="sugar form: text to find")
    new: str | None = param("str", doc="sugar form: replacement text")
    edits: tuple[EditOperation, ...] | None = param("edits", doc="native form: sequential, atomic EditOperation list")
    targets: tuple[Path, ...] | None = _targets()
    replace_all: bool = param("bool", nullable=False, default=False, doc="replace every match of old")
    if_vid: Vid | Literal["absent"] | None = param("vid", doc="single form: the vid of the file the edit changes, or ABSENT")
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param("vids", doc="batch form: the vid required at each named row's path, or ABSENT")
```

- `param(kind, *, name=None, required=False, nullable=True, minimum=None, maximum=None, choices=None, default=None, doc="") -> Any` builds a `ParamSpec` (with `name=name or ""` and `default=None if required else default`) and stores it in `dataclasses.field(metadata={_ROW_META: spec})`. When `required=True`, it returns `field(metadata={_ROW_META: spec})` with no field default (still keyword-only because every class is `kw_only=True`), and the row's `default` stays `None`; otherwise it returns `field(default=default, metadata={_ROW_META: spec})`. `param` is annotated `-> Any`, so a non-nullable `Path` field accepts a plain `str` default (`"/"`, `"/.vfs/trash"`) without a `ty` error and with zero `# type: ignore` (EXECUTED, [probes/output.md](probes/output.md)).
- `ParamKind`, `ParamSpec`, `INT_CEILING`, `CASE_MODES`, `OUTPUT_MODES`, `OBJECT_KINDS`, `GRANTABLE`, and `POSTURES` move from `src/vfs/params.py` to `src/vfs/steps.py`. `src/vfs/params.py` imports back `ParamSpec` and `INT_CEILING` for its own use and re-exports the unused names via explicit `from vfs.steps import CASE_MODES as CASE_MODES` (and likewise for `GRANTABLE`, `OBJECT_KINDS`, `OUTPUT_MODES`, `POSTURES`, `ParamKind`) so every existing import from `vfs.params` keeps working and ruff `F401` stays at zero.
- Each of the 13 shared parameter rows becomes a private zero-argument factory in `src/vfs/steps.py` returning a fresh `param(...)` field: `_columns()`, `_targets()`, `_scope_paths()`, `_after()`, `_limit()`, `_principal()`, `_group()`, `_member()`, `_mount_path()`, `_edges()`, `_edge_source()`, `_edge_target()`, and `_edge_type()`. A dataclass `Field` is mutated in place by `@dataclass` and cannot be shared across two classes ([research/prior-art.md](research/prior-art.md)).
- `src/vfs/steps.py` carries `# ruff: noqa: RUF009` at file top with a module docstring explanation that `param()` and its 13 helpers return `dataclasses.field(...)` descriptors whose runtime defaults are immutable scalars or `()`, not mutable instances (EXECUTED: without it, `ruff 0.15.22` raises 38 `RUF009` false positives on non-builtin field annotations; with it, 0 errors).

### 3. `PARAMS` is built from row-carrying fields in `Op`'s order, and no row is written in `params.py`

- The two call rows are written once in `src/vfs/steps.py` as `AUTHORITY_ROW` and `REQUEST_KEY_ROW`, identical to `_AUTHORITY` and `_REQUEST_KEY` (`src/vfs/params.py:182-187`). Neither is a field on any step class (decision 6).
- `rows_of(step_type: type[Step]) -> tuple[ParamSpec, ...]` in `src/vfs/steps.py` walks `dataclasses.fields(step_type)` in order, **skips any field whose `metadata` lacks `_ROW_META`**, and returns each row with `spec.name` filled from `field.name` when empty. A base-class field without `_ROW_META` (such as `authority`, `via`, `paths`, or `subtree` added by the policy spec) emits no parameter row.
- `src/vfs/params.py` builds `PARAMS` once at import time by iterating `STEPS.items()` (in `Op`'s order): for each `(op, step_type)`, `(*rows_of(step_type), REQUEST_KEY_ROW, AUTHORITY_ROW)` when `op in KEYED_OPS` and `(*rows_of(step_type), AUTHORITY_ROW)` otherwise. The previous hand-written key order in `src/vfs/params.py` is not preserved because no consumer reads `PARAMS` key order; every verb's own row tuple preserves exact row order, so `test_every_verb_signature_matches_the_table` and `test_request_key_matches_the_keyed_set_on_every_face` pass unchanged.
- `RULES`, `VALUE_RULES`, `param_violation`, all rule `NamedTuple` classes, and every value check in `src/vfs/params.py` stay in `src/vfs/params.py` untouched.
- **Zero `ParamSpec(` calls remain in `src/vfs/params.py`.** Every row lives once in `src/vfs/steps.py`: the 132 verb rows as fields and the 2 call rows as constants beside them.
- **Pinned by a checked-in frozen snapshot.** The build's first commit runs [probes/dump_table.py](probes/dump_table.py) against the unmodified tree to write `tests/fixtures/params/table.json` containing `params` (a mapping from op to row list, where each row stores all nine `ParamSpec` fields with `choices` sorted plus `default_type = type(spec.default).__name__`), `rules`, and `value_rules` (`repr` lists). No test ever writes or regenerates this fixture. `test_the_table_built_equals_the_frozen_table` compares `PARAMS` to the fixture as a mapping of ops and in exact row order within each op (all 26 verbs and 169 rows on `4cfbc4a`), asserting both value and `default_type` equality.

### 4. Each field's type is determined by its row's kind, `nullable`, and `required`

Each non-call `ParamKind` maps to one base type `T`:

| Kind | Base type `T` |
|---|---|
| `path` | `Path` |
| `str`, `int`, `bool`, `bytes` | `str`, `int`, `bool`, `bytes` |
| `dict` (`exec.arguments`) | `Mapping[str, Any]` |
| `str_map` (`exec.env`) | `Mapping[str, str]` |
| `vid` | `Vid \| Literal["absent"]` |
| `vids` | `Mapping[str, Vid \| Literal["absent"]]` |
| `str_seq` | `tuple[str, ...]`; on the three scope rows named `"paths"` (`glob`, `grep`, `search`), `tuple[Path, ...]` |
| `path_seq` | `tuple[Path, ...]` |
| `str_set` | `frozenset[str]` |
| `range` | `ByteRange` |
| `entries`, `edits`, `edges` | `tuple[Entry, ...]`, `tuple[EditOperation, ...]`, `tuple[Edge, ...]` |
| `pairs` | `tuple[TwoPathOperation, ...]` |
| `authority`, `request_key` | No field (call rows in decision 3) |

- **Nullability rule (resolves review H1).** A field's annotation is `T | None` **if and only if `row.nullable and not row.required`**, and `T` otherwise. Every required field has no `None` in its type — both the 19 required rows with `nullable=True` (such as `MkdirStep.path: Path`, `ExecStep.path: Path`, `GrantStep.level: str`) and `ChmodStep.executable: bool` (`required=True, nullable=False`) — matching `_check_value` (`src/vfs/params.py:698-702`) and every signature on `AsyncVirtualFileSystem` with 0 mismatches across all 169 rows (EXECUTED, [probes/output.md](probes/output.md)). Every optional non-nullable field (37 rows) is typed `T`. Every optional nullable field (75 step rows, including `GlobStep.roots: tuple[Path, ...] | None`, `ReadStep.targets: tuple[Path, ...] | None`, `WriteStep.executable: bool | None`, `TraverseStep.depth: int | None`, and `TraverseStep.limit: int | None`) is typed `T | None`.
- Every domain type named above (`Path`, `Vid`, `ByteRange`, `Entry`, `EditOperation`, `Edge`, `TwoPathOperation`, `Op`) is already exported from `src/vfs/__init__.py` (READ). This spec builds no step instances from caller calls and converts no values; `steps.build` belongs to the policy spec.
- **Renaming the 11 `paths` parameters so `Step.paths` stays free.** Because the policy spec adds `paths: tuple[Path, ...] = field(init=False)` on `Step`, no subclass may declare a field named `paths` (in Python dataclasses, a subclass field with the same name overrides the base `init=False` field and breaks Liskov typing and single-vs-batch preservation). Therefore:
  - On the three scope verbs (`glob`, `grep`, `search`, kind `str_seq`), the field is named `roots: tuple[Path, ...] | None = _scope_paths()`, whose row keeps `name="paths"`.
  - On the eight batched verbs (`read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse`, kind `path_seq`), the field is named `targets: tuple[Path, ...] | None = _targets()`, whose row keeps `name="paths"`.
  - No other parameter across the 26 verbs collides with `Step`'s planned attributes (`verb`, `paths`, `subtree`, `authority`, `via`, `touches`, `parameters`, `to_payload`, `from_payload`, `canonical`) or `ExecStep.tool` (EXECUTED, [probes/output.md](probes/output.md)).

### 5. `Step` is the root base class, and `Mutation` is the one group

`Step` is the base class of all 26 step classes (`verb: ClassVar[Op]` declared without a value on `Step`). `Mutation(Step)` is the base class of the 16 step classes whose verb is in `WRITE_GATED_OPS` (`src/vfs/ops.py:113`): `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `chmod`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`. `ExecStep` subclasses `Step` directly (not `Mutation`), and no read-group base class is created.

Reason: `WRITE_GATED_OPS` is the single set a read-only mount refuses (mutations plus grant writes, `chmod` included and `exec` excluded). A read group can be added later without changing any verb class's fields.

| Class | Base | Fields in order |
|---|---|---|
| `ReadStep` | `Step` | `path`, `targets`, `columns`, `range` |
| `StatStep` | `Step` | `path`, `targets`, `columns` |
| `LsStep` | `Step` | `path`, `targets`, `after`, `limit`, `columns` |
| `TreeStep` | `Step` | `path`, `max_depth`, `after`, `limit`, `columns` |
| `GlobStep` | `Step` | `pattern`, `roots`, `ext`, `ext_not`, `globs_not`, `case_mode`, `kind`, `max_count`, `after`, `limit`, `columns` |
| `GrepStep` | `Step` | `pattern`, `roots`, `ext`, `ext_not`, `globs`, `globs_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `before_context`, `after_context`, `output_mode`, `max_count`, `allow_scan`, `columns` |
| `SearchStep` | `Step` | `query`, `limit`, `roots`, `ext`, `ext_not`, `globs`, `globs_not`, `columns` |
| `TraverseStep` | `Step` | `method`, `path`, `targets`, `depth`, `edge_types`, `edge_types_not`, `minimal`, `limit`, `columns` |
| `GrantsStep` | `Step` | `path` |
| `ExecStep` | `Step` | `path`, `args`, `arguments`, `stdin`, `cwd`, `env` |
| `WriteStep` | `Mutation` | `entries`, `path`, `content`, `data`, `if_vid`, `if_vids`, `if_absent`, `append`, `parents`, `executable` |
| `ChmodStep` | `Mutation` | `path`, `targets`, `executable` |
| `EditStep` | `Mutation` | `path`, `old`, `new`, `edits`, `targets`, `replace_all`, `if_vid`, `if_vids` |
| `DeleteStep` | `Mutation` | `path`, `targets`, `cascade`, `if_vid`, `if_vids` |
| `RestoreStep` | `Mutation` | `path`, `targets`, `if_vid`, `if_vids` |
| `DestroyStep` | `Mutation` | `path` |
| `MkdirStep` | `Mutation` | `path`, `parents`, `exist_ok` |
| `MkedgeStep` | `Mutation` | `edges`, `source`, `target`, `edge_type`, `provenance` |
| `RmedgeStep` | `Mutation` | `edges`, `source`, `target`, `edge_type` |
| `MoveStep` | `Mutation` | `src`, `dest`, `moves`, `if_vid`, `if_vids` |
| `CopyStep` | `Mutation` | `src`, `dest`, `copies` |
| `GrantStep` | `Mutation` | `path`, `principal`, `level` |
| `RevokeStep` | `Mutation` | `path`, `principal` |
| `SetPostureStep` | `Mutation` | `path`, `posture` |
| `AddMemberStep` | `Mutation` | `group`, `member`, `path` |
| `RemoveMemberStep` | `Mutation` | `group`, `member`, `path` |

### 6. `ExecStep` and `ChmodStep` follow `dev`'s rows, and no step class has a call-row field

- `ExecStep` declares `exec`'s six non-call rows (`src/vfs/params.py:464-478`): `path: Path` (`required=True`), `args: tuple[str, ...]` (`nullable=False, default=()`), `arguments: Mapping[str, Any] | None` (`dict`), `stdin: bytes | None` (`bytes`), `cwd: Path` (`nullable=False, default="/"`), and `env: Mapping[str, str] | None` (`str_map`). There is no `RunStep`.
- `ChmodStep` declares `chmod`'s three non-call rows (`src/vfs/params.py:252-263`): `path: Path | None`, `targets: tuple[Path, ...] | None` (`path_seq`, row name `"paths"`), and `executable: bool` (`required=True, nullable=False`). `chmod` is not in `KEYED_OPS`, so `PARAMS["chmod"]` closes with `AUTHORITY_ROW` alone.
- Neither `authority` nor `request_key` is a row-carrying field on any step class. `request_key` identifies a replayable call envelope rather than the action being judged; two calls identical except for `request_key` represent the same step and must canonicalize identically in downstream policy and job storage.

### 7. `src/vfs/steps.py` sits on a rung of its own with runtime annotation imports

- `src/vfs/steps.py` imports from `vfs.ops` (rung 1), `vfs.paths` (rung 1), `vfs.vid` (rung 1), `vfs.models` (rung 4), `vfs.storage.grants` (rung 8), and `vfs.storage.replace` (rung 8), and nothing from `vfs.results`, `vfs.storage.backends`, or `vfs.params`.
- `LAYERS` in `tests/lint/test_code_shape.py:64-94` gains one rung `("vfs.steps",)` immediately after `("vfs.storage", "vfs.embedding", "vfs.rendering")` and immediately before `("vfs.storage.backends", "vfs.params", ...)`. `src/vfs/params.py` importing `vfs.steps` is then strictly downward, and when the policy spec later adds `Step.authority: Authority`, `vfs.authority` (rung 3) is also strictly downward.
- Because `typing.get_type_hints(cls, include_extras=True)` evaluates annotations at runtime, annotation-only import statements remain at top level with explicit reasons: `from collections.abc import Mapping  # noqa: TC003`, `from vfs.models import Edge, Entry  # noqa: TC001`, `from vfs.storage.replace import EditOperation  # noqa: TC001`, and `from vfs.vid import Vid  # noqa: TC001` (matching `src/vfs/models/entry.py:44` and `src/vfs/results/grants.py:13`). Multi-symbol imports that also carry runtime-used constants (`vfs.ops`, `vfs.paths`) need no `noqa` (EXECUTED, [probes/output.md](probes/output.md)).

### 8. Contract preserved for the policy spec (3A.3)

The policy spec adds to `Step` alone: keyword-only `authority: Authority` and `via: Line | None = None`, `init=False` computed fields `paths: tuple[Path, ...]` and `subtree: bool` populated via `object.__setattr__` in `Step.__post_init__`, `touches(path)`, `Step.__repr__`, `ExecStep.tool`, and `steps.build`. Because every step class is `kw_only=True`, no parameter field shares a name with those base attributes, `rows_of` ignores fields without `_ROW_META`, and the tests in this spec inspect row-carrying fields rather than all dataclass fields, every addition in the policy spec lands without rewriting any subclass body or breaking any test written here. Nothing of policies (`Line`, `via`, `Decision`, `@policy`, `build`) is added in this spec.

## Cost

Building `PARAMS` inspects 26 classes' fields once when `vfs.params` is imported: 169 `ParamSpec` rows materialized once per process (prototype `src/vfs/steps.py` is 628 lines, EXECUTED in [probes/output.md](probes/output.md)). `param_violation` reads the same `dict[Op, tuple[ParamSpec, ...]]` it reads today, so the per-verb-call multiplier (150,000 calls per day, 20 per second at peak) pays zero additional work. No SQL statement, no lock, and no stored row is added.

## Left as it is

- `RULES`, `VALUE_RULES`, `param_violation`, `_check_value`, and every refusal message in `src/vfs/params.py`.
- Every verb signature on `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, and `Session`.
- `src/vfs/__init__.py` exports (the policy spec exports the step classes with their API reference page).
- `pyproject.toml` lint and type configuration (no rule loosened globally).

## Tests

Each test is written before the implementation, asserts counts and states (never elapsed time), and stays green after the policy spec adds non-row base fields to `Step`.

`tests/test_steps.py` (new):

- `test_every_op_has_one_step_class`: `tuple(STEPS) == get_args(Op)` and `set(STEPS) == ALL_OPS` (`len(STEPS) == len(ALL_OPS)`); each class's `verb` equals its key; each class name equals the verb's snake-case words capitalised plus `Step`; no `RunStep` exists in `vfs.steps`.
- `test_mutation_is_the_write_gated_ops`: the verbs whose step class subclasses `Mutation` equal `WRITE_GATED_OPS` (`len == len(WRITE_GATED_OPS)`, including `chmod`); `ExecStep` subclasses `Step` and not `Mutation`.
- `test_the_table_built_equals_the_frozen_table`: loads the checked-in `tests/fixtures/params/table.json` (never writes it), compares verb keys as a mapping (`set(PARAMS) == set(fixture["params"])`), and for each verb compares every row in order across all nine `ParamSpec` fields (`choices` sorted) and `type(spec.default).__name__ == row["default_type"]`.
- `test_the_rules_are_unchanged`: compares `[repr(r) for r in RULES[op]]` and `[repr(r) for r in VALUE_RULES[op]]` for every op against `fixture["rules"]` and `fixture["value_rules"]`.
- `test_params_py_writes_no_row`: the source of `src/vfs/params.py` contains 0 `ParamSpec(` calls.
- `test_the_call_rows_close_each_verb`: for every op in `PARAMS`, `authority` is the last row, and `request_key` is second-to-last if and only if `op in KEYED_OPS`.
- `test_no_step_class_has_a_call_row_as_a_field`: across all classes in `STEPS`, 0 row-carrying fields carry a row whose kind is `"authority"` or `"request_key"`.
- `test_non_row_base_fields_do_not_change_built_rows`: a subclass of `Step` inheriting extra non-row fields (`authority`, `via`, `paths = field(init=False)`, `subtree = field(init=False)`) produces the exact same `rows_of(...)` tuple as without them.
- `test_each_class_follows_its_verbs_signature`: for each verb, the row names of its class's row-carrying fields, in order, with their field defaults (no default when required), equal the parameters of `AsyncVirtualFileSystem.<verb>` less `authority` and `request_key`, with their signature defaults (none when required), compared by both value and exact type (`type(a) is type(b)`).
- `test_each_field_type_follows_its_kind`: for each row-carrying field on every class in `STEPS`, `typing.get_type_hints(cls, include_extras=True)[field.name]` equals the type derived from `(row.kind, row.nullable, row.required, row.name)` by decision 4's table and nullability rule (`T | None` iff `row.nullable and not row.required`).
- `test_paths_parameters_are_renamed_off_step_paths`: the three scope verbs (`glob`, `grep`, `search`) declare field `roots` with row name `"paths"` and kind `"str_seq"`; the eight batched verbs (`read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse`) declare field `targets` with row name `"paths"` and kind `"path_seq"`; 0 classes in `STEPS` declare a row-carrying field named `paths`.
- `test_a_step_is_frozen`: instantiates every class in `STEPS` with its required fields and verifies assigning a field raises `FrozenInstanceError` (`len(ALL_OPS)` cases).
- `test_a_steps_repr_holds_no_field`: `repr(WriteStep(path=Path("/f"), content=marker))` does not contain `marker`.

`tests/test_params.py`, `tests/test_ops.py`, `tests/base/test_paths_in.py`, `tests/results/test_render.py`: all pass unchanged.

`tests/lint/test_code_shape.py`: `test_imports_point_down_the_ladder` and `test_src_names_no_removed_answer_type` pass with the new `("vfs.steps",)` rung.

## Scope

One pull request against `dev`. In: `src/vfs/steps.py` (new, ~630 lines); `src/vfs/params.py` (shrinks by removing the hand-written `PARAMS` literal and building it from `STEPS`, keeping all rules, checks, and re-exports); `tests/lint/test_code_shape.py` (one new rung `("vfs.steps",)` in `LAYERS`); `tests/test_steps.py` (new); and `tests/fixtures/params/table.json` (new, generated once by [probes/dump_table.py](probes/dump_table.py) in the first commit before rewriting `params.py`). Local gate before push: `uv run pytest tests/test_steps.py tests/test_params.py tests/test_ops.py tests/base/test_paths_in.py tests/lint -q`, `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, and `uv run ty check src/ tests/`.

Out: everything else in [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (`Step.authority`, `Step.via`, `Step.paths`, `Step.subtree`, `touches`, `Line`, `Decision`, `@policy`, `steps.build`, public exports from `vfs`, and published API docs) and [the judgement spec](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md).

## What the docs must say

The module docstring of `src/vfs/steps.py` explains that each step class is the single source of truth for its verb's arguments, that `vfs.params.PARAMS` is generated from `STEPS`, how to add a parameter or a verb (including updating `tests/fixtures/params/table.json`), and why `# ruff: noqa: RUF009` is set at file top. The module docstring of `src/vfs/params.py` states that `PARAMS` is built from `vfs.steps`. No published docs page changes because no name in `vfs.steps` is exported from `vfs` yet.

## Earlier decisions this reverses

None of the runtime behaviour. The hand-written `PARAMS` literal in `src/vfs/params.py` (and its ad-hoc verb key order) is replaced by generation from `src/vfs/steps.py` in `Op` order; every verb's rows, rules, and gate behaviour are identical.

## Old numbers, and the reviews

| Before the cut (in the policy spec) | Here |
|---|---|
| Decision 2: one class per verb, naming rule, `STEPS`, `param`, shared rows, table build, call rows, field types, scope rename, `ExecStep`, `vfs.steps` rung | Decisions 1, 2, 3, 4, 6, 7 |
| Decision 3: `Step` and `Mutation` | Decision 5 |
| Choices 16 and 17 | Choices 1 and 2 |

| Review finding ([2026-12-06 review](reviews/2026-12-06-spec-review.md)) | Resolution here |
|---|---|
| H1: `None` in field type followed `nullable` alone, wrong on 19 required rows | Decision 4 (`T \| None` iff `row.nullable and not row.required`, verified on all 169 rows with 0 mismatches in [probes/output.md](probes/output.md)) and `test_each_field_type_follows_its_kind` |
| M1: Base fields added by policy spec broke builder and two tests | Decision 3 (`rows_of` filters by `_ROW_META`), Decision 4 (`targets` + `roots` renames keep `Step.paths` free), Decision 8, `test_no_step_class_has_a_call_row_as_a_field`, `test_each_class_follows_its_verbs_signature`, and `test_non_row_base_fields_do_not_change_built_rows` |
| M2: Later verb cost and executable-bit spec (`chmod`, `write.executable`) omitted | Merged on `dev@4cfbc4a`; `ChmodStep` and `WriteStep.executable` specified in Decisions 1, 5, 6; Decision 1 documents the 3-place join rule; test counts use `len(ALL_OPS)` / `len(WRITE_GATED_OPS)` |
| M3: `PARAMS` was not in `Op` order ("as today" was false) | Decision 3 builds `PARAMS` in `Op` order, drops "as today", and compares verbs as a mapping in `test_the_table_built_equals_the_frozen_table` |
| L1: Signature test compared field names (failing on `roots`) | `test_each_class_follows_its_verbs_signature` compares row names of row-carrying fields, with defaults compared by value and exact type |
| L2: `param` required-field default wording contradiction and `-> Any` typing | Decision 2 specifies `field(metadata=...)` without default when `required=True` and `-> Any` return type |
| L3: JSON fixture lost default types and did not forbid test regeneration | Decision 3, `Tests`, and [probes/dump_table.py](probes/dump_table.py) record `default_type` and forbid test regeneration |
| L4: Runtime imports (`TC001`/`TC003`), `include_extras=True`, `F401` re-exports | Decisions 2, 7 (`# noqa: TC001`/`TC003`, `# ruff: noqa: RUF009`, explicit `X as X` re-exports in `params.py`), and `get_type_hints(cls, include_extras=True)` in `Tests` |
| L5: Problem did not note classes have no reader until policy spec | Second paragraph of `## The problem` states it explicitly |
| L6: Stale branch citations and `MODULE_LINE_BASELINE` conflict | Rebased against `dev@4cfbc4a` where all predecessor branches are merged and `MODULE_LINE_BASELINE` is removed |

## Not checked

- `scripts/docs.sh check` was not run (no file in `src/` or `documentation/` was edited while writing this spec).
- Downstream `scripts/docs_export.py` default normalization for `griffe`-synthesized `__init__` signatures is probed and specified in [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (decision 17), where the step classes are first exported in `vfs.__all__` (confirmed in [probes/output.md](probes/output.md) that `griffe` prints the raw `param(...)` call as the `__init__` parameter default; out of scope here because nothing is exported yet).

## Choices to confirm

1. **Field name for the batch `paths` (`path_seq`) parameter on the eight batched verbs (`read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse`).** Taken: `targets` (with `param("path_seq", name="paths", ...)`), parallel to `roots` on the three scope verbs and matching `_ONE_TARGET` in `src/vfs/params.py:515`, keeping `Step.paths` free for the policy spec's canonical path tuple. The other side names the field `batch_paths`, or renames the policy spec's `Step.paths` instead.
2. **Plain `@dataclass` + `param(...) -> Any` vs PEP 681 `@dataclass_transform` with split `required_param` / `param`.** Taken: plain `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` with a single `param(...) -> Any`, because `griffe` (`scripts/docs_export.py`) recognizes `@dataclass` natively and synthesizes `__init__` whereas it drops `dataclass` metadata on a custom `@dataclass_transform` wrapper ([research/prior-art.md](research/prior-art.md)). The other side adopts `@dataclass_transform` to catch missing required keyword arguments statically in `ty` on direct step instantiation (at the cost of splitting `param` / `required_param` and teaching `docs_export.py` about the decorator).
3. **Does a step class carry `request_key`?** Taken: no, parallel to `authority`; the key identifies the call envelope for replay rather than the action a policy judges.
4. **Where the two call rows are written.** Taken: in `src/vfs/steps.py` as `AUTHORITY_ROW` and `REQUEST_KEY_ROW`, so `src/vfs/params.py` contains 0 `ParamSpec(` calls. The other side keeps the two constants in `src/vfs/params.py` and relaxes the 0-call test to 2.
5. **Are the step classes exported from `vfs` now?** Taken: no; the policy spec exports them alongside their reference page so no public name ships undocumented.

## One line

Each of the 26 verbs' arguments is declared once as a frozen dataclass in `src/vfs/steps.py` (with `roots` and `targets` keeping `Step.paths` free and field nullability matching `nullable and not required`), and `src/vfs/params.py` builds the exact same 169-row `PARAMS` table from them at import time with zero runtime behaviour change.
