# Code review of part 15, round 2: `search` ranks a tool's manual beside a file, by its words and by its vectors

The review was made on 2026-12-17 on the part's build branch, given the part, the commit range and the first code review. It is the second round; the first ended "Does not land yet" on four Medium findings and one Low, each answered by `1ff17d5a`. Range `31e12feb..1ff17d5a` (HEAD resolved to `1ff17d5ad985271d349403c4cf7a4e856a5aa3d6`), seven commits; the commit new since round 1 is `1ff17d5a` "Answer a failed rights question at /mcp as /bin does, and end a cancelled search's query embedding" (7 files, +278 -41). The tree was clean at the tip. None of the change's own reports was read before the verdict. EXECUTED means run here; READ means read in the file; INFERRED means reasoning.

Gates re-run (EXECUTED): `ruff check src/ tests/` All checks passed; `ruff format --check src/ tests/` 603 files already formatted; `ty check src/ tests/` All checks passed; `tests/lint` 57 passed; `tests/base/test_tool_search.py tests/mcp_servers/test_search.py tests/test_manual_search.py tests/mcp_servers/test_directory.py tests/shell/test_programs.py -m "not slow"` 541 passed; the Postgres leg of `tests/base/test_tool_search.py` and `tests/mcp_servers/test_search.py`, 1 passed (the 10,000-tool rights test). `scripts/ci.sh` and `scripts/docs.sh check` were not run on the build branch, so neither coverage at 100% nor the documentation fences were checked here. Probes and mutants were kept outside the repository.

## Round 1's findings

1. `/mcp` let a raising rights question escape the search. Fixed. `src/vfs/mcp_servers/fanout.py:215-217` now classifies any `Exception` as `unavailable` at `/mcp`, as `/bin` does. `test_a_failed_rights_question_is_the_heads_failure_at_mcp` runs `/mcp`, `/mcp/maps` and one tool's path scoped (an error each) and the unscoped search (the file with one warning). Mutant "`except Exception` narrowed to `ZeroDivisionError`" fails that test (EXECUTED). See nit 1 about how wide the new `try` is.
2. The query's embedding outlived a cancelled search. Fixed. `QueryVector.get` (`src/vfs/manual_search.py:468-478`) counts its waiters and cancels the provider call once none waits. `test_a_cancelled_search_leaves_no_query_embedding_running` (through the file system) and `test_a_query_vector_is_cancelled_once_no_head_waits_on_it` (unit) pin it. Mutant "no cancel in the `finally`" fails both (EXECUTED). Probe `probes/probe_close.py`: `close()` during a search that is still running leaves that search and its query task alive until the provider answers or the 10 s wall passes, and the search then answers. That is the search's own lifetime, as for any verb in flight at `close()`, and is not a defect of this part.
3. The anonymous directory rule at `/mcp` was unpinned. Fixed. The test now sets a posture of `list` on the tools directory and of `read` on the leaf, checks the leaf is readable, and asserts the leaf absent unscoped and at `/mcp`. Mutant "`_shown` removed" fails it (EXECUTED).
4. Decision 14's cross-caller bound was untested through the file system. Fixed. `test_a_per_caller_servers_vectors_are_bounded_across_its_callers` uses a per-caller server with `CountingStore`, two callers who each exec, a limit lowered to 5, and a second server with `embed=False`. It asserts the bound across both callers (4, then 5, then 5), the floor across callers (`act`, described differently for each caller, is sent once), no pruning of one caller's vectors by the other's search, and that nothing of the `embed=False` server is sent. Mutants "no floor", "per-caller vectors pruned" each fail it (EXECUTED). The unit test now also pins the held-back count per snapshot (mutant "log whenever skipped" fails it). The part's "a description that changes at each of three walks inside the floor" is covered by the floor at the unit level and across two callers here; the three-walk form is not written out, which is accepted.
5. The walk was started by searches that ranked nothing of the server. Fixed. `owner.maybe_refresh()` is now called only for servers with a hit (`fanout.py:239-244`), which is decision 20 as written. `test_a_search_that_ranks_no_tool_of_a_server_starts_no_walk` pins it; mutant "refresh every candidate" fails it and the earlier walk test (EXECUTED).

