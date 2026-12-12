# Code-style review of pull request 130, findings Q1 to Q14 checked by refutation

This file checks findings Q1 to Q14 of `2026-12-11-code-style-review.md` against the pull request's head commit `8b3396a6`, read in the worktree `/tmp/claude-0/s/426957257020/scratchpad/pr130` (WT below), with `origin/dev` as the base. Each finding was attacked by the method of `WT/.claude/skills/verify_findings/SKILL.md`: every cited `path:line` was opened, every stated count was re-run, the base was read with `git show origin/dev:<path>` to tell the pull request's shapes from older ones, the cited rule was found in `WT/AGENTS.md` or `WT/context/standards/how-we-code.md`, and the specs under `WT/agents/2026-1*/spec.md` and module docstrings were searched for a declared reason. Commands run (EXECUTED): `grep -n` and `grep -c` over the cited files; `sed -n` over every cited range; `diff` of the two handler blocks in `mcp/serve.py`; `uv run --no-sync ruff check --select C901` and `--select PLR0912,PLR0913,PLR0915` with thresholds lowered to 1 to read the exact counts; three stdlib `ast` scripts in the scratchpad (function span, docstring and nested-function count; module outline with banners; underscore-name `from vfs... import` count at `origin/dev` and at `HEAD`); one script that calls `vfs.mcp.schemas._kind_schema` and `_parse_param` with a `ParamSpec` of kind `authority`; one `python -c` reading `mcp.types.INVALID_PARAMS` and `INTERNAL_ERROR`. Not reached: no test was run, no Rust tool was run, and findings Q15 to Q29 were not checked.

## Verdicts

### Q1. `_Admitted.refusal` and `_Admitted.proof_refusals` carry replayed successful answers

Verdict: CONFIRMED WITH CORRECTIONS. Severity: High (unchanged).

Checks. READ `src/vfs/base.py:272-279`: the docstring is "The result of ``_admit``: either a whole-call refusal, or kept slots plus proof refusals." and the fields are as quoted. READ `:2410-2419`: replay hits go to `settled` through `as_answer(found, answer)`, and when every slot hits, `_Admitted(refusal=_combine_answers(...settled))` is returned. READ `:2439-2441` and `:2454`: `prior` merges `settled` with the rights refusals, and is returned both as `refusal` and as `proof_refusals`. READ `agents/2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md:16`: a replay answers with `again.success is True`, so the value in `refusal` is a success in the ordinary case. EXECUTED `git show origin/dev:src/vfs/base.py | grep _Admitted`: no match, so the type is new in this pull request. Also READ `:2389`: the consulting branch puts a real refusal in the same field, so one field holds both meanings.

Best case for the code. Every consumer only returns the value (`if admitted.refusal is not None: return admitted.refusal`), so today nothing misbehaves; the field means "the answer to return without dispatch". This holds for behaviour but not for the name: the docstring states the opposite of what a replay puts there, which is the misreading the High rank describes (INFERRED).

Corrections. The consumers are seven, not five: `:2520`, `:2598`, `:2639`, `:2693`, `:3063`, `:3225`, `:3324` (EXECUTED, `grep -n "admitted.refusal"`). The rewrite is feasible: `_Admitted` is private to `base.py` (INFERRED).

### Q2. Every verb states its arguments twice, as a `call` dict and as keyword arguments, and six sites patch the dict by hand

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (was Medium).

Checks. EXECUTED `grep -n 'call: dict\[str, object\] = '`: 26 sites, exactly the 26 lines listed; `origin/dev` has 0, so the shape is new. EXECUTED: the six patch sites are at `:1019` (`read`), `:1340` (`edit`), `:2210` (`exec`), `:3124` (`_route_pairs`), `:3163` (`_route_entry_batch`), `:3268` (`_route_edge_batch`); `"moves" if op == "move" else "copies"` appears at `:3051` and `:3124`. READ `:2208-2210`: `asked["cwd"] = directory.path` then `call["cwd"] = directory.path`.

Intent. READ `agents/2026-11-22-a-policy-judges-each-step/spec.md:180` declares this shape: "Each public verb gathers its arguments (`authority` included) in one dict `call`, passes `**call` to `_gate_params`, and hands `call` to its route. A caller-supplied batch iterable materialized once by `_as_list` is stored back in `call` before `_admit` so a generator is never consumed twice", and names `entries`, `paths`, `edits`, `moves`/`copies` and `edges` as the store-back sites. Four of the six patch sites (`:1340`, `:3124`, `:3163`, `:3268`) are that declared store-back, whose reason (a generator consumed once) the finding does not state. The two that the spec does not name are `:1019` (`range` to `ByteRange`) and `:2210` (`cwd`); READ `src/vfs/steps.py:826` shows `_convert_field` already turns a raw pair into `ByteRange`, so `:1019` is redundant for the step rather than load-bearing.

