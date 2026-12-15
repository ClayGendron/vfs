# A function a host registers is a name and a manual in `/.vfs/bin`, shown by the caller's rung

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 4 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 1, 2, 3 and 14 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) with its ten rulings of 2026-12-06, and from decisions 2, 3, 4 and 6 of [the views spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md); both were last checked at `27f3d24d`. Every claim about the tree below is read on `dev` at `c279eb26`, and every result quoted from a run is from [the probe](probes/part_4_the_names_a_line_holds_and_the_schema_of_a_signature.py), whose [output](probes/part_4_output.md) is beside it, or from [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md). Nothing in this part runs a tool: that is part 5.

## The outcome wanted

A host writes a function and registers it:

```python
@tool
def word_count(text: str, unique: bool = False) -> int:
    """Count the words of a text."""
    ...

fs = AsyncVirtualFileSystem(tools=[word_count])
```

`ls /.vfs/bin` then lists `word_count` to a caller who holds `list` there, and `cat /.vfs/bin/word_count` prints its manual to one who holds `read`: the docstring as written, a row for each argument, and the schema. A caller who holds neither is answered exactly as if no such tool were registered. No read of any kind calls the function. A listing of 10,000 tools costs the root storage one rights question.

## Builds on

- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**: `/.vfs` is a directory that lists its heads, and its decision 9 leaves `bin` to this part.
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**: `rungs_at`, the highest rung a caller holds at each of many paths, from one read of rights.
- **The grant verbs at a `/.vfs` path**, on `dev`: a posture and a grant at `/.vfs/bin` and at a tool's path are rows of the root storage and decide what `holds` answers there, run by the plan's probe.
- **The refusal of a write beneath `/.vfs`**, on `dev`: `vfs.invalid` at the path named, before any storage is called (`src/vfs/paths.py:909-935`).
- **A registry held as one snapshot behind a lock**, on `dev`: `add_policy`, `remove_policy` and `policies()` are plain methods of both file system classes, and a change swaps one immutable set under `_policy_lock` (`src/vfs/base.py:846-867`, `src/vfs/sync.py:306-314`).
- **Pydantic**, a core dependency (`pyproject.toml:36`), 2.14.0 installed.
- **Rulings 52, 53, 58, 62, 64, 67, 68 and 70** of 2026-12-06, in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md).

## Terms

- **Tool.** A Python function a host registers with a file system. It runs in the host's process.
- **Descriptor.** The frozen value `@tool` returns: the function and what was said about it. It is a `Tool`.
- **Catalogue.** The tools one file system holds, as one immutable snapshot: a mapping from name to compiled entry and the names in path order.
- **Manual.** The UTF-8 text a tool's path reads as. It is built once, when the tool is installed.
- **Served head.** A name beneath the root's `/.vfs` that the router answers itself, from memory, before any storage is asked.
- **Rung.** One of `none`, `list`, `read`, `add`, `contribute`, `read_write`, lowest first.

## What the code does today

