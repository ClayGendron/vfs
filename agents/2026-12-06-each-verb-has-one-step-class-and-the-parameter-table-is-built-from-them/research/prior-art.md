# Prior art: single-source-of-truth typed parameter definitions in Python

Written 2026-12-10 against `dev` at `4cfbc4a` for the step-class spec (`src/vfs/steps.py`). Every claim about `ty 0.0.60`, `ruff 0.15.22`, and `griffe` (`griffelib`) was executed in `probes/` and recorded in `probes/output.md`.

## Systems surveyed

| System | Declaration mechanism | Metadata carrier | Hot-path representation | Descriptor-sharing prevention | Static type-checker integration |
|---|---|---|---|---|---|
| Python `dataclasses` + `field(metadata=...)` | `@dataclass(frozen=True, slots=True, kw_only=True)` | `MappingProxyType` on `Field.metadata` | Frozen slotted instance; tables materialized once at import | Fresh `field()` call per class attribute (helper functions for shared fields) | Built into `ty`, mypy, pyright; custom `field()` wrappers return `Any` or use PEP 681 `dataclass_transform` |
| `attrs` | `@attrs.frozen(slots=True, kw_only=True)` | `Field.metadata` (read-only mapping) | Frozen slotted instance | Fresh `attrs.field()` call per class; `Attribute` rebuilt per class | Native support plus PEP 681 |
| Pydantic v2 | `BaseModel` + `Field(...)` or `Annotated[T, Field(...)]` | `FieldInfo` on `model_fields` | Rust-backed validator per instantiation | `FieldInfo.from_annotated_attribute` clones `FieldInfo` per model | Native plugin / PEP 681; `Field(...)` default-value trap solved by `Annotated` |
| Click | Imperative `@click.option(...)` decorator stack | Command `params: list[Parameter]` | `Parameter` objects evaluated at CLI parse time | New `Option` object per decorator call; no class fields | None between decorator declarations and callback parameter types (known drift source) |
| Typer | `Annotated[T, typer.Option(...)]` (formerly `= typer.Option(...)`) | `typing.Annotated` extras read via `get_type_hints(..., include_extras=True)` | Converted to Click `Parameter` objects once at command registration | `Annotated` metadata instances are immutable and safely shareable across functions | Exact: `Annotated[T, ...]` preserves `T` and real Python default `= value` for static checkers |
| Cyclopts | `Annotated[T, Parameter(...)]` on functions or dataclasses | `typing.Annotated` extras | Parsed into a `Parameter` tree at command registration | Frozen `Parameter` metadata is shareable across callables | Exact for type and default; rejects non-matching default literals (e.g., `str` for `Path` subclass) |
| `cappa` | `@dataclass` + `Annotated[T, Arg(...)]` | `typing.Annotated` extras paired with `dataclasses.fields()` | Compiled into `Arg` specs once when building the parser | Frozen `Arg` metadata is shareable; dataclass fields stay per-class | Exact for type and default; `Annotated` requires `get_type_hints(..., include_extras=True)` |
| FastAPI / Starlette | `Annotated[T, Query(...)]` / `Depends(...)` (replacing `= Query(...)`) | `typing.Annotated` extras | `Dependant` tree compiled once at route registration (zero reflection per request) | `Annotated` metadata is immutable; shared type aliases (`CommonCols = Annotated[...]`) reuse metadata safely | Solved the classic `x: str = Query(None)` bug where type checkers saw `Query` instead of `str` |
| SQLAlchemy 2.0 | `Mapped[T] = mapped_column(...)` | `MappedColumn` descriptor carrying `Column` | Compiled mapper properties; `Column` bound per table | `mapped_column()` creates a fresh descriptor per class; mixins require `@declared_attr` because one `Column` cannot belong to two `Table` objects | PEP 681 `@dataclass_transform(field_specifiers=(mapped_column, ...))` on `MappedAsDataclass` |

## Four engineering problems and how prior art resolves them

### 1. Descriptor and field-object sharing across classes

In Python's `dataclasses`, `field(...)` returns a mutable `dataclasses.Field` object whose `.name`, `.type`, and `._field_type` attributes are mutated in place when `@dataclass` processes the class body. Assigning one module-level constant (`_COLUMNS = param(...)`) to two classes mutates the shared `Field` object on the second class (or corrupts metadata if the two classes use different field names or types). SQLAlchemy's classic `Column` descriptor had the same failure mode across declarative mixins, requiring `@declared_attr` so each subclass gets a fresh `Column` instance.

Two patterns solve this cleanly:

