# Structural review: a second reading of the structure of the shell

A second structural reading of the shell on branch `claude/amazing-ramanujan-op9z63` at `94eef8da`, made apart from [the first](2026-12-09-the-structure-of-the-shell-structural-review.md) and without sight of it. Scope: `origin/dev...HEAD`, 80 code files changed, 15,846 lines added and 2,075 removed across `crates/vfs-shell`, `crates/vfs-shell-wasm`, `crates/vfs-core` and `src/vfs/`. Lens: nouns (types, structs, traits, classes, modules), verbs (functions, methods, protocols, wire opcodes), layering and ownership, and prior art in virtualized shells, multicall utility sets and runtimes that cross a boundary. It was a reading: it ran nothing, and it traced defects from the seams it read. It was received as a finished report and is kept here whole, with its links written as paths; the disposition and the result of checking each claimed defect were added on receipt.

## Disposition

The two readings agree on what is sound (the step machine that does no IO, the fuel and epoch sandbox, paged listings, the pool of lines) and on four moves: one reader for a line's options, a typed boundary, one descriptor a command, one file a program. They differ on rank (this reading ranks nearly every finding High, the first ranks one), on whether `Shell` and `Hub` are split (the first makes no move), on whether the large interpreter files are split (the first keeps `exec.rs`, `expand.rs`, `parser.rs` and `sed.rs` whole), on whether manuals are generated or held by a law test, and on whether the vfs verbs' manuals leave the crate. Each difference is written as a choice in the spec that owns it.

The structural findings land on this branch together with the confirmed defects before pull request 127 is ready. Each is specified in its own work directory: [a line of options is read once](../../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md) (finding 1 in part, and the first reading's H1), [what crosses the boundary is typed](../../2026-12-09-what-crosses-the-shells-boundary-is-typed-and-declared-once/spec.md) (finding 3, and M1 and M2), [a command is one row and one file](../../2026-12-09-a-command-of-the-shell-is-one-row-and-one-file/spec.md) (findings 1 and 5 in part, and M4, L3 and L4), [the way a search runs is one value](../../2026-12-09-the-way-a-search-runs-is-one-value-built-by-one-function/spec.md) (finding 5 in part, and M3), and [the shell's state and its modules](../../2026-12-09-the-shells-state-is-split-by-how-long-it-lives-and-its-modules-point-one-way/spec.md) (findings 2 and 4, and L1, L2 and L5).

The claimed defects were each run or read before any was believed. The section "The claimed defects, checked" gives the result beside each. Two are fixed on the branch. The confirmed ones not yet fixed are [the defects a structural reading confirmed are fixed before the pull request is ready](../../2026-12-09-the-defects-a-structural-reading-confirmed-in-the-shell-are-fixed-before-the-pull-request-is-ready/spec.md). The claims nobody ran are [a spec of their own](../../2026-12-09-each-defect-the-second-structural-reading-claimed-and-nobody-ran-is-run-and-fixed-or-struck/spec.md).

## The claimed defects, checked

| # | Claim | Result |
|---|---|---|
| 1 | `FileReader::refill` turns a host error in the middle of a read into a clean end of file. | READ, true; on `dev` before this branch. Not fixed; in the confirmed-defects spec. |
| 2 | `MemoryHost.read_chunk` is set by `tests/laws.rs` and read by nothing, so the chunk-boundary law tests nothing. | READ, true; on `dev` before this branch. Not fixed; in the confirmed-defects spec. |
| 3 | `--` does not end the options of `mapfile`, `unset`, `shopt`, `command` and `wait`. | EXECUTED, true: `x=1; f(){ :; }; unset -- -f x; echo ${x-unset}` printed `1`; `command -- -v ls` printed `ls`. New on this branch. Fixed on the branch, with `crates/vfs-shell/tests/double_dash.rs`; the fix has had no review. |
| 4 | The protocol number is 19 though the extension gained `shell_manual` and `shell_version`. | READ, true. Not fixed; in the confirmed-defects spec. |
| 5 | A refused or unknown program under `timeout`, `env` or `xargs` loses the host's hint. | EXECUTED, true: `curl x` prints the hint and exits 126; `timeout 5 curl x` prints `No such file or directory` and exits 127. New on this branch. Not fixed; in the confirmed-defects spec. |
| 6 | `last_sub_status` and `sub_depth` on `Hub` race between forks. | READ, the fields are as described and predate this branch; one script run showed no wrong answer. In the state spec. |
| 7 | The manuals of `cp` and `mv` say `-i` and `-f` have no effect; `find`'s omits `-iwholename`; `date`'s omits `%P` and `%r`. | EXECUTED, true: `cp -i` prompts. New on this branch. Not fixed; in the confirmed-defects spec. |
| 8 | The wire's `f64` loses a `u64` above 2^53 and turns a negative number to 0. | READ, the code is as described and predates this branch; no such value was traced. In the boundary spec. |
| 9 | `served.py` converts a count of any length. | EXECUTED, true: `grep -r -m` with 5,000 digits raised `ValueError` out of the line. New on this branch. Fixed at `39bc44e7`, with `test_a_count_of_more_digits_than_an_integer_converts_is_read_without_an_error` seen failing first. |
| 10 | `chmod` computes under a constant umask. | READ, true: `programs/modes.rs:36` hardcodes `const UMASK: u32 = 0o022`. Testing `+w` showed no effect on the vfs host because vfs stores only the execute bit; `umask 0111; chmod +x f` reproduces the bug on both hosts. In the confirmed-defects spec. |
| 11 | Hazards in the lifecycle of readers, writers and host calls. | Not run. In the spec of claims not run. |
| 12 | `Options::get_set_option` clones on every read. | Not read; a cost. In the spec of claims not run. |

## Executive verdict

The core execution model is strong: a zero-dependency, `unsafe`-free, sans-IO pull and step state machine (`Machine::step`) wrapped in a Wasmtime fuel and epoch sandbox with cursor-paginated listings, pipe backpressure and a dedicated worker pool. That foundation matches the best ideas in `yash-rs`, `mvdan/sh` and WASI.

