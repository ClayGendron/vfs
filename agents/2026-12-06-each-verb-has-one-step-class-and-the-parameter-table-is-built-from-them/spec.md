# Each verb has one step class, and the parameter table is built from them

A draft of 2026-12-06, reviewed that day with the verdict "Not yet" (`reviews/2026-12-06-spec-review.md`, one High, three Medium, six Low, each with fix text), and held: the review finds that a table built from classes is not better for the code while nothing reads the classes, so this cut lands just ahead of the policy cut and not alone. Two things it must take in when it is next opened: the type rule of the review's High (a field's type holds `None` only where the row is nullable and not required), and the verb `chmod`, which the executable-bit spec adds to the same table. The text below is not yet amended to the review. It is the second of three cuts of `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec), made after that spec's second review (`agents/2026-11-22-a-policy-judges-each-step/reviews/2026-12-06-spec-review-2.md`, finding M3). It carries the policy spec's decisions 2 and 3, with the findings of both reviews that belong to them. It changes no behaviour: the table it builds equals today's row for row. It is built on a tree that holds two other changes, merged into its branch before its first test: the rename of `run` to `exec`, whose code is on `origin/run-is-renamed-exec-and-takes-words-and-input` at `1a0691a3` and agrees with its spec (`agents/2026-12-06-run-is-renamed-exec-and-takes-words-and-input/spec.md`, at `7f2bbd13`); and the request key, whose spec is on `origin/request-key-is-an-argument-of-every-keyed-verb-at-the-router` at `67a17301` (`agents/2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md`) and whose code may still be in build. `path:line` citations of `dev` are read at `57c61c88`; those of the `exec` branch say so.

## The outcome wanted

Each verb's arguments are written once, as the fields of a typed class, and the gate's table of rows is built from those classes. A later spec shows a policy a value of the class; this spec only writes the classes and builds the table from them.

```python
from vfs.steps import STEPS, EditStep

