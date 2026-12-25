# Spec review: a principal has an optional display name, a sentence prints it, and every record keeps the id

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 3](../part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `16dc15db8057`); [the plan](../plan.md) whole; [the display-name spec](../../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) whole; the lines cited of the sessions plan, the verified-token spec, the job source and the plan of spec 3's second part; and the tree. Six questions came with it, with no answer and no expected verdict. Two throwaway probes were run on SQLite. The first sent a signed token whose claim holds a lone surrogate through `PyJWTVerifier` and tried the length checks on it, and printed a `str` subclass through an f-string. The second made the calls of test 12 and a keyed `revoke`, then listed which tables held a row and what the call log kept. The saved probe of the printing function was run again and its fourteen rows came out the same; the saved outputs of the other two were read. The box was 45 minutes and every step was reached inside it. Nothing was run on Postgres. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **No other sentence was found.** READ: every use of `.sub`, `subject_names` and `owner_subject` in `src/vfs`, and every formatted `detail`, `msg` and `reason` in the session, turn, fork, rewind, tool, policy, credential, MCP serving and connected-server code. Those uses fill columns, keys, `whoami` and a connected server's claim row (`src/vfs/mcp_servers/call.py:305`). The one `DEBUG` record about a caller gives a kind and no name (`src/vfs/authority.py:586`), and a step's `repr` gives the actor's kind (`src/vfs/steps.py:283`). The twin of an audience (`src/vfs/kernel_store/sessions.py:754`) is written from rows, with no `Principal` at hand.
2. **It agrees in substance, and does not say that it narrows the plan's words.** The plan says "No table keeps it"; decision 9 lets a stored sentence keep it. The reason given is sound: the sentence is a record of what was said. Two facts are finer than the text. A `revoke` that found nothing is a warning, so the call log keeps no message for it (EXECUTED: `error_message` is null), and the shell's `revoke` prints other words (EXECUTED). So on this tree the kept answer of a keyed call is the only stored place a name reaches by itself. A session's stored shell state is a third place that a line can put printed words in (L3). The kept answer has no test (M2).
3. **The rule is complete; its order has one gap.** The byte count comes before `lawful_name`, and a lone surrogate has no byte count, so the check raises where it should answer (M1). A `str` subclass is checked as plain text and then printed as itself (L2). Text not in NFC is refused by the comparison with `normalize_path`, as the saved probe shows. Reserved words in any case are caught, `ſystem` with a long s among them (EXECUTED); look-alikes of another script or width are not (L5). 255 bytes is never over 255 characters, so the two bounds leave no gap.
4. **Yes.** Each case asked about has one answer in the four steps. A string id takes the one name its principals carry. Two names for one id give the id for a string, and the principal's own name when the principal itself is given. A name equal to another principal's id is bracketed. With nothing in `among`, a principal prints its own name and a string prints itself. The prototype gives the same (EXECUTED).
5. **Sound.** A verifier with no such attribute, which is every one a host has today, gives `None`. One with an unrelated attribute of that name fails when the settings are built, loudly. The middleware is made after the settings are checked and reads once. A verifier that wraps the bundled one loses the setting in silence (L4).
6. **The layers are right, and test 12 is weaker than its name.** It would notice a name in any table its calls fill. Its calls leave `vfs_audience_members`, `vfs_call_claims` and `vfs_memberships` empty (EXECUTED), and "both ids are in some" does not say which tables were filled (L1).

## Decisions, one line each

- 1, the fourth field, not compared: holds, on ruling 3 and the plan's table.
- 2, the name rule: holds but for the order at a lone surrogate (M1); L5.
- 3, `ValueError` when built: holds; L2 for what is stored.
- 4, no name for the system or the anonymous principal: holds; additive to reverse, and the departure from the planned pages is named.
- 5, `printed_name`: holds; can be written from the text alone.
- 6, the one sentence of `revoke`: holds (READ, `src/vfs/storage/backends/database/rights.py:1713-1722`).
- 7, places read back keep the id: holds, on the plan's choice 6.
- 8, the id under `data`: holds.
- 9, no column, and kept words: holds; L3 for its text, M2 for its test.
- 10, the token door: holds but for M1, which breaks "the caller is served".
- 11, the setting on the verifier: holds; L4.
- 12, the claim recommended: holds; its fact about the claim is marked INFERRED and listed as not checked.

