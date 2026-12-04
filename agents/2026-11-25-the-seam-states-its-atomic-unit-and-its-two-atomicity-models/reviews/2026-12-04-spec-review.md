# Spec review: Every backend declares its atomic unit as a trait, every mutating seam method names its model in one table, and the protocol module's docstring states the atomic unit, the fault model and the two halves of the gate once

This review was made by an autonomous agent session that did not write [the spec](../spec.md); the same session amends the spec in answer, so the Disposition and the re-signature below are by that session, not by a second reader. The spec was written against `27f3d24d` and was read on the branch `the-seam-states-its-atomic-unit-and-its-two-atomicity-models`, cut from `a-mounts-durability-is-read-from-the-live-connection` at `d30e320f`, which is `dev` at `bd9bc4d1` plus the durability landing (unit 179-4) that rewrites the same lines of `traits()`. The reviewer was given the spec's path and the live tree, and no author's summary, transcript, reasoning or expected verdict. Probes re-run: `git grep` for `atomic_unit`, `METHOD_ATOMICITY` and `Atomicity` under `src/` and `tests/` (nothing, so nothing of this unit is built); `wc -l` of `protocol.py` (712), `backend.py` (1,563, its entry in `tests/lint/allowlist.py:28` is 1,563) and `base.py` (3,222, its entry 3,222); `len(WRITE_GATED_OPS)` read off `src/vfs/ops.py:42-98` (ten mutating ops and five grant writes, fifteen) and the coroutines of `SupportsRebuild` (`protocol.py:596-598`, two), seventeen mutating seam methods; `TraitKey` (`protocol.py:82-91`, nine keys, `vid` last). The box was 20 minutes and the review finished inside it. Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1 holds: READ, `TraitKey` has nine keys on this base with `vid` last (`protocol.py:82-91`), so `atomic_unit` is the tenth and last; the stack it names has landed on `dev`.
2. Decision 2 holds: READ, `traits()` returns one string per key (`protocol.py:562`, `backend.py:260-273`).
3. Decision 3 holds: READ, the floor resolves through `profile_for` (`dialects.py:512`) and `PROFILES` holds SQLite and Postgres (`dialects.py:506`); a real floor dialect exists in the tests (`tests/support/floor_dialect.py`).
4. Decision 4 holds in its rows and fails in its proof: READ, every method named sits at `backend.py:719-1198` and calls the runner named; the proof is decision 7's, see M1.
5. Decision 5 holds: READ, `sweep` is still in `Op` and in `MUTATING_OPS` (`ops.py:36`, `:65`), so the row is keyed `sweep`.
6. Decision 6 holds: READ, `tests/storage/test_protocol.py:241-247` reads the coroutines off `SupportsRebuild`; see L1 on the number written in prose.
7. Decision 7 does not hold as a proof of the table: see M1.
8. Decision 8 holds: READ, `vfs.storage.__all__` exports the trait vocabulary and nothing of this unit.
9. Decision 9 holds for its atomic-unit section; the fault-model and gate sections are a second deliverable, see M3.
10. Decision 10 belongs with the fault-model and gate sections: see M3.
11. Decision 11 holds: READ, the cross-mount sentence of `write` is at `base.py:1009` on this base.
12. Decision 12 holds: INFERRED, no page renders the protocol module's docstring; `scripts/docs.sh check` is not run in this pass, and the docs export tests are.
13. Decision 13 is the order this branch is in and costs two lines the run's rules forbid adding: see H1.
14. Decision 14 holds with corrected places: READ, `test_durability_full_is_declared_per_tuned_profile` is already gone on this base (unit 179-4's decision 14), the "Declared traits" banner is at `tests/support/storage_contract.py:3299`, and unit 179-1 has not landed.
15. Decision 15 holds after M1 and M3: the steps become four.
16. Decision 16 holds: READ, unit 180-4 has not landed and `sweep` is one transaction, so the row is `whole_batch`.
17. Decision 17 belongs with the fault model: see M3.
18. Decision 18 belongs with the fault model: see M3.
19. Decision 19 belongs with the gate section: see M3.
20. Decision 20 holds: READ, unit 160-1 has not landed, so no sentence is added.

## Acceptance criteria, countable as written

- `test_the_atomic_unit_trait_has_three_values`: countable.
- `test_method_atomicity_names_every_mutating_seam_method_and_nothing_else`: countable, and holds the keys to the code's sets rather than to a number.
- `test_the_resumable_methods_are_posture_and_the_two_index_passes`: countable.
- `test_the_atomicity_table_is_not_exported`: countable.
- `test_a_method_enters_the_mutation_runner_as_its_model_says`: countable but counts the wrong thing for the claim it pins, see M1.
- `test_every_method_of_the_table_has_a_scenario`: countable.
- `TestConstruction::test_the_call_is_the_atomic_unit_on_every_tuned_profile_and_undeclared_on_the_floor`: countable.
- The conformance row: countable on three legs.
- `test_the_seam_docstring_states_the_three_contracts_once`, `test_the_atomic_unit_sentence_is_written_once_under_src`, `test_the_fault_model_names_only_what_the_tree_declares`: countable; the first and third move with M3.

## The tests and the scope

- Diagram: none, and none is needed: the unit adds a trait value, a constant and docstring text, and redraws no component.
- Scope: two landings, see M3; the cut is a trait and table landing here and a docstring landing in a new draft.
- Dependencies: unit 179-4 landed on this branch (`d30e320f`, open as pull request 96, reviewed "Lands"); the vid stack landed on `dev`; the deletes spec, units 179-1, 179-5, 179-6, 179-10, 160-1, 175-1, 177-2 and 180-4 not built.

## Scale and the production posture

- The spec issues no statement, takes no lock and builds nothing that grows with a batch; the table is built once at import and has one row a seam method. Clean.

## Constitution and AGENTS.md checks

- Article 1: the unit declares a quality of the Mount primitive and adds no first-class thing. Clean.
- Count never clock: the tests count events. Clean. Module size: H1. Imports at the top: the test design reads names at module level. Clean.

## Premortem

- The table says `whole_batch` and a method in fact opens a second transaction that commits (a read session that commits, a settle step): the runner-entry count of decision 7 would not see a commit outside the runner, so the table would be declared and not proved. This is M1.
- The build raises `backend.py`'s size entry to pay for the import, and a reviewer refuses an entry that grows back after unit 179-4 lowered it. This is H1.
- The fault-model text is written against `27f3d24d` and a sentence of it is false on the landing commit (classification moved to `core.py`, a sibling's sentence landed first), and the docstring lands wrong. This is part of M3.

## Findings, most severe first

- H1. [Decision 13](../spec.md#decisions) sets the entry of `backend.py` in `tests/lint/allowlist.py` up by two, to 1,565, in the order where unit 179-4 landed first, which is this branch's order; the rule this build runs under is that an entry may be lowered and never raised, which is the case [choice 5](../spec.md#choices-to-confirm) foresees ("the build moves two lines out and says which"). Built as written, the size gate is raised back. Fix text: the tuned-profile test moves out of `backend.py` into a property `EngineHost.tuned` of `engine.py`, which has no entry and holds 859 lines, and which already makes the same test for its floor warning (`engine.py:182`); `traits()` gains one entry, `"atomic_unit": "call" if self._host.tuned else None`, and its one comment line becomes two trailing comments, so `backend.py` stays at 1,563 and its entry does not move.
- M1. [Decision 7](../spec.md#decisions) pins the table's values by counting entries of `_mutate`, which shows the runner was entered and not that the call was one transaction: a commit made outside the runner (a session the method opens itself) would not be counted. Evidence that closes it: count the engine's own `begin` and `commit` events on the storage's engine for one successful call of each method, exactly one of each for `whole_batch` and more than one commit for `resumable`, on SQLite for every method and on the Postgres leg for every method, with the planner-statistics step switched off for the counted call because its analysis is its own transaction after the call returns (`engine.py:343-356`) and is pinned by its own tests; Postgres has no such step (`dialects.py:443`, the SQLite profile alone declares a listing).
- M2. [What the code does today](../spec.md#what-the-code-does-today) and [Builds on](../spec.md#builds-on) cite lines and counts of `27f3d24d` that moved: `TraitKey` is at `protocol.py:82-91` with nine keys, `traits()` at `backend.py:260-273` in unit 179-4's form with no `PROFILES` import, `_mutate` at `backend.py:1519-1563`, `protocol.py` holds 712 lines, `backend.py` 1,563 and `base.py` 3,222, and the "Declared traits" banner is at `storage_contract.py:3299`. Evidence that closes it: the spec states the base it was checked against and the moved facts.
- M3. [Scope](../spec.md#scope) is two landings: the trait, the table and the atomic-unit section of the docstring are one deliverable, and the fault-model and gate sections are another, which share no code or test with the first and into which four sibling units write (decisions 10, 17, 18 and 19). Each is green alone. Evidence that closes it: this spec keeps the trait, the table and the atomic-unit section, and the fault-model and gate sections, with decisions 10, 17, 18 and 19 and the test `test_the_fault_model_names_only_what_the_tree_declares`, move to a new draft spec.
- L1. [Decision 6](../spec.md#decisions) and [the outcome](../spec.md#the-outcome-wanted) write "seventeen" as if it were the pin; other open branches add and remove seam methods. Fix text: "The test holds the keys to the sets the code defines, never to a number; seventeen is the count on the base this was checked against."

## Checked and found clean

- Every method named in decision 4 exists on this base and calls the runner the row names (READ, `backend.py:719-1198`, `:1338-1427`, `:1427-1519`).
- No sentence of the atomic-unit section is made false by unit 179-4: it says nothing of durability (READ, decision 9's first paragraph).
- The cross-mount sentence of the atomic-unit section rests on `_route_entry_batch` grouping entries by mount, which stands (READ, `base.py:2575`).
- Nothing the build adds changes a verb's behaviour, statement, argument, result field or error kind (INFERRED from the Scope: a trait entry, a constant, docstring text and tests).
- `protocol.py` at 712 lines plus a table and about 20 lines of docstring stays under the ceiling of 1,000 (`tests/lint/test_code_shape.py:83`), so the table needs no module of its own.

## Disposition

- H1: fixed: decision 13 now says that in this order the tuned-profile test moves to `EngineHost.tuned` in `engine.py` and `backend.py` does not grow; choice 5 records the option taken.
- M1: fixed: decision 7 now counts the engine's `begin` and `commit` events, on SQLite for every method and on the Postgres leg for every method, with the statistics step off for the counted call.
- M2: fixed: Builds on and What the code does today state the base `d30e320f` and the moved lines and counts.
- M3: fixed: the fault-model and gate sections, decisions 10, 17, 18 and 19 and their test move to [the new draft](../../2026-12-04-the-seam-docstring-states-its-fault-model-and-the-two-halves-of-the-gate/spec.md); each of the four decisions here says so in one line.
- L1: fixed: decision 6 carries the sentence.

## Verdict

Not yet: H1, M1, M2 and M3.

2026-12-04, re-read on the amended draft of this branch: Fit to build. H1, M1, M2, M3 and L1 are each READ, confirmed against the amended spec.
