# Spec review: a stored script whose `#!` line names a wasiverse word runs as one run of that word, with the script's path and the caller's words, as its caller

Reviewed: [the spec](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) at `a6077d02`, SHA-256 beginning `348cb76bd090`, 5,594 words, read in full before any finding by a reader that did not write it. The branch is 151 commits ahead of `origin/dev` and 0 behind (EXECUTED, `git fetch` and `git rev-list`). Read with it: [the plan](../plan.md); parts [2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) to [9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md) at the decisions this part cites, with the last dated lines of their reviews, part 4's decision 16 as amended on 2026-12-17; part 6's decisions 1 to 22 and part 5's decisions 2, 4, 12, 13, 17, 23 and its Security in full; [spec 5's part 8](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md) decisions 1, 6, 8, 12, 13, 15, 20, 22 and 26; the shared brief; [the review template](../../templates/review.md); `AGENTS.md`; the tree at `src/vfs/shell/scripts.py` (whole), `src/vfs/base.py:3555-3630`, `:3702-3886`, `:4045-4090`, `src/vfs/shell/host.py:400-460`, `src/vfs/catalogue.py:820-860`, `src/vfs/steps.py:700-733`, `src/vfs/decisions.py:85-160`, `tests/base/test_exec_scripts.py:150-190`, `:405-500`, `:680-700`, `tests/shell/test_lookup.py:570-622`, `:940-965`, `documentation/reference/shell.md:340-382`; wasiverse at `b79f2eb`: `crates/wasiverse-manifest/artifacts.toml`, `python/wasiverse/_results.py:20-60`, `_validate.py:245-249`, `_types.py:433-442`. Not read: any summary of the spec, any account of how it was written, any expected verdict.

