# Spec review: one checked page names every public name, and a second page says what a patch release may change

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 6](../part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `8d7597e42bee`), with [the plan](../plan.md) whole, the lines of parts [4](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md), [7](../part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) and [11](../part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) that meet it, decision 22 of [the stored-format part](../../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md), stories K9 and R5 of [the roadmap](../../../context/standards/roadmap.md), the saved outputs of the part's probes, `scripts/docs_export.py`, and the renderer of the docs site. Six questions came with it, and no answer and no expected verdict. Three probes were run. The first ran the saved draft script again and read the page it draws: 4,266 lines, the counts of the spec, and no line twice. The second made five edits, each to a copy of `src/vfs`, and compared the drawn pages: three breaks changed no line (H1, M2), and two changes a patch might make each removed one (M1). The third listed the shape of every listed class: its tuple order, its special methods and where its constructor comes from. The box was 45 minutes and every step was reached. The docs site was not built. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Breaks that leave the page unchanged, beyond the two of decision 13.** Yes, several. The order of a `NamedTuple`'s fields and the arguments of `Path(...)` can change with no line changed (EXECUTED, H1). So can an overload, the arguments of the served `cli` tool, a flag's default that only its help states, the `request_key` that a storage is passed, and the type of an attribute with no annotation (M2). The reverse also happens: additions that the versioning table allows show as a removed line (M1).
2. **The rule of decision 15.** It fits the protocols. It misses two classes a host extends that are no protocol, and it does not name the tree's own additive way to pass a new argument, a declared trait (M3). One piece of work planned for after 0.1.0 meets the rule: a request key for `exec`, by ruling 56 in [the rulings write-up](../../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md). It can be a trait, so nothing found needs an addition to a protocol that every implementer must meet. Narrowing a session by a profile is placed at 0.2.
3. **Class shapes.** Dataclasses, pydantic models, enums, protocols, typed dictionaries and exceptions draw a stable and true line (EXECUTED, the page read class by class). A `NamedTuple` and a class built by `__new__` do not (H1). Members of the one unlisted base with members, `Kernel`, are drawn under both faces. No listed class takes its constructor from an unlisted base (EXECUTED).
4. **The six names.** Right to freeze. `WireBudgets` is a documented argument's type. `HttpApp` fits `http_app` and `HttpTransport`, and freezes `lifespan` and the call alone, since its constructor is closed. `VidOrAbsent` belongs with storages. `Skill`, `SkillResource` and `RelativePath` go together or not at all (READ, the saved output). `selection` has no reader outside `src/vfs/mcp/serve.py` (EXECUTED, by search). `RelativePath` is built by `__new__`, so it falls under H1.
5. **One block of 3,300 lines.** Very likely drawn. `text` is not one of the highlighter's languages, so `highlightCode` answers `null` without loading it, and the block is one text node (READ, `docs-app/src/lib/highlighter.ts`, `docs-app/src/lib/components/ui/code-block/code-block-content.svelte`). The width test excepts `text` (READ, `tests/scripts/test_docs_site.py`). The fallback, a block for each name, is enough and changes no line.
6. **The table against the other pages.** It agrees with the three record pages, which say columns "may be added" and never when (READ, `call-log.md:493`, `rights-history.md:240`, `trash-history.md:200`), and with the promise of a path to every later format. Item 7, on 1.0.0, contradicts the record pages if read alone (L3).

A builder would guess at: which special methods are plumbing (L1), how a `NamedTuple` and a `__new__` are drawn (H1), and what to do with an overload (M2). The facts checked are true at `0b0dbfda`, but for one path (L2).

## Decisions, one line each

- 1, the page and its script: holds.
- 2, eight modules: holds; it widens the plan's five and says so, on the plan's own first clause.
- 3, one fact a line: holds; the claim that "an addition removes nothing" is false for four kinds of line (M1).
- 4, what is sorted: its reason is right, and the design breaks it for tuples (H1).
- 5, members and constructors: does not hold for two kinds of constructor (H1); one set is left to the build (L1).
- 6, defaults by value: holds. The only names printed for a value are `ROOT`, `NO_UNDOES`, `Severity.error` and `DEFAULT_BUDGETS`, and the last is `WireBudgets()` with no argument (EXECUTED; READ, `src/vfs/mcp/budgets.py:127`).
- 7, read from the source, held to the running package: holds.
- 8, four short lists: holds; 102 columns, 24 tools and 11 extras stand (EXECUTED). The `cli` tool's arguments and two flags' defaults are missing (M2).
- 9, six names: holds.
- 10, a type with no public name is refused: holds.
- 11, the script: holds.
- 12, the test: holds; its closing sentence is too strong (M1).
- 13, the diff holds the surface: holds as a choice; its list of blind spots is short (M2).
- 14, the versioning page: holds, with M1, M3, L3 and L4.
- 15, nothing added to a host's protocol: holds in its aim; M3.
- 16, no time promised: holds; the shape it hands to part 11 is not there (M4).
- 17 and 18, the two edited pages: hold; 17's words follow M1 to M3.

