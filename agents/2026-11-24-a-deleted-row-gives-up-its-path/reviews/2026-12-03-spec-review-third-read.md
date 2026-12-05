# Spec review, third read: A deleted row gives up its name, and destroy acts only on what is deleted

Reviewed: [the spec](../spec.md), at commit `53f03484` on the branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`, by the reviewer of [the second read](2026-12-03-spec-review-second-read.md); not the author. Read: the whole of `git diff 194f923c 53f03484 -- agents/2026-11-24-a-deleted-row-gives-up-its-path/spec.md`, which is the answers to N-M1, N-L1 and N-L2 and nothing else. `git diff --stat 194f923c 53f03484 -- src tests crates` is empty. Every fact of `src/` and `tests/` below was read with `git show 53f03484:<path>`, since the working tree is being built in. The test suite was not run. Each claim is marked EXECUTED, READ or INFERRED. One scratch model, `v07_chunk_bound.py`, is outside the repository, under the session's scratch directory in `review/`. No Postgres server was available.

The three findings of the second read are closed. Nothing High or Medium stands. Two write-ins are new, and one of them corrects a figure the second read's own fix text gave.

## The three findings of the second read

- **N-M1, closed.** Decision 8's new last paragraph decides the side: a relabel chunk is cut at a path, holds at most `relabel_rows` rows and the deleted rows that share its points and its boundary path, and the docstrings say so and name a cut inside a path as the direction, with a reason. "Cost" gains "A posture change's chunk", and "Per lock" now says one lock is held longer. Landing 2 gains `test_a_relabel_chunk_passes_its_cap_only_by_rows_that_share_a_path`, counted, on SQLite and on the Postgres leg. The Scope names the docstrings of `labels.py` and `dialects.py` and the docs gate. Choice 18 holds the side for a ruling. READ at `53f03484`: `dialects.py:80` is `RELABEL_ROWS: Final = 50_000`, `:226-232` is the cap's reason, `labels.py:433-448` is `_boundary` and `:544-549` is `_batched` with "plus one per edge point". The second read cited the constant at `:78`; `:80` is right.
- **N-L1, closed.** Landing 3's Tests say one test reads the word `already` and the new text keeps it. READ: `tests/kernel_store/test_sweep.py:299` is `pytest.raises(ValueError, match="already")`.
- **N-L2, closed.** The paragraph under the title and "Not checked" say the answers were read again at `194f923c`, and name the second read's file.

## What the edit broke

Nothing. Decision 8 is of the second landing by decision 16, and the new test sits there, which is the landing where two rows first share a path. "A posture change's chunk" is the last paragraph of "Cost", as "Per lock" says. Choice 18 is buildable: it changes no statement, and it contradicts no landed spec. The line on the literal lookup's plan in "Not checked" matches what the second read ran.

## Findings, most severe first

**T-L1, Low. The new test's largest chunk, and the ceiling's figure, are each low by the span's edge point.** The second read's fix text gave "at most 36" and "139,998", and left out the point a walked span carries beside its range. EXECUTED, `v07_chunk_bound.py`, the boundary probe's statement on a scratch SQLite table, a directory with 20 live files of which one path holds 30 deleted rows too, cap 7, every placement of that path: the largest chunk is 37, when the path is the sixth file, and the subtree holds 51 rows with the directory's own. INFERRED: that `through` keeps the span's low point in the first chunk, read from the docstring of `_boundary`, "less the two edge points a span may add". The bound is the cap less one and the rows at the path, which is what decision 8's sentence already states in words. Fix text, test: "that one rewrites at most 37, the cap less one and the 31 rows at the path, and when the walk settles every row of the subtree carries the new label, the 30 deleted rows included". Fix text, "Cost" and choice 18: "up to 140,000 rows" in place of "up to 139,998 rows", which is 49,999 and the 90,001 rows at a name that is also live.

**T-L2, Low. "A read does not wait on it, as today" is true of Postgres and not shown of SQLite.** READ: the cap's own docstring says it is what keeps a posture change from parking "every reader and rival admin write behind one transaction" (`dialects.py:230-232`), and no journal mode is set anywhere under `src/vfs`, so a file SQLite database is in its default mode, where a reader waits out a writer's commit. INFERRED: on Postgres a plain read does not wait on a chunk's row locks. Neither engine was run. Nothing new waits; what waits today waits longer for that one chunk. Fix text: "On Postgres a plain read does not wait on it. Where a read waits out a chunk's commit today, as on a SQLite file, it waits that much longer, for that one chunk."

## Not checked

- Postgres, for anything. The model of the walk is a scratch table and the probe's statement, not the storage.
- Whether `relabel_rows` or `Relabeller` is a page of the docs site.
- The parts of the spec the diff does not touch were not read again.

## Disposition

T-L1 and T-L2 are write-ins and need no round. Choices 14, 16, 17 and 18 stand as sides taken until they are ruled on.

## Verdict

Fit to build. N-M1, N-L1 and N-L2 of the second read are closed, and the ten findings of the first read stay closed; T-L1 and T-L2 are write-ins. On `53f03484`.
