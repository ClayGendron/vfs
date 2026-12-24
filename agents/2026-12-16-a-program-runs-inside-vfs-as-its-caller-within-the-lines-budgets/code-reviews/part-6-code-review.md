# Code review of "`exec` of a wasiverse word runs it as the caller, and a line can type the word"

2026-12-22, round 1. A fresh review of one commit, `1486d204`, against [part 6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) with its `## Built` section. The tree was a detached worktree, clean before and after. The first mutations were made there and undone from copies; the later ones, and every fix, were tried in copies of the tree. The method is five lenses in order, a try at refuting each finding, and the security lens.

EXECUTED at the commit, with a full program store, on two workers: `tests/programs/test_words.py`, `tests/programs/test_word_runs.py`, `tests/test_catalogue_programs.py`, `tests/documentation/test_programs_page.py` and `tests/test_suite_guards.py` without its test of the workflow, 132 passed; `tests/lint` and `tests/shell/test_refusal_words.py`, 151 passed. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs`, `base.py`, `catalogue.py` and `tests/programs/test_words.py`.

## Scope

- `1486d204` Run a downloaded program when `exec` names its word, and let a line type the word.
- 31 files: `src/vfs/programs/words.py` (new), the start and the closure of `exec` in `src/vfs/base.py`, `src/vfs/catalogue.py`, `src/vfs/tools.py`, `src/vfs/programs/caller_files.py`, `src/vfs/shell/host.py`, `src/vfs/shell/unavailable.py`, their tests, one new page and five changed ones.

## Acceptance criteria against evidence

- Decisions 1 to 6, the entries and the start: met. 112 entries with nothing downloaded and 135 with everything, EXECUTED on memory and on SQLite.
- Decisions 7 to 12, the run and what it is handed: met, EXECUTED through `exec`, a line, a script and a session.
- Decisions 13 to 15, the answer: met, EXECUTED for an exit, output, verb calls, the deadline, input past the bound and a reserved variable with real programs; the other rows by the double.
- Decision 16, what a run was refused: met as the text stands. The amended rule hides more than its reason needs (M1), and the page and two docstrings promise more than the code keeps (M2).
- Decisions 17 to 19, in a line: met, EXECUTED.
- Decisions 20 to 22, the names: met, EXECUTED, with a file and a directory standing at two words' paths before the start.
- Decision 23, the suite: met. A test with no marker sees no program.
- Every test the spec names exists, and none reads a clock.

## Findings, most severe first

- **M1 (Contract: the amended decision 16). A closed or missing file whose name begins with a dot is read in silence, in any folder, and the reason given for the wide rule does not hold.** `src/vfs/programs/caller_files.py:1348`, `_is_a_start_miss`. `vfs.not_found` is also what a caller who holds nothing at a file is answered, so the rule hides refusals and not only absences.
  - EXECUTED: with a posture of `none` at `/w/.env`, `perl -e 'open F,".env"; print "done\n"'` exits 0, prints `done`, and leaves no warning. The same line over a missing `nofile` leaves one. So the one sign of what the program did not read is gone.
  - Choice 7 of the plan says that the narrower rule, a dot name in the caller's home alone, "would bring back the warnings of a search". EXECUTED: it does not. The names the dot half of the rule left out were recorded over 23 lines of `rg` (plain, `-uuu`, `--hidden`, `--files`, `--type`, in a folder, and beneath one with `.git` and `.gitignore`), `sqlite3`, `jq`, `awk`, `perl` with modules, `rev`, `du`, `diff` and `less`. The one name not asked for by the line itself was `$HOME/.sqliterc`, for a named caller, and `/.sqliterc` for one with no name, whose `HOME` is `/`. `rg` missed only `/etc/gitconfig`, which `HOST_FOLDERS` holds.
  - It is Medium because a program that prints its own error still does, a refused change is kept, and `vfs.permission_denied` is kept.
  - **The fix**, EXECUTED on a copy, where every line above that was quiet at its start stayed quiet, `.env` was shown again for `jq`, `awk`, `diff` and `rg -f`, and `test_words.py` and `test_caller_files.py` passed, 171 in all with the two tests below. `CallerFiles.__init__` takes `home: str | None = None` and keeps `self._home = None if home is None else normalize_path(home)`. `_refused` calls `_is_a_start_miss(fact, path, self._home)`. The function takes `home: str | None` and ends:

    ```python
    folder, _, name = key.rpartition("/")
    settings = name.startswith(".") and (folder or "/") == home
    return settings or any(_within(key, folder) for folder in HOST_FOLDERS)
    ```

    `run_program` hands `home=dict(env).get("HOME")`, which the closure has already set to the caller's own home or `/`. The docstring of `evidence`, decision 16, choice 3, `## Built`, choice 7 of the plan and the sentence of the page then say "a name that begins with a dot in the caller's home".
  - **The test**, seen failing at the commit (`[] == ['/work/.env']`) and passing with the fix: `test_only_a_programs_settings_in_its_home_may_be_missing_in_silence`. `/work/a` is put; the double opens `/home/ann/.sqliterc` and `/work/.env` to read and exits 0; the paths of `ran.errors` are `["/work/.env"]`. The row `"/work/.rc"` leaves `test_an_absent_host_folder_is_no_warning`.
