# Spec review: A verified token becomes an authority at the edge and nowhere else

Reviewed: [the spec](../spec.md), the draft of 2026-11-25 as committed at `ea2f8636`, on the branch `a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else`, cut from the head of the door-token branch (`a-bare-authority-constructor-is-closed-by-a-door-token`, pull request 61, reviewed and green, not merged to `dev`). One reader, which did not write the spec, read it against that tree; the spec says it was checked against `dev` at `27f3d24d`, and the door-token unit it rests on has since been built on the branch below this one, so every citation was read again at `ea2f8636`. Read with it: [the door-token spec](../../2026-11-25-a-bare-authority-constructor-is-closed-by-a-door-token/spec.md) and its two reviews, [the roadmap](../../../context/standards/roadmap.md) at story I1 (`roadmap.md:412-421`) and D35 (`roadmap.md:1246`), [AGENTS.md](../../../AGENTS.md), the coding and testing standards, and the live tree, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict. Probes run: `grep` of `MAX_PRINCIPAL_ID_LENGTH` and of every `String(255)` in `src/vfs/models/rows.py`; the import lines of `src/vfs/results/envelope.py`, `src/vfs/results/kinds.py` and every module on the ladder's first rung; the ladder rule in `tests/lint/test_code_shape.py:52-77` and `:194-219`; `pyproject.toml:50-66`; the door-count pin `tests/base/test_authority.py:340-372`; the docs export `scripts/docs_export.py:114-131` and its live-tree tests `tests/scripts/test_docs_export.py:119-146`. The time box was 20 minutes; every step was reached, the premortem in brief. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. The door `authority_from_token` in `vfs.authority`, added to `_DOORS`, one `door=_DOOR` and one literal `provenance="edge"`: holds against the built door-token pin, which resolves a `_DOORS` entry without the `Authority.` prefix as a module function and counts `_DOOR` as doors plus two (READ: `tests/base/test_authority.py:355-372`); the door takes no `provenance` parameter, as that pin requires.
2. Bare subject, one issuer per principal space, the id rules and the move of the length declaration: holds; the declaration is now at `src/vfs/models/rows.py:144`, not `:142`, and four identity columns still spell `String(255)` rather than the declaration (READ: `rows.py:460`, `:539`, `:541`, `:561`), which the decision names only as "the affected identity columns" (L1).
3. `sub` the sole subject, outer `act` only, `act.iss` equal to the verified issuer: holds; it leaves open what a direct mapping with an `act.iss` and no top-level `iss` yields (L4).
4. `kind` literal, top-level `scope` to the subject alone, all else ignored: holds; the strict grammar of RFC 6749 refuses an empty string and a doubled, leading or trailing space, and the decision does not say whether those are refused (L2). `Principal.name` does not exist on this branch (READ: `src/vfs/authority.py:83-114`), so the conditional clause in Tests decides nothing (L7).
5. Two refusal kinds and the twelve cases: holds; `classified` and `_DETAIL_REQUIRED` are at `src/vfs/results/envelope.py:238-287`, not `:235-249` and `:266-284` (READ).
6. `TokenVerifier` and `PyJWTVerifier` in `vfs.mcp.auth`, `pyjwt[crypto]` in the `mcp` extra: there is no `mcp` extra in `pyproject.toml` (READ: `pyproject.toml:50-66`), so this unit creates it, and the decision does not say whether the umbrella `all` takes it (L3).
7. One RS256 key, required `iss`, `exp`, `aud`, zero leeway, `sub` left to the door: PyJWT from 2.10.0 validates `sub` and `jti` as strings by default (INFERRED from the PyJWT 2.10.0 changelog, confirmed in the build), so a signed integer `sub` would be refused by the verifier as `unauthenticated` and by the door as `invalid`, the split the decision forbids, unless the verifier turns those two checks off (M1). PyJWT turns a non-finite `exp` into an `OverflowError` and deeply nested JSON into a `RecursionError`, neither a `PyJWTError` (INFERRED), so the "one proof failure" needs a named catch (L6).
8. `MAX_TOKEN_BYTES` in `vfs.authority`, length before scan: holds.
9. Extraction of the error vocabulary into `src/vfs/result_errors.py`: holds; `vfs.results.envelope` imports `vfs.models` at `:42` and `vfs.models.version` imports `vfs.authority` at `:42` (READ). The ladder keeps units on one rung apart and `vfs.paths` shares a rung with `vfs.authority` today (READ: `test_code_shape.py:54`, `:207-208`), so the new module needs a rung of its own between them; the decision says the order but not the rung split (L5).
10. No credential in the envelope: holds; `to_payload` and `from_payload` are at `src/vfs/results/envelope.py:771` and `:797`, not `:747-773` (READ).

