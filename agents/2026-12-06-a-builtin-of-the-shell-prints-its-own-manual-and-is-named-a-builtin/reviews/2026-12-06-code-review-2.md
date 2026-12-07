# Code review of A command word of the shell is named a builtin, second read

Read by a fresh reader that did not write the change and was given no account of how it was built. The contract is [the spec](../spec.md); the first read is [the code review](2026-12-06-code-review.md), whose verdict was "Does not land yet" on two Highs (H1, H2) and four Lows (L1 to L4). This read is narrow: it checks the revision `34177864..fe1d904f` (`git diff 34177864..HEAD -- crates src tests documentation`, 4 files, 116 insertions and 20 deletions) against those findings, by mutation and by running bash, and does not repeat the first read's passes over code the revision did not touch. The branch `a-builtin-prints-its-manual-and-is-named-a-builtin` is at `fe1d904f`, 67 commits ahead of `origin/dev` and 0 behind (EXECUTED, `git rev-list --left-right --count HEAD...origin/dev`). EXECUTED means run for this review; READ means the file cited was read; INFERRED means reasoned.

## What was run

- A mutant schema over `crates/vfs-shell/src/machine/builtins.rs`: the file copied to the session scratchpad first, twelve mutants and one reconstruction of the pre-revision `builtin` arm written in, each selected by an environment variable so one release build served all of them, then the file restored from the copy and its SHA-1 checked equal to the tip's (`c0ea3203`). EXECUTED.
- `cargo test --release -p vfs-shell --test builtin_names --test laws --test standing_programs`: with no mutant selected, 6, 25 and 26 passed. EXECUTED.
- A probe test, `crates/vfs-shell/tests/zz_review2_probe.rs`, written into the worktree for the build and deleted after it, running lines on `MemoryHost` with the same host program `shout` and the same `/work` as `builtin_names.rs`. EXECUTED.
- `/bin/bash` on this machine, `GNU bash, version 3.2.57(1)-release (arm64-apple-darwin25)`, run with `PATH=/nonexistent-review` so that no file on `PATH` answers, as no file answers in the shell; a comparer `review2_builtin/compare.py` in the session scratchpad. EXECUTED.
- `run_line` on the vfs host for status 126 and `builtin` of `curl`. EXECUTED. The extension `src/vfs/_native.abi3.so` in the worktree was built at 09:54, before the revision's commit at 10:37 (EXECUTED, `ls -l`, `git log`), so the vfs host runs the machine as it was before the revision: `type -p -t grep` prints nothing there. Every claim below about the revision's behaviour is from the native build at the tip, not from the vfs host.
- `git status --porcelain` empty before the review and after the restore. EXECUTED.

## The first read's findings

1. **H1, `builtin NAME` with its words: closed.** `builtin_names.rs::builtin_runs_a_builtin_with_its_words_as_the_plain_word_runs_it` runs a library name with an option and a redirection (`builtin sort -r < f`), a library name with a non-zero status (`builtin grep -c z f`), and a host name with words, piped input, standard error joined and status 3 (`builtin shout x y 2>&1`), each past a function of that name, and requires the same text as the plain words. Mutants M1 (pass only the name and one word), M2 (discard the program's status and exit 0), M3 (refuse a `Host` name as no builtin) and M13 (drop the name so the first word becomes `argv[0]`) are each killed by it. EXECUTED.
2. **H2, `type -P` of a keyword and a function, and a name the host does not mount: closed.** `builtin_names.rs::type_with_p_or_cap_p_finds_no_file_and_says_nothing` kills M8 (`-P` passes a keyword) and M10 (`-P` passes a builtin), and the first read's mutant A is covered by M8 and by the function line of the same test (INFERRED from the test text `f() { :; }; type -P f; echo $?` expecting `1`). `builtin_names.rs::a_name_the_host_does_not_mount_is_no_builtin` kills M9 (the predicate counts any name of `programs::NAMES`, the first read's mutant E moved to the shared predicate, so it reaches `type`, `command` and `builtin` at once). EXECUTED.
3. **L1, the order of `-t`, `-p` and `-P`: closed for words; the cluster reading stands.** The table under "Flag order against bash" holds. A cluster such as `-ap` is still read as a name; the revision did not touch it, and the first read left it to the option-reader spec.
4. **L2, the page's four sentences and the test module docstring: closed.** See "The reference page".
5. **L3, the predicate written three times: closed.** See "One predicate".
6. **L4, `type -p` of a name that is nothing: closed.** M11 (print `not found` under `-p` and `-P`) is killed by `type -p nosuch; echo $?` in `type_with_p_or_cap_p_finds_no_file_and_says_nothing`. EXECUTED.

