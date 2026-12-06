# Each changing verb's rights judgement is one function, and a storage answers `admits` with it

A draft of 2026-12-06, reviewed that day with the verdict "Not yet" (`reviews/2026-12-06-spec-review.md`, one High, one Medium, five Low, each with fix text), and held: it is not built until the policy spec's choice 19 is ruled, because that choice decides what `admits` must answer, and nothing calls `admits` before the policies land. The review's High is that `move` and `copy` can refuse on rights inside their bodies, after the gate has passed, for a pair whose source holds rows an earlier pair of the same call placed, so the text below that says `admits` and the verb cannot disagree is not yet true of that case. The text below is not yet amended to the review. It is the first of three cuts of `agents/2026-11-22-a-policy-judges-each-step/spec.md` (the policy spec), made after that spec's second review (`agents/2026-11-22-a-policy-judges-each-step/reviews/2026-12-06-spec-review-2.md`, finding M3) found it three changes in one pull request. It carries the policy spec's decision 11 and the parts of its decision 10 and its tests that concern the storage, with every finding of both reviews that belongs here. It was read against `dev` at `57c61c88`, and every `path:line` below is read there. It is independent of the `exec` rename and of the request key: it touches no verb's signature and no row of the parameter table. Nothing calls `admits` in this pull request but its tests; the policy spec, cut (c), is its first caller. The probes are under `probes/` beside this file, and the policy spec's probes are cited by their path.

## The outcome wanted

A storage can be asked, before a change, whether the caller's rights would let that change through, and its answer is the answer the change itself would give.

```python
answer = await storage.admits("restore", path=Path("/work/a.md"), authority=scout)
# answer.success is False, with the very refusals storage.restore(path=..., authority=scout) would give, in order
```

No verb's answer changes. Every mutating verb of the database storage calls one judgement function where it judges rights today, and `admits` calls the same function in a read session and stops there.

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| The question `holds`, `src/vfs/storage/protocol.py:549-567`, answered by `held` (`src/vfs/storage/backends/database/rights_reads.py:45-55`) | built on `dev` | The shape: a protocol beside `SupportsHolds`, a function that takes the storage's `_gate` as `gate_for`, one read session through `_execute` (`backend.py:1388-1401`). |
| The rights gate, `WriteGate` (`rights.py:735-767`, `:892-942`) | built on `dev` | Every gate this spec gathers. |
| The bodies of `restore` and `destroy`, `trash.py:320-503`, `:719-842` | built on `dev` | The verdicts on a named caller that their gates do not give. |
| The grant verbs' shared refusal, `grant_refusal` (`rights.py:955-995`) | built on `dev` | One place to choose each grant verb's arguments. |
| The grants contract, `tests/support/grants_contract.py`, mixed into every engine leg | built on `dev` | Where the agreement test runs, on SQLite, the in-memory storage and Postgres. |

## Terms

- **Mutating verb.** One of the 15 of `WRITE_GATED_OPS` (`src/vfs/ops.py:106-112`): `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`.
- **Rights judgement.** What a mutating verb's storage method decides about its caller before it changes anything: its rights gate, and for `restore` and `destroy` the verdicts its body gives on the rows it reads.
- **Judgement function.** The one function that gives a verb's rights judgement, with every refusal the verb gives before or beside it (decision 1).
- **Prelude.** The part of a judgement that reads nothing, which the verb runs before it opens its transaction, as it does today.
- **Proof.** One call of `admits`.
- **Statement.** A SQL statement other than `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`, and the statistics statements a storage runs on its own (`ANALYZE`, reads of `sqlite_stat`).

## What the code does today

