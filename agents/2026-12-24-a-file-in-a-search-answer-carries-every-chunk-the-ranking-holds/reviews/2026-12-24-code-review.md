# Code review of a file in a search answer that carries every chunk the ranking holds

A fresh reviewer that did not write the change reviewed it against [the spec](../spec.md) and [its review](2026-12-24-spec-review.md). The range is `59b5d7fe..b1f501cd`, twelve commits, six of them code or documentation; the tree was clean at the tip. Run again: the test files the range touches, with `tests/results` and `tests/ranking`, on SQLite and the Postgres 19 leg on asyncpg, 2,501 passed and 6 skipped; the search rows of `tests/storage/test_conformance.py` on SQLite, asyncpg and psycopg 3, 72 passed and 4 skipped; the search rows of `test_races.py` on both Postgres drivers, 6 passed; `tests/lint`, 59 passed; `tests/scripts/test_docs_export.py`, 65 passed. `scripts/ci.sh`, `scripts/docs.sh check` and the whole suite in one command were not run, since the pull request's CI runs them. Method: one reviewer, lenses in order. The box is 60 minutes, since the diff touches the database backend and the MCP reply; the mutants ran past it on a shared machine, and every lens was finished. EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Scope

- `d9c9ff9a` Let a searched file carry every chunk that ranks among the answer's best
- `64e74b42` Say how many of a file's regions were ranked beside the ones it carries
- `1f89e800` Answer from a pending file with the chunks that ranked
- `293e37f1` Take regions from a search reply before a file is left out of it
- `581bb62b` Say in the docs what a search answer carries
- `b1f501cd` Record what the search build measured and where it left its spec

The other six commits, `cec90f72` to `740ec8f0`, hold the brief, the studies, the spec and its review. The diff over `src`, `tests` and `documentation` is 26 files, 1,207 insertions and 169 deletions. There is no drift.

## Acceptance criteria against evidence

The spec lists decisions and tests in place of criteria; each decision is judged here. Every test the spec names as new exists, and the two names that are absent are the two it says are replaced.

- Decision 1, no cap for each file by default: met. EXECUTED: `test_a_declared_cap_is_the_only_cut_for_each_file`, `test_maxp_refuses_a_cap_below_one_and_takes_none_for_no_cap`; equality, hash and repr of `MaxP` were probed.
- Decision 2, one total that follows the limit: met. EXECUTED: `test_an_answer_holds_at_most_six_regions_a_file_asked_for` in both states on both engines, and the end-to-end comparison under Adversarial.
- Decision 3, the law of the cut: met. EXECUTED: `TestChunksWithin`, and 60,000 random answers against a plain reference with no difference.
- Decision 4, a file's score and place unchanged: met. EXECUTED: 640 answers equal the parent's in files, order and scores.
- Decision 5, best first after a merge and the same total: met. EXECUTED: `TestMergeRanked`, `test_a_mount_asked_alone_for_the_depth_answers_within_the_total`, and 360 answers of one, two and three mounts.
- Decision 6, the count: met. EXECUTED: `test_region_count_is_the_chunks_ranked_before_any_cut`, `test_the_header_counts_regions_only_when_some_are_left_out`, and a round trip through JSON.
- Decision 7, a pending file carries its ranked chunks: met. EXECUTED: the cases of `TestSearchCountsAPendingFileFromItsWords`, and the probes under Adversarial.
- Decision 8, regions leave a reply before a file: met in behaviour. EXECUTED: 400 random replies and the tests of `test_reply.py`. Two of its rules are held by no test, M1.
- Decision 9, the docstrings say what is true: met but for L1.
- Decision 10, regions that touch are not joined: met. READ: no code joins them.
- "As built", the measured table: met. EXECUTED: `spikes/02/built.py` over 4,753 files gives the same picture in every row: no file lost at limits 10, 20 and 50 on either pair of legs, 0, 77 and 99 replies shortened on the lexical leg and 0, 74 and 99 on both, five fits at most, 60 regions with 51 in the large file, 60 chunk rows read, and nDCG@10 of 0.7544 and 0.7422 for the merge. The counts of regions differ by under one per cent, since the corpus gained two files. The figures from before the change were not run again.

## Findings, most severe first

