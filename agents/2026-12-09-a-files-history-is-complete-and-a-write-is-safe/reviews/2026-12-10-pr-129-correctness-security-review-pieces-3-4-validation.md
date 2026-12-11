# Validation of the correctness and security review of pull request 129, pieces 3 and 4

Validated: [2026-12-10-pr-129-correctness-security-review-pieces-3-4.md](2026-12-10-pr-129-correctness-security-review-pieces-3-4.md), findings CB-1 to CB-4.

| Finding | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| CB-1 | High | Confirmed with correction | Medium (High if the rating of spec 12 High 1 is kept for its sibling) | high | yes | Reproduced on both engines. Healthy versions written after the damage become unreadable. Nothing is laundered: every recorded hash is true, verified reads refuse `mismatch`, and the live head stays correct. Loss is bounded by one chain |
| CB-2 | Medium | Confirmed | Medium | high | yes | `edit` with a lone surrogate in `new` raises `UnicodeEncodeError` on both engines, in every edit form, for named and system callers. `origin/dev` answered `vfs.invalid` in every form |
| CB-3 | Low | Partly confirmed | Low (spec text only) | high | pre-existing code; the spec sentence is new | `cp -n -f` keeps the destination, which contradicts two spec 09 sentences. The code, the `cp` manual and a test added in this PR all choose GNU behaviour on purpose. The defect is in the spec text. The claim that no test pins `cp -n -f` is wrong |
| CB-4 | Low | Confirmed with correction | Low (informational) | high | pre-existing | The facts reproduce. No public verb reaches the storage seam with an unvalidated edge: `fs.mkedge`, `model_construct` through the verb, the session and the shell all route through validation. The spec 11 code review ruled the seam's trust Low 3. The NaN-to-NULL divergence on SQLite is a new detail. The same divergence was reachable through `fs.mkedge` on `origin/dev`, and this PR closed it there |

Environment. HEAD is `234fc158`. `git diff a910d1f5 HEAD -- src tests crates` is empty. The designated Postgres 16 server on port 15416 accepted connections throughout. Each probe used its own uniquely named schema and dropped it afterwards. No private server was started. The merge base's source was extracted with `git archive origin/dev src` into the scratch directory. The built `_native.abi3.so` was symlinked into that tree. This was sound: the diff to `crates/vfs-core` only adds diff functions (`diff.rs`, `python.rs`, `lib.rs`, +350 lines, no removals), so the HEAD extension is a superset of the dev one.

## CB-1. Appends after one damaged archived row of a tail chain

**Claim as understood.** An append decides to store the replaced live body as a tail by checking only metadata and the hash of the row directly below. The anchor snapshot's stored bytes are verified only when no tail stands between it and the new row (`tails_above == 0`). Damage at rest to an archived tail, or to the anchor once a tail stands above it, is not seen. Each later append then stores its healthy pre-image as a tail whose reconstruction runs through the damaged row. Those versions stop reading back.

**What was checked.**
- `src/vfs/storage/backends/database/versions.py:701-722` (`_tail_anchor`). Line 718: `verify_vnum = int(row["version_number"]) if tails_above == 0 else None`. Lines 586-596: with `verify_anchor_vnum is None`, `anchor_ok` is `True` with no body read. `_prove_and_slice_tail` checks the live body's prefix against `prev["content_hash"]`, a recorded hash, not stored bytes. The citations are correct; the function starts at 701, not 700.
- `git show origin/dev:src/vfs/storage/backends/database/versions.py` holds no `_tail_anchor`. Every replaced body there was a snapshot. The path is new in this PR.
- The review's script ran unchanged on SQLite and on Postgres at port 15416. The output matched the pasted output line for line on both engines.
- An independent script (`v1_chain.py` in the scratch directory) wrote a file with a named caller, appended four times through `fs.write(append=True)`, damaged one archived row with one raw `UPDATE vfs_versions SET content = ...`, appended 4 or 12 more times, then compared every recorded `content_hash` with the SHA-256 of the true body and read every version with and without `verify`. Decisive output, identical on SQLite and Postgres:

```
damaged v4, 12 appends:
  shapes v1..v17: StttttttttStttttS   every recorded hash equals sha256(true body): True
  read(version=N): 1-3 ok; 4-10 vfs.unavailable.integrity:mismatch; 11-17 ok
  read(version=N, verify=False): 1-3 true; 4-10 differs; 11-17 true
  live correct: True version 17
damaged v1 (anchor, tails above), 12 appends:
  read(version=N): 1-10 vfs.unavailable.integrity:mismatch; 11-17 ok
  live correct: True version 17
```

