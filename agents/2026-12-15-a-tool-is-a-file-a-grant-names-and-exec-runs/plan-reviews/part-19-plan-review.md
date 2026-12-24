# Spec review: the shell's own words and wasiverse's programs are in `/bin` from the start, and a posture decides them for a caller with no name

Reviewed: [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md), at commit `018683f8`, SHA-256 beginning `38d35bc2f012`, on 2026-12-17. The review was made by a reader that did not write the part, and it is the first review of the part, the text restated on 2026-12-17 included. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its ninth and tenth rulings of 2026-12-15, the ruling of 2026-12-17, its row of part 19 and choices 12 and 14; [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md); the two probes of the part and their outputs; the built tree in this lane at `src/vfs/catalogue.py:1-760` and `:975-1110`, `src/vfs/views.py:114-157`, `src/vfs/base.py:1540-1565`, `:3575-3600` and `:3905-4005`, `src/vfs/session.py:733-761`, `src/vfs/shell/host.py:1-170`, `:254-257`, `:553-600` and `:920-1000`, `src/vfs/shell/host_components.py:255-400`, `src/vfs/tools.py:218-227`, `src/vfs/authority.py:232-400`, `crates/vfs-shell/src/machine/exec/lookup.rs:115-230`, `crates/vfs-shell/src/programs/pure.rs:546-566` and `crates/vfs-shell/src/machine/builtins/control.rs:395-470`. Not read: any summary of the part, any account of how it was written, any expected verdict; none was offered. The procedure is the skill with the changes the brief of this phase gives: this file is written here and not under `context/reviews/`, its shape is that of [the review of part 14](part-14-plan-review-2.md), and the skill's step 7 (a Mermaid diagram) is not applied, since the part template under `agents/` has no diagram. The time box was 45 minutes; it was reached with every section written. Not reached: the Postgres leg (the part adds no statement of its own beyond `rungs_at`, which part 3 built and tests on both engines); parts 10, 15 and 16 beyond the lines the part cites; the wasi-python repository, which is not in this lane; the docs app.

Probes, run through the lane's `vx` on Python 3.13 and SQLite in memory, from scratch files under `reports/P19/`. Probe A, as a caller with no name on a new file system: `which grep` printed nothing, status 1; `type -a grep` printed "grep is a shell builtin" alone; `type -P grep` printed nothing, status 1; `command -v grep` printed `grep`; `echo $PATH` printed `/bin`; `grep --help | head -1` printed grep's usage line; then, as the system, `grant("/bin/grep", "alice", "read")`, `set_posture("/bin/grep", "none")`, `set_posture("/bin", "none")` and `grant("/bin", "alice", "read")` were each taken and stored at the face path. Probe B: `grant("/bin/grep", "*", "read")` answered `vfs.invalid`, "'*' is not a grantable principal id", so a posture cannot be written through `grant`. Probe C: `library_programs()` holds 36 names, `PROGRAMS` 12, `SPELLINGS` maps `trav` to `traverse`, `HOST_MANUALS` holds 11; `man`, `which`, `ls`, `cat`, `env`, `xargs` and `timeout` are among the 36; `capabilities()` of a new file system with no tool holds `exec`; `ls /bin` as a caller with no name answered status 0 and an empty listing.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds on the ruling; READ, part 4's name check already refuses every shell word (`src/vfs/tools.py:218-227`).
2. Decision 2: holds on the ruling; nothing of it is built here.
3. Decision 3: holds on the ruling; nothing of it is built here.
4. Decision 4: holds; EXECUTED, probe C, 36 + 12 + 1 = 49 entries, read from the tables `_line_run` already hands the machine (`src/vfs/shell/host.py:587-588`).
5. Decision 5: holds; its reason is stated.
6. Decision 6: holds; `_tool_row` is the row shape (READ `src/vfs/catalogue.py:1423`), and a merge of two sorted runs before the page is cut is buildable on `_list_head`'s bisect over `catalogue.paths`.
7. Decision 7: holds; one text per word is the shell's own rule.
8. Decision 8: ruled for a caller with no name and built as ruled; the side taken for a named caller holds on its reason; the cost of the ruled rung is reported in L5.
9. Decision 9: holds; EXECUTED, probe A, a grant and a posture at `/bin/grep` are taken today and stored at the face path, so the refusal is new code at `_route_grant`; a path beneath a shipped entry is not named (L4).
10. Decision 10: holds; READ, a policy sees the `exec` step (`src/vfs/base.py:3763-3771`).
11. Decision 11: holds in outcome; "the one rights question part 4 asks for that page" is not the built count (M2).
12. Decision 12: holds; READ, `Catalogue.with_removed` already raises `ValueError` for a name not registered (`src/vfs/catalogue.py:183-195`), so only the message is new.
13. Decision 13: holds on part 10's reason for a stored script.
14. Decision 14: holds in outcome; how one machine is started with words unparsed is not drafted (L4), and `exec` of a word with `--help` for a caller with no name at `read` is not said (L3).
15. Decision 15: the mechanism is undecided and the decision contradicts itself for `man`, `which` and `--help`: H1; what a line answers when the one question fails is undecided: M1.
16. Decision 16: holds for a named caller; EXECUTED, probe A, the column "Before this part" is what the built tree prints; READ, `which` and `type -P` already send a `Lookup` of `PATH` (`crates/vfs-shell/src/programs/pure.rs:550-566`, `control.rs:409`), so a shipped row at `/bin/grep` may be all they need; for a caller with no name it collides with decision 15 (H1).
17. Decision 17: holds; READ, already true wherever a mount serves `read` (`src/vfs/base.py:1559-1560`), which makes its test pass before the code (M2).
18. Decisions 18 to 21: not built here, by the brief; read for consistency with 4 to 17 and found consistent.
19. Decision 22: holds; part 15 is not built, and scoped `search` over `/bin` answers an empty ranking today (READ `src/vfs/catalogue.py:578-600`).
20. Decision 23: holds; parts 4, 8 and 9 are built in this lane.