Best case for the code. The dict is the caller's call as a policy should see it, and the spec chose to carry it beside the storage keywords; the cost the finding names (a normalisation added to a route without its store-back) is real but is a declared trade-off, not an accident. The best case holds for the four batch sites and not for `range` and `cwd` (INFERRED).

Corrections. The finding should say the shape is a spec decision and narrow its complaint to the undeclared `range` and `cwd` patches and the restated `batch_key` expression; that is a local readability point, so Low.

### Q3. Four batch routes repeat the same admit, dispatch and merge tail

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (was Medium).

Checks. READ `src/vfs/base.py:2591-2604`, `:3051-3071`, `:3214-3233`, `:3316-3332`: each runs `_admit(...)`, the `refusal` check, `gather_settled(...)` over `admitted.kept`, and `_merge_slots(op, answer, len(plan), [i for i, _ in admitted.kept], results, admitted.proof_refusals)`. EXECUTED: `item_mounts: list[Path] = []` at `:2549`, `:3002`, `:3169`, `:3273`. EXECUTED `git show origin/dev:src/vfs/base.py`: the four routes already ended in a gather and `answer.merge(results, op=op)` at four sites (`:2264`, `:2694`, `:2830`, `:2912`), so the pull request grew an existing four-way tail by the admit and refusal lines. READ spec `agents/2026-11-22-a-policy-judges-each-step/spec.md:293` fixes "exactly 7 call sites" for `_admit`, which a shared tail helper would not contradict.

Best case for the code. The routes differ in dispatcher (`_dispatch_read` against `_dispatch_entry`), in narrowing (`None` when the caller passed no batch), and in answer type, so a shared helper needs a dispatcher callback and a type parameter. The rewrite is still feasible and small (INFERRED).

Corrections. "A change to how refusals merge must be made four times" is false: merging lives once in `_merge_slots` and once in `_admit`; what repeats is about fifteen lines of call glue per route. That is a local duplication, Low.

### Q4. `_kind_schema` and `_parse_param` are two hand-kept chains over the same kinds, and both treat any unlisted kind as `edges`

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. READ `src/vfs/mcp/schemas.py:609-624` (comment `# kind == "edges"` then the edges schema) and `:733-735` (`return _parse_edges(label, value)`). EXECUTED a scratch script: `_kind_schema(ParamSpec(name="x", kind="authority"))` returns an `array` with `items`, and `_parse_param("write", that spec, "notalist")` returns `'write.x: must be an array of edge objects'`; `authority` is a member of `ParamKind` today (`src/vfs/steps.py:50-70`, 19 members), so the fallthrough is reachable for a real kind, though `WITHHELD` keeps `authority` off the wire. EXECUTED `grep -rn ParamKind tests/`: no test iterates the kinds against either chain. READ `:680`, `:690`: "must be a 20-hex vid" beside `VID_LENGTH` used at `:65`. EXECUTED ruff: `_kind_schema` complexity 20, `_parse_param` complexity 40, as stated. Both functions are new.

Rule. how-we-code.md:30 "One ingress table" says the wire schema reads `PARAMS` and nothing else; `_kind_schema` does read `PARAMS`, so the rule is about the source of parameters rather than the kind-to-schema dispatch, and is cited loosely. "Duplicated code" in AGENTS.md carries the finding.

Corrections. The "third chain" `_convert_field` (`src/vfs/steps.py:807-831`) ends in `return raw`, an identity pass-through, not an `edges` default, so it does not share the defect. The `assert_never` fallback the finding proposes is feasible: `kind` is typed `ParamKind`.

### Q5. The forward half of the adapter repeats one projection skeleton three times and one closure three times

Verdict: CONFIRMED. Severity: Medium (unchanged).

