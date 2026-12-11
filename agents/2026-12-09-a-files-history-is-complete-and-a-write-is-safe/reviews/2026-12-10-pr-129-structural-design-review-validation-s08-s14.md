# Validation of the PR 129 structural design review, findings S-8 to S-14

Review validated: `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-structural-design-review.md`, findings S-8 to S-14. Tree read at `06b0d03e`, which differs from the PR head `a910d1f5` only by two review files; every `src/` line is the PR's. Scripts live in `/tmp/claude-0/s/077154300902/scratchpad/validate-structural-2/`. The Postgres 16 server was found listening on port 15426, not 15416; the Postgres runs used 15426.

## Summary

| ID | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | One-line reason |
|---|---|---|---|---|---|---|
| S-8 | Medium | Confirmed with correction | Medium | high | yes (tail form, flags); `reconstruct` unused already on `dev` | Payload form is implied by flags, read in five places; the two reconstruction homes disagree on a bytes tail chain (executed). Correction: production never writes a diff row, on `dev` or HEAD. |
| S-9 | Medium | Confirmed with correction | Low | high | yes | `VersionTarget` built nowhere in `src/`, `SupportsVersions` checked nowhere, both targets in `vfs.__all__`. Corrections: `PublicVersionTarget`'s docstring does not say private; the `read_version` trait already lets a lister decline reads, so only "reads but cannot list" cannot be declared. |
| S-10 | Medium | Partly confirmed | Low | high | yes | Ladder written twice and lateral choice keyed on name vs field: confirmed. No divergence exists today: 216 caller/path pairs on SQLite and Postgres gave identical answers, and an unknown dialect gets the non-lateral form from both. `INT_CEILING` cannot be imported from `vfs.params` (same layer rung). |
| S-11 | Medium | Confirmed with correction | Low | high | yes | Extractions were made while the line ratchet was live on the branch; the router helpers have one user. Correction: `gate_cross_copy` differs from `_gate_entry` on purpose in three checks, so "call `_gate_entry` three times" does not keep behaviour as written. |
| S-12 | Low | Confirmed (design disagreement with a ruling) | Low | high | yes | No reader of `REPLAY` or `IDEMPOTENT_OPS` in `src/`; `shape` reads `answers[0]` (destroy is idempotent only because its trash-view form is listed first). Spec 10 keeps the table private and puts `idempotentHint` wiring out of scope. |
| S-13 | Low | Partly confirmed | Low | high | partly (two helpers and `_UNDECODABLE_TEXT` in `integrity.py` pre-exist) | Five helpers exist, but four return types (two are identical wrappers). `topology.py:805` is the diff law for `lines_added`, not the stored `lines` law; the read check compares hashes, never line counts, so the stated consequence does not follow. |
| S-14 | Low | Confirmed (design note, no defect found) | Low | high | yes | `range_verified` on a kernel cut is inferred from error kinds. 32 executed probes (clean, wrong hash, no hash, tampered body; small and 150 KB; single and mixed batch; both `verify` values) found no wrong value today. |

## S-8 A version row's payload form is a hidden discriminant, and tail reconstruction has two homes

**Claim as understood.** The form of a stored version row (live header, snapshot, diff, append tail) has no column of its own and is decoded from `is_snapshot`, `body_is_live`, `version_diff IS NULL` and which of `content`/`data` is set; and the tail-rebuilding logic exists in `Version.reconstruct` (unused by production) and in `version_reads._reconstruct_tail_chain`.

