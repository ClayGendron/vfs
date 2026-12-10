# An unavailable error that no retry clears says so

A draft, written on 2026-12-10. It is not reviewed, and nothing is built. Every claim about the tree was checked at `91af9b18`, the head of the open branch `a-files-history-is-complete-and-a-write-is-safe` (pull request 129), and not at `dev`, because one of the producers it names, `meta_row_missing`, exists only on that branch. It serves no roadmap story by name. It comes from finding L1 of [the follow-up review of pull request 129](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-follow-up-code-review.md), whose Disposition left the printed line as work for a spec of its own.

## The outcome wanted

A caller that reads an error line can trust its last words. Today a refusal that no retry can clear, such as "no index is published yet; run rebuild", ends "Retry shortly; the resource is temporarily unavailable. (retry: transient)". After this work the same refusal ends "(retry: never)" and its hint says the same call sent again fails the same way. A program that reads `ResultError.retry_class` gets `never` for it as well. A line that does say "retry: transient" then means what it says: sending the call again, later, may succeed.

## Builds on

- The error vocabulary and its contract table, built on `dev`: `ErrorKind`, `RetryClass`, `KindContract` and `KIND_CONTRACTS` in `src/vfs/result_errors.py`, and the one constructor `classified` (`src/vfs/result_errors.py:597`).
- Prefix dispatch, built on `dev`: `kind_family` (`src/vfs/result_errors.py:393`) resolves a kind to its longest known dotted prefix, so a reader that does not know a child kind treats it as its parent.
- The renderer, built on `dev`: `_error_line` (`src/vfs/results/render.py:449`).
- Pull request 129, on the open branch `a-files-history-is-complete-and-a-write-is-safe`, not merged. It adds `meta_row_missing` (`src/vfs/storage/backends/database/retention.py:94`), one of the producers decision 3 moves. This work is built after that pull request lands. Nothing else in it is relied on.

## Terms

- **Retry class.** What the contract table says a retry can do for a kind: `never`, `transient` or `refresh` (`RetryClass`, `src/vfs/result_errors.py:182`). It is derived from the kind and is never sent on the wire.
- **`retryable`.** A boolean field on each `ResultError` (`src/vfs/result_errors.py:461`), set by the producer, sent on the wire, `False` unless the producer passes `True`.
- **Producer.** A place in `src/` that builds an error with `classified`.
- **Base kind.** The kind `vfs.unavailable` itself, as opposed to a kind beneath it such as `vfs.unavailable.integrity`.

## What the code does today

1. The printed line takes its hint and its retry word from the kind alone. `_error_line` looks up `KIND_CONTRACTS[kind_family(error.kind)]` and appends `— {hint} (retry: {contract.retry_class})` (`src/vfs/results/render.py:477-481`). It never reads `error.retryable`. `ResultError.retry_class` does the same lookup (`src/vfs/result_errors.py:493`).
2. The base kind's row is `transient` with the hint "Retry shortly; the resource is temporarily unavailable." (`src/vfs/result_errors.py:329`). Its comment in the vocabulary reads "a resource failed; retry shortly" (`src/vfs/result_errors.py:143`).
3. `src/` builds the base kind in 34 places: 33 direct calls of `classified`, counted by a syntax-tree pass, and one through variables (`storage/backends/database/point_reads.py:249`). Seven always pass `retryable=True`, one passes it for one of its two callers (`maintenance.py:875`), and 26 never do. The 26 are listed under decision 3 and under Left as it is.
4. EXECUTED on SQLite at `91af9b18`: `refresh()` before any rebuild answers kind `vfs.unavailable`, `retryable=False`, `retry_class=transient`, and prints `ERROR: Unavailable: no index is published yet; run rebuild — Retry shortly; the resource is temporarily unavailable. (retry: transient)`. `set_trash_days` on a mount whose `vfs_meta` row was deleted prints the same ending after "the mount's metadata row is missing; repair or re-provision the mount".
5. The vocabulary already holds kinds beneath the base kind for conditions a retry does not clear, each with its own class and hint: `vfs.unavailable.schema` (`never`), `vfs.unavailable.integrity` (`never`) and `vfs.unavailable.in_doubt` (`refresh`) (`src/vfs/result_errors.py:145-147`). `tests/results/test_result_laws.py::TestKindContracts::test_integrity_degrades_to_unavailable_and_is_never_retried` pins the second.
6. The field cannot be read as "never" across kinds. The other four kinds whose class is `transient` (`vfs.unavailable.backend`, `vfs.busy`, `vfs.timeout`, `vfs.cancelled`) are built in 12 places, by the same pass, and 11 of them leave `retryable` at its default of `False`; only `core.py:242` passes `True`.
7. Two places in `src/` read the field. `src/vfs/storage/backends/database/writes.py:448` reads it on a `conflict`. `src/vfs/storage/slicing.py:136` treats a base-kind error with `retryable` false, at a path, as "this row's body was not verified", beside `vfs.unavailable.integrity`.
8. The docstring of `ResultError` names every field but `retryable` (`src/vfs/result_errors.py:416-451`). The only statement of what the field means is one sentence about `conflict` in the docstring of `ErrorKind` (`src/vfs/result_errors.py:103`).
9. The shell prints a kind's words by family (`host_error_code`, `src/vfs/shell/invocation.py:364`), and the raise rule picks an exception by family (`exception_for_kind`, `src/vfs/exceptions.py:89`). A new kind beneath the base kind prints `Input/output error` and raises `VFSError`, as the base kind does, with no row added.