Probes run. The spec's two probes re-run: the vfs probe's output and the start probe's output each equal the saved one but for one deprecation line of `uv` (EXECUTED, `diff`). Three probes of the review's own, each beside its output under `probes/part-10/`: [`review_what_a_text_body_and_a_policy_show_the_stored_script_arm`](../probes/part-10/review_what_a_text_body_and_a_policy_show_the_stored_script_arm.py) (the arm probe, vfs), [`review_whether_wasiverse_bounds_a_long_first_line_word`](../probes/part-10/review_whether_wasiverse_bounds_a_long_first_line_word.py) (the long-word probe, wasiverse) and [`review_how_jq_takes_a_script_started_by_its_first_line`](../probes/part-10/review_how_jq_takes_a_script_started_by_its_first_line.py) (the jq probe, wasiverse, through `run_wasm`, since jq is not at its pinned bytes). Not reached: parts 3 to 9 and wasiverse 222 are not built, so no word script ran through `exec`; `awk` and the JavaScript program are not built here.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is each amendment within what the plan gave, needed, and does every shell script answer as today?** The plan gives this part "the reading of a `#!` line that names a wasiverse word, and how such a script is run" (`plan.md:217`). Decision 1's every served word is within the first half: the plan's row names no list, and "the four words" of `plan.md:184` order the end-to-end tests, not the reading. The changes to spec 5 part 8 decisions 1, 20 and 26 for a word script are within the second half, and the spec names them as reversed. The private method of decision 7 is needed, since a second copy of `run_word`'s binding would drift, but it rewrites part 6 decision 6's closure, which neither the plan's row nor the spec's "Earlier decisions this reverses" names (M2). Every shell script answers as today: `_check_shebang` tests the shell's names before `env` and before any other path (READ, `scripts.py:222-241`), the spec keeps that order, `bash FILE` passes no `served` (READ, `host.py:993-1000`), and the only line whose answer changes words is an `env` line whose first word left is a served word with a dash word before it or a word after it, which answers 126 today and 126 after (EXECUTED, the vfs probe re-run, `#!/usr/bin/env -S python3 -u`). The tests that change are the two the spec names and no other: of every `#!` line in `tests/` and `src/`, only `test_exec_scripts.py:416-420` and `test_lookup.py:578` name a served word, and `test_lookup.py:951` is read by `bash FILE` with no check (EXECUTED, a search of every `#!/` path in both trees). The second citation is a line off (L2).
2. **Is every check before the kind kept, in its order?** Yes. The code's order is the system actor (`base.py:3861`), the consultation (`:3863`), `arguments=` (`:3865`), the depth (`:3868`), the policies (`:3872`), one level of depth (`:3875`), then inside `read_stored_script` the read (`scripts.py:66`), the bit and the size (`:122-130`), and only then the kind (`:146-196`) (READ). Decision 6 lists the same order and leaves out the consultation, which stands as built (L8). Decision 10 leaves the arm's `with exec_depth():` after the kernel's read returns and before `run_word`, so the read still runs at the arm's level and `run_word`'s own check meets the depth the arm admitted (READ, `base.py:3875-3886`; part 6 decision 9's depth row).
3. **Rights and policies.** Both steps are judged, the script's first. EXECUTED today by the arm probe, case C: one `exec` of a stored script shows a policy `ExecStep /work/sh` then `ReadStep /work/sh`; decision 9 adds the word's `ExecStep` at `/bin/<word>` third, through `run_word`'s own row of part 6 decision 9, which is the row a typed word and a direct `exec` of `/bin/<word>` meet. A denial of the first answers before any read (`base.py:3872`); a denial of the second answers after the read and before any place, with no run (part 6 decision 9). The call log shows one `exec` row with the kernel's `read` beneath it and, for a denial of the word, nothing more; the word itself appears only in the step, not in the row (INFERRED). No first line reaches a word a typed line cannot: the word is the last name of the path or the one word after `env`, looked up in `Catalogue.words` alone, so a host's tool (`#!/bin/deploy`), a shell word (`#!/bin/grep`), a path's directories and a word not installed answer row 3. A policy written for one name binds that name alone: `#!/usr/bin/python` meets a step at `/bin/python`, not `/bin/python3`, exactly as typed `python s.py` does today under part 6 (L7). A file the caller may `exec` but not `read`: refused 126 before any run, since the kernel's read is a `read` as the caller (EXECUTED, the vfs probe re-run, `bob`). Where a policy tells the kernel's columns from the program's (`SCRIPT_TEXT_COLUMNS` against part 3's `READ_COLUMNS`), the program prints the path and the errno and no line (EXECUTED, the start probe re-run, G, H and I). What does reach the program from the kernel's read is the word and the whole `#!` argument, which the program echoes (M1).
4. **Host-only words in `argv`.** A NUL cannot reach `argv`: a body written as text refuses a NUL ("content contains null bytes", EXECUTED, the arm probe, A) and a body of bytes holding one answers "cannot execute binary file" (READ, `scripts.py:182-183`), so wasiverse's own NUL `ValueError` (READ, `_types.py:436-437`) is never met. A carriage return is part of the last word, so `#!/usr/bin/python3\r` stays row 3 (EXECUTED) and `#!/usr/bin/perl -w\r` hands `-w\r` to Perl, as Linux does (INFERRED). `env -S` and a second word are refused by decision 3. `-Xhost`: the argv `run_word` is handed begins with the `#!` argument, then the path, then the caller's words; wasiverse's scan stops at the first word not beginning `-` (READ, `_results.py:45-52`), part 9 decision 6 scans the same way, so a caller's word after the path is never a runner flag, and `#!/usr/bin/python3 -Xhost-results` is refused `vfs.invalid`, 2, by part 9's row (INFERRED from both texts). `#!/usr/bin/python3 -X` makes the path the value of `-X` and the caller's first word the script, as on Linux; the scan then reads the caller's next words as leading options, and part 9's row refuses a `-Xhost` among them, so no flag reaches wasiverse (INFERRED). A surrogate in a `#!` argument from a storage that returns one meets part 6's UTF-8 row with words that blame the caller's `args` (L5). A long line is not bounded at all (M1).
5. **A script changed between the two reads.** The word is fixed by the kernel's read, so a change cannot make a line run a word the kernel did not admit; the program runs the text it reads, as the same caller (decision 14). No test pins it (L9).
6. **Budgets.** A word script is part 6's run: `budget_for(lines)`, the line's ceilings afresh and its sooner deadline inside a line (part 5 decision 4), one run place and no place of `lines` (part 5 decision 13), which `test_a_word_script_takes_a_run_place_and_no_place_of_lines` pins. Spec 5 part 8 decision 20's rule, "a line that was lowered must not raise its budgets by naming a file", holds: `source_bytes` is the lowered one (`effective_script_source_bytes`, `host.py:422`) and every other figure is `budget_for`'s lower. A word script cannot start a script, since a program has no `exec` until part 13, so what a line spends through scripts is part 5's Security bullet unchanged: about V²/3 at one level, multiplied by nested shell scripts up to the depth of 16, bounded as a whole by the line's deadline, which is spec 5 part 8 decision 20's property and not this part's (INFERRED).
7. **Cost.** The kernel's read is one `read`, a second for a body of bytes, about 1,500 to 3,000 a day at the spec's all-word-scripts assumption, 1 to 2% of the day's 150,000 verb calls; the bytes it fetches are at most `source_bytes` plus one and are dropped before the place is asked for. The program's reads are part 9's count. `test_a_python_script_runs_by_its_first_line` pins one `read` before the program's 7 at `/work`, marked `slow` and `programs("python")`; `test_a_policy_denying_the_word_denies_a_script_that_names_it` pins the one kernel read with no program's files. READ and INFERRED.
8. **`awk`, `jq` and `node`.** Decision 12 marks `awk -f` and `jq -f` READ and names "the programs' manuals" without saying which text (L3). `jq` is now EXECUTED by the jq probe: `jq -f /work/s.jq` with a first line `#!/usr/bin/jq -f` read the file once and printed 42 from piped input and from a file named as the caller's word; behind a byte-order mark it exited 3, "expected token", printing the line (L3). What `node`, `bun` and `qjs` do with a file is left to part 11, and decision 17 says when the end-to-end `node` test lands. The part waits on part 9 for the sibling import and on part 11 for `node`; both are said.

