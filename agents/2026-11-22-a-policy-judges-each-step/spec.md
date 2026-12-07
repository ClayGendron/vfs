# A policy allows or denies each step before it runs

A draft, first written on 2026-11-22, rewritten on 2026-12-06 to the rulings of 2026-12-05 and 2026-12-06, amended the same day to answer its first review (`reviews/2026-12-06-spec-review.md`), and cut the same day to answer its second (`reviews/2026-12-06-spec-review-2.md`, verdict "Not yet", three Medium and five Low findings). **It needs a fresh review before it is built**: decision 9, what the caller is answered when a proof refuses, is an open design problem written as choice 19 with a recommended side, and nothing below depends on the side but decision 9 and its tests. Nothing in it is built.

The second review found three changes in one pull request (its M3). They are now three specs, built in this order:

1. `agents/2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md` (**the judgement spec**): each mutating verb's rights judgement as one function, `SupportsAdmits` and `admits`. It changes no answer.
2. `agents/2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md` (**the step-class spec**): `steps.py`, the 25 classes and `PARAMS` built from them. It changes no behaviour.
3. This spec: a policy that allows or denies each step, built after both.

It is written against the tree this lane is built on: `dev` at `57c61c88`, with the rename of `run` to `exec` (built on `run-is-renamed-exec-and-takes-words-and-input` at `1a0691a3`), the request key (`request-key-is-an-argument-of-every-keyed-verb-at-the-router`, its spec at `67a17301`, its code possibly still in build), and the two specs above merged into it. Every `path:line` below is read on `dev` at `57c61c88`; the merges move lines of `src/vfs/base.py`, so each call site is also named by the check it follows. It serves roadmap story H3, criterion 1, under gate b ("Human in the loop", `context/standards/roadmap.md:77`, `:336`). It is the first of the jobs chain that `agents/2026-11-22-the-specs-for-jobs-and-sessions/overview.md` maps: this spec, then the job spec, then the line-replay spec. **Decision and test numbers were changed by the cut**; "Old numbers, and the reviews" maps every number both reviews and the other specs cite to where it now lives. The probes are under `probes/`, each with its output beside it.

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
result = await fs.delete("/contracts/acme.md", authority=scout)
# result.success is False; one error of kind vfs.permission_denied.policy that names the policy and its reason
```

How it is seen: the refusal's kind, its words and the counts of policy calls, rights proofs and dispatches in the tests below.

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| The judgement spec | specified 2026-12-06, not reviewed; built before this | `SupportsAdmits` and `DatabaseStorage.admits`, which answer with the verb's own rights judgement and every refusal that can share its answer, in the verb's order (its decisions 1 and 6); `admits` on `RecorderStorage` (its decision 8); the costs of a proof (its Cost). |
| The step-class spec | specified 2026-12-06, not reviewed; built before this | `steps.py`: `Step`, `Mutation`, the 25 classes, `STEPS`, `param`, the field types of each kind (its decision 4), the field `roots` on the three scope verbs, `AUTHORITY_ROW` and `REQUEST_KEY_ROW`, the `vfs.steps` rung; no step carries `request_key` (its decision 6). |
| The rename of `run` to `exec`, `agents/2026-12-06-run-is-renamed-exec-and-takes-words-and-input/spec.md` | built on its branch at `1a0691a3` | The verb `exec(path, args=(), *, arguments=None, stdin=None, cwd="/", env=None, authority=None)`, `EXEC_OPS == {"exec"}`, the check of `cwd` before `_route_single` (its decision 6), and `ExecResult` with its lift `exec_result` and `exit_status` (its decisions 10, 12 and 13). |
| The request key, `agents/2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router/spec.md` | specified, reviewed "Fit to build" | `KEYED_OPS`; the replay check after the vid check and before dispatch (its decision 7). |
| The vid, `src/vfs/vid.py` | built on `dev` | `if_vid` and `if_vids`, with the mark `ABSENT` (`src/vfs/vid.py:33`). |
| The kernel store, `src/vfs/kernel_store/` | built on `dev` | Nothing. This spec writes no record (`agents/2026-11-22-the-kernel-keeps-records-of-its-own/spec.md`, decision 21). |
| The rights question `holds`, `src/vfs/storage/protocol.py:549-567` | built on `dev` | The rule for a storage that keeps grants and cannot answer (`src/vfs/mounts.py:375-397`). |
| The cancellation rule, `documentation/maintainers/cancellation.md` | built on `dev` | A call cancelled while a policy is asked has reached no storage. |
| The synchronous face, `src/vfs/sync.py` | built on `dev` | One loop on one thread; a call runs in a copy of its caller's context (`src/vfs/sync.py:96-100`); a verb called from the loop thread is refused `invalid` (`:746-753`). |
| The shell, `src/vfs/shell/host.py` | built on `dev` | Each command a line runs calls public verbs as the line's authority, and a refused verb becomes a host error by the exact kind (`:113-121`, `:617-627`). |

**The rulings this spec is written to.**

| Ruling, of `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md` | What it does here |
|---|---|
| 3: only a session is guarded, by `write_guard`; `strict=` is gone; a bare `fs.cli` line is not guarded | A line made through `fs.cli` reaches the public verbs through the plain kernel, and each verb it makes is a step (decision 4). `strict` is named nowhere. A session's own policies are a short spec (decision 17). |
| 7: a call whose authority names no person is never interrupted | No policy can ask anything in this spec. Decision 15 says what the rule means for a policy; the asking spec builds it (decision 17). |
| 34: vfs is a kernel and not a central authority; a step that needs approval asks its caller | The words of this spec and of the pages it changes say that a policy allows or denies, and that a policy that needs an answer will ask its caller (decision 11, and "What the docs must say"). |
| 35: `Authority.of` means the subjects began the action; `Authority.on_behalf_of` means an agent or something else began it | A policy reads which from `step.authority` (decision 2). |
| 47 to 52: the verb that runs a thing is `exec` | `ExecStep`, for the verb `exec` (decision 2). Host tools are out of scope. |
| 62 and 69: a policy stays an `async` function and awaits the free function `interrupt` | Decision 5 refuses a policy that is not `async`. `interrupt` is not built here (decision 17). |
| 74: a module's line count is an indicator and not a force | The entry of `src/vfs/base.py` in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:31`) rises in the same commit (Scope). |

**What later specs take from this one, and where it is.**

| Spec | What it takes | Where |
|---|---|---|
| The job spec, `agents/2026-11-22-a-job-is-interrupted-and-resumed/spec.md` | The step classes, `judge` and `Verdict`, `Decision`, the kind `vfs.permission_denied.policy`, `decisions.within`, the system authority's exemption | The step-class spec; here, decisions 4, 11 to 13 and 15 |
| The same | A stop outcome of `judge`, `Decision.answered`, `Refusal.answered`, `to_payload`, `from_payload`, `canonical`, `parameters()`, `guarded`, `fs._chosen`, `policies.review` | `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md` |
| The line-replay spec, `agents/2026-11-22-an-interrupted-line-replays-its-replies/spec.md` | `Line`, `decisions.in_line`, `via`, and a row of `WORDED_REFUSALS` for the new kind | Here, decisions 4 and 13 |
| The session spec, `agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md` | A handle's own policies | `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md` |
| The rewind spec, `agents/2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md` | `RewindStep`, `STEP_CLASSES`, `fs._ask` and `fs._proof` | `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md` |
| The cross-mount copy spec, `agents/2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md` | `CopyStep`, its `paths` and `subtree`, the call site in `_route_two_path`, `admits` | The step-class spec; here, decisions 2 and 8; the judgement spec |
| The `exec` spec, `agents/2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md` | `ExecStep` | The step-class spec; here, decision 2 |

## Terms

- **Verb.** One of the 25 operations in `Op` (`src/vfs/ops.py:38-64`), such as `edit`.
- **Step.** One verb call about to run, with the arguments the kernel has checked, as a typed value that cannot be changed.
- **Step class.** The Python class of the steps of one verb, such as `EditStep`, written by the step-class spec.
- **Group.** A base class that several step classes share. `Mutation` is the one group: the 15 verbs of `WRITE_GATED_OPS`.
- **Policy.** An `async` function the host writes and marks with `@policy`. It takes a step and returns a decision.
- **Decision.** What a policy returns: allow, or deny with a reason.
- **Registry.** The ordered collection of policies a file system holds.
- **Call site.** The one place in a verb's path through the kernel where its policies are asked.
- **Gate.** The checks the kernel makes with no storage: the arguments (`_gate_params`, `src/vfs/base.py:2845-2858`), the path, the mount's capabilities, the reserved paths and the permission maps (`_gate_entry`, `:2860-2911`).
- **Rights proof.** One call of a storage's `admits`, which runs a verb's rights judgement and nothing after it (the judgement spec).
- **Plan.** The mounts a route is about to call, each with the keyword arguments its storage will be sent.
- **Fail closed.** A guard that breaks refuses. Fail open is the opposite.
- **The system authority.** `Authority.system()`, the caller that stands for the host's own code (`src/vfs/authority.py:234-237`).
- **Line.** One call of `cli`: a line of bash whose every file access is a call of a public verb.
- **Judging coroutine.** The one coroutine that asks every policy typed for a step and reports what they decided (decision 12).
- **Statement.** A SQL statement other than `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`, and the statistics statements a storage runs on its own.

## What the code does today

| Fact | How it is known |
|---|---|
| No `@policy`, no `Decision` and no `policies=` argument exist in `src/`. | EXECUTED: a search of `src/vfs` for each name finds none. |
| Every public verb calls `_gate_params` first with every argument it was given; a wrong argument is refused `invalid` before anything else. The kernel's gate does not know who is calling. | READ, `src/vfs/base.py:1033-1046` (write) and each verb; `:2846-2853`. |
| A call over several mounts is sent to each at once and the answers are folded by `Result.merge`, which keeps every mount's rows and every mount's errors. So a `write` over two mounts, refused on one by the caller's rights, lands its entries on the other and answers both. | READ, `src/vfs/base.py:2658-2671`, `src/vfs/results/envelope.py:381-409`. |
| On SQLite a mutating verb holds the database's one writer lock from its first read to its commit. | READ, `backend.py:1418-1427`. |
| A one-file `write` issues 9 statements as the system authority and 15 as a named caller whose rights are cached; its judgement alone, in a read session, 4 `SELECT`s at 1 to 10,000 new paths. | EXECUTED, `probes/statements.out`. |
| A read's rights are a filter over rows, applied as the storage answers; a row the caller may not see is `not_found`. | READ, `backend.py:1242-1311`. |
| `cli` is not an op. Each request of a line is answered by one public verb, called with the line's authority. A line never runs as the system authority. | READ, `src/vfs/ops.py:15-19`, `src/vfs/shell/host.py:240-242`, `:593-627`. |
| The line `cat /a; echo x > /b; rm /c` makes seven calls of public verbs: `stat`, `read`, `stat`, `stat`, `write`, `stat`, `delete`. `echo hi` makes none. `cat /missing \|\| echo fallback` makes `stat` and `read`, exits 0 and keeps one warning. | EXECUTED, `probes/line_calls.out`. |
| A chained `glob` or `grep` calls the kernel's own public `stat` or `read` for a fact a row lacks. The chained `glob` takes its wall deadline before it reads its rows. | READ, `src/vfs/chain.py:101`, `:152`; `src/vfs/base.py:1502`. |
| A batch argument is made a list once, by the verb or its route, so a generator is read once. | READ, `src/vfs/base.py:1946-1957` and its callers. |
| An error kind degrades to its parent by its dotted prefix for the exception a caller raises; the shell maps a refusal to a host error by the exact kind. | READ, `src/vfs/result_errors.py:359`, `src/vfs/exceptions.py:89-100`, `src/vfs/shell/host.py:113-121`, `:627`. |
| An `Entry` and an `Edge` accept assignment after construction; an `Observation` and an `EditOperation` refuse it. | EXECUTED, `probes/table.out`. |
| The storage is handed values the kernel made: a copy of each entry (`entry.without_mount`, `src/vfs/base.py:2648`) and a new `Edge` for each edge (`:2727`). | READ. |
| `add_member` and `remove_member` refuse every caller but the system authority. | READ, `rights.py:1450-1452`. |
| Under `asyncio.timeout`, a coroutine that waits past the limit raises `TimeoutError`; one that holds the loop past the limit and returns raises nothing and `expired()` is false; one that catches the cancellation and returns raises nothing and `expired()` is true; a cancel from the caller reaches the caller as `CancelledError`. | EXECUTED, `probes/timeouts.out`. |
| `src/vfs/base.py` is 3,222 lines, its exact entry in the size list. | READ, `tests/lint/allowlist.py:31`. |
| Only `vfs.deadline` and the renderers read the monotonic clock, and a lint test holds it. | READ, `tests/lint/test_code_shape.py` (`CLOCK_READERS`). |

