# A line's `skills` lists every skill its caller may read, found by the `SKILL.md` its directory holds

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-14-plan-review-2.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 14 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it replaces the part 14 that stood before it: a view at `/.vfs/skills` over directories a host named, which a ruling of 2026-12-15 withdrew. That text is in this file's history at commit `97f14aaf`, and [its review](plan-reviews/part-14-plan-review.md) is kept as the record of a design that is not built. [A probe](probes/part_14_what_a_glob_for_skill_manifests_answers_and_what_it_reads.py) was run on `dev` for the facts below, and [its output](probes/part_14_the_command_output.md) is beside it. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 12 now leaves out `/tmp` and decision 19 gains a fourth fault for it, decision 15 moves the format number from 41 to 42, and choice 10 is new. The probe was run again on the merged tree and printed what it printed before, but for one line: "2,000 other `.md` files and 10 manifests; a page of 5 was 10 statements", where it printed 8. The query plans, and the figure at 20,000 files, 2 statements, are as they were. The restated decisions and the new choice have not been reviewed.

## The outcome wanted

An agent types `skills` in a line and is shown every skill it may read, wherever each is stored.

- A skill is a directory that holds a well-formed `SKILL.md`. Nothing else marks it: no setting of the host, no reserved directory, no column.
- `skills` prints one line a skill: the directory's path, a tab, and the description from the manifest. `skills /team` looks beneath one directory, and `skills -n 20` stops at twenty.
- `skills --check PATH` says whether a manifest is well-formed, and where it is not it prints one line for each rule it breaks:

    ```
    $ skills --check /team/skills/quarterly-report
    /team/skills/quarterly-report/SKILL.md: ok
    $ skills --check /home/ann/skills/tidy-notes
    /home/ann/skills/tidy-notes/SKILL.md: name: must be lower-case letters, digits and single hyphens
    /home/ann/skills/tidy-notes/SKILL.md: name: must be the name of its directory, `tidy-notes`
    /home/ann/skills/tidy-notes/SKILL.md: description: is missing
    ```

    That manifest holds `name: Tidy Notes` and no `description`.

- A reference page states the format of a skill in full, with an example and with each line the check prints beside what mends it.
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
- **Well-formed**: a manifest whose text `manifest_head` answers a head for (decision 3). Its frontmatter closes within `SKILL_FRONTMATTER_BYTES`.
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
- **`vfs.skills` sits above the shell in the layer ladder.** It is on the rung of `vfs.session`, and `vfs.shell` is three rungs beneath (`tests/lint/test_code_shape.py:64-101`). At `29591618` it is four rungs beneath: the rung of `vfs.session_guard` and `vfs.rewind` stands between `vfs.caller_rights` and `vfs.base` (`tests/lint/test_code_shape.py:90-94`). It imports `vfs.models` and `vfs.paths` alone (`src/vfs/skills.py:30-31`).
- **A line's budget counts a host program's calls.** `verb_calls` is 10,000 by default, and every verb a host program calls is counted against it (`src/vfs/shell/budgets.py:20-23`).

## The problem

An agent that is to use skills must first learn which exist. The files are findable today, by `glob -t f SKILL.md`, but that answer is not the answer wanted, in three ways.

- It lists files, and a file named `SKILL.md` need not be a skill. The agent must read each one to learn what it is for.
- It lists a manifest the caller may see but not read.
- It reads every file row of the corpus on every call. At ten million files a listing an agent runs at the start of a session is a scan of the table each time.

## Decisions

### What is withdrawn

1. **No view is served and no directory is named.** The constructor takes no `skill_paths`, `skills` is not one of the names the root keeps, by part 2's decision 1, and `src/vfs/skill_view.py` is not made. Reason: the ruling of 2026-12-15. A view was a second name for files that already have one, and it needed a rule for every verb at the second name.

### What a skill is

2. **A skill is a directory that holds a file named `SKILL.md` whose text is a well-formed manifest.** It may be at any depth, on any mount. The name is compared exactly: `skill.md` is no manifest. Nothing is stored that says a directory is a skill. Reason: the ruling. A skill is then installed by an ordinary write, moved by `mv`, shared by a grant and removed by `rm`, with no second record to keep true.
3. **`vfs.skills.manifest_head(text)` says whether a text is well-formed.** It answers a `ManifestHead`, which holds `name` and `description`, or `None`. A text is well-formed where all of these hold: its first line is `---`; a later line `---` closes the frontmatter, and that line ends within the first `SKILL_FRONTMATTER_BYTES`, 65,536, bytes of the text as UTF-8; the frontmatter is a YAML mapping; `name` is a `str` that matches `NAME_PATTERN` and is at most `NAME_MAX` characters; `description` is a `str` that is not blank and is at most `DESCRIPTION_MAX` characters; and neither holds an angle bracket. No other key is read. These fix the rest.

    - **The loader.** The frontmatter is loaded by `yaml.load` with `yaml.CSafeLoader`, and by `yaml.SafeLoader` where the C loader is not built. `manifest_head` answers `None` for any `Exception` the loader raises: run by the review, a loader raises `RecursionError` and `ValueError` as well as `yaml.YAMLError`. It raises nothing itself.
    - **A line** ends at a line feed, and one carriage return before it is not part of the line, so a manifest with CRLF line ends is read as one with LF.
    - **A byte-order mark.** A text that begins with U+FEFF is not well-formed.
    - **The closing line** is a whole line: in a text cut short of its body, a `---` with no line feed after it closes nothing.
    - **The types.** `name` and `description` are read as YAML reads them, so a `name` YAML types as a number, a boolean, a null or a date is not a `str` and the manifest is not well-formed; the manual says to quote such a name. Of a repeated key the last value is read.

    Reason: these are the rules the `Skill` type holds its own fields to, so a manifest `Skill.render_manifest` wrote is well-formed, and a test holds that. An angle bracket is refused for the reason the type gives: a description is put before a model. The bound is a budget on one untrusted text, as `FILES_FROM_BYTES` is: `name` and `description` are at most 64 and 1,024 characters, so a frontmatter that holds them and does not close in 64 KiB is no manifest a listing should pay for. It is choice 6.
