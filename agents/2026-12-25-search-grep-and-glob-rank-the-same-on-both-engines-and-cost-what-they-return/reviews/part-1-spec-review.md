# Plan review: search, grep and glob rank the same on both engines and cost what they return

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. For this plan it is the only round held, so each finding carries its text. It read [the plan](../plan.md) whole, as an uncommitted draft over `0b0dbfda` with a SHA-256 that begins `fb109578ef21`. Beside it were read spec 9 of [the plan of record](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), [the folded list](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md) and [the stories](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/stories.md), stories E1 to E8 of [the roadmap](../../../context/standards/roadmap.md), the sources that the findings cite, the plan of [the other half of spec 9](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md), and the tree. Three probes ran. The plan's own probe was run again, and every line of its output came back the same. A walk of pgvector's index under vfs's own prelude, on Postgres 16 with pgvector 0.8.0, found nothing inside a scope whose one row ranked 40,000th (H3). A caller with `read_write` at the root and `none` at `/secret` was refused `/secret/plan.md` and still ran the root mount's `install_extensions` (M1). Every step was reached inside the 45 minutes. EXECUTED marks what ran, READ what was read at `0b0dbfda`, INFERRED what is reasoning.

## Questions put to the review, answered first

1. **Is every source placed in exactly one part, or left out with a reason?** All but one. The 18 finding-verb rows of spec 9 in the folded list, stories E1 to E8, the faults with no spec, and the drafts of 2026-12-22 to 2026-12-24 were each looked up in the plan (READ). The spec on splitting text outside SQLite's writer is sent to the other half, and the other half sends it back, so no plan holds it (H2). Two lines of "What is left out" say the wrong thing about the other half (L4). Drafts on unmerged branches are not mentioned (L5).
2. **Is anything called unbuilt already on `dev`, or anything called built missing?** No. The probe confirms the absent `rebuild`, the raised patterns, the empty folder, the lists and the bodies (EXECUTED). The built claims hold where checked: the case fold, the glob equality and parent lookup, the exact pin on Postgres, and the vector statement (READ).
3. **Is each part one pull request that leaves the tree green?** Yes as cut. Part 3 is the widest, and its pieces are each small. Part 5 is the only one whose size depends on what it measures.
4. **Is any seam between two parts left undecided?** Yes, two that matter. Part 6 says that no list of ids is brought into Python, and part 7 is costed on one (H1). No part says what a walk of the vector index answers when it stops at the index's own cap (H3). Smaller ones are M1, M3, L1, L2 and L3.
5. **Is any choice taken on a side that cannot be reversed?** Yes, choice 10, by the plan's own words (M2). Choice 8 is also hard to take back, but a ruling in force leaves no other side (L6).
6. **Are there more parts than the work needs?** No. No two parts are better joined. One is missing (H2).

The questions asked of every review: a builder would guess at the seams named above; the facts about the tree are true; the contradictions are H1, H2 and M2; the costs are multiplied, and the bounds fail at H1 and H3; a plan carries no tests of its own, and "a scope with one matching file answers that file" is countable and fails today (EXECUTED).

## Decisions, one line each

