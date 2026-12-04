# Spec review: The derived verbs are pinned to their definitions by oracles

Reviewed: [the spec](../spec.md), at `dev` `bd9bc4d1`, the draft of 2026-11-25 whose SHA-256 begins `5123cd8d629b`, in a light form of the spec-review procedure. Read with it: [the review template](../../templates/review.md), `AGENTS.md`, `context/standards/testing.md`, `tests/storage/test_conformance.py`, `tests/support/cursor_contract.py`, `tests/support/vid_contract.py`, `tests/support/grant_worlds.py`, `tests/storage/database/test_rights.py:90-135`, `src/vfs/storage/backends/database/listings.py:80-440`, `src/vfs/storage/backends/database/writes.py:281-320` and `:1430-1465`, `src/vfs/storage/protocol.py:137-230`, and `tests/lint/`. Not read: any summary of the spec or account of how it was written. Probes run: none beyond `git` and `grep` over the tree; the parity tests the amended spec names are its probe, and their results are recorded under the Disposition. The box was 25 minutes. Not reached: unit 179-1, 179-10 and 169-1 were not re-read; the Postgres collation was not probed before the build.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## What is already built

1. No oracle of a derived verb exists: `tests/support/oracles/` holds eleven modules and no `derived` (EXECUTED, `ls`). No `DerivedContract`, no `tests/support/derived_contract.py`, no `tests/support/contract/` package (EXECUTED). "Partly built" in the ranked backlog's row 96 is the `not_empty` clause and the vid series, which the spec cites as built.
2. The vid series is merged on `dev` (READ: `f115f05a` merges the seven vid and kernel-store landings); `VidContract` is mixed into the three conformance classes (READ: `tests/storage/test_conformance.py:66`, `:103`, `:183`).

## Decisions, one line each

1. Decision 1 (oracle module): holds, on AGENTS.md's placement of oracles and `tests/test_oracles.py` (READ).
2. Decision 2 (`tree` as `ls` repeated): holds, on `tree_rows`'s docstring (`listings.py:160`, READ) and the `ls` road rule (`:90-93`, READ).
3. Decisions 3 and 4 (whole comparison, drained at `limit`): hold; the populated mask is a field of `Observation` (`src/vfs/models/entry.py:487`, READ), so `model_dump` carries it (INFERRED).
4. Decisions 5 to 9 (`edit`): hold as text against `dev` now that the vid series is merged; every cited line moved (finding M1). Cut to a draft by finding M3.
5. Decision 10 (mixin): holds; unit 179-1 has not landed, so its conditional branch does not apply (READ: no `tests/support/contract/`).
6. Decision 11 (seeded test): does not hold as written; its own record says its seed draws no road past the bound, so the rule it applies is untested there (finding M2).
7. Decision 14 (the depth-bound rule): holds; the paged push-down draws roads through `_roads_among`, which reads the same bounded subtree statement (`listings.py:365-392`, READ), so the difference is the same whole and paged (INFERRED).
8. Decisions 12, 13, 15 and 16: hold; decision 13's mutation list gains mutations of the storage itself.

## Acceptance criteria, countable as written

1. Each test of Tests names its file, its class and its parametrization, and counts rows or paths; none names a clock (READ).

## Findings

- **M1. Every citation into the vid branch and many line numbers have drifted.** The spec cites `origin/edit-requires-a-vid` for shapes now on `dev`, `src/vfs/base.py:847`, `:884`, `:1077`, `:1091-1092` (now `:865`, `:902`, `:1114`, `:1131`), `protocol.py:161-181` (now `:167-187`), `envelope.py:367` (now `:386`), `storage_contract.py:862-868` (now `:870-875`), `test_trash.py:233-235` (now `:237`), `listings.py:88-92`, `:155`, `:190`, `:205-213` (now `:90-93`, `:160`, `:420`, `:205-218`), `writes.py:280`, `:1169`, `:1384-1414` (now `:281`, `:1217`, `:1460-1461`), and `MODULE_LINE_BASELINE` for `base.py` at 3,090 (now 3,222, `tests/lint/allowlist.py:27`). All READ. Closes when every citation is at `bd9bc4d1`.
- **M2. The seeded test is green by its seed alone.** Decision 11 records that `random.Random(181)` at its three depth pairs draws no road past the bound, so the rule it applies is never exercised there. Closes when the test asks a depth of 1 as well, counts what the rule drops, and asserts it drops something.
- **M3. Two landings in one spec, for a time box that holds one.** The `tree` half needs nothing unbuilt; the `edit` half has eighteen parametrized rows, two difference tests and a rival test. Closes when the spec is cut to the `tree` landing, whole on its own, and the `edit` half is a draft of its own.
- **L1. Choices to confirm is an open list.** Each choice has a side taken. Fix: rule each, recording the side not taken, and note that choice 2's "after the vid landing" is now.
- **L2. Decision 13's mutations are all of the oracle.** A parity test that only an oracle mutation turns red does not show that it sees the storage. Fix: add mutations of the storage's own `tree` answer, applied to a backed-up copy of `listings.py`.

## Premortem

1. The rule of decision 14 hides a real leak: guarded by the assertion that the rule drops nothing at `max_depth=None`, and by the named test that pins exactly which row it drops (INFERRED). Checked and found clean.
2. Postgres sorts `é` or `-` other than Python's code-point order: the Postgres leg runs every row (INFERRED). Checked by the build, below.
3. The seed draws no road past the bound: finding M2.

## Disposition

1. M1: fixed: the spec cites `dev` at `bd9bc4d1` throughout and names the vid series as merged.
2. M2: fixed: decision 5 asks `(1, None)` beside the earlier three pairs, counts 48 comparisons, and asserts the rule dropped a row; `TREE_WORLD_SEED` is chosen so that it does.
3. M3: fixed: the spec is cut to the `tree` landing; the `edit` half is [its own draft](../../2026-12-04-the-edit-verb-is-pinned-to-its-definition-by-an-oracle/spec.md).
4. L1: fixed: Choices to confirm reads "none" and lists each ruled choice with the side not taken; choice 2 says the vid series has merged.
5. L2: fixed: decision 8 lists mutations of `tree_rows` beside those of the oracle.

## Verdict

Not yet: M1, M2 and M3 are open in the draft as written.

2026-12-04, re-read on the amended draft in the same commit as this file: Fit to build. Each Disposition line is READ, confirmed against the amended spec.

2026-12-04, after the build: the tests of the amended spec pass on the memory, SQLite-file and Postgres 19 legs, each turned red by at least one mutation of `tree_rows` or of the oracle, and no difference beyond decision 6 was found (EXECUTED); the standing verdict is Fit to build.
