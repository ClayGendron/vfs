# Spec review: Search and grep agree over rows in hand

Reviewed: [the spec](../spec.md), at `dev` `bd9bc4d1`, on the branch `search-and-grep-agree-over-rows-in-hand`, by a reader that did not write it. Read with it: [the spec of the filters over rows in hand](../../2026-11-17-search-applies-its-file-filters-to-rows-in-hand/spec.md), the merge of pull request 25 (`0092d641`, with its source change `1fd65837`), [the deletes spec](../../2026-11-24-a-deleted-row-gives-up-its-path/spec.md) decisions 16 and 17 on `dev` and on the open branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`, [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the constitution](../../../context/standards/constitution.md), [AGENTS.md](../../../AGENTS.md), and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict. The two entries under the spec's Choices to confirm arrived ruled as recommended: `grep` leaves out head rows, and `grep` searches a deleted row. Probes run: four scripts, kept outside the repository under the session's scratch directory in `agree-probes/`. `p1_claims.py` ran each claim of The problem through the kernel over the in-memory storage. `p2_trash.py` handed rows of the trash view, of the root and of a mount at `/m`, back to `read`, `stat`, `grep` and `search`. `p3_scale.py` counted the statements of a `search` and a `grep` over 1,000, 2,000, 4,000, 8,000 and 10,000 rows in hand, the binds and pattern terms of each statement, and the profiled calls of the two heaviest steps. `p4_dirs.py` handed an ordinary directory row and a missing row, each without a kind, to `grep` and `search`. Not reached: Postgres (no leg was run), and the corpus shape of the reference deployment (each count was taken with the corpus equal to the rows handed).

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does the spec rest on anything not on `dev`, is any part already built on `dev`, and does building it need a caller-visible choice the spec does not record?** Yes to all three. Decision 2 is the deletes spec's decision 17, which is not on `dev` and is built on an open branch (H1). The brace expansion of decision 1 is built on `dev` (M1). Decision 3 leaves out head rows only, and an ordinary directory row and a missing row still differ between the two verbs, which the parity test of the Tests section would have to decide (H2).

## Decisions, one line each

1. Decision 1, the kernel expands brace patterns for `search` and refuses an unparsable pattern once: half built. EXECUTED, `p1`: `search("alpha", globs=("*.{md,rst}",))` with no `observations` returns `/y.md`, `/z.rst` and `/m/w.md`, the same rows as `grep`. EXECUTED: `search("alpha", globs=("{a",))` over two mounts answers 2 `invalid` records, one with source `/` and one with `/m`, where `grep` answers 1. READ: `grep` expands both channels in the kernel before any route (`src/vfs/base.py:1579-1583`); `search` does so only with `observations` (`base.py:1684-1689`) and passes the raw channels to the fan-out otherwise (`base.py:1706-1715`).
2. Decision 2, `grep` over a held trash row searches the deleted body "as `read` of the same row returns it": does not hold on `dev`. EXECUTED, `p2`: a row of `glob("/.vfs/trash/**")` reports its own path `/gone.txt` with `deleted_at` set; handed back, `read`, `stat` and `grep` each answer `not_found` at `/gone.txt`, and `search` answers no row and no record. EXECUTED: `read(path="/.vfs/trash/gone.txt")` and `grep(paths=("/.vfs/trash/gone.txt",))` find the body. READ: the deletes spec's decision 17 makes a row of the trash view report `/.vfs/trash/<its own path>` and says "Handed to `read`, `stat` or `grep`, a trash-view row is read through the trash view"; its decision 16 puts this in its second landing. READ: `name_generation` occurs nowhere in `src/` at `bd9bc4d1`; the open branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` changes `src/vfs/base.py`, `search.py`, `grep.py`, `reads.py` and `tests/storage/database/test_search.py`, and carries code reviews of its three landings.
3. Decision 3, `grep` leaves out head rows as `search` does: holds for head rows. EXECUTED, `p1`: a lone `/`, `/m` or `/.vfs/trash` without a kind fails `grep` with `wrong_kind`, and `search` answers empty with no record; a head row that carries its kind is already skipped by `grep` (`glob("/*")` handed back, 3 rows, no record), by `src/vfs/chain.py:146`. It does not reach the other rows `search` leaves out: H2.
4. Decision 4, the 10,000-row search is profiled and "the work that grows faster than the batch is found and fixed": leaves the fix to the build (H3). Its premise is understated. EXECUTED, `p3`: over 10,000 rows in hand, every one of which holds the query's term, `search` answered 0 rows and one `truncated` warning, once, on a shared four-core machine; `grep` over the same rows answered 10,000 rows in 8 statements.

