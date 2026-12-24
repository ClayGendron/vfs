# Spec review: A file in a search answer carries every chunk the ranking holds, under one total for the answer

Reviewed: [the spec](../spec.md) at `f4fa2d07`, by a fresh sub-agent of the author's session; not the author. Read with it: [the brief](../brief.md), [study 02](../studies/02-what-lifting-the-cap-does-in-vfs.md) in full, the headings of [study 01](../studies/01-how-other-systems-return-several-passages-of-one-document.md) with extracts of its sections 5 and 8, [the constitution](../../../context/standards/constitution.md), `AGENTS.md`, and decisions 26 to 33 of [the pending-file spec](../../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md). Not read: any summary of the spec, any account of how it was written, any expected verdict. The brief named decision 8 as a place to weigh and gave no answer. The tree under `src/` and `tests/` was unmodified throughout.

The box is 45 minutes, since the spec touches the storage backend and the public surface. All thirteen steps were reached.

Probes, all EXECUTED on SQLite, on four cores: (1) the repository's 4,750 text files indexed as study 02 did, 52,191 chunks, then the law of the cut applied to uncapped answers of 50 queries at limits 10 and 20 and of 20 to 50 queries at limit 50, and each reply shortened by the spec's search by halves and by three simpler rules, through the real `to_call_tool_result`; (2) a pending body altered in the table, once to other text and once to bytes that are not UTF-8, then searched; (3) the law at 60 on the shown scores against the law on the fused scores, 100 queries, both legs; (4) two mounts under a root that serves no search, searched with one path as the glob, the limit each storage was asked for and the length of `answers` printed; (5) decisions 1 to 3 emulated by a plugin at run time and the search, vector, ranking, fresh, rerank and harness tests run under it; (6) ten hits of full 480-character previews fitted at 50 and 60 regions; (7) five files of 2 MiB at limit 1,000, their reply shortened.

Not reached: Postgres was not run. Decisions 5, 6 and 7 were read against the code and not emulated. The docs gate was not run.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds. READ: the constant cuts at `search.py:596` and the setting at `:502`, so `MaxP(5)` carries 3 without vectors.
2. Decision 2: the total holds and follows the limit, on study 02, section 9. The setting `chunk_factor` has no request behind it and is what decision 5's exception exists to honour (M1).
3. Decision 3: holds. EXECUTED, probe 3: 52 answers of the lexical leg and 46 of both legs were cut by the total, and cutting on the shown scores kept the same regions as cutting on the fused ones in every one.
4. Decision 4: holds. READ: `_fuse` takes a file's score from the leg's hit and never from its list of chunks.
5. Decision 5: the sort and the cut hold; the claim that tells a lone answer from a lone mount is false (M1); one more accepted result is not said (L1).
6. Decision 6: holds. A hit whose producer gave no count can be shortened with nothing said on it (M3).
7. Decision 7: the place, the hash and the split hold. The case of a body that is not UTF-8 is wrong about today and not decided (M2).
8. Decision 8: the outcome holds and is needed. The mechanism is larger than the outcome asks, and its cost is not stated (M3).
9. Decision 9: holds, on study 02, section 5. READ: `src/vfs/models/entry.py`, the docstring of `SearchRegion`, says what the spec says it says.
10. Decision 10: holds.

## Acceptance criteria, countable as written

1. `tests/storage/test_ranking.py`, six cases: countable.
2. `tests/storage/database/test_search.py`, `TestTheTotal`: countable. The large-file case gives 51 and 9, 60 in all, by the law.
3. The conformance row: countable, in both states.
4. `tests/storage/database/test_fresh.py`: countable, but the case of a body that is not UTF-8 has no decided answer to expect (M2).
5. `tests/test_rerank.py`: countable. No case has a lone answer that was asked for the depth (M1).
6. `tests/results/test_render.py`: countable.
7. `tests/mcp/test_reply.py`: countable; the bound of 8 fits is right for limit 10, and 9 and 10 were seen at limits 20 and 50.
8. `tests/mcp/test_tools.py`: countable.
9. The changed tests: EXECUTED, probe 5: five failed and 279 passed, and the five are named in the spec. One more fails once decision 6 lands and is not named (L2).
10. The gate: three commands and their exit status.

