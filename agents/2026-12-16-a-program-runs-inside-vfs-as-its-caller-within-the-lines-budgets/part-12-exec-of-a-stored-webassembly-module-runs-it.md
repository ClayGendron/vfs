# `exec` of a stored WebAssembly module with the bit runs it once, as its caller, within the line's budgets and a size budget of its own

A draft, written on 2026-12-17. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `ce6d8323`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 12 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from [the generic WebAssembly host](../2026-11-25-a-generic-wasm-host-runs-stored-programs-with-the-callers-verbs/spec.md), as evidence of intent, from decisions 1, 11 and 12 of [spec 5's part 8](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md), which it amends, and from wasiverse's specification 225. READ marks a line read in the named file. EXECUTED names a probe under [probes/part-12/](probes/part-12/), beside its output: [the vfs probe](probes/part-12/part_12_what_vfs_answers_today_for_a_stored_module.py), and, against the built wheel on four cores and 16 GB, [the module probe](probes/part-12/part_12_what_run_wasm_answers_for_each_kind_of_module.py), [the compile probe](probes/part-12/part_12_what_compiling_a_module_costs.py), [the cache probe](probes/part-12/part_12_what_the_compiled_cache_holds_and_what_a_run_holds_the_lock_for.py) and [the peak probe](probes/part-12/part_12_what_one_large_compile_costs.py), whose modules `wasmtime.wat2wasm` assembles. Every run went through `run_wasm`, which shares `run_wasm_async`'s compile, cache and checks (225 decisions 1, 8). Clock and memory readings bind no test.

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

- **The module runs once, as the caller**: every file it opens is a verb judged as the caller (parts 3 and 4).
- **The line's budgets bind it**, and a size budget of its own, `module_bytes`.
- **A module wasiverse will not run** answers 126 with wasiverse's reason; nothing of the host reaches one that runs.

## Builds on

- **Spec 5's part 8**, built: the arm `_exec_script_streams` (`src/vfs/base.py:3845-3886`), its order (decision 1), read (8, 9), bit (10), size (11), kind (12), guard (27); `read_stored_script` and its checks (`src/vfs/shell/scripts.py:55-188`).
- **[Part 10](part-10-a-script-whose-first-line-names-a-wasiverse-word-runs-by-that-word.md)**, fit to build: `WordScript`, the arm leaving its depth (decisions 5, 10), `_run_word_streams` (7); this part adds a second answer of that shape.
- **[Part 6](part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md)**, fit to build: the router (decision 7), refusals before a place (9), the start (10), `caller_mount` with `LoopHop` (11, 17), `run_environment` and `cwd` (14, 15), the conversion of an end to a `Run` (16, 19, 20), `RunLoops` (18), who runs (21), the row (22).
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**: `budget_for` and `RunBudget.keywords(meter)` (decision 2), `RunMeter` (7, 9), `stdin_refusal` (12), `PLACES` (13, 14), one `_Claim` a run (15, "Part 12 does the same"), the deadline at the ask (17), `within` (18), `ENDS` and `answer_of` (23); its Scope "Out" names this part's duties.
- **[Parts 3 and 4](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**: `CallerFiles`, `ProgramRouter`, `SessionRouter`, the errno table. **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**: the dependency (decision 1) and the tiers (27).
- **wasiverse as built at `b79f2eb`**: `run_wasm` (`python/wasiverse/_wasm_run.py:129-155`), the import check (`crates/wasiverse-core/src/imports.rs:19-97`), the cache of compiled modules (`crates/wasiverse-core/src/cache.rs:589-660`), the engine's limits (`crates/wasiverse-core/src/config.rs:13-31`, `lib.rs:477-534`).
- **wasiverse's specification 225, "A stored module runs async"**, reviewed twice, not built. Relied on: decision 1, `run_wasm_async` takes `run_wasm`'s arguments with `executor` for `cancel` and returns `Completed`; 3, providers may be async; 4, the compile runs on the executor, a bytes module copied on the calling thread; 5, a cancel during the compile waits for it, starts no machine, calls no provider and raises `CancelledError`; 8, compiled modules are cached by bytes and engine class. Its "Depends on" gives it 222's `cwd`. If its build changes the shape: a renamed keyword changes decision 9's one call alone; a typed exception for a refused module replaces decision 17's prefixes; without `run_wasm_async` in the release that 0.1.0 pins, this part is not built and moves to 0.2 by the plan's choice 1, and spec 5 part 8 keeps answering a module 126.
- **The order**: last of spec 6, after parts 3 to 6 and 10 (decision 23). Nothing waits on it.

## What this part asks of wasiverse

1. **Specification 225 built and released, with `cwd` on `run_wasm_async`.** Evidence: the plan's row for 225; the wheel has no `run_wasm_async` (EXECUTED by wasiverse's record, section 4). While unmet, this part is not built (decision 23).
2. **Hash a module without holding the interpreter's lock.** `prepare_arbitrary_wasm` hashes the module before `allow_threads` (READ, `crates/wasiverse-py/src/engine.rs:125`) on every run; a thread waking each millisecond was held 30 ms by a cached run of `jq` (3.0 MB), 63 ms by `perl` (8.7 MB) and 807 ms by Python's module (111 MB) (EXECUTED, the cache probe, part B), the file system's loop among the threads that wait. While unmet, `module_bytes` bounds the stall to about 7 ms (decision 4).
3. **Weigh the cache of compiled modules by what it holds, or let an embedder set its bound.** It is bounded at 128 MiB of module bytes (`cache.rs:23`, weighed at `:636`), with no Python setting; twelve modules of 2.7 MiB in all held 110 MiB after a trim (EXECUTED, the cache probe, part A), about 40 times their weight. While unmet, the Cost section states the bound.

## Terms

The plan's terms hold, and those of parts 2 to 10. This part adds four.

- **The magic**: the eight bytes `\0asm\x01\x00\x00\x00` that begin a WebAssembly core module of version 1 (`src/vfs/models/media.py:105`).
- **A module route**: a first read whose row has source `bytes` and `mime_type` `application/wasm`.
- **The kernel's two reads**: the read of the row by `read_stored_script` before any place, and the read of the body by `read_module_body` after the place.
- **A refused module**: one wasiverse will not instantiate: it does not compile, imports a name outside WASI preview 1, or exports no `_start`.

## What the code does today

### vfs

EXECUTED, the vfs probe, `alice` holding `read_write` at `/work` under a posture of `none`:

- **A module with the bit answers `vfs.wrong_kind`, 126, "cannot execute binary file: Exec format error"**, by `exec` and typed as `./m.wasm`, after two reads: `content`, `executable`, `size_bytes`, `source` and then `data` in their place, each with the range `(0, 1048577)`.
- **A module over 1 MiB answers `vfs.budget_exhausted`, 137, "source budget of 1048576 exceeded"**, after one read; without the bit, 126 at any size.
- **The write sniffed the type**: a module's row holds `mime_type` `application/wasm`, source `bytes`; a component header (`\0asm\x0d\x00\x01\x00`) holds `application/octet-stream`.
- **A declared type is kept where the magic is absent**: a body `echo shell-ran` written as bytes with `mime_type="application/wasm"` keeps that type and runs as a shell script, 0.
- **A text body cannot hold the magic**: `content` with a NUL is refused `vfs.invalid` at the write (`src/vfs/models/entry.py:175`).
- **`exec_takes_input` answers true for a stored path** (`src/vfs/base.py:3583`).

READ: `mime_type` is an entries column served with the row (`src/vfs/storage/backends/database/reads.py:114-117`), sniffed at write, the magic winning (`entry.py:281`, `media.py:110-131`).

### wasiverse

EXECUTED, the module probe, `run_wasm` with a recording path provider at `/`:

- **A command runs**: `argv` and `env` arrive exactly as given (an empty `argv` gives `guest.wasm`); the one preopen is `/`; `work/a.txt` opened from it was one provider `read` of `/work/a.txt`; input arrived whole; `proc_exit(7)` gave 7. `PWD=/work` changed nothing a module that ignores it opens.
- **Refused before any provider call, each a `RuntimeError`**: no `_start`, "missing required guest export `_start`"; an import of `env.foo`, an unknown WASI name, the door or a memory, "disallowed guest import `…`: …"; garbage, a component, a shared memory, two memories, a table over 100,000, a memory over 1 GiB, "Wasmtime error: failed to compile arbitrary wasm: …". An `env` key beginning `_PYTHON_` is `ValueError`.
- **Ended by the limits**: loops in a start section or `_start`, "out of fuel" or "deadline"; recursion, "stack overflow"; 5,000 pages at `memory_bytes` 256 MiB, "memory limit exceeded" before any instruction; growth past 64 MiB refused to the module, which exited 63.
- **The compile is cached by bytes**: the same bytes again compiled nothing (`stats()["compiled"]`); a module refused for its imports was compiled and cached first.

EXECUTED, the compile and peak probes:

| Module | Bytes | First run | Again | Peak memory added |
|---|---|---|---|---|
| `utils` | 193,428 | 0.10 s | 0.00 s | |
| `jq` | 3,041,978 | 1.10 s | 0.03 s | |
| Python's module | 111,234,551 | 38.85 s | 0.92 s | 1.9 GiB, untrimmed |
| 400,000 small functions | 4,391,796 | 9.69 s | | 1,854 MiB |
| one function of 400,000 statements | 2,800,065 | 12.49 s | 0.02 s | |
| one function of 8 MiB | 8,400,065 | refused by the parser at 7,654,321 bytes of body | | |

Real code compiled at about 0.37 s a MiB, the slowest shape at 4.7 s; the many-function shape peaked near 440 MiB a MiB.

## The problem

A stored module answers 126, though wasiverse can run it. It is code a caller compiled, so it must reach nothing a wasiverse word cannot. It is also the one program whose size and shape a caller chooses: its compile runs before the line's budgets start and may take seconds and hundreds of megabytes for each megabyte, and its hash holds the interpreter's lock on every run, stalling every caller's read.

## Decisions

### How a stored file is known to be a module

1. **A stored module is a body of source `bytes` whose first eight bytes are the magic, and the kernel finds it by the stored type before it reads the body.** `SCRIPT_TEXT_COLUMNS` gains `mime_type`, so the first read of every stored file returns it at no further statement. A row of source `bytes` whose `mime_type` is `media.WASM` is a module route. A body with no stored type, which only a storage outside vfs leaves, is read by the existing second read, and is a module where its first eight bytes are the magic. Reason: the kind must be known before the size, and the first read of a bytes body carries no body (EXECUTED); every write sniffs the type, the magic overriding a declared one (READ, `media.py:110-131`); a text body cannot hold the magic's NUL (EXECUTED).
2. **The body itself is the proof: before any run the kernel checks its first eight bytes are the magic.** A module route whose body does not begin with the magic answers `vfs.wrong_kind`, 126, "cannot execute binary file: Exec format error". Reason: a writer may declare `application/wasm` over any body, and the declared type is kept where the magic is absent (EXECUTED). It departs from spec 5 part 8 decision 12's fourth row for that body alone, which ran as text today.
3. **`\0asm` with any version but 1 is not a module and answers as today**, 126, "cannot execute binary file: Exec format error". Reason: a component is sniffed as `application/octet-stream` (EXECUTED) and wasiverse runs core modules only (EXECUTED: "the WebAssembly component model feature is not enabled"); the plan leaves components out.

### The size budget

4. **A module's size is bounded by `module_bytes`, a host budget of `ShellBudgets`, 1,048,576 bytes by default, which a host raises through `shell_budgets` and no `cli` call lowers.** `ShellBudgets` gains the field; `HOST_BUDGETS` gains the name; `from_mapping` sets `DEFAULT_MODULE_BYTES: Final = 1 << 20`, a constant of `src/vfs/shell/budgets.py`, where none is given; `LOWERABLE` and `to_limits` leave it out, as they leave `lines` out. A module whose `size_bytes` is greater, or whose body has no `size_bytes` and is longer, answers `vfs.budget_exhausted`, 137, "module budget of N exceeded", data `{"budget": "module_bytes", "limit": N}`, and nothing is compiled. Reason: a compile's cost grows with the module, and nothing of wasiverse's bounds it (its record, section 7: the compile precedes `deadline_s`). At 1 MiB the worst measured compile peaks near 440 MiB, inside part 5's 600 MiB a place; takes about 4.7 s, inside the line's 30 s; and a run's hash holds the lock about 7 ms (EXECUTED). No `cli` call lowers it, since a running line publishes only the machine's limits (`src/vfs/shell/budgets.py:43`, `:101-103`; `src/vfs/shell/host.py:229-235`). Choice 1 gives the other side.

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

    A row that is not a module route meets spec 5 part 8's checks after row 7 as built. Reason: the plan's seam keeps the system's refusal, the policies, the read and the bit before the kind, and reads the kind before the size for a module; the place comes before the body, so a waiting caller holds no body (decision 6).

6. **The body is read after the place, by one `read` as the caller, under the run's deadline.** `read_module_body(router: Router, path: Path, *, module_bytes: int, authority: Authority) -> bytes | list[ResultError]`, in `scripts.py`, asks `SCRIPT_BYTES_COLUMNS` with the range `(0, min(module_bytes + 1, MAX_READ_RANGE))` through `_fetch_script_row`, applies `_check_bytes_row`'s bit, source and length checks with `module_bytes` for `source_bytes`, then decision 2. It is awaited on the file system's loop inside `asyncio.timeout_at` of the run's deadline; a timeout answers `ENDS[End.deadline]`, 124. Between the granted `acquire` and the submit, one `except BaseException` releases the place once and re-raises; after the submit, part 5 decision 15's `_Claim` does. Reason: a body held while waiting would be held by every waiting call; inside a place at most `RUN_PLACES` bodies are held, each with wasiverse's one copy (225 decision 4); the read is the kernel's (spec 5 part 8 decision 8) and draws no charge.
7. **`read_stored_script` gains `module_bytes: int | None = None` and answers `StoredModule` for a module.** `StoredModule` is a frozen, slotted dataclass of `scripts.py`: `size_bytes: int | None`. `module_bytes=None`, which `bash FILE` and every caller but the arm pass, answers as today. With a number, `_check_bit_and_size(row, *, path, source_bytes, module_bytes, require_executable)` checks the bit, then a module route's size against `module_bytes`, answering `StoredModule` with no second read; else `source_bytes` as built. `_check_bytes_row` answers `StoredModule` for an untyped body beginning with the magic, before its NUL check. `_MODULE_DETAIL` holds decision 4's words; `MODULE_MAGIC: Final = b"\x00asm\x01\x00\x00\x00"`. Reason: the plan's row names these functions; part 10's `WordScript` set the pattern.

### How the module runs

8. **The arm runs a module by `run_module`, in `src/vfs/programs/modules.py`, through one method of the kernel.** `run_stored_script_streams` gains `module_bytes`, read from `lines.budgets.module_bytes`, and answers `ExecStreams | WordScript | StoredModule`. For a `StoredModule` the arm leaves its `with exec_depth():`, as part 10 decision 10 does for a word script, and calls `_run_module_streams(full, words, *, stdin, cwd, env, call, who, guard)`, a private method binding `run_module` to the kernel's router (`self`, or `guard`) for the body's read, part 6 decision 7's router for the run, `self._lines` and `self._hop_budget_default`. `run_module` makes rows 9 to 14 of decision 5 inside one `with exec_depth():`. Reason: one module holds the one call, as `words.py` holds `run_async`'s; a binary is one `execve`, one level.
9. **`modules.py` holds the one call of `wasiverse.run_wasm_async` in vfs**, made in the run's coroutine on its run loop:

    ```python
    await wasiverse.run_wasm_async(
        body, [str(path), *words], root=False, mounts=[hop_mount], env=environment,
        stdin=stdin, cwd=str(cwd), executor=None, **budget.keywords(meter),
    )
    ```

    `hop_mount` is part 6 decision 11's: `caller_mount(files)` with its provider replaced by `LoopHop(files, fs_loop)`, writable, at `/`. The place, run loop, meter, `_Claim`, submit, `wrap_future` and `within` are part 6 decision 10's steps in its order, `budget_for(lines)` before `PLACES.acquire(budget.deadline)`, and decision 6's read between the acquire and the submit. Reason: part 5's Scope "Out" for this part; `run_wasm` takes every key of `RunBudget.keywords` without tools (READ, `_wasm_run.py:129-152`).
10. **The run is closed: no host directory, no host function, no door, nothing of the host's environment.** The call passes no `grants=`, `host=`, `allow_host_door=`, `entrypoint=`, `determinism=`, `output_keep=` or `max_host_request_bytes=`; `MODULE_CLOSED_KEYWORDS` is those seven and `root`. The default `entrypoint`, `"command"`, runs `_start`; the default `allow_host_door`, false, refuses a module importing the door (decision 17). Part 6 decision 12's test that `src/vfs/programs/` reads no host environment covers this module. Reason: anything beyond the caller's files is a way round the gate; the door is part 13's.
11. **The words are the module's full path, then the call's words, unchanged.** `argv[0]` is `str(path)`, the resolved path, whatever a line typed. Reason: spec 5 part 8 decision 15 gives a script its full path as `$0`, part 10 decision 8 a word script its path; wasiverse hands `argv` exactly (EXECUTED).
12. **The environment and the directory are part 6's.** `run_environment(env, who)` (part 6 decision 15), and `cwd=` the call's `cwd`, never checked by vfs (part 6 decision 14). wasiverse gives a module `PWD` and nothing more (222 decision 12): one that enters `$PWD` at its start resolves relative names there, one that does not resolves them from `/`. Reason: one rule for every program; WASI preview 1 has no directory a host can set (222 decision 4), and a module ignoring `PWD` reads from `/` (EXECUTED).
13. **Standard input is the call's, whole.** A line gathers connected input up to 16 MiB as built, since `exec_takes_input` is true for a stored path (EXECUTED); a direct call's meets `stdin_refusal`. Reason: ruled 2026-12-16; spec 5 part 9 decision 16; part 5 decision 12.
14. **`executor=None`: the compile runs on the default executor of the run's own loop.** A run loop runs one run at a time, so its executor starts one thread; at most `RUN_PLACES` compiles run at once, a place being held through each (decision 21). Reason: the run loop is already off the file system's loop (part 2 decision 21), so a pool of vfs's own bounds nothing more; a forked child forgets the loops and their executors (part 6 decision 18).
15. **A module run takes one place of `PLACES` and no place of `lines`**, with the line's ceilings afresh and its sooner deadline inside a line (part 5 decision 4). Reason: no machine starts (part 10 decision 11).

### The answer

16. **A module that ran answers part 6's `Run`, named by its path.** The conversion is part 6 decisions 16, 19 and 20 with `word` the full path, so an end reads "/work/m.wasm: the run stopped at its fuel budget of N", as a script's errors begin with its path (spec 5 part 8 decision 15). This part's build factors it out of `run_word` into `streams_of(end: RunEnd, *, face: Path, name: str, files: CallerFiles, budget: RunBudget) -> ExecStreams` in `words.py`, called by both, changing nothing part 6 answers. A trap such as "stack overflow" is part 5's `trapped`, 134, `success` true (EXECUTED). Reason: the plan has this part read part 6's conversion; one function keeps one answer.
17. **A refused module answers `vfs.wrong_kind`, 126, "cannot execute binary file: <reason>", and writes nothing to the streams.** `module_refusal(failure: BaseException | None, path: Path) -> ResultError | None`, in `modules.py`, reads `RunEnd.failure` before `answer_of`. A `RuntimeError` whose text begins with an entry of `MODULE_REFUSALS`, `("missing required guest export", "disallowed guest import", "Wasmtime error: failed to compile arbitrary wasm: ")`, is a refusal; its reason is the text less the third prefix, cut to 512 UTF-8 bytes, shown through `shown_text`. Any other failure goes to `answer_of` (part 5 decision 23). Reason: the fault is in the caller's module, which `vfs.internal` would misname; Linux answers `ENOEXEC` with this phrase; the text names offsets and names in the caller's own bytes and no host path. It adds to part 5 decision 23 at this call site alone, as part 6 decision 19 reads `files_gone` at its own; `limits.py` is unchanged. `test_each_module_wasiverse_refuses_answers_126` pins the prefixes on the release.

### Who runs a module, and how it is judged

18. **The call is one `ExecStep` at the module's path and one `exec` row, with the kernel's two reads and each file call beneath it.** No second step: a module names no word, so a policy denies modules by their paths, as scripts. Reason: spec 5 part 8 decisions 6, 8, 21; part 10 decision 9's second step binds a word, and none runs here.
19. **Every named caller and a caller with none may run a module they may read; the system actor may not** (row 1). An anonymous caller's module sees `EACCES` where its verbs are refused (part 3 decision 20). Reason: part 6 decision 21; spec 5 part 8 decision 4.
20. **Through a session both of the kernel's reads are the guard's, and the module's file calls pass the guard by `SessionRouter`**; a reply over 32,768 characters is cut and saved by `_exec_call` (`base.py:3696-3700`). Reason: spec 5 part 8 decision 27; part 4 decision 23; part 6 decision 7.

### Compile and cache

21. **The compile is wasiverse's: once for each distinct body and engine class in a process, inside the place, outside wasiverse's `deadline_s` and inside vfs's.** A later run of the same bytes pays the hash and the instantiation (EXECUTED: up to 0.03 s at 3 MB). A caller is answered at vfs's deadline during a compile, 124; the compile runs to its end and starts no machine (225 decision 5), and the `_Claim`'s `finally` gives the place back once `run_wasm_async` raises. vfs keeps no cache and reads the body at every run. Reason: 225 decision 8 caches by bytes; a cache of vfs's would hold bodies to save a read that costs what it returns; part 5 decision 22 keeps a first load past the answer the same way.

### Cases earlier decisions already cover

22. **A `#!` line naming a module, a module named by a word script, a module in a pipeline and a module run through a session need nothing more.** `#!/work/tool.wasm` answers "bad interpreter", 126 (part 10 decisions 2, 4). A word script names only a served word, and no program starts another (the plan's "Left out"). In `cat in | ./m.wasm | rev` a line starts the module by one `exec_streams`, its input gathered whole (spec 5 part 9 decisions 1, 16). `session.exec` is decision 20.

### The build

23. **The pull request is the last of spec 6, built only on a wasiverse release holding `run_wasm_async` with `cwd`.** If 0.1.0 is cut before one, this part moves to 0.2 by the plan's choice 1, and spec 5 part 8's decisions 11 and 12 stand as built. Reason: nothing in spec 6 waits on it.

## Cost

The multiplier is the plan's 1,500 runs a day, 0.2 a second at peak, taking the *assumption* that every run is a module at `module_bytes`, the costliest case.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The first read | per `exec` of a stored file | one column more, `mime_type`, in the read spec 5 part 8 makes | no statement added; three for a named caller, as built |
| The body's read | per module run | one `read` of at most `module_bytes` plus one byte, from the body table | 1,500 × 1 MiB = 1.5 GB a day at most; 0.2 MiB a second at peak |
| Bodies held | per place | the body and wasiverse's copy (225 decision 4) | 2 MiB a place; 32 MiB at 16 places |
| The hash under the lock | per module run | about 7 ms for each MiB (EXECUTED) | 7 ms a run; 0.2 × 7 ms is 0.14% of the loop at peak |
| A compile | per distinct body and engine class, per process | at most 4.7 s and 440 MiB a MiB, measured | 4.7 s and 440 MiB at the default, inside part 5's 600 MiB a place |
| Compiles at once | per process | a place is held through each | at most `RUN_PLACES`, 16 |
| The compiled cache | per engine class, per process | 128 MiB of module bytes; 3 to 40 times that held, by shape (EXECUTED) | at most about 5 GiB for hostile shapes; one engine class for a run of at most 1 GiB |

- **A read never waits on a run, except for the hash**, which holds the interpreter's lock about 7 ms a MiB; `module_bytes` bounds it, and item 2 of "What this part asks of wasiverse" removes it.
- **No lock or transaction is held across a run.** Each kernel read commits on its own before the run; each file call is part 3's verb. Nothing is added to a write, an index pass or a rebuild.
- **No designed scale cap.** A host that raises `module_bytes` to `M` MiB accepts about 4.7 M seconds and 440 M MiB for one compile, `RUN_PLACES` at once.

## Security

A stored module is code a caller compiled, in any language, run as the caller who runs it.

- **What it reaches, as whom**: the caller's files through one provider at `/`, each call a verb as the caller under every policy and a session's guard (parts 3, 4); its words, input and environment. Its imports are WASI preview 1 alone; no socket is open, so `sock_*` answers a bad descriptor.
- **What it cannot reach**: a host directory or function, the door, the host's environment, threads (a shared memory is refused, EXECUTED), processes, the network (decision 10).
- **What stops it**: `fuel`, in `_start` or a start section (EXECUTED); vfs's deadline, during a compile or a file call; `memory_bytes`, which traps a declared minimum above it and refuses growth past it (EXECUTED); the 8 MiB stack, "stack overflow", 134 (EXECUTED); `verb_calls`, `max_file_calls` and `output_bytes` (part 5 decisions 7 to 9).
- **A hostile module**: a compile bomb is bounded by `module_bytes` to about 4.7 s and 440 MiB a MiB, holding one place until it ends, past the deadline if it must; a memory over 1 GiB, a table over 100,000 elements, two memories or a function body over 7,654,321 bytes are refused at the compile, 126 (EXECUTED). One caller sending distinct modules at once holds every place for one compile each; others are answered 124 at their deadlines (part 5 decision 16).
- **What callers share**: the compiled code of identical bytes, never an instance. A run's speed tells a caller whether those exact bytes were compiled in the process, and nothing else.

## Left as it is

- **A text body and a bytes body that is UTF-8 text** run as spec 5 part 8 and part 10 say, under `source_bytes`; `bash FILE` of a module answers 126 as built; `cat` prints its bytes.

## Tests

Each is seen failing before its code, counts or states, and reads no clock. Modules are built from bytes by `tests/support/wasm_modules.py`, a small section encoder, so no toolchain enters vfs's dependencies; the end-to-end tests need the wasiverse wheel alone and carry no `programs` marker.

In `tests/shell/test_module_reading.py`, calling `read_stored_script` and `read_module_body` over a recording router double:

- `test_a_module_is_known_by_its_stored_type_before_its_size`: a module route of 1,500,000 bytes with the bit answers `StoredModule` at `module_bytes` 2 MiB, and 137 with decision 4's words and data at 1 MiB, each after one read; a text of that size answers the `source_bytes` refusal; without the bit, 126 at any size.
- `test_a_module_with_no_stored_type_is_known_by_its_first_bytes`: `mime_type` `None`, the magic first: `StoredModule` after two reads.
- `test_without_module_bytes_every_answer_is_todays`: spec 5 part 8's answers for a module, a component and a declared type.
- `test_the_bodys_read_checks_its_first_bytes`: a declared `application/wasm` body without the magic, 126 "Exec format error"; a body become text, `vfs.conflict`; a longer body with no `size_bytes`, 137; the range is `(0, module_bytes + 1)`; `MODULE_MAGIC` equals `media.py`'s signature for `WASM`.
- `test_module_bytes_is_a_host_budget_no_line_lowers`: default 1,048,576; `shell_budgets={"module_bytes": 8 << 20}` gives it; `limits={"module_bytes": 1}` on `cli` is refused as no such budget; `to_limits()` leaves it out.

In `tests/programs/test_modules.py`, with a recording double of `wasiverse.run_wasm_async`:

- `test_each_check_comes_in_its_order_and_runs_nothing`: one case for each of rows 1 to 13 of decision 5, each its kind and status, the double called zero times; rows 1 to 5 read nothing, rows 6 to 10 read once and call `PLACES.acquire` zero times.
- `test_a_caller_waiting_for_a_place_holds_no_body`: every place held; one read and no `data` read; at the deadline 124, still one read.
- `test_a_place_is_given_back_once_on_every_path`: a failed body read, a body without the magic, a deadline and a cancel during the read, a run that ends: `release` once each, held count 0.
- `test_the_one_call_is_closed`: keywords exactly `root`, `mounts`, `env`, `stdin`, `cwd`, `executor` and `budget.keywords(meter)`'s, `root` false, `executor` `None`; one writable `HandleMount` at `/` over a `LoopHop`.
- `test_argv_env_and_directory`: `./m.wasm 'a b' --help` in `/work` gives `["/work/m.wasm", "a b", "--help"]`; `PWD` dropped, `cwd` handed, the session's `TMPDIR` through a session.
- `test_a_refused_module_answers_wrong_kind_126_with_its_reason`: each prefix gives 126 and the reason, the third prefix dropped, 2,000 bytes cut to 512, no stream written; "pooling allocator exhausted" gives `failed_busy`, other text `failed`.
- `test_an_end_is_named_by_the_modules_path`: "out of fuel" gives 137 and "/work/m.wasm: the run stopped at its fuel budget of N".
- `test_a_module_run_is_one_step_and_one_row`: a recording policy sees one `ExecStep` and two `ReadStep`s; one `exec` row, the reads and each file call beneath it; inside the double `current_exec_depth()` is 1; with `lines` of 1 held a direct call runs.
- `test_through_a_session_the_reads_and_file_calls_pass_the_guard`: both reads leave the guard's stamp; `CallerFiles` holds a `SessionRouter`.

In `tests/programs/test_module_runs.py`, through `exec` and `cli` with the real `run_wasm_async`, `alice` holding `read_write` at `/work` under a posture of `none`:

- `test_a_module_reads_a_file_as_its_caller_and_exits_with_its_status`: prints `/work/a.txt`, exits 7; a path `alice` cannot read is `ENOENT` and a warning of the `Run`; `echo hi | ./m.wasm x` hands its input and words.
- `test_each_module_wasiverse_refuses_answers_126`: no `_start`, `env.foo`, the door, garbage after the magic, a shared memory, a table of 200,000: each 126 with its reason and zero file calls; a component, "Exec format error".
- `test_hostile_modules_end_by_the_budgets`: loops in a start section and in `_start`, 137 at `fuel`; recursion, 134; 5,000 pages at `module_memory_bytes` 256 MiB, 137.
- `test_a_module_is_compiled_once_in_a_process`: `wasiverse.stats()["compiled"]` grows 1 then 0; a module refused for its import, 1 then 0; one over `module_bytes`, 0.

Rewritten: `tests/base/test_exec_scripts.py:390-412`, whose `/pub/mod.wasm`, the magic alone, now answers "missing required guest export `_start`", 126, and whose `/pub/big.wasm` answers 137 only where `module_bytes` is lowered below it.

## Scope

In: `src/vfs/programs/modules.py`; `src/vfs/programs/words.py` (`streams_of`, decision 16); `src/vfs/shell/scripts.py` (decisions 1, 2, 6, 7); `src/vfs/shell/budgets.py` (decision 4); `src/vfs/shell/host.py` and `src/vfs/base.py` (decision 8); `tests/support/wasm_modules.py`; the three test files and the cases rewritten; the docs below. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and `scripts/docs.sh check`; its CI is the gate.

Out: the door for a stored module, part 13's to extend; a component; a manual for a module (part 7); a bound on a compile's time or memory inside wasiverse (225's scope); a per-caller bound on places (part 5 decision 16).

## What the docs must say

- `documentation/reference/shell.md:358`: a body of bytes beginning with the magic, with the bit, runs as a WebAssembly module up to `module_bytes`, 1 MiB by default; other binaries answer `wrong_kind` (126).
- `documentation/reference/programs.md`, "A stored module": what runs (a WASI preview 1 command exporting `_start`), as whom, its words, its environment and `PWD` (relative names resolve from `/` unless it enters `$PWD`), no door, the order of the checks with each status, `module_bytes` and what raising it costs (about 4.7 s and 440 MiB of compile and 7 ms of lock for each MiB), and the compile kept per distinct body.
- `shell_budgets`' docstring and the budgets page gain `module_bytes`; the glossary gains "Stored module": "A file stored as bytes that begins with the WebAssembly magic; with the executable bit, `exec` runs it as its caller." The docstrings of `exec` and `scripts.py` say a stored file is a text, a word script or a module.

## Earlier decisions this reverses

- **Spec 5 part 8 decision 11**: for a module route, the bit, the kind, then `module_bytes`, not `source_bytes`.
- **Spec 5 part 8 decision 12, last row**: a body beginning with the magic runs; a body declared `application/wasm` without it answers "Exec format error" where it ran as text (decision 2).
- **Spec 5 part 8 decisions 1 and 20, for a module alone**: after the kind come `module_bytes`, part 6's refusals, a place of `PLACES`, the body's read and the run, not a place of `lines`.
- **Part 6, in form alone**: its conversion of an end becomes `streams_of`, called by `run_word` unchanged (decision 16).

## Not checked

- `run_wasm_async` does not exist: every run here went through `run_wasm` with a synchronous path provider, not part 3's handle provider over `LoopHop`. A cancel during a compile was not run.
- No module ran through `exec`: parts 3 to 6 and 10 are not built.
- Compile cost was measured on one four-core machine for six shapes; a slower shape may exist; the long-function shape's peak was not measured.
- The cache's memory was read as resident memory after a trim; a second engine class (`module_memory_bytes` above 1 GiB) was not run.
- Whether a module from a common toolchain (Rust, C, Go) enters `$PWD` was not run; no toolchain is installed.
- The Postgres leg was not run; the arm issues only spec 5 part 8's reads.

## Choices to confirm

1. **The default of `module_bytes`.** Taken: 1 MiB, so one worst compile stays inside part 5's memory a place and the deadline (decision 4); a host raises it for `jq`'s 3 MB. The other side: 4 MiB with a second count of module runs at once beside part 5's `PLACES`. Reversing it changes one constant, or adds that count.
2. **What proves a module.** Taken: the stored type routes and the first eight bytes prove (decisions 1, 2). The other side reads the first bytes of every bytes body before its size, a read of the body before the place.
3. **What a refused module answers.** Taken: `vfs.wrong_kind`, 126, with wasiverse's reason (decision 17). The other side keeps part 5's `vfs.internal`, which says vfs failed when the module did.
4. **Which entry runs a module.** Taken: `run_wasm_async`, as the plan and 225 give. The other side calls the built `run_wasm` with a blocking provider hop and its `cancel=` event, buildable today, with a second cancel path beside part 5's.
5. **Whether a stored module gets the door.** Taken: no (decision 10). The other side passes `allow_host_door` and part 13's tools to any compiled program.

## One line

`exec` of a stored bytes file that begins with the WebAssembly magic and carries the bit, bounded by a host budget `module_bytes` of 1 MiB, runs it once through `run_wasm_async` on a run place, every file call a verb as the caller and no door, and answers its status, the budget that ended it, or 126 with wasiverse's reason.
