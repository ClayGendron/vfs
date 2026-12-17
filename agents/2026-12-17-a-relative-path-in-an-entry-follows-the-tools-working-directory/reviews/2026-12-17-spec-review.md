# Spec review: A relative path in an entry follows the tool's working directory

Reviewed: [the spec](../spec.md), at commit `279856b4` of the lane `build/B1`, on 2026-12-17. The review was made by a reader that did not write the spec. Read with it: [part 7](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md) at decision 4, [the spec's probe](../probes/where_a_relative_path_lands_by_each_spelling_inside_a_tool.py) and [its output](../probes/where_a_relative_path_lands_by_each_spelling_inside_a_tool_output.md), [the review template](../../templates/review.md), [the spec_review skill](../../../.claude/skills/spec_review/SKILL.md), `AGENTS.md`, [give an agent a tool](../../../documentation/how-to/give-an-agent-a-tool.md) and the live tree at `src/vfs/tool_context.py`, `src/vfs/models/entry.py`, `src/vfs/models/edge.py`, `src/vfs/paths.py`, `src/vfs/offload.py` and `tests/base/test_tools.py`. Not read: any summary of the spec, any account of how it was written, any expected verdict; none was offered. Decisions 1 and 2 are rulings and are not reopened here. The skill's Mermaid step is not applied: the spec template under `agents/` has no diagram section. The time box was 45 minutes; every step was reached. Not reached: the Postgres leg and the test suite, neither of which was run.

Probes run, from scratch files outside the worktree, through the lane's wrapper (`vfs` imported from the lane's `src/`). Probe A: `Entry(path="x.md") == Entry(path="x.md")` is `False` and `Entry(path="x.md") == Entry(path="/x.md")` is `False` with default timestamps; with `created_at` and `updated_at` fixed, `Entry(path="x.md") == Entry(path="/x.md")` is `True` today. Probe B: a subclass of `Entry` carrying a private attribute set by a wrap model validator kept `"x.md"` beside `path` `/x.md`, kept it through `model_validate` of the instance, `copy.deepcopy` and `pickle`, lost it through a JSON round trip and `model_construct`, and kept it after `path` was assigned `"/else/y.md"` (the assigned value stayed a plain `str`). Probe C: `fs.exec` and `ctx.exec` of a tool taking an `Entry` argument refused an `Entry` instance in `arguments` with `value_type`, and bound a dict `{"path": "d.md", ...}` to a fresh `Entry` at `/d.md`. Probe D: `Entry(path=".vfs")` and `Entry(path="a/../.vfs")` build kind `directory` at `/.vfs`, while `Entry(path="/work/.vfs")` builds kind `file`. Probe E (a bench, not a test, and no clock enters a criterion): joining 10,000 relative entries as decisions 4 and 5 describe (one `absolute_from_cwd`, two `resolve_path`, one `model_copy` each) took 0.27 seconds on this four-core machine, against 0.19 seconds to construct the same 10,000 entries. Probe F: on a stand-in model with a `before` validator that rewrites the path and a `wrap` validator, the wrap validator saw the raw input whether it was defined before or after the `before` validator.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: a ruling; buildable on the tree as decisions 3 to 11 design it (INFERRED from probes B and C).
2. Decision 2: a ruling; holds, since `fs.write` never calls `_join_entries` (READ, `src/vfs/tool_context.py:598`, `:712`, `:731` are its only callers).
3. Decision 3: holds, on the pydantic behaviour probes B and F ran: the wrap validator sees the caller's raw string whatever its place among `Entry`'s validators.
4. Decision 4: holds for every path change probe B tried; the copy whose new path equals the spelling's resolution from `/` is still joined, which is L2.
5. Decision 5: holds for name and ext; its reason that only spellings ending at the root differ in leaf kind is false for a spelling resolving to `/.vfs`, which is L1.
6. Decision 6: holds; `source=` and `target=` strings are joined each on its own today (READ, `tool_context.py:713-714`, `:732-733`).
7. Decision 7: holds; `absolute_from_cwd` and `resolve_path` both clamp at `/` (READ, the spec's probe output; INFERRED that the rejoin by `_join_path` agrees by construction).
8. Decision 8: holds; a `Path` starts with `/` and `_join_path` leaves it (READ, `tool_context.py:2227-2231`).
9. Decision 9: holds; today's `model_construct` branch already hands an unresolvable joined string to the gate (READ, `tool_context.py:2270-2273`).
10. Decision 10: holds for a model built in host code and captured, and for a dict bound from `arguments` (EXECUTED, probe C); an `Entry` instance in `arguments` is refused before any tool runs, so the spec's Not checked line on `ctx.exec` describes a crossing that does not happen, which is L3.
11. Decision 11: holds; the refusals cited are in `_derive_identity` and `_validate_shape` (READ, `entry.py:179-237`, `edge.py:58-71`).

## Acceptance criteria, countable as written

1. `test_a_relative_entry_lands_where_a_relative_string_does`: countable, paths written.
2. `test_a_relative_edge_end_follows_the_working_directory`: countable, edge rows and the mixed-end row.
3. `test_a_relative_entry_that_climbs_by_dot_dot_lands_where_a_string_does`: countable.
4. `test_an_if_vids_key_names_the_relative_entry_of_its_spelling`: countable.
5. `test_an_entry_built_outside_the_tool_follows_the_tools_working_directory`: countable.
6. `test_a_relative_entry_takes_its_name_and_extension_from_the_place_it_lands`: countable, name and ext of the entry a policy records.
7. `test_an_entry_whose_path_was_replaced_after_it_was_built_is_absolute`: countable.
8. `test_a_path_value_names_an_absolute_place_in_a_tool`: countable.
9. `test_a_joined_entry_path_too_long_for_the_gate_is_invalid_as_a_strings_is`: countable, error kinds and no exception.
10. `test_outside_a_tool_a_relative_entry_and_edge_name_the_root`: countable.
11. `test_a_relative_entry_costs_the_statements_of_its_absolute_spelling`: countable, statements, no clock.
12. `test_an_entry_keeps_a_relative_spelling_and_equals_no_absolute_one`: countable but not as described: its inequality clause passes today because two `Entry` values built apart differ in their timestamps (EXECUTED, probe A), so "Fails today on the inequality" is false; this is M1.
13. `test_a_relative_spelling_refused_at_construction_stays_refused`: countable.
14. The removal of `test_an_entry_or_edge_built_by_its_constructor_names_an_absolute_path`: countable; the test is at `tests/base/test_tools.py:4389` (READ).

## The tests and the scope

- Scope: one pull request: two models, two helpers of one module, two test files and one page, green at its end (INFERRED).
- Depends on: part 7, built (READ, `tool_context.py:2227-2307`); the path type, built and unchanged. No other lane's files are touched: `catalogue.py`, `manual_search.py`, `tool_edges.py`, `mcp_servers/` and the shell are out of scope (READ, the spec's Scope).

