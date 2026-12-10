# Pull request 129: code style, code smell and readability review

Diff reviewed: `origin/dev...a910d1f5` (merge base `4cfbc4a2`). Lens: style, smell and readability only. Structure, correctness and security are out of scope, except where a smell is the direct cause.

The change is clean at the surface and heavy underneath. Lint and format are at zero, no new comment exceeds two lines, no import is function-local, and no spec number appears in `src/`. The decoding cost sits in four places: four functions of 147 to 214 code lines, heterogeneous records carried as bare tuples, the same expression or constant written again in each new module, and docstrings that were shortened until the reason was gone. The integrity code is the densest part: one algorithm is written three times, and one seven-field record is built by position at seventeen sites. None of the findings needs a behaviour change.

## Measurements

Method: a stdlib `ast` script over the 60 changed `src/vfs/**/*.py` files at HEAD and at the merge base. It counts a function's lines without its docstring, its parameters without `self` and `cls`, and its nesting depth over `if`, `for`, `while`, `with`, `try` and `match`, with `elif` at the level of its `if`.

| Measure | Function | File:line | HEAD | Merge base |
|---|---|---|---|---|
| Longest | `transfer_rows` | `src/vfs/storage/backends/database/topology.py:151` | 214 lines | 114 |
| Longest | `_mint_replaced_page` | `src/vfs/storage/backends/database/versions.py:460` | 200 lines | new |
| Longest | `restore_rows` | `src/vfs/storage/backends/database/trash.py:376` | 190 lines | 76 |
| Longest | `read_version_rows` | `src/vfs/storage/backends/database/version_reads.py:65` | 147 lines | new |
| Longest | `mint_replaced_copy_version` | `src/vfs/storage/backends/database/versions.py:164` | 132 lines | new |
| Longest | `BodyCheck.screen_ranged` | `src/vfs/storage/backends/database/integrity.py:211` | 117 lines | new |
| Longest | `dispatch_storage` | `src/vfs/storage/dispatch.py:29` | 110 lines | new (moved) |
| Longest | `_execute_replace_copy` | `src/vfs/storage/backends/database/topology.py:855` | 93 lines | new |
| Longest | `copy_across_mounts` | `src/vfs/pairs.py:361` | 89 lines | new |
| Longest | `run_retention` | `src/vfs/storage/backends/database/retention.py:201` | 88 lines | new |
| Longest | `_admit_targets` | `src/vfs/storage/backends/database/version_reads.py:232` | 87 lines, no docstring | new |
| Longest | `append_rows` | `src/vfs/storage/backends/database/writes.py:349` | 87 lines | 51 |
| Widest | `_queue_archived` | `src/vfs/storage/backends/database/versions.py:772` | 17 parameters | new |
| Widest | `restore_rows` | `src/vfs/storage/backends/database/trash.py:376` | 15 parameters | 13 |
| Widest | `_execute_copy` | `src/vfs/storage/backends/database/topology.py:672` | 14 parameters | 14 |
| Widest | `append_rows` | `src/vfs/storage/backends/database/writes.py:349` | 13 parameters | 12 |
| Widest | `transfer_rows` | `src/vfs/storage/backends/database/topology.py:151` | 12 parameters | 11 |
| Widest | `mint_replaced_copy_version` | `src/vfs/storage/backends/database/versions.py:164` | 12 parameters | new |
| Widest | `_completed_fallback_row`, `_mint_replaced_page`, `run_retention`, `reclaim_orphans`, `version_rows` | `versions.py:955`, `versions.py:460`, `retention.py:201`, `retention.py:89`, `history.py:71` | 11 parameters | new |
| Deepest | `_copy_bodies` | `src/vfs/storage/backends/database/topology.py:760` | depth 6 | 4 |
| Deepest | `_mint_replaced_page`, `restore_rows`, `_cut_rows` | `versions.py:460`, `trash.py:376`, `point_reads.py:270` | depth 5 | new, 3, 4 |
| Module size | `versions.py` | `src/vfs/storage/backends/database/` | 1,053 lines | 213 |
| Module size | `trash.py`, `topology.py` | same | 1,180 and 961 lines | 900 and 603 |
| Lint | `ruff check src/ tests/` (pinned 0.15.22) | | all checks passed | |
| Format | `ruff format --check src/ tests/` (pinned 0.15.22) | | 436 files already formatted | |
| Comments | blocks over two lines added in changed `src/` files | | 0 | |
| Imports | function-local imports in changed `src/` files | | 0 | |
| Tests | wall-clock assertions and hand skips added | | 0 | |

## What reads well

- Module docstrings state the contract first. `versions.py`, `trash.py`, `acceptance.py` and `retention.py` open with what the module guarantees. `retention.py` names its own scale profile honestly.
- Most new records are named. `_Admitted`, `_ToFetch`, `_Candidate`, `_PreparedBody`, `CrossPair`, `CrossMountGroup` and `RangedScreened` read at the use site without a lookup.
- `_RestoreLadder` (`trash.py:288`) gathers the restore decisions into one class, so the order of the checks is visible in one place.
- `results/slice_marker.py` is a small pure module with one job.
- `retention.py` types its phases (`RetentionPhase`, `OrphanPhase`) and maps a phase to a table with one exhaustive `match`.
- `dispatch_storage` is a flat exhaustive `match` ending in `assert_never`. Its length is the verb count, not complexity.
- The Rust diff kernel is pinned by an exhaustive dynamic-programming oracle in its own test module.
- Seams are named by the event they sit before (`"write:before-snapshot"`, `"retention:after-slice"`).
- The added tests assert counts and outcomes. None asserts on a clock, and none is skipped by hand.

## Findings

### High

#### Q-1. `_execute_topology` now runs appends and single-file edits, and the text that said why was deleted

- **Claim:** `DatabaseStorage._execute_topology` is called for an append `write` and for a single-target `edit`, its name and docstring say "topology batch", and no text at HEAD says why a file write runs there.
- **Where:** `src/vfs/storage/backends/database/backend.py:824`, `:892`, `:1688-1695`.
- **Evidence:** At the merge base, `_execute_append` carried the reason: "An append locks its row and then reads its body. That read must see what a rival committed while the lock was waited for, which the op snapshot, taken before the wait, would hide." The change deletes `_execute_append`. HEAD line 824 is `return await self._execute_topology("write", run, keyed)`. Line 892 is new: `if len(targets) == 1: return await self._execute_topology("edit", run, keyed)`; at the merge base every edit used `_execute_file_write`. The remaining docstring is one line: "One serialized topology batch under topology isolation, taking held advisories on return."
- **Rule:** how-we-code, "The docstring says why". Smell: misleading name.
- **Why it is not justified here:** The isolation level of a write is the kind of fact a later change gets wrong. The code shows a file edit routed to a helper named for moves, and it invites two wrong fixes: route it back to `_execute_file_write`, or copy the pattern to multi-target edits. The reason existed in the tree and was removed in the same change that added a second caller needing it.
- **Direction:** Restore a named entry point, `_execute_locked_write(op, fn, keyed)`, that delegates to `_execute_topology` and carries the deleted two sentences, extended with the single-target edit case. Call it from lines 824 and 892. This keeps behaviour.
- **Effort:** small.

