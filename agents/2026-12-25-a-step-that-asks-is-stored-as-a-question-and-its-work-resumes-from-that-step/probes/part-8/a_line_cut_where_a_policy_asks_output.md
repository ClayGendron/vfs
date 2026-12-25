# Output of `a_line_cut_where_a_policy_asks.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory. A place is one group for each host that is answering, joined by `:`. A group is the number of the request among those of its host, the verb call within it, and the steps let through in that call.

| Line | Answer | Stops | Places | Printed by the cancel walk at each stop | Same output, status and files as uncut | The fallback had run at a stop |
|---|---|---|---|---|---|---|
| a copy between two commands | yes | 1 | 7.1.0 | [''] | True | False |
| a copy between two commands | no | 1 | 7.1.0 | [''] | True | False |
| a fallback after it | yes | 1 | 4.1.0 | [''] | True | False |
| a fallback after it | no | 1 | 4.1.0 | [''] | True | False |
| an if around it | yes | 1 | 4.1.0 | [''] | True | False |
| an if around it | no | 1 | 4.1.0 | [''] | True | False |
| a program's output redirected | yes | 2 | 1.1.0, 4.1.0 | ['out\n', 'out\n'] | True | False |
| a program's output redirected | no | 1 | 1.1.0 | ['out\n'] | True | False |
| two in a pipeline | yes | 2 | 1.1.0, 2.1.0 | ['', ''] | True | False |
| two in a pipeline | no | 2 | 1.1.0, 2.1.0 | ['', ''] | True | False |
| in a nested script | yes | 1 | 1.1.1:7.1.0 | ['before\n'] | True | False |
| in a nested script | no | 1 | 1.1.1:7.1.0 | ['before\n'] | True | False |
| the same script twice | yes | 3 | 1.1.1:7.1.0, 4.1.1:6.1.0, 7.1.1:6.1.0 | ['', 'in\nout\n', 'in\nout\nin\nout\n'] | True | False |
| the same script twice | no | 3 | 1.1.1:7.1.0, 5.1.1:6.1.0, 9.1.1:6.1.0 | ['', 'in\nout\n', 'in\nout\nin\nout\n'] | True | False |
| a host program | yes | 1 | 1.1.0 | ['a\n'] | True | False |
| a host program | no | 1 | 1.1.0 | ['a\n'] | True | False |
| behind a reader's pipe | yes | 1 | 6.1.0 | ['got draft\n'] | True | False |
| behind a reader's pipe | no | 1 | 6.1.0 | ['got draft\n'] | True | False |

A script of two equal copies and some rounds of `echo x; read z < /d`, run twice in one line, each step answered at once:

| Rounds of `echo` and `read` | Changes | Different places | Their positions in the journal | A position two steps share |
|---|---|---|---|---|
| 0 | 4 | 4 | [4, 8, 6, 10] | none |
| 1 | 4 | 4 | [4, 8, 6, 10] | none |
| 2 | 4 | 4 | [4, 8, 7, 11] | none |
| 3 | 4 | 4 | [4, 8, 8, 12] | [8] |
| 4 | 4 | 4 | [4, 8, 9, 13] | none |
