# Spec review: `read` checks every body it serves against its recorded hash

One reader, a fresh pass that did not write the spec, of [the spec](../spec.md) as committed on `dev` at `bd9bc4d1`, read on branch `a-read-refuses-a-body-that-fails-its-recorded-hash` cut from that commit with nothing between. The reader was given the spec path, `AGENTS.md`, the `spec_review` skill and the live tree, and was not given the author's summary, transcript, reasoning or expected verdict. The box was about 20 minutes, inside the skill's 45 for a spec that touches the storage backend and a verb's contract; every step was reached. Probes: (1) a scratch script on a SQLite file through `SQLiteStorage` planted `ROTTEN` into a `vfs_content` row and the bytes `ca\xff` into another; `read` answered `success=True` with `ROTTEN`, and the second answered `vfs.unavailable`, `retryable=True`, "Could not decode to UTF-8 column 'content'" (EXECUTED), so the spec's two central claims about today hold; (2) `src/vfs/models/rows.py:507` and `:518` declare `vfs_content.content` and `vfs_blobs.data` `nullable=False` (READ); (3) every open branch of `origin` that adds commits over `dev` was diffed against `reads.py` and `backend.py` (EXECUTED, `git diff --stat` per branch). Labels: EXECUTED means a command ran; READ means the file cited was read; INFERRED means reasoning from the two.

## Decisions, one line each

1. `content_digest`: holds; `measure_text` and `measure_bytes` spell `hashlib.sha256` at `version.py:79`, `:84` and `Version.reconstruct` at `:223` (READ).
2. `offloaded_per_call` in `offload.py`: holds; `_measured` now sits at `writes.py:1420`, called at `:162` and `:377` (READ), not at the lines the spec cites.
3. The threshold stays: holds, a ruling.
4. `ErrorKind.integrity`, retry class `never`: holds; `schema_mismatch` is the precedent at `kinds.py:99`, `:284` (READ).
5. The contract words and the `data` record: holds; no body byte rides the error.
6. The check covers `content` of a text row and `data` of a bytes row: holds.
7. Missing judged by the body table's own key: rests on two false premises, M1.
8. Refusals before any hash: holds; `_point_rows` keeps its order at `reads.py:923-969` (READ).
9. Two agreeing sightings: holds; a finding keyed by vid is sound now that every row carries one (`reads.py:116`).
10. The second read is a redrive: holds; `_rows` runs each attempt in a fresh session under `with_retry` (`backend.py:1413-1427`, READ). Note: the open in-doubt branch routes `StaleSnapshot` exhaustion through `classify_failure` (EXECUTED, its diff of `backend.py`); the exhaustion test asserts the kind and the retry flag, not the route, so it holds either way.
11. Hash inside the attempt's session: holds.
12. Batch semantics and the error at the target: holds.
13. The salvage read: holds; belongs to a second landing, M3.
14. A salvage read of a missing body is refused: holds.
15. `verify` on every face: holds; a second landing, M3.
16. The cast where `content_bytes` is declared: holds; `content_for_entries` already casts at `reads.py:799` (READ).
17. `grep` and `search` unverified: holds.
18. The `read_check` trait: holds; its promise names the salvage read, which the first landing does not ship, L2.
19. Every other verb works on a damaged file: holds.
20. `copy` keeps the damage: holds.
21. Two new modules and `reads.py` shrinks: the move collides with an open branch, M2.
22. The roadmap corrected: holds; story K3 criteria 2 and 4 stand at `roadmap.md:162`, `:164` (READ).
23. `IntegrityContract`: holds; the conformance classes now also carry `VidContract` (`tests/storage/test_conformance.py:66`, `:103`, `:183`, READ).
24. Salvage on a storage without the trait: holds; a second landing.
25. A restamped body that is not UTF-8: holds.

## Acceptance criteria, countable as written

Every test names a node id and counts statements, hashes, hops, rows or errors; none names a clock. `test_a_damaged_read_issues_two_body_statements_and_a_healthy_read_one` and `test_a_ten_thousand_path_read_adds_no_statement_and_one_hop` are countable through `tests/support/statements.py` (READ). The 10,000-path test counts 11 statements under a narrowed `in_list_budget` and 22 on a fault: countable. The list holds about forty tests across two behaviours, which is the scope finding M3, not a countability one.

