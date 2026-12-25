# Spec review: the surface is written down, the docs run and the release is cut, the plan

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec; a plan gets this one round, so every finding carries its text. It read [the plan](../plan.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `4c914a86e599`), its three saved probe outputs, [the plan of record](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) with section 10 of [the folding page](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md) and the lines on this spec in the stories page and the check, stories K9, X3 to X7, D1, D6, R2 and R4 to R9 of [the roadmap](../../../context/standards/roadmap.md), the sources of parts 2 to 5, 7, 8 and 10 at the places that bear on a seam, [the release standard](../../../context/standards/release.md), and the tree. Six questions came with it, and no summary, answer or expected verdict. Probes run: the plan's probe of what each source finds, again, with the same result line for line; the names in `vfs.__all__` and the `__all__` of twelve modules; the first lines of every spec and plan under `agents/`; PyPI's record of the three 0.0.x releases; and a search for every reader of `docs/`. The probe of the pages was read and not run again, and no Postgres or GitHub fact was checked. The box was 45 minutes and every step was finished inside it.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Is every source placed in exactly one part, or left out with a reason?** The sixteen directories are: eleven in a part, four left out with a reason, one superseded (READ). Of the stories, R6 is in two parts with no line between them, and R5 and R7 have criteria that no part and no row of "What is left out" takes (M4). Two later drafts on tests are not named (L5).
2. **Is anything called unbuilt already on `dev`, or the reverse?** No feature is. The probe reproduces. One fact about a name is wrong: `Op` is in `vfs.__all__` (M1). One count is far too low: the specs that say "not built" of built work (M6).
3. **Is each part one pull request that leaves the tree green?** Not as written. Part 10 is "two pull requests" and part 11 is "two steps", by the plan's own words (M3). Part 7 reddens the gate and two test files unless it owns three more things (M5).
4. **Is any seam undecided?** Three are. Whether the documented tables are the surface (H1), who refuses an unknown keyword on `Entry` (M2), and who edits the one lint test that three parts break (M5).
5. **Is any choice taken on a side that cannot be reversed?** None of the twelve is. Choices 7, 8 and 12 hold a build back though the side taken is reversible (M3). Choice 3 must be read with H1.
6. **Are there more parts than the work needs?** No. Parts 2 to 5 could be fewer, but each has its own files and its own reversal, and no cut is asked for. No part needs to be added either.

## Decisions, one line each

- The cut into eleven: holds, once 10 and 11 are each one pull request (M3).
- The landing order 4, 5, 2, 3, then 7, 9, 8, then 6, 10, 11: holds. Moving whole methods first is right, and the surface page after the names it lists is right.
- Ownership table: holds but for `Entry`'s keywords (M2), the three names of `vfs.ops` (M1) and the readers of `docs/` (M5).
- Groups and families: hold. The table places all 28 ops once each (READ, `src/vfs/ops.py`), and `chmod`, `versions`, `accept_body` and `exec` sit where their specs or the tree put them.
- What counts as the surface: does not hold (H1).
- Sides taken on what the sources left, parts 2, 3, 5, 6, 8 and 9: hold, each with a reason. The display name's places depart from a ruling and say so for `whoami` alone (L2).
- Part 7's removal of `docs/`: the reason given covers one page of thirty (M5).
- Part 11's proof before the upload, on the same bytes: holds, and it makes a tag that publishes nothing more likely (L4).
- Choices 1, 2, 4, 5, 6, 9, 10 and 11: hold. Leaving `tree` out of the minimum is the reversible side, since a storage that has it still serves it.
- Choice 3: holds beside the tables' own promise, which is that a column may be added. Under this choice that happens in a minor release.
- Choices 7, 8 and 12: the sides hold, the waiting does not (M3).
- Rulings cited: the promise, the display name, `exec`, ruling 74, two engines and the front are where the table says (READ, for the first two and the front; the others by their quoted text in the sources).

## Acceptance criteria, countable as written

