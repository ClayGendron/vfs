# A verb's arguments are stated once

A draft, written on 2026-12-12. It is not reviewed, and nothing is built beyond the test named under Tests. Checked against the branch `policy-allow-deny-and-mcp-serving` at `5d870bfd`, the head of pull request 130's last review fixes. It carries the one decision of [the record of the Low decisions](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-the-low-designs-to-build.md) that its wave 3 did not build, "S2, Q2 and Q17: a verb's arguments are stated once", because building it as decided changes four behaviours. It waits for a ruling among three choices.

## The outcome wanted

A parameter added to a verb is written in one place, and every other description of the verb's arguments follows from it or fails a test. A policy is shown the values the storage is about to receive, by construction and not by each verb's discipline. No caller sees a different error kind, a different order of refusals or a different cost than today unless a ruling says so.

## Builds on

- [A policy judges each step](../2026-11-22-a-policy-judges-each-step/spec.md), built on the branch. Its decision 3 declares the shape this spec questions: "Each public verb gathers its arguments (`authority` included) in one dict `call`, passes `**call` to `_gate_params`, and hands `call` to its route" (line 180), and a step is built "only when at least one policy covers the verb's step class" (line 179). Its outcome sentence is "A file system with no such function, or with none typed for the verb being called, pays nothing for that verb" (line 16).
- [Each verb has one step class](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md), built on the branch: `vfs.params.PARAMS` is built from the step classes, so a parameter's row is written once.
- Pull request 130 must land on `dev` first; this work is a branch off `dev` after it.

## Terms

- **The call dict.** The `call: dict[str, object] = {...}` each public verb of `src/vfs/base.py` writes by hand from its own keywords. It is what the parameter gate checks and what a policy's step is built from.
- **The route keywords.** The same values passed a second time, as separate arguments, to the verb's route. They are what the storage receives.
- **The step.** The frozen `Step` a policy is shown, built by `steps.build` from the call dict.

## What the code does today

- `src/vfs/base.py` holds 28 call dicts, one for each of the 28 verbs (EXECUTED: `grep -c 'call: dict\[str, object\] = ' src/vfs/base.py` prints 28; `len(PARAMS)` is 28).
- Each verb passes `**call` to `_gate_params` and then `call=call` to its route beside the route keywords. `read` does so at `src/vfs/base.py:1001-1018` (READ).
- Four sites write a normalised value back into the dict so that the step and the storage agree: `call["edits"] = ops` (`src/vfs/base.py:1384`), `call["cwd"] = directory.path` (`:2391`), `call["entries"] = rows` (`:3372`) and `call["edges"] = listed` (`:3471`); the pair route stores its coerced operations back the same way (`:3237`) (READ).
- The step is built in `_admit`, from the dict, only when a policy is typed for the verb, the caller is not the system authority and the kernel is not consulting a policy (`src/vfs/base.py:2583`, `:2643`, READ).
- `param_violation` checks only the names a dict holds and ignores a name the table lacks (`src/vfs/params.py:351-354`), and `steps.build` skips a field whose name the dict lacks and ignores a key no field has (`src/vfs/steps.py:850-857`). A dict that drops, renames or adds a key therefore raises nothing: the dropped parameter is not gated and the step holds its default (READ).
- Three things were already held to one another by tests: a verb's signature to the parameter table (`tests/test_params.py::test_every_verb_signature_matches_the_table`), a step class's fields, order and defaults to the verb's signature (`tests/test_steps.py::test_each_class_follows_its_verbs_signature`), and each typed storage call to the storage verb's signature (`tests/storage/test_calls.py`). The table itself is held to a frozen fixture (`tests/test_steps.py::test_the_table_built_equals_the_frozen_table`) (READ).
- Nothing held the call dict to the signature for every verb until this work's test: of four mutations of a call dict, two passed every test run against them and two failed one test of the one verb mutated (EXECUTED, under Tests).

## The problem

Three findings of the reviews of pull request 130 name the same shape from three sides.

