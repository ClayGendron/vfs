# A wheel is proven on Postgres before it is published and again from the index

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed twice](reviews/part-11-spec-review.md) on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 11 of [the plan](plan.md), the last to land, and belongs to spec 10 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories D1 (gate b), D6, R4 and R9 (gate f) and R2 (gate a) of [the roadmap](../../context/standards/roadmap.md), and it is converted from those five stories and from [the release standard](../../context/standards/release.md). It rests on parts 6, 7 and 10 of the plan, none of them built. READ marks a fact read in the tree, EXECUTED a fact a probe or a command answered, INFERRED reasoning. A claim about the tree with no mark is READ. The probes are under [probes/part-11/](probes/part-11/).

## The outcome wanted

- **A pipeline** installs a file that passed before anyone could download it. The Linux x86-64 wheel has passed the storage tests on Postgres 15, 16, 17, 18 and 19 and on SQLite. Every other file has been installed on its own platform and has passed a short set of tests.
- **A host developer** opens one page that says which engines VFS serves, at which versions, and what each does differently. The README says the same in three rows. No version, limit or call on it can drift from the code or from the versions a release is tested on.
- **Whoever cuts a release** follows eight steps, and finds a failure before the tag exists. After the upload, one dispatch shows that the index serves the very files that passed.

```
$ gh workflow run publish.yml --ref main          # builds, proves, rehearses the upload, uploads nothing
$ gh release create v0.1.0 ...                    # the same jobs, and then the upload
$ gh workflow run prove-release.yml -f version=0.1.0   # the files on PyPI, by hash and by the short set
```

## Builds on

- **The build matrix of `publish.yml`, built**: five wheels and a source archive, kept as artifacts (`.github/workflows/publish.yml:20-101`). A run of it on a pull request was green on 2026-12-22 (run 51099388293; EXECUTED, GitHub API).
- **The Postgres servers of `docker/compose.test.yml`, built**: one service for each version, on port 15400 plus the version.
- **The markers of the suite, built**: `-m postgres` selects the tests that need a server, and `tests/conftest.py:389` leaves them out when `VFS_TEST_POSTGRES_URL` is unset.
- **Part 6** of the plan, not built: `documentation/reference/public-surface.md` and `documentation/reference/versioning.md`. The change log is written from the first, whose diff a later release reads, and the release standard links the second. Its decision 16 gives the shape of a note on a break, which decision 17 here takes.
- **Part 7**, not built: it removes `docs/`, and with it `docs/how-to/install.md`; it takes the guide's two lines and the navigation line out of the README's lint test and points the Alpine line at `documentation/get-started.md`.
- **Part 9**, not built: `THREAT_MODEL.md`, which the audit of the release reads.
- **Part 10**, not built: it owns every line of the README but the install line and the engine table, and the line on the yanked releases in the same lint test.
- **Part 4 of [the second half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md)**, not built: `COMMITTED_FORMAT_VERSION`, which the release commit sets, and the first kept format, which the same commit adds (its decisions 5 and 24).

The order is the plan's: this part lands after parts 2 to 10. It waits for no part of spec 9, because it only names the constant and the file in a step.

## Terms

- *The files*: the five wheels and the source archive of one release.
- *A wheel leg*: a run of the checkout's tests with vfs installed from one of the files.
- *The short set*: `tests/storage/test_short_set.py`, eight behaviours on each engine, written by this part.
- *A dispatch*: a run of a workflow started by hand.
- *The floor*: what vfs serves a database that is neither SQLite nor Postgres, called the generic floor in the code.

## What the tree holds today

**The upload.** `publish.yml` runs no test. Its `publish` job runs on a release alone (`:103`), so a dispatch has never run the size gate or asked PyPI for a token. The last three releases, 0.0.20 to 0.0.22, were published by it in April 2026 (EXECUTED, GitHub API), before the package had compiled code (0.0.22 is one pure Python wheel and an archive; EXECUTED, PyPI). A dispatch has never been green: the one of 2026-11-07 failed.

**What a leg takes.** `-m postgres` selects 1,739 tests in 62 files, 941 of them in `tests/storage/test_conformance.py`. `tests/storage` with no server URL selects 4,890 (EXECUTED, `pytest --collect-only`). The five legs from a checkout took 20 to 28 minutes on 2026-12-25, build included (run 51701849926; EXECUTED, GitHub API). The five wheels took 3 to 15 minutes each to build.

**Which vfs the suite loads.** The checkout's environment holds vfs as an editable install: a `.pth` file that names `src/`. `uv run` in the checkout would install that again, so a leg must not use it. EXECUTED, [the probe](probes/part-11/what_the_suite_loads_from_an_installed_copy.py), with a copy of the package and its metadata put first on the path as a stand-in for a wheel; its [output](probes/part-11/what_the_suite_loads_from_an_installed_copy_output.md):

| | The checkout's environment | The copy |
|---|---|---|
| `vfs.__file__` is under `src/` | yes | no |
| It is the file the distribution's metadata names | no | yes |
| `vfs._native` is beside it | yes | yes |

The suite put nothing before the copy: `pytest` adds the checkout's root to the path, and `vfs` is not at the root. 35 conformance tests on SQLite, 11 tests on Postgres and the 37 of `tests/test_package.py` passed against the copy. So the tests run unchanged against an installed package, and one comparison tells the two apart.

**The rehearsal.** `uv publish --dry-run --trusted-publishing always` asks the index for a token before anything else, and fails when it gets none (EXECUTED, [output](probes/part-11/what_the_dry_run_of_uv_publish_does_output.md)).

