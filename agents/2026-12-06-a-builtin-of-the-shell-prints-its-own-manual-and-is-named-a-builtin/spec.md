# A command word of the shell is named a builtin

A spec, written out in full on 2026-12-06 from the draft of that day and two rulings of that day, written a second time the same day to answer [its first review](reviews/2026-12-06-spec-review.md), and cut a third time the same day to answer [its second review](reviews/2026-12-06-spec-review-2.md); both verdicts were "Not yet". The third pass cuts the work into two pull requests, each green at its end. This spec is the first: `type`, `command`, `builtin` and `which` name every command word of the shell a builtin, and the documentation says so. The second, [a builtin of the shell prints its own manual](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md), is built on this one and holds `--help`, `help`, `man`, the manuals and the readers that change for them. The directory keeps its name, which named both halves, so that the two reviews and every link to it still resolve; the table under "Numbers from the earlier passes" maps each decision and test the reviews cite to its place in the two specs. It is not built. It was checked against `dev` at `57c61c88`, whose tree is the tree of this branch's base, `a8861e6e`; every `path:line` below is at that tree. It carries ruling 53 of [the write-up of the rulings](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), which is ruling 7 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), in its half that names a builtin; the manuals spec carries the half that prints one.

## The outcome wanted

`type grep` prints `grep is a shell builtin`, as bash prints for `cd`. `type -t grep` prints `builtin`. `command -v grep` prints `grep`, and `command -V grep` prints `grep is a shell builtin`. `builtin grep` runs `grep`. `which grep` prints nothing and exits 1, since no file holds `grep`. No answer of the shell names a path that does not exist. The reference page calls every command word of the shell a builtin. Nothing of this calls a verb or sends a request.

## The rulings

1. **Ruled on 2026-12-06: the verbs are the file system API, and a command word in a line is not a program** (ruling 1 of the spec for `exec`). A command word is a spelling of a verb (`cat` for `read`, `grep -r` for `grep`, `search`) or a text utility of the shell (`sort`, `head`), and neither is at a path or run by a verb.
2. **Ruled on 2026-12-06: `/.vfs/bin` holds only what `exec` runs** (its ruling 7, ruling 53 of the write-up). A spelling of a verb and a text utility are builtins of the shell: `type grep` answers "grep is a shell builtin", as bash answers for `cd`, and the builtin's own `--help`, or `help NAME`, prints its manual. This spec carries the first half; the manuals spec carries the second. A manual file for every command word in `/.vfs/bin`, and a second served directory of manuals, were offered and not taken.

## Builds on

- **The shell machine, built on `dev`.** Its builtins of bash are the table `BUILTINS` (`crates/vfs-shell/src/machine/builtins.rs:21`), tested by `is_builtin` (`:95`). A word that is no function and no builtin of bash goes to `run_program` (`crates/vfs-shell/src/machine/exec.rs:1076`, `:1094`), which runs a name of the table `sh.programs` (`crates/vfs-shell/src/machine/shell.rs:317`) in the library when its kind is `Library` and asks the host when its kind is `Host` (`exec.rs:1110`).
- **The library's programs, built on `dev`.** `programs::NAMES` (`crates/vfs-shell/src/programs/mod.rs:21`) holds 25 names; `which` is one of them (`crates/vfs-shell/src/programs/pure.rs:834`).
- **The vfs host, built on `dev`.** `run_line` starts the machine with the library's names less the host's (`library_programs`, `src/vfs/shell/host.py:198`) and the host's eleven names (`PROGRAMS`, `src/vfs/shell/programs.py:760`) as `host_programs` (`host.py:252`).
- **The corpus, built on `dev`.** `tests/shell/cases/` holds bash's records; a deliberate difference keeps bash's record, gains `<name>.shell.json` and a line of `tests/shell/deltas.txt`, and `crates/vfs-shell/tests/corpus.rs:44` holds that list exact (`tests/shell/README.md`).
- **`exec`, specified and not built.** Its decision 8 has the shell find on `PATH` a command word that is no function, no builtin, no spelling of a verb and no text utility, and start it by one call of `exec`. This spec does not wait for it, and it does not search `PATH`: today no command word is at a path. When `exec` lands, `type`, `command -v` and `which` gain the file answer for what `PATH` finds, beside the builtin answer this spec gives.
- **wasiverse, ruled a core dependency on 2026-12-06** (ruling 73). Which programs stay built into the shell and which come from wasiverse, run by `exec` at a path, is not ruled. A name that moves out of `programs::NAMES` stops being a builtin under decision 1.

