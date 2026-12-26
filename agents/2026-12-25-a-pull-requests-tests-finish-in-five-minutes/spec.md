# A pull request's tests finish in five minutes

A draft, written on 2026-12-25. It is not reviewed. Stage 1 is built but for its decision 9, and its section stands near the end; stage 2 is not; of stage 3, decisions 20 and 22 are, and their section follows stage 1's. It was checked against `dev` at `0b0dbfda`. It serves no roadmap story; it changes how the project is checked and not what vfs does. It rests on [study 01](studies/01-the-suite-is-an-hour-of-processor-work-run-by-two-workers-on-one-machine.md), whose figures it cites by section, and stage 3 rests on [study 02](studies/02-cheaper-tests-halve-the-postgres-legs-and-save-a-seventh-of-the-python-legs.md). Its times are predictions, since no workflow has been run.

## The outcome wanted

- A push to a pull request that changes no Rust has every check answered within five minutes at the median. The time runs from the creation of the workflow runs to the end of the last check, with no wait in the queue.
- A push that changes Rust is answered within about six minutes at the median.
- Lint, format and types answer in about half a minute.
- The 100% coverage gate holds as it does today, over the whole suite.
- Each supported Python and Postgres version is still tested before a release, and on every push to `dev`.
- It is seen in the run history: `spikes/01/run_history.py` and `pushes.py` print the median and the 90th percentile.

## Builds on

- The workflows as they stand on `dev`: `test.yml`, `test-dialects.yml`, `lint.yml` and `docs-site.yml`.
- The rule that a run on `dev` is stopped by a newer push there, and that a red `dev` is fixed by a follow-up pull request ([how we work](../../documentation/maintainers/how-we-work.md)).
- `tests/support/shared_builds.py`, which shares one heavy world between the workers of one machine.
- It waits for no other work.

## Terms

- **Shard:** one job that runs a planned part of the suite.
- **Leg:** the suite on one Python version, or the engine tests on one Postgres version.
- **The extension:** the compiled Rust library, `src/vfs/_native.abi3.so`. One build serves every Python version on a platform.
- **Worker-second:** one second of one pytest worker.

## What the code does today

- Five Python legs each run the whole suite on one runner (`.github/workflows/test.yml:52`). The slowest leg sets the time: 50 minutes at the median from push to last job (study 01, section 1).
- `-n auto` starts two workers on a runner of four virtual cores (`pyproject.toml:173`; study 01, section 2).
- Six Postgres legs each run one process, `-n 0` (`.github/workflows/test-dialects.yml`).
- 14 jobs each build the extension from nothing, 3.5 minutes on Linux, 5 on macOS and 11 on Windows.
- A newer push to a pull request does not stop the older run (`.github/workflows/test.yml:24`). That cost 23% of all job-minutes in two weeks.

## The problem

The suite is about 4,200 seconds of processor work. Two workers need over half an hour for it, whatever order it runs in. A pull request is pushed 15 times a day, and each push waits for the slowest of 15 jobs. The answer to a one-line fix comes most of an hour later, and the first red answer comes 28 minutes after the push at the median.

One machine cannot fix this at no cost. Four workers in theory need 19 minutes. The work has to be spread over machines, and the account runs at most 40 jobs at once. Five Python legs of 14 shards are 70 jobs. So the plan has to say which legs a pull request runs.

## Decisions

The work lands in three stages. Each is one pull request, is useful alone, and is measured before the next begins.

### Stage 1: stop the waste

1. **A newer push to a pull request cancels the older run.** The concurrency group of a pull request becomes the workflow and the pull request's number. Reason: 99 of 211 runs were overtaken. Precedent: CPython, Django, ruff, polars and Home Assistant do so. It departs from the comment in `test.yml` that no pull-request run is cancelled, and that comment is rewritten.
2. **One job for each platform makes the extension, and every other job takes it.** The new reusable workflow is `.github/workflows/extension.yml`. It restores the library from the cache by its key, builds it on a miss, and passes it on as an artifact. Reason: the build is the same 14 times.
3. **The key names every input.** It holds the platform, the compiler's version, the build profile, and the hash of `crates/**`, `Cargo.toml`, `Cargo.lock` and `pyproject.toml`. There is no fallback key. Reason: a stale library would pass tests for code that is not there.
4. **A miss builds over cargo's cache.** The registry and the target folder are kept by the hash of `Cargo.lock`, and are saved on `dev` alone. Reason: a cache made on `dev` serves each pull request, and one made on a pull request serves none but itself. Precedent: ruff and uv save theirs from `main` alone.
5. **CI builds the extension with link-time optimisation off and 16 code units.** The two values are environment variables of the workflow, and `Cargo.toml` keeps the released profile. Reason: one changed line of the core costs 8 s and not 134 s, and 2,323 tests took the same time on both builds. The push to `dev` builds the released profile and runs the suite on it, so the shipped form is still tested.
6. **The shell crate's own tests use LTO off and one code unit.** Reason: with 16 units a test overflows its stack, and with one the build and tests take 136 s against 388 s.
7. **`scripts/install_built.sh` installs without a build.** It runs `uv sync --no-install-project`, puts the library in `src/vfs/`, and puts the package's metadata and path file in the environment from the artifact. It then imports `vfs` and checks the version, and fails if either is wrong.
8. **The suite runs one worker for each virtual core.** CI passes `-n logical`. `pyproject.toml` keeps `-n auto`, since a laptop is used for other work. The change is kept only if three runs of each show a shorter `Tests` step.
9. **The Postgres legs run four workers.** `-n 4` replaces `-n 0`. It is kept only if six runs in a row are green. A test that reads server-wide state and fails beside another is put in one `xdist_group`, and is not skipped. Not kept in stage 1: "As built: stage 1" gives the reason and the three conditions.
10. **One quick job holds lint, format and types.** Reason: all three passed in a checkout with no extension at all, in 3.5 s together, since the type checker reads `src/vfs/_native.pyi`. The five Python legs stop repeating lint and format. The document tests under `tests/lint` import `vfs`, so their job takes the artifact.

### Stage 2: split what a pull request runs

