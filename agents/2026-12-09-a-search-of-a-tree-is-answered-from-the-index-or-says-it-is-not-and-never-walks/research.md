# Which grep queries the index serves in proportion to their answer, and which need a limit

Research for decision 4 of [the spec beside this memo](spec.md), written on 2026-12-09 at `37264c2d` in a box of 60 minutes. The question: for every type of query a shell line can express, is it served with a cost that follows what matched, served under a stated bound, or refused in words with what to type instead. The verb, the gram plan, the scan tier and the shell's served layer were read. One counted experiment ran on SQLite at 2,000, 20,000 and 30,000 files. Postgres was read only; no container was started.

Labels. EXECUTED means a script ran on 2026-12-09 and the claim reports its output. READ means read in the file and line cited. INFERRED means reasoning from the two.

Terms. A *gram* is a run of 3 bytes of folded text; the index holds one *posting list* per gram, the ids of the files that hold it. A *gram plan* is the set of grams every match must hold, as AND groups joined by OR. A *candidate* is a file the posting lists nominate; each candidate's body is fetched and the matcher verifies it. The *scan tier* reads bodies with no posting list. The *overlay* is the files written since the last index pass, stored `NOT encoded`, which every call scans so that no match is lost to staleness. *The cut* is `SCAN_TIER_BUDGET`, 25,000 rows a call, shared by the index side and the scan side.

## Sources

The vfs tree at `37264c2d`: `src/vfs/storage/backends/database/grep.py`, `scope.py`, `reads.py`, `dialects.py`, `src/vfs/offload.py`, `src/vfs/deadline.py`, `src/vfs/base.py`, `crates/vfs-core/src/gram_plan.rs`, `crates/vfs-shell/src/machine/mod.rs`, `src/vfs/shell/served.py`, `src/vfs/shell/patterns.py`. Earlier work cited: [the grep query planner memo](../2026-11-21-grep-query-planner/research.md), [a scoped grep finds its root by path](../2026-11-21-a-scoped-grep-finds-its-root-by-path/spec.md), and [the dirty-row budgets memo](../../context/research/2026-11-09-the-dirty-row-budgets-of-grep-and-glean.md), which measured the 25,000 and set it as one law for grep and search. The experiment script was run with the repository's installed interpreter against the installed package, which reads the same `src/` as this head.

## The answer

A pattern that yields grams, with no `-v`, is served by the index: at 2,000 and 20,000 files with 20 matching files, it issued 8 statements and read 20 bodies at both sizes (EXECUTED, section 2). Its cost follows the candidates, and the candidates follow the rarest gram of each AND group. Three kinds of query do not scale. A pattern with no gram, and any `-v`, read every body beneath the roots up to the cut of 25,000 and then truncated; the shell passes `allow_scan=True` on every line, so this is what every gramless served line does today. A pattern whose rarest gram is common fetches that gram's whole posting list, exempt from the 4 MB posting budget, so its index cost follows the corpus even when one directory is named. And the overlay reads every unindexed body beneath the roots on every call, whatever the pattern, which at the reference deployment's write rate is the largest per-call cost in the table. Two findings contradict written intent: an alternation of more than 64 literals is refused as having no gram, though `grep.py` calls bulk unions an uncapped supported shape, and a truncated answer in the shell is handed to the library's walk, which at scale ends on the line's 10,000-call budget.

## 1. The classification table

