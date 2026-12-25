# Grep answers a page at a time and a shell line stops when its reader does

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 10 of [the plan](plan.md), and belongs to spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md); no numbered story asks for it by name. Its sources are [a served grep hands its matches to the line a page at a time](../2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time/spec.md) and [the library's grep reads as GNU grep in four more forms](../2026-11-22-the-library-grep-reads-as-gnu-grep-in-four-more-forms/spec.md), rows 168 and 195 of [the folded list](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md). It rests on [part 6](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md), [part 8](part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) and [part 9](part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md), and on [part 6 of the other half](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md).

EXECUTED marks a fact run by a probe of this part at `0b0dbfda`. READ marks a fact read at the place named. INFERRED marks a conclusion from the two. Files named without a folder are in `src/vfs/storage/backends/database/`. The probes are:

- [when_a_line_stops_asking](probes/part-10/when_a_line_stops_asking.py) and its [output](probes/part-10/when_a_line_stops_asking_output.md): "the line probe".
- [the_four_gnu_forms_today](probes/part-10/the_four_gnu_forms_today.py) and its [output](probes/part-10/the_four_gnu_forms_today_output.md): "the GNU probe". It runs 53 lines through GNU grep 3.11, the shell's library and the served program.
- [what_a_key_costs_beside_ids](probes/part-10/what_a_key_costs_beside_ids.py) and its [output](probes/part-10/what_a_key_costs_beside_ids_output.md): "the key probe", on SQLite and Postgres 16.
- [which_tests_pin_the_old_order](probes/part-10/which_tests_pin_the_old_order.py) and its [output](probes/part-10/which_tests_pin_the_old_order_output.md): "the order probe".

## The outcome wanted

A `grep` can be asked for its answer in pages, and a shell line pays for the pages its reader takes.

```python
page = await fs.grep("refund", limit=50, authority=ada)
len(page.rows)          # 50 files at most, in path order
page.next_after         # "/docs/k/0412.md", or None when no file is left
rest = await fs.grep("refund", limit=50, after=page.next_after, authority=ada)
```

```console
$ grep -rn marks /d | head -1     # one grep call, 100 files at most; today one call that reads and holds every match
$ grep -rq marks /d               # one grep call that stops at the first file
$ find /d | head -1               # one glob call, 100 entries at most
$ grep -nE 'ab{,1} ' d/a.md       # what GNU grep 3.11 prints; today an error
```

- **A page is a page of files.** `max_count` still bounds the matches in each file, and may stand beside a page.
- **Pages lose nothing and repeat nothing**, for a store that does not change between them.
- **A call with neither argument answers as today.**
- **The library's `grep` agrees with GNU grep 3.11** on `{,n}`, on `--include` and `--exclude`, on one named file under `-r`, and on `-q`.

## Builds on

- **Part 6, decision 7**: a bound has a sought spelling and a tested one, `path || ''`. The key of a page uses the same two. **Decision 9**: past 100,000 entries `grep` walks the index's candidates page by page, in id order. Its kernel argument is also called `after`; it is an integer id, and never the key of this part. **Decision 6**: listed paths are read by key.
- **Part 8, decision 10**: the shell's reader answers `None` for a pattern it cannot translate. Part 8 leaves `a{,2}` to this part.
- **Part 9, decision 3**: one `unavailable` warning a file whose served text was damaged. **Decision 4**: one warning that counts the pending binaries. It leaves to this part which records repeat on a later page.
- **Part 6 of the other half**: `Cursor.served(result)` takes the place of `Cursor.page` at the end of each paged verb. `grep` awaits `served`, with no `heading`.
- The listing cursor (`src/vfs/cursor.py`), its frontier rule (`src/vfs/results/paging.py:49`), and `seek` and `keyed` (`keyset.py:206-256`). Built.
- The machine's wait for its reader: `WriteEnd::wanted` (`crates/vfs-shell/src/machine/io.rs:636`) and `Prog::stdout_wanted` (`crates/vfs-shell/src/programs/mod.rs:314`), which `ls` uses. Built.

## Terms

- **Page**: what one call answers when it names `after` or `limit`. **Key**: the path a page resumes after, handed back as `next_after`.
- **Frontier**: a path up to which every row is known to be in hand. A page never holds a row past its frontier.
- **Index side, overlay side, kept-out side**: the three places a `grep` finds candidates: the posting lists of the index; the files that wait for the index; and the files in session folders, which no index takes.
- **Candidate**: a file that may match. Its body is then read and verified.
- **Served**: run by vfs from its verbs. **The library**: the shell's own programs, written in Rust, which read a tree one directory and one file at a time.
- **Feed**: the machine's request to its host for the next output of a program the host runs.
- **Wall**: the time budget of one call.

## What the code does today

### The verb

- READ: `glob` takes `after` and `limit` and opens a `Cursor` (`src/vfs/base.py:3190`, `3268`). `grep` takes neither (`src/vfs/base.py:3297`). It passes `cursor=None` to the views of a connected server (`_grep_dispatches`, `src/vfs/base.py:5486`).
- READ: the index side takes the first 25,000 candidates by id, `SCAN_TIER_BUDGET`. The overlay and kept-out sides come from `entries_for_scan` in path order, cut at what is left of the 25,000 (`grep.py`, `grep_rows`; `scope.py:276`). A cut adds one `truncated` record, and the rows past it cannot be asked for.
- READ: the three sides are merged and sorted by path, and only then are bodies read, in batches of 32 MiB. So a call that stopped early would still have its rows in path order.
- READ: the wall between two batches ends the call with a `truncated` record. The candidates not reached cannot be asked for.
- READ: over MCP, `ls`, `tree` and `glob` get a `limit` of at most 32,768 rows and print `more: after=KEY`. `grep` has no bound on its files (`src/vfs/mcp/verb_tool.py:86`, `:198`).

### The served line

- EXECUTED (line probe), over 2,000 matching files: `grep -rn marks /d | head -1` is one `grep` call that reads 2,000 bodies and holds 2,000 rows to print one line. `grep -rq marks /d` is the same, to print nothing.
- READ: a served program answers `Ran`, every write at once. `ProgramRunner.feed` hands the writes over one a feed (`src/vfs/shell/host_components.py:256`).
- READ: the machine writes each answer to its pipe and then feeds again. It sends `Drop` when the program is left (`feed_to_its_end`, `crates/vfs-shell/src/machine/exec/command.rs:652`).
- EXECUTED: a program that answers a page a feed is asked for one page too many. With a first page of 100 files, `| head -1` took 2 pages and 1,100 rows. The machine feeds again before the reader has run, because a small page fits the 64 KiB pipe. With lines of 1,000 bytes a loop that reads one line took 1 page.
- EXECUTED: the library's `ls -R /d | head -1` over 21 directories makes one `ls` call, and `| wc -l` makes 21. `ls` waits until its reader asks (READ, `crates/vfs-shell/src/programs/files/mod.rs:174`).
- READ: a served `grep -r` and `find` print files before subdirectories, the library's order. The answer must be whole before it can be sorted so.

### The GNU forms

EXECUTED (GNU probe). Of 53 lines, the library agrees with GNU grep 3.11 on 10 and the served line on 13.

| Form | GNU grep 3.11 | `dev` |
|---|---|---|
| `ab{,1}`, `ab\{,1\}`, `ab{,}`, `ab{,0}` | zero to n, or zero or more | library: `Invalid preceding regular expression`, status 2. Served `-r`: as GNU |
| `--include=G`, `--exclude=G` | see decision 11 | library: `is not supported`, status 2 |
| `grep -r ab d/a.md` | no name before a line or a count | both print `d/a.md:` |
| `grep -q ab d/a.md nope` | status 0 and silent | status 0, and names `nope` on standard error |
| `grep -q ab nope d/a.md` | status 0, and names `nope` | the same |

- EXECUTED: **a served `grep -rL zz --include='*.md' d` prints `d/b.txt`**, a file the filter leaves out. `-L` lists every file beneath the root and does not pass the filters on (`served.py`, `grep`). Neither source names this.
- READ: `plan_grep` answers a form with a filter that it cannot serve with `HandBackPlan`, which hands the line to the library with no count of the tree. That costs nothing today, since the library refuses the option. It would be an unbounded walk as soon as the library knows it.

## The problem

At the reference deployment a common word under `/` matches in many thousands of files. `grep -r return /src | head` reads the body of up to 25,000 of them and holds every line, to print ten. A program that wants the next files has no way to ask. An answer cut by the candidate budget or the wall cannot be continued. And a `grep` that differs from GNU's in a common option costs an agent a failed line.

## Decisions

### 1. `grep` takes `after` and `limit`, on every face

Decided 2026-12-25: `grep` gains `after: str | None = None` and `limit: int | None = None`, after `max_count`, in the shape and with the checks of `glob`, because one shape for a page is what a caller already knows.

- `limit` is at least 1. A page holds at most `limit` files, in path order.
- `after` is any path. It need not exist or match. One that is no path is refused `invalid`, and one in the meta root is refused as `glob` refuses it.
- `max_count` may stand beside a page. For `glob` the two bound the same rows, so they are refused together; for `grep` one bounds a file's matches and the other the files. No `ShapeRule` is added.
- `next_after` is the key. `None` says that nothing is left. **A page may be short, or empty, and still carry a key**, so a caller goes on until the key is `None`. The page after a full last one may be empty.
- A call that names either argument is *paged*. A call that names neither gives today's rows, records and statements, with `next_after` at `None`.

The faces are `AsyncVirtualFileSystem`, `VirtualFileSystem`, both sessions, the tool context, `GrepStep`, and the MCP verb. The door through which a program calls `grep` does not change; see "Left as it is".

### 2. The kernel pages `grep` with the cursor it has

Decided 2026-12-25: `grep` opens `Cursor.opened("grep", after, limit)`, makes the two refusals that `glob` makes after it, and awaits `cursor.served(found)`, because the frontier rule already merges mounts without loss.

- `Cursor.op` is typed `PagedOp = Literal["ls", "tree", "glob", "grep"]`, a new alias of `ops.py` with its set `PAGED_OPS`. They replace `ListingOp` and `LISTING_OPS`, whose only users are the cursor and the two wire modules. The cursor's and `paged`'s row type becomes a type variable bound to `EntryRow`, since a `GrepHit` is one.
- Where `refusal` answers `None` for `glob`, it does so for `grep` too: any key resumes one global order. `_touches_trash` also reads `globs`, the channel in which `grep` carries its patterns. No rule of the cursor changes.
- `_grep_dispatches` takes `cursor`, `None` for `search`. With one, it dispatches through `cursor.asking(self._call_storage, covering=listing.covering_local)`, as `_glob_dispatches` does, and hands it to the fan-out over views.
- A storage that declares the `listing_cursor` trait is passed `after` and `limit`. Any other is asked whole and the kernel cuts. So a storage outside vfs keeps working with no change to its `grep`.
- `_answer_grep` for connected servers (`src/vfs/mcp_servers/fanout.py`) drops the candidates at or before `cursor.after`, matches the rest, cuts at `cursor.limit` and records the key, as `_answer_glob` does. Every return records a key, `None` where nothing is left.
- When part 7 of the other half lands, `grep`'s calls are given the time limit it gives the others.

### 3. In the database, each side is a stream in path order, read a step at a time

Decided 2026-12-25: a paged `grep_rows` reads its candidates in rounds. Each round takes one step from each side and verifies up to the least frontier, because a page can then stop early and a cut loses nothing.

The postings are read once a call, before the first round, as today. They give at most 25,000 candidate ids. Then each round does this, from the key it stands at:

1. **Index side.** `_entries_for_docs` is given `after` and `limit`. Its statement gains the key, `ORDER BY` and `LIMIT step + 1`. The rows of several id chunks merge to the lowest `step + 1`.
2. **Overlay side and kept-out side.** `entries_for_scan` is given `after`, and `step` as its limit.
3. Each side answers its rows and its *edge*: the path up to which it left nothing out, or `None` when it has ended. The edge is the last path of the step before rights and gates drop rows.
4. The least edge is the round's frontier. The rows at or before it are merged, gated and verified in path order. The rows after it are let go.
5. The call ends when the page is full, when every side has ended, when `SCAN_TIER_BUDGET` rows have been merged in all rounds, or at the wall. Otherwise the next round starts after the frontier.

`step` is `max(1_000, 2 * limit)`, held to what is left of `SCAN_TIER_BUDGET`; with no `limit` it is all that is left. The floor keeps a small page of a rare word from spending a statement for each few rows. The factor lets a page fill in one round where half the candidates match.

**The key's spelling.** On the overlay and kept-out sides it is sought, by `seek`, inside the arms. On the index side it is tested, `path || '' > :after`, ordered by the same expression. EXECUTED (key probe): spelled plainly beside a list of ids, both engines left the ids and walked the path index. With no listed id after the key, SQLite spent 234 hundred steps and Postgres 67 buffers over the rest of a table of 12,000. Over 10,000,000 files that walk is the corpus. Spelled as tested, neither engine used the path index. The path columns keep their collation under `||`, as part 6 relies on.

`ScanNominees` gains `edge: str | None`, and `completed: bool`, false when the deadline left a statement unsent or a signed page unread. One `grep` reads one side of the tombstone, so the key is split once by `address_of`: a trash key on the live side, and a live key on the trash side, read as `glob` reads them, through `seek`. The verdict that the overlay is empty is read once a call, as today, and then that side has ended. The generation is checked at the end of the call as today, and a moved one redrives the call.

### 4. A page's key is what says that there is more

Decided 2026-12-25: whatever the key can resume is no truncation and adds no record.

| The page ends because | `next_after` | Record |
|---|---|---|
| `limit` files matched, and candidates are left | the last file's path | none |
| 25,000 rows were taken | the frontier | none |
| the lines reached the page's bytes (decision 5), or the bodies the wire's ceiling (decision 6) | the last file's path | none |
| the wall fell after at least one candidate was judged | the last path judged | none |
| the wall fell before any was judged | `None` | `truncated`, as `glob` gives |
| every side ended | `None` | none |

Where the wall leaves a side incomplete in a round, that round is dropped, and the key is the frontier of the round before. In the first round there is none, so the last-but-one row of the table holds.

`glob` puts the `truncated` warning beside a key that the wall gave. `grep` does not, because a reader takes that record as rows lost, and none is. The shell needs the difference too: it goes on past a key and must still report a real loss.

**One loss stays.** Where the index names more than 25,000 candidates and they are taken by id, files are missing that no key reaches. The `truncated` record stays on every page where that happens, beside the key. The key moves the caller on through the 25,000. Part 6 makes the count one of the scope's own files, so a narrower folder is the way past it, as today.

### 5. Bodies are read as the page needs them, and a page of lines has a size

Decided 2026-12-25: in a paged call, the first batch of bodies holds `max(64, limit)` candidates, and each later batch in the call twice the one before, all still under `CONTENT_BYTE_BUDGET`. So a page of 100 dense matches reads 100 bodies, not 2,000, and a rare word costs a number of batches that grows as the logarithm of its candidates. With no `limit` the batches are today's.

In `lines` mode a page ends once the text of its lines reaches `GREP_PAGE_BYTES`, 8 MiB, counted in the matcher's output before the rows are built. One file whose lines are larger is a page of its own. The figure is the size of a page in a copy between mounts, and holds a line's memory to one page where files are large. It is no cap: the key goes on.

### 6. A page over several mounts keeps its place when bodies are asked for

Decided 2026-12-25: under a cursor, `_run_budgeted_grep` asks every mount, each with a `ReadBudget` of its own at the call's limit, because a mount that was skipped records no key and its rows would be lost.

Today a call for `content` runs the mounts one after another under one budget, and answers the mounts after the cut with nothing (READ, `src/vfs/base.py:7254`). Under a cursor, after each mount answers, the rows held are cut in path order to the first `limit` bytes of bodies, the first body always kept, and the path of the last row kept is added to the cursor's keys. So at most two budgets of bodies are held, and the frontier rule makes the page right. A storage that does not charge the budget itself is cut by the same step.

### 7. Records on a page

Decided 2026-12-25: a record stands on the page it is about.

- **The count of pending binaries** (part 9) is given only where `after` is `None`. It is about the scope and not the page. It counts the rows of the first round's overlay step, so `exact` is false where the step was cut.
- **A damaged file** is named on the page that holds the file.
- **A root that is not there** is an error on every page, since every page probes the roots. As in `glob`, a page that failed carries no key.
- **`truncated`** stands on each page where decision 4 gives it.

### 8. The wire pages `grep`

Decided 2026-12-25: over MCP `grep` gains the bound of the other three, a `limit` of `WIRE_LIST_ROWS`, given when the call names none. So every `grep` over the wire is paged.

- `VerbCall.parse` takes `grep` as pageable in every form. `reply.py` reads `PAGED_OPS`, so the structured answer carries `next_after` and reserves room for it, and the text ends in `more: after=KEY`.
- `_render_grep` gives each block the path of its row. Today a block of lines names no path (READ, `src/vfs/results/render.py:1265`), and the key of a cut text is made from the paths of its blocks, so the `more:` line would be left out just where the text is cut.
- Where the first file alone is larger than the text, no key can be printed without a gap. The marker then says what narrows it, `max_count` among it, as today.
- The narrowing hint of `grep` gains `resume with after`. The tool's one-line description names `limit` and the `after` cursor in the words of `glob`'s.

### 9. A served program can answer a page at a time, and the machine asks for a page only when its reader wants one

Decided 2026-12-25: `invocation.py` gains a fourth answer beside `Ran`, `Reads` and `None`:

```python
class Page(NamedTuple):
    out: bytes
    err: bytes
    status: int | None      # None while more may come


class Pages:
    """The answer of a program that makes its output a page at a time: one call of ``ask`` for each feed."""

    def __init__(self, ask: Callable[[], Awaitable[Page]]) -> None: ...
```

- `ProgramRunner.start` keeps the `Pages` by the program's key and calls nothing. `feed` awaits `ask` once and hands its page over as one reply. `drop` forgets it. It holds no open generator, so nothing is left to close. A verb called in a feed draws on the line's `verb_calls` as one called in a start does, since both go through `caller.fs`.
- `Reply::Started` gains `paged: bool`, and the host's reply is `("started", (input, paged))`. It is true for `Pages` alone.
- In `feed_to_its_end`, a paged program that has written to standard output waits, before the next feed, until that output asks for more. A reader that has gone ends the program with status 141 and sends the `Drop`. A file, a terminal and a command substitution ask always. It is `stdout_wanted`, moved to where both callers reach it.

The wait is for paged programs alone. A `Ran` has all its output in hand, and waiting would only delay it.

This adds the one hazard `ls` already has. A reader that waits for the writer to finish before it reads, such as `{ grep -r x /d; touch /tmp/done; } | { until [ -e /tmp/done ]; do sleep 1; done; cat; }`, never sees the end if there is more than one page. A real pipe has the same fault at 64 KiB; here it can come sooner.

The field changes the shapes between the machine, its WebAssembly module and the binding. `PROTOCOL_VERSION` and `EXPECTED_PROTOCOL` are raised by one, to the number after the one in the tree when this lands.

### 10. `grep -r` and `find` print in path order, a page at a time

Decided 2026-12-25: a served `grep -r` and `find` print the files of a root in path order. Bash leaves the order of a directory free, GNU grep prints `readdir`'s, and only path order lets a page be printed before the next is read.

**The sizes.** The first page asks for `FIRST_PAGE = 100` files and each later one for `LATER_PAGE = 5_000`. A small first page is what `| head` wants. A large later page matters because each page reads its candidates again (see Cost). MongoDB's cursors do the same, with 101 documents first and then up to 16 MB; that is from its public documentation, recalled and not looked up here.

**Which calls a `grep` makes.** The roots are taken as named, after the one `stat`, and the first of these that fits is used:

- **`-q`**: `output_mode="files"` and `limit=1`; see decision 13.
- **Every root is a file**: one call with no page and printed in the order named, as today. A ranked list keeps its order, and a step with a list stays one call.
- **`-c` and `-L`**: one call with no page and the listing beneath, both bounded by 25,000 files, as today, now printed in path order.
- **Otherwise** the roots are split into *runs*. A run is a stretch of consecutive roots whose places strictly ascend and of which none lies beneath another. The place of a file is its path, and of a directory its path and a `/`. One run is one sequence of pages over all its roots, so `grep -r x a b c` stays one call a page. A later page leaves out the roots that end before its key.
- **More than 16 runs** fall back to one call with no page, as today. That needs 16 breaks of order in one line. A shell's `*` breaks it only where a directory's name begins a neighbour's, as `src` and `src.md`.

**What it carries from page to page**: whether a line was selected, whether there was trouble, whether a `--` is due between groups, the `allow_scan` it settled on, and the lines of error already printed, so none is printed twice. `report_facts` takes that set as an argument.

**The scan.** The bounds stay. A pattern the index cannot look up is refused by the first page, counted against 25,000 files over all the directories, and asked again with `allow_scan`. Later pages of the line pass `allow_scan` at once. `-v` is counted before its first page, as today.

**The end.** A page with a key goes on. A page that failed prints its reasons and ends its run; the next run is still read. The last page's status is 2 for trouble, then 0 for a match, then 1. Errors for operands that are not there come first, in a reply of their own.

**`find`** prints each start itself and then the pages of one `glob` beneath it, start by start. It applies its tests to each page. A `truncated` warning beside a key is not printed, since the next page takes up there; without a key it is, with status 1, as today.

**A line reads a store that moves.** Each page is judged under the caller's rights at that moment, and sees what was written since, as `ls` does and as a real walk does. So a loop that writes new matching files ahead of the key can feed itself. The line's `verb_calls` ends it.

### 11. The library takes `--include` and `--exclude` as GNU grep does

Decided 2026-12-25: `--include=GLOB`, `--include GLOB`, `--exclude=GLOB` and `--exclude GLOB` are served by the library. Each rule below is what GNU grep 3.11 printed (EXECUTED).

- **Among the options that match a file, the last typed wins.** A file that none matches is searched, unless the first option typed is an `--include`.
- **A file found by a walk** is matched by its own name alone. `--exclude=sub/c.md` leaves out nothing beneath `d`.
- **A file named on the line** is matched by its text as typed, and by what follows each `/` of it. `--exclude=a.md`, `--exclude=d/a.md` and `--exclude='d/*'` each leave out `d/a.md`.
- **The pattern** is GNU `fnmatch` with no flags: `*` matches a `/` and a leading dot, brackets may hold `^` and classes, a backslash quotes, and a brace is a plain character. `find`'s `compile` is that (`crates/vfs-shell/src/programs/files/find.rs:384`), and moves to where both reach it.
- **Not filtered**: a directory, named or met, and standard input. A named file that is not there is reported whatever the filters say.

`--exclude-from` and `--exclude-dir` stay unserved.

### 12. A form the index does not serve is counted before it walks

Decided 2026-12-25: every form with a filter that `plan_grep` hands back today becomes a `WalkPlan`, counted against 1,000 entries, because the library now walks for it.

- They are: an `--include` after an `--exclude`; a glob that the verbs read otherwise; a filter over a named file; a filter beside `-o`, `-b`, `-Z`, `-f` or a count that is not served. `parse_grep_host` answers `Walk` for the first and for those letters, `plan_grep` for the rest. The parser also reads `--include GLOB`, with no `=`.
- **`-c` and `-L` with filters are served.** The listing beneath takes the filters: the one `--include`, or `{a,b}` of several, as its pattern, and the excludes as `globs_not`. An `--include` that holds a comma beside another walks. This mends the wrong answer of `-L`.
- A line with `--files-from` never goes to the library. Its refusals stay as they are.

### 13. One named file prints no name, and `-q` stops at its first match

Decided 2026-12-25, for the library and the served form alike:

- **The name.** Without `-h` or `-H`, a name stands before a line when more than one operand is named, or when the one named is a directory, or when none is and `-r` reads `.`. A missing operand counts: `grep -r ab d/a.md nope` prints names. `grep -r ab -` prints none. A line with `--files-from`, which GNU has not, keeps its names.
- **`-q` in the library** takes its operands one at a time: `stat`, walk, read, then the next. It returns 0 at the first match, so a later operand is neither looked at nor named. An operand that was missing before the match has been named, as GNU does. Every other form keeps today's two passes.
- **`-q` served** splits the operands at each one that is not there. It asks for one file of the first stretch, and is silent with status 0 if one matched. If not, it names the missing ones and goes on. More than 16 stretches fall back to one call over all, with every missing operand named first.

### 14. `{,n}` is read as `{0,n}`

Decided 2026-12-25: `quantified` in `crates/vfs-shell/src/machine/regex/parse.rs` takes an absent lower bound before a comma as 0. `\{,n\}` follows, since a basic pattern is rewritten to an extended one first. `{,}` is `*`. What `{0,n}` accepts or refuses, `{,n}` does.

The engine also reads the patterns of `sed` and of `[[ =~ ]]`. Bash and GNU sed on this machine read `ab{,1}$` and `ab{,}$` as GNU grep does (EXECUTED, by hand on 2026-12-25), so both gain. `{}`, `{,x}` and an unclosed `{` stay errors, which bash and sed answer too; GNU grep alone reads the last two as plain text.

## Cost

At the reference deployment, 150,000 verb calls a day, of which 50,000 are `glob` and `grep`, as the plan assumes.

| What | Today | After | Rides on |
|---|---|---|---|
| bodies read by `grep -r WORD / \| head`, a common word | up to 25,000 | 100 | per call |
| files held by a served `grep -r` | all | one page: 5,000 files at most, or 8 MiB of lines | per call |
| statements of a call with no page | S | S | per call |
| statements of a page | | S, then for each further round one id fetch for each id chunk, one scan for each side, and its batches of bodies | per call |
| calls to drain 25,000 matching files | 1 | 6: 100, then five of up to 5,000 | per line |
| entry rows sent to drain them, no body | 25,000 | at most 1,001 + 5 × 10,001, about 51,000 | per line |
| candidate ids looked up to drain them | 25,000 | at most 6 × 25,000, each by key | per line |
| posting bytes read to drain them | at most 4 MiB | at most 6 × 4 MiB | per line |
| bodies read to drain them | 25,000 | 25,000, each once, and at most one batch past each page | per line |
| lock, write, index visit | none | none | |

- **A page reads the postings again.** Nothing is kept between pages, so a page holds no server state and any worker may serve it. That is why the later page is large: at 1,000 files the drain would be 26 calls.
- **EXECUTED (key probe)**: over 5,000 candidate ids of 12,000 files, a key and a limit changed SQLite's 1,127 hundred steps for the whole fetch to at most 1,301, and left Postgres at 356 buffers. The rows sent fell from 5,000 to 101.
- **Several mounts.** The kernel asks each mount that lies after the page again on each page, up to `limit`, as it does for `glob` ([Mounts](../../documentation/maintainers/mounts.md)). For `grep` that repeats the reading of bodies: with `m` mounts after the page, up to `m × limit` files are verified and dropped. A line over one mount pays nothing. A sequence of mounts asked in path order would remove it, and would change the cursor's rule, which is not this part's.
- **Memory.** At most 25,000 candidate ids, one step of rows for each side, one batch of bodies of 32 MiB and one page of lines.

## Left as it is

- `search` takes no page. `max_count`, `output_mode`, context and `columns` mean what they mean.
- The 25,000 candidates of the index side, taken by id. A path-ordered intersection in the kernel is the direction.
- The door through which a program inside vfs calls `grep`. It answers files and counts, never lines.
- A list handed to `--files-from`, which is one call and is held whole.
- The four differences between a served `grep -r` and GNU's that `documentation/reference/shell.md` lists.
- GNU's reading of `{,x}` and an unclosed `{` as text, `--exclude-dir`, `--exclude-from`, and counts above 255.

## Tests

Each is written first and seen failing. Counts and states, never clocks.

**The verb, one contract for both engines**, in `tests/support/cursor_contract.py`, which the SQLite and the Postgres legs run:

- `test_grep_drains_whole[lines]`, `[files]`, `[count]`, at limits 1, 2 and 100, over a store with indexed, pending and kept-out files: the pages join to the unpaged answer, in path order, with no file twice.
- `test_a_grep_page_beside_max_count_bounds_each_file`.
- `test_a_grep_page_reads_the_bodies_it_needs`: 2,000 matching files, `limit=100`; the bodies fetched are 100.
- `test_a_page_past_the_last_candidate_reads_no_path_range`: the plan of the index side's statement does not use the path index.
- `test_a_rare_word_fills_its_page_over_several_rounds`: one match in every 1,500 pending files.
- `test_a_scan_past_its_budget_ends_in_a_key_and_drains_whole`, with `SCAN_TIER_BUDGET` lowered. No record is given.
- `test_an_index_cut_by_id_keeps_its_record_on_each_page`.
- `test_a_wall_after_a_judged_row_ends_in_a_key`, `test_a_wall_before_any_is_a_truncated_page_with_no_key` and `test_a_wall_inside_a_side_drops_the_round`.
- `test_a_hidden_row_at_the_edge_neither_shows_nor_stops_the_drain`: a caller with a hidden folder that holds the step's last row.
- `test_grep_pages_the_trash_view`, and `test_a_live_key_on_the_trash_side_starts_at_its_first_row`.
- `test_a_grep_that_names_no_page_sends_the_statements_it_sent`.

**In `tests/storage/database/test_grep.py`**, a class `TestPages`: `test_a_page_of_lines_ends_at_its_bytes`, with `GREP_PAGE_BYTES` lowered; `test_one_file_past_the_bytes_is_a_page_alone`; `test_batches_double_within_a_call`; `test_the_pending_count_stands_on_the_first_page_alone`; `test_a_damaged_file_is_named_on_its_own_page`.

**The kernel**, in `tests/base/test_listing_cursor.py`:

- `grep` joins the four tests over `LISTING_OPS`, and the storage without the trait.
- `test_a_grep_page_merges_mounts_by_the_frontier`, `test_a_grep_page_skips_what_a_deeper_mount_covers`.
- `test_a_page_of_bodies_past_the_ceiling_loses_no_mount`: three mounts, a ceiling that the first fills, drained whole.
- `test_grep_refuses_a_key_that_is_no_path_and_a_key_in_the_meta_root`.
- `tests/mcp_servers/test_directory.py::test_a_grep_of_the_servers_pages`.

**The faces**: `tests/mcp/test_tools.py::test_grep_is_given_the_wire_limit_and_answers_its_key[text]`, `[structured]`, and `test_a_cut_grep_text_prints_the_key_of_its_last_whole_file`. The sync face, the session and `GrepStep` join the tests that `glob`'s page has there.

**The machine**, in `crates/vfs-shell/tests/laws.rs`: `a_paged_program_is_fed_again_only_when_its_reader_asks`, `a_paged_program_whose_reader_has_gone_is_dropped_with_141`, `a_program_that_is_not_paged_is_fed_without_a_wait`. `crates/vfs-shell-wasm/tests/wire_roundtrip.rs` gains both values of `paged`.

**The shell**, in `tests/shell/test_programs.py`:

- `test_a_reader_of_one_line_costs_one_page[grep]`, `[find]`: 2,000 files; one call, 100 rows, status 141 in `PIPESTATUS`. First failing.
- `test_a_drained_grep_is_its_pages_and_no_more`: 5,200 files; 3 calls with `limit` 100, 5,000, 5,000.
- `test_a_quiet_grep_asks_for_one_file`.
- `test_roots_in_order_share_a_page`, `test_roots_out_of_order_print_in_the_order_named`, `test_a_file_beneath_a_named_directory_prints_twice`, `test_many_runs_fall_back_to_one_call`.
- `test_a_separator_stands_between_groups_of_two_pages`, with `FIRST_PAGE` lowered to 1.
- `test_an_error_is_printed_once_across_pages`, `test_a_page_that_fails_prints_what_came_before_and_exits_2`.
- `test_a_scanned_grep_is_counted_once_and_paged`.
- `test_capital_l_and_count_leave_out_what_the_filters_leave_out`. First failing.
- `test_a_filtered_form_the_index_cannot_serve_is_counted_before_it_walks`: over 1,000 entries it is refused, and no `read` is made.
- `tests/shell/test_host_components.py`: `test_a_dropped_program_makes_no_further_call`.

**The GNU forms**: one case for each rule of decisions 11, 13 and 14 under `tests/shell/cases/programs/grep/`, and for `{,n}` one each under the cases of `sed` and of `[[`. Each is recorded by the pinned bash image.

**Tests that change:**

- Order. The order probe ran every line of three tables of `tests/shell/test_programs.py` in both orders. In `SERVED_GREP` 5 of 46 lines move, in `SERVED_FIND` 5 of 34, and in `SERVED_LINES`, all over the tree `ctx`, 48 of 59; each prints the same lines in another order. The 43 recorded cases that hold a `find` or a `grep -r` print the same. The tree `ctx` moves only because its directory `sub` sorts before `two.txt`: it is renamed `zsub`, and that table then compares whole texts as now. The ten other lines are compared with their lines sorted. One new test, `test_a_served_grep_and_find_print_in_path_order`, holds the order.
- `LIBRARY_GREP` and `test_an_include_after_an_exclude_is_the_librarys`, which pin `is not supported`; the entry `grep -rc --include='*.md' alpha docs`, now served; and `test_grep_on_vfs_serves_the_forms_its_manual_marks`.
- `test_a_recursive_grep_over_two_hundred_files_is_one_grep_call` holds: 29 files match, fewer than one page. `test_find_over_two_hundred_files_is_one_glob_call` holds too: 100 names match, and a `glob` of exactly one page ends on it. A new case over 101 is two calls.
- Every double that spells the whole signature of `grep` gains two arguments: `tests/support/base_doubles.py`, `tests/base/test_dispatch.py`, `tests/base/test_mount_listing.py`, `tests/base/test_paths_in.py`, `tests/mcp/test_tools.py`, `tests/storage/test_protocol.py`.
- The doubles of `entries_for_scan` in `tests/storage/database/test_grep.py` and `tests/support/plan_store.py` pass the new argument on.
- The statement counts that part 9 of the other half pins for `grep`: whichever lands later changes the formula in the same pull request.

## Scope

**In:**

- `src/vfs/base.py`, `sync.py`, `session.py`, `sync_session.py`, `tool_context.py`, `steps.py`, `ops.py`: the arguments, `PagedOp`, the dispatch and decision 6.
- `src/vfs/cursor.py`, `src/vfs/results/paging.py`: the types, `refusal` and `_touches_trash`.
- `src/vfs/mcp_servers/fanout.py`; `src/vfs/mcp/verb_tool.py`, `reply.py`, `schemas.py`; `src/vfs/results/render.py`.
- `src/vfs/storage/protocol.py`; `backend.py`, `grep.py`, and `entries_for_scan` in `scope.py`.
- `src/vfs/shell/served.py`, `invocation.py`, `host_components.py`, `manuals.py`; `src/vfs/native.py` for the protocol number.
- `crates/vfs-shell/src/programs/grep.rs`, `specs/search.rs`, `programs/files/find.rs` (the move of `compile`), `machine/regex/parse.rs`, `machine/mod.rs`, `machine/exec/command.rs` and `lookup.rs`, `host/memory.rs`; `crates/vfs-shell-wasm/src/wire.rs`; `crates/vfs-core/src/shell_binding.rs` and its protocol number.
- The pages below and the tests above.

**Out:**

- The rules of the cursor, and mounts asked one after another: part 6 of the other half owns `cursor.py`.
- The time limit of a storage call: part 7 of the other half.
- The list of the public surface: [spec 10](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) adds the two arguments.
- The bounds of a scope and the walk of candidates: part 6. The gate of a pattern: part 8.
- A page for a program's own `grep`: [a program runs inside vfs](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/).

## What the docs must say

- **`grep`** (`src/vfs/base.py`), after the paragraph on `max_count`: "`after` and `limit` page the files in path order across every mount, as they page `glob`, and may stand beside `max_count`, which bounds each file. A page can be short, or empty, and still carry `next_after`: go on until it is `None`. A paged answer that reaches a budget ends its page there with no warning, because the key resumes after the last file judged. One warning stays: a pattern with more candidates than the index hands over in one call says `truncated`, and no key reaches the files it left out."
- **`SupportsPatternSearch`** (`src/vfs/storage/protocol.py`): the kernel passes `after` and `limit` to `grep` only where the storage declares `listing_cursor`.
- **`src/vfs/shell/served.py`**, the module docstring: the paragraph "A served program holds its whole answer" goes. In its place: which forms page, which are held, the two sizes, and path order.
- **[The Shell](../../documentation/reference/shell.md)**: the paragraph on directories no longer names `find` and `grep -r` among what reads whole. The section on `grep -r` and `find` says that each is one call a page, that a page is asked for when the reader wants it, and that both print in path order. The row "From the index" stays. `--include` and `--exclude` are described as decision 11 has them, and the walk's row names the filtered forms.
- **[Mounts](../../documentation/maintainers/mounts.md)**: the paragraph on a page names `grep`, and says what a mount after the page costs it.
- **[Expose over MCP](../../documentation/how-to/expose-over-mcp.md)** and the glossary's entry on a page name `grep` beside the listings.
- The manual of `grep` gains the two options, and `find`'s and `grep`'s state the order.

## Earlier decisions this reverses

- **A served program prints in the order of the library's walk** ([the shell serves the indexed verbs](../2026-11-21-the-shell-serves-the-indexed-verbs/)). It prints in path order, as the plan rules.
- **The library knows no `--include` or `--exclude`**, stated in `served.py` and pinned by a test.
- **`grep -r` always names its file**, pinned by the tests that compare both forms.
- **A budget is always a `truncated` record.** For a page of `grep` a key takes its place, except where files are out of the key's reach.

Nothing under `context/standards/` is reversed.

## Not checked

- The paged `grep_rows` was not prototyped. The costs of decisions 3 and 5 are counted from the design; the key probe ran the statement by hand, on 12,000 files, and not beside part 6's bounds.
- The wait in `feed_to_its_end` was not built, since no crate may be built here. That one page is then asked for is INFERRED from `ls -R`, which waits by the same function.
- What the kernel's `grep` costs over several mounts was read and not counted.
- That GNU grep's rules for the filters are those of its other versions.
- Whether another suite pins the old order. The order probe covers `tests/shell/test_programs.py` and the recorded cases; `tests/shell/test_host.py` and `tests/mcp/test_line_tool.py` also hold lines with `find` or `grep -r` and were not run in the new order.

## Choices to confirm

1. **A page that a budget ended carries a key and no warning.** The other side is `glob`'s: the `truncated` warning beside the key at the wall. Side taken: no warning, since nothing is lost and the shell must tell a loss from a pause. The two verbs then differ in this one case.
2. **`find` pages too.** The plan's row speaks of `grep -r`, and the source of both. Side taken: both, since the mechanism is one and `glob` already pages.
3. **`FIRST_PAGE = 100` and `LATER_PAGE = 5_000`.** Smaller later pages hold less and read the candidates more often: at 1,000 files the drain above is 26 calls and not 6. Side taken: 5,000, held to 8 MiB of lines.
4. **Every `grep` over MCP is paged**, at 32,768 files. The other side pages only when asked. Side taken: always, as the listings are, so that an answer cut by a budget can be continued.
5. **The library serves `--include` and `--exclude` in full**, not only over a named file as the plan words it. Side taken: in full, since the rule is one and a half-served option fails in the other half.

## One line

`grep` hands out its files in pages, a shell line asks for a page only when its reader wants one, and the library's `grep` reads the forms GNU's does.