11. **A pull request runs the suite on Python 3.13 alone, in 14 shards, with coverage.** The other four versions run on the push to `dev`. Reason: 67 of 95 red runs in two weeks were red on 3.13. The other 28 would be seen after the merge, and stage 3 brings most of them back.
12. **A pull request runs Postgres 15, 19 and 19 on psycopg, in three, three and two shards.** Versions 16, 17 and 18 run on the push to `dev`. Reason: the oldest and the newest server see 31 of 38 red runs, and the second driver two more.
13. **The split is planned from recorded durations.** `tests/durations.json` names each unit and its seconds. A unit is a file. A file that holds over a twentieth of the suite is split by class, and a class by function. The largest unit goes first, each to the emptiest shard. A unit the file does not name takes the median. Precedent: Home Assistant plans its groups with a script.
14. **`scripts/shards.py` owns the plan.** `plan <count> <index>` prints the pytest arguments of one shard. `record <reports>` writes the durations file. `check` collects the suite and fails when a test is in no shard or in two.
15. **Tests that read one shared world stay in one shard.** Each carries the new marker `shared_world("<name>")`, and the tests of one name are one unit, across files. There are two such worlds today: the plan store and the scope worlds. Reason: each shard would build the world again, and the plan store alone takes 47 s.
16. **Coverage is joined, and the gate runs once.** Each shard uploads its data file with `--cov-fail-under=0`. The job `coverage` runs `coverage combine` and then the 100% gate, and uploads the report. It fails when a shard's file is missing. Reason: two joined halves covered every line of the joint run.
17. **One last job answers for the matrix.** `checks` needs every other job and fails unless each one passed or was skipped by its path rule. Reason: a required check then has one name that a new shard does not change.
18. **The jobs of the shell crate and the two other platforms run on a pull request only when their inputs change.** The inputs are `crates/**`, the Cargo files, `src/vfs/shell/**`, `src/vfs/grammar.py`, their tests and the workflows. They always run on `dev`.
19. **The push to `dev` runs everything, in shards too.** It has the five Python versions, the five Postgres versions and psycopg. Python 3.13 takes 12 shards, each other version 3, and each Postgres leg one job. With the nine other jobs that is 39 at once, under the limit of 40. It is not held to five minutes.

### Stage 3: make the tests cheaper, and take a leg back

Decisions 20 to 22 were rewritten on 2026-12-25 after study 02. They wait for nothing in stage 2, and may land before it. They keep every test and every assertion. The trial patches are in [spikes/02](spikes/02/README.md), and a whole run with them was green on SQLite, on Postgres 19 and on psycopg.

20. **The harness stops paying for the same thing in every test.** The levers are in the order of saving for effort. The predicted steps are for the levers down to that row, from a `Tests` step of 1,300 s and a Postgres step of 1,000 s. They are arithmetic from shares measured on slices, scaled so that the last row is the whole as measured.

| | Lever | Where | `Tests` step after it | Postgres step after it |
|---|---|---|---|---|
| a | The Postgres job reaches the server by the container's own address, and not by the published port | `test-dialects.yml` | 1,300 s | 840 s |
| b | Four files seed their worlds in batches: `tests/shell/test_programs.py`, `tests/shell/test_host.py`, `tests/mcp/test_reply.py` and `tests/storage/database/test_judgement_answers.py`. The last also runs its cases once for its two tests | those files | about 1,230 s | 840 s |
| c | What collection made is set aside from the garbage collector, and full passes are made rarer | `tests/conftest.py` | about 1,190 s | about 760 s |
| d | A dropped schema's name is used again, and one kept connection makes and drops schemas | `tests/support/server_schemas.py` | about 1,190 s | about 660 s |
| e | The tables are compiled once a process and sent as recorded text after that | `tests/support/replayed_tables.py` | about 1,130 s | about 550 s |
| f | The engines of a process share one cache of compiled statements | `tests/support/shared_statements.py` | 1,065 to 1,160 s | about 540 s |

21. **A seeded SQLite world is built once and copied** where a fixture makes it for each test. `tests/support/seeded_worlds.py` builds a closed file through `build_once`, and each test copies it. Reason: a copied world costs 48 ms, single writes 584 ms and one batch 175 ms. It comes after decision 20, which takes most of the same time, and it is kept only if it saves over the batches.
22. **The two tests that wait 20 s name the wait they mean.** They set `TOOLS_START_WAIT_MS` as `tests/base/test_bin_entries.py` does, and still assert the same answer. Reason: the wait is the first call's wait for the tools' entries. The product ends it at 1 s, and the suite lifts it to infinity. The two take 5.6 s and not 41 s.
23. **Python 3.14 joins the pull request in 12 shards, and 3.13 drops to 12.** Reason: 3.13 and 3.14 see 87 of 95 red runs.

## Cost

| | Push to last check | Jobs at once | Job-minutes a push | Money |
|---|---|---|---|---|
| Today | 50 min | 15 | 340 | none |
| Stage 1 | about 30 min | 17 | about 230 | none |
| Stage 2 | 4.6 min median, 5.6 at the 90th percentile | 29 | about 95 | none |
| Stage 1 and decisions 20 to 22, no shards and no leg moved | 26 to 28 min | 17 | about 170 | none |
| Stage 3 | about 4.1 min median, 5.1 at the 90th percentile | 39 | about 115 | none |

- **Cheaper tests alone save 3 to 5 minutes of the wait.** The slowest Python leg sets it: 1,783 s in the third run becomes 1,460 to 1,590 s. The Postgres legs fall by almost half, and that shows in the wait only when the Python legs are split.
- **What is left for the shards** is the way from about 27 minutes to under five. With decision 20 the 3.13 leg needs 12 or 13 shards for the time that 14 gave, and the three Postgres legs need 8 shards of one process each and not 15.
- **The month.** At 490 pushes a month, one in twelve of them to `dev`, stage 2 is about 52,000 job-minutes against 125,000.
- **The queue.** Two pushes at once share 40 slots. In stage 2 the second waits up to about four minutes for some of its shards, and in stage 3 for nearly all of them.
- **The cache.** One library is 19 MB compressed and one Linux target folder about 350 MB, against a free limit of 10 GB.
- **The risk in stage 2** is the Postgres shards. If four workers do no more than one, the legs need 15 shards and not 8, and a pull request takes 36 slots.
- **The Postgres figures of stages 2 and 3 rest on four workers,** which stage 1 did not keep. The gain is now measured: the step took 438 to 647 s on four workers, against about 1,000 s on one, so between 1.5 and 2.4 times the speed. It may be counted only once the three conditions under "As built: stage 1" hold. Until then the legs need the 15 shards, or 8 once decision 20 is built.

