Captured at `0b0dbfda` on 2026-12-25 by `timeout 400 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/what_the_documents_guide_would_print.py`, and once more with the word `postgres`. The first run is whole; the second is given as its difference from the first.

## In memory, and the last three on a SQLite file

### write

```text
write success: 4 files (4 created)
```

### ls prints

```text
/reports/budget.xlsx
/reports/deck.pptx
/reports/handbook.pdf
/reports/plan.docx
```

### render_status by row

```text
[('/reports/budget.xlsx', 'bytes', 'pending', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'), ('/reports/deck.pptx', 'bytes', 'pending', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'), ('/reports/handbook.pdf', 'bytes', 'pending', 'application/pdf'), ('/reports/plan.docx', 'bytes', 'pending', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')]
```

### read while pending

```text
[binary /reports/handbook.pdf application/pdf 1204B v1]

WARNING /reports/handbook.pdf: Unavailable: the binary awaits a rendering; run rebuild — Retry shortly; the resource is temporarily unavailable. (retry: transient)
```
```text
[('vfs.unavailable', 'warning', 'Unavailable: the binary awaits a rendering; run rebuild', True)]
```
```text
True
```
```text
True
```

### grep while pending

```text
'(no matches)'
```
```text
[]
```
```text
0
```

### search while pending

```text
'(no matches)\n\nWARNING mount /: Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh — Retry shortly; the resource is temporarily unavailable. (retry: transient)'
```
```text
[('vfs.unavailable', 'warning', 'Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh', True)]
```
```text
0
```

### refresh before any rebuild

```text
[('vfs.unavailable', 'error', 'Unavailable: no index is published yet; run rebuild', False)]
```

### rebuild

```text

```
```text
rendered=4 empty=0 unsupported=0 failed=0 cached=0 unrendered=0
```

### read handbook.pdf

```text
[binary /reports/handbook.pdf application/pdf 1204B v1]
<!-- page 1 -->
Refunds are paid within thirty days.

<!-- page 2 -->

<!-- page 3 -->
Returns are free.

```

### read plan.docx

```text
[binary /reports/plan.docx application/vnd.openxmlformats-officedocument.wordprocessingml.document 36629B v1]
# Plan

The refund desk opens in March.

```

### read deck.pptx

```text
[binary /reports/deck.pptx application/vnd.openxmlformats-officedocument.presentationml.presentation 29092B v1]
<!-- slide 1 -->

## Refunds

Paid in thirty days

<!-- slide 2 -->

## Next

Returns

```

### read budget.xlsx

```text
[binary /reports/budget.xlsx application/vnd.openxmlformats-officedocument.spreadsheetml.sheet 5311B v1]
<!-- sheet 1: Budget -->

## Budget

|  | A | B |
| --- | --- | --- |
| 1 | Refunds | 1200 |

<!-- sheet 2: Notes -->

## Notes

|  | A |
| --- | --- |
| 1 | none |

```

### grep

```text
/reports/budget.xlsx:7:| 1 | Refunds | 1200 |
/reports/deck.pptx:3:## Refunds
/reports/handbook.pdf:2:Refunds are paid within thirty days.
```

### grep -i thirty

```text
/reports/deck.pptx:5:Paid in thirty days
/reports/handbook.pdf:2:Refunds are paid within thirty days.
```

### search

```text
/reports/budget.xlsx  #1
/reports/budget.xlsx:1-15
>
> |  | A | B |
> | --- | --- | --- |
> | 1 | **Refunds** | 1200 |
/reports/deck.pptx  #2
/reports/deck.pptx:1-11
> <!-- slide 1 -->
>
> ## **Refunds**
/reports/handbook.pdf  #3
/reports/handbook.pdf:1-7
> <!-- page 1 -->
> **Refunds** are paid within thirty days.
>
> <!-- page 2 -->
/reports/plan.docx  #4
/reports/plan.docx:1-3
> # Plan
>
> The refund desk opens in March.
```

### bytes back equal

```text
True
```
```text
[binary /reports/handbook.pdf ? ?B v1]
```

### write again

```text
write success: 1 file

  unchanged /reports/handbook.pdf
```
```text
ok
```

### write new

```text
write success: 1 file

  updated /reports/handbook.pdf
```
```text
pending
```