## The problem

The same error tells a caller two things that disagree. The record says `retryable=False`; the line it prints says "Retry shortly" and "retry: transient". A caller that reads the line and is told to retry sends the call again, gets the same answer, and has spent a call; a program that reads `retry_class` loops with backoff on a mount that needs repair.

The cost rides on the verb call. The reference deployment makes about 150,000 verb calls a day. A mount with no published index refuses every `refresh` and every ranked `search` this way until someone runs `rebuild`, and each refusal invites one more call.

The cause is that the base kind holds two different conditions. One is the condition its contract describes: a resource failed for now, and the same call may succeed later. The other is a state that stays until someone changes it: a missing privilege, a server too old, a mount row that is gone, an index that was never built, a stored text that is not UTF-8. The contract table can give a kind only one class, so the second condition prints the first one's advice.

## Decisions

1. **The printed hint and retry word stay derived from the kind alone, and the renderer does not change.** The class is "derived, never wired" by the vocabulary's own statement (`src/vfs/result_errors.py:183`), and the table "lives in code, not on the wire, so a wrong word is fixable everywhere" (`src/vfs/result_errors.py:212`). A renderer that read `retryable` would make the class depend on a wired field whose default cannot mean "never" (fact 6): the 11 producers of the other transient kinds would print "never" until each was audited, and every transient kind would need a second hint. The public precedent is the same split: gRPC keeps `UNAVAILABLE` for a call the client "can retry", and a separate code, `FAILED_PRECONDITION`, for a call the client "should not retry until the system state has been explicitly fixed" (`google/rpc/code.proto`, the guidance above `FAILED_PRECONDITION`).

2. **One kind is added beneath the base kind: `ErrorKind.unmet_requirement`, with the value `vfs.unavailable.requirement`.** Its row in `KIND_CONTRACTS` is: phrase "Requirement not met"; class `RetryClass.never`; hint "The same call sent again fails the same way; change what the message names first."; path referent "the implicated entry, when one is known; otherwise None with source as locus". Its comment in the vocabulary is "EIO: the call needs a state someone must first put right; do not retry". The member name describes and the value is one short segment, as `schema_mismatch` and `vfs.unavailable.schema` are. It sits beneath the base kind so that a reader without it in its vocabulary still treats it as `vfs.unavailable`, prints `Input/output error` in the shell and raises `VFSError` (fact 9); no row is added to `_HOST_ERROR_TABLE` or `_KIND_TO_EXC`. No string is retired, so `_KIND_ALIASES` does not change.

3. **Eighteen producers move from the base kind to `unmet_requirement`.** Each keeps its detail, severity, path and `data`. Each passes no `retryable`, since the kind now carries the fact. The line numbers are at `91af9b18`; every path is under `src/vfs/`.

   | Producer | What its detail says |
   |---|---|
   | `storage/backends/database/engine.py:543` | the server is older than the oldest vfs supports |
   | `storage/backends/database/engine.py:582` | the engine function ranked search needs is missing |
   | `storage/backends/database/engine.py:674` | the database is inconsistently provisioned; repair or re-provision the mount |
   | `storage/backends/database/schemas.py:167` | the role lacks a privilege first touch needs |
   | `storage/backends/database/schemas.py:173` | the schema does not exist |
   | `storage/backends/database/schemas.py:186` | the role may not create tables in the schema |
   | `storage/backends/database/schemas.py:204` | the role may not create the schema |
   | `kernel_store/store.py:856` | the role may not make or write the kernel's tables |
   | `storage/backends/database/retention.py:96` | the mount's metadata row is missing |
   | `storage/backends/database/indexing.py:172` | the published index was built under other index options; run rebuild |
   | `storage/backends/database/indexing.py:522` | no index is published yet; run rebuild |
   | `storage/backends/database/indexing.py:526` | the published index holds no text yet; run rebuild |
   | `storage/backends/database/maintenance.py:783` | a warning: the embedding model changed since the last rebuild; run rebuild |
   | `storage/backends/database/write_checks.py:190` | the stored text is not UTF-8 |
   | `storage/backends/database/integrity.py:485` | the stored text is not UTF-8; a warning when the read salvaged the row |
   | `storage/backends/database/point_reads.py:316` | the stored text, or the stored rendering as a warning, is not UTF-8 |
   | `storage/backends/database/integrity.py:241` | a warning: the stored rendering is not UTF-8 |
   | `storage/backends/database/acceptance.py:167` | the body cannot be accepted as it is stored |

   The reason is the same for each: the state the detail names stays until a person or a system verb changes it, so the base kind's advice is false for it. `vfs.unavailable.schema` and `vfs.unavailable.integrity` keep their producers; neither's phrase fits these.

