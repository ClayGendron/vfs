# `/.vfs` is a directory on every storage, a wasm module is sniffed as `application/wasm`, and `/.agents` is an ordinary name

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 2 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from landings 2 and 3 of [the meta-root spec](../2026-11-25-the-meta-root-is-synthesized-and-refuses-every-write-beneath-it/spec.md), whose landing 1 is on `dev`; that spec was last checked at `d248d2a4`. Every claim about the tree below is read on `dev` at `c279eb26`, and every answer quoted from a run is from [the probe](probes/part_2_what_dev_answers_at_the_meta_root_and_beneath_agents.py), whose [output](probes/part_2_output.md) is beside it. The section "Decisions" says for each decision which decision of the source it carries, and the section "Earlier decisions this reverses" says what of the source is changed or dropped.

## The outcome wanted

An agent that runs `ls /.vfs` on any storage, fresh or full, at the root or at a mount, sees a directory that holds `trash`. `stat`, `ls` and `tree` agree about it, whole or a page at a time, and the answer costs no statement more than the same call at an absent path. The parts that follow have a directory to add `bin`, `mcp` and `skills` to. A `.wasm` core module written as bytes reads back `application/wasm`. `/.agents` means nothing special, and a developer who writes a skill says where it goes: `Skill(...).to_entries(at="/skills")`.

## Builds on

- **The refusal of every write beneath `/.vfs`**, landing 1 of the source, on `dev`: `check_reserved_path` refuses a path strictly beneath the meta root outside the trash region with "Cannot mutate beneath the reserved tree '/.vfs'" (`src/vfs/paths.py:909-935`). Run: a `write` at `/.vfs/bin/x` and at `/data/.vfs/bin/x` and a `mkdir` at `/.vfs/other` each answered `vfs.invalid` at the path named.
- **The trash view**, on `dev`: the head `/.vfs/trash` is answered by synthesis in each storage's own coordinates. The point read answers it without a row (`src/vfs/storage/backends/database/point_reads.py:228`), `ls` of it lists the deleted roots (`listings.py:284`), and the screen never fetches it (`reads.py:252`).
- **The bare row**, on `dev`: a row of `path` and `kind` and nothing else, which a `list` holder and a road directory are shown (`road_observation`, used at `listings.py:299` and `:747`).
- **The keyed page**, on `dev`: `keyed` merges extra rows under a page's frontier, and `_ls_page` already merges the trash head into a stored meta root's page (`listings.py:299-300`).
- **The grant verbs at a `/.vfs` path**, on `dev`: `set_posture` and `grant` at `/.vfs/bin` store a row in the root storage's grants table, and [the plan's probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md) shows three callers' rungs at `/.vfs/bin/publish` follow them.

## Terms

- **Meta root.** The path `/.vfs` in a storage's own coordinates: `/.vfs` on the root storage, `/data/.vfs` for a storage mounted at `/data`.
- **Head.** A name directly beneath a meta root. The **trash head** is `/.vfs/trash`.
- **Synthesized.** Answered by a read verb without a stored row.
- **Bare row.** A row that carries `path` and `kind` and nothing else.
- **Seam.** The methods a storage serves to the router. A caller of a face never holds it.
- **Road directory.** A directory a caller holds nothing at, shown bare because something beneath it is shown to that caller.

## What the code does today

Run on 2026-12-15 on the default file system with a second storage mounted at `/data`.

