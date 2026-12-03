# Grep reads a pattern as its matcher does

A draft, written on 2026-11-21 from rounds 2 and 3 of the review in [the grep planner's work directory](../2026-11-21-grep-query-planner/spec.md), and rewritten to the spec template on 2026-12-03 after two rulings of that day. Its facts were read or run again on `dev` at `bd9bc4d1`; the probes and what they printed are in [`probes/`](probes/output.txt). It is not reviewed in this form, and nothing is built. It serves no roadmap story by number: it removes a silent loss of rows from `grep`, a verb every story reads through. It rests on nothing that is not built.

## The outcome wanted

A database `grep` never leaves out a file its matcher would return. A caller that greps a directory gets the files it would get by handing the same files to `grep` one by one. This holds for every pattern the verb admits, in every case mode, on every interpreter vfs runs on, and after an upgrade that changes how the index was built.

## Builds on

- The gram index, the matcher and the index's fingerprint, all built on `dev`. The matcher parses a pattern with regex-syntax and compiles it with the regex crate (`crates/vfs-core/src/verify.rs:86-101`). Each published index generation stores the format version and the options hash it was built under (`src/vfs/storage/backends/database/indexing.py:419`, `:456`).
- [The grep planner's research and reviews](../2026-11-21-grep-query-planner/research.md), on `dev`. Its review scripts first showed both defects, at commit `5dfdcc79`. The planner designed there is not built, and it rests on this spec: its case-exact literal extraction is a second reader of the walk of decision 1.

## Terms

- **Matcher.** The compiled pattern that decides whether a line matches. It is the authority: a file is returned when the matcher finds a line in it.
- **Gram plan.** The 3-byte sequences ("grams") a file must hold to be worth handing to the matcher. The index answers the plan, and the matcher reads only the files the plan lets through.
- **Fold.** The map applied to a file's text before its grams are taken, and to a pattern's literals before the plan is made, so that one index serves both case modes.
- **Orbit.** A set of code points the matcher treats as one letter when case is ignored: `k`, `K` and the Kelvin sign are one orbit.
- **Index side and scan side.** A `grep` reads candidates from the index for the files the index has seen, and reads the files written since the last index pass directly. A `grep` whose pattern yields no gram, or that inverts its match, reads no index at all.
- **Fingerprint.** The pair of format version and options hash stored with each index generation.

## What the code does today

Each row was read at `bd9bc4d1`. A row marked run was printed by a probe on SQLite, under Python 3.13.18.

| Fact | Where |
|---|---|
| The matcher parses a pattern with regex-syntax, case-insensitivity and multi-line set on the parser, and compiles the result for byte haystacks | `crates/vfs-core/src/verify.rs:86-101` |
| The gram plan parses the same pattern again with Python's `sre` parser | `src/vfs/models/code_grams.py:303` |
| The database `grep` compiles the matcher from the wrapped pattern, then plans from the raw pattern text | `src/vfs/storage/backends/database/grep.py:209`, `:213` |
| The language gate parses the pattern a third time, with `sre`, and refuses only | `src/vfs/pattern_matching/grep.py:260-274` |
| The index folds a body with a Turkic pre-fold and the running interpreter's `str.casefold` | `src/vfs/models/code_grams.py:100-111`, `:167-173`; called at `indexing.py:784`, `:791` |
| The matcher folds case with regex-syntax 0.8.11, whose tables are generated from Unicode 16.0.0; Python 3.13 carries Unicode 15.1.0 | `Cargo.lock:773-774`; the header of `unicode_tables/case_folding_simple.rs` in that crate |
| The search tokenizer folds through a table frozen in the crate from CPython 3.13.11, and does not call the interpreter | `crates/vfs-core/src/lexical_tables.rs:1-6`, `crates/vfs-core/src/lexical.rs:157-172` |
| The options hash names the fold by a fixed string, `fold=nl+turkic-i+casefold`, whatever the interpreter | `indexing.py:140-147` |
| A `refresh` refuses a published index whose fingerprint is not the running code's: `unavailable`, not retryable, "run rebuild" | `indexing.py:487-503`, `:805-810`; run, p02 |
| `grep` and `search` read the same index and never compare the fingerprint | `grep.py:239-241`, `search.py:322-324`; run, p02 |
| A `grep` on the index side issues one statement over the generations table | `indexing.py:476-484`; run, p02 |

## The problem

- **The plan and the matcher read different patterns.** Where `sre` and regex-syntax disagree on what a pattern says, the plan asks the index for grams the matcher's reading does not need, and the index rules the file out. Run, p01: of 12 patterns over 9 files, 6 lose a row this way, with no error and no warning to the caller. `[[:alpha:]]_count`, `\<i_count`, `\<kmalloc`, `i_count\>`, `\b{start}i_count` and `x[a[bc]]y` each return 0 files from the directory and 1 file when the files are handed over.
- **The index and the matcher fold case with different tables.** The matcher equates letter pairs that the index fold keeps apart. Run, p01: all 4 patterns tried lose a row. `ɤabc` under smart case returns 1 file from the directory and 2 in hand, and the Garay letters return 0 and 1. The review's exhaustive scan counted 54 such pairs on Python 3.13 ([round 3](../2026-11-21-grep-query-planner/reviews/round-3.md)).
- **The index fold moves with the interpreter.** `str.casefold` is the running interpreter's. An index built under one Python and read under another can disagree with itself, and its fingerprint is the same string under both. Read; the review showed one letter folding differently on Python 3.14, on the fold function and not end to end.
- **A `grep` reads an index built under other options without a word.** Run, p02: with the stored options hash changed, `grep` returns its 5 rows from the old index and `refresh` refuses. So a fix to the fold that changes the index's bytes would itself lose rows on every store not yet rebuilt.
- **At the reference deployment** a `grep` is one of the reads that make up about three calls in four of 150,000 a day. A row lost without a signal is the failure an agent cannot see or work around: it concludes that the code it looked for does not exist.

## Decisions

1. **The gram plan is read off the parse the matcher compiles.** `Matcher::new` walks the HIR (regex-syntax's parsed form of a pattern) it is about to compile, after line terminators are stripped from it, and keeps the plan it finds. No second parse exists. The walk lives in a new module, `crates/vfs-core/src/gram_plan.rs`. The binding's `ContentMatcher` gains `gram_plan()`, which returns `None` for a pattern with no gram to require, or a list of branches, each a sorted list of packed grams: a file must hold every gram of at least one branch. `src/vfs/models/code_grams.py` gains `gram_query(plan)`, which turns that answer into the `GramQuery` the index ladder already reads. `build_code_gram_query`, its `sre` walk and the separate fixed-string branch are deleted: an escaped fixed string is a literal in the HIR and takes the same walk. The database `grep` reads the plan from the matcher it compiled (`grep.py:209`), so the word wrap and the case mode the matcher saw are the ones the plan saw. Reason: two parsers of one pattern can be made to agree only by testing, and one parse agrees by construction. The HIR already lowers case-insensitivity to classes, from the call's mode and from an inline `(?i)` alike ([round 2's dump](../2026-11-21-grep-query-planner/reviews/round-2.md)).
2. **The walk's rule for each node.** A literal is its text, folded by decision 4, and joins the text on either side. A class is enumerated when it holds at most `MAX_CLASS_MEMBERS` times the largest orbit's size in code points, 8 times 4; its members are folded and deduplicated. One folded member joins as a literal does, which is how a case-insensitive letter becomes plain text again. Two to `MAX_CLASS_MEMBERS` members fork one variant each. More, or a class not enumerated, breaks adjacency and requires nothing. A byte class is read the same way when every member is ASCII, and breaks otherwise. A look-around assertion of the HIR (`^`, `$`, `\b`, `\<`, `\>` and their kin) adds no text and keeps adjacency: in any match the text on its two sides is adjacent. A repetition whose minimum is 0 breaks; one whose minimum is 1 or more gives its body's variants with adjacency broken on both sides. A capture group is its body. A concatenation is the product of its parts, and a part that would take the product past `MAX_VARIANT_WIDTH`, 64, breaks instead. An alternation is the union of its arms, and breaks when the union passes 64. An empty node keeps adjacency. A literal that is not UTF-8 breaks. Each run of text is newline-normalized as a body is, then cut into grams; a variant with no gram makes the whole plan `None`. These are the rules of today's walk (`code_grams.py:328-406`), moved to the HIR, with the two caps at their present values. The caps move to the crate with the walk, and Python reads them through the seam where it still names them. Reason: the rules are sound as they stand, and the defect is the parse beneath them.
3. **The language gate is left as it is.** It still parses with `sre`, and it still refuses what it refuses today. After decision 1 its reading of a pattern decides only whether the pattern is admitted, never which files come back. What it gets wrong is written as a spec of its own: [the gate draft](../2026-12-03-the-grep-gate-reads-a-pattern-with-the-matchers-parser/spec.md). Reason: moving the gate to the HIR widens the admitted language, which is a change to the verb's contract and not a repair of lost rows.
4. **The gram index folds through one table, generated from the matcher's own case tables.** The table maps a code point to its orbit's image. An orbit is what regex-syntax's `ClassUnicode::case_fold_simple` returns for a class of one code point. The image is the orbit's least code point, except that an orbit holding an ASCII letter folds to that letter's lower case. Run, p03, on regex-syntax 0.8.11: 2,938 code points lie in 1,454 orbits of more than one, the table has 1,484 entries, the largest orbit holds 4, every member of an orbit has the same image, and no image is longer in UTF-8 than its source. So a folded body is never longer than the body. The table is a generated file, `crates/vfs-core/src/gram_fold_table.rs`, written by a cargo example, `crates/vfs-core/examples/gen_gram_fold.rs`, from the regex-syntax the crate links. It holds the entries, the largest orbit's size, and a digest of the entries: 16 hexadecimal digits of FNV-1a over them. The fold itself is `gram_fold(bytes) -> bytes` in a new `crates/vfs-core/src/gram_fold.rs`: ASCII letters are lowered without a lookup, any other code point is looked up, and a byte sequence that is not a code point passes through unchanged, so a body with a lone surrogate folds as it does today. `folded_bytes` (`code_grams.py:167`) becomes that function over `normalize_content`, and every reader of the gram stream goes through it. No file under `src/vfs/` folds a gram stream with `str.casefold`. Reason: the invariant the index needs is that two code points the matcher equates fold to one key, and a table made from the matcher's tables holds it by construction. A checked-in table costs nothing at start, and a test (below) fails when the linked regex-syntax no longer agrees with it. Precedent: the search tokenizer's table, generated and frozen the same way (`lexical_tables.rs:1-6`).
5. **The gram stream stops folding what the matcher does not equate.** The Turkic pre-fold and full casefolding leave the gram stream: `İ` no longer folds to `i`, `ß` no longer to `ss`, `ﬁ` no longer to `fi`. The matcher equates none of these. `fold_content` (`code_grams.py:100`) keeps its body and moves to `src/vfs/models/lexical.py`: it is the search tokenizer's fold (`lexical.rs:157-158`), and its other readers are the search preview (`src/vfs/results/preview.py:161`, `:177`, `:234`) and the tokenizer's test oracle. Reason: a fold that merges more than the matcher is sound and only costs precision, but one fold owned by two verbs is how the gram stream came to follow Python's tables.
6. **The fingerprint carries the table.** The options string's `fold=nl+turkic-i+casefold` (`indexing.py:146`) becomes `fold=nl+` followed by the table's digest, read through the seam. `INDEX_FORMAT_VERSION` stays 4, and the comment above it (`indexing.py:106-107`) no longer lists the fold among the changes that need a bump by hand. `index_options_hash()` is computed once in a process and kept, since a `grep` now reads it on every call. Reason: a version label has to be remembered at each upgrade, and a digest of the table changes exactly when the table does.
7. **A `grep` refuses an index built under other options, until it is rebuilt. Decided 2026-12-03.** The statement that reads the live generations (`indexing.py:476-484`) also selects each one's format version and options hash. `live_set` returns the generations and whether every one of them carries the running code's fingerprint. When one does not, a `grep` on the index side returns no row and one error: `unavailable`, not retryable, with the detail `refresh` gives today, "the published index was built under other index options (a format, gram-option or chunk-generation change); run rebuild", from one shared constructor. The refusal comes after a pattern is refused as `invalid` or as unindexable, and before any posting is read. A `grep` that reads no index (an inverted match, or a pattern with no gram under `allow_scan`) is served. A store with no published index is served from the scan side, as today. `rebuild` clears the refusal when it publishes. The answer does not vary with the caller and names no row. Reason for refusing over serving every row from the scan side: the scan side stops at 25,000 files (`src/vfs/storage/backends/database/scope.py:78`), so on a large store it would return a truncated answer for as long as the old index stands, and an answer that says "rebuild" is the one an operator can act on.
8. **Two landings, in this order.** The first is decisions 4 to 7: the fold, the fingerprint and the refusal. In it the `sre` walk stays and folds through the new table, which is sound: the walk folds every literal, and the new fold merges every pair the matcher equates. It ends the loss of rows to case. The second is decisions 1 and 2: the plan from the HIR. It ends the loss of rows to the second parser. Each landing leaves the tree green. Reason: the HIR's literals are unfolded text, so the walk in the crate needs the fold in the crate first.

## Cost

- **Per verb call.** A `grep` adds no statement. The fingerprint rides the one statement that already reads the generations: two more columns on one row for the base and one for each partial pass since the last rebuild, at most 96 rows on a day of passes every 15 minutes. The walk runs once per call, over the pattern and not the corpus, and is bounded by 64 variants at every step.
- **Per index visit.** The fold is one pass over a body: no lookup for ASCII, a binary search of 1,484 entries for any other code point, and one output buffer the size of the input. A body is copied twice on its way to the gram builder today (the casefold and the encode) and twice after (the encode and the fold). At 11,000,000 visits a day the path gains no allocation and no statement.
- **Per corpus.** A release that changes the table or any other index option is one rebuild, 10,000,000 file visits, the rebuild the deployment runs once a day anyway. From the first call of the upgraded process until that rebuild publishes, every `grep` on the index side is refused. Reads, lists, globs, searches, writes and the greps that read no index are served. This window is the price of decision 7. The table changes at most with a vfs release that moves regex-syntax to tables of a new Unicode version; Unicode publishes about one version a year.
- **Per lock.** None is taken or held longer.

## Left as it is

- The matcher, and what it matches.
- The language gate, by decision 3.
- `search`: its tokenizer, its fold, and what it does with an index built under other options. The last is choice 4.
- The schema. No table or column is added, and the schema format version does not move.
- The generations table's fingerprint as one pair for both indexes. That is choice 3.

## Tests

Each is written and seen failing before the code that passes it. None reads a clock.

Landing 1, the fold:

- `crates/vfs-core/src/gram_fold.rs`, `tests::the_table_is_the_matchers_orbits_at_every_code_point`. For every Unicode scalar value, the orbit regex-syntax returns is computed again and every member's image under the checked-in table is the same code point. It also checks the entry count against the generated one, the largest orbit's size, the digest, and that no image is longer than its source. Run by `cargo test -p vfs-core`. It fails when regex-syntax moves to other tables and the file is not generated again.
- `tests/models/test_code_grams.py::test_every_pair_the_matcher_equates_folds_to_one_key`. For each of the table's entries, read through the seam, a case-insensitive matcher made from the source code point matches the image, and the two have the same `folded_bytes`. It counts the entries tried, 1,484 on the present tables, and 0 failures.
- `tests/models/test_code_grams.py::test_a_lone_surrogate_folds_as_its_bytes`. A body holding a lone surrogate between two cased letters folds to the same bytes with the letters lowered.
- `tests/lint/test_code_shape.py::test_no_gram_stream_is_folded_by_the_interpreter`. `casefold` is called in no file under `src/vfs/` but `src/vfs/models/lexical.py`.
- `tests/storage/database/test_grep.py::test_a_letter_pair_the_matcher_equates_is_found_through_the_index`. The 4 case patterns of p01, on a rebuilt store, each return from the directory the files they return in hand: 0 files lost of the 5 that match. On SQLite, and on the Postgres leg.
- `tests/storage/database/test_indexing.py::test_the_fingerprint_changes_with_the_fold_table`. With the seam's digest replaced, `index_options_hash()` is another string.
- `tests/storage/database/test_grep.py::test_a_grep_refuses_an_index_built_under_other_options`. On a rebuilt store of 5 files with the stored options hash changed: an index-side `grep` returns 0 rows and 1 error, `unavailable`, not retryable, whose detail ends "run rebuild"; an inverted `grep` over the same scope is served with no error; after `rebuild` the first `grep` returns its 5 rows and no error. The same with the format version changed. The same for the system actor, a named caller and an anonymous one. On SQLite, and on the Postgres leg.
- `tests/storage/database/test_grep.py::test_the_fingerprint_costs_a_grep_no_statement`. An index-side `grep` on a fresh index issues 1 statement that names the generations table, and the count of all its statements is the count on `dev`, printed again before the change.
- `tests/storage/database/test_refresh.py`: the tests of `refresh`'s refusal stand unchanged, now through the shared constructor.

Landing 2, the plan:

- `crates/vfs-core/src/gram_plan.rs`, one unit test for each rule of decision 2, each naming a pattern and the branches it yields, among them `\<kmalloc`, `[[:alpha:]]_count`, `x[a[bc]]y`, `(?i)kelvin`, `a{0}b`, an alternation of 65 arms and a class of 33 members.
- `tests/pattern_matching/test_gram_plan.py::test_no_plan_rules_out_a_body_its_matcher_matches`. A generator with a fixed seed makes 2,000 patterns from atoms that include POSIX classes, `\<`, `\>`, `\b{start}`, `\b{end}`, nested classes, class intersection and difference, inline flags, `\r`, alternation, repetition, and letters from orbits of 2, 3 and 4. Each admitted pattern is tried in both case modes against 30 generated bodies. For each body the matcher matches, the body's folded grams satisfy the plan. It asserts 0 violations, and floors on the patterns admitted and the bodies matched, set from the first run, so that it cannot pass by trying nothing.
- `tests/storage/database/test_grep.py::test_a_pattern_the_two_parsers_read_apart_is_found_through_the_index`. The 6 syntax patterns of p01 that lose a row on `dev` each return from the directory the file they return in hand. On SQLite, and on the Postgres leg.
- `tests/models/test_code_grams.py`: the tests that pin a plan today are kept, through `gram_query` over the matcher's plan. An expectation changes only where it rested on the old fold, and each such change is named in the landing's commit.
- `tests/lint/test_code_shape.py::test_the_gram_plan_has_one_parser`. `src/vfs/models/code_grams.py` imports nothing from `re`.

## Scope

In: `crates/vfs-core/src/verify.rs`, the new `gram_plan.rs`, `gram_fold.rs` and `gram_fold_table.rs`, the example that generates the table, and the binding in `crates/vfs-core/src/python.rs`; `src/vfs/models/code_grams.py` and its docstring, which still names Python `re` as the matcher; `src/vfs/models/lexical.py`, which receives `fold_content`; `src/vfs/results/preview.py`'s import; `src/vfs/pattern_matching/grep.py`, for the matcher's `gram_plan`; `src/vfs/storage/backends/database/grep.py`, `indexing.py` and `search.py`, the last for the new return of `live_set` alone; the test oracles that read the moved names.

Out: the language gate, which is [a draft of its own](../2026-12-03-the-grep-gate-reads-a-pattern-with-the-matchers-parser/spec.md). The grep planner and its case-exact literals, which stay with [the planner's spec](../2026-11-21-grep-query-planner/spec.md). The search preview's fold, which still calls the interpreter's `casefold` while the tokenizer reads a frozen table: seen, not measured, and not this spec's.

## What the docs must say

- `grep`'s docstring: a `grep` over an index built by another version of vfs is refused as `unavailable` until `rebuild` has run.
- `rebuild`'s docstring: it is run after an upgrade of vfs that changes how the index is built, and what is refused until it has.
- [Take vfs to production](../../documentation/how-to/take-vfs-to-production.md): after upgrading vfs, run `rebuild`; until it publishes, a `grep` that reads the index answers `unavailable`.
- The notes of any release whose table digest or index options differ from the release before: "rebuild after upgrading".
- `code_grams.py`'s module docstring: the matcher is the regex crate, the fold is the matcher's simple case orbits, and the plan is the matcher's own.

## Earlier decisions this reverses

- This spec's own decision 2 of 2026-11-21, that the gate refuses the diverging constructs until the plan moves to the HIR. Decided 2026-12-03: the full fix is built and nothing is refused in the meantime.
- This spec's own decision 4 of 2026-11-21, that a stale index is served from the scan side. Decided 2026-12-03: it is refused until rebuilt.
- The gram stream's fold as "Turkic-i-folded, casefolded" (`code_grams.py:38-56`), which was right for a matcher that was Python `re` and is not right for the regex crate.

## Not checked

- Postgres. Both defects are in Python and Rust and in no statement, so they are expected there unchanged, but no probe ran on the Postgres leg.
- How long a rebuild of 10,000,000 files takes, and so how long the window of decision 7 is.
- Which Unicode versions changed a case pair. The claim made is only that the table can change no more often than regex-syntax's tables do.
- The 54 pairs of the review's scan were not counted again. The 4 patterns of its end-to-end script were run again, and all 4 lose a row on `dev`.
- How many expectations in `tests/models/test_code_grams.py` rest on the old fold.
- How often real callers write `\<` or `[[:alpha:]]`. Agents trained on GNU grep write both readily; no use was measured.
- The fold's speed. The cost section counts copies and lookups and no time.
- Python 3.14. The fold's drift with the interpreter is taken from the review and was not run again.

## Choices to confirm

1. **Nothing is refused while the full fix is built.** Ruled 2026-12-03: full fix only.
2. **A `grep` over an index built under other options is refused until rebuilt.** Ruled 2026-12-03. The cost is the window in the Cost section: after such an upgrade, index-side greps answer `unavailable` until the rebuild publishes.
3. **One fingerprint for both indexes.** A change that touches only search's side, a chunker generation or a tokenizer option, also makes `grep` refuse. The other side is a fingerprint for the gram index alone, in a column of its own, which is a schema format change. Side taken: one fingerprint. A `refresh` is already refused on any difference, so a rebuild is due in either case, and the column can be added later without undoing anything.
4. **Whether `search` refuses too.** `search` reads the same index and compares nothing (p02). A tokenizer or chunker built under other options can lose results the same way. Side taken: `search` is left as it is, since its refusal is a change to another verb. It is the same few lines and one more test in landing 1 if ruled in.
5. **The table is a generated file, not built at first use.** Building it at first use takes 0.09 seconds once in a process (p03) and needs no file. Side taken: the file, so that a change of table is a visible diff and the digest is a constant.

## One line

The index is planned and folded by the parse and the case tables the matcher itself uses, and an index built any other way is refused until rebuilt, so no file the matcher would return is ever ruled out first.
