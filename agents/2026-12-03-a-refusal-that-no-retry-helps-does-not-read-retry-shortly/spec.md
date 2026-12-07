# A refusal that no retry helps does not read "Retry shortly"

A draft, written on 2026-12-03 from what [the first-touch schema spec](../2026-11-25-first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal/spec.md) left as it is, after finding M1 of [its review](../2026-11-25-first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal/reviews/2026-12-03-spec-review.md). The facts were read or run on `dev` at `bd9bc4d1`. The probe `probes/p07_the_lines_a_retryable_led_renderer_would_change.py` is a copy of the one that spec cites, run again here. It is not reviewed, and nothing is built. It serves no roadmap story; the roadmap's story F1 governs the text renderer.

## The outcome wanted

An agent that reads a refusal as text is never told to retry when no retry can help. The line it reads agrees with the error's structured fields, so an agent reading text and a program reading `retryable` act alike. A refusal whose fix is a grant, a rebuild, an install or a reopen says so, and does not end in "Retry shortly".

## Builds on

- The result envelope as landed: `ResultError` carries `retryable: bool = False` (`src/vfs/results/envelope.py:123`), set by its producer through `classified(..., retryable=...)` (`envelope.py:241-287`), and a derived `retry_class` read off the kind (`envelope.py:154-158`).
- The kind contract table, `KIND_CONTRACTS` (`src/vfs/results/kinds.py:163-308`), which gives each kind one phrase, one retry class and one hint; its module docstring says "the renderer appends the hint and retry directive" (`kinds.py:8-10`).
- [The verb renderer is bounded](../2026-11-25-the-verb-renderer-is-bounded-never-silent-and-marks-kind-and-rank/spec.md), unit 167-3, a draft, not reviewed, not built, which edits `render.py` around the same function.
- [A commit whose connection drops answers in doubt](../2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), unit 177-2, a draft, not reviewed, not built, which adds a kind whose answers are not retryable and whose class is `refresh`.
- [The first-touch schema spec](../2026-11-25-first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal/spec.md), a draft, amended after review, not built, which adds four refusals of this shape.

## The problem

- **The text renderer prints a kind's own hint and class whatever the error's `retryable` says.** `_error_line` reads the family's contract and appends `— {hint} (retry: {class})` with no read of `retryable` (READ, `src/vfs/results/render.py:93-125`, the append at `:118-121`). So an `unavailable` refusal that no retry helps reads "— Retry shortly; the resource is temporarily unavailable. (retry: transient)" (EXECUTED, `p07`).
- **Most producers of a `transient` kind build it with `retryable` false.** `classified` defaults the flag to false (READ, `envelope.py:248`), and the base router's `_error` takes no flag at all (READ, `src/vfs/base.py:3168-3178`). `p07` builds each landed producer as its site builds it and renders 23 lines from 24 producer lines, each with `retryable` false and each ending in its kind's `transient` hint today (EXECUTED, `p07`, which prints every line before and after):
  - `unavailable`, ending "— Retry shortly; the resource is temporarily unavailable. (retry: transient)": the missing vector function on Postgres and on SQLite (`src/vfs/storage/backends/database/engine.py:499`); the inconsistently provisioned database (`engine.py:530-537`); the two planner-statistics warnings, each about a write already committed (`engine.py:332`, `:784`); the three refusals that end "run rebuild" (`src/vfs/storage/backends/database/indexing.py:493`, `:497`, `:502`); the stale embedding model and the stopped embedding pass with entries given (`src/vfs/storage/backends/database/maintenance.py:750`, `:839-845`); the `info` record of a search with no embedding provider (`src/vfs/storage/backends/database/backend.py:652-658`); a signal not applied (`src/vfs/storage/backends/database/signals.py:231-236`); the swept trash whose kernel records were not removed (`src/vfs/base.py:1236`); the committed change whose kernel record was not written (`src/vfs/kernel_store/store.py:257`); and the store's privilege refusal (`store.py:794-802`).
  - `unavailable.backend`, ending "— Check the mount's backend connection, then retry. (retry: transient)": the closed file system (`src/vfs/sync.py:726`, `:735`; `base.py:3203`; `store.py:551`, `:615`) and a transport that failed (`src/vfs/mounts.py:369`; `base.py:3111`).
  - `busy`, ending "— Remove the mount first, then retry. (retry: transient)": a mount point that a verb may not change (`base.py:2945`).
  - `cancelled`, ending "— Retry if the cancellation was not requested by this caller. (retry: transient)", and `timeout`, ending "— Retry with a longer deadline or a narrower scope. (retry: transient)": a shell line ended (`src/vfs/shell/host.py:293`, `:295`).