- **Nothing is registered and nothing is served.** `tool`, `Tool`, `add_tool` and `remove_tool` are absent from `src/`, and `/.vfs/bin` answers `vfs.not_found` to `ls` and `stat` (the plan's probe).
- **A tool's path already has rights.** A posture of `read` at `/.vfs/bin` and a grant of `contribute` at `/.vfs/bin/publish` gave three callers the rungs those rows state, at a path that holds no row (the plan's probe).
- **The command words a line runs itself are in five tables, and Python reads three.** Run: the library's programs are 38 names in `extension().SHELL_PROGRAMS`; the host's programs are the 12 keys of `PROGRAMS` (`src/vfs/shell/programs.py`), from `edit` to `versions`; the short spellings are `{"trav": "traverse"}` (`src/vfs/shell/manuals.py:22`); `curl` and `wget` are refused by name (`src/vfs/shell/unavailable.py:63`); and 80 names such as `git`, `awk` and `python3` carry a hint and run nothing (`unavailable.py:103`). Bash's own builtins and the reserved words are tables of the shell crate (`BUILTINS` at `crates/vfs-shell/src/machine/builtins/mod.rs:22`, read through `builtin_names` at `:96`, and `KEYWORDS` at `crates/vfs-shell/src/syntax/mod.rs:12`), and the extension exports neither: its exports about the shell are seven names, of which `SHELL_PROGRAMS` is the only list of names.
- **Pydantic builds a schema from a signature.** Run on a function of seven arguments: the properties came in declaration order; the required names were the four with no default; a `Literal` became an `enum`; `Annotated[int, Field(ge=0, le=5, description=...)]` kept its bounds and its words; `str | None` became an `anyOf` with `null`; a nested model went to `$defs`; `extra="forbid"` gave `additionalProperties: false`; and a `bytes` argument became `{"type": "string", "format": "binary"}`, which is not base64.
- **A raw annotation is a string under postponed evaluation.** Run: the raw annotation of `title` was `'str'`, and `typing.get_type_hints` resolved it to the class.
- **A docstring arrives dedented, with its last newline.** Run on Python 3.13: the docstring as the function holds it was already dedented, and `inspect.cleandoc` only removed the final newline.
- **Four kinds of callable are told apart by two tests.** Run: `inspect.iscoroutinefunction` is true for an `async def` and false for a plain function, for an async generator and for an object whose `__call__` is `async def`; `inspect.isasyncgenfunction` is true for the generator alone.
- **A mode's `x` is the stored bit.** The shell reference says `x` on a file means "the file carries the executable bit", and that `w` is never shown beneath `/.vfs` (`documentation/reference/shell.md:159-169`).

## The problem

A function that exists in one host process needs an address a grant can name, and it needs to be found by the verbs an agent already uses. A stored manifest, which is what `/.agents/tools/<name>/TOOL.md` was, can outlive the function, be read on a host that does not hold it, and be written by a caller. A registry reached by an API of its own would need rights of its own. So a tool is given a path that no storage holds a row for, and the router answers reads of it from the registry. Two things then decide whether the design holds at the reference deployment. The first is that nothing leaks: a caller who may not list a tool must get the same bytes back, from every verb, as from a file system where the tool was never registered. The second is cost: at 10,000 tools and 150,000 verb calls a day, a listing must not ask one rights question a name, and no read may call a function.

## Decisions

### Registration