### grep of the replaced file

```text
'/reports/deck.pptx:5:Paid in thirty days'
```

### refresh

```text

```
```text
rendered=1 empty=0 unsupported=0 failed=0 cached=0 unrendered=0
```
```text
/reports/handbook.pdf:2:Refunds take forty days.
```

### edit

```text
ERROR /reports/handbook.pdf: Wrong kind: binary body; replace the bytes through write — Check the entry's kind with stat and use a verb that applies to it. (retry: never)
```
```text
[('vfs.wrong_kind', 'error', 'Wrong kind: binary body; replace the bytes through write', False)]
```

### refresh with four that have no text

```text

```
```text
rendered=0 empty=1 unsupported=1 failed=2 cached=0 unrendered=0
```

### read photo.png

```text
[binary /reports/photo.png image/png 48B v1]

WARNING /reports/photo.png: Unsupported: no text rendering (unsupported) — This mount does not support the verb; target a mount that does. (retry: never)
```
```text
[('vfs.unsupported', 'warning', 'Unsupported: no text rendering (unsupported)', False)]
```
```text
unsupported
```

### read locked.pdf

```text
[binary /reports/locked.pdf application/pdf 1003B v1]

WARNING /reports/locked.pdf: Unsupported: no text rendering (encrypted) — This mount does not support the verb; target a mount that does. (retry: never)
```
```text
[('vfs.unsupported', 'warning', 'Unsupported: no text rendering (encrypted)', False)]
```
```text
encrypted
```

### read broken.pdf

```text
[binary /reports/broken.pdf application/pdf 16B v1]

WARNING /reports/broken.pdf: Unsupported: no text rendering (corrupt) — This mount does not support the verb; target a mount that does. (retry: never)
```
```text
[('vfs.unsupported', 'warning', 'Unsupported: no text rendering (corrupt)', False)]
```
```text
corrupt
```

### read blank.pdf

```text
[binary /reports/blank.pdf application/pdf 431B v1]
```
```text
[]
```
```text
empty
```

### two rebuilds at once

```text
[[], [('vfs.conflict', 'error', 'Conflict: an index run is already running (lease heartbeat 0s ago); retry after it finishes', True)]]
```

### read where the extra is missing

```text
[binary /a.pdf application/pdf 1204B v1]

WARNING /a.pdf: Unsupported: no text rendering (unavailable) — This mount does not support the verb; target a mount that does. (retry: never)
```
```text
[('vfs.unsupported', 'warning', 'Unsupported: no text rendering (unavailable)', False)]
```

### refresh once the extra is there

```text
None
```
```text
unavailable
```

### rebuild once the extra is there

```text
rendered=1 empty=0 unsupported=0 failed=0 cached=0 unrendered=0
```
```text
ok
```

## On Postgres 16: what differs

````text
55c55
< '(no matches)\n\nWARNING mount /: Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh — Retry shortly; the resource is temporarily unavailable. (retry: transient)'
---
> '(no matches)\n\nWARNING mount /: Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh — Retry shortly; the resource is temporarily unavailable. (retry: transient)\nINFO mount /: Unavailable: no embedding provider is configured; the lexical leg alone answered — Retry shortly; the resource is temporarily unavailable. (retry: transient)'
58c58
< [('vfs.unavailable', 'warning', 'Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh', True)]
---
> [('vfs.unavailable', 'info', 'Unavailable: no embedding provider is configured; the lexical leg alone answered', False), ('vfs.unavailable', 'warning', 'Unavailable: 4 binaries in scope are still pending a rendering and not searched; run refresh', True)]
124c124
< [binary /reports/budget.xlsx application/vnd.openxmlformats-officedocument.spreadsheetml.sheet 5311B v1]
---
> [binary /reports/budget.xlsx application/vnd.openxmlformats-officedocument.spreadsheetml.sheet 5310B v1]
178,182c178,179
< /reports/plan.docx  #4
< /reports/plan.docx:1-3
< > # Plan
< >
< > The refund desk opens in March.
---
> 
> INFO mount /: Unavailable: no embedding provider is configured; the lexical leg alone answered — Retry shortly; the resource is temporarily unavailable. (retry: transient)
(the last three steps run on SQLite alone)
````
