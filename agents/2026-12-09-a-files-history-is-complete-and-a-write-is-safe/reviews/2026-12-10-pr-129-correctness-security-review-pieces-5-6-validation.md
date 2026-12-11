# Validation of the correctness and security review of pull request 129, pieces 5 and 6

Validated: `2026-12-10-pr-129-correctness-security-review-pieces-5-6.md` (findings CC-1 to CC-4).

Checked at HEAD `643ac3e1`, whose code equals `a910d1f5` (the later commits add review files only). The baseline is `origin/dev`. It was run from a `git archive` of `origin/dev` extracted into scratch, with HEAD's compiled extension copied beside it. Postgres probes ran on the shared Postgres 16 server with pgvector 0.8.1 at port 15416, each in a schema of its own made and dropped by `tests/support/server_schemas.py`. No private server was started. Scripts are in `/tmp/claude-0/s/077154300902/scratchpad/validate-correctness-c/` (`theirs/` holds the review's scripts copied unchanged, and `own/` holds the independent probes).

## Summary

| Finding | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| CC-1 | Medium | Confirmed with correction | Medium | high | Mostly pre-existing; the member-target route is new | Counts reproduce exactly on both engines. Growth is 2 statements per target for a named caller and constant for the system. Reads, writes, edits, mkdir and search never wait on Postgres. Delete, move and restore by every actor, the system included, wait for the batch's whole body. The absent-path and directory shapes, and the waits, are identical on `origin/dev`. Anonymous cannot trigger it. `move`/`delete` of live directories by a named caller share the per-target shape. |
| CC-2 | Low | Confirmed | Low | high | yes | Reproduced through the public `read`. Every budget drops the real marker and keeps a forged one from the content. The budget test asserts length only. No spec ruling chose this. |
| CC-3 | Low | Confirmed | Low | high | Remanence pre-existing; the "until destroyed" contract is new | The lexical rows and dictionary terms stay in the live epoch through `rebuild()` on both engines. No verb surfaced them: `grep` and `search` by the system and by a caller with no grant returned nothing, and search rankings matched a store where the file never existed. |
| CC-4 | Low | Partly confirmed | Informational (below Low) | high | pre-existing | The `AttributeError` is real. The input is outside the declared type: `ty` rejects the call, since `range: ByteRange \| None`. Every public path converts the pair first. |

## CC-1. A restore batch from a caller other than the system issues statements per target while it holds the serialization lock

**Claim as understood.** `restore(paths=[...])` by a caller other than the system runs one or two rights statements per target. They run inside the topology transaction, after `serialize` has locked the `vfs_lock` row. A no-rights caller can trigger this with paths that do not exist, and serialized verbs of other callers queue for the whole batch.

**What was checked.**

- Code at HEAD. `trash.py:410` runs `serialize` as the transaction's first statement. `trash.py:444` awaits `permit` once per target in the loop. The `permit` closure in `backend.py` calls `checks.missing` (`:996`, `:1014`) and `checks.subtrees` (`:1001`) for a single target. `serialized.py:128-138` takes `SELECT ... FOR UPDATE` on the one lock row. Only `delete_rows`, `restore_rows`, `destroy_rows`, `destroy_expired_roots`, `transfer_rows` (move) and the retention slice take that lock. The citations in the review are correct.
- The review's script, run unchanged except for the port. SQLite and Postgres both match the pasted output: 4, 20,006, 20,010, 19 (Postgres 18) and 10,061 statements. On Postgres, `read` returned at statement 528 and `write existing` at 570. `restore(eve)` returned at 20,029, and `delete` and `move` returned after it (20,038 and 20,060).
- Own count probe (`own/cc1_count.py`). It uses the public API and a SQLAlchemy `before_cursor_execute` listener that skips transaction-control statements. Results at HEAD, identical on SQLite and Postgres:

| Call | n=100 | n=1,000 |
|---|---|---|
| restore of absent paths, system | 4 | 4 |
| restore of absent paths, named owner `ann` | 206 | 2,006 |
| restore of absent paths, `eve` | 210 | 2,010 |
| delete of absent paths, `eve` | 8 | 8 |
| move of absent paths, `eve` | 11 | 11 |
| restore of trashed directories, system | 8 | 12 |
| restore of trashed directories, `ann` | 112 | 1,016 |
| delete of live directories, `ann` | 212 | 2,016 |
| move of live directories, `ann` | 1,513 | 15,013 |