## Acceptance criteria, countable as written

1. "A parity test runs `grep` and `search` over the same held rows and patterns": not countable as written. It names no file and no node, no set of rows, and no count; and what it compares is undecided for an ordinary directory row and a missing row (H2).
2. "A counted test pins the statements of a 10,000-row search": not countable as written. It names no file, no node and no number, and the statement count today grows with the batch by design, one per 200 arms (H3).

## The tests and the scope

- Scope: not one pull request as written. Decision 2 is a part of another spec's landing; decisions 1, 3 and 4 touch the kernel (`src/vfs/base.py`, at its size entry) and the database storage's search over rows in hand (`src/vfs/storage/backends/database/search.py`).
- Tests: no test pins rights. No test names the Postgres leg.
- Depends on: pull requests 15 and 25, merged on `dev` (READ: `c4893d19`, `0092d641`). The deletes spec, fit to build on `dev` and built on an open branch, is not named (H1).

## Scale and the production posture

- EXECUTED, `p3`, the corpus equal to the rows handed: a `search` over N rows in hand issues 17, 22, 32 and 59 statements for N of 1,000, 2,000, 4,000 and 10,000. READ: each row becomes one escaped glob arm (`src/vfs/storage/backends/database/search.py:291-295`). Past the channel's fan of 200 arms the allow-list is void, and the scan issues one statement for each 200 arms, each with 400 `GLOB` terms and 1,206 binds, over every row of the entries table. INFERRED: the scan's work is the rows handed times the corpus, which rides the per-verb-call multiplier against 10,000,000 files at the reference deployment.
- EXECUTED, `p3`, profiled: the one call of `GlobSet.judge` and the statements' execution each grew about twelve times when N grew four times, from 2,000 to 8,000. INFERRED: the gates judge each candidate against all N arms.
- READ: the kernel's rights read of the batch's prefixes is chunked (`src/vfs/storage/backends/database/labels.py:143`). EXECUTED: it held 10,052 binds at 10,000 rows, inside every engine's cap.
- `grep` over rows in hand: EXECUTED, 8 statements at 1,000, 4,000 and 10,000 rows; its content read goes through `read` with `observations`, which is bounded by the membership budget.

## Constitution and AGENTS.md checks

- Primitives: Entry (rows in hand) and Candidate (which rows a verb may rank or match). No sixth thing.
- Articles touched: Article 1.3, a path reaches its Entry. A held trash row does not reach its Entry on `dev` (EXECUTED, `p2`), and the deletes spec's decision 17 is the change that makes it do so. Article 4, one contract on every backend: no Postgres leg named. Article 5, cost is part of the contract: H3.
- Posture: a read over rows in hand must cost in proportion to the rows handed, never to the corpus; today's `search` does not (H3). No numpy, no designed cap, counts and never clocks: the spec's figures of 8 to 9 seconds were read off a clock, which it says.

## Premortem

1. Decision 2 is built here and again by the deletes spec's second landing, the two disagree on how a held trash row is recognized (here by `deleted_at` on a row that carries its own path, there by its trash path), and the merge breaks one of them. H1.
2. The parity test is written over head rows and trash rows, passes, and a caller who hands `grep` a directory row from `ls` without its kind still gets `wrong_kind` where `search` answers; the outcome wanted is not met. H2.
3. Decision 4 is built as a profile and a pin of today's statement count, which grows with the batch and with the corpus, and a 10,000-row `search` still answers empty with a warning. H3.

## Findings, most severe first