**Which packages have a wheel.** Every package the lock names has a wheel for the platform it is installed on, but for macOS on Intel. There `cryptography` 51.0.1, which the extra `mcp` brings, and `cbor2` 6.1.5, `llvmlite` 0.50.0 and `numba` 0.68.1, which `ranx` of the `dev` group brings, have none (EXECUTED, [the probe](probes/part-11/which_locked_packages_lack_a_wheel.py), [output](probes/part-11/which_locked_packages_lack_a_wheel_output.md)). The extras `postgres` and `documents` with five test tools are 33 packages, 34 on Windows, and lack none on any of the five platforms.

**A code file and its worker.** Code and Markdown are parsed in a child Python that loads the compiled part by its file (`src/vfs/grammar.py:3-9`), and Windows starts it in its own way (`:317-332`). Where no worker starts, `rebuild` still succeeds and `search` still finds the file. The answer then holds one record whose `data["leg"]` is `grammar`, but only where a file needed a parse: a `.py` file of one function fits one chunk, starts no worker and leaves no record (EXECUTED on both engines, [the probe](probes/part-11/what_a_worker_that_cannot_start_leaves.py), [output](probes/part-11/what_a_worker_that_cannot_start_leaves_output.md)).

**The engines.** `PROFILES` holds `sqlite` and `postgresql`, and any other dialect takes `GENERIC` (`src/vfs/storage/backends/database/dialects.py:601-625`). A Postgres older than 15 is refused at first touch (`:595`, `engine.py:562`). The floor is withheld `search` and `accept_body` (`backend.py:389-405`). No page holds a table of this, and the README has none.

**The words.** The README's install line is `pip install "vfs-py>=0.1.0a1,<0.2"`, which finds nothing: no such version is on PyPI. A lint test requires it (`tests/lint/test_code_shape.py:526-537`). `documentation/get-started.md` already says `pip install vfs-py`. The release standard describes alphas, betas, a hold of fourteen days and four server engines, says that the workflow runs no tests and that no `CHANGELOG.md` exists, and gives an install table for a yanked release that is not yanked. A second lint test requires some of those words (`:514`).

## The problem

A version on PyPI cannot be replaced. Today the first test of a published file is the reader's own install: the suite has only ever run on an editable install, whose compiled part is built on the machine that tests it. A module left out of the wheel, a dependency left out of its metadata, or a compiled part that fails on one platform would be found after the number is spent. D6 would have run the legs after the release, which finds the same fault too late to stop it.

## Decisions

### The files are proven before the upload

1. **`publish.yml` gains three jobs between the build and the upload, `postgres`, `sqlite` and `platforms`, and `publish` needs all five others.** Each new job has `needs: [wheels, sdist]` and downloads the artifact that was built in the same run, which is the one `publish` uploads. A red job skips `publish`. Reason: the plan's ruling, and the only place where a bad file costs nothing. They are jobs of `publish.yml` and no reusable workflow, because the index run of decision 11 shares a script with them and no job. [A draft of the jobs](probes/part-11/draft_publish_jobs.yml) gives every key; the text here governs where they differ.

2. **What each job runs.** Each has `fail-fast: false` where it has a matrix, and a backstop of 60 minutes.

    | Job | File | Runner | Python | Tests |
    |---|---|---|---|---|
    | `postgres`, five rows | the Linux x86-64 wheel | `ubuntu-24.04` | 3.13 | `-m postgres -n 0` on Postgres 15, 16, 17, 18, 19 |
    | `sqlite` | the Linux x86-64 wheel | `ubuntu-24.04` | 3.11 | `tests/storage` |
    | `platforms`, five rows | each other wheel, and the source archive | the runner that built the wheel; `ubuntu-24.04` for the archive | 3.13 | the short set, on SQLite |

    - **The full legs run on one wheel**, because the hosted macOS and Windows runners start no Linux container (INFERRED), and the Python of the five wheels is the same bytes, which decision 9 checks. What differs is the compiled part, and the short set runs that on each platform. The plan's words, "uploads only files that passed on Postgres 15 to 19 and SQLite", hold for the Linux x86-64 wheel alone; this is a departure, and choice 1 gives the other side.
    - **The SQLite leg runs on Python 3.11**, the oldest a wheel says it serves. The wheels are built once for all versions from 3.11, and no other leg would load one there.
    - **The source archive is compiled and run.** Nothing has built it since the shell's WebAssembly module joined the package. Its row first runs `rustup target add wasm32-unknown-unknown`, as every build of the extension does.
    - **`-n 0` on Postgres** is what `test-dialects.yml` uses.
    - **The `platforms` job sets `PROVE_SHORT: "1"`**, by which the script of decision 4 installs only what the short set needs. No other job sets it: the others run on Linux x86-64, where every package has a wheel.
    - **The psycopg driver has no leg here.** `test-dialects.yml` has one, and no extra of the package installs that driver.

3. **Every new job begins as every job of that file does**: `actions/checkout`, `astral-sh/setup-uv` with `enable-cache: false`, and the tag check on a release. The `platforms` job sets the two git options of the `wheels` job before the checkout, and the variables `PYTHONUTF8: "1"` and `UV_PYTHON_PREFERENCE: only-managed`, as the `engines` job of `test.yml` does and for its reasons. It passes `--timeout-method=thread`, since Windows has no `SIGALRM`. Reason for the repeated check: `test_the_publish_workflow_runs_the_check_first_in_every_job` holds it, and a run on a wrong tag stops in seconds.