**Attempts to refute.**
- *Unrealistic damage.* The damage is a direct write to a `vfs_versions` body, outside every verb. That is the damage model of specs 04 to 06 and of spec 12 High 1: a stored body that no longer matches its recorded hash. Spec 12 High 1 reached its damage through a live body corrupted at rest and then overwritten; CB-1 damages an archived row. Both need at-rest corruption; neither is produced by a verb. The model is the same. Not killed.
- *System actor.* The independent script used a named caller for every write and read. Same result. Not killed.
- *Contract never promised.* Spec 12 outcome 1 asks only that "the version immediately below proves the prefix", and the High 1 fix was scoped to `tails_above == 0` in its own words. The code follows both texts. The overview, however, promises "verifying tail anchors", and the reason given for the High 1 fix (a new tail must not rest on stored bytes that do not match their hash) applies unchanged one row higher. The finding is a gap in the fix's coverage, not behaviour a ruling chose. Not killed.
- *Laundering.* Refuted as a framing, and the review does not claim it. Every recorded hash equals the true body's hash. A verified read refuses `mismatch`. No wrong body passes verification. `verify=False` returns a body the file never had, which is what an unverified salvage read is documented to risk. The harm is unreadable history, detected on read; it is not a corrupted body presented as good.
- *Already lost anyway.* Versions from the damaged row to the old head are lost by the delta design itself and are accepted. Versions written after the damage were whole and verified in memory at their append, and they are lost only because the write chose a tail. That part is new loss. Not killed.
- *Refuse or re-anchor.* Spec 05 lets a healthy write proceed over damage, and the High 1 fix falls back to a full snapshot. The consistent behaviour is to store a snapshot, not to refuse the append.

**Verdict.** Confirmed with correction. High confidence.

**Corrections.**
- The bound: the spread ends at the chain's next snapshot. At most 8 healthy versions are lost for one damaged row; this happens when the first tail, or the anchor with one tail above it, is damaged. The review's "up to 8" is correct.
- The cost of the first direction is understated for large files. Verifying the anchor on every append reads the anchor snapshot's whole body. For a large append-heavy file that is one extra full-body read for every append, where the current fix pays it for one append in ten. Checking each tail row's bytes against the matching slice of the live body, which is already in memory, together with one anchor hash check, is the same input and output in bytes. A cost note belongs with the fix.
- `_tail_anchor` starts at line 701.

**Severity.** Medium. It needs at-rest corruption that no verb produces. Loss is detected, never laundered. The live head is unaffected. Loss is bounded to one chain of at most 9 rows. It is the same class as spec 12 High 1, which that review rated High. If that rating stands, CB-1 should match it, because its loss is larger.

## CB-2. `edit` with a lone surrogate in `new` raises out of the verb

**Claim as understood.** `fs.edit(..., new=<text with a lone surrogate>)` raises `UnicodeEncodeError` because `measure_text` encodes the edited text before `validated_edit` classifies it. `write` refuses the same text as `vfs.invalid`, and `origin/dev`'s `edit` did as well.

**What was checked.**
- `src/vfs/storage/backends/database/write_checks.py:188-195`: `measure_text(text)` at line 190 comes before `validated_edit(...)` at line 191. `src/vfs/models/version.py:88`: `content.encode()`. `write_checks.py` does not exist on `origin/dev`. The citations are correct.
- Traceback at HEAD (`v2_tb.py`): `write_checks.py line 190 _verify_and_apply_edits → version.py line 88 measure_text → UnicodeEncodeError`, raised through `call_offloaded`.
- The review's script ran unchanged on SQLite and Postgres. The output matched.
- An independent script (`v2_surrogate.py`) used a named caller and text `"x\udc80y"`, a different surrogate inside a longer string. It ran at HEAD and against `origin/dev`'s source on both engines:

```
                        HEAD (sqlite = postgres)   origin/dev (sqlite = postgres)
write content           vfs.invalid                vfs.invalid
write append            vfs.invalid                vfs.invalid
write path              vfs.invalid                vfs.invalid
edit new                RAISED UnicodeEncodeError  vfs.invalid
edit old                vfs.invalid                vfs.invalid
edit new replace_all    RAISED UnicodeEncodeError  vfs.invalid
edit paths (2 files)    RAISED UnicodeEncodeError  vfs.invalid ×2
edit keyed              RAISED UnicodeEncodeError  vfs.invalid
edit system actor       RAISED UnicodeEncodeError  vfs.invalid
move src / dest         vfs.invalid                vfs.invalid
move replace dest       vfs.invalid                (no replace on dev)
copy dest               vfs.invalid                vfs.invalid
copy replace dest       vfs.invalid                (no replace on dev)
a.txt untouched         True, version 1            True, version 1
later healthy edit      success                    success
```

**Attempts to refute.**
- *Misuse.* `new` is a plain `str` parameter. A lone surrogate is a valid Python `str` and arrives from any JSON decoder. Not killed.
- *Caller.* A named caller and the system actor both raise. Not killed.
- *Pre-existing.* Refuted as pre-existing: `origin/dev` answered `vfs.invalid` in every edit form on both engines. It is a regression.
- *Damage.* Nothing is written, and no lock or transaction is left behind: a later edit succeeds. This limits the severity; it does not remove the finding.
- *Other verbs.* Only `edit` with the surrogate in `new` escapes. A surrogate in `old` answers `invalid` because the text is not found. `write`, append, `move` and `copy`, with or without `replace`, answer `invalid`.

**Verdict.** Confirmed. High confidence.

**Corrections.** None. The `replace_all` form and the system actor also raise; the review did not list them.

