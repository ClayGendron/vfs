# Spec review: a wheel is proven on Postgres before it is published and again from the index

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 11](../part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `a84a5683ad43`), whole, with [the plan](../plan.md) whole; the lines of [part 7](../part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) and [part 9](../part-9-a-threat-model-and-a-disclosure-policy-exist-and-no-log-record-holds-a-secret.md) that touch the same files; [part 4 of the second half of spec 9](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md) where it names the release commit; stories D1, D6, R2, R4 and R9; the release standard; the three workflows; and the drafts and saved outputs under `probes/part-11/`. Parts 6 and 10 were not on disk, so the seams with them were read in the plan alone. Six questions came with it, and no answer and no expected verdict. Three probes were run. The first matched each package of the lock's export with the tags of each of the five platforms, and `uv pip compile` confirmed it: four packages have no wheel for macOS on Intel (H1). The second made every grammar worker fail to start: `rebuild` and `search` still succeed (M1). The third printed the declared and the effective list budget and the withheld calls of each engine (M2). The box was 45 minutes, and every step was reached inside it. Not checked: the counts of selected tests, the times of past runs, and anything on a real macOS or Windows machine. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Can an unproven file be uploaded, or anything on a dispatch?** No path was found. A failed, skipped or cancelled job in `needs` skips `publish`, which has no `if` of its own (INFERRED, from GitHub's rules). Running failed jobs again keeps the artifacts of the jobs that passed, and running one build again runs everything that depends on it. `publish` downloads `dist-*`, and the artifact of hung stacks is named `test-hangs-*`, so it is not taken (READ, the draft). A dispatch on a tag still has the event `workflow_dispatch`, so it takes the dry run. The real upload is the one step behind the release event.
2. **Does the script test the installed file everywhere?** On Linux, yes as drafted (READ). On macOS on Intel it cannot finish its first install (H1). For Windows and bash 3.2 no fault was found by reading: the `Scripts` folder is handled, the one array that may be empty is expanded safely, and no argument has a form Git Bash rewrites (INFERRED). The archive builds in isolation, with the target added to the runner's toolchain. No test in the legs calls `uv run`: the only `uv` in the suite is a stand-in in `tests/test_suite_guards.py:528`. Child processes start from `sys.executable`, so they load the installed package too (READ). One limit on the path argument is L6.
3. **Is one wheel's full run enough?** Nearly. The Python is compared byte for byte, and the compiled part is loaded on each platform. One thing that differs by platform goes unproven: the child process that parses code (M1).
4. **Are the cells right?** All but one row. The two list budgets of 32,766 and 65,535 are declared and are not what a list of paths is cut to (M2). The withheld calls, vector search, the answer to two creates, both isolations and the oldest version are right (EXECUTED). Five rows have no test (L1).
5. **Do the eight steps hold in order?** Yes, with one item missing from step 2 (M3). A test fails for the classifier and for the lock (READ, `tests/scripts/test_bump_version.py:154`, `:191`), for the date by decision 18, and for the format number by part 4 of spec 9. A version left behind while the date is written fails decision 18 as well. Step 4 compares `headSha` with `main`, and step 5 tags that commit by `--target`, so the dispatch covers the commit that is tagged. L5 names a setting that would stop step 4.
6. **Do the shared files collide?** Not with part 7 or part 9. Part 7 takes the guide's lines out of the yank test and leaves the install lines, and part 9 edits another test of that file. Part 7 also adds a marker rule that this part's new test must follow (L3). Parts 6 and 10 could be checked against the plan alone, and it splits the lines the same way.

## Decisions, one line each

- 1, three jobs before the upload: holds.
- 2, what each job runs: holds in shape; the macOS Intel row cannot pass (H1), and the archive's runner disagrees with a test (L2).
- 3, every job begins alike: holds (READ, `tests/scripts/test_check_release_tag.py:54`).
- 4, one script: does not hold for one platform (H1); L6.
- 5, the lock for a file and free resolution for the index: the split holds; its claim that each package has a wheel is false on macOS on Intel (H1).
- 6, the guard on the installed package: holds, and rests on a saved probe that shows both sides.
- 7, the short set: its reason claims more than it covers (M1).
- 8, the rehearsal: holds; L5.
- 9, the check of the files: holds.
- 10, `test-dialects.yml` left alone: holds, and the departure from the plan is named.
- 11 and 12, the index run: hold.
- 13, the page: holds but for one row (M2); L1.
- 14 and 15, the README: hold; L4.
- 16, one source for the versions: holds.
- 17 to 19, the change log: hold; L3 and L4.
- 20 to 24, the benchmark: hold. It counts and times outside the suite, and says what the numbers are of.
- 25, the standard's sections: holds.
- 26, the steps: hold but for the stored format (M3).
- 27, the cost of a failure: holds, and a release is never made twice.

