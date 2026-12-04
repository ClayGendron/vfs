# Code review of Mounting a `VirtualFileSystem` or `AsyncVirtualFileSystem` as storage raises a `TypeError` that says a kernel is not a storage, and a write through `..` into a read-only sibling mount is refused at the sibling's path

I am an agent (Claude, model `claude-opus-5-5`), a fresh sub-agent of the author's session; not the author: I wrote no line of the change, its spec, its tests or its commit messages, and I was given the range, the spec and the brief's points to press on, not the author's summary. The spec is [the router-as-mount spec](../../agents/2026-11-25-a-router-is-refused-as-a-mount-and-a-dot-dot-path-meets-the-siblings-gate/spec.md), with [its spec review](../../agents/2026-11-25-a-router-is-refused-as-a-mount-and-a-dot-dot-path-meets-the-siblings-gate/reviews/2026-12-04-spec-review.md) beside it. The range is `origin/dev..35b16b47`, 4 commits, on a worktree whose `git status` was clean at `35b16b47` and stayed clean after every mutant. Re-ran: `tests/base/test_mounts.py`, `tests/base/test_gates.py` and `tests/test_sync.py` together (419 passed); `ruff check` and `ruff format --check` on the seven touched Python files and `ty check` on `src/vfs/mounts.py` and `src/vfs/sync.py` (all clean); `scripts/docs_export.py` to a scratch file (60 names, 481 members, no refusal); three mutants; two scratch probes. Not run, by the brief: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check` and the Postgres leg, which pull request #69 runs. Method: one reviewer, lenses in order. Box: 30 minutes, every lens finished at reduced depth. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

- `eda941aa` Review the router-as-mount spec and amend it to the tree it is built on
- `3acb1fe5` Pin that a dot-dot path meets the gate of the mount it lies in, on every verb family
- `25829d9b` Refuse either face of the kernel as a storage with a TypeError that says so
- `35b16b47` Record the router-as-mount spec as built
- `git diff --stat origin/dev..35b16b47`: 15 files, 659 insertions, 21 deletions. Code: `src/vfs/mounts.py` (+17/-2), `src/vfs/base.py` (+4/-3), `src/vfs/sync.py` (+2/-1). Tests: `tests/base/test_gates.py` (+147), `tests/base/test_mounts.py` (+70), `tests/test_sync.py` (+51), `tests/lint/test_code_shape.py` (+11), `tests/lint/allowlist.py` (one entry). Prose: `README.md` (one bullet), the spec, its review, three probes, and the draft of a glob follow-up spec.
- No drift: `git status --porcelain` empty at the start and after each restore (EXECUTED).

## Acceptance criteria against evidence

