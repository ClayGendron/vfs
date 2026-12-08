# 08: Reading a folder into an index, and finding what changed

Asked: how a folder on the disk should be read into `.vfs/storage.db`, how a later start should find the files that are new, changed or deleted without reading the rest, what is left out of the read, what is text and what is bytes, and what each of these costs. [The plan](../../plan.md) gives the result to spec 4, [a folder is read into a database beside it](../../spec-4-a-folder-is-read-into-a-database-beside-it.md). Read on 2026-12-08: the tree at `c6a16bb4` plus this work folder, cited by path under `src/vfs/`; fresh shallow clones of git (`dbf0ae4b`, GPL-2.0-only, studied and never copied) and ripgrep (`3e85c6c1`, Unlicense or MIT); the existing clones of Mutagen (`6ccfeaaf`, MIT) and rclone (`7b2cb79d`, MIT); rsync's manual source and zoekt's `index/builder.go`, each read by URL. A clone is cited clone name first. Seven probes ran on one machine: Linux 6.18.44 x86_64, 4 virtual cores of an Intel Xeon at 2.10 GHz, 15 GB of memory, ext4 on a virtio disk mounted `relatime,nobarrier`, user 0, Python 3.13.18, SQLite 3.53.1. The machine was shared with other running jobs, at a load average between 1.5 and 4.8, so every time below is one run and none is a benchmark. A bare `x.out` or `x.py` is in [experiments/08-folder-read-in](experiments/08-folder-read-in/). A claim is marked EXECUTED when a probe ran it, READ when it was read at the place cited, and INFERRED when it follows from the two.

## The answer

Keep one small record for each file of what the disk showed the last time it was read: its size, its modification time in nanoseconds, its inode, its executable bit and the hash of its bytes. A later start then costs one `lstat` a file and one page of records for every 10,000 files, reads no file whose record still matches, and writes nothing. That is the rule git, rsync, rclone and Mutagen all use, and it was measured here at 0.6 to 0.8 seconds for 100,000 files against 47 seconds for handing every file to the storage's own unchanged test. The rule has one known hole, a change made inside the timestamp's step that leaves the size the same, and git's answer to it carries over: a record taken too close to the file's own modification time is not trusted once, and the file is hashed at the next pass. The first read is bounded by vfs's own write path, about 1,000 files a second on SQLite, and then by the index pass, about 250 to 300 files a second, which is four fifths of the whole. `.gitignore` semantics can be had exactly from vfs's own glob language with a short translation, where the two libraries tried were not exact. A file is text when the whole of it is UTF-8 with no NUL byte, which is the rule the tree already applies in two places.

## 1. What the tree does today

