# A function a host registers is a name and a manual in `/bin`, shown by the caller's rung

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-4-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again, and nothing is built. It is part 4 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from decisions 1, 2, 3 and 14 of [the host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) with its ten rulings of 2026-12-06, and from decisions 2, 3, 4 and 6 of [the views spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md); both were last checked at `27f3d24d`. Every claim about the tree below is read on `dev` at `c279eb26`, and every result quoted from a run is from [the probe](probes/part_4_the_names_a_line_holds_and_the_schema_of_a_signature.py), whose [output](probes/part_4_output.md) is beside it, or from [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md), or from [the probe written for the review](probes/part_4_review_the_bytes_of_a_schema_and_the_names_a_model_drops.py) and [its output](probes/part_4_review_output.md). Nothing in this part runs a tool: that is part 5.

## The outcome wanted

A host writes a function, marks it `@tool`, and adds it to a file system by a call:

```python
@tool
def word_count(text: str, unique: bool = False) -> int:
    """Count the words of a text."""
    ...

fs = AsyncVirtualFileSystem()
fs.add_tool(word_count)
```

Marking the function lists nothing: `@tool` returns a descriptor, and no file system shows the tool until `add_tool` names it. After the call, `ls /bin` lists `word_count` to a caller who holds `list` there, and `cat /bin/word_count` prints its manual to one who holds `read`: the docstring as written, a row for each argument, and the schema. A caller who holds neither is answered exactly as if no such tool were registered. No read of any kind calls the function. A listing of 10,000 tools costs the root storage one rights question.

## Builds on

- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, a draft of this work and not built, written again on 2026-12-15 to the ruling on the root's layout: `/bin` is one of the seven names the root keeps and a view the router answers, and its decision 3 leaves what the view lists to this part. Relied on: its decisions 3, 5, 8, 10, 11 and 12. This part's text was written when a tool's address was `/.vfs/bin/<name>`; every address in it was changed to the ruling's on the same day, and the changed text has not been reviewed.
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, a draft of this work and not built: `rungs_at`, the highest rung a caller holds at each of many paths, from one read of rights. Relied on: its decisions 1, 2, 4, 7 and 12. The order is part 2, part 3, then this part.
- **The grant verbs at a `/.vfs` path**, on `dev`: a posture and a grant at `/.vfs/bin` and at a tool's path beneath it are rows of the root storage and decide what `holds` answers there, run by the plan's probe. Part 2's decision 5 keeps that address for the seam: a grant verb a caller sends at `/bin/publish` stores its row at `/.vfs/bin/publish`.
- **The refusal of a write beneath `/.vfs`**, on `dev`: `vfs.invalid` at the path named, before any storage is called (`src/vfs/paths.py:909-935`).
- **A registry held as one snapshot behind a lock**, on `dev`: `add_policy`, `remove_policy` and `policies()` are plain methods of both file system classes, and a change swaps one immutable set under `_policy_lock` (`src/vfs/base.py:846-867`, `src/vfs/sync.py:306-314`).
- **Pydantic**, a core dependency (`pyproject.toml:36`), 2.14.0 installed.
- **Rulings 52, 53, 58, 62, 64, 67, 68 and 70** of 2026-12-06, in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md).

## Terms

- **Tool.** A Python function a host registers with a file system. It runs in the host's process.
- **Descriptor.** The frozen value `@tool` returns: the function and what was said about it. It is a `Tool`.
- **Catalogue.** The tools one file system holds, as one immutable snapshot: a mapping from name to compiled entry and the names in path order.
- **Manual.** The UTF-8 text a tool's path reads as. It is built once, when the tool is installed.
- **Served head.** A view of part 2: one of the root's reserved names that the router answers itself, from memory, before any storage is asked.
- **Rung.** One of `none`, `list`, `read`, `add`, `contribute`, `read_write`, lowest first.

## What the code does today

- **Nothing is registered and nothing is served.** `tool`, `Tool`, `add_tool` and `remove_tool` are absent from `src/`, and `/.vfs/bin` answers `vfs.not_found` to `ls` and `stat` (the plan's probe), as `/bin` does to `stat` (part 2's layout probe).
- **A tool's path already has rights.** A posture of `read` at `/.vfs/bin` and a grant of `contribute` at `/.vfs/bin/publish` gave three callers the rungs those rows state, at a path that holds no row (the plan's probe). That path is the seam address of `/bin/publish`, by part 2's decision 5.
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

