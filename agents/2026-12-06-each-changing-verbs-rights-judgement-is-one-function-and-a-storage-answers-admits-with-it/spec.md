# Each changing verb's rights judgement is one function, and a storage answers `admits` with it

A draft, first written on 2026-12-06 as the first of three cuts of [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (after its second review, `agents/2026-11-22-a-policy-judges-each-step/reviews/2026-12-06-spec-review-2.md`, finding M3), reviewed that day (`reviews/2026-12-06-spec-review.md`, verdict "Not yet", one High, one Medium, five Low), and updated on 2026-12-10 against `dev` at `4cfbc4a` to resolve every review finding, absorb the changes landed since `57c61c88` (`chmod` in `WRITE_GATED_OPS`, the `Outcome` answer envelope replacing `Result`, `paths=` replacing `observations=`, `request_key`, and the removal of the 1,000-line module baseline), and incorporate [the prior-art study](research/prior-art.md) and fresh probes (`probes/output.md`). It is not re-reviewed yet, and nothing in it is built. It serves roadmap story H3, criterion 1, under gate b ("Human in the loop", `context/standards/roadmap.md:77`, `:336`), as the storage foundation for [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (Milestone 3A.3). Every `path:line` citation below was checked against `dev` at `4cfbc4a`.

## The outcome wanted

A storage can be asked, before a change, whether the caller's rights would let that change through, and its answer is the answer the change itself would give on the same snapshot, with one bounded exception for intra-batch chained transfers.

```python
answer = await storage.admits("restore", path=Path("/work/a.md"), authority=scout)
# answer is an Outcome with ops=("restore",), success=False,
# and the exact refusals storage.restore(path=..., authority=scout) would give, in order
```

No verb's answer changes. Every mutating verb of `DatabaseStorage` calls one judgement function where it judges rights today, and `admits` calls that same function in an unfenced read session and stops there, writing nothing and taking no lock.

## Builds on

| What | State | What this spec takes from it |
|---|---|---|
| The op vocabulary, `WRITE_GATED_OPS` (`src/vfs/ops.py:69-75`, `:107-114`) | built on `dev` at `4cfbc4a` | The 16 mutating verbs: the 11 of `MUTATING_OPS` (including `chmod`) plus the 5 of `GRANT_WRITE_OPS`. |
| The answer envelope, `Outcome`, `ANSWERS`, `refused` (`src/vfs/results/__init__.py:81-190`, `src/vfs/results/envelope.py:147-312`) | built on `dev` at `4cfbc4a` | `Outcome` as the return type of `SupportsAdmits.admits`, registered in `ANSWERS` beside `holds` and `install_extensions`. |
| The question `holds`, `SupportsHolds` (`src/vfs/storage/protocol.py:612-638`) answered by `held` (`src/vfs/storage/backends/database/rights_reads.py:46-57`) | built on `dev` at `4cfbc4a` | The shape: a runtime-checkable protocol beside `SupportsHolds`, a function taking the storage's `_gate` as `gate_for`, one unfenced read session through `_execute_as` (`backend.py:1261-1266`, `:1492-1505`). |
| The rights gate, `WriteGate` (`src/vfs/storage/backends/database/rights.py:692-949`) | built on `dev` at `4cfbc4a` | Every gate and helper (`targets`, `anonymous`, `named`, `subtrees`, `row`, `missing`) this spec gathers. |
| The mode verb, `chmod_rows` (`src/vfs/storage/backends/database/modes.py:61-114`) | built on `dev` at `4cfbc4a` | `chmod`'s row lock (`_lock`) and `gate.targets(..., "modify")` call. |
| The bodies of `restore` and `destroy` (`src/vfs/storage/backends/database/trash.py:320-504`, `:719-842`) | built on `dev` at `4cfbc4a` | The verdicts on a named caller that their gates alone do not give. |
| The transfer checks, `admit_destinations` and `admit_created` (`src/vfs/storage/backends/database/authorized.py:167-202`, `:410-440`, `topology.py:159-272`, `:447-485`) | built on `dev` at `4cfbc4a` | The pre-batch destination check moved into the judgement, and the in-batch post-mutation checks that stay in the body. |
| The grant verbs' shared refusal, `grant_refusal`, and `_membership_refusal` (`src/vfs/storage/backends/database/rights.py:956-997`, `:1448-1455`) | built on `dev` at `4cfbc4a` | One place to choose each grant verb's arguments and one pure membership check. |
| The grants contract, `GrantsContract` (`tests/support/grants_contract.py`), mixed into `POSTGRES_CONTRACTS` (`tests/storage/test_conformance.py:215-238`) | built on `dev` at `4cfbc4a` | Where the agreement test runs on SQLite, the in-memory storage, and Postgres. |

**Downstream consumer (not yet built).** [The policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) (Milestone 3A.3) is the first caller of `admits`. It relies on `SupportsAdmits` exported from `vfs.storage`, the signature `admits(op, *, authority=None, **arguments) -> Outcome`, `RecorderStorage.admits`, the guarantee that a refusing proof carries the verb's own refusals in order up to the rights boundary, the documented chained-transfer exception, and the measured proof statement costs under Cost. Build order: this spec lands first (or in parallel with the step-class spec), before the policy spec.

## Terms

- **Mutating verb.** One of the 16 ops of `WRITE_GATED_OPS` (`src/vfs/ops.py:69-75`, `:107-114`): `write`, `edit`, `chmod`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`.
- **Rights judgement.** What a mutating verb's storage method decides about its caller before it changes anything: its rights gate, and for `restore` and `destroy` the verdicts their bodies give on the rows they read.
- **Judgement function.** The one function that gives a verb's rights judgement, together with every refusal the verb gives before or beside it (decision 1).
- **Prelude.** The pure part of a judgement that reads nothing and that the verb already runs before opening its transaction (`write`'s bodiless and append checks, `destroy`'s trash-address check).
- **Proof.** One call of `admits`.
- **Chained transfer.** A multi-pair `move` or `copy` call in which a later pair's source subtree contains rows created or relocated by an earlier pair of the same call.
- **Statement.** A SQL statement other than `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`, and the statistics statements a storage runs on its own (`ANALYZE`, reads of `sqlite_stat`).

## What the code does today

| Fact | How it is known |
|---|---|
| `WRITE_GATED_OPS` holds 16 ops: the 11 of `MUTATING_OPS` (including `chmod` in `MODE_OPS`) and the 5 of `GRANT_WRITE_OPS`. | READ, `src/vfs/ops.py:69-75`, `:107-114`; EXECUTED, `probes/output.md` section 1. |
| `Result` and `Observation` are removed from `src/vfs/` and guarded by lint; every storage verb returns `Outcome` or a typed subclass listed in `ANSWERS`, and `SupportsHolds.holds` returns `Outcome`. | READ, `src/vfs/results/__init__.py:81-113`, `src/vfs/storage/protocol.py:612-638`, `tests/lint/test_code_shape.py:41`, `:331-338`, `tests/results/test_answers.py:58-98`. |
| For 12 of the 16 mutating verbs (`write`, `edit`, `delete`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member` — 13 counting `chmod`), the pre-body rights judgement is the gate or pure check; `chmod` resolves `_gate` before `_lock` and runs `gate.targets(..., "modify")` after `_lock`. | READ, `backend.py:780-784` (write), `:831-834` and `modes.py:87-89` (chmod), `:865-869` (edit), `:901-907` and `trash.py:181` (delete), `:1053-1057` (mkdir), `:1112-1118` (mkedge), `:1145-1152` (rmedge), `:1574-1584` and `topology.py:161` (move, copy), `:1453-1458` and `rights.py:1021`, `:1050`, `:1136` (grant verbs), `rights.py:1165`, `:1199`, `:1448-1455` (membership). |
| Before its transaction, `write` runs four pure checks in order: bodiless files (`writes.py:152-158`), append of != 1 file or of a directory (`backend.py:761-762`), append with `executable is not None` (`backend.py:763-764`, detail `APPEND_STATES_NO_BIT`), and append with `ABSENT` (`backend.py:765-769`), then chooses `ADDITIVE_WRITE` or `VERB_RUNGS["write"]` (`:772-774`). | READ; EXECUTED, `probes/output.md` section 1 (each returns `vfs.invalid` with 0 SQL statements even when the caller lacks write rights). |
| For `restore`, the gate judges only an anonymous caller (`backend.py:942-948`). The body reads live rows and newest deleted rows (`trash.py:372-381`), then for each target in request order gives `permit`'s verdict (`backend.py:950-977`, called at `trash.py:391-395`), else the restore ladder's verdict, else a stale-vid `conflict` (`trash.py:396-404`); the ladder's answers take the caller's hint (`trash.py:415-418`); only when nothing refused is `live_beneath` read (`trash.py:409-412`). | READ; EXECUTED, `probes/output.md` section 1 (a two-row restore of one unpermitted row and one stale `if_vids` key answers both refusals in request order, in either order). |
| For `destroy`, a path outside the trash view is refused `invalid` with 0 statements before `serialize` (`trash.py:477-478`). The gate judges only an anonymous caller, and not at `TRASH_ROOT` (`backend.py:1007-1014`). At a trash path, `_destroy_newest` answers `not_found` for an absent or hidden row (`trash.py:734-735`), `not_found` naming `trash_root_id` for a member (`:736-739`), and `permission_denied` for a set with a member below `read_write` (`:742-743`). At `TRASH_ROOT`, a non-system caller is refused `permission_denied` under a posture row below `read_write` (`:485-486`), or inside `_purge` when an expired row has `everyone_level != "read_write"` (`:816-818`). | READ; EXECUTED, `probes/output.md` section 1 (`destroy(bad addr)` issues 0 statements; `destroy(TRASH_ROOT, expired row label<read_write)` refuses `permission_denied` at `/.vfs/trash` after 7 statements, rolling back with 0 deletes). |
| For `move` and `copy`, two body checks can reject a chained transfer after the pre-batch gate passes: `admit_created` (`authorized.py:410-439`, called at `topology.py:244-248` and `:476-479`) refuses in place with `permission_denied` (or `unauthenticated`) when a later pair carries rows an earlier pair placed into a closed destination posture, even interleaved after a non-rights error (`exists`); and `admit` (`topology.py:474`) raises `StaleSnapshot(BEYOND_RIGHTS)` and exhausts retries into `conflict` when pair 1 moves a non-owned row into a caller-owned directory under posture `add` and pair 2 moves that directory. | READ; EXECUTED, `probes/output.md` section 4 (`chained_transfers.py` Cases A, B, and C on both `InMemoryStorage` and `SQLiteStorage`: `gate_only=[]`, verb rolls back and refuses after 5 writes for copy and 9 writes for move). |
| A one-file `write` by a named caller with cached rights issues 15 statements; its gate alone in an unfenced read session issues 4 `SELECT`s at 1, 10, 100, 1,000, and 10,000 paths. `edit`, `chmod`, `delete(cascade=False)`, `restore` of files, `mkedge`, and `rmedge` issue constant pre-write statements at 1, 10, and 100 targets. Under a covering grant, `delete(cascade=True)`, `restore` of directories, `move`, and `copy` also issue constant pre-write statements. Under open posture with no covering grant, pre-write statements grow linearly per target: 8, 17, 107 for `delete(cascade=True)` and passing `restore` of directories; 17, 44, 314 for `move`; 15, 42, 312 for `copy`. A refused `restore` of hidden files issues 11, 47, 407 statements at 1, 10, 100 targets (4 per target; 2 of the fixed statements are `serialize` and `opening`). | EXECUTED, `probes/output.md` sections 1, 2, and 3 (`verb_surface_and_statements.py`, `restore_statements.py`, `per_target_growth.py`). |
| `serialize` is one locking read of the mount's lock row (`serialized.py:125-135`, inert on SQLite); a cached rights resolution is revalidated by its ids' stamps and inflight relabel marks in the same session (`rights.py:366-372`); `opening` reads no revision in an unfenced read session (`authorized.py:136-147`). | READ. |
| `ix_vfs_entries_deleted_at` (partial index on deleted rows) and `ix_vfs_entries_trash_root` already exist on `vfs_entries`. | READ, `src/vfs/models/rows.py:498`, `:513`. |

## The problem

No storage can be asked what a change would answer on rights without making the change. `holds` judges one rung at one path and reads no entry row, so it knows neither a row's owner nor its label, and it refuses callers the owner floor lets through. Two verbs, `restore` and `destroy`, judge a named caller inside their bodies, so their gates alone pass calls the verbs then refuse. [The policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) needs a storage's exact pre-flight rights verdict before calling a host's `@policy` function, without holding any transaction or lock across policy execution: a proof built as a separate evaluator would drift from the verbs (the Kubernetes `SubjectAccessReview`, PostgreSQL `pg_has_role`, and AWS `SimulatePrincipalPolicy` failure mode documented in [research/prior-art.md](research/prior-art.md)), while a proof run inside a rolled-back writer transaction would take writer and serialization locks on every check, stalling concurrent callers at the reference deployment's 20 calls/second peak.

## Decisions

### 1. Each of the 16 mutating verbs has one judgement function, holding every refusal up to the rights boundary, with one documented exception for chained transfers

A new module, `src/vfs/storage/backends/database/judgements.py`, beside `rights_reads.py`, holds one judgement function for each of the 16 mutating verbs in `WRITE_GATED_OPS`. Each has the signature `(session, host, gate_for, who, **arguments) -> Judged[P]`, where `gate_for` is the storage's `_gate` (typed by `GateFor` from `rights_reads.py:29`). `Judged[P]` is a generic frozen value (`@dataclass(frozen=True, slots=True)`): `gate: WriteGate | None`, `refusals: tuple[ResultError, ...]`, and `plan: P | None = None`, carrying what the verb's body continues with so `ty` checks every verb's plan type without `cast`.

The contract, for every verb: **the judgement's refusals are every refusal the verb's storage method gives up to the point where a rights refusal ends the call, in the verb's order.** Whenever the verb refuses within its judgement, its whole answer is the judgement's refusals and nothing else. A refusal the verb gives only once its judgement has passed (a stale vid of a `write`, `edit`, `delete`, or `move`, an `edit` whose text is not found, a `chmod` of a directory, a `delete(cascade=False)` of a non-empty directory, a live row beneath a restored directory) is not the judgement's, since it can never stand in one answer with a pre-body rights refusal.

**The one exception: chained `move` and `copy` batches.** Two post-gate rights checks stay inside `transfer_rows` (`topology.py:244-248`, `:474-479`): (a) a pair whose source subtree holds rows an earlier pair of the same call created or moved is judged in the body at the labels the pair stamps (`admit_created`, `authorized.py:410-439`), and refused there with `permission_denied` or `unauthenticated`, beside any other per-pair refusals (even interleaved after a non-rights refusal such as `exists`, `probes/output.md` section 4 Case B); and (b) a chained `move` whose first pair moves a non-owned row into a caller-owned directory under posture `add` (rewriting its label to `add`) and whose second pair moves that directory fails `admit` at `topology.py:474`, redrives to exhaustion, and returns retryable `conflict` (`probes/output.md` section 4 Case C). `admits` passes such a chained batch and the verb refuses it and rolls back. This is the sole disagreement on rights on a single snapshot, and downstream policies (`a-policy-judges-each-step`) treat it identically to a concurrent narrowing in the TOCTOU window.

Where part of a judgement reads nothing and the verb runs it before opening its transaction today (`write`'s bodiless and append checks, `destroy`'s trash-address check), that part is the judgement's **prelude**, a pure function beside it. The verb calls the prelude before its transaction as today, and the judgement inside it; `admits` calls the prelude first and opens no session if it refuses. No refusal moves from outside a verb's transaction to inside it, so no refusal that took no lock today takes one.

Reason and precedent: sharing one judgement function per verb follows the Linux VFS `inode_permission` pattern and avoids evaluator drift ([research/prior-art.md](research/prior-art.md), sections 1, 3, and 5). Leaving chained-transfer post-mutation checks in `transfer_rows` rather than running a rolled-back writer transaction or duplicating `transfer_rows`'s entire per-pair ladder preserves both the lock-free read invariant and the single-engine invariant ([research/prior-art.md](research/prior-art.md), sections 2, 4, and 6).

### 2. Verb by verb: where each of the 16 judgements sits today, and what moves

| Verb | Today at `4cfbc4a` | Its judgement function, after the change | What `admits` returns |
|---|---|---|---|
| `write` | Before the transaction: bodiless check inside `measured_entries` (`writes.py:152-158`), three append checks (`backend.py:761-769`: count/directory, `executable is not None` with `APPEND_STATES_NO_BIT`, `ABSENT`), and rung choice (`:772-774`). Inside: `_gate` and `targets(paths, "upsert", parents=...)` (`:780-784`). | Prelude `write_prelude(entries, if_vids, append)`: `bodiless_refusals(entries)` split out of `measured_entries` (which keeps calling it), then the three append checks in the same order; returns refusals and `needs`. Judgement: `gate_for` at `needs` and `targets(..., "upsert", parents=...)`. | Prelude refusals (0 SQL), else gate refusals |
| `edit` | `_gate` and `targets(targets, "modify")` (`backend.py:865-869`). | The same two calls. | Gate refusals |
| `chmod` | `_gate` (`backend.py:831-833`), then `_lock` (`modes.py:87`), then `gate.targets(session, targets, "modify")` (`modes.py:88-89`). | `chmod_rows` takes a `gate` callback (like `delete_rows` and `transfer_rows`), runs `_lock`, then calls `gate(session)`. Judgement `judge_chmod`: `gate_for` at `VERB_RUNGS["chmod"]` and `targets(targets, "modify")`. | Gate refusals (no `_lock`) |
| `mkdir` | `_gate` and `targets([path], "create", parents=...)` (`backend.py:1053-1057`). | The same. | Gate refusals |
| `mkedge` | `_gate`, sources as `"modify"`, targets as `"read"` (`backend.py:1112-1118`). | The same. | Gate refusals |
| `rmedge` | `_gate` and sources as `"modify"` (`backend.py:1145-1149`), then `gate.named` on targets (`:1151-1152`), which never refuses (an unnamed target takes the warning an absent one gets, `edges.py:239-260`). | Judgement runs `gate_for` and `targets(sources, "modify")`, returning `gate` on `Judged`; `backend.py` keeps calling `gate.named` when the judgement passes. | Sources' refusals; an unnamed target is no refusal and costs no read in `admits` |
| `delete` | Gate callback passed to `delete_rows` (`backend.py:901-907`), run after `serialize` (`trash.py:180-182`). | That callback moved to `judgements.py`. | Its refusals |
| `move`, `copy` | Transfer gate callback (`backend.py:1574-1584`), run after `serialize` (`topology.py:160-162`), with `subtrees` and `admit_destinations`. | That callback moved to `judgements.py`; the in-batch refusals of `admit_created` and `admit` stay in `transfer_rows` (decision 1). | Pre-batch gate refusals |
| `restore` | Gate `anonymous` check (`backend.py:942-948`), and in `restore_rows` reach, `permit`, ladder, stale `if_vids`, and `hint` (`trash.py:369-419`, `backend.py:950-977`). | `restore_plan` (decision 3). | Every refusal of the plan, in request order |
| `destroy` | Before `serialize`: trash-address check (`trash.py:477-478`). After `serialize`: gate `anonymous` check (`backend.py:1007-1014`) and body verdicts (`trash.py:485-486`, `:730-743`, `:816-818`). | Prelude `destroy_prelude(path)`: the trash-address check. Judgement: gate and `destroy_plan` (decision 4). | Prelude refusal (0 SQL), else plan refusals |
| `grant`, `revoke`, `set_posture` | `plain(...)` coercion (`backend.py:1179`, `:1205`), revision bump and uncached gate (`backend.py:1453-1456`), then `grant_refusal` in each body (`rights.py:1021`, `:1050`, `:1136`). | `grant_judgement` (decision 5), called after the bump and uncached gate in `_grant_write`, and with a cached gate in `admits`. | Its refusal |
| `add_member`, `remove_member` | `_membership_refusal`, pure, first inside `_execute_write`'s session before `bump_revision` (`backend.py:1272-1285`, `rights.py:1165`, `:1199`, `:1448-1455`). | Renamed `membership_refusal`; stays first inside the writer transaction before the bump in the verb; `admits` calls `membership_refusal` directly and opens no session. | Its refusal (0 SQL) |

In `chmod`, moving `_lock` ahead of `_gate` puts `chmod_rows` in the exact same lock-then-gate pattern as `delete_rows`, `restore_rows`, `destroy_rows`, and `transfer_rows`: every statement before `UPDATE` remains a `SELECT` with the exact same count (6 passing, 7 denied, `probes/output.md` section 1), and on Postgres under `READ COMMITTED`, `opening()` reads `grant_revision` after waiting on any rival row lock rather than before it.

### 3. `restore_rows` is split into `restore_plan` and its claims

`restore_plan(session, tables, profile, parameter_budget, membership_budget, *, targets, authority, gate, if_vids, mint) -> RestorePlan` in `src/vfs/storage/backends/database/trash.py` holds everything `restore_rows` runs from its first read to its error return (`trash.py:369-419`) except the `live_beneath` check (`:409-412`): the live and deleted rows at each target's stored path and ancestors, reach and the caller's own newest row, `_RestoreLadder`, the per-target loop of `permit`, the ladder's verdict, and the stale-`if_vids` check in request order, and `hint` over the ladder's own answers. `permit`, `reach`, and `hint`, closures in `backend.py:950-992` today, move into the restore judgement in `judgements.py`, built from `gate`. `RestorePlan` is a frozen value carrying `refusals: tuple[ResultError, ...]`, `claims: tuple[tuple[RowMapping, str], ...]`, and `pending: tuple[PendingRow, ...]`.

`restore_rows` runs `serialize`, calls the restore judgement (which runs the `anonymous` check and then `restore_plan`), returns its refusals when there are any, and otherwise reads `live_beneath` for the restored directories and applies its claims as today. Every statement and its order are unchanged.

### 4. `destroy_rows` is split into `destroy_plan` and its purge, and the head is judged before it purges

A named helper `retention_cutoff(trash_days: int) -> datetime` in `src/vfs/storage/backends/database/trash.py` computes `datetime.now(UTC) - timedelta(days=trash_days)` once per call. `destroy_plan(session, tables, profile, membership_budget, *, path, authority, shows, trash_days) -> DestroyPlan` in `trash.py` returns a frozen `DestroyPlan` carrying `refusals`, `members` (for a trash path), and `cutoff` (for `TRASH_ROOT`):

- **At a trash path (`path != TRASH_ROOT`).** It is `_destroy_newest` up to its purge (`trash.py:730-743`): the newest deleted row at `stored`, `not_found` when absent or hidden by `shows`, `not_found` naming `trash_root_id` for a member, the read of the set's members, and for a non-system caller `permission_denied` when any member's `everyone_level != _OPEN`. The plan carries the row and its members, and the verb purges that scope without re-reading it.
- **At the head (`path == TRASH_ROOT`), for a non-system caller.** It calls `_posture_below_open` (`trash.py:485-486`, `:749-759`) and refuses `permission_denied` at `path` if any posture row is below `read_write`. Otherwise it computes `cutoff = retention_cutoff(trash_days)` once and issues **one new statement**: a `SELECT ... LIMIT 1` finding the first row in `vfs_entries` whose `everyone_level != _OPEN` and whose `trash_root_id` is the `entry_id` of a tombstoned root (`tombstoned_roots(entry)`) with `deleted_at < cutoff` (served by `ix_vfs_entries_deleted_at` and `ix_vfs_entries_trash_root`, `src/vfs/models/rows.py:498`, `:513`). A row found refuses `permission_denied` at `path`. When none is found, `destroy_plan` carries `cutoff` to `destroy_rows`, which selects its expired roots against that exact `cutoff` (`trash.py:488-493`) and purges with `judged=True`, so a row lowered between the plan and the purge raises `StaleSnapshot(BEYOND_RIGHTS)` and redrives, matching `_destroy_newest` (`trash.py:745`, `:816-820`).
- **At the head, for the system authority.** `destroy_plan` reads nothing and computes `cutoff = retention_cutoff(trash_days)` for the verb's expired-roots query, so the system authority pays zero extra statements.

Reason: today a non-system caller's retention pass discovers an expired row below `read_write` only inside `_purge` (`trash.py:816-818`) and rolls back. A proof cannot run `_purge`. Judging the same scope with one bounded `LIMIT 1` read over the same `cutoff` gives `destroy` and `admits` one judgement; the verb's answer is identical, and the transaction still writes nothing when refused.

### 5. The grant verbs choose their arguments once, and membership stays pure

`grant_judgement(session, tables, profile, budget, op, gate, *, path, principal=None, level="read_write") -> ResultError | None` in `src/vfs/storage/backends/database/rights.py` applies `plain(...)` where needed (`grant`, `revoke`) and calls `grant_refusal` with each verb's fixed arguments: `grant` with `(principal, level, subtree=True)`, `revoke` with `(principal, "read", subtree=True)`, and `set_posture` with `(None, "read_write", subtree=False)`. `grant_rows`, `revoke_rows`, and `set_posture` call `grant_judgement` in place of their direct `grant_refusal` calls, and `judgements.py` calls the same function. `_membership_refusal` (`rights.py:1448-1455`) is renamed `membership_refusal`.

### 6. `SupportsAdmits` and `DatabaseStorage.admits`: protocol, signature, return shape, and window

```python
ADMITS: Final = "admits"
"""The name the pre-flight judgement method carries in ANSWERS. It is not a routed verb."""

@runtime_checkable
class SupportsAdmits(Protocol):
    async def admits(self, op: Op, *, authority: Authority | None = None, **arguments: Any) -> Outcome: ...
```

- **Protocol and exports.** `SupportsAdmits` and `ADMITS` live in `src/vfs/storage/protocol.py` beside `SupportsHolds` and `HOLDS` (`:612-638`), and are exported from `vfs.storage` (`src/vfs/storage/__init__.py`). `SupportsAdmits` is not in `_FAMILY_OPS` (`protocol.py:870-879`): it is not a routed verb, contributes nothing to `storage_ops` or `capabilities()`, no mount masks it, and it is not exported from `vfs`. `ANSWERS` in `src/vfs/results/__init__.py:81-113` adds `"admits": Outcome`, and `refused` adds `"admits"` to its `Outcome` overload (`:167-168`), matching `"holds"` and `"install_extensions"` so `tests/results/test_answers.py` verifies `SupportsAdmits.admits`'s return annotation automatically.
- **Return shape.** `DatabaseStorage.admits` returns an `Outcome` with `ops=(op,)` and `errors=list(refusals)`: `success is True` with empty `errors` when the judgement passes, or `success is False` with the judgement's refusals in the verb's exact order. For an `op` not in `WRITE_GATED_OPS`, it returns `Outcome(ops=(op,), errors=[classified(ErrorKind.invalid, detail=f"admits judges a changing verb; {op} is not one")])` without opening a session.
- **Argument forwarding and validation.** `admits` forwards `**arguments` directly to the verb's judgement function, which declares the exact keyword parameters of the verb's storage method (from `SupportsMutation`, `SupportsModes`, or `SupportsGrants`, without `request_key`, which belongs to the optional replay trait rather than rights judgement). An unexpected keyword argument (including `request_key`) or a missing required argument raises `TypeError`, exactly as calling the storage method would; `admits` validates nothing the storage method does not.
- **Execution, locking, and session.** If the verb has a prelude (`write`, `destroy`) and the prelude refuses, `admits` returns `Outcome(ops=(op,), errors=list(refusals))` with no session opened. For `add_member` and `remove_member`, `admits` calls `membership_refusal` directly and opens no session. Otherwise `admits` runs the verb's judgement in one unfenced read session through `_execute_as(op, ..., Outcome)` (`backend.py:1492-1505`), as `holds` does (`:1261-1266`). It takes no `serialize` lock, no `_lock` row lock, no revision bump, and no admin lock; it writes nothing and reads no file body. On Postgres and on a SQLite file in WAL (`dialects.py:486`), it waits on no writer; on `InMemoryStorage`, it shares the single connection as every read there does.
- **What it reads.** Rights are resolved through `_gate(..., cached=True)`, as a read verb resolves them: a cached entry is revalidated by its ids' stamps and inflight relabel marks in the same session (`rights.py:366-372`). A proof is therefore current as of its own read snapshot and no older. For `grant`, `revoke`, and `set_posture`, this differs from the verb, which bumps the revision and resolves uncached under its admin lock; taking that lock in `admits` would turn a read proof into a serialized writer.
- **The TOCTOU window.** Between a proof's snapshot and the verb's transaction, a grant, revoke, posture change, or rival write may commit. The verb always re-runs its judgement inside its own transaction and proves its rights again at `fenced` before committing (`authorized.py:221-257`), so a stale proof can never authorize a disallowed write: it can only pass a call the verb then refuses, or refuse a call the verb would allow a moment later (the answer that call had a moment earlier).

**Contract exposed to downstream Milestone 3A.3 (`a-policy-judges-each-step`).** The kernel checks `isinstance(storage, SupportsAdmits)` (refusing with `unsupported` if a storage declares `GRANT_OPS` without `SupportsAdmits`, matching `rights_refusal` in `src/vfs/mounts.py:381-401`), calls `await storage.admits(op, authority=who, **mount_arguments_without_request_key)`, and reads `answer.success` and `answer.errors` on the returned `Outcome` (rebasing paths with `answer.with_mount(mount.path)`). On a single snapshot, `answer.errors` equals the verb's refusals up to the rights boundary in exact order for all 16 verbs, with the one documented exception of chained `move`/`copy` batches whose later pairs depend on rows placed by earlier pairs of the same call.

### 7. A hidden row and a missing one get the same proof

The gates word a hidden row and a missing one alike (`not_found`, `rights.py:861-873`, `:925-945`), and so do `restore` (`permit`, `backend.py:953-967`) and `destroy` (`trash.py:466-468`, `:734-735`). Because each judgement function is the verb's own code path, a proof gives the same external refusal for hidden and missing rows. Internal statement counts can still differ by a read or two (a hidden newest deleted row in `restore` reads the caller's own newest at `trash.py:379-381`; a hidden deleted directory checks `road` at `backend.py:965`), exactly as the verb already does; `admits` adds no side channel the verb does not already have.

