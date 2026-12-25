# Search, grep and glob rank the same on both engines and cost what they return: the plan

This page cuts the first half of spec 9 of the [ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) into nine parts, numbered 2 to 10, each of which is built and lands alone. It was written on 2026-12-25 and checked against `dev` at `0b0dbfda`. It was reviewed once on 2026-12-25 and amended: every finding of [the review](reviews/part-1-spec-review.md) is answered in the text. Nothing in it is built. The second half of spec 9 is [both engines hold at the reference scale](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md): locks, engine failures, close and cancel, listings, batches and the schema's life. The sources are the finding-verb rows of spec 9 in [the folded list](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md), stories E1 to E6 of [the roadmap](../../context/standards/roadmap.md), three faults that [the check of the plan](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md) and [the run of the tree](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/today.md) found with no spec, and the drafts dated 2026-12-22 to 2026-12-24. Each claim is marked EXECUTED (run for this plan), READ (read in the tree, with `path:line` at `0b0dbfda`) or INFERRED.

## The outcome wanted

- **An agent over MCP** asks `search`, `grep` or `glob` beneath a folder or over a list of files and gets the best answer that folder or list holds. A file that shares no word with the question does not appear because a hash collided. A pattern that cannot be read is refused in words that say what to change. A file that was not read is counted, never passed over in silence.
- **A host developer** builds the index with one call on the file system already held, from the async face or the sync one. The embedder is named in one string. The same files give the same top ten before and after Postgres gathers statistics.
- **A pipeline** loads 10,000-file batches, refreshes, and hands a list of thousands of files from one step to the next. The number of statements grows with the chunks of the list and not with the store. A slow embedding provider ends with every file embedded.
- **A person who approves or shares files** can rely on this: the ranking, the scores and the counts that a finding verb answers depend only on what its caller may read. The record of an index pass counts for the whole mount, and it names no file that its caller may not read. Above 20,000 readable chunks on Postgres one thing is outside this: which of a caller's own chunks an approximate walk misses, and how long it takes, can depend on files that caller cannot read.

After the work, the following is a whole program. `rebuild` does not exist on either face today (EXECUTED, [output](probes/plan_what_dev_does_today_output.md)).

```python
from vfs import Authority, Entry, SQLiteStorage, VirtualFileSystem
from vfs.embedding import embedder_from_spec

system = Authority.system()
storage = SQLiteStorage(path="kb.db", embedder=embedder_from_spec("model2vec"))
with VirtualFileSystem(storage=storage) as fs:
    fs.write([Entry(path="/kb/refunds.md", content="Refunds are paid in 30 days.")], parents=True, authority=system)
    built = fs.rebuild("/", authority=system)            # part 2
    assert built.success
    best = fs.search("when is a refund paid", paths=["/kb"], authority=system)
    page = fs.grep("refund", case_mode="insensitive", limit=50, authority=system)   # part 10
```

## Terms

- **Leg**: one of the two rankings that `search` joins. The lexical leg scores words by BM25. The vector leg scores by cosine distance between embeddings.
- **Fusion**: the join of the two legs' scores into one, half and half by default.
- **Pass**: one run of `rebuild` or `refresh`, which brings the index up to date.
- **Overlay**: the rows written since the last pass. The verbs read them beside the index.
- **Whole caller, partial caller**: a caller who may read every row of a storage, and one who may read some.
- **Allow-list**: the entry ids that a call's globs and roots admit, resolved before the index is read.
- **Scope**: what the roots, the listed files and the globs of one call admit, before rights are judged.
- **Ceiling**: the most entries a scope may hold and still be ranked exactly.
- **Window**: how many of the nearest chunks the vector leg asks the engine for.
- **Cut walk**: a walk of the vector index that ended with fewer rows than its window, so that nothing shows whether more were there.
- **Narrow rung, wide rung**: the two ways `search` applies a scope. The narrow rung scores only the scope's chunks. The wide rung scores the whole index's best chunks and drops the ones outside the scope.
- **Gate**: the check that admits or refuses a `grep` pattern before any row is read.

## The one idea

**The set a caller asked about bounds the work and decides the answer.** That set is the roots, the globs and the caller's rights together. The rest of the store is neither read nor allowed to change the result.

Most faults in the sources break this rule in one of two ways. Some read more than the set, such as a sort of every readable chunk. Others let what is outside the set decide the answer: better files elsewhere empty the search of a folder. The rest are silences, where the verb met something it could not read and did not say so.

## Rulings in force

- **Four audiences are first-class, and 0.1.0 has no target date and no beta** (2026-12-08, in [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md)). A part is not cut for time.
- **SQLite and Postgres answer the same**, and nothing is designed toward a scale cap ([AGENTS.md](../../AGENTS.md), "Production posture").
- **A read costs in proportion to what it returns, never to the corpus** (AGENTS.md, "The reference deployment").
- **Storage owns no background work.** A pass runs when a host calls it. No part starts a timer or a task.
- **`search` keeps ranking through the rebuild that follows a change of chunk generation** ([grep reads a pattern as its matcher does](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md), choice 4). Part 2 adds a warning and no refusal.
- **A glob channel is refused before any mount is asked, in the words of its own verb.** It holds today for `search` and `grep` (EXECUTED) and part 8 adds one rule to the same gate.
- **`grep`, `glob` and `search` in a shell line are served by the public verbs and read like bash** (2026-11-22). Every served `grep` passes `allow_scan`. Part 10 keeps both.
- **Searching a caller's tools by rank is in 0.1.0** (2026-12-15). It is built, and part 4 changes the kernel beneath it, so its tests run with that part.
- **Rendering at write and a key list sent as one bound array wait until after 0.1.0.** Counted pins are written for the builders as they are.
- **No numeric acceleration library.** Scoring work is in `crates/vfs-core`, and each kernel has a readable oracle under `tests/support/oracles/`.

## What the tree holds on dev

The facts marked EXECUTED come from [one probe](probes/plan_what_dev_does_today.py) and [its output](probes/plan_what_dev_does_today_output.md), on SQLite and the in-memory store, or from the output linked beside the fact.

**The index.** `rebuild` and `refresh` are async methods of the storage (READ, `src/vfs/storage/backends/database/backend.py:1940-1946`) and a command, `vfs rebuild`, which builds the root storage alone (READ, `src/vfs/cli.py:226`). Neither face has them (EXECUTED). `asyncio.run(storage.rebuild())` beside a sync face never returns on the in-memory store, and does return and build on a SQLite file (EXECUTED).