**What was checked.**
- Citations open as stated: `models/version.py:207-215` (`stored_payload`), `:219-250` (`reconstruct`), `version_reads.py:100`, `:661-691`, `versions.py:677-748` (`_recent_archived_meta`, `_tail_anchor`), `rows.py:575-577` (the only description of a tail is the comment on `data`).
- Every reader of the payload form in `src/`: `Version.stored_payload` and `Version.reconstruct`; `version_reads.py:100` (chain test), `:532-533` (snapshot/tail split), `:677-683` (`_reconstruct_tail_chain`); `versions.py:715-720` (`_tail_anchor`, through `no_diff`, `has_content`, `has_data`). Five sites, three modules.
- Every writer: `versions._queue_archived` (snapshot or tail, `is_snapshot` flag), `versions._live_row` (`:935`) and `_completed_fallback_row` (`:972`), `versions._insert_fallback_texts` (`:876-891`), `acceptance._record_versions` (`:343-349`). Each writes `version_diff=None`.
- `grep -rn "\.reconstruct(" src/` finds no call. `git grep "\.reconstruct(" origin/dev -- src` finds none either: the method was already production-dead on `dev`; this PR extended it for tails (`git diff origin/dev...a910d1f5 -- src/vfs/models/version.py`).
- `grep '"version_diff"' src/vfs/storage/backends/database/*.py` shows only `None` values; `models.versioning.create_version`, the one producer of a diff, is reached only through `Version.create`, which has no caller in `src/`. On `dev` the database writer also wrote `"version_diff": None` only.
- Executed `s8_two_homes.py` (SQLite): a text file and a bytes file, each with four appends, read back through `read(version=N)` and through `Version.reconstruct` built from the stored rows.

```
/t.txt [(1, 'snap'), (2, 'tail'), (3, 'tail'), (4, 'tail'), (5, 'live')]
  v2: production ok=True len=106; model: same
  ...
/b.dat [(1, 'snap'), (2, 'tail'), (3, 'tail'), (4, 'tail'), (5, 'live')]
  v2: production ok=True len=105; model: model raises ValueError: Version row missing stored payload: /b.dat v1
```

**Attempts to refute.**
- "The flags do name the form": no column holds the form; a tail is `is_snapshot=False` with a null diff, as claimed. The live-row disjunct at `version_reads.py:100` (`body_is_live and not is_snapshot`) can never be true, since the model validator and every writer pair `body_is_live=True` with `is_snapshot=True`; that dead branch is itself a symptom of the implied form.
- "The two homes agree": they agree on text tail chains and disagree on three points. `Version.reconstruct` cannot rebuild a bytes tail chain (executed above: it raises, production serves). It applies a diff row inside a chain, where `_reconstruct_tail_chain` treats any diff row as a broken chain. It has no `SNAPSHOT_INTERVAL` bound. The writer's `_tail_anchor` never writes a tail above a diff, so the diff divergence is unreachable from production data; the bytes divergence is reachable.
- "Four forms": refuted in part. Production writes three forms (live header, snapshot, tail). The diff form survives only in the model and in readers that refuse it (`version_reads.py:100` reports a `"chain"` finding; `_reconstruct_tail_chain` returns `None`).

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** The diff form is not written by production on `dev` or HEAD, so the live forms are three and the diff is a legacy form readers refuse. `Version.reconstruct` was already unused in production before this PR; the PR extended an unused method. The two homes do disagree, on bytes chains, which strengthens the finding.

**Direction.** A `payload_kind` column is feasible before release (a schema-format bump, no migration contract yet) and keeps behaviour; it costs one column on about 100,000,000 version rows at the reference scale, negligible beside the bodies. Removing `Version.reconstruct` (or the diff form entirely, since nothing writes it) keeps behaviour and removes the bytes divergence; making it the production path would need bytes support and the bounded fetch, and is the costlier option.

**Severity.** Medium. Stored-data shape is the costliest kind to change after release.

## S-9 The private version-read seam has no production user and is exported as public API

**Claim as understood.** `VersionTarget` is never built in `src/`, `SupportsVersions` is never checked in `src/`, both target types are in `vfs.__all__`, and the version-read gate reuses the listing capability.