4. **One script installs a file and runs tests against it: `scripts/prove_wheel.sh WHAT PYTHON [PYTEST ARGUMENTS]`.** `WHAT` is the path of a built file, relative to the checkout's root, or a version on the index. [The draft](probes/part-11/draft_prove_wheel.sh) is what is built, and does this in order:

    - It makes a fresh environment at `.venv-ci/proof`, which git ignores and `scripts/ci.sh` already uses the parent of. It never calls `uv run`, which would install the checkout.
    - It installs vfs with the extras `postgres`, `documents` and `mcp`, those of the Postgres leg today, and nothing else. Where `PROVE_SHORT=1` is set, it leaves out `mcp`.
    - It imports `vfs` and `vfs.native` there. A dependency missing from the wheel's metadata fails here, before the test tools could supply it.
    - It installs the `dev` group. Where `PROVE_SHORT=1` is set, it installs `pytest`, `pytest-asyncio`, `pytest-timeout`, `pytest-xdist` and `sybil` in its place, at the lock's versions where the lock governs. The root `conftest.py` imports the last.
    - Where `VFS_TEST_POSTGRES_URL` is set, it asks the server `SELECT 1` until it answers, 60 times two seconds apart, as `test-dialects.yml` does.
    - It runs `pytest` from the checkout's root with `VFS_TEST_INSTALLED=1`.

    Reason for the smaller set: `cryptography`, `cbor2`, `llvmlite` and `numba` have no wheel for macOS on Intel at the locked versions, and the short set uses none of them. The suite's own set-up, the maker of the `.docx` and one file of storage tests ran with every package outside the smaller set refused (EXECUTED, [the probe](probes/part-11/what_the_short_set_imports.py), [output](probes/part-11/what_the_short_set_imports_output.md)). The Linux legs still run the tests of `mcp`.

    Reason for a script: four jobs and a laptop run the same steps, and a red leg is reproduced with one command.

5. **A built file's dependencies are held to `uv.lock`, and a version from the index is resolved freely.** The lock is written out by `uv export --frozen --no-emit-project --no-hashes` and passed as constraints. Reason: before the upload the question is whether the file is good, and a new release of a dependency that morning must not decide it. After the upload the question is what a reader gets today. Every install but the source archive's takes `--only-binary :all:`, that of the test tools in the index run included, so nothing is compiled; each package the lock names for a job has a wheel for that job's platform and Python (EXECUTED, by the probe of the lock), and a test holds it. The index run keeps the whole set, `mcp` included, because it runs on Linux x86-64 and asks what a reader gets. This meets D6's "no Rust and no C compiler" by refusing to use one, and not by removing it from the runner.

6. **`VFS_TEST_INSTALLED=1` ends the run unless the vfs it loaded is the installed one.** `tests/conftest.py` gains the constant `INSTALLED_VAR` beside `PROGRAMS_REQUIRED_VAR`, and `_require_installed(config)`, called in `pytest_configure` after `_require_programs`, on the controller alone. It compares `Path(vfs.__file__).resolve()` with the resolved `importlib.metadata.distribution("vfs-py").locate_file("vfs/__init__.py")`. Where they differ it raises `pytest.UsageError`: "VFS_TEST_INSTALLED is 1 and vfs was loaded from {file}, which is not the installed package". Reason: a leg that tested `src/` by mistake would be green and mean nothing. The probe shows the comparison fails on an editable install and holds on a copy. The precedent is `VFS_TEST_PROGRAMS_REQUIRED`.

7. **The short set is one new file, `tests/storage/test_short_set.py`, and it is part of the ordinary suite.** Each test runs on `sqlite`, a file in `tmp_path`, and on `postgres`, marked so. The storage carries `HashEmbeddingProvider`, which downloads nothing. Every call but the setup is made by a named caller whose rights come from a grant on a closed root. The eight behaviours are under Tests. Reason: it touches the native module, the grammar workers that load that module in a child process, the shell's module, sqlite-vec or pgvector, a document parser and the schema, which are what a bad file breaks. It imports no helper that needs `mcp` or `jwt`, so it runs in the smaller environment of decision 4; `tests/support/documents.py` is lawful there, and `tests/support/tokens.py` is not. A prototype of six of the eight answered as expected on SQLite and on Postgres 16; the 10,000-file batch ran there with 2,000 files (EXECUTED, [the probe](probes/part-11/what_each_measured_call_sends.py), [output](probes/part-11/what_each_measured_call_sends_output.md)). A document's text is found by `grep` only after an index pass (EXECUTED), so the test makes one first. The worker's test writes a file of more than one chunk, a Markdown link and the file the link names, because a small file is never sent to a worker and a link to an absent file leaves no edge. It asks for the edge that only a worker can find, so it cannot pass by doing nothing (EXECUTED on both engines, [the probe](probes/part-11/what_a_worker_that_cannot_start_leaves.py), [output](probes/part-11/what_a_worker_that_cannot_start_leaves_output.md)).

8. **The `publish` job also runs on a dispatch, and rehearses the upload there.** Its job-level `if` is removed. Its last two steps are `uv publish --dry-run --trusted-publishing always`, run where the event is no release, and `uv publish --trusted-publishing always`, run where it is. Reason: a dispatch then proves the size gate, the set of files, and that PyPI trusts this workflow, which is R2's fourth criterion and could not be read from outside. The one upload stays behind the event, and a test holds that. The job keeps `environment: pypi`. Where that environment asks for an approval, a dispatch waits for it too; where it admits tags alone, a dispatch never reaches the rehearsal, and step 4 of decision 26 says what is done. The job's permissions become `contents: read` and `id-token: write`.

