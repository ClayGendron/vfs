# Output of `a_call_sent_again_under_a_jobs_key.py`

Run on 2026-12-25 at `609f1f52`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
a key made from a job's id: 64 characters, violation: None
changing verbs that take no key: ['accept_body', 'add_member', 'chmod', 'destroy', 'remove_member', 'set_posture']
the verbs with the parameter are KEYED_OPS: True
== the caller keyed the call, and the resume adds a vid as if_vid
  carried out: True []
  the caller's own resend: False ['vfs.invalid: Invalid: request_key was sent before with other arguments, and a key names one call']
== an append, sent twice under the job's key
  first: True []
  second: True ['vfs.replayed: Replayed']
  body: ['two', '+']
  the same key as ann through a service: ran
  the same key as bob: ran
== the same with a policy, which looks the key up before it asks
  an append under it again: True ['vfs.replayed: Replayed']
== a refused call keeps nothing
  edit that finds no text: False ['vfs.invalid: Invalid: old_string not found in file content.']
  the same edit under the same key: True []
== where a key cannot be sent
  a mount that keeps none: False ['vfs.unsupported: Unsupported: the storage mounted here keeps no answers, so a call there cannot carry a request_key']
  a copy across mounts: False ['vfs.cross_mount: Crosses a mount boundary: a keyed copy stays within one mount; send the pair without request_key']
```
