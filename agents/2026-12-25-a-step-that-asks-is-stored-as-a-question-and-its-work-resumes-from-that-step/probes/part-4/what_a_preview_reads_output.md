# Output of `what_a_preview_reads.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13.

```text
SQLite
  seeded: True
  stat of one file: success True; [('/w/a.txt', 'file', 14, True)]; errors 0 []; statements 2
  read of one file: success True; [('/w/a.txt', 'file', 14, True)]; errors 0 []; statements 2
    the read's row holds the text and a vid: True True
  stat of a missing path: success False; []; errors 1 ['vfs.not_found']; statements 3
  stat of a path hidden from the caller: success False; []; errors 1 ['vfs.not_found']; statements 5
  stat of 2000 paths: success True; 2000 rows; errors 0 []; statements 2
  stat of 2000 paths, one missing: success False; 2000 rows; errors 1 ['vfs.not_found']; statements 3
  stat of a directory: success True; [('/w/many', 'directory', None, True)]; errors 0 []; statements 2
  read of a bytes file: success True; [('/w/b.bin', 'file', 2, True)]; errors 1 ['vfs.unavailable']; statements 2
  -- a change that cannot be made, as the storage answers it today
  an edit whose text is not there: [('vfs.invalid', 'Invalid: old_string not found in file content.')]
  an edit whose text is there twice: [('vfs.invalid', 'Invalid: Found 2 matches. Provide more context in old_string to identify a unique match.\n\nMatch at line 2:\n   1   one\n   2 > two\n   3   three\n   4   \n\n---\n\nMatch at line 3:\n   1   one\n   2   two\n   3 > three\n   4   ')]
  an edit of a missing file: [('vfs.not_found', 'Not found')]
  an edit of a bytes file: [('vfs.wrong_kind', 'Wrong kind: binary body; replace the bytes through write')]
  a delete of a missing file: [('vfs.not_found', 'Not found')]
  a write with if_absent over a file: [('vfs.exists', 'Already exists')]
  a write with a stale vid: [('vfs.invalid', "Invalid: write if_vid must be a vid, the 20 characters a result carries, got '00000000000000000000000000000000'")]
  applied_text on the text read, not there: 'Invalid: old_string not found in file content.'
  applied_text on the text read, twice: 'Invalid: Found 2 matches. Provide more context in old_string to identify a unique match.\n\nMatch at line 2:\n   1   one\n   2 > two\n   3   three\n   4   \n\n---\n\nMatch at line 3:\n   1   one\n   2   two\n   3 > three\n   4   '
Postgres 16
  seeded: True
  stat of one file: success True; [('/w/a.txt', 'file', 14, True)]; errors 0 []; statements 3
  read of one file: success True; [('/w/a.txt', 'file', 14, True)]; errors 0 []; statements 3
    the read's row holds the text and a vid: True True
  stat of a missing path: success False; []; errors 1 ['vfs.not_found']; statements 4
  stat of a path hidden from the caller: success False; []; errors 1 ['vfs.not_found']; statements 6
  stat of 2000 paths: success True; 2000 rows; errors 0 []; statements 3
  stat of 2000 paths, one missing: success False; 2000 rows; errors 1 ['vfs.not_found']; statements 4
  stat of a directory: success True; [('/w/many', 'directory', None, True)]; errors 0 []; statements 3
  read of a bytes file: success True; [('/w/b.bin', 'file', 2, True)]; errors 1 ['vfs.unavailable']; statements 3
  -- a change that cannot be made, as the storage answers it today
  an edit whose text is not there: [('vfs.invalid', 'Invalid: old_string not found in file content.')]
  an edit whose text is there twice: [('vfs.invalid', 'Invalid: Found 2 matches. Provide more context in old_string to identify a unique match.\n\nMatch at line 2:\n   1   one\n   2 > two\n   3   three\n   4   \n\n---\n\nMatch at line 3:\n   1   one\n   2   two\n   3 > three\n   4   ')]
  an edit of a missing file: [('vfs.not_found', 'Not found')]
  an edit of a bytes file: [('vfs.wrong_kind', 'Wrong kind: binary body; replace the bytes through write')]
  a delete of a missing file: [('vfs.not_found', 'Not found')]
  a write with if_absent over a file: [('vfs.exists', 'Already exists')]
  a write with a stale vid: [('vfs.invalid', "Invalid: write if_vid must be a vid, the 20 characters a result carries, got '00000000000000000000000000000000'")]
  applied_text on the text read, not there: 'Invalid: old_string not found in file content.'
  applied_text on the text read, twice: 'Invalid: Found 2 matches. Provide more context in old_string to identify a unique match.\n\nMatch at line 2:\n   1   one\n   2 > two\n   3   three\n   4   \n\n---\n\nMatch at line 3:\n   1   one\n   2   two\n   3 > three\n   4   '
```