## Acceptance criteria, countable as written

1. `test_every_shell_word_is_listed_where_no_tool_was_added`: countable.
2. `test_a_words_manual_is_what_help_prints`: countable.
3. `test_a_shipped_row_has_a_tools_shape`: countable.
4. `test_a_named_caller_is_shown_and_may_run_every_word`: countable; under `none` at `/` the named caller reads no file, so `wc` must be fed on standard input, which the text should say.
5. `test_a_caller_with_no_name_holds_a_word_by_the_posture`: countable once H1 decides what `man`, `which` and `--help` answer at `read`; as written its case "under `read` at `/` ... reads a manual" does not say by which route.
6. `test_a_hidden_tool_leaves_no_trace_among_the_words`: countable.
7. `test_a_grant_at_a_words_path_is_refused_and_a_posture_is_taken`: countable.
8. `test_a_shipped_name_is_neither_added_nor_removed`: countable.
9. `test_exec_of_a_word_runs_it_as_the_caller`: countable.
10. `test_exec_of_a_word_through_a_session`: its first case cannot be met: `wc` over one file prints one line, never 32,768 characters (L2).
11. `test_a_policy_denies_exec_of_a_word_and_not_the_word_typed`: countable.
12. `test_capabilities_hold_exec_with_no_tool_added`: countable, and passes before the code on a file system whose mount serves `read` (M2).
13. `tests/mcp/test_serve.py::test_the_check_names_no_shipped_word`: countable.
14. `crates/vfs-shell/tests/laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin`: countable for a named caller; no case for a caller with no name (H1).
15. `tests/shell/cases/` with `deltas.txt`: countable; the default `PATH` is `/bin` (READ `src/vfs/shell/host.py:164`), so a bash record that prints `/usr/bin/<name>` differs and needs its delta line, as the part says.
16. Part 15's added case: countable once part 15 lands; not waited on by decision 23.

## The tests and the scope

The scope is one landing and is green at its end. It names `host.py` for the rights question of a machine and the crate only for `which` and `type`; the crate's resolver runs a library program with no request to the host (READ `src/vfs/shell/host.py:20-24`, `:587`), so a question asked "before the machine's first shell word runs" needs either a crate hook outside the scope or a question asked when the machine is made, and which one is not decided (H1). Dependencies: parts 2, 4, 8 and 9, built in this lane, though the part calls them "drafted and not built" (M2); part 15, not built, not waited on; spec 6, not written, not built here.

## Scale and the production posture

Per verb call: a named caller's listing, `stat`, `read` and line add no statement (READ, the design asks no question; probe C's anonymous `ls /bin` today asks one). A caller with no name adds one `rungs_at` of 49 paths a machine and one a listing page; part 3's `rungs_at` answers many paths in one call, so the cost is bounded by the shipped count, never the corpus, and rides on the share of the 150,000 daily verb calls made with no name. Per file write, per index visit, per batch, per corpus and per lock: nothing is added (INFERRED; the part writes no row and takes no lock). The 10,000-entry batch: `stat(paths=...)` of 10,000 `/bin` paths asks a named caller nothing and a caller with no name one `rungs_at` of the distinct seams, at most the shipped count plus the host's tools (READ `answer_bin_batch`, `dedup_seams`). A read never waits on a writer: the part adds no write. Both engines: no SQL is added beyond `rungs_at`. One cost line is wrong: `which NAME` for a caller with no name is one rights question, not "no statement" (L1).

## Constitution and AGENTS.md checks

