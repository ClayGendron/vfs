# `exec` of a stored WebAssembly module with the bit runs it once, as its caller, within the line's budgets and a size budget of its own

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-17, reviewed twice ([the review](reviews/part-12-spec-review.md), "Not yet" both times) and amended on 2026-12-17 to answer both, the second review's fix text written in; nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `ce6d8323`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It was read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again and the text has not been reviewed since. It is part 12 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It amends [spec 5's part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md) and reads [the generic WebAssembly host](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md) as evidence of intent. READ marks a line read in the named file. EXECUTED names a probe under [probes/part-12/](probes/part-12/), beside its output: [the vfs probe](probes/part-12/part_12_what_vfs_answers_today_for_a_stored_module.py), and, against the built wheel on four cores and 16 GB, [the module probe](probes/part-12/part_12_what_run_wasm_answers_for_each_kind_of_module.py), [the compile probe](probes/part-12/part_12_what_compiling_a_module_costs.py), [the cache probe](probes/part-12/part_12_what_the_compiled_cache_holds_and_what_a_run_holds_the_lock_for.py) and [the peak probe](probes/part-12/part_12_what_one_large_compile_costs.py), whose modules `wasmtime.wat2wasm` assembles, and the review's [cores probe](probes/part-12/review_how_many_cores_one_compile_takes_and_what_a_1_mib_run_holds_the_lock_for.py) and [prefix probe](probes/part-12/review_what_run_wasm_answers_where_the_parts_prefixes_miss.py). Every run went through `run_wasm`, which shares `run_wasm_async`'s compile, cache and checks (225 decisions 1, 8). At `75c8eeb` both entries check their arguments in one function and start the module at the same front door's `start_wasm` (READ, `python/wasiverse/_wasm_run.py:72-181`; `crates/wasiverse/src/front_door.rs:468-502`); the Python driver the probes ran through was deleted by `7d40fea`, and no probe was run through the front door. Clock and memory readings bind no test.

## The outcome wanted

A caller stores a WebAssembly program it built, marks it executable, and runs it by its path, as on Linux.

```
$ chmod +x /work/resize.wasm
$ cd /work; ./resize.wasm /work/in.png /work/out.png; echo $?
0
$ echo hello | ./upper.wasm
HELLO
$ ./reactor.wasm
bash: line 1: ./reactor.wasm: cannot execute binary file: missing required guest export `_start`
```

The same from Python: `await fs.exec("/work/resize.wasm", ["/work/in.png", "/work/out.png"], cwd="/work", authority=alice)`.

The module runs once, as the caller, every file it opens a verb judged as the caller, bound by the line's budgets and its own `module_bytes`; one wasiverse will not run answers 126 with wasiverse's reason.

## Builds on

- **Spec 5's part 8**, built: the arm `_exec_script_streams` (`src/vfs/base.py:3845-3886`) and `read_stored_script` with its checks (`src/vfs/shell/scripts.py:55-188`), decisions 1, 8 to 12 and 27.
- **[Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)**, reviewed twice, its last findings written into its text: `WordScript` and the arm leaving its depth (decisions 5, 7, 10); this part adds a second answer of that shape.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, decisions 7 to 22, and **[part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, decisions 2 to 23, whose Scope "Out" names this part's duties; **[parts 3 and 4](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**: `CallerFiles` and the routers.
- **wasiverse at `b79f2eb`**: `run_wasm` (`python/wasiverse/_wasm_run.py:129-155`), the import check (`crates/wasiverse-core/src/imports.rs:19-97`), the compiled cache (`cache.rs:589-660`), the limits (`config.rs:13-31`, `lib.rs:477-534`). At `75c8eeb`: `run_wasm` and `run_wasm_async` (`python/wasiverse/_wasm_run.py:184-211`, `:214-243`), the import check (`crates/wasiverse-core/src/imports.rs:19-99`), the compiled cache (`cache.rs:640-731`), the limits (`config.rs:13-39`, `lib.rs:465-519`). Every run goes through the Rust front door (`crates/wasiverse/src/front_door.rs`), and pooling is off unless a `Wasiverse(pooling=True)` asks for it (`front_door.rs:218-222`; `docs/wasiverse/production.md:233`).
- **wasiverse's specification 225, "A stored module runs async"**, reviewed twice, and built: on `claude/gracious-thompson-oz1qg2` (`48fcff1`, `994524e`), and on `wasiverse-build` by `a6ea535` (#151, 2026-12-17), though its status line still says "not yet merged". At `75c8eeb` the signature is `run_wasm_async(wasm, args=(), *, entrypoint='command', root, grants, mounts, env, cwd, stdin, host, allow_host_door, fuel, deadline_s, memory_bytes, output_bytes, executor, max_file_calls, max_host_request_bytes, max_open_files, on_output, output_keep, determinism)` (READ, `tests_wasiverse/public_api.txt:87`). Relied on, each checked against the build at `75c8eeb`: decision 1, `run_wasm_async` takes `run_wasm`'s arguments with `executor` for `cancel` and returns `Completed`, as built, the words now `args` where the decision says `argv`; 3, providers may be async, as built (`_wasm_run.py:89-90` refuses an async provider on the sync entry alone); 4, the compile runs on the executor, a bytes module copied on the calling thread, as built (`_run.py:247-262`, `_validate.py:337-349`), with two differences: the work on the executor is the front door's `start_wasm`, which reads, checks the imports, compiles and also starts the run unstepped, and the hash no longer holds the interpreter's lock (ask 2); 5, a cancel during the compile waits for it, starts no machine, calls no provider and raises `CancelledError`, built as "waits for it, then closes the run unstepped" (`_run.py:252-259`, `_wasm_run.py:177-179`), so no provider is called; 8, compiled modules are cached by bytes and engine class, where the engine is now chosen by `determinism` alone, within one front door per store, cache folder, cache switch and pooling, and no longer by a class of `memory_bytes` (READ, `crates/wasiverse/src/front_door.rs:263-279`; `python/wasiverse/_process.py:94-125`). `cwd` is on `run_wasm_async` (222, built by the same merge). Not one of these differences changes a decision of this part but decision 14 (choice 7). If its build changes shape, a renamed keyword changes decision 9's call alone and a typed exception replaces decision 17's prefixes; without it in the release 0.1.0 pins, this part moves to 0.2 (decision 24). No release on the package index holds it on 2026-12-18.
- **The order**: last of spec 6, after parts 3 to 6 and 10 (decision 24). Nothing waits on it.

## What this part asks of wasiverse

1. **Specification 225 built and released, with `cwd` on `run_wasm_async`.** Evidence: the plan's row for 225; the wheel has no `run_wasm_async` (EXECUTED by wasiverse's record, section 4). Half met at `75c8eeb`: `run_wasm_async` with `cwd` is built on `wasiverse-build` (`a6ea535`; READ, `_wasm_run.py:214-243`), and no release holds it (no `wasiverse` on the package index, 2026-12-18). While unmet, this part is not built (decision 24).
2. **Hash a module without holding the interpreter's lock.** It is hashed before `allow_threads` (READ, `crates/wasiverse-py/src/engine.rs:125`) on every run; a ticking thread was held 30 ms by a cached run of `jq` (3.0 MB) and 807 ms by Python's module (111 MB) (EXECUTED, the cache probe), the file system's loop among those that wait. While unmet, `module_bytes` bounds the stall to about 7 ms (decision 4). Met at `75c8eeb` by reading: `engine.rs` was deleted with the old driver (`7d40fea`), and the one SHA-256 of a module is taken inside `allow_threads` (READ, `crates/wasiverse-py/src/front.rs:253-269`, `crates/wasiverse-core/src/cache.rs:668`). The module is still copied into a Rust vector while the lock is held (the `Vec<u8>` argument at `front.rs:256`), a copy whose time was not measured. Not run again.
3. **Weigh the cache of compiled modules by what it holds, or let an embedder set its bound.** It is bounded at 128 MiB of module bytes (`cache.rs:23`, weighed at `:636`; at `75c8eeb`, `cache.rs:22-23`, weighed at `:687`, one cache made with each engine at `lib.rs:108`), with no Python setting, still so at `75c8eeb`; a module of many small functions held about 44 times its weight (EXECUTED, the peak probe, 4.19 MiB leaving 186 MiB after a trim). While unmet, the Cost section states the bound.
4. **Compile a stored module on one thread, or let an embedder say so** (`Config::parallel_compilation(false)` on the engine that compiles arbitrary modules), so a place is one core's work. Evidence: wasmtime is built with `parallel-compilation` (READ, `Cargo.toml:26`; at `75c8eeb`, wasmtime `51.0.2` at `Cargo.toml:30`, still with `parallel-compilation`, and `crates/wasiverse-core/Cargo.toml:18`; `build_wasmtime_config`, `lib.rs:465-519`, does not turn it off); still unmet at `75c8eeb`, and 225's scope leaves out a bound on how long a compile may take; one compile took 3.3 of 4 cores (EXECUTED, the cores probe). While unmet, `module_bytes` bounds a compile to about 8.4 CPU seconds, and the Cost states what `RUN_PLACES` compiles at once take.