4. **The directory's name is the manifest's `name`.** A manifest whose `name` is not the name of the directory that holds it is not a skill. A `SKILL.md` at `/` is therefore none, since `/` has no name. A `SKILL.md` at the root of a mount at `/team` is a skill where its `name` is `team`: the name is read from the path the caller is shown. Reason: the format requires it, and it is the narrower side: listing such a manifest later adds lines, and ceasing to list one would remove them. This is choice 1.
5. **`vfs.skills` moves down the ladder.** It moves from the rung of `vfs.session` to the rung of `vfs.results`, which its two imports allow, so the shell may import it. Reason: the grammar of a manifest has one home, and the shell is beneath the rung it stands on today.

### The command

6. **`skills` is a host program of the shell.** `PROGRAMS` gains the name and `VERB_MANUALS` its manual. It is a builtin at no path, as `glob` is: `type skills` prints `skills is a shell builtin`, and `skills --help`, `help skills` and `man skills` print the manual. As this part was first written it was no file of `/bin` and `exec` ran nothing for it; by the ninth ruling of 2026-12-15 every name of `PROGRAMS` is an entry of `/bin`, so once part 19 lands `/bin/skills` is listed, reads as this manual, and is run by `exec`, with no change here. No method is added to the file system classes. Reason: the ruling asks for a command of the shell. A method can be added later and cannot be taken back; this is choice 2.
7. **`skills [-n MAX] [--files-from=FILE] [PATH]...` prints one line a skill.** A line is the absolute path of the skill's directory, a tab, and the description with each run of white space made one space. The name is given no field of its own: by decision 4 it is the last name of the path. Each character of the description from U+0000 to U+001F and from U+007F to U+009F is written as a space before the runs are joined; part 11's decision 33 cleans a peer's words for the same reason, and this range is wider because a description is one line. With no `PATH` every mount is looked in, and the lines are in path order. Each `PATH` is a root as it is for `glob`. With more than one root the roots are taken one after another, in the order given, and the lines are in path order beneath each; a root named twice, or beneath another, is listed again, as `find` lists it. `-n MAX` prints at most `MAX` skills. `--files-from=FILE` reads more roots, one a line, and `-` is standard input. `--help` and `--version` are as for every host program, and any other option is a misuse. The exit status is 0 where a skill was printed, 1 where none was, and 2 on trouble or misuse. Reason: the shape of the programs that find. The path is first, so `skills | cut -f1` is a list another program reads by `--files-from=-`.
8. **A listing is pages of two calls.** For each page the program calls `glob("SKILL.md", kind="file", paths=<one root, or none>, after=<the key>, limit=SKILL_PAGE)` as the caller, with `SKILL_PAGE` 100. No call hands `glob` more than one root, so every page is one arm. It then calls `read(paths=<the page's paths>, range=(0, SKILL_HEAD_BYTES))` as the caller, with `SKILL_HEAD_BYTES` 8,192, and puts each row's text to `manifest_head`. The heads of a page are parsed in one hop to the offload pool, by `call_offloaded(offload_pool(), ...)`, as a long list of paths is (`src/vfs/shell/invocation.py:472`): run by the review, one head of 8 KB costs up to 72 ms in the Python loader and 19 ms in the C loader, and a page is 100 heads. It prints the skills of the page and asks for the next page with the key, until `glob` answers no key, and then goes on to the next root, or until `MAX` skills are printed. Reason: one call finds a page of candidates and one reads them, whatever the page holds. The two numbers are sizes of a page and bound nothing a caller can store.
9. **A frontmatter is read to `SKILL_FRONTMATTER_BYTES`, and no further.** Where a head begins with `---`, holds no closing line and is shorter than its body, which the row's `size_bytes` says, the manifest is read once more with `range=(0, SKILL_FRONTMATTER_BYTES)`, all such manifests of a page in one `read`, and parsed in the same hop. A frontmatter that does not close in that range is not well-formed, by decision 3, and the candidate is skipped as decision 11 skips any other. Reason: the first text read such a body whole, and the review ran it: a body of any size was loaded, a hundred a page, and a frontmatter of 1.2 MB took 5.6 seconds to parse. The bound is the one decision 3 gives a manifest, so the listing reads exactly what decides a skill. Run by the probe: a description of 10,000 bytes did not close within 8,192.
10. **The caller's own rights decide every line.** Both calls are made as the caller of the line. A candidate `glob` does not show the caller is not asked about. A manifest whose `read` answers `vfs.permission_denied` or `vfs.not_found` is skipped, with no word and no change of the exit status: the first is a skill the caller may list and not read, and the second was deleted between the two calls. An error of either kind is skipped whatever path it names: run by the review, a `read` names the nearest absent directory and not the manifest. A `read` that answers a `truncated` warning left paths out: the program reads the paths that have no row and no error in a further `read`, and where a `read` of one path is still cut it prints the verb's words and exits 2. A path of a page that then has no row and no error is skipped too. A skill the caller may not see therefore changes no byte of the output, no status and no count of calls. Any other error is trouble: it is printed as `skills: PATH: reason`, the other skills are still printed, and the status is 2. A caller with no name is answered as `glob` and `read` answer it. Reason: the ruling's "at least read access"; and `read` is the one proof of it, since a row of `glob` does not carry `can_read`.
11. **A candidate that is no skill is skipped with no word.** A manifest that is not well-formed, or whose `name` is not its directory's, prints nothing and changes no status. Reason: a file named `SKILL.md` is lawful for any use, and a line to a model for each would be noise. An author who asks why a skill is not listed runs `skills --check` on it, by decisions 17 to 20; the listing itself stays silent.
12. **A deleted skill, everything beneath a view of the root, and everything beneath `/tmp` are not listed.** A `glob` that names no scope answers no deleted row and no row at or beneath `/trash`, `/bin` or `/mcp`, by part 2's decision 11, and the pattern here names none. `/tmp` is left out by the program in the same way: a row of `glob` at or beneath `/tmp`, by `beneath_tmp` (`src/vfs/paths.py:833` at `29591618`), is dropped before the `read`, and a root at or beneath `/tmp` is not looked in and is no trouble. `skills --check` of a path at or beneath `/tmp` makes no call and prints decision 19's fourth fault. This holds for every caller, a call through the session that owns the folder included: at `29591618` such a call holds every rung beneath its folder (`src/vfs/storage/backends/database/rights.py`, `Resolution.through`), so without this rule `skills` in a line of that session would list a skill stored there. Reason: a session's folder is temporary and ends with its session, so a skill stored there is not one to offer, to that session or to anyone. It is choice 10.
13. **A page that `glob` cut is followed by its key, and a listing that cannot go on says so.** Where a page carries a truncation warning and a key, the program goes on from the key. Where it carries the warning and no key, the program prints what it has, prints the verb's words to standard error as `glob` does, and exits 2. A line that spends its `verb_calls` ends as any line does. Reason: an answer that is short and says nothing would be taken for the whole.

