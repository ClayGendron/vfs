# Clipped output is saved as a normal file in its session's folder under `/tmp`

A draft, written on 2026-12-05 from rulings of that day. It is not reviewed, and nothing is built. The facts were read on `dev` at `64179203`, in the specs named below and in [the memo of that day](research/2026-12-05-where-clipped-output-lives-and-what-a-temporary-directory-is.md); nothing was run against vfs. It is short on purpose: it states the rulings, the decisions taken to carry them, what they reverse and the choices they leave, and it is written out in full before it is reviewed. It takes the place of the output half of [the run-record spec](../2026-11-25-every-shell-call-leaves-a-run-record-as-rows-in-the-root-bindings-storage/spec.md).

## The outcome wanted

An agent working in the session `chat-7` runs `grep -r TODO /repo`, which prints 2 MB. Its reply holds the head of the output and one line that names a file, `/tmp/chat-7/output/<call id>.txt`. The agent reads the rest with the tools it reads any file with. A caller the session was not made for names the same path and gets the answer for a path that is not there. The agent may write files of its own in `/tmp/chat-7`.

## The rulings

All of 2026-12-05.

1. **Output a shell line prints beyond what its reply holds is saved as a normal file, and only where output was cut.** This is ruling 37 of [the write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md).
2. **`/tmp` is a special directory, as `/.vfs` is.** It exists in every vfs, and the kernel sets the rights and the postures at it, which no caller can change.
3. **Each session has a folder of its own, `/tmp/<session id>`, and the authority the session was made for holds `read_write` there by a grant on that folder.** One grant for a caller with its sessions beneath was offered and ruled against. The reason given: a caller may have several subjects, so the grant belongs on a path of the session's own.
4. **A session has an attribute, `temp_path`, that names its folder,** so that the folder is easy to find and to write to as the system.
5. **A session id is unique across the whole vfs, and a session is tied to the authority it was made for.** The reason given: a session is made for an authority, so the two are tied together. A short tag of the owner after the id, and a bare id kept by the first session to use it, were offered and ruled against.
6. **A session id may hold anything a vfs path allows.** The portable filename set, and that set with five more characters, were offered and ruled against. An agent quotes a path whose id holds a character its shell reads.
7. **A call over MCP uses no session.** First ruled the other way that day, as "`cli` over MCP uses a session by default", and ruled again once the protocol was read: MCP carries nothing that names a conversation and says a connection or a process is not one (under "Not checked"). This rules choice 2 of [the spec for an approval over MCP](../2026-12-05-an-approval-is-asked-and-answered-over-mcp/spec.md). It holds with no exception: `serve` takes no rule that names a session, and a host that writes its own client and wants sessions calls `fs.session` in its own server code (choice 9).
8. **How long a file there lives is decided later. For now they are normal files.**
9. **The session of a served call is chosen in code, and never by the model.** The `cli` tool takes no session argument, no result asks the model to carry an id, and the model learns only the path of its folder. A session argument the model passes back, which the approvals memo's section 4 recommended, was offered and ruled against.

## Builds on

- **The prior art, read in the memo.** Six of nine agent tools save clipped output and name its whole path; every operating system and database studied gives a program one fixed name for temporary space, scoped by an identity the system already tracks; a shared temporary directory failed and a place per caller replaced it.
- **Sessions, specified and not built.** [The session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md) gives `fs.session(authority, id)`, a handle that does no I/O, and a stored row. On `dev` only `open_session(authority)` exists (`src/vfs/base.py:676`). Rulings 5 and 6 change that spec, as said under "What this reverses".
- **Grants and levels, built.** A grant gives a person or a group a level at a path and everything below it (`src/vfs/base.py:1835`). A set of subjects holds a right only when every member does (`src/vfs/storage/grants.py`, the module docstring). `read_write` includes deleting, moving and changing who has access (`documentation/reference/access-levels.md:9–14`).
- **The action log's call id, specified and not built.** [Its spec](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decision 11.

## Decisions

Each is taken to carry a ruling and is confirmed or changed when the spec is written out.

