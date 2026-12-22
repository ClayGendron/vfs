# Code review of "vfs depends on wasiverse, and a program's files are found in a local store"

2026-12-22, round 1. A fresh review of one commit, `c4f27d87`, against [part 2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), whose [spec review](../reviews/part-2-spec-review.md) stands at "Fit to build", and [the plan](../plan.md). The tree was a detached worktree, clean at the commit. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 45 minutes and was not used up. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit: `tests/programs`, `tests/test_package.py`, `tests/test_suite_guards.py`, `tests/results/test_execution.py`, `tests/results/test_result_laws.py`, `tests/shell/test_refusal_words.py`, `tests/shell/test_host.py` and `tests/lint`, 821 passed in 83 s on three workers, with a full program store. `ruff check`, `ruff format --check` and `ty check` are at zero. `uv lock --check --offline` resolves 163 packages. The whole suite, the engine legs, `scripts/ci.sh`, `scripts/docs.sh check` and `cargo test` were not run, and the extension was not rebuilt.

## Scope

- `c4f27d87` Depend on wasiverse and find a program's files in a local store.
- 26 files, 1,108 lines added and 19 removed: `src/vfs/programs/`, one call in `src/vfs/base.py`, one error kind, one line of engine configuration in `crates/vfs-core/src/shell_binding.rs`, `pyproject.toml` and `uv.lock`, two workflows, `scripts/ci.sh`, `tests/conftest.py` and its tests, and three pages of documentation.

## Acceptance criteria against evidence

- Decisions 1 to 3, the exact pin from the index with a wheel for each platform: met. `test_vfs_pins_one_wasiverse_release_from_the_package_index`, `test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes`, EXECUTED. wasiverse is in the core `dependencies`, so no choice of extras strips it.
- Decisions 4 and 5, both engines in one process: met on Linux. The four tests of `tests/programs/test_two_engines.py`, EXECUTED.
- Decision 6, no module of vfs reads `download`: true of the tree, EXECUTED by a search of `src/vfs`. The test that holds it misses three plain shapes (M1).
- Decision 7, one object, and the trust off unless the host says `1`: met. `test_one_wasiverse_is_made_at_the_first_call_and_kept` and `test_copied_programs_are_trusted_only_where_the_host_says_1`, EXECUTED.
- Decisions 8 to 11, what is downloaded and when it is read: met. The tests of `tests/programs/test_store.py`, EXECUTED.
- Decisions 12 to 14, a program whose files have gone: met. `test_files_gone_answers_126_and_never_retry_and_names_no_path` and its two neighbours, EXECUTED. No run calls `files_gone` yet, which the spec leaves to part 6.
- Decisions 16 to 18, the marker and the required store: met for every marker made of names. Three guards in `tests/test_suite_guards.py`, EXECUTED. A marker made of anything else is L3.
- Decisions 19 and 23, the fill step, the cache and the `engines` job: READ as YAML and shell. The fill step and the variable are pinned by `test_the_tests_job_fills_the_store_and_requires_every_program` and `test_the_local_gate_fills_the_store_and_requires_every_program`.
- Decision 21, no program's file in the wheel: the shell of the gate was EXECUTED on two made wheels, and refused the one that held a `.cwasm`. No test holds it (L4).
- Decision 22, the pages: met, READ.

## Findings, most severe first

- **M1 (Tests: surviving mutant). The guard against a download misses the object once it is kept under an annotation, an attribute or a parameter.** `tests/test_package.py:362` and `:381`. `_wasiverse_uses` follows the one object only through a plain assignment to a bare name. EXECUTED: `held: Wasiverse = shared_wasiverse()` then `held.download('jq')`, `self._wv = shared_wasiverse()` then `self._wv.download('jq')`, and `def f(w: Wasiverse)` with `w.download('jq')` each read as no use at all. With the first shape written into `files_gone`, `test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names` still passed. `wasiverse.run('jq')` written into `src/vfs/programs/__init__.py` also passed every test, though decision 7 says every use goes through the object, because `ONE_OBJECTS_METHODS` leaves out `run`, `run_wasm` and `open_session`. The tree is clean today. The failure is a later part that keeps the object on the file system, which is a usual shape here, and then reaches a download with the guard green. Closed by the four changes below, which were EXECUTED on a copy that was then undone: 34 tests of the file passed, `ty` was at zero, and the three shapes were found.
  - The constant becomes `ONE_OBJECTS_METHODS = frozenset({"catalog", "make_snapshot", "manual", "open_session", "packages", "run", "run_async", "run_wasm", "run_wasm_async"})`, one name a line as `ruff format` lays it out.
  - In `_wasiverse_uses`, the body of the `ast.Assign` branch becomes `objects |= {ast.unparse(target) for target in node.targets}`, and two branches follow it: `elif isinstance(node, ast.AnnAssign) and node.value and _is_the_one_object(node.value, frozenset()):` with `objects.add(ast.unparse(node.target))`, and `elif isinstance(node, ast.arg) and node.annotation and "Wasiverse" in ast.unparse(node.annotation):` with `objects.add(node.arg)`.
  - The last line of `_is_the_one_object` becomes `return isinstance(node, ast.Name | ast.Attribute) and ast.unparse(node) in objects`.
  - The parametrized test gains `("held: Wasiverse = shared_wasiverse()\nheld.download('jq')", ("object", "download", True))`, `("self._held = shared_wasiverse()\nself._held.download('jq')", ("object", "download", True))` and `("def fetch(held: Wasiverse):\n    held.download('jq')", ("object", "download", True))`.
