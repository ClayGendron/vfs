# Spec review: a line's `skills` lists every skill its caller may read, found by the `SKILL.md` its directory holds

Reviewed: [part 14](../part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md), as last changed at commit `9ca0d7c2` and read in the lane at `018683f8`, SHA-256 beginning `a624561d9931`, on 2026-12-17. The review was made by a reader that did not write the part or its answers. It is the first review of the text that answers [the review of 2026-12-15](part-14-plan-review-2.md); that review's findings were read to check each answer, and [the review of the withdrawn view](part-14-plan-review.md) was not used as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its rows and choices that name part 14; [part 2](../part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md) at its decisions; [part 19](../part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) at the lines that name `PROGRAMS`. The tree read is the lane's, where parts 2 to 12 and 17 are built.

Probes run on Python 3.13 and SQLite in memory, from the lane through its wrapper; scratch files are outside the tree. Probe 0: the part's own probe was run again (23 seconds); its output equals the recorded output but for one line, "a page of 5 was 9 statements", where the part's first paragraph says 10. Probe T: a skill written through a session into its folder `/tmp/ann/t1` is answered by `glob SKILL.md` through that session and to the system, and to no named caller outside it; `glob` rows asked for `can_read` carry none. Probe R: `read` of three manifests with `range=(0, 8192)` answers a text row cut at 8,192 bytes whose `size_bytes` is the body's 20,037; a manifest written as `data=` bytes, random or text that is not UTF-8, answers no row and the error `vfs.unavailable`, "the binary awaits a rendering; run rebuild", with a warning carrying `render_status: pending`; `glob -n 0` is status 2, "invalid count"; `stat(paths=...)` of a directory, a file and a missing path answers two rows and one `vfs.not_found`. Probe D: after a delete, `glob SKILL.md` with no scope and with `paths=("/",)` answers nothing, and with `paths=("/trash",)` answers `/trash/s/gone/SKILL.md`, whose `read` answers its text; `/.vfs/trash` is `vfs.invalid`. Probe Y: frontmatters of at most 65,536 bytes loaded by `yaml.CSafeLoader` (libyaml is built here) and by `yaml.SafeLoader`. Nothing was run on Postgres.

The box was 45 minutes; every step was reached. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The first review's findings, each as it now stands

1. H1, the parse on the event loop: answered. Decision 3 names the C loader and catches every `Exception`; decision 8 parses a page in one hop. READ `src/vfs/shell/invocation.py:497` hops by `call_offloaded(offload_pool(), ...)` as the part says. Which pool takes the hop is a new finding, M2.
2. H2, a body read whole: answered. Decision 9 reads to `SKILL_FRONTMATTER_BYTES`, and decision 3 makes the bound part of well-formed. EXECUTED probe R: a ranged row carries the body's `size_bytes`, which decision 9 and decision 20 rest on.
3. M1, the ninth bind: answered; the test's arithmetic drops a term, L6.
4. M2, the format number and the index's name: answered. READ `src/vfs/models/rows.py:150`, the number is 41 in the lane, so "one more than `dev` holds" is 42 still.
5. M3, two roots: answered by one root a call.
6. M4, the Scope: answered; two files are still missing, L5.
7. M5, a line as the system: answered.
8. M6, the five cases: answered in decision 3 and the tests.
9. M7, the root of a mount: answered.
10. L1 to L6: each fix text is in the part.

## Decisions, one line each