Checks. READ `src/vfs/mcp/adapter.py:452-471`, `:556-582`, `:643-660`: three `accept` closures with the same body (new indices, `_compact_bytes(raw) + (1 if count > 0 else 0)`, compare with `available`, `nonlocal available`); the graph one runs it over two lists. EXECUTED `grep -n "fit_result("`: `:378`, `:398`, `:412`, `:473`; the first three differ only in `fallback_lines`. READ `:277-284` and `:344-351`: the terminal-row `_build_media_and_links([terminal_row], ...)` block twice, differing in `structured`. EXECUTED the `ast` script: `_project_run` 121 lines, `_project_rows` 156, `_project_graph` 82, `_project_grants` 81, `_project_outcome` 30, none with a docstring. The module is new in this form (151 lines on `origin/dev`).

Best case for the code. Rows, graphs and grants serialise different item lists, and the graph closure tracks two. A ledger class with `admit(delta)` still covers all three; the best case does not hold (INFERRED).

### Q6. The inverse half is two functions of 264 and 184 lines with no docstring, and the longer repeats its own branches

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED ruff with thresholds at 1: `_from_foreign_reply` complexity 45, 51 branches, 159 statements; `_from_native_reply` complexity 31, 32 branches, 119 statements; EXECUTED `ast`: 264 and 184 lines, no docstring on either. READ `:1994-2016` against `:2053-2075`: the same call to `_decode_foreign_media` and the same two `EntryRow` constructions. READ the block preamble at `:1720-1728`, `:1906-1910`, `:1955-1963`. EXECUTED `grep -n "ErrorKind.truncated"`: 13 lines in the file, ten of them in the decoding half, at lines within one or two of those cited.

Best case for the code. A wire decoder that checks every field of an untrusted reply is long by nature, and the foreign half already factors media decoding into `_decode_foreign_media`. That shortens the case but does not answer the length or the repeated branches (INFERRED).

Corrections. The text-row construction at `:1927` uses `mime_type="application/json"`, not `text/plain`; the `text/plain` copies are `:1980`, `:2085`, `:2097`. The duplicated over-budget refusal and the over-or-invalid branch are not split "across the two functions": one copy is inline in `_from_native_reply` (`:1805-1821`) and the other is in the helper `_decode_foreign_media` (`:1857-1874`), so the shared decoder the finding proposes half exists already and the native half could call it.

### Q7. Heterogeneous records travel as bare tuples and two-element lists, decoded by position

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. READ `src/vfs/mcp/adapter.py:774-784` and `:819-820`: `excess[tier][0] += weight`, `excess[tier][1] += groups`; READ `src/vfs/results/envelope.py:1094-1116`: the same two-slot lists (`origin/dev` has no `excess[tier]`, so both are new). EXECUTED: `_build_media_and_links` unpacked at `:278`, `:345`, `:387`, `:408`, `:423`, `:512` exactly as described. EXECUTED `grep -n "FittedAnswer("` in `render.py`: 13 constructions, all positional, 0 on `origin/dev`. READ `src/vfs/cli.py:170` (4-tuple), `:228-232` (`(key_spec, is_mapping)`) and the asserts at `:292`, `:297`. READ `src/vfs/shell/host.py:352` (`span: tuple[str, int, int] | None`) and `crates/vfs-core/src/shell_binding.rs:100` (`Mutex<Option<(String, u64, u64)>>`). READ `src/vfs/storage/backends/database/trash.py:408` and `:554`: the `judge` returns `tuple[tuple[ResultError, ...], RestorePlan | None]` while `RestorePlan` and `DestroyPlan` each hold `refusals`. Rule found at how-we-code.md:57 and in AGENTS.md "Code smells".

Best case for the code. Tuple unpacking at a call site names each field in the target list, which is not `parts[2]`; and `FittedAnswer` is already the named type the rule asks for. That defence holds for the unpacked returns in part and for `FittedAnswer` fully, but not for `excess[tier][0]`, which is the exact shape the rule names (INFERRED).

Corrections. `TerminalSpan` is defined in another crate, `crates/vfs-shell/src/machine/mod.rs:545`, not on the binding's side in `vfs-core`, so the fix crosses a crate seam. `FittedAnswer` built by position is a readability point outside the cited rule, since the type is already a `NamedTuple`.

### Q8. New code reaches across package boundaries into private names, and three kernel methods are private in name only

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Low (was Medium).

Checks. READ each cited line: `adapter.py:76-77`, `:89`, `:1674`, `:1683`; `serve.py:68`; `cli.py:25`; `serve.py:175`; `mcp/cli.py:172`; `resources.py:127`; `mcp/__main__.py:7`; `host_components.py:26`; `judging.py:11`. EXECUTED `grep -rl` at both revisions: `_configured_default_authority`, `_shell_deadline_ms`, `_read_bounded`, `_from_payload_indexed` and `_sanitize_bytes` do not exist on `origin/dev`, and the three kernel methods are called only from `vfs.mcp`. EXECUTED an `ast` count of `from vfs... import _name`: 9 bindings on `origin/dev`, 18 at `HEAD`.