1. **`tool` and `Tool` are exported from `vfs`, and `@tool` returns a frozen descriptor.** `@tool` bare and `@tool(name=...)` are accepted. The default name is the function's own. The descriptor holds the function and the name, and decorating calls nothing. A `Tool` is callable and calls the function with the arguments given, so a host's own code and tests call it as before. `add_tool` takes a `Tool` and nothing else; another framework's tool object is refused with `TypeError`. Reason: ruling 68, and a host wraps another framework's tool in a function of its own. The keyword `deadline=` is added to `tool` by part 5 and `stdin=` by part 6, and `approval=` and `version=` by the second part of spec 3; each is additive. The source's `mime_type=` is not carried, by part 5's decision 20.
2. **A plain function and an `async` function are both accepted, and what is refused is refused when it is decorated.** A callable object is accepted through `tool(name=...)(obj)`: its signature, hints and docstring are those of its type's `__call__` without `self`, `name=` is required since it has no name of its own, and an object whose `__call__` is `async def` is an `async` tool. A `functools.partial` is refused with `TypeError`; a host wraps it in a function. `TypeError` is raised for an async generator, a generator, a positional-only parameter, `*args`, `**kwargs`, a parameter with no annotation, and a parameter whose name begins with an underscore or with `model_`. Run: `create_model` drops a field named `_private` or `model_config` with no error, so such a parameter would be missing from the schema; a parameter named `schema`, `json`, `copy` or `validate` is kept and checked, and the warning Pydantic gives for each is silenced where the model is made. `ValueError` is raised for a name outside the grammar of decision 5. Reason: ruling 62 accepts a plain `def`; and each of these is visible in the signature without resolving a hint, so the error is raised on the line that made it.
3. **Hints are resolved and the schema is compiled when the tool is installed, not when it is decorated.** `add_tool` resolves every parameter's hint once, with `typing.get_type_hints(function, include_extras=True)`. A hint that cannot be resolved, or a type Pydantic can build no schema for, raises `TypeError` naming the tool and the parameter; the raw annotation's text is never used in its place. `get_type_hints` fails whole and names no parameter (run), so on a failure each parameter's annotation is resolved alone, in declaration order, and the error names the first that fails. The return annotation is resolved alone: one that cannot be resolved raises `TypeError` naming the tool and "the return annotation", and one that resolves to a type Pydantic cannot express gives no output schema. Reason: the host-tool spec's rulings found that on Python 3.14 a decorator that resolves hints fails on a type defined later in the module, and that one unresolvable hint hides every other.
4. **The schema is the signature's, built by Pydantic, and nothing else may be given.** One model is made from the parameters in declaration order, with `extra="forbid"`. A parameter with no default is required; an optional type permits `null` and does not make omission lawful. A `bytes` parameter is published as `{"type": "string", "contentEncoding": "base64"}`: the form is made by a subclass of `GenerateJsonSchema` whose `bytes_schema` returns the pair, and the model sets `val_json_bytes="base64"`. Run on Pydantic 2.14.0: no configuration alone publishes it, and with both a base64 string is accepted as the bytes. The return annotation gives an output schema where Pydantic can express it, and none otherwise. Reason: rulings 67 and 68 take the arguments from the function's definition and remove the schema-only form with its `jsonschema` dependency. The source's `schema=` and `description=` keywords are not carried.
5. **A name is one ASCII command word, and a name a line already runs is refused.** A name matches `[A-Za-z_][A-Za-z0-9_-]*` and is at most `MAX_SEGMENT_LENGTH` bytes, 255. It is case-sensitive. Registration raises `ValueError`, naming the clash, for a name that is another registered tool, a builtin of bash, a reserved word, a program of the library, a program of the host, a short spelling, or a program refused by name. The check reads the tables the shell itself reads: the extension gains two exports, `SHELL_BUILTINS` and `SHELL_KEYWORDS`, from the crate's own tables. A name that only carries a hint, such as `git`, may be registered. `bash`, `sh` and `jq` are in no table on `dev` and may be registered until the part that makes each a command word lands; that part adds the name to a table this check reads. Reason: ruling 70; a tool that took a builtin's name would change what a typed command runs without a word. A hinted name runs nothing today, so a tool there changes a refusal into a tool the host chose; and a later release that makes such a name a builtin stops that host's start loudly, as the ruling says.
6. **A tool reaches a file system by one call, `add_tool(tool)`, and by no other way.** Ruled 2026-12-15: a tool is added by an explicit method call, nothing registers one in the background, and the constructor takes no keyword for tools. Both file system classes have `add_tool(tool)`, `remove_tool(name)` and `tools()`. No decorator, no import of a module and no constructor argument makes a tool appear at `/bin`: `@tool` publishes nothing (decision 1), and a `Tool` that no `add_tool` named is listed by no file system. The ruling is of a host's own tool: what vfs ships, the shell's words and wasiverse's programs, is in `/bin` with no call, by the ninth ruling of that day and [part 19](part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md), which also has `remove_tool` refuse a shipped name. The three are plain methods beside `add_policy`, they take no authority, and a session has none of them. `add_tool` takes one tool, and the checks of decisions 3 and 5 run before anything is published, so a call that raises leaves the catalogue as it was. A name already registered is refused with `ValueError`, the same `Tool` object included. `tools()` returns the registered descriptors in name order. The catalogue is one immutable snapshot swapped under a lock, as the policy set is. `remove_tool` of a name not registered raises `ValueError`. A removed name may be registered again. A closed file system raises `ValueError` from `add_tool` and `remove_tool`, as `locate` does. Two file systems that register one name are independent. Adding `T` tools copies the snapshot `T` times, about `T²/2` entries in all, once at a process's start: 50,000,000 at 10,000 tools, and a loop of 10,000 copy-and-add swaps of a plain dict ran in 0.17 s on 2026-12-15, a laptop's figure and no test's. Reason: registration is a host's act on its own process, like adding a policy; a host that reads its own start-up code finds each tool named on a line of it; a connected server already arrives by `add_mcp` alone (part 11's decision 2), so the two views are filled the same way; and a reader that holds a snapshot never sees half a change. The name `add_tool` was kept over `install_tool` and `bind_tool`: the file system's own methods are `add_mount`, `add_policy` and `add_member` (`src/vfs/base.py:446`, `:846`, `:2596`), `install_extensions` already means a storage's database extensions (`src/vfs/base.py:646`), and part 6 uses "bound" for the words of a call.
7. **No cap is declared on the number of tools, on a schema or on a manual.** Reason: a registered function is the host's own code in the host's own process, and its manual is the host's own docstring; AGENTS.md, "Never design toward a hard scale cap". The source's `TOOL_CATALOGUE_BYTES` and its use of `SCHEMA_BYTES` are not carried. A connected server's text is another matter and is bounded in part 11.

