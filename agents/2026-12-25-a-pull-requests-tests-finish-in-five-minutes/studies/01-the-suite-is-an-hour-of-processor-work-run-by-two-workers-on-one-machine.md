# The suite is about an hour of processor work run by two workers on one machine, so a pull request waits fifty minutes, and shards are what brings it under five

Written on 2026-12-25. This study asks where a pull request's time goes in CI and what would bring it under five minutes. EXECUTED means run or measured, with the command or the call. READ means read in a file or at a URL. INFERRED means reasoned from the other two. Local figures were measured at `86e6dd5e` on a shared four-core machine, except where `0b0dbfda` (pull request 151 merged) is named. CI figures cover many commits, and the window is stated with each. The scripts and result tables are in [spikes/01](../spikes/01/README.md).

## 1. The answer

- **A pull request waits about 50 minutes today.** The median from push to the last job is 3,054 s since 2026-12-21, over 95 pushes (`results/pushes.txt`). The five `test` jobs are the long pole.
- **The suite is processor work, not waiting.** One run is about 4,200 processor seconds. Clear waits are 66 s, under 2%.
- **CI runs it on two workers.** The runner has four virtual cores, and `-n auto` counts two.
- **Every job builds the extension again.** That is about 3.5 minutes on Linux and 11 on Windows, in 14 jobs of each pull request, and no cache holds it.
- **Under five minutes is reachable at no cost, for the median pull request that changes no Rust.** It takes a cached extension, 14 shards of the 3.13 leg, sharded Postgres legs, and four Python legs moved to the push to `dev`. The prediction is 4.6 minutes at the median and 5.6 at the 90th percentile.
- **No workflow change was run.** The whole prediction rests on measured parts put together by arithmetic. The part least certain is how the Postgres legs behave with four workers.

**The definition used.** The time runs from the creation of the workflow runs a push starts to the end of the last job a merge waits for, with no wait in the queue. Queue wait is reported apart, because it depends on what else is running.

## 2. Where the time goes today

EXECUTED: `run_history.py 2026-12-10`, which read 847 runs and 3,197 jobs, then `job_steps.py` over the green jobs since 2026-12-21. The full table is `results/job-steps.txt`.

| Job | Runs | Median | 90th percentile | Of the median: extension and `uv sync` | Of the median: tests |
|---|---|---|---|---|---|
| `test (3.11)` | 85 | 2,347 s | 3,046 s | 215 s | 2,109 s |
| `test (3.12)` | 89 | 2,238 s | 2,904 s | 211 s | 1,979 s |
| `test (3.13)`, with coverage | 81 | 2,205 s | 2,941 s | 215 s | 1,931 s |
| `test (3.14)` | 81 | 2,169 s | 2,858 s | 215 s | 1,924 s |
| `test (3.15)` | 91 | 2,263 s | 2,946 s | 213 s | 2,027 s |
| `conformance`, Postgres 15 to 19 | 90 to 97 each | 1,248 to 1,317 s | 1,528 to 1,567 s | 210 to 222 s | 1,000 to 1,047 s |
| `conformance (postgres 19, psycopg)` | 98 | 718 s | 873 s | 214 s | 469 s |
| `engines (windows-latest)` | 32 | 746 s | 834 s | 660 s | 41 s |
| `engines (macos-latest)` | 62 | 390 s | 436 s | 320 s | 42 s |
| `shell` | 106 | 414 s | 516 s | none | 328 s |
| `lint` | 80 | 242 s | 297 s | 212 s | 16 s |
| `check` (docs site) | 94 | 122 s | 137 s | none | 79 s |

- **The small steps are small.** Checkout is 4 to 5 s, `setup-uv` 3 to 4 s, the programs' download 7 s, the doc examples 5 s, the coverage upload 4 s. In one read log (job 159571868000) lint and format took under a second each and the type check 2 s. The coverage report's own cost is in the `Tests` step. The wheel budget runs in `scripts/ci.sh` and in `publish.yml`, and not in these jobs (READ, `scripts/ci.sh:93`).
- **`uv sync` is the extension.** In the same log 153 packages were downloaded in 1.5 s and the build of `vfs-py` ended 210 s after it began.
- **Pytest takes 30 to 55 s to start.** That is from the step's start to the session's first line, while each worker collects 17,327 tests (`results/progress.txt`).
- **The end of the run is not lopsided.** Worksteal keeps both workers busy: the last tenth of the tests took about a tenth of the time (`results/progress.txt`).
- **The same work varies widely.** Within one run the slowest `test` leg took 1.54 times the fastest at the median and 1.97 at most, over 67 runs. The slow leg changes from run to run, so INFERRED it is the machine and not the interpreter. A plan with many shards ends with its unluckiest machine.
- **The queue is short until runs overlap.** The median job starts in 2 to 11 s. The 90th percentile is 5 to 15 minutes, and since 2026-12-21 the longest wait in a push was 29 minutes at the 90th percentile.