## Left as it is

- `scripts/ci.sh` runs the whole gate on one machine. The local gate keeps its meaning, and does not build in the CI profile.
- `sys.monitoring` stays the coverage core. Its cost is within the noise.
- No test is chosen by what a change touches. The coverage gate needs the whole suite, and no tool follows a change through the Rust library or through SQL.
- No test is dropped and no test's assertion changes.

## Tests

- `tests/test_shards.py::test_every_test_is_in_one_shard` collects the suite and compares the union of the shards with it, for counts of 1, 8 and 14.
- `tests/test_shards.py::test_a_file_with_no_recorded_time_is_still_run` plans over a unit the durations file does not name.
- `tests/test_shards.py::test_the_tests_of_one_shared_world_are_in_one_shard` plans over two files that carry one world's name.
- `tests/test_shards.py::test_no_shard_is_much_fuller_than_the_mean` holds the fullest of 14 shards to 1.2 times the mean of the recorded seconds. It reads the file and no clock.
- `tests/test_shards.py::test_the_workflow_names_as_many_shards_as_it_plans` reads `test.yml` and compares its matrix with the count it passes.
- `tests/test_shards.py::test_the_extension_key_names_every_input` reads `extension.yml` and checks each path of decision 3.
- `tests/test_seeded_worlds.py::test_two_copies_do_not_share_a_write` writes in one copy and reads the other.
- `tests/support/test_replayed_tables.py::test_replayed_tables_are_the_tables_sqlalchemy_makes` makes the tables both ways on each engine and compares the two catalogs, for each family of tables. It guards an old text sent for a new shape.
- `tests/support/test_shared_statements.py::test_engines_whose_facts_differ_share_no_statement` compiles one statement on two engines that differ in one budget, and counts two entries.
- Each stage's pull request states the median and the longest of its own runs, read with `run_history.py`.

## Scope

In: `.github/workflows/test.yml`, `test-dialects.yml`, `lint.yml`, the new `extension.yml`, `scripts/shards.py`, `scripts/install_built.sh`, the markers of `pyproject.toml`, `tests/durations.json`, `tests/test_shards.py`, `tests/support/seeded_worlds.py`, `replayed_tables.py`, `shared_statements.py` and `server_schemas.py`, `tests/conftest.py`, and the test files of decisions 20 and 22.

Out:

- Compiling the tables' statements once in the product, which would take about 100 ms from the first use of each file system. It changes `src/` and helps applications too, so it is work of its own. Decision 20 does it for the tests alone.
- Adding many tools at once, and building the statement of `ls` on Postgres once. Both change `src/` (study 02, section 7).
- Larger or third-party runners. See the choices below.
- `publish.yml` and the release's wheels.

## What the docs must say

- `AGENTS.md`, "Tooling": which legs a pull request runs and which run on `dev`, and that the workflows take about five minutes and not twenty.
- `context/standards/testing.md`, "Engine legs are reentrant": the number of workers and the versions of a pull request.
- [How we work](../../documentation/maintainers/how-we-work.md): a red leg on `dev` that a pull request did not run is fixed before the next merge.

## Earlier decisions this reverses

- A run on a pull request is never cancelled (`.github/workflows/test.yml:24`).
- Every Python version runs on every pull request (`AGENTS.md`, "Tooling").
- Every supported Postgres version runs on every pull request (`AGENTS.md`, "Tooling").

## Not checked

- No workflow was run when the plan was written, and every time in Cost is arithmetic over measured parts. Stage 1 has since run twice on pull request 152, and its times are under "As built: stage 1". No run has yet found a kept library, and none has run on `dev`.
- The gain of four workers on a hosted runner was not measured for the suite when the plan was written. For Postgres it has been measured since, under "As built: stage 1".
- The levers of decision 20 have not run in CI, nor on Python 3.14 and 3.15 or on Postgres 15 to 18.
- The sizes and times of the Windows and macOS caches were not measured.
- The unit that holds the plan store's tests was not timed as a unit. In the recording its build is the longest single test, at 47 s.

## Choices to confirm

1. **Which Python legs a pull request runs.** Options: 3.13 alone, 3.13 and 3.14, or all five. Taken: 3.13 alone in stage 2, and 3.14 back in stage 3. All five would need 70 jobs, and two waves of the 40-job limit, about 8 to 9 minutes. The price is that about 28 red runs in two weeks move to `dev`.
2. **Which Postgres legs a pull request runs.** Options: 19 alone, 15 and 19 with psycopg, or all six. Taken: 15, 19 and psycopg. 19 alone would miss 15 of 38 red runs.
3. **Whether `dev` may be red for a few minutes after a merge.** AGENTS.md holds `dev` green. Taken: yes, with the fix as the next merge. The strict reading keeps every leg on the pull request, and then five minutes is not reached at no cost.
4. **Whether to require a check before a merge.** Nothing is required today. Taken: require `checks` alone on `dev`, once stage 2 has run for a week. Until `checks` exists, a required check must include `extension / build`, since the jobs that need it are skipped when it fails. It is a setting of the repository and is changed by its owner.
5. **Whether to spend money.** Options: none; an organization on the Team plan with 60 jobs at once; or 64-core runners there. Taken: none. A 64-core machine for each of five Python legs is about $3.24 a push and $1,600 a month, and gives about the same time as the shards. It would buy choices 1 and 3 back.
6. **Whether a slow tail is acceptable.** The 90th percentile of stage 2 is 5.6 minutes. Taken: yes. More shards would shorten it, and leave less room for a second push.

## As built: stage 1

Built on 2026-12-25 over `dev` at `0b0dbfda`, and changed after [its code review](reviews/2026-12-25-code-review-stage-1.md). The review holds the figures of the first run of pull request 152, on `9abdd5ea`. Every check that ran on a pull request before still runs on it.

