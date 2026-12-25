# Output of `a_line_fed_its_recorded_replies.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory.

| Line | Requests | Nested | Same requests | Same bytes | Same statuses | Same fuel | Verbs in the replay | What no reply holds |
|---|---|---|---|---|---|---|---|---|
| pipeline | 4 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| background | 15 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| substitution | 14 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| waits | 7 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| host programs | 8 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| fed program | 3 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| nested | 9 | 4 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| nested in a feed | 5 | 2 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| refusals | 6 | 0 | True | True | True | True | 0 | 0 hint, 1 facts of which the replay holds 0 |
| tmp hint | 4 | 0 | True | False | True | True | 0 | 4 hint, 1 facts of which the replay holds 0 |
| timeout | 4 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| xargs | 2 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |
| rewrite | 13 | 0 | True | True | True | True | 0 | 0 hint, 0 facts of which the replay holds 0 |

The order of `cat /w/a.txt; bash /w/in.sh one; /w/x.sh two | wc -l; cat /w/b.txt`, a nested line's requests set in:

    ask 0#0 stat
    got 0#0 stat
    ask 0#1 read
    got 0#1 read
    ask 0#2 execute
        ask 0#0 stat
        got 0#0 stat
        ask 0#1 read
        got 0#1 read
    got 0#2 execute
    ask 0#3 feed
    got 0#3 feed
    ask 0.0#0 lookup
    got 0.0#0 lookup
    ask 0.0#1 execute
            ask 0#0 stat
            got 0#0 stat
            ask 0#1 read
            got 0#1 read
    got 0.0#1 execute
    ask 0.0#2 feed
    got 0.0#2 feed
    ask 0#4 stat
    got 0#4 stat
    ask 0#5 read
    got 0#5 read

The order of `echo hi | bash /w/in.sh; cat /w/b.txt`, a nested line's requests set in:

    ask 0.1#0 execute
    got 0.1#0 execute
    ask 0.1#1 feed
    got 0.1#1 feed
    ask 0.1#2 feed
        ask 0#0 stat
        got 0#0 stat
        ask 0#1 read
        got 0#1 read
    got 0.1#2 feed
    ask 0#0 stat
    got 0#0 stat
    ask 0#1 read
    got 0#1 read

The kinds of reply each request was given, over all the lines:

- execute: started False, started True
- feed: output
- list: entries
- lookup: found
- move: done
- read: data, error
- remove: done
- start: error, library, started False, started True
- stat: error, stat
- value: text
- wait: done
- write: done

Values asked: {'timeout': ['time', 'time']}
