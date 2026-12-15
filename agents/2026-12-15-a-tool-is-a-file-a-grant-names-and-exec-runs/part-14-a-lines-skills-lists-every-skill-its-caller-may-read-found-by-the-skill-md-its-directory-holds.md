# A line's `skills` lists every skill its caller may read, found by the `SKILL.md` its directory holds

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 14 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it replaces the part 14 that stood before it: a view at `/.vfs/skills` over directories a host named, which a ruling of 2026-12-15 withdrew. That text is in this file's history at commit `97f14aaf`, and [its review](plan-reviews/part-14-plan-review.md) is kept as the record of a design that is not built. [A probe](probes/part_14_what_a_glob_for_skill_manifests_answers_and_what_it_reads.py) was run on `dev` for the facts below, and [its output](probes/part_14_the_command_output.md) is beside it.

## The outcome wanted

An agent types `skills` in a line and is shown every skill it may read, wherever each is stored.

- A skill is a directory that holds a well-formed `SKILL.md`. Nothing else marks it: no setting of the host, no reserved directory, no column.
- `skills` prints one line a skill: the directory's path, a tab, and the description from the manifest. `skills /team` looks beneath one directory, and `skills -n 20` stops at twenty.
- A skill is listed for a caller who may read its `SKILL.md`, and for no other. A skill a caller may not see is not told apart from one that is not there.
- A skill's files are ordinary files. They are written, granted, searched by `grep`, `glob` and `search`, and read by `cat`, where they are stored.
- Listing the skills costs by the number of skills, and not by the number of files in the corpus.

## Builds on

- The ruling of 2026-12-15, in two answers: "a properly formatted SKILL.md file is all that is needed to identify a skill, and they are searchable like any other file", and that the view is withdrawn and a command of the shell lets an authority see every skill it has at least read access on.
- [The plan](plan.md): the row of part 14, and choices 5 and 9, which this part changes.
- [Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md), decision 11, which moves `SKILL_MANIFEST` to `skills.py`, and decision 13, `Skill.to_entries(*, at=...)`. This part needs neither built: it reads the constant from wherever it lives.
- [Part 9](part-9-a-line-finds-a-command-word-on-path-and-starts-it-by-one-call-of-exec.md): a builtin is run with no file and is no candidate of the search of `PATH`, so `skills` is found as `glob` is.
- [A listing comes back a page at a time](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), built on `dev`: `glob` pages by `after` and `limit` in path order.
- The Agent Skills format the `Skill` type holds to (`src/vfs/skills.py:3-5`): a manifest is YAML frontmatter with a `name` and a `description`, and the `name` is the name of its directory.
- [AGENTS.md](../../AGENTS.md): the reference deployment, "A read must cost in proportion to what it returns, never to the corpus", and "Never design toward a hard scale cap".

## Terms

- **Manifest**: a file named `SKILL.md`.
- **Well-formed**: a manifest whose text `manifest_head` answers a head for (decision 3).
- **Skill**: a directory that holds a well-formed manifest whose `name` is the directory's name.
- **Candidate**: a file named `SKILL.md` that `glob` shows the caller. It is a skill's manifest or it is not.
- **Head**: the first `SKILL_HEAD_BYTES` of a manifest, which is what the listing reads.
- **Host program**: a builtin of the shell that vfs runs itself, by a call or two of public verbs as the caller (`src/vfs/shell/programs.py:1-14`).

## What the code does today

Run by the probe on the work branch, built on `dev` at `c279eb26`, on SQLite. Nothing was run on Postgres.