## Decisions, one line each

1. Decision 1: holds, on part 6 decision 1's one predicate; the wider side of choice 1 is not the additive one, and the reason for it is given only by drift (L6).
2. Decision 2: holds as a reading of `binfmt_script`'s one-argument rule; does not hold as "what it does on Linux" for a line longer than Linux's buffer (M1).
3. Decision 3: holds; the refusal names the fix and runs nothing.
4. Decision 4: holds (EXECUTED, the vfs probe re-run, `python3.15` and the carriage return).
5. Decision 5: holds; the `bash FILE` caller's handling of the widened answer type is not stated (L1).
6. Decision 6: holds against the code (question 2); the consultation is not listed (L8).
7. Decision 7: holds; it rewrites part 6 decision 6 without naming it (M2).
8. Decision 8: holds; its reason overstates Linux (L4).
9. Decision 9: holds (question 3); the precedent at `catalogue.py:841-850` builds a second step from the call's template, as cited (READ).
10. Decision 10: holds (question 2).
11. Decision 11: holds; the `--help` sentence has no test (L9).
12. Decision 12: holds for Python and Perl (EXECUTED, the start probe) and jq (EXECUTED, the jq probe); `awk` is READ with no source named (L3).
13. Decision 13: does not hold as written: the word and the `#!` argument of the kernel's read reach the program (M1).
14. Decision 14: holds; no test (L9).
15. Decision 15: holds (EXECUTED, the start probe, G to I).
16. Decision 16: holds, on part 2 decisions 16 and 19.
17. Decision 17: holds, on `plan.md:184`.

