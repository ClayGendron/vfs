# `read` runs every tool, every builtin of bash is in `/bin`, and the posture and the grants decide every word for every caller

A part written on 2026-12-17 against the work branch at `be4169d3`, part 2 of [the plan](plan.md). It carries the spec's decisions 3, 5, 6 and 14, and the half of decision 7 that a shipped word is ranked as every tool is, on the catalogue as built: `/bin` is still answered by the router and no row is moved. The part was not reviewed as a spec. It is built on the lane `build/R2` from `a3277be2`: decisions 1 to 5 at `tests/base/test_tools.py`, `tests/mcp_servers/test_call.py`, `tests/mcp/test_serve.py`, `tests/base/test_tool_edges.py` and the first tests of `tests/test_bin_words.py`; decisions 6 to 15 at the rest of `tests/test_bin_words.py` and at `crates/vfs-shell/tests/laws.rs`. Decisions 7, 8, 12 and 14 and their tests were built as each now says under "As built", because `.`, `source`, `eval`, `exec`, `trap`, `alias`, `unalias`, `jobs`, `fg`, `bg`, `disown` and `suspend` are refused when a line is parsed (`REFUSED`, `crates/vfs-shell/src/syntax/parser/mod.rs:19`), before any rights are asked. The tests named under "Tests" exist under their names but `crates/vfs-shell/tests/laws.rs::which_prints_a_builtins_path`, whose rows are pinned at `tests/test_bin_words.py:653-654` (`test_which_prints_a_words_path_and_type_still_names_it_a_builtin`) and in the restated rows of `laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin`. Every claim about the tree is read at `be4169d3` or printed by [the built-tree probe](probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse.py), whose output is [beside it](probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse_output.md), and by [the start probe](probes/what_a_start_would_cost_by_writing_every_shipped_manual.py) for the names and texts of the builtins ([its output](probes/what_a_start_would_cost_by_writing_every_shipped_manual_output.md)).

## The outcome wanted

On a file system with one tool of a host and a posture of `read` at `/`:

```
$ exec /bin/shout --text x        # a named caller with no grant
X
$ ls /bin | head -4
:
[
alias
basename
$ cat /bin/cd
cd: cd [-L|[-P [-e]] [-@]] [dir]
...
$ which cd
/bin/cd
$ type cd
cd is a shell builtin
```

A named caller and a caller with no name are judged alike at every path of `/bin` and `/mcp`: shown a name at `list`, read its manual and run it at `read`. A host that sets `none` at `/bin/rm` takes `rm` from every caller but the system, by the posture, and a grant at `/bin/rm` gives it back to one. Under `none` at `/bin/exit`, the line `test -f /x || exit 1; echo after` stops at `exit` with status 126 and prints nothing more; under `none` at `/bin/cd`, `cd /x; echo after` fails at `cd` and prints `after`.

## Builds on

- **The catalogue of part 4 and part 19 of the tool plan**, built: shipped words and a host's tools held in the process and answered by the router at `/bin` (`src/vfs/catalogue.py`), with each rights question asked through `ask_rungs` (`src/vfs/views.py:126-157`).
- **Part 19's line for a caller with no name**, built: one `rungs_at` of every shipped path before the machine is made, and the machine handed only the words held (`_line_run` and `_word_tables`, `src/vfs/shell/host.py:563-666`).
- **The crate's builtins**, built: 63 names in `BUILTINS` and 15 in `SPECIAL` (`crates/vfs-shell/src/machine/builtins/mod.rs:24-108`), dispatched after functions and before programs (`dispatch`, `crates/vfs-shell/src/machine/exec/command.rs:574-587`).
- **The machine's table of refused programs**, built: a name in it is answered as refused before any lookup (`crates/vfs-shell/src/machine/exec/lookup.rs:164`), the shape this part gives refused builtins.

## Terms

- **A word**: an entry of `/bin` that vfs ships. A shell word (`grep`, `search`), a builtin of bash (`cd`, `exit`), or a short spelling (`trav`).
- **A special builtin**: one of the fifteen names of the crate's `SPECIAL`: `break`, `:`, `.`, `continue`, `eval`, `exec`, `exit`, `export`, `readonly`, `return`, `set`, `shift`, `times`, `trap`, `unset`. They are the special built-in utilities POSIX names.
- **Held**: a caller holds a word or a tool when the rung the root storage answers for it at the entry's path is `read` or above.