### The manual

8. **A tool's manual is its docstring as written, then one row for each argument, then the schema.** It is built once at installation, as UTF-8 that ends with one newline, in this order:

    ```
    Count the words of a text.

    Arguments:
      text    string   required
      unique  boolean  default false

    Input schema:
    {"additionalProperties":false,"properties":{"text":{"type":"string"},"unique":{"default":false,"type":"boolean"}},"required":["text"],"type":"object"}

    Output schema:
    {"type":"integer"}
    ```

    These are the exact bytes for `def word_count(text: str, unique: bool = False) -> int`, and the two schema lines are run. The docstring is passed through `inspect.cleandoc` and is otherwise unchanged; a function with none contributes no first block. Five rules fix the rest.

    - **A row** holds the argument's name, its type word, then `required` or `default` and the default as compact JSON, then the words of `Annotated[..., Field(description=...)]` where the author gave any. A row is indented two spaces. Columns are separated by two spaces. The first two columns are padded with spaces to their widest cell in this manual, the third is not padded, and no line ends with a space. Rows are in the order of the signature.
    - **The type word** is the property's `type` where that is one string. Where the property is an `anyOf` whose every member has one string `type`, it is those types joined by `|` in order, as `integer|null`. Otherwise it is `json`.
    - **A schema** is Pydantic's, printed as compact JSON with sorted keys on one line, so its properties are in alphabetical order while `required` keeps the order of the signature. No title Pydantic generates is printed: the generator's `field_title_should_be_set` answers no and the object's own `title` is removed, and a title the author gave with `Field(title=...)` is kept (run).
    - **A default** is printed as Pydantic writes it into the schema: a path as its string, a tuple as an array (run). A default Pydantic cannot write as JSON raises `TypeError` at installation, naming the tool and the parameter; run, Pydantic alone leaves such a default out with a warning.
    - **The output block** is left out when there is no output schema.

    No `Args:` section is read and no docstring is parsed. The format is this decision's, and a change to it changes the identity of every registration; the second part of spec 3, which makes the identity, takes that as a fact of its own design. Reason: ruling 67 for the docstring and the rows; the schemas are added by choice 1, on the host-tool spec's note that a registration's identity covers "the name, the description, each argument's row and the schemas". The source's trust line and its `capabilities=` keyword are not carried: they declared network access that nothing enforced.

### The served head

9. **The router serves `/bin` at the global root, from the catalogue, ahead of any stored row of that address.** A path equal to or beneath `/bin` is answered by the catalogue for `stat`, `ls`, `tree`, `read`, and a `glob` or `grep` scoped to it. The selection is made after the path is resolved, in each of the three routes a read takes (`_route_single`, `_dispatch_grouped_paths` and `_route_fanout`, `src/vfs/base.py:2818`, `:2900`, `:3019`). In a batch the catalogue's paths are one group, merged as a mount's group is; run by the review, a batch is answered grouped by the mount that answers and not in the caller's order. A read of the head is admitted as a read at that path of the root mount is: the closed check, the path grammar, the root mount's capabilities and masks, the cursor's check of its key, the hop budget and every matching policy run first, on a plan slot that names the root mount and the path the caller sent. The catalogue answers only a call those admit, and a refusal of any of them is the same whether or not the name is registered. So a root that masks `grep` serves no `grep` of the head, and a policy that denies a read step is shown the read of a manual. `ls /` lists `/bin` as one of the four bare rows of part 2's decision 10, shown to the system and to every named caller, whether or not a tool is registered. Inside a mount the name is ordinary: `/data/bin` is whatever that storage holds there. No mount, no storage object and no closeable resource is made for the head, and `mounts()` does not list it. Reason: a tool belongs to a file system and not to a storage; and a head that is always there means `ls /bin` never answers an error on a file system with no tools. A row the root storage holds at or beneath `/bin` is not shown by any verb: a view the router owns cannot share its names with rows nobody can write through a face. Part 2's decision 12 reports such a row once, and its decision 4 keeps every face out of the seam address `/.vfs/bin`. In `tree /` and in every pattern verb that names no scope such rows are left out before the page is cut, by the cursor's `covering` rule (`src/vfs/cursor.py:109-156`), which skips a covered region as it skips a mount's; so a page is never short for them and a key never lands on one.
10. **A tool's row is decided by the caller's rung at the tool's path, and the rung is proven before any part of an answer is made.** The rung is read from the root storage by `rungs_at`.

    | The caller's rung at `/bin/<name>` | `stat`, `ls`, `tree`, `glob` | `read` | scoped `grep` |
    |---|---|---|---|
    | `none` | no row; a point read answers `vfs.not_found` at the path | `vfs.not_found` | never matched |
    | `list` | a bare row: `path`, and `kind` `file` | `vfs.permission_denied` | never matched |
    | `read` or above | the manual's row: `kind` `file`, `source` `text`, `mime_type` `text/plain`, `size_bytes`, and `content` where the projection asks | the manual | matched |

    Filtering comes first: before a pattern is matched, a row counted, an answer clipped or a next key made. A row carries no `version`, no `vid`, no time, no `owner_id`, no `entry_id`, no `content_hash` and no `render_status`, since nothing is stored. A manual's row carries `executable` under the default projection and where `columns` names it, by decision 12. At `list` the row carries `can_read` and `can_write` as `False` where `columns` names them, as a stored bare row does. `ls`, `tree`, a scoped `glob` and a scoped `grep` of a tool's own path answer the tool's one row by the table, as each answers a stored file, and `read /bin` answers `vfs.wrong_kind`. A path more than one name beneath the head is judged at its first name beneath the head: the rung is asked at `/bin/<name>`. Where that name is registered and the caller holds `list` or above, every read verb answers `vfs.wrong_kind` at `/bin/<name>`, as beneath a stored file; otherwise the answer is the one decision 11 gives for `/bin/<name>`, at that path. Reason: rulings 52 and 58, with `list` for the name and `read` for the manual; and a filter applied after counting would leak the count.