- **A meta root that stores nothing is not there.** As the system and as a named caller, `stat`, `ls`, `tree` and `read` of `/.vfs`, `ls /.vfs` with `limit=1`, `stat`, `ls` and `tree` of `/data/.vfs`, and a `glob` of `*` scoped to `/.vfs` each answered `vfs.not_found` at the meta root. `stat /.vfs/trash` answered a directory. `stat /.vfs/sessions` answered `vfs.not_found` at `/.vfs`, not at `/.vfs/sessions`.
- **Why, read.** `ls` answers a target that is neither shown nor on the caller's road as missing, and adds the trash head only to a meta root it found a row for (`listings.py:153-159` whole, `:289-300` paged). `tree` treats a missing target as a miss unless it is the trash head (`listings.py:222`). The miss ladder names the meta root a directory only on the trash side (`_VIEW_HEADS`, `descent.py:83`, read at `:458`), so on the live side `/.vfs` is the first missing component of `/.vfs/sessions`.
- **Who is shown the trash head.** Under a root posture of `none`, a named caller who holds nothing got a bare `/.vfs/trash` from `stat` and an empty `ls` of it, and `vfs.not_found` at `/.vfs`. A caller with no name got `vfs.unauthenticated` for each.
- **A face stores nothing beneath a meta root, and the seam still does.** The three writes through the face were refused. A write of `/.vfs/bin/x` sent to the mounted storage itself succeeded. After it `stat /data/.vfs` answered a directory, `ls /data/.vfs` answered `/data/.vfs/bin` and `/data/.vfs/trash`, `ls /data/.vfs` with `limit=1` answered `/data/.vfs/bin` and a next key, `tree /data/.vfs` answered `/data/.vfs/bin` and `/data/.vfs/bin/x` without the trash head, and `ls /data` answered no row.
- **`tree` and `ls` disagree at a stored meta root by a landed pin.** `tests/storage/database/test_reads.py:689-697` expects `ls /.vfs` to end with `/.vfs/trash` and `tree /.vfs` to leave it out, with the comment "tree of /.vfs walks the stored meta rows alone".
- **A wasm module is an octet stream.** `sniff_mime` of the eight bytes of a core module, `\0asm\x01\x00\x00\x00`, and of a component, `\0asm\x0d\x00\x01\x00`, each answered `application/octet-stream`, and a core module written with `data=` read back `application/octet-stream`. `_MAGIC` holds eight signatures (`src/vfs/models/media.py:95-104`) and `SNIFF_LENGTH` is 16 (`:105`).
- **`/.agents` is a reserved tree that nothing serves.** `AGENTS_ROOT`, `AGENT_FAMILIES`, `TOOL_MANIFEST` and `SKILL_MANIFEST` stand (`src/vfs/paths.py:60-63`), with `tool_path`, `skill_path`, `tool_manifest_path` and `skill_manifest_path` (`:673-695`) and the `/.agents` arm of `is_reserved_directory` (`:739-752`), which `parse_kind` asks (`:719`). Run: `is_reserved_directory` is true for `/.agents`, `/.agents/tools`, `/.agents/tools/word_count` and `/.agents/skills/pdf` and false for `/.agents/x`; a write of `/.agents/tools/word_count/TOOL.md` with `parents=True` succeeded as an ordinary file; a write of a file at `/.agents/tools` answered `vfs.invalid` with no path.
- **Three modules read the `/.agents` names.** `Skill.to_entries` takes no argument and projects beneath `/.agents/skills` (`src/vfs/skills.py:31`, `:192-211`); run, a skill named `pdf-processing` projected `/.agents/skills/pdf-processing` and its `SKILL.md`. The kind rule's docstring names the skeleton (`src/vfs/models/entry.py:192`). `check_session_id` refuses the id `.agents` as "the name of a mount's tools and skills" (`src/vfs/session_ids.py:21-31`, `:70`), a module built after the source was written; run, `.agents` and `.vfs` were refused and `.git` was lawful.
- **The README's block is landing 1's.** `README.md:134` reads "kept by vfs; nothing is written beneath it", and no line of the README names `/.agents` or `__meta__`.
- **No module is held at a line count.** A search of `tests/` and `scripts/` for the size baseline the source's decision 19 names found none.

## The problem

`/.vfs` is where vfs serves what it derives: the trash view today, and after this work a host's tools, a connected server's tools and the skills a host names. Today it is a directory only on a storage that was written to through its seam, so `ls /.vfs` on a fresh file system answers "not found" beside a trash head that `stat` says is there. Parts 4, 11 and 14 each add a head, and a head needs a parent that lists it. `tree` and `ls` disagree at the one meta root that does exist. A miss beneath the meta root names the meta root itself as missing, which tells an agent that `/.vfs` is absent when the absent thing is one name beneath it. A stored WebAssembly module carries no media type of its own, so a listing cannot tell it from any other bytes. `/.agents` is a second reserved tree with its own kind rules and no reader, and after part 4 a tool's address is `/.vfs/bin/<name>`, so nothing will ever read it. At the reference deployment the fix is paid on each agent's `ls /.vfs` and on each of about 1,050,000 file writes a day, so it must add no statement to either.

## Decisions

