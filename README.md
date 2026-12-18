# VFS — Governed Data Access for AI Agents

<p align="center">
  <a href="https://pypi.org/project/vfs-py/"><img src="https://img.shields.io/pypi/v/vfs-py" alt="PyPI version"></a>
  <a href="https://pypi.org/project/vfs-py/"><img src="https://img.shields.io/pypi/pyversions/vfs-py" alt="Python"></a>
  <a href="https://github.com/ClayGendron/vfs/actions/workflows/test.yml"><img src="https://github.com/ClayGendron/vfs/actions/workflows/test.yml/badge.svg" alt="Tests"></a>
  <a href="https://codecov.io/gh/ClayGendron/vfs"><img src="https://codecov.io/gh/ClayGendron/vfs/branch/main/graph/badge.svg" alt="Coverage"></a>
  <a href="https://github.com/ClayGendron/vfs/blob/main/LICENSE"><img src="https://img.shields.io/github/license/ClayGendron/vfs" alt="License"></a>
</p>

**One namespace of everything an agent can see, search, and change. You decide what's in it.**

Frameworks build the agent. Control planes set the policy. Gateways check the tool call. vfs enforces it on the data itself — the files, rows, and tools the agent actually touches.

```bash
pip install "vfs-py>=0.1.0a1,<0.2"
```

## Why a file system?

Your agent has driven Unix through its entire pretraining — it already knows `ls`, `grep`, and `cat`. Mount your database as a file system and that training becomes your interface: no tool schemas to design, no prompt engineering to teach. And because the namespace is backed by the database you already run, there is no new infrastructure to stand up either — it works for the agent, and it works for you.

## One namespace, mounted from your stack

A `VirtualFileSystem` node routes a namespace. Give it a storage backend and it serves files; mount other storages into it and it routes across them. Agents see one tree; each subtree is answered by whatever store owns it. The same verbs come in two faces with one import line between them: `VirtualFileSystem` is synchronous, for scripts and notebooks; `AsyncVirtualFileSystem` is the async kernel, for servers and agents.

Synchronous, for scripts and notebooks:

```python
from vfs import SQLiteStorage, VirtualFileSystem

with VirtualFileSystem() as root:
    root.add_mount(SQLiteStorage(path="knowledge.db"), "/knowledge")
    written = root.write(path="/knowledge/policies/mfa.md", content="All logins require MFA.", parents=True)
    found = root.grep("MFA", paths=("/knowledge",))
assert written.success and found.success
```

Asynchronous, for servers and agents:

```python
from vfs import AsyncVirtualFileSystem

# PostgresStorage(url=...) takes the same arguments. Engine arguments size the pool the storage builds.
enterprise = SQLiteStorage(
    path="enterprise.db",
    engine_arguments={"pool_size": 5, "pool_pre_ping": True},
)

kernel = AsyncVirtualFileSystem()
await kernel.add_mount(enterprise, "/enterprise")
await kernel.add_mount(SQLiteStorage(path="knowledge.db"), "/knowledge", permissions="read")

written = await kernel.write(path="/enterprise/policies/mfa.md", content="All logins require MFA.", parents=True)
result = await kernel.grep("MFA", paths=("/enterprise",))
ranked = await kernel.search("do logins need a second factor?", limit=10)
assert written.success and result.success and ranked.success
```

A `VirtualFileSystem()` built with no `storage` gets an `InMemoryStorage` at `/`: an `SQLiteStorage` over a private in-process database. Writes outside every mount land there and live as long as the process; pass `storage=` to put something durable at the root.

Mounts can be bound at any depth, and every path an agent sees stays in its own coordinates: results are rebased on the way back up, so `/enterprise/policies/mfa.md` is the same name no matter which store answered it.

## The verb surface

Every node speaks the same small vocabulary. Verbs take paths in, return one answer out, on one envelope.

| Family | Verbs | What they answer |
|---|---|---|
| Read | `read` · `stat` · `ls` · `tree` | point reads (whole or byte `range`) and listings |
| Find | `glob` · `grep` · `search` · `traverse` | *where it sits · what it says · what it means · how it connects* |
| Mutate | `write` · `edit` · `delete` · `mkdir` · `move` · `copy` · `chmod` · `mkedge` | changes; `delete` is reversible through the trash and `restore` |
| Execute | `exec` | run the thing at a path with words and input |

Every family follows the same contract — paths in, one answer out.

## Sending a call twice

When a connection drops after a mutating verb runs, a caller can safely resend the same call under a `request_key`: the storage keeps the committed answer for that caller and key, so resending returns the first answer marked with `ErrorKind.replayed` instead of applying the change a second time.