**The embedder.** The hash embedder is the in-memory store's default (READ, `src/vfs/storage/backends/memory.py:92`). Over four files, a search for two words of one file returns all four. A search for two words that no file holds also returns all four, the first with a score of 1.0 (EXECUTED). `embedder_from_spec` parses `hash`, `model2vec` and `openai` names and has no `langchain` scheme (READ, `src/vfs/embedding/spec.py`). A local provider takes 2,048 texts a batch (READ, `src/vfs/embedding/provider.py:42`), and a batch that passes 120 seconds ends the step (READ, `src/vfs/storage/backends/database/embed.py:89`, `:561`).

**The lexical leg.** Block summaries are chosen in two rounds, and the second round can leave out a block that a top-ten row needs (READ, `crates/vfs-core/src/lexical.rs:552`). [Its source](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md) measured a wrong top ten in 34 of 100 queries of three common words. A partial caller's statistics count only what that caller may read, which is right, but `_visible_corpus` and `_visible_chunks` still count the old text of an edited file (READ, `src/vfs/storage/backends/database/lexical.py:564`, `:630`).

**The vector leg on Postgres.** A whole caller's wide search goes through the HNSW index when the planner chooses it. No `ef_search` is set (READ, a search of `src/vfs` finds none), and the ranking pin turns the index off to pass (READ, `tests/ranking/pins.py:39`). A partial caller sends one sort of the readable chunks for each visibility clause (READ, `src/vfs/storage/backends/database/search.py:699`). The index has two caps of its own, and vfs sets neither: the rows a walk may visit, 20,000 by default, and the memory it may hold, which is one `work_mem`, 4 MB by default. Over 40,000 rows of which the last-ranked was the one inside a filter, the walk removed 20,024 rows and answered none. With the row cap at 200,000 it stopped at 38,146 rows, on its memory, and answered none. With 64 MB of memory beside that row cap it answered the row. With 64 kB it stopped at 394. A wider window changed nothing (EXECUTED, [output](probes/part-5/the-walk/part_5_what_an_index_walk_answers_at_its_caps_output.md)).

**Scopes.** A scope of at most 5,000 entries is ranked exactly (READ, `search.py:196`). Past that, only the top 1,000 chunks of the whole index are scored, then once 4,000. Over 6,000 matching files in one folder and 5,000 better ones in another, a search of the first folder returns **no row** and a `Truncated` record (EXECUTED). A folder of two matching files at the top level also returns no row, because a top-level root resolves to no allow-list (EXECUTED). A list of 100 files is ranked and a list of 300 is not: it returns no row (EXECUTED). A listed file counts as one arm of the channel, and a channel past its arm cap gets no allow-list (READ, `pathterms.py`, `allow_list_ids`). So a list falls off the exact rung at a few hundred files. `grep` over 1,000, 2,000 and 4,000 listed files sends 20, 30 and 50 statements, and `glob` sends 8, 13 and 23 (EXECUTED).

**Patterns.** A pattern of 500 nested groups and a repeat count of eleven digits each raise out of the verb. Over two mounts the exception is an `ExceptionGroup` (EXECUTED). In a shell line, 300 nested groups raise `RecursionError` out of `cli` (EXECUTED). `[[:alpha:]]` is admitted with two Python warnings, and `\p{L}` is refused by a parser that is not the matcher's (EXECUTED). Of 53 patterns run through both, the matcher reads 18 that the gate refuses (EXECUTED, [output](probes/part-8/part_8_where_the_two_parsers_differ_output.md)). `glob("/mine/../course/*.md")` answers an empty success, as do `grep` and `search` with that glob (EXECUTED).

**Bodies.** A `grep` for lines raises `UnicodeDecodeError` when one stored text is not UTF-8. `rebuild` over the same store fails as a whole (EXECUTED). `search` says that one binary file waits for a rendering, and `grep` over the same scope says nothing (EXECUTED).

**Pages.** `glob` takes `after` and `limit`, and `grep` takes neither (READ, `src/vfs/base.py:3190`, `:3297`).

## What moved in the tree since the sources were checked

- **Rows in hand are gone.** `grep`, `search` and `glob` no longer take earlier results. They take `paths`. `search` expands its globs before routing (READ, `src/vfs/base.py:3491`), and both verbs answer a trash path that is handed to them (EXECUTED). Of [search and grep agree over rows in hand](../2026-11-21-search-and-grep-agree-over-rows-in-hand/spec.md), the cost and rank of a long list remain, which are parts 6 and 7.
- **[Glob matches case-insensitively](../2026-11-25-glob-matches-case-insensitively-on-every-engine/spec.md) is built.** `glob(case_mode="insensitive")` finds `secret.md` for `SECRET.MD` (EXECUTED), and the fold has its own terms in the allow-list (READ, `src/vfs/pattern_matching/glob.py`). It needs no part.
- **The test side of [the Postgres ranking pin](../2026-11-24-the-postgres-ranking-pin-holds-under-load/spec.md) is built**: ties break by distance and then chunk id, a recall floor pins the index, and the pin reads exactly. The product's own flip remains, and part 5 takes it.
- **The vector leg's statement is one the index can serve on every Postgres version.** This is decision 3 of [the statistics spec](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), and it is built.
- **A pending file is narrowed by its signature in `grep` and ranked by its chunks in `search`** (pull request 149). A file the index refuses keeps its signature, so [the draft on refused files](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md) looks built. Part 9 confirms it with one counted test.
- **Whole-literal globs and one-level globs no longer use `LIKE`.** They are an equality and a parent lookup (READ, `src/vfs/storage/backends/database/reads.py:960`). Only a partial prefix still pays, which is what part 6 has left of [the prefix spec](../2026-12-04-a-globs-literal-prefix-is-read-by-its-range/spec.md).
- **Story E3 is built but for one scheme and the check of each identity. Part of story E5's leak test exists** (READ, `tests/storage/database/test_search.py:2093`). The staleness trait still says `overlay` alone (READ, `src/vfs/storage/protocol.py:144`).

