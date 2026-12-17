# A tool's manual is an entry of the root storage, and read runs it: the rebuild in four parts

A plan, written on 2026-12-17 against the work branch at `be4169d3`, where the nineteen parts of [the tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) are built except part 19's decisions 18 to 21. It turns the fourteen rulings of [the spec](spec.md) into parts that can be built one at a time from this directory alone: this plan and four parts, each a file of this directory. Nothing is built and nothing here is reviewed. Every fact about the tree is read at `be4169d3` or printed by a probe under [probes/](probes/), each with its output beside it. The rulings are the spec's decisions 1 to 14 and are not restated here; each part names the ones it carries.

## The outcome wanted

When the four parts are built, a tool is a file in every way a caller can see. Its manual is one row of the root storage at the tool's path. `ls /bin`, `cat /bin/grep`, `search`, `glob`, `grep`, `mkedge` and `traverse` answer it because the storage answers it, by the same code that answers any file. One rule decides who may use it: the posture and the grants of its path, for every caller, and `read` runs it. Only the system writes beneath `/bin` and `/mcp`. A process writes the manuals it registers when they differ from what is stored, and a search has one index to ask.

## The parts

| Part | What is true when it is done | Follows | Rust |
|---|---|---|---|
| 1 | This plan. | | |
| [2](part-2-read-runs-every-tool-every-builtin-of-bash-is-in-bin-and-the-posture-and-grants-decide-every-word-for-every-caller.md) | `exec` asks `read` of every tool. Every builtin of bash is an entry of `/bin` beside the shell's words. The posture and the grants decide every word, a host's tool and a connected server's tool for a named caller as for a caller with no name, a grant at a shipped path is taken, and a line is handed only the words its caller holds. A refused special builtin stops the shell that runs it with status 126, and any other refused word fails while the line goes on. All of it on the catalogue as built, still answered by the router. | nothing | yes: the machine's refused builtins, and `which` of a builtin |
| [3](part-3-the-root-storage-keeps-a-tools-entry-with-a-mark-only-the-system-sets-and-no-caller-above-read-beneath-bin-and-mcp.md) | The root storage can hold a tool's entry: a column that marks it, set by the system alone; one read of what is stored at many paths, one statement a budget slice; a write of entries by the system; and, once the kernel asks it to keep tools, no caller but the system above `read` at or beneath `/bin` and `/mcp`. Nothing in the kernel uses it yet. | nothing | no |
| [4](part-4-bin-is-a-directory-of-the-root-storage-and-exec-runs-an-entry-by-its-mark.md) | `/bin` is a name the root storage holds. A process writes the manuals that differ before the first call that can see `/bin`, `remove_tool` deletes an entry, `exec` runs an entry by its mark, and a process that holds no function for a marked entry answers 126. The router serves nothing at `/bin`; search, edges and every read are the storage's. | 2, 3 | no |
| [5](part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md) | A connected server's tools are entries beneath `/mcp/<server>/tools`, one set shared by every caller, written when the application connects or a caller's connection opens. A read opens no connection; `exec` opens the caller's. The heads of search, the anchor rows of edges, the seam addresses, `tool_embedder=`, `tool_vectors=`, `add_mcp(embed=)` and `NO_TOOLS` are gone. Resources and prompts stay as built. | 4 | no |

## The order, and what can be built side by side

- **Parts 2 and 3 are built side by side**, in two worktrees. Part 2 touches the catalogue, the shell, the edge gate's `held` keyword, the connected-server call gate and the serve check; part 3 touches the entry table, the storage protocol, the database storage's write builder and the rights compile. The one file both name is `src/vfs/storage/backends/database/rights.py`: part 2 removes `Resolution.holding` and part 3 adds `Resolution.sealed_above`. The two edits are in different methods of one class and merge without a conflict of lines; the second to land rebases on the first. No other file is shared.
- **Part 4 follows parts 2 and 3.** It needs part 2's rights, so moving the entries into the storage changes no rung a caller holds, and part 3's storage, so there is something to move them into.
- **Part 5 follows part 4.** It moves `/mcp` the way part 4 moved `/bin`, and then removes what the two moves left without a user: the in-process ranker, the anchor rows and the seam addresses.
- **Nothing else is parallel.** Parts 4 and 5 both rewrite `src/vfs/base.py`'s routing of the two heads, `src/vfs/paths.py`'s view names and the search fan-out, and part 5 removes modules part 4 still leaves a user of.

