# Every op sits in one group in one order, and a storage implements small families and is mounted with `stat`, `ls` and `read` alone

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-4-spec-review.md) is answered in the text. Nothing in it is built. It is part 4 of [the plan](plan.md), which writes out spec 10 of [the ten specs that stand between the tree and 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves criterion 2 of story K9 of [the roadmap](../../context/standards/roadmap.md). It is converted from [the op groups](../2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order/spec.md), called the groups spec below, from [the protocol families](../2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze/spec.md), called the families spec, and from the three open choices of [the derived verbs](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), called the derived-verbs spec. It rests on no unbuilt work. It lands first of the plan's code parts.

READ marks a fact read in the tree at `0b0dbfda`. EXECUTED marks a fact a probe or a command answered. INFERRED marks reasoning.

## The outcome wanted

- **A storage author** writes three methods and an identity, and mounts the result. `ls`, `stat`, `read` and most lines of the shell work on it. A script stored on it runs by `exec` where its row carries the executable bit, and a file copies from it to another mount, because both are made of its `read`. Every other verb called within its mount is refused with `vfs.unsupported`, and the storage is not called; `accept_body` alone is `vfs.permission_denied` first, to any caller but the system.
- **A storage author who also stores files** adds `write`, `mkdir`, `delete` and `move`, and has a whole write family. No copy, trash or edge verb is needed to claim it.
- **A reader of `vfs.ops`** finds each of the 28 ops in exactly one of six named groups. `Op`, the table of rungs, the table of steps, the table of parameters and the four faces list the verbs in the one order the groups give.
- **A later verb** is registered in `Op`, one group and one family. A test names it when it is missing or out of place.

```python
class SnapshotStorage:
    name = "snapshot"
    description = "Read-only rows from a frozen snapshot"

    def capabilities(self): return frozenset({"stat", "ls", "read"})
    async def stat(self, *, path=None, paths=None, columns=None, authority=None): ...
    async def ls(self, *, path=None, paths=None, columns=None, authority=None): ...
    async def read(self, *, path=None, paths=None, columns=None, authority=None): ...

await fs.add_mount(SnapshotStorage(), "/docs", authority=SYSTEM)   # today a TypeError
(await fs.tree("/docs", authority=SYSTEM)).errors[0].kind          # vfs.unsupported
```

No verb changes its name, its arguments, its rows, its errors or its statements on a storage that implements every family. Every storage vfs ships does.

## Builds on

- **The plan's table of groups and families**, under "What each part owns". It fixes the six groups, the fifteen families, their order and their names. This part uses it and decides none of it again.
- **The plan's order.** This part "lands first of the code parts, because it moves whole methods", and "is built when no other pull request that touches `base.py` is open". Pull request 140 is open. Its branch `origin/perf/arch-3-path-ordered-search` changes `base.py`, `sync.py`, `session.py`, `sync_session.py`, `steps.py` and `storage/protocol.py` (EXECUTED, `git diff --stat origin/dev...origin/perf/arch-3-path-ordered-search`). So the build starts once that request is merged or closed, on the `dev` that follows it.
- **The plan's seam for `Op`.** "`Op` stays in `vfs.__all__`." `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER` "are in `vfs.ops` and outside `vfs.__all__`, so they are not the surface".
- **Built on `dev`:** the step classes and `STEPS` (`src/vfs/steps.py:793`), from which `PARAMS` is built (`src/vfs/params.py:157`); the storage dispatch in its own module (`src/vfs/storage/dispatch.py:29`); `exec`, `versions`, `accept_body` and `chmod` with their families.
- **The ruling of 2026-11-22** that `cli` is a front and no op, built as `FRONT_METHODS`.

## Terms

- *A group* is one value of `OpGroup`: what kind of fact an op touches.
- *A dispatch class* is one of the sets that decide how an op is routed and gated, such as `MUTATING_OPS`. It is a second axis and does not follow the groups.
- *The surface order* is the 28 ops in the order of the plan's table. `SURFACE_ORDER` holds it.
- *A face* is one of the four public classes `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession` and `Session`.
- *A family* is a storage protocol whose methods are ops. A storage has all of a family or none of it.
- *The minimum* is what `StorageBackend` asks of every mounted storage.

## What the code does today

The probes are [the order of each table and face](probes/part-4/what_order_each_table_and_face_lists_the_ops_in_output.md), [a storage of three methods](probes/part-4/what_a_storage_of_three_methods_is_answered_output.md), [the cost of a family check](probes/part-4/what_a_family_check_costs_output.md), [a regrouped copy of the tree](probes/part-4/regroup_a_copy_of_the_tree_output.md), [which verbs reach a storage that lacks them](probes/part-4/which_verbs_reach_a_storage_that_lacks_them_output.md) and [which test shows that a family asks for its own verbs alone](probes/part-4/which_test_shows_that_a_family_asks_for_its_own_verbs_alone_output.md).

- `Op`, `VERB_RUNGS` and the faces list the 28 ops in three different orders. `STEPS`, and so `PARAMS`, follows `Op`, and `tests/test_steps.py:94` holds it there. On the two asynchronous faces `cli` stands before `exec`, and on the two synchronous ones after it (EXECUTED).
- Six public methods of `AsyncVirtualFileSystem` that are no verb stand among its verbs: `shell_deadline_ms`, `hop_budget`, `keeps_homes`, `default_authority`, and the two of `LINE_METHODS`, `exec_takes_input` and `exec_streams`. The other three faces have none there (EXECUTED).
- `SupportsRead` holds `read`, `stat`, `ls` and `tree` (`src/vfs/storage/protocol.py:250`). `SupportsMutation` holds ten methods (`:325`). `StorageBackend` is `SupportsRead` with an identity (`:1011`). So a storage of three methods is refused at `add_mount` with `TypeError: storage must implement the read family (see vfs.storage), got SnapshotStorage` (EXECUTED).
- `_FAMILY_OPS` maps ten families to their ops, and `storage_ops` derives a storage's ops from it (`protocol.py:1259`, `:1273`). Fourteen more `Supports` protocols are no family.
- `dispatch_storage` checks the family before each call, but for the four read verbs, which the minimum covers (`src/vfs/storage/dispatch.py:39-49`).
- `Mount.caps` gates every verb before the storage is called, and `tree` over a parent already skips a mount that does not declare `tree` (`src/vfs/listing.py:465`, `:528`).
- Two verbs already reach a storage through its `read`. `capabilities()` adds `exec` wherever a mount serves `read` (`src/vfs/base.py:1695-1717`), and the kernel reads the script and runs it. A file copied from one mount to another is a `read` of the first and a `write` of the second, whether or not either declares `copy` (`src/vfs/pairs.py:1-12`). On the regrouped copy the storage of three methods was read once by an `exec` and twice by a copy out, and both succeeded (EXECUTED).
- Nothing in the kernel or the shell calls the verb `tree` but `tree` itself. The shell's `tree` program walks by `ls` (EXECUTED: on a storage without `tree` the line `tree /docs` exits 0 after one `stat` and two `ls`).
- The names `SupportsRead` and `SupportsMutation` stand in five files of `src/vfs`, in nine test files, and in one sentence of `documentation/reference/python-api/storage.md:32` (EXECUTED, a search).

## The problem

The write family follows the write gate, so it holds four kinds of verb: files, a copy, the trash and the edges. A storage that can keep files and has no trash and no graph cannot claim `write` without six methods it does not have. A stub in their place is a capability that lies.

The minimum asks for `tree`, which no caller inside vfs needs and which a small storage may not be able to answer cheaply.

After 0.1.0 a protocol can be added and cannot be renamed, split or removed without a minor release. So the families are drawn now or stay as they are.

The order is the lesser matter. Three lists of the same 28 names in three orders cost each reader a search, and nothing fails when a new verb is put anywhere at all.

## Decisions

### The groups and the order

### 1. `vfs.ops` gains `OpGroup`, `OP_GROUPS` and `SURFACE_ORDER`, directly under `Op`

They stand between `Op`'s docstring and `MUTATING_OPS`, since a derived constant sits under the name it comes from. They are exactly this, with a docstring under each:

```python
OpGroup = Literal["filesystem", "query", "history", "rights", "derived", "execution"]

OP_GROUPS: Final[dict[OpGroup, tuple[Op, ...]]] = {
    "filesystem": ("stat", "ls", "read", "write", "mkdir", "delete", "move", "copy", "chmod"),
    "query": ("glob", "grep", "search", "traverse", "mkedge", "rmedge"),
    "history": ("versions", "accept_body", "restore", "destroy"),
    "rights": ("grant", "revoke", "grants", "set_posture", "add_member", "remove_member"),
    "derived": ("tree", "edit"),
    "execution": ("exec",),
}

SURFACE_ORDER: Final[tuple[Op, ...]] = tuple(op for ops in OP_GROUPS.values() for op in ops)
```

No lookup from an op to its group is added, because nothing reads one. A group's name is documentation and freezes nothing, so none of the three joins `vfs.__all__`.

### 2. `chmod` sits in `filesystem`, after `copy`

It changes a stored fact of a file, its executable bit, and it is the last of that group because it is the one file verb a storage may lack for want of the bit. Its family stays `SupportsModes`. The plan rules it.

### 3. `Op`, `VERB_RUNGS` and `STEPS` are rewritten in the surface order, and each entry moves whole

`Op` is a `Literal` and cannot be derived, so it is spelled out and a test holds it. `PARAMS` is built from `STEPS` (`src/vfs/steps.py:836`) and needs no edit. No row of a parameter changes, which leaves part 5's rows as the plan gives them. `tests/fixtures/params/table.json` does not change (EXECUTED: `test_the_table_built_equals_the_frozen_table` passes on the regrouped copy).

The step classes above `STEPS` stay where they are in the file. Their order is read by nobody and is pinned by nothing.

### 4. A table looked up by op, and not listed, keeps its own order

These are `ANSWERS`, `OP_PATHS`, `REPLAY`, `RULES`, `VALUE_RULES`, `METHOD_ATOMICITY`, the default projections and the tables of the MCP server. Each is grouped by shape or by outcome, which serves its reader better. The list of tools served over MCP stays in alphabetical order: a list in group order would publish the groups to every client.

### 5. Each face defines its verbs in the surface order, then `cli`, under one banner a group

The banner's title is the group's name. In `base.py` it is `public methods — filesystem`, and so on for the six, as its banners read today. In `sync.py`, `session.py` and `sync_session.py` it is `filesystem`, and so on. The banner keeps each file's own form. The old banners `reads`, `mutations`, `find`, `find, execution`, `execution` and `grants` go.

`cli` is in no group. It stands under the `execution` banner, after `exec` and the helpers of `exec`.

### 6. A private helper moves with the verb it stands beneath, and four public methods move up beside `capabilities`

In `base.py` these follow their verb, in the order they stand in today:

| Verb | What moves with it |
|---|---|
| `restore` | `_route_restore_to` |
| `traverse` | `_walk`, `_refused_seeds` |
| `exec` | `_session_exec`, `exec_takes_input`, `exec_streams`, `_session_exec_streams`, `_exec_call`, `_exec_core`, `_bin_entry`, `_programs_elsewhere`, `_closed_run`, `_exec_script_streams`, `_exec_first_line` |
| `cli` | `_tool_cli`, `_run_cli_call`, `_session_cli`, `_with_saved_output` |

`shell_deadline_ms`, `hop_budget`, `keeps_homes` and `default_authority` say how the file system was built. They move, in that order, to directly after `capabilities`. The sections after the verbs, from `dispatch shapes` on, stay where they are.

So on every face no public member after the first verb is anything but a verb, `cli` or one of `LINE_METHODS`.

### 7. No body changes, and the build shows it

The commit that reorders the faces holds moves and banners alone. The check is mechanical: each member's own lines, with the banners taken out, are equal before and after. [The regrouping script](probes/part-4/regroup_a_copy_of_the_tree.py) makes that comparison in `reorder_face`. On a copy it moved the members of the four classes, 159, 67, 44 and 45 of them, with no body changed (EXECUTED). The script may be used to make the moves; its docstrings for the new families are placeholders and are not used. The files end 4, 8, 8 and 8 lines longer.

The work branch is three commits: the faces; then `ops.py` and `steps.py`; then the families. The pull request squashes them. Its description says that the first is moves alone, so that it can be read by itself.

### The families

### 8. The fifteen families are the plan's, and each lies inside one group

`SupportsRead` and `SupportsMutation` are deleted, with no alias. Seven names are new: `SupportsFileRead`, `SupportsFileWrite`, `SupportsCopy`, `SupportsEdges`, `SupportsTrash`, `SupportsTree` and `SupportsEdit`. Eight keep their names and their methods: `SupportsModes`, `SupportsPatternSearch`, `SupportsRankedSearch`, `SupportsTraversal`, `SupportsHistory`, `SupportsAcceptBody`, `SupportsGrants` and `SupportsExec`.

A family keeps its name when its methods do not change and takes a new one when they do. An old name with fewer methods would be a change of meaning that no import error shows.

Every method moves with its signature and its defaults as they stand on `dev` the day the part is built.

### 9. `StorageBackend` is `SupportsFileRead` with `name`, `description` and `capabilities()`

The arm for `tree` in `dispatch_storage` gains the check that the other optional arms have. A `tree` of the mount's own path has two refusals, and both are the ones a missing `glob` gets today. A `tree` of a parent skips the mount:

| Case | Answer | Storage calls |
|---|---|---|
| The storage does not declare `tree` | `vfs.unsupported` at the mount's path, "operation 'tree' is not declared by the storage mounted here" | none |
| It declares `tree` and has no such method | `vfs.unsupported` at the mount's path, "the storage does not implement 'tree'" | none |
| `tree` over a parent reaches a mount that does not declare `tree`, with depth left beneath it | The parent's rows and the mount's own row, `success` true, and one `info` record of kind `vfs.unsupported` at the mount | one `stat` of the mount's root |

Four cases stand beside the table:

- Where `max_depth` ends at the mount, its row is given and no record.
- Under `/trash` the answer has the mount's trash directory and the same record at the mount's path, and the storage is not called.
- A storage that declares `tree` and lacks it is a `warning` beneath a parent, as any mount that fails there is.
- A mount beneath one that withholds `tree` is still listed by a `tree` of a parent of both, and a `tree` of the withholding mount's own path is refused whole. This needs a storage that has `mkdir`: `add_mount` makes the directory of its mount point, so nothing is mounted beneath a storage of three methods.

The table and the four cases were EXECUTED on the regrouped copy, the four in [which verbs reach a storage that lacks them](probes/part-4/which_verbs_reach_a_storage_that_lacks_them_output.md). They are what `src/vfs/listing.py` answers today for a mount that withholds `tree`, and it is not edited. The minimum can shrink now and cannot shrink later without breaking a caller typed against it, and a minimum that is too small can only be mended by breaking every storage. The plan's choice 4 takes this side.

### 10. `require_storage` names the file read family

Its message becomes `storage must implement the file read family (see vfs.storage), got <class>`. It stays a `TypeError`. `_CALLED_MEMBERS` in `src/vfs/mounts.py:73` reads `SupportsFileRead` in place of `SupportsRead`. The three tests that match "read family" still match.

### 11. `_FAMILY_OPS` lists the fifteen families in the table's order

Each row holds its ops as a literal set, but for the three whose set has a name in `vfs.ops`: `MODE_OPS`, `ACCEPT_BODY_OPS` and `GRANT_OPS`. `MUTATING_OPS` is no longer read by `protocol.py`. `storage_ops` does not change.

The ops derived for every storage vfs ships and for every storage double of the tests are the ones derived today. No storage double holds a new writing family without having, or inheriting, all ten of the old one, and the doubles with `tree` have the other three reads beside it (EXECUTED, [which test classes hold a new family](probes/part-4/which_test_classes_hold_a_new_family_output.md)). `DatabaseStorage` goes on withholding what its engine cannot serve.

### 12. `protocol.py` is laid out by group

The order is: the types and constants that stand first today; one three-line banner for each of the six groups, titled `Filesystem families`, `Query families`, `History families`, `The rights family`, `Derived families` and `The execution family`; `The mount minimum`, with `StorageBackend`; `Protocols that are no family`, with the other fourteen protocols and their constants and types, in the order they stand in today; then `Target shaping` and `Capability self-derivation` as they are.

None of the fourteen changes its name or its methods, and one docstring gains a sentence. The first paragraph of `SupportsSessionChanges` ends with "Such a storage has the trash family too: a rewind that stops part way restores what its own steps deleted." The write family brought `restore` with `write` until now, and the split lets the two part (READ, `src/vfs/rewind.py:1157-1190`). `SupportsHolds` is not folded into `SupportsGrants`: a storage may keep grants and be unable to answer the question, and it is then refused by name today (`tests/base/test_mount_authority.py:395`).

### 13. The docstrings say what each family holds

| Family | What its docstring says |
|---|---|
| `SupportsFileRead` | "The file read family: what every storage has." Then the three paragraphs of `SupportsRead` as they are, with "`ls` of one path and `SupportsTree.tree`" in the first. |
| `SupportsFileWrite` | "The file write family: write a file, make a directory, delete and move." Then: "``delete`` takes a row out of the namespace. Whether it can be brought back is :class:`SupportsTrash`'s to say." |
| `SupportsCopy` | "The copy family. It is apart from the file write family, so a storage that cannot copy can still write." Then: "It copies within one mount. A file that crosses to another mount is read from the first and written to the second, and neither storage needs this family." |
| `SupportsEdges` | "The edge family: write and remove the edges a traversal follows. A storage may traverse edges it has no way to write, so this is apart from :class:`SupportsTraversal`." |
| `SupportsTrash` | "The trash family: bring a deleted row back, or remove it for good." Then the last paragraph of `SupportsMutation`, on the record of each change to the trash. |
| `SupportsTree` | "The tree family: a whole subtree in one answer." |
| `SupportsEdit` | "The edit family: replace text inside a file." |

The sentence that ties the family's boundary to the write gate goes with `SupportsMutation`. `StorageBackend`'s docstring says "The file read family is the *verb* minimum" and keeps the rest.

The module's docstring changes in three places. "Protocols are grouped by op family" becomes "Protocols are grouped into families, in the order of the groups in :mod:`vfs.ops`". The example becomes the class of the block at the top of this page, with the comment "the file read family = the verb minimum" beside its name. Its last line stays `fs = AsyncVirtualFileSystem(storage=SnapshotStorage())`, and the two calls of that block are left out.

One paragraph is added after the example: "A storage is asked only for the families it declares. Two verbs reach it through the families it has: ``exec`` of a stored script is a ``read`` of the script, which the :term:`kernel` then runs, and a ``copy`` of a file from one mount to another is a ``read`` of the first and a ``write`` of the second. Any other verb of a family it lacks, called within its mount, is refused and the storage is not called. The refusal is ``unsupported``, but for ``accept_body``, which is ``permission_denied`` to every caller but the system on any storage."

All 24 verbs beside the minimum and `exec` were called within the mount of a storage of three methods, by the system and by a named caller, and no call reached the storage (EXECUTED). Each was `vfs.unsupported`, but for `accept_body` by the named caller, which was `vfs.permission_denied`. That refusal comes before the mount is looked at (READ, `src/vfs/base.py:2855`), and `tests/base/test_authority.py:384` holds it today. "Within its mount" is meant: a move of a file or a copy of a directory to another mount is `vfs.cross_mount` whatever the storage declares, and the directory copy reads its source first (EXECUTED).

### 14. The docstring of `vfs.ops` states the two axes

One paragraph follows the list of dispatch classes: "A verb also sits in one group of :data:`OP_GROUPS`, which says what kind of fact it touches. The two do not follow each other: ``mkedge`` is a mutation in ``query``, ``restore`` a mutation in ``history``, and ``tree`` a read in ``derived``. The groups give the one order in which every table and every face lists the verbs." The paragraph on `cli` gains "and in no group". The docstring of `steps.py` says of a new verb "adding its name to `Op` and to one group of `OP_GROUPS`".

### What is not derived

### 15. No verb is derived for a thin storage in 0.1.0, and the three open choices are settled for the work that later adds it

The copy of a file across two mounts and the `exec` of a stored script, which the kernel makes from `read` and `write` today, stay as they are.

The derived-verbs spec left three choices. The plan rules each, and this is the record:

- **The traits are the one declaration of what a storage takes** beyond its verbs. No `features()` is added beside `traits()`. Two declarations of one fact can disagree.
- **The point reads stay the only requirement.** A consistent view over several reads, which a composed `tree` or `glob` would need, is not asked of every storage.
- **A snapshot, or an authorised write that commits a composed change whole, is a later optional protocol.** A storage that has it could then be served a composed `tree`, `glob`, `grep`, `copy` or `edit`. A storage that has not goes on answering `vfs.unsupported`.

Each is additive after 0.1.0: a new protocol, and a verb served where it was refused. The prototype of the derived-verbs spec showed why the verbs are not simply composed now. A walk by `ls` met a write between two levels and assembled a tree that no commit had held, and a listing left out a hidden child where the native `copy` refuses.

### 16. Of the two older specs, this is what is not carried over

- The size entry of `base.py`, in both: the size limit was removed by #128.
- The groups spec's decision 9, on `sweep`: the verb is `destroy` on `dev`.
- The scan for any later table that has a row for every op, in the groups spec's decision 15. Five such lookups keep an order of their own by decision 4 (EXECUTED), so the scan would hold the smaller part. The test names the four lists it holds.
- `SupportsRun`: the verb is `exec` and its family `SupportsExec`.

## Cost

No statement, lock, table or stored column is added on either engine. The counts of statements for a write, an index pass, a batch and a rebuild are untouched, and `SCHEMA_FORMAT_VERSION` stays at 45.

Per verb call, about 150,000 a day, a storage call makes one family check, as today, and `tree` makes one where it made none. A check makes 2 Python calls once a storage class has passed it. The first check of a class made 37 with the ten methods of `SupportsMutation` and makes 19 with the four of `SupportsFileWrite` (EXECUTED). So there is one check a call of a fixed size, and nothing grows with a batch.

`storage_ops` walks fifteen families where it walked ten, once for each call of `capabilities()`, which a mount makes when it is added or refreshed.

## Left as it is

- **The dispatch classes and the gates.** `MUTATING_OPS`, `READ_OPS`, `WRITE_GATED_OPS` and the rest keep their members, and so does every rung in `VERB_RUNGS`.
- **The two tool contexts.** `AsyncToolContext` and `ToolContext` in `src/vfs/tool_context.py` restate the 29 methods in today's order (EXECUTED). The plan gives this part four faces. See choice 1.
- **The internal classes that define the verbs**: `SessionGuard`, the shell's `Router`, `VerbHost` and `DatabaseStorage`. None is a page or a face.
- **The README's table of verbs**, with its four families Read, Find, Mutate and Execute. The README is part 10's. See choice 2.

## Tests

Written first. Before `ops.py` and `protocol.py` change, the two test modules fail to import the new names, and each new test of `test_dispatch.py` but the one marked fails at `add_mount` or at the missing check. Every assertion is a set, a tuple, a count or a state. No right changes, so no leak test applies.

**`tests/test_ops.py`**, under a new banner `The groups and the surface order`, with one module constant `REGISTERED_GROUPS` that holds the table of decision 1 as a literal:

- `test_the_groups_are_the_registered_table`: `OP_GROUPS` equals `REGISTERED_GROUPS`, in order, and `tuple(OP_GROUPS) == get_args(OpGroup)`.
- `test_every_op_sits_in_exactly_one_group`: `len(SURFACE_ORDER) == len(ALL_OPS)` and `frozenset(SURFACE_ORDER) == ALL_OPS`.
- `test_expected_vocabulary`, rewritten: the names in `REGISTERED_GROUPS` equal `ALL_OPS`. Its own literal of 28 names goes, so a later verb edits one list in this file.
- `test_the_vocabulary_lists_follow_the_surface_order[op|rungs|steps|params]`: `get_args(Op)`, `tuple(VERB_RUNGS)`, `tuple(STEPS)` and `tuple(PARAMS)` each equal `SURFACE_ORDER`.
- `test_each_face_lists_the_verbs_in_the_surface_order`, one case a face: the names of `face.__dict__` that are in `ALL_OPS | FRONT_METHODS` equal `[*SURFACE_ORDER, "cli"]`. A class's `__dict__` keeps the order of its file. The wrappers that the call log and the sessions put over the methods keep each name's place (EXECUTED, the second half of [the order probe](probes/part-4/what_order_each_table_and_face_lists_the_ops_in_output.md), on the copy).
- `test_no_other_public_member_stands_among_a_faces_verbs`, one case a face: every public name of `face.__dict__` from the first verb on is in `ALL_OPS | FRONT_METHODS | LINE_METHODS`.
- `test_a_group_is_not_a_dispatch_class`: `mkedge` is in `query` and `MUTATING_OPS`, `restore` in `history` and `MUTATING_OPS`, `tree` in `derived` and `READ_OPS`; `frozenset(OP_GROUPS["rights"]) == GRANT_OPS`.
- `test_the_group_names_are_not_exported`: none of the three new names is in `vfs.__all__`, and `Op` is.
- `test_the_shell_is_a_front_and_no_op` gains `"cli" not in SURFACE_ORDER`.
- `test_destroy_is_a_developer_plane_op_and_sweep_is_gone` reads `SupportsTrash` where it read `SupportsMutation`.

**`tests/storage/test_protocol.py`**. The double `ReadOnly` loses `tree`; a double `TreeReader(ReadOnly)` has it, and `PatternSearcher` and `Everything` extend `TreeReader`:

- `test_the_families_are_the_registered_table`, new: the names and ops of `_FAMILY_OPS`, in order, equal a literal of the plan's table. A later family edits this literal alone.
- `test_each_family_sits_in_one_group_in_the_surface_order`, new: each family's ops are a subset of one group; no op is in two families; the families' ops, each sorted by `SURFACE_ORDER` and joined in table order, are `SURFACE_ORDER`.
- `test_the_write_gate_is_the_union_of_the_writing_families`, new: each family with an op in `MUTATING_OPS` lies wholly inside it, and together they are `MUTATING_OPS`. It fails if `mkedge` joins `SupportsTraversal`.
- `test_storage_ops_derives_per_family`, amended: `ReadOnly` derives three ops, `TreeReader` four, `PatternSearcher` six.
- `test_the_file_write_family_needs_no_copy_no_trash_and_no_edges`, in place of `test_mutation_family_is_exactly_the_write_gated_ops`: a double with `write`, `mkdir`, `delete` and `move` derives seven ops and is none of `SupportsCopy`, `SupportsTrash`, `SupportsEdges` and `SupportsEdit`.
- `test_each_family_is_claimed_by_its_own_verbs_and_by_no_fewer[<family>]`, new, one case for each of the fifteen rows of `_FAMILY_OPS`: a double built with `type` that has the methods of that row and nothing else derives exactly the row's ops; the same double less any one method derives none. With `SupportsTrash` made to ask for `delete` too, or `SupportsEdges` for `write`, this form fails and the other assertions through `storage_ops` pass (EXECUTED, [the probe](probes/part-4/which_test_shows_that_a_family_asks_for_its_own_verbs_alone_output.md)).
- `test_families_are_all_or_nothing`, amended to `SupportsFileWrite`.
- `test_accept_body_family_is_independent_of_mutation`, renamed `test_accept_body_family_is_independent_of_the_writing_families` and amended to `SupportsFileWrite`.
- `test_storage_backend_minimum_is_the_file_read_family_plus_identity`, renamed from `..._the_read_family_plus_identity`: the double has no `tree` and is a `StorageBackend`; the same double without `ls` is not.
- `test_the_other_protocols_are_no_family`, new: the set of `Supports` classes in the module less those in `_FAMILY_OPS` equals a literal of the fourteen names.
- `test_the_old_family_names_are_gone`, extended: `SupportsRead` and `SupportsMutation`, spelled by joining two strings, are attributes of neither `vfs.storage` nor its `protocol` module, and stand as a whole word in no `.py` file of `src/` and `tests/`, `tests/fixtures/` left out, and in no `.md` file of `documentation/`.

**`tests/base/test_dispatch.py`**, with a new double `FileReadStorage` in `tests/support/base_doubles.py`. It is built from a mapping of file paths to text, a set of paths whose rows carry the executable bit, empty by default, and a set of declared ops that is `{"stat", "ls", "read"}` by default. It has the three methods and the identity alone, and it records each call's name:

- `test_every_guarded_funnel_arm_backstops_a_missing_family`, amended: the ops are `ALL_OPS - {"stat", "ls", "read"}`, 25 cases, over a `FileReadStorage` that declares every op.
- `test_a_storage_of_three_methods_is_mounted_and_read`, new: `add_mount` succeeds, the mount's `caps` are the three, and `ls`, `stat` and `read` answer its rows.
- `test_a_storage_without_tree_is_refused_tree_and_skipped_by_a_tree_above_it`, new: the first and third rows of the table in decision 9, with the calls counted, and `max_depth=1` over the parent, which gives the mount's row and no record.
- `test_a_storage_that_declares_tree_and_lacks_it_is_a_warning_beneath_a_parent`, new: the parent's rows, `success` true, and one `warning` of kind `vfs.unsupported` at the mount.
- `test_a_storage_of_three_methods_serves_exec_and_a_copy_out_by_its_read`, new: a named caller's `exec` of a stored script exits 0, and a `copy` of a file to the root mount succeeds, with `read` the only call of the storage in each; a `copy` within its mount is `vfs.unsupported` with no call.
- `test_a_file_is_copied_into_a_mount_that_writes_and_does_not_declare_copy`, new: the file lands, and a `copy` within that mount is `vfs.unsupported`. It passes before the change and holds the sentence in the docstring of `SupportsCopy`.
- `test_the_shell_walks_a_storage_without_tree`, new: the lines `tree /docs` and `ls -R /docs` exit 0 with the storage's names in their output, and the only calls are `stat` and `ls`.

**Changed, with no new assertion.** `tests/base/test_chmod.py:23` and `:60` read `SupportsFileWrite`. The docstring of `ReadFamilyStorage` says "the file read family and `tree`". The composite protocols of the storage contracts (`storage_contract.py`, `grants_contract.py`, `vid_contract.py`, `mode_contract.py` and `derived_contract.py` in `tests/support/`) name one shared protocol in place of `SupportsMutation`: `WholeFiles`, in the new file `tests/support/families.py`, which is `SupportsFileWrite`, `SupportsCopy`, `SupportsEdges`, `SupportsTrash`, `SupportsTree` and `SupportsEdit`. In `tests/support/oracles/derived.py` the definition of `tree` takes a `SupportsFileRead`, and `ReadWrite` is `SupportsFileRead` and `SupportsFileWrite`, which is all that `edit`'s definition calls.

**The engines.** The conformance suite in `tests/storage/test_conformance.py` runs with its node ids unchanged on memory, SQLite and Postgres, the last in CI on every supported version. That is the Postgres leg of this part.

On the regrouped copy `ty check src tests` reported three errors, each an import of `SupportsMutation` in a test file named above (EXECUTED).

## Scope

In:

- `src/vfs/ops.py`, `src/vfs/steps.py`
- `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`: moves and banners alone
- `src/vfs/storage/protocol.py`, `src/vfs/storage/dispatch.py`, `src/vfs/storage/__init__.py`, and `src/vfs/storage/slicing.py`, whose `read_through` takes a `SupportsFileRead`
- `src/vfs/mounts.py`: the import, `_CALLED_MEMBERS` and one message
- `documentation/reference/python-api/storage.md`
- the test files named above

Out:

- Every parameter row, argument check and answer: part 5.
- `owner_id` on rows, and `Principal.name`: parts 2 and 3.
- The page that lists the surface, the new families in it: part 6.
- A docstring for each restated verb: part 8.
- The sentence of the README that lists the families: part 10.
- The derived verbs themselves: [their own spec](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), after 0.1.0.
- The conformance tests split by operation: [their own spec](../2026-11-25-the-conformance-battery-is-split-by-kernel-operation-with-no-test-lost/spec.md), after 0.1.0.

## What the docs must say

- `documentation/reference/python-api/storage.md`, under "Writing a Storage Backend". The first two sentences become: "`StorageBackend` is what every storage backend has: a name, a description, `capabilities()`, and the three methods `stat`, `ls` and `read`. Every other verb is in a small protocol of `vfs.storage`, and a backend implements the ones it can serve." A table of the fifteen families and their verbs follows, in the plan's order, without the groups. After it: "A backend declares a verb in `capabilities()`, and `storage_ops(self)` gives the set its methods make up. A verb it does not declare is refused within its mount with `vfs.unsupported`, and the backend is not called, but for two: `exec` of a stored script reads the script, and a copy of a file to or from another mount is a read of one and a write of the other. `accept_body` is refused with `vfs.permission_denied` to every caller but the system, whatever the backend declares."
- No other page changes by hand. The generated reference pages follow the new order of each face, and `StorageBackend` is shown without `tree`.
- `scripts/docs.sh check` runs before the pull request, or in its CI, since docstrings and a page change.

## Earlier decisions this reverses

- **The family's boundary follows the write gate**, in the docstring of `SupportsMutation` and `test_mutation_family_is_exactly_the_write_gated_ops`. Reversed by decision 8.
- **The read family with `tree` is the minimum**, in the docstring of `StorageBackend`. Reversed by decision 9.
- **`chmod` was split from the mutations so that a storage with no executable bit is still "a whole mutating storage"**, in the same docstring. The split stays, and there is no such whole any more.
- **Criterion 2 of K9**, which names five groups and puts `cli` in `derived`. There are six, and `cli` is in none, by the ruling of 2026-11-22.

## Not checked

- `scripts/docs.sh check` was not run, so how the reference pages show `StorageBackend` and the reordered faces was not seen.
- The regrouped copy ran the test nodes listed in [its output](probes/part-4/regroup_a_copy_of_the_tree_output.md) and not the whole suite. The conformance suite ran one node there on SQLite and the same on Postgres 16.
- Pull request 140 was not merged into the copy. The names and counts of this page are those of `0b0dbfda`.
- No storage outside this repository was looked for. One that imports `SupportsMutation` gets an `ImportError`.
- The three-method storage was mounted beneath `/` and used once as the root storage, where `ls` answers and `tree` is refused. Sessions, tools and homes on such a root were not tried.
- A rewind that stops part way on a storage with no trash family was read and not run.

## Choices to confirm

1. **Whether the two tool contexts list the verbs in the surface order too.** Reorder `AsyncToolContext` and `ToolContext` here, or leave them. Taken: leave them. The plan fixes four faces, the order freezes nothing, and moving 58 methods more would make the first review larger. It can be done in any later release.
2. **Whether the README names the six groups.** Taken: no. It keeps Read, Find, Mutate and Execute, which it can change at any time.
3. **Whether `tree` leaves the minimum.** This is the plan's choice 4. Taken: it leaves now. Put back before the tag, it is one base class and one arm; after the tag it would break every storage without it.
4. **Whether a thin storage is ever served a composed verb without a new protocol.** Taken: no, by decision 15. The other side makes a consistent view part of the minimum, which would have to be settled before the tag, since it asks more of every storage.

## One line

The 28 ops sit in six groups in one order that every list and face follows, and a storage is mounted with `stat`, `ls` and `read` and adds the small families it can serve.
