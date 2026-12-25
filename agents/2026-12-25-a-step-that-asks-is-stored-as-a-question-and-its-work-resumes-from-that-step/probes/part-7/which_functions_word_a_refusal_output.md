# Output of `which_functions_word_a_refusal.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory. A policy denies every step at `/shut`.

- `cat /shut/a`: 1, `cat: /shut/a: Permission denied`, worded by ['RefusalLog.refusal']
- `rm /shut/a`: 1, `rm: cannot remove '/shut/a': Permission denied`, worded by ['RefusalLog.refusal']
- `/shut/a`: 126, `bash: line 1: /shut/a: Permission denied`, worded by ['lookup_refusal_message']
- `bash /shut/a`: 126, `bash: line 1: bash: /shut/a: Permission denied`, worded by ['_exec_refusal_message']
- `edit /shut/a one two`: 1, `edit: /shut/a: Permission denied`, worded by ['reason']
- `grep one /shut/a`: 2, `grep: /shut/a: Permission denied`, worded by ['RefusalLog.refusal']
- `grep -c one /shut/a`: 2, `grep: /shut/a: Permission denied`, worded by ['RefusalLog.refusal']
- `grep -r one /shut`: 2, `grep: /shut: Permission denied`, worded by ['_stat_error_message']
- `find /shut -name a`: 1, `find: ‘/shut’: Permission denied`, worded by ['_stat_error_message']
- `grep -rc one /shut`: 2, `grep: /shut: Permission denied`, worded by ['_stat_error_message']
- `grep one --files-from=/shut/a`: 2, `grep: /shut/a: Permission denied`, worded by ['reason']
- `PATH=/shut a`: 126, `bash: line 1: a: Permission denied`, worded by ['lookup_refusal_message']
