# The fixes pull request 130 takes before it merges

This record lists every fix pull request 130 takes before it merges, at head `8b3396a6` of `policy-allow-deny-and-mcp-serving`. It is drawn from three reviews and the five validation records beside it: [structural design](2026-12-11-structural-design-review.md) with [S1 to S10](2026-12-11-structural-design-validation-s1-s10.md) and [S11 to S20](2026-12-11-structural-design-validation-s11-s20.md), [code style](2026-12-11-code-style-review.md) with [Q1 to Q14](2026-12-11-code-style-validation-q1-q14.md) and [Q15 to Q29](2026-12-11-code-style-validation-q15-q29.md), and [correctness and security](2026-12-11-correctness-and-security-review.md) with [its validation](2026-12-11-correctness-and-security-validation.md). Nothing in this record is built: no source file, test or document outside this work directory was changed. Each fix names the findings it closes, the place, the change, the test written first, and whether the behaviour of a call changes.

Labels: EXECUTED means a command ran; READ means the cited file was read; INFERRED means reasoning. A severity is the one that stood after validation.

## The count this record works from

55 findings were raised. After validation 4 were refuted (S12, S16, S19, Q29), and 51 stand: 4 High entries that are 3 distinct defects (S1 and C1 are one defect; C2; Q1), 18 Medium (S3, S6, S9, S14, Q4, Q5, Q6, Q7, Q9, Q10, Q11, Q12, Q13, Q14, Q16, Q20, Q21, Q22), and 29 Low. S6 and Q4 are one defect, and S9 and Q10 overlap, so the Highs and Mediums come to 19 fixes below.

## Decisions

1. **Every High and every Medium is fixed on the pull request's own branch before it merges.** The commits land on `policy-allow-deny-and-mcp-serving`. Each fix is built test first: the test or probe named under it is written and seen failing before the code that passes it.
2. **MCP resources are dropped; tools are the only served surface.** `resources/read` is a second door into a file body, and the second door is what skipped the policies (S1, C1). With tools only, a body leaves the server through the `read` verb or a shell line, and both pass `_admit`. The reference filesystem server serves tools and one resource template (`servers/src/filesystem/file-resources.ts:8-13`, READ in the structural review), so this is a cut of scope chosen for one door, not a rule of prior art. If a host later needs resources, the read goes through the `read` verb's own admission with a byte bound as a parameter of the verb, never through a private read.
3. **A resource link is dropped with the resources.** The forward adapter emits a `ResourceLink` for a binary that no inline block can carry (`src/vfs/mcp/adapter.py:1180-1205`, READ). A link whose address no handler serves is a dead reference, so link emission goes too, and with it `LINK_BUDGET`, `WireBudgets.links`, the `links` count in the truncation warning and `src/vfs/mcp/uri.py`, whose only callers are the link and `resources.py` (READ, by grep). The row keeps its text placeholder, `[binary <path> <mime> <size> <vid>]`, as it does today on the revisions that carry no links. What is lost, INFERRED from the reading: a video, a PDF or an image over 1 MiB cannot be fetched through MCP at all; it stays reachable through the Python API. The inverse adapter keeps reading link blocks, because a foreign server may send them.
4. **A trash address shows a policy the original path of the row it names; the bare trash root is not matched.** For any verb that accepts a trash address, a call that names `/.vfs/trash/contracts/old.md` builds a step whose `paths` also holds `/contracts/old.md`, so `touches("/contracts")` is true for both names. The rule is by path and not by verb, so a verb that later accepts a trash address is covered without a change. A call on `/.vfs/trash` itself, and the retention `destroy()` with no path, keep the paths they have today, so a folder policy does not refuse a listing of the trash or the retention sweep. The reason is the common rule that a check is made on the name a thing really has, and an alias must not pass a check its target fails. Precedent, READ: the reference filesystem server resolves a requested path to its real location and checks that location against the allowed directories (`servers/src/filesystem/lib.ts:840-877`, commit `172e0d5`, read 2026-12-11), so a link into an allowed directory is judged by where it points. Two further precedents are recalled and were not read in a clone for this record: an object store with versions judges a deleted version under the object's own key while listing versions is an act on the container, and a restore from a file system's trash is a rename that needs the right to write in the directory it returns to. Both point the same way as the decision.
5. **The Lows are not in this set.** They stay recorded in the validation tables. A Low is fixed here only where a fix below rewrites the same lines, and each such case is named under its fix.

