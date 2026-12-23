# A caller's grants are read through the principal closure when a statement runs, and no per-caller copy is stored

Written on 2026-12-17 against branch `perf/arch-1-grant-materialization` at `31f974fd`, whose base is `8ec2fb58`, and built on that branch the same day, in the eight commits from `530b0816` to `fb642216` that "What was built, and what it measured" names. Postgres reads the grants in the statement and settles a listing's roads in the read of its children; SQLite keeps the base's statements. The vector leg's grant statement is not built. That section holds the counts of the built code and replaces every prediction below it; the benchmark's strict gate against the base does not pass on Postgres, and the section says on which rows and why. It supersedes [`server-side-visible-set-and-grant-materialization.md`](server-side-visible-set-and-grant-materialization.md) for everything that spec stores per caller: the span, road and state tables, the background writer and its queue, the sweep, the stamp bit and the threshold. That spec's principal closure table and its folded cold resolution stay. Every count below was measured by a script in [`../spikes/`](../spikes/README.md); a count that is a prediction says so.

## The outcome wanted

A read verb by a caller with many grants sends no list of that caller's grants to the database and reads no stored copy of them. The statement itself reads the caller's rows of `vfs_grants` through `vfs_principal_closure`, once, and judges its candidates against what it read. A grant, a revoke or a membership change writes the rows it changes and nothing else, so no reader ever waits for, or sees the lag of, a second copy.

The priorities, in order, are the ones the work was given: the same answers with no window; a read that costs in proportion to what it returns and whose plan does not depend on luck; the ordinary caller first; round trips and bytes on a remote Postgres; a rights change that costs what it changes; simplicity counted in mechanisms; and both engines, with Postgres driving the design. Each decision below names the line it serves.

## Terms

- **Piece**: one point or one open range of paths in a caller's resolved rights. A grant on `/a` is two pieces: the point `/a` and the open range from `/a/` to `/a0`.
- **Closure path**: a statement that reads the caller's grants itself. **Bound path**: the base's statement, which is sent the caller's pieces as values.
- **Filter direction**: candidates are found first (a page of children, the files a grep matched) and each is tested against the caller's grants. **Enumerate direction**: the caller's visible entries are produced first and joined to something else (the lexical documents, the chunks).
- **Road**: a directory the caller cannot see by its own row but which must be listed because a row the caller can see lies beneath it.
- **Block**: one buffer touched on Postgres. **Step**: one virtual-machine step on SQLite.

## Two facts in the code the design rests on

A read verb's statements share one snapshot on both engines. `op_isolation` is `REPEATABLE READ` in the Postgres profile (`src/vfs/storage/backends/database/dialects.py`) and SQLite sends one `BEGIN` per transaction (`begin_statement` in `core.py`). The rights cache is validated against the principals' stamps inside that snapshot (`_revalidate` in `rights.py`). So what the resolver knows about a caller is exact for every statement of the verb, on the base as well as here. Reading the grants in the statement does not make a read fresher than the base; it removes what the base sends and what the stored-rows change stores. A fact the resolver holds (how many pieces, whether any grant nests under another, whether the scope is covered) may therefore choose a statement without opening a window.

The base's cost for a caller with many grants is the bytes. Its statements carry every piece: 661,811 bytes for one warm `grep` and 3,023,692 for one warm lexical search by a caller of 10,000 grants on Postgres, and 122 statements carrying 5,934,008 bytes for the vector leg (`../results/7e3d8c75_postgres_small.json`). Its blocks do not grow: 151 for that `grep` at every rung.

## The design

### One read model

Every closure-path statement does the same three things. It names the caller's principals: the caller's own id and the `ancestor_id` of each of its rows in `vfs_principal_closure`. It reads those principals' rows of `vfs_grants` at or above the level the verb needs, through the existing key `(principal_id, path_prefix)`, narrowed to the statement's scope where it has one. It does this once per statement, never once per candidate. The statements live in one module, `ranges.py`, behind the two builders every verb already calls (`row_visible` and `visible_entries`), and in `roads.py` for the listing. Only Postgres has closure-path statements; what SQLite runs, and why, is under "SQLite" below.

### Postgres: one multirange per statement

The schema gains one type, `CREATE TYPE vfs_path_range AS RANGE (subtype = text, collation = "C")`. Postgres creates its multirange type with it.

Each grant on a prefix `p` yields two ranges, the point `[p, p]` and the subtree `[p/, p0)`; the root yields `[/, 0)`. One aggregate, `range_agg(... ORDER BY lower bound)`, turns the caller's ranges into one multirange, as a one-row common table expression or an uncorrelated subquery the executor evaluates once. The multirange is sorted and disjoint by construction: a grant nested under another, and the same prefix held through two principals, merge into one range. It is the resolver's own normal form, computed by the server from the rows of the statement's snapshot.

- Filter direction: `mine @> e.path::text`. The test is a binary search in memory and touches no block.
- Enumerate direction: `unnest(mine)` gives the disjoint ranges, and each drives one keyed read of the entries inside a `LATERAL` subquery fenced with `OFFSET 0`: `e.path >= lower(r) AND e.path <= upper(r)`, with `upper_inc(r) OR e.path < upper(r)` tested outside the fence. One leg reads every range, whatever its bounds. The ranges are disjoint, so the leg is joined with `UNION ALL` beside the base's everyone and owner legs, and nothing is sorted or hashed to remove repeats.
- A range is never read by its kind. A multirange merges ranges that touch as well as ranges that overlap, so a subtree `[/a/, /a0)` and the point `[/a0, /a0]` of a sibling named `a0` become one range `[/a/, /a0]`, closed above and not a point. The draft's two legs, one for ranges open above and one that read `e.path = lower(r)` for ranges closed above, lost every entry under `/a` and the entry `/a0` for a caller granted both: of the five entries `/a`, `/a/x`, `/a/y`, `/a0`, `/a0/z` the filter direction returned five and the two legs returned two. The random worlds held the names `a` and `a0` and did not grant both to one caller in 1,000 worlds.

The principals are joined in SQL, not sent: `(SELECT $caller UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $caller)`.

### SQLite: the bound path, as on the base

SQLite takes no closure path. Every statement there is the base's, sent the caller's pieces as values. Nothing crosses a network on SQLite, so the bytes a read of the grants saves buy nothing there, and the read costs more steps than the pieces do: 13.1 steps a grant against 10, and about 253 steps a candidate against 180.

The closure path was drafted for SQLite and built in `568bdc2f`: an uncorrelated subquery over the grants through the closure in place of `json_each` over a bound document, and one ordered pass with a window function that removed nested prefixes. It was removed in `62ffabd2` on the counts above. The path is chosen by the profile's range source: the range type the reading statements need exists only where it is `unnest`. No mechanism exists for SQLite alone, and no statement of the closure path is kept for it.

### Which callers take the closure path

A statement takes the closure path when all of these hold, and the bound path of the base otherwise.

