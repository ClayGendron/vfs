# Spec review: `/.vfs` is a directory on every storage, nothing can be written beneath it, a wasm module is sniffed as `application/wasm`, and `/.agents` is gone

Reviewed: [the spec](../spec.md), at commit `d248d2a4` on the branch `the-meta-root-is-synthesized-and-refuses-every-write-beneath-it`, which is cut from the head of the branch of pull request 65 ("A deleted row gives up its path, and destroy replaces sweep"), 52 commits ahead of `origin/dev` and 0 behind it (EXECUTED, `git rev-list --left-right --count HEAD...origin/dev`). The spec was checked against an older `dev` at `27f3d24d`; this review reads it against the tree it would be built on, which carries the deletes work. Read with it: [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the deletes spec](../../2026-11-24-a-deleted-row-gives-up-its-path/spec.md) decisions 9, 11 and 12, `AGENTS.md`, `context/standards/how-we-code.md`, `context/standards/testing.md`, and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict; no question was put to the review. Probes run: two scripts kept outside the repository under the session scratchpad, `metaroot/p1.py` and `metaroot/p2.py`, each run with `uv run python` on SQLite in memory. `p1.py` re-ran the spec's facts about the meta root, the writes beneath it, the paging, the grammar refusals, the scoped glob, the permission alias, the wasm sniff and `run`; `p2.py` re-ran the per-caller answers under root posture `none` and the destroy under a rule at `/trash`. Every result is quoted beside the claim it checks below. The box was 30 minutes; all thirteen steps were reached. Not reached: Postgres (no leg was run), the statement counts of the Cost section, and the sibling specs, which were not re-read.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1: holds; the meta root is a `vfs.not_found` on a fresh root and at a mount today (EXECUTED, `p1.py`: `stat`, `ls`, `tree` of `/.vfs` and `stat`, `ls` of `/data/.vfs` each `vfs.not_found` at that path). The precedent cited at `reads.py:917` and `reads.py:121-123`, `:1013` has moved: the head is synthesized at `reads.py:979`, skipped by `screen` at `reads.py:289`, and `_VIEW_HEADS` lives in `descent.py:76` (READ). M2.
2. Decision 2: holds; a named caller under posture `none` gets a bare `/.vfs/trash` and an anonymous one `vfs.unauthenticated` at `/` (EXECUTED, `p2.py`).
3. Decision 3: holds as a claim about answers. INFERRED: the statement count is equal between the two worlds only when no row is stored at `/.vfs`; a stored, hidden `/.vfs` costs one road statement (`reads.py:303-306`, READ), so the leak test compares answers, which is what it states. Note, not a finding.
4. Decision 4: holds; the merge it cites is `keyed` (`keyset.py:203`, used at `listings.py:267`), not `frontier_page` (READ). L1.
5. Decision 5: holds; `tree /.vfs` today leaves the head out (EXECUTED, `p1.py`: `tree /.vfs` after writes answered `/.vfs/bin`, `/.vfs/bin/x`, `/.vfs/other`). The departure from the landed pin is named.
6. Decision 6: holds for the `not_found` record; it leaves unstated that a synthesized root joins a scoped `glob` whose name arm matches it, as a stored one does today (EXECUTED, `p1.py`: `glob("*", paths=("/.vfs",))` answered the row `/.vfs`). L2.
7. Decision 7: holds and composes with the deletes work: the trash branches of `check_reserved_path` now admit `restore` and `destroy` beneath the head by `TRASH_TARGET_VERBS` (`paths.py:902`, READ), and a branch that excludes the whole trash region never reads the verb. Its precedent lines are stale (`paths.py:888-889` is now `:898-903`; the mount gate is `check_target_path` at `base.py:2868-2872`, not `check_reserved_path` with `head_ok=op == "sweep"` at `:2745-2749`). For `destroy` in a mount's coordinates `check_target_path` answers its own address refusal (`paths.py:914-915`) before the new branch, so the reason differs by coordinate; the kind and path do not. M1.
8. Decision 8: does not hold as written: it describes the tree before the deletes work ("the trash head passes for `sweep` only and every path beneath it is refused") and says the unit writes `sweep`, which the tree no longer has (EXECUTED, `grep -rn sweep src/vfs` finds no verb). M1.
9. Decision 9: holds; today the three callers get three answers at `/.vfs/q.txt` (EXECUTED, `p2.py`: the system actor and a named caller `vfs.not_found` at `/.vfs`, an anonymous caller `vfs.unauthenticated` at `/.vfs/q.txt`). The roadmap text it quotes was not re-read.
10. Decision 10: holds; the three existing grammar refusals answer `path` `None` with `data["raw"]` set (EXECUTED, `p1.py`), and `_invalid_path` is at `base.py:3183`, not `:3059-3067` (READ). M2.
11. Decision 11: holds; `set_posture("/.vfs/bin", "list")` succeeds as the system actor (EXECUTED, `p2.py`). The grant route asks the mount gate, which runs the grammar only for `MUTATING_OPS` (`base.py:2075-2078`, `:2869`, READ).
12. Decision 12: holds; `staging.py:214-219` still refuses only the trash view at the seam (READ). The parent rule it cites at `staging.py:226` is `parent_gate` at `:222` (READ). L3.
13. Decision 13: holds and agrees with the deletes work, which already judges a `restore` or `destroy` beneath the head at its stored path (`_gated`, `base.py:3199-3202`, READ); what remains on the alias is `destroy` at the head and the grant writes. EXECUTED, `p2.py`: `destroy("/.vfs/trash")` by a named caller under `read_write(read=["/trash"])` answers `vfs.read_only` "by a mount rule". The test it names, `test_a_trash_view_sweep_keeps_the_point_gate`, is now `test_a_trash_view_destroy_keeps_the_point_gate` and holds the rule `/trash/x`, not `/trash` (READ, `tests/base/test_gates.py:467-474`). M1.
14. Decision 14: holds, on AGENTS.md "Project stage".
15. Decision 15: holds; both headers sniff `application/octet-stream` today (EXECUTED, `p1.py`).
16. Decision 16: holds; every name it removes is where it says (`paths.py:56-59`, `:661-683`, `:727-740`, READ), and the only outside user is `skills.py:31` (READ, a search of `src/`). `docs/reference/metadata-paths.md:11` names a `/.vfs/<endpoint>/__meta__/...` namespace that nothing serves and that decision 7 refuses; the spec does not name the page. L4.
17. Decision 17: holds.
18. Decision 18: holds in substance; the block is at `README.md:101-109` today (READ). Its first path line, "on every storage", is true only once the synthesized meta root lands, so a landing that refuses writes without synthesizing must word that line for itself. Folded into M3.
19. Decision 19: does not hold as written: the size baseline is `base.py` 3,218 and `reads.py` 1,149 (READ, `tests/lint/allowlist.py`), not 3,090 and 1,164; `ROAD_FIELDS` is at `reads.py:133`; the live side's kinds are built in `classify_unresolved` at `descent.py:381-421`, not `reads.py:1002-1006`. M2.
20. Decision 20: holds; `run` at `/.vfs/bin/paint` answers `vfs.unsupported` at `/` (EXECUTED, `p1.py`); `run` is in `EXEC_OPS` alone (`ops.py:89`, READ).
21. Decision 21: holds.

