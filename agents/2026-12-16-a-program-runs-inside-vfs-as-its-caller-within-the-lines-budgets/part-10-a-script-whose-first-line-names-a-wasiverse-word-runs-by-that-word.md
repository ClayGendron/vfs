# A stored script whose first line names a wasiverse word runs by that word, as its caller

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for wasiverse 0.1.0 and for `/bin` as spec 5 built it. It is part 10 of [the plan](plan.md). It was reviewed twice on 2026-12-22 and amended to answer every finding of [the review](reviews/part-10-spec-review.md), whose standing verdict is "Fit to build". It was built on 2026-12-22, and [Built](#built) says where the code departs from the text of that review. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe, beside its output. Three probes were written for this part. The program probe is [how_each_program_takes_a_script_named_by_its_first_line](probes/release-0.1.0/how_each_program_takes_a_script_named_by_its_first_line.py), which ran wasiverse alone. The kernel probe is [a_first_line_runs_its_word_as_one_more_exec_of_its_entry](probes/release-0.1.0/a_first_line_runs_its_word_as_one_more_exec_of_its_entry.py), which ran a prototype of decision 8 over vfs. The entry probe is [a_hidden_bin_and_a_carriage_return_met_by_a_first_line](probes/release-0.1.0/a_hidden_bin_and_a_carriage_return_met_by_a_first_line.py), which ran the same prototype with decision 9.

## The outcome wanted

A caller keeps a script for a program in vfs, marks it executable, and runs it by its path, as on Linux.

```
$ cd /work
$ head -1 report.py count.awk check.pl | grep '#!'
#!/usr/bin/env python3
#!/usr/bin/awk -f
#!/usr/bin/perl -w
$ ./report.py a b                      # python3 runs /work/report.py with the words a and b
$ ./count.awk three.txt
3
$ printf x | ./check.pl | cat
```

- **From Python it is the same call**: `await fs.exec("/work/report.py", ["a", "b"], cwd="/work", authority=alice)`.
- **The first line picks the word, and the word runs the file.** `./count.awk three.txt` is `awk -f /work/count.awk three.txt`.
- **Every check a stored script passes today is kept, in its order.** Then the word is judged as if it were typed. So a caller who may not run `/bin/perl` may not run a script that names it.
- **The program reads the script itself, as the caller.**

## Builds on

- **Spec 5, built on `spec-5-side-specs`**: `_exec_script_streams`, which runs a stored script in a new shell as its caller (`src/vfs/base.py:4300-4343`, its [part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)); the reading and the checks of the script (`src/vfs/shell/scripts.py`); and `_exec_core`, which judges an entry of `/bin` and runs it (`src/vfs/base.py:4070-4294`).
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**: `ShippedWord.program` (its decision 1), the words added at the start by `_programs_ready()` inside `_tools_ready` (5), and the branch of `_run_word` that calls `run_program` (7, 8). What a word is handed, refused and answered is all there.
- **Through part 6**: the file calls of parts [3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md), and the budgets and the place of [part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md). This part decides nothing of them.
- **[Part 9](part-9-python3-runs-a-script-with-numpy-and-pandas-and-one-stored-file-imports-another.md)** serves `python` and `python3`, and **[part 11](part-11-node-runs-a-javascript-program-and-one-stored-file-imports-another.md)** `node`, `bun`, `js` and `qjs`. Until each lands, a first line that names its words answers as today.

The build order is parts 2 to 6, 9 and 11, and then this one. It needs part 6 alone: decision 15 says what moves if it lands sooner.

## Terms

The plan's terms hold. This part adds four.

- **A first line**: the bytes of a stored script from `#!` to the first newline, or to the end.
- **The interpreter**: what a first line names. Here it is a path, such as `/usr/bin/perl`.
- **The option**: the rest of the first line after the interpreter, as one word. It is what Linux hands the interpreter before the script's path.
- **A word script**: a stored script with the executable bit whose first line names a word that a program runs.

## What is so today

- **A script whose first line names a program answers 126, `vfs.wrong_kind`**, "/usr/bin/python3: bad interpreter: No such file or directory" (`src/vfs/shell/scripts.py:210-247`; `tests/base/test_exec_scripts.py:421-426`). After part 6 that is still so, though the word itself runs.
- **The order of the checks**: the system actor; a call made while a policy is asked; `arguments=`; the words and variables over 64 MiB; the depth of `exec`; the policies; then the script's text is read, and its executable bit, its size and its first line are judged (READ, `base.py:4316-4343`, `scripts.py:55-93`). The read takes one level of the depth.
- **The bit and the size come before the first line.** A script over `source_bytes`, 1 MiB by default, answers 137.

EXECUTED by the program probe, each program handed what Linux hands an interpreter: the option as one word, the script's full path, then the caller's words.

| First line | Handed | What happened | Calls on the script |
|---|---|---|---|
| `#!/usr/bin/perl -w` | `-w /work/s.pl "x y" -z` | ran with warnings; `$0` is the path; both words arrived. Without `-w` handed, Perl read it off the line itself | 1 `stat`, 1 `read` |
| `#!/usr/bin/awk -f` | `-f /work/s.awk data.txt` | ran; the caller's words are its files, `-z` among them | 1 `read` |
| `#!/usr/bin/jq -f`, `#!/usr/bin/sed -f` | the same shape | ran over input, and `jq` over a named file | 1 `read` |
| `#!/usr/bin/env node`, an ES module | `/work/s.mjs "x y" --inspect` | ran; `process.argv` is `node`, the path, the words. So did a `.js` file and one with no extension | 1 `stat`, 1 `read` |
| `#!/usr/bin/env node`, a file that uses `require` | `/work/common.js x` | `SyntaxError`, 1. The same file without its first line ran | 1 `stat`, 1 `read` |
| `#!/usr/bin/env bun`, a `.ts` file | `/work/types.ts x` | ran | 1 `stat`, 1 `read` |
| `#!/usr/bin/env python3` | `/work/s.py "x y" -z` | ran, with `helpers.py` beside it imported; `sys.argv` is the path and the words | 3 `stat`, 4 `read` |
| `#!/usr/bin/python3 -u -B` | `"-u -B" /work/noext` | "unknown option -u -B", 2 | none |
| `#!/usr/bin/awk`, with no `-f` | `/work/s.awk data.txt` | the path is read as a program: a syntax error, 2, as on Linux | none |

- **Each program takes the script by its path, and standard input stays the caller's.** Every program of the table skips the `#!` line, but `node` over a CommonJS file.
- **A byte-order mark before the first line**: Perl and Python ran the file. `awk` ended 2 and `node` 1, each with a syntax error.
- **Linux keeps 253 bytes of a first line after `#!`** and drops the rest without a word (EXECUTED on this machine's kernel, 6.18, [review_r2_how_long_a_first_line_linux_takes](probes/part-10/review_r2_how_long_a_first_line_linux_takes.py)).

## The problem

Scripts for Python, Perl and awk are written with a first line, and an agent that writes one runs it by its path. Here that answers "bad interpreter", though the word is in `/bin`. The first line is a caller's text. So it must reach nothing a typed word cannot, and must skip no right, policy or budget that a typed word meets.

## Decisions

### Which first lines are taken

1. **The words a first line may name are the entries of the file system's catalogue that name a program**: a `ShippedWord` whose `program` is not `None`. All of them, and not only the four of the plan's row: `#!/usr/bin/jq -f`, and `#!/usr/bin/sed -f` once part 8 serves `sed`. A tool of the application, a shell word other than `bash` and `sh`, `utils`, and a word whose program is not downloaded are not taken. Reason: one fact decides which words run, and a second list would drift from it. A word that makes no sense there, such as `rev`, reads the script as its input, as on Linux (EXECUTED). Choice 1 gives the other side.
2. **An interpreter given as a path names the word that is its last part.** The path must begin with `/`, and its folders are not read: `/usr/bin/python3`, `/bin/python3` and `/usr/local/bin/python3` all name `python3`. No stored file at such a path is ever looked for. Reason: `bash` and `sh` are read so today, vfs has no `/usr/bin`, and nobody who may write a file at one of those paths takes over a script.
3. **The option is the rest of the line, as one word, and it is never split.** Blanks, which are spaces and tabs, are trimmed at both ends, and any inside are kept. Nothing left means no option. So `#!/usr/bin/python3 -u -B` hands one word, which Python refuses in its own words. Reason: Linux does this, so a script fails here as it fails there. Choice 2 gives the other side. **An option that ends in a blank which is no space or tab is refused.** One that ends in a carriage return answers `vfs.wrong_kind`, 126, "bad interpreter: the #! line ends in a carriage return; save the script with Unix line ends". One that ends in any other, such as the no-break space U+00A0, answers the same kind and status, "bad interpreter: the #! line ends in a blank that is no space or tab". This is a use of decision 4's kind, judged after the length. Linux makes such a blank part of the option. Here that does harm: a path of vfs drops the blanks at the end of a name, so `awk -f` and one of them opens the working directory as its program, reads nothing, and exits 0 with nothing printed (EXECUTED on the build). So every first line of a program that ends in such a blank answers 126.
4. **`env` is taken with one word after it and nothing else**: `#!/usr/bin/env python3`. With an option before the word or anything after it, as in `#!/usr/bin/env -S awk -f`, the call answers `vfs.wrong_kind`, 126, "bad interpreter: env is taken here with the program's name alone; for an option write #!/usr/bin/awk <option>", with the word that was named, and nothing runs. Reason: `-S` has a quoting language of its own, and the path form carries the one option a script needs. The answer names the fix, as the one for `bash -e` does.
5. **A first line that names such a word and is longer than 253 bytes after `#!` is refused**, `vfs.wrong_kind`, 126, "bad interpreter: the #! line is longer than 253 bytes". This is judged before decision 4's rule and before that of the last blank. Reason: Linux cuts such a line silently, and a cut option runs something else. Without a bound the option could be as long as the script, 1 MiB, and Python prints an option it does not know whole.
6. **Every other first line answers as it does today, at any length**: the shell's own forms, a name with no `/`, `python3.13`, `env` alone, an interpreter or a word after `env` that ends in a carriage return, and a word after `env` that holds a `/`, which is looked for as it stands and is no word's name. The last two each answered "bad interpreter", 126 (EXECUTED, the entry probe).

### How it is built

7. **The reader says what the line names, and the file system decides whether that is a word.** `read_stored_script` and `run_stored_script_streams` may answer a `FirstLine`, a frozen dataclass with `slots=True` in `src/vfs/shell/scripts.py`:

    | Field | What it holds |
    |---|---|
    | `word: str` | the name to look for |
    | `option: str \| None` | decision 3's word |
    | `absent: ResultError` | today's "bad interpreter" answer for this line, given where no such word serves the caller |
    | `misuse: ResultError \| None` | the answer of decision 3's last blank, of decision 4 or of decision 5, where one applies |

    `_check_shebang` makes one wherever it answers "No such file or directory" today for a path or for a word after `env`. A name with no `/` and `env` with no word keep their answer as it is. The script's text is dropped with it. The line's length is counted in UTF-8 with `surrogatepass`, so a lone surrogate does not raise. `bash FILE` reads no first line (`check_shebang=False`) and never meets one, so its call narrows with an `assert` (`src/vfs/shell/host.py:1023-1032`). Reason: `scripts.py` sits below the catalogue and must not import it, and a script for the shell then costs exactly what it costs today.
8. **A word script is one more pass of `_exec_core`, at the word's own entry.** After its `with exec_depth():` has ended, `_exec_script_streams` hands a `FirstLine` to `_exec_first_line`, which does the following:

    - it awaits `self._tools_ready()`, since the words are added at the start and nothing before may have asked for `/bin`;
    - it takes `self._catalogue.entries.get(line.word)`, and answers `absent` where that is not a word of decision 1, then `misuse` where there is one;
    - it answers `await self._exec_core("/bin/<word>", (option, script, *words), arguments=None, stdin=stdin, cwd=str(cwd), env=environment, authority=authority, guard=guard, interpreter_absent=line.absent)`, with no first word where there is no option.

    So the word is judged and run by the code that judges and runs it when a caller names it: its right, the root's masks, the policies, the bounds on input, the depth, the place, the budgets and the answer. Nothing is written twice. The prototype did this with no other change, by `exec`, by a line, on `PATH`, in a pipe and from a shell script (EXECUTED, the kernel probe).
9. **`_exec_core` gains one keyword, `interpreter_absent: ResultError | None = None`, the answer to give where the entry at the path is not there for this caller.** Where it is set, and `_bin_entry` answers `None`, which is an unmarked file, or a refusal whose failure is of kind `vfs.not_found`, whatever path that failure names, `_exec_core` answers `ExecStreams((), run_of(refused("exec", interpreter_absent)))` there and then. It looks at nothing the word answers once it has begun. Two reasons:

    - A refusal beneath a hidden folder names the folder and not the entry: with `/bin` or `/` closed, `/bin/perl` answers `vfs.not_found` at `/bin` (EXECUTED, the entry probe).
    - The system can delete `/bin/awk` and store a script there. One whose own first line names `awk` then looked for its interpreter without end, since no level of the depth is held between two looks (EXECUTED, the kernel probe). With the keyword it looks once and answers 126 (EXECUTED, the entry probe). A stored file is never an interpreter here.
10. **The script is handed by its full path, and the word is its own name.** `./s.pl` typed in `/work` hands `/work/s.pl`, and `#!/usr/bin/env node` runs `node`. The caller's words follow, unchanged. Reason: a shell script's `$0` is its full path here, a full path never begins with `-`, and a program that looks for files beside the script finds the folder whatever the directory.

### What it is judged by

11. **A word script needs what each of its two halves needs, and the script's half is judged first.** The caller needs `read` at the script and its executable bit, and `read` at `/bin/<word>`. EXECUTED for the second half, by the kernel probe and by the entry probe:

    | The caller at `/bin/<word>` | Answer |
    |---|---|
    | `read` | the program runs |
    | `list` | `vfs.permission_denied`, 126, at `/bin/<word>`; a line prints "Permission denied" |
    | nothing, at the word, at `/bin` or at `/`: a named caller | `absent`: "bad interpreter", 126, at the script |
    | nothing, at any of the three: a caller with no name | `vfs.unauthenticated`, 126, at `/bin/<word>` |

    So `vfs.not_found` at the judgement of the entry becomes `absent`, whether the word, `/bin` or `/` is what is hidden, and every other answer stands as it is. A grant of `read` at `/bin/<word>` opens the word under each of the three (EXECUTED). Where the root masks `exec`, a script on another mount answers `vfs.unsupported`, 126, at `/bin/<word>`, and a shell script beside it runs (EXECUTED). A root whose `/bin` is not written answers `absent` too. Reason: a caller is told of a hidden word what it is told of one that is not there. 126 and not 127, because the script was found, and today's answer is 126. Choice 3 gives the other side.
12. **Policies are asked of both, in one call.** They see the `ExecStep` of the script, the `ReadStep` of its text, and then an `ExecStep` at `/bin/<word>` whose words are those the program is handed. A policy that denied `/bin/perl` stopped a script that names it, by `exec` and in a line (EXECUTED). There is one row of the call log for the `exec`, with the read and the program's file calls beneath it, and its mounts name the root as well as the script's own. Reason: a first line must not be a way round a rule about a program.
13. **Everything else follows from decision 8, and four of its results are worth naming.**
    - **It counts one level of the depth of `exec`**, as a typed word does, since the level the read took is given back first.
    - **It holds no machine of the shell.** It takes a run place, with part 5's budgets and deadline.
    - **The working directory is the call's**, and not the script's folder, as on Linux.
    - **An option `--help` prints the word's manual and runs nothing**, as `perl --help` typed does. A `-Xhost` option of Python's is refused by part 9's decision 11.

### The script is read twice

14. **vfs reads the script to find its first line, and the program then reads it for itself, as the caller.** The program is handed a path and at most 253 bytes of the text. Reason: handing over the text would need the provider to answer one path from memory, and the program's own read proves that the caller may read what runs.
    - **A script changed between the two reads runs as the program reads it**, by the word the first read named. One deleted or closed between them is the program's own "can't open file". Linux opens a script twice in the same way.
    - **The first read is bounded by `source_bytes`**, and a word script past it answers 137. The way out is to type the word, `python3 big.py`, which has no such bound. Reason: the bit, the size and the first line come from one read, and a second read for every script is a high price for a rare file.
    - **A script that is not UTF-8, or holds a NUL, answers "cannot execute binary file", 126**, as today.

### The build

15. **It is one pull request, after parts 9 and 11.** Where it lands before either, the end-to-end test of that part's word is written by that part: `test_a_python_script_runs_by_its_first_line` by part 9, and `test_a_node_script_runs_by_its_first_line` by part 11. Each of the two parts says so. No code moves. Every test on a double names `perl`, `awk` or `jq`, which part 6 serves.
16. **A CommonJS file keeps its `SyntaxError`, and the page says so.** A script for `node` that has a first line must be an ES module: `.mjs`, or `import` and no `require`. Reason: part 11's decision 5, that vfs does not change the bytes of a file before it runs. It is wasiverse's to mend, and part 11 lists it among the asks.

## Security

- **What a first line can choose**: which served word runs, and one word of at most 253 bytes handed to it. Both could be typed by the same caller.
- **What it cannot name**: a stored file, a tool of the application, `utils`, a word closed to the caller, or a word a policy denies.
- **To close a program is what part 6 says it is**: to close each of its words. Every script that names one of them is then closed with it.
- **Two things a hidden word gives away, each no more than that the application downloaded a program.** The answers of decision 3's last blank and of decisions 4 and 5 are given before the word's right is asked. And a caller with no name is told `vfs.unauthenticated` of a hidden word, and "bad interpreter" of one that is not downloaded (EXECUTED, the entry probe). It is told so because signing in may open the word. Nothing runs and no file is named.
- **A script another caller wrote runs with the rights of whoever starts it**, as a shell script does and as an imported file does. Part 9's warning about shared folders holds here.

## Cost

The multiplier is the verb call, 150,000 a day, of which the plan assumes 1,500 are runs of a program. The dearest case is taken: every run is a word script.

| What a word script adds to the same word typed | Arithmetic | Bound |
|---|---|---|
| the read of the script | 1 `read`, 2 for a body stored as bytes: 1,500 to 3,000 a day | at most `source_bytes` + 1 bytes, dropped before a place is asked for |
| the judgement of the script and of its read | 2 policy steps, 3 for a body stored as bytes, and one row of the call log for each read | 3,000 to 4,500 steps a day |
| the judgement of the word | nothing more: `exec` of a typed word makes the same | |

- A shell script pays nothing. It makes the reads and steps it makes today.
- The first word script of a process waits for the start of `/bin`, as the first listing of `/bin` does, for at most `TOOLS_START_WAIT_MS`, one second.
- No lock and no transaction is held across a run, and nothing is added to a write, an index pass or a rebuild.
- `source_bytes` is spec 5's figure, and a host may raise it.

## Left as it is

- **The shell's forms of a first line**, and `bash s.py`, which runs any text as the shell.
- **`python3 s.py`**, which needs no executable bit and reads no first line in vfs.
- **How a line hands input to a stored script**: gathered whole, up to 16 MiB, where it is connected.
- **A byte-order mark**: vfs drops it to read the first line, and the program meets it in the file.
- **A fact for part 4 or its page: a program's write to a name that ends in a blank lands on the name without it.** `perl` opened `x` and a carriage return to write, and replaced the stored file `x` (EXECUTED by [the code review](code-reviews/part-10-code-review.md)). It is vfs's path rule, which every verb follows, and `programs.md` does not say so.
- **An ask of wasiverse: `awk -f` of a folder exits 0 and prints nothing.** wasiverse does it alone, with no file of vfs beneath it (EXECUTED by the same review). `jq` and `perl` say "Is a directory" over the same provider.

## Tests

Each is written and seen failing before its code, and counts or states, never times.

- `tests/shell/test_first_line.py`, new, calls `read_stored_script` over a double of the router, with no program:
  - `test_what_each_first_line_names`: the word, the option and no misuse for `#!/usr/bin/env python3`, `#!/bin/python3`, `#! /usr/local/bin/python3`, `#!/usr/bin/python3 -u` with tabs and blanks around it, `#!/usr/bin/python3 -u -B`, `#!/usr/bin/awk -f`, a line behind a byte-order mark, a line with no newline, and a body of bytes; and `absent` equal to today's answer for each.
  - `test_a_name_that_can_be_no_word_keeps_todays_answer`: `#!/usr/bin/perl` and `#!/usr/bin/env python3`, each with a carriage return, and `#!/usr/bin/env /usr/bin/perl`. The name keeps its carriage return or its `/`, there is no misuse, and `absent` is today's answer.
  - `test_env_with_an_option_or_a_second_word_is_a_misuse`: `env -S awk -f`, `env python3 -u` and `env -i perl`, each with the word in the fix.
  - `test_an_option_that_ends_in_a_blank_a_path_drops_is_a_misuse`: a carriage return after `-f` and alone, and `-f` with U+00A0, U+2003 or U+000B, each with its words.
  - `test_each_first_line_of_the_page_names_a_word_of_its_program`: the page's table of first lines, held to the reader.
  - `test_the_longest_first_line_taken_and_the_first_refused`: 253 bytes and 254; bytes and not characters counted; a long `env -S` line, which answers the length; and a lone surrogate, which does not raise.
  - `test_the_shells_forms_and_the_nameless_lines_answer_as_before`: `#!/bin/bash`, `#!/bin/bash -e`, `#!/usr/bin/env bash`, `#!`, `#!python3`, `#!/usr/bin/env`, and `#!/bin/bash` followed by 300 blanks give text or a refusal, and no `FirstLine`. `bash FILE`'s reading returns the text of a file that begins `#!/usr/bin/perl`.
- `tests/programs/test_word_scripts.py`, new, through `exec` and `cli`, on the double part 6 makes for `tests/programs/test_words.py`, which moves to `tests/programs/conftest.py` if it is not there yet:
  - `test_a_word_script_hands_its_word_the_option_the_path_and_the_words`: `#!/usr/bin/perl -w`, by `exec`, by `./s.pl 'a b' c`, by its full path, on `PATH`, in a pipe and from a shell script. Each is one call of `perl` with `-w`, `/work/s.pl` and the words, with the input, the directory and the environment `exec` of `/bin/perl` is handed; and no byte of the script is in any of them.
  - `test_the_first_call_of_a_file_system_can_be_a_word_script`: a new file system over a storage that holds the script, and nothing asked of `/bin` before.
  - `test_each_check_before_the_first_line_is_kept_in_its_order`: the system actor, `arguments=`, words over 64 MiB, the depth at its budget and a policy's denial, each with the storage read zero times; then no `read`, no bit, and a body over `source_bytes`. The double is called zero times in all.
  - `test_a_script_needs_the_word_to_be_open_to_its_caller`, the leak test: decision 11's table, by `exec` and in a line, with a grant at `/bin/perl` to one caller. It is run three times, with the posture of `none` at `/bin/perl`, at `/bin`, and at `/` with `/work` opened. The double is called for the granted caller alone, and, for a named caller, the hidden word's answer equals that of a word not downloaded; for one with no name it is `vfs.unauthenticated`. One case more: a root that masks `exec`, with the script on another mount, answers `vfs.unsupported`, 126, at `/bin/<word>`, with the double called zero times.
  - `test_a_word_that_no_program_runs_is_a_bad_interpreter`: a word not downloaded, `utils`, `grep`, an application's tool, `python3.13`, and a root whose `/bin` is not written.
  - `test_a_stored_file_at_the_words_entry_is_never_the_interpreter`: the system deletes `/bin/perl` and stores there a script whose first line names `perl`. A script that names `perl`, and that file itself, each answer 126 with the storage read a fixed number of times.
  - `test_a_misuse_runs_nothing`: decision 3's carriage return and decisions 4 and 5, with their words.
  - `test_policies_are_asked_of_the_script_its_text_and_the_word`: the three steps in order, the word's with the words it is handed, under one `exec` row. A denial at `/bin/perl` for one caller stops that caller's script and not another's.
  - `test_a_word_script_counts_one_level_of_depth`: 1 inside the double, and a call entered one below the budget runs.
  - `test_a_word_script_takes_a_run_place_and_no_turn_of_the_shell`.
  - `test_a_help_option_prints_the_manual_and_runs_nothing`.
  - `test_what_the_word_refuses_its_words_it_refuses_a_first_line`: `#!/usr/bin/python3 -Xhost=1` answers what the word typed answers, and no program runs.
  - `test_the_shells_scripts_ask_nothing_new`: a script of the shell makes one `ExecStep`, and `bash FILE` none.
  - `test_a_word_script_through_a_session_passes_the_guard`: the read of the script is the guard's, `run_program` is handed the guard, and a stream past its share is saved.
- `tests/programs/test_word_script_runs.py`, new, on real programs, with one caller at `read_write` on `/work` under a posture of `none`, and `read` at `/bin`:
  - `test_a_perl_script_runs_by_its_first_line`, `test_an_awk_script_runs_by_its_first_line` and `test_a_jq_script_runs_by_its_first_line`, each marked with its program: the path, the words, a pipe on both sides, and a status that is not 0.
  - `test_a_python_script_runs_by_its_first_line`, marked `programs("python")` and `slow`: `sys.argv`, and `helpers.py` beside it imported from another directory. Beneath the `exec` row stand one `read` more than the count part 9's decision 20 gives for `python3 /work/s.py` with one sibling.
  - `test_a_node_script_runs_by_its_first_line`, marked `programs("js")`: an ES module prints its words, and a CommonJS file exits 1 with a `SyntaxError`.
  - `test_a_script_its_program_may_not_read_shows_no_text`, marked `programs("perl")`: a policy tells the two `ReadStep`s of the script apart by their order, lets the first by and denies the second. The run fails, no line of the script is on either stream, and the `Run` holds the refusal as a warning.

The cases that name `python3` in `tests/base/test_exec_scripts.py:420-427` and `tests/shell/test_lookup.py:662-674` stand unchanged, since a test with no `programs` marker sees no program (part 6, decision 23).

## Scope

In: `src/vfs/shell/scripts.py` (`FirstLine`, `FIRST_LINE_BYTES`, the two new details, `_check_shebang`, the answer types); `src/vfs/shell/host.py` (the answer type of `run_stored_script_streams`, the `assert` of `bash FILE`); `src/vfs/base.py` (`_exec_script_streams`, `interpreter_absent` on `_exec_core`, the docstring of `exec`); the three new test files; `documentation/reference/programs.md` and `documentation/reference/shell.md`.

Out: what each program does with a script, parts 6, 9 and 11; a stored WebAssembly module, part 12; a tool or a stored file as an interpreter; `env -S`.

## What the docs must say

- `documentation/reference/shell.md`, "Running a Stored Script": the sentence on `#!` lines names three outcomes: the shell, a program's word, or 126. It gives the forms of decisions 2 to 5 with one example each, and links to the section below.
- `documentation/reference/programs.md` gains "A script that names its program", after the words:
  - the first line for each: `#!/usr/bin/env python3`, `#!/usr/bin/env node`, `#!/usr/bin/perl -w`, `#!/usr/bin/awk -f`, `#!/usr/bin/jq -f`;
  - one option, as one word, and no `env -S`;
  - that a script needs Unix line ends, since a first line that ends in a carriage return is refused, as is one that ends in another blank that is no space or tab;
  - that the file needs its executable bit and the caller `read` at the file and at the word, so closing a word closes the scripts that name it; and what a named caller, and one with no name, are then told;
  - that a script runs with the rights of the caller who runs it, whoever wrote it;
  - that policies are asked of the script and then of `/bin/<word>`, whose `args` hold the option, the script's path and the caller's words, so one `exec` is two `ExecStep`s and a rule about a program is written at its entry;
  - that a script for `node` with a first line must be an ES module, since a CommonJS file with one is a `SyntaxError`;
  - that a script over `source_bytes` is run by typing the word, and that `awk`, `jq` and `node` do not take a byte-order mark.
- The docstring of `exec`, where it says that unsupported `#!` interpreters are refused, and the module docstring of `scripts.py`.

## Earlier decisions this reverses

- **Spec 5's part 8**: its decision 12, row 3, and decision 13, for a line that names a program's word. For such a script alone, its decisions 1, 20 and 26 also give way: no machine starts, and the text that runs is the one the program reads.
- **The text of 2026-12-17**: the mapping of served words handed to the reader; `WordScript`; `_run_word_streams`, a second way to the run; a word every caller holds whatever the posture; and `--help` handed to the program.

## Not checked

- What `sed` does with a byte-order mark on 0.1.0.
- The Postgres leg. This part adds no statement of its own.
- macOS and Windows.

## Choices to confirm

1. **Which words a first line may name.** The side taken: every word a program runs (decision 1). The other side names Python's, JavaScript's, `perl` and `awk` alone, a second list that leaves `jq -f` and `sed -f` scripts at 126.
2. **Whether the option is split.** The side taken: no, as Linux does (decision 3), with `env -S` refused by name (decision 4). The other side splits on blanks, as macOS does, so that `#!/usr/bin/python3 -u -B` runs here and not on Linux. It can be added later, since every such line fails today.
3. **What a script answers when its word is hidden from the caller.** The side taken: what it answers for a word that is not there, 126, at the script (decision 11). The other side passes on the word's own `vfs.not_found`, 127, which reads as if the script were missing.

## Built

Built on 2026-12-22. Departures: an option that ends in a carriage return, or in another blank that is no space or tab, is refused with 126 and is not handed to the word (decision 3). The first build refused the carriage return alone, and the code review found the other blanks to reach the same end. The reviewed text handed it on, since `awk` ended 2 over the prototype's provider. Over the built one the name folds to the working directory, and `awk` exits 0 having printed nothing (EXECUTED on the build). `test_an_option_that_ends_in_a_blank_a_path_drops_is_a_misuse` and `test_a_misuse_runs_nothing` hold it. `awk -f` of a folder, typed, still exits 0 in silence, which is wasiverse's to mend.

`_exec_first_line` is a method of its own beside `_exec_script_streams`, which hands it what the first line names (decision 8).

`jq` fails on a byte-order mark, as `awk` and `node` do (EXECUTED on the build), and the page says so.

A script for Python with one file beside it takes 15 verb calls, one `read` more than the 14 of the word typed, which `test_a_python_script_runs_by_its_first_line` holds.

A root that is not written holds no word where its storage never held one. Over a storage whose `/bin` an earlier file system wrote, a root now mounted read-only runs the words stored there, by a first line as when they are typed (decision 11).

## One line

A stored script whose first line names a program's word, by a path with one option or by `env` alone, passes every check spec 5 gives a script and then runs as one more `exec` of that word's entry in `/bin`, handed the option, the script's full path and the caller's words.