**What the plan assumes of pull request 140 and its evaluation.** Pull request 140 (`origin/perf/arch-3-path-ordered-search`) numbers chunks in path order so that a folder is a range of numbers. The branch `origin/claude/evaluate-path-ordered-search` holds an evaluation, dated 2026-12-25, whose verdict is not to merge it as it is and to cut the numbering again from `dev`. The plan assumes neither. No part reads a path-ordered number. The evaluation ran the branch and recovered the exact count of hidden files holding a word (0, 1, 7 and 40, right each time), because the branch scores a partial caller under whole-corpus statistics. On `dev` the same test learns nothing. So parts 4 and 7 keep statistics of the visible set. On `dev`, a partial caller's lexical search costs what that caller can read, which this plan leaves, as What is left out says.

## The parts

"Core" is what 0.1.0 cannot ship without: a wrong answer, a raised exception, or a cost that the reference deployment cannot carry. "Full" is finished in 0.1.0 and could land last.

| Part | File | What is true when it is done | Converted from | Core or full |
|---|---|---|---|---|
| 1 | this page | the cut, the order and the choices are written | | |
| 2 | [part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md](part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) | `fs.rebuild(path)` and `fs.refresh(path)` run a mount's pass from both faces, and a search over an index built by another tokenizer says so | "a user of the sync face cannot build the index" and "a tokenizer change can lose results", both with no spec | core |
| 3 | [part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md](part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) | the default local model is settled, one string names any provider, a slow provider finishes, the hash embedder adds no file that shares no word, and a how-to page shows it | E1, E2, E3, E6; the hash fault with no spec; the two potion test specs | core |
| 4 | [part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md) | the lexical top is the true top, each block is visited once, and a partial caller's scores move with nothing hidden or superseded | the second round; the scorer; superseded text; E5 | core |
| 5 | [part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md](part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md) | the same files give the same vector ranking before and after `ANALYZE`, a partial caller walks the vector index, and the quality pins run on the product's own path | the before-and-after spec; the partial caller's vector spec; the ranking pin; E4 | core |
| 6 | [part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md) | the statements of `glob`, `grep` and `search` read a folder's range, a listed file's key and a literal prefix's range, and nothing else | the directory range; the file root; the literal prefix; rows in hand (its cost) | core |
| 7 | [part-7-a-search-beneath-a-folder-or-over-a-list-ranks-what-is-inside-it.md](part-7-a-search-beneath-a-folder-or-over-a-list-ranks-what-is-inside-it.md) | a scope of any size answers its own best files, and an empty answer with no record means that nothing inside matched | the long list; rows in hand (its rank); the empty folder found by this plan | core |
| 8 | [part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md](part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) | one parser admits a pattern, no pattern raises or holds the loop, and a glob with `..` is refused | the gate; the long pattern; the unreadable pattern; the dot-dot glob | core |
| 9 | [part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md](part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md) | one damaged or unrendered file body costs a warning, never a call or a pass | the non-UTF-8 scan; the bytes rows; the pass over a body that is not text; the refused file | core |
| 10 | [part-10-grep-answers-a-page-at-a-time-and-a-shell-line-stops-when-its-reader-does.md](part-10-grep-answers-a-page-at-a-time-and-a-shell-line-stops-when-its-reader-does.md) | `grep` takes `after` and `limit`, a served `grep -r` holds one page, and the library's `grep` agrees with GNU grep in the forms left | the paged grep; the four GNU forms | full |

## The order, and what waits on what

```text
2  the call that builds the index          waits on nothing
3  the embedder                            waits on nothing
4  the word ranking                        waits on nothing
8  the pattern gate                        waits on nothing
5  the vector leg on Postgres              waits on 3 and 4
6  folders and lists read by range or key  waits on nothing
9  what could not be read                  waits on 2 and 8
7  search inside a scope                   waits on 4, 5 and 6
10 pages of grep                           waits on 6, 8 and 9, and on part 6 of the other half
```

- **2 first**, because later pages and end-to-end tests build an index through it.
- **3 and 4 before 5.** Part 3 changes which rows the vector leg may add. Part 4 changes the lexical scores. The quality gate that part 5 sets is a number over both, so it is measured once, after them.
- **6 before 7.** Part 7 ranks a scope, and part 6 hands that scope over, by the seam written below.
- **5 before 7.** Part 7 reports a cut walk, and part 5 is what tells it that the walk was cut.
- **8 before 9.** Both edit the matcher's module, and part 9's warning is raised where part 8 leaves the call.
- **2 before 9.** Part 9 changes what a pass answers, and part 2 fixes the shape in which a face returns it.
- **9 and 6 before 10.** A page must know which roots it reads and which records it repeats.
- Parts 2, 3, 4, 6 and 8 can be built at the same time. Parts 2, 3, 4 and 6 each edit a different piece of `search.py`: a record, the fusion, the call of the lexical scorer, and the call that resolves the scope. The later to land merges the earlier.

Across the ten specs: part 2 adds two names that [spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) must list, and part 10 adds two arguments. Part 4 adds one public trait key, `search_vector_staleness`, with the values `none` and `pass`, which spec 10 must list too. The rest is shared with [the other half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md), whose parts are named "its" here. Where no order is given, the second to land merges the first.

- `cursor.py` and `listing.py` belong to its parts 6 and 7. Part 10 here builds after its part 6 and opens a `Cursor` for `grep` as `glob` does (READ, `src/vfs/base.py:3268`). It widens the cursor's types to `grep`, lets `refusal` take any key for `grep`, and has `_touches_trash` read `globs`. It narrows one rule of the cursor, for `grep` alone: the step past rows that a deeper mount covers goes on past a `truncated` record that came with a key. It gives `grep`'s calls the same time limit once its part 7 lands.
- `ranges.py`, `rights.py` and the settings sent with a read belong to its part 10, which renames `range_settings` to `read_settings` and gives `visible_entries` a `side` with no default. Part 6 here uses each as it finds it.
- `lexical.py` is part 4's, but for the `side` argument that its part 10 passes, and for `chunk_ids_for`, which parts 6 and 7 here change too.
- `dialects.py` is edited by its part 3 for failures, by its part 10 for that rename, and by part 5 here for the vector fields.
- The lease and the transactions of a pass belong to its part 5. It also takes the split of text out of SQLite's writer, in `chunk_dirty` and `_chunk_pass`. Part 9 here owns only how a body is read and decoded there, and part 3 owns the embed step.
- Its part 9 pins the statement counts of `grep`, `glob` and `search` as they are on the day it lands. A part here that lands later and changes a count changes the formula in the same pull request.
- A part here that finds it must change a stored format takes the next free format number. None is known to need one.
- Parts 4, 6, 8 and 10 here each raise the native seam's protocol number, `PROTOCOL_VERSION`, which is 28 at `0b0dbfda`. Each takes the next free number when it lands.