What broke down during the ten landings is the middle architecture: the nouns and boundaries between the machine, builtins, programs, manuals, wire codec and Python host. Instead of introducing a small number of unifying abstractions (`Command` and `CommandSpec`, typed wire, budget and option identities, separated `ShellState`, `ExecContext` and `RuntimeHub`), features were stacked onto existing structs, stringly-typed tables and ad-hoc parsers.

That structural debt is not merely aesthetic: it directly produced at least 11 concrete behavioral bugs and live drifts already sitting in the pull request (silent mid-stream read truncation, a vacuous chunk-boundary conformance test, a `--` option-terminator bypass in 5 builtins, stale manuals contradicting live `cp -i` and `mv -i` code, `timeout`, `env` and `xargs` bypassing vfs refusal hints, and an unbumped native `PROTOCOL_VERSION`).

In one line: the sans-IO WASM execution engine is a sound foundation, but the pull request lacks unifying command, option and protocol nouns, introduces 3-way module cycles in Rust, splits option parsing seven ways across Rust and Python, and piles god structs on both sides of the boundary.

## 1. Layer map and module size audit

Following `tests/lint/test_code_shape.py` and `.claude/skills/ownership_review/SKILL.md`.

Layer map, `src/vfs`:

- `vfs.caller_rights` (`src/vfs/caller_rights.py`) is placed on rung 14, a new top-level module, between `vfs.listing` and `vfs.shell` on rung 13 and `vfs.base` on rung 15.
- `vfs.shell.served` (rung 13, `src/vfs/shell/served.py:67`) adds `from vfs.storage.backends import SCAN_TIER_BUDGET` (rung 9): legal on the numeric ladder, but a conceptual boundary leak. A shell command now imports a database-storage internal constant re-exported from `src/vfs/storage/backends/__init__.py:12`.
- Ladder changed: `LAYERS` adds `("vfs.caller_rights",)` on rung 14, the first placement of a new top-level module; tightening or neutral. `test_code_shape.py:742` relaxes the `ThreadPoolExecutor(` list check to a set check for the second pool in `offload.py`.

Size, `src/vfs`:

- `src/vfs/shell/host.py`: 973 lines, 27 under the 1,000-line ceiling.
- `src/vfs/shell/served.py`: 872 lines, 128 under the ceiling.
- `src/vfs/base.py` lowered from 3,364 to 3,357; `src/vfs/storage/backends/database/backend.py` lowered from 1,689 to 1,684.
- Allowlist changed: two baseline entries lowered, a tightening.

Size and layer blind spot, `crates/vfs-shell/src/`: `test_code_shape.py` guards Python's 1,000-line ceiling and acyclic `LAYERS`, but nothing enforces either in `crates/vfs-shell`. As a result seven Rust modules have grown into multi-thousand-line monoliths, and the crate's top-level modules form a 3-way cycle contradicting `crates/vfs-shell/src/lib.rs:3-8` ("three parts that point one way").

| Rust module | Lines | Distinct concerns piled inside |
|---|---:|---|
| `machine/builtins.rs` | 3,044 | 8 concerns: the 61-builtin registry and dispatch, the `OptionTable` parser, the `dirs`, `pushd` and `popd` stack, the `read` and `mapfile` descriptor record reader, `declare` and `unset`, `set` and `shopt`, `help` and `umask`, plus compound `select` (`run_select`) |
| `machine/exec.rs` | 2,740 | 6 concerns: the `Shell` constructor (`new_shell`), the job loop, pipelines and compound evaluation, simple dispatch and xtrace, the variable and array assignment engine, substitutions, paths and redirections |
| `programs/sed.rs` | 2,704 | CLI options, script AST and parser, execution VM, regex and escape helpers, 505 lines of inline tests |
| `syntax/parser.rs` | 2,580 | Lexer, shell grammar, `[[ ]]`, redirections, the word, quote and parameter parser, and the runtime `REFUSED` and `DECLARATIONS` policy tables |
| `machine/expand.rs` | 2,218 | 5 independent stages: brace expansion, word-part, tilde and IFS splitting, parameter operations (1,005 lines), the arithmetic bridge, pathname globbing |
| `programs/text.rs` | 1,963 | 9 separate programs (`cat`, `head`, `tail`, `wc`, `cut`, `sort`, `uniq`, `tr`, `tee`) |
| `programs/files.rs` | 1,946 | 8 separate programs (`ls`, the full `find` AST and depth-first engine, `cp`, `mv`, `rm`, `mkdir`, `rmdir`, `touch`) |

The current crate, as a graph: `machine` imports `syntax`, `programs` and `manuals`; `programs` imports `machine` and `manuals`; `manuals` imports `machine` and `syntax`; the memory host imports `machine` and `programs`. `syntax` holds the runtime `REFUSED` and `DECLARATIONS` tables; `machine` holds `Shell` with 44 fields, `Hub` with 27, `builtins.rs` at 3,044 lines and `exec.rs` at 2,740; `programs` holds 38 functions, no trait and 7 option parsers; `manuals` holds 3,199 lines of prose and hardcodes the vfs verbs and `trav`.

## 2. Lessons from prior art

Every problem in the pull request has been solved before in mature open-source shells, multicall toolboxes and virtualized runtimes. Five established patterns are the yardstick.

