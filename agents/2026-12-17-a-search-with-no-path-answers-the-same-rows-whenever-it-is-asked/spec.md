# A search with no path answers the same rows whenever it is asked

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `e125868a`, the commit that joins part 15 of [the tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) to its other parts. It is not reviewed, and nothing is built. It records what the whole suite and three probes found once ranked search over tool manuals stood in one tree with the rest, and the choices that are left.

## The outcome wanted

A `search` that names no path answers the same rows for the same query and the same files, on its first call and on every later one, and a tool's manual is in that answer only where it has something to do with the query. Today the answer changes once the manuals' vectors have been made, and from then on every row the files leave free is filled by a manual that shares no word with the query.

## Builds on

- **Ranked search over tool manuals**, built by part 15: a head of the root, `/bin` or `/mcp`, ranks the manuals its caller may read by their words and, where a vector is held, by cosine, and hands the kernel's merge one answer beside the mounts' (`src/vfs/manual_search.py`, `rank_parts`).
- **A manual's vector is made off every call**, built by part 15: the first search that finds a manual with no vector starts one task and does not wait for it (`ManualVectors.want`), so a search ranks a manual by its words until its vector is held.
- **Every search with no path is a merge**, built by part 15's decision 19a: `/bin` holds the 50 shipped words on every file system, so the head always answers.
- **The shipped words**, built by part 19: every word the shell runs is an entry of `/bin` with a manual.
- **A tool is an end of an edge and a seed of a walk**, built by part 16: a tool's path given to `traverse` stands in the answer as a node.

## What the code does today

Run on 2026-12-17 at `e125868a` with the scripts under [probes/](probes/), each from the root of the checkout, on the default file system: one storage in memory, whose embedder is the hash embedder vfs ships.

