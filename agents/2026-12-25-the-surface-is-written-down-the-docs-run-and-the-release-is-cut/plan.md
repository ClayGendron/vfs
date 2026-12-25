# The surface is written down, the docs run and the release is cut: the work in eleven parts

A plan, written on 2026-12-25 and checked against `dev` at `0b0dbfda`. It is a draft, reviewed once on 2026-12-25 and amended: every finding of [the review](reviews/part-1-spec-review.md) is answered in the text. Nothing in it is built. It writes out spec 10 of [the ten specs that stand between the tree and 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), the last of the ten. This page is part 1 and holds what the other ten parts share. It is converted from the sixteen directories listed under spec 10 in [the folding page](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md), from [the display-name spec](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md), from the open choices of [the derived-verbs spec](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), from [a read of a bytes file](../2026-12-13-a-read-of-a-bytes-file-returns-its-body-when-no-columns-are-named/spec.md), and from stories K9, X3 to X6, D1, D6, R2 and R4 to R9 of [the roadmap](../../context/standards/roadmap.md), with one criterion of X7.

READ marks a fact read in the tree at `0b0dbfda`. EXECUTED marks a fact a probe or a command answered; the probes are under [probes/](probes/). INFERRED marks reasoning. A claim about the state of the tree with no mark is READ.

## The outcome wanted

A host developer can build on 0.1.0 and trust that what the pages show is what the code does.

- **An agent over MCP** reads a listing that names each file's owner, is told plainly when an argument has the wrong type, and sees a count when it asks for a count.
- **A host developer** opens one page that names every public name, argument, result field and protocol, and reads beside it what a patch release may change. Every example on the docs site has been run against the code it describes, or says what it needs that the site does not have.
- **A pipeline** installs a wheel that passed the storage tests on every supported Postgres before it was uploaded. It passes a list, a tuple or any other sequence of paths and gets the same answer.
- **A human approver** is named in a message by a readable name and recorded by an id, and can read what vfs defends against and where to report a hole.

```python
>>> ada = Principal("u-4821", name="ada.lovelace")
>>> fs.stat("/plan.md", authority=Authority.of(ada)).rows[0].owner_id
'u-4821'
>>> print(fs.grep("ship", paths=["/plan.md"], output_mode="count", authority=SYSTEM))
/plan.md:2
>>> fs.cli(3, authority=SYSTEM).errors[0].kind
'vfs.invalid'
```

```
$ pip install vfs-py            # 0.1.0, proven on Postgres 15 to 19 from this file
```

## Terms

- *The surface*: every name, argument, result field, protocol, command-line flag and served tool that a caller may write down and expect to keep.
- *The surface page*: `documentation/reference/public-surface.md`, the one list of the surface, written by a script and held to the code by a test.
- *A family*: a small protocol that holds the methods a storage implements together, such as `SupportsCopy`.
- *The minimum*: the methods a storage must have to be mounted at all.
- *A held page*: a docs page whose Python blocks a test runs, comparing what each prints with what the page states.
- *A wheel leg*: the storage tests run against one Postgres version with vfs installed from a built wheel and not from the checkout.
- *An id* is `Principal.sub`. *A name* is the optional display name this work adds.

## The one idea

**Whatever a reader is told is held to the code by a test, or it is not told.** The list of names is generated and compared. The pages are run. The engine table is the wheel legs' own matrix. The claim that no secret is logged is a test. What a test cannot hold, such as a threat model or a standing page, is short, is dated, and links to what does.

The second half follows from the ruling that no beta is cut: a name that is to change changes now. After 0.1.0 a name can be added and cannot be taken away without a minor release.

## Rulings in force