1. **`/.vfs` is a directory that every storage answers by synthesis, in its own coordinates.** `stat` of a meta root answers one bare row of kind `directory`. `read` answers `vfs.wrong_kind`, as for any directory. `ls` answers the trash head as a bare directory beside every row stored directly beneath the meta root that the caller is shown, in name order. This holds whether or not a row is stored at `/.vfs`. Where a row is stored there and the caller is shown it, or it is a road directory for the caller, it answers as today; every other caller, and every caller on a storage that stores none, gets the synthesized answer. Reason: the heads need one directory to be listed in, on a fresh storage as on a full one. Precedent: the trash head is answered this way (`point_reads.py:228`), and `_VIEW_HEADS` already names the meta root a directory for the trash side (`descent.py:83`). Carries the source's decision 1.
2. **The synthesized rows are shown to every caller the trash head is shown to, and they say nothing about what is stored.** The system and every named caller get the meta root and the trash head whatever they hold. A caller with no name is judged by the posture in force, as at any path, and is `vfs.unauthenticated` where that posture needs a name. A row stored beneath the meta root is shown or hidden by the caller's own rights. So a caller who holds nothing gets the same rows from a storage that stores a thousand rows beneath `/.vfs` as from an empty one. Reason: a constant row cannot leak, and a parent harder to see than its child would make the trash head unreachable by listing. Precedent: the named caller's bare `/.vfs/trash` under posture `none`, run above. Carries the source's decision 2.
3. **A synthesized meta root costs no statement.** When no row at `/.vfs` is shown to the caller and none is on its road, no stored row beneath `/.vfs` can be shown either: the seam's parent rule makes every stored row beneath it a descendant of a stored `/.vfs`, and a hidden directory with a shown descendant is on the road. So `stat`, `ls` and `tree` then answer from the point fetch they already run and issue no children or subtree statement. Where a row is stored and shown, the listing reads its children or its subtree as for any directory. Reason: a read costs in proportion to what it returns. Carries the source's decision 3.
4. **`ls /.vfs` and `tree /.vfs` page by the listing rules, and the trash head is a row of the page.** The head counts toward `limit`, can be the key, and is merged under the page's frontier by `keyed`. On a storage that stores nothing beneath `/.vfs`, `ls /.vfs` with `limit=1` answers `/.vfs/trash` with no next key, and `after="/.vfs/trash"` answers no row and no next key. Reason: a drained listing equals the whole listing, and a synthesized row must keep that. Precedent: `_ls_page` merges the head for a stored meta root (`listings.py:299-300`). Carries the source's decision 4.
5. **`tree /.vfs` answers the trash head as one bare row in path order, and never the trash view's rows.** A deleted row is listed at its own path, so the view is walked by `tree /.vfs/trash`. The pin at `tests/storage/database/test_reads.py:689-697` changes: `tree /.vfs` then answers `/.vfs/docs`, `/.vfs/docs/a.txt`, `/.vfs/trash`. Reason: a `tree` that is empty where `ls` shows a directory makes the two listing verbs disagree. At a meta root `tree` is therefore not `ls` repeated, by design: `ls /.vfs/trash` lists the deleted roots, and a `tree` composed from `ls` would walk into them. Carries the source's decision 5, and is choice 1.
6. **A miss beneath a meta root is named at its own first missing component.** `stat /.vfs/sessions` answers `vfs.not_found` at `/.vfs/sessions`, where it names `/.vfs` today. The live side of the miss ladder reads the meta root as a directory, as the trash side does (`descent.py:458`). Reason: the meta root exists by decision 1, and an error that names an existing directory as missing sends an agent to make it. Carries the part of the source's decision 19 that is a behaviour.
7. **`/.vfs` stays out of every listing and pattern match that does not name it.** `ls /`, `tree /` and an unscoped `glob`, `grep` or `search` answer as today: the meta filter of `liveness_filters` hides stored meta rows (`descent.py:394-408`), and the synthesized rows are stored nowhere a pattern reads. One answer changes: a pattern verb scoped to `/.vfs` probes its root with `stat`, which now finds a directory, so the `vfs.not_found` at `/.vfs` leaves its answer. Reason: a `tree /` that listed `/.vfs` would put the trash view's parent in every walk of a corpus. Carries the source's decision 6.
8. **The seam is not changed: a storage called directly still stores a row beneath `/.vfs`.** The refusal lives in the grammar the router runs. So "nothing is written beneath it" is a statement about every face, which is every door a caller has. Reason: the stored meta scope is a landed contract of the seam, pinned by `tests/support/storage_contract.py::StorageContract::test_default_enumeration_hides_the_meta_subtree` (`:2269`) and `::test_meta_addressing_serves_its_own_subtree` (`:2277`) and by the cursor row `test_the_trash_head_and_the_meta_root_page_too` (`tests/support/cursor_contract.py:234`); no part of this work stores a row there, since a tool's name and manual are in the process that registered it. Carries the source's decision 12, and is choice 2.
9. **A storage's meta root lists `trash` and what is stored, and no head of this work.** `bin`, `mcp` and `skills` are served by the router at the global root alone, by parts 4, 11 and 14, each of which adds its name to the root half of the pin in `tests/base/test_mounts.py`. `ls /data/.vfs` lists `/data/.vfs/trash` after every part. The name `run` is not reserved and no part serves it. Reason: a tool is registered with a file system and not with a storage, so a mount has none to list; and ruling 60 retired `/.vfs/run`, which the source reserved a head for. Decided here; the source's "Not checked" left open which heads the root lists.
10. **A wasm core module is sniffed as `application/wasm`, and a component is not.** `media.py` gains `WASM: Final = "application/wasm"` beside `PDF` and `ZIP`, and `_MAGIC` gains the row `(b"\0asm\x01\x00\x00\x00", WASM)`. The signature is the four magic bytes and the four version bytes of a core module, so a component, whose header is `\0asm\x0d\x00\x01\x00`, keeps its declared type or `application/octet-stream`. Magic outranks the declared type and the extension, as for every signature (`media.py:108-127`). No renderer claims the type, so the index pass settles the row as unsupported, as it does an octet stream. A row written before this lands keeps its type until it is written again. Reason: a listing can then tell a stored program from other bytes. The type describes a row and is never the test of what may run: part 8 and spec 6 read the first eight bytes of the body. Carries the source's decision 15.
11. **`/.agents` is an ordinary name.** `AGENTS_ROOT`, `AGENT_FAMILIES`, `TOOL_MANIFEST`, `tool_path`, `skill_path`, `tool_manifest_path` and `skill_manifest_path` leave `paths.py` with their banner, and so does the `/.agents` arm of `is_reserved_directory`, which is then true for `/` and `/.vfs` alone. `SKILL_MANIFEST` moves to `skills.py`, its only user. A path beneath `/.agents` then takes the ordinary rules: `parse_kind` of `/.agents` is `file`, as it is of `/.git` today, and a directory there is a directory because it was made one. The module docstring of `paths.py` and the docstring at `models/entry.py:192` lose their `/.agents` lines. Reason: a reserved tree with no reader is a rule every path check pays for and nobody uses; a stored `TOOL.md` stays an ordinary file that `search` ranks wherever it is stored. Carries the source's decision 16.
12. **The session id `.agents` is lawful.** `_RESERVED_IDS` of `src/vfs/session_ids.py` keeps `.vfs` and loses `.agents`, and the docstring of `check_session_id` and the two docs lines that list the refused ids follow. Reason: the id was refused because a storage mounted at `/tmp` would read `/tmp/.agents` as its own reserved root, and after decision 11 no storage reserves it. The session branch holds the same lines at `840e4a40`; whichever lands second takes the one-line change. Decided here; the source predates the module.
13. **`Skill.to_entries` takes the container as a required keyword, `at`.** The signature is `to_entries(self, *, at: str) -> list[Entry]`. `at` passes the `Path` gate, so a structurally bad container raises `ValueError`. The unit is `<at>/<name>` with `kind="directory"`, the manifest `<at>/<name>/SKILL.md`, and each resource beneath the unit. The explicit kind matters once the unit rule is gone: a skill named `readme` would otherwise read as a file. The argument is required because no default container exists once `/.agents` is gone; a default can be added later without breaking a caller, and a default once shipped cannot be taken back. A container beneath `/.vfs` is refused by the write that follows, by the grammar on `dev`. Reason: part 14 reads a skill from a container the host names, by a file at `<container>/<name>/SKILL.md`, which is the manifest this projection writes at `at=<container>`. Carries the source's decision 17.
14. **The lint holds the `/.agents` namespace out of the tree and bans no word a later part needs.** The whole-tree lint holds `.agents`, `AGENTS_ROOT` and `AGENT_FAMILIES` out of `src/` and the README. The five helper names decision 11 deletes are pinned as absent from `vfs.paths` alone, by a test beside the grammar's. Reason: parts 4 and 14 may name a `tool_path` or a `skill_path` of their own for a served path, and a ban on those words across `src/` would turn their builds red over a name that has nothing to do with `/.agents`. Carries the source's decision 21, and is choice 3.
15. **No row is migrated.** A database written before this lands may hold rows beneath `/.agents`; each is an ordinary row after decision 11. Reason: the design is unreleased and has no users to migrate. Carries the source's decision 14.
16. **The work lands as two pull requests, in either order.** The first is decisions 1 to 9: the meta root. The second is decisions 10 to 15: the media type and `/.agents`. Each is green alone and neither reads the other. Reason: the first needs the conformance rows on both engines, and the second changes no storage. Carries the source's landings 2 and 3.