## Acceptance criteria, countable as written

- `tests/storage/test_short_set.py`: countable; one behaviour is missing (M1).
- `tests/scripts/test_check_release_tag.py`: countable; one line contradicts decision 2 (L2).
- `tests/scripts/test_check_release_files.py`: countable, one line and an exit code for each fault, with no network.
- `tests/test_suite_guards.py`: countable.
- `tests/documentation/test_supported_engines_page.py`: countable; it would pin the wrong list budget (M2) and leaves five rows free (L1).
- `tests/scripts/test_benchmark_release.py`: countable, and reads no time.
- `tests/lint/test_code_shape.py`: countable.
- The green dispatch on the work branch: a run id, countable. It is what would have met H1 first.
- No test asserts on a clock, and each fails before its code.

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, as the plan rules. It is wide, and each piece is held by its own test.
- Dependencies: parts 6, 7, 9 and 10, unbuilt and named so; part 4 of spec 9, unbuilt and named so, with one of its demands on the release commit left out (M3).

## Scale and the production posture

Nothing is added to a verb, a write or an index pass, so no multiplier applies. No statement, table or lock is added to the product. The 10,000-file batch is run on both engines by the short set. The benchmark's own schema is dropped at its end.

## Constitution and AGENTS.md checks

No primitive is touched and none is added. No numpy, no designed cap, no fallback in Python. Times are read in the benchmark alone, which is where `AGENTS.md` puts them. The guard raises `pytest.UsageError` and asserts nothing.

## Premortem

1. The first dispatch is red on macOS on Intel while the dependencies install, and no release can be cut until the script changes. H1.
2. A wheel cannot start its grammar workers on one platform. Every job is green, and each code file there is split as plain text. M1.
3. The release commit sets the format number, and a test of spec 9 fails for a file no step mentions. M3.

## Findings, most severe first