- **For some the hint is right and for most it misleads.** For `busy`, `cancelled` and `timeout` the hint names the change that makes a second call succeed, which is right beside `retryable` false: the same call fails, a changed one may not (READ, `kinds.py:242-247`, `:290-301`). For the closed file system the hint sends the caller to a backend connection that is not the cause. For every `unavailable` line above the fix is a rebuild, an install, a grant, a repair or nothing at all, since four of them report a change already committed, and "Retry shortly" is wrong for each. For a failed transport the flag, not the hint, may be what is wrong: a transport failure can clear, and the producer marks it not retryable.
- **The first-touch schema spec adds four more.** Its decisions 8 to 11 refuse a missing database privilege, a missing table privilege, a missing schema privilege and a missing schema, each `vfs.unavailable` with `retryable` false, and its "Left as it is" records that each renders "(retry: transient)" (READ, that spec).
- **A landed contract keeps `retryable` apart from the class.** Archived spec 057, rule 7: "Retryability is a normative contract table, derived — not a wire field", the class read off the kind (READ, `context/specifications/archive/057-result-envelope/spec.md:33`). `tests/results/test_results.py:471-479`, `TestRetryableFlag::test_defaults_false_and_is_orthogonal_to_retry_class`, pins that the flag "comes from the producing backend's classifier, never from the kind's contract-table retry class" and that two errors differing only in the flag share a class. `tests/results/test_render.py:82-91`, `test_errors_append_after_body_on_partial_success`, pins a non-retryable `unavailable` line ending "(retry: transient)".
- **Two drafts decide the rendered line otherwise.** Unit 167-3 keeps the hint and the class at the end of every error line "as on `dev`" and says a rule for the `info` records "owes a spec of its own" (READ, its spec, lines 127 and 191). Unit 177-2 has its in-doubt kind render `(retry: refresh)` with `retryable` false and pins it in its test 18 (READ, its spec, lines 59 and 133).
- **The structured faces do not state the class.** The wire payload of a non-retryable `unavailable` is `{"kind": "vfs.unavailable", "message": ..., "severity": "error", "retryable": false}`, with no hint and no class (EXECUTED, `Result.to_payload()` on this tree; `envelope.py:771-794` builds it through `model_dump_json`, and `retry_class` is a property, not a field). In Python, `ResultError.retry_class` answers `transient` for the same error (EXECUTED; `envelope.py:154-158`). So the text line and the Python property say `transient` where the field and the wire say not retryable.
- **A narrow change is not contained.** Ending the line with a fixed never-hint and `(retry: never)` wherever the class is `transient` and `retryable` is false changes all 23 lines above, leaves `retryable` true lines and the non-retryable `refresh` conflict unchanged, replaces the right hints of `busy`, `cancelled` and `timeout`, and reverses rule 7 and the two pinned tests (EXECUTED, `p07`).

At the reference deployment agents issue about 150,000 verb calls a day and act on what a line tells them. A refusal no retry clears, read as "Retry shortly", is retried until the agent's budget ends, and each retry is a full call on the database.

## Decisions to make

1. **What leads the line: the error's `retryable`, the kind's class, or both.** The line can follow the flag, which every producer sets and the wire carries; it can follow the class, which needs every producer whose answer no retry helps to use a kind whose class is `never`; or it can print both, the class as the kind's contract and the flag as this answer's truth. Following the flag reverses archived spec 057's rule 7 and its two pinned tests, and the decision names the reversal.
2. **What the line reads when no retry helps.** One fixed never-hint for every kind; the kind's hint kept and the class replaced by `(retry: never)`; or no hint, with the detail, which already names the fix at most of the sites above, left to speak alone. `busy`, `cancelled` and `timeout` show that a kind's hint can be right beside `retryable` false.
3. **Whether the misleading kinds are split or re-classed instead.** The refusals that need a rebuild, an install, a grant or a repair could take child kinds of `unavailable` with a class of `never` and hints of their own, as `vfs.unavailable.schema` already has one (`kinds.py:284-289`), and the closed file system a kind other than `unavailable.backend`. The renderer then stays as it is, rule 7 holds, and the producers change. The first-touch schema spec's decision 17 adds no kind and the roadmap's story D3 names `vfs.unavailable` for its refusals, so a split reaches that story.
4. **What the structured faces say.** Whether `ResultError.retry_class` keeps answering from the kind alone, and whether the wire gains a class or a hint, so that the text face is the only one in question or the change runs through all three.
5. **The `info` and `warning` records.** Several lines above are not refusals: a search answered by its lexical leg alone, a committed change whose advisory failed. Whether a line of severity `info` or `warning` carries a retry directive at all is the question unit 167-3 left to a spec of its own, and it may be decided here or there.
6. **Order against units 167-3 and 177-2.** Both edit or pin the rendered line. This decides before or after them, and what each then rebases.

## Tests

Not decided. Each line `p07` prints becomes a pinned rendered line through the public verb or the producer that mints it, before and after, and the first-touch schema spec's four refusals join them once it is built. A table-wide test counts, over every kind in `KIND_CONTRACTS` and both values of `retryable`, the lines that end in a retry directive contradicting the flag, and pins that count at zero. `TestRetryableFlag` and `test_render.py:82-91` are kept or rewritten as decision 1 rules.

## Scope

In: `src/vfs/results/render.py`, and, by decisions 1, 3 and 4, `src/vfs/results/kinds.py`, `src/vfs/results/envelope.py` and the producers named in The problem. Out: which producers set `retryable` true, except the failed transport, whose flag this work examines and does not change unless decision 3 does; the bound on the text, unit 167-3; the in-doubt kind, unit 177-2.

## Not checked

- Each producer was built as its site builds it, with runtime parts of a detail written as `<...>`, not reached through a verb.
- The MCP and CLI faces: whether either prints the text line or reads `retry_class`.
- Whether a producer outside `src/vfs` mints `vfs.*` errors through `classified`.
- How agents in practice read the directive; no log was measured.

## One line

The text line of an error says whether a retry can help as its own `retryable` field does, so an agent is never told "Retry shortly" by a refusal whose fix is a grant, a rebuild or a reopen.
