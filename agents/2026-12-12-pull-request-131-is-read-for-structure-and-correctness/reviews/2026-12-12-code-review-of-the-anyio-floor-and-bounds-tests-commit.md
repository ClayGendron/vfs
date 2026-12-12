# Code review of the anyio floor and bounds tests commit

Reviewed by a fresh reviewer that did not write the change. There is no spec; the declared contract is the commit message, the docstrings and documentation the commit touches, and findings R1, R2, R3 and R5 of [the re-review of the fix commit](2026-12-12-re-review-of-the-fix-commit.md). Range `ebcf5edc..5bfc2811`, 1 commit, on branch `security/audit-2026-12-12`, to land on `dev` through pull request 131; the tree was clean at `5bfc2811` before and after the review. Re-run: the nine touched test files (1,055 passed); the six R2 modules under coverage with the six relevant test files (951 passed); `ruff check`, `ruff format --check` and `ty check` on the 14 touched Python files (all zero); the four cancel-scope tests on an `anyio` 4.15.1 overlay; nine hand mutants in a scratch copy of the tip. Not run, by ruling: the whole suite, the Postgres legs, `scripts/ci.sh`, `scripts/docs.sh check`. Method: one reviewer, lenses in order. Box: 60 minutes; it ran out after the mutation step, with the Security lens partly done (see Security). EXECUTED: run and observed; READ: the cited file was read; INFERRED: reasoning.

## Scope

`5bfc2811 Raise the anyio floor to 4.16 and test the bounded listings, histories and walks at their cuts`.

`git diff --stat ebcf5edc..5bfc2811`: 18 files, 574 insertions, 78 deletions; `src/vfs/mcp/verb_tool.py`, `src/vfs/storage/backends/database/{attempts,listings,slices}.py`, `pyproject.toml`, `uv.lock`, two pages under `documentation/`, eight test files and the new `tests/support/clocks.py` and `tests/storage/database/test_listing_bounds.py`.

No drift: `git status --porcelain` was empty at the tip.

## Acceptance criteria against evidence

R1 (the locked `anyio` changes what a cancelled call does; tests, docstring and floor state the old behaviour): met, EXECUTED. `pyproject.toml:92` and `uv.lock` read `anyio>=4.16`; the `run_out_of_reach` docstring (`attempts.py:123-132`) and `documentation/maintainers/cancellation.md` describe the served outcome on 4.16 and the loss before it (READ). The two renamed tests in `tests/storage/test_cancelled_call.py::TestACallerCancelledByATimeLimitAndByACancelScope` pass on 4.16.0 and fail on 4.15.1 (4 failed, 12 passed, EXECUTED with `uv run --no-sync --with anyio==4.15.1`), so they pin the floor.

