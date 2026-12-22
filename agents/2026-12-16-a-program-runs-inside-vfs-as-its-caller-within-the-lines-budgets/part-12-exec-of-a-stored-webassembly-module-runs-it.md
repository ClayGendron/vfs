# `exec` of a stored WebAssembly module runs it as its caller, where the application allows it

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 12 of [the plan](plan.md), and the last one built for 0.1.0. This text is not reviewed; [the earlier review](reviews/part-12-spec-review.md) read the text of 2026-12-16. Nothing is built. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe, beside its output. Five probes were written for this part: [the answers probe](probes/release-0.1.0/what_a_stored_module_answers.py), [the cost probe](probes/release-0.1.0/what_a_hostile_module_costs_to_compile.py), [the loop probe](probes/release-0.1.0/how_long_a_stored_module_holds_the_event_loop.py), [the toolchain probe](probes/release-0.1.0/what_modules_of_common_toolchains_need.py) and [the kernel probe](probes/release-0.1.0/a_stored_module_runs_by_exec_as_its_caller.py).

## The outcome wanted

An application that trusts its callers to compile code sets one budget. Its callers then keep a compiled program in vfs, mark it executable, and run it by its path.

```python
fs = AsyncVirtualFileSystem(storage, shell_budgets={"stored_module_bytes": 4 * 1024 * 1024})
await fs.write(path="/work/count.wasm", data=module, executable=True, authority=alice)
run = await fs.exec("/work/count.wasm", ["a.txt"], cwd="/work", stdin=b"in", authority=alice)
```

```
$ cd /work
$ ./count.wasm a.txt | sort
```

- **The program runs as its caller.** Each file it opens is a verb of that caller, judged by the caller's rights, the policies and the session.
- **It is bounded as every program is**, by the budgets of [part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md).
- **A file that cannot run says why**: "cannot execute binary file: the program lacks the export `_start`", 126.
- **An application that sets nothing runs no stored module.** Its callers get today's answer.

## Builds on

- **Spec 5, built on `spec-5-side-specs`**: `_exec_script_streams`, which runs a stored file as its caller (`src/vfs/base.py:4303-4345`, its [part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)), and the reads and checks of `src/vfs/shell/scripts.py`.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: `shared_wasiverse()` (7). **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) and [part 4](part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md)**: `CallerFiles` and `caller_mount`. The number after a name is that part's decision.
- **Part 5**: `budget_for`, `RunMeter`, `within` (17), the places (15), a cancelled start (20) and `RunRefused` (25).
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**: the inputs it refuses (10), the directory (11), the environment (12), the answer (13 to 16) and the forked worker (15).
- **[Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)**: `run_stored_script_streams` may answer something that is not a finished run (7). This part adds a second such answer.

The build order is parts 2 to 6 and 10, and then this one. It needs part 10 for that answer type alone.

## Terms

- **A module**: a compiled WebAssembly program, the core format of version 1. Its first eight bytes are `\0asm\x01\0\0\0`, called **the magic** here.
- **To compile**: to turn a module into the machine's own code, which is done once before its first run.
- **Function cost**: wasiverse's estimate, made by reading the bytes, of what the compiler will spend on one function.

## What is so today

### vfs

- **A stored module does not run.** It answers `vfs.wrong_kind`, 126, "cannot execute binary file: Exec format error" (EXECUTED, the kernel probe; `src/vfs/shell/scripts.py:156-186`). One over `source_bytes` answers 137 before that.
- **vfs already knows which files are modules.** A write of bytes that begin with the magic stores the type `application/wasm`, over any declared type (`src/vfs/models/media.py:95-131`). The type is a column of the entry, so the first read of a stored file can ask for it at no further statement. A declared type stands only where the magic is absent, and a component, a different format, is `application/octet-stream` unless declared (EXECUTED, the kernel probe).
- **The order of the checks before a stored file is read**: the system actor; a call made while a policy is asked; `arguments=`; the size of the words and variables; the depth of `exec`; the policies (`src/vfs/base.py:4318-4334`).