9. **`scripts/check_release_files.py DIST` refuses an incomplete or uneven release, in `publish`, before the size gate.** It uses the standard library alone, as `scripts/check_release_tag.py` does. It prints one line for each fault and exits 1 where there is one:

    - the folder does not hold exactly five wheels, each of another platform, and one source archive;
    - the files do not all carry one version;
    - a file under `vfs/` in one wheel, other than `vfs/_native.*`, is absent from another or holds other bytes there.

    Reason: an artifact with no files uploads with a warning and not an error, so a wheel can be missing from a green build. The third rule is what lets one wheel's Postgres legs speak for the Python of all five. The step's name must not hold the word "Wheel", by which `tests/test_suite_guards.py:618` finds the size gate.

10. **`test-dialects.yml` is not edited.** It tests a checkout on every pull request, and draft #152 restructures it. The versions of the new matrix are held to `docker/compose.test.yml`, which both workflows start their servers from.

### The index is checked after the upload

11. **A new workflow, `.github/workflows/prove-release.yml`, has one trigger, a dispatch with a required `version`, and two jobs.** Both check out the tag `v<version>`, so the tests are those of the release.

    | Job | What it does |
    |---|---|
    | `files` | finds the release's run of `publish.yml`, downloads its `dist-*` artifacts, and runs `scripts/check_release_files.py DIST --index VERSION` |
    | `short-set`, two rows | `scripts/prove_wheel.sh VERSION 3.13 tests/storage/test_short_set.py -n 0`, with Postgres 15 and with 19, on `ubuntu-24.04` |

    The run is found by `gh run list --workflow publish.yml --event release --branch v<version> --status success --limit 1`; a release's run carries the tag as its branch (EXECUTED, for 0.0.22, with this very command). `files` has `actions: read` and `contents: read`, and `GH_TOKEN` from the run's token. The version reaches each shell step as a variable of the environment and never by expansion in the script's text. Reason for a workflow of its own: a dispatch of `publish.yml` keeps one meaning, the rehearsal. Artifacts are kept for 90 days, so this is run in that time.

12. **`--index VERSION` compares names and SHA-256 with the index.** It reads `https://pypi.org/pypi/vfs-py/<version>/json` and compares `filename` and `digests.sha256` of each file with the files in `DIST`, both ways. A file only on one side, or with another hash, is one printed line, and the exit is 1. A version the index does not have is an exit of 1 that says so. Reason: equal bytes carry the whole proof of decision 1 over to the index, which is why two short legs are enough there.

### The engines are written down

13. **The page is `documentation/reference/supported-engines.md`, "Supported Engines"**, in the navigation's Reference tab, a group of its own directly before the group that holds `/reference/access-levels`. Part 6 puts its two pages in that group, ahead of `/reference/access-levels`, and they stay there. It says, in this order: that VFS serves two engines; the table; what "tested" means; what happens on any other database; and where the choice between the two is explained, which is `how-to/take-vfs-to-production.md`. The table has one column for each engine, headed SQLite, PostgreSQL and "Any other database":

    | Row | SQLite | PostgreSQL | Any other database |
    |---|---|---|---|
    | Profile | `sqlite` | `postgresql` | `generic` |
    | Class | `SQLiteStorage` | `PostgresStorage` | `DatabaseStorage` |
    | Meant for | a demo or a local application | production | testing only |
    | Install | `pip install vfs-py` | `pip install "vfs-py[postgres]"` | an async SQLAlchemy driver, chosen by the host |
    | Versions tested | the SQLite that Python carries | 15, 16, 17, 18, 19 | none |
    | Oldest version served | not checked | 15 | not checked |
    | Extension | sqlite-vec, installed with VFS | pgvector 0.8, installed in the database by a role that may | none |
    | Calls withheld | none | none | `search`, `accept_body` |
    | Vector search | `exact` | `ann` | `none` |
    | Two creates of one path | `upsert` | `upsert` | `catch_retry` |
    | Isolation of a read | the engine's default | `REPEATABLE READ` | the engine's default |
    | Isolation of a write | the engine's default | `READ COMMITTED` | the engine's default |
    | Paths in one statement; a longer list is sent in parts | 32,668 | 32,668 | 1,000 |

    Under it, one sentence explains each word of the last six rows, one says that a storage on any other database reports its own dialect's name and not `generic`, and one says that an embedding of more than 2,000 numbers is searched exactly on PostgreSQL too, because pgvector's index takes no more (`src/vfs/models/rows.py:185`). The number of paths is `membership_budget`, the smaller of the profile's declared list and SQLAlchemy's parameter budget less 32 (`dialects.py:701-708`; EXECUTED, [the probe](probes/part-11/what_each_column_of_the_engine_table_reads.py), [output](probes/part-11/what_each_column_of_the_engine_table_reads_output.md)). The declared 65,535 of PostgreSQL is never reached by a list of paths, so the page does not give it. "Tested" is defined so: "A PostgreSQL version is listed here when the storage tests have passed on it, with VFS installed from the file that was then published." The sentence on the support window is the one of `docker/README.md`: a version leaves when the PostgreSQL project stops supporting it. Reason: this is D1's criterion 1 for the engines that remain. Its rows on Oracle, SQL Server and MariaDB left with those engines.

14. **The README gains a section, "Supported engines", directly before "Known limits"**: three rows, with the columns Engine, Versions tested, Install and Meant for, filled from the page's cells, then the sentence `[Supported Engines](https://github.com/ClayGendron/vfs/blob/main/documentation/reference/supported-engines.md) lists what each does differently.` The address is whole because PyPI draws the README too and resolves no path of the repository (INFERRED). Reason: a reader who weighs VFS needs the versions and no more.

15. **The install line of the README is `pip install vfs-py`, and below it `pip install "vfs-py[postgres]"` for PostgreSQL.** This is what `documentation/get-started.md` says. Between the landing and the release the first line installs 0.0.22, the older package. That is accepted: the line there now installs nothing at all, the gap ends at the release, and the README that ships in the wheel must be right on that day.

