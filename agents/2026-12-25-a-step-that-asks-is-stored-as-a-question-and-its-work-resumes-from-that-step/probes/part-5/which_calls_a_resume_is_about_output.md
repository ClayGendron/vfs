# Output of `which_calls_a_resume_is_about.py`

Run on 2026-12-25 at `609f1f52`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
== one edit under a policy that calls the file system, log=True
  success: True
   | read | asked by a policy | let through | not it
   | write | asked by a policy | let through | not it
   | stat | inside within | let through | not it
   | edit | plain | let through | the lone call
== one edit under a policy that calls the file system, log=False
  success: True
   | read | asked by a policy | let through | not it
   | write | asked by a policy | let through | not it
   | stat | inside within | let through | not it
   | edit | plain | let through | the lone call
== a keyed write over two mounts, the second of which is away as it is written
  the first send: False [('vfs.unavailable.backend', 'Backend unavailable: the transport failed: gone', 'retryable', False, 'transient')] ; shown to the policy: ['/a.md', '/other/b.md']
== the same, sent again while a lookup fails
  a transport that failed: False [('vfs.replayed', 'Replayed', 'retryable', False, 'never'), ('vfs.unavailable.backend', 'Backend unavailable: the transport failed: gone', 'retryable', False, 'transient')] ; policies asked: 0
  a database that is away: False [('vfs.unavailable', 'Unavailable: write failed: the database is away', 'retryable', True, 'transient')] ; policies asked: 1
== the same, sent again with both lookups answering
  the second send: True [('vfs.replayed', 'Replayed', 'retryable', False, 'never'), ('vfs.replayed', 'Replayed', 'retryable', False, 'never')] ; shown to the policy: ['/other/b.md']
  the version of /a.md: 1
  the version of /other/b.md: 1
  other arguments under the key: False [('vfs.invalid', 'Invalid: request_key was sent before with other arguments, and a key names one call', 'retryable', False, 'never')]
```
