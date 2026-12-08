# Eight specs make a folder and a file system served over MCP

Written on 2026-12-08 against `dev` at `c6a16bb4`. It is a plan, not a spec. It splits spec 1 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) into eight specs that live in this folder, names what each owns, states the seams between them, and holds every ruling in force. Each spec is written to [the spec template](../templates/spec.md) and reads this page first.

## The behaviour the specs describe

The five documentation pages are the statement of the finished behaviour. They were written before the specs and were read and accepted on 2026-12-08. A spec makes the pages true and does not restate them.

- [Serve a Folder over MCP](../../documentation/tutorials/serve-a-folder-over-mcp.md), the tutorial.
- [The MCP Server](../../documentation/reference/mcp-server.md), the reference page. It is the most exact of the five.
- [Connect an MCP Client](../../documentation/how-to/connect-an-mcp-client.md).
- [Serve Many People over HTTP](../../documentation/how-to/serve-many-people-over-http.md).
- [How VFS Is Served over MCP](../../documentation/explanation/how-vfs-is-served-over-mcp.md).

Where a spec finds that a sentence of a page cannot be built as written, or that the evidence is against it, the spec does not edit the page. It says so under "What the docs must say", names the sentence, and states the wording that could be built.

## The eight specs

| # | File | What it makes true | Waits for | Standing |
|---|---|---|---|---|
| 1 | [spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md) | `vfs.mcp.serve(fs, transport=...)` answers MCP over stdio and over HTTP, offers the `cli` tool at `/mcp`, and runs every call as a named caller or, with `allow_anonymous=True`, as the anonymous caller | 3 for the verifier's new arguments; nothing else | Fit to build, third round, in its turn after spec 3 |
| 2 | [spec-2-the-verbs-are-served-as-tools-at-a-second-address.md](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md) | `/mcp/verbs`, and `tools="verbs"` over stdio, offer one tool for each verb, with a schema, hints and a structured answer | 1 | Fit to build, third round |
| 3 | [spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md](spec-3-the-token-verifier-takes-a-key-set-by-url-and-a-leeway.md) | `PyJWTVerifier` proves a token against a key set fetched from `jwks_url`, a key set given, or one key, with a leeway the host sets, and the actor of a call is read from the token | nothing | Fit to build, second round |
| 4 | [spec-4-a-folder-is-read-into-a-database-beside-it.md](spec-4-a-folder-is-read-into-a-database-beside-it.md) | `LocalStorage` reads a folder into `.vfs/storage.db`, reports its progress, and at a later start brings in only the files that are new, changed or deleted | nothing | Fit to build, second round |
| 5 | [spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md) | a watcher brings a file added, changed or deleted on the disk into the database within moments, with no restart | 4 | Fit to build, third round |
| 6 | [spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) | a write, edit, move, copy, delete or restore made through vfs lands in the database and in the file on the disk | 4, and 5 for the rule that vfs's own write is not read back as a change | Not yet: its fourth re-read leaves H6 open |
| 7 | [spec-7-a-config-file-sets-the-posture-of-a-served-folder.md](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md) | `.vfs/config.toml` sets the posture at each path and what is left out of the read, a change to it reaches the running server, and `--read-only` turns off every changing verb | 4 and 5 | Fit to build, third round |
| 8 | [spec-8-vfs-serve-is-one-command.md](spec-8-vfs-serve-is-one-command.md) | `vfs serve` in a folder serves that folder over stdio with nothing else given, and serves a database or a file system named in a module over stdio or HTTP | 1 to 7 | Fit to build, second round, in its turn after specs 3, 1 and 4 for its first cut |

Build order: 3, 1, 2 on the serving side; 4, 5, 6, 7 on the folder side; 8 last. The two sides do not wait for each other. Spec 8 may land a first cut after 1 and 4, and so after 3, which 1 waits for, serving a folder whose changes through vfs stay in the database, and gain the rest as 5, 6 and 7 land; whether it does is spec 8's to decide.

## What each spec owns

A name, a signature or a stored shape is decided by exactly one spec. Every other spec quotes it by decision number and does not decide it again.

- **Spec 1** owns `vfs.mcp.serve` and each of its arguments; the routes; the caller of a request on each transport; the `cli` tool, its arguments and its reply; the answer to a request that is refused before it is a tool call (the HTTP statuses, the challenge, the protected-resource metadata); the protocol revisions served; the limits; the log record; shutdown and cancellation; and the move of the serving dependencies into the core install. It decides how a tool list is handed to the server, so that spec 2 can supply one.
- **Spec 2** owns the list of verb tools, each one's name, input schema, hints and structured answer, the validation of a verb tool's arguments, and what a refused verb looks like on the wire. It does not own the server that carries them.
- **Spec 3** owns the arguments of `PyJWTVerifier`, the fetch and cache of a key set, the leeway, and the rule that reads the subjects and the actor of a call from proven claims. Spec 1 calls it.
- **Spec 4** owns `LocalStorage`, the layout of `.vfs/`, the mapping between a path in the folder and a path in the file system, what is read and what is left out, the record kept for each file of what was last seen on the disk, the pass that compares the folder with the database (whole, and for a given set of paths), the counts it reports, the seam through which progress is reported, and what happens when two processes open one folder. In this spec a change through vfs lands in the database alone.
- **Spec 5** owns everything that watches the disk: how changes are observed on each operating system, the dependency or the code that does it, how events are gathered and handed to spec 4's pass, what happens when events are lost, and the life of the watcher beside the server. It also notices a change to `.vfs/config.toml` and hands it to spec 7.
- **Spec 6** owns the write to the disk: which verbs reach the disk, the order of the database commit and the file write, how a file is replaced whole, what a failed file write does, what happens when the file on the disk changed since vfs last saw it, how vfs's own write is told from a person's so that spec 5 does not read it back, and what has no form on the disk (edges, grants, earlier versions, deleted rows).
- **Spec 7** owns the format of `.vfs/config.toml`, its checking, how a posture table becomes stored postures, how a change is applied to a running server, what a file that does not parse does, and the mechanism behind `--read-only`.
- **Spec 8** owns the `vfs` console script, the two forms of `vfs serve` and every option, the order of work at start, what is printed and where (over stdio the standard output is the protocol), how progress is drawn, the exit codes, and whether the first request is answered before the read of the folder is done.

## Rulings in force

Each was ruled on 2026-12-08 unless dated otherwise. A spec restates the ones it rests on as decisions with their reasons.

Serving.