## Terms

The plan's terms hold, and those of parts 2 to 10. This part adds three.

- **The magic**: the eight bytes `\0asm\x01\x00\x00\x00` that begin a WebAssembly core module of version 1 (`src/vfs/models/media.py:105`).
- **A module route**: a first read whose row has source `bytes` and `mime_type` `application/wasm`.
- **A refused module**: one wasiverse will not instantiate: it does not compile, imports a name outside WASI preview 1 or with the wrong type, or exports no `_start`.

## What the code does today

### vfs

EXECUTED, the vfs probe, `alice` holding `read_write` at `/work` under a posture of `none`:

- **A module with the bit answers `vfs.wrong_kind`, 126, "cannot execute binary file: Exec format error"**, after two reads, `content`, `executable`, `size_bytes`, `source` and then `data`; over 1 MiB, 137, "source budget of 1048576 exceeded", after one; without the bit, 126 at any size.
- **The write sniffed the type**: a module's row holds `mime_type` `application/wasm`; a component header holds `application/octet-stream`; a bytes body `echo shell-ran` declared `application/wasm` keeps that type and runs as shell, 0; text with a NUL is refused at the write (`src/vfs/models/entry.py:175`).
- **`exec_takes_input` answers true for a stored path** (`src/vfs/base.py:3583`).

READ: `mime_type` is an entries column served with the row (`src/vfs/storage/backends/database/reads.py:114-117`), sniffed at write, the magic winning (`entry.py:281`, `media.py:110-131`).

### wasiverse

EXECUTED, the module probe, `run_wasm` with a recording path provider at `/`:

- **A command runs**: `argv` and `env` arrive exactly; the one preopen is `/`; `work/a.txt` was one provider `read` of `/work/a.txt`; input arrived whole; `proc_exit(7)` gave 7; `PWD=/work` changed nothing a module that ignores it opens.
- **Refused before any provider call, each a `RuntimeError`**: "missing required guest export `_start`"; "disallowed guest import `…`" (`env.foo`, an unknown WASI name, the door, a memory); "Wasmtime error: failed to compile arbitrary wasm: …" (garbage, a component, a shared memory, two memories, a table over 100,000, a memory over 1 GiB); and, by the prefix probe, "Wasmtime error: instantiate_pre failed: …" (an `fd_write` of the wrong type). An `env` key beginning `_PYTHON_` is `ValueError`.
- **Ended by the limits**: "out of fuel" or "deadline", "stack overflow", "memory limit exceeded"; growth past `memory_bytes` is refused to the module. The same bytes again compile nothing (`stats()["compiled"]`); a refused module is compiled and cached first.
- **At `75c8eeb`, by reading alone, against the three lists above.** The four refusal texts are unchanged (`crates/wasiverse-core/src/error.rs:64-71`, `cache.rs:683`, `lib.rs:218`), each still reaching Python as a `RuntimeError` (`crates/wasiverse-py/src/convert.rs:21-48`); `_PYTHON_` is still `ValueError` (`python/wasiverse/_validate.py:233-234`); the words of each end are those of `docs/wasiverse/sandbox.md:215-232`; a refused module is still compiled and cached before its imports are checked (`lib.rs:208-219`, `:256-267`). One fact under the probe changed: it ran with the pooling allocator, which was then every run's, and pooling is now off unless asked (`crates/wasiverse/src/front_door.rs:218-222`). A memory over 1 GiB, a table over 100,000 elements and two memories were refused at the compile by the pooling allocator's limits; with the on-demand allocator those limits are the run's limiter at instantiation (`crates/wasiverse-core/src/limiter.rs:59-120`), and an instantiation that fails returns an ended run, not a `RuntimeError` (`crates/wasiverse-core/src/step.rs:799-826`). So such a module may now end as a run, likely `trapped` "memory limit exceeded" or other text, where the probe saw a compile refusal; which holds is not known until it is run (choice 9). "pooling allocator exhausted" is now `PoolExhausted`, "every pooled instance is in use: wait for a run to end, or run without pooling", raised only with pooling on (`error.rs:58-59`, `convert.rs:44-46`).

EXECUTED, the compile and peak probes:

| Module | Bytes | First run | Again | Peak memory added |
|---|---|---|---|---|
| `utils` | 193,428 | 0.10 s | 0.00 s | |
| `jq` | 3,041,978 | 1.10 s | 0.03 s | |
| 400,000 small functions | 4,391,796 | 9.69 s | | 1,854 MiB |
| one function of 400,000 statements | 2,800,065 | 12.49 s | 0.02 s | |
| one function of 8 MiB | 8,400,065 | refused by the parser at 7,654,321 bytes of body | | |

Real code compiled at about 0.37 s of wall time a MiB, one long function at 4.7 s on one thread; the many-function shape peaked near 440 MiB a MiB. The cores probe: one compile of 55,000 small functions, 0.57 MiB, took 1.45 s of wall time and 4.76 CPU seconds, 3.3 of 4 cores, about 8.4 CPU seconds a MiB; four distinct ones at once took 5.07 to 5.23 s each and 19.63 CPU seconds, about 9 s a MiB each. The prefix probe: a module appending a custom section compiles anew and runs unchanged.

## The problem

A stored module answers 126, though wasiverse can run it. It is code a caller compiled, so it must reach nothing a wasiverse word cannot. It is also the one program whose size and shape a caller chooses: its compile runs before the line's budgets start and may take most of the machine's cores for seconds and hundreds of megabytes for each megabyte, its compiled code is kept for any caller presenting the same bytes, and its hash holds the interpreter's lock on every run, stalling every caller's read.

## Decisions

### How a stored file is known to be a module

1. **A stored module is a body of source `bytes` whose first eight bytes are the magic, and the kernel finds it by the stored type before it reads the body.** `SCRIPT_TEXT_COLUMNS` gains `mime_type`, so the first read of every stored file returns it at no further statement. A body with no stored type, which only a storage outside vfs leaves, is a module where the existing second read finds the magic first; it is fetched up to `source_bytes` plus one by that read, before any place, as a bytes script is today, and again by decision 6's read; only a storage that serves no `mime_type` pays it. Reason: the kind must be known before the size, and the first read carries no body (EXECUTED); every write sniffs the type, the magic winning (READ, `media.py:110-131`); a text body cannot hold the magic's NUL (EXECUTED).
2. **The body itself is the proof: before any run the kernel checks its first eight bytes are the magic.** A module route whose body does not begin with the magic answers `vfs.wrong_kind`, 126, "cannot execute binary file: Exec format error". Reason: a declared type is kept where the magic is absent (EXECUTED); such a body ran as text today.
3. **`\0asm` with any version but 1 is not a module and answers as today**, 126, "cannot execute binary file: Exec format error". Reason: a component is sniffed `application/octet-stream` and wasiverse runs core modules only (EXECUTED); the plan leaves components out.

### The size budget

4. **A module's size is bounded by `module_bytes`, a host budget of `ShellBudgets`, 1,048,576 bytes by default, which a host raises through `shell_budgets` and no `cli` call lowers.** `ShellBudgets` and `HOST_BUDGETS` gain it, `DEFAULT_MODULE_BYTES: Final = 1 << 20` in `src/vfs/shell/budgets.py`; `LOWERABLE` and `to_limits` leave it out, as `lines`. A module whose `size_bytes` is greater, or whose body has no `size_bytes` and is longer, answers `vfs.budget_exhausted`, 137, "module budget of N exceeded", data `{"budget": "module_bytes", "limit": N}`, and nothing is compiled. Reason: a compile's cost grows with the module, and nothing of wasiverse's bounds it (its record, section 7: the compile precedes `deadline_s`). At 1 MiB the worst measured compile peaks near 440 MiB, inside part 5's 600 MiB a place; takes about 8.4 CPU seconds over most of the machine's cores, about 9 s of wall time when every place compiles at once, inside the line's 30 s (EXECUTED, the cores probe); and a run's hash holds the lock about 7 ms (EXECUTED). A running line publishes only the machine's limits (`budgets.py:43`, `:101-103`; `src/vfs/shell/host.py:229-235`). Choice 1. At `75c8eeb` the third of these reasons no longer holds as written: the hash is taken off the interpreter's lock (ask 2), and the lock is held only for the module's copy into Rust, not measured; the first two hold, since nothing of wasiverse bounds a compile and it still uses every core (ask 4). The decision stands (choice 8).

### The order of the checks

5. **The kernel refuses, in this order, each answer writing nothing and running nothing:**

    | # | Check | Answer | Precedent |
    |---|---|---|---|
    | 1 | the caller is the system actor | `vfs.invalid`, 2 | spec 5 part 8 decision 4 |
    | 2 | a consultation names another authority | `vfs.invalid`, 2 | `base.py:3863` |
    | 3 | `arguments=` | `vfs.invalid`, 2 | decision 5 there |
    | 4 | the depth of `exec` at `hop_budget` | `vfs.budget_exhausted`, 137 | decision 7 there |
    | 5 | a policy denies the `ExecStep` | the policy's | decision 6 there |
    | 6 | the first read fails | its kind: 127 or 126 | decision 9 there |
    | 7 | no bit | `vfs.permission_denied`, 126 | decision 10 there |
    | 8 | a module route over `module_bytes` | `vfs.budget_exhausted`, 137 | decision 4 |
    | 9 | a word or an `env` key or value not encodable as UTF-8, or a key beginning `_PYTHON_` | `vfs.invalid`, 2, part 6 decision 9's words | wasiverse raises `ValueError` (EXECUTED) |
    | 10 | `stdin_refusal` answers | `vfs.budget_exhausted`, 137 | part 5 decision 12 |
    | 11 | no place by the deadline | `ENDS[End.no_place]`, 124 | part 5 decision 14 |
    | 12 | the body's read fails, the body became text, or it is longer than `module_bytes` | its kind; `vfs.conflict`, as built; 137 | decision 6 |
    | 13 | the body does not begin with the magic | `vfs.wrong_kind`, 126 | decision 2 |
    | 14 | wasiverse refuses the module | `vfs.wrong_kind`, 126, with its reason | decision 17 |

    A row that is not a module route meets spec 5 part 8's checks after row 7 as built. Reason: the plan's seam; the place comes before the body, so a waiting caller holds no body (decision 6).