1. **`tool` and `Tool` are exported from `vfs`, and `@tool` returns a frozen descriptor.** `@tool` bare and `@tool(name=...)` are accepted. The default name is the function's own. The descriptor holds the function and the name, and decorating calls nothing. `add_tool` takes a `Tool` and nothing else; another framework's tool object is refused with `TypeError`. Reason: ruling 68, and a host wraps another framework's tool in a function of its own. The keyword `deadline=` is added to `tool` by part 5 and `stdin=` by part 6, and `approval=` and `version=` by the second part of spec 3; each is additive. The source's `mime_type=` is not carried, by part 5's decision 20.
2. **A plain function and an `async` function are both accepted, and what is refused is refused when it is decorated.** An object whose `__call__` is `async def` is an `async` tool. `TypeError` is raised for an async generator, a generator, a positional-only parameter, `*args`, `**kwargs`, and a parameter with no annotation. `ValueError` is raised for a name outside the grammar of decision 5. Reason: ruling 62 accepts a plain `def`; and each of these is visible in the signature without resolving a hint, so the error is raised on the line that made it.
3. **Hints are resolved and the schema is compiled when the tool is installed, not when it is decorated.** `add_tool` and the constructor resolve every parameter's hint once, with `typing.get_type_hints(function, include_extras=True)`. A hint that cannot be resolved, or a type Pydantic can build no schema for, raises `TypeError` naming the tool and the parameter; the raw annotation's text is never used in its place. Reason: the host-tool spec's rulings found that on Python 3.14 a decorator that resolves hints fails on a type defined later in the module, and that one unresolvable hint hides every other.
4. **The schema is the signature's, built by Pydantic, and nothing else may be given.** One model is made from the parameters in declaration order, with `extra="forbid"`. A parameter with no default is required; an optional type permits `null` and does not make omission lawful. A `bytes` parameter is published as `{"type": "string", "contentEncoding": "base64"}`. The return annotation gives an output schema where Pydantic can express it, and none otherwise. Reason: rulings 67 and 68 take the arguments from the function's definition and remove the schema-only form with its `jsonschema` dependency. The source's `schema=` and `description=` keywords are not carried.
5. **A name is one ASCII command word, and a name a line already runs is refused.** A name matches `[A-Za-z_][A-Za-z0-9_-]*` and is at most `MAX_SEGMENT_LENGTH` bytes, 255. It is case-sensitive. Registration raises `ValueError`, naming the clash, for a name that is another registered tool, a builtin of bash, a reserved word, a program of the library, a program of the host, a short spelling, or a program refused by name. The check reads the tables the shell itself reads: the extension gains two exports, `SHELL_BUILTINS` and `SHELL_KEYWORDS`, from the crate's own tables. A name that only carries a hint, such as `git`, may be registered. Reason: ruling 70; a tool that took a builtin's name would change what a typed command runs without a word. A hinted name runs nothing today, so a tool there changes a refusal into a tool the host chose; and a later release that makes such a name a builtin stops that host's start loudly, as the ruling says.
6. **Both file system classes take `tools=()` and have `add_tool(tool)`, `remove_tool(name)` and `tools()`.** They are plain methods beside `add_policy`, they take no authority, and a session has none of them. `tools()` returns the registered descriptors in name order. The catalogue is one immutable snapshot swapped under a lock, as the policy set is. A constructor's batch is checked whole before any of it is published; a duplicate name in a batch, even of the same object, fails the batch with `ValueError`. `remove_tool` of a name not registered raises `ValueError`. A removed name may be registered again. A file system that is closed refuses both. Reason: registration is a host's act on its own process, like adding a policy; and a reader that holds a snapshot never sees half a change. Two file systems that register one name are independent.
7. **No cap is declared on the number of tools, on a schema or on a manual.** Reason: a registered function is the host's own code in the host's own process, and its manual is the host's own docstring; AGENTS.md, "Never design toward a hard scale cap". The source's `TOOL_CATALOGUE_BYTES` and its use of `SCHEMA_BYTES` are not carried. A connected server's text is another matter and is bounded in part 11.

### The manual

8. **A tool's manual is its docstring as written, then one row for each argument, then the schema.** It is built once at installation, as UTF-8 that ends with one newline, in this order:

    ```
    Count the words of a text.

    Arguments:
      text     string   required
      unique   boolean  default false

    Input schema:
    {"additionalProperties":false,"properties":{...},"required":["text"],"type":"object"}

    Output schema:
    {"type":"integer"}
    ```

    The docstring is passed through `inspect.cleandoc` and is otherwise unchanged; a function with none contributes no first block. A row holds the argument's name, its JSON type, `required` or `default` and the default as JSON, and the words of `Annotated[..., Field(description=...)]` where the author gave any. The schemas are compact JSON with sorted keys, one line each, and the output block is left out when there is no output schema. No `Args:` section is read and no docstring is parsed. Reason: ruling 67, word for word, and the source's note that a registration's identity covers "the name, the description, each argument's row and the schemas", which are therefore all in the manual's bytes. The source's trust line and its `capabilities=` keyword are not carried: they declared network access that nothing enforced.

### The served head