- Two plans for spec 9: holds, and the other plan takes the same side.
- The cut into nine parts: holds, with one part to add (H2).
- The order: holds. The reason given for 3 and 4 before 5 is sound, since the quality gate reads both legs.
- Part 2, one mount and `read_write`: holds on the precedent of `install_extensions` (READ, `src/vfs/base.py:1008`); what the answer may name is open (M1).
- Part 2, a storage with no index is refused: holds. It departs from the precedent, which answers success, and gives its reason.
- Part 2, a warning for other lexical options: holds. `options_fingerprint()` and `chunk_generation()` are joined in one digest (READ, `indexing.py:176-179`), and the plan says that the part must part them.
- Part 3, potion, halving to one text, the `langchain` scheme: hold, on E1 to E3.
- Part 3, a hash vector reorders and never adds: holds; a second reader of the same provider is not named (L3).
- Part 4, statistics of the visible set: holds. It is what `dev` does and what E5 asks.
- Part 4, the trait names both legs: holds, on E5 criterion 2.
- Part 5, vfs chooses the path: holds. The count is there, since `lex_stats.n_docs` counts chunks (READ, `lexical.py:155-156`). The readable share is there too, since `_visible_corpus` counts the visible chunks before the vector leg runs (READ, `search.py:434-437`).
- Part 5, a walk for a partial caller: holds but for the cap (H3).
- Part 5, `ANALYZE` at the end of a rebuild: holds. It is a per-corpus act.
- Part 6, a range in the statement: contradicts part 7 as written (H1).
- Part 6, literal paths outside the arm cap: holds. They already resolve by one membership (READ, `pathterms.py`, `allow_list_ids`).
- Part 7, the rung by share: holds; its bound must be handed to part 6 (H1).
- Part 7, only the wall leaves a record: does not hold on Postgres (H3).
- Part 8, one parser as the gate: holds. What it newly admits does not (M2).
- Part 8, refusing `..` in a glob: holds, and it can be lifted later.
- Part 9, U+FFFD in a hit line, and a damaged body not indexed: hold.
- Part 10, `after` and `limit`: holds; its reason is incomplete (L6).

## Acceptance criteria, countable as written

A plan holds none. Each row of the parts table states an end that a counted test can show: statements for a list, blocks fetched, rows visited, one page held. "The quality pins run on the product's own path" names a number, 0.005 nDCG@10. The potion model is not on this machine, which the plan says.

## The diagram and the scope

- The template asks for no diagram. The order is drawn as a list, and it agrees with its prose.
- The scope is the finding verbs, the index call and the embedder. The other half's list of what it owns meets this one at files that neither names (M3).

## Scale and the production posture

- Per search: the exact rung grows with the scope. At one hundredth of 100,000,000 chunks it is 1,000,000 ids, or 31 membership chunks on each leg, and the vector leg multiplies that by the caller's clauses (READ, `search.py`, `_vector_leg`). Part 7 must state that figure (H1).
- Per search: the wide rung's depth grows by four each time, so all its rounds together cost about a third more than the last. The wall ends it.
- Per call: part 6's membership is chunked at 32,668 paths, and its ranges are predicates. Bounded on both engines.
- Per pass: the halving is bounded by log2 of the batch. The arithmetic of the table was done again and holds.
- Per lock: none is added. One that breaks the rule of a commit, SQLite's writer held through a split, is left with no owner (H2).

## Constitution and AGENTS.md checks

- Primitives: Namespace, Entry, Candidate and Mount are used. No sixth is added.
- Both engines are named in each part that sends a statement. No numeric library, no table lock, no designed ceiling on the corpus.
- The two public names and the two arguments follow names that exist.

## Premortem

1. Parts 6 and 7 are written side by side, one with predicates and one with ids, and part 7 cannot be built on what part 6 lands: H1.
2. On Postgres a search of a large folder answers nothing, with no record, because the index walk stopped early: H3.
3. A 10,000-file load on SQLite is refused behind a pass, and each plan says that the other fixes it: H2.

## Findings, most severe first