Cost columns: *matches* (cost follows the answer), *candidates* (follows the files the plan nominates, a superset of the matches), *rarest posting* (follows how many files hold the plan's rarest gram), *beneath* (follows the files under the named roots), *overlay* (follows the files written since the last pass). Every call is also bounded by the wall of 10 seconds (`src/vfs/deadline.py:36`) and by 32 MB of bodies held at once (`src/vfs/offload.py:105`).

| Query type | What the verb does | Cost follows | Bound in the code | Verdict |
|---|---|---|---|---|
| Literal of 3 or more characters, rare | Index tier: plan of its grams, rarest 4 intersected | candidates, here the matches | the cut, `scope.py:78`; posting budget past the rarest gram, `grep.py:149` | served, cost follows what matched (EXECUTED) |
| Literal of 1 or 2 characters | No gram; refused `unindexable_pattern` without `allow_scan`, scan tier with it | beneath | the cut, path-ordered, then a truncation warning | cannot be served at scale (EXECUTED) |
| Regex with a required literal (`foo.*bar`, `err(or\|no)`) | Index tier; `.*` breaks the run, an alternation forks branches | candidates | as for a literal; at most 64 variants, `gram_plan.rs:45` | served (EXECUTED) |
| Regex with no literal (`.*`, `[a-z]+`, `\d+`, `^$`, `.`) | A repetition from 0 or a class of more than 8 folded members breaks every run, `gram_plan.rs:133`, `:145`; plan is none | beneath | the cut | cannot be served at scale (EXECUTED for `[a-z]+`, `\d+`; READ for the rest) |
| Alternation of up to 64 literals | One AND group per arm, unioned; each arm's rarest gram budget-exempt | sum of each arm's rarest posting | wall between branches | served (EXECUTED at 40 arms) |
| Alternation of more than 64 literals | The alternation becomes a break, `gram_plan.rs:164`; plan is none; refused like `.*` | beneath, under `allow_scan` | the cut | cannot be served today; contradicts `grep.py:54-58` (EXECUTED at 100 arms) |
| Rarest gram common (`import`, `the`, four spaces) | Index tier; the rarest gram's whole posting list is fetched even past 4 MB, `grep.py:53-55`, `:556` | rarest posting, then candidates up to the cut | the cut on candidates; none on the first blob | served under a bound on bodies; the posting fetch follows the corpus (EXECUTED) |
| Common gram, one directory named | Ladder priced against verifying the allow-list outright, `grep.py:564-577`; defers when the blob costs more | the smaller of rarest posting and beneath | the same | served under a bound once the corpus is large; at 30,000 files the blob was still fetched whole (EXECUTED) |
| Case-insensitive (`case_mode="insensitive"`) | One folded plan serves every case mode, `gram_plan.rs:4-6` | candidates, as sensitive | as for a literal | served (EXECUTED) |
| Anchors `^` and `$` | A look-around adds no text and keeps adjacency, `gram_plan.rs:126` | candidates | as for a literal | served (EXECUTED for `^`) |
| `-w` (`word_regexp`) | Same plan; the word test is the matcher's | candidates | as for a literal | served (EXECUTED) |
| `-x` | No verb parameter; the shell does not read `-x`, `served.py:47-63`; the line walks | the walk | the line's 10,000 calls, `crates/vfs-shell/src/machine/mod.rs:76` | not served; servable as `^(?:p)$` at index cost (INFERRED) |
| Fixed string holding regex characters (`-F 'a.b*'`) | `fixed_strings=True`; the verb escapes it, `served.py:155-162`, `patterns.py:58-59` | candidates | as for a literal | served (READ) |
| Backreference, `\<`, `\w`, POSIX classes | `verb_regex` answers none, `patterns.py:6-8`; the line walks | the walk | 10,000 calls | not served; the verb's matcher has no backreference (READ) |
| `-i` over a pattern with `i`, `k`, `I`, `K` or a bracket | `case_folds_alike` refuses, `patterns.py:40`, `:76`; the line walks | the walk | 10,000 calls | not served: the verb folds these letters as GNU does except the Kelvin sign and the dotless i, and `grep -ri kernel` walks (READ) |
| Non-ASCII and case folding | Gram fold of the matcher's own HIR; a non-ASCII byte class breaks, `gram_plan.rs:139` | candidates | as for a literal | served by the verb (READ); the shell refuses non-ASCII under `-i` |
| `-v` (`invert_match`) | Scan tier over every row beneath the roots, `grep.py:264`, without `allow_scan` | beneath | the cut | cannot be served at scale (EXECUTED) |
| `-c` | Verb `output_mode="count"` at index cost; the shell then lists every file beneath the roots with one `glob` of `max_count=None`, `served.py:150`, `:172-177`, to print the zeros | candidates plus the listing beneath | none on the listing but the line's 16 MB of output | served under a bound only if the listing is bounded (READ; the verb's half EXECUTED) |
| `-l` | `output_mode="files"`, the matcher stops at a file's first line | candidates | as for a literal | served (READ) |
| `-L` | Verb `files`, then the same listing beneath as `-c` | candidates plus the listing beneath | as for `-c` | answer is the files beneath that do not match; served under a bound (READ) |
| `-m N` | Caps lines a file, never rows, `base.py:1729-1731`; every candidate is still verified | candidates | as for a literal | served; `-m1` saves no body (EXECUTED) |
| `-A -B -C` | `before_context`, `after_context`, verified in the same pass | candidates | as for a literal | served by the verb (EXECUTED); the shell does not read them today, `served.py:47-63` |
| `-o` | No verb parameter for match spans; the line walks | the walk | 10,000 calls | not served (READ) |
| `-q` | `output_mode="files"`; every candidate verified, no stop at the first hit | candidates | as for a literal | served; could stop at one row (READ) |
| One file | The root is the file; the allow-list holds one id | one body | none needed | served (READ) |
| A small directory | Allow-list of the root's ids meets the posting lists before the cut, `grep.py:295-303` | candidates in the directory | as for a literal | served (EXECUTED: 1 body for a rare literal in a 100-file directory) |
| Root of a mount, or no path | No allow-list; the whole posting list | candidates in the mount | the cut, per mount | served for a rare plan; as the common-gram row otherwise (EXECUTED) |
| `--include` and `--exclude` | `globs` and `globs_not`; the channel joins the allow-list and the pushdown | candidates in the channel | as for a literal | served (READ) |
| Root the caller sees in part | Index side: the cut is applied to surrogate ids before the view, `grep.py:243-244`, `:336-338`; scan side: the view's clauses ride the statement, so its cut counts only visible rows, `scope.py:330-334` | candidates in everyone's files | the cut | served under a bound; a caller who sees few of many candidates can get a truncated answer holding none of them (READ) |
| Answer that matches most files | Every candidate verified; rows cut at 25,000 with a warning that names what each tier took | matches, up to the cut | the cut | served under a bound (EXECUTED at 30,000) |
| Files written since the last pass | Overlay: every `NOT encoded` row beneath the roots is nominated and its body read, whatever the pattern, `scope.py:327-328`, `grep.py:353-377` | overlay beneath the roots | the cut, shared; when the index side alone fills it, the overlay is not read and the record says so, `grep.py:346-351` | served under a bound; at the reference deployment the bound is reached overnight (EXECUTED, section 3) |