| Problem domain | Canonical prior art | Core structural principle | How the pull request compares |
|---|---|---|---|
| 1. Builtin and program metadata, option parsing, help | Nushell (`nu_protocol::engine::Command` and `Signature`), uutils/coreutils (`uu_app()`), Git (`struct cmd_struct` and the `parse-options` table), BusyBox (applet descriptor and `getopt32`), brush (`builtins::Command`) | One command descriptor is the single source of truth. Name, aliases, short and long options, arity, unsupported options, help text and handler live together. Parsing, ambiguity errors, `--help`, `--version` and `help -d` are all derived from that one schema; drift is impossible by construction. | Inverted. No `Command` or `Program` trait; 5 to 8 disconnected dispatch tables; 7 separate option parsers across Rust and Python; 3,199 lines of hand-written prose manuals validated only by a regex and text scraper test, which already missed live drift on `cp -i`, `mv -i`, `find -iwholename`, `date %P` and `%r`. |
| 2. Virtualized, host-agnostic shell architecture | yash-rs (`yash-syntax`, then `yash-env` with its `System` trait, then `yash-semantics`, then `yash-builtin`), mvdan/sh (`syntax`, then `interp.Runner` with composable `OpenHandler`, `ExecHandler` and `AccessHandler`), Oils (OSH and YSH) | Strictly acyclic layering. Syntax knows zero runtime policy. Core semantics depend on an abstract environment or host interface, never on concrete host branding or concrete external tools. Host-specific programs and manuals are registered by the host, never compiled into the generic interpreter crate. | Violated by `manuals/` and `syntax/`. `machine`, `programs` and `manuals` form a 3-way cycle; `manuals/` embeds vfs-specific verb manuals, `trav` and `"(vfs shell)"` inside the host-agnostic crate, forcing an explicit carve-out in `crates/vfs-shell/tests/source_rules.rs:34-48`. `syntax/parser.rs` hardcodes the `REFUSED` runtime policy. |
| 3. Shell state, execution context and runtime | brush-core (`Shell` state and `ExecutionParameters` lexical scope), mvdan/sh (`Runner` and `HandlerContext`), yash-env (`Env` and `System`), Oils (`Mem`, `WordEvaluator` and `CommandEvaluator`) | Separate by lifetime. Persistent process state (variables, functions, descriptors, cwd, options), per-command or lexical execution context (condition, top-level, piped, deferred writes, expansion mode), and the line-wide runtime and scheduler (transport, budgets, pipes, jobs) are distinct structs. `fork()` clones only persistent state, never ephemeral flags. | Conflated. `Shell` has 44 `pub` fields mixing all three, plus 3 dead fields, and `Hub` has 27 `pub` fields including per-shell fields (`last_sub_status`, `sub_depth`) that race across concurrent forks. |
| 4. Cross-boundary and sandboxed wire protocols | WASI (typed WIT interfaces, typed `errno`, explicit resource handles), Plan 9 9P (uniform typed request and reply pairs, explicit `clunk` on close), vfs's own `how-we-code.md` section 2 ("Parse once at the edge; carry the proof in the type") | Typed protocol, parsed once. Every request, reply, fatal stop, budget key and error variant has one typed representation: never Rust `Debug` strings parsed by regex, never `f64` for `u64` identities and limits, never private-use Unicode sentinels (`\u{f8fe}`, `\u{1}`) as option identities. | Stringly-typed and duplicated. `Fatal` crosses the boundary as `format!("{fatal:?}")` and is regex-parsed in Python; `wire.rs` stuffs `u64` through `Json::Number(f64)`; 14 budget keys are hand-listed in 5 places; `grep` and `find` options are parsed independently in both Python and Rust. |
| 5. Multicall utility organization | uutils/coreutils (one module or crate per utility), yash-builtin (one module per builtin), vfs's own 1,000-line ceiling | One noun per module. When a file holds 8 or 9 unrelated utilities (`programs/files.rs`, `programs/text.rs`, `machine/builtins.rs`), shared helpers tangle with tool-specific state and reviews and diffs become unnavigable. | Monolithic. 7 Rust files between 1,946 and 3,044 lines; `host.py` (973 lines) and `served.py` (872 lines) pressing against Python's 1,000-line ceiling. |

## 3. Critique: nouns, verbs and ownership

### Finding 1 (High): no `Command` or `Program` noun; 5 to 8 scattered registries and 7 option parsers

Where, the Rust registries: `crates/vfs-shell/src/programs/mod.rs:33-38` (`NAMES`), `programs/mod.rs:55-95` (`run`), `programs/mod.rs:599-641` (`declared` and `READS_OWN`), `manuals/mod.rs:69-133` (`GROUPS`), `machine/builtins.rs:22-94` and `145-352` (`BUILTINS`, `SPECIAL`, `KEYWORDS`, `run`).

Where, the Python registries: `src/vfs/shell/programs.py:47-57` and `276-288` (`USAGE`, `PROGRAMS`), `src/vfs/shell/host.py:184-200` (`REFUSED_PROGRAMS`, `UNKNOWN_PROGRAMS`, `SPELLINGS`), `src/vfs/shell/unavailable.py:25-91` (`UNAVAILABLE_PROGRAMS`, `DEVELOPER_VERBS`).

The 7 separate option parsers:

1. `programs/mod.rs:469-550` (`getopt` and `Forms`), used by 34 of 38 library programs, run twice per call: once in `answered()` at line 654 just for `--help` and `--version`, once again inside the program. `sed` runs `Options::parse()` up to 4 times and compiles its script twice, through `sed::scripts`, `sed::inputs` and `sed::run`.
2. `programs/run.rs:84-199`: `xargs`, a hand-rolled loop with no long-option unique prefixes, which ignores `=val` on boolean flags.
3. `programs/run.rs:380-416`: `timeout`, a hand-rolled loop with no clustered short flags such as `-vs KILL`, no long-option prefixes, and silent defaults for missing `-s` and `-k` values.
4. `programs/man.rs:16-31` and `57-66`: `man`, a hand-rolled loop and its own `--h` and `--v` prefix matcher.
5. `machine/builtins.rs:1132-1197` and `1439-1488`: `OptionTable` and `options()` for 12 builtins, plus `stack_words()` for `dirs`, `pushd` and `popd`, and 8 hand-rolled loops.
6. `src/vfs/shell/programs.py:298-361`: `_getopt()` for the 9 vfs verb builtins, with no unique-prefix matching on long options.
7. `src/vfs/shell/served.py:79-171`, `412-607` and `662-770`: `_grep_form()` duplicating all 48 `grep` long options, prefix resolution and `-NUM` clustering, and `_find_expression()` duplicating `find`'s parser.