## Scale and the production posture

- Statements: none added; the kernel and storage receive what they receive today for `Entry(path=ctx.cwd / "x")` (READ, the spec's probe output; pinned by criterion 11).
- Construction: one `isinstance`, one `startswith` and at most one private store per path, per model built; bounded per model, and an absolute batch stores nothing (INFERRED).
- The join: per verb call made through a tool's context with models, and per model in a batch of up to 10,000. The per-model work is bounded, but the per-call work grows with the batch and runs inline on the event loop; the tree's own rule for per-item work over a batch hops to the pool at 256 items (`MEASURE_OFFLOAD_ITEMS`, `src/vfs/offload.py:121-122`, `:238-249`). This is M2.
- Memory: one private attribute per model, `None` unless relative; no row a read returns grows, since `Path` is unchanged (READ).
- Reads never wait on a writer: nothing here takes a lock or opens a transaction (INFERRED).
- Both engines: no SQL changes, so SQLite and Postgres see the same statements as today (INFERRED; Postgres not run).

## Constitution and AGENTS.md checks

- Primitives: Entry, and the edge model that relates entries; no sixth thing is added (READ).
- Articles touched: none beyond the model's validation door, which stays the door (decision 11).
- Posture: no unbounded statement, no numpy, no designed cap, no new dependency, imports unaffected; the one departure is the inline per-batch join of M2.

## Premortem

1. A test meant to pin choice 5 passed against a build without the spelling, because timestamps already made the two values unequal: M1.
2. A 10,000-entry batch of relative entries handed to `ctx.write` stalled every coroutine of the process for a quarter of a second while it was joined: M2.
3. The wrap validator saw a `Path` already resolved from `/` and kept no spelling: refuted, the wrap validator sees the raw input in either order (EXECUTED, probe F), so it is under Checked and found clean.

## Findings, most severe first

1. **M1. The equality test cannot fail today** ([Tests](../spec.md#tests), `test_an_entry_keeps_a_relative_spelling_and_equals_no_absolute_one`; [Choices to confirm](../spec.md#choices-to-confirm), choice 5): `Entry` stamps `created_at` and `updated_at` at construction, so `Entry(path="x.md") != Entry(path="/x.md")` is true today without any kept spelling (EXECUTED, probe A), and the test pins nothing about choice 5. Consequence if built: a build that drops the private attribute from `==`, or never keeps it, passes the test. Closes with: the test builds each `Entry` with fixed `created_at` and `updated_at`, asserts the pair unequal, asserts `Edge(source="a.md", target="/b.md", edge_type="t") != Edge(source="/a.md", target="/b.md", edge_type="t")`, and the spec's "Fails today" line states that the fixed-timestamp pair is equal today (it is, by probe A).
2. **M2. The join of a large relative batch runs inline on the event loop** ([Cost](../spec.md#cost), "The join"; [Decisions](../spec.md#decisions), 3 to 5): each relative model costs one `absolute_from_cwd`, two `resolve_path` and one `model_copy` on the loop, so a 10,000-entry batch is 10,000 of each inline, measured at 0.27 seconds on this machine (EXECUTED, probe E, a bench); the tree hops per-item batch work to the pool at `MEASURE_OFFLOAD_ITEMS` (256) so that "the loop never hashes or validates unbounded small/empty bodies inline" (READ, `src/vfs/offload.py:238-249`; used by `src/vfs/pairs.py:360`). The Cost section says each step is "bounded per model" and does not name the per-call loop time or the departure. Consequence if built: the 10,000-entry batch contract, at the reference deployment's nightly 100 batches, holds every other coroutine of the process for the length of each join. Closes with: a decision that the join of a batch of `MEASURE_OFFLOAD_ITEMS` or more models runs through `offloaded_per_call` (or `call_offloaded`) on `offload_pool()`, with a counted test that one hop is taken for 256 relative entries and none for 255; or a decision that names the inline profile and its departure from `offload.py`'s rule, with its reason. Either can be written by the text alone.
3. **L1. A spelling resolving to `/.vfs` keeps a kind its landing place does not have** ([Decisions](../spec.md#decisions), 5): `Entry(path=".vfs")` builds kind `directory` because `/.vfs` is a structural directory, while `/work/.vfs` is a file by the name rule (EXECUTED, probe D); decision 5's reason names only spellings ending at the root. Fix text, appended to decision 5: "The same holds for a spelling that resolves to `/.vfs` from `/` (`".vfs"`, `"a/../.vfs"`): it is built a directory and stays one, so `Entry(path=".vfs")` in a tool at `/work` writes a directory at `/work/.vfs`, where `Entry(path=ctx.cwd / ".vfs")` writes a file; a caller who means a file states `kind="file"` or gives a body."
4. **L2. A path replaced by the value it already resolved to is still joined** ([Decisions](../spec.md#decisions), 4): `Entry(path="x.md").model_copy(update={"path": Path("/x.md")})` passes decision 4's check, since the spelling resolves to the path the copy holds, and is written at `ctx.cwd / "x.md"` (INFERRED from decision 4's wording). Fix text, appended to decision 4: "A copy whose new path is the path the spelling already resolved to from `/` cannot be told from the original and is joined; a caller who means `/x.md` builds `Entry(path="/x.md")`."
5. **L3. The Not checked line on `ctx.exec` describes a crossing that does not happen** ([Not checked](../spec.md#not-checked), third bullet): an `Entry` instance in `arguments` is refused `value_type` by both `fs.exec` and `ctx.exec`, and a dict is bound to a fresh `Entry` from its raw `path` string (EXECUTED, probe C). Fix text, replacing the bullet: "An `Entry` instance in the `arguments` of `fs.exec` or `ctx.exec` is refused `value_type` today; a dict `{"path": "x.md", ...}` is bound to a fresh `Entry` by the tool's schema, whose wrap validator keeps `"x.md"`, so the entry follows the working directory of the tool that receives it, as decision 10 says. Run on 2026-12-17 for the dict and the instance; the kept spelling through binding is not run."

## Checked and found clean

Every claim of "What the code does today" was read against the tree at `279856b4`: the three verbs and their helpers (`tool_context.py:582-610`, `:700-737`, `:2250-2307`), the module and class docstrings (`:9-11`, `:1017-1019`), the page's line 179, the removed test at `tests/base/test_tools.py:4389`, and the two relative `Entry` literals in `tests/` (`:4394`, `:4408`), the only ones in `src/` and `tests/` (EXECUTED, grep). `_join_entries`, `_join_edges` and `_join_and_brand` have no caller outside the three context verbs, so no other lane's module reads the spelling (EXECUTED, grep). No line of `src/` compares two `Entry` or `Edge` values by `==`, so choice 5 changes no built comparison (EXECUTED, grep). A kept private attribute survives `deepcopy` and `pickle`, which the sync context's hand-off to its loop may use (EXECUTED, probe B). A wrap model validator on `Entry` sees the caller's raw string whether it is defined before or after `_derive_identity` (EXECUTED, probe F on a stand-in). Choices 1 to 7 each name their sides and reasons, and each side taken is the narrower and cheaper to reverse: none changes `Path`, storage or the wire. No statement, lock or transaction is added, so neither engine's caps nor the read-never-waits rule is touched.

## Disposition

Answered on 2026-12-17 in [the spec](../spec.md#answers-to-the-review-of-2026-12-17): M1 by a test that fixes the timestamps and adds the `Edge` inequality; M2 by decision 12, which joins a batch of 256 or more models in one hop to the offload pool, with a counted test; L1 in decision 5; L2 in decision 4; L3 in Not checked. The answers are not reviewed again.

## Verdict

Not yet: M1 (the equality test pins nothing about choice 5) and M2 (the join of a large relative batch runs inline on the event loop, against the tree's offload rule, without naming the departure). On `279856b4`.
