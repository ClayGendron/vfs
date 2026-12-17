# `/bin` is a directory of the root storage, and `exec` runs an entry by its mark

A part written on 2026-12-17 against the work branch at `a3277be2`, part 4 of [the plan](plan.md). It carries the spec's decisions 2, 4, 7, 9, 10, 11 and 12 for `/bin`, on the rights part 2 sets and the storage part 3 gives. `/mcp` is still answered by the router until part 5. Nothing is built and nothing here is reviewed. Every claim about the tree is read at `a3277be2`, where `src/` is the tree of `be4169d3`, or printed by [the start probe](probes/what_a_start_would_cost_by_writing_every_shipped_manual.py) ([its output](probes/what_a_start_would_cost_by_writing_every_shipped_manual_output.md)), [the race probe](probes/what_many_processes_writing_the_same_manuals_at_once_answer.py) ([its output](probes/what_many_processes_writing_the_same_manuals_at_once_answer_output.md)) and [the built-tree probe](probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse.py) ([its output](probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse_output.md)). Part 3's names are its own: `SupportsToolEntries`, `stored_tools(paths)`, the read of what is stored at many paths, `write_tools(texts)`, the system's write of tool entries, `keep_tools()`, and the mark, the column `tool` that `write_tools` alone sets and no answer to a caller shows.

## The outcome wanted

On a file system over `InMemoryStorage` with one tool of a host, `shout`, and a posture of `read` at `/`:

```
$ ls /                      # /bin is the storage's directory row, with its times
bin  dev  mcp  trash
$ stat /bin/shout           # a file's row: a version, a hash, times, x
/bin/shout  file  text/plain  412 B  x  v1
$ glob '/**/sh*'            # the storage's glob reaches /bin
/bin/shout
$ search "shout a text"     # one index, one ranking
/bin/shout
$ exec /bin/shout --text x
X
$ write /bin/mine "echo hi" # a named caller
vfs.permission_denied: /bin/mine
```

A second process of the same application, started on the same database, writes nothing at its start and reads one statement. A process that does not register `shout` and is asked `exec /bin/shout` answers status 126, "shout: the tool is not available in this process". `remove_tool("shout")` moves the entry to the trash in every process's view at once.

## Builds on

- **Part 2 of this plan**, to be built first: `exec` asks `read` at every tool's path, every builtin of bash but `.` is a word of `/bin`, and the posture and the grants decide every word for every caller. Moving the entries into the storage changes no rung a caller holds.
- **Part 3 of this plan**, to be built first: a root storage that is a `SupportsToolEntries` reads the stored hash and mark of many paths in one statement a budget slice, writes tool entries with the mark as the system, and, once the kernel calls `keep_tools`, holds every caller but the system at most at `read` at or beneath `/bin` and `/mcp`.
- **The catalogue**, built by part 4 of [the tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md): an immutable snapshot of the words vfs ships and the host's tools, swapped under `_tool_lock` by `add_tool` and `remove_tool` (`src/vfs/catalogue.py:205-258`, `src/vfs/base.py:1651-1684`).
- **The shadowed probe**, built by part 2 of the tool plan: a once-per-root step awaited by the first call that reaches a view, under `_shadowed_lock`, whose callers share one attempt and whose failure is tried again by the next call (`_check_shadowed_views`, `src/vfs/base.py:6401-6440`). The start of decision 1 below has its shape.
- **A stored script**, built by part 8 of the tool plan: `exec` of a file with the executable bit asks `read` of its caller and runs it in a new shell (`_exec_script_streams`, `src/vfs/base.py:4113-4155`).
- **The line's lookup on `PATH`**, built by part 9 of the tool plan: a word the machine's tables do not hold is looked up on `PATH`, `/bin` by default, by a `stat` of each candidate as the caller, and started by one call of `exec` (`CommandLookup` and `ExecRunner`, `src/vfs/shell/host_components.py:313-566`).

## Terms

- **An entry of `/bin`**: a stored file of the root storage at `/bin/<name>`. A **tool entry** is one whose mark is set; only part 3's `write_tools` sets it.
- **The start**: the step, once for each catalogue a process holds, that reads the stored entries of the catalogue's paths and writes the ones that differ (decision 1).
- **A call that can see `/bin`**: a call routed to the root mount whose paths include `/bin`, a path beneath it or `/`, or whose scope is `/` or nothing: `ls /`, `tree /`, a `glob`, `grep` or `search` with no path or a path at `/`, every verb at a path at or beneath `/bin`, `exec` of such a path, and the lookup on `PATH` of a line.

## What the code does today

Read at `a3277be2`, and run by the probes named.