### The storage

14. **A `glob` arm whose leaf is a whole literal name compares the name by equality.** Where the leaf of an arm's canonical pattern is a whole literal, by the rule `pathterms` reads a `NameFact` with, and the call does not fold case, the arm carries `name = :text`. `pattern_arm` is handed a `GlobFilter`, so the fact is read from `glob.pattern`; the arms `grep` builds for its globs carry it too. A name arm sends the equality in place of its `LIKE`, which for a whole literal is the same test, and keeps eight binds; a path arm sends it beside the `LIKE` on `path` and holds nine. `ARM_FIXED_BINDS` becomes 9 and its comment names the name fact. No answer changes: for a name arm the `LIKE` of a literal with its escapes is that equality, and for a path arm every match has that leaf as its name and the compiled pattern still judges each row. Run by the review: 660 comparisons over names with `_`, `%`, `\`, braces and a leading dot, slashed patterns, the trash side, roots and a mount, and none differs. Reason: run by the probe, the engine seeks an index by a name it is given by `=` and by none it is given by `LIKE`.
15. **The live rows gain an index on `(name, path)`.** The index is `LIVE_NAME_INDEX`, `ix_vfs_entries_live_name`, with the predicate of the live side, declared beside the two live indexes (`src/vfs/models/rows.py:508-509`). `SCHEMA_FORMAT_VERSION` moves up by one from the number `dev` holds when this part is built, as it moved when the live path index was added, so a store made before the index is refused at first touch and is provisioned again. The number was 39 at `c279eb26` and is 41 at `29591618` (`src/vfs/models/rows.py:150`), so the move is from 41 to 42 today. With decision 14, a page of `glob` for a name beneath one root or none is one seek by the name, read in path order, with the key as a range of the same index and no sort. Reason: run by the probe on SQLite, the plan with both is `SEARCH ... USING INDEX (name=?)`, and without either it is every file row and a sort. It serves every `glob` and every served `find -name` for a whole name, and not this command alone. A `glob` a caller hands two or more roots is not one seek: run by the review, its plan seeks the index once an arm and sorts the candidates, and on a store with no statistics each arm reads the rows of kind `file`. `skills` hands no call more than one root, by decision 8, and that plan is left as it is for `glob`. The other index, of the rows named `SKILL.md` only, costs a write nothing and was used by no plan, since the name is bound. This is choice 3.
16. **The part lands as two pull requests, and follows no other part.** The first is decisions 14 and 15: it changes no answer, and is green alone. The second is the parser, the move of `vfs.skills`, the command with its check (decisions 17 to 22) and the reference page of the format. Reason: the storage change is useful and testable by itself, and the command is not affordable without it.

### The check