### wasiverse 0.1.0

`run_wasm_async(wasm, args, …)` compiles and runs one module (READ, `python/wasiverse/_wasm_run.py:180-245`).

- **What a module is handed** (EXECUTED, the answers probe): `args` exactly, its own name first; the variables given and `PWD`; the input whole. Its one folder is `/`.
- **A relative name starts at `/` unless the program enters `$PWD` itself**, since WASI has no working directory. Rust's library does not enter it: `a.txt` in `/work` opened `/a.txt`. Go's does (EXECUTED, the toolchain probe).
- **What it refuses, and how** (EXECUTED, the answers probe). Every refusal comes before the first file call.

    | The file | Raised | The text begins |
    |---|---|---|
    | not a module, cut short, a component, or in need of a feature that is off, such as shared memory | `RuntimeError` | `Wasmtime error: failed to compile arbitrary wasm: ` |
    | with no `_start`, or one that takes a parameter | `RuntimeError` | `the program lacks the export ` |
    | with an import that is not WASI preview 1, a memory import, or the host call | `RuntimeError` | `disallowed import ` |
    | with a WASI import of the wrong type | `RuntimeError` | `Wasmtime error: instantiate_pre failed: ` |
    | over `max_wasm_bytes` | `ValueError` | `the WebAssembly file is ` |
    | with a function over `max_wasm_function_cost` | `ValueError` | `function N of the WebAssembly file has an estimated compile cost of at least ` |

- **The text can hold the module's own words, at any length.** An import with a name of 3,000 bytes was quoted whole (EXECUTED).
- **A module that asks for more memory than the limit ends as any run does**: "memory limit exceeded", with no fuel spent. A table that is too large, a fault and `unreachable` are traps (EXECUTED).
- **Compiled modules are kept in memory, never on disk.** The cache is one for the process, keyed by the SHA-256 of the bytes, and holds up to 128 MiB of module bytes, the least recently used leaving first (READ, `crates/wasiverse-core/src/cache.rs:1031-1110`). The same bytes ran again with no compile. A changed byte was compiled anew. Four first runs of one module at once compiled it four times (EXECUTED).

### What a compile costs

**wasiverse says a caller's file is trusted to compile.** "The compile comes before the run, and the time limit, the memory limit, and a cancel do not stop it" (READ, wasiverse's `SECURITY.md:11`). Its two limits refuse the shapes it knows to be costly, and it promises nothing beyond them.

EXECUTED on four cores with other work on them, the cost probe. Each module was written to be dear just under the function cost named.

| Size | Function cost | Peak memory | Processor time |
|---|---|---|---|
| 100 KB | 1,000, wasiverse's default | 3.8 GiB | 7 s |
| 1 MiB | 50 | at most 453 MiB over five shapes | 5 to 15 s; a wider search, whose output is not kept, read up to 18 s |
| 4 MiB | 50 | 1.8 GiB | 19 s; another shape was still compiling at 45 s |

- **A deadline does not end a compile.** With `timeout_s=0.2`, a module of 2.1 MB answered after 5.9 s. A task cancelled at 0.2 s ended at 5.7 s, with no file call made (EXECUTED, the answers probe).
- **The event loop goes on.** The longest gap between two turns of the loop was 17 ms over a compile of 3.4 s, and 12 ms over four at once, where an idle loop on that machine had 10 ms. A run from the cache copies and hashes the body: 17 ms at 1 MiB, 44 ms at 4 MiB and 121 ms at 16 MiB. An `awk` beside a compile answered in 0.01 s (EXECUTED, the loop probe).
- **Honest modules cost little and can be large** (EXECUTED, the toolchain probe). C's `hello` is 382 bytes. Three stripped Rust tools are 37 to 101 KB; as `cargo` builds them, with debug names, 2.2 MB. A small Go tool is 2.7 MB, and one that links archives, images and JSON 8.6 MB. The dearest function in any has a cost of 28. A first run took 0.2 s or less for C and Rust, 2.2 s for the small Go tool and 8.7 s for the large.

## The problem