## The problem

A host has no way to put a rule of its own in front of a verb. Access rules say who may do what. They cannot say "no delete under `/contracts` this week", or "an agent may not touch `/finance`".

Three things stood in the way. The first two are the other two specs'. A verb's arguments were described only as rows, which the step-class spec makes typed classes. There was no way to know a change's answer on rights without making it, which the judgement spec makes `admits`. The third is this spec's: **a guard written by a host can break.** The Cedar study ran a guard that raised an error, and the engine skipped it and allowed the request (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/cedar.md`, section B). A Python function has no proof that it cannot raise, nor that it returns what it should.

And one constraint binds where the policy runs. On SQLite a host's function run inside a verb's transaction holds the one writer lock while it runs; at the reference deployment's peak of about 20 calls a second, a function that took one second would stall about 20 callers. So a policy runs before the storage is asked to act, and a change's rights are proven by a read that has ended.

## Decisions

### 1. A step, a policy and a decision are values about one call, and add no primitive

Article 1 of the constitution allows five first-class things, and requires each to have a path. A step has no path. It is a value the kernel builds about a call and drops when the call ends, as an `Authority` is. A policy is code the host holds, and it is not stored. A decision is a return value. This spec stores nothing: it adds no table, no column and no record, on any engine.

The other articles, as touched. Article 2: a policy's refusal is a `Result`, of a kind in the family "the caller is known and may not" (decision 13). Article 4: the kernel asks a storage that keeps grants for `admits`, and refuses out loud where it is missing (decision 10). Article 5: nothing here writes, and a call cancelled while a policy is asked has dispatched nothing.

Reason: the overview rules that a session, a turn and a job are records and not primitives, and the things in this spec are not even records.

### 2. Every step carries `verb`, `paths`, `subtree`, `authority`, `via` and `touches`

The step-class spec writes the 25 classes and their fields. This spec adds to `Step` what a policy reads beside them. Every class is `kw_only`, so each is added to `Step` alone and no subclass's source changes.

| Attribute | Type | What it holds |
|---|---|---|
| `verb` | `str` | The verb's name, one of `Op`, set on the class by the step-class spec. |
| `paths` | `tuple[Path, ...]` | Every path the step acts on, as the kernel sees it, in the order named, with nothing removed. A field with `init=False`, set in `__post_init__`. |
| `subtree` | `bool` | Whether the step acts on everything beneath its paths. A field with `init=False`. |
| `authority` | `Authority` | The caller, as the kernel resolves it: the `authority` given, else the kernel's `default_authority`, else the anonymous caller (`caller_for`, `src/vfs/authority.py:336-353`). Never `None`. A keyword-only field. |
| `via` | `Line \| None` | The line that made the step, or `None` for a direct call (decision 4). A keyword-only field, default `None`. |
| `touches(path)` | `bool` | Whether the step reaches `path`. |

| Verbs | `paths` |
|---|---|
| `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `traverse` | `path`, or the path of each row in `observations` |
| `tree`, `destroy`, `mkdir`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `path` |
| `write` | The path of each entry. In the single form, `path`. |
| `move`, `copy` | For each pair, its source and then its destination |
| `mkedge`, `rmedge` | For each edge, its source and then its target. In the single form, `source` and `target`. |
| `glob`, `grep`, `search` | Each of `roots`, or the path of each row in `observations`. With neither, `/` alone, because the call reaches every mount. |

Two path fields are not in `paths`: `after`, the cursor of a listing, which says where a page resumes, and `exec`'s `cwd`, which says where a relative word resolves. Neither is a thing the step acts on: a policy that guarded `/finance` would otherwise judge every `exec` run from `/finance` as a change to it. A policy that cares reads `step.cwd`.

| `subtree` is true | `subtree` is false |
|---|---|
| `delete` with `cascade`, which is its default; `restore`; `destroy`; `move`; `copy`; `grant`, `revoke`, `set_posture`; `ls`, `tree`; `glob`, `grep`, `search` over roots or over nothing | `read`, `stat`, `write`, `edit`, `mkdir`, `mkedge`, `rmedge`, `traverse`, `exec`, `grants`, `add_member`, `remove_member`; `delete` without `cascade`; `glob`, `grep`, `search` over rows in hand |

`touches(path)` is true in two cases.

1. A path the step names is `path`, or lies beneath it.
2. `subtree` is true, and `path` lies beneath a path the step names.

`path` is checked by `resolve_path`. A string that is not an absolute path raises `ValueError`, which fails the policy closed (decision 14). `/contracts2` is not beneath `/contracts`: the test is on whole segments. `touches("/")` is true for every step.

A graph walk follows edges to wherever they lead inside its mount, and `touches` cannot know where. `TraverseStep` names its starting paths only, and a policy that guards reads by path treats a `TraverseStep` by its type. A `destroy` names a path of the trash view; a policy that guards a folder sees a `DestroyStep` by its type, since the trash path is not beneath the folder.

**`ExecStep`.** It gains the property `tool`, the last segment of `path`. Its `stdin` is held by reference and never shown in `repr`: a policy may need to read the input it judges ("no input that holds a card number"), bytes cannot be changed, so holding the reference costs nothing, and holding the length alone would hide from a policy the one argument it cannot get back any other way. `None` and `b""` stay apart, as the verb keeps them. A policy's refusal of an `exec` is a plain `Result`, which each face lifts with `exec_result` (the `exec` spec's decision 12), so the caller reads an `ExecResult` whose `exit_code` is 126 (that spec's decision 13).

**Who began the call (ruling 35).** A policy reads it from `step.authority`. A call made with `Authority.of(p)` has `p` as its one subject and as its actor: the subject began it. A call made with `Authority.on_behalf_of(subjects, actor=a)` was begun by `a`, an agent or a service, for those subjects. Over MCP every tool call is on behalf of its subjects. No attribute is added: `authority.actor` and `authority.subjects` already say it (`src/vfs/authority.py:206-232`).

**`repr`.** `Step.__repr__` is the class name, the first path, the number of paths and the caller's actor kind, as `EditStep(/contracts/acme.md, 1 path, user)`. A policy that logs a step logs no content, no input and no environment.

**Exports.** `Step`, `Mutation`, `Line` and the 25 classes are exported from `vfs` by name: 28 names, with their page (What the docs must say).

Reason for `subtree` as a public attribute: the kernel holds the fact for the permission maps (`reaches_beneath`, `src/vfs/permissions.py:278-287`), `touches` needs it, and "a recursive delete needs a rule" is one a host will write. Where the kernel's fact and this one differ, this one is the wider: a `restore` and a `destroy` reach everything beneath a deleted directory, and a listing names what is beneath its path. A guard that sees too much is the safe error.

### 3. A step is built after every check the kernel makes by itself, only when a policy will see it, and it cannot be rebound

- **When.** At the call site of decision 8, after the gate has passed, and only when a policy is typed for the verb, no policy of this kernel is being consulted, the call is not inside `within`, and the caller is not the system authority.
- **From what.** Each public verb gathers its arguments, `authority` among them, in one dictionary, `call`, which it passes to `_gate_params` as it passes its arguments today, and to its route as the keyword `call`. A list made from a batch argument the caller passed is stored back in `call` as that list before the call site, so a generator the route has used up is never read a second time: `entries` in `_route_entry_batch`, `observations` where `_observation_rows` makes them, `edits` in `edit`, `moves` and `copies` as the `TwoPathOperation` list `_route_pairs` makes, and `edges` in `_route_edge_batch`. **Only the caller's own batch arguments are stored back.** The `[entry]` a single `write` makes, the edit `edit` makes from `old` and `new`, the pair a single `move` or `copy` makes and the edge a single `mkedge` or `rmedge` makes are not, so the step keeps the form the caller used.
- **How.** `steps.build(op, call, *, authority, via)` takes the class from `STEPS`, converts each value by the table below, computes `paths` and `subtree`, and builds the step. It drops `request_key` and `authority` from `call`. It runs no check of the gate's again: every value it reads has passed it, and a path that resolved for the route resolves for the step.
- **As the caller gave the call.** An `edit` given `old` and `new` has those two and `edits` is `None`. A `write` given `path` and `content` has those and `entries` is `None`.
- **Frozen.** Every class is `frozen=True`. An `Observation` and an `EditOperation` refuse assignment too; `arguments`, `env` and a `vids` mapping are read-only views.
- **Two models in a step can be changed in place.** An `Entry` and an `Edge` accept assignment (EXECUTED, `probes/table.out`). A policy that assigns to one changes the caller's own object. It does not change what this call hands its storage, because the kernel made the storage's copies before the call site (`src/vfs/base.py:2648`, `:2727`). Freezing the two models is a change of its own: a probe of the draft found that freezing `Entry` by configuration alone breaks its construction, since its validators assign fields.
- **No body is copied.** A `WriteStep` holds the caller's `Entry` objects by reference, and an `ExecStep` the caller's `stdin` bytes.

| Kind of the field's row | What `build` puts in the field |
|---|---|
| `path` | The canonical `Path` the argument resolves to, by `resolve_path`, which is pure and gives the same form with or without its `mutation` flag (`src/vfs/paths.py:400-435`); `exec`'s `cwd` resolved as the verb resolves it before routing |
| `str`, `int`, `bool`, `bytes` | The value as given; `bytes` by reference |
| `dict`, `str_map`, `vids` | A read-only view, `types.MappingProxyType`, of the mapping given |
| `vid` | The value as given |
| `str_seq` | A tuple; each scope root resolved as a path is |
| `str_set` | A frozenset |
| `range` | A `ByteRange` |
| `entries`, `observations`, `edits`, `edges` | A tuple of the very objects the verb made its list of |
| `pairs` | A tuple of the `TwoPathOperation` pairs the route made |

A step for a 10,000-entry write is a tuple of 10,000 references for `entries` and one for `paths`, with no statement and no copy of an entry. `touches` reads `paths` in order and stops at the first that matches.

Reason: a policy that reads an attribute must be able to trust it, so the step is built from what the gate admitted, in canonical form. Building it only when a policy will see it is what makes a file system with no policy pay nothing.

### 4. `via` is the line that made the step, and the line itself is not a step

```python
@dataclass(frozen=True, slots=True)
class Line:
    text: str    # the line as cli was given it
    cwd: str     # the directory the line started in
```

- **Each verb a line makes is a step.** A `cat` is a `StatStep` and a `ReadStep`. A redirect is a `WriteStep`. An `rm` is a `DeleteStep`. Each has `via` set to the `Line`. A step of a direct call has `via` of `None`. The line `cat /a; echo x > /b; rm /c` makes four `StatStep`s, one `ReadStep`, one `WriteStep` and one `DeleteStep` (EXECUTED, `probes/line_calls.out`).
- **The line itself is shown to no policy.** There is no step class for `cli`, and no policy is asked before a line starts. A line that makes no verb, such as `echo hi`, reaches no policy.
- **A verb's own inner calls are part of its step.** A chained `glob` or `grep` calls the kernel's public `stat` or `read` for a fact a row lacks (`src/vfs/chain.py:101`, `:152`). Those calls are shown to no policy. The outer step names the same rows in `paths`.
- **A bare line and a session's line alike.** A line made through `fs.cli` reaches the public verbs through the kernel itself (ruling 3). A session that guards its writes sends its line's verbs through a router of its own, which calls the same public verbs inside the same context, so their steps carry the same `via`.

`Line` is in `src/vfs/steps.py`, beside `Step`. A new module, `src/vfs/decisions.py`, holds one context variable and the value it carries.

```python
@dataclass(frozen=True, slots=True)
class CallContext:
    via: Line | None = None                       # set by run_line for the length of the line
    consulting: frozenset[object] = frozenset()   # every kernel whose policy is being asked here
    inner: frozenset[object] = frozenset()        # every kernel whose call sites ask nothing here
```

- `decisions.in_line(line)` is a context manager that sets `via`. `run_line` (`src/vfs/shell/host.py:208`) enters `decisions.in_line(Line(line, cwd))` around the whole line.
- `decisions.within(fs)` is a context manager that adds `fs` to `inner`. The call site of a chained `glob` or `grep` enters it around its filter (`src/vfs/base.py:1506`, `:1616`).
- `decisions.consulting(fs)` adds `fs` to `consulting`, and the judging coroutine enters it around each policy (decision 16). It is not named `asking`, because the job spec's `asking(run, step, policy_name)` is entered at the same place once asking is built.
- Each context manager sets the variable and resets it by its token on the way out, whether the body returns or raises. The context is read once at each call site. A task the kernel starts inherits it, and the synchronous face runs each call in a copy of its caller's context (`src/vfs/sync.py:96-100`), so both faces carry it.
- None of the three is exported from `vfs`. `within` is a way round the policies, and no public method enters it.

The type of `via` is `Line | None` here. A tool's function will make steps of its own once host tools are built, and that spec adds its value to the type.

**The layer ladder.** `decisions.py` imports `vfs.steps`, and `LAYERS` in `tests/lint/test_code_shape.py:59-87` gains the rung `("vfs.decisions",)` just above the step-class spec's `("vfs.steps",)`. `vfs.judging` joins the rung of `vfs.params`. Nothing on a lower rung imports either.

| Is the line a step? | Verdict |
|---|---|
| Yes, a class for `cli` that policies typed `Step` see before the line starts | Rejected. A policy on a line can only read its text. Three products in the approval study say of their own rules over shell text that they are not a boundary (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/approval-modes.md`, section 3). |
| No, each verb is the step | Chosen. |

Reason: a line is many verb calls, and the gates fire on every verb a command resolves to, so no verdict is passed on the command text. Policies join those gates.

### 5. `@policy` checks the function when it is decorated, and a `Policy` that would never be asked cannot be built

`policy` is in `src/vfs/decisions.py`. It is used bare, or with keywords.

```python
@policy
async def contracts_are_frozen(step: DeleteStep | MoveStep) -> Decision: ...

@policy(name="frozen", timeout=30.0)
async def contracts_are_frozen_too(step: Mutation) -> Decision: ...
```

It returns a `Policy`, a frozen dataclass whose `__post_init__` holds every check, so `@policy` and a direct `Policy(...)` run the same ones. A `Policy` raises `TypeError`, with words that name the function and the rule, when:

- the function was not defined with `async def` (ruling 62);
- it does not take exactly one positional argument;
- the argument has no annotation, or `typing.get_type_hints` cannot resolve it;
- the annotation is neither `Step`, nor a subclass of it, nor a union whose every member is one;
- **the annotation covers no step VFS shows a policy**: `covers` is empty, as for a host's own subclass of `EditStep`, which no call site ever builds; or `covers` holds only `AddMemberStep` and `RemoveMemberStep`, the two verbs reserved to the system authority, which no policy is shown (decision 15). The words: "the policy <name> is typed for no step VFS shows a policy, so it would never be asked; type it with Step, Mutation or a class such as EditStep".

It raises `ValueError` when `name` is empty or `timeout` is not a number greater than zero. All of this happens where the function is defined, before any file system exists.

| Attribute | What it holds |
|---|---|
| `function` | The function |
| `name` | The function's `__name__`, or the `name` keyword. It is what a refusal names. |
| `timeout` | The seconds one asking may take: `POLICY_TIMEOUT_SECONDS`, which is 10.0, unless the keyword set it. |
| `covers` | A frozenset of the step classes the policy sees: every class of `STEPS` that is a subclass of a member of the annotation. Never empty, and never only the two membership classes. |

`await a_policy(step)` calls the function, so a policy is tested alone. Two `Policy` values are equal when their `function`, `name` and `timeout` are equal; `covers` follows from the function. The return annotation is not checked: what a policy returns is checked each time it is asked (decision 14).

A policy typed `Mutation` covers the two membership classes too, and is never asked about them; that is the type's reach, not a policy that would never be asked.

Reason: the Temporal study found a validator of the wrong shape that was accepted for years and never ran, so every update passed it (`agents/2026-11-22-a-job-is-interrupted-and-resumed/research/temporal.md`, section A, commit `419ee16`). A guard that silently does nothing is the worst failure a guard has, so every shape that would never be asked is refused at the first moment it can be.

### 6. The type of a policy's argument is the only thing that chooses the steps it sees

A policy is asked about a step when the step's class is in its `covers`. `Step` covers all 25 classes, `Mutation` 15, `DeleteStep | MoveStep` 2, and `Mutation | ExecStep` 16.

A registry keeps a table from each step class to the tuple of policies that cover it, in the order they were added. The table is built when the registry changes. A call looks its verb's class up once. When the tuple is empty, the call builds no step, asks no storage for a rights proof, and awaits nothing.

A policy that is not typed for a step is never called for it. No path is part of a policy's scope: a policy that cares about a folder tests `step.touches(...)` in its body.

Reason: the type is already in the source, a type checker reads it, and the choice costs one dictionary lookup. The Cedar study notes that its open-source engine evaluates every policy on every request, and that a policy for one operation should cost nothing on another (`cedar.md`, section E).

### 7. A file system keeps its policies in the order they were added, and a change is seen by the next step

```python
AsyncVirtualFileSystem(..., policies: Iterable[Policy] = ())      # and VirtualFileSystem
fs.add_policy(policy: Policy) -> None
fs.remove_policy(policy: Policy) -> None
fs.policies() -> tuple[Policy, ...]
```

- The constructor takes `policies` after `default_authority` and before `shell_budgets`, keyword-only as every argument is, and keeps them in the order given.
- `add_policy` puts a policy last. Adding a policy that is already there, equal by decision 5, changes nothing.
- `remove_policy` takes one out. Removing a policy that is not there raises `ValueError` with its name, as `list.remove` does.
- `policies()` returns them in order.
- An item that is not a `Policy`, in the constructor or `add_policy`, raises `TypeError`: "a policy is a function marked with @policy". An item whose `covers` is empty, or only the membership classes, raises the `TypeError` of decision 5; a `Policy` cannot be built so, and the registry checks again because a frozen dataclass can still be altered with `object.__setattr__`.
- Two different policies with one `name` raise `ValueError`, in the constructor or `add_policy`. A refusal names a policy by its name, and two that share it could not be told apart.
- None of the three is a coroutine, and none does I/O. They are plain methods on both faces, as `mounts()` and `capabilities()` are (`src/vfs/sync.py:254-270`); the synchronous face calls the kernel's own, with no hop to the loop. `VirtualFileSystem.wrap(fs)` keeps the registry of the kernel it wraps, since it is the same kernel.
- The names follow `documentation/maintainers/how-we-name.md`: `add` and `remove` for a thing that joins or leaves a collection the file system keeps, and a plural noun for the collection.

The registry is a frozen value, `PolicySet`, in `decisions.py`: the tuple, and the table of decision 6. A change builds a new one under a `threading.Lock` and replaces the kernel's reference in one assignment. A call reads the reference once, at its call site.

So a change made while calls run is seen by every step that reaches its call site after it. A step already being asked finishes with the policies it started with. A line asks each of its steps afresh, so a policy added in the middle of a line judges the line's later steps. Two threads that add at once both land. Each process holds its own registry, and nothing about a policy is stored.

Reason: the guide's surface is the constructor argument and two methods, and the third lists them. A copy on each change keeps the path every call takes free of a lock.

### 8. A policy is asked after the kernel's gate, after the caller's rights are proven for a change, and before any storage is asked to act

There is one call site for each shape of dispatch, and each calls one kernel method, `_admit`. It sits after the last check that can refuse the call with no storage, the request key's replay check included, and before the first call that acts on a storage.

| Shape | Verbs | Where, in `src/vfs/base.py` (lines of `dev` at `57c61c88`) |
|---|---|---|
| One path | `read`, `stat`, `ls`, `tree`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `traverse`, `exec` | `_route_single`, after the vids are routed (`:2001-2006`), the replay check the request key adds after them, and the cursor's refusal, which moves above the two dispatch branches so that one call site serves both (`:2007-2010`); before `_dispatch_read` |
| Rows in `observations` | The same verbs, and `search` over rows in hand | `_dispatch_grouped_observations`, after every group has passed the gate, the vids are routed and the replay check (`:2064-2073`), before the mounts are asked |
| A grant verb | `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `_route_grant`, after `_gate_entry` (`:2119-2121`) and the replay check, before `_dispatch_entry` (`:2124`) |
| A search of mounts | `glob`, `grep`, `search` with roots or with none | `_route_fanout`, after the plan is made (`:2185-2187`), before a call or a probe is built (`:2191`) |
| Pairs | `move`, `copy` | `_route_two_path`, after the loop over pairs, the routing of vids (`:2496-2533`) and the replay check, before the mounts are asked (`:2534`) |
| Entries | `write` | `_route_entry_batch`, after the loop over entries, the routing of vids (`:2632-2656`) and the replay check, before the mounts are asked (`:2658`) |
| Edges | `mkedge`, `rmedge` | `_route_edge_batch`, after the loop over edges (`:2711-2751`) and the replay check, before the mounts are asked (`:2753`) |
| A chained filter | `glob`, `grep` over rows in hand | In `glob` and `grep`, after the rows are checked (`:1503-1505`, `:1613-1615`), before the filter runs. In `glob` the wall deadline (`:1502`) is taken after `_admit` returns `None`, so a policy's time is not spent from the filter's budget. |

A call that names no row, such as a `write` of no entries, returns before its call site as it does today, and is no step. Three answers that need no storage still come after a call site, as they come after the gate today: a listing's hop refusal inside `_dispatch_read` (`:2974-2977`), a search whose every mount is skipped (`:2217-2218`), and for `exec` nothing, since its `cwd` check runs in the verb before `_route_single`.

```python
async def _admit(
    self, op: Op, call: Mapping[str, object], *, plan: Sequence[tuple[Mount, Mapping[str, Any]]] = ()
) -> Admitted: ...
```

`plan` is the list of mounts the route is about to call, each with the keyword arguments its storage will be sent, in the order the route dispatches and merges them. `_admit` returns an `Admitted`: either a result the verb returns as its answer, or the plan the verb dispatches, which is the plan it was given unless decision 9 narrows it. What it does, in order; the first step that answers ends it.

1. Read the call context once.
2. If this kernel is in `consulting` and the caller, resolved by `caller_for`, is not the system authority, answer the refusal of decision 16.
3. If this kernel is in `inner`, go on with the plan.
4. Look the verb's class up in the registry. If no policy is typed for it, go on with the plan.
5. Resolve the caller. If it is the system authority, go on with the plan (decision 15).
6. For a `Mutation`, ask each mount of `plan` for its rights proof, at the same time, with its keyword arguments less `request_key` (decision 10). A mount whose proof refuses is taken out of the plan, and its refusals are kept. If every mount refused, answer the kept refusals merged by `Result.merge(..., op=op)` in plan order; no policy is asked. Decision 9 says what happens when some refused and some did not.
7. Build the step (decision 3) from `call`, or for a narrowed plan from the part of `call` the remaining mounts carry (decision 9).
8. Ask the policies through the judging coroutine (decision 12). If the verdict holds a refusal, answer the result of decision 13, with nothing dispatched to any mount. Otherwise go on with the plan, and the verb merges the kept refusals of step 6 into its answer in plan order.

So for a change, the order of refusals is: a wrong argument, a wrong path, a busy mount point, an unsupported verb, a reserved path, a read-only map, a stale vid that the kernel finds, a mount that keeps no answers for a keyed call, the caller's rights and every refusal the storage gives beside them, and only then a policy. A change the caller may not make is refused in the storage's own words, and no policy is called for it.

**No transaction, connection or lock is held while a policy is asked.** The rights proof is a read that has ended. The verb's own transaction has not begun.

**The verb judges the caller's rights again**, inside its transaction, as it does today. Rights can change between the proof and the work, and the proof is never trusted in place of the verb's own judgement (the judgement spec's decision 6 says what that window can and cannot do).

| Step | Proven before its policies |
|---|---|
| Every `Mutation` | The verb's own rights judgement and every refusal that can share its answer, by the function the verb itself calls (the judgement spec, decisions 1 and 2). For `restore` and `destroy` that includes the verdicts their bodies give on the rows they read. |
| Every read, and `grants` | Nothing. A read's rights are a filter over rows, applied as the storage answers. A policy may be asked about a read whose answer is then `not_found`. |
| `exec` | Nothing. No storage that ships serves `exec`, and a storage that does judges its caller itself (the `exec` spec's decision 8); the host-tool spec states the proof for a tool. |
| A chained `glob` or `grep` | Nothing. The inner read it may make is judged by the storage as any read is. |

A refusal the body of a verb finds after its judgement is found after the policies were asked, as it is found today after the judgement: a stale vid of a `write`, `edit`, `delete` or `move`; an `edit` whose text is not found; a row a rival changed inside the window, which the body's own re-checks turn into a redrive (`admit`, `admit_passed` and `admit_targets`, `authorized.py:274-310`), after which the verb's judgement refuses; and a mapped path of a move that an earlier pair of the same call closed. None of these can share an answer with a rights refusal, so the answer is the verb's own.

| Case | What happens |
|---|---|
| Two calls at once | Each reads the registry once and builds its own step. One policy may be asked by both, interleaved on the loop, so a policy must be safe to run twice at once. No lock of VFS is held by either. |
| Two processes | Each holds its own registry and asks its own policies. Nothing is shared and nothing is stored. |
| A crash between the proof and the asking, or between the asking and the verb | Nothing has been written by the call or by this spec. There is no record to repair. |
| A cancelled call | Decision 14. Nothing has been dispatched. |
| SQLite, Postgres and the in-memory storage | The same judgement code runs on all three (the judgement spec). |
| A 10,000-entry batch | One step, one proof for each mount, one asking of each policy. Decision 3; the judgement spec's Cost. |
| The synchronous face | Decision 16. The policy runs on the facade's loop. |
| The system authority, and the anonymous caller | Decision 15. The first is shown to no policy, and the second to every one typed for its step. |

| Where the policy runs | Verdict |
|---|---|
| Inside the storage, between its rights judgement and its work | Rejected. A host function would run inside the verb's transaction. On SQLite that holds the one writer lock for as long as the function takes, and a function may take ten seconds. A lock other callers need is held for a commit and no longer. |
| Before the storage, with no proof of rights | Rejected. A policy would be shown changes that could never land. |
| Before the storage, and the rights are proven only when a policy denies | Not chosen. It issues no extra statement for a step every policy allows. It is choice 1. |
| Before the storage, after one read that runs the verb's own rights judgement | Chosen. |

Reason: the choice rests on what a policy is shown. A policy may keep state, such as a count of deletes in an hour, or call a slow service under a ten-second timeout, and both should see only steps that can land; the guide promises that a change the caller has no right to make is refused before any policy sees it. And asking, once built, must never put a question about a change that could not land: people who are asked often approve 93 to 97 percent of what they are shown (`approval-modes.md`, section 6), so such a question costs attention and buys nothing. A read that has ended is the only form of that check that holds no lock while a host's function runs.

### 9. When a proof refuses, the caller is answered as the verb would answer with no policy installed (open: choice 19)

**The requirement.** A call that a policy does not refuse is answered as it would be with no policy installed: the same rows, the same refusals in the same order. And no change ever lands on any mount without its policies asked, a stale proof included. This decision is not settled; its design is choice 19, and the spec is reviewed again before it is built.

**What the judgement spec already gives.** On one mount, a refusing proof's refusals are the verb's own, in its order (the judgement spec's decision 1: each judgement holds every refusal the verb gives up to the point where a rights refusal ends the call). So on one mount, answering the proof's refusals is answering what the verb would answer. The two can differ only as two snapshots differ: a proof that refused stale answers what the same call would have answered a moment earlier, and a proof that passed stale is followed by the verb, whose own judgement refuses.

**What remains: a change over several mounts that some refuse.** With no policy, the kernel sends each mount its part and folds the answers, so the parts the caller may make land and the others are refused, all in one answer (What the code does today). A design that refuses the whole step when one mount's proof refuses answers differently: the parts that would have landed do not. A design that lets those parts land without asking the policies breaks the second half of the requirement.

**The side recommended (choice 19, candidate 2).** The plan is narrowed. The mounts whose proofs refused are taken out and their refusals kept; the step the policies are shown is built from the part of `call` the remaining mounts carry: for `write`, the entries routed to them; for `delete`, `restore` and the other observation verbs, the rows routed to them; for `move` and `copy`, the pairs; for `mkedge` and `rmedge`, the edges; and for the single forms, which reach one mount, nothing changes. If the policies allow, the verb dispatches the narrowed plan and merges the kept refusals into its answer in plan order, which is the answer it gives with no policy installed. If they deny, the answer is the policy's refusal, and nothing is dispatched to any mount. So every change that lands was shown to the policies, as the step it is.

**What the narrowed step means to a policy.** It is the change that will be attempted, not every path the caller named. A policy that counts deletes counts the ones that can land, and a policy that guards `/contracts` is shown a step that touches `/contracts` only when that part can land. The kept refusals are not shown to it; they are the caller's rights, which a policy cannot widen.

**What the build must still show, before this decision is settled.** That `call` can be cut by mount at each of the seven routes without a second pass over a 10,000-entry batch: the routes already group by mount (`src/vfs/base.py:2632-2656` for entries), so the cut is the groups the route made. That the merge order of kept refusals and dispatched answers equals the no-policy merge order, which is the plan's order. And that the step's `paths` order, for a narrowed batch, is the caller's order less the refused parts.

### 10. The kernel asks each mount's storage for `admits`, and a storage that keeps grants and cannot answer refuses

The judgement spec builds `admits` on the storage; this spec calls it. The kernel asks through one function in `src/vfs/mounts.py` beside `rights_refusal`, `admits_refusal(mount, op, who, arguments) -> Result | None`. It calls the storage's `admits` with the resolved caller and the keyword arguments the plan holds for that mount, less `request_key`; turns a `TransportError` into `backend_unavailable` at `/` as `rights_refusal` does (`src/vfs/mounts.py:386-391`); and puts the mount's path in front of every path of a refusal with `Result.with_mount`. It returns `None` for a success.

A storage that does not have `admits`:

- If its declared capabilities hold no grant verb, it keeps no rights. `admits_refusal` returns `None` and the kernel goes on to the policies.
- If they hold a grant verb, the step is refused `unsupported`, at the mount's path, with the detail "the storage here keeps grants and cannot judge a step before a policy is asked". No policy is asked. This is the rule `rights_refusal` has for `holds` (`src/vfs/mounts.py:393-395`).

The three storages that ship are `DatabaseStorage`s, and all three have it by the judgement spec; so has `RecorderStorage`.

### 11. A `Decision` allows or denies, and nothing else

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

- `Decision.allow()` takes nothing. `Decision.deny(reason)` takes a reason, a string that is not blank.
- `__post_init__` checks every way of building one, so `Decision(allowed=..., reason=...)` written by hand meets the same rules: `allowed` that is not a `bool` raises `TypeError` (`Decision(allowed="no")` would otherwise be truthy); a denial whose reason is `None`, not a string, or blank raises `TypeError` or `ValueError`; an allowance with a reason raises `ValueError`, so a decision has exactly two shapes. Raised inside a policy, any of them fails it closed (decision 14).
- The reason is carried whole. The renderer folds its newlines, as it folds every message's (`src/vfs/results/render.py:218`).
- There is no third value. A policy that needs an answer before it decides awaits the free function `interrupt`, or `require_approval`, and returns a decision once it has the answer (ruling 69). Both are built by the asking spec with the job spec (decision 17); until then a policy allows or denies. When they are built, the question goes to the policy's caller and the caller's answer is taken: vfs serves no approval page and does not establish that a person answered (ruling 34).

`Decision` is exported from `vfs`.

Reason: Cedar's stable decision has two values, and its third outcome lives in a separate interface that has been rewritten once (`cedar.md`, sections B and F). A stop is not something a function can return and then continue from: it is an `await` that either gives the answer or ends the function.

### 12. Every policy typed for the step is asked, one after another in the order added, and the strictest answer wins

The order is the file system's policies in the order they were added. They are asked one after another: one policy has returned before the next is called. The asking is one coroutine, in a module of its own, `src/vfs/judging.py`.

```python
async def judge(step: Step, policies: Sequence[Policy]) -> Verdict: ...

@dataclass(frozen=True, slots=True)
class Refusal:
    policy: str                    # the name of the policy that denied or failed
    reason: str | None = None      # its reason, for a denial
    failed: str | None = None      # how it failed, decision 14

@dataclass(frozen=True, slots=True)
class Verdict:
    refusals: tuple[Refusal, ...] = ()   # in the order asked; empty when every policy allowed
    asked: tuple[str, ...] = ()          # the name of every policy asked, in order
```

Each asking has one of three outcomes: the policy allowed; it denied; or it failed (decision 14), which counts as a denial. A policy allowed only when it returned a value whose type is exactly `Decision` and whose `allowed is True`. After the last policy, if any denied or failed, the step is refused, and the result carries one error for each, in the order asked. Otherwise every policy allowed, and the verb runs.

Every policy is asked in every pass, whatever an earlier one decided. A caller is told every reason at once. The longest a pass can take is the sum of its policies' timeouts.

The asking spec adds a fourth outcome, a stop, and the fields that carry it, `run=` on `judge` and `stopped` and `unfit` on `Verdict`; the session's short spec adds `of_session`. Each is a field with a default, so neither changes a caller of this one. `judge` takes the policies as a sequence, and not the registry, so that a resume can pass the policies of its own process.

`judging.py` imports `vfs.steps`, `vfs.decisions`, `vfs.deadline` and `vfs.results`, and turns a verdict into the verb's result through one function, `refused(op, step, verdict) -> Result` (decision 13). The kernel calls it.

| How they are asked | Verdict |
|---|---|
| All at once, with `asyncio.gather` | Rejected. The answer would be the same, since deny beats allow in any order. The order of what the policies log and read would differ from run to run. |
| One after another, stopping at the first denial | Rejected. The guide says each step is shown to every policy typed for it, and a caller is better told every reason at once than one at a time. |
| One after another, every one | Chosen. |

Reason: the approval study found that every confusion it recorded came from an order, a priority or a pattern over shell text, and that "the strictest wins" was the one rule no source reported as confusing (`approval-modes.md`, section 3). The order is fixed in words here, before a job that depends on it is ever stored.

### 13. A denial refuses the whole step under one new kind, `vfs.permission_denied.policy`

`ErrorKind` in `src/vfs/result_errors.py` gains one member, `policy_denied`, with the value `vfs.permission_denied.policy`, under the authorization members (`:102-105`). Its row in `KIND_CONTRACTS`:

| Field | Value |
|---|---|
| Phrase | `Refused by a policy` |
| Retry class | `never` |
| Hint | `A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way.` |
| What `path` means | `the one path the refused step names; None when it names several, because the policy judged the step whole` |

`refused(op, step, verdict)` makes one error for each refusal, with `classified(ErrorKind.policy_denied, path, detail=..., data=...)` (`src/vfs/result_errors.py:545-555`).

- **Path.** The step's path when `step.paths` holds exactly one. `None` when it holds several.
- **Detail.** For a denial, the policy's reason, then ` (policy <name>)`. For a failure, the words of decision 14. The message the constructor composes is the phrase, `: `, and the detail.
- **Data.** `{"policy": <name>}`; with `"failed": <how>` for a failure; with `"paths": <how many>` when the step names several. These three are per-kind data records of the new kind, written into the docstring of `ErrorKind` with the others, unprefixed as `version` and `vid` are.
- **The result.** `ops` of the verb, no row, `success` false. Nothing was dispatched to any mount, so a step over three mounts is refused on all three. Under decision 9's recommended side, the refusals kept from mounts whose proofs refused are merged after it, in plan order. For `exec` the face lifts it to an `ExecResult` with exit status 126 (decision 2).

For a policy named `contracts_are_frozen` that returned `Decision.deny("Contracts are frozen until Friday.")` for an edit, the renderer prints (the format checked on `57c61c88` with the same detail under `permission_denied`):

```text
ERROR /contracts/acme.md: Refused by a policy: Contracts are frozen until Friday. (policy contracts_are_frozen) — A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way. (retry: never)
```

Inside a line, the verb's refusal becomes a host error as any refusal does. `_HOST_ERROR` in `src/vfs/shell/host.py:113-121` gains the new kind, mapped to `permission_denied`, so the command prints "Permission denied", exits non-zero, the line goes on to its next command, and the line's result keeps the refusal as a warning, with the reason. The line-replay spec adds the kind to its table `WORDED_REFUSALS`, so that the command prints the policy's reason in place of "Permission denied" (that spec's decision 18, which takes the place of this row once it lands).

A caller that raises on failure gets what `permission_denied` raises, by the family rule (`src/vfs/exceptions.py:89-100`).

| Kind | Verdict |
|---|---|
| `vfs.permission_denied` itself | Rejected. Its hint tells the caller to ask for access. Access is not what is missing, and a grant would not help. |
| A new top-level kind | Rejected. Article 2 of the constitution closes the taxonomy to seven families, and this refusal is of the family "the caller is known and may not". |
| A child of `vfs.interrupt` | Rejected. The job spec keeps that prefix for what a caller answered to a question. |
| `vfs.permission_denied.policy` | Chosen. A reader that does not know it falls back to `permission_denied`, which is true. |

Reason: a caller must be able to tell three things apart without reading prose: no right, a rule of the host, and an answer of "no" to a question. Each has a kind of its own, and the first two share a parent because both mean the caller may not.

### 14. A policy that raises, returns no decision or passes its timeout denies

Each asking is wrapped in `judge`. What the wrapper does with what happens:

| What the policy did | Outcome | `data["failed"]` | What is logged on the logger `vfs.decisions` |
|---|---|---|---|
| Returned a `Decision` in time | That decision | | Nothing |
| Raised an `Exception`, other than the timeout of its own scope; a `TypeError` or `ValueError` from building a wrong `Decision` among them | Failed | `"raised"` | One `ERROR` with the traceback |
| Raised `CancelledError` of its own, while its scope has not expired and the caller's task is not being cancelled (`asyncio.current_task().cancelling()` is 0) | Failed | `"raised"` | One `ERROR` |
| Returned anything whose type is not exactly `Decision`: `None`, `True`, a string, a subclass | Failed | `"returned"` | One `WARNING` with the type's name |
| Was still waiting when its timeout passed | Failed | `"timeout"` | One `WARNING` |
| Returned after its timeout, having held the loop without waiting | Failed | `"timeout"` | One `WARNING`, and once for each policy name in the process a second that says it held the event loop |
| Caught the timeout's cancellation and returned | Failed | `"timeout"` | One `WARNING` |
| Was cancelled because its caller was | `CancelledError` goes on to the caller | | Nothing |
| Raised a `BaseException` that is not an `Exception` and not its own cancellation, such as `KeyboardInterrupt` or `SystemExit` | It goes on to the caller, and nothing is dispatched | | Nothing |

- **The timeout.** `POLICY_TIMEOUT_SECONDS: Final = 10.0`, in `src/vfs/decisions.py`. A policy sets its own with `@policy(timeout=...)`. It is ten seconds because that is the wall every matching stage already runs under (`WALL_TIME_BUDGET`, `src/vfs/deadline.py:36`).
- **How it is kept.** The asking runs under `asyncio.timeout(policy.timeout)`, with a `Deadline.after(policy.timeout)` taken before it. A `TimeoutError` that leaves the scope while `expired()` is true is the timeout; one raised while it is false is the policy's own, and is `"raised"`. After the policy returns, its decision is thrown away when the scope's `expired()` is true or the `Deadline` has passed (EXECUTED, `probes/timeouts.out`: the two cases the scope does not raise for). The clock is read only through `vfs.deadline`, as the lint's `CLOCK_READERS` requires.
- **A cancel is told from a timeout, and from the policy's own,** by where it came from. The caller's cancel leaves the scope as `CancelledError` while the task's `cancelling()` count is above 0, and is raised on. Nothing has been dispatched, so the storage is whole.
- **A policy that holds the event loop** cannot be stopped. VFS runs on one loop, and a function that does not wait gives nothing else a turn: every call on that kernel waits while it runs. VFS refuses its answer when it comes and says so in the log. The guide tells a host to run such work with `asyncio.to_thread`.

A refusal's detail never holds the exception's text, which could hold a body or a secret. It is one of:

| `failed` | Detail |
|---|---|
| `"raised"` | `the policy <name> failed, so the step was refused` |
| `"returned"` | `the policy <name> returned no decision, so the step was refused` |
| `"timeout"` | `the policy <name> did not decide within <seconds> seconds, so the step was refused` |

`<seconds>` is the policy's timeout as Python's `str` of the float writes it, `10.0`. A log record names the policy and the verb, and never the step's arguments.

Reason: the Cedar probe ran a guard that raised, and the request was allowed. A guard that can be defeated by making it fail is not a guard. Each of the ways a Python function can fail to answer is therefore given the strictest answer, in the one place every asking passes through.

### 15. No policy is asked about a step of the system authority, and a call that names no person is still judged

When the caller resolves to the system authority, `_admit` goes on before it builds a step (decision 8, step 5). No policy is called, no rights proof is asked, and nothing is awaited.

- A call that names no authority runs as the kernel's `default_authority`. When that is the system authority, the call is shown to no policy. The warning the kernel logs for such a default (`src/vfs/authority.py:365-367`) reads "default_authority is the system actor, so every call that names no authority passes every rights check and is shown to no policy", and the kernel's docstring (`src/vfs/base.py:246-247`) says the same.
- A line never runs as the system authority (`src/vfs/shell/host.py:240-242`), so every step of every line is shown to its policies.
- The exemption is reached only through `Authority.system()`: the authority's constructor refuses a system actor beside subjects and a system provenance on any other actor (`src/vfs/authority.py:183-198`).
- The anonymous caller, and a service acting for itself, are not exempt. Their steps are shown to every policy typed for them, and a policy may deny them.
- **The membership verbs.** `add_member` and `remove_member` refuse every caller but the system authority (`rights.py:1450-1452`), and their proof refuses every other caller first. So no policy is ever asked about an `AddMemberStep` or a `RemoveMemberStep`, and a policy typed for those two alone is refused where it is written (decision 5).
- **Ruling 7.** A call whose authority holds no subject of kind `user` is never interrupted: once a policy can ask its caller, a policy that asks about such a call fails the step, and no job is stored. Nothing in this spec can ask, so the rule is built with asking, by the asking spec (decision 17), whose words follow the job spec's decision 30.

Reason: the system authority stands for the host's own code, which wrote the policies and can remove them. A nightly load of a million files as the system authority must not stop for a rule it is exempt from, and must not pay for one.

### 16. A policy is `async`, runs on the kernel's loop, and calls its file system only as the system authority

- **Both faces.** A policy is an `async` function whether the host uses `AsyncVirtualFileSystem` or `VirtualFileSystem`. On the synchronous face it runs on the facade's loop thread, where the kernel runs.
- **Why not a plain function.** It would run on the loop and hold up every call for as long as it took. A plain function that called back into the synchronous face would wait on the thread it is running on; the facade refuses that call `invalid` so that it does not hang (`src/vfs/sync.py:746-753`), and a policy that needs a file could never read one.
- **What it may call.** The asynchronous kernel, as the system authority: `await fs.read(path, authority=Authority.system())`. That call is shown to no policy, by decision 15, so a policy cannot ask itself.
- **What is refused.** While a policy of a kernel is being consulted, a verb called on that kernel as any other authority is refused `invalid`, with the detail `a policy calls its file system as the system authority; this call named another`, at `_admit`'s step 2. `cli` called there is refused the same way, by a check at the top of `cli`, whatever its authority. The policy receives a failed result, as any caller would. The mark is a set of kernels, so a policy of one kernel that calls a second, whose policy calls the first as a named caller, is refused too.
- **Another kernel is its own business.** A policy of one file system may call a second as any caller. The second asks its own policies.
- **A host that holds only the synchronous face** builds the kernel first, wraps it with `VirtualFileSystem.wrap(kernel)`, and gives its policies the kernel.

| What a policy may call | Verdict |
|---|---|
| Nothing | Rejected. A rule such as "deny while `/freeze` exists" needs one read. |
| Anything, with its inner steps shown to no policy | Rejected. That is a second exemption beside the system authority's, and a way round every other policy. |
| Anything, judged like any call | Rejected. A policy typed `Step` that reads a file as a named caller asks itself about that read, without end, until its timeout. |
| Its own file system, as the system authority only | Chosen. |

Reason: one exemption is easier to reason about than two, and the system authority is the one that already exists.

### 17. Policies are the third of three pull requests, and four parts that only other specs use are specs of their own

| Part | Where it is built | Built with |
|---|---|---|
| Each mutating verb's judgement as one function, `SupportsAdmits` and `admits` | The judgement spec | Alone, first or second |
| The step classes and `PARAMS` built from them | The step-class spec | Alone, after the `exec` rename and the request key, first or second |
| `@policy`, `Decision`, the registry, the call sites, `_admit`, `admits_refusal`, what a step adds to the classes, `build`, the kind, failing closed, the system authority's exemption, `via`, `within`, the exports and the pages | This spec | After both |
| Asking: the stop outcome, `Decision.answered`, `Refusal.answered`, the swallowed stop, ruling 7 for a policy, `to_payload`, `from_payload`, `canonical`, `parameters()`, `guarded`, `fs._chosen`, `policies.review`, and the rule that a resumed step is a new pass and an answer nobody asks for again never runs the step | `agents/2026-12-06-a-policy-may-ask-its-caller-and-a-call-that-names-no-person-fails-instead/spec.md` | The job spec's third landing |
| A session's own policies, asked after the file system's and able only to add | `agents/2026-12-06-a-sessions-own-policies-are-asked-after-the-file-systems-and-can-only-add/spec.md` | The session spec's handle, whichever is built second |
| A step that is no verb, `RewindStep` and `STEP_CLASSES`, `fs._ask`, `fs._proof` and the mark `proving` | `agents/2026-12-06-a-step-that-is-no-verb-is-judged-once-and-a-rights-proof-can-be-asked-alone/spec.md` | The rewind spec |

Reason: each part is built with the code that first calls it, or, for the first two, is called at once by the code it changes (the verbs call their judgements; the gate reads the table built). Each part added later is a field with a default, a new member or a new class, so none changes what this spec builds.

## Cost

Costed against the reference deployment in `AGENTS.md`. Statement counts were run on SQLite (`probes/statements.out`; the judgement spec's `probes/restore_statements.out`).

**What one verb call pays.**

| Case | Awaits added | Statements added | Objects built |
|---|---|---|---|
| No policy, or none typed for this verb | 0 | 0 | 0; one context read and one dictionary lookup |
| A policy is typed for the verb, and the caller is the system authority | 0 | 0 | 0; the same, and one call of `caller_for` |
| A policy is typed for a read or an `exec`, another caller | One for each policy | 0 | One step |
| A policy is typed for a change, another caller | One for the proof of each mount, one for each policy | The judgement's reads for each mount the step reaches: 4 for a write by a named caller with cached rights | One step |

**Per verb call, about 150,000 a day.** About three calls in four are reads. With policies typed `Mutation`, a read adds no statement, no await and no object. That is a counted test.

**Per change made by a caller who is not the system authority.** About one agent call in four changes something: about 37,500 a day. Daytime machine writes made as a named service are covered changes too: up to about 45,000 a day of the organic writes. With one `Mutation` policy installed, each adds its judgement's reads, 4 for a write: about 330,000 statements a day, and about 20 to 30 a second at peak. A one-file write by a named caller goes from 15 statements to 19. On SQLite the proof is a read on the same file. On Postgres each proof is its own read session: a pool checkout, `BEGIN`, the reads and its end, about six round trips for each covered change. No row is written, and no lock is taken.

**A refused restore.** A restore refused because the caller may not see its rows reads about 4 statements for each target, in the proof as in the verb (the judgement spec's Cost, EXECUTED: 11 at 1 target, 47 at 10, 407 at 100). A refusing proof ends the call, so the verb's copy is not run after it, and the call costs what it costs today. A restore that passes reads 5 to 6 statements in its proof at 1 to 100 targets, run again by the verb.

**Per file write, about 1,050,000 a day.** A million of those are the nightly batch. Run as the system authority it is shown to no policy and adds nothing. Run as a named service, each 10,000-file batch is one step: one proof of 4 statements for each mount, and one asking of each policy. A hundred batches a night add about 400 statements.

**Per index visit, about 11,000,000 a day.** Nothing. An index pass and a rebuild are the storage's own work and make no step.

**Per batch.** One step, whatever its size. A write's, edit's, delete's, move's and copy's proof reads are chunked by `membership_budget`, as the verb's are, so none grows with the batch: 4 at 10, 1,000 and 10,000 paths for a write. A restore's proof grows with the number of targets refused for a hidden row and of deleted directories the caller does not hold whole, as the verb's own judgement does today; no bound is claimed for it, and the future direction is the judgement spec's.

**Per corpus.** Nothing.

**Per lock.** None is taken and none is held. The proof is a plain read, which waits on no writer on Postgres and on a SQLite file. No transaction is open while a policy is asked.

**What is not bounded by VFS.** A policy's own work. A policy that waits is ended at its timeout. A policy that holds the loop for a second stalls about 20 calls at the peak hour, and nothing in the process can stop it. A step with `n` policies can take the sum of their timeouts.

**Memory.** A registry is one tuple and one table of at most 25 keys. A step for 10,000 entries is two tuples of 10,000 references for the length of the call.

## Left as it is

- **A rights proof before a read's policies.** A policy typed for reads is asked before the storage has filtered the read. Proving a read first would run the read twice.
- **A path as part of a policy's scope.** A scope of paths on `@policy` would let the kernel skip the rights proof for a change outside them. With one policy typed `Mutation`, every change by a caller who is not the system authority pays the judgement's reads, wherever it is.
- **A group for the reads, and a step for the line.**
- **`Entry` and `Edge` stay changeable in place.**
- **The management methods** (`add_mount`, `remove_mount`, `update_mount`, `install_extensions`, `locate`, `locate_edge`, `close`) are not verbs and make no step. A mount change is judged by `holds` as today.
- **`exec`.** `ExecStep` and its call site exist. No storage that ships serves it. The host-tool spec states how a tool's rights are proven, and adds a `via` for a step a tool's function makes.
- **A keyed resend.** A call sent again with its `request_key` is judged by the policies and proven again before the storage can return its stored answer. The case cannot arise until a storage declares `replay`, which the stored-answer spec does (the request-key spec's "177-3", its decision 2); a keyed call to any other mount is refused `unsupported` before `_admit`. The choice is written as `agents/2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md`, which is decided before the stored-answer spec is built, and which lists a fourth choice that sending `admits` no `request_key` closes: the storage's `admits` answering from a stored answer under the key.
- **A policy on a mount.** A policy belongs to a file system. A mount has its permission map.

## Tests

Each is written and seen failing before the code. Counts are of calls to a spied function, of dispatches recorded by `RecorderStorage` (`tests/support/base_doubles.py:32`), or of statements recorded by a `before_cursor_execute` listener with statistics statements left out as `tests/support/cursor_contract.py:56-69` leaves them out. Never of time.

`tests/test_steps.py`, which the step-class spec makes:

- `test_an_exec_step_holds_its_arguments`: `exec("/tools/t", ["a"], stdin=b"x", cwd="/work", env={"K": "v"})` gives `paths == (Path("/tools/t"),)`, `touches("/work")` false, `cwd == Path("/work")`, `tool == "t"`, `step.stdin is` the caller's bytes, `env` a read-only view that raises `TypeError` on assignment, `subtree` false; `stdin=None` and `stdin=b""` give steps that differ.
- `test_a_built_step_is_frozen`: assigning each of `paths`, `subtree`, `authority` and `via` raises `FrozenInstanceError`; assigning an item of an `ExecStep`'s `arguments` raises `TypeError`.
- `test_paths_and_subtree_of_each_verb`: one case for each of the 25 classes and each form a verb takes, asserting `paths` and `subtree` against the two tables of decision 2; a `LsStep` with `after` does not hold `after` in `paths`.
- `test_a_single_form_keeps_its_form`: a single `write`, an `edit` with `old` and `new`, a single `move` and a single `mkedge` each give a step whose batch field is `None`; the same verbs given a generator give a step whose batch field holds every item.
- `test_touches`: a path at, inside, beside (`/contracts2`) and above the one asked; a cascade delete of `/legal` touches `/legal/contracts`; a delete of `/legal` with `cascade=False` does not; an unscoped `grep` touches every path; a string that is no path raises `ValueError`.
- `test_a_ten_thousand_entry_step_copies_no_entry`: `step.entries[i] is entries[i]` for all 10,000, `len(step.paths)` is 10,000, and a spy on `Entry.model_copy` counts 0.
- `test_a_steps_repr_holds_no_body`: the `repr` of a `WriteStep` whose content is a marker string, and of an `ExecStep` whose `stdin` and `env` hold the marker, does not hold the marker, and is `WriteStep(/a.md, 1 path, user)` for a one-file write by a user.

`tests/test_package.py::test_the_policy_names_are_exported`: the 28 names of decision 2, `policy`, `Policy` and `Decision` are in `vfs.__all__`, 31 names.

`tests/test_decisions.py` (new):

- `test_policy_refuses_a_wrong_function`: eight cases, each raising `TypeError` with no file system made: not `async`; no argument; two arguments; no annotation; an annotation that is no step; an annotation that cannot be resolved; a host's subclass of `EditStep`, whose `covers` would be empty; `AddMemberStep | RemoveMemberStep`.
- `test_a_policy_built_directly_meets_the_same_checks`: `Policy(function=f, name="p", timeout=10.0)` with each of the eight functions raises as `@policy` does.
- `test_policy_refuses_a_wrong_keyword`: an empty `name`, a `timeout` of zero, a `timeout` that is no number: each `ValueError`.
- `test_the_annotation_sets_what_a_policy_covers`: `Step` covers 25, `Mutation` 15, `DeleteStep | MoveStep` 2, `Mutation | ExecStep` 16, `AddMemberStep | EditStep` 2.
- `test_a_decision_has_two_shapes`: `allow()` and `deny("r")` build; `deny("")` and `deny("  ")` raise `ValueError`; `deny(None)` raises `TypeError`; `Decision(allowed="no")` and `Decision(allowed=1)` raise `TypeError`; `Decision(allowed=False)` raises; `Decision(allowed=True, reason="r")` raises `ValueError`.
- `test_the_registry_keeps_its_order`, `test_adding_a_policy_twice_is_one_policy`, `test_two_policies_with_one_name_are_refused` (constructor and `add_policy`), `test_removing_a_policy_that_is_absent_raises`, `test_an_unmarked_function_is_refused`.
- `test_a_policy_whose_covers_was_emptied_is_refused_when_added`: a `Policy` whose `covers` is set empty, and one set to the two membership classes, with `object.__setattr__`, are refused `TypeError` by `add_policy` and the constructor; the registry holds 0.
- `test_two_threads_that_add_both_land`: 2 threads, 100 policies each, 200 in the registry, and a spy on the registry's lock counts 200 acquisitions.
- `test_the_context_marks_reset_when_their_body_raises`: `in_line`, `within` and `consulting` each leave the context as they found it after a body that raises.

`tests/test_judging.py` (new), with no file system:

- `test_every_policy_is_asked_in_the_order_added`: four policies, the second and third deny: the recorded order is 1, 2, 3, 4; the verdict holds two refusals in that order and `asked` holds four names.
- `test_a_policy_that_raises_refuses`: `failed` is `"raised"`; one `ERROR` record on `vfs.decisions`; the refusal does not hold the exception's text.
- `test_a_policy_that_builds_a_wrong_decision_refuses`: a policy that returns `Decision(allowed="yes")` is `"raised"`, and the policies after it are still called.
- `test_a_policy_that_raises_its_own_timeout_error_has_raised`: a policy that raises `TimeoutError` before its scope expires is `"raised"`, not `"timeout"`.
- `test_a_policy_that_raises_its_own_cancellation_has_raised`: a policy that raises `asyncio.CancelledError` while nobody cancels its task is `"raised"`, one `ERROR`, and the caller receives a verdict, not `CancelledError`.
- `test_a_policy_that_returns_no_decision_refuses`: five cases, `None`, `True`, a string, a dictionary and an instance of a subclass of `Decision`, each `"returned"` with one `WARNING`.
- `test_a_policy_past_its_timeout_refuses`: `@policy(timeout=0.01)` that awaits an event nobody sets: `"timeout"`. The outcome is asserted and no time is.
- `test_a_policy_that_holds_the_loop_past_its_timeout_refuses`: the clock that `vfs.deadline` reads is patched to jump while the policy runs: one refusal, two `WARNING` records; a second such asking of the same policy logs one.
- `test_a_policy_that_swallows_its_timeout_refuses`: a policy that catches `BaseException` and returns `Decision.allow()`: `"timeout"`.
- `test_a_cancel_reaches_the_caller`: the task is cancelled while the policy waits: `CancelledError`, and the verdict is never made.
- `test_a_keyboard_interrupt_reaches_the_caller`: a policy that raises `KeyboardInterrupt`: it propagates, and the policies after it are called 0 times.

`tests/base/test_policies.py` (new), on `RecorderStorage` unless a count of statements or a database storage is named:

- `test_a_read_adds_nothing_under_mutation_policies`: for each of the 8 read verbs, `grants` and `exec`, with one `Mutation` policy: the policy is called 0 times, `admits` 0 times, `steps.build` 0 times (a spy); and on a SQLite file a `read` and a `ls` issue the statements they issue with no policy.
- `test_a_policy_that_is_not_typed_for_the_step_is_not_called`: policies typed `DeleteStep`, `MoveStep` and `Mutation`, one `edit`: calls 0, 0 and 1.
- `test_a_step_the_gate_refuses_reaches_no_policy`: ten cases: a wrong argument, a path that does not resolve, a reserved path, a read-only map, a masked verb, a busy mount point, a pair that crosses mounts, a closed kernel, a stale vid the kernel finds, and a keyed call at a mount that keeps no answers. In each the policy is called 0 times and `admits` 0 times.
- `test_a_change_the_caller_may_not_make_reaches_no_policy`: on the in-memory storage with a posture of `none` and a named caller with no grant, for all 15 mutating verbs, `restore` and `destroy` included (a file deleted by the system authority first; `destroy` at its trash path and at the head): the refusal is the storage's own kind, the policy is called 0 times, and 0 `INSERT`, `UPDATE` or `DELETE` statements run.
- `test_a_restore_and_a_destroy_are_proven_whole`: the twelve cases of `probes/restore_and_destroy.out`, each with a policy typed `Mutation` that allows: wherever the verb refuses, the policy is called 0 times and the refusal is the verb's; wherever it succeeds, the policy is called once.
- `test_a_call_answers_alike_with_and_without_an_allowing_policy`: on the in-memory storage, for every case of the judgement spec's agreement test, the call is made twice on equal state, once with no policy and once with one allowing `Mutation` policy: `success`, the rows, and each error's kind, path and severity, in order, are equal. The cases include the two-row `restore` of one refused row and one stale `if_vids` key in both orders, `destroy("/work/a.md")`, and a `write` of one bodiless entry at a path the caller may not write.
- `test_a_change_over_two_mounts_refused_on_one_answers_as_without_a_policy`: two in-memory mounts, a named caller who may write under the first and not the second, one `write` of two entries, one on each, with one allowing `Mutation` policy: the answer equals the answer with no policy (one row and one `permission_denied`, in plan order); the policy is called once, with a step whose `paths` is the first mount's entry alone; the second mount's storage receives 0 `write` dispatches. The same for `delete` over `observations`, `mkedge` over edges and `move` over pairs. With a denying policy: 0 dispatches on either mount, and the answer holds the policy's refusal and the second mount's `permission_denied`. Built only on the side choice 19 takes.
- `test_a_stale_proof_never_lands_a_change_unasked`: a `RecorderStorage` double whose `admits` answers success and whose `edit` refuses `permission_denied`, as after a revoke inside the window: the policy is called once, the answer is the storage's refusal. A double whose `admits` refuses and whose `edit` would succeed, as after a grant inside the window: the policy is called 0 times, the `edit` is dispatched 0 times, and the answer is the proof's refusal.
- `test_a_read_is_shown_to_its_policy_before_it_is_filtered`: a policy typed `ReadStep` is called once for a read of a path the caller's rights hide, `admits` 0 times, and the result is `not_found`.
- `test_a_matched_change_adds_the_judgements_reads_and_no_more`: on a SQLite file, a one-file `write` by a named caller with cached rights and one allowing `Mutation` policy issues the statements of the same write with no policy plus 4 `SELECT`s.
- `test_a_ten_thousand_entry_write_is_one_step`: the policy is called once, `admits` once for each of 2 mounts, and on a SQLite file `admits` issues the statements it issues for a 10-entry write. Marked `slow`.
- `test_a_generator_of_entries_is_read_once`: a `write` given a generator of 100 entries under a `Mutation` policy: the step holds 100 entries and the storage receives 100.
- `test_a_storage_that_keeps_grants_and_cannot_judge_refuses`: a double that declares `grant` and has no `admits`: the step is `unsupported` at the mount's path and the policy is called 0 times. A double that declares no grant verb and has no `admits`: the policy is called once.
- `test_the_request_key_never_reaches_the_proof_or_the_policy`: a keyed `write` at a mount whose double declares `replay`: `admits` receives no `request_key` keyword, and the step the policy is given has no attribute `request_key`.
- `test_a_denial_refuses_the_whole_step`: a `write` over two mounts the caller may write to, denied: 0 dispatches on either; one error of kind `vfs.permission_denied.policy`; `path` is `None`; `data` is `{"policy": "frozen", "paths": 2}`; the message is the phrase, the reason and the name.
- `test_a_denied_exec_is_an_exec_result`: a policy typed `ExecStep` that denies: the answer of `exec` is an `ExecResult`, `exit_code` 126, one error of the new kind, 0 dispatches.
- `test_a_failed_policy_refuses_with_its_words`: a policy that raises, over a one-path `edit`: one error at that path, `data` `{"policy": ..., "failed": "raised"}`, the detail of decision 14, 0 dispatches.
- `test_a_cancelled_call_cancels_its_policy`: the call's task is cancelled while the policy waits: `CancelledError`, 0 dispatches.
- `test_the_system_authority_is_shown_to_no_policy`: all 25 verbs as the system authority, with a policy typed `Step` that denies: 0 calls of the policy, 0 of `admits`. The same with `default_authority` the system authority and no `authority` argument; the warning the constructor logs holds "and is shown to no policy".
- `test_the_anonymous_caller_and_a_service_are_shown_to_policies`: the anonymous caller and `Authority.of(Principal("etl", kind="service"))`: 1 call each.
- `test_a_membership_change_is_shown_to_no_policy`: `add_member` and `remove_member` by a named caller and by the anonymous caller under a `Mutation` policy: refused by the storage, the policy called 0 times; by the system authority: the policy called 0 times.
- `test_a_registry_change_is_seen_by_the_next_step`: a policy added between two calls is called 0 and then 1 times; a policy added while another call waits inside a policy is not asked about that call.
- `test_a_policy_reads_its_file_system_as_the_system_authority`: inside a policy, a `read` as the system authority succeeds and asks 0 policies; a `read` as a named caller is `invalid` with the words of decision 16; a `cli` is refused the same way; a `write` to a second kernel as a named caller lands.
- `test_two_kernels_cannot_ask_each_other_as_named_callers`: a policy of A calls B as a named caller, and B's policy calls A as a named caller: the call into A is `invalid` with the words of decision 16.
- `test_a_chained_grep_is_one_step`: a `grep` over rows in hand that must read a body, with a policy typed `Step`: 1 call, of a `GrepStep`, and 0 of a `ReadStep`.
- `test_a_chained_globs_deadline_is_taken_after_its_policy`: spies on `Deadline.after` and on the policy record their order: the policy first, then one `Deadline.after(WALL_TIME_BUDGET)`.

`tests/shell/test_host.py`:

- `test_each_verb_of_a_line_is_a_step_with_via`: `cat /a; echo x > /b; rm /c` with a recording policy typed `Step`: seven steps, four `StatStep`, one `ReadStep`, one `WriteStep` and one `DeleteStep`, each with `via` equal to `Line(text, "/")`. A policy typed `Mutation` is called twice. A direct call has `via` of `None`.
- `test_a_line_is_shown_to_no_policy_itself`: `echo hi` calls the policy 0 times.
- `test_a_denied_step_fails_as_a_command`: `cat /contracts/a || echo fallback` under a policy that denies reads under `/contracts`: standard output is `fallback`, standard error holds `Permission denied`, the exit status is 0, and the result holds one warning of the new kind.

`tests/test_sync.py`:

- `test_the_policy_methods_have_plain_twins`: `add_policy`, `remove_policy` and `policies` have twins on `VirtualFileSystem` with the same signatures, and the constructor takes `policies`.
- `test_a_policy_runs_on_the_facades_loop`: the thread's name inside the policy is `LOOP_THREAD_NAME`.
- `test_a_policy_that_calls_the_synchronous_face_is_refused_not_hung`: the policy gets an `invalid` result.

`tests/results/test_result_laws.py` round-trips the new kind; `tests/results/test_render.py` pins the line of decision 13 exactly. `tests/test_ops.py`'s surface test still holds, since the three new methods are no coroutines. The lint's ladder holds with the `vfs.decisions` rung.

## Scope

One pull request, built after the judgement spec and the step-class spec have landed, on a tree that holds the `exec` rename and the request key. In:

- `src/vfs/steps.py`: on `Step`, the fields `authority` and `via`, the computed `paths` and `subtree`, `touches`, `__repr__`; `tool` on `ExecStep`; `Line`; `build`.
- `src/vfs/decisions.py` (new): `policy`, `Policy`, `Decision`, `PolicySet`, `POLICY_TIMEOUT_SECONDS`, `CallContext`, `in_line`, `within`, `consulting`.
- `src/vfs/judging.py` (new): `judge`, `Refusal`, `Verdict`, `refused`.
- `src/vfs/base.py`: the constructor argument, the three methods, `call` from each public verb to its route, the eight call sites, `_admit` and `Admitted`, the narrowed plan of decision 9 on the side choice 19 takes, the refusal at the top of `cli`, `within` around the chained filters, the chained `glob`'s deadline after its call site, and the docstring's words.
- `src/vfs/mounts.py`: `admits_refusal`.
- `src/vfs/sync.py`: the argument and three plain twins.
- `src/vfs/shell/host.py`: `run_line` enters `in_line`; one row of `_HOST_ERROR`.
- `src/vfs/result_errors.py`: the kind, its row and its data records.
- `src/vfs/authority.py`: the warning's words.
- `src/vfs/__init__.py`: 31 names.
- `tests/lint/test_code_shape.py`: the `vfs.decisions` rung, and `vfs.judging` on the params rung.
- `tests/lint/allowlist.py`: the entry of `src/vfs/base.py` raised to its new exact count, by ruling 74, in the same commit. The kernel grows by its call sites, `_admit`, the narrowed plan and three short methods, about 200 lines. `steps.py`, `decisions.py` and `judging.py` are expected under the 1,000-line ceiling; one that is over takes an entry by the same ruling.
- The tests named above, and the pages under "What the docs must say".

The local gate, for the build: the test files named above, `uv run ruff check`, `uv run ruff format --check` and `uv run ty check` over the files changed, and `uv run pytest tests/lint -q`. `scripts/docs.sh check` runs in the pull request's `Docs site` workflow.

Out:

- Everything under "Left as it is".
- The judgement spec and the step-class spec, and the three parts of decision 17's table that are other short specs.
- The job, `interrupt`, `require_approval`, `resume` and `holds_all`, which are the job spec's.
- A line that replays and `WORDED_REFUSALS`, which are the line-replay spec's.
- The rename of `run` to `exec` and the request key themselves.
- Host tools, which are the host-tool spec's.

## What the docs must say

- A policy is a function the host writes. It is shown each step it is typed for, before the step runs, and allows it or denies it with a reason.
- The type of the argument chooses the steps. `Mutation` is every change, a change of rights included. A policy typed `Mutation` costs nothing on a read. A policy typed for no step VFS shows a policy is refused where it is written.
- A policy can only narrow. For a change, VFS proves the caller may make it first, with the same judgement the change itself makes, and a change the caller may not make is refused before any policy is called, with the answer it would have had with no policy. A read is filtered by the caller's rights when it is answered.
- Every policy typed for a step is asked, in the order added. One denial refuses the step. The caller reads every reason.
- A policy that raises, returns anything but a `Decision`, or passes its timeout denies. The timeout is ten seconds, and `@policy(timeout=...)` changes it.
- The system authority is shown to no policy. A policy reads its file system as the system authority. The membership verbs are the system authority's alone, so no policy is shown them.
- A policy tells who began a call from `step.authority`: `Authority.of` for a call its subject began, `Authority.on_behalf_of` for one an agent began for its subjects, which every call over MCP is.
- No page says that a policy or VFS asks a person (ruling 34). Where a page names asking, it says that a policy will be able to ask its caller for an answer, and that VFS takes the caller's answer.

Pages:

- `documentation/reference/python-api/steps.md`, new: `Step`, `Mutation`, `Line` and the 25 classes, each by its `::: vfs.<Name>` line, as `documentation/reference/python-api/errors.md` does.
- `documentation/reference/python-api/policies.md`, new: `policy`, `Policy` and `Decision`, the same way, with a short example of the outcome above.
- `documentation/reference/python-api/index.md`: two sections, "Steps" and "Policies", each name linked to its page.
- `documentation/navigation.json`: the two pages after `/reference/python-api/sessions`.
- The docstrings of `AsyncVirtualFileSystem` and `VirtualFileSystem`: the `policies` argument and the three methods; of `ErrorKind`: the new kind and its data records; of `Step`: the core attributes.
- `documentation/reference/planned-api/policies-and-steps.md`, brought to ruling 34 line by line:
  - The banner says that writing a policy, `Decision`, giving a file system its policies, the step classes, when a policy is asked and the refusals are built and documented under the reference's Python API, and that `step.parameters()`, `step.to_payload()`, `RewindStep`, `policies.review`, a session's policies and asking are designed and not yet built.
  - `:3`, "The policy allows the step, denies it, or asks for a person", reads "The policy allows the step, denies it, or asks its caller for an answer".
  - `:15` and `:46`, the example's name `contracts_need_a_person`, reads `contracts_need_approval`.
  - `:41`, "A policy that needs a person awaits `interrupt` or `require_approval`", reads "A policy that needs an answer before it decides awaits `interrupt` or `require_approval`, which ask its caller".
  - `:67`, "It asks for a person's approval before any change under one of its paths", reads "It asks its caller for approval before any change under one of its paths".
  - `:107`, "So what it asks a person, and whether it asks", reads "So what it asks its caller, and whether it asks".
  - `:130`, "A "no" from a person, given through `require_approval`", reads "A "no" given in answer to `require_approval`".
- `documentation/reference/glossary.md` and `glossary.json`, brought to ruling 34:
  - **Policy**: the types `Policy` and `Decision`; its table's third row (`:133`) reads "Ask its caller | The step stops until the caller answers, as an [interrupt](#interrupt); this part is not yet built"; `:135` reads "For example, one policy can let an agent edit any file and ask its caller for approval before an edit under `/contracts`"; "the three answers" in the paragraph on a policy that breaks reads "a `Decision`"; the last paragraph reads "Allowing and denying are built. Asking the caller is designed and not yet built: [Policies and Steps](planned-api/policies-and-steps.md) has its details." Its `glossary.json` summary reads "A rule the application writes as a function, which sees each step before it runs and allows it, denies it, or asks its caller."
  - **Step**: the types `Step`, `Mutation` and one class for each verb; its last paragraph reads "The step is built for every verb. A rewind as one step is designed and not yet built."
  - **Interrupt** (`:55`, `:61`, `:63`, `:65`, `:67`): "a question that a person must answer" reads "a question the caller must answer"; "needs a person's say" reads "needs approval"; "in words a person can read" reads "in words the caller can show"; "if the person says yes" reads "if the answer is yes"; "The application shows these to a person in whatever way it likes ... VFS does not ask the person and does not wait for them. When the person answers" reads "The caller answers in whatever way it likes, such as by showing these to a person in a chat window, an email or a ticket. VFS does not ask anyone, does not wait, and does not establish who answered. When an answer comes"; "a step that needs a person" reads "a step that needs approval". Its `glossary.json` summary reads "A question a stopped job needs its caller to answer, with a message, the form of the answer, and a preview of the change."
  - **Job** (`:75`, `:77`): "stop and ask a person something" reads "stop and ask its caller something"; "the person's answer" reads "the answer"; "so the person may answer hours later" reads "so the answer may come hours later". Its `glossary.json` summary reads "One piece of work a caller asks of VFS, saved only when it stops to ask its caller and carried on with the answer."
  - The words of the Interrupt and Job entries are the job spec's to own; this pull request changes only what ruling 34 retires.
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` is the job spec's to change, title included; this spec changes nothing in it.

## Earlier decisions this reverses

The decision records were retired on 2026-10-30 and are read from git history at `3667fec2^`, under `context/decisions/`. Each is named by its title.

- **"The gate order is the execution policy" (the record numbered 084).** Pin 1, the gates fire on every verb a command resolves to and no verdict is passed on the command text, binds, and decision 4 rests on it. It gains one gate at the end of its order: capability, grammar, permission, the caller's rights, and then the host's policies. Pin 3, a line never runs as the system actor, binds, and decision 15 rests on it. Pin 4, "no `ask` inside vfs", is amended in its second sentence: VFS no longer only allows or classifies, because a host's policy may refuse a step. Pin 9, the classified refusals need no new kind, is amended: one kind is added.
- **"The session law" (063).** Rule 2, rights are re-derived on every call, binds: nothing a policy decided is kept between two calls. Rule 6, the system actor is the one marked exception, binds, and decision 15 is that exception.
- **Roadmap story H3, criterion 1.** Reversed in four points. `VirtualFileSystem(policy=hook)` with one callable, sync or async, becomes `policies=[...]`, a list of `async` functions marked `@policy`. `CallDescription` becomes the step classes. For `cli` the hook was to be given the static parse of the line: it is given nothing for the line, and each verb as a step. The hook's three returns, `allow`, `deny(kind, message)` and `pending(reason)`, become a `Decision` of two values, and a denial names no kind of its own; the stop is the asking spec's. One sentence of the criterion is kept: the hook runs after the gate and before storage, and a call the gate would refuse never reaches it, counted.
- **Roadmap story H1, criterion 1.** Its line on pin 1, "the hook judges the static parse, never the command text, and may only deny or suspend, never widen", holds with "each verb the line makes" in place of "the static parse".
- **The draft "a call is interrupted and the host asks" of 2026-11-21.** Its decision 17, a run of a tool reaches the policy as `call.op == "run"`, becomes `ExecStep`. Its `strictest` is not built.
- **The approval study's recommendation** of `policy="review"` as a string and of `policies.strictest(...)` is not taken.
- **This spec's own draft of 2026-11-22.** Its three landings became one pull request and three short specs, and are now three pull requests and three short specs. `sweep` and `SweepStep` read `destroy` and `DestroyStep`, as `agents/2026-11-24-a-deleted-row-gives-up-its-path/spec.md` asked. Its `CallContext` had `policies`, an `Asking` value and `proving`; the first and last are the short specs', and the mark of the kernels being asked is `consulting`, a set. Its `steps.py` wrote the payload and the canonical form; they are the asking spec's.
- **This spec's first pass of 2026-12-06.** `RunStep` became `ExecStep`. `admits` ran each verb's gate; it now runs each verb's whole rights judgement, which is the judgement spec's.
- **This spec's second pass of 2026-12-06.** `_admit` answered the proofs' refusals whenever any mount refused, which refused the whole step over several mounts; decision 9 now holds the requirement that the answer equals the no-policy answer. The step classes and the storage's judgements left this spec for their own.

## Old numbers, and the reviews

The decision and test numbers both reviews cite are those of `519f749e`. Where each now lives: "A" is the judgement spec, "B" the step-class spec, "C" this spec.

| Before the cut | Now |
|---|---|
| Decision 1, no primitive | C1 |
| Decision 2, one class for each verb, `param`, the table built, the call rows, the field types, `roots`, `ExecStep`'s fields, `request_key` off the step | B1 to B4 and B6; what a built step holds, C3; `ExecStep`'s `tool`, `stdin` by reference and `cwd` out of `paths`, C2; the 28 exports, C2 |
| Decision 2, the layer ladder | The `vfs.steps` rung, B7; the `vfs.decisions` rung and `vfs.judging`, C4 |
| Decision 3, `Step` and `Mutation` | B5 |
| Decision 4, the core attributes and `touches` | C2 |
| Decision 5, how a step is built | C3 |
| Decision 6, `via`, `Line`, `CallContext` | C4 |
| Decision 7, `@policy` | C5 |
| Decision 8, `covers` | C6 |
| Decision 9, the registry | C7 |
| Decision 10, the call sites and `_admit` | C8; when a proof refuses, C9 |
| Decision 11, `admits` and the verbs' judgements | A1 to A8; the kernel's `admits_refusal` and a storage without `admits`, C10 |
| Decision 12, `Decision` | C11 |
| Decision 13, `judge` | C12 |
| Decision 14, the kind | C13 |
| Decision 15, failing closed | C14 |
| Decision 16, a policy asked again at a resume (moved) | C17's table: the asking spec |
| Decision 17, a session's own policies (moved) | C17's table: the session short spec |
| Decision 18, the system authority | C15 |
| Decision 19, `async` and the system authority's calls | C16 |
| Decision 20, `policies.review` (moved) | C17's table: the asking spec |
| Decision 21, a step as JSON (moved) | C17's table: the asking spec |
| Decision 22, one pull request and the short specs | C17 |
| Decisions 23 and 24, a step that is no verb, the proof asked alone (moved) | C17's table: the rewind's short spec |
| Choices 1 to 15 | C choices 1 to 15 |
| Choices 16 and 17 | B choices 1 and 2 |
| Choices 18, 19 and 20 | A choices 1, 2 and 3 |
| Choices 21, 22 and 23 | C choices 16, 17 and 18 |
| `test_every_op_has_one_step_class`, `test_mutation_is_the_write_gated_ops`, `test_no_step_class_has_a_call_row_as_a_field`, `test_the_scope_of_a_search_keeps_its_parameter_name` | B, the same names |
| `test_the_table_is_built_from_the_step_classes` | B: `test_the_table_built_equals_the_frozen_table`, `test_params_py_writes_no_row`, `test_the_call_rows_close_each_verb` |
| `test_a_step_is_frozen` | B for each class's fields; C: `test_a_built_step_is_frozen` |
| `test_admits_agrees_with_each_verb_on_rights`, `test_admits_changes_nothing`, `test_admits_for_a_write_issues_four_reads`, `test_a_destroy_at_the_head_refuses_before_it_purges`, `test_a_restore_plan_and_the_verb_agree` | A, the same names |
| `test_a_stale_proof_never_lands_a_change` | C: `test_a_stale_proof_never_lands_a_change_unasked` |
| Every other test | C, the same name |

| Finding | Where it is met |
|---|---|
| First review H1 | A1 to A4, and A's agreement test; here C8's proof table and `test_a_restore_and_a_destroy_are_proven_whole` |
| First review H2 | B3, B4, B6 and B's rule for merged code that differs; C2 |
| First review M1 | C5, C7, C11, C12 and C14, with their tests |
| First review M2 | A5 and A6 |
| First review M3 | What the docs must say |
| First review L1 to L9 | L1: C8's chained-filter row and `test_a_chained_globs_deadline_is_taken_after_its_policy`. L2: C3 and `test_a_single_form_keeps_its_form`. L3: C15's citation, A2's grant row. L4: C4, `consulting`. L5: Cost. L6: C8's reason. L7: `test_two_threads_that_add_both_land`. L8: C17. L9: C14's table and its test. |
| Second review M1 | On one mount, closed by A1's contract and A's added agreement cases. What remains, the answer when a proof refuses on some mounts and a stale proof, is C9, the open choice 19, and the tests `test_a_call_answers_alike_with_and_without_an_allowing_policy`, `test_a_change_over_two_mounts_refused_on_one_answers_as_without_a_policy` and `test_a_stale_proof_never_lands_a_change_unasked`. |
| Second review M2 | A's Cost and its counted test; here Cost, "A refused restore" and "Per batch" |
| Second review M3 | The cut into A, B and C; C17 |
| Second review L1 | C5 and C15; A's agreement test of 13 verbs by 4 callers and 2 by 3; `test_a_membership_change_is_shown_to_no_policy` |
| Second review L2 | A4 |
| Second review L3 | B's opening paragraph and its rule for merged code that differs |
| Second review L4 | Left as it is, "A keyed resend"; the keyed-resend short spec's "When it must be decided" and its fourth choice |
| Second review L5 | A7 |

## Not checked

- No test was written or run, and the suite was not run.
- The merged tree. The request key's code may not exist yet; its rows and its replay check are read from its spec.
- Postgres. No server was run. The statement counts are SQLite's.
- That each of the seven routes can cut `call` by mount for decision 9's narrowed step without a second pass over a batch. The routes group by mount (READ, `src/vfs/base.py:2632-2656` for entries); the cut was not written.
- That every public verb's route can take `call` and store its batch lists back as decision 3 says. Read for the eight routes; not built.
- The line counts `steps.py`, `decisions.py` and `judging.py` will reach.
- The docs export's handling of 28 `:::` lines on one page; the largest reference page holds 10 today (EXECUTED by the first review).

## Choices to confirm

1. **Are a caller's rights proven before a policy is called, or only when a policy denies?** Taken: before, by decision 8. It costs the judgement's reads for each covered change, 4 for a write, about 330,000 a day at the reference deployment; it keeps a policy from seeing steps that cannot land. Reversible: the proof is one step of `_admit`.
2. **Is a read proven before its policies?** Taken: no. Proving it first runs every such read twice.
3. **Is the line itself shown to policies?** Taken: no, by decision 4.
4. **The timeout of a policy.** Taken: 10 seconds, changed for one policy by `@policy(timeout=...)`.
5. **One kind for a denial and for a policy that failed, or two?** Taken: one, `vfs.permission_denied.policy`, with `data["failed"]` telling them apart.
6. **May a policy call its file system as a caller other than the system authority?** Taken: no, by decision 16.
7. **Are `Entry` and `Edge` frozen?** Taken: not by this spec; it needs a spec of its own, which changes the validators of `Entry`.
8. **Does every policy see a step that an earlier one denied?** Taken: yes, and the caller reads every reason.
9. **Are a caller's rights proven again before the policies of a resume?** Moved with asking to its short spec, where the job spec's choice 15 takes the same side, no.
10. **Does a command a policy denied print the policy's reason, or "Permission denied"?** Settled by the line-replay spec's decision 18; until it lands the command prints "Permission denied" by the row of decision 13.
11. **What a step's path fields hold.** Taken: the canonical `Path` each argument resolves to.
12. **`Policy` equality.** Taken: equal `function`, `name` and `timeout`.
13. **Where the build-time checks of a step stop.** Taken: `steps.build` runs no check the gate ran.
14. **Is `exec`'s `cwd` in `paths`?** Taken: no; it names where a relative word resolves, and a policy reads `step.cwd`.
15. **Does an `ExecStep` hold its `stdin` bytes, or their length?** Taken: the bytes, by reference, never in `repr`.
16. **May a `Decision` that allows carry a reason?** Taken: no, so a decision has exactly two shapes; admitting one later is additive.
17. **What `judge` accepts as a decision.** Taken: a value whose type is exactly `Decision`; a subclass fails as `"returned"`.
18. **A keyed resend after a policy began to deny.** Not taken here; its own short spec, decided before the stored-answer spec is built.
19. **What the caller is answered when a proof refuses, and how no change lands unasked (decision 9). Open; this spec is reviewed again before it is built.** The requirement: a call no policy refuses answers as it would with no policy installed, refusals in their order, and no change lands on any mount without its policies asked, a stale proof included. On one mount the judgement spec's contract meets it. The candidates for a change over several mounts that some proofs refuse:
    1. **Refuse the whole step.** Any mount's refusal is the answer, merged in plan order, and nothing is dispatched. Simple, and no change lands unasked; but the parts the caller may make do not land, where with no policy they would, so the answer differs. Fails the first half of the requirement.
    2. **Narrow the plan, and show the policies the part that can land.** Recommended. The refused mounts' refusals are kept; the step is built from the part of `call` the other mounts carry; if the policies allow, those mounts are dispatched and the kept refusals merged in plan order, which is the no-policy answer; if they deny, nothing is dispatched. It meets both halves: every change that lands was shown to the policies as the change it is. Its cost is a cut of `call` by mount at each route, which the routes' grouping already makes, and a policy is shown the part of a batch that can land rather than every path named; for a policy that guards paths or counts changes, that is the more exact step.
    3. **Run the verb with no policy whenever a proof refuses.** Rejected. The mounts whose proofs passed would land their parts unasked, and a proof that refused stale while the verb now passes would land the whole change unasked.
    4. **Show the policies the whole step even when a proof refuses.** Rejected. A policy would be shown changes that cannot land, which decision 8 exists to prevent, and a denial would hide the caller's rights refusals behind a policy's.
    5. **Not a candidate: what a stale proof does under the recommended side.** One that refused while the verb would now pass answers the refusal the same call had a moment earlier, and lands nothing; one that passed while the verb now refuses is followed by the verb, whose own judgement refuses after the policies were asked. In neither does a change land unasked.
20. **Is a policy typed only for the two membership classes refused where it is written?** Taken: yes, with decision 5's `TypeError`, since no policy is ever shown those steps. The other side accepts a policy that would never be asked, which is the failure decision 5 exists to stop.

## One line

A host's `async` function is shown each verb call it is typed for, as a typed and frozen step, after the kernel's gate and, for a change, after the caller's rights are proven by the verb's own judgement, and before anything is changed; a denial or a broken function refuses the call under `vfs.permission_denied.policy`, any other refusal answers as it would with no policy, the system authority is shown to no policy, and what the caller is answered when a proof refuses on some mounts is the one open choice, so the spec is reviewed again before it is built.