### What each decision became

1. **Cancelling.** The four workflows that run on a pull request share one concurrency group: the workflow and the pull request's number. A push to `dev` keeps its group, and a push to `main` or a run by hand has a group of its own.
2. **One build for each platform.** `.github/workflows/extension.yml` is called by `test.yml`, `lint.yml` and `test-dialects.yml`, and passes on the artifact `extension-<platform>`. `test.yml` calls it once for Linux, and once more for macOS and Windows together.
3. **The key.** `scripts/built_extension.py inputs` prints one digest over the name and the bytes of each input. The key adds the platform, the image, the compiler and the profile. There is no fallback key.
4. **Cargo's cache.** A miss restores the registry and the target folder by the platform, the image, the compiler, the profile and `Cargo.lock`. Only a push to `dev` saves it.
5. **The quick profile.** The workflow sets the two environment variables for a pull request. A push to `dev` or `main`, or a run by hand, builds the released profile and tests it. The job `extension-kept` makes the quick build beside it on `dev`, so that a pull request finds both caches.
6. **The shell crate's profile** is two environment variables of the job `shell`.
7. **`scripts/install_built.sh`** syncs the dependencies without the project, and hands over to `scripts/built_extension.py install`. That refuses other inputs, a missing or an unnamed file, a file that is not the one recorded, and a cut record. It then installs an editable wheel of the metadata, and a fresh interpreter proves the version, the library's path and the protocol.
8. **`-n logical`** is one line of the `Tests` step in `test.yml`. Deleting it goes back to `-n auto`.
9. **Not kept: the Postgres legs run one process, `-n 0`, as on `dev`.** The first run had four workers, and two of its six legs were red, `conformance (postgres 15)` (job 159862187150) and `conformance (postgres 19)` (job 159862187174). Both failed one test, on eight first makes of a session folder. Six green runs in a row were the condition.
10. **The job `quick`** runs lint, format and types with no extension, and the five Python legs no longer do. It starts at once, and no job waits for it.

### Departures

- **A script in Python holds the logic of decisions 3 and 7.** The spec names `install_built.sh` alone. One digest read by both the key and the installer cannot disagree with itself, and one file works on three platforms.
- **The digest names more than the spec does:** `README.md` and `LICENSE`, which are in the metadata, the workflow and the script themselves, and `.cargo` and `rust-toolchain.toml`, which do not exist yet. A change to the README is therefore a miss, and a push to `dev` that changes either file runs `test.yml`, so that `dev` keeps a library for the new digest.
- **The version of maturin and of the C compiler is not in the key.** Maturin is resolved when the wheel is built, and the C compiler comes with the image, which is named by its family. Neither can make a library from other code.
- **A miss always rebuilds the three crates of this repository.** The workflow cleans them first, because cargo judges a source by its date. It costs nothing: a fresh checkout has new dates anyway.
- **The wheel is built with `uv build --wheel`,** and not by a sync. It is the form that ships.
- **Linux is built once in each workflow, not once a push.** An artifact is taken from the same run alone, so on a miss `test.yml`, `lint.yml` and `test-dialects.yml` each build it.
- **`lint.yml` and `test-dialects.yml` also run when the install scripts or `extension.yml` change,** and `test.yml` when the scripts do.
- **The key's test is in `tests/scripts/test_built_extension.py`,** since `tests/test_shards.py` belongs to stage 2.
- **`test-dialects.yml` and `test.yml` now hold `permissions: contents: read`.** They named none, and so took the repository's default.
- **No workflow tests the shell crate natively in its released profile.** `scripts/ci.sh` does, and the released module is tested inside the extension on `dev`.
- **Two tests in `tests/scripts/test_check_release_tag.py`** read the job `conformance` by its name, because the workflow now has two jobs.

### What brings four Postgres workers back

Three conditions, all of them:

1. **The race of the first makes is closed.** A first make can spend its retries on its rivals' seals of the same root, and a loaded server makes that common. The draft is [a first make answers while rivals seal the same root](../2026-12-25-a-first-make-answers-while-rivals-seal-the-same-root/spec.md).
2. **The tests take turns at what the whole server shares.** A schema of its own does not keep a test from the others' roles and database grants. `public_connect_revoked` in `tests/support/server_schemas.py` withdraws `CONNECT` from everyone and gives it back, and three tests use it: two in `tests/storage/database/test_engine.py` and one in `tests/kernel_store/test_store.py`. They passed with one process and failed with four workers in 6 runs of 6 on Postgres 16. `server_role` also grants and drops on the one `pg_database` row, and four clients drew "tuple concurrently updated" 95 times in 3,200 statements. Two server-wide advisory locks close both. One is held by `public_connect_revoked` for the whole of its block. The other is held for one statement around each `GRANT` or `REVOKE` on the database and each `DROP OWNED`, in `server_schemas.py` and in the role helpers of `tests/kernel_store/test_store.py` and `test_behind.py`. The three tests must then pass ten times in a row with `-n 4`.
3. **The remedy of decision 9 is replaced or made to work.** `xdist_group` does nothing under the `--dist worksteal` of `pyproject.toml`: pytest-xdist reads the group under `loadgroup` alone.

The gain waiting there is 438 to 647 s for the step on asyncpg against about 1,000 s, and 193 s against 469 s on psycopg. Six green runs in a row are still asked for after the three.

### What was left

- A newer push to `dev` still cancels the older run there, as [how we work](../../documentation/maintainers/how-we-work.md) says.
- The `test` job on 3.13 still gives the coverage service's token to its upload step, as before. A pull request from a fork gets no token. The job `coverage` of decision 16 is where the upload leaves the job that runs a pull request's code.

### What was checked here

