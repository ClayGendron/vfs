# A search over a mount holding pending or unrendered bytes entries reports their count on its result, as the index pass does

A draft written on 2026-11-25 against `dev` at `27f3d24d`, reviewed on 2026-12-04 ([the review](reviews/2026-12-04-spec-review.md)) and trued to `dev` at `bd9bc4d1`, where nothing of it is built (EXECUTED, `grep -rn pending_rendering src/` finds nothing). No roadmap story names it; the map of this conversion leaves it unplaced, fitting gate `b` under domain E, whose goal ends "this domain is about defaults, truth-telling and pins" ([the roadmap](../../context/standards/roadmap.md), line 567). It is converted from [the binary bodies spec](../../context/specifications/archive/152-binary-bodies-and-text-renderings/spec.md), the open item at line 90 and item 3 of its progress note at line 188, through [the study of that source](../2026-11-25-the-backlog-converted/studies/051-162/152-binary-bodies-and-text-renderings.md), open choice 9, and [the reassessment](../2026-11-25-the-backlog-converted/reassessment/bodies-and-mounts.md) at unit 152-2. It rests on slices A and B of the source, which are built, and on nothing that is not built. It is one landing.

## The outcome wanted

An agent, a developer or a pipeline that searches straight after writing PDFs, Office files or images gets, beside the ranked rows, one warning for each mount whose search scope holds bytes entries still waiting for a rendering. The warning says how many there are as a field, says whether that number is exact or a floor, is marked retryable, and names `refresh`. Once an index pass has rendered the rows, the warning is gone. A caller with partial rights, named or anonymous, is told only about rows it may read. A search whose scope holds no pending binary answers exactly as it does today, with the same number of statements.

## Builds on

- Slices A and B of [the binary bodies spec](../../context/specifications/archive/152-binary-bodies-and-text-renderings/spec.md), built on `dev`. They hold the bytes body, the `render_status` column, the render stage, its `unrendered` count and the retryable warning the pass adds when that count is above zero.
- Unit 152-1, built on `dev` as decision 5 of [the write preconditions spec](../2026-11-20-write-takes-preconditions-and-an-append/spec.md): a write of the bytes a row already holds is `unchanged` and keeps its rendering. It makes pending rows rarer. This spec does not need it.
- [The scan-tier rights spec](../../context/specifications/archive/2026-11-12-the-scan-tier-reveals-nothing-about-rows-a-caller-cannot-read.md), built: its decision 1 makes the scan tier's cut count only rows the caller may read, and its decision 5 keeps the scan tier's records' reason words and data keys.
- [The SQLite and Postgres spec](../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md), built: the engines served are SQLite and Postgres, and an unknown dialect on the generic floor.
- The vid line, landed on `dev` (`128d50b0`); `search.py` holds 990 lines with it (EXECUTED, `wc -l`).
- Open branches that edit `search.py` beside this spec, none merged (EXECUTED, `git diff --name-only origin/dev...<branch>` over every remote branch on 2026-12-04): `a-cascade-leaves-no-row-a-concurrent-write-created-beneath-it`, `the-meta-root-is-synthesized-and-refuses-every-write-beneath-it`, `the-vector-leg-reads-its-index-on-every-supported-postgres-version` and `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`; two bulk-insert branches edit `render.py`. This spec's edit to `search.py` is a few lines beside the scan tier and the error list, and its edit to `render.py` is one new banner group, so each merge is a local one. Unit 179-1, the conformance mixins, is not on `dev` (EXECUTED: no `QuerySearchRows` and no `tests/fixtures/conformance/rows.txt`), so the new conformance rows are methods of `StorageContract` and `GrantsContract` as the tree has them.

## Terms

- **Pending**: a bytes entry whose `render_status` is `pending`. It has been written, and no render stage has reached it yet.
- **Unrendered**: the index pass's word for the count of live pending rows. This spec uses the word for the same rows and for nothing else.
- **Admitted rows**: the scan tier's nominees that passed the call's gates. Every admitted row is inside the search's scope and readable by the caller.
- **Floor**: a count known to be no greater than the true count, because the scan that produced it stopped early.

## What the code does today

Every fact is at `bd9bc4d1` unless it says otherwise.