## The diagram and the scope

- The diagram: one block, in the dialect; the tree holds no architecture page for `search` (READ: there is no `context/architecture/`), and the spec says so. It agrees with the design.
- The scope: one landing, whole. The steps are said to be each green, and the first is not (L3).
- Dependencies: the pending-file branch, open as #149 and named as such; its code is in the tree under this branch. The partial caller's draft is named. A second draft that rewrites `_observe` is not (L4).

## Scale and the production posture

- `_chunk_texts`, per verb call: bounded by six times the limit, through `chunked` under `membership_budget`. Less than today in the worst case.
- `chunks_within`, per verb call: one sort of the ranked chunks of the answering files, bounded by the ranking depth.
- `_pending_pieces`, per verb call: one hash and one split of each answering pending file that has words, off the event loop, under the deadline.
- The reply, per verb call: up to 10 whole fits of an answer on the event loop, which Cost does not name (M3).
- Rows read, 900,000 a day at the most: in proportion to what is returned.
- Locks: none. No table, column or write changes.

## Constitution and AGENTS.md checks

- Primitives: Entry and Mount, with the hit as a Candidate. No sixth.
- Article 5, enumeration bounded: the total serves it, but for the case in M1.
- A null field means "not populated by this call": `region_count` follows it.
- Posture: no numpy, no scale cap, no clock in a test, no function-local import, no document named in code.

## Premortem

- A mount's lone answer reaches an agent with three times the total, since the merge took it for the only one asked: M1.
- A search of a store with one damaged pending body raises, as it does today, though the spec says that file answers whole: M2.
- The reply's shortening is the largest part of the change and the part the next reader cannot follow: two counts of one loss, a parameter that carries a length from one fit to the next, and a search over totals: M3.

## Findings, most severe first