## Terms

- **Builtin.** A command word the shell runs itself, at no path. Two kinds: a builtin of bash (`cd`, `echo`, the table `BUILTINS`) and a builtin of vfs (a name of `sh.programs`: a spelling of a verb or a text utility). Rulings 1 and 2 make the second kind builtins.

## What the code does today

Run on 2026-12-06 through `fs.cli` as a named caller on an open file system, by [the probe](probes/what_the_shell_answers_today.py) (EXECUTED; its full output was read, and the first review reproduced it line for line):

| The line | Its answer |
|---|---|
| `type grep sort search cd` | `grep is /usr/bin/grep`, `sort is /usr/bin/sort`, `search is /usr/bin/search`, `cd is a shell builtin` |
| `type -t grep; type -p grep; type -P grep` | `file`, then `/usr/bin/grep` twice, status 0 each |
| `command -v grep sort search; command -V grep` | `/usr/bin/grep`, `/usr/bin/sort`, `/usr/bin/search`, `grep is /usr/bin/grep` |
| `which grep sort cd` | `/usr/bin/grep`, `/usr/bin/sort`, status 1 |
| `builtin grep x /dev/null` | status 1, `builtin: grep: not a shell builtin` |

Of the 34 names of `sh.programs` on the vfs host (23 library names and 11 host names, EXECUTED), every one is named a file at a path that does not exist: `/usr/bin/grep` is no file (`builtins.rs:2001`, `:2069`, `pure.rs:843`, READ). The corpus case `builtin-type/type-p-of-builtin-prints-nothing` fails today and is listed at `tests/shell/known_failures.txt:53` (READ).

## The problem

An agent asks a shell what a command is with `type`, `command -v` and `which`. Today the shell answers with a path that does not exist, and an agent that reads the path and tries to open it, or that reasons from it about what the command is, is misled. Under ruling 2 the truthful answer is the one bash gives for its own builtins. At the reference deployment's 150,000 verb calls a day, a wrong answer here is paid as wasted lines by every agent that learns the shell by asking it.

## Decisions

