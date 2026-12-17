# Give an Agent a Tool

This guide shows how to register a Python function as a [tool](../reference/glossary.md#tool) on a file system, close `/bin` so tools are hidden by default, grant one caller access to a tool, read its [manual](../reference/glossary.md#manual), and call it with `exec`.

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

## Step 3: Close `/bin` and Grant Access to One Caller

Close `/bin` with a posture of `"none"`, then grant each caller the rung they need on each tool:

- `"list"` lets a caller see the tool's name in `ls /bin` and `stat /bin/<name>` as a bare file row, without reading its manual.
- `"read"` lets a caller read the tool's manual at `/bin/<name>`.
- `"contribute"` marks the tool executable (`x`) for that caller and permits running it.

A caller who holds `"none"` sees the exact same result as if the tool were never registered.

```python
system = Authority.system()
ada = Authority.of(Principal("ada"))
bob = Authority.of(Principal("bob"))

await fs.set_posture("/bin", "none", authority=system)
await fs.grant(
    "/bin/word_count", "ada", "read", authority=system
)

# Ada sees and reads the tool.
# Bob sees the shell's own words alone.
ada_ls = await fs.ls("/bin", authority=ada)
bob_ls = await fs.ls("/bin", authority=bob)
assert "/bin/word_count" in ada_ls.paths
assert "/bin/word_count" not in bob_ls.paths
assert "/bin/grep" in bob_ls.paths
```

`/bin` also lists every word the shell runs itself, such as `grep`, `sort` and `search`, each with its manual. A posture or a grant at `/bin` decides the host's tools for a named caller and leaves the words to it: every named caller is shown them and may run them, and a grant at a word's path is refused. A caller with no name is the other case. The posture decides the words for it as it decides the tools: a posture at `/bin` closes the host's tools and the shell's words together for it, and a posture at one word's path, such as `"contribute"` at `/bin/wc`, opens or closes that word alone. A short spelling is its own word: `trav` is held at `/bin/trav`, so close it beside `/bin/traverse`. Where no posture was set, a caller with no name holds every word. To keep a named caller from running a word through `exec`, register a [policy](../reference/glossary.md#policy) on `ExecStep` that denies the step at `/bin/<word>`.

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

Grant `contribute` at `/bin/word_count` to run the tool. You can call it with words (options and positional operands), with connected `stdin`, with `arguments=`, or with `--json` followed by the JSON object text (or `--json -` to read the JSON object from `stdin`). Pass `--help` as the first word at `read` to print the manual without running host code:

```python
await fs.grant(
    "/bin/word_count", "ada", "contribute", authority=system
)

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

Every `exec` call returns a `Run`. Check `run.success` and `run.exit_code`:

- `0` — the function returned within its deadline and output budget.
- `1` — the function raised `ToolError` (its message is on `stderr`), another exception (`<name>: tool failed` on `stderr`, traceback logged on `vfs.tools`), returned an unserializable value or failed verb answer, or an `@path` file read was refused (carrying the read's own error). `success` is `True` when the function ran and `False` when an `@path` read was refused before entry.
- `2` — invalid words, unexpected `stdin`, or invalid argument object (`vfs.invalid`), naming each option or field path without echoing the rejected value.
- `124` — deadline passed (`vfs.timeout`); the message notes that the tool may still be running, or, where every plain-tool place was held until the deadline, that the tool did not start.
- `126` — refused without running (insufficient rung, policy denial, masked `exec`, or unauthenticated caller).
- `127` — unknown tool or one the caller may not list (`vfs.not_found`).
- `137` — input (words, connected input, `@path` files, base64 growth, and serialized JSON) or output exceeded its byte budget, or nested `exec` depth exceeded `hop_budget` (`vfs.budget_exhausted`).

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

Set `deadline=` (in seconds) on `@tool` when a tool needs a shorter or longer ceiling than the file system's default (`shell_deadline_ms`, 30 seconds). Write tools that talk to slow or hanging external services as `async def` so cancellation reaches them at the deadline instead of leaving a daemon thread occupying one of the file system's 32 plain-tool worker places. Each plain body that outlives its call logs one `WARNING` on `vfs.tools` naming the tool; while all 32 places are held, every later plain tool call answers `124` saying the tool did not start.

## Step 8: Link a Skill to the Tool It Uses

An edge may name a tool at `/bin/<name>` as either end, and a connected server's tool at `/mcp/<server>/tools/<name>` too ([Connect an MCP Server](connect-an-mcp-server.md) says how). Link a skill's `SKILL.md` to the tool it uses with `mkedge`, and a walk from either finds the other: outbound from the skill reaches the tool, and inbound from the tool reaches every file that links to it. A tool end needs what a file end needs in its place: `contribute` at the tool's path to link from it, and `list` to link to it. Ada holds `contribute` at the skill and `contribute` at the tool:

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

A tool's node is the tool's own row, by the caller's rung, as `stat` of its path answers it: its manual's facts at `read`, a bare row at `list`. A tool the caller may not list is in no walk, and neither is anything reached only through it. An edge outlives a tool that is removed: no walk shows it while no tool has the name, and it returns when a tool of that name is registered again. `rmedge` removes such an edge for a caller who holds `contribute` at the tool's path, whether or not a tool has the name now:

```python
fs.remove_tool("word_count")
gone = await fs.traverse(
    "outbound", "/skills/count/SKILL.md", authority=ada
)
assert gone.paths == ("/skills/count/SKILL.md",)
removed = await fs.rmedge(
    source="/skills/count/SKILL.md",
    target="/bin/word_count",
    edge_type="uses",
    authority=ada,
)
assert removed.rows[0].status == "deleted"
fs.add_tool(word_count)
```

## Step 9: Let an Agent Find a Tool

An agent that has a task and no tool in mind searches, with the verb it already uses for files. A `search` that names no path ranks the manuals of the tools the caller may read beside the files, in one list; a tool's row is at the tool's own path and its one region is its manual. Scope it to `/bin` to rank the tools alone, and pass `globs_not=("/bin/**", "/mcp/**")` to rank the files alone:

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

`grep` and `glob` find a tool only when their `paths` name `/bin` or a path beneath it; one that names no path reads no manual. A caller needs `read` at a tool's path for `search` to rank it: a tool it may only list is found by `ls` and `glob` and never by `search`, and a tool below `read` changes no score, no count and no record of the answer.

A manual is ranked by its words, with the lexical index's own tokenizer and BM25, and by its vector where the file system holds an embedder for tools. `tool_embedder=` names that provider; with none, the root storage's own embedder is used, and `tool_vectors=False` ranks manuals by their words alone. A manual's vector is made off every call by a task of the file system, so a search never waits on the provider: a manual is ranked by its words until its vector is made, and a search's `legs` say how many manuals had none.

Where a mount answers too, the kernel's merge places every row by one BM25 over its region text and keeps each answerer's own order. A tool that matches the query by meaning alone and shares no word with it therefore keeps its place among the tools and is placed after every row that shares a word. A host that wants meaning to place a tool among files gives the file system a `rerankers=` stage of its own.

## Operational Notes

- **Validators run before policies or approvals.** Any Pydantic validator (such as `AfterValidator`) on a tool's parameter runs for every caller who holds `contribute` before host policies or approvals are asked. Keep validators pure, side-effect-free, and non-blocking.
- **Do not block the event loop.** An `async def` tool body or a validator that performs blocking work without awaiting holds the kernel's event loop — and every call on that file system — until it returns.
- **Cancellation on the blocking face.** On `VirtualFileSystem`, `close()` waits for cancelled tasks on its background loop thread. An `async def` tool body that catches `asyncio.CancelledError` and never returns will hold `VirtualFileSystem.close()` open.
- **Do not send secrets as tool arguments.** The [call log](../reference/call-log.md) keeps the arguments passed to `exec` (as given in `args` or `arguments=`) for the log's lifetime, including refused calls.

When you no longer want a tool exposed, remove it with `fs.remove_tool("word_count")`, and close the file system with `await fs.close()`.