## What each part owns

A module named in two rows is edited by both, and the row says which piece each edits.

| Part | Owns |
|---|---|
| 2 | the methods on `src/vfs/base.py` and the sync face; `MANAGEMENT_METHODS` in `src/vfs/ops.py`; `src/vfs/cli.py`, which calls the new method; the comparison of the search half of the options hash (`indexing.py:176`, and its record in `search.py`); the one function that takes out of a pass's records what the caller may not read; `src/vfs/index_passes.py` (new), which holds it; the overrides of `with_mount` and `without_mount` in `results/maintenance.py`; `live_generations`, moved from `grep.py` to `indexing.py`; `words_apart` in `core.py`, `engine.py` and `backend.py`; the record lines of `segments.py`, `edges.py`, `retention.py`, `replays.py`, `embed.py` and `maintenance.py`, and the count of tokens in `embed_page`; `DEVELOPER_VERBS` in `shell/unavailable.py` |
| 3 | `src/vfs/embedding/`; `embed.py`, but for the choice of tier at its end, `_embed_step` in `maintenance.py`, and the check of `embedder` in `DatabaseStorage.__init__`; the join of the legs in `src/vfs/manual_search.py` and the size of its embedding batches after a timeout; the `embed-local` extra; which rows a provider that cannot rank by meaning may add to the fusion; `documentation/how-to/` for the embedder and for reading a search answer; the potion tests |
| 4 | `crates/vfs-core/src/lexical.rs`; `src/vfs/models/lexical.py` and its oracle; `lexical.py` in the database backend; the staleness trait in `protocol.py` and `drivers.py` |
| 5 | `_vector_leg` in `search.py`; the choice of tier and prelude where `embed.py` builds the `VectorLeg` (`embed.py:699`); the vector fields of `dialects.py`; the `ANALYZE` that ends a rebuild on Postgres; `tests/ranking/`, where part 3 records `top10_hybrid.json` and the two hash baselines again when it lands and changes the potion cases of `test_harness.py` and `test_embedders.py`, and part 5, which lands after it, measures the numbers again |
| 6 | `pathterms.py`; `scope.py`; `pattern_arm`, `scope_fan` and `AdmittedScope` in `reads.py`; the value that hands a scope over, and the ceiling of `grep`; `chunk_ids_for` in `lexical.py` and nothing else there, where whichever of parts 4 and 6 lands second takes the other's text; the argument `after` of the kernel's `candidate_ids` in `crates/vfs-core/src/postings.rs` and `python.rs` |
| 7 | the choice of rung, the ceiling of `search`, the depth and the scope record in `search.py`; `chunk_ids_for` in `lexical.py`; the method `readable_ids` of `ScopeBounds` in `pathterms.py` |
| 8 | the gate and the compile in `src/vfs/pattern_matching/grep.py`; the matcher's constructor in `crates/vfs-core`; the segment check in `src/vfs/pattern_matching/glob.py`; `src/vfs/shell/patterns.py`; `compile_offloaded` in `src/vfs/offload.py`, the compile call and the refusal words in `src/vfs/storage/backends/database/grep.py` and `src/vfs/mcp_servers/fanout.py`, and the bound on the walk in `crates/vfs-core/src/gram_plan.rs` |
| 9 | `hit_lines` in `src/vfs/pattern_matching/grep.py`; the records of the backend's `grep.py`; how `indexing.py` reads and decodes a body, and what clears the stamp of one it could not |
| 10 | the signature of `grep` on both faces, the protocol and the wire; the paging of the backend's `grep.py`; `src/vfs/shell/served.py`; `crates/vfs-shell/src/programs/grep.rs`; the use of `cursor.py`; the grep of a connected server's view in `src/vfs/mcp_servers/fanout.py`; `entries_for_scan` and `_signed_rows` in `scope.py`, after part 6; `src/vfs/shell/invocation.py`, `host_components.py` and `host.py`; `crates/vfs-shell/src/machine/regex/parse.rs`, `machine/mod.rs` and `machine/exec/command.rs`; the wire of `crates/vfs-shell-wasm` and `crates/vfs-core/src/shell_binding.rs`; `mcp/verb_tool.py`, `mcp/reply.py` and `results/render.py` |

## The seam between parts 6 and 7

- Decided 2026-12-25: part 6 hands a scope over as one value, built once a call, with three members.
  - `predicates` are the terms that a statement carries: the folder ranges, the listed paths in chunks, the prefix ranges, and the segment terms of a glob such as `**/src/**`.
  - `count(ceiling)` counts the entries the scope admits and stops at `ceiling + 1`, by a limit inside the statement.
  - `ids(ceiling)` answers their entry ids in order, or `None` where there are more than `ceiling`. No caller can ask for ids without a ceiling.
- Decided 2026-12-25: `count` and `ids` count what the ranges, the keys and the segment terms admit, and never what a leaf fact such as an extension narrows it to. Counted after the leaf, a folder of millions that holds one `.rst` file would be read whole before the limit was met. Counted before it, a range or a key visits no more than about `ceiling + 1` rows. An intersection of segment terms is driven by its rarest term, as today, and may visit all of that term's postings, which part 6 states. The set is an over-approximation, as the allow-list is.
- Decided 2026-12-25: a scope with no range, key or segment term, such as `**/*.md`, has no bound. It is not counted, both calls answer `None`, and it takes the wide rung.
- Folders and segment terms are counted by structure and not by rights, and a listed file is counted only where the caller may read it, so no answer and no record carries the count.
- Decided 2026-12-25: part 7 adds a fourth member, `readable_ids(ceiling, view)`, which counts only the entries the caller may read, under the same bound, and is used by `search` alone. What `count` and `ids` count does not change with it.
- `glob`, the scan of pending rows and the wide rung of `search` use `predicates`. The index side of `grep` uses `ids` under a ceiling that part 6 declares, and `predicates` past it.
- Part 7 owns the ceiling of `search`. The starting figure is the greater of 10,000 entries, which is one supported batch, and one hundredth of the live index. The share is taken from the chunk count that `lex_stats.n_docs` keeps (READ, `lexical.py:155`), so it needs no count of the store. Part 7 rules how chunks are turned into entries, measures the figure, and may lower the share and not the 10,000. Part 7 lowered it to one thousandth of the entries, counted as one ten-thousandth of the chunks, because the wide rung is cheaper at one hundredth.
- Part 7 states the ids held and the statements sent at that ceiling for 100,000,000 chunks, for a caller with one clause and with many. Until part 7 lands, `search` passes today's 5,000.