## The fixes, in build order

The order puts the removals first, because they delete code that later fixes would otherwise restructure.

### A. The two policy bypasses and the misnamed field

**F1. Remove MCP resources and the private bounded read.** Closes S1 and C1 (High), and the resource half of Q11 and S4. Behaviour changes: yes.
- Remove: `src/vfs/mcp/resources.py`; the three resource handlers in each server builder (`src/vfs/mcp/serve.py:572-600`, `:675-703`) and the resources capability and cache hints; `AsyncVirtualFileSystem._read_bounded` (`src/vfs/base.py:2120-2154`); `SupportsReadBounded` (`src/vfs/storage/protocol.py:706`, exported at `src/vfs/storage/__init__.py:28`, `:60`); `DatabaseStorage.read_bounded` (`backend.py:450`) and `read_bounded_row` (`point_reads.py:143`); `tests/mcp/test_resources.py`; link emission and `src/vfs/mcp/uri.py` with `tests/mcp/test_uri.py`, by decision 3.
- Documents: `documentation/how-to/expose-over-mcp.md` lines 66, 71, 72, 129 and 136 lose every mention of resources and links. This also removes the page's wrong figure: it says the resource budget is 4 MiB where the code holds 12 MiB (`resources.py:36`, READ in the S1 validation).
- Test first: a served-surface test that `resources/read`, `resources/list` and `resources/templates/list` are refused as unknown methods on stdio and on both HTTP endpoints, and that the server advertises no resources capability; a forward-adapter test that a binary over the inline budget yields its placeholder and no link block. The probes [c1](../probes/c1_resources_read_skips_read_policies.py) and [s1](../probes-structural/s1_resource_read_and_policy.py) then fail to reach a body, which is the pass.

**F2. A trash address shows a policy the original path.** Closes C2 (High). Behaviour changes: yes.
- Place: `_paths_of` in `src/vfs/steps.py:753-755` builds `paths` from the address as given; `strip_trash_head` (`src/vfs/paths.py:818`) already yields the original path.
- Change: for every step, a path beneath the trash head adds its original path to `paths`, by decision 4. The trash head alone strips to `/` and adds nothing. The verbs shown to pass a policy this way are `read`, `stat` and `restore` (EXECUTED in the validation), and the spec already names the alias for `destroy`.
- Validated facts that bound the fix, EXECUTED in the validation: `delete`, `move`, `copy` and `write` already refuse a trash address as `vfs.invalid` before any policy, so they need no change; `tree` on a trash address answers not found; rights already bind on the trash path, so only policies were passed.
- Test first: a policy typed `Mutation` that denies when `touches("/contracts")` refuses `restore` of `/.vfs/trash/contracts/old.md`; the same for a `ReadStep` policy and `read`, and a `StatStep` policy and `stat`; a folder policy typed `Step` does not refuse `ls /.vfs/trash` or the retention `destroy()`. The probe [c2](../probes/c2_trash_view_address_defeats_touches.py) prints "not reproduced".
- Documents: `documentation/reference/python-api/policies.md` and `steps.md` gain one sentence each: a step on a trash address touches the original path as well.

