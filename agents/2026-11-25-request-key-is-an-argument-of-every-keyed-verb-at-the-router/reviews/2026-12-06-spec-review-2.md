# Spec review: Every keyed verb takes the same request key, and the router checks each mount before dispatch

Reviewed: [the spec](../spec.md) at commit `914e32c6` on branch `request-key-is-an-argument-of-every-keyed-verb-at-the-router`, the second read, after the revision that answers [the first review](2026-12-06-spec-review.md). `origin/dev` stands at `57c61c88`, whose `src/` and `tests/` equal this branch's (EXECUTED: `git fetch origin`, `git diff HEAD origin/dev --stat -- src tests` is empty). The reader did not write the spec or the first review. Read with it: the first review's findings M1, M2 and L1 to L9, each checked against the code it cites; [the rulings of 2026-12-05](../../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) at rulings 1, 56 and 74 and its Group 2 paragraph; [177-3](../../2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back/spec.md) at decisions 1 to 4 and its Builds on; [177-1](../../2026-11-25-every-mutating-verb-sent-twice-answers-as-a-pinned-replay-table-says/spec.md); [160-1](../../2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other/spec.md); [the follow-up end-to-end spec](../../2026-12-06-a-keyed-batch-across-two-database-mounts-replays-only-the-mount-that-committed/spec.md); [the review template](../../templates/review.md); `AGENTS.md`; and the live code at every line the spec cites. Not read: any summary of the spec, any account of how it was revised, any expected verdict. Probes run: EXECUTED, a script in the session scratchpad run from the main checkout at `a8861e6e` (the same `src/` and `tests/`): a `write(path="/b/f", content="x", if_vid=ABSENT)` at a `/b` whose `RecorderStorage(vid=False)` counts its `traits()` reads answers one `vfs.unsupported`, reads `traits()` once and calls the storage zero times; and a closed `VirtualFileSystem` answers a bad `if_vid` with `vfs.unavailable.backend`, not `invalid`. READ: `tests/support/base_doubles.py:32-148`, `:172-188`, `:346-363`; `tests/base/test_authority.py:278-289`; `tests/test_params.py:33-38`; `tests/test_sync.py:319-345`; `tests/lint/test_code_shape.py:59-91`; `src/vfs/params.py:37-91`, `:605-713`; `src/vfs/base.py:964-1066`, `:1281-1362`, `:1959-2125`, `:2469-2756`, `:2840-2911`, `:2951-3015`; `src/vfs/preconditions.py:100-118`; `src/vfs/session.py:154-278`; `src/vfs/sync.py:747-754`; `src/vfs/authority.py:240-256`, `:336-353`. Not reached: the Postgres leg and the docs build, which the rules of this pass do not run.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is each Medium and Low of the first review answered, by the code it cites?** Yes, all eleven (READ, and EXECUTED where marked).
   - M1, answered. Decision 7 now promises only that the two new refusals come before any route and the replay check after every item and after the vid check, and states today's per-item order and the pair refusal before the closed check without promising more. The code holds it: `_route_pairs` refuses a malformed pair before `_route_two_path`'s closed check (`base.py:2580-2596`, `:2491`), and each route takes path, `busy`, crossing and gate per item (`base.py:2498-2528`, `:2634-2651`, `:2707-2750`). "Refuses the caller" is gone from decision 7; a trace of it survives in the eighth test (L4 below).
   - M2, answered. Decision 9 and the "Sending a call twice" paragraph say two mounts over one set of tables share a key space, the first slice to claim runs and the other is refused `invalid`, and such a call is sent once per mount. 177-3 says "Two bindings of the same physical tables share the namespace for keys: identical local slices replay and different ones refuse" (decision 1) and refuses reuse with another fingerprint as `vfs.invalid` (decision 4). The case of identical slices is left out (L6 below).
   - L1, answered: `src/vfs/models/rows.py:151` is `MAX_MODEL_ID_LENGTH: Final = 255`.
   - L2, answered: 177-3's Builds on holds the quoted sentence word for word (EXECUTED: one `grep` match).
   - L3, answered: What the docs must say replaces the `_gate_params` sentence; the sentence is at `base.py:2851`.
   - L4, answered: the Scope's In list names `context/standards/roadmap.md`, and line 126 is the `request_key` state row.
   - L5, answered: decision 6 binds a declaring storage to declare `replay` from construction, and `backend.py:271` is the `durability` line it cites.
   - L6, answered: `4 * len(ALL_OPS) - 44`; `ALL_OPS` holds 25 ops, every one a method on all four faces, so 56 holds.
   - L7, answered: the Tests opening names the failure of the first two tests and of the rest.
   - L8, answered: Earlier decisions this reverses carries the renumbering for 177-1 and 160-1.
   - L9, answered: the fourth test counts zero records on the `vfs.authority` logger.
