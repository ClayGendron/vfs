# Spec review: every page and example runs or says why not, and the older docs tree is gone

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 7](../part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) whole, as an uncommitted draft over `0b0dbfda`, with [the plan](../plan.md) whole, the saved outputs of the five probes of the part, [parts 3](../part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md) and [9](../part-9-a-threat-model-and-a-disclosure-policy-exist-and-no-log-record-holds-a-secret.md) where they name this part, two of the three source specs, the 30 pages of `docs/` against their stated heirs, and the runner, the tests, the workflows and the scripts it changes. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached. Seven throwaway probes were run. One ran 43 pages as decision 2 says, under the suite's own `conftest.py` and warning filters: 39 passed, 3 failed for reasons the spec names or for a path the probe had not set, and one failed for a reason the spec does not name (M1). One sorted every `text` block of `documentation/` by what stands before it. One applied the lint rule of decision 10 to the tree. One ran the link rule of `tests/lint` with the older tree hidden (M5). One listed every link into that tree. One compared the two glossaries and asked the tree for one fact of the older one (M3). One touched one storage from both faces on Postgres 16 over asyncpg (M3). Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Decisions 2 and 3 from their text alone.** Yes, but for one thing: the runner closes file systems and nothing else, and one corrected cell opens a database (M1). The rule of blank lines sorts every page correctly: no `text` block directly after a cell is anything but that cell's output, and each block with words before it is not one (EXECUTED). There are 8 of the second kind and not 6 (L2).
2. **The unbuilt line.** It refuses an unbuilt step that carries the words after the first `##`, and one without them fails when it runs. It refuses no page that is right today: the interrupt guide passes, and the explanation of jobs begins its quotation otherwise and holds no Python (READ). It does not refuse a marker left on a landed design under `planned-api/`, which is where the tree's one stale page stands today (M2).
3. **Something true that no page says.** Yes, two things. The older glossary is marked covered by the new one, and 24 of its 27 terms are not in it; one fact it holds is on no page as a general rule. The section on engines of `sync.md` is not in the list of what moves (M3). The other rows marked covered or dropped hold.
4. **The marker's list.** It is complete for the tree of today: the rule of decision 10, applied to the tree, names 15 files, and every one is in the list (EXECUTED). The lint rule would not catch an unmarked test in a file that already holds a marked one (M4).
5. **The paths of `pages.yml`.** Not quite. `scripts/docs_export.py` and `uv.lock` can each break a marked test, and neither `pages.yml` nor `test.yml` starts on them (L1).
6. **The readers of the older tree.** Not all. A study under `context/` links to `deploy-docs.yml`, and a lint test goes red when that file is gone. Two standards name the older tree and have no row (M5).

The questions every review of this set answers. (a) A builder would guess at M1, and at which blocks the need line is for (L5). (b) The facts checked hold, but for L2 and L3: 47 pages, 233 blocks and 13 of them planned (EXECUTED). (c) One departure from the plan is not named (L4). (d) No verb's path is touched. (e) Each named test would fail before its code, and none reads a clock.

## Decisions, one line each

- 1, one test finds every page: holds; the finder has a test of its own, so an empty search cannot pass.
- 2, a cell is shown as a notebook shows it: holds; its last sentence says files where file systems are meant (M1).
- 3, a `text` block directly after a cell is its output: holds (EXECUTED on every page).
- 4, the need line: holds; its reach is loosely worded (L5).
- 5, the unbuilt line: holds for a page outside `planned-api/`; nothing holds the pages inside it (M2).
- 6, a page makes its names: holds; the corrected `sqlite3` cell leaves a connection open (M1).
- 7, `print` on the pages: holds, on the side that can be added to later. One count is wrong (L3).
- 8, one notebook, on public names: holds, on the saved output of the notebook probe.
- 9, the sessions page moves and the policies page is split: holds; the test should count its stubs (L6).
- 10, a workflow of its own: holds, with its reason and three alternatives; L1 and M4.
- 11, an end for each of the 30 pages: the table has 12 covered, 12 moved and 6 dropped, as stated; two rows are short (M3).
- 12, the readers: three are missing (M5).
- 13, three small tests: holds.