- **No command lists skills.** `skills` in a line answered status 127, "command not found". `type glob` printed `glob is a shell builtin`. The host programs are one table, `PROGRAMS` (`src/vfs/shell/programs.py:313`), whose names the host hands the shell (`src/vfs/shell/host.py:273`), and their manuals are `VERB_MANUALS` (`src/vfs/shell/manuals.py:25`).
- **`glob SKILL.md` already finds every candidate a caller is shown.** As the system it answered eight files named `SKILL.md` in two mounts, at any depth. As a named caller it answered seven: the one beneath a directory that caller holds nothing at was absent, with no error. A deleted manifest, a directory named `SKILL.md` (with `kind="file"`), a file named `skill.md` and everything beneath `/.vfs` were not answered. Scoped to `/team` it answered that mount's alone. Paged at `limit=2` and drained by the key, it equalled the sorted whole.
- **A `glob` row does not say whether the caller may read.** `can_read` was asked for and came back unset on every row. The row of a manifest the caller may only list was answered.
- **A batch `read` with a range reads the heads.** One `read` of the seven paths with `range=(0, 8192)` answered six rows of text and one `vfs.permission_denied`, for the manifest the caller may only list. A body longer than the range came back cut at 8,192 bytes. A range that ended inside a character came back with the whole character.
- **Nothing parses a manifest.** `Skill` renders one (`src/vfs/skills.py:157`) and reads none. Its rules are `NAME_PATTERN`, `NAME_MAX` 64, `DESCRIPTION_MAX` 1,024 and no angle bracket (`src/vfs/skills.py:35-42`).
- **A `glob` for a name reads every file row of the corpus.** The storage's statement for `glob SKILL.md` compares the name by `LIKE` (`src/vfs/storage/backends/database/reads.py:961`), though the arm knows the leaf is a whole literal (`NameFact`, `src/vfs/storage/backends/database/pathterms.py:89`). SQLite's plan for it, with 2,000 and with 20,000 other files, was a seek of every row of kind `file` and a sort: `SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY`. No index of the table leads with the name (`src/vfs/models/rows.py:494-509`).
- **With the name compared by `=` and an index on `(name, path)` of the live rows, the plan is one seek.** `SEARCH vfs_entries USING INDEX probe_name_path (name=?)`, with no sort. With the `LIKE` as issued the same index was not used. An index of the live rows named `SKILL.md` alone was used by neither form, since the statement binds the name.
- **`vfs.skills` sits above the shell in the layer ladder.** It is on the rung of `vfs.session`, and `vfs.shell` is three rungs beneath (`tests/lint/test_code_shape.py:64-101`). It imports `vfs.models` and `vfs.paths` alone (`src/vfs/skills.py:30-31`).
- **A line's budget counts a host program's calls.** `verb_calls` is 10,000 by default, and every verb a host program calls is counted against it (`src/vfs/shell/budgets.py:20-23`).

## The problem

An agent that is to use skills must first learn which exist. The files are findable today, by `glob -t f SKILL.md`, but that answer is not the answer wanted, in three ways.

- It lists files, and a file named `SKILL.md` need not be a skill. The agent must read each one to learn what it is for.
- It lists a manifest the caller may see but not read.
- It reads every file row of the corpus on every call. At ten million files a listing an agent runs at the start of a session is a scan of the table each time.

## Decisions

### What is withdrawn

1. **No view is served and no directory is named.** The constructor takes no `skill_paths`, `/.vfs/skills` is an ordinary absent path beneath the meta root, and `src/vfs/skill_view.py` is not made. Reason: the ruling of 2026-12-15. A view was a second name for files that already have one, and it needed a rule for every verb at the second name.

### What a skill is

2. **A skill is a directory that holds a file named `SKILL.md` whose text is a well-formed manifest.** It may be at any depth, on any mount. The name is compared exactly: `skill.md` is no manifest. Nothing is stored that says a directory is a skill. Reason: the ruling. A skill is then installed by an ordinary write, moved by `mv`, shared by a grant and removed by `rm`, with no second record to keep true.
3. **`vfs.skills.manifest_head(text)` says whether a text is well-formed.** It answers a `ManifestHead`, which holds `name` and `description`, or `None`. A text is well-formed where all of these hold: its first line is `---`; a later line `---` closes the frontmatter; the frontmatter is a YAML mapping, read by `yaml.safe_load`; `name` is a `str` that matches `NAME_PATTERN` and is at most `NAME_MAX` characters; `description` is a `str` that is not blank and is at most `DESCRIPTION_MAX` characters; and neither holds an angle bracket. No other key is read. The function never raises. Reason: these are the rules the `Skill` type holds its own fields to, so a manifest `Skill.render_manifest` wrote is well-formed, and a test holds that. An angle bracket is refused for the reason the type gives: a description is put before a model.
4. **The directory's name is the manifest's `name`.** A manifest whose `name` is not the name of the directory that holds it is not a skill. A `SKILL.md` at the root of a mount is therefore none. Reason: the format requires it, and it is the narrower side: listing such a manifest later adds lines, and ceasing to list one would remove them. This is choice 1.
5. **`vfs.skills` moves down the ladder.** It moves from the rung of `vfs.session` to the rung of `vfs.results`, which its two imports allow, so the shell may import it. Reason: the grammar of a manifest has one home, and the shell is beneath the rung it stands on today.

