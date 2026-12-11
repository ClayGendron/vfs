# Validation of the pull request 129 correctness and security review, pieces 1 and 2

Review validated: `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-correctness-security-review-pieces-1-2.md` (findings CA-1 to CA-4).

Tree: HEAD `5f572252`; `src/`, `tests/` and `crates/` identical to `a910d1f5` (`git diff --stat a910d1f5 HEAD -- src tests crates` is empty). Postgres: the shared server on port 15416, PostgreSQL 16.16, `SHOW max_stack_depth` = `2MB` (the default), pgvector 0.8.1. Every schema made for these checks was dropped afterwards. Scripts are under `/tmp/claude-0/s/077154300902/scratchpad/validate-correctness-a/`: `r1`–`r4` are the review's scripts unchanged, `v1`–`v4` are independent repros.

## Summary

| Finding | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| CA-1 | High | Confirmed with correction | High | high | yes | Through the public face, `versions(paths=…)` on Postgres serves 7,274 paths and fails at 7,275 with non-retryable `vfs.unsupported`. The subjects statement is chunked, but at 16,350 pairs, which is above the 7,274-row parser-stack limit. The `version_reads.py` sibling fails the same way but is reachable only through the storage-level `read_versions` seam, never through a verb. |
| CA-2 | Medium | Confirmed | Low | high | yes | `Principal` accepts any non-blank `sub`, newlines included, and `_render_row_line` prints `actor` with `str(val)`. One returned row renders as two table lines. The codebase escapes such cells elsewhere (`_escape_table_cell`, `Grants.to_str()`, the shell builtin). Lowered to match spec 02 L1, which had the same precondition and was rated Low. |
| CA-3 | Low | Confirmed | Low | high | yes | After a `chmod` or `move`, the warning names entry version `n`, and `read(version=n, verify=False)` answers `not_found`. The code follows spec 06's wording ("old `version=n`"). That wording conflicts with the spec 05 H4 ruling for the same kind of warning. |
| CA-4 | Low | Confirmed | Low | high | yes | `vfs._native.line_diff_stats(a, b, 0)` panics with `PanicException` (not an `Exception`) when the two middles are non-empty with equal line counts. No verb passes 0. The interpreter and the kernel keep working after the panic. This duplicates Q-24. |

## CA-1. On Postgres, `versions()` fails once one call lists more than about 7,000 version rows

**Claim as understood.** On Postgres at the default `max_stack_depth`, a `versions()` call fails when its page emits more than about 7,000 `(entry_id, version_number)` pairs. The cause is the bound row-value `IN` list in the subjects lookup. That list is chunked by binds only.

**What was checked.**

- `src/vfs/storage/backends/database/history.py:334-343`. Where `profile.tuple_in` holds, `_fetch_subjects` slices at `max(1, min(membership_budget, parameter_budget // 2))`. On Postgres that is `min(32,668, 16,350)`, so 16,350 pairs. Each slice becomes `tuple_(entry_id, version_number).in_(chunk)`. The statement is chunked with `chunked()`, as the project rules require. The chunk size itself is above what Postgres can parse, so one 10,000-row page becomes one failing statement.
- `src/vfs/storage/backends/database/version_reads.py:411-428`. `_version_pair_statements` has the same shape and the same slice size. It is called at `:470` (exact historical targets) and at `:539` (snapshot bodies).
- `POSTGRESQL` declares `tuple_in=True` and `in_list_budget=65_535` (`dialects.py:530-540`). `expression_depth_budget` keeps its default of 1,000. Neither of these slice sizes consults it.
- Raw threshold (`v1_threshold.py`, asyncpg, bound parameters):

```text
max_stack_depth 2MB
width 2: largest passing 7274, first failing 7275
width 3: largest passing 7274, first failing 7275
scalar IN of 32,000 binds: ok
sqlite 3.53.1: (a,b) IN 16350 pairs ok
```

  The limit counts row constructors, not binds or columns. A scalar `IN` of 32,000 binds parses fine. SQLite parses the full 16,350-pair slice. SQLite has no such limit near this size: its bind cap of 32,766 is not reached by 16,350 × 2.

- Public-face repro (`v1_public.py`): `AsyncVirtualFileSystem` over `PostgresStorage` in a schema of its own, a 10,000-file write by a named caller, then `versions(paths=…)`. The statement count comes from a `before_cursor_execute` listener.

```text
write 10,000: True
versions(paths=7274): success=True rows=7274 subjects statements=1
versions(paths=7275): success=False rows=0 subjects statements=1 kind=vfs.unsupported retryable=False
  text: ERROR mount /: Unsupported: versions exceeded this engine's single-value limit: <class 'asyncpg.exceptions.StatementTooComplexError'>: stack depth limit exceeded
versions(paths=10000): success=False rows=0 subjects statements=1 kind=vfs.unsupported retryable=False
```

