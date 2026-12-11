# Pull request 130, read for code style and quality

This review covers pull request 130 at head commit `8b3396a6` (19 commits over `origin/dev`), read in the worktree `/tmp/claude-0/s/426957257020/scratchpad/pr130` (called WT below); every path and line number below is a path and line in WT at that commit. The angle is code smell, layout rules and readability only; design and correctness belong to the two sibling reviews, and a correctness problem is recorded only where the reading ran into one. Standards read: `AGENTS.md` (Imports, File organization, Code comments, Code smells, Performance tests, Explaining work to people), `context/standards/how-we-code.md` and the "One behaviour per test" rule of `context/standards/testing.md`. Read in full (READ): every new Python module under `src/vfs` (`cli.py`, `url.py`, `steps.py`, `decisions.py`, `judging.py`, `embedding/spec.py`, `mcp/adapter.py`, `mcp/serve.py`, `mcp/schemas.py`, `mcp/cli.py`, `mcp/resources.py`, `mcp/uri.py`, `mcp/__main__.py`, `storage/backends/database/judgements.py`) and the whole diff, with the enclosing functions, of every changed Python module and every changed Rust source file. Measurements (EXECUTED): `git diff --stat origin/dev...HEAD -- src crates` (59 files, 10,445 insertions, 1,213 deletions); a stdlib `ast` script over every changed `.py` under `src` giving function length, nesting depth and parameter count against `origin/dev`; `uv run --no-sync ruff check --select C901,PLR0912,PLR0913,PLR0915 --no-fix` over the changed Python files (242 hits, most of them `PLR0913` on signatures that predate the pull request); `git diff origin/dev...HEAD -- tests/lint` (the only change adds six layer rows to `LAYERS`; the allowlist is untouched, so no lint was weakened); an `ast` scan of the 17 new test files. Not reached is listed in the last section.

## Measurements

All numbers are EXECUTED: the `ast` script for lines, depth and parameters, ruff for complexity (C901), branches (PLR0912) and statements (PLR0915). "Code lines" excludes the docstring. Depth counts nested `if`/`for`/`while`/`with`/`try`/`match`.

| Function (WT path:lines) | Lines | Code lines | Depth | Params | Complexity | Branches | Statements | Status |
|---|---|---|---|---|---|---|---|---|
| `src/vfs/mcp/adapter.py:1878-2141` `_from_foreign_reply` | 264 | 255 | 5 | 6 | 45 | 51 | 159 | new |
| `src/vfs/mcp/adapter.py:1658-1841` `_from_native_reply` | 184 | 175 | 3 | 6 | 31 | 32 | 119 | new |
| `src/vfs/mcp/adapter.py:363-518` `_project_rows` | 156 | 147 | 4 | 6 | 20 | 15 | 80 | new |
| `src/vfs/cli.py:338-467` `_handle_serve` | 130 | 128 | 3 | 3 | 25 | 25 | 67 | new |
| `src/vfs/results/render.py:501-630` `_fitted_wire` | 130 | 116 | 3 | 10 | 24 | n/a | 79 | new |
| `src/vfs/mcp/schemas.py:504-624` `_kind_schema` | 121 | 120 | 2 | 1 | 20 | 19 | n/a | new |
| `src/vfs/mcp/adapter.py:237-357` `_project_run` | 121 | 113 | 2 | 5 | 15 | 17 | 64 | new |
| `src/vfs/url.py:40-148` `router_from_url` | 109 | 89 | 3 | 6 | 16 | 18 | 55 | new |
| `src/vfs/mcp/serve.py:604-704` `_build_verbs_server` | 101 | 92 | 0 | 6 | 13 | n/a | n/a | new |
| `src/vfs/mcp/adapter.py:1112-1209` `_build_media_and_links` | 98 | 88 | 4 | 6 | 16 | 15 | 62 | new |
| `src/vfs/mcp/schemas.py:651-735` `_parse_param` | 85 | 84 | 3 | 3 | 40 | 39 | n/a | new |
| `src/vfs/mcp/resources.py:81-165` `read_resource` | 85 | 77 | 3 | 4 | 23 | 23 | 63 | new |
| `src/vfs/base.py:2372-2454` `_admit` | 83 | 73 | 3 | 5 | 18 | 18 | n/a | new |
| `src/vfs/mcp/serve.py:155-230` `_validate_config` | 76 | 62 | 2 | 11 | 20 | 20 | 58 | new |
| `src/vfs/shell/host.py:381-453` `_driven` | 73 | 64 | 4 | 6 | 13 | 14 | 55 | grown (was 63 lines, depth 3) |
| `src/vfs/base.py:3129-3233` `_route_entry_batch` | 105 | 78 | 2 | 8 | 15 | 14 | n/a | grown (was 82 lines, 7 params) |
| `src/vfs/base.py:2971-3071` `_route_two_path` | 101 | 77 | 2 | 7 | 13 | n/a | n/a | grown (was 79 lines) |
| `src/vfs/base.py:3235-3332` `_route_edge_batch` | 98 | 77 | 2 | 9 | 15 | 15 | n/a | grown (was 81 lines) |
| `src/vfs/storage/backends/database/point_reads.py:143-228` `read_bounded_row` | 86 | 68 | 2 | 9 | n/a | n/a | n/a | new |
| `src/vfs/storage/backends/database/trash.py:330-395` `restore_plan` | 66 | 50 | 3 | 11 | n/a | n/a | n/a | new |

| Module | Lines at head | Lines on `origin/dev` |
|---|---|---|
| `src/vfs/base.py` | 3,777 | 3,357 |
| `src/vfs/mcp/adapter.py` | 2,141 | 151 |
| `src/vfs/storage/backends/database/backend.py` | 1,878 | 1,684 |
| `src/vfs/results/render.py` | 1,417 | 1,119 |
| `src/vfs/results/envelope.py` | 1,122 | 939 |
| `src/vfs/mcp/serve.py` | 928 | 0 |
| `src/vfs/mcp/schemas.py` | 876 | 0 |
| `src/vfs/steps.py` | 846 | 0 |
| `src/vfs/cli.py` | 660 | 0 |
| `src/vfs/storage/backends/database/judgements.py` | 567 | 0 |

Tests (EXECUTED, `ast` scan of the 17 new test files): 197 test functions are added across `tests/`; 74 of them have `_and_` in the name. The longest are `tests/test_cli.py:170` `test_serve_http_flags_key_files_and_python_m_delegation` (351 lines, 34 asserts), `tests/mcp/test_serve.py:1188` `test_attestation_is_request_local_and_never_a_tool_argument` (339 lines, 35 asserts), `tests/test_cli.py:583` `test_sh_one_shot_repl_and_rebuild` (241 lines, 41 asserts), `tests/mcp/test_serve.py:299` (239 lines) and `tests/mcp/test_inverse.py:472` (238 lines).

## Findings, most severe first

### Q1. `_Admitted.refusal` and `_Admitted.proof_refusals` carry replayed successful answers

Severity: High. Place: `src/vfs/base.py:272-279` (the type), `:2417-2419`, `:2439-2441`, `:2454` (the producers), and the five consumers `:2520`, `:2598`, `:3063`, `:3225`, `:3324`.

Rule: AGENTS.md, Code smells: "A smell is a hint to look closer". The smell is a name that states the opposite of what the field holds.

Evidence (READ). The class docstring is "The result of ``_admit``: either a whole-call refusal, or kept slots plus proof refusals." and the fields are `refusal: A | None = None` and `proof_refusals: tuple[tuple[int, A], ...] = ()`. In `_admit`, `settled` collects the stored answers a replay lookup found for a keyed resend: `settled.append((idx, as_answer(found, answer)))` (`:2417`). A replay hit is the first send's answer, which is a success in the ordinary case. When every slot hits, line 2419 returns `_Admitted(refusal=_combine_answers(op, answer, [r for _, r in settled]))`: the "refusal" is the merged successful answer. Lines 2439-2441 build `prior = sorted([*settled, *proof_refusals], key=lambda item: item[0])` and return `_Admitted(refusal=_combine_answers(op, answer, [r for _, r in prior]))`, and line 2454 returns `_Admitted(kept=tuple(kept), proof_refusals=tuple(prior))`, so `proof_refusals` holds replayed successes beside the rights refusals. Every consumer then reads `if admitted.refusal is not None: return admitted.refusal`.

Why the shape is not justified (INFERRED). The type was written for the rights-proof case and the replay case was folded into the same two fields. The behaviour may be right; the names are wrong, and a later change that treats `refusal` as a failure (logging it, counting it, mapping it to an error status, asserting `not refusal.success`) would be wrong for every fully replayed call. The local `proof_refusals` list inside `_admit` and the field of the same name hold different sets, which is a second trap in one function.

Proposed rewrite. Name the fields for what they hold: `answer: A | None` ("the whole call is already answered: a refusal or a replay") and `settled: tuple[tuple[int, A], ...]` ("slots answered before dispatch: replays and rights refusals"), and state both cases in the docstring. Consumers become `if admitted.answer is not None: return admitted.answer`.

### Q2. Every verb states its arguments twice, as a `call` dict and as keyword arguments, and six sites patch the dict by hand

