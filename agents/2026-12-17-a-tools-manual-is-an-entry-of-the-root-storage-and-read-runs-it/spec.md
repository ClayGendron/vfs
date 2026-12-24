# A tool's manual is an entry of the root storage, and read runs it

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `423ac0c5`, the commit at which the nineteen parts of [the tool plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) are built except part 19's decisions 18 to 21. It is not reviewed, and nothing is built. It records fourteen rulings made on 2026-12-17 after that tree was built, what each reverses, and the sides taken beneath them. Its tests, its scope and its costs are not drafted, so it is not yet fit to build.

## The outcome wanted

A tool is found, listed, read, linked and judged as a file is, because its manual is a file: one entry of the root storage at the tool's path. One rule decides who may use it: the posture and the grants of that path, for every caller and every tool. A search has one index to ask, so a tool stands in an answer by the same ranking as a file, on a first call and on every later one.

## Builds on

- **The catalogue**, built by part 4: a tool's name and manual are held by the process that registered it, and `/bin` is a name the router answers and no storage stores (`src/vfs/catalogue.py`).
- **A connected server's directory**, built by parts 11 to 13: `/mcp/<server>` is answered from a snapshot the process holds, one for each caller where the server is called with the caller's own credential (`src/vfs/mcp_servers/`).
- **Ranked search over manuals**, built by part 15: the heads `/bin` and `/mcp` rank manuals in the process and the kernel merges their answer with the mounts' (`src/vfs/manual_search.py`).
- **An edge at a tool**, built by part 16: an empty anchor row beneath `/.vfs` stands for the tool's path (`src/vfs/tool_edges.py`).
- **The shipped words**, built by part 19: a word of the shell is an entry of `/bin`; a caller with no name holds it by the posture at `contribute`, a named caller holds every word with no rights question, a grant at a shipped path is refused, and no builtin of bash is listed.
- **A stored script**, built by part 8: `exec` of a file with the executable bit asks `read` of its caller.

## What the code does today

- **A tool is no row.** The plan's cost section states it: "A tool is no row of a storage: its name and its manual are in the process that registered it." The rights of a tool's path are rows of the root storage's grants table, kept at a seam address beneath `/.vfs`.
- **A search with no path is a merge of two rankers.** The storage ranks its files by its index and the heads rank the manuals in memory. That merge costs an answer filled with manuals that share no word with the query, and an answer that differs between a first and a later call. Built, and changed on 2026-12-21: part 4 removed the ranker of `/bin`, so this holds at `/mcp` alone, where it is still open ([part 5](part-5-a-connected-servers-tools-are-entries-beneath-mcp-one-set-for-every-caller-and-no-tool-is-ranked-or-anchored-apart.md) records it).
- **A manual's vector is made by each process.** No vector of a manual is stored, so every process embeds every manual it ranks.
- **A new storage gives every caller `read_write`.** `documentation/reference/access-levels.md` states it. A root storage that held `/bin` as rows under the root's posture would, with no further rule, let every caller overwrite or delete an entry of `/bin` and write a new one.

## The problem

The plan kept tools out of the database on one ground: a registered function exists only in the process that registered it, so a row in a shared database could name a tool another process cannot run. That ground assumes two different applications on one database. The ruling below refuses that deployment, and with it the ground. What is left of keeping tools apart is its cost: a second ranker and a merge, vectors remade by every process, an anchor row for each linked tool, and a set of rules for shipped words that no other entry has.

## Decisions

Each was ruled on 2026-12-17.