## Acceptance criteria, countable as written

- `test_verified_claims_build_the_expected_authority` and `test_a_bearer_reaches_only_its_expected_outcome`: countable for the twelve cases; "spy at the consumer to count zero door calls ... and zero verb dispatches" names a consumer that no file in Scope holds, since request handling belongs to 171-2 (M2).
- `test_invalid_principal_claims_return_one_classified_refusal`: countable once L2 and L4 decide the open shapes.
- `test_only_the_signed_subject_receives_its_scopes`: countable; the `Principal.name` clause is void (L7).
- `test_verification_failures_are_indistinguishable`, `test_the_verifier_uses_one_configured_key`, `test_the_byte_budget_precedes_decode`, `test_invalid_configuration_fails_at_construction`: countable.
- `test_only_the_token_door_mints_edge`: countable, an AST count of one.
- `test_core_identity_imports_without_the_serving_extra`: countable; `tests/test_package.py` exists (READ).
- `test_imports_point_down_the_ladder`: exists at `tests/lint/test_code_shape.py:391` (READ).
- `test_reexported_error_objects_keep_their_identity`: countable; `tests/results/test_results.py` exists (READ).
- `test_a_claimed_group_and_a_delegated_actor_disclose_no_hidden_rows`: countable once the layout is named (L8).
- `TestRevive::test_an_edge_overwrite_round_trips_without_its_bearer`: countable; `_versions` is at `tests/storage/database/test_trash.py:377` (READ).

## The diagram and the scope

- The diagram: none, and none is required by the agents spec shape; the unit adds one function, one optional module and one extracted module, all named in Decisions.
- The scope: one pull request, green at its end; the extraction of decision 9 is the largest part and keeps every old import path.
- The dependencies: 149-1, built on its branch under pull request 61 and not merged, while the spec calls it "unbuilt" and cites the authority module at the lines `dev` had (M3); 171-2, 170-5, 149-3 and H4, not built, with no build order needed.

## Scale and the production posture

- Nothing grows with input: one bounded token, two bounded ids, one bounded scope string, no statement, no lock, no cache per caller (READ: the Cost section). A 10,000-file batch is one call and one check.

## Constitution and CLAUDE.md checks

- No sixth primitive: the unit makes an authority, which every verb already takes. No numpy, no designed scale cap (the token bound is an admission bound named as raisable), imports at the top, no document citation in code. Count never clock: the expiry tests use a fixed instant.

## Premortem

- The verifier refuses a signed integer `sub` before the door sees it, and the two paths classify one token two ways (M1).
- A token with `"exp": Infinity` escapes the verifier as an uncaught `OverflowError` and reaches the transport as a crash, not a refusal (L6).
- The consumer spy is written against nothing, so the "zero door calls" pin is vacuous or the build invents a front (M2).

## Findings, most severe first