**Severity.** Medium, as given. It is an unclassified exception from a public verb on reachable input, it is a regression, and it writes nothing.

## CB-3. Shell `cp -n -f` keeps the destination

**Claim as understood.** `cp -n -f a b` keeps `b`. Spec 09 says the last of `-n` and `-f` wins for `mv` and `cp`.

**What was checked.**
- The review's script ran unchanged. The output matched all eight lines.
- `crates/vfs-shell/src/programs/files/manage.rs:24-26`: `OptKey::Short('f') if moving => ...`. `git diff origin/dev HEAD -- manage.rs` is empty. The citation is correct.
- Spec 09 line 11: "unless `-n` is passed; last of `-n`/`-f` wins". Line 77: "support `'f'` / `"--force"` setting `no_clobber = false` (last of `-n`/`-f` wins, matching `rm`)". The test list on line 99 names `mv -n -f` and `cp --force` overwriting. Both sentences say what the review quotes.
- The `cp` manual, `crates/vfs-shell/src/specs/files.rs:94`, says `-f, --force`: "accepted and has no effect". The `mv` manual, line 284, says "do not prompt; overrides -i and -n".
- `tests/shell/test_host.py:1537-1540` was added by this PR in commit `d9463e42` (Spec 09). It reads "cp --force does not cancel -n in GNU coreutils (unlike mv -n -f below)", runs `cp -n --force`, and asserts that the destination is kept.

**Attempts to refute.**
- *A code defect?* No. The code, the `cp` manual, and a test added with spec 09's own landing all choose GNU behaviour on purpose. In GNU `cp`, `-f` is ignored when `-n` is given. Only the two spec sentences disagree. Spec 09's line 99 is also misleading: `cp --force a b` overwrites only because `cp` overwrites by default.
- *Not pinned?* Refuted. The review's statement "neither choice is pinned for `cp -n -f` today" is wrong. `cp -n --force` is pinned. `-f` and `--force` take the same option key.

**Verdict.** Partly confirmed. The disagreement between the spec text and the behaviour is real. The behaviour is the intended one, so this is a defect in the spec text, not in the code. High confidence.

**Corrections.** A test pins the GNU choice for `cp -n --force` at `tests/shell/test_host.py:1537`. Of the review's two directions, only the first applies: correct spec 09's two sentences. The `cp` manual already says that `-f` has no effect.

**Severity.** Low. It is documentation only.

## CB-4. The storage seam stores a non-finite edge, and the engines store it differently

**Claim as understood.** `DatabaseStorage.mkedge` called directly with an `Edge.model_construct` carrying `inf` or `nan` stores it. SQLite reads NaN back as NULL; Postgres keeps NaN. `-0.0` also differs between the engines.

**What was checked.**
- The review's script ran unchanged on both engines. The output matched.
- The independent script `v4_edge.py`, run at HEAD and at `origin/dev` on both engines:

```
HEAD:  Edge(weight=nan|inf) → ValidationError; fs.mkedge(model_construct nan|inf) → vfs.invalid
       storage.mkedge(nan, -inf) direct → success; stored sqlite ('seam', None, -inf), postgres ('seam', nan, -inf)
dev:   fs.mkedge(Edge(weight=nan|inf)) → success; stored sqlite ('verbB', inf, None) ...; direct seam same as HEAD
```

- Reachability: `grep '\.mkedge('` in `src/vfs` finds `storage/dispatch.py:109`, which is reached only from `AsyncVirtualFileSystem` routing after `_route_edge_batch`, and `session.py:243`, which calls `self._fs.mkedge`. The shell's `mkedge` (`shell/programs.py:438`) calls `caller.fs.mkedge` and takes no weight option (`--weight` exits 2). No public verb reaches the seam with an unvalidated edge.
- The spec 11 code review, Low 3: "Direct `DatabaseStorage.mkedge`/`rmedge` accept bypassed `Edge.model_construct` per the storage-seam contract (router `_route_edge_batch` re-validates)". Low 4 covers `-0.0` and notes that SQLite normalises it on read.

**Attempts to refute.**
- *Reachable?* Not through any public verb. Only code that holds a storage object and skips model validation reaches it. That is the trust boundary the spec 11 review named and accepted.
- *Introduced?* No. The seam is unchanged. On `origin/dev` the same non-finite values, and the NaN divergence, were reachable through `fs.mkedge` itself. This PR closed that path.
- *New information?* Partly. The NaN-to-NULL divergence on SQLite was not in the spec 11 review, which the review says correctly.

**Verdict.** Confirmed with correction. The facts are true. It is a design ruling already taken (spec 11 review Low 3 and Low 4), it is pre-existing at the seam, and no public verb can reach it. High confidence.

**Corrections.** "Introduced by this PR": no; the seam behaviour is pre-existing, and the PR narrowed exposure. Calling the seam's trust a parity defect disagrees with the spec 11 review's ruling.

**Severity.** Low, informational. Stating the seam's trust in the `mkedge` docstring is enough.

## Findings the review missed, seen in passing

None that meet the evidence standard.