2. **Is the spec one pull request, green at its end?** Yes (READ and INFERRED). `vfs.storage.request_keys` sits in the `vfs.storage` unit, as `vfs.storage.slicing` does, and imports only `SupportsTraits` beside it; `vfs.authority`, `vfs.mounts` and `vfs.params` import only downward (`test_code_shape.py:59-91`). Only `base.py` is held in `MODULE_LINE_BASELINE`, and decision 10 raises it; `sync.py` at 815 and `session.py` at 469 lines stay under 1,000. `test_every_verb_signature_matches_the_table` compares names only (`tests/test_params.py:33-38`), and the new row matches the new parameter. `test_session_verbs_take_no_identity_argument` (`tests/base/test_authority.py:278-289`) compares the session signature with the router's minus `authority`, `if_vid` and `if_vids`; with the key last and keyword-only on both, the lists stay equal. The sync twin tests compare each twin pair, which grows together. No `src/` module reads `PARAMS` or a verb's signature outside `vfs.params` (EXECUTED: `grep` finds none), so the row reaches no wire.
3. **Is anything left for the build to invent?** Five small things, each a write-in below: the caller that the tests' keyed calls run as (L2), the `None` among the first test's bad values (L3), the trait read the vid case costs (L1), a sentence in the eighth test that names no case (L4), and the double that holds two writes at a barrier (L5). No name, default, error kind, detail text or module of the code is left open.

## Decisions, one line each

1. Decision 1 holds, on rulings 1 and 56 read as written; the write-gated verbs left out are exactly `DEVELOPER_OPS` (`ops.py:109-112`).
2. Decision 2 holds: the router places the key before `authority`, which is last on every keyed verb (`base.py:964-977`, `:1281-1290`, `:1352-1361`); the sessions take it last, and the parity test stays green (READ).
3. Decision 3 holds: the ladder puts `vfs.params` on the backends' rung, so the rule lives in `vfs.storage` as `range_violation` does (`params.py:25`).
4. Decision 4 holds: `ParamSpec` defaults to not required, nullable and `None` (`params.py:83-91`); `None` passes before any kind branch (`params.py:644-648`); an unknown kind falls through to the `str_set` check, so the new branch is needed (`params.py:689-691`).
5. Decision 5 holds at the async faces and the sessions over them: `_gate_params` runs before every route's closed check (`base.py:1033-1047`, `:1981-1982`); the sync facade refuses a closed kernel in `_result` before any verb runs, as it does today for every bad argument (EXECUTED; noted under Checked and found clean).
6. Decision 6 holds: every honoured trait is read at the call by one exact-value test (`preconditions.py:118`), and the construction rule answers the first review's L5.
7. Decision 7 holds as placed at the six sites; each site is the vid check or, for `_route_edge_batch` and `_route_grant`, the end of the gate loop (READ).
8. Decision 8 holds: every mutation reaches `_call_storage` through `_dispatch_entry` or `_dispatch_read` with its keywords passed through (`base.py:2951-2982`); the key is a route parameter and never joins the `kwargs` that `reaches_beneath` reads.
9. Decision 9 holds for slices that differ, on 177-3's decisions 1 and 4; it does not say what identical slices answer (L6).
10. Decision 10 holds, on ruling 74.

