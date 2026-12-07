# `jq` is built into the shell as a filter every line can use

Held on 2026-12-06, the day it was written: later that day a project outside this repository, wasiverse, was accepted as a core dependency of vfs (ruling 73 of [the write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md)). It is one harness that runs WebAssembly programs and a set of command-line programs compiled to WebAssembly, the real `jq` among the candidates. Whether `jq` is built into the shell, as the ruling below has it, or comes from wasiverse and is run by `exec`, is ruled again when the list of programs is in. Nothing here is built until then.

A draft, written on 2026-12-06 from a ruling of that day. It is not reviewed, nothing is built, and no implementation was read. The facts were probed on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs`, built on `dev` at `64179203`. It is short on purpose: it states the ruling, the facts that show the work, and the choices it leaves, the first of which is a measurement.

## The outcome wanted

In any line, `cat report.json | jq -r '.items[] | .name'` prints the names, one a line, as the caller, with no call of a verb beyond the `read` that `cat` makes. `word_count --json '{"text":"hi"}' | jq .count` reads a tool's JSON output in the same line. `jq` is found with no search of `PATH`, costs no gated call, and is ended by the line's own budgets.

## The ruling

**Ruled on 2026-12-06: a filter every vfs wants is built into the shell, and `jq` is built in for 0.1.0** (ruling 8 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), ruling 54 of [the write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md)). The test given with it: a thing is built in when it needs only its words and its input, when every vfs wants the same one, and when vfs can carry it; it is kept apart, behind `exec`, when it lends authority, belongs to one deployment or one caller, brings its own runtime or must be replaceable as a file. Building `jq` in after 0.1.0, and keeping it a stored WebAssembly program for 0.2, were offered and not taken.

## Builds on

- **The shell's own module, built.** Twenty-three names run inside the shell's WebAssembly module, among them `sort`, `sed`, `tr`, `cut` and `wc` (run on 2026-12-06: `library_programs()`). They do no input or output of their own and are ended by the line's fuel, memory and deadline (`documentation/reference/shell.md`, "How a Line Runs").
- **The case for a JSON filter, read.** [The code-mode memo](../2026-11-23-code-mode-prior-art/2026-11-23-code-mode-keeps-the-tool-catalog-out-of-the-context-and-vfs-can-add-search-and-authority-to-it.md), section 9 item 8, asks for "a JSON program on the pipe" so that a line can carry a structured result between calls, and notes that every measured win of a shell over code had `jq` one command away.

## What the code and the roadmap hold today

- Run on 2026-12-06: `echo '{"a":1}' | jq .a` ended with status 127 and `bash: line 1: jq: command not found`. `awk` answered the same.
- The roadmap leaves `jq` and `awk` out of the 0.1.0 program table (D34) and plans both for 0.2 as stored programs under a generic WebAssembly host (T6, `context/standards/roadmap.md:846`). The ruling reverses both for `jq`.
- The wheel is held under 50 MB by the gate (`scripts/ci.sh:25`), half of the index's cap.

## Not checked

- What a `jq` implementation adds to the shell's module and to the wheel, and what the wheel weighs today. This is the first step, before any other part of this spec is written out.
- Which implementation. One written in Rust is known by name from the code-mode memo; its licence, its size, whether it builds for the shell's WebAssembly target, how it meters its own work and where its language differs from `jq` were not read. A dependency the build installs is not a reference clone; a clone made to study it is, and is never copied from.
- Whether a filter's own loop can be ended by the line's fuel and memory limits, as the built-in utilities are, or needs a budget of its own.
- What `input`, `inputs`, `$ENV`, `env`, `now`, `--slurpfile` and `--rawfile` mean in a shell whose every file read is a `read` as the caller and whose environment is the line's.
- Whether `awk` passes the same test. No implementation was looked for.

## Choices to confirm

1. **Whether it fits.** Not taken: it follows the measurement. A filter that takes a large share of the wheel's budget goes back for a ruling.
2. **How close to `jq`.** Recommended: the shell's rule for its other programs, which print what the original prints for every form served and refuse any other form in words (`documentation/reference/shell.md`, "The Programs"), with the differences of the implementation named on the reference page. The other side takes the implementation's own behaviour as the contract.
3. **Which options are served.** Recommended to start: `-r`, `-c`, `-e`, `-s`, `-n`, `-j`, `--arg`, `--argjson` and `--tab`, with file operands read by `read` as `cat` reads them. `--slurpfile` and `--rawfile` follow what the fourth item under "Not checked" finds.
4. **`awk`.** Not taken. The same test applies, and nothing is known of its cost.

## One line

`jq` joins `sort` and `sed` inside the shell for 0.1.0, so a line can filter JSON with no gated call, and the first step is to measure what it adds to the wheel.
