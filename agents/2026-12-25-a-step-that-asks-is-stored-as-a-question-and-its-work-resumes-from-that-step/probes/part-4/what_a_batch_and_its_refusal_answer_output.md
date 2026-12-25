# Output of `what_a_batch_and_its_refusal_answer.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13.

```text
a delete of two, one missing: success False; [('vfs.not_found', '/w/none')]; rows 0
  the other still stands: True
an edit of two, one missing: success False; [('vfs.not_found', '/w/none')]; rows 0
a write with a stale vid: success False; [('vfs.conflict', '/w/a')]; rows 0
an edit with a stale vid and a text not there: success False; [('vfs.conflict', '/w/a')]; rows 0
a move whose source an earlier pair makes: success False; [('vfs.not_found', '/w/n')]; rows 0
a delete of a file and the folder above it: success True; []; rows 2
a stat of a deleted file, which a restore names: success False; [('vfs.not_found', '/w')]; rows 0
```
