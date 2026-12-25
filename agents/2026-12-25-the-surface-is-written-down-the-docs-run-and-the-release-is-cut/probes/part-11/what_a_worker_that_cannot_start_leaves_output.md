# Output of `what_a_worker_that_cannot_start_leaves.py`

Run on 2026-12-25 at `0b0dbfda`, with Postgres 16.16. Each block is one store with nothing else in it but the tools; "records" are those of the pass whose `data["leg"]` is `grammar`.

```
3.13.18
sqlite, worker works, a .py of one function: rebuild True, search finds it True, walked True to [], records []
sqlite, worker works, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records []
sqlite, worker works, a .md that links a file: rebuild True, search finds it True, walked True to ['/other.md'], records []
sqlite, worker works, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records []
sqlite, worker works, the short set's files: rebuild True, search finds it True, walked True to ['/other.md'], records []
postgres, worker works, a .py of one function: rebuild True, search finds it True, walked True to [], records []
postgres, worker works, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records []
postgres, worker works, a .md that links a file: rebuild True, search finds it True, walked True to ['/other.md'], records []
postgres, worker works, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records []
postgres, worker works, the short set's files: rebuild True, search finds it True, walked True to ['/other.md'], records []
sqlite, worker dies at its start, a .py of one function: rebuild True, search finds it True, walked True to [], records []
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker dies at its start, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 1, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker dies at its start, a .md that links a file: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker dies at its start, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker dies at its start, the short set's files: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 3, 'reason': 'a worker process ended before it answered'}]
postgres, worker dies at its start, a .py of one function: rebuild True, search finds it True, walked True to [], records []
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker dies at its start, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 1, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker dies at its start, a .md that links a file: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker dies at its start, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'a worker process ended before it answered'}]
no grammar worker can be started: a worker process ended before it answered. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker dies at its start, the short set's files: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 3, 'reason': 'a worker process ended before it answered'}]
sqlite, worker has no Python to run on, a .py of one function: rebuild True, search finds it True, walked True to [], records []
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker has no Python to run on, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 1, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker has no Python to run on, a .md that links a file: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker has no Python to run on, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
sqlite, worker has no Python to run on, the short set's files: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 3, 'reason': 'the host has no plain Python to run a worker on'}]
postgres, worker has no Python to run on, a .py of one function: rebuild True, search finds it True, walked True to [], records []
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker has no Python to run on, a .py of 100 functions: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 1, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker has no Python to run on, a .md that links a file: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker has no Python to run on, the short set's files, the linked one left out: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 2, 'reason': 'the host has no plain Python to run a worker on'}]
no grammar worker can be started: the host has no plain Python to run a worker on. Files are split as plain text, without their references, until a rebuild on a host that can start one.
postgres, worker has no Python to run on, the short set's files: rebuild True, search finds it True, walked True to [], records [{'leg': 'grammar', 'unparsed': 3, 'reason': 'the host has no plain Python to run a worker on'}]
```