| Fact | How it is known |
|---|---|
| For 13 of the 15 mutating verbs, the rights judgement is the gate: plain reads with no lock, the transaction's first reads after its serialization point where it has one. Its refusal ends the call before anything else the body checks. | READ, `backend.py:761-766` (write), `:811-816` (edit), `:844-850` (delete, passed to `delete_rows` and run at `trash.py:181`), `:979-984` (mkdir), `:1026-1033` (mkedge), `:1056-1063` (rmedge), `:1461-1471` (move and copy, run at `topology.py:159-160`); `rights.py:1020`, `:1049`, `:1136` (the grant verbs, after the revision bump and an uncached gate, `backend.py:1348-1351`); `rights.py:1165`, `:1200`, `:1450-1458` (membership, pure, before the bump). |
| Before its gate, `write` refuses a file with no body (`writes.py:152-158`, inside `measured_entries`), an append of more than one file or of a directory, and an append with `ABSENT` (`backend.py:747-754`). | READ. |
| For `restore` the gate judges only an anonymous caller (`backend.py:880-886`). The body chooses the deleted row the caller reaches (`trash.py:374-382`), then for each target in request order gives `permit`'s verdict (`backend.py:888-916`, called at `trash.py:391-395`), else the restore ladder's verdict, else a stale-vid `conflict` (`trash.py:396-404`); the ladder's answers take the caller's hint (`trash.py:413-418`); only when nothing refused is the live row beneath a restored directory read (`trash.py:409-412`). | READ. |
| A `restore` of two rows, one the caller may not restore and one with a stale `if_vids` key, answers both refusals in request order, in either order. | EXECUTED by the second review, its `mixed_restore.py`. |
| For `destroy`, an address outside the trash view is refused `invalid` before the serialization point (`trash.py:477-478`), and the kernel does not refuse it first. The gate judges only an anonymous caller, and not at the head (`backend.py:944-951`). At a trash path the body answers `not_found` for an absent row or one the caller may not see (`trash.py:734-735`), `not_found` for a member of a deleted tree (`:736-739`), and `permission_denied` for a set with a member below `read_write` (`:742-743`). At the head it answers `permission_denied` under a posture row below `read_write` (`:485-486`), and for an expired row below `read_write` met during the purge (`:816-818`). | READ; EXECUTED, `agents/2026-11-22-a-policy-judges-each-step/probes/restore_and_destroy.out`: under posture `none`, in nine of twelve cases the verb refuses where the gate alone passes. |
| `serialize` is one locking read of the mount's lock row, the verb's first statement, inert on SQLite. | READ, `serialized.py:125-135`. |
| A one-file `write` by a named caller with cached rights issues 15 statements; its gate alone, in a read session, 4 `SELECT`s, and 4 over 10, 1,000 and 10,000 new paths. | EXECUTED, `agents/2026-11-22-a-policy-judges-each-step/probes/statements.out`, run again by the second review. |
| A `restore` by a caller holding `read_write` issues 6 statements before its first write, at 1, 10 and 100 deleted files, and 7 at 1, 10 and 100 deleted directories each holding a file. A `restore` refused for every target by a caller who may not see them issues 11 statements at 1 target, 47 at 10 and 407 at 100: 4 more for each target. | EXECUTED, `probes/restore_statements.out`. The extra four are `permit`'s per-target `missing` (`rights.py:860-872`). |
| A cached resolution is revalidated by its ids' stamps in the same session before it is used; `opening` reads no revision in an unfenced session. | READ, `rights.py:341-362`; `authorized.py:136-147`. |

## The problem

No storage can be asked what a change would answer on rights without making the change. `holds` judges a level at a path and reads no row, so it knows neither a row's owner nor its label, and it refuses a caller the owner floor lets through. Two verbs, `restore` and `destroy`, judge a named caller in their bodies, so their gates alone pass steps the verbs then refuse. The policy spec needs that question answered exactly, before a host's function is asked about a change: a proof that disagreed with its verb would show a policy steps that cannot land, or answer a caller differently when a policy is installed.

## Decisions

### 1. Each mutating verb has one judgement function, and it holds every refusal the verb gives before or beside a rights refusal, in the verb's order