A caller can store a compiled program and cannot run it. wasiverse can run it safely, but not compile it safely: a module of 100 KB took 3.8 GiB of the host's memory. Other callers' work lives in that same process. So who may cause a compile is the host's decision, and the size and shape of what is compiled must be bounded.

## Decisions

### Who decides that modules run

1. **`shell_budgets` gains `stored_module_bytes`, the largest stored module the file system runs, and it is 0 by default: none runs.** It is a field of `ShellBudgets` and a member of `HOST_BUDGETS`, a count from 0. It is not in `LIMITS`, so the shell's machine is never handed it, and not in `LOWERABLE`, so a `cli` call that names it is refused `vfs.invalid`, as with part 5's two. Reason: a caller who may write a file and mark it may then make the host compile it, wasiverse calls that a matter of trust, and a compile can end the process with everyone's calls in it. Only the application knows whether its callers have that trust. On by default can come later without breaking an application; the reverse cannot. Choice 1 gives the other side.
2. **At 0 every answer is today's, and nothing new is read.** That is 126, "Exec format error", or 137 over `source_bytes`.

### How a module is known

3. **The stored type sends a file this way, and the magic proves it.** `SCRIPT_TEXT_COLUMNS` gains `mime_type`. Where the first read answers a body stored as bytes with the type `application/wasm`, the file is judged as a module. When its body is read, it must begin with the magic, or the answer is "cannot execute binary file: Exec format error". Reason: the first read answers the type with no body, so a module over `source_bytes` needs no second statement to be told from a script; and a declared type is only a claim. A text body declared `application/wasm` still runs as a script, as it does today (EXECUTED, the kernel probe).
4. **A component and any other version of the format answer as today**, 126. Reason: wasiverse runs version 1 alone (EXECUTED), and the plan leaves components out.
5. **`bash count.wasm` answers as today**, 126, "cannot execute binary file". Reason: it asks for a script.

### The checks and their answers

6. **After the checks that `exec` makes today, a module meets these, in this order.** None starts a program, and each writes nothing to either stream, but for the wait for a place, which answers part 5's line as it does for a word.

    | Check | Kind | Status |
    |---|---|---|
    | the caller's `read` at the path, by the read itself | the read's: `not_found`, `permission_denied`, `unauthenticated` | 127, 126, 126 |
    | the executable bit | `vfs.permission_denied` | 126 |
    | `size_bytes` over `stored_module_bytes`: "stored_module_bytes budget of N exceeded" | `vfs.budget_exhausted`, with `data={"budget": "stored_module_bytes", "limit": N}` | 137 |
    | a worker forked after the start, as part 6's decision 15 | `vfs.unsupported` | 126 |
    | input over 16 MiB (part 5, decision 13) | `vfs.budget_exhausted` | 137 |
    | a word or a variable that is not UTF-8, or a variable beginning `_PYTHON_` (part 6, decision 10) | `vfs.invalid` | 2 |
    | a place in time (part 5, decision 16) | `vfs.timeout` | 124 |
    | the second read: its right, bit, size and kind again, then the magic | as above; `vfs.conflict` for a file that is text by now | that kind's |
    | wasiverse's own refusal of the file (decision 11) | `vfs.wrong_kind` | 126 |

    A module is measured against `stored_module_bytes` and never against `source_bytes`. Reason: the bit comes before the size as for a script, and each bound names the thing it bounds. The forked worker is judged where `self._programs_pid` is set and is not this process's id. Where no catalogue was read before the fork, wasiverse's own error is part 5's `failed`.
7. **The body is read after the place is had, inside part 5's `start`, by one ranged `read` as the caller.** `read_module_body(router, path, *, limit, authority) -> bytes | list[ResultError]`, in `scripts.py`, asks `SCRIPT_BYTES_COLUMNS` over `(0, limit + 1)`, clamped as today. Reason: at most `program_runs` bodies are then held, and the deadline bounds the read. It is the kernel's own read, as a script's is, so it is not charged to the run's verb calls and no ceiling of a wire reply cuts it (EXECUTED, the kernel probe).
8. **A changed file counts at once.** The body is read for every run, so a rewrite, a lost bit and a lost right each take effect on the next run (EXECUTED for the first two, the kernel probe). A change between the two reads runs what the second read answers, and only if that still passes every check.

