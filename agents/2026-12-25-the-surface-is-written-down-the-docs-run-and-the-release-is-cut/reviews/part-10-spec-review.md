# Spec review: the README, the standing pages and the old specs say what is ruled and built

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 10](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md) whole, as an uncommitted draft over `0b0dbfda` whose SHA-256 begins `18446d62e28b`; [the plan](../plan.md) whole; parts [4](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md), [5](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md), [6](../part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md), [7](../part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md), [9](../part-9-a-threat-model-and-a-disclosure-policy-exist-and-no-log-record-holds-a-secret.md) and [11](../part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) at the decisions that meet it; the sources it folds; `README.md`, `CONTRIBUTING.md` and the standards at the cited lines; and the saved output of its probes. Six questions came with it, and no summary, answer or expected verdict. The box was 45 minutes and every step was reached inside it. Not reached: the 181 files outside the first sort, and the 43 rows marked "built" beyond the pages that list them.

Four throwaway probes were run on SQLite in memory. The first handed 22 bad arguments to the verbs and to `add_mount`: one pattern raised out of `grep`. The second put the sentence of decision 18 on a copy of each of the 407 pages and classified it with the spec's closing check: the check does not see the sentence. The third ran a stored WebAssembly module through `exec`: 126, "cannot execute binary file". The fourth printed `ALL_OPS` less `AGENT_OPS`: five verbs. The first sort was run again and its counts are as saved. For each of the 32 rows marked "through", every place where the successor names the older spec was printed and read.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Are the three kinds of evidence enough, and does each of the 32 "through" rows meet the third?** No to both. All 32 older specs are named by their successor (EXECUTED). No successor says in words that it takes an older spec's place: they say "converted from", "adapting", "implements" or "completing landing 2 of" (READ). Most name the decisions they take. At least three of the 32 are not built whole through the page named, so the third kind of evidence passes a false mark (H1).
2. **What of an older spec built in part through a successor, or a plan with a withdrawn part?** The spec does not say. No form joins the two, and the three rows of H1 need exactly that form. A withdrawn part is a smaller gap: part 7 of the programs plan already opens "Withdrawn on 2026-12-22", which is true and can stand (READ). Both are closed by the text under H1.
3. **Is every new sentence of the README true on the day it lands?** Three are not, or rest on work the spec does not name (M2). The sentence on the least a storage serves agrees with part 4 and with the plan's table. The quoted promise agrees with part 6's decision 14 word for word, once the link is taken off. Part 5 makes `cli` answer `invalid` as stated.
4. **Do whole addresses hold, and can the test run in any landing order?** The test reads the checkout and not the network, so it holds in the plan's order, in which parts 6, 7 and 9 land before this one, and the spec makes the build wait otherwise. Between the landing and the release, four links from the README on `dev` find nothing on `main`: the versioning page, `SECURITY.md`, `THREAT_MODEL.md` and the logging page. "Not checked" says so. The release moves `dev` to `main` before it publishes (READ, part 11, step 3), so the page on the index has no dead link. That is the right side.
5. **Is one pull request reviewable, and would one false mark be caught?** One pull request is reviewable, because one table is read and the diff of the heads is made from it. A false mark would not be caught by the two closing checks: the first shows only that no line was removed, and the second does not see the sentence at all (M1). H1's quotation in each row and M1's reading of the rows are what catch it.
6. **Does each of the four overturned criteria stand as ruled?** All four are ruled, and none waits on a choice of whether. Only one belongs in the sentence as written (M3).

## Decisions, one line each

- 1, true on the day and on the release: holds; the quotation in decision 8 breaks its words (L2).
- 2, the opening: holds; the reversal is named.
- 3, the table of verbs: holds. The table and the sentence hold 28 names, which is `ALL_OPS` (EXECUTED).
- 4, resending, searching, errors: the first three hold; the sentence on bad arguments does not yet (M2).
- 5, storage and permissions: holds, on part 4 and on the saved probe.
- 6, MCP both ways: holds but for "each verb" (M2).
- 7, when not to use vfs: holds.
- 8, limits and releases: holds but for the coverage claim (M2).
- 9, the package's summary: holds.
- 10, `CONTRIBUTING.md`: holds; two sentences fall short (L3, L4).
- 11, four audiences: holds. No page cites the heading beyond "Production posture" (EXECUTED).
- 12, `tooling.md` and `testing.md`: holds; every line is as quoted (READ).
- 13, who writes the state sentence: holds; the day it names is not known when it is written (L1).
- 14, the roadmap's note: the shape holds, and its sentence on four criteria does not (M3).
- 15, the constitution and the mission: holds.
- 16, what the sweep covers: holds.
- 17, evidence: does not hold (H1).
- 18, five forms: does not hold (H1).
- 19, the list first: holds, with the reading of M1 added.
- 20, fourteen specs: holds, on the source's side (b).
- 21, the sync twin: holds. The import is under `TYPE_CHECKING` and the comment fits one line (READ).
- 22, the description: holds.