### The command

6. **`skills` is a host program of the shell.** `PROGRAMS` gains the name and `VERB_MANUALS` its manual. It is a builtin at no path, as `glob` is: `type skills` prints `skills is a shell builtin`, and `skills --help`, `help skills` and `man skills` print the manual. It is not a file of `/.vfs/bin` and `exec` runs nothing for it. No method is added to the file system classes. Reason: the ruling asks for a command of the shell. A method can be added later and cannot be taken back; this is choice 2.
7. **`skills [-n MAX] [--files-from=FILE] [PATH]...` prints one line a skill.** A line is the absolute path of the skill's directory, a tab, and the description with each run of white space made one space. The lines are in path order. With no `PATH` every mount is looked in, and each `PATH` is a root as it is for `glob`. `-n MAX` prints at most `MAX` skills. `--files-from=FILE` reads more roots, one a line, and `-` is standard input. `--help` and `--version` are as for every host program, and any other option is a misuse. The exit status is 0 where a skill was printed, 1 where none was, and 2 on trouble or misuse. Reason: the shape of the programs that find. The path is first, so `skills | cut -f1` is a list another program reads by `--files-from=-`.
8. **A listing is pages of two calls.** For each page the program calls `glob("SKILL.md", kind="file", paths=<the roots>, after=<the key>, limit=SKILL_PAGE)` as the caller, with `SKILL_PAGE` 100. It then calls `read(paths=<the page's paths>, range=(0, SKILL_HEAD_BYTES))` as the caller, with `SKILL_HEAD_BYTES` 8,192, and puts each row's text to `manifest_head`. It prints the skills of the page and asks for the next page with the key, until `glob` answers no key or `MAX` skills are printed. Reason: one call finds a page of candidates and one reads them, whatever the page holds. The two numbers are sizes of a page and bound nothing a caller can store.
9. **A frontmatter longer than the head is read whole.** Where a head begins with `---` and holds no closing line, the manifest is read again with no range, all such manifests of a page in one more `read`. Reason: a manifest is well-formed by its text and not by its length, so no bound of the listing decides what a skill is. Run by the probe: a description of 10,000 bytes did not close within 8,192.
10. **The caller's own rights decide every line.** Both calls are made as the caller of the line. A candidate `glob` does not show the caller is not asked about. A manifest whose `read` answers `vfs.permission_denied` or `vfs.not_found` is skipped, with no word and no change of the exit status: the first is a skill the caller may list and not read, and the second was deleted between the two calls. A skill the caller may not see therefore changes no byte of the output, no status and no count of calls. Any other error is trouble: it is printed as `skills: PATH: reason`, the other skills are still printed, and the status is 2. A caller with no name is answered as `glob` and `read` answer it. Reason: the ruling's "at least read access"; and `read` is the one proof of it, since a row of `glob` does not carry `can_read`.
11. **A candidate that is no skill is skipped with no word.** A manifest that is not well-formed, or whose `name` is not its directory's, prints nothing and changes no status. Reason: a file named `SKILL.md` is lawful for any use, and a line to a model for each would be noise. An author who asks why a skill is not listed reads the rules in the manual; a diagnostic is out of this part.
12. **A deleted skill and everything beneath `/.vfs` are not listed.** Reason: `glob` answers neither unless its pattern names the meta root, and the pattern here does not.
13. **A page that `glob` cut is followed by its key, and a listing that cannot go on says so.** Where a page carries a truncation warning and a key, the program goes on from the key. Where it carries the warning and no key, the program prints what it has, prints the verb's words to standard error as `glob` does, and exits 2. A line that spends its `verb_calls` ends as any line does. Reason: an answer that is short and says nothing would be taken for the whole.

### The storage