### The run

9. **`src/vfs/programs/modules.py` holds the one call of `run_wasm_async` in vfs**, inside `run_module`:

    ```python
    async def run_module(
        path: Path, words: tuple[str, ...], *, router: ProgramRouter, windows: Router | None, who: Authority,
        lines: RouterLines, left: LeftToolTasks, stdin: bytes | None, cwd: Path, env: Sequence[tuple[str, str]],
    ) -> ExecStreams: ...

    await shared_wasiverse().run_wasm_async(
        body, [str(path), *words], root=False, mounts=[caller_mount(files)], env=dict(env), cwd=str(cwd), stdin=stdin,
        max_wasm_bytes=limit, max_wasm_function_cost=MODULE_FUNCTION_COST, **limits,
    )
    ```

    The arguments are those of part 6's `run_program`, with a path for the word. The module's own name is its full path, as a script's `$0` is, and no word is parsed: `--help` is the module's. A directory that does not exist is handed all the same and ends nothing: the module sees it in `PWD` alone (EXECUTED, the answers probe), where a word answers 125. No `grants`, `on_host_call`, `allow_host_call`, `entrypoint`, `executor`, `determinism` or `output_keep` is handed. So a module reaches its caller's files and nothing else, and one that imports the host call is refused. Reason: one function for each kind of program keeps each one call testable, and what is not handed cannot be a way round the gate.
10. **`MODULE_FUNCTION_COST` is 50, a constant of `modules.py`.** Reason: the tools measured need 28 or less, and `jq` 42 (EXECUTED, the toolchain probe). At 50 the dearest module of 1 MiB that was found took 453 MiB, under the 512 MiB a run may hold anyway; at wasiverse's 1,000 one of 100 KB took 3.8 GiB. The estimate is wasiverse's own unit, so it is no budget by name; choice 2 gives the other side.
11. **A file that wasiverse refuses answers `vfs.wrong_kind`, 126, "cannot execute binary file: <reason>".** `module_refusal(error: Exception, path: Path) -> ResultError | None` answers it for a `RuntimeError` whose text begins with one of the first four texts of the table above, held in `MODULE_REFUSALS`, and for a `ValueError` that begins `function `. The two that begin `Wasmtime error: ` lose the text the table shows. The reason is cut to 512 bytes of UTF-8 and passed through `shown_text`, which makes control characters visible. `start` raises it as `RunRefused`. Any other exception is part 5's `failed`: 126, `vfs.internal`, with its text in the host's log alone. Reason: the file is the caller's and so is its fault, and a caller who is told "failed inside vfs" cannot mend it. None of the five names a folder of the host. The match is by text because 0.1.0 has no type of its own for this; vfs pins that release, and a test on real modules holds each text.
12. **A refused module answers with empty streams**, `ExecStreams((), run_of(refused("exec", error)))`, for the end `refused` as for each check before `within`. Reason: every other refusal of a stored file does, and a line then prints it once, as bash would: `./no-start.wasm: cannot execute binary file: …` (EXECUTED, the kernel probe).
13. **Every other end is answered by part 6's own code.** This build moves two pieces of `words.py` out of `run_program` into functions that both call: `input_refusal(face, words, env, stdin)`, its decision 10 with part 5's `stdin_refusal`, and `streams_of(ended, face, name, files, budget)`, its decisions 13 to 16. A module's `face` is its path and its `name` the path's text, so a spent budget reads "/work/m.wasm: the run stopped at its fuel budget of N". Reason: one rule for what a program's end means. No answer of a word changes.
14. **The kernel starts it where a script's machine would start.** With a `stored_module_bytes` above 0, `read_stored_script` answers `StoredModule`, a marker class of `scripts.py`, for a module that passed its bit and size, and `run_stored_script_streams` hands it on. `_exec_script_streams` then calls `run_module` inside its `with exec_depth():`, so a module holds one level of the depth, as a script does. It hands the guard and `windows` as part 6 does, and the pairs of `start_environment`. `scripts.py` takes the figure as an argument and imports nothing new, and `bash FILE` passes none. Reason: every check of today stands in one place, before both. No machine of the shell starts, and a run place is taken in its stead.
15. **A module needs no program downloaded and no entry of `/bin`.** It runs with an empty store (EXECUTED). `vfs.programs.modules` has a rung of its own in `LAYERS`, above `vfs.programs.words` and below `vfs.base`.

