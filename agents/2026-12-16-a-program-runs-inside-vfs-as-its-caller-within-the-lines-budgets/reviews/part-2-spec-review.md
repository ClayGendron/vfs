# Spec review: vfs depends on wasiverse, and a program's files are found in a local store

Reviewed on 2026-12-22, round 1: [the spec](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) at `9b34c84e`, by a fresh reader that did not write it. It replaces the review of the text of 2026-12-16, which git holds and which was not read. Read with the spec: [the plan](../plan.md); the probes under [probes/release-0.1.0/](../probes/release-0.1.0/) that the spec names; `AGENTS.md`; [the constitution](../../../context/standards/constitution.md); [the reviews' README](../../../context/reviews/README.md); [the spec template](../../templates/spec.md); wasiverse 0.1.0 at tag `wasiverse-v0.1.0`. Not given: any summary of the spec, any account of how it was written, any expected verdict. Box: 45 minutes, kept, about 20 used.

Probes run, all from a scratch folder and none kept: the catalogue, its words and its answers for an empty store, a missing one and a forked child; the text of `NotDownloaded` for a changed file and for an absent one; a run on a copied compiled cache; `wasiverse download` over a full store with an empty cache, a copied cache and the original cache; the sizes in the built wheel's own manifest; a `pytest.UsageError` raised in collection with no worker and with two; a raising catalogue read at each of the two places in spec 5's start; a line that recurses without end, through `cli` and through `ShellMachine`. The wheel list was read from the package index.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Is anything stated about wasiverse 0.1.0 false?** Four statements. `NotDownloaded` names no file when the file is absent, which is the case the part is named for (M1, EXECUTED). `wasiverse download --all` fetches about 443 MB on Linux x86-64 and not 347 MB, because each program's compiled form is fetched too (M2, EXECUTED). "Later runs ask nothing" is false unless the compiled cache is there and not a copy (M2, EXECUTED). Whether a cache made in an image is accepted is listed as not checked, and wasiverse's own page answers it: by default it is not (H2, READ and EXECUTED). What held: 9 programs and 31 words; `catalog()` at 7.6 ms on its first call; an import that loads no native module and starts no thread; the variables; the exception's name; the wheels; the program files at 372,613,499 and 347,335,399 bytes (EXECUTED).
2. **Does reading at the start fit spec 5's start?** The moment fits, and the text does not say where in it. The start is two methods, and it can run more than once: again after `add_tool`, and again after a failure (READ, `src/vfs/base.py:6568-6639`). The two places differ a great deal when the read raises, and it does raise in a process forked after wasiverse's engine started (H1, EXECUTED).
3. **Is the test store buildable, and can tests be dropped in silence?** The deselection and the controller's check are buildable (EXECUTED for a `UsageError` in the controller's `pytest_configure`, which printed its words). The usage error of decision 16 is not: raised in a worker, its words are lost (M3, EXECUTED). Tests can still be dropped in silence in two ways: the variable can leave the workflow with nothing turning red, and the Postgres workflow neither fills a store nor sets it (M4, READ).
4. **Is the new kind placed and named as its neighbours are?** Yes. `program_unavailable = "vfs.unavailable.program"` follows `backend_unavailable` and `integrity`; the retry class and the exception class follow `integrity` with no other change, and `exec` answers 126 for "every other kind" (READ, `src/vfs/result_errors.py`, `src/vfs/exceptions.py:72-103`, `src/vfs/base.py:3897`). One of the four fields of its contract is not given (L1).
5. **What is left for the build to invent?** What a raising catalogue read does, and where the read stands (H1). What a host in a container does about the compiled cache (H2). What CI caches (M2). How the shell is made to fault (M5). The rung of the new package, the field `path_means`, and how a test sees that no engine started (L1 to L3).

## Decisions, one line each