1. **H1. The macOS Intel row can never pass, so nothing can be published** (Decisions 2, 4 and 5). The script installs the extra `mcp` and the `dev` group at the lock's versions with `--only-binary :all:`. Four of those packages have no wheel for macOS on Intel: `cryptography` 51.0.1, through `mcp`; and `cbor2` 6.1.5, `llvmlite` 0.50.0 and `numba` 0.68.1, through `ranx` (EXECUTED: the lock holds macOS wheels of them for arm64 alone, and `uv pip compile --python-platform x86_64-apple-darwin --only-binary :all:` refuses each of the two sets). The other four platforms lack none. The saved output says only that each package has a wheel "on at least one platform", and decision 5 dropped those words. Consequence if built: the row fails before vfs is imported, `publish` needs it, and every release stops. Fix text, for decision 4 in place of its second and fourth bullets: "It installs vfs with the extras `postgres`, `documents` and `mcp`, and later the `dev` group. Where `PROVE_SHORT=1` is set, as the `platforms` job and the `short-set` job set it, it installs the extras `postgres` and `documents` alone, and in place of the `dev` group `pytest`, `pytest-asyncio`, `pytest-timeout`, `pytest-xdist` and `sybil`, at the lock's versions where the lock governs. Reason: `cryptography`, which `mcp` brings, and `numba`, `llvmlite` and `cbor2`, which `ranx` brings, have no wheel for macOS on Intel at the locked versions, and the short set uses none of them." That smaller set, with the package's own dependencies, resolves for macOS on Intel from wheels at the locked versions (EXECUTED). In decision 5, the claim becomes: "each package the lock names for a job has a wheel for that job's platform", and a test in `tests/scripts/test_check_release_tag.py` holds it for the short set by reading the file names in `uv.lock` for the five platforms. The Linux legs still run the tests of `mcp`.
2. **M1. A wheel whose grammar workers cannot start passes the short set** (Decision 7). Code is parsed in a child Python that loads the compiled part by its file, and how that child is started differs on Windows (READ, `src/vfs/grammar.py:3-9`, `:317-328`). With every worker made to fail, `rebuild` answers success with one warning, and `search` returns the same files (EXECUTED). So the seven tests stay green, though decision 7 says the set touches what a bad file breaks. Closes with a test. Fix text, for the table under Tests: "`test_a_code_file_is_parsed_by_a_worker`: a `.py` file with one function is written, and the answer of `rebuild` holds no record whose `data[\"leg\"]` is `grammar`." Decision 7 then says eight behaviours and names the grammar workers, and the Cost section says 16 tests, eight of them on Postgres.
3. **M2. The row "Longest list in one statement" states a number no list of paths reaches** (Decision 13). The cells are `in_list_budget` as declared. A list of paths or ids is cut by `membership_budget`, the smaller of that and SQLAlchemy's parameter budget less a reserve: 32,668 on SQLite, 32,668 on PostgreSQL and 1,000 on the floor (EXECUTED; `src/vfs/storage/backends/database/dialects.py:701-708`). The page would tell a host that PostgreSQL takes twice what it is sent, and the test would hold the page to it. Closes with a corrected row and test. Fix text: "| Paths in one statement; a longer list is sent in parts | 32,668 | 32,668 | 1,000 |", and in the test: "the list budget is `membership_budget(profile, dialect.insertmanyvalues_max_parameters)`, over the dialect of a storage built for each column and never connected".
4. **M3. The release commit leaves out the first kept format** (Decision 26, step 2). Part 4 of the second half of spec 9 gives this part two things: setting `COMMITTED_FORMAT_VERSION`, and "writing the first kept format in the same commit" (READ, its lines 195 and 310). The step names the first alone. Its `missing_formats` then fails on a file that no step of the standard mentions. Closes with the sentence. Fix text, for step 2: "and for 0.1.0 `COMMITTED_FORMAT_VERSION`, set to the value of `SCHEMA_FORMAT_VERSION`, with the file `tests/fixtures/stored_formats/<that number>.json`, which `uv run python -m tests.support.stored_formats` writes." The line under Builds on gains "and the first kept format, which the same commit adds".
5. **L1. Five rows of the table have no test** (Decision 13, Tests). Class, Meant for, Install, Versions tested on SQLite, and Extension are held by nothing, and "none" under PostgreSQL's withheld calls is not compared, while the outcome says the page cannot drift from the code. Fix text: "`test_each_cell_is_what_the_profile_declares` also reads the Class row, each name an export of `vfs` or of `vfs.storage` whose storage resolves to that column's profile, and the Install row, whose extra is a key of `[project.optional-dependencies]`. `test_the_withheld_calls_are_those_the_floor_withholds` compares a `PostgresStorage` that is never connected as well. The rows Meant for and Extension are prose, and the outcome says 'no version, limit or call on it can drift'."
6. **L2. A test contradicts the archive's runner** (Decision 2, Tests). `test_every_file_that_is_built_is_run` wants each row "on the runner that built it", and the archive is built on `ubuntu-latest` and run on `ubuntu-24.04` (READ, `publish.yml`). Fix text: "each wheel's row on the runner that built it, and the archive's on `ubuntu-24.04`."
7. **L3. Two of the new checks are not run by the change they guard** (Tests, Scope). Part 7 adds a lint rule that every test file naming `documentation` or the README holds `mark.pages`, and `pages.yml` runs those tests on a change of a page. No workflow starts on `CHANGELOG.md`. Fix text: "`tests/documentation/test_supported_engines_page.py` carries part 7's marker `pages`. `.github/workflows/lint.yml` gains `CHANGELOG.md` in both lists of paths, so a change of the notes alone runs the lint test, and Lint runs on `main` for every release commit." The Scope gains `lint.yml`.
8. **L4. Relative links break in two places the text is copied to** (Decisions 14, 17 and 19). The README is drawn by PyPI, and the section of the change log becomes the body of a GitHub release. Neither resolves a path relative to the repository's root (INFERRED). Fix text: "The README's link to the page, and every link in a section of the change log, is a full address: `https://github.com/ClayGendron/vfs/blob/main/documentation/...`."
9. **L5. A rule on the `pypi` environment could make step 4 impossible** (Decisions 8 and 26). Where that environment admits tags alone, a dispatch from `main` never reaches the rehearsal, and step 4 asks for a green run. Fix text, for decision 26, step 4: "The `pypi` environment admits `main` as well as release tags; where it does not, a person adds `main` in the repository's settings before this step."
10. **L6. A path from the root of the disk is not found** (Decision 4). The draft installs `./${what}`, which turns `/tmp/x.whl` into `.//tmp/x.whl` (READ). Fix text: "`WHAT` is the path of a built file, relative to the checkout's root, or a version on the index."