#### Q-2. `Finding` is built by position from seven fields at seventeen sites

- **Claim:** Each of the seventeen constructions of `Finding` outside `integrity._finding` passes seven positional arguments, and the `reason` field is typed `str` although only four values are in use.
- **Where:** Definition `src/vfs/storage/backends/database/integrity.py:69-78`. Positional sites: `versions.py:222`, `:236`, `:245`, `:511`, `:554`, `:563`; `version_reads.py:103`, `:118`, `:122`, `:161`, `:208`; `acceptance.py:143`, `:170`, `:253`; `write_checks.py:151`, `:154`, `:158`. The one helper, `_finding`, is at `integrity.py:442-444` and is private to that module.
- **Evidence:** `Finding(dest, archived_vid, archived_version, recorded_hash, "mismatch", m.digest, body_field)` (`versions.py:245`). `Finding(str(target), vid, row["version"], None, "unhashed", None, "content")` (`write_checks.py:154`). The fields are `target, vid, version, expected, reason, actual, body`. `expected` and `actual` are both `str | None`; `reason` and `body` are both `str`. The values of `reason` in use are `missing`, `unhashed`, `mismatch` and `chain`. The field named `body` holds a column name, `"content"` or `"data"`, not a body. In `versions.py` each of the six sites is also wrapped the same way: `vid_at(...)`, then `_refusal(Finding(...), severity=Severity.warning)`.
- **Rule:** AGENTS.md "Code smells": primitive obsession, duplicated code. how-we-code, "Small named types over bare tuples".
- **Why it is not justified here:** `expected` and `actual` are both `str | None`. Swapping them type-checks and produces an integrity error that reports the hashes reversed. `reason` accepts any string, so a typo is a silent new reason. The record is the centre of the feature's safety story and is the one written least defensively.
- **Direction:** Type the field as `FindingReason = Literal["missing", "unhashed", "mismatch", "chain"]`. Rename `body` to `body_field`. Build by keyword at every site, or through three constructors on the class: `Finding.missing(target, vid, version, expected, body_field)`, `Finding.unhashed(...)`, `Finding.mismatch(..., actual)`. Add `_archive_warning(finding) -> ResultError` in `versions.py` for the six wrapped sites. This keeps behaviour.
- **Effort:** medium.

#### Q-3. `BodyCheck` holds three copies of one screening algorithm, joined by an anonymous tuple of flags

- **Claim:** `screen`, `screen_ranged` and `check_items` each repeat the same collect, offload, compare and classify sequence, and all three pass work to the offload as `tuple[str | bytes, bool, bool, bool]` whose three booleans have no names.
- **Where:** `src/vfs/storage/backends/database/integrity.py:127`, `:211`, `:342`. Tuple literals at `:154-155`, `:296`, `:378`. Tuple readers at `:456` and `:468-469`. Repeated undecodable-text block at `:176-191`, `:314-329`, `:397-412`. Index-keyed set at `:356-357`, `:369`, `:388`, consumed at `version_reads.py:193-196` and `:206`.
- **Evidence:** `items += [(body, True, False, True) for body in unhashed_text.values()]` next to `items += [(body, True, False, False) for body in renderings.values()]` (`:154-155`). `def _size(item): return len(item[0])` (`:468-469`). `hashed: dict[int, tuple[str, RowMapping, str | bytes, str, bool]]` (`:357`). `salvaged_findings.add(len(findings))` (`:369`) records a finding by the index it is about to have, and `version_reads.py:196` re-bases those indexes with `base_offset + idx`. At the merge base the tuple had three elements and there was one screening method.
- **Rule:** AGENTS.md "Code smells": duplicated code, positional indexing that decodes a hidden field, primitive obsession.
- **Why it is not justified here:** The two tuple literals differ in the fourth boolean only. Nothing at the site says what it means. A fix to the classification of undecodable text must be made in three places. The index-keyed set breaks silently if a finding is ever appended before the marker.
- **Direction:** A `_Work(body: str | bytes, decode: bool, hashes: bool, salvage: bool)` NamedTuple in place of the 4-tuple, using the names `_digested` already gives the elements when it unpacks them (`:458`). One private `_classify_undecodable(target, mapping, *, salvaged) -> ResultError` for the repeated block. A `salvaged: bool` field on `Finding` in place of the index set. Then the three methods share one `_run(work) -> dict[key, _Digested]` step. This keeps behaviour. Also rename `_refusal` (`:476`) to `_integrity_error`, since it now builds warnings as well.
- **Effort:** large.

#### Q-4. Four functions of 147 to 214 code lines carry the feature

- **Claim:** `transfer_rows`, `_mint_replaced_page`, `restore_rows` and `read_version_rows` are each longer than 145 code lines at nesting depth 4 or 5, and two of them roughly doubled in this change.
- **Where:** `src/vfs/storage/backends/database/topology.py:151` (214 lines, was 114, 12 parameters). `versions.py:460` (200 lines, 11 parameters, depth 5). `trash.py:376` (190 lines, was 76, 15 parameters, depth 5, was 3). `version_reads.py:65` (147 lines, depth 4).
- **Evidence:** The measurements table. Inside `restore_rows`: `moved_plan: tuple[RowMapping, Path, str, PostureRows, list[tuple[str, str, str]]] | None` (`trash.py:484`), `claims: list[tuple[Path, RowMapping, Path, str]]` (`:430`), locals prefixed `m_` across `:490-528`, and a five-argument `Callable` spelled inline for `permit` (`:388-391`). Inside `_mint_replaced_page`: `diff_candidates: list[tuple[str, str, str, int]]` (`:480`) and a local named `m` (`:540`, `:547`) used for the next hundred lines.
- **Rule:** AGENTS.md "Code smells": long methods, long parameter lists, deep nesting, primitive obsession.
- **Why it is not justified here:** Each function runs distinct phases that the code already separates with blank lines: admit, plan, lock, verify, mint, apply. The phases share state through a dozen locals, so a change to one phase must account for all of them. `restore_rows` already shows the alternative in the same file: `_RestoreLadder` took one phase out and is easy to read.
- **Direction:** Split on the existing phase boundaries. For `restore_rows`: `_plan_moved_restore(...) -> _MovedRestore | list[ResultError]` with `_MovedRestore(row, dest, root_id, posture, relabels)` as a NamedTuple, and `_RestoreClaim(target, row, dest, root_id)` for `claims`. For `_mint_replaced_page`: `_verify_pre_image(staged, pre_image, measured) -> _RawMetrics | ResultError` and `_DiffCandidate(entry_id, old, new, size_bytes)`. For `transfer_rows`: `_resolve_replacements(...)` for the replace arm added by this change. For `read_version_rows`: one function per page step (fetch, check, serve). Each keeps behaviour.
- **Effort:** large.