9. **The router serves `/.vfs/bin` at the global root, from the catalogue, ahead of any stored row of that address.** A path equal to or beneath `/.vfs/bin` is answered by the catalogue for `stat`, `ls`, `tree`, `read`, and a `glob` or `grep` scoped to it. The selection is made after the path is resolved, for a single path and for each path of a batch, and a batch that mixes catalogue paths with stored ones is answered in the caller's order. `ls /.vfs` and `tree /.vfs` at the root list `/.vfs/bin` beside `/.vfs/trash`, by the page rules of part 2. The head is a bare directory row, shown to every caller the meta root is shown to, whether or not a tool is registered. On a mount, `ls /data/.vfs` lists `trash` alone, and `/data/.vfs/bin` is an ordinary absent path. No mount, no storage object and no closeable resource is made for the head, and `mounts()` does not list it. Reason: a tool belongs to a file system and not to a storage; and a head that is always there means `ls /.vfs/bin` never answers an error on a file system with no tools. A row stored through the seam at `/.vfs/bin/x` of the root storage is not shown: a view the router owns cannot share its names with rows nobody can write through a face.
10. **A tool's row is decided by the caller's rung at the tool's path, and the rung is proven before any part of an answer is made.** The rung is read from the root storage by `rungs_at`.

    | The caller's rung at `/.vfs/bin/<name>` | `stat`, `ls`, `tree`, `glob` | `read` | scoped `grep` |
    |---|---|---|---|
    | `none` | no row; a point read answers `vfs.not_found` at the path | `vfs.not_found` | never matched |
    | `list` | a bare row: `path`, and `kind` `file` | `vfs.permission_denied` | never matched |
    | `read` or above | the manual's row: `kind` `file`, `source` `text`, `mime_type` `text/plain`, `size`, and `content` where the projection asks | the manual | matched |

    Filtering comes first: before a pattern is matched, a row counted, an answer clipped or a next key made. A row carries no `version`, no time, no `owner_id` and no `entry_id`, since nothing is stored. Reason: rulings 52 and 58, with `list` for the name and `read` for the manual; and a filter applied after counting would leak the count.
11. **A name the caller may not list is answered exactly as a name that is not registered.** For every verb of decision 9, the rows, the errors, their kinds, paths and words, the next key and the number of statements issued are the same on a file system that holds a tool the caller cannot list as on one that does not hold it. For a point read the rung is asked of the root storage at the path named even when no tool has that name. A caller with no name who holds less than `list` at the path is answered `vfs.unauthenticated`, registered or not, as at a stored path. Reason: a refusal that differs by registration tells a caller what the host installed.
12. **What a mode shows for a tool follows what the caller may do.** `can_read` is true at `read` or above. `can_write` is false for every caller. `executable` is true where the caller holds `contribute`, which is the rung a call needs, and false below it; so `ls -l` shows `-r-xr-xr-x` for a tool the caller may call and `-r--r--r--` for one it may only read. Reason: the shell reference shows a mode "from what the caller may do at the moment of asking, never from stored bits"; a tool has no stored bit, and an `x` on a tool the caller will be refused would say the opposite of the truth. This is choice 2.
13. **The rights question is one `rungs_at` a slice of names, and the system asks none.** A listing with no `limit` asks for every name in one call. A paged listing seeks the snapshot's names after the key and asks in slices of `max(2 × limit, CATALOGUE_SLICE)` names, with `CATALOGUE_SLICE` 256, filling through hidden names until `limit + 1` visible rows are held or the names are spent. Rights are read again on every page. A failed question answers its classified refusal and no row. Reason: AGENTS.md, a read costs in proportion to what it returns; and the slice keeps a first page of ten rows from asking about ten thousand names.
14. **Who is asked is the root storage, and a storage that cannot answer shows nothing.** Where the root storage is a `SupportsRungsAt`, it is asked. Where it declares no grant verb it keeps no rights, so every caller is shown every tool, as `rights_refusal` treats a mount change (`src/vfs/mounts.py:397-417`). Where it declares a grant verb and cannot answer `rungs_at`, every enumeration and every point read beneath `/.vfs/bin` answers `vfs.unsupported`, whether or not the name is registered. Reason: the last case must not tell registered names from absent ones, and showing everything where rights exist and cannot be read would be a leak.
15. **`glob` and `grep` reach the head only when scoped to it, and `search` never does.** A `glob` or `grep` with `paths=` naming `/.vfs/bin` or a path beneath it matches the visible names, and for `grep` the manuals the caller may read, with the matcher the verb uses for a stored body. An unscoped `glob`, `grep`, `ls /` or `tree /` never enters the head, as none enters `/.vfs` today. `tree /.vfs` lists `/.vfs/bin` and the visible tools beneath it, in path order, where it lists the trash head and nothing beneath that. `search` returns no tool. Reason: a tool is listed nowhere else, so a walk of `/.vfs` shows it, while deleted rows are listed at their own paths; and a ranked search over text that is in no index would be a scan on every query.
16. **Every other verb answers at a tool's path as it does today beneath `/.vfs`.** A mutation is `vfs.invalid` by the grammar. `versions` answers `vfs.not_found`. `grant`, `revoke`, `grants` and `set_posture` go to the root storage as today. `exec` is part 5's. Reason: this part adds reads and nothing else.