1. **`/tmp` is held at `none` for everyone, and only the kernel changes it.** A write, a `mkdir`, a move, a delete or a mount whose path is `/tmp` itself or a folder directly beneath it is refused to every caller but the system. A `grant`, a `revoke` and a `set_posture` at any path beneath `/tmp` are refused to every caller but the system, so a caller who holds `read_write` in its session's folder uses every file verb there and cannot change who sees it. A listing of `/tmp` shows a caller the folders it holds a level at, as any listing does.
2. **By default `/tmp` is a directory of the root storage, and a host may mount a storage of its own there.** The rules of decision 1 hold whatever is mounted. This is read from the answer that took the fixed path, and it is choice 1.
3. **`session.temp_path` is `/tmp/` and the id, and reading it does no I/O.**
4. **A session's folder and its grant are made by the kernel, as the system, the first time they are needed:** before the session's first shell line runs, or before the kernel first saves a file there, whichever comes first. The grant is one row for each subject of the session's authority, at `read_write`. A session of the system authority needs none.
5. **After a line ends, the kernel saves each stream that was cut as a file under `<temp_path>/output/`, named by the call's id, and writes it as the system.** The marker in the reply names the whole path, and names it only once the file can be read. A save that fails returns the clipped text with the reason. The call id is the action log's where there is one, and is made for the purpose where there is none, so the file does not depend on the log. The kernel's files sit in `output/` and never beside the agent's own, as the harness read in the memo keeps its own overflow apart. Decision 7 of [the session row spec](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md) sets the requirement this decision and decision 4 meet: no save lands under `/tmp/<id>` unless the folder is the saving owner's at the moment of the save, including when the id changed hands between the claim and the save, and a session's folder never outlives its row into another owner's hands; it is held by the folder's own rows and rights, judged in the save's own transaction, and by ending the folder before the id is freed, never by a claim alone, and this spec's landing carries a test that frees the id and gives it to another owner between the claim and the save and counts 0 files of the first owner in the new owner's folder.
6. **A line run with no session saves nothing, and its marker says so. Ruled on 2026-12-05 (choice 10).** That is every line over MCP (ruling 7) and every line a host runs through `fs.cli` with no session. The marker says the output was cut and not saved, and to narrow the command or redirect it to a file. A caller with no name owns no session (the session spec, decision 7) and so has no folder.
7. **A session that ends takes its folder with it for good, before its id is free.** The kernel deletes and then destroys the folder and removes its grant, as the system. A delete alone is not enough: the rows would stand in the trash, and a later session that took the same id would hold `read_write` at the path and could restore them.
8. **A line run through a session is told its folder.** The shell's `TMPDIR` holds `temp_path`. A line with no session has no `TMPDIR`, and the served `cli` tool's description names no folder, since a call over MCP has none (ruling 7).
9. **A file there is a normal file in every other way for now.** It is versioned, it goes to the trash when deleted, and it is indexed with the storage it lies in.

## What this reverses

- **The run-record spec.** Its decision 1 kept a private record projected as two files for every completed line. No private record of output is kept, and a file is made only where output was cut. Its decision 3, that a line writes no claim, stands. What becomes of its status document, which named the program behind each stage of a pipeline, is choice 7.
- **The session spec, in four places.** Its title and decision 6 store a session under its owner key and its id together, so that "a caller with another authority who says the same id reaches a session of its own"; under ruling 5 the id alone names the session, its owner is recorded with it, and another authority that says a taken id is refused. Its decision 9 gives a changed set of people a new and empty session under the same id; under ruling 5 that call is refused, and the carry its choice 3 ruled is a fork to a new id. Its decision 10 allows any visible ASCII and says an id "is never joined into a path"; under rulings 3 and 6 the id is a path segment, so `/`, `.` and `..` are refused. Its choice 4 on the alphabet is ruled again by ruling 6.
- **The approvals spec.** Its choice 2, a session on `cli`, is ruled by rulings 7 and 9: a call over MCP has no session, and the model never carries one.
- **The reference deployment's count of rights changes.** `AGENTS.md` assumes a rights change is a person's act a few times a day. Decision 4 makes a grant for each session that runs a shell line, which at two to five sessions a person a day is 2,000 to 5,000 a day, each with its row of rights history.

## Cost

- **Saved files.** Between 4 and 8 shell calls in a thousand were cut in the one measurement there is (the memo). At 150,000 calls a day that is 600 to 1,200 files and 65 to 130 MB a day.
- **Grants.** One `mkdir`, one grant row for each subject and one row of rights history for each, per session that runs a shell line. A caller's compiled rights grow by one prefix for each folder it holds a grant at (`src/vfs/storage/grants.py`, the module docstring), and a session never expires unless a host sets a lifetime (the session spec, choice 5), so the rights of a person who is never tidied up grow without end. What a grant makes other calls wait for was not read.
- **In the root storage.** Each save is a write on the writer the nightly batch holds, and each file is indexed with the corpus.