## What the code does today

Run on 2026-12-17 by the built-tree probe, in memory, at `be4169d3`.

- **A tool runs at `contribute`.** Under `read` at `/`, a named caller's `exec /bin/shout` answered 126, `vfs.permission_denied`, "requires contribute", and `shout` typed in a line answered 126, "Permission denied". After a grant of `contribute` at `/bin/shout`, `exec` printed `X`. The rung is `TOOL_CALL_RUNG` (`src/vfs/catalogue.py:159`) and, for a server's tool, `MCP_CALL_RUNG` (`src/vfs/mcp_servers/call.py:83`); `VERB_RUNGS["exec"]` is already `read` (`src/vfs/ops.py:384`) and is the rung of a stored script.
- **A named caller holds every word with no question.** Under `none` at `/`, a named caller's `echo a b | wc -w` printed `2`, and `ls /bin` listed 51 rows; the same line by a caller with no name answered 127, "wc: command not found". `tool_rungs` answers a named caller `contribute` at every shipped seam and asks nothing of them (`src/vfs/catalogue.py:1139-1157`).
- **A grant at a word is refused.** `grant` at `/bin/grep` answered `vfs.invalid`, "a program vfs ships is held by every named caller" (`_SHIPPED_GRANT_DETAIL`, `src/vfs/base.py:412`, used at `:4774`). A grant at a host's tool's path is taken and shown at the face path, `/bin/shout`.
- **No builtin of bash is listed.** `shipped_words` holds the library's programs, the host's and the spellings, 50 names, and says "No builtin of bash is among them" (`src/vfs/tools.py:231-237`). The extension exports the 63 builtins as `SHELL_BUILTINS`; `shell_manual(name)` answers a text for every one of them, and no name is both a shell word and a builtin.
- **`.` is no lawful name beneath `/bin`.** The path gate rewrites `/bin/.` to `/bin` and answers no error. Every other builtin's name, `:` and `[` among them, is a lawful segment.
- **What one line's question costs.** A `rungs_at` of the 112 paths every word would have, on a root with a posture and a grant beside, sent 3 statements warm, 7 cold for a named caller and 6 cold for a caller with no name; on a root with no posture set, 3 warm and 16 cold for a named caller's first compile.
- **The edge verbs hand the storage held seams.** Part 16's side for a named caller, decision 3a, hands the root storage the seam addresses of shipped entries as `held`, and the storage judges the caller as holding `contribute` there (`Resolution.holding`, `src/vfs/storage/backends/database/rights.py:276-293`).

## The problem

Four built rules are reversed by the rulings, and they share their tests: a tool runs at `contribute`; a named caller holds every word whatever a host set; a grant at a word is refused; and no builtin of bash is an entry, so no posture can decide one. Each is decided in the catalogue, the shell's host or the crate, none needs a row in a storage, and all four can be reversed while `/bin` is still served by the router. Doing so first means part 4 moves the entries into the storage without changing any rung a caller holds.

## Decisions

### `read` runs a tool

1. **Ruled on 2026-12-17: `exec` asks `read` at every tool's path.** A host's tool, a shell word, a builtin of bash and a connected server's tool are run by a caller who holds `read` at the path, as a stored script is. `TOOL_CALL_RUNG` and `MCP_CALL_RUNG` are removed, and every gate that asked them reads `VERB_RUNGS["exec"]`, which is `read` and stays the one literal. `--help` given to `exec` still asks `read`, now the same rung as the call. A caller below `read` is answered as part 4 and part 19 of the tool plan built it: `vfs.unauthenticated`, 126, for a caller with no name at every rung below the one asked, and for a named caller `vfs.not_found` below `list` and `vfs.permission_denied`, 126, at `list`. Reason: the ruling's, that no tool is ranked above another by what it lends, and on Linux a program its reader may read is one its reader may run. The side not taken: `contribute`, as built.
2. **The check before `serve` starts names every tool a caller with no name holds at `read`.** Part 10's check (`_check_open_postures`, `src/vfs/mcp/serve.py:457`, and `callable_by`, `src/vfs/catalogue.py:1075-1121`) keeps its shape and its one `rungs_at` for each set of tools, and holds a tool callable at `read`. A served tree whose posture gives a caller with no name `read` at `/bin` now names every host's tool, where before it named only those at `contribute`. Reason: decision 1 makes reading and running one rung, and the check exists to say what a caller with no name can run. The side not taken: dropping the check, since a tree open to read now runs its tools and the host should be told at start.