## Acceptance criteria, countable as written

1. The grammar tests in `tests/test_paths.py`: countable; each names its inputs and the pair it answers.
2. `test_gates.py::test_nothing_beneath_the_meta_root_is_a_write_target`: countable (40 cases, 0 calls), but it spells the verb `sweep`, and it pins the single-path forms only, where decision 7 promises the `observations=`, `entries=` and pair-batch forms in both coordinates. M1 and M4.
3. `test_a_grammar_refusal_names_the_path_it_refused`, `test_the_meta_root_refusal_is_the_same_for_every_caller`: countable; the second counts 0 statements by a spy.
4. `test_a_trash_view_sweep_keeps_the_point_gate`: names a test that no longer exists. M1.
5. `test_run_beneath_the_meta_root_is_not_judged_by_the_grammar`, `test_a_posture_beneath_the_meta_root_lands_in_the_mount_that_holds_it`: countable pins.
6. `test_dispatch.py` and `test_write_at_scale.py` rows: countable.
7. `test_mounts.py::test_the_meta_root_lists_its_heads_at_the_root_and_at_a_mount`: countable.
8. The permission leak test: countable.
9. The three contract rows and the two `test_reads.py` rows: countable; the statement-count row compares counts, never time.
10. The media, models, skills and lint rows: countable; the size-lint row names stale counts. M2.

## The tests and the scope

- Scope: not one landing. Three behaviours stand apart, each true and complete alone: the router refusing every mutation beneath the meta root with the path named and the alias gone (router and permission map, no storage change); the synthesized meta root (two storage modules, three contract rows, the Postgres leg); and the wasm sniff with the `/.agents` retirement (paths, media, skills, README, lint). M3.
- Depends on: the deletes work of pull request 65, reviewed and green, not merged to `dev`; this branch is cut from its head, so its shapes are the tree read here. The siblings 169-2, 169-3, 169-4, 170-2, 170-3, 170-4, 179-1, 179-10 and 181-4 are drafts, not built; none is a dependency of this unit.

## Scale and the production posture