- **M2 (Contract: breach, in text). "Each change that was refused is a warning" is false of a change refused as the file is opened, and it is written where a reader is told to rely on it.** `documentation/reference/programs.md:82`, the docstring of `exec` at `src/vfs/base.py:3886`, and `src/vfs/programs/words.py:14`. Part 4's decision 23 keeps nothing of a refusal made at the open, "because the program is told".
  - EXECUTED: `perl -e 'open F,">/ro/f"; print F 1; close F; print "done\n"'`, with `/ro` at `read`, exits 0 with `done`, nothing on standard error and no warning. The same for a new file in `/ro`, in a folder that is not there, in a closed folder, for `+<`, and for a caller with no name. An `unlink`, a `mkdir`, a `rename` and an append refused there each leave one. A Perl script that does not check `open` is common, and the page names Perl as a program whose warning is "the only sign".
  - The code follows part 4, and keeping the fact would warn on every read of a database the caller may only read, since `sqlite3` opens it to write first (`sqlite3 /ro/f .tables` is quiet today, EXECUTED). So the text is what is wrong.
  - **The fix.** On the page, in place of "Each change that was refused is a warning, and so is each file that could not be read or listed.": "Each save, new folder, rename and delete that was refused is a warning, and so is each file that could not be read or listed. A file that could not be opened for writing is not one: the program is told at once, and a Perl script that does not check `open` goes on and exits 0. Write `open(...) or die $!`." In both docstrings: "Each save, rename and delete refused to it is a warning; a file it could not open to write is told to the program alone".
- **L1 (Tests: survived mutants). Two lines can be changed with every test green.** The code is right in both.
  - `src/vfs/programs/words.py`, `run_program`: with `hold_bytes=1 << 40` nothing fails, so the bound on unsaved bytes could be lost and a program could fill the host's memory. **What closes it**, seen failing under the mutation: `test_a_run_holds_no_more_unsaved_bytes_than_its_budget`, `shell_budgets={"memory_bytes": 8 << 20}`, one `exec`, and `double.runs[0].files._hold_bytes == 8 << 20`.
  - `src/vfs/catalogue.py`, `_program_word`: with `manual(program)` in place of `manual(word)`, `/bin/rev` would hold the manual of `utils` and no test sees it, since the two tests that read a manual use `jq` and `jaq`, which share one. **What closes it**: in `test_a_words_entry_holds_the_manual_wasiverse_ships_and_its_hash`, `shipped_catalogue().with_programs({"rev": "utils"}).entries["rev"].manual == shared_wasiverse().manual("rev")`; the two texts differ, EXECUTED.