## Acceptance criteria, countable as written

- Tests 1 to 10 are countable. Test 3 would not catch M1: `UnicodeEncodeError` is a `ValueError` (EXECUTED), so a bare `pytest.raises(ValueError)` passes on the wrong error.
- Test 11 is countable, and runs at the storage on both engines.
- Test 12 is countable once its tables are named (L1). Tests 13 and 14 are countable, and are rightly called guards.
- Tests 15 to 18 are countable.
- None reads a clock. Decision 9's promise about kept answers has no test (M2).

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end.
- Dependencies: all on `dev`. Spec 3's second part is named with a rule for either order, and its plan says the same.

## Scale and the production posture

No statement, lock, column or stored byte is added on any verb. The one structure that grows is `among`, at most 65 principals for an authority, and it is walked only when a sentence is written. A 10,000-file batch builds no principal for a path. Per verb call the cost is one comparison. Both engines send the statements of today.

## Constitution and AGENTS.md checks

No primitive is added: a name is a label on a caller, not a sixth thing beside Namespace, Entry, Candidate, Mount and Revision. No numpy, no designed scale cap, no assertion that validates, no function-local import. `vfs.paths` is already imported by `authority.py`, so the length constant makes no cycle.

## Premortem

1. A person whose identity provider sends a broken character in the name claim gets a server error on every request, though the claim "refuses nothing". M1.
2. Someone changes how a kept answer is stored or found, and a renamed caller's repeat of a keyed call is refused or answers with other words; no test notices. M2.
3. A host wraps `PyJWTVerifier` to add a check, sets `name_claim` on the inner one, and sees ids only, with nothing logged. L4.

## Findings, most severe first