**What was checked.**
- `grep -rn "VersionTarget(\|SupportsVersions" src/`: one construction, `PublicVersionTarget(path, version, columns, verify=verify)` at `backend.py:340`; `SupportsVersions` appears only in its definition and the `vfs.storage` re-export. All three names are absent on `origin/dev`.
- `vfs/__init__.py:59`, `:120`, `:147` export `PublicVersionTarget` and `VersionTarget`.
- Type switches in `version_reads.py`: seven `isinstance(..., PublicVersionTarget)` (`:99`, `:101`, `:159`, `:247`, `:287`, `:446`, `:710`) and one `isinstance(..., VersionTarget)` (`:138`).
- `tests/lint/allowlist.py:37` lists `"version_reads.py": {"_fetch_all_side_entries": ("both",)}`; that function serves only the private target (`version_reads.py:272`).
- The kernel gate (`base.py:2340`, `mounts.py:651-659`) checks `"versions" in mount.caps` and trait `read_version == "verified"`, then dispatches `storage.read(version=...)`; `read_versions` and `SupportsVersions` play no part in the route.
- No reader of trait `versions` in `src/` besides its declaration at `drivers.py:407`.
- Executed `s9_gate.py` with two `InMemoryStorage` subclasses:

```
/l/a.md versions: True [] | read v1: False ['Unsupported: the storage mounted here does not declare verified prior-version reads']
/r/a.md versions: False ["Unsupported: operation 'versions' is not declared by the storage mounted here"] | read v1: False ['Unsupported: the mount does not support reading prior versions']
```

**Attempts to refute.**
- "Both docstrings call the targets private": `VersionTarget`'s and `SupportsVersions`' do; `PublicVersionTarget`'s says "Public version-read target passed by `read(path, *, version=N)`". Part of the citation is wrong.
- "One capability gates both, so neither mismatch can be declared": half true. A storage that lists but cannot read declares so by omitting `read_version` (first line above). A storage that reads but cannot list cannot declare it: dropping the `versions` capability also refuses the read (second line).
- Declared intent: spec 03 decision 3 rules the shared seam for rewind and replay. The seam half of the finding is a design disagreement with that ruling. The export in `vfs.__all__` is not ruled anywhere found.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** `PublicVersionTarget` is documented as public, not private; the export of `VersionTarget`, whose docstring does say private, is the point that stands. There are eight type switches (seven plus one). The gate defect is one-directional: only "reads but cannot list" is undeclarable.

**Direction.** Dropping both targets from `vfs.__all__` keeps behaviour for every public call (`read` takes an integer). Removing `VersionTarget` deletes the union, eight branches, `_fetch_all_side_entries` and its lint allowance, and rewrites the tests in `test_version_reads.py` and `test_versions.py` that build it; it reverses spec 03 decision 3. A separate capability for version reads is a small change to `_FAMILY_OPS`.

**Severity.** Lowered to Low. Every piece is cheap to undo before release, and no public call misbehaves.

## S-10 Two history readers each write the live-file admission ladder, and choose the lateral join by different facts

**Claim as understood.** `history.version_rows` and `version_reads._admit_targets` each run the same ordered refusals for a live path, and pick a lateral join on `profile.name == "postgresql"` and on `profile.target_seek == "lateral"` respectively, so they can drift.

**What was checked.**
- Both ladders read side by side (`history.py:93-131`, `version_reads.py:251-302`). Same calls (`mappings_by_path` with `judged=view is not None`, then `screen`), same order: trashed → `not_found`, miss → its error, road → `wrong_kind("directory")`, kind outside `CONTENT_KINDS` → `wrong_kind`, `not view.reads` → `permission_denied`. The version read adds `version > head` → `not_found` and fetches `content_hash` and `source` besides `ALWAYS_ON_FIELDS`.
- `history.py:248` reads `profile.name == "postgresql"`; `version_reads.py:385` and `:597` read `profile.target_seek == "lateral"`. Both `_INT_CEILING` constants at `history.py:48` and `version_reads.py:39`.
- `dialects.py`: `POSTGRESQL` sets `target_seek="lateral"`; `SQLITE` and `GENERIC` keep `"scalar_join"`; `profile_for` returns `replace(GENERIC, name=dialect_name)` for an unknown dialect. An unknown dialect therefore fails `name == "postgresql"` and has `target_seek == "scalar_join"`: both modules give it the non-lateral form.
- `profile.name == "postgresql"` is used at three other `src/` sites that predate the PR (`core.py:274`, `embed.py:614`, `dialects.py:800` for `"sqlite"`), so `history.py` follows an existing sibling pattern.
- Executed `s10_ladders.py` on SQLite and Postgres 16: 18 targets (public, list-only, read-granted, add-only, hidden, hidden with a granted subdirectory, file-level grant, root file, two trash addresses, directories, misses, a path under a file, `/`) times six callers (system, owner, partial-grant `bob`, ungranted `carol`, anonymous, `None`), under the default posture and under posture `none`.