1. Decision 1: holds on the ruling; nothing is built to withdraw.
2. Decision 2: holds; a manifest stored as bytes is a case it does not reach: H1.
3. Decision 3: holds; EXECUTED probe Y, the C loader raised nothing past `Exception` on the cases run.
4. Decision 4: holds.
5. Decision 5: holds; READ `tests/lint/test_code_shape.py:64-101`, `vfs.results` stands alone on its rung, above `vfs.models` and `vfs.paths`, the two vfs imports of `src/vfs/skills.py:30-31`, and beneath `vfs.shell`.
6. Decision 6: holds; READ part 19 decision 4 and its test read the names from `PROGRAMS`, so `skills` joins `/bin` with no change there.
7. Decision 7: holds; what `-n 0` answers is unsaid: L4.
8. Decision 8: holds in its calls; the pool it hops to is shared with every caller's verbs: M2.
9. Decision 9: holds (probe R).
10. Decision 10: holds for `permission_denied` and `not_found`; a manifest stored as bytes answers `vfs.unavailable` and becomes trouble for every listing: H1.
11. Decision 11: holds; H1 is the case it would cover and does not.
12. Decision 12: holds for `/tmp` (probe T) and for a `glob` with no scope (probe D); a root at `/trash` lists a deleted skill: M1.
13. Decision 13: holds by reading.
14. Decision 14: holds; READ `pathterms.py:89` and `:272-287` are where the part says.
15. Decision 15: holds; the cited lines moved, L2.
16. Decision 16: holds; the lane's note that the storage's half is its own first commit agrees with it.
17. Decision 17: holds.
18. Decision 18: holds.
19. Decision 19: its third fault, `file: is not text`, is answered by no error kind the verbs give, and decision 20 makes the same case trouble: H1.
20. Decision 20: holds (probe R, `stat` answers a directory and a file in one call); the Cost says `stat` is paged and the decision says it is not: L3.
21. Decision 21: holds, given H1's answer on both sides.
22. Decision 22: holds.

## Acceptance criteria, countable as written

1. `test_manifest_head_reads_what_render_manifest_writes`: countable.
2. `test_manifest_head_answers_none_for_each_malformed_text`: countable.
3. `test_manifest_head_reads_crlf_a_quoted_name_and_the_last_of_a_repeated_key`: countable.
4. `tests/lint/test_code_shape.py`: countable, the lint is the test.
5. `test_a_whole_literal_leaf_is_compared_by_equality`: countable.
6. `test_a_literal_name_with_like_characters_answers_as_before`: countable.
7. `test_a_page_of_a_name_glob_is_one_seek_of_the_name_index`: countable.
8. `test_a_page_of_a_name_glob_reads_rows_by_the_page`: countable on Postgres.
9. `test_every_pattern_arm_statement_fits_the_budget`: countable; the products it names leave out `ride.binds`: L6.
10. `tests/models/test_rows.py`: countable; READ the test is `test_the_schema_format_is_41` at `:261-263`.
11. "The suite of `glob` passes with no other test changed": countable.
12. `test_skills_prints_one_line_a_skill_the_caller_may_read`: countable.
13. `test_skills_skips_a_candidate_that_is_no_skill`: countable; it holds no manifest stored as bytes (H1).
14. `test_a_skill_the_caller_may_not_see_changes_nothing`: countable.
15. `test_skills_lists_no_deleted_skill_and_nothing_beneath_the_meta_root`: countable for no root; its name is of the old layout and it holds no root at `/trash` (M1, L5).
16. `test_skills_lists_no_skill_in_a_sessions_folder`: countable (probe T shows the premise).
17. `test_skills_is_two_calls_a_page`: countable.
18. `test_a_frontmatter_longer_than_the_head_is_read_to_its_bound`: countable.
19. `test_a_read_that_was_cut_is_read_again`: countable.
20. `test_skills_looks_beneath_the_roots_it_is_given`: countable.
21. `test_skills_follows_a_cut_page_by_its_key_and_says_when_it_cannot`: countable.
22. `test_skills_prints_trouble_and_the_rest`: countable; `vfs.unavailable` is also the kind a manifest stored as bytes answers, so the test must tell the two apart (H1).
23. `test_skills_answers_a_caller_with_no_name_as_glob_does`: countable.
24. `test_manifest_faults_names_each_broken_rule`: countable.
25. `test_manifest_head_answers_a_head_exactly_where_no_fault_is_found`: countable.
26. `test_no_fault_holds_text_of_the_manifest`: countable.
27. `test_skills_check_prints_ok_or_one_line_a_fault`: its "body that is no text" case has no decided outcome until H1 is answered.
28. `test_the_listing_and_the_check_agree`: countable.
29. `test_a_check_is_two_calls_for_many_paths`: countable.
30. `test_a_check_of_a_path_the_caller_may_not_see_answers_as_an_absent_one`: countable.
31. `test_skills_check_misuse_and_trouble`: countable.
32. `test_the_page_holds_the_words_of_every_fault`: countable.
33. `test_skills_misuse_manual_and_type`: countable; `-n 0` is not among its cases (L4).
34. `test_skills_with_none_to_print_exits_one`: countable.

## The tests and the scope

