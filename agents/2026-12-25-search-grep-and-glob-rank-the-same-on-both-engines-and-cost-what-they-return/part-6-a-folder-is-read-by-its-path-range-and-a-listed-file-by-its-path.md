# A folder is read by its path range and a listed file by its path

Written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25; every finding of [the review](reviews/part-6-spec-review.md) is answered in the text. Nothing is built. It is part 6 of [the plan](plan.md), which is spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md); its sources serve no numbered story. The sources are [the directory range](../2026-12-01-a-directory-scope-is-bounded-by-its-path-range/spec.md), [the file root](../2026-12-06-a-root-that-is-a-file-is-read-by-membership/spec.md), [the literal prefix](../2026-12-04-a-globs-literal-prefix-is-read-by-its-range/spec.md) and [rows in hand](../2026-11-21-search-and-grep-agree-over-rows-in-hand/spec.md), of which only the cost is taken here and the ranking is part 7's. It rests on nothing that is not on `dev`, and part 7 rests on it.

EXECUTED marks a fact run by a probe of this part, on SQLite and on Postgres 16.16 with pgvector 0.8.0. READ marks a fact read at the place named, at `0b0dbfda`; a bare file name is under `src/vfs/storage/backends/database/`. INFERRED marks a conclusion from the two. A "step" is one instruction of SQLite's virtual machine, counted in hundreds. The probes are:

- [what_a_scope_reads_today](probes/part-6/what_a_scope_reads_today.py) and its [output](probes/part-6/what_a_scope_reads_today_output.md): "the verb probe".
- [which_statements_a_hidden_file_adds](probes/part-6/which_statements_a_hidden_file_adds.py) and its [output](probes/part-6/which_statements_a_hidden_file_adds_output.md): "the hidden-file probe".
- [what_the_new_shapes_read_on_each_engine](probes/part-6/what_the_new_shapes_read_on_each_engine.py) and its [output](probes/part-6/what_the_new_shapes_read_on_each_engine_output.md): "the shape probe", over 42,000 files.
- [what_a_full_chunk_reads_in_a_large_store](probes/part-6/what_a_full_chunk_reads_in_a_large_store.py) and its [output](probes/part-6/what_a_full_chunk_reads_in_a_large_store_output.md): "the large probe", over 400,000 files.
- [what_a_child_name_range_reads](probes/part-6/what_a_child_name_range_reads.py) and its [output](probes/part-6/what_a_child_name_range_reads_output.md): "the child probe".
- [which_side_drives_the_chunk_ids_of_a_scope](probes/part-6/which_side_drives_the_chunk_ids_of_a_scope.py) and its [output](probes/part-6/which_side_drives_the_chunk_ids_of_a_scope_output.md): "the chunk-id probe".
- [what_a_literal_head_admits](probes/part-6/what_a_literal_head_admits.py) and its [output](probes/part-6/what_a_literal_head_admits_output.md): "the head probe".
- [what_a_segment_filter_probes_beside_a_page_of_ids](probes/part-6/round-1/what_a_segment_filter_probes_beside_a_page_of_ids.py) and its [output](probes/part-6/round-1/what_a_segment_filter_probes_beside_a_page_of_ids_output.md): "the segment probe", 8,000 ids beside a posting of 121,001.
- [what_dev_does_where_the_review_looked](probes/part-6/round-1/what_dev_does_where_the_review_looked.py) and its [output](probes/part-6/round-1/what_dev_does_where_the_review_looked_output.md): "the dev probe".
- [what_a_page_of_one_folders_names_reads](probes/part-6/round-2/what_a_page_of_one_folders_names_reads.py) and its [output](probes/part-6/round-2/what_a_page_of_one_folders_names_reads_output.md): "the page probe", at 14,563, 99,403 and 402,403 rows on Postgres.
- [what_many_folders_beside_a_floating_glob_ask](probes/part-6/round-2/what_many_folders_beside_a_floating_glob_ask.py) and its [output](probes/part-6/round-2/what_many_folders_beside_a_floating_glob_ask_output.md): "the many-folders probe".

## The outcome wanted

A `glob`, `grep` or `search` that names a folder, a list of files or a glob with a literal beginning costs what lies in that place, and not what lies beside it.

- `grep("refund", paths=["/top"])` reads the 20 files of `/top`. It no longer reads the candidates of the whole store, and no longer reports a cut when the folder is far under every budget.
- `search("refund", paths=["/app/[slug]"])` reads five files, whatever else `/app` holds.
- A list of 16,000 files is found by one statement on each table that is read, up to 32,668 paths.
- `glob("/src/comp*")` reads the names that begin with `comp`, on both engines, the first time and the hundredth time a connection sends it. A page of it reads no more than the paths that begin with `/src/comp`.
- A caller refused a file sends the same statements as at a path that holds nothing, so the count of statements does not tell the two apart. This holds for `grep`, for `search`, and for a `glob` with no page, no `max_count` and no row ceiling.

It is seen by counting statements and rows visited while the store outside the scope grows and the scope does not.

## Builds on

