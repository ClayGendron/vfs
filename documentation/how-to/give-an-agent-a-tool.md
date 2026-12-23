# Give an Agent a Tool

This guide shows how to register a Python function as a [tool](../reference/glossary.md#tool) on a file system, close the tool so nobody sees it by default, grant one caller access to it, read its [manual](../reference/glossary.md#manual), and call it with `exec`.

## Step 1: Decorate a Function with `@tool`

Mark a plain `def` or `async def` function with `@tool`. Every parameter must carry a type annotation. Leave the argument list out of the docstring: VFS builds the `Arguments:` rows and JSON schemas straight from the signature and any `Annotated[..., Field(description=...)]` metadata, so repeating them in the docstring duplicates them in the manual.

```python
from typing import Annotated
from pydantic import Field
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    Principal,
    tool,
)

@tool
def word_count(
    text: Annotated[str, Field(description="Text to count.")],
    unique: bool = False,
) -> int:
    """Count the words of a text."""
    words = text.split()
    return len(set(words)) if unique else len(words)
```

Decorating the function calls nothing and registers nothing on any file system. You can still call `word_count("a b a")` directly in host code and tests.

## Step 2: Register the Tool on a File System

Add the tool explicitly with `add_tool`. VFS resolves its annotations, checks that its name does not clash with another tool or a command word of the shell, compiles its schema, and builds its manual once:

```python
fs = AsyncVirtualFileSystem()
fs.add_tool(word_count)
```

## Step 3: Close the Tool and Grant Access to One Caller

Where no posture was set, every caller holds every tool. Close the tool with a posture of `"none"` at its own path, then grant each caller the rung they need on it:

- `"list"` lets a caller see the tool's name in `ls /bin` and `stat /bin/<name>` as a bare file row, without reading its manual.
- `"read"` lets a caller read the tool's manual at `/bin/<name>` and run the tool; the entry carries the executable bit (`x`) as stored. No caller other than the system holds above `"read"` beneath `/bin`.

A named caller who holds `"none"` and lists, reads or runs the tool gets the same answer as if it were never registered. A caller with no name gets Unauthenticated from a call such as `exec` or `stat`, which shows that the path is set apart.

```python
system = Authority.system()
ada = Authority.of(Principal("ada"))
bob = Authority.of(Principal("bob"))

await fs.set_posture(
    "/bin/word_count", "none", authority=system
)
await fs.grant(
    "/bin/word_count", "ada", "read", authority=system
)

# Ada sees word_count; Bob sees the shell's words without it.
ada_sees = await fs.stat("/bin/word_count", authority=ada)
bob_sees = await fs.stat("/bin/word_count", authority=bob)
assert ada_sees.success and not bob_sees.success

# Both keep the shell.
bob_line = await fs.cli("echo ready", authority=bob)
assert bob_line.stdout == "ready\n"
```

**A posture of `"none"` at `/bin` itself closes the shell too.** `ls`, `cat`, `cd` and `echo` are files of `/bin` as the tool is, so every line a caller runs then answers `command not found` until each word is given back. Close `/bin` as a whole only for callers who are to run tools and nothing else.

`/bin` also lists every word the shell runs itself, such as `grep`, `sort` and `search`, each with its manual. A word is held as a host's tool is, by every caller, named or not: `read` at its path runs it. A posture at `/bin` decides the host's tools and the shell's words together, and a posture or a grant at one word's path, such as `"read"` at `/bin/wc`, opens or closes that word alone. A grant or a revoke at a word's path is taken. A host that closes its root closes the shell too, and gives it back by a posture or a grant of `"read"` at `/bin`. A short spelling is its own word: `trav` is held at `/bin/trav`, so close it beside `/bin/traverse`. Where no posture was set, every caller holds every word.

A program such as `jq` is a file of `/bin` too, where the host downloaded it, and the same posture decides it: a posture of `"read"` at `/bin` opens the programs beside the shell. A tool cannot take the name of a program, whether or not it was downloaded, and `add_tool` raises `ValueError` for one. The names are `awk`, `base64`, `bun`, `cmp`, `column`, `comm`, `df`, `diff`, `du`, `jaq`, `jq`, `js`, `less`, `ln`, `md5sum`, `node`, `paste`, `perl`, `python`, `python3`, `qjs`, `readlink`, `realpath`, `rev`, `rg`, `ripgrep`, `sed`, `sha256sum`, `sqlite3`, `utils` and `yes`. [The Programs a Line Can Run](../reference/programs.md) says what each is.

## Step 4: Read the Manual

Read `/bin/word_count` as Ada to inspect the generated manual — the docstring as written, one aligned row per argument, and the compact input and output JSON schemas:

```python
manual = (
    await fs.read("/bin/word_count", authority=ada)
).one().content
print(manual)
```

```text
Count the words of a text.

Usage: word_count <text> [options]
Input: bound to the one required argument the words leave unset, where it is text, base64, an array or an object.

Arguments:
  --text                 string   required  Text to count.
  --unique, --no-unique  boolean  default false

Input schema:
{"additionalProperties":false,"properties":{"text":{"description":"Text to count.","type":"string"},"unique":{"default":false,"type":"boolean"}},"required":["text"],"type":"object"}

Output schema:
{"type":"integer"}
```

## Step 5: Call the Tool with `exec`

The grant of `read` at `/bin/word_count` lets Ada run the tool. Call it with words (options and positional operands), with connected `stdin`, with `arguments=`, or with `--json` followed by the JSON object text (or `--json -` to read the JSON object from `stdin`). Pass `--help` as the first word at `read` to print the manual without running host code:

```python
# Words, arguments=, and stdin bind through one table.
by_words = await fs.exec(
    "/bin/word_count",
    ["--unique", "two words two"],
    authority=ada,
)
by_object = await fs.exec(
    "/bin/word_count",
    arguments={"text": "two words two", "unique": True},
    authority=ada,
)
by_stdin = await fs.exec(
    "/bin/word_count",
    ["--unique"],
    stdin=b"two words two",
    authority=ada,
)
assert by_words.stdout == by_object.stdout
assert by_words.stdout == by_stdin.stdout == "2\n"

same = await fs.exec(
    "/bin/word_count",
    ["--json", '{"text": "two words"}'],
    authority=ada,
)
assert same.stdout == "2\n"
```

When calling a tool with words:

- **Options and operands.** Each property answers to `--<exact-name>` and its lowercase hyphenated alias (such as `--max-count` for `max_count`, when uncontested), as `--name value` or `--name=value`. Booleans take `--name`, `--no-name`, `--name=true`, and `--name=false` (passing a separate `true` or `false` word after a boolean option is refused). Positional operands fill required scalar arguments left unset by options in declaration order, and a trailing required array takes any remaining operands. Use `--` to end options. Any property the manual marks `(by --json only)` has no option or operand and takes an object via `arguments=` or `--json`.
- **Connected input (`stdin`).** Pin the input parameter explicitly with `@tool(stdin="body")`. When none is pinned, connected input binds to the sole required argument left unset by the words, provided its type is text, base64, an array, or an object; otherwise connected input is refused with status `2` and the tool does not run.
- **Reading files with `@path`.** As the value of a string or base64-string option, `@path` reads that file from `cwd` as the caller (subject to caller rights and `TOOL_INPUT_BYTES`), and `@@text` passes literal `@text`. Because any string option reads `@path`, send a word built from untrusted or arbitrary data as an object (`arguments=` or `--json`) or with its leading `@` doubled (`@@`).
- **Large input.** Send large content as one text or base64 parameter, by `@path` or standard input: it may take the whole 64 MiB of the input budget. Many separate values cost far more memory to check than their bytes, so a call whose errors could take more than 256 MiB is refused before it is checked. One list may hold about 200,000 numbers or short texts, and 10,000 records of 10 fields pass; long keys and deep nesting lower the count.

Every `exec` call returns a `Run`. A function that returns a `Run` of its own chooses the status: an `exit_code` it sets is kept, `0` included. Check `run.success` and `run.exit_code`:

- `0` — the function returned within its deadline and output budget.
- `1` — the function raised `ToolError` (its message is on `stderr`), another exception (`<name>: tool failed` on `stderr`, traceback logged on `vfs.tools`), returned an unserializable value or failed verb answer, returned a failed `Run` whose `exit_code` it did not set, or an `@path` file read was refused (carrying the read's own error). `success` is `True` when the function ran and `False` when an `@path` read was refused before entry.
- `2` — invalid words, unexpected `stdin`, or invalid argument object (`vfs.invalid`), naming each option or field path without echoing the rejected value.
- `124` — deadline passed (`vfs.timeout`); the message notes that the tool may still be running, or, where every plain-tool place was held until the deadline, that the tool did not start.
- `126` — refused without running (insufficient rung, policy denial, masked `exec`, or unauthenticated caller).
- `127` — unknown tool or one the caller may not list (`vfs.not_found`).
- `137` — input (words, connected input, `@path` files, base64 growth, and serialized JSON) or output exceeded its byte budget, the arguments hold more values than may be checked in 256 MiB, or nested `exec` depth exceeded `hop_budget` (`vfs.budget_exhausted`).

## Step 6: Read and Write Files Through a Context

A tool that needs to read, search, or modify files declares one parameter typed `ToolContext` (for a plain `def` function) or `AsyncToolContext` (for an `async def` function), at any position and under any name. VFS omits that parameter from the tool's schema, manual, and options, and hands the function a fresh [context](../reference/glossary.md#context) for each call:

```python
from vfs import AsyncToolContext, ToolContext, ToolError, tool

@tool
def summarize_file(path: str, ctx: ToolContext) -> str:
    """Count lines in a file and write a summary beside it."""
    read = ctx.read(path)
    if not read.success:
        raise ToolError(read.errors[0].message)
    lines = len(read.one().content.splitlines())
    target = f"{path}.summary"
    ctx.write(path=target, content=f"{lines} lines\n")
    return f"{target}: {lines}"

@tool
async def list_titles(ctx: AsyncToolContext) -> list[str]:
    """List file names in the working directory."""
    listed = await ctx.ls(".")
    return [row.path.name for row in listed]
```

A tool may also run a line of the shell, with `ctx.cli`. Quote every value the caller gave before it goes into the line:

```python
import shlex

@tool
def count_todos(folder: str, ctx: ToolContext) -> int:
    """Count the lines that say TODO in a folder."""
    line = f"grep -r TODO {shlex.quote(folder)} | wc -l"
    run = ctx.cli(line)
    if run.exit_code != 0:
        raise ToolError(run.stderr)
    return int(run.stdout)

fs.add_tool(count_todos)
await fs.write(
    path="/docs/plan.md",
    content="TODO: name the owner\nDone\n",
    parents=True,
    authority=system,
)
```

The shell runs a tool by its name, as it runs any other word. So one line may start the tool, and the tool runs a line of its own:

```python
run = await fs.cli("count_todos /docs", authority=ada)
assert run.stdout == "1\n", run.stderr
```

Call a verb of the context, such as `ctx.read` or `ctx.grep`, where one is enough. It costs less than a line, and it takes no [line turn](../reference/shell.md#budgets), of which the whole file system shares a fixed number (`shell_budgets={"lines": ...}`).

**A tool does through its context only what its caller may do.** Every verb called on the context carries the caller's authority, passes path validation and matching host policies, and leaves a call-log entry whose parent is the enclosing `exec`.

- **Relative paths.** A relative path passed to a context verb as a string is joined to `ctx.cwd`, the directory the tool was started in: a `path` or `paths` argument, `src`/`dest` and each pair of `moves` and `copies`, `to=` of `restore`, `source=`/`target=` of `mkedge` and `rmedge`, and `cwd=` of `cli` and `exec`. `glob`, `grep`, and `search` default to `ctx.cwd` when `paths` is omitted. The path of an `Entry` and each end of an `Edge` follow `ctx.cwd` the same way, wherever the model was built: `Entry(path="notes.md", content=...)` written through the context lands at `ctx.cwd / "notes.md"`, as `path="notes.md"` does. A `..` that climbs above the root stops at `/` by either spelling. A `Path` value names an absolute place: `Entry(path=Path("notes.md"))` is `/notes.md` wherever the tool runs. Outside a tool, a relative path names a place beneath `/`.
- **Call facts.** Read `ctx.authority`, `ctx.cwd`, `ctx.env` (immutable), and `ctx.session` (a `SessionLabel` when run through a session, or `None`).
- **Call lifetime.** A context lives only for that one call. When the call returns, raises, times out, or is cancelled, VFS cancels every nested call in flight through it and any further call on the context answers `vfs.cancelled` without touching storage, policies, or the call log.

## Step 7: Report Domain Errors and Set Deadlines

Raise `ToolError` when a tool wants to report a clean failure message to the caller with exit status `1` instead of logging an internal error:

```python
from vfs import ToolError

@tool(deadline=10.0)
async def fetch_note(name: str) -> str:
    """Fetch a note by name."""
    if not name:
        raise ToolError("name must not be empty")
    return name
```

Set `deadline=` (in seconds) on `@tool` when a tool needs a shorter or longer ceiling than the file system's default (`shell_deadline_ms`, 30 seconds). Write tools that talk to slow or hanging external services as `async def` so cancellation reaches them at the deadline instead of leaving a daemon thread that holds one of the file system's [tool places](#how-many-tools-run-at-once). Each plain body that outlives its call logs one `WARNING` on `vfs.tools` naming the tool; while every place is held, every later plain tool call answers `124` saying the tool did not start.

## Step 8: Link a Skill to the Tool It Uses

An edge may name a tool at `/bin/<name>` as either end, and a connected server's tool at `/mcp/<server>/tools/<name>` too ([Connect an MCP Server](connect-an-mcp-server.md) says how). Link a skill's `SKILL.md` to the tool it uses with `mkedge`, and a walk from either finds the other: outbound from the skill reaches the tool, and inbound from the tool reaches every file that links to it. A tool end needs what a file end needs in its place: `contribute` at the tool's path to link from it (beneath `/bin`, only the system holds above `read`), and `list` to link to it. Ada holds `contribute` at the skill and `read` at the tool:

```python
await fs.write(
    path="/skills/count/SKILL.md",
    content="Count the words of a draft with word_count.",
    parents=True,
    authority=system,
)
await fs.grant("/skills", "ada", "contribute", authority=system)
linked = await fs.mkedge(
    source="/skills/count/SKILL.md",
    target="/bin/word_count",
    edge_type="uses",
    authority=ada,
)
assert linked.success

uses = await fs.traverse(
    "outbound", "/skills/count/SKILL.md", authority=ada
)
assert uses.paths == (
    "/skills/count/SKILL.md",
    "/bin/word_count",
)
users = await fs.traverse(
    "inbound", "/bin/word_count", authority=ada
)
assert "/skills/count/SKILL.md" in users.paths

# Bob may not list the tool, so his walk does not reach it.
await fs.grant("/skills", "bob", "read", authority=system)
hidden = await fs.traverse(
    "outbound", "/skills/count/SKILL.md", authority=bob
)
assert hidden.paths == ("/skills/count/SKILL.md",)
```

A tool's node is the tool's own row, a file of the root storage, by the caller's rung, as `stat` of its path answers it. A tool the caller may not list is in no walk, and neither is anything reached only through it. A caller holds at most `read` at a tool's path, so a caller links a file to a tool and never a tool to a file. An edge to a tool is an edge to a file: `remove_tool` moves the tool's entry to the trash, no walk shows the edge while the entry is deleted, and a restore of the entry by the system returns it. `rmedge` removes an edge between live entries, as it does for any file:

```python
await fs.remove_tool("word_count")
gone = await fs.traverse(
    "outbound", "/skills/count/SKILL.md", authority=ada
)
assert gone.paths == ("/skills/count/SKILL.md",)

# Restoring the entry brings the edge back; rmedge removes it.
await fs.restore("/bin/word_count", authority=system)
fs.add_tool(word_count)
removed = await fs.rmedge(
    source="/skills/count/SKILL.md",
    target="/bin/word_count",
    edge_type="uses",
    authority=ada,
)
assert removed.rows[0].status == "deleted"
```

## Step 9: Let an Agent Find a Tool

An agent that has a task and no tool in mind searches, with the verb it already uses for files. A tool's manual is a file of the root storage, so a `search` that names no path ranks the manuals the caller may read beside the files, in one list and by one index. Scope it to `/bin` to rank the tools alone, and pass `globs_not=("/bin/**", "/mcp/**")` to rank the files alone:

```python
found = await fs.search(
    "count the words of a text", authority=ada
)
assert "/bin/word_count" in found.paths

tools_only = await fs.search(
    "count words", paths=["/bin"], authority=ada
)
assert "/bin/word_count" in tools_only.paths

files_only = await fs.search(
    "count words",
    globs_not=("/bin/**", "/mcp/**"),
    authority=ada,
)
assert not any(
    str(path).startswith("/bin/") for path in files_only.paths
)
```

`grep` and `glob` reach `/bin` as any directory of the root storage: one that names no path reads the manuals the caller may read, and `globs_not=("/bin/**",)` leaves them out. A caller needs `read` at a tool's path for `search` and `grep` to find its text, as at any file.

A manual is ranked as a file is: by its words from the moment its entry is written, and by its vector after the next index pass. `/bin` has no ranker of its own; `tool_embedder=` and `tool_vectors=` concern the tools of a connected server beneath `/mcp` alone.

## How Many Tools Run at Once

A **tool place** is room for one plain tool to run. A plain tool is one written with `def`. Each call of one runs on a thread of its own, and it holds a tool place from just before its function starts until the function returns. A file system has 32 of them. A call that finds none free waits for one, first come first served, and the wait counts against its deadline. Checking a very large argument, or writing out a very large return, holds a tool place for as long as it takes. A plain tool that starts another plain tool lends it its own tool place, one at a time, so a tool that starts others never waits for a place it holds itself.

Set the number with `tool_places` when you build the file system. It is a whole number from 1.

```python
busy_fs = AsyncVirtualFileSystem(tool_places=64)
```

The tool places belong to that one file system object. Another object has tool places of its own, even over the same database, and so does every process.

**To choose the number, multiply the calls that arrive in a second by the seconds one call holds its place.** Ten calls a second of a tool that takes two seconds hold twenty places. Then add room for bursts, because calls do not arrive evenly: with exactly twenty places, a few calls that arrive together already wait. A call that waits past its deadline answers `124`. Each place in use is a thread, so a larger number helps tools that wait and does little for tools that compute, which share the machine's cores.

**A tool written with `async def` holds no tool place while it runs.** It runs on the event loop and gives the loop back at every `await`, so many of them wait side by side. Write a tool that waits on a network as `async def`, and keep the tool places for functions that have to block a thread.

A tool that a shell line started keeps that line waiting, and the line holds a [line turn](../reference/shell.md#budgets) until the tool returns, whichever way the tool is written. So where agents start slow tools from lines, raise `lines` together with `tool_places`:

```python
patient_fs = AsyncVirtualFileSystem(
    tool_places=64,
    shell_budgets={"lines": 64},
)
```

A tool may start lines of its own with `ctx.cli`. Those run on the line turns the file system shares, and a plain tool has one more that is its own, so its line never waits for a line that is waiting for its tool place.

## How a Tool's Entry Is Kept

A tool is a file at `/bin/<name>` of the root storage, of `text/plain` with the executable bit set, whose text is its manual. Only the system writes beneath `/bin`: a caller holds at most `read` there, whatever the root's posture gives, and `read` at a tool's path runs it. A tree published at `read` therefore lets its readers run every tool they can read, and a host closes a tool by a posture at its path. A caller who was granted `read` at `/` keeps every tool, since a grant only adds access.

- **The start.** A file system does no I/O when it is built. Each process writes, as the system, the manuals of its tools that differ from what is stored, before the first call that can see `/bin` (`ls /`, an unscoped `glob`, `grep` or `search`, any verb at or beneath `/bin`, `exec` there and a line's lookup on `PATH`). A second process of the same application finds nothing that differs and writes nothing. No start removes an entry, so a tool taken out of the code without `remove_tool` stays listed.
- **A slow or failed start.** A call waits on the start at most one second, then is answered from what is stored while the start goes on. A start that fails logs one `WARNING` on the `vfs.tools` logger with its cause, is answered from what is stored, and is tried again after a minute or at the next `add_tool`. **A tool whose first entry is not written yet is not found.** On a new database, or for a tool new to the code, nothing is stored to answer from. Its `exec` then answers status 127 with `vfs.not_found`, marked as not worth a retry, although the process holds the function. So before you serve callers, `stat` each tool's path as the system, `await fs.stat("/bin/word_count", authority=Authority.system())`, and repeat it with a short sleep until it succeeds, for a few minutes at most. Past that, read the `vfs.tools` log for why the entries were not written. One call may not be enough, since it too waits at most one second. A root whose permission map or masked operations refuse a write at `/bin` is not written.
- **Removing a tool.** `await fs.remove_tool(name)` waits for a start in flight, moves the entry to the trash for every process at once, then swaps the catalogue. It raises `ValueError` with the storage's words for a refusal and `ConnectionError` for a storage that failed, and leaves the tool registered when it raises.
- **A tool this process does not hold.** `exec` of an entry whose function the process does not hold, written by a peer that registers more tools, answers status 126 with `NAME: the tool is not available in this process`, and so does a line that names it on `PATH`; the line goes on to its next command.
- **A line and `exec`.** A line runs the shell's words and bash's builtins from its own tables, by the rights of their paths, and reads no entry; `exec` runs what is stored. On a root storage that keeps no tool entries, a line runs `grep` while `exec /bin/grep` answers 126, and while a start is slow or has failed, `exec` answers from what is stored. A host's tool is found by a line on `PATH`, by its stored entry, as `exec` finds it.
- **A root that keeps no tool entries.** A root storage that is no `SupportsToolEntries` has no `/bin`: nothing is listed there, a write there is refused with `vfs.invalid`, and `add_tool` raises `ValueError` naming the storage's class.

## Operational Notes

- **Validators run before policies or approvals.** Any Pydantic validator (such as `AfterValidator`) on a tool's parameter runs for every caller who holds `read` before host policies or approvals are asked. Keep validators pure, side-effect-free, and non-blocking.
- **The right to run a tool is read once, as the call starts.** A grant revoked, a posture changed or a tool removed while a call waits for a policy or for a thread does not stop that call. The caller's next call sees it.
- **Do not block the event loop.** An `async def` tool body or a validator that performs blocking work without awaiting holds the kernel's event loop — and every call on that file system — until it returns.
- **Cancellation on the blocking face.** On `VirtualFileSystem`, `close()` waits for cancelled tasks on its background loop thread. An `async def` tool body that catches `asyncio.CancelledError` and never returns will hold `VirtualFileSystem.close()` open.
- **Do not send secrets as tool arguments.** The [call log](../reference/call-log.md) keeps the arguments passed to `exec` (as given in `args` or `arguments=`) for the log's lifetime, including refused calls.

When you no longer want a tool exposed, remove it with `await fs.remove_tool("word_count")`, which moves its entry at `/bin/word_count` to the trash, and close the file system with `await fs.close()`.
