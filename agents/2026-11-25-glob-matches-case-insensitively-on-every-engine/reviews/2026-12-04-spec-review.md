# Spec review: `glob(case_mode="insensitive")` matches a case-folded filter on every engine

Reviewed: [the spec](../spec.md), at commit `bd9bc4d1` on the branch `glob-matches-case-insensitively-on-every-engine` (SHA-256 of the file beginning `511615bbc33c`), by one reader working alone in a 30-minute box. The spec says it was checked against `dev` at `27f3d24d`; `dev` has moved 128 commits since (EXECUTED, `git log --oneline 27f3d24d..HEAD | wc -l`), so every citation and every "not built" statement was re-read on this branch. Read with it: [AGENTS.md](../../../AGENTS.md), [the review template](../../templates/review.md), [the spec template](../../templates/spec.md), [how we code](../../../context/standards/how-we-code.md), [testing](../../../context/standards/testing.md), and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict. Probes run: the line counts of the three baselined modules against `tests/lint/allowlist.py:26-32` (each sits exactly at its baseline: `base.py` 3,222, `reads.py` 1,199, `backend.py` 1,565); `lower()` on Postgres 19.0 over `COLLATE "C"` and over the database default (`/tmp` scratch probe `probe_lower.py`: `lower('AÉKKſZ' COLLATE "C")` is `aÉkkſz`, `lower('İI' COLLATE "C")` is `İi`, and under the default `en_US.utf8` collation `É` lowers to `é`); the existence of `src/vfs/derived.py` (absent) and of `tests/support/contract/` (absent); the existence of every test file the Tests section names (all present). Not reached: the plan of a folded arm on Postgres, and the arithmetic of fact 9, which was not re-run.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds; the four faces, the protocol and `DatabaseStorage.glob` take no `case_mode` today (READ, `src/vfs/base.py:1395-1410`, `src/vfs/session.py:278`, `src/vfs/sync.py:485`, `src/vfs/sync_session.py:229`, `src/vfs/storage/protocol.py:310`, `src/vfs/storage/backends/database/backend.py:457-470`), and grep's row is now `src/vfs/params.py:314`, not `:298` (L1).
2. Decision 2: holds; `compile_verifier` still judges smart on the raw pattern at `src/vfs/pattern_matching/grep.py:167` (READ).
3. Decision 3: holds, on the kernel's own `regex-syntax` table (READ, `crates/vfs-core/Cargo.toml:27`).
4. Decision 4: holds; one native set per call judges admissions and exclusions (READ, `src/vfs/pattern_matching/glob.py:331-358`).
5. Decision 5: holds; the line to change is now `glob.py:452`, and a marked admission is one whose literal head is `/.vfs` (READ, `reads.py:886-895`), which matches no path outside the meta root in a sensitive call (INFERRED), so grep and search, which share `admits`, keep every verdict.
6. Decision 6: holds; the binding is `crates/vfs-core/src/python.rs:165-238` and the host seam `src/vfs/native.py:89-122` (READ).
7. Decision 7: holds; `GlobProgram::place` pushes every class to `wide_steps` at `crates/vfs-core/src/glob.rs:198-200` (READ).
8. Decision 8: holds; the key columns are bytewise and the SQLite pragma is set (READ, `dialects.py`), and Postgres's `lower()` over `COLLATE "C"` folds ASCII alone (EXECUTED, the probe above).
9. Decision 9: holds; `pattern_arm` is now `reads.py:807-850` and still carries the translation `LIKE` and the derived-extension pair that a fold can falsify (READ).
10. Decision 10: holds on both tuned engines (EXECUTED for Postgres, the probe; READ for SQLite, fact 7); the profile fact passes AGENTS.md's test, since SQLAlchemy takes no position on a column's lowering (INFERRED).
11. Decision 11: holds for its plan (no composition under a fold, root clauses through `scope_chunk`, `reads.py:720`); the withdrawal rule rests on a plan pin whose pass condition is not stated (M3).
12. Decision 12: holds as an honest profile; no index on `name` alone exists (READ, `src/vfs/models/rows.py:472-492`), so a sensitive unprefixed name arm reads its side today as well, and the folded arm costs what its sensitive twin costs.
13. Decision 13: holds; `SCHEMA_FORMAT_VERSION` is 28 at `rows.py:137`, not `:135` (L1).
14. Decision 14: holds; the folded arm's binds fit `ARM_FIXED_BINDS` (`reads.py:344`) (INFERRED).
15. Decision 15: holds; `_arms_where` is now `reads.py:1097` (READ).
16. Decision 16: holds; an anonymous caller that passes the posture check still reads through the row-level `Visibility` unless the read is whole (READ, `backend.py:1274-1298`), so a too-deep judged directory would change the refusal and never leak a row; the caseless cut keeps the refusal honest.
17. Decision 17: holds; the root probe's gates are now built at `base.py:2301` and handed to `listing.root_probes`, and the mount points unpack the filters at `listing.py:366`, not `base.py:2177` and `base.py:2171` (L1). The router composes root text into pattern text only for whole-composing roots and roots above a nested entry (READ, `src/vfs/fanout.py:159-176`, `:268-292`); the first are addressed exactly by `address_of` and decision 5, and the second are consumed by an exact bind-path cover (`_path_covers`, `fanout.py:216`), so no root folds there (INFERRED).
18. Decision 18: holds; `passes_filters` is at `tests/support/oracles/glob.py:31` (READ).
19. Decision 19: holds.
20. Decision 20: does not hold as written: it rests on fact 15's counts of 3,090, 1,164 and 1,509 lines, and each module now sits exactly at a higher baseline (M2).
21. Decision 21: holds as the pull request's gate; `scripts/docs.sh check` needs `bun`, which CI provides (INFERRED).
22. Decision 22: holds; `src/vfs/derived.py` is still absent (EXECUTED), so its test lands with whichever spec is built second.

