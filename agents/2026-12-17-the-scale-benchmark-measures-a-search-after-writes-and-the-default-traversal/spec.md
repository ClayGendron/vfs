# The scale benchmark measures a search after writes and the default traversal

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It collects what the code reviews of the scale performance changes found the benchmark could not see. The benchmark is `bench/` in the work directory `agents/2026-12-16-google-drive-scale-performance/`, which is on the open branch `perf/google-drive-scale-performance` at `8ec2fb58` and the branches stacked on it, and not yet on `dev`; paths below that begin `bench/`, `reviews/` or `results/` are in that directory. This spec waits for that branch to land.

## The outcome wanted

A change that makes a search follow the day's writes, or that changes what the default `traverse` call costs, moves a gated row of the benchmark. An accepted regression is read against the change and the engine it was accepted for, and a row that moved because the snapshot was rebuilt is told apart from a row that moved because the code did.

## Terms

- **Front.** A group of benchmark workloads that share a setup, such as the rights ladder or the graph rows.
- **Shape check.** A gated ratio between two rows of one result, such as the work at 10,000 grants over the work at 1,000. It fails when cost grows faster than its bound.
- **Accepted entry.** A row of `bench/accepted.py` that lets one named regression through the strict gate up to a bound, with its reason.
- **Snapshot.** The built database a benchmark run starts from, keyed by schema number.

## What the code does today

- No workload writes and then searches. The review of the path-ordered search change (`reviews/2026-12-17-code-review-path-ordered-search.md`, finding 6 and "Not checked") found that its fast paths run only between a full rebuild and the first partial index pass, and that a search after 10,000 overwritten files read 30,116 rows where the base read 217. The benchmark showed only the gain.
- No traversal workload is one hop. Every graph row is depth 2 or deeper. The default call is one hop with a limit of 128: `TRAVERSE_DEPTH_DEFAULT = 1` and `TRAVERSE_LIMIT_DEFAULT = 128` (`src/vfs/ops.py:423-424` at `29591618`). The change on the open branch `perf/arch-2-recursive-cte-traverse` keeps a single statement for exactly that call, and the benchmark never runs it.
- An accepted entry is keyed by workload and count. It carries no engine and no head. One entry therefore covers both engines, and the report marks cells of earlier heads as accepted wherever their value is under a later bound. READ, `bench/accepted.py` and the regenerated `results.md` on `perf/arch-1-grant-materialization` at `1b55afef`.
- Two entries on that branch, `glob_all_headers_paged_gdrive_1000` and `glob_team_scoped_gdrive_1000`, are accepted "for now": the statement is byte-identical on the base, the snapshot rebuilt for the head holds the same 40,500 entries in 4,091 heap pages against 5,478, and the planner reads the smaller table whole where on the base it joins three indexes. They stand until the base is measured again on a snapshot built the same way.
- The row `vector_page_write_4096x1536` moved by 1.32 times in blocks between two heads whose statements are byte-identical. Run three times a side by the review of the one-hop traversal statement (`reviews/2026-12-17-code-review-one-hop-traversal.md` on `perf/arch-2-recursive-cte-traverse` at `c68d0057`), it read 3.41, 4.47 and 4.45 million blocks on the base and 3.41, 4.51 and 3.37 million on the head: both sides draw from the same two values.
- Four hub rows of the graph front (`graph_neighborhood_d2_l10_hub` and three like it) fail the gate between those two heads by about 1,400 blocks. The same review swapped the indexes on one snapshot: the change accounts for about 77 blocks and the snapshot for the rest, since the hop from the hub reads `vfs_entries` whole and that table holds the same 40,500 rows in 5,485 pages in one snapshot and 4,091 in the other.
- The same review measured the default call by hand, because no row holds it: the single statement kept for it read 1,201,682 blocks at a node of 100,000 edges where the walk read 8,774, and read `vfs_entries` whole on PostgreSQL 17 to 19. Neither would have moved a gated row.

## The problem

A gate that cannot see a regression lets it land, and a gate that fails on noise teaches its readers to accept failures. Both happened in one week: a search that follows the day's writes passed, and two rows failed on an identical statement. The benchmark is the evidence every later performance change will be judged on, so each blind spot found is closed as a row.

## Decisions