## Mutants

Each mutant was run against `builtin_names`; each survivor was also run against `laws` and `standing_programs`, and the corpus was searched for a case that runs `type` with `-P` (EXECUTED: only `builtin_names.rs` does).

| Mutant | Change | Result |
|---|---|---|
| M1 | `builtin NAME` runs the name with only the first word after it | killed: `builtin_runs_a_builtin_with_its_words_as_the_plain_word_runs_it` |
| M2 | `builtin NAME` exits 0 whatever the name's status | killed: the same |
| M3 | `builtin NAME` refuses a name of kind `Host` | killed: the same |
| M4 | `-t` clears `-P` | killed: `the_last_of_t_p_and_cap_p_decides_how_type_answers_and_cap_p_holds` |
| M5 | `-t` does not clear `-p` (the pre-revision reading) | killed: the same |
| M6 | `-p` does not clear `-t` | survived; equivalent: while `quiet` holds, `terse` changes neither the text printed nor the `not found` message (READ, `builtins.rs:1963` to `:2026`) |
| M7 | `-p` after `-P` clears `-P` | survived `builtin_names`, `laws`, `standing_programs`: L1 below |
| M8 | `-P` passes a keyword | killed: `type_with_p_or_cap_p_finds_no_file_and_says_nothing` |
| M9 | the shared predicate counts any name of `programs::NAMES` | killed: `a_name_the_host_does_not_mount_is_no_builtin` and the `builtin shout` test |
| M10 | `-P` passes a builtin | killed: `a_builtin_of_the_library_is_named_a_builtin` and `type_with_p_or_cap_p_finds_no_file_and_says_nothing` |
| M11 | `type -p` of a name that is nothing prints `not found` | killed: `type_with_p_or_cap_p_finds_no_file_and_says_nothing` |
| M13 | `builtin NAME` drops the name, so its first word becomes `argv[0]` | killed: `builtin_runs_a_builtin_with_its_words_as_the_plain_word_runs_it` |
| old | the `builtin` arm as it was at `34177864` | survived every test; equivalent by design, see "One predicate" |

## Flag order against bash

Every ordering of two and of three of `-t`, `-p` and `-P`, as separate words, twelve orderings, each for the keyword `if`, a function `ff`, the bash builtin `shopt` (macOS ships no `/usr/bin/shopt`, where it ships `/usr/bin/cd`) and the name `nosuchname`: 48 lines, each `ff() { :; }; type FLAGS NAME; echo s=$?`. Standard output, the tail of standard error after `type: `, and the status were compared. EXECUTED: 48 of 48 the same, no difference. The orderings ending in `-t` with no `-P` before them print `keyword`, `function` or `builtin` and exit 0, and nothing for `nosuchname` with status 1; the orderings ending in `-p` with no `-P` print nothing and exit 0 for the first three names; every ordering that holds `-P` prints nothing and exits 1 for all four names; no ordering prints a `not found` message. The same option handling in bash 5.3 (`-t` and `-p` each clear the other, `-P` sets a flag neither clears) is INFERRED from bash's documented behaviour; no bash 5 was run, and the corpus holds no record of an ordering.

## One predicate

`is_shell_builtin(sh, name)`, `is_builtin(name) || sh.programs.contains_key(name)`, replaces the same expression written out in `type_builtin` and `command` (READ, the diff: a textual substitution at both sites), so their answers cannot change. The `builtin` arm was restructured: before, a name of `sh.programs` that is not a bash builtin ran through `run_program`, else a name that is not a bash builtin was refused, else the bash builtin ran; now a name that is neither is refused, else a name that is not a bash builtin runs through `run_program`, else the bash builtin runs. The three branches take the same names (READ). To show it, the pre-revision arm was reconstructed behind a mutant switch and 13 lines run under both arms, for a bash builtin not in the line's table (`shopt`, `cd`), a library name mounted (`grep`) and not mounted (`sort`, with `sort` taken out of `config.programs`), a host name mounted and not mounted (`shout`), a name that is nothing, a keyword, and a function of the same name for each name but the keyword, each through `type`, `type -t`, `type -a`, `type -p`, `type -P`, `command -v`, `command -V`, `builtin NAME`, the plain word and `command NAME`. EXECUTED: the 39 outputs, 13 lines under three mount sets, are byte for byte equal under both arms. No name of `programs::NAMES` is a bash builtin (READ, `programs/mod.rs:26` and `builtins.rs:21`), so the order in which `builtin` tries the two kinds has no name to tell it by today.