## Cost

| Addition | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The synthesized meta root in `stat`, `ls` and `tree` | per verb call that names a meta root | of about 150,000 calls a day, only those at `/.vfs`; zero statements added, by decision 3 | the point fetch the verb already runs; one or two constant rows |
| The trash head in a page | per page of a meta root | one row merged by `keyed` | at most `limit + 1` rows sorted, as every page |
| One entry in the live map of kinds | per verb call with a miss | one dictionary entry | constant |
| One 8-byte prefix comparison in `sniff_mime` | per file write with a bytes body, about 1,050,000 writes a day at most | nine signatures where there were eight | `_MAGIC` is a constant tuple, read within `SNIFF_LENGTH` |
| The entries `to_entries` builds | per skill written | two entries and one for each resource, as today | the write that follows rides the chunked builders |

Removed: the `/.agents` arm of `is_reserved_directory`, which every `parse_kind` runs. No statement is added to any read or write. No `IN` list, bulk insert or bulk update is added, so no chunk size is introduced and neither engine meets a new cap. No lock is taken and nothing is written by a read, so no read waits on a writer. The source counted, on SQLite as the system after one warm call, five statements for `stat`, `ls` and `tree` of an absent path and of `/.vfs` on a storage that stores nothing there; that count was taken at `27f3d24d` and was not taken again on `dev`.