**The newest run agrees.** EXECUTED: pull request 151's last run, head `ffc359d8`, 2026-12-24 at 23:35. It took 55.9 minutes, of which 3 to 12 were in the queue. The `Tests` steps took 1,531 s on 3.13, 1,923 s on 3.14, 2,125 s on 3.12, 2,312 s on 3.11 and 2,595 s on 3.15. The Postgres steps took 947 to 1,362 s. The new step "The grammar workers" took 29 s on Windows and 18 s on macOS.

### The runner, its workers and its limits

- **Two workers on four virtual cores.** EXECUTED: every one of 216 `created:` lines in the failed jobs' logs reads `2/2 workers`. READ: a standard Linux runner for a public repository has 4 processors and 16 GB (github/docs, `supported-github-runners.md`). READ: pytest-xdist's `auto` asks psutil for physical cores when psutil is installed (`../pytest-xdist` at `a0764f3`, `src/xdist/plugin.py`, `_auto_num_workers_psutil`). EXECUTED: psutil arrives through `ipykernel` in the `dev` group (`uv tree --invert --package psutil`). INFERRED: the runner shows two physical cores of two threads each.
- **The Postgres legs run one process.** READ: `-n 0` in `.github/workflows/test-dialects.yml`. Each engine test has a schema of its own and the legs are declared reentrant (READ, `context/standards/testing.md`, "Engine legs are reentrant"). No reason for `-n 0` was found in the history.
- **At most 40 jobs run at once.** EXECUTED: while five jobs or more were queued, 40 were running for 8,643 s, and the next longest count was 39 for 2,006 s (`results/pushes.txt`). No larger count was among the first five. READ: 40 is GitHub's limit for a Pro account, against 20 for Free and 60 for Team (github/docs, `limits.md`). At most five of them are macOS jobs.
- **The repository is public and owned by a user.** EXECUTED: `gh api repos/ClayGendron/vfs`. READ: standard runners are then free and unlimited.
- **No check is required today.** EXECUTED: `branches/dev` reports `protected: false`, and `rules/branches/dev` is empty.

### The caches

| Cache | Key | State |
|---|---|---|
| `setup-uv` | platform, Python version, hash of `pyproject.toml` files and `uv.lock` | hits, and holds 0.1 to 0.3 MB on Linux 3.13, since pruning drops downloaded wheels |
| the program store | `wasiverse-store-<release>` | hits, 130 MB in 4 s |
| the extension, cargo's registry, cargo's target | none | built from nothing in 14 of 16 jobs |

EXECUTED: read in the logs of run 51625574216. The listing of caches (`actions/caches`) was refused by the proxy, so sizes come from the logs. READ: a cache made on a pull request serves that pull request alone, one made on the default branch serves every pull request, and the default branch here is `dev` (`dependency-caching.md`; `gh api`). The free limit is 10 GB.

### The rate of runs

EXECUTED, 2026-12-10 to 2026-12-24.

- 227 pushes ran the checks: 209 on pull requests and 18 on `dev`. That is 16 a day over 14 active days, or about 490 a month.
- They used 62,785 job-minutes, about 340 for one push of the current shape. A month at that rate is about 125,000 job-minutes, at no charge.
- 99 of 211 pull-request `Tests` runs were overtaken by a newer push while they ran. The work done after that point was 14,680 job-minutes over every workflow, 23% of everything. READ: the concurrency group of a pull-request run is its own run id, so a newer push never cancels it (`.github/workflows/test.yml`).

## 3. Where the pytest time goes

EXECUTED at `86e6dd5e`: one whole-suite run with `phase_recorder.py`, four workers, no coverage: 17,307 passed, 20 skipped, 1,212 s. Tables: `results/durations.txt`, `top-tests.tsv` (50 tests), `files.tsv` (30 files), `fixtures.tsv`.

