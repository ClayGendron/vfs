# Code review of "A program calls a verb directly, such as `search`, through the door, as its caller"

2026-12-22, round 1. A fresh review of one commit, `fd0e5b39`, over `7e5f67ba`, against [part 13](../part-13-a-program-calls-a-verb-directly-through-the-door.md) with its `## Built` section, whose [spec review](../reviews/part-13-spec-review.md) came before it. The tree was a detached worktree, clean at the commit before and after. Mutations were made in a copy of it. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 45 minutes and was not used up. EXECUTED means it was run over the commit with wasiverse 0.1.0 and a full program store; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit: `tests/programs/test_door.py`, `tests/programs/test_door_runs.py`, `tests/base/test_session_guard.py`, `tests/documentation/test_programs_page.py` and `tests/lint`, 243 passed on two workers, the slow test of Python among them. `ty check` is at zero over `src` and `tests`; `ruff check` and `ruff format --check` are at zero over the program modules and tests. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `fd0e5b39` Let a program call a verb through the door, as its caller.
- New: `src/vfs/programs/door.py`, `tests/programs/test_door.py`, `tests/programs/test_door_runs.py`. Changed: `src/vfs/programs/words.py`, `src/vfs/programs/caller_files.py`, `src/vfs/session_guard.py`, four test files and four documentation files.

## Acceptance criteria against evidence

- Decisions 1 to 4, eight tools and no other: met. `exec`, `cli`, `grant`, `revoke`, `set_posture`, `destroy`, `add_member`, `add_mount` and `ls` each answer `unknown_tool` to a JavaScript program, EXECUTED. That each argument reaches its verb is met by the code and held by no test (M1).
- Decisions 5 to 7, one call, one verb, the run's directory: met. `test_a_call_is_one_charge_one_verb_one_step_and_one_row`, `test_a_relative_path_is_read_from_the_runs_directory`, `test_an_empty_path_is_refused_with_no_charge_and_no_verb`; the mutants of each were caught.
- Decisions 8 to 10, the answer, a whole body or a part, the bounds: met. The mutants that keep a part's `vid`, drop the two ceilings or drop the roll-up were caught.
- Decision 11, `grep` names files and counts: met, with a dead end the page does not name (M2).
- Decision 12, a verb that raises: met. The mutant that keeps the whole text was caught. One program's own mistake still reads as a fault of vfs (L4).
- Decisions 13 and 14, budgets and a stop: met. Without the wait of `settled` the test of a stop fails, EXECUTED.
- Decision 15, what is kept as a warning: met, but the size of a warning is not bounded (L1), and the case of an ordinary miss is held by a test that cannot fail (M1).
- Decision 16, the session: met. That `run_program` hands `windows` to the door is held by no test (M1).
- Decisions 17 to 20, the ask: met. `01`, `yes` and `1 ` leave the door closed, EXECUTED.
- What the docs must say: met but for M2, L2 and L3.

## Findings, most severe first

- **M1 (Tests: gap; major). Nothing holds that an argument a program sends reaches its verb, nor two rules of evidence and stamps.** `src/vfs/programs/door.py:300-560`, `src/vfs/programs/words.py:123`. The code is right today. These mutants survived `test_door.py`, `test_door_runs.py` (without the slow test, which uses none of them) and `test_session_guard.py`, EXECUTED:
  - `delete` always sent with `cascade=True`, so a program's plain `delete` of a folder removes the tree; the same always false; `delete` sent without its `if_vid`; `write` sent without `if_absent`, so it replaces a file it was told to leave; `edit` without `replace_all`.
  - `globs`, `globs_not`, `ext_not` and `case_mode` dropped everywhere; `fixed_strings`, `word_regexp`, `invert_match`, `max_count` and `output_mode` dropped from `grep`.
  - `Door` made by `run_program` without `windows`. A door `read` in a session is then made on the guard, and a body that was never handed over leaves a stamp. The two stamp tests make their `Door` by hand.
  - `is_a_start_miss` taken out of `Door._keep`. In `test_what_the_door_keeps_as_evidence` 150 refused reads fill the log before the `stat` of an absent path and the `read` of `/etc/x`, so the two are left out whatever the rule says.
  - **The fix**: three tests, written and run at `/tmp/claude-0/s/506659589881/scratchpad/probe-p13/newtests.py`, to be added to `tests/programs/test_door.py` with `classified` and `refused` imported. `test_every_argument_reaches_its_verb` calls each tool with every argument set to a value that is not its default and compares what the recording router was sent. `test_a_run_of_a_session_leaves_no_stamp_of_a_body_not_handed_over` goes through `session.exec`. `test_an_ordinary_miss_is_no_evidence` asks the two misses alone. All pass at the commit, and each mutant tried again, 16 of them, fails at least one.