- **Workflows:** all seven parse, and actionlint 1.7.12 reports nothing. It ran without shellcheck.
- **The build:** 160 s from nothing with the quick profile, and 36 s over a kept target folder in a fresh checkout at the same path. The second compiled the three crates of this repository and nothing else. `Cargo.toml` and `Cargo.lock` were unchanged.
- **The install:** 3 s in a second checkout with no target folder and a warm `uv` cache. 1,104 tests then passed on the quick library in 78 s with `-n logical`: the native, grammar, shell host, shell budget, command line, package, script, lint and documentation tests.
- **Python 3.11:** the same library installed there. 266 tests passed and two plan tests failed, on a system interpreter whose SQLite is 3.45.1. The same two fail there on the released library, and pass on 3.13.
- **Refusals:** another commit's inputs, a missing library and a cut library each stopped the install with the older library still in place. A changed protocol number stopped it at the import.
- **The shell crate:** 368 tests passed with link-time optimisation off and one unit, in 117 s with the build. The corpus score is 3,495 of 3,533.
- **The quick job's three checks** passed in 3 s in a checkout with no extension.
- **The new tests:** 56. Each of 41 changes to the script or a workflow, 22 of them after the code review, turned at least one red.
- **The gate's quick parts:** ruff, the format check and ty are at zero, and 320 tests of `tests/lint`, `tests/documentation`, `tests/scripts`, `test_package.py` and `test_suite_guards.py` pass.

macOS, Windows, the caches, the artifacts and Postgres with four workers were not tried here; the first run in CI tried all but a cache hit. The whole suite was not run.

### What the first runs must measure

The first run of the pull request misses every cache. A later push that changes no input of the extension finds the library that run kept, and is the one to judge by. A miss over cargo's cache is seen only after a merge, on the first pull request that changes Rust.

| Job | Step or figure | Before, median | Predicted |
|---|---|---|---|
| `extension / build`, Linux | whole job, hit | none | 20 s |
| `extension / build`, Linux | whole job, miss from nothing | 210 s | about 2.5 min |
| `extension-engines`, macOS and Windows | whole job, miss from nothing | 320 s and 660 s, with the sync | about 3 and 6 min, by Linux's ratio |
| `quick` | whole job | none | about 30 s |
| `test (3.11)` to `test (3.15)` | dependencies and the extension | 211 to 215 s | under 15 s |
| `test (3.13)` | `Tests`, `-n logical` | 1,931 s | 1,380 to 1,610 s |
| The other `test` legs | `Tests`, `-n logical` | 1,924 to 2,109 s | 1,370 to 1,760 s |
| `conformance (postgres 15)` to `(postgres 19)` | `Conformance suite`, `-n 0` | 1,000 to 1,047 s | unchanged |
| `conformance (postgres 19, psycopg)` | `Conformance suite`, `-n 0` | 469 s | unchanged |
| `engines (macos-latest)` | whole job | 390 s | about 75 s |
| `engines (windows-latest)` | whole job | 746 s | about 100 s |
| `shell` | whole job | 414 s | about 200 s |
| `lint` | whole job, after the extension | 242 s | about 45 s |
| `check` | whole job | 122 s | unchanged |
| The push | creation to the last check | 50 min | about 30 min |
| The push | job-minutes | 340 | about 230, and up to 45 more with the Postgres legs on one process |

`-n logical` is kept if three runs of each setting show a shorter `Tests` step. The scripts changed after the review, so the next push has a new digest and misses the library once more; the push after it is the first that can hit.

### What the first two runs measured

Both runs are of pull request 152 and both missed every cache: the first on `9abdd5ea`, the second on `61fe2100`, whose scripts changed the digest. No run has yet found a kept library.

| Job | Step or figure | Predicted | First run | Second run |
|---|---|---|---|---|
| `extension / build`, Linux | whole job, miss from nothing | about 150 s | 140 to 169 s | 166 to 195 s |
| `extension-engines`, macOS | whole job, miss from nothing | about 180 s | 269 s | 272 s |
| `extension-engines`, Windows | whole job, miss from nothing | about 360 s | 330 s | 258 s |
| `quick` | whole job | about 30 s | 14 s | 18 s |
| `test` legs | dependencies and the extension | under 15 s | 6 to 8 s | not read |
| `test (3.13)` | `Tests`, `-n logical`, with coverage | 1,380 to 1,610 s | 1,361 s | 1,087 s |
| `test (3.11)` | `Tests`, `-n logical` | 1,370 to 1,760 s | cancelled past 28 min | 1,119 s |
| `test (3.12)` | `Tests`, `-n logical` | 1,370 to 1,760 s | cancelled past 28 min | 1,681 s |
| `test (3.14)` | `Tests`, `-n logical` | 1,370 to 1,760 s | 1,002 s | 1,721 s |
| `test (3.15)` | `Tests`, `-n logical` | 1,370 to 1,760 s | 1,260 s | 1,327 s |
| `conformance`, Postgres 15 to 19 | whole job | about 17 min on one process | 481 to about 700 s on four workers, two legs red | 931 to 1,339 s on one process, all green |
| `conformance (postgres 19, psycopg)` | whole job | unchanged | 224 s on four workers | 489 s on one process |
| `engines (macos-latest)` | whole job | about 75 s | 110 s | 137 s |
| `engines (windows-latest)` | whole job | about 100 s | 137 s | 109 s |
| `shell` | whole job | about 200 s | 178 s | 189 s |
| `lint` | whole job | about 45 s | 35 s | 36 s |
| `check` | whole job | unchanged, 122 s | 82 s | 123 s |
| The push | creation to the last check | about 30 min | not read, two legs cancelled | 32.4 min |
| The push | job-minutes | about 230, and up to 45 more | not read | 246 |

- The second run was green on all 22 jobs. `test (3.13)` passed 17,467 tests at 100% coverage in the first run.
- The wait fell from a median of 50.9 minutes to 32.4 on a run that built the extension from nothing. A run that finds the library starts its tests about 2.5 minutes sooner.
- One Python leg differs from run to run by more than the legs differ from each other: `test (3.14)` took 1,002 s and then 1,721 s on the same tests. The slowest leg of five sets the wait, so the wait is the tail of that spread and not its middle.
- Every `Tests` step read, eight of eight, was shorter than the 1,924 to 2,109 s of before. `-n logical` is kept; a third run is still owed by the rule above.
- The first push cancelled nothing; the second cancelled the first run's two unfinished legs, as decision 1 intends.

### The third run, which found the library

The third run is of `40492304`, which changed a comment and two documents and no input of the extension. It was green on all 22 jobs.

