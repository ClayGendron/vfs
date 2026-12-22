# Spec review: Every wasiverse word is listed in `/bin` with its manual, and `ls`, `cat`, `--help`, `which` and `search` all find it

Reviewed: [the spec](../part-7-every-wasiverse-word-is-listed-in-bin-with-its-manual.md) at `0a1801bf`, SHA-256 beginning `c128450dbacd`, 5,620 words, read in full before any finding by a reader that did not write it. Read with it: [the plan](../plan.md); [part 2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), [part 3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md), [part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md), [part 5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) and [part 6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md), each with the last dated lines of its review; spec 5's [part 19](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-a-posture-decides-them-for-a-caller-with-no-name.md) in full and [part 15](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md) decisions 1 to 21; `AGENTS.md`; wasiverse at `b79f2eb`: specification 224 in full; the vfs tree at every `path:line` the spec cites (`src/vfs/catalogue.py`, `src/vfs/shell/host_components.py`, `src/vfs/base.py:4283-4302`, `src/vfs/storage/slicing.py:152`, `crates/vfs-shell/src/programs/man.rs`, `tests/base/test_tools.py:330-402`). Not read: any summary of the spec, any account of how it was written, any expected verdict.

Probes run: the spec's two probes, each re-run. The faces probe's output matched the saved one exactly (EXECUTED, `diff` empty). The wasiverse probe's output matched exactly. Two probes of the review's own, under `probes/part-7/`: [`review_whether_a_hidden_tool_changes_the_paths_of_the_rights_questions`](../probes/part-7/review_whether_a_hidden_tool_changes_the_paths_of_the_rights_questions.py) (a file system holding a tool hidden from the caller answers `ls`, `ls` with a limit, a scoped `glob` and a scoped `grep` with the same rows as one without it, and asks one rights question in each, but that question names the hidden tool's seam: five seams against four) and [`review_what_a_change_beneath_bin_answers_today`](../probes/part-7/review_what_a_change_beneath_bin_answers_today.py) (a `write`, `delete` and `mkdir` at `/bin/hello`, a tool, and at `/bin/jq`, nothing, each answer `vfs.invalid`). Not reached: 224 built (it is not; no manual exists); spec 5's parts 19 and 15 built (neither is); the JavaScript program.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Does the part build on part 6's names and re-decide none; and where it amends part 6 on `--help`, did part 6 and the plan leave that to it?** Yes. READ. It uses `served_words`, `Catalogue.programs`, `Catalogue.words`, `NO_PROGRAMS`, `answer_bin_exec`'s selection, `runtime.run_word`, `answer_bin_takes_stdin` and the `stat` row under part 6's names and signatures. Part 6 decision 8 says "Part 7 decides whether `--help` as the first word prints the manual, and amends this answer for that word if it does"; decision 13 says "`--help` is the program's until part 7 decides"; the plan's seam "Part 6 and part 7" says "part 7 decides whether `--help` as the first word prints wasiverse's manual instead", and its choice 7 takes the manual's side for part 7. Decisions 10 and 11 amend exactly decisions 13 and 8 and name them. The one field it adds, `Catalogue.manuals`, is additive: part 6 decision 3 leaves `size_bytes` to "the manual's, which part 7 serves". It duplicates the key set of `Catalogue.words` (L8).
2. **Against a policy that denies a caller a word, does any face tell a denied caller something it should not learn, or let a typed word behave differently from a direct call?** No leak and no divergence was found. INFERRED from decisions 10, 11 and 14, with EXECUTED evidence for each face on a host's tool (the faces probe, parts C, D and G). A policy is shown each face's own step; a caller denied the `exec` step at `/bin/jq` is refused `jq …` and `jq --help` alike, 126 `vfs.permission_denied.policy`, typed or called, since both reach `answer_bin_exec` with the same step; that caller still lists and reads a manual every caller is shown and that a public release pins, which tells it nothing a release does not (Choice 2 states the `grep` side). `--help` reads no input typed or called (decision 11), so `echo x | jq --help` and `exec(…, ["--help"], stdin=b"x")` answer alike. A change at a word's path answers `vfs.invalid` whether or not the word is installed (EXECUTED, the review's second probe), so a write tells no caller what is installed. The leak test that should pin the hidden-tool half is wrong as written (M1).
3. **Does every read face ask no storage question and load no program, counted by a test?** Not as written (M2). READ. `test_every_caller_sees_every_word_with_no_rights_question` counts the seams handed to `ask_rungs`, which are rights questions only; it counts no storage statement. Only `test_help_prints_the_manual_and_runs_nothing` counts `run_word`, and only for `--help`. No test counts the program store, `wasiverse.catalog`, a load or a run across `stat`, `read`, `ls`, `tree`, `glob`, `grep`, `versions` or `traverse`.
4. **What does it rely on from wasiverse 224 and spec 5's parts 19 and 15, each quoted by decision number?** READ, each quote checked at its source. 224: decision 4 ("`manual(name)` returns one name's manual as a `str` … An unknown name raises `ValueError`"), 5 ("there are 27 texts for 31 names"), 6, 7 ("A manual is readable whether or not its program is installed"), 8, 9 (seven sections, "at most 8,192 bytes"): each says what is quoted. Part 19: decisions 6, 8, 11, 19, 20 and 22, each quoted correctly. Part 15: decisions 1, 6, 7, 12 and 18, each quoted correctly. Two things relied on are not quoted and matter: 224 decision 12, "A manual names no host and no embedder", and decision 10, examples run with a fixture "granted read-only at `/examples`", which make the outcome's "a manual that says what it does inside vfs" untrue (L2). Decision 13 also sets where part 15 holds a word's term counts, which its own Scope "Out" gives to part 15 (L7).
5. **Is any face the plan gives part 7 left undecided, including `man` and `help` if the plan or spec 5 gives them an owner?** Every face the plan's row names is decided: `ls`, `tree`, a scoped `glob` and `grep`, `read`, `--help`, `which`, `type -a`, `type -P`, and `search` through part 15 (READ, the plan's table, row 7). `man` and `help` have no owner: the plan names neither for a wasiverse word, and spec 5 part 19 keeps "`NAME --help`, `help NAME` and `man NAME`, which print what they print today" under "Left as it is" (READ, its line 127). The part leaves them printing "No manual entry for jq" and "no help topics match" (EXECUTED for a host's tool). That is a face a caller who knows `man grep` will try first, and it answers that no manual exists for a word that has one; it is left without a choice or a spec of its own (L1).

## Decisions, one line each

1. Decision 1: holds; one set, `catalogue.words`, decides every face, and a word not installed answers `vfs.not_found` as part 6 decision 3 does.
2. Decision 2: holds; one call site of `wasiverse.manual`, cached once a process, called through the module so a double can stand in (READ, 224 decision 7: compiled into the binary).
3. Decision 3: holds as a shape; `manual_bytes` is encoded once a file system, not once a process as the Cost says (L3); the key set duplicates `words` (L8).
4. Decision 4: holds; `_tool_row`, `_manual_fields` and `_grep_hit` read only `face`, `manual` and `manual_bytes` of an entry above `list` (READ, `catalogue.py:1394-1459`), so a `Protocol` met by both kinds holds the row equal by construction.
5. Decision 5: holds; each function named asks `_ask_rungs` (READ, `catalogue.py:391`, `:403`, `:450`, `:578`, `:1004`, `:1045`, `:1122`, `:1257`); `traverse` of a word has no test (L9).
6. Decision 6: holds; `bisect_right` over sorted paths is what `_list_head` does for tools today (READ, `:1033`); the merge keeps the tools' questions unchanged slice by slice.
7. Decision 7: holds; `cut_row` cuts bytes snapped to UTF-8 boundaries (READ, `slicing.py:152-176`), so the test's "first four bytes" is right; the batched read charges bytes (READ, `:499-503`).
8. Decision 8: holds.
9. Decision 9: holds; the offload threshold counts items alone (READ, `:1318`).
10. Decision 10: holds; it is the tool's `--help` (READ, `:719`, `:738-753`) less the rung and the stdin refusal, and it is answered before part 6 decision 9's refusals, which guard a run; the policy is shown `args` `("--help",)` as a tool's is.
11. Decision 11: holds; the departure from a tool's `--help` is named and is Choice 1; `ExecRunner` hands `b""` to a piped command that takes no input (READ, `host_components.py:442-451`).
12. Decision 12: holds; each row matches the faces probe with a host's tool (EXECUTED, parts C and F), but the `type` error text is not what is printed (L4).
13. Decision 13: holds as a reliance on part 15; it decides where part 15's counts live (L7).
14. Decision 14: holds; each step matches the faces probe (EXECUTED, parts C, D and G) and `base.py:4285-4300`; its table is joined to the decision's line and does not render (L10).
15. Decision 15: holds; a change beneath `/bin` answers `vfs.invalid` (EXECUTED), which part 3's table maps to `EINVAL` (READ, part 3 line 130); the errno is not named (L5).
16. Decision 16: holds; a bytes decode is described but not said to be built or not (L6).

## Acceptance criteria, countable as written

1. `test_the_manuals_are_read_once_a_process`: countable, calls of the double.
2. `test_a_word_not_installed_has_no_face`: countable.
3. `test_a_words_row_is_a_tools_row`: countable, a field-by-field comparison.
4. `test_every_caller_sees_every_word_with_no_rights_question`: countable for rights questions; counts no statement, store call or load (M2).
5. `test_a_deeper_path_of_a_word_is_wrong_kind`: countable; `traverse` missing (L9).
6. `test_the_listing_merges_words_and_tools_and_pages_after_the_merge`: countable.
7. `test_a_hidden_tool_leaves_no_trace_among_the_words`: not passable as written; the rights questions differ in paths and in seam count (M1, EXECUTED).
8. `test_read_of_a_word_answers_its_manual`: countable.
9. `test_a_scoped_glob_and_grep_find_a_word`: countable.
10. `test_help_prints_the_manual_and_runs_nothing`: countable, `run_word`, `PLACES.acquire` and `exec_depth` each counted.
11. `test_help_reads_no_input_and_refuses_none`: countable.
12. `test_which_and_type_name_a_words_path`: countable; the `type python3` text must be the printed one (L4).
13. `test_a_policy_is_shown_each_faces_step`: countable.
14. `test_a_program_reads_a_words_manual`: countable; names no errno (L5).
15. `test_search_ranks_a_words_manual`: countable, written by whichever lands second.
16. `test_every_word_has_its_manual_on_the_pinned_release`: countable; needs no program's files (224 criterion 5).

## The tests and the scope

- Scope: one pull request, on the work branch beside part 6, reaching `dev` with it (the plan's order). Green at its end, given part 19 and the release of 224. Every test of `test_word_faces.py` runs with no program's files, by doubles of `catalog`, `manual` and `run_word`; one test needs the pinned release and no program's files. The suite's minute and the coverage gate hold: the doubles make every branch reachable, and the one branch at risk is the bytes decode (L6).
- Depends on: part 6, reviewed fit to build, not built; part 2, reviewed, not built; part 3, reviewed, not built; spec 5 part 19, drafted, not reviewed, not built; spec 5 part 15, drafted, not reviewed, not built (the `search` half alone); wasiverse 224, reviewed in wasiverse, not built or released.

## Scale and the production posture

- Every face of a word rides the verb call, about 150,000 a day and 20 a second at peak; each is a dictionary lookup, a `bisect` and a merge of one page, or a match over at most 30 manuals of at most 8,192 bytes, 245,760 bytes, off the loop past 256 candidates. No statement, row, lock or file read is added for a word; the tools' questions are those of today (READ, decision 6). INFERRED from the code it changes; the count is not pinned by a test (M2).
- The manuals: per process, at most 31 calls and 253,952 bytes of text. The bytes are made once a file system, not once a process (L3); per file system made that is at most 245,760 bytes held while the file system lives, which the Cost misstates and which does not grow with a corpus.
- No designed cap: every installed word is listed and the listing pages. No read waits on a writer, a run or a load: no face reaches the store, a program's files or the `vfs-programs` pool (READ, decisions 2 and 5). No 10,000-file case: a word adds no batch.

## Constitution and AGENTS.md checks

- Primitives: none added; a word's face is a row of `/bin`, a view of the root, as a tool's is.
- Imports at the top: `manuals.py` imports `wasiverse` at its top (decision 2). `functools.cache` on a module function is a process-level cache, the cheaper side, stated.
- Posture: tests count, never time; no numpy; no designed cap; reads never wait; nothing unbounded.

## Premortem

1. The leak test was written as the spec says, failed on the first run because the file system holding the hidden tool asks a question naming its seam, and the builder weakened it to rows alone, losing the count of statements the existing leak test holds. That is M1.
2. A later change read `programs.installed` or the store inside a face, for example to hide a word whose files went missing mid-process, and every `ls /bin` began to touch the disk; no test counted it. That is M2.
3. An agent typed `man jq`, was told "No manual entry for jq", and concluded `jq` has no manual; or read a manual's examples naming `/examples/…`, a folder vfs does not have. Those are L1 and L2.

## Findings, most severe first

1. **M1. The leak test asserts what the code cannot do** (Tests, `test_a_hidden_tool_leaves_no_trace_among_the_words`): it says "the rights questions asked of both are the same in number and paths", but a file system that holds a tool hidden from the caller asks a question naming that tool's seam, which one without the tool does not. EXECUTED, the review's first probe: `ls /bin`, `ls /bin` with `limit=1`, a scoped `glob` and a scoped `grep` each ask one question on both, of five seams with the hidden `jb` and four without; the rows are equal. Built as written, the test fails, and the builder chooses what to weaken. Closes with this test text: "`test_a_hidden_tool_leaves_no_trace_among_the_words`, the leak test: a tool `jb`, sorting between `jaq` and `jq`, hidden from one caller; that caller's `ls`, `tree`, a scoped `glob`, a scoped `grep` and every next key, at page sizes that cut either side of it, equal in rows, errors and next key a file system's without the tool; the two ask `ask_rungs` the same number of times and issue the same number of storage statements, counted by `recorded` as `tests/base/test_tools.py:395-402` counts them; and no question on either names a word's seam."
2. **M2. That no read face asks a storage question or loads a program is not counted** (Tests; decision 5; Cost "A read never waits on a run, a writer or a load"): the tests count rights seams and, for `--help` alone, `run_word`. Nothing counts statements, the program store, `wasiverse.catalog` after the file system is made, or a run, across `stat`, `read`, `versions`, `ls`, `tree`, `traverse`, a scoped `glob` and `grep`. Closes with one test: "`test_no_face_of_a_word_touches_storage_or_a_program`: on a file system with no host's tool, as a named caller, a caller with no name and the system actor, `stat`, `read`, `read` with `range=`, `versions`, `ls`, `tree` and `traverse` of `/bin` and `/bin/jq`, a `glob` and a `grep` scoped to each, `jq --help` typed and called, and `which jq`, issue zero storage statements, counted by `recorded`, beyond those a line's own lookup issues today for a host's tool; the doubles of `wasiverse.catalog`, `run_word` and part 2's store reads are each called zero times after the file system is made; and the double of `wasiverse.manual` is called zero times after `word_manuals`."
3. **L1. `man` and `help` deny a manual that exists, with no choice put** (Left as it is): no part owns them (READ, the plan; spec 5 part 19 line 127), and part 19 decision 7 gives as its reason "one text for a word wherever it is asked for … `--help`, `help` and `man`". Fix text, replacing the first bullet of "Left as it is": "**`man jq` and `help jq`**, which print "No manual entry for jq" and "no help topics match", as for a host's tool (EXECUTED). The shell's `man` reads its own table in the crate (`crates/vfs-shell/src/programs/man.rs:24-31`), and reaching the catalogue from it is a host call no part of spec 5 or this work owns; a manual is reached by `cat /bin/jq` and `jq --help`. Choice 4 gives the other side." And a Choice 4: "**Whether `man <word>` prints a wasiverse word's manual.** The side taken: not in this part; `man` keeps today's answer for every name the shell does not hold, and the work is written as a spec of its own under `agents/`. The other side has `man` ask the host for a manual of `/bin/<name>`, which serves a host's tool and a wasiverse word alike and changes a shell word's answer nowhere." The spec directory is the author's to write, as AGENTS.md asks of work found and not done.
4. **L2. The outcome promises a vfs account the manual cannot give** (The outcome wanted, first line; The problem): 224 decision 12, "A manual names no host and no embedder", and decision 10 runs every example with a fixture "granted read-only at `/examples`", a folder a vfs caller does not have (READ). Fix text, the outcome's first line: "A wasiverse word is in `/bin` beside `grep` and the host's tools, with the manual wasiverse ships: what the word does in wasiverse's sandbox. What it does inside vfs, as its caller, is `documentation/reference/programs.md`'s." And add to "What the docs must say", the section "Finding a program": "a manual's examples name files under `/examples`, wasiverse's own fixture, which no vfs file system holds."
5. **L3. The manual's bytes are encoded once a file system** (decision 3; Cost, "Reading the manuals"): `word_manuals` builds `WordEntry` with `manual_bytes` for each file system made, while the Cost counts 507,904 bytes once a process. Fix text, decision 2's second sentence gains: "`word_entry(word: str) -> WordEntry`, beside it and also wrapped in `functools.cache`, makes each word's entry, its UTF-8 bytes included, once a process; `word_manuals` reads entries from it and copies none."
6. **L4. The `type` error text is not what is printed** (decision 12): EXECUTED, the faces probe, part F: `bash: line 1: type: python3: not found`. Fix text: "and `type` prints "bash: line 1: type: python3: not found" on standard error, status 1."
7. **L5. The errno of a change at a word's path is not named** (decision 15; `test_a_program_reads_a_words_manual`): a write, removal or `mkdir` beneath `/bin` answers `vfs.invalid` (EXECUTED, the review's second probe), which part 3's table maps to `EINVAL` (READ, part 3 line 130). Fix text, decision 15's third sentence: "A write, `mkdir`, removal or rename at `/bin/<word>` is refused `vfs.invalid` as any at `/bin` is (spec 5 part 2 decision 8), and the program sees `EINVAL` by part 3's table, installed or not." The test reads "is refused with `EINVAL`".
8. **L6. Decision 16's bytes decode is neither built nor ruled out** (decision 16): a branch written now has no case under the doubles and breaks the coverage gate; one not written contradicts "is decoded as UTF-8 there". Fix text: "A manual returned as `bytes` fails `test_every_word_has_its_manual_on_the_pinned_release`, which asks for a `str`; no decode is written until a release does so, and then it is written in `manual_of` alone."
9. **L7. Decision 13 sets part 15's structure** (decision 13; Scope "Out" gives "its counts' structure" to part 15): "Its terms are counted once a process for each distinct text, beside the text in `manuals.py`" places part 15's counts. Fix text: "Whatever part 15's counts are, those of a word's manual are made once a process for each distinct text and are not made again by `with_added` or `with_removed`; where they are held is part 15's."
10. **L8. Two key sets name a word** (decisions 3, 5 and 10): decision 5 tests `catalogue.manuals.entries`, decision 10 `catalogue.words`; both are built from the same mapping, and a later change to one alone splits the faces. Fix text, decision 3's last sentence gains: "Every face asks `name in catalogue.words`; `catalogue.manuals.entries[name]` is read only to fetch a word's entry, and `word_manuals` is the one maker of `manuals`, from `words`, so the two key sets are equal by construction."
11. **L9. `traverse` of a word has no test** (decision 5 names `_answer_traverse`): Fix text, `test_a_deeper_path_of_a_word_is_wrong_kind` gains: "and `traverse` of `/bin/jq` as a caller with no name answers an empty graph and names no word's seam in a question."
12. **L10. Decision 14's table does not render** (decision 14): the header row is on the decision's own line, after "that face alone.". Fix text: end the decision's first line after its bold sentence, and indent the table on its own lines below it, as decision 12's table is.

## Checked and found clean

- The first paragraph's flags: a draft, part 7 of the plan, the commits checked, the probes named; READ.
- Every `path:line` the spec cites into `catalogue.py`, `host_components.py`, `base.py` and `man.rs` says what is claimed (READ), to within a line or two where code moved.
- The policy step of `--help` shows `args` `("--help",)`, `arguments` `None` and `stdin` `None`, as a tool's does (READ, `catalogue.py:743-750`); a policy that reads later words sees none, which the manual's being public makes harmless.
- The system actor reading a manual by `--help` is consistent with part 6 decision 21, which refuses it a run, not a text.
- What is asked of wasiverse: nothing beyond 224 built and released, which vfs cannot do on its own side: the manuals are wasiverse's texts, pinned in its release (part 19 decision 20). No fix text moves it to vfs.
- The count 79 in the outcome: part 19's 49 shell entries and 30 served words; the plan's "48 shell entries and 31 wasiverse words" sums to the same and counts `sed` on the other side.
- The `search` half: waited on by part 15 and pinned by whichever lands second, as the plan's "On spec 5" and part 19 decision 22 say.
- Choices 1 to 3: each names both sides and takes the cheaper to reverse.
- Voice and form: impersonal, one line per paragraph, no placeholder, links resolve (READ).

## Disposition

M1: Fixed: `test_a_hidden_tool_leaves_no_trace_among_the_words` takes the review's text (rows, errors and next key equal; equal counts of `ask_rungs` calls and storage statements by `recorded`; no word's seam asked), after re-running `review_whether_a_hidden_tool_changes_the_paths_of_the_rights_questions` (output identical: five seams against four) and reading `tests/base/test_tools.py:395-402`.