## Acceptance criteria, countable as written

- `tests/test_pages_support.py`: countable; each names its faults.
- `tests/documentation/test_page_fences.py`: countable; the 14 pages seen failing first agree with the saved output of the cells probe.
- The new tests of the sessions, policies and glob pages: countable; the first needs its number (L6).
- `tests/scripts/test_examples.py` and `test_docs_site.py`: countable.
- `test_every_test_that_reads_a_page_is_marked`: countable, and weaker than its name (M4).
- The commit that changes one word of the glossary: countable, as a list of the workflows that start, shown once by hand.
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end once M1 and M5 are fixed. It is wide, but nearly all of it is prose, and removing the tree apart from the moves would leave text in two places.
- Dependencies: parts 2 to 5, drafted and not built, and named so. The seams with parts 6, 8, 9, 10 and 11 and with draft #152 are named. Part 9 says in the same words that whichever lands second corrects the link.

## Scale and the production posture

No statement, loop, lock or structure of the product is added, so no multiplier of the reference deployment applies. The 10,000-file batch and both engines are untouched. The cost is one job on a page change and about 36 tests a run.

## Constitution and AGENTS.md checks

No primitive is touched and no sixth is added. No numpy, no clock in a test, no cap, no document named in a docstring. Tests come first and each is said to be seen failing. The move of the pages keeps to the rule that `context/` takes no new work: two standards are corrected and none is added.

## Premortem

1. The page of programs is corrected as written, its test passes, and another page's test fails on some runs and not on others, because a connection is collected later. M1.
2. The design of jobs lands in pieces, its reference page stays under `planned-api/` with its line, and no test says so. M2.
3. The older tree is deleted and `tests/lint` goes red on a file nobody had listed. M5.

## Findings, most severe first

**M1. The corrected `sqlite3` cell leaves a database open, and another page's test fails for it** (decisions 2 and 6). With `import sqlite3` added and the last line gone, as decision 6 says, the page of programs passes. The connection `db` is then collected during a later test, and `reference/python-api/results.md` fails with `ResourceWarning: unclosed database`, which `pyproject.toml` makes an error (EXECUTED, twice). With `db.close()` at the end of the cell both pages pass (EXECUTED). Consequence if built: a red test that names the wrong page and moves with the order of the run. Closes with both sentences. Fix text for decision 6: "The `sqlite3` cell of `programs.md` gains `import sqlite3`, and its last line, `frame.to_sql(...)`, becomes `db.close()` and a sentence that says to hand the connection to pandas before it is closed: pandas is in the image a script runs in and not on the machine of the test." Fix text for the end of decision 2: "The file systems the cells made are closed at the end, as today. Nothing else is: a page closes any other thing it opens, since the suite makes an unclosed connection or file an error, and may report it against another test."

**M2. No test holds a page under `planned-api/` to being unbuilt** (decision 5). The rule that a page with a landed design cannot keep the line is for pages outside `planned-api/`. The one page that is stale today, `sessions-and-turns.md`, is inside it, and so are both pages this part leaves there. The rule on imports cannot serve them, since the jobs page has no import line (READ). Consequence if built: the fault this part repairs by hand can come back in silence. Closes with a test. Fix text, after the second rule of decision 5: "Under `planned-api/` the index is held instead. Its table 'Every New Name' lists only names that are not built. A test reads each code span of that table: `fs.x` must not be an attribute of `AsyncVirtualFileSystem`, `session.x` must not be one of `AsyncSession`, and any other name, dotted or not, must not resolve from `vfs`. A span that is no name is a fault, so an argument such as `job_lifetime` is named in the prose beside the table. A part that lands one of the names takes it out of the table and moves what the page says of it, in the same commit." And under Tests: "`test_no_name_of_the_planned_index_is_built`, seen failing on the table of today, which lists `Turn`, `Rewind` and `Decision`."