Primitive obsession inside `Forms`:

- `programs/mod.rs:387-395` and `582-595` represent every option identity as `Option<char>`. Long-only options use invisible control characters (`'\u{1}'` in `programs/inspect.rs:49`), private-use code points (`'\u{f8fe}'` and `'\u{f8ff}'`, compared by raw pointer equality `std::ptr::eq(option, &ANSWERED[0])` at `programs/mod.rs:484`), or unused ASCII letters (`'W'`, `'K'`, `'J'`, `'P'`, `'D'`, `'X'`, `'S'`).
- `machine/builtins.rs:1439-1488` parses short options, unparses them back to `Vec<String>` (`format!("-{letter}")`), and 5 builtins concatenate `args.extend(operands)` and re-parse them, directly causing the `--` terminator bug below.

Why this matters: adding or changing a flag requires synchronized edits across up to 4 files in 2 languages. Live drift already exists:

- `manuals/files.rs:56-57` (`cp`) and `manuals/files.rs:186-187` (`mv`) state `-f, --force, -i, --interactive: accepted and has no effect`, while `programs/files.rs:1043-1045`, `1225-1237` and `1345-1405` implement interactive confirmation prompts and `mv -f`.
- `programs/files.rs:528` serves `find -iwholename`; `manuals/search.rs:25` omits it.
- `programs/clock.rs:375` and `384` implement `%P` and `%r`; `manuals/system.rs:15-16` omits both.
- `src/vfs/shell/served.py:731-738` only parses `find -maxdepth` and `-mindepth` first, whereas `programs/files.rs:754-773` parses them anywhere.

The right architecture, after `nushell::Signature`, Git's `parse-options` and uutils:

1. Introduce a typed `OptionId` (either an enum per command or `enum FlagKey { Short(char), Long(&'static str) }`) and a declarative `CommandSpec` struct (name, synopsis, summary, `follows`, `options: &[OptSpec]`, `unserved: &[UnservedOpt]`, `exit_status`, `examples`, `status_on_misuse`), where each `OptSpec` carries `(short, longs, arg_kind, description)`.
2. Generate both the `getopt` matcher and the `Options:` and `Not served:` manual text from `CommandSpec`, deleting the 170-line manual-scraping test in `tests/manuals.rs` because drift becomes structurally impossible.
3. Have a single program descriptor (`struct ProgramDef { spec: &'static CommandSpec, run: ProgramFn }`) in one table `PROGRAMS: &[ProgramDef]`, so `NAMES`, `declared()`, `answered()`, `run()` and `manuals` all read one slice. Parse options once in the dispatcher, passing `ParsedArgs` into the handler, and move `xargs`, `timeout` and `man` onto the same spec and reader (with `stops: true` or `options_before_command`).
4. For `served.py` (`grep` and `find`): either expose a small Rust parser binding (`extension().parse_grep(args)` and `parse_find(args)`) so Python consumes the exact same option and expression parse tree as Rust, or share the canonical option table through `_native`, eliminating the 150-line duplicate GNU getopt in Python.

### Finding 2 (High): a 3-way module cycle and host leakage in `crates/vfs-shell`

Where:

- `machine/exec.rs:19` imports `crate::programs` while `programs/*` import `crate::machine` (cycle 1).
- `machine/builtins.rs:18` imports `crate::manuals` while `manuals/mod.rs:23-25` imports `crate::machine::{is_builtin, is_keyword, builtin_names, Shell}` (cycle 2).
- `manuals/` embeds vfs-specific host knowledge: `manuals/verbs.rs` (9 vfs-only verbs), `manuals/mod.rs:43` (`SPELLINGS = &[("trav", "traverse")]`, duplicated in `src/vfs/shell/host.py:198`), and `manuals/mod.rs:193` (`"(vfs shell)"`).
- `crates/vfs-shell/tests/source_rules.rs:34-48` had to punch a hole (`if path.starts_with(&manuals) { continue; }`) in the crate's own `no_identifier_names_the_first_host` invariant.
- `syntax/parser.rs:19-47` and `77` put the runtime refusal policy (`REFUSED`) inside `syntax/`, violating `syntax/mod.rs:1` ("Nothing here knows how a tree runs").
- `manuals/mod.rs:36`, `40`, `64-65` and `169-188` leave migration scaffolding (`STUB`, `PENDING`, `Group.stubs`, `Group.forms_run`) in production structs even though zero stubs remain.

The right architecture, after the crate layering of yash-rs. Keep `crates/vfs-shell` strictly acyclic:

1. `syntax`: pure parser and AST; `REFUSED` passed in through a `ParsePolicy` or checked in a post-parse validation pass in `machine`.
2. `protocol`: pure `Request`, `Reply`, `HostError`, `Entry`, `Limits`, `Step`, `Fatal`, `Config`, `RequestKey`, with zero dependency on `exec` or `Shell`.
3. `runtime`: `Hub` decomposed into `Transport`, `Budgets`, `Pipe`, `FileHandle`, `WaitBounds`.
4. `cli`: pure `CommandSpec`, `OptSpec`, `getopt`, `argmatch`, the manual formatter, with zero dependency on `Shell` or `machine`.
5. `machine`: `Shell`, `expand`, `exec`, `builtins`.
6. `programs`: depends on `machine` and `cli`; injected into `machine` through a `ProgramTable` or callback instead of `exec.rs` hard-importing `crate::programs`.

Keep vfs-specific manuals and branding out of `vfs-shell`: `Config` takes `host_brand: String` (default `"shell"`, vfs passes `"vfs shell"`) and `host_manuals` (or `help` and `man` query the host through a `Request::Manual { name }` or host-supplied metadata in `Config`), restoring the host-agnostic invariant of `source_rules.rs` with zero carve-outs and deleting the `SPELLINGS` duplication.

### Finding 3 (High): a stringly-typed wire and boundary protocol, and an unbumped native ABI

Rust `Debug`-formatted `Fatal` parsed by regex in Python:

- `crates/vfs-shell-wasm/src/wire.rs:286` emits `format!("{fatal:?}")` (`Budget("output", 100)`).
- `crates/vfs-core/src/shell_binding.rs:290`, `299`, `557` and `629-648` hand-fabricate matching `Debug`-shaped strings (`format!("Budget(\"fuel\", {fuel})")`, `"Budget(\"stack\", 0)"`).
- `src/vfs/shell/host.py:410-446`, `497` and `562-573` regex-parse `r'Budget\("(\w+)", (\d+)\)'`, reverse-map mismatched names through `_BUDGET_KEYS` (`"output"` to `"output_bytes"`, `"memory"` to `"memory_bytes"`, `"source"` to `"source_bytes"`), and fabricate their own `Debug`-shaped string `f'Budget("verb_calls", {verb_calls})'` at line 497 only to parse it back 6 lines later.

Five copies of the 14 budget keys, across `crates/vfs-shell/src/machine/mod.rs:45-62`, `wire.rs:112-141` and `494-515`, `shell_binding.rs:49-68` and `657-699`, and `host.py:77-115` and `435-444`.

`Json::Number(f64)` integer corruption and a 4-fold memory blowup in `wire.rs`:

- `wire.rs:17`, `56-60` and `637` parse all JSON numbers as `f64`: any `u64` above 2^53 (such as `sleep inf`, which is `u64::MAX`, or large budgets) loses precision, and `u64_or` clamps negative numbers to `0` (`n.max(0.0) as u64`), silently turning a negative `i32` exit status into `0`.
- `wire.rs:847` parses JSON through `text.chars().collect::<Vec<char>>()`, expanding an 8 MiB `WRITE_CHUNK` (about 10.7 MiB of base64 JSON) into about 43 MiB inside WASM linear memory.

An untyped string, tuple and dictionary boundary between `shell_binding.rs` and `host.py`:

- `Request::Value { name: String }` instead of `enum ValueKind { Time, Random, User, Hostname, System }`.
- `"from"` and `"to"` in `machine/mod.rs` and `wire.rs` are silently renamed to `"source"` and `"target"` in `shell_binding.rs:873-882`.
- `host.py:857-862` ignores `args["recursive"]` on `copy`, while `crates/vfs-shell/src/host/memory.rs:573` enforces it.
- `decode_reply` (`shell_binding.rs:731-790`) accepts 4 different tuple arities for `stat` and 3 for `entries`: unnecessary pre-release dynamic surface.
- `error_of` and `kind_of` are copied verbatim in `wire.rs:158-179` and `shell_binding.rs:701-722`.
- `PROTOCOL_VERSION` stayed `19` (`crates/vfs-core/src/python.rs:35`, `src/vfs/native.py:35`) despite breaking the `ValueError` arity of `ShellMachine.__new__` (a 4-tuple to a 3-tuple), adding `shell_manual` and `shell_version`, and adding wire opcodes and fields.

The right architecture, after WASI and vfs's own typed boundaries:

- Represent `Fatal` as a structured tagged object on the wire (`{"kind": "budget", "budget": "output_bytes", "limit": 100}`, `{"kind": "cancelled"}`, `{"kind": "deadline"}`, `{"kind": "internal", "message": "..."}`), using one canonical `BudgetKey` enum everywhere, deleting the `_BUDGET_REASON` regex and `_BUDGET_KEYS`.
- Store integers in `wire.rs` as `Json::Int(i64)` and `Json::Uint(u64)` (or switch to binary framing when scheduled) and parse UTF-8 bytes (`&[u8]`) directly without `Vec<char>`.
- Introduce a `ShellBudgets` frozen dataclass or NamedTuple in Python instead of passing a raw `Mapping[str, int]` validated against 4 separate frozensets (`LIMITS`, `BUDGETS`, `HOST_BUDGETS`, `LOWERABLE`).
- Bump `PROTOCOL_VERSION` to `20`.

### Finding 4 (High): god structs mixing lifetimes and responsibilities on both sides

`Shell` (`crates/vfs-shell/src/machine/shell.rs:276-348`), 44 `pub` fields:

- It mixes persistent shell state (`vars`, `functions`, `fds`, `cwd`, `options`, `umask`), call-stack bookkeeping (`frames`, `function_depth`, `local_options`, `loop_depth`, `jobs`), ephemeral per-statement and per-word flags (`top_level`, `defer_writes`, `in_background`, `break_status`, `in_condition`, `stage_input`, `piped`, `literal_splits`, `single_word`, `pending_outputs`, `warned_heredocs`), builtin-private state (`getopts_char`, `getopts_optind`), and 3 dead fields (`hashed`, `in_funsub`, `next_fd`).
- `Shell::fork()` (lines 361-377) clones all 44 fields and manually clears only a subset, forcing callers (`exec.rs:259`, `655`, `1885`, `2131`) to remember to clear `loop_depth` and `in_condition`, while `pending_outputs`, `local_options`, `break_status` and `defer_writes` silently leak into forks.
- `Shell` construction (`new_shell`, `exec.rs:114-200`) and `subshell_trace_level` (`exec.rs:1371-1375`) live in `exec.rs` instead of `shell.rs`.
- The fix, after brush-core's `Shell` and `ExecutionParameters`: split into `ShellState` (persistent, cloned on `fork()`), `ExecFrame` and `ExpandMode` (lexical parameters passed down by value, never stored on `Shell`), and `GetoptsState`.

`Hub` (`crates/vfs-shell/src/machine/io.rs:25-66`), 27 `pub` fields:

- One `Rc<RefCell<Hub>>` mixes request transport, output capture, cooperative scheduler ticks, budgets, open file writers, the job status table, pipeline statuses, test instrumentation, and the per-shell fields `last_sub_status` (line 52) and `sub_depth` (line 54), which race across concurrent forks and pipelines.
- The fix: move `last_sub_status` and `sub_depth` onto `Shell` (or `ExecFrame`); split `Hub` into cohesive private sub-structs (`Transport`, `BudgetLedger`, `WriterRegistry`, `JobTable`) behind methods instead of 27 `pub` fields, and pass `Limits` directly into `Hub::new`.