### Every word is judged as a host's tool is

3. **Ruled on 2026-12-17: a named caller holds a word by the rung the root storage answers at its path.** `tool_rungs` loses its shortcut and asks every path of every caller but the system; a root that keeps no grants still answers every rung with no statement (`ask_rungs`). A listing of `/bin` puts every name of a page in the rights questions part 4 of the tool plan asks a page, at most two, for a named caller as for a caller with no name. Reason: the ruling's, a host may keep any tool from a caller, a shipped one among them. The side not taken: part 19's, a named caller holds every word.
4. **A grant or a revoke at a word's path, or beneath it, is taken.** `_SHIPPED_GRANT_DETAIL` and its refusal in `_route_grant` are removed; the row is stored as one at a host's tool's path is, at the seam address until part 4 moves it. A posture there was already taken. Reason: decision 3, with no rule left for a word that a host's tool lacks. The side not taken: part 19's refusal, which kept a row from reading as a restriction when it changed nothing; it now changes what the caller holds.
5. **The edge verbs hand the storage no held seams.** Part 16's `held` keyword, from the kernel through `mkedge` and `rmedge` to `judge_mkedge`, `judge_rmedge` and `Resolution.holding`, is removed. A tool end is judged by the rung the caller holds at its path, as every end is. Reason: it existed only to give a named caller the word it held by rule.

### Every builtin of bash is an entry

6. **Ruled on 2026-12-17: every builtin of bash is a shipped entry of `/bin`, but `.`.** `shipped_words` holds the 63 names of `SHELL_BUILTINS` less `.`, beside the 50 it holds today: 112 entries. Each builtin's manual is the text `help NAME` prints, `shell_manual(name)`, which the extension holds for all 63. Its row has a shipped entry's shape, as part 19's decision 6 built it. Reason: the ruling's, no word outside the rule. `bash` and `sh`, which part 9 of the tool plan made command words, are builtins of the crate and are listed as builtins.
7. **`.` is judged at `/bin/source`, and is listed nowhere.** No row can stand at `/bin/.`, which the path gate reads as `/bin`. bash runs `.` and `source` as one builtin, so a caller holds `.` exactly where it holds `source`, and a posture at `/bin/source` closes both. The machine is told `.` is refused whenever `source` is. Reason: the one lawful place for the rule to be decided. The side not taken: a made-up name such as `/bin/dot`, which no shell knows. It is choice 1. As built: the rule is built where the machine is handed its table, `.` beside `source` in `refused_builtins` whenever `source` is not held (`_word_tables`, `src/vfs/shell/host.py`, and `run_refused_builtin`, which looks `.` up as `source`). No line can show it, since `.` and `source` are refused when the line is parsed, whatever the rights say, with status 2; so `test_dot_is_judged_at_source` is a unit test of `_word_tables`, not a line test, and the rule takes effect only if the parser stops refusing them.
8. **`exec` of a builtin's path runs that builtin in one machine.** As part 19's decision 14 runs a shell word: one machine started on `"$@"` with the word and the words of `args` as its positional words, under the budgets of a line, at the call's `cwd` and `env`. `exec /bin/cd /x` changes nothing that outlives the call, `exec /bin/exit 3` answers status 3, and `exec /bin/echo a` prints `a`. Reason: an entry with the executable bit that cannot be run is a listing that lies. As built: eleven listed builtins, `eval`, `source`, `exec`, `trap`, `alias`, `unalias`, `jobs`, `fg`, `bg`, `disown` and `suspend`, carry the executable bit for a caller at `read` and are refused when the line is parsed, so `exec /bin/eval` and the like answer status 2 with the parser's reason, "refused: dynamic evaluation", "refused: aliases are not expanded" and the rest. The ruling that every builtin but `.` is listed binds, so they stay listed; for these eleven the reason above does not hold, and the listing says what a caller may read, not what the shell will run.
9. **`which` of a builtin prints its path, and `type` still names it a builtin.** `lookup_which` in the crate skips keywords and functions alone (`crates/vfs-shell/src/programs/mod.rs:437-445`). For a builtin the caller holds: `which cd` prints `/bin/cd`, status 0; `type cd` prints "cd is a shell builtin"; `type -a cd` adds "cd is /bin/cd"; `type -P cd` prints `/bin/cd`. Reason: part 19's decision 16 for a shell word, now true of a builtin, since it has a path.