- S2 of [the structural design review](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-structural-design-review.md): one verb call exists in three forms at once, the hand-written call dict, the route keywords with the per-mount argument dicts, and the typed step. The step is built last, from the first, and only when a policy matches, so the object a policy judges is not the object a route reads or a storage receives.
- Q2 of [the code style review](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-code-style-review.md): every verb states its arguments twice, as the call dict and as the route keywords, and the sites that normalise an argument patch the dict by hand so the two copies agree.
- Q17 of the same review: in the database backend a verb's keyword list is written in the storage method's signature, in its keyed call, in its judgement function, in its step class and in the frozen fixture.

Each stood after validation, corrected to Low ([S1 to S10](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-structural-design-validation-s1-s10.md), [Q1 to Q14](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-code-style-validation-q1-q14.md), [Q15 to Q29](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-code-style-validation-q15-q29.md)): the shape is the policy spec's declared decision, and no call was found where a policy saw one value and the storage received another. The cost that stands is upkeep. A new verb, parameter or normalisation has several places to keep equal, and the failure is silent: a policy allows one thing and another runs.

The decision taken on 2026-12-11 was "the step is built from the keywords and routed; the argument dict is not written a second time by hand". It was not built, for the reasons in the next section.

## What building the step from the keywords would change

Wave 3 of the Low designs probed the decided design before building it and stopped ([the record](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-the-low-designs-to-build.md), "What was done in wave 3"). Each blocker was run again for this spec at `5d870bfd`; the outputs are quoted under each.

1. An error kind. `fs.read("/a\x00b")` answers `vfs.invalid`, "Invalid: Path contains null bytes". `steps.build("read", {"path": "/a\x00b"}, authority=...)` raises a bare `AssertionError`, because `_canonical_path` asserts that a path already resolves (`src/vfs/steps.py:877-883`) (EXECUTED). A step built from the keywords, before a route has resolved the path, must refuse the path itself with the same kind and message, or a caller reads a traceback.
2. The order of two refusals. On a closed kernel `fs.read("/a\x00b")` answers `vfs.unavailable.backend`, "Backend unavailable: the filesystem is closed", and `fs.read("/ok.txt", columns=123)` answers `vfs.invalid` (EXECUTED). The parameter gate runs first, the closed check second and the path check third. A step built at the gate refuses the null-byte path with `vfs.invalid` on a closed kernel, where the kernel answers `vfs.unavailable.backend` today.
3. The path a step holds. `steps.build("read", {"path": "/x//y/./z"})` holds `/x/y/z`, and `relative.txt` becomes `/relative.txt` (EXECUTED). Each route resolves the caller's text itself, with the verb's own mutation rule, `resolve_path(path, mutation=op in MUTATING_OPS, verb=op)` (`src/vfs/base.py:2735`), which a step's plain resolution does not apply (READ). A route that took a step would resolve a second time, or read a path resolved without that rule. The wave 3 record adds that the routes name the caller's own text in their refusals. Four refusals run for this spec, a `read`, a `write` beneath `/.vfs`, a `mkdir` and a `delete` beneath the trash view, each with `//` or `/./` in its path, named the canonical path, so that part was not reproduced (EXECUTED).
4. The caller. A verb takes `authority=None`, and the kernel resolves the caller after the gate; the step a policy is shown holds the resolved caller, `authority=who` (`src/vfs/base.py:2643`, READ). `steps.build("read", {"path": "/nope.txt"}, authority=None)` builds a step whose `authority` is `None` (EXECUTED). A step built from the raw keywords holds no caller until the kernel resolves one, so the build cannot come before that resolution.

Beside the four behaviours stands a cost. The policy spec says a file system with no policy typed for a verb pays nothing for that verb (line 16). A step built for every call costs one frozen dataclass a call and one canonical `Path` for each item of a batch, 10,000 on a 10,000-entry batch, on every call (INFERRED, as the validation of S2 says).

## Decisions

1. No behaviour changes without a ruling. The four behaviours above are public: an error kind, the order of two refusals, the rule a path is resolved under and the cost of a call with no policy. AGENTS.md has an autonomous pass fix what keeps behaviour and report what would change it, so the refactor as decided is not built and is reported here.
2. The drift the findings fear is pinned now, in two places named under Tests: one test over all 28 verbs holds the dict each verb hands its gate, and the tests of the store-back sites hold what six verbs write into that dict after the gate, at four sites. It is the smallest change that makes the silent failure loud, and it holds whichever choice is ruled.
3. The test reads the call dict where the verb hands it to the gate. Reason: every verb passes the same dict to the gate and to its route, the gate is the first thing every verb calls, and stopping there needs no valid arguments, so the test is driven by each verb's signature and the parameter table and by no second hand-written list of calls.
4. Q17's five places are left as they are. Three of them are held to one another by tests already (the storage verb's signature, the typed call and the step class), and the frozen fixture is the pin itself. A change there is part of choice (a) or (b) and not of this pin.