- **Three storages, one implementation.** `SQLiteStorage` is `DatabaseStorage` with a file path in place of a URL, and `InMemoryStorage` is `SQLiteStorage` with the path fixed, a subclass that only constructs. READ `storage/backends/sqlite.py:43-118`, `storage/backends/memory.py:40-87`. A storage is exported from `vfs` and from `vfs.storage.backends`, and no storage has a file system class of its own: a file system is `AsyncVirtualFileSystem(storage=...)`. READ `base.py:304-353`.
- **The database is opened lazily, from two places.** The storage provisions or verifies its tables at its first call (READ `storage/backends/database/engine.py:272-294`, `backend.py:1502`). A file system whose root is a SQLite storage keeps the kernel's records in the same file and reads where that file is once, when the file system is made (READ `backend.py:231-246`, `storage/protocol.py:831-844`). So the folder that holds the database must exist before either.
- **A write is one atomic batch, planned and then executed.** A batch that fails runs no statement (READ `storage/backends/database/writes.py:1-38`). A file that already holds the body an entry carries is answered `unchanged` and nothing is written (READ `writes.py:167-230`). A create mints no version; a replaced body is kept as a version row under the authority that replaced it (READ `storage/backends/database/versions.py:1-36`).
- **What a refused batch looks like.** EXECUTED `g_write_answers.out`. A file written where a directory stands, or beneath a path that is a file, refuses the whole batch with `vfs.wrong_kind`, and the error names the path that stands in the way, which in the second case is the ancestor and not the entry (cases 3 and 4). A delete that names one path the database does not hold refuses the whole batch with `vfs.not_found` naming that path (case 8). One refusal names every path that offends: two files where directories stand were both named, two missing paths of a delete were both named, and the two shapes of `vfs.wrong_kind` were named together (case 13). A directory entry for a directory that exists is `unchanged` (cases 1 and 2). The same body with the executable bit changed is `updated` and raises the row's version (case 6).
- **Hashes agree with the disk.** EXECUTED `g_write_answers.out` case 5. A text row's `content_hash` is the SHA-256 of its UTF-8 bytes and a bytes row's is the SHA-256 of its bytes (READ `models/version.py:80-93`). So for a file read without translation, the hash of the bytes on the disk is the hash in the row.
- **A table of another owner in the same file is left alone.** A table the storage does not define was made in a storage's database file; a second storage object on the file passed first touch, wrote, ran a full index pass, and the table's rows were as they were. EXECUTED `g_write_answers.out` case 12. The kernel's own tables already live in the file this way (READ `storage/backends/sqlite.py:55-58`).
- **The system actor owns nothing.** A row written under `Authority.system()` has no owner, and its version row says `actor: system`, `provenance: system`, no source identity. EXECUTED `g_write_answers.out` cases 5 and 7; READ `authority.py:239-242`, `:263-275`.
- **Names.** `normalize_path` folds a path to NFC, strips white space around each segment, and resolves `.` and `..` (READ `paths.py:530-552`). `validate_path` refuses a NUL, a control character, a lone surrogate, a bidirectional or zero-width format character, a path over 1,024 UTF-8 bytes and a segment over 255 (READ `paths.py:41-44`, `:572-594`, `:952-968`). `/.vfs` is reserved and takes no write (READ `paths.py:873-915`). An `Entry` normalizes its path when it is built, without saying so: the entry built for `/ends-with-space /x.md` holds `/ends-with-space/x.md`. EXECUTED `g_write_answers.out` case 10.
- **The index.** `rebuild` is the full pass and `refresh` the incremental one. `refresh` refuses with `vfs.unavailable`, "no index is published yet; run rebuild", until a full pass has run, and it runs no segment, edge, flag or signal pass: those are the next rebuild's work. READ `storage/backends/database/maintenance.py:143-191`, `storage/backends/database/indexing.py:516-529`. Neither pass reports progress while it runs.
- **Loading a folder by hand.** A how-to page walks a folder with `os.walk`, builds an `Entry` a file, writes in batches of 10,000 as the system actor, and says a second run "writes only the files whose contents changed". READ `documentation/how-to/load-a-folder-of-files.md:221-227`, `:235-256`, `:258-272`. It reads every file on every run.
- **No walker and no ignore rules exist in the tree.** The Rust crate depends on `memchr`, `rayon`, `regex`, `regex-syntax` and tree-sitter, and on no `ignore`, `globset` or `walkdir`. READ `crates/vfs-core/Cargo.toml`.

## 2. How git knows a file changed

- **The fields.** git keeps, for each path, the change time and the modification time in seconds and nanoseconds, the device, the inode, the owner, the group and the size. READ `git/statinfo.h:11-24`, filled at `git/statinfo.c:24-35`. A file whose fields all match is taken as unchanged with no read. READ `git/Documentation/technical/racy-git.adoc:23-55`, compared at `git/statinfo.c:64-105`.
- **Each field can be turned off, and the reasons are on record.** `core.trustctime` exists because "file system crawlers and some backup systems" move the change time. `core.checkStat=minimal` compares only whole seconds and size, for a tree shared between systems that fill the other fields differently. The device is compared only in a build that asks for it. READ `git/Documentation/config/core.adoc:114-119`, `:132-152`, `git/statinfo.c:64-105`.
- **The executable bit is one bit.** Of the mode, git compares the owner's execute bit alone. READ `git/read-cache.c:462`.
- **Racy git.** A file changed twice inside one step of the clock, with the size kept, has the same fields after the second change as after the first. git's rule: an entry whose modification time is not earlier than the time the index file itself was written is not trusted, and its content is compared. READ `racy-git.adoc:57-125`, `git/read-cache.c:492-516`. So that the next index does not have to distrust the same entries again, git stores a size of zero for them when it writes the index, which forces one content comparison later. READ `git/read-cache.c:2587-2632`. The cost is one read for each file changed within a clock step of the index write. READ `racy-git.adoc:128-200`.
- **The untracked cache** records each directory's modification time and skips listing a directory whose time has not moved. READ `git/Documentation/git-update-index.adoc:480-488`, `git/dir.c:2541-2565`. It answers which names exist. It does not answer whether a file's content changed, because a directory's time does not move when a child's content does: EXECUTED `a_stat_fields.out`, "directory mtime: after child content change moved False after child added moved True".
- **fsmonitor** is where git stops paying one `lstat` a file: a daemon watches the tree and hands git the paths changed since a token git stored. READ `git/Documentation/git-update-index.adoc:536-550`, `git/Documentation/gitformat-index.adoc:344-362`. Without it, every status is one `lstat` a tracked file. That is spec 5's ground and is not studied here.
- **Names.** `core.precomposeUnicode` makes git read a decomposed file name from a Mac file system as its composed form; `core.ignoreCase` records that the file system folds case. READ `git/Documentation/config/core.adoc:29-52`.