```
[((False, ('vfs.not_found',)), 55), ((False, ('vfs.permission_denied',)), 1), ((False, ('vfs.unauthenticated',)), 18), ((False, ('vfs.wrong_kind',)), 16), ((True, ()), 18)]
sqlite posture=none: 108 caller/path pairs, 0 differences
...
postgres posture=none: 108 caller/path pairs, 0 differences
```

**Attempts to refute.**
- Security divergence: none found. Every outcome kind was exercised, including `permission_denied` and `unauthenticated`, and `versions()` and `read(version=1)` agreed for all 432 calls.
- GENERIC floor: both modules choose the non-lateral spelling; no divergence for an unknown dialect today. The risk named is a future third profile that declares `target_seek="lateral"`.
- `target_seek` is documented (`dialects.py:387-395`) as the spelling of a lookup on the deleted side; `version_reads.py` already stretches it to version seeks, so the direction "history reads `target_seek`" would stretch it further without a doc change.
- The direction "one `INT_CEILING`" by importing `vfs.params.INT_CEILING`: `vfs.storage.backends` and `vfs.params` share one rung of `LAYERS` (`tests/lint/test_code_shape.py:74-81`), and units on one rung may not import each other. The constant would have to move down (for example to `vfs.ops` or `vfs.models`).

**Verdict.** Partly confirmed: the duplication and the name-versus-field choice are real; the claimed divergence does not exist today on any profile. Confidence high.

**Corrections.** No answer differs today. The name check follows three pre-existing sibling sites. `INT_CEILING` sharing needs a move, not an import.

**Direction.** One `admit_live_files` beside `screen` in `reads.py` is feasible and keeps behaviour (the version read keeps its extra head check after it). A dedicated profile field, or a widened `target_seek` doc, is needed for the join choice. Cost: one function, two call sites, one constant move.

**Severity.** Lowered to Low. Duplication with no current divergence and a hypothetical third engine.

## S-11 Extractions made for a line ceiling remain after the ceiling was removed, and one re-states the gate

**Claim as understood.** `pairs.py`, three router helpers in `mounts.py` and `declared_traits` in `drivers.py` were moved out to satisfy a line ceiling that is now gone, and `gate_cross_copy` restates `_gate_entry`.

**What was checked.**
- `git merge-base --is-ancestor a2db9144 4cfbc4a2`: ancestor. `git show a2db9144` removes `MODULE_LINE_BASELINE` (holding `base.py` at 3,364 lines and `backend.py` at 1,689, "a module that grows fails") and `MODULE_LINE_CEILING = 1000`.
- Timeline: `declared_traits` moved in `ddb236b8` (`git log -S"def declared_traits"`); `pairs.py` created in `d9463e42`; helpers moved by then. The ceiling removal reached the branch only at the merge `b69ce1b4`, after those commits. The ratchet was live when each extraction was made. `base.py` stayed at about 3,200 lines throughout, under its 3,364 entry.
- On `origin/dev`, `_closed`, `_invalid_path` and `_gated` were private functions of `base.py` (`:3339-3354`). At HEAD they live in `mounts.py` and their only importer is `base.py:90-92`, under the old private names.
- `pairs.py` says "This module is private to `vfs.base`"; `plan_two_path` takes `resolve_terminal`, `busy_guard`, `gate_entry`, `permission_layers`, `invalid_path`; `GateEntry`, `BusyGuard` and `DispatchEntry` are `Protocol` classes typed against the kernel's private methods. `invalid_path` is passed as a callback although `pairs.py` sits above `mounts.py` on the ladder and could import `invalid_path_error` directly. `TwoPathPlan.sources`/`dests` hold tuples that `base.py:2803-2804` converts to `Site`.
- `drivers.py`'s module docstring covers driver and engine-URL concerns only; `declared_traits` was `DatabaseStorage.traits` on `dev`.
- `gate_cross_copy` (`pairs.py:134-156`) against `_gate_entry` (`base.py:3115-3160`), check by check:

| Check | `_gate_entry` (same-mount copy) | `gate_cross_copy` |
|---|---|---|
| Source capability | `"copy" in caps` | `"read" in caps` |
| Source reserved-path check | `check_target_path(rel, verb="copy")` | same |
| Destination capability | `"copy" in caps` (caps already exclude `deny_ops`) | `"copy" not in deny_ops` and `"write" in caps` |
| Destination reserved-path check | same | same |
| Destination rights | layers of `gated_rel("copy", rel)` = `dest_full`; `subtree=True` (`reaches_beneath` for copy) | layers of `dest_full`; `subtree=False` |
| Refusal text | built once from `op` | three literals at `:142`, `:148`, `:151` |

**Attempts to refute.**
- "Independent merit": `copy_across_mounts` has it (a kernel-layer read and write across two storages). The router helpers do not: one importer. `declared_traits` does not: one caller, in a module about drivers.
- "The gate copy can drift": the three differences are deliberate. A cross-mount destination needs `write`, not a declared `copy`; the source check under `verb="copy"` with capability `read` is the spec-09 design review H2 fix; `subtree=False` is safe because a directory never crosses mounts (`DIR_CROSS_DETAIL`). The refusal text is the only thing stated twice in the same form.
- The direction "`gate_cross_copy` calls `_gate_entry` three times" does not keep behaviour as written: `_gate_entry(src, "read")` skips the reserved-path check (reads are not mutating, the H2 defect), and `_gate_entry(dest, "write")` judges rights under `write` and skips the `copy` deny. A parameter for the capability and the path verb would be needed.
- Prior art (`../filesystem_spec/fsspec/generic.py:292`, `:439-456`; `../pyfilesystem2/fs/copy.py:123`, with `copy_file_if` calling `openbin`, `upload`, `download`, `copy` at `:260-282`): checked against a checkout. Both cross-store layers call the stores' public surfaces. The analogy holds for the dependency direction.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** The extractions were made while the ratchet held on the branch, so they were made "for the ceiling" at the time; that the ceiling is now gone is true. `gate_cross_copy` is a deliberate variant of the gate, not a plain restatement, and its three differences are justified; only the refusal text is duplicated verbatim. Line `base.py:2805` is `:2803-2804`.

**Direction.** Returning the helpers and `declared_traits` keeps behaviour at no cost. Folding `plan_two_path` into the kernel or passing one object is feasible. Reusing `_gate_entry` for the cross copy needs new parameters.

**Severity.** Lowered to Low. Placement, with no behaviour at risk today.

## S-12 The replay table ships in `src/` and only tests read it

**Claim as understood.** `REPLAY` and `IDEMPOTENT_OPS` have no reader in `src/vfs`, and `Replay.shape` depends on the order of `answers`.

**What was checked.**
- `grep -rn "REPLAY\b\|IDEMPOTENT_OPS\|ReplayAnswer\|\bReplay\b" src/ tests/ scripts/ documentation/ docs-app/src`: outside `ops.py`, only `tests/support/replay_contract.py` and `tests/test_ops.py`. No `idempotent` in `src/vfs/mcp/`.
- `ops.py:169` reads `self.answers[0].severity`. Executed:

```
destroy idempotent [('trash_view', None, False), ('path', 'error', False)]
rmedge idempotent [('plain', 'warning', False)]
```