1. **M1. A lone answer that was asked for the depth passes as the only mount asked, and carries up to three times the total** (Decision 5). The spec tells the two apart by `len(answers)`, "since `answers` pairs every mount asked, those with no row included". READ: `_grep_dispatches` puts the depth in place of the limit by the count of mounts that may answer (`base.py`, `if depth is not None and answerers > 1`), and then sends no call to a mount whose set of paths comes out empty (`if members is not None and not members and key not in scope.scopes: continue`). EXECUTED, probe 4: with mounts `/x` and `/y` under a root that serves no search, `search(limit=2, globs=("/x/f1.md",))` asked `/x` for 6 rows and gave `merge_ranked` one answer. Where the root does serve `search` it was asked in every form tried, so `answers` held two. Consequence if built: such a call returns up to 18 times the limit in regions, against the outcome's "at most six times `limit`", and no named test sees it. A simpler design removes the case. The exception exists only to honour a mount's own `chunk_factor`, which no ruling asks for, which the merge already ignores, and which makes the bound of an answer depend on how many mounts were asked. Fix text, for decision 2: "The total is `CHUNK_FACTOR × limit`, a module constant and no setting of a mount." For decision 5: "`_sole_answer` applies the same cut as the merge. An answer that was asked for the limit already holds the law, so the cut changes nothing there." `MaxP` keeps `chunks_per_entry` alone, its `repr` gains nothing, and the tests of the total set the constant. If the setting is kept, the dispatch must say whether it sent the depth. Closed by either text and a test of probe 4's call that counts regions.
2. **M2. A pending body that is not UTF-8 does not answer whole today: the search raises** (Decision 7). The spec says such a body "answers with one whole-document region at the file's best score, as today", and names a test for it. EXECUTED, probe 2: with a pending file's body set to `b"bad \xff\xfe lantern\n"` in the table, `search` raised `UnicodeDecodeError`; other altered text answered whole. READ: `_overlay_bodies` decodes every body through `_text`, which is strict but for surrogates (`search.py`, `_text`), before any later step could compare a hash; so the "body as read" that decision 7 hashes is not what `_overlay_bodies` returns, and `_observe` needs a text for the whole region. A body with no words fails sooner, in `_overlay`. Consequence if built: the hash check sits after the failure, or the build chooses the text of the region itself. Fix text: "`_overlay_bodies` returns bodies as read. `_pending_pieces` hashes them and decodes them; a body that is not UTF-8 is decoded with each bad byte replaced and answers whole. Today such a body raises from `search`. `_overlay` decodes the bodies it counts the same way." Closed by the text and by the test with and without words.
3. **M3. The reply's shortening is more machinery than its outcome needs, and its cost is not stated** (Decision 8, Cost). The guard itself is needed: at limit 10 no reply of 100 overflowed, but at limit 20 the total of 120 overflowed for 36 of 50 answers on the lexical leg and 38 of 50 on both, and at limit 50 for every one (EXECUTED, probe 1). Three parts can go or shrink. First, the search by halves. It took 9 fits at limit 20 and 10 at limit 50, 8.6 and 9.5 on average. Scaling the total by the text budget over the drawn length, and fitting again until every file stays, took 3 and 4 at the most, 2.2 and 3.1 on average, and kept 2,928 of the 2,973 regions the search kept at limit 20 and 3,657 of 3,708 at limit 50, over the queries whose replies were shortened. With 4,000 regions at limit 1,000 it took 2 fits against 14, and kept 172 regions against 175. No property of the fits has to be argued. The branch for the byte budget, halving, was run on the text budget alone: 6 fits and 125 regions in that same case. Second, the marker line and what carries it: `shortened_from`, and the changed reserve and count in the fitter; `drawn` alone is needed, to scale the total. The hit's header already says `regions=5/12`, and decision 6 refuses a warning on each answer as noise. At limit 20 the marker would sit on about three replies in four, saying "0 rows remaining" and advising a lower limit. Third, Cost names no fit at all, though each is a whole drawing and serializing of the answer on the event loop, and the count grows with the limit. One gap is hidden by the marker: a hit whose `region_count` is `None` shows no count once shortened. Fix text: "Where a row was dropped, the total is set to the regions held times the text budget over the drawn length, or to half where the text was within its budget, never under one a file and always lower than the last; the law cuts to it and the answer is fitted again, until every row stays or each has one region; where one region each does not fit, files leave from the end as today. A shortened hit with no `region_count` is given the number it held. The header is the text's record, and `vfs.elided` gains `regions` as the structured one's. No marker is drawn for regions alone." Cost gains the fits. Closed by that text, or by a measured reason the last one or two per cent of regions and the second record are worth their code.
4. **L1. A merged file found by meaning alone shows 0 on every region** (Decision 5). READ: `BM25Rerank` scores a region that holds no word of the query 0, and `_scaled_rows` then uses a ratio of 0. Such a file keeps its best region alone whenever the total binds. Fix text, after "What moves": "Accepted: a file whose regions hold no word of the query scores 0 on all of them after the rescoring, so it carries only its first when the total binds."
5. **L2. A test that pins the exact mask is not among the changed ones** (Tests, Changed). READ: `tests/storage/database/test_search.py:354` asserts `row.populated == {"path", "kind", "version", "vid", "score", "regions"}`, and decision 6 adds a name to that mask. Fix text: "`tests/storage/database/test_search.py`, `test_columns_narrow_the_mask_and_identity_stays`: the new field."
6. **L3. The first step is red without the second's fixture** (Scope). EXECUTED, probe 5: with decisions 1 to 3 alone, `test_the_merge_ordered_top10_pin_holds_on_two_sqlite_mounts` fails, for one query of 40, `q40`. The `merge/rerank` numbers stayed within their gate. Fix text: "Steps 1 and 2 are one commit, since the merge's pin moves with the first." The pull request is squashed, so nothing red reaches `dev`.
7. **L4. A draft that rewrites `_observe` is not named** (Builds on). READ: [the row model builds every stored row](../../2026-12-23-the-row-model-builds-every-stored-row/spec.md) changes `_observe` in `search.py` and `src/vfs/models/entry.py`, both of which this spec changes. Fix text: "[The row model builds every stored row](../2026-12-23-the-row-model-builds-every-stored-row/spec.md) rewrites how `_observe` builds a hit, and changes `entry.py`; whichever lands second takes the other's shape."
8. **L5. The figures behind the total are those of limit 10 alone** (Decision 2, Not checked). At limit 20 an agent reads about three quarters of what the storage kept: 2,973 of 4,010 regions in the shortened replies of the lexical leg (EXECUTED, probe 1). Fix text, under Not checked: "The total fits a reply at limit 10. At limit 20 about three replies in four are shortened, and keep about three regions in four; at limit 50 all are, and keep about three in ten."

