# Structural review: the structure of the shell

A structural review, made apart from the writing of the change. The subject is the shell as it stands on branch `claude/amazing-ramanujan-op9z63` at `94eef8da`: `crates/vfs-shell`, `crates/vfs-shell-wasm`, `crates/vfs-core/src/shell_binding.rs` and `src/vfs/shell/`, 39,215 lines in all, bounded by the scope spec [the shell of 0.1.0](../spec.md). The question is whether the shell has the right nouns (types, modules) and verbs (functions), and whether it is built the way the projects that build this kind of thing have learned to build it. It is a reading review: no test suite, build or probe was run, and no behavioural bug was hunted. Method: read the code and list its nouns and verbs; read six prior-art projects in source; judge the one against the other and against the project's own standards ([how we name](../../../documentation/maintainers/how-we-name.md), [how we code](../../../context/standards/how-we-code.md), `AGENTS.md`); try to refute each finding before keeping it. READ means the file cited was read; INFERRED means reasoning from what was read, or background that no source in hand confirms. Box: about 90 minutes. Two earlier structural reviews of the shell stand at [structural-review.md](../../2026-11-21-the-shell-speaks-bash/reviews/structural-review.md) and [structural-review-2.md](../../2026-11-21-the-shell-speaks-bash/reviews/structural-review-2.md); this one reads the tree after the 0.1.0 landings.

## Disposition

No finding is built on this branch; none blocks the release, and each is a move that keeps behaviour. Each is a draft spec, written with [a second reading](2026-12-09-a-second-reading-of-the-structure-of-the-shell-structural-review.md) that agrees on the moves and differs on their rank. H1: [a line of options is read once, and the host reads what the library read](../../2026-12-09-a-line-of-options-is-read-once-and-the-host-reads-what-the-library-read/spec.md) for step one; step two waits on the paged-grep spec, as the finding says. M1 and M2: [what crosses the shell's boundary is typed and declared once](../../2026-12-09-what-crosses-the-shells-boundary-is-typed-and-declared-once/spec.md). M3: [the way a search runs is one value built by one function](../../2026-12-09-the-way-a-search-runs-is-one-value-built-by-one-function/spec.md). M4, L3 and L4: [a command of the shell is one row and one file](../../2026-12-09-a-command-of-the-shell-is-one-row-and-one-file/spec.md). L1, L2 and L5: [the shell's state is split by how long it lives, and its modules point one way](../../2026-12-09-the-shells-state-is-split-by-how-long-it-lives-and-its-modules-point-one-way/spec.md). The second reading found that the law test this review counts as right missed a manual that misdescribes an option (`cp -i`); the row-and-file spec records that against the choice of generated manual lines.

## Verdict

The structure is sound for a first release. The machine is a sans-IO interpreter with one choke point for effects, the host interface is fourteen keyed requests, the syntax, expansion and execution modules follow the stages of the problem, and the library programs' one option reader is held to the printed manuals by a law test; each of these matches what the field settled on, and none should be reshaped. Two things matter most. First, the grammar of `grep` and `find`, the noun for a read form, and the printer of their output each exist twice, once in the Rust library and once in the Python served layer, held equal by parity tests; the last commits on the branch are that duplication being repaired by hand. Second, the vocabulary the two sides of the boundary share (why a line ended, a budget's name, the exit statuses, an error's name, the shape of a reply) crosses as a Rust `Debug` string, as positions in a tuple and as hand copies on each side. Neither stops the release. The first has a small move that belongs before it; the second has a small move too. The rest (one noun for a command, one file per program) is mechanical work for after the release.

## Sources

Each clone is shallow, was read only, and stands as a sibling of the checkout. No code was copied from any of them. The license was read in each clone straight after cloning.