`destroy` is `idempotent` because its trash-view form is listed first; listing `path` first would make it `recognisable`.
- Spec 10 (`10-replay-table-and-occupant-records.md:7`, `:38`, `:80`): the table is the data-driven source of `IDEMPOTENT_OPS`; "Keep `REPLAY` private to `vfs.ops`"; "MCP `idempotentHint` wiring" is out of scope.

**Attempts to refute.**
- "It has a production role": `IDEMPOTENT_OPS` is pinned against `KEYED_OPS` (`WRITE_GATED_OPS - IDEMPOTENT_OPS <= KEYED_OPS`, `tests/test_ops.py:405`), and `KEYED_OPS` is production. The pin lives in a test; no `src/` code reads either name.
- Intent: spec 10 rules the table private and defers its reader. The review's quote "so the contract is machine-checked" is a paraphrase; the spec states no reason for keeping it in `src/`. The finding is a design disagreement with that ruling.
- Prior art (HTTP method idempotency read by retrying clients, Smithy `@idempotent` read by generated clients, MCP `ToolAnnotations.idempotentHint` read by clients): matches documented behaviour as known. Fair analogy.

**Verdict.** Confirmed, as a design disagreement with the spec 10 ruling. Confidence high.

**Corrections.** Spec 10 explicitly defers the production reader, which the review should cite as the ruling rather than "machine-checked".

**Direction.** Wiring `idempotentHint` from `IDEMPOTENT_OPS` is the cheaper, additive option and gives the table a reader. Moving the table to `tests/support/` keeps behaviour and moves the `KEYED_OPS` pin with it. A stored `shape` field is a one-line change per row.

**Severity.** Low.

## S-13 Five helpers measure a stored body, each returning its own positional tuple

**Claim as understood.** Body measurement is written five times with five return shapes; `_UNDECODABLE_TEXT` is defined twice; `topology.py:805` counts lines inline against "the one line-count law".

**What was checked.**
- Helpers: `versions._measure_raw` → `_RawMetrics`; `acceptance._measure_prepare` → `_PreparedBody`; `integrity._digested` → `_Digested`; `pairs._measure_body` → `BodyMetrics`; `writes._measure` → `BodyMetrics`. Five helpers, four types, all `NamedTuple` with named fields. `pairs._measure_body` and `writes._measure` are the same two-line body.
- `_UNDECODABLE_TEXT` at `integrity.py:64` and `write_checks.py:44`, same string; `acceptance.py:42` imports the private one from `integrity`.
- `topology.py:803-808` writes `text_lines[dest_id]`, consumed only at `versions.py:134` as `lines_added` for a replacing copy. Its rule is `count + (0 if endswith "\n" else 1)`, the byte spelling of `models.versioning.diff_line_count`, used in the same branch for `str` bodies at `:808`. `models.version.line_count` is `count + 1`, the law for the stored `lines` column. Different columns, different declared laws.
- `integrity.py` and `write_checks.py` compare hashes; neither compares a stored `lines` value.
- On `origin/dev`: `writes._measure`, `integrity._digested` and `integrity._UNDECODABLE_TEXT` exist already; `_measure_raw`, `_byte_line_count`, `_measure_prepare`, `pairs._measure_body` and the second `_UNDECODABLE_TEXT` are new.

**Attempts to refute.**
- "Five return shapes, positional": four types, all named. Partly wrong.
- "The inline count conflicts with the line-count law": refuted. It is the diff law for `lines_added`, restated in bytes; the duplicate it introduces is of `diff_line_count`, not of `line_count`.
- "A line-count disagreement between the mint and the read check would report a sound body as corrupt": refuted. The read check is hash-only.
- `_byte_line_count(raw)` against `line_count(raw.decode())`: equal for any valid UTF-8, since `\n` is one byte.

**Verdict.** Partly confirmed: the duplicate constant, the two identical wrappers and the repeated measurement logic are real; the line-count consequence and the "law" conflict are not. Confidence high.