## Checked and found clean

- The line references of "What the code does today": `ranking.py:66`, and `search.py:484` to `505`, `596`, `715`, `788`, `885`, `968`, `983`, `985`, `1012` to `1017` say what the spec says (READ).
- The bodies of the two long-entry tests of `test_search.py` split into 4 chunks (EXECUTED).
- `render.py:646`, `:653` and `:844` are the three places a marker for regions would touch (READ).
- The total at a limit of 1,000 is 6,000 ids, one statement at the 32,668-key chunk; a fan-out sends 180 regions a mount at limit 10 and 1,536 at the cap (INFERRED from `fanout_depth` and the factor).
- `content_hash` is among the columns the overlay fetches, and the words are compared with it and with the render generation (READ, `search.py`, `fresh.py` `words_for_entries`).
- The shell's `search` prints paths alone, so no line of a shell answer grows (READ, `src/vfs/shell/programs.py`).
- The connected servers' manuals answer one region each and are counted 1 (READ, `manual_search.py`).
- Note: a factor of 5 in place of 6 was weighed. With every preview at its ceiling, 50 regions fitted at limit 10 with paths of 100 characters, and 60 lost files from paths of 60 characters up (EXECUTED, probe 6). It does not remove the need for a guard, since a limit of 20 overflows at either, so it is no finding.
- Note: a mount asked through both a live and a trash scope is not reachable, since the plan refuses to mix them (READ, `_classify_fanout_scopes`).
- Note: `ChunkPart` with its enum was weighed against more reserved negative ids. Three meanings on one signed integer is the smell `AGENTS.md` names, so the type is kept.

## Disposition

Awaits the author.

## Verdict

Not yet: M1, a lone answer that was asked for the depth passes the total by up to three times; M2, a pending body that is not UTF-8 raises today and its answer is not decided; M3, the reply's shortening is more machinery than its outcome needs and its cost is not stated. On `f4fa2d07`.

## Dispositions