| Repository | Clone | Commit | Commit date | License | Read |
|---|---|---|---|---|---|
| github.com/mirror/busybox | `/home/user/busybox` | `371fe9f71d445d18be28c82a2a6d82115c8af19d` | 2024-07-14 | GPL-2.0 only | `include/applets.src.h` (one `APPLET` row a name, expanded five ways); `findutils/grep.c` (`//applet:` at 47, `//usage:` from 60, `getopt32long` at 724); `libbb/appletlib.c` (`find_applet_by_name` at 177, `show_usage_if_dash_dash_help` at 921); `libbb/getopt32.c`; `shell/ash.c` (`struct builtincmd` at 8200, flags at 8205 to 8209, `builtintab[]` at 10180); the one-file-per-applet layout of `coreutils/` |
| github.com/uutils/coreutils | `/home/user/uutils-coreutils` | `acb25a2a83653e94626a086c8627527305e53226` | 2026-12-09 | MIT | `build.rs:81` (`UtilityMap`, a name to its main function and its argument definition); `src/uu/<name>/`, one crate a utility; `src/uucore/src/lib/features/` (the code utilities share) |
| github.com/reubeno/brush | `/home/user/brush` | `5c0ff0d8c7b0762d57affe8ae28cad283c3e0774` | 2026-12-09 | MIT | `brush-parser` (`tokenizer.rs`, `parser/`, `word.rs`, `arithmetic.rs`); `brush-core/src/interp.rs` (2,183 lines; `ExecutionParameters` at 35, `apply_assignment` at 1567, `setup_redirect` at 1757); `brush-core/src/expansion.rs`, `patterns.rs`, `regex.rs`; `brush-core/src/builtins.rs:156` (`Registration`); `brush-builtins/src/` (one file a builtin, `factory.rs`) |
| github.com/mvdan/sh | `/home/user/mvdan-sh` | `b9df9d2628739447f5595c7ca23bf17de10953b4` | 2026-12-09 | BSD-3-Clause | the package split `syntax`, `expand`, `pattern`, `interp`; `interp/handler.go` (`CallHandlerFunc` 131, `ExecHandlerFunc` 145, `OpenHandlerFunc` 425, `ReadDirHandlerFunc2` 456, `StatHandlerFunc` 490, `AccessHandlerFunc` 519, `ProcSubstHandlerFunc` 539); `interp/runner.go`, `builtin.go` |
| github.com/BurntSushi/ripgrep | `/home/user/ripgrep` | `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f` | 2026-11-24 | Unlicense or MIT | the crates `matcher`, `regex`, `searcher`, `printer`, `core`; `crates/core/flags/lowargs.rs` and `hiargs.rs` (`matcher()` 386, `mode()` 554, `printer()` 580, `searcher()` 732, `walk_builder()` 896); `crates/searcher/src/sink.rs:102` (`trait Sink`); `crates/printer/src/lib.rs` |
| github.com/google/codesearch | `/home/user/codesearch` | `74a12a911a79b901d1158c48d011b2da1b090fc9` | 2026-08-30 | BSD-3-Clause | `index/regexp.go` (`Query` at 22, `RegexpQuery` at 333, `analyze` at 420); `cmd/csearch/csearch.go:107` |

The bash source was not obtained: `github.com/bminor/bash` asked for credentials and `git.savannah.gnu.org` is outside the session's network. dash, Oils, zoekt and SQLite were not cloned. Nothing below rests on any of them; where bash or GNU coreutils is named without a path, the statement is INFERRED background.

## The shell as built

The shell is four layers. A line enters at the top of this table and its effects leave at the bottom.

