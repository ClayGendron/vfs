# A policy allows or denies each step before it runs

A draft, first written on 2026-11-22 and rewritten in full on 2026-12-06 to the rulings of 2026-12-05 and 2026-12-06 and to `dev` at `57c61c88`, against which every `path:line` below was read. It is not reviewed, and nothing in it is built. It serves roadmap story H3, criterion 1, under gate b ("Human in the loop", `context/standards/roadmap.md:77`, `:336`). It is the first of the jobs chain that `agents/2026-11-22-the-specs-for-jobs-and-sessions/overview.md` maps: this spec, then the job spec, then the line-replay spec. The draft of 2026-11-22 was three landings and also served the session, rewind and job specs; it is cut here to one pull request, a policy that allows or denies, and the four parts that only other specs use are written as three short specs of their own (decision 22). Decision numbers are kept from the draft, because other specs cite them: a decision whose matter moved to another spec keeps its number and says where it went. The probes run for this rewrite are under `probes/`, each with its output beside it.

## The outcome wanted

A host hands VFS functions of its own, and VFS shows each one every verb call it is typed for, before the call changes or reads anything. A function allows the call or denies it with a reason. A denial refuses the call whole, and the caller reads the reason and the function's name. A function that breaks refuses the call too. A file system with no such function, or with none typed for the verb being called, pays nothing for that verb.

```python
from vfs import AsyncVirtualFileSystem, Decision, DeleteStep, MoveStep, policy

@policy
async def contracts_are_frozen(step: DeleteStep | MoveStep) -> Decision:
    if step.touches("/contracts"):
        return Decision.deny("Contracts are frozen until Friday.")
    return Decision.allow()

fs = AsyncVirtualFileSystem(storage=..., policies=[contracts_are_frozen])
result = await fs.delete("/contracts/acme.md", authority=scout)
# result.success is False; one error of kind vfs.permission_denied.policy that names the policy and its reason
```

How it is seen: the refusal's kind, its words and the counts of policy calls, rights proofs and dispatches in the tests below.

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| The parameter table, `src/vfs/params.py` | built on `dev` | Its rows become the fields of the step classes (decision 2). 25 verbs and 152 rows today (EXECUTED, `probes/table.out`). |
| The vid, `src/vfs/vid.py` | built on `dev` | `if_vid` and `if_vids` on `write`, `edit`, `delete`, `restore` and `move` (`src/vfs/params.py:212-253`, `:278-283`), of the kinds `vid` and `vids`, with the mark `ABSENT` (`src/vfs/vid.py:33`). The step classes carry them as the table has them. |
| The kernel store, `src/vfs/kernel_store/` | built on `dev` | Nothing. This spec writes no record. A step holds nothing that reaches the store, so the rule that no session, policy or tool reaches it (`agents/2026-11-22-the-kernel-keeps-records-of-its-own/spec.md`, decision 21) holds. |
| The rights question `holds`, `src/vfs/storage/protocol.py:549-567` | built on `dev` | The shape of the new question `admits` (decision 11), and the rule for a storage that keeps grants and cannot answer (`src/vfs/mounts.py:375-397`). |
| The cancellation rule, `documentation/maintainers/cancellation.md` | built on `dev` | A call cancelled while a policy is asked has reached no storage. |
| The synchronous face, `src/vfs/sync.py` | built on `dev` | One loop on one thread; a call runs in a copy of its caller's context (`src/vfs/sync.py:96-100`); a verb called from the loop thread is refused `invalid` (`:746-753`). |
| The shell, `src/vfs/shell/host.py` | built on `dev` | Each command a line runs calls public verbs as the line's authority, and a refused verb becomes a host error by the exact kind (`:113-121`, `:617-627`). |

**The rulings this spec is written to.** Each wins over the draft's text, and the text below is written to it.

| Ruling, of the write-up `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md` | What it does here |
|---|---|
| 3: only a session is guarded, by `write_guard`; `strict=` is gone; a bare `fs.cli` line is not guarded | A line made through `fs.cli` reaches the public verbs through the plain kernel, and each verb it makes is a step (decision 6). `strict` is named nowhere here. The session's own policies, which the draft gave through `fs.session(..., strict=True, policies=())`, are a short spec of their own and are written there to `write_guard` (decision 17). |
| 7: a call whose authority names no person is never interrupted; its step fails and no job is stored | No policy can ask anything in this spec, so nothing here interrupts. Decision 18 says what the rule means for a policy, and the short spec that adds asking builds it (decision 22). |
| 34: vfs is a kernel and not a central authority; a step that needs approval asks its caller, and vfs does not establish that a person answered | The words of this spec and of its pages say that a policy allows or denies, and that a policy that needs an answer asks its caller once asking is built; none says that vfs asks a person (decisions 12 and 22, and "What the docs must say"). |
| 35: `Authority.of` means the subjects began the action; `Authority.on_behalf_of` means an agent or something else began it; over MCP every call is on behalf of | A policy reads which from `step.authority` (decision 4). No attribute is added for it. |
| 47 to 52: the verb that runs a thing is `exec`, and `run` is renamed | This pull request names the class `RunStep`, for the verb `run` that `dev` has (decision 2 says why). The rename is the `exec` spec's (`agents/2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md`, decision 2). Host tools do not exist yet and are out of scope. |
| 62 and 69: a policy stays an `async` function and awaits the free function `interrupt` | Decision 7 refuses a policy that is not `async`. `interrupt` is not built here (decision 22). |
| 74: a module's line count is an indicator and not a force | The entries of `src/vfs/base.py` and `src/vfs/storage/backends/database/backend.py` in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:31-32`) rise with this change, in the same commit (Scope). |

**What later specs take from this one, and where it is.**

| Spec | What it takes | Where |
|---|---|---|
| The job spec, `agents/2026-11-22-a-job-is-interrupted-and-resumed/spec.md` | The step classes, `judge` and `Verdict`, `Decision`, the kind `vfs.permission_denied.policy`, `decisions.within`, the system authority's exemption | Here, decisions 2, 6, 12 to 14 and 18 |
| The same | A stop outcome of `judge`, `Decision.answered`, `Refusal.answered`, `to_payload`, `from_payload`, `canonical`, `parameters()`, `guarded`, `fs._chosen`, `policies.review`, and the rule that an answer nobody asks for again never runs the step | `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md` |
| The line-replay spec, `agents/2026-11-22-an-interrupted-line-replays-its-replies/spec.md` | `Line`, `decisions.in_line`, `via`, and a row of its table `WORDED_REFUSALS` for the new kind | Here, decisions 6 and 14; `guarded` is in the short spec above |
| The session spec, `agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` | A handle's own policies, asked after the file system's | `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md` |
| The rewind spec, `agents/2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md` | `RewindStep`, `STEP_CLASSES`, `fs._ask` and `fs._proof` | `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md` |
| The cross-mount copy spec, `agents/2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md` | `CopyStep`, its `paths` and `subtree`, the call site in `_route_two_path`, `admits` | Here, decisions 2, 4, 10 and 11, unchanged in what that spec cites |
| The `exec` spec | `RunStep`, renamed with the verb | Here, decision 2 |

## Terms

- **Verb.** One of the 25 operations in `Op` (`src/vfs/ops.py:38-64`), such as `edit`.
- **Step.** One verb call about to run, with the arguments the kernel has checked, as a typed value that cannot be changed.
- **Step class.** The Python class of the steps of one verb, such as `EditStep`.
- **Group.** A base class that several step classes share. `Mutation` is the one group.
- **Policy.** An `async` function the host writes and marks with `@policy`. It takes a step and returns a decision.
- **Decision.** What a policy returns: allow, or deny with a reason.
- **Registry.** The ordered collection of policies a file system holds.
- **Call site.** The one place in a verb's path through the kernel where its policies are asked.
- **Gate.** The checks the kernel makes with no storage: the arguments (`_gate_params`, `src/vfs/base.py:2845-2858`), the path, the mount's capabilities, the reserved paths and the permission maps (`_gate_entry`, `:2860-2911`).
- **Rights gate.** The first thing a storage does inside a mutating verb: it resolves the caller's rights and judges every path the verb names (`WriteGate.targets` and its kin, called at `src/vfs/storage/backends/database/backend.py:761-766` and the places decision 11 lists).
- **Rights proof.** One call on a storage, `admits`, that runs a verb's rights gate and nothing after it.
- **Fail closed.** A guard that breaks refuses. Fail open is the opposite.
- **The system authority.** `Authority.system()`, the caller that stands for the host's own code (`src/vfs/authority.py:234-237`).
- **Line.** One call of `cli`: a line of bash whose every file access is a call of a public verb.
- **Judging coroutine.** The one coroutine that asks every policy typed for a step and reports what they decided (decision 13).
- **Statement.** A SQL statement other than `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`, and the statistics statements a storage runs on its own (`ANALYZE` and reads of `sqlite_stat`).

## What the code does today

| Fact | How it is known |
|---|---|
| No step class, no `@policy`, no `Decision` and no `policies=` argument exist in `src/`. | EXECUTED: a search of `src/vfs` for each name finds none. |
| The table `PARAMS` holds 25 verbs and 152 rows; `RULES` holds 30 shape rules and `VALUE_RULES` 10. Three verbs take a scope parameter named `paths`: `glob`, `grep` and `search`. | EXECUTED, `probes/table.out`. |
| `WRITE_GATED_OPS` is 15 verbs: `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`. `EXEC_OPS` is `run` alone. | READ, `src/vfs/ops.py:66-68`, `:100`, `:106-112`; EXECUTED, `probes/table.out`. |
| Every public verb calls `_gate_params` first with every argument it was given; a wrong argument is refused `invalid` before anything else is looked at. | READ, `src/vfs/base.py:1033-1046` (write) and each verb. |
| The kernel's gate does not know who is calling. | READ, the docstring of `_gate_params`, `src/vfs/base.py:2846-2853`. |
| A caller's rights are judged by the storage, inside the verb's own transaction, as that transaction's first reads. | READ, `backend.py:761-766` (write), `:811-816` (edit), `:844-850` (delete), `:880-886` (restore), `:944-951` (destroy), `:979-984` (mkdir), `:1026-1033` (mkedge), `:1055-1060` (rmedge), `:1462-1471` (move and copy), and `rights.py:1020`, `:1049`, `:1136` (the grant verbs), `:1450-1452` (membership). |
| On SQLite a mutating verb holds the database's one writer lock from its first read to its commit. | READ, `backend.py:1418-1427`. |
| A one-file `write` issues 9 statements as the system authority and 15 as a named caller whose rights are cached. The write's rights gate, run alone in a read session, issues 4 `SELECT`s, and still 4 over 10, 1,000 and 10,000 new paths. | EXECUTED on a SQLite file, `probes/statements.py` and `probes/statements.out`, twice, the same both times. |
| The storage already answers one rights question outside any verb: `holds`, which the kernel asks before a mount change. It judges a level at a path and reads no row, so it knows neither a row's owner nor its label. | READ, `src/vfs/storage/protocol.py:549-567`, `src/vfs/mounts.py:375-397`, `src/vfs/storage/backends/database/rights_reads.py:45-55`. |
| A storage that keeps grants and cannot answer `holds` refuses the mount change `unsupported`; a storage that declares no grant verb is not asked. | READ, `src/vfs/mounts.py:393-396`. |
| A read's rights are a filter over rows, applied as the storage answers; a row the caller may not see is `not_found`. | READ, `backend.py:1242-1311`. |
| A `restore` gives its verdict on each deleted row when it reads that row, inside its body. | READ, `backend.py:888-916`. |
| `cli` is not an op. Each request of a line is answered by one public verb, called with the line's authority. A line never runs as the system authority. | READ, `src/vfs/ops.py:15-19`, `src/vfs/shell/host.py:240-242`, `:593-627`. |
| The line `cat /a; echo x > /b; rm /c` makes seven calls of public verbs: `stat`, `read`, `stat`, `stat`, `write`, `stat`, `delete`. The line `echo hi` makes none. `cat /missing \|\| echo fallback` makes `stat` and `read`, exits 0 and keeps one warning. | EXECUTED, `probes/line_calls.py` and `probes/line_calls.out`. |
| A chained `glob` or `grep`, one given rows in hand, calls the kernel's own public `stat` or `read` for a fact a row lacks. | READ, `src/vfs/chain.py:101`, `:152`. |
| A batch argument (`entries`, `observations`, `edits`, `moves`, `copies`, `edges`) is made a list once, by the verb or its route, so a generator is read once. | READ, `src/vfs/base.py:1946-1957` and its callers. |
| `run` routes, and no storage that ships answers it. | READ, `src/vfs/storage/protocol.py:469`; `backend.py` has no method `run`. |
| An error kind degrades to its parent by its dotted prefix, for the exception a caller raises; the shell maps a refusal to a host error by the exact kind. | READ, `src/vfs/result_errors.py:359`, `src/vfs/exceptions.py:89-100`, `src/vfs/shell/host.py:113-121`, `:627`. |
| An `Entry` and an `Edge` accept assignment after construction; an `Observation` and an `EditOperation` refuse it. | EXECUTED, `probes/table.out`. |
| The storage is handed values the kernel made: a copy of each entry (`entry.without_mount`, `src/vfs/base.py:2648`) and a new `Edge` for each edge (`:2727`). | READ. |
| Under `asyncio.timeout`, a coroutine that waits past the limit raises `TimeoutError`; one that holds the loop past the limit and returns raises nothing and the scope's `expired()` is false; one that catches the cancellation and returns raises nothing and `expired()` is true; a cancel from the caller reaches the caller as `CancelledError`. | EXECUTED, `probes/timeouts.py` and `probes/timeouts.out`. |
| `src/vfs/base.py` is 3,222 lines and `backend.py` 1,551, each its exact entry in the size list. | READ, `tests/lint/allowlist.py:31-32`. |
| Only `vfs.deadline` and the renderers read the monotonic clock, and a lint test holds it. | READ, `tests/lint/test_code_shape.py` (`CLOCK_READERS`). |

