# Code review of a pull request's tests finish in five minutes, stage 1

This review was made independently of the build, from the diff and the spec. The declared contract is decisions 1 to 10 of [the spec](../spec.md), its section "As built: stage 1", and the measurements of [study 01](../studies/01-the-suite-is-an-hour-of-processor-work-run-by-two-workers-on-one-machine.md); the spec is a draft and has no spec review. The range is `0b0dbfda..9abdd5ea`, 4 commits, 0 behind `origin/dev`, and the tree was clean at `9abdd5ea` when the review began. Re-ran: the change's own tests in a scratch clone (87 passed with the release-tag and code-shape files beside them), a quick-profile build from nothing, 13 installs of good and spoiled artifacts, 256 tests on the installed quick library, 21 hand mutants, and two concurrency probes against a private Postgres 16. `scripts/ci.sh`, `scripts/docs.sh check` and the whole suite were not run; the first run of pull request 152 stands in for them. The method is the five lenses in order, in one pass. The box is 30 minutes, and every lens was finished inside it except the items each ledger names. EXECUTED means run in this review, or read in the log of a CI run; READ means the cited file was read; INFERRED means reasoning.

## Scope

- `2456691a` Measure where a pull request's fifty minutes go, and draft a plan for five
- `6e29de7a` Build the extension in one job, and prove it is this commit's where it is installed
- `13ae5095` Take the built extension in every CI job, cancel overtaken runs, and run more workers
- `9abdd5ea` Say how stage 1 of the faster checks was built, and what its first runs must show
- `git diff --stat origin/dev...HEAD -- . ':!agents'`: 11 files, +815/-44: `extension.yml` (new, 121 lines), `test.yml`, `test-dialects.yml`, `lint.yml`, `docs-site.yml`, `scripts/built_extension.py` (new, 239), `scripts/install_built.sh` (new, 16), `scripts/ci.sh`, `context/standards/tooling.md`, `tests/scripts/test_built_extension.py` (new, 280), `tests/scripts/test_check_release_tag.py`.
- The three code and document commits carry a subject and attribution lines only, so their claims are taken from the subjects and the spec. No file of `src/`, `crates/`, `Cargo.toml`, `pyproject.toml` or `publish.yml` changed.

## Acceptance criteria against evidence

1. "A newer push to a pull request cancels the older run": met, READ; `github.event.pull_request.number || dev || run_id` groups by pull request, by `dev`, and else by run. Pinned by `test_built_extension.py::test_a_newer_push_to_a_pull_request_cancels_the_older_run`; the mutant that turns cancelling off fails it (EXECUTED).
2. "One job for each platform makes the extension, and every other job takes it": met, EXECUTED; in the first run every taker installed inputs `1726569d73be4bca` from the artifact in 4 to 14 s, on Linux, macOS and Windows. Pinned by `::test_each_job_that_imports_vfs_takes_the_library_this_run_built`.
3. "The key names every input ... There is no fallback key": met, EXECUTED for the digest and READ for the key; the only file a Rust source embeds is `OUT_DIR/shell.wasm`, which `crates/vfs-core/build.rs` makes from `crates/`. Pinned in part: the compiler can leave the key with every test green (M2).
4. "A miss builds over cargo's cache ... saved on `dev` alone": met by reading; no run on `dev` exists yet. Pinned by `::test_cargos_cache_is_saved_on_dev_alone`. The save step was skipped on the pull request (EXECUTED), and `cargo clean --dry-run` lists the nested module's `out/shell-module` folder among what it removes (EXECUTED).
5. "CI builds the extension with link-time optimisation off and 16 code units ... The push to `dev` builds the released profile and runs the suite on it": the first half is met, EXECUTED; the second is met by reading only and has no pin (M2).
6. "The shell crate's own tests use LTO off and one code unit": met, EXECUTED; the job passed in 178 s.
7. "`install_built.sh` installs without a build ... checks the version, and fails if either is wrong": met, EXECUTED; the refusals of `place` are pinned, and the four proofs of `install` are not (M3).
8. "The suite runs one worker for each virtual core": met, READ (`-n logical` with psutil installed counts logical cores in pytest-xdist 3.8.0; `--dist worksteal` still applies). The condition, three runs of each, is not yet measured.
9. "The Postgres legs run four workers ... kept only if six runs in a row are green": **not met**, EXECUTED; two of the six legs of the first run are red (H1).
10. "One quick job holds lint, format and types": met, EXECUTED; the job ran the same three commands and passed in 14 s. The Python legs no longer fail when lint fails, which is the declared intent.