### The compile and the cache

16. **The cache is wasiverse's, and vfs keeps none.** So a module is compiled once in a process while it stays among the 128 MiB last used, and again in every other process. Nothing is written to disk. Reason: a compiled module on disk is machine code that the process would trust, and a second cache in memory would hold the same thing twice. What a caller may run is judged anew on every run, by the reads of decisions 6 and 7, so a cached module grants nothing.
17. **A compile that outlives its deadline is left to finish, and its place stays taken until it does.** The caller is answered 124 at the deadline by part 5's decision 20, since no verb was charged; no program then starts, and a later run finds the module compiled (EXECUTED, the answers probe). Reason: nothing can end a compile, and giving the place back would let one caller start more of them than `program_runs`.
18. **First runs of one module at once each compile it.** At most `program_runs` do so. Reason: a lock of vfs's own around the first run would need the hash of the body and would make one caller wait on another's. It is an ask of wasiverse.

### What needs nothing new

19. **A line, a pipe, a session and a policy treat a module as they treat a script.** A typed path is looked up by its bit, its input is gathered whole, and a shell script can start one (EXECUTED, the kernel probe). Policies are asked once with the `ExecStep` of the path and its words, then with the two `ReadStep`s of its text and one for each file it opens, all beneath one `exec` row. A `#!` line that names a module answers "bad interpreter" by part 10's decision 1.

## Cost

The plan's *assumption* is 1,500 runs a day of every kind of program, 0.2 a second at peak. The table takes every one to be a module, the worst case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A stored script's first read | per script run | one more column of a row already read | no statement |
| A module's reads | per run | two ranged reads of one row, the second with its body | `stored_module_bytes`: at 4 MiB, 6 GB a day |
| The body held | per place | the bytes, and wasiverse's copy while it starts | 2 × `stored_module_bytes` × `program_runs`: 32 MiB at 4 MiB and 4 places |
| The copy and the hash on the loop's lock | per run | about 7 ms a MiB (EXECUTED, the loop probe) | at 4 MiB, a stall of about 30 ms 0.2 times a second, under 1% of the loop |
| A compile | once a module and process, and again after it left the cache | 0.1 to 2 s for the tools measured | the size and the function cost bound the shapes found, and no compile in general |
| What stays compiled | per process | the 128 MiB last used, counted in module bytes; the compiled code is larger | wasiverse's |

No lock and no transaction is held across a compile or a run, and a verb called directly never waits on one. While four compiles run they use every core, so other work is slower. No other program starts then, because each holds a place.

## Security

- **What the application grants by setting the budget is a compile, to every caller who may write one file and mark it, or run one that is marked.** A policy on `ExecStep` narrows it to some callers or some folders, since it is asked before the file is read.
- **What a hostile module can still do**: hold a place, a worker of wasiverse's and every core for its compile, past the caller's own deadline, and take memory of the host's that no budget counts. At 1 MiB the most found was 453 MiB and 15 s of processor time a compile; at 4 MiB, 1.8 GiB. A shape nobody has found may take more, and could end the process. An application with callers it does not trust leaves the budget at 0, or runs vfs in a process with a memory limit of the operating system's. The production page says so.
- **Once compiled it is held as any program is**, by part 5's budgets, and it reaches its caller's files, words, input and variables and nothing else.
- **It runs with the rights of whoever starts it**, as a script does. A module cannot be read as text first, so part 9's warning about shared folders holds with more force.
- **The reads are the caller's.** Through a session they are the guard's, and a module at a path the caller may only list is `vfs.permission_denied`.
- **A fast first run tells that these exact bytes were compiled in this process**, by someone. It names no path and no caller, and the asker already holds the bytes. Choice 3 gives the other side.