| Layer | Where | Nouns | Verbs | Made by, used by |
|---|---|---|---|---|
| Syntax | `crates/vfs-shell/src/syntax/` | the AST (`ast.rs`); `Parser` (one `impl`, 88 methods, no separate lexer); `REFUSED`, `EXPECTED`, `DECLARATIONS`; arithmetic in `arith.rs` | `parse` | made once a line by the machine; read by `exec`, `expand`, `deparse` |
| Machine | `machine/mod.rs` | `Machine`, `Config`, `Limits`, `Step`, `Status`, `Fatal`, `Request` (14 variants), `Reply` (10), `RequestKey`, `HostError` (10), `Entry`, `EntryKind`, `WriteMode`, `ProgramKind` | `Machine::new`, `step`, `cancel` | made by a host; `step` is the whole interface |
| Machine, effects | `machine/io.rs` | `Hub` (budget counters, pending requests, replies, output), `HostCall` | `host_call`, `checkpoint`, `join_all`, the pipes | every effect of the interpreter and of a program passes `host_call` |
| Machine, state | `machine/shell.rs`, `vars.rs`, `bounds.rs` | `Shell` (about 60 public fields), `Fd`, the variable tables, `Bounds` | `fork`, `key` | cloned for a subshell; passed `&mut` to everything |
| Machine, execution | `machine/exec.rs`, `children.rs` | `Flow`, `Ctx`, `Child` | `dispatch` (function, then builtin, then program), `run_program`, `sync_path`, `children::run` | the tree walk |
| Machine, expansion | `machine/expand.rs` | fields and parts | brace, tilde, parameter, arithmetic, command substitution, splitting, pathnames, in bash's order | called by `exec` and `builtins` |
| Machine, builtins | `machine/builtins.rs` | `BUILTINS` (62 names), `SPECIAL`, `KEYWORDS`, `OptionTable` and twelve `*_OPTIONS` | `run` (one `match` on the name), `options` | called by `dispatch` |
| Kernels | `machine/pattern.rs`, `regex.rs`, `printf.rs` | `Pattern`, `Regex` | compile, match, format | import nothing from the interpreter; used by `expand`, `builtins` and the programs |
| Programs | `programs/` | `Prog` (`sh`, `name`), `Forms`, `Long`, `Misuse`, `Parsed`, `NAMES` (38), each program's `Forms` constant and options struct | `run` (one `match`), `getopt`, `resolve`, `declared`, one `async fn` a program | called by `run_program` for `ProgramKind::Library` |
| Manuals | `manuals/` | `Manual`, `Group`, `Kind`, `Reads`, `GROUPS`, `NO_OPTIONS`, `SPELLINGS` | `entry`, `manual_of`, `printed`, `version`, `reads` | read by `builtins::run`, by `programs`, and by the extension |
| Reference host | `host/memory.rs` | `MemoryHost` | answers every request from memory | the crate's tests |
| Wire | `crates/vfs-shell-wasm/src/wire.rs` | `WireStatus`, a hand-written JSON reader | `encode_step`, the decoders, `error_of`, `kind_of`, `error_name`, `kind_name` | the wasm module's two exports |
| Runtime and binding | `crates/vfs-core/src/shell_binding.rs`, `python.rs` | `ShellMachine`, `StepTuple`, the three status constants | `new`, `step`, `cancel`, `decode_reply`, `encode_request`; `shell_manual`, `shell_version`, `SHELL_PROGRAMS`, `SHELL_BUDGETS` | fuel, the epoch deadline and the memory limit are enforced here |
| Host | `src/vfs/shell/host.py` | `_Host`, `_Metered`, `_Spent`, `LIMITS`, `BUDGETS`, `HOST_BUDGETS`, `RouterLines` | `run_line`, `run_cli`, `_Host.answer` and one method a request | called by the router |
| Host, programs | `src/vfs/shell/invocation.py`, `programs.py`, `unavailable.py` | `Router`, `Caller` (Protocols), `Invocation`, `Ran`, `Reads`, `Out`, `PROGRAMS` (11), `USAGE` | `_getopt`, one coroutine a verb program, `report` | answers `Request::Start` |
| Host, served reads | `src/vfs/shell/served.py`, `patterns.py` | `_GrepForm`, `_Walks`, `_GrepRoot`, `_FindTest`, `SCAN_BOUND`, `WALK_BOUND`, the nine `_GREP_*` tables | `grep`, `find`, `_grep_form`, `_grep_print`, `_find_expression`, `_find_passes`, `verb_regex` | tried first for `grep` and `find`; `None` hands the line to the library |

Concepts the specs, the reference page or the code's own comments name that have no noun in the code:

- **A command.** A name with its kind (keyword, special builtin, builtin, library program, host program, refused, unavailable), its option table, its manual and its function. No type holds it. It is spread over about fifteen name tables in Rust and six in Python (finding M4).
- **The way a search runs.** The search spec's decision 4 and the reference page's table name three ways and a refusal: from the index, by a bounded scan, by a bounded walk, refused. In the code it is a return of `Ran`, `Reads` or `None`, an `allow_scan` flag and a trial call (finding M3).
- **Why a line ended.** `Fatal` in the machine; a `Debug` rendering of it on the wire; a regular expression and three `startswith` tests in the host (finding M1).
- **A budget.** A string literal at each spend site in Rust, a key of `limits` in Python, and a table that maps the one spelling to the other (finding M1).
- **A read form of `grep`.** `Options`, a struct of booleans, in Rust; `_GrepForm.options`, a set of strings with the same names, in Python (finding H1).
- **An option.** A bare `char`, with an arbitrary capital for an option that has only a long name (finding L4).
- **"The line's writes land before a path is asked about."** A rule each caller applies by calling `sync_path` first (finding L1).

Nouns in the code that no spec or page names: `manuals::STUB`, `PENDING`, `Group.stubs` and `Group.forms_run`, which are bookkeeping of the build that wrote the manuals (finding L3).

