# Take VFS to Production

This guide shows what to change before a file system serves real users: where its files are kept, where VFS keeps its own records, and which database to choose. Read it before you deploy, because the default keeps everything in memory.

**VFS keeps two kinds of data: your files, and its own records.** A record is a row VFS keeps about calls. The [call log](../reference/glossary.md#call-log) is built and kept as records, and sessions and jobs are designed to share the same store once built; this page says where those records live and how they are maintained.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed, and you should have finished [Keep Your Files in a Database](../tutorials/keep-your-files-in-a-database.md). For Postgres, install the extra with `pip install "vfs-py[postgres]"`.

## Step 1: Know What the Default Keeps

A file system made with no storage keeps everything in memory.

```python
from vfs import VirtualFileSystem

fs = VirtualFileSystem()
```

Its files are in memory, and so are its records. **All of it ends when the process ends**, and no other process can see any of it. That is right for a first trial and for a test. It is not right for production.

## Step 2: Give the Root a Database

The storage you give the file system is its root. VFS keeps its records in the root's own database, beside the files. A call log that is read with SQL needs a root on a database; see [Call Log](../reference/call-log.md) for its tables and queries. Each database mount also keeps its [rights history](../reference/glossary.md#rights-history) and [trash history](../reference/glossary.md#trash-history) beside its files; see [Rights History](../reference/rights-history.md) and [Trash History](../reference/trash-history.md).

```python
from vfs import PostgresStorage, VirtualFileSystem

fs = VirtualFileSystem(
    storage=PostgresStorage(
        url="postgresql+asyncpg://app@db/vfs",
        schema="vfs",
    ),
)
```

Now the files and the records are both in the `vfs` schema of that database, and every process that opens a file system on it sees them. VFS makes its own tables there the first time it needs them. Their names begin `vfs_kernel_`, `vfs_session`, `vfs_job`, or `vfs_call`, and VFS never touches a table of yours.

On SQLite the records are in the same file as the files, so `vfs.db` is still the only file. A copy of it carries the records too.

## Step 3: Do Not Put a Database Beneath a Memory Root

A database mounted beneath a root in memory keeps its files, and not the records.

```python
from vfs import SQLiteStorage, VirtualFileSystem

fs = VirtualFileSystem()
fs.add_mount(SQLiteStorage(path="data.db"), "/data")
```

The files under `/data` outlive the process. The records do not, because the root is in memory and the records follow the root. VFS logs one warning under the logger `vfs.kernel_store` the first time it writes a record while such a mount is held. **To keep the records, make the root storage the database.**

## Step 4: Choose the Engine for the Load

SQLite is a good fit for a demo or a local application. A SQLite file has one writer at a time, and VFS's records share that writer with your files. While a large batch of files is being written, a record waits for the batch to end. A record that waits longer than about 20 seconds is not written, and VFS warns that it was not.

Choose Postgres for a system with long batches or many writers at once. On Postgres, VFS keeps its records on a second pool of connections of the same size as your storage's, so a batch of files does not make a record wait.

**Leave memory for the shell.** Each line of the shell holds memory of its own, and so does each script nested beneath it. The lines a file system runs at once may together hold `lines` × (`hop_budget` + 1) × `memory_bytes`. At the defaults that is about 4.3 GiB for each core of the machine, 17 GiB on four cores, and any caller who may write a file and run it can use its line's share. [Budgets](../reference/shell.md#budgets) gives the hard ceiling, says how the lines a tool starts add to it, and names the settings that lower it, as in `AsyncVirtualFileSystem(hop_budget=4, shell_budgets={"lines": 8})`.

## Step 5: Grant a Serving Role on Postgres

VFS makes its tables at first use, so the role it connects as needs `CREATE` on the schema once. If your serving role may not create tables, connect once as a role that may, so the tables are made, then grant the serving role these rights on each table whose name begins `vfs_kernel_`, `vfs_session`, `vfs_job`, or `vfs_call`:

```sql
GRANT SELECT, INSERT, UPDATE, DELETE
  ON vfs.vfs_kernel_meta TO app;
```

Until both are done, VFS refuses its records to the serving role, and the refusal names the grant and each table.

## Step 6: Call Destroy on a Schedule

**Nothing is removed until you call `fs.destroy()`.** A destroy of the root's trash, which is what `destroy()` does with no path, is the retention pass. It removes for good every file deleted longer ago than `trash_days`, ages out expired rows from [Trash History](../reference/trash-history.md), and removes the kernel records that have expired: rows in [Call Log](../reference/call-log.md) past `log_lifetime` (one year by default), jobs past their lifetime, sessions past `session_lifetime` where you set one, and the answers a storage keeps for keyed calls past its `replay_hours`. A session has no lifetime unless you set one, so by default the pass never removes a session, and [Rights History](../reference/rights-history.md) is kept for the life of its mount. Call `destroy()` once a day as the system actor, beside `rebuild`. A `rebuild` runs on a storage directly and empties the mount's trash and trash history without touching the call log.

**Set `log_lifetime` and each mount's `history_days` together.** The call log's `log_lifetime` belongs to the file system and does not change any mount's stored `history_days` (also 365 days by default). When you shorten one, update the other on each mount with `set_history_days()`.

**Run the pass as the system actor.** Any other caller is refused wherever a posture of the file system is below `read_write`, whatever it is granted, and until the system actor's pass runs nothing expired is removed. A file system that masks `destroy` with `deny_ops` runs no pass either. Masking it on the file system your agents use is wise, because a destroy cannot be undone. Then call it from a file system of your own over the same database, with no mask.

```python
from vfs import Authority, SQLiteStorage, VirtualFileSystem

agents = VirtualFileSystem(
    storage=SQLiteStorage(path="vfs.db"),
    deny_ops={"destroy"},
)
schedule = VirtualFileSystem(
    storage=SQLiteStorage(path="vfs.db"),
)

assert not agents.destroy().success
assert schedule.destroy(authority=Authority.system()).success

agents.close()
schedule.close()
```

On SQLite the pass shares the file's one writer with your writes, so run a long pass while the file is quiet. Postgres has no such wait.

## Step 7: Close the Root, and Close a Tool Before Giving It to Some Agents Alone

**Close the root before any caller but the host uses the file system.** A new file system gives everyone `read_write` at `/`. On such an open root, any named caller may grant itself `read` or `read_write` at `/` or at `/mcp`. It may also set a posture of its own deeper in the tree, such as `read_write` at `/reports`, which opens that directory to everyone. A grant only adds, and the deepest posture decides, so closing the root later takes neither away. Close the root first, then open what should be open:

```python
from vfs import Authority, SQLiteStorage, VirtualFileSystem

system = Authority.system()
fs = VirtualFileSystem(storage=SQLiteStorage(path="vfs.db"))
fs.set_posture("/", "none", authority=system)

# Give back the shell's words, which are files of /bin.
fs.set_posture("/bin", "read", authority=system)
```

**Closing the root does not close a mount.** Each mount keeps its own access, and a new storage is open. Give it a posture as you mount it, `fs.add_mount(storage, "/data", posture="none", authority=system)`. That closes the mount's root, and it keeps the grants and the deeper postures the storage already holds.

**Where the root was ever open, clear it before you add a mount.** A grant or a posture that a caller left at `/data` in the root's storage lets its holder remove the mount at `/data` or change its policy. While the mount stands, `grants`, `revoke` and `set_posture` at `/data` reach the mount's storage, so they cannot clear such a row. The query below, run on the root's database, still lists it. For a mount already there, call `fs.remove_mount("/data", authority=system)`, clear the rows at and beneath `/data`, and add the mount again. The files of a mounted database stay.

If the root was ever open to other callers, look for what they left. **On a database, run the query [Who granted a grant that stands today](../reference/rights-history.md#who-granted-a-grant-that-stands-today).** It lists every grant and every posture of a storage at once, at any path, and who made each. A row of `*`, everyone, is a posture, and a caller may have set it. A row made by `system` is the host's, made with `Authority.system()`, or VFS's own: no caller can take that name. The query shows the paths beneath `/mcp` as `/.vfs/mcp`, so the row `/.vfs/mcp/maps` is `/mcp/maps` in every call. Run it on the database of each mount as well. There a path starts at the mount, so the row `/x` of a mount at `/data` is `/data/x` in every call. Then clear what the host did not make, in this order:

1. Set each such posture to `none`, with `fs.set_posture(path, "none", authority=system)`. `revoke` does not take a posture. Do this first, since a posture of `read_write` lets any caller grant again. The posture stays there at `none`, so set it again if you open that path later.
2. Revoke each such grant, with `fs.revoke(path, principal, authority=system)`.
3. Run the query again, and repeat until it lists only what the host made.

**Then look for files a caller left.** A named caller owns each file it creates. It may read, overwrite and delete that file under any posture, and no grant row says so. A file the host overwrites, edits or moves keeps its owner, so a caller who made `/config/keys.md` while the root was open reads what the host writes there later. This query lists each owned file, and the ones in the trash, which their owner may restore:

```sql
SELECT path, owner_id, deleted_at IS NOT NULL AS in_trash
  FROM vfs_entries
 WHERE owner_id IS NOT NULL
   AND kind = 'file'
 ORDER BY path;
```

Where the host relies on such a path, delete the file as the system. Then remove its copy from the trash, `fs.destroy("/trash/config/keys.md", authority=system)`, and run the query again. Repeat this until the query no longer lists the file, since a path may have several copies in the trash. Then write the file again as the system. A file the system creates has no owner. Run the query on the database of each mount as well: the row `/x` of a mount at `/data` is `/data/x`, and `/trash/data/x` in the trash. Read a file a caller left before you keep it, above all a script or a skill.

A root in memory has neither query. Make a new file system, and close it before anyone calls.

`grants` shows the same rows from Python, for one path and the paths above it, and none beneath it. So this cell is a quick look at the root, `/bin` and `/mcp`, and no check of what lies deeper. `granted_by` names the caller who made the row:

```python
for path in ("/", "/bin", "/mcp"):
    held = fs.grants(path, authority=system)
    for row in held.grants:
        print(
            row.path_prefix,
            row.principal_id,
            row.level,
            row.granted_by,
        )
```

[Give Each Caller a Home](give-each-caller-a-home.md) shows the same call for homes.

Because a new file system gives everyone `read_write` at `/`, and `read` at a [tool](../reference/glossary.md#tool)'s path both shows its manual and runs it, any caller holding `read` or above at `/` can call every tool that has no posture of its own. Before registering a tool for some callers alone, close it with `set_posture("/bin/<name>", "none", authority=Authority.system())`, which is taken before the tool is added, and grant `read` (to inspect the manual and run) or `list` (to see the tool's name alone) per principal. The posture closes the tool to callers who hold `/` by its posture; a caller or a group granted `read` at `/` still runs it, because a grant only adds access. On an open root a caller can make that grant for itself, which is why the root is closed first. A posture at `/bin` itself also decides the shell's own words, which are files there: `"none"` takes `ls`, `cat` and `cd` from every caller, and `"list"` lets a caller list the tools and the words and run none of them.

## Step 8: Treat Connected MCP Servers as Untrusted Peer Text

Connecting an external MCP server with `add_mcp` places text written by that server's operator into your agent's context whenever manuals or indexes are read. VFS strips control characters, lone surrogates, and Unicode default-ignorable code points, caps cell, description, descriptor, snapshot, and streamed SSE event sizes, and indents every server-authored line beneath host headings. **VFS cannot clean the words themselves** — prompt instructions written in plain text still reach the model, so connect only servers whose operators you trust with your agents' context, and close `/mcp` with `set_posture("/mcp", "none", authority=Authority.system())` before you connect the first server. A grant made at `/` or `/mcp`, and a grant or a posture made beneath `/mcp`, outlives that close. It lets its holder, or everyone, run a server's tools with any credential the host connected that server with. So find and clear such grants and postures as Step 7 shows, before you connect the first server.

A connected server's tool acts outside VFS — it may send messages, mutate external systems, or start deployments that VFS cannot roll back. Because `read` both shows the manual and runs the tool, grant `read` at `/mcp/<server>/tools/<tool>` with the same care as granting a deployment key, and grant `list` alone where a caller should only see that the tool exists.

A connected server's tool manuals are ranked by `search`, and each one's region text, its first 4,096 bytes, is sent to the file system's tool embedder to make its vector, unless the server was connected with `embed=False`. One server can cost at most 4,096 region texts an hour, counted across every caller's lists of a per-caller server. At most 4,096 of its distinct texts hold a vector, and a tool whose text changed is embedded again no sooner than an hour after its name was last embedded. A server that gives its tools new names is held to the same 4,096 an hour. A text the embedder refuses counts as one of them. A request that fails whole counts none, and is made again after a wait that grows to 30 seconds.

Over Streamable HTTP and stdio, the MCP Python SDK reads a plain JSON HTTP reply or a child-process line whole into memory before VFS's descriptor or resource byte bounds apply. Connecting a server is therefore also an act of trust in the size of replies it sends.

Finally, two loggers write a server's URL, query string included. The SDK logs the URL at `DEBUG` and the MCP session id at `INFO` on its own logger, `mcp.client.streamable_http`. The HTTP library the SDK uses logs every request's full URL at `INFO` on the `httpx2` logger. Keep both loggers configured above `INFO` (for example `WARNING`) in production, so session identifiers and query strings are not written to application logs. VFS leaves both loggers as your logging configuration sets them, because that configuration is yours. A URL in `add_mcp` may carry a query, and a key in that query is still a secret in a string, so pass a server's secret as `credentials=` and keep it out of the URL.

### A Server That Needs a Credential

A [credential](../reference/glossary.md#credential) is written in one header of a request to the one origin you registered, and in no path, row, reply, error or log record. Seven facts bound what that promises.

- **The echo search finds the exact text only.** A reply that holds a credential its connection carried is withheld. A server that returns the credential encoded, in base64 or split across fields, is not caught.
- **Python cannot wipe a string.** A credential lives in memory until the connection that carries it is dropped.
- **A withdrawn caller keeps its lists for a while.** When your store stops answering for a caller, that caller keeps reading the lists it holds until its next call or the next refused walk.
- **`caller_connections` is a count of sockets.** A [per-caller server](../reference/glossary.md#per-caller-server) holds one connection for each actor and set of subjects, and a connection with a session holds a standing stream, and so a socket, while it lives. Where an issuer signs a new actor for each session, a person's connections are bounded only by `caller_connections` and by the hour after which an idle one is closed. A host short of descriptors lowers `caller_connections` and pays an open more often.
- **A per-caller server's snapshots are shared and bounded.** Callers the server gives equal lists share one snapshot, and a server's distinct snapshots together hold at most sixteen times its `catalogue_bytes`, 256 MiB at the defaults. A walk whose lists do not fit closes idle connections that are each the last holder of their snapshot, idle longest first; where none can be closed, its caller is answered `vfs.unavailable.backend` with "this server's lists are too large to hold for another caller".
- **A server's walks in progress are bounded by `caller_connections` times `catalogue_bytes`,** 16 GiB at the defaults. That is a bound and not the expected figure; a host that connects a server with long lists lowers one of the two.
- **An `https` connection goes through the proxy the environment names, and an `http` one never does.** `HTTPS_PROXY` and `NO_PROXY` are read as the HTTP library reads them; the proxy relays a tunnel it cannot read, so the header crosses inside it.

Inside a credentialed connection the records of `httpx2`, `httpcore2` and the MCP SDK's client are dropped, since a response header or a reply may echo the secret; they pass everywhere else.

## Step 9: Rebuild After You Upgrade

**After you upgrade VFS, run `rebuild`.** An upgrade can change how the index's grams are made. Until `rebuild` publishes a new index, a `grep` that reads the index may answer `unavailable`, and the error says to run `rebuild`. Every other call is served while you wait, and so is a `grep` that reads no index.

Upgrade every process on a store before you run `rebuild`. A process older than this rule has no refusal. Beside an index a newer process has rebuilt, it plans with the old fold and can leave a file out without a signal, and a `rebuild` it runs puts the old index back.

An upgrade can also change how files are split for `search`. The `rebuild` after such an upgrade splits every file again, which at ten million files is about four hours of work on four cores. Until it publishes, `refresh` is refused. `grep` and `search` still answer, and they answer in full while no more than 25,000 written files await the index. Past that they answer in part, and the answer says so. So start this `rebuild` when few files are being written, and start no large batch until it publishes.

### Let an Index Pass Start Processes

**An index pass starts up to four short-lived Python processes, and each may take up to 400 MB.** A file is parsed in one of them and never in your application, so a file that makes a parser crash costs that process and not yours. They end with the pass. They are counted for each pass, so a host that runs the passes of two file systems side by side needs memory for eight. Give a container that much memory, and the right to start processes.

A host that cannot start one still builds the index. It splits its files as plain text and reads no reference out of a Markdown file. A limit on processes that is always met, a sandbox that forbids them, and an application frozen into one program all end this way. The pass answers one warning whose `data` holds `"leg": "grammar"`, a count as `unparsed` and the `reason`, and the logger `vfs.storage.backends.database.engine` writes one `WARNING` for each storage. The next `rebuild` on a host that can start a process splits those files again. **Where several hosts share a database, run the passes on those that can start processes.** Otherwise each such file is split twice, and may be embedded twice.

A process that is ended from outside for memory, or that takes over ten seconds because the machine is overloaded, leaves its file split as plain text as well. That file stays so until its text changes, and `rebuild` does not mend it. The pass counts it in a record whose `data` holds `failed`, and `by` with a key such as `python:died` or `python:deadline`. If such a record names a language that gave none before, on a pass that ran while the machine was busy, look at the load and the memory of that host.

## Step 10: Give the Application Its Programs

VFS installs wasiverse, the library that runs programs such as Python and `jq` in a sandbox, and no program. **A program's files are put on the host when the application is built, and no call of VFS downloads one.** A program that is not there when a file system starts is not offered.

Run the download in the build of the application, **as the user the application runs as**.

```bash
wasiverse download --all
```

To fetch only some, name them, as in `wasiverse download jq python`. The command fills two folders: the [program store](../reference/glossary.md#program-store), and the [compiled cache](../reference/glossary.md#compiled-cache), which holds each program as machine code. A compiled cache that another user made is refused, root's included. `WASIVERSE_STORE` and `WASIVERSE_CACHE` name the two folders, and the application needs the same values as the build. Keep the program store on a local disk, since the first call of a file system waits while it is looked at.

Behind a proxy that opens TLS the download fails with `invalid peer certificate`, because the command does not read the machine's own certificates. Fetch the files of the release by other means and name their folder, `wasiverse download --all --from <folder>`, or name in `WASIVERSE_BASE_URL` a mirror of the release that is reached without that proxy. Each file is checked against its pin in both cases.

**Before you offer `sqlite3`, or a program that opens a stored SQLite database, know that it can erase another caller's save.** `python` and `js` can open one too. When two callers write one database and a save is refused, or a run is stopped before its save, SQLite's journal file can stay beside the database. The next program to open the database, even to read it, can then put the old bytes back over the other caller's save, exit 0 and leave no warning. The bytes that were lost stay in the file's versions. Two pragmas prevent it, and they bind only the program that runs them: [A Stored Database](../reference/programs.md#a-stored-database) has both.

### In a Container Image

**Set `VFS_TRUST_COPIED_PROGRAMS=1`.** Unpacking an image makes new files, so the compiled cache in it is a copy, and a copy is refused unless you say to trust it. The folder must keep mode `0700` and each file mode `0600`, and both must belong to the user the application runs as. Set it only for a cache made in the application's own build, because a compiled program is machine code the application runs. Only the value `1` turns it on.

A cache that is refused or missing costs a compile. Where the folder cannot be written, each process compiles each program again at its first run. In wasiverse's own measurement Python took 38 seconds, 107 seconds of processor time and 3.4 GB of memory, which is past the deadline of a shell line. The sign is a Python `RuntimeWarning` that starts `[cache]`.

The other way is to give the cache a folder that outlives the container, and to run the download there once, as the application's user. The setting is then not needed.

### Make the Image Python Starts From

**Every run of Python starts from one image, a file you make once, after the download.** The image is the memory of a Python that has imported every bundled package, so a script finds pandas already loaded.

```bash
wasiverse download --all
vfs python-image /srv/app/python.image
```

Making it takes about ten seconds and writes 98 MB. The command prints the path. If it fails, it prints one line that says why and exits 78. It opens no database and downloads nothing.

Name the file where you build the file system, or to the command that serves it:

```python
from vfs import AsyncVirtualFileSystem

with_python = AsyncVirtualFileSystem(
    python_image="/srv/app/python.image",
)
```

```bash
vfs serve --transport stdio --as alice \
  --python-image /srv/app/python.image
```

`vfs sh` takes the same flag. The variable `VFS_PYTHON_IMAGE` stands in for it with both.

**Run the command as the user the application runs as.** An image made by another user is refused, root's included. So is one that others may write, one behind a symbolic link, and one in a folder that others may write. Whoever writes the image writes code that runs with the rights of every caller of Python, so keep the file as the command made it.

**Make it again when you upgrade VFS or download the programs again.** An image that another release made is refused. Each process reads the file once, so restart the application after you make the file again.

**Without a file, or with one that is refused, the first run of Python makes an image in memory.** Each process then pays about ten seconds, against a second to load the file, and the runs that wait for it hold their places. Your log has one `WARNING` on the logger `vfs.programs.image` that says why. If no image can be made, a caller is answered `vfs.unavailable` and 126, the log gives the cause, and the next run tries again.

**Plan for the memory.** The figure is `program_runs` × (`program_memory_bytes` + about 330 MiB) + 237 MiB. At the defaults, four runs of 512 MiB, that is about 3.5 GiB. A run holds up to `program_memory_bytes`, and a run of Python begins with a copy of the image, about 240 MiB of it. The 330 MiB is the most VFS holds beside one run at the default budgets: copies of the file it is saving, pieces of the files it reads, its input and its output. The last 237 MiB is the image itself, which a process keeps once it has run Python. Set `program_runs` in `shell_budgets` to what the host has room for. Each run also computes on a thread of its own, so where more programs compute at once than the host has cores, they share the cores and each takes longer.

`program_memory_bytes` is what one run may hold, 512 MiB by default, and the image is part of it. A figure near the image's size gives a Python that fails on small tables, and one below it refuses every run of Python with 137. The other programs still run.

### Who May Run a Program

**A posture of `"read"` at `/bin` opens the programs you download, on the day you download them.** An application that closed its root and gave back `/bin` gives every caller, one with no name among them, `python3` and `perl` as well. A program reaches only what its caller reaches, and it is stopped at the budgets of a line, but it is code the caller writes. Set a posture before you download a program to keep it closed: a posture at a path stands when the file comes.

**To close a program, close each of its words.** A posture, a grant or a policy at one path does not hold for another name of the same program. With `/bin/jq` closed, `jaq` still runs.

| Program | Close each of |
|---|---|
| `awk`, `perl`, `sqlite3` | the word itself |
| `jq` | `/bin/jq`, `/bin/jaq` |
| `js` | `/bin/js`, `/bin/node`, `/bin/bun`, `/bin/qjs` |
| `python` | `/bin/python`, `/bin/python3` |
| `rg` | `/bin/rg`, `/bin/ripgrep` |
| `utils` | each of its 16 words by itself; none runs another |

**A file system that runs programs needs a root that VFS may write at `/bin`.** Where the root is mounted at `"read"`, or masks `write`, no program is listed and a line that names one answers 127. The words of the shell still run in a line there.

**A program can call eight verbs by name when its caller asks.** They are `search`, `glob`, `grep`, `stat`, `read`, `write`, `edit` and `delete`, and [The Door](../reference/programs.md#the-door) has them in full. Each call is judged as the caller of the run. The ask, `VFS_DOOR=1` in the variables of the run, is no permission: a stored script can set it for the programs it starts, in the name of whoever runs the script. To keep the door shut, deny it in a policy:

```python
from vfs import Decision, ExecStep, policy


@policy
async def no_door(step: ExecStep) -> Decision:
    if (step.env or {}).get("VFS_DOOR") == "1":
        return Decision.deny("the door is shut here")
    return Decision.allow()


fs.add_policy(no_door)
```

The program is then not run, and the status is 126. That holds for a word typed in a line, for one a stored script starts, and for a direct call.

### Before a Server Forks Its Workers

**Make no call of VFS's verbs, and no call of wasiverse, before the process forks.** A server may make its file system and then fork its workers, and each worker can run programs. A server that makes a call first starts wasiverse's engine in the parent, and no worker it forks afterwards can run a program. **Make the first call in the worker, after the fork.** In a worker forked too late, a program answers 126, and your log has one `ERROR` on the logger `vfs.base` that says so. **Over SQLite it is worse: the worker's first call can wait and never answer**, because the worker holds the parent's open connection to the database and not the thread that served it.

### When a Program's Files Have Gone

A caller whose program lost its files is answered `vfs.unavailable.program` and exit status 126, and is told no folder of yours. Your log is told the rest, in one `WARNING` on the logger `vfs.programs`. It names the program, the store, and the command that restores the files.

```text
jq did not run: the files of the program jq are not right in the store /srv/app/programs: jq is not downloaded; run 'wasiverse download jq' first
```

Which programs are there is read once, when a file system starts. After you fill the store of a running application, start the application again.

## What You Did

- **You gave the root a database.** VFS keeps its records, including the call log, in the root's own database, and a root in memory keeps them in memory.
- **You kept the records with the files.** A database mounted beneath a memory root keeps only its files, and VFS warns once when that is the shape.
- **You chose the engine for the load.** SQLite for a local application, Postgres for long batches and many writers.
- **You scheduled the retention pass.** `destroy`, run once a day as the system actor beside `rebuild`, removes what has expired from the trash and the kernel's records including the call log, and nothing is removed until it runs.
- **You closed the root before anyone else used it.** Where it was ever open, you ran the query that lists every grant and posture, set each posture the host did not make to `none`, and revoked each grant it did not make, because both outlive a posture set later at `/`. You cleared the root before you added a mount, and replaced each file a caller had made at a path the host relies on.
- **You closed a tool before granting it.** A `"none"` posture at `/bin/<name>` keeps the tool from callers who were granted nothing, and leaves them the shell.
- **You bounded and isolated connected MCP servers.** You closed `/mcp`, treated server descriptions as peer text, trusted connected servers with reply sizing, and kept the SDK's transport logger above `INFO`.
- **You rebuild after an upgrade.** Until the rebuild publishes, a `grep` that reads the index may answer `unavailable`.
- **You gave the application its programs.** `wasiverse download` ran in the build, as the user the application runs as, and no call downloads anything. A posture at each word of a program closes it.
- **You made the image Python starts from.** `vfs python-image` ran after the download, as the same user, and you named its file to the application.