## Tests

`tests/test_params.py::test_a_verb_hands_its_gate_each_argument_of_its_signature_under_its_own_name`, one case for each of the 28 verbs. The parameter gate is replaced by a function that records what it is handed and refuses; the verb is called with a distinct object for every parameter of its signature; the recorded names equal the signature's names and the parameter table's names, each name holds the object given under it, and no storage call is made.

The mutations it was written against, each made in the working copy of `src/vfs/base.py` and undone from a backup copy kept outside the tree (EXECUTED):

- A key dropped: `"columns": columns` removed from the dict of `stat`. Before the test, `tests/test_params.py`, `tests/test_steps.py` and `tests/storage/test_calls.py` gave 251 passed, and `tests/base`, `tests/mcp`, `tests/shell`, `tests/kernel_store` and `tests/test_sync.py` gave 4,778 passed: not caught. With the test, the case `[stat]` fails.
- A key renamed: `"limit"` written `"limt"` in the dict of `versions`. The three files gave 251 passed. The wider set, run to its first failure, failed one test of that one verb, `tests/base/test_policies.py::test_a_denied_versions_shows_the_callers_step_and_lists_nothing[single]`. With the test, the case `[versions]` fails.
- A key added: `"extra": None` added to the dict of `stat`. 251 passed and 4,778 passed: not caught. With the test, the case `[stat]` fails.
- A value under another's key: `"limit": None` in the dict of `versions`. 251 passed; the wider set failed the same one test of `versions`. With the test, the case `[versions]` fails.

Two of the four were caught by nothing, and the two that were caught were caught because `versions` has a test that reads its step; `stat` has none. The new test catches each of the four on any verb.

A step class whose fields drift from the verb's parameters was already caught: a field dropped from `VersionsStep`, and a field of it renamed, each fail `tests/test_params.py::test_every_verb_signature_matches_the_table` and `tests/test_steps.py::test_the_table_built_equals_the_frozen_table` (EXECUTED).

The test above reads the dict at the gate and does not see the store-back sites, where a verb writes a listed value back into the dict after the gate (`src/vfs/base.py:1384` for `edit`, `:3237` for `move` and `copy`, `:3372` for `write`, `:3471` for `mkedge` and `rmedge`). A key misspelt there leaves a policy judging a step that lacks what the storage is handed: with `call["edit"] = ops`, a policy on `EditStep` was shown no edits while the storage applied one, and the test above and 4,299 others passed (EXECUTED, in [the review of the fixes for W1 to W5](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-12-review-of-the-fixes-for-w1-to-w5.md), X1). Each site is held by a test in `tests/base/test_policies.py` that hands the verb a generator and reads the step a policy is shown: `test_a_generator_of_edits_reaches_the_policy_as_the_edits_applied`, `test_a_generator_of_pairs_reaches_the_policy_as_the_pairs_routed` for `move` and `copy`, `test_a_generator_of_edges_reaches_the_policy_as_the_edges_changed` for `mkedge` and `rmedge`, and `test_a_generator_of_entries_is_read_once`, which stood before. Seven mutants were run against them, each undone from a backup copy kept outside the tree (EXECUTED): the key misspelt and the line removed at the `edit` site, at the pair site and at the edge site, and the key misspelt at the `write` site. Each fails the test of its site, on both verbs where the site serves two.

