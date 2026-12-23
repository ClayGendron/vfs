# A host that closes its root leaves no earlier caller standing in it

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It was checked against the branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `83ef6963`, which is not yet on `dev`; `dev` stands at `29591618`. It rests on that branch landing: the paths `/bin`, `/mcp`, `/home` and `/trash`, and the pages it corrects, are that branch's. Every `path:line` below is at `83ef6963`. It serves no roadmap story by number.

## The outcome wanted

A host closes its root with one call, `set_posture("/", "none")`. From then on no caller that used the file system earlier can read, write, grant, open a tool or remove a mount, except where the host gave that right.

On a new file system this holds for rights by itself. While the root is open, a caller may write files, and may not leave a grant or a posture. Nothing beneath `/mcp` is opened by a posture or a grant made there by anyone but the system.

Files made while the root was open still belong to their makers. One call of the system, `remove_owner("/")`, ends that, for live files and for deleted ones.

On a file system that an older version left open, one listing shows every grant and every posture in every mount, and two verbs clear each row it shows. No SQL is needed, no mount is removed, and a root in memory can be checked too.

It is seen in one leak test: a caller tries every way listed under "What the code does today" on an open root, the host closes the root, and the caller reads nothing and runs nothing.

## Builds on

- The branch `a-tool-is-a-file-a-grant-names-and-exec-runs`, open, not on `dev`. [Its plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) and [the rebuild that stores a tool's manual](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/spec.md) put `/bin` and `/mcp` at the root. It must land first.
- [What the review of that branch ruled and left](../2026-12-22-what-the-review-of-the-tool-branch-ruled-and-left/spec.md), on the same branch.
- [`add_mount` takes a posture](../2026-11-18-add-mount-takes-a-posture/spec.md), built. Decision 2 changes who may use that argument on a storage that is open.
- [A rights change leaves a history row in its own transaction](../2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md), built. Decision 5 adds one verb to that history.
- [A readable row reports its owner](../2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id/spec.md), specified and not built. This work does not wait for it. That work shows an owner; this one removes it.
- Build order: decisions 1 and 2 first, since they stop new rows from being left. Then 3 and 4, which find and clear old rows. Then 5, then 6. Each can land alone.

## Terms

- **Grant**: a stored row that gives one principal, a caller or a group, a level at a path and beneath it.
- **Posture**: the stored row of everyone, `*`, at a path. The deepest posture above a path decides what everyone holds there.
- **Open root**: a file system whose posture at `/` is `read_write`, which is how one starts.
- **Standing**: a grant, a posture or an ownership that gives a caller a right after the host has closed the root.
- **Owner**: the named caller stored on a file it created. An owner may read, overwrite, edit and delete that file at any level.
- **Shadowed row**: a grant or a posture in a storage, at or beneath a path where another storage is now mounted.

## What the code does today

Facts marked "run" were executed on SQLite or in memory with [the probe](probes/what_an_open_root_leaves_standing.py); [its output](probes/what_an_open_root_leaves_standing.out) is beside it.

- **A root starts open.** A storage plants `read_write` for everyone at `/` on first touch (`src/vfs/storage/backends/database/engine.py:181`, `:743-744`; `src/vfs/storage/backends/database/rights.py:1551-1560`). The constructors of `SQLiteStorage` and `PostgresStorage` take `posture=`, and `posture="none"` plants a closed root (`src/vfs/storage/backends/sqlite.py:97`, `src/vfs/storage/backends/postgres.py:106`). Run: on such a storage a named caller's first `grant` and first write are refused. `InMemoryStorage` takes no such argument (`src/vfs/storage/backends/memory.py:71-82`).
- **An open posture lets anyone change rights.** `grant`, `revoke` and `set_posture` need `read_write` (`src/vfs/ops.py:382-384`). The gate passes where the level comes from everyone's posture (`rights.py:1243-1247`, `src/vfs/storage/grants.py:539-544`). Run: a named caller, and a caller with no name, each granted and set a posture at `/`, `/reports`, `/mcp` and `/mcp/maps`.
- **Those rows outlive the close.** Run: a named caller granted itself `read` at `/mcp/maps`; the host closed `/` and `/mcp` and connected the server; that caller ran the server's tool. Run: a caller with no name set `read` at `/mcp/maps/tools/geocode`; after the same close, everyone ran the tool, callers with no name included.
- **`/bin` is held and `/mcp` is not.** The root storage cuts every caller but the system to `read` at and beneath `/bin` and `/mcp` (`src/vfs/storage/protocol.py:847`, `rights.py:557-558`). The rights of `/mcp` are stored at `/.vfs/mcp`, which that cut does not reach (`src/vfs/base.py:4980-4984`, `documentation/reference/access-levels.md:71`).
- **`/home` takes no posture but the system's** (`src/vfs/base.py:4952-4959`). `/tmp`, `/trash`, `/dev` and `/proc` take no right at all (`src/vfs/base.py:4946-4951`, `:4960-4970`). `add_member` is the system's alone. All run.
- **No verb lists what lies beneath a path.** `grants(path)` answers the rows at a path and above it (`rights.py:1384-1419`). Run: `grants("/mcp")` did not show the row planted at `/mcp/maps`. The SQL query the pages give needs a database, so a root in memory has none.
- **A posture is reset and never removed.** Run: `revoke` of `*` is `vfs.invalid`, and a posture set to `none` stays as a row at `none`.
- **The maker of a file stays its owner.** The owner is written when a row is created (`src/vfs/storage/backends/database/writes.py:1391`) and is not among the columns an overwrite changes (`writes.py:141-160`). Run: after the system overwrote, edited, copied over with `replace=True`, or moved a caller's file, that caller read the new content under a closed root. The host deleted one, and the maker restored it. A system write that named another owner left the first.
- **A mount hides rows of the storage above it.** Run: a caller granted itself `read_write` at `/data`; the host mounted a storage there and closed the root. `grants("/data")` and `revoke` reached the mounted storage and not the row; the `revoke` answered success with a warning. The caller then updated and removed the mount. A caller with no such row was refused. The right to change a mount is asked of the storage above it (`src/vfs/base.py:6252-6257`, `src/vfs/mounts.py:476-495`).
- **Another's home is open until `/home` is sealed.** Run: a named caller granted itself `read_write` at `/home/ann` before anyone had written at `/home`. Once a home stood there, the caller made a file in it, and after the grant was revoked it read what the owner of the home wrote to that file. Once `/home` is sealed, which the first attempt of a caller to write there does, the same grant is `vfs.not_found`.

## The problem

A host has to clear by hand what it could not see being made. `documentation/how-to/take-vfs-to-production.md:104-141` gives the procedure: set postures to `none`, revoke grants, run a query, repeat, look for owned files in SQL, delete each, destroy each copy in the trash, write each again, and do all of it before mounting. `connect-an-mcp-server.md:28-40` and `give-each-caller-a-home.md:38-73` repeat parts of it.

Each step that is missed is silent. The file system answers every call as if it were closed. At the reference deployment 1,000 people and their agents share one file system, and a connected server is called with a credential of the host's, so one missed row gives a caller the host's reach into another system.

## Decisions

1. **`grant`, `revoke` and `set_posture` at or beneath `/mcp` are the system's alone.** Any other caller is `vfs.permission_denied` at the path, with the detail "a right at or beneath /mcp is changed by the system alone". The check stands in `_route_grant` beside the one for a posture at `/home` (`src/vfs/base.py:4952-4959`), and holds for the root's own `/mcp`. The stored spelling `/.vfs/mcp` is no path of a call: a face answers `vfs.invalid` there already, and that was run. `grants("/mcp")` still answers as today. Reason: the kernel owns `/mcp`, and only the host knows whose credential a server is called with. Precedent: `/bin`, where no caller but the system changes a right. Whether a host may hand this on is under "Choices to confirm".

2. **Everywhere, `grant`, `revoke` and `set_posture` need `read_write` that a grant gives, and never a posture.** The grant may be the caller's own or its group's; the grant a caller has at its own home counts. A named caller who holds `read_write` only by a posture is `vfs.permission_denied`, with the detail "a right is changed by a caller a grant gives read_write, and a posture gives none". A caller with no name is `vfs.unauthenticated`. A path hidden from the caller stays `vfs.not_found`, with no detail. The system is not asked.
   - Reason: a refusal can be loosened in a later version, and rows made under a loose rule cannot be told from wanted ones. An open posture says that everyone may work on the files. It does not say that everyone may decide who works on them after it is closed.
   - Precedent: on POSIX, permission bits that let everyone write a file let only its owner or a privileged process change those bits.
   - `grant_refusal` (`rights.py:1208-1250`) judges these three verbs by the caller's own spans alone. The check for a narrower posture beneath (`rights.py:1746-1797`) stays. The verbs and the proofs that share that gate (`src/vfs/storage/backends/database/judgements.py:416-485`) keep giving one answer.
   - While a posture change is being applied, its row joins every caller's spans (`rights.py:549-554`). The gate of these three verbs is compiled without those rows, or a posture on its way to `read_write` would pass for a grant.
   - `holds`, which judges a mount change, keeps today's rule (`src/vfs/storage/backends/database/rights_reads.py:66-76`).
   - `add_mount(..., posture=)` sets the posture as its caller (`src/vfs/mounts.py:616-645`). On a storage that is open, that caller is now the system, or the posture is the one everyone already holds.

3. **A root starts open, as today, and says so once.** The first call of a named caller, other than the system, that reaches the root storage while everyone holds `add` or above at `/` logs one `WARNING` on the logger `vfs.authority`: "the root is open: every caller may write at /, and owns what it creates. Close it with set_posture('/', 'none') or make the storage with posture='none'". It is looked for once in the life of a file system, with one read of the posture at `/`. A caller with no name and the system log nothing, so the first example of the README and the first tutorials stay silent. A read that fails logs nothing and changes no answer. Reason: with decision 2 the open root leaves no rights behind, so the default costs a host only files, and decision 5 clears those. Precedent: `_check_shadowed_views` (`src/vfs/base.py:6650-6682`) and `warn_if_system_default` (`src/vfs/authority.py:600-612`); the level is the one `serve()` refuses an open mount at (`src/vfs/mcp/serve.py:461-492`).
   - `InMemoryStorage` gains `posture: Posture = "read_write"`, passed on to the class it extends. A root in memory can then start closed too.

4. **`grants` lists every grant and posture at or beneath a path, a page at a time.** The verb becomes `grants(path, *, beneath=False, after=None, limit=None, authority=None)`. With `beneath=False` it answers as today, and `after` or `limit` is then `vfs.invalid`.
   - With `beneath=True` it is the system's alone; any other caller is `vfs.permission_denied`. Reason: the rows name principals and paths a caller may not see. Precedent: `sessions()`.
   - It reads the storage that holds the path, and every mount beneath it. It answers each storage's rows at or beneath the path, shadowed rows included. Paths are the ones calls use, so a row stored at `/.vfs/mcp/maps` is `/mcp/maps`.
   - `Grant` gains `mount: str`, the path of the mount whose storage holds the row. A shadowed row at `/data` has `mount="/"`, and the mounted storage's own has `mount="/data"`. The one-path listing fills it too.
   - Rows come mount by mount in path order, and by the row's `id` within a mount. `limit` is from 1, and 100 when not given, as for `sessions()` (`src/vfs/session_records.py:77`). `Grants` gains `next_after: str | None`. The key is opaque and names a mount and a row. A key that no page returned, or that names a mount no longer there, is `vfs.invalid`.
   - The paging contract is that of the listings (`src/vfs/base.py:2221-2226`): each page is a read of its own; it starts strictly after the key; a page may be short, or empty, and still have a `next_after`; the end is `next_after=None`.
   - A page reads at most `limit` rows by primary key and keeps those at or beneath the path. The table needs no new index and no schema change.
   - The storage member is `grants_beneath(path, *, after, limit)`, in an optional protocol `SupportsGrantsBeneath` in `src/vfs/storage/protocol.py`. A mounted storage without it is named in a warning on the page that reaches it, and is never passed over in silence. Precedent: `SupportsOpenPostures`, whose absence is reported (`src/vfs/mounts.py:704-725`).
   - The grant each caller has at its own home is a rule and not a row, so it is not listed.
   - The session, tool and shell faces keep `grants(path)` alone.

5. **`remove_owner(path, owner=None, *, authority=None)` removes the owner of every row at or beneath a path, and is the system's alone.** Live rows and deleted rows are both changed, so a copy in the trash can no longer be restored by its maker. With `owner`, only that caller's rows are changed. A file with no owner is judged by grants and postures alone, as one the system made is.
   - Any other caller is `vfs.permission_denied`. An `owner` that is not a lawful principal id is `vfs.invalid`. A path beneath `/trash` is `vfs.invalid`, with the detail that the live path covers the deleted rows; so is one at or beneath `/tmp`, `/mcp`, `/dev` or `/proc`. A call above `/tmp` leaves the rows beneath `/tmp`, since a session's folder ends with its session. A path with no owned row is success with nothing changed.
   - It reaches every mount at or beneath the path. The storage member is in an optional protocol `SupportsRemoveOwner`. A mount whose storage lacks it, or that takes no writes, is an error at the mount's path, and the other mounts are done.
   - It answers a new result `Owners`, in `src/vfs/results/owners.py`: one `OwnerRemoved(owner_id, mount, rows)` for each owner and mount. It lists no file, so the answer does not grow with the tree.
   - It writes `owner_id` and nothing else. No version is made, no time changes, and no index pass is due.
   - It works in slices of at most `relabel_rows`, 50,000 rows (`src/vfs/storage/backends/database/dialects.py:81`), each a transaction of its own that begins with the admin lock, as a posture change does (`src/vfs/storage/backends/database/backend.py:2131-2159`). It walks by path and generation, and ends with a pass that finds no owned row. A call that fails part way keeps the slices it committed, and the same call again does the rest.
   - Each slice writes one rights-history row for each owner it touched. The verb is `remove_owner`, `principal_id` is the owner removed, `path_prefix` is the path named, and `level` is null. `RightsVerb` (`src/vfs/storage/backends/database/rights_history.py:33`) gains the word, which fits the column's 16 characters.
   - The name follows `remove_member`: an owner is removed as a member is.
   - **An overwrite by the system keeps the owner, as today.** Reason: a pipeline that runs as the system overwrites files that callers own, 1,000,000 a night at the reference deployment. Clearing by default would take each of them from its owner with no way back, and nobody would have asked for it.

6. **`revoke` and `set_posture` take `mount=`, which names the storage that holds the row.** `mount` is the path of a mount at or above `path`, as the listing's `mount` field gives it. With it, the call goes to that storage though another mount stands at the path. It is the system's alone; any other caller who gives it is `vfs.permission_denied`. A `mount` that is not mounted, or not at or above `path`, is `vfs.invalid`. Without it the verbs answer as today. `grant` does not take it, since nothing new should be made where no listing of one path shows it.
   - `add_mount` neither refuses nor clears a shadowed row. Reason: a grant given before the mount is the documented way to let a caller change that mount (`documentation/reference/access-levels.md:112`).
   - `remove_mount` and `update_mount` stay judged by `read_write` at the mount's path, by a grant or by a posture. `tests/base/test_mount_authority.py:48` pins that on an open file system. After decision 2 no caller can leave itself such a grant, and closing the root ends the posture's part.

7. **Clearing is a loop over the listing, and no verb clears by itself.** The loop is printed in the docs: for each row of `grants("/", beneath=True)` that `system` did not make, a posture is set to `none` and a grant is revoked, each with the row's `mount`. Reason: only the host knows which rows it wants, for a grant made by a caller the host trusts looks the same as one it does not. No caller can take the name `system`, so `granted_by` can be relied on.

8. **A grant at another's home gets no rule of its own.** Decision 2 refuses it: a caller holds no grant at another's home unless the host, or the home's owner, gave one. The owner shares from its own home as today, since its own grant there counts. A test pins both.

9. **What a delegate can still do is said and not hidden.** A caller whom the host grants `read_write` at `/` may grant `read` at `/` to another. Run: that reaches the tools beneath `/mcp`, because a grant at `/` covers them. The host gave that caller the whole tree, so decision 1 does not stop it. Access Levels says so.

## Cost

- **Decisions 1 and 2** ride on a rights change, a person's act a few times a day. They add no statement. The admin lock is held as long as today.
- **Decision 3** adds one read of one row in the life of a file system. It adds nothing per call but a test of a flag, on 150,000 calls a day.
- **Decision 4** is an audit, run by hand. A page is one read by primary key of at most `limit` rows for each storage it touches, with no lock. The number of grants at the reference deployment is an assumption: at 100,000 rows, a whole audit is 1,000 pages at the default limit, or 100 at `limit=1000`. A narrow path costs the same reads as `/`, since the page filters. That is accepted for an audit, and an index led by the path is the later answer if it is not.
- **Decision 5** rides on the corpus, by hand, about once in the life of a file system. At `/` it walks up to 10,000,000 live and 450,000 deleted rows by the index on path and generation (`src/vfs/models/rows.py:511`). If every one is owned, that is 209 slices of 50,000. With `owner`, the index on `owner_id` (`rows.py:497`) finds the rows. A key and a limit bound each statement; no list of paths is bound that is longer than the membership budget.
- **Locks of decision 5.** A slice holds the admin lock and the locks of its own rows until it commits. Other rights changes wait for one slice. An edit of a file in the slice waits for that slice. On Postgres a read waits for neither. On SQLite a slice holds the one writer, and a read in WAL mode does not wait. No transaction holds more than one slice.
- **Decision 6** adds no statement.

## Left as it is

- The posture a new storage starts with, and every storage that stands. No stored row is changed by an upgrade.
- A posture cannot be removed, only set. Without a removal, a posture set to `none` by the loop also closes what a shallower posture opens, so the host sets that path again.
- `write`, `edit`, `copy`, `move` and `restore` treat the owner as today.
- Who may add, update and remove a mount.
- `serve()`, which refuses an open mount already.

## Tests

Each is written first and seen failing. A test in `GrantsContract` (`tests/support/grants_contract.py`) runs on SQLite, in memory and on every Postgres leg, through `tests/storage/test_conformance.py`. The Postgres leg is required for decisions 2, 4, 5 and 6.

The whole outcome, in a new file `tests/base/test_a_closed_root.py`:

- `test_nothing_a_caller_did_on_an_open_root_stands_after_the_close`: a named caller and one with no name try a grant and a posture at `/`, `/reports`, `/mcp/maps`, `/data` and `/home/ann`, and the named one writes a file. The host closes the root, connects a server, mounts a storage and calls `remove_owner("/")`. Neither caller reads, lists, searches, restores, runs a tool or removes the mount.
- `test_the_documented_loop_clears_a_file_system_an_older_version_left_open`: the rows are planted in the tables directly, one of each shape, and the loop of decision 7 clears them. Parametrized over a root on SQLite and one in memory.

Decision 1, in `tests/base/test_grant_routing.py`:

- `test_a_right_beneath_mcp_is_changed_by_the_system_alone`: three verbs, at `/mcp`, `/mcp/maps` and a tool's path, by a caller granted `read_write` at `/`, one on an open root and one with no name. The table is unchanged.
- `test_a_caller_cannot_open_a_connected_tool_to_others` in `tests/mcp_servers/test_call.py`, the leak test: after the refused calls, `exec` of the tool answers a stranger as before them.

Decision 2, in `GrantsContract`:

- `test_an_open_posture_gives_no_right_to_change_rights`: named and with no name, three verbs, `/` and a deeper path; the kinds of decision 2, and no row and no history row written.
- `test_a_grant_of_read_write_lets_its_holder_change_rights`: own grant, and a group's.
- `test_a_hidden_path_stays_not_found_to_a_rights_change`: the leak test; the answer equals the one at an absent path.
- `test_a_posture_on_its_way_to_read_write_is_no_grant`: a relabel is held part way by its seam, and a grant by a named caller is refused. It stands beside the test at line 990.
- `test_the_proof_and_the_verb_agree_on_an_open_posture`: beside the tests at lines 2126 to 2213.
- `test_a_posture_given_to_add_mount_is_set_by_a_granted_caller_or_the_system` in `tests/base/test_mount_posture.py`.

Decision 3, in `tests/base/test_open_mounts.py`:

- `test_a_named_callers_first_call_on_an_open_root_warns_once`, `test_a_closed_root_and_a_nameless_caller_warn_nothing`, and `test_the_open_root_is_looked_for_once`, which counts reads.
- `test_a_root_in_memory_starts_closed_when_asked` in `tests/storage/test_conformance.py`'s memory leg.

Decision 4:

- In `GrantsContract`: `test_every_row_beneath_a_path_is_listed_once_across_pages` (limits 1, 2 and 100; rows beneath `/a` and not `/ab`), `test_a_page_of_grants_reads_no_more_rows_than_its_limit` (counted), `test_a_row_revoked_between_pages_moves_no_other`.
- In `tests/base/test_grant_routing.py`: `test_the_listing_beneath_the_root_crosses_mounts_and_names_each`, `test_a_shadowed_row_is_listed_with_the_mount_that_holds_it`, `test_a_storage_that_cannot_list_its_grants_is_named`, `test_a_key_of_a_mount_that_is_gone_is_invalid`, and the leak test `test_only_the_system_lists_grants_beneath_a_path`.

Decision 5, in `GrantsContract` unless named:

- `test_a_removed_owner_reads_nothing_under_a_closed_root`: the leak test; read, list, search, edit, delete and restore, for a live file and for two deleted copies at one path.
- `test_only_the_named_owners_rows_change`, `test_a_second_call_changes_nothing`, `test_only_the_system_removes_an_owner`, `test_a_session_folder_keeps_its_owner`.
- `test_removing_an_owner_makes_no_version_and_changes_no_time`.
- `test_owners_are_removed_in_slices_of_the_declared_size`: statements and rows are counted, with a small budget.
- `test_each_removed_owner_leaves_one_history_row_a_slice`, and `test_a_replay_of_the_history_gives_back_the_rights_tables` (line 2917) with a removal in the history.
- `test_a_system_overwrite_keeps_the_owner`, which pins today's rule.
- On the Postgres legs, `test_a_read_and_an_edit_elsewhere_return_while_a_slice_is_held`, and `test_a_restore_beside_a_removal_leaves_no_owned_row`.

Decision 6, in `tests/base/test_grant_routing.py`:

- `test_a_shadowed_row_is_cleared_by_naming_its_mount`: a grant and a posture; afterwards the caller cannot remove the mount, which stood throughout.
- `test_only_the_system_names_the_mount_of_a_right`, the leak test, and `test_a_mount_not_above_the_path_is_invalid`.

Decision 8, in `tests/base/test_homes.py`:

- `test_no_caller_grants_itself_anothers_home_on_an_open_root`: before and after `/home` is sealed.
- `test_an_owner_still_shares_from_its_own_home_on_an_open_root`.

**Tests that rest on today's rule.** Each rule was patched in process with [a plugin](probes/how_many_tests_rest_on_the_open_root.py) and the tests run, on SQLite without the slow tier. [The counts and the names](probes/how_many_tests_rest_on_the_open_root.out) are beside it. The patch for decision 2 gives no detail and does not leave out a posture change under way, so its count is a guide.

- The 114 test files that change rights: 7,259 tests pass with no rule patched. With decision 1, all 7,259 still pass. With decision 2, 48 fail, in 11 files.
- Every other test file: with decision 2, all 7,311 that run pass, the pages' own examples among them.

These are changed to act as the system, or to grant first. The ones that assert today's rule itself are rewritten: `test_admits_agrees_with_each_verb_for_an_anonymous_caller_on_an_open_folder` and `test_posture_keeps_its_point_gate` are two.

## Scope

In:

- `src/vfs/base.py`, `src/vfs/sync.py`: the two checks, the arguments, `remove_owner`, the warning.
- `src/vfs/ops.py`: `remove_owner` in `Op`, `VERB_RUNGS`, `GRANT_OPS` and `DEVELOPER_OPS`.
- `src/vfs/mounts.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/grants.py`.
- `src/vfs/storage/backends/memory.py` and, under `src/vfs/storage/backends/database/`, `rights.py`, `judgements.py`, `backend.py`, `rights_history.py` and a new `owners.py`.
- `src/vfs/results/grants.py`, `src/vfs/results/owners.py`, and the exports.
- The tests above, and the pages below.

Out:

- Showing an owner in a listing: the readable-owner spec.
- Giving a file to another owner, and group owners: a spec of its own.
- A command-line or served form of the listing or of `remove_owner`: none is asked for, and `serve()` is an edge that callers reach.
- An index on `vfs_grants` led by the path.

## What the docs must say

- `documentation/how-to/take-vfs-to-production.md`, Step 7: make the storage with `posture="none"`, or close the root, then `remove_owner("/")` if callers used it. The three numbered steps, the owned-files query, the delete, destroy and write-again loop, the remove-and-mount-again step and "a root in memory has neither query" all go. In their place stands the loop of decision 7, once, for a file system an older version left open. It says that `remove_owner("/")` also ends the owner's right a caller has by the rules of `add` and `contribute`, so on a file system in use `owner=` names one caller. The checklist follows.
- `documentation/how-to/connect-an-mcp-server.md`, Step 1: close `/mcp`; only the system opens anything beneath it. The two warnings about grants and postures left there become one link to Step 7.
- `documentation/how-to/give-each-caller-a-home.md`, Step 1: close the root. The listing of `/home`, and of each home in turn, goes. The paragraph on a file left in another's home becomes one sentence with `remove_owner("/home", owner)`.
- `documentation/reference/access-levels.md`: the table of who may change access; `/mcp` in the paragraph at line 71; the delegate of decision 9; `remove_owner` under the files a caller created; `mount=` under mounts. The examples that change access name the system.
- `documentation/reference/rights-history.md`: the verb at line 18; `principal_id` for it; and both replay queries (`:118-143`, `:187-210`), which leave the verb `remove_owner` out before they rank rows, since such a row is no change to a grant. The query for who granted a grant stays, as a record and not as a step.
- `documentation/maintainers/mounts.md:27`: a verb now reaches the rights at a mount point, with `mount=`.
- `README.md:85`: `kernel.grant("/enterprise", "alice", "read_write")` names no authority, and decision 2 answers it with a refusal that the example does not look at. It passes `authority=Authority.system()`. `README.md:175` states what an open posture gives.
- The docstrings of `grant`, `revoke`, `grants`, `set_posture`, `add_mount` and the storage constructors, and the operations page made from them.

## Earlier decisions this reverses

- That `/mcp` "has no such limit" as `/bin` has: the docstring of `grant` (`src/vfs/base.py:4340-4382`) and `documentation/reference/access-levels.md:71`.
- That `read_write` from a posture is enough to change rights: `documentation/reference/access-levels.md:103`, and the tests named above.
- That no verb reaches the rights of a mount point: `documentation/maintainers/mounts.md:27`.
- It keeps the ruling that a file system is open in process and loud at the edge (D15, in [the identity decisions](../2026-11-25-the-backlog-converted/decisions/c-identity-and-the-trust-edge.md)), and adds one warning in process.

## Not checked

- Nothing was run on Postgres. The storage code is shared by the engines, and the facts are inferred to hold there.
- Reading a resource of a connected server through planted standing was not run. Running a tool was.
- No part of decisions 3 to 7 was built or tried. The size and the time of a slice of `remove_owner` were not measured, nor what waits behind one; the figure is the relabel's.
- Whether a restore that runs beside `remove_owner` can bring an owner back was not tried. The Postgres test above is there to find out.
- What else a caller may leave was not searched for beyond the facts above. A process still running at the close, and an open session, were not looked at.
- The counts of tests are of SQLite, without the slow tier. The count for a root that starts closed is of a run that did not finish.

## Choices to confirm

1. **Who may change rights by an open posture (decision 2).** Options: today's rule; the system alone at `/mcp` and today's rule elsewhere; a grant of `read_write` needed everywhere. Taken: the last. It is the only one that makes closing the root enough, and a refusal can be loosened later without touching a row. It breaks a host that calls `grant` with no authority on an open root, as `README.md:85` does, and 48 tests.
2. **Whether a host can hand on rights beneath `/mcp` (decision 1).** Options: the system alone; a caller granted `read_write` at `/mcp` or beneath it. Taken: the system alone, as at `/bin`. Decision 2 already stops the caller nobody granted, so this only settles the delegate, and it can be opened later.
3. **Whether a new file system starts closed (decision 3).** Options: closed; open with one warning; open and silent. Taken: open with one warning. Starting closed changes the first call every reader makes: the README's first example writes with no authority and would be refused. `VirtualFileSystem()` or its async form is made with no storage 768 times in 81 test files, and 18 times in 17 pages, by a rough search. With a closed default patched in, over the router, shell and documentation tests, 887 of the first 2,963 tests failed and 24 more could not be set up; that run was stopped at its time limit, past 74%, so the whole count is higher. `posture="none"` gives a host the closed start today.
4. **The name of the listing (decision 4).** Options: `grants(path, beneath=True)`; a verb of its own. Taken: the flag, since the noun and the answer are the same.
5. **A verb that clears (decision 7).** Options: a documented loop; a verb that clears every row the system did not make; a verb that removes a posture. Taken: the loop. A verb can be added over the same listing, and one that removes a trusted caller's grants cannot be undone.
6. **What to do with an owner (decision 5).** Options: remove it; set another in its place. Taken: remove. Setting one adds a second question, who may be given a file, and can be added beside it.
7. **Whether a system overwrite removes the owner (decision 5).** Options: never; always; by an argument of `write`. Taken: never. An argument can be added later, and an owner removed by default is lost.
8. **A row shadowed by a mount (decision 6).** Options: `add_mount` refuses while a caller's row stands at the path; `add_mount` clears it; the verbs reach it. Taken: the verbs reach it. Refusing would break the documented way to give the right first, and clearing would take that right away.
9. **Who may remove or update a mount (decision 6).** Options: today's rule; a grant needed, as in decision 2; the system alone. Taken: today's rule. It leaves nothing behind once the root is closed. While the root is open, a caller with no name can remove a mount, and that was run.
10. **A grant at another's home (decision 8).** Options: no rule of its own; refused unless the owner or the system makes it, as a posture there is. Taken: no rule of its own. The second would also stop a delegate the host gave `/home`, and it can be added later.

## One line

A caller can no longer change rights by an open posture or beneath `/mcp`, the system can list every grant and posture and remove any owner, and so closing the root closes it to everyone who was there before.