## What each part rules that its source left

Each ruling below is the starting side, and the part checks it against the tree.

**Part 2.**
- Decided 2026-12-25: `rebuild(path="/", *, authority=None)` and `refresh(path="/", *, authority=None)` take one mount point and return that mount's `Maintenance`, because `Maintenance` refuses to be merged (READ, `src/vfs/results/maintenance.py:117`) and `install_extensions` is the precedent (READ, `src/vfs/base.py:1008`). No argument builds every mount.
- Decided 2026-12-25: the caller needs `read_write` at the mount point, as for `install_extensions`, because a pass costs the whole mount.
- Decided 2026-12-25: a storage that keeps no index is refused as unsupported and does not answer success, because a success would read as "built".
- Decided 2026-12-25: `search` over an index whose lexical options differ answers and adds one warning that says to run `rebuild`. A change of chunk generation alone adds nothing, because the ruling in force keeps `search` ranking through it and no result is lost by it. The stored hash joins the two, so the part says how they are told apart.
- Decided 2026-12-25: a face judges every path in a pass's records by the caller's rights before it answers. `read_write` at a mount point is not `read` beneath it: a caller refused a file under a hidden folder passed the same check for `install_extensions` (EXECUTED, [output](probes/part-2/part_2_who_may_run_a_mounts_pass_output.md)), and the embed step names the files a provider refused (READ, `src/vfs/storage/backends/database/maintenance.py:921`). A path the caller may not read is left out of the error's path, its words and its data. A provider's or a driver's own words may quote a body, so on a face they reach the system actor alone, whichever paths the record names. The count stays the mount's, and nothing says that a path was left out. The storage's own methods, which only a host holds, answer every path. Part 9's warning goes through the same filter. A test holds a damaged file and a refused chunk beneath a hidden folder, and whichever of parts 2, 3 and 9 lands last holds it for the other's record.
- The two names are methods of the host. They are not MCP tools or shell words.

**Part 3.**
- Decided 2026-12-25: the default local model is `minishlab/potion-base-8M` through model2vec, as the code has it (READ, `src/vfs/embedding/model2vec.py:25`), and the earlier decision for fastembed is amended. Fastembed is documented as a LangChain route. No storage but the in-memory one gains an embedder by default, because a default would download a model unasked.
- Decided 2026-12-25: a provider declares whether its vectors carry meaning. Where they do not, the vector leg may reorder only the files that the lexical leg found. The hash embedder is a hash of the lexical index's own words, so a file that only it finds shares no word with the query and is a collision. A cosine floor was the other shape. It was not taken because no floor separates a collision from a weak match at 64 dimensions. The same rule holds where `src/vfs/manual_search.py` joins the two legs of a connected server's manuals and of the tools, by the same declaration of the provider.
- Decided 2026-12-25: a batch that times out is halved and sent again, down to one text, and the local batch default falls to 256, as E2 states. The size of a request rises again within the pass once requests of the smaller size are answered, so one passing timeout does not hold a healthy provider at one text a request.
- Decided 2026-12-25: `langchain:<dotted factory>` completes the schemes, because E3 names it and a server started from one command has no other way to pass an object.
- The potion tests run where the model is cached and are deselected with a printed reason where it is not. The two potion specs are one landing.
- E6's page for parameters and records exists in the reference tree, so this part adds the how-to page and fills what the reference lacks.

**Part 4.**
- The second round counts every other overflowing term of the same segment as still to come; counting the slots of other segments too would name every later block once a few refreshes are live. The grouping of blocks lands in the same change, since both edit one kernel.
- Decided 2026-12-25: statistics stay those of the visible set, and E5's leak test asserts that each word's count and each visible score are identical whether the hidden half of a corpus exists or not, on both engines.
- Decided 2026-12-25: the staleness trait names both legs. New words are found at once and new vectors at the next pass, so one word for both is wrong. The part chooses a value or a second key, with the protocol's drift test.
- Decided 2026-12-25: round two of the word leg reads the call's wall before each statement, and every scoring runs on the offload pool. `chunk_ranking` takes `executor` and `deadline` and answers `(ranking, completed)`, and part 7 calls it in that shape.

**Part 5.**
- Decided 2026-12-25: vfs decides whether the vector leg reads exactly or through the index, from a chunk count it already keeps, and the planner never decides. Below a declared count the read is exact, which is also what SQLite answers. Above it the read always walks the index at a declared `ef_search`. The source recommended the index at every size. That is not taken because a small Postgres store would then rank differently from the same SQLite store.
- The two numbers are measured from 1,540 chunks, which is what the golden corpus now holds, to 100,000. An answer that walked the index says so in the record that already names the leg's tier.
- Decided 2026-12-25: the row cap and the memory of an index walk are declared beside `ef_search` and set with it for the one query. Both are needed, since raising the row cap alone only moved the stop to the memory. The candidates grow with the window. The row cap is 100,000 rows and the memory 51 MB for every window, and a partial caller's window is narrowed to one that this cap fills with a room of four.
- Decided 2026-12-25: a walk that answers fewer rows than its window is reported by `_vector_leg` as cut, whatever the size of the store. The engine does not say why it stopped, and it stopped after 394 rows in one run, so a short walk is never read as the end of the index. Below the declared count nothing walks, so no small store carries the record. This holds for a whole caller. A partial caller's walk that answers fewer rows than its window is read again exactly and is not reported, because its length counts hidden files; its `cut` says only that its window was narrower than the leg wanted.
- Decided 2026-12-25: a partial caller's wide read walks the index with the rights clause above it, in a number of statements that does not grow with the caller's grants. Below a declared readable share it sorts the readable chunks, as today. That side still sends one statement for each group of rights clauses, bounded by the chunks the caller can read, and part 5 states that count in its cost.
- Decided 2026-12-25: a rebuild on Postgres ends by analyzing the tables it wrote. The daily pass is the one place a whole-table statement is allowed. A `refresh` leaves this to the engine's own autovacuum.
- The pins run on the product's own path, and the exact scan stays as the referee beside it. For the hash embedder at 256 numbers and for potion, the fused ranking must not fall more than 0.005 nDCG@10 below the lexical one; the 64-number hash embedder, which only pins an order, is not gated (it falls 0.0108).