The count is the smallest the green-tree rule allows with the parallel lane kept. Part 2's three changes, `read` runs a tool, every builtin is an entry and the posture decides for every caller, share their tests and their files and are one part. Part 2 cannot merge with part 4 without making part 4 carry a Rust change and a reversal of rights beside the move of every read. Parts 4 and 5 cannot merge without one pull request that rewrites both heads, the search fan-out, the edge gate and the connected-server read path at once. Part 3 could merge into part 4, at the cost of the one parallel lane the plan has.

## What each part removes or restates, by file

| Part | Built code removed or restated | Built tests removed or restated |
|---|---|---|
| 2 | `src/vfs/catalogue.py`: `TOOL_CALL_RUNG` removed, every gate reads `VERB_RUNGS["exec"]`; `tool_rungs` loses the named caller's shortcut; `words_held` asks for every caller but the system and holds at `read`; `callable_by` holds at `read`. `src/vfs/mcp_servers/call.py`: `MCP_CALL_RUNG` and `_CONTRIBUTE_RANK` removed. `src/vfs/base.py`: `_SHIPPED_GRANT_DETAIL` and the refusal in `_route_grant` removed; `_shell_words_held` asks for every caller; the `held` seams handed to the edge verbs removed. `src/vfs/tool_edges.py`: the `held` argument. `src/vfs/storage/backends/database/backend.py`, `judgements.py`, `rights.py`: the `held=` keyword of the edge judgements and of the resolution, and `Resolution.holding`. `src/vfs/tools.py`: `shipped_words` holds every builtin of bash but `.`. `src/vfs/shell/host.py`: `_line_run` asks for every caller and `_word_tables` hands `refused_builtins`. `src/vfs/shell/host_components.py`: the `Start` gate holds at `read`. `crates/vfs-shell`: the machine's refused builtins and `lookup_which`. `crates/vfs-core/src/shell_binding.rs` and `src/vfs/_native.pyi`: one keyword. | `tests/test_bin_words.py`: the named caller's tests (`test_a_named_caller_is_shown_and_may_run_every_word`, `test_a_grant_at_a_words_path_is_refused_and_a_posture_is_taken`) restated to the posture and grants; every `contribute` in the caller-with-no-name tests restated to `read`. `tests/base/test_tools.py`, `tests/base/test_exec.py`: every call refused below `contribute` restated at `read`. `tests/mcp_servers/` call tests: the same. `tests/mcp/test_serve.py`: the check fires at `read`. `tests/base/test_tool_edges.py`, `tests/mcp_servers/test_edges.py`: the named caller's held words restated. `crates/vfs-shell/tests/laws.rs`: `which cd` prints `/bin/cd`. |
| 3 | `src/vfs/models/rows.py`: the entry table gains its mark and `SCHEMA_FORMAT_VERSION` moves by one. `src/vfs/storage/protocol.py`: `SupportsToolEntries`. `src/vfs/storage/backends/database/`: the read of stored tools, the write of tool entries, `keep_tools`, and the cap in the compile. Nothing removed. | none removed; a new contract beside `tests/support/grants_contract.py`. |
| 4 | `src/vfs/catalogue.py`: every read answer (`dispatch_view_single`, `dispatch_view_batch`, `dispatch_view_fanout`, `answer_bin_read`, `answer_bin_batch`, `answer_bin_fanout`, `answer_bin_search`, `_list_head`, `_answer_glob`, `_answer_grep`, `_answer_traverse`, `tool_stat_row`, `_tool_row`, `_grep_hit`, `_manual_fields`, `_catalogue_manuals`) removed; `answer_bin_exec` restated to run a marked entry; `BIN_SEAM_HEAD` removed. `src/vfs/views.py`: `/bin` leaves the listed views. `src/vfs/paths.py`: `bin` leaves `VIEW_ROOT_NAMES`, `LISTED_VIEW_NAMES` and `_SEAM_VIEW_NAMES`. `src/vfs/base.py`: the `/bin` branches of routing, `exec`, search and the shadowed-view check; `add_tool` and `remove_tool`. `src/vfs/manual_search.py`: the `/bin` head. `src/vfs/tool_edges.py`: the `/bin` end. | `tests/base/test_tools.py`, `tests/test_tools.py`, `tests/test_bin_words.py`: every test of a router-served `/bin` read restated against the storage's answer; the row-shape tests (no version, no time) restated to a file's row. `tests/base/test_tool_search.py`, `tests/test_manual_search.py`: the `/bin` head's tests removed, ranking restated through the index. `tests/base/test_tool_edges.py`: the `/bin` anchor tests removed, an edge at `/bin/<name>` restated as at a file. `tests/base/test_dispatch.py`, `tests/base/test_paths_in.py`: the view routing of `/bin`. |
| 5 | `src/vfs/manual_search.py` and `src/vfs/tool_edges.py` removed whole. `src/vfs/mcp_servers/directory.py`, `fanout.py`, `batch.py`: every answer of `/mcp/<server>/tools` removed; resources and prompts kept. `src/vfs/mcp_servers/registry.py`, `owner.py`, `pool.py`: the list's write of entries. `src/vfs/base.py`: `tool_embedder=`, `tool_vectors=`, `add_mcp(embed=)`, `_SEARCH_HEADS`, the `/mcp` tool branches. `src/vfs/paths.py`: `seam_address`, `face_address`, `resolve_seam_address`, `is_seam_view_path`, `_SEAM_VIEW_NAMES`, and the seam branches of `rebase_face_path`. `src/vfs/models/`: the edge model's seam check. | `tests/test_manual_search.py`, `tests/base/test_tool_search.py`, `tests/mcp_servers/test_search.py`, `tests/base/test_tool_edges.py`, `tests/mcp_servers/test_edges.py` removed or restated through the storage; `tests/support/base_doubles.py`'s `NO_TOOLS` and each test that passes it; `tests/mcp_servers/` directory tests restated to read rows; `tests/test_paths.py`'s seam tests. |

