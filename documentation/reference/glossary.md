# Glossary

The words VFS uses, and what each one means. **A word has one meaning here, and a meaning has one word.**

Terms are in alphabetical order. Each term has six parts.

| Part | What it holds |
|---|---|
| Name | The word itself. |
| Description | The full meaning. It says what the term is, then gives its rules, an example and its edges. It stands on its own. Another term from this page appears only as a link. |
| Types | The class or classes that are this thing in code. "None" when the thing has no class of its own. |
| Code | Every class and function whose docstring marks the term. |
| Documentation | Every page outside this reference section that links to the term. |
| Related terms | The terms this description links to, and the terms whose descriptions link to it. |

## Answer

An answer is what a verb returns. A verb is one operation of VFS, such as `read`, `grep` or `write`. Every verb returns an answer, whether the call worked or was refused.

An answer has two parts. The first is the [envelope](#envelope), which is the same for every verb: the verbs that made the answer, and the errors of the call. The second is the verb's own data. Each verb answers with one type, and the type says what the answer holds.

| Verbs | Answer | What it holds beside the envelope |
|---|---|---|
| `read`, `stat`, `ls`, `tree`, `glob` | `Rows[EntryRow]` | One [row](#row) for each [entry](#entry) |
| `write`, `edit`, `chmod`, `mkdir`, `move`, `copy`, `delete`, `restore`, `destroy` | `Rows[Change]` | One row for each entry changed |
| `mkedge`, `rmedge` | `Rows[EdgeChange]` | One row for each edge changed |
| `grep` | `Rows[GrepHit]` | One [hit](#hit) for each entry matched |
| `search` | `Ranking` | One hit for each entry ranked, best first |
| `traverse` | `Graph` | The nodes a walk reached and the edges among them |
| `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` | `Grants` | The grants or the memberships the call wrote, removed or listed |
| `cli`, `exec` | `Run` | What a program printed and how it exited |
| `rebuild`, `refresh` | `Maintenance` | What an index pass rendered and embedded |
| `install_extensions`, `holds` | `Outcome` | Nothing more |

The first five lines are answers of rows. An answer of rows is a `Rows`, named with the row it holds, and a `Ranking` is a `Rows` of `SearchHit` rows. It has a length: `len(answer)` is the number of its rows. The other answers hold no rows and have no length. `rebuild`, `refresh` and `holds` are methods of a [storage](#storage) and not verbs of the file tree.

**An answer has no truth of its own.** `bool()` of an answer raises `TypeError`, so `if answer:` cannot be written by mistake. Two questions take its place. `answer.success` says whether the call failed. `len(answer)` says whether an answer of rows found anything. For example, a `glob` that matches no file returns a success of length 0, and a `read` of a path that is not there returns a failure of length 0.

A refusal is an answer too. A verb that is refused returns an empty answer of its own type, with the reason in the envelope. So a refused `ls` is still a `Rows[EntryRow]`, with no rows.

An answer is never an argument. One call hands the next the paths of its answer, as `paths=answer.paths`, and never the answer itself. So no answer depends on what an earlier call fetched.

In code every answer is an `Outcome` or a subclass of it.

## Arm

An arm is one plain file pattern, a pattern with no `{a,b}` choices left in it. A pattern a caller writes can expand into several arms. For example, `*.{py,md}` is two arms, `*.py` and `*.md`. An arm is a plain string and has no class of its own.

An arm is one of two kinds.

| Kind | How to tell | What it matches | Example |
|---|---|---|---|
| Name arm | It has no `/` | The name of an [entry](#entry), at any depth | `*.py` |
| Path arm | It has a `/` | The whole path of an [entry](#entry), from the top of the file tree | `src/*.py` |

One pattern may expand to at most 64 arms, the value of [`MAX_PATTERN_ARMS`](https://github.com/ClayGendron/vfs/blob/main/src/vfs/pattern_matching/glob.py). A pattern that expands past it is refused with the error "expands past the arm cap". That error is the one place a caller meets the word.

## Audience

An audience is the set of people a [session](#session) acts for when it acts for more than one. A session made for one person has no audience row: that person is its owner. A session made for several people belongs to their audience.

VFS stores an audience the first time a session is made for its people. It gives the audience a number, and the audience's id is `audience:` and that number, such as `audience:42`. That id is the [owner id](#owner-id) of every session of the audience. Two calls that name the same people find the same audience, in any order.

An audience has 1 to 64 members. A member can be added or removed through a session's handle, and the audience keeps its id when its members change. So a person added to an audience reaches every session the audience already holds, and a person removed reaches none of them. An audience ends when its last session is removed.

No principal, grant or group may be named `audience:` and anything, so an audience's id is never mistaken for a person's.

## Call log

The call log is the record a [kernel](#kernel) keeps of every verb call, `cli` shell line, and mount-table change. Each call writes a record behind the call after it returns so no caller waits on logging, while every version, [rights history](#rights-history) change, and [trash history](#trash-history) change stamps the same `call_id` inside its own transaction.

The call log lives in four SQL tables (`vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, and `vfs_call_losses`) inside the root [storage](#storage)'s database, or in memory when the root is in memory. Records stay for at least `log_lifetime` (365 days by default) and are removed only when [`destroy`](#destroy) runs on the root's [trash](#trash). Pass `log_text=False` to omit arguments and printed streams, or `log=False` to write no call-log records while still minting a `call_id` for every call. See [Call Log](call-log.md).

## Compiled cache

The compiled cache is the folder where wasiverse, the library that runs programs for VFS, keeps each program compiled to this machine's code. It is apart from the [program store](#program-store), and `wasiverse download` fills both. A program found there starts at once, and one that is not there is compiled at its first run.

A compiled program is machine code that the application's own process runs, so the folder must be private. It must belong to the user the application runs as, and on Linux and macOS its mode is `0700` and each file's `0600`. A cache that another user made is refused, and so is a copy of one, unless the host sets `VFS_TRUST_COPIED_PROGRAMS=1` for a cache it built itself. A refused cache stops no program: each process compiles the program again and warns with a message that starts `[cache]`. The variable `WASIVERSE_CACHE` names the folder, and where it is not set the platform's own cache folder is used.

## Connected server

A connected server is an external Model Context Protocol (MCP) server attached to a [kernel](#kernel) by `add_mcp` and served by the router under `/mcp/<name>`. It connects over Streamable HTTP or as a child process with no shell, creates no [mount](#mount), and appears as four directories (`prompts`, `resources`, `tools`, and the server directory itself) holding cleaned UTF-8 manuals, `resources/index`, and one file per advertised resource named by the first 16 hexadecimal characters of the SHA-256 of its URI.

Every listing and manual read is answered from an immutable snapshot without waiting on the network, checked against the caller's rung in the root [storage](#storage). Only reading a resource file fetches a live body from the server, with no caching. When a server is down or its latest background walk failed, answers that show a [row](#row) of that server carry a warning while continuing to serve the last snapshot. See [Connect an MCP Server](../how-to/connect-an-mcp-server.md).

## Context

A context is the per-call object a [kernel](#kernel) hands to a host [tool](#tool) whose signature declares one parameter annotated `ToolContext` (for a plain `def` function) or `AsyncToolContext` (for an `async def` function). The parameter is excluded from the tool's schema and [manual](#manual), and a fresh instance is supplied on every `exec` call.

A context exposes four read-only facts of the enclosing call — `authority`, `cwd`, immutable `env`, and `session` (the `SessionLabel` when run through a [session](#session), or `None`) — together with all 29 verbs of the file tree less `authority`. Relative paths are joined to `cwd`, and `glob`, `grep`, and `search` default to `cwd` when `paths` is omitted. Every nested call runs as the tool's caller, passes every matching [policy](#policy) as a [step](#step) of its own, writes a [call log](#call-log) record whose parent is the enclosing `exec`, and when run inside a session records changes under that session and [turn](#turn) without passing the session's write guard.

A tool does through its context only what its caller may do. When the enclosing call returns, raises, passes its deadline, or is cancelled, the context ends: every nested call in flight through it is cancelled, and any later call on it returns a `vfs.cancelled` [answer](#answer) without touching [storage](#storage), policies, or the call log. A context guards against careless host code rather than untrusted code, cannot be pickled, and ending it closes neither the file tree nor any session.

## Credential

A credential is the secret a [connected server](#connected-server) asks of whoever calls it, with the one header it is sent in: a bearer token, written `Authorization: Bearer <token>`, or a value under a header the host names, such as `X-Api-Key`. A host makes one with `Credential.bearer` or `Credential.header`; the bare constructor is refused.

A credential shows nothing of itself. Its `repr`, its `str` and every format hide the secret, it cannot be pickled or changed, and a copy of it is the same object. vfs writes it in one header of a request to the one origin the host registered and in no path, row, reply, error or log record. See [Credentials](python-api/credentials.md).

## Credential store

A credential store is an object of the host's own with one coroutine, `get`, that answers the [credential](#credential) for one caller on one [connected server](#connected-server), or `None` for a caller the host holds nothing for. It is asked with a `CredentialRequest`: the server's name, its resource and the caller's authority. How it keeps a credential, in a vault, a table or a token service, is the host's.

A store may also have the coroutine `rejected`, which is told once when the server refuses, with status 401, a call, a read, a walk or an open that carried a credential `get` returned for the operation that sent it. vfs keeps no credential of its own, so the store is the one place a credential is cached. See [Credentials](python-api/credentials.md).

## Deleted row

A deleted row is a file or a directory that was deleted and is kept, so that it can be brought back. A delete in VFS can be undone. The [entry](#entry) is not removed. It is marked as deleted and stays in its [storage](#storage).

A deleted row gives up its name at once. It reads as absent everywhere, and a new file can be made at its path straight away. That file is a new file and takes nothing from the deleted one. A path that is written and deleted many times holds one deleted row for each delete, so a pipeline that replaces its files overwrites them.

A deleted row stays at the path it was deleted at, also when a directory above it is moved. The [trash](#trash) lists it, and `restore` brings it back to that path. A read at the path that finds nothing live, where the caller may see the deleted row, is refused with `not_found` and carries the hint `vfs.trashed`, with the time of the delete as `vfs.deleted_at`.

Only `destroy` removes a deleted row for good, which is to [destroy](#destroy) it. It is a developer's verb, and no call undoes it.

## Destroy

To destroy is to remove a [deleted row](#deleted-row) for good. No call undoes it. It is the one word VFS uses for the permanent act, in the verb `destroy` and in the kernel's own records.

`destroy` acts on the [trash](#trash) alone. At a trash path, such as `/trash/notes/plan.md`, it destroys the newest deleted row there, with every row deleted with it, whatever their age. At the head, `/trash` (or `/trash/<mount>` for another mount), it runs the retention pass: it destroys every row deleted longer ago than the [mount](#mount)'s `trash_days`, and at `/trash` (the root's head) it also removes the kernel's expired records. A live file is never destroyed. Delete it first, then destroy its trash path; any other path (including the old seam address `/.vfs/trash`) is refused with `invalid`. Each row destroyed is reported at its face trash path with the status `destroyed`.

Only the system actor destroys a row that everyone does not hold `read_write` on. Any other caller is refused with `permission_denied` there, whatever it owns or is granted. At the head, any other caller is refused wherever a posture of the mount is below `read_write`, so the retention pass is scheduled as the system actor. `destroy` is a developer's verb, and the tools an agent is given leave it out.

## Door

The door is the way a program that VFS runs calls a verb directly, such as `search`, as its caller. A program's other way to your files is to open them. The caller of the run asks for the door with `VFS_DOOR=1` in the variables of the run. The ask adds no right: each call is judged as the caller, and the [policies](#policy) and the [call log](#call-log) see it. See [The Door](programs.md#the-door).

## Entry

An entry is one file or one directory in the file tree. A file is an entry with content, and a directory is an entry with none.

The path a [mount](#mount) is attached at is an entry too. It is an empty directory, stored in the mount above it. The directory is the entry. The [storage](#storage) attached there is the mount.

## Envelope

The envelope is the part of an [answer](#answer) that every verb's answer has. It says which verbs made the answer and what went wrong, if anything did. What the verb found is not in the envelope. It is in the answer's own fields, such as `rows`.

The envelope holds two fields, and a verdict that is worked out from them.

| Part | What it is |
|---|---|
| `ops` | The verbs that made the answer, each once. The answer of one `read` holds `("read",)`. An answer joined from an `ls` and a `read` holds `("ls", "read")` |
| `errors` | What went wrong, one `ResultError` for each fact. Each has a `kind` for code to test, a `message` for a reader, a `severity`, and the `path` it is about when it is about one |
| `success` | The verdict. It is `True` when no error is fatal. It is worked out from `errors` each time it is read, and it is never stored |

An error is fatal unless its `severity` is `warning` or `info`. A warning is a loss on record: the answer still stands, and `success` stays `True`. `answer.failures` holds the fatal errors, and `answer.warnings` holds the warnings.

For example, a `read` of a path that is not there returns an envelope with `ops` of `("read",)`, one error of the kind `not_found`, and `success` of `False`.

**Success and failure share the one envelope.** A caller asks every answer the same questions, whatever the verb. A verdict that disagrees with its errors cannot be built, since `success` is never stored. An answer that was saved or sent has its verdict worked out again from its errors when it is read back.

`success` says that the call did not fail, and no more than that. It does not say that the call found anything: a `glob` that matches no file succeeds. For a program it does not say how the program exited: a `cli` line whose `grep` matches nothing has `success` of `True` and `exit_code` of 1.

In code the envelope is `Outcome`. Every answer is an `Outcome` or a subclass of it, so every answer has these fields. An answer that holds the envelope and nothing more is a bare `Outcome`, as the answer of `install_extensions` is.

## Executable bit

The executable bit is the one mode bit a file stores. Running a file by naming it needs `read` at the path and the bit. Who may read or write a file is decided by grants, not by bits.

`chmod` sets and clears it, at the level an `edit` needs, and a file's owner may change its own. A new file starts without it unless its write states it. An overwrite, an edit, an append, a move, a delete and a restore keep it, and a copy carries it. A directory carries no bit. A [storage](#storage) that keeps no bit refuses `chmod` and a write that states the bit.

## Fork

A fork is a new [session](#session) made from another: it holds that session's [turns](#turn) before a cut, and the first session is left as it is. `session.fork(id)` makes one of every turn, and `session.fork(id, before_turn=turn_id)` leaves out that turn and every later one. A copied turn keeps its id and its number.

A fork shares every file with the session it came from, and copies none. A change through either one is seen by the other, whose next change to that file is refused until it reads the file again. A fork has a [session folder](#session-folder) of its own, which starts empty, and reaches nothing in the other's.

A fork may go to other people, as long as one of them was in the first session. When every one of them was, the fork also remembers each [stamp](#stamp) the copied turns left and where their shell stood. When any of them was not, the fork holds the turns alone.

`session.parent` on a fork names the session it came from and the cut. For example, a host forks a conversation when a user edits an earlier message and wants to keep the old line, or when a person joins a room.

## Hit

A hit is a [row](#row) of `grep` or of `search`. It is one [entry](#entry) the verb found, with what the verb found in it. The two verbs find different things, so each has a hit of its own.

| Hit | Verb | What it adds to the row of the entry |
|---|---|---|
| `GrepHit` | `grep` | `lines`, the lines the pattern matched, or `count`, how many lines matched |
| `SearchHit` | `search` | `score`, how well the entry fits the query, `regions`, the best of the parts that earned the score, and `region_count`, how many parts were ranked |

What a `GrepHit` holds follows the `output_mode` of the call. In the mode `lines`, the default, `lines` holds one `GrepLine` for each matching line, with the `number` of the line and its `content`. In the mode `count`, `count` holds how many lines matched. In the mode `files` the hit holds neither. That the hit is there says the file matched.

For example, the file `/notes/a.md` has `refund in 30 days` as its second line. `fs.grep("refund")` returns one hit at `/notes/a.md`. Its `lines` holds one line, with the `number` 2 and the `content` `refund in 30 days`. With `output_mode="count"` the same hit has a `count` of 1 and no `lines`.

A `SearchHit` has a `score`, and higher is better. Its `regions` are in order, best first. Each is a `SearchRegion`: the `start` and `end` lines of the part, its own `score`, and a `preview` of a few lines. A file carries as many regions as rank among the best of the whole answer, and `region_count` says how many of its regions were ranked. `search` returns its hits best first, in a `Ranking`.

**A hit is a row. A line and a region are not.** A hit has a path and stands for a whole entry. A line or a region is one part of one hit and has no path of its own.

A count is not a score. A `GrepHit` has no `score`, and a `SearchHit` has no `lines`.

Not every row of a verb that finds is a hit. `glob` finds entries by their names and finds nothing inside them, so its rows are plain rows of entries.

The hits of the two verbs do not join. `&` and `|` between an [answer](#answer) of `grep` and an answer of `search` raise `TypeError`, since the joined row would be the hit of neither verb. To find lines in what a search ranked, hand `grep` the paths: `fs.grep("30 days", paths=ranked.paths)`.

## Home

A home is the directory a caller has for its own files, `/home` and then a name made from the caller's one subject, such as `/home/alice`. A caller with exactly one subject has one. A set of subjects, the system and a caller with no name have none. A line's `HOME` names it, so `~` and a bare `cd` reach it.

A caller may always write in its own home, and no grant is stored for it: the right comes from a rule the root [storage](#storage) applies to every caller it is told the name of. The home is made the first time its owner writes beneath it, and `/home` is closed to everyone the first time a home is made. Another caller sees nothing of a home until its owner shares a file or a directory from it by a grant. Then that caller sees what was shared, and the directories on the way to it, and nothing else.

A file system has homes unless it is built with `homes=False`, and where its root storage keeps them. The SQLite, Postgres and in-memory storages do. [Give Each Caller a Home](../how-to/give-each-caller-a-home.md) shows how a home is used and shared.

## Interrupt

An interrupt is a question that a stopped [job](#job) asks its caller to answer before VFS goes on. It comes up when an agent tries something that needs an external answer, such as an edit to a contract. VFS stops the job before anything is changed and hands the interrupt back to the caller.

An interrupt has three parts.

| Part | What it is |
|---|---|
| Message | The question, in words the caller can display |
| Schema | The form the answer must take, such as approve or deny |
| Preview | What would change if the caller approves |

The caller handles the question however it likes — in a chat window, an email, a ticket, or another service. VFS does not contact anyone and does not wait. When the caller has an answer, it passes the answer to `resume`, and the job carries on from where it stopped.

A job waits on one interrupt at a time. An answer is for that one interrupt and cannot be used on another job. An interrupt is raised by a [policy](#policy), when the policy sees a [step](#step) that needs an answer from its caller.

The interrupt is part of a design that is not yet built. [Jobs and Interrupts](planned-api/jobs-and-interrupts.md) has its details.

## Job

A job is one piece of work a caller asks VFS to do. One call is one job. A call such as `edit` is a job with one [step](#step). A line of shell such as `cp a b && rm a` is a job with several.

Almost every job starts and finishes inside its call, and VFS keeps no record of it. A job is saved only when it has to stop and ask its caller something. VFS then saves the job in the database and returns at once. The question it left behind is the job's [interrupt](#interrupt).

A saved job has an id. The caller passes that id and the answer to `resume`, and the job carries on as the caller that started it. Any program that can reach the same database can do this, so the answer may arrive hours later and from another server. A job that receives no answer within a day is ended.

A job here is not a shell job. The shell commands `jobs`, `fg` and `wait` are about commands running inside one line.

The job is part of a design that is not yet built. [Jobs and Interrupts](planned-api/jobs-and-interrupts.md) has its details.

## Kernel

The kernel is the object that holds the file tree and answers every call on it. For each call it finds the [mount](#mount) that holds the path, checks the call against the permissions of that mount, and sends the call to the [storage](#storage) of that mount with the name of the caller. The storage decides what that caller may see or change. **Every call passes through the kernel, so no call reaches a storage unchecked.**

In code the kernel is `AsyncVirtualFileSystem`, with calls you `await`. `VirtualFileSystem` is the same kernel with plain calls. One kernel is one file tree. A kernel never holds another kernel, and two file trees are joined only through a storage.

The name follows the kernel of an operating system, which every call on a file passes through.

## Manifest

A manifest is a file named exactly `SKILL.md`. It begins with a block of YAML between two lines `---`, its frontmatter, which holds the `name` and the `description` of a [skill](#skill), and then the skill's instructions in Markdown. **A manifest is well-formed when its frontmatter closes within 65,536 bytes and its `name` and `description` keep the rules of [the format of a skill](skill-format.md).** Only a well-formed manifest makes its directory a skill.

`skills --check` in a line says whether a manifest is well-formed, and prints one line for each rule it breaks.

## Manual

A manual is the UTF-8 text stored at a [tool](#tool)'s path, `/bin/<name>`, a file of the root [storage](#storage) that the file system writes before the first call that can see `/bin`. It is built once when the tool is registered on a file system and ends with a single newline.

A manual holds up to five blocks in fixed order: the function's docstring cleaned with `inspect.cleandoc` (omitted when empty), a `Usage:` line, an `Arguments:` block with one aligned row per parameter (a description of several lines folded to one; omitted when there is none), an `Input schema:` line of compact sorted-key JSON, and an optional `Output schema:` line when Pydantic can express the return annotation. An `Input:` line under `Usage:` says how connected input is bound, where the host named no input parameter and some required argument can take input. Reading a manual requires `read` at `/bin/<name>` and never calls the tool's function.

## Mount

A mount is [storage](#storage) attached at a path in the file tree. **Every path belongs to exactly one mount, the deepest one at or above it.** With one mount at `/` and one at `/projects`, the path `/projects/app/main.py` belongs to the mount at `/projects`.

A mount is attached at an [entry](#entry), an empty directory. `fs.add_mount()` makes that directory when it is absent. **The directory is stored. The mount is not.** The mount lasts only while the file system is open. `fs.remove_mount()` removes the mount and then its directory.

While a mount is attached, its path shows the top of the mounted storage and never the directory beneath it. `fs.ls("/")` and `fs.stat("/projects")` return the same [row](#row) for `/projects`. The name of a mount is never hidden from a caller who can list the directory it is in.

Adding or removing a mount is a write at its path. A read-only mount takes no new mount beneath it and loses none. The caller must also hold `read_write` at that path, as for a change to who can access it. `fs.add_mount(..., posture=...)` sets the level that everyone holds at the root of the mounted storage, before the mount can be reached. A posture set deeper in that storage stays.

## Owner id

An owner id is the name of whoever a [session](#session) belongs to. It is the first half of a session's name, and the session's id is the second half.

An owner id has one of three forms. For a session of one person it is that person's principal id, exactly as given. For a session of several people it is the id of their [audience](#audience), `audience:` and a number. For a session of the system authority it is `system`.

Two sessions may share an id when their owner ids differ. So two people can each have a session called `main`, and neither reaches the other's.

## Page

A page is one part of a listing, returned by one call. `ls`, `tree` and `glob` return a page when the call passes `limit`, `after`, or both. `limit` is the most [rows](#row) the page may hold. `after` is a path, and the page starts strictly after it. The rows of a page are in path order: paths compared byte by byte, so `B.md` comes before `a.md`. The order is the same on every storage.

A page carries the path to resume from, as `next_after` on its [answer](#answer). While more rows may follow, it is the path of the last row on the page. When the listing is done, it is `None`. To read the next page, pass it back as `after`. **Stop when `next_after` is `None`, not when a page is short.** A listing that reaches more than one [mount](#mount) can return a short page that still has a `next_after`.

For example, `fs.ls("/notes", limit=2)` over the files `a.md`, `b.md` and `c.md` returns `/notes/a.md` and `/notes/b.md`, with `next_after` set to `/notes/b.md`. `fs.ls("/notes", after="/notes/b.md", limit=2)` then returns `/notes/c.md`, with `next_after` set to `None`.

The path passed as `after` is the key. It is a plain path, not a token, and it need not name a file that still exists. Each verb takes its own keys.

| Verb | The key must be |
|---|---|
| `ls` | A child of the listed directory |
| `tree` | A path strictly beneath the listed path |
| `glob` | Any path |

A key that breaks this rule, or is not a path, is refused with `invalid`, and nothing is listed.

`limit` is a whole number from 1 to 2,147,483,647. There is no default page size. A call that passes neither argument lists every row at once.

Each page is a new read. VFS keeps no snapshot between pages. A file added or removed before the key does not change the pages after it. A file added after the key shows on a later page, and a file removed after the key does not. So a file moved from before the key to after it shows twice, under both names, and a file moved from after the key to before it is not listed at all. Each page is also checked against what the caller may see at that moment. A file the caller may not see is never on a page.

Some calls take no page. `ls` of a batch of `paths` is refused with `invalid` when it passes `after` or `limit`. So is `glob` with `max_count`. `grep` takes no `after`. The `limit` of `search` is how many [hits](#hit) it returns, not a page.

## Per-caller server

A per-caller server is a [connected server](#connected-server) registered with a [credential store](#credential-store), so that it is called as its caller. It holds one connection for each caller, keyed by the actor and the subjects it acts for, each by name and kind, and each connection carries the [credential](#credential) the store returns for that caller. Each caller is shown the lists the server gave that caller.

A server holds at most `caller_connections` such connections, 1,024 by default, and one no operation has used for an hour is closed by the next operation that looks. A caller with no name is refused before the store is asked. A listing from above and a `search` open no connection. See [Connect an MCP server](../how-to/connect-an-mcp-server.md#a-server-that-needs-a-credential).

## Policy

A policy is a rule that the host writes as an `async` Python function marked with `@policy`. VFS calls the function just before each matching [step](#step) runs, and the function returns `Decision.allow()` or `Decision.deny(reason)` (or, once asking ships, awaits an [interrupt](#interrupt) asking its caller).

| Answer | What happens |
|---|---|
| `Decision.allow()` | The step runs |
| `Decision.deny(reason)` | The step is refused under `vfs.permission_denied.policy`, and the caller reads the reason |

For example, one policy can forbid deletes or moves under `/contracts` until Friday while leaving every read untouched.

A policy chooses the steps it sees by the type of its argument. A policy typed `Mutation` is never called for a read.

A policy can take access away and can never give it. For a change, VFS first proves the caller's rights with the verb's own judgement, narrowing multi-mount batches to admitted mounts, and asks a policy only for what can land. When several policies see one step, every one of them is asked in order, and one denial refuses the step.

A policy that breaks fails closed and refuses the step. That covers a policy that raises an error, one that returns anything other than a `Decision`, and one that takes longer than its timeout (10 seconds by default). Policies are not called for work VFS does as `Authority.system()`. See [Policies](python-api/policies.md).

## Program store

The program store is the folder on a host that holds the files of the programs downloaded there, such as Python and `jq`. The command `wasiverse download` fills it when the application is built. No call of VFS downloads a program, so a program whose files are not in the store when a file system starts is not offered.

Each file is checked against the pinned release of wasiverse when a process first runs its program, and again when the file's identity, size or times change. A program whose files have gone, or have changed, does not run: its caller is answered `vfs.unavailable.program`, and the host's log names the program and the command that restores it. The variable `WASIVERSE_STORE` names the folder, and where it is not set the platform's own data folder is used. The same programs compiled to machine code are kept apart, in the [compiled cache](#compiled-cache).

## Request key

A request key is a caller-chosen string (1 to 255 printable ASCII characters from `!` to `~`, passed as `request_key`) that names one mutating call so a resend after a lost reply does not apply the change twice.

When a [storage](#storage) declaring the `replay` trait commits a keyed call, it keeps the [answer](#answer) alongside the change for that caller and key. Resending the exact same call by the same caller within the retention window returns the stored answer with one `vfs.replayed` info record and runs no write. Sending different arguments under a live key is refused as `vfs.invalid`; a refused call keeps no answer and runs fresh when retried.

A request key is scoped per caller and per [mount](#mount): an anonymous caller cannot send one, another caller reusing the same key learns nothing of the first caller's receipt, and a batch spanning two mounts replays only the mount that committed.

## Reserved name

A reserved name is one of the seven Unix names kept as the first segment at the root of a file tree: `bin`, `dev`, `home`, `mcp`, `proc`, `tmp`, and `trash`.

Four of the seven (`dev`, `mcp`, `proc`, and `trash`) are [views](#view) answered by the [kernel](#kernel) and stored in no [storage](#storage); `bin`, `home` and `tmp` are directories of the root storage, and only the system writes beneath `/bin`. No storage may be mounted at or beneath a reserved name, and no file mutation writes beneath a view. The same names inside a mount — such as `/data/bin` or `/data/trash` — are ordinary. See [The Root of a File System](../explanation/the-root-of-a-file-system.md).

## Rewind

A rewind takes a [session](#session) back to before one of its [turns](#turn). `session.rewind(before_turn=turn_id)` removes that turn and every later one. The session then remembers what it remembered when the turn before it ended: each [stamp](#stamp) of the removed turns is gone, and the shell is where the last kept turn left it. What was done outside every turn is kept. A rewind cannot be undone, so a [fork](#fork) made first is how the old line of a conversation is kept.

A rewind changes no file unless it is asked to. With `files=True` it first puts back every file the session changed in the removed turns: it writes a file's earlier content, deletes what the session made, restores what it deleted, and moves back what it moved. It puts a file back only when nobody else has changed it since the session's last change. **It is all or nothing.** One file that cannot be put back stops the rewind, which then changes nothing and raises an error that names each such file. With `preview=True` it reports what it would do and changes nothing.

When another caller changes a file after the rewind has made its plan, the rewind undoes what it had put back and raises. Each batch of changes a rewind will send is shown to every [policy](#policy) as an ordinary [step](#step) of its own verb, all before the first change, so a policy needs no rule of its own for a rewind.

`Rewind` is what the call returns. [Sessions and Turns](planned-api/sessions-and-turns.md) has the details.

## Rights history

The rights history is the append-only record a [mount](#mount) keeps of every committed change to its grants and group memberships. Each `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`, and initial root posture writes its record in the same transaction as the change itself, together with one subject record for each principal the caller acted for.

The rights history lives in two SQL tables (`vfs_rights_history` and `vfs_rights_history_subjects`) in the mount's [storage](#storage) and is kept for the life of the mount: neither [`destroy`](#destroy) nor maintenance removes it, so rights can be replayed at any past revision. Each record also carries the `call_id` linking it to the [call log](#call-log). See [Rights History](rights-history.md).

## Row

A row is one thing an [answer](#answer) names, at a path. An answer of rows holds its rows in order, as `rows`. For example, `fs.ls("/notes")` over the files `a.md` and `b.md` returns two rows, with the paths `/notes/a.md` and `/notes/b.md`.

Each verb names the row its answer holds, and a row holds the facts of that verb and no other. Most rows are the row of an [entry](#entry). The others are the row of an edge, which is a typed link from one entry to another.

| Row | Whose row it is | What it holds |
|---|---|---|
| `EntryRow` | `read`, `stat`, `ls`, `tree`, `glob` | What is stored about one entry, as far as the call fetched it: its kind, its size, its [vid](#vid), its content |
| `Change` | `write`, `edit`, `chmod`, `mkdir`, `move`, `copy`, `delete`, `restore`, `destroy` | The row of an entry, and a `status` that says what the verb did: `created`, `updated`, `unchanged`, `deleted` or `destroyed` |
| `GrepHit`, `SearchHit` | `grep`, `search` | The row of an entry, and what the verb found in the entry. Such a row is a [hit](#hit) |
| `Node` | `traverse` | The row of an entry, and a `depth`: how many edges `traverse` crossed to reach the entry from the nearest path it started at |
| `EdgeRow` | `traverse` | One edge: its `source`, its `type` and its `target`. Its path is its source |
| `EdgeChange` | `mkedge`, `rmedge` | The row of an edge, and the `status` of the change |

**A field that is `None` was not asked for, unless the mask names it.** The row of an entry carries a mask, `populated`: the names of the fields the call fetched. A field in the mask that is `None` is a fact, and the entry has no such value. A field outside the mask says nothing about the entry. For example, a row of `ls` has no `content` and no `content` in its mask, since a listing reads no content. A row of `read` has `deleted_at` of `None` with `deleted_at` in its mask, which says the file is live. So code reads the mask, and never tests a value for `None`. The row of an edge carries no mask.

Two answers of one row type join by path. `a & b` holds the rows whose path is in both, and `a | b` holds the rows of either. Two rows of one path become one row: the left row keeps every field in its mask, and the right row fills the rest. Between two row types `&` and `|` raise `TypeError`, since the joined row would be the row of neither verb. `a - b` holds the rows of `a` whose path is not in `b`. It reads the paths of `b` alone, so `b` may hold any row. For example, `fs.glob("/notes/*.md") - fs.grep("refund")` holds the files `grep` did not match.

A row belongs to one answer, and not to a [storage](#storage). What a storage keeps is an entry. A row is what one call says about it, so two calls can return two different rows of one entry. A [deleted row](#deleted-row) is a term of its own: it is an entry that was deleted and is kept, and a listing of the [trash](#trash) names it with a row like any other.

A verb builds a row, and a caller reads it. A row cannot be changed, and a caller never makes one. A row is never an argument either: one call hands the next the paths of its rows, and never the rows.

Not everything in an answer is a row. A line of a `grep` hit, a region of a `search` hit, a grant and a membership have no path of their own, so they are not rows. `traverse` returns rows, as `nodes` and as `edges`, and its answer is still not an answer of rows: the two are kept apart, and the answer has no `rows` and no length.

In code every row is a `Row`, which holds the `path` alone.

## Session

A session is the record VFS keeps of one conversation with an agent. It remembers which files the agent has read and where the agent's shell is, and it has a folder of its own. It does not hold the messages. Those stay with the application.

A session has an id. The application usually gives it the id it already has for the conversation, such as `conv_123`. VFS saves the session in the database, so the next request can ask for the same id and get the same session back, on any server. `fs.session(id, principal=...)` finds the session or makes it, and returns a handle to it.

A session belongs to the people it was made for, and is stored under their [owner id](#owner-id) and its own id. One person owns a session made for them alone, and an [audience](#audience) owns a session made for several people. Another caller who passes the same id reaches a different session, their own, and nothing of this one.

A session protects files from stale changes. It refuses to change a file that has changed since the agent last read it, and it refuses nothing else: a file the agent never read is changed as the call is written. The note it keeps for each file is a [stamp](#stamp). A session's work is split into [turns](#turn). A session can be taken back to an earlier turn by a [rewind](#rewind), or copied from one by a [fork](#fork).

A session gives access to one thing, its own [session folder](#session-folder). Every other call made through it is checked against what its owner may do at that moment. A session is not a file and has no path.

A session expires one year after it was last asked for, unless the file system is given another `session_lifetime`. Only the system authority lists sessions and removes one. [Sessions and Turns](planned-api/sessions-and-turns.md) has its details.

## Session folder

A session folder is the directory a [session](#session) has for its working files. Its path is `/tmp`, then a name made from the session's [owner id](#owner-id), then the session's id, such as `/tmp/alice/conv_123`. `session.temp_path` gives the path.

A session folder is reached only through its session. A call made through the session may read and change everything in the folder, whatever else its owner may do. Every other caller, the same person through another session included, finds nothing there, and only the system authority reaches every folder. No grant opens a session folder, because no right is stored at or beneath `/tmp`.

A file in a session folder is an ordinary [entry](#entry) with versions, and it goes to the [trash](#trash) when the session deletes it. It is in no index, so no search returns it. The folder ends with its session: when the session is removed or expires, the folder and everything in it, the deleted rows too, are removed for good.

A session has a folder where the root [storage](#storage) keeps session folders. The SQLite, Postgres and in-memory storages do.

## Skill

A skill is a directory that holds a well-formed [manifest](#manifest), a file named `SKILL.md` whose `name` is the directory's own name. **Nothing else marks a skill: it is stored, granted, moved and searched as any other directory, wherever it is.** A skill may hold scripts and other files beside its manifest, and they are ordinary files too.

`skills` in a line of the shell lists each skill its caller may read, as the skill's directory and its description. [Give an agent skills](../how-to/give-an-agent-skills.md) shows how to install one, and [the format of a skill](skill-format.md) states the manifest in full.

## Stamp

A stamp is a note that a [session](#session) keeps about one file. The note says that the agent was shown the file, and which version of it. The version is kept as the file's [vid](#vid).

A session writes its stamps by itself. It writes one each time a `read` shows the agent a file, and each time the session changes a file. A listing, a `stat`, a `glob`, a `grep` and a search write none, because they do not show a file's whole content. A caller never writes a stamp and cannot read one.

Stamps are how a session catches a stale change. Before it changes a file it holds a stamp of, the session checks that the file still has the vid in the stamp. If somebody else has changed the file, the change is refused and nothing is changed. The agent reads the file again, which makes a new stamp, and the change then goes through.

Stamps are saved with the session, under the [turn](#turn) they were made in, a moment after the call that made them returns. A session keeps a limited amount of them, and when it has too many it drops those of its earliest turns. Losing a stamp is safe in one way only: it never causes a refusal. A file whose stamp was lost is changed as the call is written, as a file the agent never read.

[Sessions and Turns](planned-api/sessions-and-turns.md) has the details.

## Step

A step is one action that VFS is about to take, such as an edit of `/contracts/acme.md`. VFS builds the frozen step value after checking the call's arguments and paths, so that a [policy](#policy) can inspect it and decide whether it may run.

A direct call such as `edit` makes one step. A line of shell makes one step for each verb it calls, each carrying `via` as a `Line`.

A step holds what a policy needs to judge it. Every step carries `verb`, `reach`, `subtree`, `authority`, `via`, and `touches(path)`; `reach` is every path the step acts on. Each verb's step class adds its own checked arguments under the verb's own names, such as `old` and `new` on `EditStep`, and `paths` on batched path verbs and on scoped search verbs. A policy decides on `touches(path)` or `reach`, never on `paths`, which holds only the caller's own argument: the original path of a trash address and a destination are in `reach` only. `Mutation` is the shared base of the 16 write-gated verb steps.

A step is frozen: a policy reads it and cannot rebind its fields. See [Steps](python-api/steps.md).

## Storage

A storage is an object that keeps [entries](#entry) and answers the calls made on them. It is where the files are held. **A storage has no place in the file tree until it is attached as a [mount](#mount).** The [kernel](#kernel) then sends it every call on a path that mount holds.

A storage knows only its own paths, which start at its own root. The mount gives that root a path in the file tree. The same storage attached at `/data` or at `/archive` holds the same entries.

A storage also decides what each caller may see or change. The kernel passes it the name of the caller with every call.

In code a storage is any object with the members of `StorageBackend`. It has a name and a description, it can be read, and it declares the other calls it answers. Four classes come with VFS.

| Class | Where the entries are kept |
|---|---|
| `SQLiteStorage` | A SQLite database, in the file its path names |
| `PostgresStorage` | A Postgres database, named by a URL |
| `InMemoryStorage` | A SQLite database in memory, which is gone when the storage is closed |
| `DatabaseStorage` | Any SQL database SQLAlchemy reaches. The three above are built on it, and a database other than SQLite and Postgres is fit for testing only |

A kernel that is given no storage makes an `InMemoryStorage` for its root. A storage can also wrap another kernel, and that is the only way two file trees are joined.

## Token audience

A token audience is the service a token names as the one it is for: the server's resource, its URL with the scheme and host in lower case and no fragment. A [credential store](#credential-store) that mints or exchanges a token for a [connected server](#connected-server) names that server's resource as the token audience. It is not an [audience](#audience), which is the set of people a session acts for.

## Tool

A tool is a host-written Python function (plain `def`, `async def`, or a callable object with `name=`) marked with `@tool` and registered on a [kernel](#kernel) via `add_tool`. Decorating a function returns a frozen `Tool` descriptor and registers nothing; no [storage](#storage) stores a tool's function, only its manual.

Once registered, the tool's [manual](#manual) is a file of the root storage at `/bin/<name>`, executable and marked as a tool's, written by the file system before the first call that can see `/bin` and shown as any file is by the caller's access level at that path (`list` for the bare name, `read` for the manual and to run it). A named caller holding `none` who lists, reads or runs the tool gets the same answer as if it were never registered. See [Tools](python-api/tools.md). An edge may name a tool's path as either end, as at any file.

## Trash

The trash is one [view](#view) at `/trash` over the [deleted rows](#deleted-row) of every [mount](#mount). A deleted file is named there by its whole path from `/` with `/trash` in front: `/trash/notes/plan.md` for a row on the root mount, and `/trash/data/c.md` for a row deleted from `/data/c.md` on the mount at `/data`. The view holds no rows of its own; each deleted row stays in the [storage](#storage) that held it, and the router maps `/trash/<path>` to that storage's internal `/.vfs/trash/<local>` address (which is refused at every face).

`ls /trash` lists the root storage's deleted roots together with each mount's head (`/trash/<mount>`) at no extra storage statement cost, and `tree`, `glob`, `grep`, and `search` scoped at or beneath `/trash` fan out across the mounts beneath that path. A trash path above a deleted file is a directory, whether or not a directory was ever deleted there: after a delete of `/notes/plan.md` alone, `ls /trash/notes` lists `/trash/notes/plan.md`, and `/trash/notes` shows as a bare name. It is one only for a caller who may see the name of a deleted file beneath it, and to any other caller it is not found. Reading a trash path reads the deleted file, and a `glob` whose matches hold live rows and trash entries orders them in path order, so its pages repeat and lose nothing.

`restore` takes the face trash path, or the row's own path, and brings the row back to its own path inside the same mount. The two can differ. Where another caller's deleted file is the newest at a path, the trash path names that newer file, and a restore of it is refused. A caller still restores its own file by the file's own path.

Nothing else is written through the trash. A write, an edit, a move or a delete at a trash path is refused. `destroy` of `/trash` (the default) runs the root mount's retention pass and removes the kernel's expired records, `destroy` of `/trash/<mount>` runs that mount's retention pass, and `destroy` of a trash path removes the deleted row there for good. See [destroy](#destroy).

## Trash history

The trash history is the append-only record a [mount](#mount) keeps of every committed change to its [trash](#trash). Each delete, replacing move, restore, [`destroy`](#destroy), and retention expiry writes its header, its authority subjects, and one short record for each acted-on file or deleted root in the same transaction as the change itself.

The trash history lives in three SQL tables (`vfs_trash_history`, `vfs_trash_history_subjects`, and `vfs_trash_history_entries`) in the mount's [storage](#storage), keeping the paths of [deleted rows](#deleted-row) even after they are removed for good. Records stay for the mount's `history_days` (365 days by default, never below `trash_days`) and are aged out by the retention pass. Each record also carries the `call_id` linking it to the [call log](#call-log). See [Trash History](trash-history.md).

## Turn

A turn is one message from the user together with everything the agent does to answer it. A [session](#session) is a series of turns, one after another.

The application starts a turn at the start of each request. It calls `start_turn` with an id, which is the id of the user's message. VFS gives the turn a number, its place in the session. From then on, everything done through that handle is filed under the turn. That covers the files the agent read, the files it changed, and where its shell went. One turn can run over several requests, and each request starts the same id again. What is done through a handle that started no turn is filed under number 0, outside every turn.

Turns are what let a conversation go back. When a user edits an earlier message, the application makes a [rewind](#rewind) of the session to before that message's turn. The session forgets everything from that turn on and keeps everything before it. A [fork](#fork) uses a turn in the same way. It copies the session's turns before that one into a new session and leaves the first one as it is.

[Sessions and Turns](planned-api/sessions-and-turns.md) has the details.

## Vid

A vid is a short code that VFS returns with every [entry](#entry). The name is short for version and id. The code stands for one file at one version, so when the file changes, its vid changes too.

A vid lets a change say "only if this file is still the one that was read". A [session](#session) does this by itself. It keeps the vid of each file it was shown and sends it with each change, so an agent never handles a vid. Code that works without a session can pass one by hand, as `if_vid`. If the file still has that vid, the change is made. If the file has a different vid, nothing is changed and the call is refused with a conflict. The file is then read again and the change tried once more.

For example, an agent reads `/notes/plan.md` and edits it a minute later. If a teammate saved the file in that minute, the vid no longer matches and the edit is refused. The teammate's work is not written over. The same happens when the file was deleted and a new file was made at the same path.

A vid is only for comparing. A caller cannot read a version number out of it, and holding one gives no access to the file. Moving, deleting or restoring a directory above a file leaves the file's vid as it was.

No change has to carry a vid. A change sent without one is made as it is sent.

Every [row](#row) a call returns with a version carries its vid, as `EntryRow.vid`. `write`, `edit`, `delete`, `move`, `copy`, and `restore` take one back as `if_vid`, and a batch as `if_vids`; `move` and `copy` with `replace=True` also take `if_dest_vid` and `if_dest_vids` for the destination being replaced. [`AsyncVirtualFileSystem`](python-api/async-virtual-file-system.md) has each verb's details, and [`Vid`](python-api/entry.md#vfs.Vid) the value itself.

## View

A view is one of the four [reserved names](#reserved-name) at the root that the [kernel](#kernel) answers directly and no [storage](#storage) stores: `dev`, `mcp`, `proc`, and `trash`.

The three served views (`dev`, `mcp`, and `trash`) appear as bare directories in `ls /` and `tree /` at zero storage statement cost; `/proc` is held and answers `not_found` until served. Mutations beneath a view are refused by the path grammar (except `restore` and `destroy` beneath `/trash`), and any shadowed rows stored at those names in a root storage are hidden at every face. See [The Root of a File System](../explanation/the-root-of-a-file-system.md).

## Wasiverse word

A Wasiverse word is a command word that a program of wasiverse, the library that runs programs in a sandbox, answers to: `jq`, `awk` and `rev` are three. It is a file of `/bin` with a [manual](#manual), as a [tool](#tool) is, and a caller who holds `read` there may run it.

Some programs have several words. `jaq` runs the program `jq`, and `rev` is one of 16 words of the program `utils`. Each word is a file of its own, so an access level or a [policy](#policy) at one word says nothing of another. A word is listed where its program was in the [program store](#program-store) when the file system started. See [The Programs a Line Can Run](programs.md).