17. **`skills --check [--files-from=FILE] PATH...` says whether each path is a well-formed skill, and names each rule it breaks.** Ruled 2026-12-15: a command checks a manifest and explains each piece that is wrong. Each `PATH` names a manifest or a directory, and a directory stands for the `SKILL.md` directly in it. Nothing beneath a path is searched; `glob -t f SKILL.md /team | skills --check --files-from=-` checks every candidate beneath a directory. For each path, in the order given, the program prints to standard output either the one line `MANIFEST: ok` or one line for each fault, `MANIFEST: FIELD: WORDS`, where `MANIFEST` is the absolute path of the manifest. `--check` with no path, and `--check` with `-n`, are a misuse, status 2 with the usage line. The exit status is 0 where every path is `ok`, 1 where any path has a fault, and 2 on trouble or misuse, which outranks 1. Reason: the shape of a program that checks, one line a finding with its place first, which a caller and another program both read; and the statuses are those of decision 7. The spelling is an option of `skills` and no second command word, since a word `check` after `skills` would be read as a root named `check`; it is choice 7.
18. **`vfs.skills.manifest_faults(text, *, directory=None)` answers every fault of a text, and `manifest_head` answers a head exactly where it answers none.** Both are answers of one reading of the text, so the listing and the check cannot disagree. A `ManifestFault` is frozen and holds `field`, `code` and `message`. `directory` is the name of the directory that holds the manifest; where it is `None` the rule of decision 4 is not judged. The faults are these, and `message` is the words given, with the number or the name filled in.

    | `field` | `code` | The words | The rule |
    |---|---|---|---|
    | `file` | `byte_order_mark` | begins with a byte-order mark; remove it | decision 3 |
    | `file` | `no_directory` | is at `/`, which has no name a skill can take | decision 4 |
    | `frontmatter` | `not_opened` | the first line must be `---` | decision 3 |
    | `frontmatter` | `not_closed` | no line `---` closes it | decision 3 |
    | `frontmatter` | `too_long` | does not close within 65,536 bytes | decisions 3 and 9 |
    | `frontmatter` | `not_yaml` | is not valid YAML, near line `N` | decision 3 |
    | `frontmatter` | `not_a_mapping` | must be lines of `key: value` | decision 3 |
    | `name` | `missing` | is missing | decision 3 |
    | `name` | `not_text` | must be text; put the value in quotes | decision 3, the types |
    | `name` | `too_long` | is `N` characters; at most 64 | decision 3 |
    | `name` | `bad_characters` | must be lower-case letters, digits and single hyphens | decision 3 |
    | `name` | `not_the_directory` | must be the name of its directory, `` `NAME` `` | decision 4 |
    | `description` | `missing` | is missing | decision 3 |
    | `description` | `not_text` | must be text; put the value in quotes | decision 3, the types |
    | `description` | `blank` | is blank | decision 3 |
    | `description` | `too_long` | is `N` characters; at most 1,024 | decision 3 |
    | `description` | `angle_bracket` | holds `<` or `>`; remove them | decision 3 |

    A fault of `file` or of `frontmatter` ends the reading, since nothing after it can be judged, and it is the one fault answered; `no_directory` is answered beside the faults of the fields. Every fault of `name` and of `description` is answered together, in the order of the table: `missing` and `not_text` end the checks of their own field, and the others are each judged. Where the directory's own name is no lawful name, `bad_characters` or `too_long` is answered beside `not_the_directory` for any name the manifest can hold, and the reference page says that such a directory is renamed. `not_yaml` carries a line where the loader marks one and reads "is not valid YAML" where it marks none. No message holds any text of the manifest: a message is its fixed words, a count, a line number, and the directory's name, which is of the path the caller gave. Reason: a line of the check is put before a model, which is why decision 3 refuses an angle bracket; and the words of the two loaders decision 3 allows differ, so a loader's own words would make the output depend on how PyYAML was built.
19. **The program adds four faults that are of the path and not of the text.** A file whose name is not exactly `SKILL.md` is answered `file: is not named SKILL.md`, and its text is still judged, against the directory that holds it. A directory that holds no `SKILL.md` the caller may see is answered `PATH: file: holds no SKILL.md`, with the directory's path in place of a manifest's. A manifest whose body is no text is answered `file: is not text`. A fourth was added on 2026-12-15 by decision 12: a path at or beneath `/tmp` is answered `PATH: file: is beneath /tmp, where no skill is kept`, with the path as given and no call made. Each is a fault, status 1. Reason: these are the first three mistakes of the name in decision 2, and none is trouble: the caller named a thing that is there and is no skill.
20. **A check is two calls for any number of paths, made as the caller.** The program calls `stat(paths=...)` for the paths given, to tell a directory from a file, and then `read(paths=<the manifests>, range=(0, SKILL_FRONTMATTER_BYTES))`, each `SKILL_PAGE` paths a call, and parses the texts in one hop to the offload pool, as decision 8 does. Where a text holds no closing line, the row's `size_bytes` tells `too_long` from `not_closed`. A path whose `stat` answers an error, and a manifest whose `read` answers one other than `vfs.not_found` beneath a directory, is trouble: `skills: PATH: reason` on standard error, the other paths still checked, status 2. A path the caller may not see is answered as the verbs answer an absent one, and a `SKILL.md` it may not see as a directory that holds none, so the check tells a caller nothing the two verbs do not. Reason: unlike a listing, the caller named the path, so its absence is an answer to print and not a line to skip; and the bound on what is read is the one decision 3 gives a manifest.
21. **For one caller, `skills` lists a directory exactly where `skills --check` of it prints `ok`.** A test holds it over every malformed text of the tests of decision 3 and over what `Skill.render_manifest` writes. Reason: it is what makes the check an answer to "why is this skill not listed".
22. **The check judges what decides a listing, and no other key.** `license`, `compatibility` and `metadata`, which the `Skill` type holds to rules of their own (`src/vfs/skills.py:105-135`), are not read by the check, as they are not by the listing; the reference page states their rules. Reason: a check that failed a manifest the listing shows would break decision 21. It is choice 8.

## Cost

At the [reference deployment](../../AGENTS.md) there are 10,000,000 files, 150,000 verb calls a day and about 1,050,000 writes a day. `S` is the number of candidates the caller is shown beneath the roots.

- **A listing** is `ceil(S / 100)` pages a root, and at least one a root, each one `glob` and one `read`, and a third call for a page that holds a long frontmatter. A deployment of 300 skills is three pages and six calls. With `-n 20` it is one page.
- **A page of `glob`**, after decisions 14 and 15, is one arm: one seek of the name index, which reads about the rows it answers. For a caller with a partial view the storage judges each candidate against the view, so the cost follows the candidates and not the rows shown. Before those decisions it is every file row of the corpus: at 10,000,000 files, and one listing a session at 2 to 5 sessions a user a day, 2,000 to 5,000 listings a day would each read the table, and each would end at the verb's wall of 10 seconds with a cut answer. That is why the index is in this part and not left for later.
- **A page of `read`** is at most 100 heads of 8,192 bytes, and at most 100 frontmatters of 65,536 bytes for a page of long ones: under 7 MB held for a page, and no byte of a body past that. A page's heads are parsed off the event loop in one hop.
- **Per write**: one more index entry for each row made, deleted or renamed. That is about 1,050,000 entries a day at the centre, each in a place of the index that no other write shares, so no row is a point of contention. An overwrite changes neither column. On Postgres an overwrite that is not a heap-only update writes a new entry here as in every index; whether an overwrite is one was not read.
- **Size**: one entry a live row, 10,000,000 of them, each a name and a path. Measured by the review on SQLite at short paths: 37 bytes a row, about a sixth more than the live path index; it is the nineteenth index of the table. It was not measured on Postgres.
- **Per index visit, per corpus and per lock**: nothing. No pass reads the index, and no lock is taken that a write does not already take.
- **Through a session.** A line of a session runs its verbs through the session's guard, and at `29591618` a `read` through it leaves a stamp for each file row with a `vid` it returns (`src/vfs/session_guard.py:284-290`, `:608`). So each manifest head `skills` reads in such a line is remembered by the session, up to 100 a page.
- **A check** is one `stat` and one `read` for each hundred paths given, and each text read and parsed is at most 65,536 bytes. It rides on an author's act and not on a verb call of the day: it is run when a skill is written or mended.
- **A line's bounds.** A line ends at its deadline, 30 seconds by default, and prints at most its `output_bytes`, 16 MiB by default; a host program's lines are held until it returns. A listing of some thousands of candidates meets the deadline before it has spent a hundredth of its `verb_calls`. Those are the line's bounds and not bounds of this part; `-n` and a `PATH` are how a caller stays inside them.

