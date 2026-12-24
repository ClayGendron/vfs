# The extension builds on Windows

Written on 2026-12-22 and built the same day, on the branch `the-extension-builds-on-windows` (pull request 147), which is cut from `claude/bold-franklin-fj76za` at `8dca26db`. The branch was first named `claude/relaxed-volta-6rlm4w`, with pull request 145, and the runs cited below are that branch's, over the same commits. Its text is not reviewed; its code is, in [the code review](code-review.md). What the build found is under [What the build found](#what-the-build-found). It was checked against `fd0e5b39`. It rests on spec 6, the work directory [a program runs inside vfs as its caller](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), which is on the branch `claude/bold-franklin-fj76za` and not on `dev`: that work added the job that showed the fault. The fault is older than spec 6 and stands with or without it. EXECUTED marks a fact that was run, by the source named beside it; READ marks one read in the cited file. No Windows machine was at hand, so every fact of Windows here is from a log of GitHub's runners.

## The outcome wanted

`uv sync` builds the extension on Windows. The `engines` job passes on `windows-latest`, and the release workflow makes its `windows-x64` wheel.

## Builds on

- [Part 2](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md) of spec 6, built on the branch and not on `dev`. Its decision 23 is the `engines` job, whose steps were kept ready for Windows.
- The release workflow, `.github/workflows/publish.yml`, and the grammars of the chunker in `crates/vfs-core/Cargo.toml`, both on `dev`.

## What was found

- **The build stops at `tree-sitter-scss` 1.0.0.** The compiler answers "Command line error D8021 : invalid numeric argument '/Wno-unused-parameter'" (EXECUTED in CI, the `windows-latest` leg of the `engines` job at `fcec3d10`, run 50982534002, job 157393792186).
- **The cause is one line of that crate's build script**, `c_config.flag("-Wno-unused-parameter")` (READ, `bindings/rust/build.rs:5` of the released crate). It hands the flag to every compiler.
- **No other grammar vfs depends on does this.** Every other `-W` flag in their build scripts is passed by `flag_if_supported`, which asks the compiler first, or, in `tree-sitter-less`, only where the compiler is not Microsoft's (READ, the scripts in cargo's registry folder).
- **vfs asks for the crate at `crates/vfs-core/Cargo.toml:80`**, locked at `Cargo.lock:1447`, and uses it in one place, `tree_sitter_scss::language()` (`crates/vfs-core/src/chunk.rs:99`).
- **The project fixed it and has not released the fix.** The registry holds one release, 1.0.0, of 2024-04-09. Commit `9ab738d2` of the crate's repository, of 2024-04-26, passes `/wd4100` to Microsoft's compiler and the old flag to the others. It changes that one file, and its parser, its scanner and its node types are byte for byte those of 1.0.0 (EXECUTED, [the probe](probes/whether_the_fixed_commit_is_the_same_grammar_and_builds.txt)). It builds on Linux beside the locked `tree-sitter` 0.26.13 and parses a stylesheet (EXECUTED, the same probe).
- **The newest commit is another matter.** `5da5ba7`, of 2026-10-05, holds the fix and a parser generated again for version 15 of the grammar format, where 1.0.0 is version 14 (READ).
- **The release workflow fails on Windows today.** It builds `windows-x64` on `windows-latest` (`.github/workflows/publish.yml:31`) from the same dependency. Its last run, by hand on `main` at `4ec36116` on 2026-11-07, failed there at another grammar, `tree-sitter-v` 0.0.4 (EXECUTED in CI, run 42326517501). vfs no longer depends on that one, so the next run would stop at `tree-sitter-scss` (INFERRED).

## What the build found

- **The extension builds on Windows and both engines run there.** With the pin of decision 1, `engines (windows-latest)` built the extension in 14 minutes and passed: 3 tests of `tests/programs/test_two_engines.py` and 1 skipped, the one that needs `fork`, which Windows has not; and 92 tests of the shell's budgets and traps (EXECUTED in CI at `929fc060`, run 51098688706, job 157787701240). No second crate failed under Microsoft's compiler, and `engines (macos-latest)` passed in the same run, 4 and 92.
- **The release workflow could not check out on Windows.** Its `windows-x64` job stopped before any build: "unable to create file agents/2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-10-…: Filename too long" (EXECUTED in CI at `4667fb89`, run 51098964689, job 157788663169). The path is 253 characters and Windows allows 260 with the folder of the checkout before it. The file is on `dev`, so a release from `dev` stops there too (READ). The `engines` job sets `core.longpaths` before its checkout and the release workflow did not. Decision 7 is the cure.
- **With that step the release workflow builds every wheel.** `wheel windows-x64` made `vfs_py-0.0.22-cp311-abi3-win_amd64.whl`, about 15 MB, in 13 minutes; the two Linux wheels, the two macOS wheels and the source archive were made in the same run, and `publish` was skipped (EXECUTED in CI at `88494065`, run 51099388293). Both Linux wheels are built in a container, and cargo fetched the grammar from GitHub there.
- **The workflow could not be started by hand where this was built**: GitHub answered 403 to the request. It was run by a `pull_request` trigger added to the branch for the proof and taken out again; the trigger is in no commit that lands.
- **`maturin sdist` keeps the dependency as it is written.** The archive's `crates/vfs-core/Cargo.toml` names the grammar by `git` and `rev`, and its `Cargo.lock` holds the commit. A wheel built from the unpacked archive on Linux fetches the commit and builds (EXECUTED, `uv build --wheel` of the archive made at `929fc060`).
- **A build from source fails where GitHub cannot be reached**, as behind a mirror of the registry alone. With every registry crate at hand and the commit not, cargo ends at once with "failed to load source for dependency `tree-sitter-scss`" (EXECUTED by the code review, `--offline` over a cargo home that held the registry alone). The install page now says that both must be reachable.
- **The registry holds the fix under another name.** `cortexkit-tree-sitter-scss` 1.0.1, published by another party, is 1.0.0 with the project's fixed build script: every file of the crate but its manifest, its readme and that script is byte for byte the file of 1.0.0, and the script is the one of commit `9ab738d2` (EXECUTED, `diff -r` of the two unpacked crates and `diff` against the commit). Its library is named `tree_sitter_scss`. It is one more side of the first choice below.