11. **A name the caller may not list is answered exactly as a name that is not registered.** For every verb of decision 9, the rows, the errors, their kinds, paths and words and the next key are the same on a file system that holds a tool the caller cannot list as on one that does not hold it. The number of statements is the same for a point read, and for a listing whose names fall in one question of decision 13; across a boundary of that decision a hidden name can add a question, which a statement count shows and no answer does. For a point read the rung is asked of the root storage at the first name beneath the head even when no tool has that name. A caller with no name who holds less than the rung the verb needs is answered `vfs.unauthenticated`, registered or not, as at a stored path: run by the review under a posture of `list`, a caller with no name who reads a stored file or an absent name is answered `vfs.unauthenticated`, and `stat` of the absent name answers `vfs.not_found`. So in the table of decision 10 a caller with no name reads `vfs.unauthenticated` wherever a named caller reads `vfs.permission_denied`, and at `none` for every verb. The head itself is judged for a caller with no name by the same question: the listing asks `/bin` beside its names, and below `list` there the caller is answered `vfs.unauthenticated`. A named caller and the system are shown the head whatever they hold. Reason: a refusal that differs by registration tells a caller what the host installed.
12. **What a mode shows for a tool follows what the caller may do.** `can_read` is true at `read` or above. `can_write` is false for every caller. `executable` is true where the caller holds `contribute`, which is the rung a call needs, and false below it; so `ls -l` shows `-r-xr-xr-x` for a tool the caller may call and `-r--r--r--` for one it may only read. Reason: the shell reference shows a mode "from what the caller may do at the moment of asking, never from stored bits"; a tool has no stored bit, and an `x` on a tool the caller will be refused would say the opposite of the truth. This is choice 2.
13. **The rights question is one `rungs_at` a slice of names, and the system asks none.** A listing with no `limit` asks for every name in one call. A paged listing seeks the snapshot's names after the key and asks first for `max(2 × limit, CATALOGUE_SLICE)` names, with `CATALOGUE_SLICE` 256. Where that question leaves fewer than `limit + 1` visible rows and names remain, a second question asks for every name left. A page is therefore at most two questions, and each question is a whole `rungs_at`: a read session, the reads of the caller's resolution and one posture read a budget slice. The two questions are two read sessions, so a rights change committed between them shows in the names the second asks about. An empty catalogue asks its one question for a caller with no name and none for any other. Rights are read again on every page. A failed question answers its classified refusal and no row. Reason: AGENTS.md, a read costs in proportion to what it returns; and the slice keeps a first page of ten rows from asking about ten thousand names.
14. **Who is asked is the root storage, and a storage that cannot answer shows nothing.** Where the root storage is a `SupportsRungsAt`, it is asked. Where it declares no grant verb it keeps no rights, so every caller is shown every tool, as `rights_refusal` treats a mount change (`src/vfs/mounts.py:397-417`). Where it declares a grant verb and cannot answer `rungs_at`, every enumeration and every point read beneath `/bin` answers `vfs.unsupported`, whether or not the name is registered. The shared test double `RecorderStorage` declares the grant verbs and answers `holds` (`tests/support/base_doubles.py:234`), and it is the root of the kernel's own tests; it gains a `rungs_at` that answers `read_write` at every path asked, so those tests see every tool. Reason: the last case must not tell registered names from absent ones, and showing everything where rights exist and cannot be read would be a leak.
15. **`glob` and `grep` reach the head only when scoped to it, and `search` ranks a tool by part 15.** A `glob` or `grep` with `paths=` naming `/bin` or a path beneath it matches the visible names, and for `grep` the manuals the caller may read, with the matcher the database storage uses for a stored body: `compile_verifier` and `match_texts` of `src/vfs/pattern_matching/grep.py` (`:162`, `:210`). The head has no index, so a pattern with no indexable literal is matched and not refused, as a storage with no index matches it; `allow_scan` changes nothing there. Where a `grep` reads `MEASURE_OFFLOAD_ITEMS` manuals or more, the pass runs in one hop off the event loop, as the storage verifies off the loop. An unscoped `glob` or `grep` never enters the head, by part 2's decision 11. `ls /` and `tree /` list `/bin` as one bare row and nothing beneath it, by part 2's decision 10, and `tree /bin` walks it. `search` ranks a tool's manual beside a file, with a scope or without one, by part 15 and the ruling of 2026-12-15 on ranked search; this decision said "`search` returns no tool" before that ruling. Reason: a walk of a corpus that returned every tool would bury the files it was asked for, so a tool is found by naming `/bin` or by `search`.
16. **Every other verb answers at a tool's path as the grammar of part 2 has it.** A mutation is `vfs.invalid` by the grammar (part 2's decision 8). The edge verbs are not that grammar's: `mkedge`, `rmedge` and `traverse` at a tool's path are part 16's, which admits them, where this decision refused them before the ruling of 2026-12-15 on edges. `versions` answers `vfs.not_found` at the tool's path and not at `/bin`. `read` of a manual serves `range=` over the manual's bytes, answers `vfs.not_found` at the tool's path for `version=`, and ignores `verify`, since nothing is hashed; `columns` naming `data` delivers nothing. `locate` of a tool's path names the root mount, and with `exists=True` it answers as the storage does, absent. `grant`, `revoke`, `grants` and `set_posture` go to the root storage as today, at the seam address and reporting the face address, by part 2's decision 5. `exec` is part 5's. Reason: this part adds reads and nothing else.