| Ruling | Where it is recorded |
|---|---|
| The promise is the roadmap's three sentences; four audiences are first-class: agents over MCP, host developers, pipelines and human approvers; no date is set; 0.1.0 ships with no beta, so the dated freeze and the fourteen-day hold are dropped (2026-12-08) | [The ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) |
| A principal has an id and an optional display name; a reply prints the name where there is one and the id where there is none; a name is never an identity; it holds nothing a path refuses and no space (2026-12-12) | [The display-name spec](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) |
| The verb that runs a file is `exec`, and a mounted storage may serve it (rulings 50 and 55) | [The rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) |
| A count of lines in a module is an indicator and never a gate (ruling 74) | The same page |
| SQLite and Postgres are the two engines (2026-11-20) | [The two-engine spec](../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md) |
| `cli` is a front and no op, so it sits in no group (2026-11-22) | Story K9 of [the roadmap](../../context/standards/roadmap.md) |
| A group's name is documentation and freezes nothing | [The op-groups spec](../2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order/spec.md), decision 10 |
| A call to a tool needs `read` at its path, as ruled on 2026-12-17; `/.vfs/bin` holds only what `exec` runs; an approval belongs to the people a call was made for | [The work on a tool's manual](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/part-2-read-runs-every-tool-every-builtin-of-bash-is-in-bin-and-the-posture-and-grants-decide-every-word-for-every-caller.md), decision 1, which overturns ruling 52; the rulings write-up, 53 and 6 |
| A person merges every pull request and cuts every release | [AGENTS.md](../../AGENTS.md), Git workflow |

## What the tree holds on dev

The probes of this section are [what each source finds on the tree](probes/part-1/part_1_what_each_source_finds_on_the_tree_output.md), [which pages run](probes/part-1/part_1_which_pages_run_output.md), [what the documents and docstrings lack](probes/part-1/part_1_what_the_documents_and_docstrings_lack_output.md), [who passes an entry a key it lacks](probes/part-1/part_1_who_passes_an_entry_a_key_it_lacks_output.md) and [which heads say unbuilt](probes/part-1/part_1_which_heads_say_unbuilt_output.md).

**Names and protocols.** `vfs.__all__` holds 179 names (EXECUTED), and no test compares the list with a written one. `Op` is one of them (EXECUTED). There are 28 ops and no `OpGroup`. `SupportsMutation` holds ten methods and `SupportsRead` holds four, so a storage with `read`, `stat` and `ls` and no `tree` is refused at `add_mount` (EXECUTED; `src/vfs/storage/protocol.py:250`, `:325`, `:1011`).

**Rows and principals.** `EntryRow` has no `owner_id`, though `Entry` has one (`src/vfs/models/entry.py:174`). `Entry(entry_id="x")` builds and drops the key in silence, and `Entry` and `Edge` drop every other key they lack in the same way (EXECUTED). None of the 2,403 literal constructions of an `Entry` and the 195 of an `Edge` in `src/`, `tests/` and the pages passes such a key (EXECUTED). A dump of an `Entry` holds one key that is no field, the computed `parent_dir`, so a plain `extra="forbid"` would refuse an entry's own dump (EXECUTED). Three refusals of `copy` still print an entry's id (`src/vfs/storage/backends/database/topology.py:1072`, `:1142` and `:1159`). `Principal` takes `sub`, `kind` and `scopes`, and `name=` raises `TypeError` (EXECUTED).

**Arguments and answers**, all EXECUTED. `cli(3)` raises where `ls` with a wrong argument answers `vfs.invalid`. A `deque` of paths is refused though the annotation admits it. `EntryRow(flavour=...)` drops the key. `str()` of a `grep` count answer prints the paths with no counts. A `read` of a bytes file with no `columns` answers no body, where the docstring promises one.

**Pages.** Of 48 pages with Python blocks, 30 ran clean, 16 had a fault and two serve and were not run (EXECUTED). One of the 48 is `README.md`, and 47 are under `documentation/`. Most of the faults are a name the page does not make, or a design that is not built. Four pages are wrong about what is printed. `conftest.py:46` points the block tests at `docs/`, the older tree, while the published pages are under `documentation/`; seven of those pages have a test that runs their blocks (`tests/documentation/test_page_fences.py`). `examples/search_walkthrough.ipynb` reads `result.observations`, which raises.

**The older docs tree** is still tracked: `docs/`, `mkdocs.yml`, and `.github/workflows/deploy-docs.yml`, which publishes it to GitHub Pages on a push to `main`. No workflow publishes the new site. The tree's readers of `docs/` are `scripts/ci.sh:94`, `.github/workflows/test.yml:118`, `conftest.py`, `tests/test_package.py:105` and `:113`, `tests/test_sync.py:1026`, `:1056` and `:1144`, `tests/lint/test_code_shape.py:534` and `:537`, `context/standards/testing.md:86`, and the skill `.claude/skills/test_suite/SKILL.md:59`. The pattern language of `glob` is explained nowhere under `documentation/`: no page there holds "globstar" or "character class" (EXECUTED).

**The documented tables.** Three pages promise that from the first release no column of ten tables is renamed, removed or changed in meaning, and that columns may be added: five in [the call log](../../documentation/reference/call-log.md) (line 493), two in [the rights history](../../documentation/reference/rights-history.md) (line 240) and three in [the trash history](../../documentation/reference/trash-history.md) (line 200). `tests/documentation/test_record_pages.py` holds those pages to the live tables.

**Docstrings.** 250 public names, methods and properties of `vfs`, `vfs.storage`, `vfs.mcp`, `vfs.embedding` and `vfs.rendering` have no docstring, 209 of them drawn on the site (EXECUTED, [the list by class](probes/part-8/which_public_names_have_no_docstring_output.md)). 163 of the 250 restate a kernel verb.

**Checks.** A pull request that changes only a page runs no page test: `test.yml` does not trigger on `documentation/**`, `README.md` or `docs/**`, and `docs-site.yml` runs no pytest.

**Release.** The version is 0.0.22. The last dispatch of `publish.yml` from `main` failed (run 42326517501, 2026-11-07). A run of the same matrix on a pull request built all five wheels and the source archive on 2026-12-22 (run 51099388293; both EXECUTED through the GitHub API). `publish.yml` runs no test. `test-dialects.yml` tests Postgres 15 to 19 from a checkout build only. On PyPI the newest release is 0.0.22, no 0.1.0 pre-release exists, and 0.0.20 to 0.0.22 are not yanked (EXECUTED), so three statements of the README are false: that the 0.0.x releases are yanked, that an alpha of this rebuild is published, and that its install line finds one. `SECURITY.md`, `THREAT_MODEL.md`, `CHANGELOG.md` and a versioning page do not exist.

**Standing pages.** `AGENTS.md` names two audiences. [The release standard](../../context/standards/release.md) still describes alphas, betas, a freeze and four server engines, and a lint test requires those words (`tests/lint/test_code_shape.py:487`). `CONTRIBUTING.md` says to branch from `main`. The README calls serving over MCP "drafted, not built", and it is built. Of the 66 directories the inventory of 2026-12-08 calls built, twelve still open by saying nothing is built (EXECUTED). That is a floor: pull requests 125 to 151 built many more. A wider sweep opens 385 specs, plans and parts, and 235 of them say in their first six lines that they are not built, 77 of those written after the fold (EXECUTED). Many of the 235 are true, and nothing has sorted them. Two that are false: [the version listing](../2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each/spec.md), built as `SupportsHistory.versions`, and [the plan of spec 2](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md), built by #133.

## What moved in the tree since the sources were checked

| Source | What changed |
|---|---|
| [A module's recorded size](../2026-12-04-the-line-ratchet-refuses-only-growth/spec.md) | Superseded: #128 removed the size limit and its test. It gets no part. |
| [The op groups](../2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order/spec.md) | Written for 25 ops. `run` is `exec`; `versions`, `accept_body` and `chmod` are new. Its decision 12, on a size entry, is void. |
| [The protocol families](../2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze/spec.md) | `SupportsHistory` and `SupportsAcceptBody` are built. `SupportsModes` and about ten protocols that are no family are new. Decision 13 is void. |
| [The row's owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md) | `Observation` is now `EntryRow`; the row has gained `can_read`, `can_write`, `vid` and the ranges. |
| [Pages that are not true](../2026-12-07-the-examples-and-the-planned-pages-name-the-answers-of-today/spec.md) | Sessions and turns are built (#135), and their page is still under the planned API. |
| [Page tests](../2026-12-06-a-change-to-a-page-runs-the-tests-that-read-pages/spec.md) | Seven pages now have their blocks run, through `tests/support/pages.py`; three more test files check tables of a page and run no block. |
| [Lists given for columns](../2026-12-18-a-verbs-columns-given-as-a-list-are-refused-and-never-raise/spec.md) | Built in `6991d5c0`. The other sequence arguments are not. |
| [The Windows build](../2026-12-22-the-extension-builds-on-windows/spec.md) | Built in #147, which is what made the matrix pass. |
| [The Rust gates](../2026-12-09-the-rust-gates-cover-every-crate-on-a-named-toolchain/spec.md) | Not built. It covers the older [clippy directory](../2026-12-04-the-engine-crate-is-held-clean-by-clippy-and-rustfmt-in-ci/spec.md) whole. |
| Draft pull request #152 | It restructures `test.yml`, `test-dialects.yml` and `lint.yml` and adds a reusable build of the extension. It is not merged. |

## The parts

| Part | What is true when it is done | Converted from | Size |
|---|---|---|---|
| [2](part-2-a-readable-row-reports-its-owner-and-nothing-shows-an-entrys-id.md) | A row a caller may read reports its owner; no row, entry or refusal shows an entry's internal id; `ls -l` prints the owner. The documented table `vfs_trash_history_entries`, the warnings of maintenance and of `destroy`, and the record a session keeps for its rewind keep the id | [The row's owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md); K9 criterion 3 | core |
| [3](part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md) | A principal may carry a display name; a sentence prints it and every record keeps the id | [The display name](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) | core |
| [4](part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md) | Every op sits in one group in one order; a storage implements small families and is mounted with `stat`, `ls` and `read` alone | [Op groups](../2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order/spec.md), [families](../2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze/spec.md), the choices of [derived verbs](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md); K9 criterion 2 | core |
| [5](part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md) | A wrong argument is refused as every verb refuses, a keyword that a row, an answer, an `Entry` or an `Edge` lacks raises in code, any sequence is taken, a count prints its counts, and a read of bytes returns them to a caller in process | [`cli`'s arguments](../2026-12-07-a-line-refuses-a-wrong-typed-argument-as-every-verb-does/spec.md), [keywords](../2026-12-07-a-row-or-an-answer-built-in-code-refuses-a-keyword-it-does-not-have/spec.md), [sequences](../2026-12-07-a-sequence-argument-takes-what-its-annotation-admits/spec.md), [bytes](../2026-12-13-a-read-of-a-bytes-file-returns-its-body-when-no-columns-are-named/spec.md), the count found with no spec | core |
| [6](part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) | One generated page names the surface, a test fails when code and page differ, and a versioning page says what may change when | K9 criteria 1 and 4, R5 | core |
| [7](part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) | Every Python block on the site and in `examples/` runs in a test or names why it does not; a page change runs those tests; `docs/` and MkDocs are removed | [Examples](../2026-12-07-the-examples-and-the-planned-pages-name-the-answers-of-today/spec.md), [the first tutorial](../2026-12-04-the-first-tutorial-shows-what-a-notebook-prints/spec.md), [page changes](../2026-12-06-a-change-to-a-page-runs-the-tests-that-read-pages/spec.md); X5, X6, R6 criterion 1; the block patterns found with no spec | core |
| [8](part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md) | Pages exist for documents, notebooks and pipelines; every exported name has a docstring; the glossary holds the terms they use | [Docstrings](../2026-11-21-docstrings-and-words-follow-the-rules/spec.md), [binary bodies](../2026-11-25-binary-bodies-are-documented-on-the-docs-site/spec.md); X3, X4 | full |
| [9](part-9-a-threat-model-and-a-disclosure-policy-exist-and-no-log-record-holds-a-secret.md) | `SECURITY.md` and `THREAT_MODEL.md` exist, and a test holds that no log record carries a body, a token or a credential | R8, X7 criterion 2 | core |
| [10](part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md) | The README's claims are true; `AGENTS.md`, the roadmap and `CONTRIBUTING.md` agree with the rulings and the tree; each spec, plan and part whose work is built says so at its head | R5 criterion 7, R6 criteria 2, 4 and 5, R7 criterion 6, the check's finding M7, [resource specs](../2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md), [the sync twin](../2026-11-21-the-sync-session-twin-imports-nothing-above-it/spec.md) | core |
| [11](part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) | `publish.yml` uploads only files that passed in the same run: the Linux x86-64 wheel on Postgres 15 to 19 and on SQLite, and every other file by a short set on its own platform; a dispatch runs a short set against the index; the supported engines, the notes, the benchmark's script and the steps of a release are written | D1, D6, R2, R4, R9 | core |

Four sources in the folding page's list get no part besides the superseded one: they are under "What is left out".

Three stories are split between parts, criterion by criterion:

| Story | Criterion | Where it goes |
|---|---|---|
| R5 | 1, 5 | Part 6. The list is `public-surface.md`, not the `docs/reference/api.md` the story names, and the rule is `documentation/reference/versioning.md` |
| R5 | 2 | Answered by the kernel rulings of 2026-11-15; no work |
| R5 | 3 | Dropped: with no beta there is no tag to give. The folding page says which specs follow 0.1.0 |
| R5 | 4 | The freeze call is dropped by the ruling of 2026-12-08. The classifier is set in the release commit, by the steps part 11 writes |
| R5 | 6 | Left out, with the constitution |
| R5 | 7 | Part 10 for the README. Part 7 holds what the pages run and print |
| R6 | 1 | Part 7, as the removal of `mkdocs.yml`; `SECURITY.md` and `THREAT_MODEL.md` are part 9's |
| R6 | 2 | Part 10, `tests/conftest.py`'s docstring included, but for the release standard, which is part 11's, and the root `conftest.py` and the paragraph of `context/standards/testing.md` on the docs' examples, which are part 7's |
| R6 | 3 | Built |
| R6 | 4, 5 | Part 10, in the README. `docs/index.md` goes with part 7, and the mission is left out |
| R7 | 1 to 5 | Left out: `context/` is the earlier layout and takes no new work, and its decision records and open-questions pages are retired |
| R7 | 6 | Part 10, as four audiences |

## The order, and what waits on what

**Landing order: 4, 5, 2, 3, then 7, 9 and 8, then 6, 10 and 11.** Any order of 7 and 9 is right.

- **4 lands first of the code parts**, because it moves whole methods in `src/vfs/base.py`, `sync.py`, `session.py`, `sync_session.py` and `storage/protocol.py`. Every change already open on those files would conflict with it, so it is built when no other pull request that touches `base.py` is open, and as a move alone, with no other edit in its first commit. Pull request 140 changes `base.py`, `sync.py`, `session.py`, `sync_session.py`, `steps.py` and `storage/protocol.py`, so part 4 is built after it is merged or closed.
- **6 lands after 2 to 5**, whose names it lists. A later pull request that changes the surface regenerates the page in the same commit; its test makes that unavoidable. So the parts of specs 3, 7 and 9 that are still being written do not hold 6: whichever lands second regenerates.
- **8 lands after 7**, whose test holds the pages 8 writes.
- **10 lands after 6**, whose versioning rule the README quotes. It is one pull request. It carries choices 7 and 8 on the sides taken, and its description names both, so that they are seen before a person merges it.
- **11 lands last, as one pull request**: the wheel legs, the dispatch that takes a version, the engines page, the release standard, `CHANGELOG.md`, the benchmark's script, the README's engine table and install lines, and the lint tests that pin them. Its acceptance ends there.
- **The release is not a part.** It is a list of steps in the release standard, which part 11 writes and a person takes once the other nine specs and parts 2 to 11 have landed.

**The steps of the release**, in order:

1. The full security audit. It is run on the tree with every part landed, and its record is made as the standard says. A confirmed finding at critical or high is fixed before the version is set. Part 11 keeps this step when it rewrites the standard. Part 9's threat model is an input of the audit and does not take its place.
2. The release commit: the version, the lock file, the classifier, and the committed format number with the first kept format, `tests/fixtures/stored_formats/<that number>.json`, both of which part 4 of [the other half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) leaves for the release to set. Part 4 of that plan writes the test that fails when the version is 0.1.0 or later and `COMMITTED_FORMAT_VERSION` is `None`, so the step cannot be skipped. The release commit also replaces `(unreleased)` in the top heading of `CHANGELOG.md` with the date, and a test fails when it does not.
3. `dev` moves to `main`, and the dispatch runs on the commit `main` is then at. It is a green dispatch of the very commit that will be tagged.
4. The tag and the GitHub release, which publish.
5. The short run against the index.
6. The benchmark of R9, run from the published wheel. Its page and its line in the README are one pull request of documents after the tag.

**Waits outside this plan.** Spec 3's second part owns the pages under `planned-api/` for jobs and interrupts, the how-to that asks a person, and the approval page of X3; part 7 marks them and does not write them. Part 8 is built after part 2 of [the search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md), whose `fs.rebuild` and `fs.refresh` its pages call. Nothing here waits on a release of wasiverse: the wheel is built on 0.1.1. Draft #152 changes the workflows parts 7 and 11 touch; each of those parts says what it adds as jobs of its own, so either may land first.

## What each part owns

Where two parts touch one thing, the owner decides it and the other uses it as stated here.

| Thing | Owner | What another part may assume |
|---|---|---|
| `EntryRow.owner_id: str \| None`, its place before `created_at`, and the projection | 2 | Served by every read verb by default, dropped by a narrower `columns`, `None` and out of the mask on a mutation's row; an edge row is another class and has no such field. It holds an id, never a name. |
| The owner column of `ls -l`, and `stat -c %U` | 2 | One word, the owner's id, between the kind and the name of the file. An id that holds a space is quoted as `%N` quotes a name. |
| `Entry`'s and `Edge`'s refusal of a keyword they do not have, `entry_id` among them | 5 | A `pydantic.ValidationError`, which is a `ValueError`, that names the key, when the object is built in code or validated from a mapping. A key that names a computed property, which today is `parent_dir` alone, is still taken and dropped, so an entry's own dump validates back. Part 5 lands first and this is one rule for every model a caller builds. Part 2 adds no check of its own: it adds the test that `entry_id` is refused and that no row, entry or refusal shows one. The table, the warnings and the session's record named in part 2's row of The parts keep it. The test of part 2's source that other keys are ignored is not carried over. |
| `Principal.name: str \| None = None`, fourth field, left out of equality and hash | 3 | `Principal("u-1", name="ada") == Principal("u-1")`. `sub` keeps its spelling. |
| `vfs.authority.printed_name(principal, among)`, the one function that chooses a name or an id for a sentence | 3 | It takes a principal or the id of one. On the tree today one sentence can print a name, the warning of a revoke that found no grant; the sentences this was asked for are spec 3's. Any sentence that names a principal calls it. Spec 3's second part prints the id until this lands. Whichever of part 3 and spec 3's second part lands second makes the call in the sentences of spec 3, "Denied by" among them. |
| `Op`, `OpGroup`, `OP_GROUPS`, `SURFACE_ORDER`, the order of methods on the four faces, the families and `_FAMILY_OPS` | 4 | The tables below. `Op` stays in `vfs.__all__`, where it is today. The three new names, `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER`, are in `vfs.ops` and outside `vfs.__all__`, so they are not the surface. |
| `PARAMS` rows and argument checks | 5 | 4 reorders the rows and changes none. 5 adds the `cli` table and the sequence rule. |
| The printed forms of answers in `src/vfs/results/render.py` | 5 | 3 changes only sentences that name a principal. |
| `documentation/reference/public-surface.md`, `documentation/reference/versioning.md`, `scripts/public_surface.py` | 6 | The page is generated, never edited by hand. Versioning is prose. |
| The names the first half of spec 9 adds: `rebuild(path="/", *, authority=None)` and `refresh(path="/", *, authority=None)` on both faces, which answer `Maintenance`; `after: str \| None = None` and `limit: int \| None = None` on `grep`; the member `EmbeddingProvider.ranks_by_meaning`; the embedder scheme `langchain:<module>.<factory>`; and the how-to pages `configure-an-embedder.md` and `read-a-search-answer.md` | [the first half of spec 9](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md) | Part 6 lists what is on the tree the day it lands, and the later to land regenerates the page in the same commit. The two pages count toward the 16 children of the how-to folder that part 8 holds to. No CI machine holds the potion model, so the four tests that need it are deselected there; caching the model in CI is left to that plan. |
| The names the second half of spec 9 adds: `migrate(path, *, authority=None)` on both faces, `SupportsMigrate`, `timeout=` on `add_mount` and `update_mount`, `mount_timeout=` on the constructor, and the kinds `vfs.unavailable.deployment`, `vfs.unavailable.corrupt` and `vfs.unavailable.busy` | [the second half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) | Part 6 lists what is on the tree the day it lands. Whichever of part 6 and a part of that plan lands second regenerates the page in the same commit. |
| `tests/documentation/`, `tests/support/pages.py`, `conftest.py`'s patterns, the page marker, and the workflow job that runs page tests | 7 | 8, 9 and 11 write pages the test finds by itself. |
| Removal of `docs/`, `mkdocs.yml` and `deploy-docs.yml`, with every reader of them listed under "What the tree holds on dev" | 7 | Part 7's spec lists all 30 pages in a table with one of three words each: covered, by a named page of `documentation/`; moved, to a named page; or dropped, with the reason. Three moves are fixed here. The platforms and the Alpine note move to `documentation/get-started.md`. The pattern language, from `glob-language.md` and `glob-patterns.md`, moves to `documentation/reference/glob-patterns.md`. `vfs-does-not-authenticate.md` moves to `documentation/explanation/`, and part 9 links to it. The docs step of `scripts/ci.sh` and of `test.yml` runs `README.md` alone, since the suite of the same leg has just run the page tests; a page change runs them through `pages.yml`. |
| `test_the_readme_tells_the_truth_after_the_yank` in `tests/lint/test_code_shape.py` | 7, 10 and 11 | Part 7 removes the guide's pin and the nav line, and points the Alpine line at `documentation/get-started.md`. Part 10 owns the line on the yanked release. Part 11 owns the two on the README's install line, and renames the test, since it lands last. |
| `documentation/navigation.json` | 7 | The part that adds a page adds its one line, under the section that exists; no part but 7 moves a section. |
| Glossary terms | 8 | A part that needs a term sooner adds that one term. |
| `documentation/reference/logging.md`, `SECURITY.md`, `THREAT_MODEL.md` | 9 | 10 links them from the README. |
| `README.md`, but for its install lines and engine table | 10 | 11 owns those two, `documentation/reference/supported-engines.md`, `context/standards/release.md`, `CHANGELOG.md`, and `documentation/reference/benchmarks.md`, the page that the last step of the release adds. |
| `.github/workflows/publish.yml` and `.github/workflows/prove-release.yml`, `scripts/prove_wheel.sh`, `scripts/check_release_files.py`, one guard in `tests/conftest.py`, and one clause each in `context/standards/landing.md` and `context/standards/README.md` | 11 | 7 adds its own workflow and edits neither of these two. 7 changes another line of `landing.md`, and 10 another row of that `README.md`. Part 11 does not edit `test-dialects.yml`. |
| `pyproject.toml`'s version and classifier | none | The release commit sets them. Every part, 11 included, leaves them as they are. |

**The groups and the families**, fixed here so that parts 4, 5, 6 and 8 agree. The order in this table is the surface order.

| Group | Family | Ops |
|---|---|---|
| `filesystem` | `SupportsFileRead` | `stat`, `ls`, `read` |
| | `SupportsFileWrite` | `write`, `mkdir`, `delete`, `move` |
| | `SupportsCopy` | `copy` |
| | `SupportsModes` | `chmod` |
| `query` | `SupportsPatternSearch` | `glob`, `grep` |
| | `SupportsRankedSearch` | `search` |
| | `SupportsTraversal` | `traverse` |
| | `SupportsEdges` | `mkedge`, `rmedge` |
| `history` | `SupportsHistory` | `versions` |
| | `SupportsAcceptBody` | `accept_body` |
| | `SupportsTrash` | `restore`, `destroy` |
| `rights` | `SupportsGrants` | `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` |
| `derived` | `SupportsTree` | `tree` |
| | `SupportsEdit` | `edit` |
| `execution` | `SupportsExec` | `exec` |

`StorageBackend` is `SupportsFileRead` with `name`, `description` and `capabilities()`. `SupportsRead` and `SupportsMutation` are deleted, with no alias. The other protocols of `vfs.storage` (`SupportsHolds`, `SupportsTraits`, `SupportsRebuild`, `SupportsClose` and the rest) are not families and keep their names and methods.

**What counts as the surface**, fixed here so that part 6 can be written and parts 7 and 8 can agree. In: `vfs.__all__` and the `__all__` of `vfs.storage`, `vfs.mcp`, `vfs.embedding`, `vfs.rendering`, `vfs.permissions`, `vfs.ranking` and `vfs.rerank`, the last three because `vfs.__all__` exports them as modules; for each class its public methods, properties and fields, each with its arguments and defaults; every `ErrorKind`; the `vfs` command's subcommands and flags; the names of the tools served over MCP; the extras of the package. The environment variables that stand in for a flag of the `vfs` command are listed beside it.

In as well: the ten tables that the call log, rights history and trash history pages document, by table and column name, with the promise those pages already make, that no column is renamed, removed or changed in meaning and that columns may be added; and the value of `SCHEMA_FORMAT_VERSION`, printed on the page as a fact of the release. Under choice 3 a column is added in a minor release and not in a patch. The generated page lists the ten tables with their column names, read from the live tables, and links their pages. `tests/documentation/test_record_pages.py` compares a page with its table and would pass a column renamed in both; the generated list shows that rename as a removed line. [Part 9 of spec 2](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md) left that refusal to the work that makes the first release, and this is it.

Out: every other module, whatever its own `__all__` says, `vfs.mcp_servers` included; the wording of messages; every other table of the database, `vfs_entries` included, which is read through the verbs. Some pages print a query that joins one of those other tables, such as `vfs_entries` or `vfs_grants`. Such a query is an example that holds for the release it is printed with, and `versioning.md` says so in one sentence.

What a host does when the format changes, the direction of a mismatch and any migration are spec 9's. `versioning.md` links to its page and restates none of it. The shell's own programs and their options are documented on [the shell page](../../documentation/reference/shell.md), and the surface page says so in one line.

One import in the pages reaches outside that line, from `vfs.skills`. Part 6 exports `Skill`, `SkillResource` and `RelativePath` from `vfs`, and changes the guide's import.

## What each part rules that its source left

Each entry is decided on 2026-12-25 on the side given. A part may refine it with evidence and says so if it does.

| Choice left open | Part | Side, and why |
|---|---|---|
| Which verbs report an owner, and to whom | 2 | Every read verb, at the `read` rung, because the owner is a stored column of a row the caller may already read. A row the caller may only list is served bare, with its path and kind, and never shows its owner; a row the caller may not list is not served at all. |
| The names of the two fields | 3 | `sub` stays and `name` is added, because `sub` is used in 37 places and a second spelling of one thing breaks the naming rule. |
| The rule for a display name | 3 | One lawful path segment with no white space, at most as long as an id may be, and none of the names reserved for the system, anonymous, everyone, a group or an audience, so that a name cannot pass itself off as one of them. The reserved names are refused in any case, and the system and the anonymous principal take no name. |
| Whether a record keeps the name | 3 | No table keeps a name as a fact about a principal. A name may change, and a stored copy would be read as an identity. A stored sentence, such as the kept answer of a keyed call, keeps the words it was written with. |
| Where a name comes from over MCP | 3 | Nowhere by default. The bundled token verifier takes a `name_claim` that is `None` until a host sets it. A claim that breaks the rule is dropped and the caller is still served. |
| Two principals of one name in one reply | 3 | Each is printed as its name with its id in brackets. |
| Which printed places take the name | 3 | A sentence takes it. A place a program reads back takes the id: `whoami`, an owner column, a payload field, a grant. The ruling says a name is never an identity, and `$(whoami)` in a line that grants would make it one. |
| Where `chmod` sits | 4 | `filesystem`, after `copy`, in the family it already has, `SupportsModes`. |
| Whether `tree` stays in the minimum | 4 | It leaves now, because a minimum can grow only by breaking every storage. A storage without it answers `vfs.unsupported`. |
| How a thin storage would be served a derived verb | 4 | The three choices of the derived-verbs spec are recorded as: the traits are the one declaration of what a storage takes; the point reads stay the only requirement; a snapshot or a composed write is a later optional protocol. No verb is derived in 0.1.0. |
| How `cli` refuses a wrong argument | 5 | Through a table of its parameters, as the verbs do, so it answers a refused run with `vfs.invalid`. |
| Keywords a row, an answer, an `Entry` or an `Edge` does not have | 5 | Building a row, an answer, an `Entry` or an `Edge` in code raises. For a row or an answer, reading one from a payload stays lenient, so a newer peer's extra key still passes through. |
| Which sequences are taken | 5 | Every `Sequence` of strings but `str` and `bytes`, made a tuple once at the gate. A set and a generator are refused, because the answer's order follows the argument's. |
| What a count prints | 5 | `path:count` a line, as GNU `grep -c` prints for several files, for one file as for many. |
| What holds the surface after the release | 6 | The page is in the repository, so a removed name is a deleted line in a reviewed diff. A second frozen copy is not kept. |
| Whether a page may show a design that is not built | 7 | Yes, under `planned-api/` or with one marker line at its top that the reader sees and the test reads. Nowhere else. A page whose design has landed moves out in the same part: `sessions-and-turns.md` moves, and `policies-and-steps.md` is cut to what is unbuilt. |
| What a block needs that the site does not have | 7 | The marker names it: the network, `git`, an API key, or a server. A name a page takes for granted is made on the page instead. |
| The two notebooks | 7 | `search_walkthrough.ipynb` is rewritten and run in a test. `glob_residuation.ipynb` is removed, because it teaches private names. |
| What the first tutorial shows | 7 | What the cell shows in a notebook: a cell that ends in a bare answer shows its repr, so each of the 28 such cells on five pages wraps its call in `print`, and each stated output is regenerated from a run. |
| How the repeated verbs are documented | 8 | Each restated method carries a one-line docstring of its own that links to the one full contract, so the text is not kept five times. |
| Who receives a report, and in how long | 9 | GitHub's private reporting on the repository, with an acknowledgement in seven days and no promised date for a fix. The newest minor release is the supported one. Private reporting is off on the repository on 2026-12-25, and a person turns it on before part 9 is merged. |
| How the false heads of old specs are found | 10 | Part 10 makes the whole list before it edits, from the files each of pull requests 125 to 151 names, with a probe that opens every `spec.md`, `plan.md`, `part-*.md`, `overview.md` and numbered `NN-*.md`, whether or not its head says unbuilt. Each file the probe names is marked built, built in part or not built, with the evidence. One dated sentence at the head of each that is built names the pull request, and no other line changes. |
| The sync twin's import | 10 | The edge stays and its reason is written beside its entry in `tests/lint/allowlist.py`. The directory is closed by a note at its head. |
| Where the wheel is proven | 11 | In a job between the build and the upload, on the very files that will be uploaded. A wheel that fails is never published, and a version on PyPI cannot be replaced. The same job runs on a dispatch, and the release standard asks for a green dispatch of the very commit that will be tagged, so that the run on the tag repeats a result and does not find one. |
| What the tests run against | 11 | The checkout's tests, with `src/` out of the import path, and one first assertion that `vfs.__file__` is inside the installed package. |
| What is run again from the index | 11 | A short set on the newest and the oldest Postgres, by a dispatch that takes the version, since the full set has passed on the same bytes. The files' hashes are compared. |
| Notes for the release | 11 | `CHANGELOG.md`, written for 0.1.0 by hand from the surface page and grouped by audience. |
| Where the benchmark of R9 stands | 11 | Part 11 writes the script, `scripts/benchmark_release.py`, which prints the page. The page is `documentation/reference/benchmarks.md`, because the README links it and `context/` takes no new work. It is made after the tag, from the published wheel. |

## Cost at the reference deployment

| Part | Multiplier | Arithmetic | Verdict |
|---|---|---|---|
| 2 | per verb call | One stored column more in a statement already sent; no statement added. About 35 bytes a row in a served reply; at 100 rows a call and 150,000 calls a day, about 0.5 GB a day over all callers. INFERRED | Affordable, and a narrower `columns` drops it |
| 2 | per file write | No statement changes: a mutation's row carries no owner. The answer kept for a call sent with a `request_key` holds its nulls, so each row of it grows by 16 bytes before compression, 160 KB for a batch of 10,000 files | None that matters |
| 3 | per verb call | No statement and no stored byte. One comparison a principal named in a sentence | None |
| 4 | per verb call | One protocol check a call, as today, over four methods where the write family had ten. A family check is 2 Python calls once a storage class has passed it, whatever the family's size; only the first check of a class is smaller, 19 calls where it was 37 | None or a small gain |
| 5 | per batch | One pass to make a tuple of 10,000 paths, beside a statement that already takes them in chunks | None |
| 5 | per verb call | In process, a `read` of a bytes file now carries its body: 0.3 to 0.7 MB at the mean. Over MCP a `read` with no `columns` loads no bytes, as today | Affordable; a caller that wants no body names its columns |
| 6, 7, 8, 9, 10 | none | No path of a verb. 48 pages are run once a test run, over in-memory and local SQLite storages | None |
| 11 | none at run time | Five Postgres legs, one SQLite leg and five short legs a release and a rehearsal, and two short legs after it | None |

No part adds a table, an index, a lock or a stored column. `SCHEMA_FORMAT_VERSION` stays at 45 for this plan. No read waits on anything it does not wait on today.

## Earlier decisions this work reverses

- The roadmap's K9 criterion 3, which put `entry_id` on the rows of `stat` and `ls`. The `vid` is the identity a caller holds.
- K9 criterion 1, which retired the verb now named `exec`. Rulings 50 and 55 keep it.
- R5's dated freeze and the release standard's hold of fourteen days, dropped by the ruling of 2026-12-08.
- The minimum of four read methods, which becomes three.
- Decision 11 of [the row's owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md), which refused `entry_id` alone and kept every other unknown key ignored.
- D6's order, by which the legs ran only after a release was on the index.
- R9's place for the benchmark, a memo under `context/research/`.
- The README's instruction to install a pre-release, and the lint test that pins it.

## What is left out, and where it goes

| Work | Why | Where it stands |
|---|---|---|
| Golden tables of each verb's statements | Changes no public name and no answer | [Its own spec](../2026-11-25-each-kernel-verbs-access-path-is-a-reviewed-golden-table/spec.md), after 0.1.0 |
| The conformance tests split by operation (K9 criterion 5) | Changes nothing for a user | [Its own spec](../2026-11-25-the-conformance-battery-is-split-by-kernel-operation-with-no-test-lost/spec.md), after 0.1.0 |
| Clippy, rustfmt and a named toolchain for every crate | Its own spec says 0.1.0 does not need it | [The Rust gates](../2026-12-09-the-rust-gates-cover-every-crate-on-a-named-toolchain/spec.md) |
| Side files that once remained after a close | Seen once, not reproduced, and not looked into here | [Its own spec](../2026-12-04-the-kernel-stores-close-test-left-side-files-once-in-a-full-run/spec.md); it belongs with spec 9's failures |
| Serving a derived verb to a thin storage | Additive, once the minimum is the right one | [Its own spec](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), after 0.1.0 |
| A verb's arguments stated once | Internal, and its own three choices are not ruled | [Its own spec](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md) |
| Publishing the new site to its domain | Waits on a domain and a deploy key | [The placeholder spec](../../context/specifications/active/2026-11-14-a-release-or-a-manual-run-deploys-the-docs-from-this-repository-to-docs-vfs-dev.md). Until it lands the README links pages in the repository, which are readable there |
| Two tests that fail for a reason outside the code | They change nothing for a user | Each has its own spec: [the vector page tests](../2026-12-19-the-vector-page-tests-pass-under-coverage-of-one-module/spec.md) and [the close out of budget](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md). Part 11 runs the second on five legs, so it is built before the release if it fails there |
| Faster pull-request checks | Not part of the promise | Draft #152 |
| Rewriting the constitution and the mission | A change of principles is not a truing. Part 10 records what no longer matches the code | A spec of its own, if one is wanted |

## Choices to confirm

Each gives both sides, the side taken and the reason. The parts are cut on the side taken.

1. **Whether any row shows `entry_id`.** Shown on `stat` and `ls`, as K9 asks, or shown nowhere. Taken: nowhere. A field can be added in a patch release and cannot be taken back.
2. **What replaces the dated freeze.** A freeze with a hold, or the checked page with a rule. Taken: the page, and the rule that 0.1.x adds and never renames, removes or changes the meaning of a name, with a breaking change allowed only at 0.2.0 and noted. A patch adds no method to a protocol that already exists; it adds a new optional protocol, or an argument passed only to a storage that declares a trait for it. The tag is the freeze.
3. **Whether 0.1.x may change the stored format.** It may, with a migration, or it may not. Taken: it may not. A host can then take any patch release without touching its database, and the rule can be loosened later. If a fix needs a new column before 0.2.0, this is the choice that has to be reopened.
4. **The smallest surface of a storage.** `stat`, `ls`, `read` and `tree`, or without `tree`. Taken: without. Growing the minimum later breaks every storage; shrinking it later breaks a caller that relied on `tree` being there.
5. **Whether a change of name ranked "should" is in 0.1.0.** Taken: yes for all in this spec, since no beta follows. This is what puts parts 4 and 5 in the core.
6. **Whether `whoami` prints the id or the name.** The ruling of 2026-12-12 read broadly says the name. Taken: the id, with the name in sentences, because a line may feed `whoami` to a grant. The same side is taken for the owner column of `ls -l`, for `stat -c %U` and for a listed grant: each is read back by programs, and no table keeps a name to print there.
7. **The roadmap: trued in place, or retired in favour of the ten specs.** Taken: a dated note at its head says it is superseded, points to the ten specs and to the list of overturned criteria, and leaves the text as it was. A note is one deletion to undo. Part 10 builds this side; merging it confirms it.
8. **`AGENTS.md`'s two audiences.** Two, or the four of the ruling of 2026-12-08. Taken: four, with no other rule of that file changed. Part 10 builds this side; merging it confirms it.
9. **The 0.0.x releases on PyPI.** Yanked, or left. Taken: left as they are, and the README stops saying they are yanked. After 0.1.0 a plain install finds 0.1.0 either way. Yanking is an act on the account that a person makes.
10. **The older site on GitHub Pages.** Its workflow is removed with its sources, which leaves the last published copy standing until it is taken down in the repository's settings. Taken: remove the workflow, and list the taking down as a step for a person in the release standard.
11. **The classifier of 0.1.0.** Alpha, Beta or Production. Taken: Beta, which is what `scripts/bump_version.py` and its test already do at that version.
12. **The seven-day acknowledgement in `SECURITY.md`.** Seven days, or no number. Taken: seven days, because a reporter needs to know when silence is an answer. It is a promise that people keep. Part 9 writes seven days; merging it confirms it.
13. **What an `Entry` or an `Edge` does with a keyword it does not have.** Refuse `entry_id` alone and drop every other in silence, as decision 11 of the row's owner has it, or refuse every one. Taken: refuse every one. A refusal can be loosened in a patch release, and a key that was dropped cannot be refused in one.
14. **Whether the ten documented tables are part of the surface.** They are, as their pages promise, or the promise is withdrawn before the tag. Taken: they are. An operator's plain SQL is what those pages were built for, and until the tag the promise can still be withdrawn by editing three lines.

## Not checked

- Whether PyPI's trusted publishing is set up for this repository: the setting could not be read. Part 11's first step is a dry run that ends before the upload.
- Whether `docs.vfs.dev` or the older GitHub Pages site answers today: neither host could be reached.
- Three claims of the README, on directory copies across a mount and on where permissions are held, were run by part 10 on memory and SQLite: the first two hold, and the third is true of a mount's map alone.
- Nothing here was run on Postgres, and no test of the suite was run.
- The pages were run once, on Python as this checkout installs it, by a probe that is stricter than a reader; some of its faults are only lines wider than a page shows.
- How long the storage tests take from a wheel, on any leg.
- Which of the 235 heads that say unbuilt are false. Three were checked against the tree in the review; part 10 sorts the rest.
- Keywords passed to an `Entry` through `**fields`: the count above reads literal keywords alone. Part 5 runs the suite with the refusal in place.
- That each count above still holds after the parts of specs 3, 7 and 9 land. Each part counts again.

## One line

Names that are to change change now, one checked page lists them, every example runs, the standing pages say what is ruled, and the wheel that is published is the wheel that passed on Postgres.