A new module, `src/vfs/storage/backends/database/judgements.py`, beside `rights_reads.py`, holds one judgement function for each of the 15 mutating verbs. Each has the signature `(session, host, gate_for, who, **arguments) -> Judged`, where `gate_for` is the storage's `_gate`, as `held` takes it. `Judged` is a frozen value: `gate: WriteGate | None`, `refusals: tuple[ResultError, ...]`, and `plan: object | None`, what the verb's body goes on with.

The contract, for every verb: **the judgement's refusals are every refusal the verb's storage method gives up to the point where a rights refusal ends the call, in the verb's order.** So whenever the verb refuses within its judgement, its whole answer is the judgement's refusals, and nothing else. A refusal the verb gives only once its judgement has passed (a stale vid of a `write`, an `edit` whose text is not found, a `delete` of a directory that is not empty, a live row beneath a restored directory) is not the judgement's, since it can never stand in one answer with a rights refusal.

Where part of a judgement reads nothing and the verb gives it before its transaction today, that part is the judgement's **prelude**, a pure function beside it. The verb calls the prelude where it gives those refusals today, before its transaction, and the judgement inside it; `admits` calls both, in that order. No refusal moves from outside the verb's transaction to inside it, so no refusal that took no lock today takes one.

Reason: the second review found three verbs whose refusals before or among their rights verdicts were outside the first draft's function (`restore`'s stale vid, `destroy`'s address, `write`'s two pre-gate checks), so a proof of them would answer a refused call differently from the verb (its finding M1). The contract is stated by where a rights refusal ends the call, because that is what decides which refusals can share its answer.

### 2. Verb by verb: where the judgement is today, and what moves

| Verb | Today | Its judgement function, after the change | What `admits` returns |
|---|---|---|---|
| `write` | Before the transaction: the bodiless check inside `measured_entries` (`writes.py:152-158`) and the two append checks (`backend.py:747-754`). Inside: the rung chosen from `if_absent`, `append` and the marks (`:757-759`), then `_gate` and `targets(paths, "upsert", parents=...)` (`:761-766`). | Prelude `write_prelude(entries, if_vids, append)`: the bodiless check, split out of `measured_entries` as `bodiless_refusals(entries)`, which `measured_entries` keeps calling; then the two append checks; it returns the refusals and the rung. Judgement: `_gate` at that rung and `targets`. | The prelude's refusals, else the gate's |
| `edit` | `_gate` and `targets(..., "modify")` (`:811-816`) | The same two calls | The gate's refusals |
| `mkdir` | `_gate` and `targets([path], "create", parents=...)` (`:979-984`) | The same | The same |
| `mkedge` | `_gate`, sources as `"modify"`, targets as `"read"` (`:1026-1033`) | The same | The same |
| `rmedge` | `_gate` and the sources as `"modify"` (`:1056-1060`); then `gate.named` on the targets, which never refuses: an unnamed target takes the warning an absent one gets (`:1061-1063`, `edges.py:231-239`) | Both; the unnamed set is the plan | The sources' refusals; an unnamed target is no refusal |
| `delete` | The gate callback passed to `delete_rows` (`:844-850`), run after `serialize` (`trash.py:180-182`) | That callback, moved | Its refusals |
| `move`, `copy` | The transfer's gate callback (`:1461-1471`), run after `serialize` (`topology.py:159-160`), with `admit_destinations` | That callback, moved | Its refusals |
| `restore` | The gate's `anonymous` check (`:880-886`), and in the body the reach, `permit`, the ladder, the stale vid and the hint (`trash.py:369-419`, `backend.py:888-934`) | `restore_plan` (decision 3) | Every refusal of the plan, in request order |
| `destroy` | Before `serialize`, the address check (`trash.py:477-478`); after it, the gate's `anonymous` check (`backend.py:944-951`) and the body's verdicts (`trash.py:485-486`, `:729-745`, `:816-818`) | Prelude: the address check. Judgement: the gate and `destroy_plan` (decision 4) | The prelude's refusal, else every refusal of the plan |
| `grant`, `revoke`, `set_posture` | The revision bump and an uncached gate (`backend.py:1348-1351`), then `grant_refusal` in each body with per-verb arguments (`rights.py:1020`, `:1049`, `:1136`) | `grant_judgement` (decision 5), after the bump and the gate as today | Its refusal |
| `add_member`, `remove_member` | `_membership_refusal`, pure, before the bump (`rights.py:1165`, `:1200`, `:1450-1458`) | Nothing moves; it is renamed `membership_refusal` so `judgements.py` may call it, and it is the prelude | Its refusal |