## Cost

Registration is once a process. For `T` tools it compiles `T` schemas and manuals, sorts `T` names and holds them; at 10,000 manuals of 1 KiB each that is about 10 MiB. It writes no row and takes no database lock.

| Call | Multiplier | Cost |
|---|---|---|
| `read` or `stat` of one tool | per verb call | one dictionary probe and one `rungs_at` of one path: for a named caller the reads of one resolution and one posture read of four keys; none for the system |
| `ls /bin` with no limit, `T` tools | per verb call | one `rungs_at` of `T` paths: `ceil((T + 3) / 32,668)` posture reads, which is 1 at 10,000 tools |
| A page of `limit` rows where most names are visible | per page | one `rungs_at` of `max(2 × limit, 256)` paths |
| A page where the caller is granted few tools | per page | two `rungs_at` at most: the first of `max(2 × limit, 256)` paths, the second of every name left, each a read session, the resolution's reads and `ceil(K / 32,668)` posture reads |
| A scoped `grep` | per verb call | one `rungs_at` of `T` paths and one pass of the matcher over the readable manuals' bytes, in memory; the cost follows the readable manuals and not the answer, and the pass leaves the loop at `MEASURE_OFFLOAD_ITEMS` manuals |
| `tree /bin` on the root | per verb call | one `rungs_at` of `T` paths; `tree /` adds one constant row and asks nothing of the catalogue |

At 150,000 verb calls a day, if every call read one manual the day would add 150,000 posture reads of four keys and, for a named caller, the two reads of each call's resolution, and no visit of the corpus. No statement grows with `T` beyond the budget slices. No lock is taken, nothing is written by a read, and no read waits on a writer or on a registration: a reader holds the snapshot it started with. The sparse page and the scoped `grep` are the two calls whose cost follows the catalogue and not the answer. The sparse page is bounded at two questions; the number of budget slices in the second follows `T`, which a statement count shows and no answer does. Neither is capped.

## Left as it is

- **The storage seam**: no storage is told of a tool, and no row is written.
- **The grant verbs and the rows they write** at a `/.vfs` path of the root storage, which part 2's decision 5 makes the seam address of a tool.
- **`ls /`, `tree /` and every unscoped pattern verb.**
- **The shell's tables of names.** This part reads them and adds two exports; it changes no name and no order of resolution. How a line finds a tool by its name is part 9's.
- **`/usr/bin:/bin`, the line's `PATH`**: part 9.
- **`search` and its index**, by this part. Part 15 adds the catalogue as one more answerer of the merge and changes no storage's index.

## Tests

Each is written first and seen failing. Counts and states, never clocks.

Registration, `tests/test_tools.py`:

- Bare `@tool` and `@tool(name=...)` return a `Tool`; decorating calls the function zero times; a `Tool` that was decorated and never added is listed by no file system and `ls /bin` answers no row; `add_tool` publishes it; the constructor refuses `tools=` with `TypeError`, as it refuses any keyword it does not take; `tools()` is in name order; both file system classes agree.
- One case for each refusal of decision 2, raised at the decoration, and for each of decision 3, raised at installation and naming the tool and the parameter. A hint naming a type defined later in the module decorates and installs.
- The name table: each of a bash builtin, a reserved word, a library program, a host program, `trav`, and `curl` is refused with `ValueError` naming the clash; the names tried are read from the tables themselves, so a builtin added later is covered; `git` is accepted.
- An `add_tool` that raises, for a name already registered, the same object added twice, or a hint that cannot be resolved, leaves `tools()` as it was; two threads that each add one tool leave both; `remove_tool` of an absent name raises; a removed name registers again; two file systems are independent. A closed file system raises `ValueError` from `add_tool` and `remove_tool`. A session and a blocking session have none of `add_tool`, `remove_tool` and `tools`.
- Every parameter of a signature is a property of its schema, for a signature that holds `schema`, `json`, `copy` and `validate`, and no warning is raised. A parameter named `_private`, `model_config` or `model_fields` is refused at the decoration. A callable object with `name=` installs and its schema is its `__call__`'s; one without `name=` and a `functools.partial` are refused. Of two unresolved hints the error names the first; an unresolved return annotation is named as such. A default of `object()` is refused at installation. A `Tool` called directly returns what the function returns.
- `add_tool` of a non-`Tool`, a LangChain-shaped object included, raises `TypeError`.

