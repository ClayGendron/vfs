# What a batch that was not carried out says: output

Run on 2026-12-25 at `e7c28eb9`, whose `src/` is that of `0b0dbfda`.

```text
1 paths away
   the facts alone
      error True; 2 lines
      | write errors:
      |   ERROR /b/0.md: Unavailable — Retry shortly; the resource is temporarily unavailable. (retry: transient)
      names /a/x.md: False
   the whole first
      error True; 3 lines
      | write errors:
      |   ERROR /a/x.md: Unavailable: no part of this call was carried out; make the whole call again as it was — Retry shortly; the resource is temporarily unavailable. (retry: transient)
      |   ERROR /b/0.md: Unavailable — Retry shortly; the resource is temporarily unavailable. (retry: transient)
      names /a/x.md: True
1000 paths away
   the facts alone
      error True; 3 lines
      | write errors:
      |   ERROR /b/0.md: Unavailable — Retry shortly; the resource is temporarily unavailable. (retry: transient)
      |   ERROR: 999 more vfs.unavailable error(s) rolled up at the wire boundary — Retry shortly; the resource is temporarily unavailable. (retry: transient) [+999 more rolled up]
      names /a/x.md: False
   the whole first
      error True; 3 lines
      | write errors:
      |   ERROR /a/x.md: Unavailable: no part of this call was carried out; make the whole call again as it was — Retry shortly; the resource is temporarily unavailable. (retry: transient)
      |   ERROR: 1000 more vfs.unavailable error(s) rolled up at the wire boundary — Retry shortly; the resource is temporarily unavailable. (retry: transient) [+1000 more rolled up]
      names /a/x.md: True
a fact above a question, by its message: 'Unavailable' | with its path: '/b/x.md: Unavailable'
```