- **L1 (Scale: gap). The catalogue read stands outside the one second that a start is waited for, and it holds the event loop.** `src/vfs/base.py:6588`. The docstring opens "Await this process's start of its catalogue for at most `TOOLS_START_WAIT_MS`, then return", and `documentation/how-to/give-an-agent-a-tool.md:355` says a call waits on the start at most one second. EXECUTED: with a `catalog()` that took 1.5 s, the first `ls /bin` took it whole, and another task of the loop stood still for 1.51 s. The real read took 7.8 ms with a local store, and it is made once for each file system: 50 callers at once made one read. Decisions 9 and 10 place the call here, so the placement is not reopened. A store on a network folder that has stalled is the case to state. Fix, in the docstring's last paragraph after "for the file system's life.": "It is one short look at the program store on the event loop, outside the wait above, so the store belongs on a local disk." The production page's step 10 gains the same last clause: "Keep the program store on a local disk, since the first call of a file system waits while it is looked at."
- **L2 (Tests: surviving mutant). Only a `RuntimeError` is tried where any `Exception` must be answered.** `tests/programs/test_store.py:167`. EXECUTED: `except Exception` narrowed to `except RuntimeError` in `downloaded_programs` passed every test. Another kind is reachable: a `WASIVERSE_STORE` that is not UTF-8 raised `UnicodeEncodeError`, which the code as built answers rightly (EXECUTED). Fix: parametrize the test over `RuntimeError("the engine belongs to another process")` and `ImportError("no native module")`, and compare the log with `f"{type(error).__name__}: {error}"`.
- **L3 (Tests: gap). A `programs` marker that holds something other than a name loses its reason, or is taken for no marker.** `tests/conftest.py:363`. EXECUTED: `programs(["jq", "awk"])` ended the run with an internal error, and with two workers the words printed were `KeyError: <WorkerController gw0>` and nothing of the marker. Decision 16 says such a test fails in its own setup with the name and the nine. READ: `programs()` and `programs(names="jq")` give no names, so the test is neither deselected nor refused. No test in the tree does either, and the first ends the run red. Fix: `_programs_of` returns `frozenset(name if isinstance(name, str) else repr(name) for marker in item.iter_markers("programs") for name in (marker.args or ("no name",)))`, which sends all three to the existing refusal (EXECUTED with two workers on a copy that was then undone; `ruff format` breaks the line).
- **L4 (Tests: gap). Nothing holds the wheel's refusal of a program's file.** `scripts/ci.sh:64` and `.github/workflows/publish.yml:136`. EXECUTED: the pattern replaced by one that matches nothing, in each file in turn, passed every test. Fix: a test in `tests/test_suite_guards.py` that reads both files and asserts that each holds `grep -E '\.c?wasm$'`.

## Lenses

### Contract

- Each decision was read beside its lines. The accessor, the constant, the logger's name, the kind and its four texts, the exit status, the order of the export and the fill step, and the two comments of `shell_binding.rs` are as the spec words them.
- A closed file system starts nothing, as the docstring says: a verb after `close()` was refused and the catalogue was not read (EXECUTED).
- The production page tells a host to make no verb call before a fork. The child of a parent that had made one served the shell's words, logged one line and offered no program (EXECUTED).
- Close-out ledger. Clean: `store.py`, `programs/__init__.py`, `base.py`, `result_errors.py`, the documentation's claims about vfs, the commit message. Not reached: the documentation's figures for wasiverse's own costs, and the build of the docs site.

### Scale

- `_tools_ready` runs on calls that can see `/bin`. After the first it costs one comparison with `None`. No statement and no loop over a batch was added.
- The read costs 7.8 ms, 6.7 MB of memory and one thread, once a process (EXECUTED). It hashes no program.
- Close-out ledger. Clean: growth with a batch, with the corpus and with the calls of a day; no database statement changed, so no engine was needed. The slow store is L1. Not reached: the cost of the shell's bounds checks, which the spec reports, since both builds would be needed.