## Findings

Ranked High, Medium, Low. One High, four Medium, five Low.

### H1 (High). The grammar of `grep` and `find`, the noun for a read form, and the printer each have two homes. READ.

**What the code has.** The library's `grep` declares its options once, as `GREP: Forms` in `crates/vfs-shell/src/programs/grep.rs`, reads them with `getopt` (`programs/mod.rs:469`, with long-name prefixes resolved by `resolve` at 555), keeps them in `struct Options` (`grep.rs:10`) and prints inside `grep()` and `search()` (`grep.rs:117`, `514`). The host's served layer does all four again. `src/vfs/shell/served.py:412` `_grep_form` is a second reader of GNU's option grammar for `grep`: clusters, attached values, `-NUM`, `--`, long names by unique prefix. To resolve a prefix as the library does it carries `_GREP_LIBRARY_LONG` (148), a hand copy of the long names in the Rust `GREP` table, and `_GREP_LONG_SAME` (160). `_GrepForm.options` (190) holds the Rust struct's field names as strings. `_grep_print` (360), `_grep_order` (633, "the key the library's walk prints in") and `_shown_beneath` (639) are a second printer of grep output. `_find_expression` (726) and `_find_passes` (773) are a second reader and a second evaluator of `find`'s tests. `src/vfs/shell/programs.py:298` `_getopt` is a third GNU-style reader, for the nine verb programs, and it does not resolve a long name by prefix where the Rust reader does. `programs.py:47` `USAGE` copies the first line of each Rust manual, and a test holds the two equal. The list of forms the index serves is stated four times: the Python tables, `FILES_FROM_UNSERVED` at `grep.rs:37`, the grep manual's text, and `documentation/reference/shell.md`.

**The symptom.** Two of the branch's last six commits to `served.py` teach the Python reader a rule the Rust reader already had: `e97d417a` ("a long option takes its value as the next word and is read by a unique prefix, as the library reads it") and `c7c1a0f0` (a prefix of long names that stand for one option). Each difference between the two readers is found by a probe or a review and fixed by hand, in the copy.

**What prior art does.** ripgrep reads the command line once into `LowArgs`, lowers it once into `HiArgs` (`crates/core/flags/hiargs.rs`), and builds the matcher, the searcher and the printer from that one value (`matcher()` 386, `searcher()` 732, `printer()` 580). Its printers implement `Sink` (`crates/searcher/src/sink.rs:102`): they are handed matches and do not know where the matches came from. codesearch, which answers a regular expression from a trigram index as the served `grep` does, parses the pattern once and derives both the index query and the matcher from the one parsed value (`cmd/csearch/csearch.go:107`, `index/regexp.go:333`). The field settled there because a tool with two ways to find matches must still be one tool to its caller: one grammar, one output.

**The move, in two steps.** Step one, small, before the release: the reader has one home. The extension already links `vfs-shell` natively and already exports `shell_manual`, `shell_version` and `SHELL_PROGRAMS` (`crates/vfs-core/src/python.rs`). `getopt` and `declared` are public and pure. Export one more function beside them, the reader itself: given a program's name and its words it returns the option pairs and the operands, or the misuse; given a table (flags, valued flags, long names) it does the same for a host program. `_grep_form` then starts from parsed pairs and keeps only what is the host's to decide: which options the index serves, which make the library walk, which are ignored. `_GREP_LIBRARY_LONG`, `_GREP_LONG_SAME`, `_grep_long_name` and the cluster loop go. `programs._getopt` becomes a call, and the verb programs gain prefix resolution, which is the one caller-visible change and is the GNU behaviour. `USAGE` is derived from `shell_manual(name)` and its parity test goes. Size: about 40 lines of Rust, about 200 lines of Python removed. It keeps behaviour except for the prefix rule named.

Step two, a spec of its own, after the release: the form and the printer have one home. The library's `grep` and `find` always read the line and always print. Where the index can answer, the host answers a search request with matches as data, and the library's one printer prints them, as a `Sink` is handed matches. `_grep_print`, `_grep_order`, `_shown_beneath` and `_find_passes` go, and with them the parity tests that hold two printers equal. This changes the boundary (a new request, or `Start` answered with data), so it belongs with [the boundary in binary](../../2026-11-21-the-shell-crosses-its-boundary-in-binary/spec.md) and [a served grep hands its matches a page at a time](../../2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time/spec.md), which already plans for matches to cross in pages.