1. **A builtin of vfs is a name of `sh.programs`, whatever its kind.** The machine needs no second table: the host already names every command word it serves, and `Library` or `Host` says only who runs it. A name the host does not mount is not a builtin of that line. The reason is ruling 1: nothing in `sh.programs` is at a path.
2. **`type` names a builtin of vfs as bash names a builtin.** In `type_builtin` (`builtins.rs:1936`) the branch for `sh.programs` (`:2000`) is removed and the builtin branch (`:1985`) fires when `is_builtin(name) || sh.programs.contains_key(name)`, so a name both a builtin of bash and of vfs is printed once. `type grep` prints `grep is a shell builtin`; `type -t grep` prints `builtin`; `type -a grep` prints the builtin line once, after any function of that name. No answer of `type` names a path.
3. **`type -p` and `type -P` answer as bash answers them.** With `-p` a name is looked up as usual and only a file is printed, so a keyword, a function or a builtin prints nothing and counts as found: status 0. With `-P` only a file counts, and no command word is a file, so every name prints nothing and the status is 1. Today both flags skip every kind but the invented file (`builtins.rs:1945`). This makes the corpus case `builtin-type/type-p-of-builtin-prints-nothing` pass, and it leaves `tests/shell/known_failures.txt:53` (READ: that case's record, made by bash 5.3, expects `status=0 out=[]` for `type -p echo` and for `type -p if`; EXECUTED on bash 3.2.57 here: `type -p echo` exits 0).
4. **`command -v` and `command -V` name a builtin of vfs as a builtin.** In `command` (`builtins.rs:2022`) the branch for `sh.programs` (`:2067`) joins the builtin branch (`:2061`): `command -v grep` prints `grep` and `command -V grep` prints `grep is a shell builtin`. `command grep ...` runs it as today.
5. **`builtin NAME` runs a builtin of vfs.** The `builtin` arm (`builtins.rs:245`) accepts a name of `sh.programs` and runs it through `run_program`, passing over a function of that name, as it runs `echo` past a function today. Otherwise `type grep` would call `grep` a builtin that `builtin grep` refuses.
6. **`which NAME` prints nothing for a builtin and exits 1** (choice 1). `which` (`pure.rs:834`) no longer prints `/usr/bin/NAME` (`:843`): no command word has a file, so each NAME prints nothing and the status is 1 when any NAME was given. With no NAME it prints nothing and exits 0, as today. Its options are read as today; `which --help` is the manuals spec's. When `exec` lands, `which` prints what its `PATH` search finds.
7. **The documentation calls every command word of the shell a builtin** (choice 2). "Spelling of a verb" and "text utility" are used where the difference matters, as when a builtin's cost is its verb's; "program" is kept for what `exec` runs. Docstrings this change touches use the same words: `ProgramKind::Host` (`crates/vfs-shell/src/machine/mod.rs:98`), which says `type` and `command -v` "name it as a program", and now says they name it a builtin; the module docstrings of `src/vfs/shell/host.py`, `src/vfs/shell/programs.py`, `crates/vfs-shell/src/programs/mod.rs` and `pure.rs` (`which`). Identifiers keep their names (`ProgramKind`, `programs`, `PROGRAMS`, `host_programs`); [a spec of its own](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md) renames them.

## Cost

Nothing here reads or writes storage, takes a lock, adds a statement or sends a request. `type`, `command -v`, `command -V`, `type -p`, `type -P` and `which` read `sh.programs` and `BUILTINS` inside the machine, as today (READ, `builtins.rs:1936` to `:2069`, `pure.rs:834`). `builtin NAME` costs what `NAME` costs. A line that uses none of them is unchanged: no byte of its start and no instruction of its fuel is added.

## Left as it is

- **`PATH` is not searched.** No command word is at a path until `exec` lands; `exec`'s decision 8 adds the search, and with it the file answers of `type`, `command -v` and `which`.
- **`hash`** stays a no-op that returns 0 (`builtins.rs:262`).
- **`type -f`** stays ignored, as `tests/shell/known_failures.txt` already records for `builtin-type/type-function-shadowing-builtin`.
- **`command -v` with a name not found among names found** keeps its status, as the known failure `builtin-type/command-v-several-names` records.
- **`--help`, `help` and `man`** answer as today; the manuals spec changes them.
- **A host tool named as a builtin is refused at registration** (ruling 70) by the host-tool spec, which needs the set of builtin names in Python. This spec does not export `BUILTINS` from the extension; that spec adds the export when it is built.

## Tests

Each is written before the code it pins and seen failing for the reason named. Each counts output bytes, statuses or requests; none reads a clock.

1. `crates/vfs-shell/tests/builtin_names.rs::a_builtin_of_the_library_is_named_a_builtin` (new file): the line `type sort; type -t sort; type -a sort; command -v sort; command -V sort; type -p sort; echo $?; type -P sort; echo $?; type -p echo; echo $?` prints exactly `sort is a shell builtin\nbuiltin\nsort is a shell builtin\nsort\nsort is a shell builtin\n0\n1\n0\n`, and the outcome holds no request. Fails today on its first line.
2. `builtin_names.rs::builtin_runs_a_builtin_of_the_library_past_a_function`: `sort() { echo f; }; printf 'b\na\n' | builtin sort` prints `a\nb\n`. Fails today: `builtin: sort: not a shell builtin`.
3. Changed: `crates/vfs-shell/tests/laws.rs:399`, renamed `a_name_the_host_starts_is_a_builtin_to_type_and_is_asked_of_the_host_each_time`, expects `grep is a shell builtin\ngrep\n4\n2\nshout is a shell builtin\n3\n` (today `laws.rs:414`) and the same count of `Start` requests; `crates/vfs-shell/tests/standing_programs.rs:241`, renamed `which_names_no_file_for_a_builtin`, expects `which ls sed` to print nothing with status 1 and `which nosuch ls` the same (today `:242`, `:244`).
4. Changed: `tests/shell/test_programs.py:225`, renamed `test_grep_and_find_are_builtins_to_type_on_the_vfs_host`, expects `grep is a shell builtin\nfind is a shell builtin\nsearch is a shell builtin\nglob\n` (today `:229`).
5. The corpus: `tests/shell/cases/programs/which/names-programs.shell.json` holds the shell's answer, standard output `status=1\n`, empty standard error, status 0, and `tests/shell/deltas.txt` gains the line `programs/which/names-programs a builtin of the shell is at no path, so which names no file for it`; `builtin-type/type-p-of-builtin-prints-nothing` leaves `tests/shell/known_failures.txt`. `corpus.rs` holds both lists exact. When the known failure leaves the list, `_sampled` in `tests/shell/test_host.py` samples every tenth of a list one longer, so the vfs host's sample of language cases shifts; a case that enters the sample and fails there is read in the pull request's CI. No bash record changes, so no case needs Docker (READ, `tests/shell/README.md:18` to `:20`).

## Scope

One pull request, green at its end, the first of two; [the manuals spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md) is built on it. Green means, each in the pull request's CI: `cargo test -p vfs-shell -p vfs-shell-wasm -p vfs-core`; the extension reinstalled with `uv sync --all-extras --group dev --reinstall-package vfs-py` before the Python tests run, since tests 4 and 5 run the rebuilt module; the Python suite, `ruff check`, `ruff format --check` and `ty check`; and `scripts/docs.sh check` for the reference page and the docstrings. Locally the build runs the small gate the pass's rules name: the test files it touches, the lint tests, and `cargo test -p vfs-shell`.

In:
- `crates/vfs-shell/src/machine/builtins.rs` (`type`, `command`, `builtin`), `crates/vfs-shell/src/machine/mod.rs` (the `ProgramKind` docstring).
- `crates/vfs-shell/src/programs/pure.rs` (`which` and its docstring), `crates/vfs-shell/src/programs/mod.rs` (its module docstring).
- `src/vfs/shell/host.py` and `src/vfs/shell/programs.py` (their module docstrings).
- The tests above, the corpus files of test 5, `documentation/reference/shell.md`.

Out:
- `--help`, `help`, `man`, every manual, and the readers that change for them: [the manuals spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md).
- What `--version` prints: [its spec](../2026-12-06-what-a-builtin-prints-for-version/spec.md).
- Renaming `ProgramKind`, `programs`, `host_programs` and `PROGRAMS`: [its spec](../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md).
- The `PATH` search and the file answers of `type`, `command -v` and `which`: the spec for `exec`, decision 8.
- The served directory `/.vfs/bin` and the meta root: the specs for `exec` and for the meta root.

## What the docs must say

`documentation/reference/shell.md`:
- "The Programs" becomes "The Builtins". It opens by saying that every command word the page lists is a builtin of the shell, at no path: `type NAME` prints `NAME is a shell builtin`, `command -v NAME` prints `NAME`, and `which NAME` prints nothing and exits 1. The sentence "`which` names `/usr/bin/NAME` for each program the shell runs" goes. "These programs run inside the shell" says "These builtins".
- "The verbs with no Unix name" says "builtins" where it says "programs".
- "How Closely It Follows Bash" takes its counts from the corpus test's report after the change: one more case passes and one more is a deliberate difference.

The glossary gains no term: the page defines "builtin" where it uses it.

## Earlier decisions this reverses

- **D64, in part, and [the program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), its outcome and decisions 3 and 10**, for the shell's own command words: `command -v grep` printing `/.vfs/bin/grep`, and `type name` printing `name is <path>` for them. A builtin is at no path. Its rules for files found on `PATH` stand for what `exec` runs. The same spec's `cat /.vfs/bin/grep` reading a shipped manual is reversed by the manuals spec, which prints a builtin's manual with `--help`, `help` and `man`.
- **[The standing-table spec](../2026-11-21-the-shell-runs-the-standing-program-table/spec.md), its `which` (line 39), built on `dev`:** `/usr/bin/NAME` for each name of the line's table. `which` now prints nothing for a builtin.
- **[The bash-refusals spec](../2026-11-22-the-shell-acts-as-bash-where-it-refused/spec.md), decision 10, in part:** "A table program's absolute name (`/usr/bin/grep`) runs it." No builtin has a path to run it by.
- **The answer of `type`, `command -v` and `which` built on `dev`**, the invented `/usr/bin/NAME` (`builtins.rs:2001`, `:2069`, `pure.rs:843`).

## Answers to the reviews

- **The first review.** Its findings H1, M1, M2, M3, L1, L2 and L4 to L9 are on the manuals and are answered in the manuals spec. Its L3, labels on each claim about bash, holds here on decision 3 and choice 1.
- **The second review.** It found decisions 1 to 5, 16 and 18 of the second pass to hold, which are decisions 1 to 7 here, unchanged but for the numbers and the words that pointed at the manuals. Its H1, M1 and L1 to L4 are on the manuals and are answered in the manuals spec. Its note under its question 5, the cut that is green on each side, is taken: this spec is its first half, with the tests of that note (the second pass's tests 4, 5, 14, 20 and 22, here tests 1 to 5).

## Numbers from the earlier passes

The two reviews cite the decisions, tests and choices of the second pass, at `a83999ac`. Each is here or in the manuals spec, under the number in this table. "Naming" is this spec; "Manuals" is [the manuals spec](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual/spec.md).

| Second pass | Now |
|---|---|
| Decisions 1, 2, 3, 4, 5 | Naming, decisions 1, 2, 3, 4, 5 |
| Decision 6 (the layout) | Manuals, decision 1 |
| Decision 7 (where a manual lives) | Manuals, decision 2 |
| Decision 8 (a host's manual on demand) | Manuals, decision 3 |
| Decision 9 (`manual_of`) | Manuals, decision 4 |
| Decision 10 (each reader's `--help`) | Manuals, decision 5 |
| Decision 11 (a reader refuses) | Manuals, decision 6, rewritten and bounded |
| Decision 12 (`help` lists) | Manuals, decision 7, rewritten: no host is asked |
| Decision 13 (`help NAME...`) | Manuals, decision 8 |
| Decision 14 (`type --help`, `command --help`) | Manuals, decision 9 |
| Decision 15 (`man`) | Manuals, decision 10 |
| Decision 16 (`which`) | Naming, decision 6 |
| Decision 17 (the manuals) | Manuals, decision 11 |
| Decision 18 (the word) | Naming, decision 7 |
| Decision 19 (the form-running test) | Manuals, decision 12, rewritten |
| Decision 20 (`programs.py`'s ceiling) | Manuals, decision 13 |
| Tests 1, 2, 3 | Manuals, tests 1, 2, 3 |
| Tests 4, 5 | Naming, tests 1, 2 |
| Tests 6 to 13 | Manuals, tests 4 to 11 |
| Test 14 | Naming, test 3 |
| Tests 15 to 19 | Manuals, tests 12 to 16 |
| Test 20 | Naming, test 4 |
| Test 21 | Manuals, test 17 |
| Test 22 | Naming, test 5 |
| Choice 1 (`which`) | Naming, choice 1 |
| Choices 2, 3 | Manuals, choices 1, 2 |
| Choice 4 (the word) | Naming, choice 2 |
| Choices 5, 6, 7, 8 | Manuals, choices 3, 4, 5, 6 |

## Not checked

- What an agent does when `which grep` prints nothing and exits 1. Recorded shell lines were not searched for `which X >/dev/null` or `type -P X` used as a test of presence, which now fail where `command -v X` succeeds.
- Which language cases enter the vfs host's sample when the known failure leaves its list (test 5); the pull request's CI shows them.

## Choices to confirm

1. **`which NAME` for a builtin.** Options: nothing printed and status 1, with `type` and `command -v` as the truthful forms; or a path printed so an agent's habit of `which grep` succeeds, a path nothing can read. Taken: nothing and status 1, the recommended side. A `which` finds only files, and a path that does not exist is the defect this spec removes (INFERRED; the corpus records `which nosuch-program` printing nothing with status 1, READ).
2. **The word in the documentation.** Options: "builtin" for both kinds, with "spelling of a verb" and "text utility" where the difference matters and "program" kept for what `exec` runs; or "program" kept for the shell's command words. Taken: "builtin", the recommended side (decision 7).

## As built

- Decisions 1 to 7 and tests 1 to 5 are built as written. The reference page's corpus counts were already stale before the change (3,339 cases, 3,218 passing, 121 listed); after it they are 3,369, 3,249 and 120, from the corpus test's report (EXECUTED).
- `standing_programs.rs::which_names_no_file_for_a_builtin` also pins bare `which` exiting 0, as decision 6 states.
- The fix pass after [the code review](reviews/2026-12-06-code-review.md) adds four tests to `crates/vfs-shell/tests/builtin_names.rs`. `builtin_runs_a_builtin_with_its_words_as_the_plain_word_runs_it` runs `builtin` on a library name (`sort -r < f`, `grep -c z f` exiting 1) and on a host name (`shout x y` with standard error joined, status 3), past a function of each name, and expects the plain word's output; the review's mutant G, which drops the words after the name, fails it (H1, EXECUTED). `type_with_p_or_cap_p_finds_no_file_and_says_nothing` holds `type -P` of a keyword, a function and `echo` at status 1, and `type -p nosuch` at status 1 with empty standard error; mutant A fails it (H2 and L4, EXECUTED). `a_name_the_host_does_not_mount_is_no_builtin` holds `type`, `command -v` and `builtin` on `sort` left out of the line's table; mutant E fails it (H2, EXECUTED).
- `type` takes the last of `-t`, `-p` and `-P` for what it prints, and `-P` holds once given, as bash 3.2.57 answers `type -p -t cd` (`builtin`), `type -t -p f` (nothing, status 0) and `type -P -t f` (nothing, status 1) (L1, EXECUTED); `the_last_of_t_p_and_cap_p_decides_how_type_answers_and_cap_p_holds` pins it. A cluster such as `-ap` is still read as a name, recorded in [the option-reader spec](../2026-12-04-the-shell-has-one-option-reader/spec.md).
- The predicate "a builtin of the shell" is one function, `is_shell_builtin` in `builtins.rs`, used by `type`, `command` and `builtin` (L3).
- The page's last four sentences that called a command word a program now say "the shell's own `grep` or `find`" and "a builtin the host runs", and the module docstring of `tests/shell/test_programs.py` says "builtin" (L2). The status 126 row says "vfs knows the name and will not run it", not "the builtin": `curl` and `wget` are refused by the host and are not in the line's table, so they are no builtin.

## One line

A command word of the shell is a builtin and says so: `type` and `command -v` name it one, `builtin` runs it, and `which` finds no file for it, since none exists.