| Part | Wall, summed over workers | Processor |
|---|---|---|
| Set-up | 449 s (10%) | 426 s |
| Call | 4,009 s (89%) | 3,733 s |
| Teardown | 58 s (1%) | 47 s |
| All tests | 4,517 s | 4,206 s |
| Collection, each of four workers | 59 to 62 s | 53 to 58 s |
| Imports, each worker | 3 to 4 s | 4 to 5 s |

- **A few tests hold most of the time.** The top 1% (173 tests) take 37%, the top 10% take 70%, and the median test takes 61 ms. 136 tests take over 5 s each and 1,505 s together.
- **Thirty files of 319 hold 66%.** `tests/storage/test_conformance.py` takes 569 s and `tests/shell/test_programs.py` 527 s, a quarter of the suite between them.
- **The longest single test is 46.9 s.** It is `test_the_roots_alone_plan_is_index_served`, whose class fixture builds a 50,000-file store. It bounds any split.
- **Little is waited.** Twelve tests of a second or more spent under half their time on the processor, and they waited 66 s in all. Two of them, `test_a_writer_that_never_landed_a_flush_is_not_seen` and `test_a_mount_read_returns_while_the_store_writer_is_held`, wait about 20 s each with 0.3 s of work. INFERRED: a lock wait that runs to its timeout.
- **Child processes** took 285 s of the processor time.

### Why the slow tests are slow

EXECUTED with `profile_tests.py` and `copied_world.py`.

- **Worlds are seeded by one write a file.** A single write takes 18 to 19 ms. `test_a_step_with_a_list_is_one_call_of_its_verb` makes 2,000 of them in each of seven cases, 231 s in all. `history_fs` makes 126 of them for each of 66 tests, 131 s. The shell's world is seeded the same way in every case that uses it.
- **Every file system creates its tables from nothing.** One in-memory file system that writes one file and closes takes 139 ms, of which 102 ms is two `create_all` calls that compile the same statements again.
- **The same world can be copied.** Twenty files seeded by single writes, read once and closed take 584 ms; by one batch, 175 ms; by copying a closed SQLite file, 48 ms.

| Trial, each applied as a scratch patch and removed | Before | After |
|---|---|---|
| `tests/shell/test_programs.py`, batched seeds | 167.6 s | 80.1 s |
| `tests/mcp/test_reply.py`, `history_fs` written in rounds | 50.8 s | 28.2 s |
| `tests/shell/test_host.py`, batched world | 46.7 s | 44.0 s |
| One test in ten of the suite, tables' DDL replayed as text | 510 s and 555 s | 484 s |

Every test of the first three files passed after its patch. The three together are about 8% of the suite. The replayed DDL is within the noise of the two base runs, and two tests that count statements failed under it, so it is not a lever for the suite.

### What pull request 151 adds

EXECUTED at `0b0dbfda`: its two new files hold 119 tests and take 37 s of worker time, with 16 s in child processes. That is about 1% of the suite. A grammar worker takes 11 ms to start, parse once and stop, so 400 starts are about 4 s. Its shared pool is one for each pytest worker, so 14 shards of two workers start 28 of them, under a second. The plan does not change.

### Coverage

EXECUTED on one test in ten, four workers: 510 s and 555 s of worker time without coverage, 552 s with `sys.monitoring`, 829 s with the C tracer. `pyproject.toml` already names `sysmon`. Its cost is within the noise, so dropping coverage saves nothing.

**Coverage survives a split.** EXECUTED: two sets of files run apart and joined by `coverage combine` cover every line the joint run covers. They cover six lines more, which depend on the timing or order of a process. Combining takes 0.2 s and the report 2.7 s. The 100% gate then runs once, over the joined data.

## 4. The floor

EXECUTED: `pack.py` over the recorded durations. INFERRED: the runner figures, by scaling. With two workers the runner spends 3,770 worker-seconds on the 3.13 leg at the median, 4,130 on the slowest leg at the median, and 5,340 on it at the 90th percentile.

| Workers, one machine | Test time in theory, from 4,517 worker-seconds |
|---|---|
| 2 | 2,258 s |
| 4 | 1,129 s |
| 8 | 565 s |
| 16 | 282 s |
| 32 | 141 s |
| 64 | 71 s |

The floor is the longest test, 47 s, plus about 55 s of fixed cost.

