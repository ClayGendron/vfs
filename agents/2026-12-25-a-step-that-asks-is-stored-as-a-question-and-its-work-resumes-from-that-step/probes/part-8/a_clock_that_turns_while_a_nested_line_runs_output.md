# Output of `a_clock_that_turns_while_a_nested_line_runs.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory. Every second is one of the probe's own clocks.

| Seconds spent before the script starts | The line must end by | The script must end by |
|---|---|---|
| 0 | 60 | 30 |
| 12 | 60 | 42 |
| 40 | 60 | 60 |

A replay of 50 seconds and then a live part of 25, inside a script, where the walk may take 60:

- each limit left as it was opened: timed out at 31
- each open limit moved when the entries run out: came to its end
