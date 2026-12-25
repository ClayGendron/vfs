# The output of `what_a_resumed_call_digests_as.py`

Run on 2026-12-25 at `0b0dbfda` with `timeout 400 uv run python what_a_resumed_call_digests_as.py`, on SQLite in memory. The log line about a system `default_authority` is left out.

```text
== each call stopped, saved, read back and made again, with a key of the resume's where the verb takes one
calls 34: equal step_digest 34
no key added 20: equal call_digest 20
a key added 14: equal call_digest 0; verbs ['copy', 'delete', 'edit', 'grant', 'mkdir', 'mkedge', 'move', 'restore', 'revoke', 'rmedge', 'write']
write-gated verbs that take no key: ['accept_body', 'add_member', 'chmod', 'destroy', 'remove_member', 'set_posture']
== a batch of which one mount refused
errors [['vfs.permission_denied'], ['vfs.permission_denied']] paths shown [['/a'], ['/a']]
step_digest of what was shown is equal with and without the key: True
step_digest of what was shown equals that of the public call: False
== a command of several calls, refused at its last
seeded 3
rm of three: status 1 files left ['/w/contracts/c']
== values that are nearly right, met by the prototype
an entry changed after it was built -> ValidationError | a ValueError: True
a path that does not resolve -> UnsavableCallError | a ValueError: True
an integer of 5,000 digits, encoded -> ValueError | a ValueError: True
an integer of 5,000 digits, digested -> ValueError | a ValueError: True
a limit of 5,000 digits, encoded -> ValueError | a ValueError: True
a subclass of Path is kept as Path
a changed body of an entry: same digest False
a NaN: equal False | same digest True
== a declared job through _demoted and through the door
Outcome keeps it: True
Rows[EntryRow] keeps it: False
Versions keeps it: True
a program is handed ['errors', 'job', 'ops', 'success'] | cleared ['errors', 'ops', 'success']
a plain answer has the same keys as the cleared one: True
```
