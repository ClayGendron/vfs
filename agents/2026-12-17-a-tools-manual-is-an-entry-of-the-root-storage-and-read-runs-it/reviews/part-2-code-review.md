# Code review of lane R2, part 2 of the rebuild, round 2 (a3277be2..8ed03cea)

Scope: `git diff a3277be2 8ed03cea` in the lane checkout. HEAD resolves to `8ed03cea66b0b9d0bf32f1b4aaa9a60356fdb277`. That is seven commits: the six of round 1 (through `123be0c8`) and one new commit, `8ed03cea` "Record what the part built differently, and share the name of the dot builtin". The worktree is clean. The fixer's report was not read.

## Verdict

Lands. Round 1 found one problem: the part file did not record what was built differently. It is fixed. The part now records each difference under "As built" in decisions 7, 8, 12 and 14, and in their tests. The first paragraph says what is built and at which tests. Every new claim was checked against the tree and against a probe, and each one holds. The code change in `8ed03cea` keeps behaviour. It moves `.` and `source` into one shared pair of constants in `vfs.shell.manuals`, which also answers round 1's `_DOT` nit. The linters are at zero, and every touched test file passes, including the files round 1 left unrun and the Postgres leg.

## Round 1's problem, checked

1. **The part file is unchanged: fixed.**
   - First paragraph. It now says the part is built on `build/R2` from `a3277be2` and names the tests for decisions 1 to 5 and 6 to 15. It names the parser's `REFUSED` table (`crates/vfs-shell/src/syntax/parser/mod.rs:19`) as the cause of the differences. It says `which_prints_a_builtins_path` is pinned in `tests/test_bin_words.py`. Checked: `REFUSED` at line 19 holds `eval`, `source`, `.`, `exec`, `trap`, `jobs`, `fg`, `bg`, `disown`, `suspend`, `alias` and `unalias`, as the paragraph lists.
   - Decision 7. The "As built" note says the rule lives in `_word_tables` and is pinned by a unit test. Probe a scratch probe: with every shipped word held, `refused_builtins` is `[]`. Without `source`, it is `['.', 'source']`. `shipped_words()` holds 112 names, and `.` is not one of them.
   - Decision 8. The note says eleven listed builtins answer status 2 at `exec`. The probe ran `exec` on all eleven (`eval`, `source`, `exec`, `trap`, `alias`, `unalias`, `jobs`, `fg`, `bg`, `disown`, `suspend`). Each answered exit 2 with the parser's own reason, for example "refused: job control past the call is not supported".
   - Decision 12. The note records the `PATH` lookup that runs before the shell ends with 126. This matches round 1's nit, and the note says it is recorded, not changed.
   - Decision 14. The note says `eval` is not a route. The test entry says a function `f() { exit 1; }; f` stops the line, and that a function named `cd` runs in place of a refused `cd`. Checked at `tests/test_bin_words.py:704` and `:714-715`.
   - Law test. The note says it covers 11 of the 15 special names, with no `eval` context. This matches round 1's finding.
   - "Not checked". It now carries what the round 1 probes ran: a pipeline stage and `xargs exit`.

## Whole change, looked at again

- Contract. My decision-by-decision table from round 1 still stands. Decisions 1 to 6, 9 to 11, 13 and 15 are built. Decisions 7, 8, 12 and 14 are built as their "As built" notes now say. All differences are written into the part, as the builder's rules 3 and 8 require. `spec.md` was not contradicted by the new text.
- The new code (`8ed03cea`). `DOT` and `DOT_HELD_AT` are defined once, in `src/vfs/shell/manuals.py:25-29`, each with its docstring. Both users import them: `src/vfs/tools.py:42,238` and `src/vfs/shell/host.py:138,662`. Behaviour is the same, as the probe output above shows. No private `_DOT` or `_SOURCE` is left in `src/`. Imports are at the top of each file, and the module layout keeps constants beside the spellings.
- Scale, security and adversarial. Nothing new beyond round 1. The new commit adds no statement, no loop over input and no rung change.

## Commands and last lines

- `vx ruff check src/ tests/`: All checks passed!
- `vx ruff format --check src/ tests/`: 606 files already formatted
- `vx ty check src/ tests/`: All checks passed!
- `vx pytest tests/test_bin_words.py tests/shell/test_host.py tests/lint -q -n 2`: 525 passed in 92.06s
- `vx pytest tests/shell/test_engines.py tests/shell/test_programs.py tests/shell/test_listing_pages.py tests/shell/test_occupied_targets.py tests/storage/database/test_replays.py -q -n 2`: 626 passed in 398.15s. These are the touched files round 1 left unrun.
- Postgres leg, `tests/storage/database/test_rights.py` and `test_replays.py` with `-m postgres -n 1`: 20 passed in 46.91s. Round 1 left this leg unrun.
- `vx python reports/R2/probe_review2.py`: the output is quoted above.

## Not checked

- `cargo test`, `cargo clippy` and `cargo fmt --check` of `vfs-shell` were not run in either round. So the two new law tests in `crates/vfs-shell/tests/laws.rs` have not been run by a reviewer.
- Coverage of the new lines was not measured.
- The Rust half was not mutated.

## Problems

None.

## Nits

- The first paragraph and the test entry for `which_prints_a_builtins_path` cite `tests/test_bin_words.py:653-654`. The decision 9 rows for `cd` are at lines 651 to 655 (`which cd` at 651, `type -P cd` at 654, `which if` at 655). Lines 653-654 hold only `type -a cd` and `type -P cd`.
- The docstring of `DOT_HELD_AT` (`src/vfs/shell/manuals.py:29`) says ``.`` is held "exactly where it is". "Where ``source`` is" would read more plainly.
