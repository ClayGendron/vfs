# Output of `how_a_stop_leaves_a_policy.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13.

```text
plain: Stop; an Exception: False; stops raised: 1
except_exception: Stop; an Exception: False; stops raised: 1
bare_except: returned 'allowed'; stops raised: 1
finally_returns: returned 'allowed'; stops raised: 1
gathered: Stop; an Exception: False; stops raised: 1
gathered_kept: returned [Stop()]; stops raised: 1
grouped: BaseExceptionGroup[Stop]; an Exception: False; stops raised: 1
grouped_beside_a_fault: BaseExceptionGroup[Stop, ValueError]; an Exception: False; stops raised: 1
waited: Stop; an Exception: False; stops raised: 1
own_timeout: Stop; an Exception: False; stops raised: 1
raises_after: ValueError; an Exception: True; stops raised: 1
leaves_a_task: returned 'allowed'; stops raised: 0
a task the policy left, asking after it ended: ['RuntimeError']
```
