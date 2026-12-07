# Code review 2 of Every keyed verb takes the same request key, and the router checks each mount before dispatch

A second reading, narrow, made apart from the writing of the change and given no account of how it was built. The contract is [the spec](../spec.md); the first read is [the code review](2026-12-06-code-review.md), at does not land yet over H1 (the face wrappers' forwarding of the key pinned on 6 of 44 verb-and-face pairs) with one Low, L1. The revision under review is `d17456e6..b10a5d3a`, one commit, `b10a5d3a The keyed-forms dispatch test runs on all four faces, so a wrapper that drops the request key fails it`, touching `tests/base/test_dispatch.py` (+49 −21) and the spec's new "As built" section (+6). The whole change stays `a8861e6e...b10a5d3a`; code the revision did not touch is not read again. EXECUTED means run; READ means the file cited was read; INFERRED means reasoned.

## Scope and method

- Three questions, in order: whether the forwarding of the key is now pinned on all 44 pairs, shown by mutants and not by reading the test; whether the revision's own diff broke or weakened anything; whether L1's stated reason for keeping the keyword is true.
- Every mutant was written by hand into `src/vfs/session.py`, `src/vfs/sync_session.py`, `src/vfs/sync.py` or `src/vfs/base.py` after the four files were copied to the session scratchpad (`review2_rk/bak/`), and each file was restored from that copy, never from git. `git status --porcelain` was empty after each restore and at the end.
- Mutants were grouped into runs whose verbs do not overlap, so each failing case names its one mutant; each run predicted its failing cases before it ran, and every prediction matched exactly.
- Run under the pass's small gate: `pytest -n 4 -k test_each_key_reaches` over `tests/base/test_dispatch.py` for each mutant run (baseline 76 passed); `pytest -n 4` over `tests/base/test_dispatch.py`, `tests/test_sync.py`, `tests/test_params.py` and `tests/lint`, 707 passed, one warning that is `tests/test_sync.py::test_close_works_from_inside_a_running_loop`'s own expected notice; `ruff check`, `ruff format --check` and `ty check` over `tests/base/test_dispatch.py`, all at zero. Not run: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check`, the engine legs.

## H1: the forwarding is pinned on all 44 pairs

- Face wrappers, seven mutants none of the earlier five touched, each removing `request_key=request_key` from one wrapper, run together on disjoint verbs, EXECUTED: `AsyncSession.restore`, `AsyncSession.mkedge`, `AsyncSession.grant`, `Session.delete`, `Session.mkdir`, `VirtualFileSystem.write` and `VirtualFileSystem.rmedge`. 17 cases failed, the 17 predicted: restore-path and restore-observations, mkedge-sugar and mkedge-batch, and grant on `AsyncSession` and on `Session` (which wraps it); delete-path, delete-observations and mkdir on `Session`; write-path, write-entries, rmedge-sugar and rmedge-batch on `VirtualFileSystem`. Every one of the seven killed, on its single form and its batch form where it has two.
- The router face, three mutants in `AsyncVirtualFileSystem`'s verbs, each removing the key from the verb's route call and leaving it in `_gate_params`, EXECUTED: `edit` (both forms reach `_route_single` by one call), `mkedge` and `revoke`. 20 cases failed, the 20 predicted: every form of the three verbs on all four faces.
- The routes in `src/vfs/base.py`, one form of each, EXECUTED. Run A, six mutants removing the key's delivery while keeping the replay check: `_route_single`'s path branch (`kwargs["request_key"] = request_key`), `_dispatch_grouped_observations`'s spread, `_route_grant`'s assignment, `_route_two_path`'s spread, `_route_entry_batch`'s spread and `_route_edge_batch`'s assignment; all 76 cases failed, each at `assert len(carrying) == mounts` (44 at `0 == 1`, 32 at `0 == 2`), each route's forms its own. Run B, four mutants: `_route_single` not forwarding the key into `_dispatch_grouped_observations`, `_route_pairs` not forwarding it into `_route_two_path`, `_route_entry_batch` delivering it to the root mount only, and `_route_edge_batch` sending `request_key=None` on a keyless call; 52 cases failed, the 52 predicted: the observation forms and the move and copy forms at `0 == n`, write-entries at `1 == 2` and write-path (at `/b`) at `0 == 1`, and the four edge forms at the keyless check `assert not any("request_key" in kwargs ...)`.
- Survivors: none of the 20 mutants, 165 failing cases in all, survived. H1 is closed: a wrapper or a route that drops, misplaces, partly delivers or invents the key fails `test_each_key_reaches_only_its_mutating_storage_call` on every face it reaches.

## The revision's own diff

- The test moved from `async def` under `asyncio_mode = "auto"` to a plain `def` that drives the async faces through `asyncio.run` and the sync faces outside any loop, READ and EXECUTED. Nothing it tested before is lost: the `AsyncVirtualFileSystem` case runs the same calls on the same doubles with `authority=ALICE` and checks the same `success`, the same carrying count, the same op and value, the same authorities and the same keyed-against-keyless comparison. That the sync faces truly run outside a loop is shown by the absence of the sync face's "event loop is running" `RuntimeWarning` in the run, EXECUTED.
- The helper `_on_two_replaying_mounts` hides no case: it builds fresh doubles for every run, clears their recordings after the mount is added and before the session opens, so a session's own opening calls, if any, land in both the keyed and the keyless recordings and cancel in the comparison; it asserts `success` on every face. The keyless half (`request_key=None` and no keyword) now runs on all four faces where it ran on one, a strengthening.
- `KEYED_FORMS` is typed `Callable[..., Any]` in place of `Callable[..., Awaitable[Result]]`, since the same lambdas now return a coroutine on the async faces and a `Result` on the sync ones; `ty` is at zero and nothing else imports the list, READ. Not a finding.
- The spec's "As built" section states the build's facts and the two dispositions; its claims checked here hold: 76 cases, 19 forms by four faces; the `VirtualFileSystem` wrapper mutant shape (one wrapper, its own face's forms red) matches what this review's `VirtualFileSystem.write` mutant showed; the text is impersonal.

## L1 left as it is

- The reason given is that without `request_key=None` in `_route_fanout`'s call to `_dispatch_grouped_observations`, `ty check` refuses the call with `invalid-argument-type`, because `**kwargs: object` could supply a `request_key` that is not `str | None`. True, EXECUTED: with the keyword removed, `ty check src/vfs/base.py` reports exactly one diagnostic, `invalid-argument-type` at `base.py:2306`, "Expected `str | None`, found `object`", naming the `request_key` parameter at `:2149`; with it restored, zero. The neighbouring `required=None` on the same call is there for the same reason, READ. The first review's cost argument also does not hold: the call is one line with or without the keyword. L1 is withdrawn.

## Findings, most severe first

- None. No High, no Medium, no Low.

## Disposition

- H1 (first review): closed by `b10a5d3a`, EXECUTED by 20 mutants over the four faces and every route.
- L1 (first review): withdrawn; the keyword is what `ty` needs, EXECUTED.

## Verdict

Lands: the 19-form dispatch test now runs on all four faces, and every one of 20 mutants (ten wrapper mutants across the four faces and ten in the routes of `src/vfs/base.py`) fails it; the conversion to a sync test lost nothing, and L1's reason for keeping `request_key=None` is true. Before the pull request, the branch merges `origin/dev`, which at this read holds 48 commits the branch does not.
