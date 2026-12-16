# Spec review: A program runs inside vfs as its caller, within the line's budgets: the work in fourteen parts (part 1, the plan)

Reviewed: [the plan](../plan.md), as committed in `40895603` on `claude/dreamy-clarke-8bngqn` (over spec 5's `e47f0f02`), SHA-256 beginning `681b21670245`. Read with it: the shared brief of the work; [the review template](../../templates/review.md) and the `spec_review` skill, adapted to a plan; `AGENTS.md`; [spec 5's plan](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) and its parts 8, 9 and 19 at the decisions cited; [the ten specs](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), sections 6, "The ten" notes and "Choices that need the owner's ruling"; wasiverse at `/home/user/wasi-python`, `wasiverse-build` at `b79f2eb`: specifications 222 to 226 (decisions and status lines), `crates/wasiverse-manifest/artifacts.toml`, `python/wasiverse/_types.py`, `_runner.py`, `_mounts.py`, `tests_wasiverse/public_api.txt`, `docs/wasiverse/security.md` and `guests.md`. Not read: any summary of the plan, any account of how it was written, any expected verdict. Probes run: the plan's own probe, re-run (output identical to the saved one but for wall-clock readings); [review_what_the_tree_answers_at_a_wasiverse_words_path_today](../probes/part-1/review_what_the_tree_answers_at_a_wasiverse_words_path_today.py) on vfs; [review_whether_a_runs_deadline_bounds_a_slow_provider_call](../probes/part-1/review_whether_a_runs_deadline_bounds_a_slow_provider_call.py) on the built wasiverse wheel; [review_whether_both_wasmtimes_run_in_one_process](../probes/part-1/review_whether_both_wasmtimes_run_in_one_process.py), vfs's environment with the built wasiverse package put on the path through a scratch symbolic link (nothing installed). Each has its output beside it. Not reached: the JavaScript program (never built here); Perl, jq and the utilities were not run; the earlier wasi-python specs were read only where the plan cites them as written-from.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

A plan's decisions are its cut, its order, its ownership table, its seams and its choices; each is checked here.

1. The cut into thirteen parts: holds; it is the approved table, and every file name matches the brief (READ).
2. Terms: hold; "a program", "a wasiverse word" (31: 9 names, 22 aliases, READ `artifacts.toml:7-192`), "the door" (`has_host_door` at `artifacts.toml:13`, `:61`, `:90`, READ) are each checked.
3. The one idea, every effect a verb as the caller: holds as a principle; its surface is not owned in full (M2).
4. Rulings in force: each brief ruling is carried by a named part (READ); see "Checked and found clean".
5. The order inside the work: does not hold in two places: part 5 owns a change that cannot exist before part 6 (H2), and part 8's table of homes comes after the part that lists and runs every name (H1). Part 12 is ordered before a conversion it reads from part 6 (L4).
6. The order on spec 5: holds. Parts 2 to 12 and 17 are built on the branch (EXECUTED, `git log`); part 19 is drafted and not built, and parts 6 and 7 wait on it, as stated.
7. The order on spec 3 and wasiverse: holds as stated.
8. Ownership by module: does not hold as worded: "no two parts write one module" is contradicted by its own table (L3), and the test store is owned by nobody (H4).
9. Seams: 3/4, 6/7, 6/9/11, 10 and 12 against spec 5 part 8, and 13/14 hold; 5/6 (H2), 7/8 (H1) and the time budget of 5 (H3) do not.
10. Cost: the rules are right; the multiplication is not done (M1), and "a run lasts up to its deadline" is false as executed (H3).
11. Choices 1 to 9: each names its other side and takes the cheaper-to-reverse or additive side; see "Checked and found clean".

## Acceptance criteria, countable as written

none: a plan carries no acceptance criteria of its own. Its rule that each part pins file calls, verb calls, rows, loads and compiles by count, never by clock (the "Tests count, never time" line), is the one criterion it lays on the parts, and it is countable as written.

