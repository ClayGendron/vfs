# The signature in the tree

Study 10, a throwaway slice through the real write path and the real `grep`. Built on `dev` at `ca00b3a6`. The patch, scripts and raw JSON are in `spikes/10-slice/`. Two other studies shared the machine for part of the time, so counted work comes first and milliseconds second.

READ means read in the tree. EXECUTED means a test or script ran and the claim reports its output. INFERRED means reasoned from those. Line numbers are those of `ca00b3a6`.

## 1. The answer

1. **It works on both engines, and no answer changed.** 1,200 random greps, 600 on each engine over 2,500 pending files, gave the same answers as `dev`. There was no difference (EXECUTED `equality.py`).
2. **A grep for a rare word stops depending on the pending count.** At 10,000 pending files it reads 3 bodies and not 10,000. The time falls from 467 to 40 ms on Postgres and from 241 to 49 ms on SQLite (EXECUTED `costs.py`).
3. **A write pays one row.** A new file costs one more statement. An overwrite costs two more. On Postgres that is 1.3 to 2.3 KB more log a write. The time is within noise.
4. **No new identity column is needed.** The entry already holds the hash of its text and the generation of its rendering. A signature row that carries both can be judged stale without a stamp.
5. **The signature can land alone, before the home and the stamp.** Three things must be settled first: how rows are reclaimed, what a body altered behind the store may cost, and the change of schema. See section 11.
6. **Two faults of the slice itself were found and are left in it.** Its reclaim walks files that no index will ever take, on every refresh. Its signature work runs inside the write's transaction.

## 2. Terms

- **Pending file**: a file that no index segment holds yet, `NOT encoded` on its entry row. The **scan side** is the part of `grep` that reads pending bodies.
- **Signature**: a small array of bits stored for a pending file. It can say "this pattern cannot be here". It is never wrong when it says so.
- **Admit**: a signature admits a pattern when it cannot rule it out. The body is then read and matched as before.
- **Tag**: a number that names the signature's format, its parameters and the letter-fold table.
- **Home** and **stamp**: study 05's rule for telling fresh index rows from stale ones.
- **Sweep**: the slice's reclaim of rows no scan needs.
- **Floor**: the conservative profile an unknown SQL dialect is served on.
- **WAL**, or **log**: the bytes an engine writes to make a commit durable.

## 3. What was built

- **A table, `vfs_signatures`**, on both engines: `entry_id` (the key), `body_hash`, `render_generation`, `sig_tag`, `bits`.
- **Study 09's format was adopted**: 6 bits a distinct trigram, 3 hashes, the size read from the value's length. The slice began with one hash and 2.5 bits. The swap touched the format module, the kernel, two columns and the SQL text of the test. The worked example for `abc` is asserted in a test.
- **The bits are made in Rust**, by a new function over the existing trigram extractor. It takes 0.044 to 0.047 ms a file (EXECUTED `locus.py`; the corpus mean is about 9.7 KB). Python alone took about 1.3 ms a file in a trial, too slow for a batch.
- **The reader** adds a left join and one predicate to the scan statement. A row must match the entry's hash, its rendering's generation and the running tag. No match means no signature, and the body is read.
- **The build** took 3 min 57 s the first time and 16 s for each later change to the kernel's binding.

## 4. The identity of the text

**Chosen: the entry's `content_hash` with its `render_generation`.** Both stand on the entry row already, and the write updates them in the statement that changes the text.

- It names the text, not the write. If a file goes from A to B and back to A, an old row for A is right again.
- An entry with no hash matches nothing, since `NULL` equals nothing. Its body is read.
- The cost is 64 characters a row, about as much as the smallest signature.

**The real feature can keep it for the signature.** A stamp is shorter, 8 bytes, and names the write. It is worth adding when word counts and segment homes need it, and not for this. Study 09's row uses a stamp and the entry's integer id. The write path does not know the integer id: it works with the `entry_id` it mints. So the key here is `entry_id`, as for `vfs_content`.

## 5. Every place a file's text changes

READ, and EXECUTED where a test is named. "Reads the body" is the safe fall: slower, never wrong.