| Figure | Predicted | Third run |
|---|---|---|
| `extension / build`, Linux, hit | 20 s | 13 to 16 s |
| `extension-engines`, macOS and Windows, hit | not predicted | 22 s and 29 s |
| First `test` leg started after the push | not predicted | 22 s |
| `Tests`, 3.11 to 3.15 | 1,370 to 1,760 s | 1,531, 1,290, 1,783, 1,350 and 1,250 s |
| `conformance`, Postgres 15 to 19, whole job on one process | about 17 min | 1,000 to 1,365 s |
| `conformance (postgres 19, psycopg)`, whole job | unchanged | 471 s |
| `engines`, macOS and Windows | about 75 s and 100 s | 120 s and 134 s |
| `shell`, `lint`, `quick`, `check` | about 200 s, 45 s, 30 s, 122 s | 146 s, 26 s, 21 s, 131 s |
| The push, creation to the last check | about 30 min | 30.9 min |
| The push, job-minutes | about 230, and up to 45 more | 235 |

- The kept library was found on all three platforms, and every job that takes it ran its tests on it.
- Finding the library moved the start of the tests about 2.5 minutes earlier and the end of the run 1.5 minutes earlier: the slowest leg this time was `test (3.13)` at 1,783 s, which had taken 1,361 s and 1,087 s before.
- Across three runs the slowest Python leg took more than 28 minutes, 28.7 minutes and 29.7 minutes. The wait of stage 1 is therefore about 31 minutes, and it is set by the slowest of five runners and not by the build.
- `-n logical` has its three runs: of 13 `Tests` steps read, 13 were shorter than the 1,924 s that was the shortest median before. It is kept.

## As built: the cheaper tests

Decisions 20 and 22 of stage 3, built on 2026-12-26 ahead of stage 2, over `dev` at `0b0dbfda`. Decision 21 was measured and is not built. The shards of stage 2 and decision 23 wait. No test was removed, no assertion changed, and nothing under `src/` or `crates/`. One test beside the levers was steadied and one was added, as the last bullet of the next list says.

### What each lever became

- **a. The server's own address.** `scripts/postgres_url.sh <service> <driver>` prints the URL of the container's one IPv4 address, and `test-dialects.yml` hands it to the tests. With no container, or with no single address, it exits 1 and says so. There is no fallback to the published port. The port stays for a laptop: Docker Desktop on a Mac does not route to a container's address, so the `db_test` skill keeps it.
- **b. Batches.** The worlds of `test_host.py` and `test_programs.py` are written in one call each, and `test_reply.py`'s in one call for each round of versions, 40 in all. The answer cases of `test_judgement_answers.py` run once for its two tests.
- **c. The collector.** `tests/conftest.py` freezes what collection made and makes a full pass ten times rarer.
- **d. Schemas.** A dropped name is free again once the whole test that dropped it has ended, and never when its drop failed. One psycopg connection a process keeps makes and drops the schemas.
- **e. Recorded tables.** The first `create_all` of a `MetaData` is SQLAlchemy's own. Its text is kept on that `MetaData` with the shape it was made from, and a later one sends it in one trip.
- **f. One store of compiled statements.** It is given by SQLAlchemy's documented `compiled_cache` option, with the dialect's facts in the place of the dialect in each key.
- **Decision 22.** `test_a_mount_read_returns_while_the_store_writer_is_held` and `test_a_writer_that_never_landed_a_flush_is_not_seen` name a wait of 10 ms.
- **A count that raced the statistics pass,** `233cf7bf8`, which belongs to no lever. `test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows` failed on 3.14 in CI's first run. It counted SQLite's steps while the product's background pass for planner statistics had or had not landed. On the SQLite of that job the plan chosen from statistics costs a fixed 205 steps more, the same at 1,000 and at 8,000 deleted rows, and the bound is 200. One run in ten landed the pass on the unchanged tree with no plugin loaded, and the code review found the same failure on another branch on 2026-12-19. The test now counts with no statistics. A new test, `test_with_planner_statistics_twice_the_deleted_rows_cost_the_listing_no_more`, waits for the pass, asserts that it landed where the engine runs one, and compares two worlds that both hold deleted rows.

### Departures

- **No private attribute of the engine is set in lever f.** The trial replaced `Engine._compiled_cache`. The public option needs no guard for that name; the guards that remain are for the option being read at all, and for the form of the key.
- **Lever e has no opt-out.** The trial's fixture for tests that read their engine's statements is not needed: an engine that anything but vfs listens to gets SQLAlchemy's own road. So do a half-made store, a schema of a test's own, and a role that does not own the schema.
- **Lever e keeps its text by the family itself,** with its tables, columns, types, indexes, constraints, server defaults and DDL events compared on each call, and not by a schema name replaced in the text.
- **The cases of `test_judgement_answers.py` run in the test that first asks,** and not in a module's fixture, where the guards for plain transactions and unclosed storages would not watch them.
- **The guard tests are `tests/test_replayed_tables.py`, `tests/test_shared_statements.py` and `tests/test_server_schemas.py`,** beside `tests/test_shared_builds.py`, and not under `tests/support/`.
- **One test takes a fixture.** `test_ten_patterns_take_no_more_of_the_statement_cache_than_one` counts one engine's own cache, so its engine keeps one. Without the fixture it would compare nothing with nothing; with it, a change that keeps a statement for each pattern turns it red.
- **Decision 21 is not built.** On `test_programs.py`, a copied file for each test took 116 and 124 s of processor time against 128 and 136 s for the batches, and 142 and 137 s of wall time against 145 and 150 s. That is under 1% of a Python leg, and it would move those tests from the storage in memory to one in a file.

### What fails when a lever lets one test see another

Each was seen red on a lever broken on purpose, and stays.

| Lever | The lever broken | Red |
|---|---|---|
| c | nothing frozen; the pass not made rarer; no collection at all | the two tests in `test_suite_guards.py` |
| c | 20 leaks planted in the tests that watch for one | each of those tests |
| d | a name handed on undropped; a name free inside its own test; a name kept before its drop landed; a closed connection kept | all four in `test_server_schemas.py`, one of them reading the first test's row |
| e | the shape not compared, or without its columns, its indexes and constraints, or its events; one text for one table name; a statement lost; a listened engine or a half-made store replayed | all 26 in `test_replayed_tables.py`, the fourteen changed shapes and the three families among them |
| e | the owner of the schema not asked | `test_a_role_that_may_not_create_is_told_the_grant` |
| f | a dialect told by its class; statements told by their text or a table's name; the option not read; the key not checked, or a part of it left out | all 21 in `test_shared_statements.py`, the test of two schemas and the test of one more column among them |

