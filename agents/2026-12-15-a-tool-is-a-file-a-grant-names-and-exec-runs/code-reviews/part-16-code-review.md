# Code review of part 16, round 2: an edge may name a tool, and a walk reaches it

The review was given the part, the commit range and the first code review, and none of the change's own reports. The contract is [part 16](../part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md) with its two spec reviews and their answers. It is the second round; the first ended "Does not land yet" on one Medium finding, a walk's seed beneath the meta root refused at the wrong path, which `aea8730a` answers. The range is `54fdaa13..aea8730a` on the part's build branch (HEAD resolved to `aea8730ad7932d597fbb18f2a779c0f885067b43`), ten commits; the one new since round 1 is `aea8730a` "Refuse a walk's seed beneath the meta root at the path the caller sent" (4 files, +38 -7). The worktree was clean. Re-run: `ruff check`, `ruff format --check`, `ty check` (all zero); `tests/lint` (57 passed); `tests/base/test_tool_edges.py tests/mcp_servers/test_edges.py tests/models/test_models.py tests/storage/test_grants.py tests/base/test_root_layout.py` (248 passed); the kernel's other walk and routing files `tests/base/test_dispatch.py test_mount_listing.py test_trash_view.py test_mounts.py test_paths_in.py test_policies.py test_tools.py test_session_folder_leak.py tests/test_params.py tests/storage/test_protocol.py` (1,162 passed); two mutants and four probes, kept outside the repository. Not run: the Postgres leg (the new commit touches no storage, SQL or schema; round 1 ran it at `6f4e3263`), `scripts/ci.sh`, `scripts/docs.sh check`, the whole suite. EXECUTED means run; READ means read in the file; INFERRED means reasoning.

## Scope

- Round 1's nine commits, `a30cb4d4..6f4e3263`, reviewed in the first round.
- `aea8730a`: `src/vfs/base.py` `_walk` (a seed the face grammar refuses routes the whole call unproven and unmapped), `src/vfs/tool_edges.py` `shown_walk` (the reached set built once), two tests in `tests/base/test_tool_edges.py`, and decisions 2 and 7, the hop-statement test line and the first paragraph of the part.

## Round 1's findings

1. **Medium, a face's refusal of a seed beneath `/.vfs` reported at a face address: fixed.** `base.py:3363-3368` now returns `_route_single` unmapped as soon as any seed fails `_resolve_face_path`, which is how the walk answered before this part. EXECUTED: `traverse` from `/.vfs/bin/publish`, `/.vfs/mcp/s/tools/t`, `/.vfs/bin`, and from `("/bin/publish", "/.vfs/bin/publish")` answers `vfs.invalid` at the path sent, for the system, ann, ben and a caller with no name (`r2/probe_mixed.py`); none of these calls reaches the storage at all, so no rights question is asked, as decision 7 now says (`r2/probe_noask.py`, every storage coroutine spied, zero calls). A refused seed beside a valid one answers no node, so no unproven tool seed or unmapped anchor slips through. Pinned by `test_a_seed_beneath_the_meta_root_is_refused_at_the_path_sent`; mutant "restore the `break`" fails that test and only it (EXECUTED).
2. **Low, the kernel's strip of a measure untested: fixed.** `test_an_edge_to_a_bare_tool_loses_a_measure_the_storage_answered` hands `shown_walk` a graph whose edge carries `weight` and `distance` to an anchor the caller holds at `list`. Mutant "strip replaced by `pass`" (`tool_edges.py` `_edge_at_face`) fails that test and only it (EXECUTED).
3. **Low, decision 2's words for a trash end: fixed** in the text; decision 2 now says a trash end is refused in the trash view's own words, checked first. READ.
4. **Low, the hop-statement test line: fixed** in the text; it now says `held` adds and changes no statement, and the hop gains one predicate over `dev`. READ.

The nit on rebuilding the reached set once per proven seed is also fixed (`tool_edges.py:186`).

## Acceptance criteria against evidence

Unchanged from round 1 except decision 7, whose new sentence ("only what the storage answered is mapped ... the walk asks no rights question") is met, EXECUTED above. Decisions 1 to 3, 3a and 5 to 14 remain built and pinned; decision 4 is not built, as the Scope says (part 13 is not in this tree). The new commit changes no storage, so the three-engine rows round 1 ran stand.

## Findings, most severe first

No problem holds the change. Two Low findings, both new in this round and both in code round 1 already read, are listed as nits below with the evidence.

## Lenses

