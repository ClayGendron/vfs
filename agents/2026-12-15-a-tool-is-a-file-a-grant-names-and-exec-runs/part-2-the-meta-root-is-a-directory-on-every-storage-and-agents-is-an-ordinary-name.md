# The root keeps seven Unix names, a storage's `/.vfs` is shown at no face, a wasm module is sniffed as `application/wasm`, and `/.agents` is an ordinary name

A draft, written again on 2026-12-15 to the ruling of that day on the root's layout, which the section "The ruling of 2026-12-15 on the root's layout" records. The text before it made `/.vfs` a directory that every storage lists; it was reviewed that day, "Not yet" ([the review](plan-reviews/part-2-plan-review.md)), and answered. The ruling withdrew that half, so decisions 1 to 12 below are new and unreviewed, and decisions 13 to 19 are the earlier text's decisions 10 to 16, kept. Nothing is built. The file keeps its name, which other parts link to. It is part 2 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). Every claim about the tree below is read on the work branch, whose `src/` is that of `dev` at `c279eb26`, unless it names `dev` at `29591618`, where `dev` stood later that day. Every answer quoted from a run is from [the layout probe](probes/part_2_what_the_root_answers_today_at_the_names_the_layout_reserves.py), whose [output](probes/part_2_layout_output.md) is beside it, or from [the earlier probe](probes/part_2_what_dev_answers_at_the_meta_root_and_beneath_agents.py) and its [output](probes/part_2_output.md), where the text says so.

## The outcome wanted

An agent that runs `ls /` on any file system, fresh or full, sees the root of a Unix machine: `bin`, `dev`, `home`, `mcp`, `tmp` and `trash`, beside the directories and mounts a host put there. `/bin` holds the tools it may see, `/mcp` the servers a host connected, `/trash` what was deleted from every mount, `/dev` the four streams a line knows, `/tmp` its session's folder and `/home` its own files and what others shared with it. No path an agent is shown holds the name `.vfs`. A host is told seven names it cannot use at the root, and every other name there, and every name inside a mount, is its own. A `.wasm` core module written as bytes reads back `application/wasm`. `/.agents` means nothing special, and a host that writes a skill says where it goes: `Skill(...).to_entries(at="/skills")`.

## Builds on