- "`AsyncVirtualFileSystem(storage=argument)` raises `TypeError` matching 'is a kernel, not a storage'" for async, sync and subclass. Met, EXECUTED: `tests/base/test_mounts.py::test_init_refuses_a_kernel_as_storage` passes; the `subclass` id goes red under my exact-base mutant.
- "`add_mount(argument, "/n")` raises the same; mounts hold only `/`; the root's `calls == []`." Met, EXECUTED: `::test_add_mount_refuses_a_kernel_and_asks_no_storage`.
- "`add_mount(argument)` with no path raises the same `TypeError`." Met, EXECUTED: `::test_add_mount_refuses_a_kernel_before_it_reads_a_name`.
- "the message names the argument's class" Met, EXECUTED: `::test_the_kernel_refusal_names_the_arguments_class`.
- "`_attach_mount` refuses a kernel and the root's `calls == []`" Met, EXECUTED: `::test_attach_mount_step_refuses_a_kernel`, which my mutant that drops the check at `src/vfs/base.py:721` turns red.
- "a session keeps the read-family refusal" Met, EXECUTED: `::test_a_session_keeps_the_read_family_refusal`.
- "the facade refuses a kernel at every intake" and "a refused kernel starts no loop thread" Met, EXECUTED: `tests/test_sync.py::test_the_facade_refuses_a_kernel_at_every_intake`, `::test_a_refused_kernel_starts_no_loop_thread`.
- "both faces are kernels with no `__dict__` and no export" Met, EXECUTED: `tests/test_sync.py::test_both_faces_are_kernels_with_no_dict_and_no_export`.
- "every op in `MUTATING_OPS` and the batch write through `..` into a read-only sibling is refused `read_only` at the sibling's path with no storage call" Met, EXECUTED: `tests/base/test_gates.py::test_a_dot_dot_mutation_into_a_read_only_sibling_is_refused_at_the_siblings_path`, `::test_a_dot_dot_batch_write_into_a_read_only_sibling_is_refused_at_the_siblings_path`.
- "dispatched once to the writable sibling when the `..` leads out of the read-only one" Met, EXECUTED: `::test_a_dot_dot_mutation_out_of_a_read_only_mount_lands_in_the_writable_sibling`, `::test_a_dot_dot_write_lands_at_the_writable_siblings_local_path`.
- "the five grant writes into it" Met, EXECUTED: `::test_a_dot_dot_grant_write_into_a_read_only_sibling_is_refused`.
- "against a sibling the caller holds no grant on, point reads and writes are refused at the sibling's path, listings show the caller nothing, and the session and the shell answer the same" Met, EXECUTED: `::test_a_dot_dot_point_call_into_a_sibling_without_a_grant_is_refused`, `::test_a_dot_dot_listing_of_a_sibling_without_a_grant_shows_nothing`, `::test_a_dot_dot_shell_line_into_a_sibling_without_a_grant_is_refused`; the listing test checks less than "nothing" (L2).
- "The README's sentence that neither face can be mounted is true and points at no spec." Met, EXECUTED: `tests/lint/test_code_shape.py::test_the_readme_says_neither_face_can_be_mounted_and_points_at_no_spec` (run in the lint pass below); `README.md:141` READ.
- "The `glob` crash that an admitted kernel brings to every root-wide `glob` cannot be reached." Met, EXECUTED: every intake refuses a kernel before it is mounted (the tests above), and my probe found no other way into the mount table (Adversarial).

## Findings, most severe first

- L1 (tests, minor) The `session-write` case opens an `AsyncSession` it never closes, `tests/base/test_gates.py:345` (the lambda `fs.open_session(ADA).write(...)` in the parametrize of `test_a_dot_dot_point_call_into_a_sibling_without_a_grant_is_refused`), where `open_session`'s docstring says "Use it with ``async with`` or close it yourself"; no warning fires today (EXECUTED with `-W error::ResourceWarning`, 40 passed), so this is hygiene, not a failure. Fix text: add above the parametrize `async def _session_write(fs: AsyncVirtualFileSystem) -> Result:` with body `async with fs.open_session(ADA) as session:` / `return await session.write(path="/mine/../course/x.md", content="x")`, and make the case `(_session_write, ErrorKind.permission_denied, "/course/x.md")`.
- L2 (tests, gap) The listing pin checks only that `/course/secret.md` is absent from what `ada` sees, `tests/base/test_gates.py:378` (`assert "/course/secret.md" not in (await call(fs, ADA)).paths`), where the spec's outcome says listings "show the caller nothing"; a regression that leaks the sibling's other names, or `/course` itself, through `..` passes it. EXECUTED: each of `ls`, `tree`, `glob` and `grep` through `..` answers `ada` with `paths == ()` and no error today. Fix text: `assert (await call(fs, ADA)).paths == ()`.
- L3 (contract, question) Both faces' reference pages now print "Bases: `Kernel`", a name in no `__all__` and on no page, so a reader meets a base they cannot look up. EXECUTED: the export writes `bases: ['Kernel']` for both faces and is not refused; READ: `scripts/docs_export.py:627` copies bases as strings and refuses nothing about them, and `docs-app/src/lib/docs/ApiBlock.svelte:42-43` prints them as plain code, so the docs build cannot go red from it (INFERRED for the full build, which I did not run). Decision 4 names this as the visible cost. Fix text, if the author prefers it gone: at `scripts/docs_export.py:627`, keep only bases that are themselves exported, `[str(base) for base in target.bases if str(base).rsplit(".", 1)[-1] in exported]`, `exported` being the frozenset `_describe_object` already takes; otherwise answer in the Disposition that the cost is accepted as decided.

