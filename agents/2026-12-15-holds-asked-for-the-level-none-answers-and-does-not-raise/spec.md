# `holds` asked for the level `none` answers, and does not raise

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed, and nothing is built. It serves no story of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md); it records a fault found by [the review of part 3](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan-reviews/part-3-plan-review.md) of the tool spec, finding M3, which that part does not fix. It rests on the rights question as built on `dev`.

## The outcome wanted

A storage asked `holds(path, level="none")` answers a successful `Outcome` for every caller and every path. Today the call raises `KeyError`, which is neither an answer nor a refusal.

## Builds on

- **`SupportsHolds.holds`**, built on `dev`: one caller, one level, one path, with `level: Rung` (`src/vfs/storage/protocol.py:676-698`).
- **`Rung`**, built on `dev`: six values, of which `none` is the lowest (`src/vfs/ops.py:324`).
- **The compiled rights**, built on `dev`: `Resolution` holds one `Rights` for each of the five grantable rungs (`src/vfs/storage/backends/database/rights.py:207-229`; `GRANTABLE_LEVELS`, `src/vfs/storage/grants.py:79`).

## What the code does today

Run on 2026-12-15 on the root storage of the default file system, after one write.

- **`holds` at `none` raises for every caller.** `holds(path=Path("/x"), level="none", authority=...)` raised `KeyError: 'none'` for the system, for a named caller and for a caller with no name.
- **The raise is in the last step.** The caller is resolved and the posture rows are read, and then `grant_refusal` asks `gate.resolution.at(gate.needs.primary)` (`rights.py:1017`), which indexes a mapping that has no entry for `none` (`rights.py:229`).
- **The type admits the value.** `holds` declares `level: Rung`, and `none` is a `Rung`. A type checker accepts the call.
- **No code in `src/` asks it.** The one call of a storage's `holds` asks for `read_write` (`src/vfs/mounts.py:409`).

## The problem

A public method of a storage protocol raises on a value its own signature admits. AGENTS.md, "Code smells": bad input becomes a classified `Result`, never an exception. Nothing reaches the fault today. Part 3 of the tool spec adds `rungs_at`, whose agreement with `holds` is stated for the five grantable rungs because of it, and a consumer that compares the two at all six rungs would meet the raise.

## Decisions

1. **`holds` at `none` succeeds for every caller at every path.** Reason: `none` is the bottom of the ladder, and every rung is at or above it (`LEVEL_RANK`, `src/vfs/storage/grants.py:85`). It is also the answer that agrees with `rungs_at`: `holds(path, level)` succeeds exactly when the rung held is at or above `level`, and every rung held is at or above `none`.
2. **It is answered before any read of rights.** `held` returns the successful `Outcome` when `level` is `none`, before the caller is resolved (`src/vfs/storage/backends/database/rights_reads.py:51-62`). A storage that is not ready still answers its own refusal, since that check runs first in `_execute_as` (`backend.py:1760-1761`). Reason: the answer depends on no stored fact, and a caller whose groups cannot be resolved is still at or above `none`.
3. **`Resolution.at` is left as it is.** It keeps raising for a rung it was not compiled for. Reason: it is internal, and every other caller passes a grantable rung by construction; a fallback there would hide a wrong rung elsewhere.
4. **The docstring of `SupportsHolds` gains one sentence**: asked for `none`, the answer is always a success.

## Left as it is

- `grant_refusal`, its signature and its three refusals.
- The test doubles that implement `holds` (`tests/support/base_doubles.py:234`, `tests/base/test_mount_authority.py:264`, `:284`). They answer whatever they are built to answer.

## Tests

Written first and seen failing.

- `GrantsContract::test_holds_at_none_succeeds_for_every_caller`, in `tests/support/grants_contract.py`: for the system, a named caller, a caller with no name and a caller acting for two subjects, at a stored path, an absent path and a path beneath a posture of `none`, `holds(path, "none")` succeeds with no error. It runs on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set.
- `tests/storage/database/test_rights.py::test_holds_at_none_reads_nothing`: with a statement listener attached after a warm call, `holds(path, "none")` issues no statement that reads the principal, relabel or grant tables.

## Scope

In: `src/vfs/storage/backends/database/rights_reads.py` (`held`), `src/vfs/storage/protocol.py` (one sentence), and the two tests.

Out: `rungs_at`, which is part 3 of the tool spec. Once this is built, that part's agreement test may ask all six rungs.

## Not checked

- No test was run and nothing was built.
- The Postgres leg was not run; the raise is in Python and does not depend on the engine.
- Whether a third party's storage answers `holds` at `none` is not known.

## Choices to confirm

1. **Success, or a refusal.** The side taken: success, since every caller is at or above `none`. The other side refuses with `vfs.invalid`, "level must be one of" the five grantable rungs, as `grant` does for a level it cannot grant (`rights.py:1009-1011`). Success is taken because `holds` asks what is held, not what may be granted, and because it keeps one rule for all six rungs.

## One line

`holds` asked whether a caller holds `none` answers yes, with no read, where today it raises `KeyError`.