Best case for the code. Every break of a renamed private name is loud: an `ImportError` at import time or a `ty` error on an attribute, so the maintenance cost is a rename that fails fast, not a silent drift. The layer table in `tests/lint/test_code_shape.py:63-100` allows each of these imports by direction. The case holds for cost, so the finding is a convention point rather than a concrete maintenance hazard (INFERRED).

Corrections. On `origin/dev` the underscore imports are not "five, each between sibling modules": there are 9 bindings, and two of them cross packages (`vfs.storage.backends.database.reads` and `.scope` import `_under_meta_root` from `vfs.paths`), so the habit predates the pull request. `from vfs.decisions import log as _log` imports a public name under a private alias and is not a reach into a private name. `host_components.py` importing `_TERMINAL_COLUMNS` is within `vfs.shell`, a sibling import. Low, by the review's own scale.

### Q9. Several new modules invert the file layout: the public entry point is last, private functions sit above it, and one module files public functions under `# Internal helpers`

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED an outline script. `envelope.py`: `# Internal helpers` at `:907`, then `_WIRE_SEVERITY_RANK` at `:1061` and the public `severity_tier`, `excess_error_summary`, `bound_wire_errors` at `:1064`, `:1073`, `:1084`. `cli.py`: no banner, 23 definitions, `main` last and the only public one. `steps.py`: no `# Internal helpers` banner, `_is_under` to `_convert_field` (`:737-807`) between `build_params` (`:723`) and `build` (`:834`). `url.py`, `mcp/cli.py`, `resources.py`, `decisions.py`, `judgements.py`: as described. `base.py`: `_narrow_batch_call`, `_combine_answers`, `_merge_slots` at `:281-314` above `AsyncVirtualFileSystem` (`:331`); `origin/dev` had no module-level function above the class. `backend.py`: the eleven `_keyed_*` above the first public class; `origin/dev` had none. Rule found in AGENTS.md "File organization", points 4 and 5. EXECUTED: 89 of 160 modules under `src/vfs` on `origin/dev` carry the `# Internal helpers` banner, so the rule is followed in most of the tree.

Best case for the code. Definition-before-use order reads top to bottom for a reviewer of one function. The rule chose the other order on purpose, and the `envelope.py` case files public functions under a banner that calls them internal, which misleads. The case does not hold (INFERRED).

Corrections. `serve.py` does give `serve` its own banner, "Public serving entry point" (`:850`); the fault there is that the public group is last and the private groups sit above it, not a missing banner.

### Q10. `src/vfs/cli.py` `_handle_serve` is 130 lines with placeholder defaults, and the CLI restates limits and checks that two lower layers already hold

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED ruff and `ast`: 130 lines, complexity 25, 25 branches, 67 statements. READ `:339`, `:420`, `:427`, `:442`, `:448`: comments "Step 1" to "Step 5". READ `:350-357`: the eight placeholders; `:384` assigns the host default again. READ `:44-46` and `src/vfs/mcp/auth.py:63`, `:66`: `MAX_PUBLIC_KEYS = 8` and `MAX_LEEWAY_SECONDS = 300` restated. READ `:181`: `assert posture in GRANT_LEVELS`. READ `:285` and `auth.py:231`: the two different leeway messages. EXECUTED: bare `1` at `:464`, `:593`, `:614`; `Any` at `:276`, `:318`, `:428`, `:470`, `:485`, `:575`.

Intent. READ the module docstring (`cli.py:1-7`): "The core install owns ... without importing ``vfs.mcp`` ... Only ``vfs serve`` ... lazily loads ``vfs.mcp`` via ``importlib.import_module``"; READ `src/vfs/mcp/__init__.py`: importing `vfs.mcp.auth` runs the package `__init__`, which imports `vfs.mcp.serve` and the optional SDK. So the CLI cannot import the two limits at the top of the module, and AGENTS.md forbids a function-local import. Step 1 ("validate CLI flags ... BEFORE loading vfs.mcp or opening storage") also explains why the port and tools checks run before `serve()` does: a usage error is reported as `EX_USAGE` without needing the extra.

