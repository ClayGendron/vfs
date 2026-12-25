# One checked page names every public name, and a second page says what a patch release may change

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was [reviewed](reviews/part-6-spec-review.md) twice on 2026-12-25; every finding is answered in the text, and nothing is built. It is part 6 of [the plan](plan.md), which writes out spec 10 of [the ten specs that stand between the tree and 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves criteria 1 and 4 of story K9 and criteria 1 and 5 of story R5 of [the roadmap](../../context/standards/roadmap.md), which are its only sources. It rests on parts 2 to 5, whose names it lists, and on part 7, whose workflow runs its test.

READ marks a fact read in the tree at `0b0dbfda`. EXECUTED marks a fact a probe answered. INFERRED marks reasoning. The probes are under [probes/part-6/](probes/part-6/).

## The outcome wanted

- **A host developer** opens `documentation/reference/public-surface.md` and finds every name that may be relied on, with each argument, default, result field and protocol method. Beside it, `versioning.md` says in one table what a patch release may change and what waits for 0.2.0.
- **A reviewer** of any later pull request sees a removed or renamed name as a removed line of that page. The line names the class, the method and the argument by itself.
- **A maintainer** who changes a public name and forgets the page gets a red test that prints the lines and the command that rewrites them.
- **An operator** who reads the call log by SQL finds the ten tables' columns on the same list.

```diff
-VirtualFileSystem.read(*, verify: bool = True)
+VirtualFileSystem.read(*, check: bool = True)
```

```
$ uv run python scripts/public_surface.py
documentation/reference/public-surface.md: 1 line removed, 1 line added
```

## Builds on

- **The plan's "What counts as the surface".** It fixes what is in and what is out. This part refines it in decisions 2, 8 and 9 and says so there.
- **The plan's choice 2**: "0.1.x adds and never renames, removes or changes the meaning of a name, with a breaking change allowed only at 0.2.0 and noted. The tag is the freeze." **Choice 3**: 0.1.x may not change the stored format. **Choice 14**: the ten documented tables are part of the surface.
- **[Part 4](part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md)**, specified and not built. Its decision 1 puts `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER` outside `vfs.__all__`, so they are not listed. Its decision 8 replaces `SupportsRead` and `SupportsMutation` with seven new families, which `vfs.storage.__all__` lists. Its decision 9 makes `stat`, `ls` and `read` the minimum. The generator reads what is there and names none of them.
- **Part 7**, by the plan's seam: it owns `tests/documentation/`, the page marker, `navigation.json`'s sections and the workflow job that runs page tests. This part adds one test file, two lines of navigation and one watched path.
- **[Part 11](part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md)**, specified and not built, lands after this part. Its decision 17 gives the change log a group `### Breaking`, whose bullets hold the old spelling, what to write instead and which audience meets it. Its decision 26, step 2, reads `git diff <last tag> -- documentation/reference/public-surface.md` before a release commit (READ).
- **[Part 8](part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md)**, specified and not built. It leaves `reference/python-api/index.md` linking 142 of the 179 names `vfs` exports, because the generated surface page is the list of every name.
- **`scripts/docs_export.py`, built.** It reads the package's source with Griffe, a library that parses Python and never imports it. It already draws the signatures of the reference pages, and it refuses a public signature that names a type no exported name reaches (`_check_signatures`, READ).
- **[The other half of spec 9](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md)**, specified and not built. Its part 4, decision 22, writes `documentation/reference/stored-format.md`, "the page `versioning.md` links to".

Build order: after parts 2, 3, 4, 5 and 7, and before parts 10 and 11. No part of specs 3, 7 or 9 is waited for. Whichever lands second runs the script.

## Terms

- *The surface*, *the surface page*, *a family* and *the minimum* are the plan's.
- *A line* is one line of the surface page. It states one fact and can be read without the lines around it.
- *A listed module* is one of the eight whose `__all__` the page draws.
- *A plain value* is a string, bytes, an integer, a float, a boolean, `None`, or a tuple of these.

## What the code does today

- `vfs.__all__` holds 179 names, and no test compares it with a written list. `README.md`, `python-api/index.md` and the export each show a part. The index says it lists "Every name that `import vfs` makes public" and leaves out 37 of the 179 (EXECUTED, [what the pages import](probes/part-6/what_the_pages_import_and_what_the_index_lacks_output.md)).
- The docs gate holds that every name of `vfs.__all__` is on one page. The names of `vfs.storage` that `vfs` does not export, 38 of its 72, and the seven of `vfs.mcp` are on no generated page (EXECUTED, [the draft](probes/part-6/draft_public_surface_output.md)).
- Five of the names in `vfs.__all__` are modules: `embedding`, `permissions`, `ranking`, `rendering` and `rerank` (`src/vfs/__init__.py`, READ). Each has its own `__all__`. `vfs.ranking` is `vfs.storage.ranking`.
- Five types are named by a listed signature and exported by no listed module: `vfs.mcp.budgets.WireBudgets`, `vfs.vid.VidOrAbsent`, `vfs.mcp.serve._ToolsSelection`, `vfs.mcp.serve._HTTPAuthMiddleware` and `vfs.results.execution.ExecStreams` (EXECUTED, [types with no public name](probes/part-6/which_types_have_no_public_name_and_whether_skill_can_be_exported_output.md)). The last is on `exec_streams`, one of `LINE_METHODS`, which the docs export already hides.
- `documentation/how-to/give-an-agent-skills.md:19` imports `Skill` from `vfs.skills`. It is the one import of a page that no listed module covers (EXECUTED).
- Griffe reads `vfs.mcp.serve` as the submodule of that name and not as the function (EXECUTED).
- `documentation/reference/versioning.md` does not exist. The rules for a version stand in `context/standards/release.md`, which describes the retired alphas and betas.

## The problem

A name that nobody wrote down as public is still relied on. After the tag, a renamed argument breaks a host, and today no test and no diff says that it happened: the rename is one word among the lines of a change to `sync.py`. The ten documented tables have the same gap. The page and the table are compared with each other, so a column renamed in both passes.

And a host cannot tell what it may count on. "Pre-1.0" often means that anything may change at any time. The promise of 0.1.0 is stronger, and it is written nowhere a user reads.

## Decisions

### What the page lists

### 1. The page is `documentation/reference/public-surface.md`, and `scripts/public_surface.py` writes the whole of it

The plan fixes both names. The page is committed, unlike the docs export, because its diff is what a reviewer reads. Its title is "Public Surface". No part of it is edited by hand: the prose at its head is a constant of the script.

### 2. Eight modules are listed, each by its own `__all__`

They are `vfs`, `vfs.embedding`, `vfs.mcp`, `vfs.permissions`, `vfs.ranking`, `vfs.rendering`, `vfs.rerank` and `vfs.storage`, in that order: `vfs` first and the rest by name. The plan named five when this part was written, and has named all eight since 2026-12-25. The other three are modules that `vfs.__all__` itself exports, so their names are already public by the plan's own first clause. Leaving them out would freeze the word `ranking` and nothing in it.

The heading of `vfs.ranking` is followed by one sentence: "Import it with `from vfs import ranking`." The module's own path is `vfs.storage.ranking`, so `import vfs.ranking` fails.

The eight stand in one constant of the script, `MODULES`, which maps the public name to the place in the source. A test holds that each module in `vfs.__all__` is in it.

### 3. Each line states one fact and names itself in full

The forms, each inside a `text` block with one block for each module:

| Fact | Line |
|---|---|
| A class | `class EntryRow(Row)` |
| A field | `EntryRow.version: int \| None = None` |
| A property | `Principal.is_system: bool (property)` |
| A method or function | `VirtualFileSystem.read(...) -> Rows[EntryRow]` |
| Its argument, by position or name | `VirtualFileSystem.read(path: str \| None = None)` |
| Its argument, by name alone | `VirtualFileSystem.read(*, verify: bool = True)` |
| Its argument, by position alone | `Name.method(value: str, /)` |
| A constructor's argument | `Principal(sub: str)` |
| A coroutine, a class method, a static method | the method's line, with `async `, `classmethod ` or `staticmethod ` before it |
| An overload | `Rows.__getitem__(index: slice) -> tuple[R, ...] (overload)` |
| A `Literal` | `Rung (one of)`, then `Rung 'add'` and so on, one line a value |
| Any other alias or constant | `ABSENT: Final[Literal['absent']] = 'absent'` |
| An error kind | `ErrorKind.read_only = 'vfs.read_only'` |
| An exported module | `module ranking` |
| A name another listed module has already drawn | `WriteCall is vfs.WriteCall` |

A removal removes lines and a rename removes and adds (EXECUTED on six edits of a copy, [what the page sees](probes/part-6/what_the_draft_page_sees_and_what_it_misses_output.md)). An added name, argument, field or `Literal` value removes nothing. A change inside a line, such as a type made wider, a value added to a mapping, a union or a flag's choices, or an argument added to an overload, shows as that line removed and written again (EXECUTED for a wider argument and for a value added to `TRAIT_VALUES`, [the amended draft](probes/part-6/what_the_amended_draft_sees_after_round_1_output.md)). No line stands twice on the whole page (EXECUTED).

The alternative is a signature on one line. The widest of a face is over 500 characters (EXECUTED, [how wide](probes/part-6/how_wide_a_signature_on_one_line_is_output.md)), and a change of one of its arguments shows as one changed line that a reader has to search. An overload is the one exception, because its answer belongs to its arguments together. It is one line, the lines stand in source order, and they take the place of the implementation's. Eight are drawn today, for `Rows.__getitem__`, `policy`, `tool` and the constructor of `PyJWTVerifier`, and the widest is 152 characters (EXECUTED). Stubs, with an argument on each line and no class or method beside it, were also weighed: a diff would show `limit: int = 128` and not say whose.

### 4. Names, members and arguments given by name are sorted, and arguments given by position keep their order

Sorting means that a method moved within its file changes nothing on the page. Part 4's moves would otherwise read as hundreds of removals. The position of a positional argument is a promise, so its order is kept. The fields of a `NamedTuple` are such arguments, and its constructor's lines hold their order (decision 5). This is why the page does not follow the surface order of the ops: that order is documentation and freezes nothing, by the plan.

Sorting is by the plain string order of Python.

### 5. A class shows what it defines, and what it takes from a base that is on no list

A base that is listed, or that is outside the package such as `BaseModel`, `NamedTuple` or `StrEnum`, is named in the class's line and its members are not repeated. A base of the package that is on no list, which is `vfs.mounts.Kernel` alone today (EXECUTED), is left out of the class's line, and its public members are drawn under the class as its own. Otherwise a public method inherited from a private base would be on no line.

A member is public when its name has no leading underscore. Four more rules:

- **A method that syntax calls is public.** The script holds two sets. `SYNTAX_METHODS` is drawn: `__aenter__`, `__aexit__`, `__and__`, `__bool__`, `__call__`, `__contains__`, `__enter__`, `__exit__`, `__getitem__`, `__iter__`, `__len__`, `__or__`, `__sub__` and `__truediv__`. `PLUMBING_METHODS` is not. It holds `__copy__`, `__deepcopy__`, `__delattr__`, `__eq__`, `__format__`, `__get_pydantic_core_schema__`, `__hash__`, `__init_subclass__`, `__post_init__`, `__reduce__`, `__reduce_ex__`, `__repr__`, `__setattr__`, `__slots__` and `__str__`, which is every other one that a listed class writes today (EXECUTED). `__init__` and `__new__` are constructors and are in neither set. A special method in neither set that is no constructor is refused, so a new one is placed on purpose.
- **`model_config` and the names in `LINE_METHODS` are left out.** The first is pydantic's setting and the second is for a shell line's host, as `src/vfs/ops.py:327` says.
- **A constructor is drawn for every class that a caller can build with arguments of its own.** It is a written `__init__`, a dataclass's, a written `__new__`, or a `NamedTuple`'s, whose arguments are its fields in the order they are declared. `Path(value: str)` and `ByteRange(offset: int)`, then `ByteRange(length: int)`, are such lines. A `NamedTuple`'s field lines follow, sorted, with no default, since the constructor's line has it. A pydantic model takes its fields by name, and its field lines say so. A class that takes its constructor from a listed base, as `MountError` takes `VFSError`'s, has no line of its own. With two fields of `ByteRange` swapped, and with the argument of `Path` renamed, one line was removed and one added in each case (EXECUTED, [the amended draft](probes/part-6/what_the_amended_draft_sees_after_round_1_output.md)). Two constructors are closed to callers and are left out, by the constant `CLOSED_CONSTRUCTORS`: `vfs.authority.Authority`, whose docstring says "The constructor is not for callers", and `HttpApp` of decision 9.
- **An attribute has a type or a value on its line, or it is refused.** Sixteen attributes set in a constructor have neither today, so a new type would show nowhere. Each gains an annotation where it is set, such as `self.k: int = k`: `name`, `title` and `description` of `AsyncVirtualFileSystem`; `name` and `description` of `DatabaseStorage`; `VFSError.result`; `dimension` and `model_id` of the four embedding providers; `MaxP.chunks_per_entry` and `RRF.k`. With the sixteen written in a copy, none is left, and `ruff`, `ty` and the docs export pass (EXECUTED, [the amended draft](probes/part-6/what_the_amended_draft_sees_after_round_1_output.md)).

### 6. A default is drawn by its value

The source of `traverse` says `limit=TRAVERSE_LIMIT_DEFAULT`. Printed so, a change of the constant from 128 to 64 would change the answer of every call and no line of the page. So the script works each default out in the running package:

- The expression is the one `docs_export.py` already cleans (`_clean_field_default`), which turns the `param(...)` of a step into a plain default.
- It is evaluated in the namespace of the module that wrote it. A plain value is printed with `repr`.
- A default that is a bare name, and not a plain value, is followed to the constant it names, in the source, and printed as what that constant is given: `timedelta(days=365)` for `log_lifetime` and `session_lifetime`, `WireBudgets()` for `budgets`, `Path('/')` for `EdgeRow.path`. A constant given another constant's name is followed again. Otherwise a change of the constant would show nowhere. This is done for the default of an argument or a field, and not for an alias, so `GrantLevel = Rung` stays as written.
- Any other value is printed as its source, such as `Narrowing.NONE` or `frozenset()`. What a class or an enumeration named there holds has lines of its own. No default today names a constant inside a longer expression (EXECUTED, [after round 2](probes/part-6/what_the_amended_draft_sees_after_round_2_output.md)).
- A source that begins with an underscore is asked before these two, and prints `...`, which is what `serve` shows for the nine arguments whose default is the private mark for "not given". Their values are on the lines of `StdioTransport` and `HttpTransport`, such as `HttpTransport(port: int = 8000)`.
- A field that is also an argument of a drawn constructor prints no default, since the constructor's line has it.

With `TRAVERSE_LIMIT_DEFAULT` changed in a copy, nine lines changed. With `LOG_LIFETIME` or `SESSION_LIFETIME` changed to 30 days, the line of that argument on each face was removed and written again (EXECUTED, [after round 2](probes/part-6/what_the_amended_draft_sees_after_round_2_output.md)).

### 7. A signature is read from the source, and a test holds it to the running package

Reading the source gives the annotation as it is written and in one spelling on every version of Python: the export of the 179 names is byte for byte the same under 3.11, 3.12 and 3.13 (EXECUTED, [three versions](probes/part-6/the_source_is_read_alike_by_three_versions_of_python_output.md)). A decorator could make the running function differ from its source, so a test compares the two, argument by argument. Today 499 functions and 109 constructors were compared and none differs (EXECUTED).

Where Griffe hands back a submodule for a name that the running package answers with something else, the object is read at the running object's `__module__` and `__qualname__`. That case is `vfs.mcp.serve` alone today.

### 8. The rest of the surface follows, in four short lists

After the modules, in this order, each a `##` heading with one sentence and one `text` block:

- **The Command.** `vfs`, each subcommand and each option, read from the parser that `src/vfs/cli.py` builds (`_build_main_parser`). A line is `vfs sh --posture (none|list|read|add|contribute|read_write) = read_write`. An option that has an environment variable to stand in for it shows it: `vfs sh --url or VFS_URL`. The variable is read from the option's help text, which names each one today (EXECUTED). An option whose help names its default, where the parser holds `None`, shows it, read from the help in the same way: `vfs serve --host = 127.0.0.1`, `vfs serve --port = 8000` and `vfs sh --as = anon`. `--leeway` has a default of 0 that its help leaves out (`src/vfs/serve_options.py:268`), so that help becomes "HTTP JWT clock skew leeway seconds 0..300 (default: 0; fallback: VFS_JWT_LEEWAY)". A test holds these four to what the command uses today: 127.0.0.1, 8000, 0 and `anon` (EXECUTED). The plan lists subcommands and flags; a variable is added because a deployment writes it down as it does a flag. One sentence says that `python -m vfs.mcp` takes the options of `vfs serve`.
- **Tools Served over MCP.** The names in `AGENT_OPS` with `cli`, 24 today, sorted. One sentence says that a verb's tool takes the verb's arguments, less those the server keeps to itself. `cli` is no verb, so its arguments follow its name, each a line, read from `CLI_INPUT_SCHEMA`: `cli cwd: string = '/'`, `cli line: string (required)` and `cli timeout_ms: integer`.
- **Extras.** The keys of `[project.optional-dependencies]` in `pyproject.toml`, each as `vfs-py[mcp]`, sorted.
- **Tables Read with SQL.** The ten tables, sorted by name, one line for each column in the table's order, such as `vfs_calls.call_id`; 102 columns today (EXECUTED). They are the tables of `build_kernel_tables()` and `build_vfs_tables()` whose names begin `vfs_call`, `vfs_rights_history` or `vfs_trash_history`, the rule of `test_every_table_of_the_three_records_is_on_one_page`. The sentence links the three pages. The last line of the block is `stored format 45`, from `SCHEMA_FORMAT_VERSION`.

The columns keep the table's order, since `SELECT *` gives it.

The head of the page says that the shell's programs and their options are on [the shell page](../../documentation/reference/shell.md) and not here.

### Names that become public

### 9. Six types gain a public name, and one property loses its own

A caller who may pass or receive a value can name its type: this is the rule of `how-we-name.md`, "A type that a public signature names is public". Each can be done before the tag at no cost.

| Type | What is done | Why |
|---|---|---|
| `WireBudgets` | Joins `vfs.mcp.__all__` | `HttpTransport(budgets=...)` is documented, and the value cannot be built from a public name |
| `VidOrAbsent` | Joins `vfs.storage.__all__` | A storage's `write` is annotated with it |
| `_HTTPAuthMiddleware` | Becomes `HttpApp` and joins `vfs.mcp.__all__` | `http_app` returns it, and [the MCP guide](../../documentation/how-to/expose-over-mcp.md) calls `app.lifespan()` on it. Its docstring says that `http_app` makes one, and that the constructor is not for callers |
| `_ToolsSelection` | Stays private. The property `selection` of the two transports becomes `_selection` | Only `serve.py` reads it, and it returns `tools` as given. A public name that nobody needs is a name that cannot be taken back |
| `Skill`, `SkillResource` | Join `vfs.__all__` | The skills guide shows `Skill`, and the glossary names it. The plan leaves the choice to this part |
| `RelativePath` | Joins `vfs.__all__` | `SkillResource.path` is one. With `Skill` alone, or with the two, the docs export refuses; with the three it passes, at 182 names (EXECUTED) |

`skills.md` pulls in `Skill` and `SkillResource`, and `path.md` pulls in `RelativePath`. The guide's import becomes `from vfs import Authority, Principal, Skill, VirtualFileSystem`. `vfs.skills` stays off the list. The alternative, a guide that writes the text of `SKILL.md` by hand, would teach the longer way because of an import.

### 10. The script refuses a type with no public name

After decision 9 only `ExecStreams` is left, on a method that is not drawn. The script then refuses, for all eight modules, what the docs export refuses for one: a type of the package that a drawn line names and no listed module exports. The lines of a `__new__` and of an overload are asked too, which the docs export does not do. The message names the type and up to three places. A type variable is let through, as the export lets it.

### The script and its check

### 11. `scripts/public_surface.py` has one public function, and running it writes the page

- `surface_page(source: Path) -> str` returns the whole page. The test calls it. It raises `SurfaceError`, the script's own exception, for each refusal of decisions 5 and 10, and for a constructor that decision 5 asks for and the source does not show.
- `surface_lines(source, *, package, modules) -> dict[str, list[str]]` gives each module's lines, so that a test can draw a small package of its own.
- `main()` writes the page and prints one line: the page's path, with the count of lines removed and added against the file that stood there, or `documentation/reference/public-surface.md: unchanged`. It takes no option. It ends 1 with the reason on standard error, and writes nothing, when it is refused.

It is run as `uv run python scripts/public_surface.py`. It imports the package, so it needs the built extension and the extras of the development install. That is why it is not a subcommand of `scripts/docs.sh export`, which builds nothing.

It imports `docs_export`, its neighbour in `scripts/`, so that one module reads the source for both. Seven helpers of that file become public by losing their underscore: `line_methods`, `field_default` (from `_clean_field_default`), `annotations_of` (from `_annotations`), `package_types`, `is_type_variable`, `public_member` (from `_is_public`) and `resolved`. `package_types` takes the loaded package and its name where it took the whole `_Book`. What the export writes does not change, and its tests hold that. [The draft of the script](probes/part-6/draft_public_surface.py) may be used as a start; it has no refusals, and it draws the arguments, the defaults and the bases as this page decides.

### 12. One test compares the page with the code, and it says how to mend it

`test_the_page_is_what_the_script_writes` compares the two texts. On a difference it prints the removed lines, then the added ones, up to 40 of each with the count of the rest, and this sentence: "Run `uv run python scripts/public_surface.py` and commit the page. A removed line is a breaking change unless the line that replaces it only takes or lists more: see documentation/reference/versioning.md."

It is part of the suite, so `test.yml` runs it for every change under `src/` and `pyproject.toml`. A change to the page alone, or to the script alone, starts part 7's `pages.yml`: the test carries the `pages` marker, and that workflow's paths gain `scripts/public_surface.py`; `scripts/docs_export.py` is there already.

Two pull requests that both change the surface conflict on this page. The answer is to run the script again, never to join the two texts by hand.

### 13. What holds the surface after the tag is the diff, with no second list

The plan rules this. K9's own check, that a frozen list is a subset of the live names, would need the frozen copy that the plan leaves out. The tag holds that copy already: `git diff v0.1.0 -- documentation/reference/public-surface.md` shows every line removed since the release. Part 11 puts that command in the steps of a release, in its decision 26.

The page does not show every break as a removed line. Left to a reader of the diff, and named in `how-we-name.md` (decision 17), are an added argument or field with no default, an argument put before another positional one, a field added to a `NamedTuple`, a line added to a protocol that a host implements or to what a subclass must write of a base class made for a host, and a value or a field added to a type that an argument of such a class names. A value added to `GrepOutputMode` is one added line under `vfs`, with nothing beside the protocol (EXECUTED, [after round 2](probes/part-6/what_the_amended_draft_sees_after_round_2_output.md)).

Among what stands on no line at all are what a trait asks of a storage, `request_key` among it (`src/vfs/storage/protocol.py:1089`, READ), the words that an argument of type `str` takes, such as the four methods of `traverse`, whether an option takes a value, whether a key of a `TypedDict` may be left out, whether an instance can be changed or hashed, and a change of what a call does. A fifth method of `traverse`, a `TypedDict` made optional and a switch made to take a value each changed no line (EXECUTED, the same run). Each is part of what a listed name means, so the row of the versioning table on meaning binds it, and the docstring of the name is the place that says it.

### The versioning page

### 14. `documentation/reference/versioning.md` is prose, and its table is the promise

Its title is "What a Release May Change". The name of a page in the text below is a link to it. It says, in this order:

1. **What is covered.** "The promise covers every line of Public Surface, and begins with 0.1.0. Anything that is not on that page may change in any release." Two sentences follow, outside the words that part 10 quotes: "A line stands for the name and for what its documentation says it does. Two things are promised here though that page does not list them: the versions of Python and Postgres a release serves, and the keys of an error's `data` that a page documents."
2. **The table.**

| | A patch, such as 0.1.1 | A minor release, such as 0.2.0 |
|---|---|---|
| Fix what differs from its documentation | Yes | Yes |
| Add a name, a field of an answer that is not a tuple, or an argument that has a default and moves no other | Yes | Yes |
| Add a value to a list, such as an error kind, or a type to a union that has a name. A storage is passed one only where it declares a trait for it | Yes | Yes |
| Accept one more type in an argument, or give a default to an argument that had none | Yes | Yes |
| Add a protocol that a storage may choose to implement, or a trait that it may choose to declare | Yes | Yes |
| Add an argument, or a field that a caller must give, with no default, or put an argument before another that is given by position | No | Yes, listed as breaking |
| Add a field to a tuple, such as `ByteRange`, or change the order of its fields | No | Yes, listed as breaking |
| Ask more of a protocol, or of a base class, that a host implements: a method, an argument, or a type or a value an argument must take | No | Yes, listed as breaking |
| Change the type of an answer or a field, or stop accepting a type | No | Yes, listed as breaking |
| Rename or remove a name, an argument, a field, a flag, a served tool or an extra | No | Yes, listed as breaking |
| Change what a name means, or the value of a default | No | Yes, listed as breaking |
| Stop serving a version of Python or Postgres | No | Yes, listed as breaking |
| Change the stored format of the database, a new column included | No | Yes |
| Rename, remove or change the meaning of a column of the ten documented tables | No | No |

3. **How to write code that lasts.** Give by name every argument that is not the first. Keep a branch for an error kind the code does not know, and read it by the part before its last dot: `vfs.unavailable.schema` is a kind of `vfs.unavailable`. Name the columns in a query, and never `SELECT *`.
4. **What is not covered.** The words of a message; the text and level of a log record; the number a search gives a hit; the keys of an error's `data`, but for those a page documents; the shell's programs, which a patch may correct to do what bash or the GNU program does; every table that is not among the ten. "A query on a page that joins another table, such as `vfs_entries`, is an example that holds for the release it is printed with."
5. **When a name is to go.** The text of decision 16, and then: "The notes of a release with a breaking change have a group named Breaking. For each change it gives the old spelling, what to write instead, and who meets it: agents, host developers, pipelines or approvers."
6. **The stored format.** "A patch release never changes the stored format, so it can be installed without touching the database. The Stored Format says what to do when a minor release does."
7. **From 1.0.0** a breaking change waits for a major release, and a minor release only adds. The promise on the columns of the ten tables has no such end: no release renames, removes or changes the meaning of one.

It ends with the date it was last changed. No test reads its promise, since none can.

If `stored-format.md` is not on the tree when this part lands, the second sentence of item 6 is left out, and the part that adds that page adds the sentence.

### 15. A patch adds nothing to a protocol that a host implements

This narrows the plan's rule that 0.1.x adds. vfs calls a storage, an embedding provider, a renderer, a credential store and a token verifier that a host wrote. A new method in a family makes that host's storage stop being one, since a family is implemented whole. A new argument that vfs passes makes its method raise `TypeError`. So an addition there breaks the very reader the promise is for.

It binds the protocols, meaning the classes drawn with `Protocol` as a base or that extend one, and what a subclass must write of the two base classes made for a host, `LocalEmbeddingProvider` (`src/vfs/embedding/provider.py:104`) and `BundledRenderer` (`src/vfs/rendering/seam.py:402`). In such a class four changes that are safe elsewhere are additions too: an argument that takes one more type; an argument given a default; a new value in a list, or a new type in a union, that an argument is annotated with or documented to take, such as a fourth `GrepOutputMode` or a fifth method of `traverse`; and a new field, on a class that an argument is annotated with, that changes what the host must do, such as one on `ScopeChannel`. The table counts such a field as a value the argument must take. vfs may then pass what the host's method does not take, or leave out what it needs.

So a patch that adds such a value, type or field passes it only to a storage that declares a trait for it. For any other storage it refuses the call with `vfs.unsupported` before the storage is called, as `replay_refusal` does today (`src/vfs/mounts.py:732`, READ). The other protocols a host implements, such as a renderer's or an embedding provider's, have no traits to declare, so for them such an addition waits for a minor release.

There are two ways to add in a patch. One is a new optional protocol, which is how `SupportsMigrate` is added by the second half of spec 9. The other is an argument, or a new value for an argument, passed only to a storage that declares a new trait or a new value of a trait, as `request_key` is passed only where `replay` is declared (`src/vfs/storage/request_keys.py:110`, READ). The planned request key for `exec` can come that way.

### 16. A name that is to go warns where it can, and no length of time is promised

R5 asks for a deprecation window. The text is: "Where the old name can stand beside the new one, a release before the change keeps both, and the old one raises a `DeprecationWarning` that says what to write instead. Before 1.0.0 this is not promised for every change. What is promised is that the change waits for a minor release and is listed under Breaking in its notes."

A promise of time can be added later and cannot be withdrawn. What a line under Breaking holds is said on the versioning page itself (decision 14, item 5). Part 11's decision 17 writes the change log to the same shape.

### 17. The maintainers' page says how the surface is changed

`documentation/maintainers/how-we-name.md` gains one bullet and one sentence. Under "Public and private": "**The public surface is one generated page.** Public Surface lists it, and `uv run python scripts/public_surface.py` writes it. A pull request that changes a public name carries the new page. A removed line is a breaking change unless the line that replaces it only takes or lists more. So is an added argument or field that has no default, or an argument that stands before another positional one. So is a field added to a `NamedTuple`, because a caller may unpack it. So is any line added to a protocol that a host implements, or to what a subclass of `LocalEmbeddingProvider` or `BundledRenderer` must write, and there an argument that takes more is one too. So is a value or a field added to a type that such an argument names, unless it is passed only to a storage that declares a trait for it. What a Release May Change has the whole table." And after the sentence on specialist modules: "The module joins `MODULES` in that script."

### 18. The index of the Python API stops claiming to be the whole list

The first sentence of `python-api/index.md` becomes: "The names most programs use, grouped by what they are for. Each one links to the page that documents it. Public Surface lists every public name." The 37 it lacks are not added: a second whole list, kept by hand, is what this part removes the need for.

## Cost

No statement, lock, table or stored column is added, and no code path of a verb changes. `SCHEMA_FORMAT_VERSION` stays at 45. None of the reference deployment's multipliers applies.

The page is 4,376 lines and 190 KB on today's tree: 3,364 lines for `vfs`, 333 for `vfs.storage`, 444 for the other six and 195, with headings between them for the rest (EXECUTED). It is built once for each run of the suite. It grows by a line for each fact added.

## Left as it is

- **`vfs.__version__`** is in no `__all__` and is not listed. It is the usual name, and nothing here stops its use.
- **The reference pages of `vfs.storage` and `vfs.mcp`.** Their names are listed and still have no generated page of their own. The three-method example and the table of families that part 4 adds serve a storage author.
- **`test_record_pages.py`** goes on comparing each record page with its tables. The new list shows what that comparison cannot.
- **Which versions of Python and Postgres a release serves.** The engines page is part 11's. The versioning page says only when one may be dropped.

## Tests

Each is written first and seen failing. All compare text, sets and counts.

**`tests/documentation/test_public_surface.py`**, new, with `pytestmark = pytest.mark.pages`. It imports `public_surface` with `scripts/` put on the import path for the length of the import. The tests on small packages write one to `tmp_path`, under a name of its own for each case, and put that folder on the import path with `monkeypatch.syspath_prepend`.

- `test_the_page_is_what_the_script_writes`: decision 12. Fails today, since neither file exists.
- `test_a_change_shows_as_lines_that_name_it[...]`, over a small package, each case with its expected removed and added lines as literals: a name taken from `__all__`; an argument renamed; a field removed; a default's constant changed; a value added to a `Literal`; two positional arguments swapped; an argument made one given by name alone; two fields of a `NamedTuple` swapped; the argument of a `__new__` renamed; the answer of one of two overloads changed; the type of an attribute set in `__init__` changed; an argument given one more type, which removes a line and writes it again; a constant of another kind that is a default changed, `timedelta(days=365)` to `timedelta(days=30)`.
- `test_an_alias_is_drawn_as_it_is_written`: `Level = Rung` keeps the name, where a default given the name of a constant shows what the constant is given.
- `test_every_overload_of_a_constructor_is_drawn`: a small class with two, where each has a line and the implementation has none.
- `test_a_method_that_moves_within_its_class_changes_no_line`.
- `test_a_member_of_an_unlisted_base_is_drawn_under_the_class`, and the base is not named in the class's line.
- `test_a_function_named_as_its_submodule_is_drawn_as_the_function`: a small package with the shape of `vfs.mcp.serve`.
- `test_a_type_with_no_public_name_is_refused`, with a case each for a plain argument, a `__new__` and an overload; `test_a_special_method_in_neither_set_is_refused`; and `test_an_attribute_with_neither_a_type_nor_a_value_is_refused`: the message names the type, the method or the attribute, and the page on disk is not written.
- `test_no_line_stands_twice`, over the real page's blocks.
- `test_the_running_package_takes_the_arguments_the_source_shows`: each listed name can be read from the running module, and each function, method and constructor has the same argument names and kinds, in order. The count compared is above 500, so an empty walk cannot pass. For an overloaded one the arguments of the implementation are compared, and each overload's are among them. Every listed class whose running signature has arguments has a constructor drawn, on itself or on the listed base that writes it. The exceptions are protocols, pydantic models, enums, typed dictionaries and `CLOSED_CONSTRUCTORS`; today no other class is without one (EXECUTED, [the amended draft](probes/part-6/what_the_amended_draft_sees_after_round_1_output.md)).
- `test_every_module_that_vfs_exports_is_listed`: the modules in `vfs.__all__` are in `MODULES`.
- `test_the_tables_listed_are_the_ones_the_record_pages_document`: the table names on the surface page are those that `tables_on` finds on the three record pages, and there are ten.
- `test_every_option_that_reads_a_variable_shows_it`: the set of `VFS_` names on the page equals the set of string constants beginning `VFS_` that `command_line.py` and `serve_options.py` pass to `os.environ.get`, read through `ast`. Without it, a help text that dropped the name would drop it from the page.
- `test_a_default_that_the_help_names_is_the_one_used`: a line for `serve` over HTTP with only what is required gives, through `checked_serve_options`, the host, port and leeway that the page shows, and `vfs sh -c whoami` with no `--as` prints the page's `anon`. Every option whose help says "default:" shows one on the page. Fails today on `--leeway`.
- `test_the_arguments_of_cli_are_the_ones_it_takes`: the names on the page are those of `CLI_INPUT_SCHEMA`; `validate_cli_arguments` takes a call with `line` alone, answers the `cwd` that the page shows, and refuses a call that lacks `line`.
- `test_a_page_imports_vfs_only_from_a_listed_module`: every `from vfs...` and `import vfs...` in a Python block of `README.md` and `documentation/` names a listed module by a path that imports. Fails today on the skills guide.

**Changed:**

- `tests/scripts/test_docs_site.py::test_a_page_change_runs_the_page_tests`, written by part 7, takes the new path into its set.
- `tests/scripts/test_docs_export.py` keeps its cases. None names a private helper (EXECUTED, by search).
- The tests under `tests/mcp/` do not name `_HTTPAuthMiddleware` or `.selection` (EXECUTED, by search), so none changes.

No right changes, so no leak test applies. No storage changes, so no Postgres leg applies.

The build runs these files, `ruff` and `ty`. `scripts/docs.sh check` runs on the pull request, where a dead link or an export refused goes red.

## Scope

In:

- `scripts/public_surface.py`, new, and `scripts/docs_export.py`, for the renamed helpers alone
- `documentation/reference/public-surface.md` and `documentation/reference/versioning.md`, new
- `documentation/navigation.json`: the two pages, in that order, before `/reference/access-levels` in its group
- `documentation/reference/python-api/index.md`, `skills.md` and `path.md`; `documentation/how-to/give-an-agent-skills.md`; `documentation/maintainers/how-we-name.md`
- `src/vfs/__init__.py`, `src/vfs/storage/__init__.py`, `src/vfs/mcp/__init__.py` and `src/vfs/mcp/serve.py`, for decision 9
- `src/vfs/base.py`, `src/vfs/exceptions.py`, `src/vfs/storage/ranking.py`, `src/vfs/storage/backends/database/backend.py`, and `hashing.py`, `langchain.py`, `model2vec.py` and `openai.py` under `src/vfs/embedding/`: the sixteen annotations of decision 5 and nothing else
- `src/vfs/serve_options.py`: the help of `--leeway`
- `.github/workflows/pages.yml`: one path
- the test files named above

Out:

- The names themselves: parts 2 to 5, which land first.
- The README's sentence on the promise: part 10, which quotes `versioning.md`.
- The step of the release that reads the diff, `CHANGELOG.md` and the release standard's own rules for a version: part 11.
- A docstring for each listed name: part 8.
- What a host does when the format changes: the second half of spec 9.
- A page for each name of `vfs.storage` and `vfs.mcp`: no part has it, and 0.1.0 does not need it.

## What the docs must say

Decisions 14, 17 and 18 hold the words. In the quoted texts of this spec, each name of a page (Public Surface, What a Release May Change, The Stored Format, Python API, The Shell) is a link to that page. The head of the surface page is: "Every name that a release of VFS promises to keep. What a Release May Change says how long. A script writes this page from the code, and a test compares the two. Python API explains the names; this page only lists them. The programs of the shell and their options are on The Shell." A short table of the line forms of decision 3 follows, with a sentence that `...` for a default means that one exists and is not a value to rely on.

## Earlier decisions this reverses

- **K9 criterion 1**, which removed the verb now named `exec`. Rulings 50 and 55 keep it, so criterion 1 needs no work and the page lists it.
- **K9 criterion 4's page and check.** The page is not `docs/reference/api.md`, and the test asks for equality and not for a subset. An added name is then listed in the change that adds it.
- **R5 criterion 5's place**, `context/standards/versioning.md`. A user has to be able to read it, and `context/` takes no new work.
- **R5 criterion 5's beta rule.** With no beta, the same rule binds 0.1.x.
- **The rules after 0.1.0 in `context/standards/release.md`**, which put new public methods in a minor release. A patch may add. Part 11 rewrites that page.

## Not checked

- `scripts/docs.sh check` was not run, and no page of this length has been drawn by the site. If the build refuses or stalls on a block of 3,400 lines, the script starts a new `text` block at each name, with no change to a line. A heading for each name is not possible: the site refuses two headings of one anchor, and `Policy` and `policy` would share one (READ, `docs-app/src/lib/docs/markdown.server.ts:149`).
- Python 3.14 and 3.15 were not at hand. On 3.11 and 3.12 the reading of the source was compared, and not the values worked out in the running package.
- The six names of decision 9 were tried in the docs export for `Skill`, `SkillResource` and `RelativePath`, and not for the two modules it does not read.
- The counts are of `0b0dbfda`. Parts 2 to 5, and whatever else lands first, change them.
- The refusals of decisions 5 and 10 were run as counts and not as refusals.

## Choices to confirm

1. **Whether a patch may add to a protocol that already exists.** Yes, as "0.1.x adds" can be read, or no. Taken: no, by decision 15, and that holds for a new value of a list a storage is passed as for a new method. The rule can be loosened later, and a storage broken by a patch cannot be unbroken.
2. **Whether a time of deprecation is promised before 1.0.0.** One minor release of warning for every change, or none promised. Taken: none, by decision 16. A promise can be added and not withdrawn.
3. **Whether `Skill`, `SkillResource` and `RelativePath` are public.** Export them, or rewrite the guide to write a manifest by hand. Taken: export. Until the tag, taking them back is three lines of `__all__` and three of pages.
4. **Whether the environment variables of the command are promised.** Listed beside their flags, or left out. Taken: listed. A deployment writes `VFS_URL` as it writes `--url`.
5. **Whether the shell's programs are promised.** Each program and option frozen as a flag is, or only pointed to. Taken: pointed to, so that a patch can correct one to do what bash does. An agent's lines are the reader this could surprise.
6. **Whether a changed default is a breaking change.** Taken: yes, budgets included. A limit that proves wrong is then changed in a minor release, or sooner by naming it a fault and saying so in the notes.
7. **Whether a patch may stop serving a version of Python or Postgres.** Promised with the rest, or left to each release. Taken: a patch may not. A host that installs a patch keeps the database and the interpreter it has, and the promise can be loosened at a minor release.

## One line

A script writes one page with a line for each public name, argument, field and column, a test keeps it equal to the code, and a second page says that a patch may add to the page and never take away what a caller has.
