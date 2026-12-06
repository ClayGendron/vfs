# Where clipped output lives, and what a temporary directory is in a governed namespace

A research memo of 2026-12-05. It informs one ruling of that day and the choice the ruling leaves. The ruling: output a shell line prints beyond what its reply holds is saved as a normal file. The choice: where that file lives, between a pre-defined path that acts as a temporary directory seen only by the session that wrote it, and a place the host decides. Nothing here is built and nothing in `src/` was changed.

Every claim is labelled. EXECUTED: something was run on 2026-12-05 and its output is reported. READ: a source was opened, cited by path and line or by URL. INFERRED: reasoning from the two.

## Sources

- Two studies made for this memo, each with its sources, commits, licences and labels: [where agent tools put clipped output](studies/01-where-agent-tools-put-clipped-output.md) and [temporary space in operating systems and databases](studies/02-temporary-space-in-operating-systems-and-databases.md). Nine reference clones were refreshed to their default branch on 2026-12-05; four were dirty and were read as they stood, and each study names them. No code was copied.
- Two claims of the first study were checked again for this memo. EXECUTED: `libs/deepagents/deepagents/middleware/filesystem.py:2105–2107` at `c35a68b1a` builds the eviction prefix from `CompositeBackend.artifacts_root`; and the session directory of the tool that ran this work holds a `tool-results` folder of saved outputs.
- vfs on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs` at `4d8a61b2`, whose `src/` is `dev`'s at `64179203`.
- The instructions a coding harness gives its own model about temporary files, read from the system prompt of the session that did this work (Claude Code 2.1.337).

## What vfs holds today

- READ `documentation/reference/access-levels.md:45–49`: a named caller owns each file it creates; an owner may always read, overwrite, edit and delete its own file, whatever level it holds at the path, `none` included; a file written by the system or by a caller with no name has no owner. At `none` the path does not exist for anyone else (`:9`, the table at `:21–37`).
- READ `src/vfs/authority.py:392–404`: the system actor stamps the owner its write declares. READ `:259–270`: an authority with exactly one subject owns what it makes; a set of subjects owns nothing, and so do the system and the anonymous caller.
- INFERRED from the two: the kernel can write a file into a directory where everyone holds `none`, owned by the one person the call is for, and that person alone can read it. No grant row is made. A call for several people, or for nobody, gets no file it can read this way.
- READ the same table: creating a file needs `add`, and `add` includes `read`. No level lets a caller create in a directory and see only its own files there. An agent therefore cannot write a file of its own into a directory held at `none`.
- READ `src/vfs/base.py:327–339`: `add_mount(storage, path, posture=...)` attaches a storage at a path. READ `src/vfs/storage/backends/database/backend.py`, the constructor: a storage takes `trash_days` and `posture`. No option was found that leaves a storage's files out of the index or the embeddings (looked in the constructor and by search for an index switch in `src/vfs/base.py`, `src/vfs/mounts.py` and the database backend).
- READ `documentation/how-to/take-vfs-to-production.md:74`: nothing is removed until the host calls `fs.destroy()`, and that pass removes deleted files past `trash_days`. Nothing expires a live file.
- READ [the session spec](../../2026-11-22-a-session-is-stored-named-and-forked/spec.md), its terms and decision 1: a session is a record the kernel keeps, named by its owner key and an id the host chooses, with no path in the namespace. A host reaches one through `fs.session(authority, id)`. Rights are given to a person, a group or everyone (`access-levels.md:51–60`), never to a session.
- READ `documentation/reference/shell.md:23, 80`: the shell writes through `> f`, `>> f` and `tee`. It has no `mktemp`, and no `TMPDIR` is documented.
- READ [the run-record spec](../../2026-11-25-every-shell-call-leaves-a-run-record-as-rows-in-the-root-bindings-storage/spec.md), decision 1 and choice 1: the record it specifies is private kernel rows projected as two files for every completed line, and "ordinary owner-only entries" was the side not taken. The ruling of 2026-12-05 takes that side for clipped output.

## How often output is clipped

EXECUTED on the local transcripts of one coding harness, counts and sizes only: 125,788 shell tool calls, and 513 tool results of any tool saved to a file for size. The saved files have a median of 41,395 bytes, a ninetieth percentile of 97,071, a largest of 7,969,074, a mean of 108,129 and a total of 55 MB; seven are over 1 MiB. The marker's text occurs on 996 transcript lines, which counts a result and any later mention of it.

INFERRED: between 4 and 8 shell calls in a thousand print more than that harness's inline limit of about 30,000 characters, which is near the 30,000-character render cap the shell memo of 2026-10-15 proposed for vfs. The figure is one person's coding work under a model told to keep output short; a deployment of another kind will differ, and the share is not known for vfs.

At the reference deployment's 150,000 calls a day, that share is 600 to 1,200 saved files a day and 65 to 130 MB a day at the measured mean. A design that writes for every line writes 150,000 times a day, about 125 to 250 times as often.

## What agent tools do

All READ in [study 01](studies/01-where-agent-tools-put-clipped-output.md) unless marked.

1. **Saving has replaced clipping.** Claude Code, Gemini CLI, opencode, deepagents, OpenHands and Cursor write the whole output to a file and return a preview with the path. Codex and the OpenAI Agents SDK still clip and keep nothing. The reason given in writing is the same in each case: Claude Code's changelog, "saved to disk instead of truncated, allowing Claude to read the full content"; Cursor, truncation "can lead to data loss"; Manus, "overly aggressive compression inevitably leads to information loss".
2. **The product fixes the place, in every tool but one.** The place is keyed by a session, a thread or a project the tool already tracks, and the model is shown the path in full. What a user or developer may set is the size at which saving begins.
3. **deepagents is the one that lets the developer choose, and it does so by routing a fixed name.** The saved file is always `{artifacts_root}/large_tool_results/{tool_call_id}`. A `CompositeBackend` sends each path to a storage backend by its longest matching prefix, and the backend chosen sets the scope and the lifetime: one conversation thread for the default backend, or a namespace the developer's function returns. Anthropic's memory tool has the same shape for one name: the model always sees `/memories`, "a prefix that your handler maps onto real storage".
4. **Every tool that saves has a clock.** Seven days in opencode, thirty in Claude Code, the life of the thread or the container elsewhere. Claude Code also caps a saved file at 64 MiB and all saved results at 1 GB.
5. **A save that fails still returns the clipped text.** opencode adds the reason.
6. **The marker is one fixed line** that gives the size, the path and, in deepagents and OpenHands, how to read a part of the file. opencode once told the model to hand the file to another agent and removed that.
7. **MCP gives a server no session.** The 2026-07-28 revision removed protocol sessions: "Servers that need cross-call state use explicit, server-minted handles passed as ordinary tool arguments". INFERRED: a served vfs cannot key a directory by conversation unless a tool takes a handle, which [the approvals draft](../../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md) leaves open as its choice 2.

## What a harness tells its own model

EXECUTED: read from the system prompt and the tool results of the session that did this work.

- The model is given one scratch directory by its full absolute path, in the block that describes its environment. The path holds the project and the session id. The model is never asked to find or to choose the place.
- It is told to use that directory for temporary files in place of the system's `/tmp`, that the directory is specific to the session and apart from the project, and that writes there need no permission prompt.
- It is told the directory may be cleared, "so anything the user will want to keep belongs somewhere durable instead". The first study reads the changelog entry that added this sentence.
- It is told to write the complete path whenever it names a file there to a person, because a shortened path is read against another directory.
- The harness's own overflow lands in folders beside the scratch folder and never inside it: saved tool results in `tool-results`, the output of background work in `tasks`. Each tool result that points at such a file gives the path in full.
- After a long conversation is summarised, the summary names the file that holds the whole transcript.

INFERRED, five lessons. The place is named to the model and is never discovered by it. What the harness writes and what the model writes are kept in separate folders under one root. The session is in the path, and what is enforced is the operating system's user. The expiry is said before anything is written. Writes to the place are approved in advance.

## What operating systems and databases do

All READ in [study 02](studies/02-temporary-space-in-operating-systems-and-databases.md) unless marked.

1. **A fixed name, resolved to a place the operator chose.** A program opens `/tmp` under systemd's `PrivateTmp=`, under pam_namespace and on Plan 9, and each caller is given a different directory the unit file, `namespace.conf` or `/lib/namespace` picked. A Postgres session writes `pg_temp`, the server reads it as `pg_temp_<n>`, and `temp_tablespaces` decides where the bytes lie. A SQLite connection writes `temp`, and the application or the environment picks the directory. The program learns nothing and changes nothing.
2. **The scope is an identity the system already tracks.** A user, a service, a name space, a database session, a connection, a pod, an application. None of the ten systems asks the program for a session id.
3. **A shared temporary directory failed, and private places replaced it.** Guessable names, races and links between users in a world-writable `/tmp` are behind what the Linux documentation calls "hundreds" of reports. The answers came in three layers: safer files (`mkstemp`, mode 0600), kernel rules for sticky directories, and then a place per caller (`PrivateTmp=`, a per-user `TMPDIR` on macOS, `XDG_RUNTIME_DIR`, pam_namespace). Where a system cannot resolve a name per caller it puts the caller in the name: plan9port builds `/tmp/ns.<user>.<display>`.
4. **A lifetime ends with its owner where the system sees the owner end, and by age where it does not.** Last close, service stop, last logout, session end and pod removal are the first kind. Shared `/tmp` (10 days under systemd's shipped rule), `/var/tmp` (30), and the macOS per-user directory (3, by the cleaner's own settings) are the second, with the age set by the operator.
5. **Cleaning by age removes a file still in use unless its user signals.** systemd's cleaner skips a file under a lock; the XDG rule asks for a touch every six hours. Postgres drops a leftover only when the session that owned it is known to be dead.
6. **A limit has a penalty, and the penalties differ.** A full temporary file system fails the write. Postgres cancels the transaction. Kubernetes removes the pod.

## What follows for vfs

All INFERRED.

1. **The two options are one design in the prior art: the name is fixed and the place is chosen.** The model is told one path. What stores the files behind it is the operator's choice, made outside the program. vfs already has the operator's instrument: a mount. A temporary directory can be a path with a default home, a directory of the root storage, which a host moves by mounting a storage of its own at that path. Choosing the place then needs no new argument.
2. **A directory seen only by its session cannot be enforced by rights, and over MCP it cannot be named.** Rights know people and groups, and a served call carries no conversation. What can be had is of two kinds.
   - **Private files in one shared directory.** The kernel writes each file with its owner declared, in a directory everyone holds at `none`. Nearly all of it is built. It serves clipped output and nothing else: an agent can create nothing there, a call for several people gets no file, and every caller's names share one directory, which is the shape that failed in point 3 above. Names the kernel makes from a call id do not collide.
   - **A directory that resolves per caller.** The router reads the temporary path as a different directory for each caller, as `pg_temp` and a bound `/tmp` are read: by the session's key where the call came through `fs.session`, and by the owner key otherwise. It gives an agent a real temporary directory to create and list in, it gives each caller its own names, it serves a call for several people, and it is seen by one session wherever a session exists. Where the kernel sees a session removed, its directory can end with it. It is new work in the router and was not read against the code.
3. **In the root storage a saved file costs what any file costs.** One `write` is 16 statements (the shell memo of 2026-10-15) on the writer the nightly batch holds, so on SQLite a clipped line waits behind a batch as the run record's write did; the unclipped 992 lines in a thousand do not. The file is indexed and embedded with the corpus: 65 to 130 MB a day of output against about 200 MB a day of organic text, 50,000 writes at the 4 KB median. A storage of its own at the temporary path has its own writer, and a storage that indexes nothing would need an option that does not exist.
4. **The lifetime is an age the host sets, and something must call the cleaner.** vfs runs no work of its own between calls. The retention pass is the one place a host already calls, and it removes only what was deleted. A temporary directory needs that pass, or another, to remove live files past an age.
5. **The marker is one line that names the whole path, and a failed save returns the clipped text with its reason.**
6. **An agent is told the path where it reads its tools.** The `cli` tool's description and the shell's `TMPDIR` are the two places the prior art uses.

## Not checked

- The share of clipped lines for vfs's own callers. The figure above is one harness on one machine.
- Whether a listing at `none` shows an owner its own files.
- What the router must change to resolve a path per caller, and what a move or a copy across that boundary does.
- Whether a temporary file should keep versions, go to the trash on delete, or be found by `search`.
- The size at which saving begins, and the size at which a save is refused.
- The dirty clones (gemini-cli, linux, plan9, 9front) were not refreshed. Claude Code's internals were read from its documentation, its changelog and the strings of its binary.
- Nothing was run against vfs.

## One line

Every mature system gives its programs one fixed name for temporary space and lets the operator choose what is behind it, scoped by an identity the system already tracks, and vfs can do the same with a path and a mount.