**M1. A lone surrogate makes the length check raise, so a bad claim is a server error and not a dropped name** ([decision 2](../part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md#decisions), third row; decision 10). The table counts bytes in UTF-8 before `lawful_name` runs. The tree's own counter, `byte_length` (`src/vfs/paths.py:618-620`), and a plain `encode()` both raise `UnicodeEncodeError` on a lone surrogate, and a signed token carries one through `PyJWTVerifier` unchanged (EXECUTED). `_name_refusal` would then raise in the door, and nothing around `authority_from_token` in `_authenticate_bearer` catches it (READ, `src/vfs/mcp/serve.py:720`). The same token is served today. The spec's probe avoids this with `surrogatepass`, which the spec does not say. Closes with this text, after "The number in the third row is written from the constant, which is imported from `vfs.paths`.":

> The bytes are counted with `text.encode("utf-8", "surrogatepass")` and never with `byte_length`, which raises on a lone surrogate. So a lone surrogate reaches the fifth row and is refused there, and `_name_refusal` never raises.

and with these cases: test 2 gains `"a\ud800b"` with the whole message of the fifth row, and test 9 gains the claim `"a\ud800b"`.

**M2. No test pins what decision 9 says of a kept answer** ([decision 9](../part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md#decisions); Tests). "A call sent again returns the kept words even when the name has changed since" is a promise to a caller. It is also the one case on this tree where a name is stored without the caller writing it down. Test 1 compares `request_id_of`, and test 12 leaves keyed calls out on purpose. Closes with this test, in `GrantsContract` after test 11:

> `test_a_keyed_revoke_sent_again_under_a_new_name_returns_the_kept_words`: a caller named `ada.lovelace` revokes a grant that is not there with a `request_key`. The same id, named `ada.king`, sends the same call with the same key. The second answer equals the first: its message holds `ada.lovelace` and its `data` the id. The same call with another key says `ada.king`.

**L1. Test 12 does not say which tables its calls fill** (Tests, 12). A table left empty is searched and passes. EXECUTED: the calls listed fill the entry, version, grant, rights-history, trash-history, session and call tables with their subject tables, and leave three tables that name a principal empty. Fix text, to replace the last sentence of test 12:

> Two named people and a named service also share one session, so that an audience is stored. Every text column of every table is then searched: neither name is in any. The test lists the tables that must hold a row, and each does: `vfs_entries`, `vfs_versions`, `vfs_version_subjects`, `vfs_grants`, `vfs_rights_history`, `vfs_rights_history_subjects`, `vfs_trash_history`, `vfs_trash_history_subjects`, `vfs_sessions`, `vfs_audience_members`, `vfs_calls` and `vfs_call_subjects`. `vfs_memberships` is written by the system alone and `vfs_call_claims` by a connected server's call, and the test names both as left out.

**L2. A name that is a `str` subclass is checked as plain text and printed as itself** (decisions 2, 3 and 5). EXECUTED: a subclass whose plain text is `ada` and whose `__format__` returns `system` prints `no grant held by system` in an f-string. Only a host's own code can pass one. Fix text, at the end of decision 3:

> An accepted name is stored as its plain text, with `object.__setattr__(self, "name", str.__str__(self.name))`, so no later reader sees a subclass. Test 4 asserts that `type(principal.name) is str`.

**L3. Decision 9 narrows the plan without saying so, and counts two stores where there are three** (decision 9). The plan's row reads "No table keeps it". A session's shell state is stored as text (`src/vfs/models/kernel_rows.py:306`) and holds variables, so `said=$(...)` can keep a printed sentence (READ). Fix text, to replace "Two things already store sentences:" and what follows it up to "A name printed in such a sentence stays in it.":

> This refines the plan's "no table keeps it": no table keeps a name as a fact about a principal, and a stored sentence may hold one. Three things already store sentences: the call log keeps the message of a failed call and what a line printed (`call_log.py:691-693`), a call with a `request_key` keeps its whole answer for `replay_hours`, and a session keeps its shell's variables, which a line may set from what a command printed. The `revoke` of decision 6 is a warning, so of these only the kept answer holds its words by itself. A name printed in such a sentence stays in it.

**L4. A verifier that wraps the bundled one loses the setting in silence** (decision 11; What the docs must say). The attribute is read from the object given to the transport, and a wrapper has none. Fix text, added to the sentence for `TokenVerifier`'s docstring and to the paragraph of `expose-over-mcp.md`:

> A verifier that wraps another must give the attribute itself; vfs reads it from the verifier it was handed and from nothing inside it.

**L5. The reserved words are compared without case, and look-alikes are admitted unsaid** (decision 2, the reason on reserved words). EXECUTED: `ｓｙｓｔｅｍ` in full-width letters passes `lawful_name` and the path gate, and its `casefold()` is not `system`. No comparison closes this for every script, so the text should not read as if a name can never look like the system's. Fix text, after "a name is only ever read.":

> Letters of another width or script that look like a reserved word are admitted, as they are in an id. A name proves nothing, and the id under `data` is what says who it was.

## Checked and found clean

- The fields and checks of `Principal`, the reserved names, the four keys computed from named fields, the lru-cached `_caller_fields`, and the `isinstance` check of the protocol are as cited (READ). No other cache is keyed by an authority or a principal.
- `Authority`'s own invariants compare principals by equality, `subjects == {actor}` among them, and leaving the name out changes none of them (READ, `src/vfs/authority.py:299-325`, `:521-528`).
- Lines 1588, 1719, 1835, 1838 and 2517 of `rights.py` hold the sentences cited, and `revoke_rows` has the authority in hand (READ).
- `add_member` and `remove_member` are refused to every caller but the system before any sentence with an id is written (READ, `rights.py:2509-2518`).
- A legacy MCP session is bound by kind and `sub`, so a renamed caller keeps it (READ, `src/vfs/mcp/serve.py:593-601`).
- The rulings of 2026-12-12 are kept as written, and the earlier decisions reversed are named. No contradiction with the plan or with spec 3's plan was found but the wording of L3.
- The five choices to confirm each name their options and take the additive side.
- A note: a caller named `bob` who revokes the caller's own missing grant reads "no grant held by bob", which may also be another person's id. `among` cannot see that person. Decision 8 and choice 3 already say that the id under `data` settles it.
- A note: `printed_name` prefers a principal's own name where `among` holds the same id under a second name, and gives the id for the bare string. The two can differ within one reply. The text states both, so nothing is left to guess.

## Disposition

2026-12-25, after round 1. The answers rest on one new probe, [what a prototype answers and stores](../probes/part-3/part_3_what_a_prototype_answers_and_stores.py) ([output](../probes/part-3/part_3_what_a_prototype_answers_and_stores_output.md)), which runs a patched copy of the package.

- **M1**: taken in decision 2 and tests 2 and 9: the bytes are counted with `surrogatepass`, so a lone surrogate is refused at the fifth row and the rule never raises. The probe confirms the fault and the fix.
- **M2**: taken as test 19, in `GrantsContract`, with one departure. The second answer does not equal the first: a resend adds one `vfs.replayed` record (EXECUTED on SQLite and on Postgres 16), so the test compares the errors before that record. Decision 9 says the same. The test is numbered last and stands after test 11, so that no test is renumbered.
- **L1**: taken in test 12, with the calls run. Two departures: `vfs_principal_revisions` also names a principal and joins the tables that must hold a row, and `vfs_principal_closure` joins those left out.
- **L2**: taken in decision 3 and test 4.
- **L3**: taken in decision 9, with one departure: a session keeps the exported variables only, and the text says so.
- **L4**: taken in decision 11 and in What the docs must say, for the docstring and the page.
- **L5**: taken in decision 2.

## Round 2

Dated 2026-12-25, the last round. A fresh reader read the amended draft (SHA-256 beginning `de95cfd3bf15`) whole from the working tree, still uncommitted over `0b0dbfda`, against round 1 and its Disposition. The probe of the prototype was run again, on SQLite and Postgres 16, and its output is the saved one but for the title line. A throwaway probe ran the prototype's name rule over every code point, alone, at the end of a name and inside one. The labels are those of the first paragraph. The box was 45 minutes and every step was reached inside it.

- **M1: closed.** The count uses `surrogatepass`. Over all 1,114,112 code points in the three positions the rule never raised, and no accepted name held white space, was unlawful as an id or differed from its normalized form (EXECUTED). Tests 2 and 9 hold the case, and test 2 compares the whole message, so the wrong error cannot pass.
- **M2: closed.** Test 19 pins the kept words, and what it expects was seen on both engines (EXECUTED).
- **L1: closed.** Every table with a column that names a principal is in one of the test's two lists: 13 that must hold a row and three left out (READ, `src/vfs/models/rows.py:558-1145` and `src/vfs/models/kernel_rows.py:148-273`). The 13 were filled (EXECUTED).
- **L2, L4, L5: closed.** The fix texts are in decisions 3, 11 and 2, and in the tests and pages they name.
- **L3: closed.** The text names three stores and says that it refines the plan.

**The departures, judged.**

- **The second answer is the first and one `vfs.replayed` record: right.** Round 1's text asked for an equality that no resend has.
- **`vfs_principal_revisions` joins the filled tables and `vfs_principal_closure` those left out: right.** Round 1 missed both.
- **A session keeps exported variables only: right** (READ, `src/vfs/shell/host.py:500`).

**The questions, asked again of the amended text.**

1. No other sentence was found. The formatted messages and the log records of `src/vfs` that could name a principal were searched again (READ). `rights.py:1719` is the only one whose writer may hold a named one.
2. Yes, now that decision 9 says what it refines. The call log held no name after the calls of test 12 (EXECUTED).
3. Complete and in the right order. 255 bytes passes and 256 does not, in one-byte and in three-byte characters. A subclass is judged and stored as plain text, and text not in NFC is refused (EXECUTED).
4. Yes. The four steps give one answer to each case, an empty `among` included.
5. Sound. `HttpTransport` checks the value when it is built, and the middleware, made from those settings, reads it once. A verifier without the attribute gives `None`, and one that wraps another is told what to do.
6. Yes. Test 12 searches every text column of the kernel tables and the history tables, and fails where a listed table is empty, so it would notice a name in any of them.

**New findings: none.** A note: test 19 does not say that the grant revoked names the caller's own id. The message it expects can only be printed for that id, by decision 6, so nothing is left to guess.

Not reached: Postgres versions other than 16, and the docs site.

## Verdict

Not yet: M1 and M2. On the uncommitted draft over `0b0dbfda`. The design holds; both close with the text given.

2026-12-25, round 2, on the amended draft over `0b0dbfda`: Fit to build. M1, M2 and L1 to L5 are closed, and no new finding was made.