| Site | Covered | If it were not |
|---|---|---|
| `writes.py:1158` `_replace_bodies`: write, batch, edit, append | yes, tested for write, edit, overwrite, batch | hash differs, reads the body |
| `render.py:328` `land_renderings` | yes, tested | generation differs, reads the body |
| `topology.py:1021` `_copy_bodies` | yes, tested | no row, reads the body |
| `topology.py:1106` `_execute_replace_copy` | yes, tested | hash differs, reads the body |
| `trash.py:1660` purge | yes, row deleted | an orphan no query joins; the sweep takes it |
| `trash.py:879`, `:1276` delete | not needed: the text stands | a restore finds the row still valid, tested; after a sweep it reads the body |
| move | not needed: the key does not change, tested | nothing |
| `session_folders.py:129`, crossing `/tmp` | not needed: flags only | nothing |
| `acceptance.py:270` to `465` `accept_body` | **no** | the hash changes, so the row goes stale and the body is read |
| `session_guard.py:317`, `:351`, a session's writes | through `write` and `edit` | as those |

One place is not safe by itself. A body altered in the table behind the store's back keeps the old hash, so the old signature still speaks for it. See section 8.

## 6. Where the bit test runs

**In the statement, on both engines.** EXECUTED (`locus.py`), ms, middle of nine, nomination alone. The fetched path tests in Python, not in Rust.

| Pattern | Bit tests | Postgres, 2,500: statement | fetched | SQLite, 2,500: statement | fetched |
|---|---|---|---|---|---|
| rare word | 30 | **4.1** | 14.8 | **5.0** | 11.5 |
| common word | 12 | **7.4** | 17.2 | **9.2** | 13.9 |
| 12 arms | 324 | **7.2** | 21.6 | **14.7** | 20.4 |
| 64 arms, the widest plan `grep` makes | 1,152 | **16.9** | 48.1 | 49.9 | 47.3 |

- On Postgres the test is `get_bit`. On SQLite it is a Python function registered on the connection, since SQLite tests no bit of a blob.
- **The `LIMIT` stays right.** It is in the same statement, after the test, so the scan budget counts bodies to read and not files pending. A test holds this on both engines. On a fetched path the limit must move out of the statement, or files are cut before they are tested.
- Study 09 prefers the compiled test over fetched bits for plans past 512 terms on Postgres, and always on SQLite. The slice did not build that path. For the widest plan at 2,500 files its SQL took 17 ms, against the 16 ms study 09 has for the compiled path, so the second path is not urgent on Postgres.

**How the statement should carry the tests.** EXECUTED (`render.py`), Postgres, 1,000 pending files, a new pattern each call. "Compile" is from the start of the execute to the cursor.

| Pattern | As text: compile, ms | whole grep | As expressions: compile, first call | later calls | whole grep |
|---|---|---|---|---|---|
| one word | 1.5 | 12.9 | 4.9 | 1.4 | 15.1 |
| five words | 1.8 | 16.7 | 13.1 | 3.8 | 26.5 |
| 64 words | 1.8 | 39.6 | 272 | 38 | 138 |

- **Text wins, and the slice uses it.** The hashes are integers the engine computed, never a caller's words.
- **Text does defeat the statement cache.** Ten new patterns gave ten misses. The same pattern again hit, at 0.4 ms. A miss costs about 1.2 ms.
- Each new pattern also takes a place in SQLAlchemy's cache and may push out a useful statement. The real feature should mark the fragment as not cacheable, or render it after the cache lookup (INFERRED, not run).

**Storage on Postgres.** The tree already sets column storage: `rows.py` attaches `ALTER TABLE … ALTER COLUMN data SET STORAGE EXTERNAL` to `vfs_blobs` as an `after_create` step for Postgres only (READ, `_attach_blob_storage_ddl`). The slice adds the same step with `SET STORAGE MAIN` for `bits`, and a test reads the setting back (EXECUTED). An existing mount never runs `after_create`, so its migration must state the setting too.

## 7. What it costs

EXECUTED (`costs.py`). Before is `dev`, after is the slice, same script, same corpus. Single writes are medians of 40. A median hides nothing in the counted columns.

