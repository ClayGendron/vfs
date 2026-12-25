Captured at `0b0dbfda` on 2026-12-25 by `timeout 300 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/pipeline/what_a_load_run_again_after_its_keys_expire_writes.py`, on SQLite in a temporary file and on Postgres 16. Between the first send and the second, one file is edited and one is deleted. The storage's own clock is moved forward; nothing waits.

## SQLite

first send: write success: 3 files (3 created)
  /t/same.md: from the export
  /t/changed.md: from the export
  /t/deleted.md: from the export
sent again, 23 hours later by the storage's clock: write errors:
  INFO mount /: Replayed — This is the answer kept from the first time this call was sent with this key; nothing ran again. (retry: never)

write success: 3 files (3 created)
  /t/same.md: from the export
  /t/changed.md: changed since
  /t/deleted.md: vfs.not_found
sent again, 25 hours later by the storage's clock: write success: 3 files (1 created, 1 updated, 1 unchanged)
  /t/same.md: from the export
  /t/changed.md: from the export
  /t/deleted.md: from the export

## Postgres 16

first send: write success: 3 files (3 created)
  /t/same.md: from the export
  /t/changed.md: from the export
  /t/deleted.md: from the export
sent again, 23 hours later by the storage's clock: write errors:
  INFO mount /: Replayed — This is the answer kept from the first time this call was sent with this key; nothing ran again. (retry: never)

write success: 3 files (3 created)
  /t/same.md: from the export
  /t/changed.md: changed since
  /t/deleted.md: vfs.not_found
sent again, 25 hours later by the storage's clock: write success: 3 files (1 created, 1 updated, 1 unchanged)
  /t/same.md: from the export
  /t/changed.md: from the export
  /t/deleted.md: from the export
