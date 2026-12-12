# A hidden sibling can remove the only visible match

**EXECUTED** · The second [brief](../README.md) asks whether reads depend only on visible data and returned rows. On both engines, adding 50,000 unreadable files under `/scope` removed the only matching visible file from scoped grep. Scoped lexical search also lost the file for a caller with 10,000 visible files. Both used the shipping count thresholds. The statements per listing looked constant even as the rows crossing the driver grew tenfold.

**INFERRED** · Treat these as two separate failures. The number of hidden files changes an answer. Fetching and discarding hidden rows also makes a successful one-row answer arbitrarily expensive on this path. A permission check after candidate selection cannot undo either cost. A narrow scope can be fixed cheaply in a limited case. Search still needs different statistics and postings.

## 1. Evidence and scope

**READ** · Baseline `e1a5c77ff1d25def1517b4d40378d5058a9a2d26`. Source links below name files in [the database backend](../../../src/vfs/storage/backends/database). The older [three-cut memo](../../../context/research/2026-11-13-how-the-index-side-cuts-are-bounded-over-the-visible-set.md) motivates the controls. [The vector study](../vector/README.md) covers nearest-neighbor retrieval.

**EXECUTED** · [matrix.py](matrix.py) calls `DatabaseStorage` through asyncpg on Postgres 17.12 and aiosqlite on file-backed SQLite 3.46.1, with the native VFS extension. Each named principal has a private mount's grant to the same file and a grant to a nested folder elsewhere. A point read warms the rights cache. Requests then read `/scope/marker.md`, list `/scope`, glob `/scope/**`, grep there for `needle` and request its best lexical search hit. Unscoped grep and search follow. No vector provider is attached. Every search carries the expected unavailable-vector record. The storage wall was increased from 10 to 300 seconds to measure complete work under load. No measured answer hit it. These are counts, with no service-latency inference.

**EXECUTED** · [fixture.py](fixture.py) writes three real templates, grants access, runs rebuild, expands the templates in SQL and generates fresh gram and lexical postings with VFS's Rust builders. Every file has content, one chunk, a lexical document and path postings. Each added body contains one or two words. This isolates the query cost of a dense, adversarial term distribution. The expansion omits history and edges and leaves directory versions fixed. It exercises neither writes nor ten chunks per file. The ten-million-file distribution is not reproduced here.

**EXECUTED** · The same mount grows through three stable states. At 50,000 files, the marker is the only file in scope. At 100,000, another 50,000 matching but invisible siblings are present. At one million, there are 500,000 such siblings and 499,999 files outside the scope. The marker retains its identity, timestamps and version. Its entry number sorts after the hidden siblings. The first four visible sets keep their exact visible rows across all three states. The 100,000- and 500,000-visible sets occur only at the largest size. Every result's full `model_dump()` is compared within its mount with the first observation at that absolute visibility. `changed` in the evidence records which top-level fields differ. A first observation is a baseline, never an independent equality test.

## 2. Work by verb

**EXECUTED** · Each cell gives SQL statements / visits. The controls at 100, 1,000, 10,000 and 50,000 visible files isolate the effect of adding hidden data. The requested fractions are 0.1%, 1%, 10% and 50% at each size. [Postgres data](evidence/postgres.jsonl) and [SQLite data](evidence/sqlite.jsonl) also retain the 50,000-file controls, unscoped calls, errors, driver rows, byte counts and visit breakdowns.