1. **M1. Two rules of the shortened reply are held by no test** (Tests, `medium`, survived mutants), `src/vfs/mcp/reply.py:477` and `:566`. The first is the reserve for the warning's `regions` key, which keeps a reply inside its byte budget. The second is the new total taken from how far the text is past its budget. EXECUTED, in a copy of the tree outside the checkout, over `test_ranking.py`, `test_rerank.py`, `test_search_merge.py`, `test_render.py` and `test_reply.py`: with the `regions` entry of `warning_reserve` deleted, 567 passed; with `aim = held // 2` always, 567 passed. Neither mutant is harmless. Without the reserve, 97 of 11,808 byte budgets give a reply over its budget for one answer of 40 files, the first at 8,338 bytes; the code as written gives none. With halving, a reply of ten files keeps 30 regions where it keeps 45. The code is right today, so the gap is in the tests alone. What closes it, two assertions in `tests/mcp/test_reply.py`: in `test_a_search_reply_loses_regions_before_a_file`, that the second fit holds `60 * RENDER_CHARACTER_BUDGET // drawn` regions, which is 45; and a case that sends `_ranked(40, 6, preview=20, content=200, count=6)`, with `legs` of `{"lexical": "y" * 300}` and `lexical_stats` of `{"n_docs": 3}`, at `payload_bytes` of 8,338, 8,459, 8,488, 8,781 and 8,888, and asserts that the structured answer is no larger than each.
2. **L1. The reason a best region shows less than its hit is one of three** (Contract, `decay`), `src/vfs/models/entry.py:491`, `src/vfs/storage/backends/database/search.py:1106`, `documentation/reference/python-api/results.md` in the paragraph on a region's score. Each says it happens when words match in one chunk and the meaning in another. EXECUTED: with the lexical leg alone and a `PathShape` signal of weight 1, the first hit scores 1.0 and its only region 0.5, since the signal multiplies the file and not its chunks; with `RRF` and the lexical leg alone, a hit of 0.524 shows 0.433, and 907 of 1,170 hits differ. Fix text for the docstring: "The best one may show less: an entry can earn its score by its words in one chunk and by its meaning in another, and a mount's signals and a fusion by rank raise the entry and not its chunks." The page takes the same clause.
3. **L2. The first line of `SearchRegion` leaves out the pending chunk** (Contract, `decay`), `src/vfs/models/entry.py:484`: "an indexed chunk, or the whole body". A region is now also a chunk no index holds. Fix text: "One ranked region of an entry ``search`` found: a chunk of it, or the whole body."
4. **L3. The split that names a pending chunk's place is written in two modules** (Ownership, `duplication`), `src/vfs/models/fresh.py:232` (`split_with_line_ranges(whole)`) and `src/vfs/storage/backends/database/search.py:964` (`split_with_line_ranges(texts[entry_id])`). A place means something only under the split the words were counted by, and `models/fresh.py` owns that choice with its tag. The hash check guards the text and not the splitter, so a change of one call alone would show regions of other chunks; `test_a_pending_file_answers_with_the_chunks_that_ranked` would catch it. Fix: one public function in `models/fresh.py` that answers the pieces with their lines, called by both. Behaviour is unchanged.
5. **L4. The number of fits has no small bound when errors fill the text** (Scale, `minor`), `src/vfs/mcp/reply.py:566`. The rule scales the whole text, and errors, headers and first regions do not shrink, so the steps get shorter near the end. EXECUTED: 57 fits at the most seen, for two files of 500 regions beside 30,000 characters of errors, in 0.01 s; the slowest reply took 0.21 s over 43 fits. "As built" says that more than four can happen and gives no figure. Fix text for that line: "57 fits were the most seen, beside 30,000 characters of errors, and 0.21 s the longest." A subtraction of the part that does not shrink would end it in a few steps.
6. **L5. A guard that never acts** (Contract, `decay`), `src/vfs/mcp/reply.py:567`: `min(aim, held - 1)`. Text past its budget gives a quotient below `held`, and half of `held` is below it too, so `aim` is at most `held - 1` already. EXECUTED: with `max(least, aim)` in its place, 567 passed. Fix: drop the clause; the docstring's sentence stays true.

## Lenses

### Contract

Method: the spec's decisions, the docstrings and the six messages were read first, then the code at the tip.