EditStep.verb                       # "edit"
STEPS["edit"] is EditStep           # True
# vfs.params.PARAMS["edit"] holds the same rows it holds today, built from EditStep's fields
```

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| The parameter table, `src/vfs/params.py` | built on `dev`: 25 verbs, 152 rows (EXECUTED, `agents/2026-11-22-a-policy-judges-each-step/probes/table.out`) | Every row, its words and its order. |
| The rename of `run` to `exec` | built on its branch at `1a0691a3`: 25 verbs, 156 rows (EXECUTED by the second review); `exec`'s seven rows at `src/vfs/params.py:436-450` there; the kind `str_map` at `:48` there; `EXEC_OPS == {"exec"}` at `src/vfs/ops.py:100` there | `ExecStep` and the kind `str_map`. |
| The request key | specified, reviewed "Fit to build"; its code may still be in build | `KEYED_OPS`, the eleven verbs that take `request_key`; the kind `request_key`; the one row `_REQUEST_KEY` just before `_AUTHORITY` on each (its decisions 1 and 4). 167 rows in all, by the second review's count. |
| The lint's layer ladder, `tests/lint/test_code_shape.py:59-87` | built on `dev` | One new rung. |

**If the merged code differs from a spec.** The code wins. Before its first test, the build reads the merged tree's `PARAMS` and each verb's signature on `AsyncVirtualFileSystem`. A step class follows its verb's signature and the merged table's rows, not this spec's tables. Where a row of `exec`, or a `request_key` row, differs from decisions 3 and 6 below in name, kind, default, nullability or place, the build writes the class to the code, and its pull request names each difference, since this spec's tables are then out of date and the policy spec reads them.

## Terms

- **Verb.** One of the operations in `Op` (`src/vfs/ops.py:38-64`), 25 on the merged tree.
- **Step class.** The Python class whose fields are one verb's arguments, such as `EditStep`.
- **Row.** One `ParamSpec` of `PARAMS`: a parameter's name, kind, whether it is required and nullable, its bounds, choices, default and words.
- **Call row.** A row that describes the call and not what the verb acts on: `authority`, and `request_key`.

## What the code does today

| Fact | How it is known |
|---|---|
| Every row is a `ParamSpec(...)` written in `params.py`, the two call rows among them (`src/vfs/params.py:159` on `dev`, `:178` on the `exec` branch). Shared rows are module constants (`_COLUMNS`, `_OBSERVATIONS`, `_SCOPE_PATHS`, `_AFTER`, `_LIMIT`, `_PRINCIPAL`, `_GROUP`, `_MEMBER`, `_MOUNT_PATH`, `_EDGES`, `_EDGE_SOURCE`, `_EDGE_TARGET`, `_EDGE_TYPE`). | READ. |
| `authority` is the last row of every verb, once. | EXECUTED by the first review. |
| Three verbs take a scope parameter named `paths`: `glob`, `grep` and `search`. | EXECUTED, `probes/table.out` of the policy spec. |
| `RULES` holds 30 shape rules and `VALUE_RULES` 10 on `dev`; the `exec` branch adds one shape rule and one entry of value rules for `exec`. | EXECUTED; READ, `src/vfs/params.py:605`, `:633` on the `exec` branch. |
| The signature test pins each verb's signature on `AsyncVirtualFileSystem` to its rows. | READ, `tests/test_params.py:33`. |
| `params.py` imports `vfs.results.paging` and `vfs.storage.slicing`, and sits on the rung of `vfs.storage.backends`. | READ, `src/vfs/params.py:22-26`; `tests/lint/test_code_shape.py:59-87`. |

## The problem

A verb's arguments are described once today, as rows, which a gate reads well and a person writing a policy cannot: a row is not an attribute an editor completes or a type checker checks. A policy needs the arguments as typed attributes. Writing them a second time, beside the rows, would make two descriptions that drift. The classes must be written once, by hand, and the rows built from them.

## Decisions

### 1. `src/vfs/steps.py` holds one frozen class for each verb

- One `@dataclass(frozen=True, slots=True, kw_only=True, repr=False)` class for each verb of `Op`, a subclass of `Step` (decision 5). Its name is the verb's name in capitalised words with `Step` after it: `EditStep`, `SetPostureStep`, `ExecStep`. Its `verb` is a `ClassVar[Op]`.
- `STEPS: Final[dict[Op, type[Step]]]` maps each verb to its class, in `Op`'s order.
- **A verb added later joins** in the change that adds it to `Op`: that change writes its class here, by the same naming rule, and `test_every_op_has_one_step_class` fails until it does. On a tree with a 26th verb the module holds 26 classes, and nothing else in this spec changes.
- `repr=False` on every class, so the default `repr` prints no field and therefore no body. The policy spec gives `Step` its own `repr`.
- Nothing outside `steps.py` and `params.py` imports a step class in this spec. `vfs` exports none of them yet: the policy spec exports them with their reference page, so that no exported name lands without a page.

### 2. A field carries its row

```python
@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class EditStep(Mutation):
    """An ``edit`` that is about to run."""

    verb: ClassVar[Op] = "edit"
    path: Path | None = param("path", doc="the file to edit")
    old: str | None = param("str", doc="sugar form: text to find")
    new: str | None = param("str", doc="sugar form: replacement text")
    edits: tuple[EditOperation, ...] | None = param("edits", doc="native form: sequential, atomic EditOperation list")
    observations: tuple[Observation, ...] | None = param("observations", doc="row-addressed targets")
    replace_all: bool = param("bool", nullable=False, default=False, doc="replace every match of old")
    if_vid: Vid | Literal["absent"] | None = param("vid", doc="single form: the vid of the file the edit changes, or ABSENT")
    if_vids: Mapping[str, Vid | Literal["absent"]] | None = param("vids", doc="batch form: the vid required at each named row's path, or ABSENT")