## Acceptance criteria, countable as written

- The nine tests of `tests/lint/test_standing_pages.py`: countable, and each would fail before its text. `test_the_readme_names_every_verb` should read the column "Verbs" alone (L6).
- The changes to three tests of `tests/lint/test_code_shape.py`: countable.
- `git diff --numstat` with no line removed: countable.
- The probe of the heads run after the sweep: countable, and a correct sweep fails it (M1).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end. It changes no behaviour.
- Dependencies: parts 4, 5, 6, 7 and 9, named with their state. The bound on a pattern's repeat count is not named (M2). The heads of the plan and of part 11 are given to part 11, which does not hold them (L5).

## Scale and the production posture

Nothing grows with input: no statement, loop, table or lock is added. No multiplier of the reference deployment is touched. The sweep is one pass over some 400 files, made once.

## Constitution and AGENTS.md checks

- Primitives: none is changed, and no sixth is added. Decision 15 records where the page and the tree differ and edits neither.
- `AGENTS.md`: the change keeps the 10,000-file contract word for word. No comment names a document, and no test reads a clock.

## Premortem

1. A spec is marked built through its successor while a piece of it is not, and the next plan drops that piece. H1.
2. The sweep is right and its closing check is red, so the check is loosened in haste and proves nothing. M1.
3. The README is found false in its first week, by a client at `/mcp/verbs` that looks for `destroy`. M2.

## Findings, most severe first