- **`/bin` is a second implementation of every read verb.** `dispatch_view_single`, `dispatch_view_batch` and `dispatch_view_fanout` split `/bin` off the storage's paths, and `answer_bin_read`, `answer_bin_batch`, `answer_bin_fanout`, `_list_head`, `_answer_glob`, `_answer_grep` and `_answer_traverse` answer each verb from the catalogue, shaping rows by `_tool_row` and `_manual_fields` (`src/vfs/catalogue.py:296-1527`, `:1578-1672`). A row has no version, no time and no hash, and `executable` is true where the caller holds `contribute` (`_manual_fields`, `:1578-1610`).
- **A search with no path is a merge of two rankers.** `_SEARCH_HEADS` is `(BIN_HEAD, MCP_HEAD)` (`src/vfs/base.py:378`); the `/bin` head ranks the catalogue's manuals in memory by `rank_manuals` of `src/vfs/manual_search.py` and the kernel merges its answer with the mounts'. Right after a write, the built-tree probe's `search "count the lines of a file"` answered `/bin/wc`, then `/notes/zebra.md`, then `/bin/grep`, `/bin/uniq`, `/bin/tail` and `/bin/nl`: a file that shares no word with the query is ranked among manuals.
- **A manual's vector is made by each process.** `ManualVectors` embeds every manual of the catalogue when it is swapped (`_catalogue_swapped`, `src/vfs/base.py:1681-1684`; `catalogue_pending`, `src/vfs/catalogue.py:286-288`), and nothing of it is stored.
- **A tool's rights are kept at a seam address.** `BIN_SEAM_HEAD` is `/.vfs/bin` (`src/vfs/catalogue.py:153`); `tool_rungs`, `words_held` and `callable_by` ask `rungs_at` at `/.vfs/bin/<name>`. A grant at `/bin/shout` is stored at the seam and shown at the face.
- **An edge at a tool is an anchor.** `src/vfs/tool_edges.py` writes an empty file at `/.vfs/bin/<name>` the first time a tool is an end and dresses a walk's anchor as the tool's row.
- **No write reaches `/bin`.** The system's `write /bin/mine` answered `vfs.invalid`, "Cannot write beneath '/bin': vfs serves what is there", by the path grammar (`check_reserved_path`); `/bin` is in `VIEW_ROOT_NAMES`, `LISTED_VIEW_NAMES` and `_SEAM_VIEW_NAMES` (`src/vfs/paths.py:69-75`). `ls /` answers `bin` as a bare row that costs no statement.
- **`add_tool` and `remove_tool` touch no storage.** Both are plain methods that swap the catalogue under a thread lock (`src/vfs/base.py:1651-1679`); the sync class calls them directly (`src/vfs/sync.py:371-377`). The suite calls `add_tool` at 261 sites and `remove_tool` at 14.
- **What a start would cost.** The start probe wrote the 112 manuals part 2 lists, 75,957 bytes, by one batch `write` through the kernel. In memory: 34 statements and about 80 ms on a fresh storage, against 155 statements and about 105 ms for the schema's own first touch; the same batch again, 18 statements. On a SQLite file a second process starting warm: 14 statements to open, and one `glob` of `/bin` reading every `content_hash`, 2 statements, about 10 ms.
- **What many processes at once answer.** The race probe had 2, 4 and 8 file systems on one Postgres 16 schema, and 4 on one SQLite file, write the same 112 manuals at the same moment, on fresh rows and on rows present: every write succeeded, and 112 live rows and 112 versions stood after each run, with no conflict, deadlock or duplicate.
- **The suite builds many file systems.** 1,668 constructions of a file system in 142 files of `tests/`; 109 files record statements; 32 files list or glob `/` and 12 search with no path.

## The problem

`/bin` is answered by a second implementation of every read verb, ranked by a second ranker over vectors no process shares, linked through anchor rows, and judged at seam addresses, all because a tool was no row. The rulings make a tool's manual a row of the root storage. Part 3 gives the storage the means to hold it; this part writes it there, takes every read of `/bin` away from the router, and makes `exec` find what to run from the entry it reads.

## Decisions

### When and how a process writes its manuals