| Write | Engine | Statements | Rows | Values bound | Log bytes | ms |
|---|---|---|---|---|---|---|
| create one file | Postgres | 11 → 12 | 10 → 11 | 85 → 90 | 7,885 → 10,208 | 13.4 → 14.1 |
| | SQLite | 11 → 12 | 10 → 11 | 85 → 90 | 574,312 → 623,536 | 15.5 → 14.7 |
| overwrite one file | Postgres | 8 → 10 | 5 → 7 | 54 → 60 | 9,211 → 10,547 | 11.7 → 12.9 |
| | SQLite | 8 → 10 | 5 → 7 | 64 → 70 | 311,784 → 361,008 | 11.8 → 12.0 |
| unchanged text | both | 2 → 2 | 0 | 8 → 8 | 0 | no change |
| create 10,000 | Postgres | 33 → 35 | 97,835 → 107,835 | 715,219 → 765,219 | 100.3 → 115.5 MB | 3,178 → 3,035 |
| | SQLite | 33 → 35 | 97,835 → 107,835 | 715,219 → 765,219 | 134.1 → 149.6 MB | 2,479 → 3,071 |
| overwrite 10,000 | Postgres | 48 → 51 | 50,000 → 70,000 | 471,321 → 531,321 | 139.5 → 155.4 MB | 9,287 → 7,737 |
| | SQLite | 43 → 46 | 50,000 → 70,000 | 571,321 → 631,321 | 233.4 → 249.0 MB | 2,737 → 3,365 |

- Batch figures are one run each, so their times say little. On Postgres full page images are taken out of the batch figures; the JSON has both.
- SQLite logs whole pages, so one more row costs three pages of 16 KB.
- The widest statement did not grow: 11,321 parameters for a batch create, 20,430 for a batch overwrite on Postgres, against 32,767.
- **The extraction is about 0.45 s for a 10,000-file batch**, 10,000 times 0.045 ms (INFERRED). It runs off the event loop but inside the write's transaction. On SQLite that is the write lock.

| Grep | Pending | Postgres: bodies | MB | ms | SQLite: bodies | ms |
|---|---|---|---|---|---|---|
| rare word, 3 files hold it | 100 | 100 → 3 | 1.1 → 0.04 | 19 → 26 | 100 → 3 | 21 → 21 |
| | 1,000 | 1,000 → 3 | 10 → 0.04 | 51 → 18 | 1,000 → 3 | 46 → 18 |
| | 2,500 | 2,500 → 3 | 24 → 0.04 | 114 → 19 | 2,500 → 3 | 84 → 22 |
| | 10,000 | 10,000 → 3 | 97 → 0.04 | 467 → 40 | 10,000 → 3 | 241 → 49 |
| absent word | 100 | 100 → 0 | 1.1 → 0 | 17 → 19 | 100 → 0 | 20 → 15 |
| | 1,000 | 1,000 → 0 | 10 → 0 | 52 → 19 | 1,000 → 0 | 45 → 19 |
| | 2,500 | 2,500 → 0 | 24 → 0 | 120 → 20 | 2,500 → 0 | 79 → 23 |
| | 10,000 | 10,000 → 0 | 97 → 0 | 423 → 36 | 10,000 → 0 | 248 → 43 |
| `return`, in over half the files | 100 | 665 → 621 | 8.8 → 8.5 | 55 → 70 | 665 → 621 | 43 → 41 |
| | 1,000 | 1,565 → 1,115 | 18 → 16 | 97 → 94 | 1,565 → 1,115 | 82 → 63 |
| | 2,500 | 3,065 → 1,948 | 32 → 28 | 164 → 138 | 3,065 → 1,948 | 125 → 98 |
| | 10,000 | 10,565 → 6,104 | 105 → 88 | 609 → 437 | 10,565 → 6,104 | 389 → 347 |

- Bodies count the indexed candidates as well, which is why the common word starts above the pending count.
- Statements never rise. They fall by one or two where fewer pages of bodies are fetched: at 10,000 pending the rare word goes from 12 to 10 on Postgres and from 11 to 9 on SQLite.
- MB is millions of characters of body. The bits are not in it: they never leave the database.
- **At 100 pending files nothing is gained**, and the join and compile cost shows on Postgres.

## 8. Tests

**New tests**: 31 cases, all pass on both engines (EXECUTED `test_signatures.py`). With the reader's test switched off and the rest left in, 18 of the 29 cases that then existed failed, on both engines. So they do test the narrowing. They were not written before the code.

**Existing tests** (EXECUTED): the whole of `tests/storage/database`, `tests/storage/test_conformance.py`, `tests/models/test_rows.py`, `tests/test_native.py` and `tests/lint`. SQLite and in-memory legs: 4,407 passed, 25 failed. Postgres legs: 1,287 passed, 2 failed. Three of the 25 were one fault in the slice, now fixed; those three and the new tests were run again after the fix, and the whole set was not. The other 22 are explained here.