M2: Fixed: new test `test_no_face_of_a_word_touches_storage_or_a_program`, the review's text, pins decision 5 and the Cost's "A read never waits" line; `test_every_caller_sees_every_word_with_no_rights_question` keeps the rights count alone.

L1: Fixed: "Left as it is" takes the review's text (evidence: `man.rs:24-31` reads the crate's table), and Choice 4 is added, linking `../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md`.

L2: Fixed: the outcome's first line says the manual describes the word in wasiverse's sandbox and points to `programs.md` for vfs; The problem no longer promises a vfs account; Builds on quotes 224 decisions 10 and 12; "What the docs must say" names `/examples`.

L3: Fixed: decision 2 adds `word_entry`, cached once a process, which `word_manuals` reads and copies none of, so the Cost's once-a-process figure holds.

L4: Fixed: decision 12 gives the printed text "bash: line 1: type: python3: not found" (faces probe, part F).

L5: Fixed: decision 15 names `vfs.invalid` and `EINVAL` by part 3's table, installed or not (re-ran `review_what_a_change_beneath_bin_answers_today`, output identical; part 3 line 130); the test asserts `EINVAL`.

L6: Fixed: decision 16 writes no decode; a `bytes` manual fails `test_every_word_has_its_manual_on_the_pinned_release`.