- **Fresh-factory helpers (`_columns()`, `_targets()`, `_scope_paths()`, ...).** Each class calls a zero-argument function that calls `param(...)` and returns a brand-new `dataclasses.Field`. Every class owns its own `Field`, while the shared row definition lives in one function.
- **Immutable `Annotated[T, ParamMeta(...)]` type aliases.** Because `Annotated` metadata is never mutated by `@dataclass`, a single alias such as `Columns = Annotated[frozenset[str] | None, ParamMeta(...)]` can be reused across classes without a factory call.

For `vfs.steps`, `Annotated` fails two concrete requirements (verified in `probes/probe_ty_variants.py` and `probes/output.md`):

1. Four non-nullable `path` rows carry plain `str` defaults in `PARAMS` and in `AsyncVirtualFileSystem` signatures (`destroy.path = "/.vfs/trash"`, `exec.cwd = "/"`, `add_member.path = "/"`, `remove_member.path = "/"`), while the step field's static type is `Path` (a `str` subclass). Under `Annotated[Path, ...] = "/.vfs/trash"`, `ty 0.0.60` raises `error[invalid-assignment]: Object of type Literal["/.vfs/trash"] is not assignable to Path`.
2. `Vid` is already `Annotated[str, "20 lowercase hex characters..."]` (`src/vfs/vid.py:30`). Wrapping fields in an outer `Annotated` layer mixes parameter-table metadata with domain-type `Annotated` extras, complicating `get_type_hints(cls, include_extras=True)` equality checks.

Therefore `field(metadata=...)` via `param(...)` plus fresh zero-argument factory helpers for the 13 shared rows is the cleaner fit.

### 2. Zero runtime overhead on hot paths

FastAPI, Typer, Cyclopts, and `cappa` all separate **declaration-time reflection** from **request-time execution**: `get_type_hints` and `dataclasses.fields` run once at registration or module import, compiling an immutable lookup structure (`Dependant`, `Parameter` list, or `ParamSpec` tuple) that every hot-path call reads directly.

In `vfs`, `param_violation` runs on every verb call (about 150,000 calls per day at the reference deployment, 20 per second at peak). Building `PARAMS: Final[dict[Op, tuple[ParamSpec, ...]]]` once when `vfs.params` is imported leaves `param_violation` reading the exact same `dict[Op, tuple[ParamSpec, ...]]` of `NamedTuple` rows it reads today, with zero reflection, zero `dataclasses.fields()` calls, and zero `get_type_hints()` calls per verb call.

When the policy spec later instantiates step objects (only when a policy is registered for the verb), `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` avoids both per-instance `__dict__` allocation and Pydantic's per-field validation cost (the ingress gate and router have already validated and normalized every argument).

### 3. Static type-checker (`ty`) and doc-extractor (`griffe`) accuracy on `field(...)` factories

A custom wrapper around `dataclasses.field(...)` faces two static-analysis trade-offs, both executed in `probes/probe_ty_variants.py` and `probes/output.md`:

- **Plain `@dataclass` + `def param(...) -> Any`.** `ty 0.0.60` checks every attribute read (`step.path: Path`), every keyword argument value type (`MkdirStep(path=123)` fails with `invalid-argument-type`), `kw_only`, `frozen`, and `field(init=False)` on base classes, and accepts `path: Path = param("path", nullable=False, default="/.vfs/trash", ...)` with zero `# type: ignore`. `griffe` (`scripts/docs_export.py`) recognizes `@dataclass`, attaches the `dataclass` label, and synthesizes `__init__`. The one limitation: because `param` is not a PEP 681 `field_specifier`, `ty` treats `path: Path = param("path", required=True, ...)` as having a default value, so omitting a required keyword argument when directly instantiating a step class (`MkdirStep()`) is caught at runtime (`TypeError`) rather than statically by `ty`.
- **PEP 681 `@dataclass_transform(frozen_default=True, kw_only_default=True, field_specifiers=(field, required_param, ...))`.** Executed on `ty 0.0.60`: `ty` catches missing required arguments (`GrantDT(authority="alice", path=Path("/a"))` -> `missing-argument`), rejects `init=False` arguments (`paths=()` -> `unknown-argument`), rejects wrong argument types (`path="/.vfs/trash"` -> `invalid-argument-type`), and accepts default `"/.vfs/trash"` in `param(...)`. Two costs appear in practice: (a) PEP 681 requires every optional call to a `field_specifier` to pass `default=` explicitly at the call site — otherwise `ty` flags optional fields like `ReadStep.path` as required (confirmed in `probe_ty_variants.py`), forcing a split into `param(...)` (optional, not in `field_specifiers`) and `required_param(...)` plus every required helper (`_principal`, `_group`, `_member`) in `field_specifiers`; and (b) `griffe` does not evaluate `@dataclass_transform` on a custom decorator, so `cls.labels` loses `dataclass` and `cls.members["__init__"]` is `None`, breaking `scripts/docs_export.py` when the policy spec exports the step classes.