## 2. The counted experiment

EXECUTED on 2026-12-09, SQLite, a shared 4-core Linux machine. Files `/dNNNN/fNNNNNN.py`, 100 to a directory, written in batches of 10,000 through `DatabaseStorage.write`, then indexed with `rebuild`. Every file holds `import`, `the`, `error`, four-space indents and a per-file token; 20 files at every size also hold `zqxneedle foo then bar`. Each query called `DatabaseStorage.grep` directly. Counts came from a SQLAlchemy `before_cursor_execute` listener and from wrappers on three functions of `grep.py`:

```python
counts = {"statements": 0, "bodies": 0, "posting_bytes": 0, "scan_rows": 0}

async def content(session, tables, profile, budget, ids):
    counts["bodies"] += len(ids)                    # bodies fetched for verification
    return await real_content(session, tables, profile, budget, ids)

async def blobs(*args, **kwargs):
    got = await real_blobs(*args, **kwargs)         # posting lists fetched
    counts["posting_bytes"] += sum(len(b) for b in got.values())
    return got

async def scan(*args, **kwargs):
    got = await real_scan(*args, **kwargs)          # scan-tier rows nominated
    counts["scan_rows"] += len(got.rows)
    return got

G.content_for_entries, G._posting_blobs, G.entries_for_scan = content, blobs, scan

@event.listens_for(storage._host.engine.sync_engine, "before_cursor_execute")
def _count(*_args):
    counts["statements"] += 1
```

The output, statements / bodies read / posting bytes / scan rows / rows returned, at each size:

| Query | 2,000 files | 20,000 files |
|---|---|---|
| `zqxneedle`, fixed | 8 / 20 / 84 / 0 / 20 | 8 / 20 / 160 / 0 / 20 |
| `foo.*bar` | 8 / 20 / 42 / 0 / 20 | 8 / 20 / 80 / 0 / 20 |
| `err(or\|no)` (in every file) | 8 / 2,000 / 6,006 / 0 / 2,000 | 8 / 20,000 / 60,009 / 0 / 20,000 |
| `ZQXNEEDLE`, insensitive | 8 / 20 / 84 / 0 / 20 | 8 / 20 / 160 / 0 / 20 |
| `zqxneedle`, `word_regexp` | 8 / 20 / 84 / 0 / 20 | 8 / 20 / 160 / 0 / 20 |
| `^    zqx` | 8 / 20 / 2,065 / 0 / 20 | 8 / 20 / 20,123 / 0 / 20 |
| `zq`, fixed, no `allow_scan` | refused, 0 statements | refused, 0 statements |
| `zq`, fixed, `allow_scan` | 3 / 2,000 / 0 / 2,000 / 20 | 3 / 20,000 / 0 / 20,000 / 20 |
| `[a-z]+`, no `allow_scan` | refused, 0 statements | refused, 0 statements |
| `\d+`, `allow_scan`, files | 3 / 2,000 / 0 / 2,000 / 2,000 | 3 / 20,000 / 0 / 20,000 / 20,000 |
| `import`, files | 8 / 2,000 / 8,008 / 0 / 2,000 | 8 / 20,000 / 80,012 / 0 / 20,000 |
| `import`, files, `/d0003/**` | 9 / 100 / 8,008 / 0 / 100 | 9 / 100 / 80,012 / 0 / 100 |
| `zqxneedle`, `/d0000/**` | 9 / 1 / 84 / 0 / 1 | 9 / 1 / 160 / 0 / 1 |
| `zqxneedle`, `invert_match`, files | 3 / 2,000 / 0 / 2,000 / 2,000 | 3 / 20,000 / 0 / 20,000 / 20,000 |
| `zqxneedle`, count | 8 / 20 / 84 / 0 / 20 | 8 / 20 / 160 / 0 / 20 |
| `zqxneedle`, context 3 and 3 | 8 / 20 / 84 / 0 / 20 | 8 / 20 / 160 / 0 / 20 |
| `the`, `max_count=1`, files | 8 / 2,000 / 2,002 / 0 / 2,000 | 8 / 20,000 / 20,003 / 0 / 20,000 |
| 100 literals `word000x\|...` | refused `unindexable_pattern`, 0 statements | the same |
| 40 literals, none present | 5 / 0 / 0 / 0 / 0 | 5 / 0 / 0 / 0 / 0 |
| `zqxneedle`, 1,000 files unindexed | 9 / 1,020 / 84 / 1,000 / 30 | 9 / 1,020 / 160 / 1,000 / 21 |
| `import`, files, 1,000 unindexed | 9 / 3,000 / 8,008 / 1,000 / 3,000 | 9 / 21,000 / 80,012 / 1,000 / 21,000 |

What the counts show. The served rows read the same 20 bodies at both sizes; their posting bytes grew from 84 to 160, the gaps between 20 ids widening, not their count. The gramless and inverted rows read every body, tenfold for tenfold. The common-gram rows grew tenfold in posting bytes, and the scoped one did too while its bodies stayed at 100. `max_count=1` read every candidate's body. The overlay rows read all 1,000 unindexed bodies for a pattern that 20 or 30 of them hold, at both sizes.

The cut, EXECUTED at 30,000 files with the same script. `import`, files: 25,000 bodies, 120,012 posting bytes, 25,000 rows, and one warning `truncated`, "at the candidate budget, with the unindexed overlay not consulted; narrow the pattern, add globs or ext filters, or scope with paths", data `{"scanned": 0, "index": 25000, "budget": 25000}`. `\d+` with `allow_scan` and `zqxneedle` with `invert_match`: 25,000 scan rows and bodies, the same warning without the overlay clause, data `{"scanned": 25000, "index": 0, "budget": 25000}`. With 1,000 files unindexed, `import` filled the cut from the index side and read no overlay row. The rare literal at 30,000 issued 17 statements where 2,000 and 20,000 issued 8, with the same 20 bodies and 160 posting bytes; one live segment held every gram at each size. The extra statements were not traced in the box.