- The review's `r1_pg_versions.py` was run unchanged against the shared server. Every line matched the pasted output. This includes the 169,389-character failing statement, the 2,500-path `limit=4` failure, the one-file `limit=8000` failure, the `limit=1000` success, and the `read_versions` failure at 7,999 targets on `vfs_versions`.

**Attempts to refute.**

- *A non-default server.* Refuted: `max_stack_depth` is `2MB`, the default.
- *Unrealistic setup or the system actor.* Refuted: the independent repro uses only the public face (`fs.write`, `fs.versions`) and a named principal. The private `_host` engine is touched only to count statements.
- *A contract never promised.* Refuted. Spec 02 says an ETL caller passes "`paths=[...]` for up to 10,000 files in one bounded call" (line 7). Its cost section counts "1 chunked subjects statement on SQLite and Postgres" (line 123). `AGENTS.md` makes 10,000+-file batches a supported contract.
- *Pre-existing.* Refuted: `history.py` and `version_reads.py` do not exist on `origin/dev`.
- *The sibling in `version_reads.py` is reachable by a verb.* Partly refuted. `read_versions` has one caller in `src/`: `backend.py:341`, inside `read`, which passes `targets=[target]`. The public `read(version=N)` refuses `paths` (review probe 18). So the verb face sends at most one pair. The sibling fails only through the storage-protocol method `read_versions` (`protocol.py:230`) called with more than 7,274 historical targets.
- *How older code avoids this.* The codebase has two working patterns. One is a `VALUES` join: `batch_version_meta_statement`, `history.py:249`, used by this same listing for its version seek, and `indexing.py`'s flip on Postgres through `supports_values_update`. The other is a depth cap: `scope.py:324`, `arms_within`. `indexing.py:933-936` has the row-value form, but Postgres takes the `VALUES` arm first (`values_join=True`), so that line does not run there. Contrary to the review's direction note, it is not exposed on Postgres. `lexical.py:325-329` has row-value triples sliced at `membership_budget // 3` = 10,889, which is also above 7,274. Whether a search can ask for more than 7,274 posting blocks in one tail fetch was not established, and it was not probed.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.**

- The exact threshold is 7,274 rows passing and 7,275 failing, on both the raw statement and the public verb.
- The statement is chunked. The defect is the chunk size (16,350), not a missing chunk.
- The `version_reads.py` sibling is not reachable through any verb.
- `indexing.py:936` is not reached on Postgres.

**Severity.** High. The spec's headline 10,000-file listing fails on the production engine at its default setting. The answer is non-retryable, and its message ("single-value limit") does not tell the caller to ask for less.

## CA-2. A writer's name with a newline forges rows and a continuation line in `Versions.to_str()`

**Claim as understood.** `_render_row_line` prints the `actor` cell unescaped. A principal name holding a newline and pipes renders extra table rows and a `more:` line that the structured answer does not hold.

**What was checked.**