## Lenses

### Contract

Register: the spec's twelve decisions and Tests section; `Kernel`'s and `require_storage`'s docstrings and the module docstring of `src/vfs/mounts.py`; the class docstring of `AsyncVirtualFileSystem` and `add_mount`'s at `src/vfs/base.py`; the README bullet; the four commit messages; the As-built section, checked rather than taken.

Checked and clean: the kernel branch is `require_storage`'s first test (`src/vfs/mounts.py:150-157`, READ) with decision 6's message to the letter (EXECUTED by the probe's printed message); the structural messages are unchanged; `Kernel` holds only `__slots__ = ()` and is absent from `vfs.__all__` (EXECUTED by the test); the three docstring clauses say what decision 10 gives; As built's line counts hold (`src/vfs/base.py` 3,222 to 3,223, EXECUTED `wc -l`) and its claim that deleting-style mutation of `normalize_path` turns 39 of 40 `..` pins red is consistent with my own mutant (below).

Not reached: the docs site build itself.

### Scale

The diff adds one `isinstance` against an empty class per intake call, at mount time only, before `_mount_lock` is taken (READ `src/vfs/base.py:301`, `:400`, `:721`). No verb call, file write, index visit, batch, statement, lock or engine path is touched, so the reference deployment's multipliers have nothing to multiply.

Checked and clean: no loop over input, no storage call added; a refused kernel issues zero storage calls (EXECUTED by the tests' `calls == []`). Not reached: nothing.

### Tests

Traced every Tests bullet to a node (above). Mutants, each applied to a backup-copied file under the scratchpad and restored by copy, `git status` clean after each (EXECUTED):

- `normalize_path` with `..` clamped at the first segment (`if len(resolved) > 1: resolved.pop()`), which routes `/mine/../course/x` to `/mine` as though the mount were chosen before normalizing: killed, 39 of the 40 `..` tests red; the survivor is the shell line, which resolves `..` against its working directory itself.
- `require_storage` refusing only a direct face (`Kernel in type(storage).__bases__`): killed, 4 red (the three `subclass` ids and the message test).
- the `require_storage` call removed from `_attach_mount` (`src/vfs/base.py:721`): killed, `test_attach_mount_step_refuses_a_kernel` red.

The author's mutants of decision 9 were not re-applied. The listing pin is weaker than the outcome it cites (L2); the unclosed session is L1.

### Ownership

Layer map: `vfs.mounts` on rung 9, `vfs.base` on rung 11, `vfs.sync` on rung 14; adds a run-time `vfs.mounts` import to `vfs.sync` (rung 9, already imported there under `TYPE_CHECKING`) and the name `Kernel` to `vfs.base`'s existing `vfs.mounts` import; ladder unchanged, the file changed elsewhere: one README test added after `test_the_readme_tells_the_truth_after_the_yank`, no ladder declaration touched.

Size: `src/vfs/mounts.py` 568 to 581, `src/vfs/base.py` 3,222 to 3,223, `src/vfs/sync.py` 791 to 792; allowlist changed: `src/vfs/base.py` raised from 3,222 to 3,223.

`git diff origin/dev..35b16b47 -- tests/lint/test_code_shape.py tests/lint/allowlist.py` showed the README test and the one allowlist entry (EXECUTED). Concerns: admission lives in one owner, `require_storage`, and both faces reach it without a new call site; the marker sits beside its one reader, as the file-organization rule asks. No duplication: the facade forwards to the kernel's intakes rather than checking again (READ `src/vfs/sync.py`). Not reached: nothing within the diff.

### Adversarial

Charters, each EXECUTED by `review-router/attack.py` and `review-router/listing.py` in the session scratchpad, on the tree at `35b16b47`:

- Every intake against a kernel: constructor, `add_mount` with and without a path, the facade's twins (by the tests), the private `_attach_mount`, and the inner `AsyncVirtualFileSystem` a `VirtualFileSystem` holds: all refused with the kernel message. A grep of `src/vfs` for `Mount(`, `storage=` and `_mounts[` finds two `Mount(...)` constructions, both after `require_storage` (`src/vfs/base.py:317`, `:727`), and `update_mount`, which replaces flags but never the storage (`src/vfs/base.py:530`). No other intake.
- A duck-typed proxy forwarding every attribute to a kernel through `__getattr__`: refused by the structural check ("must implement the read family"). A class that declares the protocol's names and forwards to a kernel would pass; the spec leaves such a foreign object out of scope, and it is not a face, so it is not a finding.
- `..` variants against a read-only `/course` (RecorderStorage at both mounts): a doubled slash, `/./`, whitespace around `..`, a deep climb, a climb past the root, a relative path, `move` and `copy` destinations, `sweep` of `/mine/../course/.vfs/trash` with and without a trailing `/.`, `restore`, `mkdir` with a trailing `/.`: every one refused at the `/course` path (`read_only`, or `cross_mount` for `move` and `copy`), with zero calls on either storage. A fullwidth `．．`, a one-dot leader and a percent-encoded `%2e%2e` are literal names and land as ordinary writes under `/mine`, not in `/course`.
- `..` variants against `/course` at posture `none` with `ada` holding only `/mine`: `glob` patterns `**/../course/*.md` and `/mine/**/../../course/*.md`, `glob` and `grep` scoped at `/mine//../course/.`, `grep` with a `globs` filter holding `..`, `search` scoped through `..` and root-wide, `copy` and `move` sources, `ls` of the sibling's trash, `sweep`, `grants`, the session's `grep` and `copy`, and five shell lines (`cd /mine/..; cd course`, `cp ../course/secret.md`, `grep -r secret ..`): none showed or moved the secret; the system caller still reads it unchanged.

Not reached: edge paths (`mkedge`, `rmedge`, `traverse`) through `..`, and the synchronous session.

## Security

Method: the vendored skill at `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder, no artifacts. Boundaries the diff touches: (1) mount admission, where a host supplies an object to mount and `require_storage` is the control before the mount table; (2) path normalisation into the permission gate, where a lower-trust caller supplies a path with `..` and the control is `resolve_path` before routing and the gate, the sink being a sibling mount's storage. Blocks read: Access control; Resource and file handling; Business logic.

Records: (1) `rejected`: a host is the trusted party at admission, and the refusal narrows what it can do; no intake bypasses the check (Adversarial). (2) `rejected`: every `..`, doubled-slash, `/.` and climb-past-root variant probed meets the gate of the mount its canonical path lies in, on the kernel, the session and the shell; Unicode lookalikes and percent-encoding stay literal segments under the typed mount, as `normalize_path` folds only NFC (READ `src/vfs/paths.py:529-545`).

## Standards checks

- *Tests first*: not reproduced; the box went to the mutants above, all killed.
- *The constitution*: Article 4's "Partial or silent implementations are forbidden" (`context/standards/constitution.md:110`) holds better after the change, as a kernel can no longer be mounted and then fail `glob`; Article 1's primitives are not changed.
- *The production posture*: never assumes SQLite; no statement, batch or engine path touched; no profile budget needed; no designed scale cap; no numpy.
- *The patterns standard*: a refusal of a caller's programming error at a management call raises `TypeError`, as the structural check beside it does; the `..` pins count storage calls, never time.
- *Tooling*: `ruff check`, `ruff format --check` and `ty` clean on the touched files (EXECUTED); no `assert` added in `src/`; imports at the top, `Kernel` imported at run time in `src/vfs/sync.py`; no spec, ADR or story number in a comment or docstring (READ).

## Disposition

- L1: fixed as written. The session case runs inside `async with fs.open_session(ADA)` through a helper, so the session is closed.
- L2: fixed as written. The listing pin asserts `paths == ()` for the caller without a grant.
- L3: accepted, not changed. Decision 4 names the unexported base on the reference pages as the visible cost of the marker class, and the export does not refuse it.

## Verdict

Lands: nothing High or Medium stands; every intake on both faces refuses a kernel, no `..` variant probed reaches a mount whose gate it did not pass, and the three Lows are test and page hygiene with fix text given.
