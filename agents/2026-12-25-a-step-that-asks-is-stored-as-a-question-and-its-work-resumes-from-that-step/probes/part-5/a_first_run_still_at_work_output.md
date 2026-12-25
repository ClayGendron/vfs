# Output of `a_first_run_still_at_work.py`

Run on 2026-12-25 at `609f1f52`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
the first is held after its claim of the key; lines: 0
a second send: False [('vfs.conflict', 'Conflict: write request_key: another send of this request_key is still running', 'retryable', True)]
a second send that a policy now denies: False [('vfs.permission_denied.policy', 'Refused by a policy: frozen (policy denies)', 'retryable', False)]
the first ends: True [] ; lines: 1
a third send: True [('vfs.replayed', 'Replayed', 'retryable', False)] ; lines: 1
```
