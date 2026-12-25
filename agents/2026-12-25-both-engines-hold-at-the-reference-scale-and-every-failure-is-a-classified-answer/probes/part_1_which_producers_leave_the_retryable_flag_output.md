# What part_1_which_producers_leave_the_retryable_flag.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, by [the probe beside this page](part_1_which_producers_leave_the_retryable_flag.py). Paths are under `src/vfs/`.

```text
## backend_unavailable: 17 calls, 16 at the default
  base.py:4372  default
  base.py:6712  default
  cursor.py:218  default
  kernel_store/store.py:766  default
  kernel_store/store.py:839  default
  mcp_servers/directory.py:149  default
  mounts.py:773  default
  mounts.py:420  default
  mounts.py:443  default
  mounts.py:470  default
  storage/backends/database/core.py:255  default
  storage/backends/database/core.py:266  True
  storage/dispatch.py:145  default
  sync.py:1104  default
  sync.py:1086  default
  sync.py:1095  default
  views.py:151  default
## busy: 1 calls, 1 at the default
  base.py:6432  default
## cancelled: 1 calls, 1 at the default
  shell/budgets.py:254  default
## kind not written as a member: 18 calls, 17 at the default
  base.py:3827  kind: default
  base.py:4366  kind: default
  mcp/testing.py:454  ErrorKind.truncated if decoded.exceeded_budget else ErrorKind.internal: default
  mcp_servers/batch.py:180  opened.kind: default
  mcp_servers/batch.py:337  fetched.error_kind: default
  mcp_servers/call.py:493  refusal.error_kind: default
  mcp_servers/call.py:356  outcome.error_kind: default
  mcp_servers/call.py:417  kind: default
  mcp_servers/directory.py:529  opened.kind: default
  mcp_servers/directory.py:1038  fetched.error_kind: default
  mcp_servers/fanout.py:851  opened.kind: default
  programs/words.py:300  answer.kind: default
  rewind.py:919  kind: default
  shell/host.py:756  _FAILURE_KIND.get(kind, ErrorKind.internal): default
  storage/backends/database/point_reads.py:300  kind: retryable
  storage/backends/database/replays.py:495  kind: default
  tool_context.py:2156  kind: default
  tool_edges.py:306  opened.kind: default
## timeout: 4 calls, 4 at the default
  mcp_servers/batch.py:334  default
  shell/budgets.py:256  default
  tool_input.py:314  default
  tool_input.py:320  default
## unavailable: 56 calls, 34 at the default
  base.py:1291  True
  base.py:1439  default
  base.py:1692  default
  base.py:1685  default
  base.py:2837  default
  base.py:6960  True
  kernel_store/sessions.py:554  default
  kernel_store/sessions.py:803  default
  kernel_store/sessions.py:806  default
  kernel_store/store.py:1072  default
  kernel_store/store.py:395  default
  kernel_store/store.py:1061  True
  kernel_store/store.py:756  True
  kernel_store/store.py:321  True
  manual_search.py:654  default
  mcp_servers/fanout.py:226  default
  pairs.py:672  default
  programs/caller_files.py:1023  default
  programs/words.py:208  True
  session_records.py:495  retryable
  storage/backends/database/acceptance.py:177  False
  storage/backends/database/backend.py:1734  default
  storage/backends/database/backend.py:2259  default
  storage/backends/database/core.py:274  True
  storage/backends/database/embed.py:664  default
  storage/backends/database/embed.py:691  True
  storage/backends/database/engine.py:598  default
  storage/backends/database/engine.py:637  default
  storage/backends/database/engine.py:431  default
  storage/backends/database/engine.py:729  default
  storage/backends/database/engine.py:992  default
  storage/backends/database/indexing.py:185  False
  storage/backends/database/indexing.py:647  False
  storage/backends/database/indexing.py:651  False
  storage/backends/database/indexing.py:330  default
  storage/backends/database/indexing.py:461  True
  storage/backends/database/integrity.py:484  False
  storage/backends/database/integrity.py:240  default
  storage/backends/database/maintenance.py:693  True
  storage/backends/database/maintenance.py:400  True
  storage/backends/database/maintenance.py:867  False
  storage/backends/database/maintenance.py:955  entries is None
  storage/backends/database/point_reads.py:358  default
  storage/backends/database/render.py:446  True
  storage/backends/database/replays.py:439  default
  storage/backends/database/retention.py:106  False
  storage/backends/database/schemas.py:186  default
  storage/backends/database/schemas.py:204  default
  storage/backends/database/schemas.py:167  default
  storage/backends/database/schemas.py:173  default
  storage/backends/database/signals.py:232  default
  storage/backends/database/write_checks.py:193  False
  tool_input.py:709  default
  tool_input.py:652  default
  views.py:157  default
  views.py:154  default
## the line of three kinds built with the default flag
retryable=False retry_class=transient: ERROR: Timed out: x — Retry with a longer deadline or a narrower scope. (retry: transient)
retryable=False retry_class=transient: ERROR: Backend unavailable: x — Check the mount's backend connection, then retry. (retry: transient)
retryable=False retry_class=transient: ERROR: Busy: x — Remove the mount first, then retry. (retry: transient)
```