## Tests

Each is written and seen failing before its code, and counts or states, never times. No test needs a program or the `programs` marker. The modules are written byte by byte by `tests/support/wasm_modules.py`, new, so no compiler and no binary file is in the tree.

- `tests/shell/test_module_reading.py`, new, on a recording router:
  - `test_one_read_tells_a_module_from_a_script`: one `read`, `StoredModule`, for a module over `source_bytes` too.
  - `test_with_no_bound_given_a_module_answers_as_it_did`: 0, the reads of today and both answers of today.
  - `test_the_bit_comes_before_the_size`, and `test_a_module_over_its_budget_names_that_budget`: the kind, the words and the data, for one with no stored size too.
  - `test_the_body_is_checked_again`: the bit gone, the file longer, text by now, no body, a right lost, no magic, a component; each its kind, and one `read`.
  - `test_a_text_file_declared_a_module_runs_as_a_script`.
- `tests/programs/test_modules.py`, new, through `exec` and `cli`, over a double of `shared_wasiverse()`:
  - `test_the_call_is_handed_the_body_the_path_the_words_and_the_callers_files_alone`: exactly the keywords of decision 9 and part 5's, with one mount at `/`; `a b`, `*` and `--help` unchanged.
  - `test_a_file_system_that_allows_no_modules_never_calls_wasiverse`, by default and at 0.
  - `test_each_refusal_runs_nothing_and_writes_nothing`: one case for each row of decision 6, with its kind and status, zero calls but for the last row, and every place free after it.
  - `test_the_body_is_read_after_a_place_is_had`: with every place held, one `read` is made and not two.
  - `test_a_refused_file_answers_its_reason_cut_and_shown`: each of the five texts of decision 11; an import name of 3,000 bytes and one with an escape character; another `RuntimeError` and another `ValueError` are `vfs.internal` with one log line.
  - `test_each_other_end_answers_as_a_words_does`: a double's `Completed` for each of part 5's ends, compared with `run_program`'s answer but for the name.
  - `test_a_module_and_a_script_hold_one_level_of_the_depth`.
  - `test_policies_are_asked_of_the_path_then_of_the_reads`, and `test_the_call_is_one_exec_row_with_its_reads_beneath_it`.
  - `test_through_a_session_the_reads_and_the_file_calls_are_the_guards`.
  - `test_a_module_in_a_forked_worker_answers_126`.
- `tests/programs/test_modules_leak.py`, new, the leak test: with a policy, a posture and a missing grant in turn, a caller learns of a module what `stat` tells, a module started by one caller cannot open a file only its writer may read, and a cached module is refused to a caller who lost `read`.
- `tests/programs/test_module_runs.py`, new, on real wasiverse and an empty store:
  - `test_a_module_prints_its_words_variables_file_and_input`, by `exec`, by a line, on `PATH`, in a pipe and from a shell script; a relative name opened from `/`.
  - `test_each_file_wasiverse_refuses_answers_126_with_its_reason`: one module for each text of decision 11, which holds the five to the pinned release.
  - `test_hostile_modules_end_by_the_budgets`, under a lowered `fuel` and `program_memory_bytes`: a loop in `_start` and one in the start section, 137; a declared memory over the budget, 137; a recursion, `unreachable` and a table too large, 134.
  - `test_the_same_bytes_are_compiled_once_and_changed_bytes_again`, by `stats()["compiled"]`, each module made unlike any other by a custom section of random bytes.
- `tests/shell/test_budgets.py`: `test_only_a_host_sets_the_size_of_a_stored_module`: 0 is taken, a negative count is refused, a `cli` call that names it is `vfs.invalid`, and `to_limits` leaves it out.
- `tests/base/test_exec_scripts.py:390-415` stands unchanged, since its file systems set no such budget. Part 6's own tests hold the two functions moved.

