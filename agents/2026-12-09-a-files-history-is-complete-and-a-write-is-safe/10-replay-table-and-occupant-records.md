# Keyless replay table, unified occupant records, move destination probe, and edit `new_present`

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe`; amended after [Spec 10 design review](reviews/2026-12-09-spec-10-design-review.md). This is the first small spec of piece 4 in [this work directory](overview.md), adapting [the 2026-11-25 replay-table draft](../2026-11-25-every-mutating-verb-sent-twice-answers-as-a-pinned-replay-table-says/spec.md) (`177-1`) to today's tree (`vid`, `destroy`, `chmod`, `accept_body`, `replace=True`, `KEYED_OPS`, cross-mount `copy`).

## The outcome wanted

1. **Data-driven replay table (`src/vfs/ops.py`):** Every one of the 17 verbs in `WRITE_GATED_OPS` has a `Replay` row in `REPLAY` naming its keyless replay forms, answers, and exact `data` keys; `IDEMPOTENT_OPS` derives from `REPLAY` (`row.shape == "idempotent"`), and `WRITE_GATED_OPS - IDEMPOTENT_OPS <= KEYED_OPS` is pinned.
2. **Unified `occupant_exists` + `read`-rung judgment:** Every live-occupant `exists` refusal (create-only `write`, create rival probes, `mkdir`, `copy`/`move` onto an occupant, `restore` over a live row, and replacing-transfer `ABSENT` misses) builds one flat occupant record `{"kind", "version", "vid", ("content_hash")}` with no `entry_id`, gated once in memory at `judging(session, "read")` so a caller that may not read the occupant hears bare `exists` with no occupant keys.
3. **Replayed `move` destination probe:** When a `move` has absent sources (whether caught by `gate_transfer` or `transfer_rows`), one chunked `rows_by_path` probe of their destinations runs (zero extra statements on a landed move, including chained moves) and attaches `vfs.target=dest` plus `data["dest"] = occupant_record(row, mint)` when the miss is at the source itself, `dest != ROOT`, `dest` was not itself refused, and the caller holds `read` on the live destination row — with identical behavior for absent and hidden sources (zero existence oracle).
4. **Missed `edit` `new_present`:** When an edit fails because `old` was not found, `new` is non-empty, and normalized `new` is present in the text that edit saw, `edited_entry` / `applied_text` refuses `invalid` with `data={"new_present": True}`.
5. **Conformance & leak pins:** Keyless replay conformance runs every `(op, form)` in `REPLAY` twice across all 4 conformance classes (`TestMemoryConformance`, `TestSqliteConformance`, `TestPostgresConformance`, `TestPostgresPsycopgConformance` via `tests/support/replay_contract.py`), checking answer shape, `data` key sets, and namespace/rights state invariants, alongside leak tests across all rungs and label-below-posture states.

## Decisions

1. **Replay vocabulary in `src/vfs/ops.py`:**
   - Add `ReplayShape = Literal["idempotent", "recognisable", "applies_twice"]`, `ReplayAnswer(NamedTuple)` (`form`, `status`, `kind: str | None`, `severity`, `data: frozenset[str]`, `applies_twice: bool`), `Replay(NamedTuple)` (`answers: tuple[ReplayAnswer, ...]`, `@property def shape`), `REPLAY: Final[dict[Op, Replay]]`, and `IDEMPOTENT_OPS: Final[frozenset[Op]]`.
   - Shape rule: `applies_twice` if any answer has `applies_twice=True`; else `idempotent` if the default answer (`answers[0]`) has `severity != "error"`; else `recognisable`.
   - Cover all 17 `WRITE_GATED_OPS`:
     - `write` (`applies_twice`): `plain` (`unchanged`), `if_vid` (`unchanged`), `if_absent` (`vfs.exists`, error, `{"kind", "version", "vid", "content_hash"}`), `append` (`updated`, `applies_twice=True`).
     - `edit` (`applies_twice`): `old_gone` (`vfs.invalid`, error, `{"new_present"}`), `new_holds_old` (`updated`, `applies_twice=True`), `if_vid` (`vfs.conflict`, error, `{"version", "vid"}`).
     - `mkdir` (`recognisable`): `plain` (`vfs.exists`, error, `{"kind", "version", "vid"}`), `exist_ok` (`unchanged`).
     - `delete` (`recognisable`): `plain` (`vfs.not_found`, error, `{"vfs.trashed", "vfs.deleted_at"}`), `if_vid` (`vfs.not_found`, error, `{"vfs.trashed", "vfs.deleted_at"}`).
     - `restore` (`recognisable`): `plain` (`vfs.exists`, error, `{"kind", "version", "vid", "content_hash"}`).
     - `destroy` (`idempotent`): `trash_view` (success, no row), `path` (`vfs.not_found`, error — when one tombstone stands at that path; with multiple tombstones at one path, a second send destroys the next-oldest tombstone).
     - `accept_body` (`idempotent`): `plain` (`unchanged`).
     - `chmod` (`idempotent`): `plain` (`unchanged`).
     - `copy` (`recognisable`): `plain` (`vfs.exists`, error, `{"vfs.target", "kind", "version", "vid", "content_hash"}`), `replace` (`unchanged`).
     - `move` (`recognisable`): `plain` (`vfs.not_found`, error, `{"vfs.target", "dest"}`), `replace` (`vfs.not_found`, error, `{"vfs.target", "dest"}`).
     - `mkedge` (`idempotent`): `plain` (`updated`).
     - `rmedge` (`idempotent`): `plain` (success, no row, `vfs.not_found`, warning, `{"edge_type", "vfs.target"}`).
     - `grant` (`idempotent`): `plain` (success, no row).
     - `revoke` (`idempotent`): `plain` (success, no row, `vfs.not_found`, warning, `{"principal_id"}`).
     - `set_posture` (`idempotent`): `plain` (success, no row).
     - `add_member` (`idempotent`): `plain` (success, no row).
     - `remove_member` (`idempotent`): `plain` (success, no row, `vfs.not_found`, warning, `{"group_id", "principal_id"}`).
   - Document in `REPLAY`'s docstring that secondary `if_vid` flag combinations (`copy(replace=True, if_vids=...)` and `write(append=True, if_vids=...)`) answer `vfs.conflict`, and note `destroy(path)` behavior when multiple tombstones stand at one path.
   - `IDEMPOTENT_OPS` is `{"destroy", "accept_body", "chmod", "mkedge", "rmedge", "grant", "revoke", "set_posture", "add_member", "remove_member"}` (10 ops); the remaining 7 (`write`, `edit`, `mkdir`, `delete`, `restore`, `copy`, `move`) are all in `KEYED_OPS`.
   - Keep `REPLAY` private to `vfs.ops` (not re-exported in `vfs.__all__`).

2. **Unified `occupant_record` & `occupant_exists` with `read`-rung check (`staging.py`):**
   - `occupant_record(row: Mapping[str, Any], mint: VidMint) -> dict[str, object]` returns `{"kind": row["kind"], "version": row["version"], "vid": vid_at(mint, row["entry_id"], row["version"])}` plus `"content_hash": row["content_hash"]` when `row["content_hash"] is not None`. Never includes `entry_id`.
   - `occupant_exists(path: Path, row: Mapping[str, Any], mint: VidMint, rights: Rights | None, *, target: Path | None = None) -> ResultError`: if `rights is None or rights.admits(row["path"], row["owner_id"], row["everyone_level"])`, returns `classified(ErrorKind.exists, path, target=target, data=occupant_record(row, mint))`; otherwise returns `already_exists(path, target=target)` (bare, keeping caller's `vfs.target` when given).
   - Add `RIVAL_COLUMNS: Final = ("entry_id", "kind", "path", "version", "content_hash", "owner_id", "everyone_level")` in `staging.py` and widen `_occupant_query` in `writes.py` to select those columns, passing `occupant._mapping` to `occupant_exists` in `_classify_arbitration_loss` and `_resolve_rows`.
   - Keep `writes.py` at or below its exact `MODULE_LINE_BASELINE` of 1,290 lines (e.g., via a concise `WritePlan` helper in `staging.py` and removing unused `already_exists` from `writes.py`).
   - Wire all 6 occupant sites through `occupant_exists(..., judging(session, "read"))`:
     1. `WritePlan.occupied(path)` (receiving `judging(session, "read")`).
     2. Both rival probes in `writes.py` (`_classify_arbitration_loss` and `_resolve_rows`).
     3. `mkdir_row` in `writes.py` (via `plan.occupied(path)`).
     4. `topology.py` live-occupant `exists` refusals: read destination with `_OCCUPANT_COLUMNS if replace else OCCUPANT_COLUMNS` (preserving `"source"`, `"mime_type"`, `"lines"` for `_execute_replace_copy`), where `OCCUPANT_COLUMNS` adds `"content_hash"`, `"owner_id"`, `"everyone_level"` to `SNAPSHOT_COLUMNS`. On the `not replace` / directory branch, check `if occupant["entry_id"] in own:` → `already_exists(dest, target=src)` (bare) BEFORE calling `occupant_exists(..., target=src)` (keeping `ErrorKind.invalid` for `replace=True` file-over-own-file). Pass `target=src` on lines 225/229 and `target=None` on line 240 (`dest_req == ABSENT`, matching `vid_contract.py:576-590`).
     5. `trash.py` `_RestoreLadder.verdict`: pass `judging(session, "read")` to `_RestoreLadder` and call `occupant_exists(target, live, self._mint, self._read_rights)` for committed live occupants (fixing the pre-existing `list`-only leak) while keeping self-revived batch duplicates bare (`already_exists(target)`). `trash.py:410-412` (`live_beneath`) stays bare and out of scope.

3. **Replayed `move` destination probe (`topology.py`):**
   - Works for **all** callers (system and named/anonymous), including when `gate_transfer` returns `not_found(src)` before `fetch_snapshot`:
     - Extract a shared helper `_enrich_move_misses(session, tables, profile, membership_budget, operations, errors, mint)` called in `transfer_rows` when `op == "move"` on both the `gate(session)` refusal path and the post-snapshot pair-loop miss path.
     - Collect candidate destinations only for errors where `error.kind == ErrorKind.not_found`, `error.path == pair.src` (miss at the source itself, not an ancestor), `pair.dest != ROOT`, `pair.dest` was not itself refused in `errors`, and (on the post-snapshot path) `pair.src` was not created by an earlier pair in the same batch (`prior_dests`).
     - Because enrichment inspects `miss.kind == ErrorKind.not_found and miss.path == src` uniformly (without branching on whether `src` is absent vs hidden), absent and hidden sources behave identically with zero existence oracle.
     - When candidate destinations are non-empty, issue ONE chunked `rows_by_path(session, entry, paths, snapshot_columns(entry, OCCUPANT_COLUMNS), profile, membership_budget, side="live")` call (zero extra statements on any landed move, including chained moves).
     - For each matching error where `(dest_row := probed_dests.get(str(dest))) is not None` and `(read_rights is None or read_rights.admits(dest_row["path"], dest_row["owner_id"], dest_row["everyone_level"]))`, replace the error with `classified(ErrorKind.not_found, src, target=dest, data={**(error.data or {}), "dest": occupant_record(dest_row, mint)})`.
     - A tombstoned or absent destination, an ancestor miss, `dest == ROOT`, or an unreadable destination row keeps today's error bare.

4. **Missed `edit` `new_present` (`replace.py`, `editing.py`):**
   - Add `new_present: bool = False` to `ReplaceResult` (`src/vfs/storage/replace.py`).
   - Because `replace()` already runs `normalize_line_endings` on both `content` and `new_string` at lines `218-220`, set `new_present=bool(new_string) and new_string in content` at `replace()`'s final "old_string not found" return (not on empty `old`, `old == new`, multiple matches, fuzzy-budget, or `replace_all` failures).
   - In `applied_text` (`src/vfs/storage/editing.py`): when `not outcome.success or outcome.content is None`, pass `data={"new_present": True}` if `outcome.new_present` else `None`.

5. **Docs & existing tests:**
   - Update `ErrorKind` docstring in `src/vfs/result_errors.py` (the canonical definition rendered into `documentation/reference/python-api/results.md`) under per-kind `data` records for `exists`, `not_found` (`dest`), and `invalid` (`new_present`), and document `read`-rung gating. Verify with `scripts/docs.sh check`.
   - Update existing pinned `exists` assertions: `tests/support/storage_contract.py:480`, `tests/support/vid_contract.py:222,298,321,588,711` (directory occupant on `copy(replace=True)` now carries `{"vfs.target", "kind", "version", "vid"}`), `tests/storage/database/test_writes.py:782`, `tests/storage/database/test_ladder.py:221,239`.
   - Add keyless replay conformance (`DRIVERS` + `test_each_form_sent_twice_answers_as_its_row_says` running `accept_body`/`add_member`/`remove_member` as `Authority.system()`, mutating stored body before `accept_body`, and backdating `deleted_at` beyond `_trash_days` before `destroy`) to `tests/support/replay_contract.py`; table drift tests to `tests/test_ops.py`; statement/probe/chained-move/own-bare/10k-move (named caller!) tests to `tests/storage/database/test_replays.py`; edit `new_present` tests to `tests/storage/test_replace.py` and `tests/storage/test_editing.py`; leak/label-below-posture/hidden-src-oracle tests to `tests/storage/database/test_ladder.py`; and cross-mount replay test to `tests/base/test_copy_across_mounts.py`.

## Cost

- **Success path:** Zero extra statements on any verb (including chained moves); `point_row` on `copy`/`move` dest and `_occupant_query` carry 2–3 extra metadata columns on rows already read.
- **Replayed `move`:** Exactly `ceil(absent_pairs / membership_budget)` probe statements (1 statement on SQLite and Postgres even for 10,000 pairs).
- **`read`-rung judgment:** Pure in-memory `Rights.admits` check; zero queries, zero locks.

## Scope

- **In:** `src/vfs/ops.py`, `src/vfs/result_errors.py`, `src/vfs/storage/replace.py`, `src/vfs/storage/editing.py`, `src/vfs/storage/backends/database/{staging,writes,topology,trash,serialized}.py`, and the tests listed above.
- **Out:** Keyed multi-mount tests & edge finiteness (Spec 11), append delta history & edit row lock (Spec 12), `trash.py::live_beneath`, and MCP `idempotentHint` wiring.

## One line

All 17 write-gated verbs are pinned by a data-driven keyless `REPLAY` table in `ops.py`, every refused replay names the live occupant only to callers holding `read`, replayed `move` probes destinations once in bulk for every caller without an existence oracle, and missed `edit` reports `new_present`.