| Engine | Files | Visible files | read | ls | glob | grep | search |
|---|---:|---:|---:|---:|---:|---:|---:|
| postgres | 100,000 | 100 | 4 / 5 | 6 / 50,008 | 4 / 100,020 | 10 / 225,051 | 15 / 552,130 |
| postgres | 100,000 | 1,000 | 4 / 5 | 6 / 50,008 | 4 / 100,020 | 10 / 225,051 | 15 / 554,831 |
| postgres | 100,000 | 10,000 | 4 / 5 | 6 / 50,008 | 4 / 100,020 | 10 / 225,051 | 14 / 563,833 |
| postgres | 100,000 | 50,000 | 4 / 5 | 6 / 50,008 | 4 / 100,020 | 10 / 225,051 | 14 / 603,834 |
| postgres | 1,000,000 | 100 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 29 / 18,520,297 |
| postgres | 1,000,000 | 1,000 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 29 / 18,522,992 |
| postgres | 1,000,000 | 10,000 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 28 / 18,531,994 |
| postgres | 1,000,000 | 50,000 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 28 / 18,571,995 |
| postgres | 1,000,000 | 100,000 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 28 / 18,621,996 |
| postgres | 1,000,000 | 500,000 | 4 / 5 | 6 / 500,008 | 4 / 1,000,020 | 10 / 2,025,051 | 28 / 19,021,999 |
| sqlite | 100,000 | 100 | 3 / 7 | 5 / 50,006 | 3 / 50,002 | 9 / 200,022 | 14 / 402,730 |
| sqlite | 100,000 | 1,000 | 3 / 7 | 5 / 50,006 | 3 / 50,002 | 9 / 200,022 | 14 / 405,430 |
| sqlite | 100,000 | 10,000 | 3 / 7 | 5 / 50,006 | 3 / 50,002 | 9 / 200,022 | 13 / 414,431 |
| sqlite | 100,000 | 50,000 | 3 / 7 | 5 / 50,006 | 3 / 50,002 | 9 / 200,022 | 13 / 454,431 |
| sqlite | 1,000,000 | 100 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 28 / 4,006,246 |
| sqlite | 1,000,000 | 1,000 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 28 / 4,008,946 |
| sqlite | 1,000,000 | 10,000 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 27 / 4,017,947 |
| sqlite | 1,000,000 | 50,000 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 27 / 4,057,947 |
| sqlite | 1,000,000 | 100,000 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 27 / 4,107,947 |
| sqlite | 1,000,000 | 500,000 | 3 / 7 | 5 / 500,006 | 3 / 500,002 | 9 / 1,025,014 | 27 / 4,507,947 |

**EXECUTED** · Posting payload in bytes was identical on the two engines at every sampled visibility. Grep fetches only selected gram payloads, excluding scalar metadata. Search block bytes are the fetched `doc_ids`, `tfs` and `dls` blobs. Its term-summary blobs are shown separately. None of the other three verbs fetched a posting blob.

| Files | Scoped grep | Unscoped grep | Search blocks, either scope | Search summaries, either scope |
|---:|---:|---:|---:|---:|
| 50,000 | 0 | 4,024 | 3,028 | 79 |
| 100,000 | 204,036 | 204,036 | 154,594 | 3,990 |
| 1,000,000 | 2,004,044 | 2,004,044 | 1,518,660 | 39,151 |

**EXECUTED** · A SQLAlchemy listener counts cursor executions, including session settings, excluding transaction delimiters and instrumentation queries. Buffered DBAPI rows are counted and their named blobs measured before SQLAlchemy materializes results. Postgres visits are differences in `pg_stat_xact_user_tables.seq_tup_read + idx_tup_fetch` inside the same transaction, before and after every statement, restricted to the fixture schema. Parallel query was disabled to cover one backend. SQLite uses [visits.c](../index/visits.c) to sum loop `NVISIT` for executed statements. Both counters were calibrated against a three-file query. The per-stage buckets classify statement text. The totals are engine counters.

**INFERRED** · A Postgres heap-tuple counter can miss index-only work and a SQLite loop counter includes visits to intermediate results. Neither measures page reads or CPU. The useful comparison holds the engine and query constant. Exact plans and counts can vary with statistics.

## 3. Where the extra work and answer changes enter

**READ** · [listings.py](../../../src/vfs/storage/backends/database/listings.py) fetches direct children by parent before checking `view.shows` and hidden directories on the road to an allowed descendant. [reads.py](../../../src/vfs/storage/backends/database/reads.py) judges glob candidates after SQL. [pathterms.py](../../../src/vfs/storage/backends/database/pathterms.py) builds grep and search scope IDs from the path or segment table. These IDs precede the per-entry visibility checks.