## Findings, most severe first

- H1 (Contract, breach; shared scale `major`, demonstrated). Four Postgres workers turn a check red that one process kept green, `.github/workflows/test-dialects.yml:138`: in the first run of pull request 152, `conformance (postgres 15)` and `conformance (postgres 19)` each ended "1 failed, 1738 passed" on `tests/storage/database/test_session_folder_purge.py::test_eight_first_makes_at_once_on_a_fresh_root_all_answer_and_seal_tmp_once[eight-folders-postgres]`, with "Conflict: mkdir kept losing to concurrent changes: a posture changed while it ran" (EXECUTED, jobs 159862187150 and 159862187174). The same test failed in one of the 44 earlier failed `Dialect tests` jobs whose failures could be read, 2026-12-10 to 2026-12-24, all on `-n 0`, so the weakness is older and `-n 4` makes it common. Decision 9 keeps `-n 4` only on six green runs in a row, and its remedy does not apply: the test reads no server-wide state, it spends its retries when the server is slow. Closed by one of two: the storage or the test is fixed first and six runs in a row are then green, or the line goes back to `-n 0` in this change and the workers land with that fix.
- M1 (Contract, breach of a comment, and Adversarial; shared scale `major`, downgraded from High because none of the five whole asyncpg legs showed it). Four workers share server-wide state that the tests change, `tests/support/server_schemas.py:166`, against the comment at `test-dialects.yml:136` "Each test has a schema of its own, so four workers share the one server". `public_connect_revoked` withdraws `CONNECT` on the one database from `PUBLIC` and gives it back on exit; three tests use it (`tests/storage/database/test_engine.py:1158` and `:1183`, `tests/kernel_store/test_store.py:469`), and the first to end gives the right back while another still expects a refusal. Repro: those two files with `-m postgres -k "refused_connect or connect_failure_other or is_refused_connect"` pass with `-n 0` (3 passed) and fail with `-n 4` in 6 runs of 6 (EXECUTED, private Postgres 16). A second race stands beside it: `server_role` grants and drops on the same `pg_database` row, and four clients making 200 roles each drew "tuple concurrently updated" 95 times in 3,200 statements, against none with one client (EXECUTED). Decision 9's `xdist_group` has no effect under the `--dist worksteal` of `pyproject.toml:173`: pytest-xdist adds the group only under `loadgroup` (READ, `xdist/remote.py:242`). Closed by two server-wide advisory locks in `server_schemas.py`: one that `public_connect_revoked` holds for the whole of its block, so that no two blocks overlap, and one held for a single statement around each `GRANT` or `REVOKE` on the database and each `DROP OWNED`, which the role helpers of `tests/kernel_store/test_store.py:384` and `test_behind.py:364` take too. It is seen by the repro above passing ten times with `-n 4`; the comment then says that roles and database grants are shared.
- M2 (Tests, survived mutants, `test_review` medium; shared scale `major` for an unpinned contract, downgraded from High because the workflow at the tip is right and only a later edit is at risk). The two promises that decide which library is tested have no test that can go red. (a) `extension.yml:30`: with `PROFILE: quick` for every event, all 87 tests pass, so the released form can stop being tested anywhere before a release and no check says so; removing `extension-kept` survives as well. (b) `extension.yml:53`: with `${compiler:0:16}` taken out of the key, all 87 pass, though `test_the_extension_is_kept_under_every_input_and_no_other_key` promises it; the test looks for `rustc -vV` in the step and not for the value in the key. The misspelt variable `CARGO_PROFILE_RELEAS_LTO`, a deleted `cargo clean` line and an `--inputs` digest taken after the build survive too (EXECUTED). Closed by three assertions in `tests/scripts/test_built_extension.py`: the `PROFILE` expression is the exact string at the tip; the `machine=` line holds `$RUNNER_OS`, `$RUNNER_ARCH`, `${ImageOS`, `${compiler` and `$PROFILE`; and the build step cleans the three crates and is given `steps.key.outputs.inputs`.
- M3 (Tests, gap; shared scale `major` for an unpinned contract, downgraded from High because the first run executes the path on three platforms). `install` has no test, `scripts/built_extension.py:120`: replacing any one of its four proofs with `if False` (the exit code of the import, the version, the library's path, the protocol) leaves all 87 tests green (EXECUTED). By hand the version proof does refuse: metadata edited to 0.0.1 ends "the installed vfs is 0.0.1, and pyproject.toml names 0.0.22" (EXECUTED). Closed by a parametrized test that replaces `subprocess.run` and gives `install` a probe answer with one wrong value at a time, and a failing import, and expects each refusal by its words.
- L1 (Contract, decay; `minor`). `scripts/ci.sh:23` and `context/standards/tooling.md:68` say "Two settings differ". More do: the shell crate's tests also run without link-time optimisation in CI, on `dev` and `main` too, and lint, format and types left the leg the page says is mirrored exactly. Fix text for both: "Three settings differ: a pull request's CI builds the extension without link-time optimisation, every CI run tests the shell crate without it, and CI runs one worker for each virtual core. CI also runs lint, format and types in a job of their own."
- L2 (Contract, weakened check; `minor`). No workflow tests the shell crate natively with the released profile any more, `.github/workflows/test.yml:95`; before, `cargo test --release` used thin link-time optimisation on every run. Decision 6 declares the change and `scripts/ci.sh` keeps the released form. Fix text for the comment above the variables: "The released profile is tested by `scripts/ci.sh`, and inside the extension on `dev`."
- L3 (Contract, gap; `minor`). A failed `extension` job shows `test`, `lint` and `conformance` as skipped, and a skipped check can be read as passing by a rule that requires it; `lint` is the one whose name does not depend on a matrix. The failed `extension / build` check is itself red, and nothing is required today (EXECUTED: the rulesets are empty; the study records `protected: false`). Fix text for the spec's fourth choice: "Until `checks` exists, a required check must include `extension / build`, since the jobs that need it are skipped when it fails."
- L4 (Adversarial, rough edge; `minor`). The record holds the digest of the library alone, `scripts/built_extension.py:111`: an artifact whose `entry_points.txt` was altered, or whose `Requires-Dist` lines were cut, installs with exit 0 (EXECUTED); a cut `built.json`, or a `METADATA` with no version, stops the install with a raw traceback and not a refusal (EXECUTED, exit 1). The artifact comes from the same run and its transfer is checked by the action, so no path to it was found. Fix text: record one SHA-256 for each packed file and compare them all in `place`.
- L5 (Scale, bounded waste; `minor`). `README.md` and `LICENSE` are in the digest and not in the paths of `test.yml`, so a merge that changes only the README leaves `dev` without a library for the new digest, and each later pull request builds its own until the next merge that touches `src/` (READ). Fix text: add both to the `push` paths of `test.yml`, or accept it in "Departures", which names only the miss of the README's own pull request.
- L6 (Contract, decay; `minor`). The comment at `.github/workflows/test.yml:118` still says a run takes 29 to 37 minutes and about 48 with coverage, on two workers. Fix text: state the times of the first green runs with `-n logical`.

## Lenses

### Contract

The register was the ten decisions, the departures, the comments and docstrings of the new files, and the job lists before and after. Every job of the old `test.yml` (`shell`, `test` by five versions, `engines` by two platforms), `test-dialects.yml` (six legs), `lint.yml` (`lint`) and `docs-site.yml` (`check`) still exists under its old name, with its old matrix and `fail-fast: false`, and ran or was running on pull request 152.

Ledger, checked and found clean: the triggers only gained paths; the `pytest` lines differ by `-n logical` and `-n 4` alone, with `--cov`, `--cov-fail-under=100`, the markers, the timeouts and `VFS_TEST_PROGRAMS_REQUIRED` unchanged; the documentation fences still run on 3.13; the wheel budget was never in these jobs and stays in `publish.yml` and `scripts/ci.sh`; `publish.yml` is unchanged and takes no cache or artifact from these workflows; one library serves Python 3.11 to 3.15, since pyo3 has `abi3-py311` and maturin prints "Built wheel for abi3 Python ≥ 3.11"; `quick` runs the three commands of before on the same version. Not reached: a run on `dev` or `main`, so the released build, `extension-kept` and the saved cargo cache are READ only.

### Scale

No statement, loop over a batch or storage code is touched. What grows is the number of jobs and connections: the asyncpg legs passed 1,738 or 1,739 tests on four workers with no connection refused. Saves of one key by three workflows at once are harmless, since a cache is written once and a losing save warns (READ).

Ledger, checked and found clean: memory on a runner with four workers for the Postgres legs; a cancelled run leaves no half cache that a later job can restore, since an entry is served only once complete (INFERRED). Not reached: the memory of the whole suite with four workers and coverage, which was still running.

### Tests

Twenty-one hand mutants ran in a disposable clone against the change's tests, each restored from a copy and followed by an empty `git diff --stat`. Killed: cancelling off, the older library left in place, the library's digest unchecked, the inputs unchecked, `Cargo.lock` dropped from the inputs. Survived: the ones in M2 and M3, and the removal of `-n logical`, `-n 4`, the engines' `if`, the `Lint` and `Type check` steps and the coverage line; those last six are choices a workflow states once, the coverage line had no pin before, and they are not findings. No row of `context/standards/mutant-ledger.md` targets a file of this change, so none was replayed.

Ledger, checked and found clean: the digest over a change, an added, a renamed and a deleted file; a missing part; a pack without exactly one library; the refusal to pack after an input changed. The tests run on Linux alone. The Windows and macOS behaviour (`_native.pyd`, the bash shell, the path separators) is held by the `engines` jobs, which run the real script, and by `library = "_native.pyd"` in the pack's test.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

The digest has one home, `inputs_digest`, read by the key, the pack and the install, so the three cannot disagree. The build is one reusable workflow. The two steps that take and install the library are repeated in four jobs with different `uv sync` arguments; a composite action would hold no rule that the script does not.

Ledger, checked and found clean: the split of the shell script (dependencies) from the Python script (proof); `server_schemas.py` is the owner of the fix of M1, not the workflow.

### Adversarial

Charters: the installer against a wrong artifact, the installed tree against an editable install, the digest and the key, workers on one server, a rerun and a cancel.

- The installer refused a changed Rust source, a changed version, a cut library, and another build's library beside this record, each with exit 1 and the older library in place. It ran from a path with a space. It removed an older `_native.cpython-313-x86_64-linux-gnu.so`, which Python would have preferred.
- A library whose record was rewritten to match it installs, by design: the record is the trusted root, and whoever writes one can write both.
- Against `uv sync`, the installed `dist-info` differs in `direct_url.json`, the launcher and `uv`'s own cache files; `METADATA`, `entry_points.txt` and the path file agree, `src/vfs` is imported from the checkout so coverage reads the same files, and nothing in `src/` or `tests/` reads `direct_url.json`.
- 256 tests of the version, the native seam, the package and the shell's budgets passed on the quick library. The nested WebAssembly build inherits the two profile variables, so its module is a quick one too; the budgets hold there, and the released module is tested on `dev`.
- A second attempt of failed jobs: `download-artifact` takes the newest artifact of a name in the run (READ, `actions/toolkit`, `get-artifact.ts`), the commit is the same, and the default retention outlasts the time a run may be repeated.

Ledger: not reached: a real rerun and a real cancel, since each would change the state of the pull request; and the result of the five `test` legs, the 100% coverage gate among them, which were still running when the file was written.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Target code ran only on dummy data under the scratchpad against a private loopback server; the build and installs there used the network for dependencies, so the sandbox rules were not all enforced and no security result rests on them.

Boundaries: the author of a pull request, a fork among them, against the caches and artifacts of `dev` and of a release; the same author against the job token and the coverage token; names chosen by an author against the shell of a `run` line. Blocks read: "CI and automation", "Dependency and build-input" and "Release and update" of `SUPPLY-CHAIN-AND-RELEASE.md`.

- `rejected`: a pull request poisons the library `dev` tests. A run on a pull request writes caches under its own merge ref; `dev` reads its own scope, which is also the default branch's. A poisoned entry can serve only later pushes of the same pull request, whose author already chooses the code and the workflow, and `dev` builds the released library for itself.
- `rejected`: a cache or an artifact reaches a published wheel. `publish.yml` restores none and builds from the tag.
- `rejected`: a wider token. `test.yml` and `test-dialects.yml` go from the repository's default to `contents: read`; the called workflow names the same, no job widens it, and `pull_request_target` is absent.
- `rejected`: script injection. The `${{ }}` values inside `run` lines are a digest computed in the job and constants of the matrix; no branch, title or author name is used.
- `rejected`: the coverage token. It reaches the upload step of `test (3.13)` alone, as before, and a fork gets none; an author with a branch in the repository can already read it by editing the workflow.
- `rejected`: floating actions. The action references are major tags, or a version for `setup-uv`, as every workflow here has them.
- No `confirmed` and no `needs_validation` record.

## Standards checks

- *Tests first*: the red of the change's own tests was not reproduced against the parent commit, where the script does not exist; five mutants turned them red.
- *The constitution*: no article is touched; no primitive is composed.
- *The production posture*: no engine code; the Postgres legs still cover every version.
- *The patterns standard*: the script has one owner for each rule and refuses through one helper, except the two tracebacks of L4.
- *Tooling*: the `quick` job ran `ruff check`, `ruff format --check` and `ty` at zero; imports are at the top; no spec number stands in a comment or docstring.

## CI's first run

EXECUTED: head `9abdd5ea`, created 2026-12-25 at 02:55:42, read until 03:12. Every library cache missed, as predicted. Each of the three workflows built the Linux library once, and every other job took it.

| Job | Before | Predicted | First run |
|---|---|---|---|
| `extension / build`, Linux | 210 s | about 150 s | 140, 157 and 169 s, passed |
| `extension-engines`, macOS and Windows | 320 and 660 s | about 180 and 360 s | 269 and 330 s, passed |
| `quick` | none | about 30 s | 14 s, passed |
| dependencies and the extension, `test` legs | 211 to 215 s | under 15 s | 4 to 8 s |
| `Conformance suite`, Postgres 15 to 19 | 1,000 to 1,047 s | about 500 s, none failed | 438 to 647 s; 15 and 19 failed |
| `Conformance suite`, psycopg | 469 s | about 235 s | 193 s, passed |
| `engines`, macOS and Windows | 390 and 746 s | about 75 and 100 s | 110 and 137 s, passed |
| `shell` | 414 s | about 200 s | 178 s, passed |
| `lint`, after the extension | 242 s | about 45 s | 35 s, passed |
| `check` | 122 s | unchanged | 82 s, passed |
| `test (3.11)` to `(3.15)` | 1,924 to 2,109 s | 1,370 to 1,760 s | still running, not judged |

## Disposition

Answered on 2026-12-25, in the commit that carries this file.

- H1, closed by the second way. The `Conformance suite` step is as `dev` has it, `-n 0` and no comment on workers. No test pinned `-n 4`. The spec marks decision 9 as not kept, names the two failed jobs, and states three conditions for its return. The storage is not changed; the race is in the draft [a first make answers while rivals seal the same root](../../2026-12-25-a-first-make-answers-while-rivals-seal-the-same-root/spec.md), which now cites the earlier failure on one worker.
- M1, not fixed, with a reason. No two workers share a server once H1 is closed. The two locks, their places and the repro are the second of the three conditions in the spec.
- M2, fixed. The tests hold the `PROFILE` expression, the five parts of the `machine=` line, the cleaning of the three crates before the build, and the digest the pack is given. They also hold the two profile variables and `extension-kept`. Each survivor named in the finding is now red.
- M3, fixed. `test_the_install_proves_what_the_environment_imports` gives `install` a right answer, a failing import and one wrong value at a time. Each of the four proofs replaced by `if False` turns one case red.
- L1, fixed with the fix text, in `scripts/ci.sh` and `context/standards/tooling.md`.
- L2, fixed with the fix text, joined to the comment above the variables, and named in the spec's departures.
- L3, fixed with the fix text, in the spec's fourth choice.
- L4, fixed. The record holds one SHA-256 for each packed file, and `place` compares them all and refuses a file it does not name. A cut record, a `METADATA` with no version and a `WHEEL` with no tag are refusals in words, before anything is placed.
- L5, fixed. `README.md` and `LICENSE` are in the `push` paths of `test.yml`, and a test holds them there.
- L6, fixed without figures. The comment says what sets the time of a run, one worker for each virtual core and coverage on 3.13.

Twenty-two mutants were run against the changed tests, each restored from a copy, and each was red.

## Verdict

Does not land yet: H1, two Postgres legs are red on four workers and decision 9 keeps them only when green; M1 to M3 close by a lock in the tests' role helpers, three assertions on the workflow, and a test of the installer's proofs, or by a confirmed reason in the Disposition.

2026-12-25, re-read on `61fe2100`: Lands. H1 and the three Mediums are closed, and what is left is one Low.

## Re-read

Made on 2026-12-25 over `9abdd5ea..61fe2100`, 2 commits, with the tree clean at the tip. The mutants and the installs ran in scratch clones at `61fe2100`; the installs used the library built in the first pass, packed again under the new digest, since no Rust source changed. The whole suite was not run.

### Each answer against the code

- H1, confirmed closed, EXECUTED. The `Conformance suite` step is the same as on `origin/dev`: `-n 0`, and no comment on workers. The spec states decision 9 as not kept, with the two failed jobs and three conditions for its return. On `61fe2100` all six Postgres legs are green on one process.
- M1, confirmed as answered, READ. With one process in each leg no two tests share a server, so the finding is not reachable in CI. The second condition in the spec names both locks, their places and the repro. The third says why `xdist_group` does nothing.
- M2, confirmed closed, EXECUTED. The six survivors named in it are now red: `PROFILE` always quick, `extension-kept` removed, the compiler out of the key, the misspelt variable, the deleted `cargo clean`, and the digest taken after the build.
- M3, confirmed closed, EXECUTED. Each of the four proofs replaced by `if False` turns exactly its own case of `test_the_install_proves_what_the_environment_imports` red.
- L1, L2 and L3, confirmed, READ. The text stands in `scripts/ci.sh`, `context/standards/tooling.md`, the comment of the job `shell`, the spec's departures and its fourth choice, and it is true of the workflows.
- L4, confirmed closed, EXECUTED. An altered `entry_points.txt`, cut `Requires-Dist` lines, a cut `built.json` and a `METADATA` with no version each end with exit 1 and a refusal in words. So does a `METADATA` with no version whose record was made to match, a cut library, and a file the record does not name. The library already in place was untouched in each.
- L5, confirmed closed, EXECUTED for the pin and READ for the effect. `README.md` and `LICENSE` are in the `push` paths of `test.yml`, and removing `README.md` turns a test red.
- L6, confirmed, READ. The comment gives no figure that can go stale.

### New finding

- L7 (Contract, decay; `minor`). Two sentences no longer hold. The spec's opening says "no workflow has been run" and its "Not checked" says "No workflow was run", while "As built: stage 1" cites the first run. The comment at `.github/workflows/test-dialects.yml:55` says the slowest leg takes about 17 minutes, and Postgres 19 took 22 on `61fe2100`; the limit of 40 still holds it. Fix text for the spec: "Its times are predictions, made before any workflow was run." Fix text for the comment: "the slowest leg takes about 22 minutes."

### The new code under the lenses

- Contract: the docstrings of `place`, `_files`, `_read_record` and `_field` say what the code does. The two fields are read before anything is placed, as the comment says.
- Scale: nothing grows but the number of packed files, six today.
- Tests: 21 mutants, all red (EXECUTED): fourteen of the first pass, and seven new ones on the comparison of files, the unnamed file, the two early reads, the shape of the record, the README path and the code units. The 56 tests of the file pass on the clean tip.
- Ownership: the reading of the record and of a header each have one helper. Layer map and size are as in the first pass, since no module of `src/vfs` and neither lint file is touched.
- Adversarial: a record whose `files` is a list still ends in a traceback, with exit 1 and nothing placed. Only `pack` writes that file and a cut one is refused, so it is no finding.
- Security, on `scripts/built_extension.py`: `rejected`, a record that names a path outside its folder. The names in `files` are only read and hashed, and the library is written under its base name alone. `rejected`, a weaker trust root: the record still comes from the same run's artifact as the files, and now binds all of them. No `confirmed` and no `needs_validation` record.

### CI's second run

EXECUTED: head `61fe2100`, created 2026-12-25 at 03:27:01, read until 03:59. Every library cache missed, as the spec says it must, since the script is an input. A cache hit has therefore still not been seen.

| Leg | `Tests` or `Conformance suite` step | Result |
|---|---|---|
| Postgres 15 | 896 s | 1,739 passed |
| Postgres 16 | 951 s | 1,739 passed |
| Postgres 17 | 963 s | 1,739 passed |
| Postgres 18 | 1,172 s | 1,739 passed |
| Postgres 19 | 1,299 s | 1,739 passed |
| Postgres 19, psycopg | 449 s | 1,154 passed, 11 skipped |
| `test (3.11)` | 1,119 s | 17,472 passed, 32 skipped |
| `test (3.12)` | about 1,680 s | 17,472 passed, 32 skipped |
| `test (3.13)` | 1,087 s | 17,484 passed, 20 skipped, 100% coverage |
| `test (3.14)` | about 1,720 s | 17,475 passed, 29 skipped |
| `test (3.15)` | 1,327 s | 17,475 passed, 29 skipped |

The jobs `quick`, `shell`, `lint`, `check`, both `engines` and every `extension` build passed. No check of the run is red. Decision 8 still needs its three runs of each setting.

L7 was closed after the re-read: the comment at `.github/workflows/test-dialects.yml:54` gives the 15 to 22 minutes the second run measured, and the spec's "Not checked" says the workflows have since run twice and names what is still unseen. The two runs' times are in the spec under "What the first two runs measured".