Best case for the code. The early checks are a deliberate fail-fast tier for an install without the extra, and the `assert` follows argparse's `choices`, which is the gate, so it narrows. The case holds for the port and tools checks and for the assert as written; it does not hold for the leeway and key-count checks, which run in `_build_http_verifier` after `vfs.mcp` is loaded (the function takes `vfs_mcp` as its first argument), nor for the hand-copied posture list (INFERRED).

Corrections. The proposed "import the two limits from `vfs.mcp.auth`" breaks the module's declared contract and the no-function-local-import rule; the feasible fix is to drop the CLI's leeway and key-count checks and turn the verifier's `ValueError` into the exit code, or read the limits off the loaded `vfs_mcp` module. The posture choices can come from `vfs.ops.RUNGS`, already ordered. The assert is not "doing a validation's work" on user input: argparse refuses a bad posture first; the risk is drift between two hand lists.

### Q11. `mcp/serve.py` builds its two servers from two copies of the same handlers, and one expression is written ten times

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED `diff` of `serve.py:572-601` and `:675-704`: identical. EXECUTED `grep -c "_effective_authority(ctx"`: 10. EXECUTED ruff: `_validate_config` has 11 parameters. READ `:485-490` and `:791-793`. The module is new.

Best case for the code. The two builders register different tool lists, so the tool handlers must differ; only the resource handlers and the `Server(...)` construction are copies, and those are exactly what the finding names. The case does not hold (INFERRED).

Corrections. `use_cli` at `:791-793` is not the same predicate as `_admits_cli`: `_admits_cli` is true for any selection that contains `cli`, while `use_cli` is true only for `{cli}` alone. They agree on stdio only because `_parse_tools_spec` and `_validate_tools` refuse a mixed set there, so replacing one by the other depends on that invariant.

### Q12. One fact is stated in several places across the new MCP modules

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED: the `media_enabled` expression at `adapter.py:1086`, `:1128`, `:1672`, `:1953` and `mcp/cli.py:175`. `_LISTING_OPS` (`adapter.py:141`) and `_PAGEABLE_OPS` (`serve.py:100`) are both `{"ls", "tree", "glob"}`. `_KNOWN_REVISIONS` at `adapter.py:132` and `schemas.py:55`; two messages at `adapter.py:1025` and `schemas.py:482`. `"dev.vfs/path"`, `"dev.vfs/version"`, `"dev.vfs/row"` as literals at `adapter.py:1104-1108` and as constants at `:1228-1230`. `-32602` at five code lines in `serve.py` and three in `resources.py`, eight in all; `-32603` at three; EXECUTED `mcp.types` exports `INVALID_PARAMS = -32602` and `INTERNAL_ERROR = -32603`. `CLI_DESCRIPTION` writes "up to 10000 ms" at `mcp/cli.py:58` while `WIRE_DEADLINE_MS` is defined at `:76`. `_ALLOWED_KEYS` at `:79` restates the three keys of `CLI_INPUT_SCHEMA["properties"]`. Rule found at how-we-code.md:58 and in AGENTS.md "Code smells".

Best case for the code. A module-private copy keeps each module free of a cross-module import for one small set. Against that, every copy here is in a module of the same package written in the same change. The case does not hold (INFERRED).

Corrections. `"vfs.blocks"` is not repeated in `envelope.py` (0 occurrences); only `"vfs.rollup"` and `"vfs.quarantine"` are in both, and `"vfs.quarantine"` was already in `envelope.py` on `origin/dev`. The listing set has a third statement the finding misses: `ListingOp = Literal["ls", "tree", "glob"]` at `src/vfs/cursor.py:40`, which `get_args` can turn into the one set.

### Q13. Byte reserves and offsets in the adapter are bare numbers with no stated meaning

Verdict: CONFIRMED. Severity: Medium (unchanged).

Checks. READ `src/vfs/mcp/adapter.py:141-143`: `_LISTING_OPS`, `_RUN_ROOT` and `_EXCESS_RESERVE: Final = 850` carry no docstring or comment, while `_ELIDED` above them carries one. READ `:315` (`- 128`), `:317-318` (`max(4, stream_limit)`), `:706` (`- 16`), `:868` (`+ 16`), and the `+ 2`, `+ 3`, `- 2` sites (`:252`, `:257`, `:266`, `:743-744`, `:933-940`); none has a comment. READ `src/vfs/mcp/cli.py:94` (`64`, `61`) and `:109` (`extra[:5]`). Rule found verbatim at how-we-code.md:58: "a reserve or ceiling carries a two-line comment saying what it holds back".

