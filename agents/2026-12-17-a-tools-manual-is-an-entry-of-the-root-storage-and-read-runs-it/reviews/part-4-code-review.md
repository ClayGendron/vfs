# Code review of part 4 (`/bin` is a directory of the root storage and `exec` runs an entry by its mark), round 3

Range: `13fbe93f..898b3194` (HEAD `898b3194fdf635b08f2e68796670b6be316d52b9`, "Cover the gate's refusal of exec beneath /bin on a root that answers no stat"). Round 2 reviewed up to `59dee664`. The seven commits after it (`f0457acb`, `c1a70f0e`, `e9c47d88`, `bc1fcbc0`, `9fb20b04`, `637465d1`, `898b3194`) answer that review. The worktree is clean.

## Verdict

Lands. All four of round 2's problems are fixed, and each fix is held by a test that fails without it. Every file of lesson 4's set is green at HEAD, which is not a `WIP:` commit. The linters and `tests/lint` are at zero. The Postgres leg of the race file and the 10,000-tool test passes. Every changed line of `base.py` and `catalogue.py` in the fix commits is covered. Four nits remain; none holds the change.

## What was run

- `uv run ruff check src/ tests/`: All checks passed. `uv run ruff format --check src/ tests/`: 611 files already formatted. `uv run ty check src/ tests/`: All checks passed. `uv run python -c "import vfs; print(vfs.__file__)"` prints the reviewed tree's `src/`.
- `uv run pytest tests/lint -n 1`: 57 passed.
- `uv run pytest tests/base/test_tools.py tests/base/test_bin_entries.py tests/documentation tests/test_package.py tests/scripts/test_docs_export.py tests/test_tools.py tests/test_bin_words.py tests/base/test_tool_edges.py -n 2 --cov=vfs --cov-report=term-missing`: **299 passed**. `catalogue.py` is at 100%. No line of `base.py` in the changed regions (`remove_tool`, `_exec_core`'s `/bin` branch, `_bin_entry`, `_tools_ready`, `_store_tools`, `close`, the constructor) is in the Missing column.
- `uv run pytest tests/base tests/shell tests/mcp tests/mcp_servers tests/test_sync.py tests/test_manual_search.py --deselect tests/base/test_tools.py --deselect tests/base/test_bin_entries.py -n 2`: **5798 passed** in 15:15, with 442 writes of tools' entries.
- Postgres 16: `VFS_TEST_POSTGRES_URL=... uv run pytest tests/storage/database/test_bin_entries_race.py tests/base/test_tools.py tests/base/test_bin_entries.py -m postgres -n 1`: 2 passed.
- Round 2's probes, rerun at HEAD:
  - `probe_race2.py`: `stat /bin/shout` after `remove_tool` returned answers not found (was: found).
  - `probe_stat_policy.py`: the policy sees `[('exec', '/bin/shout')]` alone; a policy that denies `stat` no longer refuses the tool.
  - `probe_126_policy.py`: 126 with the policy having seen nothing.
- Mutations, each in a scratch copy of the tree:
  - `mutA`: `_bin_entry` goes back to the public `self.stat(...)`. `test_exec_beneath_bin_asks_no_policy_of_its_judgement_and_logs_no_call_of_it` fails.
  - `mutB`: `_store_tools` plans with an empty `leaving`. `test_a_start_begun_during_a_removals_delete_writes_no_removed_entry_back` fails.

## Round 2's problems, one by one

1. **`tests/base/test_tools.py` was red (17 failures).** Fixed. All 82 pass, at a commit that is not `WIP:`.
   - The restatement was read hunk by hunk. Each removed section pinned something only the router did: the `rungs_at` slices and their failures, `CATALOGUE_SLICE` paging, the seam's length limit on a grant, the shadowed rows at `/bin`, a storage with grants and no `rungs_at`. The part's "What the build found" names each one.
   - The 10,000-tool test now counts work on the stored rows. The start does one `stored_tools` read of 10,112 paths. It sends fewer than 100 writes and fewer than 500 statements. An unpaged `ls /bin` sends fewer than 20 statements, and a page fewer than 30. A second process starts warm, with one read and no write. It passes on SQLite and on Postgres.
   - `callable_by` keeps its fail-closed test for an incomplete `rungs_at` answer.
2. **`exec` asked policies about a public `stat` and logged it.** Fixed (`src/vfs/base.py:4177-4215`).
   - `_bin_entry` now asks the storage's `stat` through `_gate_entry` and `_dispatch_read`. That path consults no policy and writes no call row. It still resolves the caller through `caller_for` in `_call_storage`, takes a hop, and applies `shown_rights`.
   - A named `exec` beneath `/bin` from inside a policy consultation is refused before the read (`:4040-4045`).
   - Held by `test_exec_beneath_bin_asks_no_policy_of_its_judgement_and_logs_no_call_of_it`. That test covers the run, the 126 answer, the policies and the call log. Mutation `mutA` shows the test holds the fix. `test_nested_calls_are_judged_logged_with_parent_and_carry_via` passes as written.
   - Decisions 10 and 11 stand as ruled.
3. **`remove_tool` brought back an entry when a start began during its delete.** Fixed (`:1718-1733`, `:6503-6537`, `catalogue.differing`).
   - The removal holds the name in `_tools_removing` and waits on every running start. A start leaves out any name that is leaving or that the current catalogue no longer holds. A start that leaves a name out does not mark its catalogue stored.
   - Tracing the order: a start that planned before the name was held is in `_tools_running` and is waited on before the delete. A start that plans after it skips the name. The delete and the catalogue swap have no `await` between them, so no start plans in that gap.
   - Held by the new test in round 2's probe shape. Mutation `mutB` shows the test holds the fix.
   - `close()` now cancels every running start, not just the last one recorded.
4. **Pages and docstrings said `/bin` is a view.** Fixed.
   - The glossary's View, Reserved name, Manual and Tool entries name four views and say a tool's manual is a stored file.
   - Also fixed: `python-api/tools.md:3`, `the-root-of-a-file-system.md:38`, and the docstrings of `paths.view_name` and `face_address`, `models/edge.py`, `results/grants.py` and `storage/protocol.py`.
   - `grep -rn "/\.vfs/bin\|bin view\|served by the router" documentation src/vfs` now finds only the `/mcp` line, which is true until part 5.
   - `tests/scripts/test_docs_export.py` and `tests/documentation` pass.

## Contract lens: the whole change

The decision table of round 2 stands, with its three open rows now closed:

- **Decision 8** (`remove_tool`) holds against a start in flight and against one begun during the delete.
- **Decision 10** (`exec` selects by the mark) is judged by the storage's `stat` under the exec's own call.
- **Decision 11** (126) asks no policy.

Decision 19's restatement is done in every file of lesson 4's set. Decision 13 is built differently, as round 2 found and the part records. The named tests of round 1 exist. Two more were added: the gate's `unsupported` refusal for a root that answers no `stat`, and the removal race.

## Scale, ownership and adversarial

- **Scale.** The new `leaving` set is built from the catalogue's names once per start, and `differing` skips each name in it. The work is linear in the catalogue, and nothing grows on any statement.
- **Starts during a removal.** While a removal is in progress, a start that left the name out does not mark its catalogue stored, so the next call that can see `/bin` starts again and reads every stored entry once more. A removal is short and done by the host, and only one start runs at a time per catalogue, so this cost is bounded.
- **Callers.** Each kind of caller was checked through the tests run:
  - anonymous: `unauthenticated` at a hidden tool, and `not_found` (127) at an absent name beneath a `list` posture, where the names are visible;
  - the system actor;
  - a named caller with a grant and one without;
  - a named caller inside a policy consultation: `invalid`, with no statement sent.
- **Hostile input.** No new path or name parsing was added, so there is no new surface for it.

## Problems

None.

## Nits

- `tests/base/test_tools.py:1698`, in `test_exec_offload_thresholds_and_worker_places`: `monkeypatch.setattr(catalogue_module, "call_offloaded", _spy_call_offloaded, raising=False)` patches a name the catalogue no longer has. The spy never runs. The comment's "should it ever return there" is speculative. Removing the line, and `_spy_call_offloaded` if nothing else uses it, says what the test checks.
- Two answers at `/bin` got worse when `/bin` became a stored directory. Each is the storage's behaviour at any path, and each is drafted as its own spec under `agents/2026-12-18-*`:
  - A scoped `search` at a hidden tool sends one statement more than at an absent name. Before, the router made the two counts equal.
  - `columns` given as a list or a tuple raise `TypeError` at `/bin`. Before, the router took them.
  - Both drafts are right to name these as faults of the storage. The first is a small leak of whether a file exists, to a caller who can time the database.
- On a root built with `deny_ops=("exec",)`, `exec` beneath `/bin` now reads the path before it refuses. So an absent name answers 127 `not_found`, and a registered one answers 126 `unsupported`. Before, every name answered 126 with no read. The part records the order for `exec_takes_input` but not this one. A line in "What the build found" would make it plain.
- `remove_tool`'s docstring now states that its wait has no bound, which answers round 2's nit.

## Refutation of the findings

- The nits rest on lines read in the diff and on the drafts' own probes. None of them changes a verb result for an allowed caller.
- Each fix of round 2 was checked two ways: by a probe of round 2 rerun at HEAD, and by a mutation that removes the fix and turns its test red.

## Security lens

- A policy can now deny `stat` at `/bin` without denying `exec`. A policy that audits `exec` sees one step per run.
- A removed tool stays removed in this process across a start that races the removal. Another process that still registers the tool writes it back, which is by design: each process stores its own catalogue.
- A named caller is still refused a write beneath `/bin`, and an anonymous `exec` of an unreadable tool answers `unauthenticated`.
- The search-count difference above is the one new observable. It is drafted, it is small, and it is the storage's at every path.

## Not checked

- The whole suite outside lesson 4's set, and `scripts/ci.sh` and `scripts/docs.sh check`.
- The Postgres leg of storage contract files other than `test_bin_entries_race.py`. This round's fix commits touch no storage or SQL.
- Coverage of `tool_edges.py`, `manual_search.py`, `paths.py` and `views.py` over the full set. The fix commits change only docstrings in `paths.py`, and leave the other three unchanged.