- **L2 (Contract: breach, in text). "A line goes on after a program in every case below" is false of a deadline, and so is what follows from it.** `documentation/reference/programs.md`, "How a Program Ends". A program in a line shares the line's deadline. EXECUTED with a deadline of 2 s: `perl -e '... print "partial\n"; while(1){}'; echo after` ends the line, 124, with no `after`, none of the program's output and an empty standard error; from `exec` the same program answers `partial` and its reason. **The fix**: "A line goes on after a program in every case below but one: a program in a line shares the line's deadline, so when it passes the line ends too, and what the program had written is not shown. Use `timeout` to stop a program sooner."
- **L3 (Contract: gap, in text). The page does not name the four device paths a program meets.** `documentation/reference/programs.md`, "Names a Program Cannot Open". EXECUTED: `/dev/stdin`, `/dev/stdout` and `/dev/stderr` are listed in `/dev` and refused `EINVAL`, so `echo q | jq -R . /dev/stdin` exits 2, `rg` over `/` exits 2 with three warnings, and only `awk` writes `/dev/stderr`, by itself. `perl` cannot open `/dev/null` to write, "Operation not permitted", and does the same under wasiverse alone. **The fix**, one paragraph: "A program cannot open `/dev/stdin`, `/dev/stdout` or `/dev/stderr`, though `awk` writes to `/dev/stderr`: write `-` where the program takes it. `rg` over `/` meets the three, and exits 2. `perl` cannot open `/dev/null` for writing; use `>/dev/null` in the line."
- **L4 (Contract: gap). `vfs sh` prints nothing of a program's lost change.** `src/vfs/cli.py:106`, `_write_run_output`, writes the two streams, and the errors only of a line that failed. EXECUTED: `perl -e 'unlink "/ro/f"; print "said\n"'` prints `said` there and no more. The reply over MCP does show it, `WARNING /ro/f: Permission denied`, EXECUTED. A shell word never needed this, since it prints its own refusal. Printing every warning would print what `2>/dev/null` hid, so the smallest **fix** is a sentence on the page: "`vfs sh` prints a line's two streams and not its warnings; read them from Python or over MCP." Printing them there is work of its own.
- **L5 (Contract, small, in text).** The row of status 2 on the page says "its words, input or variables were refused"; input past its bound and words past theirs answer 137, as the page says above it. Drop "input". The page names `node`, which no line can run until part 11.
- **L6 (Ownership). `PWD` is dropped twice.** `program_environment` (`src/vfs/programs/words.py`) drops what `_named_environment` (`src/vfs/shell/host.py`) has dropped on the only path that reaches it; its removal fails no test. **The fix**: `env=dict(env)` at the call and the function removed, or, where a later part hands variables that did not pass `start_environment`, a test that calls the function with `PWD`.

## Questions put to this review

