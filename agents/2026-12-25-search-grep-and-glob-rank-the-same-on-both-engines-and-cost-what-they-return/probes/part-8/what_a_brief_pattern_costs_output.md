# Whether a pattern the brief rule keeps can be costly

Output of [what_a_brief_pattern_costs.py](what_a_brief_pattern_costs.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. The first rule is that of the first draft: at most 100 characters, no `{`, no backslash before an ASCII letter. The second adds that a pattern with a `[` is all ASCII and holds exactly one.

| pattern, with case folded | brief by the first rule | brief by the second | cost against `\w{200}` |
|---|---|---|---|
| a wide class, 20 times | True | False | half or more |
| one ASCII class nested in itself to 100 characters | True | False | half or more |
| one wide class | True | False | a fiftieth to a tenth |
| `.` 100 times | True | True | under a fiftieth |
| `.*` 50 times | True | True | under a fiftieth |
| `.+` 50 times | True | True | under a fiftieth |
| `(.*)` 25 times | True | True | under a fiftieth |
| one class of 32 overlapping ASCII ranges | True | True | under a fiftieth |
| `[^a]` and 95 dots | True | True | under a fiftieth |
| 100 letters | True | True | under a fiftieth |
| 100 letters past ASCII | True | True | under a fiftieth |
| ten letters as alternatives, 5 times over | True | True | under a fiftieth |
| `[a&&b...]` to 100 characters | True | True | under a fiftieth |
| 12 nested groups of `.*a` or the next | True | True | under a fiftieth |
| a fixed string of 1,000 characters, escaped | - | - | a fiftieth to a tenth |
| the same, as a word search | - | - | a fiftieth to a tenth |

4,000 seeded patterns that the second rule calls brief and that compile: {'under a fiftieth': 4000}. The dearest: `.?dbſK*b .*`.
