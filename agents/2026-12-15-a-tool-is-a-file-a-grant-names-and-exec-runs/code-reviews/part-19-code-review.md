# Code review of part 19, round 2: the shell's own words are in /bin, and a posture decides them for a caller with no name

The review was made from the diff and the spec alone, apart from the writing of the change and of its fix. Contract: part 19 (`agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md`) with its two spec reviews. Range `018683f8..d80ddbf4` on `build/P19` (HEAD resolved to `d80ddbf494e081565d199993a22b6b710df1e862`), seven commits; the tree is clean. The round-1 review (`reports/P19-code-review-1.md`, at `d22b60e4`) was answered by one commit, `d80ddbf4`. EXECUTED means run; READ means read; INFERRED means reasoned.

## Scope

- `62ca90b0`, `e9350b0a`, `a9d05071`: the spec and its two reviews (documents).
- `5114b7b5`, `1959d876`, `d22b60e4`: the build (round 1's scope).
- `d80ddbf4` Page a scoped glob of /bin in the hidden-tool test, and tidy the words' comments: `src/vfs/base.py`, `src/vfs/shell/invocation.py`, `tests/test_bin_words.py`.

## Round-1 problems and nits, checked

- M1 (the leak test's glob leg matched nothing): fixed, EXECUTED. `tests/test_bin_words.py:242-248` now drains `glob("gr*", paths=["/bin"], after=..., limit=...)` page by page at limits 1, 2, 3, `index` and `index + 1`, recording rows, `next_after` and error kinds. In a scratch copy (a probe script, `mut2/vfs`, import path confirmed under `PYTHONPATH`) letting every entry through the scoped glob's first-slice filter (`catalogue.py:1282`, `>= LEVEL_RANK["none"]`) turns `test_a_hidden_tool_leaves_no_trace_among_the_words` red (`tests/test_bin_words.py:259: AssertionError`). The same mutant on the refill slice alone (`catalogue.py:1301`) leaves it green, because `CATALOGUE_SLICE` is 256 and `/bin` holds 50 entries here, so the refill never runs; that path predates the part (nit N1).
- L1 (comment above the wrong constant): fixed, READ. `base.py:383-390`: each constant carries its own comment; `_WORD_LINE`'s docstring-after-assignment became a comment.
- L2 (private `_shell_words_held` across modules): answered, READ. `invocation.py:265-270` says why it stays private. The test's reach into `fs._guarded` and `session._ref` (`tests/test_bin_words.py:615`) is unchanged (nit N2).
- L3 (`--help` with further words and `stdin`): answered by text and pin, EXECUTED. The `exec` docstring (`base.py:3540-3541`) says the words after `--help` and `stdin` are ignored, and `test_exec_of_a_word_runs_it_as_the_caller` pins `exec("/bin/wc", ["--help", "-l"], stdin=b"1\n")` as the manual, status 0.

## Acceptance criteria against evidence

Rechecked against the tree at `d80ddbf4`, with my own reading of the diff in its files (`catalogue.py`, `base.py`, `shell/host.py`, `shell/host_components.py`, `session_guard.py`, `tools.py`, `lookup_which` in the crate):

- Decisions 4 to 7 (listing from the tables, no bash builtin, a tool's row, `read` is `--help`'s text): built, EXECUTED by the named tests (pass).
- Decision 8 (named callers hold every word with no question; a caller with no name by the posture): built in `_ask_rungs` (`catalogue.py:1084-1101`) and `words_held` (`:1059-1071`); EXECUTED, named tests pass.
- Decision 9 (grant and revoke refused at and beneath a shipped path; posture taken): built at `_route_grant` (`base.py:4569-4570`) via `is_shipped_path`; EXECUTED.
- Decision 10 (policy denies `exec` and not the typed word): built in `_exec_shipped`; EXECUTED.
- Decision 11 (hidden tool leaves no trace): built; now pinned for `ls`, `tree`, scoped paged `glob`, scoped `grep` and `stat` (M1 fixed).
- Decision 12 (`add_tool`/`remove_tool` refuse a shipped name; `tools()` holds none): built (`Catalogue.with_removed`, `tool_names`); EXECUTED.
- Decision 13 (the check before `serve` names no word): built (`callable_by` reads `tool_names`); EXECUTED, `tests/mcp/test_serve.py::test_the_check_names_no_shipped_word`.
- Decision 14 (`exec` of a word on `"$@"`, `arguments=` refused, depth, budget, session): built (`_run_word`, `base.py:3843-3870`); session clause built with `tee` and the decision says so "As built"; EXECUTED.
- Decision 15 (one question a machine, tables trimmed, `Start` gate, every route answered as a host's tool, failure and deadline answers): built (`_line_run`, `_word_tables`, `ProgramRunner.start`); EXECUTED by the named tests plus the added deadline, closed-file-system, short-spelling and session-guard tests.
- Decision 16 (`which`/`type` table): built in `crates/vfs-shell/src/programs/mod.rs:440` (`is_builtin` in place of `is_shell_builtin`); EXECUTED, `laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin` and the Python twin.
- Decision 17: holds with no code change; the "As built" note matches the tree.
- Decisions 18 to 21: out of scope for this build; 49 names listed, none of wasiverse (EXECUTED by the listing test).
- Decision 22: part 15 not built; nothing to check. Decision 23: one branch, all pieces together.
- `tests/shell/deltas.txt`: the `which` delta is restated; `tests/shell/test_host.py` (437 passed) EXECUTED.
- Docs: `documentation/reference/shell.md`, the how-to, `README.md`, the `host.py` module docstring and the verbs' docstrings say what the part asks, READ.

## Findings, most severe first

No problem. Nits:

- N1 (tests, predates the part) The leak test never reaches the scoped glob's refill slice (`catalogue.py:1291-1306`), since `CATALOGUE_SLICE` (256) exceeds the 50 entries of `/bin` in the test; a mutant there survives this test. It is part 4's path, not this part's, and not a blocker; a leg with `CATALOGUE_SLICE` patched low would pin the merge at the refill too.
- N2 (ownership) `tests/test_bin_words.py:615` builds a guard through `fs._guarded(session._ref, ...)`; a public route to a session's guard (or exercising it through `session.exec`) would keep the test off private names.

## Lenses

### Contract

Decision by decision above; every in-scope decision and named test is built, and the "As built" sentences match the tree. The fix commit's message claims (106 passed in three files, lint at zero) hold where re-run. Ledger: clean.

### Scale

A named caller's `/bin` reads ask no rights question; a caller with no name pays one `rungs_at` of 49 paths a machine, bounded by the shell's tables and never the corpus. No write builder, batch path, index pass or lock is touched; the fix commit changes a test and comments only. Ledger: clean; 10,000-entry batch not applicable.

### Tests

Mutants: M1's mutant red (above); refill-slice mutant green (N1). The round-1 mutants stand, since no code under them changed. Counting by spied `rungs_at`, never time. Ledger: N1.

### Ownership

The fix moved no logic. Ledger: N2.

### Adversarial

EXECUTED: forty lines of a caller with no name cancelled while the line's rights question stalled (a probe script, `probe_cancel_r2.py`): all forty cancelled, then forty named lines and one anonymous line ran (`hi`, status 0), so the line's turn is released on cancellation. Round 1's 25 routes, held-`xargs`/`env`/`timeout` chains, grant spellings and the two-engine probe were not repeated, since no code under them changed in `d80ddbf4`. Ledger: clean.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode. The fix touches a test and comments; the boundaries of round 1 (a caller with no name against the shell's words, the grant table, the words of `exec`, the listing of `/bin` as an existence oracle) are unchanged, and the oracle's pin gap (M1) is closed. No confirmed record.

## Standards checks

- `vx ruff check src/ tests/`: All checks passed. `vx ruff format --check src/ tests/`: 581 files already formatted. `vx ty check src/ tests/`: All checks passed. `vx pytest tests/lint -n 1`: 57 passed.
- Touched tests: `tests/test_bin_words.py`, `tests/test_tools.py`, `tests/base/test_tools.py`, `tests/base/test_exec_scripts.py`, `tests/base/test_root_layout.py`, `tests/mcp/test_serve.py`: 416 passed. `tests/shell/test_host.py`: 437 passed.
- Crate: `cargo fmt -p vfs-shell --check` clean; `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings` clean; `cargo test -p vfs-shell` every suite ok.
- Not run: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check`, the wasm build, the Postgres leg (no storage or SQL changed since round 1 probed both engines).
- Comments at most two lines, no spec number in comments or docstrings, imports at the top: READ in the fix.

## Disposition

Awaits the lead.

## Verdict

Lands: round 1's one problem (M1) is fixed and its mutant now goes red, its three nits are answered, and a fresh pass over the whole change found no problem; two nits remain.