## Acceptance criteria, countable as written

1. The kernel tests: countable, each names a verdict or `MatchCost.step_reads`.
2. The seam and pattern-layer tests: countable.
3. The faces' rows: countable, `vfs.invalid` with zero dispatches.
4. The router tests: countable, each names a row kept or dropped and a storage call count.
5. The storage units: countable; `test_a_folded_call_issues_as_many_fan_statements_as_its_sensitive_twin` counts 1 and 10 statements, and `test_the_judge_receives_only_the_rows_the_residual_keeps` counts 3 of 1,000.
6. The conformance rows: countable, except `test_the_folded_scope_fan_plan_is_index_served`, which reads "by plan operator on the path index" and names no operator that passes (M3).
7. The page row, the leak rows and the composed-glob row: countable.

## The tests and the scope

- Scope: not one pull request. The spec is a kernel change, a public argument on six signatures, a router change, a storage prefilter, a profile fact decided by a plan pin, and a composed-glob arm that waits on another spec; it holds no landings (M1).
- Depends on: the listing pages spec, built; the SQLite-and-Postgres-only spec, built; grep's `case_mode`, built; rows in hand, built; the subtree range spec, specified and not built (`descendant_filter` is still a bound `LIKE`, READ, `src/vfs/storage/backends/database/descent.py:193-207`); the conformance split, not built (`tests/support/contract/` absent, EXECUTED), so the rows go into `tests/support/storage_contract.py`, `grants_contract.py` and `cursor_contract.py`; the derivable verbs, not built.

## Scale and the production posture

- Per verb call: a folded arm with a scope root, a caseless directory deeper than `/`, or `ext=` reads an index range; one with none reads its side once, filtered by the residual on a declaring profile. That is the read a sensitive unprefixed name arm makes today, since no index serves `name` alone (READ, `rows.py:472-492`). The spec names it in decision 12 and the Cost section; a profile named honestly is not a finding.
- Statements: chunked by `arm_budget` and `scope_chunk` through `chunked()`, with no new constant; no statement grows with the batch.
- Rows held: on a declaring profile, the rows the residual keeps; on the floor or under a vacuous translation, the scope's rows, as a sensitive `**` holds today; a page holds `limit + 1` a stream.
- Per file write, per index visit, per batch, per corpus: nothing added. Per lock: none taken; a folded glob is a read and waits on no writer.

## Constitution and AGENTS.md checks

- Primitives: Candidate and Mount, composed; no sixth thing is added.
- Articles touched: Article 4, one answer on every backend, held by one native judge (decision 8).
- Posture: no unbounded statement; no numpy; no designed cap; the oracle is a test-only reference; counts, never clocks.

## Premortem

1. A root joined into pattern text folds with it and a caller's `paths=("/Repo",)` reaches `/repo`: checked, the storage's composition is bypassed under a fold (decision 11) and the router's two compositions keep the root exact (decision 17 line above); clean.
2. The build cannot fit the size lint and a baseline is raised by hand: M2.
3. The Postgres leg's plan pin is written to whatever the plan happens to be, so `folded_residual` stays declared on a plan that scans: M3.

## Findings, most severe first