**Part 6.**
- Decided 2026-12-25: the range is a predicate in the statements that nominate rows, and never a list of ids with no ceiling, because a folder can hold millions. Roots beneath other roots are removed first.
- Every subtree root takes the range, a top-level one included, so a top-level root no longer empties the allow-list.
- Decided 2026-12-25: a literal prefix is bounded by the prefix and its successor, and the translated `LIKE` stays beside it as the exact filter.
- A literal path no longer counts against the arm cap that voids the allow-list, because all literal paths are resolved by one membership and add no statement. File roots are split from folder roots once and read by `path IN`, in chunks of `membership_budget`. The Postgres plan of a full chunk is read before the shape is fixed.

**Part 7.**
- Decided 2026-12-25: the rung is chosen by the share of the corpus that the scope holds, not by a count of 5,000. A scope of which the caller may read no more entries than the ceiling is scored exactly, and so is a list of files of any length. The ceiling is part 7's, by the seam above.
- Decided 2026-12-25: the rung is chosen by a count of the entries that the caller may read, so nothing in a partial caller's answer, the read that `tier` names included, follows how many hidden files a scope holds. Until part 7 lands the scope is counted without rights, and part 5 keeps the rung out of the vector leg's part of that answer.
- Decided 2026-12-25: on the wide rung the depth goes on growing until the page is full, the index has no more, or half of the call's time is spent: a deeper probe starts only in the first half, so that the one in flight can end before the wall (part 7, decision 6). A call that stops for its time leaves a record, and so does a vector walk that part 5 reports as cut. A cut walk is not deepened, because its caps ended it and not its window. An answer shorter than its limit, with neither record, has read all that the scope holds. Today's second and last probe is what returns an empty folder.
- A scope with one matching file answers that file. This is the test that defines the part.

**Part 8.**
- Decided 2026-12-25: the matcher's own parser is the gate, and the verb's line rules are restated over what it parsed, because two parsers can only be kept alike one construct at a time. No Python warning can escape.
- Decided 2026-12-25: the language does not widen in this part. A construct that today's gate refuses and the matcher can read stays refused, by a short list of names checked over the matcher's own parse. The refusal says that vfs does not serve the construct. Taking a name off the list later is additive. The list starts from the 18 found: `\p` and `\P`, `\x{...}`, `\u{...}`, `\A` and `\z`, a repetition of a repetition, `a++` included, `(?<name>...)`, the flags `(?U)` and `(?R)`, turning `u` off, a flag set after the start of the pattern, and `--` inside a class. The part completes it with a differential run of the two parsers, which added `\U{...}`, a quantifier on an anchor or a word boundary, a group name holding `.`, `[` or `]`, a flag turned off with no group such as `(?-i)`, and a newline the parse drops such as `\n{0}`. `(?x)` and `[[:alpha:]]` are read by both today and stay valid. Three spellings served today lose service: `--` after the first member of a class, such as `[a-f--c]` or `[+--]`; a quantifier on an anchor, such as `\<*` or `^{2, 3}`; and `a{2, 3}{2}`. `(?i)foo` with `word_regexp` becomes served.
- A pattern the gate admits today and the matcher refuses, such as `a{,2}` or `(?#...)`, is refused today and stays refused. Part 10 takes `{,n}`.
- Decided 2026-12-25: refusals are vfs's own words for the constructs it names, among them "groups nest too deeply" and "a number in the pattern is too large". The matcher's text follows for the rest.
- Decided 2026-12-25: a pattern that is not brief compiles on the offload pool, and a brief one stays on the loop. Brief is a declared length with the cheap signs of cost that part 8 names, since length alone does not say what a pattern costs, and the wait for a worker counts against the call's wall. The gram plan stops past a declared amount of work and keeps the part it has read, which is sound. A variant left with no gram gives no plan, and the call is then scanned or refused by the rules in force.
- Decided 2026-12-25: a glob holding a `..` segment is refused as `invalid` in all four glob channels, in the words a path gets, because a path with `..` is not a stored path and the glob can match nothing.

**Part 9.**
- Decided 2026-12-25: `grep` serves a hit line of a damaged body with U+FFFD for each bad sequence and adds one warning a file, not retryable, in the words `read` uses.
- Decided 2026-12-25: a pass over such a body stamps the file as not indexable, warns once with a count and the first paths, and goes on. The other side, indexing the replaced text, was not taken: it stores words that the file does not hold. The stamp is cleared by a write to the text and by a new chunk generation, as every other stamp is, and a rebuild with neither does not try the body again. A damaged rendering is the exception: where the file's bytes are stored, the pass puts it back to pending and the next pass makes it again, because writing the same bytes again changes nothing.
- `grep` calls the function that `search` calls to count the files waiting for a rendering, so the two verbs share one wording, and their numbers are equal over what both read; `grep` also counts what waits beneath `/tmp`, which `search` never reads.

**Part 10.**
- Decided 2026-12-25: `grep` gains `after` and `limit` in the shape `glob` has. `limit` is `None` by default, so a call that passes neither answers as today. Pages follow path order. `max_count` keeps its meaning, a bound per file.
- Decided 2026-12-25: a served `grep -r` and `find` print in path order, and each asks for the next page only when its reader has taken the last. The bounds on a served scan stay.
- The GNU forms left are `{,n}`, `--include` and `--exclude` over a named file, and the file name before a line under `-r` with one file. On `dev` the first two are refused and the third prints a name that GNU grep 3.11 does not (EXECUTED). `-q` answers status 0 on both, whichever file is missing. When the match comes first, GNU grep stops there and is silent, and `dev` still names the missing file (EXECUTED).
- A served `grep -rL` with `--include` or `--exclude` lists files the filter leaves out (EXECUTED, [output](probes/part-10/the_four_gnu_forms_today_output.md)). Part 10 mends it.

## Cost at the reference deployment

Multipliers are those of AGENTS.md: 150,000 verb calls a day, 10,000,000 files and about 100,000,000 chunks. `search` is under a tenth of calls, so 15,000 a day is used. Glob and grep are a share of the rest, and 50,000 a day is used for the two together, which is an assumption.