Each verb calls its judgement where it calls its gate today, so for every verb but one the statements issued, their order and the locks taken are unchanged (decision 9).

### 3. `restore_rows` is split into a plan and its claims

`restore_plan(session, tables, profile, parameter_budget, membership_budget, *, targets, authority, gate, if_vids, mint) -> RestorePlan` in `trash.py` holds everything `restore_rows` does from its first read to its return of errors (`trash.py:369-419`), less the live-row-beneath read: the live and deleted rows at each target and its ancestors, the reach and the caller's own newest row, the ladder, and the per-target loop of `permit`, the ladder's verdict and the stale-vid check, in request order, with the ladder's answers hinted. `permit`, `reach` and `hint`, closures in `backend.py` today (`:888-934`), move into the restore judgement in `judgements.py`, built from the gate. `RestorePlan` carries the refusals and, when there are none, the claims and the pending rows.

`restore_rows` takes the plan after `serialize`, returns its refusals when there are any, and otherwise reads the live row beneath each restored directory and makes its claims, as today. The reads are the same reads, in the same order, after the same serialization point.

### 4. `destroy_rows` is split into a plan and its purge, and the head is judged before it purges

`destroy_plan(session, tables, profile, membership_budget, *, path, authority, shows, trash_days) -> DestroyPlan` in `trash.py`:

- **At a trash path**, it is `_destroy_newest` up to its purge (`trash.py:729-745`): the newest deleted row at the stored path, `not_found` when absent or hidden by `shows`, `not_found` naming the root for a member, the read of the set, and for a caller other than the system authority `permission_denied` when a member's label is below `read_write`. The plan carries the row and its set, and the verb purges that set, so no row is read twice.
- **At the head**, for a caller other than the system authority, it reads the posture rows (`_posture_below_open`, `trash.py:485-486`, `:749-759`) and refuses `permission_denied` when one is below `read_write`. Then it issues **one new statement**: the first row whose `trash_root_id` is the `entry_id` of a tombstoned root with `deleted_at` before the cutoff, and whose `everyone_level` is not `read_write`, `LIMIT 1`; a row found refuses `permission_denied` at the head. The plan takes the cutoff once, `datetime.now(UTC) - timedelta(days=trash_days)`, and carries it, and the verb's purge reads its expired roots against that same cutoff (`trash.py:487-493`), so the rows the plan judged and the rows the purge meets are one set. The verb then purges with `judged=True`, so a row lowered between the plan and the purge raises `StaleSnapshot` and the verb redrives, as `_destroy_newest` already does (`trash.py:745`, `:816-819`).
- For the system authority the plan reads nothing at the head, as the verb reads nothing for it today.

Reason for the new read: today a named caller's retention pass meets a row below `read_write` inside the purge, and its refusal is the purge's return value (`trash.py:816-818`). A proof cannot run a purge. Judging the same rows by one bounded read before the purge gives the proof and the verb one judgement; the purge's own check stays as the guard against a change in the window. The answer is unchanged: the same refusal, at the same path, and the transaction wrote nothing either way.

### 5. The grant verbs choose their arguments once