## Cost

Registration is once a process. For `T` tools it compiles `T` schemas and manuals, sorts `T` names and holds them; at 10,000 manuals of 1 KiB each that is about 10 MiB. It writes no row and takes no database lock.

| Call | Multiplier | Cost |
|---|---|---|
| `read` or `stat` of one tool | per verb call | one dictionary probe and one `rungs_at` of one path: for a named caller the reads of one resolution and one posture read of four keys; none for the system |
| `ls /.vfs/bin` with no limit, `T` tools | per verb call | one `rungs_at` of `T` paths: `ceil((T + 3) / 32,668)` posture reads, which is 1 at 10,000 tools |
| A page of `limit` rows where most names are visible | per page | one `rungs_at` of `max(2 × limit, 256)` paths |
| A page where the caller is granted few tools | per page | slices until the page fills or the names end: at most `ceil(T / max(2 × limit, 256))` calls, each one posture read |
| A scoped `grep` | per verb call | one `rungs_at` of `T` paths and one pass of the matcher over the readable manuals' bytes, in memory |

At 150,000 verb calls a day, if every call read one manual the day would add 150,000 posture reads of four keys and no visit of the corpus. No statement grows with `T` beyond the budget slices. No lock is taken, nothing is written by a read, and no read waits on a writer or on a registration: a reader holds the snapshot it started with. The sparse page is the one call whose cost follows the catalogue and not the answer; it is bounded by `T`, issues one statement a slice, and is named here and not capped.

## Left as it is

- **The storage seam**: no storage is told of a tool, and no row is written.
- **The grant verbs and the rows they write** at a `/.vfs` path.
- **`ls /`, `tree /` and every unscoped pattern verb.**
- **The shell's tables of names.** This part reads them and adds two exports; it changes no name and no order of resolution. How a line finds a tool by its name is part 9's.
- **`/usr/bin:/bin`, the line's `PATH`**: part 9.
- **`search` and its index.**

## Tests

Each is written first and seen failing. Counts and states, never clocks.

Registration, `tests/test_tools.py`:

- Bare `@tool` and `@tool(name=...)` return a `Tool`; decorating calls the function zero times; the constructor's `tools=` and `add_tool` each publish; `tools()` is in name order; both file system classes agree.
- One case for each refusal of decision 2, raised at the decoration, and for each of decision 3, raised at installation and naming the tool and the parameter. A hint naming a type defined later in the module decorates and installs.
- The name table: each of a bash builtin, a reserved word, a library program, a host program, `trav`, and `curl` is refused with `ValueError` naming the clash; the names tried are read from the tables themselves, so a builtin added later is covered; `git` is accepted.
- A batch with a duplicate publishes none of it; two threads that each add one tool leave both; `remove_tool` of an absent name raises; a removed name registers again; two file systems are independent.
- `add_tool` of a non-`Tool`, a LangChain-shaped object included, raises `TypeError`.

