# Output of `part_4_a_nul_a_reply_drawn_again_and_a_failed_save_on_each_engine.py`

Run on 2026-12-13 on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` at `e5452672`, and run again with its two sections of round 2 at `62c2fcee`, which printed the earlier sections unchanged; whose `src/` equals `dev` at `63e83d8d`, with `uv run --no-sync python <the probe>` from the repository root: SQLite on a file in a temporary directory, and Postgres 16 in the schema `probe_part_4_amend`, with pgvector installed inside that schema, dropped when done. The cut, the shares and the drawing again are the stand-ins the probe defines, not code of `dev`; the lines, the writes, the reads, `cat`, `tail`, `wc`, `grep` and `sed` are `dev` as it is.

## SQLite, a file

### H1: a stream that holds U+0000, saved as `data`

- `cat` of a bytes file of 20,000 lines with a NUL on each, by ann: 228,893 characters, NUL in it: True
- the kernel's cut: head 32,608 characters, reply stream 32,765 <= 32,768: True; N=196,285, R=16,935
- the draft's save, as `content`: vfs.invalid, 0 statements
- the amended save, as `data` (the stream's UTF-8): ok, 26 statements
- read back by ann with no `columns`: source 'bytes', content None, data None
- read back by ann with `columns={'data'}`: data equals the stream's UTF-8: True
- `cat` of the saved file equals the stream: True
- `tail -n 16935` of it equals the rows the reply left out: True
- `wc -l`, `grep -c quokkaword` and `sed -n 3p` of it: '20000\n1\nrow 3\x00x\n'

### H1: a stream with bytes that are not UTF-8, saved as `content`

- 76,880 bytes printed, 76,880 characters in the `Run`, U+FFFD in it: True; saved as `content`: ok, 23 statements
- read back equals the reply's stream: True; its UTF-8 is 100,876 bytes for 76,880 printed
- `tail -n 3406` equals the rows the reply left out: True

### H2: a kernel-cut reply drawn again with a budget, per stream

- `seq 1 100000` with output_bytes 100,000: stdout 98,345, stderr 'bash: the line stopped at its output_bytes budget of 100000\n', status 137, facts 1
- the kernel's reply: stdout 32,704 + stderr 60 = 32,764 <= 32,768; stderr kept whole: True
- today's `to_str(budget=32768)` of that reply: 32,761 characters; stderr line in it: False; the path in it: False
- drawn again at 32,768, `to_str`: 32,765 <= 32,768: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- drawn again at 32,768 less the served status line: 32,745 <= 32,749: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- drawn again at 8,000: 7,995 <= 8,000: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- both streams past half: the kernel's reply 16,380 + 16,380 = 32,760
- drawn again at 12,000: 11,990 <= 12,000: True; both paths named: True; stdout `tail -n 28611` exact: True; stderr `tail -n 28611` exact: True

### H3: a save that fails, its reply cut again with the not-saved hint

- the first save: ok

| failed save | kind | the draft: hint swapped, stream characters | over the share | amended: cut again, stream characters | within 32,768 |
|---|---|---|---|---|---|
| a name that stands | `vfs.exists` | 32,766 | -2 | 32,766 | True |
| a folder the permissions hold at `read` | `vfs.read_only` | 32,769 | 1 | 32,764 | True |
| `output` that is a file | `vfs.wrong_kind` | 32,770 | 2 | 32,765 | True |

- every kind of 29, the widest `vfs.invalid.unindexable_pattern`, cut again: one stream at most 32,767; both streams cut at most 32,766
- two entries in one save, the second's name standing: vfs.exists; the first written: False
- two entries in one save, one `content` and one `data`: ok

### Round 2, L8: a run of two short streams and a fact drawn at every budget

- the run: stdout 60, stderr 50, facts 103, whole text 214
- without the round-2 rule: budgets 1 to 215; drawn text longer than the whole text at 213 budgets, by at most 137; longer than a budget the facts and the marker lines of every stream past its share fit at 0
- with the round-2 rule: budgets 1 to 215; drawn text longer than the whole text at 0 budgets, by at most 0; longer than a budget the facts and the marker lines of every stream past its share fit at 0

### Round 2, L9: the projection's floor with a marker for each stream the shares cut

- the run: stdout 13,893, stderr 14,001, facts 296; one joined marker 110; a room of 408, the facts and one marker
- today's floor, one joined marker at that room: text 557 <= 408: False; markers drawn: 2
- the round-2 floor at that room: text 249 <= 408: True; markers drawn: 1
- today's floor, every room from 296 to 895: rooms the text passes: 149, from 408 to 556
- the round-2 floor, every room from 296 to 895: rooms the text passes: 0

## Postgres 16

### H1: a stream that holds U+0000, saved as `data`

- `cat` of a bytes file of 20,000 lines with a NUL on each, by ann: 228,893 characters, NUL in it: True
- the kernel's cut: head 32,608 characters, reply stream 32,765 <= 32,768: True; N=196,285, R=16,935
- the draft's save, as `content`: vfs.invalid, 0 statements
- the amended save, as `data` (the stream's UTF-8): ok, 22 statements
- read back by ann with no `columns`: source 'bytes', content None, data None
- read back by ann with `columns={'data'}`: data equals the stream's UTF-8: True
- `cat` of the saved file equals the stream: True
- `tail -n 16935` of it equals the rows the reply left out: True
- `wc -l`, `grep -c quokkaword` and `sed -n 3p` of it: '20000\n1\nrow 3\x00x\n'

### H1: a stream with bytes that are not UTF-8, saved as `content`

- 76,880 bytes printed, 76,880 characters in the `Run`, U+FFFD in it: True; saved as `content`: ok, 19 statements
- read back equals the reply's stream: True; its UTF-8 is 100,876 bytes for 76,880 printed
- `tail -n 3406` equals the rows the reply left out: True

### H2: a kernel-cut reply drawn again with a budget, per stream

- `seq 1 100000` with output_bytes 100,000: stdout 98,345, stderr 'bash: the line stopped at its output_bytes budget of 100000\n', status 137, facts 1
- the kernel's reply: stdout 32,704 + stderr 60 = 32,764 <= 32,768; stderr kept whole: True
- today's `to_str(budget=32768)` of that reply: 32,761 characters; stderr line in it: False; the path in it: False
- drawn again at 32,768, `to_str`: 32,765 <= 32,768: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- drawn again at 32,768 less the served status line: 32,745 <= 32,749: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- drawn again at 8,000: 7,995 <= 8,000: True; stderr line kept: True; path named: True; `tail -n R` of the file equals what the text left out: True
- both streams past half: the kernel's reply 16,380 + 16,380 = 32,760
- drawn again at 12,000: 11,990 <= 12,000: True; both paths named: True; stdout `tail -n 28611` exact: True; stderr `tail -n 28611` exact: True

### H3: a save that fails, its reply cut again with the not-saved hint

- the first save: ok

| failed save | kind | the draft: hint swapped, stream characters | over the share | amended: cut again, stream characters | within 32,768 |
|---|---|---|---|---|---|
| a name that stands | `vfs.exists` | 32,766 | -2 | 32,766 | True |
| a folder the permissions hold at `read` | `vfs.read_only` | 32,769 | 1 | 32,764 | True |
| `output` that is a file | `vfs.wrong_kind` | 32,770 | 2 | 32,765 | True |

- every kind of 29, the widest `vfs.invalid.unindexable_pattern`, cut again: one stream at most 32,767; both streams cut at most 32,766
- two entries in one save, the second's name standing: vfs.exists; the first written: False
- two entries in one save, one `content` and one `data`: ok

### Round 2, L8: a run of two short streams and a fact drawn at every budget

- the run: stdout 60, stderr 50, facts 103, whole text 214
- without the round-2 rule: budgets 1 to 215; drawn text longer than the whole text at 213 budgets, by at most 137; longer than a budget the facts and the marker lines of every stream past its share fit at 0
- with the round-2 rule: budgets 1 to 215; drawn text longer than the whole text at 0 budgets, by at most 0; longer than a budget the facts and the marker lines of every stream past its share fit at 0

### Round 2, L9: the projection's floor with a marker for each stream the shares cut

- the run: stdout 13,893, stderr 14,001, facts 296; one joined marker 110; a room of 408, the facts and one marker
- today's floor, one joined marker at that room: text 557 <= 408: False; markers drawn: 2
- the round-2 floor at that room: text 249 <= 408: True; markers drawn: 1
- today's floor, every room from 296 to 895: rooms the text passes: 149, from 408 to 556
- the round-2 floor, every room from 296 to 895: rooms the text passes: 0

The schema probe_part_4_amend was dropped.

## Read across the two engines

- A stream holding U+0000 is refused as `content` before any statement, `vfs.invalid`, and lands as `data`, its UTF-8, in 26 statements on SQLite and 22 on Postgres, each the first save of the folder, which also made `output/`: what a first save as `content` costs. `cat` of the bytes file prints the stream exactly, `tail -n R` prints exactly the rows the reply left out, and `wc -l`, `grep -c` and `sed -n` read it as lines.
- A read of the bytes file with no `columns` answers `source` bytes with `content` and `data` both `None`; with `columns={"data"}` it answers the whole body.
- A stream with bytes that are not UTF-8 holds U+FFFD for each, is saved as `content`, reads back equal to the reply's stream, and is 100,876 bytes of UTF-8 for 76,880 bytes printed.
- Today's `to_str(budget=32768)` of a kernel-cut reply with one fact drops the whole standard error and the saved path; the per-stream draw keeps both at 32,768, at 32,768 less the served status line and at 8,000, and its R, counted against the whole saved stream, is what `tail -n R` of the file prints, for one saved stream and for two.
- A failed save whose marker only swaps the saved hint for the not-saved one passes the share by 1 for `vfs.read_only` and 2 for `vfs.wrong_kind` with a folder of 9 characters; the cut run again with the not-saved hint stays within 32,768 for every one of the 29 kinds, for one stream cut and for two.
- A save of two entries whose second name stands is refused `vfs.exists` whole, and the first file is not written; a save of one `content` entry and one `data` entry in one call lands.
- Round 2, L8: a run of 60 characters of standard output, 50 of standard error and one fact, drawn at every budget from 1 to 215, was longer than its whole text at 213 budgets, by up to 137 characters, when every stream past its share took its cut; with a stream kept whole whenever its cut is not shorter, it was longer at none, and it passed no budget that held the facts and the marker lines of the streams past their shares.
- Round 2, L9: with the projection's floor of one joined marker, a run whose two streams both pass their shares, at a room of its facts and one marker, took the main path and drew two markers into 557 characters of a room of 408, and every room from 408 to 556 was passed; with a floor of the wider of the joined marker and one marker line for each stream the shares cut, it took the path that shows no stream, and no room from 296 to 895 was passed.
