# What one piece of a pattern compiles to, and how large a plan grows

Output of [what_a_piece_compiles_to.py](what_a_piece_compiles_to.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. The limit is the regex crate's own, 10,485,760 bytes.

| piece | most repeats, as `(?:piece){n}` | bytes a repeat, at the least |
|---|---|---|
| `\w` | about 208 | 50,412 |
| `\W` | about 224 | 46,811 |
| `\d` | about 2,032 | 5,160 |
| `\s` | about 14,592 | 718 |
| `\S` | about 5,440 | 1,927 |
| `.` | about 10,432 | 1,005 |
| `[ab]` | about 145,408 | 72 |
| `[^a]` | about 10,112 | 1,036 |
| `[a-z]` | about 145,408 | 72 |
| `a` | about 260,096 | 40 |
| `\b\w` | about 208 | 50,412 |
| `(?i:k)` | about 44,288 | 236 |
| `(?i:\w)` | about 208 | 50,412 |

- `` and 200 random letters and digits: 1 branches, 196 grams, 196 distinct
- `[0-7][0-7]` and 200 random letters and digits: 64 branches, 12,672 grams, 268 distinct
- `` and 2,000 random letters and digits: 1 branches, 1,946 grams, 1,946 distinct
- `[0-7][0-7]` and 2,000 random letters and digits: 64 branches, 124,672 grams, 2,018 distinct
- `` and 40,000 random letters and digits: 1 branches, 26,868 grams, 26,868 distinct
- `[0-7][0-7]` and 40,000 random letters and digits: 35 branches, 940,417 grams, 26,902 distinct
