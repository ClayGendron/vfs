# Does order matter inside a run

Output of `does_order_matter_inside_a_run.py`, run on 2026-12-25 against `0b0dbfda`, on SQLite in memory.

| Rule the runs were cut by | batches shuffled | landed whole | refused | answers or rows that differ |
|---|---|---|---|---|
| the rule | 240 | 80 | 160 | 0 |
| control: the source is not compared | 120 | 42 | 78 | 25 |
| control: equal paths only | 120 | 45 | 75 | 32 |