1. **M1. A Large spec with no landings** (Scope): the spec carries a kernel change, six signatures, the router, the storage prefilter, a plan-pinned profile fact and a composed-glob arm as one change. Consequence if built: one pull request too large to review, or a build that stops part way with the tree red. Closes with: a Landings section whose landing 1 is the smallest change that gives a correct folded `glob` on both engines with a bounded cost, and later landings for the scope facts beside the root fan with their plan pin, and for the composed glob.
2. **M2. The size baselines are stale and full** (What the code does today, fact 15; Decisions, decision 20): `base.py`, `reads.py` and `backend.py` sit exactly at 3,222, 1,199 and 1,565 lines (EXECUTED, `wc -l`), not at 3,090, 1,164 and 1,509, so every line a landing adds there must be moved out in the same landing. Consequence if built: the lint fails, or a baseline is raised against the rule. Closes with: fact 15 restated, decision 20 saying each landing moves out what it adds, and `uv run pytest tests/lint` green with no baseline raised.
3. **M3. The plan pin names no passing operator** (Decisions, decision 11; Tests, `test_the_folded_scope_fan_plan_is_index_served`): "by plan operator on the path index" does not say which operators pass on Postgres. Consequence if built: the pin is written to the plan observed, and decision 11's withdrawal rule never fires. Closes with: the criterion naming the pass condition (every scan of the entries table in the folded scope fan's plan is an `Index Scan`, `Index Only Scan` or `Bitmap Index Scan` on the live path index, counted by operator), and the pin and the facts beside the fan moved to a later landing, since landing 1 sends no fact beside the fan.
4. **L1. Stale citations** (throughout): `dev` moved 128 commits. Fix text: the citations read `base.py:1395-1410` for `glob`, `base.py:1515` for grep's `case_mode`, `params.py:57` for `CASE_MODES` and `params.py:314` for grep's row, `session.py:278`, `sync.py:485`, `sync_session.py:229`, `protocol.py:310`, `backend.py:457-470`, `reads.py:344-358` for the bind constants, `reads.py:364-531` for `glob_rows`, `reads.py:555-573` for `composed`, `reads.py:625` for `scope_facts`, `reads.py:807-850` for `pattern_arm`, `reads.py:1097` for `_arms_where`, `glob.py:452` for the admission line, `glob.py:573` for `residuals`, `glob.py:779` for `_component_matches`, `base.py:2295` and `base.py:2301` for the glob dispatch's unpacking and gates, `listing.py:59-74` and `:366` for `PathFilters` and its reader, `rows.py:137` for `SCHEMA_FORMAT_VERSION`, and `tests/lint/allowlist.py:26-32` for the baselines.
5. **L2. A Not checked item is now checked** (Not checked, first item): Postgres's `lower()` was run. Fix text: "On Postgres 19.0, `lower()` over a `COLLATE "C"` value folds ASCII alone (`AÉKKſZ` to `aÉkkſz`, `İI` to `İi`), and over the database's `en_US.utf8` default it also lowers `É` and `İ`, which only widens the residual (EXECUTED, a scratch probe on 2026-12-04)."

## Checked and found clean

The outcome, the terms, facts 1 to 8 and 10 to 14 and 16 against the tree at the lines in L1; decisions 1 to 10 and 12 to 19 and 21 to 22; the Cost table and its multipliers; the router's two compositions under a fold (premortem 1); the anonymous refusal under a fold, which can mislabel but cannot leak because the row-level view still reads every candidate (decision 16 line above); the Choices to confirm, each naming its options and taking the side that is additive or cheaper to reverse.

## Disposition

1. M1: fixed: the spec gains a Landings section; landing 1 is the kernel fold, the argument on every face, the router's fold, the in-hand fold, the folded arm with its caseless directory and residual, root clauses in place of composition, the meta rule and the caseless anonymous cut; landing 2 is the folded facts beside the root fan with the plan pin; landing 3 is the composed glob. READ, confirmed.
2. M2: fixed: fact 15 restates the counts at 3,222, 1,199 and 1,565 with each module at its baseline, and decision 20 says each landing moves out of those modules what it adds, by moves it names, and raises no baseline. READ, confirmed.
3. M3: fixed: the plan pin's criterion names its pass condition by operator and moves to landing 2 with `folded_scope_facts`. READ, confirmed.
4. L1: fixed: the citations read as the fix text gives. READ, confirmed.
5. L2: fixed: the Not checked item is replaced by the probe's result. READ, confirmed.

## Verdict

Not yet: M1, M2, M3. On `bd9bc4d1`, SHA-256 beginning `511615bbc33c`.

2026-12-04, re-read on the amended spec committed beside this review: Fit to build: landing 1 is cut, the baselines are restated with the rule that each landing moves what it adds, and the plan pin names its pass condition in landing 2.