**M3. Two pages of `docs/` hold something true that would be lost** (decision 11). First, the glossary. The row says it is covered by `reference/glossary.md`. Of the 27 terms of the older page the new one holds 3, `Door`, `Reserved name` and `Session` (EXECUTED), and its door is another thing. Most of the rest is said by the page of access levels and by the docstrings of `Authority`. One rule is not: a directory the caller holds nothing at is still listed, by path and kind, when something beneath it is visible, and a write beneath it is refused. The tree does this (EXECUTED: with `/` at `none` and a grant of `read` at `/eng/specs`, `ls /` shows `/eng` with `path` and `kind`, and a write of `/eng/new.md` answers `vfs.permission_denied`). The published pages say it only of mounts and of a connected server (READ, `documentation/reference/access-levels.md:119`, `documentation/how-to/connect-an-mcp-server.md:131`). Second, the section "Engines" of `sync.md`: a process that uses both faces gives each a storage of its own on asyncpg. The list of what "Threads and Loops" says leaves it out. One storage written through the asynchronous face and then read through the plain one raises `RuntimeError` on Postgres over asyncpg (EXECUTED), and the only text near it is the docstring of `wrap`. Consequence if built: a person who meets either behaviour finds no page. Closes with three sentences. Fix text for the row: "`reference/glossary.md` | moved | `reference/access-levels.md`, for the directory that leads to a visible file. The other terms are explained by that page and by the docstrings on `reference/python-api/authority.md`, and `Session` and `Reserved name` by the new glossary", with the totals 11, 13 and 6. Fix text for the list of corrections: "**`access-levels.md`** says under 'How a Caller's Level Is Decided': a named caller who holds a level at a path is also shown the directories that lead to it, by path and kind alone, and may write nothing in them." Fix text for the item on `virtual-file-system.md`: "and, on Postgres through asyncpg, a storage belongs to the loop that first used it, so a program that uses both faces gives each a storage of its own."

**M4. The lint on the marker passes a file that has one marked test** (decision 10). It asks that a file that names a page hold the text `mark.pages`. Nine of the files in the list hold many tests and only a few that read a page, among them `tests/lint/test_code_shape.py`, `tests/test_sync.py` and `tests/test_package.py` (READ). A new test there that reads a page and has no marker passes the lint, and a change of that page does not run it. Decision 13 itself adds such a test to the first of them, and the list does not name it. Closes with a rule for each test. Fix text: "The lint holds each test and not each file. A test reads a page when its own body, or a module constant or a function of its module that it names, holds such a constant, directly or through another of them. It must bear `pytest.mark.pages`, by its own decorator or by the module's `pytestmark`. The probe string is a module of two tests that both read a page, one marked, and the other is the one caught." And in the list, for `tests/lint/test_code_shape.py`: "and the new `test_no_page_or_example_names_the_retired_answer`".

**M5. Three readers of the older tree have no end, and one turns the suite red** (decision 12). `context/research/studies/2026-11-12-how-far-vfs-can-prove-it-does-what-it-says/03-seals-and-what-each-attests.md:115` links to `.github/workflows/deploy-docs.yml`. `test_links_resolve` reads that study and passes today. With the file gone it reports a dead link (EXECUTED, with the three deleted paths hidden from the rule). The readers probe did not list it. Two more were found and have no row: `context/standards/release.md:30` and `:45` name `docs/how-to/install.md`, and `context/standards/mutant-ledger.md:83` links to `docs/reference/glossary.md`, which no lint reads. Closes with the rows. Fix text: "| `context/research/studies/2026-11-12-how-far-vfs-can-prove-it-does-what-it-says/03-seals-and-what-each-attests.md:115` | The link to `deploy-docs.yml` becomes a code span, since `test_links_resolve` refuses a link to a file that is gone |", "| `context/standards/release.md:30`, `:45` | `documentation/get-started.md` in place of `docs/how-to/install.md`. The rest of the page is part 11's |" and "| `context/standards/mutant-ledger.md:83` | The link becomes the words 'the older glossary, in history' |". The scope gains the three files, and the build runs `tests/lint`.