**Why the code is as it is.** `Request::Start` hands the host the raw words, the same shape as mvdan/sh's `ExecHandlerFunc(ctx, args)` (`interp/handler.go:145`), and the served layer was built host-side on 2026-11-22 with its output pinned to the library's by parity tests. That was the short path to "a search of a tree never walks". The parity tests are real and should stay until step two replaces what they guard.

**Refutation tried.** The host must know the form before it can choose index or library, so some reading on the host side is necessary: true, and step one keeps the choosing in Python and moves only the reading. The [one option reader](../../2026-12-04-the-shell-has-one-option-reader/spec.md) spec scoped itself to the Rust library programs: true, and that scope is the gap. The finding stands.

### M1 (Medium). Why a line ended crosses the boundary as a `Debug` string, and a budget's name and the exit statuses are copied by hand on each side. READ.

**What the code has.** `crates/vfs-shell-wasm/src/wire.rs:286` writes the reason as `format!("{fatal:?}")`, the Rust `Debug` rendering of `Fatal`. The runtime writes strings of the same shape by hand for the endings it decides itself: `format!("Budget(\"fuel\", {fuel})")`, `"Cancelled"`, `"Deadline"` (`crates/vfs-core/src/shell_binding.rs:303`, `557`, `593`, `629` to `641`). The host reads them back with `_BUDGET_REASON = re.compile(r'Budget\("(\w+)", (\d+)\)')` and `reason.startswith("Budget")`, `"Cancelled"`, `"Deadline"` (`src/vfs/shell/host.py:446`, `562`); anything else is classified `internal`. A rename of a `Fatal` variant therefore changes a caller's error kind with no compile error on either side. The machine names budgets `"output"`, `"memory"`, `"source"` in string literals at its spend sites; the `limits` keys are `output_bytes`, `memory_bytes`, `source_bytes`; `host.py:435` `_BUDGET_KEYS` maps the one to the other, and `shell_binding.rs` `default_budgets()` and `limits_from()` spell each key again. The exit statuses are declared three times: 137 and 130 in `machine/mod.rs:394` to `395`, 124, 137 and 130 in `shell_binding.rs:44` to `46`, and 137 and 124 in `host.py:116` to `119`. `host.py:576` `_UNCOUNTED` is a hand twin of the rule at `machine/io.rs:193` to `196`, and its docstring says so.

**What the standards say.** [How we name](../../../documentation/maintainers/how-we-name.md): one concept has one noun, in public code and in private code. `AGENTS.md`, "Code smells", names primitive obsession. A `Debug` rendering is a format for a log; Rust makes no promise about it, and no project read here parses one.

**The move.** A `Budget` enum in `machine/mod.rs` whose `name()` is the `limits` key, so `Fatal::Budget(Budget, u64)` and no mapping table. `encode_step` writes the ending as fields: a kind (`budget`, `cancelled`, `deadline`, `internal`), the budget's name, its limit, a message. The binding hands those fields to Python; `_Spent.of` and `_ended` read fields. The three statuses and the uncounted requests are exported once from the extension, as `SHELL_BUDGETS` already is. Size: about 150 lines across `machine/`, `wire.rs`, `shell_binding.rs`, `host.py` and their tests. It keeps behaviour.

**What to keep.** Three layers enforce budgets, each where the budget can be measured: the machine counts its own work, the runtime counts fuel and module memory, the host counts the verbs its programs call. That split is right. Only the shared words need one home.

### M2 (Medium). The boundary's vocabulary is written out by hand five times a variant, and its Python edge is positional. READ.

**What the code has.** A request or reply variant is spelled in the enums (`machine/mod.rs`), in the wire's encoder and decoder (`wire.rs`), in the binding's `encode_request` and `decode_reply` (`shell_binding.rs:813`, `724`), and in `_Host.answer` (`host.py`). `error_of` and `kind_of` exist in `wire.rs` (158, 173) and again in `shell_binding.rs` (709, 701). A request reaches Python as a dict with named keys; a reply returns as a positional tuple. `decode_reply` accepts a stat reply of six, four, three or two fields and an entry of five, three or two, and the tuple's order (kind, size, executable, modified, readable, writable) is not the struct's. `host.py` builds the stat reply as `(*facts, can_read, can_write)`.

**What the standards say.** `AGENTS.md`, "Code smells": positional indexing that decodes a hidden field of a heterogeneous structure; name the structure. The arity fallbacks are what remains of fields added one landing at a time.