The refusal's words, EXECUTED: `Unindexable pattern: grep pattern 'zq' yields no indexable literal; request the scan tier (allow_scan), or narrow the pattern, add globs or ext filters, or scope with paths`. Its kind is `vfs.invalid.unindexable_pattern`.

## 3. What each unbounded row costs at the reference deployment

INFERRED from the counts in section 2 and the figures of [AGENTS.md](../../AGENTS.md), "The reference deployment".

A gramless pattern or `-v` at the root of a 10,000,000-file mount reads 25,000 bodies, about 100 MB at the 4 KB median, and returns the first 25,000 paths in path order with a warning. The answer is a slice, not the answer. The same line beneath a 100-file directory reads 100 bodies and is exact. The cost of the scan follows the bodies beneath the roots, so a bound counted on that number keeps full expression where the scope is small.

A common gram: `import` cost 4 bytes of posting a file holding it (8,008 bytes for 2,000 files, 80,012 for 20,000). A gram held by 5,000,000 files is then a posting list of about 20 MB, fetched and decoded on each call, five times the 4 MB budget, to nominate 25,000 candidates the cut keeps. The posting metadata statement already knows the doc count before the blob is fetched (`grep.py:580-598`). Naming a directory defers the ladder once the blob costs more than verifying the directory: at 5,000,000 files the blob prices at about 1.1 seconds against 7.5 milliseconds for 100 candidates (`grep.py:157-159`, `:564-577`), so the scoped case is bounded by its scope; the unscoped one is not.

The overlay: every call reads every unindexed body beneath its roots. In working hours a partial pass every 15 minutes leaves 1,250 to 2,500 files unindexed, so an unscoped call reads up to about 2,500 bodies however rare its literal. If one call in ten of the 150,000 a day is a grep, an assumption, that is of the order of 40,000,000 body reads a day for files that mostly do not match. Overnight the batch writes about 45,000 files a quarter hour, past the cut: an unscoped grep then reads 25,000 unindexed bodies and is truncated, and a common-gram grep fills the cut from the index and never reads the overlay.

The shell's `allow_scan=True` on every served line (`served.py:164`) turns every gramless pattern into the scan tier with no word to the caller until the cut. Then the truncation warning makes the served layer hand the line to the library (`served.py:167-168`), whose walk lists every directory and reads every file and ends on 10,000 calls (`crates/vfs-shell/src/machine/mod.rs:76`). At the root of a large mount a gramless line therefore costs 25,000 bodies and 10,000 verb calls, and prints a budget error.

## 4. The limits to put in

Each limit bounds the work of one call and tells the caller how to narrow. None is a corpus size. INFERRED from sections 1 to 3.

