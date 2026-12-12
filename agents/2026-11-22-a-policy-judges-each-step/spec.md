# A policy allows or denies each step before it runs

A draft, first written on 2026-11-22, rewritten on 2026-12-06 to the rulings of 2026-12-05 and 2026-12-06, cut into three specs after its second review (`reviews/2026-12-06-spec-review-2.md`, verdict "Not yet"), and updated on 2026-12-10 against `dev` at `4cfbc4a` (branch `specs/policy-part-1-and-mcp-serving`). It is not re-reviewed yet, and nothing in it is built. It settles choice 19 (decision 9: mount-narrowed plans, verified in [probes/output.md](probes/output.md) section 1 and [research/prior-art.md](research/prior-art.md) section 2) and trues up every type, count, line citation, and test against `dev` at `4cfbc4a` — where `exec`, `request_key`, stored keyed-call replay (PR #118), `chmod` (with `write.executable`), `Outcome`/`Rows`/`Run`/`Grants`/`Graph`/`Ranking` (replacing `Result`/`Observation`/`ExecResult`), batch `paths=` (replacing `observations=`), and the removal of `MODULE_LINE_BASELINE` (PR #128) are all merged.

The policy design lands in three pull requests, built in this order, followed by the keyed-resend ordering spec:

1. [The judgement spec](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md) (Milestone 3A.1, updated 2026-12-10): each of the 16 mutating verbs' rights judgements as one function, `SupportsAdmits`, and `admits(...) -> Outcome`. It changes no verb answer.
2. [The step-class spec](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) (Milestone 3A.2, updated 2026-12-10): `src/vfs/steps.py`, the 26 frozen step classes (`targets` on the 8 batched verbs, `roots` on the 3 scope verbs), and `PARAMS` (169 rows) built from them. It changes no runtime behaviour.
3. This spec (Milestone 3A.3): `@policy`, `Decision`, `judge`, `_admit`, mount-narrowed admission, the 7 call sites, public exports, and API docs, built after both 3A.1 and 3A.2.
4. [The keyed-resend ordering spec](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md) (Milestone 3A.4, updated 2026-12-10): checking stored replays per mount before `_admit`'s rights proofs and policies, built right after 3A.3.

Every `path:line` citation below was checked against `dev` at `4cfbc4a`. It serves roadmap story H3, criterion 1, under gate b ("Human in the loop", `context/standards/roadmap.md:77`, `:336`), and is the first of the jobs chain mapped in `agents/2026-11-22-the-specs-for-jobs-and-sessions/overview.md`. Fresh probes on `dev@4cfbc4a` live in [probes/output.md](probes/output.md) and prior art in [research/prior-art.md](research/prior-art.md).

## The outcome wanted

A host hands VFS functions of its own, and VFS shows each one every verb call it is typed for, before the call changes or reads anything. A function allows the call or denies it with a reason. A denial refuses the call whole, and the caller reads the reason and the function's name. A function that breaks refuses the call too, in every way it can break. A file system with no such function, or with none typed for the verb being called, pays nothing for that verb. A call refused for any other reason answers as it would with no policy installed.

```python
from vfs import AsyncVirtualFileSystem, Decision, DeleteStep, MoveStep, policy

@policy
async def contracts_are_frozen(step: DeleteStep | MoveStep) -> Decision:
    if step.touches("/contracts"):
        return Decision.deny("Contracts are frozen until Friday.")
    return Decision.allow()

fs = AsyncVirtualFileSystem(storage=..., policies=[contracts_are_frozen])
answer = await fs.delete("/contracts/acme.md", authority=scout)
# answer.success is False; one error of kind vfs.permission_denied.policy naming the policy and its reason
```

How it is seen: the refusal's kind, its words, and the counts of policy calls, rights proofs, and dispatches in the tests below.

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| [The judgement spec](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md) (3A.1) | specified and updated 2026-12-10 against `4cfbc4a`; built before this | `SupportsAdmits` and `ADMITS` exported from `vfs.storage`; `admits(op, *, authority=None, **arguments) -> Outcome` returning the verb's exact refusals up to the rights boundary in order (its decisions 1 and 6), with the sole documented exception of intra-batch chained `move`/`copy` pairs (`admit_created`, `admit`); `RecorderStorage.admits` (its decision 8); proof statement costs (its Cost). |
| [The step-class spec](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) (3A.2) | specified and updated 2026-12-10 against `4cfbc4a`; built before this | `src/vfs/steps.py`: `Step`, `Mutation` (the 16 classes of `WRITE_GATED_OPS`, `ChmodStep` included), all 26 frozen `kw_only=True, repr=False` step classes, `STEPS`, `param`, `rows_of` skipping non-`_ROW_META` fields, `targets` on the 8 batched verbs and `roots` on the 3 scope verbs keeping `Step.paths` free, `AUTHORITY_ROW` and `REQUEST_KEY_ROW`, no `request_key` field on any step class (its decisions 1–8), and the `("vfs.steps",)` rung. |
| The op vocabulary, `src/vfs/ops.py` | built on `dev` at `4cfbc4a` | 26 ops in `Op` (`:38-65`) and `ALL_OPS` (`:129`), 11 in `MUTATING_OPS` (`:69-71`, including `chmod`), 16 in `WRITE_GATED_OPS` (`:113`), 11 in `KEYED_OPS` (`:116-118`), `EXEC_OPS == {"exec"}` (`:104`). |
| Answer envelopes, `src/vfs/results/` | built on `dev` at `4cfbc4a` | `Outcome`, `Rows`, `Grants`, `Graph`, `Ranking`, `Run`, `ANSWERS`, `refused(op, *errors, answer=...)` (`results/__init__.py:81-190`), `Outcome.merge` (`envelope.py:236-243`), `run_of` and `exit_status` (`execution.py:222-267`, mapping unknown/permission children to `NOT_RUN = 126`). |
| `exec` and `request_key` + PR #118 stored replay | built on `dev` at `4cfbc4a` | `exec` checking `cwd` before `_route_single` (`base.py:1985-1990`); `replay_refusal` after `routed_vids` in every keyed route (`base.py:2187-2190`, `:2248-2249`, `:2284-2287`, `:2679-2680`, `:2812-2813`, `:2903-2904`); `DatabaseStorage` replay store (`storage/backends/database/replays.py`). |
| `SupportsHolds` and `rights_refusal` | built on `dev` at `4cfbc4a` | The pattern for a storage that keeps grants and cannot answer (`src/vfs/mounts.py:381-401`). |
| The cancellation rule, `documentation/maintainers/cancellation.md` | built on `dev` at `4cfbc4a` | A call cancelled while a policy is asked has reached no storage. |
| The synchronous face, `src/vfs/sync.py` | built on `dev` at `4cfbc4a` | One loop on one thread; calls run in a copy of the caller's context (`:101-106`); a verb called from the loop thread is refused `invalid` (`:875-876`, `:884-885`, `:893-894`). |
| The shell, `src/vfs/shell/host.py`, `invocation.py` | built on `dev` at `4cfbc4a` | Each command a line runs calls public verbs as the line's authority (`host.py:586-643`); `host_error_code` maps by dotted prefix family (`invocation.py:56-66`, `:340-352`). |
| The docs export, `scripts/docs_export.py` | built on `dev` at `4cfbc4a` | Exports `vfs.__all__` via `griffe`, verifying every exported name has one `:::` block and every annotation type is exported (`:114-131`, `:521-559`). |

**The rulings this spec is written to** (`agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`):

| Ruling | What it does here |
|---|---|
| 3: only a session is guarded, by `write_guard`; `strict=` is gone; a bare `fs.cli` line is not guarded | A line made through `fs.cli` reaches the public verbs through the plain kernel, and each verb it makes is a step (decision 4). `strict` is named nowhere. A session's own policies are a short spec (decision 17). |
| 7: a call whose authority names no person is never interrupted | No policy can ask anything in this spec. Decision 15 states what the rule means for a policy; the asking spec builds it (decision 17). |
| 34: vfs is a kernel and not a central authority; a step that needs approval asks its caller | The words of this spec and of the pages it changes say that a policy allows or denies, and that a policy that needs an answer will ask its caller (decision 11 and "What the docs must say"). |
| 35: `Authority.of` means the subjects began the action; `Authority.on_behalf_of` means an agent or something else began it | A policy reads which from `step.authority` (decision 2). |
| 47 to 52: the verb that runs a thing is `exec` | `ExecStep`, for the verb `exec` (decision 2). Host tools are out of scope. |
| 62 and 69: a policy stays an `async` function and awaits the free function `interrupt` | Decision 5 refuses a policy that is not `async`. `interrupt` is not built here (decision 17). |

**What later specs take from this one, and where it is:**

| Spec | What it takes | Where |
|---|---|---|
| [The keyed-resend ordering spec](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md) (3A.4) | `_admit`, `_PlanSlot`, `_Admitted[A]`, per-mount narrowing and slot reassembly | Here, decisions 8 and 9 |
| The job spec (`agents/2026-11-22-a-job-is-interrupted-and-resumed/spec.md`) and Milestone 3 Part 2 | The 26 step classes, `judge` and `Verdict`, `Decision`, `ErrorKind.policy_denied`, `decisions.within`, the system authority's exemption | 3A.2; here, decisions 4, 11–13, and 15 |
| The asking spec (`agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md`) | Base `judge` / `Verdict` / `Decision` / `Step` onto which stop outcomes, `to_payload`, `from_payload`, `canonical`, `parameters()`, `fs._chosen`, and `policies.review` add | Here, decisions 2, 11, 12, and 17 |
| The line-replay spec (`agents/2026-11-22-an-interrupted-line-replays-its-replies/spec.md`) | `Line`, `decisions.in_line`, `via`, `ErrorKind.policy_denied` | Here, decisions 4 and 13 |
| The session policies short spec (`agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md`) | `PolicySet`, `judge`, `_admit` | Here, decisions 7, 8, and 12 |
| The rewind short spec (`agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md`) | `Step`, `Mutation`, `STEPS`, `_admit`, `decisions.within` | 3A.2; here, decisions 4 and 8 |
| MCP serving (Milestone 5) | `ErrorKind.policy_denied` (family `vfs.permission_denied`, `retry_class: never`, `data["policy"]`), `Authority.on_behalf_of` visibility on `step.authority` | Here, decisions 2 and 13 |

## Terms

- **Verb.** One of the 26 operations in `Op` (`src/vfs/ops.py:38-65`), such as `edit` or `chmod`.
- **Step.** One verb call about to run, with the arguments the kernel has checked, as a typed frozen value.
- **Step class.** The Python class of the steps of one verb, such as `EditStep` or `ChmodStep`, written by 3A.2.
- **Group.** A base class that several step classes share. `Mutation` is the one group: the 16 verbs of `WRITE_GATED_OPS`.
- **Policy.** An `async` function the host writes and marks with `@policy`. It takes a step and returns a decision.
- **Decision.** What a policy returns: allow, or deny with a reason.
- **Registry.** The ordered collection of policies a file system holds (`PolicySet`).
- **Call site.** One of the 7 places in `src/vfs/base.py` where `_admit` runs before storage dispatch.
- **Gate.** The checks the kernel makes with no storage: `_gate_params` (`src/vfs/base.py:2996-3015`), path resolution, `_busy_guard` (`:3077-3088`), `_gate_entry` (`:3017-3064`), `routed_vids`, and `replay_refusal`.
- **Rights proof.** One call of a storage's `admits`, running the verb's rights judgement and nothing after it (3A.1).
- **Plan.** The ordered sequence of `(Mount, arguments)` slots a route is about to dispatch and merge.
- **Fail closed.** A guard that breaks refuses. Fail open is the opposite.
- **The system authority.** `Authority.system()`, the caller standing for the host's own code (`src/vfs/authority.py:234-237`).
- **Line.** One call of `cli`: a line of bash whose every file access is a call of a public verb.
- **Judging coroutine.** `judge`, the one coroutine that asks every policy typed for a step and reports what they decided (decision 12).
- **Statement.** A SQL statement other than `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`, and the statistics statements a storage runs on its own (`ANALYZE`, reads of `sqlite_stat`).

## What the code does today

| Fact | How it is known |
|---|---|
| No `@policy`, no `Decision`, and no `policies=` argument exist in `src/`. | READ, `src/vfs/__init__.py:69-151`, `src/vfs/base.py:305-325`. |
| Every public verb calls `_gate_params` first; a wrong argument or an anonymous keyed caller is refused `invalid` before anything else (`src/vfs/base.py:2996-3015`). | READ. |
| All 26 verbs route through exactly 7 helpers in `src/vfs/base.py`: `_route_single` (`:2135`), `_dispatch_grouped_paths` (`:2200`), `_route_grant` (`:2266`), `_route_fanout` (`:2292`), `_route_two_path` (`:2616`), `_route_entry_batch` (`:2749`), and `_route_edge_batch` (`:2832`). `glob`, `grep`, and `search` take `paths=` roots only and never call public router verbs from `src/vfs/chain.py`. | EXECUTED, [probes/output.md](probes/output.md) section 1; READ, `src/vfs/chain.py:1-48`. |
| A batch call over several mounts dispatches to each mount in `groups.values()` order (first-seen mount insertion order) and merges answers by `answer.merge(results, op=op)` (`base.py:2250-2264`, `:2681-2694`, `:2815-2830`, `:2908-2912`). A `write` over two mounts refused on one by the caller's rights lands its entries on the other and answers both. | READ; EXECUTED, [probes/output.md](probes/output.md) section 1. |
| Every verb returns `Outcome` or a typed subclass listed in `ANSWERS` (`src/vfs/results/__init__.py:81-113`); `exec` lifts its answer via `run_of` (`src/vfs/base.py:1990`, `src/vfs/results/execution.py:242-267`), mapping any child of `permission_denied` to exit status `NOT_RUN = 126`. | READ. |
| On SQLite a mutating verb holds the database's one writer lock from its first read to its commit (`src/vfs/storage/backends/database/backend.py:1530-1545`). | READ. |
| A one-file `write` by a named caller with cached rights issues 15 statements; its rights judgement alone in an unfenced read session issues 4 `SELECT`s at 1 to 10,000 paths. | EXECUTED, `probes/statements.out` and 3A.1 `probes/output.md` section 1. |
| A read's rights are a filter over rows, applied as the storage answers (`backend.py:1365-1413`); a row the caller may not see is `not_found`. | READ. |
| `cli` is not an op (`src/vfs/ops.py:15-19`). Each request of a line calls a public verb with the line's authority (`src/vfs/shell/host.py:586-643`); a line never runs as the system actor (`:250-252`). `host_error_code` maps a refusal to a wire code by walking dotted prefixes (`src/vfs/shell/invocation.py:56-66`, `:340-352`), so any child of `vfs.permission_denied` already maps to `("permission_denied", "Permission denied")`. | READ. |
| The line `cat /a; echo x > /b; rm /c` makes seven calls of public verbs: `stat`, `read`, `stat`, `stat`, `write`, `stat`, `delete`. `echo hi` makes none. `cat /missing \|\| echo fallback` makes `stat` and `read`, exits 0, and keeps one warning. | EXECUTED, `probes/line_calls.out`. |
| A batch argument is materialized once (`_as_list`, `src/vfs/base.py:2123-2133`), so a generator is consumed once. | READ. |
| `Entry` and `Edge` accept attribute assignment after construction; `EditOperation`, `TwoPathOperation`, and `ByteRange` refuse it. The kernel hands the storage its own copies (`entry.without_mount`, `base.py:2803`; new `Edge`, `:2882`). | EXECUTED, `probes/table.out`; READ. |
| `add_member` and `remove_member` refuse every caller but the system authority (`rights.py:1448-1455`). | READ. |
| Under `asyncio.timeout`, a coroutine waiting past its limit raises `TimeoutError`; one holding the loop past its limit returns normally with `expired() is False`; one swallowing cancellation returns normally with `expired() is True`; a caller cancel reaches the caller as `CancelledError`. | EXECUTED, `probes/timeouts.out`. |
| `tests/lint/test_code_shape.py:41` bans `Result(` and `Observation`; `:46` (`LOOSE_ANSWER`) bans `Rows[Any]` and `cast` to answer types; `:104-106` (`CLOCK_READERS`) restricts monotonic clock reads to `vfs.deadline` and the renderers; `tests/lint/allowlist.py` has no `MODULE_LINE_BASELINE` table. | READ. |
| All 14 domain types referenced in step annotations are already exported in `vfs.__all__` (81 names today), and `reference/python-api/results.md` already holds 27 `:::` blocks. Unmodified `scripts/docs_export.py` prints raw `param(...)`, `_targets()`, and `field(init=False)` calls verbatim in exported dataclass signatures and member values. | EXECUTED, [probes/output.md](probes/output.md) section 3. |

## The problem

A host has no way to put a rule of its own in front of a verb. Access rules say who may do what. They cannot say "no delete under `/contracts` this week", or "an agent may not touch `/finance`".

Three things stood in the way. The first two are 3A.1's and 3A.2's: proving a change's rights without making it (`SupportsAdmits.admits`), and describing each verb's arguments as typed step classes (`src/vfs/steps.py`). The third is this spec's: **a host's guard can break.** Prior art across AWS Cedar, OPA Gatekeeper, Claude Code hooks, and OpenAI Agents SDK shows that fail-open error handling, unchecked exit codes, and concurrent execution alongside tool side effects turn broken guards into silent security bypasses ([research/prior-art.md](research/prior-art.md), section 1).

One scale constraint binds where policies run. On SQLite a host function run inside a verb's transaction holds the database's single writer lock for its entire duration; at the reference deployment's peak of about 20 calls a second, a one-second policy would stall about 20 callers. A policy therefore runs before any storage is asked to act, after a lock-free rights proof that has already ended.

## Decisions

### 1. A step, a policy, and a decision are values about one call, and add no primitive

Article 1 of the constitution allows five first-class things, each with a path. A step has no path: it is a value the kernel builds about one call and drops when the call ends, as an `Authority` is. A policy is host code held in process memory, not stored. A decision is a return value. This spec stores nothing: it adds no table, no column, and no record on any engine.

The other articles, as touched. Article 2: a policy refusal is an answer of the verb's own `Outcome` subclass carrying one error per refusing policy under a child kind of `vfs.permission_denied` (decision 13). Article 4: the kernel asks any storage that keeps grants for `SupportsAdmits` and refuses out loud (`unsupported`) where it is missing (decision 10). Article 5: nothing here writes, and a call cancelled while a policy runs has dispatched nothing.

Reason: the overview rules that sessions, turns, and jobs are records rather than primitives, and the objects here are transient per-call values.

### 2. Every step carries `verb`, `paths`, `subtree`, `authority`, `via`, and `touches`

3A.2 writes the 26 step classes and their row-carrying fields (`param(...)`). This spec adds to `Step` alone what a policy reads beside them. Because every class is `kw_only=True` and `rows_of` ignores fields without `_ROW_META` (3A.2 decisions 3 and 8), no subclass body changes and `PARAMS` stays identical row for row.

| Attribute | Type | What it holds |
|---|---|---|
| `verb` | `Op` | The verb's name, set as `ClassVar[Op]` on each subclass by 3A.2. |
| `paths` | `tuple[Path, ...]` | Every path the step acts on, canonicalized, in caller order, with nothing removed. `field(init=False)`, set in `Step.__post_init__`. |
| `subtree` | `bool` | Whether the step acts on everything beneath its paths. `field(init=False)`, set in `Step.__post_init__`. |
| `authority` | `Authority` | The resolved caller (`caller_for`, `src/vfs/authority.py:341-358`). Never `None`. Keyword-only field. |
| `via` | `Line \| None` | The shell line that made the step, or `None` for a direct call (decision 4). Keyword-only field, default `None`. |
| `touches(path)` | `bool` | Whether the step reaches `path`. |

| Verbs | `paths` |
|---|---|
| `read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse` | `(path,)` in single form, or `targets` in batch form (in caller order) |
| `tree`, `destroy`, `mkdir`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `(path,)` |
| `write` | `(path,)` in single form, or `tuple(e.path for e in entries)` in batch form (canonicalized, in caller order) |
| `move`, `copy` | `(src, dest)` in single form, or `tuple(p for pair in pairs for p in (Path(pair.src), Path(pair.dest)))` in batch form (canonicalized, in caller order) |
| `mkedge`, `rmedge` | `(source, target)` in single form, or `tuple(p for edge in edges for p in (edge.source, edge.target))` in batch form (canonicalized, in caller order) |
| `glob`, `grep`, `search` | `roots` when given (canonicalized, in caller order); `(Path("/"),)` when `roots is None`, because the call reaches every mount |

Two path fields are excluded from `paths`: `after` (a listing cursor saying where a page resumes) and `exec`'s `cwd` (the working directory for relative words, not the target executed). A policy that cares reads `step.cwd` or `step.after`.

| `subtree` is `True` | `subtree` is `False` |
|---|---|
| `delete` with `cascade=True` (its default); `restore`; `destroy`; `move`; `copy`; `grant`, `revoke`, `set_posture`; `ls`, `tree`; `glob`, `grep`, `search` | `read`, `stat`, `write`, `chmod`, `edit`, `mkdir`, `mkedge`, `rmedge`, `traverse`, `exec`, `grants`, `add_member`, `remove_member`; `delete` with `cascade=False` |

`touches(path: str | Path) -> bool` is true in two cases:

1. A path in `self.paths` equals `target` or lies beneath `target` (on whole segments: `/contracts2` is not beneath `/contracts`).
2. `self.subtree` is `True`, and `target` lies beneath a path in `self.paths`.

`path` is checked by `resolve_path`; a string that is not a valid absolute path raises `ValueError`, which fails the calling policy closed (decision 14). `touches("/")` is `True` for every step.

A graph walk (`TraverseStep`) follows edges inside its mount to targets unknown before dispatch, so `paths` holds its starting paths only; a policy guarding reads by path handles `TraverseStep` by type. A `destroy` names a trash-view path (`/.vfs/trash/...`), not beneath the original folder; a policy guarding a folder handles `DestroyStep` by type.

**`ExecStep`.** Gains the property `tool -> str`, returning the last segment of `self.path` (`self.path.name`). Its `stdin` is held by reference and never shown in `repr`; `None` and `b""` stay distinct. A policy refusal of `exec` returns `Outcome(ops=("exec",), ...)` through `_route_single`, which `exec` lifts through `run_of` (`src/vfs/base.py:1990`, `src/vfs/results/execution.py:242-267`) to a `Run` with `exit_code == 126`.

**Who began the call (ruling 35).** A policy reads `step.authority`: `Authority.of(p)` has `p` as both sole subject and actor; `Authority.on_behalf_of(subjects, actor=a)` names the agent or service acting for those subjects (including every MCP call). No new attribute is added (`src/vfs/authority.py:206-232`).

**`repr`.** `Step.__repr__` returns `f"{type(self).__name__}({first}, {n} {'path' if n == 1 else 'paths'}, {self.authority.actor.kind})"`, e.g. `EditStep(/contracts/acme.md, 1 path, user)`. No file content, `data`, `stdin`, or `env` ever appears in `repr`.

**Exports.** `Step`, `Mutation`, `Line`, and all 26 step classes (29 names), plus `policy`, `Policy`, and `Decision` (3 names) — **32 names** in all — are exported from `vfs` (`src/vfs/__init__.py`) and documented on their reference pages ("What the docs must say").

Reason for `subtree` as a public attribute: `reaches_beneath` (`src/vfs/permissions.py:281-290`) already tracks this concept for permission maps; `Step.subtree` is deliberately wider (`restore`, `destroy`, listings, and scoped searches reach beneath their paths) so a guard that sees too much errs on the safe side.

### 3. A step is built after the kernel's gate, only when a policy will see it, and cannot be rebound

- **When.** Inside `_admit` (decision 8), after every gate check and (for a `Mutation`) after rights proofs have passed or narrowed the plan, and only when at least one policy covers the verb's step class, the kernel is not in `consulting` or `inner`, and the caller is not the system authority.
- **From what.** Each public verb gathers its arguments (`authority` included) in one dict `call`, passes `**call` to `_gate_params`, and hands `call` to its route. A caller-supplied batch iterable materialized once by `_as_list` is stored back in `call` before `_admit` so a generator is never consumed twice: `entries` in `_route_entry_batch`, `paths` in `_dispatch_grouped_paths` (if given as a non-sequence iterable — already a `Sequence[str]` in `_gate_params`), `edits` in `edit`, `moves`/`copies` as the coerced `TwoPathOperation` list in `_route_pairs`, and `edges` in `_route_edge_batch`. **Only the caller's own batch arguments are stored back.** Synthetic single-item lists (`[entry]` for single `write`, `[EditOperation(...)]` for `edit(old=, new=)`, `[TwoPathOperation(...)]` for single `move`/`copy`, single `mkedge`/`rmedge`) are NOT stored back, so the step preserves the form the caller used.
- **How.** `steps.build(op, call, *, authority, via) -> Step` looks up `STEPS[op]`, drops `authority` and `request_key`, maps each row-carrying field by the conversion table below (mapping parameter row `"paths"` to `targets` on the 8 batched verbs and `roots` on the 3 scope verbs), and constructs the frozen step (whose `__post_init__` computes `paths` and `subtree`). It re-runs no gate validation.
- **Immutability.** Every step class is `frozen=True`. `EditOperation`, `TwoPathOperation`, and `ByteRange` are immutable; `arguments`, `env`, and `if_vids` are wrapped in `types.MappingProxyType`. `Entry` and `Edge` remain mutable Pydantic models (freezing `Entry` breaks its validators and is a separate change); modifying one inside a policy affects only the caller's object and never what the storage receives, because the kernel constructs storage copies (`entry.without_mount`, `base.py:2803`; new `Edge`, `:2882`) before `_admit`.
- **No body is copied.** `WriteStep.entries` holds references to the caller's `Entry` objects and `ExecStep.stdin` holds the caller's `bytes` by reference.

| Row `ParamKind` | Value placed in the step field by `steps.build` |
|---|---|
| `path` | Canonical `Path` from `resolve_path` (`src/vfs/paths.py:400-435`); `exec.cwd` as already resolved before `_route_single` |
| `str`, `int`, `bool`, `bytes` | Value as given (`bytes` by reference) |
| `dict`, `str_map`, `vids` | `types.MappingProxyType` over the mapping (`None` stays `None`) |
| `vid` | Value as given |
| `str_seq` | `tuple[str, ...]`; on the 3 scope `roots` fields (`glob`, `grep`, `search`), `tuple[Path, ...]` with each root canonicalized via `resolve_path` |
| `path_seq` | `tuple[Path, ...]` with each path canonicalized via `resolve_path` (the 8 batched `targets` fields) |
| `str_set` | `frozenset[str]` |
| `range` | `ByteRange` |
| `entries`, `edits`, `edges` | `tuple` of the materialized caller objects |
| `pairs` | `tuple[TwoPathOperation, ...]` with canonicalized `src` and `dest` strings |

A step for a 10,000-entry `write` allocates two 10,000-element tuples of references (`entries` and `paths`), zero SQL statements, and zero entry copies.

### 4. `via` is the line that made the step, `cli` itself is not a step, and `within` suppresses inner re-judging

```python
@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Line:
    """One shell line that invoked a step."""

    text: str    # the line as cli was given it
    cwd: str     # the directory the line started in
```

- **Each verb a line makes is a step.** `cat` produces `StatStep` and `ReadStep`; a redirect produces `WriteStep`; `rm` produces `DeleteStep`; a replacing `cp`/`mv` (`host.py:622-640`) produces its `ReadStep`, `WriteStep`, and `DeleteStep`. Every such step carries `via=Line(text=line, cwd=cwd)`. Direct verb calls carry `via=None`.
- **The line itself is shown to no policy.** There is no `CliStep`, and no policy runs before a line starts. A line calling no public verb (such as `echo hi`) triggers zero policy calls. Precedent: Claude Code and other agent hooks confirm that judging raw shell text is bypassable (`approval-modes.md`, section 3; [research/prior-art.md](research/prior-art.md), section 1).
- **Bare lines and session lines alike (ruling 3).** Both reach public verbs through the same kernel inside `in_line`.

`Line` lives in `src/vfs/steps.py` beside `Step`. A new module `src/vfs/decisions.py` holds one `ContextVar[CallContext]` and three internal context managers:

```python
@dataclass(frozen=True, slots=True)
class CallContext:
    via: Line | None = None                       # set by run_line for the duration of the line
    consulting: frozenset[object] = frozenset()   # kernels currently consulting a policy
    inner: frozenset[object] = frozenset()        # kernels whose _admit skips policy asking here
```

- `decisions.in_line(line)`: sets `via`. `run_line` (`src/vfs/shell/host.py:272-284`) enters `decisions.in_line(Line(text=line, cwd=cwd))` around `_driven(...)`.
- `decisions.within(fs)`: adds `fs` to `inner`. Checked at `_admit` step 3 so internal kernel workflows that invoke public verbs on a caller's behalf after an outer step was already judged — specifically job preview reads and resumed-step dispatch in the job spec (`agents/2026-11-22-a-job-is-interrupted-and-resumed/spec.md:359`, `:548`) and rewind batches in the rewind spec (`agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md:21`) — do not re-ask policies. (On `dev@4cfbc4a`, `glob` and `grep` no longer call public verbs through `src/vfs/chain.py`, so `base.py` itself enters `within` nowhere yet.)
- `decisions.consulting(fs)`: adds `fs` to `consulting` while `judge` runs a kernel's policies (decision 16).
- Every context manager resets its `ContextVar` token in `finally`. None of the three is exported from `vfs` (`within` bypasses policies and must stay internal). Both async tasks and `VirtualFileSystem` (`src/vfs/sync.py:101-104`) inherit the context.

**Layer ladder (`tests/lint/test_code_shape.py:64-94`).** Add `("vfs.decisions",)` immediately after 3A.2's `("vfs.steps",)` and before `("vfs.storage.backends", "vfs.params", ...)`, and add `"vfs.judging"` to the `vfs.params` rung. `vfs.shell` (rung 14) importing `vfs.decisions` (rung 10) and `vfs.base` (rung 16) importing `vfs.steps`, `vfs.decisions`, and `vfs.judging` are all strictly downward.

### 5. `@policy` validates the function at definition time, and an uncallable `Policy` cannot be built

`policy` and `Policy` live in `src/vfs/decisions.py`:

```python
@policy
async def contracts_are_frozen(step: DeleteStep | MoveStep) -> Decision: ...

@policy(name="frozen", timeout=30.0)
async def contracts_are_frozen_too(step: Mutation) -> Decision: ...
```

`@policy` returns a frozen dataclass `Policy(function, name, timeout=POLICY_TIMEOUT_SECONDS, covers=...)` whose `__post_init__` enforces every rule (so direct `Policy(...)` construction runs the identical checks). It raises `TypeError` naming the function and rule when:

- `function` is not an `async def` coroutine function (`inspect.iscoroutinefunction`, ruling 62);
- `function` does not accept exactly one positional argument;
- that parameter has no annotation, or `typing.get_type_hints` cannot resolve it;
- the annotation is neither `Step`, a subclass of `Step`, nor a union (`Union` / `|`) whose every member is one;
- **`covers` is empty, or holds only `AddMemberStep` and/or `RemoveMemberStep`** (the two verbs reserved to the system authority, which no policy is ever shown, decision 15). Message: `f"the policy {name} is typed for no step VFS shows a policy, so it would never be asked; type it with Step, Mutation or a class such as EditStep"`.

It raises `ValueError` when `name` is empty/blank, or `timeout` is a `bool`, not an `int | float`, non-finite (`nan`/`inf`), or `<= 0`.

| Attribute | Meaning |
|---|---|
| `function` | The wrapped `async` function |
| `name` | `name` keyword if given, else `function.__name__`; reported in refusals |
| `timeout` | Per-invocation timeout in seconds; default `POLICY_TIMEOUT_SECONDS = 10.0` |
| `covers` | `frozenset[type[Step]]` of every class in `STEPS.values()` subclassing any union arm of the annotation |

`await a_policy(step)` invokes `self.function(step)` so policies can be unit-tested standalone. Equality compares `(function, name, timeout)`. Return annotation is not checked at decoration time; the return value is checked on every invocation (decision 14). A policy typed `Mutation` covers the two membership classes beside 14 others and is valid.

Reason: Temporal's silent-validator bug (`temporal.md`, section A) shows that accepting a guard that can never fire is the worst failure mode of a policy system.

### 6. The argument annotation alone chooses which steps a policy sees

A policy is asked about a step iff `type(step) in policy.covers`: `Step` covers all 26 classes, `Mutation` covers 16 (`ChmodStep` included), `DeleteStep | MoveStep` covers 2, and `Mutation | ExecStep` covers 17.

`PolicySet` precomputes `by_step: Mapping[type[Step], tuple[Policy, ...]]` in registration order whenever the registry changes. `_admit` performs one dictionary lookup on `STEPS[op]`; if the tuple is empty, the call builds no step, calls no `admits`, and awaits nothing. Path scoping is not part of `@policy`; policies test `step.touches(...)` in their body.

Reason: eliminates per-call linear scanning over unrelated policies (contrast Cedar's open-source evaluator, `cedar.md`, section E).

### 7. A file system keeps its policies in insertion order, lock-free on the read path

```python
AsyncVirtualFileSystem(..., policies: Iterable[Policy] = ())      # and VirtualFileSystem
fs.add_policy(policy: Policy) -> None
fs.remove_policy(policy: Policy) -> None
fs.policies() -> tuple[Policy, ...]
```

- Constructor accepts keyword-only `policies: Iterable[Policy] = ()` after `default_authority` and before `shell_budgets`.
- `add_policy` appends last; adding an equal `Policy` already present is a no-op.
- `remove_policy` removes an equal `Policy`; removing one not present raises `ValueError` naming it.
- `policies()` returns `tuple[Policy, ...]` in order.
- Any item not an instance of `Policy` raises `TypeError("a policy is a function marked with @policy")`. Any `Policy` whose `covers` is empty or contains only membership classes (e.g., mutated via `object.__setattr__`) raises decision 5's `TypeError`.
- Two unequal policies sharing a `name` raise `ValueError` (constructor or `add_policy`), because refusals identify policies by `name`.
- None of the three methods is a coroutine and none performs I/O; `VirtualFileSystem` delegates directly to `self._fs` without hopping to the loop thread (matching `mounts()` and `capabilities()`, `src/vfs/sync.py:262-284`). `VirtualFileSystem.wrap(fs)` shares the wrapped kernel's registry.
- `PolicySet` is frozen; mutations rebuild it under a `threading.Lock` and swap `self._policies` in one atomic reference assignment. Calls read `self._policies` once with no lock.

### 8. A policy runs after the kernel's gate, after rights proofs for mutations, and before any storage acts

Exactly 7 call sites in `src/vfs/base.py` cover all 26 verbs, each calling `_admit` after every zero-storage gate check (including `routed_vids` and `replay_refusal`) and before any storage dispatch:

| Route helper (`src/vfs/base.py` at `4cfbc4a`) | Verbs | Exact call-site position |
|---|---|---|
| `_route_single` (`:2135`) | Single-path `read`, `stat`, `ls`, `tree`, `chmod`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `traverse`, `exec` | After `routed_vids` (`:2181-2186`), `replay_refusal` (`:2187-2190`), and `cursor.refusal` (`:2192-2195`); before `_dispatch_read` (`:2196`) |
| `_dispatch_grouped_paths` (`:2200`) | Batch `paths=` for `read`, `stat`, `ls`, `chmod`, `edit`, `delete`, `restore`, `traverse` | After `_gate_entry` (`:2239-2242`), `routed_vids` (`:2245-2247`), and `replay_refusal` (`:2248-2249`); before `gather_settled` (`:2250`) |
| `_route_grant` (`:2266`) | `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | After `_gate_entry` (`:2282-2283`) and `replay_refusal` (`:2284-2287`); before `_dispatch_entry` (`:2290`) |
| `_route_fanout` (`:2292`) | `glob`, `grep`, `search` | After `_classify_fanout_scopes` (`:2337-2339`); before `await build(...)` (`:2340`) |
| `_route_two_path` (`:2616`) | `move`, `copy` | After pair loop (`:2646-2673`), `routed_vids` (`:2676-2678`), and `replay_refusal` (`:2679-2680`); before `gather_settled` (`:2681`) |
| `_route_entry_batch` (`:2749`) | `write` | After entry loop (`:2786-2806`, including the `executable` capability check at `:2798-2801`), `routed_vids` (`:2809-2811`), and `replay_refusal` (`:2812-2813`); before `gather_settled` (`:2815`) |
| `_route_edge_batch` (`:2832`) | `mkedge`, `rmedge` | After edge loop (`:2867-2900`) and `replay_refusal` (`:2903-2904`); before `gather_settled` (`:2908`) |

An empty batch (`write([])`, `delete(paths=[])`, `glob(..., paths=[])`) returns before its call site as today and makes no step. Two post-gate checks that touch no storage remain after their call sites as today: a listing's hop refusal inside `_dispatch_read` (`:3126-3128`) and an all-mounts-skipped fan-out (`:2344-2345`). `exec`'s `cwd` check runs before `_route_single` (`:1985-1988`).

```python
@dataclass(frozen=True, slots=True)
class _PlanSlot:
    mount: Mount
    arguments: Mapping[str, Any]

@dataclass(frozen=True, slots=True)
class _Admitted(Generic[A]):
    refusal: A | None = None
    kept: tuple[tuple[int, _PlanSlot], ...] = ()
    proof_refusals: tuple[tuple[int, A], ...] = ()

async def _admit(
    self,
    op: Op,
    answer: type[A],
    call: Mapping[str, object],
    *,
    plan: Sequence[_PlanSlot] = (),
    narrow: Callable[[frozenset[Path]], Mapping[str, object]] | None = None,
) -> _Admitted[A]: ...
```

Typing `_Admitted[A]` generically in `answer: type[A]` eliminates any `cast` to `Outcome`/`Rows` (preserving `tests/lint/test_code_shape.py:46` `LOOSE_ANSWER`). `_admit` executes these steps in order, returning on the first step that resolves:

1. Read `CallContext` once.
2. If `self in ctx.consulting` and resolved caller (`caller_for`) is not the system authority, return `_Admitted(refusal=refused(op, ..., answer=answer))` (decision 16).
3. If `self in ctx.inner`, return `_Admitted(kept=tuple(enumerate(plan)))`.
4. Look up `matched = self._policies.for_op(op)`. If empty, return `_Admitted(kept=tuple(enumerate(plan)))`.
5. Resolve caller `who = caller_for(call.get("authority"), self._default_authority, op=op)`. If `who.is_system`, return `_Admitted(kept=tuple(enumerate(plan)))` (decision 15).
6. *(Extension point for Milestone 3A.4: keyed replay lookup per mount before rights proofs.)*
7. If `issubclass(STEPS[op], Mutation)`, prove rights on every slot of `plan` concurrently via `gather_settled(admits_refusal(slot.mount, op, who, slot.arguments) for slot in plan)` (decision 10, stripping `request_key`). Separate slots into `kept` (proof returned `None`) and `proof_refusals` (proof returned an `Outcome`, lifted to `refused(op, *proof.errors, answer=answer)`). If `kept` is empty, return `_Admitted(refusal=answer.merge([r for _, r in proof_refusals], op=op))` — zero policies called.
8. Build the step via `steps.build(op, effective_call, authority=who, via=ctx.via)`, where `effective_call` is `call` if no mount was removed, or `narrow(frozenset(slot.mount.path for _, slot in kept))` when `proof_refusals` is non-empty (decision 9).
9. Run `verdict = await judge(step, matched)` inside `decisions.consulting(self)` (decision 12). If `verdict.refusals` is non-empty, build `policy_refusal = judging.refused(op, step, verdict, answer=answer)` (decision 13); return `_Admitted(refusal=answer.merge([policy_refusal, *(r for _, r in proof_refusals)], op=op))` — zero mounts dispatched. Otherwise return `_Admitted(kept=kept, proof_refusals=proof_refusals)`.

**No transaction, connection, or lock is held while a policy runs.** Every rights proof is a completed unfenced read session, and the verb's writer transaction has not begun.

**The verb always re-runs its own rights judgement inside its transaction** (3A.1 decision 6). A stale proof can never authorize a disallowed write: a concurrent revoke causes the verb to refuse after policies allowed; a concurrent grant causes the refusing proof to return the refusal the call had a moment earlier without dispatching.

**What is proven per verb class:**
- Every `Mutation` (all 16 `WRITE_GATED_OPS`): proven by `admits` before policies, with 3A.1's one documented single-snapshot exception (an intra-batch chained `move` or `copy` whose later pair carries rows an earlier pair placed into a closed posture passes `admits`, is shown to policies, and if allowed is refused and rolled back in `transfer_rows` — identical to a concurrent narrowing in the TOCTOU window).
- Reads (`read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`) and `grants`: no pre-proof; storage filters reads on dispatch.
- `exec`: no pre-proof; a storage declaring `exec` judges rights itself.

Precedent: Kubernetes `ValidatingAdmissionPolicy` runs strictly after AuthN, AuthZ, and schema validation, never on reads, and never inside persistence (`etcd`) ([research/prior-art.md](research/prior-art.md), section 1).

### 9. Multi-mount partial proof refusal narrows the plan to admitted mounts (choice 19 settled)

**Invariant.** A call that no policy denies answers identically to the same call with no policy installed (same rows, same errors in exact plan order), and no change ever lands on any mount without policies having judged it (stale proofs included).

- **Single mount:** 3A.1's contract guarantees a refusing `admits` returns the verb's exact refusals up to the rights boundary in order. Returning those refusals directly matches no-policy dispatch.
- **Multi-mount batch (`_dispatch_grouped_paths`, `_route_two_path`, `_route_entry_batch`, `_route_edge_batch`):** during its existing single loop over caller items, each batch route records `item_mounts: list[Path]` (one `Path` reference per caller item) alongside `groups` and `sites`/`files`/`sources`.
  - When **all mounts pass `admits`** (the common case): `narrow` is never called — **zero extra pass** over a 10,000-entry batch.
  - When **all mounts refuse `admits`**: zero policies are called and `_admit` merges the proof refusals in plan order.
  - When **some mounts pass and some refuse** (`0 < len(proof_refusals) < len(plan)`):
    - `narrow(admitted_mounts)` filters the batch list (`entries`, `paths`, `moves`, `copies`, or `edges`) to `[item for item, mp in zip(items, item_mounts) if mp in admitted_mounts]` — preserving exact caller order even across interleaved mounts (e.g., `/a/1, /c/1, /a/2, /b/1, /c/2` with `/b` refused yields `/a/1, /c/1, /a/2, /c/2`, EXECUTED in [probes/output.md](probes/output.md) section 1) — and narrows `if_vids` to keys whose resolved path maps to a mount in `admitted_mounts` (or `None` if empty).
    - Policies see only the narrowed step representing the part that can actually land.
    - If policies **allow**: the route dispatches ONLY `admitted.kept` mounts via `gather_settled`, reassembles dispatched answers and `admitted.proof_refusals` into a list indexed by their original plan slot `0..len(plan)-1`, and merges via `answer.merge(slots, op=op)`. Refused mounts receive **0 mutation dispatches**, and the merged answer equals no-policy dispatch row-for-row and error-for-error (EXECUTED across `write` interleaved, `write` reverse-order, `edit` + `if_vids`, `chmod`, `move`, and `mkedge` in [probes/output.md](probes/output.md) section 1).
    - If policies **deny**: **0 mounts** are dispatched; `_admit` returns `answer.merge([policy_refusal, *(r for _, r in proof_refusals)], op=op)`, so the caller sees both the policy refusal (naming the narrowed step's path if 1, or `None` with `data["paths"]` if >1) and the refused mounts' rights refusals in plan order.

Reason and precedent: AWS S3 `DeleteObjects` and DynamoDB `BatchWriteItem` establish per-shard partial authorization responses; narrowing the admission step to the admitted subset is the unique strategy that preserves no-policy parity, keeps unauthorized mounts out of stateful policies, and guarantees zero unasked mutations ([research/prior-art.md](research/prior-art.md), section 2).

### 10. The kernel calls `admits` through `admits_refusal`, and a grant-keeping storage without it refuses `unsupported`

A new helper in `src/vfs/mounts.py` beside `rights_refusal` (`:381-401`):

```python
async def admits_refusal(
    mount: Mount, op: Op, who: Authority, arguments: Mapping[str, Any]
) -> Outcome | None: ...
```

- If `isinstance(mount.storage, SupportsAdmits)`: strips `request_key` from `arguments` (if present), awaits `mount.storage.admits(op, authority=who, **args)`, catches `TransportError` and returns `refused(ADMITS, classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")).with_mount(mount.path)`, and otherwise returns `None` if `answer.success` else `answer.with_mount(mount.path)`.
- Otherwise, if `mount.declared_caps & GRANT_OPS`: returns `refused(ADMITS, classified(ErrorKind.unsupported, mount.path, detail="the storage here keeps grants and cannot judge a step before a policy is asked"))` (matching `rights_refusal`, `mounts.py:398-400`).
- Otherwise (storage keeps no grants): returns `None`.

All three shipped database storages (`SQLiteStorage`, `PostgresStorage`, `InMemoryStorage`) and `RecorderStorage` satisfy `SupportsAdmits` by 3A.1.

### 11. `Decision` allows or denies, and nothing else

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

- `Decision.allow()` takes no argument (`allowed=True, reason=None`). `Decision.deny(reason)` requires a non-blank `str`.
- `__post_init__` enforces all invariants for direct construction too: non-`bool` `allowed` raises `TypeError`; `allowed is False` with non-`str` `reason` raises `TypeError`, or blank `reason` raises `ValueError`; `allowed is True` with `reason is not None` raises `ValueError`. Any of these raised inside a policy fails that policy closed (decision 14).
- Newlines in `reason` are kept on `Decision` and folded by the renderer (`src/vfs/results/render.py:462`).
- There is no third value; asking a caller for an answer is an `await interrupt(...)` / `require_approval(...)` added by the asking spec (ruling 69, ruling 34; Cedar precedent in `cedar.md`, sections B and F).

`Decision` is exported from `vfs`.

### 12. Every policy typed for the step is asked sequentially in insertion order, and the strictest answer wins

A new module `src/vfs/judging.py` holds `judge`, `Refusal`, `Verdict`, and `refused`:

```python
@dataclass(frozen=True, slots=True)
class Refusal:
    policy: str                    # name of the policy that denied or failed
    reason: str | None = None      # denial reason, when denied
    failed: str | None = None      # "raised" | "returned" | "timeout", when failed

@dataclass(frozen=True, slots=True)
class Verdict:
    refusals: tuple[Refusal, ...] = ()   # in order asked; empty iff every policy allowed
    asked: tuple[str, ...] = ()          # name of every policy asked, in order

async def judge(step: Step, policies: Sequence[Policy]) -> Verdict: ...
```

- Policies run sequentially in the order given (one returns before the next starts), giving deterministic log/read order.
- Every policy in `policies` is asked even after an earlier one denies or fails, so the caller receives every reason at once. The maximum wall time of one pass is `sum(p.timeout for p in policies)`.
- A policy allows iff it returns a value with `type(result) is Decision` and `result.allowed is True`. Any denial or failure appends a `Refusal`.
- `judge` accepts `Sequence[Policy]` rather than `PolicySet` so future job resumes can pass the current process's policies; future asking/session specs add keyword-only defaulted parameters (`of_session=()`, `run=None`) and defaulted `Verdict` fields without breaking callers here.
- `judging.refused(op, step, verdict, *, answer=None)` builds the verb's typed refusal via `vfs.results.refused(op, *errors, answer=answer)`.

Reason: strictest-wins with full reason aggregation is the one rule across approval products that produced zero user confusion (`approval-modes.md`, section 3).

### 13. A denial refuses the step under `ErrorKind.policy_denied` (`vfs.permission_denied.policy`)

`ErrorKind` (`src/vfs/result_errors.py:110-114`) gains `policy_denied = "vfs.permission_denied.policy"` under authorization, with `KIND_CONTRACTS` row:

| Field | Value |
|---|---|
| Phrase | `Refused by a policy` |
| Retry class | `RetryClass.never` |
| Hint | `A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way.` |
| `path_means` | `the one path the refused step names; None when it names several, because the policy judged the step whole` |

`judging.refused(op, step, verdict, *, answer=answer)` creates one `classified(ErrorKind.policy_denied, path, detail=..., data=...)` per `Refusal`:

- **Path:** `step.paths[0]` when `len(step.paths) == 1`, else `None`.
- **Detail:** `f"{r.reason} (policy {r.policy})"` for a denial, or decision 14's exact sentence for a failure.
- **Data:** `{"policy": r.policy}`, plus `"failed": r.failed` on failure, plus `"paths": len(step.paths)` when `len(step.paths) > 1`. These three per-kind keys are documented in `ErrorKind`'s docstring beside the existing unprefixed keys (`src/vfs/result_errors.py:70-99`).
- **Rendered text** (for `contracts_are_frozen` denying an edit of `/contracts/acme.md`):

```text
ERROR /contracts/acme.md: Refused by a policy: Contracts are frozen until Friday. (policy contracts_are_frozen) — A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way. (retry: never)
```

- **Shell lines:** `host_error_code` (`src/vfs/shell/invocation.py:56-66`, `:340-352`) already walks dotted prefixes, so `vfs.permission_denied.policy` maps automatically to `("permission_denied", "Permission denied")` with zero change to `_HOST_ERROR_TABLE`; the command prints `Permission denied` and exits non-zero, the line continues, and the `Run` keeps the refusal as a warning with its full reason. (The line-replay spec later adds worded printing.)
- **Exceptions:** `exception_for_kind` (`src/vfs/exceptions.py:89-101`) already degrades via `kind_family` to `permission_denied` -> `WriteConflictError`.
- **`exec`:** `run_of` (`src/vfs/results/execution.py:222-267`) lifts `Outcome` carrying `policy_denied` to `Run` with `exit_code == 126`.

### 14. A policy that raises, returns a non-`Decision`, or exceeds its timeout fails closed

Every invocation inside `judge` is wrapped under `asyncio.timeout(policy.timeout)` with a `Deadline.after(policy.timeout)` taken before it (clock read solely via `vfs.deadline`, honoring `CLOCK_READERS`):

| What the policy did | Verdict | `data["failed"]` | Log on `vfs.decisions` |
|---|---|---|---|
| Returned exact `Decision` within timeout | That decision | — | Nothing |
| Raised an `Exception` (other than scope timeout), including invalid `Decision(...)` construction | Failed | `"raised"` | `ERROR` with traceback (never step args) |
| Raised `asyncio.CancelledError` itself while scope did not expire and `asyncio.current_task().cancelling() == 0` | Failed | `"raised"` | `ERROR` |
| Returned anything with `type(val) is not Decision` (`None`, `True`, `str`, `dict`, `Decision` subclass) | Failed | `"returned"` | `WARNING` with type name |
| Timed out while awaiting (`TimeoutError` with `scope.expired() is True`) | Failed | `"timeout"` | `WARNING` |
| Returned after timeout having held the event loop without awaiting (`deadline.expired()`) | Failed | `"timeout"` | `WARNING`, plus once per policy name per process a `WARNING` noting it held the event loop |
| Caught timeout cancellation and returned | Failed | `"timeout"` | `WARNING` |
| Cancelled by caller (`CancelledError` with `task.cancelling() > 0`) | Re-raise `CancelledError` | — | Nothing (0 dispatches) |
| Raised another `BaseException` (`KeyboardInterrupt`, `SystemExit`) | Re-raise | — | Nothing (0 dispatches) |

`POLICY_TIMEOUT_SECONDS: Final = 10.0` in `src/vfs/decisions.py` (matching `WALL_TIME_BUDGET`, `src/vfs/deadline.py:36`, and Kubernetes's 10-second webhook default). Failure details never leak exception messages:

| `failed` | Detail |
|---|---|
| `"raised"` | `the policy <name> failed, so the step was refused` |
| `"returned"` | `the policy <name> returned no decision, so the step was refused` |
| `"timeout"` | `the policy <name> did not decide within <seconds> seconds, so the step was refused` |

Log records name only the policy name and verb, never step arguments. Precedent: Kubernetes `failurePolicy: Fail`, Envoy `failure_mode_allow: false`, and avoiding the Cedar/Gatekeeper/Claude-Code fail-open bypasses ([research/prior-art.md](research/prior-art.md), section 1).

### 15. The system authority is exempt from policies; anonymous and service callers are judged

When `who.is_system` (`Authority.system()`), `_admit` returns at step 5 with zero proofs, zero steps built, and zero policies called.

- `warn_if_system_default` (`src/vfs/authority.py:371-385`) updates its warning to `"default_authority is the system actor, so every call that names no authority passes every rights check and is shown to no policy"`, and `AsyncVirtualFileSystem`'s docstring (`src/vfs/base.py:266-267`) states the same.
- A shell line never runs as the system actor (`src/vfs/shell/host.py:250-252`), so every verb of every line is judged.
- `Authority.anonymous()` and service principals (`Authority.of(Principal("etl", kind="service"))`) are NOT exempt.
- Because `add_member` and `remove_member` refuse every caller except the system authority (`rights.py:1448-1455`), their proof refuses every non-system caller before policies run, and system calls skip policies; hence no policy is ever shown `AddMemberStep` or `RemoveMemberStep` (explaining decision 5's rejection of membership-only annotations).
- Ruling 7 (calls naming no `user` subject are never interrupted) is enforced by the asking spec once `interrupt` exists (decision 17).

### 16. A policy is `async`, runs on the kernel's loop, and calls its own kernel only as the system authority

- Policies are `async def` on both `AsyncVirtualFileSystem` and `VirtualFileSystem` (running on the facade's loop thread on the sync face).
- Inside a policy of kernel `fs`, calling `await fs.read(..., authority=Authority.system())` succeeds without consulting policies (decision 15), preventing infinite recursion.
- Calling any verb on `fs` while `fs in ctx.consulting` as any authority other than `Authority.system()` is refused at `_admit` step 2 with `ErrorKind.invalid` and detail `"a policy calls its file system as the system authority; this call named another"`. Calling `fs.cli(...)` while `fs in ctx.consulting` is refused at the top of `cli` (`base.py:1933`) with the same `invalid` detail (via `refused_line`), whatever its authority.
- Because `ctx.consulting` is a `frozenset` of kernels, mutual recursion across two kernels `A -> B -> A` as a non-system caller is caught and refused `invalid` when `B`'s policy re-enters `A`.
- Calling a different kernel `B` from `A`'s policy as any caller runs `B`'s own policies normally.
- A host using `VirtualFileSystem` gives its policies the wrapped `AsyncVirtualFileSystem` (via `VirtualFileSystem.wrap(kernel)`), because calling the sync facade from its own loop thread is refused `invalid` (`src/vfs/sync.py:875-876`).

### 17. Scope split across the policy chain and `scripts/docs_export.py` cleanup

| Part | Spec | Build order |
|---|---|---|
| 16 verb judgement functions, `SupportsAdmits`, `admits` | [3A.1](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md) | 1st (or parallel with 2nd) |
| 26 frozen step classes, `PARAMS` built from `STEPS` | [3A.2](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) | 2nd (immediately before 3rd) |
| `@policy`, `Decision`, `judge`, `_admit`, mount-narrowing, 7 call sites, 32 exports, API docs + `docs_export.py` field-default cleanup | **This spec (3A.3)** | 3rd |
| Keyed resend replay lookup before `_admit` | [3A.4](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md) | 4th (immediately after 3rd) |
| Asking (`interrupt`, `require_approval`, `to_payload`/`from_payload`/`canonical`/`parameters()`, `policies.review`) | `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md` | With jobs (3 Part 2) |
| Session policies | `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md` | With session handle |
| `RewindStep`, `STEP_CLASSES`, `fs._ask`, `fs._proof` | `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md` | With rewind |

**`scripts/docs_export.py` cleanup (from [probes/output.md](probes/output.md) section 3).** Because `griffe` prints raw `param(...)`, `_targets()`/`_roots()`/etc. factory calls, and `field(init=False)` verbatim in both synthesized dataclass `__init__` signatures and attribute `value` fields, this spec updates `scripts/docs_export.py` so that when describing a `Step` subclass: (a) `field(init=False)` displays no `value` (`None`); (b) a `param(...)` or `_factory()` call for a required field displays no default in `__init__` and `value=None`; and (c) an optional `param(...)` or `_factory()` call displays its actual Python default (`None`, `False`, `()`, `"/"`, etc.) rather than the internal helper call.

## Cost

Costed against `AGENTS.md`'s reference deployment (all proof counts EXECUTED on SQLite at `4cfbc4a` in 3A.1 `probes/output.md`).

| Call shape | Awaits added | SQL statements added | Objects built |
|---|---|---|---|
| No policy, or none covering `op` | 0 | 0 | 0 (one `ContextVar.get` + one dict lookup) |
| Policy covers `op`, caller is `Authority.system()` | 0 | 0 | 0 (+ one `caller_for`) |
| Policy covers a read, `grants`, or `exec` (non-system) | 1 per matching policy | 0 | 1 step |
| Policy covers a `Mutation` (non-system) | 1 per mount for `admits` + 1 per matching policy | Proof reads per mount (4 `SELECT`s for `write`; 0 for `write` prelude / `destroy` bad addr / membership; 4–6 for `edit`, `chmod`, `mkdir`, `delete(cascade=False)`, `mkedge`, `rmedge`, passing file `restore`) | 1 step (0 extra passes on batch unless partial mount refusal narrows it) |

- **Per verb call (150,000/day, ~75% reads):** With `Mutation` policies installed, reads add 0 statements, 0 awaits, and 0 objects (pinned by test).
- **Per covered mutation by non-system callers (~37,500 agent writes/day + up to ~45,000 named-service daytime writes/day):** With a `Mutation` policy, each adds its proof reads (4 `SELECT`s for `write`, ~330,000 reads/day, ~20–30/sec at peak; on Postgres one read-pool checkout + `BEGIN` + reads + end). On SQLite WAL and Postgres, proofs take zero locks and wait on no writer.
- **Linear-growth proofs (existing verb debt from 3A.1 Cost):** Under open posture without a covering grant, `delete(cascade=True)` (+1/dir), passing directory `restore` (+1/dir), refused hidden `restore` (+4/target), and `move`/`copy` (+3/pair) grow linearly per target in both the proof and the verb. A refusing proof ends the call, replacing the verb's reads rather than doubling them; a passing proof doubles them until 3A.1's chunked `subtrees`/`missing`/`posture_beneath` direction lands.
- **Per file write (1,050,000/day):** The 1,000,000 nightly batch files run as `Authority.system()` and add 0; run as a named service in 100 batches of 10,000, each batch is 1 step + 4 `SELECT`s per mount (~400 statements/night).
- **Per index visit (11,000,000/day) and per corpus:** 0.
- **Per lock:** 0 locks taken or held; no transaction open while policies run.
- **Memory:** `PolicySet` is one tuple and one dict of at most 26 keys. A 10,000-entry step holds two tuples of 10,000 references for the call's duration.
- **Unbounded by VFS:** A policy that blocks the event loop without awaiting stalls concurrent calls (~20/sec at peak) until it returns, at which point its decision is discarded as `"timeout"` and a once-per-policy warning is logged.

## Left as it is

- **Rights proof before read policies:** reads are filtered by storage on dispatch; proving first would run every read twice.
- **Path scope on `@policy`:** policies test `step.touches(...)` in their body.
- **Read group base class and `CliStep`.**
- **`Entry` and `Edge` mutability.**
- **Management methods** (`add_mount`, `remove_mount`, `update_mount`, `install_extensions`, `locate`, `locate_edge`, `close`): not verbs, make no step; mount changes keep using `holds`.
- **Keyed resend ordering:** specified and built immediately after this spec in [3A.4](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md), reusing decision 8 and decision 9's `_admit` slot-narrowing seam.
- **Per-mount policies:** policies belong to the kernel; mounts hold permission maps.

## Tests

Every test is written and seen failing before the implementation, counts calls/dispatches/statements (never elapsed time), and uses `Outcome`/`Rows`/`Run`/`Grants`/`Graph`/`Ranking`.

`tests/test_steps.py` (extends 3A.2's file):

- `test_an_exec_step_holds_its_arguments`: `exec("/tools/t", ["a"], stdin=b"x", cwd="/work", env={"K": "v"})` -> `paths == (Path("/tools/t"),)`, `touches("/work") is False`, `cwd == Path("/work")`, `tool == "t"`, `step.stdin is` caller's bytes, `env` is `MappingProxyType` raising `TypeError` on assignment, `subtree is False`; `stdin=None` and `stdin=b""` differ.
- `test_a_built_step_is_frozen`: assigning `paths`, `subtree`, `authority`, or `via` raises `FrozenInstanceError`; mutating `ExecStep.arguments` or `EditStep.if_vids` raises `TypeError`.
- `test_paths_and_subtree_of_each_verb`: all 26 step classes (including `ChmodStep` single and batch `targets`, and `GlobStep`/`GrepStep`/`SearchStep` with `roots` and with `roots=None`) match decision 2's `paths` and `subtree` tables; `LsStep` with `after` excludes `after` from `paths`.
- `test_a_single_form_keeps_its_form`: single `write`, `edit(old=, new=)`, `chmod(path=)`, `move(src=, dest=)`, `mkedge(source=, ...)` keep batch fields as `None`; generator inputs materialize once into full batch tuples.
- `test_touches`: exact path, child, sibling (`/contracts2`), ancestor; `DeleteStep(cascade=True)` vs `cascade=False`; unscoped `GrepStep` touches every path; invalid relative string raises `ValueError`.
- `test_a_ten_thousand_entry_step_copies_no_entry`: `step.entries[i] is entries[i]` for all 10,000, `len(step.paths) == 10_000`, spy on `Entry.model_copy` counts 0.
- `test_a_steps_repr_holds_no_body`: `WriteStep` with marker content and `ExecStep` with marker `stdin`/`env` exclude the marker from `repr`; single-file `WriteStep` by a user renders `WriteStep(/a.md, 1 path, user)`.

`tests/test_package.py::test_the_policy_names_are_exported`: all 32 new names (`Step`, `Mutation`, `Line`, 26 step classes, `policy`, `Policy`, `Decision`) are in `vfs.__all__`.

`tests/test_decisions.py` (new):

- `test_policy_refuses_a_wrong_function`: 8 cases raising `TypeError` with no filesystem (not `async`; 0 args; 2 args; unannotated; non-step annotation; unresolvable annotation; host subclass of `EditStep` with empty `covers`; `AddMemberStep | RemoveMemberStep`).
- `test_a_policy_built_directly_meets_the_same_checks`: `Policy(...)` enforces all 8 checks.
- `test_policy_refuses_a_wrong_keyword`: empty/blank `name`, `timeout=0`, `timeout=-1`, `timeout=True`, `timeout=float("nan")`, `timeout=float("inf")`, non-numeric `timeout` each raise `ValueError`.
- `test_the_annotation_sets_what_a_policy_covers`: `Step` covers `len(ALL_OPS)` (26), `Mutation` covers `len(WRITE_GATED_OPS)` (16, including `ChmodStep`), `DeleteStep | MoveStep` covers 2, `Mutation | ExecStep` covers `len(WRITE_GATED_OPS) + 1` (17), `AddMemberStep | EditStep` covers 2.
- `test_a_decision_has_two_shapes`: `allow()`, `deny("r")` succeed; `deny("")`, `deny("  ")`, `Decision(allowed=True, reason="r")` raise `ValueError`; `deny(None)`, `Decision(allowed="no")`, `Decision(allowed=1)`, `Decision(allowed=False)` raise `TypeError`.
- `test_the_registry_keeps_its_order`, `test_adding_a_policy_twice_is_one_policy`, `test_two_policies_with_one_name_are_refused`, `test_removing_a_policy_that_is_absent_raises`, `test_an_unmarked_function_is_refused`.
- `test_a_policy_whose_covers_was_emptied_is_refused_when_added`: `object.__setattr__` to empty set or membership-only set refused by constructor and `add_policy`.
- `test_two_threads_that_add_both_land`: 2 threads adding 100 policies each -> 200 in registry, 200 lock acquisitions.
- `test_the_context_marks_reset_when_their_body_raises`: `in_line`, `within`, and `consulting` reset cleanly on exception.

`tests/test_judging.py` (new, no filesystem):

- `test_every_policy_is_asked_in_the_order_added`: 4 policies, 2nd and 3rd deny -> order `[1, 2, 3, 4]`, 2 refusals in order, `asked` has all 4 names.
- `test_a_policy_that_raises_refuses`, `test_a_policy_that_builds_a_wrong_decision_refuses`, `test_a_policy_that_raises_its_own_timeout_error_has_raised`, `test_a_policy_that_raises_its_own_cancellation_has_raised`.
- `test_a_policy_that_returns_no_decision_refuses`: 5 cases (`None`, `True`, `"ok"`, `{}`, `Decision` subclass) -> `"returned"` + 1 `WARNING` each.
- `test_a_policy_past_its_timeout_refuses`, `test_a_policy_that_holds_the_loop_past_its_timeout_refuses` (patched `vfs.deadline` clock; 2 warnings first time, 1 second time), `test_a_policy_that_swallows_its_timeout_refuses`.
- `test_a_cancel_reaches_the_caller`, `test_a_keyboard_interrupt_reaches_the_caller`.

`tests/base/test_policies.py` (new):

- `test_a_read_adds_nothing_under_mutation_policies`: all 8 read verbs, `grants`, and `exec` under a `Mutation` policy -> 0 policy calls, 0 `admits`, 0 `steps.build`; SQLite `read` and `ls` statement counts unchanged.
- `test_a_policy_that_is_not_typed_for_the_step_is_not_called`: `DeleteStep`, `MoveStep`, `Mutation` on `edit` -> 0, 0, 1.
- `test_a_step_the_gate_refuses_reaches_no_policy`: 11 cases (wrong argument, bad path, reserved path, read-only map, masked verb, busy mount point, cross-mount pair, closed kernel, kernel-caught stale/unknown vid, keyed call at non-replay mount, `write(executable=True)` on mount masking `chmod`) -> 0 policy calls, 0 `admits`.
- `test_a_change_the_caller_may_not_make_reaches_no_policy`: on `InMemoryStorage` under posture `none` for all 16 `WRITE_GATED_OPS` (including `chmod`, `restore`, `destroy` at trash path and head): storage's own refusal kind, 0 policy calls, 0 writes.
- `test_a_call_answers_alike_with_and_without_an_allowing_policy`: across every case of 3A.1's agreement test (including `chmod`, mixed `restore` in both orders, `destroy("/work/a.md")`, bodiless `write`, and the documented chained `move`/`copy` exception where `admits` passes and `transfer_rows` refuses and rolls back): exact parity of `success`, `rows`, and errors (`kind`, `path`, `severity`, order).
- `test_a_change_over_two_mounts_refused_on_one_answers_as_without_a_policy`: two `InMemoryStorage` mounts `/a` (`read_write`) and `/b` (`read`) for `write` (interleaved and reverse mount order), `edit` (with `if_vids` narrowed), `chmod`, `delete`, `restore`, `move`, `copy`, `mkedge`, `rmedge` under an allowing `Mutation` policy: exact row and error-order parity with no-policy dispatch, policy receives narrowed step containing only `/a`'s items (and `/a`'s `if_vids`), `/b` receives 0 mutation dispatches; under a denying policy: 0 dispatches on either mount, answer carries policy refusal + `/b`'s `permission_denied`. Also 3-mount interleaved narrowing preserving caller path order.
- `test_a_stale_proof_never_lands_a_change_unasked`: double whose `admits` succeeds and `edit` refuses `permission_denied` -> policy called once, storage refusal returned; double whose `admits` refuses and `edit` would succeed -> 0 policy calls, 0 dispatches, proof refusal returned.
- `test_a_read_is_shown_to_its_policy_before_it_is_filtered`: `ReadStep` policy called once on a hidden path, 0 `admits`, `not_found`.
- `test_a_matched_change_adds_the_judgements_reads_and_no_more`: SQLite one-file `write` by named caller with cached rights + allowing `Mutation` policy adds exactly 4 `SELECT`s.
- `test_a_ten_thousand_entry_write_is_one_step` (`@pytest.mark.slow`): 1 policy call, 1 `admits` per mount, constant `admits` statements on SQLite.
- `test_a_generator_of_entries_is_read_once`: generator of 100 entries -> step holds 100, storage receives 100.
- `test_a_storage_that_keeps_grants_and_cannot_judge_refuses`: double with `grant` and no `admits` -> `unsupported` at mount path, 0 policy calls; double with no `GRANT_OPS` and no `admits` -> policy called once.
- `test_the_request_key_never_reaches_the_proof_or_the_policy`: keyed `write` on `RecorderStorage` declaring `replay: keyed` -> `admits` receives no `request_key`, step has no `request_key` attribute.
- `test_a_denial_refuses_the_whole_step`: two-mount `write` denied -> 0 dispatches, `ErrorKind.policy_denied`, `path is None`, `data == {"policy": "frozen", "paths": 2}`.
- `test_a_denied_exec_is_a_run`: `ExecStep` denied -> `isinstance(ans, Run)`, `ans.exit_code == 126`, `ErrorKind.policy_denied`, 0 dispatches.
- `test_a_failed_policy_refuses_with_its_words`: raising policy on single-path `edit` -> `path == Path(...)`, `data == {"policy": ..., "failed": "raised"}`, decision 14 detail, 0 dispatches.
- `test_a_cancelled_call_cancels_its_policy`: cancel while waiting -> `CancelledError`, 0 dispatches.
- `test_the_system_authority_is_shown_to_no_policy`: all 26 verbs as `Authority.system()` under a denying `Step` policy -> 0 policy calls, 0 `admits`; `default_authority=Authority.system()` logs updated warning.
- `test_the_anonymous_caller_and_a_service_are_shown_to_policies`: 1 call each.
- `test_a_membership_change_is_shown_to_no_policy`: `add_member`/`remove_member` by named, anonymous, and system -> 0 policy calls in all cases.
- `test_a_registry_change_is_seen_by_the_next_step`: add/remove mid-flight affects next step only.
- `test_a_policy_reads_its_file_system_as_the_system_authority` and `test_two_kernels_cannot_ask_each_other_as_named_callers`: loopback `Authority.system()` succeeds with 0 policy calls; loopback non-system verb and `cli` refuse `invalid`; A->B->A mutual non-system recursion refuses `invalid`.
- `test_decisions_within_skips_policy_reasking`: public read and write inside `decisions.within(fs)` ask 0 policies while still enforcing storage rights.

`tests/shell/test_host.py`:

- `test_each_verb_of_a_line_is_a_step_with_via`: `cat /a; echo x > /b; rm /c` under a recording `Step` policy records each verb with `via == Line(text, "/")`; direct calls have `via is None`.
- `test_a_line_is_shown_to_no_policy_itself`: `echo hi` calls policy 0 times.
- `test_a_denied_step_fails_as_a_command`: `cat /contracts/a || echo fallback` under a denying `ReadStep` policy prints `fallback` on stdout, `Permission denied` on stderr, exits 0, and records one warning of kind `ErrorKind.policy_denied`.

`tests/test_sync.py`:

- `test_the_policy_methods_have_plain_twins`, `test_a_policy_runs_on_the_facades_loop`, `test_a_policy_that_calls_the_synchronous_face_is_refused_not_hung`.

`tests/results/test_result_laws.py` and `tests/results/test_render.py`: round-trip `ErrorKind.policy_denied` and pin decision 13's rendered line. `tests/lint/test_code_shape.py`: passes with the new `vfs.decisions` rung and `vfs.judging` placement. `scripts/docs.sh check`: verifies clean export of all 32 new public names with no raw `param(...)` expressions in `api.json`.

## Scope

One pull request on `dev`, stacked after 3A.1 and 3A.2.

In:
- `src/vfs/steps.py`: `authority`, `via`, `paths`, `subtree`, `touches`, `__repr__` on `Step`; `tool` on `ExecStep`; `Line`; `build`.
- `src/vfs/decisions.py` (new): `policy`, `Policy`, `Decision`, `PolicySet`, `POLICY_TIMEOUT_SECONDS`, `CallContext`, `in_line`, `within`, `consulting`.
- `src/vfs/judging.py` (new): `judge`, `Refusal`, `Verdict`, `refused`.
- `src/vfs/base.py`: `policies=` constructor argument, `add_policy`/`remove_policy`/`policies`, `call` dict threaded through all 26 verbs, the 7 call sites, `_admit`, `_PlanSlot`, `_Admitted[A]`, mount-narrowing helpers at the 4 batch routes, `consulting` guard at the top of `cli`, updated `default_authority` docstring.
- `src/vfs/mounts.py`: `admits_refusal`.
- `src/vfs/sync.py`: `policies=` argument and three plain twins (`add_policy`, `remove_policy`, `policies`).
- `src/vfs/shell/host.py`: `run_line` enters `decisions.in_line(...)`.
- `src/vfs/result_errors.py`: `ErrorKind.policy_denied`, `KIND_CONTRACTS` row, and docstring data keys.
- `src/vfs/authority.py`: updated `warn_if_system_default` warning message.
- `src/vfs/__init__.py`: 32 new exports in `__all__`.
- `scripts/docs_export.py`: normalize `param(...)`, row factories, and `field(init=False)` on exported `Step` subclasses.
- `tests/lint/test_code_shape.py`: `("vfs.decisions",)` rung and `"vfs.judging"` on the `vfs.params` rung.
- All test files and docs pages listed above and under "What the docs must say".

Local gate before push: the touched test files, `uv run ruff check src/ tests/`, `uv run ruff format --check src/ tests/`, `uv run ty check src/ tests/`, `uv run pytest tests/lint -q`, and `scripts/docs.sh check` (or `Docs site` workflow in CI).

Out: 3A.1, 3A.2, [3A.4](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md), everything under "Left as it is", and the three downstream short specs of decision 17's table (`interrupt`/`require_approval`, session policies, `RewindStep`).

## What the docs must say

- A policy is a host-written `async` function marked `@policy`. It sees each step it is typed for before the step runs and returns `Decision.allow()` or `Decision.deny(reason)`.
- The parameter annotation alone selects steps (`Mutation` covers all 16 `WRITE_GATED_OPS`, including `chmod`, and costs nothing on reads; a policy typed for no step VFS shows a policy is refused at definition time).
- A policy only narrows: for mutations, VFS proves rights first with the verb's own judgement (`admits`), narrowing multi-mount batches to admitted mounts; unauthorized calls never reach a policy and answer identically to no-policy execution.
- Every matching policy runs in insertion order; one denial refuses the step, and every reason is reported. Any raised exception, non-`Decision` return, or timeout (default 10s, `@policy(timeout=...)`) fails closed under `vfs.permission_denied.policy`.
- `Authority.system()` is exempt; policies read their own kernel only as `Authority.system()`. `step.authority` distinguishes `Authority.of` from `Authority.on_behalf_of`.
- No page says VFS asks a person (ruling 34): where future asking is described, a policy asks its caller and VFS takes the caller's answer.

Pages (line numbers checked against `dev@4cfbc4a`):
- `documentation/reference/python-api/steps.md` (new): 29 `:::` blocks (`Step`, `Mutation`, `Line`, and all 26 step classes).
- `documentation/reference/python-api/policies.md` (new): 3 `:::` blocks (`policy`, `Policy`, `Decision`) plus the opening example.
- `documentation/reference/python-api/index.md` and `documentation/navigation.json`: add "Steps" and "Policies" after `/reference/python-api/sessions`.
- `documentation/reference/planned-api/policies-and-steps.md`: update banner to distinguish built (3A.3) from planned (asking, `parameters()`, `to_payload()`, `RewindStep`, `policies.review`, session policies); update `:84` to name `step.targets` for batched verbs beside `step.roots`; rewrite `:3`, `:15`, `:41`, `:46`, `:67`, `:107`, `:130` to ruling 34 ("asks its caller" / `contracts_need_approval`).
- `documentation/reference/glossary.md` and `glossary.json`: update **Policy** (`:205-223`, types `Policy`, `Decision`), **Step** (`:278-288`, types `Step`, `Mutation`, `Line`), and remove "a person" from **Interrupt** (`:133-147`) and **Job** (`:151-157`) per ruling 34.

## Earlier decisions this reverses

- **Decision record 084 ("The gate order is the execution policy", retired at `3667fec2^`):** pins 1 and 3 bind; pin 4 is amended because host policies may refuse a step; pin 9 is amended by adding `ErrorKind.policy_denied`.
- **Roadmap story H3, criterion 1:** `policy=hook` becomes `policies=[...]` of `@policy` `async` functions; `CallDescription` becomes the 26 step classes; `cli` passes each invoked verb rather than a static parse; `Decision` is two-valued (`allow`/`deny`) with asking deferred to `interrupt`.
- **This spec's 2026-12-06 draft:** settles choice 19 decisively on mount-narrowed plans (decision 9); drops the 8th call site for chained `glob`/`grep` over `observations` (removed on `dev@4cfbc4a`); replaces `Result`/`Observation`/`ExecResult`/`exec_result` with `Outcome`/`Rows`/`Run`/`run_of` and `targets`; updates counts from 25/15/31 to 26/16/32 for `ChmodStep`; drops `MODULE_LINE_BASELINE` (removed by PR #128); drops `_HOST_ERROR` edit (already handled by prefix fallback in `invocation.py`); adds `scripts/docs_export.py` default normalization.

## Not checked

- No implementation code in `src/` or `tests/` was written or run; `scripts/docs.sh check` was not run against real edited pages (only against a synthetic package in [probes/output.md](probes/output.md) section 3).
- Postgres was not run locally; `admits` statement counts are SQLite's from 3A.1.

## Choices to confirm

1. **Multi-mount partial proof refusal (former Choice 19, now Decision 9).** Taken: narrow the plan per mount, keeping refused mounts' proof refusals in their plan slots and showing policies only the admitted mounts' part of `call` in caller order. Proven in [probes/output.md](probes/output.md) section 1 to preserve exact no-policy parity with zero extra pass on the common path. The other viable side refuses the whole step when any mount refuses, breaking no-policy parity.
2. **Prove rights before asking policies vs only when a policy denies.** Taken: before (decision 8), keeping unauthorized changes out of stateful or slow policies at ~4 reads per covered `write`; reversible inside `_admit`.
3. **Prove rights before read policies?** Taken: no (would run every guarded read twice).
4. **Is `cli` itself a step?** Taken: no (decision 4); each verb a line invokes is a step with `via=Line(...)`.
5. **Default policy timeout.** Taken: 10.0 seconds (`POLICY_TIMEOUT_SECONDS`), overridable per policy via `@policy(timeout=...)`.
6. **One error kind (`vfs.permission_denied.policy`) for denials and policy failures vs two.** Taken: one, distinguished by `data["failed"]`.
7. **May a policy call its own kernel as a non-system authority?** Taken: no (decision 16); `Authority.system()` only.
8. **Ask every matching policy even after one denies?** Taken: yes (decision 12), returning every reason at once.
9. **Exact `Decision` type vs subclasses in `judge`, and no reason on `Decision.allow()`.** Taken: exact `type(result) is Decision` and `reason is None` on allow (additive to relax later).
10. **Reject membership-only policy annotations (`AddMemberStep | RemoveMemberStep`) at decoration time?** Taken: yes (decision 5), since no policy is ever shown those steps.
11. **Normalize `param(...)` / row-factory defaults in `scripts/docs_export.py` for exported `Step` subclasses?** Taken: yes (decision 17), so published API pages show clean Python defaults instead of internal helper calls.
12. **Keyed resend ordering (former Choice 18).** Decided in [3A.4](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md), stacked right after this spec.

## One line

A host's `@policy` `async` functions judge each verb call they are typed for as a frozen step after the kernel's gate and (for the 16 `Mutation` verbs) after lock-free per-mount `admits` proofs that narrow multi-mount batches to admitted mounts; denials and policy failures fail closed under `vfs.permission_denied.policy`, `Authority.system()` is exempt, and any call no policy denies answers identically to no-policy execution.