Severity: Medium. Place: `src/vfs/base.py`, every public verb (the `call: dict[str, object] = {...}` lines at `:1009`, `:1041`, `:1079`, `:1124`, `:1234`, `:1319`, `:1394`, `:1450`, `:1502`, `:1537`, `:1584`, `:1630`, `:1684`, `:1721`, `:1766`, `:1834`, `:1922`, `:2004`, `:2080`, `:2203`, `:2241`, `:2268`, `:2288`, `:2306`, `:2328`, `:2347`) and the patch sites `:1019`, `:1340`, `:2210`, `:3124`, `:3163`, `:3268`.

Rule: AGENTS.md, Code smells: "Duplicated code" and "shotgun surgery".

Evidence (READ). `read` builds `call = {"path": path, "paths": paths, "columns": columns, "authority": authority, "range": range}`, then normalises the range and writes it back, `call["range"] = byte_range` (`:1019`), and then passes both: `self._route_single("read", Rows[EntryRow], path, paths, call=call, columns=columns, authority=authority, range=byte_range)` (`:1020-1022`). The dict is what a policy's step is built from (`steps.build(op, effective_call, ...)` at `:2446`); the keyword arguments are what the storage receives. The same value therefore travels twice, and wherever a route normalises an argument the dict is mutated at a distance so the two copies agree: `call["edits"] = ops` (`:1340`), `call["cwd"] = directory.path` (`:2210`, one line after the same assignment to `asked["cwd"]`), `call["moves" if op == "move" else "copies"] = operations` (`:3124`), `call["entries"] = rows` (`:3163`), `call["edges"] = listed` (`:3268`). The expression `"moves" if op == "move" else "copies"` appears a second time at `:3051`.

Why the shape is not justified (INFERRED). It came from adding the policy step beside routes whose signatures already existed. The cost is concrete: a normalisation added to a route without the matching `call[...] = ...` line makes a policy judge one value while the storage acts on another, and nothing in the types links the two. The dict is typed `dict[str, object]` and is handed down as `Mapping` in `_admit` but mutated by three routes below the verb that built it.

Proposed rewrite. Carry one value. Either the route receives the normalised arguments only and `_admit` builds the step from what is about to be dispatched, or the verb builds the typed step once (the step classes already name every field) and the route derives the storage keywords from it. At the least, make each route return the normalised mapping instead of mutating the argument it was given.

### Q3. Four batch routes repeat the same admit, dispatch and merge tail

Severity: Medium. Place: `src/vfs/base.py:2586-2604` (`_dispatch_grouped_paths`), `:3051-3071` (`_route_two_path`), `:3214-3233` (`_route_entry_batch`), `:3316-3332` (`_route_edge_batch`).

Rule: AGENTS.md, Code smells: "Duplicated code".

Evidence (READ). Each route ends with the same five steps. From `_dispatch_grouped_paths`: `admitted = await self._admit(op, answer, call, plan=plan, narrow=partial(_narrow_batch_call, call, "paths", paths, item_mounts, sites=sites, verb=op))`, `if admitted.refusal is not None: return admitted.refusal`, `results = await gather_settled(self._dispatch_read(slot.mount, op, answer, self._listing, authority=authority, **slot.arguments) for _, slot in admitted.kept)`, `return _merge_slots(op, answer, len(plan), [i for i, _ in admitted.kept], results, admitted.proof_refusals)`. `_route_entry_batch` repeats it with `"entries", rows` and `self._dispatch_entry`; the other two with `batch_key, operations` and `"edges", listed`. Each route also gained a parallel list `item_mounts: list[Path] = []` filled inside its loop (`:2549`, `:3002`, `:3169`, `:3273`) only to feed `_narrow_batch_call`, and `_merge_slots` takes six positional arguments of which three are read off `admitted` and `plan` at every call.

Why the shape is not justified (INFERRED). Admission was added to each route in turn. The three grown routes are now 98 to 105 lines each (Measurements), and a change to how refusals merge must be made four times.

Proposed rewrite. One method, for example `async def _admit_and_dispatch(self, op, answer, call, plan, narrow, dispatch) -> A`, holding the tail once; `_merge_slots(op, answer, plan, admitted, results)` taking the two objects instead of three projections of them; and the mount of each item carried on the item (or computed in `_narrow_batch_call` from `sites`) so the parallel list goes.

### Q4. `_kind_schema` and `_parse_param` are two hand-kept chains over the same kinds, and both treat any unlisted kind as `edges`

Severity: Medium. Place: `src/vfs/mcp/schemas.py:504-624` and `:651-735`; a third chain at `src/vfs/steps.py:807-831` (`_convert_field`).

Rule: AGENTS.md, Code smells: "Duplicated code"; how-we-code.md: "One ingress table."

Evidence (READ, EXECUTED for the numbers). `_kind_schema` is 121 lines of `if kind == ...: return {...}` and ends with a comment in place of a test: `# kind == "edges"` then `return {"type": "array", "items": {...}}` (`:609-624`). `_parse_param` (complexity 40, the second highest in the diff) ends `if kind == "pairs": return _parse_pairs(label, value)` then `return _parse_edges(label, value)` (`:733-735`). Neither default is guarded, so a kind added to `ParamKind` without a branch here is published with the `edges` schema and parsed as edges, with no failure at import. The item shapes are stated three times each: the key sets `_ENTRY_WIRE_KEYS` and its siblings (`:70-73`), the `properties` of the schema (`:553-624`), and the `item.get(...)` calls in `_parse_entries`, `_parse_edits`, `_parse_pairs`, `_parse_edges`, which also share one preamble (list check, loop, `Mapping` check, extra-key check). The message `"must be a 20-hex vid or '{ABSENT}'"` (`:680`, `:690`) hardcodes 20 while `VID_LENGTH` is imported and used on line 65.

Why the shape is not justified (INFERRED). The table of kinds is the one ingress table; the wire layer re-derives its facts by hand in two places instead of reading one row per kind.

Proposed rewrite. One mapping `kind -> (schema builder, parser)` built beside `ParamKind`, looked up in both functions, with a test that its keys equal `get_args(ParamKind)`; failing that, end both chains with `assert_never(kind)`. One declaration per item shape (name, type, required) from which the key set, the schema and the parser are derived. Format the vid message from `VID_LENGTH`.

### Q5. The forward half of the adapter repeats one projection skeleton three times and one closure three times

Severity: Medium. Place: `src/vfs/mcp/adapter.py:363-518` (`_project_rows`), `:521-602` (`_project_graph`), `:605-685` (`_project_grants`), `:237-357` (`_project_run`).

Rule: AGENTS.md, Code smells: "Duplicated code", "long methods".

Evidence (READ). Three `accept` closures at `:452-471`, `:556-582` and `:643-660` have the same body: take the block's new indices, serialise them, add the comma separator, compare the delta with `available`, and update it through `nonlocal available`. Each `_project_*` repeats the same sequence around it: build the payload, compute `_warning_reserve`, set `available = budgets.payload_bytes - _compact_bytes(payload) - warning_reserve`, call `_append_bounded_errors`, fit, compute the elided count, call `_admit_extras`, `_append_elided_warning`, `_reply`. Inside `_project_rows` the call to `fit_result(...)` is written three times within 45 lines with near-identical arguments (`:378-385`, `:398-406`, `:412-420`), and a fourth time at `:473`, and inside `_project_run` the terminal-row block is written twice (`:277-284` and `:344-351`). None of `_project_run`, `_project_rows`, `_project_graph`, `_project_grants`, `_project_outcome` has a docstring.

Why the shape is not justified (INFERRED). Each answer type was projected in turn by copying the last. `_project_rows` is now 156 lines with 80 statements, and a change to the byte accounting (the separator rule, the reserve) has three closures to reach.

Proposed rewrite. One small class, for example `_ByteLedger(available)` with `admit(serialised: bytes) -> bool`, used by all three; one `_project_fitted(answer, payload_key, items, serialise, ...)` holding the skeleton, with each answer type supplying its item list and serialiser; one local helper for the repeated `fit_result` call.

### Q6. The inverse half is two functions of 264 and 184 lines with no docstring, and the longer repeats its own branches

Severity: Medium. Place: `src/vfs/mcp/adapter.py:1878-2141` (`_from_foreign_reply`), `:1658-1841` (`_from_native_reply`).

Rule: AGENTS.md, Code smells: "long methods", "deep nesting", "Duplicated code".

Evidence (EXECUTED for the numbers, READ for the rest). `_from_foreign_reply` has 159 statements, 51 branches, complexity 45 and nesting depth 5, the highest of each in the diff; `_from_native_reply` has 119 statements and complexity 31. Neither has a docstring. In `_from_foreign_reply` the construction `EntryRow(path=row_path, kind="file", content=..., source="text", mime_type="text/plain", size_bytes=len(....encode("utf-8")))` is written at `:1927`, `:1980`, `:2085`, `:2097`, with two media variants of the same call at `:2009` and `:2068`; the image and audio decode branch (`:1994-2016`) and the resource-blob branch (`:2053-2075`) are the same code; the block preamble (normalise the block, check its type) opens three separate loops (`:1720-1728`, `:1906-1910`, `:1955-1963`). Across the two functions the over-budget refusal `"block {b_idx}: media block budget exceeded"` is built twice (`:1805-1811`, `:1857-1864`), as is the over or invalid branch after it (`:1813-1821`, `:1866-1874`), and `classified(ErrorKind.truncated, detail=..., severity=Severity.warning)` is spelled out at ten sites (`:1542`, `:1565`, `:1741`, `:1807`, `:1816`, `:1860`, `:1871`, `:1896`, `:1939`, `:2115`).

