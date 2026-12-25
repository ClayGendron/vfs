# Output of `where_each_step_of_a_line_stands.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory. A place is one group for each host that is answering, joined by `:`, each the position of its request, the verb call and the steps let through in it. The short place leaves the last out.

| Line | Steps sent to `_admit` | Most verbs at once | Places | Places with no count of steps | Requests of several changes | Requests with a step after their change |
|---|---|---|---|---|---|---|
| every kind of change | 25 | 1 | 25 | 25 | 0 | 0 |
| every program that changes | 5 | 1 | 5 | 5 | 0 | 0 |
| every program that finds | 16 | 1 | 16 | 16 | 0 | 0 |
| scripts by path and by bash | 30 | 1 | 30 | 28 | 0 | 0 |
| a script whose first line names a program | 6 | 1 | 6 | 4 | 0 | 0 |
| a tool, with a file for an argument | 6 | 1 | 6 | 4 | 0 | 0 |

The steps that share a place when the steps of a verb call are not counted:

- scripts by path and by bash: 1.1: exec /w/run.sh
- scripts by path and by bash: 1.1: read /w/run.sh
- scripts by path and by bash: 8.1: exec /w/run.sh
- scripts by path and by bash: 8.1: read /w/run.sh
- a script whose first line names a program: 1.1: exec /w/count.sh
- a script whose first line names a program: 1.1: read /w/count.sh
- a script whose first line names a program: 3.1: exec /w/count.sh
- a script whose first line names a program: 3.1: read /w/count.sh
- a tool, with a file for an argument: 2.1: stat /w/a.txt
- a tool, with a file for an argument: 2.1: read /w/a.txt
- a tool, with a file for an argument: 2.1: exec /bin/count