### Medium

#### Q-5. The verified append base is a bare three-tuple although `_VerifiedBase` exists in the same module

- **Claim:** `verify_append_base` returns `tuple[str | bytes, int, int] | list[ResultError]`, and `append_rows` reads it by index and by `isinstance(..., list)`.
- **Where:** `src/vfs/storage/backends/database/write_checks.py:204-225`, `:47-50`. `writes.py:387`, `:393-399`, `:402`, `:405`, `:428`.
- **Evidence:** `verified_base: tuple[str | bytes, int, int] | None = None` (`writes.py:387`). `stored = verified_base[0]` (`:405`). The inline tuple at `:393-399` ends in an unnamed `0`. `class _VerifiedBase(NamedTuple): text: str; size_bytes: int; lines: int` sits at `write_checks.py:47`.
- **Rule:** AGENTS.md "Code smells": positional indexing that decodes a hidden field. how-we-code, "Small named types over bare tuples".
- **Why it is not justified here:** The two `int` fields are a byte size and a line count. Swapped, they type-check. The named type for exactly this record is forty lines above the function and differs only in admitting `bytes`.
- **Direction:** Widen `_VerifiedBase.text` to `body: str | bytes`, make it public as `VerifiedBase`, and return `VerifiedBase | list[ResultError]`. Build it by keyword at `writes.py:393`. Read `verified_base.body`. This keeps behaviour.
- **Effort:** small.

#### Q-6. `StagedEntry` carries the pre-image as eight loose `base_*` fields that are assigned after staging

- **Claim:** The replaced body's facts are eight optional fields plus `is_append` on `StagedEntry`, and two callers set them by attribute assignment after `put_file` has returned.
- **Where:** `src/vfs/storage/backends/database/staging.py:90-101`, `:454-464`. `writes.py:425-438`. `write_checks.py:127-131`. Re-derivation with fallbacks at `versions.py:486`, `:500-505`, `:539-545`.
- **Evidence:** `base_version`, `base_size_bytes`, `base_source`, `base_content_hash`, `base_lines`, `base_verified`, `base_content`, `base_data`. Then `staged.base_content = stored_body; staged.base_data = None; ... staged.base_verified = True; staged.is_append = True` (`writes.py:430-438`).
- **Rule:** AGENTS.md "Code smells": data clump, primitive obsession.
- **Why it is not justified here:** `base_lines` is meaningful only when `base_verified` is true, and `base_content` and `base_data` are exclusive. Those rules live in three field comments. The mint in `versions.py` must re-check them because any combination can be constructed.
- **Direction:** A frozen `PreImage(version, size_bytes, source, content_hash, body: str | bytes | None, verified_lines: int | None)` record. `StagedEntry.base: PreImage | None`. `plan.put_file(..., base=...)` or `plan.verify_base(target, body, lines)` replaces the post-hoc assignments. This keeps behaviour.
- **Effort:** medium.

#### Q-7. `versions.py` builds one 19-column row in three places and threads four output lists through a 17-parameter helper

- **Claim:** The version row's column set is written out in `_live_row`, in `_completed_fallback_row` and again as bind parameters in `_insert_fallback_texts`, and `_queue_archived` takes four mutable output lists by keyword.
- **Where:** `src/vfs/storage/backends/database/versions.py:917`, `:955`, `:860`, `:772`. Calls at `:267-284`, `:518-535`, `:622-640`, `:805-817`. `acceptance.py:355-367`. Twin loops in `_mint_replaced` at `:379-398` and `:400-417`.
- **Evidence:** `_queue_archived` has 17 parameters, including `text_completions`, `binary_completions`, `fallback_texts`, `fallback_binaries`. `_completed_fallback_row` takes 11 positional parameters in an order that differs from `_queue_archived`'s. `_queue_archived`, `_insert_fallback_texts` and `_measure_raw` have no docstring. `_raw_size(item): return len(item[0])` (`:1007-1008`).
- **Rule:** AGENTS.md "Code smells": long parameter lists, duplicated code, shotgun surgery.
- **Why it is not justified here:** A new column on `vfs_versions` must be added in three hand-written lists that no test ties together. The four lists always travel together and are always applied together by `_apply_completions`.
- **Direction:** One `_ArchiveQueue` dataclass holding the four lists, with `queue.archive(...)` as the method and `await queue.apply(session, tables, profile)` in place of `_apply_completions`. One `_version_row(*, body_is_live: bool, ...)` builder that both row functions call. Derive the bind-parameter names in `_insert_fallback_texts` from that builder's keys. This keeps behaviour.
- **Effort:** medium.

#### Q-8. `run_retention` defines closures with `nonlocal` out-parameters inside its loop, and `RetentionMark.phase` is never read

- **Claim:** The slice loop redefines two `async def` closures on every iteration that return a second value through `nonlocal`, and the `phase` field of `RetentionMark` has no reader in `src/` or `tests/`.
- **Where:** `src/vfs/storage/backends/database/retention.py:232-310`, `:66-70`, `:135`.
- **Evidence:** `async def run_roots_slice(session): nonlocal has_more_roots; ... result, has_more_roots = await destroy_expired_roots(...)` (`:247-262`). `run_orphan_slice` captures loop variables through default arguments (`:269-273`). `Rows[Change](ops=("destroy",), rows=committed_rows, errors=committed_warnings)` is written three times (`:236`, `:240`, `:310`). The `stop()` check is written twice in six lines. Only `next_mark.after` is read (`:308`); a search for `.phase` finds no reader.
- **Rule:** AGENTS.md "Code smells": dead code, duplicated code, deep nesting.
- **Why it is not justified here:** The closures exist because `commit` accepts a body that returns `Rows[Change]` only. The second value is the loop's control state, so the loop's termination is decided by a side effect two indents away. `RetentionMark` promises a resumable two-part mark and delivers a cursor string.
- **Direction:** Have each slice return a `_Slice(result: Rows[Change], more: bool, after: str | None)` and make `commit` generic over its body's return type, or wrap the pair in the body. Lift the two slice functions to module level with explicit parameters. Add `_report() -> Rows[Change]` for the three identical returns. Replace `RetentionMark` with the bare `after: str | None`, or read `phase`. This keeps behaviour.
- **Effort:** medium.

#### Q-9. `served_window` is an identity function in production that exists so tests can count calls

