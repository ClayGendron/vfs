# Output of `what_two_restores_out_of_one_set_leave.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16.


## The locks alone

### 1. /a and /a/d/z come back in place, and /a/d is restored to /m/d inside the window

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 2
- live rows with no live parent at their parent's path: 1
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0

### 2. /a is restored to /k0/n, and /a/d/f is restored to /m/f inside the window

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 2
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 1
- postings of an entry that is not there: 0

### 3. /a/d is restored to /k0/n/d, and a slice purges one deleted row beneath /a inside the window

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 1
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 1

### 4. /a comes back in place, and /a/d is restored to /m/d between the notes and the clearing of the set

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 2
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0
- rows the call's notes say it brought back: 5; of those not live at that path: 3

## The locks and the guards

### 1. /a and /a/d/z come back in place, and /a/d is restored to /m/d inside the window

- the call answered: [('vfs.not_found', '/a')]; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 3
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0

### 2. /a is restored to /k0/n, and /a/d/f is restored to /m/f inside the window

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 3
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0

### 3. /a/d is restored to /k0/n/d, and a slice purges one deleted row beneath /a inside the window

- the call answered: ok; the rival returned inside the window and answered: ok
- restores judged, both calls and their redrives: 2
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0

### 4. /a comes back in place, and /a/d is restored to /m/d between the notes and the clearing of the set

- the call answered: ok; the rival waited and answered: [('vfs.not_found', '/a/d')]
- restores judged, both calls and their redrives: 2
- live rows with no live parent at their parent's path: 0
- live rows whose postings are not those of their path: 0
- postings of an entry that is not there: 0
- rows the call's notes say it brought back: 5; of those not live at that path: 0