```python
from vfs import Authority, ErrorKind, Principal

alice = Authority.of(Principal("alice"))
await kernel.grant("/enterprise", "alice", "read_write")

first = await kernel.write(
    path="/enterprise/audit.log",
    content="deploy v1\n",
    append=True,
    request_key="deploy-log-1",
    authority=alice,
)
again = await kernel.write(
    path="/enterprise/audit.log",
    content="deploy v1\n",
    append=True,
    request_key="deploy-log-1",
    authority=alice,
)
assert first.success and again.success
assert (await kernel.read("/enterprise/audit.log", authority=alice)).one().content == "deploy v1\n"
assert [e.kind for e in again.errors] == [ErrorKind.replayed]
```

## Find anything from every angle: glob, grep, search, traverse

A file carries information four ways — where it sits, what it says, what it means, and how it connects. VFS gives each signal its own verb. Each answer names the paths it found as `paths`, and each of the four takes `paths=`, so one verb's answer is the next verb's scope and they combine instead of competing.

```python
await kernel.glob("**/*.md", paths=("/enterprise",))              # where it sits — match names and structure
await kernel.grep("logins", ext=(".md",), before_context=2)       # what it says — match content, ripgrep-style
await kernel.search("do logins need a second factor?", limit=10)  # what it means — one fused, ranked list
await kernel.traverse("inbound", "/enterprise/policies/mfa.md")   # how it connects — what points at this policy
```

- **`glob`** answers by *location*: names and structure, the shape of the tree.
- **`grep`** answers by *content*: literal or regex matching with the options agents already know — case modes, context lines, include/exclude globs.
- **`search`** answers by *meaning*: text in, one ranked list out. The caller never picks a retrieval strategy — the backend fuses whatever signals it has (lexical, vector, graph) and owns the ranking. With no embedding provider configured, the lexical leg answers alone and the result says so.
- **`traverse`** answers by *connection*: typed edges between files are first-class, and four methods walk them like any other query — `inbound` (what points at this), `outbound` (what this points to), `neighborhood` (both), and `meet` (the subgraph that joins a set of files). A walk is one chunked SQL statement per hop, bounded by the nodes it reaches on every engine; the caller's rights are judged on every hop, so nothing is ever reached through a file the caller may not name. The answer is a `Graph`: its `nodes` are the files the walk reached, each with its `depth` from the nearest start, and its `edges` are every edge among them. It prints as a tree with the edge types on the lines.

Searches scope naturally: pass `paths=` to search a region, or nothing to search the whole namespace — the query fans out to every mount that can answer it, and mounts that can't are skipped rather than failing the sweep. A search with no path also ranks the manuals of the tools the caller may read, under `/bin` and `/mcp`, beside the files; `globs_not=("/bin/**", "/mcp/**")` leaves them out.

## One envelope, classified errors

Every verb returns an answer on one envelope, `Outcome`: a verb that finds or changes entries returns `Rows` carrying the typed rows of that verb (an `EntryRow` from a read, a `GrepHit` from `grep`, a `SearchHit` from `search`, whose answer is a `Ranking`), `traverse` returns a `Graph` of nodes and edges, the rights verbs such as `grant` return `Grants`, and `cli` and `exec` return a `Run`, what a program printed and how it exited. Answers of rows merge with `|`, so multi-mount answers compose losslessly — and failures are values, not exceptions: errors come back classified (`not_found`, `wrong_kind`, `unsupported`, `permission`, `invalid`, `cross_mount`, …) so an agent can branch on the kind instead of parsing a traceback. A raw exception always means a bug, never a bad input. Answers also round-trip a wire payload (`to_payload(include_bytes=True)` / `from_payload`); the default `to_payload()` leaves every row's bytes behind, and is what will cross the MCP boundary as structured content.

## Everything is a file

Files and directories live in one namespace. The root keeps seven Unix names for what vfs serves itself; every other name at the root, and every name inside a mount, is the host's:

```
/bin/                                    the shell's words, bash's builtins and a host's tools, held by the root storage
/bin/grep                                a word of the shell: its manual, and what `exec` runs
/bin/word_count                          a tool the host registered: its manual, and what `exec` runs
/dev/                                    the four streams of a line (null, stderr, stdin, stdout)
/home/                                   each caller's own files, held by the root storage
/mcp/                                    one directory per connected server, served by the router
/mcp/maps/tools/geocode                  a connected server's tool: its cleaned manual under `/mcp`
/proc/                                   reserved for the mount table and running work
/tmp/                                    each session's folder, held by the root storage
/trash/                                  deleted files across every mount, served by the router
/enterprise/auth.py                      an ordinary file in the host's tree
```