1. **One application owns a database.** Many processes of one application read and write one database, and that is the deployment designed for. Two different applications that each embed vfs do not share its tables; the second calls the first. Reason: horizontal scaling needs many identical processes, and nothing needs two unlike ones.
2. **A tool's manual is an entry of the root storage, with no treatment an ordinary file lacks.** It reverses the plan's "a tool is no row", part 2's rule that no storage stores `/bin` and `/mcp`, part 15's heads and part 16's anchor rows. Reason: by decision 1 every process on the database registered the same tools, so a row names nothing its reader lacks.
3. **The posture and the grants of its path decide every tool, for every caller.** A named caller and a caller with no name are judged alike, and a shipped word is judged as a host's tool is. It reverses part 19's rule that a named caller holds every shipped word, its refusal of a grant at a shipped path, and its separate rule for a caller with no name. Reason: a host may wish to keep any tool from a caller, a shipped one among them, and a rule that holds for some entries of a directory and not for others is what confuses its reader.
4. **`/bin` takes the root's posture.** No row is written for it. It is open on a new tree because a new tree is open, and a host that closes its root gives `/bin` back by a posture or a grant.
5. **`read` runs a tool.** `exec` asks `read` of the thing at the path, a tool as a stored script. It reverses the `contribute` rule of parts 5, 12 and 19. Reason: no tool is ranked above another by the power it lends, since a host grants whatever a tool can do when it registers it; and on Linux a program its reader may read is one its reader may run, by a copy or an interpreter. The cost is stated: a tree published at `read` lets its readers run every tool they can read, and a host closes a tool by a posture or a grant at its path.
6. **Every builtin of bash is an entry of `/bin`.** It reverses part 19's decision 5. Reason: decision 3 leaves no word outside the rule.
7. **A manual is ranked as a file is.** A search asks the storage's one index. This answers the earlier unscoped-search draft's four choices once both heads they were about are removed: `/bin`'s went with part 4, and `/mcp`'s stands until part 5 is built. And the ruling made earlier the same day that a shipped word is ranked as every tool is holds by construction.
8. **Only the system writes an entry of `/bin`.** A caller holds at most `read` at or beneath `/bin`, whatever the root's posture gives; a posture or a grant there closes the directory or one tool to a caller and raises no caller above `read`. The side not taken left `/bin` as writable as the root says. Reason: a line finds its command words in `/bin` and a stored script runs as whoever runs it, so a caller who could write a script at a word's path would have it run by every caller who types the word, with that caller's rights; on Unix `/bin` is written by root alone. The rule is one for the whole directory and holds for every entry alike, and since `read` runs a tool (decision 5) it takes nothing from a caller who uses one.
9. **A process that starts writes only the manuals whose stored text differs from its own.** It reads the stored manuals of the tools it registers in one statement for each budget slice and writes the ones that differ. The side not taken writes every manual at every start. Reason: every process of an application registers the same tools, so fifty processes that start would write a few hundred rows fifty times to change nothing.
10. **An entry is removed by `remove_tool` alone.** No process removes at its start an entry it does not register. Reason: while a new version is rolled out, processes of two versions run on one database, and an old process that removed what it does not register would remove the new version's tools until a new process started again; a migration of a database adds first and drops by a later step of its own for the same reason. The cost is stated: a tool taken out of the code with no call of `remove_tool` leaves an entry that is listed and found.
11. **`exec` at an entry whose function its process does not hold refuses, exit status 126, with words that say the tool is not available in this process.** It never reads the manual as a script. It is what an old process answers for a new version's tool and what any process answers at an entry decision 10 left behind.
12. **A manual's vector is made by the index pass, as a file's is.** A manual is found by its words from the moment it is written and by its vector after the next pass. It replaces the ruling made earlier on 2026-12-17, before decision 2, that manuals are embedded when the file system starts: with a manual stored as an entry its vector is stored once, no process makes it again, and no answer changes with the moment a search is asked. The side not taken embeds a manual when it is written, which is a rule a file lacks and puts a request to the embedding provider inside an application's start. The cost is stated: until the next pass a new or changed manual is found by its words alone, and on a tree whose host runs no pass a tool is found by its words alone, as its files are.
13. **A connected server has one set of entries, whichever credential it is called with.** The manual of each of its tools is one entry beneath `/mcp/<server>/tools`, written by the system and shared, and who is shown it is decided by the posture and the grants of its path. A server called with one credential has its entries written when the application connects. A server called with each caller's own credential has no connection of the application's, so its entries are first written when the first caller's connection opens, and they hold every tool any caller's list has held. A listing, a read and a search of these entries read the database and open no connection; a caller's connection is opened by `exec`, and the call is sent with that caller's credential, so the server decides what each caller may do. It reverses part 13's snapshot for each caller as what a caller is shown. Two sides were not taken: entries of each caller's own, which at 1,000 callers of 5 servers of 30 tools is about 150,000 rows that differ in nothing and makes a caller's first read write them; and a list held in memory, as built, which is a treatment a file lacks and keeps these tools out of the index. The cost is stated: a caller may be shown the name and the manual of a tool its server offers only to other callers, cannot run it, since the server refuses its credential, and a host hides such a tool by a posture or a grant at its path.
14. **A refused builtin that steers the shell stops the line; any other refused word fails and the line goes on.** A word its caller may not run answers as any command the caller may not run answers, and the line continues as bash continues after a command that failed. Where the word is one POSIX names a special built-in utility, `break`, `:`, `continue`, `.`, `eval`, `exec`, `exit`, `export`, `readonly`, `return`, `set`, `shift`, `times`, `trap` and `unset` among them, the shell stops at that word with the refusal's words and exit status 126. The side not taken lets every refused word fail and the line go on. Reason: a script that reads `test -f /data/input.csv || exit 1` and then removes a directory would, with `exit` refused and the line going on, remove it though the check failed; and POSIX draws the same line, since a shell that runs a script exits when a special built-in meets an error and does not when another builtin does. The posture and the grants still decide every builtin (decision 3); this decides only what follows a refusal.

