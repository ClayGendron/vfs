# Spec review: the shell runs the standing program table

One reader, who did not write the draft, read it at `bd9bc4d1` on `dev` in a 20-minute box and reached step 13. Labels: EXECUTED (run), READ (file read), INFERRED (reasoning). Probes: every named program run through the reference host (`MemoryHost`) by a new test file, before any code changed (EXECUTED); the reply the host gives to a `List` request (READ, `crates/vfs-shell/src/machine/mod.rs`, `Entry`); what the vfs host answers to `value` (READ, `src/vfs/shell/host.py`, `_value`).

## Status of each named program at `bd9bc4d1`

EXECUTED, through `crates/vfs-shell/tests/standing_programs.rs` run before the build: `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and `which` print `command not found` and exit 127; `ls -l` and `ls -la` print `ls: invalid option -- 'l'` and exit 2. READ: the library's table (`programs::NAMES`) holds 18 names and none of `basename`, `dirname`, `seq`, `env`, `printenv`, `which`, `sleep`, `timeout`, `date`, `whoami`, `hostname`, `uname`, `nl`, `stat`, `file`, `tree`, `rg`, `xargs`; the vfs host's program table (`src/vfs/shell/programs.py`) resolves none of them either, so each answers 127. The draft's claim holds.

## Findings

- H1 ([Decisions](../spec.md#decisions), decision 5). `ls -l` is to print `kind size_bytes updated_at owner_id version` "from one `ls` of the directory", but the shell's `List` reply carries `name` and `kind` only (READ, `Entry` in `machine/mod.rs`; `_list` in `host.py` drops every other column of the verb's rows). Size, time, owner and version need a wire change in three places (the machine's `Entry`, the WebAssembly wire, the native binding) and the vfs host. The draft does not say so, and a later draft, `agents/2026-11-22-a-file-carries-its-executable-bit/spec.md` decision 4, replaces these columns with GNU's, which needs the executable bit and rights that are not built. Built as written, the build would invent the column set and the wire. Fix: landing 1 prints the one column the rows carry, the kind, and the wire change and the final columns move to a spec of their own that waits on the executable-bit decision.
- H2 ([Choices to confirm](../spec.md)). Whether `sleep` waits is left open. An undecided choice is a High. Fix: decided in the amended spec.
- M1 ([Tests](../spec.md#tests)). "A recorded corpus case for each program" is not countable: no case is named, and the corpus README forbids `date`, `sleep`, `hostname`, `ls -l` and bare `env` in a recorded case, since a record must be a function of the script (READ, `tests/shell/README.md`). Closed by naming each case and each Rust test, and by pinning the forbidden forms in Rust tests over the reference host.
- M2 ([The outcome wanted](../spec.md)). The draft is several landings: pure transforms, host values (a new `value` name per program, in the vfs host and the reference host), a waiting primitive, `xargs` (which runs commands), and `stat`/`file`/`tree`/`rg`. Closed by the cut in the amended spec.
- M3 (decision 2). `whoami`, `hostname` and `uname` have no value the vfs host gives today: `_value` answers `time` and `random` and refuses every other name as `unsupported` (READ). The values and what each prints with none are undecided. Moved to the draft for the rest, where it is decided.
- L1 ([The outcome wanted](../spec.md)). The program table's spec is at `context/specifications/archive/167-the-shell-pipeline-core/spec.md`, not `active/`. Fix text: the archived path.
- L2 (decision 1). `nl` is in spec 167's read-shaped forms (`nl -ba -bt -w -s -v`), not its builtins list; `env`, `printenv` and `which -a` are in its builtins list. Fix text: name the forms by the table's own lines.

## Checked and found clean

- A line stays a function of its replies: the pure programs ask the host nothing but the files named (`nl`), `printenv`/`env` read the line's own exported variables, which its `Config` set, and `which` reads the line's own program table. Nothing reads the real machine (INFERRED, from the crate having no dependencies and no IO).
- Scale: `seq` writes in 4 KiB chunks, so `| head` stops it and the line's `output_bytes` budget ends it (EXECUTED after the build); `nl` holds its input under the line's memory budget as `sort` does (READ).
- `ls -l` costs what `ls` costs: one `Stat` and one `List`, no request per row (EXECUTED after the build, by counting).
- Premortem: (1) the columns ship and the executable-bit spec reorders them, an agent reading by position breaks — accepted while pre-release and named in the amended spec; (2) `sleep` holds a pool worker for its wait — refused by the choice taken; (3) `whoami` leaks the server's user — refused by decision 2 as amended, the value comes only from the vfs host.

## Verdict

Not yet: H1, H2, M1, M2, M3.

## Disposition

- H1: fixed: landing 1 prints the kind column only; the wire change and the full columns are in `agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md`. READ, confirmed.
- H2: fixed: `sleep` ends at once, charging nothing; recorded with its reason in the draft for the rest. READ, confirmed.
- M1: fixed: each case and test is named in Tests. READ, confirmed.
- M2: fixed: the spec is cut to landing 1; the rest is `agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md`. READ, confirmed.
- M3: fixed: moved to the draft for the rest, with what each prints when the host gives none. READ, confirmed.
- L1, L2: fixed as written.

2026-12-04, re-read on the amended draft of the branch `the-shell-runs-the-standing-program-table`: Fit to build.
