# What the patterns the first review named do today

Output of [what_the_first_review_named.py](what_the_first_review_named.py) at `0b0dbfda`, run on 2026-12-25 on Python 3.13.18. The last two lines put the refusal of a long count in the reader from outside the tree.

## A class that holds two hyphens

- `[a-f--c]`: the gate admits; the matcher admits
- `[+--]`: the gate admits; the matcher admits
- `[ --]`: the gate admits; the matcher admits
- `[!--/]`: the gate admits; the matcher admits
- `[*--a]`: the gate admits; the matcher admits
- `[[:alpha:]--b]`: the gate admits; the matcher admits
- `[a--b]`: the gate refuses (bad character range a-- at position 1); the matcher admits
- `[--a]`: the gate admits; the matcher admits
- `[^--a]`: the gate admits; the matcher admits
- `[--]`: the gate admits; the matcher admits
- of the characters `+,-./`, `[+--]` matches `+`

## A class that ends empty

- `[\n&&\s]`: the gate admits; the matcher refuses (pattern matches a line terminator)
- `[\n&&\s]|a`: the gate admits; the matcher admits
- `[a&&b]`: the gate admits; the matcher refuses (pattern matches a line terminator)
- `[a&&b]{0}c`: the gate admits; the matcher admits
- `[^\s\S]`: the gate admits; the matcher refuses (pattern matches a line terminator)
- `[^\s\S]|a`: the gate admits; the matcher refuses (pattern matches a line terminator)
- `[\n]|a`: the gate admits; the matcher admits

## A word that stands late

- `[0-7][0-7]`, `a.` 100 times, `needle`: 64 branches
- `[0-7][0-7]`, `a.` 7000 times, `needle`: 64 branches

## The shell's reader and a count of many digits

- 5,000 nines: extended RAISES ValueError, basic RAISES ValueError
- 1 and 5,000 nines: extended RAISES ValueError, basic RAISES ValueError
- 5,000 zeros and a 2: extended RAISES ValueError, basic RAISES ValueError
- 256: extended None, basic None
- 0002: extended Translated(regex='a{2}', literal=None), basic Translated(regex='a{2}', literal=None)

## A shell line with that count

- grep -rE, today: RAISES ValueError
- grep -r, today: RAISES ValueError
- grep -rE, with a count of more than three digits refused: stdout 'before\nafter\n', stderr 'grep: Invalid content of \\{\\}\n'
- grep -r, with a count of more than three digits refused: stdout 'before\nafter\n', stderr 'grep: Invalid content of \\{\\}\n'