Primitives: the part composes Namespace and Entry (an entry no storage stores, as part 4's tools are) and adds no sixth thing. No numpy, no designed scale cap, no pure-Python fallback, no import or comment rule touched by the text. `assert` is not proposed as a check. Counting, never timing: the named tests count `rungs_at` and requests.

## Premortem

1. Built, and a caller with no name under `read` at `/` gets status 126 from `man grep`, `which grep` and `grep --help`, though decision 15 says each prints at `read`, because `man` and `which` are shell words and `--help` is the word itself: H1.
2. Built, and every line of a caller with no name fails on a root storage that keeps grants it cannot answer through `rungs_at`, where today such lines run: M1.
3. Built, and a public tree served read-only to callers with no name loses `ls`, `cat` and `grep` in its shell, which the ruling's rung of `contribute` implies and the part states as a cost: L5, reported against the ruling.

## Findings, most severe first

**H1. Decision 15 leaves its mechanism to the build and contradicts itself for `man`, `which` and `--help`.** ([Decision 15](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one)) Three things are undecided or inconsistent. First, the machine runs a library program itself with no request to the host (READ `src/vfs/shell/host.py:20-24`; the tables are fixed when the machine is made, `:587-597`), so "the host asks one `rungs_at` ... before the machine's first shell word runs" is either a new request of the crate, outside the Scope, or a question asked when the machine is made, which a line of `echo hi` then pays and which choice 9's other side implies the side taken does not; the part's own "Not checked" says this was not drafted. Second, `man`, `which`, `ls`, `cat`, `env`, `xargs` and `timeout` are themselves shell words (EXECUTED, probe C), so under `read` at `/` the decision refuses `man` and `which` with 126 while saying `man NAME` prints at `read`, decision 16's `which` row cannot be printed, and `grep --help` is the word `grep`, refused at `read` by the same decision while it says `NAME --help` prints there. Third, what `type`, `command -v`, `which` and `help` print for a word the caller does not hold is left open ("Not checked"), and the routes by which a running word starts another (`xargs`, `env`, `timeout`, and `find -exec` through the host's `find`) are not said to be held by the same answer. Consequence if built: the builder chooses between a crate change and a change of the tables given to the machine, and the choice decides the statuses, the counts the test pins and what a manual answers; either choice breaks one sentence of the decision. What closes it: the decision states the mechanism (for instance, the host asks the one question before the machine is made, for a caller with no name only, and hands the machine the words held below `contribute` as words it does not run, with 127 below `list` and 126 at `list` or `read`), states what `--help`, `help`, `man`, `which`, `type` and `command -v` answer for such a word and for themselves, states that every start of a word inside a running word is held by the same answer, and moves the Scope and the crate test to match. The text can answer this; no ruling is needed.