| Tests | Count | Why |
|---|---|---|
| `test_writes.py`: pinned statement counts, append, keyed create, required vid, catch-retry; `test_trash.py` trash cycle; `test_judgement_answers.py` | 9 | one more statement for a create, two for an overwrite. A deliberate change of the pin |
| `test_the_schema_format_is_42`, `test_schema_refuses_v35_mount`, `test_the_schema_holds_the_live_listing_indexes` | 4, and 1 on Postgres | the schema number is 43 |
| `test_one_metadata_owns_the_whole_family` | 1 | a new table |
| `test_trash.py::TestStaleSnapshotGuards` | 2 | the tests call the private `_apply`, which has a new argument |
| `test_grep_serves_a_hit_from_a_body_it_does_not_hash` | 2, and 1 on Postgres | **a change of behaviour**, below |
| `test_refresh.py::test_every_statement_of_a_refresh_is_flat_in_the_corpus` | 4 | **a real fault of the slice**, below |

**The change of behaviour.** The test alters a body in the table without touching the entry, then expects `grep` to find the new text. The signature still speaks for the old text and hides it. An indexed file behaves this way today. To keep the promise for pending files the reader would have to read every body, which is the cost being removed. It must be ruled, and written in the docstring.

**The fault.** A file with fewer than three bytes is never indexed, so it is pending for ever. So is a file the index gate refuses. Each now keeps a row, and the sweep walks every standing row on every refresh. In that test a fifth of the files are that short. The work grows with the corpus, which the project's rules reject.

- At 10,000 standing rows one walk is 11 short transactions and 21 statements: 0.08 s on SQLite, 1.3 s in the one Postgres run (EXECUTED `sweep.py`). Deleting all 10,000 took 0.16 s and 0.18 s.
- **The fix**: a pass deletes the rows of the entries it just encoded, by id, in the same step. The full walk belongs to the daily rebuild alone. This was not built.

`ruff check`, `ruff format --check` and `ty check` pass on the touched files. The two Postgres tests that failed here pass on `dev`; the SQLite ones were not run there.

**A fault the existing tests caught.** Postgres can hand a copied body over as raw bytes, and a stored body may not be valid UTF-8. The first version after the format swap decoded those bytes and raised. The copy tests failed at once. The kernel must sign the bytes as they stand.

## 9. Equality with the scan

EXECUTED (`equality.py`, `compare.py`). One store in each tree: 400 indexed files, 2,508 pending, some overwrites, copies, a move, and two trashed directories. One signature row in fifty was deleted and one in fifty made stale.

| Engine | Comparisons | Different | With hits | Refused or warned | Bodies read, `dev` | Slice |
|---|---|---|---|---|---|---|
| SQLite | 600 | **0** | 297 | 98 | 785,308 | 243,745 |
| Postgres | 600 | **0** | 297 | 98 | 785,308 | 243,759 |

- The patterns: literals, alternations of up to 600 arms, classes, gaps, whole words, all three case modes, inverted matches, patterns with no trigram, absent words, letters that fold across alphabets, and carriage returns in files and in patterns.
- The calls: whole mount, scoped, globbed, by extension, the trash, three output modes, context lines, match limits. Three calls in ten are by a caller who may read four directories.
- Paths, counts, lines, positions and errors are compared by digest. The time a path was deleted is masked, since two runs cannot share it. Before the mask it was the only difference found, in 4 calls.

## 10. Reach

| File | Added | Removed | What it had to know |
|---|---|---|---|
| `crates/vfs-core/src/python.rs` | 32 | 0 | the shared extractor and its lock; work off the interpreter lock |
| `src/vfs/_native.pyi` | 3 | 0 | the stub |
| `src/vfs/models/signatures.py`, new | 111 | 0 | the format, alone |
| `src/vfs/models/rows.py` | 24 | 1 | the table, the storage step, the schema number |
| `…/database/signatures.py`, new | 171 | 0 | the identity, chunking, both engines' test, the sweep |
| `…/database/core.py` | 3 | 0 | where a SQLite connection is dressed |
| `…/database/dialects.py` | 7 | 0 | one profile field: how a bit is tested; none on the floor |
| `…/database/scope.py` `entries_for_scan` | 12 | 3 | the bind budget of the scan statement |
| `…/database/grep.py` `grep_rows` | 5 | 1 | that `invert_match` and `allow_scan` take no filter |
| `…/database/writes.py` `_finish`, `_apply` | 19 | 1 | that an arbitration may adopt another caller's row |
| `…/database/topology.py`, two copies | 8 | 0 | the source's rendering generation; text as bytes |
| `…/database/render.py` `land_renderings` | 8 | 0 | hash and generation as they land |
| `…/database/trash.py` purge | 2 | 0 | nothing more |
| `…/database/maintenance.py` | 17 | 0 | where a pass has succeeded |
| `tests/…/test_signatures.py`, new | 242 | 0 | |