- **Claim:** `slicing.served_window` returns its argument unchanged, is patched only by tests, and its presence adds an `account` flag to `cut_row` and an `id()`-keyed set to `_cut_rows`.
- **Where:** `src/vfs/storage/slicing.py:123`, `:145`, `:152-162`. `src/vfs/storage/backends/database/point_reads.py:120`, `:286-300`. Patched at `tests/storage/database/test_ranged_reads.py:399-405`, `:465-472`; `tests/support/integrity_contract.py:1333-1340`; `tests/base/test_dispatch.py:2607-2613`.
- **Evidence:** `raw = served_window(row.data) if account else row.data` (`slicing.py:156`). `first = id(mapping) not in seen; seen.add(id(mapping))` then `body = slicing.served_window(raw_data) if (delivered and first) else raw_data` (`point_reads.py:291-295`). `point_reads.py` imports the module (`from vfs.storage import slicing`) and also names from it, so the patch can reach the call.
- **Rule:** AGENTS.md "Code smells": speculative generality, flag argument. AGENTS.md "Performance tests" asks for counts of real work.
- **Why it is not justified here:** The production control flow (`account`, `first`, `seen`, `synthesized_empty`) exists to decide whether a no-op is called. The branches make sense only once it is known that the function does nothing. The count the tests want is bytes delivered per row, which the result already carries.
- **Direction:** Count from outside. The tests can sum `len` of the returned bodies, or spy on the one function that fetches the window from the engine. Then `served_window`, `account`, `seen` and the second import style are removed. This keeps behaviour.
- **Effort:** medium.

#### Q-10. Five SQL and row expressions are rewritten at every use with no shared helper

- **Claim:** The body-field choice, the content-column cast, the derived-state reset, the cleared-tombstone assignment and the depth sort are each written out in full at between two and nine new sites.
- **Where:**
  - Body field, 9 sites: `integrity.py:364`; `version_reads.py:98`, `:156`, `:671`, `:708`; `versions.py:193`, `:503`; `acceptance.py:138`, `:252`.
  - Content cast, 9 sites: `versions.py:450`, `:739`; `version_reads.py:512`, `:531`, `:578`; `topology.py:782`, `:842`; `write_checks.py:294`; `writes.py:514`.
  - Raw-text insert bind: `versions.py:834`, `:890`; `topology.py:819`, `:954`.
  - Derived-state reset: `topology.py:917-924`; `acceptance.py:401-408`.
  - Cleared tombstone: `trash.py:871`, `:891`, `:977`, `:1010-1012`, `:1029-1031`.
  - Depth sort: `trash.py:475`, `:907`.
- **Evidence:** `"content" if old_source == "text" else "data"`. `sql_cast(content.c.content, LargeBinary).label("content") if profile.content_bytes else content.c.content`. `chunked=False, ..., indexable=False, indexed_epoch=None, chunk_source_hash=None, chunk_generation=None, link_source_hash=None, link_generation=None`. `sorted(mint_ids, key=lambda p: (str(p).count("/"), str(p)))`, while `Path.depth` exists (`src/vfs/paths.py:272`).
- **Rule:** AGENTS.md "Code smells": duplicated code, shotgun surgery.
- **Why it is not justified here:** The derived-state reset is the list of every column that must be cleared when a body changes. A new derived column must be added at each copy, and a missed copy leaves a stale index flag on a replaced body. The content cast encodes one engine fact and belongs beside `DialectProfile`.
- **Direction:** `body_field(source: Source) -> Literal["content", "data"]` beside `Source`. `raw_content(column, profile)` and `raw_text_bind(name)` in `dialects.py`. `DERIVED_RESET: Final[Mapping[str, object]]` beside `_material_values` in `writes.py`, used by both sites. `LIVE_AGAIN: Final = {"deleted_at": None, "trash_root_id": None, "name_generation": 0}` in `trash.py`. `sorted(mint_ids, key=lambda p: (p.depth, p))`. Each keeps behaviour.
- **Effort:** medium.

#### Q-11. Constants and checks that already exist are defined again in each new module

- **Claim:** `2**31 - 1` gains three new private definitions, the undecodable-text message a second definition, and the pair-slice size a second unexplained copy.
- **Where:**
  - Integer ceiling: `src/vfs/vid.py:62` (`_VERSION_CEILING`), `history.py:48`, `version_reads.py:39` (both `_INT_CEILING`), beside the existing `params.py:79` (`INT_CEILING`) and `slices.py:55` (`SQL_INT_MAX`). The range check is written at `history.py:184-186` and `version_reads.py:743`.
  - Message: `integrity.py:64` and `write_checks.py:44` (`_UNDECODABLE_TEXT`); `acceptance.py:42` imports the private one.
  - Slice size: `version_reads.py:480` and `:598`.
  - Unexplained constant: `version_reads.py:492`.
  - Version key format: `history.py:164` and `results/versions.py:334`, while the parser is `vid.parse_version_key` (`vid.py:67`).
- **Evidence:** `slice_size = max(1, min(membership_budget, (parameter_budget - 2) // 2))` twice, with no word on the `- 2`. `_TAIL_ARM_BINDS: Final = 5` sits mid-file with no comment. `f"{last_num}.{vid_at(mint, entry_id, last_num)}"` and `f"{row.version}.{row.vid}"`.
- **Rule:** how-we-code, "Constants are named, placed and explained". AGENTS.md "Code smells": magic numbers, duplicated code.
- **Why it is not justified here:** Five names for one engine ceiling hide whether they must agree. They must. The version key has a parser with a length bound and no formatter, so the two halves of the wire format are in different modules.
- **Direction:** Import `INT_CEILING` where the layer ladder allows it, and say in one comment at `vid.py:62` why that module must define its own. One `_pair_slice_size(parameter_budget, membership_budget)` with the reserve named. A two-line comment on `_TAIL_ARM_BINDS`. `format_version_key(version, vid) -> str` in `vid.py` beside the parser. One public `UNDECODABLE_TEXT` in `integrity.py`. Each keeps behaviour.
- **Effort:** small.

#### Q-12. The line-count law now has four implementations