**F3. `_Admitted` names its fields for what they hold.** Closes Q1 (High by the style scale; the same point ranked Low as S5). Behaviour changes: no.
- Place: `src/vfs/base.py:272-279`; `refusal` and `proof_refusals` also carry a stored replay that succeeded (`:2417-2419`, `:2439-2441`, `:2454`).
- Change: `refusal` becomes `answer` (the whole call is already answered, by a refusal or a replay) and `proof_refusals` becomes `settled` (slots answered before dispatch), with both cases in the docstring. The validation counts seven consumers to rename: `:2520`, `:2598`, `:2639`, `:2693`, `:3063`, `:3225`, `:3324`.
- Test first: none new; the existing replay and policy tests pin the behaviour, and `ty` holds the rename.

### B. Two behaviour defects

**F4. A parameter kind nobody listed is refused, not read as edges.** Closes S6 and Q4 (Medium). Behaviour changes: no call a client can send today.
- Place: the two chains in `src/vfs/mcp/schemas.py` (`_kind_schema`, `_parse_param`; fall-throughs at `:609` and `:736`) and the ladder in `src/vfs/params.py:384`. EXECUTED in two validations: kind `authority`, a real member of `ParamKind`, is given the edges schema and the edges parser.
- Change: one table per operation keyed by kind (check, schema, parse), each tested for equality with `get_args(ParamKind)`, and every ladder that remains ends in `assert_never`. The validation corrects two details: `_convert_field` ends in identity, not in edges, and the 19-kind vocabulary and the `_check_value` fall-through were on `dev` before this pull request.
- Test first: a test that every member of `ParamKind` has an entry in each table, and a test that a kind outside the tables raises at import and is not parsed as edges.

**F5. One strict base64 decoder.** Closes Q22 (Medium, raised from Low by its validation). Behaviour changes: yes, for one class of input.
- Place: `schemas._decode_strict_base64` and `adapter._decode_strict_standard_b64`. EXECUTED in the validation: `"QR=="` is accepted by the first and refused by the second as non-canonical padding bits.
- Change: one decoder with the alphabet and the byte ceiling as arguments, canonical padding bits required, used by tool arguments and by inbound media. A tool argument that carried non-canonical padding is then refused as invalid.
- Test first: `"QR=="` is refused on both paths with the same error kind; the canonical form of the same bytes is accepted on both.

### C. The shape of the serving front and the storage seam

**F6. The serving settings are values that check themselves, and each limit is stated once.** Closes S9 and Q10 (Medium). Behaviour changes: no; the public surface grows.
- Place: `src/vfs/mcp/serve.py` (`serve()` is the only public name; tests import the private `_build_http_app` 21 times) and `src/vfs/cli.py` `_handle_serve` (130 lines, eight placeholder defaults, posture levels and limits copied by hand).
- Change: frozen transport values for stdio and HTTP that refuse an unlawful combination at construction; a public application builder; `serve()` as the convenience that builds and runs. Two corrections from the validations bind this fix. First, the refusal of an anonymously writable mount runs in `serve()` today (`serve.py:911`), so the public builder must carry that refusal itself, in the builder or in the application's start-up, or a host that runs the application under its own server skips it. Second, `cli.py` must not import `vfs.mcp` at the top, by its own declared rule that the core install never loads it, so the command line drops its own copies of the leeway and key-count limits and turns the verifier's `ValueError` into the usage exit code; the posture choices come from `vfs.ops.RUNGS`, which is already ordered. The early port and tool-set checks in the command line are a declared fail-fast and stay.
- Test first: a test that the public builder refuses an open mount exactly as `serve()` does; a test that each unlawful transport combination raises at construction with one message; a command-line test that an over-limit leeway exits with the usage code and the verifier's message.

**F7. One server builder.** Closes Q11 (Medium); the Low S10 is closed by the same lines. Behaviour changes: no.
- Place: `src/vfs/mcp/serve.py:572-600` and `:675-703` hold the same handlers twice, and one authority expression is written ten times. After F1 the resource handlers are gone; what remains is the tool handlers and the authority expression.
- Change: one function builds a server from the surface it serves, and the authority of a request is read by one closure built once per server.
- Test first: none new; the served-surface tests pin both endpoints.