**EXECUTED** · [plans.py](plans.py) replayed captured statements with `EXPLAIN ANALYZE` on Postgres and `EXPLAIN QUERY PLAN` on SQLite, separately from the counts. At 10,000 files with one visible match, [Postgres](evidence/plans.jsonl) scanned 10,008 entries and 10,005 path-segment rows to nominate 9,001 scope IDs. SQLite sought the segment in an index then looked up entries by identity. Both still returned all 9,001 IDs to the caller process.

**READ** · [grep.py](../../../src/vfs/storage/backends/database/grep.py) selects grams by document count and prices their stored bytes against the length of the scope. It takes the first candidates or the first scope IDs before checking visibility. The shipped [candidate budget](../../../src/vfs/ops.py) is 25,000. [search.py](../../../src/vfs/storage/backends/database/search.py) narrows to the scope's chunks at up to 5,000 scope IDs. A larger scope loses this narrowing. The fusion depth is 1,000 chunks. With a partial caller, the visible lexicon already supplies a candidate list, so the probe loop stops after the first window even if no hit survives the scope gate.

**EXECUTED** · At 100,000 files, all first 25,000 scoped grep candidates were invisible. The marker disappeared and a truncation error appeared. Unscoped grep also lost the marker. A caller with 10,000 visible files could read 1,001 higher-scoring files outside the scope. Search initially found the marker. Adding only hidden siblings widened the scope and search returned no hit, changing `rows`, `legs` and `errors`. The two smaller visible sets had fewer than 1,000 stronger matches and still got the marker. Unscoped best-hit search remained identical for the four paired sets. These controls separate a changed result from a more expensive unchanged result.

**READ** · [lexical.py](../../../src/vfs/storage/backends/database/lexical.py) computes the partial reader's corpus count and average length by joining documents against visible entries. It fetches every block for each query term and resolves the union of chunk IDs to check visibility. Even an exact scope does not remove that work.

**EXECUTED** · At one million files and 1,000 visible, SQLite spent 2,001,020 visits in the corpus aggregate, 1,004,002 resolving term IDs and 1,000,002 obtaining the scope. The [10,000-file plan](evidence/plans.jsonl) shows the mechanism. SQLite materializes visibility, reads the epoch through the lexical index and probes visibility through a Bloom filter. Postgres scanned all lexical documents in the aggregate. A correct aggregate over visible rows may still require work tied to hidden rows.

## 4. Smaller controls isolate the decisions

**EXECUTED** · [pairs.py](pairs.py) uses only storage verbs to change state. [Both engines](evidence/pairs.jsonl) compare full answers for scoped and unscoped grep and lexical search while retaining the same visible files and mount. With five readable files, the ordinary thresholds yielded equal answers. Lowering the grep cut to 2, the search scope cut to 4 and the fusion depth to 1 isolates each cause.

| State versus the clean control | Scoped grep | Unscoped grep | Scoped search |
|---|---|---|---|
| Six hidden files indexed first | one hit becomes zero | two hits become zero | one hit becomes zero |
| Six hidden files still awaiting indexing | same hit, truncation warning disappears | unchanged | one hit becomes zero |
| Six hidden files deleted, destroyed and rebuilt | unchanged | two hits become zero | unchanged |

**EXECUTED** · In the dirty state, the scope grew from 4 to 10 IDs and grep stopped deferring. In the destroyed state, five chunks physically remained and the epoch still reported eleven documents. A new hidden nonmatch followed by another rebuild forced a fresh six-document index. That state is the clean control. Unscoped search was unchanged in all three comparisons.

**READ** · The [build decision](../../../src/vfs/storage/backends/database/indexing.py) in `_work_pending` checks the fingerprint, published deltas and pending entries. A destroyed row is absent from the pending-entry check.