### What a line is handed

10. **A line asks one `rungs_at` of every word's path, for every caller but the system.** Part 19's decision 15 asked it for a caller with no name; it is now asked for a named caller too, before the machine is made, inside the line's turn and under its deadline, held for that machine. The answer is read at `read` (decision 1). A failed question answers the line as part 19's decision 15 says for a caller with no name: nothing runs, and the errors `ask_rungs` answered are the line's. A line of the system asks nothing, since the system's line is refused before (`_SYSTEM_ACTOR_DETAIL`, `src/vfs/shell/host.py`), and a root that keeps no grants answers with no statement. Reason: decision 3 for a line. The side not taken: asking at each word's first use, which needs a request of the crate the host answers at a word's start and costs a question for each distinct word.
11. **The machine is handed the shell words held as its own, and the builtins not held as refused.** `_word_tables` trims the shell's tables to the words held, as built for a caller with no name, and hands a new keyword, `refused_builtins=`, the builtins the caller does not hold, with `.` beside `source` (decision 7). `ShellMachine` takes it (`crates/vfs-core/src/shell_binding.rs:121`) into a table of the shell beside `refused_programs` (`crates/vfs-shell/src/machine/shell.rs:347`).
12. **Ruled on 2026-12-17: a refused special builtin stops the shell that runs it, with status 126.** Where `dispatch` meets a name of `refused_builtins` that is special, the machine writes the refusal's words, `bash: line N: WORD: Permission denied`, on standard error, and ends the shell that runs the word with status 126, as `exit 126` would end it there: the line, or the subshell, or the script started by `exec`, that runs it. No later command of that shell runs. Reason: the ruling's, a check such as `test -f /data/input.csv || exit 1` must not be passed by a refused `exit`; POSIX ends a non-interactive shell when a special built-in meets an error. The side not taken: the line goes on. As built: `run_refused_builtin` (`crates/vfs-shell/src/machine/exec/command.rs`) looks the refused name up on `PATH` first, as decision 13 does, and ends the shell with 126 whatever the lookup answered. Where the caller's `PATH` holds a runnable file of that name, the file runs, as the caller and with the caller's own rights, and the shell then ends with 126 without the refusal's words; nothing is gained by it, and the check the ruling protects still stops. This is recorded, not changed.
13. **A refused builtin that is not special is, to the machine, a file at `/bin/<word>`.** `dispatch` passes it to the lookup on `PATH` as any word neither table holds, so it answers as part 19's decision 15 answers an unheld shell word by every route: at `list`, 126, "Permission denied"; at nothing, 127, "command not found"; `type` answers "not found", status 1, and `command -v` and `which` print nothing, status 1. The line goes on, as bash goes on after a command that failed. Reason: the ruling's, one answer for every word a caller may not run.
14. **`builtin WORD`, `command WORD` and `eval` reach the same refusal.** `builtin` and `command` of a refused builtin answer as the word typed bare answers, the special builtin ending the shell and any other failing; a word reached through `eval`, a function or `xargs` is dispatched by the same `dispatch` and meets the same table. A function a caller defines under a refused builtin's name runs, as a function is resolved first in bash, and runs only what the caller holds. Reason: a refusal that one spelling of the call goes round is no refusal. As built: `builtin`, `command`, a function and a subshell are routes and are pinned; `eval` is no route, since `eval` is refused when the line is parsed, so `eval exit` answers status 2 and never reaches the table.
15. **What a refused special builtin answers where the caller is shown nothing.** At `none` the refusal's words are `bash: line N: WORD: command not found`, and the status is still 126 and the shell still stops. Reason: the ruling says 126 and a stop, and the words follow what the caller may see, as decision 13 has them. It is choice 2.