1. **A write-then-search front.** It overwrites 0 and 1,000 files, runs a partial index pass, and runs a lexical, a vector and a hybrid search by a caller whose grants lie outside the files written. Its shape check: a search's engine work after 1,000 overwrites over its work after 0 is under a bound of 1.5. Reason: a search's cost must follow its answer, not the day's writes. Built on 2026-12-18 on the branch `perf/arch-3-path-ordered-search` at `14d0ee9d` as the fronts `aftersearch_0`, `aftersearch_overwrite_1000` and `aftersearch_move_1000`, 18 workloads and 12 shape checks: 1,000 files under `/teams` overwritten, or renamed within their directory, then a partial pass, then a lexical, a vector and a hybrid search by the 1-grant and the 1,000-grant callers of the ladder. On the merged head at `942e7c9f` the lexical search of the 1-grant caller read 646, 1,931 and 7,083 blocks on PostgreSQL after none, the overwrites and the moves; on the base `fced7269` it read 2,744, 2,996 and 2,747.
2. **A default-traversal front.** `traverse` with no depth and no limit given, `outbound`, `inbound` and `neighborhood`, from a leaf, from a node of about 10 neighbours and from the hub, by the system actor and by a caller of 250 grants. Reason: it is the call made when nothing is specified, and one open change exists only for it. Built on 2026-12-18 on the branch `perf/arch-2-recursive-cte-traverse` as the front `default`, 17 workloads, which adds the `neighborhood` of a neighbour of the hub; the rest of this spec is not built.
3. **An accepted entry names its engine and the head it was accepted at.** The gate applies an entry only to that engine and only to comparisons whose head descends from that commit; the report marks a cell accepted only where the gate applied the entry. Reason: a bound accepted for Postgres must not excuse SQLite, and a later bound must not relabel history.
4. **A comparison whose two sides ran on snapshots built differently says so, and the base is measured again before a row is accepted for it.** The result file records how its snapshot was built (fresh build, or a restore of which template). The two `glob` entries are removed once the base `7e3d8c75` is measured on a snapshot built as the head's was.
5. **A row whose statements are identical on both sides and whose blocks differ is measured three times a side before it gates.** The gate compares the medians. Reason: the vector write row moves with the index build's randomness, and one run a side cannot tell that from a regression.
6. **The largest flight gates only where the round trips did not fall.** Where a change merges two statements into one, their bytes travel as one flight and the row's largest flight about doubles, while its round trips, its bytes and its modelled network time fall. The gate fails such a row today. A row whose round trips fell is judged on its modelled time on every profile instead, which already prices the extra round trips a large flight costs while the connection's window opens. Reason: on the rebuilt traversal change the strict gate fails 11 lines on PostgreSQL, each a largest flight, and the modelled time falls on every one on every profile (for example `graph_neighborhood_d2_l128_cluster`, 11 round trips to 8, largest flight received 263,752 to 522,253 bytes, cross-region 590.2 to 502.4 ms). The record is `reviews/2026-12-18-code-review-rebuilt-traversal.md` on that branch.
7. **An accepted entry is checked against the head's count in every comparison, not only where its row regressed against the base.** Reason: the entry for `traverse_outbound_d3_gdrive_1000` bounds its blocks at 635; on the rebuilt traversal change the row reads 693, and the gate says nothing, because the base of that comparison already reads 575 and the rise of 118 is under the floor of 200. A bound that a stack of changes can pass in steps is not a bound.

## Tests

The harness has its own tests under `bench/tests`. Written first, each seen failing:

- An accepted entry for one engine does not apply to the other, and one accepted at a head does not apply to a comparison of two earlier heads.
- The report marks a cell accepted only where the gate applied an entry.
- A comparison across differently built snapshots is labelled in the output.
- The two new fronts each produce their rows on both engines at scale `small`.
- A row whose largest flight doubled and whose round trips fell passes where its modelled time fell on every profile, and fails where it rose on one.
- A row whose head count is over its accepted bound fails the gate, even where the rise against the comparison's base is under the rule's floor.

## Scope

In: `bench/` and its tests; `bench/accepted.py`; the result files of the heads still open. Out: any change to `src/`; a larger scale than the ones the harness already builds.

## Not checked

- Whether three runs a side is enough for the vector write row; its spread was not measured.
- Whether rebuilding the base's snapshot returns the two `glob` rows to parity; the reviewer of that change showed the statement and the plans, and did not rebuild the base.
- Whether the hub's hop reads `vfs_entries` whole for a reason in the statement or in the snapshot's statistics; the traversal spec on that branch (`agents/2026-12-17-a-traversal-sends-fewer-statements-and-ships-what-it-shows/spec.md`) reads that plan, and adds the default-traversal front of decision 2 with the change that needs it.

## Choices to confirm

- **The bound of the write-then-search shape check.** Taken: 1.5. A bound of 1.0 would fail on noise; a looser one would pass a search that reads a row per changed file at small scale.
- **Whether the 11 largest-flight lines of the rebuilt traversal change are accepted as entries or wait for decision 6.** Decided 2026-12-18: accepted as entries, on that branch at `5402f88e`. Decision 6 stays open, and building it removes the 11 entries.
- **Whether an accepted entry expires.** Taken: no expiry, but each entry names its head, so a later review reads it against the change it excused. The other option is an entry that fails the gate after a named date.

## One line

The benchmark never searches after a write and never runs the default one-hop traversal, and its accepted entries cover both engines and every head; add the two fronts, key the entries by engine and head and hold each to its bound in every comparison, judge a merged flight on modelled time, and measure the base again before accepting a row that a rebuilt snapshot moved.