About 420 lines of source, of which 282 are two new files.

**Not done, and needed by the real feature**

- A migration for standing mounts: the table, `STORAGE MAIN`, the schema number. No backfill is needed, since a file with no row is read as today.
- The reclaim by encoded entry, and the native `PROTOCOL_VERSION`, which the slice did not raise.
- Rewriting a refused file's row when the tag changes, since no refresh replaces it.
- Extraction before the transaction opens, at least for batches.
- A choice for the floor. The slice writes rows there and never reads them, which is waste.
- The in-memory backend needed nothing: it is SQLite. No other backend was looked at.
- `search`: its overlay calls the same `entries_for_scan` (`search.py:430`) and passes no signature. It still reads every pending body.
- The pins of section 8, docs and glossary, Rust tests, a pure-Python oracle in `tests/support/`, and full coverage, which was not measured. Of the shell's tests only `test_search_bounds.py` and `test_search_plan.py` were run to the end, and pass; that was with the first format. A run of the whole directory hit its time limit.

**Surprises**

- **The scan gate of the shell is untouched.** `shell/served.py:98` guards only greps that read everything, and those take no filter.
- **`/tmp` files gain nothing.** They are marked encoded with no index, are read by the second scan in `grep.py:409`, and carry a signature the slice never asks. It could be asked.
- **Trash gains a little.** Deleted files are pending again, so a surviving row still narrows a grep of the trash. The slice's sweep drops those rows on purpose: 450,000 would stand at the reference deployment.
- **Rights and scope needed no change.** They are predicates of the same statement. Only the bind budget had to know.
- **A rendering's row lives for moments.** Today a binary is rendered inside the pass that then indexes it. The row matters once rendering moves next to the write.
- **Files the index refuses are fixed at the same time.** They keep their row, so a grep that cannot match them no longer reads them. A test holds this.

## 11. Can it land first

**Yes. The signature does not need the home or the stamp** (INFERRED from sections 4 and 9). Those two protect rows that a segment and a fresh tier may both claim. A signature claims nothing. It only spares a read, every candidate is still matched, and `encoded` goes on deciding which side serves a file, as today.

**The smallest sound first landing**

1. The table, the format module and the kernel function, with the tag and `STORAGE MAIN`.
2. The four sites that store text, and the purge.
3. The reader in `grep`, in the statement, on both engines.
4. The reclaim: a pass deletes the rows of what it encoded, and the rebuild walks the rest.
5. The migration, and a ruling on bodies altered behind the store.

**What it must not do** is wait for words. If words later join the same row, the row gains columns. The hash and the generation stay a true identity for the signature.

## 12. The strongest argument against

**It may be the wrong table to ship first.** The plan is one row a pending file for both `grep` and `search`. Landing the signature alone fixes a key, an identity and a reclaim, and the words may want others: study 09's row has an integer key and a stamp. Two schema changes would then stand where one would do. The gain is also only for `grep`, only for patterns that few pending files hold, and only when the tier is large. At 100 pending files there is none. A refresh every few minutes would hold most mounts near that size.

The reply: before release a schema change costs little, and a row can be thrown away, since its absence is always safe. The gain also covers files the index refuses, which no refresh cadence helps.

## 13. Not checked

- Concurrency. The sweep skips locked rows and the write replaces its row after it has locked the entry, but no race was staged.
- A mount opened from schema 42, and any migration.
- Full coverage, most of the shell's tests, and the Rust crate's own tests.
- Postgres versions other than 19, a network between vfs and Postgres, and the psycopg driver.
- Memory while a large batch is signed.
- How often a real grep is for a rare word.
- The planner on a mount of ten million entries. The plan tests of the conformance suite pass, on small stores.
- `append`, a directory of rendered files copied, and `accept_body` have no test of their own here.
