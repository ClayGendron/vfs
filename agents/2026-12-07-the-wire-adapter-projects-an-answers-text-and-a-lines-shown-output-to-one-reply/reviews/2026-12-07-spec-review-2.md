# Spec review, second read: the wire adapter projects an answer's text within the budget, and a line's shown output and exit status, to one MCP reply

Reviewed by the same fresh reader that wrote [the first review](2026-12-07-spec-review.md), which did not write the spec. Reviewed: [the spec](../spec.md) at commit `6d8cc299`, a merge of `origin/dev` over the amendment `ae3cd946`; the merge changes no file under `src/`, `tests/`, `pyproject.toml` or `uv.lock` against the first review's commit `961ad5ef` (EXECUTED: `git diff --stat 961ad5ef 6d8cc299 -- src tests pyproject.toml uv.lock` is empty), so every probe of the tree in the first review still stands. Read: the whole diff of the work directory from `961ad5ef` to `6d8cc299` (EXECUTED: 6 files, 100 insertions, 33 deletions), the amended spec, the Disposition appended to the first review, and the changed or new probes `prototype.py`, `facts.py`, `mcp_types_minors.py` and `memory.py`. Not read: any summary of the amendment beyond the Disposition, which was checked line by line against the spec's text and not taken as evidence. Probes run: (1) `probes/prototype.py` under mcp-types 2.3.0, which now prints 36,315 bytes for the 30,000-line reply, the warning `{"characters": 286386, "rows": 26637}` with the message `Truncated: narrow the command or redirect it to a file`, the marker's same two counts, 2 lines and 2 entries for 10,000 warnings of one kind, and the text over the budget at 27 budgets from 200 to 226 and at none from 227; (2) `probes/memory.py`, 125.3 MiB peak for 578,524 lines, 7.8 times the output; (3) `probes/facts.py`, `LINE_FACTS 100`; (4) `probes/mcp_types_minors.py` under mcp-types 2.0.1, 2.1.0 and 2.3.0, each knowing the same five revisions, and the SDK `mcp` 2.0.0 to 2.3.0 each requiring `mcp-types==` its own version; (5) a scratch check of the extra's test with `packaging`, and a scratch `cli` line of 150 refusals (N1); (6) a search of `src/` for `vfs.elided`, which finds nothing. Time box: 25 minutes for a re-read of named amendments; every step was reached.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does the spec's text now close M1 and L1 to L9?** Yes, each; the line for each is under Disposition below.
2. **The M1 decision: is the stated cost right?** Yes. Every SDK release from 2.0.0 to 2.3.0 pins its own mcp-types exactly (EXECUTED, probe 4), so `mcp-types>=2.3,<2.4` holds a host to `mcp` 2.3.x beside `vfs-py[mcp]`, as decision 11 and C3 (a) say; and no minor since 2.0.1 has changed the revisions (EXECUTED, probe 4), so moving the bound has so far been a bound and a lock, as stated.
3. **Can the extra's test fail first, and does it pin what it says?** Yes. The extra holds no `mcp-types` today (READ, `pyproject.toml:65`), so the node fails first. `SpecifierSet(">=2.3,<2.4")` contains `2.3.0` and refuses `2.4.0` and `2.4.0a1` with prereleases allowed, and the widened `>=2.3,<3` contains `2.4.0` (EXECUTED, probe 5), so a commit that widens the bound without moving the test fails. `packaging>=24` is in the development group (READ, `pyproject.toml:86`). It admits a later patch of 2.3, which is N2.
4. **Does the bound interact badly with `uv.lock`, the wheel budget or CI's installs?** No. The lock resolves `mcp-types` 2.3.0 alone under either bound (EXECUTED in the first review, probe 4; the narrower bound admits the same version); the wheel budget measures vfs's own wheel (READ, `scripts/ci.sh:42-55`); CI syncs from the lock with `--all-extras` or `--extra mcp` (READ, the workflows), so the installed version the test reads is the locked 2.3.0 on every leg.
5. **The rewritten seam tests (L2).** They now check `shown`, the two streams and the two counts against numbers parsed from the text and against the output, never the seam's text against itself, and each fails first on the missing names (READ, Tests). The "no text moved" pin is the literal markers, four, nine and one, the counts the first review found (EXECUTED in the first review).
6. **The `vfs.elided` identification (L3).** Sound: nothing under `src/` writes the key (EXECUTED, probe 6), and both nodes that look for the wire's warning now find it by the key (READ, Tests).
7. **The single `fit_run` call (L5).** Sound and consistent with decision 6, since `Run.to_str` returns `fit_run(...).text`; the spy that counts it must wrap the name the adapter calls (N3).
8. **C3 and C4.** Each names its options, their costs and a default that a ruling changes in one place, and is placed under the choices that freeze when the serving front ships (READ). C3's option (b) rests on an SDK fact the spec says it did not read, and its default (a) does not need it.
9. **Anything the amendments broke or left inconsistent?** Two sentences are now untrue: decision 4's claim about a line's errors and the roll (N1), and the first bullet of Not checked about the prototype (N4). Decisions, Tests, Scope and Cost otherwise agree: Scope names `<2.4`, Cost cites the measured peak and 36,315 bytes, and every test the decisions promise is named (READ).