**F8. The output schema is derived from the answer models.** Closes S14 (Medium). Behaviour changes: the advertised schema's text may change; no answer changes.
- Place: the ten hand-written mirror models in `src/vfs/mcp/schemas.py`; the only test pins field names, not types or literal values. The validation adds that the mirror converts types (a path and a time become strings), so the derivation is one stated transformation and not a copy.
- Change: `output_schema` starts from each answer model's own JSON schema and applies one transformation for the wire's differences. One schema for every tool is a declared and reversible spec choice and stays.
- Test first: a test that changing a field's type on an answer model changes the advertised schema, which fails today.

**F9. `admits` and `lookup_replay` take typed arguments.** Closes S3 (Medium). Behaviour changes: no; a public protocol's signature changes.
- Place: `src/vfs/storage/protocol.py`, the only two methods typed `**Any`; `_ARG_SIGNATURES` and the run-time `inspect.Signature.bind` at `judgements.py:560`. The validation of Q17 adds a fact the fix must keep, EXECUTED: the `_keyed_*` functions fill omitted defaults and refuse unknown keywords, and replay matching depends on both.
- Change: one typed request value per changing verb, or one typed method per verb, passed to `admits` and to the replay lookup, so a wrong argument is a type error and not a run-time bind failure.
- Test first: the existing judgement fixture (`tests/fixtures/judgements/answers.json`) holds the answers; a new test that the replay digest of a call with omitted defaults equals the digest of the same call with the defaults written out.

**F10. The trash verbs always take their judge.** Closes Q16 (Medium). Behaviour changes: no.
- Place: `src/vfs/storage/backends/database/trash.py`, `restore_rows` and `destroy_rows`. The branch without a `judge` is reached only from four tests, and an `assert` in `restore_rows` enforces an either-or between two parameters.
- Change: `judge` is required and the four tests pass one. The review's further proposal, that `judge` return the plan alone, is not taken: the validation shows `judge_restore` and `judge_destroy` return refusals with no plan when the gate refuses (`judgements.py:348`, `:405`, `:70`).
- Test first: the four tests are moved to the judged form first and seen passing against today's code, then the branch is removed.

### D. `mcp/adapter.py` and its neighbours read top to bottom

These seven keep behaviour. The existing adapter, wire and inverse tests (`tests/mcp/test_adapter.py`, `test_wire.py`, `test_inverse.py`) pin them, with the forward budget probe ([c_held_wire_budgets_forward_and_roundtrip](../probes/c_held_wire_budgets_forward_and_roundtrip.py), 7,140 cases) as the check that no bound moved. They are built after F1, which removes the link code from the same functions.

**F11. One projection skeleton and one byte ledger in the forward half.** Closes Q5 (Medium). Three `accept` closures share one body, `fit_result` is called four ways, and five `_project_*` functions have no docstring. Change: one small ledger type with an `admit` method, one projection function that each answer type feeds its items and serialiser, and a docstring on each projection.

**F12. The inverse half is cut into named parts.** Closes Q6 (Medium). `_from_foreign_reply` is 264 lines with a measured complexity of 45 and `_from_native_reply` is 184, neither with a docstring. Change: one function per block type, one shared media decoder used by both halves, one helper each for the repeated text row and the repeated warning, and a docstring on each entry function saying what a native and a foreign reply are. Corrections from the validation: the row at `:1927` is `application/json`, and the duplicated media refusal sits between `_from_native_reply` and `_decode_foreign_media`.

**F13. Records are named, not indexed.** Closes Q7 (Medium). `excess[tier][0]` and `excess[tier][1]` decode a two-element list by position, and several results travel as bare tuples. Change: a small type for the error and group counts and named tuples for the media results. Corrections: `FittedAnswer` is already a named tuple and stays; `TerminalSpan` lives in `crates/vfs-shell`.

**F14. `_fitted_wire` holds its state in one object.** Closes Q14 (Medium). Five nested closures share counters through `nonlocal` and one return is written three times. Change: a private class holding the counters with the closures as methods, and two local constructors for the repeated return. The sub-point about the `id()`-keyed edge index is refuted and is not changed.

