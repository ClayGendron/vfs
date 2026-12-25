# What a count of zero and a long tail do today

Output of [what_a_zero_count_and_a_long_tail_do.py](what_a_zero_count_and_a_long_tail_do.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. The last two columns of the table strip the leading zeros of each count from outside the tree, in two ways. `None` is the reader's answer for a pattern it does not serve.

## A count of zero in the shell's reader

| Count | Dialect | Today | Zeros stripped to nothing | A count of zeros kept as 0 |
|---|---|---|---|---|
| 0 | extended | `a{0}` | None | `a{0}` |
| 0 | basic | `a{0}` | None | `a{0}` |
| 0,0 | extended | `a{0,0}` | `a{0,}` | `a{0,0}` |
| 0,0 | basic | `a{0,0}` | `a{0,}` | `a{0,0}` |
| ,0 | extended | `a{0,0}` | `a{0,}` | `a{0,0}` |
| ,0 | basic | `a{0,0}` | `a{0,}` | `a{0,0}` |
| 1,0 | extended | None | `a{1,}` | None |
| 1,0 | basic | None | `a{1,}` | None |
| 0, | extended | `a{0,}` | `a{0,}` | `a{0,}` |
| 0, | basic | `a{0,}` | `a{0,}` | `a{0,}` |
| , | extended | `a{0,}` | `a{0,}` | `a{0,}` |
| , | basic | `a{0,}` | `a{0,}` | `a{0,}` |
| 0002 | extended | `a{2}` | `a{2}` | `a{2}` |
| 0002 | basic | `a{2}` | `a{2}` | `a{2}` |
| 5,000 zeros | extended | RAISES ValueError | None | `a{0}` |
| 5,000 zeros | basic | RAISES ValueError | None | `a{0}` |
| 0 and 5,000 zeros | extended | RAISES ValueError | `a{0,}` | `a{0,0}` |
| 0 and 5,000 zeros | basic | RAISES ValueError | `a{0,}` | `a{0,0}` |
| 1 and 5,000 zeros | extended | RAISES ValueError | `a{1,}` | None |
| 1 and 5,000 zeros | basic | RAISES ValueError | `a{1,}` | None |

## A word at the front of a long tail

- `[0-7][0-7](needle`, `a.` 100 times, `)`: 64 branches
- `[0-7][0-7](needle`, `a.` 10000 times, `)`: 64 branches

## An alternation whose first arm is long

- `alpha[0-7]([0-7][0-7]`, `x+y+` 100 times, `)|gamma`: 9 branches
- `alpha[0-7]([0-7][0-7]`, `x+y+` 9000 times, `)|gamma`: 9 branches