| Jobs of two workers | 4 | 8 | 12 | 16 | 20 |
|---|---|---|---|---|---|
| Fullest job, test time, packed from the recording | 565 s | 282 s | 188 s | 141 s | 115 s |

**A real shard runs a little over its packing.** EXECUTED: shards 0, 5 and 11 of 12, run here with two workers, took 249, 213 and 224 s whole, against 188 s of packed test time. Less 12 s of start-up that is 1.15 times the packing on average, and `scenarios.py` applies it.

| Minutes for one shard, start to end | 8 jobs | 10 | 12 | 14 | 16 | 20 |
|---|---|---|---|---|---|---|
| 3.13 with coverage, median | 5.4 | 4.5 | 3.9 | 3.5 | 3.2 | 2.8 |
| Slowest leg, median | 5.9 | 4.9 | 4.2 | 3.7 | 3.4 | 2.9 |
| Slowest leg, 90th percentile | 7.3 | 6.0 | 5.2 | 4.6 | 4.1 | 3.5 |
| 3.13, median, no test over 5 s | 4.4 | 3.7 | 3.2 | 2.9 | 2.6 | 2.3 |

The fixed 55 s is INFERRED from the measured steps: job start, checkout, `setup-uv`, a sync with no build, the extension, the programs and the shard's own collection.

## 5. The levers

### Build the extension once

EXECUTED on this machine; the script's output is `results/extension-builds.txt`, and the rows marked * were timed by hand with the same command.

| Build | As released: thin LTO, 1 unit | LTO off, 1 unit | LTO off, 16 units |
|---|---|---|---|
| From nothing | 280 s | 284 s * | 160 s |
| One line of `vfs-core` touched | 134 s | 23 s * | 8 s |
| One line of `vfs-shell` touched | 186 s | 78 s * | 35 s |
| Pull request 151's own Rust change | not run | not run | 62 s * |
| Nothing changed, target kept | 0.9 s | not run | not run |

- **A kept extension needs no build.** EXECUTED: in a fresh clone `uv sync --no-install-project` took 0.1 s from a warm `uv` cache. The built `_native.abi3.so`, the package's metadata folder and a one-line path file were then put in place, and 317 tests passed. From an empty `uv` cache the same sync took 3 s.
- **It is small.** The library is 102 MB, and 19 MB compressed.
- **The unoptimised link does not slow the tests.** EXECUTED: 2,323 shell, native, ranking and model tests took 302 s with LTO off and 16 units, and 295 s as released. All passed.
- **It has one trap.** EXECUTED: the shell crate's own Rust tests overflow a thread's stack with LTO off and 16 units (`module_laws.rs`, three runs of three). With LTO off and 1 unit they pass, in 136 s against 388 s as CI builds them.
- **Rust changes often here.** EXECUTED: 10 of the 17 commits on `dev` since 2026-12-10 touch `crates/`, and 5 touch the shell's crates.
- **What it saves:** about 3.5 minutes in each of 12 Linux jobs, 5 on macOS and 11 on Windows, about 57 job-minutes a push. **What it risks:** a stale library, if the key misses an input. The key must hold the crates, both Cargo files, `pyproject.toml`, the compiler's version, the platform and the profile.
- **Precedent.** READ: pydantic-core and polars restore cargo's outputs with `Swatinem/rust-cache`, and polars has a push-only job that fills that cache (`test-python.yml`, `test-python-cache`). ruff and uv save theirs from `main` alone (`save-if`).

### More workers on the same runner

- `-n logical` gives four workers in place of two. INFERRED: 1.2 to 1.4 times the work, since the four are threads of two cores. It is free, and no prediction below counts on it. A trial would compare the `Tests` step of three runs each way.
- `-n 4` on the Postgres legs in place of one process. INFERRED: about twice as fast, because the server shares the machine. It needs a trial: two tests in `tests/storage` read server-wide views, and the server's connection limit is its default.
- ARM runners have the same four processors and are free (READ). EXECUTED: every locked package except Windows' own has a Linux ARM or a pure wheel. INFERRED: their virtual cores may be whole cores. It was not measured.
- Home Assistant passes `--numprocesses logical` in its own shards (READ, `home-assistant/core`, `ci.yaml:1042`).

### Shards

