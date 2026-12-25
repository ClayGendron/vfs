Captured at `0b0dbfda` on 2026-12-25 by `timeout 120 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_which_records_carry_a_planted_secret.py`. Times, ids and temporary paths differ on each run.


### a tool, quotes, raises

- vfs.tools ERROR: carries the planted text: YES | ValueError: cannot take planted-secret-7c2b91f0

### a tool, validates, raises

- vfs.tools ERROR: carries the planted text: YES | Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='planted-secret-7c2b91f0', input_type=str]

### a tool, fetches, raises

- vfs.tools ERROR: carries the planted text: YES | ConnectionError: Client error '401 Unauthorized' for url 'https://api.example/v1?key=planted-secret-7c2b91f0'

### a policy raises with the step in its words

- vfs.kernel_store.behind INFO: carries the planted text: no | the kernel store at memory is written again after 1 failed flushes; 0 records were dropped
- vfs.decisions ERROR: carries the planted text: YES | ValueError: cannot judge planted-secret-7c2b91f0

(drain raised KernelStoreUnavailable)

### SQLite: the call log's flush is refused by a trigger

- vfs.kernel_store.behind ERROR: carries the planted text: no | a flush of 1 calls records to the kernel store at /tmp/tmp_nju0trm/a.db can never land (Unavailable: kernel store failed: refused); they are dropped

(drain raised KernelStoreUnavailable)

### Postgres: the call log's flush breaks a CHECK constraint of the host's

- vfs.kernel_store.behind ERROR: carries the planted text: YES | DETAIL:  Failing row contains (01a2ab3e-65b9-3f4b-dc5c-b8bf86f4c920, null, 2026-12-25 03:28:42.937317+00, 304900, cli, error, vfs.invalid, 2, null, null, system, system, system, 06ee07625fad9a637ca253ef6d6eec31325d8e54dc3844ef4cd42ebc46e38bac, null, null, 0, /, null, 1, null, null, null, null, null, null, null, null, null, echo 

### One write and one read, the libraries' loggers at INFO

- sqlalchemy.engine.Engine INFO: some records: yes; some hold the body: YES
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool INFO: some records: yes; some hold the body: no
- vfs.kernel_store.behind INFO: some records: yes; some hold the body: no

### One write and one read, the libraries' loggers at DEBUG

- aiosqlite DEBUG: some records: yes; some hold the body: YES
- sqlalchemy.engine.Engine DEBUG: some records: yes; some hold the body: YES
- sqlalchemy.engine.Engine INFO: some records: yes; some hold the body: YES
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool DEBUG: some records: yes; some hold the body: no
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool INFO: some records: yes; some hold the body: no
- vfs.kernel_store.behind INFO: some records: yes; some hold the body: no

### One write and one read, the libraries' loggers at INFO

- sqlalchemy.engine.Engine INFO: some records: yes; some hold the body: no
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool INFO: some records: yes; some hold the body: no
- vfs.kernel_store.behind INFO: some records: yes; some hold the body: no

### One write and one read, the libraries' loggers at DEBUG

- aiosqlite DEBUG: some records: yes; some hold the body: YES
- sqlalchemy.engine.Engine DEBUG: some records: yes; some hold the body: YES
- sqlalchemy.engine.Engine INFO: some records: yes; some hold the body: no
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool DEBUG: some records: yes; some hold the body: no
- sqlalchemy.pool.impl.AsyncAdaptedQueuePool INFO: some records: yes; some hold the body: no
- vfs.kernel_store.behind INFO: some records: yes; some hold the body: no
