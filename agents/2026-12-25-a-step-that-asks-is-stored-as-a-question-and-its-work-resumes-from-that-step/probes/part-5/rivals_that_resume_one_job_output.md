# Output of `rivals_that_resume_one_job.py`

Run on 2026-12-25 at `609f1f52`, whose `src/` is that of `0b0dbfda`, with `uv run python`. The line that warns of a system default authority is left out.

```text
== sqlite
  12 resumes at once: {'lost': 11, 'ran': 1} ; lines: 1
  the first died and its process ended after the claim, key True; 12 second claims: {'lost': 11, 'ran': 1}; lines: 1
  the first ran and its process ended before the finish, key True; 12 second claims: {'lost': 11, 'replayed': 1}; lines: 1
  the first ran and its process ended before the finish, key False; 12 second claims: {'lost': 11, 'ran': 1}; lines: 2
== postgres
  12 resumes at once: {'lost': 11, 'ran': 1} ; lines: 1
  the first died and its process ended after the claim, key True; 12 second claims: {'lost': 11, 'ran': 1}; lines: 1
  the first ran and its process ended before the finish, key True; 12 second claims: {'lost': 11, 'replayed': 1}; lines: 1
  the first ran and its process ended before the finish, key False; 12 second claims: {'lost': 11, 'ran': 1}; lines: 2
```