## Cost

| What | Rides on | Count |
|---|---|---|
| `exec` of a tool | a verb call | unchanged: one `rungs_at` of the tool's path, now judged at `read` |
| a line | a line | for a named caller, one `rungs_at` of 112 paths before the machine is made, 3 statements warm and 7 to 16 cold, where it asked none; for a caller with no name, as built, with 112 paths in place of 50 |
| `ls /bin` | a verb call | for a named caller, every name of a page in part 4's at most two rights questions, where only a host's tools were; 112 shipped rows held in the process |
| a builtin's manual | a process | 63 more texts, already held by the extension; 75,957 bytes of manuals in all |

At the reference deployment, lines are a share of 150,000 verb calls a day and the added question is 3 statements warm: at most 450,000 statements a day if every call were a line, bounded by the count of words and never by the corpus. Nothing is added to a write, an index pass, a rebuild, a batch, a lock or a process's start.

## Tests

Each is written and seen failing before the code. In `tests/test_bin_words.py` unless another file is named.

- `test_a_named_caller_runs_a_tool_it_may_read`, in `tests/base/test_tools.py`: under `read` at `/`, a named caller with no grant runs `exec /bin/shout` and `shout` in a line; under `list` at `/bin/shout` it is answered `vfs.permission_denied`, 126; below `list`, `vfs.not_found`.
- `test_a_caller_with_no_name_runs_a_tool_it_may_read`, in `tests/base/test_tools.py`: the same for a caller with no name, answered `vfs.unauthenticated`, 126, below `read`.
- `test_a_server_tool_runs_at_read`, in `tests/mcp_servers/test_call.py`: a stub server's tool runs for a named caller holding `read`, and is refused at `list` before any request is sent, counted on the stub.
- `test_the_serve_check_names_a_tool_readable_by_a_caller_with_no_name`, in `tests/mcp/test_serve.py`: `read` at `/` with one host's tool refuses `serve` and names the tool.
- `test_a_named_caller_holds_a_word_by_the_posture_and_the_grants`: under `none` at `/`, a named caller lists no word, `stat /bin/wc` answers `vfs.not_found` and `wc` in a line answers 127; a grant of `read` at `/bin/wc` gives that caller `wc` by `exec` and in a line and no other word; a posture of `read` at `/bin` gives every word to every caller.
- `test_a_grant_at_a_words_path_is_taken`: `grant` and `revoke` at `/bin/grep` and `/bin/grep/x` succeed and change what the grantee holds.
- `test_every_builtin_of_bash_is_listed_with_its_help`: `ls /bin` answers the 50 shell words and the 62 builtins but `.`, read from the tables; `read /bin/cd` equals the standard output of `help cd`.
- `test_dot_is_judged_at_source`: as built, a unit test of `_word_tables`: with every word held no builtin is refused; without `source`, both `.` and `source` are refused; without `cd`, `.` is not. The line test this item first named, where `. /s.sh` and `source /s.sh` stop with 126 and a grant gives both back, cannot be built: the parser refuses both with status 2 whatever the rights say (decision 7).
- `test_exec_of_a_builtins_path_runs_it`: `exec /bin/echo a` prints `a`; `exec /bin/exit 3` answers 3; `exec /bin/cd /x` answers 0 and a later `exec /bin/pwd` prints `/`.
- `test_a_refused_special_builtin_stops_the_line`: under `none` at `/bin/exit`, with every other word held, the line `test -f /missing || exit 1; echo after` prints "exit: command not found" and no `after`, status 126; under `list` at `/bin/exit` it prints "exit: Permission denied", status 126; inside `( exit 1 ); echo after` the subshell ends with 126 and `after` prints.
- `test_a_refused_builtin_that_is_not_special_fails_and_the_line_goes_on`: under `list` at `/bin/cd`, `cd /x; echo after` prints "cd: Permission denied" and `after`, status 0; under `none` there, "cd: command not found".
- `test_every_route_to_a_refused_builtin_meets_the_refusal`: `builtin exit`, `command exit` and a function `f() { exit 1; }; f` stop the line with 126, and `eval exit` is not tried, since the parser refuses `eval` (decision 14); a function named `cd` runs in place of a refused `cd`; `builtin cd`, `command cd` fail and the line goes on; `type cd` answers "not found", status 1.
- `test_a_named_callers_line_asks_one_question`: a line of twenty words of a named caller sends one `rungs_at`, counted on a spy of the root storage; a line of the system is refused as built and asks none; a root with no grants asks none.
- `test_an_edge_at_a_word_is_judged_by_the_callers_rung`, in `tests/base/test_tool_edges.py`: under `none` at `/` a named caller's `mkedge` from `/docs/a.md` to `/bin/grep` answers `vfs.not_found`; with `read` at `/bin/grep` it is taken.
- `crates/vfs-shell/tests/laws.rs::a_refused_special_builtin_ends_the_shell_that_runs_it`: for each special name the parser lets through, a machine handed it as refused ends with 126 at the word and runs nothing after it, at the top of a line and inside a function, and a subshell running it ends with 126 while the line goes on. As built it covers 11 of the 15 names: `.`, `eval`, `exec` and `trap` are refused when the line is parsed, and there is no `eval` context, for the same reason.
- `crates/vfs-shell/tests/laws.rs::a_refused_builtin_is_a_file_on_path`: a machine handed `cd` as refused sends one `Lookup` for `cd`, counted, and none for `echo`.
- `crates/vfs-shell/tests/laws.rs::which_prints_a_builtins_path`: `which cd`, `type -a cd`, `type -P cd` as decision 9's rows; `which if` prints nothing. As built, not a test of its own: the rows are pinned at `tests/test_bin_words.py:653-654` with the rest of decision 9's rows in `test_which_prints_a_words_path_and_type_still_names_it_a_builtin`, and `which cd` printing `/bin/cd` in the restated row of `laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin`.