- **`yes | head`: both statuses are right.** EXECUTED: 137 for an output budget of 4,096 to 131,072 bytes, 141 from 1 MiB up. What the program wrote is handed on when it ends. Where all of it fits in what the pipe holds, the program has finished writing before `head` leaves, so its own status stands, as in bash, where `(head -c 4096 /dev/zero; exit 5) | head -c1` answers `5 0`. Where it does not fit, the writer meets a closed pipe and answers 141, as bash's `yes` does. An `awk` that prints 70,000 bytes and exits 7 answered 7, and one that prints 200,000 answered 141. No change is asked for.
- **`du /bin` and `rg` over `/`: neither is a defect of this part.** The name `/bin/:` is spec 5's and its refusal is wasiverse's rule for a name (part 3's decision 23), and the page states it. The three warnings for `/dev/std*` are true refusals, `vfs.invalid`, of a path the shell alone serves; hiding them would hide why `jq . /dev/stdin` failed. The page should name them (L3).
- **The dot rule**: a rule is needed, and the narrower one serves (M1).
- **Where a refusal shows**: as a warning of the `Run`, which is what decision 16 says. The commit message says "on the line's standard error", which is false: a refused `unlink` left standard error empty, EXECUTED. The message is worth correcting if the commit is squashed.
- **An application's tool and a program's word**: neither can shadow the other. `add_tool` refuses the 31 names before and after the start, and a tool stored under one by an earlier version is written over, EXECUTED.

## Lenses

### Contract

Each decision was read beside its lines, with the departures of `## Built`. The table of words, the names a tool cannot take and the errnos are held to the code by tests. Also checked by running: `ln` answers "Not supported", `df` prints the sandbox's figures, `system`, backquotes, `kill` and `awk`'s pipes are refused, a `--help` that comes first runs nothing, and `rg` reads a pipe only with `-`. From "Not checked": a run through a session with the guard, and ten lines of three programs at once.

### Scale

EXECUTED on SQLite, by counting statements. A first `ls /bin` on a new database takes 271 statements, almost all of them its tables. A file system with every program over a database that holds the 112 takes 56 and writes the 23 in one batch. A warm start takes 34, and its 4 inserts are the call log's: no entry is written. A warm start with no program takes the same 34 and leaves the 23 rows. A line that types no program takes 8 statements with 112 entries or with 135. A typed `rev` takes 26, the log's own included, whatever is downloaded. No statement grows with the words but the one read of the entries, whose list is chunked by the storage.

### Tests

28 mutations. 21 were caught, one of them, the check of a changed tool, by `tests/mcp/test_serve.py`. Two that survived are L1 and one is L6. One is the breadth of the dot rule, which M1's test closes. Three change no answer of a program: the guard in place of the file system for `HOME`, the name a dropped task is logged under, and the depth counted around a program that can start nothing; the shell's own words were not in that mutation's test files.

### Ownership

`vfs.programs.words` stands on a rung of its own between `vfs.programs.limits` and `vfs.base`, and `vfs.catalogue` and `vfs.tools` read `vfs.programs.store` beneath them, as the spec says. `src/vfs/base.py` is 7,202 lines and `words.py` 225. One field on `ShippedWord` and one branch in the closure are the whole of the new dispatch. Beside L6, nothing is duplicated.

### Adversarial

EXECUTED, each through a file system:

- A word closed by `none` was tried by 26 spellings: bare, `/bin/jq`, `/bin/../bin/jq`, `//bin//jq`, `./jq` in `/bin`, `command`, a subshell, a pipe, `xargs`, `env`, `timeout`, a variable, `cp` and `mv` of the entry, `bash /bin/jq`, `utils jq`, `PATH=`, `sudo`, `nohup`, `hash`, `eval`, `exec`, `bash -c`, `source`, `find -exec` and Perl's `system`. None ran it, and none showed that it is there. A stored script, `bash FILE`, a `#!` line, a session's line and a session's `exec` did not either. A word held at `list` answered 126 by every route, as `tr` does.
- Ten lines of three programs each at once over four places: ten right answers and no place held after. A cancel in the middle of an endless `awk`, a deadline and `timeout 1` each gave the place back. A program in a line of 1.5 s ended at 1.50 s.
- A file system closed under a running Perl: each later file call was refused, the program ended by itself, and one warning said so.
- A manual that raises at the start fails the first call and leaves `/bin` with no program from then on. It takes a release of wasiverse with a missing manual, so it is a note.

Not reached: Postgres, a real fork, and a program that waits on a policy past its deadline inside a line.

## Security

The method is `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The blocks read against are access control, resource and file handling, and data leakage.

- Boundary: a caller against a closed word. Control: the `stat` of `_bin_entry` and the policies, before `run_word`. `rejected`: the spellings above.
- Boundary: a caller's program against what the caller may not reach. Control: `CallerFiles`, each call a verb as the caller. `rejected`: a closed file was not read by `..`, a relative path, `/proc/self/root`, `/dev/fd`, `rg -uuu /`, `opendir`, or `sqlite3`'s `attach`; `rg --hidden` did not name it; a write, a delete, a rename and a `mkdir` in a folder held at `read`, and a write over `/bin/jaq`, were refused and changed nothing.
- Boundary: the system actor. `rejected`: `exec` as the system answers `vfs.invalid`, 2, and `who` is the caller's at every call.
- Boundary: the host's environment and the text of its errors. `rejected`: `run_async` is handed the caller's variables alone, and a fault's text goes to the log.
- What a refusal hides from its own caller: `confirmed`, low, M1 and M2. No right is widened by either.

## Standards checks

- Tests first: the red runs of this commit were not reproduced. M1's test was seen failing at the commit.
- The constitution: no primitive is added and each file call is a verb judged as the caller.
- The production posture: no statement grows with a batch, and no lock or transaction is held across a run.
- Tooling: comments of two lines at most, imports at the top, no spec number in the code, and each `assert` narrows.

## Disposition

2026-12-22, on the working tree above `30db289f`.

- M1: closed. `CallerFiles` takes `home`, and a dot name is left out in that folder alone. `test_only_a_programs_settings_in_its_home_may_be_missing_in_silence` was seen failing for a named caller and for one with no name, over a closed file and a missing one. Decision 16, choice 3, `## Built` and choice 7 of the plan say so. The page's sentence, "a name that begins with a dot", is still the wide rule: the section "Files" is corrected in another tree.
- M2: closed in the docstrings of `exec` and of `vfs.programs.words`. The page's sentence is corrected in another tree.
- L1: closed by `test_a_run_holds_no_more_unsaved_bytes_than_its_budget` and by one more check in `test_a_words_entry_holds_the_manual_wasiverse_ships_and_its_hash`, each seen failing under its mutation.
- L2: closed on the page, in the opening of "How a Program Ends" and in the sentence on what a stopped program had written.
- L3: closed by a paragraph under "Names a Program Cannot Open".
- L4: not built. It is listed under Scope in part 6 as separate work, with the fact.
- L5: closed. "input" left the row of status 2, and the row of 137 names it. `node` stays, since part 11 serves it.
- L6: closed. `program_environment` is removed, and `start_environment` alone drops `PWD`. Part 12's text still names the function.

## Verdict

Does not land yet: M1, the rule that hides a closed or missing dot file in every folder, closed by the narrower rule and its test; and M2, a promise of a warning that the page and two docstrings make and the code does not keep, closed by text.

## Round 2

2026-12-22, on `25f3e307`, a detached worktree, clean before and after; mutations were made in a copy. That commit alone was read, with decision 16 and `## Built` of part 6, choice 7 of the plan, and the page `programs.md` as `0f38a6a1` leaves it.

EXECUTED at the commit: `tests/programs/test_words.py`, `test_caller_files.py`, `test_word_runs.py`, `tests/test_catalogue_programs.py` and `tests/documentation/test_programs_page.py`, 206 passed on two workers. `ruff check` and `ruff format --check` are at zero over `src` and `tests`; `ty check` is at zero over `src/vfs/programs` and `test_words.py`.

- M1: closed. EXECUTED: a closed `/w/.env` read by `perl` now leaves its warning, for a named caller and for one with no name, in a file system with homes and in one without. A caller cannot move the silence: `HOME=/w`, `HOME=/w/`, `HOME=/home/../w` and `export HOME=/w` in a line, and the first three as `env` of `exec`, each left `HOME` at the caller's own home or `/`, and the warning stood. A path with `..` is judged where it leads. `sqlite3` and `rg` still start with no warning.
  - What stays silent is a closed or missing dot name directly in `HOME`. For a caller with a home that is their own folder. For a caller with none, which is everyone in a file system without homes, it is `/`: a closed `/.rootdot` was read in silence, EXECUTED. That is acceptable. It is one folder, decision 16 and the plan state it, `sqlite3` would otherwise warn on every run there, and the program itself is told `ENOENT`.
  - Three mutations fail the new test: no `home` handed, the folder not compared, and `/` not taken as a home.
- M2: closed. Both docstrings and the page's sentence at `0f38a6a1` say that a file that could not be opened to write is told to the program alone, which is what the code does.
- L1: closed. EXECUTED: each of the two mutations of round 1 now fails, in the test written for it.
- L2: closed for the deadline. The new sentence "in every case below but one" is still short by a case (N1).
- L3: closed. The paragraph on the four device paths agrees with what round 1 ran.
- L4: not built, and named under Scope in part 6 as separate work.
- L5: closed for the row of status 2. The new row of 137 says one thing too much (N2).
- L6: closed. Nothing in `src` or `tests` names `program_environment`. EXECUTED: a `PWD` given in a line or in `env` does not reach the program, which sees its real directory. With `PWD` let through `_named_environment`, `test_a_program_starts_with_the_environment_a_shell_word_starts_with` fails. Part 12's text still names the function, as `## Built` says.

Two sentences of the page, both in text a fix wrote, both Low:

- **N1. A line also ends where a program fills the line's own output.** EXECUTED: `yes; echo after` ends 137 with no `after`, since what the program printed up to its budget leaves no room for its reason; `yes >/dev/null; echo after` goes on. **The fix**, in "How a Program Ends": "in every case below but two", and after the sentence on the deadline: "A line ends too where what its programs print fills the line's own output budget."
- **N2. The error of an input that is too long names no budget.** EXECUTED: 17 MiB of input, and words past their bound, each answer 137 with `data` of `None`. **The fix**, the row of 137: "a budget was spent, and the error's data names it; or its words or its input were too long for it to run".

### Verdict of round 2

2026-12-22, on `25f3e307`: Lands. Both Medium findings are closed and pinned. N1 and N2 are two sentences of one page, and neither holds the change.

### Disposition of round 2

2026-12-22. Round 2 was the last round for this part. Its two Low findings were closed as written, in `documentation/reference/programs.md` under "How a Program Ends": N1, a line also ends where its programs fill the line's output budget; N2, the row for status 137 names no budget for words or input too long to run.