L7: Fixed: decision 13 states only that a word's counts are made once a process for each distinct text and not again on a swap; where they are held is part 15's.

L8: Fixed: decision 3 says every face asks `name in catalogue.words`, `manuals.entries` is read only to fetch an entry, and `word_manuals` is its one maker; decision 5 now tests `catalogue.words`.

L9: Fixed: `test_a_deeper_path_of_a_word_is_wrong_kind` gains the `traverse` case for a caller with no name.

L10: Fixed: decision 14's table starts on its own lines below the bold sentence, as decision 12's does.

## Round 2

Re-read: the amended spec in full at `0114e908`, SHA-256 beginning `bc51ea74c081`, each Disposition line against its text and against the code; the new spec [`man` and `help` print the manual of a word in `/bin`](../../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md), for part 7's link and account of it alone. Run: the spec's two probes were not changed by the amendment, and the review's two probes, which the Disposition says were re-run, gave the outputs saved beside them (READ). One new probe, [`review_what_a_line_answers_the_system_actor`](../probes/part-7/review_what_a_line_answers_the_system_actor.py): `cli` of `hello --help` and of `which hello` as the system actor each answer `vfs.invalid`, status 2, while `exec` of `/bin/hello` with `--help` answers the manual, status 0 (EXECUTED).