## Choices to confirm

Each is put with the facts that bear on it, and is not ruled unless it says so.

1. **Ruled on 2026-12-17: who may write, overwrite, move or delete an entry of `/bin`.** The system alone (decision 8). Still open beneath the ruling: whether the same holds beneath `/mcp`, where no line looks a word up and an overwritten manual would still mislead its reader; the side taken is that it does.
2. **Ruled on 2026-12-17: what a process does with its tools when it starts.** It writes the manuals that differ (decision 9). Still open beneath the ruling: an old process that starts after the new ones writes the old manual back, and it stays until a new process starts; the cure is a version the application names, which is not taken.
3. **Ruled on 2026-12-17: what removes an entry whose tool is no longer registered.** `remove_tool` alone (decision 10).
4. **Ruled on 2026-12-17: what `exec` answers at an entry whose function its process does not hold.** A refusal, 126 (decision 11).
5. **What marks an entry as a tool.** The side taken, put to the ruling of 2026-12-17 and not objected to: a kind recorded on the entry, which the system alone can set since the system alone writes the directory (decision 8), so `exec` starts the registered function and never reads a manual as a script. The other side reads the kind from where the entry stands, any file beneath `/bin`, which holds only while no caller can write there.
6. **Ruled on 2026-12-17: where the tools of a server called with the caller's own credential are kept.** In one shared set of entries (decision 13). Still open beneath the ruling: what removes the entry of a tool a server no longer lists. The side taken: for a server called with one credential, the process whose refreshed list lacks the tool removes it, since the server's list is the whole truth; for a server called with each caller's own, nothing short of `remove_mcp` does, since one caller's list cannot show that a tool is gone for all. Part 13's choices 9, 12, 13, 16, 18 and 21, which are about what a read shows before or without a caller's connection, are answered by the decision: a read opens none.
7. **Ruled on 2026-12-17: when a manual's vector is made.** By the index pass (decision 12).
8. **Ruled on 2026-12-17: what a line does where its caller lacks a builtin of bash.** A steering builtin stops the line and any other word fails (decision 14).
9. **Whether a deleted manual goes to the trash and an overwritten one keeps its versions.** The side taken, put to the ruling of 2026-12-17 and not objected to: both, as a file's do, by decision 2.

## Tests

Not drafted. The tests of parts 4, 5, 11 to 16 and 19 pin the behaviour this reverses and are restated with the decisions.

## Scope

Not drafted. The rulings reach `src/vfs/catalogue.py`, `src/vfs/manual_search.py`, `src/vfs/tool_edges.py`, `src/vfs/mcp_servers/`, the shell's lookup, `VERB_RUNGS`, and the pages that describe tools, access levels and search.

## Not checked

- No probe was run for this draft. Every fact above is read from the built tree and from the specs named.
- The cost of the entries at the reference deployment: a few hundred rows beside ten million, written at a start and visited by each rebuild.
- What a storage that already holds rows at `/bin` or `/mcp` is told. The design is not released, so no migration is owed.

## One line

Ruled on 2026-12-17: one application owns a database, so a tool's manual is an ordinary entry of the root storage, judged by the posture and grants of its path for every caller, run at `read`, with every builtin of bash listed beside it, and written by the system alone; every choice is ruled or has a side taken, and its tests, scope and costs are still to be drafted.