## Acceptance criteria, countable as written

- Every test named compares text, sets or counts, and none reads a clock.
- `test_the_page_is_what_the_script_writes`, `test_a_page_imports_vfs_only_from_a_listed_module` and the tests on small packages fail before their code.
- `test_the_running_package_takes_the_arguments_the_source_shows` covers "each function, method and constructor", and would not notice a constructor that is not drawn (H1).

## The diagram and the scope

- The diagram: none. [The template](../../templates/spec.md) for specs under `agents/` asks for none, so this is a note.
- The scope: one landing, green at its end.
- Dependencies: parts 2 to 5 and 7, unbuilt and named so. Part 11 is relied on for two things it does not say (M4).

## Scale and the production posture

Nothing grows with input: no statement, lock, table or path of a verb is touched, so no multiplier applies. The page is built once a run of the suite. Both engines are untouched.

## Constitution and AGENTS.md checks

No primitive is added; the page lists the names of all five. No numpy, no designed cap, no clock in a test, and no code comment is told to name a spec. The new public names follow [how we name things](../../../documentation/maintainers/how-we-name.md).

## Premortem

1. A patch puts a new field in the middle of a `NamedTuple`, or swaps two. The page's diff shows nothing or one added line, the pull request is merged, and a host's `vectors, tokens = ...` raises or reads the wrong value. H1.
2. A patch widens an argument from `str` to `str | None`. The test says "a removed line is a breaking change", so the fix waits for 0.2.0, or the sentence is learned to be ignored. M1.
3. A host's own embedding provider subclasses `LocalEmbeddingProvider`, a patch adds a method it must write, and the provider raises. M3.

## Findings, most severe first

**H1. Two kinds of constructor are on no line, and the order of a tuple's fields is hidden by the sort** (decisions 4 and 5). Decision 5 draws a constructor "when Griffe has one, which is a written `__init__` or a dataclass's". Two shapes have neither.

- **A `NamedTuple`.** Twenty-four are listed, and in 21 the declared order is not the sorted one (EXECUTED). Its fields are its constructor's positional arguments, its index and its unpacking. Decision 4 says that "the position of a positional argument is a promise", and the page sorts it away. With `offset` and `length` of `ByteRange` swapped in a copy, no line changed (EXECUTED), while `ByteRange(0, 4096)` and the "plain pair `(0, 4096)`" of its docstring would mean something else. The page also misleads as it stands: it shows `length` before `offset`.
- **A class built by `__new__`.** `Path(value: str)`, documented as the "one constructor" of a path, is on no line, and `RelativePath`, which decision 9 adds, is built the same way (READ, `src/vfs/paths.py:244`, `:526`). With the argument renamed in a copy, no line changed (EXECUTED). `__new__` is in neither set of decision 5, so the first run refuses it, and "the build fills `PLUMBING_METHODS` from the refusals of the first run" would then hide it for good.

Consequence if built: a break of the commonest constructor, or of the order of any of 24 types, reaches a patch with an unchanged page and a green test. The versioning table also allows a patch to add "a field of an answer", and a field added to a tuple breaks every caller that unpacks it.

What the design should be. Fix text, for decision 5, in place of the first two sentences of its last bullet:

> **A constructor is drawn for every class that a caller can build with arguments of its own.** It is a written `__init__`, a dataclass's, a written `__new__`, or a `NamedTuple`'s, whose arguments are its fields in the order they are declared. `Path(value: str)` and `ByteRange(offset: int)`, then `ByteRange(length: int)`, are such lines. A `NamedTuple`'s field lines follow, sorted, with no default, since the constructor's line has it. A pydantic model takes its fields by name, and its field lines say so.