## Decisions, one line each

1. Decision 1: unchanged, holds.
2. Decision 2: unchanged, holds.
3. Decision 3: holds; one `fit_run` for a `Run`, one `to_str` for every other answer, and the departure from MCP's SHOULD named with its reason (READ; the quote is at the block study's line 48, READ).
4. Decision 4: holds as a rule; its new sentence on `LINE_FACTS` is false (N1).
5. Decision 5: holds; C2 is now under the choices that freeze when the serving front ships.
6. Decision 6: unchanged, holds.
7. Decision 7: holds; its test's reach is now stated truly, and the host is guarded by decision 11.
8. Decision 8: holds; serialization, order, mark and figures are stated and reproduced (EXECUTED, probe 1).
9. Decision 9: unchanged, holds.
10. Decision 10: holds; `None` raises `TypeError` and the test asserts it.
11. Decision 11: holds; the bound, its reason and its cost are right (EXECUTED, probe 4); a patch release is not covered by the reasoning (N2).
12. Decision 12: unchanged, holds.
13. Decision 13: unchanged, holds.
14. Decision 14: unchanged, holds.

## Acceptance criteria, countable as written

1. `test_the_extra_admits_only_the_mcp_types_minor_whose_revisions_are_placed`, new: countable and fails first (EXECUTED, probe 5).
2. `test_the_adapter_names_its_extra_when_mcp_types_is_missing`, moved to `tests/mcp/test_adapter.py`: countable, and its `except` branch runs in the measured process.
3. `test_the_structured_answer_serializes_only_the_shown_streams`: countable; it now also counts one `fit_run` and no `Run.to_str` (N3 on where the spy goes).
4. `test_a_long_line_...` and `test_a_line_that_fits_is_sent_whole_with_no_warning`: countable by the key `vfs.elided`.
5. `test_a_budget_is_a_positive_int_no_larger_than_the_declared_one`: countable, `None` included.
6. `test_fit_run_is_the_text_and_the_head_of_each_stream` and `test_fit_output_counts_what_it_shows`: countable against the text and the output.
7. `test_importing_vfs_loads_no_mcp_types`: named a regression pin; countable.
8. Every other criterion: unchanged from the first review, countable.

## The tests and the scope

- Scope: one pull request, green at its end with no serving front; the amendment adds one test node and narrows one bound (READ).
- Depends on: the character budget, now on `dev` as one squashed commit (EXECUTED, `git log`: `03f24e16`); the answer types and `exec`, on `dev`; the renderer's module split, specified and not built, either order.

## Scale and the production posture

- Per verb call: unchanged from the first review, and the Cost section now states the transient peak, 125.3 MiB for 16 MiB of output, as the budget's profile with its direction and no declared limit (EXECUTED, probe 2; READ).
- Nothing per file write, per index visit, per batch, per corpus or per lock (READ).

## Constitution and AGENTS.md checks

- Primitives: none manipulated, no sixth thing (READ).
- Posture: unchanged and clean; the new test reads `pyproject.toml` and an installed version, with no clock (READ).

