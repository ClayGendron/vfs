# Every page and example runs or says why not, and the older docs tree is gone

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-7-spec-review.md) is answered in the text. Nothing is built. It is part 7 of [the plan](plan.md), which writes out spec 10 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories X5 and X6 of [the roadmap](../../context/standards/roadmap.md) and criterion 1 of its story R6. It is converted from three short specs: [the examples and the planned pages name the answers of today](../2026-12-07-the-examples-and-the-planned-pages-name-the-answers-of-today/spec.md), [the first tutorial shows what a notebook prints](../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md) and [a change to a page runs the tests that read pages](../2026-12-06-a-change-to-a-page-runs-the-tests-that-read-pages/spec.md). It replaces all three. It rests on parts 2 to 5 only in this: they land first, so the pages are corrected against their names.

READ marks a fact read at `0b0dbfda` in the named file. EXECUTED marks a fact a probe ran, or the plan's probe where that is said. INFERRED marks the rest. Nine probes were written for this part, each with its output beside it. The last four answer the review:

- [what each cell shows in a notebook](probes/part-7/what_each_cell_shows_in_a_notebook.py) ([output](probes/part-7/what_each_cell_shows_in_a_notebook_output.md)), the cells probe below;
- [what the older glob reference says that is so](probes/part-7/what_the_older_glob_reference_says_that_is_so.py) ([output](probes/part-7/what_the_older_glob_reference_says_that_is_so_output.md)), the glob probe;
- [the search notebook in public names](probes/part-7/the_search_notebook_in_public_names.py) ([output](probes/part-7/the_search_notebook_in_public_names_output.md)), the notebook probe;
- [what the moves need](probes/part-7/what_the_moves_need.py) ([output](probes/part-7/what_the_moves_need_output.md)), the moves probe;
- [who names the older docs tree](probes/part-7/who_names_the_older_docs_tree.py) ([output](probes/part-7/who_names_the_older_docs_tree_output.md)), the readers probe;
- [which tests read a page](probes/part-7/round-1/which_tests_read_a_page.py) ([output](probes/part-7/round-1/which_tests_read_a_page_output.md)), the marker probe;
- [which names of the planned index are built](probes/part-7/round-1/which_names_of_the_planned_index_are_built.py) ([output](probes/part-7/round-1/which_names_of_the_planned_index_are_built_output.md)), the index probe;
- [what two older pages say that no page does](probes/part-7/round-1/what_two_older_pages_say_that_no_page_does.py) ([output](probes/part-7/round-1/what_two_older_pages_say_that_no_page_does_output.md)), the older-pages probe;
- [what turns red when a thing is left open or gone](probes/part-7/round-1/what_turns_red_when_a_thing_is_left_open_or_gone.py) ([output](probes/part-7/round-1/what_turns_red_when_a_thing_is_left_open_or_gone_output.md)), the red probe.

## The outcome wanted

- **Every Python block of the site runs in a test, or the page says in words the reader sees why it does not.** A new page is found by the test with no list to add it to.
- **What a page states beneath a cell is what a notebook shows there.**
- **The one notebook left in `examples/` runs in a test**, on public names alone.
- **A pull request that changes only a page runs the tests that read pages**, and nothing else of the suite.
- **There is one tree of pages.** `docs/`, `mkdocs.yml` and the workflow that publishes them are gone, and each of the 30 pages has a stated end.

## Builds on

- `tests/support/pages.py`: `fences(page)`, which splits a page into its blocks, and `run_python_fences(page, given)`, which runs the Python ones in one namespace. Built.
- `tests/documentation/test_page_fences.py`: seven pages run whole, with a connected server and `serve` stood in for. Built.
- The root `conftest.py`, which runs the blocks of `README.md` and `docs/` through Sybil. Built.
- `scripts/docs.sh` and `.github/workflows/docs-site.yml`, the site's own gate. Built, and left alone but for one added subcommand of the script.

## Terms

- **A cell**: one `python` block of a page. The cells of a page run in order in one namespace, as a notebook's do.
- **What a cell shows**: what it prints, and then the value of its last line when that line is an expression whose value is not `None`. This is what a notebook puts beneath a cell.
- **The stated output**: a `text` block that follows a cell with nothing but blank lines between.
- **The need line**: the one visible line above a `python` block that no test runs.
- **The unbuilt line**: the one visible line at the top of a page whose design is not built.
- **The host's things**: what a page expects of the machine it runs on, such as a key file, an environment variable or a server.

## What the code does today