For decision 14, a row of the table after "Add a name, a field of an answer, ...", whose own words gain "that is not a tuple":

> | Add a field to a tuple, such as `ByteRange`, or change the order of its fields | No | Yes, listed as breaking |

For decision 17, after "stands before another positional one": "So is a field added to a `NamedTuple`, because a caller may unpack it." Tests: `test_a_change_shows_as_lines_that_name_it` gains two cases, two fields of a `NamedTuple` swapped and an argument of a `__new__` renamed; `test_the_running_package_takes_the_arguments_the_source_shows` asks of every listed class whose running signature has arguments that a constructor is drawn, but for pydantic models, enums, protocols, typed dictionaries, exceptions with no constructor of their own, and `CLOSED_CONSTRUCTORS`.

**M1. "A removed line is a breaking change" is false for changes the versioning table allows in a patch** (decisions 3, 12, 14 and 17, and the last line of the spec). Each of these replaces a line. A value added to `TRAIT_VALUES` and an argument widened from `str | None` to `bytes | str | None` were each 1 removed and 1 added (EXECUTED). By the same form so are a member added to a union such as `ChangingCall`, a choice added to `--posture`, and a default given to an argument that had none (INFERRED). The first, third and fourth are "Add a value to a list", which a patch may do, and decision 3 says "an addition removes nothing". The table has no row for a type at all, so whether a patch may widen an argument, or narrow or widen an answer, is undecided. Closes with these texts:

> Decision 3: "A removal removes lines and a rename removes and adds. An added name, argument, field or `Literal` value removes nothing. A change inside a line, such as a type made wider or a value added to a mapping, a union or a flag's choices, shows as that line removed and written again."
>
> Decision 12, the sentence printed: "A removed line is a breaking change unless the line that replaces it only takes more: see documentation/reference/versioning.md."
>
> Decision 14, two rows: "Accept one more type in an argument, or give a default to an argument that had none | Yes | Yes" and "Change the type of an answer or a field, or stop accepting a type | No | Yes, listed as breaking".

Decision 17 takes the words of decision 12, and the last line of the spec ends "a patch may add to the page and never take away what a caller has".

**M2. Decision 13 says the page misses two kinds of break, and it misses at least six more** (decisions 8 and 13). Three can be drawn, and three have to be said.

- **An overload.** `Rows.__getitem__` answers `R` for an index and `tuple[R, ...]` for a slice through two overloads (READ, `src/vfs/results/envelope.py:677`). The second changed to `list[R]` in a copy changed no line (EXECUTED).
- **The `cli` tool.** It is no verb, and takes `line`, `cwd` and `timeout_ms` (READ, `src/vfs/mcp/line_tool.py:71-80`). The page gives its name and a sentence on verbs. A renamed argument shows nowhere, though a client that builds the call would break.
- **A flag's default that the parser does not hold.** `--host` and `--port` have `default=None`, and 127.0.0.1 and 8000 stand in the help alone (READ, `src/vfs/serve_options.py:123-124`). The versioning table promises "the value of a default".
- **A keyword that a trait asks for.** A storage that declares `replay` is passed `request_key` on each keyed method (READ, `src/vfs/storage/protocol.py:1089-1099`), and no protocol has that argument.
- **An attribute with no annotation**, 14 lines today, `RRF.k` and `VFSError.result` among them (EXECUTED): a new type shows nowhere.
- **A field with no default added to a pydantic model.** It is an added line, and decision 13 speaks of an argument alone.

Closes with this text. Decision 3 gains a form: "An overload: the method's lines once for each overload, in source order, in place of the implementation's, as `Rows.__getitem__(index: slice) -> tuple[R, ...]`". Decision 8: "The arguments of `cli` follow its name, each a line, such as `cli timeout_ms: integer`, read from `CLI_INPUT_SCHEMA`; and an option whose help names its default shows it, read as the variable is." And decision 13's last paragraph becomes:

> The page does not show every break as a removed line. Left to a reader of the diff are an added argument or field with no default, an argument put before another positional one, and a line added to a protocol or a base class that a host implements. On no line at all are what a trait asks of a storage, `request_key` among it, the type of an attribute that the source does not annotate, and a change of what a call does. `SupportsTraits` documents the first, and the versioning rule binds all three.

With tests: the two overloads, and the names in `CLI_INPUT_SCHEMA` compared with the page.