Why the shape is not justified (INFERRED). A wire decoder is a dispatch on block type, which reads best as one small function per block type and a loop that calls them. Written as one body, the function cannot be read without holding about ten mutable locals (`media_count`, `media_raw_bytes`, `rows`, `errors`, `row_index`, and so on) across 250 lines.

Proposed rewrite. `_text_row(path, text)` for the repeated `EntryRow`; `_truncated(detail)` for the repeated warning; one `_decode_media_block(block, budgets, ledger) -> _Decoded` shared by the image, audio and blob branches and by both halves; a per-block-type function table; a docstring on each of the two entry functions saying what a native and a foreign reply are.

### Q7. Heterogeneous records travel as bare tuples and two-element lists, decoded by position

Severity: Medium. Places, all in one finding: `src/vfs/mcp/adapter.py:776-784` and `:819-820`; `src/vfs/results/envelope.py:1094-1116`; `adapter.py` `_build_media_and_links` (`:1112`) and its unpack sites `:278`, `:345`, `:387`, `:408`, `:423`, `:512`; `adapter.py` `_parse_media_meta`, `_decode_strict_standard_b64` (`:1411`), `_decode_legacy_urlsafe_b64` (`:1429`), `_decode_foreign_media`, `_attach_legacy_data`, `_unpack_wire_reply`, `_resolve_native_media_target`; `src/vfs/results/render.py:276-630` (thirteen positional `FittedAnswer(...)` constructions); `src/vfs/mcp/cli.py:97` (`validate_cli_arguments`); `src/vfs/cli.py:170` and `:228`; `src/vfs/mcp/auth.py` `_parsed_key_set`; `src/vfs/shell/host.py` (`span: tuple[str, int, int] | None`) with `crates/vfs-core/src/shell_binding.rs:100`; `src/vfs/storage/backends/database/trash.py:408` and `:554`; `src/vfs/storage/protocol.py` `open_postures`.

Rule: AGENTS.md, Code smells: "positional indexing that decodes a hidden field of a heterogeneous structure (`parts[2]` where the 2 secretly means "kind"; name the structure instead)". how-we-code.md: "Small named types over bare tuples. A heterogeneous record is a `NamedTuple` or a frozen model, never `parts[2]`".

Evidence (READ). The plainest case is `excess: dict[Severity, list[int]] = {Severity.error: [0, 0], ...}` followed by `excess[tier][0] += weight` and `excess[tier][1] += groups` (`adapter.py:783-784`, repeated at `:819-820`), where index 0 means "errors folded" and index 1 means "groups folded"; `envelope.py:1094-1116` holds the same structure with `excess[tier][0] += len(members)` and `excess[tier][1] += 1`. `_build_media_and_links` returns a 4-tuple of which no call site uses every field: three unpack it as `extra_blocks, _, _, _` (`:278`, `:387`, `:423`), one as `extra_blocks, _, _, suppressed_pos` (`:408`), two as `extra_blocks, media_elided, links_elided, _` (`:345`, `:512`). `_parse_media_meta` returns `tuple[str, str, Path, int | None, int | None] | ResultError`. The two base64 decoders return `tuple[bytes | None, str | None, bool]` where the bool means "over budget". `FittedAnswer` is a documented six-field `NamedTuple`, but it is built by position everywhere: `FittedAnswer("write: nothing to do", (), (), None, False, None)` (`render.py:276`), `FittedAnswer(errors_text, (), (), None, False, hint)` (`:294`), so the meaning of each `()`, `None` and `False` is recovered by counting. `Block(label, 1, (), (node_index[root],), ())` in the same file has three positional tuples in a row. `validate_cli_arguments` returns `tuple[str, str, int | None] | Run`. `_resolve_storage_args` returns a 4-tuple and `_parse_key_entries` returns `(key_spec, is_mapping)` where the flag repeats what the union type of `key_spec` already says, after which the code asserts the type the flag implies (`cli.py:292`, `:297`). `_parsed_key_set` returns `(keys, by_kid | None)` of which one side is always empty. The terminal span crosses from Rust as `Option<(String, u64, u64)>` although the Rust side has the named struct `TerminalSpan`, and Python annotates it `tuple[str, int, int]`. The trash `judge` callback returns `tuple[tuple[ResultError, ...], RestorePlan | None]` although `RestorePlan` already has a `refusals` field.

Why the shape is not justified (INFERRED). Each tuple was the shortest way to add one more return value. The repository rule names this exact shape, and dev follows it (`ResolvedPath`, `ParamSpec`, `_FanoutPlan`).

Proposed rewrite. `@dataclass class _Excess: errors: int = 0; groups: int = 0`, shared by `adapter.py` and `envelope.py` (or `bound_wire_errors` reused outright); `NamedTuple`s for the media build result, the decoded media, the parsed media meta and the storage arguments; `FittedAnswer` built with keywords, or through two constructors `FittedAnswer.whole(text, ...)` and `FittedAnswer.cut(text, ...)`; `validate_cli_arguments` returning a small `CliCall`; the span as a frozen dataclass built at the binding seam; the trash `judge` returning the plan alone.

### Q8. New code reaches across package boundaries into private names, and three kernel methods are private in name only

Severity: Medium. Places: `src/vfs/mcp/adapter.py:76-77` (`_sanitize_bytes`, `_sanitize_error_bytes` from `vfs.results.envelope`), `:89` (`_hint_of` from `vfs.results.render`), `:1674` (`cls._row_type()`), `:1683` (`cls._from_payload_indexed(payload)`); `src/vfs/mcp/serve.py:68` and `src/vfs/cli.py:25` (`_principal_id` from `vfs.authority`); `serve.py:175` (`fs._configured_default_authority()`); `src/vfs/mcp/cli.py:172` (`fs._shell_deadline_ms()`); `src/vfs/mcp/resources.py:127` (`fs._read_bounded(...)`); `src/vfs/mcp/__main__.py:7` (`from vfs.cli import _main_serve`); `src/vfs/shell/host_components.py:26` (`_TERMINAL_COLUMNS` from `vfs.shell.terminal`); `src/vfs/judging.py:11` (`from vfs.decisions import log as _log`).

Rule: AGENTS.md, File organization: "This keeps the public surface up top and the plumbing out of the way." A leading underscore is the repository's mark for plumbing.

Evidence (READ, EXECUTED). On `origin/dev` a grep finds five cross-module imports of an underscore name, each between sibling modules (`results.*` from `results.envelope`, `bulk` from `dialects`, `scope` from `paths`). The pull request adds the thirteen uses listed above, ten of them reaching from `vfs.mcp` into another package or into the kernel class (`vfs.results`, `vfs.authority`, `vfs.cli`, `AsyncVirtualFileSystem`). Three of the targets were written in this pull request for the other package: `_shell_deadline_ms`, `_configured_default_authority` and `_read_bounded` are new methods on `AsyncVirtualFileSystem` whose only callers are in `vfs.mcp`. `render.py` shows the mixed state in one file: `render_write_errors` is a public one-line wrapper added over `_render_write_errors` so the adapter can call it, while `_hint_of` is imported raw.

Why the shape is not justified (INFERRED). The names were private when written and the second caller arrived later in the same change. The cost is that an underscore no longer says "safe to change without looking elsewhere": a rename of `_from_payload_indexed` inside `results` breaks `mcp`.

Proposed rewrite. Give each cross-package target a public name and a docstring (`sanitize_bytes`, `hint_of`, `principal_id`, `TERMINAL_COLUMNS`, `Outcome.from_payload_indexed`, `fs.shell_deadline_ms()` and so on), or move the caller's need behind an existing public function. `judging.py` takes its own logger or `decisions.log` under its own name.

### Q9. Several new modules invert the file layout: the public entry point is last, private functions sit above it, and one module files public functions under `# Internal helpers`

Severity: Medium. Places: `src/vfs/results/envelope.py:907` and `:1061-1122`; `src/vfs/mcp/serve.py:855`; `src/vfs/cli.py` (whole file); `src/vfs/steps.py:737-846`; `src/vfs/url.py:27`; `src/vfs/mcp/cli.py:82-97`; `src/vfs/mcp/resources.py:65-78`; `src/vfs/decisions.py:69-118`; `src/vfs/storage/backends/database/judgements.py:60`; `src/vfs/mcp/adapter.py:146`; `src/vfs/base.py:281-327`; `src/vfs/storage/backends/database/backend.py:149-235`.

Rule: AGENTS.md, File organization: "Public API, grouped by concern. Introduce each group with a three-line banner comment" and "Internal helpers last: one trailing `# Internal helpers` banner holding the private `_`-prefixed functions, ordered roughly by first use."

Evidence (READ, EXECUTED by outline grep). `envelope.py` has its `# Internal helpers` banner at line 907; the pull request adds the public functions `severity_tier` (`:1064`), `excess_error_summary` (`:1073`) and `bound_wire_errors` (`:1084`) below it, after private helpers, with the private constant `_WIRE_SEVERITY_RANK` at `:1061`. `serve.py` has group banners, but its one public function `serve` is the last definition (`:855`) after about 30 private ones. `cli.py` has no banner at all; `main` is the last of 23 definitions and the only one that is public. `steps.py` has no `# Internal helpers` banner: the private `_is_under`, `_canonical_path`, `_paths_of`, `_subtree_of`, `_convert_field` (`:737-831`) sit between the public `build_params` and the public `build` (`:834`). `url.py` puts `_parse_url` above `router_from_url`. `mcp/cli.py` has no banner and puts `_has_surrogate` and `_safe_key` above its public functions. `resources.py` puts four private error builders between two public functions. `decisions.py` puts `_validate_covers` and `_validate_function` between the public classes `Decision` and `Policy`, and its first groups have no banner. `judgements.py` puts `_with_gate` above the public surface. `adapter.py` puts the private `_check_int_range` above the first banner and has private helpers in every group with no trailing helpers banner. `base.py` and `backend.py` place new private module-level functions (`_narrow_batch_call`, `_combine_answers`, `_merge_slots`; the eleven `_keyed_*`) above the class that is the module's public surface.

