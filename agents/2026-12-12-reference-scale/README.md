# Does vfs hold at the reference scale?

**READ** · The 2026-12-12 brief asks for evidence on index maintenance, visibility and a mixed workload. The reference is [AGENTS.md](../../AGENTS.md), ten million files, a hundred million chunks, one thousand people, PostgreSQL on the server and SQLite locally. The briefs describe `85936954`.

**EXECUTED** · The scratch checkout started on `dev` at `e1a5c77ff1d25def1517b4d40378d5058a9a2d26`, one commit later. The newer commit includes policy changes. All experiments belong to this directory. No shipping code changes.

## Evidence rules

**READ** · EXECUTED reports a run, READ a cited source and INFERRED a deduction, design or projection. A section label applies through its tables unless another label intervenes. A synthetic fixture or isolated kernel establishes only the work it executes. Durations belong to the research record. Regression checks compare operations or answers.

## Decisions under test

1. **READ** · Can refresh follow the changed files and keep reads stable while the full pass stays bounded, restartable and equivalent to a clean index? Measure both engines, include a ten-chunk embedding workload and price visibility maintenance.
2. **READ** · Do hidden rows affect the answer or its cost? Compare two stores, five verbs, four fractions and a fixed visible set. Measure iterative recall against exact neighbors, including selective filters.
3. **READ** · Can calls proceed beside a real bulk writer? Trace a named write, challenge the locks directly, vary contention and measure foreground traffic alongside batches on a million-row store.