- Scope: two pull requests, each one landing, the first the storage's half alone. The first is green as scoped. The second lacks `tests/test_skills.py` and `documentation/reference/glossary.md` (L5).
- Depends on: nothing unbuilt. Part 2 is built in the lane (READ `src/vfs/skills.py:1-20`, `to_entries(at=...)`; `ls /` answers `bin`, `dev`, `mcp`, `trash`, probe D). Part 19 is in another lane and reads `PROGRAMS` whole, so whichever lands second needs no change of the other.
- Every decision has a test, but for H1's case and M1's root.

## Scale and the production posture

- Per verb call: a listing is two calls a page of 100, and after decisions 14 and 15 a page of one arm is one seek of the name index. 2,000 to 5,000 listings a day at 300 skills is 12,000 to 30,000 verb calls, under a fifth of a day's 150,000, each reading in proportion to its candidates. Holds.
- Per file write: one index entry for each row made, deleted or renamed, about 1,050,000 a day, each at its own place in the index; no hot row. The 10,000-file batch gains no statement and no bind. Holds.
- Per index visit and per corpus: nothing. Per lock: no lock is taken; `glob` and `read` are reads and wait on no writer; the index is built at provisioning. Holds.
- Both engines and their caps: the arm's ninth bind is charged in `ARM_FIXED_BINDS`, so the chunk stays inside SQLite's 32,766 and asyncpg's 32,767. The plan on Postgres is held by a named test and was run by nobody.
- Shared work outside the database: a page's parse is a cost the manifests' writers choose, up to 82 ms a frontmatter in the C loader and 611 ms in the Python loader (probe Y), and it is handed to the pool every caller's offloaded stages share: M2.
- No designed cap: `SKILL_PAGE`, `SKILL_HEAD_BYTES` and `SKILL_FRONTMATTER_BYTES` are a page and a budget on one untrusted text.

## Constitution and AGENTS.md checks

- Primitives: the part composes Namespace and Entry through two public verbs and adds an index. No sixth primitive. The constitution was not opened, so no article is claimed as checked.
- AGENTS.md: no new dependency (READ `pyproject.toml:40`, `pyyaml` is one already, and `skills.py` imports it); no numpy; imports at the top are kept by the layer move; counts, never clocks, in every test; `assert` is not asked to validate anything.
- Form: impersonal; each paragraph one line; no open question outside "Choices to confirm", and each of its ten entries takes a side or names a ruling.

## Premortem

The part was built as written and failed. The three most likely ways, each INFERRED from what was run.

1. A caller who may write where others read uploads an archive and names it `SKILL.md`. Every `skills` of every caller shown it prints `skills: /x/SKILL.md: Input/output error` and exits 2, and an agent that reads the status takes the listing for broken. This is H1.
2. An agent pipes `glob -t f SKILL.md /trash` into a listing, or runs `skills /trash`, and is offered a deleted skill as if it were installed. This is M1.
3. A hundred manifests with frontmatters of 64 KiB, each one flow list, sit where everyone reads. Each listing holds a worker of the shared pool for about eight seconds, and the rights judging and `grep` verification of every other caller queue behind it at peak. This is M2.

## Findings, most severe first