**M3. Decision 15 binds the protocols alone, and a host also subclasses two listed classes** (decision 15, the table of decision 14). `LocalEmbeddingProvider` says "Subclasses set `model_id` and `dimension` and implement `embed_batch`" (READ, `src/vfs/embedding/provider.py:104-113`), and `BundledRenderer` says what a subclass names and bumps (READ, `src/vfs/rendering/seam.py:402-416`). A member that a subclass must write, added in a patch, breaks such a host as surely as a method added to a family. The decision also says that the way to add is a new optional protocol, while the tree has a second one in use: a trait the storage declares, by which vfs passes `request_key` only to a storage that asked for it. The planned key for `exec` would come that way, and by the words of the decision it would be refused. Closes with this text, in place of the decision's last paragraph:

> It binds the protocols, meaning the classes drawn with `Protocol` as a base or that extend one, and what a subclass must write of the two base classes made for a host, `LocalEmbeddingProvider` and `BundledRenderer`. There are two ways to add in a patch: a new optional protocol, and an argument passed only to a storage that declares a new trait or a new value of one, as `request_key` is passed only where `replay` is declared.

And the row of the table: "Add a method or an argument that a host's protocol or subclass must have | No | Yes, listed as breaking".

**M4. Part 11 is relied on for two things it does not say** (decisions 13 and 16). "Part 11 puts that command in the steps of a release" and "Part 11 writes the notes to that shape" are both false of the draft that stands: it names no `git diff` of the surface page, and its groups are by audience, with no group or heading called Breaking (READ, part 11, decisions 17 to 19; EXECUTED, by search for "breaking" and "git diff v"). After 0.1.0 the diff is the only thing that holds the surface, and the versioning page would promise a list that no format holds. Closes with either the two sentences in part 11, or this part taking them, which needs no other part to change first. Fix text, for Scope and decision 16:

> The versioning page states both itself, so that no other page has to. Its item 5 adds: "The notes of a release with a breaking change open with a group named Breaking. For each it gives the old spelling, what to write instead, and who meets it: agents, host developers, pipelines or approvers." And `how-we-name.md` adds: "Before a release, `git diff <last tag> -- documentation/reference/public-surface.md` shows what changed since the last one." Part 11 carries both into the release standard where it lands after this part.

**L1. The set of plumbing methods is left to the build.** Fix text, for decision 5, in place of "The build fills ...": "`PLUMBING_METHODS` holds `__copy__`, `__deepcopy__`, `__delattr__`, `__eq__`, `__format__`, `__get_pydantic_core_schema__`, `__hash__`, `__init_subclass__`, `__post_init__`, `__reduce__`, `__reduce_ex__`, `__repr__`, `__setattr__`, `__slots__` and `__str__`, which is every other one that a listed class writes today. `__init__` and `__new__` are constructors and are in neither." (EXECUTED, the third probe.)

**L2. Part 7's workflow already watches `scripts/docs_export.py`** (decision 12, Builds on, Tests, Scope; READ, part 7, the paragraph on `pages.yml`). Fix text: "that workflow's paths gain `scripts/public_surface.py`; `scripts/docs_export.py` is there already", with "one watched path", "the new path" and "one path" in the three other places.

**L3. Item 7 lets a major release break what the record pages say is never broken** (decision 14). Fix text: "**From 1.0.0** a breaking change waits for a major release, and a minor release only adds. The promise on the columns of the ten tables has no such end: no release renames, removes or changes the meaning of one."

**L4. Two things a host relies on are in neither list of the versioning page** (decision 14, item 4). The keys of an error's `data`, which hosts read and some pages show, and the versions of Python and Postgres served. By item 1 both "may change in any release", which nobody chose for the second. Fix text, for item 4: "the keys of an error's `data`, but for those a page documents". And a row: "Stop serving a version of Python or Postgres | No | Yes, listed as breaking".

## Checked and found clean