## 3. rsync, rclone and Mutagen: the same check, and its window

- **rsync's quick check** "looks for files that have changed in size or in last-modified time". `--checksum` compares content at the cost of reading every file on both sides. `--modify-window` widens the comparison of times, default 0, and the manual gives 1 as useful for FAT, whose times step by two seconds. READ rsync's manual source by URL, the first 100,000 characters.
- **rclone** compares size and modification time with a window that defaults to one nanosecond, and to one second where the file system stores seconds. READ `rclone/docs/content/docs.md:2368-2378`.
- **Mutagen** keeps a cache entry for each path holding the mode, the modification time, the size, a file identifier and a digest, and reuses the digest when type, time, size and identifier are all unchanged. READ `mutagen/pkg/synchronization/core/cache.proto:10-31`, `mutagen/pkg/synchronization/core/scan.go:160-185`. It keeps no change time.
- **Three of the four keep no change time.** INFERRED from the three items above and section 2. The fourth, git, offers a switch to ignore it.

## 4. An indexer that keeps its index beside a tree: zoekt

- zoekt keeps no record for each file. Before a build it compares the stored index options and the stored branch commits with the present ones, and answers one of: missing, corrupt, version mismatch, option mismatch, metadata mismatch, content mismatch, equal. Which files changed comes from git, since the tree is a repository. A delta build writes a new shard for the changed files and marks the old copies deleted. READ `index/builder.go` on zoekt's default branch, by URL.
- A file larger than `SizeMax`, 2 MiB by default, is left out of the content index unless a pattern names it as allowed to be large, and its name stays searchable. READ the same file.
- What carries over: a state word that says why an index cannot be used as it is, which vfs already has in `refresh`'s two refusals. What does not: zoekt's source of truth for changes is a version control system, and a plain folder has none. INFERRED.

## 5. Walking a tree: the `ignore` crate, and what Python has