## Acceptance criteria, countable as written

1. `test_a_request_key_is_one_to_255_printable_ascii_characters`: countable: 94 of 256 single characters, three exact texts, the vocabulary entry.
2. `test_request_key_matches_the_keyed_set_on_every_face`: countable: the eleven names, 44 signatures with the key and `4 * len(ALL_OPS) - 44` without, the row on exactly eleven verbs.
3. `test_request_key_is_validated_before_routing`: countable: one `invalid` per bad value, zero calls and zero trait reads, an unconsumed generator, one call per good key; its good keys need a named caller (L2) and its bad values hold `None` (L3).
4. `test_a_keyed_call_needs_a_named_caller`: countable: three anonymous refusals with zero calls and zero log records, three named callers and a session reaching the double once.
5. `test_each_key_reaches_only_its_mutating_storage_call`: countable: calls carrying the key equal mounts reached over 19 forms, none keyless, two distinct keys at a barrier; the caller (L2) and the barrier double (L5) are unnamed.
6. `test_the_sync_faces_forward_a_request_key`: countable: one recorded key per keyed call through each sync face; the caller is unnamed (L2).
7. `test_a_missing_replay_trait_refuses_the_whole_keyed_call`: countable: one `unsupported` at `/b`, zero calls, one trait read per mount reached, over six shapes; the caller is unnamed (L2).
8. `test_a_keyed_call_meets_its_new_refusals_where_decision_7_places_them`: countable: one refusal kind per case and zero dispatches; "zero `traits()` reads" is false for its `if_vid` case (L1), and one sentence names no case (L4).

## The tests and the scope

- Scope: one pull request, green at its end (READ and INFERRED, question 2).
- Depends on: nothing unbuilt. The vid gate it copies is built (`preconditions.py:100-118`). 177-3 and 177-1 follow it and are specified and not built; 160-1 and the guarded session change nothing here until they land; the end-to-end spec waits on this spec and 177-3.

## Scale and the production posture