| Part | What it changes | Today | After | Rides on |
|---|---|---|---|---|
| 2 | the question of rights over the paths of a pass's records | | one more read session a pass, 3 statements on SQLite and 2 on Postgres, and none for the system actor or where no record names a path; about 100 a day at one pass each 15 minutes | per pass |
| 3 | a timed-out batch of 256 | the step ends | at most 8 halvings (2^8 = 256), then one text, with one fixed short text sent after each halving; a provider that fails that text ends the step after two waits | per pass |
| 4 | later blocks fetched | 21,149 over 269 queries, 79 a query | 24,897, or 93 a query: 14 × 15,000 = 210,000 more block rows a day, by key. That is a replay over 8,000 files; a query made only of common words reads every later block of its words, up to about 3.2 times what the shipped rule reads in part 4's probes | per search |
| 4 | blocks visited by the scorer | terms × blocks | blocks | per search |
| 5 | chunks sorted for a caller who reads half the store | 50,000,000 a search | an index walk, bounded by `ef_search` and the iterative scan | per search |
| 5 | rows an index walk visits | at most 20,000, or what 4 MB holds, 38,146 in the probe | the window over the share, 10,000 rows for ten results at one hundredth, at most 100,000 a probe; a partial caller's short walk is followed by an exact read of the readable chunks in the scope | per search |
| 5 | `ANALYZE` after a rebuild | none | once a day; it samples 30,000 rows a table at the default target, and lets reads and writes run | per corpus |
| 6 | statements for 16,000 listed files | about 80 arms-of-200 statements | 1 membership chunk of up to 32,668 paths, on each table read | per call |
| 6 | the count of a scope | | no statement for listed paths beyond the key read, which is 1 for each chunk of 32,668, and 1 for each 200 folders, stopped at the ceiling | per search |
| 6 | a grep of a scope past 100,000 entries | the scope's ids, with no ceiling | pages of 100,000 candidates, 4 to 7 statements each and up to 13 for a partial caller with many grants, ended by 25,000 readable files, the last candidate or half of the call's wall | per grep, at worst |
| 6 | rows visited by a glob with a literal prefix on Postgres | up to 10,000,000 × 50,000 calls = 5 × 10^11 a day | the rows of the range | per call |
| 7 | a list of 6,000 files (0.06% of the store) | the store's top 4,000 chunks scored, 2 or 3 of them in the list by chance | about 60,000 chunk ids, 1 membership statement of 6,000 entry ids on each leg | per search |
| 7 | a scope at the ceiling, 10,000 entries or one thousandth of the store | the wide rung, as above | about 100,000 chunk ids and 1 membership statement of entry ids on each leg, whatever the caller's clauses; the exact vector read touches about 460,000 pages | per search, at worst |
| 8 | a pattern past the length | the loop held while it compiles | one hop to a worker, for long patterns only | per call |
| 9 | the warning | | no more statements; one more column on a fetch already made | per grep |
| 10 | matches held by a served `grep -r` | all of them | one page | per call |

Three rows need a word. The 79 and 93 blocks of part 4 are at the corpus that study replayed, and the rate at 100,000,000 chunks was not measured. Three words in one chunk of ten each are about 234,000 blocks and 135 MB a search at the reference scale, and the scorer's map over them is about 570 MB (INFERRED); the wall bounds the time of the fetch and not the memory, and scoring by ranges of chunk ids is the known direction and is in no part. The cost of part 7's wide rung is a depth multiplied by four each time, so a scope holding one chunk in a hundred at random fills 1,000 at a depth of about 100,000. A scope that ranks badly throughout is the worst case, and the call's wall ends it. That is why the exact rung is chosen by share, and part 7 lowered the share because its arithmetic says that the wide rung is cheaper at one hundredth.

No part takes a table lock, and no read is made to wait on a writer.

## Earlier decisions this work reverses

- **The default local embedder is model2vec, not fastembed** (part 3). The code already is. The roadmap's E1 recommends the amendment and names the record it amends.
- **`search` compares nothing about how its index was built** (part 2), choice 4 of [the grep pattern spec](../2026-11-21-grep-reads-a-pattern-as-its-matcher-does/spec.md). It is reversed only as far as a warning.
- **The scope budget of 5,000 entries and its single deeper probe** (part 7), both recorded in the module docstring of `search.py`.
- **The gate reads a pattern with Python's parser** (part 8), and the patterns it refuses today stay refused, now by name, but for a nested class that the two parsers close at different places, which is read as the matcher reads it, and a pattern refused today only because of the text `word_regexp` wraps around it.
- **The planner chooses between the exact read and the index** (part 5).

## What is left out, and where it goes

