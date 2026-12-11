# Re-review of the fix commits on pull request 130

This record checks the seven commits `b48ffefd`, `b52f37e8`, `80b516ec`, `8b585cc2`, `98730bd0`, `67eef012` and `c12401fc` (`5461e6cc..c12401fc`: 68 files, 10,257 lines added, 8,635 removed; 26 files under `src/`, 32 under `tests/`, 5 under `crates/`) against [the fix record](2026-12-11-fixes-to-make-before-merge.md), fix by fix, and then looks for defects the commits themselves brought in. Read with them: the fix record in full, the diff of every changed file under `src/vfs/mcp`, `src/vfs/steps.py`, `src/vfs/base.py`, `src/vfs/params.py`, `src/vfs/cli.py`, `src/vfs/storage` and `crates/vfs-shell`, the changed documentation pages, and the tests named under each fix. Run: the local gate; nine new probes saved in [probes-re-review](../probes-re-review/); the earlier probes against the new head; the five held attack probes and the rights matrix on both trees, with the outputs compared; four reverts of a fix in a scratch copy of the head, each followed by the tests that should catch it; a count of tests and assertions per file on both trees; and line and branch coverage. The tree before the fixes was rebuilt from `git archive 5461e6cc` and run with the head's interpreter and extension, so that every "before and after" below is two executions and not a reading. Engine: every run was on SQLite or the in-memory storage; Postgres was not started, because no verdict below turns on engine behaviour (the one High finding is in the path mapping that runs before any storage is called). Not reached: Postgres; the Python 3.11, 3.12 and 3.14 legs; the docs site's browser tests (no browser is installed on this machine); the stdio transport as a separate live process; the merge of this branch with `dev`, which conflicts in 22 files and is outside this record. No CI has run on this head, so the local gate below is the only gate evidence there is.

Labels: EXECUTED means a command ran for this record and its output is quoted; READ means the cited file and line were read; INFERRED means reasoning. The worktree of the head is written WT; every probe runs as `cd WT && uv run --no-sync python <probe path>`; r06 takes `< /dev/null`, r11 takes an optional file to write its digests to, and r18 takes the path of the older tree.

## The local gate

| Command | Exit | Counts |
|---|---|---|
| `uv run --no-sync ruff check src/ tests/` | 0 | All checks passed |
| `uv run --no-sync ruff format --check src/ tests/` | 0 | 445 files already formatted |
| `uv run --no-sync ty check src/ tests/` | 0 | All checks passed |
| `uv run --no-sync pytest tests/lint -p no:cov` | 0 | 55 passed |
| `uv run --no-sync pytest` (whole suite, four workers, engine legs deselected) | 0 | 12,175 passed, 19 skipped, 24 warnings, 745.84 s |
| `uv run --no-sync pytest --tb=short --cov --cov-report=term-missing --cov-fail-under=100` (the coverage step of `scripts/ci.sh` and of the CI 3.13 leg) | 0 | 12,175 passed, 19 skipped, 727.85 s; 24,431 statements, 0 missed; "Required test coverage of 100% reached. Total coverage: 100.00%" |
| `uv run --no-sync pytest --cov --cov-branch --cov-fail-under=0` (whole suite with branches measured, for the coverage table only; no gate) | 0 | 12,175 passed, 19 skipped, 1,123.24 s; see the note on its line figure under "The tests after the split" |
| `cargo test -p vfs-shell` | **101** | 282 passed, **1 failed**: `tests/source_rules.rs::modules_form_a_strict_acyclic_dag`; cargo stopped at that target and ran no later one |
| `cargo test -p vfs-core` | 0 | 164 passed, 0 failed |
| `cargo clippy -p vfs-shell -p vfs-shell-wasm --all-targets -- -D warnings` | 0 | no warning |
| `cargo fmt -p vfs-shell -p vfs-shell-wasm --check` | 0 | no difference |
| `uv run --no-sync --only-group docs python scripts/docs_export.py --out <scratch>/api.json` | 0 | 132 names, 811 members |
| Docs site, in a scratch copy of the head (`git archive c12401fc`): `scripts/docs_export.py`, `bun install --frozen-lockfile`, `bun run build`, `bun run check`, `bun test ./tests/build.test.ts` | 0, 0, 0, 0, 0 | build wrote the site; svelte-check 968 files, 0 errors, 0 warnings; 23 build tests passed, 431 expectations |
| Docs site browser tests (`bun --bun playwright test`) | not run | no browser is installed; the rest of `scripts/docs.sh check` is the row above |

All rows EXECUTED. One check is red: `cargo test -p vfs-shell`. The failing assertion reads "module layer violations: machine/exec/command.rs (layer 2) imports crate::programs (layer 3)". The same test on the tree before the fixes passes, 8 of 8 (EXECUTED, in a separate checkout of `5461e6cc` with its own target directory). `scripts/ci.sh:64` and `.github/workflows/test.yml:44` both run `cargo test --release -p vfs-shell -p vfs-shell-wasm`, so the pull request's CI will be red on this test (READ). It is finding R3.

`git diff 5461e6cc c12401fc -- tests/lint pyproject.toml scripts .github` is empty (EXECUTED): no lint rule, allowlist, coverage setting or workflow changed. The "CI pins" in the message of `b52f37e8` are three test edits and no gate change (READ): `tests/shell/test_lines.py:256` now expects `BUDGETS | {"lines", "deadline_ms"} == HOST_BUDGETS` where it expected `BUDGETS | {"lines"}`; a new `test_mcp_main_module_imports_main_serve`; and the kind-table tests in `tests/test_params.py`. The old assertion in `test_lines.py` fails on the tree before the fixes (EXECUTED: 1 failed), so that pin was red before and was changed to match the source; the source it compares was not changed by these commits. It loosens nothing.

## Each fix

### F1. Remove MCP resources and the private bounded read: MADE

- Code: `src/vfs/mcp/` holds `__init__.py`, `__main__.py`, `adapter.py`, `auth.py`, `cli.py`, `schemas.py` and `serve.py` and no `resources.py` or `uri.py` (EXECUTED, directory listing). The one server builder, `src/vfs/mcp/serve.py:725-793`, registers tool handlers only (READ). No hit in `src/`, `tests/`, `documentation/` or `docs/` for `read_bounded`, `SupportsReadBounded`, `LINK_BUDGET`, `vfs_uri`, `mcp.uri`, `mcp.resources` or `on_read_resource` (EXECUTED, grep).
- Probe: [r01](../probes-re-review/r01_served_surface_has_no_resources_and_no_links.py) drives the public builder with the MCP SDK client on `/mcp` and `/mcp/verbs`, then with raw JSON-RPC at three revisions. Decisive output (EXECUTED, 0 broken): `capabilities.resources=None` on both endpoints; `resources/list`, `resources/templates/list` and `resources/read` each "refused code=-32601 message='Method not found'"; `/big.png` (over 1 MiB) and `/clip.mp4` leave as `blocks=['TextContent'] placeholder=True link_blocks=0`; `/small.png` leaves as `['TextContent', 'ImageContent']`; a file in a policy-closed folder is not returned by `cli cat` or by `read`.
- The earlier probes `c1` and `s1` no longer run: they import names that are gone (EXECUTED). r01 is the same attack against the new code.
- Before and after (EXECUTED): the held HTTP probe prints the same lines on both trees except five `resources/read` lines, which returned bodies or "resource not found" before and return `-32601` now.
- Test first: `tests/mcp/test_serve.py:813`, `:857`, `:1127` and `:1596` assert code `-32601` for each resource method on both HTTP endpoints, on stdio, and with attestation metadata; `tests/mcp/test_adapter.py:1379`, `:1451` and `:1471` assert no `ResourceLink` block (READ). They cannot pass on the tree before the fixes, which answered those methods (INFERRED from the executed difference above).
- Documents: `documentation/how-to/expose-over-mcp.md` now says "Both endpoints serve tools only (never MCP resources)" and "placeholder only when over budget" (READ).