6. **The body is read after the place, by one `read` as the caller, under the run's deadline.** `read_module_body(router: Router, path: Path, *, module_bytes: int, authority: Authority) -> bytes | list[ResultError]`, in `scripts.py`, asks `SCRIPT_BYTES_COLUMNS` with the range `(0, min(module_bytes + 1, MAX_READ_RANGE))` through `_fetch_script_row`, applies `_check_bytes_row`'s bit, source and length checks with `module_bytes` for `source_bytes`, then decision 2. It is awaited on the file system's loop inside `asyncio.timeout_at` of the run's deadline; a timeout answers `ENDS[End.deadline]`, 124. Between the granted `acquire` and the submit, every path that does not submit, a refusal of rows 12 and 13, a timeout or any exception, gives the run loop back and releases the place once, by one `try`/`finally` around the read whose flag the submit sets; after the submit, part 5 decision 15's `_Claim` does. Reason: inside a place at most `RUN_PLACES` bodies are held; the read is the kernel's (spec 5 part 8 decision 8) and draws no charge.
7. **`read_stored_script` gains `module_bytes: int | None = None` and answers `StoredModule` for a module.** `StoredModule` is a frozen, slotted dataclass of `scripts.py`: `size_bytes: int | None`. `module_bytes=None`, as `bash FILE` passes, answers as today. With a number, `_check_bit_and_size(row, *, path, source_bytes, module_bytes, require_executable)` checks the bit, then a module route's size against `module_bytes`, answering `StoredModule` with no second read; else `source_bytes` as built. `_check_bytes_row` answers `StoredModule` for an untyped body beginning with the magic, before its NUL check. `_MODULE_DETAIL` holds decision 4's words; `MODULE_MAGIC: Final = b"\x00asm\x01\x00\x00\x00"`. Reason: part 10's `WordScript` set the pattern.

### How the module runs

8. **The arm runs a module by `run_module`, in `src/vfs/programs/modules.py`, through one method of the kernel.** `run_stored_script_streams` gains `module_bytes`, read from `lines.budgets.module_bytes`, and answers `ExecStreams | WordScript | StoredModule`. For a `StoredModule` the arm leaves its `with exec_depth():`, as part 10 decision 10 does for a word script, and calls `_run_module_streams(full, words, *, stdin, cwd, env, call, who, guard)`, binding `run_module` to the kernel's router (`self` or `guard`) for the body's read and part 6 decision 7's for the run. `run_module` makes rows 9 to 14 of decision 5 inside one `with exec_depth():`. Reason: one module holds the one call, as `words.py` holds `run_async`'s; a binary is one `execve`, one level.
9. **`modules.py` holds the one call of `wasiverse.run_wasm_async` in vfs**, made in the run's coroutine on its run loop:

    ```python
    await wasiverse.run_wasm_async(
        body + path_section(path, salt), [str(path), *words], root=False,
        mounts=[hop_mount], env=environment, stdin=stdin, cwd=str(cwd),
        executor=None, **budget.keywords(meter),
    )
    ```

    `hop_mount` is part 6 decision 11's: `caller_mount(files)` with its provider replaced by `LoopHop(files, fs_loop)`, writable, at `/`. The steps around it are part 6 decision 10's in its order, with decision 6's read between the acquire and the submit. Reason: part 5's Scope "Out"; `run_wasm` takes every key of `RunBudget.keywords` without tools (READ, `_wasm_run.py:129-152`), and so does `run_wasm_async` at `75c8eeb`, whose second positional argument is `args`, the whole list the module sees, its own name first (READ, `_wasm_run.py:214-238`; `crates/wasiverse/src/front_door.rs:455-468`). The call above is unchanged by that.
10. **The run is closed: no host directory, no host function, no door, nothing of the host's environment.** The call passes no `grants=`, `host=`, `allow_host_door=`, `entrypoint=`, `determinism=`, `output_keep=` or `max_host_request_bytes=`; `MODULE_CLOSED_KEYWORDS` is those seven and `root`. The default `entrypoint`, `"command"`, runs `_start`; the default `allow_host_door`, false, refuses a module importing the door (decision 17). Reason: anything beyond the caller's files is a way round the gate; the door is part 13's. At `75c8eeb` the seven keywords are still those names on `run_wasm_async` (READ, `public_api.txt:87`); wasiverse's record of 2026-12-18 leaves `allow_host_door` for its owner to rename, `allow_host_import` proposed (`context/decisions.md:934`), which would rename one entry of `MODULE_CLOSED_KEYWORDS` and nothing else.
11. **The words are the module's full path, then the call's words, unchanged.** `argv[0]` is `str(path)`, the resolved path, whatever a line typed. Reason: spec 5 part 8 decision 15, part 10 decision 8; wasiverse hands `argv` exactly (EXECUTED).
12. **The environment and the directory are part 6's.** `run_environment(env, who)` (part 6 decision 15), and `cwd=` the call's `cwd`, never checked by vfs (part 6 decision 14). wasiverse gives a module `PWD` and nothing more (222 decision 12): one that enters `$PWD` at its start resolves relative names there, one that does not resolves them from `/`. Reason: one rule for every program; WASI preview 1 has no directory a host can set (222 decision 4).
13. **Standard input is the call's, whole.** A line gathers connected input up to 16 MiB as built, since `exec_takes_input` is true for a stored path (EXECUTED); a direct call's meets `stdin_refusal`. Reason: ruled 2026-12-16; spec 5 part 9 decision 16; part 5 decision 12.
14. **`executor=None`: the compile runs on the default executor of the run's own loop.** A run loop runs one run at a time, so its executor starts one thread; at most `RUN_PLACES` compiles run at once, a place being held through each (decision 21). Reason: the run loop is already off the file system's loop (part 2 decision 21); a pool of vfs's own bounds nothing more. At `75c8eeb` the premise is not what wasiverse does: with `executor=None` the start of the run, its compile included, goes to wasiverse's own pool for the process, not the run loop's default executor, and so does every step of the run (READ, `python/wasiverse/_run.py:247-262`, `_drive.py:207-214`). That pool is one thread for each processor, at most 8, made at first use and shared by every async run and session turn of the process (READ, `python/wasiverse/_process.py:83-92`; `docs/wasiverse/production.md:235`). The same held for `run_async` at `b79f2eb`, sized by `defaults().async_workers`. So at most `min(cpu_count, 8)` compiles and steps run at once in the process, whatever `RUN_PLACES` is, and a compile holds one of those threads that other runs' steps wait for. The decision is kept as written (choice 7).
15. **A module run takes one place of `PLACES` and no place of `lines`**, with the line's ceilings afresh and its sooner deadline inside a line (part 5 decision 4). Reason: no machine starts (part 10 decision 11).

### The answer

