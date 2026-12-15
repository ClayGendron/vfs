# Part 6: a closing row, the waits beside a start, a page's cursor, a stored state's size, and a line given a cwd

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_6_what_a_closing_row_a_given_cwd_and_a_stored_state_do.py), on SQLite 3.53.1 and on Postgres 16.16 at READ COMMITTED, for the amendment that answers [the review of part 6](../reviews/2026-12-13-part-6-spec-review.md). Each statement was sent as text, through `sqlite3` and `psycopg`, and not through the kernel store. A closing row is a row of `vfs_sessions` whose `removed_at` is set and whose `id` is kept, as part 2's close leaves it. "As reviewed" is the read of the draft the review read; "as amended" adds `removed_at IS NULL`. "Waited" means a lock timeout of half a second fired; "did not wait" means the statement returned inside it. The lines marked Python encode a state as decision 11 writes it, with `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=False)`; the second case runs out of short distinct names before it reaches the bound, and the ceiling is the arithmetic bound: each counted byte is written as at most six, each variable adds at most six bytes of quoting and a name is at least one byte, a directory's character is written as at most two, and the object's frame is 19 bytes. The lines marked dev ran `fs.cli` for a named caller on a file system in memory. Run again on 2026-12-13 for the second round of the review, which added the last six lines: a `cd` to `/notes` padded five ways, each run as `cd <target>; echo $?; pwd | wc -c; ls`, with `normalize_path` and `validate_path` of the text typed and the bytes decision 11 would store for that form; the 1,000,000 spaces were made in the line by `printf`, and the tabs and the 0x1c characters were sent inside double quotes. Every other line is as the first run printed it.

- **SQLite: version:** 3.53.1
- **SQLite: as reviewed, the read of turn msg_1 of a closing row finds:** [(1,)]
- **SQLite: as amended, the read of turn msg_1 of a closing row finds:** []
- **SQLite: as reviewed, the read of a line's state on a closing row finds:** [('{"cwd":"/notes","env":{"HOME":"/"}}',)]
- **SQLite: as amended, the read of a line's state on a closing row finds:** []
- **SQLite: resolve of the closing row finds:** []
- **SQLite: a page after 9223372036854775807:** ran and returned []
- **SQLite: a page after 9223372036854775808:** OverflowError: Python int too large to convert to SQLite INTEGER
- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: as reviewed, the read of turn msg_1 of a closing row finds:** [(1,)]
- **Postgres: as amended, the read of turn msg_1 of a closing row finds:** []
- **Postgres: as reviewed, the read of a line's state on a closing row finds:** [('{"cwd":"/notes","env":{"HOME":"/"}}',)]
- **Postgres: as amended, the read of a line's state on a closing row finds:** []
- **Postgres: resolve of the closing row finds:** []
- **Postgres: a page after 9223372036854775807:** ran and returned []
- **Postgres: a page after 9223372036854775808:** ran and returned []
- **Postgres: while a start's take of the counter is not committed, the close of a removal:** waited
- **Postgres: and the free of a removal:** waited
- **Postgres: while a start holds the session's row FOR KEY SHARE, the close:** did not wait
- **Postgres: and the free:** waited
- **Python: the stored text of one variable A whose value is 32,767 control characters:** 196,628 bytes
- **Python: the stored text of 3392 variables of the shortest distinct names and empty values, 6731 bytes counted:** 27,102 bytes
- **Python: the stored text of a directory of 1,024 bytes of double quotes and no variable:** 2,066 bytes
- **Python: the ceiling 7 × SHELL_ENV_BYTES + 2 × MAX_PATH_LENGTH + the 19 bytes of the object's frame:** 231,443 bytes
- **Python: the frame of a state with no directory and no variable:** 19 bytes
- **dev: pwd, given a cwd of 5,001 bytes:** stdout `5002` stderr ``
- **dev: cd sub, given a cwd of 5,001 bytes:** stdout `1 ; 5002` stderr `bash: line 1: cd: sub: No such file or directory`
- **dev: cd .., given a cwd of 5,001 bytes:** stdout `/` stderr ``
- **dev: cd /notes, given a cwd of 5,001 bytes:** stdout `/notes` stderr ``
- **dev: cd to a path of 1,100 bytes:** stdout `1 ; /` stderr `bash: line 1: cd: /bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb`
- **dev: cd to /notes and 1,000,000 spaces:** stdout `0 ; 1000007 ; plan.md`; normalize_path of the text typed is `/notes` (6 bytes), validate_path True; stored as 25 bytes
- **dev: cd to /notes and 3,000 tabs:** stdout `0 ; 3007 ; plan.md`; normalize_path of the text typed is `/notes` (6 bytes), validate_path True; stored as 25 bytes
- **dev: cd to /notes and two 0x1c characters:** stdout `0 ; 9 ; plan.md`; normalize_path of the text typed is `/notes` (6 bytes), validate_path True; stored as 25 bytes
- **dev: cd to /notes and 2,000 ./ segments:** stdout `0 ; 7 ; plan.md`; normalize_path of the text typed is `/notes` (6 bytes), validate_path True; stored as 25 bytes
- **dev: cd to /notes and 2,000 slashes:** stdout `0 ; 7 ; plan.md`; normalize_path of the text typed is `/notes` (6 bytes), validate_path True; stored as 25 bytes
- **Python: validate_path of a directory of 20 double quotes, which the stored text doubles:** (True, '')