`test_a_name_whose_drop_failed_is_never_given_again` was blind at first: it compared the names inside the block whose drop raises, and that error took the place of the assertion's. It compares them after the block now.

The first form of lever f shared nothing on Postgres. asyncpg's dialect holds the time of the last table made, and both drivers' hold closures of memoized methods, so each engine's facts were its own. The slices showed it: no compile was saved. Both are left out now, and `test_two_storages_in_use_have_equal_facts` compares two storages after use on every leg. In two files on Postgres the compiles fell from 1,416 to 686.

### What was measured here

One boot, four cores shared with two other builds, so the load moved between 2 and 11 and a wall time alone says little. Each row is the mean of the last two rounds, in which every tree ran in turn. Processor time is the tests' own, without the server's.

| Slice | Levers | Wall | Processor |
|---|---|---|---|
| Every ninth Postgres test, 194 passed | a, by the published port, one run | 244 s | 138 s |
| | a | 189 s | 128 s |
| | a to c | 160 s | 98 s |
| | a to d | 139 s | 95 s |
| | a to e | 145 s | 93 s |
| | all | 140 s | 89 s |
| Every ninth test of `tests/storage`, `tests/base`, `tests/kernel_store` and `test_sync.py` on SQLite, 905 passed, two workers | a and b | 197 s | 370 s |
| | a to c | 181 s | 334 s |
| | a to e | 167 s | 315 s |
| | all | 164 s | 311 s |
| The four files of lever b, 1,169 passed, two workers, one run | a | 374 s | 656 s |
| | a and b | 171 s | 328 s |
| The two tests of decision 22 | before and after | 43.8 s and 6.2 s | not read |

The port was compared with the address in one run under a changing load, 244 against 175 s in the runs next to each other. The study's own figure for the address is the better one. Levers e and f save little on Postgres: 2 to 6 s of processor time in 95.

The whole legs ran with every lever on Postgres 19, one process each, and were green.

| Leg | Study, before | Study, with the trial's patches | Here, as built |
|---|---|---|---|
| Postgres, asyncpg | 1,739 passed, 1,403 s | 1,739 passed, 756 s | 1,746 passed, 937 s |
| Postgres, psycopg | 1,154 passed, 11 skipped, 541 s | the same, 277 s | 1,158 passed, 11 skipped, 314 s |

The seven and the four more are the new tests. The figures here are of a loaded machine and the study's of a quieter one.

The SQLite tests of `tests/storage` and `tests/base` ran whole with every lever and two workers: 7,408 passed and 13 skipped in 936 s. They were not run whole before the levers here.

### What CI's two runs showed

The first run is of `90ad375aa` and the second of `233cf7bf8`. The first had one red test, answered by `233cf7bf8`; every job of the second that ran is green. Each figure is a step in seconds. "Before" is the range over the four runs of the base; for Postgres and psycopg it is the whole job, which is a little longer than the step.

| Step | Before | First run | Second run |
|---|---|---|---|
| `Tests`, 3.11 | 1,002 to 1,783, all five legs | 876 | 1,068 |
| `Tests`, 3.12 | | 849 | 1,010 |
| `Tests`, 3.13, with coverage | | 1,215 | 1,328 |
| `Tests`, 3.14 | | 1,378, one test red | 881 |
| `Tests`, 3.15 | | 1,302 | 1,064 |
| `Conformance suite`, Postgres 15 | 848 to 1,369, all five legs | 688 | 870 |
| `Conformance suite`, Postgres 16 | | 941 | 749 |
| `Conformance suite`, Postgres 17 | | 601 | 593 |
| `Conformance suite`, Postgres 18 | | 752 | 718 |
| `Conformance suite`, Postgres 19 | | 752 | 545 |
| `Conformance suite`, Postgres 19, psycopg | 471 to 603 | 322 | 357 |

| Prediction | By the study | By the runs here | First run | Second run | Held |
|---|---|---|---|---|---|
| The middle Python leg | 1,065 to 1,160 s | none | 1,215 s | 1,064 s | near it, once above and once at its low end |
| The slowest Python leg | 1,460 to 1,590 s | none | 1,378 s | 1,328 s | better than predicted |
| A Postgres leg, the middle of five | about 540 s | about 670 s | 752 s | 718 s | no, slower than both |
| psycopg | about 240 s | about 270 s | 322 s | 357 s | no, slower than both |
| The push, creation to the last check | 26 to 28 min | none | not read | 23.3 min | better than predicted |

- Every psycopg step and every slowest leg is below the range of before. Single Python and Postgres legs still fall inside it.
- Two runs show the direction and not the size. Identical tests on two runners have differed by up to 1.7 times, and here `test (3.14)` took 1,378 s and then 881 s. The Postgres prediction may have been too low, or the runners slow; two runs do not tell which.
- The counts are those predicted: 1,746 passed on each asyncpg leg, and 1,158 passed with 11 skipped on psycopg, in both runs.
- All six legs printed the container's own address, and the collector tests passed on 3.14 and 3.15.

### What the cheaper tests exposed

Three runs of the five Python legs on CI had three tests fail that had not failed in about fifty leg runs on the base. All three are races between an assertion and work the product does in the background. No fault of the product stands behind the hidden directory's and the claim's. Behind the close's stands one that is older than this work: on an in-memory store the same pass can wait for good after a close cut short, as [its draft](../2026-12-26-a-statistics-pass-on-an-in-memory-store-can-wait-for-good-after-a-close-cut-short/spec.md) says. The levers made none of the three. The claim's failed once with levers c, e and f off (EXECUTED, below). The other two did not, and are older on other evidence, READ in [the re-read](reviews/2026-12-26-code-review-of-the-cheaper-tests.md): the close's failed once in 800 runs on the unchanged tree, and the hidden directory's failed twice in CI on 2026-12-19.