The manual, `tests/test_tools.py`:

- The manual of the outcome's function is byte for byte the text of decision 8. A function with no docstring starts at `Arguments:`. A docstring of two paragraphs is kept whole. An `Annotated` description is the row's last column. A `bytes` argument's schema is the base64 string. A function with no return annotation has no output block.
- The schema of the probe's seven-argument function: order, required names, and each property.

The served head, `tests/base/test_tools.py`:

- With no tool registered, `ls /.vfs` at the root answers `/.vfs/bin` and `/.vfs/trash`, `ls /.vfs/bin` answers no row and no error, and `ls /data/.vfs` answers `/data/.vfs/trash` alone. The pin of part 2 in `tests/base/test_mounts.py` gains `bin`.
- One test for the table of decision 10: three tools at `none`, `list` and `read` for one caller, through `stat`, `ls`, `tree`, `read`, a scoped `glob` and a scoped `grep`, whole and at `limit=1`.
- The leak test of decision 11: two file systems that differ by one tool the caller cannot list. For every verb of decision 9, at a point and over the head, whole and paged: equal rows, errors, next keys, and equal counts of statements on the root storage. The same with the rights question made to fail.
- A caller with no name beneath a posture of `none`: `vfs.unauthenticated` for a registered name and for an absent one.
- The mode: `stat` with `can_read`, `can_write` and `executable` asked, at `read` and at `contribute`.
- A row stored through the seam at `/.vfs/bin/x` is not listed and not read.
- No read calls a function: a spy on every registered function counts zero across the file.
- A write, an edit, a delete and a `mkdir` at `/.vfs/bin/x` are `vfs.invalid`; `set_posture` and `grant` there succeed and change the next listing.
- A root storage that declares no grant verb shows every tool; a double that declares `grant` and has no `rungs_at` answers `vfs.unsupported` for a registered name and an absent one alike.

The count, `tests/shell/test_engines.py` or beside it, on SQLite and marked for Postgres, marked `slow`: 10,000 tools on a fresh root. An unlimited `ls /.vfs/bin` makes one `rungs_at` and one posture read. A drain at `limit=50` equals the oracle's visible names. With one tool in a hundred granted, a page of 50 makes the number of calls decision 13 gives and no more.

The gates: `scripts/ci.sh`; `cargo test -p vfs-core` and the reinstall, for the two exports; `scripts/docs.sh check`, because `tool`, `Tool` and three methods are new public names.

## Scope

In: a new `src/vfs/tools.py` (the decorator, the descriptor, the schema and the manual); a new `src/vfs/catalogue.py` (the snapshot and the reads of the head); `src/vfs/__init__.py`; `src/vfs/base.py` and `src/vfs/sync.py` (the constructor argument, three methods, and the selection of the head on the read path, which delegates); `src/vfs/listing.py` (the head's row in a listing of the root's `/.vfs`); `crates/vfs-core/src/python.rs` (two exports); and the test files named.

Out, and where each goes:

- Calling a tool, `ToolError`, `--help` and the budgets of a call: part 5.
- Binding words to the schema, the `Usage:` line a manual gains, `stdin=`: part 6.
- The context parameter, which is left out of the schema: part 7.
- Finding a tool by its bare name in a line: part 9.
- `/.vfs/mcp` and `/.vfs/skills`: parts 11 and 14.
- `approval=` and `version=`: the second part of spec 3.
- Ranked search over tools: after 0.1.0, by the plan's choice 6.
- A tool registered for one session or one caller only. A tool is the file system's, and who may see it is a grant.

## What the docs must say

