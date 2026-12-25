# Output of `a_proof_that_fails_on_one_mount.py`

Run on 2026-12-25 at `e7c28eb9`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
== both mounts answer
  shown to the policy: [['/a.md', '/other/b.md']]
   vfs.permission_denied.policy | None | retryable False | never
== the transport of /other fails while the rights are proved
  shown to the policy: [['/a.md']]
   vfs.permission_denied.policy | /a.md | retryable False | never
   vfs.unavailable.backend | /other | retryable False | transient
== ann may only read /other, and /a.md was changed by somebody else
  shown to the policy: [['/a.md']]
   vfs.permission_denied.policy | /a.md | retryable False | never
   vfs.permission_denied | /other/b.md | retryable False | never
== ann may write to /other again
  shown to the policy: [['/a.md', '/other/b.md']]
   vfs.permission_denied.policy | None | retryable False | never
== the three steps
  the second shows the first's paths: False ; the third does: True
  /a.md at the third has the vid of the first: False ; of the second: True
```