### 8. `RecorderStorage` answers `admits`

`RecorderStorage` (`tests/support/base_doubles.py:107-231`) implements `async def admits(self, op: Op, *, authority: Authority | None = None, **kwargs: Any) -> Outcome`, recording `("admits", {"op": op, **kwargs})` and `authority` via `_answer` and returning `Outcome(ops=(op,))`, so it satisfies `SupportsAdmits` beside `SupportsHolds` (`:223-224`).

### 9. No verb's answer changes, and only one statement is added at the trash head

Every one of the 16 mutating verbs answers every call identically to `dev` at `4cfbc4a`: the same rows, the same refusals (kind, path, `data["vfs.target"]`, severity, message, retryable, and data keys) in the same order, and the same warnings. Every verb issues the same statements in the same transaction under the same locks, with one addition: `destroy` at `TRASH_ROOT` by a non-system caller issues the single bounded `LIMIT 1` `SELECT` of decision 4 inside its serialized transaction, after `_posture_below_open`. (In `chmod`, `_lock` moves ahead of `_gate` inside the same transaction; every pre-update statement remains a `SELECT` with the same count.)

## Cost

Costed against the reference deployment in `AGENTS.md`. In this pull request nothing calls `admits` except tests, so the live cost at the reference deployment is one bounded `SELECT ... LIMIT 1` per retention pass at `TRASH_ROOT` run by a non-system caller, served by `ix_vfs_entries_deleted_at` and `ix_vfs_entries_trash_root` (`src/vfs/models/rows.py:498`, `:513`), riding on the **per corpus** multiplier (once per retention pass).