16. **A module that ran answers part 6's `Run`, named by its path.** The conversion is part 6 decisions 16, 19 and 20 with `word` the full path, so an end reads "/work/m.wasm: the run stopped at its fuel budget of N". This part's build factors it out of `run_word` into `streams_of(end: RunEnd, *, face: Path, name: str, files: CallerFiles, budget: RunBudget) -> ExecStreams` in `words.py`, called by both, changing nothing part 6 answers. A trap such as "stack overflow" is part 5's `trapped`, 134, `success` true (EXECUTED). Reason: one function keeps one answer.
17. **A refused module answers `vfs.wrong_kind`, 126, "cannot execute binary file: <reason>", and writes nothing to the streams.** `module_refusal(failure: BaseException | None, path: Path) -> ResultError | None`, in `modules.py`, reads `RunEnd.failure` before `answer_of`. A `RuntimeError` whose text begins with an entry of `MODULE_REFUSALS: Final = ("missing required guest export", "disallowed guest import", "Wasmtime error: failed to compile arbitrary wasm: ", "Wasmtime error: instantiate_pre failed: ")` is a refusal; its reason is the text less either of the last two prefixes, cut to 512 UTF-8 bytes, shown through `shown_text`. Any other failure goes to `answer_of` (part 5 decision 23). Reason: the fault is in the caller's module, which `vfs.internal` would misname; the four texts are the `Display` strings of `CoreError::MissingExport`, `CoreError::DisallowedImport` and the two `CoreError::Wasmtime` wraps of a module's compile and link (`error.rs:65-71`, `cache.rs:632`, `lib.rs:218`; at `75c8eeb`, `error.rs:64-71`, `cache.rs:683`, `lib.rs:218`, the texts unchanged and each raised as a `RuntimeError` by `crates/wasiverse-py/src/convert.rs:47`), the only failures of `prepare_arbitrary_wasm` a module's bytes cause (EXECUTED, the prefix probe: an `fd_write` of the wrong type raised the fourth); the text names offsets and names in the caller's own bytes and no host path. It amends part 5 decisions 18 and 23 at this call site alone; `limits.py` is unchanged; the release test pins the prefixes. At `75c8eeb` wasiverse still raises no typed exception for a refused module: its typed errors are `NotInstalled`, `UnknownProgram`, `NotSupported`, `PoolExhausted`, `SnapshotMismatch`, `SnapshotFailed` and `SessionEnded` (READ, `python/wasiverse/_process.py:230-251`). With pooling off, a module whose memory or tables pass the limits may now end at instantiation as an ended run rather than a refusal (What the code does today; choice 9).

### Who runs a module, and how it is judged

18. **The call is one `ExecStep` at the module's path and one `exec` row, with the kernel's two reads and each file call beneath it.** No second step: a module names no word, so a policy denies modules by their paths, as scripts. Reason: spec 5 part 8 decisions 6, 8, 21.
19. **Every named caller and a caller with none may run a module they may read; the system actor may not** (row 1). An anonymous caller's module sees `EACCES` where its verbs are refused (part 3 decision 20). Reason: part 6 decision 21; spec 5 part 8 decision 4.
20. **Through a session both of the kernel's reads are the guard's, and the module's file calls pass the guard by `SessionRouter`**; a reply over 32,768 characters is cut and saved by `_exec_call` (`base.py:3696-3700`). Reason: spec 5 part 8 decision 27; part 4 decision 23; part 6 decision 7.

### Compile and cache

21. **The compile is wasiverse's: once for each stored path, body and engine class in a process, inside the place, outside wasiverse's `deadline_s` and inside vfs's.** A later run of the same path and bytes pays the hash and the instantiation (EXECUTED: up to 0.03 s at 3 MB). A caller is answered at vfs's deadline during a compile, 124; the compile runs to its end, starts no machine (225 decision 5), and the `_Claim` gives the place back once `run_wasm_async` raises. vfs keeps no cache and reads the body at every run. Reason: a cache of vfs's would hold bodies to save a read that costs what it returns. At `75c8eeb` the engine class is the `determinism` of the call, inside one front door per store, cache folder, cache switch and pooling (READ, `crates/wasiverse/src/front_door.rs:263-279`; `python/wasiverse/_process.py:94-125`); `memory_bytes` no longer selects an engine. A cancel during the compile waits for it and then closes the run the front door started, unstepped, calling no provider (READ, `python/wasiverse/_run.py:252-259`).
22. **The compiled cache is keyed by the stored path as well as the bytes: `run_module` hands wasiverse the body followed by one custom section, id 0, named `vfs.path`, whose payload is the SHA-256 of the kernel's `salt` and the module's full path.** `path_section(path: Path, salt: bytes) -> bytes`, in `modules.py`, encodes it; `salt` is 16 random bytes the kernel makes once at construction, `_module_salt` of `base.py`, so two file systems in one process share no compile. `path_section` is appended only to a body whose sections end exactly at its last byte. `body_ends_whole(body: bytes) -> bool`, in `modules.py`, walks from byte 8: each section is one id byte and an unsigned LEB128 size of at most five bytes, and the walk is true only when the last section ends at `len(body)`. A body it refuses is handed to wasiverse unchanged, so wasiverse refuses it with its own words, as alone, and compiles and caches nothing (EXECUTED, [the section probe](probes/part-12/review_r2_whether_an_appended_path_section_changes_only_the_key.py): a section left open and a trailing byte are each refused before the cache; without the walk, a body whose last data section ran 43 bytes past its end compiled with the section appended and read it). The walk reads one byte and a size for each section, at most a few thousand for 1 MiB, with no copy. A module cannot read its own sections; its first eight bytes and every offset a refusal names are unchanged (EXECUTED, the prefix probe: an appended section compiled anew and ran the same). Reason: with the bytes alone as the key, a caller who stores a guess of a module anywhere it may write and times one `exec` learns whether any caller of the process ran exactly those bytes, confirming a known program in use, or a known template's secret of low entropy one guess a compile (EXECUTED, the cores probe: 1.45 s first, milliseconds after). Keyed by the path, the question can be asked only of a path the caller may read and run, whose bytes it already holds, and it tells only whether that file was run in the process since its compile; the kernel holds the path, so the key costs no verb call. At the reference deployment a 1 MiB module in a shared folder run by 1,000 callers compiles once a process, at most 8.4 CPU seconds, and weighs 1 MiB of the cache's 128 MiB; keyed by the caller it compiles 1,000 times, 8,400 CPU seconds, and its 1,000 MiB of weight overflows the bound, so past 128 callers in rotation every run compiles: 3.5 CPU hours a day at 1,500 runs. Every key leaves eviction. A caller that runs 128 MiB of distinct modules makes every other caller's next run compile again, at most 8.4 CPU seconds a MiB of each module evicted, one place each, bounded by `RUN_PLACES` as any compile is. A caller learns from its own runs whether its compiles were evicted, which tells it only that other modules were run, not which. Choice 6 gives the other sides.

### Cases earlier decisions already cover