1. **H1. A file named `SKILL.md` whose body is stored as bytes makes every listing print trouble and exit 2, and the check's "is not text" has no error to come from** (decisions 10, 11, 19 and 20; Not checked, "What `read` answers for a manifest whose body is no text was not run"). EXECUTED probe R: `read` of such a manifest, random bytes or text that is not UTF-8, answers no row and `vfs.unavailable`, "the binary awaits a rendering; run rebuild", retryable, `render_status: pending`. Decision 10 makes any error but `permission_denied` and `not_found` trouble, so one stray file breaks the status of every caller shown it, against decision 11's "a file named `SKILL.md` is lawful for any use" and choice 5's ruling that a listing skips a candidate that is no skill. Decision 19 answers the same file `file: is not text` while decision 20 makes it trouble; a build must pick one. The kind is the one `test_skills_prints_trouble_and_the_rest` uses for a failed backend, so the program cannot tell them apart by kind. Fix text, in decision 10 or as decision 10a: "A candidate whose `source` is not `text` is no manifest. The listing asks `glob` for `source` and drops such a row before the `read`, with no word and no change of status, as decision 11 skips any candidate that is no skill; a rendered body is not read as a manifest. `skills --check` asks `stat` for `source` and answers such a manifest `file: is not text` with no `read`." With a case in `test_skills_skips_a_candidate_that_is_no_skill` of a manifest written as `data=` bytes, and the check's case made from the same write. Answerable by the text: the side follows from decision 11 and the ruling of choice 5. That `glob` and `stat` answer `source` when it is named in `columns` was read from the statement's select list (probe 0) and not run.
2. **M1. A root at `/trash` lists a deleted skill** (decision 12; the outcome; `test_skills_lists_no_deleted_skill_and_nothing_beneath_the_meta_root`). Decision 12 is titled "A deleted skill ... not listed" and rests on a `glob` "that names no scope". EXECUTED probe D: `glob("SKILL.md", paths=("/trash",))` answers `/trash/s/gone/SKILL.md`, and its `read` answers the deleted text, so `skills /trash` prints `/trash/s/gone` and its description. The same holds of a root beneath `/bin` or `/mcp`, where no file is named `SKILL.md` today. Consequence if built: the program lists, at a path in the trash, a skill nobody can use where it stood, or a build adds a rule the part does not hold. Closes with this text in decision 12: "A root at or beneath `/trash`, `/bin`, `/mcp` or `/dev` is not looked in and is no trouble, as a root beneath `/tmp` is, and a row of `glob` at or beneath any of them is dropped before the `read`; `skills --check` of such a path makes no call and prints `file: is not where a skill is kept`." The test gains `skills /trash` with a deleted skill, status 1 and no line. Answerable by the text; the other side, listing the trash when it is named, would need a line in "Choices to confirm".
3. **M2. A page's parse goes to the pool every caller's offloaded verbs share, at a cost the manifests' writers choose** (decision 8; Cost, "A page of `read`"; Not checked, "no frontmatter of 65,536 bytes written to be slow"). EXECUTED probe Y, frontmatters within 65,536 bytes: a flow list of 32,000 items loads in 82 ms in the C loader and 611 ms in the Python loader; 57,858 bytes of short keys, a line each, 27 and 213 ms; 900 nested brackets 3 ms and, in the Python loader, 354 ms before `RecursionError`. A page of 100 such is about 8 seconds, or a minute where only the Python loader is built. READ `src/vfs/offload.py:162-171`: `offload_pool` is the one pool "the router and every storage host share", sized near the cores; `:193-201`: `shell_pool` is where a line's work runs "so a line can delay only other lines". INFERRED: PyYAML's constructor runs in Python and holds the interpreter lock in turns, so the hop shares the loop's time as well as a worker. Consequence if built: a hostile or careless corpus of manifests makes one agent's listing delay every caller's rights judging and `grep` verification, the reads AGENTS.md says an agent waits on. Closes with: decision 8 hops by `call_offloaded(shell_pool(), ...)`, with the reason that the cost is a line's and is to delay only other lines; and the Cost states the measured page, "up to 100 frontmatters of at most 65,536 bytes, about 8 seconds of the C loader for a page written to be slow, held to the line's deadline only between pages". Answerable by the text.
4. **L1. "Builds on" cites part 2's decisions by numbers that now name other things.** READ part 2: decision 11 is the unscoped pattern verbs, decision 14 is `/.agents`, decision 16 is `to_entries(at=...)`. Fix text: "Part 2, decision 16, `Skill.to_entries(*, at=...)`, built; `SKILL_MANIFEST` is in `skills.py` (`src/vfs/skills.py:33`). Decision 11, which keeps an unscoped `glob` out of the views, built."
5. **L2. Claims about the tree are of an older tree.** READ: `skills.py`'s docstring already says a skill is found "wherever the caller stores it" (`src/vfs/skills.py:15-20`), so "Earlier decisions this reverses" quotes words that are gone; the `LIKE` is at `reads.py:969`; the live indexes are at `rows.py:525-526` with their names at `:153-154`; the format test is `tests/models/test_rows.py:261-263`; the probe prints 9 statements, not 10 (probe 0); and at 20,000 files with the name by `=` and no new index SQLite now seeks `ix_vfs_entries_live_children` by `ANY(parent_id) AND name=?` and still sorts (probe 0). Fix text: restate each as given here, and drop the docstring line from "Earlier decisions this reverses".
6. **L3. Decision 20 and the Cost disagree on `stat`.** Decision 20 calls `stat` once "for the paths given"; the Cost says "one `stat` and one `read` for each hundred paths". Fix text for the Cost: "A check is one `stat` for the paths given, which the storage chunks, and one `read` for each hundred manifests."
7. **L4. `-n 0` is unsaid.** EXECUTED probe R: `glob -n 0` is status 2, "invalid count". Fix text in decision 7: "`-n` takes a count as `glob -n` does: a whole number from 1; `0` is a misuse." With the case in `test_skills_misuse_manual_and_type`.
8. **L5. Two files are missing from the Scope, and a test's name is of the old layout.** Fix text: the second pull request's Scope gains `tests/test_skills.py` and `documentation/reference/glossary.md`, beside `glossary.json`, since the page holds each term's entry by hand; the test is named `test_skills_lists_no_deleted_skill_and_nothing_beneath_a_view`.
9. **L6. The budget test's products leave out the extension pair.** READ `tests/storage/database/test_reads.py:534-538`: the widest statement is `chunk * (ARM_FIXED_BINDS + ride.binds)`. Fix text: "whose widest statement is `chunk * (9 + ride.binds)`, and its first case asserts `chunk * (8 + ride.binds)`, each `chunk` sized on `ARM_FIXED_BINDS + ride.binds`."