- A write of bytes stores the row with `encoded` false, `indexable` false and `render_status` `pending` (READ, `src/vfs/storage/backends/database/writes.py:1371-1374`, and `encoded_at_creation` at `src/vfs/models/entry.py:47`). The row has no content row until a pass renders it, so neither leg of `search` and not the overlay has text for it.
- The pass counts the live pending bytes rows (`count_unrendered`, READ, `src/vfs/storage/backends/database/render.py:395-400`), reports the count as `unrendered` in its `rendering` extra, and adds a record of kind `vfs.unavailable`, severity `warning`, retryable, when the count is above zero (READ, `src/vfs/storage/backends/database/maintenance.py:346-354` for `rebuild`, `:599-603` for `refresh`). `read` of a pending binary adds the same kind, severity and retry flag per row (READ, `src/vfs/storage/backends/database/reads.py:984-1004`).
- `refresh` renders exactly the pending rows: without `regenerate` the render selection reads `render_status = 'pending'` alone (READ, `render.py:166-181`; called with `regenerate=False` at `maintenance.py:571`).
- A search says nothing of pending rows. EXECUTED at `27f3d24d` (a scratch probe, a PDF and a PNG written as bytes): the result is successful, lists the one text file, and carries an empty error list. At `bd9bc4d1`, `grep -n unrendered` finds nothing in `search.py` or `grep.py` (EXECUTED), and the failing tests of this build show the same answer (EXECUTED).
- The search already reads every pending binary in its scope. The scan tier's nominee fetch selects content-kind rows that are `NOT encoded` (READ, `src/vfs/storage/backends/database/scope.py:328-329`), under the caller's view (`:330`, `:371`), and the search keeps the rows its gates admit (READ, `src/vfs/storage/backends/database/search.py:441`).
- Under a projection the admitted rows carry no `render_status`. The fetch selects the caller's mask plus `FETCH_RIDE` (READ, `scope.py:70`, `:329`); `render_status` is in the default mask (READ, `reads.py:104`) and not in the ride.
- A search of the trash view admits tombstoned rows. No pass renders a tombstoned row: both render reads require `deleted_at IS NULL` (READ, `render.py:179`, `:399`).
- The facade keeps records and drops a storage's extras but `legs`. READ: `_rank_fanout` sets `errors` from every mount's records and `legs` alone (`src/vfs/base.py:3135-3150`).
- When no row in the store awaits the index, the search skips the scan tier: `pointer_with_overlay` answers an overlay-emptiness verdict in the statement it already issues (READ, `src/vfs/storage/backends/database/indexing.py:513-534`), and `skip_verified` keeps the nominee fetch from running (READ, `search.py:414-420`). A pending binary is `NOT encoded`, so any store holding one runs the scan tier already.
- `search.py` holds 990 lines against a ceiling of 1,000 (EXECUTED, `wc -l`; READ, `tests/lint/test_code_shape.py:83`). `backend.py` is held at exactly 1,565 and `base.py` at 3,222 by the line allowlist (READ, `tests/lint/allowlist.py:27-28`), so neither may grow. `render.py` holds 427 lines.

## The problem

A caller that searches right after an upload gets a clean, successful answer that silently leaves out every binary written since the last pass. It cannot tell an answer over every file in its scope from one with holes. The pass and `read` already say it; `search` is the one verb that reads text across many entries and stays silent. The constitution fails a pattern that "forces an agent to guess, retry blindly, or parse prose to learn state" ([the constitution](../../context/standards/constitution.md), line 92). At the reference deployment the hole is common, not rare: a partial index pass runs every 15 minutes, so a binary written in working hours waits up to 15 minutes, and overnight the 10,000-file batches keep thousands of rows pending between passes.

## Decisions

### 1. A search says on its own result how many bytes entries in its scope still await a rendering

The count rides the result the search already returns, never a second call. Reason: the constitution's Article 2, as quoted under The problem. Precedent: the index pass's `unrendered` count and its retryable warning (`maintenance.py:346-354`, `:599-603`), and the study's lean on open choice 9, which holds on `dev`.

### 2. Only pending rows are counted

The count is of admitted rows whose `render_status` is `pending`, the meaning `unrendered` has in the pass. A row a renderer settled without text (`empty`, `unsupported`, `unavailable`, `encrypted`, `corrupt`, `failed`) is not counted: a retry does not change it, and it states its own status on `ls`, `stat` and `read`. A key for those can be added to the record later without changing this one. Option taken: pending rows only, under `unrendered`. Options not taken: pending rows plus the settled states without text, each under the pass's own key, which is reachable from this one by adding keys, an addition the beta allows (the roadmap's decision D2, line 17); and one merged count of every bytes row without text, which would give `unrendered` a second meaning.