`grant_judgement(session, tables, profile, budget, op, gate, *, path, principal, level) -> ResultError | None` in `rights.py` calls `grant_refusal` with the one set of arguments each verb uses today: `grant` its principal and level with `subtree=True`; `revoke` its principal, `"read"` and `subtree=True`; `set_posture` no principal, `"read_write"` and `subtree=False`. `grant_rows`, `revoke_rows` and `set_posture` call it in place of their own `grant_refusal` calls; `admits` calls it too. `_membership_refusal` is renamed `membership_refusal`.

### 6. `admits` is a storage question answered in one read session, with no lock

```python
@runtime_checkable
class SupportsAdmits(Protocol):
    async def admits(self, op: Op, *, authority: Authority | None = None, **arguments: Any) -> Result: ...
```

- `SupportsAdmits` is in `src/vfs/storage/protocol.py` beside `SupportsHolds`, and is exported from `vfs.storage` as `SupportsHolds` is (`src/vfs/storage/__init__.py`). It is not in the family table that derives capabilities: it is not a routed verb, no mount masks it, and it is not exported from `vfs`.
- `DatabaseStorage.admits` takes the verb and the keyword arguments the verb's own storage method takes. It runs the verb's prelude, and if that refuses, returns its refusals. Otherwise it runs the verb's judgement in one read session through `_execute`, as `holds` does (`backend.py:1152-1155`), and returns `Result(ops=(op,), errors=refusals)`: a success with no row, or the refusals.
- For an `op` that is not a mutating verb it returns `vfs.invalid` with the detail `admits judges a changing verb; <op> is not one`.
- It takes no serialization point, no revision bump and no admin lock. It writes nothing and reads no body. On Postgres and on a SQLite file in WAL (`dialects.py:477`) it waits on no writer; on the in-memory storage it queues behind a writer on its one connection, as every read there does.
- **What it reads.** The caller's rights through the cache, `_gate(..., cached=True)`, as a read verb resolves them: a cached entry is revalidated by its ids' stamps in the same session (`rights.py:341-362`). So a proof is current as of its own read snapshot, and no older. For the grant verbs this differs from the verb, which bumps the revision and resolves uncached under the admin lock it takes first; a proof cannot take that lock without being a writer.
- **The window.** Between a proof's snapshot and the verb's own judgement a grant, a revoke, a posture change or a rival write may commit. The verb's judgement still runs unchanged, first in its transaction, and its fence proves the caller's rights again before it commits (`authorized.py:221-258`). So a proof that is stale can disagree with the verb only as two snapshots disagree: it may pass a change the verb then refuses, or refuse one the verb would let through a moment later, which is the answer that call had a moment earlier. A proof can never make a change land: it writes nothing, and nothing it answers is trusted in place of the verb's judgement. What a caller of `admits` does with a refusal is the policy spec's to decide.

### 7. A hidden row and a missing one get the same proof