`_Host` (`src/vfs/shell/host.py:623-907`) and `host.py` (973 lines):

- `_Host` juggles 6 separate concerns: verb metering, the version-pinned LRU body cache (`_OpenFileCache`), the host-program stdin and stdout runner (`_ProgramRunner`), the bounded evidence rollup (`_RefusalLog`), filesystem dispatch with the non-atomic `cp` and `mv` replace, and error taxonomy mapping.
- `host.py` mixes budget policy (a `budgets.py`), line concurrency and driver (a `runner.py`), the refused and unknown program tables (half in `host.py:179-198`, half in `unavailable.py`), and request execution (`_Host`).
- Also: `host.py:826-828` hardcodes `invocation.FILES_FROM_BYTES` inside the generic `_Host._feed` stdin transport, and `host.py:347` eagerly creates an `asyncio.Semaphore` inside `AsyncVirtualFileSystem.__init__`, pinning the router to one event loop before any async call runs.

`MemoryHost` (`crates/vfs-shell/src/host/memory.rs:57-94`), 17 fields:

- It mixes an in-memory filesystem, the host program runner, the clock and wait tracker, ACL and mtime overlays, and test fault-injection knobs, with real behavioral divergences from `_Host`: a directory's size is 4096 against 0, `Copy.recursive` is enforced against ignored, `Move` onto a directory removes the target against rejects, `Read.open` is ignored, and `read_chunk` is dead.

### Finding 5 (Medium): Python boundary leaks and ownership violations

| Concern | Today | Rightful owner | Issue |
|---|---|---|---|
| Write-gate mirroring in `caller_rights.py` | `src/vfs/caller_rights.py:56-60` | A shared write-gate helper beside `_gate_entry` (`src/vfs/base.py:3048-3063`) | Re-implements `_gate_entry` inline and diverges on directories: it hardcodes `verb="write"`, whereas `src/vfs/storage/backends/database/caller_rights.py:91` judges `"add"` (creating a child beneath the directory), and it skips `_gated()` for trash paths. |
| The stateful `Stamping(Visibility)` subclass | `storage/backends/database/caller_rights.py:65-92` | An explicit rights projection on `Visibility`, or rights returned alongside judged rows | Overrides `reads()` as a side-effecting recorder (`self._judged[path] = ...`) with a `# ty: ignore` and overrides `prepare()` to undo `Visibility`'s non-whole assumption. Fragile call-order coupling. |
| The unavailable and refused program tables | Split across `host.py:179-196` (`curl`, `wget`, `git`, `sudo`, `python`, `perl`) and `unavailable.py` (`ssh`, `su`, `awk`, `rg`, `DEVELOPER_VERBS`) | The single `unavailable.py` module | An arbitrary split between two files for the same concept: programs vfs refuses or explains. |
| Shell syntax caret rendering | Split across `host.py:918-930` (`_with_caret`) and `src/vfs/results/execution.py:169-194` and `255-263` (`caret_lines`, `_shown`) | One diagnostic and snippet formatter | Two layers coordinate over the untyped dictionary keys `"text"` and `"caret"`. |
| The `SCAN_TIER_BUDGET` import | `served.py:67` imports from `vfs.storage.backends` | A verb-level constant (for example `vfs.ops` or `vfs.params`) | The shell layer reaches down into `storage.backends` internals to share one budget integer. |
| Shell pool teardown asymmetry | `src/vfs/offload.py:160-188` | `offload.py` (`shutdown_offload_pool` and a `shutdown_shell_pool`) | `shell_pool()` was added without a corresponding shutdown hook, and `shutdown_offload_pool()` does not close both pools. |
| Error-kind to Unix text and reporting duplication | `host.py:164-174` and `910-915`, `src/vfs/shell/invocation.py:56-63` and `321-333`, `served.py:324-328` | One error-mapping helper in `invocation.py` | `_HOST_ERROR` walks dotted kind families (`unavailable.*` to `io`), `_UNIX_ERRORS` does exact lookup only; `served.grep` skips `invocation.report()` and loses deduplication and the `warning:` formatting. |
| Naming friction | `host.py` (`RouterLines`, `host_budgets`, `run_cli`, `run_line`, `_driven`, `_answered`, `SPELLINGS`), `served.py` (`_over` returning `bool \| Ran`, `_held`, `_Walks`, `_grep_unread`), `programs.py` (`_count` returning `int \| None \| bool`), `invocation.py` (`out.out(...)`, `report(caller, out, name, ...)` taking `name` redundantly when `out.name` holds it) | Clear domain nouns and unions | Returning `bool \| Ran` or `int \| None \| bool` violates section 5 of `ownership_review` ("Encode outcomes in types") and forces `if count is False:` and `isinstance(hops, bool)` gymnastics. |

## 4. Concrete bugs and hazards surfaced by these structural cracks

Every item below was found by tracing the architectural seams, with no code executed.