**F15. One fact is stated once across the MCP modules.** Closes Q12 (Medium). The media-enabled test is written five times, the listing verbs are a set in three modules (the validation adds `ListingOp` at `src/vfs/cursor.py:40`), the JSON-RPC codes are bare numbers in 8 and 3 places, and the `dev.vfs/*` keys are repeated literals. Change: a property on `WireBudgets`, one listing set in `vfs.ops`, named codes, and module constants for the keys. Correction: `"vfs.blocks"` does not appear in `envelope.py`.

**F16. Every reserve is named and explained.** Closes Q13 (Medium). `_EXCESS_RESERVE = 850` and a bare `- 128` carry no comment, against the rule that a reserve carries a two-line comment saying what it holds back. Change: each number is named, a length of a literal is derived with `len`, and `_EXCESS_RESERVE` says what it holds back and how the number was reached.

**F17. Public functions lead and private functions trail.** Closes Q9 (Medium). `src/vfs/results/envelope.py` files public functions under `# Internal helpers`, and the pull request puts private functions above the main class in `base.py` and `backend.py`. Change: each public function moves to its group at the top under a banner, and private functions move under the one trailing banner. Correction: `serve` already has its own banner.

### E. Tests and the Rust shell

**F18. A test pins one behaviour.** Closes Q20 (Medium). Behaviour changes: no. EXECUTED in the review and its validation: 74 of the 197 added tests have `_and_` in their name, and the longest is 351 lines. Change: each numbered part becomes a test named for its behaviour; shared setup (key files, the HTTP client, the fake server) becomes fixtures in `tests/mcp/conftest.py`; parts that differ only in input become one parametrised table. The count of assertions does not fall: the split is checked by the coverage report staying at 100% on the files the tests cover.

**F19. In the Rust shell, one name means one thing.** Closes Q21 (Medium). Behaviour changes: no. `ExecFrame.terminal_stage` means both "last stage of the pipeline" and "capture this stage's output", the generic executor names the program `cat`, and `abort_terminal` is called on four exits. Change: a second field or a small enum for the capture role, set from a flag the program declares; one cleanup on the error path. The gate is `cargo test -p vfs-core`, the shell crates' own tests, `cargo clippy` at `-D warnings`, and a reinstall of the extension before the Python shell tests run.

## What changes for a caller

Five fixes change what a caller sees: F1 (resources and links are gone), F2 (a policy now refuses a trash address it used to pass), F5 (non-canonical base64 in a tool argument is refused), F6 (new public names) and F9 (a storage protocol signature). F8 may change the text of the advertised schema. The other thirteen keep every answer as it is.

## Not in this set

- **The Lows.** 29 stand. Three are behaviour defects with probes and small fixes: C4, a registered policy doubles one refusal in a refused batch `mkedge` or chained `copy` (`base.py:2434`); C5, a caller with its own valid token and another caller's session id can end that session, because the ASGI `scope["user"]` is never set and the SDK's owner check never runs; C6, a database URL the engine refuses exits 1 with a traceback where 78 is declared. C3, the inverse adapter raising on hostile replies, stands at Low because the SDK's own parser refuses those replies first and nothing in `src/` calls the function.
- **The `_REQUEST_AUTH` fallback** in `src/vfs/mcp/serve.py:304-306` was not reproduced in 1,800 attempts and would return the request's own authority if reached; it is worth removing because the guarantee rests on SDK internals.

## Not reached by the reviews

- Postgres: every probe ran on SQLite. The pull request's CI runs the test legs on Postgres; no probe was run there.
- The Rust changes were read for style and were not attacked.
- The served `cli` tool's `deadline_ms`, `embedder_from_spec`, the stdio transport as a live process, and the open-posture check for a mount added after start.
- Most of the roughly 16,000 added test lines were measured and sampled, not read.