## Checked and found clean

- The lines cited in `dialects.py:595` and `:601-625`, `engine.py:562`, `backend.py:389-405`, `rows.py:185`, `test_suite_guards.py:618` and `test_code_shape.py:514` and `:526-537` say what the spec says (READ).
- Run 51099388293 was a pull request's run and ended in success (EXECUTED, GitHub API).
- The withheld calls are `search` and `accept_body` on the floor and none on PostgreSQL (EXECUTED).
- Five marked versions, services and ports in the draft matrix agree with `docker/compose.test.yml` (READ).
- Not looked for by the spec, and clean: a reader on macOS on Intel who installs `vfs-py[mcp]` still gets wheels, since free resolution takes `cryptography` 48.0.1 (EXECUTED, by resolution alone).
- Choices 1 to 5 each name their options and take the side that is additive or cheaper to reverse. Choice 1's departure from the plan's words is named where it is made.
- Note: a storage on the floor carries its own dialect's name and not `generic` (READ, `dialects.py:613-625`). One sentence on the page could say so.
- Note: the blocks of a page are at most 64 characters wide by a test, which binds the command that ends the benchmarks page (READ, `tests/scripts/test_docs_site.py`).

## Disposition

2026-12-25, after round 1.

- **H1**: taken in decisions 2, 4 and 5, "What the tree holds today", Tests and both drafts: with `PROVE_SHORT=1` the script installs the extras `postgres` and `documents` and five test tools. The gap and the smaller set were confirmed by a new probe that walks `uv.lock`, and a test holds every job's set to its platform and Python. One departure from the fix text: the `platforms` job alone sets the variable, and the `short-set` job of the index run keeps `mcp`, because it runs on Linux x86-64, where every package has a wheel, and asks what a reader gets.
- **M1**: taken in decision 7, Terms, Cost and Tests, with another test than the one proposed. A `.py` file of one function starts no worker and leaves no record even where every worker dies (EXECUTED, `probes/part-11/what_a_worker_that_cannot_start_leaves_output.md`), so the proposed test would pass on a broken wheel. The test writes a file of more than one chunk and a Markdown link, and asks for no `grammar` record and for the edge a worker finds.
- **M2**: taken in decision 13 and Tests as written; the three numbers were read again by a probe.
- **M3**: taken in decision 26, step 2, and Builds on as written.
- **L1**: taken in Tests and in the outcome. Class is read as an export of `vfs`, since all three are; the SQLite column's withheld calls are compared too.
- **L2**: taken in Tests as written.
- **L3**: taken in decision 19, Tests and Scope; `test_the_lint_workflow_covers_context` holds the new path.
- **L4**: taken in decisions 14 and 17, and the test of decision 18 holds the links of the change log.
- **L5**: taken in decision 26, step 4, as written, and named in decision 8.
- **L6**: taken in decision 4 and in the draft's head.
- The two notes at the end of "Checked and found clean" are taken in decisions 13 and 23.

## Round 2

Dated 2026-12-25, the last round. A fresh reader read the amended text whole from the working tree (SHA-256 beginning `db1995aa0e19`) against round 1 and its Disposition, with both drafts and the saved outputs under `probes/part-11/`. [Part 6](../part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) is on disk now and was read at the lines that name this part; part 10 is still not on disk. Three probes were run. The walk of the lock was run again and gave the saved numbers for the short set. `uv pip compile` resolved the smaller set, from a made wheel with the project's metadata named by path with its two extras, against the exported lock with `--only-binary :all:`, for each of the five platforms. An index pass over the files of the new worker test was run on SQLite, with and without the file that the link names. The box was 45 minutes and every step was reached inside it. Not run: `scripts/prove_wheel.sh` itself, since nothing is installed in this work, and any workflow. The labels are those of the first paragraph.

**The findings of round 1.**

- **H1: closed.** The smaller set resolves from wheels alone at the locked versions on all five platforms, macOS on Intel among them (EXECUTED). The draft, decisions 2, 4 and 5 and the tests say the same thing (READ).
- **M1: closed**, but for one file that the new test forgets to write (L7). With no worker the saved output shows the `grammar` record and no walked edge, on both engines, so the test fails on a wheel whose workers cannot start (READ).
- **M2: closed.** The row and the test use `membership_budget` (READ, `dialects.py:701-708`, and the saved output).
- **M3: closed.** Step 2 names the constant, the file and the command, and part 4 of spec 9 states all three so (READ, its lines 194, 195 and 237). Its test on the version fails where the constant is left out (READ, its line 279), and the one on the kept formats fails where the file is.
- **L1 to L6: closed** (READ). `lint.yml` has the two lists of paths that decision 19 names.