- The departures under "As built" were judged one by one. `regions_within`, `best_first`, the small type for a chunk's text, the decoding in one hop, the loop as one step and the added tests are each sound, and each is what the code does.
- The claims of the messages hold: the chunks carried are the only ones read, a lone answer is cut, a body that is not UTF-8 no longer ends a search, a reply that fits is fitted once.
- The public surface: `MaxP(chunks_per_entry: int | None = None)` compares, hashes and prints as the spec's table says. A number that is not whole is taken at construction, as before the change. `region_count` is in the model, the mask, the wire's row, the table's right-aligned columns and the replay rules.
- Documentation: `SearchHit`, `SearchRegion`, `MaxP` and `Ranker` stay on their pages; no exported name, no term and no type of the glossary is added, so none of the refusals of [how the docs are written](../../../documentation/maintainers/how-we-document.md) applies. No other page names a number of three regions or the reply's old rule.

Checked and found clean: the docstrings of `search.py`, `ranking.py`, `rerank.py`, `reply.py`, `render.py` and `base.py` but for L1 and L2; no region showed more than its hit in 54,995 regions. Not reached: the build of the docs site, which CI holds.

### Scale

- Chunk rows read. EXECUTED, with both legs: 6, 60 and 300 rows asked for and received at limits 1, 10 and 50, with 20 files and with 120, while the ranking held 1,005 to 4,047 chunks. Statements: 11, 11 and 15 with 20 files, and 11, 11 and 14 with 120, so neither the corpus nor the chunks ranked add one.
- Growth: the kept ids go through `chunked` under `membership_budget`, and the answer's bodies are read as before.
- The event loop. EXECUTED: a limit of 1,000 with 6,000 regions held it 0.16 s at the longest on a loaded machine, near the 0.11 s the spec states; a limit of 10 held it 0.008 s. The hash and the split run off the loop in every probe.
- Locks: none. No write changes.
- The generic floor: no engine fact is read and no statement is new. READ.

Checked and found clean: no hardcoded chunk size, no read for each entry, no sniffing of an engine. Not reached: Postgres 15 to 18, which CI runs.

### Tests

The tests sit at the layer of the behaviour, count regions, rows, splits and fits, and read no clock. EXECUTED: 21 mutants in copies of the tree outside the checkout. Eighteen are killed: the hash check, the deadline, the hop, the wall's record, the count after the cap, the count of a whole answer, the cut on fused scores, the mask, a total from the files found, the merge's sort, the merge at the depth, the lone answer uncut, the elided count over dropped rows, one region fewer each time, the spent ledger, the count not given, the header at equality, and the order of scores that are not numbers. Two survive and are M1. One survives because it changes nothing and is L5.

The mutant ledger: S2 (three), S3 (its second mutation), S4 (its first), S5 (its first), S6, S7, S8 (its second) and D5 were replayed at their moved anchors. EXECUTED: every one is killed.

Coverage. EXECUTED: over the files run, no line and no branch the range added is unreached. `ranking.py`, `rerank.py`, `reply.py`, `render.py` and `search.py` have no unreached line at all. The unreached lines of `manual_search.py` and `base.py` are all outside the range and belong to test files that were not run. The five partial branches are `search.py:785` and `:1088`, `reply.py:686` and `render.py:661` and `:1415`; none is a condition the range wrote or changed. CI measures lines and not branches: `pyproject.toml` sets no `branch` and `scripts/ci.sh` passes none.

Checked and found clean: the changed tests, each read beside its reason, and none weakened. Not reached: the other rows of the mutant ledger that name a touched file.

### Ownership

Layer map: `vfs.models.entry` on rung 4, `vfs.results.render` on rung 5, `vfs.storage.ranking` on rung 8, `vfs.storage.backends.database.search`, `vfs.rerank` and `vfs.manual_search` on rung 11, `vfs.base` on rung 24, `vfs.mcp.reply` on rung 31; adds `vfs.models.chunking` and `vfs.models.version` to rung 4 from `search`, `vfs.models` to rung 4 from `ranking` for typing alone, and `vfs.storage.ranking` to rung 8 from `reply`; ladder unchanged.