| # | Severity | Location | Defect | Structural root cause |
|---|---|---|---|---|
| 1 | High | `crates/vfs-shell/src/machine/files.rs:129-132` | `FileReader::refill` silently turns a mid-stream `Reply::Error` into a clean EOF (`_ => (Vec::new(), true)`). This includes the cache-eviction version conflict of `_Host._read` (`src/vfs/shell/host.py:724-727`): a file changed mid-read silently truncates with exit 0. | A flat untyped `Reply` enum with a wildcard fallback instead of a typed `Result<DataChunk, HostError>`. |
| 2 | High | `crates/vfs-shell/src/host/memory.rs:69` and `421-441` | `MemoryHost.read_chunk` is dead: never read anywhere. This makes the chunk-boundary conformance law test (`crates/vfs-shell/tests/laws.rs:84`) completely vacuous. | A 17-field test god struct with optional ad-hoc knobs. |
| 3 | High | `crates/vfs-shell/src/machine/builtins.rs:1496`, `2207`, `2593`, `2820`, `2892` | A `--` option-terminator bypass in 5 builtins (`mapfile`, `unset`, `shopt`, `command`, `wait`): `options()` strips `--`, then callers do `args.extend(operands)` and re-match `"-f"`, `"-t"`, `"-s"`, `"-v"`, `"-n"`, so `unset -- -f` sets the `-f` flag. | The parse, serialize back to `Vec<String>`, re-parse anti-pattern. |
| 4 | High | `crates/vfs-core/src/python.rs:35` and `src/vfs/native.py:35` | `PROTOCOL_VERSION` is still `19` despite changing the `ValueError` tuple arity of `ShellMachine.__new__` (4 to 3), adding `shell_manual` and `shell_version`, and adding wire opcodes and fields. | A manual version constant disconnected from native ABI changes. |
| 5 | Medium | `crates/vfs-shell/src/machine/children.rs:48` | `timeout`, `env` and `xargs` bypass vfs refusal hints and warnings: the code checks `sh.programs.contains_key(&name)` before calling `run_program`, so `timeout 5 curl`, `env git` and `xargs rg` never emit `Request::Start` and lose the 126 and 127 hints and the `unrecognized` evidence. | Knowledge of known and refused programs split between Rust `sh.programs` and Python `REFUSED_PROGRAMS` and `UNKNOWN_PROGRAMS`. |
| 6 | Medium | `crates/vfs-shell/src/machine/io.rs:52` and `54` | A concurrent fork race on `Hub.last_sub_status` and `Hub.sub_depth`: per-shell execution state lives on the line-wide `Hub`, so concurrent pipeline stages or `&` jobs overwrite each other's status and `PS4` depth. | The conflated `Hub` god struct. |
| 7 | Medium | `crates/vfs-shell/src/manuals/files.rs:56-57` and `186-187` | Live manual drift: the `cp` and `mv` manuals claim `-i, --interactive` and `-f, --force` are "accepted and has no effect", contradicting live prompting in `programs/files.rs:1043-1045`. | A source of truth split between prose manuals and option tables. |
| 8 | Medium | `crates/vfs-shell-wasm/src/wire.rs:17`, `56-60`, `637` | `Json::Number(f64)` corrupts a `u64` above 2^53 and clamps negative `i32` exit codes to `0` (`n.max(0.0) as u64`). | A hand-rolled JSON DOM using `f64` for all integers. |
| 9 | Medium | `src/vfs/shell/served.py:846-851` | An unbounded `int(value)` on huge digit strings, missing the `_CEILING_DIGITS` guard that `programs.py:393-404` has; it raises `ValueError` past Python's 4,300-digit limit. | A `_count()` helper duplicated across sibling modules. |
| 10 | Medium | `crates/vfs-shell/src/programs/modes.rs:36` | `chmod` hardcodes `const UMASK = 0o022`, ignoring the mutable `Shell.umask` added in the pull request. | Mode computation not reading `prog.sh.umask`. |
| 11 | Medium | `crates/vfs-shell/src/machine/files.rs:133-140` and `233-238`, `machine/io.rs:204-211` | Resource-lifecycle hazards: `FileReader::refill` double-releases `chunk.len()` on OOM; `FileWriter.in_flight` has no `Drop` guard if cancelled mid-flush; a dropped `HostCall` leaks `hub.outstanding` entries; `list_all` does not charge `hub.memory_used`; `host.py:_opens` never releases early-stopped readers until the line ends. | Manual mutable flags instead of RAII guards and explicit resource state enums. |
| 12 | Low | `crates/vfs-shell/src/machine/shell.rs:206-209` | `Options::get_set_option` clones the entire `Options` and a 59-entry `BTreeMap` on every single read, called 27 times in loops by `set -o`, `$SHELLOPTS` and `local -`. | Avoiding a 25-arm `&self` match by cloning `&mut self`. |

## 5. Target architecture: the right nouns, verbs and layers

The Rust crate, strictly acyclic. `syntax` (lexer, parser, AST, `SyntaxError`; zero runtime policy). `protocol` (`Request`, `Reply`, `ValueKind`, `HostError`, `Fatal`, `Limits`, `BudgetKey`, `Step`, `Config`). `cli` (`CommandSpec`, `OptSpec`, `FlagKey`, `getopt`, `argmatch`, `render_manual`). `runtime` (`Transport`, `BudgetLedger`, `Pipe`, `FileReader` and `FileWriter`, `WaitBounds`), which depends on `protocol`. `machine` (`ShellState`, `ExecFrame`, `Vars`, `expand/`, `exec/`, `builtins/`), which depends on `syntax`, `protocol`, `runtime` and `cli`. `programs` (a `ProgramDef` table, one module per family or utility: `ls`, `find`, `grep`, `sed` and the rest), which depends on `protocol`, `runtime`, `cli` and `machine`.

The bridge. `wire` in `crates/vfs-shell-wasm` (typed `Int` and `Uint` JSON or binary, a structured `Fatal`, no `Debug` regex), which depends on `protocol`. `shell_binding` in `crates/vfs-core` (the Wasmtime runtime, `ShellMachine`, `PROTOCOL_VERSION = 20`), which depends on `wire` and `cli`.

Python, `src/vfs/shell/`. `budgets.py` (`ShellBudgets`, `RouterLines`). `invocation.py` (`Router`, `Caller`, `Invocation`, `Ran`, `Out`, `error_to_unix`, `report`). `unavailable.py` (`REFUSED_PROGRAMS`, `UNKNOWN_PROGRAMS`, `DEVELOPER_VERBS`, `SPELLINGS`). `served.py` (`IndexedGrep`, `IndexedFind`, a `BoundsGate`, using the shared Rust parser), which depends on `invocation.py`. `programs.py` (the vfs verb builtins and a `VerbSpec`), which depends on `served.py` and `invocation.py`. `host.py` (`run_line`, `run_cli`, `OpenFileCache`, `ProgramRunner`, `RefusalLog`, a dispatcher), which depends on `budgets.py`, `invocation.py`, `unavailable.py`, `programs.py` and the binding.