- `vfs serve` is the one command. `python -m vfs.mcp` does not ship.
- Both transports, stdio and HTTP, are built.
- There is no `mcp` extra. Everything serving needs comes with `pip install vfs-py`.
- One rule on both transports: a caller is named, or the host passed `allow_anonymous=True`. `allow_open` and the inspection of postures at start are dropped. The server adds no rule of its own to the file system's rules.
- Over stdio the caller defaults to `local_mcp`, and no authority has to be given. This replaced the same day's rule that a stdio server is refused without a named caller.
- The `cli` tool's wire argument is `command`. The Python call `fs.cli(line)` is unchanged.
- A reply to `cli` ends `[exit code: N]` on a nonzero exit, answers a silent success with `(no output)`, is cut from standard output before standard error, and carries text alone, with no `structuredContent`.
- The shipped verifier takes `jwks_url` (fetched off the event loop, kept five minutes, fetched again on an unknown `kid` at most every thirty seconds), or `jwks`, or `public_key`, with `leeway` defaulting to 60 seconds.
- The actor of a call is read from `act.sub`, then `client_id`, then `azp`, and is `service:mcp` when the token names none. Groups are never read from a token.
- The client guide documents three clients: Claude Code, Antigravity CLI and Codex.

A served folder.

- `vfs serve` with nothing else serves the folder it is run in, reads it into a database under `.vfs/`, and makes only that folder reachable.
- The database is `.vfs/storage.db`.
- The read of a folder shows its progress as it runs.
- At a later start only files that are new, changed or deleted on the disk are brought in.
- While the server runs, a watcher keeps the database in step with the disk.
- A change a client makes lands in the database and on the disk. It is built in two steps, the database alone first and the full local storage after. The documentation describes the finished behaviour, and these specs build both steps.
- The default posture of a served folder is `read_write`. `--read-only` closes it.
- `.vfs/config.toml` sets the posture at each path, and a change to it applies to the running server.
- The tutorial runs Claude Code with the vfs tool as its only tool.

## Rulings made while the specs were reviewed

Each was checked against the text of the spec that holds it, as that text stands at the review's last re-read.

- Decided 2026-12-08: serving may begin before the config file's `finish`, once the start pass has compared the whole folder. Reason: every call answered between `load` and `finish` holds at most the floor `load` wrote, which is at or below both the stored postures and the file on every path, so no call gets more access than the file gives. Held by spec 7, decision 30; spec 8, decision 14; spec 5, decision 9.
- Decided 2026-12-08: a served folder has no owner floor. `DatabaseStorage` takes `owner_floor: bool = True`, and `LocalStorage` always passes it false itself and takes no such keyword. Reason: with the floor, a file the caller wrote stays open to it after the config file closes its path, so the posture would not be the whole posture the reference page promises. Held by spec 7, decision 31; spec 4, decision 2.
- Decided 2026-12-08: `--read-only` on a folder builds the file system with `permissions="read"` and the storage with `write_files=False`. No file outside `.vfs` is written, every changing verb is refused for every caller, and writes owed by an earlier run stay owed until a start without the option. Reason: no entry in the config file can open a path to writing, and a change a client already made is not lost. Held by spec 7, decision 26; spec 6, decision 33.
- Decided 2026-12-08: no verb makes a row live at a path a rule leaves out, whether the rule is the name `.vfs` or `.git`, the temporary prefix, a `.gitignore` or an `exclude` line; the call is refused `invalid` with reason `left_out`. A file newly left out is deleted from the database and its row stays in the trash, and its restore is refused the same way. Reason: a live row with no file on the disk would put the two out of step. Held by spec 6, decision 20; spec 4, decision 28.
- Decided 2026-12-08: after a change of exclude lines, and in `finish`, every row at a path a rule leaves out, live or deleted, is purged before any posture widens. Reason: a deleted row under a path that widens could otherwise be read or restored from the trash. Held by spec 7, decision 33.
- Decided 2026-12-08: over HTTP both tool lists are served, each at its own address, and `--tools` chooses the list over stdio alone; given with `--transport http` it is refused. Reason: the reference page's `--tools` row says so, and an option that is ignored misleads. Held by spec 8, decisions 9 and 10.
- Decided 2026-12-08: `--db` refuses a served folder's own database, told by its place, a `.vfs` that holds `lock`. Reason: spec 4's pass compares the disk with its record and never with the row, so a row changed through `--db` would never be brought back in step with its file, and the database form takes no folder lock. Held by spec 8, decision 19.
- Decided 2026-12-08: the factory an `APP` names is a plain function; an `async` function is refused. Reason: the reference page says "a function that takes no arguments and returns one", and admitting an `async` function later breaks no `APP`. Held by spec 8, decision 20.
- Decided 2026-12-08: a token's audience must equal, character for character, the served address of the list it calls, one address a list, as `served_address(path, *, host, port, public_url)` builds it. Reason: two addresses are two resources, and a token made for one is refused at the other. Held by spec 1, decision 14.
- Decided 2026-12-08: where watches are placed directory by directory, which is Linux, the watch on a directory is placed before the directory is listed; on macOS and Windows one watch covers the folder. Reason: listing first lost 198 of 2,000 new directories in the probe, and watching first lost none. Held by spec 5, decision 22; spec 4, decision 24, whose walk yields a directory before it lists it.
- Decided 2026-12-08: the Windows-only calls sit in functions under `if sys.platform == "win32"`, left out of coverage, and no workflow runs Windows. Reason: the exclusion follows the tree's practice for code the test process cannot reach, and adding a `windows-latest` leg later is additive. Held by spec 4, decision 12 and its choice 16.

## Choices no ruling settles

Each belongs to one spec, which takes the reversible side and lists it under "Choices to confirm".

| Choice | Spec |
|---|---|
| The eight points of [the research memo](research/2026-12-08-serve-is-buildable-as-ruled-on-the-sdks-low-level-server-and-the-evidence-changes-fifteen-points-of-the-draft.md) that were not ruled, its points 8 to 15: the four arguments `public_url`, `authorization_servers`, `allowed_hosts`, `allowed_origins`; the two addresses as two audiences; resources left out; the deadline as the only stop over HTTP; a `timeout_ms` above the host's refused; one log record per call; server instructions and a mark that loads the tool at start | 1 |
| Whether `vfs.mcp` exports the ASGI application so that a host can mount it in its own | 1 |
| What moving about 28 distributions into the core install costs, and whether any can be left out | 1 |
| What the watcher is built on: a Python package, the `notify` crate inside `crates/vfs-core`, or a polling pass | 5 |
| What two servers on one folder do | 4 |
| What happens to a file that changed on the disk and through vfs between two passes | 6, with 4's record |
| Whether a path newly left out by `.gitignore` or by `[files] exclude` is removed from the database | 4, which decided it for both; 7 supplies the lines |
| Whether the first request waits for the read of the folder or is answered while it runs | 8 |
| Whether `.vfs/` keeps itself out of version control | 4, which owns the layout of `.vfs/` |
| The names `--dir`, `--db` and the `module:name` form, which the pages chose with no ruling | 8 |
| `local_mcp` as the name, over `mcp` | 1 |

Two points of the research memo are superseded by the rulings above and are not open: its point 2, that a stdio server is refused without a named caller, and its point 15, the command's first shape.

## Seams fixed between specs written at the same time

Specs 5, 6 and 7 are written together, after spec 4. Three seams are fixed here so that they agree.