Best case for the code. Some numbers are self-evident: `((max_raw_bytes + 2) // 3) * 4` at `:1390` is the standard base64 length formula, and `61` is `64` less a three-character ellipsis. Those are not named by the finding beyond the `61`. `850` and `128` are reserves under the explicit rule and have no stated source. The case does not hold for them (INFERRED).

### Q14. `_fitted_wire` holds five nested closures that share state through `nonlocal`, with the same return written three times

Verdict: CONFIRMED WITH CORRECTIONS. Severity: Medium (unchanged).

Checks. EXECUTED `ast` and ruff on `src/vfs/results/render.py:501`: 130 lines, 10 parameters, 79 statements, complexity 24, five nested functions. READ `:534`, `:543`, `:555` (`nonlocal body_len, kept_blocks, extra_len`), `:595` (`nonlocal remaining`), `:612` (`nonlocal rejected_by_accept, accepted_prefix`). READ the returns at `:579`, `:587`, `:630` and `:606`, `:626`, `:628`. READ `:545`: the parameter `gate: Callable[[Block], bool] | None`. EXECUTED `git diff origin/dev...HEAD`: `_fitted_wire` is new.

Best case for the code. The closures adapt one `cut_body(accept=...)` callback interface to three counting policies, and a function with a docstring keeps them beside the only caller. A small class with three methods says the same with its state named; the case does not hold (INFERRED).

Corrections. The `edge_index` sub-point is refuted. READ `render.py:1203-1234`: the edges reach `walk` through `children` and `extras`, built from `parent` and `touching` tuples that carry no position, so "key by position while enumerating" needs the index threaded through three structures; and keying by `id(edge)` is the idiom the same function already used on `origin/dev` (`tree_edges = {id(edge) ...}`, still at `:1219`), correct while `graph.edges` is alive, and it separates two equal edges at different positions.

## Summary table

| Finding | Original severity | Verdict | Final severity | Reason |
|---|---|---|---|---|
| Q1 | High | CONFIRMED WITH CORRECTIONS | High | A replay (success) and a policy merge ride in `refusal` and `proof_refusals`, against the type's docstring; seven consumers, not five. |
| Q2 | Medium | CONFIRMED WITH CORRECTIONS | Low | The `call` dict and four store-backs are declared by the policy spec (a generator is consumed once); only the `range` and `cwd` patches are undeclared. |
| Q3 | Medium | CONFIRMED WITH CORRECTIONS | Low | The tail glue repeats four times, but merging lives once in `_merge_slots`, so a merge change is not made four times. |
| Q4 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Executed: kind `authority` gets the edges schema and parser; `_convert_field` defaults to identity, not edges. |
| Q5 | Medium | CONFIRMED | Medium | Three same-bodied `accept` closures, four `fit_result` calls, five projection functions with no docstring. |
| Q6 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Counts match; `:1927` is a JSON row, and the duplicated media refusal sits between the native half and `_decode_foreign_media`. |
| Q7 | Medium | CONFIRMED WITH CORRECTIONS | Medium | `excess[tier][0]` is the named smell; `TerminalSpan` lives in `vfs-shell`; positional `FittedAnswer` is outside the rule. |
| Q8 | Medium | CONFIRMED WITH CORRECTIONS | Low | Private names cross packages, but breaks are loud; `origin/dev` already had cross-package cases; `log as _log` is not one. |
| Q9 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Public functions under `# Internal helpers` in `envelope.py` and private functions above public ones are new; `serve` has its own banner. |
| Q10 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Length and duplicates hold; importing the limits from `vfs.mcp.auth` would break the module's no-`vfs.mcp` contract; early port and tools checks are a declared fail-fast. |
| Q11 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Resource handlers identical, the authority expression ten times; `use_cli` equals `_admits_cli` only under the stdio invariant. |
| Q12 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Each restatement found; `"vfs.blocks"` is not in `envelope.py`; `ListingOp` in `vfs.cursor` is a third copy of the listing set. |
| Q13 | Medium | CONFIRMED | Medium | `_EXCESS_RESERVE = 850` and the `128` reserve break how-we-code.md:58's explicit comment rule. |
| Q14 | Medium | CONFIRMED WITH CORRECTIONS | Medium | Closures, `nonlocal` and repeated returns hold; the `id()`-keyed `edge_index` sub-point is refuted. |