- M1: accepted. Decision 2 (the total is a constant), decision 5 (`_sole_answer` always cuts), and Tests, New, under `tests/base/test_search_merge.py` and `tests/test_rerank.py`.
- M2: accepted. What the code does today, decision 7 (a body that is not UTF-8), and Tests, New, under `tests/storage/database/test_fresh.py`.
- M3: accepted. Decision 8 (scaling, two records, no marker for regions alone), Cost (the reply's fits), and Tests, New, under `tests/mcp/test_reply.py`.
- L1: accepted. Decision 5, after "What moves".
- L2: accepted. Tests, Changed.
- L3: accepted. Scope.
- L4: accepted. Builds on.
- L5: accepted. Not checked.
- L6: accepted. Tests, New, under `tests/base/test_search_merge.py`.
- L7: accepted. Decision 8, before rule 1, and Tests, New, under `tests/mcp/test_reply.py`.
- L8: accepted. Cost, the bullet on the reply's fits.

## Re-read

2026-12-24, on `b55b1743`, the amended spec in full through its difference from `f4fa2d07`. New probes, all EXECUTED: (8) a body with a lone surrogate offered to `write`, `edit` and the storage's own `write`, then its encoded form set in the table and read by `search` and `grep`, pending and after a rebuild, with words and without, with `_text` as it is and as the spec has it; (9) the amended shortening rule with 0 to 200 error lines sharing the text budget; (10) the same rule on 800 hits whose projection draws no regions.

- **M1**: READ, confirmed. The total is a constant, `_sole_answer` always cuts, and no setting of the total is left in the surface, the diagram, the tests or the pages. The named test can pass without the cut (L6).
- **M2**: READ, confirmed. Decision 7 says what is hashed, what is decoded and how, for bodies with words and without, and a test holds each.
- **M3**: READ, confirmed. The total is scaled, no marker is drawn for regions alone, a hit with no count is given one, and Cost names the fits. The figures are those of the probes. Two write-ins remain (L7, L8).
- **L1** to **L5**: READ, confirmed. Each text is in the spec where its finding asked.

The three tightenings:

- **`drawn` is the whole text's length.** READ: it is the length `fit` holds against the budget, `render.py:747`. EXECUTED, probe 9: it is safe and slower where errors take much of the budget, since only the regions shrink (L8).
- **The structured record alone speaks for a table.** It holds on the revisions that carry structure. On the text-only ones there is no such record (L7).
- **The repair sits in `_text`.** Its three callers are all in `search.py` (`:807`, `:845`, `:870`), and `grep` decodes on its own. EXECUTED, probe 8: no public door stores a lone surrogate as text; `write`, `edit` and the model refuse it as `invalid`, and bytes that hold one are stored as a binary. Set in the table, its encoded form gives a preview with three replacement marks where today's preview holds the surrogate, with words; without words `search` raises `UnicodeEncodeError` today and answers under the repair. A body of accents, Chinese characters, an emoji and `\r\n` beside it gave the same answer both ways, and `grep` gave the same lines both ways, pending and after the rebuild was tried. So no answer changes for a body the store's own doors wrote.

New findings:

1. **L6. The end-to-end test of a lone answer can pass without the cut** (Tests, `test_a_mount_asked_alone_for_the_depth_answers_within_the_total`). `/x/f1.md` is the only file the glob reaches, and the storage's own total for the 6 rows asked is 36, so the answer passes 12 only where the file has at least 13 matching chunks. The test names no body. Fix text: "`/x/f1.md` holds at least 13 chunks with the word, so the storage answers with more than 12 regions and the merge cuts them to 12."
2. **L7. A text that draws no regions is shortened for nothing, and a table on a text-only revision is shortened with no record** (Decision 8). EXECUTED, probe 10: 800 hits of 6 regions drawn as path, rank and score kept 657 files and 3,942 regions in one fit, and by the rule took 11 fits, kept the same 657 files and left 657 regions in the structured rows. A caller reaches this through `columns` and a high limit. On `2024-11-05` and `2025-03-26` a table's `regions` cell would lose spans with no header, no marker and no `vfs.elided`. Fix text, before rule 1: "Where the text passed its budget and the projection draws no regions, nothing is shortened and the answer is fitted as today, since fewer regions free no text. A table on a text-only revision is not shortened either, since nothing there could say so." With a test of each: one fit, and the rows and regions as today.
3. **L8. The count of fits is higher where errors share the text** (Cost). EXECUTED, probe 9: with about 100 error lines, 17,000 characters, the rule took up to 8 fits, and every file stayed. The most is still small, since the fitter clips errors past that size. Fix text, in the bullet on the reply's fits: "Errors take part of the text and do not shrink with the regions: with 17,000 characters of them it took up to 8."

Note, outside this work: one row whose body is not UTF-8 also fails a whole rebuild, "Could not decode to UTF-8 column 'content'" (EXECUTED, probe 8). It is so today, and this spec neither causes nor repairs it.

The amendment broke nothing else found: the surface table, the diagram, the decisions, the tests, the scope and the pages agree with one another. Postgres was not run.

2026-12-24, re-read on `b55b1743`: Fit to build. Nothing High or Medium stands. L6 to L8 are write-ins and do not hold the verdict.