What moved and holds, one line a finding:

- M1: holds. The leak test now compares rows, errors and next keys, the count of `ask_rungs` calls and of statements, and asks that no word's seam appear; that is what the code can do (EXECUTED in round 1: one call on each side) and what `tests/base/test_tools.py:395-402` asserts (READ).
- M2: holds. `test_no_face_of_a_word_touches_storage_or_a_program` counts statements, `wasiverse.catalog`, `run_word`, the store and `wasiverse.manual` across every read face; its system-actor clause names typed lines the system actor cannot run (R2-2).
- L1: holds. Choice 4 links the new spec, which exists, and describes it rightly: the new spec has `man` and `help` read `/bin/<name>` as the caller where the shell's table holds no text (its decision 1), and keeps today's words for a refused read (its decision 3), so a denied caller learns nothing by it. Choice 4 names `man` alone, though the new spec changes `help` too (R2-4).
- L2: holds. The outcome says the manual describes the sandbox; 224 decisions 10 and 12 are quoted; the docs line names `/examples`.
- L3: holds in decision 2; `word_entry` is missing from the Scope and the Cost row still makes entries once a file system (R2-3), and the tests clear one cache of two (R2-1).
- L4: holds; the text is the printed one (EXECUTED, the faces probe, part F).
- L5: holds; `vfs.invalid` and `EINVAL`, and the test asserts `EINVAL`.
- L6: holds; no decode is written.
- L7: holds; where the counts live is part 15's.
- L8: holds; decision 5 now tests `catalogue.words`.
- L9: holds.
- L10: holds; the table renders on its own lines.