### Tests

- Nine mutations were run against `test_store.py`, `test_package.py`, `test_suite_guards.py` and `test_result_laws.py`. Caught: a trust turned on by any value. The annotated download was caught by no guard, and failed only the tests of `files_gone` it was written into. Survived: the narrowed `except`, `wasiverse.run` off the module, `make = Wasiverse` then `make()`, both wheel patterns, the `engines` job's own fill step, and the path of the cached folder. The alias of the class is an odd shape and is left. The last two would show in CI itself: the `engines` job ends with no test found, and a wrong cache path costs a download.
- A silent deselection in the Tests job was looked for and not found. The controller refuses a run with any program absent, workers are fresh interpreters that read the same store, and a worker that saw fewer programs would collect other tests than its peers. With `VFS_TEST_PROGRAMS_REQUIRED` at `true`, `yes` or ` 1` the variable is not read as set (EXECUTED), and both places that set it are pinned to `1`.
- The `engines` job does not set the variable. All four tests of its first step carry one marker, so they are deselected together, and pytest then exits with status 5 (EXECUTED).
- Close-out ledger. Clean: the marker, the required store, the start's one read, the refusal's text, the reading of the pin and the lock. Gaps: M1, L2, L3, L4.

### Ownership

Layer map: `vfs.base` on rung 22, `vfs.result_errors` on rung 3, `vfs.programs` on rung 6; adds `vfs.programs.store` to rung 22; ladder changed: `LAYERS` gains `vfs.programs` on rung 6.

Size: `src/vfs/base.py` 7,131 to 7,141, `src/vfs/result_errors.py` 674 to 682, `src/vfs/programs/__init__.py` 0 to 13, `src/vfs/programs/store.py` 0 to 157; allowlist unchanged.

- `store.py` owns the object, the words, the read and the refusal, and `base.py` owns only when to ask. No logic is held twice. The two wheel gates repeat one check in two files, as the size budget beside them already did.
- Close-out ledger. Clean: every touched module of `src/vfs`. Nothing was left out.

### Adversarial

- Tried and held (EXECUTED): the async and the sync file system each made, and a tool added, with no read; 50 first callers at once; a fork after a verb call, with a new file system in the child; a store variable that is empty, relative, not UTF-8, or missing with `HOME`; a compiled cache that is a file, a folder open to all, or a folder that cannot be made, each with warnings raised as errors; the trust variable at `1 `, `true`, `01` and a full-width `1`, each left off with one warning.
- One program ran before and after a trap of each engine in one process (EXECUTED through `test_two_engines.py`).
- One mutation called `download` against the rule of the night's work. The network refused it, and no program store or cache folder was changed or made (EXECUTED, by a listing afterwards).
- Close-out ledger. No defect found beyond L1 and L3. Not reached: macOS, Windows, a real container image, and a fork made while another thread is inside the first catalogue read.

## Security

