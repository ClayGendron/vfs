# Output of `which_wins_a_stop_or_a_cancel.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-project --python <version> python`, on 3.11, 3.12 and 3.13.

```text
Python 3.11
 the count not read
  asks_in_a_finally, its caller cancelled: stopped, and the job is stored
  asks_in_a_group, its caller cancelled: stopped, and the job is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
 the count compared
  asks_in_a_finally, its caller cancelled: cancelled, and nothing is stored
  asks_in_a_group, its caller cancelled: cancelled, and nothing is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
Python 3.12
 the count not read
  asks_in_a_finally, its caller cancelled: stopped, and the job is stored
  asks_in_a_group, its caller cancelled: stopped, and the job is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
 the count compared
  asks_in_a_finally, its caller cancelled: cancelled, and nothing is stored
  asks_in_a_group, its caller cancelled: cancelled, and nothing is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
Python 3.13
 the count not read
  asks_in_a_finally, its caller cancelled: stopped, and the job is stored
  asks_in_a_group, its caller cancelled: cancelled, and nothing is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
 the count compared
  asks_in_a_finally, its caller cancelled: cancelled, and nothing is stored
  asks_in_a_group, its caller cancelled: cancelled, and nothing is stored
  in the cleanup of a cancelled task: stopped
  a stop raised once the timeout has passed: timed out
```