## Left as it is

- **The refusal of a write beneath `/.vfs`**, its kind, its words and the path it names: landing 1, on `dev`.
- **The storage seam's stored meta scope**, `liveness_filters(include_meta=)` and the meta admissions of the glob gates (decision 8).
- **`classify_miss` and `classify_misses`** (`descent.py:91`, `:119`): the write path's parent rule keeps reading stored rows, so a seam write beneath a meta root that stores no row still needs `parents=True`.
- **The mount path rule** that refuses a `.vfs` segment (`src/vfs/mounts.py:197`): it already keeps every mount out of a meta root.
- **The grant verbs at a `/.vfs` path**, which are not mutations and are never asked of the grammar.
- **`exec` at a path beneath `/.vfs`**, which is not a mutation and is judged by no grammar; part 5 routes it.
- **The session id `.vfs`**, which stays refused.

## Tests

Each is written first and seen failing, except those marked as a pin of behaviour that holds today. Counts and states, never clocks. A conformance row runs on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set.

The meta root:

- A storage conformance row, in `tests/support/storage_contract.py`: on a storage that stores nothing beneath `/.vfs`, `stat /.vfs` answers one row of kind `directory` with no `version`, `read /.vfs` answers `vfs.wrong_kind`, `ls /.vfs` answers exactly `/.vfs/trash`, and `tree /.vfs` answers exactly `/.vfs/trash`. With `/.vfs/docs/a.txt` stored through the seam, `ls /.vfs` answers `/.vfs/docs`, `/.vfs/trash` and `tree /.vfs` answers `/.vfs/docs`, `/.vfs/docs/a.txt`, `/.vfs/trash`.
- A grants conformance row, in `tests/support/grants_contract.py`: under root posture `none` with a thousand rows stored beneath `/.vfs`, a named caller who holds nothing gets from `stat`, `ls` and `tree` of `/.vfs` exactly what the same caller gets from an empty storage; a caller with no name gets `vfs.unauthenticated`; a caller granted `read` at `/.vfs/docs` gets `/.vfs/docs` and its rows beside the trash head.
- A cursor conformance row, in `tests/support/cursor_contract.py`: `ls /.vfs` and `tree /.vfs` with `limit=1` each answer `/.vfs/trash` with no next key, and with `after="/.vfs/trash"` answer no row; with `/.vfs/notes` holding three files and `/.vfs/zz.txt` stored through the seam, `ls /.vfs` and `tree /.vfs` drained at limits 1, 2 and 50 each equal the whole listing, the head included once. `test_the_trash_head_and_the_meta_root_page_too` stays unchanged and passing.
- `tests/storage/database/test_reads.py::test_the_trash_view_sits_beside_other_meta_children` expects `/.vfs/trash` last in `tree /.vfs`, by decision 5.
- `tests/storage/database/test_reads.py`, a statement count: on SQLite with the statement spy of `tests/support/statements.py`, after one warm call, `stat`, `ls` and `tree` of `/.vfs` on a storage that stores nothing there, whole and with `limit=1`, each issue exactly as many statements as the same call at an absent path.
- `tests/storage/database/test_reads.py`, the miss: `stat /.vfs/sessions` answers `vfs.not_found` whose path is `/.vfs/sessions`, and `stat /.vfs/sessions/x` names `/.vfs/sessions`.
- `tests/storage/database/test_writes.py::test_nothing_is_written_into_the_trash_view` (`:676`) drops its last assertion, that `stat /.vfs` fails (`:684`).
- `tests/base/test_mounts.py`, the pin later parts extend: on a fresh root with a storage at `/data`, `ls /.vfs` answers exactly `/.vfs/trash`, `ls /data/.vfs` exactly `/data/.vfs/trash`, and `stat` of each meta root answers kind `directory`. The root half is exact, so a part that adds a head turns it red until the name is added.
- A pattern test beside the existing glob tests: `glob("*", paths=("/.vfs",))` on a fresh file system answers the row `/.vfs` and no `vfs.not_found`; `glob("**")` with no scope, `ls /` and `tree /` answer no row at or beneath `/.vfs`, a pin of behaviour that holds today.
- A face test, a pin of behaviour that holds today: with the meta root synthesized, a `write` at `/.vfs/x` is still `vfs.invalid` and issues no statement.

