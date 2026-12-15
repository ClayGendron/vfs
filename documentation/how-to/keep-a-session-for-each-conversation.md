# Keep a Session for Each Conversation

This guide shows how to give each conversation an agent has a session of its own, so that VFS remembers what the agent has read from one request to the next, and how to rewind or fork that session when the conversation is edited or branched. Use it when you build a chat application, or any agent whose work on one task spans more than one request.

**A session is VFS's side of one conversation.** Your application or its agent framework keeps the messages. VFS keeps four things for the conversation: who it is for, what the agent has been shown, where its shell is, and a folder of its own. The second is the important one. An agent that reads a file and changes it ten minutes later should not overwrite a change somebody else made in between, and the session is what stops it.

**A session is stored in the database, and the object in your code is only a handle to it.** A chat application usually handles each message in a new request, often in another process. A session that lived in one process's memory would forget everything between two messages. So VFS keeps the session in the database you already run, under the people it is for and an id you choose, and any process can pick it up by naming both. On SQLite it is kept in the same file as your files, in tables of its own. A file system whose root storage is in memory keeps its sessions in memory, and they end with the program.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed, and you should have finished [Give an AI Agent the File System](../tutorials/give-an-ai-agent-the-file-system.md).

The examples use an agent named Scout, Ada, the person Scout works for, who also edits the same files herself, and a conversation whose id is `conv_123`. Each Python block is one notebook cell, and the block after it shows what the cell prints. The calls use the synchronous file system, `VirtualFileSystem`. On `AsyncVirtualFileSystem` every call is the same, with `await` in front.

## Step 1: Name the Session After the Conversation

Create the file system with one file in it, then ask for Scout's session for the conversation.

```python
from vfs import Authority, Principal, VirtualFileSystem

fs = VirtualFileSystem()
system = Authority.system()
fs.write(
    path="/notes/plan.md",
    content="Ship on Friday.\n",
    parents=True,
    authority=system,
)

scout = fs.session("conv_123", principal="ada", actor="scout")
scout.id, scout.owner_id
```

```text
('conv_123', 'ada')
```

`fs.session(id, principal=...)` gives you the session with that id for that person. It does not matter whether this is the first time the id has been used: the first call and the hundredth are the same call, and they return the same session. The call reads VFS's records once, and it writes only the first time, when it makes the session. Use the id your application already has for the conversation, and you never need a table that maps one id to the other.