## Acceptance criteria, countable as written

1. The four tests of `tests/shell/test_first_line.py`: countable, each a returned value with no program's files.
2. `test_a_word_script_is_run_by_its_word_with_its_path_and_the_callers_words`: countable, calls of the double and their keywords.
3. `test_the_checks_before_the_kind_are_kept_in_their_order`: countable, calls of the double and of the storage.
4. `test_a_policy_denying_the_word_denies_a_script_that_names_it`: countable, the steps in order and the rows.
5. `test_a_word_script_counts_one_level_of_exec_depth`, `test_a_word_script_takes_a_run_place_and_no_place_of_lines`, `test_a_word_scripts_refusals_are_part_6s`, `test_a_word_script_through_a_session_passes_the_guard`: countable.
6. The six end-to-end tests: countable by output, status and rows; the `node` test is landed by decision 17's rule.
7. Not pinned: the bound on the `#!` line (M1), `--help` as a `#!` argument and a change between the two reads (L9).

## The tests and the scope

- Scope: one pull request, green at its end, after part 6 is on `dev`. Every test of the first two files runs with no program's files, so the coverage gate meets `WordScript`, `_ENV_WORD_DETAIL` and `_run_word_streams` on any machine (INFERRED). The end-to-end tests are marked by program, the Python ones `slow` as well.
- Depends on: part 6, fit to build, not built, which waits on spec 5 part 19 and wasiverse 222 and 224 in a release; part 9 for the sibling import and part 11 for `node`, each said; parts 2, 3 and 5, reviewed.

## Scale and the production posture

- The kernel's read: one bounded `read` a word script, at most `source_bytes` plus one bytes, dropped before a place; about 1,500 to 3,000 a day.
- The word's step: one policy step a word script, no row.
- The `#!` argument: one `argv` word of up to `source_bytes`, 1 MiB by default, handed to wasiverse, which bounds no word (EXECUTED, the long-word probe: a 200,000-byte word was taken), and echoed by Python in full, 200,018 bytes of standard error (M1).
- Nothing is added to a write, an index pass or a rebuild; no lock or transaction is held across a run; no read waits on a writer; nothing in this part touches a batch.

## Constitution and AGENTS.md checks

