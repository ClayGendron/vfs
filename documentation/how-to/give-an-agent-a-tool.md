# Give an Agent a Tool

This guide shows how to register a Python function as a [tool](../reference/glossary.md#tool) on a file system, close `/bin` so tools are hidden by default, grant one caller access to a tool, read its [manual](../reference/glossary.md#manual), and call it with `exec`.

## Step 1: Decorate a Function with `@tool`

Mark a plain `def` or `async def` function with `@tool`. Every parameter must carry a type annotation. Leave the argument list out of the docstring: VFS builds the `Arguments:` rows and JSON schemas straight from the signature and any `Annotated[..., Field(description=...)]` metadata, so repeating them in the docstring duplicates them in the manual.

```python
from typing import Annotated
from pydantic import Field
from vfs import AsyncVirtualFileSystem, Authority, Principal, tool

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
await fs.grant("/bin/word_count", "ada", "read", authority=system)

# Ada sees and reads the tool; Bob gets the same answer as for an absent name.
assert (await fs.ls("/bin", authority=ada)).paths == ("/bin/word_count",)
assert (await fs.ls("/bin", authority=bob)).paths == ()
```

## Step 4: Read the Manual

Read `/bin/word_count` as Ada to inspect the generated manual — the docstring as written, one aligned row per argument, and the compact input and output JSON schemas:

```python
manual = (await fs.read("/bin/word_count", authority=ada)).one().content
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
await fs.grant("/bin/word_count", "ada", "contribute", authority=system)

# Options and operands are bound to the schema by one table, producing the same call as arguments=.
by_words = await fs.exec("/bin/word_count", ["--unique", "two words two"], authority=ada)
by_object = await fs.exec("/bin/word_count", arguments={"text": "two words two", "unique": True}, authority=ada)
by_stdin = await fs.exec("/bin/word_count", ["--unique"], stdin=b"two words two", authority=ada)
assert by_words.stdout == by_object.stdout == by_stdin.stdout == "2\n"

same = await fs.exec("/bin/word_count", ["--json", '{"text": "two words"}'], authority=ada)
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
- `124` — deadline passed (`vfs.timeout`); the message notes that the tool may still be running.
- `126` — refused without running (insufficient rung, policy denial, masked `exec`, or unauthenticated caller).
- `127` — unknown tool or one the caller may not list (`vfs.not_found`).
- `137` — input (words, connected input, `@path` files, base64 growth, and serialized JSON) or output exceeded its byte budget (`vfs.budget_exhausted`).

## Step 6: Report Domain Errors and Set Deadlines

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

Set `deadline=` (in seconds) on `@tool` when a tool needs a shorter or longer ceiling than the file system's default (`shell_deadline_ms`, 30 seconds). Write tools that talk to slow or hanging external services as `async def` so cancellation reaches them at the deadline instead of leaving a daemon thread occupying one of the file system's 32 plain-tool worker places.

## Operational Notes

- **Validators run before policies or approvals.** Any Pydantic validator (such as `AfterValidator`) on a tool's parameter runs for every caller who holds `contribute` before host policies or approvals are asked. Keep validators pure, side-effect-free, and non-blocking.
- **Do not block the event loop.** An `async def` tool body or a validator that performs blocking work without awaiting holds the kernel's event loop — and every call on that file system — until it returns.
- **Cancellation on the blocking face.** On `VirtualFileSystem`, `close()` waits for cancelled tasks on its background loop thread. An `async def` tool body that catches `asyncio.CancelledError` and never returns will hold `VirtualFileSystem.close()` open.
- **Do not send secrets as tool arguments.** The [call log](../reference/call-log.md) keeps the arguments passed to `exec` (as given in `arguments=` or in `--json` words) for the log's lifetime, including refused calls.

When you no longer want a tool exposed, remove it with `fs.remove_tool("word_count")`, and close the file system with `await fs.close()`.