14. **A `glob` arm whose leaf is a whole literal name compares the name by equality.** Where the arm's `NameFact` is a whole name and the call does not fold case, the term `name = :text` is added beside the arm's `LIKE`. No answer changes: the `LIKE` of a literal with its escapes is that equality. Reason: run by the probe, the engine seeks an index by a name it is given by `=` and by none it is given by `LIKE`.
15. **The live rows gain an index on `(name, path)`.** It is declared beside the two live indexes (`src/vfs/models/rows.py:508-509`) and holds no deleted row. With decision 14, a page of `glob` for a name is one seek by the name, read in path order, with the key as a range of the same index and no sort. Reason: run by the probe on SQLite, the plan with both is `SEARCH ... USING INDEX (name=?)`, and without either it is every file row and a sort. It serves every `glob` and every served `find -name` for a whole name, and not this command alone. The other index, of the rows named `SKILL.md` only, costs a write nothing and was used by no plan, since the name is bound. This is choice 3.
16. **The part lands as two pull requests, and follows no other part.** The first is decisions 14 and 15: it changes no answer, and is green alone. The second is the parser, the move of `vfs.skills` and the command. Reason: the storage change is useful and testable by itself, and the command is not affordable without it.

## Cost

At the [reference deployment](../../AGENTS.md) there are 10,000,000 files, 150,000 verb calls a day and about 1,050,000 writes a day. `S` is the number of candidates the caller is shown beneath the roots.

- **A listing** is `ceil(S / 100)` pages, each one `glob` and one `read`, and a third call for a page that holds a long frontmatter. A deployment of 300 skills is three pages and six calls. With `-n 20` it is one page.
- **A page of `glob`**, after decisions 14 and 15, is one seek of the name index and reads about the rows it answers. For a caller with a partial view the storage judges each candidate against the view, so the cost follows the candidates and not the rows shown. Before those decisions it is every file row of the corpus: at 10,000,000 files, and one listing a session at 2 to 5 sessions a user a day, 2,000 to 5,000 listings a day would each read the table, and each would end at the verb's wall of 10 seconds with a cut answer. That is why the index is in this part and not left for later.
- **A page of `read`** is at most 100 heads of at most 8,192 bytes: under 1 MB held for a page, and no body past the head but for decision 9.
- **Per write**: one more index entry for each row made, deleted or renamed. That is about 1,050,000 entries a day at the centre, each in a place of the index that no other write shares, so no row is a point of contention. An overwrite changes neither column. What an overwrite costs the index on Postgres was not measured.
- **Size**: one entry a live row, 10,000,000 of them, each a name and a path. It was not measured; the live path index is the nearest thing on `dev`, and this one is larger by a name a row.
- **Per index visit, per corpus and per lock**: nothing. No pass reads the index, and no lock is taken that a write does not already take.
- **A line's budget**: a listing of `S` candidates spends about `S / 50` of the 10,000 `verb_calls` a line has by default, so one line lists about 500,000 candidates before the budget ends it. That is the line's bound and not a bound of this part.

## Left as it is

- A skill's files are ordinary rows. Their rights, versions, index entries and trash are the storage's. `grep`, `glob`, `find` and `search` find them as they find any file.
- `glob -t f SKILL.md`, which still prints every candidate, well-formed or not.
- The `Skill` type and `render_manifest`. Part 2 gives `to_entries` its `at=`.
- `exec`: a script a skill carries is run where it is stored, by part 8, under the rights and the executable bit of its own row.
- The meta root. Nothing is added beneath `/.vfs`.
- The shell's own code. A host program is named to it by the host, and no change of the crate is made.

## Tests

Each is written first and seen failing. Counts are calls, statements and plan steps, never clocks.

The manifest:

- `tests/test_skills.py::test_manifest_head_reads_what_render_manifest_writes`: for skills with and without a license, a compatibility line, metadata and a body, the head's `name` and `description` are the skill's.
- `tests/test_skills.py::test_manifest_head_answers_none_for_each_malformed_text`: no first `---`; no closing line; text that is not YAML; a frontmatter that is a list; no `name`; a `name` that is no `str`, that breaks the grammar, and that is 65 characters; no `description`; one that is blank, that is no `str`, and that is 1,025 characters; an angle bracket in either. Each answers `None` and none raises.
- `tests/lint/test_code_shape.py`: the table `LAYERS` holds `vfs.skills` on the rung of `vfs.results`; the lint that reads it is the test.

The storage, first pull request:

- `tests/storage/database/test_reads.py::test_a_whole_literal_leaf_is_compared_by_equality`: the statement of `glob("SKILL.md")` holds an equality on the name; those of `glob("SKILL.*")`, of `glob("*.md")` and of a call that folds case hold none.
- `tests/storage/database/test_reads.py::test_a_literal_name_with_like_characters_answers_as_before`: files named `a_b.md`, `axb.md` and `a%b.md`; `glob("a_b.md")` answers the first alone.
- `tests/storage/database/test_statistics.py::test_a_page_of_a_name_glob_is_one_seek_of_the_name_index`: on SQLite, with 2,000 and with 20,000 other files, `EXPLAIN QUERY PLAN` of the page's statement names the new index and holds no temporary b-tree.
- `tests/storage/test_conformance.py::test_a_page_of_a_name_glob_reads_rows_by_the_page`, on the engine legs: on Postgres, `EXPLAIN (ANALYZE, FORMAT JSON)` of a page of 5 among 10 manifests reads the same number of rows with 2,000 other files as with 20,000.
- The suite of `glob` that is on `dev` passes with no test changed.

The command, second pull request, on the probe's tree of two mounts:

- `tests/shell/test_programs.py::test_skills_prints_one_line_a_skill_the_caller_may_read`: as a named caller, three lines in path order, each a directory, a tab and a description; a description written over two lines is one line; as the system, the skills that caller may not read as well. Exit 0.
- `tests/shell/test_programs.py::test_skills_skips_a_candidate_that_is_no_skill`: a manifest with no frontmatter, one whose `name` is not its directory's, a directory named `SKILL.md`, a file named `skill.md` and a `SKILL.md` at the root of a mount print nothing, on either stream.
- `tests/shell/test_programs.py::test_a_skill_the_caller_may_not_see_changes_nothing`: two file systems that hold the same grants and postures and differ by one skill the caller holds nothing at, and two that differ by one the caller may only list. Equal standard output, standard error and status; for the first pair, equal counts of calls on each storage.
- `tests/shell/test_programs.py::test_skills_lists_no_deleted_skill_and_nothing_beneath_the_meta_root`.
- `tests/shell/test_programs.py::test_skills_is_two_calls_a_page`: with 250 skills, three calls of `glob` and three of `read`, read from a spy; with `-n 5`, one of each and five lines.
- `tests/shell/test_programs.py::test_a_frontmatter_longer_than_the_head_is_read_whole`: one more `read`, of that path alone, and the skill is listed.
- `tests/shell/test_programs.py::test_skills_looks_beneath_the_roots_it_is_given`: `skills /team`, two roots, and `--files-from=-`; a root that is not there is trouble for that root beside the lines of the other.
- `tests/shell/test_programs.py::test_skills_follows_a_cut_page_by_its_key_and_says_when_it_cannot`: a `glob` made to answer a warning and a key, and one made to answer a warning and no key, which prints what it has, the verb's words and status 2.
- `tests/shell/test_programs.py::test_skills_prints_trouble_and_the_rest`: a mount whose storage answers `vfs.unavailable.backend`.
- `tests/shell/test_programs.py::test_skills_answers_a_caller_with_no_name_as_glob_does`: beneath a posture of `none` and beneath `read`.
- `tests/shell/test_programs.py::test_skills_misuse_manual_and_type`: an unknown option and a count that is no number are status 2 with the usage line; `--help`, `help skills` and `man skills` print one manual; `type skills` prints `skills is a shell builtin`.
- `tests/shell/test_programs.py::test_skills_with_none_to_print_exits_one`.

## Scope

In, first pull request: `src/vfs/models/rows.py` (the index); `src/vfs/storage/backends/database/reads.py` (the equality); the three storage tests.

