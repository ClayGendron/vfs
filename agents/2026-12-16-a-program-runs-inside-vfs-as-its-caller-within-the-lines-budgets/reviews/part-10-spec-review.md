# Spec review: A stored script whose first line names a wasiverse word runs by that word, as its caller

Dated 2026-12-22. Round 1 of at most 2 on the text rewritten that day, by a fresh reader that did not write the spec. The review of the text of 2026-12-17, which stood in this file, is in git at `eace1796`. The text read is [part 10](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md), judged against [the plan](../plan.md), [part 6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) in full, parts 9, 11, 12, 13 and 14 where they meet it, the tree at `14eed554`, and wasiverse 0.1.0. Seven questions came with it and no answer, summary or expected verdict. The box was 30 minutes and every step was reached inside it. Both saved probes were run again: [the kernel probe](../probes/release-0.1.0/a_first_line_runs_its_word_as_one_more_exec_of_its_entry.txt) and [the program probe](../probes/release-0.1.0/how_each_program_takes_a_script_named_by_its_first_line.txt) each printed exactly what is saved. Two throwaway probes drove the kernel probe's prototype further: named and unnamed callers with the word, `/bin` and `/` closed, and first lines that hold a carriage return, a NUL and `env` with a path. They show what the tree's `_exec_core` answers; the parts between are not built. Labels: EXECUTED means a probe was run; READ means the file cited was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Buildable as written?** Yes, but for three places. The rule that finds a hidden word does not match what the tree answers (H1). A line whose option ends in a carriage return is given two answers (M2). `env` followed by a path is not placed (L1).
2. **Facts.** Every `path:line` checked holds at `14eed554`, and every EXECUTED claim rerun holds. Two statements are false: that a hidden word always answers `absent` (H1), and that decisions 4 and 5 are the one thing a hidden word gives away (M1).
3. **Rights and security.** Nothing runs or is read by a first line that typing the word would not run or read (EXECUTED for a posture, a grant and a policy). A caller does learn more: which programs are downloaded, though all of `/bin` is hidden (H1, M1). No loop was found once decision 9 stands: a stored file is never an interpreter, no served word starts another, the door offers no `exec` (READ, part 13), and a shell script that starts a word script is held by the depth. Every refusal has a kind and a status.
4. **Tests.** Each would fail before its code. The leak test closes only `/bin/<word>`, so it passes with H1 in the build, and its last clause cannot hold for a caller with no name (M1). M2 and L1 have no test.
5. **Scale.** Bounded: one ranged `read` more, two for a body of bytes, at most `source_bytes` + 1 each, and no loop over input. The table leaves out the policy step and the log row of the read (L2).
6. **Contradictions.** None with the plan's rulings, or with parts 6, 9, 11 and 13. Part 12 still builds on `WordScript`, a name this text removes; part 12 is being rewritten, so this is a note.
7. **Premortem.** Below. The likeliest is H1.

## Decisions, one line each

- 1, which words: holds.
- 2, the last part of a path: holds; L1 for a path after `env`.
- 3, one option, unsplit: holds (EXECUTED); M2 at its end.
- 4, `env` with one word: holds.
- 5, 253 bytes: holds; the saved kernel run kept 253 of 254 and more (READ, its output).
- 6, every other line: M2.
- 7, `FirstLine`: holds. `scripts.py` does sit below the catalogue. Both answers are bounded, since `misuse` is given only for a served word.
- 8, one more `_exec_core`: holds. `_tools_ready` starts nothing on a closed file system and waits one second at most (READ, `src/vfs/base.py:6568-6600`).
- 9, `as_interpreter`: the reason holds (EXECUTED, the endless look). Its shape changes with H1.
- 10, the full path: holds.
- 11, both halves judged: H1 and M1.
- 12, policies asked of both: holds (EXECUTED); L3 for the pages.
- 13, what follows: holds.
- 14, two reads: holds. A text body with a NUL cannot be stored as text (EXECUTED), so the check of a body of bytes is enough.
- 15, the order: holds; L4.
- 16, CommonJS: holds (EXECUTED), and agrees with part 11 decision 5.

## Acceptance criteria, countable as written

- `test_first_line.py`: countable; add M2's and L1's cases.
- `test_word_scripts.py`: countable, but for the leak test (H1, M1).
- `test_word_script_runs.py`: countable. Its posture of `none` with `read` given back at `/bin` is the one arrangement in which H1 does not show.
- The cases said to stand in `tests/base/test_exec_scripts.py` and `tests/shell/test_lookup.py` are at the lines given, and `absent` keeps their words.
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) asks for none, so this is a note.
- The scope: one landing, three files of `src/`, green at its end.
- Dependencies: spec 5, on its branch; parts 2 to 6, 9 and 11, not built; each named so. L4 for part 9.