## The diagram and the scope

The diagram: the spec has no Architecture section and no Mermaid block; agent specs under `agents/` do not carry one (the four landed specs read for this review carry none), so this is not ranked.

The scope: two landings, not one, M3.

The dependencies: the vid spec's first landing is merged on `dev` (READ, `reads.py:116`, `:119`, `:165`), not an open branch as the spec says, L1; the deletes spec is not built (READ, its status line); 179-3 is not built and `protocol.py` has no fault model, so the docs item that waits on it adds nothing (READ, grep); the open branch `a-cascade-leaves-no-row-a-concurrent-write-created-beneath-it` rewrites `reads.py` around `stat_rows`, `mappings_by_path`, `screen` and `observe` (EXECUTED, its diff hunks at `:207`, `:224`, `:286`, `:294`), M2.

## Scale and the production posture

Per verb call: one sha256 of what the read returns, 3.3 µs at the 4 KB median, about 0.4 CPU-seconds a day over 112,500 reads (INFERRED from the spec's timing and the deployment table); a read pays in proportion to what it returns, never to the corpus. No statement is added to a healthy read; the select gains `content_hash` and `source` only when the projection left them out. The confirming read is paid only on a fault, at twice a healthy read's statements, at most four times under churn, the wait taken with no session open. The offload threshold bounds the loop's time at one threshold's worth of hashing a call and one hop beyond it. A 10,000-path batch binds through `rows_by_path`, already chunked by `membership_budget`; the findings set is bounded by the batch the caller chose. Nothing unbounded; no lock.

## Constitution and CLAUDE.md checks

Article 1: the spec composes Entry (its row and body) and adds no primitive. Article 4: the trait declares the capability. No numpy, no designed cap, no fallback engine: `hashlib` is the standard library, measured faster than the Rust `sha2` crate in the cited memo. Imports and comments are rules for the build. Decision 7 quotes "Never assume SQLite" as an `AGENTS.md` rule; no such sentence is in `AGENTS.md` (EXECUTED, grep), M1.

## Premortem

1. The build moves `_point_rows` and its neighbours to a new module while the deletes branch rewrites them in place, and whichever merges second carries a conflict across a file split: M2.
2. The SQLite cast makes every `content` value arrive as bytes, a bytes row's rendering included, and a forgotten decode feeds bytes to `Observation`: decision 16 and choice 4 already name it, checked and found clean.
3. A named caller's confirming read repeats its rights reads, and a test that counts all statements fails on a warm cache: decision 10 counts body statements only, checked and found clean.

## Findings, most severe first

M1, [decision 7](../spec.md#7-a-missing-body-is-judged-by-the-body-tables-own-key-a-null-hash-is-unhashed-and-the-order-is-missing-unhashed-mismatch). The decision selects each body table's `entry_id` under two new labels to tell a missing body row from a stored `NULL`, and gives as reason an `AGENTS.md` sentence that does not exist; both body columns are `NOT NULL` (`rows.py:507`, `:518`), so on both engines a `NULL` body out of the left join is a missing row and nothing else. Built as written it adds two columns to every checked select and a branch for a row that cannot exist. Fix text: "A body is `missing` when the joined body column reads `NULL`: `vfs_content.content` and `vfs_blobs.data` are `NOT NULL` (READ, `rows.py:507`, `:518`), so on SQLite and Postgres alike a `NULL` there means the left join found no body row, and an out-of-band writer cannot store a `NULL` body. No body key is selected. A `missing` or `unhashed` body takes no hash and no hop; `missing` is judged first because nothing can be served from it." Closed by that text.

M2, [decision 21](../spec.md#21-the-code-goes-in-two-new-modules-and-readspy-shrinks). Moving `read_rows`, `stat_rows`, `_point_rows` and `render_notes` out of `reads.py` turns the open branch `a-cascade-leaves-no-row-a-concurrent-write-created-beneath-it`, whose hunks edit `stat_rows` and its neighbours in place, into a conflict across a file split, and the spec does not name that branch. Fix text: "The check is a new `src/vfs/storage/backends/database/integrity.py`, which holds `Finding`, `BodyCheck`, `Screened` and the decode of decision 16. `reads.py` keeps `read_rows`, `stat_rows`, `_point_rows` and `render_notes` where they are and gains the least that lets the check run: `read_rows` and `_point_rows` take `check: BodyCheck | None`, `_point_rows` hands the rows past its refusals to the check before it observes them, and `_entry_projection` adds the recorded hash, the source and the cast when a check is on. `reads.py`'s entry in `MODULE_LINE_BASELINE` rises by the lines it gains, as `backend.py`'s does (choice 7); the move of the point reads to a module of their own follows once the open branches that edit them have landed. Reason: open pull requests rewrite `reads.py` around these functions, and a smaller hunk in place merges where a move does not." Closed by that text.

M3, [Scope](../spec.md#scope). Twenty-five decisions and about forty tests are two landings: the check and refusal on every face, and the salvage read with its keyword on every face, its trait dispatch and the docs of each face. Fix text: a section "Landings": "Landing 1, the check: decisions 1, 2, 4 to 12, 16, 18 (its promise without the salvage clause), 19, 20, 21, 22, 23 and 25's plain-read half, choice 4, and every test that does not call `verify`. Landing 2, the salvage read: decisions 13, 14, 15, 17, 24, the salvage half of 25, choices 3 and 8, the trait's salvage clause, the `verify` tests, the chained-grep test, and the docs of `read` on each face. Each landing leaves the tree green and stands alone: after landing 1 a damaged file is refused, and is rewritten by `write` and removed by `delete`, so the ruling's 'neither read, rewritten nor removed' does not arise." Closed by that text.

L1, [Builds on](../spec.md#builds-on) and [What the code does today](../spec.md#what-the-code-does-today). The vid spec's first landing is merged (`reads.py:116`, `:119`, `:165`, READ); the line numbers are of `27f3d24d`: `_point_rows` is at `reads.py:923`, `render_notes` at `:972`, `_entry_projection` at `:1152`, `_measured` at `writes.py:1420` with callers at `:162` and `:377`, `ErrorKind`'s liveness group at `kinds.py:97-99`, and the baselines are `reads.py` 1,199 and `backend.py` 1,565 (`tests/lint/allowlist.py:28-30`). Fix text: the status line says the facts were trued on `dev` at `bd9bc4d1`, and the vid line reads "built on `dev`: every row carries `vid`, and `read_rows` takes `mint: VidMint` (READ, `reads.py:116-119`, `:165-175`)".

L2, [decision 18](../spec.md#18-the-storage-declares-the-read_check-trait). Under M3's split the trait ships before the salvage read. Fix text: "In landing 1 the `SupportsTraits` docstring promises that a read that serves a whole body with a recorded hash checks it and refuses one that fails; landing 2 adds 'and serves it with a warning under `verify=False`'."

L3, [What the docs must say](../spec.md#what-the-docs-must-say). 179-3 has not landed and `protocol.py` has no fault model (READ, grep), so its item adds nothing now. Fix text: "179-3 has not landed on `dev` at `bd9bc4d1`; the three sentences are that unit's to write."

## Checked and found clean

Decisions 1 to 6, 8 to 20, 22 to 25 against the tree; the cost table against the reference deployment's per-verb-call, per-batch and per-lock multipliers; the redrive's wait taken with no session open (`backend.py:1420-1427`); the cast precedent at `reads.py:799`; the two EXECUTED claims of today's behaviour re-run; every acceptance test countable; no open question and no placeholder in the spec; the choices each name their other side.

## Disposition

M1: fixed: decision 7 now judges `missing` by the `NOT NULL` body column reading `NULL` and selects no body key.

M2: fixed: decision 21 now keeps the point reads in `reads.py` with a `check` hook, puts the check in `integrity.py`, raises `reads.py`'s baseline by its growth, and names the open branch.

M3: fixed: a section "Landings" splits the spec into the check (landing 1) and the salvage read (landing 2).

L1: fixed: the status line, the vid line and the line numbers are trued at `bd9bc4d1`.

L2: fixed: decision 18 states the landing 1 promise and the clause landing 2 adds.

L3: fixed: the docs item says 179-3 has not landed and nothing is added.

## Verdict

Not yet: M1, M2, M3.

2026-12-04, re-read on the amendment commit: Fit to build.