```

- `param(kind, *, name=None, required=False, nullable=True, minimum=None, maximum=None, choices=None, default=None, doc="")` returns a dataclass field whose default is `default`, and whose metadata holds a `ParamSpec` of the row. `name` is the row's name where it differs from the field's (decision 4).
- `ParamKind`, `ParamSpec`, `param` and `INT_CEILING` move to `steps.py`; `params.py` imports them back, so every name `params.py` exports today is still exported there.
- A row shared by several verbs today becomes a small function in `steps.py` that returns a fresh field, `columns()`, `observations()`, `scope_paths()`, `after()`, `limit()`, `principal()`, `group()`, `member()`, `mount_path()`, `edges()`, `edge_source()`, `edge_target()`, `edge_type()`, since one dataclass field cannot serve two classes. The choice sets the rows name (`CASE_MODES`, `OUTPUT_MODES`, `OBJECT_KINDS`, `GRANTABLE`, `POSTURES`) move with them and are imported back by `params.py`.
- A required field has no default and is still keyword-only, since every class is `kw_only`.

### 3. `PARAMS` is built from the classes, and no row is written in `params.py`

- The two call rows are written once in `steps.py`, as `AUTHORITY_ROW` and `REQUEST_KEY_ROW`, `ParamSpec` constants with the name, kind, defaults and words the merged tree gives `_AUTHORITY` and `_REQUEST_KEY`. Neither is a field of any class (decision 6).
- `params.py` builds `PARAMS` when it is imported. For each verb, in `Op`'s order as today: the rows of its class's fields in the order they are written, then `REQUEST_KEY_ROW` when the verb is in `KEYED_OPS`, then `AUTHORITY_ROW`. That is the order the merged tree has, so the signature test holds unchanged.
- `RULES`, `VALUE_RULES`, `param_violation`, the rule classes and every value check, the `str_map` and `request_key` branches of `_check_value` among them, stay in `params.py` untouched.
- **No `ParamSpec(` call is left in `params.py`.** Every row is written once, in `steps.py`: the step rows as fields, the call rows as constants beside them. A row written in `params.py` would be a second place where a parameter is named, which is what the classes exist to end.
- **The table built equals the merged tree's**: 25 verbs and 167 rows on the tree the second review counted, each row's nine fields equal, in the same order. A frozen copy of the merged tree's table, written by the build's first commit before any other change, pins it.
- A parameter added later is a field of its class, written after the class's last field with `param(...)`, so its row lands before the call rows. A kind added later gains a row in decision 4's table in the same change. A change that alters a row changes the frozen copy in the same commit.

### 4. The type of a field follows its row's kind

| Kind | Field type |
|---|---|
| `path` | `Path \| None`, or `Path` where the row is not nullable |
| `str`, `int`, `bool`, `bytes` | The type, or it with `None` |
| `dict` (`exec`'s `arguments`) | `Mapping[str, Any] \| None` |
| `str_map` (`exec`'s `env`) | `Mapping[str, str] \| None` |
| `vid` | `Vid \| Literal["absent"] \| None` |
| `vids` | `Mapping[str, Vid \| Literal["absent"]] \| None` |
| `str_seq` | `tuple[str, ...]`; the three scope fields `tuple[Path, ...]` |
| `str_set` | `frozenset[str] \| None` |
| `range` | `ByteRange \| None` |
| `entries`, `observations`, `edits`, `edges` | `tuple[Entry, ...]`, `tuple[Observation, ...]`, `tuple[EditOperation, ...]`, `tuple[Edge, ...]`, each `\| None` |
| `pairs` | `tuple[TwoPathOperation, ...] \| None` |
| `authority`, `request_key` | No field: decision 3's call rows |

Every type named is exported from `vfs` (EXECUTED by the first review). The types are the ones a value built by the policy spec holds; this spec builds no value, so it converts nothing.

**The scope field is `roots`.** On `glob`, `grep` and `search` the scope parameter is named `paths`, and every step will carry a core attribute of that name with another meaning (the policy spec). On those three classes the field is `roots`, and its row keeps the name `paths` through `param(..., name="paths")`.

### 5. `Step` is every class, and `Mutation` is the one group

`Step` is the base class of every step class. `Mutation` is the base class of the 15 whose verb is in `WRITE_GATED_OPS` (`src/vfs/ops.py:106-107`): `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`. Neither has a `verb`. `ExecStep` is in no group, and no group is made for the reads.

Reason: `WRITE_GATED_OPS` is the set a read-only mount refuses, so it is the project's one answer to "what changes something", a change of rights included. A read group can be added later without changing any class.

| Class | Group | Its fields |
|---|---|---|
| `ReadStep` | | `path`, `observations`, `columns`, `range` |
| `StatStep` | | `path`, `observations`, `columns` |
| `LsStep` | | `path`, `observations`, `after`, `limit`, `columns` |
| `TreeStep` | | `path`, `max_depth`, `after`, `limit`, `columns` |
| `GlobStep` | | `pattern`, `roots`, `observations`, `ext`, `ext_not`, `globs_not`, `case_mode`, `kind`, `max_count`, `after`, `limit`, `columns` |
| `GrepStep` | | `pattern`, `roots`, `observations`, `ext`, `ext_not`, `globs`, `globs_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `before_context`, `after_context`, `output_mode`, `max_count`, `allow_scan`, `columns` |
| `SearchStep` | | `query`, `limit`, `roots`, `observations`, `ext`, `ext_not`, `globs`, `globs_not`, `columns` |
| `TraverseStep` | | `method`, `path`, `observations`, `depth`, `edge_types`, `edge_types_not`, `minimal`, `limit`, `columns` |
| `GrantsStep` | | `path` |
| `ExecStep` | | `path`, `args`, `arguments`, `stdin`, `cwd`, `env` |
| `WriteStep` | `Mutation` | `entries`, `path`, `content`, `data`, `if_vid`, `if_vids`, `if_absent`, `append`, `parents` |
| `EditStep` | `Mutation` | `path`, `old`, `new`, `edits`, `observations`, `replace_all`, `if_vid`, `if_vids` |
| `DeleteStep` | `Mutation` | `path`, `observations`, `cascade`, `if_vid`, `if_vids` |
| `RestoreStep` | `Mutation` | `path`, `observations`, `if_vid`, `if_vids` |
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

### 6. `ExecStep` follows `exec`'s rows, and no class has a call row

`ExecStep`'s fields are `exec`'s rows on its branch, in order (`src/vfs/params.py:436-450` at `1a0691a3`): `path` (`path`, required), `args` (`str_seq`, not nullable, default `()`), `arguments` (`dict`), `stdin` (`bytes`), `cwd` (`path`, not nullable, default `"/"`), `env` (`str_map`). There is no `RunStep`.

`request_key` is not a field. It names the call for the storage's replay, as `authority` names who calls; it is not a thing the verb reads or changes. Two calls equal in every argument but their key are the same step, and the policy spec's canonical form of a stored step must not tell them apart by it.

### 7. `steps.py` sits on a rung of its own

`steps.py` imports `vfs.ops`, `vfs.paths`, `vfs.vid`, `vfs.models`, `vfs.storage.grants` and `vfs.storage.replace`, and nothing from `vfs.results`. `params.py` imports it. `LAYERS` in `tests/lint/test_code_shape.py:59-87` gains one rung, `("vfs.steps",)`, between the rung of `vfs.storage` and the rung of `vfs.params`. The policy spec adds its own rung above it.

### 8. What this spec leaves to the policy spec, and why none of it needs a rewrite

The policy spec adds to `Step`: the fields `authority` and `via`, keyword-only; the computed attributes `paths` and `subtree`, as fields with `init=False` set in `__post_init__`; the method `touches`; the property `tool` on `ExecStep`; `Step.__repr__`; and `steps.build`, which converts the caller's arguments into the types of decision 4. Every class is `kw_only`, so a field added to the base class later, with or without a default, changes no subclass's source, and every attribute above is added to `Step` alone. Nothing of policies is built here: no `via`, no `Line`, no registry, no `build`.

## Cost

Building `PARAMS` reads 25 classes' fields once, when `params.py` is imported: 167 rows, once per process. The gate reads the same dictionary of tuples it reads today, so a verb call pays nothing. Nothing is stored.

## Left as it is

- The rules, the value rules and every refusal message, in `params.py`.
- Every verb's signature.
- Exports from `vfs`, which the policy spec adds with its pages.

## Tests

Each is written and seen failing before the code, and counts.

`tests/test_steps.py` (new):

- `test_every_op_has_one_step_class`: `set(STEPS)` equals `ALL_OPS`; each class's `verb` is its key; each name is the verb in capitalised words with `Step`; 25 classes on the merged tree, and no `RunStep`.
- `test_mutation_is_the_write_gated_ops`: the verbs of the subclasses of `Mutation` in `STEPS` equal `WRITE_GATED_OPS`, 15; `ExecStep` is a subclass of neither group.
- `test_the_table_built_equals_the_frozen_table`: `PARAMS` equals `tests/fixtures/params/table.json`, written from the merged tree by the build's first commit: each verb in order, each row's nine fields with `choices` sorted. 25 verbs and 167 rows on the tree the second review counted.
- `test_the_rules_are_unchanged`: the `repr` of each rule of `RULES` and `VALUE_RULES`, in order, equals the same fixture's.
- `test_params_py_writes_no_row`: the source of `params.py` holds 0 `ParamSpec(` calls.
- `test_the_call_rows_close_each_verb`: for each verb, `authority` is its last row, and `request_key` its second-to-last exactly when the verb is in `KEYED_OPS`.
- `test_no_step_class_has_a_call_row_as_a_field`: across the classes, 0 fields named `authority` or `request_key`.
- `test_each_class_follows_its_verbs_signature`: for each verb, the names of its class's fields, in order, with their defaults, equal the parameters of `AsyncVirtualFileSystem.<verb>` less `authority` and `request_key`.
- `test_each_field_type_follows_its_kind`: for each field, `typing.get_type_hints` of its class gives the type decision 4's table gives its row's kind.
- `test_the_scope_of_a_search_keeps_its_parameter_name`: the rows of `glob`, `grep` and `search` each hold one named `paths`; the three classes have a field `roots` and none named `paths`.
- `test_a_step_is_frozen`: one value of each class, built with its required fields; assigning a field raises `FrozenInstanceError`, 25 cases.
- `test_a_steps_repr_holds_no_field`: the `repr` of a `WriteStep` whose `content` is a marker string does not hold the marker.

`tests/test_params.py`: every test on the merged tree passes unchanged, the signature test and the refusal messages among them.

`tests/lint/test_code_shape.py`: the ladder holds with the new rung.

## Scope

One pull request, on the branch that holds the merged `exec` rename and request key. In: `src/vfs/steps.py` (new); `src/vfs/params.py`, which keeps its rules and checks and builds its table; `tests/lint/test_code_shape.py`, one rung; `tests/test_steps.py` and the fixture `tests/fixtures/params/table.json`. `params.py` shrinks; `steps.py` is expected under the 1,000-line ceiling, and if it is over it takes an entry in `MODULE_LINE_BASELINE` by ruling 74 in the same commit. The local gate: `tests/test_steps.py`, `tests/test_params.py`, `ruff check`, `ruff format --check`, `ty check`, and `pytest tests/lint -q`.

Out: everything of the policy spec but this, and the storage's judgements, which are their own spec (`agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md`). The two specs are independent and may land in either order.

## What the docs must say

The module docstring of `steps.py`: that each class is the one description of its verb's arguments, that `PARAMS` is built from them, and how a parameter or a verb is added. The module docstring of `params.py`: that its rows come from `steps.py`. No published page changes, since nothing is exported yet.

## Earlier decisions this reverses

None of the code's. The parameter table stops being written in `params.py`; its rows and its gate are unchanged.

## Old numbers, and the reviews

| Before the cut, in the policy spec | Here |
|---|---|
| Decision 2: one class per verb, the naming rule, `STEPS` | Decision 1 |
| Decision 2: `param` and the shared rows | Decision 2 |
| Decision 2: how the table is built, the call rows, no `ParamSpec(` in `params.py`, a parameter added later | Decision 3 |
| Decision 2: the type of a field | Decision 4 |
| Decision 2: the scope field `roots` | Decision 4 |
| Decision 2: `ExecStep`, field by field, and `request_key` not on the step | Decision 6; `stdin` held by reference, `cwd` not in `paths` and the property `tool` are the policy spec's, since they concern a built value |
| Decision 2: the layer ladder | Decision 7 (the `vfs.steps` rung); the policy spec keeps the `vfs.decisions` rung |
| Decision 3: `Step` and `Mutation` | Decision 5 |
| `test_every_op_has_one_step_class`, `test_mutation_is_the_write_gated_ops`, `test_no_step_class_has_a_call_row_as_a_field`, `test_the_scope_of_a_search_keeps_its_parameter_name` | The same names, here |
| `test_the_table_is_built_from_the_step_classes` | `test_the_table_built_equals_the_frozen_table`, `test_params_py_writes_no_row` and `test_the_call_rows_close_each_verb` |
| `test_a_step_is_frozen` | Here for each class's fields; the policy spec keeps the cases of `paths`, `authority`, `via` and the read-only views |
| Choices 16 and 17 | Choices 1 and 2 |

| Finding | Where it is met |
|---|---|
| First review H2 (the two pending table changes) | Decisions 3, 4 and 6; "If the merged code differs from a spec" |
| Second review M3 (three changes) | This spec is the second cut |
| Second review L3 (the `exec` branch has code; no rule for code that differs) | The opening paragraph, Builds on, and "If the merged code differs from a spec" |

## Not checked

- The request key's code, which may not exist yet; its rows are read from its spec.
- The line count `steps.py` reaches.
- Whether any test outside `tests/test_params.py` reads `PARAMS` in a way the build changes; the frozen copy pins the table itself.

## Choices to confirm

1. **Does a step class carry `request_key`?** Taken: no, as it carries no `authority` field; the key names the call, not the change.
2. **Where the two call rows are written.** Taken: in `steps.py`, so `params.py` writes no row. The other side keeps two rows in `params.py` and drops the rule.
3. **Are the classes exported from `vfs` now?** Taken: no; the policy spec exports them with their page, so no name is exported before a page shows it.
4. **What wins when merged code differs from a spec.** Taken: the code, and the pull request names each difference.

## One line

Each verb's arguments are written once as a frozen class in `steps.py`, and the gate's table is built from those classes and equals today's row for row; nothing of policies is built, and nothing behaves differently.
