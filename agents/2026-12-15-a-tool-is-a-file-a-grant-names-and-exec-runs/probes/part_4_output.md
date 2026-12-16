# The names a line holds and the schema of a signature: the output

Run on 2026-12-15 at `5b216f0a`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, on Python 3.13, by [the probe](part_4_the_names_a_line_holds_and_the_schema_of_a_signature.py). Run again on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`: every line was printed as below but the extension's exports about the shell, which gained `SHELL_ENV_BYTES` and `SHELL_HOST_SET` and are given as that run printed them.

```
## The tables that hold a line's own command words

- the library's programs, `extension().SHELL_PROGRAMS`: 38 names
- the host's programs, `vfs.shell.programs.PROGRAMS`: ['edit', 'find', 'glob', 'grant', 'grants', 'grep', 'mkedge', 'revoke', 'rmedge', 'search', 'traverse', 'versions']
- the short spellings, `vfs.shell.manuals.SPELLINGS`: {'trav': 'traverse'}
- the refused programs, `REFUSED_PROGRAMS`: ['curl', 'wget']
- the names with a hint and no program, `UNKNOWN_PROGRAMS`: 80 names
- `jq` is in: no table Python reads
- `python3` is in: ['hint']
- `git` is in: ['hint']
- `awk` is in: ['hint']
- `bash` is in: no table Python reads
- `sh` is in: no table Python reads
- what the extension exports about the shell: ['SHELL_BUDGETS', 'SHELL_BUDGET_STATUS', 'SHELL_CANCELLED_STATUS', 'SHELL_DEADLINE_STATUS', 'SHELL_ENV_BYTES', 'SHELL_GREP_LONG_NAMES', 'SHELL_HOST_SET', 'SHELL_PROGRAMS', 'SHELL_UNCOUNTED_OPS']
- the longest path segment, `MAX_SEGMENT_LENGTH`: 255 bytes

## What Pydantic builds from a signature

- the properties, in order: ['title', 'target', 'body', 'tags', 'level', 'retries', 'note']
- required: ['title', 'target', 'body', 'tags']
- `body`: {"format": "binary", "title": "Body", "type": "string"}
- `tags`: {"items": {"type": "string"}, "title": "Tags", "type": "array"}
- `level`: {"default": "low", "enum": ["low", "high"], "title": "Level", "type": "string"}
- `retries`: {"default": 2, "description": "How many times to try again.", "maximum": 5, "minimum": 0, "title": "Retries", "type": "integer"}
- `note`: {"anyOf": [{"type": "string"}, {"type": "null"}], "default": null, "title": "Note"}
- `target`: {"$ref": "#/$defs/Target"}
- `$defs`: ['Target']
- additionalProperties: False
- the schema as compact JSON is 847 bytes
- the raw annotation of `title` under postponed evaluation: 'str'
- the resolved hint of `title`: <class 'str'>
- the return hint: dict[str, int]

## What `inspect.cleandoc` does to a docstring

- as written: 'Publish a report.\n\nThe report is rendered and sent to the target. A second\nparagraph is kept as written.\n'
- cleaned: 'Publish a report.\n\nThe report is rendered and sent to the target. A second\nparagraph is kept as written.'

## How four kinds of callable are told apart

- a plain function: iscoroutinefunction=False, isasyncgenfunction=False
- an async function: iscoroutinefunction=True, isasyncgenfunction=False
- an async generator: iscoroutinefunction=False, isasyncgenfunction=True
- an object whose `__call__` is async: iscoroutinefunction of the object=False, of its `__call__`=True
```