R2 (55 added lines run by no test against the 100% gate): met for coverage, EXECUTED; met only in part for pinning, see M1. With only the touched test files, `verb_tool.py`, `schemas.py` and `serve.py` are at 100%, and the lines R2 named in `listings.py`, `history.py` and `traverse.py` are run; the lines still missed there (for example `listings.py:747`, `history.py:97`) are older lines other files run. The whole-suite 100% gate was not reached (CI's). Mutants on the new pins: the keyset cursor (live and trashed), the batch-listing wall check and both `versions` wall checks are killed; the two wall checks of the trash head survive (M1).

R3 (one SQLite test pins `NULL` for an empty body's slice): met, EXECUTED on SQLite 3.53.1 (`test_a_present_empty_body_answers_what_its_engine_answers[sqlite]` passes, answer `NULL`). The docstring's claim for 3.55 was checked on the engine alone: an interpreter in the scratch area carrying SQLite 3.55.0 answers `substr(x'',1,1) IS NULL` as 0, and 3.53.1 and 3.45.1 answer 1 (EXECUTED); the test itself was not run on 3.55. The test no longer pins the Postgres half of the docstring (L1).

R5 (residuals and wording): met for the three parts this commit takes. The how-to now says protection follows the literal and not a resolved name (READ, `documentation/how-to/expose-over-mcp.md:49`). One label form, `<verb>.<field>`: EXECUTED, `tests/mcp/test_tools.py::test_a_wire_bound_refusal_names_its_field_as_every_other_refusal_of_an_argument_does`. A limit on a non-paging call refused for the same reason at any size: EXECUTED, `tests/mcp/test_tools.py::test_a_limit_on_a_call_that_does_not_page_is_refused_as_that_whatever_its_size` (both ids). The two description bullets (`search.vector_depth`, CI red) are in the pull request description, outside the commit: not reached.

## Findings, most severe first

M1 (Tests, `test_review` survived mutant, `major` with no demonstrated failure, downgraded by verification from High). The trash head's two wall checks are pinned by no test. `src/vfs/storage/backends/database/listings.py:530-532` (the check in `_deadline_fetch`) and `listings.py:723-724` (the check at the top of `_trash_roots`) can each be replaced by `if False:` and `tests/storage/database/test_listing_bounds.py` stays green (11 passed, EXECUTED in a scratch copy of the tip), though `test_a_listing_the_wall_ends_part_way_keeps_what_it_read_and_says_it_was_cut` declares it "Guards every read of the deadline in a batch listing". The failure a later change can then make unseen: an `ls` of `/.vfs/trash` under a view and a row ceiling pages through every tombstoned root past the wall, which is the wall-time half of the `VFS-SEC-2026-0004` fix; at the reference deployment's 450,000 standing deleted rows that is many pages a call, bounded only by the row ceiling. The sweep passes because it asserts only that a cut is a subset and carries a warning, and a missing check removes a cut instead of making a wrong one; the same file kills the children-loop check (`listings.py:650-652`), so the gap is the trash head alone. The same two mutants ran against `test_listing_bounds.py`, `tests/test_offload.py`, `tests/test_deadline.py`, `tests/shell/test_programs.py` and `tests/storage/database/test_rights.py` to about 97% before a 200-second deadline with no failure; the rest of the suite was not reached. Closes: a sweep of `ls(paths=[Path("/.vfs/trash")])` for the system actor and for bob, with no ceiling and with one, asserting that some cut holds 0 rows with the wall warning and, under bob with a ceiling, that more than two cut sizes occur (cuts between pages); or a Disposition naming the test elsewhere that kills both mutants.

L1 (Tests, `test_review` low). `tests/storage/database/test_slices.py:205-208` reads the expected answer from the engine's own `substr` of the same blob, so for the data columns the engine is compared with itself, and nothing pins `slices.py:83-86`'s "A present empty body answers empty bytes on Postgres". Fix text, after `answer = await _one(storage, own)`: `if env_var is not None: assert answer == b""  # Postgres answers empty bytes, as the docstring says`.

L2 (Contract, `decay`, added at the re-read on `e408d469`). The docstring of `test_a_present_empty_body_answers_what_its_engine_answers` (`tests/storage/database/test_slices.py:188`) ends in an unfinished sentence: "Postgres answers empty bytes, and that is." Fix text: "Postgres answers empty bytes, and that answer is written here."

At the re-read on `597b69be` (`tests/test_suite_guards.py` only), no finding was ranked; the Tests ledger below says what was checked.

## Lenses

### Contract

Register: the commit message's eight claims; `VerbCall.parse` docstring (`verb_tool.py:151-160`); the comment at `verb_tool.py:112`; `run_out_of_reach` docstring (`attempts.py:104-141`); `data_slice` docstring (`slices.py:74-87`); `_deadline_fetch`, `_children_by_parent`, `_trash_roots` signatures; `cancellation.md`; `expose-over-mcp.md`; the `pyproject.toml` comment at line 91.

"A wire bound on a field its schema lacks fails by name": EXECUTED, `review131/p1_defs.py`, a table entry `ls.nope` raises `KeyError: 'nope'` from `verb_tool_definitions`; at every one of the five revisions every bound in `_WIRE_BOUNDS` lands as the schema's `maximum`, and nothing raises. The error names the field and not the verb; noted, not ranked.

"A limit on a listing call that does not page is left to the verb, which refuses it at any size": READ, `verb_tool.py:176-182`, and EXECUTED by the two parametrized ids; `tree` always pages, so `ls` with `paths` and `glob` with `max_count` are the only non-paging listing calls (READ, `verb_tool.py:171-175`).

"The listing helpers take a deadline always": READ, the three call sites of `_children_by_parent` and `_trash_roots` pass one; `ty` is at zero.

The `run_out_of_reach` docstring and the cancellation page match the executed behaviour on 4.16.0 and on 4.15.1. `anyio` is not a runtime dependency of vfs (READ, `pyproject.toml` `dependencies`), so "a caller's own anyio decides which of the two it gets" is the honest statement.

Clean: every message claim checked above; no docstring names a parameter that is gone. Not reached: the 3.55 half of the `data_slice` docstring under the test itself (engine only).

### Scale

Inventory: the commit adds no statement and no loop over batch input in `src/`; it removes two `None` branches and one guard. The new tests drive keyset pages of 5 rows over 23-, 17- and 12-row directories; the counted statement pin (`len(statements) >= (BIG + WIDE + GONE) // PAGE`) shows the cursor moves.

Clean: no statement grows with batch size; no budget is hardcoded in `src/`; `LISTING_FILL_CEILING` is lowered only by `monkeypatch` in tests. Not reached: Postgres, by ruling.

### Tests

Mutants run in a scratch copy of the tip (`review131/mut`), never in the checkout. Killed by their own file: the live keyset cursor `name >` to `>=` (2 failed); the trashed cursor `path >` to `>=` (2 failed); the children-loop wall check (1 failed); the single-file `versions` wall check (1 failed); the batch `versions` wall check (1 failed). Survived: the two trash-head wall checks (M1). Equivalent at the interface, so not findings: `collected >= row_limit` to `>` and dropping `[:row_limit]` in `_trash_roots`, both re-cut by `ls_rows`'s own `len(rows) > cap`; the first hop check in `traverse.py:309`, re-checked at `:313` before any statement.

The cancel-scope pins go red on `anyio` 4.15.1 (EXECUTED). The new clock helper never reads the runner's clock and the fixture of `test_listing_bounds.py` pins `monotonic` to 0.0; no test asserts on elapsed time. `answers_cut_at_each_read` restores a still clock in `finally`, and `monkeypatch` undoes it at teardown.

Clean: the three new MCP tests assert exact messages and kinds; the `Content-Length` test asserts 413 and two reads for both an unreadable number and non-ASCII bytes; the history tests pin order, messages and the continuation key. Gap: L1. Not reached: the mutant ledger replay (`context/standards/mutant-ledger.md`), for the box.

Re-read on `597b69be`, "Read the guard tests' child runs by their outcome counts, not by one literal line". `git show 597b69be` touches only `tests/test_suite_guards.py`: four count assertions become `_outcomes(...) == {...}` and the helper `_outcomes` is added at `:428-436`. READ, the CI log of `test (3.14)` on `3cd7347d`: the three failures are the children's last lines "4 failed, 1 passed, 4 warnings, 1 error in 9.59s", "3 passed, 2 warnings, 1 error in 0.49s" and "1 failed, 2 warnings in 0.04s", each with the guard's own outcome present, so the message's cause holds. EXECUTED, `review131/p2_outcomes.py`: `_outcomes` reads those three lines as `{failed: 4, passed: 1, error: 1}`, `{passed: 3, error: 1}` and `{failed: 1}`, reads "2 errors" and a trailing "(0:01:05)" correctly, and raises `ValueError` on a last line that is not a quiet summary ("== 1 failed in 0.1s ==", "no tests ran", empty output), so a child that ends any other way turns the test red rather than passing it.

Strength of each changed pin: exact equality of the counts is stricter than the old substrings, which also matched "14 failed, 1 passed, 1 error" or a line with an extra outcome kind; a hung test that did not fail alone, a read-then-write that did not error at teardown, or a gate left shut that adds an error each change the counts and go red. The text assertions beside them (the crash line, the teardown error's name and message, the dumped stacks) are unchanged. One check is dropped: the gate test no longer asserts that the word " error" appears nowhere in the child's output, only that no error is counted. EXECUTED in the scratch copy at `597b69be`: with `thread_gate`'s `gate.set()` removed from `tests/conftest.py`, the gate test did not finish within a 200-second deadline (the child waits on the shut gate until the 300-second `RUN_BACKSTOP_SECONDS`, whose `TimeoutExpired` fails the test, INFERRED from `_run_child` at `:423-425`); the copy was restored from a backup and compared identical, and no child process was left. No way was found for a shut gate to print " error" without a counted error, so the dropped check is noted and not ranked.

EXECUTED at `597b69be`: the four changed guard tests pass on Python 3.13 (4 passed, 16 deselected); `ruff check`, `ruff format --check` and `ty check` on the file are zero. Not reached: Python 3.14 (CI's), the reads-then-writes and hang guards under a mutation of their own hooks (the counts and text assertions were read instead).

### Ownership

Layer map: `vfs.mcp.verb_tool` under `vfs.mcp` on rung 24; `vfs.storage.backends.database.attempts`, `listings` and `slices` under `vfs.storage.backends` on rung 11; adds no import to any module of `src/vfs`; ladder unchanged.

Size: `src/vfs/mcp/verb_tool.py` 249 to 249, `src/vfs/storage/backends/database/attempts.py` 244 to 245, `src/vfs/storage/backends/database/listings.py` 764 to 762, `src/vfs/storage/backends/database/slices.py` 195 to 196; allowlist unchanged.

`LateClock` replaces `_CountedClock` in `test_addressing.py` and now has one home, `tests/support/clocks.py`, which `test_listing_bounds.py`, `test_history.py` and `test_traverse.py` share: a duplication removed. The `_WIRE_BOUNDS` table stays the one source both the schema and the parser read.

Clean: no logic moved between layers. Not reached: neighbours of `listings.py` beyond the helpers read.

### Adversarial

Charters run: the definitions builder at every revision and with a bad table entry (`p1_defs.py`, held); the cancel-scope behaviour across the floor (held on 4.16.0, the loss on 4.15.1, as documented); the wall's checks by deletion (M1); the empty-body slice across SQLite versions (held, engine level).

Not reached: a 10,000-entry batch through the changed paths (the commit changes no batch path); concurrent callers; Postgres.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder, no artifacts; the skill was read at the re-read on `e408d469` (the first box ended before it), with its execution-safety rules and its severity anchors; target code ran only in the scratch copy under `review131/`, against SQLite files in temporary directories, with no network and no live service.

Blocks read: `ATTACK-CLASSES.md` "Resource and file handling", "Business logic", "Chained vulnerabilities and trust boundaries" and "Obvious things"; `AI-AND-LLM.md` "Tool and action attack classes" and "MCP and sub-agent trust classes". "Injection", "Access control" and "Cryptography and secrets" were not read: the diff adds no SQL builder, no pattern compiler, no rights check and no secret handling.

Boundaries the diff touches: an MCP caller (lower trust) supplies a `limit` on a non-paging listing call, which no longer meets the wire bound in `VerbCall.parse` and reaches the verb (sink: the listing statement); an MCP caller supplies a write entry and a `Content-Length` header (tests only; sink: entry measurement and the body reader); a network peer reaches the HTTP server by a host name (documentation only; control: DNS-rebinding protection; sink: the verb tools); any caller drives `ls`, `versions` or `traverse` long (resource exhaustion; control: the wall-time budget; tests only).

Record 1, rejected: an oversized `limit` reaching the verb unclamped ("Tool-schema and dispatcher disagreement"). The schema advertises `maximum` 32,768 on `ls.limit` while a batch `ls` refuses any `limit`; the handler is stricter than the schema, never looser, and it refuses before any statement (EXECUTED, `test_a_limit_on_a_call_that_does_not_page_is_refused_as_that_whatever_its_size`, both ids).

Record 2, rejected: a `KeyError` from `verb_tool_definitions` as a denial of service. It is raised only by a `_WIRE_BOUNDS` entry for a field the verb's schema lacks, an edit of the server's own table and never caller input; the builder runs on each tool listing (`src/vfs/mcp/serve.py:757`), so such an edit would fail every listing, and `test_non_pageable_verb_schemas_and_dispatch_enforce_wire_ceilings` runs the builder in the suite (EXECUTED, `p1_defs.py`: all five revisions build).

Record 3, rejected at `e408d469` (needs_validation at `5bfc2811`): the wall-time budget on the trash head is now held by tests as well as code ("Unbounded delegated action loops", resource exhaustion); both deletion mutants fail `test_listing_bounds.py` (EXECUTED; see Disposition).

Record 4, rejected: a `Content-Length` that is not a number lifting the body bound. The middleware answers 413 after two reads of a 240-byte body over a 128-byte bound, for `many` and for a non-ASCII byte (EXECUTED, `test_a_content_length_that_is_no_number_leaves_the_body_bounded_as_it_streams`).

Record 5, rejected as a finding of this commit: a host name that resolves to loopback gets no DNS-rebinding protection ("SSRF ... DNS rebinding"). The behaviour predates the commit; the commit only documents it, and the how-to now tells the operator to bind by the literal (READ, `documentation/how-to/expose-over-mcp.md:49`). A check that follows the resolved address would close it in code; that is a change of behaviour outside this commit.

"Obvious things" over the diff: no secret, credential or debug switch added; the `anyio` floor rises and the lock already held 4.16.0, so no package enters the lock (READ, `uv.lock` hunk); no `eval`, `exec` or dynamic import.

## Standards checks

Tests first: reproduced without touching the checkout: the two new cancel-scope tests on both storages fail on `anyio` 4.15.1 (4 failed) and pass on 4.16.0, EXECUTED; the listing, history and walk pins were checked by mutants instead (see Tests).

The constitution (`context/standards/constitution.md`, read at the re-read): Article 1's primitives are not composed or changed. Article 2 §1 holds: the changed refusals are `vfs.invalid` rows of the closed taxonomy, built by `classified`. Article 2 §3 and Article 5 "Enumeration is bounded and refinable" hold and are now pinned at the row ceiling and the wall for `ls`, `versions` and `traverse`, the trash head included at `e408d469`. Article 5 "Long-running ops expose progress and cancellation" holds better than before: with `anyio` 4.16 an outer cancellation of a storage call is served, not lost. Article 4 holds: the slice test asks each engine and pins Postgres separately.

The production posture (`AGENTS.md`): holds; the slice test now asks the engine rather than assuming SQLite's answer; no statement grows with batch size; no budget constant added; no scale cap; no numpy.

The patterns standard (`context/standards/how-we-code.md`, read at the re-read): "Test first, then code" holds (the cancel pins go red on the old `anyio`; the trash-head pins go red on the mutants M1 named). "Failures are `Result` rows" and "Gates never raise" hold for `VerbCall.parse`. "Exceptions at two places only": the new `KeyError` in `verb_tool_definitions` is neither a constructor argument nor a control-flow signal; it is a programmer error in a module table, reachable by no caller, so it is noted and not ranked. "One ingress table" holds: `_WIRE_BOUNDS` stays the one table the schema and the parser read. "Constants are named, placed and explained": `STARVED_BINDS` and `DELETED_FOLDERS` carry their comment. "The mutant is the referee after landing": the fix commit's message names the mutation its tests kill; no ledger row is added, which the standard asks of a pinned law, and the wall checks are not one.

Tooling: `ruff check`, `ruff format --check`, `ty check` at zero on the touched files (EXECUTED); no `assert` added in `src/`; imports at the top in every touched file; no spec, ADR or story number in a comment or docstring (READ).

## Disposition

- M1: fixed in `e408d469`: `tests/storage/database/test_listing_bounds.py` gains a sweep of the trash head alone, for the system actor and for a caller with partial rights, with and without a row ceiling, under the fake clock. The author's report: with the check in `_deadline_fetch` replaced by `if False:` the file gives 2 failed, 15 passed; with the check at the top of `_trash_roots` replaced, 3 failed, 14 passed; the source file was restored from a copy and compared identical. On SQLite a paged head is one stream and one fetch, so the test of a cut between streams uses a tree of its own with no range source and a starved bind budget.
- L1: fixed in `e408d469`: `tests/storage/database/test_slices.py` asserts empty bytes when the engine is Postgres and takes SQLite's answer from the engine. The Postgres pin was not run by the author: no Postgres is up; the pull request's conformance legs run it.
- Reviewer on M1: confirmed, EXECUTED. With `tests/storage/database/test_listing_bounds.py` at `e408d469` in the scratch copy, the unmutated file gives 17 passed; the check in `_deadline_fetch` replaced by `if False:` fails it, and the check at the top of `_trash_roots` replaced by `if False:` fails it (each run stopped at its first failure with `-x`, so the author's failure counts were not recounted). The copy's `src` was restored and compared identical after each. READ: the new paged-head test patches `EngineHost.profile` and `EngineHost.parameter_budget` through `monkeypatch`, so teardown restores them, and it pins `monotonic` before it builds its tree.
- Reviewer on L1: confirmed for SQLite, EXECUTED (`test_slices.py` passes, 3.53.1); confirmed for Postgres by READ only (`test_slices.py:209-210` (line 210) asserts `answer == b""` when an engine URL is set). The Postgres run is not reached here, by ruling; CI's conformance legs run it. L2, added at the re-read, is a Low and lands with the commit; it awaits the author.
- L2: fixed in `3cd7347d`: the docstring's last sentence now reads "Postgres answers empty bytes, and that answer is written here.", the reviewer's fix text, wrapped onto a second line; the commit changes that docstring and nothing else. After it, `tests/storage/database/test_slices.py` gives 20 passed and `ruff check` and `ruff format --check` on the file are clean.
- Reviewer on L2: confirmed, READ and EXECUTED. `git show 3cd7347d` touches only `tests/storage/database/test_slices.py`, 2 insertions and 1 deletion, all inside the docstring at lines 187-189, and the text matches the fix text. On the file: 20 passed, 6 deselected (the Postgres legs, by ruling); `ruff check` and `ruff format --check` are clean.

## Verdict

Does not land yet: M1, the trash head's two wall checks (`listings.py:530-532`, `:723-724`) survive deletion with the new bounds test green; it closes with a trash-head wall sweep that kills both, or a Disposition naming the test that already does.

2026-12-12, re-read on e408d469: Lands; M1 is closed by two tests that each mutant fails, L1 is pinned for Postgres pending CI's engine legs, and the Security and standards surface left open by the first box was read and adds only L2, a Low.

2026-12-12, re-read on 3cd7347d: Lands; the commit changes only the docstring L2 named, to the fix text, and no finding stands.

2026-12-12, re-read on 597b69be: Lands; the guard tests now pin exact outcome counts, which is stricter than the substrings they replace, and a child that ends any other way still turns them red, so no finding stands.