The fifth store-back, `call["cwd"] = directory.path` in `exec` (`src/vfs/base.py:2391`), is held by no test. `test_the_policy_and_the_storage_are_shown_one_resolved_exec_cwd` hands `exec` the text `x//y/./z` and reads `/x/y/z` in the step and in the storage's call, and it passes with the line removed (EXECUTED). The line was not redundant at `6be13b3a`: a step resolved `str(value)` where the route resolves the value itself, so a `str` subclass whose `__str__` names another path gave the policy one `cwd` and the storage another once the line was removed, and on every path argument it gave a policy a path the storage was not handed, with the line or without it (EXECUTED, in the check of `5e43d0e8..6be13b3a`). `steps._canonical_path` now resolves a `str` by its own text, and the edges route of `mkedge` and `rmedge`, the one route that resolved `str(value)`, now resolves the value itself, so the step and every route agree on such a string; `test_a_policy_judges_the_path_the_storage_is_handed_whatever_str_says` and `test_the_policy_and_the_storage_are_shown_one_exec_cwd_whatever_str_says` hold it; with that change both tests of `cwd` pass with the line removed (EXECUTED).

A build of choice (a) or (b) adds its own tests; they are named when a choice is ruled.

## Scope

In: `tests/test_params.py`, the one test above, and `tests/base/test_policies.py`, the tests of the store-back sites. Under choice (a): `src/vfs/steps.py`, `src/vfs/base.py`, `src/vfs/params.py`, the step reference pages and the policy spec's decision 3. Under choice (b): `src/vfs/base.py` and `src/vfs/params.py`.

Out: the database backend's keyed calls and judgement functions (Q17's five places), which the typed storage calls and their test already hold; the per-mount argument dicts of a plan slot, which are derived inside the routes; the wire schema, which is built from the parameter table and not from the call dict.

## Not checked

- The four mutations were run against `tests/test_params.py`, `tests/test_steps.py`, `tests/storage/test_calls.py`, `tests/base`, `tests/mcp`, `tests/shell`, `tests/kernel_store` and `tests/test_sync.py`; the rest of the suite was not run against them.
- The test reads the dict at the gate. A verb that gated one dict and handed its route another would pass it; no verb was read to do so, and the 28 dicts are one for each of the 28 verbs (EXECUTED: the `grep -c` above).
- Whether the `exec` store-back of `cwd` is still needed was not decided. No test fails without it now that a step resolves a `str` by its own text; the line is kept, since it is what makes the step and the storage's call hold one object.
- The cost of choice (a) is INFERRED from the validation of S2; no count of path constructions was taken.
- Postgres was not run; nothing here reaches a storage.

## Choices to confirm

1. How a verb's arguments come to be stated once. The build waits for this ruling.
   - (a) The step carries the caller's raw text beside the canonical path, `steps.build` refuses an unresolvable path with `vfs.invalid`, and a step is built for every call and routed. What it changes: the public fields of `Step`; `steps.build` becomes a gate that returns a step or a refusal; the kernel must resolve the caller and answer a closed kernel before it builds the step, to keep today's order of refusals; the policy spec's decision 3 and its "pays nothing" sentence are reversed. What it costs: one frozen dataclass on each of about 150,000 verb calls a day, and one canonical `Path` for each item of a batch on every call with or without a policy, which the routes must then read from the step and not resolve a second time, or the nightly batch's million paths are resolved twice (INFERRED). What it buys: one value from the gate to the storage, the four store-back sites and the 28 dicts gone, and S2 closed as written.
   - (b) The step is built only when a policy is typed for the verb, as today, and the call dict is generated from the verb's parameter rows in `vfs.params` and never written by hand. What it changes: nothing a caller or a policy can see. What it costs: one generated mapping a call in place of one literal, and the arguments are still stated twice, in the signature and in the generated dict, with the store-back sites kept. What it buys: the 28 hand-written dicts gone and Q2's drift made impossible; S2's three forms remain.
   - (c) The shape stays as the policy spec decides it, and a test holds each verb's call dict to its signature and the table. What it changes and costs: nothing at run time. What it buys: the drift fails a test; the dicts, the store-back sites and the three forms remain.
   - Side taken: (c), because it is additive, changes no behaviour and is the cheapest to reverse; its test is built and stays under (a) or (b) until the dicts are gone. (b) is the next step that needs no reversal of a declared outcome. (a) is the design the decision named and needs the policy spec's decision 3 reversed first.

## One line

A verb's arguments are still written by hand in 28 call dicts; building the step from the keywords would change an error kind, the order of two refusals, the rule a path is resolved under and the no-policy cost, so one test now holds each dict to its verb's signature and the parameter table, and the refactor waits for a ruling among three choices.