## Scope

In: `src/vfs/programs/modules.py`, new; `src/vfs/programs/words.py` (the two functions moved out of `run_program`); `src/vfs/shell/scripts.py` (`mime_type`, `StoredModule`, `read_module_body`, the budget's name in `_too_long`); `src/vfs/shell/host.py` (the figure handed to the reader, the answer type); `src/vfs/shell/budgets.py`; `src/vfs/base.py` (`_exec_script_streams`, the docstring of `exec`); `tests/lint/test_code_shape.py`; the tests named; the docs below. It is one pull request, the last of the plan's 0.1.0 row.

Out: a component; a module as an interpreter or an entry of `/bin`; the door of [part 13](part-13-a-program-calls-a-verb-directly-through-the-door.md) for a stored module; a compile in a process of its own; a manual for a module.

## What the docs must say

- `documentation/how-to/take-vfs-to-production.md`, "Let callers run their own modules": that it is off; what turning it on trusts callers with, in the words of Security; the two measured rows of the cost table; 1 MiB for stripped Rust and C, 4 MiB for Go and unstripped Rust; a policy that opens one folder; and a memory limit on the process.
- `documentation/reference/programs.md` gains "A stored WebAssembly module": what a module must be (version 1, WASI preview 1, an export `_start`); one example built with `rustc --target wasm32-wasip1 -C strip=symbols`; that a program built with Rust or C gets relative names from `/` and should open full paths or enter `$PWD`, while Go's enters it; what each refusal means; and that the first run compiles.
- `documentation/reference/shell.md`: `stored_module_bytes` in the table of budgets, as set by its host only, and in "Running a Stored Script" the sentence on WebAssembly modules, which now links to that section.
- `documentation/reference/glossary.json`: "stored module". The docstring of `exec`, and the module docstring of `scripts.py`.

## Earlier decisions this reverses

- **Spec 5's part 8**, where a file system allows modules: its decision 12, by which a WebAssembly body is refused; its decision 11, the bound of `source_bytes`, for a module; and the columns of its decision 8.
- **Part 5's decision 26**, that no exception's text reaches the caller, for the five texts of decision 11.
- **The text of 2026-12-16**: `module_bytes` with 1 MiB by default; the section added to each body and the salt; and four older texts of wasiverse's.

## Not checked

- **No module ran through parts 3 to 6**, which are not built. The kernel probe used the prototype provider of part 6's probe, one place and no session.
- **The most a compile can take.** The cost probe tried five shapes, chosen by a search over loops, values and locals. A search finds a floor and not a ceiling.
- **What the compiled cache holds in memory** at its 128 MiB, and any module over 16 MiB.
- **The timings bind nothing.** They are of one shared machine of four cores.
- **A processor other than x86-64**, and a module built with `wasi-sdk`; the C module used no library.
- **What a real forked worker answers for a module.**

**Asks of wasiverse, none blocking**: one compile where several first runs of the same bytes meet; an exception type for a file it refuses; a compile that a deadline can end, or that runs on a set number of threads.

## Choices to confirm

1. **Whether a file system runs stored modules by default.** The side taken: no, until the host sets `stored_module_bytes` (decision 1). The other side is 1 MiB by default, which runs small modules at once and lets any caller who can write a file spend about half a GiB and 15 s of every core, or more by a shape not yet found. It is one constant, and off to on breaks nobody.
2. **Whether the host sets the function cost.** The side taken: no, a constant, 50 (decision 10). The other side is a second budget, for a host that wants `sqlite3`'s 67 or `rg`'s 162 of its own build. It can be added later.
3. **Whether the first run's speed is hidden from other callers.** The side taken: no (Security). The other side keys each compile by its path, at one compile for each copy of a module and a walk of the format's sections in vfs.

## One line

Where the application sets `stored_module_bytes`, `exec` of a stored WebAssembly module reads it as the caller, compiles it within a bound of size and shape, and runs it as every program runs; elsewhere it answers as today.