The gates word a hidden row and a missing one alike, `not_found` (`rights.py:924-932`), and so do the bodies of `restore` (`permit`'s docstring, `backend.py:891-895`) and `destroy` (`trash.py:466-468`). The judgement functions are those code paths, so a proof gives the same answer for both. They can still differ by a read or two in the judgement, as they do in the verb today: a restore of a hidden newest deleted row reads the caller's own newest (`trash.py:379-381`), and a hidden deleted directory reads the road (`backend.py:902-903`). The proof adds no difference the verb does not already have.

### 8. The test double answers `admits`

`RecorderStorage` (`tests/support/base_doubles.py:32`) declares every capability, the grant verbs among them, so a kernel that asks it is answered: its `admits` records the call and answers success.

### 9. No verb's answer changes, and one statement is added

Every verb answers every call as it does today: the same rows, the same refusals in the same order, the same warnings. Every statement every verb issues is issued at the same place in the same transaction, and every lock is taken as today, with one exception: a `destroy` at the trash's head by a caller other than the system authority issues the one `LIMIT 1` read of decision 4, inside its transaction, after the posture read. A test pins both, against answers and statement counts recorded from the tree before the change.

## Cost

Nothing calls `admits` in this pull request but its tests, so at the reference deployment the change costs one statement: the head's `LIMIT 1` read, in a retention pass made by a caller other than the system authority, which stops at the first row it finds; the pass already reads every expired root.

What a proof will cost once the policy spec calls it, stated now so that spec can be costed:

| Verb | Statements of one proof | Grows with the batch |
|---|---|---|
| `write` by a named caller with cached rights | 4 `SELECT`s at 1 to 10,000 paths (EXECUTED) | No |
| `restore` that passes, of deleted files or directories the caller holds | 5 to 6 (the 6 and 7 before the verb's first write, less its serialization read; INFERRED from EXECUTED counts) at 1, 10 and 100 targets | No |
| `restore` refused because the caller may not see the rows | About 4 for each target: 11 at 1, 47 at 10, 407 at 100 (EXECUTED, the verb's own count, since a refused restore writes nothing) | **Yes**, as the verb's own refusal does today |
| `restore` of deleted directories the caller does not hold whole | One subtree judgement for each directory (`backend.py:908-911`) | Yes; not counted |
| `destroy` at a trash path | The row and its set | No |
| `destroy` at the head, not the system authority | The posture read and the `LIMIT 1` read | No |
| The grant and membership verbs | The gate and `grant_judgement`'s posture read; nothing for membership | No |
| The others | The gate's reads, chunked by `membership_budget` | No |

The restore's per-target reads are `permit`'s `missing`, one ladder per refused target (`rights.py:860-872`), and the subtree judgement of a deleted directory. They are the verb's today, and a proof repeats them. Restores are a small share of the reference deployment's 37,500 daily changes, and one refused for many hidden rows at once is rarer still; a proof that refuses ends its caller's call in the policy spec, so the verb's copy is not run after it. The future direction, for the verb and the proof at once, is a chunked `missing` over every refused target and a chunked subtree judgement over every deleted directory. No bound is claimed for the proof of a restore.

Per lock: none is taken by a proof. Per index visit and per corpus: nothing.

## Left as it is

- **The kernel's use of `admits`**, the helper that asks each mount and the rule for a storage that keeps grants and lacks `admits`: the policy spec's.
- **The per-target reads of a refused restore** (Cost).
- **`holds`**, which stays as the mount change's question.

## Tests

Each is written and seen failing before the code, and counts; none reads a clock.

`tests/support/grants_contract.py`, in `GrantsContract`, which runs on every engine leg (SQLite, the in-memory storage, and Postgres where its URL is set):

- `test_admits_agrees_with_each_verb_on_rights`: for each case, `admits` is asked and then the verb is called on the same state; when the verb succeeds, `admits` succeeded with no row; when the verb refuses, `admits` gave the same errors, kind and path, in the same order. The callers: for 13 verbs, a named caller the verb refuses on rights, a named caller it lets through, the anonymous caller under a posture that wants a name, and the anonymous caller under an open posture; for `add_member` and `remove_member`, which no caller but the system authority may make, the named caller and the two anonymous callers, each refused: 13 by 4 and 2 by 3, 58 cases. Added cases: a two-row `restore` of one row the caller may not restore and one stale `if_vids` key, in both orders; `restore` and `destroy` of a row the caller may not see, of one it may see and not change, and of a missing row; `destroy` at the head under a closed posture and over a set with a member below `read_write`; `destroy("/work/a.md")`, refused `invalid`; a `write` of one bodiless entry at a path the caller may not write, and an append of two files; an `rmedge` whose target the caller may not name, for which `admits` succeeds and the verb answers a warning.
- `test_admits_changes_nothing`: the rows, grants, labels and revisions read before and after every call of `admits` above are equal.
- `test_admits_judges_only_changing_verbs`: `admits("read", path=...)` is `invalid` with the detail of decision 6.

`tests/storage/database/test_judgement_answers.py` (new), with a fixture `tests/fixtures/judgements/answers.json` recorded by the build's first commit from the tree before any change:

- `test_each_verbs_answers_are_unchanged`: for each of the 15 verbs, each case of the agreement test and one success case: the result's `success`, the number of rows, and each error's kind, path and severity, in order, equal the fixture.
- `test_each_verbs_statements_are_unchanged_but_the_heads_one_read`: for the same cases on SQLite, the statements each verb issues, by first word, equal the fixture, except a `destroy` at the head by a named caller, which issues exactly one more `SELECT`.

`tests/storage/database/test_authorized.py::test_admits_for_a_write_issues_four_reads`: a named caller with cached rights, one file, on SQLite: 4 statements, all `SELECT`, 0 `INSERT`, `UPDATE` or `DELETE`.

`tests/storage/database/test_trash.py`:

- `test_a_destroy_at_the_head_refuses_before_it_purges`: a named caller, an expired set with one member below `read_write`: `permission_denied` at the head, and 0 `DELETE` statements.
- `test_the_heads_read_and_the_purge_share_one_cutoff`: a spy on the cutoff's computation counts 1 for a named caller's pass at the head; a row deleted on either side of that cutoff is judged by the plan exactly when the purge meets it.
- `test_a_restore_plan_and_the_verb_agree`: for the restore cases of the agreement test, the refusals of `restore_plan` equal the verb's errors.
- `test_a_refused_restore_proof_grows_by_four_reads_a_target`: `admits("restore", observations=...)` by a caller who may not see the rows issues 11 statements at 1 target and 47 at 10, so the pin fails if the profile changes in either direction.

`tests/storage/test_protocol.py::test_the_database_storages_answer_admits`: `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage` are each a `SupportsAdmits`; `admits` is not in any capability set.

`tests/base/test_dispatch.py::test_the_recorder_answers_admits`: `RecorderStorage.admits` records one call and answers success.

Every existing test of the 15 verbs passes unchanged.

## Scope

One pull request, on `dev`. In:

- `src/vfs/storage/backends/database/judgements.py` (new): the 15 judgement functions, the preludes, `Judged`, and the dispatch `admits` reads.
- `src/vfs/storage/backends/database/backend.py`: `admits`; each mutating verb calls its prelude and judgement where it gives those refusals today; `permit`, `reach` and `hint` leave for the restore judgement.
- `src/vfs/storage/backends/database/trash.py`: `restore_plan`, `destroy_plan`, the head's read, the one cutoff, `judged=True` at the head.
- `src/vfs/storage/backends/database/writes.py`: `bodiless_refusals` split out of `measured_entries`.
- `src/vfs/storage/backends/database/rights.py`: `grant_judgement`; `membership_refusal`.
- `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`: `SupportsAdmits`.
- `tests/support/base_doubles.py`: `admits` on `RecorderStorage`.
- `tests/lint/allowlist.py`: the entries of `backend.py`, `rights.py` and `writes.py` set to their new exact counts, by ruling 74, in the same commit; `judgements.py` and `trash.py` (900 today) are expected under the 1,000-line ceiling, and one that is over takes an entry by the same ruling.
- The tests above and their fixture.

The local gate: the test files named, `ruff check`, `ruff format --check` and `ty check` over the files changed, and `pytest tests/lint -q`. The Postgres legs in CI are this change's gate, since the agreement test runs there against a real server.

Out: everything of the policy spec but this; the `exec` rename and the request key.

## What the docs must say

The docstrings of `SupportsAdmits` and `DatabaseStorage.admits`: what a proof answers, that it is the verb's own judgement, that it writes nothing and takes no lock, what it reads, and the window between it and the verb. The docstring of `destroy_rows`: the head is judged by one read before the purge. No published page changes: `SupportsHolds` is on none, and `SupportsAdmits` joins it there.

## Earlier decisions this reverses

None of the code's. In the policy spec as of `519f749e`, the restore plan left the stale-vid check to the verb and the destroy and write judgements left out their pre-gate refusals; decision 1's contract replaces that.

## Old numbers, and the reviews

The policy spec's numbers before this cut, and where each now lives here.

| Before the cut | Here |
|---|---|
| Decision 11, the protocol and `admits` | Decision 6 |
| Decision 11, "the rule: `admits` and the verb can never disagree", and its verb table | Decisions 1 and 2 |
| Decision 11, `restore` and `destroy` rows | Decisions 3 and 4 |
| Decision 11, the grant and membership rows | Decision 5 |
| Decision 11, "why the absence answers are returned too" | Decision 7 |
| Decision 11, "what `admits` reads, and the window" | Decision 6 |
| Decision 11, the test double | Decision 8 |
| Decision 10, the proof table's `Mutation` row | Decisions 1 and 2 |
| `test_admits_agrees_with_each_verb_on_rights`, `test_admits_changes_nothing`, `test_admits_for_a_write_issues_four_reads`, `test_a_destroy_at_the_head_refuses_before_it_purges`, `test_a_restore_plan_and_the_verb_agree` | The same names, here |
| Choices 18, 19 and 20 | Choices 1, 2 and 3 |

| Finding | Where it is met |
|---|---|
| First review H1 (restore and destroy not proven by their gates) | Decisions 1 to 4; the agreement test |
| First review M2 (`rights.py`; cached or fresh) | Decisions 5 and 6; Scope |
| Second review M1 (refusals the verb gives before or beside its judgement) | Decision 1's contract; decision 2's `write`, `restore` and `destroy` rows; the agreement test's added cases. What the policy spec answers when a proof refuses is that spec's open problem. |
| Second review M2 (a restore's proof grows with the batch) | Cost, stated with the counts of `probes/restore_statements.out`; `test_a_refused_restore_proof_grows_by_four_reads_a_target` |
| Second review M3 (three changes) | This spec is the first cut |
| Second review L2 (the head's read and the purge's cutoff) | Decision 4; `test_the_heads_read_and_the_purge_share_one_cutoff` |
| Second review L5 (what hidden and missing still differ by) | Decision 7 |

## Not checked

- Postgres. No server was run; the agreement test is written to run there in CI.
- The proof's count for the verbs other than `write` and `restore`, and for a restore of deleted directories the caller does not hold whole.
- Whether an index serves the head's `LIMIT 1` read. It reads rows of the set the purge reads, and stops at the first.
- That `restore_rows` and `destroy_rows` come apart as cleanly as they read; their reads all come before their first write (`trash.py:369-419`, `:477-487`, `:729-745`).
- The line counts the change reaches.

## Choices to confirm

1. **Does `admits` resolve rights cached or fresh?** Taken: cached and revalidated, as a read verb does, with no lock. Fresh for the grant verbs would mean a proof that takes the admin lock.
2. **Does a proof of `restore` and `destroy` return their absence answers?** Taken: yes, every refusal of the plan, so that a hidden row and a missing one cannot be told apart by a proof.
3. **Does a destroy at the trash's head judge its rows before it purges?** Taken: yes, by one `LIMIT 1` read the plan and the proof share, with the purge's own check kept as a redrive. The answer is unchanged; one statement is added.
4. **What `admits` answers for a verb that changes nothing.** Taken: `invalid`. The other side, success, would tell a caller a read was proven when nothing was judged.
5. **Where the pure checks of `write` and `destroy` run in the verb.** Taken: where they run today, before the transaction, as a prelude, so no refusal moves under a lock.

## One line

Every changing verb's rights judgement, and every refusal that can share its answer, becomes one function the verb calls where it judges today, and `admits` calls the same function in a read session, so a storage can be asked what a change would answer on rights; no verb's answer changes, and one read is added at the trash's head.
