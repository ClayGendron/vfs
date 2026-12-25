# Output of `what_breaks_when_the_mount_lock_goes.py`

Run on 2026-12-25 against `0b0dbfda`. Postgres 16.16 where the probe names it.


### 1. a move of /a/x to /z/x, and /a is deleted before the move's claim

- the verb answered: ok; the rival answered: ['ok']
- live rows with no live parent at their parent's path: 0
- deleted rows away from the path they were deleted at: 1
- live files with no body: 0

### 2. a move of /q/x into /d, and /d is deleted before the move's claim

- the verb answered: ok; the rival answered: ['ok']
- live rows with no live parent at their parent's path: 1
- deleted rows away from the path they were deleted at: 0
- live files with no body: 0

### 3. a delete of /a/b, and /a is moved to /z before the delete's claim

- the verb answered: ok; the rival answered: ['ok']
- live rows with no live parent at their parent's path: 1
- deleted rows away from the path they were deleted at: 1
- live files with no body: 0

### 4. a copy of /s to /t, and /s/x is deleted and destroyed before the copy reads the bodies

- the verb answered: ok; the rival answered: ['ok', 'ok']
- live rows with no live parent at their parent's path: 0
- deleted rows away from the path they were deleted at: 0
- live files with no body: 1

### 5. a move of /s to /z, and /s/d/x is deleted between the read of the rows beneath /s and their rewrite

- the verb answered: ok; the rival answered: ['ok']
- live rows with no live parent at their parent's path: 0
- deleted rows away from the path they were deleted at: 1
- live files with no body: 0
