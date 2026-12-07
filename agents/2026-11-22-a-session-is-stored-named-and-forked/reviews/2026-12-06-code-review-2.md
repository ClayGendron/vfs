# Second code review of a session is a handle asked for by authority and id: the revision after the first review

A second, narrow read by a reader that did not write the change and was given no account of how it was written. The contract is [the spec](../spec.md); the first read is [the code review of 2026-12-06](2026-12-06-code-review.md), with one Medium and three Lows. The revision is `657130ec..beb2f1da`, 3 commits, on branch `a-session-is-stored-named-and-forked`, to land on `dev`; the tree was clean at `beb2f1da` before and after this review. This read does three things: it reproduces each earlier finding against the code as it stands and checks that each fix has a test that fails without it; it reads the revision's own diff through the five lenses and the security lens; and it tries once more to make two owners share an owner key, or one owner hold two. It does not repeat the first read's passes over code the revision did not touch.

Run for this review: `tests/test_session_ids.py`, `tests/test_authority.py`, `tests/base/test_session_handle.py` and `tests/lint`, 273 passed (EXECUTED); `ruff check`, `ruff format --check` and `ty check` over the five changed Python files, all at zero (EXECUTED); `scripts/docs_export.py --out <scratch>`, 62 names and 486 members, exit 0 (EXECUTED); two mutants, applied from a scratch backup and restored by copy, `git status` clean after (EXECUTED); and one probe script outside the tree, of 47,212 authorities and three refusal lengths (EXECUTED). Not run, by the rules of this pass: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check` and the engine legs; the revision issues no statement.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Scope

- `2a68bbed` An owner key hashes each name as itself, and a session id is refused by its length before anything else reads it
- `28811f96` The planned session page names only the format characters a path refuses
- `beb2f1da` Two shell tests of the refusal roll-up are specified to run under no wall

The revision touches 8 files, 127 lines in and 22 out: `src/vfs/authority.py`, `src/vfs/session_ids.py`, three test files, the planned-API page `documentation/reference/planned-api/sessions-and-turns.md`, the spec, and a new spec in `agents/2026-12-06-two-shell-tests-of-the-refusal-roll-up-run-under-no-wall/`.

## The earlier findings

1. **M1, fixed.** `owner_key` now hashes `json.dumps(..., ensure_ascii=False)` encoded as UTF-8 with `surrogatepass` (`src/vfs/authority.py:430-432`). `Principal(chr(0x1F600))` and `Principal(chr(0xD83D) + chr(0xDE00))` give 2 keys (EXECUTED). The pinned key of `ada` is unchanged, `c89785ff…dd55` (EXECUTED). Test: `tests/test_authority.py::test_a_surrogate_pair_is_not_the_character_it_encodes`; with the old ASCII encoding restored it fails, and only it fails, among the owner-key tests (EXECUTED mutant). The spec's decision 7 and the docstring now say the same (READ).
2. **L1, fixed.** The docstring of `check_session_id` (`src/vfs/session_ids.py:45-49`) and the planned-API page say "none of the format and bidi characters a path refuses" and "none of the format characters a path refuses", the fix text of the first read word for word (READ). Wording only; no test is owed.
3. **L2, fixed.** The byte length is checked straight after the type (`src/vfs/session_ids.py:60-61`); `len(id) > 255` is tested first, which is sound because every code point is at least one byte, so a long id is never encoded whole (READ, INFERRED). The refusal names no part of the id. Test: `tests/test_session_ids.py::test_an_id_over_the_limit_is_refused_by_its_length_and_never_echoed`, 5 cases; with the length check moved back after the other clauses, 3 cases fail (leading space, slashes, lone surrogates) (EXECUTED mutant). The other 2 cases pass under the mutant, because the old last clause refused them with a short message as well; three red cases are enough to pin the order. The old `byte_length` used a strict encoder that a lone surrogate would have broken; it was unreachable then and is gone now (READ, `src/vfs/paths.py:555-557`).
4. **L3, fixed.** `test_an_anonymous_authority_owns_no_session` (`tests/base/test_session_handle.py:65-82`) now asks seven ways: three on the kernel, a kernel whose default is the anonymous authority, and three on the synchronous face, each with 1 `vfs.invalid` (EXECUTED). The `sync_fs` fixture builds a facade with no default authority (READ, `:33-35`), so `sync_fs.session()` reaches the anonymous refusal as the spec says.

## Findings, most severe first

1. **L1** (Contract, drift) The docstring of `check_session_id` (`src/vfs/session_ids.py:54-55`) and the spec (`spec.md:180`) say no refusal repeats more of an id than 255 bytes. The normalisation refusal repeats the id twice, as its `repr` and as the `repr` of the normalised text, and `repr` writes a non-printing character as an escape of up to 10 characters. So a 253-byte id of a leading space and 63 tag characters gives a 1,332-character message, and one of a leading space and 84 U+200D gives 1,080 (EXECUTED). The message is still bounded by a small constant, which is what L2 asked; only the words overclaim, and `test_a_refusal_echoes_at_most_the_longest_lawful_id_twice` pins the bound for ASCII alone. Fix text for the docstring: "The length is checked first, so no later rule reads more than :data:`SESSION_ID_MAX_BYTES` bytes, and a refusal repeats an id of at most that length, at most twice, as its ``repr``."; the spec's sentence to match.

No High and no Medium.

## Lenses, over the revision's diff

### Contract

Method: the two changed docstrings, the spec's changed decisions 7 and 8 and its changed test lists, the planned-API page and the three commit messages were read against the code at `beb2f1da`. The order of the id checks in the code is the order the spec now lists (READ). The owner key's docstring claims match the code (EXECUTED, probe below). Close-out: L1 only.

### Scale

Method: the new length check and the new encoding were costed. The length check reads at most 256 code points before it refuses, and every later clause reads at most 255 bytes (READ). The owner key encodes a payload of at most 66 names once a call, as before. Close-out: nothing grows with input size; the revision removes the one unbounded read the first read found.

### Tests

Method: each new and changed test was run, and each fix was undone in a scratch copy to see its test fail, as listed under "The earlier findings". No test reads a clock. The new spec for the two shell tests changes no test in this revision (READ). Close-out: clean.

### Ownership

Size: `src/vfs/authority.py` 482 to 484, `src/vfs/session_ids.py` 87 to 88 (EXECUTED, `wc -l` at `657130ec` and `beb2f1da`). No module held at its count is raised, and `tests/lint` is green (EXECUTED). The length rule stays in `vfs.session_ids` and the key in `vfs.authority`. Close-out: clean.

### Adversarial

Method: one probe built 47,212 authorities over 29 names chosen to stress the key's text: NFC against NFD (`café` two ways), the Angstrom sign against A with a ring, a lone surrogate against U+FFFD, a lone high and a lone low surrogate, a surrogate pair against its astral character, two U+FFFD against a pair, a quote, a backslash, a quote after a backslash, a comma, both brackets, `"],["` and `",["`, a newline against the two characters `\n`, a NUL against the six characters `\u0000`, U+2028, and short ASCII names. Each name was an actor alone; each was an agent's actor for every subset of one or two names, and for three names under three actors; and each owner was built a second time with its subjects reversed, repeated, and given other kinds and scopes. Result: 23,577 owners and 23,577 keys, 0 keys shared by two owners, 0 owners with two keys, and every payload decodes back to its owner (EXECUTED). An actor `a",["` for `b` and an actor `a` for `",["b` give 2 keys (EXECUTED). NFC and NFD names give two keys, which is right: a `Principal`'s `sub` is stored unchanged and the grants also see two names (READ, `src/vfs/authority.py:111-114`). INFERRED, why no collision is possible: JSON with `ensure_ascii=False` escapes every quote, backslash and control character, so its text parses back to one list; UTF-8 with `surrogatepass` gives every code point, surrogates included, its own byte sequence, so the bytes decode back to one text; and `sorted(set(...))` gives one order for one set of names. Close-out: no collision and no split found.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, over the revision's diff; blocks read in `ATTACK-CLASSES.md`: Cryptography and secrets, Resource and file handling. Records. `rejected`: two owners sharing a key, by the probe above (EXECUTED). `rejected`: an exception from the new encodings, since `surrogatepass` encodes every `str` and `json.dumps` with `ensure_ascii=False` encodes every `str` (INFERRED, and EXECUTED over 47,212 authorities and a million lone surrogates). `rejected`: an unbounded refusal, since the length rule refuses first and echoes nothing (EXECUTED). `confirmed`, informational: a normalisation refusal can run to about 1,300 characters for a lawful-length id, L1.

## Standards checks

- Tests first: both fixes have a test that fails without them (EXECUTED mutants).
- Tooling: `ruff check`, `ruff format --check` and `ty check` at zero over the changed files; no spec, ruling or review number in a comment or docstring under `src/` (READ, and `tests/lint` green).
- The new spec under `agents/2026-12-06-two-shell-tests-of-the-refusal-roll-up-run-under-no-wall/` is impersonal and one line per paragraph (READ); it is work found and not done, written as a spec, as the rules ask, and touches no code here.
- Other specs' probes, such as those of the action-log spec, still copy the old ASCII form of the key; they are probes of unbuilt specs, and the key they will store is the one `owner_key` computes (READ). Not a finding of this change.
- Documentation check: the revision changes two docstrings and one planned-API page and needs nothing more; no new public name and no new term; the docs export runs clean (EXECUTED).

## Disposition

M1, L1, L2 and L3 of the first read are closed by `2a68bbed` and `28811f96`, each verified above. L1 of this read awaits an answer; it is wording and does not hold the landing.

## Verdict

Lands: each earlier finding is fixed and pinned by a test that fails without its fix, the revision breaks nothing the tests or the probes reach, and the owner key gave one key to each of 23,577 owners; one Low on the wording of the refusal's echo bound remains.