- M1, [decision 7](../spec.md#decisions): PyJWT at the pinned range validates `sub` and `jti` itself, so the verifier and the door would classify a malformed signed `sub` differently. Evidence that closes it: the decision names the two options set off (`verify_sub` and `verify_jti` false) and a case of `test_verification_failures_are_indistinguishable` with a signed integer `sub` that passes the verifier and is `vfs.invalid` at the door.
- M2, [Tests](../spec.md#tests): the consumer the spy sits on is in no file of Scope. Evidence that closes it: the test names a test-local composition, verifier then door then one verb, with a spy wrapping `vfs.authority.authority_from_token` and a counter on the verb, so the counts are of the real door and the real verifier.
- M3, [Builds on](../spec.md#builds-on): 149-1 is named as unbuilt and its lines as those of `dev`. Evidence that closes it: the section names the door-token branch and pull request 61 as built and unmerged, and the citations read at `ea2f8636`: constants `src/vfs/authority.py:42-69`, `Principal` `:83-114`, `_DOOR` and `_DOORS` `:122-124`, `Authority` `:127-243`, `rows.py:144`, `envelope.py:238-287`, `:771`, `:797`.
- L1, decision 2. Fix text: "The affected identity columns are `owner_id`, the version's `actor` and `source_identity`, and the version subject's `principal_id` (`src/vfs/models/rows.py:460`, `:539`, `:541`, `:561`), each declared `String(MAX_PRINCIPAL_ID_LENGTH)`; the length stays 255, so the schema does not change."
- L2, decision 4. Fix text: "A present `scope` that is not a string, is empty, or has a leading, trailing or doubled space, or a character outside `%x21 / %x23-5B / %x5D-7E`, is `vfs.invalid`."
- L3, decision 6. Fix text: "The `mcp` extra is created as `mcp = ["pyjwt[crypto]>=2.10.1,<3"]`, and the umbrella `all` takes it."
- L4, decision 3. Fix text: "An `act.iss` is compared with the top-level `iss` of the same mapping; when the mapping has no top-level `iss`, a present `act.iss` is `vfs.invalid`."
- L5, decision 9. Fix text: "`LAYERS` splits its second rung: `vfs.deadline`, `vfs.batching`, `vfs.ops`, `vfs.paths` and `vfs.vid` stay; `vfs.result_errors` takes the next rung alone; `vfs.authority` the one above it; `vfs.mcp` takes a rung between `vfs.sync` and `vfs`."
- L6, decision 7. Fix text: "The verifier maps `jwt.PyJWTError`, `ValueError`, `TypeError`, `OverflowError` and `RecursionError` from decoding to the one proof failure, and after decoding refuses an `exp`, `nbf` or `iat` that is a boolean or not finite."
- L7, Tests. Fix text: drop "If `Principal.name` exists, assert its value directly because the field is outside equality"; `Principal` has no `name` on this branch, and case 4 asserts whole-authority equality.
- L8, Tests. Fix text: "The layout is posture `none` at `/`, files `/hidden/a.md` and `/open.md`, read grants on `/hidden` to `group:private` and to `worker`; `/hidden/absent.md` is the miss control; SQLite only, through `DatabaseStorage`."

## Checked and found clean

- The door-count pin admits a module-function door with no change (READ: `tests/base/test_authority.py:355-372`).
- The construction-site pin refuses `_DOOR` outside `authority.py` (READ: `:340-352`), so the door must live there, as decision 1 says.
- `ResultError` and `classified` depend only on `vfs.paths`, the kinds table, Pydantic and the standard library (READ: `envelope.py:40-53`, `:78-287`); `stale_vid` names `Vid` under `TYPE_CHECKING` only and stays in the envelope.
- No module on the first rung imports a `vfs` module (EXECUTED: `grep`), so the rung split of L5 moves no edge upward.
- The docs export reads `__all__` and places an exported name by the path Griffe resolves (READ: `scripts/docs_export.py:114-131`, `:469-487`); moving `ResultError` changes its defining path, not its exported name, so its page stays where it is (INFERRED; checked in the build through `tests/scripts`).
- The trash test's `_versions` helper reads `actor`, `provenance`, `source_identity` and subjects from storage (READ: `test_trash.py:377-393`).

## Disposition

- M1: fixed: decision 7 names `verify_sub` and `verify_jti` set false and the integer-`sub` case. READ, confirmed.
- M2: fixed: Tests names the test-local composition and its two spies. READ, confirmed.
- M3: fixed: Builds on names pull request 61 as built and unmerged, and the citations read at `ea2f8636`. READ, confirmed.
- L1 to L8: fixed: each fix text is written into its decision or into Tests, and the behaviour choices are recorded under "Choices taken in the build". READ, confirmed.

## Verdict

Not yet: M1, the verifier's library would classify a malformed signed `sub` before the door does; M2, the consumer spy has no consumer in scope; M3, the dependency's state and every citation into it are stale. On `ea2f8636`.

2026-12-04, re-read on the amended draft: Fit to build.
