# A storage answers the rung a caller holds at each of many paths in one call

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 3 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from [the spec of a caller's rung at many catalogue paths](../2026-11-25-a-callers-rung-at-many-catalogue-paths-is-one-chunked-statement-per-budget-slice/spec.md), last checked at `27f3d24d`, and from decision 18 of [the job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), which that source was to extend and which is not built. Every claim about the tree below is read on `dev` at `c279eb26`, and every count quoted from a run is from [the probe](probes/part_3_what_holds_costs_for_one_path_and_for_many.py), whose [output](probes/part_3_output.md) is beside it. The method is named `rungs_at` here, where the plan and both sources say `holds_all`; the section "Earlier decisions this reverses" says why, and it is choice 1.

## The outcome wanted

A listing of `/.vfs/bin` holds three names: one the caller cannot see, one it may list and one it may read. The listing asks the root storage one question and gets back three rungs: `none`, `list` and `read`. From that one answer it leaves the first name out, shows the second as a bare name and serves the third its manual. The answer is the same whether a name holds a stored row or exists only in a process's catalogue. A listing of 10,000 names costs the same number of statements as a listing of three.

## Builds on

- **`SupportsHolds.holds`**, on `dev`: one caller, one level, one path, and the path "need not hold a row, because a grant or a posture above it decides" (`src/vfs/storage/protocol.py:679-700`). The database storage runs it in a read session (`src/vfs/storage/backends/database/backend.py:1355-1360`) through `held` (`rights_reads.py:51-62`) and `grant_refusal` (`rights.py:983-1024`).
- **The path-only judgement**, on `dev`: the everyone level of a path is `label_of` over the posture rows of its ancestors and itself (`labels.py:212`), and a caller's compiled rights at a rung say whether they reach a path at that level (`Resolution.at`, `rights.py:227`; `Rights.reaches`, `src/vfs/storage/grants.py:477`).
- **The chunked posture read**, on `dev`: `posture_chain` deduplicates, sorts and cuts the keys by the membership budget, and `posture_rows_for_chunks` issues one statement a chunk (`rights.py:431-434`, `labels.py:148-171`). The predicate is `membership` (`membership.py:43`), the one function a later change of the key-list form replaces.
- **One question a protocol**, on `dev`: `SupportsHolds`, `SupportsAdmits` and `SupportsOpenPostures` each declare one method (`protocol.py:679`, `:707`, `:753`), and the kernel asks `isinstance` of each.
- **The off-loop pool**, on `dev`: a call that judges `MEASURE_OFFLOAD_ITEMS` items or more takes one hop to the pool (`src/vfs/offload.py:108`, `:223-234`).

## Terms

- **Rung.** One of the six levels a caller can hold at a path, lowest first: `none`, `list`, `read`, `add`, `contribute`, `read_write` (`RUNGS`, `src/vfs/ops.py:331`).
- **Posture.** A grant row whose principal is everyone. A path's everyone level is the level of the deepest posture row at or above it.
- **Posture key.** A path or an ancestor of one, as the posture read binds it. `/.vfs/bin/publish` has four: `/`, `/.vfs`, `/.vfs/bin` and itself.
- **Catalogue.** The names a process holds that are no stored row: a host's registered tools, a connected server's tools.
- **Membership budget.** The number of keys one statement may bind, `membership_budget(profile, parameter_budget)`; run, it is 32,668 on the SQLite storage.

## What the code does today

Run on 2026-12-15 on the root storage of the default file system, after `set_posture / none`, `set_posture /.vfs/bin list`, a grant of `contribute` to ann at `/.vfs/bin/publish` and a grant of `read` to ann at `/.vfs/bin/report`.

- **One `holds` is one read session.** After one warm call it issued a `BEGIN` and one read for the system (the posture rows), three reads for a named caller (the principal's revision, the relabels in flight, the posture rows) and six for a caller with no name.
- **Asking once a name grows with the names.** For ann, 1 name issued 4 statements, 10 names 40 and 200 names 800: three reads and a `BEGIN` each time, with the same two reads of the caller's own rights repeated for every name.
- **`holds` answers one rung at a time.** It says whether the caller holds the level asked. The highest rung is found only by asking again: ann held `contribute` at `/.vfs/bin/publish`, `read` at `/.vfs/bin/report`, `list` at `/.vfs/bin/other` and `none` at `/.vfs/mcp/x/tools/t`, each read by asking `holds` from the top rung down, up to five calls a name.
- **A path with no row is judged like one with a row.** None of the four tool paths holds a row. `/docs/a.md`, which does, answered `read` for ann by a grant, and `/docs/b.md`, which does not, answered `none`.
- **The refusal of `holds` says which of three things is wrong.** Asked for `read` where ann holds `list`, it answered `vfs.permission_denied`; where ann holds `none`, `vfs.not_found`; and for a caller with no name, `vfs.unauthenticated`.
- **Many names share their keys.** 3 names beneath `/.vfs/bin` have 6 distinct posture keys, 1,000 have 1,003 and 10,000 have 10,003. 10,000 tools of 64 servers beneath `/.vfs/mcp/<server>/tools` have 10,131.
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
2. **The answer is `Rungs`, an `Outcome` whose `rungs` maps every distinct path asked to the highest rung the caller holds there.** `Rungs` is declared beside `Grants` in `src/vfs/results/grants.py`, with `rungs: dict[Path, Rung] | None = None`. The mapping holds one entry for each distinct path, in first-input order, and a path the caller holds nothing at is present with `none`. An empty `paths` answers an empty mapping. Its `ops` is `("rungs_at",)`, registered in `ANSWERS` (`src/vfs/results/__init__.py:86`). It has no rows, no length and no merge, as `Grants` has none. Reason: one answer serves every threshold, so a listing reads `list` and `read` from one call; and a key for every path asked means a consumer never mistakes a path left out for a path refused. The source's `level` threshold, which omitted paths below it, is not carried.
3. **Success means the question was answered, and it authorizes nothing.** A consumer reads the mapping and compares each rung with the rung it needs. Reason: a successful `holds` means "the caller holds it", and a method that returned the same class for a different meaning would be read wrongly once; a class named `Rungs` with no verdict of its own cannot be. The type is the guard: `Rungs` is never returned by `holds`, and `holds` never returns `Rungs`.
4. **The mapping is published only when the whole read succeeds.** A failed resolution of the caller, a classified backend failure or a deadline passed in any chunk answers the failure with `rungs=None`, even when earlier chunks succeeded. A consumer that finds `rungs` is `None` shows nothing and serves nothing. Reason: a lookup that failed must not become an empty or half-authorized catalogue. Carries the source's decision 4.
5. **Each path is judged by the path-only judgement `holds` uses.** The caller is resolved once. The posture rows of the distinct keys are read once. For each distinct path the everyone level is `label_of(postures, path)`, and the answer is the highest rung, of `RUNGS` from the top, whose compiled rights reach the path at that level, or `none`. So the answer follows the deepest posture at or above the path, each subject's own grants and its groups', and the intersection across the subjects of the call. A stored row's owner, a stored label that a posture change has not yet reached and a visible descendant give nothing at the path asked. Reason: a catalogue name has no row, so a judgement that read a row's columns would answer differently for a name that happens to hold one. Carries the source's decision 3.
6. **`rungs_at` and `holds` never disagree.** For every path, level and caller, `holds(path, level)` succeeds exactly when the rung `rungs_at` answers for that path is at or above `level`. The database storage reaches both through one function that judges a path against resolved rights and posture rows. Reason: two functions that judge rights are two places for one rule, and the session spec adds a session's own right to the compiled rights before "the one judgement of rights" runs (its plan, the section on the one idea, read at `840e4a40`); `rungs_at` reads the same compiled rights and so inherits whatever that judgement holds.
7. **The system holds `read_write` at every path, and a caller with no name holds the everyone level.** For the system the answer is built with no rights read. For a caller with no name the rung at a path is the everyone level there, which is what `holds` refuses below with `vfs.unauthenticated`. Reason: it is `holds`'s answer, rung by rung; run, a caller with no name held `list` beneath a posture of `list` and `none` elsewhere.
8. **The statement count is one resolution of the caller and one posture read for each budget slice of distinct keys.** Let `K` be the number of distinct posture keys of the paths asked and `B` the membership budget. A successful call for a named caller issues the reads of one resolution, which are two when the caller's rights are cached, and `ceil(K / B)` posture reads. Keys are deduplicated across the whole call before they are cut, so a repeated path adds no key and 10,000 names beneath one directory add 10,003. The chunks are `posture_chain`'s and the read is `posture_rows_for_chunks`'s. No entry, content or version table is read. Reason: AGENTS.md, "No statement may grow unboundedly with batch size". Carries the source's decision 5, with the count stated for both engines: `B` is 32,668 on each.
9. **The key-list form is today's, and a later form changes nothing here.** The predicate is `membership(column, chunk, profile)`, an `IN` list cut by the budget. [A key list as one bound array](../2026-11-21-a-key-list-is-one-array-bind/spec.md) waits until after 0.1.0 and replaces that one function. Reason: the source made the array bind a prerequisite; the chunked read is built, bounded and pinned, and waiting for a change that follows the release would hold three parts of this work behind it.
10. **A call of `MEASURE_OFFLOAD_ITEMS` paths or more builds its keys and judges its paths off the event loop.** The deduplication, the ancestor chain, the sort and the per-path judgement are pure steps and run in one hop to the off-loop pool, as the scoped read gate runs its own (`scoped_gate.py:103`). Below that count they run inline. Reason: at 10,000 paths the chain is 10,003 keys sorted and 10,000 paths judged against up to five rungs, and the loop that does it is the loop every other caller's call waits on.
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

The call is a read session. It takes no writer lock, writes nothing, and holds no lock another caller needs: it runs in the read session `holds` runs in today. A posture change committed while it runs is seen or not seen whole, by the snapshot the read session already gives `holds`.

## Left as it is

- **`holds`**, its signature, its three refusals and its one caller in `src/vfs/mounts.py:406`.
- **`admits`**, which judges one changing call and knows the rows; neither serves for the other.
- **The `can_read` and `can_write` fields a `stat` or an `ls` stamps on a stored row** (`caller_rights.py`): they are judged with the row's own columns, the owner floor included, and answer for rows, where `rungs_at` answers for paths.
- **`grants`, the verb that lists grant rows**, and every routed verb. No verb, schema column, dialect budget or public result field of a verb is added.
- **The resolution of a caller and its cache.**

## Tests

Each is written first and seen failing. Counts and states, never clocks. A conformance row runs on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set.

- `tests/support/grants_contract.py`, the mapping: distinct names are given all six rungs by postures and grants; the names are passed out of order with repeats; the mapping holds each distinct name once, in first-input order, at its rung, `none` included. An empty `paths` answers an empty mapping and no error. The system answers `read_write` for every name. The trusted default of a storage called with no authority answers as the system.
- `tests/support/grants_contract.py`, agreement with `holds`: over the same world, for every name, every rung and three callers (named, a member of a group, no name), `holds(path, level).success` equals `LEVEL_RANK[rungs[path]] >= LEVEL_RANK[level]`.
- `tests/storage/database/test_rights.py`, the oracle: seeded cases of `random_world` in both layouts of `tests/support/grant_worlds.py`, probing the root, stored and unstored names and names that share a prefix with a granted path, compare the mapping with the pointwise oracle of `tests/support/oracles/grants.py` for each set of subjects and with the everyone rank for a caller with no name. The oracle shares no code with `rungs_at`.
- `tests/support/grants_contract.py`, no row is read: a stored file its caller owns sits under a posture narrowed while its stored label is still the old, higher one, beside an absent sibling under the same grants; the two answer the same rung, and that rung is the new posture's. Of two subjects in one call, one is given a deeper grant; the call's rung does not rise.
- `tests/support/grants_contract.py`, the count, marked `slow`: 10,000 names beneath one directory, with repeats, in one call after a warm call. With the statement spy of `tests/support/statements.py`: the posture reads bind the 10,003 keys once each and no key twice; the number of posture reads is `ceil(K / B)`; with the budget narrowed so that `K` is `B - 1`, `B` and `B + 1`, the count is 1, 1 and 2; the reads that are not posture reads are the same as one `holds` issues for the same caller; and the system and the empty call issue no rights read. It runs on SQLite and on Postgres, and is skipped on the memory leg, which is the SQLite engine.
- `tests/storage/database/test_rights.py`, failure: a caller whose groups nest past the depth budget, and a classified failure injected on the second posture chunk, each answer the error with `rungs` `None`.
- `tests/storage/database/test_rights.py`, the loop: with `call_offloaded` spied, a call of `MEASURE_OFFLOAD_ITEMS - 1` paths makes no hop and a call of `MEASURE_OFFLOAD_ITEMS` makes one.
- `tests/storage/test_named_storages.py`: the generic floor answers a mixed mapping on its fixture dialect.
- `tests/storage/test_protocol.py`: `DatabaseStorage` is a `SupportsRungsAt`; a double that implements `holds` alone is a `SupportsHolds` and is not a `SupportsRungsAt`.
- A test under `tests/results/`: `Rungs` round-trips through its JSON form with its mapping, refuses `merge`, and `bool()` of it raises as for every answer.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because a protocol and an answer class gain docstrings; and the Postgres leg through the `db_test` skill.

## Scope

In: `src/vfs/storage/protocol.py` (the protocol and its name constant), `src/vfs/storage/__init__.py` (the export), `src/vfs/results/grants.py` and `src/vfs/results/__init__.py` (`Rungs` and its row of `ANSWERS`), `src/vfs/storage/backends/database/rights_reads.py` (the question), `rights.py` (the one judging function `holds` and `rungs_at` share, if it is not already one), `backend.py` (the delegate), and the test files named.

Out, and where each goes:

- Who asks `rungs_at`, in what slices, and what a name's rung lets a caller see: parts 4, 11 and 14.
- Rebasing a mount's paths. The catalogue's rights are the root storage's, and its paths are the root's own.
- The aggregate for the job: the second part of spec 3 (decision 13).
- A key list sent as one bound array: after 0.1.0.
- The same question on a served vfs or over MCP. It is a storage's method and no verb.

## What the docs must say

- The docstring of `SupportsRungsAt`: the question, that a path need hold no row, the coordinates, the order of the mapping, that `none` is an entry, that success authorizes nothing, and that a failure carries no mapping. It gives the three-name example of the outcome.
- The docstring of `Rungs`: its one field and what `None` means.
- The docstring of `SupportsHolds` gains one sentence that names `rungs_at` as the question for many paths.

## Earlier decisions this reverses

- **The name `holds_all` and the argument `per_path=True`** of the source's decisions 1 and 2, and the plan's own table, which is corrected with this part. One method that answered "the caller holds all of these" by default and "here is what the caller holds" on a flag would give `success` two meanings on one name. The source itself says of the second mode that "a consumer must read the mapping to authorize a path"; a consumer that forgot would authorize everything. `rungs_at` has one meaning and a class of its own.
- **The `level` threshold** of the source's decision 2, by decision 2 here.
- **The `rungs` extra on a bare `Result`** of the source's decision 2. On `dev` an answer is a typed subclass of `Outcome`, and `Rungs` is one.
- **The job spec's decision 18 as the owner of the method**, by the plan and decision 13. That decision's aggregate stands and is built with the job.
- **The array bind as a prerequisite**, by decision 9.
- **A method added to `SupportsHolds`**, which both sources take, by decision 1.

## Not checked

- Nothing was built and no test was run. The statement count of decision 8 is read from `held`, `grant_refusal`, `posture_chain` and `posture_rows_for_chunks` and from the probe's count of one `holds`; it was not measured for `rungs_at`.
- The Postgres leg was not run. The budget of 32,668 was read from the SQLite storage in the probe and from AGENTS.md for Postgres.
- The two reads of a named caller's resolution are the warm count. A cold resolution, a caller in nested groups and a caller with several subjects read more, and that count was not taken.
- Whether `held` and `rungs_at` can share one judging function without a change to `grant_refusal`'s refusals was read and not tried.
- What the session branch's part 3 does to `Resolution` was read from its plan and not from its code, which is in progress at `840e4a40`.
- The share of verb calls that list a catalogue is not known.
- No spec review was run on this part.

## Choices to confirm

1. **The name and the shape of the question.** The side taken: a method `rungs_at(paths, authority)` on a protocol of its own, answering `Rungs`, a mapping of every path to its highest rung. The other side is the sources': `holds_all(paths, level, authority, per_path=False)` on `SupportsHolds`, whose default answers the aggregate and whose flag answers a mapping thresholded at `level`.
2. **Whether the mapping holds a path the caller holds nothing at.** The side taken: it does, at `none`, so every path asked is a key. The other side omits it, which makes the mapping smaller and makes "left out" mean "refused".
3. **Whether this part also builds the job's aggregate.** The side taken: it does not (decision 13).

## One line

A storage that keeps grants answers `rungs_at`: for one caller and many paths, the highest rung held at each, from one resolution of the caller and one posture read for each 32,668 distinct keys, in agreement with `holds` at every rung.