**Corrections.** Four return types; `topology.py:805` restates `diff_line_count`; the read check never compares lines.

**Direction.** One owner of measurement beside `measure_text`/`measure_bytes`, with a bytes entry point for `diff_line_count`, is feasible and keeps behaviour. Cost: small.

**Severity.** Low.

## S-14 A kernel-cut slice learns whether it was verified by reading the error list

**Claim as understood.** `slice_rows` sets `range_verified` from the kinds of errors beside a row rather than from a fact the storage states, so a new "body not checked" error kind could make a slice report verified wrongly.

**What was checked.**
- `slicing.py:128-150`: `unverified_paths` holds error paths of kind `integrity` or non-retryable `unavailable`; a row is verified when it is a checked source and its path is absent from that set. `_normalize_engine_range` (`:183-198`) runs only on the engine path (`read_through`, `:113-115`), never after a kernel cut.
- `served_window` (`:123`) is an identity used as a count seam by `point_reads.py:295`, `:300` and `slicing.py`, and spied in `tests/storage/database/test_ranged_reads.py:389-465`; AGENTS.md requires counting operations, which justifies it.
- `classified` defaults `retryable=False` (`result_errors.py:602`), so the undecodable-rendering warning (`integrity.py:206`) counts as unverified; rendering rows are not checked sources anyway.
- Executed `s14_range_verified.py`: an `InMemoryStorage` with its `read_range` trait removed forces the kernel cut; the plain `InMemoryStorage` gives the engine cut. Files: clean, wrong recorded hash, no recorded hash, tampered stored body; 12 bytes and 150,001 bytes; each read singly and all eight in one batch; `verify=True` and `verify=False`; range `(0, 5)`. Kernel-cut results:

```
verify=True  single clean_s    kernel=(True, (True,), ())
verify=True  single tamper_s   kernel=(False, (), ('vfs.unavailable.integrity:error',))
verify=False single hashbad_b  kernel=(True, (False,), ('vfs.unavailable.integrity:warning',))
verify=False single clean_b    kernel=(True, (True,), ())
verify=False batch  clean_b    kernel=(True,)
verify=False batch  tamper_b   kernel=(False,)
verify=False batch  nohash_s   kernel=(False,)
```

Every clean row was hashed and reported `True`; every damaged, unhashed or salvaged row reported `False` or was refused; the mixed batch kept each row's own answer. The engine cut reports `False` for every row, and serves a five-byte window of a damaged body without a warning; spec 14 point 1 limits the exact verdict to windows that contain the whole source, so that is declared behaviour.

**Attempts to refute.** No probe produced a wrong `range_verified` on the kernel path, true or false. The finding is not a defect today; it is a fragility claim about the next error kind, which is accurate: nothing ties a new kind to this set.

**Verdict.** Confirmed as a design note; no defect. Confidence high.

**Corrections.** `_normalize_engine_range` repairs engine slices, not kernel cuts.

**Direction.** Carrying the verified fact on the row from the full read is feasible and keeps behaviour; it needs a row field or a side map from the storage's `BodyCheck`, which today reports only errors. Cost: small, but it touches the storage read contract for third-party backends.

Prior art (RFC 9530 `Content-Digest` covers the bytes sent, `Repr-Digest` the whole representation, and the server names which it sent): matches documented behaviour as known. Fair analogy.

**Severity.** Low.

## Findings the review missed, seen in passing

- **The diff form is dead stored data.** No production writer has produced a `version_diff` row on `dev` or HEAD, the read path refuses one, and `models.versioning.create_version`/`compute_diff` are reached only from the unused `Version.create`. Evidence is the search in S-8. This bears on S-8's direction: removing the form may be simpler than naming it.
- **`version_reads.py:100` has an unreachable disjunct.** `vrow["body_is_live"]` with `is_snapshot` false cannot occur: the model validator refuses it and every writer pairs the two. Evidence is the writer list in S-8. Harmless, and a symptom of the implied form.