- The grammar branch is one prefix comparison per mutated path in each coordinate: about 2,100,000 a day at the reference deployment's 1,050,000 writes, 20,000 for a 10,000-entry batch, no statement and no allocation (INFERRED from `paths.py:886-904`).
- `_invalid_path` resolves the caller's text once per refused call; an admitted call pays nothing.
- The alias removal takes one map resolution per permission layer off every gated write.
- The synthesized rows add no statement when no row is stored at `/.vfs` (INFERRED; the Cost table's counts were not re-run). Nothing grows with input; no `IN` list, insert or update is added; no lock is taken; no read waits on a writer.

## Constitution and AGENTS.md checks

- Primitives: Namespace and Entry; no sixth thing.
- Articles touched: Article 1.5's `__meta__` address is named and left to roadmap story R5.
- Posture: a 10,000-entry batch is refused whole by a comparison per entry, before any statement; both engines take the same path because the refusal is in the router; an unknown dialect is unaffected; no numpy, no designed cap, counts never clocks.

## Premortem

1. The build follows the spec's `sweep` and its line numbers and edits code the deletes work replaced: M1 and M2.
2. A batch form or the mount coordinate of a batch slips past the grammar because no test pins it: M4.
3. The build tries all of it in one pull request, the storage half needs the Postgres leg and the size baselines, and the router refusal waits behind it: M3.

## Findings, most severe first

1. **M1. The spec predates the deletes work it now sits on** ([Builds on](../spec.md#builds-on), decisions 7, 8, 13 and 20, [Tests](../spec.md#tests)): it names `sweep`, the mount gate's `check_reserved_path(head_ok=op == "sweep")`, and a trash grammar that refuses every path beneath the head, where the tree has `destroy`, `check_target_path` and `TRASH_TARGET_VERBS`. Consequence if built: tests named for a verb that does not exist, and a decision 8 that describes code that is gone. Closes with: decisions 7, 8 and 13 and the Tests rewritten to `destroy`, `check_target_path` and `test_a_trash_view_destroy_keeps_the_point_gate`, and decision 7 stating that `destroy` in a mount's coordinates is refused by its own address rule first, with the same kind and path.
2. **M2. Citations and the size baselines are stale** (decisions 1, 10, 12, 19, [What the code does today](../spec.md#what-the-code-does-today)): `base.py` is held at 3,218 and `reads.py` at 1,149; `_VIEW_HEADS` and `classify_unresolved` are in `descent.py`; `_invalid_path` is at `base.py:3183`. Consequence if built: a decision that rests on counts the lint will not hold. Closes with: every cited line re-read on this branch, and decision 19 restated against the baselines that stand.
3. **M3. The spec is three landings** ([Scope](../spec.md#scope)): the router refusal, the synthesized meta root and the `/.agents` retirement share no code and each is true alone. Closes with: a Landings section, landing 1 the refusal on every mutating verb of every face with the path named and the alias gone, landing 2 the synthesized meta root, landing 3 the wasm sniff, `/.agents` and the lint, and the README's first path line worded per landing.
4. **M4. Decision 7's batch forms are promised and not pinned** ([Tests](../spec.md#tests)): only `entries=` at the root is tested. Closes with: a test that sends an `observations=` delete, an `entries=` write and a pair batch of `move` and `copy`, each with one entry beneath `/.vfs` and one beneath `/m/.vfs`, and counts one `vfs.invalid` naming that path and 0 storage calls.
5. **L1. The page merge is `keyed`** (decision 4). Fix text: "and is merged under the page's frontier by `keyed` (`keyset.py:203`), as `_ls_page` already merges it for a stored meta root (`listings.py:267`)."
6. **L2. A scoped glob shows the synthesized root** (decision 6). Fix text: "A scoped `glob` whose name arm matches `/.vfs` returns the synthesized root row, as it returns a stored one today."
7. **L3. The parent rule's line** (decision 3). Fix text: "the seam's parent rule (`parent_gate`, `staging.py:222`)".
8. **L4. A docs stub names the refused namespace** ([What the docs must say](../spec.md#what-the-docs-must-say)). Fix text: "`docs/reference/metadata-paths.md` says that `/.vfs` holds the trash view and that nothing is written beneath it."

## Checked and found clean

Decisions 2, 9, 11, 14, 15, 17, 20 and 21 against the tree; decision 13 against the deletes spec's decision 9; decision 12 against the seam's trash refusal; the absence of any `src/` writer beneath `/.vfs` (READ, a search for `METADATA_ROOT` and `"/.vfs`); every test name the spec cites as existing exists (EXECUTED, a search of `tests/` for 32 names), apart from the renamed trash test of M1; the 40-case doubles (`RecorderFS`, `RunnerStorage`); the constitution and the posture. The spec does not fight what pull request 65 built: the new branch excludes the trash region, so `restore` and `destroy` keep every address they have.

## Disposition

1. M1: fixed: decisions 7, 8, 13 and 20, Builds on and the Tests now say `destroy`, `check_target_path` and `TRASH_TARGET_VERBS`, decision 8 describes the tree on this branch, and decision 7 states the `destroy` address rule in a mount's coordinates. READ, confirmed.
2. M2: fixed: the citations are re-read on `d248d2a4` and decision 19 is restated against 3,218 and 1,149. READ, confirmed.
3. M3: fixed: a Landings section cuts the spec in three, and landing 1 is the one built. READ, confirmed.
4. M4: fixed: `test_gates.py::test_every_batch_form_is_refused_beneath_the_meta_root` is added to landing 1. READ, confirmed.
5. L1, L2, L3, L4: fixed with the fix text. READ, confirmed.

## Verdict

Not yet: M1, M2, M3 and M4. On `d248d2a4`.

2026-12-04, re-read on the amended draft over `d248d2a4`: Fit to build: landing 1, with landings 2 and 3 fit to build in their turn.