- **Claim:** `line_count` is documented as "The one line-count law", and the change adds a second law, `diff_line_count`, a byte copy of the first law, `_byte_line_count`, and an inline byte copy of the second law.
- **Where:** `src/vfs/models/version.py:49`. `src/vfs/models/versioning.py:60`. `src/vfs/storage/backends/database/versions.py:1011`. `topology.py:804-806`. Related: `versions.py:992` (`_measure_raw`) and `acceptance.py:426` (`_measure_prepare`), with `BodyMetrics(digest, len(raw), 0)` four times at `acceptance.py:430-441`.
- **Evidence:** `line_count`: `text.count("\n") + 1 if text else 0`. `_byte_line_count`: `raw.count(b"\n") + 1 if raw else 0`. `diff_line_count`: `text.count("\n") + (0 if text.endswith("\n") else 1)`, zero for empty. `topology.py:804-806`: `text_lines[dest_id] = (0 if not raw_bytes else raw_bytes.count(b"\n") + (0 if raw_bytes.endswith(b"\n") else 1))` at nesting depth 6, three lines above `text_lines[dest_id] = diff_line_count(row.content)`.
- **Rule:** AGENTS.md "Code smells": duplicated code. how-we-code, "The docstring says why".
- **Why it is not justified here:** The docstring of `line_count` says there is one law. A change that trusts it will not look for the other three. The inline copy is the least visible and sits in the deepest block of the diff.
- **Direction:** Let `line_count` and `diff_line_count` each accept `str | bytes`. Call `diff_line_count` at `topology.py:805` and `line_count` at `versions.py:1003`, and delete `_byte_line_count`. Reword the `line_count` docstring to name both laws and say which column each one fills. This keeps behaviour.
- **Effort:** small.

#### Q-13. `history.py` chooses the lateral statement by engine name while its sibling uses the profile field

- **Claim:** `batch_version_meta_statement` branches on `profile.name == "postgresql"` for the same lateral-or-join decision that `version_reads.py` and `descent.py` take from `profile.target_seek`.
- **Where:** `src/vfs/storage/backends/database/history.py:248`. Compare `version_reads.py:385`, `:597` and `descent.py:521`.
- **Evidence:** `if profile.name == "postgresql":` followed by `.lateral("v")`. `if profile.target_seek == "lateral":` at the three other sites.
- **Rule:** how-we-code, engine differences live in `DialectProfile`. AGENTS.md, "Lean on SQLAlchemy; keep profiles lightweight".
- **Why it is not justified here:** The profile field for this decision exists and is used by the module written beside this one in the same change. A profile edit to `target_seek` would change two readers and not the third.
- **Direction:** `if profile.target_seek == "lateral":`. This keeps behaviour on both engines.
- **Effort:** small.

#### Q-14. The names for "version" cross between the two verbs

- **Claim:** `SupportsVersions` serves `read_versions`, the `versions` verb is on `SupportsHistory`, the private target type has the plain name `VersionTarget` and the public one is `PublicVersionTarget`, and the three modules are named against their verbs.
- **Where:** `src/vfs/storage/protocol.py:208-247`. Modules `versions.py` (the write-side mint), `history.py` (the `versions` verb), `version_reads.py` (`read_versions`). `isinstance` dispatch on the two target types in `version_reads.py`, for example `:710`. `version_reads.py:712` (`values: dict` shadows the imported `sqlalchemy.values`, line 12). `src/vfs/base.py:1420` (`_route_restore_to` sends a mutation through `_dispatch_read`).
- **Evidence:** `class VersionTarget(NamedTuple)` with an undocumented `holding: str | None` (`:214`); `class PublicVersionTarget(NamedTuple)` (`:217`); `class SupportsVersions(Protocol): async def read_versions` (`:227-230`); `class SupportsHistory(Protocol): async def versions` (`:244-247`). `return await self._dispatch_read(src_terminal.mount, "restore", Rows[Change], None, None, ...)`.
- **Rule:** Smell: misleading names. AGENTS.md "Explaining work to people": define a term once.
- **Why it is not justified here:** A search for the `versions` verb leads to `versions.py` and `SupportsVersions`, and the verb is in neither. The convention elsewhere is that the unprefixed name is the public one.
- **Direction:** Rename by verb: `SupportsVersions` to `SupportsVersionRead`, `SupportsHistory` to `SupportsVersions`; `versions.py` to `version_mint.py`, `history.py` to `version_list.py`. `VersionTarget` to `HeldVersionTarget` with a line on `holding`, `PublicVersionTarget` to `VersionTarget`. Rename the local to `fields`. Rename `_dispatch_read` to `_dispatch_listed`, or give restore a named wrapper. Renames only; behaviour is kept.
- **Effort:** medium.

#### Q-15. New modules import underscore-private names from their siblings

- **Claim:** The change adds seven cross-module imports of `_`-prefixed names in the database backend, and aliases three public `mounts` functions to private names in `base.py`.
- **Where:** `src/vfs/storage/backends/database/acceptance.py:42` (`_UNDECODABLE_TEXT`, `_refusal`), `:45` (`_completed_fallback_row`, `_live_row`). `versions.py:51` (`_refusal`). `write_checks.py:28` (`_same_material`). `src/vfs/base.py:90-92` (`closed_error as _closed`, `gated_rel as _gated`, `invalid_path_error as _invalid_path`).
- **Evidence:** `from vfs.storage.backends.database.versions import _completed_fallback_row, _live_row`.
- **Rule:** AGENTS.md "File organization": the public surface is at the top and private helpers are last. Smell: feature envy.
- **Why it is not justified here:** A leading underscore says the function has no caller outside its file. These have one. `_live_row` in particular is the version-row shape, which Q-7 shows is already duplicated. The `base.py` aliases give a public function a second, private-looking name, so a search for `gated_rel` misses its uses.
- **Direction:** Drop the underscore on each name that has an outside caller and move it above the `# Internal helpers` banner of its module. Use the `mounts` names unaliased in `base.py`. Renames only; behaviour is kept.
- **Effort:** small.

#### Q-16. Eight changed modules depart from the file layout

- **Claim:** Public functions sit under `# Internal helpers`, private helpers sit above public functions, or the trailing banner is missing, in eight modules this change wrote or extended.
- **Where:**
  - `trash.py`: public `tombstone_roots` (`:714`) and `posture_below_open` (`:1072`) are below the banner at `:689`. Both are new.
  - `history.py`: public `batch_version_meta_statement` (`:242`) is below the banner at `:174`.
  - `version_reads.py`: no public banner; public `batch_floor_meta_statement` (`:378`) and `batch_tail_chains_statements` (`:569`) sit among private functions; no trailing `# Internal helpers`.
  - `pairs.py`: private helpers (`:236-358`) precede public `copy_across_mounts` (`:361`) and `run_cross_groups` (`:461`); no trailing banner.
  - `acceptance.py`: banners are "Entry point / Prepare phase / Commit phase / Pure helpers".
  - `vid.py`: constants `_VERSION_CEILING` and two derived values (`:62-64`) sit between two public functions.
  - `mounts.py`: new functions are appended with no banner.
  - `results/versions.py`: `_cut_versions_body` and `_truncation_marker` sit above the internal banner.