- **The crate's order of rules** is: the walker's own overrides, then ignore files from the deepest directory up, with `.ignore` before `.gitignore`, then the repository's exclude file, then the global one, then hidden files. READ `ripgrep/crates/ignore/src/walk.rs:460-507`.
- **Its defaults.** Hidden files are skipped (`walk.rs:900`), where hidden means a name that begins with a dot (`ripgrep/crates/ignore/src/pathutil.rs:16-19`). Symbolic links are not followed (`walk.rs:589-590`). `.gitignore` files apply only inside a git repository unless `require_git` is turned off (`walk.rs:947`, `:972`). The walk crosses onto other file systems unless told not to (`walk.rs:1034`). READ.
- **Order.** The serial walker can sort by file name; the parallel walker cannot (`walk.rs:999-1018`, `:1455`). A pass that merges the walk against records kept in path order needs the walk in a fixed order. INFERRED.
- **Checking one path.** `matched_path_or_any_parents` judges a path against one ignore file and its parents' names, and its comment says it is for a path not reached by walking, since git itself never looks inside a directory it has left out (`ripgrep/crates/ignore/src/gitignore.rs:208-262`). At this commit the crate, version 0.4.35, has an `IncrementalIgnore` that keeps a snapshot for each directory, with a warning not to use it for a traversal (`ripgrep/crates/ignore/src/incremental.rs:12-41`). READ.
- **What adopting the crate would add.** It depends on `crossbeam-deque`, `globset`, `memchr`, `same-file`, `walkdir` and `regex-automata` (`ripgrep/crates/ignore/Cargo.toml`), none of which the Rust crate has today but `memchr`. READ.
- **Python.** EXECUTED `b_walk_100k.out`. `os.scandir` lists a directory and answers whether each entry is a file or a directory without a further call; `os.walk` is built on it and does not follow links unless asked. A count of 100,000 files with no `stat` took 0.12 s warm and 0.75 s with the page cache dropped. A walk with one `stat` a file took 0.38 to 0.47 s warm and 1.47 to 1.68 s cold. A walk that sorts each directory's names and yields paths in the byte order of the full path took 0.47 s warm and held 1.7 MB at its peak. The standard library has no implementation of `.gitignore` semantics: `fnmatch` and `glob` are shell patterns with no anchoring, negation or directory-only rule. The last sentence is INFERRED from the library's contents and was not read from its documentation.
- **Reading in threads does not help in Python.** EXECUTED `b_walk_100k.out`. Reading and hashing 100,000 files, 676 MB, took 2.0 s on one thread and 17.4 s on four, warm. With files of a 4 KB median the work is interpreter calls, which threads take in turns.

## 6. `.gitignore` semantics: three implementations against git

EXECUTED `e_gitignore_parity.out`, script `e_gitignore_parity.py`. A tree of 75 files with a root `.gitignore` of 28 rules and a nested one of 5 was listed by git 2.43.0 (`git ls-files --cached --others --exclude-standard` in a fresh repository), by ripgrep 14.1.0, by the Python package `pathspec` 1.1.1, and by a sketch that translates each line into vfs's own glob language and judges it with `vfs.pattern_matching.glob.compile_glob`.

| Judge | Files kept | Differs from git on |
|---|---|---|
| git | 33 | |
| ripgrep 14.1.0, the `ignore` crate | 34 | 3: it reads `{brace}.txt` as an alternation, so it keeps `{brace}.txt` and drops `brace.txt`; it does not read `[[:digit:]]` |
| `pathspec` 1.1.1 | 34 | 1: `[[:digit:]]` |
| the sketch over vfs's glob language | 33 | none |

- **Why the sketch is short.** vfs's glob language is already anchored the way a `.gitignore` line is: a pattern with a slash is matched against the path and one without against the name. READ `pattern_matching/glob.py:1-33`, `:786-790`. The translation is: strip a trailing unescaped space; a leading `!` negates; a trailing `/` matches directories only; a line with a slash other than the trailing one is anchored at the directory of its file; a backslash before `*?[]{}` becomes a class of one member; a brace is always literal; `[^...]` becomes `[!...]`; a POSIX class name becomes its ranges; and `**` that is not a whole path component reads as `*`. Within one file the last matching line wins, a deeper file is judged before a shallower one, and a directory left out is not entered, so nothing below it can be brought back.
- **Speed.** Judging 100,000 paths against 28 rules took 0.91 s with one compiled program a rule in a Python loop, 1.04 s with `pathspec`, and 0.30 s as one native set of 26 groups, which runs off the interpreter lock. The native set takes at most 64 groups a call (READ `native.py:90-128`). In a walk, most directories have no `.gitignore` of their own and the rules that apply are few.
- **What the table does not cover** is under "Not read or not checked".

## 7. Text or bytes