In, second pull request: `src/vfs/skills.py` (`ManifestHead`, `manifest_head`, and the module's docstring, which says a skill is found by its path); `src/vfs/shell/programs.py` and `src/vfs/shell/manuals.py`; `tests/lint/test_code_shape.py`; the documentation named below; and the tests named. `scripts/docs.sh check` is run beside `scripts/ci.sh`, since docstrings change.

Out, and where each goes:

- The view at `/.vfs/skills` and the constructor's `skill_paths`: withdrawn by the ruling.
- A method of the file system classes that lists skills: choice 2.
- A diagnostic for a manifest that is not well-formed, and an option that prints other fields or another format.
- A list of skills made for a model's prompt. A host runs the line and uses its output.
- Ranked search over skills. `search` ranks a skill's files as it ranks any file.
- `Skill.to_entries(at=...)` and the end of `/.agents`: part 2.

## What the docs must say

- A how-to page, "Give an agent skills", under `documentation/how-to/`: a skill is a directory with a well-formed `SKILL.md`, stored anywhere; installing one with `Skill(...).to_entries(at=...)` and an ordinary write; `skills` in a line, and `cat` of the manifest it names; that a caller is shown a skill it may read, so a skill is opened by a grant where it is stored; that the directory's name is the manifest's `name`; and that `grep`, `glob` and `search` find a skill's files as any file.
- `documentation/reference/shell.md`: `skills` in the table of host programs, with its usage, its output and its exit statuses.
- The Python reference: `manifest_head` and `ManifestHead`, from their docstrings.
- The glossary gains "skill" and "manifest".
- `README.md`: one line that shows `skills` in a line.

## Earlier decisions this reverses

- **This part's own earlier text**, whole: the constructor's `skill_paths`, the head `/.vfs/skills`, the winner among containers, the rewrite of paths, and its thirty decisions. None is built. Kept from it: that a caller is shown what its own rights show, that a hidden skill is answered as an absent one, that a name is held to the grammar of a skill's name, and the move of `vfs.skills` down the ladder.
- **[The program and skill views](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), decisions 5 and 6**: the skill view and its paging are not built.
- **The plan's choice 9**, in part: `/.vfs/skills` is not a directory of the root. `/.vfs/bin` and `/.vfs/mcp` are as it has them.
- **The plan's choice 5**: the question was whether the skills view is in 0.1.0. There is no view; the command is part 14.
- **The plan's order**: part 14 followed parts 2, 3 and 4, and now follows none.
- **`vfs.skills`' docstring**: "discovery is by path, never by kind" (`src/vfs/skills.py:15-17`). Discovery is by the manifest.
- **The ladder**: `vfs.skills` leaves the rung of `vfs.session`.

## Not checked

- Nothing of this part is built. The probe ran `glob`, `read` and a line on `dev`, a sketch of the parser, and SQLite's plans for the statement as issued and with the name compared by `=`, the second made by editing the statement's text.
- No Postgres leg was run. That Postgres seeks the new index for a bound name, and reads it in path order with no sort, is expected and was not run; the conformance test named above is what holds it.
- How a database made before the index gains it was not read. The design is unreleased and has no database to migrate.
- What the index costs a write, and its size, were not measured on either engine.
- That a `glob` over many roots pages by `after` and `limit` was run by the review of this part's earlier text and not by this probe.
- `yaml.safe_load` on a head of 8,192 bytes written to be slow to parse was not run. The head bounds what is parsed but for decision 9, where the body is the caller's own to read.
- That naming a host program in `PROGRAMS` and `VERB_MANUALS` is all the shell needs was read (`src/vfs/shell/host.py:273`) and not run.
- How often an agent lists skills is not measured. The Cost's 2,000 to 5,000 listings a day is one a session, an assumption.
- No test suite, no lint of `src/` and no docs build was run for this part.

## Choices to confirm

1. **Whether the directory's name must be the manifest's `name`.** The side taken: it must, as the format says, and a manifest that disagrees is not listed (decision 4). The other side lists any well-formed manifest and prints the directory it is in, so a folder named `Pdf_Tools` whose manifest says `pdf-tools` is a skill.
2. **Whether the listing is also a method of the file system.** The side taken: it is a command of the shell alone (decision 6). The other side adds `fs.skills(...)`, which answers rows a host can use without a line, and is one more public name to keep.
3. **Which index serves a `glob` by name.** The side taken: `(name, path)` of every live row, which serves every such `glob` and costs every write an entry (decision 15). The other side indexes the rows named `SKILL.md` alone, which costs a write nothing, and needs the statement to hold that name as a literal, a special case in the builder of `glob`.
4. **What a line prints.** The side taken: the directory, a tab and the description (decision 7). The other side prints paths alone, as `glob` does, with an option for the description.
5. **Whether a candidate that is no skill is reported.** The side taken: it is skipped with no word (decision 11). The other side prints one line to standard error for each, which tells an author why a skill is missing and tells every agent about every stray file.

## One line

A skill is a directory whose `SKILL.md` is well-formed and names it; `skills` in a line finds the candidates by one `glob` a page, reads their heads by one `read` as the caller, and prints the path and description of each the caller may read, over an index that makes the `glob` cost by the skills and not by the corpus.