### Contract

Decision by decision as in round 1; the new commit's text changes to decisions 2 and 7 and the test line match the code (READ, EXECUTED). Found one gap round 1 did not reach (nit 1): decision 8's lone seed is added after the storage answers, so a `meet` from a tool with no anchor and a file answers both seeds at depth 0 without the storage's info "no path joins every seed", which the same walk answers once an anchor stands (`r2/probe_meet_info.py`).

### Scale

The fix returns before any proof or rights question, so it removes work for a refused call and adds none to an admitted one. `shown_walk` now builds the reached set once per walk instead of once per proven seed (seeds times nodes to seeds plus nodes). Nothing on a write or batch builder changed; the 10,000-edge test is untouched.

### Tests

Both new tests are counts and outcomes, no clocks, at the kernel layer where the behaviour lives. Both kill their mutants (above). `test_an_edge_to_a_bare_tool_loses_a_measure_the_storage_answered` reaches through `fs._tools()` and `fs._mounts`, private names of the kernel (nit 3).

### Ownership

No module moved; `base.py` gains three lines, `tool_edges.py` one. Unchanged from round 1.

### Adversarial

Mixed seeds (an invalid path beside a file, beside a tool; `/dev/x`, a relative path, `/.vfs/x`) across the system, a named caller with and without a grant and a caller with no name (`r2/probe_mixed.py`): every face refusal names the path sent, and no answer names `/.vfs`. Walks from a lone tool seed beside a file, a missing file and a shipped word, by `outbound`, `neighborhood` and `meet` (`r2/probe_lone.py`): all succeed with the tool at depth 0; the `meet` difference is nit 1, and the node order differs with an anchor and without (nit 2).

## Security

Guidance mode. The fix narrows: a refused seed now reaches neither the rights question nor the storage. `held` is unchanged and still kernel-only. Nit 2 is the one disclosure found: whether an anchor stands at a tool the caller may list (that is, whether any edge ever named it, since an anchor outlives its edges) shows in a walk's node order and in `meet`'s info. Low; no right is crossed.

## Nits

1. Low (contract). `src/vfs/tool_edges.py:188-201`, the lone seeds of `shown_walk`: a `meet` from `/bin/publish` with no anchor and `/docs/a.md` answers both at depth 0 with no error; with an anchor and no joining edge it answers the same nodes and the info `vfs.not_found` "no path joins every seed: 2 seeds in 2 components" (EXECUTED, `r2/probe_meet_info.py`). Fix text: for `meet`, when a lone seed is added and the seeds are not one group, add the same info with the seed count the caller sent; or say in decision 8 that a lone seed adds no meet info.
2. Low (security/contract, decision 11 "an anchor is shown by no verb"). The same walk from `("/bin/publish", "/docs/a.md")` answers `[/docs/a.md, /bin/publish]` with no anchor and `[/bin/publish, /docs/a.md]` once an anchor stands, because a lone seed is appended after the storage's nodes (`tool_edges.py:200`); with nit 1, a caller who may list a tool learns whether any edge ever named it. Fix text: put lone seeds in seed order among the depth-0 nodes, or write the order into decision 8.
3. `tests/base/test_tool_edges.py:645` calls `shown_walk(fs._tools(), fs._mounts[Path("/")], ...)`, private kernel names; acceptable for a unit pin of the kernel's own helper, but a small fixture that builds `Tools` and the root `Mount` would not tie the test to the kernel's attributes.
4. Carried from round 1, unchanged: `catalogue.tool_rungs` is a public alias of `_ask_rungs`; `catalogue.tool_node` and `directory.tool_leaf_node` repeat the same row-to-`Node` build; `held_seams` filters the constant shipped seams through the live catalogue.

## Standards checks

- Imports at the top: READ, clean (the test's new `from vfs.models import EdgeRow, Node` is at the top).
- Comments at most two lines, no part numbers: READ, clean (`base.py:3365`, one line); `tests/lint` 57 passed.
- `ruff check`, `ruff format --check`, `ty check` at zero: EXECUTED.
- Commit subject in words, body says what, why and how tested, attribution lines present: READ.

## Disposition

Awaits the author.

## Verdict

Lands: round 1's Medium is fixed at its root (a seed the face refuses never reaches the proof, the storage or the mapping) and pinned by a test that kills its mutant; its three Lows are fixed; the whole change re-read finds two Low gaps in how a lone tool seed is added to a walk (no `meet` info, an order that tells an anchor stands), listed as nits.