- The watcher's product is a hint and nothing more: a set of paths, a set of subtrees, and one flag that says events were lost. It carries no kind of event. It is handed to spec 4's pass, which looks at the disk and decides what changed. Where spec 4's pass as decided cannot take what the watcher has, spec 5 names the change spec 4 needs, by spec 4's decision number, and does not edit spec 4.
- vfs's own write is told from a person's by spec 4's record alone. After spec 6 writes a file it sets that file's record to what it wrote, so the pass finds the record equal to the disk and does nothing. Spec 5 needs no knowledge of spec 6. Spec 6 owns where a file is staged before it is renamed into place and what the watcher and the pass must leave out because of it.
- The watcher is given one async callable that takes no argument. It awaits that callable after `.vfs/config.toml` is created, changed or removed, and it hands that path to no pass. Spec 7 supplies the callable and owns everything it does.

Spec 8 is written after specs 5, 6 and 7, from their decided entry points.

## Earlier work each spec reads

- Spec 1: [the earlier draft of serve](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), [the `cli` tool at the wire](../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md), the research memo, studies 01, 02, 03, 05, 06 and 07 under [research/studies](research/studies/), and [the spike](spike/).
- Spec 2: [the wire adapter](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md) and its later landings, studies 04 and 05, and `src/vfs/mcp/adapter.py`.
- Spec 3: [the verifier's key set and leeway](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md), [a verified token becomes an authority](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md), study 03 and its experiment, and `src/vfs/mcp/auth.py`.
- Specs 4 to 7: no earlier spec exists. `LocalStorage` is new. The storage protocol is `src/vfs/storage/protocol.py`, and the two storages served today are `src/vfs/storage/backends/sqlite.py` and `postgres.py`. Three studies were written for them: [08](research/studies/08-reading-a-folder-into-an-index-and-finding-what-changed.md) for spec 4, [09](research/studies/09-watching-a-folder-for-changes.md) for spec 5, and [10](research/studies/10-writing-a-change-to-a-database-and-to-a-file.md) for spec 6.
- Every spec: [the folded directories of spec 1](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md). Each of the seven is either carried by one of these eight specs or named under its Scope as out, with where it stays.

## Sentences of the pages the specs change

Built from each spec's "What the docs must say". Line numbers are the pages' as they stand at `c6a16bb4` and this work folder's commits; where a spec gives another number, the real one is used and the spec's is noted. Where two specs word one sentence, both rows are listed and the last column says which stands by the owner rule.

### [The MCP Server](../../documentation/reference/mcp-server.md)

| Line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| 33 | `vfs serve [--dir FOLDER] [--read-only] [--tools cli\|verbs] [--as NAME]` | `vfs serve [--dir FOLDER] [--read-only] [--poll] [--tools cli\|verbs] [--as NAME]` | 8, item 1 |
| 37 | `[--issuer URL] [--audience NAME] [--jwks-url URL] [--public-key FILE]` | `[--issuer URL] [--audience URL] [--jwks-url URL] [--public-key FILE]` | 8, item 1 |
| 46 | The `--db` row: "A database the command opens and serves as it is." | Add: "A served folder's own `.vfs/storage.db` is refused; serve the folder with `--dir`." | 8, item 2, which says line 45 |
| 47 | "The name is an `AsyncVirtualFileSystem`, or a function that takes no arguments and returns one." | Built as written; an `async` function is refused. After the table, add: "`APP` is imported with the current folder first on Python's path, so it runs that folder's code as `python app.py` would. Run it only in a folder whose code you trust." | 8, item 9 |
| 51 | The `--dir FOLDER` row: "The folder to serve, for a client that does not start the server in it." | Add: "With no `--dir`, the command refuses to serve your home folder or the root of the disk; name either with `--dir` to serve it." | 8, item 2 |
| 52 | The `--read-only` row: "Serve the folder with no writing at all, whatever its config file says." | Add: "Changes a client made before the server was restarted with this option stay in the database, and reach their files at the next start without it." | 6, item 11 |
| 52 | The same row. | Add: "For a folder alone." | 8, item 2; adds to spec 6's sentence |
| after 52 | None. | A new row, `--poll`, default off: "Compare the folder on a timer instead of watching it, for a folder on a network drive or where the system's watch limit is too low. For a folder alone." | 8, item 2; 5, item 6 asks for it |
| 53 | The `--tools` row: "Over stdio, which tool list is served. Over HTTP both are served, each at its own address." | Built as written. Add: "Given with `--transport http`, it is refused. A file system that offers no verb tool is served at `/mcp` alone." | 8, item 2. Spec 1, item 21, words a change to this row only if spec 8 kept one audience, which it did not |
| 55 | The `--transport` row: "The transport." | Add: "A folder is served over stdio alone." | 8, item 2 |
| 57 | The `--host` row: "The network address the HTTP server listens on." | Add: "An IPv6 address is written without brackets, as `::1`. `::` listens on IPv6 alone, and `0.0.0.0` on IPv4 alone." | 1, item 22 |
| 60 | "`--issuer`, `--audience` \| none \| The issuer and the audience a token must carry." | Two rows. `--issuer`, none: "The issuer whose tokens are accepted. Give it with `--jwks-url` or `--public-key`." `--audience`, default "the address of each tool list served": "The address a token must be for. Left out, it is the public URL followed by `/mcp`, and by `/mcp/verbs` when the verb tools are served. Given, it may be repeated, and it must name every address served and nothing else." | 8, item 2. Stands: spec 8 owns every option |
| 60 | The same row. | "`--audience` \| derived \| The audience a token must carry. Given more than once, a token that carries any one of them is accepted. Left out, it is the public URL followed by `/mcp`, and by `/mcp/verbs` when the verb tools are served." | 1, item 21. Differs from spec 8 on a repeated value; spec 8's wording stands |
| 63 | The `--authorization-server` row: "The server a client signs in at, named in the document a client reads to find it." | Add: "It may be repeated." | 8, item 2 |
| 66 | "The command writes to standard error when it starts, ... and it writes its log there too." | Add: "It shows warnings and errors, and one line for each tool call." | 8, item 3 |
| 75 | "A setting that cannot work is refused ... The command exits with status 2." | Add: "A start that fails for another reason, such as a folder another server holds, a database that cannot be reached or a port that is taken, exits with status 1. A server that stops on its input's end or on Ctrl+C exits with status 0." | 8, item 4 |
| 79 | "A symbolic link that points out of the folder is not followed." | "A symbolic link is not followed and is not read, wherever it points." | 4, item 1 |
| 79 | The same sentence. | Add: "Nothing is written through a symbolic link: a change to a path where a link stands is refused, and a folder replaced by a link while VFS writes into it is not followed. On Windows, a folder replaced by a link or a junction in the instant VFS writes into it can be followed." | 6, item 4; follows spec 4's sentence and does not contradict it |
| 81 | "It holds `storage.db`, a SQLite database with a row for each file, and a `.gitignore` that keeps the database out of version control." | Add: "and a `lock` file that keeps a second server off the same folder". | 4, item 6 |
| 81 | The same sentence. | Add: "and a `tmp` folder, where VFS writes a file before moving it into place". | 6, item 3; adds to spec 4's |
| 83 | "**The disk and the database are kept in step, in both directions.**" | The heading stands. Beneath the table, four sentences: "If a file changed on the disk after VFS last read it, a client's change to that file is refused once: VFS reads your version in, and the client reads it and tries again." "A path that VFS does not read, such as one under `.git` or one a `.gitignore` leaves out, cannot be changed or restored through VFS while it is left out; once the line that leaves it out is gone, a file deleted that way can be restored." "VFS keeps a file's content and whether it is executable. A file it replaces keeps its permission bits, and loses its extended attributes and its other hard-linked names." "A save that lands in the instant VFS is moving its own copy into place, well under a millisecond in the runs measured, is replaced by VFS's copy." | 6, item 2 |
| 88 | "Files that are new, changed or deleted on the disk are brought in, and nothing else is read again." | "Files that are new, changed or deleted on the disk are brought in. A file whose size, time and place on the disk are as they were is not opened." | 4, item 2 |
| 89 | "The server watches the folder and brings the change in within moments." | "The server watches the folder and brings the change in within moments: about a fifth of a second after a save. A file that is written without pause, such as a log, is brought in every few seconds at first and then every two minutes, and its last state at most two minutes after its last write. On a network drive, or where the operating system will not watch every folder, the server compares the folder on a timer instead, and a change waits for the next comparison. On Windows a folder that is renamed or moved can send no notice; what it holds is brought in at the next full comparison, which on a large folder can be the next day." | 5, item 1 |
| 90 | "The change is made in the database and on the disk." | "The change is made in the database and then in the file on the disk. If the file cannot be written, because the disk is full or the folder is write-protected, the call still succeeds, its answer carries a warning, and VFS writes the file at its next check. Through the `cli` tool the warning is printed on the line's standard error, and the line still exits 0." | 6, item 1 |
| after 90 | None. | Add: "A file deleted through VFS is removed from the disk and kept in the database, and `restore` writes it back. Links between files, permissions granted in VFS and earlier versions live in the database alone." | 6, item 7 |
| after 90 | None. | Add: "On a disk that does not tell names apart by case, as macOS and Windows do not by default, a client cannot create a file whose name differs from an existing file's only in case; it can rename a file to change only its case." | 6, item 12 |
| after 90 | None. | Add: "One server serves a folder at a time. A second `vfs serve` in the same folder stops at once with a message that names the first." | 4, item 7 |
| after 90 | None. | Add: "One server serves a folder at a time. A second `vfs serve` in the same folder stops at once:" followed by the two lines of spec 8's decision 18. | 8, item 4; the same sentence as spec 4's with the lines shown, and spec 8 owns what is printed |
| after 90 | None. | Add: "On Linux the server takes one watch for each folder it reads, and the system limits how many a user may hold. The server takes at most half of that limit, so that an editor and other programs keep theirs. When it would need more, it says so once in its log, gives back every watch it holds, and compares the whole folder on a timer. Raise `fs.inotify.max_user_watches` to more than twice the number of folders and start the server again to watch every folder." And one sentence that folders left out of the read are not watched. | 5, item 4; spec 8, item 11, gives the log words |
| after 90 | None. | Add: "If the folder is deleted, renamed or unmounted while the server runs, the server brings nothing in, deletes nothing, and says so in its log. It goes on answering from the database as it was. It picks the folder up again if the same folder returns, and otherwise must be restarted." | 5, item 5 |
| 94 | "It counts the files first, so the report can say how many are left." | "On a first start it counts the files first, so the report can say how many are left. A later start knows the count from the last one." | 8, item 5 |
| after 96 | "In a terminal, the report is one line that is redrawn in place: a bar, the files done out of the total, the share as a percentage, and the files read each second." | Add: "The bar counts the files as they are read. When it is full the command builds the search index, which it reports on one line with no count, and on a first start that step takes most of the time." | 4, item 3 |
| after 96 | The same paragraph. | Add: "The bar moves each time a batch of up to 5,000 files is written. When it is full, the command builds the search index, which it shows with the time it has taken and no count; on a first start that step is most of the time." | 8, item 6. Differs from spec 4 in its first sentence; spec 8 owns how progress is drawn, and its wording stands |
| 98 to 101, 105 to 109 | The two samples, a bar at "1,240 of 2,032 files" and plain lines ending "indexed 2,032 files ... in 6.4s". | A folder of 98,210 files: the bar line "60,000 of 98,210 files  61%  1,104 files/s"; the plain lines "vfs: indexing 55,000 of 98,210 files (56%)", "vfs: building the search index", "vfs: indexed 98,210 files into .vfs/storage.db in 7m 55s". | 8, item 6 |
| 103 | "It writes a plain line every few seconds instead." | "It writes a plain line at most every five seconds instead, and one line when it starts to build the search index." | 8, item 7 |
| 111 | "shows the bar only when there is enough to bring in that it takes time." | "shows the bar only when the check takes more than a second." | 8, item 8 |
| 117 | "**The server answers its first request when indexing is done.**" | "**The server answers its first request once every file has been read into the database.** It builds the search index after that, while it answers; until the index is built a search reads the files it does not cover, so its answers are the same, only slower. A client gives a server it starts a limited time to become ready, often 30 seconds, and a first read of tens of thousands of files can take longer than that. So for a large folder, run `vfs serve` once in a terminal, watch it finish, and stop it. The client's own start then finds the database in place and is ready in seconds." | 8, item 9 |
| 121 | "The command reads every file under the folder except three kinds: the `.vfs` folder itself, a `.git` folder, and whatever a `.gitignore` file in the folder leaves out." | "The command reads every file under the folder except: a folder named `.vfs` or `.git` at any depth; whatever a `.gitignore` file inside the folder leaves out, the folder's own and any in a folder below it; and a file it cannot read as a file, which is a symbolic link, a device or socket, a file it has no permission to open, a file whose name VFS cannot hold, and a file larger than SQLite stores as one value, 1 GB. The files it could not read are counted in the report." And one sentence that a `.gitignore` above the folder and git's own exclude files are not read. | 4, item 4 |
| 121 | "A file that is text is kept as text, and any other file is kept as bytes." | Add: "A file is text when all of it is UTF-8 and it holds no NUL byte." | 4, item 5 |
| 121 | None. | Add: "On Windows, a name that Windows would open as a device or under another spelling, such as `con.txt` or a name ending in a dot, is not read." | 4, item 11 |
| 121 | None. | Add the second sentence of spec 6's item 2, a left-out path cannot be changed or restored, or a link to it. | 6, item 5 |
| 125 | "A folder is served to one caller, `local_mcp`, a principal of kind `service` that holds no grant. So it holds exactly what everyone holds" | Stays, and is made true. Add: "In a served folder the shell's `grant` and `revoke` are refused, and no file has an owner, so a file the caller wrote is closed to it when the config file closes its path." | 7, item 7 |
| 125 | The same paragraph. | Add: "Start with `--as NAME` to serve the folder to a person of that name, with `local_mcp` as the program acting for them." | 8, item 10 |
| 143 | The `[posture]` row: "A key is a path in the served folder" | Add: "A key is an absolute path in quotes, such as `"/runbooks"`, and is not a pattern. A table or key the server does not know is an error." | 7, item 4 |
| 144 | The `[files] exclude` row: "Further files to leave out of the database, in the patterns a `.gitignore` file uses." | Add: "After a change to this list the server checks the whole folder again, and access the file widens applies when that check is done. A file the list leaves out is also removed from the trash, so it cannot be restored through the server." | 7, item 5 |
| 146 | "The server watches the file, and a saved change applies to the next call." | "The server watches the file, and a saved change applies within moments." | 7, item 1; spec 5, item 2, takes spec 7's words and adds only that the change is handed on a fifth of a second after the save's last write |
| 146 | "A file that does not parse, or names a level that does not exist, changes nothing: the server keeps the settings it had and logs the error." | Stays. Add: "At start, a config file with an error stops the command, which says where the error is." | 7, item 2 |
| 146 | None. | Add: "An empty config file changes nothing on a running server; delete the file to go back to the default. A change that gives more access applies once the file has stayed the same for two seconds, so a file saved in pieces never opens more than you meant." | 7, item 9 |
| 148 | "Each time the file changes, the server sets the postures it lists and removes any it no longer lists." | "Each time the file changes, the server sets the postures it lists, and a path it no longer lists goes back to the level of the nearest folder above it that is named." | 7, item 3 |
| 150 | "It serves the folder with every verb that changes something turned off" | "It refuses every verb that changes something, for every caller" | 7, item 6. Spec 6, item 11, calls the sentence buildable as written; spec 7 owns `--read-only`, and its wording stands |
| 181 | "`"verbs"` is every verb the file system offers" | "`"verbs"` is every verb tool the file system offers" | 2, item 6 |
| 182 | The `host`, `port` row: "Where the HTTP server listens." | The IPv6 sentence of the line 57 row. | 1, item 22 |
| 183 | The `public_url` row: "Left out, it is `http://` followed by the host and port." | Add to the `host` row: "A host of `0.0.0.0` or `::` needs `public_url`." And to the `authorization_servers` row: "It needs a `token_verifier`." | 1, item 11 |
| 187 | "These are the cases." | Spec 1's decision 8 table of fourteen rows, or "among the cases". | 1, item 5 |
| 199 | "An authority built with `Authority.on_behalf_of` keeps the actor it names." | "An authority that names an actor who is not one of its subjects keeps that actor." | 1, item 19 |
| 211 | "An actor named by `client_id` or `azp` is of kind `service`." | "An actor read from a token is always of kind `service`." The claims table gains `kind`, the subject's kind, `user` or `service`, and `user` when absent. | 3, first and second items |
| 211 | "A value that cannot be a principal's name, such as one longer than 255 characters, is passed over, and the actor is `service:mcp`." | "A value that cannot be a principal's name, such as one longer than 255 characters, is passed over and the next claim is tried. When none is left, the actor is `service:mcp`." | 3, first item |
| 211 | None. | Add that a grant made over HTTP names the actor, the client or `service:mcp`, as the one who granted it. | 3, the additions |
| 237 | The `jwks_url` row: "The keys are fetched off the event loop, kept for five minutes, and fetched again when a token names a key the verifier has not seen, at most once in 30 seconds." | Stands. Add: "Keys prove tokens for five minutes after they were fetched, and are fetched again from four minutes on while calls arrive. A key the issuer stops publishing stops proving tokens within five minutes. While the issuer's key endpoint does not answer, every token is refused once the keys are five minutes old. The URL is `https`; `http` is accepted for the machine's own address alone." | 3, the additions |
| 240 | The `leeway` row: "The default is 60." | Add that it is from 0 to 300 and applies to `exp`, `nbf` and `iat`. | 3, the additions |
| 242 | "Exactly one of `jwks_url`, `jwks` and `public_key` is given." | Add that a token that names a key by `kid` is proved by that key alone, and a token that names none only when the set holds one key. | 3, the additions |
| 244 | "A token for the `cli` tool carries the audience `<public URL>/mcp`, and a token for the verb tools carries `<public URL>/mcp/verbs`." | Built as written. Add: "The audience must equal the address character for character, with no trailing slash. A host that serves both lists gives the verifier both audiences, and a token made for one address is refused at the other." | 1, item 4 |
| 283 | "30,000 unless its host set another" | Names the budget: the shell page's row becomes "Milliseconds from the line's start to its end, its verbs included (`deadline_ms`) \| 30,000". | 1, item 12 |
| 311 | "A line's output that is not text, such as an image, is not sent. The reply names the path and the size, and the model reads the file another way." | "A line's output that is not text is sent as text with a replacement character for each byte that is not one. Read such a file with a verb tool." Or the sentence is removed until the capture is specified. | 1, item 8 |
| 315 | "A verb the file system does not offer, such as `search` with no embedder, is not listed." | "A verb the file system does not offer, such as `exec` where no storage runs anything, is not listed. A default file system lists eighteen tools." | 2, item 1 |
| 315 | The list of verbs, with `chmod`. | Add: "On a served folder, `chmod` sets or clears the file's execute permission for everyone who can read the file." | 6, item 6 |
| 317 | "less the ones only a host may pass: `authority` is the request's caller and cannot be sent." | Add: "`mkedge` takes no `provenance`: an edge made over MCP is recorded with the provenance `agent`. Bytes are sent as base64, a set as an array, and a pair as an object." And: "A `limit` above 1,000 is lowered to 1,000 for `ls`, `tree` and `glob`, and refused for `search` and `traverse`." | 2, items 4 and 9 |
| 317 | "The reply's text is the text the verb's answer prints, cut to the same 32,768 characters" | "The reply holds the first rows of the answer whose text fits in the same 32,768 characters, and never part of a row. From revision 2025-06-18 it also carries exactly those rows as `structuredContent`. A reply that leaves rows out gives the key of the next page or says how many it left out. `ls`, `tree` and `glob` return at most 1,000 rows and a key, and `after` with that key returns the next rows. A file too long for one reply is read in parts with `range`, and a `grep` of a file with more matching lines than one reply holds is narrowed with `max_count`." | 2, item 5 |
| 321 | "No tool changes access or mounts." | "No verb tool changes access or mounts." | 2, item 3; spec 1, item 14, gives the same words |
| 321 | None, under "The `cli` Tool". | Add: "A line may run `grant` and `revoke`, and the file system admits each where the caller holds `read_write`. A host that must serve no tool that changes access serves the verb tools alone." | 1, item 14 |
| 321 | "`grant`, `revoke`, `set_posture`, `add_member`, `add_mount` and `destroy` are a host's calls and are never served." | "`grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` and `destroy` are a host's calls and are never served, and neither is any call that adds or removes a mount." | 2, item 2 |
| 339 to 347 | The table of statuses. | Add rows: 202 for a notification, 404 for a path that is not served, 406 for an `Accept` header that takes no JSON, and 400 for a content type that is not JSON, for a 2026-07-28 request whose headers and body disagree, and for an unknown tool on 2026-07-28. | 1, item 9 |
| 342 | The 400 row: "its subject is a reserved name such as `system`, or is not a name at all." | Add: "or its `scope` or `kind` claim is not one the server can read." | 3 |
| 349 | "the header also names a document, served at `/.well-known/oauth-protected-resource/mcp`" | Add: "and at `/.well-known/oauth-protected-resource/mcp/verbs` for the verbs address". | 1, item 10 |
| 362 | "Over stdio, a client's cancel stops a line between its commands, and a write that has begun is finished first." | "Over stdio, a client's cancel stops a line, and a write that was under way has changed nothing or has landed whole." | 1, item 6 |
| 362 | "A line that has started runs to its end or to its deadline." | Add, for a `cli` line: "A call that is waiting on the database when the deadline passes ends when that wait ends." | 1, item 7 |
| 362 | "The deadline is what stops a call." | Add: "A call of a verb tool runs under the same deadline. A call that passes it is stopped and answered as timed out, and a change it was making has landed whole or not at all; the reply says the change is in doubt." | 2, item 8 |
| 370 | The Limits row "A line's deadline \| 30 seconds, or what the host set". | "A call's deadline". Add three rows: the rows of one listing page, 1,000; the rows of one reply, 10,000; the structured answer, 4 MiB. | 2, item 7 |
| 377 | "The Log". | Add: "A call that is cancelled leaves its record too, with the outcome `vfs.cancelled`." And that the verifier writes a warning to `vfs.mcp.auth` when a fetch of the keys fails, and at debug level one word for why a token was refused. | 1, item 20; 3, the additions |
| 385 | "The name and version the client reports for itself, where its revision sends them." | Add that over HTTP in the four older revisions a request carries no client name, so the field is `-` there. | 1, item 13 |
| 393 | "What the Server Leaves to Others". | Add: "It sends no CORS header, so a client that runs inside a web page cannot call it." | 1, item 15 |
| none | Nothing on a second signal. | Add, on stopping: "A second signal changes nothing: the stop that the first one began runs to its end." | 1, item 20 |
| none | Nothing on exit statuses beyond line 75. | A table of the statuses 0, 1 and 2 under "The `vfs serve` Command". | 8, item 18 |

### [Serve a Folder over MCP](../../documentation/tutorials/serve-a-folder-over-mcp.md)

| Line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| 48 | "vfs: indexed 3 files into .vfs/storage.db in 0.1s" | Built as written, as a sample; the measured three-file start took 0.24 seconds, and spec 8's probe printed "in 0.2s". | 4, item 8; 8, item 12 |
| 56 | "On a folder of thousands of files it fills as the files are read" | "On a folder of tens of thousands of files it fills in steps of up to 5,000 files as they are read" | 8, item 12 |
| 56 | "A later start reads only what changed." | Built as written. | 4, item 8 |
| 84 | "The server finds `.vfs/storage.db` already there, checks it against the folder, and is ready at once." | "is ready within a second or two" | 8, item 12 |
| 135 | "**The agent's change is in your file.** VFS wrote it to the database and to the disk, so the two agree." | Built as written; the limits are the reference page's. | 6, item 8 |
| 149 | "a file you add, change or delete is brought into the database within moments." | Built as written. | 5, item 3 |
| 163 | "**The running server picks the change up as soon as you save the file.**" | "The running server picks the change up within moments of the save." | 7, item 10 |
| 170 to 172 | The step 6 output. | Built as written. | 7 |

### [Serve Many People over HTTP](../../documentation/how-to/serve-many-people-over-http.md)

| Line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| 62, 93 | `audience="https://files.example.com/mcp",` | `audience=["https://files.example.com/mcp", "https://files.example.com/mcp/verbs"]`, or `tools="cli"`. | 1, item 4; 8, item 13 repeats it |
| 97 to 104 | The `serve` call, with no `authorization_servers`. | Add `authorization_servers=["https://login.example.com/"]` here and in "Serving Callers with No Name", or the 401 of lines 144 to 147 names no metadata document. | 1, item 1 |
| 112 to 114 | `vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/`, under the Python program. | Show the line under the `vfs serve` command, and say of the program that it logs its start on the `vfs.mcp` logger. | 1, item 2 |
| 112 to 114 | The same line. | Move it under the command as `vfs: serving https://files.example.com/mcp (cli) and /mcp/verbs (verbs), callers named by tokens from https://login.example.com/; everyone holds none at /`, and say the same of the program. | 8, item 14. Differs from spec 1 in the line's end; spec 8 owns what is printed, and its line stands |
| 124 | `--audience https://files.example.com/mcp \` | Drop the line, so the command derives both addresses, and add: "The command takes the audiences from `--public-url`: a token for the `cli` tool is for `https://files.example.com/mcp`, and one for the verb tools is for `https://files.example.com/mcp/verbs`. It names the issuer as the server a client signs in at, unless `--authorization-server` names another." | 8, item 13, which says lines 118 to 126; spec 1, item 21, also admits the option given twice, which spec 8's rule accepts |
| 130 | "The proxy must pass the `Authorization` header through unchanged." | Add that it must also pass `Host` through, or the host the proxy sends is named in `allowed_hosts`; a proxy that rewrites `Host` gets 421 for every request. | 1, item 3 |
| 172 to 173 | The two `INFO vfs.mcp call ...` records. | Built as written for the command. Add: "`vfs serve` writes them to standard error. A program that calls `serve` shows them once it sets up logging." | 8, item 15 |

### [Connect an MCP Client](../../documentation/how-to/connect-an-mcp-client.md)

| Line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| 33 | "This command fetches VFS and runs it, and works from any folder." | Add: "The first run downloads VFS and what it needs, which can take longer than a client waits for a server to start; run the command once in a terminal first." | 8, item 17 |
| 154 | "The agent sees the wrong files, or a `.vfs` folder appears somewhere you did not expect" | "The agent sees the wrong files, a `.vfs` folder appears somewhere you did not expect, or the server's log says the current folder is your home folder", with the fix "Name the folder with `--dir`". | 8, item 16 |
| 151 to 159 | The table of causes. | A new row: "The server fails to start, and its log says the folder is already served by another process \| Another session of the client, or a server you started, serves the same folder \| Stop the other server or close the other session, or serve another folder." | 8, item 16 |

### [How VFS Is Served over MCP](../../documentation/explanation/how-vfs-is-served-over-mcp.md)

| Line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| 21 | "An edit an agent makes is written to the database and to the file" | Built as written. | 6, item 9 |
| 23 | "The rest of the disk is not in the database" | Add: "and a write never follows a symbolic link out of the folder". | 6, item 9 |
| 51 | "**Over MCP the two are never the same**" | "Over MCP a person is never recorded as the actor." | 1, item 16; spec 3 gives the same words |

### Other pages

| Page and line | The sentence today | The wording the spec gives | Spec, item |
|---|---|---|---|
| [access-levels.md](../../documentation/reference/access-levels.md), 48 | "A named caller owns each file it creates." | "A named caller owns each file it creates, except in a served folder, where no file has an owner." | 7, item 8 |
| access-levels.md, 52 | "A file written by the system, or by a caller with no name, has no owner." | "A file written by the system, by a caller with no name, or in a served folder, has no owner." | 7, item 8 |
| [shell.md](../../documentation/reference/shell.md), 235 | "Seconds from the line's start to its end, its verbs included \| 30" | "Milliseconds from the line's start to its end, its verbs included (`deadline_ms`) \| 30,000" | 1, item 12 |
| [python-api/authority.md](../../documentation/reference/python-api/authority.md), 31 | "The verifier is optional. It needs the `vfs-py[mcp]` extra, which brings PyJWT, and it lives in `vfs.mcp`:" | "The verifier comes with `vfs-py` and lives in `vfs.mcp`:" | 1, item 17; 3 rewrites "From a Verified Token" |
| [python-api/results.md](../../documentation/reference/python-api/results.md), 43 | "`rebuild`, `refresh` \| `Maintenance`" | "`rebuild`, `refresh`, `index` \| `Maintenance`", followed by a row "`scan` \| `Scan` \| the counts of what a read of a folder found, and its skips". | 4, item 10 |
| python-api/results.md, 46 | "`rebuild`, `refresh` and `holds` are methods of a storage backend, and no verbs of the file system." | "`rebuild`, `refresh` and `holds` are methods of a storage backend, `scan` and `index` are methods of `LocalStorage`, and none is a verb of the file system." | 4, item 10 |
| python-api/storage.md, results.md, errors.md | No entry. | `LocalStorage` and `FolderWatcher` in storage.md; `Scan`, `ScanReport`, `ScanSkips` and `ScanProgress` in results.md; `FolderInUseError` in errors.md. | 4, item 9; 5, item 7 |

Docstrings each spec rewords are listed in its own "What the docs must say": spec 1, item 18; spec 3, its last paragraph; spec 6, item 10; spec 7, its last paragraph; spec 8, item 19.

## Choices to confirm

The table is ordered by how much of the build would have to be redone if the other side were taken, largest first; a choice whose other side is additive comes last.

| Spec and choice | The choice | Side taken | The other side, taken later |
|---|---|---|---|
| 7, 15 and 16 | The owner floor of a served folder | No floor, and a created row records no owner | Rows written meanwhile carry no owner, so turning the floor on gives no one those files; both access pages change back |
| 5, 1 | What the watcher is built on | `notify` 9.0.0 in the extension | The watcher, its crate, its build jobs and its tests rewritten on `watchfiles` |
| 1, 3 | The serving dependencies | `mcp` and 23 distributions in the core | The protocol written here over `mcp-types`, every handler moved |
| 4, 1 | Two processes on one folder | The second is refused with `FolderInUseError` | Specs 5 and 6 redesigned for two watchers and two writers to the disk |
| 6, 20 | How the disk is changed | Every call relative to a parent descriptor, opened with no link followed | The disk step rewritten on full paths, which landed outside the folder in five of five probes |
| 8, 1 | When the first request is answered | When every file is a row | The admission point, the progress drawing and the page's sentence move; after the index fails a client's start past about 6,000 files |
| 6, 3, 4 and 5 | A file changed on the disk and through vfs | Refused even with no `vid`, brought in before the answer; the disk kept when both changed | The conflict path, its error and its tests rewritten |
| 4, 2 | A path newly left out | Deleted from the database, kept in the trash | Spec 7's purge and spec 6's `left_out` refusal rebuilt around rows that stay |
| 6, 12 | Where the mark is written | Overriding `_mutate` under a context variable | One more commit a call and a mark for refused calls |
| 6, 10 and 11 | File work's threads and chunk | One thread, 64 files a chunk | A pool shared with reads and a longer hold of `_disk_lock` |
| 5, 2 | The crate's place | A workspace member beside `vfs-core` | The module folded into `vfs-core`, every grammar built by the three-system test |
| 5, 3 and 12 | Linux watches | One a directory, each before its listing | One recursive registration: less code, a watch for every left-out directory, lost directories |
| 7, 5 | `--read-only` | The permission map, verbs listed | `deny_ops`, verbs dropped from the list, another refusal message |
| 7, 11 | Where `postures` and `set_postures` live | Operations of `DatabaseStorage` | Private to `LocalStorage`, the Postgres leg untested |
| 7, 1 | An entry taken out of the file | Restated, not removed | A storage verb that deletes an everyone row, and a change to how a mark is read |
| 7, 17 and 18 | Widening | Purge first; wait two seconds of quiet | Older deleted rows left open, or a save in pieces opens the folder for a moment |
| 6, 7 | A write-protected file | Refused `read_only` for every verb | Replaced as a rename can, the refusal and its tests dropped |
| 6, 1 | Flushing | Every file and changed directory | A constant; old bytes may return after a power loss |
| 6, 2 | The body for the disk step | Read back from the database | Carried from the call, with a rule for two calls on one path |
| 6, 13 and 18 | The stamp and a record changed within a clock step | Staging time less one nanosecond; left owed `just_changed` | The true time; a coarse clock lost 1,988 of 2,000 saves on the other side of 18 |
| 6, 14 | A move | A rename on the disk | A write and a removal, losing all but the bytes |
| 6, 19 | A name the disk folds to another | Refused `exists`; a case-only move is a rename | Refused `conflict` with nothing brought in |
| 6, 21 | A directory with a left-out path below it | Refused whole | A part restored, unlike the tree's `restore` |
| 6, 8 | A directory still holding files vfs does not carry | Stays on the disk with a warning | A refusal before the commit, the subtree listed in the transaction |
| 4, 8 | A file changed through vfs and on the disk, before spec 6 | The disk wins | Kept vfs's body with a warning; replaced by spec 6 anyway |
| 4, 3 | `.vfs/.gitignore` | Three lines | One line, `*` |
| 4, 5 | The record's change time | Not kept | Git's default, every file read again after a backup tool passes |
| 4, 9 | The batch | 5,000 files | 10,000, the writer held twice as long |
| 4, 10 | `scan` and the index | `index=True` by default | The index left to each caller |
| 4, 11 | Identity at the open on Linux and macOS | Not compared | Every editor save in the gap skipped as `changing` |
| 4, 13 and 15 | Case folding | `str.casefold()`; the root's test stands for the folder | The file system's own table; a test a directory |
| 4, 14 | The execute bit | Decided by platform | One probe file a mount |
| 4, 6 | A decomposed name | Read under its composed form | Skipped, leaving out accented names on a Mac |
| 4, 7 | Left-out names | `.vfs`, `.git` and the prefix at any depth; dot files read | The root's `.vfs` alone |
| 4, 12 | `COM0` and `LPT0` on Windows | Refused | Taken, as Python 3.13's `ntpath.isreserved` |
| 4, 16 | Windows | No gate runs it | A `windows-latest` leg, additive |
| 5, 4 | A folder that is gone | Keep answering from the database | Exit, or refuse every call with a gate in `LocalStorage` |
| 5, 5, 6 and 7 | Passes after a config change, `start` and the index | Spec 7's callable runs the pass; `start` runs the first; the index a minute apart | A second walk; the order left to the caller; an index pass every save |
| 5, 8 | A network drive | Detected on Linux alone | Platform code in the crate |
| 5, 10 | At the watch limit | Every watch given back, then polling | Part watched, part polled |
| 5, 11 | A path that keeps changing | Spaced to two minutes | No spacing, 86,400 reads a day for a log |
| 5, 13 | A Windows directory rename with no event | Waits for the next whole pass | A directory compared again for every file added |
| 5, 9 | The figures | Named constants | A constant changed |
| 2, 1 | What a verb's structure holds | The rows the text shows | Every row to 4 MiB, a wider reply |
| 2, 3 | A listing page | 1,000 rows, a higher `limit` lowered or refused | No maximum, another size, or a refusal |
| 2, 9 | A verb call's deadline | The line's `deadline_ms` | A budget of its own, or none |
| 2, 10, 11 and 12 | How a reply is cut | The first 10,000 rows, never part of a row, bounded by weight | Another number, a part row, or one drawing a row |
| 2, 4 and 5 | Hints | Destructive false for `mkdir`, `restore`, `copy`; `exec` open world | Every changing tool destructive; `exec` closed |
| 2, 7 and 8 | Parameter wording and edge provenance | Fourteen `doc` lines reworded; `agent` | Left as they are; `user` with no actor |
| 1, 4 | A token at the other address | Exact audience check | No check; a token good at both |
| 1, 7 | A cancel over stdio | No shield | A shield in the shell host; no reply or signature changes |
| 1, 18 | Tool lists | Fixed at start | Read for each list; `ToolList.names` becomes a function |
| 1, 21 | The stream cut in `render.py` | `fit_streams` beside its helpers, the held count raised | The cut moved to its own module |
| 1, 22 | `::` | IPv6 alone | Both families where the platform can |
| 1, 12 | `deadline_ms` | A shell budget | An argument of `serve`, one fact with two owners |
| 1, 15 to 17, 19 and 20 | Reply and stop details | `(no output)` for every `Run`; standard error's head kept; list lifetime zero; a second signal changes nothing; a cancel leaves a record | Each a constant or a branch |
| 1, 9 | Log records | One a call, none for a refusal | A record a refused request, written at will by any sender |
| 1, 1, 5, 6, 8, 10, 11, 13 and 14 | The memo's points and their kin | As the page has them | Each is additive or a refusal that can be lifted |
| 1, 2 | The ASGI application | Not exported | Exported, additive |
| 3, 1 | How long a key set proves | Five minutes from the fetch, endpoint up or down | A set that proves past five minutes while the endpoint is down |
| 3, 3 | One door with a keyword | `default_actor=` | A second door, split out later |
| 3, 2, 4 to 9 | The verifier's smaller rules | `http` refused off loopback; the next claim tried; `act` of kind `service`; ASCII ids; `kind` read; no fetch at start; `granted_by` is the actor | Each additive, or changes only a recorded field |
| 7, 2 to 4, 6 to 10, 12 to 14, 19 | The file's checks and the apply | Unknown keys and patterns refused; 64 KiB cap; grant verbs masked; host postures overwritten; broken file stops the start; whole pass with the index; `ERROR`; link refused; checked before step 1; the callable's pass; the time test | Each relaxed or widened later with no file breaking |
| 8, 13 | The landing | Four cuts | One landing after all seven specs |
| 8, 2 and 18 | `--audience` and `--tools` over HTTP | Exactly the addresses served; `--tools` refused | Serve the lists the audiences name; honour or ignore `--tools` |
| 8, 15 and 16 | A failed start pass; the serving line | Exit 1; the line after the start pass | Serve a part folder as whole; the line before the summary |
| 8, 19 | A served folder's database | Told by its place | Opened and inspected first |
| 8, 4, 5 and 7 | Package, parser and log | `vfs.console`, `argparse`, fixed log | A rename of one line; `click`; a `--log-level` option |
| 8, 3, 6, 8 to 12, 14 and 17 | The remaining options | Home and root refused; 0 at every stop; folder over stdio; `--read-only` and `--db` narrow; async factory refused; the command closes an `APP`; no `--schema` or `--leeway`; last value kept | Each additive, or one branch |

## Not run anywhere

Merged from each spec's "Not checked" and each review. Nothing below was run by a probe, a test or a reader.

- The Postgres legs: spec 2 (no engine leg), spec 7 (`postures`, `set_postures`, the purge and the floor off ran on SQLite alone); every spec's statements on Postgres.
- macOS: specs 1, 4, 5, 6 and 7. Every probe ran on Linux.
- Windows: specs 1, 4, 5, 6, 7 and 8, including the lock through `msvcrt`, the opener's junction check, signals, `realpath` across drives, and how often a directory rename sends no event.
- A disk that folds case, and a FAT disk: specs 4, 5 and 6. The kernel here lacks `CONFIG_UNICODE`.
- A network file system, and a real NFS, SMB, 9p, virtiofs, FUSE, WSL or Docker Desktop mount: specs 4, 5, 6 and 7.
- The flush where it is honoured: spec 6, whose `c_flush.py` is owed before decisions 9, 17 and 31 are final.
- IPv6 sockets: spec 1. The machine opens none, errno 97.
- The `notify` crate on the wheel's five targets, a linked build of the extension with it, `cargo test -p vfs-core`, clippy over four members, and the release wheel's size: spec 5.
- `LocalStorage`, `FolderWatcher`, `FolderConfig`, `scan`, `index` and `entered_directories` as code: specs 4, 5, 6 and 7. None exists; probes stood in.
- The storage conformance suite over a `LocalStorage`: spec 4.
- The whole suite, `scripts/ci.sh` and `scripts/docs.sh check`: every spec.
- A real `fs.cli` behind the HTTP front, `run_stdio` with an in-memory output, the floors of spec 1's decision 2, a proof that waits behind the front, and a 16 KiB token through uvicorn: spec 1.
- The comparison of an audience as RFC 7519 words it: spec 1. No copy of the RFC was read.
- A token from a live identity provider, PyJWT between 2.10.1 and 2.15.1, Python 3.12 for the verifier's probes, and a slow endpoint behind a proxy: spec 3.
- The three client applications of the client guide, and every client's handling of a schema or a hint: specs 1 and 2.
- The console script itself, `uvx --from vfs-py`, its first-run time, and the drawing on a real terminal: spec 8.
- The settle of spec 7's decision 32, the reader's cost with 5,000 marks pending, and one `purge_deleted` of 90,000 generations: spec 7.
- Memory at 1,000,000 directories, the lag from a save to a row against a clock, and a queue overflow at the callback's real speed: spec 5.
- The time of a `tree` page, a look of 10,000 paths and a `left_out` page of 2,000 paths: spec 6. Each was counted, not timed.

## One line

Three specs serve a file system over MCP, four keep a folder and its database in step, and one command starts both; seven stand fit to build, spec 6 waits on one High, and the pages change in the 111 places listed here.
