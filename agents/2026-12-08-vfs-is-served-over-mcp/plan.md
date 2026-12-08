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

## One line

Three specs serve a file system over MCP, four keep a folder and its database in step, and one command starts both.