- **What it saves:** a 32-minute `Tests` step becomes 3.5 minutes over 14 jobs. **What it risks:** the 40-job limit. Five Pythons of 14 shards are 70 jobs.
- **A planned split beats a blind one.** The packing needs durations. A file that names each test file's seconds is enough, and a file it does not know gets the median. Two files, `test_conformance.py` and `test_programs.py`, must be split by class and function.
- **Shared builds repeat.** The suite shares its heavy worlds between workers of one machine (`tests/support/shared_builds.py`), and shards are separate machines. Two worlds are shared this way (`rg build_once tests`), the larger at 47 s, so the tests of one world belong in one shard.
- **Precedent.** READ: Home Assistant splits its suite into 10 groups by a script and joins coverage in a later job (`ci.yaml:165`, `:924`, `:1485`). uv splits its Windows tests in three (`test.yml:249`, `:320`). Airflow runs lists of test types as separate jobs (`ci-amd.yml:386`).

### Fewer things on a pull request

EXECUTED: `legs.py` over every red run since 2026-12-10.

| Python legs kept | Red runs seen, of 95 | Missed |
|---|---|---|
| 3.13 | 67 | 28: 18 by 3.14 alone, 5 by 3.11 alone, 3 by several, 1 by 3.12 alone, 1 by 3.15 alone |
| 3.13 and 3.14 | 87 | 8 |
| 3.13, 3.11 and 3.14 | 93 | 2 |

| Postgres legs kept | Red runs seen, of 38 | Missed |
|---|---|---|
| 19 | 23 | 15, of which 5 were 15, 16 and 17 together |
| 15 and 19 | 31 | 7 |
| 15, 19 and 19 on psycopg | 33 | 5: three by 16 alone and two by 18 alone |

- **The other legs do find faults.** Three guards of the suite failed on 3.14 alone in three runs, and one plan test failed on Postgres 15 to 17 while 19 passed, in five. Many of the rest failed in one run and on one test. INFERRED: those are timing, not versions.
- **What moving legs risks:** with 3.13 alone, about 28 red runs in two weeks would have been seen on `dev` in place of the pull request, or on a pull request's later push. The rule that `dev` stays green is then kept by the push run and a follow-up.
- **`dev` already runs every check after a merge,** and a red `dev` is fixed by a follow-up pull request (READ, `documentation/maintainers/how-we-work.md`).
- **A merge queue is not available.** READ: it needs a repository owned by an organization.
- **Precedent.** READ: CPython decides which jobs to run in a first job, `build-context`, by what changed.

### Choosing tests by what changed

- **By path, for whole jobs:** `shell` need not run when no file of the shell's crates changed, and `lint` can take the extension from the cache. That is safe, because the job's inputs are known.
- **By test, with `pytest-testmon` or an import graph:** not advised. INFERRED: neither sees the Rust library, the SQL a test sends, fixtures' data or subprocesses, and nearly every test imports the same router and backend. It also leaves the 100% coverage gate without a whole run.

### Cheaper tests

- Batched seeds in three files: 8%, measured.
- No test over 5 s: 23% in all. That is an upper estimate, INFERRED, since the statement-count tests at 10,000 rows cannot all shrink.
- A copied SQLite file for the worlds of the shell, reply and session tests: twelve times faster a world than single writes, measured on one world and not on the suite.
- The two 20 s lock waits: 40 s, about 1%.
- Savepoint rollback between tests does not fit: the code under test commits, and opens its own connections. On SQLite the copied file does the same work.
- The product's own first touch is 102 ms of compiling statements. Making that faster would help each application that opens a file system, and is a change to `src/` of its own.

### A red answer sooner

EXECUTED: over 96 red `Tests` runs the first red job ended 28 minutes after the push at the median, and 86 of the 96 were failed tests. A lint and type job without the extension's build would answer in about 30 s, INFERRED from its measured steps. EXECUTED: in a clone with no extension `ty`, `ruff check` and `ruff format --check` all passed, in 3.5 s together. With shards a failed test shows in under five minutes, and sooner for most, so a separate smoke tier earns little.

### Money

| Option | Rate | Availability |
|---|---|---|
| Standard runners | free for a public repository | in use |
| GitHub larger runners, x64 | 16 cores $0.042, 32 cores $0.082, 64 cores $0.162 a minute | only for an organization on Team or Enterprise Cloud, and never free for a public repository |
| GitHub larger runners, ARM | 16 cores $0.026, 32 cores $0.050, 64 cores $0.098 a minute | the same |
| Depot, Blacksmith | from about $0.004 to $0.006 a minute for 2 cores, by secondary pages | their docs say organizations only |
| Namespace | no price found | said by one secondary page to serve personal accounts |

