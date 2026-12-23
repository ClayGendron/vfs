# Give Each Caller a Home

This guide shows the home VFS gives each caller: one directory beneath `/home` where that caller may always write, with no grant written by the host. It shows how a caller shares a file from its home, what the others then see, and how a host turns homes off. Use it when many people and their agents share one file system and each needs a place of its own.

**A home is the one place a caller may always write.** A caller with exactly one subject has one, at `/home` and then a name made from that subject, such as `/home/ann`. A set of subjects acting together, the system and a caller with no name have none. The rule is built into how VFS compiles a caller's rights: no grant row is stored for it, so a thousand callers cost no thousand grants.

**A caller sees its own home, and of everyone else's only what was shared with it.** The tree is one tree, and every caller uses the same paths. Each caller is shown its own part of it, as a shared drive shows each person their own folder and the files others shared with them.

## Before You Begin

You need Python 3.11 or later with `vfs-py` installed, and you should have finished [Give an AI Agent the File System](../tutorials/give-an-ai-agent-the-file-system.md).

The examples use three people, Ann, Ben and Cat. Each Python block is one notebook cell, and the block after it shows what the cell prints. The calls use the synchronous file system, `VirtualFileSystem`. On `AsyncVirtualFileSystem` every call is the same, with `await` in front.

## Step 1: Close the Root

Create the file system and close its root, so that nobody may read or write anything the host has not granted. This is the posture a deployment that holds real data wants. The shell's words, such as `echo` and `ls`, are files of `/bin`, so closing the root closes them too, and the second posture gives them back to everyone.

```python
from vfs import Authority, Principal, VirtualFileSystem

fs = VirtualFileSystem()
system = Authority.system()
fs.set_posture("/", "none", authority=system)
fs.set_posture("/bin", "read", authority=system)

ann = Authority.of(Principal("ann"))
ben = Authority.of(Principal("ben"))
cat = Authority.of(Principal("cat"))
line = fs.cli("echo $HOME", authority=ann)
print(line.stdout, end="")
```

```text
/home/ann
```

**Close the root before anyone else uses the file system.** On an open root, any caller may grant itself `read_write` at `/`. A grant only adds, so closing the root later does not take that grant away, and it reads and writes every home made after it. If the root was ever open to other callers, list the grants first, and revoke each one you did not make. `grants` answers the grants at a path and at the paths above it, and none beneath it. So start with `/home`, which shows the grants at `/home` and at `/`:

```python
held = fs.grants("/home", authority=system).grants
print([(row.principal_id, row.level) for row in held])
```

```text
[('*', 'none')]
```

The one row here is the posture of the closed root. `*` stands for everyone.

**Then list the grants at each caller's home, also a home that is not made yet.** On an open root, a caller could have granted itself `read_write` at `/home/ann` before Ann wrote anything. That grant is not in the listing of `/home`, and it would let that caller read and overwrite Ann's files. A line's `HOME` is its caller's home, also before that home is made:

```python
for caller in (ann, ben, cat):
    line = fs.cli('echo "$HOME"', authority=caller)
    home = line.stdout.strip()
    held = fs.grants(home, authority=system).grants
    print(home, [
        (row.path_prefix, row.principal_id, row.level)
        for row in held
        if row.principal_id != "*"
    ])
```

```text
/home/ann []
/home/ben []
/home/cat []
```

Nobody holds a grant here. Where a row names a caller you did not grant, revoke it at the path the row gives: `fs.revoke(row.path_prefix, row.principal_id, authority=system)`. A grant deeper in a home, such as at `/home/ann/q3`, is listed only at its own path or beneath it. On a database, the query [Who granted a grant that stands today](../reference/rights-history.md#who-granted-a-grant-that-stands-today) lists every grant and posture of a storage at once, at any path.

**A caller may also have left a file in another's home.** On an open root, a caller who granted itself `read_write` at `/home/ann` could create `/home/ann/diary.md`. That caller owns the file, so it reads what Ann writes there later, also after the grant is revoked. On a new file system there is no such file. If the root was ever open, look for files in a home that another caller owns, and remove each one, as Step 7 of [Take VFS to Production](take-vfs-to-production.md#step-7-close-the-root-and-close-a-tool-before-giving-it-to-some-agents-alone) shows.

Ann has not written anything yet, and her home is not stored yet. A line of the shell still names it in `HOME`, so `~` and a bare `cd` reach it. `ls /` shows Ann `/home` beside the four directories VFS keeps at the root.

```python
print(fs.ls("/", authority=ann))
```

```text
/bin/
/dev/
/home/
/mcp/
/trash/
```

## Step 2: Write in the Home

Ann writes two files in her home. The first write beneath it makes the home, owned by Ann. No read makes it. The home is made just before the write itself, so it is there, empty, even where that write is refused.

```python
print(fs.write(
    path="/home/ann/q3/plan.md",
    content="We launch in May.\n",
    parents=True,
    authority=ann,
))
fs.write(
    path="/home/ann/diary.md",
    content="Private.\n",
    authority=ann,
)
print(fs.ls("/home/ann", authority=ann))
```

```text
write success: 1 file

  created /home/ann/q3/plan.md
/home/ann/diary.md
/home/ann/q3/
```

Before any caller but the system makes a path at or beneath `/home`, VFS closes `/home` to everyone with one posture row, written as the system. A directory you made there yourself is closed by it too. That row is what keeps each home private. A host may replace it, and a host sets any posture beneath `/home` as the system: a caller who tries is refused, and shares by a grant instead.

## Step 3: Share One Folder

Ann grants Ben `read` on her `q3` folder. She may, because she owns it.

```python
shared = fs.grant("/home/ann/q3", "ben", "read", authority=ann)
print(shared.success)
print(fs.ls("/home", authority=ben))
print(fs.ls("/home/ann", authority=ben))
print(fs.grep("launch", authority=ben).paths)
```

```text
True
/home/ann/
/home/ben/
/home/ann/q3/
('/home/ann/q3/plan.md',)
```

Ben sees his own home, and of Ann's only the way to the folder she shared. `grep` over the whole tree finds the shared plan and none of Ann's other files. To Ben, Ann's diary does not exist.

```python
print(fs.read("/home/ann/diary.md", authority=ben))
print(fs.ls("/home", authority=cat))
```

```text
ERROR /home/ann/diary.md: Not found — Check the path with ls or glob, or create the entry first. (retry: never)
/home/cat/
```

Cat was shown nothing, so Cat sees neither Ann's home nor Ben's.

## Deleted Files in a Home

A file deleted in a home goes to the trash, as any deleted file does. Its owner may restore it. A named caller's retention pass leaves everything beneath `/home`, as it leaves `/tmp`: the system's pass is the one that removes a home's expired trash.

## A Place for a Group

A home belongs to one caller. A team that needs a shared place gets a directory the host makes and grants to the team's group, outside `/home`. See [Control Who Can Access Files](../tutorials/control-who-can-access-files.md).

## Turn Homes Off

A host that already maps its users to directories of its own passes `homes=False`. No home is made or compiled, `/home` is not closed, and every line's `HOME` is `/`.

```python
plain = VirtualFileSystem(homes=False)
line = plain.cli("echo $HOME", authority=ann)
print(line.stdout, end="")
```

```text
/
```

`/home` stays a name the host may use. With homes off, directories there are governed by the host's grants alone, as any directory is. A root storage that cannot keep homes, such as a custom storage, behaves the same way.

## Summary

Each caller with one subject has a home at `/home/<name>`, made by its first write and named by `HOME`. A caller sees its own home and only what others shared with it.