## The tests and the scope

- Scope: thirteen parts, each meant to build as one pull request on the work branch. Parts 5 and 6 as owned are not each buildable green (H2); parts 7 and 8 as ordered leave a commit that lists a name with two homes (H1). Every part whose test runs a program needs the program's files on the test machine and is under the 100% coverage gate of `scripts/ci.sh`, and no part owns that (H4).
- Depends on: spec 5 parts 2 to 12 and 17, built on this branch, not on `dev` (EXECUTED, `git log --oneline`); spec 5 part 19, drafted and not built; spec 5 part 15, drafted and not built, waited on by part 7's `search` alone; spec 3's second half, not built, waited on by part 14; wasiverse 222 to 226, reviewed and not built (READ, each status line); a wasiverse release on the package index, which does not exist.

## Scale and the production posture

- A run is one `exec` verb call plus one verb call, one policy step and one call-log row for each file call (choice 4). The start of `python3` is 9 provider calls and `import pandas` with `local_imports` 51 (READ, 223 decision 11). The plan names the verb-call multiplier and declines to multiply because no public figure gives the share of runs (M1).
- Runs alive at once: bounded by "a stated count" that part 5 decides; the product of that count and the 1 GiB default memory (READ, `public_api.txt:78`) is not stated, and the memory of a pandas instance is not measured (M1).
- Time: a run's deadline does not bound a slow file call (EXECUTED: deadline 1 s, provider read 3 s, run ended at 3.37 s, "trapped deadline", the provider call finished; with an outer `asyncio.wait_for` the run ended at 1.50 s and the provider call was cancelled mid-flight) (H3).
- Locks: none held across a run, and each file call commits on its own (READ, plan; EXECUTED by the plan's probe: writes reach the provider during the run). Holds, once H3's outer deadline names what a cancelled verb leaves.
- Listings and large reads: a path provider's `list` and `read` return the whole directory and the whole body (READ, `_types.py:121-136`); the plan's cost line "a listing is one paged listing" holds only for the handle shape (L7).
- Manuals: at most 221,184 bytes in the process (READ, 224 decisions 5 and 9). Holds.
- No designed scale cap is set; no index pass, rebuild or listing statement is added. Holds.

## Constitution and AGENTS.md checks

- Primitives: no sixth first-class thing. A wasiverse word is a shipped entry of `/bin` (spec 5 part 19's kind, a second kind of it), and a program's files are entries read by verbs (INFERRED).
- Articles touched: governed access (every effect a verb as the caller) holds as a principle; its closure is M2.
- Posture: no numpy in vfs (numpy and pandas live in wasiverse's guest image, not in vfs's dependencies; INFERRED, `pyproject.toml:35-43` READ); counts, never clocks (holds); reads never wait on a writer (holds); unbounded run time through file calls (H3); the test store against the one-minute suite and the 100% coverage gate (H4).

## Premortem

1. The thirteen parts were written and built, and `scripts/ci.sh` went red or slow on every part that runs a program: the Python program's files are about 308 MB (`artifacts.toml:24`, `:31`, `:38`, READ), no part fetched or cached them for the suite, and deselecting the tests broke the 100% coverage gate. This is H4.
2. Parts 6 and 7 landed on the work branch with `sed`, `ln`, `yes` and `less` listed and run from wasiverse while the shell still answered `sed` at `/bin/sed`, because part 8's table came after them; review of part 7 found two entries for one name. This is H1.
3. A program blocked inside a file call (a write waiting on a lock, a slow read of a large body) outlived the line's deadline, because part 5 handed `deadline_s` to wasiverse and trusted it; the fix chosen under pressure was an outer timeout that cancels a vfs verb mid-write. This is H3.

## Findings, most severe first

1. **H1. A name's home is decided after the parts that run it and list it** ("The order", "What each part owns", "Where two parts meet", part 7 and part 8): part 6 runs every wasiverse word and part 7 lists "what part 8 leaves in", but part 8 follows part 7 and only "may" share its pull request; `sed` is both a shell word (EXECUTED, the review probe: of the 31 words only `sed` is in `library_programs()`) that spec 5 part 19 decision 4 lists at `/bin/sed` and a wasiverse word parts 6 and 7 would serve there, and the name check of `add_tool` for the 31 names is placed in part 7 though part 6 already serves them. Consequence if built: a commit of the work branch with two entries for `/bin/sed`, `exec` of a name whose home no part chose, and `ln`, `yes` and `less` listed by part 7 and then removed by part 8. Fix text: "Part 8 follows part 6 and comes before part 7: it makes the table of the 31 names and their homes, which parts 6 and 7 read. Until part 8, part 6 serves the wasiverse kind only for a name that is no shell word, so `/bin/sed` stays the shell's; part 8 moves `sed` to wasiverse and removes the library's `sed` in the commit that lists wasiverse's, by spec 5 part 19 decision 21. Part 6 adds the 31 names to the name check of `add_tool` for every name it serves. Parts 6, 7 and 8 reach `dev` together."
2. **H2. Part 5 owns a change to a path that exists only after part 6** (ownership table, part 5 row): the plan gives part 5 the change that makes `exec_takes_input` answer true for a wasiverse word, citing `src/vfs/base.py:3610-3621`; those lines call `answer_bin_takes_stdin` in `src/vfs/catalogue.py:667-700`, which answers from `catalogue.entries` and returns false for any name not there (READ; EXECUTED, the review probe: `exec_takes_input('/bin/jq')` is `False` today, `'/work/x.py'` is `True`). The wasiverse kind of entry is made by part 6, which follows part 5. Consequence if built: part 5 cannot be built green, or it writes part 6's kind into `catalogue.py` early. Fix text: "Part 6 owns whether connected input is gathered for a wasiverse word: `answer_bin_takes_stdin` answers true for every word of the wasiverse kind. Part 5 owns the bound alone, `DEFAULT_STDIN_BYTES` (16 MiB, `src/vfs/shell/host_components.py:50`), and the bound on `stdin=` handed to `exec` directly."
3. **H3. A run's deadline does not bound its file calls, and the plan says it does** ("Cost": "A run lasts up to its deadline, 30 s by default"; part 5's row): wasiverse awaits an async provider call with no timeout (READ, `_runner.py:715`, `_mounts.py:500-530`); EXECUTED by the review probe, a run with `deadline_s=1` and a provider read of 3 s ended at 3.37 s with "trapped deadline", the read completed; with an outer `asyncio.wait_for` of 1.5 s the run ended at 1.50 s and the provider coroutine was cancelled mid-flight. Consequence if built: a program blocked in a file call outlives the line's deadline by as long as the verb takes, or, if part 5 adds an outer timeout without a rule, a vfs verb is cancelled inside its transaction. Fix text: "wasiverse's `deadline_s` bounds the guest's own work and not a file call in flight (EXECUTED, the review's deadline probe). Part 5 owns the run's deadline as vfs's: one outer deadline around the call of `run_async`, at the line's deadline or the sooner of the two inside a line, and it decides whether a file call in flight at the deadline is let finish, shielded, before the run is answered with the deadline's status, or cancelled; each verb a provider calls is cancel-safe or shielded, and part 5 names which and pins it with a test that counts the rows a cancelled run leaves."
4. **H4. The test store is owned by no part** (ownership table, part 2 row; "Not in wasiverse at all"): every part from 3 on runs a program in its tests; the Python program's files are 118,592,564 + 111,234,551 + 78,545,909 bytes (READ, `artifacts.toml:24`, `:31`, `:38`); `scripts/ci.sh` holds 100% coverage and the suite's budget is one minute (READ, `AGENTS.md`, Tooling). No part decides how the suite and CI obtain the store, where it is cached, what a run of the suite without it does, or whether the 100% gate counts `src/vfs/programs/` when it is absent. Consequence if built: each part invents its own fixture or skip, or the gate goes red on the first part that runs a program. Fix text: "Part 2 owns the test store: the `conftest.py` hook and marker that deselect a test whose program's files are absent (no test is skipped by hand), the CI step that fills and caches the store for the Tests job, the one smallest program (`utils`, then `jq`) that the unit tier runs so that coverage of `src/vfs/programs/` does not need the Python set, and the statement of what `scripts/ci.sh` requires of the machine it runs on."
5. **M1. The verb-call multiplier is named and not multiplied** ("Cost at the reference deployment"): the plan declines to multiply because no public figure gives the share of verb calls that are runs, and it leaves the count of runs alive times the 1 GiB memory default to part 5 unstated. `AGENTS.md` asks for a named assumption where no measurement exists. Closes with: an assumed share marked *assumption* (for example, one verb call in a hundred is a run, 1,500 runs a day, about 0.2 a second at peak) multiplied by the 9 to 51 file calls of a start (223 decision 11) into added verb calls, policy steps and call-log rows a day; and the product of the run count part 5 is to take (four places of `lines` a core, `src/vfs/shell/budgets.py:28`) and the memory budget, on a stated core count.
6. **M2. The closure of a run's surface is owned by no part** ("The one idea", part 6 row): the plan says a program has no file system of its own and no rights of its own, but no part is given the invariants that make it so: a run is handed no `Grant` of a host directory, no `host=`, no `gate=` but the one part 13 decides, none of the host process's environment, and nothing at all for the system actor, which a line and a stored script refuse (READ, `src/vfs/shell/host.py:454-455`, `src/vfs/base.py:3861`; EXECUTED, the review probe shows `/bin/jq` answers `not_found` today for the system actor as for a named caller, so nothing yet decides it). Spec 5 part 19 decision 8 says every caller may run a shipped entry, and the system actor passes every grant. Closes with: a line in part 6's row naming these invariants and the answer for the system actor (refused as `line_refusal` refuses it, or run with its rights stated), and a test in part 6 that counts the keywords of the one `run_async` call.
7. **L1. The probe ran eight runs, not nine, and its cold reading is not in its output** ("What wasiverse holds today", first EXECUTED bullet): the saved output shows eight runs and no 7.8 s reading (EXECUTED, re-run). Fix text: "`stats()["loaded"]` stayed 1 across eight runs, and `compiled` stayed 0, since a compiled form was already in the store's cache. The second and later runs of `print(n)` took about 0.06 s of wall time and the first 0.23 s from a warm disk. These clock readings are research and bind no test."
8. **L2. Two lines of "Not checked" are no longer true** ("Not checked"): vfs imports now and was probed; two wasmtimes ran in one process. Fix text: replace the second bullet with "vfs was probed by the review on this branch (its probes under `probes/part-1/review_*`); the plan's own vfs facts are READ." and the seventh with "Two copies of wasmtime 51, vfs's and wasiverse's, ran in one process: a vfs line, a wasiverse run trapped out of fuel, a vfs line again, and `pd.read_csv` over a provider whose read is one vfs `read` as a named caller, all as expected (EXECUTED, the review's probe `review_whether_both_wasmtimes_run_in_one_process`)."
9. **L3. "No two parts write one module" contradicts the ownership table** ("What each part owns", first paragraph): parts 9, 11 and 13 change `words.py`, and part 4 adds to `provider.py`. Fix text: "The package `src/vfs/programs/` is new. Each module is made by one part; a later part adds to it only where the table says so (parts 4, 9, 11 and 13), and never changes what the making part decided."
10. **L4. Part 12 reads part 6's conversion and is ordered before it** ("The order"): part 6 owns "how a `Completed` becomes a `Run`" and the environment a run is handed; a stored module ends in a `Completed` too and is given `PWD` (READ, 222 decision 12). Fix text: "Part 12 follows 3, 4, 5 and 6: it reads part 6's conversion of a `Completed` to a `Run` and its rule for the environment and the directory, and it runs no catalogue program."
11. **L5. The hop budget's default is cited at the shell's constant, not the kernel's** ("What the tree holds today", stored-file arm bullet): the arm compares with `self._hop_budget_default`, whose default is the kernel's `hop_budget: int = 16` (READ, `src/vfs/base.py:575`, `:3868`). Fix text: "refuses a depth of `exec` at `hop_budget` (`:3868`; 16 by default, `src/vfs/base.py:575`)".
12. **L6. Spec 8's neighbouring choice is not named** ("Where two parts meet", part 7 and part 8): the ten specs give spec 8 the choice "which of the sixteen programs with no spec ship in 0.1.0, `awk` first, and whether each is a builtin or comes from wasiverse" (READ, `work.md:209`). Fix text: "Part 8's table answers, for every name wasiverse ships, the ten specs' choice for spec 8 of whether a program is a builtin or comes from wasiverse; spec 8 decides only the names wasiverse does not ship, such as `man`."
13. **L7. A listing is one paged listing only in the handle shape** ("Cost", the read line): a path provider's `list` returns a whole directory and its `read` a whole body (READ, `_types.py:121-136`). Fix text: "A path provider's `list` returns a whole directory and its `read` a whole body; a handle provider pages a directory and reads in ranges (`_types.py:139-170`). Part 3 chooses the protocol so that a listing costs one paged `ls` a page and a read costs what the program reads, or states the memory of a whole body at the 10,000,000-file deployment's largest file and directory."
14. **L8. Part 7's `search` rests on spec 5 part 15, not built** ("On spec 5"): Fix text: "Part 7's criterion for `search` is pinned by part 15's test where part 15 lands second; where part 7 lands second, part 7 pins it."
15. **L9. The store is read once, and a word whose files go after that read has no stated answer** ("Cost", the installed line): 224 decision 2 reads presence afresh on each call (READ), and the plan reads it once when a file system is made. Fix text: "A word read as installed whose files are gone at its run answers `vfs.unavailable` with the store's path in its detail; part 2 decides the status and pins it."
16. **L10. The outcome block shows two commands with no output** ("The outcome wanted"): `ls /bin | grep -c .` and `./summarise.mjs data.json` print nothing in the block. Fix text: print the count `ls /bin | grep -c .` answers once parts 6 to 8 land (49 shell entries plus the installed wasiverse words part 8 leaves in), and one line of `summarise.mjs`'s output.