## The joints between parts

- **The rung.** Part 2 sets `read` for every tool. Part 3's cap leaves `read` the highest rung any caller but the system holds beneath `/bin` and `/mcp`, so the two rules never meet: running needs exactly what the cap leaves.
- **The rights rows.** Until part 4, a grant at `/bin/x` is stored at the seam address `/.vfs/bin/x` (plan part 2's decision 5), and a caller's rung there is judged path-only, with no row needed. From part 4 the row is stored at `/bin/x` itself. A storage built between parts 2 and 4 that holds rows at `/.vfs/bin` keeps them where no face reaches; the design is not released, so nothing is migrated.
- **The words a line holds.** Part 2 asks one `rungs_at` of every word's path for every caller. Part 4 changes nothing of it: the question is path-only, so it is the same whether a row stands at the path or not.
- **The catalogue.** It stays the process's table of what it can run, by name, through every part. Part 4 takes every read away from it and gives it the write of manuals; part 5 adds nothing to it.
- **The index.** Until part 4 a manual is ranked by the heads. Part 4 removes `/bin`'s head in the same pull request that writes `/bin`'s rows, and part 5 removes `/mcp`'s in the one that writes `/mcp`'s, so no manual is ever ranked twice.

## The problem each part answers, in one line each

- **Part 2.** The built tree runs a tool at `contribute`, lets a named caller hold every shipped word with no question, refuses a grant at a shipped path, and lists no builtin of bash, and the rulings reverse all four.
- **Part 3.** The root storage has no way to say which row is a tool's, no way for the system to write one where no caller may, and no rule that keeps a caller below `contribute` in one directory whatever the root's posture gives.
- **Part 4.** `/bin` is answered by a second implementation of every read verb, ranked by a second ranker and linked through anchor rows, and the rulings make it one directory of the one storage.
- **Part 5.** `/mcp/<server>/tools` is answered from a snapshot held in memory, one for each caller where the server acts as its caller, and the ruling makes it one shared set of rows a read reaches without a connection.

## Cost at the reference deployment

Each part costs itself against [AGENTS.md](../../AGENTS.md)'s table. The figures the parts rest on, measured by [the start probe](probes/what_a_start_would_cost_by_writing_every_shipped_manual.py), [the race probe](probes/what_many_processes_writing_the_same_manuals_at_once_answer.py) and [the built-tree probe](probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse.py):

| Multiplier | What the rebuild adds | Count |
|---|---|---|
| per process start, fresh storage | the shipped manuals written once: 50 shell words and 62 builtins of bash, 112 entries, 75,957 bytes of text | one batch write; 34 statements in memory, 32 on a SQLite file, against 155 for the schema's own first touch; about 80 ms once, against about 105 ms for the schema |
| per process start, warm | one read of every registered path's stored hash | one statement for up to 32,668 paths; 1 statement and about 10 ms for 112 |
| per process start, many at once | the same writes from several processes | 2, 4 and 8 file systems on one Postgres schema, and 4 on one SQLite file, each writing the same 112 manuals at the same moment: every write succeeded, 112 live rows and 112 versions stood after, no conflict, no deadlock and no duplicate |
| per verb call | `exec`'s judgement | one point read of the entry as the caller, the cost of a `read`'s judgement, in place of one `rungs_at` |
| per line | the words the caller holds, for a named caller too | one `rungs_at` of 112 paths: 3 statements warm and 7 to 16 cold, where a named caller asked none before; a line of the system and a root with no grants ask none |
| per write | the mark | one column with a default; no statement |
| per index visit and per rebuild | the manuals as files | 112 entries and the host's and servers' tools beside 10,000,000 files, about one in 90,000 |
| per lock | the write of manuals | held for its commit alone, on the rows at the paths written, once per process; on an in-memory SQLite root every call queues behind it once, as behind the schema |
| per connected server | its tools as rows | at 1,000 callers of 5 servers of 30 tools, 150 rows; a caller's connection that opens asks one statement and writes only what no earlier list held |

## Rulings that could not be built as worded, or that meet another

- **`.` cannot be an entry of `/bin`.** Decision 6 lists every builtin of bash. The path gate rewrites `/bin/.` to `/bin` with no error ([the start probe's output](probes/what_a_start_would_cost_by_writing_every_shipped_manual_output.md)), so no row can stand at that name on either engine. Part 2 takes a side, judging `.` at `/bin/source`, which bash runs as the same builtin; it is choice 1 of part 2 and is reported rather than settled.
- **Decision 8 keeps every rights verb at `/bin` from every caller but the system.** `grant`, `revoke` and `set_posture` ask `read_write` at the path (`VERB_RUNGS`, `src/vfs/ops.py:380-382`), and the cap of decision 8 leaves every caller but the system at most `read` there. A host that closes a tool by a posture or a grant (decisions 3 and 5) therefore does so as the system, and a named administrator who holds `read_write` at `/` cannot. The rulings do not say who sets a right at `/bin`; part 3 takes the side that follows from the cap and puts the other as its choice 2. It is not a contradiction, and is reported because it is a consequence the rulings did not name.
- **Decision 2 against choice 5 of the spec.** A manual is to have "no treatment an ordinary file lacks", and choice 5 records a kind on the entry that `exec` reads. The mark is the one treatment, and part 3 keeps it out of every answer a caller is shown. No part could build `exec` of a registered function without it, since by decision 8 the place of an entry alone would make a stored script at `/bin` a tool.
- Nothing else in the rulings contradicts another, and nothing is out of reach of either engine.

## Earlier decisions this work reverses

Each part lists its own by part and number. In the tool plan's own text: "A tool is no row of a storage" under its cost section; the row "Calls it: `contribute`" of "The one idea: a tool is a path"; the ninth ruling's side for a named caller; choice 6's "ranked by its words and its vectors" as the heads built it; and choice 12's side for a named caller.

## Not checked

- No part is reviewed. No spec review was run on this plan.
- The probes stand in for code that is not built: the start cost is that of `write` through the kernel, which the storage's own write of tool entries can only lower; the race is of plain batch writes, not of the write of tool entries.
- How many of the suite's file systems would reach the write of manuals under part 4's rule was not counted; part 4 makes counting it a step of its build.
- The race probe ran on Postgres 16 alone, and on SQLite through a file; no other Postgres version was run.
- A rollout with processes of two versions was not run.
- What a caller's line costs at the reference deployment's peak was counted for one line and not loaded.

## One line

Four parts rebuild tools as files: first the rights of every word, beside the storage that can hold a tool's entry; then `/bin` moved into the root storage; then `/mcp`, with the second ranker, the anchors and the seam addresses removed; and `.`, which no path can name, is judged at `/bin/source`.
