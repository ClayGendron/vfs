# The Rust gates cover every crate on a named toolchain

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `363b6a41`. It was found while building the shell of 0.1.0 ([the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md) and its reviews) and is not needed for 0.1.0.

## The outcome wanted

CI runs clippy, rustfmt and the tests of every Rust crate, on a toolchain the repository names, so a gate that passes on one machine passes on another. The shell's failure words are pinned on the Postgres leg.

## Builds on

- [The engine crate is held clean by clippy and rustfmt in CI](../2026-12-04-the-engine-crate-is-held-clean-by-clippy-and-rustfmt-in-ci/spec.md), a draft, not built. It holds the clippy and rustfmt half of this spec, with two choices it leaves.
- The failure words of landing 6, built: [a damaged file](../2026-12-04-a-shell-line-reads-a-damaged-file-as-an-input-output-error/spec.md), [an unavailable write](../2026-12-03-a-shell-line-whose-write-is-unavailable-prints-a-word-of-its-own/spec.md).

## What the code does today

| Fact | How it is known |
|---|---|
| The repository names no Rust toolchain: there is no `rust-toolchain` or `rust-toolchain.toml`. The Tests job runs on `ubuntu-latest` with the runner's `rustup` stable. | READ, the tree at `363b6a41`; `.github/workflows/test.yml:32-38`. |
| CI runs clippy and rustfmt on `vfs-shell` and `vfs-shell-wasm` only. | READ, `.github/workflows/test.yml:41`; `scripts/ci.sh:62-63`. |
| CI runs `cargo test` on `vfs-shell` and `vfs-shell-wasm` only; `cargo test -p vfs-core` runs in no workflow and not in `scripts/ci.sh`, though `AGENTS.md` asks that it stay green. | READ, `.github/workflows/test.yml:44`; `scripts/ci.sh:64`; no other `cargo test` under `.github/workflows/`. |
| `vfs-core` is built into the wheel by every Python leg, so a compile error fails CI; a clippy warning, a format drift or a failing Rust test of `vfs-core` does not. | READ, the Python legs install the package with `uv sync --all-extras`, `.github/workflows/test.yml:71`, which builds `vfs-core` through maturin. |
| The engine-crate spec records `cargo clippy -p vfs-core` failing with two errors and `cargo fmt -p vfs-core --check` reporting diffs across the crate, executed on 2026-12-04. The shell work reported clippy failing on Rust 1.97 and rustfmt reformatting 18 files. | READ, the engine-crate spec's facts; neither was run for this spec. |
| `tests/shell/test_engines.py` has no test of a failure word: no damaged file, no unavailable write, no busy mount on the Postgres leg. The damaged-file spec states its end-to-end pin on a SQLite file is not built. | READ, `tests/shell/test_engines.py:82-170`; the damaged-file spec's status line and `:27`. |
| The CI suite's wall time was reported between 13 and 19 minutes on unchanged code during this work; a slowdown first seen at `ef54e115` was not reproduced. | Reported by the work, not measured for this spec. |

## The problem

A gate that runs on an unnamed toolchain changes when the runner image does: a new clippy lint turns a green tree red with no change of code. A crate whose tests run nowhere in CI can go red unseen, and `vfs-core` holds the engine kernels whose parity tests pin the oracles. The failure words are pinned only on in-process SQLite; the Postgres errors that map to them (a lost connection, an integrity refusal) are not exercised.

## Decisions

1. **The repository names its toolchain in `rust-toolchain.toml`, with the `clippy` and `rustfmt` components and the `wasm32-unknown-unknown` target.** The channel is the stable release current when it lands, and moves by a change of its own. Reason: a pinned gate changes only when the tree does.
2. **CI runs `cargo test --release -p vfs-core` in the Tests job, and `scripts/ci.sh` runs it.** Reason: `AGENTS.md` asks for it green; nothing holds it.
3. **The clippy and rustfmt half is decided by the engine-crate spec.** Reason: one spec per decision; this one waits on it for the gate's lines.
4. **The failure words are pinned on `ENGINES` in `tests/shell/test_engines.py`: a damaged body prints `Input/output error`, an unavailable write prints its word, a mount point removed recursively prints `Device or resource busy`.** Reason: each word is mapped from a storage's refusal, and the storage is the engine.

## Tests

- The Tests job: `cargo test --release -p vfs-core` passes.
- `tests/shell/test_engines.py`: the three failure-word tests over `ENGINES`, the Postgres leg on the pull request's job.

## Scope

In: `rust-toolchain.toml`, `.github/workflows/test.yml`, `scripts/ci.sh`, `tests/shell/test_engines.py`. Out: the clippy and rustfmt fixes of `vfs-core`, the engine-crate spec.

## Not checked

- No cargo command was run: other builds were running on the machine. The clippy failure on 1.97 and the count of 18 reformatted files are carried from the work's report and the engine-crate spec, not reproduced.
- Whether `cargo test -p vfs-core` passes today.
- The CI wall times; no workflow run was read.

## Choices to confirm

1. **Pin a channel, or keep `stable`.** Side taken: pin, since a pinned file is removed in one line. The other side keeps the newest lints at the cost of red runs on unchanged code.

## One line

Every crate's gates run in CI on a toolchain the repository names, and the shell's failure words are pinned on Postgres.