Four of the seven (`dev`, `mcp`, `proc`, `trash`) are views answered by the router and stored in no storage; `bin`, `home` and `tmp` are held by the root storage, and only the system writes beneath `/bin`. A deleted file stays addressable through the trash view, and `restore` brings it back. Chunks, versions and edges belong to their file and are reached through it, never by a path of their own. An edge may also name a tool at `/bin/<name>` or a connected server's tool at `/mcp/<server>/tools/<name>`, so a skill links to the tool it uses and `traverse` finds each from the other; no caller writes beneath `/bin` or `/mcp`.

A skill has no special place either: any directory that holds a well-formed `SKILL.md` is one, wherever it is stored, and `fs.cli("skills /team", authority=agent)` lists each skill beneath `/team` the agent may read, its directory and its description, one a line.

## Storage is composed, not inherited

A node *holds* its storage rather than *being* it. Backends implement small protocol families — reads, pattern search, ranked search, mutation, traversal, exec — and a backend claims only the families it genuinely supports. A node's `capabilities()` are derived from what its backend actually declares, so a partial backend (an MCP tool catalog that only does `ls`/`read`/`exec`, a store without ranked search) is a first-class citizen, not a liar.

```python
from vfs import InMemoryStorage, VirtualFileSystem

node = VirtualFileSystem(storage=InMemoryStorage())  # an SQLiteStorage over a private in-process database
assert {"read", "glob", "grep", "search", "write"} <= node.capabilities()
node.close()
```

A database backend builds its engine from a URL, owns it, and disposes it at `close()`. Pass `engine_arguments=` for what a URL cannot carry (the pool's size and class, `pool_pre_ping`, `connect_args`, `async_creator` on Postgres). The engine is at `storage.engine` for listeners alone: put a `do_connect` hook or tracing on `storage.engine.sync_engine`, and open no connection or session on it, which beside a call on an in-memory storage costs the database.

Permissions compose the same way: each node carries a permission map (`"read"`, `"read_write"`, or a per-prefix map of those two), enforced at the routing chokepoint before anything dispatches. The map lives on the node, not on the data: two nodes over one schema do not see each other's maps.

## Where this is heading: MCP-native

The namespace is designed to be an agent's whole toolbox behind one MCP tool: verbs as the call surface, answer payloads as structured content, tools discovered at paths instead of preloaded into context. The same design runs the other direction — mounting external MCP servers into the tree as just another backend. The wire contract and MCP mount stories are drafted, not built.

## Known limits

What the tree does not do yet, and where each decision lives.

- **Permissions are enforced at the node.** The mount-level and per-prefix map is checked before dispatch; row-level grants are landed ([spec 058](context/specifications/archive/058-row-level-permission-grants/spec.md)).
- **A fresh storage's posture is `read_write`.** Until its posture changes, an anonymous caller may read and write on it. `add_mount(storage, path, posture="none")` mounts a storage closed, with the posture in force before the mount can be reached. Row grants and postures take the rungs of one ladder — `none`, `list`, `read`, `add`, `contribute`, `read_write` — and every verb's rung is one entry in a table.
- **`move` and directory `copy` do not cross a mount boundary.** They come back `cross_mount`. A file `copy` crosses mounts as a bounded, verified `read` on the source mount and `write` on the destination mount, carrying one `INFO` `cross_mount` record per mount pair.
- **`edit` does not touch a binary body.** It refuses `wrong_kind`; replace the bytes with `write(data=...)` ([spec 154](context/specifications/archive/154-errors-are-facts/spec.md)).
- **Neither face is a storage and neither can be mounted.** `add_mount` and `storage=` take a storage backend, and either face handed to them raises a `TypeError`; mount the storages a kernel holds instead.

## Status

- **Implemented (v2 core):** typed path grammar, models, the classified result channel, the op vocabulary, node permissions, the full async mount router — spine listings, capability gating, batched and fanned-out dispatch — and the database backend on the storage protocol: reads, writes, `glob`, `grep`, `search` with its lexical and vector legs and the cross-mount rerank, the trash arc, identity and row-level grants, binary bodies with text renderings. 4,564 tests at 100% coverage, green on SQLite and Postgres.
- **Under review:** row-level grants at scale (specs 058 and 150) and binary bodies (spec 152).
- **Next:** the MCP surface (serve the namespace as one tool; mount MCP servers), the local file backend, the graph engine re-homed behind its protocol family, tools at paths, and a version row on every mutation.
- **Released:** the newest alpha of this rebuild is on PyPI as `vfs-py`; the [releases](https://github.com/ClayGendron/vfs/releases) are the changelog. The `0.0.x` releases are yanked.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Apache 2.0. See [LICENSE](LICENSE).