16. **The tested versions have one source, and three places are held to it.** The services of `docker/compose.test.yml` are the source. The matrix of `publish.yml`, the page and the README are compared with them by tests. A new Postgres version is then one change that no part of can be forgotten.

### The notes

17. **`CHANGELOG.md` stands at the root, newest version first, and part 11 writes the section for 0.1.0 by hand from the surface page.** Its head is `# Changelog` and one paragraph: what the file is, and a link to `documentation/reference/versioning.md` for what a release may change. The section's heading is `## 0.1.0 (unreleased)`, and its groups are `### For everyone`, `### For agents`, `### For host developers`, `### For pipelines`, `### For people who approve` and `### Coming from 0.0.x`. Each bullet says what a reader can now do, names the public name that does it, and links a page where one exists. Every link in the file is a whole address, `https://github.com/ClayGendron/vfs/blob/main/documentation/...` for a page, because a section is copied into the body of a GitHub release, where a relative path leads nowhere (INFERRED). The first group holds the promise's three sentences. The last says that nothing from 0.0.x carries over: no name, and no stored data. A later section leaves out a group it has nothing for. It adds `### Security` where a hole was closed, and `### Breaking` where `versioning.md` calls a change breaking, which is every removed line of the surface page but one whose replacement only takes or lists more. Each bullet under Breaking opens with the old spelling as a span, then says what to write instead and which audience meets it. Reason: the plan's ruling. A list by commit would say what was built, and the first release's reader needs what exists.

18. **The heading carries the release's state, and a test holds it to the version.** Where the top section's version is the project's, its heading ends with a date, `(2027-01-15)`. Where it is later than the project's, it ends with `(unreleased)`. It is never earlier. So the release commit cannot forget the date. Every span of the top section written `` `vfs.Name` `` is an exported name, and every span written `` `name()` `` is a method of `VirtualFileSystem` or an exported function. The first span of a bullet under `### Breaking` is left out of that check, because it may be a name that is gone. Every link of the file begins `https://`, and one into this repository's `main` names a file of the tree. Names in older sections are not checked, because a later release may lawfully remove a name.

19. **After 0.1.0, a pull request that changes the surface adds its line to the top section in the same commit**, under `### Breaking` where decision 17 says so. The release standard says so, and item 4 of the checklist in `context/standards/landing.md` (`:76`) changes one clause: the release takes its notes from `CHANGELOG.md`, and no longer from the landing notes' last line. The body of the GitHub release is the version's section, copied. `.github/workflows/lint.yml` gains `CHANGELOG.md` in both its lists of paths, so a change of the notes alone runs the test of decision 18, and Lint runs on `main` for every release commit, which dates the heading. Reason: the landing notes and `Spec:` trailers the standard reads today belong to the earlier pipeline, and a work branch writes neither.

### The benchmark

20. **`scripts/benchmark_release.py` measures an installed release and prints the page `documentation/reference/benchmarks.md` on standard output.** Its arguments are `--postgres-url URL`, which may be given more than once, `--files`, 10,000 by default, and `--calls`, 200 by default. It always measures SQLite in a temporary file, and each server in a schema of its own, `vfs_b_<12 hex>`, dropped at the end. It writes no file: the page is made by redirecting it.

21. **It refuses a vfs that did not come from the index**, exit 2, "vfs was not installed from the package index". The test is that the distribution has no `direct_url.json`: an installer writes one for a path or an editable install (PEP 610), and the checkout's has one (EXECUTED). Reason: R9 asks for numbers from the published wheel, and a number from a debug build of the engine would mislead.

22. **What it measures.** One caller, one call at a time, through `AsyncVirtualFileSystem`, with the root closed and the caller granted `read_write` at `/`, so every call pays for its rights.

    | Row | The call |
    |---|---|
    | A batch | one `write` of `--files` new files in 100 folders, each into an empty storage, three times over; the middle time |
    | A read | `read` of one file of 4 KB |
    | A search by text | `grep` for two words that ten files hold, over the whole storage, after a `rebuild` |
    | A write | `write` of 4 KB over an existing file |

    The files are made from a fixed seed: 80 lines of ten words out of 5,000, about 4.6 KB. Each of the last three rows runs 20 times unmeasured and then `--calls` times, over other files each time. The page gives the median, the 95th percentile, and the statements sent: the commonest count and the largest. On asyncpg the rows of a bulk insert travel by `COPY`, outside a statement, so those are counted beside them.

    Reason for two counts: on SQLite the same `read` sent 2 statements once and 4 twice, because the step that keeps the planner's statistics rides on some calls (EXECUTED). The counts of the probe, on 2,000 files:

    | Call | SQLite | Postgres 16 |
    |---|---|---|
    | One batch of 2,000 | 22 | 16, and 6 `COPY` |
    | A read | 2 to 4 | 3 |
    | A search by text | 10 to 12 | 9 to 10 |
    | A write over an existing file | 13 to 19 | 10, and 3 `COPY` |

23. **The page says what the numbers are of**: the version, the date, Python, the engine's version, pgvector's, the processor count, the operating system, that the server ran on the same machine, and that this is one caller. It ends with the command that made it, broken over lines of at most 64 characters, the width a page's blocks are held to. It has no claim beside another product. Reason: a number with no conditions is read as a promise.

24. **The script's own statements are none of vfs's budgets.** It is a tool under `scripts/`, ships in no wheel, and no test times it.

### The release standard