- At n=10,000 (the review's script and `own/cc1_closed.py`), the absent-path restore costs 20,006 statements for a named caller and 4 for the system, on both engines.
- No rights at all (`own/cc1_closed.py`). Posture `none` at `/`, and `eve` holds no grant. `eve` reads `/hr/a.txt` as `not_found`. Her restore of absent paths still costs 206, 2,006 and 20,006 statements at 100, 1,000 and 10,000, on both engines. Anonymous is refused `unauthenticated` at the gate in 5 to 8 statements at every size. `eve`'s delete of the same absent paths costs 8 at every size.
- Who waits, on Postgres (`own/cc1_waits.py`). Rivals ran on two separate `PostgresStorage` instances on the same schema, with their own engines and connections. Each call had a 240-second deadline. A raw `asyncpg` connection sampled `pg_stat_activity` for lock waits. `eve`'s restore of 10,000 absent paths issued 20,015 statements. It took 93.5 s here, which is informational and not a pass/fail measure. While it ran, 39 calls were launched together, 13 kinds for each of the system, `ann` and anonymous:
  - Returned while the restore still ran, at restore statements 305 to 402: `read`, `stat`, `ls`, `glob`, `grep`, `search`, `edit` of an existing file, `write` of an existing file, `write` of a new file and `mkdir`, for all three actors.
  - Returned only after the restore returned: `delete`, `move` and `restore`, for all three actors, the system included.
  - No deadline fired. The only waiting query seen was `SELECT vfs_lock.id ... FOR UPDATE`.
- SQLite (`own/cc1_sqlite_waits.py`). `read`, `glob` and `grep` returned at once. `edit`, `write` (existing and new) and `delete` waited about 13,000 restore statements and then returned `vfs.conflict` ("kept losing to concurrent changes"). This comes from SQLite's single writer: the topology transaction is a writer from its start (`vfs_writer` in `topology_execution_options`).
- Pre-existing check. On the `origin/dev` tree, every row of the table above is identical at n=1,000 on both engines. The Postgres wait probe gives the same picture: delete, move and restore by all three actors wait, nothing else waits, and the restore issues 20,015 statements. The SQLite probe on `origin/dev` gives the same `conflict` failures. The `permit` closure with `checks.missing` and `checks.subtrees` per target is on `origin/dev` at `backend.py:950-977`. The "set-based ... same handful of round trips" sentence in the `trash.py` docstring is also on `origin/dev`.
- New in this PR (`own/cc1_members.py`, SQLite). A named caller restores 1,000 members of a trashed directory without `parents`. HEAD issues 2,007 statements and answers `not_found`. `origin/dev` issues 7 and answers "inside a deleted tree; restore its root". Spec 16 lets member targets reach the per-target `permit` path.
- `AGENTS.md`. "Per batch": "a round trip per row adds 10,000". "Per lock": "A lock other callers need is held for the length of a commit. Never for a batch's body". Its first rule, "A read never waits on a writer", holds: no read, list, glob, grep or search waited on either engine. Spec 16 states no statement budget for refused targets.

**Attempts to refute.**

- *The counts are an artifact of the spy.* Refuted. An independent listener in a different script gives the same counts, and growth is exactly linear: 206, 2,006 and 20,006.
- *The script used the system actor where a caller was meant, or an unrealistic world.* Refuted. The system is the bounded case. The named-caller cost holds under posture `none` with no grant at all.
- *Anonymous can trigger it.* Refuted, and this is a correction: anonymous is refused before the loop.
- *Reads or writes wait, which would make it High.* Refuted on Postgres for every read verb, for `edit`, for `write` (existing and new) and for `mkdir`, for all three actors. On SQLite, writes fail with `conflict`, but that is the engine's single writer and it is pre-existing.
- *Restore is an outlier.* Partly refuted. Successful batches share the shape with sibling verbs: `delete` of live directories by a named caller is 2 statements per target and `move` is 15 per target, all under the same lock, on `origin/dev` too. Restore *is* the outlier for refused or absent targets: `delete` and `move` refuse the same 10,000 absent paths in 8 and 11 statements.
- *Introduced by this PR.* Mostly refuted. The absent-path and directory cases, and the waits, are pre-existing. The PR adds one more route in, member targets.

**Verdict.** Confirmed with correction. High confidence.

**Corrections.**

1. The absent-path and trashed-directory shapes, and the Postgres waits, are identical on `origin/dev`. Only the member-target route is new. The review's "Known before?" said this only from reading, and execution confirms it.
2. The queue holds serialized verbs of every caller, the system included. The review's wording, "by other callers", reads narrower than that.
3. Anonymous cannot trigger it. Any authenticated principal with no grant can.
4. On SQLite, concurrent writes do not only wait: they return `vfs.conflict` once the busy wait runs out. This is pre-existing and inherent to SQLite's single writer.
5. Successful directory batches by a named caller are per-target in `delete` (2 per target) and `move` (15 per target) as well. Restore is not unique there.

**Severity.** Medium, unchanged. A principal with no grant can hold the mount's `delete`, `move`, `restore`, `destroy` and retention queue for about 20,000 statements per call (77 to 94 s on a local server), and can repeat the call. That is against "Per lock". It does not reach High here for three reasons. On the server engine no read and no write waits. Anonymous is excluded. The shape predates the pull request, which only widens one route into it.

## CC-2. A budgeted render of a sliced row drops the slice marker

**Claim as understood.** `to_str(budget=...)` cuts a sliced row's single block from its end. The real `[slice: ...]` line, with its next offset and its `source hash unverified` note, is cut first. A marker-shaped line of file content can then be the only marker left.

**What was checked.**

- The review's script, run unchanged. Its output matches the pasted output byte for byte.
- Code. `render.py:744` (block form), `:766` and `:768` (verbatim form) put the marker inside the row's one `Block`. `_fitted` (`render.py:335-366`) cuts only the body, and the `cut_body` docstring says it keeps the longest run of a block's *first* lines. Nothing reserves the marker. `tests/results/test_render.py:1598-1603` asserts only `len(cut_text) <= 120 and "[output truncated:" in cut_text`, as the review says.
- Own repro through the public verb (`own/cc2_own.py`). The probe writes a file whose second line is `[slice: bytes 0–60 of 60; end]`, then calls `fs.read("/doc.txt", columns={"content"}, range=(0, 600))`. Unbudgeted, the last line is the real marker, `[slice: bytes 0–600; next offset=600, source hash unverified]`. Results by budget:
  - At budgets 200, 400 and 590, the real marker is gone and the forged one is shown.
  - At budget 60, neither marker is shown.
  - The truncation line never carries the offset.
- Intent. Spec 13, outcome 2, marks each sliced row in a `read` render. The spec 13 design review, item 7, asks for a `to_str(budget=...)` test "with slice markers". Spec 13 and the two earlier ranged-read specs make no ruling that a budget may drop the marker. `slice_marker.py` is not on `origin/dev`.

**Attempts to refute.**

- *An unrealistic model-only setup.* Refuted by the public-API repro.
- *A budget is a caller's opt-in, and the truncation line warns that text was removed.* This mitigates the finding. A reader does see `[output truncated: ... 1 row remaining; set range]` beneath a forged `end` marker, but it does not see the real offset to resume from or the unverified note.
- *A spec ruling chose the behaviour.* None found.

**Verdict.** Confirmed. High confidence.

**Corrections.** None of substance. The cut is in `_fitted` at `render.py:335-366`, through `cut_body`, rather than only at `:354-366`.

**Severity.** Low, unchanged. The marker is lost only under an opt-in budget, and a truncation notice is always present.

## CC-3. A destroyed file's lexical rows stay in the live index epoch through later `rebuild()` calls

**Claim as understood.** `destroy` purges a deleted file's entry, body, versions, chunks, segments and edges, and leaves its `vfs_lex_docs`, `vfs_lex_postings` and `vfs_lex_df` rows. `rebuild()` builds no new epoch while no live entry is dirty, so those rows stay until some other write is followed by a rebuild.

**What was checked.**

- The review's script, run unchanged on SQLite and on Postgres at port 15416. Both match the pasted output. Through destroy and two `rebuild()` calls the live epoch stays 1, `n_docs` stays 2, and `hunter2`, `password` and `zebraquark` stay in the live dictionary. A write followed by a rebuild moves to epoch 2 and clears them.
- Code. `_purge` (`trash.py:1097-1160`) deletes from `entry`, `content`, `blobs`, `versions`, `version_subjects`, `chunks` and `segments`. It names no lexical table. `build_epoch` (`indexing.py:385`) is a no-op when `_work_pending` finds no live entry awaiting encoding and the fingerprint matches, so a destroy never makes a rebuild build a new epoch. `maintenance.py:171` runs retention after the index phases.
- Own probe (`own/cc3_own.py`), with a `HashEmbeddingProvider` so `search` answers, on both engines. After destroy and after two rebuilds, `lex_docs=2` and the `df` row for `zebraquark` is still in the live epoch while `entry_rows` fell from 5 to 3. Surfacing was checked as the system and as `eve` (no grant):
  - `search("zebraquark")` and `search("hunter2")` returned only `/keep/live.txt`.
  - `grep("zebraquark")` returned nothing.
  - No path, count or term of the destroyed file appeared in any answer.
- Own ranking probe (`own/cc3_rank.py`), on both engines. Five destroyed files carried `hunter2` twice each. `search("hunter2 alpha")` as `eve`, after destroy and rebuild, returned the same rows in the same order with the same scores as in a store where those files were never written. The stale document frequency was not observable through `search` in this configuration.
- Intent. Spec 15, outcome 5, and the new docstrings (`trash.py:46-48`, `base.py:1248-1255`) say a deleted file keeps its "derived rows (chunks, postings, edges)" until it is destroyed, and that only `destroy` or retention "removes rows for good". That sentence is not on `origin/dev`. The purge's table list is the same on `origin/dev` (`trash.py:836-837` there).

**Attempts to refute.**

- *A verb can surface the destroyed content, which would raise the severity.* Not reproduced through `grep`, `search` or ranking, for the system or a caller with no grant.
- *A full `rebuild()` is specified to clear it.* No document says a no-op rebuild clears destroyed rows. The new docstrings imply that destroy removes derived rows, and here it does not.
- *Pre-existing.* The remanence is pre-existing. The contract it breaks is new in this PR.

**Verdict.** Confirmed. High confidence.

**Corrections.** `_purge` runs to line 1160 at HEAD, not 1157. Whether the gram posting tables keep the destroyed ids in the same way was not examined.

**Severity.** Low, unchanged. The destroyed words stay at rest in the database, and corpus statistics count a file that no longer exists. No verb surfaced either.

## CC-4. A direct storage read of bytes with a plain `(offset, length)` pair raises `AttributeError`

**Claim as understood.** `DatabaseStorage.read(columns={"data"}, range=(2, 3))` raises `AttributeError`, while the same pair on text is served.

**What was checked.**

- The review's script, run unchanged. Its output matches the pasted output.
- Own repro (`own/cc4_own.py`). `fs.read("/b.bin", columns={"data"}, range=(2, 3))` returns `b'cde'`. `storage.read(..., range=(2, 3))` raises `AttributeError 'tuple' object has no attribute 'offset'`.
- Declared type. `DatabaseStorage.read` declares `range: ByteRange | None` (`backend.py:334`), and `_range_problem` takes `span: ByteRange` (`point_reads.py:329`). `uv run ty check` on the repro reports: `Expected ByteRange | None, found tuple[Literal[2], Literal[3]]`.
- Reachability. `AsyncVirtualFileSystem.read` converts the pair at `base.py:893` (`ByteRange(*range)`) before routing. The shell (`shell/invocation.py:487`), the sync face (`sync.py:309`) and sessions (`session.py:106`, `sync_session.py:86`) all go through `fs.read`. `read_through` (`slicing.py:113`) passes the span the kernel built. No public verb hands a plain pair to a storage.
- Pre-existing. `origin/dev` `point_reads.py:268` reads `span.offset` in the bytes branch, as the review says.

**Attempts to refute.**

- *The contract never promised a plain pair at the storage.* Succeeds. The input is a type error under the project's own `ty` gate.
- *Reachability.* No public path reaches it.

**Verdict.** Partly confirmed. The raise is real. That it is a defect is refuted: the input is outside the declared contract, and no public path sends it. High confidence.

**Corrections.** It is a type-contract violation by the caller, not a classification gap in the storage. The text branch accepting a tuple is incidental.

**Severity.** Informational, below Low. Coercing the pair once at the gate remains a harmless hardening.

## Findings the review missed, seen in passing

- **`move` of live directories by a named caller issues 15 statements per target under the serialization lock.** `own/cc1_count.py` measures 1,513 statements for 100 directory moves by `ann` and 15,013 for 1,000, against `delete` of the same directories at 212 and 2,016. Both engines and `origin/dev` give the same counts. Extrapolated, a 10,000-directory move holds the lock for about 150,000 statements. Pre-existing and outside this PR's pieces; noted because it bears on CC-1's question of whether restore is an outlier.
