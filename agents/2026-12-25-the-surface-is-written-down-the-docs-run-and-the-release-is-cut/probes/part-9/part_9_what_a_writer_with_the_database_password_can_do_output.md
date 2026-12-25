Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_what_a_writer_with_the_database_password_can_do.py`. Times, ids and temporary paths differ on each run.

- a write with no authority on a new file system: True
- bob reads /b.txt, granted nothing: success=False, rows=[], errors=['vfs.not_found']
  (rows changed: 1)
- body changed, hash left; read whole: success=False, rows=[], errors=['vfs.unavailable.integrity']
- the same; read of a byte range: success=True, rows=[('/a.txt', 'changed')], errors=[]
- the same; grep for a word of the new text: success=True, rows=[], errors=[]
- the same; grep for a word of the old text: success=True, rows=[('/b.txt', None)], errors=[]
  (rows changed: 1)
  (rows changed: 1)
- body and hash changed; read whole: success=True, rows=[('/b.txt', 'changed by SQL')], errors=[]
  (rows changed: 1)
- the owner's column changed; bob reads /b.txt: success=True, rows=[('/b.txt', 'changed by SQL')], errors=[]