- **git** calls a buffer binary when a NUL byte is in its first 8,000 bytes. READ `git/xdiff-interface.c:198-204`.
- **ripgrep** calls a file binary when it holds a NUL byte, and either stops searching it or replaces the byte, by a setting. READ `ripgrep/GUIDE.md:190`, `:714-752`, `ripgrep/crates/searcher/src/searcher/mod.rs:50-95`.
- **vfs today** has the rule in two places. The shell hands a body to a write as text when its bytes decode as UTF-8, and as bytes when they do not (READ `shell/host.py:634-640`). An append keeps a file as text only when the joined bytes are UTF-8 and hold no NUL (READ `storage/editing.py:55-75`). A text entry that holds a NUL is refused (READ `models/entry.py:161-168`). A bytes entry is stored with `source="bytes"` and `render_status="pending"` and is rendered to text by an index pass where a renderer exists (READ `models/entry.py:269-280`, `models/media.py:18-36`).
- **The rule that fits all three:** text when the whole file decodes as strict UTF-8 and holds no NUL, bytes otherwise. It reads the whole file, which the read into the database does anyway. Decoding 100,000 files took 1.77 s warm. EXECUTED `b_walk_100k.out`.
- **The engine's cap.** One stored value on SQLite is at most 1,000,000,000 bytes in the build probed, readable as `MAX_LENGTH` from `PRAGMA compile_options` on the storage's own connection. EXECUTED `g_write_answers.out` case 11: the pragma listed `MAX_LENGTH=1000000000` and `getlimit(SQLITE_LIMIT_LENGTH)` on a plain connection answered the same number. A value over the cap is classified `vfs.unsupported`, "exceeded this engine's single-value limit", after the engine refuses it (READ `storage/backends/database/core.py:243-246`, `storage/backends/database/dialects.py:890-901`). A file is held whole in memory to be written.

## 8. The probes

### A. Stat fields and the clock

EXECUTED `a_stat_fields.out`, on ext4.

- `os.stat` gives size, mode, inode, device, link count, owner, group, and access, modification and change times as integer nanoseconds.
- 2,000 files created back to back had 2,000 distinct modification times; the smallest step seen was 19,555 ns.
- 2,000 rewrites of a file at the same size, each right after a `stat`, left size and modification time both unchanged in 0 cases.
- `chmod` moves the change time and not the modification time. A rename moves the change time and keeps the inode. A replace by rename that keeps size and modification time changes the inode.
- `os.utime` sets a modification time exactly, to the nanosecond, so a test can place a file in the past or the future without a clock.
- A file name that is not UTF-8 comes back from `os.listdir` as text holding a lone surrogate, which does not encode as UTF-8.
- The clock is not this fine everywhere. [Study 10](10-writing-a-change-to-a-database-and-to-a-file.md), section 5, measured ramfs on the same kernel at 15 distinct times over 5,000 files, each step 4 ms, where 1,994 of 2,000 same-size rewrites left the record equal, and where a file's time was earlier than the process's clock read before the write in 2,000 of 2,000 cases. FAT steps by two seconds (section 3). So the process's clock cannot say how old a file is; a time the file system itself stamped can.

### The tree

EXECUTED `gen_tree_100k.out`, script `gen_tree.py`. One tree serves the walk, the write and the later-start probes: 100,000 files in 10,000 directories, 675,848,299 bytes of text. File size has a median of 4,090 bytes and a mean of 6,758. A directory holds a median of 3 files and a mean of 10, the largest holds 1,533, and 29% hold none. Directory depth has a mean of 6.4 and a maximum of 14, with 25% at depth 8 or more. These are the reference deployment's shape figures at one hundredth of its size, and the largest directory is the Linux tree's.

### B. The walk

In section 5. The figures a design needs: 0.12 s to count 100,000 files, 0.47 s to walk them in order with a `stat` each, 2.0 s to also read and hash them, all warm; 0.75 s, 1.66 s and 9.8 s with the page cache dropped.

### C. vfs's write rate on SQLite

EXECUTED `c_write_rate.out`, script `c_write_rate.py`: files read as text, one `Entry` each, written 10,000 a call as the system actor into a fresh `SQLiteStorage`, statements counted by a listener on the storage's engine.

| | 3 files | 10,000 files | 100,000 files |
|---|---|---|---|
| First touch, statements | 123 | 123 | 123 |
| Write, seconds | 0.04 | 8.3 | 91.3 |
| Write, statements a batch | 31 | 104 | 86 to 116 |
| Files a second, read and write together | | 1,079 | 979 |
| Database after the writes, bytes | 1,673,624 | 200,851,368 | 1,130,608,384 |
| Full index pass, seconds | 0.2 | 34.3 | 392.1 |
| Full index pass, files a second | | 291 | 255 |
| Full index pass, statements | 113 | 1,139 | 10,426 |
| Database after the index pass, bytes | 2,165,864 | 302,202,792 | 2,221,580,632 |
| The same batches written again, seconds | | 3.4 | 47.4 |
| The same again, statements, of which changing | 5, 0 | 5, 0 | 50, 0 |