### 3. The count is of the search's own scope as the caller may read it, never of the whole mount

The rows counted are the admitted rows: inside the call's `globs`, `ext` and scope channels, past its exclusions, and inside the caller's view. A mount-wide count would tell a caller how many binaries sit in subtrees it cannot read, and it would move when a hidden row is written. This departs from the pass's population and from the words "over a mount" in the unit's title. Reason: every verb call is judged against row-level grants (AGENTS.md, the reference deployment's Rights row). Precedent: decision 1 of the scan-tier rights spec, which already makes the nominee fetch exact under the view.

### 4. The count is read off the admitted rows in memory; no statement is added

A pending bytes row is `NOT encoded`, so the nominee fetch already returns it. The count is one pass over the admitted list. Option taken: read the count off the rows already fetched. Option not taken: a separate counting statement, which adds a round trip to every search and would spell the scope and the rights clauses a second time, a second place for a leak. `count_unrendered` stays the pass's and is not called by a search. Reason: a read costs in proportion to what it returns (AGENTS.md, the per-verb-call multiplier), and a read never waits on anything new.

### 5. `render_status` rides the search's nominee fetch whatever the caller projected, and the caller's mask does not change

`search_rows` passes `fetched | {"render_status"}` as the `fetched` argument of `entries_for_scan`. Under the default mask the statement is unchanged; under a narrower projection it gains one select-list column and nothing else, so the number of statements is unchanged on every path. The observations are still built from the caller's own `fetched`, through `projected` and `mask` (`search.py:473-474`, `_observe` at `:922`), so no row gains a field the caller did not ask for. `FETCH_RIDE` is not widened, so grep's statements and the plan store's recorded grep statements (`tests/support/plan_store.py`) are untouched. Option taken: the ride, which keeps the count the same whatever columns are asked for. Option not taken: no count under a projection that omits `render_status`, which would make the warning depend on the mask, a change a caller sees. Reason: the count must not depend on the columns asked for, and a select-list column spends no bind parameter.

### 6. The count rides one record per mount, and the facade is not changed

The pass carries its counts in a `rendering` extra, but the facade drops every storage extra except `legs`, so an extra would reach a caller of `storage.search` and never a caller of `vfs.search`. A record reaches both, stamped with its mount as `source`, and two mounts' records stay two facts because their sources differ. A search across mounts carries one record per mount with pending rows in scope; no sum is computed. Option taken: a record. Option not taken: a `rendering` extra plus a facade change, which edits `base.py`, held at its exact count. Precedent: the search's other notes, which are records with a `reason` data key (`backend.py`).

### 7. The record is `vfs.unavailable`, severity `warning`, retryable, with no path

It is built with `classified(ErrorKind.unavailable, severity=Severity.warning, retryable=True, detail=..., data=...)` and no `path`, so its locus is the mount. `success` is unaffected. The warning severity is defined as "loss or caveat on record — rows present are trustworthy" (`src/vfs/results/kinds.py:118`), which is this case, and it is what the pass and `read` say of the same rows. Option taken: `warning`, as the pass and `read` say of the same rows. Option not taken: `info`, as the search's "no embedding provider" note is. Either is one argument at one call site.

### 8. The record's facts are three data keys, and its detail names `refresh`

`data` is exactly `{"reason": "pending_rendering", "unrendered": <count>, "exact": <bool>}`. `reason` is the discriminator the search's other notes carry; `unrendered` is the pass's key with the pass's meaning; `exact` is decision 9's. No `leg` key is carried, because a pending row is missing from every leg, not from one. The detail is `"<count> binaries in scope are still pending a rendering and not searched; run refresh"`, with `"1 binary in scope is"` for a count of one, prefixed with `"at least "` when `exact` is false. `refresh` is named because it is the pass that renders exactly the pending rows (`render.py:166-181`). The words `read` uses ("run rebuild", `reads.py:993`) are left as they are. Reason: a record's facts are structured fields, never prose (`src/vfs/results/envelope.py:252`, "a kind, a locus and fields — never prose").

### 9. The count is exact only when the scan was whole; otherwise it is a floor; a search that never ran the scan tier adds no record

`exact` is `completed and not nominees.overflow and not deadline.expired()`, taken right after the gate judgement (`search.py:438`) and before `_overlay` reassigns `completed` (`:442`). The three terms are the three ways the scan tier stops short: the fetch cut at `SCAN_TIER_BUDGET`, a judgement left unfinished, and a fetch that stopped between statements at the wall (`scope.py:363`). No record is added when the count is zero, even on a cut scan, and none when the scan tier did not run (the store held no row awaiting the index, or the wall had passed before it): the wall and truncation records already on the result say what was cut. Under a partial view the cut counts only readable rows, so `exact` false says nothing about rows the caller cannot read.

### 10. The record is built in `render.py` and attached in `search.py`; `backend.py` and `base.py` are not edited

`render.py` gains one public function, `unrendered_records(rows: Sequence[Mapping[Any, Any]], *, exact: bool) -> list[ResultError]`, in a banner group of its own, "What a search says of the rows still pending", between the landing group and the internal helpers. It counts the rows whose `render_status` equals `"pending"` and returns an empty list for zero, else one record by decisions 7 and 8. `render.py` owns the word `unrendered` and the predicate `render_status == "pending"`, so the pass and the search cannot drift on what is counted. `search_rows` calls it and puts its records after the truncation records, beside the search's own records. `search.py` grows by at most 8 lines, to at most 998 on `dev`. `backend.py` and `base.py`, held at their exact counts, are not touched. Reason: the line allowlist (`tests/lint/allowlist.py:27-28`) and AGENTS.md's Code smells on duplicated code.

### 11. A search of the trash view adds no record

When the call's scope is the trash view (`gated.trashed`), no count is taken. The admitted rows there are tombstoned, no pass renders a tombstoned row, so "run refresh" would be false and the retry flag would promise what cannot happen. The pass's `unrendered` counts live rows only, and the search keeps that population. Reason: the record's retry flag must be true of every row it counts.

### 12. Each new test names the mutation it guards in its docstring, and the mutant ledger gains no row

The testing standard asks each pin to record its mutation in its docstring (`context/standards/testing.md`). The ledger holds bugs that once survived the whole suite (`context/standards/mutant-ledger.md:3`); a new behaviour's pins are not that. Each mutation under Tests is applied under AGENTS.md's safe-restore rule and its test seen failing.

### 13. The bounded read that serves the count is the scan tier's existing nominee fetch, on both engines

On SQLite and on Postgres the rows counted come from the scan tier's nominee fetch: a `NOT encoded` content-kind seek that the composite index `ix_vfs_entries_encoded_kind` (`src/vfs/models/rows.py:475`) serves on both engines, with the profile's rarity hint holding the seek on SQLite, each statement capped at `SCAN_TIER_BUDGET + 1` rows (`scope.py:365`). The rows it visits are the rows awaiting the index inside the scope, never the corpus, and the cap bounds them; where the cap cuts, decision 9 marks the count a floor on the record. When no row awaits the index, the scan tier does not run at all (What the code does today), so the count costs nothing. Reason: a read costs in proportion to what it returns, and `search` runs about 15,000 times a day against 10,000,000 files at the reference deployment.

## Cost

- **Statements: none added.** The multiplier is per verb call: about 150,000 calls a day with `search` under a tenth, so under 15,000 searches a day and under 2 a second at the 20-a-second peak. Each adds zero statements, which a counted test pins (Tests, item 4).
- **Bind parameters: none added.** The ride is a select-list column. The chunk sizes the nominee fetch is cut by (`membership_budget`, `arm_budget`, `chunked`) are computed from its predicates and the view's packed groups alone (`scope.py:330-360`), so every statement keeps its width under SQLite's and Postgres's budgets as `DialectProfile` declares them.
- **Bytes on the wire: one column, only under a projection.** `render_status` is `String(16)` (`src/vfs/models/rows.py:454`). Each scan-tier statement returns at most `SCAN_TIER_BUDGET + 1` rows, so the column adds at most about 400 KB to a statement that already carries `path`, `name`, `size_bytes` and the rights fields for the same rows. Under the default mask the column is already fetched.
- **One loop in memory.** One comparison per admitted row, bounded by the shared declared budget `SCAN_TIER_BUDGET`, on rows already held. No budget of this spec's own is declared.
- **Per file write, per index visit, per batch, per corpus: nothing.** No write path, pass or builder changes.
- **Per lock: nothing.** The change issues no statement, takes no lock and waits on none. The search stays SELECTs in one read session, and a read still never waits on a writer.
- **Plans.** The nominee fetch already selects columns outside every index, so one more column cannot turn an index-only plan into a table read (INFERRED, `scope.py:329`, `rows.py:454-492`).

## Left as it is

- Bytes rows a renderer settled without text stay in the scan tier for good, scanned and never scored. That is the standing decision 17 of the scan-tier rights spec records for bodies never encoded, and this spec does not change it.
- The facade, the storage protocol, `entries_for_scan`, `FETCH_RIDE` and `count_unrendered`.
- No architecture page changes and no component is added, so the spec carries no diagram.

## Tests

Written first and seen failing, counts and states, never clocks. Each docstring names its mutation (decision 12). Bytes are written with `Entry(path=..., data=...)` and a body no renderer claims, so no test depends on which renderers are installed; where a settled status is asserted, the test asserts the row left `pending`.

1. `tests/storage/database/test_render.py::TestUnrenderedRecords::test_only_pending_rows_are_counted`: given one row for each render status and one whose status is null, the function returns one record with `unrendered` 1; without the pending row it returns an empty list. Mutation: `is not None` in place of `== "pending"`.
2. `tests/storage/database/test_render.py::TestUnrenderedRecords::test_a_floor_is_marked_on_the_record`: with `exact=False` the record's `data` holds `exact` false and its detail begins "at least"; kind, severity and retry flag are decision 7's. Mutation: `exact` dropped from `data`.
3. `tests/storage/database/test_search.py::TestUnrendered::test_pending_binaries_in_scope_add_one_record_with_their_count`: over an indexed store with two pending binaries, the search is successful, lists the rows it listed before they were written, and carries exactly one record whose kind, severity and retry flag are `vfs.unavailable`, `warning` and true and whose `data` equals `{"reason": "pending_rendering", "unrendered": 2, "exact": True}`. Mutation: the records left out of the error list.
4. `tests/storage/database/test_search.py::TestUnrendered::test_the_count_adds_no_statement`: the same query issues an equal number of statements, with exactly one nominee fetch, over a store holding one pending binary, many pending binaries, and one dirty text file in their place, statistics statements left out by `tests/support/statements.py::is_statistics_statement`; over a store with nothing awaiting the index the search issues no nominee fetch. Mutation: a `count_unrendered` call added to the search.
5. `tests/storage/database/test_search.py::TestUnrendered::test_the_count_follows_the_scope_and_its_exclusions`: one pending binary under `/docs` and two under `/src`; `globs=("/docs/**",)` reports 1, `globs_not=("/docs/**",)` reports 2, and a scope holding none carries no record of that reason. Mutation: the nominee rows counted in place of the admitted rows.
6. `tests/storage/database/test_search.py::TestUnrendered::test_a_projected_search_counts_and_keeps_its_mask`: with `columns=frozenset({"path"})` over two pending binaries the record says 2, and no observation's `populated` holds `render_status`. Mutation: the ride left out.
7. `tests/storage/database/test_search.py::TestUnrendered::test_settled_binaries_and_text_stores_carry_no_record`: a text-only store, and a store whose two binaries `refresh` has settled (each asserted to have left `pending`), carry no record of that reason. Mutation: the predicate widened to every bytes row.
8. `tests/storage/database/test_search.py::TestUnrendered::test_a_cut_scan_reports_a_floor`: with `search_module.SCAN_TIER_BUDGET` patched to 2 and three pending binaries, the record holds `unrendered` 2 and `exact` false, beside the `overlay budget` truncation record. Mutation: `exact` fixed at true.
9. `tests/storage/database/test_search.py::TestUnrendered::test_an_unfinished_gate_judgement_reports_a_floor`: with the gate judgement patched to report itself unfinished, a scoped search carries the record with `exact` false. Mutation: the judgement term dropped.
10. `tests/storage/database/test_search.py::TestUnrendered::test_a_search_that_skips_the_scan_tier_reports_no_count`: with the wall at zero seconds, over a store with a pending binary, the result carries the wall record and no record of that reason. Mutation: the record built before the scan-tier guard.
10a. `tests/storage/database/test_search.py::TestUnrendered::test_a_scan_that_ends_past_the_wall_reports_a_floor`: with the deadline's clock moved past the wall after the nominee fetch, the record holds `exact` false. It checks a state, not a duration, and it is the one test that pins the deadline term of `exact`. Mutation: the deadline term dropped.
11. `tests/storage/database/test_trash.py::TestTrashView::test_a_trash_view_search_reports_no_pending_count`: after a pending binary is deleted, `search(globs=("/.vfs/trash/**",))` carries no record of that reason. Mutation: the trash guard removed.
12. `tests/base/test_search_merge.py::test_each_mounts_pending_binaries_are_reported_under_its_own_source`: a facade search across two `InMemoryStorage` mounts, `/a` with one pending binary and `/b` with two, carries two records of that reason whose `source` and `unrendered` are (`/a`, 1) and (`/b`, 2).
13. The storage contract, on every leg: `tests/support/storage_contract.py::StorageContract::test_search_counts_the_pending_binaries_in_its_scope_until_a_pass_settles_them`. After two binaries are written the record says 2 with `exact` true, the same holds under `columns=frozenset({"path"})`, and after `rebuild` there is no record of that reason. Nodes: `tests/storage/test_conformance.py::TestMemoryConformance::<name>`, `::TestSqliteConformance::<name>` and `::TestPostgresConformance::<name>`, the Postgres leg run with `VFS_TEST_POSTGRES_URL` set.
14. Leak test, on every leg: `tests/support/grants_contract.py::GrantsContract::test_hidden_pending_binaries_never_reach_a_search_count`, under `@needs("grant", "search", "write")`, with both verbs' scan tier cut at 3. In the grants world, after two pending binaries are written under `/pub` and five under `/hr` (which sort first) as the system actor, `bob`'s record counts 2 with `exact` true, and writing three more under `/hr` leaves every field of `bob`'s answer equal; with the root posture `read` and `/hr` posture `none`, anonymous's record counts the same 2 with `exact` true; the system actor's record holds 3 with `exact` false. Nodes: the same name under `TestMemoryConformance`, `TestSqliteConformance` and `TestPostgresConformance`. This row replaces the earlier draft's `pending_store` helper and its single-leg leak test: the contract row runs the same cut on both engines, with a named caller and anonymous.
15. The line ceiling: the existing `tests/lint/test_code_shape.py::test_a_listed_module_never_grows_and_an_unlisted_one_stays_under_the_ceiling` passes with `search.py` at most 998 lines and `backend.py` and `base.py` at their listed counts.

## Scope

In: `src/vfs/storage/backends/database/render.py` (the function, its banner group, the imports from `vfs.results`, one sentence in the module docstring); `src/vfs/storage/backends/database/search.py` (one import, the ride, the count after the judgement, the records in the error list, one sentence each in the module docstring's freshness paragraph and in `search_rows`'s docstring); `tests/storage/database/test_render.py`, `tests/storage/database/test_search.py`, `tests/storage/database/test_trash.py`, `tests/base/test_search_merge.py`, `tests/support/storage_contract.py`, `tests/support/grants_contract.py`. Gates: `scripts/ci.sh` and `scripts/docs.sh check` on the pull request (docstrings under `src/vfs/` change), and the Postgres leg.

Out:

- A count of the rows settled without text: decision 2.
- The same count on `grep`, which skips the same rows through the same scan tier: [its own draft](../2026-12-04-grep-says-how-many-bytes-rows-it-could-not-read/spec.md) carries it; `unrendered_records` takes any admitted rows, so it adds the count with one call.
- A `rendering` extra on a search result, and a sum across mounts in the facade: decision 6.
- Any edit to `src/vfs/base.py`, `backend.py`, the storage protocol, `FETCH_RIDE`, `entries_for_scan` or `count_unrendered`.
- The words `read` uses for a pending binary: decision 8.
- Making pending rows rarer: [the render-at-write unit](../2026-11-25-a-small-binary-write-renders-its-own-bytes-before-it-returns/spec.md).
- The docs site's account of the record, the render-status page and the glossary: [the documentation unit](../2026-11-25-binary-bodies-are-documented-on-the-docs-site/spec.md).
- How a bytes row prints in a rendered result: [the placeholder unit](../2026-11-25-a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked/spec.md).

## What the docs must say

- `search.py`'s module docstring, in its freshness paragraph: pending binaries among the admitted rows are counted on one retryable record and never scored.
- `search_rows`'s docstring: the record, its three data keys, and that it counts only admitted rows.
- `unrendered_records`'s docstring: the three data keys, the meaning of `exact`, and that its caller hands it only rows the caller of the verb may read.
- `render.py`'s module docstring: one sentence naming the search's use of the count's predicate.
- The caller-facing pages are the documentation unit's.

## Not checked

- Whether a pending row can ever be `encoded`: no write path read sets it so, but every path that resets `render_status` was not traced.

## One line

A search counts the pending bytes entries among the rows its scan tier already read and admitted, and says the number on one retryable warning per mount, exact or marked as a floor, with no statement more and no row counted that the caller cannot read.