## Not checked

- What `fs.session(authority, id)` answers for an id another owner holds, and when: the handle does no I/O, so the refusal can only come at first use. A refusal tells a caller that the id exists.
- What a grant made thousands of times a day costs the calls beside it on each engine.
- How rights are judged for an authority whose actor is an MCP client.
- Checked for ruling 7, and kept here as its facts: what MCP gives a server to name a conversation by. MCP carries no conversation, so a request holds only what its client put there: a header, a `_meta` key or the address a host's own client sets, and the token's claims. A client the host did not write sends nothing that names a conversation (the approvals memo, section 4), so for such a client code can tell apart only the caller. Read on 2026-12-05 in the MCP specification's clone at `e1effa02`, revision 2026-07-28: a request must carry its protocol version and its client's capabilities and may carry the client's name and version, and no key names a conversation (`docs/specification/2026-07-28/basic/index.mdx`, the `_meta` tables from line 322); a search of that revision, its schema, the draft and the proposals found no conversation or thread identifier. The same page rules out the process as a stand-in (lines 195–208): "an open connection, such as a STDIO process, is not a conversation or session", and "a server must not treat connection or process identity as a proxy for conversation or session continuity". Its own answer is that state spanning requests "MUST be referenced by an explicit identifier the client passes on each request", which the proposal that removed sessions describes as a handle "the model carries" (`seps/2567-sessionless-mcp.md:13`), the shape ruling 9 turns down. A client may attach a key of its own under its own prefix in `_meta` (the same section), which is the place a host's own client can put a conversation id without the model. Since ruling 5 ties an id to its authority, an id a client sends for another owner's session is refused.
- Whether any id a path allows is read as another path by normalisation, and whether a segment such as `.vfs` is reserved beneath `/tmp`.
- Whether a fork copies its parent's temporary files.
- Nothing was run.

## Choices to confirm

1. **A host may mount a storage at `/tmp`.** Taken, as read from the answer.
2. **When the folder and the grant are made.** Taken: the first shell line or the first save. The other sides: with the session's row, which makes one for a session that never uses it; or only at the first save, which leaves an agent unable to write there until its output is first cut.
3. **The names of the saved files, and the `output/` folder.** Taken as decision 5 says; the extension and one file or two for the two streams are open.
4. **A line with no session saves nothing.** Ruled; see choice 10.
5. **The folder ends with its session.** Taken, for the reason in decision 7. Every other question of lifetime is later, by ruling 8.
6. **Whether temporary files are indexed, searched and versioned.** Not taken, by ruling 8.
7. **What becomes of the run record's status document.** Ruled on 2026-12-06 with the retirement of `/.vfs/run` ([the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), ruling 14): of the run record only the claim before a call to a connected MCP server stays. Read from that ruling and to confirm: the status document is not kept. The same ruling sends the blocks a tool call returns to `<temp_path>/output/`, beside a line's clipped output.
8. **Ids wider than ASCII.** Not taken: ruling 6 is read as today's visible ASCII less `/`, `.` and `..`.
9. **Ruled on 2026-12-05: never a session over MCP.** The side not taken: no session unless the host's code names one from what its own client sent, in a header or a `_meta` key. The reason given with the ruling: it is simpler, and a host that writes its own client can call `fs.session` in its own server code.
10. **Ruled on 2026-12-05: a line with no session saves nothing, which under ruling 7 is every line over MCP.** Its reply is cut, and its marker says to narrow the command or to redirect it to a file. The reason given: the clients that speak MCP save an oversized tool result on their own side and show the model its path, as Claude Code, Gemini CLI and opencode do (the first study under `research/studies/`). The sides not taken: a file the kernel writes with its owner declared in a folder everyone holds at `none`, which needs no grant and serves only a call made for one person; and a folder for the call with a grant of its own.

## One line

Each session has a folder at `/tmp/<its id>` that only the people it was made for can use, the kernel saves a line's clipped output there as a normal file, and a session id is therefore unique across the vfs and safe as a path.