### F2. A trash address shows a policy the original path: MADE WITH A GAP

- Code: `src/vfs/steps.py:772-784` (`_with_trash_originals`) and `:833-835` (`_paths_of`); `src/vfs/paths.py:808-833` (READ).
- Probe: [r02](../probes-re-review/r02_trash_address_and_folder_policies.py), 36 cases (EXECUTED): 30 hold, 6 are broken. On the root mount every case holds: policies typed `ReadStep`, `StatStep`, `RestoreStep`, `DestroyStep`, `Mutation` and `Step` refuse `read`, `stat`, `restore` and `destroy` of `/.vfs/trash/contracts/old.md` with `vfs.permission_denied.policy`; so do `ls`, `tree`, `glob` and `grep` beneath `/.vfs/trash/contracts`, the batch forms, nested folders and the non-canonical spelling `//.vfs/trash/./contracts/old.md`; `ls /.vfs/trash` and the retention `destroy()` are not refused. The earlier probe `c2` prints "C2 not reproduced" (EXECUTED).
- Gap, finding R1: on a mount that is not the root mount the fix does nothing. `F2 BROKEN: second mount, ReadStep policy, read /work/.vfs/trash/contracts/old.md: success=True errors=[]`, and the same for `stat`, `restore` and `destroy`, while the plain path is refused (`F2 HOLDS : second mount, control: ReadStep policy, read /work/contracts/live.md (plain path): success=False errors=['vfs.permission_denied.policy']`) (EXECUTED). The cause is at `steps.py:777`: `strip_trash_head(str(p))` is applied to the router's global path, and only a path that begins `/.vfs/trash` strips (READ).
- Test first: with `_paths_of` reverted in a scratch copy of the head, 5 tests fail: `test_trash_restore_shows_policy_the_original_path`, `test_trash_read_...`, `test_trash_stat_...`, `test_trash_destroy_...` and `tests/test_steps.py::test_paths_and_subtree_of_each_verb` (EXECUTED). The tests at `tests/base/test_policies.py:1574-1650` use one mount, which is why the gap passes them (READ).
- Documents: `documentation/reference/python-api/policies.md:27` and `steps.md:5` each gained the sentence (READ).
- A fact for the decision, not a finding (EXECUTED, under a `Step` policy that denies `touches("/contracts")`): `ls /` and `tree /` are refused, while `ls /.vfs/trash`, `tree /.vfs/trash`, `glob` beneath `/.vfs/trash` and the shell's `find /.vfs/trash` succeed and list `/.vfs/trash/contracts/old.md`. This is what decision 4 states ("a folder policy does not refuse a listing of the trash"); the listing shows the names of deleted files in the closed folder, never a body.

### F3. `_Admitted` names its fields for what they hold: MADE

- Code: `src/vfs/base.py:272-277` holds `answer`, `kept` and `settled`, with both cases in the docstring; the call sites read `admitted.settled` at `:2517`, `:2982`, `:3142` and `:3239` (READ). `ty` is at zero (EXECUTED).
- Residue, Low: `_merge_slots` receives `admitted.settled` in a parameter still named `proof_refusals`, and its docstring says "proof refusals" (`base.py:3726-3728`), so the name the fix retired is still what the next function calls a list that can hold a stored replay (READ). It is in R6.

### F4. A parameter kind nobody listed is refused: MADE WITH A GAP

- Code: `src/vfs/params.py` (`_VALUE_CHECKERS`, `_require_all_param_kinds`), `src/vfs/mcp/schemas.py:566-588` and `:859-880` (`_KIND_SCHEMAS`, `_KIND_PARSERS`) (READ).
- Probe: [r04_r05](../probes-re-review/r04_r05_kind_tables_and_one_base64_decoder.py) (EXECUTED): each of the three tables has 19 of 19 members of `ParamKind`; a kind outside the tables gives `ValueError: unsupported parameter kind 'mystery_kind'` from `_check_value`, `_kind_schema` and `_parse_param`; kind `authority`, the case both validations executed, is "withheld from the wire" and is not given the edges entry; the import-time check raises for a table with `edges` removed.
- Gap, Low, in R5: the record's change says "every ladder that remains ends in `assert_never`". One ladder remains, `_convert_field` at `src/vfs/steps.py:845-869`, and it ends in `return raw`. `F4 BROKEN: steps._convert_field on a kind outside its ladder raises: returned ['raw', 'value']` (EXECUTED). No wire input reaches it with an unlisted kind today, because the three tables refuse first (INFERRED).
- Test first: `tests/test_params.py:55-70` and `tests/mcp/test_schemas.py:734-770` assert table keys equal `get_args(ParamKind)` and that an unlisted kind raises (READ); the probe repeats both (EXECUTED).

### F5. One strict base64 decoder: MADE

- Code: `src/vfs/mcp/adapter.py:1466-1492` (`_decode_strict_base64`, alphabet and byte ceiling as arguments); `src/vfs/mcp/schemas.py:601-607` calls it for tool arguments; `adapter.py:1495-1513` calls it for inbound media (READ).
- Probe: [r04_r05](../probes-re-review/r04_r05_kind_tables_and_one_base64_decoder.py) (EXECUTED): `'QR=='`, `'QUJ='`, `'QQ'`, `'QQ='`, white space, `'===='`, URL-safe characters, a full-width `=` and an Arabic-Indic digit are refused on both paths; each canonical form is accepted on both; 10,096 padded final groups are accepted exactly when the standard library re-encodes them to themselves, with 0 disagreements; 2,000 random round trips hold; the inbound ceilings hold at the bound and refuse one byte over.
- Departure from the test-first sentence: the record asks for "the same error kind" on both paths. The kinds differ: `tool argument: refused vfs.invalid; inbound media: refused vfs.internal` (EXECUTED). The first is a caller's argument and the second is a warning about a peer's block; the inbound kind is what the tree before the fixes gave (EXECUTED on both trees: `'QR==' ... kinds: ['vfs.internal'] ['Internal error: block 0: non-canonical base64 padding bits']`). The change itself, one decoder with canonical padding bits required, is made.
- Test first: with the canonical-bits check removed in a scratch copy, 6 tests fail, among them `test_call_args_refuses_non_canonical_base64[single]`, `[batch]` and `test_inbound_media_refuses_non_canonical_base64` (EXECUTED).
- Low, in R6: `schemas.py:38` imports the private name `_decode_strict_base64` from `adapter.py` (READ).

### F6. The serving settings are values that check themselves: MADE WITH A GAP

