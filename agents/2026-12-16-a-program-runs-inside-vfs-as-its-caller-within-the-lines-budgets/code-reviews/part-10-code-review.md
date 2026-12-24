# Code review of "a stored script whose first line names a wasiverse word runs by that word, as its caller"

2026-12-22, round 1. A fresh review of one commit, `4a2c6433`, over its parent, against [part 10](../part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md) with its `## Built` section, whose [spec review](../reviews/part-10-spec-review.md) came before it. The tree was a detached worktree, clean at the commit before and after. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 40 minutes and was not used up. EXECUTED means it was run over the commit with wasiverse 0.1.0 and a full program store; READ means the cited file was read.

EXECUTED at the commit: the three new test files with `tests/base/test_exec_scripts.py` and `tests/shell/test_lookup.py`, 115 passed on two workers, the real programs and Python among them; `tests/lint`, 58 passed; `ruff check`, `ruff format --check` and `ty check` at zero over `src` and `tests`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `4a2c6433` Run a script by the word its first line names. 8 files, 906 lines added and 27 removed: `src/vfs/shell/scripts.py`, `src/vfs/shell/host.py`, `src/vfs/base.py`, two pages of the documentation and three new test files.
- Parts 2 to 6, 9 and 11 are reviewed on their own. What this part shows of them is under Notes.

## Disposition

2026-12-22, on the working tree above `4a2c6433`. Every finding is taken.

- Low 1: closed by the fix text. `_check_shebang` refuses wherever `option != option.rstrip()`, with the words of before for a carriage return and the review's words for the rest. The test is renamed `test_an_option_that_ends_in_a_blank_a_path_drops_is_a_misuse`, and holds U+00A0, U+2003 and U+000B. It was seen failing first. Decision 3 and both pages say so.
- Low 2: closed by the fix text on the page. `test_a_script_needs_the_word_to_be_open_to_its_caller` now holds the line of a caller with no name, "Permission denied", with the word, `/bin` and `/` hidden in turn. The behaviour stood, so it passed at once.
- Low 3: closed by the fix text, as a paragraph of the section.
- The notes: the write to a name that ends in a blank, and `awk -f` of a folder, are recorded in the spec under "Left as it is", as facts for other work.

## Verdict

Lands. No High and no Medium finding. Three Low findings, each a line or two, are best applied before the pull request.

## Findings

### Low 1. An option that ends in another blank still runs a folder as its program and exits 0

- **Where**: `src/vfs/shell/scripts.py`, `_check_shebang`, the line that makes `torn`, `option.endswith("\r")`.
- **What happens**: decision 3 refuses a carriage return because a path of vfs drops the blanks at the end of a name, so `awk -f` opens the working directory. The path rule is `str.strip()` on each segment (`src/vfs/paths.py:672`), which drops more than that one byte. The other blanks reach the same end.
- **Evidence**: EXECUTED. `#!/usr/bin/awk -f` followed by U+000B, U+000C, U+001C, U+0085, U+00A0 or U+2003, over `{ print 1 }` and a file of three lines, each exited 0 with both streams empty and no error. U+00A0, the no-break space, is the one that a copy from a web page brings.
- **Fix**: refuse by the rule that does the harm. Spaces and tabs are already trimmed, so `option != option.rstrip()` is true for exactly these. Keep today's words for a carriage return, and for the others answer "bad interpreter: the #! line ends in a blank that is no space or tab". Add U+00A0 to `test_an_option_that_ends_in_a_carriage_return_is_a_misuse`.

### Low 2. The page says a hidden word is a bad interpreter to every caller, and it is not to one with no name

- **Where**: `documentation/reference/programs.md`, "A Script That Names Its Program": "A name that is no such word, or that is hidden from the caller, is a `bad interpreter`", and "The answer is then a `bad interpreter` for a caller to whom the word is hidden".
- **What happens**: a caller with no name is answered `vfs.unauthenticated`, and a line prints "Permission denied". Decision 11 rules it so, and the docstring of `exec` says "a named caller". The page alone leaves it out.
- **Evidence**: EXECUTED, with `/bin/perl` at a posture of `none`: a named caller read "/usr/bin/perl: bad interpreter: No such file or directory", and an anonymous one "/work/s: Permission denied".
- **Fix**: write "hidden from a named caller" in the first sentence, and end the second with "`Permission denied` for one who may only list it, and for a caller with no name."

### Low 3. The page does not say whose rights a script runs with

- **Where**: the same section. The page says it of an imported file, for Python and for JavaScript, and not of the script itself.
- **What happens**: a script that another caller wrote reads and changes whatever its runner may. That is right, and is what the spec's Security section says, but running a file by its path is the plainest way to meet it.
- **Evidence**: EXECUTED. A Perl script written by one caller and run by another printed a file that the runner alone may read. Its writer, running it, was told "No such file or directory".
- **Fix**: add "**A script runs with your rights, whoever wrote it.** Anyone who may write the file chooses what it does with them, so read a script of another caller before you run it."

## The questions put to this part