## Checked and found clean

- Tree claims, READ at the cited lines: `_exec_core` and its three arms (`src/vfs/base.py:3702-3843`); `answer_bin_exec`'s `not_found` for an unknown name (`src/vfs/catalogue.py:703`, `:728`); the stored-file arm's order (`base.py:3845-3886`); `exec_streams` logged as `exec` (`src/vfs/call_log.py:732`) and in `LINE_METHODS` (`src/vfs/ops.py:326`); `ExecRunner` gathering input only where `exec_takes_input` answers true and `DEFAULT_STDIN_BYTES` 16 MiB (`src/vfs/shell/host_components.py:50`, `:443-470`); `ShellBudgets`' sixteen fields and their defaults (`budgets.py:62-81`, `machine/mod.rs:70-81`, `shell_binding.rs:35-39`, `budgets.py:28`, `:33`); `ActiveLineBudget` and `_LINE_CEILINGS`; `write`'s `if_vid`, `if_vids`, `if_absent` (`base.py:2076-2089`); `media.WASM` and its magic (`media.py:64`, `:105`, `:114`); `_check_bit_and_size`, the NUL check and `_check_shebang` (`scripts.py:122-130`, `:182-187`, `:209`); no `wasiverse` in `pyproject.toml:35-43`; wasmtime 51.0.1 in vfs (`crates/vfs-core/Cargo.toml:24`) and 51.0 in wasiverse (`Cargo.toml:26`). The library has 38 names in the crate and 36 the machine runs itself (EXECUTED); the plan's "38" is the crate's count and is correct as cited.
- The hint table answers only on a lookup miss (READ, `host_components.py:393-394`), so a line can type a word once part 6 answers `stat` of its path, as the plan's part 6/7 seam claims; `REFUSED_PROGRAMS` holds `curl` and `wget` alone (READ, `unavailable.py:63`). Of the 31 words, 19 have a hint today (EXECUTED).
- wasiverse claims: each quoted decision of 222 (1, 3, 5, 6, 7, 14), 223 (1, 2, 3, 5, 7, 9, 11, 13), 224 (1, 2, 3, 4, 5, 8, 9, 12), 225 (1, 3, 4, 5, 6, 8) and 226 (1, 2, 3, 4, 5, 7, 8, 9, 11) says what the plan says (READ). The defaults 60 s, 1 GiB, 16 MiB, 10,000 file calls and 1,000 door calls match `public_api.txt:74-85` (READ). The plan's probe re-ran with identical output but for wall-clock readings (EXECUTED): paths relative to the mount, one read for `pd.read_csv`, errno 29 for a bare `FileNotFoundError`, two writes for `open(path, "w")` (0 bytes, then the body), none taken back on exit 3 or a fuel trap, contrary to `docs/wasiverse/security.md:20`. `guests.md:28` does say `js` refuses `node:child_process`, `node:net` and `fetch` (READ).
- The rulings: ruling 73 in part 2; 2026-12-15 decisions 1, 2, 3 in parts 6/7, 7 and 8; standard input whole bytes in part 5 (bound) and part 6 (hand-over); sibling imports in parts 9 and 11, with Perl and jq needing only part 6's environment rule (226 decision 11). Spec 5 part 19 decisions 18 to 21 are restated faithfully (READ, part 19 lines 98-103); the split of running (part 6) from listing (part 7) departs from decision 18's "the part that runs it" and is named, under choice 8, with both reaching `dev` together.
- Choices: 1 (part 12 in 0.1.0, moved to 0.2 if 225 is unreleased) is reversible; 2 (an exact pin of a release, nothing to `dev` before it installs) is the conservative side, and the other sides are named and their refusals correct (a direct-URL dependency in a published wheel's metadata is refused by the package index); 3 names the largest risk honestly; 4, 5, 6 and 9 take the side that judges finer or keeps less and name the cheaper one; 7 and 8 are reversible.
- Security, beyond M2: a program sees no host file but through a mount or grant, links only WASI preview1 and the optional door, and has sockets and `proc_raise` refused (READ, `security.md:9-10`, `:16`); a cancel drains the slice in flight and closes the machine (READ, `_runner.py:766-798`). A program reaching a file other than through the provider needs a `Grant`, which M2 asks part 6 to forbid by name.
- Form: one line per paragraph; no person named; no open question; no placeholder word (EXECUTED, a search of the plan). The links to parts 2 to 14 do not resolve yet, since the parts are unwritten; they resolve when each is written under its fixed name, as spec 5's plan's did.

## Disposition

H1: 

H2: 

H3: 

H4: 

M1: 

M2: 

L1: 

L2: 

L3: 

L4: 

L5: 

L6: 

L7: 

L8: 

L9: 

L10: 

## Verdict

Not yet: H1 (part 8's table of homes follows the parts that run and list every name, and `/bin/sed` gets two homes), H2 (part 5 owns a stdin change in `catalogue.py` that exists only after part 6), H3 (wasiverse's deadline does not bound a file call in flight, and no part owns vfs's own deadline or what a cancelled verb leaves), H4 (no part owns the test store under the 100% coverage gate); and M1, M2. On `40895603`, plan SHA-256 beginning `681b21670245`.
