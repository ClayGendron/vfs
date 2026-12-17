# The engine's worker pool is sized by the host

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a finding of the code review of the scale performance changes (`reviews/2026-12-16-code-review.md` and `reviews/2026-12-17-code-review-repair-of-the-first-change.md`, "Left as questions", in the work directory `agents/2026-12-16-google-drive-scale-performance/` on the open branch `perf/google-drive-scale-performance` at `8ec2fb58`), which recorded it and did not act on it.

## The outcome wanted

A host states how many threads the Rust engine may use, and the engine uses no more. With nothing stated, the engine leaves room for the calls that are being served beside it.

How it is seen: a full index pass on a machine of N cores, run beside reads, uses at most the stated number of engine threads, counted by the engine and asserted by a test.

## What the code does today

READ on the branch above; the Rust is the same on `dev` unless noted under Not checked.

- The engine's parallel kernels (`hashing.rs`, `postings.rs`, `chunk.rs`, `lexical.rs`, `vectors.rs`, `diff.rs`, `links.rs`, `imports.rs` under `crates/vfs-core/src`) run on Rayon's global pool. Nothing in `crates/` or `src/vfs` sizes that pool: there is no `build_global` call and no reading of an environment variable. Rayon's default is one thread per core.
- Three kernels build a pool of their own with a thread count passed in (`verify.rs:542`, `glob.rs:747`, `deadline.rs:196`).
- The review's finding, executed on a machine of 4 cores: the index build takes every core.

## The problem

The reference deployment runs a partial index pass every 15 minutes in working hours and a full rebuild once a day, beside about 20 verb calls a second at peak. All of them share the host process's cores. A pass that takes every core for its length makes every read beside it wait for a core, and three calls in four are reads an agent is waiting on. On a container limited to fewer cores than the machine has, a pool sized by the machine also oversubscribes.

## Decisions

1. **The pool is sized once, at first use, from one host setting.** The setting is a number of threads. Reason: one global pool is what the kernels already share; sizing it is a few lines, and a second pool is a new mechanism.
2. **The default leaves one core.** With nothing stated the pool is the cores available to the process less one, and never less than one. The cores available are read from the process's affinity or its container limit where the platform reports one, not from the machine. Reason: the event loop that serves reads needs a core while a pass runs.
3. **The three kernels with pools of their own take their count from the same setting**, unless the reading of decision 4 shows a reason they differ.
4. **Every parallel entry point is listed before the change.** For each: which pool it runs on, what calls it (an index pass, a verb call, a batch), and whether a verb call can run a parallel kernel at all. Reason: if a read verb fans out on the shared pool, a pass and the reads contend inside the pool as well, and the default of decision 2 is not enough.

## Tests

Written first, each seen failing:

- A counted test: with the setting at 2, a full index pass over a corpus large enough to fan out reports at most 2 engine threads used. The count comes from the engine, never from a clock or from CPU time.
- A test that the default on a process limited to 2 cores is 1.

## Scope

In: `crates/vfs-core` pool construction, the `vfs/native.py` seam, one host setting and its docstring. Out: moving a pass to another process; the Python offload pool, which is sized separately.

## Not checked

- Whether `dev` at `29591618` differs from the branch in which kernels are parallel.
- Whether any read verb's kernel fans out on the global pool.
- What a pass costs the reads beside it: no count of calls delayed was taken; the review recorded only that every core was used.

## Choices to confirm

- **The default.** Taken: cores less one. The other options are every core, as today, and half the cores. Cores less one is additive (a host setting overrides it) and is the smallest departure from today that leaves the event loop a core.

## One line

The Rust engine's pool takes every core of the machine during an index pass; size it once from a host setting, and by default leave one core for the calls being served.