- The engine holds a range of paths as a type: the profile's range source is `unnest`, which is Postgres.
- The authority is one named subject. Several subjects (a room) need the meet across members, and anonymous holds no grants.
- The caller's open ranges number more than `INLINE_OPENS` (8, the base's constant, which the base also applies to the open ranges alone). At or under it the base's statement is kept as it is: its bound values are under 300 bytes and it reads no extra block.
- The caller's final rights are the rows restated by three small sets the resolver keeps as it builds them: `widened` (what a posture change in flight adds at this rung), `sealed` (the sealed `/tmp`) and `joined` (the session folder, added after the seal). The statement's law is `((in the rows OR in widened) AND NOT in sealed) OR in joined`, which is the resolver's own order of operations, and each set is bound as pieces beside the closure read. When any of the three holds more than 8 open ranges, or the joined set is not wholly inside the sealed one, the statement takes the bound path.
- The caller owns by the plain rule: one owner arm, of the subject, over the root.
- The closure rows the resolver read name the subject's principals. The statement that reads those rows also looks for a membership they lack, in the same snapshot: a direct membership of the subject, or a membership of one of its stored groups, whose pair is not in the closure. A caller with such a gap is resolved by a walk over the memberships and takes the bound path. The check does not look the other way. A closure row that no membership supports is not found, and it grants what its group holds; the closure is trusted there. Only a change made outside the membership verbs leaves such a row, and `remove_member` on the missing membership clears it. `remove_member` clears the pair of a principal at or beneath the member with a group at or above the one left where a road still connects each side, every step of it in the closure or in the memberships. Where SQL deleted both the membership and the closure pair of a nesting, no such step is left: the removal of an edge beyond it keeps the pairs that crossed it, and `remove_member` on the principal and the group of such a pair clears it.

A scope the caller's grants cover whole takes no rights term at all, as on the base.

### Listing: one statement reads the directory and settles its roads

Built for Postgres, in `roads.py`. For one live directory read alone under a partial view, by one named caller who owns by the plain rule, one statement replaces the base's children statement and the two to four road statements that follow it. The caller takes it however few grants it holds. It serves a whole listing, a page of one (the children after a name, at most so many) and a listing under a row ceiling.

- `kids` reads the children once, in the order and through the index of the plain read, and marks a child hidden when it is a directory that neither its label nor its owner shows the caller.
- `granted` reads the caller's grants strictly inside what was read of the directory, once, through the closure, and groups them by the child each lies at or beneath. It runs only when a child is hidden. A hidden child that a grant names is shown by the resolved rights and is not judged.
- Two walks settle the rest: the rows the caller owns, over `ix_vfs_entries_owner_id`, and the rows at each level everyone may list, over `ix_vfs_entries_everyone_path`, with the levels taken from the level table. A walk jumps from one child to the next and takes one step more than there are hidden children. A hidden child past the point a walk stopped is asked alone for the first key beneath it.
- A grant names a path, not a row, so a child reached only through a grant is on the road when one of the granted paths beneath it is live.
- Every read of the entries is one of two shapes. The first is the first key at or after a point in an index's own order: the two index columns compared as one row value, ordered by both, one row, no other filter. The second is the live row at one path, through the unique key of the path and the generation. Neither leaves the planner a second index to choose.
- The verdict has three values. True and false are the statement's. NULL means the statement did not judge the child: the row itself shows it, or a trashed row stood first beneath it in an index and nothing else put it on the road. The indexes hold tombstones beside live rows, and the probe does not look past the first key.
- The statement judges by the stored rows alone. Python takes a verdict only where the rows decide the road (`Rights.judged_by_rows`): not where a relabel in flight widens or unlabels, not in the sealed region, not in a folder joined after the seal. Every other hidden child, and every NULL verdict, is asked of the base's road check, so those cases alone cost the base's statements on top.
- A page bounds the grants and the walks by what it read: from the path of the child it follows to the greatest of each read child's own upper bound. It is the greatest and not the last child's, because what lies beneath `a` sorts after `a!` and after everything beneath that.

The statement is built from named parts, each with a docstring that says what it returns: `child_of` (the child a path is or lies beneath), `walk_step` (the first key at or after a bound and before another), `first_beneath` (what the first keys strictly beneath a child say) and `on_live_row` (a column of the live row at a path).

Several directories in one call, the trash, `tree` and `glob` keep the base's road check: each would need a statement shape this change does not add. SQLite keeps the base's road check on every listing; the counts that decided it are under "What was built".

### What stays in Python

The resolver, the resolved rights and the rights cache stay as the base has them. They are the per-row judge of every returned row and the gate of every write, and they are exact in the verb's snapshot. The cold resolution stays folded: 6 statements where the base issues 9 to 11. A warm `stat` stays at 5 statements. The probe for stored rows that rode in the stamp statement goes.

### What a rights change costs

`grant`, `revoke`, `add_member` and `remove_member` write what the base writes: the grant or closure rows, the principals' stamps and the history row, in the caller's transaction. No task is queued. A grant or a revoke writes nothing per member of a group. A membership change does where a group is nested: `add_member` writes one closure row for each pair of a principal at or beneath the member and a group at or above the one joined, and `remove_member` clears the same pairs and writes back those another path still supports. A person joining or leaving a group is one row for each group at or above it; a nested group joining or leaving is that many for the group and for every principal beneath it. No other closure row is written. `remove_member` still reads the memberships of everyone beneath the member and of every group above them, to tell which pairs survive.

### The schema, inside format 42

- `vfs_rights_spans`, `vfs_rights_roads` and `vfs_rights_span_state` are not created.
- Postgres gains the range type, and the grants key carries the level: `UNIQUE (principal_id, path_prefix) INCLUDE (level)`, under the same name.
- `SCHEMA_FORMAT_VERSION` stays 42. No profile field, cache, table, background task or threshold is added.

## What was built, and what it measured

Eight commits follow the draft. `530b0816`: the resolved rights carry `widened` and `joined`, and Postgres gets the range type and the level in the grants key. `46c5d8a2`: the stored rows, their writer, queue, sweep and stamp bit are deleted. `568bdc2f`: the closure path. `2360f7da`: three statement pins restated and one added. `62ffabd2`: SQLite returns to the bound path, and the cold resolution's one statement folds to three columns. `94fbed2e`: the listing statement for a whole listing, and the scoped read of the grants restated for Postgres 17 to 19. `a5700afe`: the same statement for a page and for a listing under a row ceiling. `fb642216`: the statement returns and binds no more than it needs. Against the base `8ec2fb58`, `src/` gains 1,118 lines and loses 56 in 8 files, and `tests/` gains 2,630 and loses 190 in 13. Both `s42` benchmark snapshots were rebuilt on `568bdc2f` and not since: no later commit changes the schema they hold.

### Where the built code differs from the draft