Why the shape is not justified (INFERRED). Each file was written in definition-before-use order, which Python does not need. The rule exists so the public surface of a module is found at the top; in `serve.py` and `cli.py` it is found by scrolling to the end. The `envelope.py` case is the one that misleads: a function under `# Internal helpers` reads as private.

Proposed rewrite. Move each public function to its group at the top, private functions under one trailing `# Internal helpers` banner; in `envelope.py` move the three public functions and their rank constant above line 907 under a `# Wire error bounding` banner.

### Q10. `src/vfs/cli.py` `_handle_serve` is 130 lines with placeholder defaults, and the CLI restates limits and checks that two lower layers already hold

Severity: Medium. Place: `src/vfs/cli.py:338-467`, `:44-46`, `:181`, `:170-182`, `:340-342`, `:535-537`, `:599-601`.

Rule: AGENTS.md, Code smells: "long methods", "Duplicated code", "magic numbers"; "`assert` narrows, never validates."

Evidence (READ, EXECUTED for the numbers). `_handle_serve` has 67 statements and complexity 25 and is cut into parts by comments "Step 1" to "Step 5" instead of functions. It pre-declares eight locals with values that are never meant to be used, so that both transport branches type-check: `authority: Authority | None = None`, `host = "127.0.0.1"`, `port = 8000`, `issuer = ""`, `audience = ""`, `key_spec: list[str] | dict[str, str] = []`, `is_mapping = False`, `leeway = 0.0` (`:350-357`); the host default is assigned again at `:384`. `_POSTURE_CHOICES = ("none", "list", "read", "add", "contribute", "read_write")` (`:44`) is a hand copy of the levels that `GRANT_LEVELS` already holds, and `assert posture in GRANT_LEVELS` (`:181`) then checks the copy against the original at run time, which is an assert doing a validation's work: under `python -O` a drift between the two is no longer caught. `_MAX_LEEWAY_SECONDS = 300.0` and `_MAX_PUBLIC_KEYS = 8` (`:45-46`) duplicate `vfs.mcp.auth.MAX_LEEWAY_SECONDS` and `MAX_PUBLIC_KEYS`. The same rule is checked in up to three layers: the port range at `cli.py:391-393` and `serve.py:223`; the stdio tools combination in `_parse_tools_spec` (`cli.py:199`) and `_validate_tools` (`serve.py:149`); the leeway at `cli.py:284` and in `auth._checked_leeway`; the key count at `cli.py:287` and in `auth._parsed_key_set`. The prelude "resolve the storage arguments, `if not url: return _err(stderr, prog, "--url (or VFS_URL) is required", EX_USAGE)`, `try: fs = router_from_url(...) except (ImportError, TypeError, ValueError)`" is written three times (`:340-342` with `:443-446`, `:535-537` with `:553-556`, `:599-605`). `_resolve_storage_args` repeats "flag, else environment, then strip" three times. `fs`, `vfs_mcp`, `run` and `token_verifier` are typed `Any` (`:318`, `:470`, `:485`, `:575`). Exit code `1` is a bare literal at `:464`, `:593`, `:614` beside the named `EX_*` codes.

Why the shape is not justified (INFERRED). The file grew flag by flag. The duplicated limits can drift apart, and the wording already has: for the same bad leeway the CLI says "--leeway must be finite and between 0 and 300 seconds" (`cli.py:285`) and the verifier says "a token verifier needs a finite leeway between 0 and ... seconds" (`mcp/auth.py:231`), so which message appears depends on which layer catches it first.

Proposed rewrite. `choices=sorted(GRANT_LEVELS, key=RUNGS.index)` (or the ordered source the levels come from) and no assert; import the two limits from `vfs.mcp.auth`; let `serve()` and the verifier constructor own each check and have the CLI turn their `ValueError` into `EX_USAGE`; one `_open_router(args, prog, stderr) -> AsyncVirtualFileSystem | int`; split `_handle_serve` into `_stdio_settings(args)` and `_http_settings(args)` each returning a frozen dataclass, which removes the eight placeholders; a named `EX_SOFTWARE` (or the existing constant that fits) for `1`.

### Q11. `mcp/serve.py` builds its two servers from two copies of the same handlers, and one expression is written ten times

Severity: Medium. Place: `src/vfs/mcp/serve.py:538-601` (`_build_cli_server`), `:604-704` (`_build_verbs_server`).

Rule: AGENTS.md, Code smells: "Duplicated code".

Evidence (READ, EXECUTED for the count). `on_list_resources`, `on_list_resource_templates`, `on_read_resource` and the closing `return Server(name=fs.name or "vfs", ...)` are the same text at `:572-601` and `:675-704`. `grep -c "_effective_authority(ctx"` gives 10: the expression `_effective_authority(ctx, _request_auth_for(ctx, stdio_auth=stdio_auth), transport=transport)` is written out in every handler. `_serve_stdio` re-derives at `:791-793` what `_admits_cli` (`:485`) already answers. `_validate_config` takes 11 parameters.

Why the shape is not justified (INFERRED). The second server was written by copying the first. A change to resource handling (for example a new argument to `read_resource`) must be made twice, and the two copies are 100 lines apart.

Proposed rewrite. One `_resource_handlers(fs, authority_of)` returning the three handlers, one `_new_server(fs, **handlers)`, and one closure `authority_of = partial(...)` built once per server.

### Q12. One fact is stated in several places across the new MCP modules

Severity: Medium. Places: the media switch at `src/vfs/mcp/adapter.py:1086`, `:1128`, `:1672`, `:1953` and `src/vfs/mcp/cli.py:175`; `_LISTING_OPS` (`adapter.py:141`) and `_PAGEABLE_OPS` (`serve.py:100`); `_KNOWN_REVISIONS` (`adapter.py:132` and `schemas.py:55`) with the two "unknown MCP protocol revision" messages (`adapter.py:1025`, `schemas.py:482`); the wire keys at `adapter.py:1104-1108` and `:1228-1230`; JSON-RPC codes at `serve.py:307`, `:329`, `:335`, `:338`, `:561`, `:633` and `resources.py:66`, `:70`, `:74`, `:78`, `:95`; the deadline in `mcp/cli.py` `CLI_DESCRIPTION`; `_ALLOWED_KEYS` in `mcp/cli.py`.

Rule: AGENTS.md, Code smells: "Duplicated code", "magic numbers"; how-we-code.md: "Constants are named, placed and explained."

Evidence (READ, EXECUTED by grep). `media_enabled = budgets.media_blocks > 0 and budgets.media_block_bytes > 0 and budgets.media_bytes > 0` is the same line four times in `adapter.py` and a fifth time inline in `mcp/cli.py:175`; `WireBudgets` is a class this pull request owns. `frozenset({"ls", "tree", "glob"})` has two names in two modules. `_KNOWN_REVISIONS` is defined twice from the same two sets, and the refusal for an unknown revision is worded twice. The forward half writes the literals `"dev.vfs/path"`, `"dev.vfs/version"`, `"dev.vfs/row"`; the inverse half reads them through `_META_PATH`, `_META_VERSION`, `_META_ROW` defined 120 lines later; `"vfs.blocks"`, `"vfs.rollup"`, `"vfs.quarantine"` are repeated literals in `adapter.py` and `envelope.py`. `-32602` appears at eight raise sites and `-32603` at three with no name. `CLI_DESCRIPTION` says "up to 10000 ms" as text while `WIRE_DEADLINE_MS` holds the number. `_ALLOWED_KEYS` restates the keys of `CLI_INPUT_SCHEMA["properties"]`.

Why the shape is not justified (INFERRED). Each module was written to stand alone. A wire key or code that is a literal in the writer and a constant in the reader is the classic way for the two halves of a codec to drift.