| Test | What ran beside the assertion | Fix |
|---|---|---|
| `test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows` | a statistics pass that landed before the steps were counted | `233cf7bf8`: counted with no statistics, and a second test counts with them |
| `test_a_close_cut_short_leaves_the_dispose_to_the_last_session`, in a file | a statistics pass still open at the close | `93549de16`: the pass is awaited after the first write |
| `test_the_claim_is_committed_before_the_request_is_handed_on` | the call log's flush of the grant's record, which began just after the claim's commit | `ee671707a`: the store is drained before the call |

EXECUTED for the third: a flush held until the claim is committed failed it 11 times in 11 with CI's message, and 0 in 12 after the fix. The assertion is unchanged, and a claim still in its transaction when the call is handed on fails it.

**Which lever moved the timing.** EXECUTED: the three tests as they were before their fixes ran 400 times each for each setting, in two rounds of 200, inside their whole files under four workers. The machine was shared, with a load of 5 to 8. SQLite was 3.55.0.

| Levers | Close cut short | Claim | Hidden directory | Statistics pass ended by the end of the count, round 1 and round 2 |
|---|---|---|---|---|
| all | 3 | 0 | 0 | 58 and 64 of 200 |
| without c, the collector | 0 | 0 | 0 | 60 and 69 |
| without e, the recorded tables | 0 | 0 | 1 | 47 and 48 |
| without f, the shared statements | 1 | 0 | 0 | 33 and 14 |
| without all three | 0 | 1 | 0 | 35 and 40 |

- The failures are too few to name a lever: 3 in 400 against 0 or 1 is within chance.
- The last column is the finer measure. The pass had ended by the end of the count in 122 of 400 with every lever, 47 without lever f and 75 without all three. Lever f moves it most. The likely reason, not tested, is that a statement compiled once in a process is not compiled again, so the pass and the calls beside it take other times than before. The two rounds of one setting differ too, 33 and 14 for lever f, so the size is rough.
- Levers a and d were not measured: they act on Postgres alone. Lever b changes the tests' batches, and not these three.
- The claim's test failed once with the levers off. The race was there before them.

**What else had the same shape.** EXECUTED: the SQLite suite ran with each kind of background work moved, and every test that failed was traced. The plugins are in [spikes/03](spikes/03/README.md).

| What was moved | Tests run | Failed for a race | Failed for the plugin |
|---|---|---|---|
| Statistics passes 30 ms late | all 17,537 | 3 | 1 |
| Each write returns after its statistics pass | all | 1 | 17 |
| Tools' entries, embeddings, the server pool's opens and closes, and flushes 20 ms late | all | 1 | 3 |
| Statistics passes held until the test opens a connection or listens | the 248 files that touch an engine, without `test_statistics.py` | 8 | 1 |
| Flushes held until the test listens to an engine | the files that touch the kernel's store or a session, 11,386 passed or failed | 1 | 0 |

The plugin's own failures are of three kinds. The copy of the tree had no `.git`, which one test of the docs site needs. The embedder's stub answers in a set number of turns of the loop, with no input or output, so a wait of real time there is an order the product cannot give. And a write that returns only after its pass changes what the tests of the pass itself hold.

Fifteen tests were fixed, for five causes. Each was seen red with the work moved and green with the fix.

- **A test opened a connection of its own on a store in memory, which has only one.** A pass still open there fails it with "cannot start a transaction within a transaction". Eleven tests: the plan of a listing page, the triggers that count the closure's writes, the tools' entries, edges to tools and to a server's tools, a copy across mounts, and two ranking pins. Each helper or test now awaits the pass (`3d3364e4c`, `20d825131`, `52ae16c47`). The product's own sessions take turns, and its engine's docstring says that nothing else opens there (READ).
- **A test moved its clock at the first statement on the edges' table,** and a pass analyzes that table. The pass is awaited before the test listens (`d180542ad`).
- **A test expected an index in a plan** which SQLite drops once statistics show a table of one row. It runs with no statistics now, and fails without the index (`20d825131`).
- **A test counted the statements of one write** while the stamps of the read before it could still be flushed on the same engine. They are drained first. A write that looks its stamps up still fails it (`40af03805`).
- **A test expected four stamps of one path,** one for each turn, and a later stamp replaces one that still waits, by design. A flush 10 ms late failed it every time. Each is drained before the next, and a rewind that keeps the stamps of the turn it names still fails it (`1c979e1da`).

**Three whole runs.** EXECUTED on `1c979e1da`, the SQLite suite with every lever, three workers, Python 3.13 and SQLite 3.55.0: 17,537 passed and 20 skipped each time, with no failure, in 1,839, 1,263 and 1,172 s on a shared machine.

**What was not flushed.**

- Each kind of work was moved to one or two places and not to every one, so a test that fails only for another order would not show.
- `test_statistics.py` holds its passes itself, and was not run with passes held until it listens.
- The beat of the index's lease and the tasks inside one call, which the call awaits, were not moved.
- No Postgres leg ran on these changes, and no Python but 3.13. Postgres has no statistics pass, so the wait for one returns at once there (READ).
- Three clean runs do not exclude a race as rare as those above: the most common of the three failed 3 times in 400.

### Found on the way

- [A statistics pass on an in-memory store can wait for good after a close cut short](../2026-12-26-a-statistics-pass-on-an-in-memory-store-can-wait-for-good-after-a-close-cut-short/spec.md), a draft of a fault older than this work.
- [A write says what becomes of an external_id it does not store](../2026-12-26-a-write-says-what-becomes-of-an-external-id-it-does-not-store/spec.md), a draft.
- [Many tools are added in one call that copies the catalogue once](../2026-12-26-many-tools-are-added-in-one-call-that-copies-the-catalogue-once/spec.md), a draft.
- [A listing that settles roads keeps its compiled statement](../2026-12-26-a-listing-that-settles-roads-keeps-its-compiled-statement/spec.md), a draft. The study says that every `ls` on Postgres builds its statement anew. It is one listing alone, by a caller whose grant lies beneath the directory, and one `VALUES` list is why it is compiled each time.

## One line

Build the extension once, split one Python leg over 14 machines and join its coverage, and run the other versions on `dev`, so that a pull request is answered in about five minutes at no cost.
