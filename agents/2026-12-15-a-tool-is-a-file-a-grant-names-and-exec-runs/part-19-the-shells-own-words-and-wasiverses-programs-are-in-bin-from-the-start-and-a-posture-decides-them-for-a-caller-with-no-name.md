# The shell's own words and wasiverse's programs are in `/bin` from the start, each with its manual; a named caller may run them all, and a posture decides them for a caller with no name

A draft, written on 2026-12-15 against `dev` at `c279eb26`, from three rulings of that day. It has not been reviewed, and nothing is built. It is part 19 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It reverses ruling 53 of 2026-12-06, which kept every command word of the shell at no path, and ruling 54, which made `jq` a builtin of the shell. It builds the half that is the shell's own words, and it states what spec 6 must hold for the half that is wasiverse's. Every claim about the tree is read on `dev` at `c279eb26` or run by [the probe](probes/part_19_what_the_shell_answers_today_for_its_own_words_and_for_wasiverses.py), whose output is [beside it](probes/part_19_output.md). `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 14 now says what `exec` of a shipped word does through a session. The probe was run again on the merged tree and printed what it printed before, every count included: the merge added no word of the shell and no host program. The restated decision has not been reviewed. A ruling of 2026-12-17 changed who holds a shipped entry: a caller with no name holds one by the posture, and holds every one only where no posture was set. Decisions 8 to 11, 13, 15 and 22, the cost table, the tests and choice 1 were restated for it that day, on the work branch at `1cee0b48`, with [a second probe](probes/part_19_what_a_caller_with_no_name_runs_under_each_posture.py) whose output is [beside it](probes/part_19_posture_output.md); the file was renamed for it, and none of the restated text has been reviewed. Every claim about wasiverse is read on the branch `wasiverse-build` of the wasi-python repository at `923fbb2a`, in its documents and its manifest; none of its code was read and none was run.

## The outcome wanted

A caller that runs `ls /bin` on a file system no host has added a tool to sees every word it can type:

```
$ ls /bin
basename  cat  chmod  cp  cut  date  ...  grep  ...  search  sort  ...  xargs
$ cat /bin/grep
Usage: grep [OPTION]... PATTERNS [FILE]...
...
$ which grep
/bin/grep
$ type grep
grep is a shell builtin
```

`cat /bin/grep` prints what `grep --help` prints and runs nothing. `search "count the lines of a file"` ranks `/bin/wc` beside a stored file. `exec` of `/bin/grep` with words runs `grep` with those words, as the caller. A tool a host adds with `add_tool` is listed in the same directory, and to a caller the two kinds differ in one thing: a word vfs ships is shown to every named caller and run by every named caller, and a host's tool is shown and run by the rung the caller holds at its path. A caller with no name holds a word vfs ships as it holds a host's tool, by the rung the posture gives it there: every word on a file system whose posture nobody set, and what the host's posture says once one is set. Once spec 6 runs wasiverse's programs, `awk`, `jq`, `python3` and the rest of its catalogue are listed the same way, each with a manual wasiverse ships.

## Builds on

- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the catalogue the router answers `/bin` from (its decision 9), the shape of a row and of a manual's row (its decisions 10 and 12), the name check that reads the shell's tables (its decision 5), and `add_tool` (its decision 6).
- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: `/bin` is a view of the root that no storage stores and no write is taken at (its decisions 3 and 8), and an unscoped `glob` or `grep` matches nothing in it (its decision 11).
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: the selection `exec` makes by path (its decision 1), the count of the depth of `exec`, and a machine started for one text under the file system's budgets with a name and words.
- **[Part 9](part-9-a-line-finds-a-command-word-on-path-and-starts-it-by-one-call-of-exec.md)**, drafted and not built: the lookup of a word on `PATH` by one `stat` of its candidates, and what `type`, `command -v`, `which` and `hash` report (its decision 23).
- **[Part 15](part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md)**, drafted and not built: `search` ranks each manual of the catalogue. It is not waited on: whichever lands second ranks what the catalogue then holds.
- **The shell's manuals, built on `dev`**: `NAME --help`, `help NAME` and `man NAME` print one text for a word (`src/vfs/shell/manuals.py:1-10`).
- **wasiverse, built on a branch of another repository and not released.** Its catalogue names nine programs and their aliases, with a one-line `description` each (`crates/wasiverse-manifest/artifacts.toml`). No tag `wasiverse-v0.1.0` exists, and its last independent review reads "Does not land yet, but it is close" (`context/reviews/wasiverse-build-independent-re-review-2026-12-14.md`); five commits follow that review and were not checked against it.
- **Spec 6**, not written: it runs a wasiverse program. Decisions 18 to 21 are what this part asks of it.

## Terms

- **A shell word**: a command word the vfs shell runs itself and that is no builtin of bash: a program of the shell's library or a program the host resolves. `grep`, `cat`, `sort` and `search` are shell words; `cd` and `export` are not.
- **A wasiverse word**: the name or an alias of a program in wasiverse's catalogue: `awk`, `jq`, `python3`, `node`.
- **A shipped entry**: an entry of `/bin` that no call of a host made: a shell word or a wasiverse word.
- **A host's tool**: an entry of `/bin` made by `add_tool`.

## What the code does today

Run on 2026-12-15 by the probe, as a named caller on an open file system in memory.

- **The shell runs 48 words of its own, and none is at a path.** The library's programs the machine runs itself are 36 (`library_programs`, `src/vfs/shell/host.py:204-206`), from `basename` to `xargs`, and the host's programs are 12 (`PROGRAMS`, `src/vfs/shell/programs.py:313-326`), from `edit` to `versions`. `trav` is a short spelling of `traverse` (`src/vfs/shell/manuals.py:22`). `ls /bin` answered status 2, "No such file or directory"; `stat`, `read` and `ls` of `/bin/grep` answered `vfs.not_found`; `exec` of it answered `vfs.unsupported`, 126; and the line `/bin/grep x /dev/null` answered 127.
- **A manual for every one of the 48 is reachable from Python.** `shell_manual(name)` of the extension (`src/vfs/_native.pyi:30`) answers a text for 38 of them, and `HOST_MANUALS` (`src/vfs/shell/manuals.py:247`) holds the other ten and its own `grep`, eleven texts. None of the 48 is held by neither. The 48 texts are 42,078 bytes in all.
- **`NAME --help` prints the text held, byte for byte.** For `grep`, `sort` and `search` the standard output of `NAME --help` equalled the text held, 2,569, 1,859 and 593 characters.
- **Every word is named a builtin, and `which` finds none.** `type grep sort cd` printed "is a shell builtin" for each; `type -a grep` printed that one line; `command -v grep` printed `grep`; `which grep sort` printed nothing, status 1. The default `PATH` is `/usr/bin:/bin` (`src/vfs/shell/host.py:153`).
- **Of the thirty words wasiverse ships, the shell answers one.** `type -t` answered `builtin` for `sed` and nothing for the other 29: `python`, `python3`, `js`, `node`, `bun`, `qjs`, `perl`, `jq`, `jaq`, `awk`, `sqlite3`, `rg`, `ripgrep`, and the sixteen names of its `utils` program.
- **wasiverse's catalogue holds no manual.** Each program of `artifacts.toml` carries `name`, `aliases`, `version`, `licence`, `exec_model`, `has_host_door` and a `description` of one sentence, and its files with a SHA-256 each. The specification of the guest catalogue (`context/specifications/221-wasiverse-guest-catalog.md`) names neither `--help` nor a manual.
- **A caller with no name runs every word under every posture.** Run on 2026-12-17 by the second probe, on the work branch at `1cee0b48`, in memory, with one file and one tool of a host. With no posture set, and under a posture of `none` at `/bin`, of `read` at `/`, of `list` at `/` and of `none` at `/`, the lines `echo hi`, `cat /a.md` and `grep -c h /a.md` each started their word. What the word reached followed the posture: under `list` and under `none` at `/`, `cat` answered status 1, "Permission denied". The host's tool followed the posture too: typed bare it ran with no posture set, answered 127, "command not found", where the caller held nothing at `/bin`, and 126, "Permission denied", where it held `list` or `read`. So a word is held by a caller with no name whatever a host set, and a host's tool is not.

## The problem

A caller learns what it can run from `/bin`, and after part 4 that directory shows only what a host added. The 48 words every line can use are absent from it, their manuals are reached only by a caller who already knows a word's name, and `search` cannot find one from what it does. A program that comes from wasiverse has no address at all in this work, and the layout of part 2 leaves it one way to have one: `/bin` takes no write, and the default `PATH` is `/bin` alone, so a compiled program is in the catalogue or it is not found. A caller should not need to know whether a name was written in Python by its host, compiled to WebAssembly, or built into the shell. Three things decide whether listing them holds. The first is that a listing never names what cannot be run. The second is that a closed file system keeps its base for the callers it can name: a host that sets a posture of `none` at the root must not take `grep` from a named caller, and must not have to open its own tools to give it back. The third is that a host's posture is the host's word on a caller it cannot name: such a caller holds every word where no posture was set, and where one was set the catalogue must not hand it a word the posture does not.

## Decisions

### The rulings

1. **Ruled 2026-12-15: every shell word and every wasiverse word is in `/bin` with no call of a host, and a host's tools are added beside them.** Ruling 53 of 2026-12-06 is reversed: a command word of the shell has a path. The eighth ruling stands for a host's tool, which reaches a file system by `add_tool` alone.
2. **Ruled 2026-12-15: a program of wasiverse is an entry of `/bin`, and its manual is a text wasiverse ships for each command word.** The text is pinned by hash in wasiverse's release as each of its files is, and nothing of it names vfs.
3. **Ruled 2026-12-15: `sed` and `jq` come from wasiverse.** Ruling 54 is reversed, and [the `jq` spec](../2026-12-06-jq-is-built-into-the-shell-as-a-filter-every-line-can-use/spec.md), held since ruling 73, is not built. Every compiled word then has one home.

### What is listed, and what it reads as

4. **The shell words listed are the names of the two tables, and each short spelling.** They are every name `library_programs()` returns and every key of `PROGRAMS`, 48 today, and each key of `SPELLINGS`, `trav` today, 49 entries. The catalogue reads the tables when a file system is made and copies none of them, so a word the shell gains is listed with no change here. Reason: part 4's decision 5 already reads these tables to refuse a name, and one list cannot then disagree with the other.
5. **A builtin of bash is not listed.** `cd`, `export`, `set` and the other names of the machine's own table act on the shell that runs them, and `exec` of one would act on a shell that ends with the call. `help NAME` prints each. Reason: a listing must not name what cannot usefully be run; choice 2 gives the other side for `echo`, `printf` and `test`.
6. **A shipped entry's row is a tool's row.** `stat`, `ls`, `tree`, and a `glob` or `grep` scoped to `/bin` answer it in the shape of part 4's decisions 10 and 12: a file with `executable`, no `version`, no `owner_id` and no time. No column tells a shipped entry from a host's tool. A listing of `/bin` is one run of names in order, shipped entries and visible tools together, and a page and its next key are made after the two are merged.
7. **`read` of a shell word's path answers the text `NAME --help` prints, and runs nothing.** The text is `HOST_MANUALS`' where it holds the name and `shell_manual(name)`'s otherwise. A short spelling reads as the word it spells. `read` with `range=` answers that slice, and with `version=` answers `vfs.not_found`, as a tool's manual does. Reason: one text for a word wherever it is asked for, which the shell already holds by construction for `--help`, `help` and `man` (`src/vfs/shell/manuals.py:1-10`).

### Who is shown a shipped entry, and who may run it

8. **Ruled 2026-12-17: a named caller holds `contribute` at a shipped entry, and a caller with no name holds what the posture gives it there.** A caller with a name, under any posture and any grant, is shown the name, reads the manual and may run it. No row of any storage says so and no rights question is asked for it: the catalogue answers. A caller with no name is judged at a shipped entry's path as it is at a host's tool's, by the rung the storage answers for that path: it is shown the name at `list`, reads the manual at `read`, and runs the entry at part 5's `TOOL_CALL_RUNG`, `contribute`. On a file system whose posture nobody set, a caller with no name holds every rung at every path, so it holds every shipped entry. Where a host set a posture at `/`, at `/bin` or at the entry's own path, the nearest of them decides, as it does for a host's tool. A root storage that keeps no grants answers every rung for every caller, and a caller with no name holds every shipped entry there. Reason for the named half: a shipped entry lends its caller nothing. A shell word calls the verbs under the caller's authority, and a wasiverse program reaches a file only through vfs, as the caller. A host's tool is the other case: it runs in the host's process with what the host can do, so who may run it is a grant's to say. This is Unix's rule, where `/bin` is listed and run by everyone and a program that lends its owner's rights is the marked exception. And it is what lets a host close its root to the callers it names: a posture of `none` at `/` hides every tool the host added and leaves every named caller the shell it had. Reason for the half with no name: a host that set a posture has said what a caller it cannot name may do, and a word shown or run beyond that posture is the catalogue overruling the host. The cost is stated: a host that sets `read` at `/` for a public tree takes `cat` and `grep` from a caller with no name, until it sets `contribute` at `/bin` or at the words it wants run; and a posture at `/bin` opens the host's own tools with the words, unless each tool is closed by a posture of its own. The ruling names a caller with no name alone; that a named caller with no grant keeps every word is the side taken. Choice 1 gives the other sides.
9. **A grant or a revoke at a shipped entry's path is refused with `vfs.invalid`, and a posture there is taken.** The refusal's message is "a program vfs ships is held by every named caller". A posture at a shipped entry's path is stored as a posture at a host's tool's path is, and by decision 8 it decides what a caller with no name is shown and may run there; it changes nothing for a named caller. A grant or a posture at `/bin` itself is taken: for a named caller it decides a host's tools alone, and for a caller with no name it decides the host's tools and the shipped entries together. Reason: a row that changes nothing reads as a restriction to whoever wrote it, which a grant to a named caller would be; a posture now changes what a caller with no name holds, so refusing it would leave a host no way to open one word. Choice 6 gives the other side.
10. **A named caller is kept from a shipped entry by a policy and by no grant, and a caller with no name by a posture or a policy.** A policy is shown the `exec` step at `/bin/<word>` as it is shown any step, and denies it for the callers it names. A word typed bare in a line is no `exec` step; it is the steps of the verbs it calls, as today, and for a caller with no name it is first held to decision 15's rung. Reason: the policy is the tool a host already has for a rule about a caller and a call, and the posture is the tool it already has for a caller with no name.
11. **A host's tool is hidden exactly as before, and a shipped entry is hidden from a caller with no name by the same rule.** Part 4's decision 11 holds with shipped entries in the listing: the rows, the errors and the next key of a file system that holds a tool the caller cannot list are those of one that does not hold it. For a named caller, rungs are asked for the names of a host's tools alone, so a listing of `/bin` on a file system with no tool of a host asks no rights question. For a caller with no name, the shipped names of a page are put in the one rights question part 4 asks for that page, beside the host's tools, and a shipped entry it holds below `list` is answered as a hidden tool is. A shipped name is the same on every file system, so its absence from one caller's listing tells that caller nothing about what the host added.
12. **`add_tool` refuses a shipped name, and `remove_tool` refuses one.** The first is part 4's decision 5, which already refuses a program of the library, a program of the host and a short spelling. `remove_tool` of a shipped name raises `ValueError`, "`<name>` is shipped with vfs". `tools()` returns a host's tools alone. Reason: a listing with `grep` removed would name less than a line runs. Choice 5 gives the other side.
13. **The check before `serve` starts names a host's tools alone.** Part 10's decisions 8 to 13 ask which tools a caller with no name could call. A shipped entry is not asked about and not named, by the reason of its decision 15 for a stored script: it runs as its caller with the rights that caller holds. The ruling of 2026-12-17 changes who holds a shipped entry and leaves this standing: a word a caller with no name runs reaches only what the posture already gives that caller, and a mount anyone may write to is named by the check as a mount.

### Running one

14. **`exec` of a shell word's path runs that word with the words given.** The selection of part 8's decision 1 finds the catalogue's entry, and the kernel starts one machine for one command: the word, then each word of `args` as one word. No word is parsed, expanded or split, so `;`, `$HOME` and `*` arrive as the characters given. `stdin` is the command's standard input. The answer is a `Run` with the word's status. The call is one `exec` step and one row of the call log, it counts one in the depth of `exec`, and it runs under the budgets of a line. `arguments=` answers `vfs.invalid`, status 2, "a shell word takes words": no schema is held for one. Through a session, four things hold. The reply is cut and saved as any `exec`'s is: at `29591618` an `exec` through a session returns at most 32,768 characters of its two streams and saves a cut stream whole in the session's folder (`src/vfs/base.py:3176-3179`, `:3194-3197`). The one machine is given `TMPDIR`, the session's folder, as a line of that session is (`src/vfs/shell/host.py:586` at `29591618`). It starts at the call's `cwd` with the call's `env`, and it reads and stores nothing of the session's shell, the directory and variables a session's line keeps. Its verbs pass the session's guard, as a stored script's do by part 8's decision 27, `session.exec` handing the kernel its guard as `session.cli` does; so `exec /bin/sed -i` through a session is held to what the session was shown, as `sed -i` in a line of that session is. This last follows part 8's rule and stands or falls with part 8's choice on it. Reason: a path that is listed with the executable bit and cannot be run is a listing that lies; and one machine for one command is what part 8 already starts for a script.
15. **A word typed bare is the shell's own, and no `exec` is made.** Part 9's decision 1 stands: a keyword, a function and a builtin are resolved before any lookup, and `grep` typed in a line starts nothing. A word typed with a slash, `/bin/grep x`, is run at that path by `exec` as any slash word is, in a second machine. For a named caller nothing is asked. For a caller with no name the host asks one `rungs_at` of the shipped paths before the machine's first shell word runs, and holds the answer for that machine; each machine a nested `exec` starts asks once of its own. A shell word the caller holds at `contribute` runs. One it holds at `list` or `read` answers status 126, "Permission denied", and one it holds at nothing answers 127, "command not found", which is what a host's tool typed bare answers at those rungs today (the second probe). `NAME --help`, `help NAME` and `man NAME` print the manual at `read`. A builtin of bash, which decision 5 leaves out of `/bin`, runs in every line of every caller: it has no path a posture could name, and it acts on the shell alone; `echo x > /b.md` is still held by the rung at `/b.md`. A posture changed while a machine runs is seen by the next machine. Reason: the order of resolution is bash's, where `echo` is run by the shell though `/bin/echo` is a file; and a word a caller with no name is refused by `exec` of its path must not be handed to it for leaving the slash out. Choice 7 gives the other side for the slash word, and choices 8 and 9 for the builtins of bash and for the one question.
16. **`which` prints the path of a shell word, and `type` still names it a builtin.** This amends the first column of the table in part 9's decision 23, for a shell word alone.

    | The command | For a shell word | Before this part |
    |---|---|---|
    | `type grep` | "grep is a shell builtin" | the same |
    | `type -t grep` | `builtin` | the same |
    | `type -a grep` | "grep is a shell builtin", then "grep is /bin/grep" | the first line alone |
    | `type -P grep` | `/bin/grep` | nothing |
    | `command -v grep` | `grep` | the same |
    | `which grep` | `/bin/grep`, status 0 | nothing, status 1 |

    A builtin of bash keeps its row: `which cd` prints nothing, status 1. The path is found by part 9's lookup, one `stat` of the candidates on `PATH`, which the catalogue answers with no statement. Where a caller's `PATH` leaves `/bin` out, `which grep` prints nothing. Reason: on a Unix machine `type echo` names a builtin and `which echo` prints `/bin/echo`; and the spec of 2026-12-06 held that "no answer of the shell names a path that does not exist", which the path now meets.
17. **`capabilities()` holds `exec` on every file system whose root does not mask it.** Parts 5 and 8 hold it while something can be run, and 49 entries always can. So the verbs endpoint of part 10's decision 1 lists `exec` on every served file system that does not leave it out by the allowlist or a mask.

### wasiverse's words, which spec 6 builds

18. **A wasiverse word is listed by the part of spec 6 that runs it, and not before.** That part publishes one shipped entry for the name and for each alias of each program of wasiverse's catalogue, and adds each to a table the name check of part 4's decision 5 reads. Decisions 6, 8 to 13 and 15 hold for it as for a shell word. Reason: until a module can be run, part 8 answers 126 for one, and an entry would name what cannot be run.
19. **A wasiverse word is listed where its program's files are in the store the file system reads.** No verb call fetches a file over a network. A word whose files are absent is not listed and is not found, and the name stays refused to `add_tool`. Reason: the largest module is over 100 MB (`artifacts.toml`, `python-snapshot.wasm`, 118,592,564 bytes), and a fetch of that size inside a caller's `exec` is a wait no budget of a verb call holds. Choice 4 gives the other sides.
20. **What vfs needs of wasiverse is one manual for each command word, pinned in its release.** `read` of a wasiverse word's path answers that text, and part 15 ranks it. The one-sentence `description` of the catalogue is not a manual. Whether the text equals what the program prints for `--help` is wasiverse's to say. This is work in another repository and is specified there; until it ships, spec 6 has nothing to serve at the path and decision 18 lists no wasiverse word.
21. **`sed` is the shell's until wasiverse's is run, and is removed from the library by the part that lists wasiverse's.** No commit leaves a line without `sed`. `jq` is no builtin at any point. The differences between the library's `sed` and wasiverse's, which is FreeBSD's with in-place editing (`docs/wasiverse/guests.md`), are that part's to list.

### Search, edges and landing

22. **`search` ranks a shipped entry's manual, for every caller who may read it.** Part 15 ranks each manual of the catalogue and filters by what the caller may read, which decision 8 answers: every named caller, and a caller with no name who holds `read` at the entry's path. A manual's vector is made as a tool's is. An edge may name a shipped entry by part 16, whose question of the rung decision 8 answers.
23. **The part lands as one pull request, after parts 4, 8 and 9.** The listing, the manual, the refusal of a grant, `exec` of a word and `which` land together, so that no commit lists a word `exec` cannot run. Part 15 picks the entries up whenever it lands.

## Cost

| What | Rides on | Count |
|---|---|---|
| `ls /bin` with no tool of a host | a verb call | for a named caller, no statement beyond admission; 49 rows held in the process are sorted once when the file system is made. For a caller with no name, one rights question a page, for the page's names |
| `ls /bin` with tools of a host | a verb call | part 4's one rights question a page: for a named caller the host's names alone, for a caller with no name every name of the page |
| `stat` or `read` of a shipped entry | a verb call | for a named caller, no statement beyond admission; for a caller with no name, one rights question |
| `which NAME`, `type -a NAME`, `type -P NAME` | a line | one `stat` step, answered by the catalogue with no statement |
| a word typed bare | a line | for a named caller, nothing added: no lookup and no `exec`. For a caller with no name, one `rungs_at` a machine, of the shipped paths, 49 today, asked before its first shell word, whatever the number of words the line runs |
| `exec` of a shell word's path | a verb call | one machine and the statements of the verbs the word calls; through a session, one `write` more where the reply is cut, which saves the cut streams in the session's folder |
| the manuals | a process | 42,078 bytes, already held by the extension and `manuals.py` |

Nothing is added to a write, an index pass, a rebuild or a lock. The one question a machine rides on the lines callers with no name run, a share of the verb calls; its size is the count of shipped entries, which the shell's tables and wasiverse's catalogue bound, and never the corpus. No storage holds a row for a shipped entry, except the one empty anchor part 16 stores for an entry an edge names.

## Left as it is

- **How a bare word is resolved**, and every builtin: part 9's decision 1. The order is unchanged; decision 15 adds the rung a caller with no name must hold before a shell word resolved there runs.
- **`NAME --help`, `help NAME` and `man NAME`**, which print what they print today.
- **What governs a shell word's work**: the verbs it calls, under the caller's authority, with every mask, posture, grant and policy that binds them.
- **A host's tool**: its rungs, its manual and its call are parts 4 to 7's, unchanged.
- **`/mcp`**: a connected server's tools are listed there by part 11 and are no shipped entries.

## Tests

In `tests/test_bin_words.py` unless another file is named. Each is written and seen failing before the code.

- `test_every_shell_word_is_listed_where_no_tool_was_added`: on a new file system `ls /bin` answers the names of `library_programs()`, `PROGRAMS` and `SPELLINGS`, read from the tables, in order; a builtin of bash is absent; both file system classes agree.
- `test_a_words_manual_is_what_help_prints`: for every listed word, `read` of its path equals the standard output of `NAME --help`; `trav` reads as `traverse`; a spy on every verb counts no call but the `read`.
- `test_a_shipped_row_has_a_tools_shape`: `stat` of `/bin/grep` and of a host's tool differ in `path` alone under the default projection.
- `test_a_named_caller_is_shown_and_may_run_every_word`: under a posture of `none` at `/`, a named caller with no grant lists every word and no tool of the host, reads a manual, runs `exec` of `/bin/wc` and runs `wc` in a line; the listing issues no rights statement, counted.
- `test_a_caller_with_no_name_holds_a_word_by_the_posture`: with no posture set, a caller with no name lists every word, reads a manual, runs `exec` of `/bin/wc` and runs `wc` in a line. Under `none` at `/` it is shown no word, `stat`, `read` and `exec` of `/bin/wc` answer what a hidden tool's path answers it, and `wc` in a line answers 127. Under `read` at `/` it lists every word and reads a manual, `exec` of `/bin/wc` is refused for the rung, and `wc` in a line answers 126. Under `none` at `/` with `contribute` at `/bin/wc`, it runs `wc` by `exec` and in a line, `grep` answers 127, and the host's tool beside them stays hidden. In each, `echo` runs. A line of twenty shell words asks one `rungs_at`, counted, and a named caller's line asks none.
- `test_a_hidden_tool_leaves_no_trace_among_the_words`, the leak test: a file system with a hidden tool whose name sorts between two words answers `ls`, `tree`, a scoped `glob`, a scoped `grep` and each page's next key as one without it, at a page size that cuts on either side of the name.
- `test_a_grant_at_a_words_path_is_refused_and_a_posture_is_taken`: `grant` and `revoke` at `/bin/grep` answer `vfs.invalid` and store no row; `set_posture` at `/bin/grep` is taken, changes what a caller with no name is shown and may run there, and changes nothing a named caller is shown; each of the three at `/bin` is taken, changes what is shown of a host's tool, and changes a word for a caller with no name alone.
- `test_a_shipped_name_is_neither_added_nor_removed`: `add_tool` of a tool named `grep` and `remove_tool("grep")` raise `ValueError`; `tools()` holds no word.
- `test_exec_of_a_word_runs_it_as_the_caller`: `exec` of `/bin/grep` with a pattern and a path answers the `stdout` and status of the same line; the words `;`, `$HOME` and `*` arrive unchanged; `stdin` reaches `wc`; `arguments=` answers `vfs.invalid`, status 2; a file the caller may not read is not found; a root that masks `exec` answers `vfs.unsupported`, 126.
- `test_exec_of_a_word_through_a_session`: through a session's handle, `exec` of `/bin/wc` over a file whose output passes 32,768 characters answers a cut reply and a `saved` entry in the session's folder; `exec` of `/bin/env` prints `TMPDIR` as the session's folder; after a line of the session ran `cd /docs` and exported a variable, `exec` of `/bin/env` with `cwd="/"` prints `PWD=/` and no such variable, and the session's stored shell is unchanged; and `exec /bin/sed -i` of a file another caller changed after the session read it answers `vfs.conflict.changed` and changes nothing, as the same `sed -i` in a line of the session does.
- `test_a_policy_denies_exec_of_a_word_and_not_the_word_typed`: a policy that denies the `exec` step at `/bin/grep` for one caller denies that call, leaves another caller's, and leaves `grep` typed in a line by the first.
- `test_capabilities_hold_exec_with_no_tool_added`.
- `tests/mcp/test_serve.py::test_the_check_names_no_shipped_word`: an open mount and no tool of a host starts `serve` and logs nothing.
- `crates/vfs-shell/tests/laws.rs::which_finds_a_shell_word_and_type_names_it_a_builtin`: each row of decision 16's table; `which cd`; a `PATH` without `/bin`; a bare `grep` sends no `Lookup` and no `Execute`, counted, and `/bin/grep` sends one `Execute`.
- `tests/shell/cases/`: the cases whose bash record prints a path under `/usr/bin` for `which` keep that record and gain `<name>.shell.json` and a line of `tests/shell/deltas.txt`, since the path here is `/bin/<name>`.
- Part 15's file gains one case: with no tool added, a named caller under a posture of `none` is answered `/bin/wc` for a query in the words of its manual, and a caller with no name under that posture is answered no shipped manual.

## Scope

In: `src/vfs/catalogue.py` of part 4 (the shipped kind, read from the tables, and the merge of a listing); `src/vfs/base.py` (the selection of `exec` for a shell word, and the refusal of a grant and a revoke at a shipped path); `src/vfs/shell/host.py` (one machine for one command with its words given as words, the one rights question a machine of a caller with no name asks, and the module docstring); `crates/vfs-shell/src/programs/pure.rs` (`which`) and `crates/vfs-shell/src/machine/builtins/control.rs` (`type -a`, `type -P`); `tests/shell/deltas.txt` and the cases named; and the test files named.

Out:

- Every wasiverse word, its listing, its run, its budgets and the store its files are in: spec 6, bound by decisions 18 to 21.
- A manual for each command word in wasiverse's release: a spec of the wasi-python repository.
- The removal of the library's `sed`: the part of spec 6 that lists wasiverse's.
- A builtin of bash at a path: not built; choice 2.
- A row that tells a caller which kind an entry is: not built; `type` says it in a line.

## What the docs must say

- `documentation/reference/shell.md`: that every command word of the shell is listed in `/bin` with its manual; that a bare word is still the shell's own; what `which` and `type -a` print; that every named caller is shown and may run what vfs ships, that a caller with no name is shown and may run it by the posture, with every word where no posture was set, and a host's tool by its grant.
- `README.md`, the namespace block: `/bin/grep` "a word of the shell: its manual, and what `exec` runs" beside the line for a host's tool.
- The how-to "Give an agent a tool" of part 4: that a posture at `/bin` closes the host's tools to every caller and the shell's words to a caller with no name, and leaves the words to a named caller; that a posture at one word's path opens or closes that word for a caller with no name; and that a policy is how a named caller is kept from a word.
- The module docstring of `src/vfs/shell/host.py` (`:20-22`): "Every command word of the shell is a builtin, at no path" becomes "a builtin, listed in `/bin`", and "`which grep` prints nothing" becomes what decision 16 prints.
- The docstrings of `exec`, `grant` and `set_posture`: what each answers at a shipped path.

## Earlier decisions this reverses

- **Ruling 53 of 2026-12-06**, "`/.vfs/bin` holds only what `exec` runs", with the two things it declined: a manual for every command word in that directory is now served, and no second directory of manuals is.
- **Ruling 54**, `jq` built into the shell, by ruling 3 here.
- **[The spec of 2026-12-06](../2026-12-06-a-builtin-of-the-shell-prints-its-own-manual-and-is-named-a-builtin/spec.md)**, in one answer: "`which grep` prints nothing and exits 1, since no file holds `grep`". Its other answers stand.
- **Part 4's reversals**, where "the catalogue holds tools alone" and where a shipped manual readable by every caller "has no subject left". The catalogue holds shipped entries, and decision 8 is that manual's rule.
- **Part 9's decision 23**, the row for `which` and the rows for `type -a` and `type -P` of a builtin, and its line "no builtin has a path there".
- **Part 10's decision 11** in one clause: the check is still skipped where no tool of a host is registered, and `exec` is listed whether or not one is.
- **The plan's line that no part adds to a builtin's manual.** This part serves it at a path.
- **This part's decision 8 as written on 2026-12-15**, "every caller holds `contribute` at a shipped entry", for a caller with no name, and its decision 9's refusal of a posture at a shipped path, by the ruling of 2026-12-17. The first writing stands for a named caller.

## Not checked

- Nothing was built and no test was run. The probe shows what `dev` answers today.
- wasiverse was read in its documents, its plan, its manifest and its reviews at `923fbb2a`. No line of its code was read, nothing of it was run, and the five commits after its last independent review were not checked against that review's findings.
- How a machine is started for one command with words that are not parsed was not drafted; part 8's function takes a text.
- What a host that serves `exec` and leaves `cli` out now lets a caller do was not studied. `xargs`, `env` and `timeout` each start another command, so `exec` of one runs any single word; it runs no pipeline and no redirection, and each word is still bound by the verbs' own rights.
- How often a shipped manual outranks a stored file in a ranked search was not measured. A query such as "sort the report by date" names a word of `sort`'s manual.
- Whether `type -a` and `type -P` need a change in the crate, or gain the file from part 9's lookup with none, was not read.
- The library's `sed` and wasiverse's were not compared.
- The number of statements a second machine costs for `/bin/grep x` typed with a slash was not counted.
- Whether the corpus holds a case that depends on `which` printing nothing for a shell word was not searched.
- That a word's verbs pass the session's guard rests on part 8's decision 27 as restated on 2026-12-15; at `29591618` `session.exec` forwards to `fs.exec` with the session's authority and no guard (`src/vfs/session.py:733-745`), so the hold is built by part 8 and not by this part.
- The text restated on 2026-12-17 was not reviewed, and no test of it was written. How the machine's host is handed the rungs of the shipped paths was not drafted: the host resolves a library program and a host program by two different routes today. What `type`, `which` and `command -v` print for a word a caller with no name does not hold was not decided. What a caller with no name is answered below a rung, `vfs.unauthenticated` or the answer a named caller gets, is left to part 4's rule for a host's tool and was not read again for a shipped entry.

## Choices to confirm

1. **Who may run a shipped entry.** Ruled 2026-12-17 for a caller with no name: the posture decides, with the rungs of a host's tool, and it holds every word where no posture was set (decision 8). The side taken for a named caller, which the ruling does not name: every named caller, with no rights question. Three other sides were not taken. The first gives a named caller the rungs of a host's tool as well: one rule for the whole directory, and a host that closes its root must then open `/bin` to give its named callers `sed` back, which opens every tool it added there unless each is closed again by a row of its own. The second asks `read`, and not `contribute`, of a caller with no name, since a shipped entry lends nothing: a tree that is public to read keeps `cat` and `grep` with no second posture. The third is the first writing: every caller, named or not, under any posture.
2. **Whether a builtin of bash is listed.** The side taken: none is (decision 5). The other side lists those a Unix machine keeps as files, `echo`, `printf`, `test`, `true`, `false` and `pwd`, and leaves out those that only change the shell.
3. **Whether a short spelling is listed.** The side taken: it is, `trav` beside `traverse`, since a caller can type it.
4. **Where a wasiverse word is listed.** The side taken: where its files are in the store (decision 19). One other side lists every word of the catalogue and answers 126 with the command that fetches it; another fetches at the first `exec`. The first names what cannot run, and the second puts a download inside a verb call.
5. **Whether a host may take a shipped entry away.** The side taken: no, and a policy keeps a caller from one (decisions 10 and 12). The other side lets `remove_tool` take a wasiverse word, for a host that wants no `python3` on its file system, and still refuses a shell word.
6. **Whether a grant at a shipped path is refused.** The side taken: a grant and a revoke are, and a posture is taken, since it now decides a caller with no name (decision 9). The other side takes a grant's row too and gives it no effect.
7. **What `/bin/grep` typed with a slash starts.** The side taken: a second machine, by `exec`, as for any slash word (decision 15). The other side has the machine run its own word for a path that names one, which costs nothing and makes the slash word differ from `exec` of the same path in what a policy is shown.
8. **Whether a builtin of bash follows the posture for a caller with no name.** The side taken: it does not; `echo`, `cd` and `test` run in every line, since none has a path and none reaches a file but by a redirection the verbs judge (decision 15). The other side refuses the whole line of a caller with no name who holds less than `contribute` at `/bin`, which is one rule for everything a line runs and leaves such a caller no shell at all.
9. **How a line of a caller with no name learns its rungs.** The side taken: one `rungs_at` of every shipped path a machine, held for that machine (decision 15). The other side asks at each word's first use, which costs nothing for a line of builtins of bash and one question for each distinct word otherwise.

## One line

Every word the shell runs is an entry of `/bin` beside a host's tools, with the manual `--help` prints; a named caller is shown and runs every one with no rights question, a caller with no name holds each by the posture and so holds them all where no posture was set, and wasiverse's programs join it the same way when spec 6 can run them and wasiverse ships a manual for each.