Proposed rewrite. `WireBudgets.media_enabled` as a property; one `LISTING_OPS` in `vfs.ops`; one `KNOWN_REVISIONS` and one `require_known_revision` in `schemas.py`; the `dev.vfs/*` and `vfs.*` keys as module constants above the first banner, used by both halves; `INVALID_PARAMS = -32602` and `INTERNAL_ERROR = -32603` (or the SDK's own names, if it exports them); the description formatted from `WIRE_DEADLINE_MS`; `_ALLOWED_KEYS = frozenset(CLI_INPUT_SCHEMA["properties"])`.

### Q13. Byte reserves and offsets in the adapter are bare numbers with no stated meaning

Severity: Medium. Place: `src/vfs/mcp/adapter.py:141-143`, `:315`, `:317-318`, `:706`, `:868`; `src/vfs/mcp/cli.py` (`64`, `61`, `extra[:5]`).

Rule: how-we-code.md: "a reserve or ceiling carries a two-line comment saying what it holds back". AGENTS.md, Code smells: "magic numbers".

Evidence (READ). `_EXCESS_RESERVE: Final = 850` has no comment and no docstring, while its neighbours above it each have a docstring line. The projection maths subtracts and adds unnamed amounts: `- 128` (`:315`), `max(4, stream_limit)` (`:317-318`), `- 16` (`:706`), `+ 16` (`:868`), and `+ 2`, `+ 3`, `- 2` in the clip arithmetic. In `mcp/cli.py` a key is cut at `64` characters with `61` kept before an ellipsis, and `extra[:5]` caps how many unknown keys a refusal names.

Why the shape is not justified (INFERRED). These numbers encode sizes of JSON framing (quotes, commas, an envelope) that were measured once. Without a name, none of them can be checked against the thing it measures, and `850` cannot be told from a guess.

Proposed rewrite. Name each (`_ENVELOPE_FRAMING_BYTES`, `_SEPARATOR_BYTES`, `_KEY_ECHO_CHARS`, `_ELLIPSIS`), derive those that are lengths of literals with `len(...)`, and give `_EXCESS_RESERVE` its two-line comment: what it holds back and how the number was reached.

### Q14. `_fitted_wire` holds five nested closures that share state through `nonlocal`, with the same return written three times

Severity: Medium. Place: `src/vfs/results/render.py:501-630`.

Rule: AGENTS.md, Code smells: "long methods", "long parameter lists", "Duplicated code".

Evidence (READ, EXECUTED for the numbers). The function has 10 parameters, 79 statements and complexity 24. It defines `_reservation` (`:534`), `_cut_with_fallback` (`:543`) containing `_with_extras` (`:555`, `nonlocal body_len, kept_blocks, extra_len`), `_take` (`:595`, `nonlocal remaining`) and `_checked` (`:612`, `nonlocal rejected_by_accept, accepted_prefix`). The "whole answer" return `FittedAnswer(whole, prim, sec, next_after, False, hint)` is written at `:579`, `:587` and `:630`, and the "cut" return `FittedAnswer(text, cut.kept_indices, cut.kept_secondary_indices, out_next, True, hint)` at `:606`, `:626` and `:628`. The parameter of `_cut_with_fallback` named `gate` (`:545`) is a predicate over blocks, in a codebase where "gate" otherwise means the rights gate. In the same file, `edge_index: dict[int, int] = {id(edge): i for i, edge in enumerate(graph.edges)}` (`:1203`) keys a lookup by object identity.

Why the shape is not justified (INFERRED). The closures exist to let `cut_body`'s `accept` callback see running totals. The totals are a small object's state; as `nonlocal` counters across three nesting levels, the order in which they change cannot be read off the code.

Proposed rewrite. A private `_WireFit` class holding the counters with `with_extras(block)`, `take(block)`, `checked(block)` as methods; two local constructors `whole()` and `cut_at(cut)` for the repeated returns; rename `gate` to `accept_block`; key `edge_index` by position while enumerating instead of by `id()`.

### Q15. `steps._paths_of` is a type switch over the step classes, closed only by an `assert`, and the module's own "adding a verb" note leaves it out

Severity: Medium. Place: `src/vfs/steps.py:753-797`, `:732` (`_SUBTREE_VERBS`), `:807-831` (`_convert_field`), and the module docstring.

Rule: AGENTS.md, Code smells: "shotgun surgery", "feature envy"; "`assert` narrows, never validates."

Evidence (READ). `_paths_of` dispatches with `isinstance(step, ...)` over the 26 classes; the `MoveStep` and `CopyStep` branches (`:763-770`) are the same code; the function ends with `assert isinstance(step, (TreeStep, ... ))` naming the ten classes that take the default branch (`:782-796`), which is the only thing that notices a class missing from the switch, and it is gone under `python -O`. `_subtree_of` reads a separate table `_SUBTREE_VERBS`. The module docstring says what adding a verb means and names the class and `STEPS`; it does not name `_paths_of` or `_SUBTREE_VERBS`. `_convert_field` special-cases one row by its name: `if kind == "path_seq" or (kind == "str_seq" and row_name == "paths")` (`:816`). The rows for `ext`, `ext_not`, `globs`, `globs_not` and `case_mode` are written out in full in each of `GlobStep`, `GrepStep` and `SearchStep` (`:484-486`, `:502-506`, `:547-550`) although the module already has row factories (`_columns`, `_targets`) for other shared rows. The `# noqa: TC001` and `# noqa: TC003` marks on five imports carry no reason; the reason is that `get_type_hints` resolves them at run time.

Why the shape is not justified (INFERRED). Which paths a step touches is a fact about the step class, and the 26 classes are otherwise uniform and declarative. Kept in a separate switch, the fact is one more place to edit per verb, guarded by a statement the optimiser removes.

Proposed rewrite. A class-level declaration on each step (for example `path_fields: ClassVar[tuple[str, ...]]` and `subtree: ClassVar[bool]`, or a `touched()` method with the default on `Step`), read by one generic `_paths_of`; a test that every class in `STEPS` declares it replaces the assert. Mark the path-sequence rows by kind, not by the name `"paths"`. Add `_filters()` row factories for the five shared rows. One comment line above the imports saying why they are run-time imports.

### Q16. The trash verbs take a `judge` callback through an XOR of parameters enforced by `assert`, and keep a branch only tests reach

Severity: Medium. Place: `src/vfs/storage/backends/database/trash.py:398-475` (`restore_rows`, with `:408`, `:438`, `:453`), `:545-610` (`destroy_rows`, with `:554`, `:596`, `:598`, `:603`), `:489` (`DestroyPlan`).

Rule: AGENTS.md, Code smells: "`assert` narrows, never validates"; "dead code".

Evidence (READ, EXECUTED for the callers). `restore_rows` takes `judge: Callable[[AsyncSession], Awaitable[tuple[tuple[ResultError, ...], RestorePlan | None]]] | None = None` beside the older `hint` parameter; when `judge` is `None` the code runs `assert hint is not None` (`:438`). No ingress gate refuses the "neither given" call before that line, so the assert is the check. A grep for callers shows `src/` always passes `judge=` (`backend.py:1116`, `:1147`); the judge-less branch of both functions is reached only from `tests/storage/database/test_coherence.py:363`, `:394`, `:428`, `:636`. `DestroyPlan(refusals, root_id, members, cutoff)` models three different outcomes in one product type, and its consumer recovers the variant with `assert plan is not None`, `assert plan.root_id is not None`, `assert plan.cutoff is not None` (`:596-603`). `classified(ErrorKind.permission_denied, path)` is built three times in `destroy_plan`.

Why the shape is not justified (INFERRED). The second path was kept so existing tests would run unchanged. It leaves two ways to call each function, one of them not production code, and a parameter combination that fails with `AssertionError` or, under `-O`, later with an `AttributeError`.

Proposed rewrite. Make `judge` required and move the four tests to it (or to a small test helper that builds the default judge); return the plan alone from `judge`, since it carries its refusals; split `DestroyPlan` into `DestroyRefused(refusals)` and `DestroyReady(root_id, members, cutoff)` so no field is optional.

### Q17. A verb's keyword list now lives in five places, six of the eleven `_keyed_*` functions are identities, and "gate" names three things in one method

Severity: Medium. Place: `src/vfs/storage/backends/database/backend.py:149-235` (`_keyed_*`, `_KEYED_CALLS`), the storage methods that use them, and `src/vfs/storage/backends/database/judgements.py`.

Rule: AGENTS.md, Code smells: "shotgun surgery", "speculative generality".

Evidence (READ). For one verb, say `mkdir`, the keyword list `path, parents, exist_ok` is written in the `DatabaseStorage.mkdir` signature (`backend.py:1166`), in `_keyed_mkdir`, in `judge_mkdir` (`judgements.py:204`), in `MkdirStep` and in the frozen fixture. The eleven `_keyed_*` functions have no docstring and six of them (`write`, `mkdir`, `move`, `copy`, `mkedge`, `rmedge`) return their keyword arguments unchanged, for example `return {"path": path, "parents": parents, "exist_ok": exist_ok}`. `grant` applies `plain()` to its arguments at the call site (`backend.py:1309`) and `_keyed_grant` applies it again (`:215`). Inside one storage method three different things are called gate: `self._gate` (a resolver of type `GateFor`), a local `async def gate(session)` that returns refusals, and `judged.gate` (a `WriteGate`). `trash.py` renamed its callback parameter to `judge` in this pull request, while `modes.chmod_rows`, `delete_rows` and the topology functions still call the same kind of callback `gate`. `who = self._named(authority)` was introduced, but `authority` still travels beside it: `restore_rows(authority=authority)` and `destroy_rows(authority=who)` in adjacent methods. The adapter closures turn a `Judged` into three shapes: `list(judged.refusals)`, `judged.refusals`, and `(judged.refusals, judged.plan)`.

Why the shape is not justified (INFERRED). The table was written for the verbs that do reshape their arguments and then filled in for the rest. A new parameter on a verb is now five edits, and a missed one is a `TypeError` at call time from `_ARG_SIGNATURES[op].bind`.

Proposed rewrite. Keep `_keyed_*` only for the verbs that reshape and default the rest to the identity; derive `_ARG_SIGNATURES` and the keyed table from the judge functions' own signatures; pick one name for the refusal callback (`judge`) across `trash.py`, `modes.py` and the topology module; pass `who` only once it exists.

### Q18. The sixteen judgement functions are not uniform where they could be

Severity: Medium. Place: `src/vfs/storage/backends/database/judgements.py:421-495`, `:163-201`, `:123-133`, `:391`, `:333-388`, `:546-560`; `src/vfs/storage/backends/database/rights.py:999-1025`.

Rule: AGENTS.md, Code smells: "Duplicated code".

Evidence (READ). `judge_move` and `judge_copy` share `_judge_transfer`, but `judge_grant`, `judge_revoke` and `judge_set_posture` (`:421-495`) are three copies of "call `grant_judgement(...)`, then `Judged(gate, () if refusal is None else (refusal,))`"; `judge_edit` and `judge_chmod` differ in one argument; `_judge_add_member` and `_judge_remove_member` are the same two lines. `judge_destroy` alone takes an extra positional `trash_days`, so `admit_op` needs a special branch and a second closure (`run_destroy` beside `run`, `:550-567`). `admit_op` contains the line `_ARG_SIGNATURES[op].bind(**arguments)` (`:560`) whose result is thrown away; it is there for the `TypeError` it raises on a bad keyword, and nothing says so. `judge_restore` nests `check` inside which `permit` is defined, with a parameter named `s`. `Judged.gate: WriteGate | None` makes one consumer write `assert judged.gate is not None`. In `rights.py` the new `grant_judgement(..., op: str, ...)` is a switch on a string that every caller passes as a literal, choosing between three fixed argument lists; `clean_principal = None if principal is None else plain(principal)` is written twice in it.

Why the shape is not justified (INFERRED). The functions were lifted one by one from the verbs they came from. The module's value is that every judge has one shape; the exceptions are what a later verb will be copied from.

Proposed rewrite. `_judge_grant_family(op)` and `_judge_gated(op)` factories for the triplicate and the pair; `trash_days` read from `host` (or bound with `partial` when the table is built) so `judge_destroy` fits the table; a named `_refuse_unknown_arguments(op, arguments)` returning a classified refusal instead of a bare `bind`; three small functions `grant_refusal_for_grant`, `..._for_revoke`, `..._for_posture` instead of the string switch.

### Q19. `_Host` passes an argument to `_read` through a mutable flag on `self`

Severity: Medium. Place: `src/vfs/shell/host.py:551`, `:588-593`, `:623-625`.

Rule: AGENTS.md, Code smells: the list's "hint that something may be off"; the shape is hidden temporal coupling.

Evidence (READ). `answer` sets `self._next_read_terminal = bool(args.get("terminal", False))`, calls `await self._read(args["path"], args["open"], args["offset"], args["length"])` inside a `try`, and resets the flag in `finally`. `_read` then does `terminal = self._next_read_terminal`, `self._next_read_terminal = False`, and passes `terminal=terminal` on to `self._files.read(...)`. The flag exists for the length of one call and carries one boolean from a caller to its direct callee.

Why the shape is not justified (INFERRED). `_read` is a method of the same class with one call site in `answer`; a keyword argument does the same with no state. `_answered` (`:456-476`) runs `wait` requests as concurrent tasks on the same host, so any future awaited request type that reads this attribute between the set and the clear would see another request's value; the flag makes that possible where a parameter would not.

Proposed rewrite. `return await self._read(args["path"], args["open"], args["offset"], args["length"], terminal=bool(args.get("terminal", False)))` and a `terminal: bool = False` keyword on `_read`; delete the attribute.

### Q20. Many new tests pin several behaviours each and say so in their names

Severity: Medium. Place: `tests/test_cli.py:170`, `:583`; `tests/mcp/test_serve.py:299`, `:654`, `:982`, `:1188`; `tests/mcp/test_inverse.py:285`, `:472`, `:712`, `:886`; `tests/mcp/test_resources.py:99`, `:281`; `tests/mcp/test_tools.py:46`; `tests/test_url.py:27`; `tests/mcp/test_adapter.py` (24 numbered parts).

Rule: `context/standards/testing.md`: "One behaviour per test. If a test name needs "and", split it."

Evidence (EXECUTED). Of 197 added test functions, 74 have `_and_` in the name. Some uses are natural language (`test_a_call_answers_alike_with_and_without_an_allowing_policy`), but the long ones are lists: `test_serve_http_flags_key_files_and_python_m_delegation` is 351 lines and its own docstring reads "HTTP flags, key rotation, leeway, env fallbacks, flag conflicts, --actor, and python -m vfs.mcp parity"; its body is cut by comments `# 1.` to `# 7.`, the sixth of which reads "Config errors (EX_CONFIG = 78): leeway bounds, >8 keys, missing/oversize/corrupt key files". `tests/test_cli.py` has 16 such numbered comments in all, `tests/mcp/test_inverse.py` 12 and `tests/mcp/test_adapter.py` 24. Names such as `test_serve_edge_helpers_and_missing_extra` and `test_resources_defensive_branches_and_missing_extra` name the lines covered, not a behaviour. `tests/mcp/test_resources.py` has 2 tests in 440 lines and `tests/mcp/test_tools.py` 1 test in 215. `_http_client` is defined twice with the same body (`tests/mcp/test_serve.py:119`, `tests/mcp/test_wire.py:30`).

Why the shape is not justified (INFERRED). The first failing assert in a 351-line test hides every later one, and the failing test's name does not say which of its listed behaviours broke. The same pull request shows the other shape done well (see "What reads well"), so the suite now has two styles.

Proposed rewrite. Each numbered part becomes one test named for its behaviour, with the shared setup (key files, fake `serve`, the HTTP client) as fixtures in `tests/mcp/conftest.py`; where parts differ only in input, a `pytest.mark.parametrize` table with ids.

### Q21. In the Rust shell, `ExecFrame.terminal_stage` means two things, the generic executor names one program, and cleanup is repeated on every exit

Severity: Medium. Place: `crates/vfs-shell/src/machine/shell.rs:384-385`; `crates/vfs-shell/src/machine/exec/command.rs:15`, `:512-521`; `crates/vfs-shell/src/machine/exec/mod.rs:494-496`, `:522`, `:558`, `:573`; `crates/vfs-shell/src/programs/mod.rs:253-292`; `crates/vfs-shell/src/machine/io.rs:216-242`; `crates/vfs-shell/src/programs/text/lines.rs:42-56`.

Rule: AGENTS.md, Code smells: "feature envy", "Duplicated code".

Evidence (READ). The field is documented "Whether this command is the last stage of an executed top-level foreground pipeline." `run_stages` sets it with that meaning. `exec_simple_inner` then replaces it: `let terminal_cat = terminal_stage && !saved.previous.iter().any(|(fd, _)| *fd == 1) && matches!(sh.fds.get(&1), Some(Fd::Terminal(Stream::Stdout))) && name == "cat" && !sh.functions.contains_key(&name) && sh.programs.get(&name) == Some(&ProgramKind::Library);` followed by `std::mem::replace(&mut sh.exec.terminal_stage, terminal_cat)`. From there the same field means "this is an eligible `cat`", and `Prog::is_terminal_stage` documents that second meaning: "Whether this program runs as the eligible terminal plain `cat` stage of the line." The eligibility rule is split across two files: the executor checks the name, the function table and the descriptor; `lines.rs` checks plain flags, one operand, not `-`, not `/dev/`, not empty. The generic command executor now contains the string `"cat"`. The flag is threaded as a positional `bool` beside another positional `bool` (`exec_simple(ctx, sh, simple, staged, terminal_stage)`) and is called `top` in `run_pipeline` and `top_terminal` in `run_stages`. In `cat_terminal_file`, `self.sh.hub.borrow_mut().abort_terminal()` is written on four separate error exits (`mod.rs:269`, `:273`, `:284`, `:288`), and `let (open, bytes): (RequestKey, Vec<u8>) = read;` re-destructures a tuple the `match` just built, which is the only use of the new `RequestKey` import. `Hub::clear_terminal` and `Hub::abort_terminal` have the same two statements in opposite order. The seven new `pub fn` on `Hub` have no doc comment.

Why the shape is not justified (INFERRED). The feature needed one bit to reach one program. Reusing the frame field for a second meaning saved a field and cost the doc comment its truth.

Proposed rewrite. Two names: keep `terminal_stage` for the pipeline fact and add `terminal_capture: bool` (or an enum `StdoutRole { Plain, TerminalCapture }`) set by the executor from a predicate that does not name a program, for example a `ProgramKind`-level "may capture terminal output" flag that `cat` declares. In `cat_terminal_file`, run the body in an inner `async fn` and call `abort_terminal` once on `Err`, or hold a guard whose `Drop` aborts unless `finish` was called. One of `clear_terminal` and `abort_terminal`.

### Q22. Three strict base64 decoders and two patterns for one rule

Severity: Low. Place: `src/vfs/mcp/adapter.py:1251-1252`, `:1407`, `:1411-1426`, `:1429-1449`; `src/vfs/mcp/schemas.py:67`, `:638-648`.

Rule: AGENTS.md, Code smells: "Duplicated code".

Evidence (READ, EXECUTED for the stdlib behaviour). `_decode_strict_standard_b64` and `_decode_legacy_urlsafe_b64` in `adapter.py` differ in the alphabet and are otherwise the same steps; the padding count `pad = 2 if encoded.endswith("==") else 1 if encoded.endswith("=") else 0` is written three times (`:1407`, `:1423`, `:1441`). `schemas.py` has a third decoder, `_decode_strict_base64`, checked by `_STRICT_B64_RE = \A[A-Za-z0-9+/=]+\Z`, while the adapter's `_STD_B64_RE` is `\A[A-Za-z0-9+/]*={0,2}\Z`. The first pattern admits `=` at any position and leaves a misplaced one to `base64.b64decode(..., validate=True)`; on Python 3.13 that call does refuse `ab=c`, `=abc` and `YQ==YQ==`, so the two decoders agree today, by way of the standard library and not of the code.

Why the shape is not justified (INFERRED). Two modules each needed "decode or say why not". Which strings count as valid base64 on the wire is one rule; it is written as two patterns whose agreement rests on a third party.

Proposed rewrite. One `decode_base64(text, *, alphabet, max_bytes) -> Decoded` (a small named result) in one module, one pattern per alphabet, and `_padding_of(encoded)` for the count.

### Q23. Names that say something other than what the thing is

Severity: Low. Places and evidence (READ): `src/vfs/mcp/resources.py:69` `_is_directory(uri)` is named as a predicate and returns an `MCPError` (its siblings are `_not_found`, `_exceeds_budget`, `_unavailable`; `_directory_error` would match none of them less badly than a question does). `src/vfs/judging.py:118` `refused` has the same name as `vfs.results.refused` and a different signature, so `base.py` writes `judging.refused(...)` and `refused(...)` side by side (`:2450` and `:2389`) and `judging.py` imports the other as `results_refused`. `src/vfs/steps.py`: the fields `targets` and `roots` map to the wire name `paths` because `Step.paths` is a derived tuple, so "paths" has two meanings in one class. `T = TypeVar("T")` in `serve.py` and `P = TypeVar("P")` in `judgements.py` are public-named type variables in modules whose other privates carry an underscore. `src/vfs/decisions.py` names its logger `log` where the other modules use `_log`. `src/vfs/mcp/serve.py:397-398` stores one object under two attributes, `self.inner = app` and `self._app: ASGIApp = app`. `src/vfs/mcp/adapter.py` abbreviates throughout the inverse half: `blk`, `btype`, `b_idx`, `w_idx`, `s_idx`, `dec`, `err`, `over`, `rem`, `cand`, `emb`, `ser_nodes`, `kept_g`, `kept_m`, `txt`, `res`, `fb`, `prim`, `sec`; in a 264-line function these are the only handles on the state. `src/vfs/cli.py:206-209` compares `.strip() == SYSTEM_NAME` on one line and unstripped `== ANONYMOUS_NAME` three lines later.

Rule: AGENTS.md, Explaining work to people: "define every term of art the first time it appears"; the same care applies to names.

Proposed rewrite. Rename as noted; spell the abbreviations out once the function is split (Q6).

### Q24. `judging.py`: a stringly typed field, the same log-and-refuse pair written three times, and module-global mutable state

Severity: Low. Place: `src/vfs/judging.py:23-36`, `:45-103`, `:106-115`.

Rule: AGENTS.md, Code smells: "primitive obsession (bare strings/ints/lists where a small type belongs)", "Duplicated code".

Evidence (READ). `Refusal.failed: str | None` holds one of `"raised"`, `"returned"`, `"timeout"`, and `_detail_of` decodes it by comparing strings; the three values are also documented in prose in `result_errors.py`. In `judge`, the "timed out" warning followed by `Refusal(failed="timeout", ...)` appears three times and the "raised" pair three times. `_HELD_LOOP_WARNED: set[str]` is a module-level set that grows by one entry per policy name for the life of the process and is shared by every kernel in it, so a second kernel with a policy of the same name never logs the warning.

Why the shape is not justified (INFERRED). Small as the module is, it is the one place a policy failure is classified, and the three kinds are a closed set.

Proposed rewrite. `Failure = Literal["raised", "returned", "timeout"]` (or a `StrEnum`) used by the field and the docs; two local helpers `_timed_out(policy)` and `_raised(policy, exc)` that log and build the refusal; the "already warned" set kept on the `PolicySet` or the kernel.

### Q25. Undefined terms, numbered step comments, and missing docstrings on the functions that most need them

Severity: Low. Place: `src/vfs/mcp/serve.py:16`, `:30`, `:879`, `:892`; `src/vfs/mcp/adapter.py:237`, `:363`, `:521`, `:605`, `:1658`, `:1878`, and the "Step 1" to "Step 3" comments in `_append_bounded_errors` (`:794`, `:808`, `:815`); `src/vfs/cli.py` "Step 1" to "Step 5" in `_handle_serve` (`:339`, `:420`, `:427`, `:442`, `:448`); `src/vfs/mcp/serve.py:233` (`_check_open_postures`, 50 lines, no docstring); `src/vfs/storage/backends/database/backend.py:149-235`; `src/vfs/shell/budgets.py`.

Rule: AGENTS.md, Explaining work to people: "define every term of art the first time it appears". File organization asks for a module docstring; functions of this size without one leave the code as the only statement of intent.

Evidence (READ). `serve.py` says callers "fail at Layer 2" and refers to "Layer 1" in the module docstring and in the docstring of `serve`; neither term is defined in the file. The six longest functions of `adapter.py` have no docstring (Q5, Q6). Numbered "Step N" comments mark where a function wants to be split. In `shell/budgets.py` the sentence "deadline_ms is a count from 1: a zero deadline ends every cli call 124" is written twice as a literal (`:92`, `:112`).

Proposed rewrite. Define the two layers in one sentence each at first use, or replace them with what they are ("the transport's token check", "the kernel's rights check"); one docstring line per projection function; turn each "Step N" into a named function.

### Q26. Small repeated blocks in the remaining new code

Severity: Low. Places and evidence (READ): `src/vfs/decisions.py:271-301`: `in_line`, `within` and `consulting` are three context managers with the same body around a different field of `CallContext`. `src/vfs/mcp/auth.py`: `_decode_by_kid` and `_decode_sequence` each spell out the same seven-argument `jwt.decode(...)`; the range-check message is duplicated. `src/vfs/url.py:94-139`: the storage is constructed with the same four or five keywords at four sites, `mod = (exc.name or "").split(".", 1)[0]` is written twice, and so is the "invalid database URL" message. `src/vfs/mounts.py`: `admits_refusal` and `replay_lookup` repeat the comprehension that strips `request_key` and the `TransportError` to `backend_unavailable` block. `src/vfs/shell/terminal.py:61-74`: `release_candidate` is `discard_open` without the key test; `clear_active_capture` and `restore_active_capture` (`:97-104`) hand a `Token` to the caller where one context manager would pair them. `src/vfs/shell/host.py:350` `_finalize_terminal_capture` calls `capture.release_candidate()` on each of its exits (seven occurrences of the call in the file) where a `try/finally` states it once. `src/vfs/shell/host_components.py`: `if self._capture is not None: self._capture.discard_open(opened)` twice. `src/vfs/mcp/resources.py:111-115` and `:128-141`: the mapping from a failed read to an `MCPError` is written twice. `src/vfs/mcp/cli.py`: `refused_line(classified(ErrorKind.invalid, detail=...))` eight times, while `schemas.py` has an `_invalid` helper for the same thing. `src/vfs/results/envelope.py:1021` `_sanitize_bytes` (complexity 14) repeats its list branch for tuples and its `bytes` branch for `memoryview`. `src/vfs/results/ranking.py` `_sanitized_for_payload` repeats the legs and lexical-stats block. `src/vfs/base.py` `_read_bounded`: `refused("read", ..., answer=Rows[EntryRow])` five times. `src/vfs/storage/backends/database/judgements.py` and `backend.py`: `Outcome(ops=(op,), errors=list(...))` five times in `admit_op`.

Rule: AGENTS.md, Code smells: "Duplicated code".

Proposed rewrite. One private helper per block, named for what it does, in the module that repeats it.

### Q27. Sibling modules disagree on small conventions

Severity: Low. Places and evidence (READ): `src/vfs/mcp/adapter.py:207-213` and `:1281-1291` raise `TypeError` for a `budgets` or `pageable` argument of the wrong type, while `src/vfs/mcp/serve.py:182-190` raises `ValueError` for the same kind of mistake; how-we-code.md says "A constructor argument raises `ValueError` at construction". `src/vfs/mcp/serve.py:369` builds `{"kind": "vfs.internal", ...}` by hand where its two siblings above it build their payload from `classified(...)`. `src/vfs/base.py` imports the same modules two ways, `from vfs import decisions, judging, steps` and `from vfs.decisions import Policy, PolicySet`, `from vfs.steps import STEPS, Mutation`. `src/vfs/cli.py:22-30` places the `if TYPE_CHECKING:` block before the first-party imports, where AGENTS.md asks for "a trailing `if TYPE_CHECKING:` block". The two `cli.py` files differ in the same way: `src/vfs/cli.py` returns exit codes through `_err(...)`, `src/vfs/mcp/cli.py` returns `Run` rows, and neither says in its docstring why the other exists (one is the console script, the other the MCP tool named `cli`).

Proposed rewrite. `ValueError` at both; `classified(ErrorKind.internal, ...)` for the third payload; one import style per module; the `TYPE_CHECKING` block last; one sentence in each `cli.py` module docstring naming the other.

### Q28. The new Rust test is one 188-line function that decodes a tuple by position

Severity: Low. Place: `crates/vfs-shell/tests/statuses.rs:116-302` (`only_a_completed_terminal_cat_marks_its_open`).

Rule: AGENTS.md, Code smells: "positional indexing that decodes a hidden field of a heterogeneous structure"; Code comments: "Inline comments and comment blocks are 2 lines maximum."

Evidence (READ). `reads: Vec<(String, RequestKey, bool)>` is read as `plain.reads[0].2` and `plain.reads[0].1.clone()` throughout. The block `assert_eq!(x.terminal, Some(TerminalSpan { open: x.reads[0].1.clone(), start: 0, end: img.len() as u64 }))` is written seven times for seven command lines. The comment that opens the second half ("2. Disqualified cases: ...") runs three lines. The table of disqualified lines carries a second column `expect_terminal_read` whose meaning is given only by the loop below it.

Proposed rewrite. A `struct Read { path, open, terminal }`; a helper `assert_captured(source, start, len)`; one `#[test]` for the eligible lines and one for the disqualified, each over a table.

### Q29. Correctness note met while reading: `open_postures` raises where every other storage call returns a row

Severity: Low. Place: `src/vfs/storage/backends/database/backend.py:1400-1404`; `src/vfs/mcp/serve.py:255-259`.

Rule: how-we-code.md: "Exceptions at two places only. A constructor argument raises `ValueError` at construction ..., and a caller who wants loud failures wraps with `raise_if_failed`."

Evidence (READ). `open_postures` does `if (refusal := await self._host.ensure_ready()) is not None: raise RuntimeError(refusal.message)`, discarding the refusal's kind. Its one caller wraps the call in `except Exception as exc:` and raises a new `RuntimeError`, so a classified "backend unavailable" and a programming error in `open_posture_rows` arrive as the same exception type. Whether this matters is for the correctness review; it is recorded here because the method's shape differs from every sibling on the class.

Proposed rewrite. Return the refusal (`Sequence[...] | ResultError`, as `_storage_answer` already models) or raise a `VFSError` subclass through the existing kind-to-exception table, and catch that type in `serve.py`.

## Smells looked at and judged justified

- `importlib.import_module` in `src/vfs/cli.py:422` and `src/vfs/embedding/spec.py:89` (READ, EXECUTED). It looks like a function-local import. `origin/dev` uses the same call for optional extras at `embedding/model2vec.py:34` and `rendering/seam.py:397`; the lint that holds the imports rule passes; an optional dependency cannot be imported at the top of a module that must load without it.
- Ten `del host, edits, if_vids`-style statements in `judgements.py` (READ, EXECUTED). They discard parameters a judge does not use. The uniform signature `(session, host, gate_for, who, *, <verb keywords>)` is what lets one table dispatch all judges, and `origin/dev` has the idiom at four sites (`descent.py:412`, `membership.py:45`, `rights.py:1049`, `trash.py:177`).
- Run-time imports marked `# noqa: TC001` in `steps.py` (READ, EXECUTED). `decisions.py:102` and `tests/test_steps.py:191` call `get_type_hints`, which needs the names at run time. Only the missing reason is a finding (Q15).
- `Path._brand(...)` calls in changed hunks (EXECUTED). The call is widespread on `origin/dev`; the hunks are moved code.
- `try: import mcp ... except ImportError` at the top of the `vfs.mcp` modules (READ). The guard is at module top and turns a missing extra into a named error; it is not a deferred import.
- Narrowing asserts after a gate: `base.py:2390` (`assert authority is None or isinstance(authority, Authority)`), `base.py:2491` (`assert path is not None`), `adapter.py:1142`, `:1148`, `:1295`, `:2004`, `:2063`, and the two in `_narrow_batch_call` (READ). Each follows a check that already refused the other shape.
- The 26 step classes each restating `path`, `paths`, `if_vid`, `if_vids` rows (READ). The doc text of each row differs by verb, and the frozen fixture compares the built table to the old one row by row, so a factory would have to take the text as an argument and save little. The five filter rows are the exception (Q15).
- Long parameter lists on public verbs and storage methods (`grep` 17, `write` 12, `glob` 12, and the `PLR0913` hits in `protocol.py`, `writes.py`, `rights.py`, `sync.py`) (EXECUTED). They are the verb contract and predate the pull request; the pull request adds at most one parameter to each.
- `_storage_answer` in `base.py:3592` (complexity 50) and `delete_rows` in `trash.py:138` (63 statements) (EXECUTED). Both are unchanged by the pull request.
- Private constants in the middle of `adapter.py` at the head of the inverse half (READ). AGENTS.md: "Private types and constants stay next to what they support." The finding in Q12 is only that the forward half does not use them.
- `# ruff: noqa: RUF009` at the top of `steps.py` (READ). The module docstring gives the reason: the row factories are called in dataclass field defaults by design.
- Six separate `from vfs.steps import (X as X,)` blocks in `params.py` (READ). They are the formatter's output for explicit re-exports and are gated by `ruff format --check`.
- The boolean threaded through `exec_pipeline`, `run_pipeline`, `run_stages` in Rust (READ). It follows the existing `stage_input` / `staged` pattern in the same functions. The finding in Q21 is the second meaning, not the threading.
- Hand-written JSON in `crates/vfs-shell-wasm/src/wire.rs` (READ). The whole file is written that way on `origin/dev`; the added `terminal` object follows it, and each missing field has its own error text.

## What reads well

- `src/vfs/mcp/uri.py` (READ): 113 lines, a docstring with examples, guard clauses in one order each with its own message. Complexity 16 is all flat guards.
- `src/vfs/steps.py`, the class bodies (READ): 26 frozen dataclasses of one shape, each opening with one sentence ("A ``read`` that is about to run."), and `PARAMS` built from them, which removes 396 hand-written lines from `params.py` (`git diff --numstat`: 32 added, 396 deleted).
- `src/vfs/decisions.py` `Decision`, `Policy`, `PolicySet` (READ): small immutable types, validation at construction, docstrings that say what a host writes.
- `src/vfs/authority.py` `authority_from_attestation` and `src/vfs/mcp/auth.py` `_checked_leeway`, `_is_instant` (READ): each check has one line and one message.
- `src/vfs/storage/protocol.py` (READ): the four new protocols (`SupportsAdmits`, `SupportsReplayLookup`, `SupportsOpenPostures`, `SupportsReadBounded`) each say what an implementer must guarantee.
- `src/vfs/storage/backends/database/judgements.py` `write_prelude`, `destroy_prelude`, `_judge_transfer`, and `writes.py` `bodiless_refusals` (READ): pure checks lifted out of the verbs under names that say when they run.
- `src/vfs/mcp/adapter.py` `WireBudgets` (READ): every budget is a named field with a documented default, validated at construction.
- `src/vfs/result_errors.py` (READ): the new `policy_denied` kind arrives with its contract row and its retry advice in plain words.
- `tests/base/test_policies.py`, `tests/test_steps.py`, `tests/test_judging.py`, `tests/test_decisions.py` (EXECUTED outline, READ sample): one behaviour per test, named as a sentence (`test_a_step_the_gate_refuses_reaches_no_policy`, `test_a_policy_that_swallows_its_timeout_refuses`, `test_a_ten_thousand_entry_step_copies_no_entry`), with counts instead of clocks.
- `crates/vfs-shell/src/machine/mod.rs` `TerminalSpan` and `crates/vfs-shell-wasm/src/wire.rs` decode (READ): a named struct with a doc comment, and one error string per missing field.
- No added line under `src/` or `crates/` cites a spec, phase or decision number (EXECUTED by grep over the added lines).

## Not reached

- `tests/`: about 16,000 added lines. The `ast` scan covered the 17 new test files; `tests/test_cli.py:150-299` and the heads of `tests/base/test_policies.py`, `tests/test_steps.py` and `tests/test_judging.py` were read. Not read: `tests/mcp/test_adapter.py`, `tests/mcp/test_inverse.py`, `tests/mcp/test_serve.py`, `tests/mcp/test_wire.py`, `tests/mcp/test_schemas.py`, `tests/mcp/test_resources.py`, `tests/mcp/test_auth.py`, `tests/mcp/test_tools.py`, `tests/mcp/test_cli.py`, `tests/mcp/test_uri.py`, `tests/test_decisions.py`, `tests/test_url.py`, `tests/embedding/test_spec.py`, `tests/support/grants_contract.py`, `tests/support/replay_contract.py`, `tests/storage/database/test_judgement_answers.py`, and the changed hunks of the existing test files; the two JSON fixtures were not opened.
- `src/vfs/params.py`: only the 32 added lines were read; the unchanged `_check_value` (complexity 26) was not.
- `src/vfs/mcp/auth.py`, `src/vfs/authority.py`, `src/vfs/mounts.py`, `src/vfs/results/cut.py`, `src/vfs/results/execution.py`, `src/vfs/results/ranking.py`, `src/vfs/results/graph.py`, `src/vfs/results/grants.py`, `src/vfs/results/maintenance.py`, `src/vfs/storage/backends/database/modes.py`, `rights_reads.py`, `writes.py`, `point_reads.py`, `src/vfs/shell/budgets.py`, `host_components.py`, `terminal.py`: read as diffs with their enclosing functions, not as whole files.
- `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: the diff was read; the rest of the file was not.
- No Rust tool was run (`cargo` was out of bounds for this reading), so the Rust findings are READ only; `clippy` may already report some of Q21.
- Whether a drift test pins the `Literal` lists of `WireRowPayload.status` and `render_status` (`src/vfs/mcp/schemas.py:188-216`) against the model enums they restate was not checked.
- The module-size baseline that how-we-code.md describes ("a module over 1,000 lines is held at its exact count in `tests/lint/allowlist.py`") was not found as entries in the allowlist; `mcp/adapter.py` goes from 151 to 2,141 lines in this pull request. Whether a baseline is owed is left to the structural review.
