# Output of `the_place_at_the_stop_and_on_the_walk.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory. A place is one group for each host that is answering, joined by `:`. A group is the number of the request, the verb call within it, and the steps let through in that call.

| Case | First draft: at the stop | on the walk | Decided: at the stop | on the walk |
|---|---|---|---|---|
| a script that `exec` runs, stopped at its copy | 0.1.1:4.1.0 | 0.1.0:4.1.0 | 4.1.0 | 4.1.0 |
| an `edit`, whose preview reads | 3.1.2 | 3.1.0 | 3.1.0 | 3.1.0 |
| `count --help` behind a pipe, asked about for its `exec` | not asked | not asked | not asked | not asked |
| a tool with no pipe, stopped at its own write | 3.1.0 | 3.1.1 | 3.1.1 | 3.1.1 |
| a script by its path, stopped at its copy | 2.1.2:4.1.0 | 2.1.2:4.1.0 | 2.1.2:4.1.0 | 2.1.2:4.1.0 |
| a script behind a pipe, stopped at its copy | 4.1.2:4.1.0 | 4.1.2:4.1.0 | 4.1.2:4.1.0 | 4.1.2:4.1.0 |
| a script by `bash`, stopped at its copy | 1.1.1:4.1.0 | 1.1.1:4.1.0 | 1.1.1:4.1.0 | 1.1.1:4.1.0 |

The printed fact of a line whose question could not be stored, `retryable` false in each:

- `vfs.unavailable`: ERROR: Unavailable: this call cannot be stopped to wait for an answer: its question could not be stored, so that step was not done; what ran before it stays done, and the line is not to be run again whole — Retry shortly; the resource is temporarily unavailable. (retry: transient)
- `vfs.internal`: ERROR: Internal error: this call cannot be stopped to wait for an answer: its question could not be stored, so that step was not done; what ran before it stays done, and the line is not to be run again whole — Report this failure; retrying the same request is unlikely to help. (retry: never)
- `vfs.permission_denied.policy`: ERROR: Refused by a policy: this call cannot be stopped to wait for an answer: its question could not be stored, so that step was not done; what ran before it stays done, and the line is not to be run again whole — A rule of this file system refused this step, so nothing was changed. Do not retry it or make the change another way. (retry: never)

The status `exec` gives a failure of each kind:

- `vfs.conflict`: 126
- `vfs.internal`: 126
- `vfs.permission_denied.policy`: 126
- `vfs.timeout`: 124