The manual, `tests/test_tools.py`:

- The manual of the outcome's function is byte for byte the text of decision 8. A row of an optional integer reads `integer|null`, of a model `json`. Three arguments of unequal name lengths align by decision 8's padding and no line ends with a space. An author's `Field(title=...)` is in the schema and no generated title is. A default of a path prints its string. A function with no docstring starts at `Arguments:`. A docstring of two paragraphs is kept whole. An `Annotated` description is the row's last column. A `bytes` argument's schema is the base64 string. A function with no return annotation has no output block.
- The schema of the probe's seven-argument function: order, required names, and each property.

The served head, `tests/base/test_tools.py`:

- With no tool registered, `ls /` at the root lists `/bin` among part 2's four rows, `ls /bin` answers no row and no error (and, once part 19 lands, the shell's words and no other row), and `ls /data/bin` answers what the storage at `/data` holds there. The pin of part 2 in `tests/base/test_mounts.py` already names `bin`.
- One test for the table of decision 10: three tools at `none`, `list` and `read` for one caller, through `stat`, `ls`, `tree`, `read`, a scoped `glob` and a scoped `grep`, whole and at `limit=1`; and `ls`, `tree`, a scoped `glob` and a scoped `grep` of each tool's own path. `read /bin` answers `vfs.wrong_kind`. No row holds a truthy rung of `none`: the tool at `none` is in no answer.
- The leak test of decision 11: two file systems that differ by one tool the caller cannot list. For every verb of decision 9, at a point, at `/bin/<name>/x` and `/bin/<name>/x/y`, and over the head, whole and paged: equal rows, errors and next keys. For the point reads, and for a listing of fewer than `CATALOGUE_SLICE` names, equal counts of statements on the root storage. The same with the rights question made to fail. For a caller who holds `list` at the name, each read verb at `/bin/<name>/x` answers `vfs.wrong_kind` at `/bin/<name>`.
- Admission: a policy that denies every read step denies `read`, `stat` and `ls` at the head and beneath it, for a registered name and an absent one alike, and is shown the path the caller sent; a root that masks `grep` answers a scoped `grep` of the head as it answers one of `/docs`; a key from another listing is refused at the head as at a stored directory.
- A caller with no name: beneath a posture of `none`, `stat`, `read` and `ls` answer `vfs.unauthenticated` for a registered name, an absent one and the head; beneath a posture of `list`, `stat` and `ls` answer rows, `read` answers `vfs.unauthenticated` for a registered name and an absent one, and `stat` of the absent name answers `vfs.not_found`.
- A batch `stat` and a batch `read` that mix a stored path, a visible tool, a hidden tool and an absent name answer each as it is answered alone, with the catalogue's paths as one group.
- With a tool registered, an unscoped `glob` and an unscoped `grep` answer no row at or beneath `/bin`, and `ls /` and `tree /` answer the one row `/bin` and none beneath it. What `search` answers is part 15's test. `mounts()` does not list the head. `versions` at a tool's path answers `vfs.not_found` at that path. `read` with `range=` answers that slice of the manual, and with `version=` answers `vfs.not_found`.
- A scoped `grep` with a pattern that has no indexable literal matches and is not refused; with `call_offloaded` spied, a `grep` over `MEASURE_OFFLOAD_ITEMS` manuals makes one hop.
- A grant made between the first page and the second shows its tool in the second.
- The mode: `stat` with `can_read`, `can_write` and `executable` asked, at `read` and at `contribute`.
- A row the root storage holds at `/bin/x` is not listed and not read, and `tree /` drained at limit 1 with three such rows equals the whole listing and holds none of them.
- No read calls a function: a spy on every registered function counts zero across the file.
- A write, an edit, a delete and a `mkdir` at `/bin/x` are `vfs.invalid`; `set_posture` and `grant` there succeed and change the next listing.
- A root storage that declares no grant verb shows every tool; a double that declares `grant` and has no `rungs_at` answers `vfs.unsupported` for a registered name and an absent one alike.

The count, `tests/base/test_tools.py`, on the engine fixtures of `tests/shell/test_engines.py`, on SQLite and marked for Postgres, marked `slow`: 10,000 tools on a fresh root. An unlimited `ls /bin` makes one `rungs_at` and one posture read. A drain at `limit=50` equals the oracle's visible names. With one tool in a hundred granted, and with none granted, a page of 50 makes two `rungs_at` and no more.