### Noun and verb refactoring map

| Area | Current shape | Target nouns and verbs |
|---|---|---|
| Command and manual truth | `NAMES`, `run()`, `declared()`, `READS_OWN`, `manuals::GROUPS`, 3,199 lines of prose strings, the `tests/manuals.rs` scraper | `CommandSpec`, `OptSpec`, `FlagKey`, `ProgramDef`, `ParsedArgs`. One `PROGRAMS: &[ProgramDef]` table; `render_manual(&CommandSpec)` generates `Options:` and `Not served:` directly; options are parsed once before the handler is invoked. |
| Builtin options | `OptionTable`, `options() -> Vec<String>`, `stack_words()`, 8 ad-hoc loops | `BuiltinSpec` and `parse_builtin_opts() -> ParsedBuiltin { flags, operands }`, never re-merged with operands. One module group `machine/builtins/` (`mod.rs`, `vars.rs`, `io_builtins.rs`, `dirstack.rs`, `options.rs`, `control.rs`). |
| Shell state and context | `Shell` (44 `pub` fields) and `Hub` (27 `pub` fields) | `ShellState` (persistent, a clean `fork()`), `ExecFrame` (lexical: `in_condition`, `top_level`, `defer_writes`, `piped`), `ExpandMode` (lexical), `RuntimeHub` (private `Transport`, `BudgetLedger`, `WriterRegistry`, `JobTable`). Move `last_sub_status` and `sub_depth` off `Hub`. |
| Wire and native ABI | `format!("{fatal:?}")`, the `_BUDGET_REASON` regex, `Json::Number(f64)`, `Request::Value { name: String }`, `Mapping[str, int]` | A structured `Fatal` JSON object, a `BudgetKey` enum, a `ValueKind` enum, `Json::Int(i64)` and `Uint(u64)`, a Python `ShellBudgets` NamedTuple, `PROTOCOL_VERSION = 20`. |
| Host dispatch (`host.py`) | A 973-line `host.py` and a 6-responsibility `_Host` | Split into `budgets.py`, `unavailable.py` (all refused, unknown and spellings), and focused collaborators inside `host.py`: `OpenFileCache`, `ProgramRunner`, `RefusalLog`, `RequestDispatcher`. |
| Served search (`served.py`) | A 150-line duplicate Python GNU `grep` getopt, a duplicate `find` parser, `bool \| Ran` returns | Call Rust's parser (or share one spec table) so Python never re-parses GNU getopt; replace `bool \| Ran` and `int \| None \| bool` with explicit outcome types (`BoundCheck`, `CountValue`); move `SCAN_TIER_BUDGET` out of `storage.backends` to a verb-layer constant. |
| Caller rights | `caller_rights.py` re-implementing `base.py._gate_entry`, and a side-effecting `Stamping(Visibility)` | Share one write-gate helper between `base.py` and `caller_rights.py` (handling directory `"add"` and file `"write"` consistently); return rights explicitly from row evaluation instead of recording through a side-effecting `Visibility.reads()`. |
| Large Rust modules | `programs/files.rs` (1,946 lines), `programs/text.rs` (1,963), `machine/exec.rs` (2,740), `machine/expand.rs` (2,218) | Split by noun or stage: `programs/find.rs`, `programs/ls.rs`, `programs/copy_move.rs`, `programs/rm.rs`, `programs/sort.rs`, `programs/tr.rs`; `machine/assign.rs`, `machine/redirect.rs`, `machine/subshell.rs`, `machine/expand/{braces,params,glob}.rs`. Add a Rust module-layer and size test alongside `source_rules.rs`. |

## 6. Recommended phasing

Before the pull request merges, correctness and contract fixes, small and surgical:

- Fix the error swallowing of `FileReader::refill` (`files.rs:129-132`) and its OOM double-release (lines 134-135).
- Wire `MemoryHost.read_chunk` (`memory.rs:421-441`) so `laws.rs` tests chunk boundaries.
- Fix the `--` terminator bug in `mapfile`, `unset`, `shopt`, `command` and `wait` (`builtins.rs`).
- Fix the `cp` and `mv` manuals (`manuals/files.rs:56-57` and `186-187`), `find -iwholename`, `date %P` and `%r`.
- Fix `children::run` (`children.rs:48`) so unknown and refused host programs still reach `Request::Start`.
- Move `last_sub_status` and `sub_depth` off the shared `Hub` onto `Shell`.
- Fix `chmod` to read `prog.sh.umask` (`modes.rs:36`).
- Fix `Json::Number` in `wire.rs` for `i64` and `u64`, and the digit guard of `served.py:_count`.
- Fix the clone in `Options::get_set_option` (`shell.rs:206-209`).
- Bump `PROTOCOL_VERSION` to `20`, and add `shutdown_shell_pool()` (or shut the pool down in `shutdown_offload_pool()`).
- Fix the directory write-gate of `caller_rights.py` against `"add"`.

Immediately after the pull request, structural refactors as focused pull requests with zero behavior change:

- Refactor A, a single truth for commands and options: `CommandSpec`, `ProgramDef`, generated manuals; move `xargs`, `timeout` and `man` onto it; eliminate double and quadruple parsing; restore the host-agnostic invariant of `source_rules.rs` by moving vfs-specific manuals and branding to host configuration.
- Refactor B, a typed wire and budgets: a structured `Fatal`, `BudgetKey`, `ValueKind`, Python `ShellBudgets`; eliminate the `_BUDGET_REASON` regex and the duplicate `grep` and `find` parsers of `served.py`.
- Refactor C, the split of state from context and the decomposition of modules: split `Shell`, `ExecFrame` and the `Hub` sub-structs; split `host.py` and `_Host`; break up `builtins.rs`, `exec.rs`, `expand.rs` and `programs/{files,text}.rs`; add an acyclic module-layer lint to `crates/vfs-shell/tests/source_rules.rs`.