1. **A scan is allowed beneath a root of at most 25,000 files, counted before any body is read.** For a pattern with no gram, and for `-v`, the verb first issues one bounded count: `SELECT entry_id FROM vfs_entries WHERE kind = 'file' AND path > :root || '/' AND path < :root || '0' LIMIT 25001`, which the planner memo measured as an index range seek costing in proportion to its limit ([R2](../2026-11-21-grep-query-planner/research.md)). At or under the bound, the scan runs and is exact. Over it, the verb refuses before reading a body, and the shell prints `grep: 'zq' has no run of 3 characters the index can look up, and /docs holds more than 25,000 files; add a literal of 3 or more characters, or name a smaller directory` and exits 2. For `-v` the words are `grep: -v reads every file beneath /docs, which holds more than 25,000; name a smaller directory`. The limit lives in the verb, as what `allow_scan` means, and the shell stops passing `allow_scan=True` blindly and passes it with this meaning. The number is the existing `SCAN_TIER_BUDGET`, one law shared with search.
2. **A common rarest gram is priced from the metadata already read, before its blob is fetched.** When every AND group's rarest gram is held by more files than the cut, and no allow-list deferral applies, the answer would be truncated anyway, so the verb refuses with what it read: `grep: 'import' is in about 5,000,000 files, more than the 25,000 one call verifies; name a directory with a path, or add a rarer literal`. The limit lives in the verb. It replaces fetching a posting list to throw most of it away; the exemption of the rarest gram from `POSTING_BYTE_BUDGET` stays for groups that fit the cut, which is the case it was written for.
3. **A truncated answer is printed, said, and never handed to the walk.** The served layer prints the rows it holds, then `grep: answer cut short at 25,000 files; name a smaller directory or a rarer pattern`, keeps the record as a fact of the line, and exits 2, as a line that names `--files-from` already does (`served.py:120-123`). When the record says the overlay was not read, it adds `files written since the last index pass were not searched`. The limit lives in the shell. This is the draft's decision 4 and the counts support it: the walk it replaces cannot answer where the cut was reached.
4. **The listing beneath `-c` and `-L` is bounded like the scan.** The served layer lists at most 25,001 files with `glob(max_count=25001)` in place of `None`; over it, it prints `grep: -c prints a line for every file beneath /docs, which holds more than 25,000; use -l for the files that match, or name a smaller directory`, with `-L` named for `-L`. The limit lives in the shell. The cost is a listing, never a body, so the bound is on output and on rows fetched.
5. **The served layer reads what the verb can answer, and refuses the rest in words.** `-x` is served as `^(?:pattern)$`, which keeps the pattern's grams. `-A`, `-B`, `-C`, `-w` and `-m` are served as the draft's decision 2 says. A pattern `verb_regex` cannot translate is refused, naming the nearest served form: `\<word\>` names `-w word`, `[[:digit:]]` names `[0-9]`, a backreference names none and says the pattern language has none. `-o` is refused until the verb returns match spans. The limit lives in the shell.
6. **An alternation wider than 64 arms is either planned as a union of plans or refused naming the split.** Today it is refused as having no gram, which contradicts `grep.py:54-58`. A union's plan is sound arm by arm, since every arm's own plan is a requirement of its own matches, so a plan built per arm at the top level keeps wide unions served at the sum of their rarest postings. Until that is built, the shell prints `grep: a pattern of more than 64 alternatives is not looked up in the index; run grep once for each 64`. The plan belongs to the engine; the interim words to the shell.

Two costs are not caller limits and are named here so they are not taken for served forms. The overlay scan reads every unindexed body beneath the roots on every call; a direction is a literal prefilter evaluated in the engine over the unindexed rows (`instr` on SQLite, `strpos` on Postgres) for a plan with a required literal, so the bodies that cannot match never cross the wire. A partial view's cut counts candidates the caller cannot see on the index side; the direction is the one the scan side already takes, the view meeting the candidate set before the cut.

## 5. Both engines

READ. The statements are the same SQLAlchemy Core on both: posting metadata, posting blobs, candidate entry rows by id, bodies by id, each chunked by the membership budget (`grep.py:580-651`, `reads.py:788-807`). On both, the blobs are decoded and intersected in the Rust kernel in the vfs process (`grep.py:523`), and every body is fetched to the process and verified there; no regex runs in the engine. So the cost of a candidate on Postgres is a network transfer of its body as well as its verification. The rarity hint that keeps the overlay seek on the `(encoded, kind)` index is declared for SQLite only (`dialects.py:520`); on Postgres the planner's statistics decide (`scope.py:303-322`). Whether Postgres serves the scan tier's `ORDER BY path LIMIT 25001` over a whole mount from the path index, stopping at the limit, or sorts every row beneath the roots, was not checked.

## What this memo does not settle

- Every row of the table marked READ was not run, among them `-x`, `-o`, `-q`, `-l`, `-L`, `--include`, a root the caller sees in part, and the shell's served layer as a whole: the experiment called the storage verb, never the shell.
- No count was taken on Postgres; the experiment to run is the same script against a `postgresql+asyncpg` URL at 2,000 and 20,000 files, with `EXPLAIN` of the scan tier's statement with no scope.
- The 17 statements of the rare literal at 30,000 files against 8 at the two smaller sizes were not traced; the experiment is the same run with the listener printing each statement.
- The bound counted before a scan in limit 1 was not built or measured inside the verb; its cost is taken from the planner memo's probe.
- The bytes per posting at 10,000,000 files were extrapolated from 4 bytes a file at 20,000 and 30,000; a gram held by half a corpus may encode denser.

## One line

A pattern with a rare run of 3 characters costs what it matched at any size; a pattern with none, `-v`, a common rarest gram and the unindexed overlay cost what lies beneath the roots, and each needs a bound counted before any body is read and words that say how to narrow.