1. **Ruled on 2026-12-17 in its rule; the place is this part's: the start runs before the first call that can see `/bin`, and a read verb never writes.** A file system's construction does no I/O, as built. The kernel holds, beside the catalogue, the catalogue it last stored. A call that can see `/bin` and finds the two differ awaits the start of the catalogue it found, and only then is routed; a call that cannot see `/bin` awaits nothing. The start is one task for each catalogue, started by the first such call and shared by every call that arrives while it runs, under a lock of the process (`_tools_lock`) and with the shadowed probe's attempts: a failed start answers every call waiting on it with its errors, and the next call starts it again. The start is shielded from its callers: a caller whose deadline passes is answered `vfs.timeout` and a caller cancelled leaves, and the start goes on for the next. The start is the system's, in transactions of its own; the call that waits on it is a read in its own transaction after it, so no read verb's transaction writes, and the plain-read guard of `tests/conftest.py` holds. Reason: the suite builds 1,668 file systems and most never look at `/bin`, and a start at the first call of any kind would put 34 statements and about 80 ms into every one of them and every statement count of 109 files. The sides not taken: an awaited `fs.start()`, which every host would have to remember and which the sync class and the CLI would each call; the write at construction, which cannot do I/O there; and the write inside the first read's transaction, which makes a read write.
2. **Ruled on 2026-12-17: the start writes only the entries that differ.** It asks part 3's `stored_tools` of every path of the catalogue, one statement for each budget slice: 112 paths and the host's tools are one. An entry differs where no live row stands at its path, where the stored `content_hash` is not the hash `measure_text` gives the process's manual, where the mark is not set, or where the executable bit is not set. The entries that differ are handed to part 3's `write_tools` in one call, which chunks by its own budget. A start that finds nothing differs writes nothing. The shipped catalogue's texts and hashes are computed once for each interpreter, since `shipped_catalogue` is cached, and not once for each file system. Reason: the ruling's, fifty processes that start change nothing. The side not taken: a write of every entry at every start.
3. **What an entry holds.** A file at `/bin/<name>`, of `text/plain`, with the executable bit set and the mark set, whose text is: for a word of the shell, the text `NAME --help` prints (`shell_word_manual(name)`, as part 19's decision 7 of the tool plan has it); for a builtin of bash, the text `help NAME` prints (`shell_manual(name)`, part 2's decision 6); for a host's tool, the manual `compile_tool` builds (part 4's decision 8 of the tool plan). `/bin` itself is a directory the write of tool entries makes with its first entry. Nothing else of a tool is stored: its schema is in its manual, its function is in the process. Reason: an entry holds what `read` of the path answered before this part, so `cat /bin/grep` prints the same text; the difference is that it is stored, versioned and indexed.
4. **No start removes an entry.** The start writes the entries of its catalogue that differ and touches no other path beneath `/bin`. Reason: the ruling's decision 10; during a rollout an old process would remove the new version's tools.
5. **A root that is not written by its callers is not written by the start either.** Where the root mount's permission map refuses `write` at `/bin`, or its `deny_ops` hold `write`, the start reads and writes nothing, and where an entry differs it logs one `WARNING` on the tools logger for each catalogue, naming the count, and the calls are answered from what is stored. Reason: a root mounted read-only is a promise that this process changes nothing there, made by the host, and a start is no exception to it.
6. **Many processes that start at once each write what they find differs, and the storage settles it.** Two starts that read the same absent row each write it; part 3's `write_tools` is a write of the same text at the same path, which the race probe showed lands as one live row and one version on Postgres and on a SQLite file at 2 to 8 writers. No lock of the database is taken beyond the write's own commit. Reason: the probe's result; a lock held across the read and the write would hold every other start for it. An old process that starts after a new one writes its own text back, as the spec's choice 2 records, and the next new process writes the new text again.

### Adding and removing a tool after the start

7. **`add_tool` stays a plain method, and its entry is written by the next start.** It swaps the catalogue as built; the next call that can see `/bin` finds the catalogue changed and awaits its start, which reads every path of the catalogue in one statement and writes the one entry that differs. A tool added is run in a line at once, since a line reads no entry (decision 13). Reason: nothing can see the entry before that call, and an awaitable `add_tool` would change 261 call sites of the suite and every host for no answer a caller can tell apart. The side not taken: `add_tool` awaited and writing its entry before it returns.
8. **`remove_tool` is awaited, and moves the entry to the trash before it returns.** `async def remove_tool(name)`: the kernel deletes `/bin/<name>` as the system, a delete of a file that goes to the trash by the spec's choice 9, then swaps the catalogue. An entry not yet written, which the delete answers `vfs.not_found`, counts as removed. A delete refused for any other reason raises `ConnectionError` with the storage's words and leaves the catalogue as it was. A shipped name is refused as built, `ValueError`, before anything is sent. The sync class runs it on its loop. On a root that cannot keep tool entries (decision 18) it swaps the catalogue alone. Reason: the ruling's decision 10 makes `remove_tool` the one remover, and a removal held in memory until the next start would be lost by a process that ends first. The side not taken: a removal carried to the next start.
9. **A tool removed by one process is still run by another that holds it, at no entry.** After `remove_tool` in one process, `exec /bin/shout` in a second process that registered `shout` answers `vfs.not_found`, 127, as at any path with no live entry, until that process starts on a catalogue that holds it and writes it again. Reason: the entry is the one truth of what is in `/bin`; a process's own table decides only what it can run.

### What `exec` runs

10. **`exec` at a path beneath `/bin` reads the entry as the caller, then its mark as the system, and selects on the mark.** The caller's judgement is the stored script's: one `stat` of the path as the caller, answered by the storage at `read` as part 8 of the tool plan built it, so a caller below `read` is answered as part 2's decision 1 says. Where the row is a file of the root storage, the kernel asks part 3's `stored_tools` of that one path, as the system, and reads its mark. A marked entry is run by its name, the path's last segment: a word of the shell or a builtin by part 2's decision 8, a host's tool by its compiled function, as built. An entry with no mark is a stored script, run as part 8 of the tool plan runs one anywhere: only the system can have written it (part 3's cap). `exec /bin` answers `vfs.wrong_kind`, "is a directory", as at any directory. Reason: part 3's mark is the one treatment a tool's entry has, kept out of every answer a caller is shown, so `exec` never reads a manual as a script and a stored script at `/bin` is never a tool. The side not taken: selection by the path and the catalogue alone, which cannot tell an entry left by decision 4 from a name never written and answers both 127.
11. **Ruled on 2026-12-17: a marked entry whose function the process does not hold answers status 126, with words that say the tool is not available in this process.** The error is `vfs.unsupported` at the face path, detail "the tool is not available in this process", and the run's standard error is `NAME: the tool is not available in this process`, status 126. `--help` given to such an entry answers the same. Nothing is read as a script and no policy is asked. Reason: the ruling's; `unsupported` says that this process does not run it and that a retry here changes nothing. `--help` on an entry the process holds prints its own manual as built. The side not taken: `--help` printing the stored text, a read of its own, which `cat` already answers.
12. **The line's lookup on `PATH` reaches the same selection.** A word the machine's tables do not hold is found by the lookup's `stat` of `/bin/<word>` as the caller, as built, and started by one call of `exec`, which selects by decision 10: a marked entry with no function answers 126 in the line with decision 11's words, and the line goes on as after any command that failed. Reason: one selection for a tool, by whichever route it is reached.
13. **A word typed in a line is run by the process's tables, by the rights of its path, and reads no entry.** Part 2's one `rungs_at` of every word's path, now asked at `/bin/<name>` and not at the seam, decides what the machine is handed. A line run before the start is run as after it. Reason: the plan's joint; the question is path-only and the answer is the same whether a row stands at the path or not.

