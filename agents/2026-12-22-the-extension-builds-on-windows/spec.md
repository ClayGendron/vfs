# The extension builds on Windows

A draft, written on 2026-12-22. It is not reviewed, and nothing is built. It was checked against `fd0e5b39`. It rests on spec 6, the work directory [a program runs inside vfs as its caller](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), which is on the branch `claude/bold-franklin-fj76za` and not on `dev`: that work added the job that showed the fault. The fault is older than spec 6 and stands with or without it. EXECUTED marks a fact that was run, by the source named beside it; READ marks one read in the cited file. No Windows machine was at hand, so every fact of Windows here is from a log of GitHub's runners.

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
- **The author fixed it and has not released the fix.** The registry holds one release, 1.0.0, of 2024-04-09. Commit `9ab738d2` of the crate's repository, of 2024-04-26, passes `/wd4100` to Microsoft's compiler and the old flag to the others. It changes that one file, and its parser, its scanner and its node types are byte for byte those of 1.0.0 (EXECUTED, [the probe](probes/whether_the_fixed_commit_is_the_same_grammar_and_builds.txt)). It builds on Linux beside the locked `tree-sitter` 0.26.13 and parses a stylesheet (EXECUTED, the same probe).
- **The newest commit is another matter.** `5da5ba7`, of 2026-10-05, holds the fix and a parser generated again for version 15 of the grammar format, where 1.0.0 is version 14 (READ).
- **The release workflow fails on Windows today.** It builds `windows-x64` on `windows-latest` (`.github/workflows/publish.yml:31`) from the same dependency. Its last run, by hand on `main` at `4ec36116` on 2026-11-07, failed there at another grammar, `tree-sitter-v` 0.0.4 (EXECUTED in CI, run 42326517501). vfs no longer depends on that one, so the next run would stop at `tree-sitter-scss` (INFERRED).

## The problem

A person on Windows cannot install vfs from source, and a release would have no wheel for them. The upload waits for every wheel (`.github/workflows/publish.yml`, the `publish` job's `needs`), so one platform that does not build stops the release for all. And how a WebAssembly fault is caught differs on Windows, so the two engines of spec 6 have never been run there.

## Decisions

1. **`tree-sitter-scss` is taken from its repository at commit `9ab738d22bb248771d42e8678d1a307d14990df1`**, by `git` and `rev` in `crates/vfs-core/Cargo.toml`. Reason: it is the author's own fix, and it changes no byte of the grammar, so no chunk of a stored `.scss` file changes. The commit's hash fixes what is built, as a version and a checksum do.
2. **The pin holds on every platform.** Reason: a dependency that differs by platform is two builds to test, and the sources are the same.
3. **A comment of at most two lines beside the pin says why it is there and when it goes**: at the first release that holds the fix, once its chunks have been compared.
4. **`windows-latest` joins the matrix of the `engines` job**, and the comment that explains its absence goes (`.github/workflows/test.yml:138-140`). Reason: without a job that builds there, the next grammar with such a flag is found at a release.
5. **The release workflow is run by hand from the branch before the pull request is marked ready**, and its `windows-x64` leg is read. Reason: it builds by another road, `maturin-action`, and a run by hand publishes nothing (`.github/workflows/publish.yml`, its opening comment).
6. **A second fault found behind this one is fixed here if it is a flag or a path of a build**, and is a spec of its own if it is a fault of vfs on Windows. The leg then stays out of the matrix, with the new reason in the comment.

## Cost

One fetch from GitHub in each fresh build. No statement, loop or structure of vfs changes, and the wheel holds the same grammar.

## Tests

- `engines (windows-latest)` builds the extension and passes its two test steps. It was seen failing at the build.
- `wheel windows-x64` of the release workflow, run by hand, makes a wheel.
- `sdist` of the same run makes a source archive, and `pip wheel` of that archive builds on Linux, since a source build now fetches from GitHub.
- The chunking tests under `tests/` and `cargo test -p vfs-core` pass unchanged.

## Scope

In: `crates/vfs-core/Cargo.toml`, `Cargo.lock`, `.github/workflows/test.yml`.

Out: the whole suite on Windows; `aarch64` on Windows; a move to the newest grammar, which can change the chunks of stored files.

## Not checked

- Whether the extension builds on Windows once this flag is gone. The build stopped there, and cargo does not say which crates it had finished, so another crate, the shell's module or the link may fail next.
- Whether either engine, or anything else of vfs, runs on Windows.
- The fixed build script under Microsoft's compiler. It was read, and run on Linux alone.
- Whether `maturin sdist` keeps a dependency named by `git` as it should.
- Whether a release of the crate is planned. The registry and the repository were read on 2026-12-22; its issues were not.

## Choices to confirm

1. **Where the fixed build comes from.** The side taken: the author's commit, pinned. It is one line to undo. Its price is that a build from source needs GitHub as well as the registry. The other sides:
   - Wait for a release that holds the fix. There is none, and the last commit that touched the script before this year is over two years old.
   - Drop the grammar on Windows. A `.scss` file would then be cut into other chunks there than elsewhere, and one database served from two platforms would hold both.
   - Replace it by the grammar of plain CSS, which vfs already holds. The chunks of nested rules would change everywhere.
   - Keep a patched copy of the crate in this repository. It needs no fetch, and puts about 28,000 lines of generated C here to change one.
   - Build with `clang-cl` in the two workflows, by the variable `CC`. No dependency changes, but a person who builds from source on Windows meets the fault still. It was not run.
2. **Whether a release waits for Windows.** The side taken: it does, as the workflow is written. The other side lets the other wheels go out without it, and changes the `publish` job.

## One line

`tree-sitter-scss` is pinned to its author's own fix, which passes Microsoft's compiler a flag it takes, and the `engines` job builds and runs on Windows from then on.