**EXECUTED** · The reference calculation in [pairs.py](pairs.py) collects visible live file IDs, intersects them before both scope decisions and the grep cap, and recomputes gram counts and lengths over dense visible IDs. With the lowered thresholds every field in all four calls then agreed across all three comparisons on each engine. This reference calculation reads global blobs and materializes visible IDs. It establishes semantics on the sample.

**EXECUTED** · A separate pricing test held the scope at exactly seven visible files. Inserting 128 matching hidden files **outside** the scope changed the selected gram bill from 8 to 524 bytes. At the lowered cut, even after filtering the scope, deferred verification replaced the only hit with an empty truncated answer. Recomputing visible metadata kept the bill at eight bytes and preserved every field.

**INFERRED** · Filtering IDs before a cut is necessary and insufficient. A planner may switch strategies on global estimates only if those strategies agree on matches, ordering, scores and diagnostics. Otherwise the estimate itself needs a visibility-safe basis. Retired and destroyed IDs must be eliminated before any cut, including when a full pass would otherwise skip publication.

## 5. A bounded improvement for literal roots

**EXECUTED** · [seeks.py](seeks.py) clips the caller's grant ranges to the open path interval beneath `/scope`. It separately probes owner and everyone permissions, rechecks `view.holds`, and restores ancestors for the listing's road test. Only these paths or file IDs reach the original listing, glob, grep or search logic. This is a serial, in-process spike for one live literal root. The [results](evidence/seeks.jsonl) compare every field with a direct query of the only accessible target. The 100,000-file run used a fresh expansion. The million-file probes reopened the completed matrix fixtures before their cleanup.

| Engine | Files | ls statements / visits | glob statements / visits | grep statements / visits |
|---|---:|---:|---:|---:|
| postgres | 100,000 | 7 / 13 | 5 / 18 | 10 / 26 |
| postgres | 1,000,000 | 7 / 11, 7 / 13 | 5 / 7, 5 / 18 | 10 / 26 |
| sqlite | 100,000 | 6 / 7 | 4 / 3 | 9 / 11 |
| sqlite | 1,000,000 | 6 / 7 | 4 / 3 | 9 / 11 |

**EXECUTED** · Each projected grep fetched zero posting bytes. Each listing and glob added one statement. No derived rows were built for this change and no write statement changed. On SQLite at 10,000 files the owner branch initially used the path index, paying for 9,000 hidden siblings. Pinning the existing owner index reduced visits from 9,008 to 7 for ls, 9,004 to 3 for glob and 9,012 to 11 for grep. The [plan trace](evidence/plans.jsonl) confirms the index change. Postgres used the owner index without a hint. At 100,000 files with 100 visible, the same scope projection still cost search 351,926 visits on Postgres and 302,535 on SQLite, with the full posting payload on each.

**EXECUTED** · [rights.py](rights.py) rechecked the projection through five states encompassing the owner right after revocation, a group grant to a nested file, membership removal, opening a subtree and closing it. The [twenty paired results per engine](evidence/rights.jsonl) all agreed, including the directory shown solely to reach a child. Through `AsyncVirtualFileSystem`, an explicit allow policy gave the same dirty-file counterexample as no policy. Denial returned a stable refusal.

**INFERRED** · Literal-root clipping is worth specifying for selective scopes. It does not bound arbitrary wildcard expansion, large owner sets, directory traversal or global lexical statistics. The spike uses the tiny fixture's point and interval lists. A general implementation must respect bind budgets, use the engine's range source for large lists, trim only proven-safe subtrees and preserve roads, tombstones and relabel holes. The [index research](../README.md) must also price and validate live document membership and term statistics before any approximate cut. No new query limit follows from these observations.

## 6. What happens if search reads authorized chunks first

**EXECUTED** · [forward.py](forward.py) combined the clipped search above with a different source of lexical information. The fixture has clean chunks, no pending relabel, one live epoch, a literal scope and no vectors. The scratch hook replaces both global summary retrieval and visible lexical assembly during one call. It unions and deduplicates authorized entry ids from grants, everyone and ownership, seeks their chunks, sorts by chunk id, and invokes the ordinary native builder. PostgreSQL uses a lateral lookup with OFFSET 0. SQLite pins the existing indexes and join order. The scorer uses a safe loose maximum of `idf × (1 + k1)`. The remaining scoped search code and response construction stay in place. No extra persistent writes.

