# Output of `what_a_cancelled_tree_raises.py`

Run on 2026-12-25 against the tree at `0b0dbfda`. How many attempts are in hand at the cancellation varies with the load of the machine.

```
today
tree over 2 mounts: (attempts in hand, raised) -> {(1, "CancelledError('mine',)"): 4, (5, "CancelledError('mine',)"): 2, (4, "CancelledError('mine',)"): 2, (3, "CancelledError('mine',)"): 2, (2, 'CancelledError()'): 2}
grep over 2 mounts: (attempts in hand, raised) -> {(1, "CancelledError('mine',)"): 6, (3, "CancelledError('mine',)"): 2, (2, "CancelledError('mine',)"): 2, (0, "CancelledError('mine',)"): 1, 'ended before the cancellation': 1}
two attempts gathered; cancel a, cancel b: [('a',)] returned
the cancellation of the caller raised
tree over 2 mounts: (attempts in hand, raised) -> {(1, "CancelledError('mine',)"): 4, (5, "CancelledError('mine',)"): 2, (4, "CancelledError('mine',)"): 2, (3, "CancelledError('mine',)"): 2, (2, "CancelledError('mine',)"): 2}
grep over 2 mounts: (attempts in hand, raised) -> {(1, "CancelledError('mine',)"): 6, (3, "CancelledError('mine',)"): 2, (2, "CancelledError('mine',)"): 2, 'ended before the cancellation': 2}
two attempts gathered; cancel a, cancel b: [('a',)] cancelled
```