The method is `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The blocks read were "Resource and file handling", "Cryptography and secrets", "Feature abuse and data leakage" and "Chained vulnerabilities and trust boundaries" of `ATTACK-CLASSES.md`.

- Boundary 1: a caller, and the host's folders. The caller runs a word, and wasiverse's message can hold a path of the host. `files_gone` puts that message in the log alone, and the caller's answer is built from the constant's names. `rejected`: a path planted in the error was absent from the whole serialized answer (EXECUTED). A raising catalogue is logged and reaches no answer (EXECUTED).
- Boundary 2: whoever can write the compiled cache, and the process that runs machine code from it. The control is wasiverse's refusal of a copy, which vfs lifts only at the exact value `1`. `rejected`: five near values left it off (EXECUTED).
- Boundary 3: a caller, and a download. No verb reaches one in this commit (READ and EXECUTED). The guard's gap is M1.
- Boundary 4: the workflow's cache, and the tests that run it. The program store alone is restored, and the fill step checks each file against its pin (READ, wasiverse `crates/wasiverse/src/front_door.rs:367`). `rejected`.

## Standards checks

- Tests first: one red was reproduced. With `src/vfs/base.py` as it was at the parent, four tests of `tests/programs/test_store.py` failed; the file was then restored and the tree was clean.
- The constitution: no primitive is composed or changed. The one new kind is a child of an existing one, so an older consumer reads its parent.
- The production posture: holds. No engine is assumed, no statement was added, no cap is declared and numpy is not used.
- The patterns standard: a constant beside its reason, one classified answer, one logger by name, all as elsewhere.
- Tooling: `ruff check`, `ruff format --check` and `ty` at zero; imports at the top; no `assert` in `src/vfs/programs`; no spec or decision number in a comment or a docstring.

## Disposition

Answered on 2026-12-22. Every finding is taken. Each new test was seen failing, on the code as it stood or on the mutation its finding names.

- M1: taken, and widened. The guard follows an annotated name, an attribute, a parameter typed `Wasiverse` and a name bound inside an expression, and `run`, `run_wasm` and `open_session` join the constant. The fix text matched an attribute by its whole spelling, so an object kept as `self._held` and read as `fs._held`, or held in a field declared in a class body, still passed. An attribute is matched by its own name instead, whatever it hangs off. Six shapes are added to the parametrized test. An annotated object with `held.download`, and `wasiverse.run` off the module, written into `files_gone`, now fail the two guards.
- L1: taken. The docstring of `_tools_ready` and step 10 of the production page say what the read holds and that the store belongs on a local disk.
- L2: taken. The test runs over a `RuntimeError` and an `ImportError`, and a narrowed `except` fails it.
- L3: taken. A list, an empty marker and a marker with a keyword alone each fail in their setup with the nine names, held from a child run with two workers.
- L4: taken, by behaviour and not by text. `test_each_wheel_gate_refuses_a_wheel_that_holds_a_programs_file` runs the shell of each gate over made wheels, one with a `.wasm`, one with a `.cwasm` and one with neither, with a stand-in for `uv`. A pattern that matches nothing fails it in either file.

## Round 2

2026-12-22, read at `23ca6acf`, the last round. The diff from `c4f27d87` was read without the files of part 3, which has its own review. The box was 20 minutes and was kept. EXECUTED: `tests/programs/test_store.py`, `tests/programs/test_two_engines.py`, `tests/test_package.py`, `tests/test_suite_guards.py` and `tests/lint`, 149 passed in 37 s, with `ruff check`, `ruff format --check` and `ty check` at zero.

- **M1: closed.** The annotated name, the attribute read off another name, the typed parameter and the name bound inside an expression are each found (EXECUTED). `wasiverse.run` off the module, with an annotated object whose `download` is read, written into `files_gone` on a path no test takes, failed both guards (EXECUTED).
- **L1: closed.** The docstring of `_tools_ready` and step 10 of the production page say it (READ).
- **L2: closed.** `except Exception` narrowed to `except RuntimeError` fails the `ImportError` case (EXECUTED).
- **L3: closed.** A list, an empty marker and a keyword alone each fail in setup with the nine names, from two workers (EXECUTED, through the guard's child run).
- **L4: closed.** A pattern that matches nothing in `scripts/ci.sh` failed two cases, and one in `publish.yml` that lost `.cwasm` alone failed that case (EXECUTED).

One new finding, which does not hold the landing.

- **L5, Low (Tests: gap). A download is still missed where the object reaches it by a name its own file does not show.** `tests/test_package.py:300`. EXECUTED on the guard's reading alone, with no download made: `fs._wv.download('jq')` in a file other than the one that keeps the object, a function of another name that returns the object, `shared_wasiverse` imported under another name, a second name for a kept object, a tuple assignment, a conditional assignment, and `getattr(shared_wasiverse(), 'download')`. The first is the likely one, since the reading is made file by file. The tree holds none: no attribute named `download` stands anywhere in `src/vfs` (EXECUTED, by a search). Fix: `test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names` also asserts `[file.name for file in (ROOT / "src/vfs").rglob("*.py") for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))) if isinstance(node, ast.Attribute) and node.attr == "download"] == []`, which needs no knowledge of the object and finds every shape above but `getattr`.

The three commits from the first CI runs were checked.

- `f15b7ede` and `e6ac14af`: the workflow is well formed, and decision 23 and "Not checked" say what changed. The `engines` job passed on `macos-latest` at `e6ac14af`, both of its test steps included (READ, the run's result on GitHub). So decision 4 holds on macOS. Windows stays unrun, as the spec says. The release workflow still builds a `windows-x64` wheel, which decision 23 says meets the same compiler refusal; that is older than this part and is not a finding against it.
- `fcec3d10`: a failing line prints its error stream, and a worker's exception reaches the output of a failed test. A line that succeeds prints what it did, so no comparison was loosened. The second step's condition, `!cancelled()`, also runs it after a failed install, where it fails again and hides nothing.

Not reached: the whole suite, the docs site build, and the result of CI at `23ca6acf` itself, which had not run when this was read.

Disposition of round 2, on 2026-12-22: L5 was applied. The test also asserts that no attribute named `download` stands anywhere in `src/vfs`, and that the walk finds the store's `catalog`, so that an empty walk cannot pass.

## Verdict

Lands: M1 and L1 to L4 are closed, and L5 is a Low whose fix text is given.
