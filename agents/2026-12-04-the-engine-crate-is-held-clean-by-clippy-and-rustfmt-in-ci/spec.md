# The engine crate is held clean by clippy and rustfmt in CI, as the shell crates are

A draft, written on 2026-12-04. It is not reviewed, and nothing is built. It was found while the Python import kernel was built on `python-import-statements-are-read-by-an-engine-kernel`, cut from `dev` at `bd9bc4d1`.

## The facts

- CI lints and formats only the shell crates: `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings && cargo fmt -p vfs-shell -p vfs-shell-wasm --check` (`.github/workflows/test.yml:35`). No step runs clippy or rustfmt on `vfs-core`.
- `cargo clippy -p vfs-core --all-targets -- -D warnings` fails on `dev` with two errors (EXECUTED on 2026-12-04): `clippy::match_like_matches_macro` at `crates/vfs-core/src/glob.rs:369` and `clippy::type_complexity` at `crates/vfs-core/src/lexical.rs:957`.
- `cargo fmt -p vfs-core --check` reports diffs across the crate (EXECUTED), first at `crates/vfs-core/src/chunk.rs:26`; the crate's files are written at a width near 130 columns and the repository holds no `rustfmt.toml`, so rustfmt's default width of 100 disagrees with the whole crate.
- The `python` feature's modules (`python.rs`, `shell_binding.rs`) are linted by no run, since a run without the feature skips them and a run with it builds the shell's WebAssembly module.

## The outcome wanted

`cargo clippy -p vfs-core --all-targets -- -D warnings` and `cargo fmt -p vfs-core --check` exit 0 on `dev` and run in the CI Tests job beside the shell crates' step, so a new engine module meets the same bar a shell module meets.

## Choices it leaves

1. A `rustfmt.toml` declaring the crate's existing width, or one reformat of the crate at the default width; the first keeps every blame line, the second matches the shell crates.
2. Whether clippy also runs with `--features python`, which needs the `wasm32-unknown-unknown` target on the runner, as the Tests job already installs.