- Primitives: none added; a word script is a file run by a verb.
- Posture: no designed cap (`source_bytes` is spec 5's); counts, never clocks; imports and `assert` are not touched by the design; the reference deployment's verb-call multiplier is named and multiplied.

## Premortem

1. A script whose first line is long, from a generator or a mistake, hands a word of up to 1 MiB to the program, which prints it back into the caller's output and, through a session, into a saved reply: M1.
2. Part 6 is built with its closure shaped otherwise, and this part's pull request rewrites a decision another part owns with no amendment on record, so the review of either part reads the other as broken: M2.
3. The gate machine holds every program, and a test or a doc page that showed a `#!/usr/bin/python3` script answering 126 starts to run Python: found clean, since the two tests are named for rewriting, `test_lookup.py:951` reads with no check, and `shell.md:358` and the `exec` docstring (`base.py:3511`) are in the Scope.

## Findings, most severe first

1. **M1. The `#!` line is unbounded, and decision 13 says nothing of the kernel's read reaches the program** (decisions 2, 13; Security; Not checked): the whole first line after the interpreter, up to `source_bytes`, becomes one word of `argv`, wasiverse takes a word of any length, and Python echoes it whole. EXECUTED, the long-word probe: `python3` handed `-u` and 200,000 bytes as one word exited 2 with 200,018 bytes of standard error; Perl took a 200,000-byte word. Linux reads a `#!` line from a buffer of 256 bytes (`BINPRM_BUF_SIZE`), so decision 2's "a script does here what it does on Linux" fails past it, and today's refusal already cuts the interpreter it shows to 127 bytes (`scripts.py:244-247`). Decision 13's "nothing of the kernel's read reaches it" is false for the word and the argument, though both were read as the caller. Closes with: decision 2 gains "A word script's `#!` line, the bytes after `#!` up to the newline, is at most 255 bytes, Linux's buffer less its `#!`; a longer line that names a served word answers `vfs.wrong_kind`, 126, `_LONG_LINE_DETAIL`, 'bad interpreter: the #! line is longer than 255 bytes', and runs nothing; a line naming the shell or nothing served answers as decision 13 answers it today"; decision 13 reads "nothing of the kernel's read reaches it but the word and the `#!` argument, at most 255 bytes the caller's own read admitted"; the "Not checked" line on a word of `argv` is replaced by the probe's result; and `test_a_first_line_naming_no_served_word_is_a_bad_interpreter` gains a 256-byte line naming `python3`.
2. **M2. Decision 7 rewrites part 6 decision 6, which neither this part nor the plan names as amended** (decision 7; Earlier decisions this reverses): the plan's rule is that a later part "never changes what the making part decided" (`plan.md:205`), and part 6 decision 6 decides that `_exec_core` builds `run_word` as a closure. The change keeps behaviour, and it is needed, but it is a change to another part's decision. Closes with: "Earlier decisions this reverses" gains "**Part 6 decision 6, in form alone**: the `run_word` `_exec_core` passes in the runtime is `self._run_word_streams` bound to the call's words, input, directory, environment, call, caller and guard; what it binds, refuses and answers is unchanged, and part 6's tests pass unchanged", and the plan's row for part 10 (`plan.md:217`), column "What it changes that exists", gains "part 6 decision 6's closure, as a method; spec 5 part 8 decisions 1, 20 and 26 for a word script; `run_stored_script_streams`' answer".
3. **L1. The `bash FILE` caller of the widened type** (decision 5): `host.py:993` receives `str | WordScript | list[ResultError]` and `ty` will ask for it. Fix text: "`bash FILE`'s call (`host.py:993-1000`) narrows with `assert not isinstance(loaded, WordScript)`, since `check_shebang=False` and no `served` never answer one."
4. **L2. A line reference** (Tests, last paragraph): `test_lookup.py` stores `#!/usr/bin/python3` at `:578` and asserts its words at `:613-622`. Fix text: "`tests/shell/test_lookup.py:578` stores, and `:613-622` asserts, `#!/usr/bin/ruby`."
5. **L3. The sources of decision 12 and what a byte-order mark does to jq** (decision 12; Left as it is; Not checked): Fix text for decision 12: "`jq -f` reads the file as its program and the caller's words as its input files, its first line a comment (EXECUTED by the review's jq probe); `awk -f` does the same by POSIX `awk`'s `-f progfile` (READ, the POSIX `awk` page; `awk` is not built here)." Fix text for "Left as it is": "A byte-order mark: dropped before the first line is read; the program reads the file with it, and `jq` refuses it, 'expected token', 3 (EXECUTED by the review's jq probe)." Strike `jq` from "Not checked".
6. **L4. Decision 8's reason** : Linux hands the interpreter the path as `execve` was given it, `./s.py` for a line that typed it. Fix text: "Reason: Linux builds this argv, with the path as typed; vfs hands the full path, as spec 5 part 8 decision 15 gives a shell script, so the script's folder is named whatever the directory (part 9 decision 5)."
7. **L5. A surrogate in a `#!` argument** (decision 2): a storage may return text holding a lone surrogate (`test_exec_scripts.py:689` builds one), which reaches part 6's UTF-8 row as "exec args: a word is not valid UTF-8", naming the caller's words. Fix text, in decision 2: "A `#!` argument not encodable as UTF-8 answers row 3 with the interpreter shown, before any step of the word."
8. **L6. Choice 1's side** (Choices to confirm, 1): the side taken is the wider, not the additive one. Fix text: "Taken: every served word, the wider side, since a second list drifts from `/bin` and the project is not released; narrowing it later refuses scripts that run."
9. **L7. A policy binds one name** (What the docs must say): Fix text, in the `shell.md` bullet: "a policy on `/bin/<word>` binds that name alone; to deny a program, deny each of its names, `/bin/python` and `/bin/python3`, `/bin/js`, `/bin/node`, `/bin/bun` and `/bin/qjs`."
10. **L8. Decision 6's list** : Fix text: after "the system actor (decision 4)", insert "the consultation's refusal (`base.py:3863`)".
11. **L9. Two promises with no test** (decisions 11, 14): Fix text, in `tests/programs/test_word_scripts.py`: "`test_a_first_line_argument_of_help_reaches_the_program`: `#!/usr/bin/python3 --help` hands `['--help', '/work/s.py']` to the double, and part 7's manual is not answered." Decision 14 gains: "Its two halves are the program's and are pinned by `test_a_script_its_program_may_not_read_shows_no_text`; a file changed between the reads is not tested, since only the program's own read would show it."

## Checked and found clean

- Every `path:line` of "What the code does today" and "Builds on" (READ). The vfs probe and the start probe reproduce (EXECUTED).
- Every cited decision of parts 2, 3, 5, 6 and 9 says what this part says it says (READ).
- Precedence of the shell's names over a served word; `env` with a served word; the system actor, `arguments=`, the depth and the policies before the read (questions 1 and 2).
- No NUL, no runner flag and no host keyword reaches wasiverse through a first line (question 4).
- The word's step is the step a typed word meets, judged after the script's (question 3).
- The run place, the budgets and the deadline are part 5's and part 6's (question 6).
- Nothing is asked of wasiverse; nothing could move to vfs's side.
- Voice, one line a paragraph, no placeholder, links resolve (READ).

## Disposition

M1: Fixed: decision 2 bounds a line naming a served word at `FIRST_LINE_BYTES`, 254 bytes, and a longer one answers `vfs.wrong_kind`, 126, "bad interpreter: the #! line is longer than 254 bytes" (`_LONG_LINE_DETAIL`, decision 5), while a shell line keeps decision 13's answer at any length; decision 13's title names the word and the argument as what reaches the program; "Not checked" carries the long-word probe's result; `test_the_longest_first_line_taken_and_the_first_refused` pins 254 taken and 255 refused. The figure is 254, not the fix text's 255: `BINPRM_BUF_SIZE` is 256 bytes and `#!` takes two of them.

M2: Fixed: "Earlier decisions this reverses" gains "Part 6 decision 6, in form alone", in the fix text's words; the plan's row was given its half by the plan's keeper.

L1: Fixed: decision 5, `bash FILE`'s call narrows with `assert not isinstance(loaded, WordScript)`.

L2: Fixed: Tests, `tests/shell/test_lookup.py:578` stores and `:613-622` asserts `#!/usr/bin/ruby`.

L3: Fixed: decision 12 cites the jq probe (EXECUTED) and POSIX `awk` (READ); "Left as it is" says `jq` refuses a byte-order mark, 3; `jq` is struck from "Not checked".

L4: Fixed: decision 8's reason, in the fix text's words.

L5: Fixed: decision 2, a `#!` argument not encodable as UTF-8 answers row 3; a case in `test_the_longest_first_line_taken_and_the_first_refused`.

L6: Fixed: choice 1 says the wider side and why.

L7: Fixed: "What the docs must say", the `shell.md` bullet names each of a program's names.

L8: Fixed: decision 6 lists the consultation's refusal (`base.py:3863`).

L9: Fixed: `test_a_first_line_argument_of_help_reaches_the_program` added; decision 14 says what pins its halves and why a change between reads is not tested.

## Verdict

Not yet: M1, the `#!` line handed to the program is bounded only by `source_bytes`, and decision 13 misstates what reaches the program; M2, part 6 decision 6 is rewritten without an amendment on record. On `a6077d02`, SHA-256 beginning `348cb76bd090`.