READ: `actions-runner-pricing.md` and `larger-runner-permissions.md` in github/docs. The third-party rows come from search results over depot.dev, docs.blacksmith.sh and northflank.com, and the pages themselves were not opened. BuildJet is reported closed since 2026-03-31.

INFERRED: one 64-core machine for each Python leg ends in about 3.6 minutes. Five legs at 4 billed minutes cost $3.24 a push, about $1,600 a month at 490 pushes. The account is a user's, so this needs a move to an organization first. It buys all five Pythons on the pull request, and not a faster answer than shards give.

## 6. The plan

| Stage | Changes | Push to last check, no Rust change | Job-minutes a push |
|---|---|---|---|
| Today | | 50 min | 340 |
| 1 | cancel overtaken runs, keep the extension, four workers | about 30 min | about 230 |
| 2 | 14 shards of 3.13, Postgres 15, 19 and psycopg in 8, the other legs on `dev` | 4.6 min median, 5.6 at the 90th percentile | about 95 |
| 3 | cheaper tests; 12 shards of 3.13 and 12 of 3.14 | 4.3 min median, 5.3 at the 90th percentile | about 125 |

All predictions are INFERRED, and leave out the queue. Stage 2 is 10 s to start, 20 s for the extension's job on a cache hit, 3.5 minutes for the fullest shard and 35 s to join coverage. A Rust change adds one to one and a half minutes on Linux, so it ends near 6. Windows then takes about 5 minutes, from a rebuild INFERRED at three times Linux's. A change to `Cargo.lock` builds from nothing, and is slower still.

- **Jobs at once.** Stage 2 uses about 29 of 40 slots and stage 3 about 39. Two pushes at the same moment wait for one another in both. Each holds its slots for five minutes and not fifty.
- **Money.** Every stage is free.
- **The month.** Stage 2 is about 45 pull-request pushes for every 4 on `dev`. At about 95 and 250 job-minutes that is some 52,000 a month, against 125,000.

**Under five minutes is reachable at the median and is not promised at the tail.** The cheapest plan that reaches it is stage 2, at no cost. The tail is the runner's own spread of 1.5 times between machines, which more shards shrink and do not remove.

**The Postgres shards are the weak part of stage 2.** The slow leg is 1,047 s of tests in one process. In three shards of four workers it is about 3 minutes of tests if four workers do twice the work of one, and about 6 if they do no more. The second case needs six shards a leg and not three, 15 jobs in all, or 36 of the 40 slots.

## 7. What a trial on a draft pull request must measure

- The `Tests` step with `-n logical` against `-n auto`, three runs each.
- One Postgres leg with `-n 4`: its time, and whether any test fails beside another.
- The extension's job on a hit and on a miss, on the three platforms, and the size of cargo's cache. Here a target folder of 1.3 GB compressed to 354 MB.
- The fullest and the emptiest shard of 14, and the job that joins coverage.

## 8. Not checked

- No workflow was changed or run. No Postgres server was started, so no Postgres test was timed alone.
- The local machine is shared. Two runs of the same slice differed by 9%, so a difference under 10% here is no finding.
- Free-threaded interpreters were not tried. Of the ordinary ones none is steadily faster: 3.14 was the fastest leg in 25 of 67 runs and 3.15 in 17.
- The account's plan is INFERRED from its 40 jobs at once.

## Sources

Run history and logs of `ClayGendron/vfs` through `gh api`, read on 2026-12-25. `../pytest-xdist` at `a0764f3`, 2026-12-23, MIT, read-only. Public files read from `raw.githubusercontent.com` on 2026-12-25, each at the head of its default branch: github/docs (`content/actions/reference/limits.md`, `content/billing/reference/actions-runner-pricing.md`, `content/actions/reference/workflows-and-actions/dependency-caching.md`, `data/reusables/actions/supported-github-runners.md`, `data/reusables/actions/larger-runner-permissions.md`, `data/reusables/gated-features/merge-queue.md`), and the workflow files of python/cpython, pydantic/pydantic-core, pola-rs/polars, astral-sh/ruff, astral-sh/uv, home-assistant/core and apache/airflow. The workflows of SQLAlchemy, pytest, Django and pyca/cryptography were read too and hold no shards. No code was copied.