- **Evidence:** The line numbers above against the order in AGENTS.md.
- **Rule:** AGENTS.md "File organization", items 3 to 5.
- **Why it is not justified here:** The layout is how a module's surface is found without reading the module. Six of these modules are new, so there is no earlier shape to preserve.
- **Direction:** Move each named function to its side of the banner and add the missing banners. In `vid.py`, move the three constants to the constants block at `:42-45`. Moves only; behaviour is kept.
- **Effort:** small.

#### Q-17. `Path._brand` gains thirteen call sites and its roster is not updated

- **Claim:** The docstring of `Path._brand` says it is "called only where canonicality is proven" and lists those places, the change adds thirteen calls in six files, and `paths.py` is unchanged.
- **Where:** `src/vfs/paths.py:226-239` (unchanged by the diff). New calls: `src/vfs/mounts.py` (1, in `gated_rel`); `backend.py` (2, in `restore`); `integrity.py` (6: `:179`, `:275`, `:317`, `:327`, `:400`, `:410`); `retention.py:63`; `topology.py:422`, `:438`; `trash.py:526`.
- **Evidence:** Counts of `Path._brand(` per file at the merge base and at HEAD: `mounts.py` 0 to 1, `backend.py` 2 to 4, `integrity.py` 3 to 9, `retention.py` 0 to 1, `topology.py` 0 to 2, `trash.py` 4 to 5. The roster names `resolve_path`, the rebase pair, and "backend row hydration".
- **Rule:** how-we-code, "One unchecked constructor per brand, and its docstring lists every call site".
- **Why it is not justified here:** `integrity.py` brands a `target: str` taken from a findings tuple, which is not row hydration. `retention.py` brands a constant. `mounts.gated_rel` brands in the router. None fits a listed category, so the roster no longer says where unchecked paths enter.
- **Direction:** Extend the roster with the three new categories and the reason each is canonical. In `integrity.py`, carry `Path` in `Finding.target` (see Q-2) so the six brands become none. This keeps behaviour.
- **Effort:** small.

#### Q-18. `pairs.py` carries its plan in bare tuples and a dict whose boolean means "was cross-mount"

- **Claim:** `TwoPathPlan.sources` and `.dests` are `dict[Path, tuple[Path, Path]]` that the caller star-unpacks into `Site`, same-mount groups are `tuple[Mount, list[ResolvedPair]]` beside a named `CrossMountGroup`, and `dest_seen: dict[Path, bool]` stores an unnamed fact.
- **Where:** `src/vfs/pairs.py:172-176`, `:211-220`, `:400-401`, `:405-427`. `src/vfs/base.py:2805-2806`. Message repeated at `pairs.py:142`, `:148`, `:151` (also `base.py:3147`, `listing.py:746`).
- **Evidence:** `sources = {k: Site(*v) for k, v in plan.sources.items()}`. `_b, pairs = in_groups.setdefault(src_mount.path, (src_mount, []))`. `if ... dest_full in dest_seen and (not same_mount or dest_seen[dest_full])` then `dest_seen[dest_full] = not same_mount`. `bodies[src][0]`. A `valid = True ... valid = False; break ... if not valid: break` pair. `exe = True if pair.dest_full in absent_dests else None` under two prior branches.
- **Rule:** AGENTS.md "Code smells": positional indexing, primitive obsession. how-we-code, "Small named types over bare tuples".
- **Why it is not justified here:** `pairs` cannot import `Site` because the two share a layer rung. That explains one tuple, not four. The module defines `CrossPair` and `CrossMountGroup` for the cross-mount half and leaves the same-mount half anonymous.
- **Direction:** In `pairs.py`: `Located(mount_path: Path, rel: Path)` for the plan values; `InMountGroup(mount, pairs)`; `cross_dests: set[Path]` and `seen_dests: set[Path]` in place of the boolean dict; `_Body(body, mime_type)`; `_executable_for(pair, ...) -> bool | None` with a docstring that names the three cases; `not_declared(op) -> str` shared by the five message sites. Use `for ... else` or return from a helper in place of the `valid` flag. This keeps behaviour.
- **Effort:** medium.

#### Q-19. The `REPLAY` table restates error kinds, severities and data keys as bare strings, and no `src` module reads it

- **Claim:** `ReplayAnswer.kind` is typed `str | None` and holds values such as `"vfs.exists"`, its `severity` restates the `Severity` values as a `Literal`, its data keys are string literals with constants elsewhere, and `REPLAY` and `IDEMPOTENT_OPS` are read only by tests.
- **Where:** `src/vfs/ops.py:148-263`. Key literals at `:203`, `:209`, `:228`, `:235-236`, `:241`. `"vfs.target"` is also raw at `topology.py:214`, `:415`, `:433`.
- **Evidence:** `ReplayAnswer("if_absent", kind="vfs.exists", severity="error", data=_OCCUPANT_FILE_KEYS)`. `data=frozenset({"vfs.trashed", "vfs.deleted_at", "vfs.trash_path"})` twice. `return "idempotent" if self.answers[0].severity != "error" else "recognisable"` (`:169`), where position 0 means "the default form".
- **Rule:** how-we-code, section 3, "Contracts: declare, don't sniff". AGENTS.md "Code smells": primitive obsession, positional indexing, speculative generality.
- **Why it is not justified here:** `vfs.ops` sits below `vfs.result_errors` in the layer ladder, so it cannot import `ErrorKind` or the key constants. That forces the strings only if the table must live in `ops.py`. A table that production code does not read is documentation, and it can drift from the errors the builders raise with only tests to notice.
- **Direction:** Move the table to a module above `result_errors` (for example `vfs/replays.py`) and type it with `ErrorKind`, `Severity` and the key constants. Add `TARGET_KEY: Final = "vfs.target"` beside the other keys. Name the default answer as a field (`Replay.default`). This keeps behaviour.
- **Effort:** medium.

#### Q-20. `backend.py` and `base.py` were compressed: an untyped call, one-letter lambda parameters, and reasons cut from docstrings