- **SQLite takes the bound path.** The draft read the grants in the statement on both engines. On SQLite that cost 30 to 80% more steps than the base's statements in the filter direction and the same in the enumerate direction, and saved bytes that cross no network. The SQLite arms of the grants read, the ordered pass that removed nested prefixes, `GrantsRead.nested`, `Rights.nested`, the resolver work behind it and the owner leg's index hint were deleted in `62ffabd2`. A pin holds that SQLite callers of 9, 250 and 10,000 rows are sent the same statements and that none reads the grants or the closure beside the entries.
- **The label test of a grant leg is spelled so that no index answers it.** With the plain test `everyone_level < need`, statistics gathered before a relabel made Postgres seek each granted range through the index led by the label. The grant, widened and joined legs test `everyone_level + 0 < need`. The base's bound-range legs keep the plain test and the same exposure.
- **The differences are restated by structure, not by subtraction.** See "Which callers take the closure path".
- **The Postgres vector leg is still sent the caller's pieces**, one statement per clause as on the base. Postgres declares no fence for a range source inside that leg, and the single statement for grant clauses is not in this change.
- **A scoped read asks the grants key for each ancestor alone.** A statement with a scope reads the grants inside the scope and the grants on the scope's ancestors. The ancestors were one term, `path_prefix = ANY(array)`. On Postgres 17, 18 and 19 the planner priced the probes of the key above one pass of the table wherever it believed the table small, 12 pages with no statistics, and read `vfs_grants` whole. Each ancestor is now a row of `unnest` that drives one read of the unique key of principal and prefix, which holds one row at most. No planner setting is used.
- **A plan pin measures a statement's second run.** A backend's first run of a statement reads catalog pages, and `EXPLAIN` counts them as blocks.
- **The cold resolution's one statement has three columns, not four.** The third is a grant's level, and the revision as text on the three small legs, so a grant row computes no value for a column another leg owns: 70,875 steps for 10,000 grants on SQLite against 90,877 before and 70,844 for a plain read of the grants.
- **The listing reads the live row at a path by its generation.** `name_generation = 0` names the live side through the unique key of the path and the generation, and the table's check constraint holds it to the deletion time. A term on `deleted_at IS NULL` offered the planner every partial index of live rows, and with no statistics it believed each nearly empty and read one whole. `descent.live_generation` is the one spelling, and the lint that makes every statement on a path name its side reads it as the live side.
- **The listing's verdict has three values, and Python decides which it may use.** See "Listing" above. The draft sent a child that failed the live-path probe to the base's road check; the built statement also leaves a child unjudged when a trashed row stands first beneath it.
- **The listing statement serves pages.** The review's choice was a whole listing of one directory. Over MCP every `ls` of one directory is a page of at most 32,768 rows (`mcp/verb_tool.py`), and every call runs under a row ceiling of the same size. A statement for whole listings alone therefore reached a listing made through the Python API and the benchmark's three `rights_ls_users` rows, and no call made over MCP. The page is the same statement with two more terms and no new shape. It is commit `a5700afe`, apart from the whole listing's, so that it can be dropped.

### Which statements take the closure path, and whether their rows are judged again

No write verb's statement takes the closure path. A write is gated in Python by the resolved rights (`holds`, `shows`, `road`), with keyed reads of the rows it names, as on the base. Every statement below is Postgres's.

| Statement | Verb | Rows judged again in Python |
|---|---|---|
| The candidate fetch of the index tier | `grep` | Yes, each row by the resolved rights |
| The allow-list and the scan tier | `glob`, `grep`, the scope of `search` | Yes |
| The hop | `traverse` | Yes: `holds` on each row, and the road check |
| The children page and the tree page | `ls`, `tree` | Yes |
| The children with their roads | `ls` of one directory | Yes: each shown row by the resolved rights. A road verdict is taken only where the stored rows decide the road, and the base's road check is asked for the rest |
| The visible-corpus aggregate (a count and a sum) | lexical `search` | No. It returns two numbers that weight the ranking and no row |

Every one runs inside the read verb's single snapshot (`REPEATABLE READ`) with the rights validated in it, so the aggregate and the listing read the grants the resolver read. A revoke committed between the validation and the statement leaves the call on its snapshot, and the next call lacks the share.

### The measured cost of reading the grants

- **Postgres.** One read costs about 2 blocks per principal and 17.5 per 1,000 grants: 175 blocks for a caller of 10,000 grants on the benchmark's corpus, where the draft predicted 78 to 202. The key holds about 67 grants a page there; the read is index-only with no heap fetch. A caller in 18 groups with 1,000 grants pays 45 to 50. It is paid once per reading statement, and a `grep` or a `traverse` has two or more.
- **Postgres, enumerate direction.** Each granted prefix is two ranges and each range is one seek of the entries: 3.5 blocks a range, 70,002 for the 20,000 ranges of 10,000 grants on files. The base's statement cost 34,126 for the same caller: 30,003 for its open ranges and one hash join that scanned all 4,091 pages of the entries for its points, a plan that follows the corpus.
- **SQLite, as built in `568bdc2f` and removed.** In the filter direction, reading cost 13.1 steps per grant (3.1 to read the row, 7 to test its level against five literals, 3 to index it) where the base's two bound lists cost 10, and about 253 steps per candidate where the base's walk costs about 180. Over 120 candidates: 32,770 against 23,560 for a caller of 10 grants, 45,640 against 33,460 for 1,000, 162,640 against 123,460 for 10,000. In the enumerate direction it was within 5% of the stored-rows head on every rung.

### The listing statement, measured

Counted on a clone of the benchmark's Postgres snapshot, warm, the transaction's own statements left out, blocks summed over the call's statements. "Base" is the same build with the listing left to the base's road check.

| Listing | Statement | Base's road check |
|---|---|---|
| `/users` whole, 2,500 homes, the caller shared 50 | 5 statements, 384 blocks | 7 statements, 37,285 blocks |
| `/users` whole, the caller shared 1,000 | 5 statements, 1,867 blocks | 8 statements, 31,203 blocks |
| `/users` at the wire's page of 32,768, shared 50 and 1,000 | 5 statements; 384 and 1,867 blocks | 7 and 8 statements; 37,285 and 31,203 blocks |
| `/users` at 100 rows a page, shared 50 | 9 statements, 574 blocks | 19 statements, 37,320 blocks |
| `/users` at 100 rows a page, shared 1,000 | 7 statements, 837 blocks | 16 statements, 8,836 blocks |
| The mount root, an ordinary directory | 4 statements, 117 to 152 blocks | 7 statements, 57 to 58 blocks |
| A directory of 10,000 files in which nothing is hidden, the member who owns 5 of them, 100 rows a page | 11 statements, 782 blocks | 11 statements, 782 blocks |

Where the statement costs more than the base:

- **The mount root.** 60 to 95 blocks more, for 3 statements fewer. The read of the grants inside the root is a read of every grant the caller holds, and the walks add their steps.
- **A directory with nothing hidden.** Nothing but the read of the children runs, at the base's blocks. Each read is sent about 78 bytes more than the plain read (seven values, eight on a page), and each row carries the verdict, 4 bytes on the wire when it is NULL. On the benchmark's page of 10,000 files, read in seven statements for the member who owns 5 of them, that is 539 bytes sent more and 40,020 received more, 1.9% of the 2,092,090 the rows weigh.
- **A trashed row standing first beneath a hidden directory.** The verdict is NULL and the base's road check runs for that directory after the statement. A short page meets it more often than a whole listing: its walks take few steps, so more of its hidden directories are asked alone, and that probe does not look past the first key.
- **Every child crosses the wire.** The statement returns each child it read, hidden or not, and Python drops the hidden ones off the road, as on the base: 412,059 bytes received to list the 32 rows a caller sees of `/users`, against the base's 399,625 and the stored rows' 6,225.
- **A large directory read whole.** The children are read into the statement once, so a directory of 2,500 homes costs its children whatever the caller sees of them. See "Where the design is worst".

SQLite was measured before any of the statement was built for it, as two hand-written renditions run on the benchmark's snapshot. On `/users` they cost 281,303 to 415,127 steps where the base's children read and road check cost 187,036 to 222,108. On the mount root they cost 53,190 to 53,322 where the base costs 1,104. Neither count is under the base's, so the statement is not built for SQLite and every listing there keeps the base's road check.

### The plans on Postgres 16 to 19, and coverage with no server

The plan pins are two tests of `tests/storage/database/test_grants_read.py`. One holds that a reading statement reads the grants once, through the grants key, and seeks each range, with no statistics, fresh ones and stale ones, under a custom and a generic plan. The other holds that a listing, a first page and a later page settle their roads in work that follows the hidden directories, under the same six conditions. That file, `test_roads.py` and `test_ranges.py` hold 68 tests on a server leg with its SQLite twin, and all 68 pass on each of Postgres 16.16, 17.12, 18.7 and 19.0. Postgres 15 is run by CI alone.

The Postgres arms of `ranges.py`, all of `roads.py` and the listing's glue are covered by tests that need no server: the statements are compiled against the Postgres dialect and read as text, views are built for the Postgres profile with no storage behind them, and a stand-in statement gives the listing its verdicts on SQLite. With `VFS_TEST_POSTGRES_URL` unset, `ranges.py` (296 statements), `roads.py` (114) and `grants.py` (426) are at 100%, and no line this change touches in `rights.py`, `listings.py`, `descent.py`, `rows.py` or `backend.py` is missed.

### The benchmark on `fb642216`

Result files `results/fb642216_postgres_small.json` and `results/fb642216_sqlite_small.json`; 173 workloads ran on each engine and none erred. They replace the files of `568bdc2f`, which stand in the branch's history at `e80e9385`. `compare --strict-gate` against `7e3d8c75` exits 1 on both engines with `accepted.py` empty: on Postgres for the rows below, on SQLite for three shape checks and no row.

What improved against the base on Postgres, warm, for a caller of 10,000 grants: bytes sent by `grep` 661,811 to 1,851, by lexical search 3,023,692 to 3,662, by `traverse` 660,695 to 735; for the caller of 1,000 shares, `traverse` 147,951 to 2,874. Statements per warm call are the base's on every row (`stat` 5, `ls` 6, `glob` 5, `grep` 12, lexical search 17, `traverse` 8) and the cold resolution is 6 against 9 to 11. A group grant followed by 20 members' calls is 149 statements and 1,335 blocks against the base's 229 and 1,457, and against the stored rows' 215 statements, 2.4 MB and 127,606 blocks. The three whole listings of `/users` are 7 statements against 9 to 10, with bytes sent 81,154 to 2,234, 83,013 to 1,081 and 89,889 to 806, and blocks 37,272 to 375, 35,937 to 669 and 31,213 to 1,858.

The gated regressions on Postgres, each read:

| Rows | Count | Base to head | Bytes sent, base to head | Cause |
|---|---|---|---|---|
| `ladder_traverse_g10000_warm` | blocks | 25 to 375, 15.00 times | 660,695 to 735 | Two reading statements at 175 blocks each |
| `ladder_traverse_g10000_cold` | blocks | 313 to 559, 1.79 times | 660,953 to 879 | The same two statements, on a cold resolution |
| `traverse_neighborhood_d2_gdrive_1000` | blocks | 492 to 711, 1.45 times | 197,468 to 3,308 | Four to five reading statements at 45 to 50 blocks each; 19 blocks over the rule's floor of 200 |
| `traverse_outbound_d3_gdrive_1000` | blocks | 356 to 575, 1.62 times | 147,951 to 2,874 | The same statements; 19 blocks over the floor |
| Shape check `ladder_traverse_10000_vs_1000` | ratio of blocks | 1.00 to 5.28 | | 375 blocks against 71: the base's blocks do not follow the caller's grants because it sends them as bytes |
| Shape check `ladder_grep_10000_vs_1000` | ratio of blocks | 1.00 to 2.28 | | 542 blocks against 238: the same read |
| Shape check `ladder_search_lexical_10000_vs_1000` | ratio of blocks | 4.13 to 8.27 | | 72,014 blocks against 8,710: the enumerate direction's seek per range, against the base's corpus-sized hash join |
| Shape check `ladder_search_lexical_1000_vs_100` | ratio of blocks | 2.76 to 3.66 | | 8,710 against 2,380. Both counts fell (the base's are 9,100 and 3,302); the lower rung fell further |
| Shape check `ladder_search_vector_10000_vs_1000` | ratio of blocks | 5.72 to 7.51 | | 167,094 against 22,253: the visible-corpus statement of the search, the enumerate direction again |
| `fresh_stat`, `fresh_read`, `fresh_ls`, `fresh_glob` | bytes sent | 4,738 to 5,901 and alike, 1,163 more, 1.21 to 1.25 times | | The folded cold resolution's longer statements, sent once on a new connection; three statements and three round trips fewer. Inherited: the stored-rows head showed 1,608 more |
| `glob_all_headers_paged_gdrive_1000`, `glob_team_scoped_gdrive_1000` | blocks | 1,777 to 5,085; 883 to 4,129 | 817 and 681, unchanged | Not this change. The statement is the base's and holds no rights term. The rebuilt snapshot's entries fill 4,091 pages where the base's fill 5,478 for the same 40,500 rows, and the planner scans a table that small |

The two pages of a directory in which nothing is hidden stay under the gate's floors and are named here because the listing statement is what moved them. `shapes_ls_page_wide_member` sends 2,185 bytes against the base's 1,320 and receives 2,132,110 against 2,092,006; `shapes_ls_page_narrow_member` sends 819 against 661 and receives 23,400 against 22,980. Of the 865 bytes more sent on the first, 326 are the folded cold resolution's, as on `568bdc2f`, and 539 are the statement's values.

Marked `different snapshot` and not gated on Postgres, each of them blocks: `ladder_grep_g10000_warm` 151 to 542 (3.59 times) and `_cold` 439 to 726 (1.65 times), the reading statements; `ladder_search_lexical_g10000_warm` 37,578 to 72,014 (1.92 times) and `_cold` 37,364 to 72,198 (1.93 times), the enumerate direction; `ladder_search_vector_g10000_warm` 131,921 to 167,094 and `_cold` 132,209 to 167,278 (1.27 times), the same statement inside the vector search; `ladder_search_vector_g00001_warm` 8,359 to 12,340 and `_cold` 8,367 to 12,355 (1.48 times), a caller of one grant whose statements are the base's, so the vector index's build. `vector_page_write_4096x1536`, gated on `568bdc2f` at 3,395,892 to 4,528,982 blocks, reads 3,360,709 here with no source of it changed: a write through an index whose graph is drawn at random.

On SQLite no row regresses against the base. Three shape checks do, and in each every count fell: `ladder_search_lexical_10000_vs_1000` 2.94 to 6.51 (955,000 and 324,400 steps on the base, 872,500 and 134,100 here), `ladder_search_lexical_1000_vs_100` 1.24 to 2.22 (324,400 and 261,700 against 134,100 and 60,300) and `ladder_search_vector_10000_vs_1000` 2.97 to 5.92 (2,105,000 and 708,600 against 1,939,900 and 327,600). The pin of the visible-corpus aggregate to the documents' entry index, kept from the stored-rows change, takes about 190,000 steps off every rung, and the low rungs are the ones it is most of. The rows that regressed on `568bdc2f`, the filter direction and the cold resolution, are back at the base's counts: `ladder_traverse_g10000_warm` 200,900 steps against 201,000, `traverse_outbound_d3_gdrive_1000` 38,500 against 38,600, `ladder_stat_g10000_cold` 70,800 against 70,700.

Against `568bdc2f` the comparison passes on Postgres: the three whole listings of `/users` fall from 9 to 10 statements to 7 and from 31,194 to 37,276 blocks to 375 to 1,858, and no row regresses. On SQLite bytes sent rise on every row of a partial caller, to the base's value (`ladder_grep_g10000_warm` 894 to 1,320,810), and steps fall on the same rows (273,000 to 209,200): the pieces are sent again, to a database in the same process.

Against the stored-rows head `6ba232be` the comparison does not gate; that head's result files stand in the branch's history at `9ebb7339`. The six listing rows:

| Row | Engine | Base | Stored rows | Head |
|---|---|---|---|---|
| `rights_ls_users_gdrive_50` | Postgres | 9 statements, 81,154 bytes, 37,272 blocks | 6 statements, 2,057 bytes, 284 blocks | 7 statements, 2,234 bytes, 375 blocks |
| `rights_ls_users_gdrive_250` | Postgres | 10 statements, 83,013 bytes, 35,937 blocks | 6 statements, 2,189 bytes, 1,080 blocks | 7 statements, 1,081 bytes, 669 blocks |
| `rights_ls_users_gdrive_1000` | Postgres | 10 statements, 89,889 bytes, 31,213 blocks | 6 statements, 1,544 bytes, 2,663 blocks | 7 statements, 806 bytes, 1,858 blocks |
| `glob_users_root_gdrive_50` | Postgres | 8 statements, 81,078 bytes, 37,265 blocks | 5 statements, 7,288 bytes, 272 blocks | 8 statements, 81,456 bytes, 37,271 blocks |
| `glob_users_root_gdrive_250` | Postgres | 8 statements, 82,888 bytes, 35,929 blocks | 5 statements, 2,024 bytes, 1,065 blocks | 8 statements, 83,319 bytes, 35,936 blocks |
| `glob_users_root_gdrive_1000` | Postgres | 8 statements, 89,764 bytes, 31,182 blocks | 5 statements, 2,290 bytes, 3,831 blocks | 8 statements, 90,307 bytes, 31,188 blocks |
| `rights_ls_users_gdrive_50` | SQLite | 9 statements, 80,434 bytes, 258,000 steps | 6 statements, 761 bytes, 5,200 steps | 9 statements, 80,434 bytes, 222,200 steps |
| `rights_ls_users_gdrive_250` | SQLite | 10 statements, 81,548 bytes, 250,400 steps | 6 statements, 813 bytes, 17,900 steps | 10 statements, 81,548 bytes, 216,300 steps |
| `rights_ls_users_gdrive_1000` | SQLite | 10 statements, 86,006 bytes, 225,100 steps | 6 statements, 919 bytes, 63,300 steps | 10 statements, 86,006 bytes, 186,900 steps |
| `glob_users_root_gdrive_50` | SQLite | 8 statements, 80,413 bytes, 268,000 steps | 5 statements, 668 bytes, 5,700 steps | 8 statements, 80,413 bytes, 232,100 steps |
| `glob_users_root_gdrive_250` | SQLite | 8 statements, 81,527 bytes, 260,500 steps | 5 statements, 720 bytes, 17,700 steps | 8 statements, 81,527 bytes, 226,500 steps |
| `glob_users_root_gdrive_1000` | SQLite | 8 statements, 85,985 bytes, 235,100 steps | 5 statements, 826 bytes, 62,500 steps | 8 statements, 85,985 bytes, 196,800 steps |

The three `ls` rows on Postgres are one statement over the stored rows': the base's check that the listed directory is itself on the road, which sends the caller's grant roots beneath it (12 to 1,138 bytes). They receive 410,546 to 412,059 bytes where the stored rows received 6,225 to 94,835, because every child is returned and judged in Python. The three `glob` rows on Postgres, and all six on SQLite, are the base's road check. The other rows that cost more than the stored rows are the ones the stored copy answered with a seek per candidate: `ladder_traverse_g10000_warm` 40 to 375 blocks on Postgres; and on SQLite every row of a caller with many grants (`ladder_grep_g10000_warm` 6,500 to 209,200 steps, `ladder_traverse_g10000_warm` 900 to 200,900), which are the base's counts. The rows that cost less: a group grant (127,606 blocks to 1,335; 2,359,200 steps to 158,600), and bytes sent on every search row on Postgres.

### What the counts leave to decide

- **The gate on Postgres is blocks for bytes.** Its ladder checks hold blocks to at most twice per tenfold grants, and the base meets them only by sending the grants as bytes, which the gate counts on another line that already stood past its bound. The rows are the first nine of the table above and the ungated rows beneath it. Reading once per verb call instead of once per statement would halve the `traverse` rows and still fail the ratio; it is one more mechanism and is not built. The trade was accepted on review on 2026-12-17: the nine gated rows are entered in `bench/accepted.py`, each bounded about a tenth above its measured value, and the entries carry the reason. The four first-call rows and the two `glob` rows were accepted on review the same day and are entered beside them: the first as a trade of bytes for round trips on a new connection, the second for now, because the statement is identical and the rows moved with the rebuilt snapshot; measuring the base again on a snapshot built the same way would retire those two entries. With the fifteen entries the strict gate against the base passes on both engines.
- **`glob`, `tree`, the trash and a listing of several directories keep the base's road check.** The three `glob_users_root` rows are the base's: 8 statements and 31,188 to 37,271 blocks, where the stored rows had 5 statements and 272 to 3,831 blocks. A glob's candidates are not one directory's children, so serving them is a statement of its own, and this change adds none.
- **The listed directory's own road.** One statement of the base's remains in an `ls` of a hidden directory: the check that the directory itself is on the road. The listing statement could answer it from the same sources, and does not.
- **The children the caller does not see still cross the wire.** Where no region the rows do not decide touches the directory, the statement's own verdict could drop a hidden child off the road before it is returned. A page would then have to say where its read stopped, since the last row returned is no longer the last row read. It is not built.
- **SQLite's listings.** They are the base's, 186,900 to 222,200 steps on `/users`. The stored rows answered them in 5,200 to 63,300. No shape was found on SQLite that reads the grants in the statement for fewer steps than the base, and none is built.

## Decisions, with what was measured and what was rejected

| # | Question | Choice | The count that decided it | Rejected, with its count | Serves |
|---|---|---|---|---|---|
| 1 | Filter direction on Postgres | One multirange per statement, tested with `@>` | The rights term adds 6 blocks to a scoped statement for a caller of 1 grant and of 10,000: 1,038 against 1,032 for 1,000 candidates and 10,581 against 10,575 for 20,000. It adds 202 when the statement has no scope and the caller holds 10,000 grants, and 609 for a caller in 200 groups, one seek per principal. About 0.1 µs a candidate; 0 bytes bound | A probe through the closure per candidate: 19,829 blocks per 1,000 candidates for a direct caller, 108,130 with 5 groups, 559,000 with 30, 3.5 million with 200. The set as JSON probed with each candidate's ancestors: the same blocks but 5 to 9 µs a candidate (175 to 210 ms for 20,000 against 6). The base's bound pieces: 250,031 bytes sent at 10,000 grants, and 127 ms for 20,000 candidates above 8 pieces against 13 to 20 ms | 2, 4 |
| 2 | Enumerate direction on Postgres | The multirange's ranges drive fenced keyed reads | The same count and sum as the base for every caller, nested and many-group ones included; 81,677 blocks against the base's 81,544 at 10,000 grants and 11,551 against 37,556 at 10, where the base's plan turns; 0 bytes bound against 2,049,948 | Removing repeats afterwards with a sort or a hash, which grows with the visible set | 1, 2, 4 |
| 3 | Roads | One statement per listing: the directory read once, roads from three sources | A directory of 20 children with one road: 62 blocks; a directory of 2,500 homes: 2,346 blocks plus about 3 per road; the same blocks with fresh and with no statistics | Per-child probes: 29,326 to 48,534 blocks on the 2,500 homes. A second arm that reads only the caller's sources: see "Where the design is worst" | 2, 4 |
| 4 | The closure | Joined in SQL | 9 blocks against 4 for one principal and 1,011 against 1,007 for 201; 0 bytes against up to 4,706 | A bound list of principal ids | 4 |
| 5 | One path or two | The base's bound statement at 8 pieces or fewer; the closure path above | Always reading through the closure costs the small caller 6 blocks a statement on Postgres and 66,230 steps against 19,640 per 1,000 candidates on SQLite | One path for every caller | 3 |
| 6 | What stays in Python | All of the resolver and the cache | Warm `stat` 5 statements, cold resolution 6, as measured on the stored-rows head | Moving the per-row judge into SQL: a rewrite of every verb, outside this change | 1, 6 |
| 7 | The vector leg | Leave today's exact statement for the everyone and owner clauses; read the grant clauses through the closure in one statement | The grant legs cost about 10 blocks per visible granted file in one statement, where the base sends 122 statements and 5.9 MB at 10,000 grants | One statement for every leg: 202,110 blocks where today's everyone clause reads 3,663 | 4 |
| 8 | The grants key | `level` rides in it on Postgres only | Reading 10,000 grants: 202 blocks as shipped and 78 with the level included when the heap is in key order; 7,094 and 78 when it is scattered. Index 51.9 MB to 61.5 MB; a 10,000-grant batch writes 3,401,738 bytes of log against 3,275,586 | A second index led by the path: a scope read finds the caller's 1,001 grants among 108,926 of 2,385 principals, and one popular directory is held by 2,000. On SQLite the covering key saves one step in ten and is not added | 2, 5 |
| 9 | Raw grants or a normal form | Raw grants; the multirange is the normal form and lives for one statement | 4.5 to 16.6 ms to build from 10,000 grants; nothing to keep current | A normalized table: a second copy to maintain on every rights change | 5, 6 |
| 10 | Plans | Shapes the planner cannot turn | Filter: the same plan and the same blocks (10,581 at 1 grant, 10,601 at 10,000, 11,387 with 200 groups) with fresh, missing and ten-row statistics, custom and generic. Listing: the same blocks (62, 664, 2,346, 11,364) in all six. Enumerate: the grant legs keep their blocks in all six; the everyone leg, which is the base's, does not (see Risks) | A fence on the everyone leg as well: 15,910 blocks without statistics but 113,601 against 11,494 with them | 2 |
| 11 | Filter direction on SQLite | The caller's prefixes read once, the base's walk probing them | 66,230 to 74,240 steps per 1,000 candidates for every caller from 1 grant to 10,000 and from 1 group to 200, against the base's 183,750 to 283,650 above 8 pieces; the same plan before and after `ANALYZE` | Seeks of the grants key per candidate, per ancestor and per principal: 243,940 steps per 1,000 candidates with one principal, 9.2 million with 201 | 2, 7 |
| 12 | Enumerate direction on SQLite | The collapse only when grants nest | 10,000 grants: 771,960 steps without the collapse, 1,291,970 with it, 871,870 for the base's bound pieces | Always collapsing: 48% over the base for a caller whose grants do not nest | 3, 7 |

Decisions 11 and 12 were built in `568bdc2f` and removed in `62ffabd2`: on the benchmark's unscoped statements the SQLite closure path cost more steps than the base's bound path on every row measured, and SQLite takes the bound path. Decision 5's threshold therefore applies on Postgres alone. Decision 3 is built for Postgres as "Listing" describes it; its counts as built are under "The listing statement, measured".

## Where the design is worst, and how bad

**An unscoped statement reads every grant the caller holds.** (The measured counts are under "What was built", and SQLite no longer takes this path; this paragraph's predictions were low on Postgres, 353 blocks at most against 542 measured, and on SQLite the measured counts sit at the top of the predicted range or just over it.) The closure path's work per statement grows with the caller's grants in scope, and an unscoped `grep`, `traverse` or search has no scope. On Postgres that is about 8 blocks and 0.5 to 1.6 ms of aggregate per 1,000 grants: 78 to 202 blocks and 4.5 to 16.6 ms at 10,000. Blocks hide most of it; the time is real. On SQLite it is 13 steps per grant per probe site. The stored rows answered such a call with one seek per candidate, flat in the caller's grants. Predicted for the benchmark's caller of 10,000 grants: `grep` 229 to 353 blocks on Postgres (base 151, stored rows 846) and about 140,000 to 270,000 steps on SQLite (base 209,100, stored rows 6,500); `traverse` about 130,000 to 260,000 steps on SQLite (base 201,000, stored rows 900). The only shape found that is flat in the caller's grants without a stored copy is the per-candidate seek of decision 11, whose cost multiplies by the caller's principals and by the path's depth, and which costs the caller of 5 groups three times this design on every candidate.

**A listing reads every child of what it lists.** A whole listing reads the directory, and a page reads its rows; neither stops early at the rows the caller sees. The listing costs one block per child plus about 3 per road, so a directory of 2,500 homes of which the caller sees 51 costs 2,346 blocks before its roads on the spike corpus (384 blocks for the whole call on the benchmark's, where the caller is shared 50). The base pays 31,213 to 37,272 blocks and 9 to 10 statements for the benchmark's `/users` listings; the stored rows paid 284 to 2,663 and 6 statements. A second arm that never reads the directory was measured: 30 blocks for the caller who sees nothing there, 545 for 51 rows, 10,051 for 1,001. It is not chosen, because every exact way found to choose between the arms costs the ordinary directory. A probe that counts hidden children reads a directory of 1,000 visible files twice (1,713 blocks against 700). A read in chunks that stops early stopped at 125 blocks but kept its plan at one chunk size only. A running count bounded by the enclosing query stops the read only for `count(*)`, not for a count of hidden rows. Choosing by the directory's size alone sends every large public directory to the walks, at about ten times the blocks of reading it.

**The collapse on SQLite**, as drafted: a caller whose grants nest paid for the ordered pass, 1,291,970 steps at 10,000 grants where the statement without it cost 771,960 and the base's bound pieces 871,870. It is removed with the SQLite closure path.

## What is deleted

- `src/vfs/storage/backends/database/rights_materialization.py`, all 622 lines, and `tests/storage/database/test_rights_materialization.py`, all 582.
- The three tables and their indexes in `models/rows.py`, and `VFSTables.caller_spans` with its siblings.
- In `engine.py`: the queue, `request_rights_materialization`, `_materialize_rights_loop`, `_materialize_rights`, and the `_name_background_statement` listener registered on every engine; in `backend.py` the call that queues a caller; in `maintenance.py` the sweep.
- In `rights.py`: the stamp bit and its decode, `should_materialize`, `materialized_handle`, `Resolution.with_materialization`, `Visibility.materialized`, and the threshold of 32.
- In `ranges.py`: `_in_materialized_spans_counted`, `_stored_rank`, `_stored_where`, `_stored_arms`, and the `caller_spans`, `materialized` and `level` arguments. In `listings.py` and `reads.py`: `visible_children_select`, `road_hint_column`, the skip cap of 256 and its overflow fallback, `ROAD_CONFIRMED_COL`, `ROAD_HINT_COL`, `OVERFLOW_COL`.

## What is kept from the stored-rows change

- `vfs_principal_closure`, its writers in `add_member` and `remove_member`, and the delete that clears the pairs a removed membership can have supported.
- The cold resolution folded into 6 statements.
- The pin of the visible-corpus aggregate to the documents' entry index on SQLite, and the fence that makes Postgres drive the entries from the caller's rows.
- Every test of the stored-rows change that pins a verb's answer, re-aimed at the closure path.

## Out of scope

- A rewrite that removes the resolved rights from Python. The cold load stays in proportion to the caller's grants, as on the base.
- Several subjects, anonymous, and rights whose differences from the plain union are large: they keep the base's bound path and its cost.
- A listing arm for directories whose children are mostly hidden. It needs a read that stops early and holds its plan; the counts above are its starting point.
- Roads settled in the statement for `glob`, `tree`, the trash and a listing of several directories, and for any listing on SQLite. Each keeps the base's road check.
- pgvector's filtered index walk. A partial caller's vector leg stays an exact bounded sort, so it never returns a short answer.
- Stacked pull requests 139 and 140, which were cut from an earlier state of the stored-rows change and name what this change removes. In 139, `traverse.py` imports `road_hint_column` and reads `view.materialized` at five places. In 140, `lexical.py` imports `in_materialized_spans_counted` and reads `view.materialized` and `tables.caller_spans` with its columns. Both carry the earlier names `request_rights_materialization`, `materialize_caller`, `should_materialize` and `sweep_stale_caller_spans`.

## Acceptance criteria

Each is a count or a plan shape a test holds, on both engines unless it names one.

1. **Answers.** A differential test compares every read verb against an independent judge for the system actor, anonymous, a named caller of 1, 9 and 1,000 grants, a caller in nested groups, several subjects, an owner, a grant on the root, a grant on a path that does not exist, nested and repeated grants, a posture change in flight, and moved, trashed and restored entries. No difference, and no path returned twice.
2. **No list is sent.** A closure-path statement binds the same number of values for a caller of 9 pieces and of 10,000.
3. **Statements.** Warm `stat` 5, warm `ls` 6, warm `grep` 12, warm lexical search 17, warm `traverse` 8, cold resolution 6. On Postgres a listing of one directory with hidden directories, whole or a page at a time, issues one statement for children and roads together, and a later statement only for a hidden directory beneath which a trashed row stands first or where the stored rows do not decide the road.
4. **Work does not follow the candidates' count times the grants.** On Postgres, for a page of 1,000 candidates, the blocks of a caller of 10,000 grants exceed those of a caller of 10 by no more than 210; from 1,000 candidates to 20,000 the blocks grow as the same statement's with no rights term, within 5%. On SQLite the steps of a scoped page are within 15% from 10 grants to 10,000 and from 1 group to 200.
5. **Plan shapes on Postgres**, each held with fresh statistics, with none and with ten-row statistics, under a custom and a generic plan, run alone six times: the grants are read through `uq_vfs_grants_key` in a node that runs once; no node under a candidate loop reads `vfs_grants` or `vfs_principal_closure`; the enumerate legs are nested loops from the unnested ranges into an index of the entries led by `path`; no sequential scan of `vfs_entries` or `vfs_grants` in a grant leg or in the listing; no temporary block the base's statement does not write. The pins name these properties and not a whole node list: the listing's children read is an index scan or a bitmap scan of the same index by statistics, at the same blocks. Met on Postgres 16.16, 17.12, 18.7 and 19.0; a plan is measured on the statement's second run.
6. **SQLite is sent the base's statements.** Callers of 9, 250 and 10,000 rows are sent the same statements, and none reads `vfs_grants` or `vfs_principal_closure` beside the entries. As drafted, when SQLite had closure-path statements: the text of `EXPLAIN QUERY PLAN` of each is the same before and after `ANALYZE`.
7. **A rights change.** `grant` and `revoke` issue the base's statements and write the base's rows. No task named for rights materialization exists, and an engine registers the listeners the base registers.
8. **Schema.** The three tables are absent, the range type is present on Postgres, the grants key carries the level there, and the format version is 42.
9. **Benchmark.** Not met as written on Postgres: the strict gate against the base fails on the rows listed under "What was built". The nine that trade blocks for bytes are accepted with bounds in `bench/accepted.py`; four first-call rows and two `glob` rows are accepted beside them, the two `glob` rows for now, and the strict gate then passes on both engines. On SQLite no row regresses against the base and three shape checks do, with every count lower. Against the stored-rows head, statements and bytes rise on the three `glob` listing rows on Postgres and on all six listing rows on SQLite. As written: against the base, the strict gate passes with no accepted entry. Against the stored-rows head, statements and bytes sent do not rise on any row; the rows named under "Where the design is worst" are expected to show more blocks or steps and are listed with their counts in the result, not accepted silently.

## Risks

- **Postgres 15 is run by CI alone.** The plan pins were run on 16.16, 17.12, 18.7 and 19.0. The first run on 17 to 19 found one plan that turned, the scoped read's list of ancestors, and its shape was replaced; see "Where the built code differs from the draft". Counts in blocks were taken on 16.
- **The listing's exactness rests on three facts about the rows.** A live row's ancestors are live, so a live row beneath a child puts the child on the road. The check constraint ties the generation to the deletion time, so generation 0 is the live side. And the stored rows decide a road only outside the regions `judged_by_rows` leaves out. A change to any of the three changes what the statement may be trusted for.
- **The aggregate's time.** 16.6 ms per statement at 10,000 grants is invisible in blocks. Two aggregates in index order (points, subtrees) cost 4.5 to 4.8 ms each and are the first refinement.
- **The index-only read.** 78 blocks needs the visibility map set; after a bulk load without a vacuum the read falls back to the heap and costs what the shipped key costs.
- **Size.** A multirange is one value, capped at 1 GB. It is reached only at millions of grants in one scope, where the resolver's own copy in memory is the earlier limit.
- **The differences.** The closure path is exact only if the final rights equal the plain union plus and minus the bound pieces. The resolver computes the pieces from both sides, so a mistake shows as a difference in criterion 1, not as a silent wrong answer.
- **The everyone leg without statistics.** The enumerate statement's leg for rows everyone may read is the base's. With no statistics it becomes a sequential scan of the entries: 28,553 more blocks at every caller size on the spike corpus (40,047 against 11,494 at 1 grant, 110,232 against 81,677 at 10,000), which is the table. Fencing it per level was measured and is worse with statistics. The base and the stored-rows head share it; it is recorded here and not fixed by this change.
- **The heap's order.** Candidate reads cost 29 blocks per 1,000 rows while the spike corpus sat in path order and 1,032 after 160,000 of its rows were rewritten. Every count of the rights term above is a difference that held on both.
- **The mistakes the spikes made**, each needing its test: a row-value upper bound that is no stop for an index read, a null owner, and the root's bounds in three places.
- **End-to-end counts were predictions** when this was drafted; the measured ones are under "What was built".
- **A snapshot's heap size moves a plan the change does not touch.** Two builds of one corpus left the entries on 4,091 and 5,478 pages, and the base's unscoped `glob` statement scans the table on the smaller. The benchmark reads it as a regression of whatever head rebuilt the snapshot.

## Choices closed on review, before the build

- **The rows that cost more than the stored rows are accepted.** The stored copy was flat in the caller's grants because it was a second copy; the group grant that rewrote it for every member is the price that is not paid again. On Postgres the unscoped heavy caller pays about 8 blocks per 1,000 grants. On SQLite it pays about what the base pays. The listing of a mostly hidden directory costs its children, 85 to 93% under the base. The per-candidate seek on SQLite and the second listing arm are not built and are not specified here.
- **The gate is the base.** The strict gate is held against the base. As decided before the build it held with no accepted entry; the build showed the trade of blocks for bytes described under "What was built", the trade was accepted on review, and its nine rows are entered in `bench/accepted.py` with bounds. The comparison against the stored-rows head is run and reported row by row, and does not gate: that head is the design this change removes.
- **The vector leg's one statement for grant clauses is not in this change.** It is a question of ranked search under a filter, it meets the path-ordered chunk ordinals of the stacked search change, and it is specified with them.
- **The listing statement lands last and alone.** It is the largest statement of the change and the one no random world has yet judged. Its differential test, on both engines, with hidden directories, names whose bytes sort around `/`, trashed rows, owners and every everyone level, is written and seen failing before it. It is built from the same named parts on both engines (the child of a path, the walk step, the probe beneath a child), not as one string per engine. If it cannot be made exact under that test it is left out, the listing keeps the base's road check, and the counts of that are reported. As built: the test was written and seen failing first, the statement is exact under it on Postgres, and SQLite keeps the base's road check because the statement costs more steps there than the base on both directories measured.
- **The differential test forces what the random worlds missed.** Grants on a name and on the same name followed by `0`, held by one principal and by two; a granted prefix that is another's point or subtree bound; the root with each.

## Prior art

[The study of 2026-12-17](../research/2026-12-17-no-project-studied-keeps-a-per-caller-copy-of-grants-as-the-truth-a-check-reads.md), in five parts, informed four decisions. Part 4, on row filters through membership in Postgres, found that such a filter is cheap only when the caller's side is evaluated once per statement, written in the statement and not as a row-security policy: decision 1 is that shape, and the per-candidate probe it warns against is the rejected alternative with its count. Part 3, on file-sharing products, found that each resolves the caller to a small set of subtree roots and then reads inside them with no per-row check: decision 2 is that shape, with the collapse done by the multirange. Part 2, on per-user access tables, records the cost of keeping one current (one user authorized on about 47,000 projects, one group move that expands to 201,000) and that GitLab now answers its single-object check from the object's ancestors: the first is the case for the deletion, and the second is the per-candidate seek measured and rejected in decisions 1 and 11. Part 5, on ranked search under a filter, found that pgvector's filtered index walk can stop early and return a short answer: decision 7 keeps the exact sort.

## Review

[The code review of 2026-12-17](../reviews/2026-12-17-code-review-grants-read-through-the-closure.md) found no leak and one wrong listing, a hidden child a stopped walk misjudged when a sibling's name was its own name and a byte below `/`, which is fixed on the branch with its test. It also records what the change costs and saves, the plans on four server versions, and what is left as found.