1. Decision 1: holds; the departure from floors is named.
2. Decision 2: holds.
3. Decision 3: holds; the index has `cp311-abi3` wheels for all five platforms vfs publishes, and both Linux ones are `manylinux_2_28` (EXECUTED).
4. Decision 4: the design holds. wasmtime 51.0.1 installs its handlers only under `if tunables.signals_based_traps` (READ, `wasmtime-51.0.1/src/engine.rs:130`). One of its EXECUTED claims has no evidence (M5).
5. Decision 5: holds; the setting is read only inside that same branch (READ).
6. Decision 6: holds; it is testable by reading the source.
7. Decision 7: does not hold with the outcome wanted for a host that builds a container image (H2).
8. Decision 8: holds (EXECUTED: 31 names, `sed` among them).
9. Decision 9: holds, but says nothing of a call that raises (H1).
10. Decision 10: the reason holds (EXECUTED); the place and the failure are undecided (H1).
11. Decision 11: holds; the attribute that keeps the answer is not named (H1).
12. Decision 12: holds, with L1.
13. Decision 13: does not hold for an absent file (M1).
14. Decision 14: holds; a run checks each file it loads (EXECUTED: one changed byte of `jq.wasm` was refused).
15. Decision 15: holds; its figure of 6 ms is in no saved output (L5).
16. Decision 16: does not hold under the suite's own `-n auto` (M3).
17. Decision 17: holds; it is the shape of `tests/conftest.py`'s engine legs (READ).
18. Decision 18: holds where the variable is set (M4).
19. Decision 19: does not hold as written (M2).
20. Decision 20: holds.
21. Decision 21: holds; the shell's module is inside the extension and is no file of the wheel (READ, `shell_binding.rs`, `include_bytes!`).
22. Decision 22: the production section lacks the fact a container host needs most (H2).

## Acceptance criteria, countable as written

1. `tests/test_package.py`: three of the four are countable. `test_importing_vfs_starts_no_engine_of_wasiverses` does not say what it observes (L3).
2. `tests/programs/test_store.py`: countable, but `test_files_gone_logs_the_file_and_the_command` cannot pass for an absent file (M1), and no test holds what a raising `catalog()` does (H1).
3. `tests/programs/test_two_engines.py`: countable, except the shell's half of `test_each_engine_catches_its_own_memory_fault_and_the_other_goes_on` (M5).
4. `tests/test_suite_guards.py`: described and not named by node; countable, except that the usage error is lost under workers (M3) and nothing holds the variable in place (M4).
5. `tests/results/test_result_laws.py`: countable; it is the twin of the integrity test at line 181.

## The diagram and the scope

- Diagram: none. The template for a spec under `agents/` asks for none, so this is no finding.
- Scope: one landing. It can be green at its end, once the files of L2 are in it.
- Depends on: spec 5 on `spec-5-side-specs`, named with its state; wasiverse 0.1.0, released. Nothing else.

## Scale and the production posture

- `catalog()` is once a file system, over nine programs. Nothing grows with a batch, a corpus or a call.
- `downloaded_programs()` holds at most nine names.
- No statement, lock or transaction is added.
- The first run of a program on a machine whose compiled cache is refused is a compile in memory. That cost is missing from the cost table (H2).

## Constitution and AGENTS.md checks

- Article 1: no primitive is added. A program's entry of `/bin` is part 6's.
- Article 2: the refusal is classified, and no host path reaches the caller. Holds, once H1 closes the way a `RuntimeError` can leave a verb.
- Articles 3 to 5: not touched, or held.
- AGENTS.md: no numpy, no scale cap, imports at the top, counts and never clocks. `uv.lock` and the pin move together.

## Premortem

1. A host fills the store in its container build, as the page says. In production the first `python3` of every new container compiles Python for the better part of a minute, or meets its deadline. This is H2.
2. A server uses wasiverse itself before it forks. In each worker `/bin` is empty, or `ls /` raises. This is H1.
3. The workflow loses its variable in an edit, and the program tests stop running with every check green. This is M4.

## Findings, most severe first