25. **`context/standards/release.md` is rewritten to these sections, and no other.** It keeps its place, since `context/standards/` holds the standards in force.

    | Section | What it says |
    |---|---|
    | the opening | the package's two names; a release is cut from `main` by a person; no pre-release is planned, though `scripts/bump_version.py` can write one |
    | `## What may change in a release` | one line and a link to `documentation/reference/versioning.md`; the classifier's three thresholds, as today; the rule of decision 19 |
    | `## What publish.yml proves` | the table of decision 2; that a dispatch does all of it and uploads nothing; that no release follows a change to the workflow without one |
    | `## Permanent facts` | five wheels and an archive; no musl wheel, and why; the archive needs a C compiler and the WebAssembly target; the README and the page tests ship and run before the version is set; `0.0.x` is on PyPI, is not yanked, and shares nothing with 0.1.0 |
    | `## The steps of a release` | decision 26 |
    | `## The audit's record` | today's text on the shape of the record, unchanged but for its example version |
    | `## When something fails` | decision 27 |
    | `## Don'ts` | today's list, less the lines on alphas and on the change log |

    It names no person. The stage table, the hold, the four server engines and the install table are deleted. Git keeps them.

26. **The steps of a release are these eight**, the plan's six with the move to `main` and the closing chores written out:

    1. **The audit.** The full security audit runs on `dev` with every part landed. A confirmed finding at critical or high is fixed first. `THREAT_MODEL.md` is one of its inputs. The audit reads it against the tree and renews its line `Checked against the code on`.
    2. **The release commit**, `build: release X.Y.Z`, by a pull request to `dev`. After 0.1.0, `git diff <last tag> -- documentation/reference/public-surface.md` is read first. A removed line asks for a minor release and a line under Breaking, unless the line that replaces it only takes or lists more; `versioning.md` says which, and which added lines ask for one too. The commit holds the version and the lock (`scripts/bump_version.py` writes both, with `--minor` for 0.1.0, and later with `--patch` or `--minor` as the diff asks), the classifier where a threshold is crossed, the date in the change log's heading, and for 0.1.0 `COMMITTED_FORMAT_VERSION`, set to the value of `SCHEMA_FORMAT_VERSION`, with the file `tests/fixtures/stored_formats/<that number>.json`, which `uv run python -m tests.support.stored_formats` writes. A test fails for each of these that is left out. No test reads the diff against the last tag.
    3. **`dev` moves to `main`**, and Tests, Dialect tests and Lint are green there.
    4. **The rehearsal.** `publish.yml` is dispatched on `main`. It is green, and `gh run view <id> --json headSha` is the commit `main` is at. Nothing lands on `main` between this step and the next. The `pypi` environment admits `main` as well as release tags; where it does not, a person adds `main` in the repository's settings before this step. Before the tag, `gh api repos/ClayGendron/vfs/private-vulnerability-reporting` answers `{"enabled":true}`; where it does not, a person turns the setting on first.
    5. **The release.** `gh release create vX.Y.Z --target <that commit> --title vX.Y.Z --notes-file <the section>`. This makes the tag, and the run on it proves the files again and uploads them.
    6. **The index.** `prove-release.yml` is dispatched with the version. It is green.
    7. **The numbers.** The benchmark is run from the published package on a quiet machine. The page, its line in the navigation and its line in the README are one pull request.
    8. **What is left for a person after 0.1.0 alone.** The older site on GitHub Pages is taken down in the repository's settings. The "Project stage" section of `AGENTS.md` is rewritten, as it says of itself.

27. **What a failure costs, by where it happens.** Before the tag: nothing; it is fixed on `dev`, and step 3 is taken again. On the tag's run, from outside the code, such as a runner that died: the failed jobs of the same run are run again, over the same files. On the tag's run, from the code: nothing was uploaded, the tag stays, and the next patch release is cut. After the upload: the release is yanked on PyPI by a person where it does harm, and the next patch release is cut. A release is never deleted and made again. Reason: it is today's rule, with the case of a failure before the upload added.

## Cost

Nothing here runs in a verb, a write or an index pass, so no multiplier of the reference deployment applies. No statement, table, index or lock is added to the product.

- **A release or a rehearsal** adds eleven jobs after the build: five of about 1,739 tests, one of about 4,890, and five short ones, one of which compiles the package. A leg from a wheel compiles nothing. INFERRED: the run lasts as long as the slowest Postgres leg after the slowest wheel, which today would be under an hour.
- **The ordinary suite** gains 16 tests of the short set, eight of them on Postgres, and about 25 of files, pages and workflows. One writes 10,000 files and is marked `slow`.
- **`check_release_files.py`** reads five wheels of about 15 MB each, one member at a time, and keeps hashes.

## Left as it is

- The build matrix, its runners and its manylinux tags; the size gate and its two twins.
- `scripts/check_release_tag.py` and `scripts/bump_version.py`. The latter's `--pre` stays, unused.
- The version, the classifier and the lock: the release commit's.
- The tutorial's sentence on the tested versions (`documentation/tutorials/keep-your-files-in-a-database.md:120`), which is true; it gains a link to the page.

## Tests

Each is written first and fails on the tree as it is. The Postgres rows run in `test-dialects.yml` and in the new legs.

`tests/storage/test_short_set.py`, each `[sqlite]` and `[postgres]`:

| Test | What it holds |
|---|---|
| `test_a_file_is_written_read_listed_and_found` | `write`, `read`, `ls`, `glob` and `grep` give the body and the path |
| `test_a_ranked_search_answers_after_an_index_pass` | `rebuild`, then `search` returns the file that holds the words |
| `test_the_text_of_a_document_is_found` | a `.docx` written as bytes is found by `grep` after `rebuild` |
| `test_a_code_file_is_parsed_by_a_worker` | a `.py` file of 100 small functions, more than one chunk, `/other.md`, and `/a.md` that links `other.md` are written; the answer of `rebuild` holds no record whose `data["leg"]` is `grammar`, and `traverse("outbound", "/a.md")` reaches `/other.md` |
| `test_a_line_of_the_shell_runs_as_its_caller` | `cat /a.md \| wc -l` prints 1 and exits 0 |
| `test_a_caller_with_no_grant_is_told_nothing_is_there` | `read` answers `vfs.not_found`, and `glob` and `grep` answer no path: the leak test |
| `test_a_deleted_file_comes_back_and_outlives_the_process_that_wrote_it` | `delete`, `restore`, `close`, and a second storage reads the body |
| `test_ten_thousand_files_land_in_one_call` | 10,000 rows, marked `slow` |

`tests/scripts/test_check_release_tag.py`:

- `test_no_file_is_uploaded_before_every_leg_passes`: `publish` needs every other job, no job has `continue-on-error` or an `if` that runs after a failure, and `publish` uploads what it downloaded.
- `test_the_one_upload_runs_on_a_release_alone`: exactly one step runs `uv publish` without `--dry-run`, and its `if` names the release event; the other runs where that is false.
- `test_the_wheel_is_proven_on_every_tested_postgres`: the matrix equals the services of `docker/compose.test.yml` by version, service and port, and the step runs `scripts/prove_wheel.sh` with `-m postgres`.
- `test_every_file_that_is_built_is_run`: the names of the `platforms` rows and `linux-x86_64` together are the names of the `wheels` rows and `sdist`: each wheel's row on the runner that built it, and the archive's on `ubuntu-24.04`. The job sets `PROVE_SHORT` to 1, and no other job does.
- `test_every_locked_package_a_job_installs_has_a_wheel_for_its_platform`: it walks `uv.lock` as the probe does, with `packaging` for the markers and the tags, and names each package with no wheel. The short set, its extras and tools read from the text of `scripts/prove_wheel.sh`, is walked for the five platforms on Python 3.13; the whole set for Linux x86-64 on 3.13 and 3.11. The walk takes the lock as an argument, and a made lock whose one package has a macOS wheel for arm64 alone is named for macOS on Intel. A change of `uv.lock` alone starts no test workflow, so such a change is caught by the rehearsal, or by the next change of code.
- `test_the_index_run_takes_a_version_and_expands_none_in_a_shell`: `prove-release.yml` has one required input, no `run` text holds `inputs.`, and both jobs check out the tag.

`tests/scripts/test_check_release_files.py`, on small made archives: a whole release passes; a missing wheel, two wheels of one platform, no archive, a second version, a changed Python file and an absent one each give one line that names the file and exit 1; a changed `_native` gives none; the index comparison names a file on one side alone and a changed hash, over given mappings and with no network.

`tests/test_suite_guards.py`:

- `test_a_run_that_asks_for_the_installed_vfs_refuses_the_checkouts`: a child run with `VFS_TEST_INSTALLED=1` ends with a usage error that names `src/vfs`; without the variable it runs. Where the suite's own vfs is an installed one the test has nothing to refuse, and the legs do not select it.
- `test_the_proof_script_installs_vfs_before_any_test_tool`: in `scripts/prove_wheel.sh`, the import check stands after the install of vfs and before the install of the test tools, the `dev` group is their default, `VFS_TEST_INSTALLED=1` is on the `pytest` line, `--only-binary :all:` is in the held options of a wheel and of a version from the index, and `uv run` and `uv sync` are nowhere.

`tests/documentation/test_supported_engines_page.py`, which carries part 7's marker `pages`, so a change of the page alone runs it:

- `test_the_table_has_one_column_for_each_profile_and_the_floor`: the Profile row is `PROFILES` and `GENERIC.name`.
- `test_each_cell_is_what_the_profile_declares`: vector search, creates, both isolations, the paths in one statement and the oldest version, for each column. The number of paths is `membership_budget(profile, dialect.insertmanyvalues_max_parameters)`, over the dialect of a storage built for each column and never connected. It also reads the Class row, each name an export of `vfs` whose storage resolves to that column's profile, and the Install row, whose extra is a key of `[project.optional-dependencies]`.
- `test_the_withheld_calls_are_those_the_floor_withholds`: the difference between the capabilities of a storage at `FLOOR_URL` (`tests/support/floor_dialect.py`) and of `InMemoryStorage`. A `SQLiteStorage` and a `PostgresStorage` that are never connected are compared the same way, and their cells say none.
- `test_the_tested_versions_are_one_list`: the page, the README and the compose file.

The rows Meant for and Extension are prose and have no test, and so are the cells "the SQLite that Python carries", "none" and "not checked" of the two rows on versions.

`tests/scripts/test_benchmark_release.py`: the script exits 2 on the checkout's editable install; its measuring function, over an `InMemoryStorage` with 50 files and 3 calls, gives the four rows with counts above zero; the page drawn from given rows holds each number, every condition of decision 23 and the command. No test reads a time.

`tests/lint/test_code_shape.py`:

