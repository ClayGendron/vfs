# What a surrogate in an exec answers

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, by [the probe](what_a_surrogate_in_an_exec_answers.py). The runner is the recording storage of the tests, mounted at `/run`, so what reaches a storage is seen.

```text
path: vfs.invalid 'Invalid: Path contains lone surrogate: U+D800'; the runner was called: False
args: served; the runner was called: True
arguments, a value: served; the runner was called: True
arguments, a name: served; the runner was called: True
cwd: vfs.invalid 'Invalid: exec cwd: Path contains lone surrogate: U+D800'; the runner was called: False
env, a name: served; the runner was called: True
env, a value: served; the runner was called: True
```