**L1. Two files can break a page test and start no workflow that runs one** (decision 10). `test_docs_export.py` is marked and tests `scripts/docs_export.py`, and a new release of a dependency in `uv.lock` can change what a page prints. Neither path is in `test.yml` or in the list. Fix text: "It starts when one of these changes: `documentation/**`, `examples/**`, `README.md`, `conftest.py`, `scripts/docs.sh`, `scripts/docs_export.py`, `uv.lock`, or itself."

**L2. The count of blocks that are no output is 8** (What the code does today). The probe left a cell before it looked at the block when the cell raised, so it missed one block in the AI agent tutorial and one in `reference/programs.md` (EXECUTED). Fix text: "**8 `text` blocks follow a cell and are not its output**, and each has words between."

**L3. The folder guide has seven cells with a stated output** (decision 7). The seventh, `result.success` in Step 5, states `True`, which does not vary. Fix text: "Each of its six cells whose stated output depends on the repository has one sentence put before the block. The seventh, `result.success`, keeps its block directly after it and is compared."

**L4. A departure from the plan is not named** (decision 12). The plan says the docs step of `scripts/ci.sh` and `test.yml` runs `README.md` and the page tests. The part runs the README alone, for a good reason. Fix text, under "Earlier decisions this reverses": "The plan's sentence that the docs step of `scripts/ci.sh` and of `test.yml` runs the page tests. The suite of the same leg has just run them, so the step runs `README.md` alone."

**L5. The need line is for Python blocks, and an ordinary quotation is not one** (decision 4). The title says any block that no test runs, and 32 `bash` blocks are not run and gain no line. "Any other wording in that place" would also refuse a plain quotation above a block. Fix text: "The rule is for `python` blocks alone. A quotation directly above one is a need line when it begins `> **This block needs`, and one that begins so and names no need of the four is a fault. Any other quotation is prose."

**L6. The signature test should count its stubs** (decision 9). A page with a stub left out passes. Fix text: "The test asks that the stubs are exactly these seven: `session`, `sessions`, `remove_session`, `start_turn`, `turns`, `rewind` and `fork`."

## Checked and found clean

- The runner's faults are as stated: a comparison only where the source holds `print(`, and newlines taken off one side alone (READ, `tests/support/pages.py`).
- The stand-in for `anthropic` is enough for Step 2 of the AI agent tutorial, and Step 3 is the only cell that needs a key (EXECUTED).
- The suite hides every downloaded program from a test with no `programs` marker. The cells of the programs page still run, since a word that is not there answers 127 and raises nothing (EXECUTED).
- The `git` block of the folder guide runs in a small repository (EXECUTED).
- `wasiverse download js` is enough for the marked tests: only `test_javascript_runs.py` among them asks for a program (READ).
- The navigation has 65 pages today, and six moves with one new page make 72 (EXECUTED for the first number).
- `interrupt`, `require_approval` and `policies` are not in `vfs` (EXECUTED), so the interrupt guide passes the second rule of decision 5.
- Each choice to confirm gives both sides and takes the one that is additive or cheaper to reverse.
- A note: three links of `agents/2026-12-22-the-extension-builds-on-windows/code-review.md` lead into `docs/`. It is a record and no lint reads it.
- A note: that each moved explanation is true sentence by sentence was not checked here either, and the spec says so.

## Disposition

2026-12-25, after round 1. Each finding was checked against the tree before it was taken, by four probes under [probes/part-7/round-1/](../probes/part-7/round-1/) and by reading.

