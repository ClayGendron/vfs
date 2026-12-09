# Code review of landing 1: five decided fixes to the shell

A fresh review by a model that did not write the change (Claude Opus 5.5). The declared contract is five specs: [every library program returns to its slice](../../2026-12-04-every-library-program-returns-to-its-slice/spec.md), [a lastpipe stage that stops reading ends its writer](../../2026-12-06-a-lastpipe-stage-that-stops-reading-ends-its-writer/spec.md), [pattern replacement honours nocasematch](../../2026-12-04-pattern-replacement-honours-nocasematch/spec.md), [the shell's corpus test passes in a debug build](../../2026-12-04-the-shells-corpus-test-passes-in-a-debug-build/spec.md) and [two shell tests of the refusal roll-up run under no wall](../../2026-12-06-two-shell-tests-of-the-refusal-roll-up-run-under-no-wall/spec.md), bounded by the scope spec [the shell of 0.1.0](../spec.md). The range is `0f5a92e2..d18c310a`, four commits, the tree clean at `d18c310a`. Re-run: `cargo test --release -p vfs-shell --test laws` on the two new laws (2 passed); `cargo test -p vfs-shell --test corpus --test linear_match` in a debug build (corpus 2 passed in 86.78 s, linear_match 9 passed); `tests/shell/test_host.py` on the two changed tests (2 passed), with `ruff check`, `ruff format --check` and `ty check` on that file clean; the patched-wall check of the roll-up spec; one mutant of `Prog::out`; throwaway probe test files in the crate, each deleted after its run; bash 5.3.15 in the pinned image as the oracle. A full `cargo test --release -p vfs-shell` was started and was stopped by its own 900-second deadline while still compiling test binaries at a load average of about 33, before any result; it is not a finding, and the full release run is unreviewed. No storage engine was needed and none was up. Method: one reviewer, lenses in order; the lens procedures were applied as the code review skill summarises them, and the five lens skill files were not read in full inside the box. Box: 35 minutes, the Rust crate and two Python tests; the review stood at the Security lens's end when it ran out. EXECUTED means the review ran it; READ means the file cited was read; INFERRED means reasoning.

## Scope

`8936acfc` Library programs return to their slice, lastpipe ends its writer, replace folds case under nocasematch.

`f4547576` The shell's tests pass in a debug build; two roll-up tests run under no wall; nocasematch corpus case.

`0f6c956e` The five specs say what is built and what was run.

`d18c310a` The corpus test's report counts its unlisted failures past twenty without an unchecked subtraction.

The diff touches `crates/vfs-shell/src/machine/exec.rs` (the `lastpipe` arm of `run_stages`), `crates/vfs-shell/src/machine/expand.rs` (`replace` takes `nocase`), `crates/vfs-shell/src/programs/mod.rs` (`Prog::out` and `Prog::stdin_chunk` checkpoint), the tests `corpus.rs`, `laws.rs`, `linear_match.rs`, `linear_regex.rs`, one recorded corpus case, `tests/shell/test_host.py`, and the five specs; 15 files, 234 insertions, 51 deletions. No drift.

## Acceptance criteria against evidence

Slice, "No program of the shell's library runs more than a bounded amount of work between two returns from `Machine::step` ... however much it reads": met for input through a pipe, not met for input from a here-string or here-document; EXECUTED, see M1. Pinned by `laws.rs::every_library_program_hands_control_back_within_its_slice` for the pipe case only.

Slice, "the law ... seen failing for each program before the change": not reproduced; the law passes at the tip (EXECUTED), and with the `Prog::out` checkpoint removed it still passes (EXECUTED, see M2).

Slice, "corpus and `known_failures.txt` unchanged": met; `known_failures.txt` is not in the diff (READ); the debug corpus run passed (EXECUTED).

Lastpipe, "`shopt -s lastpipe; seq 1 200000 | head -1; echo ${PIPESTATUS[@]}` prints `1` and then `141 0`": met, EXECUTED, matches bash; pinned by `laws.rs::a_lastpipe_stage_that_stops_reading_ends_its_writer` with the `| true`, the `while read` and the `{ read a; x=$a; }` lines, each matching the bash oracle (EXECUTED). A function as the last stage, a loop of three such pipelines and `pipefail` also match bash (EXECUTED, probes).

Lastpipe, "the pipeline's statuses are unchanged ... `pipefail` reads them as it does today": met; `set -o pipefail; seq 1 200000 | head -1; echo $? ${PIPESTATUS[@]}` gives `141 141 0` in both (EXECUTED).

Nocasematch, "`${x#a} ${x%c} ${x/b/-} ${x//[b]/-} ${x/#a/-} ${x/%c/-} ${x##a*} ${x%%b*}` answers `ABC ABC A-C A-C -BC AB- ABC ABC`": met; pinned by `linear_match.rs::the_four_constructs_answer_as_the_manual_says` (passed in debug, EXECUTED) and the recorded case `parameter-expansion/replace-folds-case-under-nocasematch`. `[[:upper:]]`, `[[:lower:]]`, `[A-Z]`, `[a-c]`, `patsub_replacement` with `&` and an array expansion under the option match bash (EXECUTED).

Debug build, "`cargo test -p vfs-shell` passes without `--release`": met for `corpus` and `linear_match` (EXECUTED); `laws` and `linear_regex` in debug were not re-run inside the box (READ only: each named test runs on a 16 MiB thread).

Debug build, "the case that overflows is found and named in the test's comment": met; `corpus.rs` names `arithmetic/self-referencing-variable-is-an-error` and `RECURSION` (READ).

Roll-up, the two tests run under `Deadline.never()` and keep every assertion: met (READ, diff); both pass (EXECUTED); with `host_module.DEADLINE_SECONDS` patched to 0.001 both still pass, while the same line through `cli` returns `[vfs.timeout]` (EXECUTED).

## Findings, most severe first

M1 (Scale, growth; Adversarial) A program whose standard input is a here-string or here-document reads it as one chunk and ticks the slice once, whatever its size, `crates/vfs-shell/src/programs/mod.rs:190`. The `Fd::Buffer` arm of `next_stdin_chunk` returns the whole rest of the buffer, so `stdin_chunk`'s new checkpoint fires once. With `Limits { slice: 100 }` over an empty `MemoryHost`, `x=$(seq 1 1000000)` takes 34 steps and `x=$(seq 1 1000000); sort <<<"$x" >/dev/null` takes 35: sorting 6.9 MB of one million lines runs inside one step; `grep 1`, `cat`, `sed`, `tr`, `head`, `tail`, `cut` and `uniq` each add one step or none (EXECUTED, throwaway probe). The spec's outcome says each program returns "within its slice however much it reads". The arm is older than this change, but the outcome is this change's promise. Closes by handing a buffer out in pipe-sized chunks (64 KiB, as a pipe does) so each chunk ticks, with a law case such as `x=$(seq 1 1000000); sort <<<"$x" >/dev/null` asserting more steps than the assignment alone; or by an answer in the Disposition that narrows the outcome to piped input and names a spec for the buffer arm.

M2 (Tests, survived mutant; DOWNGRADED from High) The law does not pin the checkpoint in `Prog::out`, `crates/vfs-shell/src/programs/mod.rs:136`. With that one line removed, `every_library_program_hands_control_back_within_its_slice` passes (EXECUTED, mutant applied from a scratch backup and restored, `git status` clean after). Each of the law's seven lines reads from a pipe, so `stdin_chunk`'s checkpoint alone gives more than one step. Downgraded because no probe found a line whose step count the `out` checkpoint changes in a way the law's "more than one step" bar measures; the cost is that half of Decision 1 has no test that can go red. Closes by a law case in which the bytes reach the program in one chunk and leave in many writes to a non-pipe, asserting more than one step; or, if no library program writes more than once per chunk read, by saying so in the Disposition.

L1 (Contract, question) The lastpipe spec names `grep -q` among the stages that stop reading early, but the shell's `grep -q` and `grep -m1` read to the end of their input with or without `lastpipe`: `seq 1 200000 | grep -q 5; echo ${PIPESTATUS[@]}` prints `0 0` in the shell and `141 0` in bash 5.3.15 (EXECUTED). The divergence is older than this change and outside its scope. Fix text for the spec's "The problem": replace "`head`, `grep -q`, `read` and any program that does not read its input are such stages." with "`head`, `read` and any program that does not read its input are such stages; the shell's `grep -q` reads to the end of its input, a separate divergence."

## Lenses

### Contract

Each of the five specs was read against the diff, the commit messages and the code at `d18c310a`. The lastpipe arm now drops the last stage's future at the end of its block, restores descriptor 0, and only then awaits the other stages, as Decision 1 says; `finish_pipeline` is unchanged, as Decision 2 says. `replace` passes `nocase` to `cut` and `find` for the four `/` forms only; `#` and `%` go through other paths that the change does not touch. The debug-build spec's decision that CI is unchanged holds: neither `.github/workflows/test.yml` nor `scripts/ci.sh` is in the diff. The roll-up spec's patched-wall claim was reproduced. Ledger: clean apart from M1 and L1; the scope spec's rulings were respected.

### Scale

The change adds one slice tick per chunk read and per write; `Hub::tick` is a saturating counter with no budget behind it, so no line that ran before is refused now (READ, `crates/vfs-shell/src/machine/io.rs`). The lastpipe arm holds the same two futures it held before and allocates nothing per byte. The named 16 MiB test stacks are test-only. Ledger: clean apart from M1; storage, SQL and batch builders are not touched.

### Tests

The two new laws, the extended `the_four_constructs_answer_as_the_manual_says` and the recorded corpus case pin the lastpipe and nocasematch behaviour with bash's answers, counted, never timed. The two roll-up tests keep every assertion. One mutant was run, M2. Red-before runs of the lastpipe law and the nocasematch case were not reproduced inside the box. Ledger: M2; the rest read as able to go red.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

The checkpoint sits in `Prog::out` and `Prog::stdin_chunk`, the two places every program's bytes pass, which is the owner the spec names; the `Sink` of `pure.rs` keeps its own flush checkpoint, so `seq` and `nl` now tick on both write and read of the next stage, which is harmless. The `on_a_named_stack` helper and `STACK` constant are duplicated in `laws.rs` and `linear_regex.rs` and inlined in `corpus.rs`; three small test copies, not worth a shared support module. Ledger: clean.

### Adversarial

Probes through the shell, each beside bash 5.3.15: the four lastpipe law lines; a function, a brace group that keeps reading, a loop of three, a background pipeline, `exit 3` and `pipefail` as or around the last stage; `read -n 3` from a 200,000-byte writer; two writers before `head -1`; `[[:upper:]]`, `[[:lower:]]`, ranges, `patsub_replacement` and arrays under `nocasematch`; step counts for nine programs fed by a one-million-line here-string. Every lastpipe and nocasematch probe matched bash. Non-ASCII letters fold under `nocasematch` in the shell (`${y//ä/-}` on `ÄÖü` gives `-Öü`) and do not in the pinned image's C locale; that is locale behaviour of the shared matcher, not of this change, and is not ranked. `exec 3<<<hi` was refused, as the scope spec rules. Ledger: M1 and L1 found; nothing else reproduced.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries: a shell line from an agent reaching the machine's scheduler (resource exhaustion, the slice), and the pattern compiler under a new option (injection does not apply: the pattern drives an in-memory matcher with step budgets). Blocks read: Resource and file handling, Obvious things. Records: `rejected`, the nocasematch path reuses `Pattern::cut` and `Pattern::find` with their step counters, so folding adds no unbounded work; `rejected`, the lastpipe arm now closes a read end earlier and so frees a blocked writer sooner, removing a stuck-line case; `needs_validation`, M1's one-step run of a large here-string is bounded by the input and by the WebAssembly fuel and epoch deadline on the vfs host, so it is a responsiveness gap rather than an exhaustion one; the fact missing is the largest here-string a line may build under its limits, to be read from `Limits` and the expansion budget. No confirmed record.

## Standards checks

Tests first: not reproduced; one mutant of the change was run instead (M2).

The constitution: no storage primitive is composed or changed; the change is inside the shell crate and two tests.

The production posture: no SQL, no batch builder, no scale cap, no numpy.

The patterns standard: counted, never timed, holds in every new test; `saturating_sub` in `corpus.rs` follows the crate's checked-arithmetic style.

Tooling: `ruff check`, `ruff format --check` and `ty check` clean on `tests/shell/test_host.py` (EXECUTED); imports at the top; no spec number in code comments; the new comments are two lines at most; no `assert` added to `src/`.

## Disposition

M1: fixed in `1fec76cc`: the `Fd::Buffer` arm of `next_stdin_chunk` hands a here-string or here-document out at most `io::PIPE_CAPACITY` bytes at a time, so `stdin_chunk`'s checkpoint ticks per chunk; the law `a_program_reading_a_here_string_hands_control_back_within_its_slice` feeds `cat`, `tr`, `sort`, `grep`, `sed`, `head` and `tail` an 8,000,000-byte here-string, and `cat` a here-document, with a slice of 10 and asserts more than two steps beyond the assignment alone; before the fix all eight took the assignment's one step (EXECUTED); the corpus and `standing_programs` pass unchanged (EXECUTED).

M2: not fixed by a test, because no library program writes more than a bounded number of times per chunk it reads or per host request it makes (READ, every `prog.out` call site in `programs/`); `seq` and `nl` write through the `Sink`, which checkpoints at its own flush; the `out` checkpoint stays as defence in depth, recorded as Decision 4 of the slice spec in `49092683`; the mutant removing it still passes `laws.rs` at `49092683` (EXECUTED, restored from a scratch backup).

L1: the spec's sentence is replaced with the review's text in `49092683`, linked to a new draft spec, [grep stops reading at its answer](../../2026-12-09-grep-stops-reading-at-its-answer/spec.md), which decides that `-q` and `-m N` stop reading once their answer is known; it is built after the rewrite of `grep`'s option reading lands.

## Verdict

Does not land yet: M1 (a here-string or here-document reaches a program as one chunk, so the slice promise fails for that input; closes by chunking the buffer arm with a law case, or by a Disposition that narrows the outcome to piped input and names a spec) and M2 (the `Prog::out` checkpoint has no test that can go red; closes by a law case where only writes move the bytes, or a Disposition saying no program needs it).
