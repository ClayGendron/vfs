Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`what_a_literal_head_admits.py`](what_a_literal_head_admits.py).

# What a literal head admits

3130 patterns, 3 refused by the gate, 4973 admitted paths, 0 not under the head, 
0 outside the range of the head and its successor.

- `/src/comp*`: head `/src/comp`, successor `/src/comq`
- `/app/[[]slug]/**`: head `/app/[slug]/`, successor `/app/[slug]0`
- `/app/[[]slug[]]/x*`: head `/app/[slug]/x`, successor `/app/[slug]/y`
- `/a[!b]c`: head `/a`, successor `/b`
- `/a[bc]d`: head `/a`, successor `/b`
- `/a[b]c*`: head `/abc`, successor `/abd`
- `escape_glob('/app/[slug]')` is `/app/[[]slug[]]`; `Path` keeps it as /app/[slug]