- **The counts.** The lines, bytes, names a module, columns and tools are as stated, and no line stands twice (EXECUTED).
- **The sort and the wide forms.** Two positional arguments swapped do show, because the lines move. The test must compare by order and not as sets, which its own case of that name forces.
- **The refusal of a type with no public name**, and `ExecStreams` as the one left (READ, the saved output; `src/vfs/ops.py`).
- **`HttpApp` against `Starlette`.** Returning a class of vfs's own freezes less than the framework's would.
- **The choices.** All six name both sides. Each takes the side that is additive or can be loosened. The sixth, that a default is a promise, is strict and is stated with its cost.
- **The plan.** Decisions 2, 8 and 9 refine it and say so. Decision 15 narrows choice 2 and is listed under Choices to confirm.
- **Notes.** Part 7's test of the examples allows imports from five modules where this part lists eight; it is narrower and harms nothing. The kernel store, which holds the call log's tables, has no path across a format change in 0.1.0 by the other plan's part 4, so its rows can be lost at a minor release while its columns keep their names; the stored-format page is the place that says so. Python 3.14 and 3.15 were not at hand for the spec, and continuous integration will run the page's test on both.

## Disposition

2026-12-25, after round 1. The draft under `probes/part-6/` was amended, and `what_the_amended_draft_sees_after_round_1.py` was run on it.

- **H1**: taken in decisions 3, 4, 5, 14 and 17 and Tests: a constructor is drawn for a written `__new__` and for a `NamedTuple`, whose fields stand in declared order; a field added to a tuple or moved in it is breaking. Both edits that changed no line now remove one and add one (EXECUTED). One addition: a class that takes its constructor from a listed base, as `MountError` does, is allowed no line of its own, and the test says so. Decision 5 also named `BundledRenderer` as an unlisted base, which was false, since `vfs.rendering` lists it; it now names `Kernel`, the only one.
- **M1**: taken in decisions 3, 12, 14 and 17 and the last line. Departures: the printed sentence says "takes or lists more", so that a value added to a mapping is covered; and a wider argument is not allowed in a protocol that a host implements, where it asks more of the host (decision 15 and the table).
- **M2**: taken in decisions 3, 5, 6, 8, 13 and 14 and Tests, with three departures. An overload is one whole line marked `(overload)` and not a set of lines, because its answer belongs to its arguments, and two sets would repeat a line; the constructor of `PyJWTVerifier` is overloaded too, and is drawn so. An attribute with no annotation is refused and not left to a reader: there are 16 and not 14, each gains an annotation, and with them in a copy `ruff`, `ty` and the docs export pass (EXECUTED). The default of `--leeway`, 0, stands in no help text, so its help gains it, and a test holds the defaults that a help text names to what the command uses.
- **M3**: taken in decision 15, the table of decision 14, and decisions 13 and 17: the rule binds the two base classes, and a trait is the second way to add. The table's row reads "Ask more of a protocol, or of a base class, that a host implements", to hold the wider argument as well.
- **M4**: taken in decision 14, item 5, decisions 13 and 16, and Builds on. Part 11 was amended after this review and now holds both the diff, in its decision 26, and the group Breaking, in its decision 17 (READ). The versioning page states the shape itself. The sentence on `git diff` is not added to `how-we-name.md`, because the release standard of part 11 has it and one place is enough.
- **L1**: taken in decision 5 as written; the fifteen names were counted again and agree (EXECUTED).
- **L2**: taken in Builds on, decision 12, Tests and Scope.
- **L3**: taken in decision 14, item 7, as written.
- **L4**: taken in decision 14, item 4 and the table, and listed as choice 7 under Choices to confirm.

## Round 2

Dated 2026-12-25, the last round. By a fresh reader that wrote neither the spec nor round 1. The amended text was read whole from the working tree (SHA-256 beginning `0eb1b44c8de2`, over `0b0dbfda`) against round 1 and its Disposition, with [the plan](../plan.md), [part 11](../part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) at its decisions 17 to 19 and 26, the lines of parts 7 and 10 that meet this part, and decision 22 of the stored-format part. Three probes were run. The first drew the page with the amended draft: 4,376 lines, 190,160 bytes, sixteen attributes with neither a type nor a value and no line twice, as the spec says. The second made edits to a copy of `src/vfs`, one at a time: four breaks changed no line (M5, L5), and a value added to `GrepOutputMode` added one line and removed none (M6). The third drew the page with the fix of M5. The box was 45 minutes and every step was reached. The labels are those of the first paragraph.

**The round-1 findings.**

