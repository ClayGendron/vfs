# Code review, round 2: a caller has a home at /home (part 18)

- Scope: `018683f8..ffea2006`. HEAD resolved as `ffea20068c7391151ab4b0996ff69297cc7fa47f`. The working tree was clean. Round 1 reviewed `018683f8..6ed37760`. One commit was added since then, `ffea2006` "Judge the proof of a first write as though the caller's home stood". It touches `homes.py`, `judgements.py`, `descent.py`, three test files and decision 3 of the part.
- Contract: the part file `agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-18-a-caller-has-a-home-and-is-shown-its-own-part-of-everyone-elses.md`, and round 1's review `P18-code-review-1.md`. The fix report was not read before this verdict was formed.

## Verdict

Lands. Round 1 raised one problem, and it is fixed. Before the fix, `admits` refused a named caller's first write into its own unmade home. Now the proof judges as though the home stood, and it writes nothing. A parity probe ran 96 cases across the verbs, sealed and unsealed `/home`, and three root postures. In every case that involves a home, the proof answers exactly what the verb answers. Four of round 1's five nits are fixed and pinned. The fifth was left open as acceptable. The linters are at zero, and the touched tests pass on memory, SQLite and Postgres. What remains are nits: two branches that no test pins, and one mismatch that only appears when the system has stored a file at `/home`.

## Round 1's problem, checked

1. **The `admits` proof refused the first write into a caller's home.** Fixed.
   - `admit_op` (`judgements.py:531`) asks `home_wanted` the same way the verb does. `assume_home` (`homes.py:139`) then puts the rows the proof should assume into `session.info[ASSUMED_KEY]`: a live home row owned by the caller, plus a `/home` row where the seal would make one. Those rows live only on the proof's own read session. The live side of `rows_by_path` (`descent.py:280`) answers them wherever nothing is stored. Where `/home` is sealed but missing, nothing is assumed.
   - The proof's session is new for each attempt (`_rows` in `backend.py:2187`), so assumed rows cannot leak into another call. A retry builds them again. Only `admit_op` sets `ASSUMED_KEY`, so no verb's write session sees it.
   - Round 1's probe, `probe2.py` (a probe script), run again: under a matching write policy, `fs.write("/home/ann/notes.md")` answers `True`, and `/home/ann` then stands. A cross-mount copy into the unmade home succeeds.
   - `parity.py` (a probe script) compares `storage.admits` with the kernel verb, each on a fresh file system. It covers:
     - `/home` unsealed and sealed;
     - root postures `none`, `read` and `read_write`;
     - write: plain, `parents` deep, deep without `parents`, `if_absent`, `append`;
     - mkdir: of the home, with `exist_ok`, with `parents`, deep with and without `parents`, and of `/home`;
     - copy to a path beneath the home, and to the home's own path;
     - move, and restore with `to`.

     All 90 home cases match. The six cases marked DIFF are a write to a trash path. There the kernel refuses `vfs.invalid` before it reaches storage, and storage answers `not_found /trash`. This difference has nothing to do with homes and does not depend on the fix.
   - Round 1 asked for these tests. Both exist and both pass:
     - (a) `test_a_first_write_under_a_write_policy_makes_the_home` in `tests/base/test_homes.py`.
     - (b) `test_a_proof_beneath_an_unmade_home_answers_as_the_make_and_writes_nothing` in `GrantsContract`. It checks `mutations()` and checks that another caller's home still gets the verb's refusal.

     The no-home-directory row also gained a proof assertion.
   - Mutations, each run in a scratch copy (`mut` (a probe script), confirmed by `vfs.__file__`):
     - Removing the "sealed and missing" guard is caught, by the no-home-directory row on memory and SQLite.
     - Unbounding `destroy_plan`'s read for `/home` (round 1's nit 2) is caught by `test_a_named_callers_retention_leaves_homes_and_the_systems_takes_them`.

## Round 1's nits, checked

- Handed `HOME` kept after the caller's: now pinned by a direct `_with_home` assertion in `test_a_home_an_env_names_is_replaced_by_the_callers`.
- The `/home` bound in `destroy_plan`: now pinned by `admits(DestroyCall(/trash))` for a named caller. The mutation is caught.
- The second spelling in `posture_below_open`: left as it was. Round 1 called it acceptable.
- `KeptApart` and `NOTHING_KEPT` placement: they now sit with `descent.py`'s shared types, next to the new `ASSUMED_KEY`.
- The hand-toggled `keeps_homes` in the test: it is now restored in a `finally`.