The gates: `scripts/ci.sh`; `cargo test -p vfs-core` and the reinstall, for the two exports; `scripts/docs.sh check`, because `tool`, `Tool` and three methods are new public names.

## Scope

In: a new `src/vfs/tools.py` (the decorator, the descriptor, the schema and the manual); a new `src/vfs/catalogue.py` (the snapshot and the reads of the head); `src/vfs/__init__.py`; `src/vfs/base.py` and `src/vfs/sync.py` (three methods, and the selection of the head in the three read routes, which delegates); `src/vfs/cursor.py` (the key check and the `covering` rule for the head); `src/vfs/listing.py` (the head's row in a listing of the root, where part 2 has not already landed it); `crates/vfs-shell/src/machine/mod.rs` (`builtin_names` is `pub(crate)` at `:10` and becomes public), `crates/vfs-core/src/python.rs` and `src/vfs/_native.pyi` (the two names); `tests/support/base_doubles.py` (`RecorderStorage.rungs_at`); and the test files named.

The part lands as two pull requests, in this order. The first is decisions 1 to 8: registration, the manual, the name check and the two exports, with `tools.py`, the three methods, the Rust files and the registration and manual tests; it is green alone and serves no path. The second is decisions 9 to 16: the served head, with `catalogue.py`, the routes, the cursor, the listing, the double and the tests of the head and the count.

Out, and where each goes:

- Calling a tool, `ToolError`, `--help` and the budgets of a call: part 5.
- Binding words to the schema, the `Usage:` line a manual gains, `stdin=`: part 6.
- The context parameter, which is left out of the schema: part 7.
- Finding a tool by its bare name in a line: part 9.
- `/mcp`: part 11. No skills directory is served, by the ruling of 2026-12-15 that part 14 carries.
- A tool's manual in the answer of `search`: part 15. An edge that names a tool: part 16.
- `approval=` and `version=`: the second part of spec 3.
- Ranked search over tools: part 15, by the ruling of 2026-12-15 on the plan's choice 6. This line put it after 0.1.0 before that ruling.
- A tool registered for one session or one caller only. A tool is the file system's, and who may see it is a grant.

## What the docs must say

- A how-to page, "Give an agent a tool", under `documentation/how-to/`: register a function, close the directory with one posture, open a tool with one grant, and read the manual; it says to leave the arguments out of the docstring, since the manual lists them.
- The Python reference gains `tool`, `Tool`, `add_tool`, `remove_tool` and `tools`, from their docstrings.
- `documentation/reference/shell.md`, the table of modes: what `x` means on a tool.
- The glossary, `documentation/reference/glossary.json`, gains "tool" and "manual"; it holds neither today.
- `README.md:134-135`, the namespace block, gains the line `/bin/word_count` "a tool the host registered: its manual, and what `exec` runs".
- `documentation/how-to/interrupt-a-job-and-ask-a-person.md` already shows `@tool`, `@tool(approval=True)` and `fs.add_tool` (`:371-391`, `:437-445`), ahead of the build. Its `@tool` and `add_tool` lines hold; its functions declare `files: AsyncSession` (`:377`), which decision 3 refuses, and part 7 rewrites them to a context. Its statement that a tool is an `async` function is widened to either kind.

## Earlier decisions this reverses

- **The host-tool spec's decision 1**: the adapter shape, the schema-only form, the refusal of a plain function, and the keywords `description=`, `schema=` and `capabilities=`, by rulings 62, 67 and 68 and decisions 1, 2 and 4.
- **Its constructor batch**, where a constructor takes `T` tools and publishes them whole (its cost section, and its test `test_registration_compiles_once_and_publishes_a_batch_atomically`), and this part's own `tools=` keyword as first written, by the ruling of 2026-12-15 in decision 6.
- **Its decision 2's occupancy by a shipped program's manual**, by ruling 53: `/bin` holds no builtin, and the tables are read directly. The ninth ruling of 2026-12-15 reverses ruling 53, and part 19 lists each word of those tables in `/bin`; the name check still reads the tables.
- **Its decision 3**: the first line as the description, the trust line, and `--help` served here, by ruling 67 and decision 8; `--help` is part 5's.
- **Its decision 5's rung**: a manual at `read` stands, and a call at `read` is reversed by ruling 52 in part 5.
- **Its decision 14's `TOOL_CATALOGUE_BYTES` and `SCHEMA_BYTES`**, by decision 7.
- **The views spec's decision 3**: shipped entries in the catalogue. The catalogue this part builds holds tools alone, and part 19 adds the shell's words to it as a second kind of entry.
- **The views spec's decision 4**, in two places: "an unserved, absent head gives `vfs.not_found`", by decision 9, and a shipped manual readable by every caller, which had no subject left in this part and is part 19's decision 8.
- **The shell reference's meaning of `x`**, for a tool alone, by decision 12.
- **The views spec's decision 4, "preserve outer admission and policy checks" and "the directory and wrong-kind cases follow the corresponding ordinary read verbs"**, are carried, by decisions 9 and 10; they are named here because the first draft of this part neither carried nor reversed them.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-4-plan-review.md) ended "Not yet", with three findings ranked High, eight Medium and eleven Low. Each is answered in the text above, and none is left open.

- **H1, what the head answers away from a tool's own name.** Decision 10: a deeper path is judged at its first name beneath the head, a tool's own path lists as a stored file does, and `read /bin` is `vfs.wrong_kind`. The leak test holds the deeper paths.
- **H2, what admits a read before the catalogue answers.** Decision 9: every outer check a read of the root mount passes, on a plan slot that names the root mount. The admission test pins a policy, a mask and a foreign key.
- **H3, the manual's bytes.** Decision 8: the example is the exact bytes, and five rules fix the row, the type word, the schema, a default and the output block. The titles, the default and the base64 form were run.
- **M1, the equal statement count beside the slices.** Decisions 11 and 13 and Cost: equal for a point read and within one question, and the count of questions is named as a quantity that follows the catalogue.
- **M2, a caller with no name.** Decision 11: `vfs.unauthenticated` below the rung the verb needs, and the head judged by the same question. The test holds both postures.
- **M3, the order of a batch.** Decision 9: the catalogue's paths are one group, merged as a mount's. The batch test.
- **M4, the signature Pydantic is handed.** Decisions 2 and 3: underscore and `model_` names refused, a callable object by its `__call__`, a partial refused, the first unresolved parameter named, and the return annotation resolved alone. Run.
- **M5, the `glob` and `grep` of the head.** Decision 15: the matcher by name, no refusal of an unindexable pattern, no entry from a scope of `/.vfs`, and one hop at the item count. Choice 6.
- **M6, the sparse page.** Decision 13: two questions at most. Cost is corrected, and the count test pins two. Choice 7.
- **M7, seven promises with no test.** Tests names each.
- **M8, the routes, the cursor and the files.** Decision 9 and Scope: three routes, `cursor.py`, `_native.pyi` and the shell crate's `mod.rs`, the rule for a stored row in a page, and two pull requests.
- **L1 to L11.** The row's fields and `size_bytes` (decision 10); `range=`, `version=`, `verify`, `versions` and `locate` (decision 16); the exports' files (Scope); the base64 mechanism (decision 4); a callable `Tool` and a closed file system (decisions 1 and 6); the guide's example (docs); the count test's file (Tests); `bash`, `sh` and `jq` (decision 5); the state of parts 2 and 3 (Builds on); the reason of decision 8; and the day's arithmetic with a row for `tree /.vfs` (Cost).
- **The note from the review of part 3**, that the shared `RecorderStorage` would answer `vfs.unsupported` beneath the head: decision 14 and Scope give it `rungs_at`.

## Not checked

- Nothing was built and no test was run.
- The hint that fails on Python 3.14 at decoration was read from the host-tool spec's ruling and not run again; the probe ran on 3.13.
- `compile_verifier` and `match_texts` were found by name and not called on a manual.
- The three routes and the cursor's `covering` rule were read by the review and located for this text; the change was not drafted, and that `covering` can leave out a region of the root storage, where today it covers a mount, was not run.
- What a policy is shown for a batch that mixes catalogue and stored paths was not run.
- The type word of decision 8 was not run against every shape of property; the three shapes of the probe are a string, an `anyOf` of two types, and a default of a path or a tuple.
- The counts in the cost table follow part 3's count, which is itself not measured.
- Whether the docs site's glossary lint accepts "tool" and "manual" as new terms was not run.
- Decision 6 as ruled on 2026-12-15, with no constructor keyword, was written after the review and has not been reviewed.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **What a manual holds beyond the docstring and the argument rows.** The side taken: the input schema and, where there is one, the output schema, as compact JSON (decision 8). The other side is the docstring and the rows alone, which is shorter for an agent to read and leaves a caller that sends an object to learn the schema elsewhere.
2. **What `x` shows on a tool.** The side taken: `x` where the caller holds `contribute` (decision 12). The other sides: `x` on every tool, as on a file that carries the bit, or never.
3. **Whether a name that only carries a hint may be registered.** The side taken: it may (decision 5). The other side refuses all 80, which keeps a host from naming a tool `git` or `python3`.
4. **Whether a registration is bounded in bytes.** The side taken: it is not (decision 7).
5. **Whether `tree /` walks into `/bin`.** The side taken: it does not, and lists the head as one bare row (decision 15 and part 2's decision 10). Before the ruling on the root's layout the question was asked of `tree /.vfs`, and the side taken was that it walked in; a `tree` of a whole corpus is a different call, and listing every tool in each one would add a `rungs_at` of every tool to it. The other side walks in, as `find /` walks `/bin` on a Unix machine.
6. **Whether a `glob` or `grep` scoped to `/`, or to nothing, enters the head.** The side taken: it does not, and only a scope at or beneath `/bin` reaches a tool (decision 15 and part 2's decision 11). The other side enters it. `search` is not this choice's: it ranks a tool at every scope that reaches the head, by part 15.
7. **How a sparse page is bounded.** The side taken: a second question for every name left, so two questions a page (decision 13). The other side doubles the slice after each that does not fill the page, which asks about fewer names and makes up to six questions at 10,000 tools.

## One line

A host registers a function with `@tool`, and it becomes a path, `/bin/<name>`, that no storage holds a row for: the router lists its name to a caller who holds `list` and serves its manual to one who holds `read`, from one rights question a page, and answers everyone else as if it were not there.