## Checked and found clean

- The first review's fifteen findings: each answer is in the text where the answers say (above).
- A session's folder: a skill written there is answered by an unscoped `glob` through that session and to the system, and to no other named caller (probe T), which is decision 12's premise.
- `glob` rows still carry no `can_read`, so `read` stays the proof decision 10 names (probe T).
- A ranged `read` answers the body's `size_bytes`, and a range ending inside a character answers the whole character (probe 0, probe R).
- `stat(paths=...)` tells a directory from a file in one call (probe R), which "Not checked" left open.
- The C loader raised nothing past `Exception` on the cases run, and 30,000 open brackets are a `ScannerError` in 1 ms (probe Y).
- The layer move is lawful by the ladder, and no module of `src/` imports `vfs.skills`.
- Part 19's `/bin` reads `PROGRAMS` and pins no count, so the two lanes do not collide.
- Every rung of AGENTS.md's multipliers: the listing is per verb call and by candidates; the index is per write and bounded; nothing is per index visit, per corpus or per lock.
- A note with no rank: `glob("SKILL.md", paths=("/trash/s",))` answered the row beneath it and `vfs.not_found` for `/trash/s` together (probe D), which decision 10 would print as trouble; M1's answer keeps `skills` out of it, and the behaviour is `glob`'s own.

## Disposition

Answered on 2026-12-17 in the text of the part, in the section "Answers to the review of 2026-12-17"; each finding was checked against the lane at `018683f8` before it was answered, and none is left open or found wrong. The answers have not been reviewed again.

- H1: answered. Run for the answer: `glob` and `stat` answer `source` where `columns` names it, and an ASCII manifest written as `data=` is `bytes`. New decision 10a drops a candidate whose `source` is not `text` before the `read`; decision 8's `glob` names `source`; decision 19's third fault is `file: is not text; write it as text`; decision 20 reads no such manifest; choice 11; the tests of decisions 11 and 19 gain the case.
- M1: answered. Decision 12 holds a root at or beneath any view `view_name` names, `/proc` included, out of the listing and the check; decision 19 gains a fifth fault, `file: is not where a skill is kept`; the test is renamed and gains `skills /trash`.
- M2: answered. Decisions 8 and 20 hop to `shell_pool`; read for the answer, a host program runs between two steps of its line's machine and holds no worker of that pool, so the hop cannot wait on its own line. The Cost states the measured page; the test counts the hop.
- L1: answered in "Builds on".
- L2: answered in "What the code does today", the first paragraph, "Earlier decisions this reverses" and the Scope.
- L3: answered in the Cost. Decision 20 is now at most three calls: run for the answer, one `stat` of a directory's `SKILL.md` beside a file path answers `vfs.wrong_kind` naming the file, so a directory's manifest is asked in a second `stat`.
- L4: answered in decision 7 and the misuse test.
- L5: answered in the Scope and the test's name.
- L6: answered in the budget test's text.

## Verdict

Not yet: H1, then M1 and M2. On `9ca0d7c2`, read at `018683f8`, SHA-256 beginning `a624561d9931`.
