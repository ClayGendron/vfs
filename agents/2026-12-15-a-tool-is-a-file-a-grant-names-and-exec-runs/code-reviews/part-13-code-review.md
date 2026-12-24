# Code review of part 13, round 5: a connected server is called with the credential the host's store returns for the caller

The review was given the part, the commit range and the fourth code review, and none of the change's own reports before the verdict was formed. It is the fifth round; rounds one to four each ended "Does not land yet", and each of their findings was answered by commits in the range.

- The part is `agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md`.
- The range is `018683f8..48b9f779`. HEAD resolves to `48b9f779031deb16582fb2e016c801882b49d5b5` on the branch that built the part.
- The range holds 27 commits, and the tree at the tip is clean.
- The fourth review covered `018683f8..e7c837d3`. It was answered by one commit, `48b9f779`, which changes 5 files, +16 / -8.

Re-run at the tip (EXECUTED):

- `tests/mcp_servers/`, `tests/mcp/test_serve.py`, `tests/test_credentials.py`, `tests/test_sync.py` and `tests/base/test_tools.py`: 832 passed (`-n 2`, 160 s).
- `ruff check`, `ruff format --check` and `ty check` over `src/ tests/`: all zero.
- `tests/lint`: 57 passed.

Not run: `scripts/ci.sh`, `scripts/docs.sh check`, the Postgres leg (no storage, SQL or schema is touched) and the whole suite. The probes and mutation copies were scratch files and are not kept.

## The fourth review's problem

1. **Fixed, by way (a): the docs now say what a 401 to the standing stream during a per-caller open does.**
   - What the fourth review found: a 401 to the standing stream while a per-caller open waits refuses the caller and tells `rejected`. The docs said the standing stream tells `rejected` nothing.
   - The code is kept, and the documents now say what it does:
     - The `CredentialStore` docstring (`src/vfs/credentials.py:229-234`) now says the standing stream of a live or reconnecting connection tells `rejected` nothing. It also says a 401 to the standing stream during the caller's first open is that open's own refusal, and tells `rejected` once.
     - The how-to page (`documentation/how-to/connect-an-mcp-server.md:229`) says the same. It adds that the caller is answered `vfs.permission_denied` and its instant is set.
     - Decision 34 (part line 179) names the stream-at-open case as the first row of its table. Its "says nothing of the credential" sentence is now limited to a live or reconnecting connection.
     - Decision 43 (line 223) and its named test (line 271) are limited the same way. Both say the open's case calls `rejected` once.
     - `grep` finds no other place in the part, `plan.md`, `documentation/` or `src/` that still claims the standing stream never tells `rejected` (READ).
   - The test: the per-caller open clause of `test_a_token_that_expired_refuses_no_caller` (`tests/mcp_servers/test_store.py:465-467`) now checks `len(store.rejected_with) == 1`. It also checks that the request and the credential `rejected` was handed are the very objects (`is`) that `get` was asked with and returned. That is what the fourth review asked for.
   - Code path, READ:
     - `_on_stream_refused` falls through to the connect scope when the owner is opening (`owner.py:854-866`).
     - `_connect` sets `credential_refused` from `_stream_refused` (`owner.py:740-741`).
     - When its starter still waits, the pool's open returns `"refused"` and holds the caller off (`pool.py:565-568`). The starter then tells `rejected` once (`pool.py:609-614`).
     - If the starter was answered before the 401 arrived, the open returns `"refused_unseen"`. That case sets no instant and tells `rejected` nothing, which is decision 28a's reading. So the new wording, "the open whose operation waits", is exact.
   - Mutation EXECUTED (in a scratch copy, confirmed as the imported `vfs`): treating every per-caller stream 401 as a live one (`if self._acts_as_caller:`) fails `test_a_token_that_expired_refuses_no_caller`, which expected `permission_denied` and got `vfs.unavailable.backend`.
   - The new `rejected_with` asserts cannot pass without the call, because they require exactly one entry. The fix report says plainly that they were not seen failing first, since way (a) changes no behaviour. That is true, and acceptable for a change that only documents existing behaviour.

Nits of round 4:

- Nit 1 is done. `owner.py:854-855` names `live_or_reconnecting`, with a one-line comment that is correct: during the first open, the connect scope below is rescheduled, so the open fails.
- Nit 2 is not done. The fix report explains why: splitting the test would rename a test the part cites. That reason is accepted.

## Scope

- 08635425..e4dd3f43: the spec reviews and their answers.
- 32da68ce..97739909: the build.
- 323832d9, 8d320e2b: the first fix round.
- b884067d, b27a4f38, 5e19290d: the second fix round.
- 8ef507c8, 3fa4ab80, e7c837d3: the third fix round.
- 48b9f779: the fourth fix round, reviewed here in full.

The rest of the change was read again around the stream and open paths (`owner.py` connect and stream handler, `pool.py` open, `_run_open`, `_await_open`, `refused`). Reviews 1 to 4 covered it decision by decision, and their verdicts were checked against the tip.

## Acceptance criteria against evidence

| Decision | Status | Evidence |
|---|---|---|
| 22, 23, 28a, 30, 31, 37 | Built, as review 4 found. No code change since then other than the rename of one condition | The test files above, 832 passed |
| 34, standing stream of a per-caller connection that is live or reconnecting | Built: the connection ends, no instant is set, `rejected` is told nothing | Per-caller live clause of `test_a_token_that_expired_refuses_no_caller` |
| 34, standing stream during a per-caller open | Built, and now written into the decision | `test_store.py:465-467`, mut_a |
| 34, standing stream of a static server | Built: the connection breaks and no caller is answered | Static clause of the same test |
| 43 | Built as written now, the stream-at-open case included | `rejected_with` checked with `is` |

## Findings, most severe first

None.

## Lenses

### Contract

- The docstring, the how-to page, decisions 34 and 43, and the named test's text now agree with the code for every stream case: live, reconnecting, first open and static.
- The commit message says what changed and how it is tested.
- The part's first paragraph records the fourth fix round.

### Scale

- No statement, loop or await was added.
- The renamed condition is constant-time.

### Tests

- The new asserts pin the behaviour that is built. A change to the other reading (way (b)) would fail them.
- No test asserts on elapsed time.

### Ownership

No change in where any logic lives.

### Adversarial

- A stream 401 that arrives after the open's starter was answered: READ to `"refused_unseen"`. No instant is set, and no notice is sent.
- A late callback from an older generation, or after the owner stopped: ignored, as pinned in round 4.

## Security

- No new path sends or records a credential.
- `rejected` is handed the store's own request and credential objects, not rebuilt ones.

## Nits

1. `tests/mcp_servers/test_store.py:389-467`: `test_a_token_that_expired_refuses_no_caller` still runs six servers in one body. This is carried from round 4, and the fix report's reason for leaving it is accepted.

## Standards checks

- Comments are at most two lines and name no spec or decision number. `tests/lint` passes.
- Imports are at the top of the file.
- `assert` only narrows.
- Linters are at zero (EXECUTED).

## Disposition

Awaits the author.

## Verdict

Lands. The fourth review's one problem is fixed the way it asked (way (a)):

- The `CredentialStore` docstring, the how-to page, and decisions 34 and 43 all now state that a 401 to the standing stream during a caller's first open is that open's own refusal.
- The test now pins that `rejected` is told once, with the very request and credential objects.
- A mutation of the case is killed.
- The touched test files, the three linters and `tests/lint` are green at `48b9f779`.
