# Tools

A [tool](../glossary.md#tool) is a host-written Python function (plain `def`, `async def`, or a callable object with `name=`) marked with `@tool` and registered explicitly on a file system via `add_tool`. Once registered, its [manual](../glossary.md#manual) is stored as a file of the root storage at `/bin/<name>`, written before the first call that can see `/bin`, and shown according to the caller's rung at that path.

```python
from vfs import AsyncVirtualFileSystem, Authority, tool

@tool
def word_count(text: str, unique: bool = False) -> int:
    """Count the words of a text."""
    words = text.split()
    return len(set(words)) if unique else len(words)

fs = AsyncVirtualFileSystem()
fs.add_tool(word_count)
system = Authority.system()
manual = (
    await fs.read("/bin/word_count", authority=system)
).one().content
```

- **Explicit registration.** `@tool` returns a frozen `Tool` descriptor and registers nothing. Pass it to `fs.add_tool(t)`, inspect registrations with `fs.tools()`, and remove one with `await fs.remove_tool(name)`, which moves its entry to the trash before it swaps the catalogue; it raises `ValueError` for a refusal and `ConnectionError` for a storage that failed, and leaves the tool registered when it raises. `add_tool` raises `ValueError` naming the root storage's class where the root storage keeps no tool entries, one with no `write_tools`; the SQLite, Postgres and in-memory storages keep them.
- **Schema from the signature.** Hints are resolved when `add_tool` runs, compiled by Pydantic with `extra="forbid"` and base64 `bytes`, and rendered once into the manual.
- **Bytes in a model.** `bytes` are base64 in a tool's schemas, but a Pydantic model runs under its own config, whose default is text. A model with a `bytes` field, wherever it stands in a parameter's type or in the return's, needs `model_config = ConfigDict(val_json_bytes="base64", ser_json_bytes="base64")`: the first setting for a parameter, the second for a return. `add_tool` raises `TypeError` for one without it, naming the model, the field and the setting. vfs's own `Entry` and `Version` do not set them, so a tool that takes or returns either is refused. A plain dataclass and a `TypedDict` with no config of their own need neither.
- **`bytes`, not `Base64Bytes`.** A `bytes` parameter is decoded from base64 before the function runs. Pydantic's `Base64Bytes` and `Base64UrlBytes` decode base64 themselves, so they would decode it twice; `add_tool` raises `TypeError` for a parameter of either type, and for one in a model with the two settings above. In a model without the settings they are decoded once and are taken. `Base64Str` and `Base64UrlStr` are taken everywhere.
- **A bound on what is checked.** Pydantic collects every error of a call's arguments, and each error holds the keys that lead to its value and a copy of the value, so a few bytes of wrong input can take gigabytes to refuse. Before the check, VFS weighs the arguments as if every value were wrong: 1 KiB for a value and 4 KiB for an object, twice the length of the keys above it, and its text plus 128 bytes for each object or list around it. Past 256 MiB the call is refused with status `137`, `vfs.budget_exhausted`, and nothing is checked. One list of about 200,000 numbers, 10,000 records of 10 fields, and one text of 64 MiB pass. A word for a parameter that takes a text or a JSON value is counted as JSON where it begins with `[` or `{`, so a long text that begins so is sent by `--json` or `arguments=`.
- **Per-call contexts.** A tool that needs to call file system verbs declares one parameter annotated `ToolContext` (plain `def`) or `AsyncToolContext` (`async def`). VFS omits that parameter from the schema and manual and supplies a fresh [context](../glossary.md#context) bound to the caller's authority and `cwd` for that one call.
- **Rights govern visibility.** A tool's entry is a file of the root storage at `/bin/<name>`, of `text/plain` with the executable bit set, whose text is its manual. Grants and postures at `/bin` and `/bin/<name>`, stored at those paths, decide who sees the name (`list`) and who reads the manual and runs the tool (`read`). No caller but the system holds more than `read` there, so `executable` is shown as stored. A named caller holding `none` who lists, reads or runs the tool gets the same answer as if it were never registered. Where the posture is set on the tool's own path, a caller with no name gets `vfs.unauthenticated` from a call such as `exec` or `stat`, and `vfs.not_found` at a name that was never registered; see [Access Levels](../access-levels.md#errors).

::: vfs.tool

::: vfs.Tool

::: vfs.ToolError

::: vfs.ToolContext

::: vfs.AsyncToolContext