Looked at again with the amended text: no face tells a caller a policy denies anything a listing does not show (decisions 10, 11, 14 and 15 unchanged in substance; a change beneath `/bin` answers `vfs.invalid` installed or not); no face reaches storage or a program, and M2's test now counts it; nothing of part 6 is re-decided: decisions 10 and 11 amend part 6 decisions 13 and 8, which left them to this part, and the new field `manuals` is filled where part 6 fills `words` (READ).

Findings:

1. **R2-1, Low. A second cache is not cleared between tests** (Tests, the fixture sentence): `word_entry` is now cached once a process beside `manual_of` (decision 2), and the tests clear `manual_of` alone. A test that runs after another in the same worker then builds its entries from the earlier test's double, and `test_the_manuals_are_read_once_a_process` counts zero calls of `manual` or a stale text by the order the worker runs them in (INFERRED from `functools.cache`). Fix text, the fixture sentence: "and `manual_of.cache_clear()` and `word_entry.cache_clear()` run before each test".
2. **R2-2, Low. The system actor cannot type a line** (`test_no_face_of_a_word_touches_storage_or_a_program`): it names "the system actor" beside "`jq --help` typed and called, and `which jq`"; a line as the system actor answers `vfs.invalid`, 2, before any face is reached (EXECUTED, `review_what_a_line_answers_the_system_actor`). Fix text: "… `jq --help` typed and called, and `which jq`, the typed lines as the named caller and the caller with no name alone, since a line never runs as the system actor, issue zero storage statements …".
3. **R2-3, Low. `word_entry` is in no Scope and the Cost still makes entries once a file system** (Scope; Cost, "Building `WordManuals`"). Fix text, Scope "In": "`src/vfs/programs/manuals.py`, new (`manual_of`, `word_entry`, `WordEntry`, `WordManuals`, `word_manuals`, `NO_MANUALS`)"; the Cost row: "| Building `WordManuals` | per file system made | 30 cached `word_entry` lookups and one `WordManuals`; no entry, text or bytes made again; no storage question | the suite makes 1,499 file systems (part 2's Cost); about 45,000 lookups in all |".
4. **R2-4, Low. Choice 4 names `man` alone, and the new spec changes `help` too** (Choices to confirm, 4; the new spec's choice 1 takes "both"). Fix text, Choice 4: "**Whether `man <word>` and `help <word>` print a wasiverse word's manual.** The side taken: not in this part; both keep today's answer for every name the shell does not hold, and the work is written as [a spec of its own](../../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md). The other side has both read `/bin/<name>` as the caller, which serves a host's tool and a wasiverse word alike and changes a shell word's answer nowhere."

## Verdict

Not yet: M1, the leak test asserts rights questions equal in paths, which they cannot be; M2, no test counts that a read face issues no storage statement and loads no program. Each closes with the test text given. The Lows need no round. On `0a1801bf`, SHA-256 beginning `c128450dbacd`.

2026-12-17, re-read on `bc51ea74c081`: Fit to build. M1 and M2 are closed in the text as their fix text gave them; R2-1 to R2-4 are Lows, each with its fix text.

2026-12-17, after the re-read: R2-1 to R2-4 are written into the spec as their fix text gives them. No further review of this part is made.