- **On `dev`.** `descendants` and `descendant_bounds` spell a folder as a key range (READ, `descent.py:426`, `descent.py:460`). `scope_fan` already uses that range for a scope's roots (READ, `reads.py:782`). `membership` spells a chunked list (READ, `membership.py:44`), and `membership_budget` is 32,668 keys on both engines (READ, `dialects.py:701`). `Visibility.holds` judges one row (READ, `rights.py:952`). `pinned_join` keeps the written order of a join on SQLite (READ, `ranges.py:546`).
- **No sibling part.** Parts 1 to 5 and 8 may land before or after. Part 4 adds to `chunk_ids_for` a term that admits only entries whose present text is indexed (`encoded` and `indexable`); this is the function whose join this part turns round. It edits other functions of `lexical.py` too. Whichever lands second keeps both changes.
- **Part 7 waits for this part.** It uses the value of decision 1 by [the seam in the plan](plan.md#the-seam-between-parts-6-and-7). Until it lands, `search` asks for at most 5,000 ids, today's `SCOPE_ID_BUDGET` (READ, `search.py:196`).
- **The other half's part 9 pins statement counts.** Whichever lands second states the formulas of this spec's Cost section.

## Terms

- **Scope**: the folders in `paths=`, the files in `paths=`, and the globs in `globs=`, or in the pattern of `glob`.
- **Root**: one path of `paths=` that lies beneath its mount.
- **Key**: the whole path of one listed file.
- **Head**: the literal text a glob starts with, up to its first wildcard.
- **Successor**: the least text greater than every text that begins with a given head.
- **Span**: a stretch of the path order, from a low bound up to a high one. A folder is a span, and so is a head with its successor.
- **Segment term**: the name of a folder that every match has above it. `**/src/**` has the term `src`. The segment table lists the entries beneath each name.
- **Bound**: the keys, spans and segment terms of a call. A scope such as `**/*.md` has none and is called unbounded.
- **Pending rows**: files written since the last index pass, which are read by a scan.
- **Gates**: the compiled patterns that judge every row. A bound only narrows what is fetched, and the gates decide.
- **Generic plan**: a Postgres plan made without the values. From its sixth execution on a connection, a prepared statement may be served one.

## What the code does today

**A folder is found by the names in its path.** The allow-list is the list of entry ids a scope may touch. It turns `/monorepo/app/**` into the terms `monorepo` and `app` and joins their postings (READ, `pathterms.py:181`). Three things go wrong.

- `/top` has no folder above it, so its own literal has no segment term. One such arm makes the whole list void (READ, `pathterms.py:143`), and the call then reads the store.
- A name that occurs in many places is a long posting. `/app/[slug]` keeps only the term `app`, because a component holding `[` is not literal (READ, `pathterms.py:273`).
- The list has no ceiling. Its docstring records about 103 MB and 5.5 seconds at a scope of 1,000,000 entries (READ, `pathterms.py:47`).

The verb probe holds the scope still and grows the store from 2,000 files outside it to 20,000 (EXECUTED). Each figure is hundreds of steps.

| Call | 2,000 outside | 20,000 outside |
|---|---|---|
| `grep` in `/top`, 20 files | 906 | 8,508, reported as cut |
| `search` in `/top` | 455 | 2,358 |
| `grep` in `/app/[slug]`, 5 files | 136 | 1,252 |
| `search` in `/app/[slug]` | 53,946 | 5,218,839, reported as cut |
| `grep` of 1,000 listed files | 8,533 | 8,857, reported as cut |

The wall of 10 seconds cuts some of these calls, so the rows answered at 20,000 moved between two runs. The steps are what the table shows.

**A listed file is read as a folder.** Every root goes into the scope's folder clauses, and one that passes the caller's globs is also sent as a glob of its own text (READ, `src/vfs/fanout.py:117`). The storage is not told which roots are files. So 1,000 listed files make five statements of 200 folder clauses, in each of which nothing can match, and as many of 200 equalities (READ, `scope.py:276`). A list of more than 200 literal globs also voids the allow-list (READ, `pathterms.py:222`), because each one counts against a cap meant for joins.

**A literal beginning is a `LIKE`.** SQLite turns it into a range by itself. Postgres does so when it plans with the value in hand. A generic plan cannot: for `/src/comp%` it read and dropped 42,203 rows to return 10 (EXECUTED, the shape probe). `/src/comp*` pays this although it names one folder. A glob of one folder's names has a lookup of that folder only where its last segment opens with a wildcard, as in `/src/*.py`; where it opens with a literal, `_direct_child_parent` answers `None` on purpose and leaves it to the path's range (READ, `reads.py:1098`; EXECUTED, the dev probe). The lookup alone would not mend it. The child probe ran the lookup with the `LIKE` beside it, and a generic plan dropped 45,002 rows to return 11 (EXECUTED). That shape was a candidate: its label in the probe, "today", is wrong, and `dev` does not send it.

**A hidden file costs more statements than an absent one.** With the caller's rights already loaded, `grep` sent 13 statements at a hidden file and 11 at an absent one beside it on SQLite, and 15 and 13 on Postgres. `search` sent 17 and 16, and 19 and 18 (EXECUTED, the hidden-file probe). The lookup by path takes no rights, so it finds the hidden row, and the statements that follow are sent for it. `glob` sent equal counts. All of them answered `not_found`.

**The read that turns entry ids into chunk ids may be driven from the wrong side.** For 400 ids of 3,000 files, SQLite walked every indexed chunk and tested the 400 ids for each: 60,320 hundred steps. Driven from the ids it took 231 (EXECUTED, the chunk-id probe). At 6,000 files and above it chose the right side by itself.

## The problem

The work of a scoped call follows the store and not the scope. At 10,000,000 files a top-level folder of 20 files is read through the candidates of the whole store, and the budget of 25,000 candidates (READ, `src/vfs/ops.py:426`) is spent on files outside it. The answer is then short and says so, although nothing in the scope was large. A route folder named `[slug]`, as several web frameworks name them, pays for its parent. A list of files, which is what a shell pipe hands over, is slowest exactly where the reference deployment is busiest. A literal prefix on Postgres is fast five times and slow from the sixth. And a list with no ceiling is a list of 10,000,000 ids when a scope is the whole of a large folder.

## Decisions

### 1. A scope is handed over as one value, built once a call, with three members

Decided 2026-12-25: `pathterms.py` gains a class `ScopeBounds` and one builder, `scope_bounds`, and loses `allow_list_ids`. `glob_rows`, `grep_rows` and `search_rows` build it once, `glob_rows` once for each side of the tombstone it reads, because all three verbs read one scope and today each works out part of it.

The value holds `keys` (every listed file that decision 6 keeps, each with its id and path), `spans` (sorted, none overlapping another), `loose_keys` (the keys that lie in no span), `joins` (the arms that need segment terms) and `bounded`. It has the three members of the plan's seam.

- `predicates` gives the terms a statement carries. It has two spellings, decision 7.
- `count(ceiling)` answers how many entries the bound admits, and stops at `ceiling + 1`.
- `ids(ceiling)` answers their entry ids in ascending order, or `None` where there are more than `ceiling`. There is no form without a ceiling.

An unbounded scope answers `None` from both, and sends nothing. The two count directories as well as files, as the allow-list does, because what a leaf is, its extension or its kind, is a leaf fact, and the seam rules that a leaf fact counted under a limit could read a whole folder to find one file.

`count` sends one counting statement for the spans, and adds the number of loose keys, where the bound is keys and spans alone. Where it has a join, it calls `ids`, because an entry can lie in two arms and must count once, and the ids are remembered, so an `ids` call after it sends nothing. The class remembers at most one answer. Nothing in this part calls `count`. It is built and tested here because part 7 waits for the value whole. Decision 10 names who may read the figure.

### 2. Each arm of a glob is a key, a span or a join, and one of none unbounds the scope

Decided 2026-12-25: every admission arm, after its braces are expanded, is read into exactly one of these, in this order.

| The arm | It becomes | Example |
|---|---|---|
| literal to its end | a key | `/src/app/main.py`, `/Makefile` |
| a head longer than `/`, and no segment term after the head | a span | `/src/**`, `/src/comp*`, `/top/**/*.txt` |
| a segment term after its head, or no head and a segment term | a join, with the head's span as a condition | `/monorepo/**/migrations/**`, `**/src/**` |
| none of these | nothing: the scope is unbounded | `**/*.md`, `*.py`, `/*` |

A root is the span of its folder. `root/**` therefore needs no segment term, and a top-level root is bounded as any other is. A join keeps today's statement: the grouped count of its terms, the rarest term first, at most four terms, and all of the arm's terms rather than the ones after the head only (READ, `pathterms.py:84`, `pathterms.py:330`). The span is added to its `WHERE`. So a join visits at most what it visits today, which can be every posting of its rarest term. That is stated here as the plan asks, and it is the one read of this part that its limit does not bound.

Only joins count against the cap of 200 arms, because only a join adds a statement. More than 200 joins leave the scope unbounded, as today.

Under a call that matches without case, no pattern gives a key, a span or a join, and its arms are built as today. A key or a head read exactly would lose `/src/README.md` under `/SRC/readme.md`. Only `glob` folds its patterns: `grep` compiles its gates without a fold (READ, `grep.py:293`). The roots of a folded call are read exactly and take the key read as any other call's.

### 3. The head reads an escaped character as itself

Decided 2026-12-25: a new function in `pathterms.py`, `literal_head`, reads a class that holds one character and no negation, such as `[[]` or `[*]`, as that character. That is how `escape_glob` spells a root's own characters. `/app/[[]slug[]]/**` has the head `/app/[slug]/`, and a glob that is literal to its end by this reading is a key. The segment terms, the leaf names and the equality of `pattern_arm` read a component the same way, so `**/[[]slug[]]/**` has the term `[slug]`. A class of one character matches that character alone, so nothing is dropped by it. A folded call takes none of this, as decision 2 says.

`addressing.literal_prefix` stops at the first `[` and is not changed, because it also decides at which folder an anonymous caller is judged (READ, `addressing.py:188`), and a longer answer there would change who is refused.

The head probe ran 3,130 patterns over names holding `[`, `*`, `?`, braces, U+D7FF and U+10FFFF: of 4,973 admitted paths none lay outside its pattern's head or span (EXECUTED).

### 4. A head is bounded by itself and its successor

Decided 2026-12-25: the span of a head is `path >= head AND path < successor`. The successor raises the last character by one code point. U+D7FF is followed by U+E000, since the code points between are not characters. U+10FFFF has no next: it is dropped and the character before it is raised. A head of nothing but U+10FFFF has a low bound alone. A root's span stays the open range `root/` to `root0` that `descendant_bounds` gives.

The rule holds because both engines order these keys byte by byte, which is code-point order in UTF-8, and `DialectProfile.bytewise_keys` declares it (READ, `dialects.py:462`). On the generic floor, where it is false, the head stays a `LIKE` and the root keeps the floor's `LIKE`.

The translated `LIKE` stays beside the range as the exact filter, as [the prefix spec](../2026-12-04-a-globs-literal-prefix-is-read-by-its-range/spec.md) asks.

### 5. Spans are merged before they are used

Decided 2026-12-25: spans are sorted by low bound and swept once. A span inside another is dropped, and two that overlap are joined. A key inside a span is left out of `loose_keys` and stays in `keys`. So `paths=["/a", "/a/b"]` reads one range, no entry is counted twice, and the later statements have disjoint branches.

The merged spans and the loose keys serve `count`, `ids` and the tested spelling alone. The sought spelling takes every key that the key read kept, or every key of the call where none was sent, because the arm that gave a span may be narrower than the span. `/src/*.py` has the span of `/src/`, and beside it the key `/src/readme.md` lies inside that span and outside that arm. A scan without the key's own equality would lose the file with no record, where `dev` finds it: 31 rows for 30 `.py` files and the one listed, for all three verbs (EXECUTED, the dev probe). A key beneath `/.vfs` beside `/.v*` is the same case, because that arm hides `/.vfs`. A row that two statements of a scan both return is kept once, by merges that exist (READ, `scope.py:397`, `keyset.py:166`).

The reduction is done on spans and not on roots, because under an arm such as `src/*.py` the roots `/a` and `/a/b` admit different files. The folder clauses of a scan drop a root beneath another by the same sweep, since a folder clause carries no arm.

### 6. Listed paths are read once, by key, and judged by the caller's rights there

Decided 2026-12-25: one read, the key read, settles what the listed paths are. For `grep` and `search` it takes the distinct roots and keys of the side. For a scan with no index side, which is `glob` always and `grep` where the match is inverted or `allow_scan` lets a pattern with no literal through, it takes the roots alone, because the scan's own statement returns the rows at the keys and judges them. It goes in chunks of `membership_budget`, and selects `id`, `path`, `kind`, `owner_id` and `everyone_level` where `path IN (...)`. On the live side it carries `deleted_at IS NULL`. On the deleted side it carries the newest-deleted term of `liveness_filters`, so a path deleted 90,000 times answers one row and not 90,000.

What it finds decides three things.

- **A root is a folder only where a live directory stands at it.** A root that is a file has nothing beneath it, and neither has a path that holds no row. Neither gives a span. Two kinds of root are left as folders whatever is found: a root at or beneath `/.vfs`, whose rows are vfs's own, and every root of the deleted side, since a live folder can hold deleted files.
- **A key is kept only where the row's kind is one of `CONTENT_KINDS`**, because a directory has no body to match or to rank (READ, `src/vfs/models/entry.py:59`).
- **For a partial caller, a key is kept only where `view.holds(row, view.need)` says so.** A hidden file and an absent path then leave the same value behind, and the statements that follow are equal in number and in shape. In a scan with no index side the keys are sent as they came, hidden or absent alike.

The equality is claimed for `grep`, for `search`, and for a `glob` with no page, no `max_count` and no row ceiling. A `glob` that fills a page drops the rows its caller may not name and fetches again (READ, `keyset.py:8`), so over many listed paths it sends more at hidden ones, as it does on `dev`. At 40 literal paths and a limit of 1 it sent 6 statements where all were hidden and 2 where none existed; with no page it sent 2 and 2 (EXECUTED, the dev probe). No answer or record says so.

A hidden folder keeps its span, since a grant can lie beneath it, and it goes on costing its range. So its statements differ from an absent path's, as they do today. The equality is claimed for files alone.

`grep` and `search` with an index side send the key read whenever the scope has a root or a key. It replaces the lookup by path that they send today (READ, `pathterms.py:316`), so a call with one root sends no more statements than now. A scan with no index side sends it only where the scope's arms would not fit one statement. Below that, one statement of clauses is cheaper than a read before it, and a folder clause on a file finds nothing in one seek.

On Postgres every statement of the call reads one snapshot, since reads run at `REPEATABLE READ` (READ, `dialects.py:551`), and on SQLite in one read transaction. So a path cannot change its kind between the key read and the reads that use it.

### 7. The bound is spelled to be sought where it nominates, and to be tested where ids nominate

Decided 2026-12-25: `predicates` has two spellings, because the same range is an access path in one statement and a filter in the other.

**Sought.** The scan of `glob`, the scan of pending rows, and `grep`'s scan of the bodies that no index takes are driven by the bound.

- Each pattern arm carries its span, save a floating arm, which has none, and save an arm that finds its one folder by the lookup of decision 12. The span is inside the arm, beside its `LIKE`, never beside the `OR`, because a term beside the fan demotes its plan (READ, `reads.py:960`).
- Folders are the clauses of `scope_fan`, as today, over the roots that decision 6 left.
- Keys, those inside a span among them, go into the one fan as equalities while everything fits one statement, which is today's shape. Past that they leave it and are sent as `path IN (...)`, in chunks of the membership room left beside the rights, the page key and the kinds. Keys at or beneath `/.vfs` form their own list, since only they lift the rule that hides it.
- A page of `glob` leaves out, before it binds, the keys at or before the page's key.
- An empty bound of a scope that is not empty sends no statement. It never falls to the branch that reads without restriction (READ, `scope.py:361`).

**Tested.** A fetch by ids carries the merged spans, the loose keys and the joins as a filter only. Its ranges are written on `path || ''`, so that no engine can choose the path index for them. Written plainly, SQLite drove one page of ids from the folder's range, at 10,219 hundred steps against 5,703, and a folder of 5,000,000 would be walked once for every page (EXECUTED, the large probe).

A join is spelled there as its spans and, beside them, one `EXISTS` on the segment table for each of its terms, by four rules.

- **A term of the arm's head is not among them**, because the arm's span proves it already. Each join therefore keeps two lists: all its terms, which `ids` joins, and the terms after its head, which this filter uses.
- **At most four terms an arm are used**: those with the fewest postings first where `ids` has counted them, and the first by their text otherwise. A term left out only widens the filter.
- **Arms with the same terms are written once**, as the merged spans of all of them in one `OR`, and beside it one `EXISTS` for each term. The spans are written first. Where one of those arms has no head, the group has no span. So 60 folders beside `**/src/**` are 60 spans and one `EXISTS`.
- **There are never more than 200 `EXISTS`.** Where the groups would need more, each keeps the first `200 // groups` of its terms, and groups that are then alike are written once. That is at least one term each, since a bounded scope has at most 200 joins.

Each `EXISTS` ends in `LIMIT 1 OFFSET 0`, which keeps Postgres from turning it into a join, so it stays one probe of the `(segment, entry_id)` key for each id under both plans. Without that ending Postgres read the whole posting: 121,000 rows a term for a page of 8,000 ids, for one arm, for two arms in an `OR`, and for two arms beside a span, with the values and with a generic plan. With it, each term was at most one index-only probe an id in all six cases (EXECUTED, the segment probe). At that size the probes touch more pages than the scans, 91,330 against 22,415 for two arms. The shape is taken because its cost stays with the page while the other grows with the posting. The two figures are written as literals, `limit(literal_column("1")).offset(literal_column("0"))`, so a term binds one value; SQLite takes the same text and seeks the same key (EXECUTED, the segment probe).

The whole filter rides where it has at most 200 spans, those beside the joins among them, and its binds fit half the membership budget. Wider, it is declined, and the gates drop the rows, which is the rule the pushdown already follows (READ, `scope.py:233`). Decision 9 says what `grep` does then. The number of `EXISTS` never declines it, because that would lose files `dev` finds. `grep` in 60 folders with `**/src/**` has three terms an arm, 180 in all. With the list held, as on `dev`, it answered all 60 files; with no list and no walk it answered none, and a record of the cut (EXECUTED, the many-folders probe). Written by the rules above, the filter admitted the same 60 files on both engines. On Postgres it was 300 probes for 464 ids under both plans, where a term for each arm took 884 (EXECUTED, the same probe). The `OR` of groups and the `OR` of spans inside one are at most 200 deep each, inside SQLite's depth of 1,000.

The rarity hint on pending rows stays as it is. With it and without it SQLite read 300 listed paths by the path index (EXECUTED, the shape probe).

### 8. Ids of folders are read by one bounded branch each

Decided 2026-12-25: `ids(ceiling)` sends, for up to 200 spans a statement, one branch for each span, joined by `UNION ALL`: `SELECT id ... WHERE <range> AND <side> ORDER BY path LIMIT ceiling + 1`, and the same limit outside. No further statement is sent once more than `ceiling` ids are held, and Python sorts what is answered. Joins follow, each with the limit, under the deadline.

An `OR` of 200 ranges is not the shape. It made SQLite scan the whole path index, 10,503 hundred steps against 597, and made a generic plan on Postgres read the table (EXECUTED, the shape probe). The order inside each branch is needed too. Without it a generic plan gathered all 40,200 rows of a large folder before it applied the limit of 5,001; with it, both plans stopped at 5,001. 200 branches are inside SQLite's limit of 500 for one compound select, and bind at most 601 values.

A deadline that has passed before the last statement answers `None`, never a part of the list, because a part would drop rows with no word. If it passes during the key read, the remaining paths are not read, and the verb's own record of the wall covers them.

### 9. `grep` takes ids up to 100,000 entries, and past that walks the index's candidates inside the scope

Decided 2026-12-25: `grep.py` declares `SCOPE_ID_CEILING = 100_000`. Up to it, `grep` works as it does today: the ids meet the postings in the kernel, and a scope cheaper to verify than to look up is verified whole.

Past it, the kernel is asked for the pattern's candidates with no list, `SCOPE_ID_CEILING` ids at a time, in id order. Each page is fetched by id with the bound beside it as a filter, and judged by the gates and the rights, as candidates are today. The walk ends when it holds more than `SCAN_TIER_BUDGET` files that the scope admits and the caller may read, or when the candidates end, or at its share of the call's wall. The end is read after each statement of a page and not after the page, so a dense scope fetches at most one statement past the budget. The ids go out in ascending order, so what is held after any statement is the first of the scope by id. Only the first end is a cut at the candidate budget. It keeps the first 25,000 by id and adds today's record. The count that a budget is judged by is therefore a count of the scope's files and never of files outside it.

**The walk's share of the wall.** `grep.py` declares `SCOPE_WALK_SHARE = 0.5`. The walk reads a second deadline, made at the same moment as the call's, at half of its wall. The other half is for the bodies, which are read after the walk by a loop that stops at its first batch once the wall has passed (READ, `grep.py:476`). A walk that took the whole wall would answer no row: with the clock past the wall while 79 candidates were fetched `grep` answered 0 rows, and with the clock at 6 of the 10 seconds it answered all 32 that matched (EXECUTED, the dev probe).

- When the share passes, the walk stops and the files it holds are verified in the time left. The gates of the walk read the call's own deadline, so no fetched row goes unjudged because of the share.
- The first statement of the walk is sent whenever the call's own wall still stands, even where the ids took the whole share.
- The pending rows are read as they are after a cut at the candidate budget: a walk stopped at its share does not stop them. The wall's cause is therefore kept beside `truncations` and joined to it, once, after the scan of pending rows, because the test before that scan skips it for any other cause than the budget (READ, `grep.py:372`).

**Two scopes are not walked.** A bound of keys alone, with no span and no join, is never walked. Its ids are in hand in `keys`, and `grep` hands them to the kernel from there whatever their number, since they grow with the caller's own list. Where the filter of decision 7 is declined, the scope is not walked either, because every candidate of the store would come to Python: `grep` reads the first 25,000 candidates and reports the cut, as today. Nothing `dev` finds is lost by that: a filter is declined for more than 200 spans or for a long list of files, each of which is more than 200 arms, and `dev` holds no list past 200 arms (READ, `pathterms.py:222`).

One page of ids is what Python holds. For this the kernel function `candidate_ids` gains a last argument, `after: int | None = None`, which leaves out the ids up to and including it. The count it returns is then the count after it. Its callers that pass three arguments do not change. The seam's protocol number is raised on both sides, to the next free number when this part lands, since parts 4, 8 and 10 raise it too. The first kernel call is made where it is today, and each later one goes through the call's executor, so a long walk does not hold the event loop.

An unbounded scope, and a call with no scope, are not walked either. They read the first 25,000 candidates and report the cut, as today.

The figure is the smaller of two pressures. A list of `c` ids costs `c` rows. A walk that must find 25,000 files of a scope of `c` among 10,000,000 tests about 25,000 × 10,000,000 ÷ `c` candidates. The two are equal at `c` = 500,000. At 100,000 the list is about 3.6 MB of Python integers a call, and at 500,000 about 18 MB, held by each of the calls in flight. The smaller figure is taken for the memory.

### 10. The count of a scope is never said to a caller

Decided 2026-12-25: no answer, error, record or log line carries what `count` or the length of `ids` answers, because the spans are counted without rights, and a caller could read from it how much lies in a folder it may not see. The records of `grep` go on counting what their data names today: files scanned, files taken from the index, and the budget (READ, `grep.py:534`). Past the ceiling, the walk counts readable files only.

### 11. `search` asks for 5,000 ids and otherwise carries the bound beside its legs

Decided 2026-12-25: `search` calls `ids(SCOPE_ID_BUDGET)`. An answer takes the exact path it takes today. `None` takes today's wide path, and the tested spelling of decision 7 joins the pushdown that both legs carry. No other choice of `search` moves here: when it goes deeper, how deep and when it is exact are part 7's.

`chunk_ids_for` is written from the entries, `pinned_join(entry, docs, ...)`, so SQLite looks each id up and never walks the chunks. The ids it is given are bounded, and more scopes now reach it: `/top` and `/app/[slug]` took the wide path or a parent's list before. Nothing else in `lexical.py` changes here; part 4 adds its term on the entry to the same function.

### 12. A glob over one folder's names reads the range of the name

Decided 2026-12-25: two more arms gain a range, because a generic plan reads the whole table for each.

- In a statement with no limit, an arm for the children of one folder, such as `/src/comp*`, gains the lookup of its folder and carries `name >= 'comp' AND name < 'comq'`. Today an arm whose last segment opens with a literal has no such lookup: `_direct_child_parent` leaves it to the path's range (READ, `reads.py:1098`). It gains the lookup and the name's range together, and there that condition no longer applies. A pattern that is literal to its end is refused there in its place, since it is a key and is sought by its path. The refusals for a class, for `**`, for the trash and for a folded call stay, and such an arm carries the span of its head instead, but for a folded one, which stays as it is. The index of live children is keyed by the parent and the name, so the read is exactly the names. The child probe reads 11 rows on both engines, under both plans, in place of the 45,013 that a generic plan read with the lookup and no range (EXECUTED). It carries no path span, which would offer the planner a second and wider way in: `/src/compiled/` and all beneath it is inside `/src/comp`.
- **In a statement that stops at a limit in path order, the same arm carries the span of its head in place of the lookup and the name's range**, as the other arms do. Such a statement is a `glob` with a page, a `max_count` or a row ceiling, and every scan of `grep` and `search` (READ, `reads.py:624`, `scope.py:391`). The index of live children is not in path order for the planner, so the name's range read and sorted all 4,000 matching names for a page of 10 on Postgres, under both plans and at every size, where `dev` with the values in hand visited 11 rows. With the span the page visited 11 rows under both plans at 402,403 rows. In the smaller stores a plan could still read the span whole and sort it, 4,000 rows at 99,403, because it prices the span as a share of a small table. That is never more than the span, where the `LIKE` alone under a generic plan walks the store from its first path (EXECUTED, the page probe). Such a statement passes over what lies beneath a matching folder, as it does today.
- `pattern_arm` and `_direct_child_parent` take a keyword, `in_order: bool = False`, which says that the statement stops at a limit in path order. `glob_rows` passes its `streaming`, the rebuild of the arms at a page's key passes `True`, and `entries_for_scan` passes `True`. Where it is true, `_direct_child_parent` answers `None` for a last segment that opens with a literal, as today. An arm whose last segment opens with a wildcard, such as `/src/*.py`, keeps its lookup alone, with no span, in every statement, as today.
- A floating arm, such as `comp*`, carries the same two bounds on `name`. On Postgres they are written with the operators `~>=~` and `~<~`, because the live-name index is built with `varchar_pattern_ops` (READ, `src/vfs/models/rows.py:602`), and a plain `>=` cannot seek it: a generic plan read 42,203 rows with the plain range and 10 with these (EXECUTED, the shape probe). SQLite takes the plain ones. The bounds ride in every statement, limited or not. A page then may read every matching name and sort them, which SQLite does today: 643 hundred steps for a page of 10 at 4,000 names and 83 at 500. Without them Postgres walks the store in path order until the page is full: 6,574 rows for that page, and the whole store where the name is rare (EXECUTED, the page probe).

The choice of operator is a new field of `DialectProfile`, `name_index_operators: bool = False`, true for Postgres, since SQLAlchemy takes no position on the operators an index was built for. One helper beside `leaf_name_fact`, `name_range`, spells it. Where `bytewise_keys` is false, `name_range` answers no term and the `LIKE` stands alone. A floating arm stays unbounded in the sense of decision 2: `grep` and `search` under `globs=("comp*",)` do as today.

`ARM_FIXED_BINDS` goes from 9 to 11 for the two bounds. The facts beside a fetch by id keep their `LIKE`, as they seek nothing. Matching without case is not changed: it has its own terms and already uses the folder range (READ, `likes.py:112`).

### 13. The planner may read the table for a full chunk, and that is let be

Decided 2026-12-25: a key read is not forced onto an index. For 32,668 paths of 400,000 rows, Postgres planned with the values chose to read the table, 12,151 pages, and a generic plan sought each path, 130,675 page visits, most of them the same pages again (EXECUTED, the large probe). The planner's choice was the cheaper one there. Its cost grows with the table while the seek's does not, so the choice turns over as the table grows (INFERRED). Neither path visits more than the lesser of the table and about four pages a path. The plan pins therefore use lists far smaller than their store.

One bound array in place of a list of values is left until after 0.1.0, as the plan rules.

## Cost

Multipliers are the plan's: 150,000 verb calls a day, 50,000 of them `glob` and `grep`, 15,000 `search`, over 10,000,000 files. Every row rides on one verb call. No statement is added to a write, an index pass or a rebuild, no lock is taken, and no table or index is added.

| What | Today | After | Declared budget |
|---|---|---|---|
| the key read, 1 root | 1 statement by path | 1 statement by path | |
| the key read, 16,000 listed files | void: the store is read | 1 statement, 16,000 rows; 1,000 calls of this size a day are 16,000,000 rows by key | 32,668 paths a statement on both engines |
| the scan of pending rows, 16,000 listed files | about 160 statements: 80 of folder clauses, 80 of equalities | 1 | the same, less the binds of the rights and the kinds |
| `glob` beneath 16,000 listed files | about 80 statements | the key read, 1; no other, since a file has nothing beneath it | the same |
| `glob` of 16,000 literal paths | about 80 statements | 1 | the same |
| the ids of folders | 1 statement an arm, no ceiling | 1 for each 200 spans, each stopped at the ceiling + 1 rows | 200 spans, 601 binds |
| the ids of a segment join | 1 count and 1 statement an arm | the same, limited | 200 joins; the rarest term's postings are visited |
| ids held in Python | the scope: 10,000,000 at worst, about 360 MB | at most 100,001 for `grep`, about 3.6 MB; 5,001 for `search`; for `grep` over listed files alone, the caller's own list | the two ceilings |
| rows visited for a head on Postgres, generic plan | 10,000,000 | the rows of the span | |
| `/src/comp*` in a folder of 1,000,000 | the store, or the folder | the names that match; for a page, the paths of the span up to the page's end, and at most the whole span | |

**The walk of `grep` past its ceiling.** A page is 100,000 ids, so 4 statements of at most 32,668 values each, or 7 where the filter beside them fills its half of the budget, and one call of the kernel. For a partial caller whose rights take half of what is left (READ, `grep.py:730`), a page is up to 13 statements. A scope just past 100,000 of 10,000,000, with a pattern found in every file, needs about 2,500,000 candidates to find 25,000 of its own: 25 pages and 100 statements. A scope of 1,000,000 needs 250,000: 3 pages and 12 statements, where today it brings one list of 1,000,000 ids across the wire. A pattern found in few files ends the walk with its candidates. The worst case is a pattern in every file and a scope whose files all have late ids, 100 pages and 400 statements, or 1,300 for that partial caller. The walk's share of the wall, 5 seconds, ends it with a record. It is the dearest answer of this part. Where the share passes before the first file of the scope is met, the answer holds the pending rows alone, beside the record.

**The kernel in the walk.** The postings are fetched once and held. Each page decodes the chosen postings again from their start, because `after` leaves ids out of the answer and not out of the decode (READ, `crates/vfs-core/src/postings.rs:392`). `p` pages over a posting of `n` ids decode `p × n`, which is 10^9 at the worst case above, off the interpreter lock (READ, `crates/vfs-core/src/python.rs:966`), with 8 bytes an id held during a call: 80 MB at 10,000,000. The share of the wall is read before each call of the kernel and before each statement. A kernel object that keeps its place is the direction.

**The overshoot.** A folder that holds most of the store finds its 25,000 files in its first statement. It fetches at most one statement of 32,668 rows, where today fetches 25,000.

**The segment filter in the walk.** Each `EXISTS` is one index probe an id. A scope of one term over a page of 100,000 ids is 100,000 probes however many folders share the term, and two terms are 200,000. It does not grow with the posting. The most is 200 floating arms with a different term each: 200 probes an id, about 6,500,000 in one statement and 20,000,000 a page. The walk's share is read before each statement, so it ends such a call within one statement of its share. `dev` sends 200 joins there and holds their whole union.

**The one read with no limit that binds.** A join visits the postings of its rarest term. For `**/src/**` in an estate where one folder in a hundred is under an `src`, that is about 100,000 postings a call, as today, and now no more than the ceiling is brought to Python.

**A scan past one statement** pays the key read first. For 201 folder roots that is one statement more than today. No other call sends more, apart from a walk past the ceiling.

## Left as it is

- **Unbounded scopes and `ext=`.** `**/*.md` still reads the store's first candidates and reports the cut. The walk would answer more of them, and would let any such call run to its share of the wall.
- **The plan choice between composed patterns and folder clauses**, at 200 products (READ, `reads.py:423`). It is now made over the roots that decision 6 left, since the others can match nothing.
- **What an absent path costs beside a hidden folder.** The hidden-file probe shows two statements fewer, for all three verbs, at a path absent from an open folder than at one absent from a hidden folder. They are sent before this part's code, by the checks on the root itself, and an open folder is not a secret.
- **The time a hidden file takes.** One row is read and dropped. The claim is about statements.
- **`PRAGMA case_sensitive_like`** (READ, `dialects.py:491`). It stays, because the `LIKE` is still the exact filter beside each range and must read case as the matcher does.
- **A late page on SQLite.** Its plan takes one low bound of the path and may take the head's and not the page's key, so a page near the end of 4,000 names reads those before it: 276 hundred steps on `dev` where the first page takes 3 (EXECUTED, the page probe). The span beside the `LIKE` leaves that growth as it is.
- **A paged `glob` over hidden files.** It fills its page as today, by decision 6's account.
- **Exclusions.** `globs_not` never narrows a fetch, because a bound wider than an exclusion would drop rows that belong in the answer.
- **The gates.** They are compiled from the whole scope as the caller gave it, before decision 6 removes any root.

## Tests

Each is written first and fails before the code, except where it says "holds". A count of steps uses `sqlite_steps` and a count of statements uses `recorded`, both in `tests/support/statements.py`.

**The value**, `tests/storage/database/test_pathterms.py`. Class `TestAllowListSeam` becomes `TestScopeBounds`.

- `test_each_arm_is_a_key_a_span_or_a_join`: the table of decision 2, one case a row, `/Makefile` and `/top/**` among them.
- `test_an_escaped_character_belongs_to_the_head`: `escape_glob` of roots holding `[`, `]`, `*`, `?`, `{`, `}` gives a head equal to the root and `/`.
- `test_every_admitted_path_lies_in_the_span_of_its_head`: the generated paths and globs of `TestSupersetLaw`, joined by U+D7FF and U+10FFFF, as the head probe has them.
- `test_nested_and_touching_spans_are_read_once`: roots `/a`, `/a/b`, `/a-b` give two spans, and a key within `/a` is in `keys` and not in `loose_keys`.
- `test_a_folded_glob_gives_no_key_and_no_span`: a folded `/SRC/readme.md` leaves its arm unbounded, and `glob` still finds `/src/README.md`. The second half holds.
- `test_ids_answers_none_past_its_ceiling_and_stops_there`: a folder of 40 under a ceiling of 10 answers `None`, and the rows fetched are 11.
- `test_ids_visits_the_scope_and_not_the_store`: the steps for one folder are equal at 200 and at 2,000 files outside it.
- `test_two_hundred_folders_seek_their_ranges`: the SQLite plan of one statement names a search for each branch and no scan.
- `test_folders_that_share_a_term_send_one_probe_for_it`: 60 folders and `**/src/**` give a tested filter of 60 spans and one `EXISTS`, and `**/lib/**/src/**` beside `/a/**/src/**/lib/**` one group with no span.
- `test_a_filter_of_many_terms_keeps_fewer_an_arm`: 60 arms of four terms each after the head, no two alike, give at most 200 `EXISTS` and at least one an arm, and every path the arms match passes the filter.
- `test_count_agrees_with_ids_across_overlapping_joins`, and `test_ids_after_count_sends_nothing`.
- `test_two_hundred_and_one_literals_are_one_statement`: they are found, and nothing is void.
- `test_a_path_deleted_many_times_answers_one_row`, on the deleted side.
- `test_an_expired_deadline_answers_none`, amended from today's.

**The verbs through the public face.**

- `tests/storage/database/test_grep.py::test_a_top_level_folder_costs_its_own_files`: 20 files, with 200 and then 2,000 beside them, `SCAN_TIER_BUDGET` set to 100. Equal rows, equal candidates fetched, no `truncated`. The same test runs for `/app/[slug]`, and for a folder name that occurs in 20 other places.
- `tests/storage/database/test_search.py::test_a_folder_with_a_bracket_in_its_name_is_scored_exactly`: `chunk_ids_for` is given the folder's own ids and no others.
- `tests/storage/database/test_grep.py::test_a_scope_past_the_ceiling_answers_what_it_answers_under_it`: with `SCOPE_ID_CEILING` at 3 and then at its value, equal rows and equal errors, for a folder, a `**/name/**` and a list.
- `tests/storage/database/test_grep.py::test_a_walk_counts_only_the_files_of_its_scope`: the scope's files have the last ids, the budget is smaller than the number of files before them, and every file of the scope is answered with no record.
- `tests/storage/database/test_reads.py::test_a_listed_file_beside_a_narrower_glob_of_its_folder_is_found`: `/src/*.py` with `/src/readme.md`, and `/.v*` with a key beneath `/.vfs`, for `glob`, for `grep` with `allow_scan`, and for `grep` and `search` over pending rows. It holds today, and guards decision 5.
- `tests/storage/database/test_grep.py::test_a_walk_past_the_budget_keeps_the_first_files_and_says_so`.
- `tests/storage/database/test_grep.py::test_a_walk_ends_at_the_wall_with_its_record`, with the clock patched: matching files in the first page, the walk's share passed in the second, and one matching file pending. The rows of the first page and the pending one are answered beside one record of the wall. A second case passes the share before the walk starts, and the first statement's rows are still answered.
- `tests/storage/database/test_grep.py::test_a_dense_walk_stops_within_one_statement_of_its_budget`: the membership budget cut to a tenth of the page; the statements sent are those the budget needs, and one page is not finished.
- `tests/storage/database/test_grep.py::test_listed_files_past_the_ceiling_are_met_by_their_own_ids`: five listed files under a ceiling of 3, beside many matching files. The kernel is given the five ids once, and no other candidate is fetched.
- `tests/storage/database/test_grep.py::test_a_scope_too_wide_for_its_filter_is_not_walked`: 201 folders under a ceiling of 3. The kernel is asked once with no list, and the candidates past the budget are reported. It holds today, when such a scope is unbounded.
- `tests/storage/database/test_grep.py::test_many_folders_beside_a_floating_glob_are_walked`: 60 folders and `**/name/**` under a ceiling of 3, beside more matching files with lower ids than the budget holds. Every file of the scope is answered with no record. It holds today, and guards decision 7.
- `tests/storage/database/test_reads.py::test_a_page_of_one_folders_names_costs_the_page`: the steps of a first page of 10 of `/src/comp*` are equal at 500 and at 4,000 matching names. It holds today, and guards decision 12.
- `tests/storage/database/test_reads.py::test_a_glob_of_many_literal_paths_sends_one_statement`: 1,000 paths, whose rows equal those of single calls. `test_a_glob_beneath_many_files_sends_the_key_read_alone`: 1,000 roots that are files.
- `tests/storage/database/test_reads.py::test_a_page_of_listed_files_binds_only_the_keys_after_it`.
- `tests/storage/database/test_reads.py::test_a_scope_of_absent_paths_reads_nothing_and_answers_nothing`: past one statement, no statement follows the key read, and no row outside the scope appears.
- `tests/storage/database/test_lexical.py::test_the_chunk_ids_of_a_scope_are_driven_from_its_entries`: the SQLite plan's first line names the entries, on the store of 3,000 files where it does not today.

**Rights**, `tests/storage/database/test_rights.py`.

- `test_a_hidden_file_sends_the_statements_of_an_absent_one`: the caller's rights loaded first, then `glob`, `grep` and `search` at a hidden file and at an absent path beside it, each with one path and with 300, the `glob` with no page, no `max_count` and no row ceiling. Equal counts, equal statement texts, and answers that differ in the path alone. Pending and indexed states both. `grep` and `search` fail today.
- `test_no_record_of_a_scoped_call_counts_what_the_caller_cannot_read`: a folder with 5 readable and 50 hidden files, past the ceiling and under it. The errors are equal to those of a store without the 50. Under the ceiling, where today's index cut counts hidden ids, the budget is set above the 55, so the case is about the scope and not that cut.

**The contract**, `tests/support/storage_contract.py`, so it runs on every storage and on the Postgres leg.

- `test_a_scope_answers_the_same_whatever_shape_finds_it`: folders at the top level, nested, with a bracket, listed files, an absent path and a mix, for `glob`, `grep` and `search`, live and in the trash, against the answer filtered from the unscoped call.
- `test_nothing_live_stands_beneath_a_path_that_is_not_a_live_folder`: holds. It pins what decision 6 rests on, after a write, a move, a delete and a restore.

**Postgres plans**, `tests/storage/database/test_subtree_range.py`, class `TestPostgresPlan`, marked `postgres` and `slow`, run where `VFS_TEST_POSTGRES_URL` is set. Each statement is recorded from the public call, prepared, executed six times and explained on the seventh, and again with a generic plan forced. What is asserted is the index condition and the rows visited.

- `test_a_literal_head_seeks_its_range_on_the_sixth_execution_and_after`, for `/src/comp*/**`, `/src/comp*` and `comp*`. The second is explained twice: with no page, where its index condition names the parent and the name, and with a limit of 10, where it names both ends of the path's range and visits no more rows than the span holds. It does not assert that the page stops at 11 rows, because a generic plan over the class's store of 10,000 may read the span whole.
- `test_the_ids_of_folders_stop_at_the_ceiling_under_a_generic_plan`.
- `test_a_key_read_seeks_each_path`: 50 paths in the store of 10,000 that the class already builds.
- `test_a_page_of_ids_is_never_driven_by_the_folder`: no index condition names the path.
- `test_a_segment_filter_probes_its_key_for_each_id`: a page of 8,000 ids beside a posting of 120,000, cloned in SQL as the segment probe clones it, one arm and two, with the values and with a generic plan. The rows read from the segment table are at most one an id for each term.

**The kernel.** `crates/vfs-core/src/postings.rs` gains `after_leaves_out_the_ids_up_to_it`, and `tests/test_native.py` passes `after` through its comparison with the readable reference: pages joined end to end equal the whole.

**Tests that break and are amended.**

- `test_pathterms.py`: `test_a_top_level_literal_still_voids_the_channel` is replaced by its opposite. `test_a_channel_wider_than_the_fan_voids_pruning` counts joins alone. `test_a_literal_arm_returns_a_deleted_row_at_its_path` and `test_a_literal_arm_returns_every_row_at_its_path` state one side each. `test_a_root_beside_its_subtree_admits_the_scope_and_the_root_alone` loses the root's own row, which is a directory.
- `tests/support/database_helpers.py`: `AllowListSpy` stands in for `ScopeBounds.ids`. Its users keep their meaning. `test_a_scoped_grep_builds_a_list_of_its_scope_and_its_root` counts 2 and not 3, since the root's own row is not kept.
- `test_grep.py` and `test_search.py`, `test_the_prefilter_plan_switches_on_the_product`: their ten roots are created, since a root that is not there no longer counts. The two tests of budget names add `SCOPE_ID_CEILING` and `SCOPE_WALK_SHARE` where they list constants.
- `test_a_wildcard_a_class_a_floating_name_or_a_top_level_literal_names_no_path` in `test_pathterms.py` loses the cases `src/[*]/x.py` and `/Makefile`, which are keys now, and keeps the rest.
- `test_reads.py`: `test_ten_thousand_roots_and_64_arms_build_10064_sql_arms` creates its 10,000 folders. The two tests that charge `ARM_FIXED_BINDS` read the constant and hold.
- `tests/test_native.py` pins the protocol number, and `tests/lint/allowlist.py` names the function that reads by path and its sides.
- `tests/shell/test_engines.py::test_a_statement_count_grows_with_the_chunks_of_the_list` holds, at a lower count.

## Scope

**In.**

- `src/vfs/storage/backends/database/pathterms.py`: `ScopeBounds`, `scope_bounds`, `literal_head`, the key read, the ids and the count.
- `src/vfs/storage/backends/database/scope.py`: `scope_channels`, `entries_for_scan` and the pushdown take the value.
- `src/vfs/storage/backends/database/reads.py`: `pattern_arm`, `scope_fan`, `AdmittedScope`, `_direct_child_parent`, `glob_rows` and the bind constants.
- `src/vfs/storage/backends/database/grep.py`: the ceiling, the walk and its share of the wall. `search.py`: the call for ids and the pushdown. `lexical.py`: `chunk_ids_for` alone. `dialects.py`: one field.
- `crates/vfs-core/src/postings.rs`, `crates/vfs-core/src/python.rs`, `src/vfs/_native.pyi` and `src/vfs/native.py`: `after`, and the protocol number.
- The tests named above.

**Out.**

- When `search` is exact, how deep it goes, its ceiling and its record: part 7.
- How the vector leg reads: part 5. Pages of `grep`: part 10.
- A walk of an unbounded scope, one bound array for a list, and a stored folded name: after 0.1.0.
- The settings of a read, and a plan made for one caller's rights: part 10 of [the other half](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md).

## What the docs must say

- The module docstring of `pathterms.py` is rewritten: keys, spans and joins, what each visits, the ceiling on ids, and the join's one unbounded visit. The paragraph on the list's memory goes, and so does the one that says a top-level literal is unbounded on purpose.
- The docstrings of `grep_rows`, `glob_rows`, `search_rows`, `entries_for_scan`, `pattern_arm`, `_direct_child_parent` and `candidate_ids` describe the new inputs. `glob_rows` keeps its sentence that a pattern with no literal beginning has no path range.
- No page under `documentation/` names the allow-list, and no public name, argument or error changes. No page changes in this part. The paragraphs of `documentation/reference/shell.md` on a list of paths (`:299-309`) become untrue with it, and part 7, which lands after it, rewrites them.

## Earlier decisions this reverses

- **A top-level literal leaves the channel void on purpose**, because bounding it would hold a wide scope's ids in memory (module docstring of `pathterms.py`, from [a scoped grep finds its root by path](../2026-11-21-a-scoped-grep-finds-its-root-by-path/spec.md)). The ceiling on ids removes the reason.
- **The lookup by path carries no side and no rights**, because the later fetch keeps the side (`pathterms.py:316`). It now carries both, since the rows it returns decide which statements follow.
- **A literal path counts as an arm** toward the cap of 200 (`pathterms.py:222`).
- **An arm whose last segment opens with a literal has no lookup of its folder**, because a folder may hold thousands of children (docstring of `_direct_child_parent`, `reads.py:1098`). The range of the name beside the lookup removes the reason in a statement with no limit. In one that stops at a limit the decision stands.
- **The candidate budget of `grep` counts what the index nominates.** Past the ceiling it counts what the scope admits and the caller may read.

## Not checked

- No test of the suite was run against these shapes, and no code was written. The shapes were run as statements of a probe.
- 10,000,000 files. The largest store was 400,000 rows, cloned in SQL. That the planner's choice for a full chunk turns over with size is inferred.
- The time of 100 pages of the walk on either engine, and how many pages fit its share of the wall. It is bounded and not measured, and half is a starting figure.
- `chunk_ids_for` on Postgres, under either plan.
- Postgres 15, 17, 18 and 19. The pull request's CI runs them.
- The fenced segment filter past 8,000 ids and a posting of 121,001, and beside the vector leg of `search`. That each term stays one probe an id there is INFERRED from the fence.
- The size at which a generic plan on Postgres stops a page of `/src/comp*` at its limit. It lies between 99,403 and 402,403 rows for the store of the page probe.
- The time of a tested filter of 200 `EXISTS` over a statement of 32,668 ids. Its probes are counted by arithmetic and were not run.
- That nothing live stands beneath a path that is not a live folder was not proven from the code. A test of the contract pins it.

## Choices to confirm

- **The ceiling of `grep`: 100,000 ids, or 500,000.** Taken: 100,000. It holds about 3.6 MB a call and not 18, and a scope between the two takes a walk that may cost up to five times the rows. One constant changes it.
- **Past the ceiling: a walk to its share of the wall, or today's first 25,000 candidates with the bound beside them.** Taken: the walk, because the short read drops files of the scope that nothing else would find. What the walk has found at its share of the wall is verified and answered. It costs up to 400 statements in the worst case, 1,300 for a partial caller with many grants, and an argument of the kernel. A scope past the ceiling whose files all have late ids may still get its pending rows alone, beside the record, where today's list of every id would answer 25,000 of them at the cost of holding that list.
- **The walk's share of the wall: half, or another part.** Taken: half, because finding and verifying are both needed for a row and neither was measured at this size. One constant changes it.
- **A paged `glob` over many hidden files: more statements than at absent ones, or a rights term in the page's statement.** Taken: left as on `dev`, because the pages of listings belong to the other half and no answer says so.
- **Rights in the key read, or structure alone as the plan's seam has it.** Taken: rights are judged on listed files, because that is what makes a hidden file and an absent one send the same statements. The count of folders stays structural, and no caller is told either.
- **A hidden folder goes on costing its range.** The other side answers from the caller's grants whether anything readable lies beneath, before the range is read. Not taken: it is a second resolution of rights, and the caller is answered `not_found` either way.
- **The range of a name for `comp*` and `/src/comp*`, which no source asks for.** Taken: a generic plan reads the table for each, as it does for a path, and the prefix spec's reason holds for both. It adds one field to the dialect profile.
- **A page of a floating name such as `comp*`: the range of the name, or the `LIKE` alone as today.** Taken: the range, because it bounds a page by the names that match and the `LIKE` alone on Postgres bounds it by nothing. A name that a great many files share, such as `index*`, may then cost a page all of those names, where a walk in path order could have met ten of them early. SQLite reads it that way today.

## One line

A folder, a listed file and a literal beginning are each read by their own keys, handed over as one value with a ceiling, so a scoped call costs its scope on both engines, and a hidden file costs the statements of an absent one in every call but a `glob` that fills a page.