Restated, not new: every assertion of `contribute` as the rung of a call in `tests/base/test_tools.py`, `tests/base/test_exec.py`, `tests/test_bin_words.py` and `tests/mcp_servers/`; `test_a_named_caller_is_shown_and_may_run_every_word` and `test_a_grant_at_a_words_path_is_refused_and_a_posture_is_taken` of `tests/test_bin_words.py`, replaced by the tests above; part 16's held-word tests in `tests/base/test_tool_edges.py` and `tests/mcp_servers/test_edges.py`; the cases of `tests/shell/cases/` whose record prints nothing for `which` of a builtin, which gain a line of `tests/shell/deltas.txt`.

## Scope

In:

- `src/vfs/catalogue.py`: `TOOL_CALL_RUNG` removed; `answer_bin_exec`, `answer_bin_takes_stdin`, `callable_by`, `words_held` and `tool_rungs` read `VERB_RUNGS["exec"]` and judge every caller; the shipped catalogue holds the builtins.
- `src/vfs/tools.py`: `shipped_words` holds the builtins but `.`, and its docstring.
- `src/vfs/mcp_servers/call.py`: `MCP_CALL_RUNG` and `_CONTRIBUTE_RANK` removed.
- `src/vfs/base.py`: `_SHIPPED_GRANT_DETAIL` and its refusal; `_shell_words_held` for every caller; the `held` seams of the edge verbs.
- `src/vfs/tool_edges.py`: the `held` argument.
- `src/vfs/storage/backends/database/backend.py`, `judgements.py`, `rights.py`: the `held=` keyword and `Resolution.holding`.
- `src/vfs/shell/host.py`: `_line_run` asks for every caller; `_word_tables` hands `refused_builtins`; the module docstring.
- `src/vfs/shell/host_components.py`: `ProgramRunner.start` judges at `read`.
- `src/vfs/_native.pyi`: the keyword.
- `crates/vfs-core/src/shell_binding.rs`: the keyword.
- `crates/vfs-shell/src/machine/mod.rs`, `machine/shell.rs`, `machine/exec/mod.rs`: the table of refused builtins.
- `crates/vfs-shell/src/machine/exec/command.rs`: `dispatch`.
- `crates/vfs-shell/src/machine/builtins/control.rs`: `builtin`, `command` and `type` of a refused builtin.
- `crates/vfs-shell/src/programs/mod.rs`: `lookup_which`.
- The test files named, `crates/vfs-shell/tests/laws.rs`, `tests/shell/deltas.txt`.