- **Is the refusal of the carriage return right?** Yes. The harm it stops is real: `awk -f` and that byte, typed, exits 0 and prints nothing (EXECUTED). An answer that names the cause is better than each program's own words.
- **Is it too wide?** A little, and it is worth keeping. `#!/usr/bin/perl -w` with that byte runs on Linux and prints its output (EXECUTED), and `perl` typed with the same option runs here. Only Perl is lost, the page and the message both give the fix, and one rule for every program is easier to hold than a list of those that forgive the byte.
- **Is it too narrow?** Not for a carriage return with no option. `#!/bin/python3` with that byte is refused by its name, 126, and nothing runs. It is too narrow for other blanks, which is Low 1.
- **Whose is the silent exit of `awk -f` over a folder?** Neither part 3's nor part 6's. wasiverse alone, with no file of vfs beneath it, does the same: `awk -f sub t`, where `sub` is a folder, exited 0 with nothing printed (EXECUTED). `jq` and `perl` over the same provider say "Is a directory", so the provider answers rightly and the `awk` of wasiverse drops the error. It is an ask of wasiverse. Linux's `mawk` says "read error" and exits 2.
- **What is the one `read` more?** It is the kernel's own read of the script, `read_stored_script`, which finds the bit, the size and the first line. It is needed: the program's own read comes later, and nothing else could name the word. It is bounded by `source_bytes` + 1 bytes and not by the length of a first line, as decision 14 rules. A script a little over 1 MiB answered 137, and the word typed ran it (EXECUTED).

## The lenses

- **Contract**: every decision from 1 to 16 was traced to its line. The page's example was run as printed and answered as printed. The byte-order mark was run for five programs: Perl ran, `awk` ended 2, `jq` 3 and `node` 1, and Python's was READ from the spec's probe. A script with an option of `-nf` for `jq`, one with Windows line ends after a clean first line for `awk` and for `jq`, and a script that rewrites itself between two runs all behaved as the page and decision 14 say.
- **Scale**: no statement, lock or transaction is added. A shell script pays nothing. The text of a word script is dropped before a run place is asked for (READ).
- **Tests**: 18 mutations were made in a copy of the tree and run against `tests/shell/test_first_line.py` and `tests/programs/test_word_scripts.py`. All 18 were caught. They were: each of the two halves of `interpreter_absent` removed and the refusal kind ignored; `_tools_ready` not awaited; a word with no program taken; the misuse dropped, and judged before the word; the directory, the environment and the guard lost; the authority replaced by the system's and by none; one more level of depth held; the bound moved by one, and counted in characters; an `env` option forgiven; the carriage return found only when alone; and a path after `env` read as a name. The tests of `test_word_script_runs.py`, written after the code, hold what the double cannot, and the count of 15 calls is held exactly.
- **Ownership**: the reader says what a line names, and the file system decides whether it is a word. The word is judged by the one `_exec_core`, so nothing about a run is written twice. No move is proposed.
- **Adversarial**: 29 first lines were run through the real programs. `/bin/perl/`, `../bin/perl`, `perl`, `/bin/PERL`, a stored script, `utils`, `cat`, `sed`, `env` with a variable, with `-S`, with `-` and with a second word, a name with a zero-width space or a no-break space, an empty line and a line of blanks were each refused with 126. `/bin/../bin/perl`, `//perl`, `/bin/bash/perl` and `/bin/node/env perl` ran `perl`, since the folders are not read. A file that is only a first line ran. A script whose option is its own path ran once and did not loop.
- **Against the word typed**: five script names, among them one with a blank, one that begins with `-`, one with both quotes and one that is not ASCII, gave the same bytes as the word typed with the full path: the name, the words, an empty word, standard input, the directory and a variable. The keywords of the two runs were equal but for the time left and the two objects made for each run. A pipe of three, three at once in the background, `xargs`, `time` and `command` all ran.

## Security

- **No right is widened.** The run is one more pass of the code that judges a typed word, with the caller's own authority and guard. A word closed, listed, hidden by itself, by `/bin` or by `/`, denied by a policy, or masked by the root did not run through a script. The mutations that hand on another authority or no guard are caught.
- **A tool, `utils` and a stored file cannot be named.** With `/bin/perl` deleted and a script stored there, the answer is 126 after one look. With a folder there, it is 126, "is a directory".
- **The system actor, a call from inside a policy and `arguments=` are refused** before the script is read (EXECUTED).
- **A NUL or a lone surrogate cannot be stored in a text file by `write`**, which refused both. A body of bytes that holds a NUL is refused as binary (READ).

## Notes, which ask nothing of this commit

- **The commonest Windows line end gets the poorer message.** `#!/usr/bin/env python3` and a carriage return answers "python3\x0d: bad interpreter: No such file or directory", with no word on line ends, where the rarer case with an option names the fix. Decision 6 keeps today's answer. Giving both the same words would be a kindness and would change that decision.
- **Linux's bash 5.2 answers 127, "cannot execute: required file not found"**, for an interpreter that is not there (EXECUTED). 126 is decision 11's and is older than this part.
- **For part 4, or for the page: a program's write to a name that ends in a blank lands on the name without it.** `perl` opened `x` and a carriage return to write, and replaced the stored file `x` (EXECUTED). It is the path rule of every verb, and `cat` follows it too. `programs.md` does not say so, and a program that reads names from a file with Windows line ends would meet it.
- **For wasiverse: `awk -f` of a folder exits 0 in silence**, as above.

## Not reached

- The Postgres leg, macOS and Windows. The spec lists the three as not checked.
- What `sed` does with a byte-order mark, since no part serves `sed` yet.
- A file system closed while the script is being read.
- `scripts/docs.sh check`, which the pull request runs.
