# Spec review: the shell's own words and wasiverse's programs are in `/bin` from the start, and a posture decides them for a caller with no name (second round)

Reviewed: [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md), at commit `e9350b0a`, SHA-256 beginning `b1027371b32e`, on 2026-12-17. The review was made by a reader that did not write the part or the first review. It is the second review of the part: [the first](part-19-plan-review.md) was answered in the part's section "Answers to the review of 2026-12-17", and each answer was checked here against the part and the tree of this lane, not taken as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its lines that name part 19 and its choices 12 and 14; [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md); the part's third probe and [its output](../probes/part_19_routes_output.md); the built tree in this lane at `src/vfs/shell/host.py:1-60`, `:150-175`, `:240-265`, `:520-640` and `:875-890`, `src/vfs/shell/host_components.py:240-300`, `src/vfs/shell/programs.py:313-329`, `src/vfs/catalogue.py:700-740` and `:990-1075`, `src/vfs/views.py:110-160`, `src/vfs/base.py:1550-1565`, `:3984-4005` and `:4471-4500`, `src/vfs/mounts.py:213-230`, `crates/vfs-shell/src/machine/exec/lookup.rs:100-360`, `crates/vfs-shell/src/machine/exec/mod.rs:126-200`, `crates/vfs-shell/src/machine/exec/command.rs:585-640`, `crates/vfs-shell/src/machine/children.rs:40-90`, `crates/vfs-shell/src/machine/shell.rs:660-675`, `crates/vfs-shell/src/manuals/mod.rs:97-111`, `crates/vfs-shell/src/programs/files/find.rs:215-240` and `crates/vfs-core/src/shell_binding.rs:118-152`. Not read: any summary of the part, any account of how it was written or answered, any expected verdict; none was offered. The procedure is the skill with the changes the brief of this phase gives: this file is written here and not under `context/reviews/`, its shape is that of [the review of part 14](part-14-plan-review-2.md), and the skill's step 7 (a Mermaid diagram) is not applied, since the part template under `agents/` has no diagram. The time box was 45 minutes; it was reached with every section written. Not reached: the Postgres leg (the part adds no statement beyond part 3's `rungs_at`, which is tested on both engines); parts 10, 15 and 16 beyond the lines the part cites; the wasi-python repository, which is not in this lane; the docs app.

Probes, run through the lane's `vx` on Python 3.13 and SQLite in memory, from scratch files under the build's `reports/P19/` (not in this tree). Probe D, as a named caller, with `cat` taken out of `programs=` and `grep` out of `host_programs=`, out of `HOST_MANUALS` and out of the table `ProgramRunner.start` reads: `cat --help`, `echo a | cat`, `grep --help` and `echo a | grep a` answered 127, "command not found"; `type cat` and `type -a grep` answered "not found", status 1; `command -v cat` and `which cat` printed nothing, status 1; `help cat` answered "no help topics match"; `man cat` and `man grep` answered "No manual entry", status 16; `xargs cat`, `env cat` and `timeout 5 cat` answered 127, "No such file or directory"; `echo ok` printed `ok`. A first run that left `grep` in the table `ProgramRunner.start` reads ran `grep` in full, since the machine sends `Start` for every word that is not a library program of its table, whatever `host_programs=` holds (READ `lookup.rs:263-300`). Probe E, as a caller with no name with two tools of a host: under `read` at `/` and `contribute` at `/bin/shout`, `exec` of `shout` ran and of `whisper` answered 126; under `read` at `/`, `contribute` at `/bin` and `none` at `/bin/whisper`, `ls /bin` listed `shout` alone and `exec` of `whisper` answered 126. So a posture at a tool's own path decides it today, as decision 8 needs for a shipped entry.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The answers to the first review, checked

