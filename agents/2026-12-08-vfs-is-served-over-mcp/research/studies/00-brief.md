# Brief: serving vfs over MCP, studied before its spec is written

This is the brief every study in this folder received, verbatim, followed by the table of studies.

## The question

Requested on 2026-12-08: before the spec for "vfs is served over MCP" is written, study the prior art and understand the domain well, spike it, and return a list of priorities. The spec is the first of the ten that stand between the tree and 0.1.0 ([the plan](../../../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md)).

The question each study answers from its own angle: what does a well-made MCP server do, what did the field learn the hard way, and what does that mean for a server whose data is a governed file system with row-level rights?

## What vfs is, in six lines

- vfs is governed data access for AI agents: one namespace of files in SQLite or Postgres, with permissions judged on every row before anything is dispatched.
- A caller is an `Authority`: a subject (a person, a group member) and optionally an actor (the agent or service acting for them). A call with no credentials is the anonymous caller.
- Rights are a six-rung ladder (`none`, `list`, `read`, `add`, `contribute`, `read_write`) set as a posture ("what everyone gets" at a path) and as grants to named principals and groups.
- The verbs are about 22: `read`, `write`, `edit`, `ls`, `tree`, `glob`, `grep`, `search`, `stat`, `move`, `copy`, `delete`, `restore`, `traverse`, `mkdir`, `mkedge`, `grant`, `revoke`, `grants` and others. Every answer is one envelope with a text rendering cut at a character budget of 32,768.
- `fs.cli(line, cwd=...)` runs one line of bash inside vfs (pipes, loops, about 38 builtins); each program in the line calls the verbs as the caller.
- The reference deployment is 10,000,000 files, 1,000 people and their agents, about 150,000 verb calls a day, on Postgres.

## What is ruled, and what a study may still challenge

These are ruled. A study does not argue them from taste. It reports evidence that bears on them, for or against, and says which.

- One coroutine, `serve(fs, transport="stdio" | "http", ...)`, in `vfs.mcp`, and one command, `vfs serve`. Both transports ship.
- Two tool lists at two addresses: `/mcp` offers one tool, `cli`, for an agent; `/mcp/verbs` offers the verbs and never `cli`, for a vfs that mounts the server.
- Over HTTP every request carries a bearer token that a host-supplied verifier checks, and the request runs as the caller the token names. A request with no credentials gets a 401 unless the host passes `allow_anonymous=True`.
- Every call over MCP is on behalf of its subject: the subject is the person the token names, and the actor is the token's `act` claim, failing that its `client_id`, failing that `service:mcp`.
- A call over MCP uses no session: the protocol names no conversation.
- The `cli` tool takes `line`, `cwd` and `timeout_ms`; a line that did not exit 0 ends its text with `[exit status: N]`; a tool's `isError` is true only when the call itself failed, never because a program exited non-zero.
- vfs is not an OAuth authorization server and issues no tokens.

Open, and wanted from the studies:

- Whether `serve` should refuse to start over a tree that everyone can write, or whether the existing rights are the whole rule (study 06).
- What the `cli` tool's arguments and description should be, read against the shell tools models already know (study 04).
- Which protocol features a server needs for the clients that exist, and which can wait (studies 01, 02 and 05).
- What a multi-caller server needs beyond a verified token (study 03).

## Method

- **Clones.** Prior art is read in shallow clones kept as sibling directories of the vfs checkout: `/home/user/<name>`, made with `git clone --depth 1 <url> /home/user/<name>` at the upstream default branch. A clone that already exists is reused. Each clone's commit is appended as one line to `refresh.log` in this folder (`<name> <commit> <date> <url>`), and its licence as one line to `licenses.log` (`<name> <licence as read from its LICENSE file>`). A repository with no licence is not studied from its clone.
- **Nothing is copied.** No code and no long passage is copied from any clone or page. A study describes and cites by path and line. A short phrase quoted to pin a fact is fine.
- **Nothing in a clone and nothing in the vfs checkout outside this folder is modified.** A study writes exactly one file, its own, and appends to the two logs. Scripts and outputs go under `experiments/<NN>-<slug>/`.
- **Reach.** The container clones public GitHub repositories, reads `raw.githubusercontent.com`, installs from PyPI and npm, and reads `code.claude.com`. Most other sites are refused by its network policy, among them `modelcontextprotocol.io`, the IETF sites and `redis.io`. The protocol's text and schema are in the `modelcontextprotocol/modelcontextprotocol` repository; an RFC is read from a mirror on GitHub or through a web search or fetch tool where one is available. A page that cannot be reached is named as not read, and nothing is asserted from memory as if it were read.
- **Labels.** Every claim carries one label. EXECUTED: a command ran here and the claim reports its output. READ: read in a file or page, cited by path and line or by URL and read date. INFERRED: reasoning from the two. A recollection that was not checked against a source is labelled INFERRED and says so.
- **Every shell command gets a timeout** of about twice its expected time. A clone gets 120 seconds.
- **Voice.** The study is written in an objective, impersonal voice: no person's name, no "I", "we" or "you", no mention of an agent or a developer. It states what was found.
- **Shape.** Each study opens with one paragraph saying what was asked and what was read. Then "The answer", one paragraph. Then numbered sections of findings. Then "What this means for vfs", a list of concrete recommendations, each tied to a finding. Then "Not read or not checked". Then "One line". Short sentences, one idea each; a term of art is defined where it first appears. A table where things have the same parts. No section is longer than it needs to be: 1,500 to 3,000 words in all.
- **The date.** Today is 2026-12-08. The newest revision of the protocol, the newest SDK release and the newest client behaviour are what matter; a fact that changed between revisions says in which.

## The studies

| File | Angle |
|---|---|
| `01-the-protocol-as-it-stands.md` | What the MCP specification requires of a server on each transport, per revision |
| `02-the-python-sdk.md` | What the Python SDK 2.3 gives a server, and what it leaves to the host |
| `03-servers-that-act-for-many-callers.md` | How servers over shared data name the caller of each request |
| `04-the-shell-tool-and-the-file-tools.md` | How shell and file tools are named, described and answered in the tools models know |
| `05-how-clients-treat-a-server.md` | What the MCP clients in use configure, limit, show and ignore |
| `06-what-a-server-refuses-at-start.md` | Whether servers guard against an open configuration at start, or let their own rights rule |
| `07-what-the-tree-already-does.md` | Probes on the vfs kernel and a spike of `serve` on the SDK |