- **The same line answers different rows on a first and a later call.** With five files written and no index pass run, `search -n 3 policy` answered `/d/a.md` alone on its first call and `/d/a.md`, `/bin/timeout`, `/bin/printenv` on a later one (`probes/first_and_later_search.py`). Nothing was written between the two calls: the task that embeds the manuals had finished.
- **A manual that shares no word with the query fills the answer.** Once the manuals' vectors were held, and with no index pass run over the files, `search("ledger")` over thirteen files of which one holds the word answered that file and nine manuals, each at score 0.0. `search("zzzqqq")`, a word no file and no manual holds, answered ten manuals, the first at score 1.0, where the same search with `globs_not=("/bin/**", "/mcp/**")` answered nothing (`probes/embedded_files.py`).
- **Where the files hold vectors too, the files fill the answer first.** After a rebuild of the storage, `search("ledger")` with no path answered ten files and no manual (`probes/embedded_files.py --rebuild`). A merge places a row that shares no word after every row that does, and among rows that share none it keeps the order the answerers were asked in, mounts before heads. A manual is then in the answer only when the files leave a row free. The file rows of that answer carry the merge's scores: a file found by its vector alone stood at 0.0, where the search rooted at `/docs` gave it 0.19; the order of the files was the same.
- **With no rerank stage a manual stands above the files.** On a file system built with `rerankers=()`, `search("lease", limit=4)` over two mounts whose files hold the word answered `/bin/nl` first and `/bin/seq` last once the vectors were held, where it had answered the four files `/high/h1`, `/high/h2`, `/low/l1` and `/low/l2` (`tests/base/test_search_merge.py::test_no_stages_means_the_mounts_scores_under_the_law`, as it stood at `e125868a`, under the plug-in below). Without a stage the merge orders by each answerer's own score, and a head scales its own scores so that its nearest manual is at 1.0.
- **A line of the shell hands the manuals on.** `{ search -n 3 policy; search -n 3 expiry; } | traverse meet --files-from=-` answered the three files it joins and, before them, `/bin/printenv`, `/bin/search`, `/bin/stat` and `/bin/timeout`, each a seed that stands alone (`probes/first_and_later_search.py`). An unrooted line of this shape is one of the outcomes of [the finding programs' spec](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md); the guide `documentation/how-to/find-things-in-steps.md` roots its searches at `/docs` and is not changed by this.
- **Twelve existing tests held only by the timing.** A plug-in that makes every head wait for its manuals' vectors before it ranks (`probes/eager_manuals.py`) was run over the 69 test files outside `tests/storage/` that search, part 15's own three left out, without the slow and the Postgres tests: 5,962 tests passed and 12 failed, each because manuals stood in an answer that had none on a first call. One of the twelve, the shell line above, also failed the run of the whole suite made on the merged tree, without the plug-in: its line searches twice.

## The problem

Two rules of part 15 meet. A manual's vector is made in the background, so the vector leg of a head is off for a file system's first search and on for a later one. And the vector leg has no floor: it answers the nearest manuals whatever their distance, as a storage's own vector leg answers the nearest files. A storage's files hold vectors only after an index pass the host runs; the manuals hold theirs moments after the first search of every process. So on a file system whose files hold no vectors yet, which is every new one and every one between a write and the next pass for the files written, the manuals' vector leg answers where the files' does not, and it fills each answer with manuals. A caller that searches for a document is handed shell words; a line that pipes a search into another step hands them on; and a test of any search with no path holds or fails by whether the task has finished.

## Decisions

1. **The twelve tests are held to their answer at either timing, and no behaviour is changed.** Decided 2026-12-17: each is scoped to the files, by `globs_not` on both heads or by a path, or is given a file system built with `tool_vectors=False`, by the rule part 15's Scope gives for an existing test that pins a storage's rows. No assertion is dropped. Reason: the tree stays green whatever a machine's speed, and what a search with no path should answer is a ruling this draft does not make.
2. **What a head hands a search from above is left to a ruling.** The choices are below.

## Choices to confirm

1. **Which manuals a head hands a search that reaches it from above.** One side, the one part 15 built (its decisions 15, 17 and 19a, its choices 7 and 8): every manual either leg finds, those that share a word first. The other side: only the manuals that share a word with the query, or whose cosine passes a floor the file system names; a search rooted at `/bin` or `/mcp` keeps both legs whole, since its caller asked for tools. The other side makes the answer of a search with no path the same on a first and a later call wherever no manual shares a word, hands a caller no shell word it did not ask about, and leaves a file system of one storage with no merge where no manual matches, so its file rows keep the storage's own scores. It costs a rule the merge of two mounts does not have, and a tool that matches by meaning alone is found only by a search rooted at a head, or once a floor is set.
2. **Whether the shipped words are ranked from above at all.** One side, built: they are, as every tool is. The other side: a search with no path ranks the tools a host registered and the tools of connected servers, and the 50 shipped words only where the search is rooted at `/bin`. The shell's words are the same on every file system, and their manuals are the ones that fill an answer on each.
3. **Whether a first search waits for the manuals' vectors.** One side, built: it never waits, and ranks by words until they are held (part 15's decision 15). The other side: the shipped manuals' vectors are made when the file system is built, or the first search waits for them under its wall. It removes the difference between a first and a later call and keeps the filling.
4. **What a head's score is where no rerank stage is set.** One side, built: the head's own scaled score, so its nearest manual is at 1.0 beside the mounts' rows. The other side: with no stage, a head's rows are placed after the mounts', or a head that holds no manual sharing a word answers nothing to the merge.

## Tests

- For decision 1: the eight test files that hold the twelve tests pass with `probes/eager_manuals.py` loaded and without it.
- For choice 1's other side, were it ruled in: a search with no path over files of which one holds the query's word answers that file alone, on a first call and on a call made after the manuals' vectors are held, seen failing first; `search -n 3 policy` in a line prints the same rows on both calls; a search rooted at `/bin` still answers a manual that shares no word, by its vector.

## Scope

- In, for decision 1: test files only.
- Out, until ruled: `src/vfs/manual_search.py`, `src/vfs/catalogue.py`, `src/vfs/mcp_servers/fanout.py`, part 15's decisions, and the pages that say a search with no path ranks the tools' manuals.

## Not checked

- A hosted embedder. Every probe ran on the hash embedder, whose nearest manuals for a word they do not hold are arbitrary. A model's nearest manuals would be nearer in meaning and would fill the answer in the same way.
- The Postgres leg of the probes. The filling is decided in the process, by the head, and reads no storage.
- How often a second search of one test meets the finished task on a faster or a slower machine. One run of the whole suite was made on the merged tree, and one test failed it.

## One line

Since part 15, a search with no path is filled with shell manuals that share no word with the query once their vectors exist, so its answer differs between a first and a later call; twelve tests are held steady, and whether a head should hand such manuals to a search from above is left to a ruling.
