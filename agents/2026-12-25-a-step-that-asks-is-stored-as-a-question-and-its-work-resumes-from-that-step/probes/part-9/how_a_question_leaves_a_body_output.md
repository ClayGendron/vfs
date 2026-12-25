# Output of `how_a_question_leaves_a_body.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
plain: today 1 'plain: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
plain_except_exception: today 1 'plain_except_exception: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
plain_bare_except: today 0 'went on'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged []
plain_swallows_and_writes: today 1 'plain_swallows_and_writes: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
an_async_one: today 1 'an_async_one: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
async_bare_except: today 0 'went on'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged []
async_finally_returns: today 0 'went on'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged []
async_gather: today 1 'async_gather: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 1, logged ['ERROR']
async_gather_kept: today 0 '2'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 1, logged []
async_task_group: today 1 'async_task_group: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 1, logged ['ERROR']
async_wait_for: today 1 'async_wait_for: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
async_goes_on_past_its_deadline: today 124 'Timed out: async_goes_on_past_its_deadline: dead'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged []
async_swallows_and_writes: today 1 'async_swallows_and_writes: tool failed'; looked at 126 'Refused by a policy: WAITS'; asked 1, verbs sent 0, logged ['ERROR']
the file written after the question is there: False
```