**The pages.** 47 pages under `documentation/` hold 233 Python blocks, 13 of them on three pages of `planned-api/` (EXECUTED, by a count with `fences`; the plan's 48 counts `README.md`). A test runs the blocks of ten of them: the seven of `PAGES` (`tests/documentation/test_page_fences.py:42-50`, READ) and the three record pages (`tests/documentation/test_record_pages.py:240`, READ). The other 220 cells were run by the cells probe, and what it found is this (EXECUTED):

- **28 cells on 5 pages end in a bare answer and state its text.** A notebook does not show that text. `Rows`, `Grants` and `Run` have `__str__` and no display hook, so it shows their `repr`. The cells are 3 in `tutorials/build-your-first-file-system.md`, 11 in `tutorials/control-who-can-access-files.md`, 2 in `tutorials/keep-your-files-in-a-database.md`, 8 in `tutorials/use-the-cli.md` and 4 in `how-to/load-a-folder-of-files.md`.
- **4 of those also state the wrong listing.** Since the root holds names of its own, `fs.ls("/")` prints `/bin/`, `/dev/`, `/mcp/` and `/trash/` beside `/hello_world.py`, and a named caller sees `/home/` and `/tmp/` too. The first tutorial, two cells of the access tutorial and one of the CLI tutorial show none of them.
- **One cell of `reference/python-api/results.md` states output and prints nothing**, under "The Text of an Answer".
- **8 `text` blocks follow a cell and are not its output**, and each has words between. The rule "nothing but blank lines between" sorts all of them right.
- **Two cells raise for a fault of the page**: Step 7 of `how-to/keep-a-session-for-each-conversation.md`, which shows jobs, and a cell of `reference/programs.md` that uses `sqlite3` with no import. The two cells of `maintainers/kernel-store.md` name a `store` no page can make. Two cells of `tutorials/give-an-ai-agent-the-file-system.md` need the `anthropic` package, and the second needs an API key. All but one of the cells of `how-to/interrupt-a-job-and-ask-a-person.md` raise or stand on one that does, since that design is not built.
- **Six pages take a name for granted**: `fs`, `alice` and `ann` in `reference/shell.md`; `fs` and `alice` in `reference/programs.md`; `fs` with a `/docs` in `reference/python-api/results.md`; a key in `reference/python-api/authority.md` and `how-to/expose-over-mcp.md`; three secrets in `how-to/connect-an-mcp-server.md`. Given those names, each page runs.
- **`load-a-folder-of-files.md` runs whole**, its `git` block included, when the test puts a small repository named `vfs` beside it.

**The runner's own faults.** `run_python_fences` compares only a cell whose source holds the words `print(` (READ, `tests/support/pages.py`), so a page that ends a cell in a bare answer is never compared. It also strips trailing newlines from what was printed and not from what the page states, so the four cells of the session page whose stated block ends in a blank line fail though they are right (EXECUTED: they agree once both sides are stripped).

**The notebooks.** `examples/search_walkthrough.ipynb` reads `result.observations` and `row.matches`, imports from four modules that are not public, and holds stored outputs that print a path of one person's machine (READ). `examples/glob_residuation.ipynb` teaches private names of the pattern matcher. No test opens either. Nothing under `README.md`, `documentation/` or `docs/` links to the first.

**A page change runs no page test.** `test.yml` does not start on `documentation/**`, `README.md` or `examples/**`; `docs-site.yml` starts on `documentation/**` and runs no Python test (READ). So the width rule in `tests/scripts/test_docs_site.py`, and every other test that reads a page, is first run by the next change of code.

**The older tree.** `docs/` holds 30 pages, all Markdown. Its readers are listed by the readers probe. Three statements of its glob reference are false (EXECUTED, the glob probe): `[^0-9]` does not negate a class, it is a class that holds `^`; a bare `**` does not return the root itself; and glob does have a case option, `case_mode`. The other 40 matches it states, its 14 refused patterns and its cap of 64 choices hold.

## The problem

A page that nobody runs is a promise that nobody keeps. The first tutorial shows a listing that no reader gets, in a form that no notebook prints. The published pages and the tested pages are two different trees, so the tree that is read can go wrong while the tree that is tested stays right. And the change most likely to break a page, an edit of a page, is the one change that starts no test of it.

## Decisions

### 1. One test finds every page, and a page is on no list

`tests/documentation/test_page_fences.py` is parametrized over every `documentation/**/*.md` that holds a `python` block, found by `rglob` when the module is collected. `PAGES` is deleted. `test_every_python_fence_runs` of `test_record_pages.py` is deleted too, since the one test now covers its three pages.

Each page is one test, in a directory of its own, under the world of decision 6. The test fails when the runner reports a fault, and when a page's need line or unbuilt line breaks decision 4 or 5. Reason: a list is what let 37 pages go unrun, and a page written by a later part must be held with nothing registered. The same rule already serves the older tree, where a page in one of four directories is found by its place.

### 2. The runner shows a cell as a notebook does, and compares it with what the page states

`run_python_fences(page, given)` keeps its name, its arguments and its answer, a list of faults in words. Its inside becomes `run_cells(cells, given)`, which the notebook test of decision 8 uses as well. The whole body of `run_cells` runs inside `library_levels_kept()` of `tests/support/pages.py`, which part 9 adds and which puts back the levels of the root logger and of the nine loggers in `LIBRARY_LOGGERS`, because the block of `reference/logging.md` sets them for the whole process; if this part lands first, part 9 adds the helper around that body. A `Cell` is a `NamedTuple` of `source`, `place` (the heading, or the cell's number) and `stated` (a `str`, or `None`).

For each cell:

1. The source is parsed. If its last statement is an expression, it is taken off and compiled apart. Both pieces are compiled with `ast.PyCF_ALLOW_TOP_LEVEL_AWAIT`. A piece whose code has the `CO_COROUTINE` flag is awaited on the page's one `asyncio.Runner`.
2. What is shown is what was printed, then `repr` of the last expression's value when that is not `None`. IPython's own printer differed from `repr` on one of the 220 cells, where it breaks a long list over lines (EXECUTED), so `repr` is used and IPython is not brought in. That one cell, Step 2 of the rewind guide, agrees with its page under `repr`.
3. When the cell has a stated output, both sides lose their trailing newlines, and each time in the form `2026-11-13 01:19:47.493085+00:00` is replaced on both sides by one fixed word. What is left must be equal. Reason for the time: a listed grant carries the moment it was made, and that is the one part of an answer that cannot be the same twice.

The test for the words `print(` in the source goes, and so does the runner's own check of the width of a line: `test_no_line_of_code_in_a_page_is_wider_than_64_characters` already holds that for every page. The file systems the cells made are closed at the end, as today. Nothing else is: a page closes any other thing it opens, since the suite makes an unclosed connection or file an error, and may report it against another test (EXECUTED, the red probe).

### 3. A `text` block is a cell's output when nothing but blank lines stand between, and only then

`fences` gains a field on `Fence`, `follows: bool`, true when nothing but blank lines stand between the block and the one before it. A `text` block that follows a cell is that cell's stated output and is compared. A `text` block with words before it is not.

So a page whose output cannot be the same twice says so in a sentence between the cell and the block. `give-an-ai-agent-the-file-system.md` already does: "your output will differ". Two pages gain that sentence, in decision 7. Reason: the reader sees the same thing the test reads, and no second mark is needed.

The rule has one gap, and it is accepted: a sentence placed there by mistake takes a block out of the comparison. A review of the page sees the sentence.

### 4. A `python` block that no test runs has one visible line above it, and the line names one of four needs

The line is a quotation, directly above the block with one blank line between:

```markdown
> **This block needs an API key.** The tests do not run it.
```

The needs are four, and the bold words are fixed: `the network`, `git`, `an API key`, `a server`. `fences` reads the line into `Fence.needs`, a `str` or `None`. The rule is for `python` blocks alone. A quotation directly above one is a need line when it begins `> **This block needs`, and one that begins so and names no need of the four, such as `This block needs time`, is a fault the test names. Any other quotation is prose. More words may follow in the same quotation.

A comment cannot do this work: the site refuses every page that holds one (`test_no_page_holds_html_which_the_site_does_not_draw`, READ). A marked block is not run and is still compiled, so a syntax error in it goes red.

On the day this lands one block has the line: Step 3 of the AI agent tutorial, for an API key. The `git` block of the folder guide runs, and the pages that connect to a server run against a stand-in, as they do today. The other three needs are there for the pages of later parts.

### 5. A design that is not built stands under `planned-api/`, or on a page whose first quotation says so

A page is unbuilt when it is under `documentation/reference/planned-api/`, or when a quotation before its first `##` begins `> **This page describes an API that is designed and not yet built.**` or the same with `This guide`. No block of such a page is run, and none is compiled, since a planned signature need not be Python.

The test holds two more rules. No quotation after the first `##` of any page may hold the words `designed and not yet built`: an unbuilt step may not stand inside a built page. And a page with the line, outside `planned-api/`, must import at least one name from `vfs` that `vfs` does not have, so a page whose design has landed cannot keep the line. The second rule reads the imports through `ast` and runs nothing. The interrupt guide passes it today: `vfs` has no `interrupt` and no `require_approval` (EXECUTED).

**Under `planned-api/` the index is held instead.** A page there need not import anything, and the one page that is stale today stands there. The index's table "Every New Name" has one row for each other page of the folder. The first cell of a row is the link to its page. The second lists, in code spans, names of that page that are not built, and at least one. A test reads each span. The part before the dot says where the name is looked for: `fs.x` must not be an attribute of `AsyncVirtualFileSystem`, `session.x` must not be one of `AsyncSession`, and `step.x` must not be one of `Step`. Any other name, dotted or not, must not resolve from `vfs`. A span that is no dotted name is a fault. A keyword argument, such as `job_lifetime`, cannot be looked for this way, so it is named in the prose beside the table. The test asks as well that the pages linked are exactly the pages of the folder.

A part that lands one of the names takes it out of the table and moves what the page says of it, in the same commit. A page whose row has no name left leaves the folder. The part that moves the last page out deletes the index and this test. The table of today holds 30 names that are built, `Turn`, `Rewind` and `Decision` among them (EXECUTED, the index probe).

`how-to/interrupt-a-job-and-ask-a-person.md` has the line already and keeps it. `explanation/how-jobs-sessions-and-turns-fit-together.md` holds no Python and is not touched by the test. A page may still say in a sentence that a thing is not built, as two entries of the glossary do: that describes the design and does not show it.

**Step 7 of `keep-a-session-for-each-conversation.md` is removed.** The quotation under its heading, "Jobs are designed and not yet built", is deleted, since the interrupt guide says so at its top. The paragraph that begins "When a call is interrupted", the block and the two paragraphs after it move to the end of the interrupt guide, as a section "Resume a Job Through Its Session". The moved paragraph loses its sentence that links to the interrupt guide. The session guide keeps one sentence in their place: "A job that is interrupted to ask a person will belong to the session; [Interrupt a Job and Ask a Person](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md) has the design." The sections after it carry no number, so nothing is renumbered.

### 6. A page makes the names it uses, and the test supplies what a host has

A name a page takes for granted is made on the page:

| Page | What is added |
|---|---|
| `reference/shell.md` | A first cell that makes `fs = AsyncVirtualFileSystem()`, and `alice` and `ann` with `Authority.of(Principal(...))` |
| `reference/programs.md` | A first cell that makes `fs` and `alice` and writes `/work/names.txt` with `parents=True` |
| `reference/python-api/results.md` | `fs = VirtualFileSystem()` and `fs.mkdir("/docs")` in the first cell |
| `reference/python-api/authority.md`, `how-to/expose-over-mcp.md` | `Path("issuer.pem").read_text()`, bound to the name the page uses |
| `how-to/connect-an-mcp-server.md` | `os.environ["TRAFFIC_TOKEN"]`, `os.environ["WEATHER_KEY"]`, and `{"ada": os.environ["ADA_MAIL_TOKEN"]}` |

The test then supplies what a host would have. This is one table in the test module, by page name, and each entry is a function that fills the page's directory or its environment:

| Page | Supplied |
|---|---|
| `authority.md`, `expose-over-mcp.md` | `issuer.pem`, from `tests/support/tokens.py` |
| `connect-an-mcp-server.md` | The three variables |
| `load-a-folder-of-files.md` | A directory `vfs` of a few files, made a repository by `git init` and `git add` |
| `give-an-ai-agent-the-file-system.md` | A module `anthropic` with one name, `beta_tool`, that returns the function it is given |

The two stand-ins of today, a connected server in this process and a `serve` that returns before it binds a socket, stay as they are and apply to every page. `_left_to_the_reader` is deleted. Reason: a reader who copies a cell gets a `NameError` for a name the page never made, and no `NameError` for a file the page tells the reader to have. The stand-in for `anthropic` keeps Step 2 of the tutorial running, which is the cell that shows how vfs is handed to a model.

Two cells are changed for another reason. The `sqlite3` cell of `programs.md` gains `import sqlite3`, and its last line, `frame.to_sql(...)`, becomes `db.close()` and a sentence that says to hand the connection to pandas before it is closed: pandas is in the image a script runs in and not on the machine of the test. Without the `close`, the connection is collected later and raises `ResourceWarning`, which the suite makes an error; with it nothing is raised (EXECUTED, the red probe). The two cells of `maintainers/kernel-store.md` become a sentence each with the calls in code spans, because the `store` they name is private and no page can make one.

### 7. The tutorials print what they show

Each of the 28 cells of the list above wraps its last call in `print(...)`, and so does the cell of `results.md`. The stated outputs are then regenerated from a run. The change is to the pages. No display hook is added to an answer.

- **The four listings of the root state what is printed.** The first tutorial shows all five names, and says after the block: "Your file is there beside names that every file system holds at its root. [The Root of a File System](../../documentation/explanation/the-root-of-a-file-system.md) says what each one is." The other three show their names with no added explanation but a link to that page.
- **`load-a-folder-of-files.md`** keeps the figures of a real repository. Each of its six cells whose stated output depends on the repository has one sentence put before the block, such as "On the day this was written the repository held this many files, so your number will differ." The sentence "The repository changes, so your number will differ." after the first block goes. The seventh cell, `result.success`, keeps its block directly after it and is compared. Its listings lose the lines for `docs/`, `mkdocs.yml` and `deploy-docs.yml`.
- **"The Shell Carries On" in the session guide** gains one sentence before its block, because the name of the saved file is new on every run.
- **The first tutorial says one thing more, after Step 2's output**: the first call in a notebook shows one `RuntimeWarning`, which says that the plain file system holds up the notebook's own loop while a call runs, and that it is safe to ignore. A notebook's loop is always running, and the plain face warns once in that case (READ, `tests/test_sync.py`, `test_a_sync_verb_on_a_foreign_running_loop_warns_once_and_serves`). No page says so today, and `docs/reference/sync.md`, which does, is removed.

Reason for `print` over a hook: a hook such as `_repr_pretty_` changes what every notebook shows for every answer, and hides the fields a person may want to see. It can be added in a patch release and cannot well be taken back. The plan spoke of two places where the first tutorial states the output of an assignment, and has said what this decision says since 2026-12-25. No cell of it does; the three places are the bare answers above.

### 8. One notebook is kept, it uses public names, and a test runs it

`examples/glob_residuation.ipynb` is deleted, because it teaches private names. What a reader needs of glob is in the reference page of decision 11.

`examples/search_walkthrough.ipynb` is rewritten. It imports from `vfs` alone: `AsyncVirtualFileSystem`, `Entry`, `InMemoryStorage`. It writes four short files of its own, not the repository's sources, so that it runs wherever vfs is installed. Its sections are these, and each was run by the notebook probe (EXECUTED):

1. Make a file system on a storage, and write four entries in one call.
2. Build the index, with `storage.rebuild()`.
3. Search, and print the answer.
4. Read the same answer as data: `ranking.rows`, a row's `path` and `score`, and its `regions` with their lines and preview.
5. Narrow a search with `paths`, `ext` and `globs`.
6. Find a file written after the index was built. The search names `paths`, since a search of the whole tree also ranks the manuals under `/bin`.
7. Search across two mounts.

Two old sections go: the statistics of the lexical leg, which the answer of a file system does not carry (EXECUTED: `lexical_stats` is `None` there), and the preview function, which is private. Each cell that makes a claim holds an `assert`. The notebook is stored with no outputs and no execution counts, because a stored output is the thing that went stale and that carried a person's path.

`tests/scripts/test_examples.py` runs every `examples/*.ipynb`. It reads the file as JSON, hands the code cells to `run_cells`, and asks for no fault. It also asks that no cell holds an output, and that every import of `vfs` is from one of the five surface modules, `vfs`, `vfs.storage`, `vfs.mcp`, `vfs.embedding` and `vfs.rendering`. No notebook library is added: X6 names `nbclient`, which starts a kernel process to do what the runner does in this one. `documentation/reference/python-api/ranking.md` gains one sentence that links to the notebook in the repository.

[The plan on search](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md) gives a file system a `rebuild` of its own in its part 2. If that is on the tree when this part is built, section 2 calls `fs.rebuild`. If not, it calls the storage's, which stays public, and whichever lands second changes one line.

### 9. The sessions page moves out of the planned API, and the policies page is split

**`planned-api/sessions-and-turns.md` moves to `documentation/reference/sessions-and-turns.md`.** Everything on it is built but a session's jobs. The quotation at its top goes. The sentences on jobs, on a session's own policies and on "the full designs" go, with the last section, "Choices Made", whose facts the page states elsewhere. The one new sentence is a link to `jobs-and-interrupts.md` under "Further reading".

Its blocks become Python that runs. The first cell imports the names it needs. Each signature is written as a stub:

```python
async def rewind(
    *, before_turn, files=False, preview=False
) -> Rewind: ...
```

A new test, `tests/documentation/test_sessions_page.py`, reads each stub from the page and compares the names, the kinds and the defaults of its parameters with those of the method on `AsyncVirtualFileSystem` or `AsyncSession`. It asks that the stubs are exactly these seven: `session`, `sessions`, `remove_session`, `start_turn`, `turns`, `rewind` and `fork`. All seven agree today (EXECUTED, the moves probe). The cell on `session.audience` first makes the session it uses, with `audience=["ann", "bob"]` and an `actor`.

**`planned-api/policies-and-steps.md` is cut to what is unbuilt**: asking, through `interrupt`, `require_approval` and the ready policy `policies.review`; `step.parameters()` and `step.to_payload()`; and a session's own policies. None of these is on the tree (EXECUTED, the moves probe). It opens with the unbuilt line. Its section "Choices Still Open" goes, since a page is not where a choice is confirmed.

**What it says of built things moves to a new page, `documentation/reference/policies-and-steps.md`**: how a policy is written, `Decision`, how a file system is given its policies, the table of a step's attributes, the step classes, when a policy is asked, the refusals, the limits, and what a storage's author owes. Three numbers are corrected: there are 28 step classes, 17 of them under `Mutation`, and `VersionsStep` is one of the 11 that are not (EXECUTED). `python-api/policies.md` says 16 and is corrected to 17. The page's test is the runner; the list is held by `tests/documentation/test_policies_page.py`, which compares the page's table of classes with the step classes in `vfs.__all__`.

`planned-api/index.md` is rewritten to name what is left: jobs and interrupts, and the unbuilt half of policies. Its table of new names takes the form decision 5 gives, with two rows. The row of `jobs-and-interrupts.md` holds the names of today's row "Jobs" but the argument. A name that is on the tree by then is left out. The second plan of spec 3 exports several of them in its part 2, before the page leaves the folder in its part 5. Whichever of that part 2 and this part lands second takes the built names out of the row. The row of `policies-and-steps.md` holds `policies.review`, `step.parameters` and `step.to_payload`. The arguments `job_lifetime` and `policies`, the second for a session, are named in a sentence beneath. The row "Principals" is gone by then, since part 3 removes it. The links to the moved page are repointed: four in the glossary (lines 346, 393, 421 and 486) and one in `explanation/how-jobs-sessions-and-turns-fit-together.md` (line 89), which gains a link to each of the two built pages. `navigation.json` lists the two pages in the group that holds `/reference/access-levels`.

The content of the jobs page and of the interrupt guide is not written here. [The second plan of spec 3](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) owns both.

### 10. A page change starts one small workflow, and the same command runs on a laptop

A new file, `.github/workflows/pages.yml`, holds one job, `pages`. It starts on a push to `main` or `dev` and on a pull request, when one of these changes: `documentation/**`, `examples/**`, `README.md`, `conftest.py`, `scripts/docs.sh`, `scripts/docs_export.py`, `uv.lock`, or itself. `test_docs_export.py` tests the script, and a new release of a dependency can change what a page prints; `test.yml` starts on neither (READ). The job also starts on a change to `SECURITY.md` or `THREAT_MODEL.md`, because `tests/documentation/test_security_pages.py`, which part 9 writes, reads both and no workflow starts on them today. Part 6 adds `scripts/public_surface.py` to these paths, and to the set the test of this job pins. Its concurrency and its `contents: read` permission are those of `lint.yml`. Its steps are those of the test job on Python 3.13: check out, `uv`, the `wasm32-unknown-unknown` target, `uv sync --all-extras --group dev --group docs`, `uv run wasiverse download js`, and `scripts/docs.sh pages`.

`scripts/docs.sh` gains the subcommand `pages`, which needs no `bun`:

```bash
uv run pytest README.md -p no:cov -n 0
uv run pytest -m pages -p no:cov
```

`pages` is a new pytest marker, registered in `pyproject.toml`: "a test that reads a page, `README.md` or an example". It is put on:

- every test under `tests/documentation/`, by a `pytestmark` in each module;
- `test_examples.py`, `test_docs_site.py` and `test_docs_export.py` under `tests/scripts/`;
- the tests elsewhere that read a page: in `tests/lint/test_code_shape.py` the four that read `README.md` or `get-started.md` (lines 413, 526, 540 and 873), and the new `test_no_page_or_example_names_the_retired_answer`; in `tests/test_package.py`, `test_the_docs_import_the_etl_names_from_the_package`; in `tests/test_sync.py`, the two that decision 12 keeps; `test_authority_page_sql_queries_match_refused_ranges`; `tests/test_call_log_losses.py` whole, by a `pytestmark`, since 12 of its 16 tests run a query of the call log page through its helpers; `test_the_loggers_the_production_page_names_are_the_ones_that_write_a_query`; `test_the_names_the_page_lists_are_the_programs`; `test_each_first_line_of_the_page_names_a_word_of_its_program`; and `test_the_authority_page_query_finds_stored_unlawful_names` in `tests/support/grants_contract.py`.

A lint test holds the list by itself, and it holds each test and not each file. Nine of the files above hold many tests and only a few that read a page, so a rule for the file would pass a new test with no marker. The rule reads each module through `ast`:

- **A place of a page** is a string constant equal to `documentation` or `examples`, one that begins `documentation/` or `examples/`, or `"README.md"` joined directly to the name `REPO` or `ROOT`.
- **A test reads a page** when its own body holds such a place, or when a constant, a function or a fixture of its module that it names holds one, directly or through another of them. A parameter counts as a name, so a fixture is followed, and so does a method called on `self`.
- **Such a test must bear `pytest.mark.pages`**, by its own decorator or by the module's `pytestmark`.

The function, `page_tests_with_no_marker(source)`, stands in `tests/lint/shapes.py`, so that the lint test, which holds no place of a page itself, is not caught by its own rule. It is run over every Python file under `tests/`, `tests/support/` included. On the tree of today the rule finds 83 tests in 15 files, and each is in the list above (EXECUTED, the marker probe). A page reached through a helper that is imported from another file is not seen; no test does that today outside `tests/documentation/`, where every module is marked.

Three alternatives were weighed. Running the tests inside `scripts/docs.sh check`, which the source spec preferred, would build the Rust extension in a job that needs none of it today, on every change of the source, where `test.yml` runs the same tests already. A second job in `docs-site.yml` would do the same, because that workflow starts on `src/vfs/**`. Adding `documentation/**` to `test.yml` would run the whole suite over five versions of Python for a change of one word. A file of its own runs on what `test.yml` does not watch, and it edits no workflow that draft #152, part 11 or part 8 touches.

Nothing under `tests/lint` reads the documents of `agents/` (READ), so a change of those alone still runs nothing. That belongs with whatever moves the document rules of `context/` to `agents/`.

### 11. Each of the 30 pages of `docs/` is covered, moved or dropped

**Covered** means a page of `documentation/` already says it. **Moved** means its text goes to a page, corrected on the way. **Dropped** means it goes with no heir, for the reason given. "No text" means the file holds a heading and a comment.

| Page of `docs/` | End | Where, or why |
|---|---|---|
| `index.md` | covered | `overview.md`. The older headline goes with it |
| `contributing.md` | covered | `maintainers/how-we-work.md`, beside `CONTRIBUTING.md` at the root |
| `tutorials/getting-started.md` | covered | `tutorials/build-your-first-file-system.md`. The older file has no text |
| `how-to/index.md` | dropped | A list of links; the navigation is that list |
| `how-to/install.md` | moved | `get-started.md`: the platforms and the Alpine note |
| `how-to/add-a-backend.md` | dropped | No text. The protocols are on `reference/python-api/storage.md` |
| `how-to/bulk-load-as-the-system-actor.md` | moved | `how-to/load-a-folder-of-files.md`, under "Load into a File System That Is Closed to Everyone" |
| `how-to/expose-over-mcp.md` | covered | `how-to/expose-over-mcp.md` |
| `how-to/provision-postgres-search.md` | moved | `how-to/take-vfs-to-production.md`, at the start of Step 5 |
| `how-to/run-calls-as-a-principal.md` | moved | `reference/python-api/authority.md`: a section "For Several People at Once". The rest is covered by the access tutorial |
| `how-to/share-a-folder-with-grants.md` | covered | `reference/access-levels.md` and the access tutorial |
| `how-to/walk-the-edges-around-a-file.md` | moved | `how-to/walk-the-edges-around-a-file.md` |
| `reference/api.md` | covered | `reference/python-api/async-virtual-file-system.md` |
| `reference/authority.md` | covered | `reference/python-api/authority.md` |
| `reference/glob-patterns.md` | moved | `reference/glob-patterns.md` |
| `reference/glossary.md` | moved | `reference/access-levels.md`, for the directory that leads to a visible file. The other terms are explained by that page and by the docstrings on `reference/python-api/authority.md`, and `Session` and `Reserved name` by the new glossary |
| `reference/metadata-paths.md` | covered | `explanation/the-root-of-a-file-system.md`, "`/.vfs` Is the Storage Seam" |
| `reference/query-engine.md` | dropped | No text |
| `reference/session.md` | covered | `reference/python-api/sessions.md` and the page of decision 9 |
| `reference/sync.md` | moved | `reference/python-api/virtual-file-system.md`: a section "Threads and Loops". Its lists of verbs are covered by the page's own docstrings |
| `explanation/architecture.md` | dropped | No text |
| `explanation/filesystem-internals.md` | dropped | No text |
| `explanation/glob-language.md` | moved | `reference/glob-patterns.md`, as its last section, "Why the Language Is This Way" |
| `explanation/identity-is-a-value.md` | moved | `explanation/identity-is-a-value.md` |
| `explanation/open-in-process-loud-at-the-edge.md` | moved | `explanation/open-in-process-loud-at-the-edge.md` |
| `explanation/ownership-and-attribution.md` | moved | `explanation/ownership-and-attribution.md` |
| `explanation/the-namespace-is-the-interface.md` | covered | `overview.md`, "Everything is a File". The older page was never finished |
| `explanation/vfs-does-not-authenticate.md` | moved | `explanation/vfs-does-not-authenticate.md` |
| `explanation/why-database-backed.md` | covered | `explanation/why-vfs-stores-files-in-a-database.md`. The older file has no text |
| `explanation/why-mounts-expand-agent-capability.md` | dropped | An outline of two notes that argues nothing yet. Mounts are on `reference/python-api/mounts.md` |

That is 11 covered, 13 moved and 6 dropped. The four explanations are moved whole and not folded into one page, because each argues one choice that no page of `documentation/` argues, and part 9 links to one of them.

Every moved text is trued as it moves. It loses its opening comment, which the site refuses, its line of status, and every link into `context/`. It is written by [how we document](../../documentation/maintainers/how-we-document.md): in prose, with the first use of a glossary term linked. These corrections are known, and each was checked against the tree:

- **`glob-patterns.md`**: `[^0-9]` is a class that holds `^`, and only `[!0-9]` negates. Case is chosen by `case_mode`, one of `sensitive`, `insensitive` and `smart`, and both statements that glob has no such option go, in the reference and in the explanation. The bare `**` does not return `/` itself. The page holds one table of a pattern, a path and "matches" or "does not", and the test of decision 13 reads that table. The section on mounts says what a caller sees, that a pattern means the same in a mount as at the root, and leaves out how it is computed. The pages of `glob` and `grep` in [the shell reference](../../documentation/reference/shell.md) link to it.
- **`open-in-process-loud-at-the-edge.md`**: `serve()` does refuse to start on an open mount, unless it is given `allow_open=True`.
- **`ownership-and-attribution.md`**: a replaced version is kept with who wrote it, and `versions` lists it. The sentences that say nothing is recorded go.
- **`vfs-does-not-authenticate.md`**: the token edge is built, as `authority_from_token` and `PyJWTVerifier`. A credential for a connected MCP server is built, as `Credential` and a credential store. What is not built is a mount of a foreign system, and one sentence says so. The sections "The connect flow, as intended" and "The open question" go: they show a design under no marker, and their text stays in history.
- **`identity-is-a-value.md`**: the section "Why `sub` and not `name`" agrees with [part 3](part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md), which lands first and adds an optional display name beside `sub`.
- **`get-started.md`** says after its install lines: wheels are built for Linux with glibc on x86-64 and ARM, macOS on both, and Windows on x64, from Python 3.11; Alpine and other images built on musl cannot install vfs, so use a glibc image such as `python:3.13-slim`; elsewhere pip builds from source, which needs a C compiler and the network. It says nothing of a pin, a pre-release or a yanked release.
- **`take-vfs-to-production.md`** Step 5 begins with `CREATE EXTENSION IF NOT EXISTS vector;`, who may run it (a superuser, or the provider's role, `rds_superuser` or `cloudsqlsuperuser`), and `fs.install_extensions("/")` for a role that may.
- **`load-a-folder-of-files.md`** gains one cell: a generator of `Entry` values, each with an `owner_id`, written as the system. The owner each entry names is the owner that is stored (EXECUTED). It says that no other caller's `owner_id` is honoured. The sentence that part 2 writes in the older page to confirm the owner, with `rows[0].owner_id`, is the one the move carries.
- **`virtual-file-system.md`** "Threads and Loops" says: each file system has a thread of its own, `close()` ends it, a call on a closed one is refused, a call from its own thread is refused, and a call on a thread whose loop is running is served and warns once. It says too that, on Postgres through asyncpg, a storage belongs to the loop that first used it, so a program that uses both faces gives each a storage of its own. One storage written through the asynchronous face and then read through the plain one raises `RuntimeError` there, and a storage of its own is served (EXECUTED, the older-pages probe).
- **`access-levels.md`** says under "How a Caller's Level Is Decided": a directory where a named caller holds nothing is still listed, by path and kind alone, when something beneath it is visible to that caller, and a write into it is refused. With `/` at `none` and `read` granted at `/eng/specs`, `ls /` shows `/eng` so, and a write of `/eng/new.md` answers `vfs.permission_denied` (EXECUTED, the older-pages probe). The published pages say it only of mounts and of a connected server.
- **`walk-the-edges-around-a-file.md`** makes its own `fs`, imports `ErrorKind` from `vfs`, and is wrapped to 64 characters.

`navigation.json` gains six lines for moved pages: the edge guide after `/how-to/hand-one-search-to-the-next`, the glob page beside `/reference/shell`, and four explanations in the order identity, ownership, open in process, authentication. Decision 9 adds one page more and moves one, so the file lists 72 pages where it lists 65 today.

### 12. The older tree goes, and each of its readers is pointed at what replaced it

Deleted: `docs/`, `mkdocs.yml`, `.github/workflows/deploy-docs.yml`. The published copy of the older site stands until it is taken down in the repository's settings; the plan puts that step in part 11's release standard.

| Reader | What it becomes |
|---|---|
| `conftest.py` | `DOC_PATTERNS = ("README.md",)`. Its docstring speaks of the README alone, and says that the pages are run by `tests/documentation/test_page_fences.py` |
| `scripts/ci.sh:94`, `.github/workflows/test.yml:118` | `pytest README.md` in place of `pytest docs README.md`. The page tests are part of the suite that the same leg has just run, so they are not run a second time |
| `tests/test_package.py:105`, `:113` | The scan covers `README.md` and `documentation/`. The generator is looked for in `how-to/load-a-folder-of-files.md` |
| `tests/test_sync.py:1025` | `test_the_reference_page_is_in_the_nav` is deleted. The site's build refuses a page on no list, and `docs-app/tests/build.test.ts` holds that |
| `tests/test_sync.py:1052` | The roots name `documentation/` in place of `docs/` |
| `tests/test_sync.py:1143` | `HEADINGS` and `_first_heading_and_paragraph` are deleted. The test asks that `virtual-file-system.md` names `RuntimeWarning` once and that its first paragraph names `AsyncVirtualFileSystem`. Its assertions on the README stay |
| `tests/lint/test_code_shape.py:534-537` | The Alpine assertion reads `documentation/get-started.md`. The guide's pin and the navigation line go. The other assertions of that test are parts 10 and 11's |
| `tests/scripts/test_docs_site.py:118` | `docs`, `mkdocs.yml` and `.github/workflows/deploy-docs.yml` join the paths that must not exist |
| `context/standards/testing.md`, "The docs' examples are tests" | Rewritten for decisions 1 to 5 and 10 |
| `context/standards/landing.md:79` | `documentation/` in place of `docs/` |
| `context/standards/release.md:30`, `:45` | Line 30 loses its last clause, "and why the install guide (`docs/how-to/install.md`) explains it", since no page explains the specifier any more. Line 45 names `documentation/get-started.md`. The rest of the page is part 11's |
| `context/README.md:14` | The picture of the pipeline names `documentation/` in place of `docs/` |
| `context/standards/mutant-ledger.md:83` | The link becomes the words "the older glossary, in history" |
| `context/research/studies/2026-11-12-how-far-vfs-can-prove-it-does-what-it-says/03-seals-and-what-each-attests.md:9` | The link to `deploy-docs.yml` becomes a code span, since `test_links_resolve` refuses a link to a file that is gone. It is the one dead link that rule reports with the three paths gone (EXECUTED, the red probe). Line 115 names the file in a code span already and stays |
| `.claude/skills/test_suite/SKILL.md:59` | `pytest README.md`, and `scripts/docs.sh pages` for a page |
| `.gitignore:88-89`, `:172-173` | The entries for Sphinx and MkDocs go |
| `pyproject.toml:90` | The comment on Sybil says the README alone |
| `THREAT_MODEL.md`, when part 9 has landed first | Its one link to the page on authentication names `documentation/explanation/vfs-does-not-authenticate.md` |
| `AGENTS.md` | `scripts/docs.sh pages` joins the commands. The rule on a branch that touches `documentation/` names it beside `scripts/docs.sh check` |

`tests/ranking/corpora.py` and its fixtures name `docs/` as a frozen snapshot of 2026 and stay. [The roadmap](../../context/standards/roadmap.md) is a record, and part 10 writes its note.

The module docstring of `src/vfs/storage/protocol.py` still says "Chained rows are filtered by the router without reaching storage at all" (line 59, READ). No verb takes rows. The sentence is deleted, wherever part 4 has left it.

### 13. Three small tests hold what would otherwise drift

- **The glob page is true.** `tests/documentation/test_glob_page.py` reads the page's one table, makes a file system that holds the row's path, and asks `glob` for the row's pattern. A second table lists the refused patterns, and each answers `vfs.invalid`. The probe did both for the older page.
- **No page or example uses a retired name.** A test in `tests/lint/test_code_shape.py` refuses `Observation` as a word, `.observations`, `observations=` and `-> Result` under `documentation/` and `examples/`. The pages are clean today, and both notebooks are not (EXECUTED, by search).
- **No page imports a storage or an entry from a submodule.** `SUBMODULE_IMPORT` of `tests/test_package.py` now reads the published pages. The import from `vfs.skills` in `how-to/give-an-agent-skills.md` is not one it refuses, and part 6 decides it.

## Cost

No path of a verb is touched, no statement is added, and no format changes. The multipliers of the reference deployment do not apply.

- **The suite** gains about 35 tests of a page each, over in-memory and local SQLite storages, and one of a notebook. They run in the parallel tier. The older step loses `docs/`.
- **A pull request that changes a page** gains one job on one Python version. It builds the extension once, which is its largest cost (INFERRED).
- **A pull request that changes code** pays nothing new, unless it changes `uv.lock`, `scripts/docs_export.py` or `scripts/docs.sh`, which start the same one job.
- **The lint on the marker** parses each Python file under `tests/` once a run.

## Left as it is

- **Sybil runs the README.** Its block for `README.md` gives the page an `fs` and a `storage`, and the README's lines are wider than a page's. One runner for both is a tidy change that part 10, which owns the README, could make or not.
- **The comment `<!-- skip: next -->`** is still read by `fences` and by Sybil, for the README and for the SQL blocks of `run_page`. No page of `documentation/` may hold it, by the test on HTML.
- **`docs-site.yml`** and `scripts/docs.sh check` do what they did.
- **Bash blocks** are not run. There are 32, and most install a package or start a server.
- **The rules of width and of HTML** keep their tests.

## Tests

Each new test is written first and seen failing. All assert states and counts, never a time.

**`tests/test_pages_support.py`**, the runner and the reader:

- `test_a_cell_shows_its_last_expression_after_what_it_printed`: `print("a")` then `1 + 1` shows `a` and `2`; an assignment shows nothing; `None` shows nothing. Fails today, since only `print(` is compared.
- `test_an_awaited_last_line_is_shown_as_its_value`.
- `test_a_stated_output_is_compared_only_when_nothing_stands_between`: the same wrong `text` block is one fault directly after its cell and none after a sentence.
- `test_trailing_newlines_and_times_do_not_count`: two outputs that differ in a time agree; two that differ in a digit of a count do not.
- `test_a_need_line_is_read_and_an_unknown_need_is_a_fault`: each of the four needs is read; a fifth is a fault; a marked block that does not compile is a fault; a plain quotation above a `python` block, and a need line above a `bash` block, are prose.
- `test_run_python_fences_shares_namespace_and_reports_errors` changes: its line of 70 characters is no longer the runner's fault to report. The `run_page` tests keep theirs.

**`tests/documentation/test_page_fences.py`**:

- `test_every_python_fence_of_the_page_runs`, over every page with a Python block that is not unbuilt. Seen failing before the pages are corrected on 14 of them: the ten with a wrong output or a cell that raises, and four more that only take a name for granted (counted from the cells probe).
- `test_a_page_with_a_python_block_is_found_by_its_place`: a page written to a temporary tree is among the parameters the finder returns, so an empty search cannot pass.
- `test_an_unbuilt_design_stands_on_a_page_of_its_own`: no such quotation after the first `##`, and each marked page outside `planned-api/` imports a name `vfs` lacks. Fails today on Step 7 of the session guide.
- `test_no_name_of_the_planned_index_is_built`: the rule of decision 5 on the table of `planned-api/index.md`. Seen failing on the table of today, which lists `Turn`, `Rewind` and `Decision`.
- The three existing tests that read `expose-over-mcp.md`, and the test on HTML, stay. `test_the_file_system_the_page_serves_runs_a_line` keeps handing `alice` to the runner.

**`tests/documentation/`**, new: `test_sessions_page.py::test_each_signature_of_the_page_is_the_methods`, which counts its seven stubs, `test_policies_page.py::test_the_page_lists_every_step_class_on_its_side`, `test_glob_page.py::test_every_row_of_the_page_matches_as_it_says` and `::test_every_refused_pattern_is_refused`.

**`tests/scripts/test_examples.py`**, new: `test_every_example_runs` with one notebook or more found, `test_no_example_stores_an_output`, `test_an_example_imports_only_the_public_modules`.

**`tests/scripts/test_docs_site.py`**: `test_a_page_change_runs_the_page_tests` pins the paths of `pages.yml` as a set, its permission, and the step `scripts/docs.sh pages`, and asks that the two commands stand under that subcommand. `test_mkdocs_no_longer_builds_the_new_pages` gains the three paths.

**`tests/lint/test_code_shape.py`**: `test_every_test_that_reads_a_page_is_marked`, and `test_the_marker_rule_catches_the_one_test_that_lacks_it`, whose probe string is a module of three tests: two read a page, one through a constant of the module and one through a function, only the first is marked, and the second alone is caught. The probe string is one constant, so it is no place of a page. `test_no_page_or_example_names_the_retired_answer` stands beside them.

**Changed because the tree goes**: the four of decision 12 in `tests/test_package.py` and `tests/test_sync.py`, and `test_the_readme_tells_the_truth_after_the_yank`. `tests/test_doc_examples_harness.py` loads the root `conftest.py` and gives it pages of its own, so it stays green.

**Shown by hand once, on the pull request**: a commit that changes one word of `reference/glossary.md` starts `pages` and `docs-site`, and not `test`.

The build runs the files above, `tests/lint`, `scripts/docs.sh pages` and `scripts/docs.sh check`; the last is where a dead link or an unlisted page goes red.

## Scope

**In.** `documentation/**` as decisions 5 to 9 and 11 name it, `navigation.json` included. `examples/`. `docs/`, `mkdocs.yml` and `.github/workflows/deploy-docs.yml`, deleted. `.github/workflows/pages.yml`, new, and the one docs line of `test.yml`. `scripts/docs.sh`, and the one docs step of `scripts/ci.sh`. `conftest.py`, `tests/support/pages.py`, `tests/documentation/`, `tests/scripts/test_examples.py` and `test_docs_site.py`, the marker `pages` where it is put, and the tests of decision 12. `pyproject.toml`, for the marker and a comment. `context/README.md`, `context/standards/testing.md`, `landing.md`, `release.md` and `mutant-ledger.md`, and the one study under `context/research/`, each at the lines decision 12 names. `tests/lint/shapes.py`. `.claude/skills/test_suite/SKILL.md`, `.gitignore`, and three lines of `AGENTS.md`. One sentence of a docstring in `src/vfs/storage/protocol.py`.

**Out.**

| Left out | Where it belongs |
|---|---|
| The text of the pages on jobs and interrupts, and the interrupt guide | The second plan of spec 3 |
| `README.md`, `CONTRIBUTING.md`, the roadmap's note, and the audiences in `AGENTS.md` | Part 10 |
| The install lines, `publish.yml`, `test-dialects.yml`, and taking the older site down | Part 11 |
| Docstrings that the site shows | Part 8 |
| Whether `Skill` is exported from `vfs` | Part 6 |
| A display hook on an answer | A spec of its own, after 0.1.0. It is additive |
| A cell run in a real Jupyter kernel | Not planned. `repr` agrees with IPython on all but one cell |
| Publishing the new site | [The placeholder spec](../../context/specifications/active/2026-11-14-a-release-or-a-manual-run-deploys-the-docs-from-this-repository-to-docs-vfs-dev.md) |

## What the docs must say

[How we document](../../documentation/maintainers/how-we-document.md) gains a section, "Code on a Page", of seven sentences: every Python block runs, in order, as one notebook; a page makes the names it uses; a page closes what it opens, but for a file system, which the test closes; a `text` block directly after a cell is its output and is compared; output that varies has a sentence before it that says so; the need line and its four needs; the unbuilt line and where it may stand. `scripts/docs.sh pages` runs all of it.

## Earlier decisions this reverses

- The plan's first sentence on the docs step of `scripts/ci.sh` and of `test.yml`, that it runs the page tests. The suite of the same leg has just run them, so the step runs `README.md` alone, and the plan has said so since 2026-12-25.
- X6's fourth criterion, a notebook run by `nbclient`. The repository's runner does it.
- X5's criterion on a test that every extra is on the install page, dropped on 2026-11-20 and still in the roadmap's text. It is not built here.
- X5's and X6's places under `docs/`. Every page they name is under `documentation/`.
- The choice of the source spec that `scripts/docs.sh check` run the page tests. Decision 10 gives them a subcommand and a workflow of their own.
- The rule of `context/standards/testing.md` that a block no test runs is marked by a comment. On a page the mark is a line the reader sees.

## Not checked

- No page was corrected and no page test was run in its new form. The cells probe runs each cell as decision 2 does, but it is a script and not the test.
- The cells were run on the Python of this checkout. Part of the suite runs on 3.11 to 3.15, and no cell was run on the others.
- That each moved explanation is true sentence by sentence. The corrections above are those found by reading; the build reads each page again against the tree.
- `scripts/docs.sh check` was not run, so whether the new pages build is not known.
- That a keyword argument named beside the table of the planned index is still unbuilt. No test reads the prose.
- The two workflows were read and not run. That `pages.yml` starts on a page alone is shown on the pull request.
- Whether the four explanations use terms the glossary lacks. A missing term is added by the build, in its own place.
- Whether draft #152 moves the line of `test.yml` this part edits. Whichever lands second carries one line over.
- That a notebook shows the warning of decision 7 was read from a test that runs a call under a running loop, and not seen in Jupyter.

## Choices to confirm

Each gives both sides, the side taken and the reason. Merging confirms them.

1. **`print` on the pages, or a display hook on every answer.** Taken: `print`. A hook can be added later and not taken away.
2. **A notebook with no stored outputs, or one regenerated by a run.** Taken: none stored. A viewer on the web shows code with no results, and nothing goes stale.
3. **A workflow of its own, or the page tests inside `scripts/docs.sh check`.** Taken: its own, with a subcommand. A person who changes a page then runs two commands.
4. **The four explanations moved, or dropped with the older tree.** Taken: moved. A page is deleted later in one line, and an argument that was dropped is seldom written again.
5. **The sessions page writes signatures as stubs a test compares, or as calls no test reads.** Taken: stubs.
6. **The designed connect flow for foreign systems is left out of the moved page, or kept under `planned-api/`.** Taken: left out. No spec plans it for 0.1.0.

## One line

Every Python block on the site runs as a notebook would and is held to what the page shows, one line the reader sees names the few that cannot, a page change starts those tests, and the older docs tree is gone with an end stated for each of its 30 pages.