- Code: `src/vfs/mcp/serve.py:125-187` (`StdioTransport`, `HttpTransport`, frozen, validated in `__post_init__`), `:190-203` (`http_app`), `:206-268` (`serve`), `:324-370` (`_resolve_transport`); `src/vfs/cli.py:54` (`_POSTURE_CHOICES = RUNGS`), `:450` (the one lazy import of `vfs.mcp`), `:403-412` (READ).
- Probe: [r06](../probes-re-review/r06_public_builder_and_transport_values.py), 36 cases (EXECUTED): 34 hold. The open-mount refusal has one message from `http_app`, from `serve("http")` and from `serve(HttpTransport(...))`, for a default-open root, a nested open folder and an open second mount; 18 unlawful constructions raise at construction, and `dataclasses.replace` validates again; `import vfs.cli` and `vfs --version` load no `vfs.mcp` module; `vfs serve --leeway 301` exits 78 with "a token verifier needs a finite leeway between 0 and 300 seconds", and nine keys exits 78 with "needs between 1 and 8 public_keys". The application `http_app` returns answers 401, 404 or 405 and no body to every request without a valid token, over 6 paths, 3 methods and 4 credentials (EXECUTED, a scratch script).
- Gap, finding R2: `serve()` given a transport value ignores every other keyword without an error. `F6 BROKEN: serve(HttpTransport(...), tools={'read'}) narrows the served tools: /mcp lists ['cli'], /mcp/verbs lists 21 tools: the keyword is silently ignored` and `F6 BROKEN: serve(HttpTransport, authority=...): NO ERROR (served until cancelled)` (EXECUTED).
- Made differently, and soundly: the record asks that an over-limit leeway exit "with the usage code". It exits 78, the configuration code, as the tree before the fixes did (EXECUTED on both trees), and the record also says "Behaviour changes: no". The test `tests/test_cli.py:713-735` pins 78 with the verifier's message (READ). One message did change: a verifier refusal that is not about a key file now prints the verifier's own sentence where it printed "invalid JWT verifier key configuration" (`cli.py:412`, READ); the verifier's sentences are fixed strings that hold no key bytes (`src/vfs/mcp/auth.py:153-283`, READ).
- Test first: with the open-posture check removed from `http_app` in a scratch copy, `test_http_app_refuses_open_mount_by_default` fails and 136 pass (EXECUTED).
- Low, in R6: `http_app`, `HttpTransport` and `StdioTransport` appear on no page under `documentation/` or `docs/`; the how-to still shows only the string form (EXECUTED, grep).

### F7. One server builder: MADE

- Code: `src/vfs/mcp/serve.py:725-793`, one `_build_server` with one `resolve_authority` closure, used for both surfaces (READ). The served-surface tests and r01, r06 and r08 drive both endpoints through it (EXECUTED).

### F8. The output schema is derived from the answer models: MADE

- Code: `src/vfs/mcp/schemas.py:128-234` builds the schema from `ANSWERS` and `ROW_TYPES` (READ). The advertised text changed, as the record allows: 409 flattened schema lines before, 226 now (EXECUTED).
- Probe: [r08](../probes-re-review/r08_real_answers_against_the_derived_output_schema.py) (EXECUTED, 69 lines hold, 0 broken): all 22 tools were called through the served application, 67 calls, and every `structuredContent` validates against the tool's own listed `outputSchema` with 0 faults (17 tools both succeeded and were refused; `glob`, `rmedge`, `grants` and `revoke` only succeeded and `traverse` was only refused, and its successful answer is in the next part); 33 answers covering all ten answer classes, projected under five budget sets with and without paging, 330 cases, validate with 0 faults; the schema refuses seven wrong payloads (`success` as a string, bytes in a row's `data`, a row with no path, `exit_code` 256 and three more), so the validation is not empty; a field added to an answer class and to a row class appears in a rebuilt schema.
- Test first: `tests/mcp/test_schemas.py:371-386` builds a model with a changed field and asserts the schema follows (READ); the tree before the fixes had ten hand-written mirror models and no builder to call (READ).
- Low, in R6: the six private builders sit above the module's public functions, and the module has two internal banners (`schemas.py:133-198`, `:366`, `:591`) (EXECUTED, an `ast` layout script).

### F9. `admits` and `lookup_replay` take typed arguments: MADE

- Code: `src/vfs/storage/calls.py` (16 call classes, `changing_call`, `keyed_call`), `src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/judgements.py:628` and `backend.py:1806` (`match` ending in `assert_never`), `backend.py:1327` (`_keyed_payload`) (READ). No `**Any` and no `inspect` binding remains on the two methods (READ).
- Probe: [r09](../probes-re-review/r09_typed_calls_agree_with_the_verbs.py) (EXECUTED, 0 broken): the tables cover 16 of 16 changing verbs and 11 of 11 keyed verbs; each call class's fields and defaults equal the signature of the storage verb and of its judge; through the router, each keyed verb called with defaults omitted and then written out under one request key answers `vfs.replayed`; a changed body under a used key answers `vfs.invalid`.
- Before and after (EXECUTED): the rights matrix prints 1,590 lines on each tree and the two files are identical, with and without a registered policy.
- A change the record did not list: `storage.admits("read", ...)` returned a refusal of kind `vfs.invalid`; a non-changing verb now cannot be written as a call, and `changing_call("read", ...)` raises `ValueError` (`tests/support/grants_contract.py`, READ). The router builds a call only for a changing verb (READ), so no served caller reaches it (INFERRED).
- Test first: the new assertions are in `tests/support/replay_contract.py:528-590`. They hold, but one of them, `assert write_call == write_call_explicit`, compares two equal dataclass values and cannot fail, and no test pins that a call class's defaults equal its verb's. With `DeleteCall.cascade` flipped to `False` in a scratch copy, 2,948 tests pass and 0 fail (EXECUTED). It is R4.

### F10. The trash verbs always take their judge: MADE

- Code: `src/vfs/storage/backends/database/trash.py:405` and `:523`, `judge` is a required parameter of `restore_rows` and `destroy_rows` and returns refusals and a plan; the branch without a judge is gone (READ). The whole suite passes (EXECUTED).

### F11. One projection skeleton and one byte ledger: MADE DIFFERENTLY, soundly