## Left as it is

- A skill's files are ordinary rows. Their rights, versions, index entries and trash are the storage's. `grep`, `glob`, `find` and `search` find them as they find any file.
- `glob -t f SKILL.md`, which still prints every candidate, well-formed or not.
- The `Skill` type and `render_manifest`. Part 2 gives `to_entries` its `at=`.
- `exec`: a script a skill carries is run where it is stored, by part 8, under the rights and the executable bit of its own row.
- The root's reserved names. Nothing is added to them, and nothing beneath a storage's `/.vfs`.
- The shell's Rust crate. A host program is named to it by the host, and no change of the crate is made. The host's Python is changed where the Scope says.

## Tests

Each is written first and seen failing. Counts are calls, statements and plan steps, never clocks.

The manifest:

- `tests/test_skills.py::test_manifest_head_reads_what_render_manifest_writes`: for skills with and without a license, a compatibility line, metadata and a body, the head's `name` and `description` are the skill's.
- `tests/test_skills.py::test_manifest_head_answers_none_for_each_malformed_text`: no first `---`; no closing line; text that is not YAML; a frontmatter that is a list; no `name`; a `name` that is no `str`, that breaks the grammar, and that is 65 characters; no `description`; one that is blank, that is no `str`, and that is 1,025 characters; an angle bracket in either; 4,000 open brackets; 900 nested brackets closed; `description: 2001-99-99`; an integer of 5,000 digits; a text that begins with U+FEFF; `name: 123`, `name: yes`, `name: null` and `name: 2024-01-01`; a closing `---` that ends the text with no line feed after it, in a text cut short of its body; and a frontmatter that closes one byte past `SKILL_FRONTMATTER_BYTES`. Each answers `None` and none raises.
- `tests/test_skills.py::test_manifest_head_reads_crlf_a_quoted_name_and_the_last_of_a_repeated_key`: a manifest with CRLF line ends answers the head its LF twin answers; `name: '123'` in a directory named `123` is well-formed; of two `description` keys the second is read; and a frontmatter that closes exactly at `SKILL_FRONTMATTER_BYTES` is well-formed.
- `tests/lint/test_code_shape.py`: the table `LAYERS` holds `vfs.skills` on the rung of `vfs.results`; the lint that reads it is the test.

The storage, first pull request:

- `tests/storage/database/test_reads.py::test_a_whole_literal_leaf_is_compared_by_equality`: the statement of `glob("SKILL.md")` holds an equality on the name; those of `glob("SKILL.*")`, of `glob("*.md")` and of a call that folds case hold none.
- `tests/storage/database/test_reads.py::test_a_literal_name_with_like_characters_answers_as_before`: files named `a_b.md`, `axb.md` and `a%b.md`; `glob("a_b.md")` answers the first alone.
- `tests/storage/database/test_statistics.py::test_a_page_of_a_name_glob_is_one_seek_of_the_name_index`: on SQLite, with 2,000 and with 20,000 other files, `EXPLAIN QUERY PLAN` of the page's statement, of one arm, names `ix_vfs_entries_live_name` and holds no temporary b-tree, with the statistics the store holds and with `sqlite_stat1` emptied.
- `tests/storage/test_conformance.py::test_a_page_of_a_name_glob_reads_rows_by_the_page`, on the engine legs: on Postgres, `EXPLAIN (ANALYZE, FORMAT JSON)` of a page of 5 among 10 manifests reads the same number of rows with 2,000 other files as with 20,000.
- `tests/storage/database/test_reads.py::test_every_pattern_arm_statement_fits_the_budget` gains a second case of 2,000 patterns `/partNNNNN/**/SKILL.md`, whose widest statement is `chunk * 9`, and its first case asserts `chunk * 8`.
- `tests/models/test_rows.py`: the format test is renamed and asserts the number decision 15 moves to, 42 today, and its table of one-sided indexes holds `LIVE_NAME_INDEX`.
- The suite of `glob` that is on `dev` passes with no other test changed.

The command, second pull request, on the probe's tree of two mounts:

