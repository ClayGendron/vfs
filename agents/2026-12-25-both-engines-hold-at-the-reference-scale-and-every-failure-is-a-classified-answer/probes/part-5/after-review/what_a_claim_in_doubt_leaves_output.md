# Output of `what_a_claim_in_doubt_leaves.py`

Run on 2026-12-25 against the tree at `0b0dbfda`, with Postgres 16.16.

```
## sqlite, today
  rebuild: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  rebuild beside a rival: answer=vfs.conflict holder=rival
  refresh: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  refresh beside a rival: answer=vfs.conflict holder=rival
## asyncpg, today
  rebuild: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  rebuild beside a rival: answer=vfs.conflict holder=rival
  refresh: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  refresh beside a rival: answer=vfs.conflict holder=rival
## psycopg, today
  rebuild: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  rebuild beside a rival: answer=vfs.conflict holder=rival
  refresh: answer=vfs.unavailable.in_doubt lease held=True next run: vfs.conflict
  refresh beside a rival: answer=vfs.conflict holder=rival
## sqlite, decided
    releases sent for a refused claim: 1
  rebuild: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  rebuild beside a rival: answer=vfs.conflict holder=rival
    releases sent for a refused claim: 1
  refresh: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  refresh beside a rival: answer=vfs.conflict holder=rival
## asyncpg, decided
    releases sent for a refused claim: 1
  rebuild: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  rebuild beside a rival: answer=vfs.conflict holder=rival
    releases sent for a refused claim: 1
  refresh: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  refresh beside a rival: answer=vfs.conflict holder=rival
## psycopg, decided
    releases sent for a refused claim: 1
  rebuild: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  rebuild beside a rival: answer=vfs.conflict holder=rival
    releases sent for a refused claim: 1
  refresh: answer=vfs.unavailable.in_doubt lease held=False next run: ran
    releases sent for a refused claim: 0
  refresh beside a rival: answer=vfs.conflict holder=rival
```
