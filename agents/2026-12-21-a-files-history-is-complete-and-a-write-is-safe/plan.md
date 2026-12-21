# A file's history is complete and a write is safe: the work that remains, in seven parts

A plan, written on 2026-12-21 against `dev` at `29591618`. It is a draft, and nothing it plans is built. It was reviewed the same day, "Fit to build" with eleven write-ins ([the review](reviews/part-1-spec-review.md)); each is made in this text, and the review's Disposition says how. It writes out what remains of spec 7 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), "A file's history is complete and a write is safe", after its first pull request. That pull request, 129, reached `dev` on 2026-12-11 as the commit `85936954`, and [its record](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/overview.md) stays where it is: seven pieces in twenty specs, all built. Part 1 is this page. Parts 2 to 5 are files in this folder, and each reads this page first. Parts 6 and 7 are not written as parts: part 6 has a draft in a directory of its own and part 7 has a ruling and no spec. Only part 2 is a spec reviewed "Fit to build"; parts 3, 4 and 5 are statements of work, written while part 2 was written and moved here with it. The work is on the branch `a-files-history-is-complete-and-a-write-is-safe-2026-12-21`, cut from `dev` at `29591618`. The branch `a-files-history-is-complete-and-a-write-is-safe` still holds the 76 commits of the first pull request as they were before the squash, and it is left as it is (choice 6).

## The outcome wanted

Spec 7's value is one sentence of the ten specs: "every body change is versioned and every delete is reversible". The first pull request made the first half true. The second half is not yet true: a path deleted, written again and deleted again holds two deleted rows, and only the newest can be listed, read or restored. An application's Undo of the first delete restores the wrong file.

```text
delete  /a.md                      one row: path /a.md, deleted_at, trash_path /.vfs/trash/a.md~20261221T145912622302Z
write   /a.md, then delete it again
ls      /.vfs/trash                /.vfs/trash/a.md~20261221T145912622302Z   the older deletion
                                   /.vfs/trash/a.md                          the newest deletion
restore /a.md                      refused, vfs.invalid.ambiguous: more than one deletion lies at this path; data says how to list them
restore /.vfs/trash/a.md~20261221T145912622302Z      the older body is back at /a.md; the newer deletion is still in the trash
```

- **Every deletion of a path is listed in the trash and is read, restored or destroyed by a path.** The application using vfs keeps nothing: no key, no identifier, no record of its own. Part 2.
- **A listing over live and deleted rows returns the same rows whole or a page at a time.** Today a `glob` over both drained a row at a time loses a deleted row. Part 3.
- **A deleted file is found by its text and its history is seen, whichever deletion holds them**, if ruled into 0.1.0. Parts 4 and 5.
- **A host that sets nothing can restore a file for a year.** Part 6.
- **A destroyed file leaves nothing in the lexical index after the next rebuild.** Part 7.

## Terms

Part 2's terms are this plan's, unchanged, and the other parts use them: a deletion, a stored path, a plain trash path, a stamp, a dated name, a dated trash path and a lookalike. Two more are used here.

- **The first pull request**: pull request 129, which built spec 7's seven pieces.
- **The first record**: [the directory](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/overview.md) that holds that pull request's specs, reviews and rulings.

## The one idea: a deletion is named by a path, and the trash lists every one

No key is handed out and none is kept. The newest deletion of a path keeps the trash path it has today. Every older one is listed beside it under the same name with the time of its delete on the end, and that dated path names the same deleted row for as long as the row exists.

| What a caller does | Today, on `dev` | After this work | Part |
|---|---|---|---|
| lists the trash after two deletions of one path | sees one row, the newest | sees both, the older under a dated name | 2 |
| reads, restores or destroys the older deletion | cannot: nothing names it | names its dated trash path | 2 |
| restores the file's own path where two deletions lie | gets the newest, silently | is refused with `vfs.invalid.ambiguous` and told how to list them | 2 |
| pages a `glob` over live and deleted rows | loses a deleted row | gets every row | 3 |
| greps or searches the trash for an older deletion's text | finds nothing | finds it at its dated path, if ruled in | 4 |
| asks for the versions of a deleted file | is answered `vfs.not_found` | is answered at its trash path, if ruled in | 5 |
| deletes a file and sets no period | has 90 days to restore it | has 365 | 6 |
| destroys a file | leaves its lexical rows until an unrelated write causes a new epoch to be built | leaves none after the next rebuild | 7 |