- `tests/shell/test_programs.py::test_skills_prints_one_line_a_skill_the_caller_may_read`: as a named caller, three lines in path order, each a directory, a tab and a description; a description written over two lines is one line; as a second named caller granted `read` at `/`, the skills the first may not read as well. Exit 0. A line as the system is refused, as every line is. A description that holds U+001B prints a space in its place.
- `tests/shell/test_programs.py::test_skills_skips_a_candidate_that_is_no_skill`: a manifest with no frontmatter, one whose `name` is not its directory's, a directory named `SKILL.md` and a file named `skill.md` print nothing, on either stream; a `SKILL.md` at `/` prints nothing, and one at `/team/SKILL.md` whose `name` is `team` prints its line.
- `tests/shell/test_programs.py::test_a_skill_the_caller_may_not_see_changes_nothing`: two file systems that hold the same grants and postures and differ by one skill the caller holds nothing at, and two that differ by one the caller may only list. Equal standard output, standard error and status; for the first pair, equal counts of calls on each storage.
- `tests/shell/test_programs.py::test_skills_lists_no_deleted_skill_and_nothing_beneath_the_meta_root`.
- `tests/shell/test_programs.py::test_skills_lists_no_skill_in_a_sessions_folder`: a well-formed skill written through a session into its own folder; `skills` in a line of that session, and in a line of no session, prints no line for it, and the `read` of a spy names no path beneath `/tmp`; `skills /tmp` prints nothing, exit 1, with no trouble; `skills --check` of the skill's path through that session prints decision 19's fourth fault, status 1, with no call of `stat` or `read`.
- `tests/shell/test_programs.py::test_skills_is_two_calls_a_page`: with 250 skills, three calls of `glob` and three of `read`, read from a spy; with `-n 5`, one of each and five lines. A second spy counts one hop to the offload pool a page and no call of the loader on the event loop.
- `tests/shell/test_programs.py::test_a_frontmatter_longer_than_the_head_is_read_to_its_bound`: one more `read`, of that path alone, whose range ends at 65,536, and the skill is listed. A body of 1 MB that never closes costs the same one `read` and prints no line.
- `tests/shell/test_programs.py::test_a_read_that_was_cut_is_read_again`: under a `read_bytes` ceiling that cuts a page's `read`, every skill of the page is still listed, by a further `read` of the paths left out; where a `read` of one path is still cut, the verb's words are printed and the status is 2.
- `tests/shell/test_programs.py::test_skills_looks_beneath_the_roots_it_is_given`: `skills /team`, two roots, and `--files-from=-`; a root that is not there is trouble for that root beside the lines of the other. With two roots the lines of the first come before the lines of the second, no call of `glob` holds more than one root, read from a spy, and a root beneath another is listed again.
- `tests/shell/test_programs.py::test_skills_follows_a_cut_page_by_its_key_and_says_when_it_cannot`: a `glob` made to answer a warning and a key, and one made to answer a warning and no key, which prints what it has, the verb's words and status 2.
- `tests/shell/test_programs.py::test_skills_prints_trouble_and_the_rest`: a mount whose storage answers `vfs.unavailable.backend`.
- `tests/shell/test_programs.py::test_skills_answers_a_caller_with_no_name_as_glob_does`: beneath a posture of `none` and beneath `read`.
- `tests/test_skills.py::test_manifest_faults_names_each_broken_rule`: one text for each row of decision 18's table answers that row's `field` and `code` and no other; a text that breaks three rules of the two fields answers the three in the table's order; a fault of the frontmatter is answered alone; `directory=None` judges no directory.
- `tests/test_skills.py::test_manifest_head_answers_a_head_exactly_where_no_fault_is_found`: over every malformed text of this file and every text `render_manifest` writes.
- `tests/test_skills.py::test_no_fault_holds_text_of_the_manifest`: a manifest whose `name`, whose `description` and whose broken YAML each hold a marker word; no `message` holds the marker, under each of the two loaders.
- `tests/shell/test_programs.py::test_skills_check_prints_ok_or_one_line_a_fault`: a well-formed skill named by its directory and by its manifest prints one `ok` line and status 0; the outcome's manifest prints its three lines and status 1; a file named `skill.md`, a directory that holds no manifest and a body that is no text each print decision 19's line; several paths are answered in the order given.
- `tests/shell/test_programs.py::test_the_listing_and_the_check_agree`: for one caller, over the malformed manifests and the well-formed ones, a directory is a line of `skills` exactly where `skills --check` of it prints `ok`.
- `tests/shell/test_programs.py::test_a_check_is_two_calls_for_many_paths`: fifty paths cost one `stat` and one `read`, counted, and no text longer than 65,536 bytes is read of a body of 1 MB.
- `tests/shell/test_programs.py::test_a_check_of_a_path_the_caller_may_not_see_answers_as_an_absent_one`, the leak test: two file systems that differ by one skill the caller holds nothing at; both streams, the status and the count of calls are the same for the directory and for its manifest.
- `tests/shell/test_programs.py::test_skills_check_misuse_and_trouble`: `--check` with no path and with `-n` are status 2 with the usage line; a missing path prints `skills: PATH: reason`, the other paths are still checked, and the status is 2.
- `tests/documentation/test_skill_format_page.py::test_the_page_holds_the_words_of_every_fault`: the fixed words of each row of decision 18's table and of decision 19 are in `documentation/reference/skill-format.md`, and the page's example manifest answers no fault.
- `tests/shell/test_programs.py::test_skills_misuse_manual_and_type`: an unknown option and a count that is no number are status 2 with the usage line; `--help`, `help skills` and `man skills` print one manual; `type skills` prints `skills is a shell builtin`.
- `tests/shell/test_programs.py::test_skills_with_none_to_print_exits_one`.

## Scope

In, first pull request: `src/vfs/models/rows.py` (the index and the format number); `src/vfs/storage/backends/database/reads.py` (the equality and `ARM_FIXED_BINDS`); `tests/models/test_rows.py`; the four storage tests.