**H1. A successor is taken as proof that the whole older spec is built, and no form says "in part, through another page"** ([decisions 17 and 18](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md#the-old-specs), and the first sort). The third kind of evidence asks only that a successor was built and says it takes the older place. No successor says that in words, so a builder guesses what counts. Taken generously, it marks these three "Built", and each is not:

| Older spec | What is not built |
|---|---|
| [`exec` is the one verb](../../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md) | Its decision 4 starts a stored WebAssembly module. `exec` of one answers 126, "cannot execute binary file" (EXECUTED). That is part 12 of [the programs plan](../../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), which is not built |
| [The files one write call changed](../../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md) | Its choice 3, whether a write names its caller once. The successor leaves that choice to this very spec ([part 5](../../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md), line 299, READ) |
| [The wire adapter's source](../../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md) | Its own head says it is "Superseded in part" by the page named, with four later landings (READ). Those are other specs, and its resource links were built and removed |

Consequence if built: a reader is told that the work is done and that the other page holds, which decision 17 itself calls the mark that "costs the work itself". Fix text, for the third kind in decision 17:

> 3. A successor was built, and it names the older spec as what it is written from, converts, adapts or implements. This alone proves nothing about the parts it does not take. So each decision and each open choice of the older spec is set beside the successor: taken, replaced by a named decision, or left. With none left the state is "built as another page". With one left the state is "built in part as another page". The row of `data/heads.json` holds the words of the successor that name the older spec, with their place, and the list of what is left.

And for decision 18, a sixth form, and the sentence under the table:

> | Built in part as another page | "Built in part on <day>, by pull request <number>, as `[<the successor>](…)`, which holds where the two differ. Not built: <what is not, with a link to where it stands>." |
>
> Where several pages or pull requests built it, each is named, with its day. A part whose head says it was withdrawn is closed already: it gets no sentence, and it does not make its plan "in part". The three rows of the first sort known to need the sixth form are `exec` is the one verb, the files one write call changed, and the wire adapter's source.

Decision 19 then says that the 32 rows marked "through" are each read against their successor before the list is committed, and "The sentence has five forms" becomes "six forms".

**M1. The closing check cannot see the sentence it checks for, and nothing looks for a false mark** ([Tests](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md#tests), last paragraph; decision 19). The probe of the heads looks for `built on 20` followed by a word boundary, and in "Built on 2026-12-11" the next character is a digit. With the sentence put on a copy of each page, all 52 that say neither still say neither, and 285 of the 290 that say unbuilt still say unbuilt (EXECUTED). So the criterion, that no file called built is still under "says neither", is red after a correct sweep. It also says nothing of the 290, whose old words stand by design, and the probe leaves out the directories of 2026-12-25, which decision 16 includes. Closes with this text in place of the second command, and that command seen failing before the sweep:

> The second is the script that writes the sentences, run again with `--check`. It opens every file decision 16 covers, those of 2026-12-25 included, and fails unless each file of `data/heads.json` that is to have a sentence holds exactly that sentence as the first paragraph under its title, no other file holds a sentence of one of the forms, and every file it opened is in the list as marked, left alone with the reason, or not settled. It prints the counts by state.
>
> Neither command can find a false mark. So the code review reads against the tree every row whose state is "in part" or "as another page", and 20 of the other rows chosen by a fixed seed. One false row among the 20 sends the whole list back. The rows read are named in the review.

**M2. Three new sentences of the README are not true of the tree** (decisions 4, 6 and 8). Decision 1 makes each a defect of this part. Closes with the texts below.

- *"A client at `/mcp/verbs` is offered each verb as a tool of its own."* Five of the 28 are never offered there: `accept_body`, `add_member`, `destroy`, `remove_member` and `set_posture` (EXECUTED, `ALL_OPS` less `AGENT_OPS`; `src/vfs/ops.py:297`). Text: "A client at `/mcp/verbs` is offered the verbs an agent may use, each as a tool of its own; `destroy`, `accept_body`, `set_posture` and the two on members are never among them."
- *"A verb answers a bad argument with `invalid` and does not raise."* `grep("a{99999999999999999999}")` raises `OverflowError` (EXECUTED). [Part 8 of the search plan](../../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) closes it, and this part neither names it nor waits for it. The other wrong values tried answered `vfs.invalid` (EXECUTED). Text for Builds on: "**Part 8 of the search plan**, specified and not built. Until it lands `grep` raises on a pattern whose repeat count is too large. If it has not landed when this part is built, the README's sentence reads: 'A verb answers an argument of the wrong type or shape with `invalid` and does not raise.'" The paragraph on the password then says that the sentence rests on that part, and not that it "holds either way".
- *"The tests … cover every line of the Python package."* The gate leaves out lines marked `pragma: no cover`, 28 of them in `src/vfs`, with overloads and others (READ, `pyproject.toml`, `[tool.coverage.report]`). Text: "The tests run on SQLite and on every PostgreSQL version vfs supports, and a change that leaves a counted line of the Python package untested does not pass."

**M3. Three of the "four more" overturned criteria do not belong in the roadmap's note as it says them** (decision 14). The note says that four criteria "here" were overturned "since that list was made". The list is of 2026-12-08.

- wasiverse is on the list already: "T5a names wasi-python. Ruling 73 names wasiverse" ([the reading of the stories](../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/stories.md), section 5, READ). Ruling 73 is of 2026-12-06.
- A year in the trash and a display name are ruled, on 2026-12-12. The roadmap states no period for the trash and says nothing of a name to display (READ, by search of the page), so neither overturns a criterion of it. The first is not built either: the default is still 90 days (READ, `src/vfs/storage/backends/database/backend.py:234`), and the note's "is kept a year" reads as if it were.
- A tool under `/bin` does stand. The roadmap says `/.vfs/bin`, and the rulings of 2026-12-15 moved it.

The build's own check, "ruled by then", would pass all four, since ruled is not the fault. Closes with this text in place of the sentence that begins "Four more":

> Since that list was made, the root was laid out anew: a tool is a file under `/bin`, and not under `/.vfs/bin`. Two rulings of 2026-12-12 add what this page does not have: a deleted file is to be kept a year by default, and a principal may have a display name.

The sentence after the note then reads: "The build checks each of the three against its ruling and against this page, and leaves out one that does not hold."

**L1. The sentence names a day that is not known when it is written** (decisions 13 and 18). The sentence is the last commit of an open pull request, and the day is that of the merge, which a person makes later. Part 10's own rows have the same gap. Fix text, for decision 18: "The day is the day the pull request merged. In the pull request that does the building, which has not merged yet, it is the day the sentence is written." And in the sentence for `how-we-work.md`: "in one sentence that names the pull request and the day it is written".

**L2. Decision 1 bars every version of vfs, and decision 8 quotes one.** The quotation holds "begins with 0.1.0". Fix text, for decision 1: "no version of vfs but the 0.1.0 of the quoted promise".

**L3. The prerequisites leave out a C compiler** (decision 10). The extension compiles C grammars (`crates/vfs-core/Cargo.toml:28`), and the install guide says a build "needs a C compiler on the machine" (READ, `docs/how-to/install.md:29`). A clean machine with Rust alone stops there (INFERRED). Fix text: "Prerequisites gains three lines", the third being "**A C compiler**, such as `gcc`, `clang` or the Visual Studio build tools: the extension compiles C code".

**L4. "Every pull request runs all of them" is false for a change of documents** (decision 10). `test.yml` starts on seven paths, and `documentation/` and the root's pages are not among them (READ). Fix text: "A pull request that touches the code or the tests runs all of them".

**L5. The heads of the plan and of part 11 are left to a page that does not take them** (Scope, Out). Part 11 says nothing of a head (READ). Fix text, for that row: "The rule of decision 13, which part 11's pull request follows as every later one does: it marks its own head and the plan's."

**L6. The test of the verbs should say which cells it reads** (Tests). The third column of the table also names `delete`, `restore`, `destroy` and `range`. Fix text: "the names in the column \"Verbs\" of the table under \"The verb surface\" and in the first sentence below it are together `ALL_OPS`, with none twice".

## Checked and found clean

- The README's false statements are as listed, and so are its line numbers (READ). Each saved probe says what the text says it says.
- The answers on crossing a mount, on the map and on a posture held by the database are in the saved output.
- `MountError`, which `add_mount` raises for a reserved name, is a `ValueError` (EXECUTED), so that half of the sentence holds.
- The keyed verbs and the 24 hours (READ). The start of a server refuses an open file system on both transports (READ, `src/vfs/mcp/serve.py`).
- The two how-to pages exist. The build waits for the four pages that do not.
- The 11 and the 3 stale specs are those of the source, and its choices are taken on the side it took.
- [A deleted file keeps only what a restore needs](../../2026-11-24-a-deleted-file-keeps-only-what-a-restore-needs/spec.md) was answered against its title: everything is kept. Its outcome was that the question be decided and stated, and it was, so "as another page, which holds where the two differ" is true of it. This is a note for the row.
- Each entry under "Choices to confirm" takes the side that is additive or cheaper to take back.
- The seams with part 7 on the marker `pages` and with part 11 on the install lines agree in both pages.

## Disposition

2026-12-25, after round 1.

Every finding was checked against the tree or by a probe, and each held.

- **H1**: taken in decisions 17, 18 and 19: a successor's name is no proof by itself, each decision and choice of the older spec is set beside it, the sixth form "built in part as another page" exists, a withdrawn part is closed already, and the 32 rows are read before the list is committed. The three rows are named with what is not built. Departures: the words that name each older spec are printed by a new probe, and "Built in part before 2026-12-08" is added for the specs the inventory calls "part", which had no form either.
- **M1**: taken in decision 19 and Tests: the closing check is the marking script run with `--check`, and the code review reads the risky rows and 20 of the others. The script was drafted and tried on a copy of all 436 files: it fails before the sweep, passes after it, and fails on four planted faults. Departures: a file "left alone" may hold a sentence of one of the forms, since its builder may have written it, and the seed is given.
- **M2**: taken in decisions 4, 6 and 8, in Builds on and in the paragraph on the password, with the texts given. Departure: `grep` raises on four kinds of pattern and not on one (a new probe), so Builds on says "a few patterns", and the build runs that probe to choose between the two sentences.
- **M3**: taken in decision 14 with the text given for the note and for the sentence after it. The places of the three rulings and of the roadmap's lines are cited.
- **L1**: taken in decisions 13 and 18.
- **L2**: taken in decision 1.
- **L3**: taken in decision 10 and in what the code does today.
- **L4**: taken in decision 10.
- **L5**: taken in decision 13, decision 16 and Scope.
- **L6**: taken in Tests.

## Round 2

Dated 2026-12-25, the last round. By a fresh reader. The amended [part 10](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md), SHA-256 beginning `33731b89c7f5`, was read whole from the working tree against round 1 and its Disposition, with [the plan](../plan.md), the lines of parts 4 to 9 and 11 that meet it, the saved outputs of its probes and the draft script. Two of its probes were run again: the corrected sentences print what was saved, and the closing check does too, now over 437 files. Three throwaway probes handed some forty more bad arguments to the verbs, on memory and on an SQLite file. The box was 45 minutes and every step was reached. Not reached: a reading of all 32 rows marked "through"; three were read against their successors, at the decisions they number (the append, the host tool, and the files one write call changed).

**The round-1 findings.**

- **H1: closed.** Decision 17 sets each decision of the older spec beside its successor, decision 18 has the sixth form and the rule on withdrawn parts, and decision 19 has the 32 read before the list is committed (READ). Two sentences are to be added (L7, L8).
- **M1: closed.** The check fails before the sweep, passes after it, and fails on each planted fault (EXECUTED). The reading of the risky rows and of 20 others is in Tests, with its seed.
- **M2: closed for `/mcp/verbs` and for coverage; open for the bad argument, as M4 below.** The 23 and the five verbs, and the 28 lines marked `pragma: no cover`, are as stated (EXECUTED).
- **M3: closed.** The note's three additions agree with their rulings, the roadmap and the tree (READ).
- **L1 to L6: closed** (READ).

**The departures, judged.**

- **"Built in part before 2026-12-08": sound.** The inventory's "part" had no form.
- **A file "left alone" may hold a sentence of one of the forms: sound.** Its builder may have written it by decision 13, and the row gives the reason.
- **The seed is given: sound.** The sample can be drawn again.
- **"A few patterns", and a probe that chooses between two sentences: the idea is sound, and the probe asks too little** (M4).

**The questions put to this round.**

1. The three kinds of evidence are enough as amended. The 32 rows do not yet each meet the third, and the text no longer says that they do: it has each read. The reading is needed, since a sample of three found one more that is built only in part (L8).
2. Answered by the sixth form and by the rule on withdrawn parts.
3. Each sentence holds on the parts it names, but for the one on a bad argument (M4). The quoted promise is word for word that of part 6, line 202 (READ).
4. Whole addresses hold in the order the plan allows. The test reads the checkout, and the build waits for a page that is missing. From the landing to the release, links to new pages find nothing on `main`, and "Not checked" says so.
5. One pull request is reviewable. The list and the two commands cannot catch a false mark, and the text says so; the reading of rows is what does.
6. wasiverse has left the note. The other three are ruled, and none waits on a choice.

**M4 (new, Medium; made by the amendment of M2). The rule that chooses the README's sentence on a bad argument can choose a false one** ([decision 4](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md#4-the-paragraphs-on-resending-searching-and-errors-say-what-the-code-does), and Builds on). The text says the longer promise is true once part 5 and part 8 of the search plan have landed, and is made if none of the probe's patterns raises. The probe tries patterns of `grep` alone. `search("\ud800")`, a text with half of a surrogate pair, raises `UnicodeEncodeError` on memory and on an SQLite file, and so does `glob("*", ext=(".\ud800",))` (EXECUTED). [The saved probe of a sibling plan](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/probes/part-3/what_a_surrogate_in_each_text_argument_answers_output.md) adds `ext` of `grep` and of `search` (READ). Neither part named here changes these. That work is part 3 of [that plan](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md), which "keeps one test over all of them" (line 111, READ), and this part does not name it. The shorter sentence is in doubt too, since such a text can be called an argument of the wrong shape. Consequence if built: by decision 1's own rule, the README holds a false sentence. The input is rare, and no design changes. Closes with these four texts, whose links are written from the spec's own directory, as are those of L8:

> Builds on gains: "**Part 3 of [the plan for both engines](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md)**, not built. Until it lands, `search` raises on a text that holds half of a surrogate pair, and so does `ext` of `glob`, `grep` and `search`. This part does not wait for it either: decision 4 gives the sentence for each case."
>
> Decision 4, in place of "This is true of `cli` too once part 5 has landed, and of a pattern of `grep` once part 8 of the search plan has. If that part has not landed when this one is built, the first sentence reads: …": "This is true of `cli` once part 5 has landed, of a pattern of `grep` once part 8 of the search plan has, and of a text with half of a surrogate pair once part 3 of the plan for both engines has. If either of the last two has not landed when this part is built, the first sentence reads: "A verb answers an argument of the wrong type with `invalid` and does not raise.""
>
> Decision 4, in place of "The build learns which by running the probe of the patterns again: the longer promise is made only if none of them raises": "The build learns which by two probes: [that of the patterns](../probes/part-10/what_the_corrected_sentences_rest_on.py), and [that of a surrogate in each text argument](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/probes/part-3/what_a_surrogate_in_each_text_argument_answers.py). The longer promise is made only if no verb raises in either. A value refused while an `Entry` is built, or by a call that is no verb, does not count."
>
> The paragraph on the password ends: "What it rests on is part 5, part 8 of the search plan and part 3 of the plan for both engines, as said above."

**L7 (new, Low). The words that count as naming an older spec leave out words the successors use** ([decision 17](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md#17-a-file-is-called-built-on-one-of-three-kinds-of-evidence-and-otherwise-is-left-alone)). The third kind lists "is written from, converts, adapts or implements". Successors among the 32 also say "completing landing 2 of", "updating" and "combining", and the successor of the files one write call changed only rules on its choices (READ, the printed places). Read strictly, those rows have no evidence and get no sentence. Fix text, for the first sentence of the third kind: "A successor was built, and it names the older spec as what it is written from, converts, adapts, updates, combines, completes or implements, or rules on its choices."

**L8 (new, Low). A fourth row is known to need the form "built in part as another page"** ([decision 18](../part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md#18-the-sentence-has-six-forms-and-stands-as-its-own-paragraph-directly-under-the-title)). [The host-tool spec](../../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) rules that a tool asks through `ctx.interrupt` (rulings 6 and 9) and that a resumed run proves its approval again (decision 11). [Its successor](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) leaves both to the second part of spec 3 (lines 188 and 271, READ), and `src/vfs` has no `interrupt` (EXECUTED, by grep). Decision 19's reading would find it, so this is a write-in. Fix text: "Three rows" becomes "Four rows", in "Not checked" "the three named in decision 18" becomes "the four named in decision 18", and the table gains:

> | [A registered host tool](../../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) | Its rulings 6 and 9 and its decision 11: a tool that asks through its context, and the proof of an approval when a run resumes. [The successor](../../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) leaves both to the second part of spec 3 (READ), which is [the plan for a step that asks](../../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) |

Checked and found clean in this round: every relative link of the amended text leads to a file; the summary line, the four audiences and the note at the roadmap's head agree with the plan; `trash_days` and `replay_hours` are at the lines given; the table and sentence of decision 3 hold 28 names; [the append spec](../../2026-11-21-an-append-keeps-only-what-it-added/spec.md) has its three decisions taken by its successor (READ). A note: a keyword that a verb does not have raises Python's own `TypeError`, which is a call that never reached the verb, and the sentence need not speak of it.

Disposition of round 2, on 2026-12-25: **M4** is closed by a change of the sentence and not by the four texts given: the README now always says "an argument of the wrong type", which was the texts' shorter sentence, and no rule chooses between two. A new probe gave each argument of all 28 verbs up to 15 values of other types; none raised and each was answered `vfs.invalid`, while four texts with half of a surrogate pair raised, as the finding says. So decision 4, Builds on, the paragraph on the password and "What the code does today" no longer wait on part 8 of the search plan or part 3 of the plan for both engines, and choice 9 gives both sides. **L7** is taken in decision 17 as written. **L8** is taken in decision 18 and "Not checked" as written, with the successor's lines checked. None is left open; no third round is held.

## Verdict

**Not yet: H1, and M1 to M3.** On the draft whose SHA-256 begins `18446d62e28b`, over `0b0dbfda`. The README, the contributor's page and the standards are close to right, and each finding closes with text given above.

2026-12-25, round 2: **Not yet: M4.** On the amended draft whose SHA-256 begins `33731b89c7f5`, over `0b0dbfda`. H1, M1, M3 and L1 to L6 are closed, and M2 but for the one sentence that M4 holds. M4 closes with the four texts given above and needs no change of design; L7 and L8 are write-ins.