What one `admits` proof will cost once the policy spec calls it (per covered change by a non-system caller, about 37,500 agent changes/day plus up to ~45,000 daytime named-service writes/day; all counts EXECUTED on SQLite at `4cfbc4a` in `probes/output.md` sections 1–3, with unfenced-proof adjustment where noted):

| Verb and caller shape | Statements of one proof | Grows with batch size N? | Notes |
|---|---|---|---|
| `write` (named caller, cached rights) | 4 `SELECT`s at N = 1, 10, 100, 1,000, 10,000 (EXECUTED) | No | Chunked by `membership_budget` |
| `write` prelude refusal, `destroy` bad address, `add_member`, `remove_member` | 0 (EXECUTED) | No | Pure checks; no session opened |
| `edit`, `chmod`, `mkdir`, `delete(cascade=False)`, `mkedge`, `rmedge` | Constant: 4–6 `SELECT`s at N = 1, 10, 100 (INFERRED from EXECUTED verb pre-write counts 6–8 less `opening`/`_lock`/`serialize` and body reads) | No | Chunked by `membership_budget` |
| `delete(cascade=True)` on directories, covering grant | Constant (verb pre-write 7 at N = 1, 10, 100; EXECUTED) | No | `covers_subtree` short-circuits `subtrees` |
| `delete(cascade=True)` on directories, open posture / no covering grant | Linear: +1 per directory (verb pre-write 8, 17, 107 at N = 1, 10, 100; EXECUTED) | **Yes** | One `subtrees` read per directory the caller's own grants do not cover |
| `restore` passing files, any grant shape | Constant: 4 (verb pre-write 6 less `serialize` and `opening` at N = 1, 10, 100; EXECUTED) | No | Chunked live + deleted fetch |
| `restore` passing directories, covering grant | Constant: 5 (verb pre-write 7 less `serialize` and `opening` at N = 1, 10, 100; EXECUTED) | No | `covers_subtree` short-circuits |
| `restore` passing directories, open posture / no covering grant | Linear: +1 per directory (verb pre-write 8, 17, 107 at N = 1, 10, 100; EXECUTED) | **Yes** | One `subtrees` read per directory not covered by caller's grants |
| `restore` refused for hidden files | Linear: +4 per target — 9 at N = 1, 45 at N = 10, 405 at N = 100 (verb counts 11, 47, 407 less `serialize` and `opening`; EXECUTED) | **Yes** | `permit` calls `missing()` per refused target (`rights.py:861-873`) |
| `move`, `copy`, covering grant on sources and destinations | Constant (verb pre-write 16 for move, 14 for copy at N = 1, 10, 100; EXECUTED) | No | `covers_subtree` short-circuits both `subtrees` and `admit_destinations` |
| `move`, `copy`, open posture / no covering grant | Linear: +3 per pair (verb pre-write 17, 44, 314 for move; 15, 42, 312 for copy at N = 1, 10, 100; EXECUTED) | **Yes** | Per uncovered pair: 1 `subtrees` read on source + 2 `posture_beneath` reads in `admit_destinations` (`authorized.py:190`) |
| `destroy` at a trash path | 3–4 (cached gate + newest deleted + members) | No | Single path |
| `destroy` at `TRASH_ROOT`, non-system | 3–4 (cached gate + `_posture_below_open` + `LIMIT 1` read) | No | Stops at first non-open row |
| `grant`, `revoke`, `set_posture` | Cached gate + `posture_rows` (+ `_hole_beneath` page for `grant`/`revoke` if uncovered) | No | Single path; no revision bump |

