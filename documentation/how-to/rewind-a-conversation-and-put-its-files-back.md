# Rewind a Conversation and Put Its Files Back

This guide shows how to take a conversation back to an earlier point and put the files the agent changed back as they were. Use it when your chat application lets a user edit an earlier message or throw away an answer, and the agent's work on files should be thrown away with it.

**A rewind puts back only what the session itself changed, and only when nobody else has changed any of it since.** VFS records every change a [session](../reference/glossary.md#session) makes, under the [turn](../reference/glossary.md#turn) it was made in. A rewind walks that record backwards. It never restores a snapshot of a whole directory, so it cannot overwrite another person's work.

**A rewind with files is all or nothing.** Either every file goes back and the session forgets the turns, or nothing changes and an error says which files stood in the way.

## Before You Begin

You should have finished [Keep a Session for Each Conversation](keep-a-session-for-each-conversation.md), because this guide builds on its session and its turns.

The examples use an agent named Scout and a person named Ada. Each Python block is one notebook cell, and the block after it shows what the cell prints. The calls use the synchronous file system. On `AsyncVirtualFileSystem` every call is the same, with `await` in front.

## Step 1: Have the Agent Change Some Files

Write a function that starts a file system with two files and lets Scout work through two turns. Later steps call it again.

```python
from vfs import Authority, Principal, VirtualFileSystem

def start():
    fs = VirtualFileSystem()
    system = Authority.system()
    fs.write(
        path="/notes/plan.md",
        content="Ship on Friday.\n",
        parents=True,
        authority=system,
    )
    fs.write(
        path="/notes/old.md",
        content="Last year's plan.\n",
        authority=system,
    )
    scout = fs.session(
        "conv_123", principal="ada", actor="scout"
    )

    scout.start_turn("msg_1")
    scout.read("/notes/plan.md")

    scout.start_turn("msg_2")
    scout.edit("/notes/plan.md", old="Friday", new="Monday")
    scout.write(
        path="/notes/risks.md", content="No risks yet.\n"
    )
    scout.delete("/notes/old.md")
    return fs, scout

fs, scout = start()
```

In turn `msg_2` Scout edited one file, made one and deleted one. The user now edits message 2, so everything Scout did in answer to it should go.

## Step 2: See What a Rewind Would Do

Ask for a preview first. It returns the plan and changes nothing.

```python
plan = scout.rewind(
    before_turn="msg_2", files=True, preview=True
)
[(row.path, row.status) for row in plan.files.rows]
```

```text
[('/notes/old.md', 'created'), ('/notes/risks.md', 'deleted'), ('/notes/plan.md', 'updated')]
```

Each row is a file the rewind would put back, with what would happen to it.

| `status` | What it means |
|---|---|
| `updated` | The file stays where it is and gets its earlier content back |
| `deleted` | A file the session made, or brought back from the trash, goes to the trash |
| `created` | A file the session deleted or moved comes back at its earlier path |
| `unchanged` | The file is already as it was |

A preview does not show the text that would change. It shows which files would be touched and how. `plan.files.errors` lists what stands in the way, and here it is empty, so the rewind will go through unless somebody changes one of these files first.

## Step 3: Rewind the Session and Its Files

Make the same call without `preview`.

```python
done = scout.rewind(before_turn="msg_2", files=True)
done.turns, len(done.files.rows)
```

```text
(1, 3)
```

The files went back first, and then the session forgot turn `msg_2`. `done.turns` is the number of turns removed, and `done.files` is the same report the preview gave.

```python
print(scout.read("/notes/plan.md"))
print(scout.ls("/notes"))
```

```text
Ship on Friday.

/notes/old.md
/notes/plan.md
```

**Nothing was destroyed.** The content that was replaced is still kept as an earlier version of the file. The file Scout made is in the trash, where it can be restored. A rewind writes new versions and removes none, so the history shows what happened and a person can undo any part of it by hand.

The session remembers each file as the rewind left it. So after `scout.start_turn("msg_2")`, Scout can change the plan again without reading it first.

Without `files=True`, a rewind changes only what the session remembers and touches no file, as the session guide describes.

## Step 4: A File Somebody Else Changed Stops the Rewind

Start again, so that turn `msg_2` is there once more. This time, have Ada edit the plan after Scout did and before the rewind.

```python
from vfs import VFSError

fs, scout = start()
ada = Authority.of(Principal("ada"))
fs.edit(
    "/notes/plan.md", old="Monday", new="Tuesday", authority=ada
)

try:
    scout.rewind(before_turn="msg_2", files=True)
except VFSError as error:
    blocks = error.result.errors
[
    (block.path, block.data["vfs.rewind"]["reason"])
    for block in blocks
]
```

```text
[('/notes/plan.md', 'changed')]
```

Putting the plan back would write over what Ada wrote, so the rewind refuses. **It changed nothing:** the other two files were not put back either, and the session still has turn `msg_2`.

```python
print(scout.ls("/notes"))
[turn.id for turn in scout.turns().rows]
```

```text
/notes/plan.md
/notes/risks.md
['msg_1', 'msg_2']
```

Each file that stands in the way is a *block*, and the error carries one entry for each, with a reason.

| `reason` | Why the file cannot be put back |
|---|---|
| `changed` | Somebody changed it after the session's last change, or an earlier rewind of this session did not finish |
| `not_there` | Nothing is where the session left it |
| `gone` | A file the session deleted has since been destroyed for good |
| `path_taken` | Something the session did not put there stands at its earlier path |
| `no_parent` | The directory it goes back into is gone |
| `not_empty` | A directory the session made or brought back holds entries the session did not put there |
| `name_too_long` | Its name is too long for the rewind to set it aside while it works |
| `left` | This rewind, or an earlier try of it, stopped part way, and the file stands as that try put it |

A file is also a block when Scout no longer has the right to change it, or when its mount is read-only. The entry then carries the usual refusal for that.

A preview shows the same blocks without raising: `plan.files.errors` holds them, and `plan.files.rows` is empty.

### What to Do With a Block

Your application has three ways on, and which one is right is its own choice.

- **Rewind the memory alone.** `scout.rewind(before_turn="msg_2")` removes the turn and touches no file. Scout's changes stay in the files, and the agent reads a file again before it changes it.
- **Clear the block and rewind again.** Show the person the paths. A block such as `path_taken` is something in the way: once it is moved away, the same call goes through. A `changed` block cannot be cleared, because the other person's change is now part of the file.
- **Leave the conversation as it is,** and tell the user the files could not be put back.

The first is one call, followed by the start of the message's new turn.

```python
done = scout.rewind(before_turn="msg_2")
scout.start_turn("msg_2")
done.turns, done.files
```

```text
(1, None)
```

The turn is gone, and the files are as Scout and Ada left them. Scout last read the plan in `msg_1`, and the plan has changed since, so Scout's next change to it is refused until it reads the plan again.

### When Somebody Changes a File During the Rewind

A rewind makes its plan first and then sends its changes. If another caller changes one of the files in between, the change on that file is refused. The rewind then undoes every change it had already sent, newest first, and raises. The files stand as the session left them, each at a later version, and the session still has its turns. The same call can be made again.

A block with the reason `left` says a file is not as the session left it. Inside one rewind it needs another caller to change a file twice inside one rewind: once to stop the rewind, and once more to stop the undo. The entry names the file, and it stands as the rewind put it. Look at that file by hand before rewinding again.

A rewind stopped by a crash or a cancel leaves nothing to clean up. Make the same call again, and it finishes.

The second call can meet a block of its own, when somebody changed a file after the first call stopped. It then changes nothing more. Its report names the block, and it names with `left` each file the first call had already put back. Those files stand as the first call put them, not as the session left them.

Do not run two rewinds of one session at the same time. If it happens, as when a request times out and is sent again, one of them finishes and removes the turn. The other finds its next change refused, sees that the turn is gone, undoes nothing, and raises `NotFoundError`. The files stand as the rewind that finished put them.

## Step 5: Let a Policy Review a Rewind

A rewind's changes are ordinary changes to your policies. A rewind that writes a file's earlier content back sends a write, so a [policy](../reference/glossary.md#policy) is asked about a `WriteStep`. It is asked about a `DeleteStep` for a file the rewind removes, a `RestoreStep` for one it brings back, and a `MoveStep` for one it moves back. A policy written for every change sees them all, with no special case for a rewind.

```python
from vfs import Decision, DeleteStep, Mutation, policy

@policy
async def keep_what_was_made(step: Mutation) -> Decision:
    if isinstance(step, DeleteStep):
        return Decision.deny("Nothing is deleted here.")
    return Decision.allow()

fs, scout = start()
fs.add_policy(keep_what_was_made)

try:
    scout.rewind(before_turn="msg_2", files=True)
except VFSError as error:
    print(error)
print(scout.ls("/notes"))
```

```text
Refused by a policy: Nothing is deleted here. (policy keep_what_was_made)
/notes/plan.md
/notes/risks.md
```

**Every policy is asked about every change before the first one is sent.** One denial stops the rewind with nothing put back and the session's memory as it was. Your application can then rewind the session's memory alone.

No policy is asked about a rewind made as the system authority.

A file your policy writes for itself, such as a line in a ledger it keeps while it is asked about a session's write, is not the session's change. It is not in the session's record, so a rewind does not list it and does not put it back.

## What a Rewind Does Not Put Back

- **A change made without a session.** A call on the file system with `authority=`, or a shell line run with `fs.cli`, is not recorded under any session.
- **A change made before the session's first turn.** It is filed outside every turn, and no rewind reaches it.
- **Anything outside VFS.** A request a tool sent, a message, or a process that was started cannot be undone.
- **Edges.** A link the session made or removed between two files stays as it is. `done.edges` counts them.
- **Rights.** Grants, revokes, postures and memberships are not put back.
- **A file destroyed for good.** A file the session deleted that has since been destroyed, removed from the trash by `destroy`, is a block with the reason `gone`.
- **Dates.** A file put back shows the time it was put back as its last change.

A rewind of a fork puts back only what the fork itself changed, never what its parent changed. A rewind of the parent to before a turn its fork copied leaves the fork's copy of that turn as it is.

## What to Remember

- `rewind(before_turn=turn, files=True)` puts back the files the session changed from that turn on, then rewinds the session's memory.
- It is all or nothing. One file somebody else changed stops it, nothing is put back, and the error names each such file with a reason.
- Add `preview=True` to see the plan and the blocks first. It changes nothing and does not raise.
- Nothing is destroyed: replaced content is kept as a version, and removed files go to the trash.
- Your policies see a rewind's changes as ordinary writes, deletes, restores and moves, all before the first one is sent.