4. **`retryable` gets a written meaning, and the base kind's row keeps its class.** The docstring of `ResultError` gains one sentence: `retryable` is the producer's statement that the same call, sent again unchanged, may succeed; code may read it; the printed advice comes from the kind and never from it. This is the sense its two readers and the sentence about `conflict` already use (facts 7 and 8). The base kind stays `transient` with its hint, since after decision 3 its error-severity producers are the ones that pass `retryable=True`.

5. **The slicing check reads the kind and not the flag.** `src/vfs/storage/slicing.py:136` becomes: an error at a path whose kind is `integrity` or `unmet_requirement`. The three producers that reach it at a path (`write_checks.py:190`, `integrity.py:485`, `point_reads.py:316`) are among the eighteen, so the rows it marks unverified are the same. A flag that stands for a kind is the hidden field the coding standard's smell list names.

6. **A lint holds the base kind to its contract.** A test under `tests/lint/` reads `src/` as syntax trees and fails on a call `classified(ErrorKind.unavailable, ...)` that passes no `severity` and does not pass `retryable=True`. A call with no `severity` is an error, and an error of the base kind that is not retryable is the defect this spec removes. The allowlist in `tests/lint/allowlist.py` holds one entry, `src/vfs/pairs.py:566`, with the reason given under Choices to confirm. `tests/lint/test_code_shape.py` is the precedent for a syntax-tree rule over `src/` with a named allowlist.

## Left as it is

- **Seven advisories at warning or info severity that pass no `retryable`:** `base.py:1512` (the kernel's expired records were not removed), `storage/backends/database/replays.py:455` (a reclaim chunk failed), `storage/backends/database/signals.py:233` (a signal was not applied), `storage/backends/database/engine.py:384` and `:934` (a planner-statistics step failed), `storage/backends/database/embed.py:632` (no embedding provider is configured) and `kernel_store/store.py:267` (the change is committed and the kernel's record of it was not written), with `maintenance.py:875` when its caller is `refresh`. None fails its call. For most, a later pass of the system does the work again, so "retry shortly" is loose and not false; for the two that say the write is committed it is wrong advice. Whether a line that does not fail its call should carry retry advice at all is a question about every kind, not this one. It is listed under Choices to confirm.
- **The other four transient kinds** and their 11 producers that leave `retryable` unset (fact 6). Decision 1 means their printed lines are already what their kinds say.
- **`conflict` and its `refresh` class.** Its hint, "Read the entry again, then retry.", is true whether or not the record is retryable.
- **The renderer, the wire shape of `ResultError`, and the rollup and dedup keys that include `retryable`** (`src/vfs/results/envelope.py:450`, `src/vfs/results/render.py:441`).

## Tests

Each is written and seen failing before the code that passes it.

1. `tests/results/test_result_laws.py::TestKindContracts::test_an_unmet_requirement_is_never_retried_and_reads_as_unavailable_to_an_older_reader`: the value is `vfs.unavailable.requirement`; its class is `never`; `kind_family("vfs.unavailable.requirement.index")` is `unmet_requirement`; `exception_for_kind` gives `VFSError`. The existing `test_contract_table_is_total_over_the_vocabulary` covers the row's presence.
2. `tests/results/test_render.py`, one new node, `test_an_unmet_requirement_says_never_and_names_no_retry`: the whole line of `classified(ErrorKind.unmet_requirement, detail="no index is published yet; run rebuild")` equals `ERROR: Requirement not met: no index is published yet; run rebuild — The same call sent again fails the same way; change what the message names first. (retry: never)`.
3. `tests/lint/test_code_shape.py`, one new node, `test_an_unavailable_error_is_built_retryable`: decision 6. On the tree at `91af9b18` the rule names 15 calls: `src/vfs/pairs.py:566` and fourteen of the eighteen, the other four being the ones that pass a `severity`. It is seen failing on those fourteen before decision 3 is applied, and passing after.
4. `tests/shell/test_refusal_words.py`: `THE_FAMILY` gains `ErrorKind.unmet_requirement`, so the existing family tests show it prints `Input/output error`.
5. The tests that pin a moved producer assert the new kind in place of the base kind, and one in each group also asserts `retry_class is RetryClass.never`: `tests/storage/database/test_trash.py::TestStoredTrashRetention::test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear` (SQLite and the Postgres leg); the no-index and other-options refusals in `tests/storage/database/test_refresh.py` and `test_indexing.py`; the privilege and missing-schema refusals in `tests/storage/database/test_schemas.py` and `test_engine.py` (Postgres leg) and `tests/kernel_store/test_store.py`; the not-UTF-8 refusals in `tests/storage/database/test_integrity.py`, `test_write_checks.py`, `test_reads.py` and `test_version_reads.py`. 164 lines in 40 test files name the base kind today; the build changes only those that assert one of the eighteen.
6. `tests/storage/database/test_ranged_reads.py`: the existing tests of a ranged read over a text that is not UTF-8 stay green with no change to what they assert about `range_verified`, which shows decision 5 keeps the rows it marks.