### What a caller sees

14. **Every read of `/bin` is the storage's.** `stat`, `read`, `ls`, `tree`, `versions`, `glob`, `grep`, `search`, `traverse` and `grants` at or beneath `/bin` are routed to the root storage as at any path of it, with no branch of the router. A tool's row is a file's row: a version, a hash, the times of its writes, `executable` as stored, `can_write` false for every caller but the system by part 3's cap, and the fields a caller's rung shows. `ls /` answers `bin` as the storage's directory row; `tree /` walks into `/bin`; `glob /**` and `grep` and `search` with no path reach every manual the caller may read. Reason: the ruling's decision 2, no treatment a file lacks.
15. **A search has one index to ask.** The `/bin` head of `src/vfs/manual_search.py` is removed and `_SEARCH_HEADS` holds `MCP_HEAD` alone until part 5. A manual is found by its words from its write and by its vector after the next index pass, as a file is (the spec's decision 12). `_catalogue_swapped`, `catalogue_pending` and the catalogue's `search_index` are removed; `ManualVectors` and `tool_embedder=` serve `/mcp` alone until part 5 removes them. Reason: the ruling's decision 7.
16. **An edge at `/bin/<name>` is an edge at a file.** `src/vfs/tool_edges.py` loses its `/bin` end: no anchor is written at `/.vfs/bin`, and the storage stores and walks the edge between two rows as any edge. A target at a tool needs `list` at its path and a source needs `contribute`, which part 3's cap gives no caller but the system, so a caller links a file to a tool and not a tool to a file. A tool removed by decision 8 hides its edges as a deleted file does, and a restore by the system returns them. Reason: the ruling's decision 2.
17. **`/bin` is no view, and no storage is mounted there.** `bin` leaves `VIEW_ROOT_NAMES`, `LISTED_VIEW_NAMES` and `_SEAM_VIEW_NAMES` and stays in `RESERVED_ROOT_NAMES`, so `add_mount` refuses `/bin` and every path beneath it as it refuses `/home` and `/tmp`. On a root that keeps tool entries the grammar's refusal of a write beneath `/bin` is removed, and a write there is judged by part 3's cap: the system's is taken, and a caller's answers `vfs.permission_denied` where it may list the path and `vfs.not_found` where it may not. A grant, a revoke and a posture at `/bin/x` are stored at `/bin/x`. The shadowed probe seeks the four names left. Reason: a row the root storage holds at `/bin` is now the design, and only the system writes there.

### A root that cannot keep tool entries

18. **A file system whose root storage is no `SupportsToolEntries` has no `/bin`.** Nothing is listed, read, found or linked there, since nothing is stored; the grammar still refuses every write beneath `/bin`, the system's among them, with "no tool is kept by this file system's root storage"; `exec` of a path beneath `/bin` answers `vfs.unsupported`, 126, with the same words; `add_tool` raises `ValueError` naming the root storage's class; and a line runs the shell's words and builtins its caller holds, by decision 13. The start never runs. Reason: a tool that can be neither listed nor run by `exec` is a registration that lies, and a stored script at `/bin` on a root with no cap would run, for every caller who types its name, what one caller wrote. The sides not taken: the router serving `/bin` from the catalogue for such a root, a second implementation kept for roots no product storage is; and refusing such a root at construction, which refuses every host's own storage and every test double though none of them uses a tool.

### The suite

19. **The doubles of `tests/support/` keep no tool entries, and a test of a real storage counts from after its start, with no switch.** `RecorderStorage`, `BindableStorage`, `DictStorage`, `EchoStorage`, `CannedStorage` and the doubles built on them declare no `SupportsToolEntries`, so a file system over one has no `/bin` by decision 18, and a test that pins its rows, a listing of `/`, a `glob` of `/**` or a statement count sees exactly the storage's own rows; such a test that pinned the bare `bin` row loses it. A test over a real storage that counts statements makes one call that can see `/bin`, `stat /bin`, before its count starts, written in the test, or counts the start's statements where the start is the subject. A test of a real storage that pins a listing of `/` or `glob /**` names `/bin` among the rows or scopes its pattern. No keyword of the file system, no environment variable and no fixture turns the start off. Reason: a switch that turns the start off is a treatment no file has, and a test run under it pins the switch and not the file system a host builds.
20. **The start's cost to the suite is counted in the build, and its remedy is a cheaper write.** The build adds a session count of starts that wrote, kept by a spy in `tests/conftest.py` over part 3's `write_tools`, printed in the terminal summary. At most every one of the 1,668 constructions starts once; at the start probe's 80 ms that is at most about 133 s of work across the workers, about 13 s on ten. Where the count shows more than 5 s added on a ten-core machine, the remedy is part 3's write made cheaper for a fresh storage, never a switch. Reason: the plan's "not checked" makes the count a step of this build, and a suite's budget is one minute.

## Cost

Against [the reference deployment](../../AGENTS.md#the-reference-deployment-the-scale-every-idea-is-filtered-through).

| What | Rides on | Count |
|---|---|---|
| the start, fresh database | a process start, once a database's life | one read statement and one write of 112 entries and the host's tools: 34 statements and about 80 ms in memory, 32 on a SQLite file, beside 155 for the schema |
| the start, warm | a process start | one statement for up to 32,668 paths, about 10 ms for 112; no write |
| the start, after `add_tool` | a registration | one read statement and a write of one entry, at the next call that can see `/bin` |
| `remove_tool` | a removal | one delete of one file |
| a call that can see `/bin` after its start | a verb call | one comparison of two references in memory; no statement |
| `exec` at `/bin/<name>` | a verb call | two point reads: the caller's `stat` and the system's read of one mark, in place of one `rungs_at`; at most one statement more for each `exec`, 150,000 a day if every verb call were one |
| `ls /`, `glob`, `grep`, `search` with no path | a verb call | the storage's own statement, which reads `/bin`'s rows beside the rest; the head's in-memory ranking and its `rungs_at` are gone |
| a write | a file write | nothing: the mark is a column with a default |
| the entries in the index | an index visit | 112 and the host's tools beside 10,000,000 files, about one visit in 90,000 of a rebuild; a partial pass visits them only on the day they change |
| the start's write | a lock | the rows at the paths written, for the write's commit, once a process; on Postgres no read waits on it; on an in-memory SQLite root every call queues behind it once, as behind the schema; on a SQLite file every writer queues behind its commit, about 80 ms once |
| a batch | a batch | nothing: no batch writes beneath `/bin` |

At the reference deployment a rollout of fifty processes reads 112 rows fifty times and writes the changed manuals once in the first process that starts; no lock is held across a start's read and write, and no reader waits on a start's commit on Postgres. Nothing grows with the corpus. The per-call figure that grows is `exec`'s second point read, bounded by the count of `exec` calls and never by the corpus.

## Tests

Each is written and seen failing before the code. In `tests/base/test_bin_entries.py`, a new file, unless another is named; every statement is counted by the recorded SQL of the root's engine, never by time.

- `test_a_call_that_cannot_see_bin_starts_nothing`: on a fresh `InMemoryStorage` root with one tool added, `write /docs/a`, `read /docs/a` and `ls /docs` send no statement at a path beneath `/bin`, and the spy on part 3's write counts zero.
- `test_the_first_call_that_can_see_bin_waits_on_one_start`: twenty concurrent `stat /bin/shout` calls on a fresh root are each answered the stored row; the read of stored entries is sent once and the write once.
- `test_a_read_verb_writes_nothing_in_its_own_transaction`: the transaction of the first `ls /` holds no write statement; the start's write is in a transaction before it.
- `test_a_warm_start_writes_nothing`: a second file system on the same SQLite file sends one read of stored entries and no write.
- `test_only_the_entries_that_differ_are_written`: with one manual changed on disk by the system, a new file system's start writes one entry, and `versions /bin/shout` shows two.
- `test_no_start_removes_an_entry`: a file system that registers no `shout`, on a database holding `/bin/shout`, starts and leaves the entry live.
- `test_a_failed_start_answers_its_waiters_and_is_tried_again`: a root whose write of tool entries raises once answers both waiting calls with its error; the next call starts again and succeeds.
- `test_a_caller_whose_deadline_passes_leaves_the_start_running`: a caller with a short deadline is answered `vfs.timeout`; the start completes and the next call finds it done.
- `test_a_read_only_root_is_not_written_and_warns_once`: under `permissions="read_only"`, the start writes nothing and logs one `WARNING` naming the count.
- `test_add_tool_is_written_by_the_next_call_that_can_see_bin`: after the start, `add_tool(t)` then `stat /bin/t` sends one read and one write of one entry.
- `test_remove_tool_moves_the_entry_to_the_trash`: `await fs.remove_tool("shout")` answers once the entry is in `/trash/bin/shout`; a second file system on the same database answers `stat /bin/shout` `vfs.not_found`.
- `test_remove_tool_of_an_entry_never_written_succeeds`: before any start, `remove_tool` succeeds and the catalogue loses the name.
- `test_exec_runs_a_marked_entry_by_its_function`: `exec /bin/shout --text x` prints `X`, with two point reads before the function runs.
- `test_exec_of_a_marked_entry_this_process_does_not_hold_answers_126`: a second file system on the same database without `shout` answers `exec /bin/shout` with status 126, `vfs.unsupported`, "shout: the tool is not available in this process" on standard error, and the same for `--help`; no shell is started.
- `test_a_line_meets_the_same_refusal_and_goes_on`: in that second file system, the line `shout; echo after` prints the refusal and `after`.
- `test_an_unmarked_entry_beneath_bin_is_a_stored_script`: the system writes `/bin/hi` with the executable bit; `exec /bin/hi` runs it as a script.
- `test_a_caller_cannot_write_beneath_bin_and_the_system_can`: a named caller holding `read_write` at `/` is answered `vfs.permission_denied` for `write`, `delete`, `move` and `chmod` at `/bin/grep`; the system's `write /bin/hi` is taken.
- `test_a_manual_is_a_files_row`: `stat /bin/grep` answers a version, a `content_hash`, times and `executable` true; `read /bin/grep` equals `grep --help`'s text.
- `test_ls_tree_glob_grep_and_search_reach_bin_as_the_storage`: `ls /` holds the storage's `/bin` row; `tree /` and `glob /**` list the 112 shipped entries and the tool; `grep "Usage"` with no path reaches manuals; `search "count the lines of a file"` ranks `/bin/wc` first and does not rank `/notes/zebra.md`, which shares no word, above any manual that shares one.
- `test_a_grant_at_a_tool_is_stored_at_its_path`: `grants /bin/shout` answers a row at `/bin/shout`, and no row stands beneath `/.vfs/bin`.
- `test_an_edge_to_a_tool_is_an_edge_to_a_file`, in `tests/base/test_tool_edges.py`: `mkedge /docs/a.md -> /bin/grep` writes no anchor, `traverse` from `/docs/a.md` reaches the stored `/bin/grep` row, and `mkedge /bin/grep -> /docs/a.md` by a named caller answers `vfs.permission_denied`.
- `test_a_root_that_keeps_no_tools_has_no_bin`: over `RecorderStorage`, `ls /` lists `dev`, `mcp` and `trash`; `exec /bin/grep` answers `vfs.unsupported`, 126; `add_tool` raises `ValueError`; a line `echo a | wc -c` prints `2`.
- `test_no_storage_is_mounted_at_bin`, in `tests/base/test_mounts.py`: `add_mount` at `/bin` and `/bin/x` is refused as built.
- `tests/storage/database/test_bin_entries_race.py::test_many_starts_at_once_leave_one_row_and_one_version`, on the SQLite file leg and the Postgres engine legs: 4 file systems on one database start at once; 112 live rows and 112 versions stand after, with no error.

Restated, not new:

- `tests/base/test_tools.py`: every test of a router-served read of `/bin` restated against the storage's answer; every test of a row shape with no version and no time restated to a file's row; the `RecorderStorage` and `BindableStorage` cases that add a tool (`:514`, `:811`) restated over `InMemoryStorage`; every `remove_tool` call awaited.
- `tests/test_tools.py`: `test_registry_atomicity_threads_remove_independence_closed_and_sessions` and `test_decorator_descriptor_explicit_add_tool_and_sync_async_parity` restated to an awaited `remove_tool`; `test_sync_virtual_file_system_tool_registration_closed_and_session` to the sync class's `remove_tool` on its loop.
- `tests/test_bin_words.py`: `test_a_shipped_row_has_a_tools_shape` restated to a file's row; `test_every_shell_word_is_listed_where_no_tool_was_added` and `test_a_words_manual_is_what_help_prints` restated to read stored rows; `test_no_listing_of_a_named_caller_asks_a_question_where_no_tool_was_added` removed, since a listing is the storage's.
- `tests/base/test_tool_search.py`: the `/bin` head's tests removed (`test_a_search_with_no_path_ranks_a_tool_beside_a_file`, `test_which_roots_reach_a_head`, `test_a_head_answers_no_search_the_root_would_not_be_asked`, `test_a_tool_the_caller_cannot_read_changes_nothing`, `test_a_shipped_words_manual_is_ranked_by_the_posture`, `test_a_failed_rights_question_is_the_heads_failure`, `test_a_head_never_makes_a_storage_that_failed_a_warning`, `test_the_files_keep_their_storages_order`, `test_a_sole_head_answers_its_own_order_and_scores`, `test_an_unscoped_search_beside_the_shipped_words_is_a_merge`, `test_a_searchs_filters_judge_a_tool_by_its_path`, `test_a_wall_while_the_filters_are_judged_is_one_truncation`, `test_a_tool_that_matches_by_meaning_alone_follows_the_rows_that_share_a_word`, `test_grep_and_glob_with_no_path_read_no_manual`, `test_a_search_of_ten_thousand_tools_asks_one_rights_question`); the vector tests that ride on `/bin` (`test_no_search_awaits_an_embedding_of_a_manual`, `test_a_manual_is_embedded_once_by_its_text`, `test_a_provider_that_fails_is_tried_again_after_its_instant`, `test_a_query_the_embedder_does_not_answer_is_ranked_by_words`, `test_a_cancelled_search_leaves_no_query_embedding_running`, `test_tool_vectors_false_embeds_nothing`, `test_the_root_storages_embedder_is_taken_where_none_is_given`) restated through a stub server's tools in `tests/mcp_servers/test_search.py`, so `ManualVectors` keeps its coverage until part 5 removes it.
- `tests/test_manual_search.py`: `test_the_term_index_is_built_once_a_snapshot` restated to a server's snapshot; the rest stand until part 5.
- `tests/base/test_tool_edges.py`: the `/bin` anchor tests removed (`test_an_anchor_is_made_once_and_owned_by_nobody`, `test_an_anchor_written_before_a_storage_refusal_stays`, `test_a_refusal_at_an_anchor_names_the_tool_and_not_the_meta_root`, `test_an_anchor_made_through_a_session_is_no_change_of_the_session`, `test_an_anchor_the_root_cannot_write_refuses_the_batch`, `test_an_anchor_is_shown_by_no_verb`, `test_a_lone_seed_stands_where_an_anchored_one_would`); the rest at `/bin` restated as edges at a file, `test_an_edge_outlives_its_tool_and_returns_with_the_name` to decision 16's delete and restore; the `/mcp` cases stand until part 5.
- `tests/base/test_root_layout.py`: `test_ls_root_shows_the_four_views_to_system_and_named_caller_under_none_posture`, `test_ls_root_pages_at_limit_one_with_each_view_once`, `test_tree_root_lists_each_view_once_and_never_walks_beneath_it`, `test_ls_root_adds_no_storage_statement`, `test_mutations_at_views_are_refused_invalid_with_zero_statements`, `test_unscoped_glob_and_grep_match_nothing_inside_a_view` restated with `/bin` as a stored directory; `test_shadowed_probe_seeks_five_keys_whatever_the_corpus` restated to four keys.
- `tests/base/test_gates.py`: the rows of `/bin/x` in the reserved-write table (`:500-501`) restated to decision 17; the seam rows beneath `/.vfs/bin` stand as meta-root refusals.
- `tests/base/test_mounts.py:1015`: the root listing loses the bare `/bin` row on its double.
- `tests/base/test_dispatch.py`, `tests/base/test_paths_in.py`: the view routing of `/bin` removed; `/mcp` stands.
- `tests/base/test_exec_scripts.py`, `tests/shell/test_lookup.py`, `tests/shell/test_host.py`: the lookup of `/bin/<word>` answered by the storage's `stat`.
- `tests/test_paths.py`: `bin` out of `VIEW_ROOT_NAMES`, `LISTED_VIEW_NAMES` and the seam names.
- `tests/support/storage_contract.py`: the walk contract at `/.vfs/bin/x` (`:305-307`, `:2969-2987`) restated at `/.vfs/mcp/x`, which part 5 removes.
- `tests/mcp/test_serve.py`, `tests/mcp/test_schemas.py`, `tests/test_sync.py`, `tests/results/test_render.py`, `tests/base/test_homes.py`: each expectation of a bare or router-shaped `/bin` row restated to the stored row.
- `tests/storage/database/test_rights.py`, `tests/storage/database/test_replays.py`, `tests/storage/test_named_storages.py`, `tests/storage/test_grants.py`, `tests/results/test_grants.py`, `tests/support/grants_contract.py`, `tests/base/test_grant_routing.py`, `tests/base/test_exec.py`, `tests/shell/test_lookup.py`: every row at `/.vfs/bin` that stands for a tool's rights restated at `/bin`; a row there that tests only the meta root's grammar stands.

## Scope

In:

- `src/vfs/catalogue.py`: every read answer removed, `dispatch_view_single`, `dispatch_view_batch`, `dispatch_view_fanout`, `answer_bin_read`, `answer_bin_batch`, `answer_bin_fanout`, `answer_bin_search`, `_list_head`, `_answer_glob`, `_answer_grep`, `_answer_traverse`, `tool_stat_row`, `_tool_row`, `_grep_hit`, `_manual_fields`, `_catalogue_manuals`, `_judge_point`, `_point_root_error`, `catalogue_pending`, `BIN_SEAM_HEAD`, `CATALOGUE_SLICE` and the `search_index` field; `ShippedWord` and `CompiledTool` lose `seam` and `facts`; `answer_bin_exec` restated to run a marked entry by name; a pure `differing(catalogue, stored)` that answers the entries a start writes; `tool_rungs`, `words_held` and `callable_by` ask at `/bin/<name>`; the module docstring.
- `src/vfs/base.py`: the start (`_tools_lock`, `_tools_stored`, `_store_tools`), awaited where a call that can see `/bin` is routed; `remove_tool` awaited; `add_tool` refused on a root with no tool entries; `keep_tools` called in the constructor beside `keep_homes`; the `/bin` branches of `exec`, routing, the batch split and search; `_SEARCH_HEADS` without `BIN_HEAD`; `_catalogue_swapped` removed; the docstrings of `add_tool`, `remove_tool`, `exec`, `search`, `glob`, `grep` and the class.
- `src/vfs/sync.py`: `remove_tool` on the loop.
- `src/vfs/views.py`: `/bin` out of the module docstring and the listed views.
- `src/vfs/paths.py`: `bin` out of `VIEW_ROOT_NAMES`, `LISTED_VIEW_NAMES` and `_SEAM_VIEW_NAMES`; `check_reserved_path` refuses a write beneath `/bin` only where the root keeps no tool entries, by a flag the kernel passes.
- `src/vfs/manual_search.py`: the `/bin` head and its callers.
- `src/vfs/tool_edges.py`: the `/bin` end, `held_seams` for shipped words, `Tools.catalogue`.
- `src/vfs/shell/host.py`, `src/vfs/shell/host_components.py`: the word paths at the face, and the 126 of decision 11 in the lookup's `exec`.
- `tests/conftest.py`: the count of decision 20.
- The test files named.

Out: `/mcp`, its head, its anchors, its seam addresses, `tool_embedder=`, `tool_vectors=`, `add_mcp(embed=)` and `NO_TOOLS`, all part 5's; part 3's storage, read, write, mark and cap, taken as given; the rights of every word, part 2's.

## What the docs must say

- `documentation/how-to/give-an-agent-a-tool.md`: that a tool is a file at `/bin/<name>` whose text is its manual, stored in the root storage and listed, read, searched and linked as any file; that `read` runs it; that a tree published at `read` lets its readers run every tool they can read, and a host closes a tool by a posture or a grant at its path; that only the system writes beneath `/bin`; that each process writes the manuals that differ before the first call that can see `/bin`; that `remove_tool` is awaited and moves the entry to the trash for every process; that a process asked to run a tool it does not hold answers 126, "not available in this process"; and that a tool taken out of the code without `remove_tool` stays listed.
- `documentation/reference/python-api/tools.md`: `remove_tool` awaited; `add_tool` refused on a root that keeps no tools; the entry's text and its executable bit.
- `documentation/reference/access-levels.md`: that a caller holds at most `read` at or beneath `/bin` and only the system writes there, whatever the root's posture gives; that `read` runs a tool.
- `documentation/reference/shell.md`: that a word found on `PATH` beneath `/bin` with no function in the process answers 126 and the line goes on.
- `documentation/reference/python-api/ranking.md`: that a tool's manual is ranked by the one index, found by its words at once and by its vector after the next index pass, and that `/bin` has no ranker of its own.
- `documentation/reference/python-api/storage.md`: that a root storage that is no `SupportsToolEntries` has no `/bin` and takes no tool.
- `documentation/explanation/the-root-of-a-file-system.md`: that `/bin` is no view but a directory of the root storage, beside `/home` and `/tmp`, and that `/dev`, `/mcp`, `/proc` and `/trash` are the views left.
- `README.md`, the namespace block: `/bin` is a directory of the root storage that only the system writes.

## Earlier decisions this reverses

- Tool plan part 2: decision 3 for `/bin` (a view stored in no storage); decision 5 for `/bin` (rights at the seam address); decision 8 for a root that keeps tool entries (the grammar's refusal); decision 10 for `/bin` (a bare row at no statement); decision 11 for `/bin` (an unscoped pattern matches nothing inside a view); decision 12 for `/bin` (a stored row at a view's name is hidden); choice 5 for `/bin`.
- Tool plan part 4: decisions 9 (the router serves `/bin`), 10 and 12 (a tool's row and its mode), 13 and 14 (who is asked, and a storage that cannot answer shows nothing), 15 (`glob` and `grep` reach the head only when scoped), 16 (every other verb at a tool's path is the grammar's); choices 2, 5 and 6.
- Tool plan part 8: decision 1's selection, at a path beneath `/bin`, now by the mark.
- Tool plan part 15: decisions 1, 2, 5 to 10, 12, 18 and 19 for `/bin`; choice 7.
- Tool plan part 16: decisions 2, 5, 7, 9, 11, 12 and 13 for `/bin`; choices 1 and 7 for `/bin`.
- Tool plan part 19: decision 6 (a shipped entry's row is a tool's row); decision 14's selection by the catalogue; decision 22 (search ranks a shipped manual by the head).
- The tool plan's "A tool is no row of a storage", for `/bin`.

## Not checked

- Part 3 was drafted beside this and is not reviewed; its names were checked against its draft, and decision 10's two point reads rest on its rule that no answer to a caller shows the mark.
- How many of the suite's 1,668 file systems reach a start was estimated from the source and not run; decision 20 makes the build count it.
- Whether `ExecRunner` starts a `PATH` word by the kernel's `exec` in every route, a pipeline stage and a `xargs` among them, was read at its class and not traced.
- The race was run of plain batch writes, on Postgres 16 and a SQLite file; part 3's `write_tools` and the other Postgres versions were not.
- What the trash answers for an entry deleted and written again many times, a tool removed and added in a loop, was not counted.

## Choices to confirm

1. **Where the start runs.** The side taken: before the first call that can see `/bin`, shared by the calls that arrive while it runs (decision 1). The other sides: an awaited `fs.start()`, which a host can forget and which then serves an empty `/bin`; the first call of any kind, which costs every file system of the suite 34 statements.
2. **Whether `remove_tool` is awaited.** The side taken: it is, and deletes the entry before it returns (decision 8), changing 14 call sites of the suite and the public signature. The other side keeps it plain and carries the removal to the next start, which a process that ends first loses.
3. **What a root that keeps no tool entries does.** The side taken: it has no `/bin`, refuses `add_tool` and still runs a line's words (decision 18). The other sides: the router serves `/bin` for it, a second implementation kept; or such a root is refused, which refuses every host's own storage.
4. **What a read-only root does at its start.** The side taken: it writes nothing and warns once (decision 5). The other side writes as the system past the host's map, which breaks the map's promise.
5. **The error kind of decision 11.** The side taken: `vfs.unsupported`. The other side: `vfs.unavailable`, which tells a caller to retry shortly, and a retry in the same process changes nothing.

## One line

`/bin` is a directory of the root storage that each process fills with the manuals that differ before the first call that can see it; every read is the storage's, one index ranks a manual as a file, `remove_tool` is awaited and moves the entry to the trash, `exec` runs a marked entry by its name and answers 126 where the process holds no function, and a root that keeps no tool entries has no `/bin`.