- Code: `src/vfs/mcp/adapter.py:343` (`_ByteLedger`, with `admit`), `:359` (`_BlockAcceptor`, the one body the three `accept` closures shared), `:515`, `:621`, `:734`, `:795`, `:860` (the five projections, each with a docstring) (READ). The record asked for one projection function; the commits keep five and give them one shared acceptor and one ledger. The duplication the finding named is gone: `nonlocal` appears 0 times in the module, 4 before (EXECUTED).
- Check that no bound moved: [r11](../probes-re-review/r11_wire_budgets_forward_and_roundtrip.py), a re-creation of the held budget probe for a tree with no link budget (EXECUTED): `F11-F16 HOLDS: 7140 forward cases over 34 budget sets, 5 revisions, 21 answers: 0 kinds of reply over a declared bound`. The two classes the earlier record refuted are still there in the same counts on both trees (a text budget under the cut marker's own length, and an errors-only `Outcome` the inverse reads back as empty rows).
- One cut did move, by one row, and the cause is F1, not this fix (EXECUTED): of 15,708 digest lines compared between the trees, 765 differ. 756 are binary rows, where the tree before the fixes, with its link budget at 0, added a `links` count to the warning (`{"vfs.elided": {"links": 2}}`) that no longer exists; with that count taken out, 48 binary replies dumped from both trees are identical. 9 are three `ls` cases at `payload_bytes=20000`, each with its two inverse readings: 43 rows and 19,966 bytes now, 42 rows and 19,508 bytes before, both inside the bound. With the `links` entry taken out of the old tree's warning reserve, the old tree prints the new tree's `ls` output exactly.

### F12. The inverse half is cut into named parts: MADE WITH A GAP

- Code: `adapter.py:1993-2112` (one function per foreign block type: text, media, resource, resource link, unknown, and a dispatcher), `:1495` (`_decode_budgeted_media`, used by both halves), `:1741` and `:2115` (the two entry functions, each with a docstring) (READ). `_from_foreign_reply` is 108 lines where it was 264 (EXECUTED, an `ast` script).
- Gap, Low, in R6: `_from_native_reply` is 159 lines with about 41 decision points, where it was 184 with about 51; the native half was not cut by block type (EXECUTED). The six new block functions have no docstring, which the record did not ask for (EXECUTED).
- Behaviour: the held inverse probe prints the same lines on both trees (EXECUTED).

### F13. Records are named, not indexed: MADE

- Code: `src/vfs/results/envelope.py:913` (`ExcessTierCount` with `errors` and `groups`), `adapter.py:409-460` (seven named tuples for media and block results) (READ). No `excess[tier][0]` or `[1]` remains (EXECUTED, grep). Two private helpers still return a two-element tuple with the order stated in the docstring (`adapter.py:470`, `:1013`) (READ).

### F14. `_fitted_wire` holds its state in one object: MADE

- Code: `src/vfs/results/render.py:501` (`_WireFitter`, slots for the counters, the closures as methods), `:692` (`_fitted_wire`, 26 lines) (READ). `nonlocal` appears 0 times in the module, 3 before; the `id()`-keyed edge index at `:1290-1321` is unchanged, as the record requires (EXECUTED, grep).

### F15. One fact is stated once across the MCP modules: MADE

- Code: `adapter.py:166` (`WireBudgets.media_enabled`, read at five places), `src/vfs/ops.py:104-107` (`ListingOp`, `LISTING_OPS`, imported by `cursor.py`, `adapter.py` and `serve.py`), `serve.py:464-777` (`mcp_types.INVALID_PARAMS`), `serve.py:93` and `adapter.py:292-294` (the `dev.vfs/*` keys as constants) (READ). No bare JSON-RPC code remains outside docstrings (EXECUTED, grep).

### F16. Every reserve is named and explained: MADE

- Code: `adapter.py:302-316`: `_EXCESS_RESERVE = 850` says what it holds back and how the number is reached ("up to three folded severity excess summaries ... ~280 compact JSON bytes each"), the bare `- 128` is `_RUN_STREAM_JSON_RESERVE`, the bare `- 16` is `_EMBEDDING_FIELD_RESERVE`, and literal lengths are `len('""')` and `len(",:")`; each comment is two lines (READ). The values are the same as before (EXECUTED, grep of both trees).

### F17. Public functions lead and private functions trail: MADE

- Code (EXECUTED, an `ast` layout script on both trees): `src/vfs/results/envelope.py` had 3 public functions under its internal banner and has 0; `src/vfs/base.py` had 3 private functions above the class and has 0; `backend.py` had 11 and has 0. The new slip in `schemas.py` is under F8.

### F18. A test pins one behaviour: MADE WITH A GAP

- See "The tests after the split". Of the tests this pull request adds over its merge base with `dev`, 74 of 197 held `_and_` in their name and 28 were over 100 lines; at the head 14 of 611 hold `_and_` and 2 are over 100 lines (EXECUTED, an `ast` script over `4cfbc4a2`, `5461e6cc` and the head). In the twelve files the split rewrote (`tests/mcp/test_*.py`, `tests/test_cli.py`, `tests/test_url.py`, `tests/base/test_policies.py`, `tests/embedding/test_spec.py`) no name holds `_and_`, the longest test is 79 lines where it was 351, and line coverage of the modules is 100% (EXECUTED).
- Gap, Low, in R7: the two that remain over 100 lines are in the shared contract classes, which the split did not reach. `tests/support/replay_contract.py:469`, `test_lookup_replay_matches_verb_on_hit_miss_mismatch_and_revoke`, has six numbered parts and grew from 120 to 143 lines in the fix commits; `tests/support/grants_contract.py:1587`, `test_admits_agrees_with_each_verb_on_rights`, is 340 lines (READ).

### F19. In the Rust shell, one name means one thing: MADE WITH A GAP

- Code: `crates/vfs-shell/src/machine/shell.rs:387` (`ExecFrame.terminal_capture`, a second field), `programs/mod.rs:65`, `:119` and `:173-177` (a flag the program declares, `captures_terminal`), `:270-289` (one cleanup on the error path in `copy_terminal_file`'s caller), `machine/exec/command.rs:512-521` (READ). The generic executor no longer names `cat` (READ).
- Gap, finding R3: `command.rs:515` reads the flag by calling `crate::programs::captures_terminal`, an import from layer 3 into layer 2, and the crate's own rule test fails: `cargo test -p vfs-shell` exits 101 (EXECUTED). The record's gate for this fix names "the shell crates' own tests".
- Behaviour: the Python shell tests pass in the whole suite, and `clippy` at `-D warnings` and `fmt --check` are clean (EXECUTED).

## What the removals left behind

- Decision 2, the served surface (EXECUTED, [r01](../probes-re-review/r01_served_surface_has_no_resources_and_no_links.py), 0 broken): on `/mcp` and on `/mcp/verbs`, through the SDK client, `initialize` advertises `capabilities.resources=None`; `resources/list`, `resources/templates/list`, `resources/read` and `resources/subscribe` are refused with `-32601 Method not found`; raw JSON-RPC at revisions `2025-11-25` and `2025-06-18` is refused the same way and at `2026-07-28` with `-32602`. The stateless-path probe shows no `resources` key in the discover answer (EXECUTED).
- Decision 3, links (EXECUTED): a PNG over 1 MiB and an MP4 leave as one text block holding the placeholder, with no link block, on both endpoints; a small PNG leaves as text and one image block; 7,140 forward cases in r11 carry no `resource_link` block.
- The inverse adapter still reads link blocks, as decision 3 requires: `adapter.py:2072-2083` (`_decode_foreign_resource_link_block`) and `:2219` (the `links` record in extras) (READ); the held inverse probe prints the same lines on both trees (EXECUTED).
- Grep of the whole tree at the head (EXECUTED): `ResourceLink` appears in `src/` only at `adapter.py:1525`, in the inverse half, and in tests that assert its absence; `resource_link` only in the inverse decoders and their tests; `vfs:///` only in test fixtures for inverse and refusal tests; nothing in `documentation/`, `docs/` or `README.md`. The docs export holds none of `read_bounded`, `ResourceLink`, `resource_link` or `LINK_BUDGET` (EXECUTED).
- Left behind, Low, in R6: twelve `spec.md` files under `agents/` still describe served resources, links or `read_bounded` (26 lines in the serve spec alone), and the attestation spec at lines 112-113 cites two tests by names the split removed (EXECUTED, `git grep`). These are working documents and no gate reads them.

## New findings, most severe first

### R1. On a mount that is not the root mount, a trash address still passes a folder policy and returns the file's body

- Kind: security. Severity: High (a policy check is bypassed under a realistic condition, and the fix the record requires is not made for this case).
- Place: `src/vfs/steps.py:772-784`, at `:777` `orig = strip_trash_head(str(p))`.
- Contract broken: decision 4 of the fix record, "a check is made on the name a thing really has, and an alias must not pass a check its target fails", and `documentation/reference/python-api/policies.md:27`, "A step on a trash address (`/.vfs/trash/...`) touches the original path as well". The address is a declared one: `documentation/reference/glossary.md:306`, "for a mount at `/m` it is at `/m/.vfs/trash`".
- Probe: [r02b](../probes-re-review/r02b_non_root_mount_trash_body_through_the_shell_line.py) and the second-mount cases of [r02](../probes-re-review/r02_trash_address_and_folder_policies.py); `cd WT && uv run --no-sync python <path>`.
- Output (EXECUTED): `F2 HOLDS : cli 'cat /work/contracts/live.md' (plain path, control): exit=1 stdout='' stderr='cat: /work/contracts/live.md: Permission denied\n'`; `F2 BROKEN: cli 'cat /work/.vfs/trash/contracts/old.md': exit=0 stdout='SECRET old.md\n' stderr=''`; `F2 BROKEN: read /work/.vfs/trash/contracts/old.md: success=True kinds=[] content=['SECRET old.md\n']`; `F2 BROKEN: restore /work/.vfs/trash/contracts/old.md: success=True kinds=[]`; `F2 BROKEN: the step a policy is shown for /work/.vfs/trash/contracts/old.md holds the original path: paths=('/work/.vfs/trash/contracts/old.md',)`, beside the root-mount control `paths=('/.vfs/trash/contracts/old.md', '/contracts/old.md')`.
- Who can trigger it: any named caller with rights on the mount, through `read`, `stat`, `restore` or `destroy`, or through one shell line, which is the `cli` tool that `/mcp` serves; the condition is a router with a mount at any path other than `/` and a policy written on a folder of that mount.
- Refutation tried: the address is documented, so it is not an accident of parsing; rights still bind (only the policy is passed, as in the original C2); the system actor is shown to no policy and was not the caller; a look-alike live path in the root mount, `/a/.vfs/trash/contracts/x.md`, is an ordinary writable path and is not a trash address (EXECUTED), so the fix cannot be a search for the string anywhere in a path.
- Proposed fix: map the address where the mount is known. For each path, find its mount, strip the trash head from the mount-local path, and add the mount prefix back to the original; a test with a second mount for `read`, `stat`, `restore` and `destroy`, and one showing the look-alike live path adds nothing.

### R2. `serve()` given a transport value ignores every other setting without an error

- Kind: correctness. Severity: Medium (a declared contract broken on a reachable input).
- Place: `src/vfs/mcp/serve.py:337-338`, `if isinstance(transport, (StdioTransport, HttpTransport)): return transport`.
- Contract broken: the docstring of `serve`, `serve.py:223-225`, "Validates all settings and inspects every mounted storage", and the fix record's F6, transport values "that refuse an unlawful combination".
- Probe: [r06](../probes-re-review/r06_public_builder_and_transport_values.py); run with `< /dev/null`.
- Output (EXECUTED): `F6 BROKEN: serve(HttpTransport(...), tools={'read'}) narrows the served tools: /mcp lists ['cli'], /mcp/verbs lists 21 tools: the keyword is silently ignored`; `F6 BROKEN: serve(HttpTransport, authority=...): NO ERROR (served until cancelled)`.
- Who can trigger it: a host that moves to the new values and keeps one of the old keywords. The case that widens what is served is `tools=`: the host asked for one verb and 21 are served, each still under the caller's rights and the policies. The same line ignores `authority`, `allow_open`, `allow_anonymous`, `host`, `port`, `actor_for_client` and `budgets` (READ).
- Refutation tried: the string form with a contradicting keyword does raise (EXECUTED, 34 holding cases include them), so silence is not the declared behaviour; nothing in the docstring says a value wins.
- Proposed fix: when `transport` is a value, raise `ValueError` if any other keyword differs from its default, and test each keyword.

### R3. `cargo test -p vfs-shell` is red: the executor imports the programs layer

- Kind: gate. Severity: Medium (a red gate).
- Place: `crates/vfs-shell/src/machine/exec/command.rs:515`; the rule is `crates/vfs-shell/tests/source_rules.rs:153-162` and `:211`.
- Contract broken: the rule's own text, "dependencies must strictly point downward", with `machine` at layer 2 and `programs` at layer 3; and the fix record's gate for F19, "the shell crates' own tests".
- Command: `cd WT && cargo test -p vfs-shell`.
- Output (EXECUTED): `test modules_form_a_strict_acyclic_dag ... FAILED`, "module layer violations: machine/exec/command.rs (layer 2) imports crate::programs (layer 3)", `test result: FAILED. 7 passed; 1 failed`. On `5461e6cc`: `test result: ok. 8 passed; 0 failed`.
- Who is affected: the pull request's CI and `scripts/ci.sh`, which run the same crate's tests.
- Proposed fix: keep the flag where layer 2 can read it without importing layer 3. Let the `programs` side set `sh.exec.terminal_capture` from `ProgramDef.terminal_capture` when it starts a program, or have the caller in a higher layer pass the flag down, and leave `command.rs` with the "last stage" fact alone.

### R4. No test pins that a typed call's defaults equal its verb's defaults

- Kind: test. Severity: Low.
- Place: `tests/support/replay_contract.py:528-534` and `:581-590`; `src/vfs/storage/calls.py:79`.
- Contract: the fix record's F9, "the `_keyed_*` functions fill omitted defaults ... and replay matching depends on both", and its test, "the replay digest of a call with omitted defaults equals the digest of the same call with the defaults written out".
- Check (EXECUTED): with `DeleteCall.cascade` changed from `True` to `False` in a scratch copy of the head, `tests/storage/test_conformance.py`, `tests/storage/database/test_replays.py`, `tests/storage/test_protocol.py` and `tests/base` give 2,948 passed, 0 failed. `assert write_call == write_call_explicit` compares two equal values of one dataclass.
- Consequence: the defaults agree today ([r09](../probes-re-review/r09_typed_calls_agree_with_the_verbs.py) compares every field and default with the verb's signature, EXECUTED). If one drifts, a caller of the storage protocol that builds a call with a default omitted misses a stored replay, and nothing goes red. The router always writes every field out (READ), so a served caller is not affected.
- Proposed fix: one parametrised test over the 16 call classes that compares fields and defaults with the storage verb's signature, as r09 does.

### R5. The one kind ladder that remains ends in identity, not in `assert_never`

- Kind: correctness. Severity: Low.
- Place: `src/vfs/steps.py:845-869`, last line `return raw`.
- Contract: the fix record's F4, "every ladder that remains ends in `assert_never`".
- Probe and output (EXECUTED): [r04_r05](../probes-re-review/r04_r05_kind_tables_and_one_base64_decoder.py), `F4 BROKEN: steps._convert_field on a kind outside its ladder raises: returned ['raw', 'value']`.
- Consequence: a kind added to `ParamKind` and to the three tables, and not to this ladder, reaches a policy's step unconverted, for instance a path left as a string; nothing refuses it.
- Proposed fix: list the kinds that convert by identity and end the ladder in `assert_never`, or make it a fourth table under `_require_all_param_kinds`.

### R6. Small residues of the fixes in the source and the documents

- Kind: style. Severity: Low. Each is READ or EXECUTED above.
- `src/vfs/base.py:3726-3728`: `_merge_slots` still calls the settled slots `proof_refusals` in its parameter and docstring.
- `src/vfs/mcp/adapter.py:1741`: `_from_native_reply` is 159 lines with about 41 decision points.
- `src/vfs/mcp/schemas.py:133-198`: six private functions above the public ones, and two internal banners, against the file-organization rule; `schemas.py:38` imports a private name from `adapter.py`.
- `http_app`, `HttpTransport` and `StdioTransport` are public in `vfs.mcp.__all__` and appear on no documentation page.
- Twelve specs under `agents/` still describe resources and links, and one cites two test names the split removed.

### R7. Two multi-part tests remain in the shared contract classes

- Kind: test. Severity: Low.
- Place: `tests/support/replay_contract.py:469-611` (six numbered parts, 143 lines, 23 of them added by the fix commits) and `tests/support/grants_contract.py:1587` (340 lines).
- Contract: the fix record's F18, "each numbered part becomes a test named for its behaviour".
- Check (EXECUTED): the `ast` count above; both names are among the 611 tests the pull request adds over its merge base.
- Consequence: a failure in part 3 hides parts 4 to 6, which is the cost the fix set out to remove.
- Proposed fix: one test per numbered part, with the seeded storage as a fixture.

## The tests after the split

Counts, from [r18](../probes-re-review/r18_count_tests_and_asserts_between_two_trees.py) run on both trees and from `pytest --collect-only` (EXECUTED):

| File | Test functions | Collected items | `assert` statements | `pytest.raises` blocks | Names with `_and_` | Longest test, lines |
|---|---|---|---|---|---|---|
| `tests/mcp/test_serve.py` | 10 to 82 | 10 to 137 | 195 to 219 | 28 to 20 | 6 to 0 | 339 to 79 |
| `tests/mcp/test_adapter.py` | 38 to 105 | 38 to 191 | 261 to 252 | 17 to 6 | 17 to 0 | 131 to 26 |
| `tests/mcp/test_inverse.py` | 7 to 58 | 7 to 109 | 143 to 149 | 5 to 1 | 5 to 0 | 238 to 52 |
| `tests/mcp/test_schemas.py` | 8 to 61 | 75 to 438 | 77 to 106 | 9 to 11 | 6 to 0 | 124 to 17 |
| `tests/mcp/test_auth.py` | 16 to 30 | 108 to 151 | 70 to 65 | 3 to 4 | 3 to 0 | 90 to 21 |
| `tests/mcp/test_cli.py` | 6 to 14 | 6 to 78 | 51 to 48 | 2 to 2 | 2 to 0 | 100 to 28 |
| `tests/mcp/test_tools.py` | 1 to 14 | 1 to 16 | 35 to 41 | 0 to 0 | 1 to 0 | 170 to 16 |
| `tests/mcp/test_wire.py` | 4 to 24 | 4 to 51 | 110 to 117 | 1 to 1 | 2 to 0 | 162 to 39 |
| `tests/mcp/test_resources.py` | 2 to removed | 2 to 0 | 46 to 0 | 16 to 0 | 2 to 0 | 180 to 0 |
| `tests/mcp/test_uri.py` | 3 to removed | 57 to 0 | 18 to 0 | 3 to 0 | 2 to 0 | 48 to 0 |
| `tests/test_cli.py` | 4 to 48 | 4 to 82 | 105 to 111 | 0 to 0 | 3 to 0 | 351 to 39 |
| `tests/test_url.py` | 1 to 16 | 1 to 23 | 21 to 24 | 12 to 9 | 1 to 0 | 130 to 20 |
| `tests/base/test_policies.py` | 35 to 57 | 35 to 76 | 250 to 255 | 1 to 1 | 10 to 0 | 138 to 63 |
| `tests/embedding/test_spec.py` | 2 to 6 | 7 to 24 | 4 to 4 | 5 to 4 | 2 to 0 | 51 to 14 |
| `tests/shell/test_host.py` | 90 to 102 | 408 to 422 | 277 to 275 | 9 to 9 | 14 to 14 | 168 to 35 |
| `tests/test_authority.py` | 53 to 63 | 141 to 173 | 134 to 136 | 23 to 23 | 9 to 8 | 70 to 55 |
| `tests/storage/database/test_reads.py` | 98 to 97 | 110 to 109 | 324 to 300 | 4 to 4 | 17 to 16 | 118 to 45 |
| `tests/support/grants_contract.py` | 103 to 103 | not collected alone | 568 to 564 | 3 to 4 | 14 to 14 | 340 to 340 |
| All of `tests/` | 5,639 to 6,045 | 12,175 passed at the head | 18,522 to 18,506 | 831 to 794 | 946 to 881 | |

- Across `tests/` the count of `assert` statements falls by 16. The two files F1 removes held 64, so the files that remain gained 48. The collected items in the files above rise from 1,220 to 2,293, because 120 new parametrised tables run one assertion over many rows (EXECUTED).
- Six files that kept their name hold fewer `assert` statements. Each was read (READ): `test_adapter.py` replaced eleven `pytest.raises` blocks and their neighbours with tables (the budget-validation cases at `test_adapter.py:702-751`); in `test_auth.py`, `mcp/test_cli.py` and `test_host.py` each assertion that left has a successor under a fixture's name (the counted key checks at `test_auth.py:320-552`, the surrogate cases at `mcp/test_cli.py:151` and `:302`, `cap.row is None` at `test_host.py:1743-1783`); `test_reads.py` lost only the `read_bounded` tests, which F1 removes; `grants_contract.py` lost the four assertions on `admits("read", ...)`, which F9 replaced with one `pytest.raises` on `changing_call`.
- Traced sample (EXECUTED, a script that takes every distinctive string and error kind an old test uses and finds the new tests that use it; then READ where a string was not found). Of 275 old tests in the fourteen test files that changed most, 195 keep their name and 80 were renamed or split. For those 80, 1,331 of 1,360 distinctive strings are in the new file. The script lists the successors of each; thirty-nine were then checked against the new file, and wherever a string was not found the old assertion was read and its successor searched for by what it asserts. All thirty-nine are below, largest first; "successors" counts the new tests that share at least one distinctive string with the old one. The 29 strings not found are fixture paths, file names and URLs that moved to `tests/mcp/conftest.py` or were renamed, the resource and link cases F1 removes, the mirror-model name F8 removes, the one message F6 replaces, and two assertion messages whose assertions survive without the message (`auth_edge.seen_authorities == []` at `tests/mcp/test_serve.py:491-558`, and `storage_calls == []` at `:296` and `:328`).

| Old test | Lines | Strings found in the new file | Successors | Two of them | Not carried over |
|---|---|---|---|---|---|
| `test_cli.py::test_serve_http_flags_key_files_and_python_m_delegation` | 351 | 50 of 52 | 21 | `test_serve_http_explicit_flags_configure_transport`, `test_serve_http_env_fallbacks_configure_transport` | the message "invalid JWT verifier key configuration", replaced by the verifier's own (F6) |
| `mcp/test_serve.py::test_attestation_is_request_local_and_never_a_tool_argument` | 339 | 46 of 46 | 51 | `test_attestation_is_request_local_across_interleaved_calls`, `test_misplaced_members_tool_argument_returns_invalid` | none |
| `test_cli.py::test_sh_one_shot_repl_and_rebuild` | 241 | 44 of 44 | 26 | `test_rebuild_success_with_warnings_writes_both_streams`, `test_rebuild_full_reports_embedded_model` | none |
| `mcp/test_serve.py::test_http_auth_actor_derivation_and_anonymous_gate` | 239 | 68 of 70 | 54 | `test_http_legacy_session_isolates_interleaved_authorities`, `test_http_allow_anonymous_admits_missing_header_as_anonymous` | none; two assertion messages dropped, the assertions kept (`test_serve.py:491-558`) |
| `mcp/test_inverse.py::test_native_legacy_embedded_row_data_and_first_fit_media_budgets` | 238 | 24 of 27 | 47 | `test_native_image_block_on_run_emits_unmatched_warning`, `test_legacy_non_list_rows_respect_media_budgets_without_decoding` | none; successor `test_native_legacy_row_data_rejects_disagreeing_image_block` (`test_inverse.py:637`) |
| `mcp/test_inverse.py::test_native_quarantine_shift_forged_meta_and_reconciliation` | 185 | 36 of 36 | 48 | `test_forged_native_content_block_rejected_without_attaching`, `test_native_image_block_on_run_emits_unmatched_warning` | none |
| `mcp/test_inverse.py::test_native_round_trip_across_all_seven_outcome_subclasses` | 173 | 31 of 31 | 45 | `test_native_unknown_op_infers_outcome_subclass_from_keys`, `test_native_round_trip_entry_rows_reattaches_media_by_row_index` | none |
| `mcp/test_serve.py::test_room_sees_only_what_every_member_can_read` | 172 | 27 of 32 | 49 | `test_room_hides_files_missing_any_member_grant`, `test_room_unseen_member_retains_public_file_access` | the `resources/read` cases (F1) |
| `mcp/test_tools.py::test_verb_dispatch_provenance_paging_and_client_vid` | 170 | 34 of 34 | 11 | `test_mkedge_stamps_user_provenance_for_user_actor`, `test_mkedge_stamps_agent_provenance_for_service_actor` | none |
| `mcp/test_wire.py::test_terminal_image_is_the_shown_file` | 162 | 28 of 30 | 21 | `test_cli_cat_image_returns_inline_image_with_placeholder`, `test_cli_hidden_image_matches_missing_path_response` | the link address (F1) |
| `mcp/test_serve.py::test_serve_edge_helpers_and_missing_extra` | 139 | 27 of 29 | 45 | `test_http_service_token_ignores_client_id_without_calling_mapper`, `test_http_client_id_without_mapper_becomes_service_actor` | none; the token moved to a fixture (`test_serve.py:1313`) |
| `base/test_policies.py::test_a_change_over_two_mounts_refused_on_one_answers_as_without_a_policy` | 138 | 27 of 27 | 22 | `test_two_mount_batch_mutation_narrows_step_to_admitted_mount`, `test_two_mount_policy_denial_preserves_other_mount_permission_refusal` | none |
| `mcp/test_adapter.py::test_adversarial_byte_budget_error_conservation_text_caps_and_extras` | 131 | 26 of 26 | 39 | `test_hostile_rollup_counts_preserve_fatal_verdict_without_negative_counts`, `test_error_byte_budget_folds_overflow_errors_into_summary_groups` | none |
| `test_url.py::test_router_from_url_signature_and_dispatch` | 130 | 46 of 46 | 15 | `test_router_from_url_postgres_missing_dependency_redacts_credentials`, `test_router_from_url_postgresql_async_drivers_use_postgres_storage` | none |
| `mcp/test_schemas.py::test_call_args_dispatches_every_agent_op_on_live_router_and_widens_data_fetch` | 124 | 37 of 40 | 35 | `test_call_args_refuses_invalid_arguments`, `test_call_args_dispatches_mkedge` | none; paths renamed in a table (`test_schemas.py:580-594`) |
| `mcp/test_wire.py::test_protocol_revisions_and_ten_thousand_file_listing` | 107 | 36 of 37 | 10 | `test_legacy_text_only_revision_omits_structured_content`, `test_modern_stateless_tools_list_emits_private_zero_ttl_cache_hints` | none; the URL moved to a fixture |
| `mcp/test_cli.py::test_list_and_validate_cli` | 100 | 32 of 32 | 12 | `test_cli_tool_metadata_constants`, `test_validate_cli_arguments_accepts_valid_inputs_without_stat` | none |
| `mcp/test_adapter.py::test_only_whole_displayed_items_cross_the_wire` | 97 | 21 of 21 | 12 | `test_cut_grants_table_keeps_relabel_report`, `test_batch_change_summary_reports_elided_rows` | none |
| `mcp/test_adapter.py::test_row_to_block_classification_and_standard_base64` | 91 | 39 of 39 | 17 | `test_inline_media_blocks_use_standard_padded_base64_with_meta`, `test_edge_change_rows_emit_no_media_blocks` | none |
| `mcp/test_adapter.py::test_legacy_revisions_downgrade_audio_and_links_with_fallback_placeholders` | 91 | 21 of 21 | 19 | `test_legacy_knapsack_media_budget_keeps_inlined_images_disjoint_from_fallbacks`, `test_legacy_unsorted_overflow_listing_keeps_inlined_images_disjoint_from_fallbacks` | none |
| `mcp/test_auth.py::test_a_kid_mapping_selects_one_key_and_fails_closed` | 90 | 13 of 13 | 9 | `test_sequence_key_set_admits_rotated_keys_independently_of_caller_list`, `test_single_key_verifier_parses_once_without_network` | none |
| `base/test_policies.py::test_replay_lookup_transport_error_and_fallback_storage` | 78 | 10 of 10 | 22 | `test_keyed_storage_without_lookup_protocol_falls_through`, `test_the_system_authority_is_shown_to_no_policy` | none |
| `mcp/test_adapter.py::test_error_byte_degradation_and_text_clipping_cover_all_tiers` | 71 | 14 of 14 | 24 | `test_error_byte_budget_folds_overflow_errors_into_summary_groups`, `test_error_byte_budget_strips_oversized_error_data` | none |
| `mcp/test_adapter.py::test_first_fit_media_budgets_and_ten_thousand_image_batch` | 67 | 4 of 7 | 4 | `test_zero_media_budget_disables_even_empty_inline_images`, `test_run_terminal_row_data_cleared_video_keeps_placeholder_only` | the link counts (F1); the 10,000-image batch is at `test_adapter.py:1467` |
| `mcp/test_adapter.py::test_graph_grants_maintenance_run_refit_and_extras_edge_cases` | 66 | 17 of 17 | 31 | `test_maintenance_structured_content_carries_populated_reports`, `test_a_long_line_records_an_elided_warning_matching_the_marker` | none |
| `mcp/test_schemas.py::test_result_payload_validates_every_answer_subclass_and_forbids_wire_bytes` | 66 | 19 of 20 | 23 | `test_output_schema_validates_projected_answer`, `test_output_schema_forbids_data_in_populated_list` | the mirror model's name (F8) |
| `base/test_policies.py::test_a_keyed_two_mount_partial_commit_replays_committed_mount_and_judges_missed_mount` | 66 | 13 of 13 | 24 | `test_partial_commit_resend_denies_newly_granted_mount_via_policy`, `test_partial_commit_resend_commits_missed_mount_once_allowed` | none |
| `mcp/test_auth.py::test_a_sequence_key_set_admits_rotated_keys_and_refuses_others` | 60 | 10 of 10 | 5 | `test_sequence_key_set_admits_rotated_keys_independently_of_caller_list`, `test_single_key_verifier_parses_once_without_network` | none |
| `base/test_policies.py::test_a_read_adds_nothing_under_mutation_policies` | 60 | 4 of 4 | 9 | `test_reads_skip_step_build_under_mutation_policies`, `test_the_system_authority_is_shown_to_no_policy` | none |
| `mcp/test_cli.py::test_timeout_only_tightens_host_limits` | 57 | 8 of 8 | 10 | `test_call_cli_queue_wait_times_out_before_dispatch`, `test_cli_sleep_deadline_expires_cleanly` | none |
| `mcp/test_adapter.py::test_payload_byte_budget_bounds_large_unprojected_rows_escaped_json_and_extras` | 55 | 11 of 11 | 5 | `test_payload_byte_budget_elides_oversized_ranking_lexical_stats`, `test_payload_byte_budget_drops_oversized_open_extras_in_sorted_order` | none |
| `mcp/test_adapter.py::test_wire_error_fold_and_text_ceiling_conserve_counts_and_verdict` | 52 | 12 of 12 | 25 | `test_tight_text_budget_clips_multiple_errors_with_truncation_footer`, `test_hostile_rollup_counts_preserve_fatal_verdict_without_negative_counts` | none |
| `base/test_policies.py::test_routed_keyed_grant_replay_and_reverse_order_partial_commit` | 51 | 7 of 7 | 19 | `test_reverse_order_partial_commit_resend_preserves_error_order`, `test_partial_commit_resend_denies_newly_granted_mount_via_policy` | none |
| `embedding/test_spec.py::test_embedder_from_spec_errors_and_missing_extras` | 51 | 19 of 19 | 5 | `test_embedder_from_spec_rejects_malformed_spec`, `test_embedder_from_spec_openai_missing_extra_redacts_api_key` | none |
| `base/test_policies.py::test_a_keyed_resend_hits_before_policy_and_proof_after_policy_tightens` | 47 | 11 of 11 | 21 | `test_keyed_resend_replays_after_policy_tightens`, `test_partial_commit_resend_denies_newly_granted_mount_via_policy` | none |
| `test_authority.py::test_authority_from_token_default_actor_preserves_edge_and_service_self` | 43 | 9 of 9 | 21 | `test_authority_from_token_direct_service_keeps_self_actor`, `test_only_a_direct_scoped_service_can_attest_members` | none |
| `mcp/test_schemas.py::test_descriptions_annotations_and_revision_gating_cover_all_revisions` | 38 | 8 of 8 | 23 | `test_output_schema_returns_independent_object_on_structured_revisions`, `test_tool_description_cites_only_declared_properties` | none |
| `mcp/test_auth.py::test_configured_leeway_is_forwarded_to_the_decoder` | 38 | 8 of 8 | 5 | `test_non_finite_or_boolean_dates_refused_with_nonzero_leeway`, `test_configured_leeway_forwarded_for_kid_mapping` | none |
| `embedding/test_spec.py::test_embedder_from_spec_schemes_and_model_id_parity` | 23 | 14 of 14 | 4 | `test_embedder_from_spec_resolves_scheme_to_provider`, `test_embedder_from_spec_openai_missing_extra_redacts_api_key` | none |

- No old test was found whose behaviour no new test pins, apart from what F1, F6, F8 and F9 remove or change on purpose (EXECUTED and READ, as above).

Coverage (EXECUTED). The repository's bar, `fail_under = 100` in `pyproject.toml`, is line coverage; branch coverage is not switched on there, and was measured here as well.

| Module | Statements | Lines missed, own tests | Lines missed, whole suite | Branches | Branches partly taken, own tests and whole suite alike |
|---|---|---|---|---|---|
| `src/vfs/mcp/adapter.py` | 1,137 | 0 | 0 | 478 | 4 (`841->844`, `1002->997`, `1416->1418`, `1550->1552`) |
| `src/vfs/mcp/schemas.py` | 482 | 0 | 0 | 234 | 5 (`179->178`, `390->392`, `395->397`, `425->427`, `427->429`) |
| `src/vfs/mcp/serve.py` | 484 | 0 | 0 | 166 | 2 (`380->379`, `668->663`) |
| `src/vfs/mcp/auth.py` | 111 | 0 | 0 | 34 | 0 |
| `src/vfs/mcp/cli.py` | 84 | 0 | 0 | 22 | 0 |
| `src/vfs/mcp/__init__.py`, `__main__.py` | 7 | 0 | 0 | 0 | 0 |
| `src/vfs/cli.py` | 452 | 0 | 0 | 132 | 2 (`419->425`, `500->exit`) |
| `src/vfs/steps.py` | 328 | 0 | 0 | 42 | 0 |
| `src/vfs/decisions.py` | 164 | 0 | 0 | 46 | 0 |
| `src/vfs/judging.py` | 86 | 0 | 0 | 30 | 0 |
| `src/vfs/url.py` | 69 | 0 | 0 | 24 | 0 |

- "Own tests" is `tests/mcp`, `tests/test_cli.py`, `tests/test_steps.py`, `tests/test_decisions.py`, `tests/test_judging.py`, `tests/test_url.py` and `tests/base/test_policies.py`: 1,395 passed. Line coverage of every module named is 100% from those tests alone, which is the check F18 names (EXECUTED).
- Branch coverage of the named modules is 1,195 of 1,208 branches wholly taken; the 13 partly taken are the same from the modules' own tests and from the whole suite (EXECUTED). No gate reads branches, so these are a note and no finding; three of them are in code the fix commits wrote (`schemas.py:179`, in the derived schema builder, and `serve.py:380` and `:668`).
- A caution on the whole-suite run with branches (EXECUTED): with `--cov-branch` on Python 3.13, coverage prints "Can't use core=sysmon: sys.monitoring can't measure branches in this version, using default core", and the default core does not follow the storage code across SQLAlchemy's greenlet switches. That run reports 56 lines missed in storage modules. The same test file run both ways shows the cause: `tests/storage/database/test_trash.py` reports `drivers.py:344-347` and `trash.py:377-379`, `393` and `849` as missed with the flag and as covered without it. The 56 are therefore no evidence of a hole. The repository's own gate, line coverage on the configured core, is the separate row in the gate table. That row is green: 24,431 statements, 0 missed, across all of `src/vfs` (EXECUTED).

## The Lows

- C3, the inverse adapter raising on hostile replies: not fixed; the probe still prints 8 raises and 4 "admitted then raise" (EXECUTED).
- C4, a registered policy doubles a refusal: not fixed; `mkedge` 1 error becomes 2 and a chained `copy` 3 becomes 4 with an allow-all policy, and the rights matrix with a policy differs from the one without in the same 17 lines as before (EXECUTED).
- C5, a valid token and another caller's session id: not fixed; the second caller's `DELETE` answers 200 and the first caller's session then answers 404 (EXECUTED).
- C6, a database URL the engine refuses: not fixed; 7 runs end in a traceback and exit 1 (EXECUTED).
- The `_REQUEST_AUTH` fallback: still present at `src/vfs/mcp/serve.py:275` and `:439-441` (READ); not reproduced, as before.

## Suspected, not reproduced

- Postgres: the typed calls, the required judge in the trash verbs and the replay payloads all pass on SQLite. Nothing read in the diff is engine-specific (READ), and no run was made on Postgres.
- `http_app` under a host's own server with the lifespan never entered: the docstring says to run it (`serve.py:194-196`, READ); what a request does when it is not run was not tried.
- A row whose `status` or `kind` takes a value outside the model's own literals would fail the derived output schema where the hand-written one accepted any string; no such answer could be produced through a verb (EXECUTED, r08 found 0 faults in 397 answers), so this stays a reading of `schemas.py:161-171`.

## Summary table

| Item | Verdict | Reason in one line |
|---|---|---|
| F1 | MADE | Resource methods answer `-32601` on both endpoints and stdio tests; no link block in 7,140 cases; code and documents removed. |
| F2 | MADE WITH A GAP | Holds on the root mount in 30 cases; on any other mount the trash address still passes the policy (R1). |
| F3 | MADE | Fields and seven consumers renamed; one downstream parameter keeps the old name. |
| F4 | MADE WITH A GAP | Three tables cover 19 of 19 kinds and refuse an unlisted kind; the remaining ladder in `steps.py` ends in identity (R5). |
| F5 | MADE | One decoder; `QR==` refused on both paths; the two paths report different kinds, as before on the inbound side. |
| F6 | MADE WITH A GAP | Values validate, the builder carries the open-mount refusal, the command line loads no MCP module; `serve()` ignores keywords beside a value (R2); exit code stays 78. |
| F7 | MADE | One builder and one authority closure serve both endpoints. |
| F8 | MADE | Schema derived from the answer and row classes; 397 real answers validate with 0 faults. |
| F9 | MADE | Typed calls agree with all 16 verbs; rights matrix identical before and after; the defaults are not pinned by a test (R4). |
| F10 | MADE | `judge` is required; the unjudged branch is gone. |
| F11 | MADE DIFFERENTLY, soundly | One ledger and one shared acceptor under five projections; no bound moved in 7,140 cases. |
| F12 | MADE WITH A GAP | Foreign half cut by block type; the native entry function is still 159 lines. |
| F13 | MADE | `ExcessTierCount` and seven named tuples; no positional decode left. |
| F14 | MADE | `_WireFitter` holds the state; no `nonlocal`. |
| F15 | MADE | One property, one listing set, named codes, constants for the keys. |
| F16 | MADE | Each reserve named with a two-line reason; values unchanged. |
| F17 | MADE | The three named modules are in order; one new slip in `schemas.py`. |
| F18 | MADE WITH A GAP | 74 `_and_` names fall to 14 and 28 long tests to 2; no behaviour found unpinned; line coverage 100%; two multi-part contract tests remain (R7). |
| F19 | MADE WITH A GAP | The capture role is its own field and flag; the executor now imports the programs layer and the crate's rule test is red (R3). |
| R1 | High, security | A trash address on a non-root mount returns the body of a file in a policy-closed folder. |
| R2 | Medium, correctness | `serve()` with a transport value silently ignores `tools=` and every other keyword. |
| R3 | Medium, gate | `cargo test -p vfs-shell` exits 101; green before the fixes; CI runs it. |
| R4 | Low, test | A flipped default on a call class leaves 2,948 tests green. |
| R5 | Low, correctness | `_convert_field` returns an unlisted kind's value unconverted. |
| R6 | Low, style | Five small residues: a stale parameter name, a long function, a module layout, undocumented public names, stale specs. |
| R7 | Low, test | Two tests of six parts and of 340 lines remain in `tests/support`. |

## Verdict

Does not land yet: the fix for the trash address (F2) leaves the policy bypass open on every mount but the root mount (R1, High), and the local gate is red at `cargo test -p vfs-shell` (R3), with R2 beside them; the other fixes are made or made with a Low gap, and the merge conflict with `dev` is outside this verdict.
