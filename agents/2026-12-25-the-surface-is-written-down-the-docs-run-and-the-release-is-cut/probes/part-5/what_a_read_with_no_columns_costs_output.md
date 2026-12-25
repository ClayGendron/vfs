Captured on 2026-12-25 by `timeout 280 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-5/what_a_read_with_no_columns_costs.py`: first on the tree at `0b0dbfda`, then with `PYTHONPATH` naming a copy of that tree with [the change this part describes](the_change_tried_in_a_copy.diff). Lines are cut at 330 characters.

# The tree at 0b0dbfda

## SQLite

- written: success=True, rows=10002
- system, one bytes file: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one text file: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one bytes file, columns={'data'}: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, 10,000 files: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=10003, rows=10000, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file: selects=3, of them on a body table=1, joining the bytes table=0, largest bind count=8, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one text file: selects=2, of them on a body table=1, joining the bytes table=0, largest bind count=5, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file, columns={'data'}: selects=2, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, 10,000 files: selects=2, of them on a body table=1, joining the bytes table=0, largest bind count=10005, rows=10000, bytes bodies=0, rows whose mask names data=0
- over MCP, /pixel.png: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, /r.pdf: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, a grep count prints: '/txt/0.md'

## Postgres 16

- written: success=True, rows=10002
- system, one bytes file: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one text file: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one bytes file, columns={'data'}: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, 10,000 files: selects=1, of them on a body table=1, joining the bytes table=0, largest bind count=10003, rows=10000, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file: selects=4, of them on a body table=1, joining the bytes table=0, largest bind count=5, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one text file: selects=3, of them on a body table=1, joining the bytes table=0, largest bind count=5, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file, columns={'data'}: selects=3, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, 10,000 files: selects=3, of them on a body table=1, joining the bytes table=0, largest bind count=10005, rows=10000, bytes bodies=0, rows whose mask names data=0
- over MCP, /pixel.png: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, /r.pdf: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, a grep count prints: '/txt/0.md'

# The copy with the change

## SQLite

- written: success=True, rows=10002
- system, one bytes file: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, one text file: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one bytes file, columns={'data'}: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, 10,000 files: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=10003, rows=10000, bytes bodies=409600, rows whose mask names data=100
- a named caller, one bytes file: selects=3, of them on a body table=1, joining the bytes table=1, largest bind count=8, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, one text file: selects=2, of them on a body table=1, joining the bytes table=1, largest bind count=7, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file, columns={'data'}: selects=2, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, 10,000 files: selects=2, of them on a body table=1, joining the bytes table=1, largest bind count=10007, rows=10000, bytes bodies=409600, rows whose mask names data=100
- over MCP, /pixel.png: blocks=['text', 'image'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, /r.pdf: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, a grep count prints: '/txt/0.md:1'

## Postgres 16

- written: success=True, rows=10002
- system, one bytes file: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, one text file: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=0, rows whose mask names data=0
- system, one bytes file, columns={'data'}: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=3, rows=1, bytes bodies=4096, rows whose mask names data=1
- system, 10,000 files: selects=1, of them on a body table=1, joining the bytes table=1, largest bind count=10003, rows=10000, bytes bodies=409600, rows whose mask names data=100
- a named caller, one bytes file: selects=4, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, one text file: selects=3, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=0, rows whose mask names data=0
- a named caller, one bytes file, columns={'data'}: selects=3, of them on a body table=1, joining the bytes table=1, largest bind count=5, rows=1, bytes bodies=4096, rows whose mask names data=1
- a named caller, 10,000 files: selects=3, of them on a body table=1, joining the bytes table=1, largest bind count=10005, rows=10000, bytes bodies=409600, rows whose mask names data=100
- over MCP, /pixel.png: blocks=['text', 'image'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, /r.pdf: blocks=['text'], 'data' in the row=False, errors=['vfs.unavailable']
- over MCP, a grep count prints: '/txt/0.md:1'