- **H1: closed.** The constructor of `ByteRange` stands in declared order, `Path(value: str)` has a line, and the saved run shows both edits as one line removed and one added (READ; the two lines seen again on the page, EXECUTED).
- **M1: closed.** Decisions 3, 12, 14 and 17 and the last line agree.
- **M2: closed** for what it named: the overloads, the arguments of `cli`, the defaults in a help text and the attributes with no type (EXECUTED). The new closing list of decision 13 is false in what it leaves out (M5, L5).
- **M3: closed** for what it named: the two base classes and the trait. The amended rule still misses one way to ask more of a host (M6).
- **M4: closed.** Part 11 holds the group in its decision 17 and the `git diff` in its decision 26, step 2 (READ).
- **L1, L2, L3: closed.** **L4: closed**, with a sentence it now contradicts (L6).

**The departures, judged.**

- An overload as one whole line: sound. Its answer belongs to its arguments, and the widest is 152 characters (EXECUTED).
- An attribute with no type refused, and sixteen annotated: sound, and stronger than what round 1 asked.
- "Takes or lists more": sound. The sentence points to the table, which settles that a wider answer is breaking.
- A wider argument refused in a host's protocol: right, and M6 follows from the same reason.
- No sentence on `git diff` in `how-we-name.md`: sound, since part 11 has it.

**The questions, for the amended text.**

1. Breaks beyond decision 13: a default that is a named constant of another kind (M5), and three small ones (L5).
2. The rule of decision 15 fits every protocol on the list, once a new value is counted (M6). No planned addition to 0.1.x was found that needs it broken; the key for `exec` comes by a trait.
3. The constructor and member lines are true for each class shape. The default is not, for `timedelta` (M5).
4. The six names: right to freeze, as round 1 found.
5. The long block: nothing in the amendment changes round 1's reading. The site was not built.
6. The table agrees with the three record pages and with the stored-format page, whose promise is a path from every released format to each later one.

**M5 (new, Medium). A default held by a constant that is no plain value is drawn as the constant's name, so the two retention times can change with no line changed** (decisions 6, 13 and 14). `log_lifetime` and `session_lifetime` on both faces are drawn `= LOG_LIFETIME` and `= SESSION_LIFETIME`. Each constant is `timedelta(days=365)` (READ, `src/vfs/call_log.py:85`, `src/vfs/session_records.py:62`), and neither name is on the page. Each changed to 30 days in a copy: no line removed, none added (EXECUTED). This is the very case decision 6 gives as its reason, and the table promises "the value of a default". Its sentence "Its own contents, where they matter, have lines of their own" is false here, and the amended decision 13, which lists what is on no line, does not name it. Round 1 said that only four names are printed for a value; that count missed these two. Consequence if built: a patch shortens how long the call log is kept, the test stays green, and a host that installs it loses records it was promised. It closes with this text, in place of the third bullet of decision 6:

> - A default that is a bare name, and not a plain value, is followed to the constant it names, in the source, and printed as what that constant is given: `timedelta(days=365)` for `log_lifetime`, `WireBudgets()` for `budgets`, `Path('/')` for `EdgeRow.path`. Otherwise a change of the constant would show nowhere. This is done for the default of an argument or a field, and not for an alias, so `GrantLevel = Rung` stays as written.
> - Any other value is printed as its source, such as `Narrowing.NONE` or `frozenset()`. What a class or an enumeration named there holds has lines of its own.

And in Tests, `test_a_change_shows_as_lines_that_name_it` gains the case "a constant of another kind that is a default changed, `timedelta(days=365)` to `timedelta(days=30)`". The bullet on names that begin with an underscore is still asked first. Tried in the draft: ten lines change, all to the form above but for the two aliases the text excepts, and no line stands twice (EXECUTED).

**M6 (new, Medium). The amended table lets a patch send a host's storage a value it has never seen** (decisions 14 and 15). Decision 15 now names two changes "that are safe elsewhere" and are additions in a host's class: one more type, and a default. A third is a new value in a list that an argument names. `SupportsPatternSearch.grep` takes `output_mode: GrepOutputMode` and `case_mode: CaseMode`, `SupportsHolds.holds` takes a `Rung`, and `SupportsAdmits.admits` takes the union `ChangingCall` (EXECUTED, the page). vfs hands `output_mode` on to the storage (READ, `src/vfs/base.py:3399`). A value added to `GrepOutputMode` shows as one added line under `vfs`, with nothing beside the protocol (EXECUTED), and the row "Add a value to a list, ... or a type to a union that has a name" says Yes for a patch. The row "Ask more of a protocol" says No and speaks of types alone. Consequence if built: a patch adds an output mode by the rule, and a host's storage answers it wrongly or raises. It closes with these texts:

> Decision 15, in place of "In such a class two changes ... leave out what it needs.": "In such a class three changes that are safe elsewhere are additions too: an argument that takes one more type, an argument given a default, and a new value in a list, or a new type in a union, that an argument is annotated with, such as a fourth `GrepOutputMode`. vfs may then pass what the host's method does not take, or leave out what it needs. So a patch that adds such a value passes it only to a storage that declares a trait for it, and refuses it with `vfs.unsupported` for any other before the storage is called."
>
> Decision 14, the third row: "Add a value to a list, such as an error kind, or a type to a union that has a name. A storage is passed one only where it declares a trait for it | Yes | Yes". The row on a host's protocol: "Ask more of a protocol, or of a base class, that a host implements: a method, an argument, or a type or a value an argument must take | No | Yes, listed as breaking".
>
> Decision 13, in the list left to a reader of the diff, after "a line added to a protocol or a base class that a host implements": "a value added to a list that such a protocol's argument names".

**L5 (new, Low). The list of what is on no line reads as whole, and is not** (decision 13, as amended). An option that took a value and becomes a switch, and a `TypedDict` whose keys become optional, each changed no line (EXECUTED). Whether an instance can be changed or hashed is not drawn either (INFERRED, from `PLUMBING_METHODS`). Fix text, in place of "On no line at all are what a trait asks ... and a change of what a call does.":

> Among what stands on no line at all are what a trait asks of a storage, `request_key` among it (`src/vfs/storage/protocol.py:1089`, READ), whether an option takes a value, whether a key of a `TypedDict` may be left out, whether an instance can be changed or hashed, and a change of what a call does.

**L6 (new, Low). Item 1 of the versioning page takes back two promises the amendment added** (decision 14). It says "Anything that is not on that page may change in any release". The versions of Python and Postgres, and the keys of an error's `data` that a page documents, are not on Public Surface, and the table and item 4 promise them. Part 10 quotes item 1 word for word under a test, so its two sentences stay. Fix text, a sentence after them, outside the quoted words:

> "Two things are promised here though that page does not list them: the versions of Python and Postgres a release serves, and the keys of an error's `data` that a page documents."

**L7 (new, Low). The maintainers' bullet is stricter than the rule it states** (decision 17, as amended). "So is any line added to a protocol or a base class that a host implements" makes an optional helper on `LocalEmbeddingProvider` a breaking change. Decision 15 binds only "what a subclass must write" of the two base classes. Fix text:

> "So is any line added to a protocol that a host implements, or to what a subclass of `LocalEmbeddingProvider` or `BundledRenderer` must write, and there an argument that takes more is one too."

Checked and found clean: every relative link of the spec opens a file (EXECUTED); the counts by module add up to the page; no test names the help text of `--leeway` (EXECUTED, by search); no new criterion reads a clock; the sixteen annotations and the one help text are in Scope; no statement, lock or stored column was added by the amendment.

Disposition of round 2, on 2026-12-25: every finding is taken. **M5** in decision 6 and Tests with the text given; the draft follows a constant, eight lines changed, and each lifetime set to 30 days now removes and adds one line on each face (EXECUTED, `probes/part-6/what_the_amended_draft_sees_after_round_2_output.md`); one small test is added, that an alias is not followed. **M6** in decisions 13, 14, 15 and 17 with the texts given, and wider in two ways found by reading the storage protocol: a value that an argument of type `str` is documented to take, such as a fifth method of `traverse`, and a new field on a class a host is handed, such as `ScopeChannel`, are bound as a new `GrepOutputMode` is; and a protocol with no traits waits for a minor release. **L5** in decision 13 with the text given, and one more kind that stands on no line, the words an argument of type `str` takes (EXECUTED). **L6** in decision 14, item 1, outside the words part 10 quotes, with one sentence more: a line stands for the name and for what its documentation says it does. **L7** in decision 17 as written, with the value or field of M6 beside it. No third round is held.

## Verdict

**Not yet: H1, and M1 to M4.** On the draft whose SHA-256 begins `8d7597e42bee`, over `0b0dbfda`. The form of the page, the one script and the table are sound, and each finding closes with text given above.

2026-12-25, round 2, on the draft whose SHA-256 begins `0eb1b44c8de2`, over `0b0dbfda`: **Not yet: M5 and M6.** Every finding of round 1 is closed. The two that stand, and L5 to L7, close with the text given above, and none needs a third reading.
