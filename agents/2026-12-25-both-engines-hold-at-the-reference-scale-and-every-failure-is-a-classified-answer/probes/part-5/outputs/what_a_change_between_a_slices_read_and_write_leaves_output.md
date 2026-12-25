# Output of `what_a_change_between_a_slices_read_and_write_leaves.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite
  today edit: the change waited for the slice
  today delete: the change waited for the slice
  today purge: the change waited for the slice
  today its folder moved: the change waited for the slice
  three edit: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['NEW [n](/new.md)']; links=['/new.md']]
  three delete: pass=True left [deleted chunked=False; chunks=[]; links=[]] after one more pass=True [deleted chunked=False; chunks=[]; links=[]]
  three purge: pass=True left [no row; chunks=[]; links=[]] after one more pass=True [no row; chunks=[]; links=[]]
  three its folder moved: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['OLD [r](rel.md)']; links=['/e/rel.md']]
  today slices=10 a write begun in slice 1 was answered with (slice, success)=(10, True); statements from slice 1 to slice 9: 89, BEGINs seen: 9
  three slices=11 a write begun in slice 1 was answered with (slice, success)=(3, True); statements from slice 1 to slice 9: 104, BEGINs seen: 18
## asyncpg
  today edit: pass=True left [live chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']] after one more pass=True [live chunked=True; chunks=['NEW [n](/new.md)']; links=['/new.md']]
  today delete: pass=True left [deleted chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']] after one more pass=True [deleted chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']]
  today purge: pass=True left [no row; chunks=['OLD [r](rel.md)']; links=[]] after one more pass=True [no row; chunks=['OLD [r](rel.md)']; links=[]]
  today its folder moved: pass=True left [live chunked=True; chunks=['OLD [r](rel.md)']; links=[]] after one more pass=True [live chunked=True; chunks=['OLD [r](rel.md)']; links=[]]
  three edit: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['NEW [n](/new.md)']; links=['/new.md']]
  three delete: pass=True left [deleted chunked=False; chunks=[]; links=[]] after one more pass=True [deleted chunked=False; chunks=[]; links=[]]
  three purge: pass=True left [no row; chunks=[]; links=[]] after one more pass=True [no row; chunks=[]; links=[]]
  three its folder moved: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['OLD [r](rel.md)']; links=['/e/rel.md']]
  today slices=11 a write begun in slice 1 was answered with (slice, success)=(2, True); statements from slice 1 to slice 9: 56, BEGINs seen: 0
  three slices=11 a write begun in slice 1 was answered with (slice, success)=(1, True); statements from slice 1 to slice 9: 64, BEGINs seen: 0
## psycopg
  today edit: pass=True left [live chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']] after one more pass=True [live chunked=True; chunks=['NEW [n](/new.md)']; links=['/new.md']]
  today delete: pass=True left [deleted chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']] after one more pass=True [deleted chunked=False; chunks=['OLD [r](rel.md)']; links=['/d/rel.md']]
  today purge: pass=True left [no row; chunks=['OLD [r](rel.md)']; links=[]] after one more pass=True [no row; chunks=['OLD [r](rel.md)']; links=[]]
  today its folder moved: pass=True left [live chunked=True; chunks=['OLD [r](rel.md)']; links=[]] after one more pass=True [live chunked=True; chunks=['OLD [r](rel.md)']; links=[]]
  three edit: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['NEW [n](/new.md)']; links=['/new.md']]
  three delete: pass=True left [deleted chunked=False; chunks=[]; links=[]] after one more pass=True [deleted chunked=False; chunks=[]; links=[]]
  three purge: pass=True left [no row; chunks=[]; links=[]] after one more pass=True [no row; chunks=[]; links=[]]
  three its folder moved: pass=True left [live chunked=False; chunks=[]; links=[]] after one more pass=True [live chunked=True; chunks=['OLD [r](rel.md)']; links=['/e/rel.md']]
  today slices=11 a write begun in slice 1 was answered with (slice, success)=(2, True); statements from slice 1 to slice 9: 64, BEGINs seen: 0
  three slices=11 a write begun in slice 1 was answered with (slice, success)=(1, True); statements from slice 1 to slice 9: 72, BEGINs seen: 0
```
