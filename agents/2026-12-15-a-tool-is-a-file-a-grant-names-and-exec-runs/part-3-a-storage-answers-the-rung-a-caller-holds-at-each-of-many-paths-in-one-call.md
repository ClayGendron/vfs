# A storage answers the rung a caller holds at each of many paths in one call

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-3-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 3 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from [the spec of a caller's rung at many catalogue paths](../2026-11-25-a-callers-rung-at-many-catalogue-paths-is-one-chunked-statement-per-budget-slice/spec.md), last checked at `27f3d24d`, and from decision 18 of [the job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), which that source was to extend and which is not built. Every claim about the tree below is read on `dev` at `c279eb26`. `dev` at `29591618`, which builds the session spec, was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 6 on the session's folder join, now built, and the resolution `rung_at` reads; decisions 5 and 7 on a caller with no name inside a sealed region; and "Left as it is" on the resolution and its cache. The restated decisions have not been reviewed. The probe was run again on the merged tree with the default in-memory storage and printed what it printed before. Every count quoted from a run is from [the probe](probes/part_3_what_holds_costs_for_one_path_and_for_many.py), whose [output](probes/part_3_output.md) is beside it. The method is named `rungs_at` here, where the plan and both sources say `holds_all`; the section "Earlier decisions this reverses" says why, and it is choice 1.

## The outcome wanted

A listing of `/bin` holds three names: one the caller cannot see, one it may list and one it may read. The listing asks the root storage one question and gets back three rungs: `none`, `list` and `read`. The paths the storage is asked are seam addresses, `/.vfs/bin/<name>` for the tool a caller names `/bin/<name>`, by part 2's decision 5 and the ruling of 2026-12-15 on the root's layout; every path beneath `/.vfs` in this part is one, and each was run at that address. From that one answer it leaves the first name out, shows the second as a bare name and serves the third its manual. The answer is the same whether a name holds a stored row or exists only in a process's catalogue. A listing of 10,000 names costs the same number of statements as a listing of three.

## Builds on

- **`SupportsHolds.holds`**, on `dev`: one caller, one level, one path, and the path "need not hold a row, because a grant or a posture above it decides" (`src/vfs/storage/protocol.py:679-700`). The database storage runs it in a read session (`src/vfs/storage/backends/database/backend.py:1355-1360`) through `held` (`rights_reads.py:51-62`) and `grant_refusal` (`rights.py:983-1024`).
- **The path-only judgement**, on `dev`: the everyone level of a path is `label_of` over the posture rows of its ancestors and itself (`labels.py:212`), and a caller's compiled rights at a rung say whether they reach a path at that level (`Resolution.at`, `rights.py:227`; `Rights.reaches`, `src/vfs/storage/grants.py:477`).
- **The chunked posture read**, on `dev`: `posture_chain` deduplicates, sorts and cuts the keys by the membership budget, and `posture_rows_for_chunks` issues one statement a chunk (`posture_chain`, `rights.py:441-456`; `labels.py:148-171`). The predicate is `membership` (`membership.py:43`), the one function a later change of the key-list form replaces.
- **One question a protocol**, on `dev`: `SupportsHolds`, `SupportsAdmits` and `SupportsOpenPostures` each declare one method (`protocol.py:679`, `:707`, `:753`), and the kernel asks `isinstance` of each.
- **The seal of `/tmp` and the session's folder join**, at `29591618`: on a root storage that keeps session folders, `resolve_authority` takes `keeps_folders` and seals `/tmp` out of every caller's rights but the system's before it caches the compile (`src/vfs/storage/backends/database/rights.py:413-459`, `:498-499` there). A call made through a session is then joined with its folder in memory, after the cache: everything beneath the folder at every rung, and the folder itself at `list` and `read` alone (`Resolution.through`, `rights.py:249-271` there; `Rights.with_folder`, `src/vfs/storage/grants.py:494` there). Inside the sealed region the everyone level counts for nothing (`Rights.reaches`, `grants.py:539-545` there). `holds` reads the same resolution, since `gate_for` passes the storage's `keeps_folders` (`src/vfs/storage/backends/database/backend.py:1091`, `:1148` there).
- **The off-loop pool**, on `dev`: a call that judges `MEASURE_OFFLOAD_ITEMS` items or more takes one hop to the pool (`src/vfs/offload.py:108`, `:222-234`).

## Terms

- **Rung.** One of the six levels a caller can hold at a path, lowest first: `none`, `list`, `read`, `add`, `contribute`, `read_write` (`RUNGS`, `src/vfs/ops.py:331`).
- **Posture.** A grant row whose principal is everyone. A path's everyone level is the level of the deepest posture row at or above it.
- **Posture key.** A path or an ancestor of one, as the posture read binds it. `/.vfs/bin/publish` has four: `/`, `/.vfs`, `/.vfs/bin` and itself.
- **Catalogue.** The names a process holds that are no stored row: a host's registered tools, a connected server's tools.
- **Membership budget.** The number of keys one statement may bind, `membership_budget(profile, parameter_budget)`; run, it is 32,668 on the SQLite storage.

## What the code does today

Run on 2026-12-15 on the root storage of the default file system, after `set_posture / none`, `set_posture /.vfs/bin list`, a grant of `contribute` to ann at `/.vfs/bin/publish` and a grant of `read` to ann at `/.vfs/bin/report`.

- **One `holds` is one read session.** After one warm call it issued a `BEGIN` and one read for the system (the posture rows), three reads for a named caller (the principal's revision, the relabels in flight, the posture rows) and six for a caller with no name, whose rights were not yet cached, since the warm call was the named caller's. The review ran a caller with no name warm, and it issued three.
- **Asking once a name grows with the names.** For ann, 1 name issued 4 statements, 10 names 40 and 200 names 800: three reads and a `BEGIN` each time, with the same two reads of the caller's own rights repeated for every name.
- **`holds` answers one rung at a time.** It says whether the caller holds the level asked. The highest rung is found only by asking again: ann held `contribute` at `/.vfs/bin/publish`, `read` at `/.vfs/bin/report`, `list` at `/.vfs/bin/other` and `none` at `/.vfs/mcp/x/tools/t`, each read by asking `holds` from the top rung down, up to five calls a name.
- **A path with no row is judged like one with a row.** None of the four tool paths holds a row. `/docs/a.md`, which does, answered `read` for ann by a grant, and `/docs/b.md`, which does not, answered `none`.
- **The refusal of `holds` says which of three things is wrong.** Asked for `read` where ann holds `list`, it answered `vfs.permission_denied`; where ann holds `none`, `vfs.not_found`; and for a caller with no name, `vfs.unauthenticated`.
- **Many names share their keys.** 3 names beneath `/.vfs/bin` have 6 distinct posture keys, 1,000 have 1,003 and 10,000 have 10,003. 10,000 tools of 64 servers beneath `/.vfs/mcp/<server>/tools` have 10,131.
- **`holds` asked for the level `none` raises.** Run by the review and again for this text: `holds(path, level="none")` raises `KeyError: 'none'` for the system and for a named caller. The compiled rights hold the five grantable rungs alone (`rights.py:207-229`).
- **Every class in `ANSWERS` is read by the answer codec when the database storage is imported.** The walk is built at import (`src/vfs/storage/backends/database/replays.py:647-649`), and a field with no rule there raises `TypeError`; the review ran it on a class with a field typed `dict[Path, Rung] | None`. The one output schema a served vfs advertises is built from the same table (`src/vfs/mcp/schemas.py:508-511`).
- **Nothing answers the question for many paths.** The storage has neither `holds_all` nor `rungs_at`. The job spec's decision 18 specifies `holds_all(paths, level, authority) -> Result` as "holds `level` at every path", with the refusal of the first path that fails; it is not built.
- **Three test doubles implement `holds` alone** (`tests/support/base_doubles.py:234`, `tests/base/test_mount_authority.py:264`, `:284`), and one place asks `isinstance(storage, SupportsHolds)` (`src/vfs/mounts.py:406`).

## The problem

Parts 4, 11 and 14 list names that are no stored row and must show each caller only what that caller holds. A listing of stored rows reads the caller's rights with the rows; a catalogue has no rows to read them with. The one question a storage answers today is for one path and one level, so a catalogue of 10,000 names asked at two levels is 20,000 calls and 60,000 reads, each repeating the same resolution of the same caller. At the reference deployment's 150,000 verb calls a day, a listing that costs in proportion to the catalogue and not to one statement is the cost AGENTS.md rejects: a read must cost in proportion to what it returns, and no statement count may grow with a batch. An answer of "all of them or the first refusal", which is what the job spec's `holds_all` gives, cannot filter a mixed catalogue at all.

## Decisions

1. **A storage that keeps grants answers `rungs_at`, declared by a protocol of its own.** `SupportsRungsAt` is a runtime-checkable protocol in `src/vfs/storage/protocol.py` with one method:

    ```python
    async def rungs_at(self, *, paths: Sequence[Path], authority: Authority | None = None) -> Rungs: ...
    ```

    `paths` are in the storage's own coordinates and need hold no row. It is not a routed verb: the kernel asks it, as it asks `holds`. Reason: the question is new and has one answer shape of its own. Precedent: `SupportsHolds`, `SupportsAdmits` and `SupportsOpenPostures` are one method each, so a storage or a test double that answers `holds` alone keeps passing `isinstance(storage, SupportsHolds)`.
2. **The answer is `Rungs`, an `Outcome` whose `rungs` maps every distinct path asked to the highest rung the caller holds there.** `Rungs` is declared beside `Grants` in `src/vfs/results/grants.py`, with `rungs: dict[Path, Rung] | None = None`. The mapping holds one entry for each distinct path, in first-input order, and a path the caller holds nothing at is present with `none`. An empty `paths` answers an empty mapping. Its `ops` is `(RUNGS_AT,)`, where `RUNGS_AT: Final = "rungs_at"` stands in `protocol.py` beside `HOLDS` and `ADMITS`. `Rungs` is not registered in `ANSWERS` (`src/vfs/results/__init__.py:86`): that table names the answers read from a payload, a stored answer or the wire, and `rungs_at` is none of them, since it is asked in process and its answer is never stored or sent. A refusal is built as `refused(RUNGS_AT, error, answer=Rungs)`, and the docstring of `ANSWERS` gains one sentence saying so. `SupportsRungsAt` and `RUNGS_AT` are exported from `vfs.storage` and `Rungs` from `vfs.results`; none is exported from `vfs`. It has no rows, no length and no merge, as `Grants` has none. Reason: one answer serves every threshold, so a listing reads `list` and `read` from one call; and a key for every path asked means a consumer never mistakes a path left out for a path refused. The source's `level` threshold, which omitted paths below it, is not carried.
3. **Success means the question was answered, and it authorizes nothing.** A consumer reads the mapping and compares each rung with the rung it needs. Reason: a successful `holds` means "the caller holds it", and a method that returned the same class for a different meaning would be read wrongly once; a class named `Rungs` with no verdict of its own cannot be. The type is the guard: `Rungs` is never returned by `holds`, and `holds` never returns `Rungs`. Every path asked is a key and `none` is a non-empty string, so neither `path in rungs` nor the truth of `rungs[path]` says the caller holds anything; a consumer compares `LEVEL_RANK[rungs[path]]` with the rank it needs, and the docstring of `Rungs` says so.
4. **The mapping is published only when the whole read succeeds.** A failed resolution of the caller or a classified backend failure in any chunk answers the failure with `rungs=None`, even when earlier chunks succeeded. `rungs_at` runs under no wall: it passes `Deadline.never()` to `posture_chain` and `posture_rows_for_chunks`, as `unauthenticated_refusals` does (`rights.py:432-434`), so those two are its only failures. A storage that is not ready answers its refusal with `rungs=None` for every caller, the system and the empty call included. A consumer that finds `rungs` is `None` shows nothing and serves nothing. Reason: a lookup that failed must not become an empty or half-authorized catalogue. Carries the source's decision 4.
5. **Each path is judged by the path-only judgement `holds` uses.** The caller is resolved once. The posture rows of the distinct keys are read once. For each distinct path the answer is `rung_at(authority, resolution, postures, path)`, a new function of `rights.py`: `read_write` for the system; otherwise the highest of `GRANTABLE_LEVELS` whose compiled rights reach the path at `label_of(postures, path)`, where a caller with no name is held to the everyone level except inside a sealed region, where it holds `none`; otherwise `none`. The sealed region is `/tmp` on a root storage that keeps session folders, and `Rights.reaches` already ignores the everyone level inside it (`src/vfs/storage/grants.py:539-545` at `29591618`), so the rule needs no branch of its own. So the answer follows the deepest posture at or above the path, each subject's own grants and its groups', and the intersection across the subjects of the call. A stored row's owner, a stored label that a posture change has not yet reached and a visible descendant give nothing at the path asked. Reason: a catalogue name has no row, so a judgement that read a row's columns would answer differently for a name that happens to hold one. Carries the source's decision 3.
6. **`rungs_at` and `holds` never disagree.** For every path, every caller and each of the five grantable rungs, on one snapshot, `holds(path, level)` succeeds exactly when the rung `rungs_at` answers for that path is at or above `level`. `grant_refusal` keeps its signature and its three refusals, and the agreement test and the oracle test are what hold it and `rung_at` together. `holds` at `none` raises today; that is outside this part and is written up as [a spec of its own](../2026-12-15-holds-asked-for-the-level-none-answers-and-does-not-raise/spec.md). `rung_at` takes its `Resolution` from `resolve_authority` called with the storage's `keeps_folders`, as `holds` does through `gate_for` (`src/vfs/storage/backends/database/backend.py:1091`, `:1148` at `29591618`). So on a root that keeps folders it sees the seal of `/tmp` and, for a call made through a session, the folder join, both built at `29591618` (`src/vfs/storage/backends/database/rights.py:448-459`, `:498-499` there). Reason: two functions that judge rights are two places for one rule, and the session spec adds a session's own folder to the compiled rights before the one judgement of rights runs (`Resolution.through`, `rights.py:249-271` at `29591618`); `rungs_at` reads the same compiled rights and so inherits whatever that judgement holds.
7. **The system holds `read_write` at every path, and a caller with no name holds the everyone level.** For the system, once the storage is ready, the answer is built with no session and no statement, by a branch of its own; the empty call is answered the same way. For a caller with no name the rung at a path is the everyone level there, which is what `holds` refuses below with `vfs.unauthenticated`, except inside a sealed region, where it is `none` whatever posture stands there. At `29591618` every authority but the system's is sealed out of `/tmp` on a root that keeps session folders (`src/vfs/storage/backends/database/rights.py:425-428` there), a caller with no name included. Reason: it is `holds`'s answer, rung by rung; run, a caller with no name held `list` beneath a posture of `list` and `none` elsewhere.
8. **The statement count is one resolution of the caller and one posture read for each budget slice of distinct keys.** Let `K` be the number of distinct posture keys of the paths asked and `B` the membership budget. A successful call for a named caller issues the reads of one resolution, which are two when the caller's rights are cached, and `ceil(K / B)` posture reads. Keys are deduplicated across the whole call before they are cut, so a repeated path adds no key and 10,000 names beneath one directory add 10,003. The chunks are `posture_chain`'s and the read is `posture_rows_for_chunks`'s. No entry, content or version table is read. Reason: AGENTS.md, "No statement may grow unboundedly with batch size". Carries the source's decision 5, with the count stated for both engines: `B` is 32,668 on each.
9. **The key-list form is today's, and a later form changes nothing here.** The predicate is `membership(column, chunk, profile)`, an `IN` list cut by the budget. [A key list as one bound array](../2026-11-21-a-key-list-is-one-array-bind/spec.md) waits until after 0.1.0 and replaces that one function. Reason: the source made the array bind a prerequisite; the chunked read is built, bounded and pinned, and waiting for a change that follows the release would hold three parts of this work behind it.
10. **A call of `MEASURE_OFFLOAD_ITEMS` paths or more builds its keys and judges its paths off the event loop, in two hops.** The count is of `paths` as given, before deduplication. The first hop deduplicates, builds the ancestor chain, sorts it and cuts it; the second judges every path and builds the mapping. The posture read lies between them, as in the scoped read gate, which makes two hops around its one chunked read (`src/vfs/storage/backends/database/scoped_gate.py:99`, `:103`, `:107`). The first hop runs before the read session opens and the second after it closes, so a connection is held for the reads alone. Below the count both steps run inline, and the system's and the empty call's answers make no hop. What stays on the loop and grows with the paths is the compile and the bind of each chunk's key list, which is the standing profile of the posture read (`labels.py:157-159`). Reason: at 10,000 paths the chain is 10,003 keys sorted and 10,000 paths judged against up to five rungs, and the loop that does it is the loop every other caller's call waits on.
11. **No cap is declared on the number of paths.** A call holds its distinct paths, their keys and the posture rows found, which is `O(U + K)` for `U` distinct paths. A catalogue asks for the names of one page at a time, so a call is bounded by a page; a caller that passes more is served and pays for what it passed. Reason: AGENTS.md, "Never design toward a hard scale cap".
12. **A storage that keeps no grants declares nothing, and what the kernel then shows is part 4's.** `rungs_at` is answered by the database storage, which is every shipped storage. A third party's storage that keeps grants and does not answer it is a storage whose catalogue cannot be filtered. Reason: this part adds a question and its answer; who is asked, and what is shown when nobody can be, belongs to the part that lists.
13. **The aggregate the job spec names is not built here.** "Does one principal hold one rung at every one of these paths" is `rungs_at` and a comparison, and the refusal for the first path that fails is `holds` of that one path. The second part of spec 3 builds it where it is used. Reason: one read of rights for many paths is the costly half and is built once; the aggregate has no caller until the job exists.

## Cost

The multiplier is the verb call: about 150,000 a day, of which a listing of a catalogue is some share nobody has measured.

| What is asked | Today, by `holds` once a name and once a level | With `rungs_at` |
|---|---|---|
| 3 names, `list` and `read` | 6 calls, 18 reads | 1 call, 3 reads |
| 200 names, `list` alone | 200 calls, 600 reads (run) | 1 call, 3 reads |
| 10,000 names beneath `/.vfs/bin`, `list` and `read` | 20,000 calls, 60,000 reads | 1 call, 3 reads: 10,003 keys in one slice of 32,668 |
| 100,000 names beneath one directory | 200,000 calls | 1 call, 2 reads of the caller and `ceil(100,003 / 32,668) = 4` posture reads |

If every one of the day's 150,000 calls were a listing of 10,000 names, the day would cost 450,000 reads, three a call; the same day by `holds` would cost nine billion.

In memory, for `N` paths asked, `U` distinct and at most `D` components deep: `N` insertions to deduplicate, at most `U × (D + 1)` prefixes visited to build the keys, a sort of `K` keys, and for each path one walk of its posture chain and at most five searches of the caller's compiled spans. Each is an operation on a path of at most `MAX_PATH_LENGTH` bytes.

The reads are one read session. It takes no writer lock, writes nothing, and holds no lock another caller needs: it is the read session `holds` runs in today, and by decision 10 it is open for the reads and not for the pure work on either side. The figure of three reads a call is the warm named caller's. On the generic floor the budget is at most 1,000 keys a statement (`dialects.py:589`, `:693`), so 10,003 keys are at least 11 posture reads there. A posture change committed while it runs is seen or not seen whole, by the snapshot the read session already gives `holds`.

## Left as it is

- **`holds`**, its signature, its three refusals and its one caller in `src/vfs/mounts.py:406`.
- **`admits`**, which judges one changing call and knows the rows; neither serves for the other.
- **The `can_read` and `can_write` fields a `stat` or an `ls` stamps on a stored row** (`caller_rights.py`): they are judged with the row's own columns, the owner floor included, and answer for rows, where `rungs_at` answers for paths.
- **`grants`, the verb that lists grant rows**, and every routed verb. No verb, schema column, dialect budget or public result field of a verb is added.
- **The resolution of a caller and its cache**, as `29591618` has them, the seal of `/tmp` and the folder join included.

## Tests

Each is written first and seen failing. Counts and states, never clocks. A conformance row runs on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set.

- `GrantsContract::test_rungs_at_maps_each_distinct_path_to_its_highest_rung`, in `tests/support/grants_contract.py`: distinct names are given all six rungs by postures and grants; the names are passed out of order with repeats; the mapping holds each distinct name once, in first-input order, at its rung, `none` included. An empty `paths` answers an empty mapping and no error. The system answers `read_write` for every name. The trusted default of a storage called with no authority answers as the system.
- `GrantsContract::test_rungs_at_agrees_with_holds_at_every_grantable_rung`: over the same world, for every name, each level of `GRANTABLE_LEVELS` and four callers (named, a member of a group, no name, one acting for two subjects), `holds(path, level).success` equals `LEVEL_RANK[rungs[path]] >= LEVEL_RANK[level]`. The level `none` is not asked of `holds`. On a root that keeps session folders, the same holds for a fifth caller, a named caller through a session, and for every caller at `/tmp`, at the session's folder, beneath the folder, and beneath another session's folder.
- `tests/storage/database/test_rights.py::test_rungs_at_agrees_with_the_pointwise_oracle`: seeded cases of `random_world` in both layouts of `tests/support/grant_worlds.py`, probing the root, stored and unstored names and names that share a prefix with a granted path, compare the mapping with the pointwise oracle of `tests/support/oracles/grants.py` for each set of subjects and with the everyone rank for a caller with no name. The oracle shares no code with `rungs_at`.
- `GrantsContract::test_rungs_at_reads_no_row_and_no_stale_label`: a stored file its caller owns sits under a posture narrowed while its stored label is still the old, higher one, beside an absent sibling under the same grants; the two answer the same rung, and that rung is the new posture's. Of two subjects in one call, one is given a deeper grant; the call's rung does not rise.
- `GrantsContract::test_rungs_at_reads_each_slice_of_keys_once`, marked `slow`: 10,000 names beneath one directory, with repeats, in one call after a warm call. The test attaches its own `before_cursor_execute` listener, which keeps each posture read's parameters, since `recorded` in `tests/support/statements.py` keeps the text alone. The posture reads bind the 10,003 keys once each and no key twice; the number of posture reads is `ceil(K / B)`; with the budget narrowed so that `K` is `B - 1`, `B` and `B + 1`, the count is 1, 1 and 2; the reads that are not posture reads are the same as one `holds` issues for the same caller; and the system and the empty call issue no rights read. It runs on SQLite and on Postgres, and is skipped on the memory leg, which is the SQLite engine.
- `tests/storage/database/test_rights.py::test_rungs_at_publishes_no_mapping_on_failure`: a caller whose groups nest past the depth budget, a classified failure injected on the second posture chunk, and a storage that is not ready asked as the system, each answer the error with `rungs` `None`.
- `tests/storage/database/test_rights.py::test_rungs_at_hops_at_the_item_threshold`: with `call_offloaded` spied, a call of `MEASURE_OFFLOAD_ITEMS - 1` paths makes no hop and a call of `MEASURE_OFFLOAD_ITEMS` makes two; the system's call of the same size makes none; and no connection is checked out while either hop runs.
- `tests/storage/test_named_storages.py::test_the_generic_floor_answers_rungs_at`: the generic floor answers a mixed mapping on its fixture dialect.
- `tests/storage/test_protocol.py::test_rungs_at_is_a_protocol_of_its_own`: `DatabaseStorage` is a `SupportsRungsAt`; a double the test defines itself, with `holds` alone, is a `SupportsHolds` and is not a `SupportsRungsAt`. The shared `RecorderStorage` is not used, since part 4 may give it `rungs_at`.
- `tests/results/test_grants.py::test_rungs_round_trips_and_refuses_merge_and_truth`: `Rungs` round-trips through its JSON form with its mapping, refuses `merge`, and `bool()` of it raises as for every answer. `tests/results/test_answers.py` is unchanged and stays green, since `ANSWERS` is unchanged, and a case there pins that `Rungs` is absent from it.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because a protocol and an answer class gain docstrings; and the Postgres leg through the `db_test` skill.

## Scope

In: `src/vfs/storage/protocol.py` (the protocol and `RUNGS_AT`), `src/vfs/storage/__init__.py` (the two exports), `src/vfs/results/grants.py` and `src/vfs/results/__init__.py` (`Rungs`, its export, and one sentence in the docstring of `ANSWERS`; no row of the table), `src/vfs/storage/backends/database/rights_reads.py` (the question), `rights.py` (`rung_at`), `backend.py` (the delegate), and the test files named. `replays.py` and `src/vfs/mcp/schemas.py` are not touched.

Out, and where each goes:

- Who asks `rungs_at`, in what slices, and what a name's rung lets a caller see: parts 4, 11 and 14.
- Rebasing a mount's paths. The catalogue's rights are the root storage's, and its paths are the root's own.
- The aggregate for the job: the second part of spec 3 (decision 13).
- A key list sent as one bound array: after 0.1.0.
- The same question on a served vfs or over MCP. It is a storage's method and no verb.

## What the docs must say

- The docstring of `SupportsRungsAt`: the question, that a path need hold no row, the coordinates, the order of the mapping, that `none` is an entry, that success authorizes nothing, and that a failure carries no mapping. It gives the three-name example of the outcome.
- The docstring of `Rungs`: its one field, what `None` means, and that a rung is compared by rank and never by truth or by membership.
- The docstring of `SupportsHolds` gains one sentence that names `rungs_at` as the question for many paths.

## Earlier decisions this reverses

- **The name `holds_all` and the argument `per_path=True`** of the source's decisions 1 and 2, and the plan's own table, which is corrected with this part. One method that answered "the caller holds all of these" by default and "here is what the caller holds" on a flag would give `success` two meanings on one name. The source itself says of the second mode that "a consumer must read the mapping to authorize a path"; a consumer that forgot would authorize everything. `rungs_at` has one meaning and a class of its own.
- **The `level` threshold** of the source's decision 2, by decision 2 here.
- **The `rungs` extra on a bare `Result`** of the source's decision 2. On `dev` an answer is a typed subclass of `Outcome`, and `Rungs` is one.
- **The job spec's decision 18 as the owner of the method**, by the plan and decision 13. That decision's aggregate stands and is built with the job.
- **The array bind as a prerequisite**, by decision 9.
- **A method added to `SupportsHolds`**, which both sources take, by decision 1.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-3-plan-review.md) ended "Not yet", with one finding ranked High, three Medium and nine Low. Each is answered in the text above, and none is left open.

- **H1, `Rungs` registered in `ANSWERS` breaks the import of the database storage and changes the served output schema.** Decision 2: `Rungs` is not registered, and a refusal is built with `answer=Rungs`. The fact is under "What the code does today", the pin is in Tests, and Scope names the two files left untouched.
- **M1, the deadline of decision 4 has no source.** Decision 4: `rungs_at` runs under no wall, and its failures are the two it names.
- **M2, one hop cannot hold the work of decision 10.** Decision 10: two hops, with the posture read between them, counted before deduplication. Its test asks for none below the count, two at it, and none for the system.
- **M3, the agreement of decision 6 includes the level `none`, where `holds` raises.** Decision 6 and its test: the five grantable rungs. The raise is a fact above, and the fix is [a spec of its own](../2026-12-15-holds-asked-for-the-level-none-answers-and-does-not-raise/spec.md).
- **L1, the six reads of a caller with no name are a cold count.** "What the code does today" says so, and Cost names the warm figure.
- **L2, the shared function is not named.** Decision 5 names `rung_at`, and decision 6 says what holds it and `grant_refusal` together.
- **L3, whether the system's answer waits for the storage to be ready.** Decisions 4 and 7: a storage that is not ready refuses every caller, and once ready the system and the empty call use no session.
- **L4, the name constant and the exports.** Decision 2: `RUNGS_AT`, and what `vfs.storage` and `vfs.results` export.
- **L5, the count test cannot read parameters from the shared spy, and the protocol test must not use the shared double.** Tests: a listener of its own, and a double of its own.
- **L6, the tests are not named by node.** Tests: each is named.
- **L7, the connection held across the pure work.** Decision 10 and Cost: the first hop runs before the read session opens and the second after it closes.
- **L8, a consumer may read the mapping by truth or by membership.** Decision 3 and the docstring of `Rungs`. The test that a path at `none` is not shown belongs to part 4's leak test.
- **L9, three citations.** Corrected under "Builds on" and in decision 10.

## Not checked

- Nothing was built and no test was run. The statement count of decision 8 is read from `held`, `grant_refusal`, `posture_chain` and `posture_rows_for_chunks` and from the probe's count of one `holds`; it was not measured for `rungs_at`.
- The Postgres leg was not run. The budget of 32,668 was read from the SQLite storage in the probe and from AGENTS.md for Postgres.
- The two reads of a named caller's resolution are the warm count. A cold resolution, a caller in nested groups and a caller with several subjects read more, and that count was not taken.
- `rung_at` was not written here. The review's sketch of that rule, built from the functions this text names, agreed with `holds` at 20 paths, five rungs and six callers, and again with two relabels held pending; the sketch is the review's and is not in the repository.
- The seal of `/tmp` and the folder join were read in the code at `29591618`; how `rungs_at` answers inside them was not run, and the agreement test above is what holds it.
- The share of verb calls that list a catalogue is not known.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **The name and the shape of the question.** The side taken: a method `rungs_at(paths, authority)` on a protocol of its own, answering `Rungs`, a mapping of every path to its highest rung. The other side is the sources': `holds_all(paths, level, authority, per_path=False)` on `SupportsHolds`, whose default answers the aggregate and whose flag answers a mapping thresholded at `level`.
2. **Whether the mapping holds a path the caller holds nothing at.** The side taken: it does, at `none`, so every path asked is a key. The other side omits it, which makes the mapping smaller and makes "left out" mean "refused".
3. **Whether this part also builds the job's aggregate.** The side taken: it does not (decision 13).

## One line

A storage that keeps grants answers `rungs_at`: for one caller and many paths, the highest rung held at each, from one resolution of the caller and one posture read for each 32,668 distinct keys, in agreement with `holds` at every rung.