1. H1, decision 15's mechanism: answered. The machine takes its tables from the host on each start (READ `shell_binding.rs:151-152`, `host.py:587-596`), so a table trimmed to the words held is buildable with no change to the crate (EXECUTED, probe D). The `Start` gate the decision names is needed and sufficient for a word of the host's table (EXECUTED, probe D's first run). Every route the decision lists answers as stated: `xargs`, `env` and `timeout` resolve through `resolve_and_execute` (READ `children.rs:63`; EXECUTED, probe D), `help` and `man` know only the machine's table (READ `manuals/mod.rs:97-104`), and the library's `find` refuses `-exec` (READ `find.rs:224-228`). The contradiction for `man`, `which` and `--help` is removed by decision 15's fourth item.
2. M1, a failed question: answered; the three errors are `ask_rungs`' own (READ `views.py:138-157`), and every storage of the tree implements `rungs_at`, so `unsupported` is reached only by a storage outside it (READ `storage/backends/database/backend.py:1430`).
3. M2, the stale tree: answered; "Builds on", "What the code does today", decisions 11, 14 and 17 and the cost table agree with this lane (READ the cited lines; EXECUTED, probe E for the posture at a tool's path). The part's first sentence still says "It has not been reviewed, and nothing is built" (L4).
4. L1 to L5: answered as the Disposition of the first review says; L5 is built as ruled.

## Decisions, one line each

1. Decisions 1 to 3: hold on the rulings.
2. Decision 4: holds; EXECUTED, `library_programs()` is 36 names, none a builtin of bash.
3. Decision 5: holds.
4. Decision 6: holds; `_tool_row` is the row shape (READ `catalogue.py:1423`).
5. Decision 7: holds.
6. Decision 8: ruled; built as ruled; a posture at a tool's own path decides it today (EXECUTED, probe E); how a short spelling follows a posture at the word it spells is not stated (L2).
7. Decision 9: holds; `_route_grant` also carries `set_posture` and `grants` (READ `base.py:3982`, `:4002`), so the refusal must branch on the operation, which the decision's text already says.
8. Decision 10: holds.
9. Decision 11: holds; READ `_list_head`, at most two questions a page.
10. Decision 12: holds.
11. Decision 13: holds on part 10's reason.
12. Decision 14: holds; READ `answer_bin_exec`, `--help` asks `read`; its cost row omits the rights questions of a caller with no name (L1).
13. Decision 15: holds; EXECUTED, probe D; where the one question sits against the line's turn and deadline is not said (L3).
14. Decision 16: holds.
15. Decision 17: holds as a statement; READ `base.py:1557-1560`, `mounts.py:213-230`.
16. Decisions 18 to 21: not built here, by the brief; consistent with 4 to 17.
17. Decisions 22 and 23: hold.

## Acceptance criteria, countable as written

1. `test_every_shell_word_is_listed_where_no_tool_was_added`: countable.
2. `test_a_words_manual_is_what_help_prints`: countable.
3. `test_a_shipped_row_has_a_tools_shape`: countable.
4. `test_a_named_caller_is_shown_and_may_run_every_word`: countable.
5. `test_a_caller_with_no_name_holds_a_word_by_the_posture`: countable; "a line of twenty shell words asks one `rungs_at`" holds only for words that touch no view of the root, since a view asks its own (READ `views.py:148` is the one caller of `rungs_at`) (L4).
6. `test_a_word_a_caller_with_no_name_does_not_hold_answers_as_a_hosts_tool_by_every_route`: countable; probe D shows the routes it names answer as a missing file once the word leaves the tables.
7. `test_a_line_of_a_caller_with_no_name_runs_nothing_when_the_question_fails`: countable with a test storage of its own for `unsupported`.
8. `test_a_hidden_tool_leaves_no_trace_among_the_words`: countable.
9. `test_a_grant_at_a_words_path_is_refused_and_a_posture_is_taken`: countable.
10. `test_a_shipped_name_is_neither_added_nor_removed`: countable.
11. `test_exec_of_a_word_runs_it_as_the_caller`: countable.
12. `test_exec_of_a_word_through_a_session`: countable.
13. `test_a_policy_denies_exec_of_a_word_and_not_the_word_typed`: countable.
14. `tests/mcp/test_serve.py::test_the_check_names_no_shipped_word`: countable.
15. `crates/vfs-shell/tests/laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin`: countable; a machine handed tables without `grep` sends a `Start` before its `Lookup` (READ `lookup.rs:280-310`), which the case's count must allow.
16. `tests/shell/cases/` with `deltas.txt`: countable.
17. Part 15's added case: countable once part 15 lands.

## The tests and the scope

The scope is one landing and is green at its end. It names `host.py` and `host_components.py` for the trimmed tables and the `Start` gate, and the crate only where the build finds `type -a` needs it; probe D shows the trimmed tables need nothing of the crate (EXECUTED). Dependencies: parts 2, 3, 4, 8 and 9, built in this lane; part 15, not built, not waited on; spec 6, not written. The plan's known-issue lines that say `session.exec` passes no guard (plan lines 130-131) describe the tree before part 8 was built; they are the plan's and hold nothing here.

## Scale and the production posture

Per verb call: a named caller's listing, `stat`, `read` and line add no statement (READ, `_list_head` asks the head only where tools exist or the caller has no name). A caller with no name adds one `rungs_at` of 49 paths a machine, and `exec` of a word's path adds one question for the word's rung beside the machine's own (L1); each rides on the share of the 150,000 daily verb calls made with no name and is bounded by the shipped count, never the corpus; on a root with no grants `ask_rungs` asks nothing (READ `views.py:142-143`). Per file write, per index visit, per batch, per corpus and per lock: nothing is added (INFERRED; the part writes no row and takes no lock). The 10,000-entry batch: `stat(paths=...)` of `/bin` paths deduplicates its seams, at most the shipped count plus the host's tools (READ `dedup_seams`). A read never waits on a writer: `rungs_at` is a read, and the part adds no write. Both engines: no SQL beyond part 3's `rungs_at`.

## Constitution and AGENTS.md checks

Primitives: Namespace and Entry, as part 4's tools are; no sixth thing. No numpy, no designed scale cap, no pure-Python fallback. `assert` is not proposed as a check. The tests count `rungs_at`, `Lookup` and `Execute`, and time nothing.

## Premortem

1. Built with the lists trimmed and the `Start` handler left as it is, and a caller with no name runs `grep` and `find` where the posture refuses them: decision 15 names the gate, probe D's first run shows it is needed, and the every-route test types `grep`; checked and found clean.
2. Built, and a host that closes `/bin/traverse` to a caller with no name finds `trav` still running it: L2.
3. Built with the one question asked before the line's deadline applies, and a stalled transport holds a line of a caller with no name past every budget: L3.

## Findings, most severe first

**L1. The cost of `exec` of a word's path omits the questions of a caller with no name.** ([Cost](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#cost)) `exec` asks the word's rung first (READ `catalogue.py:728`), and the machine it starts then asks its own `rungs_at` by decision 15. Fix text for the row: "one machine and the statements of the verbs the word calls; for a caller with no name, one rights question for the word's rung and the machine's one `rungs_at` of the shipped paths; through a session, one `write` more where the reply is cut". Answered by the text alone.

**L2. A short spelling's posture is not said against the word it spells.** ([Decision 15](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one), [decision 8](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#who-is-shown-a-shipped-entry-and-who-may-run-it)) Decision 15 judges `trav` at `/bin/trav`, and `ProgramRunner.start` maps a spelling to its word before it looks the word up (READ `host_components.py:260`), so the gate must judge the name typed, and a posture of `none` at `/bin/traverse` leaves `trav` running `traverse`. The machine's manual of `trav` is the spelled word's text (READ `manuals/mod.rs:106-110`), which a table trimmed of `traverse` drops. Fix text for decision 15's second item: "A short spelling is judged at its own path, and the `Start` handler judges the name typed, before it maps a spelling to its word; where the spelling is held, the machine keeps the spelled word's manual. A posture that closes a word does not close its spelling: a host closes `/bin/trav` beside `/bin/traverse`." The same sentence goes in decision 8's stated cost and in the how-to of "What the docs must say". Answered by the text alone.

**L3. Where the one question sits against the line's turn and deadline.** ([Decision 15](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one)) `_line_run` takes the line's turn and then makes the machine under `_within(deadline, ...)` (READ `host.py:598-627`, `:688`); "before the machine is made" leaves the question free to run outside both. Fix text for decision 15's first item: "It is asked inside the line's turn and under its deadline, and a deadline that passes during it answers the line as a deadline passed before the machine was made answers it (`_timed_out`)." Answered by the text alone.

**L4. Two wordings.** ([The part's first paragraph](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md), [Tests](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#tests)) The first sentence still says "It has not been reviewed, and nothing is built", which its own later sentences contradict. Fix text: "A draft, written on 2026-12-15 against `dev` at `c279eb26`, from three rulings of that day; nothing of it is built." The count of `test_a_caller_with_no_name_holds_a_word_by_the_posture` needs its words named. Fix text: "A line of twenty shell words that touch no view of the root asks one `rungs_at`, counted". Answered by the text alone.

## Checked and found clean

- The trimmed tables need no change to the crate, and every route of a line answers a word left out of them as a missing file (EXECUTED, probe D).
- The `Start` gate is needed beside the trimmed lists, and the decision names it (EXECUTED, probe D's first run; READ `lookup.rs:263-300`).
- A posture at a tool's own path and at `/bin` decides a caller with no name today (EXECUTED, probe E), which decision 8 extends to shipped entries.
- `help` and `man` print only what the machine's table knows (READ `manuals/mod.rs:97-104`; EXECUTED, probe D).
- No library program is a builtin of bash, so `"$@"` of decision 14 runs the word named (EXECUTED, the 36 names; READ `children.rs:57`).
- Every storage of the tree answers `rungs_at`, so decision 15's refusal on `unsupported` touches no built root (READ).
- No statement grows with a batch; the one question of a machine is bounded by the shipped count; nothing is added to a write, an index pass, a rebuild or a lock; no read waits on a writer.
- Decisions 18 to 21 bind spec 6 and are not built here; no wasiverse word is listed.

## Disposition

To be filled by the author of the part.

## Verdict

Fit to build: four Lows, each with its fix text, none needing a ruling. On `e9350b0a`, SHA-256 beginning `b1027371b32e`.