- `test_the_readme_tells_the_truth_after_the_yank` is renamed `test_the_readme_installs_what_the_index_serves`. Its two lines on the install become: the README holds `pip install vfs-py` on a line of its own, and holds neither `--pre` nor `0.1.0a1`. The lines parts 7 and 10 leave in it stay, and so does part 7's marker.
- `test_the_standards_agree_with_the_tree`: `release.md` must hold `workflow_dispatch`, `musl`, `CHANGELOG.md`, `public-surface.md`, `prove-release.yml`, `benchmark_release.py`, `COMMITTED_FORMAT_VERSION`, "never lands while" and "Blocks the release"; it must not hold `0.1.0b1`, `--prerelease`, "fourteen days", "The workflow runs no tests" or `docs/how-to/install.md`, beside the four words refused today.
- `test_the_changelogs_top_section_names_the_version_and_only_real_names`: decision 18, with a made text for each of its refusals, and one that passes: a bullet under `### Breaking` that opens with a name no longer exported.
- `test_the_lint_workflow_covers_context` asks for `CHANGELOG.md` in both lists of paths. Part 10 has already added `CONTRIBUTING.md` to both lists and to the test, and those entries stay.

The existing tests that change: `test_the_publish_workflow_runs_the_check_first_in_every_job`, whose last check of the `publish` job's `if` moves to the test of the one upload; and the three lint tests above.

**Before the pull request is marked ready**, `publish.yml` is dispatched on the work branch, which GitHub allows because the file of that name is already on `main`. It is green, the publish job included, or the environment's rules are named as the reason that job did not run. The run's id is in the pull request. This is what R2 has waited for.

## Scope

In:

- `.github/workflows/publish.yml`; `.github/workflows/prove-release.yml`, new; one path in both lists of `.github/workflows/lint.yml`
- `scripts/prove_wheel.sh`, `scripts/check_release_files.py`, `scripts/benchmark_release.py`, new
- `tests/conftest.py`: the guard of decision 6
- The test files above
- `documentation/reference/supported-engines.md`, new; `documentation/navigation.json`; one link in the tutorial
- `README.md`: the install lines and the engine section
- `CHANGELOG.md`, new; `context/standards/release.md`; one clause of `context/standards/landing.md`; one line of `context/standards/README.md` on where the notes come from
- `docker/README.md`: one sentence, that a release runs the same servers
- The state sentence at the head of this page and of the plan, in the form [part 10](part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md)'s decision 18 gives, as the last commit of this pull request; the rows of both in `data/heads.json` change with them

Out:

- The release itself, and `documentation/reference/benchmarks.md`: steps 1 to 8 of the standard.
- Yanking 0.0.x: choice 9 of the plan.
- `test.yml` and `test-dialects.yml`: draft #152 and part 7. That draft also restructures `lint.yml`; whichever lands second keeps the one path added here.
- The two tests known to fail for reasons outside the code: [the close out of budget](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md) is built first if the dispatch meets it.
- Attestations, signing beyond what `uv publish` does by default, and a software bill of materials beyond the one maturin writes.

## Earlier decisions this reverses

- D6's order, by which the legs ran only once a release was on the index, and its criterion 3, a run against a beta.
- D1's place for the full matrix, the README. The README holds three rows and the page holds the rest.
- R9's place, a memo under `context/research/`, and R4's four engines.
- The release standard's stages, its hold, its rule that there is no `CHANGELOG.md`, and its notes made from `Spec:` trailers.
- In the plan, three refinements: only the Linux x86-64 wheel runs the full legs; the release commit also dates the change log; and `test-dialects.yml`, which the plan gave to this part, is left as it is. The plan has carried all three since 2026-12-25.

## Not checked

- **No wheel was built or installed.** The stand-in of the probe is a copy of the checkout's package. The artifacts of run 51099388293 could not be downloaded from here.
- Whether the Python of the five wheels is the same bytes. The comment in `publish.yml` says so and nothing has compared them. The first dispatch does; if a file differs for a good reason, it is named in the script beside `_native`.
- Whether the source archive builds. It has not been tried since the shell's module joined the package.
- Whether the short set passes on macOS, on Windows and on Linux for ARM. Two other parts of the suite do run on the first two. A grammar worker started from a wheel was tried on none of them.
- Whether PyPI trusts the workflow today, and what rules the `pypi` environment has. The rehearsal answers the first, and step 4 says what to do where the second stops it.
- `scripts/prove_wheel.sh` was checked for syntax and its export command was run. The rest of it was not, the smaller set of `PROVE_SHORT` included: that set was read off the lock, and its imports were tried by refusing every other package in the checkout's environment. The YAML draft was parsed and never run by GitHub.
- `prove-release.yml` cannot be dispatched until its file is on `main`, and the first version it can check is 0.1.0. Its script's comparison is held by unit tests until then.
- Only Postgres 16 was run, and no time was measured. In one run of the installed-copy probe, on a loaded machine, one Postgres test failed with its cause unprinted; it passed alone and in the next run.

## Choices to confirm

1. **Which files run the full storage tests.** The Linux x86-64 wheel alone with a short set on the rest; or the Linux ARM wheel on Postgres too, for five more legs; or a Postgres installed on the macOS and Windows runners by other means. Taken: the first. The compiled part holds no code for one database, and a leg can be added in a line.
2. **Whether a red platform stops the release.** It does, or that one wheel is left out. Taken: it stops. A release with a wheel missing sends those readers to the source archive, which needs a compiler, and the README says otherwise.
3. **Whether the README's install line changes before the release.** At this landing, or in the release commit. Taken: at this landing, because the lint test and the line then change in reviewed work, and today's line finds nothing either way.
4. **Whether a dispatch may ask PyPI for a token.** It may, as the rehearsal does, or trusted publishing is first tried by the release itself. Taken: it may. The token is thrown away, and the other side can spend the tag.
5. **Whether the release notes name what each audience gains or list changes by kind.** Taken: by audience, for every section. A later release can go back to kinds by an edit of the standard.

## One line

The files are installed and tested between the build and the upload, the index is held to their hashes, and the engines, the notes, the numbers and the steps of a release are written where a test can hold them.
