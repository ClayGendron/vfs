# Spec review, second read: Grep reads a pattern as its matcher does

A second read by the reader of [the first review](2026-12-03-spec-review.md), which did not write the spec. Read: [spec.md](../spec.md) at commit `ab436629`, whole, and the diff from `4847f0ea`, with the lines of probes p04 to p08 in [the probes' output](../probes/output.txt). Given: the commit, the diff range, and a list of what the amendment answered, disputed and added, with no expected verdict. The code facts were read in the worktree at `bd9bc4d1`. No Python probe was run in this read: the checkout that holds the virtualenv carries uncommitted edits to `src/`, so a run there would not be a run of `bd9bc4d1`; p04, p06, p07 and p08 are READ in their printed output. One probe was run, in Rust and apart from the spec's: `review-grep/hirprobe/src/bin/digest.rs` recomputed the fold table's digest from regex-syntax 0.8.11 by the recipe decision 4 gives, and printed 1,484 entries, 11,872 bytes and `f36474f9f808b2ba`, the spec's three figures. The box was 30 minutes and every part of the brief was reached. Labels: EXECUTED means the command was run; READ means the cited file was read; INFERRED means reasoning.

## The first review's findings, each against the amended text

- H1, the landed outcome reversed: closed. READ decision 6 and 7: the hash is two halves of 32 in the one column (`rows.py:694`, `String(64)`), a `grep` refuses on the format version or the gram half, a `refresh` on any difference. The landed spec is under Builds on, the landed test stands unchanged under Tests, and `test_a_chunk_generation_change_moves_the_search_half_alone` pins the split. p07 item 2 prints the seam state the first review ran, with the same answer.
- H2, the kept hash: closed. READ decision 6: "computed on each call and nothing is kept between calls", with the landed tests named; `test_indexing.py:764` patches `MAX_DISTINCT_GRAMS` as cited.
- H3, shapes and names: closed. READ: `LiveGenerations(epochs, current)`, `live_generations`, the absent pointer row (not current), `index_options_refusal(drift)` with `ANY_DRIFT` and `GRAM_DRIFT`, the binding's names, and the digest's bytes, basis and prime. EXECUTED: the digest recipe gives the spec's value.
- M1, the gram tests: closed. READ: the file holds 72 tests in 13 classes; p06 prints 4 failures under landing 1 and 13 under landing 2, and the spec's lists name the same 4, the same 7 deleted and the same 2 changed. The sums hold: 3 deleted and 3 added in landing 1; 7 + 2 + 60 = 69 in landing 2; the kept counts by class add to 60.
- M2, the property test: closed. READ: bodies are witnesses built from the pattern, three case modes with and without the word wrap and the fixed-string form, 4,320 pairs, and every floor is a number. Each figure in the spec matches p04's output (4,152, 3,389, 15,264 of 24,912, 2,078, 9,288, 138, 61), and 33 kinds are printed.
- M3, the Scope: closed. READ: `_native.pyi`, `lib.rs`, `native.py`, both oracle files and the docstring homes are listed; `live_set` stands, so its callers need nothing.
- L1 to L6: closed. READ: decision 1 names the print and the second parse; decision 2 names the three unreachable rules; Cost gives 97 and 1,441 rows and a flag computed in the statement; Cost gives the refresh spec's hours (READ there: "about 45 minutes per million gives about seven and a half"); the production page carries the mixed-fleet sentence; the three counts are written in.

Citations the answers add, all READ and holding: `indexing.py:520-530` and `:529` (the `CASE` flag), `tests/lint/test_code_shape.py:83`, `tests/lint/allowlist.py:27`, 957 and 990 and 3,222 lines, `python.rs:29`, `native.py:35`, `test_native.py:275`, `protocol.py:552-575` and `:558-559`, `pattern_matching/grep.py:59` and `:342`, `grep.py:84`, `:206`, `:212`, `:219`, `:242`, `:245`, `:340-343`, `dialects.py:424`, `indexing.py:796`, `:810`, `test_indexing.py:769`, the seven `live_set` calls at their lines, `test_refresh.py:612`, `base.py:1542-1544`, `test_lexical.py:31`, `oracles/lexical.py:21`, `test_preview.py:169`, `test_native.py:96`, `:111`, `:120`, `:571-572`, and `test_code_grams.py:21`, `:25`, `:36`, `:112`, `:270-271`, `:420-422`, `:506-507`, `:554`, `:574`. The posting table is `vfs_grams_posting_list` (`rows.py:707`). No foreign key names an epoch, so the pointer's row can be deleted on both engines.

## The six corrections to the first review

1. `test_signals.py` does not call `live_set`: holds. READ `:151`, a test's name only. The first review's five files are four.
2. Byte classes are refused by the gate: holds. EXECUTED in the first review's own probe: the verb refuses `(?-u:…)` with "cannot turn off flags". A byte class of ASCII members reaches the walk through the bare binding alone.
3. A refusal at the first read is not redriven by a rival publish: holds. READ: an early return never reaches the recheck at `grep.py:340`. The first review's line under "Checked and found clean" was wrong.
4. Not every admitted pattern has a matched body: holds. READ p04: 524 of 600. The floors replace the first review's closing condition.
5. `xa{0}b` is the literal `xb`: holds, and the first review said the same. `xb` has no gram, so the unit test rightly uses `xa{0}bcd`.
6. `tests/results/test_preview.py` and `lexical.rs:157` need no edit: holds. READ: the test spies the preview module's own name, and the comment stays true of a function that keeps its name and body.

## What the amendment added

- The prototype of the walk (p05) and its eight mutants: true to decision 2 on reading (`main.rs:94-148`), and it gives the unit tests their expectations before the code exists. One difference, N4 below. It belongs: decision 2's soundness was only reasoned before.
- The protocol version, 16 then 17: belongs. READ `python.rs:27-29`: "bumped on any change to the seam's shapes", and `test_native.py:273-275` guards a new surface added without a bump. Decided and tested.
- The line budget for `indexing.py`: true as a count today, but an estimate with a thin margin and no fallback: N1.
- The sentence for `grep`'s docstring: true. The paragraph's last line is 23 characters and the sentence with its space is 86, under the 120 the formatter allows, so `base.py` keeps its 3,222 lines.
- The reversal at `protocol.py:558-559`: belongs. After decision 7 the landed sentence would be false, and it is named under "Earlier decisions this reverses" and under the docs.
- The second read of the publish counter on the refused path: decided, and tested by `test_a_publish_between_the_reads_is_not_refused`, which counts 2 calls of `live_generations`. It belongs: without it the new early return would be the one exit of an index-side `grep` that skips the coherence check every other exit makes, and on a read with no pin a `rebuild` that had just dropped the old pointer's row would be answered "run rebuild". Precedent for a `rebuild` run inside a `grep` on every leg: `test_races.py:881`. It costs one statement on the refused path alone. Which engines it can differ on is half said: N3.
- The note on Postgres `REPEATABLE READ`: true (READ `dialects.py:424`).
- Choices 6 to 8: each names its options and takes a side; none leaves the build waiting.

## Findings, most severe first

No High and no Medium. Five Lows, each a write-in.

- **N1. `indexing.py`'s budget has no fallback.** The module holds 957 lines and the ceiling is 1,000, so 43 are free. The spec estimates "about 35". INFERRED, counting each new definition with its docstring and its two blank lines: about 21 for the type and `live_generations`, about 9 for the constructor and its constants, and about 12 for the two digests, `OPTIONS_HALF` and the rewritten `index_options_hash`, which is about 42. The spec forbids a baseline entry and does not say what moves if the count passes 1,000. The digests cannot move: landed tests patch `indexing.chunk_generation` and read the hash through `indexing`. Fix text, added to decision 7's last part: "If the module would pass 1,000 lines as built, `LiveGenerations` and `live_generations` sit in `grep.py` (672 lines), their one reader, and import `INDEX_FORMAT_VERSION`, `OPTIONS_HALF` and `gram_options_digest` from `indexing.py`; nothing else moves."
- **N2. "Left as it is" counts three callers of `live_set` in `src/`.** After decision 7 `grep.py:241` calls `live_generations`, so two remain, `search.py:324` and `indexing.py:598`, and the import at `grep.py:84` changes. Fix text: "`live_set`, its two remaining callers in `src/` and its seven calls in tests."
- **N3. Decision 7 names Postgres's pin and is silent on SQLite.** INFERRED from READ: SQLite's op connection opens one transaction (`core.py:293-299`) on a WAL database (`dialects.py:384`), so its reads share a snapshot too, and the landed tests reach the unpinned case on SQLite only by silencing the begin (`test_search.py:1195-1198`). Fix text, after the `REPEATABLE READ` sentence: "SQLite's op connection reads inside one transaction on a WAL database, so its two reads agree as well. The second read can differ only on an engine with no pin, the generic floor, and the test reaches that case on every leg by reading the counter from a session of its own."
- **N4. The prototype walks the parse before the two strips, and decision 1 walks it after.** READ `main.rs:226-235`: p05 parses and walks, with no `strip_line_terminators`. The two walks differ only for a class of at most 32 members that holds a line feed: p05 forks a variant for it and the built walk drops the member. Both are sound, and no unit-test expectation in Tests holds such a class. Fix text, in "Not checked" beside the walk as built: "p05 walks the parse before `strip_line_terminators`. The built walk requires at least as much for a small class that holds a line feed, so the floors printed with p05 stand as floors."
- **N5. Two small wordings.** Scope says "Two docstrings change"; four change (`base.py`, `protocol.py`, and the module docstrings of `code_grams.py` and `lexical.py`). Cost says the options hash is computed once in an index-side `grep`; `live_generations` computes the gram half alone. Fix text: "Four docstrings change, so the docs gate runs." and "The gram half is computed once in an index-side `grep`, about 1 microsecond."

## What the edit broke, and how it reads now

- No two decisions contradict. Decisions 6 and 7 agree on what each verb compares; decision 8's claim that the landed test passes unchanged through both landings follows from the gram half standing still under a chunk-generation change.
- No test is in the wrong landing. The fold tests, the fingerprint tests, the refusal and the three deletions in `test_code_grams.py` are landing 1's; the walk's unit tests, the property test, the helper move and the one-parser lint are landing 2's.
- No number differs between two places, but for N2 and N5. The digest is the same in decision 4 and in the Rust test; 1,484, 4, 97, 1,441, 16 and the floors agree wherever they appear.
- Landed tests that patch a gram option were read for a `grep` asked across the patch: `test_indexing.py:716`, `:729`, `:764` and `test_lexical.py:172` each patch before the first build or ask no `grep`, so none is refused by decision 7. This was a read of the patch sites, not a run of the suite under landing 1.
- Harder to build from: nothing is undecided, but three paragraphs now carry several separable things in one line. Decision 7 is eight parts and reads well as a list. Decision 4 holds the table, the digest, the fold, the binding and the readers in one paragraph. The two `test_code_grams.py` bullets and the property test's bullet hold twenty and more figures in running text; the floors and the per-class fates would be quicker to build from as two tables, which the template allows. This is a note and no finding.

## Not checked in this read

- The Python probes p04, p06 and p07 were not run again, for the reason in the first paragraph; p08's Postgres row was read, and no server was started.
- `ty` and the suite under either landing, which cannot exist before the code. The claim that no test double is typed as `ContentMatcher` was read by search: the oracle matcher is used through its own methods in `tests/pattern_matching/test_matcher_parity.py`.
- Choice 8's figure of about 7.5 seconds at the larger size is not in the printed output.
- The gate draft, and whether the new docstring sentence renders on the reference page.

## Verdict

2026-12-03, re-read on `ab436629`: Fit to build. Nothing High or Medium stands; N1 to N5 are write-ins with their text and need no round.