**The move.** The names live with the types: `HostError::name()` and `from_name()`, the same for `EntryKind` and `WriteMode`, in `machine/mod.rs`; the two copies of `error_of` and `kind_of` go. Replies cross the Python edge with named fields, as requests do, and the arity fallbacks go. Size: about 120 lines, behaviour kept. Declaring each variant's coding once is not a new spec: it is a requirement to add to [the boundary in binary](../../2026-11-21-the-shell-crosses-its-boundary-in-binary/spec.md), which rewrites this code anyway.

**Why the code is as it is.** The crate has no dependencies, so there is no derive to lean on, and the boundary's rewrite was deferred on 2026-11-22. Both are sound. The finding is only that the hand-written copies have grown past what a deferral should carry.

### M3 (Medium). The way a search runs has no noun and no single function. READ.

**What the code has.** The [search spec](../../2026-12-09-a-search-of-a-tree-is-answered-from-the-index-or-says-it-is-not-and-never-walks/spec.md) and the reference page name the ways: from the index, by a scan under `SCAN_BOUND`, by a walk under `WALK_BOUND`, refused. In `served.py` the decision is spread through `grep()` (223 to 331): `_grep_form` may return `_Walks`; `_walk_gate` may refuse; a first call to the verb may come back `unindexable_pattern` and be retried with `allow_scan=True`; `-v`, `-c` and `-L` each add a bound of their own. The answer `None` means "the library runs this line" for three different reasons: the line is no tree search, the line is a misuse the library will word, or the walk is under its bound.

**What prior art does.** ripgrep names its decision: `HiArgs::mode()` returns a `Mode`, and `main` matches on it. codesearch returns a `Query` value before anything runs. A plan that is a value can be printed, tested without a store, and read in one place.

**The move.** One small sum type in `served.py`, named for what the spec calls it, with a variant for each way: served (with the form), walked by the library (with the count it was held to), handed to the library unchanged, refused (with the words). One pure function a program builds it from the words and the roots' counts; `grep()` and `find()` execute it. Size: a reshaping of about 150 lines in one file, behaviour kept. It fits best with step two of H1 or with the paged-grep spec, since both rewrite the same function.

**Refutation tried.** The trial call looks like a second home for "is this pattern indexable". It is not: the verb decides that, in `crates/vfs-core/src/gram_plan.rs`, and asking it is right. The plan type would carry "scan allowed" as a field the retry sets; the retry stays.

### M4 (Medium). A command has no noun, and a program is not a unit of the source. READ.

**What the code has.** What is true of a name is spread over these tables. In Rust: `BUILTINS`, `SPECIAL`, `KEYWORDS` and the `run` match in `machine/builtins.rs` (22, 86, 91, 132), with twelve `*_OPTIONS` constants; `REFUSED` and `DECLARATIONS` in `syntax/parser.rs` (19, 77), the second repeating an arm of the builtins match; `writes_nothing_else` in `machine/exec.rs:2377`, which decides by the names `echo`, `:`, `true`, `printf`, `cat`; `NAMES`, the `run` match, `declared` and `READS_OWN` in `programs/mod.rs` (33, 41, 599, 641); `NO_OPTIONS`, `SPELLINGS`, `reads` and each group's `MANUALS` in `manuals/`. In Python: `PROGRAMS`, `USAGE`, `SPELLINGS` (a copy of the Rust one, `host.py:198`), `REFUSED_PROGRAMS`, `UNKNOWN_PROGRAMS`, `UNAVAILABLE_PROGRAMS`. A program's option table, its function and its manual live in three places grouped two ways: `find`'s code is in `programs/files.rs` and its manual in `manuals/search.rs`. `programs/files.rs` holds eight programs and `programs/text.rs` nine.

**What prior art does.** Every project read keeps one row a name and one file a command. busybox: one `APPLET` row in `include/applets.src.h`, expanded into the prototype, the name table, the usage table and the links; the row, the usage text and the option string sit in the applet's own file (`findutils/grep.c:47`, `60`, `724`). uutils: `UtilityMap` maps a name to its main function and its argument definition (`build.rs:81`), one crate a utility, shared code in `uucore`. brush: `Registration { execute, content, special_builtin, declaration_role, .. }` (`brush-core/src/builtins.rs:156`), one file a builtin, one map in `factory.rs`. ash: `builtintab[]` with the special, regular and assignment flags on each row (`shell/ash.c:8205`, `10180`). The field settled there because a command is added, changed and removed as a unit, and a flag kept apart from its row is the one that gets forgotten.