1. **H1. What a raising catalogue read does, and where the read stands, are undecided** ([decisions 9 to 11](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#what-is-downloaded)) — `wasiverse.catalog()` raises `RuntimeError` in a child forked after wasiverse's engine started (EXECUTED), as happens when the host used wasiverse itself before its fork. The spec says only that the read is "at the file system's start". Consequence if built, with a raising read at each place (EXECUTED): in `_tools_ready`, `ls("/")`, `exec("/bin/true")` and every `cli` line raise `RuntimeError` out of the verb; in `_store_tools`, the whole start fails, `/bin` is empty, `exec("/bin/true")` answers `vfs.not_found`, and the start fails again every `TOOLS_RETRY_SECONDS`. So one missing program library takes away all 112 shell words. Fix text, for decision 9: "Any exception from `catalog()` answers the empty set and logs one `WARNING` on `vfs.programs` with the exception's words. It never leaves a verb and never fails the start, so the shell's words are served with no program." Fix text, for decision 10: "`_tools_ready` makes the call, past its check that the root keeps tool entries and before it reads `self._catalogue`, so that part 6 can add a program's words before the start takes its snapshot." Fix text, for decision 11: "The answer is kept in `self._downloaded_programs: frozenset[str] | None`, `None` until it is read. A start made again, for a new catalogue or after a failure, does not read again." Tests to add: `test_a_catalogue_that_raises_leaves_the_shells_words_served_and_logs_once`, and in `test_a_file_system_reads_the_catalogue_once_at_its_start` a second start after `add_tool`. Decision 10's sentence on a verb call before the fork should also say what the worker answers: its programs' names were kept from the parent, so each run raises `RuntimeError` and not `NotDownloaded`, and part 6 answers it.
2. **H2. A compiled cache made while an image is built is refused, and the choice this forces is put off to the build** ([Not checked](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#not-checked), [decision 7](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-program-store), [decision 22](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-docs)) — the spec says it is not known, and that the answer "changes decision 7". It is known. "A cache built into an image is usually a copy wherever the image runs", and a copy is not used by default; where the folder cannot be written every start compiles again, and Python took 38 s, 107 s of processor time and 3.4 GB (READ, wasiverse `docs/production.md`, "The Store and the Cache"). A cache copied with its modes kept was refused here: `jq` took 1.84 s with a `[cache]` warning, and 0.01 s once compiled again (EXECUTED). Consequence if built: the outcome wanted, a host that fills one folder as it builds its application, gives a container whose first `python3` outlasts a line's deadline and may outgrow the container's memory. No variable turns the trust on; only `Wasiverse(trust_copied_cache=True)` does (READ, `docs/store.md`), which decision 7 forbids. Closes with: one side taken in decision 7, the bullet removed from "Not checked", and the fact in decision 22. The side that keeps the outcome: "`src/vfs/programs/store.py` holds the process's one `Wasiverse`, made at the first call and never at import. `VFS_TRUST_COPIED_PROGRAMS=1` makes it with `trust_copied_cache=True`; it is off by default, since a compiled program is machine code the process runs. A host sets it for a cache it built into its own image, readable and writable by the user the application runs as alone." With it, decisions 6, 7 and 9 name that object's methods. The side that keeps decision 7: the page tells a container host to give the cache a folder that outlives the container and to run the fill step there as the application's user, and the cost table gains the 38 s and 3.4 GB of a cache that is missing or refused.
3. **M1. The log does not say which file is gone** ([The outcome wanted](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-outcome-wanted), [decision 13](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#a-program-whose-files-have-gone)) — for an absent file wasiverse's message is "jq is not downloaded; run 'wasiverse download jq' first", with no file and no folder. Only a changed file is named (EXECUTED). Closes with: the outcome's bullet says "the host's log says which program and the command that restores it"; decision 13 says "wasiverse's own message, which names the command that restores it, and the file where one is there and does not match its pin", and adds `WASIVERSE_STORE`, or "the platform's folder" where it is unset, so that a host sees a wrong store; the test is renamed `test_files_gone_logs_the_program_the_store_and_the_command`.
4. **M2. The fill step's size and CI's cache rest on the program files alone** ([decision 19](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-test-store), [The outcome wanted](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-outcome-wanted)) — `download` also fetches each program's compiled form into the compiled cache, 95.7 MB more for Linux x86-64 (EXECUTED, summed from the wheel's manifest). With the store full and the compiled cache empty, or full but copied, `wasiverse download jq` still asked the release host; with the original cache it asked nothing (EXECUTED). A restored `actions/cache` is new files, so it is a copy (INFERRED). So "later runs ask nothing" is false whichever folders are cached, and the spec does not say which are. Five legs start at once, so a first run asks five times. Closes with: decision 19 says that the program store alone is cached, keyed by the release; that every leg then runs `wasiverse download --all`, which checks the store and fetches the platform's compiled programs, about 96 MB, on every run; and that a first run fetches about 443 MB on each leg. The figure of 347 MB in the outcome, the problem and decision 19 is corrected or said to be the program files alone, and the third bullet of "Not checked" goes.
5. **M3. The usage error for an unknown program is lost in a worker** ([decision 16](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-test-store)) — the suite runs with `-n auto`, so collection is in the workers. A `pytest.UsageError` from `pytest_collection_modifyitems` printed its words with `-n 0`; with `-n 2` the run ended with exit 3, an `INTERNALERROR` about a crashed item and none of the words (EXECUTED). Decision 18 gives this very reason for its own check. Closes with: "A test whose marker names no program of the nine is never deselected, and fails in its own setup with the name and the nine", and the guard test asks for that failure's text from a child run with two workers.
6. **M4. Two ways remain for program tests to be dropped in silence** ([decision 18](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-test-store), [Tests](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#tests)) — the guard holds that the Tests job and the gate "fill the same store", not that each sets `VFS_TEST_PROGRAMS_REQUIRED`. With the variable gone every program test is deselected, and coverage stays at 100% because decision 20 covers the lines by doubles. And `.github/workflows/test-dialects.yml` runs `-m postgres` with no store (READ), so a later part's test marked both `postgres` and `programs(...)` runs nowhere. Closes with: the guard test reads both files and holds that each runs the fill step and sets the variable to 1 on its pytest step; and one sentence saying that no test carries an engine's marker and `programs` together, held in `tests/test_suite_guards.py`, or that the Postgres workflow fills the store too.
7. **M5. That the shell still catches its own memory fault was not shown, and no line can show it** ([decision 4](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#two-engines-in-one-process), [Tests](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#tests)) — the saved output for the shell's side is "the line stopped at its function_depth budget of 256" (READ, `which_engine_starts_first.txt`), which the machine counts itself, with no fault. A line may not raise that budget (EXECUTED: `vfs.invalid`). Closes with: decision 4 says "each engine still ended its own program at its fuel, and wasiverse caught a program's memory fault; the shell's own trap was not raised", and the test makes the trap where it can be made: `vfs._native.ShellMachine` run on `f() { f; }; f` with `limits={"function_depth": 10**6, "nesting": 10**6, "depth": 10**6, "memory_bytes": 2**31, "module_memory_bytes": 2**31}` ended with status 137 and the budget `stack`, on the engine as built today (EXECUTED). The test's name then says "trap" for "memory fault".
8. **L1. The kind's contract lacks its fourth field** ([decision 12](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#a-program-whose-files-have-gone)) — `KindContract` holds `path_means` as well (READ, `src/vfs/result_errors.py`). Fix text: "Its `path_means` is 'the entry of the program whose files are missing', and its detail is '<word>: the program <program> is not in this application's program store'. `tests/shell/test_refusal_words.py` adds it to `THE_FAMILY`."
9. **L2. The scope omits files the gate makes it touch** ([Scope](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#scope)) — `tests/lint/test_code_shape.py` fails a module with no rung in `LAYERS` (READ, lines 74 and 228-234). Fix text: "`vfs.programs` joins the rung of `vfs.results` and `vfs.skills`: it imports `vfs.result_errors` and `vfs.paths`, and the catalogue and the file system import it. In: `tests/lint/test_code_shape.py`, `tests/shell/test_refusal_words.py`, `documentation/reference/glossary.json`."
10. **L3. The import test does not say what it observes** ([Tests](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#tests)) — Fix text: "It holds, in a fresh interpreter, that `wasiverse._native` is not in `sys.modules` after `import vfs`." The module was absent after `import wasiverse` and present after `catalog()` (EXECUTED).
11. **L4. Decision 5's comment is not written** ([decision 5](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#two-engines-in-one-process)) — Fix text: "The comment says: 'Read only where a handler is taken, which the line above turns off; kept so that a forked child could still run a line.' The module's docstring, which speaks of faults, stands."
12. **L5. Three EXECUTED figures name no probe** ([What is so today](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#what-is-so-today), [decision 15](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#loading-a-program)) — the 7 ms and 0.2 ms of `catalog()`, and the 6 ms gap while JavaScript compiled, are in no saved output of `probes/release-0.1.0/`. The first was seen again here at 7.6 ms. Fix text: save a probe for the two, or mark each "read off a run that was not kept".

## Checked and found clean

- The order of engines and the fork: the saved outputs of both probes match the text, and the refusal's words were seen again here in a forked child.
- `downloaded` for an empty store, for a store folder that does not exist and for a file named as the store: no program, and no exception (EXECUTED).
- `WASIVERSE_STORE` changed inside one process is followed by the next `catalog()` (EXECUTED), so `test_an_empty_store_has_no_program` can be written with a patched variable.
- The controller can tell itself from a worker, and its usage error is printed (EXECUTED).
- Importing wasiverse took 53 ms and loaded no native module (EXECUTED). It is added to every `import vfs`; a note, since the dependency is ruled.
- Note: [the plan](../plan.md) still says "a file system reads wasiverse's catalogue when it is made", under "Two WebAssembly engines in one process". This part decides otherwise and gives the better reason; the plan's sentence should follow it.
- Note: a second WebAssembly engine that the host itself brings can still take the fault handler, after which a run raises `RuntimeError`. That answer belongs to part 6.
- Not reached: the extension was not built with decision 4's line, so its order, cost and fuel figures were read and not run again; macOS and Windows; the restore of a cache by `actions/cache` itself; `python` on a refused cache.

## Disposition

Answered on 2026-12-22, by amending the spec. Every finding is taken. The decisions keep their numbers.

1. H1: taken. Decision 9 answers the empty set and one `WARNING` for a read that raises, decision 10 names the place in `_tools_ready` and what a worker answers after a verb call before the fork, and decision 11 names `self._downloaded_programs`. Added there: the empty set of a raising read is kept as well. Both tests are named.
2. H2: taken, the first side. Decision 7 is rewritten: `shared_wasiverse() -> Wasiverse` in `src/vfs/programs/store.py`, and `VFS_TRUST_COPIED_PROGRAMS=1`, off by default. Decisions 6 and 9 name the object, and every later use of wasiverse goes through it. It is also choice 2. Decision 22 and the cost table hold the container's facts, and the bullet has left "Not checked". A new probe, [what_one_wasiverse_object_reads_and_what_a_second_engine_costs](../probes/release-0.1.0/what_one_wasiverse_object_reads_and_what_a_second_engine_costs.txt), shows the object and the functions share one engine by default, and what a second costs with the trust on.
3. M1: taken. The outcome, decision 13 and the test's name are changed, and the log names the store.
4. M2: taken. The outcome, the problem and decision 19 say 443 MB; the sizes and the compiled programs' bytes are in "What is so today"; the program store alone is cached. The bullet has left "Not checked".
5. M3: taken. Decision 16 and the guard test, from a child run with two workers.
6. M4: taken. Decision 18's guard reads both files. Of the two ways for the Postgres workflow, the first: no test carries an engine's marker and `programs` together, and one that does fails in its setup (decision 16).
7. M5: taken. Decision 4 says what was and was not shown. The trap was made again on the engine as built, with status 137 and the budget `stack`, and the test is renamed.
8. L1: taken, in decision 12.
9. L2: taken, in Scope.
10. L3: taken, in Tests.
11. L4: taken, in decision 5.
12. L5: taken. The same new probe holds the timings of `catalog()` and the gap of the loop while JavaScript compiles. Its figures replace the old ones: 9 ms and 0.07 ms, and 16 ms on a busy machine.

The note on the plan is taken: its sentence on when the catalogue is read is corrected, and its settled items name the one object.

## Round 2

Read on 2026-12-22 at `d1594fb9`, the last round: the whole amended spec, each line of the Disposition against it, and the new probe `what_one_wasiverse_object_reads_and_what_a_second_engine_costs` with its saved output. The tree was judged at that commit, since the build has begun in the same checkout. The labels are those above. Box: 20 minutes, kept.

1. H1: closed. Decisions 9 to 11 name the place, the answer, the log line and the attribute. The place fits: `_tools_ready` holds no `await` before its snapshot of the catalogue, so two callers on one loop cannot read twice (READ, `src/vfs/base.py:6578-6595`). An object with the trust on raises the same `RuntimeError` in a child forked after wasiverse's engine started (EXECUTED), so decision 9 covers it too.
2. H2: closed. The object, its setting and its default are decided, and the page and the cost table hold the container's facts. The saved output shows what the text claims: one engine by default, two with the trust on, and a trusted copy run with no warning (READ). `Snapshot.check()` takes the functions' engine (READ, wasiverse `python/wasiverse/_snapshot.py:91-100`).
3. M1: closed.
4. M2: closed. 95,667,179 bytes is the sum over the nine programs in the wheel's manifest (EXECUTED).
5. M3: closed.
6. M4: closed, with L6 below for the gate's second command.
7. M5: closed.
8. L1: closed.
9. L2: closed.
10. L3: closed.
11. L4: closed.
12. L5: closed.

New findings. Neither holds the verdict.

1. **L6. The gate runs the suite by two commands, and the guard speaks of one** ([decision 18](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-test-store)) — `scripts/ci.sh` has one pytest command for the leg that measures coverage and another for every other leg (READ, lines 77 and 84). A guard that finds the variable once passes with it missing from the other. Fix text, in decision 18: "`scripts/ci.sh` exports it once, before its first leg, and runs the fill step in each leg after the install step and before either pytest command", and in Tests: "the guard holds that the export stands before both pytest commands."
2. **L7. `functools.cache` does not make the object only once under threads** ([decision 7](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md#the-program-store)) — four threads that made the first call together made four objects under it (EXECUTED), as two synchronous file systems on two loops could. The harm is small: the objects hold the same settings and so share one engine, and a wrong value of the variable is logged more than once. Fix text, in place of "and never again": "and kept. Two threads that make the first call together may each make one; both hold the same settings, so they share one engine."

Notes, on other parts, which this part's own test will hold them to: part 6 (decision 4 and its snippet of the run), part 9 (decision 1) and part 12 (decision 9) still call `wasiverse.manual`, `wasiverse.run_async`, `wasiverse.make_snapshot` and `wasiverse.run_wasm_async` as the module's functions. `test_every_call_of_wasiverse_goes_through_the_one_object` fails on each. Built as written with the trust on, they would also run on the engine that refuses the copied cache. Each needs `shared_wasiverse()` in its text before it is built, and the doubles its tests name change with it.

Not reached: a real container image, a real restore by `actions/cache`, macOS and Windows, and a build with decision 4's line. The spec lists the first and the third as not checked.

Disposition of round 2, on 2026-12-22: L6 and L7 were applied to the spec with their fix text, in decisions 7 and 18 and in Tests.

## Verdict

Fit to build: every High and Medium of round 1 is closed, and L6 and L7 carry their fix text. On `d1594fb9`.