**EXECUTED** · [All 28 calls](evidence/forward.jsonl) matched the full result of ordinary search scoped directly to the sole authorized marker at the earliest observation for that cohort. Within each cohort this also tests adding hidden files without changing the result. All used 11 statements on PostgreSQL and 10 on SQLite, fetched no stored posting or summary blobs and fetched as many chunk texts as visible files. The last column is text payload, excluding row framing, ids and all other response data.

| Visible files | PostgreSQL visits 100k / 1M | SQLite visits 100k / 1M | Chunk text bytes |
|---:|---:|---:|---:|
| 100 | 221 / 221 | 211 / 211 | 1,297 |
| 1,000 | 2,020 / 2,022 | 2,012 / 2,012 | 12,997 |
| 10,000 | 20,019 / 20,019 | 20,013 / 20,013 | 85,012 |
| 50,000 | 150,027 / 100,020 | 100,014 / 100,014 | 405,012 |
| 100,000 | — / 200,021 | — / 200,015 | 805,012 |
| 500,000 | — / 1,500,027 | — / 1,000,016 | 4,005,012 |

**EXECUTED** · After the measured call for 100 visible files at one million, a separate standard search captured the original candidate-resolution joins. On both engines there were 15 joins with 32,668 parameters and one with 10,998. One more 103-parameter query hydrated visible hits. EXPLAIN of the first large PostgreSQL join showed a scan of 1,000,008 entries against 32,667 lexical documents. The shorter tail sought entries by index. SQLite sought both relations for the large and small joins. These are representative replans. The independent matrix recorded 18,007,950 sequential tuple reads in the whole PostgreSQL call.

**INFERRED** · This is an exact reference path for selective, clean views in the fixture. Reading every authorized chunk and rebuilding postings during one request scales with visible text, including materialization and sort memory. PostgreSQL still switched to broader work at 50% visibility. Real files have more than one or two words. A general fallback must page or spill, consume the same corrected dirty set and use the full range and live-label machinery. This implementation has no general hidden-work proof.

## 7. Reproduction and remaining work

**EXECUTED** · The scripts run from the repository root after installing the project and native extension. Use a disposable Postgres database with pgvector and set `READS_URL` to its SQLAlchemy `postgresql+asyncpg` URL. Each run creates a random schema and removes that schema on exit. For the SQLite visit counts, use the `libsqlite3.so.0` built with [the scan hook](../index/visits.c) first on `LD_LIBRARY_PATH`. Run each command alone so the SQLite process counters cover only one call. [checks.py](checks.py) validates the retained evidence without a server or elapsed-time assertion.

```bash
R=agents/2026-12-12-reference-scale/reads
uv run --no-sync python "$R/checks.py" --summary
for engine in postgres sqlite
do
    timeout 2400s uv run --no-sync python "$R/matrix.py" "$engine" --extra
    timeout 1800s uv run --no-sync python "$R/seeks.py" "$engine"
    timeout 180s uv run --no-sync python "$R/pairs.py" "$engine"
    timeout 180s uv run --no-sync python "$R/rights.py" "$engine"
    timeout 180s uv run --no-sync python "$R/plans.py" "$engine"
    timeout 1800s uv run --no-sync python "$R/forward.py" "$engine"
done
timeout 180s uv run --no-sync python "$R/seeks.py" sqlite --through 10000 --free
timeout 180s uv run --no-sync python "$R/seeks.py" sqlite --through 10000
```

**INFERRED** · Repeat the same paired suite with mixed owners, overlapping grants, a relabel in progress, moves after indexing, stale replacements, many live deltas and realistic chunk distributions. Require equality against a fresh visible-only build before adopting any planner shortcut. Timing, multitenant scheduling and approximate vector behavior require separate tests.

**INFERRED** · A hidden file must disappear before it can change the plan's observable decisions.