## Problems

None.

## Nits

- `src/vfs/storage/backends/database/judgements.py:535`: the early return for `assumed.itself`, which admits a `mkdir` of the home outright, is never what makes a test pass.
  - Mutation: disable it (`and False`). The home tests and the conformance home tests still pass, 35 of 35. With the home assumed, the mkdir judgement already admits the call.
  - The branch is executed, so coverage holds, but it is not needed today.
  - Fix: remove it, or pin a case that needs it.
- `src/vfs/storage/backends/database/homes.py:162`: `postures.setdefault(HOME_ROOT, "none")` is not pinned.
  - Mutation: remove it. 35 of 35 tests still pass.
  - The label of an assumed row does not change any answer a test checks for the caller's own home.
  - Fix: keep it and pin it with a label-reading assertion, or drop it.
- `src/vfs/storage/backends/database/homes.py:155-161`: `assume_home` checks only that some row stands at `/home`, not that the row is a directory.
  - Probe `filehome.py` (a probe script): the system writes a file at `/home`, and nothing is sealed.
    - The proof of ann's write to `/home/ann/x` answers `True`.
    - The verb answers `vfs.exists /home`.
  - Sealed, the proof answers `not_found /home` and the verb answers `wrong_kind /home`.
  - This happens only when a host stores a non-directory at `/home`. The verb still judges the call, so it never grants anything. But it is a gap in "the verb's exact refusals".
  - Fix: read `kind` in the same `rows_by_path` call, and assume nothing when the row at `/home` is not a directory.
- `tests/shell/test_host.py:1980` calls the private `host_module._with_home` directly. That is acceptable for pinning the env shape.

## Whole change, again

- Contract: the round 1 decision table still holds. Decision 3 now also describes the proof, and `assume_home` builds what that text says. Every named test exists.
- Scale: `assume_home` is one `rows_by_path` of two paths and one `posture_rows` read along the home's chain. It runs only when a call wants a home. Its size does not depend on the call's size. The verb path pays one `session.info.get` per `rows_by_path` call, which costs nothing measurable. No statement grows with batch size.
- Tests: they count statements and mutations and never read a clock.
- Ownership: the proof now shares `home_wanted` with the verb. The make (`make_home`) and the assumption (`assume_home`) sit side by side in `homes.py`. That is the right owner. The verb path and the proof path both reach the knowledge through one module.
- Adversarial:
  - The parity matrix: one trash-path difference, unrelated to homes.
  - A file at `/home`: see the third nit.
  - A deleted row at `/home/ann`: sealed and unsealed both match.
  - Another caller's unmade home: the proof's refusal equals the verb's.
- Security: the assumption is limited to the caller's own home segment. It is held only on a read session that writes nothing. It is never cached across calls. It cannot widen anything the verb would grant, because the verb judges again. No finding.

## Commands run (last lines)

- `vx python -c "import vfs; print(vfs.__file__)"`: a path under the tree reviewed.
- `vx pytest tests/base/test_homes.py tests/shell/test_host.py tests/storage/test_conformance.py -k "home or retention or destroy" -n 2`: `107 passed in 35.28s`.
- Postgres 16: `vx pytest tests/storage/test_conformance.py tests/base/test_homes.py -m postgres -k "home or retention or destroy" -n 1`: `43 passed in 41.57s`.
- `vx ruff check src/ tests/`: `All checks passed!`.
- `vx ruff format --check src/ tests/`: `582 files already formatted`.
- `vx ty check src/ tests/`: `All checks passed!`.
- `vx pytest tests/lint -n 1`: `57 passed`.
- Probes: `probe2.py` (a probe script), `parity.py` (a probe script) (output in `parity.out`), `filehome.py` (a probe script).
- Mutations: `mutate.sh` (a probe script), five mutations: three caught, two survived (the first two nits).

Not run:
- the whole suite, `scripts/ci.sh` and `scripts/docs.sh check` (run after the merge);
- the slow 10,000-entry test on Postgres;
- the parity matrix on SQLite and Postgres (it ran on memory only; the contract tests cover the other two engines);
- a cancellation or a deadline that passes during `assume_home`.