**The move.** One file a program under `programs/`, holding its `Forms`, its function and its `Manual`; families that share code (`cp` and `mv`, `head` and `tail`) may share a file. One table with a row a name that carries the name's flags: special, declaration, reads no option, only prints, refused and why. `NAMES`, `BUILTINS`, `SPECIAL`, `NO_OPTIONS`, `DECLARATIONS` and the name tests in `writes_nothing_else` are read from it. Size: large in lines moved, small in lines changed; mechanical; behaviour kept. It is a spec of its own, and it should be the same landing as [the shell's code calls a builtin a builtin](../../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md), which renames the same tables. [jq built into the shell](../../2026-12-06-jq-is-built-into-the-shell-as-a-filter-every-line-can-use/spec.md) adds a large program; it is cheaper to add after this move than before.

**Refutation tried.** The `match name` dispatch is the plain way to call `async fn`s in Rust without boxing, and it can stay: the move is the flags and the files, not the dispatch. The law tests in `crates/vfs-shell/tests/manuals.rs` (`every_name_has_one_entry`, `every_manual_lists_what_its_reader_declares`) already catch a missing row. That is why this is Medium and after the release: the tables are many, but they are guarded.

### L1 (Low). The fence around a program is open, and one rule is applied by each caller. READ for the sites, INFERRED for the hazard.

`Prog` (`programs/mod.rs:153`) is the programs' view of the shell, but its field `sh` is public and programs reach through it at about twenty sites (`prog.sh.error_text`, `write_fd`, `exported`, `bounds`, `hub`, `sync_path(prog.sh, ..)`). The rule that the line's pending writes land before a path is asked about is `sync_path` (`machine/exec.rs:2251`), called by each caller before its request: `machine/test.rs:56`, `machine/files.rs` `list_all` and `programs/files.rs` `lookup` call it; `is_directory` in `machine/builtins.rs:1621` and `is_dir` and `exists` in `machine/expand.rs` send `Request::Stat` without it. Whether a pending write can exist at those three sites was not traced, so no bug is claimed. The structural point is that the rule has no single home. The move: the path requests (`Stat`, `List`, `Read`) go through one function in `machine/files.rs` that syncs first, `Prog` gains the handful of methods programs reach around it for, and `sh` becomes private. About 100 lines, behaviour kept where the three sites are shown to need no sync, and a fix where one is shown to.

### L2 (Low). Ten fields of `Shell` are the passing context of one command or one word. READ.

`defer_writes`, `in_condition`, `stage_input`, `piped`, `literal_splits`, `single_word`, `in_funsub`, `top_level`, `in_background` and `break_status` are set before a call and restored after it by hand, 44 times outside `shell.rs`. brush passes such context as a value, `ExecutionParameters` (`brush-core/src/interp.rs:35`); mvdan/sh keeps it in fields of its runner, as this code does. Prior art is split, so this is a note: a set-and-restore that an early return skips is the usual failure, and a guard or a parameter removes it. No move is proposed before one of them is shown to have leaked.

### L3 (Low). The manuals module ships the bookkeeping of its own build. READ.

Every group in `manuals/` has `STUBS = 0` and `PENDING` is empty, so `STUB`, `PENDING`, `Group.stubs`, the stub branch of `printed` and `Group.forms_run` (a count of the forms the tests run, kept in `src`) describe a state that has ended. The move: delete them, and let the test that counts forms own its count. About 40 lines, behaviour kept, before the release.

### L4 (Low). An option's identity is a bare `char`. READ; the comparison with GNU is INFERRED.

`Parsed` is `(Vec<(char, String)>, Vec<String>)`. An option with only a long name is given an arbitrary capital, explained in a comment (`'K'` for `--color`, `'J'` for `--line-buffered` in `grep.rs`; six more in `sed.rs`), and `--help` and `--version` are two private-use code points. A program consumes its options in a `match` whose wildcard arm ignores what it does not name; landing 2's review found `--update` declared and never read for that reason. GNU's programs name such codes in an enum. The move, after M4: a program's options are an enum of its own, so the `match` is exhaustive and a declared option that is never read does not compile. It is a change to every program and is not worth making alone.

### L5 (Low). Four placements. READ.