- **A partial caller's word search still costs what that caller can read.** `_visible_corpus` reads the caller's whole visible set on every search. At half of 10,000,000 files that is five million rows a search, which breaks the rule of this plan. The known cure is the path-ordered numbering of pull request 140, cut again from `dev`. It changes the stored schema, and its statistics fall under a ruling that its own evaluation contradicts. It waits for the first choice below. If it is taken into 0.1.0 it is a work directory of its own, built after parts 4 and 7.
- **Vectors and a settling call at write**, the rest of [a written file is searchable when its write returns](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md): after 0.1.0. Its first landing gave new words at once.
- **[Several strong chunks outranking one](../2026-12-24-a-file-with-several-strong-chunks-may-outrank-a-file-with-one/spec.md) and [YAML split as plain text](../2026-12-24-yaml-is-split-as-plain-text/spec.md)**: each says that its evidence is not enough to act. Both specs stand.
- **[Touching regions joined into one span](../2026-12-24-touching-regions-of-one-file-are-joined-into-one-span/spec.md)**: it changes what an answer holds and is listed for a ruling below. Its spec stands.
- **[A pass splits text outside SQLite's writer transaction](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md)**: part 5 of the other half takes it, as a slice that reads in one transaction, splits in none and writes in a leased one. No part here changes those transactions.
- **[A whole caller is never served a generic plan](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md)**: it covers every read verb, and part 10 of the other half takes it. Part 6 pins its own statements on the sixth execution of a connection, so a range stays a range there.
- **[A deep text window reads only its own bytes](../2026-12-16-a-deep-text-window-reads-only-its-own-bytes/spec.md)**: it is a cost of `read`, not of a finding verb, and changes how every text is stored. Neither half takes it, so it is after 0.1.0, and its spec stands.
- **[The benchmark and the stack it drove](../2026-12-16-google-drive-scale-performance/results.md)**: its landed changes are on `dev`, and parts 5 and 6 may use its harness.
- **[The row model](../2026-12-23-the-row-model-builds-every-stored-row/spec.md), [SQLAlchemy 2.1](../2026-12-23-vfs-runs-on-sqlalchemy-2-1/spec.md), [the shared argument graph](../2026-12-23-a-shared-argument-graph-is-walked-once/spec.md) and [the vector page tests under coverage](../2026-12-19-the-vector-page-tests-pass-under-coverage-of-one-module/spec.md)**: none changes what a finding verb answers. Each spec stands.
- **[The budget test's close](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md)**: part 5 of the other half takes it.
- **Drafts that only unmerged branches hold.**
  - `origin/claude/pensive-pasteur-uxfqb3` has a partial caller's vector search in a fixed number of statements, and `search` on Postgres before the store is analyzed. Part 5 covers both outcomes and reads them as evidence: of five single-statement shapes tried there, four scanned every chunk. That draft serves part 5 for its `search` alone; its `tree` before the store is analyzed is counted by part 10 of the other half.
  - `origin/a-tool-is-a-file-a-grant-names-and-exec-runs` has a scoped search that sends one statement more at a hidden file than at an absent one. Part 6 rewrites that lookup, runs the case on `dev`, and counts both as equal. The equality is of statements, for `grep`, for `search`, and for a `glob` with no page, no `max_count` and no row ceiling; a `glob` that fills a page sends more at hidden files, as on `dev`. The same branch has a search with no path that is filled by tool manuals, which part 3's rule ends for the hash embedder alone. The rest is choice 11.
  - `origin/perf/arch-3-path-ordered-search` has a fresh Postgres store searched under statistics, whose outcome part 5 covers. Its drafts that concern the numbering wait for choice 1.
- **A new vector width on a store that has one** (roadmap E7) and tuned fusion weights (E8): after 0.1.0, as the roadmap has them.
- **A damaged chunk row** of a file whose body is healthy still fails every `rebuild` that has work to do and every `search` that serves the chunk, on SQLite, and the failure names no file (EXECUTED, [output](probes/part-9/what_the_review_asked_to_be_run_output.md)). No part takes it.

## Choices to confirm

1. **Which statistics a partial caller's search is scored under, and whether path-ordered numbering is in 0.1.0.** The branch of pull request 140 records a ruling of 2026-12-18, confirmed on 2026-12-19, for whole-corpus statistics, on the premise that an exact hidden count is not learned, and to be revisited if a reason is found. The evaluation of 2026-12-25 recovered exact counts. The roadmap's E5 and the published tutorial [control who can access files](../../documentation/tutorials/control-who-can-access-files.md) say the opposite of that ruling. Side taken: statistics of the visible set, and no numbering in this plan. It is what `dev` does, it leaks nothing, and it changes no stored row. The price is the first item left out.
2. **The default local embedder.** Potion through model2vec, or fastembed with MiniLM. Side taken: potion, which is built, needs no ONNX runtime, and can be changed later by a name.
3. **Whether spec 9 is one spec or two.** It is written as two plans in two work directories. Side taken: two, because search and engine concurrency share little code. Joining them again costs nothing.
4. **Whether a hash-embedded store may answer a file that shares no word.** Side taken: no (part 3). The other side keeps the hash as an ordinary vector leg. The rule touches only providers that say their vectors carry no meaning.
5. **Exact below a count or the index at every size, on Postgres** (part 5). Side taken: exact below a declared count. The other side has one path and no change of answer as a store passes the count. Both are settings inside vfs and can be swapped.
6. **`rebuild` and `refresh` name one mount, and need `read_write` there** (part 2). The other sides are a call that builds every mount, and a call for the system actor alone. Side taken: one mount, with the rights of `install_extensions`. A call for every mount can be added.
7. **A damaged body is stamped as not indexable** (part 9). The other side indexes it with replacement characters, so `search` finds its healthy words. Side taken: not indexed, with a warning, since nothing false is stored, and a pass indexes the file once its text is written again. This holds for a text; a damaged rendering is made again by the next pass where the file's bytes are stored.
8. **`grep` gains `after` and `limit`** (part 10). They are two public arguments, before the freeze. The other side pages inside the shell alone. Side taken: public. A shell line is served by the public verb, by a ruling in force, so the shell cannot page unless the verb does. The arguments cannot be withdrawn after the freeze, and their shape is the one `glob` already has.
9. **Whether touching regions are joined into one span in 0.1.0.** It changes an answer, so by the common rule it belongs before the freeze. Side taken: left out. Its own spec has no measured saving under the region total that `dev` has now, and a span has no score of its own. A join in the text renderer alone can be added later without changing a row.
10. **Whether `\p{L}` and other patterns that only the matcher reads become valid** (part 8). Side taken: not yet. They are refused by name. They can be admitted at any later time, and a pattern once admitted cannot be taken back after the freeze.
11. **Whether a tool's manual that shares no word may fill a search with no path, under an embedder whose vectors carry meaning.** The other side hands such a search only manuals that share a word, and keeps both legs for a search rooted at `/bin` or `/mcp`. Side taken: as built, both legs everywhere, since a manual found by meaning is then ranked as a file is. The narrower rule can be added later as a change of ranking and of no name.
12. **A partial caller's walk shares one vector index with hidden files** (part 5). Side taken: it walks, and a short walk is read again exactly. The other side reads every readable chunk for a partial caller, which depends on nothing hidden and costs up to the whole store for one search.

## Not checked

- On Postgres only the caps of an index walk were run, on version 16, over a table made for it with vectors of 8 dimensions. The other facts are read from the code or taken from the sources, which name their versions. The memory a walk holds at 256 or 1,536 dimensions was not seen.
- The 53 patterns are a hand-made list and not a differential run.
- The share of one hundredth and the 10,000 entries are starting figures. Neither was measured.
- Whether a scoped search at a hidden file sends a statement more on `dev` was not run.
- The potion model is not cached on this machine, so no number of the default embedder was seen. Whether E4's gate of 0.005 passes today is not known.
- The wrong top ten of part 4 and the partial caller's plans of part 5 were not run again. The code they describe was read and has not changed.
- Whether `grep` skips a refused file with a stored signature was read and not run.
- The empty folder was run on SQLite with no embedder. With one, the vector leg also gates after scoring, and whether it fills the page was not run.
- Nothing was run at 10,000,000 files. The table is arithmetic.

## One line

What a caller asked about bounds the work and decides the answer: nine parts make the index one call to build, the ranking exact and the same on both engines, a folder or a list as cheap as its own size, and every file or pattern that could not be read a named warning or refusal.
