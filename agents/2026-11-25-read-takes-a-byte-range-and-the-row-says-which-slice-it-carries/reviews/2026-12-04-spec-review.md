# Spec review: a read takes a byte range and its row says which slice it carries

Reviewed on 2026-12-04 against branch `read-takes-a-byte-range-and-the-row-says-which-slice-it-carries` at `4b1e37ad`, a merge of the checked-read branch (`a-read-refuses-a-body-that-fails-its-recorded-hash`) and the slice-builder branch (`the-engine-cuts-a-byte-slice-of-a-body-on-every-tuned-dialect`) over `dev`. One reader, who did not write the draft, in a box of 20 minutes; the box held. Every claim below was checked against the tree at that commit.

## What the draft gets right

The outcome is the right one. A prefix read today moves the whole body: `_entry_projection` in `src/vfs/storage/backends/database/reads.py` selects the bare `content` and `data` columns, and no face takes a range. The builders `data_slice` and `content_slice` in `src/vfs/storage/backends/database/slices.py` exist, take a zero-based `offset` and a `length`, and declare their form on `DialectProfile.body_slice`, which is `blob_cast` on SQLite, `convert_to` on Postgres and `None` on the generic floor. The outward UTF-8 snap is sound: each edge moves at most three bytes, so a text window of `n + 6` bytes holds every answer. The cost holds against the reference deployment: the slice is one more column expression in the body select the read already issues, so a ranged read adds no round trip per call or per row; a `data` slice adds 2 binds and a `content` slice 2 on SQLite and 3 on Postgres per statement, inside the 32 the membership chunk leaves beside its keys, so a batch of 10,000 paths stays one membership select per 32,668 keys on both engines.

## Findings

H1. The checked read now exists in this tree, and the draft says nothing about how a ranged read meets it. `_point_rows` hands every admitted row to `BodyCheck.screen` (`src/vfs/storage/backends/database/integrity.py`), which hashes the fetched `content` of a text row or `data` of a bytes row and compares it with the whole body's `content_hash`. A window handed to that check never matches, so a first sighting raises `StaleSnapshot`, the retry runs, and the second sighting refuses every healthy file as `vfs.unavailable.integrity` with reason `mismatch`. The spec must decide that a native ranged read does not run the check, that the derived path (one ordinary checked read, then a cut) keeps the check's refusals, and that no row or trait claims a native slice was checked. `SupportsRead`'s docstring promises the check for a whole body only; the ranged read must say in the same place that an engine-cut slice is not compared with the hash. 178-3 decides the evidence field; this landing adds none.

H2. The line ratchets are at their exact counts, not the figures the draft gives. `tests/lint/allowlist.py` holds `base.py` at 3,222, `backend.py` at 1,576 and `reads.py` at 1,232 lines, and `size_faults` fails a module that grows by one line. The draft's 3,090, 1,509 and 1,164 are stale. The build must move out as many lines as it adds in each of the three. The extraction of `read_rows`, `stat_rows`, `_point_rows` and `render_notes` into `point_reads.py`, named by 175-1 decision 21, was not done by the checked-read branch; doing it here makes room in `reads.py`.

M3. The unit is more than one landing. Decisions 1 to 6 (argument, gate, snap, row fields, native cut, trait and derived fallback) form one coherent verb. Decisions 7 (the merge group), 8 (the render marker) and 9 (the `served_window` accounting seam and the K6 criteria edit) touch other modules and are not needed for a correct ranged read: no router path merges two rows of one path from one read, since a mount's rows keep distinct paths. Cut them to landing 2.

M4. A missing body row under a native range. A whole read reports a present entry whose body row is gone as `vfs.unavailable.integrity` with reason `missing`. With the check off, a ranged read would serve the row with a fetched-null body. The spec must say so plainly: no range fields, a null body, no claim; 178-3 decision 1 turns it into a finding.

M5. The draft cites line numbers and module states from an older `dev`: the read verb is at `src/vfs/base.py:820`, the storage dispatch at `_call_storage`, `SupportsRead.read` at `src/vfs/storage/protocol.py:155`, `DatabaseStorage.read` at `src/vfs/storage/backends/database/backend.py:283`, `OBSERVATION_QUERY_FIELDS` at `src/vfs/models/entry.py:538`. 175-1 and 178-1 are built on the two parent branches, not "unbuilt". `src/vfs/chain.py`'s `RowSource.read` is an internal protocol the draft does not name; it never passes a range and needs no change.

M6. The generic floor needs one stated answer. `body_slice` is `None` there, so `DatabaseStorage.read` with a range on that profile must fetch the whole body through the ordinary checked read and cut it in Python, and must not declare `read_range`. The router then derives for it as for any storage without the trait; a direct call derives inside the storage. Both use one pure cut, so the two answers agree.

L7. The two Postgres limits of 178-1 reach this verb. In a database whose encoding is `SQL_ASCII`, a native text slice whose window ends inside a multi-byte character raises in the engine; on Postgres 19 a text slice of an lz4-compressed value is read whole inside the server, though only the window leaves it. The read docstring must name both.

L8. The 6,561-pair sweep through the database is a round trip per pair. Run it against the pure cut, which the native and derived paths share, and run a subset covering every lead, continuation and end case through the database on both engines.

## Premortem

The landing fails if a native slice is ever hashed (H1), if the ratchet test goes red (H2), or if a whole read's statements change. A pin that a whole read issues the same statement text as before guards the third.

## Verdict

Not yet: H1 and H2 must be decided in the spec before a build, and M3 to M6 amended.

## Disposition

H1: amended as decision 10; a native ranged read skips the check, the derived path keeps it. H2: amended in Scope; `point_reads.py` is extracted. M3: amended; landing 1 holds decisions 1 to 6 and 10, landing 2 holds 7 to 9. M4: amended in decision 10. M5: facts brought to `4b1e37ad`. M6: amended in decision 6. L7: amended in decision 5. L8: amended in Tests.

Re-signed on 2026-12-04 after the amendment, against the amended spec at the same base: Fit to build, landing 1 only.