- **M2 (Contract: gap; major). `grep` refuses every pattern with no three plain characters in a row, and the refusal and the page both send the program the wrong way.** `src/vfs/programs/door.py:374-392`, `documentation/reference/programs.md`, "The Eight Tools". The page and the help say "A regular expression".
  - EXECUTED, before and after a rebuild: `\d+`, `^#`, `hi`, and `hi` with `fixed_strings`, are each refused. So they are with `ext`, with `globs`, and with `paths` naming one file of eight bytes.
  - The refusal says "request the scan tier (allow_scan), or narrow the pattern, add globs or ext filters, or scope with paths". The door takes no `allow_scan`, and of the other remedies only a longer pattern helps. The shell's `grep` in a line answers the same pattern, since it asks for the scan itself where few files stand beneath (READ, `src/vfs/shell/served.py:321-333`).
  - Decision 3 leaves `allow_scan` out on purpose, and that stands. What is missing is the sentence.
  - **The fix**, text. In the help of `pattern`: "A regular expression, or plain text with fixed_strings, that holds at least three plain characters in a row." In the page, after the sentence on `grep`: "**Its pattern must hold three plain characters in a row**, such as `TODO`. A pattern without them, such as `\d+`, is refused even on one file, and `allow_scan`, which the refusal names, is not offered here. Open the files and search them in the program."
- **L1 (Scale: growth; minor). A refused door call puts the program's own text into the answer of `exec`, with no bound but the 16 MiB of all requests.** `src/vfs/programs/door.py:573-580`. A refusal of `grep`, `search` or `glob` quotes the pattern whole. `Door._keep` keeps up to 100 such refusals as they are, and each becomes a warning on the `Run`. The output budget of the run does not count them, so a host that set a small one is still handed them. It is Low because that budget is 16 MiB by default, so by default the answer at most doubles.
  - EXECUTED: a Python program that printed nothing sent `grep` a pattern of 900,000 characters 17 times, each a little different, and swallowed each answer. It met its deadline first, and the payload of `exec` was 10,803,785 bytes with 12 such warnings. Perl reached 2.7 MB in 3 before its fuel ran out.
  - A file call cannot do this, since its refusals name a path. The spec bounds a fault's text at 1,000 characters for the same reason, and `_entry_refusal` cuts a key at 200. `ResultError` says that a message is "non-load-bearing and truncatable" (READ, `src/vfs/result_errors.py`).
  - **The fix**, EXECUTED: in `_keep`, `for whole in answer.failures:` and `fact = whole.model_copy(update={"message": whole.message[:FAULT_CHARACTERS]})`. The same Perl program then answers 1,551 bytes, and the tests of the door pass. The program's own answer stays whole. A test: 5 distinct patterns of 100,000 characters leave 5 warnings of at most `FAULT_CHARACTERS` each. A path that is too long is quoted in `data["raw"]`; such refusals share one message, so one is kept, at most 1 MB. Leaving `raw` out of a kept fact closes that as well.
- **L2 (Contract: divergence; minor). The page's way round a long answer does not help JavaScript, and a `length` saves nothing on a whole file.** `documentation/reference/programs.md:345`. EXECUTED, as a share of the default instructions: `node` spends 0.96 to read a 4 MiB file as text with `readFileSync(path, "utf8")`, 0.95 by the door, and 0.93 by the door in parts of 1 MiB. As a `Buffer` it spends 0.004. Perl spends 0.00 on an opened file of 4 MiB. The figures the page gives are true: Perl 0.49 and all, `node` 0.24 and 0.71. **The fix**: "In Perl, read a long file by opening it. In JavaScript, open it and keep it a `Buffer`, since making text of it costs as much as the door does. Reading in parts by `length` costs the same in all, so name one only where a part is enough."
- **L3 (Contract: gap; minor). The page does not say how Perl sends true, and the obvious way is refused.** Seven arguments are true or false. EXECUTED: `replace_all => 1` dies with "expected boolean, got integer", and a `limit` held as the text "5" with "expected integer, got string"; `!!1` and `JSON::PP::true` pass. **The fix**, after the examples: "In Perl, send true as `!!1` and false as `!!0`, and add 0 to a number that was read from text."
- **L4 (Adversarial: minor). A pattern of 500 nested groups is told to the host as a fault of vfs.** EXECUTED: `grep` of 500 pairs of parentheses round one letter raises `RecursionError`. The program is told `tool_error`, the run has a `vfs.internal` warning, and the host's log one `ERROR`. The verb called directly raises the same, so the cause is `grep`'s and older than this commit. The door contains it as decision 12 asks. **What closes it**: a spec of its own for `grep` to answer `vfs.invalid`; nothing in this part.
- **L5 (Contract: minor). The door's bound on `start` names a figure the verb does not take.** `src/vfs/programs/door.py:86, 443`. The door answers "start is from 0 to 9223372036854775807", and the verb then refuses anything past 2147483647, for one charge. The verb answers `vfs.invalid` for -1, 2**63 and 2**70 by itself, EXECUTED. **The fix**: `_LARGEST_OFFSET: Final = (1 << 31) - 1`.