- The key check is one per keyed call, bounded by 255 characters, never per entry (decision 3).
- The trait read is one `traits()` per mount a keyed call reaches (decision 7), never per entry; a keyless call reads none (EXECUTED in the spec's own probe, which the first review re-ran).
- The keyword is one per slice. No statement, lock or growing structure is added on SQLite, Postgres or the generic floor. At 100,100 keyed calls a day that is 25.5 million characters compared at most and about 100,100 trait reads. No read waits on a writer.

## Constitution and AGENTS.md checks

- Primitives: Mount (a trait read per mount) and the verbs over Entry; the request key is an argument, and no sixth first-class thing is added.
- Articles touched: Article 1 holds; the refusals are the existing `invalid` and `unsupported` kinds.
- Posture: a 10,000-file batch pays one check per mount; no unbounded statement, no numpy, no designed cap, no pure-Python fallback; imports at the top; no `assert` validates; every pin counts.

## Premortem

1. The builder writes the seventh and eighth tests with no authority, every keyed call answers decision 5's `invalid`, and the tests are rewritten in the build: L2.
2. The eighth test asserts zero trait reads over all its cases and fails on the `if_vid` case, which reads one: L1.
3. After 177-3, two mounts over one set of tables receive identical local slices, the second replays the first's answer, and a caller reading the class docstring expected `invalid`: L6.

## Findings, most severe first

1. **L1. The eighth test counts zero trait reads where the vid check reads one** ([Tests](../spec.md#tests), eighth test): the `if_vid` case at a `/b` that declares no `vid` reads `traits()` once in `issues_vids` (EXECUTED: one read, zero calls; READ: `preconditions.py:115-118`). Fix text: "so each of these is today's refusal with zero `traits()` reads for the replay check: no case but the `if_vid` one reads `traits()` at all, and that one reads it once, the vid check's own read at `/b`."
2. **L2. The tests do not name the caller their keyed calls run as** ([Tests](../spec.md#tests), third, fifth, sixth, seventh and eighth tests): decision 5 refuses an anonymous keyed call before any route, so a good key, an `unsupported` or a route refusal is reached only by a named caller. Fix text, added to the Tests opening: "Every keyed call in the tests but the fourth's anonymous cases names `ALICE`, `Authority.of(Principal("alice"))` as `tests/base/test_authority.py:31` declares it, through `authority=` at the router or `open_session(ALICE)`; an anonymous keyed call meets decision 5's refusal first."
3. **L3. The third test's bad values include `None`, which is keyless at the router** ([Tests](../spec.md#tests), third test). Fix text: "with each bad value of the first test but `None`, which the router takes as a keyless call".
4. **L4. One sentence of the eighth test names no case** ([Tests](../spec.md#tests), eighth test): "A caller admitted before, whom a permission map now refuses" describes a caller, where a permission map judges a path and never a caller (READ: `_gate_entry` takes no authority, `base.py:2860-2911`); the case it could mean is the read-only path at `/b` already listed. Fix text: delete the sentence.
5. **L5. The barrier double of the fifth test is not named** ([Tests](../spec.md#tests), fifth test): `SuspendingStorage` suspends only `mkdir` and takes no keyword arguments (READ: `tests/support/base_doubles.py:346-363`). Fix text: "The barrier is a subclass of `BindableStorage`, declared in the test, made with `replay=True`, whose `write` awaits one `asyncio.Event` before it records; the test sets the event once both writes have entered it."
6. **L6. Identical slices over mounts that share tables replay, not refuse** ([Decisions](../spec.md#decisions), decision 9, and [What the docs must say](../spec.md#what-the-docs-must-say)): 177-3's decision 1 says "identical local slices replay and different ones refuse", and the spec says only the second. Fix text, in decision 9 and the docstring paragraph: "Where the two slices are the same in the storage's own paths, the second gets the first's answer back, which names the same rows; where they differ, the first to claim the key runs and the other is refused `invalid`."

## Checked and found clean

Every finding of the first review is answered in the text, and each answer agrees with the code it cites (question 1). The first paragraph names the state, the commit checked, story K5 gate b, the source and the build order. Decisions 1 to 10 are numbered, each with its reason; the names `KEYED_OPS`, `MAX_REQUEST_KEY_LENGTH`, `request_key_violation`, `keeps_answers`, `runs_anonymous`, `replay_refusal` and `_REQUEST_KEY`, the three violation texts, the anonymous detail and the `unsupported` detail are each decided. The three Choices to confirm name their sides: the twelfth verb is ruled, landing before 177-3 is listed with its reverse as the rules of this pass ask, and withholding a `MountPayload` field is the additive side. The 19 forms of the fifth test are the path and batch forms of `write`, `edit`, `delete`, `restore`, `move`, `copy`, `mkedge` and `rmedge`, and `mkdir`, `grant` and `revoke` by path (READ: the faces at `base.py:964-1407`, `:1835-1872`). `BindableStorage` inherits `RecorderStorage`'s constructor, so the new `replay` keyword reaches it and a replaying double can hold the mount at `/b` (READ: `base_doubles.py:172-188`; a bare `RecorderStorage` at `/` cannot bind `/b`, EXECUTED). An empty batch returns today's empty success before any vid or replay check at each route (`base.py:2059-2060`, `:2493-2494`, `:2629-2630`, `:2701-2702`). A closed `VirtualFileSystem` answers its closed refusal in `_result` before `_gate_params` runs (EXECUTED); decision 5's "before the closed-kernel check" is the async route's check, the same order the param gate has today, and no test of the spec runs a keyed call on a closed sync face. Cost, Left as it is, Not checked and One line are present and agree with the decisions.

## Disposition

Awaits the answers.

## Verdict

Fit to build: the first review's two Mediums and nine Lows are answered and hold against the code, and what remains is five write-ins to the tests and one sentence of decision 9, none of which changes the design. On `914e32c6`.
