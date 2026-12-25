# Output of `what_a_limit_around_a_failed_task_group_sees.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, on three versions of Python.

```
python 3.13.18
group  then limit
    plain  ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
    owed   ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
limit  then group
    plain  ['TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
    owed   ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
group  then cancel
    plain  ["the group's error", 'cancelled', 'requests left=1']
    today  ["the group's error", 'cancelled', 'requests left=1']
    owed   ["the group's error", 'cancelled', 'requests left=1']
python 3.11.18
group  then limit
    plain  ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
limit  then group
    plain  ['TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
group  then cancel
    plain  ["the group's error", 'cancelled', 'requests left=1']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=1']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=1']
python 3.12.3
group  then limit
    plain  ["the group's error", 'TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
limit  then group
    plain  ['TimeoutError', 'returned', 'requests left=0']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=0']
group  then cancel
    plain  ["the group's error", 'cancelled', 'requests left=1']
    today  ["the group's error", 'went on inside the limit', 'returned', 'requests left=1']
    owed   ["the group's error", 'went on inside the limit', 'returned', 'requests left=1']
```
