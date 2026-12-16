# Give an Agent a Tool

This guide shows how to register a Python function as a [tool](../reference/glossary.md#tool) on a file system, close `/bin` so tools are hidden by default, grant one caller access to a tool, and read its [manual](../reference/glossary.md#manual).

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

Arguments:
  text    string   required  Text to count.
  unique  boolean  default false

Input schema:
{"additionalProperties":false,"properties":{"text":{"description":"Text to count.","type":"string"},"unique":{"default":false,"type":"boolean"}},"required":["text"],"type":"object"}

Output schema:
{"type":"integer"}
```

When you no longer want a tool exposed, remove it with `fs.remove_tool("word_count")`, and close the file system with `await fs.close()`.