Round 1's nits: the backoff now resets per successful batch (`manual_search.py:384`, test `test_a_batch_that_succeeds_resets_the_providers_wait`, mutant fails it); a raising `estimate_tokens` is a failed run (`test_a_provider_whose_estimate_raises_waits_as_a_failed_batch`); the held-back count lives on the snapshot's `IndexCell`, and decision 14's "Built:" says so; `SEARCH_WALL_HINT` is defined once in `vfs.manual_search`. Not addressed: the slow tests' cost, a server past the bound walking `pending` at every search, and the unexecuted documentation fence; all remain nits.

## The whole change again

Contract: decisions 1 to 21 with 1a and 19a read again against the tip; the ledger of round 1 holds, with decisions 5, 14, 15 and 20 now met as stated above. The part's first paragraph names what is built and where. Scale: the fix adds no statement, no lock, nothing per write or per index pass; `pending` takes one more argument; the refresh loop runs over the servers with a hit, at most the servers searched. Tests: eight mutants of the fixed code, each caught (table below). Ownership: the hint moved to the module both heads already import; the two heads' failure handling now agrees. Adversarial: cancellation, a raising question, an anonymous caller at a directory posture, two callers of one per-caller server, a raising estimate. Security: no peer text reaches a log (the bound test asserts it); a search opens no connection.

| Mutant | Tests that fail |
|---|---|
| `/mcp` catches no raised question | `test_a_failed_rights_question_is_the_heads_failure_at_mcp` |
| `_shown` removed | `test_an_anonymous_caller_is_shown_a_servers_tools_by_its_directories` |
| refresh every candidate server | `test_a_search_starts_a_due_walk_and_does_not_wait`, `test_a_search_that_ranks_no_tool_of_a_server_starts_no_walk` |
| per-caller server's vectors pruned per caller | `test_a_per_caller_servers_vectors_are_bounded_across_its_callers` |
| no floor | `test_a_peers_manual_is_bounded_in_what_is_embedded`, the per-caller test |
| WARNING whenever any text is held back | `test_a_peers_manual_is_bounded_in_what_is_embedded` |
| query task not cancelled | `test_a_cancelled_search_leaves_no_query_embedding_running`, `test_a_query_vector_is_cancelled_once_no_head_waits_on_it` |
| backoff reset only after a whole run | `test_a_batch_that_succeeds_resets_the_providers_wait` |

## Findings

None that hold the change.

## Verdict

Lands. Each of round 1's five problems is fixed, and each fix is pinned by a test that fails when the fix is reverted. The gates touched by the change are green on SQLite and on the Postgres leg. The whole gate (`scripts/ci.sh`, coverage, `scripts/docs.sh check`) was not run here and is run on the merged tree.

Nits, which do not hold the change:

1. `src/vfs/mcp_servers/fanout.py:188-217`: the new `except Exception` covers the whole `try`, which holds `_validate_search_roots`, `_search_candidates` and the filters' `judge_in_hand` hop as well as `ask_mcp_rungs`. A fault in any of those (a bug, a broken process pool) is now answered as "the rights question failed: X", a warning on every unscoped search, where `/bin` catches only around `_ask_rungs` (`catalogue.py:705-710`). Narrowing the `except Exception` to the rights questions would keep code faults loud and the detail true.
2. `QueryVector.get` (`manual_search.py:468`): a `get` that arrives after `task.cancel()` and before the task has finished cancelling awaits a cancelling task and receives `CancelledError` though its own head was not cancelled. Not reachable today: both heads of one search run in one `gather`, so neither is cancelled alone (READ, `base.py` `_grep_dispatches`, `listing.gather_settled`).
3. Round 1's nits on the slow tests' 10,000 `add_tool` compilations, a server past `MCP_EMBED_MANUALS` running `pending` over every tool at each search, and the documentation fence not executed here, stand.
