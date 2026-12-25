# Output of `what_two_cancellers_each_see.py`

Run on 2026-12-25 against the tree at `0b0dbfda`. Python 3.11.18 printed the same lines after its first.

```
python 3.13.18, anyio 4.16.0
caller swallows; cancel a, cancel b
    plain  ["first('a',)", "second('b',)", 'cancelled']
    today  ["first('a',)", 'returned']
    owed   ["first('a',)", "second('b',)", 'cancelled']
caller swallows; cancel -, cancel -
    plain  ['first()', 'second()', 'cancelled']
    today  ['first()', 'returned']
    owed   ['first()', 'second()', 'cancelled']
scope inside; cancel -, scope
    plain  ['cancelled']
    today  ['cancelled']
    owed   ['cancelled']
scope inside; scope, cancel -
    plain  ['past the scope', 'cancelled']
    today  ['cancelled']
    owed   ['cancelled']
scope inside; cancel a, scope
    plain  ['cancelled']
    today  ['cancelled']
    owed   ['cancelled']
scope inside; scope alone
    plain  ['past the scope', 'returned']
    today  ['past the scope', 'returned']
    owed   ['past the scope', 'returned']
scope in except; cancel a, scope
    plain  ['cancelled']
    today  ['cancelled']
    owed   ['cancelled']
scope in except; scope, cancel a
    plain  ['past the scope', 'cancelled']
    today  ['cancelled']
    owed   ['cancelled']
limit around scope; limit, scope
    plain  ['TimeoutError', 'went on', 'returned']
    today  ['TimeoutError', 'went on', 'returned']
    owed   ['TimeoutError', 'went on', 'returned']
limit around scope; scope, limit
    plain  ['past the scope', 'TimeoutError', 'went on', 'returned']
    today  ['TimeoutError', 'went on', 'returned']
    owed   ['TimeoutError', 'went on', 'returned']
scope around limit; limit, scope
    plain  ['TimeoutError', 'went on', 'returned']
    today  ['went on', 'returned']
    owed   ['TimeoutError', 'went on', 'returned']
scope around limit; scope, limit
    plain  ['went on', 'returned']
    today  ['went on', 'returned']
    owed   ['went on', 'returned']
cancellations taken by one wait of 1,000 turns under a cancelled scope
    today  1001
    owed   1
```
