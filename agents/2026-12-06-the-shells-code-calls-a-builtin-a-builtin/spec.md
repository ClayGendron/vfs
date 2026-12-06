# The shell's code calls a builtin a builtin

A draft, written on 2026-12-06 from [the spec that names a command word a builtin](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md), whose decision 7 changes the words of the documentation and leaves the identifiers. It is not reviewed, and nothing is built. It was checked against `dev` at `57c61c88`. It is short on purpose: it states the work and the choices it leaves.

## The outcome wanted

The code names a command word the shell runs itself a builtin, as the documentation does after the first spec, and keeps "program" for what `exec` runs. A reader of `crates/vfs-shell` and `src/vfs/shell` meets one word for one thing.

## Builds on

- **The first spec, specified and not built.** It rules the word (its choice 2, taken) and changes the docstrings it touches.
- **`exec`, specified and not built** ([its spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), decision 8). It adds the `PATH` search, and with it the first real programs the shell starts. The rename is cheapest beside that build, when the two kinds first meet in the same code.

## What the code does today

The shell's own command words are named "programs" in every layer (READ at `57c61c88`):

- the machine: `ProgramKind` and `Config.programs` (`crates/vfs-shell/src/machine/mod.rs:93`, `:115`), `Shell.programs` (`crates/vfs-shell/src/machine/shell.rs:317`), `run_program` (`crates/vfs-shell/src/machine/exec.rs:1094`);
- the library: the module `crates/vfs-shell/src/programs/`, `programs::NAMES` and `programs::run`;
- the wire and the binding: the start document's `programs` and `host_programs` (`crates/vfs-shell-wasm/src/wire.rs:95`, `:401`), the keyword arguments of `ShellMachine` (`crates/vfs-core/src/shell_binding.rs:95`, `src/vfs/_native.pyi:85`) and the export `SHELL_PROGRAMS` (`crates/vfs-core/src/python.rs:709`);
- the vfs host: `vfs.shell.programs`, `PROGRAMS`, `library_programs()` (`src/vfs/shell/host.py:198`), `REFUSED_PROGRAMS` and `UNKNOWN_PROGRAMS` (`host.py`), and the tests that name them.

## The work

One rename across those layers, with no change of behaviour: the tests and the corpus pass unchanged apart from the names they import.

## Choices to confirm

1. **The new names.** The machine already has a module `builtins` for bash's builtins, so the library's module cannot take that name. Options: `ProgramKind` to `BuiltinKind`, `programs` to `builtins` in data and `vfs_builtins` or `library` for the module; or keep `programs` for the module and rename only the data. Recommended: decided with `exec`'s build, once its program kinds are named.
2. **`REFUSED_PROGRAMS` and `UNKNOWN_PROGRAMS`.** `curl`, `git` and `python3` are names of programs vfs does not run, not builtins. Options: keep "programs" there; or rename them with the rest. Recommended: keep them, since they name programs.
3. **The wire's keys.** Renaming `programs` and `host_programs` in the start document changes a format the module and the binding share. Options: rename both sides in one commit; or keep the keys. Recommended: rename both sides, since both are built from this repository.

## One line

The code calls the shell's command words builtins, as the documentation does, and keeps "program" for what `exec` runs.