A plan has none of its own. Each row of "What is true when it is done" can be pinned by a test or a file, with two exceptions, both closed below: part 10's "the old specs' first paragraphs agree" has no count to meet (M6), and part 11's row describes an event as well as a change (M3).

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: eleven pages, nine of them one pull request each as written; parts 10 and 11 are not (M3).
- Dependencies: spec 3's second part is named, and its plan agrees that the display name is this spec's. Draft pull request 152 is named with a rule for either order. Spec 9's ownership of the schema's life across versions is not named (H1's text names it).

## Scale and the production posture

- The arithmetic holds. The owner is a column of a row already read, on both engines, and adds no statement (READ, the source's own run of it). Making a tuple of 10,000 paths is one pass before the chunked builders.
- A `read` of a bytes file by default carries its body. The plan names the mean size and the served bound. In process a batch of paths multiplies it, and a text read already does the same, so no new shape is made (INFERRED).
- No lock, table, index or stored column is added. No read waits on a writer.

## Constitution and AGENTS.md checks

- Primitives: Entry gains a reported field, Mount a smaller minimum; no sixth is added.
- No numpy, no designed cap, no clock in a test. The benchmark of R9 is a memo, which is where a clock belongs.
- Names removed with no alias are allowed before the first release.

## Premortem

1. The versioning page of 0.1.0 says that tables are not covered, an operator's dashboard breaks at 0.2.0 on a renamed column, and three reference pages still promise it cannot. H1.
2. 0.1.0 is tagged with no security audit, because the parts were followed and none of them says it is owed. M7.
3. Two writers read "part 5 handles every other unknown keyword". One forbids them on `Entry`; the other carries over its source's test that they are ignored. The second pull request is red. M2.

## Findings, most severe first

**H1. The surface leaves out "the tables of the database", and three published pages promise those tables from the first release** (What counts as the surface). [The call log](../../../documentation/reference/call-log.md) says at line 493: "From the first release, no column of `vfs_calls`, `vfs_call_claims`, `vfs_call_subjects`, `vfs_call_writers`, or `vfs_call_losses` will be renamed, removed, or changed in meaning; new columns may be added." `documentation/reference/rights-history.md:240` and `documentation/reference/trash-history.md:200` say the same of five more tables (READ). They were built by spec 2, whose promise is a documented table an operator reads with plain SQL. K9 criterion 4 and the release standard also put `SCHEMA_FORMAT_VERSION` in the frozen list (`context/standards/roadmap.md:220`, `context/standards/release.md:18`). The plan contradicts all of these and names none of them as reversed. Consequence if built: parts 6 and 8 publish a rule that says the opposite of the pages beside it, and the promise is withdrawn with nobody deciding to. Fix text, in place of "Out: every other module, whatever its own `__all__` says, `vfs.mcp_servers` included; the wording of messages; the tables of the database.":

> In as well: the ten tables that the call log, rights history and trash history pages document, by table and column name, with the promise those pages already make, that no column is renamed, removed or changed in meaning and that columns may be added; and the value of `SCHEMA_FORMAT_VERSION`, printed on the page as a fact of the release. Under choice 3 a column is added in a minor release and not in a patch. The generated page lists the ten tables and links their pages, whose columns `tests/documentation/test_record_pages.py` already holds to the code. Out: every other module, whatever its own `__all__` says, `vfs.mcp_servers` included; the wording of messages; every other table of the database, `vfs_entries` included, which is read through the verbs. What a host does when the format changes, the direction of a mismatch and any migration are spec 9's, and `versioning.md` links to its page and restates none of it.

**M1. `Op` is in `vfs.__all__`, and the plan says it is not** (What each part owns, the row of `Op`, `OP_GROUPS`, `SURFACE_ORDER`). EXECUTED: `"Op" in vfs.__all__` is true, and `documentation/reference/python-api/operations.md:14` draws `vfs.Op`. "The three names stay in `vfs.ops`, outside `vfs.__all__`" therefore tells part 4 to take a public name away and part 6 not to list it. The source's three names are `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER` (READ, its decision 4). Closes with this text for the row's third cell:

> The tables below. `Op` stays in `vfs.__all__`, where it is today. The three new names, `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER`, are in `vfs.ops` and outside `vfs.__all__`, so they are not the surface.

and the row's first cell begins "`Op`, `OpGroup`, `OP_GROUPS`, `SURFACE_ORDER`".

**M2. No page says what happens to an unknown keyword on `Entry`** (What each part owns; What each part rules). The table gives part 2 the key `entry_id` and gives part 5 "every other unknown keyword". Part 5's own row speaks of "a row or an answer", which an `Entry` is not. Its source covers rows and answers alone, and part 2's source decides that every other key on an `Entry` "keeps today's treatment" and pins it with `test_every_other_unknown_key_is_still_ignored` (READ, decision 11 and its tests). Part 5 also lands before part 2. Under choice 2, a key that is dropped in silence at 0.1.0 cannot be refused in a patch, while a refusal can be loosened, so refusing is the reversible side. Closes with this text for the `entry_id` row, thing, owner and assumption in turn:

> `Entry`'s and `Edge`'s refusal of a keyword they do not have, `entry_id` among them | 5 | A `pydantic.ValidationError`, which is a `ValueError`, that names the key, when the object is built in code or validated from a mapping. Part 5 lands first and this is one rule for every model a caller builds. Part 2 adds no check of its own: it adds the test that `entry_id` is refused and that no row, entry or refusal shows one. The source's test that other keys are ignored is not carried over.

and part 5's row "Keywords a row or an answer does not have" begins "Building a row, an answer, an `Entry` or an `Edge` in code raises".

**M3. Parts 10 and 11 are not one pull request each, and three choices hold a build that need not wait** (The order; choices 7, 8 and 12). Part 10 is "written as two pull requests", and part 11 lands "in two steps", the second being the release. The template asks a part to be one pull request and lets a build wait only where a choice has no reversible side; choices 7 and 8 say themselves that they are cheap to undo. For choice 8 the ruling is on record: the plan's own table cites 2026-12-08 for four audiences, and a person merges the pull request in any case. The release is an act of a person on a merged tree and not a part's change. Closes with these texts. For the bullet on 10:

> **10 lands after 6**, whose versioning rule the README quotes. It is one pull request. It carries choices 7 and 8 on the sides taken, and its description names both, so that they are seen before a person merges it.

For the bullet on 11:

> **11 lands last, as one pull request**: the wheel legs, the dispatch that takes a version, the engines page, the release standard, `CHANGELOG.md`, the README's engine table and install lines, and the lint tests that pin them. The release is not part of it. It is the list of steps in the release standard, taken by a person after the other nine specs and parts 2 to 10 have landed: the audit, the green dispatch, the commit that sets the version and the classifier, the tag, the run against the index, and the benchmark memo of R9 with its line in the README, which is a pull request of documents after the tag. Part 11 writes that list and the script the benchmark runs, and its acceptance ends there.

In choices 7 and 8 the sentence "The build of this change waits for the ruling" (and in 8 its clause) becomes "Part 10 builds this side; merging it confirms it." In choice 12 "so it is confirmed before part 9 lands" becomes "Part 9 writes seven days; merging it confirms it."

**M4. R6 is in two parts with no line between them, and criteria of R5, R7 and R6 are in none** (The parts). Part 7 and part 10 both list R6 whole. R5 has seven criteria and R7 six; the plan speaks to about three of the first and one of the second. Two writers would each take or each skip R6's criterion 2, and R7's criteria 1 to 5 would be found open by the next reader of the roadmap. Closes with this table under "The parts", and "R6" in part 7's row becoming "R6 criterion 1", in part 10's "R6 criteria 2, 4 and 5", and "R7" becoming "R7 criterion 6":

> | Story | Criterion | Where it goes |
> |---|---|---|
> | R5 | 1, 5 | Part 6 |
> | R5 | 2 | Answered by the kernel rulings of 2026-11-15; no work |
> | R5 | 3 | Dropped: with no beta there is no tag to give; the folding page says which specs follow 0.1.0 |
> | R5 | 4 | The freeze call is dropped by the ruling of 2026-12-08; the classifier is part 11's |
> | R5 | 6 | Left out, with the constitution |
> | R5 | 7 | Part 10 |
> | R6 | 1 | Part 7, as the removal of `mkdocs.yml`; `SECURITY.md` and `THREAT_MODEL.md` are part 9's |
> | R6 | 2 | Part 10, but for the release standard, which is part 11's, and `conftest.py`, which is part 7's |
> | R6 | 3 | Built |
> | R6 | 4, 5 | Part 10, in the README; `docs/index.md` goes with part 7 and the mission is left out |
> | R7 | 1 to 5 | Left out: `context/` is the earlier layout and takes no new work, and its decision records and open-questions pages are retired |
> | R7 | 6 | Part 10, as four audiences |

**M5. Removing `docs/` breaks the gate and drops pages nobody weighed** (What each part owns, the removal row; part 7). `scripts/ci.sh:94` runs `pytest docs README.md`, so the local gate fails when the folder is gone. `tests/test_package.py:113` and `tests/test_sync.py:1027` read pages of `docs/` and `mkdocs.yml`; they are not lint tests, which is all the row names. `tests/lint/test_code_shape.py:526`, one test, pins the install guide (part 7's), the yanked release (part 10's) and the README's install line (part 11's) (READ). The plan keeps one page, `install.md`. Pages with no counterpart in the new tree go with the rest: EXECUTED, no page under `documentation/` holds "globstar", "character class" or "does not authenticate", which `docs/reference/glob-patterns.md` (173 lines) and `docs/explanation/vfs-does-not-authenticate.md` explain. The outcome is that a host developer can trust the pages, and the pattern language of `glob` would then be on none. Closes with this text for the row, thing and assumption in turn:

> Removal of `docs/`, `mkdocs.yml` and `deploy-docs.yml`, with every reader of them: `scripts/ci.sh`'s docs step, `conftest.py`'s patterns, `tests/test_package.py`, `tests/test_sync.py` and the lint tests | Part 7's spec lists all 30 pages in a table with one of three words each: covered, by a named page of `documentation/`; moved, to a named page; or dropped, with the reason. The platforms and the Alpine note move to `documentation/get-started.md`, and the pattern language moves to `documentation/reference/`. The step of `scripts/ci.sh` runs `README.md` and the page tests in its place. Of `test_the_readme_tells_the_truth_after_the_yank`, part 7 removes the lines on the guide and the nav, part 10 the line on the yanked release, and part 11 the two on the install line; the last to land renames it.

**M6. "Twelve directories recorded as built still open by saying nothing is built" counts one page's list of 2026-12-08 and not the tree** (Standing pages; part 10). The probe asks only the 66 directories that the inventory of 2026-12-08 calls built. EXECUTED: 116 more that the inventory calls unbuilt say so in their first six lines, and so do 47 specs and 6 plans made since. Specs 1 to 8 were mostly built after that day, by pull requests 125 to 151, so many of these are now false. Three of them, checked: [the version listing](../../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md) says "nothing of this unit is built", and `SupportsHistory.versions` is at `src/vfs/storage/protocol.py:228`; [the `cli` tool](../../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md) says its handler is "unbuilt", and it is `src/vfs/mcp/line_tool.py`; and [the plan of spec 2](../../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md) says "nothing is built", and its tables are documented. Its eight parts say the same, in files the probe does not open. A part 10 written from the twelve would leave most of the false heads standing. Closes with this text in place of the sentence:

> Of the 66 directories the inventory of 2026-12-08 calls built, twelve still open by saying nothing is built (EXECUTED). That is a floor: pull requests 125 to 151 built many more, and their specs, plans and parts were not swept. Part 10 makes the whole list before it edits, from the files each of those pull requests names, with a probe that opens every `spec.md`, `plan.md` and `part-*.md`. It adds one dated sentence at the head of each that is built, naming the pull request, and changes no other line.

**M7. The release is planned with no security audit, which the release standard requires** (The order; part 11). `context/standards/release.md`, step 3, has every release run a full audit whose file must say "Clears the release" before the version is raised, and says that every critical or high finding is fixed first (READ). The plan rewrites that standard, lists what the release waits on, and names no audit; the word is not in it. An audit can send work back, so it is an edge of the order and not a detail. Closes with this text, added after the bullet on 11:

> **The full security audit of the release standard stays, and it is the first step of the release.** It is run on the tree with every part landed, its record is made as the standard says, and a confirmed finding at critical or high is fixed before the version is set. Part 11 keeps that step when it rewrites the standard. Part 9's threat model is an input of the audit and does not take its place.

**L1. The count of sources left out is wrong** (The parts, the sentence under the table). It says three besides the superseded one; "What is left out" holds four: the golden tables, the conformance split, clippy, and the side files (READ). Fix text: "Four sources in the folding page's list get no part besides the superseded one: they are under 'What is left out'."

**L2. Choice 6 names one of the places that depart from the ruling** (Choices to confirm, 6). The ruling of 2026-12-12 says a reply prints the name wherever it says who a principal is. The plan prints the id in `whoami`, and also in the owner column of `ls -l`, in `stat -c %U` and in a list of grants. Fix text, added to choice 6: "The same side is taken for the owner column of `ls -l`, for `stat -c %U` and for a listed grant: each is read back by programs, and no table keeps a name to print there."

**L3. Who makes spec 3's sentences print a name is stated two ways** (What each part owns, `printed_name`). The plan says that spec 3's second part uses the function; that spec's plan says it prints the id until this work lands. Fix text: "Whichever of part 3 and spec 3's second part lands second makes the call in the sentences of spec 3."

**L4. A wheel leg that fails after the tag spends the number** (What each part rules, where the wheel is proven). The legs run between the build and the upload of a published release, and the standard forbids making a release again under the same tag. Fix text, added to that row: "The same job runs on a dispatch, and the release standard asks for a green dispatch of the very commit that will be tagged, so that the run on the tag repeats a result and does not find one."

**L5. Two later drafts about tests are not placed** (What is left out). Neither changes a name or an answer. They are [the vector page tests](../../2026-12-19-the-vector-page-tests-pass-under-coverage-of-one-module/spec.md) and [the close out of budget](../../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md). Fix text, a row whose third cell links both: "Two tests that fail for a reason outside the code | They change nothing for a user | Each has its own spec. Part 11 runs the second on five legs, so it is built before the release if it fails there."

**L6. `documentation/navigation.json` has no owner, and five parts add a page** (What each part owns). Parts 6, 8, 9 and 11 each add pages and part 7 moves some. Fix text, a row: "`documentation/navigation.json` | 7 | The part that adds a page adds its one line, under the section that exists; no part but 7 moves a section."

## Checked and found clean

- Every link of the plan resolves but the ten to parts not yet written (EXECUTED).
- The state of names, rows, arguments and answers under "What the tree holds" reproduces from the saved probe (EXECUTED). `sub` is read in 37 lines of `src/vfs` (EXECUTED).
- The workflows' triggers, `publish.yml` with no test, `conftest.py`'s patterns and the README's three false statements are as stated (READ); 0.0.20 to 0.0.22 are not yanked (EXECUTED, PyPI).
- One import on the pages reaches outside the five modules, from `vfs.skills`, as stated (EXECUTED).
- The page counts are the saved output's (READ).
- "Found with no spec" of the plan of record: each of the six items given to spec 10 has a part.
- No linted document links into `docs/`, so its removal breaks no link test (EXECUTED).
- A note with no rank. The surface says nothing of the shell's own programs and their options; part 6 can say in one line that `documentation/reference/shell.md` is their page.

## Disposition

2026-12-25, after round 1. Every finding was checked against the tree at `0b0dbfda` and every one is taken. Two probes were added: [who passes an entry a key it lacks](../probes/part-1/part_1_who_passes_an_entry_a_key_it_lacks_output.md) and [which heads say unbuilt](../probes/part-1/part_1_which_heads_say_unbuilt_output.md).

**H1**: taken in "What counts as the surface", "What the tree holds on dev" and new choice 14: the ten tables and the value of the format number are in the surface. Two departures from the fix text. The generated page lists the column names and not the tables alone, because the page test compares a page with its table and would pass a column renamed in both. One sentence says that a printed query that joins another table, such as `vfs_entries`, is an example of its release, because four published pages print such queries.

**M1**: taken in the row of `Op` under "What each part owns", with the text given, and stated as EXECUTED under "What the tree holds on dev".

**M2**: taken in the row on `Entry` and `Edge`, in the row on keywords, in part 5's row of "The parts", in "Earlier decisions this work reverses" and in new choice 13. One departure: a key that names a computed property is still taken and dropped, because an entry's own dump holds `parent_dir` and a plain refusal would refuse that dump (EXECUTED).

**M3**: taken in "The order, and what waits on what", in part 11's row, in the row on `pyproject.toml` and in choices 7, 8 and 12: parts 10 and 11 are one pull request each, and the release is a list of steps and no part. Two departures: the steps also set the committed format number that spec 9's part 4 leaves to the release, and the benchmark's page is `documentation/reference/benchmarks.md`, because `context/` takes no new work.

**M4**: taken as the table of criteria under "The parts", with the rows of parts 7 and 10 narrowed as asked. Part 6's row still names R5, and the table says which criteria. The table states that `tests/conftest.py`, which the story names, is part 10's and that the root `conftest.py` is part 7's.

**M5**: taken in the removal row, a row for the one lint test, and the list of readers under "What the tree holds on dev". Five readers the finding does not name were found and are listed: `.github/workflows/test.yml:118`, two more places in `tests/test_sync.py`, `context/standards/testing.md:86` and the test skill. One departure: part 7 points the Alpine line of the test at `documentation/get-started.md` and does not remove it. The page on authentication is fixed as moved, to `documentation/explanation/`.

**M6**: taken under "What the tree holds on dev", with the floor said to be one, and as a rule for part 10. The new probe counts by a wider pattern and opens parts too: 235 of 385 files, 77 of them written after the fold. The rule adds that each named file is marked built, built in part or not built, since many of the 235 are true.

**M7**: taken as step 1 of "The steps of the release", kept by part 11 when it rewrites the standard.

**L1**: taken as written, under the table of parts.

**L2**: taken as written, in choice 6.

**L3**: taken as written, in the row on `printed_name`.

**L4**: taken as written, in the row on where the wheel is proven, and as step 3 of the release.

**L5**: taken as a row of "What is left out, and where it goes".

**L6**: taken as written, as a row of "What each part owns".

## Verdict

Not yet: H1, M1, M2, M3, M4, M5, M6 and M7. The cut, the order, the families and the sides taken are sound, and each finding closes with the text it carries, with no redesign. On the draft whose SHA-256 begins `4c914a86e599`.