- **The refusal of every write beneath `/.vfs`**, on `dev`: `check_reserved_path` refuses a path strictly beneath the meta root outside the trash region with "Cannot mutate beneath the reserved tree '/.vfs'" (`src/vfs/paths.py:909-935`). Run by the layout probe: a `write` at `/.vfs/x.md` and at `/data/.vfs/x.md` each answered `vfs.invalid` at the path named, and a `write` at `/docs/.vfs/x.md` succeeded, so the name is kept at a mount's root alone.
- **The trash view**, on `dev`: a deleted row stays at its own path with a tombstone, and `/.vfs/trash/<path>` in a storage's own coordinates addresses it (`src/vfs/paths.py:46-48`, `:842-844`). The router hands a trash path to the mount that holds it (`src/vfs/mounts.py:774-775`).
- **The mount path rule**, on `dev`: `normalize_mount_path` refuses the root and any path that holds the segment `.vfs` (`src/vfs/mounts.py:183-201`).
- **The bare row and the keyed page**, on `dev`: a row of `path` and `kind` and nothing else (`road_observation`, used at `src/vfs/storage/backends/database/listings.py:299` and `:747`), and `keyed`, which merges extra rows under a page's frontier (`listings.py:299-300`).
- **The grant verbs at a path beneath `/.vfs`**, on `dev`: `set_posture` and `grant` at `/.vfs/bin` store a row in the root storage's grants table, and [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md) shows three callers' rungs at `/.vfs/bin/publish` follow them.
- **`/tmp`**, on `dev` at `29591618`: `TMP_ROOT = "/tmp"` is "the one directory of a root storage that holds every session's folder; no storage is mounted at or beneath it" (`src/vfs/paths.py:62-63` there), and a session's folder is `/tmp/<owner's segment>/<id>` (`src/vfs/session_folders.py:3` there). It is the first Unix name the root keeps, and it is built.
- **The streams of a line**, on `dev`: the shell answers `/dev/null`, `/dev/stdin`, `/dev/stdout` and `/dev/stderr` itself, in a redirection and as an operand, and no face knows them. Run by the layout probe, below.

## Terms

- **Face.** Any door a caller has: the Python methods, the MCP server, a line of the shell.
- **Seam.** The methods a storage serves to the router. A caller of a face never holds it.
- **Reserved name.** One of the seven names of decision 1, as the first segment of a path from the root of the whole file system.
- **View.** A reserved name that the router answers and no storage stores: `bin`, `dev`, `mcp`, `proc` and `trash`.
- **Meta root.** The path `/.vfs` in a storage's own coordinates. After this part it is an address of the seam and of nothing else.
- **Face address, seam address.** The path a caller names for a thing a view shows, and the path beneath a storage's meta root where the kernel stores or asks about it. `/bin/publish` is a face address, and `/.vfs/bin/publish` in the root storage is its seam address.
- **Bare row.** A row that carries `path` and `kind` and nothing else.
- **Road directory.** A directory a caller holds nothing at, shown bare because something beneath it is shown to that caller.

## What the code does today

Run on 2026-12-15 by the layout probe, on the default file system with a second storage mounted at `/data`.

- **Each of the seven names is ordinary.** `stat` of `/bin`, `/mcp`, `/trash`, `/dev`, `/tmp`, `/home` and `/proc` each answered `vfs.not_found`, and `ls /` as the system answered `/data` alone. A `write` of `/<name>/x.md` with `parents=True` succeeded at each of the seven, and `ls /` then listed all seven beside `/data`. On `dev` at `29591618` `/tmp` is no longer ordinary; the run was not repeated there.
- **The same names inside a mount are ordinary too.** A `write` of `/data/bin/x.md` and of `/data/trash/x.md` succeeded.
- **The trash is addressed inside each mount.** After a delete in each mount, `ls /.vfs/trash` answered `/.vfs/trash/docs/a.md`, `ls /data/.vfs/trash` answered `/data/.vfs/trash/c.md` and `/data/.vfs/trash/deep/d.md`, and `ls /.vfs/trash/data` answered `vfs.not_found`. A `glob` scoped to both heads answered the rows of both in one answer. An unscoped `glob` answered no deleted row and no row beneath a meta root.
- **A meta root that stores nothing is not there.** `ls /.vfs` and `ls /data/.vfs` each answered `vfs.not_found` beside a trash head that lists. The earlier probe ran the same for `stat`, `tree` and `read`.
- **A mutation does not cross a mount.** `delete /top`, where a storage is mounted at `/top/inner`, answered `vfs.busy`, "a mount point, or contains one; unmount first", and deleted nothing.
- **A path's length is counted from the root of the file system.** A path of 1,013 bytes beneath `/data` was written. One of 1,014 bytes, 1,009 of them inside the mount, was refused "Path too long to store (max 1013 bytes, reserving '/.vfs/trash')".
- **A line knows the four streams and a face does not.** As a named caller, `echo hidden > /dev/null`, `cat /dev/null`, `cat < /dev/stdin` and a write to `/dev/stdout` and to `/dev/stderr` each did what a shell does. `ls /dev` in the same file system listed the one file stored there, `x.md`, and none of the four. `stat /dev/null` through the face answered `vfs.not_found`.
- **A line starts at `/` with nowhere to go home to.** `echo $HOME; echo $PATH; pwd` printed `/`, `/usr/bin:/bin` and `/`, and `cd ~ && pwd` printed `/` (`ENVIRONMENT`, `src/vfs/shell/host.py:151-156`).
- **A wasm module is an octet stream.** Run by the earlier probe: `sniff_mime` of the eight bytes of a core module, `\0asm\x01\x00\x00\x00`, and of a component, `\0asm\x0d\x00\x01\x00`, each answered `application/octet-stream`, and a core module written with `data=` read back `application/octet-stream`. `_MAGIC` holds eight signatures (`src/vfs/models/media.py:95-104`) and `SNIFF_LENGTH` is 16 (`:105`).
- **`/.agents` is a reserved tree that nothing serves.** `AGENTS_ROOT`, `AGENT_FAMILIES`, `TOOL_MANIFEST` and `SKILL_MANIFEST` stand (`src/vfs/paths.py:60-63`), with `tool_path`, `skill_path`, `tool_manifest_path` and `skill_manifest_path` (`:673-695`) and the `/.agents` arm of `is_reserved_directory` (`:739-752`), which `parse_kind` asks (`:719`). Run by the earlier probe: `is_reserved_directory` is true for `/.agents`, `/.agents/tools`, `/.agents/tools/word_count` and `/.agents/skills/pdf` and false for `/.agents/x`; a write of `/.agents/tools/word_count/TOOL.md` with `parents=True` succeeded as an ordinary file; a write of a file at `/.agents/tools` answered `vfs.invalid` with no path.
- **Three modules read the `/.agents` names.** `Skill.to_entries` takes no argument and projects beneath `/.agents/skills` (`src/vfs/skills.py:31`, `:192-211`). The kind rule's docstring names the skeleton (`src/vfs/models/entry.py:192`). `check_session_id` refuses the id `.agents` as "the name of a mount's tools and skills" (`src/vfs/session_ids.py:21-31`).
- **Three landed assertions use `/.agents` as the destination no file takes.** `tests/base/test_policies.py:416-418` and `:431` and `tests/base/test_copy_across_mounts.py:494-497` copy a file across mounts onto `/m2/.agents` or `/dst/.agents` and expect `vfs.invalid` at that path. The refusal is the entry's reserved-directory rule (`src/vfs/models/entry.py:230-232`), turned into an error by the `except` arm of `_dest_entry` (`src/vfs/pairs.py:537-542`). Run by the review: the same copy onto `/m2/.git` succeeds, onto `/m2/.vfs` is refused by the grammar before any entry is built, and onto `/m2` is `vfs.busy`.

## The problem

`/.vfs` says that vfs is a program that keeps its own files off to one side of somebody else's file system. That was true while the only thing kept there was the trash. This work gives an agent a shell, a `PATH` and programs to run, and to that agent the file system is the machine. A machine's programs are at `/bin`, and an agent that lists `/` and sees no `bin` has no sign that there is anything to run. The name also fails as bookkeeping once there is more than one mount: every mount has its own `/.vfs/trash`, so a file system with five mounts has five places a deleted file might be, and an agent must know which mount a path was in to find it again. The four streams of a line exist only inside the shell, so a file stored at `/dev/null` is listed by `ls /dev` and silently ignored by `> /dev/null`. And `/.agents` is a second reserved tree with its own kind rules and no reader. The fix is a rule of names, paid on each `ls /` of about 150,000 verb calls a day and on each of about 1,050,000 file writes a day, so it must add no statement to either.

## Decisions

The root's layout:

1. **The root of a file system keeps seven names.** Decided 2026-12-15: the root is laid out as a Unix machine's is. `RESERVED_ROOT_NAMES` of `src/vfs/paths.py` names them.

    | Name | What it is | Who answers it | Ruled by |
    |---|---|---|---|
    | `/bin` | every tool the caller may see | the router, from the catalogue | part 4 |
    | `/mcp` | one directory for each connected server | the router | part 11 |
    | `/trash` | the deleted files of every mount, each at its old path | the router, from each storage's trash view | part 17 |
    | `/dev` | the four streams of a line | the router, by decision 6 | this part |
    | `/proc` | held for the mount table and for what is running | nothing yet, by decision 7 | this part |
    | `/tmp` | every session's folder | the root storage | the session spec, built on `dev` |
    | `/home` | each caller's own files | the root storage | part 18 |

    Reason: an agent has met this layout in everything it has read, a `PATH` of `/bin` needs no explaining, and the first Unix name, `/tmp`, is already on `dev`. A name can be given back after a release and cannot be taken after one, so the two that nothing serves yet, `proc` and `home` before part 18 lands, are kept now. Precedent: `TMP_ROOT` on `dev` at `29591618`.
2. **A name is reserved as the first segment of a path from the root of the whole file system, and nowhere else.** `/data/bin`, `/data/trash` and `/docs/tmp` are ordinary, as they are today by the run above. Nothing a caller may name is reserved inside a mount. Reason: a storage is filled by a host that does not know where it will be mounted, and a rule that followed it into every mount would refuse a `bin` directory of any code repository.
3. **A view is answered by the router and is stored in no storage.** A read verb at or beneath `/bin`, `/mcp`, `/trash`, `/dev` or `/proc` is never handed to a storage at that path. What each view lists, who is shown it and what each verb answers beneath it are the rulings of the part the table names. Reason: a tool is registered with a file system and not with a storage, a deleted row stays in the storage that held it, and a stream belongs to a line; none is a row at the path that shows it.
4. **`/.vfs` is each storage's own tree at the seam, and no face shows it or takes it.** A path at or beneath a mount's meta root, `/.vfs` in the root or `/data/.vfs` in a storage mounted at `/data`, is answered `vfs.invalid` by every verb at every face, a read as a mutation, before any storage is called. Where the path is a trash path the words name the face address: "the trash of every mount is at /trash; `/data/.vfs/trash/c.md` is `/trash/data/c.md`". The seam is not changed: a storage still addresses its trash view at `/.vfs/trash/<stored path>`, still keeps a stored row beneath `/.vfs` out of every live scan (`liveness_filters`, `src/vfs/storage/backends/database/descent.py:394-408`), and a storage called directly still stores a row there. `.vfs` stays the one name refused at a mount's root, to a write (`paths.py:909-935`), to a mount (`mounts.py:197-200`) and to a session id (`session_ids.py:29`). Reason: the tree is where a storage keeps what it derives and what the kernel asks it to hold, and that is plumbing; a caller who is shown it must learn two addresses for one thing. Precedent: `.git` inside a working tree, which no command lists as content. It is choice 4.
5. **What the kernel stores in the root storage for a view, or asks it about one, is addressed beneath that storage's meta root.** `seam_address` and `face_address` of `src/vfs/paths.py` are the one pair that maps the two: `/bin/<rest>` is `/.vfs/bin/<rest>`, and `/mcp/<rest>` is `/.vfs/mcp/<rest>`, in the root storage. A `grant` or a `set_posture` at `/bin/publish` stores its row with the prefix `/.vfs/bin/publish`, `grants` and every error report the face address, and part 3's `rungs_at` is asked with seam addresses. Part 16's anchor of an edge is stored at the tool's seam address. `/trash` maps by part 17's rule, which names the mount as well. Reason: the root storage already holds grant rows there and already judges three callers by them, run by the plan's probe; it already hides a stored row there from every scan, so an anchor is never matched as a file; and a posture at `/` covers `/.vfs/bin` as it covers `/bin`, being a prefix of both. It is choice 5.
6. **`/dev` lists the four streams, and only a line reads or writes three of them.** `ls /dev` answers `null`, `stderr`, `stdin` and `stdout` as bare rows of kind `file`, and `stat` of each answers its bare row. Through a face that is not a line, `read /dev/null` answers a file of no bytes, and `read` of the other three answers `vfs.invalid`, "a stream belongs to a line of the shell". Inside a line each does what it does today, by the shell (`crates/vfs-shell`), and `ls /dev` in a line lists the same four. Reason: a listing must not show a stored file that every redirection ignores, and an agent that looks for `/dev/null` should find it. It is choice 6.
7. **`/proc` is held and is not there.** A write and a mount at or beneath it are refused by decisions 8 and 9. `stat /proc` answers `vfs.not_found`, and `ls /` does not list it, until a part serves something in it. Reason: the mount table and the running jobs and sessions are the next things an agent will ask a file system about, Unix puts both there, and an empty directory named `proc` would tell an agent to look where nothing is. It is choice 1.
8. **A mutation at or beneath a view's name or `/proc` is refused by the grammar.** `check_reserved_path` answers `vfs.invalid`, "Cannot write beneath '/bin': vfs serves what is there", for `write`, `mkdir`, `delete`, `move`, `copy` and `edit` at such a path, on the path from the root of the file system and not on the mount-local path. `restore` and `destroy` beneath `/trash` pass, by part 17, as they pass beneath `/.vfs/trash` today. `exec`, the grant verbs and the edge verbs are not judged by this grammar; parts 5, 10 and 16 rule them. `/tmp` and `/home` hold stored files and are written under the session spec's rules and part 18's. Reason: a row stored where a view answers could never be read again. Precedent: the refusal beneath `/.vfs` (`paths.py:909-935`), whose kind and words this follows.
9. **No storage is mounted at or beneath a reserved name.** `normalize_mount_path` raises `ValueError` for `/bin`, `/bin/x` and each of the other six, as it does for the root and for a `.vfs` segment. Reason: a mount there would be hidden by the view, or would take the root storage's session folders and homes out of it. Precedent: `TMP_ROOT` on `dev` at `29591618`, "no storage is mounted at or beneath it".
10. **`ls /` lists the views a caller can use, as bare rows that cost no statement.** `bin`, `dev`, `mcp` and `trash` are answered as bare rows of kind `directory`, merged in name order with what the root storage and the mount table show, by `keyed` under a page's frontier, so each counts toward `limit` and can be a key. They are shown to the system and to every named caller, whatever that caller holds; a caller with no name is judged by the posture in force at `/`, as at any path. `tree /` lists each as one bare row and does not walk beneath it; a view is walked by a `tree` that names it. `home` and `tmp` are listed by part 18's rule and the session spec's. Reason: the four rows are constants that say nothing about what is stored, so they cannot leak, and a root that lists the same names on every file system is one an agent learns once. It is choice 2.
11. **A pattern verb that names no scope matches nothing inside a view, except as part 15 rules for `search`.** An unscoped `glob` or `grep`, and `tree /` beyond the one row of decision 10, answer no row at or beneath `/bin`, `/mcp`, `/trash`, `/dev` or `/proc`. A pattern verb scoped to a view is answered by that view's part. Reason: an unscoped walk of a corpus that returned every deleted file and every tool's manual would bury the files it was asked for; the ruling on ranked search names `search` as the one verb that finds a tool unasked.
12. **A row the root storage holds at a view's name is shown at no face, and is reported once.** Such a row can be there only because the storage was written to while it was mounted elsewhere, or through its seam. At its first use as a root, the file system asks the storage one statement, for a live row at each of `/bin`, `/mcp`, `/trash`, `/dev` and `/proc`, and logs one `WARNING` for each name found, with the name and the words "mount this storage beneath the root to read it". It refuses nothing. Such a row is left out of every answer as a row beneath a mount point is, by the cursor's `covering` rule (`src/vfs/cursor.py:109-156`), which part 4's decision 9 relies on for `/bin`. Reason: a design that is not released has no rows to migrate, and a host that remounts a filled storage as a root should be told that part of it went dark. Precedent: the one `WARNING` a storage on the generic dialect floor logs. It is choice 3.

The media type, `/.agents` and the skill, carried from the earlier text with new numbers:

13. **A wasm core module is sniffed as `application/wasm`, and a component is not.** `media.py` gains `WASM: Final = "application/wasm"` beside `PDF` and `ZIP`, and `_MAGIC` gains the row `(b"\0asm\x01\x00\x00\x00", WASM)`. The signature is the four magic bytes and the four version bytes of a core module, so a component, whose header is `\0asm\x0d\x00\x01\x00`, keeps its declared type or `application/octet-stream`. Magic outranks the declared type and the extension, as for every signature (`media.py:108-127`). No renderer claims the type, so the index pass settles the row as unsupported, as it does an octet stream. A row written before this lands keeps its type until it is written again. Reason: a listing can then tell a stored program from other bytes. The type describes a row and is never the test of what may run: part 8 and spec 6 read the first eight bytes of the body. Carries the source's decision 15.
14. **`/.agents` is an ordinary name.** `AGENTS_ROOT`, `AGENT_FAMILIES`, `TOOL_MANIFEST`, `tool_path`, `skill_path`, `tool_manifest_path` and `skill_manifest_path` leave `paths.py` with their banner, and so does the `/.agents` arm of `is_reserved_directory`, which is then true for `/` and `/.vfs` alone. `SKILL_MANIFEST` moves to `skills.py`, its only user. A path beneath `/.agents` then takes the ordinary rules: `parse_kind` of `/.agents` is `file`, as it is of `/.git` today, and a directory there is a directory because it was made one. The module docstring of `paths.py` and the docstring at `models/entry.py:192` lose their `/.agents` lines. A cross-mount copy onto `/m2/.agents` then succeeds, as one onto `/m2/.git` does, and no destination a face admits is refused by the entry: the two reserved directories left are refused earlier, `/.vfs` by the grammar and a mount's root as `vfs.busy`. The `except` arm of `_dest_entry` (`src/vfs/pairs.py:541-542`) is kept, since a raw `ValidationError` must never leave a verb, and is pinned by a direct call. Reason: a reserved tree with no reader is a rule every path check pays for and nobody uses; a stored `TOOL.md` stays an ordinary file that `search` ranks wherever it is stored. Carries the source's decision 16.
15. **The session id `.agents` is lawful.** `_RESERVED_IDS` of `src/vfs/session_ids.py` keeps `.vfs` and loses `.agents`, and the docstring of `check_session_id` and the two docs lines that list the refused ids follow. Reason: the id was refused because a storage mounted at `/tmp` would read `/tmp/.agents` as its own reserved root, and after decision 14 no storage reserves it. Decided here; the source predates the module. It is choice 9.
16. **`Skill.to_entries` takes the container as a required keyword, `at`.** The signature is `to_entries(self, *, at: str) -> list[Entry]`. `at` passes the `Path` gate, so a structurally bad container raises `ValueError`. The unit is `<at>/<name>` with `kind="directory"`, the manifest `<at>/<name>/SKILL.md`, and each resource beneath the unit. The explicit kind matters once the unit rule is gone: a skill named `readme` would otherwise read as a file. The argument is required because no default container exists once `/.agents` is gone; a default can be added later without breaking a caller, and a default once shipped cannot be taken back. A container at or beneath a view's name is refused by the write that follows, by decision 8. Reason: part 14 finds a skill by the manifest at `<directory>/<name>/SKILL.md`, wherever it is stored, which is the manifest this projection writes beneath `at`. Carries the source's decision 17.
17. **The lint holds the `/.agents` namespace out of the tree and bans no word a later part needs.** The whole-tree lint holds the path `/.agents`, the quoted name `".agents"` and the whole words `AGENTS_ROOT` and `AGENT_FAMILIES` out of `src/` and the README; an attribute named `agents` is not matched. The five helper names decision 14 deletes are pinned as absent from `vfs.paths` alone, by a test beside the grammar's. Reason: parts 4 and 14 may name a `tool_path` or a `skill_path` of their own for a served path, and a ban on those words across `src/` would turn their builds red over a name that has nothing to do with `/.agents`. Carries the source's decision 21, and is choice 8.
18. **No row is migrated.** A database written before this lands may hold rows beneath `/.agents`; each is an ordinary row after decision 14. A root storage that holds a row at a view's name is told so by decision 12. Reason: the design is unreleased and has no users to migrate. Carries the source's decision 14.
19. **The work lands as three pull requests.** The first is decisions 13 to 18, the media type and `/.agents`; it changes no storage and reads nothing of the others. The second is decisions 1 to 3 and 6 to 12: the names, the grammar, the mount rule, `/dev` and the listing of the root. It lands after the merge of `dev` at `29591618`, which holds `/tmp`. Decision 4 lands in part 17's pull request, because a face cannot refuse `/.vfs/trash` before `/trash` answers. Decision 5 lands with part 4, its first user. Each runs `scripts/ci.sh` and `scripts/docs.sh check`. Reason: each is green alone, and a face that refused the old address before the new one stood would lose the trash for a commit.

## Cost

| Addition | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The reserved-name test in the grammar | per mutation, about 1,050,000 file writes a day | one comparison of a path's first segment against a frozen set of seven | constant |
| Four bare rows in a listing of the root | per `ls /` and `tree /`, a part of about 150,000 verb calls a day | four constant rows merged by `keyed`; no statement | at most `limit + 1` rows sorted, as every page |
| `seam_address` and `face_address` | per verb call at a view, per grant verb there, and per error that names such a path | string work on one path | constant |
| The refusal of a path beneath a meta root | per verb call | one comparison on the mount-local path the router already has | constant |
| The report of a shadowed row | once for each root storage in a process | one statement that asks for five paths | five keys, far under either engine's cap |
| One 8-byte prefix comparison in `sniff_mime` | per file write with a bytes body | nine signatures where there were eight | `_MAGIC` is a constant tuple, read within `SNIFF_LENGTH` |

Removed: the `/.agents` arm of `is_reserved_directory`, which every `parse_kind` runs. No statement is added to any read or write. No `IN` list, bulk insert or bulk update is added beyond the five keys of decision 12, so no chunk size is introduced and neither engine meets a new cap. No lock is taken and nothing is written by a read, so no read waits on a writer.

## Left as it is

- **The storage seam**, whole: the meta root, the trash view's address, the stored meta scope and `liveness_filters(include_meta=)` (decision 4).
- **The refusal of a write at a mount's own `/.vfs`**, its kind and its words.
- **A meta root that stores nothing answers `vfs.not_found` at the seam.** The earlier text made it a directory so that a face could list its heads. No face lists it now, so the storage's answer is read by nobody and is not changed.
- **`MAX_STORED_PATH_LENGTH`**, 1,013 bytes. A face's trash address is `/trash` and the path, 6 bytes more, and a seam's is 11 more, so both fit `MAX_PATH_LENGTH` for every path that is stored today.
- **`/tmp`**, whole: the session spec's, on `dev`.
- **A name that is not one of the seven.** `etc`, `var`, `usr`, `lib`, `opt`, `mnt`, `srv`, `sys` and `run` are ordinary. No use for any was found, and each kept name is one a code repository mounted at the root may already hold.
- **Where a host puts its mounts.** Any path that is not reserved. It is choice 7.

## Tests

Each is written first and seen failing, except those marked as a pin of behaviour that holds today. Counts and states, never clocks.

The layout:

- `tests/test_paths.py`: `RESERVED_ROOT_NAMES` is exactly the seven names; `check_reserved_path` refuses `/bin`, `/bin/x`, `/mcp/x`, `/dev/x`, `/proc/x` and `/trash/x` for `write` and `mkdir`, admits `/trash/x` for `restore` and `destroy`, and admits `/data/bin/x`, `/docs/trash` and `/binx`; `seam_address("/bin/publish")` is `/.vfs/bin/publish`, `face_address` is its inverse, and each is the identity on a path beneath no view.
- `tests/base/test_mounts.py`: `add_mount` at `/bin`, `/bin/x`, `/trash`, `/proc`, `/home` and `/tmp/x` raises `ValueError` that names the reserved name, and at `/data/bin` succeeds. The pin later parts extend: on a fresh root with a storage at `/data`, `ls /` answers exactly `/bin`, `/data`, `/dev`, `/mcp` and `/trash`, each of kind `directory`, and `stat /proc` answers `vfs.not_found`. Part 18 adds `/home` and the merge of `dev` adds `/tmp` by the session spec's rule.
- `tests/base/test_root_layout.py`, new: as the system and as a named caller who holds nothing under root posture `none`, `ls /` lists the four views; a caller with no name gets `vfs.unauthenticated`; `ls /` with `limit=1` drained equals the whole listing with each view once; `tree /` lists each view as one row and no row beneath one. Counted with the statement spy of `tests/support/statements.py`: `ls /` issues the statements it issues today and no more.
- The same file: a `write`, `mkdir`, `delete`, `move` and `copy` at `/bin/x` each answer `vfs.invalid` and issue no statement; a `write` at `/data/bin/x` succeeds, a pin of behaviour that holds today.
- The same file, the meta root: `stat`, `ls`, `read`, `glob` scoped to, and `write` at each of `/.vfs`, `/.vfs/trash`, `/.vfs/trash/docs/a.md`, `/data/.vfs` and `/data/.vfs/trash/c.md` answer `vfs.invalid`, the trash paths with the face address in the words, and issue no statement; a `write` at `/docs/.vfs/x.md` succeeds, a pin of behaviour that holds today. This test lands with part 17.
- The same file, `/dev`: `ls /dev` answers the four names in order; `read /dev/null` answers no bytes; `read /dev/stdin` answers `vfs.invalid`; and a line's `ls /dev`, `cat /dev/null`, `echo x > /dev/null` and `cat < /dev/stdin` answer as the layout probe ran them, with the four names listed.
- The same file, the shadowed row: a storage that holds `/bin/x.md` and `/docs/a.md`, written while mounted at `/data`, is made a root; its first use logs one `WARNING` that names `bin`, `ls /bin` answers no row for `x.md`, and `read /docs/a.md` answers. Counted: one statement the first time and none after.
- An unscoped `glob("**")` and `grep` answer no row at or beneath a view, with a tool registered and a file deleted.

The media type, `/.agents` and the skill:

- `tests/models/test_media.py::test_magic_decides_the_family_over_any_declaration` (`:41`) gains the core module; a new test has a component's head answer the declared type, and `application/octet-stream` with none.
- `tests/storage/database/test_writes.py`: a core module written with `data=` reads back `mime_type` `application/wasm`.
- `tests/test_paths.py`: `is_reserved_directory` is true for `/` and `/.vfs` and false for `/.agents`, `/.agents/skills` and `/.agents/skills/pdf-processing`; `parse_kind` of `/.agents` is `file`; `TestAgentNamespace` (`:1041`) is deleted; and `vfs.paths` has none of the five helper names.
- `tests/test_session_ids.py`: `check_session_id(".agents")` returns the id, and `.vfs` is still refused. The row `agents root` (`:41`) moves from the unlawful table to the lawful one.
- `tests/test_skills.py::TestToEntries` (`:122`) passes `at="/skills"` and expects paths beneath it; a skill named `readme` projects `/skills/readme` with kind `directory`; `to_entries()` with no argument raises `TypeError`; `at="skills"` projects beneath `/skills` and `at="/a/../b"` beneath `/b`, as `Path` normalizes each today; and a container holding a null byte raises `ValueError`. The two calls of `TestResourceSafety` (`:198`, `:205`) pass `at="/skills"` and keep their `ValueError`.
- A face test: the entries of a skill at `at="/skills"`, written with `parents=True`, leave `stat /skills/readme` a directory; the same skill at `at="/bin/skills"` is refused `vfs.invalid`.
- `tests/models/test_models.py`: the tests of a tool's and a skill's unit directory beneath `/.agents` are deleted, and the reserved-directory test keeps `/.vfs` alone.
- `tests/base/test_policies.py::test_a_cross_mount_copy_onto_a_path_no_file_takes_reaches_no_policy` (`:414-418`), the row `the_destination_takes_no_file` (`:430-433`) and the last case of the test at `tests/base/test_copy_across_mounts.py:494-497` are deleted: after decision 14 no destination a face admits is one no file takes. In their place `tests/base/test_copy_across_mounts.py` gains two cases: a copy onto `/dst/.agents` succeeds and reads back, and a direct call of `_dest_entry` with a pair whose `dest_rel` is `/` and a text body answers `vfs.invalid` at the pair's `dest_full`.
- `tests/lint/test_code_shape.py`: no file under `src/` and no line of `README.md` holds the path `/.agents`, the quoted name `".agents"`, or the whole words `AGENTS_ROOT` or `AGENT_FAMILIES`.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because docstrings of `vfs.paths`, `vfs.mounts`, `vfs.skills` and `vfs.session_ids` change.

## Scope

In: `src/vfs/paths.py` (the seven names, the grammar, the two address functions); `src/vfs/mounts.py` (`normalize_mount_path`); `src/vfs/base.py` (the four rows of a listing of the root, the refusal of a path beneath a meta root, the report of decision 12, `/dev`); `src/vfs/models/media.py`; `src/vfs/models/entry.py` (one docstring); `src/vfs/skills.py`; `src/vfs/session_ids.py`; `README.md`; the documentation named under What the docs must say; and the test files named under Tests. No file under `src/vfs/storage/` is changed. `src/vfs/pairs.py` is not changed.

Out, and where each goes:

- What `/bin`, `/mcp` and `/trash` list and answer: parts 4, 11 and 17.
- The default `PATH` of a line, which becomes `/bin`: part 9.
- `/home`, a caller's `HOME`, and who is shown what beneath it: part 18.
- An edge that names a tool, and the row stored at its seam address: part 16.
- Whether a stored row is a runnable module: part 8, which answers 126 for one, and spec 6, which runs it.
- Anything served in `/proc`, the mount table first: after 0.1.0.
- A storage that is not the database storage. The names are the router's, so a third party's root storage needs nothing to serve them.

## What the docs must say

- `README.md`, the block at `:134`: the root's layout as a tree of the seven names with one line each, in place of the line that says `/.vfs` is "kept by vfs".
- A new page, `documentation/explanation/the-root-of-a-file-system.md`: the seven names, that each is reserved at the root alone, what a host may not do at one, that everything else at the root and everything inside a mount is the host's, and that `.vfs` is a storage's own tree that no face shows.
- The module docstring of `vfs.paths` and the docstrings of `check_reserved_path`, `is_reserved_directory` and `parse_kind`: the seven names, the two addresses, and that `/.agents` is not reserved.
- The docstring of `normalize_mount_path` and of `add_mount`: no mount at or beneath a reserved name.
- `documentation/reference/shell.md`: `/dev` and its four names, listed.
- The table of `sniff_mime`'s module: a core module is `application/wasm`.
- The docstrings of `vfs.skills` and `Skill.to_entries`: the container is the caller's.
- The docstring of `check_session_id`, `documentation/reference/planned-api/sessions-and-turns.md:39` and `:206`, and `documentation/how-to/keep-a-session-for-each-conversation.md:45`: `.agents` leaves the refused ids.
- `documentation/reference/glossary.md`: entries for the root's reserved names and for a view; the entry for the trash (`:326`) is part 17's.

## Earlier decisions this reverses

- **This part's own earlier decisions 1 to 9**, whole: the meta root answered as a directory by every storage, its synthesized rows, its paging, `tree /.vfs`, the miss named beneath it, and the pin of `ls /.vfs` in `tests/base/test_mounts.py` that parts 4, 11 and 14 were to extend. None is built. Its decision 8, that the seam is not changed, is kept inside decision 4.
- **The landed reads of `/.vfs/trash` at a face**, by decision 4 and part 17.
- **The plan's sentence "a tool is a path beneath `/.vfs`"**, by decision 1: a tool is a path beneath `/bin`.
- **The views spec's default `PATH` of `/.vfs/bin`**, by decision 1 and part 9.
- **The landed refusal of a cross-mount copy onto `/.agents`**, pinned at `tests/base/test_policies.py:416-418`, `:431` and `tests/base/test_copy_across_mounts.py:494-497`, by decision 14.
- **The source's decision 19, in its counts.** It held `base.py` and `reads.py` at stated line counts. No baseline stands on `dev`, and ruling 74 of 2026-12-06 made a module's count an indicator.
- **The source's reserved head `run`**, by ruling 60: the name is not kept at the root either.
- **The refused session id `.agents`** (`src/vfs/session_ids.py:29-31`), by decision 15.
- **`Skill.to_entries()` with no argument**, by decision 16.

## The ruling of 2026-12-15 on the root's layout

The ruling: a file system made with vfs looks like a normal file system. What vfs serves is at Unix names at the root, `/.vfs` is shown to no caller, the views are one each for the whole file system and not one for each mount, and the file system behaves as a shared drive does: one tree, the same path for everyone, and each caller shown its own part of it.

Three layouts were weighed. The first kept everything beneath `/.vfs`: one reserved name and a root that is all the host's, and programs filed under bookkeeping where a listing of the root does not show them. The second is this part's. The third put the same names beneath one visible directory, `/system`: one reserved name with room to grow, and every path a segment longer. The second was taken for being what an agent already expects.

What the history says, read for the ruling and not from a clone, so no commit is cited: a Unix boot volume gives the root to the system and the users one place beneath it; a data volume gives the root to its owner and keeps the system's bookkeeping behind one hidden name, as `.Trashes`, `lost+found`, `.zfs` and `$RECYCLE.BIN` are kept; and Plan 9 gives the root to nobody and binds each service at a conventional name for each process. This part takes the first for what vfs offers an agent, keeps the second inside each storage for what a storage keeps about its own files, and takes from the third that a view is a thing mounted at a name and stored at none.

The cost that was accepted: seven names a host cannot use at the root, where a code repository mounted there may already hold a `bin` or a `tmp`; and a name added after a release may collide with a host's own. Decision 12 reports the first, and decision 1 keeps `proc` and `home` now against the second.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-2-plan-review.md) read the earlier text and ended "Not yet", with one finding ranked High, three Medium and ten Low.

- **H1, M1, M2, L3, L4, L5, L6 and L8** were findings on the meta root as a directory: what `versions` answers there, the key `/.vfs/trash`, the statement count, the miss, a batch that holds a meta root, the reach a policy is shown, the pattern verbs and the oracle's law. The ruling withdrew the decisions they were raised on, so each falls with its decision. L5's question returns in a new place: what reach a policy is shown for a listing of `/trash` is part 17's to rule.
- **M3, three landed assertions and an arm of the cross-mount copy.** Decision 14 and Tests: the three assertions are deleted, a copy onto `/dst/.agents` is pinned as a success, and the arm is kept and pinned by a direct call.
- **L1, three more landed tests.** The two on the meta root fall with it; the one on `/.agents` is named under Tests.
- **L2, the documentation lines.** "What the docs must say" and Scope.
- **L7, the pull requests.** Decision 19.
- **L9, two thin choices.** Choices 8 and 9, and decision 15 names choice 9.
- **L10, the lint's pattern.** Decision 17 and its test.

The review's note that `Path("")` is `/`, so `to_entries(at="")` projects beneath the root, stands as written.

## Not checked

- No test was run and nothing was built. Decisions 1 to 12 have not been reviewed.
- The layout probe ran on the work branch, whose `src/` is `dev` at `c279eb26`. `dev` moved to `29591618` the same day with the session work, which reserves `/tmp`, seals rights at it and names trash paths beneath it; that commit was read for `paths.py` and `session_folders.py` alone, was not merged, and the probe was not repeated on it.
- How the router lists a mount point beside a storage's rows in `ls /` was not read to the line, so "merged by `keyed`" in decision 10 names the mechanism a storage's page uses and not a function of the router that was found.
- Where `crates/vfs-shell` answers `/dev`, and whether it can list the four names for `ls /dev` without a change to the crate, was not read; the probe shows only that a line serves the four streams and lists a stored file there.
- Whether every error that carries a seam address is built in one place, so that decision 5's `face_address` can be applied once, was not read.
- That a posture at `/` covers a row whose prefix is beneath `/.vfs` is read from the grant rule, "at and below path_prefix" (`src/vfs/storage/grants.py:3-6`), and from the plan's probe; it was not run again for this text.
- What `parse_kind` answers for `/.agents` once the arm is gone was not run, since the arm stands.
- The history under the ruling is from memory of public documentation; no reference repository was refreshed or read for it.

## Choices to confirm

1. **Is `/proc` kept, and is it listed?** The side taken: kept and not there (decision 7). The other sides: list it as an empty directory, so the root shows the same seven names everywhere; or do not keep it, and take the name later if a mount table is served.
2. **Does `ls /` show the four views to every named caller?** The side taken: it does (decision 10). The other side lists a view only to a caller it holds something for, which costs a rights question on each `ls /` and makes the root differ from one caller to the next.
3. **What is done about a row a root storage holds at a view's name?** The side taken: it is hidden and reported once (decision 12). The other sides: refuse to open such a storage as a root; or say nothing.
4. **Does a face refuse `/.vfs` outright?** The side taken: every verb, reads included (decision 4). The other side keeps `/.vfs/trash` readable as a second address of the trash for one release.
5. **Are a view's grants stored at the seam address?** The side taken: beneath `/.vfs` in the root storage (decision 5), which keeps every run of the plan's probe true and hides an anchor row from a scan. The other side stores them at the face address, `/bin/publish`, which needs no mapping for a grant and a second rule to hide a row stored there.
6. **What does `/dev` answer at a face that is not a line?** The side taken: a listing of four names, an empty `read` of `null`, and `vfs.invalid` for the three streams (decision 6). The other side keeps the name and serves nothing, so `ls /dev` is `vfs.not_found` outside a line.
7. **Is a host told where to put its mounts?** The side taken: anywhere that is not reserved. The other side recommends one directory, such as `/mnt/<name>`, so that no name vfs keeps later can collide with a mount; every path into a mount is then a segment longer.
8. **Does the lint ban the deleted helper names across `src/`?** The side taken: it bans the namespace string and its two constants, and pins the five helper names as absent from `vfs.paths` alone (decision 17).
9. **Is the session id `.agents` lawful once `/.agents` is ordinary?** The side taken: it is (decision 15). Admitting an id cannot be taken back once a session is stored under it.

## One line

The root keeps `bin`, `dev`, `home`, `mcp`, `proc`, `tmp` and `trash`, five of them served by the router and stored nowhere; a storage's `/.vfs` is an address of the seam that no face shows; a core WebAssembly module reads back `application/wasm`; and `/.agents` reserves nothing.