- **M1**: taken in decisions 2 and 6 as written, and in the section "Code on a Page", which gains a sentence that a page closes what it opens. The unclosed connection and its cure were seen again by a probe.
- **M2**: taken in decision 5, decision 9 and Tests, with `test_no_name_of_the_planned_index_is_built`. Three departures. `step.x` is looked for on `Step`, since `step.parameters` would never resolve from `vfs` and so would never be caught. The table has one row for each page of the folder, with one unbuilt name or more, so a page with nothing left to plan cannot stay. The test ends with the folder. The table of today holds 30 built names.
- **M3**: taken in decision 11: the glossary's row, the totals 11, 13 and 6, and the two corrections, both seen again by a probe, the second on Postgres 16. One departure: the sentence for `access-levels.md` is about a directory where the caller holds nothing, since a caller may hold a level at the directory above as well and may then write there.
- **M4**: taken in decision 10 and Tests: the lint holds each test, through what it names in its module. Two departures. A fixture and a method called on `self` are followed too, and the finder stands in `tests/lint/shapes.py`, so that the lint does not catch itself. Run on the tree, the rule showed that the list was wrong in one place: 12 tests of `tests/test_call_log_losses.py` read the page and not two, so that module is marked whole.
- **M5**: taken in decision 12 and Scope, with `tests/lint` in what the build runs. One departure: the link in the study is on its line 9. Line 115 names the file in a code span already.
- **L1**: taken in decision 10 as written, and in Cost, since a change of `uv.lock` now starts the job.
- **L2**: taken in "What the code does today". The cells probe was corrected to count before a cell runs, and prints 8.
- **L3**: taken in decision 7 as written.
- **L4**: taken under "Earlier decisions this reverses" as written.
- **L5**: taken in decision 4 as written, in its title, in Terms and in the test of the need line.
- **L6**: taken in decision 9 as written, and in Tests.

## Round 2

Dated 2026-12-25, the last round. A fresh reader read the amended text whole from the working tree, over `0b0dbfda`, against round 1, its Disposition and the four probes of [probes/part-7/round-1/](../probes/part-7/round-1/). All four were run again and print what their saved outputs say, but for ids and times. One throwaway probe sorted every `text` block and every quotation of `documentation/` again. The seams with [part 6](../part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) and with [the second plan of spec 3](../../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) were read at the lines that name this part's files. The labels are those of the first paragraph.

**The findings of round 1.**

- **M1: closed.** Decisions 2 and 6 and "Code on a Page" say that a page closes what it opens. The unclosed connection raises `ResourceWarning`, and the cell that ends in `db.close()` raises nothing (EXECUTED).
- **M2: closed.** The index of `planned-api/` is held by a test that fails on the table of today, which lists 30 built names (EXECUTED).
- **M3: closed.** The glossary's row is "moved", the table counts 11, 13 and 6 (EXECUTED, by a count of its rows), and both corrections are in the list. A directory that leads to a visible file is listed by path and kind, a write into it answers `vfs.permission_denied`, and one storage used from both faces on Postgres raises `RuntimeError` (EXECUTED).
- **M4: closed.** The lint holds each test. On a module with one marked test and one unmarked it catches the second (EXECUTED).
- **M5: closed.** The three rows are there, and so are the files in Scope. `03-seals-and-what-each-attests.md` is the one dead link with the three paths gone (EXECUTED). One of the rows makes a sentence false (L7).
- **L1 to L6: closed**, each with its text in the decision it names. The count of 8 in L2 holds: 11 `text` blocks follow a cell with words between, and 3 of them are under `planned-api/` (EXECUTED).

**The departures, judged.**