`principal` is the id of the person the session is for, and `actor` is the id of the program making the calls. Every call through the handle is made as Scout acting for Ada. A session that several people share takes `audience=[...]` in place of `principal`; [When People Join or Leave](#when-people-join-or-leave) shows it.

An id may hold anything one segment of a VFS path may hold, written as a path keeps it, up to 255 bytes, so it is always safe as the name of a folder. It may not be `.`, `..`, `.vfs` or `.agents`. It is kept exactly as given. When you pass no id, VFS makes one that no one can guess, and `scout.id` holds it.

**A session is stored under its owner and its id.** `scout.owner_id` is the owner, and here it is Ada. Another person who passes `"conv_123"` is not refused. That person gets a session of their own under the same id, and reaches nothing of Ada's. [Who Owns a Session](#who-owns-a-session) says exactly what the owner is.

## Step 2: Read a File, Then Change It

A session has every verb the file system has, with the authority filled in. Have Scout read the plan and change it.

```python
print(scout.read("/notes/plan.md"))
print(scout.edit("/notes/plan.md", old="Friday", new="Monday"))
```

```text
Ship on Friday.

Edited /notes/plan.md
```

When the session showed Scout the file, it recorded which file it was and which version. The edit was allowed because the file was still at that version. Now let Ada change the file, and have Scout try to change it again from what it read earlier.

```python
ada = Authority.of(Principal("ada"))
fs.edit(
    "/notes/plan.md", old="Monday", new="Tuesday", authority=ada
)

print(
    scout.edit("/notes/plan.md", old="Monday", new="Wednesday")
)
```

```text
ERROR /notes/plan.md: Changed since it was read — This file changed after it was last read in this conversation, so nothing was changed. Read it again, then make the change. (retry: refresh)
```

Nothing was changed, and the message tells the agent the one thing that will work. Your code carried no version from the read to the edit. The session did that.

**The guard is for a file the session has read.** A file the session was never shown is changed as the call is written, exactly as it would be without a session.

```python
fs.write(
    path="/notes/budget.md",
    content="Budget: 40,000\n",
    authority=system,
)
print(
    scout.edit("/notes/budget.md", old="40,000", new="45,000")
)
```

```text
Edited /notes/budget.md
```

Only a read gives a session a file's version. A listing, a `stat`, a `glob`, a `grep` and a search show names and lines, and leave no version behind. A change the session makes itself leaves the file as the change left it, so Scout can edit the budget again without reading it.

The guard is on unless you turn it off. A session you ask for with `write_guard=False` writes over a file that changed since it was read. The setting is on the handle and is stored nowhere, so pass it each time you ask for the session.

## Step 3: Carry On in Another Request

Have Scout read the plan again. Then stand in for the next request by asking for the session again, as a new process would.

```python
print(scout.read("/notes/plan.md"))

later = fs.session("conv_123", principal="ada", actor="scout")
print(
    later.edit("/notes/plan.md", old="Tuesday", new="Wednesday")
)
```

```text
Ship on Tuesday.

Edited /notes/plan.md
```

`later` is a second handle to the same session, and it knew that Scout had read the file, so the edit was held to the version Scout was shown. This works across processes and machines, because what the session has seen is in the database and not in either handle. There is nothing to close and nothing to save: a handle holds nothing that the database does not, and you can drop it whenever you like.

What a session has seen is written to the database a moment after each call returns, not during it, so a call costs the same with a session as without one. If the process stops in that moment, the session forgets that one read. Forgetting never causes a refusal: the file is then changed as written, as one the session never read. **If your process ends after each request, close the file system before it ends,** with `fs.close()`, and what the session has seen is stored first.

## Step 4: Start a Turn

A *turn* is one message from the user and everything the agent does in answer to it. Start a turn at the top of each request, before the agent does anything, and give it the id of the user's message.

```python
scout = fs.session("conv_123", principal="ada", actor="scout")
turn = scout.start_turn("msg_4")
print((turn.id, turn.number))

print(scout.read("/notes/plan.md"))
print(scout.read("/notes/budget.md"))
```

```text
('msg_4', 1)
Ship on Wednesday.

Budget: 45,000

```

The user sends another message, so start the next turn.

```python
scout.start_turn("msg_5")

print(
    scout.edit(
        "/notes/plan.md", old="Wednesday", new="Thursday"
    )
)
print(scout.cli("cd /notes && cat budget.md"))
```

```text
Edited /notes/plan.md
Budget: 45,000

```

`start_turn(id)` puts the handle in a turn, and from then on everything done through that handle is recorded under it: what the agent reads, what it changes, and where its shell goes. A turn is a partition of the session's work, and it is the point you later rewind or fork to. Starting a turn stores one small record, so that VFS knows the order of the session's turns, including a turn in which the agent never touches a file.

**The id is yours, and it is required.** Use the id of the user's message. The same id then names the turn in your chat history, in your agent framework and in VFS, which is what lets you rewind all three to one point. A turn id is held to the rule of a session id, and it need only be different from the other turns of the same session. `start_turn` returns a `Turn` with the id, the turn's number in the session, and when it was started. `scout.turn` is the turn the handle is in, or `None` before one is started on that handle, and `scout.turns()` returns a page of the session's turns, oldest first.

A turn often spans more than one request. The agent calls a tool, your application answers in a second request, and both belong to the same message. Call `start_turn` with the same id at the top of each of those requests. **Starting a turn the session already has carries that turn on.** It never makes a second turn with the same id, so a request that is sent twice does no harm.

Start a turn on every request, as the first thing you do with the handle. A call made through a handle that has started no turn is filed outside every turn. That is where the calls in the first three steps of this guide went. What is filed there is kept by every rewind, and a rewind with files does not put it back.

### The Shell Carries On

A session's shell keeps its place from one line to the next. The line above ended in `/notes`, so the next line starts there.

```python
print(scout.cli("pwd"))
```

```text
/notes

```

A session keeps two things of its shell: the working directory and the exported variables. Each line is a new shell started where the last one ended, so a variable that was not exported, a function and an alias are gone when the line ends. A line that did not parse, or that was stopped, moves nothing.

A line that prints more than an agent should read is cut, and the session saves the whole of it in its own folder.

```python
reply = scout.cli("seq 1 20000")
print(str(reply).splitlines()[-1])
```

```text
[output truncated: 76286 characters removed, 13257 rows remaining; stdout is saved whole in /tmp/ada/conv_123/output/6cnnesdzah3sinqrrcnzsjh55i.stdout.txt]
```

The marker names the file, and the agent reads the part it needs with an ordinary command, such as `tail -n 2` on that path. The folder is `scout.temp_path`, and a shell line finds it in `TMPDIR`. Only this session reaches it, with no grant, and it is removed with the session.

## Step 5: Rewind to Before a Turn

Chat applications let a user edit an earlier message or ask for an answer again. The conversation keeps its id, and everything from that message onward is thrown away. No chat protocol tells the server this has happened, so your application must tell VFS.

```python
scout = fs.session("conv_123", principal="ada", actor="scout")
done = scout.rewind(before_turn="msg_5")
done.turns
```

```text
1
```

`rewind(before_turn="msg_5")` removes turn `msg_5` and every turn after it from the session. The session then remembers exactly what it remembered when `msg_4` ended.

| | Before the rewind | After `rewind(before_turn="msg_5")` |
|---|---|---|
| `/notes/budget.md` | read in `msg_4` and again in `msg_5` | still read, from `msg_4`; Scout's next change to it is held to that version |
| `/notes/plan.md` | read in `msg_4`, changed in `msg_5` | remembered as it was read in `msg_4`, so a change is refused until Scout reads it again |
| The shell's directory | `/notes`, set in `msg_5` | `/`, as it was when `msg_4` ended |

The second row is the rule working as it should. After the rewind, the agent's own memory of the conversation no longer holds the change it made in `msg_5`. The file does. So the session treats the file as changed since it was read, and the agent reads it again before it writes.

**A rewind changes what the session remembers. It changes a file only when it is asked to, with `files=True`.** After `scout.rewind(before_turn="msg_5")` the edit Scout made in `msg_5` is still in `/notes/plan.md`. VFS records every change a session makes with its turn. So `scout.rewind(before_turn="msg_5", files=True)` also puts each file the session changed in `msg_5` and after back as it was. It does so only when nobody else has changed any of them since: one file that cannot be put back stops the whole rewind, and its error says which. [Rewind a Conversation and Put Its Files Back](rewind-a-conversation-and-put-its-files-back.md) shows it.

After a rewind, start the message's turn again with `scout.start_turn("msg_5")`, and it is a new turn. A handle left in a removed turn still reads, and its changes are refused until it starts a turn. A rewind cannot be undone, so fork the session first if you want to keep the old line of the conversation. A rewind to before a turn the session does not have raises an error, so a mistyped id never passes as a rewind that did nothing. This is one more reason to start a turn on every request.

## Step 6: Fork a Session

Some applications branch a conversation into a new one and leave the first as it was. For that, fork the session.

```python
scout.start_turn("msg_5")
branch = scout.fork("conv_456")
branch.id, branch.parent.id
```

```text
('conv_456', 'conv_123')
```

`branch.parent` says which session the fork was made from, and where it was cut. Every handle of the fork has it, and so does the fork's row in `fs.sessions`. Forking to an id you already use for a session is refused. Pass `before_turn=` to fork from an earlier point, in the same way as a rewind: `scout.fork("conv_789", before_turn="msg_5")` gives the new session every turn before `msg_5` and nothing after.

| A fork copies | A fork shares | A fork leaves behind |
|---|---|---|
| Its turns, up to the fork point, with their ids and numbers | Every file | The session's folder: the fork starts with an empty one |
| What the session was shown in those turns | | The record of what the session changed |
| The shell's directory and exported variables | | |

**A fork shares the files.** There is one file system, and both sessions work on it. If the branch changes a file, the original conversation sees the change, and its next write to that file is refused until its agent reads the file again. Each session is protected from the other's changes. Neither has a private copy.

A rewind with files puts back only what its own session changed. So a rewind of the branch never undoes work the first conversation did before the fork.

## When People Join or Leave

A conversation that several people share is a session of an *audience*: the set of exactly those people. Name them all, and name the program that acts for them.

```python
room = scout.fork(
    "conv_123", audience=["ada", "grace"], actor="scout"
)
room.audience.members
```

```text
('ada', 'grace')
```

This fork carries Ada's conversation over to Ada and Grace together. It may keep the id, because its owner is another one. Grace was not in Ada's conversation, so the fork is given the turns and nothing of what Ada's session was shown: it remembers only what it reads itself.

A new shared conversation needs no fork. `fs.session("conv_900", audience=["ada", "grace"], actor="scout")` finds it or makes it.

When someone joins, change the audience, and then name the new people on the next request.

```python
room.audience.add_member("cy")

room = fs.session(
    "conv_123", audience=["ada", "grace", "cy"], actor="scout"
)
room.audience.members, [turn.id for turn in room.turns().rows]
```

```text
(('ada', 'cy', 'grace'), ['msg_4', 'msg_5'])
```

It is the same session, with its turns. `remove_member` takes someone out, and `set_members` names the whole set at once. **A person added to an audience can read what its sessions hold,** so add someone only when they should see the conversation so far. When they should not, fork to the new people instead, as above.

**A call that names other people reaches another session.** It is never refused. If your application had named Ada, Grace and Cy without changing the audience first, it would have been given a new and empty session of those three. So the people you pass must be the people of the request, and a change of people is one call on `session.audience`.

## Step 7: Resume a Job Through Its Session

> **Jobs are designed and not yet built.** This step is written first so that the API can be agreed before the code is written.

When a call is interrupted to ask a person something, its job belongs to the session that made the call, and is recorded under the turn. [Interrupt a Job and Ask a Person](interrupt-a-job-and-ask-a-person.md) covers interrupts in full. With a session, the request that brings the person's answer needs only the conversation's id. Suppose a call in this conversation was interrupted, and Ada has now said yes.

```python
scout = fs.session("conv_123", principal="ada", actor="scout")
[job] = scout.jobs(state="interrupted")
result = scout.resume(True, authority=ada)
```

`scout.resume(answer, authority=...)` resumes the one job the session has waiting. The `authority` is the principal who answered, never the agent. If more than one job is waiting, which happens when an agent makes several calls at once, the call is refused and names them, and you pick one with `scout.resume(answer, job=job.id, authority=ada)`. The job carries on as Scout, in the turn it started in, and what it writes is remembered by the session as Scout's own work.

`resume` and `jobs` are for your application's code. Do not offer them to the agent as tools.

## Find, Expire and Remove Sessions

Listing and removing sessions is the host's work, so only the system authority does either.

```python
for row in fs.sessions(subject="ada", authority=system).rows:
    print((row.owner_id, row.id, row.members))
```

```text
('ada', 'conv_123', ('ada',))
('ada', 'conv_456', ('ada',))
('audience:1', 'conv_123', ('ada', 'cy', 'grace'))
```

`fs.sessions` lists the stored sessions, a page of 100 at a time. `subject="ada"` keeps the sessions Ada owns alone and those of every audience she is in. Each row has the session's owner, id, actor and members, when it was made and last used, when it expires, and its parent when it is a fork.

A session expires one year after its last use, which is the last time it was asked for with `fs.session`. A conversation taken up again inside that year still has what it had read. Set `VirtualFileSystem(session_lifetime=...)` for another length. An expired session is removed by the next `fs.destroy()`, so a host that never calls `fs.destroy()` keeps every session. If a removed session's id is used again, a new and empty session starts under it.

`fs.remove_session("ada", "conv_456", authority=system)` removes one session at once, for good: its turns, what it had seen, its record of changes and its folder. The files it changed elsewhere stay as they are, and so do its forks. On a session, `delete` is the file verb and removes a path, never the session.

A session also has a limit on how much it remembers. When a long conversation passes it, the session forgets what it was shown in its earliest turns first. Forgetting never causes a refusal. A forgotten file is changed as written, as one the session never read.

## Who Owns a Session

The owner of a session is the people it is for: one person, an audience of several, or the system authority. The program that makes the calls is no part of the owner, so two programs acting for Ada reach the same session of hers. A session for Ada and a session for Grace have two owners, and each may use the id `"conv_123"`. A caller with no name owns no session, and asking for one is an error. Give each caller a principal of its own. Every call through a session is still checked against what its authority may do at the time of the call. A session stores no rights, so taking a right away from Ada takes effect on Scout's next call.

## Calls at the Same Time

An agent often makes several calls at once within a turn, and a session allows it. Each call records what it saw for its own files, and two calls that touch different files do not meet. Two calls that change the same file meet at the file, where the second is refused as changed.

Each change through a session first checks that the session still stands, and gives that check a tenth of a second. When dozens of changes arrive at once, a few can miss it. Such a change answers `vfs.unavailable`, marked as one to send again, and nothing was changed. Send it again.

Two whole turns running on one session at the same time is a different matter. It happens when a user sends a message from two devices at once. VFS does not put turns in a queue. Your application should run one turn of a conversation at a time, as chat frameworks advise.

## Use It With a Chat Framework

Every chat protocol already carries the two ids a session needs.

| Your stack | Session id | Turn id |
|---|---|---|
| Vercel AI SDK | the chat `id` | the id of the last user message |
| AG-UI | `threadId` | the id of the last user message |
| LangGraph | `thread_id` | an id your application gives the run |
| Your own | the conversation's id | the user message's id |

A request handler therefore begins with two lines: `scout = fs.session(session_id, principal=user_id, actor="scout")` and `scout.start_turn(turn_id)`. In AG-UI one message can span several runs, so the turn id is the message's id and not `runId`.

These ids often come from the browser. A session id from the browser is safe to pass as it comes, because a session is stored under its owner: a caller who guesses another person's id reaches a session of their own and nothing of the other person's. The id is a name, never a key. The people are what must not come from the browser. Check who the user is in your own code, and pass that as `principal` or `audience`.

To rewind a whole stack to one point, use the turn's id in each layer: cut your chat history before the message, take your agent framework back to the checkpoint it saved for that turn, and call `scout.rewind(before_turn=turn_id)`.

## Work Without a Session

A session is never required. A call made on the file system with `authority=` works as it always has: it remembers nothing, and it guards a change only when you pass the vid you expect, as `if_vid=`. A shell line run with `fs.cli(...)` and no session is not guarded either: only a session is. Run the line through a session, with `scout.cli(...)`, when it should be held to what the agent has read.

## What to Remember

- A session is VFS's side of one conversation: who it is for, what the agent has seen, where its shell is, and a folder of its own. Your application keeps the messages.
- `fs.session(id, principal=...)` gives you the session with that id for that person, new or not. It is stored in the database, and the object is a handle.
- A session refuses to change a file that changed since the agent read it. A file the agent never read is changed as written.
- Call `start_turn(id)` at the top of every request. `rewind(before_turn=turn)` takes the session back, and `fork(id, before_turn=turn)` starts a new session from that point.
- A rewind and a fork change what a session remembers. A fork never changes a file and shares the files. A rewind changes a file only when it is asked to, with `files=True`.
- A session belongs to the people it is for. Its id is a name, never a key.