- A how-to page, "Give an agent a tool", under `documentation/how-to/`: register a function, close the directory with one posture, open a tool with one grant, and read the manual; it says to leave the arguments out of the docstring, since the manual lists them.
- The Python reference gains `tool`, `Tool`, `add_tool`, `remove_tool` and `tools`, from their docstrings.
- `documentation/reference/shell.md`, the table of modes: what `x` means on a tool.
- The glossary, `documentation/reference/glossary.json`, gains "tool" and "manual"; it holds neither today.
- `README.md:134-135`, the namespace block, gains the line `/.vfs/bin/word_count` "a tool the host registered: its manual, and what `exec` runs".
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` already shows `@tool`, `@tool(approval=True)` and `fs.add_tool` (`:371-391`, `:437-445`), ahead of the build. Its registration lines hold as written under this part; its statement that a tool is an `async` function is widened to either kind.

## Earlier decisions this reverses

- **The host-tool spec's decision 1**: the adapter shape, the schema-only form, the refusal of a plain function, and the keywords `description=`, `schema=` and `capabilities=`, by rulings 62, 67 and 68 and decisions 1, 2 and 4.
- **Its decision 2's occupancy by a shipped program's manual**, by ruling 53: `/.vfs/bin` holds no builtin, and the tables are read directly.
- **Its decision 3**: the first line as the description, the trust line, and `--help` served here, by ruling 67 and decision 8; `--help` is part 5's.
- **Its decision 5's rung**: a manual at `read` stands, and a call at `read` is reversed by ruling 52 in part 5.
- **Its decision 14's `TOOL_CATALOGUE_BYTES` and `SCHEMA_BYTES`**, by decision 7.
- **The views spec's decision 3**: shipped entries in the catalogue. The catalogue holds tools alone.
- **The views spec's decision 4**, in two places: "an unserved, absent head gives `vfs.not_found`", by decision 9, and a shipped manual readable by every caller, which has no subject left.
- **The shell reference's meaning of `x`**, for a tool alone, by decision 12.

## Not checked

- Nothing was built and no test was run.
- That Pydantic publishes a `bytes` argument as a base64 string was not run. Run, the default is `format: binary`; decision 4 needs the model's `val_json_bytes` setting and a schema keyword, and neither was tried.
- The hint that fails on Python 3.14 at decoration was read from the host-tool spec's ruling and not run again; the probe ran on 3.13.
- Which function the catalogue's `grep` calls to match a manual was not found by name; `src/vfs/native.py` exports no line matcher, and the database storage's own matching was not read.
- How the router's read path selects a path before the mount table is asked was read in `src/vfs/base.py` and `src/vfs/listing.py` only as far as the listing of roads above a mount; the change was not drafted.
- The counts in the cost table follow part 3's count, which is itself not measured.
- Whether the docs site's glossary lint accepts "tool" and "manual" as new terms was not run.
- No spec review was run on this part.

## Choices to confirm

1. **What a manual holds beyond the docstring and the argument rows.** The side taken: the input schema and, where there is one, the output schema, as compact JSON (decision 8). The other side is the docstring and the rows alone, which is shorter for an agent to read and leaves a caller that sends an object to learn the schema elsewhere.
2. **What `x` shows on a tool.** The side taken: `x` where the caller holds `contribute` (decision 12). The other sides: `x` on every tool, as on a file that carries the bit, or never.
3. **Whether a name that only carries a hint may be registered.** The side taken: it may (decision 5). The other side refuses all 80, which keeps a host from naming a tool `git` or `python3`.
4. **Whether a registration is bounded in bytes.** The side taken: it is not (decision 7).
5. **Whether `tree /.vfs` walks into `/.vfs/bin`.** The side taken: it does (decision 15). The other side lists the head as one bare row, as part 2 lists the trash head.

## One line

A host registers a function with `@tool`, and it becomes a path, `/.vfs/bin/<name>`, that no storage holds a row for: the router lists its name to a caller who holds `list` and serves its manual to one who holds `read`, from one rights question a page, and answers everyone else as if it were not there.