**M1. What a line of a caller with no name answers when the one question fails is undecided.** ([Decision 15](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one), [decision 8](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#who-is-shown-a-shipped-entry-and-who-may-run-it)) `ask_rungs` answers `vfs.unsupported` for a root storage that keeps grants and cannot answer `rungs_at`, `backend_unavailable` for a transport failure, and `unavailable` for an incomplete answer (READ `src/vfs/views.py:138-157`). Decision 8 covers a root that keeps no grants and is silent on these. Today a caller with no name runs every word on such a root; after the part, the build must choose among refusing the line, answering 126 for every shell word, or running the words. What closes it: one sentence in decision 15 naming the answer, and a case in `test_a_caller_with_no_name_holds_a_word_by_the_posture`. The text can answer this.

**M2. The part's account of the tree is that of `c279eb26`, and the built tree contradicts it.** ([Builds on](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#builds-on), [What the code does today](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#what-the-code-does-today), [Not checked](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#not-checked)) Parts 2, 4, 8 and 9 are called "drafted and not built" and are built in this lane. The default `PATH` is `/bin` (READ `src/vfs/shell/host.py:164`), not `/usr/bin:/bin`. `ls /bin` answers status 0 (EXECUTED, probe C), not 2, and `exec` of an absent `/bin/grep` is answered by the catalogue, not `vfs.unsupported`. Decision 11 and the cost table speak of "the one rights question part 4 asks for that page"; `_list_head` asks up to two (READ `src/vfs/catalogue.py:1017-1060`). "Not checked" says `session.exec` passes no guard; the built handle passes its guard (READ `src/vfs/session.py:752-761`, `src/vfs/base.py:3575-3597`), so decision 14's last clause rests on built code. `capabilities()` already holds `exec` wherever a mount serves `read` (READ `src/vfs/base.py:1559-1560`; EXECUTED, probe C), so `test_capabilities_hold_exec_with_no_tool_added` passes before the code unless its file system serves no `read`. What closes it: each sentence restated as this lane has it, and the capabilities test set on a file system whose mounts serve no `read`, or dropped with the reason. The text can answer this.

**L1. The cost of `which` for a caller with no name.** ([Cost](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#cost)) A caller with no name looks up a candidate by one `stat` each (READ `src/vfs/shell/host_components.py:341-360`), and a `stat` of `/bin/grep` asks it one `rungs_at`. Fix text for the row: "one `stat` step; for a named caller answered by the catalogue with no statement, for a caller with no name one rights question".

**L2. The session test cannot cut `wc`'s output.** ([Tests](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#tests)) Fix text: "`exec` of `/bin/cat` of a file of more than 32,768 characters answers a cut reply and a `saved` entry in the session's folder".

**L3. `exec` of a shipped word with `--help`.** ([Decision 14](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one)) A host's tool asks `read` for `--help` with no `arguments` (READ `src/vfs/catalogue.py:725-726`). Fix text: "`exec` of a shipped word with the one word `--help` and no `arguments` asks `read` of a caller with no name, as a host's tool does, and answers the manual".

**L4. Two gaps of wording in decisions 9 and 14.** ([Decision 9](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#who-is-shown-a-shipped-entry-and-who-may-run-it), [decision 14](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#running-one)) A grant at a path beneath a shipped entry is not named. Fix text for decision 9: "A grant or a revoke at a path beneath a shipped entry's path is refused the same way." "Not checked" says one machine for one command with unparsed words was not drafted, while part 8's machine takes a name and positional words (READ `src/vfs/shell/host.py:553-597`, `name=` and `args=`). Fix text for decision 14: "The machine is started on the text `\"$@\"` with the word and the words of `args` as its positional words, so no word is parsed, expanded or split."

**L5. The ruled rung takes the read verbs of the shell from every tree public to read.** ([Decision 8](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md#who-is-shown-a-shipped-entry-and-who-may-run-it)) Under a posture of `read` at `/`, a caller with no name keeps the verbs `read`, `ls` and `grep` and loses the shell words `cat`, `ls`, `grep`, `head`, `man` and `which` (EXECUTED, probe C names them as shell words; INFERRED from decision 15), though none of them can do more than the verbs the posture already gives; the part states the cost. This is reported against the ruling of 2026-12-17 and is built as ruled; choice 1's second side is the one that avoids it. It needs a ruling to change and holds nothing here.

## Checked and found clean

- The 49 entries and the tables they come from (EXECUTED, probe C).
- `*` is not a grantable principal, so a posture cannot reach a shipped path through `grant` and bypass decision 9 (EXECUTED, probe B).
- A posture at `/bin` and at `/bin/grep` is stored today (EXECUTED, probe A), so decision 9's "a posture is taken" is today's behaviour.
- Decision 16's column "Before this part" is what the built tree prints (EXECUTED, probe A), and `which`, `type -a` and `type -P` already look up `PATH` (READ the crate), so a shipped row at `/bin/<word>` may need no crate change for a named caller.
- A shipped name's absence from one caller's listing leaks nothing of a host's tools: the name is the same on every file system (INFERRED, decision 11).
- No statement grows with a batch; the one question of a machine is bounded by the shipped count (READ `ask_rungs`, `dedup_seams`).
- Nothing is added to a write, an index pass, a rebuild or a lock, and no read waits on a writer.
- Decisions 18 to 21 bind spec 6 and are not built here; they do not contradict 4 to 17.

## Disposition

Answered by the author on 2026-12-17, in the part's section "Answers to the review of 2026-12-17"; the answers are not reviewed again.

- H1: answered in the text. Decision 15 states the mechanism (one `rungs_at` before the machine is made, the machine handed only the words held at `contribute`, the host's `Start` answering `not_found` for an unheld host word, no crate change) and what every route answers for an unheld word, as a host's tool at the same rung, shown by a third probe; `man`, `which` and `--help` print a manual in a line only where the machine holds the word, and at `read` the manual is reached by `read` and by `exec` with `--help`. Decision 16, the Scope and the tests follow.
- M1: answered in the text. A failed question refuses the line with the errors `ask_rungs` answered; new test; choice 10 holds the other side.
- M2: answered in the text. "Builds on", "What the code does today", decisions 11, 14 and 17, the cost table and "Not checked" restated as the built tree has them; the capabilities test is dropped, since decision 17 already holds there.
- L1: the cost row and decision 16 say one rights question for a caller with no name.
- L2: the session test runs `/bin/cat` of a file of more than 32,768 characters.
- L3: decision 14 says `exec` with `--help` alone asks `read` of a caller with no name and answers the manual.
- L4: decision 9 refuses a grant and a revoke beneath a shipped path; decision 14 starts the machine on `"$@"`.
- L5: the ruling stands and is built as ruled; choice 1 records the finding.

## Verdict

Not yet: H1, then M1 and M2. On `018683f8`, SHA-256 beginning `38d35bc2f012`.