## The departures

- **1, what a long answer costs Perl and JavaScript**: documenting it is enough. A smaller default `length` would turn a whole read of a file of 2 MiB, which both can afford, into a refusal, and a run that spends its instructions is told so plainly. A smaller figure for two of three programs would also make one tool mean two things. The sentence of advice needs L2.
- **2 and 3, `DoorFault` and the log**: right. The text of a fault reaches the host's log alone, one line a run and at most 1,000 characters; the program and the `Run` are told only that it broke. No path was found by which a body the caller may not read reaches a warning.
- **4, `max_tool_requests` of at least four**: right. With 20 verb calls, 80 requests refused before a verb are answered and the 81st is told `budget_exceeded`; the program goes on.
- **5, a `start` that is named asks for a part**: right.
- **6, a missing dot file in the home is kept**: right. A program's start opens such files unasked, which is why the rule stands for file calls. A call of the door names the path on purpose, so its miss is news.
- **7, the stop tests use a held write**: right, and see the Adversarial lens for real commits.

## Lenses

### Contract

The spec was read beside `door.py`, `words.py`, `caller_files.py` and `session_guard.py`, and wasiverse's `_door_tools.py` beside decision 14. The three examples of the page and the policy of the production page were run as written. Clean: the refusal of each argument the door does not offer; the policy, with 126 for a typed word, an export, `env`, `xargs` and a direct call; the table of tools and the bounds; the glossary; `remember`, which leaves what `read` leaves.

### Scale

Clean: 10,000 `paths` to `stat`, `search`, `grep` and `glob`; 10,000 `entries`; 100,000 extensions; 30,000 patterns in `globs`; an `edit` that grows a file by 900 KB. Each was answered with no fault. A pattern of 900,000 characters to `glob` is `vfs.unavailable`. A task of a call that ended is let go. All on SQLite; Postgres was not run. Growth: L1.

### Tests

42 mutants. 25 were caught. 17 survived: 16 are M1's, and the last, `include_bytes=True`, changes nothing, since no row the door answers holds bytes.

### Ownership

Clean. `door.py` holds everything that crosses, on its own rung of the ladder. `is_a_start_miss` is asked by both and stands in `caller_files`. `remember` is the guard's own step under a name, so no stamp is made outside the guard. The `isinstance` in `Door._read` is what decision 16 states.

### Adversarial

- **Stops over real commits**, EXECUTED on a SQLite file: 24 runs of a Perl program that writes 40 files a call without end, 8 cancelled at a random time, 8 past their deadline and 8 past their verb calls. In none did a file appear after `exec` had answered, and no call was half stored. The same 24 with the wait taken out were clean too, so the held write of the test is what shows the need for the wait.
- **After a stop no call lands**: `RunMeter.charge` refuses every charge once the run is settled, and a run that called no verb is let go with the meter stopped, READ.
- **Many calls at once**: `Promise.all` in JavaScript makes them one after another; a thread and `asyncio` in Python cannot start; Perl cannot fork, EXECUTED.
- **Odd arguments**: 37 asks, among them a path as a list, a `vid` of NULs, a `max_count` of 400 digits and a `delete` of `/`. None was a fault but L4's.
- **Python's image**: a name one run set on the module `host` is not there in the next, EXECUTED.

## Security

Asked as three callers, one with grants, one with none and anonymous, and the first also through a session: `search`, `glob`, `grep`, `stat` and `read` over a granted folder, a read-only one, a hidden one, a mount, `/bin`, `/.vfs` and a path a policy denies. Every answer had the same rows and the same errors as the caller's own verb, EXECUTED. Eleven changes were refused as the verb refuses them, or were allowed where the caller holds the right.