- **`step.x` is looked for on `Step`: sound.** `step.parameters` and `step.to_payload` are missing there today, and would never resolve from `vfs` (EXECUTED).
- **One row for each page of the folder, and a page with no name left leaves it: sound.** It is stricter than the fix asked for, and it ends by itself. It leaves one seam loose (L8).
- **The sentence on access levels speaks of a directory where the caller holds nothing: sound.** It is the narrower statement, and the one the probe shows.
- **A fixture and a method on `self` are followed, and the finder stands in `tests/lint/shapes.py`: sound.** The rule finds 83 tests in 15 files (EXECUTED). A separate search of `tests/` for each line that opens a page or the README found none outside those files that reads one (EXECUTED). Marking `test_call_log_losses.py` whole is right.
- **The study's link is on line 9 and not 115: right**, and round 1 had the wrong line (READ).

**The six questions, on the amended text.**

1. Yes. Decisions 2 and 3 can be built from their text, and the rule of blank lines sorts every page correctly (EXECUTED).
2. Yes. One quotation after a first `##` holds the words, the one in Step 7 of the session guide, and no page that is right today is refused (EXECUTED). A landed design is now caught in both places.
3. None was found that still lacks a home. The other rows marked covered or dropped were judged in round 1 and not read again.
4. Yes to both, but for a page reached through a helper of another file, which the text states.
5. Yes. Part 6 adds the two paths its own script needs and says so.
6. All that can break. One mention has no row: the picture at `context/README.md:14` shows `docs/` as a place of code. No rule reads it.

**New findings.**

**L7 (new, Low). The row for `release.md:30` makes its sentence false** (decision 12). The line says why the install line carries the specifier, and that the install guide "explains it" (READ). `get-started.md` explains no specifier, and decision 11 says that it "says nothing of a pin, a pre-release or a yanked release". Line 45 speaks of Alpine alone, so the new name is right there. Fix text, in place of the row: "| `context/standards/release.md:30`, `:45` | Line 30 loses its last clause, 'and why the install guide (`docs/how-to/install.md`) explains it', since no page explains the specifier any more. Line 45 names `documentation/get-started.md`. The rest of the page is part 11's |".

**L8 (new, Low). The first form of the index's table is fixed as if no part of spec 3 had landed** (decision 9). It says that the row of `jobs-and-interrupts.md` "holds the names of today's row 'Jobs' but the argument". Part 2 of the second plan of spec 3 exports `Approval`, `Cancel`, `Choice`, `Interrupt`, `Job`, `JobPage` and `StepPreview` from `vfs`, and neither it nor its plan names the index (READ). Whichever lands second meets a red `test_no_name_of_the_planned_index_is_built`. The test says what is wrong, so nothing false is published, but neither text prepares the builder. Fix text, after "but the argument.": "A name that is on the tree by then is left out. The second plan of spec 3 exports several of them in its part 2, before the page leaves the folder in its part 5. Whichever of that part and this one lands second takes the built names out of the row."

A note, on text that round 1 passed: decision 5 moves "its first paragraph" of Step 7. The first thing under that heading is the quotation that says jobs are not built, and the same decision forbids it after a first `##`. The paragraph meant is the one that begins "When a call is interrupted", and the quotation goes. The new test refuses the other reading.

Not reached: the corrected pages, which do not exist yet, and `scripts/docs.sh check`, which was not run, as the spec says of itself.

Disposition of round 2, on 2026-12-25: **L7** taken in decision 12 as written, after `context/standards/release.md:30` and `documentation/get-started.md` were read; **L8** taken in decision 9 as written, but that "that part" is written "that part 2", after the second plan of spec 3 and its part 2 were read; the note on Step 7 taken in decision 5, which now names the paragraph by its first words and deletes the quotation; the picture at `context/README.md:14` given a row in decision 12 and a place in Scope; no third round is held.

## Verdict

Not yet: M1, M2, M3, M4 and M5. On the uncommitted draft over `0b0dbfda`.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`: Fit to build. M1 to M5 and L1 to L6 are closed. L7 and L8 are write-ins, each with its text.