- **Claim:** `_execute_transfer` passes its keyword arguments to `transfer_rows` through `**cast("Any", kw)`, so `ty` no longer checks that call, and at least six docstrings in the two files lost their explanatory paragraph in this change.
- **Where:** `src/vfs/storage/backends/database/backend.py:1682-1686`; lambdas at `:347`, `:373`, `:400`, `:421`, `:455`; docstrings at `:311` (`capabilities`), `:1639` (`_execute_write`), `:1652` (`_execute_maintenance`); pass-through wrappers at `:738-742`. `src/vfs/base.py:200` (`_HopGrant`), `:215` (`_FanoutPlan`), `:2279` (`_as_list`).
- **Evidence:** `args = (host.tables, host.profile, host.parameter_budget, host.membership_budget)`; `kw = {"operations": operations, "replace": replace, ...}`; `lambda session: transfer_rows(session, *args, op=op, mint=host.mint, **cast("Any", kw))`. At the merge base the same call named each argument. `lambda session, view:` became `lambda s, v:`. The `_as_list` docstring lost "A generator would otherwise be used up by the checks and be empty when the storage is called." `_execute_maintenance` lost the list of what commits there. `base.py` shrank from 3,357 to 3,296 lines while gaining verbs. `_ann_indexed` (`backend.py:741`) has one caller, `tests/storage/database/test_vector_leg.py:327`.
- **Rule:** how-we-code, "The docstring says why". AGENTS.md "Tooling": `ty` stays at zero, which a cast to `Any` satisfies without checking. Smell: dead code.
- **Why it is not justified here:** `transfer_rows` has 12 parameters (Q-4). It is the call where a misspelled or missing keyword is most likely, and it is the one call the type checker is told to skip. The removed docstring sentences were the only statement of facts that the code does not show, such as why a batch is materialised once.
- **Direction:** Write the `transfer_rows` call with named arguments as at the merge base. Restore `session, view` in the five lambdas. Restore the removed paragraphs. Let the test call `ann_indexed(host)` and delete `_ann_indexed`. This keeps behaviour.
- **Effort:** small.

#### Q-21. The public `read` docstring is one dense block, and the public `versions` docstring is one line

- **Claim:** `AsyncVirtualFileSystem.read` documents three features in two paragraphs of multi-clause sentences, and `AsyncVirtualFileSystem.versions` documents none of `after`, `limit`, the continuation key or its errors.
- **Where:** `src/vfs/base.py:866-887`, `:923-932`. `move` and `copy` at `:1622` and `:1681` show the same compression.
- **Evidence:** "An engine cut reports ``missing``/``unhashed`` on any range, hashes complete windows, and serves a proper partial slice (e.g. a 4-byte prefix of a larger file) without hashing the whole file (``range_verified=False``, rendered with ``source hash unverified`` in the slice marker, distinct from a salvage ``integrity`` warning); a derived checked fallback reads whole first, so it can refuse the same prefix." The whole `versions` docstring: "List body-start versions newest first for one file or each file in ``paths``."
- **Rule:** AGENTS.md "Explaining work to people": short sentences, one idea per sentence, every term defined. AGENTS.md "Tooling": a docstring is a docs page's content.
- **Why it is not justified here:** These two docstrings are published pages. "Engine cut", "derived checked fallback" and "body-start version" are used without definition. A caller of `versions` cannot learn from the page what to pass as `after`.
- **Direction:** For `read`: one short paragraph per parameter (`columns`, `verify`, `range`, `version`), each opening with what the caller gets, and a closing list of the refusals. For `versions`: say what one row is, what `limit` bounds, that `after` takes the key from `next_versions`, and which errors answer a bad key. Text only; behaviour is kept.
- **Effort:** small.

#### Q-22. Review labels and a spec number appear in test names, docstrings and comments

- **Claim:** Seventeen sites in `tests/` and the Rust test module name a finding label (`H1`, `M1`, `L1`, `L2`), a spec number, or "review regressions" in place of the behaviour.
- **Where:** `crates/vfs-core/src/diff.rs:229`, `:259`. `tests/base/test_copy_across_mounts.py:813`, `:854`, `:892`. `tests/base/test_salvage_read.py:118`. `tests/models/test_versioning.py:114`. `tests/results/test_versions.py:188`. `tests/storage/database/test_version_reads.py:219`, `:288`, `:590`. `tests/storage/database/test_versions.py:231`, `:234`, `:238`. `tests/storage/database/test_topology.py:1011`. `tests/storage/database/test_trash.py:3216`. `tests/support/integrity_contract.py:369`.
- **Evidence:** `fn adversarial_repetitive_h1_is_exact()`. `"""... fails conflict via vid drift (H1)."""`. `# L1 pin: direct read_through strips verify=True ...`. `test_spec08_regression_corners_copy_ignores_src_key_and_add_caller_absent_nondisclosure`. `test_restore_review_regressions_oracle_anonymous_ext_and_precedence`. `# -- non-laundering writes (Spec 05) ---`.
- **Rule:** AGENTS.md "Code comments": no story, spec or decision reference in a comment or docstring. how-we-code, "Code names no document". `tests/lint/` enforces this for `src/` only.
- **Why it is not justified here:** The labels index review files that are working material and may be deleted after release. After that, `H1` means nothing. In two test names the label is the only word that says what the case is for.
- **Direction:** Replace each label with the behaviour: `adversarial_repetitive_lines_stay_exact`, `test_copy_ignores_the_source_key_...`, and so on. Extend the `tests/lint/` check to `tests/` and `crates/` for the patterns `\b[HML]\d\b` and `spec\s?\d+`. Names and comments only; behaviour is kept.
- **Effort:** small.

#### Q-23. Several new tests are omnibus cases of 150 to 210 lines, and five new modules have no mirrored test file

- **Claim:** Six new test functions exceed 150 code lines and join unrelated behaviours in one name, four more are named for "edge cases" or "branches", and `acceptance.py`, `retention.py`, `storage/dispatch.py`, `pairs.py` and `results/slice_marker.py` have no test file at the mirrored path.
- **Where:** `tests/storage/database/test_integrity.py:438` (210 lines). `tests/base/test_dispatch.py:2624` (210). `tests/storage/database/test_versions.py:315` (197), `:516` (116). `tests/storage/database/test_trash.py:2513` (192), `:3044` (109). `tests/support/integrity_contract.py:711` (190). `tests/storage/database/test_version_reads.py:481` (153), `:638`. `tests/base/test_copy_across_mounts.py:495`. `tests/storage/database/test_topology.py:753`. `tests/storage/database/test_trash.py` is 3,288 lines (was about 1,830) and holds the retention tests.
- **Evidence:** `test_accept_body_sqlite_invalid_utf8_offload_bounds_fallback_and_dialects`. `test_restore_validation_rights_owner_floor_replays_and_vids`. `test_tail_anchor_and_prefix_proof_defensive_branches`. `test_non_db_source_edge_cases`. `test_replacing_copy_edge_branches_unverifiable_dialect_and_non_content_bytes`. `test_tail_chain_statements_and_reconstruct_edges`. No `tests/storage/database/test_acceptance.py`, `test_retention.py`, `tests/storage/test_dispatch.py`, `tests/test_pairs.py` or `tests/results/test_slice_marker.py` exists.
- **Rule:** how-we-code, "Mirrored files... a new module is a new test file", and "Test means the pin at the layer the behaviour lives".
- **Why it is not justified here:** A test named for its branches states no behaviour. When it fails, the name does not say which promise broke, and the first failing assertion hides the rest. The names suggest cases gathered to reach the coverage gate. The retention tests are the pin for a new module and sit in another module's file.
- **Direction:** Split each omnibus test at its blank-line sections into tests named as one statement each, sharing a fixture for the setup. Move `TestRetentionSlices` to `tests/storage/database/test_retention.py`, the `accept_body` unit tests to `test_acceptance.py`, and the cross-mount planning tests to `tests/test_pairs.py`. Tests only; behaviour is kept.
- **Effort:** medium.