Because `docs_export.py` depends on `griffe` recognizing `@dataclass`, plain `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` with a single `param(...) -> Any` is the lower-risk choice; `@dataclass_transform` remains an option if `docs_export.py` is later taught about it or if static required-arg checking on direct step construction becomes necessary.

Two `ruff 0.15.22` rules interact with `param(...)` on `@dataclass`:

- **`RUF009` (`function-call-in-dataclass-default-argument`).** Executed on `probes/prototype_steps.py`: `ruff` fires 38 `RUF009` errors on `param(...)` and shared-helper calls whose field annotation is a non-builtin type (`Path`, `Mapping`, `ByteRange`, `Vid`, `Entry`, `EditOperation`, `Edge`, `TwoPathOperation`), because `ruff` only exempts `dataclasses.field` by name. A single file-level `# ruff: noqa: RUF009` in `src/vfs/steps.py` (with an explanatory module docstring note that `param()` returns `dataclasses.field()` with immutable defaults) resolves all 38 without modifying `pyproject.toml`.
- **`TC001` / `TC003` (`flake8-type-checking`).** Because `typing.get_type_hints(cls, include_extras=True)` evaluates every field annotation at runtime, imports whose statement carries only annotation-used symbols (`Mapping` from `collections.abc`, `Edge`/`Entry` from `vfs.models`, `EditOperation` from `vfs.storage.replace`, `Vid` from `vfs.vid`) must remain at runtime with `# noqa: TC001` or `# noqa: TC003`, matching `src/vfs/models/entry.py:44` and `src/vfs/results/grants.py:13`. Statements that also import a runtime-used constant (`vfs.ops`, `vfs.paths`) need no `noqa` (and adding one triggers `RUF100`).

### 4. Exact nullable vs required vs default typing

Three orthogonal parameter states exist in `PARAMS` and in `AsyncVirtualFileSystem` signatures:

1. **Required (`required=True`).** The caller must supply a non-`None` value; the gate refuses `None` with `"{op} {name} is required"` (`src/vfs/params.py:698-700`) regardless of `spec.nullable`. There are 20 such rows on `dev` at `4cfbc4a` (19 with `nullable=True` and 1, `chmod.executable`, with `nullable=False`). None of their signatures carries `| None`, and their dataclass field has no default and type `T` (no `| None`).
2. **Optional, non-nullable (`required=False, nullable=False`).** The parameter carries a non-`None` default (`False`, `True`, `0`, `10`, `()`, `"sensitive"`, `"lines"`, `"system"`, `"/"`, `"/.vfs/trash"`); the gate refuses `None` through the kind check. There are 37 such rows on `dev` at `4cfbc4a`. Their dataclass field has `default=spec.default` and type `T` (no `| None`).
3. **Optional, nullable (`required=False, nullable=True`).** `None` is a lawful value (with `default=None`, except `traverse.depth` with `default=1` and `traverse.limit` with `default=128`, where `None` means unbounded). There are 75 such step rows on `dev` at `4cfbc4a` (plus the 37 call rows). Their dataclass field has `default=spec.default` and type `T | None`.

Across all 169 rows of all 26 verbs on `dev` at `4cfbc4a`, the single rule `holds_none == (spec.nullable and not spec.required)` agrees with `AsyncVirtualFileSystem`'s signatures with 0 mismatches (executed in `probes/inspect_dev.py` and `probes/verify_prototype.py`).

### 5. Base-class field inheritance and name collisions in dataclasses

In Python `dataclasses`, `dataclasses.fields(Sub)` always emits fields in MRO order, placing every base-class field ahead of every subclass field, and a subclass field with the same name as a base-class field overrides it (replacing `init=False` with `init=True` and breaking type compatibility). Two rules follow for a hierarchy where a later spec adds `authority`, `via`, `paths` (`init=False`), and `subtree` (`init=False`) to `Step`:

- **Row extraction filters by metadata key.** `rows_of(step_type)` collects only fields whose `metadata` carries the parameter-row key, ignoring base-class fields without it.
- **No verb parameter field may share a name with `Step`'s planned attributes.** On `dev` at `4cfbc4a`, 11 verbs take a parameter named `paths`: the 3 scope verbs (`glob`, `grep`, `search`, kind `str_seq`) and the 8 batched verbs (`read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse`, kind `path_seq`, replacing the removed `observations` parameter). Both sets must rename their dataclass field (`roots` on the 3 scope verbs; `targets` on the 8 batched verbs) while keeping `name="paths"` on the generated `ParamSpec`. No other parameter name across the 26 verbs collides with `Step` or `ExecStep.tool`.