Out: where a manual is kept, which stays the process's until part 4; the cap of `read` at `/bin` and `/mcp`, which is part 3's and has no subject while no caller can write a view; the heads of search, which rank the builtins' manuals as they rank every shipped word's until part 4 removes the head of `/bin`.

## What the docs must say

- `documentation/reference/access-levels.md`: that `exec` asks `read` of everything it runs, a host's tool, a word vfs ships, a builtin of bash, a connected server's tool and a stored script alike; and, in its own paragraph, that a tree published at `read` lets every caller who can read a tool run it, so a host keeps a tool from a caller by a posture or a grant at the tool's path and not by the rung of the tree.
- `documentation/reference/shell.md`: that every builtin of bash is listed in `/bin` with the text `help` prints, beside the shell's words; that `.` is decided at `/bin/source`; that `which` prints a builtin's path and `type` still names it a builtin; that every caller's line runs only the words it holds at `read`; that a refused special builtin stops the shell that runs it with status 126, naming the fifteen, and that any other refused word fails and the line goes on.
- `documentation/how-to/give-an-agent-a-tool.md`: that `read` at a tool's path runs it; that a posture at `/bin` or at one word's path decides every caller, named or not, shell words and builtins among them; that a host closing its root closes the shell too and gives it back by a posture or a grant at `/bin`; that a grant at a word's path is taken.
- `documentation/how-to/connect-an-mcp-server.md`: that a server's tool runs at `read`.
- `documentation/how-to/expose-over-mcp.md`: that the check before `serve` starts names every tool a caller with no name can read.
- `README.md`, the namespace block: the line for `/bin` says it holds the shell's words, bash's builtins and a host's tools.
- The docstrings of `exec`, `grant` and `set_posture`: what each answers at a word's path.

## Earlier decisions this reverses

- Tool plan part 5, its decision on `TOOL_CALL_RUNG` and the rung of a call, `contribute`; the plan's "The one idea" table row "Calls it: `contribute`" and rulings 52, 58 and 64 of 2026-12-06 as the plan carried them.
- Tool plan part 12, `MCP_CALL_RUNG`.
- Tool plan part 10, decisions 8 to 13, in the rung their check reads.
- Tool plan part 16, decision 3a and its choice 7, the held seams.
- Tool plan part 19: decision 5 (no builtin listed); decision 8's named half (a named caller holds every word); decision 9 (a grant at a word refused); decision 13 in its reason, since a word is now held by the rights; decision 15 in "for a caller with no name" and in its rung; decision 16's row "`which cd` prints nothing"; choices 1, 2, 6 and 8.
- The tool plan's choice 12, its side for a named caller.

## Not checked

- When the part was written, no probe ran a refused builtin. Once built, a code review ran it: a refused `exit` in a pipeline stage ends that stage only, as in bash, and `xargs exit` answers "No such file", as bash's `xargs` does. A here-document was not run, and a trap cannot be, since `trap` is refused when the line is parsed.
- Whether any case of `tests/shell/cases/` depends on `which` of a builtin printing nothing was not searched.
- The 63 manuals of the builtins were printed, not read for what they say.
- The cold cost of the line's question was counted on SQLite in memory, not on Postgres.

## Choices to confirm

1. **Where `.` is decided.** No row can stand at `/bin/.`, so the ruling that every builtin is an entry cannot hold for it. The side taken: `.` is judged at `/bin/source`, the same builtin under bash's other name, and listed nowhere. The other sides: a name of vfs's own such as `/bin/dot`, which no shell or caller knows; or `.` judged by no path, so it runs in every line, which leaves one word outside the rule of decision 3.
2. **The status and words of a special builtin a caller is shown nothing of.** The side taken: status 126 and a stop, as ruled, with the words "command not found", as decision 13 gives any word at `none`. The other side answers 127 at `none` and 126 at `list`, which follows decision 13's numbers and departs from the ruled 126.

## One line

Every tool runs at `read`, every builtin of bash but `.` is listed with its `help` text, `.` is decided at `/bin/source`, a named caller is judged by the posture and grants as a caller with no name is, a grant at a word is taken, and a refused special builtin stops its shell with 126 while any other refused word fails and the line goes on.