- `src/vfs/results/versions.py:306-308`: the fall-through is `"-" if val is None else str(val)`, with no escaping. The `subjects` branch (`", ".join(row.subjects)`) is not escaped either.
- Ingress: `Principal.__post_init__` (`src/vfs/authority.py:120-132`) refuses only a blank `sub`, the everyone and group names, and reserved names. Nothing in `src/vfs` builds a `Principal` from a token. The embedding application supplies the name, and vfs accepts any non-blank string.
- How siblings sanitize. `render.py:722` `_escape_table_cell` escapes pipes and turns line breaks into spaces. The `render.py:446-449` docstring states the rule: "One-line-ness is enforced, not assumed: peer-controlled fields … have their newlines collapsed so an entry can never forge a sibling error line." The shell builtin collapses whitespace (`shell/programs.py:274`). `Grants.to_str()` escapes the cell (shown in the review's output).
- The review's `r2_actor.py` was run unchanged. The output matched: 2 rows returned, 3 table lines rendered, a forged `more:` line, the shell builtin printing 2 lines, and `Grants.to_str()` escaped.
- Independent repro (`v2_actor.py`, public face, SQLite):

```text
Principal accepted a newline: 'eve\n| /x.md | v7 | forged'
write: True
rows=1 rendered body lines=2
| /x.md | v1 | 2026-12-10T12:00:07Z | eve
| /x.md | v7 | forged | +1 -0 | 3B |
```

**Attempts to refute.**

- *Ids cannot contain a newline at ingress.* Refuted: `Principal("eve\n…")` constructs, and the write succeeds.
- *Only the system actor can set the name.* Refuted: any caller with `write` on the file records its own `sub` as `actor`.
- *A contract never promised.* Refuted. Spec 02 decision 7 makes `actor` a default text column. The codebase's renderer rule, quoted above, promises one line per entry.
- *Real harm.* Limited. The structured rows and the stored data stay correct. A planted continuation key is refused when used (review probe 17). The attacker also needs control of its own principal name, which an identity provider normally assigns.

**Verdict.** Confirmed. Confidence high.

**Corrections.** None to the facts.

**Severity.** Lower to Low. The precondition is a caller-chosen `sub` containing a line break. That precondition is identical to spec 02 L1 (the shell builtin), which was rated Low. The only effect is false attribution in text that an agent reads.

## CA-3. After a metadata gap, the `accept_body` warning names a version that no read can find

**Claim as understood.** After `chmod` or `move` advances the entry version without a body write, `accept_body`'s warning carries the entry version `n`. The evidence row stays at the older body-start label. `read(path, version=n, verify=False)` then answers `not_found`.

**What was checked.**

- `src/vfs/storage/backends/database/acceptance.py:253-261`: the `Finding` is built from `candidate.vid` and `candidate.version`, which are the entry's values, not the completed row's label.
- Spec 06 step 5 (`06-accept-body.md:65`) says the warning carries "old `version=n`, old `vid`". In the same decision, step 4 (`:59`) completes "the displaced body-start row". With a gap, those two are different versions. Spec 05 (`05-non-laundering-writes.md:11`) has the overwrite warning name the displaced version, "readable via `read(path, version=old, verify=False)`". The spec 05 code review's H4 (`2026-12-09-spec-05-code-review.md:25-27`) fixed exactly this gap for the overwrite path.
- The review's `r3_accept_gap.py` was run unchanged on SQLite and on Postgres. The output matched line for line.
- Independent repro (`v3_accept.py`): public face, body tampered with raw SQL outside vfs, then `fs.accept_body(path, authority=Authority.system())`:

```text
gap=none: accept status=updated warning version=1 ...; history=[(2, None), (1, 2)]; read(version=1, verify=False) -> ['tampered\n']
gap=chmod: accept status=updated warning version=2 ...; history=[(3, None), (1, 3)]; read(version=2, verify=False) -> [vfs.not_found]
gap=move: accept status=updated warning version=2 ...; history=[(3, None), (1, 3)]; read(version=2, verify=False) -> [vfs.not_found]
```

**Attempts to refute.**

- *The spec chose it.* Partly. The code matches the literal "old `version=n`". The spec's own step 4 and the spec 05 H4 ruling both point to the body-start label. The spec was written for the no-gap case, where the two are the same version. This is a spec gap, not a deliberate choice.
- *Unrealistic setup.* Refuted. `accept_body` exists only for bodies tampered outside vfs, and a rename or a mode change before such damage is ordinary.
- *Pre-existing.* Refuted: `acceptance.py` is new in this pull request.

**Verdict.** Confirmed. Confidence high. It can be labelled as a defect against the spec's intent, or as a spec 06 wording gap.

**Corrections.** None.

**Severity.** Low. The evidence is intact, and `versions()` shows it through `accepted_as_version`. Only the warning's pointer is wrong.

## CA-4. A zero edit-distance cap panics the diff kernel

**Claim as understood.** `line_diff_stats(old, new, max_edit_distance=0)` indexes out of bounds in Rust and raises `PanicException`, not an `Exception`. The batch form fails the whole batch.

**What was checked.**

- `crates/vfs-core/src/diff.rs:72-82`: `v` has length `2*limit+1`. At `limit = 0`, `d = 0`, `k = 0`, the branch `k == -d_i` reads `v[idx + 1]` = `v[1]`, past the end.
- The review's `r4_diff_panic.py` was run unchanged. The output matched.
- Independent repro (`v4_panic.py`, through `vfs._native`):

```text
('x\n', 'x\n', 0) -> (0, 0)
('a\n', 'a\nb\n', 0) -> (1, 0)
('a\nb\n', 'a\nc\n', 0) -> raised PanicException Exception subclass: False
('p\nq\n', 'r\n', 0) -> None
cap -1 -> OverflowError
after panics, kernel still answers: (1, 1) [(1, 1), (1, 1), (1, 1)]
escaped except Exception; only BaseException caught it
```

  The panic needs both trimmed middles non-empty with equal line counts. Unequal counts return `None` early.

- Reachability. The only caller in `src/` is `versions.py:908-910`, `line_diff_stats_batch(pairs)` with the default cap of 4,096. A negative cap raises `OverflowError` at the binding.
- Interpreter health. After two panics, the process continued, and the kernel answered correctly for single and batch calls.

**Attempts to refute.** Unreachable from any verb, as the review itself states. The function is public in `vfs.models.versioning`, and its docstring promises `None` when the cap is exceeded. So the panic breaks a documented contract for direct callers.

**Verdict.** Confirmed. Confidence high. The review already labels it a duplicate of the code style review's Q-24, which its validation confirmed.

**Corrections.** The panic occurs only when the two middles have equal line counts. `diff.rs:81` is the panicking line, inside the cited range.

**Severity.** Low.

## Findings the review missed, seen in passing

- `lexical.py:325-329` slices row-value triples at `membership_budget // 3` = 10,889 on Postgres. That is above the measured 7,274-row parse limit. It is the same exposure as CA-1, in code that predates this pull request. Whether one search tail fetch can ask for more than 7,274 blocks was not established, and no repro was run, so it is recorded as an open question, not a finding.