## Scope

In: `src/vfs/result_errors.py` (the member, its row, two docstrings); the eleven modules of the table in decision 3; `src/vfs/storage/slicing.py`; `tests/lint/`; the test files named above; the pages and docstrings named below.

Out, and where each belongs:

- Retry advice on a line that does not fail its call: a spec of its own, if the choice below is taken up.
- A written meaning for `retryable` on `timeout`, `cancelled`, `busy` and `vfs.unavailable.backend`, where the field is `False` and the class `transient`: the same spec.
- Kinds beneath `vfs.unavailable.requirement` (an index that needs a rebuild, a mount that needs an operator, a body that is not text): additive later, each when a caller needs to tell them apart in code.

## What the docs must say

- `src/vfs/result_errors.py`: the vocabulary comment and contract row of the new kind; the sentence on `retryable` in `ResultError`; the docstring of `ErrorKind` names the new kind where it lists the family.
- Module docstrings that say "`vfs.unavailable`, never retryable" name the new kind: `storage/backends/database/engine.py` (first touch's privilege refusal), `schemas.py:19`, `integrity.py:24`, `acceptance.py:14`.
- `documentation/maintainers/kernel-store.md:44`: a refusal for want of a privilege is `vfs.unavailable.requirement`.
- `documentation/reference/shell.md:48`: the row for `unavailable` and every kind beneath it already covers the new kind; its list of causes gains "a state someone must first put right".
- `documentation/reference/python-api/results.md` draws `ErrorKind` from the docstring and needs no edit. `scripts/docs.sh check` is run, since docstrings change.

## Not checked

- No test was written or run for this spec; the two printed lines of fact 4 are the only execution.
- The syntax-tree pass behind facts 3 and 6 counts direct calls of `classified` whose first argument is written `ErrorKind.<name>`; a producer that reaches `classified` through a variable was found by `grep` alone, and one was (`point_reads.py:249`).
- Each of the 164 test lines that names the base kind was not read; which of them assert a moved producer is the build's to find by running them.
- `google/rpc/code.proto` was read as one public file from the default branch of `googleapis/googleapis` on 2026-12-10. No clone was made and nothing was copied.
- What makes a source answer a read with a row that holds no body (`src/vfs/pairs.py:566`) was not established.
- The Postgres leg was not run for this spec.

## Choices to confirm

1. **One kind, or one for each of the three conditions.** Options: one kind, `vfs.unavailable.requirement`; or three, for a mount that needs an operator, an index that needs a rebuild and a body that is not text, each with a hint that names its remedy. Side taken: one. A kind beneath it can be added later and a reader without it falls back to this one, so one kind is the side that is additive; three kinds chosen now would each need a phrase and a hint decided without a caller that tells them apart.
2. **The seven advisories.** Options: leave them; or stop printing a hint and a retry word on a line that does not fail its call unless it is marked `retryable`. Side taken: leave them. The second option changes the printed form of every warning of every kind and reads the wired field in the renderer, which decision 1 declines for errors.
3. **`src/vfs/pairs.py:566`, "source returned no body during copy".** Options: leave it on the base kind in the lint's allowlist; build it as `vfs.internal`, on the reading that a backend broke the read contract; or move it with the eighteen. Side taken: leave it, since its cause is not established and a kind chosen on a guess is the less reversible side.
4. **The words.** The phrase "Requirement not met" and the hint of decision 2 are the build's unless ruled otherwise; a change to either is one line of the table and the test of item 2.

## One line

A condition that stays until someone fixes it gets a kind of its own beneath `vfs.unavailable`, whose printed line says "retry: never", and eighteen producers move to it.