23. **A `#!` line naming a module, a module named by a word script, a module in a pipeline and a module run through a session need nothing more.** `#!/work/tool.wasm` answers "bad interpreter", 126 (part 10 decisions 2, 4). A word script names only a served word (the plan's "Left out"). A pipeline starts the module by one `exec_streams`, its input whole (spec 5 part 9 decisions 1, 16). `session.exec` is decision 20.

### The build

24. **The pull request is the last of spec 6, built only on a wasiverse release holding `run_wasm_async` with `cwd`.** If 0.1.0 is cut before one, this part moves to 0.2 by the plan's choice 1, and spec 5 part 8's decisions 11 and 12 stand as built. Reason: nothing in spec 6 waits on it.

## Cost

The multiplier is the plan's 1,500 runs a day, 0.2 a second at peak, taking the *assumption* that every run is a module at `module_bytes`, the costliest case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The first read | per `exec` of a stored file | one column more, `mime_type` | no statement added |
| The body's read | per module run | one `read` of at most `module_bytes` plus one byte | 1.5 GB a day at most |
| Bodies held | per place | the body, its keyed copy (decision 22) and wasiverse's copy (225 decision 4; at `75c8eeb` the copy into a Rust vector, `crates/wasiverse-py/src/front.rs:256`) | 3 MiB a place; 48 MiB at 16 places |
| The hash | per module run | two SHA-256s of the body, one holding the interpreter's lock (`engine.rs:125`) and one not (`cache.rs:617`); about 7 ms a MiB held (EXECUTED); at `75c8eeb`, by reading, one SHA-256 off the lock (`cache.rs:668`, inside `allow_threads` at `front.rs:262-266`) and the copy into Rust under it, not measured | 7 ms a run; 0.2 × 7 ms is 0.14% of the loop at peak; at `75c8eeb`, the copy's time alone |
| A compile | per distinct path, body and engine class, per process | at most 8.4 CPU seconds and 440 MiB a MiB, over most of the cores (EXECUTED) | at the all-new-bodies worst, 1,500 × 8.4 CPU seconds is 3.5 CPU hours a day, 1.7 cores at peak; 440 MiB inside part 5's 600 MiB a place |
| Compiles at once | per process | a place is held through each; `RUN_PLACES` is `min(cores, 16)`; at `75c8eeb` each compile also holds one thread of wasiverse's pool of `min(cpu_count, 8)` (decision 14) | `RUN_PLACES` × 8.4 CPU seconds, the whole machine for about 9 s (EXECUTED at 4: 19.63 CPU seconds, 5.2 s each for 0.57 MiB) |
| The compiled cache | per engine class, per process; at `75c8eeb` per engine of each front door (decision 21) | 128 MiB of module bytes; 3 to 44 times that held, by shape (EXECUTED) | about 5.6 GiB for hostile shapes, outside every place |
| Memory of the process, worst | per process | part 5's 16 places × 600 MiB, plus the cache | about 15 GiB at 16 cores; about 7.9 GiB at 4 cores |

- **A read never waits on a run, except for the hash's 7 ms a MiB**, which `module_bytes` bounds and ask 2 removes. At `75c8eeb` ask 2 is met by reading, and what holds the lock is the module's copy into Rust, not measured.
- **No lock or transaction is held across a run.** Each kernel read commits on its own before the run; each file call is part 3's verb. Nothing is added to a write, an index pass or a rebuild.
- **No designed scale cap.** A host that raises `module_bytes` to `M` MiB accepts about 8.4 M CPU seconds and 440 M MiB for one compile, `RUN_PLACES` at once.

## Security

A stored module is code a caller compiled, in any language, run as the caller who runs it.

- **What it reaches, as whom**: the caller's files through one provider at `/`, each call a verb as the caller under every policy and a session's guard (parts 3, 4); its words, input and environment; WASI preview 1 alone, with no socket open.
- **What it cannot reach**: a host directory or function, the door, the host's environment, threads (a shared memory is refused, EXECUTED; wasmtime at `75c8eeb` is still built without its `threads` feature, `Cargo.toml:30`, not run again), processes, the network (decision 10).
- **What stops it**: `fuel`, vfs's deadline, `memory_bytes`, the 8 MiB stack (EXECUTED), `verb_calls`, `max_file_calls` and `output_bytes` (part 5 decisions 7 to 9).
- **A hostile module**: a compile bomb is bounded by `module_bytes` to about 8.4 CPU seconds and 440 MiB a MiB, holding one place until it ends, past the deadline if it must, and takes most of the machine's cores for its length (item 4 of the asks); a memory over 1 GiB, a table over 100,000 elements, two memories or a function body over 7,654,321 bytes are refused at the compile, 126 (EXECUTED, with the pooling allocator on). At `75c8eeb` pooling is off unless asked, and the first three were refused by the pooling allocator's limits; by reading they now reach instantiation and the run's limiter, and end as an ended run, likely "memory limit exceeded", not 126; not known until run (choice 9). One caller sending distinct modules at once holds every place; others are answered 124 at their deadlines (part 5 decision 16).
- **What callers share**: the compiled code of one stored path's bytes, never an instance (decision 22). A run's speed tells a caller only whether a file it may already read and run was run in the process since its compile, and nothing of a module it cannot read; another caller's runs can still evict its compiles from the shared bound. The key holds no version, so a path deleted and written again with identical bytes keeps its compile. A first run there tells the caller whether the earlier file at that path was run in the process. That is a file the caller could read and run, and its bytes are those it now holds.

## Left as it is

- **A text body and a UTF-8 bytes body** run as spec 5 part 8 and part 10 say; `bash FILE` of a module answers 126 as built.

## Tests

Each is seen failing first, counts or states, and reads no clock. Modules are built by `tests/support/wasm_modules.py`, a small section encoder, so no toolchain enters vfs's dependencies; no test carries a `programs` marker.

In `tests/shell/test_module_reading.py`, calling `read_stored_script` and `read_module_body` over a recording router double:

- `test_a_module_is_known_by_its_stored_type_before_its_size`: a module route of 1,500,000 bytes with the bit answers `StoredModule` at `module_bytes` 2 MiB and decision 4's 137 at 1 MiB, each after one read; a text of that size, the `source_bytes` refusal; without the bit, 126.
- `test_a_module_with_no_stored_type_is_known_by_its_first_bytes`: `mime_type` `None`, the magic first: `StoredModule` after two reads.
- `test_without_module_bytes_every_answer_is_todays`.
- `test_the_bodys_read_checks_its_first_bytes`: a declared `application/wasm` body without the magic, 126; a body become text, `vfs.conflict`; a longer body with no `size_bytes`, 137; the range is `(0, module_bytes + 1)`; `MODULE_MAGIC` equals `media.py`'s.
- `test_module_bytes_is_a_host_budget_no_line_lowers`: default 1,048,576; `shell_budgets={"module_bytes": 8 << 20}` gives it; `limits={"module_bytes": 1}` on `cli` is refused as no such budget; `to_limits()` leaves it out.

In `tests/programs/test_modules.py`, with a recording double of `wasiverse.run_wasm_async`:

- `test_each_check_comes_in_its_order_and_runs_nothing`: one case for each of rows 1 to 13 of decision 5, each its kind and status, the double called zero times; rows 1 to 5 read nothing, rows 6 to 10 read once and call `PLACES.acquire` zero times.
- `test_a_caller_waiting_for_a_place_holds_no_body`: every place held; one read and no `data` read; at the deadline 124, still one read.
- `test_a_place_is_given_back_once_on_every_path`: a failed body read, a body without the magic, a deadline and a cancel during the read, a run that ends: `release` once each, held count 0.
- `test_the_key_follows_the_path`: the double's module is the body, then one custom section `vfs.path` whose payload is the SHA-256 of the salt and the path; its first eight bytes are the magic; two kernels give two payloads for one path; a body whose last data section runs 43 bytes past its end is handed unchanged, and its refusal is 126 with "unexpected end-of-file"; a body with one trailing byte is handed unchanged.
- `test_the_one_call_is_closed`: keywords exactly `root`, `mounts`, `env`, `stdin`, `cwd`, `executor` and `budget.keywords(meter)`'s, `root` false, `executor` `None`; one writable `HandleMount` at `/` over a `LoopHop`. At `75c8eeb` `HandleMount` is removed: the one mount is a writable `wasiverse.Mount(provider, sandbox_path, writable=True)` at `/`, written qualified as part 3's decision 3 rules, whose provider, a `LoopHop` with `read_at`, wasiverse takes as a handle provider (READ, `python/wasiverse/_types.py:176-189`).
- `test_argv_env_and_directory`: `./m.wasm 'a b'` in `/work` gives `["/work/m.wasm", "a b"]`; `PWD` dropped, `cwd` handed.
- `test_a_refused_module_answers_wrong_kind_126_with_its_reason`: each of the four prefixes gives 126 and the reason, the last two dropped, 2,000 bytes cut to 512, no stream written; "pooling allocator exhausted" gives `failed_busy`, other text `failed`. At `75c8eeb` that text is gone: a full pool raises `PoolExhausted` (a `RuntimeError`), "every pooled instance is in use: wait for a run to end, or run without pooling", and only where pooling is on (`crates/wasiverse-core/src/error.rs:58-59`); the case is part 5 decision 23's to restate.
- `test_an_end_is_named_by_the_modules_path`: "out of fuel" gives 137 and "/work/m.wasm: the run stopped at its fuel budget of N".
- `test_a_module_run_is_one_step_and_one_row`: one `ExecStep`, two `ReadStep`s, one `exec` row with the reads and file calls beneath; `current_exec_depth()` is 1 inside; with `lines` of 1 held a direct call runs.
- `test_through_a_session_the_reads_and_file_calls_pass_the_guard`: both reads leave the guard's stamp; `CallerFiles` holds a `SessionRouter`.

In `tests/programs/test_module_runs.py`, through `exec` and `cli` with the real `run_wasm_async`, `alice` holding `read_write` at `/work` under a posture of `none`:

- `test_a_module_reads_a_file_as_its_caller_and_exits_with_its_status`: prints `/work/a.txt`, exits 7; a path `alice` cannot read is `ENOENT`; `echo hi | ./m.wasm x` hands its input and words.
- `test_each_module_wasiverse_refuses_answers_126`: no `_start`, `env.foo`, the door, an `fd_write` of the wrong type ("incompatible import type"), garbage after the magic, a shared memory, a table of 200,000: each 126 with its reason and zero file calls; a component, "Exec format error". The table of 200,000 was refused at the compile by the pooling allocator; at `75c8eeb`, with pooling off, its answer is not known until run (choice 9).
- `test_hostile_modules_end_by_the_budgets`: with `shell_budgets={"fuel": 100_000_000}`: loops in a start section and in `_start`, 137 at that `fuel`; recursion, 134; 5,000 pages at `module_memory_bytes` 256 MiB, 137.
- `test_a_module_is_compiled_once_for_its_path`: each module carries a custom section naming the test, so no other test of the worker compiled its bytes: `stats()["compiled"]` grows 1 then 0; `bob` running the same path, 0; the same bytes at another path, 1; a module refused for its import, 1 then 0; one over `module_bytes`, 0.

Rewritten: `tests/base/test_exec_scripts.py:390-412`, whose `/pub/mod.wasm`, the magic alone, now answers "missing required guest export `_start`", 126, and whose `/pub/big.wasm` answers 137 only where `module_bytes` is lowered below it.

## Scope

In: `src/vfs/programs/modules.py`; `src/vfs/programs/words.py` (`streams_of`, decision 16); `src/vfs/shell/scripts.py` (decisions 1, 2, 6, 7); `src/vfs/shell/budgets.py` (decision 4); `src/vfs/shell/host.py` and `src/vfs/base.py` (decisions 8, 22); `tests/support/wasm_modules.py`; the three test files and the cases rewritten; the docs below. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate.

Out: the door (part 13); a component; a manual for a module (part 7); a bound on a compile inside wasiverse (asks 3, 4); a per-caller bound on places (part 5 decision 16).

## What the docs must say

- `documentation/reference/shell.md:358`: a body of bytes beginning with the magic, with the bit, runs as a WebAssembly module up to `module_bytes`, 1 MiB by default; other binaries answer `wrong_kind` (126). The kernel's first read of a stored file asks `content`, `executable`, `mime_type`, `source` and `size_bytes`; a policy that tells the kernel's read from a program's by its columns names all five.
- `documentation/reference/programs.md`, "A stored module": what runs (a WASI preview 1 command exporting `_start`), as whom, its words, its environment and `PWD` (relative names resolve from `/` unless it enters `$PWD`), no door, the order of the checks with each status, `module_bytes` and what raising it costs (about 8.4 CPU seconds over most cores and 440 MiB of compile, and 7 ms of lock, for each MiB), and the compile kept per stored path.
- `shell_budgets`' docstring and the budgets page gain `module_bytes`; the glossary gains "Stored module": "A file stored as bytes that begins with the WebAssembly magic; with the executable bit, `exec` runs it as its caller." The docstrings of `exec` and `scripts.py` say a stored file is a text, a word script or a module.

## Earlier decisions this reverses

- **Spec 5 part 8 decision 11**: for a module route, the bit, the kind, then `module_bytes`, not `source_bytes`.
- **Spec 5 part 8 decision 12, last row**: a body beginning with the magic runs; a body declared `application/wasm` without it answers "Exec format error" where it ran as text (decision 2).
- **Spec 5 part 8 decisions 1 and 20, for a module alone**: after the kind come `module_bytes`, part 6's refusals, a place of `PLACES`, the body's read and the run, not a place of `lines`.
- **Part 6, in form alone**: its conversion of an end becomes `streams_of`, called by `run_word` unchanged (decision 16).
- **Part 5 decisions 18 and 23, at this call site alone**: a `RuntimeError` whose text begins with an entry of `MODULE_REFUSALS` is the module's refusal, `vfs.wrong_kind`, 126, and its text, cut to 512 bytes and escaped, reaches the caller; every other failure is `answer_of`'s, and `ENDS` is unchanged.
- **Spec 5 part 8 decision 8**: the first read asks `mime_type` beside `content`, `executable`, `source` and `size_bytes`.
- **The plan's rows** (`plan.md:205`, `:219`) name this part among those that add to a module, and list these amendments, `budgets.py`, `run_stored_script_streams`' answer and `streams_of`.

## Not checked

- `run_wasm_async` does not exist: every run went through `run_wasm` with a synchronous path provider; a cancel during a compile was not run. At `75c8eeb` it exists and was read, not run.
- No probe was run again at `75c8eeb`. Every EXECUTED line ran through the Python driver of `b79f2eb`, which `7d40fea` deleted, and with the pooling allocator on; the front door and the on-demand allocator were read alone. What a module whose memory, table or memory count passes the limits answers at `75c8eeb` is not known (choice 9). The time of the module's copy into Rust under the interpreter's lock (ask 2) was not measured. The status line of wasiverse's specification 225 still says "not yet merged into `wasiverse-build`" while its code is on that branch.
- No module ran through `exec`: parts 3 to 6 and 10 are not built.
- Compile cost was measured on one four-core machine for seven shapes; a slower shape may exist; the long-function shape's peak and any peak under concurrency were not measured; the 8.4 CPU seconds a MiB at 16 cores is extrapolated from 4.
- The cache's memory was read as resident memory after a trim; a second engine class (`module_memory_bytes` above 1 GiB) was not run. At `75c8eeb` `memory_bytes` selects no engine (decision 21).
- Whether a module from a common toolchain (Rust, C, Go) enters `$PWD` was not run; no toolchain is installed.
- The Postgres leg was not run; the arm issues only spec 5 part 8's reads.

## Choices to confirm

1. **The default of `module_bytes`.** Taken: 1 MiB, so one worst compile stays inside part 5's memory a place and the deadline (decision 4); a host raises it for `jq`'s 3 MB. The other side: 4 MiB with a second count of module runs at once beside `PLACES`. Reversing it changes one constant, or adds that count.
2. **What proves a module.** Taken: the stored type routes and the first eight bytes prove (decisions 1, 2). The other side reads the first bytes of every bytes body before its size, a read of the body before the place.
3. **What a refused module answers.** Taken: `vfs.wrong_kind`, 126, with wasiverse's reason (decision 17). The other side keeps part 5's `vfs.internal`, which says vfs failed when the module did, or a typed exception asked of wasiverse, which would replace the prefixes.
4. **Which entry runs a module.** Taken: `run_wasm_async`, as the plan and 225 give. The other side calls the built `run_wasm` with a blocking provider hop and its `cancel=` event, buildable today, with a second cancel path beside part 5's.
5. **Whether a stored module gets the door.** Taken: no (decision 10). The other side passes `allow_host_door` and part 13's tools to any compiled program.
6. **What keys a compile.** Taken: the path and the bytes (decision 22). One other side, the bytes alone: one compile for a body however many paths hold it, saving one compile for each copy or move of a module, and a caller guessing exact bytes learns whether anyone ran them. The other, the caller: nothing of another's runs, at 8,400 CPU seconds for 1,000 callers of a 1 MiB module and a thrashing cache. Reversing it changes `path_section`'s payload and its test.
7. **Where the compile runs (decision 14).** Decision 14 says `executor=None` runs the compile on the run loop's default executor, one thread a run loop. At `75c8eeb` it runs on wasiverse's pool for the process, `min(cpu_count, 8)` threads shared by every async run's start and steps (READ, `python/wasiverse/_run.py:247-262`, `_process.py:83-92`), as `run_async`'s did at `b79f2eb`. So past eight cores fewer compiles and steps run at once than `RUN_PLACES`, and a compile holds a thread other runs' steps wait on. The options now open: keep `executor=None` and state that wasiverse's pool bounds compiles and steps at `min(cpu_count, 8)`; pass `executor=` the run loop's own default executor, or one thread a place, which gives decision 14 the shape it states; or pass one pool of `RUN_PLACES` threads shared with part 6's call. The side kept: `executor=None` as written, since every option changes one keyword at one call site and none changes what a caller sees; the choice is part 6's as much as this part's, since `run_async` takes the same default.
8. **The default of `module_bytes` with the hash off the lock (decision 4).** One of decision 4's three reasons, the 7 ms a run's hash holds the interpreter's lock, does not hold at `75c8eeb` by reading (ask 2). The others hold: no wasiverse bound on a compile, and a compile over most cores (ask 4). The options: keep 1 MiB, or raise it toward `jq`'s 3 MB with the cost per MiB of the Cost table. The side kept: 1 MiB, the cheaper to reverse, since raising a constant later breaks no caller and lowering it refuses modules that ran.
9. **What answers a module whose memory or tables pass the limits (decisions 5, row 14, and 17).** The probe saw a memory over 1 GiB, a table over 100,000 elements and two memories refused at the compile, under the pooling allocator. At `75c8eeb` pooling is off unless a `Wasiverse(pooling=True)` asks for it, and by reading such a module compiles and fails at instantiation, which returns an ended run, not a `RuntimeError` (`crates/wasiverse-core/src/step.rs:799-826`). The options: keep decision 17 as written, so such a module answers part 5's end for its `trapped` text, likely the memory limit, and pin that answer once it is run; run modules on a `Wasiverse(pooling=True)`, which restores the compile refusal at the cost of 16 slots of 1 GiB reserved and `PoolExhausted` past 16 runs at once; or ask wasiverse for a refusal before instantiation. The side kept: decision 17 as written, with the test rows for these modules settled by the first run, since it changes no code of this part and the other sides each add a dependency on wasiverse's choices.

## One line

`exec` of a stored bytes file that begins with the WebAssembly magic and carries the bit, bounded by a host budget `module_bytes` of 1 MiB, runs it once through `run_wasm_async` on a run place, every file call a verb as the caller and no door, and answers its status, the budget that ended it, or 126 with wasiverse's reason.