## Rulings in force

| Ruling | What it says | The part that carries it |
|---|---|---|
| 2026-12-21 | The repair of a second deletion hiding the first is in 0.1.0, under spec 7. | 2 |
| 2026-12-21 | The application using vfs is not required to keep a key for a deletion. | 2, decision 1 |
| 2026-12-12 | A year is the standard lifetime before anything is destroyed for good, the trash included. | 6 |
| 2026-12-10, ruling 5 of the first record | A destroy marks the index stale, and the next `rebuild()` drops the destroyed file's lexical rows. | 7 |
| 2026-12-09, piece 6 of the first record | A deleted file keeps its derived rows until it is destroyed, so `grep` and `search` in the trash keep working. | 4 reads it; 7 ends it at the destroy |

Three directions were given on 2026-12-21 and are not rulings: a date is tacked onto the name when two deletions collide; a restore of a path with more than one deletion asks which is meant; and a listing shows each deletion with its date. Part 2 builds on each and puts each under its Choices to confirm, as its choices 2, 1 and 8.

The rulings of the first record stand, and so do the decisions of [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md) that part 2 does not name under Earlier decisions this reverses.

## What the tree holds on `dev`

Read at `29591618`. Run means a probe kept under [probes/](probes/part-2/output.txt), on an in-memory SQLite store.