The media type, `/.agents` and the skill:

- `tests/models/test_media.py::test_magic_decides_the_family_over_any_declaration` (`:41`) gains the core module; a new test has a component's head answer the declared type, and `application/octet-stream` with none.
- `tests/storage/database/test_writes.py`: a core module written with `data=` reads back `mime_type` `application/wasm`.
- `tests/test_paths.py`: `is_reserved_directory` is true for `/` and `/.vfs` and false for `/.agents`, `/.agents/skills` and `/.agents/skills/pdf-processing`; `parse_kind` of `/.agents` is `file`; `TestAgentNamespace` (`:1041`) is deleted; and `vfs.paths` has none of the five helper names.
- `tests/test_session_ids.py`: `check_session_id(".agents")` returns the id, and `.vfs` is still refused.
- `tests/test_skills.py::TestToEntries` (`:122`) passes `at="/skills"` and expects paths beneath it; a skill named `readme` projects `/skills/readme` with kind `directory`; `to_entries()` with no argument raises `TypeError`; `at="skills"` projects beneath `/skills` and `at="/a/../b"` beneath `/b`, as `Path` normalizes each today; and a container holding a null byte raises `ValueError`.
- A face test: the entries of a skill at `at="/skills"`, written with `parents=True`, leave `stat /skills/readme` a directory; the same skill at `at="/.vfs/skills"` is refused `vfs.invalid`.
- `tests/models/test_models.py`: the tests of a tool's and a skill's unit directory beneath `/.agents` are deleted, and the reserved-directory test keeps `/.vfs` alone.
- `tests/lint/test_code_shape.py`: no file under `src/` and no line of `README.md` holds `.agents` or the whole words `AGENTS_ROOT` or `AGENT_FAMILIES`.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`, because docstrings of `vfs.paths`, `vfs.skills` and `vfs.session_ids` change; and the Postgres leg through the `db_test` skill for the first pull request.

## Scope

In: `src/vfs/storage/backends/database/listings.py`, `point_reads.py`, `reads.py` and `descent.py`; `src/vfs/paths.py`; `src/vfs/models/media.py`; `src/vfs/models/entry.py` (one docstring); `src/vfs/skills.py`; `src/vfs/session_ids.py`; `README.md` (one line); and the test files named under Tests.

Out, and where each goes:

- The heads `bin`, `mcp` and `skills`, and what is listed in each: parts 4, 11 and 14.
- Whether a stored row is a runnable module: part 8, which answers 126 for one, and spec 6, which runs it.
- Refusing a write beneath `/.vfs` at the seam, and removing the stored meta scope: a ruling on choice 2.
- A storage that is not the database storage. A third party's storage answers its own meta root or does not; the conformance rows are what it is held to, and the kernel synthesizes nothing for it.
- A `/.vfs/mounts` view of the mount table: after 0.1.0.

## What the docs must say

- The module docstring of `vfs.paths` and the docstrings of `is_reserved_directory` and `parse_kind`: `/.vfs` is a directory every storage serves, the trash view is its one head on a storage, and `/.agents` is not reserved.
- The docstrings of `ls_rows` and `tree_rows` (`listings.py:81`, `:183`): the meta root is synthesized and its trash head is a row of a page.
- The table of `sniff_mime`'s module: a core module is `application/wasm`.
- The docstrings of `vfs.skills` and `Skill.to_entries`: the container is the caller's.
- The docstring of `check_session_id`, `documentation/reference/planned-api/sessions-and-turns.md:206` and the same list at `documentation/how-to/keep-a-session-for-each-conversation.md`: `.agents` leaves the refused ids.
- `README.md:134`: "on every storage; nothing is written beneath it".
- `documentation/reference/glossary.md`, the entry for the trash (`:326`): the view's parent, `/.vfs`, is a directory `ls` lists.

## Earlier decisions this reverses

- **The landed pin of `tree /.vfs`** at `tests/storage/database/test_reads.py:689-697`, by decision 5.
- **The source's decision 19, in its counts.** It held `base.py` and `reads.py` at stated line counts. No baseline stands on `dev`, and ruling 74 of 2026-12-06 made a module's count an indicator; only the behaviour of that decision is carried, as decision 6.
- **The source's decision 18 and its landing 2 wording of the README** are carried as one line; the block itself is on `dev`.
- **The source's decision 20** named the verb `run`; the verb is `exec` on `dev`, and what it answers beneath `/.vfs` is part 5's.
- **The source's reserved head `run`**, by ruling 60 and decision 9.
- **The refused session id `.agents`** (`src/vfs/session_ids.py:29-31`), by decision 12.
- **`Skill.to_entries()` with no argument**, by decision 13.

## Not checked

- No test was run and nothing was built. The conformance rows are specified from the probe on the memory storage and from reading; the Postgres leg was not run.
- The statement count of decision 3 was not taken on `dev`. The source's count of five is from `27f3d24d`.
- The line numbers in `listings.py`, `reads.py`, `point_reads.py` and `descent.py` are those of `dev` at `c279eb26`; the source's own numbers are older and were not used.
- Which tests seed a row beneath `/.vfs` through the seam and read `tree /.vfs` was found by reading two files, not by a red run.
- What `parse_kind` answers for `/.agents` once the arm is gone was not run, since the arm stands; run today, `parse_kind` of `/.git`, `/.bashrc` and `/.env` is `file`, which is the ordinary rule it will take.
- The session branch was read at `840e4a40` for `session_ids.py` alone.
- No spec review was run on this part.

## Choices to confirm

1. **Does `tree /.vfs` list the trash head?** The side taken: as one bare row (decision 5). It costs no statement and makes `tree` agree with `ls` at depth one. The other sides: leave `tree /.vfs` listing stored rows only, so it is empty on a fresh storage where `ls` shows `trash`; or list the head and every row of the trash view.
2. **Is a write beneath `/.vfs` refused at the router's grammar only, or at the seam too?** The side taken: the grammar only (decision 8). It leaves every landed pin of the seam true and is tightened later by one branch. The other side refuses at the seam and removes the stored meta scope with its tests.
3. **Does the lint ban the deleted helper names across `src/`?** The side taken: it bans the namespace string and its two constants, and pins the five helper names as absent from `vfs.paths` alone (decision 14).
4. **Is the session id `.agents` lawful once `/.agents` is ordinary?** The side taken: it is (decision 12). The other side keeps it refused by a literal, for a reason that no longer holds.

## One line

Every storage answers `/.vfs` as a directory that lists `trash`, at no statement's cost and the same for every caller; a core WebAssembly module reads back `application/wasm`; and `/.agents` reserves nothing, so a skill is projected where its author says.