## Premortem

- A patch release of mcp-types 2.3 adds a revision, the SDK patch that pins it negotiates it, and every call is refused despite the bound. Became N2.
- A line that met 100 refusals prints its errors rolled on the wire and not in Python, and a reader of decision 4 files it as a bug. Became N1.
- The spy on `fit_run` wraps the module attribute the adapter does not call through, and the node counts zero. Became N3.

## Findings, most severe first

1. **N1 (Low). Decision 4's new sentence says a line's errors stop at the roll's threshold, and they pass it** ([decision 4](../spec.md#decisions)): a `cli` line with 150 distinct refusals answers 101 errors, 100 kept warnings and one `truncated` rollup (EXECUTED, probe 5), above `PAYLOAD_ERROR_BUDGET`, so its text rolls to 3 lines on the wire while `str(run)` prints 101; a failed line adds its fatal fact on top. Both channels still agree, so no behaviour is wrong. Fix text, applied at the build in the module docstring and in the spec's decision 4: "A line keeps at most `LINE_FACTS = 100` distinct refusals and one rollup of the rest, beside its fatal fact when it failed, so a line's errors are at most 102 and are rolled on the wire once they pass 100, the same way in the text and in the structured answer."
2. **N2 (Low). The bound covers minors, and a patch could add a revision** ([decision 11](../spec.md#decisions), C3): `<2.4` admits 2.3.x, the SDK pins mcp-types exactly by patch too (EXECUTED, probe 4), and decision 7's union test runs only on the locked patch. No release so far added a revision in any minor or patch (EXECUTED, probe 4), so this is a sentence, not a redesign. Fix text, for decision 11: "A patch of mcp-types 2.3 is admitted on the reading that a revision arrives in a minor, as none has arrived in any release from 2.0.1 to 2.3.0; a patch that adds one would be refused at every call until vfs places it, and vfs's lock refresh, where decision 7's test runs, is where that is caught."
3. **N3 (Low). The spy on `fit_run` must wrap the adapter's own name** ([Tests](../spec.md#tests), `test_the_structured_answer_serializes_only_the_shown_streams`): `adapter.py` imports `fit_run` at its top, so a spy set on `vfs.results.execution.fit_run` sees only `Run.to_str`'s calls and counts zero for the adapter (INFERRED, from the import-at-top rule and Python's name binding). Fix text, applied at the build: "The node wraps `vfs.mcp.adapter.fit_run` for the count of one, and `Run.to_str` on the class for the count of none."
4. **N4 (Low). Not checked describes the prototype as it was** ([Not checked](../spec.md#not-checked)): its first bullet says the prototype "calls `_errors_rolled_beyond` from outside its class", and the amended prototype calls `to_payload(max_errors=...)` and no private method (READ, `probes/prototype.py:36-49`). Fix text: "…which finds the shown head by the marker's place in the text where the build reads it from the cut, and rolls the errors through `to_payload(max_errors=...)` as decision 8 does."

## Checked and found clean

- M1: closed by decision 11's bound with its reason and measured cost, decision 7's corrected sentence, choice C3, Scope's `<2.4`, and a test that fails first and fails again on a widened bound (EXECUTED, probes 4 and 5; READ).
- L1 to L9: each closed in the spec's text as the Disposition says (READ; EXECUTED for the figures of L4 and L9).
- The figures: 36,315 bytes, the warning's data and message, the marker's counts, 125.3 MiB and 7.8 times, `LINE_FACTS = 100` (EXECUTED, probes 1 to 3).
- The citation of MCP's SHOULD at the block study's line 48 (READ).
- A note: decision 11 reads the 2026-10-15 rule as "an older or newer client is served and never refused", where decision 7 and the rule's own words name an older client; the wider reading is the reason for the bound and changes no decision.

## Disposition

Awaits the answers. N1 to N4 are Lows whose fix text a builder applies at the build; none needs another round.

## Verdict

Fit to build: M1 and L1 to L9 are closed in the spec's text, and the four new findings are Lows with their fix text. On commit `6d8cc299`.