In, second pull request: `src/vfs/skills.py` (`ManifestHead`, `manifest_head`, `ManifestFault`, `manifest_faults`, `SKILL_FRONTMATTER_BYTES`, and the module's docstring, which says a skill is found by its path); `src/vfs/shell/programs.py` (the program, `_VERB_PROGRAMS`, and the module's docstring, which says a program is one call of its verb); `src/vfs/shell/manuals.py`; `src/vfs/shell/invocation.py` (the `Router` protocol: `paths` on `read`, `after` and `columns` on `glob`); `src/vfs/session_guard.py`, which at `29591618` is a second implementer of the shell's `Router` (`GuardedVerbs`, `:63`) and the router a session's line runs on, and must meet the protocol as changed; `tests/shell/test_refusal_words.py` (a row of `REPORTING`); `tests/shell/test_programs.py` (the pinned names, and the tests named); `tests/documentation/test_skill_format_page.py`; `tests/lint/test_code_shape.py`; `documentation/navigation.json` and `documentation/reference/glossary.json` with the pages named below. `scripts/docs.sh check` is run beside `scripts/ci.sh`, since docstrings change.

Out, and where each goes:

- The view at `/.vfs/skills` and the constructor's `skill_paths`: withdrawn by the ruling.
- A method of the file system classes that lists skills: choice 2.
- An option that prints other fields or another format.
- A check of `license`, `compatibility` and `metadata`, of the manifest's body, and of the scripts and files a skill carries: not built; choice 8.
- A check that searches beneath a directory: `glob` finds the candidates and `--files-from=-` hands them over (decision 17).
- A list of skills made for a model's prompt. A host runs the line and uses its output.
- Ranked search over skills. `search` ranks a skill's files as it ranks any file.
- `Skill.to_entries(at=...)` and the end of `/.agents`: part 2.

## What the docs must say

- A how-to page, "Give an agent skills", under `documentation/how-to/`: a skill is a directory with a well-formed `SKILL.md`, stored anywhere; installing one with `Skill(...).to_entries(at=...)` and an ordinary write; `skills` in a line, and `cat` of the manifest it names; that a caller is shown a skill it may read, so a skill is opened by a grant where it is stored; that the directory's name is the manifest's `name`, and that a name YAML would read as a number or a boolean is quoted; that a frontmatter closes within 64 KiB; and that `grep`, `glob` and `search` find a skill's files as any file.
- `documentation/reference/shell.md`: `skills` in the table of host programs, with its usage, its output and its exit statuses.
- A reference page, "The format of a skill", `documentation/reference/skill-format.md`, listed in `documentation/navigation.json`. It is the one place the format is stated, and the how-to and the manual of `skills` point to it. It says, in this order: that a skill is a directory holding a file named exactly `SKILL.md`, stored anywhere; a whole example, a directory's listing and its manifest, which is well-formed; the frontmatter, which opens on the first line with `---`, closes with a line `---` within 65,536 bytes, and is lines of `key: value` in YAML; `name`, 1 to 64 characters of lower-case letters, digits and single hyphens, the same as the directory's name; `description`, 1 to 1,024 characters, not blank, with no `<` or `>`, written to say what the skill does and when to use it, since it is the one line `skills` shows; the keys vfs keeps and does not read to list a skill, `license`, `compatibility` of at most 512 characters, and `metadata`, a mapping of text to text; the body, which is ordinary Markdown and is not judged; the mistakes YAML invites, each with its mending: a name such as `123`, `true` or `2026-01-01` needs quotes, a description that holds `: ` needs quotes or a block, line ends may be LF or CRLF, and a byte-order mark is refused; how to check one, with `skills --check` and its three statuses; and a table of every line the check prints, word for word, beside what mends it. A test holds the table to the code (the Tests).
- The how-to "Give an agent skills" gains one step after the write, `skills --check <directory>`, and a link to the reference page in place of its own account of the rules.
- The manual `skills --help` prints: both usages, the two shapes of output, the three statuses, and the rules of `name` and `description` in two lines with the name of the reference page.
- `documentation/reference/shell.md`, beside the entry below: `skills --check`, its output and its statuses.
- The Python reference: `manifest_head`, `ManifestHead`, `manifest_faults` and `ManifestFault`, from their docstrings.
- The glossary gains "skill" and "manifest".
- `README.md`: one line that shows `skills` in a line.

## Earlier decisions this reverses

- **This part's own earlier text**, whole: the constructor's `skill_paths`, the head `/.vfs/skills`, the winner among containers, the rewrite of paths, and its thirty decisions. None is built. Kept from it: that a caller is shown what its own rights show, that a hidden skill is answered as an absent one, that a name is held to the grammar of a skill's name, and the move of `vfs.skills` down the ladder.
- **[The program and skill views](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md), decisions 5 and 6**: the skill view and its paging are not built.
- **The plan's choice 9**, in part: no skills directory is a directory of the root. `/bin` and `/mcp` are as it has them, at the addresses the ruling of 2026-12-15 on the root's layout gave them.
- **The plan's choice 5**: the question was whether the skills view is in 0.1.0. There is no view; the command is part 14.
- **The plan's order**: part 14 followed parts 2, 3 and 4, and now follows none.
- **`vfs.skills`' docstring**: "discovery is by path, never by kind" (`src/vfs/skills.py:15-17`). Discovery is by the manifest.
- **The ladder**: `vfs.skills` leaves the rung of `vfs.session`.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-14-plan-review-2.md) read the text above at `9912b87b` and ended "Not yet", with two findings ranked High, seven Medium and six Low. Each is answered in the text above, and none is left open. No decision was renumbered.