**Doubling vs replacement.** A proof that passes is followed by the verb, so its reads — including the linear per-target reads above when a caller has no covering grant — are paid twice; a proof that refuses ends the call in the policy spec, so it replaces the verb's reads and does not add to them. Every individual SQL statement is bounded by `membership_budget` or `arm_budget` (no unbounded `IN` list or expression depth on SQLite or Postgres). The linear statement counts on uncovered `delete`, `restore`, `move`, and `copy` are the verbs' own pre-existing profile today; the future direction, for the verbs and `admits` together, is one chunked `subtrees` judgement, one chunked `missing` pass, and one batched `posture_beneath` read over all targets in a call.

**Per lock:** none is taken by `admits`; inside `destroy` at `TRASH_ROOT` by a non-system caller, `serialize`'s lock row is held for one extra bounded `LIMIT 1` read. **Per index visit and per file write (in this PR):** nothing.

## Left as it is

- **The kernel's use of `admits`** (`admits_refusal` in `src/vfs/mounts.py`, policy invocation, and multi-mount narrowing): belongs to [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md).
- **Per-target reads in `subtrees`, `missing`, and `admit_destinations`:** existing verb debt, documented in Cost with its future direction.
- **Intra-batch chained `move` and `copy` post-mutation checks (`admit_created`, `admit`):** kept in `transfer_rows` (decision 1).
- **Unmerged changes on open branches (such as PR #129 `move`/`copy` replace/overwrite or `write` body-acceptance changes):** this spec assumes only `dev` at `4cfbc4a`. Once `judgements.py` lands, any future change adding a replace/overwrite flag to `move`/`copy` or a new prelude check to `write` updates the verb's single judgement function so the verb and `admits` stay aligned by construction.
- **`holds`:** stays unchanged as the mount-management question.

## Tests

Every test is written and seen failing before the implementation, counts states or statements, and never reads a clock.

`tests/support/grants_contract.py`, in `GrantsContract` (with `SupportsAdmits` added to `GrantsBackend`), which runs on SQLite, `InMemoryStorage`, and Postgres (`POSTGRES_CONTRACTS`, `tests/storage/test_conformance.py:215`):

- `test_admits_agrees_with_each_verb_on_rights`: for each case, `admits` is called and then the verb is called on the same state; when the verb succeeds, `admits` returned `Outcome` with `ops=(op,)`, `success is True`, and `errors == []`; when the verb refuses within its judgement, `admits` returned `ops=(op,)` and the exact same errors (`kind`, `path`, `severity`, `message`, `retryable`, `data.get("vfs.target")`, and sorted `data` keys) in the same order. Callers: for 14 verbs (`write`, `edit`, `chmod`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `grant`, `revoke`, `set_posture`), a named caller refused on rights, a named caller admitted, anonymous under a closed posture, and anonymous under an open posture; for `add_member` and `remove_member`, a named caller and both anonymous callers, each refused: `14 * 4 + 2 * 3 = 62` cases. Added cases: a two-row `restore` of one unpermitted row and one stale `if_vids` key in both orders; `restore` and `destroy` of a hidden row, a visible-but-unwritable row, and a missing row (verifying hidden and missing produce identical proofs — the leak test); `destroy` at `TRASH_ROOT` under a closed posture and over an expired set with a member below `read_write`; `destroy(path=Path("/work/a.md"))` refused `invalid`; `write` of one bodiless entry (`Entry(path=..., source="bytes")`) at an unwritable path, append of two files, append with `executable=True` (`APPEND_STATES_NO_BIT`), and append with `ABSENT`; `rmedge` whose target the caller cannot name (`admits` succeeds, verb answers a warning); `grant` with unlawful principal `"*"` refused `invalid`; and the documented exception case: chained `copy` and `move` of `(/work/a/sub -> /work/x/sub), (/work/x -> /work/c)` under a `read` posture at `/work/c/sub`, where `admits` succeeds and the verb refuses `permission_denied` at `/work/c/sub` and rolls back.
- `test_admits_changes_nothing`: entry rows, grant rows, membership rows, labels, and revisions read before and after every call of `admits` above are equal.
- `test_admits_judges_only_changing_verbs`: `admits("read", path=Path("/work/a.md"))` returns `Outcome(ops=("read",), ...)` with `ErrorKind.invalid` and detail `admits judges a changing verb; read is not one`, and passing an unexpected keyword (including `request_key="k"`) or omitting a required keyword raises `TypeError`.

`tests/storage/database/test_judgement_answers.py` (new), with a fixture `tests/fixtures/judgements/answers.json` recorded in the build's first commit from `dev` before any refactor:

- `test_each_verbs_answers_are_unchanged`: for all 16 verbs across every case of the agreement test plus one success case each, `result.success`, `len(result.rows)` (or `grants`/`members` counts for `Grants`), and for each error `kind`, `path`, `severity`, `message`, `retryable`, `data.get("vfs.target")`, and sorted `data` keys, in order, equal the fixture. Recorded on SQLite; Postgres is covered by `GrantsContract` and the existing conformance suite in CI.
- `test_each_verbs_statements_are_unchanged_but_the_heads_one_read`: for the same cases on SQLite, the SQL statements each verb issues, by first word, equal the fixture, except `destroy` at `TRASH_ROOT` by a non-system caller, which issues exactly one more `SELECT`.

`tests/storage/database/test_authorized.py::test_admits_for_a_write_issues_four_reads`: a named caller with cached rights, one file, on SQLite: `admits("write", ...)` issues 4 statements, all `SELECT`, 0 `INSERT`/`UPDATE`/`DELETE`.

`tests/storage/database/test_trash.py`:

- `test_a_destroy_at_the_head_refuses_before_it_purges`: a non-system caller, an expired set with one member below `read_write`: `permission_denied` at `TRASH_ROOT` and 0 `DELETE` statements.
- `test_the_heads_read_and_the_purge_share_one_cutoff`: a spy on `trash.retention_cutoff` counts 1 call for a non-system caller's pass at `TRASH_ROOT`, and rows on either side of that cutoff are judged by `destroy_plan` iff the purge meets them.
- `test_a_restore_plan_and_the_verb_agree`: for the restore cases of the agreement test, `restore_plan`'s refusals equal the verb's errors.
- `test_a_refused_restore_proof_grows_by_four_reads_a_target`: `admits("restore", paths=...)` by a caller who may not see the rows issues 4 more statements per target (36 more at 10 targets than at 1), and at 1 target issues exactly the verb's count minus 2 (skipping `serialize` and `opening`: 9 at 1 target and 45 at 10 on SQLite), pinning both so any profile change fails loudly.

`tests/storage/test_protocol.py::test_the_database_storages_answer_admits`: `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage` each satisfy `SupportsAdmits`; `admits` is not in `storage_ops(...)` or any `capabilities()` set.

`tests/results/test_answers.py`: update `_UNROUTED` and `by_answer[Outcome]` to include `"admits"` so `test_every_verb_has_one_answer_type`, `test_each_public_verb_declares_its_answer`, and `test_a_refusal_built_by_hand_is_the_tables_type_or_the_one_it_is_handed` pin `SupportsAdmits.admits -> Outcome`.

`tests/base/test_dispatch.py::test_the_recorder_answers_admits`: `RecorderStorage.admits` records one call and answers `Outcome(ops=(op,))` with `success is True`.

Every existing test of all 16 verbs passes unchanged.

## Scope

One pull request on `dev`.

In:

- `src/vfs/storage/backends/database/judgements.py` (new): `Judged[P]`, preludes (`write_prelude`, `destroy_prelude`), all 16 judgement functions, and the dispatch table `DatabaseStorage.admits` reads.
- `src/vfs/storage/backends/database/backend.py`: `admits`; each of the 16 mutating verbs calls its prelude and judgement where it judges today; `permit`, `reach`, and `hint` move to `judgements.py`.
- `src/vfs/storage/backends/database/modes.py`: `chmod_rows` accepts the `gate` callback and invokes it right after `_lock`.
- `src/vfs/storage/backends/database/trash.py`: `restore_plan`, `RestorePlan`, `retention_cutoff`, `destroy_plan`, `DestroyPlan`, the head's `LIMIT 1` read, and `judged=True` at `TRASH_ROOT`.
- `src/vfs/storage/backends/database/writes.py`: `bodiless_refusals` split out of `measured_entries`.
- `src/vfs/storage/backends/database/rights.py`: `grant_judgement`; `_membership_refusal` renamed `membership_refusal`.
- `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`: `ADMITS` and `SupportsAdmits`.
- `src/vfs/results/__init__.py`: `"admits": Outcome` in `ANSWERS` and the `refused` overload.
- `tests/support/base_doubles.py`: `admits` on `RecorderStorage`.
- `tests/support/grants_contract.py`, `tests/storage/database/test_judgement_answers.py`, `tests/fixtures/judgements/answers.json`, `tests/storage/database/test_authorized.py`, `tests/storage/database/test_trash.py`, `tests/storage/test_protocol.py`, `tests/results/test_answers.py`, `tests/base/test_dispatch.py`.

Local gate: the test files above, `uv run ruff check`, `uv run ruff format --check`, `uv run ty check`, and `uv run pytest tests/lint -q` (and `scripts/docs.sh check` if any public docstring under `src/vfs/` is exported). CI Postgres legs run `GrantsContract` against real Postgres servers.

Out: everything in [the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md) and the step-class spec; chunking `subtrees`, `missing`, and `admit_destinations`; any unmerged `move`/`copy` overwrite flags.

## What the docs must say

The docstrings of `SupportsAdmits` and `DatabaseStorage.admits`: what a proof answers (`Outcome` with `ops=(op,)`), that it runs the verb's own judgement function, that it writes nothing and takes no lock, what snapshot and cache revalidation it reads, the TOCTOU window between `admits` and the verb, and one sentence stating the sole single-snapshot exception (chained `move` or `copy` pairs whose source subtree contains rows placed by an earlier pair of the same call are still judged in `transfer_rows` and refused/rolled back there). The docstring of `destroy_rows`: the head is judged by one `LIMIT 1` read over the same `retention_cutoff` before the purge. No published docs page changes: `SupportsHolds` is on no page (`vfs.storage` is not exported to the docs app), and `SupportsAdmits` joins it there.

## Earlier decisions this reverses

None of `dev`'s. Compared to the 2026-12-06 draft of this spec (`dee699c5`, reviewed with verdict "Not yet"):

- **Review H1 (chained `move`/`copy`):** reversed the claim that `admits` and the verb can never disagree on one snapshot; decision 1, decision 2, decision 6, the docstrings, and the agreement test now state and pin the exact chained-transfer boundary (`admit_created` and `admit` in `transfer_rows`).
- **Review M1 (Cost table growth):** corrected the Cost table with EXECUTED counts from `probes/per_target_growth.py` showing linear growth for uncovered `delete(cascade=True)`, passing `restore` of directories, `move`, and `copy`, and noting the doubling-vs-replacement rule.
- **Review L1 (error comparison fields):** widened `test_each_verbs_answers_are_unchanged` to compare `kind`, `path`, `severity`, `message`, `retryable`, `data.get("vfs.target")`, and sorted `data` keys.
- **Review L2 (refused restore proof count):** corrected the pinned counts from the verb's 11/47 to the unfenced proof's 9/45 (verb minus 2, +36 delta at 10 targets).
- **Review L3 (cutoff helper):** named `retention_cutoff(trash_days: int) -> datetime` in `trash.py`.
- **Review L4 (argument validation):** explicitly specified `TypeError` on unexpected or missing arguments, matching the storage method.
- **Review L5 (membership placement):** removed the incorrect "prelude" label for `add_member`/`remove_member`; the check stays first inside `_execute_write` in the verb, and `admits` calls it directly with no session.
- **Drift from `57c61c88` to `4cfbc4a`:** added `chmod` (16 verbs total), `write`'s `APPEND_STATES_NO_BIT` prelude check, `Outcome` / `ANSWERS["admits"]`, `paths=` replacing `observations=`, and dropped the retired `MODULE_LINE_BASELINE` scope item.

## Not checked

- Postgres: no server was run locally; the agreement test runs on the Postgres legs in CI.
- Whether SQLite's and Postgres's query planners choose the composite index plan vs scan on the head's `LIMIT 1` query under millions of tombstones; both `ix_vfs_entries_deleted_at` and `ix_vfs_entries_trash_root` exist (`src/vfs/models/rows.py:498`, `:513`), and the query stops at the first non-open row.
- `restore_rows` and `destroy_rows` were read in full (`trash.py:320-504`, `:719-842`) and their splits verified by inspection, not yet compiled or executed in code.

## Choices to confirm

1. **Chained `move`/`copy` intra-batch boundary (review H1).** Options: (a) keep `admit_created` and `admit` in `transfer_rows` and document this as the single snapshot exception of `admits`, or (b) simulate `transfer_rows`'s full pair ladder in memory inside `admits` (or run in a rolled-back writer transaction). Taken: (a), because (b) either takes writer/serialization locks on a read proof or duplicates `transfer_rows` as a second engine ([research/prior-art.md](research/prior-art.md), section 6); reversible later if a virtual planner is ever extracted for `transfer_rows` itself.
2. **Does `admits` resolve rights cached or fresh?** Taken: cached and revalidated in the read session (`cached=True`), with no lock, matching read verbs and `holds`. Fresh for grant verbs would require taking the admin lock.
3. **Does a proof of `restore` and `destroy` return their absence answers (`not_found`)?** Taken: yes, every refusal of the plan, so hidden and missing rows remain indistinguishable to a proof (decision 7).
4. **Does `destroy` at `TRASH_ROOT` judge its expired rows before purging?** Taken: yes, by one bounded `LIMIT 1` read sharing `retention_cutoff(trash_days)` with the purge, keeping the purge's check as a `judged=True` redrive guard (decision 4).
5. **What `admits` answers for a non-mutating verb.** Taken: `Outcome(ops=(op,), ...)` with `ErrorKind.invalid` (decision 6). Answering success would falsely claim a read was proven when nothing was judged.
6. **Where `chmod`'s `_lock` runs relative to `_gate`.** Taken: `_lock` first, then the `gate` callback (`judge_chmod`), aligning `chmod_rows` with `delete_rows`, `restore_rows`, `destroy_rows`, and `transfer_rows`, keeping pre-update statement counts identical and reading `opening()` after row-lock waits on Postgres. Reversible: resolving `_gate` before `_lock` would require splitting `judge_chmod` into two calls.

## One line

Each of the 16 changing verbs' rights judgements (and every refusal that can share its answer) becomes one function called by the verb where it judges today and by `SupportsAdmits.admits -> Outcome` in a lock-free read session, with no verb's answer changed, one `LIMIT 1` read added at the trash head, and chained intra-batch `move`/`copy` post-mutation checks explicitly bounded to `transfer_rows`.