**The departures, judged.**

- **The `short-set` job of the index run keeps `mcp`: sound.** It runs on Linux x86-64, where no package of the whole set lacks a wheel (READ, the saved output).
- **Another test for the grammar workers than the one proposed: sound, and better.** The one proposed starts no worker, so it would have passed on a broken wheel (READ, the saved output).
- **Class is read as an export of `vfs` alone: sound.** All three classes are exported there (READ, the saved output).

**The questions, answered again on the amended text.**

1. No path uploads an unproven file, or anything on a dispatch. `publish` needs all five other jobs, has no `if` of its own, and holds one real upload, behind the release event (READ, the draft; INFERRED from GitHub's rules).
2. The script tests the installed file on every runner as far as reading shows. The one fault round 1 found, on macOS on Intel, is gone. Its first real run on Windows, on macOS and on the archive is the dispatch that the spec asks for before the pull request is ready.
3. Yes, with the departure from the plan's words named. The compiled part, its workers, the shell's module and sqlite-vec are now each run on every platform.
4. The cells are right, and each is read from the code but for the ones the spec names as prose.
5. The eight steps hold in order, and the dispatch covers the commit that is tagged.
6. No collision with part 7 or part 9. Part 6 leaves this part three things that it does not carry; they are the first note below. Part 10 could be checked against the plan alone.

**L7 (new, Low, made by the amendment). The test of the grammar workers does not write the file its link names** (Tests, `test_a_code_file_is_parsed_by_a_worker`). The row lists a `.py` file and `/a.md`, and asks that `traverse` reach `/other.md`. Without that file the pass leaves the link unresolved and the walk answers `/a.md` alone; with it the walk answers both (EXECUTED). As written the test fails on a good wheel. Fix text, for the row: "a `.py` file of 100 small functions, more than one chunk, `/other.md`, and `/a.md` that links `other.md` are written; the answer of `rebuild` holds no record whose `data["leg"]` is `grammar`, and `traverse("outbound", "/a.md")` reaches `/other.md`".

**Notes, with no rank.** The amendment made none of them and none is a High, so this round may not rank them. The first should still be applied.

- **Part 6 leaves three things to this part, and it was not on disk in round 1** (READ, its lines 189, 234, 292 and 302). First, it puts the diff of the surface page in the steps of a release. Text for decision 26, step 2: "After 0.1.0, `git diff <last tag> -- documentation/reference/public-surface.md` is read first. A removed line asks for a minor release and a line under Breaking." Second, it gives the notes a shape for a break. Text for decision 17, beside `### Security`: "and `### Breaking` where a line of the surface page was removed, holding for each the old spelling, what to write instead, and which audience meets it". Third, it puts two pages before `/reference/access-levels` in that page's own group, so a group "directly before `/reference/access-levels`" would cut that group in two. Text for decision 13: "a group of its own directly before the group that holds `/reference/access-levels`".
- Decision 5 says that every install but the source archive's takes `--only-binary :all:`. In the draft the second install of the index run, that of the test tools, does not (READ). Adding `--only-binary :all:` to `held` in the index branch would make the two agree.
- Part 4 of spec 9 still says that decision 26 names the constant alone (READ, its line 312). That sentence is now out of date, and the text to change is there and not here.

Disposition of round 2, on 2026-12-25: **L7** is taken in Tests as written, and in decision 7; its files were run on both engines, with the linked file and without it, and with workers that start and that do not (EXECUTED, `probes/part-11/what_a_worker_that_cannot_start_leaves_output.md`). The first note is taken in decisions 13, 17, 19 and 26, with one addition: decision 18 leaves the first span of a bullet under Breaking out of its check of names, since that span is a name that is gone. The second note is taken in the draft of the script, decision 5 and Tests: both installs of the index run take `--only-binary :all:`. The third is the text of part 4 of spec 9 and is handed back for that file; nothing here changes for it; no third round is held.

## Verdict

Not yet: H1, and M1, M2 and M3. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `a84a5683ad43`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`, SHA-256 beginning `db1995aa0e19`: Fit to build. H1, M1, M2, M3 and L1 to L6 are closed. L7 is a write-in, and its fix text closes it as it stands.