- **H1, a page of heads parsed on the event loop.** Decision 3 loads by the C loader and answers `None` for any `Exception`; decision 8 parses a page in one hop to the offload pool. The test gains the four heads the review ran, and a count of the hop.
- **H2, a body read whole.** Decision 9 reads a frontmatter to `SKILL_FRONTMATTER_BYTES`, 65,536, and no further, and decision 3 makes that bound part of what well-formed means, so the listing and the definition are one rule. It is choice 6. Decision 10 says what a `read` that was cut does. Two tests.
- **M1, a ninth bind.** Decision 14: `ARM_FIXED_BINDS` becomes 9, and the test of the budget gains a case and is the one test of `glob` that changes.
- **M2, the format number and the index's name.** Decision 15: `LIVE_NAME_INDEX`, and the format moves up by one, from the 41 `dev` holds at `29591618` to 42. `tests/models/test_rows.py` is in the Scope.
- **M3, two or more roots.** Neither text given is taken whole. `skills` takes its roots one after another and hands `glob` one root a call, so every page is the one-arm page the review found to seek with and without statistics (decisions 7, 8 and 15). The lines are in path order beneath each root, as `find` prints. A `glob` a caller hands two roots keeps its plan, and decision 15 says so.
- **M4, the second pull request's Scope.** The list is the review's.
- **M5, a line as the system.** The test names a second caller granted `read` at `/`.
- **M6, five cases of well-formed.** Decision 3 holds a sentence for each, and the tests a case for each.
- **M7, the root of a mount.** Decision 4 and the test, with the text given.
- **L1 to L6.** What the arm reads the fact from, and the review's 660 comparisons (decision 14); a control character in a description (decision 7); the line's bounds (Cost); the index's size and an overwrite on Postgres (Cost); an error that names a directory (decision 10); and the two lines of the record.

## Not checked

- Nothing of this part is built. The probe ran `glob`, `read` and a line on `dev`, a sketch of the parser, and SQLite's plans for the statement as issued and with the name compared by `=`, the second made by editing the statement's text.
- No Postgres leg was run. That Postgres seeks the new index for a bound name, and reads it in path order with no sort, is expected and was not run; the conformance test named above is what holds it.
- A store made before the index is refused at first touch by the format number, which was read (`src/vfs/storage/backends/database/engine.py:667-675`) and not run for this change.
- What the index costs a write was not measured on either engine, and its size was measured on SQLite alone.
- Run by the review: `glob` with `paths` of three roots in two mounts, `kind`, `after` and `limit` pages in path order; the equality beside the `LIKE`, and not in its place, seeks the same index; pages and keys do not differ by a hidden skill; a line as the system is refused. Not run by anything: Postgres.
- The C loader was run by the review on the heads its report names and on no frontmatter of 65,536 bytes written to be slow; the hop to the offload pool keeps such a parse off the event loop and does not shorten it.
- That naming a host program in `PROGRAMS` and `VERB_MANUALS` is all the shell needs was read, and it is not all: see the Scope.
- How often an agent lists skills is not measured. The Cost's 2,000 to 5,000 listings a day is one a session, an assumption.
- No test suite, no lint of `src/` and no docs build was run for this part.
- Decisions 17 to 22, the check, were written on 2026-12-15 after both reviews and have not been reviewed.
- What `read` answers for a manifest whose body is no text was not run, so the test of decision 19's third fault is written from the docstring.
- Whether the two loaders mark the same line for the same broken frontmatter was not run; the test of `not_yaml` asserts that a line is named and not which.
- That `stat(paths=...)` answers a directory and a file in one call was read from its signature (`src/vfs/base.py:1066-1073`) and not run.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **Whether the directory's name must be the manifest's `name`.** The side taken: it must, as the format says, and a manifest that disagrees is not listed (decision 4). The other side lists any well-formed manifest and prints the directory it is in, so a folder named `Pdf_Tools` whose manifest says `pdf-tools` is a skill.
2. **Whether the listing is also a method of the file system.** The side taken: it is a command of the shell alone (decision 6). The other side adds `fs.skills(...)`, which answers rows a host can use without a line, and is one more public name to keep.
3. **Which index serves a `glob` by name.** The side taken: `(name, path)` of every live row, which serves every such `glob` and costs every write an entry (decision 15). The other side indexes the rows named `SKILL.md` alone, which costs a write nothing, and needs the statement to hold that name as a literal, a special case in the builder of `glob`.
4. **What a line prints.** Ruled on 2026-12-15: the directory, a tab and the description (decision 7). A third field for the name was weighed and not taken, since the name is the last name of the path. The other side prints paths alone, as `glob` does, with an option for the description.
5. **Whether a candidate that is no skill is reported.** Ruled on 2026-12-15: a listing skips it with no word (decision 11), and `skills --check` of a path the caller names reports each rule it breaks (decisions 17 to 22). The other side prints one line to standard error for each candidate of a listing, which tells every caller about every stray file.
6. **Whether a frontmatter has a longest length.** The side taken: it closes within 65,536 bytes or the manifest is no skill (decisions 3 and 9). The other side reads a frontmatter of any length, which lets one stored file set what a listing loads and parses for every caller who is shown it.
7. **How the check is spelt.** The side taken: an option, `skills --check PATH...` (decision 17). One other side is a word after the command, `skills check PATH`, which reads `check` as a root wherever a directory has that name. Another is a command word of its own, which is one more name in the shell's tables, in `/bin` by part 19, and refused to a host's tool.
8. **Whether the check judges the keys the listing does not read.** The side taken: it does not, so that a directory is listed exactly where its check prints `ok` (decisions 21 and 22). The other side reports `license`, `compatibility` and `metadata` too, as notes that change no status.
9. **Whether a fault of the YAML carries the loader's words.** The side taken: a line number and no more (decision 18). The other side prints the loader's message, which says more to an author, differs between the two loaders, and can hold text of the manifest.
10. **Whether a skill in a session's folder is listed.** The side taken: never, to that session or to anyone, and `skills --check` of it prints a fault (decisions 12 and 19). The other side lists it to the session that owns the folder, which at `29591618` reaches every row beneath it, so a session could write a skill for itself and use it until the session ends.

## One line

A skill is a directory whose `SKILL.md` is well-formed and names it; `skills` in a line finds the candidates by one `glob` a page, reads their heads by one `read` as the caller, and prints the path and description of each the caller may read, over an index that makes the `glob` cost by the skills and not by the corpus; `skills --check` of a path prints `ok` or one line for each rule its manifest breaks, and a reference page states the format.