Size: `base.py` 7,309 to 7,315, `manual_search.py` 783 to 782, `mcp/reply.py` 900 to 977, `models/entry.py` 939 to 956, `rerank.py` 354 to 373, `results/render.py` 1,665 to 1,678, `database/search.py` 1,061 to 1,208, `storage/ranking.py` 439 to 505; allowlist unchanged.

| Logic | Rightful owner | Today |
|---|---|---|
| The law of the cut, the factor, the order of scores | `storage/ranking.py` | the same, read by the storage, the merge and the reply |
| The shown score of a chunk | `search.py`, which owns the scale | the same, worked out once |
| The split that names a place | `models/fresh.py` | there and in `search.py`, L3 |
| The hash that names a text | `models/version.py` | the same |
| How long the whole text is | `results/render.py` | the same, carried by `drawn` |
| When a reply is shortened and what it says | `mcp/reply.py` | the same |
| Which projections draw lines | `results/render.py` | the same, one function for both readers |

Checked and found clean: the named kinds of part in place of an id below zero, one home for the law, no logic of the wire in the storage.

### Adversarial

- The law alone. EXECUTED: 60,000 random answers, 44,121 of them bound, with ties, zeros of both signs, infinities, scores that are not numbers, a declared number, and totals below, at and above the number of files: equal to a plain reference in every one.
- End to end against the parent's code, run from a copy on the same stores. EXECUTED: 60 indexed and 30 pending files, eight queries, five limits, four rankers, with one leg and with both, on SQLite and on Postgres 19: 640 answers, 354 of them bound. The files, their order and their scores are the parent's; the regions are the law's over the same search with no total; no region left out scores above a kept one that is not its file's best; the counts are the chunks ranked.
- Pending bodies. EXECUTED on both engines: 297 regions of 60 random texts of mixed letters, `\r`, `\r\n`, form feeds and long runs, each the live body's own text at its own lines with its preview inside them. An altered body, one past the words' limits and one cut inside a run each answer whole; on SQLite so do bytes that are not UTF-8, a lone surrogate's bytes, an empty body and a NUL. A write of a lone surrogate is refused by the model. Extracted text is held by its test on both engines.
- Races. EXECUTED: a purge and an overwrite committed between the count and the read are hidden by the read snapshot on both engines. The body such a rival would leave without a snapshot was made by hand: 300 searches with bodies dropped, replaced, emptied or damaged and chunk rows lost gave 2,177 hits, 274 of them whole, and no failure.
- The merge. EXECUTED: 360 answers of one, two and three mounts, one of them pending and one with `MaxP(2)`, with one leg and with both, 240 of them narrowed to one mount: the total held, every hit was best first, and no hit of the third mount carried more than two regions.
- The reply. EXECUTED: 400 random answers on a structured and a text-only revision, with errors and with small byte budgets: both budgets held, no file left while another region than a file's best was drawn, text and rows named the same regions, and `vfs.elided.regions` was the number gone.

Refuted leads: a chunk that outranks its own file under `RRF`, since ties of both are broken by one order; a mount's count moved by hidden files; a pending chunk shown from a mount with a grammar, since the words never use one. Not reached: a remote mount served by an older version, whose hits carry no count.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Blocks read: Access control, Business logic, Feature abuse and data leakage, Chained vulnerabilities and trust boundaries, and the tool, action and MCP trust classes of `AI-AND-LLM.md`.

- Boundary: a caller of partial rights searches beside files it may not read; the control is the view over both legs and the overlay; the sink is `region_count`, the scores and which regions are kept. `rejected`: EXECUTED, six answers over a store with 45 hidden files equalled the same answers without them, counts and region scores included.
- Boundary: a caller with a write right leaves pending bodies that others' searches hash and split; the control is the words' limit of 256 KiB, the hop and the deadline before each body; the sink is the offload pool. `rejected`: no body past the limit has words, only the bodies of the answer are cut, and a spent deadline cuts none.
- Boundary: a damaged or altered stored body reaches every caller's search; the control is the hash and a decoding that replaces bad bytes; the sink is the answer. `rejected`: EXECUTED above. This closes a way in which one row ended every call.
- Boundary: an agent's tool call asks for a large answer; the control is the total and the two budgets; the sink is the reply. `rejected`: both budgets held in every reply tried, and L4 is a cost of 0.21 s at the worst.
- The sandbox of the skill's execution rules was not available; the probes ran as scratch scripts on local stores and on three databases of their own, since dropped.