- A batch's statement count does not grow with the batch: 31 for 3 files, about 100 for 10,000.
- Reading the files took 1.3 s of the 102 s and building the entries 8.8 s; the write itself took 91.3 s.
- The database is 1.7 times the bytes of the bodies after the writes and 3.3 times after the index pass.
- The index pass is 79% of the first read's time at 100,000 files: 392 s of 494 s.
- Writing every file again, with nothing changed, issues no changing statement and still costs 47 s, because every file is read, measured and compared.

### F. One index pass at the end, or one after each batch; and what a search sees in between

EXECUTED `f_index_steps.out`, script `f_index_steps.py`: 20,000 files in four batches of 5,000.

- Four writes and then one full pass took 86.6 s, 70.0 s of it the pass. The full pass after the first batch and the incremental pass after each later one took 84.8 s, 66.7 s of it the passes. The two arrangements cost the same.
- They do not build the same index. The incremental pass runs no segment, edge, flag or signal pass (section 1), so files indexed by it alone wait for a full pass for those.
- A batch of 5,000 held the writer for 3.9 to 4.9 s; a batch of 10,000 in probe C held it for 7.8 to 11.0 s. The two probes ran at different loads and are not a controlled comparison of rates, but the hold grows with the batch in both.
- On a storage that never ran an index pass, `grep` found a word in a file just written and `search` returned the file. The same held for a file written after an index pass and before the next. So between the read and the index, a search answers correctly and pays a scan for the rows the index does not cover.
- An incremental pass over one changed file took 0.2 s and 120 statements.
- With no embedder configured, every `search` carries one warning, `vfs.unavailable`, "no embedding provider is configured; the lexical leg alone answered", and succeeds.

### D. A later start

EXECUTED `d_later_start.out`, script `d_later_start.py`, on the standard library's `sqlite3` alone: one record a path in a table keyed by path, the walk in the byte order of the full path, the table read in pages of 10,000 in the same order, the two merged.

- 109,999 records, one a file and one a directory, took 14,614,528 bytes: 133 bytes a record.
- With nothing changed, the pass took 0.79 s warm and 2.26 s with the page cache dropped, issued 11 selects, changed 0 rows, read no file, and held 7.4 MB at its peak.
- With 100 files rewritten in place at the same size, 10 deleted and 10 added, it found exactly 100, 10 and 10, in 0.60 s.
- Against probe C's 47.4 s for the same tree through the storage's unchanged test, the record is about 60 times cheaper and reads nothing.

### G. What the storage answers

In section 1. Its use to a design: a batch of the pass can be refused whole for one entry, the refusal names the path, and a refused batch has run no statement, so the batch can be sent again without that path.

## What this means for spec 4

