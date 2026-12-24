# Code review: a relative path in an entry follows the tool's working directory (lane B1, round 2)

Scope: `git diff 279856b4..b0daffb8` in `the lane checkout` (branch `build/B1`, HEAD `b0daffb864c6da4cda44ccf6821dd07b4f787fe5`), four commits. Round 1 reviewed up to `2a3c2907`. The new commit is `b0daffb8`, "Join a sync tool's path arguments on its own thread before a batch's hop". The review reads the change against `agents/2026-12-17-a-relative-path-in-an-entry-follows-the-tools-working-directory/spec.md` and round 1's review. The builder's and fixer's reports were not read.

## Verdict

Lands. Round 1's one problem is fixed and pinned by a test that kills the reverted fix. Four of its five nits are answered; the fourth needed no change. A fresh read of the whole range found no new problem.

## Round 1's findings

| Finding | State | Evidence |
|---|---|---|
| Problem 1: in `ToolContext`, a batch of 256 or more relative models evaluated `path`, `if_vids`, `source` and `target` on the loop thread, after the hop | fixed | `tool_context.py:609-610` (write) and `:728`, `:751` (mkedge, rmedge) now join these arguments before `_joined_then`. The lambdas close over the joined values only. New test `test_a_sync_tools_relative_batch_reads_its_mappings_on_the_tools_thread` (`tests/base/test_tools.py:4686`). EXECUTED mutant: `if_vids=_join_vid_map(cwd, if_vids)` restored inside the lambda in a scratch copy (a scratch copy, import path confirmed to be the copy). The new test fails at `test_tools.py:4713`, and the other 11 selected tests pass. |
| Nit 1: dead `Path` clause in `relative_spelling` | fixed | The clause is dropped, and the docstring says the `startswith` check covers a `Path`. |
| Nit 2: the M2 answer named `offloaded_per_call` | fixed | The answer now says `call_offloaded` on `offload_pool()`, at the threshold `offloaded_per_call` holds, and that decision 12 says why `offloaded_per_call` itself is not used. This matches decision 12. |
| Nit 3: the edge stored `None` spellings for absolute ends | fixed | `edge.py:67-70` stores a spelling only for a relative end. The default is `None`, so behaviour is unchanged, and `edge.py` is at 100% coverage. |
| Nit 4: no test can pin the copy's cleared spelling | no change needed | Informational only. |
| Nit 5: the hop-count test did not say which hops it counts | fixed | A comment at `test_tools.py:4662` now says so. |

## Contract lens (whole range, re-read)

Decisions 1 to 12 are built as round 1's table records. Decision 12's thread clause ("the tool's worker thread for `ToolContext`, where the context already evaluates its joins and the caller's iterables") now holds on the hop path too. The only work that runs off the calling thread is the per-model join, and it runs on the offload pool. Every named test exists. The new test adds to them.

## Scale lens

No statements were added. The fix moves two bounded joins (`_join_opt_path`, and `_join_vid_map` over the caller's mapping) to the calling thread. This is where they ran before the range began, so no new work reaches the loop. For an async context the calling thread is the loop, exactly as for the string path today.

## Test lens

The new test kills the reverted `if_vids` fix (above). Hoisting `source` and `target` in the edge builders has no test that would fail without it. Both are pure string joins of single values, with no caller code and bounded work, so this is listed as a nit.

## Ownership, adversarial, security

Nothing new. The fix only reorders when arguments are evaluated. Rights are judged on the joined path as before. A caller's `Mapping` code now runs on the tool's thread for every batch size, which closes the one hostile-input path round 1 found.

## Nits

1. `tests/base/test_tools.py`: no test pins that a sync `mkedge`/`rmedge` joins `source`/`target` before the hop. Reverting that half of the fix would pass every test. The values are plain strings and run no caller code, so the risk is only that the code drifts from its own comment. A one-line mention in the write test's docstring, or a sibling edge case, would close it.

## Gates run (in the lane, through `vx`; the import path was checked to be the lane's `src/`)

- `ruff check src/ tests/`: All checks passed!
- `ruff format --check src/ tests/`: 606 files already formatted
- `ty check src/ tests/`: All checks passed!
- `pytest tests/base/test_tools.py tests/models/test_models.py -n 2`: 198 passed. Coverage: `tool_context.py` 100% and `edge.py` 100%. The `entry.py` lines reported missing (451, 455, 630, 676-730, 846-852, 930) are all outside the changed hunks, which are at lines 42, 91-103, 112-120, 182-184 and 206-215.
- `pytest tests/lint -n 1`: 57 passed

## Not checked

- The Postgres leg, because no SQL changed.
- The whole suite and `scripts/docs.sh check`, which are outside a round's remit.