#### Q-24. The diff kernel's index arithmetic mixes signed and unsigned casts, and a zero cap indexes out of bounds

- **Claim:** `line_diff_stats` in `diff.rs` computes its diagonal index through seven `as isize` and `as usize` casts over a buffer sized `2 * limit + 1`, and with `max_edit_distance == 0` and equal line counts it reads index 1 of a one-element vector.
- **Where:** `crates/vfs-core/src/diff.rs:64-94`; also `:35`, `:119-122`, `:148-149`, `:165-169`, `:17`, `:23`.
- **Evidence:** Executed: `.venv/bin/python -c "from vfs.models.versioning import line_diff_stats; print(line_diff_stats('a','b',max_edit_distance=0))"` raises `pyo3_runtime.PanicException: index out of bounds: the len is 1 but the index is 1`. The parameter is public with a default (`src/vfs/models/versioning.py:71`); no `src` caller passes zero. Other marks: `while k <= d_i { ...; k += 2 }`; `bytes[bytes.len() - 1] == b'\n'` where `ends_with` reads directly; the FNV offset and prime are unnamed literals; the stride `8` appears twice in `trim_byte_lines` with no name; `fnv1a_64` and `split_lines` have no doc comment; a doc comment cites "~17 ms"; `DEFAULT_MAX_CHANGED_BYTES` is not a default, since no caller can override it.
- **Rule:** AGENTS.md "Code smells": magic numbers. how-we-code, "Constants are named, placed and explained". AGENTS.md "Performance tests": the clock belongs in a bench or a memo.
- **Why it is not justified here:** The panic is the direct result of the cast arithmetic: the offset and the buffer length are derived separately and agree only when `limit >= 1`. Single-letter names are conventional for this algorithm and are not the problem. The unnamed offset is.
- **Direction:** Name `let offset = limit + 1` and size the buffer `2 * limit + 3`, or return early when `limit == 0`. Wrap the index in one `fn slot(k: isize, offset: usize) -> usize`. Iterate `for k in (-d..=d).step_by(2)`. Name `FNV_OFFSET`, `FNV_PRIME` and `WORD: usize = 8`. Rename the constant to `MAX_CHANGED_BYTES`. Replace "~17 ms" with the operation count it bounds. Add a zero-cap case to the existing cap test. Results for every cap of 1 or more are unchanged.
- **Effort:** small.

### Low

#### Q-25. `_error_hint` infers the verb from which data keys are absent

- **Claim:** The new hint for a missing folder is gated by a condition of seven clauses, two of which test that `"dest"` and `"edge_type"` are not in the error's data.
- **Where:** `src/vfs/results/render.py:407`, `:475-496`.
- **Evidence:** `and "dest" not in data and "edge_type" not in data`, then `takes_parents = not ops or any(op in _PARENTS_OPS for op in ops)`, with `_PARENTS_OPS: frozenset[str] = frozenset({"write", "mkdir", "restore"})` written by hand.
- **Rule:** how-we-code, section 3, "Contracts: declare, don't sniff".
- **Why it is not justified here:** `ops` is already passed in, so the verb is known. `PARAMS` already records which verbs take `parents`. The absence test will misfire for any future error that carries neither key.
- **Direction:** Derive `_PARENTS_OPS` from the `PARAMS` rows that declare `parents`. Decide from `ops` alone, and name the remaining condition `_is_missing_parent(error, family)`. This keeps the rendered hints.
- **Effort:** small.

#### Q-26. Three new builder functions raise `ValueError` on an argument

- **Claim:** `destroy_expired_roots`, `reclaim_orphans` and `retention_cutoff` each raise `ValueError` on an argument, below the constructor.
- **Where:** `src/vfs/storage/backends/database/trash.py:623`. `retention.py:81`, `:114`.
- **Evidence:** `raise ValueError(f"limit must be at least 1, got {limit}")` twice. `raise ValueError(f"trash_days must be non-negative, got {trash_days}")`.
- **Rule:** how-we-code, "Exceptions at two places only": a constructor argument at construction, and `raise_if_failed`.
- **Why it is not justified here:** `run_retention` passes `limit=membership_budget` at both calls (`retention.py:259`, `:285`). `trash_days` is a constructor argument, and the constructor already refuses a negative value with the same message (`backend.py:218-219`). The `limit` message is written twice.
- **Direction:** Remove the check in `retention_cutoff` and rely on the constructor's. Remove the two `limit` checks, or type the parameter with a small `PositiveInt` brand minted where the budget is computed. Behaviour is kept for every value a verb call can reach.
- **Effort:** small.

## Considered and dropped

- `dispatch_storage`, 110 lines: a flat exhaustive `match` with `assert_never`; the length is the verb count.
- Single-letter names in the Myers loop (`n`, `m`, `d`, `k`, `v`, `x`, `y`): the algorithm's conventional names.
- Comment blocks over two lines in `rows.py`, `entry.py`, `ops.py`, `reads.py`, `protocol.py`: all predate the merge base.
- `build_vfs_tables`, 559 lines: predates the merge base; the change adds five lines.
- New `tests/lint/allowlist.py` entries (`_fetch_entry`, `_lock_entry`, `_lock_live_path` as `live`; `_fetch_all_side_entries` as `both`): each declares the tombstone side the statement reads, and the `both` site says why in its docstring.
- `vfs.pairs` added to a shared rung of the layer ladder: it explains the tuples in Q-18 in part and is a structural choice, outside this lens.
- `del authority` and `errors = [*errors]` in `trash.py`: predate the merge base.
- `max(1, membership_budget // 3)` in `_repoint_roots`: predates the merge base.
- The `(None, errors)` stop convention in the `pairs.py` helpers: used consistently and documented on each helper.
- `# noqa: TC001` and `TC003` on three imports: each carries its reason, which is that Pydantic needs the name at runtime.
- `# ty: ignore[invalid-method-override]` on `Versions.merge`: the same override pattern exists on sibling result types.
- `await asyncio.sleep(0.01)` at `tests/storage/database/test_trash.py:2447`: it yields to the loop and no assertion depends on elapsed time.
- `test_l1_...` to `test_l5_...` in `tests/results/test_result_laws.py`: law numbers defined in that file's own docstring, and they predate the merge base.
- Private imports from `results/envelope.py` in `results/versions.py`: the established pattern of every result module.
- The pre-existing literal `"the stored text is not UTF-8"` at `point_reads.py:313`: predates the merge base, and it is paired with a rendering variant on the same line.
