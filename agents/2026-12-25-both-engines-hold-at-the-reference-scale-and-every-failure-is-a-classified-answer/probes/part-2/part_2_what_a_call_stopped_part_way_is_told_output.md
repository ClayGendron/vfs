# What part_2_what_a_call_stopped_part_way_is_told.py printed

Run on 2026-12-25 by [the probe beside this page](part_2_what_a_call_stopped_part_way_is_told.py), on in-memory SQLite. The first block is `dev` at `0b0dbfda`. The second is a copy with [the prototype](part_2_prototype.diff) and then [its extension](part_2_prototype_extension.diff) applied. The extension holds the flags of a line and a program stopped part way, of an `exec` whose transport failed, of the MCP carriers and of a warning about blocks that were not saved. The two columns after the kind are the severity and the flag; `class` is `ResultError.retry_class`.

On the tree the class ignores the flag, so the end of each line would read `(retry: transient)`.

```text
a line stopped part way, send 1                            vfs.timeout error retryable=False class=transient  Timed out: the line's deadline passed
a line stopped part way, send 2                            vfs.timeout error retryable=False class=transient  Timed out: the line's deadline passed
  the file holds                                           ['landed', 'landed']
a line stopped before its machine was made                 vfs.timeout error retryable=False class=transient  Timed out: the line's deadline passed
a line that ended by itself                                success=True exit=0
  a verb inside it that met a dropped transport            vfs.unavailable.backend warning retryable=True class=transient  Backend unavailable: dropped
a program whose end is not_started                         vfs.timeout error retryable=False class=transient  Timed out: the run's deadline passed before it started
a program whose end is deadline                            vfs.timeout error retryable=False class=transient  Timed out: the run's deadline passed
a transport that failed under stat                         vfs.unavailable.backend error retryable=False class=transient  Backend unavailable: the transport failed: the peer went away
a transport that failed under write                        vfs.unavailable.backend error retryable=False class=transient  Backend unavailable: the transport failed: the peer went away
a transport that failed under exec                         vfs.unavailable.backend error retryable=False class=transient  Backend unavailable: the transport failed: the peer went away
a sent tool call answered 400                              vfs.unavailable.backend retryable=no such field
a sent tool call answered 404                              vfs.unavailable.backend retryable=no such field
a sent tool call answered 408                              vfs.unavailable.backend retryable=no such field
a sent tool call answered 429                              vfs.unavailable.backend retryable=no such field
a tool that ran, its block not saved                       success=True the tool ran 1 time
  its warning                                              vfs.unavailable warning retryable=True class=transient  Unavailable: the store failed
```

```text
a line stopped part way, send 1                            vfs.timeout error retryable=False class=never  Timed out: the line's deadline passed
a line stopped part way, send 2                            vfs.timeout error retryable=False class=never  Timed out: the line's deadline passed
  the file holds                                           ['landed', 'landed']
a line stopped before its machine was made                 vfs.timeout error retryable=True class=transient  Timed out: the line's deadline passed
a line that ended by itself                                success=True exit=0
  a verb inside it that met a dropped transport            vfs.unavailable.backend warning retryable=True class=transient  Backend unavailable: dropped
a program whose end is not_started                         vfs.timeout error retryable=True class=transient  Timed out: the run's deadline passed before it started
a program whose end is deadline                            vfs.timeout error retryable=False class=never  Timed out: the run's deadline passed
a transport that failed under stat                         vfs.unavailable.backend error retryable=True class=transient  Backend unavailable: the transport failed: the peer went away
a transport that failed under write                        vfs.unavailable.backend error retryable=False class=never  Backend unavailable: the transport failed: the peer went away
a transport that failed under exec                         vfs.unavailable.backend error retryable=False class=never  Backend unavailable: the transport failed: the peer went away
a sent tool call answered 400                              vfs.unavailable.backend retryable=False
a sent tool call answered 404                              vfs.unavailable.backend retryable=True
a sent tool call answered 408                              vfs.unavailable.backend retryable=False
a sent tool call answered 429                              vfs.unavailable.backend retryable=True
a tool that ran, its block not saved                       success=True the tool ran 1 time
  its warning                                              vfs.unavailable warning retryable=False class=never  Unavailable: the store failed
```
