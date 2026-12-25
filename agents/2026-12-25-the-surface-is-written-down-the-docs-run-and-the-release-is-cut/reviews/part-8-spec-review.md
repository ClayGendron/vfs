# Spec review: The missing pages exist and every exported name has a docstring

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 8](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `a19533ac1f59`), with [the plan](../plan.md) whole, parts [4](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md), [5](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md), [6](../part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) and [7](../part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) at the decisions it meets, [part 2](../../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) and [part 3](../../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) of the search plan, and the tree. Six questions came with it, and no summary, answer or expected verdict. Of the spec's probes, the cells probe and the roles probe were run again and gave their saved outputs, and the other saved outputs were read. Throwaway probes of this review showed four things: what each error of the notebook table says on Python 3.11 to 3.15; what the retry loop of the pipeline guide does when every send fails; how the 420 unexplained fields divide; and which docstrings hold a word of decision 11. The box was 45 minutes, and every step was reached inside it. The docs site was not built. Labels: EXECUTED means run for this review; READ means read in the file cited; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Decision 9, the ten classes.** No, by the decision's own rule. 241 of the 420 fields are on step and call types, 16 are `ErrorKind` and 51 are on the ten classes. The other 112 are left with no reason given (EXECUTED). Among those 112 are fields a caller types or reads directly, such as `TwoPathOperation.src` and `ResultError.retryable`, which the pipeline guide itself reads. Leaving the step and call fields is defensible, because the verb explains the argument. X4 is not touched: its criterion is the table of kinds. The title is not touched either, since it speaks of names. See M4.
2. **Decision 11, "router".** Yes, with one care. The [glossary's Kernel](../../../documentation/reference/glossary.md#kernel) covers both faces, so "kernel" serves every sentence that sets the router against a storage: the root page, `ranking`, `rerank` and `Rows.with_mount` all read true with it. It does not serve the docstrings of `VirtualFileSystem`, `wrap` and `close`, where "router" is the inner object and "facade" the outer. No part that lands earlier is broken by the word test. Part 4 writes "storage backend" on `storage.md`, and this part changes it after. But the words to use for four of the six patterns are not given, and the rule said to retire them is not on the tree. See M5.
3. **Decision 5, the five error rows.** Four hold on 3.11, 3.12, 3.13, 3.14.6 and 3.15.0b4. The first does not: from 3.14 Python says `'Rows[EntryRow]' object can't be awaited` (EXECUTED, with a class of the test's own). See M1. A test beside the page is enough to keep the words true once it accepts both. It makes the same errors in the condition a notebook has, which the page's own cells cannot.
4. **Decision 10, a role as a link.** It keeps working. `_placed` stops at a hidden member and answers "not public" (READ, `scripts/docs_export.py:506`), and a name written by its source path resolves to its exported name. No role names a hidden member today (EXECUTED). One edge is open, `__init__` (L5). In `docs-app/tests` no test pins a role as bare inline code: the one test of inline code, `layout.spec.ts:171`, looks for any `code` in a paragraph and its ground, and a link that holds code still has one (READ).
5. **Decision 12, the fourteen terms.** "Leg", "Rendering" and "Principal" are used in the docs in the sense the term gives. "Source" is not: an edge, an error and a search candidate each have a `source` of another meaning (L4). Marking a term in a docstring fills the term's `code` list and never its `related` list, which is made from the glossary's own links alone (READ, the module docstring of `scripts/docs_export.py`). So no related list beyond the three named can change by it, and of the `code` lists the test pins only that of `Page`.
6. **Decisions 6 and 7 after part 4.** Yes. Part 4 moves verbs between protocols and gives docstrings to the families, not to their methods. The sentence for a storage's method names the verb and not the family, so it is right wherever the verb lands. The protocols that are no family keep their methods, so decision 8's list stands.

## Decisions, one line each

- 1, three guides and one explanation: the pages are right; their place does not hold beside a sibling plan (M3).
- 2, the documents guide: holds; each printed form is in the saved output (READ). Part 5's change to a default `read` leaves `.rows[0].content` as shown.
- 3, the explanation: holds; `RenderStatus` has ten values (READ, `src/vfs/models/media.py:23-46`).
- 4, the pipeline guide: the order and the keys hold; the code does not do what the text says (M2).
- 5, the notebook guide: holds but for one row (M1).
- 6, a test over the source: holds; its reason, the 41 names of `vfs.storage`, is true.
- 7, one line and the contract: holds. The table has 37 verbs. No restated method that keeps its docstring today has a one-line one that would fail the test (EXECUTED).
- 8, the other methods: holds.
- 9, fields: the rule holds; the list does not follow it (M4). `ErrorKind`: holds, with L2.
- 10, links: holds, with L5.
- 11, two rules and two docstrings: the full stop holds; the words, M5; the sentence for `read`, L6.
- 12, fourteen terms: holds, with L1 and L4.

## Acceptance criteria, countable as written

- `tests/scripts/test_public_docstrings.py`: countable; each names its set. The first fails today with 250 names.
- `test_every_error_kind_says_what_it_means_and_whether_to_try_again`: countable; its literal of 31 is fragile (L2).
- `tests/scripts/test_docs_export.py`: countable. The two changed tests exist at `:620` and `:875` (READ).
- `tests/documentation/test_documents_page.py`: countable; both read the live value.
- `test_notebook_page.py`: countable; red on the 3.14 and 3.15 legs as written (M1).
- `test_words.py`: countable; what it skips on a page is not said (M5).
- None reads a clock.

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end. The order of its commits has one fault (L3).
- Dependencies: part 7, parts 2 to 5 and part 2 of the search plan, all unbuilt and named so, each quoted by its decision and each quoted rightly (READ). Part 3 of the search plan writes in the same folder and is not named (M3).

## Scale and the production posture

Nothing grows with input: no statement, table, index or lock is added. The one figure of scale the pages teach is right: a rebuild after each of 100 batches is 100 × 10,000,000, or 1,000,000,000 file visits. The guide's batch of 1,000 is not a cap, and the page says that 10,000 and more is supported.

## Constitution and AGENTS.md checks

No primitive is added; Entry and Mount are described. No code under `src/vfs` changes. No docstring is told to name a document. Tests count names and never time. The pages are guided work by [how we work](../../../documentation/maintainers/how-we-work.md), and decision 1 says so.

## Premortem

1. The pull request is red on two of five Python versions, because a table on a page quotes Python's words. M1.
2. A person copies the pipeline guide, a commit does not answer, and one batch in a thousand is missing with only a printed line to say so. M2.
3. The how-to folder passes sixteen, and a layout is chosen in the middle of the build. M3.

## Findings, most severe first

**M1. The first row of the notebook's error table is false on Python 3.14 and 3.15** ([decision 5](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#5-the-notebook-guide-shows-the-two-faces-side-by-side-and-the-errors-as-text)). On 3.11, 3.12 and 3.13 Python says `object Rows can't be used in 'await' expression`. On 3.14.6 and 3.15.0b4 it says `'Rows' object can't be awaited` (EXECUTED). The spec's probe ran on 3.13 alone. Consequence if built: the page misses what a reader on the newest Python sees, and `test_each_error_of_the_table_is_what_vfs_or_python_says` fails on two legs of the matrix. Closes with this text for the first cell of the row: "`object Rows[EntryRow] can't be used in 'await' expression`, or from Python 3.14 `'Rows[EntryRow]' object can't be awaited`", and this for the test: "The page holds both wordings of the first error. The test asks that the message of the running Python is one of the two, and that both are on the page."

**M2. The code of the pipeline guide does not do what its text says** ([decision 4](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#4-the-pipeline-guide-loads-from-a-generator-in-batches-that-are-each-all-or-nothing)). The decision fixes the code as the probe's five cells, and five things in them are wrong or missing.

- *The last wait is wasted.* With every send refused, `write_batch` does write, wait 1, write, wait 5, write, wait 25, and returns with no fourth write (EXECUTED). The text says it tries again after 25 seconds.
- *`vfs.in_doubt` is never sent again.* It is made with `retryable=False` (READ, `src/vfs/storage/backends/database/core.py:258`), and the loop asks for `retryable` alone. The text says that the same call with the same key finds out.
- *A batch that failed is printed and passed over.* The `while` loop goes on to the next batch.
- *Two lines are too wide.* In cell 4, `again = ...` is 85 characters and the `print` is 65. `test_no_line_of_code_in_a_page_is_wider_than_64_characters` refuses both (EXECUTED count; READ, `tests/scripts/test_docs_site.py:70`).
- *"The page's loop waits and asks again" has no code for `rebuild`.* `write_batch` calls `write` alone.

Closes with the probe's cells changed and run again, with one case where every send fails and one where the first answers `in_doubt`. Text for decision 4, step 3:

> `write_batch(batch, key)` sends the call, and sends it again after 1, 5 and 25 seconds while an error is `retryable` or its kind is `ErrorKind.in_doubt`: four sends at most. The loop is `for wait in (1, 5, 25, None):`, and it returns the answer when nothing asks for another send or when `wait` is `None`. `in_doubt` is not `retryable`, because a call with no key must read first; a call with a key may be sent again as it is. The load loop stops at the first batch whose answer is not a success, with `raise RuntimeError(str(answer))`, because a batch passed over is a hole nobody sees. A run started again with the same keys writes nothing twice.

And for "Build the Index":

> The cell is `built = fs.rebuild(authority=loader)` and `print(built.success)`. The page shows no loop for it. One sentence says that an answer of `vfs.conflict` means another pass is running, and that the next scheduled `refresh` picks up what this one left.

**M3. The how-to folder passes sixteen when part 3 of the search plan lands** ([decision 1](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#1-three-guides-and-one-explanation-are-added-and-nothing-else)). The decision says the folder "then holds sixteen files", from twelve today, the edge guide and these three. Part 3 of the search plan adds two more, `configure-an-embedder.md` and `read-a-search-answer.md` (READ, its lines 313 and 314). The sum is eighteen, over the limit of [how we work](../../../documentation/maintainers/how-we-work.md). Neither spec names the other. Consequence if built: whichever lands second must invent a layout and routes, and routes are what other pages and docstrings link to. Closes with this text in decision 1:

> The three guides stand in a new folder, `documentation/how-to/files-and-notebooks/`, and their routes begin `/how-to/files-and-notebooks/`. The how-to folder holds twelve files today and thirteen after part 7. With this folder it holds fourteen children, and with the two guides of part 3 of the search plan sixteen, whichever lands first. The page-by-page places in `navigation.json` are unchanged.

The three paths in the table, the key of the test's table of supplies, and the pages' relative links follow.

**M4. The ten classes leave out fields a caller types or reads** ([decision 9](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#9-a-field-is-explained-where-a-caller-types-it-or-reads-it)). The heading's rule is "where a caller types it or reads it", and the only reason given for a class left out is that its fields repeat a verb's arguments. That reason covers 241 fields. It does not cover `TwoPathOperation`, which a caller types in `moves=` as it types `EditOperation`; `ResultError.retryable`, on which every retry rests; `Decision.allowed`; or what `locate` answers. `Step.authority`, `via` and `subtree` are also not a verb's arguments, so the sentence the decision adds to `Step` would be false of them. Closes with this text in place of the list and of the last sentence:

> Twenty-seven classes explain every field, and a test holds them: the ten above, and `TwoPathOperation`, `ResultError`, `VFSError`, `Decision`, `Step`, `Location`, `EdgeLocation`, `SessionInfo`, `Authority`, `VersionRow`, `Versions`, `MountPayload`, `DatabaseStorage`, `NativeEmbeddingConfig`, `ranking.PageRank`, `ranking.Katz` and `rendering.RenderSource`. The seventeen have 32 unexplained fields today. The sentence on `Step` says: "A field of a step that has the name of an argument of its verb is that argument." What is left, besides the 241 fields of the step and call types, is what a storage or a renderer hands to vfs, the class attributes that providers and renderers declare for vfs to read, and the identifiers and cursors of session records.

**M5. The rule that retires the words is not on the tree, and four of the six have no word to use instead** ([decision 11](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#11-two-rules-of-the-docstring-guide-are-held-by-a-test-and-two-docstrings-gain-facts)). "What the code does today" says that the naming rules retired six words. [How we name](../../../documentation/maintainers/how-we-name.md) names none of them, and `how-we-document.md` uses "storage backend" in its own example (EXECUTED, by search). The only record is the docstrings source. The counts of 25 docstrings and 42 uses on 12 pages are right (EXECUTED). The decision says the guide gains "the list with the word to use for each", and gives a word for "router" and "storage backend" alone. "Facade" stands in seven docstrings, and in three of them beside "router", where "kernel" would name both objects. It is also not said whether the page test reads code, while part 6 lands later and generates a page of names. Closes with this text:

> No page of the tree retires these words today. This part makes the rule, in `how-we-document.md`, as this table: router, "kernel"; storage backend, "storage"; facade, "the plain file system", or `VirtualFileSystem` in code; bind path, "mount path"; bind point and bind site, "mount point". Where a sentence sets the plain file system against the object inside it, as in `VirtualFileSystem`, `wrap`, `close` and `Session`, the inner object is `AsyncVirtualFileSystem` in code and never "the kernel". The page test and the docstring test both read prose alone: fenced blocks and code spans are taken out first.

**L1. How many places the fourteen terms are marked is not said, and no test holds it** (decision 12). The words stand in prose in 169 pairs of a term and a public docstring, 34 of them "authority" (EXECUTED, over what `vfs` exports; an upper bound, since "grant" and "source" are also plain words). Beside "a rewrite of 300 docstrings is a diff no review can read", the size should be stated. Fix text: "At most about 170 places are marked, each by the marker alone with no word of the sentence changed. A word in another sense is not marked, such as the verb 'grant' or an edge's source. No test holds the marking; the review of the pull request reads it."

**L2. Some kinds would give their advice twice, or two pieces of advice that disagree, and the count is a literal** (decision 9). The comment of `conflict` ends "read the entry again, then retry", and the fixed sentence says it again. The comment of `busy` says "remove the mount first", and "Trying again later may help" sends the reader another way. The [second half of spec 9](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) adds three kinds. Fix text: "Advice on trying again is taken out of the words that come from the comment, so that the fixed sentence alone gives it. `busy` keeps 'Remove the mount first' and has its fixed sentence after it. The test runs over every member of `ErrorKind`, 31 today, and holds no count."

**L3. The docstrings are committed before the terms they mark** (Scope, "Order of the build"). The export raises for a marked term the glossary does not define (READ, `scripts/docs_export.py:856-858`), so the second commit fails every test that reads the real export. Fix text: "The export's links and their test; the glossary; the docstrings of decisions 6 to 9 and 11; the pages; the words on the older pages."

**L4. "Source" has other senses beside the term** (decision 12). `EdgeRow.source` is where an edge begins, `ResultError.source` is the mount an error came from, and `rerank.Candidate` has a third. Fix text, for the row of Source: "It says that this is the `source` of an entry, and that the `source` of an edge is the path it starts at and the `source` of an error is the mount it came from."

**L5. A role that names a constructor would be a dead link** (decision 10). `_placed` answers "public" for `Thing.__init__`, since `_is_public` admits special names, and `_public_members` leaves `__init__` off the page (READ, `scripts/docs_export.py:506`, `:705`, `:728`). No role does so today (EXECUTED). Fix text: "A target whose last part is `__init__` stays inline code, because no page draws one." It is one more case of `test_a_code_role_becomes_inline_code`.

**L6. The new sentence for `read` says again what part 5's says** (decision 11). Part 5 adds "A bytes file also carries its rendering, where it has one, in ``content``." Fix text: "Part 5's sentence is replaced by: 'The ``content`` of a bytes file is its :term:`rendering`. Until an :term:`index pass` has made one, the row has no ``content`` and the answer carries a warning.' Part 5's sentence on ``data`` stays."

## Checked and found clean

- The counts: 250 names with no docstring, 420 fields, 16 of 31 kinds, 37 verbs, 149, 80 and 58 roles (EXECUTED or READ in the saved outputs).
- "About 230 arguments" in decision 9 is 241 by the saved list. A note, since M4's text carries the figure.
- The guess a builder would make, by part: the retry and the index cell (M2), the folder (M3), the words (M5). No other was met.
- The six steps of the documents guide against the saved output, the empty `str()` of a pass and the refused `refresh` before any `rebuild` among them.
- The path from a docstring's link to the site: a link that starts with `/` is passed through and may hold code (READ, `docs-app/src/lib/docs/markdown.server.ts:183-190`, `:206-209`).
- `rebuild` and `refresh` on the faces come with docstrings of their own from part 2 of the search plan, so their absence from decision 7's table is right.
- The seven choices to confirm each name both sides and take the one that is additive or cheaper to reverse.
- The reversals of the two sources are named.

## Disposition

2026-12-25, after round 1.

**M1**: taken in decision 5, Tests and "What the code does today": the row holds both wordings, and the test asks for one of the two from the running Python and both on the page. The words were run again on 3.11, 3.12, 3.13 and 3.14.9 by a new probe, `what_each_python_says_of_the_notebook_errors.py`; 3.15 rests on this review.

**M2**: taken in decision 4, Cost, Tests and choice 9: four sends at most, `in_doubt` sent again with its key, the load stops with `RuntimeError`, and the index cell as given. The cells were changed and run by a new probe, `what_the_changed_loop_of_the_pipeline_guide_does.py`, with every send refused, a lost reply, and a second batch refused. Three departures: `asks_again` also asks that the answer failed, so a warning on a success is not sent again; the body of an entry is shortened, since that line was 66 characters wide too; and `test_pipeline_page.py` is added to hold the loop.

**M3**: taken in decision 1, Builds on, Tests and choice 8, with the text given. One sentence is added on the order in `navigation.json` where the other two guides land first.

**M4**: taken in decision 9, "What the code does today", Tests and choice 2, and taken further. The text given leaves 83 fields and not 80, since the 241 hold the three of `Step`. 16 of the 83 are read by a caller and are on neither side of its reason, such as `SessionPage.rows`, `Outcome.ops` and `Line.text`. So ten classes more are explained, 37 in all, and the test names what is left out, the step and call types and 18 classes, and not what is held.

**M5**: taken in decision 11, "What the code does today" and Tests, with the table and the rule on prose as given. Roles are taken out as well as code spans.

**L1**: taken in decision 12 as written.

**L2**: taken in decision 9 and Tests. One departure: advice is taken out for the classes `refresh` and `transient` alone. A kind of class `never` has no fixed sentence, so "do not retry" on `integrity` and `program_unavailable` would be lost.

**L3**: taken in Scope as written.

**L4**: taken in decision 12, in the row of Source, as written.

**L5**: taken in decision 10 and Tests as written.

**L6**: taken in decision 11 as written.

## Round 2

Dated 2026-12-25, the last round. The amended text (SHA-256 beginning `109645faec81`, uncommitted over `0b0dbfda`) was read whole from the working tree against round 1, its Disposition and the saved outputs of the two new probes. The loop probe was run again and gave its saved output. The versions probe was run again on Python 3.14.9 and gave its saved words. Two throwaway probes were run: one sums the unexplained fields by the groups of decision 9 and counts the retired words, and one sends a keyed write again before and after its kept answer has expired. The box was 45 minutes, and every step was reached inside it. The labels are those of the first paragraph.

- **M1: closed.** The row holds both wordings, and the test asks for the one the running Python gives and for both on the page. 3.14.9 says the second (EXECUTED).
- **M2: closed.** The code in the text is the code of the probe. Every send refused gives four sends, waits of 1, 5 and 25, a `RuntimeError` and no file. A lost reply gives a second send with the same key and 2,500 files (EXECUTED). The widest line is 61 characters. One sentence that came with the change says too much (L7).
- **M3: closed.** Twelve files today, thirteen with part 7, fourteen children with the folder, sixteen with the two guides of the search plan. No other part written so far adds a how-to guide (EXECUTED, by search). The site takes a nested route with no `index.md`: it lists every Markdown file at any depth and asks only that each is in `navigation.json` (READ, `docs-app/src/lib/docs/content.server.ts:25-90`).
- **M4: closed.** The groups add up: 238 on 28 step and 17 call classes, 51, 32 and 16 on the 37 classes, 67 on the 18, and the 16 of `ErrorKind`, which is 420. No class with an unexplained field is in none of them, and none is in two (EXECUTED).
- **M5: closed.** The table gives a word for each of the six, the inner object has its own rule, and both tests read prose alone. No page, script or test of the docs links to the anchors of the three changed headings (EXECUTED, by search).
- **L1 to L6: closed**, each with its fix text in the place named.

**The departures, judged.**

- **`asks_again` also asks that the answer failed: sound.** A success with a retryable warning has landed, and a second send would only bring the kept answer back.
- **The shortened body, and `test_pipeline_page.py`: sound.** The test runs the page's own cells against sends that fail, and counts sends and waits. It reads no clock.
- **37 classes and not 27, with the test naming what is left out: better than the text round 1 gave.** A class added later is held on the day it is added. The reason for the list of 18 is true: the five fields of a provider, and the `name`, `extra` and `mimes` of a renderer, are explained on the two protocols (READ).
- **Advice taken out for `refresh` and `transient` alone: sound.** Kinds of class `never`, such as `integrity` and `truncated`, would lose the only words that say not to retry.
- **The order in `navigation.json` where the other two guides land first: sound**, and it needs nothing from the other part.

**The six questions, against the amended text.**

1. Decision 9 now holds every class whose fields a caller types or reads, by the count above. What is left is 305 fields in two groups, each with a reason that is true of it. X4 asks for the table of kinds, and the title speaks of names, so neither is touched.
2. "Router" can be retired without loss, since the inner object is `AsyncVirtualFileSystem` in code where a sentence sets it against the plain file system. Parts 6, 7 and 9 write no retired word on a published page. Part 4 writes "storage backend" on `storage.md`, and this part, which lands after it, changes that page.
3. The table holds on 3.11 to 3.14 (EXECUTED here or in the saved output) and on 3.15 (EXECUTED in round 1). The test beside the page is enough.
4. As in round 1, a hidden member stays code and a source path resolves. `__init__` is now covered as well.
5. As in round 1. The row of Source now names the two other senses, and a word in another sense is not marked.
6. As in round 1. Part 4 still moves verbs between protocols and leaves the sentence for a storage's method true.

**L7 (new, Low, made by the amendment). "A run started again with the same keys writes nothing twice" holds for 24 hours only** ([decision 4](../part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md#4-the-pipeline-guide-loads-from-a-generator-in-batches-that-are-each-all-or-nothing), step 3, and choice 9). A storage keeps a keyed answer for `replay_hours`, 24 by default (READ, the docstring of `DatabaseStorage`). A file was loaded with a key and then changed by another write. The same call under the same key left the change alone while the answer was kept, and put the export's text back once it had expired (EXECUTED). A load that fails on a Friday and is started again on a Monday is that case, and the page tells its reader to rely on the key. Fix text, for the last sentence on the load loop in step 3, in place of "A run started again with the same keys writes nothing twice.":

> A run started again with the same keys within `replay_hours`, 24 by default, writes nothing twice. After that a batch is written afresh: a file that has not changed is `unchanged`, and one that was changed since the load is overwritten. The page says both.

In choice 9, "because the keys make a second run safe" becomes "because the keys make a second run safe for a day".

One note, and no finding: decision 12 calls the rule on marking a term "rule 8 of the docstring guide", and the guide numbers it 12 (READ, `documentation/maintainers/how-we-write-docstrings.md:34`).

Not reached by any probe: the cell of "Build the Index", which waits for part 2 of the search plan, and the built site. The text says both under "Not checked".

Disposition of round 2, on 2026-12-25: **L7** is taken in decision 4, steps 3 and 4, and in choice 9, with the fix text as written and one fact added to it: a file deleted since the load is made again once the keys have expired (EXECUTED on SQLite and on Postgres 16, [output](../probes/part-8/pipeline/what_a_load_run_again_after_its_keys_expire_writes_output.md)). The note on decision 12 is taken: it names rule 12. M1 to M5 and L1 to L6 were closed by the reading. Nothing is outstanding; no third round is held.

## Verdict

Not yet: M1 to M5. The design is right and no High stands. Each Medium carries the text that closes it. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `a19533ac1f59`.

Round 2, 2026-12-25: Fit to build. Every finding of round 1 is closed, and one Low stands, L7, with its fix text. On the uncommitted draft over `0b0dbfda`, SHA-256 beginning `109645faec81`.