## The problem

A host has no way to put a rule of its own in front of a verb. Access rules say who may do what. They cannot say "no delete under `/contracts` this week", or "an agent may not touch `/finance`".

Three things stand in the way of adding one.

- **A verb's arguments would be described twice.** The gate reads them from a table of rows. A policy needs them as typed attributes. Two descriptions drift.
- **There is no place after the rights check and before the work.** The kernel's gate does not know the caller. The storage judges the caller inside the transaction that then does the work. A host function cannot run there: on SQLite it would hold the one writer lock while it ran, and at the reference deployment's peak of about 20 calls a second, a function that took one second would stall about 20 callers.
- **A guard written by a host can break.** The Cedar study ran a guard that raised an error, and the engine skipped it and allowed the request (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/cedar.md`, section B). A Python function has no proof that it cannot raise.

## Decisions

### 1. A step, a policy and a decision are values about one call, and add no primitive

Article 1 of the constitution allows five first-class things, and requires each to have a path. A step has no path. It is a value the kernel builds about a call and drops when the call ends, as an `Authority` is. A policy is code the host holds, and it is not stored. A decision is a return value. This spec stores nothing: it adds no table, no column and no record, on any engine.

The other articles, as touched. Article 2: a policy's refusal is a `Result`, of a kind in the family "the caller is known and may not" (decision 14). Article 4: the one new call on a storage, `admits`, is a declared protocol, and a storage that keeps grants and lacks it is refused out loud (decision 11). Article 5: nothing here writes, and a call cancelled while a policy is asked has dispatched nothing.

Reason: the overview rules that a session, a turn and a job are records and not primitives, and the things in this spec are not even records.

### 2. Each verb has one step class, and that class is the one description of the verb's arguments

A new module, `src/vfs/steps.py`, holds one frozen dataclass for each of the 25 verbs. The name of a class is the verb's name in capitalised words with `Step` after it. Each class has one field for each parameter of its verb except `authority`, and the field carries what the table's row carries today.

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

- `param(kind, *, name=None, required=False, nullable=True, minimum=None, maximum=None, choices=None, default=None, doc="")` returns a dataclass field whose default is `default` and whose metadata holds the row's facts. `name` is the row's name where it differs from the field's.
- `ParamKind`, `ParamSpec`, `param` and `INT_CEILING` move to `steps.py`, and `params.py` imports them, so every name `params.py` exports today is still exported there. A row shared by several verbs today (`_COLUMNS`, `_OBSERVATIONS`, `_SCOPE_PATHS`, `_AFTER`, `_LIMIT`, `_PRINCIPAL`, `_GROUP`, `_MEMBER`, `_MOUNT_PATH`, the three edge rows, `_EDGES`) becomes a small function in `steps.py` that returns a fresh field, since one dataclass field cannot serve two classes. The choice sets the rows name (`CASE_MODES`, `OUTPUT_MODES`, `OBJECT_KINDS`, `GRANTABLE`, `POSTURES`) move with them and are imported back by `params.py`.
- `params.py` builds `PARAMS` from the classes when it is imported: for each verb in the order the table has today, the rows of its class's fields in the order they are written, then the `authority` row. `RULES`, `VALUE_RULES`, `param_violation` and the rule classes stay in `params.py`. No `ParamSpec(` call is left in `params.py`.
- `STEPS: Final[dict[Op, type[Step]]]` in `steps.py` maps each verb to its class.
- The built table equals today's row for row: 25 verbs and 152 rows, each row's name, kind, bounds, choices, default and words unchanged. The gate, its messages and the signature test are untouched.
- The type of a field follows its row's kind.

| Kind | Field type | What the step holds |
|---|---|---|
| `path` | `Path \| None` | The canonical `Path` the argument resolves to, by `resolve_path`, which is pure and gives the same form with or without its `mutation` flag (`src/vfs/paths.py:400-435`) |
| `str`, `int`, `bool`, `bytes` | The type, or it with `None` | The value as given |
| `dict` (a run's `arguments`) | `Mapping[str, Any] \| None` | A read-only view, `types.MappingProxyType`, of the mapping given |
| `vid` | `Vid \| Literal["absent"] \| None` | The value as given |
| `vids` | `Mapping[str, Vid \| Literal["absent"]] \| None` | A read-only view of the mapping given |
| `str_seq` | `tuple[str, ...]`; the three scope fields `tuple[Path, ...]` | A tuple; each scope root resolved as a path is |
| `str_set` | `frozenset[str] \| None` | A frozenset |
| `range` | `ByteRange \| None` | A `ByteRange` |
| `entries`, `observations`, `edits`, `edges` | `tuple[Entry, ...]`, `tuple[Observation, ...]`, `tuple[EditOperation, ...]`, `tuple[Edge, ...]`, each `\| None` | A tuple of the very objects the verb made its list of (decision 5) |
| `pairs` | `tuple[TwoPathOperation, ...] \| None` | A tuple of the pairs the route made, each a `TwoPathOperation` |

Every type named is exported from `vfs` today, so the reference pages can name them.

Three verbs take a scope parameter named `paths`: `glob`, `grep` and `search`. Every step has a core attribute of that name (decision 4), and the two do not mean the same thing. On those three classes the field is `roots`, and its row keeps the name `paths` through `param(..., name="paths")`.

| Class | Verb | Group | Its own attributes |
|---|---|---|---|
| `ReadStep` | `read` | | `path`, `observations`, `columns`, `range` |
| `StatStep` | `stat` | | `path`, `observations`, `columns` |
| `LsStep` | `ls` | | `path`, `observations`, `after`, `limit`, `columns` |
| `TreeStep` | `tree` | | `path`, `max_depth`, `after`, `limit`, `columns` |
| `GlobStep` | `glob` | | `pattern`, `roots`, `observations`, `ext`, `ext_not`, `globs_not`, `case_mode`, `kind`, `max_count`, `after`, `limit`, `columns` |
| `GrepStep` | `grep` | | `pattern`, `roots`, `observations`, `ext`, `ext_not`, `globs`, `globs_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `before_context`, `after_context`, `output_mode`, `max_count`, `allow_scan`, `columns` |
| `SearchStep` | `search` | | `query`, `limit`, `roots`, `observations`, `ext`, `ext_not`, `globs`, `globs_not`, `columns` |
| `TraverseStep` | `traverse` | | `method`, `path`, `observations`, `depth`, `edge_types`, `edge_types_not`, `minimal`, `limit`, `columns` |
| `GrantsStep` | `grants` | | `path` |
| `RunStep` | `run` | | `path`, `arguments`, and the property `tool`, the last segment of `path` |
| `WriteStep` | `write` | `Mutation` | `entries`, `path`, `content`, `data`, `if_vid`, `if_vids`, `if_absent`, `append`, `parents` |
| `EditStep` | `edit` | `Mutation` | `path`, `old`, `new`, `edits`, `observations`, `replace_all`, `if_vid`, `if_vids` |
| `DeleteStep` | `delete` | `Mutation` | `path`, `observations`, `cascade`, `if_vid`, `if_vids` |
| `RestoreStep` | `restore` | `Mutation` | `path`, `observations`, `if_vid`, `if_vids` |
| `DestroyStep` | `destroy` | `Mutation` | `path` |
| `MkdirStep` | `mkdir` | `Mutation` | `path`, `parents`, `exist_ok` |
| `MkedgeStep` | `mkedge` | `Mutation` | `edges`, `source`, `target`, `edge_type`, `provenance` |
| `RmedgeStep` | `rmedge` | `Mutation` | `edges`, `source`, `target`, `edge_type` |
| `MoveStep` | `move` | `Mutation` | `src`, `dest`, `moves`, `if_vid`, `if_vids` |
| `CopyStep` | `copy` | `Mutation` | `src`, `dest`, `copies` |
| `GrantStep` | `grant` | `Mutation` | `path`, `principal`, `level` |
| `RevokeStep` | `revoke` | `Mutation` | `path`, `principal` |
| `SetPostureStep` | `set_posture` | `Mutation` | `path`, `posture` |
| `AddMemberStep` | `add_member` | `Mutation` | `group`, `member`, `path` |
| `RemoveMemberStep` | `remove_member` | `Mutation` | `group`, `member`, `path` |

The table above is `PARAMS` at `57c61c88` (EXECUTED, `probes/table.out`). The classes are written from the table as it stands on the day this spec is built.

**`RunStep` and not `ExecStep`.** The class is named for the verb in `Op` on the day it is built, by the rule above and the test that pins it (`test_every_op_has_one_step_class`). On `dev` the verb is `run`, so this pull request builds `RunStep` with the fields of `run`'s row, `path` and `arguments`. A class named `ExecStep` for a verb named `run` would break that rule and describe a verb that does not exist yet. The `exec` spec's decision 2 renames `run`, its row and `RunStep` together. If the rename reaches `dev` before this spec is built, the branch merges `dev` first and the same rule gives `ExecStep`, with the fields of `exec`'s row and the property `tool`; nothing else here changes.

`Step`, `Mutation`, `Line` (decision 6) and the 25 classes are exported from `vfs` by name: 28 names.

**The layer ladder.** `steps.py` imports `vfs.ops`, `vfs.paths`, `vfs.vid`, `vfs.authority`, `vfs.models`, `vfs.storage.grants` and `vfs.storage.replace`, and nothing from `vfs.results`. `params.py`, on the rung of `vfs.storage.backends`, imports it. So `LAYERS` in `tests/lint/test_code_shape.py:59-87` gains two rungs between the rung of `vfs.storage` and the rung of `vfs.params`: `("vfs.steps",)` and then `("vfs.decisions",)`. `vfs.judging` joins the rung of `vfs.params`. Nothing on a lower rung imports any of the three.

| Way to hold the description | Verdict |
|---|---|
| The table stays, and the classes are written beside it, with a test that the two agree | Rejected. That is two descriptions, which is what the test would exist to police. |
| The classes are made from the table when the module is imported | Rejected. A type checker and an editor cannot see an attribute made that way, so `step.old` would be untyped. |
| The classes are written by hand, each field carries its row, and the table is built from them | Chosen. |

Reason: a policy's author reads `step.old` in an editor and a type checker checks it, which needs a class written in the source. The gate needs rows. Building the rows from the fields leaves one place where a parameter is named, typed, bounded and worded.

### 3. `Step` is every step, and `Mutation` is the one group

`Step` is the base class of every step class. `Mutation` is the base class of the 15 whose verb is in `WRITE_GATED_OPS` (`src/vfs/ops.py:106-107`): the ten that change the file tree, `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move` and `copy`, and the five that change who may see it, `grant`, `revoke`, `set_posture`, `add_member` and `remove_member`. Neither base class has a `verb`, and neither is ever built.

`RunStep` is in no group. A run of a tool is not a change to the file tree and not a read (`EXEC_OPS`, `src/vfs/ops.py:100`). No group is made for the reads. A policy for several reads names them in a union.

Reason for the fifteen: `WRITE_GATED_OPS` is the set a read-only mount refuses, so it is the project's one answer to "what changes something". A policy that guards `/contracts` and is typed `Mutation` must see a grant on `/contracts`, because a grant there changes who may read the contracts. Reason for no read group: its natural name, `Read`, sits one word from `ReadStep`, and no policy is known that needs every read and nothing else. A group can be added later without changing any policy that exists.

### 4. Every step carries `verb`, `paths`, `subtree`, `authority`, `via` and `touches`

| Attribute | Type | What it holds |
|---|---|---|
| `verb` | `str` | The verb's name, one of `Op`. It is set on the class. |
| `paths` | `tuple[Path, ...]` | Every path the step names, as the kernel sees it, in the order named, with nothing removed. |
| `subtree` | `bool` | Whether the step acts on everything beneath its paths. |
| `authority` | `Authority` | The caller, as the kernel resolves it: the `authority` given, else the kernel's `default_authority`, else the anonymous caller (`caller_for`, `src/vfs/authority.py:336-353`). Never `None`. |
| `via` | `Line \| None` | The line that made the step, or `None` for a direct call. Decision 6. |
| `touches(path)` | `bool` | Whether the step reaches `path`. |

`paths` is computed from the step's own fields when the step is built, so the route hands the step nothing but the caller's arguments (decision 5).

| Verbs | `paths` |
|---|---|
| `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `traverse` | `path`, or the path of each row in `observations` |
| `tree`, `destroy`, `mkdir`, `run`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `path` |
| `write` | The path of each entry. In the single form, `path`. |
| `move`, `copy` | For each pair, its source and then its destination |
| `mkedge`, `rmedge` | For each edge, its source and then its target. In the single form, `source` and `target`. |
| `glob`, `grep`, `search` | Each of `roots`, or the path of each row in `observations`. With neither, `/` alone, because the call reaches every mount. |

`after`, the cursor of a listing, is a path of the kind `path` and is not in `paths`: it says where a page resumes, not what the step acts on.

| `subtree` is true | `subtree` is false |
|---|---|
| `delete` with `cascade`, which is its default; `restore`; `destroy`; `move`; `copy`; `grant`, `revoke`, `set_posture`; `ls`, `tree`; `glob`, `grep`, `search` over roots or over nothing | `read`, `stat`, `write`, `edit`, `mkdir`, `mkedge`, `rmedge`, `traverse`, `run`, `grants`, `add_member`, `remove_member`; `delete` without `cascade`; `glob`, `grep`, `search` over rows in hand |

`touches(path)` is true in two cases.

1. A path the step names is `path`, or lies beneath it.
2. `subtree` is true, and `path` lies beneath a path the step names.

`path` is checked by `resolve_path`. A string that is not an absolute path raises `ValueError`, which fails the policy closed (decision 15). `/contracts2` is not beneath `/contracts`: the test is on whole segments. `touches("/")` is true for every step.

A graph walk follows edges to wherever they lead inside its mount, and `touches` cannot know where. `TraverseStep` names its starting paths only, and a policy that guards reads by path treats a `TraverseStep` by its type. A `destroy` names a path of the trash view (`/.vfs/trash`, or a path beneath it); a policy that guards a folder sees a `DestroyStep` by its type, since the trash path is not beneath the folder.

**Who began the call (ruling 35).** A policy reads it from `step.authority`. A call made with `Authority.of(p)` has `p` as its one subject and as its actor: the subject began it. A call made with `Authority.on_behalf_of(subjects, actor=a)` was begun by `a`, an agent or a service, for those subjects. Over MCP every tool call is on behalf of its subjects. No attribute is added for this: `authority.actor` and `authority.subjects` already say it (`src/vfs/authority.py:206-232`).

Reason for `subtree` as a public attribute: the kernel holds the fact for the permission maps (`reaches_beneath`, `src/vfs/permissions.py:278-287`), `touches` needs it, and "a recursive delete needs a rule" is one a host will write. Where the kernel's fact and this one differ, this one is the wider: a `restore` and a `destroy` reach everything beneath a deleted directory, and a listing names what is beneath its path. A guard that sees too much is the safe error.

### 5. A step is built after every check the kernel makes by itself, only when a policy will see it, and it cannot be rebound

- **When.** At the call site of decision 10, after the gate has passed, and only when a policy is typed for the verb, no policy of this kernel is being asked, the call is not inside `within`, and the caller is not the system authority.
- **From what.** Each public verb gathers its arguments, `authority` among them, in one dictionary, `call`, which it passes to `_gate_params` as it passes its arguments today, and to its route as the keyword `call`. Every argument the verb or its route makes a list of is stored back in `call` as that list before the call site: `entries` in `_route_entry_batch`, `observations` where `_observation_rows` makes them, `edits` in `edit`, `moves` and `copies` as the `TwoPathOperation` list `_route_pairs` makes, and `edges` in `_route_edge_batch`. So a generator the route has used up is never read a second time.
- **How.** `steps.build(op, call, *, authority, via)` takes the class from `STEPS`, converts each field by the table of decision 2, computes `paths`, and builds the step. It runs no check of the gate's again: every value it reads has passed it, and a path that resolved for the route resolves for the step.
- **As the caller gave the call.** An `edit` given `old` and `new` has those two and `edits` is `None`. A `write` given `path` and `content` has those and `entries` is `None`.
- **Frozen.** Every class is `frozen=True`, so assigning an attribute raises `FrozenInstanceError`. An `Observation` and an `EditOperation` refuse assignment too; a run's `arguments` and a `vids` mapping are read-only views.
- **Two models in a step can be changed in place.** An `Entry` and an `Edge` accept assignment (EXECUTED, `probes/table.out`). A policy that assigns to one changes the caller's own object. It does not change what this call hands its storage, because the kernel made the storage's copies before the call site (`src/vfs/base.py:2648`, `:2727`). Freezing the two models is a change of its own: a probe of the draft found that freezing `Entry` by configuration alone breaks its construction, since its validators assign fields.
- **No body is copied.** A `WriteStep` holds the caller's `Entry` objects by reference.
- **Its `repr` holds no body.** `repr(step)` is the class name, the first path, the number of paths and the caller's actor kind, as `EditStep(/contracts/acme.md, 1 path, user)`. A policy that logs a step logs no content.

A step for a 10,000-entry write is a tuple of 10,000 references for `entries` and one for `paths`, with no statement and no copy of an entry. `touches` reads `paths` in order and stops at the first that matches.

Reason: a policy that reads an attribute must be able to trust it, so the step is built from what the gate admitted, in canonical form. Building it only when a policy will see it is what makes a file system with no policy pay nothing.

### 6. `via` is the line that made the step, and the line itself is not a step

```python
@dataclass(frozen=True, slots=True)
class Line:
    text: str    # the line as cli was given it
    cwd: str     # the directory the line started in
```

- **Each verb a line makes is a step.** A `cat` is a `StatStep` and a `ReadStep`. A redirect is a `WriteStep`. An `rm` is a `DeleteStep`. Each has `via` set to the `Line`. A step of a direct call has `via` of `None`. The line `cat /a; echo x > /b; rm /c` makes four `StatStep`s, one `ReadStep`, one `WriteStep` and one `DeleteStep` (EXECUTED, `probes/line_calls.out`).
- **The line itself is shown to no policy.** There is no step class for `cli`, and no policy is asked before a line starts. A line that makes no verb, such as `echo hi`, reaches no policy.
- **A verb's own inner calls are part of its step.** A chained `glob` or `grep` calls the kernel's public `stat` or `read` for a fact a row lacks (`src/vfs/chain.py:101`, `:152`). Those calls are shown to no policy. The outer step names the same rows in `paths`.
- **A bare line and a session's line alike.** A line made through `fs.cli` reaches the public verbs through the kernel itself (ruling 3: a bare line is not guarded). A session that guards its writes sends its line's verbs through a router of its own, which calls the same public verbs inside the same context, so their steps carry the same `via`.

How the kernel knows. A new module, `src/vfs/decisions.py`, holds one context variable and the value it carries.

```python
@dataclass(frozen=True, slots=True)
class CallContext:
    via: Line | None = None                       # set by run_line for the length of the line
    asking: frozenset[object] = frozenset()       # every kernel whose policy is being asked here
    inner: frozenset[object] = frozenset()        # every kernel whose call sites ask nothing here
```

- `decisions.in_line(line)` is a context manager that sets `via`. `run_line` (`src/vfs/shell/host.py:208`) enters `decisions.in_line(Line(line, cwd))` around the whole line.
- `decisions.within(fs)` is a context manager that adds `fs` to `inner`. The call site of a chained `glob` or `grep` enters it around its filter (`src/vfs/base.py:1506`, `:1616`).
- `decisions.asking(fs)` adds `fs` to `asking`, and the judging coroutine enters it around each policy (decision 19).
- Each context manager sets the variable and resets it by its token on the way out, whether the body returns or raises. The context is read once at each call site. A task the kernel starts inherits it, and the synchronous face runs each call in a copy of its caller's context (`src/vfs/sync.py:96-100`), so both faces carry it.
- None of the three is exported from `vfs`. `within` is a way round the policies, and no public method enters it.

The type of `via` is `Line | None` here. A tool's function will make steps of its own once host tools are built, and that spec adds its value to the type.

| Is the line a step? | Verdict |
|---|---|
| Yes, a class for `cli` that policies typed `Step` see before the line starts | Rejected. A policy on a line can only read its text. Three products in the approval study say of their own rules over shell text that they are not a boundary (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/approval-modes.md`, section 3). |
| No, each verb is the step | Chosen. |

Reason: a line is many verb calls, and the gates fire on every verb a command resolves to, so no verdict is passed on the command text. Policies join those gates.

### 7. `@policy` checks the function when it is decorated and returns a `Policy`

`policy` is in `src/vfs/decisions.py`. It is used bare, or with keywords.

```python
@policy
async def contracts_are_frozen(step: DeleteStep | MoveStep) -> Decision: ...

@policy(name="frozen", timeout=30.0)
async def contracts_are_frozen_too(step: Mutation) -> Decision: ...
```

It raises `TypeError`, with words that name the function and the rule, when:

- the function was not defined with `async def` (ruling 62 keeps a policy `async`);
- it does not take exactly one positional argument;
- the argument has no annotation, or `typing.get_type_hints` cannot resolve it;
- the annotation is neither `Step`, nor a subclass of it, nor a union whose every member is one.

It raises `ValueError` when `name` is empty or `timeout` is not a number greater than zero. All of this happens where the function is defined, before any file system exists.

It returns a `Policy`, a frozen dataclass.

| Attribute | What it holds |
|---|---|
| `function` | The function |
| `name` | The function's `__name__`, or the `name` keyword. It is what a refusal names. |
| `timeout` | The seconds one asking may take: `POLICY_TIMEOUT_SECONDS`, which is 10.0, unless the keyword set it. |
| `covers` | A frozenset of the step classes the policy sees: every class of `STEPS` that is a subclass of a member of the annotation. |

`await a_policy(step)` calls the function, so a policy is tested alone. Two `Policy` values are equal when their `function`, `name` and `timeout` are equal; `covers` follows from the function. The return annotation is not checked: what a policy returns is checked each time it is asked (decision 15).

Reason: the Temporal study found a validator of the wrong shape that was accepted for years and never ran, so every update passed it (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/temporal.md`, section A, commit `419ee16`). A guard that silently does nothing is the worst failure a guard has, so the shape is checked at the first moment it can be.

### 8. The type of a policy's argument is the only thing that chooses the steps it sees

A policy is asked about a step when the step's class is in its `covers`. `Step` covers all 25 classes, `Mutation` 15, `DeleteStep | MoveStep` 2, and `Mutation | RunStep` 16.

A registry keeps a table from each step class to the tuple of policies that cover it, in the order they were added. The table is built when the registry changes. A call looks its verb's class up once. When the tuple is empty, the call builds no step, asks no storage for a rights proof, and awaits nothing.

A policy that is not typed for a step is never called for it. No path is part of a policy's scope: a policy that cares about a folder tests `step.touches(...)` in its body.

Reason: the type is already in the source, a type checker reads it, and the choice costs one dictionary lookup. The Cedar study notes that its open-source engine evaluates every policy on every request, and that a policy for one operation should cost nothing on another (`cedar.md`, section E).

### 9. A file system keeps its policies in the order they were added, and a change is seen by the next step

```python
AsyncVirtualFileSystem(..., policies: Iterable[Policy] = ())      # and VirtualFileSystem
fs.add_policy(policy: Policy) -> None
fs.remove_policy(policy: Policy) -> None
fs.policies() -> tuple[Policy, ...]
```

- The constructor takes `policies` after `default_authority` and before `shell_budgets`, keyword-only as every argument is, and keeps them in the order given.
- `add_policy` puts a policy last. Adding a policy that is already there, equal by decision 7, changes nothing.
- `remove_policy` takes one out. Removing a policy that is not there raises `ValueError` with its name, as `list.remove` does.
- `policies()` returns them in order.
- An item that is not a `Policy`, in the constructor or `add_policy`, raises `TypeError`: "a policy is a function marked with @policy".
- Two different policies with one `name` raise `ValueError`, in the constructor or `add_policy`. A refusal names a policy by its name, and two that share it could not be told apart.
- None of the three is a coroutine, and none does I/O. They are plain methods on both faces, as `mounts()` and `capabilities()` are (`src/vfs/sync.py:254-270`); the synchronous face calls the kernel's own, with no hop to the loop. `VirtualFileSystem.wrap(fs)` keeps the registry of the kernel it wraps, since it is the same kernel.
- The names follow `documentation/maintainers/how-we-name.md`: `add` and `remove` for a thing that joins or leaves a collection the file system keeps, and a plural noun for the collection.

The registry is a frozen value, `PolicySet`, in `decisions.py`: the tuple, and the table of decision 8. A change builds a new one under a `threading.Lock` and replaces the kernel's reference in one assignment. A call reads the reference once, at its call site.

So a change made while calls run is seen by every step that reaches its call site after it. A step already being asked finishes with the policies it started with. A line asks each of its steps afresh, so a policy added in the middle of a line judges the line's later steps. Two threads that add at once both land. Each process holds its own registry, and nothing about a policy is stored.

Reason: the guide's surface is the constructor argument and two methods, and the third lists them. A copy on each change keeps the path every call takes free of a lock.

### 10. A policy is asked after the kernel's gate, after the caller's rights are proven for a change, and before any storage is asked to act

There is one call site for each shape of dispatch, and each calls one kernel method, `_admit`. It sits after the last check that can refuse the call with no storage, and before the first call that acts on a storage.

| Shape | Verbs | Where, in `src/vfs/base.py` at `57c61c88` |
|---|---|---|
| One path | `read`, `stat`, `ls`, `tree`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `traverse`, `run` | `_route_single`, after the vids are routed (`:2001-2006`) and the cursor's refusal, which moves above the two dispatch branches so that one call site serves both (`:2007-2010`), before `_dispatch_read` |
| Rows in `observations` | The same verbs, and `search` over rows in hand | `_dispatch_grouped_observations`, after every group has passed the gate and the vids are routed (`:2064-2073`), before the mounts are asked |
| A grant verb | `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `_route_grant`, after `_gate_entry` (`:2119-2121`), before `_dispatch_entry` (`:2124`) |
| A search of mounts | `glob`, `grep`, `search` with roots or with none | `_route_fanout`, after the plan is made (`:2185-2187`), before a call or a probe is built (`:2191`) |
| Pairs | `move`, `copy` | `_route_two_path`, after the loop over pairs and the routing of vids (`:2496-2533`), before the mounts are asked (`:2534`) |
| Entries | `write` | `_route_entry_batch`, after the loop over entries and the routing of vids (`:2632-2656`), before the mounts are asked (`:2658`) |
| Edges | `mkedge`, `rmedge` | `_route_edge_batch`, after the loop over edges (`:2711-2751`), before the mounts are asked (`:2753`) |
| A chained filter | `glob`, `grep` over rows in hand | In `glob` and `grep`, after the rows are checked (`:1503-1505`, `:1613-1615`), before the filter runs |

A call that names no row, such as a `write` of no entries, returns before its call site as it does today, and is no step.

```python
async def _admit(
    self, op: Op, call: Mapping[str, object], *, plan: Sequence[tuple[Mount, Mapping[str, Any]]] = ()
) -> Result | None: ...
```

`plan` is the list of mounts the route is about to call, each with the keyword arguments its storage will be sent. `_admit` returns `None` when the verb may go on, and otherwise the result the verb returns. What it does, in order; the first step that returns ends it.

1. Read the call context once.
2. If this kernel is in `asking` and the caller, resolved by `caller_for`, is not the system authority, return the refusal of decision 19.
3. If this kernel is in `inner`, return `None`.
4. Look the verb's class up in the registry. If no policy is typed for it, return `None`.
5. Resolve the caller. If it is the system authority, return `None` (decision 18).
6. Build the step (decision 5).
7. For a `Mutation`, ask each mount of `plan` for its rights proof, at the same time, with its keyword arguments (decision 11). If any refuses, return the refusals merged by `Result.merge(..., op=op)`, as the verb merges its mounts' answers. No policy is asked.
8. Ask the policies through the judging coroutine (decision 13). If the verdict holds a refusal, return the result of decision 14. Otherwise return `None`, and the verb runs.

So for a change, the order of refusals is: a wrong argument, a wrong path, a busy mount point, an unsupported verb, a reserved path, a read-only map, the caller's rights, and only then a policy. A change the caller may not make is refused in the storage's own words, and no policy is called for it.

**No transaction, connection or lock is held while a policy is asked.** The rights proof is a read that has ended. The verb's own transaction has not begun.

**The verb judges the caller's rights again**, inside its transaction, as it does today. Rights can change between the proof and the work, and the proof is never trusted in place of the gate.

| Step | Proven before its policies |
|---|---|
| `write`, `edit`, `mkdir`, `delete`, `destroy`, `move`, `copy`, `mkedge`, `rmedge`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member` | Everything the verb's rights gate judges: the caller's rights on every path the step names. |
| `restore` | That the caller is named where the posture wants a name (`backend.py:880-886`). The verdict on each deleted row is given when the body reads the row (`:888-916`), which is after its policies. |
| Every read, and `grants` | Nothing. A read's rights are a filter over rows, applied as the storage answers. A policy may be asked about a read whose answer is then `not_found`. |
| `run` | Nothing. No storage that ships answers `run`; the spec that builds host tools states the proof for `exec`. |
| A chained `glob` or `grep` | Nothing. The inner read it may make is judged by the storage as any read is. |

A refusal the body of a verb finds after its gate is found after the policies were asked: a row a rival changed inside the window, and a mapped path of a move that an earlier pair of the same call closed.

| Case | What happens |
|---|---|
| Two calls at once | Each reads the registry once and builds its own step. One policy may be asked by both, interleaved on the loop, so a policy must be safe to run twice at once. No lock of VFS is held by either. |
| Two processes | Each holds its own registry and asks its own policies. Nothing is shared and nothing is stored. |
| A crash between the proof and the asking, or between the asking and the verb | Nothing has been written by the call or by this spec. There is no record to repair. |
| A cancelled call | Decision 15. Nothing has been dispatched. |
| SQLite, Postgres and the in-memory storage | Decision 11. The same gate code runs on all three. |
| A 10,000-entry batch | One step, one proof for each mount, one asking of each policy. Decisions 5 and 11. |
| The synchronous face | Decision 19. The policy runs on the facade's loop. |
| The system authority, and the anonymous caller | Decision 18. The first is shown to no policy, and the second to every one typed for its step. |

A listing spends its hop of the call's budget inside `_dispatch_read`, after its call site, as it does after the gate today.

| Where the policy runs | Verdict |
|---|---|
| Inside the storage, between its rights gate and its work | Rejected. A host function would run inside the verb's transaction. On SQLite that holds the one writer lock for as long as the function takes, and a function may take ten seconds. A lock other callers need is held for a commit and no longer. |
| Before the storage, with no proof of rights | Rejected. A caller with no right to a file could have a policy judge a change that would be refused anyway, and once a policy can ask its caller for an answer, could fill a queue with questions about changes that could never land. |
| Before the storage, and the rights are proven only when a policy denies | Not chosen. It issues no extra statement for a step every policy allows. It calls the policy for a step the caller may not make, which the guide says does not happen. It is choice 1. |
| Before the storage, after one read that runs the verb's own rights gate | Chosen. |

Reason: the guide promises that a change the caller has no right to make is refused before any policy sees it, and the approval study gives the reason that matters most once a policy can ask: people who are asked often approve 93 to 97 percent of what they are shown (`approval-modes.md`, section 6), so a question about a change that could never land costs attention and buys nothing. A read that has ended is the only form of that check that holds no lock while a host's function runs.

### 11. The storage answers one new question, `admits`, with its rights gate and nothing else

```python
@runtime_checkable
class SupportsAdmits(Protocol):
    async def admits(self, op: Op, *, authority: Authority | None = None, **arguments: Any) -> Result: ...
```

- `SupportsAdmits` is in `src/vfs/storage/protocol.py` beside `SupportsHolds`, and is exported from `vfs.storage` as `SupportsHolds` is. It is not exported from `vfs`, since no public signature names it.
- `arguments` are the ones the verb's own storage method takes, as the kernel will send them.
- A successful result with no row means the verb's rights gate would let the call through now. A failed result carries the refusals that gate would give, in the same words, on the same paths, as the storage sees them.
- It writes nothing, reads no body, and takes no lock. It runs in one read session at the isolation a read verb runs at, through `_execute` (`backend.py:1388-1401`), as `holds` does (`:1152-1155`). On Postgres and on a SQLite file it waits on no writer.
- It is not a routed verb, as `holds` is not. It is in no capability set and no mount can mask it.
- `vfs.storage.grants` already has `Rights.admits`, which asks whether a set of rights admits one row. The storage's `admits` asks the same of a whole call, so the word keeps its one meaning.

In `DatabaseStorage` each mutating verb's gate becomes one function that the verb and `admits` both call. Nothing about what a gate judges changes.

| Verb | The gate `admits` runs |
|---|---|
| `write` | `_gate` at the write's rungs, the additive ones under `if_absent`, `append` or a batch whose every file carries `ABSENT` (`backend.py:756-759`), then `targets(paths, "upsert", parents=...)` (`:761-766`) |
| `edit` | `targets(..., "modify")` (`:811-816`) |
| `mkdir` | `targets([path], "create", parents=...)` (`:979-984`) |
| `mkedge`, `rmedge` | The sources as `"modify"`, and for `mkedge` the targets as `"read"` (`:1026-1033`, `:1055-1060`) |
| `delete` | `targets(..., "modify")`, then `subtrees` under `cascade` (`:844-850`) |
| `restore` | `_gate`, then `anonymous` (`:880-886`) |
| `destroy` | `_gate`, then `anonymous` on the stored path unless the path is the trash's head (`:944-951`) |
| `move`, `copy` | The transfer's gate, with `admit_destinations` (`:1462-1471`) |
| `grant`, `revoke`, `set_posture` | `_gate` at the verb's rung, then `grant_refusal` with the verb's principal and level, `subtree` true for `grant` and `revoke` and false for `set_posture` (`rights.py:955-995`, called at `:1020`, `:1049`, `:1136`), as `held` runs it for `holds` (`rights_reads.py:45-55`). The revision bump the verb takes as its first statement (`backend.py:1349`) is not taken. |
| `add_member`, `remove_member` | `_membership_refusal`, which refuses any caller but the system authority (`rights.py:1450-1452`) |

The kernel asks it through one function in `src/vfs/mounts.py` beside `rights_refusal`, `admits_refusal(mount, op, who, arguments) -> Result | None`. It calls the storage's `admits` with the resolved caller, turns a `TransportError` into `backend_unavailable` at `/` as `rights_refusal` does (`src/vfs/mounts.py:386-391`), and puts the mount's path in front of every path of a refusal with `Result.with_mount`. It returns `None` for a success.

A storage that does not have `admits`:

- If its declared capabilities hold no grant verb, it keeps no rights. `admits_refusal` returns `None` and the kernel goes on to the policies.
- If they hold a grant verb, the step is refused `unsupported`, at the mount's path, with the detail "the storage here keeps grants and cannot judge a step before a policy is asked". No policy is asked. This is the rule `rights_refusal` has for `holds` (`src/vfs/mounts.py:393-395`).

The three storages that ship are `DatabaseStorage`: `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage`, which is a `SQLiteStorage` (`src/vfs/storage/backends/memory.py:40`). All three have it. The test double `RecorderStorage` (`tests/support/base_doubles.py:32`) gains it too: it records the call and answers success.

The size of a proof is bounded as the gate is: its reads over the step's paths are chunked by `membership_budget`. For a named caller with cached rights, a one-file `write`'s gate is 4 `SELECT`s, and the gate over 10, 1,000 and 10,000 new paths is still 4 (EXECUTED, `probes/statements.out`).

| Way to prove rights | Verdict |
|---|---|
| `holds(path, level)` at the verb's rung, once for each path | Rejected. It knows no row. A caller who holds `add` and owns the file may edit it, by the owner floor, and `holds` at `contribute` would refuse them. It is also one call for each path. |
| The verb's own gate, as a question | Chosen. It is the same code, so it cannot disagree with the verb except by a change made in between. |

Reason: the only judgement that never refuses a call the verb would allow is the verb's own.

### 12. A `Decision` allows or denies, and nothing else

```python
@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    reason: str | None = None

    @classmethod
    def allow(cls) -> Decision: ...
    @classmethod
    def deny(cls, reason: str) -> Decision: ...
```

- `Decision.allow()` takes nothing.
- `Decision.deny(reason)` takes a reason, a string that is not blank. A reason of another type raises `TypeError`, and a blank one raises `ValueError`. Raised inside a policy, either fails it closed.
- The reason is carried whole. The renderer folds its newlines, as it folds every message's (`src/vfs/results/render.py:218`).
- There is no third value. A policy that needs an answer before it decides awaits the free function `interrupt`, or `require_approval`, and returns a decision once it has the answer (ruling 69). Both are built by the short spec of decision 22 with the job spec; until then a policy allows or denies. When they are built, the question goes to the policy's caller and the caller's answer is taken: vfs serves no approval page and does not establish that a person answered (ruling 34).

`Decision` is exported from `vfs`.

Reason: Cedar's stable decision has two values, and its third outcome lives in a separate interface that has been rewritten once (`cedar.md`, sections B and F). A stop is not something a function can return and then continue from: it is an `await` that either gives the answer or ends the function.

### 13. Every policy typed for the step is asked, one after another in the order added, and the strictest answer wins

The order is the file system's policies in the order they were added. They are asked one after another: one policy has returned before the next is called. The asking is one coroutine, in a module of its own, `src/vfs/judging.py`.

```python
async def judge(step: Step, policies: Sequence[Policy]) -> Verdict: ...

@dataclass(frozen=True, slots=True)
class Refusal:
    policy: str                    # the name of the policy that denied or failed
    reason: str | None = None      # its reason, for a denial
    failed: str | None = None      # how it failed, decision 15

@dataclass(frozen=True, slots=True)
class Verdict:
    refusals: tuple[Refusal, ...] = ()   # in the order asked; empty when every policy allowed
    asked: tuple[str, ...] = ()          # the name of every policy asked, in order
```

Each asking has one of three outcomes: the policy allowed; it denied; or it failed (decision 15), which counts as a denial. After the last policy, if any denied or failed, the step is refused, and the result carries one error for each, in the order asked. Otherwise every policy allowed, and the verb runs.

Every policy is asked in every pass, whatever an earlier one decided. A caller is told every reason at once. The longest a pass can take is the sum of its policies' timeouts.

The short spec that adds asking (decision 22) adds a fourth outcome, a stop, and the fields that carry it, `run=` on `judge` and `stopped` and `unfit` on `Verdict`; the session's short spec adds `of_session`. Each is a field with a default, so neither changes a caller of this one. `judge` takes the policies as a sequence, and not the registry, so that a resume can pass the policies of its own process.

`judging.py` imports `vfs.steps`, `vfs.decisions`, `vfs.deadline` and `vfs.results`, and turns a verdict into the verb's result through one function, `refused(op, step, verdict) -> Result` (decision 14). The kernel calls it.

| How they are asked | Verdict |
|---|---|
| All at once, with `asyncio.gather` | Rejected. The answer would be the same, since deny beats allow in any order. The order of what the policies log and read would differ from run to run. |
| One after another, stopping at the first denial | Rejected. The guide says each step is shown to every policy typed for it, and a caller is better told every reason at once than one at a time. |
| One after another, every one | Chosen. |

Reason: the approval study found that every confusion it recorded came from an order, a priority or a pattern over shell text, and that "the strictest wins" was the one rule no source reported as confusing (`approval-modes.md`, section 3). The order is fixed in words here, before a job that depends on it is ever stored.

### 14. A denial refuses the whole step under one new kind, `vfs.permission_denied.policy`

`ErrorKind` in `src/vfs/result_errors.py` gains one member, `policy_denied`, with the value `vfs.permission_denied.policy`, under the authorization members (`:102-105`). Its row in `KIND_CONTRACTS`:

| Field | Value |
|---|---|
| Phrase | `Refused by a policy` |
| Retry class | `never` |
| Hint | `A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way.` |
| What `path` means | `the one path the refused step names; None when it names several, because the policy judged the step whole` |

`refused(op, step, verdict)` makes one error for each refusal, with `classified(ErrorKind.policy_denied, path, detail=..., data=...)` (`src/vfs/result_errors.py:545-555`).

- **Path.** The step's path when `step.paths` holds exactly one. `None` when it holds several.
- **Detail.** For a denial, the policy's reason, then ` (policy <name>)`. For a failure, the words of decision 15. The message the constructor composes is the phrase, `: `, and the detail.
- **Data.** `{"policy": <name>}`; with `"failed": <how>` for a failure; with `"paths": <how many>` when the step names several. These three are per-kind data records of the new kind, written into the docstring of `ErrorKind` with the others, unprefixed as `version` and `vid` are.
- **The result.** `ops` of the verb, no row, `success` false. Nothing was dispatched to any mount, so a step over three mounts is refused on all three.

For a policy named `contracts_are_frozen` that returned `Decision.deny("Contracts are frozen until Friday.")` for an edit, the renderer prints (the format checked on `57c61c88` with the same detail under `permission_denied`):

```text
ERROR /contracts/acme.md: Refused by a policy: Contracts are frozen until Friday. (policy contracts_are_frozen) — A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way. (retry: never)
```

Inside a line, the verb's refusal becomes a host error as any refusal does. `_HOST_ERROR` in `src/vfs/shell/host.py:113-121` gains the new kind, mapped to `permission_denied`, so the command prints "Permission denied", exits non-zero, the line goes on to its next command, and the line's result keeps the refusal as a warning, with the reason. The line-replay spec adds the kind to its table of refusals a command words itself, `WORDED_REFUSALS`, so that the command prints the policy's reason in place of "Permission denied" (that spec's decision 18, which takes the place of this row once it lands).

A caller that raises on failure gets what `permission_denied` raises, by the family rule (`src/vfs/exceptions.py:89-100`).

| Kind | Verdict |
|---|---|
| `vfs.permission_denied` itself | Rejected. Its hint tells the caller to ask for access. Access is not what is missing, and a grant would not help. |
| A new top-level kind | Rejected. Article 2 of the constitution closes the taxonomy to seven families, and this refusal is of the family "the caller is known and may not". |
| A child of `vfs.interrupt` | Rejected. The job spec keeps that prefix for what a caller answered to a question. |
| `vfs.permission_denied.policy` | Chosen. A reader that does not know it falls back to `permission_denied`, which is true. |

Reason: a caller must be able to tell three things apart without reading prose: no right, a rule of the host, and an answer of "no" to a question. Each has a kind of its own, and the first two share a parent because both mean the caller may not.

### 15. A policy that raises, returns no decision or passes its timeout denies

Each asking is wrapped in `judge`. What the wrapper does with what happens:

| What the policy did | Outcome | `data["failed"]` | What is logged on the logger `vfs.decisions` |
|---|---|---|---|
| Returned a `Decision` in time | That decision | | Nothing |
| Raised an `Exception`, other than the timeout of its own scope | Failed | `"raised"` | One `ERROR` with the traceback |
| Returned anything that is not a `Decision`: `None`, `True`, a string | Failed | `"returned"` | One `WARNING` with the type's name |
| Was still waiting when its timeout passed | Failed | `"timeout"` | One `WARNING` |
| Returned after its timeout, having held the loop without waiting | Failed | `"timeout"` | One `WARNING`, and once for each policy name in the process a second that says it held the event loop |
| Caught the timeout's cancellation and returned | Failed | `"timeout"` | One `WARNING` |
| Was cancelled because its caller was | `CancelledError` goes on to the caller | | Nothing |
| Raised a `BaseException` that is not an `Exception`, such as `KeyboardInterrupt` or `SystemExit` | It goes on to the caller, and nothing is dispatched | | Nothing |

- **The timeout.** `POLICY_TIMEOUT_SECONDS: Final = 10.0`, in `src/vfs/decisions.py`. A policy sets its own with `@policy(timeout=...)`. It is ten seconds because that is the wall every matching stage already runs under (`WALL_TIME_BUDGET`, `src/vfs/deadline.py:36`).
- **How it is kept.** The asking runs under `asyncio.timeout(policy.timeout)`, with a `Deadline.after(policy.timeout)` taken before it. A `TimeoutError` that leaves the scope while `expired()` is true is the timeout; one raised while it is false is the policy's own, and is `"raised"`. After the policy returns, its decision is thrown away when the scope's `expired()` is true or the `Deadline` has passed (EXECUTED, `probes/timeouts.out`: the two cases the scope does not raise for). The clock is read only through `vfs.deadline`, as the lint's `CLOCK_READERS` requires.
- **A cancel is told from a timeout** by where it came from. The caller's cancel leaves the scope as `CancelledError` and is raised on. Nothing has been dispatched, so the storage is whole.
- **A policy that holds the event loop** cannot be stopped. VFS runs on one loop, and a function that does not wait gives nothing else a turn: every call on that kernel waits while it runs. VFS refuses its answer when it comes and says so in the log. The guide tells a host to run such work with `asyncio.to_thread`.

A refusal's detail never holds the exception's text, which could hold a body or a secret. It is one of:

| `failed` | Detail |
|---|---|
| `"raised"` | `the policy <name> failed, so the step was refused` |
| `"returned"` | `the policy <name> returned no decision, so the step was refused` |
| `"timeout"` | `the policy <name> did not decide within <seconds> seconds, so the step was refused` |

`<seconds>` is the policy's timeout as Python's `str` of the float writes it, `10.0`. A log record names the policy and the verb, and never the step's arguments.

Reason: the Cedar probe ran a guard that raised, and the request was allowed. A guard that can be defeated by making it fail is not a guard. Each of the ways a Python function can fail to answer is therefore given the strictest answer, in the one place every asking passes through.

### 16. Moved: a policy asked again at a resume

The rule that a resumed step is a new pass, and that an answer nobody asks for again never runs the step, is built with asking, in `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md`. Nothing in this spec is resumed.

### 17. Moved: a session's own policies

A session handle's policies, asked after the file system's and able only to add, are built with the session handle, in `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md`, which writes the handle's signature to ruling 3 (`write_guard`, and no `strict`).

### 18. No policy is asked about a step of the system authority, and a call that names no person is still judged

When the caller resolves to the system authority, `_admit` returns before it builds a step (decision 10, step 5). No policy is called, no rights proof is asked, and nothing is awaited.

- A call that names no authority runs as the kernel's `default_authority`. When that is the system authority, the call is shown to no policy. The warning the kernel logs for such a default (`src/vfs/authority.py:365-367`) reads "default_authority is the system actor, so every call that names no authority passes every rights check and is shown to no policy", and the kernel's docstring (`src/vfs/base.py:248-249`) says the same.
- A line never runs as the system authority (`src/vfs/shell/host.py:240-242`), so every step of every line is shown to its policies.
- The anonymous caller, and a service acting for itself, are not exempt. Their steps are shown to every policy typed for them, and a policy may deny them.
- **Ruling 7.** A call whose authority holds no subject of kind `user` (the system authority, a service acting for itself, the anonymous caller) is never interrupted: once a policy can ask its caller, a policy that asks about such a call fails the step, and no job is stored. Nothing in this spec can ask, so the rule is built with asking, by the short spec of decision 22, whose words follow the job spec's decision 30.

Reason: the system authority stands for the host's own code, which wrote the policies and can remove them. A nightly load of a million files as the system authority must not stop for a rule it is exempt from, and must not pay for one.

### 19. A policy is `async`, runs on the kernel's loop, and calls its file system only as the system authority

- **Both faces.** A policy is an `async` function whether the host uses `AsyncVirtualFileSystem` or `VirtualFileSystem`. On the synchronous face it runs on the facade's loop thread, where the kernel runs.
- **Why not a plain function.** It would run on the loop and hold up every call for as long as it took. A plain function that called back into the synchronous face would wait on the thread it is running on; the facade refuses that call `invalid` so that it does not hang (`src/vfs/sync.py:746-753`), and a policy that needs a file could never read one.
- **What it may call.** The asynchronous kernel, as the system authority: `await fs.read(path, authority=Authority.system())`. That call is shown to no policy, by decision 18, so a policy cannot ask itself.
- **What is refused.** While a policy of a kernel is being asked, a verb called on that kernel as any other authority is refused `invalid`, with the detail `a policy calls its file system as the system authority; this call named another`, at `_admit`'s step 2. `cli` called there is refused the same way, by a check at the top of `cli`, whatever its authority. The policy receives a failed result, as any caller would. The mark is a set of kernels, so a policy of one kernel that calls a second, whose policy calls the first as a named caller, is refused too.
- **Another kernel is its own business.** A policy of one file system may call a second as any caller. The second asks its own policies.
- **A host that holds only the synchronous face** builds the kernel first, wraps it with `VirtualFileSystem.wrap(kernel)`, and gives its policies the kernel.

| What a policy may call | Verdict |
|---|---|
| Nothing | Rejected. A rule such as "deny while `/freeze` exists" needs one read. |
| Anything, with its inner steps shown to no policy | Rejected. That is a second exemption beside the system authority's, and a way round every other policy. |
| Anything, judged like any call | Rejected. A policy typed `Step` that reads a file as a named caller asks itself about that read, without end, until its timeout. |
| Its own file system, as the system authority only | Chosen. |

Reason: one exemption is easier to reason about than two, and the system authority is the one that already exists.

### 20. Moved: the ready-made policy `policies.review`

It asks its caller before a change under its paths, so it needs `require_approval`, and it is built with asking, in `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md`.

### 21. Moved: a step as JSON, its canonical form and `parameters()`

Only a stored job reads them, so they are built with asking, in the same short spec. Every field of decision 2 has a kind whose JSON form that spec writes.

### 22. This spec is one pull request, and four parts that only other specs use are specs of their own

The draft was three landings. Its third read the job spec's signals and could not be built before them, and it and its first two together served three other specs. This pull request builds what a host can use alone: a policy that allows or denies each step. It is green at its end.

| Part | Where it is built | Built with |
|---|---|---|
| The step classes, `@policy`, `Decision`, the registry, the call sites, `admits`, the kind, failing closed, the system authority's exemption, `via`, `within` | This spec, one pull request | Alone, first |
| Asking: the stop outcome, `Decision.answered`, `Refusal.answered`, the swallowed stop, ruling 7 for a policy, `to_payload`, `from_payload`, `canonical`, `parameters()`, `guarded`, `fs._chosen`, `policies.review`, and decision 16's rule | `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md` | The job spec's third landing, in one pull request |
| A session's own policies | `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md` | The session spec's handle, whichever is built second |
| A step that is no verb, `RewindStep` and `STEP_CLASSES`, `fs._ask`, `fs._proof` and the mark `proving` | `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md` | The rewind spec |

Reason: each part is built with the code that first calls it, so no part lands with nothing to call it and nothing but its own tests to keep it honest. Each added part is a field with a default, a new member or a new class, so none changes what this spec builds.

### 23. Moved: a step class that is no verb's

`RewindStep`, `STEP_CLASSES` and `fs._ask` are in `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md`. `decisions.within` stays here (decision 6), since the chained filter needs it; that spec and the job spec are its other users.

### 24. Moved: the rights proof asked alone

`fs._proof` is in the same short spec as decision 23.

## Cost

Costed against the reference deployment in `AGENTS.md`. Statement counts were run on SQLite (`probes/statements.out`).

**What one verb call pays.**

| Case | Awaits added | Statements added | Objects built |
|---|---|---|---|
| No policy, or none typed for this verb | 0 | 0 | 0; one context read and one dictionary lookup |
| A policy is typed for the verb, and the caller is the system authority | 0 | 0 | 0; the same, and one call of `caller_for` |
| A policy is typed for a read, another caller | One for each policy | 0 | One step |
| A policy is typed for a change, another caller | One for the proof of each mount, one for each policy | The rights gate's reads: 4 for a write by a named caller with cached rights, for each mount the step reaches | One step |

**Per verb call, about 150,000 a day.** About three calls in four are reads. With policies typed `Mutation`, a read adds no statement, no await and no object. That is a counted test.

**Per change made by a caller who is not the system authority.** About one agent call in four changes something: about 37,500 a day, and about 5 a second at the peak hour of about 20 calls a second. With one `Mutation` policy installed, each adds 4 read statements: about 150,000 a day, and about 20 a second at peak. A one-file write by a named caller goes from 15 statements to 19. On Postgres that is four more round trips for each change. No row is written, and no lock is taken.

**Per file write, about 1,050,000 a day.** A million of those are the nightly batch. Run as the system authority it is shown to no policy and adds nothing. Run as a named service, each 10,000-file batch is one step: one proof of 4 statements for each mount, and one asking of each policy. A hundred batches a night add about 400 statements.

**Per index visit, about 11,000,000 a day.** Nothing. An index pass and a rebuild are the storage's own work and make no step.

**Per batch.** One step, whatever its size. The proof's reads are chunked by `membership_budget`, as the gate's are, so no statement grows with the batch: 4 at 10, 1,000 and 10,000 paths.

**Per corpus.** Nothing.

**Per lock.** None is taken and none is held. The proof is a plain read, which waits on no writer on Postgres and on a SQLite file. No transaction is open while a policy is asked.

**What is not bounded by VFS.** A policy's own work. A policy that waits is ended at its timeout. A policy that holds the loop for a second stalls about 20 calls at the peak hour, and nothing in the process can stop it. A step with `n` policies can take the sum of their timeouts.

**Memory.** A registry is one tuple and one table of at most 25 keys. A step for 10,000 entries is two tuples of 10,000 references for the length of the call.

## Left as it is

- **A rights proof before a read's policies.** A policy typed for reads is asked before the storage has filtered the read. Proving a read first would run the read twice.
- **The verdict of a `restore` on each row.** It is given in the body, after the policies.
- **A path as part of a policy's scope.** A scope of paths on `@policy` would let the kernel skip the rights proof for a change outside them. With one policy typed `Mutation`, every change by a caller who is not the system authority pays the 4 statements, wherever it is.
- **A group for the reads, and a step for the line.**
- **`Entry` and `Edge` stay changeable in place.**
- **The management methods** (`add_mount`, `remove_mount`, `update_mount`, `install_extensions`, `locate`, `locate_edge`, `close`) are not verbs and make no step. A mount change is judged by `holds` as today.
- **`run` and `exec`.** `RunStep` and its call site exist. No storage that ships answers `run`. The host-tool spec states how a tool's rights are proven, and adds a `via` for a step a tool's function makes.
- **A policy on a mount.** A policy belongs to a file system. A mount has its permission map.

## Tests

Each is written and seen failing before the code. Counts are of calls to a spied function, of dispatches recorded by `RecorderStorage` (`tests/support/base_doubles.py:32`), or of statements recorded by a `before_cursor_execute` listener on a SQLite file, with statistics statements left out as `tests/support/cursor_contract.py:56-69` leaves them out. Never of time.

`tests/test_steps.py` (new):

- `test_every_op_has_one_step_class`: `set(STEPS)` equals `ALL_OPS`, 25 classes; each class's `verb` is its key; each name is the verb in capitalised words with `Step`.
- `test_mutation_is_the_write_gated_ops`: the verbs of the subclasses of `Mutation` in `STEPS` equal `WRITE_GATED_OPS`, 15; `RunStep` is a subclass of neither group.
- `test_the_table_is_built_from_the_step_classes`: `PARAMS` holds 25 verbs and 152 rows; the SHA-256 of a canonical dump of the table (each verb in order, each row as its nine fields with `choices` sorted, as JSON) equals the value the build takes from the tree before the change and writes into the test; the source of `params.py` holds 0 `ParamSpec(` calls.
- `test_the_scope_of_a_search_keeps_its_parameter_name`: the rows of `glob`, `grep` and `search` each hold one named `paths`, and the three classes each have a field `roots` and none named `paths` but the core attribute.
- `test_a_step_is_frozen`: assigning each of `paths`, `authority`, `via` and one field of each of the 25 classes raises `FrozenInstanceError`; assigning an item of a `RunStep`'s `arguments` raises `TypeError`.
- `test_paths_and_subtree_of_each_verb`: one case for each of the 25 classes and each form a verb takes, asserting `paths` and `subtree` against the two tables of decision 4; a `LsStep` with `after` does not hold `after` in `paths`.
- `test_touches`: a path at, inside, beside (`/contracts2`) and above the one asked; a cascade delete of `/legal` touches `/legal/contracts`; a delete of `/legal` with `cascade=False` does not; an unscoped `grep` touches every path; a string that is no path raises `ValueError`.
- `test_a_ten_thousand_entry_step_copies_no_entry`: `step.entries[i] is entries[i]` for all 10,000, `len(step.paths)` is 10,000, and a spy on `Entry.model_copy` counts 0.
- `test_a_steps_repr_holds_no_body`: the `repr` of a `WriteStep` whose content is a marker string does not hold the marker.

`tests/test_params.py`: every test that exists today passes unchanged, the signature test and the refusal messages among them.

`tests/test_package.py::test_the_policy_names_are_exported`: the 28 names of decision 2, `policy`, `Policy` and `Decision` are in `vfs.__all__`, 31 names.

`tests/test_decisions.py` (new):

- `test_policy_refuses_a_wrong_function`: six cases, each raising `TypeError` with no file system made: not `async`; no argument; two arguments; no annotation; an annotation that is no step; an annotation that cannot be resolved.
- `test_policy_refuses_a_wrong_keyword`: an empty `name`, a `timeout` of zero, a `timeout` that is no number: each `ValueError`.
- `test_the_annotation_sets_what_a_policy_covers`: `Step` covers 25, `Mutation` 15, `DeleteStep | MoveStep` 2, `Mutation | RunStep` 16.
- `test_a_decision_has_two_values`: `allow()` and `deny("r")`; `deny("")` and `deny("  ")` raise `ValueError`; `deny(None)` raises `TypeError`.
- `test_the_registry_keeps_its_order`, `test_adding_a_policy_twice_is_one_policy`, `test_two_policies_with_one_name_are_refused` (constructor and `add_policy`), `test_removing_a_policy_that_is_absent_raises`, `test_an_unmarked_function_is_refused`.
- `test_two_threads_that_add_both_land`: 2 threads, 100 policies each, 200 in the registry.
- `test_the_context_marks_reset_when_their_body_raises`: `in_line`, `within` and `asking` each leave the context as they found it after a body that raises.

`tests/test_judging.py` (new), with no file system:

- `test_every_policy_is_asked_in_the_order_added`: four policies, the second and third deny: the recorded order is 1, 2, 3, 4; the verdict holds two refusals in that order and `asked` holds four names.
- `test_a_policy_that_raises_refuses`: `failed` is `"raised"`; one `ERROR` record on `vfs.decisions`; the refusal does not hold the exception's text.
- `test_a_policy_that_raises_its_own_timeout_error_has_raised`: a policy that raises `TimeoutError` before its scope expires is `"raised"`, not `"timeout"`.
- `test_a_policy_that_returns_no_decision_refuses`: four cases, `None`, `True`, a string and a dictionary, each `"returned"` with one `WARNING`.
- `test_a_policy_past_its_timeout_refuses`: `@policy(timeout=0.01)` that awaits an event nobody sets: `"timeout"`. The outcome is asserted and no time is.
- `test_a_policy_that_holds_the_loop_past_its_timeout_refuses`: the clock that `vfs.deadline` reads is patched to jump while the policy runs: one refusal, two `WARNING` records; a second such asking of the same policy logs one.
- `test_a_policy_that_swallows_its_timeout_refuses`: a policy that catches `BaseException` and returns `Decision.allow()`: `"timeout"`.
- `test_a_cancel_reaches_the_caller`: the task is cancelled while the policy waits: `CancelledError`, and the verdict is never made.
- `test_a_keyboard_interrupt_reaches_the_caller`: a policy that raises `KeyboardInterrupt`: it propagates, and the policies after it are called 0 times.

`tests/base/test_policies.py` (new), on `RecorderStorage` unless a count of statements is named:

- `test_a_read_adds_nothing_under_mutation_policies`: for each of the 8 read verbs, `grants` and `run`, with one `Mutation` policy: the policy is called 0 times, `admits` 0 times, `steps.build` 0 times (a spy); and on a SQLite file a `read` and a `ls` issue the statements they issue with no policy.
- `test_a_policy_that_is_not_typed_for_the_step_is_not_called`: policies typed `DeleteStep`, `MoveStep` and `Mutation`, one `edit`: calls 0, 0 and 1.
- `test_a_step_the_gate_refuses_reaches_no_policy`: eight cases: a wrong argument, a path that does not resolve, a reserved path, a read-only map, a masked verb, a busy mount point, a pair that crosses mounts, a closed kernel. In each the policy is called 0 times and `admits` 0 times.
- `test_a_change_the_caller_may_not_make_reaches_no_policy`: on the in-memory storage with a posture of `none` and a named caller with no grant, for the 14 verbs `write`, `edit`, `mkdir`, `delete`, `destroy`, `move`, `copy`, `mkedge`, `rmedge`, `grant`, `revoke`, `set_posture`, `add_member` and `remove_member`: the refusal is the storage's own kind, the policy is called 0 times, and 0 `INSERT`, `UPDATE` or `DELETE` statements run.
- `test_a_restore_is_proven_at_its_gate_alone`: an unnamed caller under a posture of `none` is `unauthenticated` and the policy is called 0 times; a named caller with no right on the deleted row has the policy called once, and the verb then refuses.
- `test_a_read_is_shown_to_its_policy_before_it_is_filtered`: a policy typed `ReadStep` is called once for a read of a path the caller's rights hide, `admits` 0 times, and the result is `not_found`.
- `test_a_matched_change_adds_the_gates_reads_and_no_more`: on a SQLite file, a one-file `write` by a named caller with cached rights and one allowing `Mutation` policy issues the statements of the same write with no policy plus 4 `SELECT`s, and `admits` alone issues 0 `INSERT`, `UPDATE` or `DELETE`.
- `test_a_ten_thousand_entry_write_is_one_step`: the policy is called once, `admits` once for each of 2 mounts, and on a SQLite file `admits` issues the statements it issues for a 10-entry write. Marked `slow`.
- `test_a_generator_of_entries_is_read_once`: a `write` given a generator of 100 entries under a `Mutation` policy: the step holds 100 entries and the storage receives 100.
- `test_a_storage_that_keeps_grants_and_cannot_judge_refuses`: a double that declares `grant` and has no `admits`: the step is `unsupported` at the mount's path and the policy is called 0 times. A double that declares no grant verb and has no `admits`: the policy is called once.
- `test_a_denial_refuses_the_whole_step`: a `write` over two mounts, denied: 0 dispatches on either; one error of kind `vfs.permission_denied.policy`; `path` is `None`; `data` is `{"policy": "frozen", "paths": 2}`; the message is the phrase, the reason and the name.
- `test_a_failed_policy_refuses_with_its_words`: a policy that raises, over a one-path `edit`: one error at that path, `data` `{"policy": ..., "failed": "raised"}`, the detail of decision 15, 0 dispatches.
- `test_a_cancelled_call_cancels_its_policy`: the call's task is cancelled while the policy waits: `CancelledError`, 0 dispatches.
- `test_the_system_authority_is_shown_to_no_policy`: all 25 verbs as the system authority, with a policy typed `Step` that denies: 0 calls of the policy, 0 of `admits`. The same with `default_authority` the system authority and no `authority` argument; the warning the constructor logs holds "and is shown to no policy".
- `test_the_anonymous_caller_and_a_service_are_shown_to_policies`: the anonymous caller and `Authority.of(Principal("etl", kind="service"))`: 1 call each.
- `test_a_registry_change_is_seen_by_the_next_step`: a policy added between two calls is called 0 and then 1 times; a policy added while another call waits inside a policy is not asked about that call.
- `test_a_policy_reads_its_file_system_as_the_system_authority`: inside a policy, a `read` as the system authority succeeds and asks 0 policies; a `read` as a named caller is `invalid` with the words of decision 19; a `cli` is refused the same way; a `write` to a second kernel as a named caller lands.
- `test_two_kernels_cannot_ask_each_other_as_named_callers`: a policy of A calls B as a named caller, and B's policy calls A as a named caller: the call into A is `invalid` with the words of decision 19.
- `test_a_chained_grep_is_one_step`: a `grep` over rows in hand that must read a body, with a policy typed `Step`: 1 call, of a `GrepStep`, and 0 of a `ReadStep`.

`tests/support/grants_contract.py`, in `GrantsContract`, which mixes into every engine leg:

- `test_admits_agrees_with_each_verb_on_rights`: for each of the 15 verbs of decision 11's table, a caller the verb refuses on rights is refused by `admits` with the verb's kind at the verb's path, and a caller the verb lets through gets a success with no row.
- `test_admits_changes_nothing`: the rows, grants and revisions read before and after 15 calls of `admits` are equal.

`tests/storage/database/test_authorized.py::test_admits_for_a_write_issues_four_reads`: a named caller with cached rights, one file, on SQLite: 4 statements, all `SELECT`.

`tests/shell/test_host.py`:

- `test_each_verb_of_a_line_is_a_step_with_via`: `cat /a; echo x > /b; rm /c` with a recording policy typed `Step`: seven steps, four `StatStep`, one `ReadStep`, one `WriteStep` and one `DeleteStep`, each with `via` equal to `Line(text, "/")`. A policy typed `Mutation` is called twice. A direct call has `via` of `None`.
- `test_a_line_is_shown_to_no_policy_itself`: `echo hi` calls the policy 0 times.
- `test_a_denied_step_fails_as_a_command`: `cat /contracts/a || echo fallback` under a policy that denies reads under `/contracts`: standard output is `fallback`, standard error holds `Permission denied`, the exit status is 0, and the result holds one warning of the new kind.

`tests/test_sync.py`:

- `test_the_policy_methods_have_plain_twins`: `add_policy`, `remove_policy` and `policies` have twins on `VirtualFileSystem` with the same signatures, and the constructor takes `policies`.
- `test_a_policy_runs_on_the_facades_loop`: the thread's name inside the policy is `LOOP_THREAD_NAME`.
- `test_a_policy_that_calls_the_synchronous_face_is_refused_not_hung`: the policy gets an `invalid` result.

`tests/results/test_result_laws.py` round-trips the new kind; `tests/results/test_render.py` pins the line of decision 14 exactly. `tests/test_ops.py`'s surface test still holds, since the three new methods are no coroutines.

## Scope

One pull request. In:

- `src/vfs/steps.py` (new): `Step`, `Mutation`, `Line`, the 25 classes, `STEPS`, `build`, `param`, `ParamKind`, `ParamSpec`, `INT_CEILING` and the choice sets.
- `src/vfs/params.py`: the table built from the classes.
- `src/vfs/decisions.py` (new): `policy`, `Policy`, `Decision`, `PolicySet`, `POLICY_TIMEOUT_SECONDS`, `CallContext`, `in_line`, `within`, `asking`.
- `src/vfs/judging.py` (new): `judge`, `Refusal`, `Verdict`, `refused`.
- `src/vfs/base.py`: the constructor argument, the three methods, `call` from each public verb to its route, the eight call sites, `_admit`, the refusal at the top of `cli`, `within` around the chained filters, and the docstring's six words.
- `src/vfs/mounts.py`: `admits_refusal`.
- `src/vfs/sync.py`: the argument and three plain twins.
- `src/vfs/shell/host.py`: `run_line` enters `in_line`; one row of `_HOST_ERROR`.
- `src/vfs/storage/protocol.py` and `src/vfs/storage/__init__.py`: `SupportsAdmits`.
- `src/vfs/storage/backends/database/backend.py`: `admits`, and each mutating verb's gate as one function.
- `src/vfs/result_errors.py`: the kind, its row and its data records.
- `src/vfs/authority.py`: the warning's words.
- `src/vfs/__init__.py`: 31 names.
- `tests/support/base_doubles.py`: `admits` on `RecorderStorage`.
- `tests/lint/test_code_shape.py`: two rungs and `vfs.judging` on the params rung (decision 2).
- `tests/lint/allowlist.py`: the entries of `src/vfs/base.py` and `backend.py` raised to their new counts, by ruling 74. The kernel grows by its call sites, `_admit` and three short methods, about 150 lines; the asking itself lives in `judging.py`. `steps.py` is expected under the 1,000-line ceiling; if it is over, it takes an entry by the same ruling.
- The tests named above, and the pages under "What the docs must say".

The local gate, for the build: the test files named above, `uv run ruff check`, `uv run ruff format --check` and `uv run ty check` over the files changed, and `uv run pytest tests/lint -q`. The change touches the database backend, so the pull request's CI runs the Postgres legs; `scripts/docs.sh check` runs there as the `Docs site` workflow.

Out:

- Everything under "Left as it is".
- The four parts of decision 22's table that are other specs.
- The job, `interrupt`, `require_approval`, `resume` and `holds_all`, which are the job spec's.
- A line that replays and `WORDED_REFUSALS`, which are the line-replay spec's.
- The rename of `run` to `exec`, which is the `exec` spec's.
- Host tools, which are the host-tool spec's.

## What the docs must say

- A policy is a function the host writes. It is shown each step it is typed for, before the step runs, and allows it or denies it with a reason.
- The type of the argument chooses the steps. `Mutation` is every change, a change of rights included. A policy typed `Mutation` costs nothing on a read.
- A policy can only narrow. For a change, VFS proves the caller may make it first, and a change the caller may not make is refused before any policy is called. A read is filtered by the caller's rights when it is answered.
- Every policy typed for a step is asked, in the order added. One denial refuses the step. The caller reads every reason.
- A policy that raises, returns no decision or passes its timeout denies. The timeout is ten seconds, and `@policy(timeout=...)` changes it.
- The system authority is shown to no policy. A policy reads its file system as the system authority.
- A policy tells who began a call from `step.authority`: `Authority.of` for a call its subject began, `Authority.on_behalf_of` for one an agent began for its subjects, which every call over MCP is.
- No page says that a policy or VFS asks a person. Where a page names asking, it says that a policy will be able to ask its caller for an answer, and that VFS takes the caller's answer.

Pages:

- `documentation/reference/python-api/steps.md`, new: `Step`, `Mutation`, `Line` and the 25 classes, each by its `::: vfs.<Name>` line, as `documentation/reference/python-api/errors.md` does.
- `documentation/reference/python-api/policies.md`, new: `policy`, `Policy` and `Decision`, the same way, with a short example of the outcome above.
- `documentation/reference/python-api/index.md`: two sections, "Steps" and "Policies", each name linked to its page.
- `documentation/navigation.json`: the two pages after `/reference/python-api/sessions`.
- The docstrings of `AsyncVirtualFileSystem` and `VirtualFileSystem`: the `policies` argument and the three methods; of `ErrorKind`: the new kind and its data records; of each step class: one line, as `EditStep`'s in decision 2.
- `documentation/reference/glossary.md` and `glossary.json`: **Policy** gains the types `Policy` and `Decision`, its table's third row reads "Ask its caller | The step stops until the caller answers, as an [interrupt](#interrupt); this part is not yet built", and its last paragraph reads "Allowing and denying are built. Asking the caller is designed and not yet built: [Policies and Steps](planned-api/policies-and-steps.md) has its details." **Step** gains the types `Step`, `Mutation` and one class for each verb, and its last paragraph reads "The step is built for every verb. A rewind as one step is designed and not yet built."
- `documentation/reference/planned-api/policies-and-steps.md`: the banner says that writing a policy, `Decision`, giving a file system its policies, the step classes, when a policy is asked and the refusals are built and documented under the reference's Python API, and that `step.parameters()`, `step.to_payload()`, `RewindStep`, `policies.review`, a session's policies and asking are designed and not yet built. Its sentence "the policy allows the step, denies it, or asks for a person" reads "allows the step, denies it, or asks its caller for an answer".
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` is the job spec's to change; this spec changes nothing in it. Its steps 1 and 2 already describe what is built here (READ, lines 24-55).

## Earlier decisions this reverses

The decision records were retired on 2026-10-30 and are read from git history at `3667fec2^`, under `context/decisions/`. Each is named by its title.

- **"The gate order is the execution policy" (the record numbered 084).** Pin 1, the gates fire on every verb a command resolves to and no verdict is passed on the command text, binds, and decision 6 rests on it. It gains one gate at the end of its order: capability, grammar, permission, the caller's rights, and then the host's policies. Pin 3, a line never runs as the system actor, binds, and decision 18 rests on it. Pin 4, "no `ask` inside vfs", is amended in its second sentence: VFS no longer only allows or classifies, because a host's policy may refuse a step. Pin 9, the classified refusals need no new kind, is amended: one kind is added.
- **"The session law" (063).** Rule 2, rights are re-derived on every call, binds: nothing a policy decided is kept between two calls. Rule 6, the system actor is the one marked exception, binds, and decision 18 is that exception.
- **Roadmap story H3, criterion 1.** Reversed in four points. `VirtualFileSystem(policy=hook)` with one callable, sync or async, becomes `policies=[...]`, a list of `async` functions marked `@policy`. `CallDescription` becomes the step classes. For `cli` the hook was to be given the static parse of the line: it is given nothing for the line, and each verb as a step. The hook's three returns, `allow`, `deny(kind, message)` and `pending(reason)`, become a `Decision` of two values, and a denial names no kind of its own; the stop is the short spec's. One sentence of the criterion is kept: the hook runs after the gate and before storage, and a call the gate would refuse never reaches it, counted.
- **Roadmap story H1, criterion 1.** Its line on pin 1, "the hook judges the static parse, never the command text, and may only deny or suspend, never widen", holds with "each verb the line makes" in place of "the static parse".
- **The draft "a call is interrupted and the host asks" of 2026-11-21.** Its decision 17, a run of a tool reaches the policy as `call.op == "run"`, becomes `RunStep`. Its `strictest` is not built.
- **The approval study's recommendation** of `policy="review"` as a string and of `policies.strictest(...)` is not taken.
- **This spec's own draft of 2026-11-22.** Its three landings become one pull request and three short specs (decision 22). `sweep` and `SweepStep` read `destroy` and `DestroyStep`, as `agents/2026-11-24-a-deleted-row-gives-up-its-path/spec.md` asked. Its `CallContext` had `policies`, an `Asking` value and `proving`; the first and last are the short specs', and `asking` is now a set of kernels. Its `steps.py` wrote the payload and the canonical form; they are the asking spec's.

## Not checked

- No test was written or run, and the suite was not run.
- Postgres. No server was run. The statement counts are SQLite's. What to run once `admits` is built: on the Postgres leg, with the `before_cursor_execute` listener, one `write` of one file by a named caller whose rights are cached, with and without one allowing `Mutation` policy; the difference is expected to be 4. Then the same proof while a second session holds an open write transaction on the same row, to show the proof returns.
- The proof's count for the other 14 mutating verbs; only the write's gate was run alone.
- That each gate in `backend.py` comes apart from its verb as cleanly as it reads. The gates of `delete`, `restore`, `destroy`, `move` and `copy` are already inner functions; those of `write`, `edit`, `mkdir`, `mkedge` and `rmedge` are the first lines of a closure.
- That every public verb's route can take `call` and store its lists back as decision 5 says. Read for the eight routes; not built.
- The line count `steps.py` will reach.
- Whether any test outside `tests/test_params.py` reads the order of `PARAMS`.
- The docs export's handling of 25 `:::` lines on one page.
- That the `Rights.admits` of `vfs.storage.grants` and the storage's `admits` read as one meaning to a reader of the code.

## Choices to confirm

1. **Are a caller's rights proven before a policy is called, or only when a policy denies?** Taken: before, by decision 10. It costs 4 read statements for each change a policy is typed for, about 150,000 a day at the reference deployment. The other answer costs nothing for a step every policy allows and calls the policy for a step the caller may not make. It is reversible: the proof is one step of `_admit`.
2. **Is a read proven before its policies?** Taken: no. A policy typed for reads may be asked about a read that the caller's rights then hide. Proving it first runs every such read twice.
3. **Is the line itself shown to policies?** Taken: no, by decision 6.
4. **The timeout of a policy.** Taken: 10 seconds, changed for one policy by `@policy(timeout=...)`. A policy that calls a model may need more.
5. **One kind for a denial and for a policy that failed, or two?** Taken: one, `vfs.permission_denied.policy`, with `data["failed"]` telling them apart. Both tell a caller the same thing to do.
6. **May a policy call its file system as a caller other than the system authority?** Taken: no, by decision 19.
7. **Are `Entry` and `Edge` frozen?** Taken: not by this spec; it needs a spec of its own, which changes the validators of `Entry`.
8. **Does every policy see a step that an earlier one denied?** Taken: yes, and the caller reads every reason. Stopping at the first denial would save the later calls.
9. **Are a caller's rights proven again before the policies of a resume?** Re-read on 2026-12-06: it is a question of the resume, which is the job spec's, and moves with asking to the short spec of decision 22, where the job spec's choice 15 takes the same side, no. The write-up of 2026-12-05 found that it needs no ruling.
10. **Does a command a policy denied print the policy's reason, or "Permission denied"?** Re-read on 2026-12-06: no longer a choice of this spec. The line-replay spec's decision 18 adds the kind to `WORDED_REFUSALS` and prints the reason; until it lands the command prints "Permission denied" by the row of decision 14, and the line's result keeps the reason as a warning either way.
11. **What a step's path fields hold.** Taken: the canonical `Path` each argument resolves to, so `step.path == "/contracts/a.md"` holds for `/contracts//a.md`. The other answer, the string as given, is cheaper by a few resolutions a step and would let a policy that compares strings miss a call. Additive in neither direction; taken because a policy must be able to trust what it reads.
12. **`Policy` equality.** Taken: equal `function`, `name` and `timeout`. The draft had equality by the function alone, which would make two wrappers of one function with different names one policy and refuse the second's name. Either is reversible before 0.1.0.
13. **Where the build-time checks of the step classes stop.** Taken: `steps.build` runs no check the gate ran, and relies on the gate. The other answer, checking again, costs a second walk of a 10,000-entry batch for nothing.

## One line

A host's `async` function is shown each verb call it is typed for, as a typed and frozen step, after the kernel's gate and, for a change, after the caller's rights are proven by one read, and before anything is changed; a denial or a broken function refuses the call whole under `vfs.permission_denied.policy`, the system authority is shown to no policy, and asking the caller, a session's policies and a rewind's step are three short specs built with the code that calls them.