- **The first pull request's seven pieces are built**: listing and reading versions, the salvage read, `replace=` on a move and a copy, the copy across mounts, the replay table, ranged-read integrity, the trash emptied in slices, and a restore out of a deleted directory (READ, the first record's overview).
- **The trash view lists the newest deleted row at a path and no other.** One term does it for `ls`, `tree`, `glob`, `grep` and `search` (`src/vfs/storage/backends/database/descent.py:413`). Run (`probes/part-2/p01.py` to `p03.py`): after two deletions of `/a.md` each of the five verbs shows one row.
- **Any number of deleted rows share a stored path**, and one index holds them in the order of their delete times: `ix_vfs_entries_trashed_path (path, deleted_at, name_generation)` (`src/vfs/models/rows.py:529`).
- **A page of a `glob` that holds both sides of the tombstone loses a row.** Run ([`probes/part-3/p01.py`](probes/part-3/output.txt)): three rows read whole, two when drained at `limit=1`.
- **`versions` at a trash path answers `vfs.not_found`** (run, `probes/part-2/p01.py`).
- **The trash's default period is 90 days** (`src/vfs/storage/backends/database/retention.py:74`).
- **A destroy removes the entry, body, version, chunk, segment and edge rows, and no lexical row.** `_purge` names no lexical table (`src/vfs/storage/backends/database/trash.py:1603` to `:1670`), and the module's docstring says the epoch's trigram and lexical postings stay until a full build replaces the base epoch (`trash.py:49` to `:52`). Run ([the review's probe](probes/part-1/review_what_a_destroy_leaves_in_the_lexical_tables.txt)): after a destroy and two calls of `rebuild()` the destroyed file is still named by one row of each lexical table, and the epoch has not moved; the rows go when an unrelated write causes a new epoch to be built.

## The seven parts

| Part | What is true when it is done | State on 2026-12-21 | Written from |
|---|---|---|---|
| 1 | This plan. | written; reviewed once, "Fit to build" ([the review](reviews/part-1-spec-review.md)) | the ten specs; the first record; part 2 |
| [2](part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md) | Every deletion of a path is listed in the trash and can be restored, the older ones under a dated name. | a spec of 21 decisions, reviewed four times, "Fit to build" ([the review](reviews/part-2-spec-review.md)); eight choices to confirm; not built | the rulings of 2026-12-21; [a study of nine systems](research/2026-12-21-how-nine-systems-keep-two-deletions-of-one-path-apart.md); six probes |
| [3](part-3-a-glob-over-both-sides-of-the-tombstone-pages-without-losing-a-row.md) | A `glob` over both sides of the tombstone pages without losing a row. | a statement of the defect and of one decision; not reviewed; not built | the review of part 2, which found the defect on `dev`; one probe |
| [4](part-4-grep-and-search-in-the-trash-reach-every-deleted-row-and-a-dated-trash-path-can-be-searched.md) | `grep` and `search` in the trash reach every deleted row, and a dated trash path can be searched. | a statement of the work and four open questions; no decision made; not ruled into 0.1.0 | part 2's decision 16, which leaves it out |
| [5](part-5-the-versions-of-a-deleted-file-are-listed-at-its-trash-path.md) | The versions of a deleted file are listed at its trash path. | a statement of the work and three open questions; no decision made; not ruled into 0.1.0 | part 2's decision 16, which leaves it out |
| 6 | A deleted file is kept a year before it is destroyed for good. | [a draft](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md) of 2026-12-12 in a directory of its own, checked against `dev` at `e1a5c77f`; not reviewed; not built | the ruling of 2026-12-12 |
| 7 | A destroyed file's rows leave the lexical index at the next rebuild; whether its gram postings leave with them is part 7's first decision, since the ruling names the lexical rows and the tree keeps both (`trash.py:50` to `:52`). | no spec; the finding `CC-3` and ruling 5 in [the first record](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/work-remaining-after-the-2026-12-10-review.md) | that finding and its ruling |

Part 2 is the core: the ruling of 2026-12-21 puts it in 0.1.0. Part 3 repairs a defect that every caller who pages can meet. Parts 6 and 7 are ruled and small. Parts 4 and 5 wait for a ruling.

## The order, and what waits on what

### Inside this work

- **Part 3 is the first commit of part 2's pull request** (choice 2). Part 2's decision 11 and part 3's one decision make the same function, `listing_order` in `src/vfs/paths.py`, and it is made once.
- **Part 2 follows in three commits on that pull request**, as its decision 21 says: the dated path, the listings, and the ask.
- **Parts 4 and 5 follow part 2 and a ruling.** Each needs the dated trash path part 2 makes, and each reverses one refusal of part 2's decision 16. Each is written out to [the spec template](../templates/spec.md) and reviewed before it is built.
- **Part 6 waits on nothing here.** Its draft is written out against today's `dev` first, since its line numbers were read at `e1a5c77f` and it misses three of the six places the default is spelled.
- **Part 7 waits on nothing here.** It is written from a finding and a ruling, and its first step is a probe of what a destroy leaves today.

### On spec 5

Part 17 of spec 5, built on the open branch `a-tool-is-a-file-a-grant-names-and-exec-runs`, makes the caller's address of the trash `/trash/<whole path>` and keeps the storage's address. Part 2 is written in the storage's address, and neither waits for the other. Part 2's Builds on lists the four things whichever lands second does.

### On spec 9

A named caller's `tree` on Postgres reads every deleted row, which spec 9 owns. Part 6 makes the deleted rows standing four times as many until it is fixed, by the draft's own cost.

## What each part owns

A name is made by one part and read by the others.

| Part | Names it makes | What it changes that exists |
|---|---|---|
| 2 | `dated_name`, `split_dated_name`, `dated_trash_path`, `pattern_address_of` and `MAX_STORED_NAME_LENGTH` in `src/vfs/paths.py`; `Address.deleted`; `EntryRow.trash_path`; `ErrorKind.ambiguous`, the kind `vfs.invalid.ambiguous`; the data key `vfs.trash_pattern`; the one function a delete takes its time from | `MAX_STORED_PATH_LENGTH`, 1,013 to 990; `address_of`; the trash view of `ls`, `tree` and `glob`; `stat`, `read`, `restore` and `destroy` at a trash path; the three statements that stamp `deleted_at`; the order of an unpaged listing across two mounts. No table, no index, and `SCHEMA_FORMAT_VERSION` stays 41 |
| 3 | `listing_order` in `src/vfs/paths.py`, ranking a stored path and a side; the test that drains a `glob` over both sides at every page size | `keyset.page_order`, the path reading of `src/vfs/results/paging.py`, and `cursor._order_key`, each of which becomes that function |
| 4 | none yet | part 2's decision 16 for `grep` and `search`, if it is ruled in |
| 5 | none yet | part 2's decision 16 for `versions`, if it is ruled in |
| 6 | none | `DEFAULT_TRASH_DAYS`, 90 to 365, spelled once where it is spelled six times today; the row "Deletes" of `AGENTS.md` |
| 7 | not decided | `_purge` or the rebuild, whichever the spec chooses |

### Where two parts meet

- **Parts 2 and 3: one order.** Part 3 makes `listing_order` for the rows of today, a stored path and then live before deleted. Part 2's decision 11 adds the delete time to it, ascending and the plain trash path last, which is the direction decision 12 rules; decision 11 also has the kernel order every `ls`, `tree` and `glob` by it, paged or not. Part 3's test stays as it is written; part 2's listing tests add the dated rows.
- **Parts 2 and 4: what a dated path answers to `grep` and `search`.** Part 2's decision 16 refuses a dated path with `vfs.invalid` and keeps both verbs on the newest row. Part 4 would serve it. Part 2's decision 21 puts that refusal in its first commit. It is left unbuilt only where part 4 is ruled in and lands on the same pull request; where part 4 lands after, the refusal is built and part 4 removes it.
- **Parts 2 and 5: the same, for `versions`.** Part 2's ask tells a caller how to list the deletions of a path; part 5 lets the caller see what each was before choosing.
- **Parts 2 and 6: the period.** Nothing in part 2 depends on the period, and either order of build is sound. Part 2's cost uses the year for one path, 365,000 rows at the design ceiling. Its cost of the trash head's `ls` uses the 450,000 rows standing at 90 days, which part 6 makes 1,825,000; part 2 lists them a page at a time, so the figure changes how many pages there are and not what a page costs.
- **Parts 2 and 7: `trash.py`.** Part 2 changes which row a destroy reaches, and part 7 what a destroy leaves behind. They share a file and no decision; a destroy at a dated path leaves in the index what a destroy at a plain path leaves.
- **Parts 4 and 7: the derived rows of a deleted file.** Part 4's second question is whether an older deletion keeps its lexical rows, chunks and embeddings. Part 7 removes a destroyed file's. Whichever is written second reads the other's answer, since both touch what the index holds for a row that is not live.

## Cost at the reference deployment

Each part states its own cost. These are the multipliers the work rides on, and a part that breaks one is not fit to build.

| What | Multiplier | Figure | Part |
|---|---|---|---|
| A trash listing | per verb call | one statement a page a stream; one index seek a fetched row where the newest-only term costs one today; a page of 50 inside a name holding 365,000 deletions reads 51 rows | 2 |
| The length of a listing | per verb call | a directory's trash listing is as long as its deletions and no longer as long as its names; a walk through one name at the design ceiling is 7,300 pages of 50 | 2, its choice 8 |
| A point verb at a dated path | per verb call | one equality seek a target, in the chunked statement that reads the newest row today | 2 |
| A delete | per file write | one seek added a call that deletes, a read that takes no lock; 5,000 a day and the replacing moves | 2 |
| A page of a `glob` over both sides | per verb call | nothing added; the kernel compares by another function | 3 |
| Deleted rows standing | per corpus | 450,000 to 1,825,000, a factor of about four, and four times the deleted bodies | 6 |
| A destroyed file's lexical rows | per index visit or per corpus | not known; the rebuild path is paid about 11,000,000 times a day, so part 7 states what it adds there before it is fit to review | 7 |
| The lexical rows of an older deletion | per index visit | not known; part 4's second question | 4 |

- **No read waits on a writer.** No part adds a lock. Part 2's listing reads committed rows as today, and its added seek at a delete is a read.
- **Nothing grows with the corpus in memory.** Part 2's refusal carries four small values.
- **No schema change in parts 2, 3 and 6.** Parts 4, 5 and 7 have not decided theirs.
- **Tests count, never time.** Part 2 pins its statements and seeks by count.

## Earlier decisions this work reverses

- Part 2 lists seven under its own heading. The three that reach furthest: decision 10 of the deletes spec, "the trash view shows the newest deleted row at each path", for `ls`, `tree` and `glob`; the limit of 1,013 bytes on a stored path, which becomes 990; and the rows of an unpaged listing across two mounts, which come back in the listing's order and no longer mount by mount.
- Part 6 reverses the trash's 90-day default, which is older than the first pull request and which piece 7 of the first record stored on the mount's meta row, and with it the 90-day figure of the reference deployment.
- Part 7, when written, reverses the sentence of `trash.py`'s docstring, and of the `destroy` docstrings at `src/vfs/base.py:2071` and `:2289`, that a destroyed file's trigram and lexical postings stay until a full build replaces the base epoch.
- The ten specs parked "a restore that names a version" until after 0.1.0. The ruling of 2026-12-21 took the need behind it into 0.1.0, and [the draft](../2026-12-03-a-restore-that-names-a-vid-brings-back-that-deleted-row/spec.md) is superseded by part 2.

## What is left out, and where it goes

- **A named caller's batch `restore` issues two statements a target while it holds the topology lock** (`CC-1` of the first record). No spec is written. The ten specs put the topology lock in spec 9, which waits on spec 7's trash slices, and those are built.
- **`src/vfs/storage/backends/database/lexical.py:325` to `:329` slices row-value triples above the Postgres limit the first record measured** (a sibling of `CA-1`, not probed). Spec 9. No record of spec 9 named it; a line under "Found with no spec" of the ten specs, ending "Spec 9", is added with this plan.
- **Which files one write call changed** has [a directory of its own](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md), not written out, placed under spec 2 or spec 7 and not ruled.
- **The Lows of 2026-12-10 that were confirmed and neither ruled nor built**: `S-4`, `S-6`, `S-7`, `S-14`, `Q-12` to `Q-15`, `Q-23`, and the informational `CB-4` and `CC-4`, by the first record's State line. `S-8` and `S-9` are built by its specs 17 and 18, though its "Not ruled" section still lists them. They stay there.
- **Who is recorded as the creator of a file's first version**, which the ten specs list as spec 7's one open choice. The first record's item 01 credits a file's first version to the authority that wrote it, and it is built (READ, the item's first paragraph; the code was not read again). Nothing is left for this work.

## Choices to confirm

Each is put once, with the side this plan takes.

1. **Whether parts 4 and 5 are in 0.1.0.** The side taken: neither is until ruled, and each is written out and reviewed after part 2 is built. The other side rules them in now; part 4's four questions are then answered by probes before part 2 is built, and part 4 lands on part 2's pull request so that a refusal part 4 removes is never built.
2. **Whether part 3 is the first commit of part 2's pull request or a pull request of its own before it.** The side taken: the first commit, so `listing_order` is made and reviewed once. The other side repairs `dev` sooner, and part 2 then adds the delete time to a function that exists.
3. **Whether parts 6 and 7 are built on this branch.** The side taken: no. This branch's pull request is parts 2 and 3; parts 6 and 7 share no decision with them, and each is a branch and a pull request of its own, written out in this folder first. The other side lands everything on one pull request, as the first pull request did.
4. **Whether part 7 is spec 7's.** The side taken: it is, since `destroy` is spec 7's verb and the ruling was taken in spec 7's review. The other side gives it to spec 9 with the rest of the index.
5. **Part 2's eight choices**, put in part 2 and not repeated. Three reach another part: its choice 3, oldest first, is the order part 2 adds to the function part 3 makes; its choice 6 is part 4; and its choice 8, every deletion in a directory's own listing, is the figure part 6 multiplies.
6. **The branch.** The side taken: a new branch, named for this folder, because the branch `a-files-history-is-complete-and-a-write-is-safe` holds another pull request's history and rewriting it was not asked for. The other side restarts that branch from `dev` under its own name, which discards nothing `dev` lacks: pull request 129's head is that branch's tip, `91af9b18`.

## Not checked

- Parts 3, 4 and 5 are statements and not specs fit to review. Part 6's draft was checked at `e1a5c77f` and not at `29591618`. At least six of its line numbers have moved, `retention.py:66` to `:74` among them, and it names three spellings of the default where the tree holds six: `src/vfs/storage/backends/sqlite.py:84`, `postgres.py:93` and `memory.py:76` each hold a literal 90 beside the three it lists. Built as the draft is scoped, a host that sets nothing would stay at 90 days. Part 7 has no spec.
- Nothing was run on Postgres. Every probe ran on an in-memory SQLite store.
- A destroy does not mark the index stale today: run by the plan's review, whose probe and output are under [probes/part-1/](probes/part-1/review_what_a_destroy_leaves_in_the_lexical_tables.txt), two calls of `rebuild()` after a destroy left the destroyed file's rows in `vfs_lex_docs`, `vfs_lex_postings` and `vfs_lex_df`, and a rebuild after an unrelated write dropped them. On SQLite only.
- Whether `tree` or `ls` can hold both sides of the tombstone in one page and lose a row as `glob` does was not run.
- The open branches of specs 5 and 6 were read for part 17 of spec 5 alone. Whether another of their parts touches a file part 2 changes was not traced.
- No test, lint or type check of `src/` or `tests/` was run for this plan, which changes neither.

## One line

What remains of spec 7 is seven parts on one page: every deletion of a path is listed in the trash and restored by a dated path with no key kept, which is specified and fit to build; a `glob` over both sides pages whole; and four smaller pieces, a year's retention and a destroyed file's index rows among them, are named with what each waits on.