## The problem

A person on Windows cannot install vfs from source, and a release would have no wheel for them. The upload waits for every wheel (`.github/workflows/publish.yml`, the `publish` job's `needs`), so one platform that does not build stops the release for all. And how a WebAssembly fault is caught differs on Windows, so the two engines of spec 6 have never been run there.

## Decisions

1. **`tree-sitter-scss` is taken from its repository at commit `9ab738d22bb248771d42e8678d1a307d14990df1`**, by `git` and `rev` in `crates/vfs-core/Cargo.toml`. Reason: it is the project's own fix, taken into its repository's default branch, and it changes no byte of the grammar, so no chunk of a stored `.scss` file changes. The commit's hash fixes what is built, as a version and a checksum do.
2. **The pin holds on every platform.** Reason: a dependency that differs by platform is two builds to test, and the sources are the same.
3. **A comment of at most two lines beside the pin says why it is there and when it goes**: at the first release that holds the fix, once its chunks have been compared.
4. **`windows-latest` joins the matrix of the `engines` job**, and the comment that explains its absence goes (`.github/workflows/test.yml:138-140`). Reason: without a job that builds there, the next grammar with such a flag is found at a release.
5. **The release workflow is run from the branch before the pull request is marked ready**, and its `windows-x64` leg is read. Reason: it builds by another road, `maturin-action`, and a run that is not a release publishes nothing (`.github/workflows/publish.yml`, its opening comment and the `publish` job's `if`).
6. **A second fault found behind this one is fixed here if it is a flag or a path of a build**, and is a spec of its own if it is a fault of vfs on Windows. The leg then stays out of the matrix, with the new reason in the comment.

7. **Each wheel job of the release workflow sets `core.longpaths true` and `core.autocrlf false` before its checkout**, as the `engines` job does. Reason: the checkout fails on Windows without the first, which is a path of a build under decision 6. The second keeps each file as it is stored, where git on Windows would end every line of a text file with two bytes, so the Windows wheel holds the bytes of the other wheels.

## Cost

One fetch from GitHub in each fresh build. No statement, loop or structure of vfs changes, and the wheel holds the same grammar.

## Tests

Each was run, and the runs are named under What the build found.

- `engines (windows-latest)` builds the extension and passes its two test steps. It was seen failing at the build, and passes.
- `wheel windows-x64` of the release workflow makes a wheel. It was seen failing at its checkout, and passes.
- `sdist` of the same run makes a source archive, and a wheel built from that archive builds on Linux, since a source build now fetches from GitHub.
- `cargo test -p vfs-core` passes unchanged, 172 tests, one of which loads every grammar the chunker names. The suite under `tests/` is the pull request's `test` jobs.

## Scope

In: `crates/vfs-core/Cargo.toml`, `Cargo.lock`, `.github/workflows/test.yml`, and the one step of `.github/workflows/publish.yml` that decision 7 adds. And two tests under `tests/mcp_servers`, `test_search.py` and `test_credentials.py`, which counted the client's own listening GET as a call; the first of them failed on a slow run of this pull request.

Out: the whole suite on Windows; `aarch64` on Windows; a move to the newest grammar, which can change the chunks of stored files.

## Not checked

- Anything of vfs on Windows but the two files of tests the `engines` job runs. The whole suite was not run there.
- What the Windows wheel holds. It was made, and its size read; it could not be downloaded where this was built, so it was not installed or opened, and whether its text files have the stored line endings was not read.
- A clone with git's defaults on Windows. It fails at the same path as the release workflow did (INFERRED from that job, whose checkout was a plain one); the two contributor's guides now give the clone that works.
- Whether a release of the crate is planned. The registry and the repository were read on 2026-12-22; its issues were not.

## Choices to confirm

1. **Where the fixed build comes from.** The side taken: the commit of the project's own repository, pinned. It is one line to undo. Its price is that a build from source needs GitHub as well as the registry. The other sides:
   - Wait for a release that holds the fix. There is none, and the last commit that touched the script before this year is over two years old.
   - Drop the grammar on Windows. A `.scss` file would then be cut into other chunks there than elsewhere, and one database served from two platforms would hold both.
   - Replace it by the grammar of plain CSS, which vfs already holds. The chunks of nested rules would change everywhere.
   - Keep a patched copy of the crate in this repository. It needs no fetch, and puts about 28,000 lines of generated C here to change one.
   - Build with `clang-cl` in the two workflows, by the variable `CC`. No dependency changes, but a person who builds from source on Windows meets the fault still. It was not run.
   - Depend on `cortexkit-tree-sitter-scss` 1.0.1 from the registry, pinned to that version. The same bytes are built, a build from source needs the registry alone, and it is one line. Its price is that the name and its later releases belong to a party that is not the grammar's project; the pin and the lock's checksum hold what was compared.
2. **Whether a release waits for Windows.** The side taken: it does, as the workflow is written. The other side lets the other wheels go out without it, and changes the `publish` job.

## One line

`tree-sitter-scss` is pinned to its project's own fix, which passes Microsoft's compiler a flag it takes, and the `engines` job builds and runs on Windows from then on.
