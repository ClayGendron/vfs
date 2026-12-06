# Second code review of A file carries one stored executable bit: the revision after the first review

Reviewed: the revision `91b0c8d7..36e73e3d` (2 commits) on the branch `a-file-carries-its-executable-bit`, read against [the spec](../spec.md), its "As built" section and [the first code review](2026-12-06-code-review.md), by one reader that did not write the change and was given no account of how it was written. The read is narrow: the first review's three Highs, the revision's new `chmod` grammar, the reference host's `cp` onto an existing file, the hand-built entries rows, and the revision's own diff; code the revision did not touch is not read again. EXECUTED means run in this review; READ means the file cited was read; INFERRED means reasoning.

Re-ran (EXECUTED): `ruff check`, `ruff format --check` and `ty check` over the seven Python files the revision changed (all clean); `tests/lint` (54 passed); `cargo fmt -p vfs-shell --check` (clean); `tests/storage/database/test_writes.py`, `test_coherence.py`, `test_modes.py`, `tests/models/test_rows.py`, `tests/base/test_chmod.py` and `tests/base/test_write_at_scale.py` (234 passed, the SQLite legs); `tests/storage/database/test_modes.py` with the bit, append and repeat tests of `tests/storage/test_conformance.py` under coverage of `modes.py` (34 passed, line 154 covered); `cargo test --release -p vfs-shell --lib --test chmod --test corpus` (30, 17 and 2 passed). Probes, kept in the session scratchpad and not committed: `fold_probe2.py` (batch against writes in turn), `cli_probe.py` (22 shell lines on the vfs host), `corpus_probe.py` (the `cp`/`mv` and `chmod` program-tier corpus cases on the vfs host). Ten mutants, each restored from a scratchpad copy and checked by `cmp` or `git status`. GNU sources read, not copied: `doc/perm.texi` node "Operator Numeric Modes" and `src/chmod.c` from coreutils master (`bf69b398`, 2026-12-03), and gnulib `lib/modechange.c` (`mode_compile`). Not run: the Postgres legs (Docker is not running; the pull request's CI runs them), `scripts/ci.sh`, `scripts/docs.sh check`.

## Scope

- `34c4372e` A batch that names one path twice keeps the bit an earlier entry stated, and the bit's guards are pinned on SQLite
- `36e73e3d` The shell's chmod reads octal digits after an operator, and cp onto a file keeps that file's bit
- `git diff --stat 91b0c8d7..36e73e3d`: 13 files, 303 insertions, 31 deletions: `staging.py`, a docstring in `writes.py`, `modes.rs`, `host/memory.rs`, one line of `documentation/reference/shell.md`, the tests, the spec's "As built" and one new owed spec.
- No drift: `git status` was clean before the review and after every mutant was restored.

## The first review's findings against the revision

- H1, a batch that names one path twice: closed, EXECUTED. `refresh_material` (`staging.py:87-115`) now keeps a stated bit when a later entry states none. `fold_probe2.py` ran every order of two and three entries for one path, each stating `True`, `False` or nothing (36 orders), over a path that does not exist, one stored with the bit and one stored without it, with three body patterns (distinct bodies, every body equal to the stored one, changed bodies ending on the stored one): 324 cases on `InMemoryStorage` and 324 on a file-backed `SQLiteStorage`, each batch compared with the same writes sent one after another. The bit and the body differ in no case. A batch of 2,000 entries (1,800 single paths, 100 paths named twice with every pairing of stated values, half of them stored with the bit before) leaves every path's bit and body equal to the serial run's, on both stores. The version differs in 250 cases and the answer's statuses alone in 50; every such difference is the fold's own shape and holds in the bit-free orders too (`(None, None)` answers `created, updated` where the serial run answers `created, unchanged`, and a folded batch writes one version where the serial run writes one per change), so none comes from the bit (INFERRED from the bit-free cases). Reverting the fix fails `ModeContract::test_a_batch_that_names_one_path_twice_leaves_the_bit_two_writes_in_turn_leave` on the memory and SQLite legs and `test_chmod.py::test_a_routed_batch_that_names_one_path_twice_keeps_the_stated_bit` (EXECUTED).
- H2, the `StaleSnapshot` guard in `_set_bits`: closed, EXECUTED. `modes.py:154` is covered. Two mutants die on `test_modes.py::test_set_bits_raises_stale_snapshot_for_a_row_that_left_the_live_side`: the guard raising only for more than one missed row, and the update dropping its `tombstone_side` filter (which lets a deleted row's bit be set and returned). Reachability (READ, from the verb's first statement): `DatabaseStorage.chmod` runs in `_execute_topology` (`backend.py:830`), whose connection carries the writer marker; the gate's grant reads come first, then `_lock` (`modes.py:121-130`) reads the live rows through `locked_lookup`, which is `SELECT ... FOR UPDATE` (`dialects.py:647-659`); nothing between the lock and `_set_bits` writes the entries table, and only the test seam `chmod:before-update` runs there. On Postgres a rival's delete, move or overwrite of a locked row waits for this transaction's commit, so the update's `deleted_at IS NULL` holds for every locked row; on SQLite the transaction opened `BEGIN IMMEDIATE` (`core.py:105-106`) and holds the one write lock, and `InMemoryStorage` also serializes sessions on its host lock. The guard is unreachable by a real interleaving on both engines, as the spec's "As built" says. One wording point, not a finding: the "As built" says the rows are locked "by the call's first statement"; the gate's reads precede the lock, which changes nothing, since the decision rests on the locked read.
- H3, the storage seam's refusal of an append that states the bit: closed, EXECUTED. `backend.py:752` mutated to `is False` and to `is True` each fails `test_a_caller_at_add_cannot_change_anothers_bit` on the memory and SQLite legs.
- M1: the two new SQLite pins (`test_modes.py`'s arbitration test and the compiled `COALESCE` in `test_writes.py`) pass (EXECUTED); the rest still closes on the pull request's Postgres legs.
- L1 to L5: closed as the "As built" says (READ; L1's tests EXECUTED without the warning; L2 and L3 by the mutants below).

## The shell's operator numeric modes against GNU

GNU's grammar (READ): the manual's node says an operator numeric mode is a numeric mode prefixed by `-`, `+` or `=`, with the same meaning as in symbolic modes, combinable with symbolic modes "by separating them with a comma" (`=0,u+r`), and a GNU extension. gnulib's `mode_compile` reads digits after an operator only when the clause names no who letter, refuses a value past `07777`, and requires the end of the word or a comma after the digits (`if (affected || (*p && *p != ',')) goto invalid;`); a trailing comma is invalid because the next clause meets the end in its who loop. `modes.rs:243-256` reads the same rule. Each form, on the vfs host (EXECUTED, `cli_probe.py`), against GNU (READ from `mode_compile`) and its effect on the one bit:

- `+100`: accepted by both; sets the bit. `+7`: accepted by both; keeps it (only other's bits). `+000000000100`: accepted by both; sets it.
- `-0100` and `-0700`: accepted by both; clear the bit. `-0`: accepted by both; keeps it.
- `=0`: accepted by both; clears it. `=100`: accepted by both; sets it. Any `=NNN` sets the bit to `NNN & 0100`.
- `+x+7` and `-x,+0100`: accepted by both, since the clause names no who letter; `+x+7` sets the bit, `-x,+0100` sets it.
- `u+7`, `a-7`: refused by both, a who letter beside digits. `+7+x`, `+7x`: refused by both, something other than a comma after the digits. `+7,`: refused by both, a trailing comma. `+8`, `+17777`, `10000`: refused by both.
- `-0700` as an option cannot change what the line does: GNU's `chmod.c` takes `0` to `7` as option letters only to append the whole word to the mode (`argv[optind - 1]`), and `modes.rs:115-118` sends a word whose first letter after `-` is a mode letter to the mode as written. `chmod -0700 f`, `chmod -0700 -f f`, `chmod -- -0700 f` and `chmod -0700 nothere f` each read `-0700` as the mode and nothing else (EXECUTED): the first two status 0 with the bit cleared, the third status 0, and the last exits 1 naming only `nothere`.
- `-f0700`: both exit 1 and change nothing, with different words: GNU appends the whole word, so its message is `invalid mode: ‘-f0700’`; the shell reads it letter by letter and prints `invalid option -- '0'` (EXECUTED on the vfs host; GNU's message INFERRED from `chmod.c`). The same holds for `-fx`, so it predates the revision (L3).

Mutants of `modes.rs` (EXECUTED, `cargo test --release -p vfs-shell --lib --test chmod`): dropping `affected != 0` dies on `a_word_in_neither_form_is_no_mode` (`u+7`); narrowing the digit test to `1..=7` dies on the forms table and on `chmod.rs::an_option_that_opens_with_a_digit_is_an_octal_mode_after_its_operator`; dropping the digits from `MODE_LETTERS` dies on the same integration test; dropping the check that only a comma may follow the digits survives (L1); giving the octal change `affected: 0` in place of `MODE_BITS` and `break` in place of `continue` survives and is equivalent for the one bit (INFERRED: a umask of `022` never masks `0100`, `=` with no class keeps no bit below `07777` just as `=` over every class does, and once only the end or a comma may follow the digits the loop has nothing left to read).

## `cp` and `mv` onto a file that exists

- GNU (READ, coreutils' documented behaviour; INFERRED for the exact path): `cp` onto an existing file without `-p` or `--preserve=mode` opens the destination and truncates it, so the destination keeps its mode; `mv` is a rename, so the moved file keeps its own. `MemoryHost::copy_onto` (`host/memory.rs:282-292`) keeps the destination's bit for a file onto a file, and `Move` inserts the source node, so the reference host matches GNU in both, for a single file and for each file of a `cp -r` tree (EXECUTED, `chmod.rs::a_copy_onto_a_file_takes_its_body_and_keeps_its_bit`; the corpus on the reference host passes).
- The vfs host (EXECUTED, `cli_probe.py`): `cp s t` and `mv s t` onto an existing `t` answer `File exists`, status 1, and `t` keeps its body and its bit whatever the source's bit. The `copy` and `move` verbs refuse an occupied destination (READ, `src/vfs/shell/host.py:610-613`, untouched by this change). So no form on either host changes the bit of a file that already stands, as the "As built" says.
- The corpus (EXECUTED, `corpus_probe.py`): `tests/shell/test_host.py::_sampled` runs no program-tier case, and no language-tier case runs `cp` or `mv`, so the vfs host runs no `cp` or `mv` form of the corpus in any test. Run by hand, 14 of the 17 program-tier cases that use `cp` or `mv` (`programs/chmod/copy-and-move-keep-the-bit` among them) give the recorded answer on the vfs host, and three do not: `cp-overwrites-existing-target`, `cp-r-dot-contents-into-directory` and `mv-overwrites-target`, each refused with `File exists` where GNU's record overwrites. None involves the bit, and the vfs host's copy and move arms are unchanged since `cf037b4a`, so the disagreement predates this change (L2).

## Hand-built entries rows and hand-counted cells

READ across `src/` and `tests/`: every insert into `vfs_entries` in a test names its columns (`insert(entry).values({...})`, `_entries_row`'s dict, `commit_worlds.py:179`), so an unstated `executable` takes the column's default (`rows.py:431`, `default=False, server_default=false()`). `src` builds the `VALUES`-join row in one place (`writes.py:955-958`) and charges it at `len(rows[0])`, so the budget follows the row. Positional rows and counted widths in tests: `test_writes.py::_values_row` (built from the code's own order, 23 cells, asserted `23 == 4 + 1 + len(_CLOBBER_COLUMNS)`) is right; `test_coherence.py:1209-1220` (width `len(_CLOBBER_COLUMNS) + 5`, both rows 23 cells with the bit fifth) is right, counted by hand; `test_writes.py:1332`, `test_values_arm_chunks_by_parameter_budget_and_merges_attribution`, still names the width `len(_CLOBBER_COLUMNS) + 4`, 22, against a 23-cell row (L4). Statement counters (`test_write_at_scale.py`, `test_atomicity.py`, `test_dialects.py`, `test_conformance.py:381`) count statements by their text, not cells. All of these files pass (EXECUTED, 234 passed).

## Findings, most severe first

- L1 (tests, survived mutant; minor): `crates/vfs-shell/src/programs/modes.rs:245`, dropping `after.first().is_some_and(|b| *b != b',')` survives every test (EXECUTED); under it `+7+x`, `+7-x` and `=0+x` become modes, which GNU refuses (READ, `mode_compile`). `+7x` in the no-mode list does not pin it, since the clause's closing check refuses the `x` anyway. Fix text: add `"+7+x"` and `"=0-x"` to `a_word_in_neither_form_is_no_mode`.
- L2 (contract, divergence predating the change; minor): three program-tier corpus cases (`programs/cp-mv-rm-mkdir-touch/cp-overwrites-existing-target`, `cp-r-dot-contents-into-directory`, `mv-overwrites-target`) give a different answer on the vfs host than their GNU record, and no test runs them there (EXECUTED). [The shell file operations spec](../../2026-11-22-shell-file-operations/spec.md) keeps the occupied-destination refusal and plans it for the reference host too (its decision 3 and its table's row "Copy and move expose the production occupied-target policy"), which would leave `copy_onto`'s kept bit unreached; [the corpus-counts spec](../../2026-12-06-the-shell-pages-corpus-counts-match-the-corpus/spec.md) asks that program-tier cases run on the vfs host. Fix text: name the three cases among that spec's facts as the deltas its first run will need, and name in [the owed recordings spec](../../2026-12-06-two-chmod-and-cp-forms-are-recorded-against-gnu/spec.md) that its `copy-onto-a-file-keeps-its-bit` case pins a reference-host behaviour the file operations spec may replace.
- L3 (contract, divergence predating the change; minor): `chmod -f0700 f` (and `-fx`) prints `invalid option -- '0'` where GNU prints `invalid mode: ‘-f0700’`; both exit 1 and change nothing (EXECUTED on the vfs host, GNU INFERRED from `chmod.c`). Fix text: none owed by this change; when the shell next records `chmod` cases, a mode letter anywhere in a short-option word sends the whole word to the mode, as GNU's `argv[optind - 1]` does.
- L4 (tests, decay; minor): `tests/storage/database/test_writes.py:1332`, `width = len(_CLOBBER_COLUMNS) + 4` is 22 against the 23-cell row, so the comment's "a budget of 2*width - 1 fits exactly one VALUES tuple" is computed from the wrong width; the test still passes, since 43 binds less the reserve fit one 23-cell row (READ, `dialects.py:729`, `:766`). Fix text: `width = len(_CLOBBER_COLUMNS) + 5`, or `len(_values_row(staged[0]))`.

No High and no Medium.

## Lenses

### Contract

The revision keeps every decision the first review read, and its two behaviour changes are GNU's: digits after an operator follow `mode_compile` form by form, and the reference host's `cp` onto a file keeps the destination's mode. The spec's "As built" records both as choices the spec did not rule, with GNU's behaviour taken, and owes the recordings in a new spec. `documentation/reference/shell.md` names `+100` among the octal forms (READ). Ledger: L2, L3.

### Scale

The fold fix adds no statement and no row; `refresh_material` stays one assignment per repeat. The 2,000-entry batch with 100 repeats lands in one pass on both stores (EXECUTED). `copy_onto` is one map lookup per copied node on the reference host. Ledger: clean.

### Tests

Ten mutants (EXECUTED): five Python (the guard's count, the update's live filter, the append refusal at `is False` and at `is True`, the fold fix reverted), all killed; five Rust, three killed, one survived (L1), one equivalent for the one bit. The new tests count states and statements and never a clock. Ledger: L1, L4.

### Ownership

No module gains a concern: the fold rule stays in `StagedEntry`, the octal reader is shared by the bare and the operator forms through `octal_digits`, and the reference host's copy rule is one helper beside its callers. No line-count entry changed. Ledger: clean.

### Adversarial

Attacks executed: every two- and three-entry order for one path over three stored states and three body patterns, on two stores; a 2,000-entry batch with repeats; 22 shell lines of operator numeric modes, option forms and `cp`/`mv` onto existing files; the program-tier `cp`/`mv` corpus on the vfs host. No attack changed a bit it should not have. Ledger: L2, L3.

## Security

Method: `.claude/skills/security-audit/SKILL.md`, guidance mode, run after the lenses, over the revision only. Boundaries: (1) a batch naming one path twice, against the write gate, with the sink the `executable` column; (2) the shell's mode word, against `compile`. Records: (1) `rejected`: the fold keeps the last stated bit and every entry is still judged per item before staging, so a repeat can set no bit a single write could not (READ, `staging.py:283-330`; EXECUTED, the fold probe). (2) `rejected`: the octal reader uses checked arithmetic and stops at `07777`, and the word never reaches SQL.

## Documentation check

The revision needs no new page or glossary term: the one user-visible change, digits after an operator, is named in `documentation/reference/shell.md`, and the reference host's `cp` rule is not user-facing. `scripts/docs.sh check` was not run; the pull request's `Docs site` workflow runs it.

## Disposition

Pending.

## Verdict

Lands: the three Highs of the first review are closed and proven by tests that fail without the fixes, the batch and the writes in turn agree on the bit and the body in every case built here, and the operator numeric modes match GNU's grammar form by form; four Lows remain (L1 a survived mutant, L2 and L3 divergences that predate the change, L4 a stale width), and the first review's M1 still closes on the pull request's Postgres legs.