1. **H1. Decision 2 is another spec's decision, unbuilt on `dev` and in flight on an open branch** ([Decisions](../spec.md#decisions)): the deletes spec's decision 17 already decides that a trash-view row reports its trash path and that `grep` reads a handed trash row through the trash view, in its second landing, built on `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`; on `dev` a held trash row carries its own path and `read` of it is `not_found`, so the decision's premise is false. Consequence if built: a second way to address a held trash row, decided here without a record (by `deleted_at` on a row whose path is live), that the deletes spec's landing reverses. Fix text: "Decision 2 is built by the deletes spec's decision 17 in its second landing. This spec adds only the parity rows for a trash-view row, once that landing is on `dev`."
2. **H2. Decision 3 leaves a caller-visible difference the parity test must decide** ([Decisions](../spec.md#decisions), [Tests](../spec.md#tests)): an ordinary directory row without a kind fails `grep` with `wrong_kind`, and a missing row fails it with `not_found`, where `search` leaves each out with no record (EXECUTED, `p4`; READ, the `search` docstring at `base.py:1655-1661`). Consequence if built: either the parity test leaves these rows out and the outcome wanted is not met, or the build decides in silence whether `grep` stops reporting a missing row. Fix text: a decision on each of the two rows, with the option not taken and its cost, or a cut that names them as left as they are and where they are decided.
3. **H3. Decision 4 leaves the fix to the build** ([Decisions](../spec.md#decisions)): "found and fixed" decides nothing, and the cause is now known: rows in hand reach the storage as one glob arm each, so a batch past 200 rows scans the whole entries table once for each 200 rows and judges each candidate against every arm. Consequence if built: the build invents the storage's admission of rows in hand. Fix text: "A storage admits rows in hand by their paths, as a membership chunked by the membership budget, and never as glob arms. The gates judge a held row by its path's presence in that set. A search over N rows in hand then reads at most the rows at those paths, in one statement for each membership chunk."
4. **M1. Decision 1 is half built** ([The problem](../spec.md#the-problem)): a brace pattern already matches in `search` without `observations` (EXECUTED, `p1`). Closes with: The problem and decision 1 narrowed to the refusal given once for each mount, with the count from `p1`.
5. **M2. The figures of the fourth problem are stale** ([The problem](../spec.md#the-problem)): the 10,000-row search no longer answers near its budget; it answered 0 rows and one `truncated` warning. Closes with: the counts of `p3` in The problem, and the clock reading marked as one reading on a shared machine.
6. **L1. Builds on omits the deletes spec.** Fix text: "The deletes spec, `agents/2026-11-24-a-deleted-row-gives-up-its-path/spec.md`, decisions 16 and 17: fit to build on `dev`, and built on the open branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`."
7. **L2. No rights test and no Postgres leg.** Fix text: "A row the caller may not read is never matched or ranked, and is disclosed by no count, record or refusal; a test pins it for the system actor, a named caller and anonymous. The storage tests run on the Postgres leg."

## Checked and found clean

The four problems were each run (EXECUTED, `p1` to `p4`). The rule that a head row is left out by `search` holds as pull request 25 left it (`search.py:169-170`, `:291-294`). `grep` over rows in hand is bounded by the rows handed (EXECUTED, 8 statements at every size). The kernel's rights read over a batch is chunked (READ, `labels.py:143`). Scope out, ranking: holds. No documentation page under `documentation/` describes what `grep` does with rows in hand, head rows or deleted rows (EXECUTED, a search of the tree).

## Disposition

1. H1: fixed: decision 2 is withdrawn from this spec as the deletes spec's decision 17, second landing; the trash-view parity rows wait for that landing. READ, confirmed.
2. H2: fixed: the spec now names the ordinary directory row and the missing row, takes a side on each under Choices to confirm, and states that the build waits for their ruling. READ, confirmed.
3. H3: fixed: decision 4 now says a storage admits rows in hand by path membership chunked by the membership budget, and the gates judge by that set. READ, confirmed.
4. M1: fixed: decision 1 is narrowed to one refusal before any mount is called, and the brace expansion is recorded as built. READ, confirmed.
5. M2: fixed: The problem carries the counts of `p3` and the one reading of the clock. READ, confirmed.
6. L1: fixed: Builds on names the deletes spec and its branch. READ, confirmed.
7. L2: fixed: Tests names the rights test and the Postgres leg. READ, confirmed.

## Verdict

Not yet: H1, H2 and H3. On `bd9bc4d1`.

2026-12-04, re-read on the amended draft over `bd9bc4d1`: Not yet: the two choices H2 named change what a caller sees and are not ruled. The deletes spec's second landing, which the trash-view rows wait for, does not by itself hold the verdict.