## Scale and the production posture

No statement, transaction or lock is added. At 1,500 runs a day the dearest case is 3,000 bounded reads and 4,500 policy steps, a rounding error beside 150,000 calls. A line that uses no word script pays nothing. The first read is dropped before a place is asked for.

## Constitution and CLAUDE.md checks

The part composes the namespace's own verbs and adds no primitive. The `assert` for `bash FILE` narrows and does not validate, since `check_shebang=False` cannot make a `FirstLine`. No numpy, no designed scale cap: 253 bytes is Linux's figure and `source_bytes` is the host's to raise.

## Premortem

1. A host closes `/` and grants one folder. Every Perl script there answers 127, "No such file or directory", for a file its caller can list. H1.
2. A file saved on Windows, `#!/usr/bin/awk -f` and a carriage return, prints "can't open file" with an invisible name, and the builder and the page disagree on whether that is meant. M2.
3. The start of `/bin` fails or takes over a second, and the first scripts of a process answer "bad interpreter" until it is tried again. A typed word answers 127 then, by spec 5's rule. A note.

## Findings, most severe first

**H1. Where `/bin` itself is hidden, a word script answers 127, `vfs.not_found` at `/bin`, and not `absent`** ([decision 11](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#what-it-is-judged-by)). The rule there is "a refusal of kind `vfs.not_found` whose path is the word's entry". A refusal beneath a hidden folder names the first hidden folder, so its path is `/bin`. EXECUTED, over the tree's `_exec_core`, with the prototype's rule, which is the text's:

| Posture | Script names | Answer to a named caller |
|---|---|---|
| `none` at `/bin/perl` | `perl`, downloaded | 126, "bad interpreter", at the script |
| `none` at `/bin`, or at `/` with `/work` granted | `perl`, downloaded | 127, `vfs.not_found`, at `/bin`; a line prints "/work/p: No such file or directory" |
| the same | `python3`, not downloaded | 126, "bad interpreter", at the script |

Closing `/` and granting folders is the ordinary way to close a file system. There the caller is told that a script it can list is not there, which is what choice 3 decided against. The two answers also tell a caller which programs the host downloaded, while typing `/bin/perl` and `/bin/python3` answers the same for both. No named test catches it. Comparing paths has a second fault: it reads the finished `Run`, so it must also tell a refusal at the entry from anything the program met. Fix text, decision 9 in place of `as_interpreter`:

> **9. `_exec_core` gains one keyword, `interpreter_absent: ResultError | None = None`, the answer to give where the entry at the path is not there for this caller.** Where it is set, and `_bin_entry` answers `None` (an unmarked file) or a refusal whose failure is of kind `vfs.not_found`, whatever path that failure names, `_exec_core` answers `ExecStreams((), run_of(refused("exec", interpreter_absent)))` there and then. It looks at nothing the word answers once it has begun. Reason: a refusal beneath a hidden folder names the folder and not the entry, and an unmarked file run as a script could look for its interpreter without end.

Decision 8 hands `interpreter_absent=line.absent`. Decision 11's sentence becomes: "So `vfs.not_found` at the judgement of the entry becomes `absent`, whether the word, `/bin` or `/` is what is hidden, and every other answer stands as it is." The table's row "nothing, a named caller" gains "at the word, at `/bin` or at `/`". The Scope names the new keyword. `test_a_script_needs_the_word_to_be_open_to_its_caller` runs its table three times, with the posture of `none` at `/bin/perl`, at `/bin`, and at `/` with `/work` granted.

**M1. A caller with no name learns which programs are downloaded, and the text and its test say otherwise** ([Security](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#security), [Tests](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#tests)). Decision 11 gives such a caller `vfs.unauthenticated` at `/bin/<word>` for a hidden word, and `absent` for a word not downloaded. EXECUTED with `/bin` closed: a script naming `perl` answered `vfs.unauthenticated`, one naming `python3` answered "bad interpreter", and typing either path answered `vfs.unauthenticated` for both. So the first line tells what typing does not. Security says decisions 4 and 5 are the "one thing a hidden word gives away". The leak test asks that "the hidden word's answer equals that of a word not downloaded", which cannot pass for this caller. Little is lost by it: a program's name and nothing of a file. Fix text for Security:

> **Two things a hidden word gives away, each no more than that the application downloaded a program.** The answers of decisions 4 and 5 are given before the word's right is asked. And a caller with no name is told `vfs.unauthenticated` of a hidden word, and "bad interpreter" of one that is not downloaded. It is told so because signing in may open the word. Nothing runs and no file is named.

The test's last clause becomes "and, for a named caller, the hidden word's answer equals that of a word not downloaded; for one with no name it is `vfs.unauthenticated`". Closed by the two sentences.

**M2. A line that ends in a carriage return after an option has two answers** ([decisions 3 and 6](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#which-first-lines-are-taken)). Decision 6 lists "a line that ends in a carriage return" among those that answer as today, 126. By decisions 1 to 3, `#!/usr/bin/perl -w` and a carriage return names `perl`, and only spaces and tabs are trimmed, so the option is `-w` and that byte, and it runs. EXECUTED in the prototype: Perl was handed `-w\r` and ran; `awk` was handed `-f\r` and ended 2, "can't open file". A builder must choose, and no test holds either. Fix text: in decision 6, "a line that ends in a carriage return" becomes "an interpreter, or a word after `env`, that ends in a carriage return". Decision 3 gains: "A carriage return at the end is part of the option, as on Linux: `#!/usr/bin/awk -f` saved with Windows line ends hands `-f` and that byte, and `awk` fails in its own words." `test_what_each_first_line_names` gains that line, `test_the_shells_forms_and_the_nameless_lines_answer_as_before` gains or keeps `#!/usr/bin/env python3` with the byte, whose answer is `absent`, and the page says that a script needs Unix line ends. Closed by the text and the two cases.

**L1. `env` followed by a path is not placed** ([decisions 2 and 6](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#which-first-lines-are-taken)). `#!/usr/bin/env /usr/bin/perl` runs on Linux. Decision 2 reads the last part of an interpreter given as a path, and does not say whether a word after `env` is read so. The prototype answered 126 as today (EXECUTED). Fix text, in decision 6's list: "a word after `env` that holds a `/`, which is looked for as it stands and is no word's name". One case in `test_first_line.py`.

**L2. The cost leaves out a policy step and a row** ([Cost](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#cost)). The kernel probe shows three steps for a word script against one for the word typed. Fix text, the second row: "the judgement of the script and of its read | 2 policy steps, 3 for a body stored as bytes, and one row of the call log for each read | 3,000 to 4,500 steps a day".

**L3. The pages do not tell who writes a policy that a script asks twice** ([What the docs must say](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#what-the-docs-must-say)). A policy that counts or limits `ExecStep`s sees two for one `exec`. Fix text for the `programs.md` list: "that policies are asked of the script and then of `/bin/<word>`, whose `args` hold the option, the script's path and the caller's words, so one `exec` is two `ExecStep`s and a rule about a program is written at its entry".

**L4. Part 9 does not say that it writes this part's Python test** ([decision 15](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#the-build)). Part 11 does (READ, its "Builds on"). Part 9 names a `#!` line only as out of its scope. Fix text: "This part does not land before part 9. Where it lands before part 11, that part writes `test_a_node_script_runs_by_its_first_line`, and says so."

**L5. No test holds the answer where the root masks `exec`** ([decision 8](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md#how-it-is-built)). A script on `/work` then passes its own checks and is refused at the word, `vfs.unsupported`, 126 (READ, `src/vfs/base.py:4121-4123`), while a shell script beside it runs. Fix text, a case of `test_a_script_needs_the_word_to_be_open_to_its_caller`: "a root that masks `exec`, with the script on another mount: 126, `vfs.unsupported`, at `/bin/<word>`, and the double is called zero times".

## Checked and found clean

- By `exec`, by a relative and a full path, on `PATH`, in a pipe and from a shell script, the word is handed the option, the script's path and the words (EXECUTED, the rerun).
- A denial at `/bin/perl`, a grant to one caller and a posture of `list` each decide a word script as they decide the word (EXECUTED).
- The level of depth taken by the read is given back before the word's own check (EXECUTED: 0 by `exec`, 1 in a line).
- The caller's input is gathered for a script as for a word: `exec_takes_input` answers yes for any path outside `/bin` and `/mcp` (READ).
- An option `-Xhost...` reaches part 9's refusal, which reads the words up to the first that is not a flag (READ). An option `--help` is a leading `--help` to `_exec_shipped` (EXECUTED).
- The guard, the caller's authority, the environment and the directory are handed on as the first call received them, so the second gate judges the same values (READ).
- Notes: part 12's text names `WordScript` and is to follow this one's names. What `#!/usr/bin/sed` answers with `sed` not downloaded follows part 8's entry, when that text is rewritten.

## Disposition

Dated 2026-12-22. Every finding is answered in the spec. What is new in the text was run by [the entry probe](../probes/release-0.1.0/a_hidden_bin_and_a_carriage_return_met_by_a_first_line.txt), the prototype with decision 9 as amended.

- **H1**: fixed, by the fix text. Decision 9 is `interpreter_absent: ResultError | None`, applied where `_bin_entry` answers; decisions 8 and 11, the table, the Scope and the leak test follow. EXECUTED with `none` at `/bin/perl`, at `/bin` and at `/`: a named caller got 126, "bad interpreter", at the script each time, for a word downloaded and for one that is not, and the unmarked file at the entry was looked at once.
- **M1**: fixed, by the fix text, in Security and in the leak test's last clause. EXECUTED for a caller with no name under the three postures.
- **M2**: fixed, by the fix text. A carriage return is part of the option, and one at the end of an interpreter or of a word after `env` answers as today. Decisions 3 and 6 and the page say so. One departure: the case of `env python3` with the byte is in a new test, `test_a_name_that_can_be_no_word_keeps_todays_answer`, and not in `test_the_shells_forms_and_the_nameless_lines_answer_as_before`, since that one holds that no `FirstLine` is made and this line makes one, whose `absent` is the answer.
- **L1**: fixed, by the fix text, in decision 6, with its case in the same new test.
- **L2**: fixed, by the fix text.
- **L3**: fixed, by the fix text, in the list for `programs.md`.
- **L4**: fixed, with a departure. The fix text forbids this part to land before part 9. Part 9's Tests now say instead that it writes `test_a_python_script_runs_by_its_first_line` where this part lands first, as part 11 says of its own. So decision 15 is true as written, and the order stays free.
- **L5**: fixed, by the fix text, as a case of the leak test, and in decision 11. EXECUTED: 126, `vfs.unsupported`, at `/bin/perl`, and the shell script beside it ran.

## Round 2

Dated 2026-12-22. Round 2 of 2, on the amended text in the working tree over `14eed554`, by the same reading that made round 1. The spec was read again whole, with the line added to [part 9](../part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md). [The entry probe](../probes/release-0.1.0/a_hidden_bin_and_a_carriage_return_met_by_a_first_line.py) was read and run again, and printed exactly what is saved (EXECUTED).

- **H1**: closed. Decision 9 judges at `_bin_entry` and by the kind alone; decisions 8 and 11, the Scope and the leak test follow it. EXECUTED under a posture of `none` at `/bin/perl`, `/bin` and `/`: a named caller got one answer, 126 at the script, for `perl` downloaded and `python3` not. A grant at `/bin/perl` opened the word under each. The unmarked file at the entry was looked at once.
- **M1**: closed. Security names both things given away, and the test's last clause sets the caller with no name apart (EXECUTED under the three postures).
- **M2**: closed. Decisions 3 and 6 now give each line one answer, and the probe shows each of them. The departure is right: `#!/usr/bin/env python3` with the byte is a word after `env`, so decision 7 makes a `FirstLine` of it, and the test round 1 named holds that none is made. The new test, `test_a_name_that_can_be_no_word_keeps_todays_answer`, holds the name, the lack of a misuse, and `absent`.
- **L1**: closed, in decision 6 and in the same new test (EXECUTED: 126, as today).
- **L2**: closed.
- **L3**: closed.
- **L4**: closed. The departure is better than the fix text: part 9's Tests now say that it writes `test_a_python_script_runs_by_its_first_line` where this part lands first (READ), as part 11 says of its own, so decision 15 is true and the order stays free.
- **L5**: closed, as a case of the leak test and in decision 11 (EXECUTED: 126, `vfs.unsupported`, at `/bin/perl`; the shell script beside it ran).

New findings: none. The amendments were looked at for what they add. A word both hidden and under a masked root answers `absent`, since `_bin_entry` is asked before the mask (READ, `src/vfs/base.py:4105-4123`), so the mask gives nothing away to a named caller. An `env` line with an option whose word ends in a carriage return also answers `absent`, since the catalogue is asked before `misuse`. No use of the old keyword is left in any part. Still open: nothing.

## Verdict

2026-12-22, re-read on the amended text in the working tree: Fit to build. This is the standing verdict; round 1's was "Not yet: H1, and with it M1 and M2".