1. **H1. Part 6 promises no list of ids, and part 7 is built on one** ([what each part rules](../plan.md#what-each-part-rules-that-its-source-left)). Part 6 decides that the range is "a predicate ... not a list of ids brought into Python". The order section says that part 7 "ranks the ids of a scope, and part 6 is what finds those ids", and the cost table counts "about 60,000 chunk ids". Both readings are needed: the lexical scorer takes chunk ids as its candidates, and the wide rung takes predicates (READ, `search.py:449-456`, `:645-661`). Nothing says how the rung learns a scope's size without reading it all. Consequence if built: two parts that do not fit, or a scope of millions counted or listed on each search. Fix text, a new section after "What each part owns", headed "The seam between parts 6 and 7":
   - "Decided 2026-12-25: part 6 hands a scope over as one value, built once a call, with three members. `predicates` are the terms that a statement carries: the folder ranges, the listed paths in chunks, and the prefix ranges. `count(ceiling)` counts the entries the scope admits and stops at `ceiling + 1`, by a limit inside the statement. `ids(ceiling)` answers their entry ids in order, or `None` where there are more than `ceiling`. No caller can ask for ids without a ceiling."
   - "`glob`, the scan of pending rows and the wide rung of `search` use `predicates`. The index side of `grep` uses `ids` under a ceiling that part 6 declares, and `predicates` past it."
   - "Part 7 owns the ceiling of `search`. It is a declared share of the live index, turned into a count of entries from the chunk count that `lex_stats.n_docs` keeps, so it needs no count of the store. Part 7 states the ids held and the statements sent at that ceiling for 100,000,000 chunks, for a caller with one clause and with many. Until part 7 lands, `search` passes today's 5,000."
   - In part 6's first ruling, "not a list of ids brought into Python, because a folder can hold millions" becomes "and never a list of ids with no ceiling, because a folder can hold millions".

2. **H2. The pass that splits text inside SQLite's writer transaction is in neither half** ([What is left out](../plan.md#what-is-left-out-and-where-it-goes)). This plan sends [its spec](../../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md) to "the other half of spec 9". The other half's own table sends it here, because this half "owns `chunk_dirty` and the build", and says that it belongs in 0.1.0 (READ). Consequence if built: a write waits for a whole run of slices, 5.1 s for ten slices of half a second and `conflict` at eleven seconds a slice, by the spec's own runs. That breaks the rule that a lock others need is held for a commit. It belongs here: parts 3 and 9 already hold `embed.py` and the reading of a body in `indexing.py`, and the code is still one transaction (READ, `indexing.py`, `chunk_dirty`). It is a landing of its own, with six races to answer, so it does not fit inside part 9. Fix text:
   - The line leaves "What is left out". "Nine parts, numbered 2 to 10" becomes "ten parts, numbered 2 to 11" in the first paragraph, and "nine parts" becomes "ten parts" in the last line.
   - A row in the parts table: `| 11 | [part-11-a-pass-splits-text-while-it-holds-no-writer.md](part-11-a-pass-splits-text-while-it-holds-no-writer.md) | on SQLite a write never waits while a pass splits text | the split outside the writer transaction | core |`.
   - A line in the order: "11 the split outside the writer waits on 9", with the reason "both rewrite `chunk_dirty`, and part 9 fixes how a body is read there".
   - A row under "What each part owns": "| 11 | the transactions of a chunk slice: `chunk_dirty` in `indexing.py` and `_chunk_pass` in `maintenance.py`. The lease functions stay with the other half's part 5 |". The sentence "The other half of spec 9 owns the lease and the transactions of a pass, and no part here changes them" becomes "The other half of spec 9 owns the lease of a pass, and part 11 owns the transactions of a chunk slice".
   - A ruling: "**Part 11.** Decided 2026-12-25: a slice reads in one transaction, splits in none, and writes in a leased one, in one form on both engines. Chunk rows and links are written only for the entries whose flip landed. Each race that the source lists has a case. The build of an epoch keeps its transactions, and its own long holds are listed under Not checked."
   - A row in the cost table: "| 11 | transactions of a chunk slice | 1, held through the split | 2, neither held through it: about 4,100 more a day, and 40,000 for a corpus split again | per slice |".

3. **H3. On Postgres an index walk that stopped at its cap would be taken for one that found nothing** (parts 5 and 7). Part 7 says that the depth grows until "the index has no more", and that "only the wall leaves a record". pgvector's iterative scan also ends at `hnsw.max_scan_tuples`, 20,000 by default, and vfs sets no other value (READ, `dialects.py:470`, `distance.py:63`). EXECUTED: over 40,000 rows, with one row inside the filter that ranks last, the walk removed 20,016 rows and answered none. With the cap at 200,000 it answered the row. A deeper window does not help, because the cap ends the walk and not the window. Consequence if built: at 100,000,000 chunks, a large folder or a partial caller above part 5's share gets an empty or short vector leg, and the answer says that nothing inside matched. That is the fault part 7 exists to end. Fix text:
   - Under part 5: "Decided 2026-12-25: the scan cap of the index is declared beside `ef_search` and set with the query. A walk that answers fewer rows than its window, over a store with more chunks than the cap, is reported by `_vector_leg` as cut. The engine does not say why it stopped, so a short walk is never read as the end of the index."
   - Under part 7, "Only the wall leaves a record" becomes "The wall leaves a record, and so does a vector walk that part 5 reports as cut. A cut walk is not deepened. An answer with neither record has read all that the scope holds."
   - In the parts table, part 7's end becomes "a scope of any size answers its own best files, and an empty answer with no record means that nothing inside matched".

4. **M1. A pass run from a face can name a file its caller may not see** (parts 2 and 9). Part 2 lets any caller with `read_write` at the mount point run a pass. Part 9 has the pass name "the first paths" of damaged bodies, and the embed step already names the path of a refused chunk in its error (READ, `maintenance.py:927-947`). `read_write` at a mount point does not mean `read` beneath it (EXECUTED: `/secret` was hidden from a caller who passed the mount check). No part owns the difference, and the plan's outcome promises that a caller learns only of what it may read. Closes with this text under part 2: "Decided 2026-12-25: a face judges every path in a pass's records by the caller's rights before it answers. A path the caller may not read is left out of the error and its data, and the count stays the mount's, with no word of what was left out. The storage's own methods, which only a host holds, answer every path. Part 9's warning goes through the same filter, and a test holds a damaged file and a refused chunk beneath a hidden folder."

5. **M2. Choice 10 is taken on the side that cannot be reversed** (part 8, [Choices to confirm](../plan.md#choices-to-confirm)). The plan says it: "a pattern once admitted cannot be taken back after the freeze". The rule for an unsettled choice is the additive side. One parser as the gate does not need the wider language. Closes with these texts:
   - Under part 8, "`\p{L}` becomes a valid pattern." becomes "Decided 2026-12-25: the language does not widen in this part. A construct that today's gate refuses and the matcher can read stays refused, by a short list of names checked over the matcher's own parse: `\p` and `\P`, `\x{...}`, `\u{...}`, `(?x)`, and a repetition of a repetition. The part completes the list with a differential run of the two parsers. The refusal says that vfs does not serve the construct. Taking a name off the list later is additive."
   - Choice 10 becomes "**Whether `\p{L}` and other patterns that only the matcher reads become valid** (part 8). Side taken: not yet. They are refused by name. They can be admitted at any later time, and a pattern once admitted cannot be taken back after the freeze."
   - Under "Earlier decisions this work reverses", "so a few patterns refused today are admitted" becomes "and the patterns it refuses today stay refused, now by name".

6. **M3. The files shared with the other half have no order** ([The order](../plan.md#the-order-and-what-waits-on-what)). Only the lease and spec 10's list are named. The other half's parts 6 and 7 rewrite `listing.py`, `cursor.py` and the routes of `glob` in `base.py`. Part 10 here must open a cursor for `grep` through the same `Cursor` and `MountListing` (READ, `base.py:3268-3295`), and its row does not list them. The other half's part 10 gives `visible_entries` a side with no default, renames `range_settings`, and edits the callers in `lexical.py`, which parts 4 and 6 also touch. Closes with this text in place of the paragraph that begins "Across the ten specs": "Across the ten specs: part 2 adds two names that spec 10 must list. Four files are shared with the other half of spec 9. `cursor.py` and `listing.py` belong to its parts 6 and 7; part 10 here builds after its part 6, opens a `Cursor` for `grep` as `glob` does, changes neither class's rules, and gives `grep`'s calls the same time limit once its part 7 lands. `ranges.py` belongs to its part 10; part 6 here uses `range_settings` and `visible_entries` as it finds them. `lexical.py` is part 4's, but for the `side` argument that its part 10 passes. `dialects.py` is edited by its part 3 for failures and by part 5 here for the vector fields. Where no order is given, the second to land merges the first." Part 10's row under "What each part owns" gains "; the use of `cursor.py` and the grep of a connected server's view in `src/vfs/mcp_servers/fanout.py`".

7. **L1. The vector tier is chosen in a file that part 5 does not hold** ([What each part owns](../plan.md#what-each-part-owns)). `native_ann` or `native_exact`, and the `SET LOCAL` that goes with it, are picked where the query is embedded (READ, `embed.py:699-704`), and `embed.py` is given to part 3 alone. Fix text: part 3's "`embed.py`" becomes "`embed.py`, but for the choice of tier at its end", and part 5's row gains "the choice of tier and prelude where `embed.py` builds the `VectorLeg`".

8. **L2. More than two parts edit `search.py`** ([The order](../plan.md#the-order-and-what-waits-on-what)). The plan names parts 3 and 4. Its own table gives part 2 a record there, and part 6 must change where `allow_list_ids` is called. Fix text: "Parts 4 and 6 touch different modules, but parts 3 and 4 both touch `search.py`, so the second of the two to land merges the first." becomes "Parts 2, 3, 4 and 6 each edit a different piece of `search.py`: a record, the fusion, the call of the lexical scorer, and the call that resolves the scope. The later to land merges the earlier."

9. **L3. A tool's manual can still appear by a hash collision** (part 3). A connected server's manuals are ranked in `src/vfs/manual_search.py`, by the root storage's embedder where the host names none (READ, `base.py:7051-7062`), and its vector leg adds manuals that share no word (READ, `manual_search.py:598-605`). Fix text, at the end of part 3's second ruling: "The same rule holds where `src/vfs/manual_search.py` joins the two legs of a connected server's manuals, by the same declaration of the provider." Part 3's row under "What each part owns" gains "the join of the legs in `src/vfs/manual_search.py`".

10. **L4. Two lines of "What is left out" misstate the other half** ([What is left out](../plan.md#what-is-left-out-and-where-it-goes)). Its part 5 takes the close test, and nothing of it takes the deep text window (READ). Fix text: "the budget test's close" leaves the list of specs that stand, and a line is added: `**[The budget test's close](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md)**: part 5 of the other half takes it.` The last sentence on the deep text window becomes "Neither half takes it, so it is after 0.1.0, and its spec stands."

11. **L5. Drafts on unmerged branches are not mentioned.** Fix text, a line under "What is left out": "**Drafts that only unmerged branches hold.** `origin/claude/pensive-pasteur-uxfqb3` has a partial caller's vector search in a fixed number of statements, and `search` on Postgres before the store is analyzed. Part 5 covers both outcomes and reads them as evidence: of five single-statement shapes tried there, four scanned every chunk. `origin/a-tool-is-a-file-a-grant-names-and-exec-runs` has a scoped search that sends one statement more at a hidden file than at an absent one. Part 6 rewrites that lookup, runs the case on `dev`, and counts both as equal. It also has a search with no path that is filled by tool manuals, which part 3's rule ends for the hash embedder alone. The drafts on `origin/perf/arch-3-path-ordered-search` that concern its numbering wait for choice 1."

12. **L6. Choice 8 gives a reason that does not answer its cost** ([Choices to confirm](../plan.md#choices-to-confirm)). A public argument cannot be withdrawn after the freeze, and the other side, paging inside the shell alone, is not open. Fix text, in place of "Side taken: public, because `glob` has them and a tool caller needs them as much as a shell line does.": "Side taken: public. A shell line is served by the public verb, by a ruling in force, so the shell cannot page unless the verb does. The arguments cannot be withdrawn after the freeze, and their shape is the one `glob` already has."

## Checked and found clean

- EXECUTED: every fact that the plan marks as run came back the same.
- READ: the cited lines of `lexical.rs`, `provider.py`, `embed.py`, `cli.py`, `memory.py`, `model2vec.py`, `maintenance.py`, `base.py`, `test_search.py` and `pins.py` say what the plan says. No `ef_search` is set anywhere in `src/vfs`.
- The arithmetic of the cost table: 79 and 93 blocks a query, 210,000 rows a day, 80 statements for 16,000 files, 2 chunks for 60,000 ids, 8 halvings of 256.
- The treatment of pull request 140: no part needs its numbering, and none blocks it. The cost it leaves is stated, and it is the first choice to confirm.
- Choices 1, 2, 3, 4, 5, 6, 7 and 9 are on sides that can be changed later.
- Note: below part 5's readable share the leg "sorts the readable chunks, as today", and today that is one statement for each group of rights clauses. It is bounded by chunks and is not the fixed number that the walk gives. Part 5 should say so in its cost.
- Note: a body stamped as not indexable is not tried again until its text changes. Choice 7's "a later pass can index it" holds only once part 9 says what clears the stamp.

## Disposition

2026-12-25, after round 1.

- **H1**: taken in the new section "The seam between parts 6 and 7", in part 6's first ruling, and in two rows of the cost table. Four departures. The count and the ids stop at the ranges, the keys and the segment terms, and never at a leaf fact, because counting after an extension would read a whole folder to find few files. Segment terms are among the predicates. A scope with no bound is not counted. The ceiling of `search` has a starting figure, the greater of 10,000 entries and one hundredth of the live index, so that parts 5 and 7 can be written at once.
- **H2**: taken as a fault, and not by the fix text. The other half's plan was amended on the same day, and its part 5 now takes the split outside SQLite's writer, with its three steps and its races. A part 11 here would build it twice. "What is left out" and the order now say so, and part 9 here keeps only how a body is read and decoded. The parts stay nine.
- **H3**: taken under parts 5 and 7, in the parts table and in "What the tree holds". The probe was run again and saved as `probes/part_5_what_an_index_walk_answers_at_its_caps.py`. Two departures. A walk also stops on its memory: with the row cap at 200,000 and the default 4 MB it ended at 38,146 rows and answered none, and with 64 MB it answered the row, so the memory is declared beside the row cap. It stopped at 394 rows with 64 kB, so the condition "over a store with more chunks than the cap" is dropped, and every short walk is reported as cut.
- **M1**: taken under part 2, with a run of the rights check saved as `probes/part_2_who_may_run_a_mounts_pass.py`. One addition: the provider's own words are left out with a path the caller may not read. The outcome now says which counts follow a caller's rights.
- **M2**: taken under part 8, in choice 10 and in the reversed decisions. One departure: `(?x)` is not on the list, because today's gate and the matcher both read it. The list holds the 18 differences that `probes/part_8_where_the_two_parsers_differ.py` found, `\A`, `\z`, `(?<name>...)` and four others among them.
- **M3**: taken as a list under the order, brought up to the other half's amended plan: `rights.py`, the name `read_settings`, the transactions of a pass and the pinned statement counts are added.
- **L1**: taken as written.
- **L2**: taken as written.
- **L3**: taken as written, with the tools' manuals named beside a connected server's.
- **L4**: taken as written.
- **L5**: taken. A draft on searching a fresh Postgres store under statistics is added to part 5's evidence. The tool manuals that fill a search under an embedder with meaning are listed as choice 11.
- **L6**: taken as written.
- The two notes under "Checked and found clean" are taken: part 5 states the statements of the side that sorts, and part 9 says what clears the stamp.

## Verdict

Not yet: H1, H2 and H3, with M1, M2 and M3, on the draft whose SHA-256 begins `fb109578ef21`. The cut, the order and the facts are sound, and each finding carries the text that closes it.