## The reference page

1. "Any other form runs as the shell's own `grep` or `find`, which reads the tree with one `read`, `ls` or `stat` for each entry" and "Either way the output is what the shell's own `grep` or `find` prints, in its order" (`documentation/reference/shell.md:100`): true; the words changed and the claim did not, and the first read checked the claim (READ).
2. The verb-call budget row (`shell.md:170`), "every request the line sends its host but a clock reading and a builtin's next output, and every verb a builtin the host runs (`find`, `grep -r`, `search`) calls": true. The host counts every request but `value` and `feed` (READ, `src/vfs/shell/host.py:390` and `:478`), `feed` being the next output of a name the host runs, and every verb a host-run name calls draws through `_Metered` (READ, `host.py:393` to `:405`); `find`, `grep -r` and `search` are names of the line's table the host runs, so they are builtins under decision 1.
3. "it holds all of it before the line reads the first, so `| head` does not make it stop early, as it does the shell's own `grep` or `find`" and "A form the shell's own `grep` or `find` runs reads every entry beneath its root" (`shell.md:175`): true; the words changed and the claim did not (READ).
4. The status 126 row, "vfs knows the name and will not run it" (`shell.md:149`): true. The only source of 126 is the vfs host's answer to `Start` for a name of `REFUSED_PROGRAMS`, `curl` and `wget` (READ, `host.py:568` to `:570`; no other literal 126 in `crates/vfs-shell/src` or `src/vfs/shell`, EXECUTED, search). Those names are in no line's table, so they are names vfs knows and not builtins: `curl http://x` and `wget x` exit 126 with the network message, `type curl` exits 1 with `type: curl: not found`, and `builtin curl` exits 1 with `builtin: curl: not a shell builtin` (EXECUTED, `run_line` on the vfs host). "Name" is the right word and "builtin" would have been wrong.

## Findings, most severe first

1. **L1** (Tests, survived mutant; shared scale `minor`) "`-P` holds" is pinned against a later `-t` and not against a later `-p`, `crates/vfs-shell/src/machine/builtins.rs:1959` to `:1960` and `crates/vfs-shell/tests/builtin_names.rs:98`. The defect: the docstring and the commit say `-P` holds once given, and the one test of it is `type -P -t f`. The failure: M7, which lets `-p` clear `-P`, survived `builtin_names`, `laws` and `standing_programs` (EXECUTED); under it `f() { :; }; type -P -p f` exits 0 where bash 3.2.57 exits 1 (EXECUTED, bash; the tip exits 1, EXECUTED). The behaviour is right today; only its pin is missing. What closes it: append `type -P -p f; echo $?` to the line of `the_last_of_t_p_and_cap_p_decides_how_type_answers_and_cap_p_holds`, expecting one more `1\n`.
2. **L2** (Contract, decay; shared scale `minor`) The constant docstring of `BUDGETS`, `src/vfs/shell/host.py:88` to `:89`, still says "a program's next output" and "every verb a program the host runs calls", where the page's row it mirrors now says "a builtin's" (`shell.md:170`). Decision 7 names the module docstrings of `host.py`, not this one, so the spec is met; the two texts now give one rule in two words. What closes it: "a builtin's next output, and every verb a builtin the host runs calls", in this change or in the identifier rename spec, which touches the same file.

## Disposition

Awaits the answer to each finding. Neither changes behaviour; each is a line of text.

## Verdict

Lands: H1 and H2 are closed, each by a test that kills every mutant tried against it; of the nine mutants the first read did not try (M1 to M7, M10, M13), seven are killed, one is equivalent (M6) and one survives (M7, L1); the new reading of `-t`, `-p` and `-P` answers as bash 3.2.57 does on all 48 lines of every ordering of two and three flags; the shared predicate changes no caller's answer on any of 13 lines under three mount sets; the four sentences and the status 126 row are true. L1 and L2 are one line each and may follow.