## Standards checks

- *Tests first*: not reproduced.
- *The constitution*: Article 1 holds, with Entry, Candidate and Mount composed and no primitive added; Article 4 holds, one answer on both engines; Article 5 holds, since the total bounds an answer.
- *The production posture*: both engines are served alike, no statement grows with the batch, budgets come from the profile, no cap on the corpus, no numpy.
- *The patterns standard*: named types in place of a coded id, one seam for the text read, an offloaded hop with a deadline, chunked membership. L3 is its one miss.
- *Tooling*: `ruff check`, `ruff format --check` and `ty check` at zero; imports at the top; no `assert` added; no document cited from code.

## Disposition

- M1: fixed. `test_a_search_reply_loses_regions_before_a_file` asserts that the first two fits hold 60 and 45 regions, and `test_a_shortened_search_reply_reserves_room_for_its_count_of_regions` sends the review's answer at its five byte budgets and asserts the structured answer is within each. Each was run against its mutant and failed, then against the code and passed.
- L1: fixed. The docstring of `SearchRegion`, the docstring of `_answered` and the page on results name signals and a fusion by rank beside the two legs.
- L2: fixed. The first line of `SearchRegion` reads "a chunk of it, or the whole body".
- L3: fixed. `chunk_pieces` in `src/vfs/models/fresh.py` is the one split; the words and the search both call it, and the tests' spy watches it.
- L4: accepted as recorded. The spec's "As built" gives the 57 fits and the 0.21 s. A subtraction of the part that does not shrink is not built, since each fit holds a region fewer than the last and the case needs 30,000 characters of errors.
- L5: fixed. The clause is dropped.

## Verdict

Does not land yet: M1, which closes with the two assertions it names, for the reserve of the warning's `regions` key and for the total taken from the text's length. No wrong answer was found: the law, the order of files, the pending regions, the merge and both budgets held on every probe, on SQLite and on Postgres. On `b1f501cd`.

## Re-read

2026-12-24. The change judged is `git diff b1f501cd..c5a2460d`, whose code and tests are `00af99fb`; the tree was clean at `c5a2460d`. Run again: `test_fresh.py` of the storage and of the models, `test_search.py`, `test_reply.py` and `test_docs_export.py`, with the Postgres 19 leg on asyncpg, 657 passed; `ruff check`, `ruff format --check` and `ty check` at zero.

- **M1: closed.** EXECUTED, in a copy of the tree outside the checkout: with the reserve deleted, `test_a_shortened_search_reply_reserves_room_for_its_count_of_regions` fails in all five cases; with `aim = held // 2` always, `test_a_search_reply_loses_regions_before_a_file` fails. On the code as written all six pass.
- **L1: closed.** READ: the docstrings of `SearchRegion` and `_answered` and the results page name the signals and the fusion by rank, which are the two causes the first round executed on one leg.
- **L2: closed.** READ: the first line of `SearchRegion` is the fix text.
- **L3: closed.** READ: `chunk_pieces` in `src/vfs/models/fresh.py` is the only call of the plain splitter for a pending chunk's place; the count of the words and the search both go through it, and `search.py` no longer names the splitter. EXECUTED: 320 answers over 60 indexed and 30 pending files on SQLite, with one leg and with both, are byte for byte those of `b1f501cd`.
- **L4: closed as accepted, and the acceptance is sound.** Each fit holds fewer regions than the last, so the loop ends; the most seen is 57 fits and the longest 0.21 s, the case needs errors that nearly fill the text, and both budgets hold in it. The figures in "As built" are the ones measured.
- **L5: closed.** EXECUTED: 1,500 random answers, 799 of them shortened, give the same replies and the same regions at every fit on `b1f501cd` and on `c5a2460d`, and every one passes the first round's checks of the budgets, the law and the count of regions gone.

New findings: none. The rest of `00af99fb` was read and breaks nothing: the tests' spy follows the renamed call and still sees every split.

2026-12-24, re-read on `c5a2460d`: Lands. No High or Medium stands, and every Low is closed. The whole suite, `scripts/ci.sh`, `scripts/docs.sh check` and Postgres 15 to 18 were not run here, and the pull request's CI holds them.