`machine/pattern.rs`, `regex.rs` and `printf.rs` import nothing from the interpreter and are used by the programs as much as by the machine; mvdan/sh keeps `pattern` as a top-level package for the same reason. `crates/vfs-shell/src/lib.rs` says the crate is "three parts that point one way", while it declares five modules and `machine`, `programs` and `manuals` import each other. `REFUSED`, a policy table of command names and reasons, lives in the parser (`syntax/parser.rs:19`) and is read by `exec`, `builtins` and `manuals`. `sed`'s driver (`run_sed`, `sed_failed`, `sed_input`) sits in `programs/mod.rs:736` to `809`, not in `sed.rs`. The moves: correct the doc of `lib.rs` now, since it is the first thing a reading of the crate meets; fold the other three into M4's landing.

## What is right

These were tested against prior art and should not be reshaped.

- **The machine is sans-IO.** `Machine::step(replies)` returns output and keyed requests; every effect passes `io::host_call`. This is the shape of mvdan/sh's handler functions (`interp/handler.go`) taken one step further, and it is what lets the wasm module, the memory host and the Python host run the same interpreter.
- **The host interface is narrow.** Fourteen requests stand against mvdan/sh's seven handlers plus the file changes the programs need. `Start`, answered `Library`, `Started` or `Refused`, is the exec-handler pattern.
- **No `Host` trait.** There is one real host, and the 2026-11-22 ruling says the shell is no platform for others. A trait would be speculative generality.
- **`exec.rs` holds pipelines, commands, assignments and redirections together.** brush's `interp.rs` holds the same four in 2,183 lines. Splitting `exec.rs` would not follow prior art.
- **`parser.rs` is one recursive-descent parser with no separate lexer, and arithmetic is split out.** Bash's grammar is context-dependent at the character level; mvdan/sh's lexer and parser are one type across two files for the same reason.
- **`expand.rs` follows bash's order of expansion, stage by stage,** and its banners name the stages.
- **`sed.rs` is one large thing in functional-core shape:** `run(args, stdin, files)` returns output and writes, and the driver applies them.
- **Two option readers in Rust are two parity targets.** `OptionTable` and `options` read as bash's builtins read; `Forms` and `getopt` read as GNU's `getopt_long` reads. They should not be merged.
- **`Forms` is the optstring and long-table tradition** of `getopt32` (`libbb/getopt32.c`), declared as data.
- **`--help` is answered before the program runs, with a short list of names exempt.** busybox does the same in `show_usage_if_dash_dash_help` (`libbb/appletlib.c:921`), with nearly the same list.
- **The manual is held to the reader by a law test.** `every_manual_lists_what_its_reader_declares` parses the printed options and compares them with `Forms`. busybox and uutils write usage by hand with no such check; this is stronger than the field's practice.
- **`bounds.rs` and `children.rs`** are small single-purpose nouns: one way a program is bounded, one way a program runs another.
- **The crate has no dependencies and forbids `unsafe`,** and `tests/source_rules.rs` holds its source rules.
- **`SCAN_BOUND` is imported from the verb's own constant,** not copied.
- **`Router` and `Caller` are Protocols,** so the shell sits beneath the router and imports nothing of it; `Invocation`, `Ran`, `Reads` and `Out` are clear nouns.
- **Each budget is enforced where it can be measured** (M1 keeps this).

## A suggested order

Before the first release, each small and behaviour-keeping, none a spec of its own:

1. H1 step one: export the Rust option reader through the extension; `_grep_form`, `programs._getopt` and `USAGE` read from it.
2. M1: `Budget` as an enum named by its `limits` key; the ending crosses as fields; the statuses exported once.
3. L3: delete the stub bookkeeping from `manuals/`.
4. L5, first part: correct the doc of `lib.rs`.

After the release, joined to specs that already exist:

5. M2: named replies now if cheap; the once-declared coding as a requirement of [the boundary in binary](../../2026-11-21-the-shell-crosses-its-boundary-in-binary/spec.md).
6. M3: the plan type, written with [a served grep hands its matches a page at a time](../../2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time/spec.md).

After the release, as specs of their own:

7. H1 step two: one form and one printer for `grep` and `find`; the host answers with matches as data. It depends on 5 and 6.
8. M4: one row a name, one file a program, landed with [the shell's code calls a builtin a builtin](../../2026-12-06-the-shells-code-calls-a-builtin-a-builtin/spec.md) and before jq. L1, L4 and the rest of L5 ride on it.

L2 waits for evidence.

One line: the machine and its interface are right; give the option reader, the reason a line ended and a command each one home, the first two before the release.