- **No right is widened.** `authority`, `as` and `allow_scan` are refused by name before vfs runs. No tool names a caller.
- **Who opens the door**: the caller of the run, by its environment, and not the application. A stored script can set the ask for what it starts. The spec and both pages say so, and that it is no permission; an application that wants the door shut adds the policy. No finding, since the spec settles it.
- **The guard of a session holds.** After another caller's change, a door `stat`, `grep`, `glob`, `search`, a `read` cut for its size, and a part with no bytes each left the next `write`, `edit` or `delete` refused `vfs.conflict.changed`; so did a `vid` taken from `stat` and sent as `if_vid`, EXECUTED. An `append` passes, as the verb's does.
- **L1 is the one bound that a program can pass**: informational, since the text is its own.

## Not reached

Postgres; a policy that asks; memory; a door answer of 4 MiB in Python beyond the commit's own test.

## Disposition

2026-12-22, for round 1. Nothing here was reviewed again.

- **M1: closed as written.** The three tests are in `tests/programs/test_door.py`, each in the section of its subject. Each of the 16 mutants was run again over that file and fails one of them (EXECUTED).
- **M2: closed as written, in text.** The help of `pattern`, "The Eight Tools" of the page, and decisions 3 and 11 say what `grep` needs. `test_grep_needs_three_plain_characters_in_a_row_and_says_so` holds the refusals and the help, and was seen failing before the help changed.
- **L1: fixed as written, and `raw` is left out of a kept fact.** `test_a_kept_refusal_is_bounded_and_the_programs_answer_is_whole` was seen failing before the fix, and fails with either half taken out.
- **L2: closed as written**, in "The Answer" of the page.
- **L3: closed as written**, after the examples of "The Door".
- **L4: not fixed here.** Part 13 records it under what is left out, as work with a spec of its own, which is not written yet.
- **L5: fixed as written.** The test of the bounds was seen failing before the fix, and `test_the_largest_start_is_one_the_verb_takes` holds that the bound is not too low.

## Verdict

Does not land yet: M1, arguments and two rules whose loss no test sees, closed by the three tests written; and M2, a `grep` that sends a program to an argument it does not have, closed by text. No High. No call through the door was found that reaches what its caller may not. The rest is Low.

## Round 2

2026-12-22, re-read on `9b968c51`: the fixes for round 1, in `src/vfs/programs/door.py`, `tests/programs/test_door.py`, the page and the spec. The box was 20 minutes and was not used up. The two commits between it and `fd0e5b39` touch other things and were not judged.

EXECUTED at the commit: `test_door.py`, `test_door_runs.py`, `test_programs_page.py`, `test_session_guard.py` and `tests/lint`, 255 passed on two workers. `ruff check`, `ruff format --check` and `ty check` are at zero over `src` and `tests`. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

- **M1: closed.** The 16 mutants that had survived were run again over `test_door.py` alone, and none survives, EXECUTED. The one of `windows` fails `test_a_run_of_a_session_leaves_no_stamp_of_a_body_not_handed_over`, the one of the start miss fails `test_an_ordinary_miss_is_no_evidence`, and the other 14 fail `test_every_argument_reaches_its_verb`.
- **M2: closed.** The help, the page and decisions 3 and 11 agree with what was run: `TODO`, `TODO|FIXME`, `(TODO|FIXME) hi` and `\bfoo\b` are taken; `TODO|hi`, `\d+` and `(a|b)\d` are refused, EXECUTED.
- **L1: closed.** The Python program of the 10.8 MB answer now leaves 1,433 bytes, and the Perl one that named paths of 900,000 characters 555 in place of 900,580, EXECUTED. Refusals that are the same in their first 1,000 characters are kept as one, which loses nothing the caller could use. The mutants that take out the cut, or keep `raw`, are each caught.
- **L2: closed.** For a file of 4 MiB `node` spends 0.004 of the default instructions on a `Buffer`, 0.96 on text, and 0.93 by the door in parts, EXECUTED, as the page says.
- **L3: closed.** `!!1`, `!!0` and a number with 0 added were each taken in Perl as the page writes them: `cascade => !!0` left a folder that is not empty, and `!!1` removed it, EXECUTED.
- **L4: recorded, not fixed**, as round 1 asked. The spec names it under what is left out, as separate work. The verb called directly still raises `RecursionError`, EXECUTED.
- **L5: closed.** 2**31 - 1 is answered and 2**31 is refused with that figure. A bound of 2**63 - 1, and one lower by 1, are each caught.

Decisions 3, 9, 11 and 15 and `## Built` were read against the code and the page, and agree. The fixes brought no new finding.

**Verdict of round 2**

Lands: M1, M2, L1, L2, L3 and L5 are closed, and L4 is older than this part and recorded as separate work.