1. **Keep a record a file and compare the disk with the record, never with the row.** Fields: size, modification time in nanoseconds, inode, the owner's execute bit, and the SHA-256 of the bytes. This is Mutagen's set (section 3) and git's without the change time, device, owner and group (section 2). Comparing with the record and not the row is also what lets a change made through vfs stand while the file on the disk is as it was.
2. **Leave the change time out.** Three of four tools do; git has a switch because crawlers and backup tools move it; and it does not survive a replace by rename, which is how spec 6 will write (study 10, section 5). What it would catch that the inode does not is a same-size rewrite in place with the modification time put back. INFERRED.
3. **Carry git's racy rule, with the file system's own clock.** Take a time from the file system at the start of a pass, by touching a file and reading its time back. A record whose file was modified within two seconds of that time, or after it, is marked, and the file is hashed at the next pass whatever its fields say. Two seconds is FAT's step, the coarsest found (section 3).
4. **The stat is the shortcut and the hash is the rule.** A file whose fields differ is read and hashed; a hash equal to the record's changes nothing but the record. So a touched file, a file checked out again, or a moved inode costs one read and no write to the file's row.
5. **Walk in the byte order of the full path and merge against records read a page at a time.** Memory is one page of records and the directories on one path of the tree; the statements are one select a page (probe D).
6. **Write through the storage's own batch write.** It is atomic, it answers `unchanged` for a body already held, which makes a crash between the write and the record harmless, and its refusals name paths (section 1, probe G). A delete of a file gone from the disk goes through the storage's delete, which keeps the deleted row.
7. **Batches of 5,000 files.** The hold on SQLite's one writer is 4 to 5 s at 5,000 and 8 to 11 s at 10,000, and the files a second are no worse (probes C and F).
8. **One full index pass at the end of a first read, the incremental pass after a later one.** Interleaving costs the same and builds less (probe F). Search is correct in between. The index pass is four fifths of a first read and reports nothing while it runs, so a progress report has a step with no count.
9. **Count first only on a first read.** The count is 0.12 s for 100,000 files warm; on a later start the number of records is the total, at no walk.
10. **Build `.gitignore` semantics on vfs's glob language.** It was exact where the `ignore` crate and `pathspec` were not, it adds no dependency, and the native set judges 100,000 paths in 0.3 s (section 6).
11. **Text is whole-file strict UTF-8 with no NUL.** Read the file as bytes with no translation, so the record's hash is the row's hash. Leave out a file over the engine's single-value cap, read off the engine, before reading it.
12. **Never build an `Entry` from a name that is not already canonical.** It would be renamed without notice (section 1). Fold a name to NFC first, as git does for a Mac file system, and leave out a name that normalizing would change in any other way.
13. **Read and hash on one worker thread.** Four threads were eight times slower (section 5). The direction for a larger folder is a kernel in the Rust crate, which this study did not build.

## Not read or not checked

- macOS and Windows. Every probe ran on Linux and ext4. APFS, HFS+, NTFS, FAT and a network file system were not probed; their timestamp steps are taken from git's, rsync's and rclone's documents.
- Whether `.vfs/storage.db` works on a network file system. SQLite's page on its write-ahead log was not reachable from the machine and was not read.
- rsync's manual past its first 100,000 characters, and rsync's source. `download.samba.org` was not reachable; the manual was read from the project's repository by URL.
- zoekt beyond `index/builder.go`, which was read by URL through a summarizing fetch. Its rule for a binary file was not seen. zoekt was not cloned.
- The Linux tree itself. The generated tree takes its largest directory from the figure in `AGENTS.md`.
- `.gitignore` rules outside the 33 lines of probe E: a pattern with a trailing escaped space, `core.excludesFile`, `.git/info/exclude`, an ignore file in a directory above the folder, and case folding under `core.ignoreCase`.
- The `ignore` crate at the commit read. The parity probe ran the installed ripgrep 14.1.0, which is older.
- A coarse clock on this machine. The racy rule's window was not exercised by a probe here; study 10 did so on ramfs.
- A cold first read. Probe C ran with the files in the page cache.
- A folder larger than 100,000 files, a file larger than 262,144 bytes, and a file that is not text. Every probed body was text.
- How many incremental index passes a search can sit on before it slows. Probe F ran three.
- Two processes on one database file.
- The cost of first touch in seconds. Its 123 statements were counted and not timed.

## Sources

- The tree at `c6a16bb4` of `dev`, plus this work folder.
- git, `dbf0ae4b031f87a2770f0f1c1d9c7db24354236f`, cloned 2026-12-08, GPL-2.0-only.
- ripgrep, `3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f`, cloned 2026-12-08, Unlicense or MIT.
- Mutagen, `6ccfeaaf`, MIT, and rclone, `7b2cb79d`, MIT: clones made for study 10 and listed in [refresh.log](refresh.log).
- rsync's manual source, `rsync.1.md` on the default branch of `RsyncProject/rsync`, read 2026-12-08 by URL.
- zoekt, `index/builder.go` on the default branch of `sourcegraph/zoekt`, read 2026-12-08 by URL.
- [Study 10](10-writing-a-change-to-a-database-and-to-a-file.md), for the coarse clock and the change time across a rename.

## One line

One record a file of what the disk last showed, compared by `lstat` in path order against pages of records, finds what changed in under a second for 100,000 files and writes nothing when nothing did; the first read is bounded by vfs's write and index passes, not by the disk.
