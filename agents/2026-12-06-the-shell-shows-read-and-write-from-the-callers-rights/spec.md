# The shell shows read and write from the caller's rights, and `ls -l` prints GNU's mode column

A spec first drafted on 2026-12-06 and written out on 2026-12-09, when its four open items were decided against the tree at `abbdd925`. It was reviewed on 2026-12-09 at `cefaa076`, "Not yet" ([the review](reviews/2026-12-09-spec-review.md)); this text answers every finding, and the section "Answers to the review of 2026-12-09" names where. Built on 2026-12-09: decisions 1, 2, 5, 6 and 7 in every layer. Not built: decisions 3 and 4, `-O` and `-G`, and `ls -l`'s other columns, each for the reason "The cut built here" gives. `stat -c %A` and `%a` were built on 2026-12-09 once the `stat` program was merged. It is the second cut of [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md), whose first cut is built in this tree. It builds decision 5 of [the shell's file reads](../2026-11-22-shell-file-reads-and-metadata/spec.md) and its `-r` and `-w` predicates. It serves roadmap story F8 and D66, and it answers the column order that decision 7 of [the spec for the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) waits on. The probe is under [probes/](probes/).

## The outcome wanted

`test -r f` and `test -w f` say whether a `read` and a `write` of `f` by the caller would pass the gate, as Linux's `access` call answers "may I read or write this". `ls -l` prints GNU's ten-character mode column first, so a caller that reads the columns by position reads them right. Later pieces read the same letters: `stat -c %A`, `find -perm`, `find -executable`, and `chmod -v` and `-c`. A mode shown to a caller never shows a right the gate would refuse that caller at that moment, except a fresh name beneath a directory that a posture row or a permission-map rule at that name closes (decision 2).

```bash
test -r notes.md && echo readable     # false where the caller holds only list on it
test -w notes.md || echo not-writable  # false where the caller holds read and not contribute, or the mount is read-only
ls -l                                  # -rw-rw-rw- file      notes.md
                                       # -r--r--r-- file      report.pdf
                                       # ---------- file      secret.md   (named, not readable)
                                       # drwxrwxrwx directory work
                                       # dr-xr-xr-x directory archive     (no add beneath it)
```

## Builds on

- The first cut, built in this tree: the column `vfs_entries.executable` (`src/vfs/models/rows.py:433`), `EntryRow.executable` (`src/vfs/models/entry.py:538`), the `chmod` verb and program (`crates/vfs-shell/src/programs/modes.rs`), `test -x` (`crates/vfs-shell/src/machine/test.rs:108-115`), `ls -F` (`crates/vfs-shell/src/programs/files.rs:163-167`), and the `executable` member of the `Stat` reply and the `List` entry (`crates/vfs-shell/src/machine/mod.rs:246-251`, `:294-302`).
- The ladder (`src/vfs/ops.py:143-185`): `read` reads a row, `add` creates beneath a prefix and appends, `contribute` or ownership overwrites, and the owner floor of `documentation/reference/access-levels.md`.
- The read path's view (`src/vfs/storage/backends/database/rights.py:523-600`): `Visibility.holds(mapping, rung)` judges one row at any rung in memory, from the row's `path`, `owner_id` and `everyone_level` (`RIGHTS_FIELDS`, `rights.py:156`) and the caller's `Resolution`, which holds a compile for every rung (`rights.py:183-232`).
- [The rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md), in flight on branch `wt/programs` and not merged here: it builds the `stat` program with `stat -c %n %N %s %F` (its decision 6) and moves `ls -l`'s other columns to the landing that builds the mode column (its decision 7).

## What the code does today

- READ: `test -r`, `-w`, `-O` and `-G` are true for anything that exists (`crates/vfs-shell/src/machine/test.rs:107`).
- READ: `ls -l` prints the kind word padded to nine characters and the name, `file      a.txt` (`files.rs:169-173`, `:298-307`); `crates/vfs-shell/tests/standing_programs.rs:248-270` and `crates/vfs-shell/tests/chmod.rs:272` pin that text.
- READ: the vfs host answers `Stat` from `fs.stat` and `List` from `fs.ls`, both with their default projections (`src/vfs/shell/host.py:632-652`).
- READ: a read verb's view is built only when the caller does not read the whole mount: `_viewed` passes `view=None` to the verb body when `resolution.at("read").whole` (`src/vfs/storage/backends/database/backend.py:1401-1402`). Under a view, every listing statement fetches `owner_id` and `everyone_level` beside the asked columns (`listings.py:196`, `:250`, `:517`, `:594`; `reads.py:211`, `:491`); with no view it fetches neither.
- READ: `Visibility.admits` returns the highest rung the caller holds on a row (`rights.py:567-572`), and `Rights.admits(path, owner_id, everyone_level)` applies the owner floor only when `owner_id` is given (`src/vfs/storage/grants.py:485-498`). A creation is judged by `Rights.reaches(path, label)`, the spans or the label, never the owner floor (`grants.py:477-479`; `rights.py:946`).
- READ: a read-only mount, a masked op and a permission map refuse a write in the router before any storage is called (`src/vfs/base.py:3045-3061`); the storage's rows know nothing of them.
- READ: `chmod -v` and `-c` are refused as unserved options (`modes.rs:43`, `:52`).
- EXECUTED on the pinned image, 2026-12-09: `chmod -v +x f` prints `mode of 'f' changed from 0644 (rw-r--r--) to 0755 (rwxr-xr-x)`; sent again, `mode of 'f' retained as 0755 (rwxr-xr-x)`; `chmod -c` prints only the changed line. `ls -l` of a mode-0 file prints `----------`.
- EXECUTED, [probes/listing_cost.py](probes/listing_cost.py), on SQLite in memory: see "The cost" below.

## The problem

- A caller that tests `-w` before writing is told yes, and the write is then refused: the file-reads spec measured `>>` refused on a `-w` file. A script that guards a write with `test -w` takes the wrong branch.
- `ls -l` prints a column no tool reads by position. An agent that parses `ls -l` as GNU's reads the kind word as the mode.
- The caller's rung on a row is judged on every read already, in memory, and thrown away. The shell asks for it again by no means at all.

## Decisions

### 1. Two derived fields carry the caller's rights on a row: `can_read` and `can_write`, booleans, on `EntryRow`, worked out in memory from what the read already fetches, and populated only when the call's `columns` names them.

- `can_read` on a file: the caller holds `read` on the row (`Visibility.reads`). On a directory: the caller may list it, which every row the caller is shown satisfies, so it is `True` on every directory row returned.
- `can_write` on a file: the caller holds `contribute` on the row with the owner floor (`Visibility.holds(mapping, "contribute")`), the rung a plain overwrite is judged at (`ops.py:182`). An append needs only `add`; `can_write` does not claim it, so `-w` may be false where `>>` would pass, and never true where a write would be refused. On a directory: decision 2.
- They form a set of their own, `CALLER_FIELDS` (`src/vfs/models/entry.py`), apart from `DERIVED_FIELDS` and outside `effective_columns(None)`, so no default projection holds them. Only `stat` and `ls` fill them, and only when `columns` names them; every other verb leaves them out of the mask when named, as a requested field with no backing column is left out today (`reads.py:150-152`). They are populated on a bare row too: a row the caller holds only `list` on shows `can_read=False` and `can_write=False` beside its path and kind.
- They join `ENTRY_ROW_QUERY_FIELDS`, since they exist on no model, and the `EntryRow` docstring names them as the one fact on a row that depends on who asked.
- Reason: the view judges each row at its own rung already, from `owner_id` and `everyone_level`, which every viewed statement fetches. Two more `holds` checks per returned row add no statement and no row. A field of the rung's name was the other choice. It was not taken, because a directory's `w` is not the rung held on its row (decision 2), and a rung would make every reader map ladder names to letters.
- Reason for opt-in: `ls`, `stat`, `read` and `glob` serve agents about three calls in four; a field no caller asked for would change every rendered row and every default answer. The shell asks for them; a Python caller may.
- The whole-mount case: where `_viewed` passes no view today and the call names either field, a view is built anyway, for every caller, the system actor too, so the rows carry `owner_id` and `everyone_level` and one code path judges them. Its rights at `list` are whole, so its predicate adds nothing to any statement (`Visibility.narrow` returns the statement unchanged, `rights.py:614-620`).
- `Visibility.prepare` is unchanged: it issues the dialect's `range_settings` for every view (`rights.py:591-594`), on Postgres `SET LOCAL jit = off` (`dialects.py:568`), which turns JIT compilation off because the range branch is misestimated by orders of magnitude (`dialects.py:240-243`). The view a call that names the fields runs under, `Stamping` in `src/vfs/storage/backends/database/caller_rights.py`, issues none when its rights are whole, since the range branch whose plan the setting tunes is never built then; a call that does not name the fields runs under the plain view and issues what it issued before. `test_the_range_settings_run_for_a_partial_view_only_whether_or_not_the_fields_are_named` pins it with a setting SQLite records.
- A directory row that carries no rights columns (a road directory, the trash view's head, `/.vfs`, a directory the router supplies between or above mounts) carries `can_read=True` and `can_write=False` whenever `columns` names the fields. The storage stamps road and head rows after the verb's body; the router stamps the rows `bare_directory` builds. Reason: such a row is listed, so it may be read as a directory, and the gate refuses every create beneath a road directory (`rights.py:946`).
- The router lowers `can_write` to `False` on every row of a mount whose capabilities lack `write`, on a row in the reserved space (`check_target_path(rel, verb="write")`: `/.vfs`, the trash view's head and every trash row), and on a row whose path a permission map refuses to `write` (`check_writable_composed`). Reason: the gate the shell's write meets is the router's before the storage's, so a `w` the router would refuse is a lie. The check is in memory over the mount's maps, once per returned row. For a directory row it judges `write` at the directory's own path, the rule a fresh name beneath it resolves to unless a rule sits at that name, the gap decision 2 names; a mount that masks `write` lowers a directory's `w` even where it serves `mkdir`.
- A file row from a storage that is not the database backend carries neither field. The shell host then shows both as `False`, as the file-reads spec's decision 5 says ("maps an unknown value to false"). Reason: a right the host cannot show is not shown.

### 2. `w` on a directory means the caller may create a fresh name directly beneath it: `can_write` on a directory row is `True` when the `add` compile's spans cover the directory's path, or when its stored label reaches `add` and the path lies in none of that compile's holes; never the owner floor, and never the stored label alone. The router's lowering of decision 1 applies.

- This is the rule `Rights.admits(path, None, label)` applies (`grants.py:485-498`), with no owner given. It adds no statement. Inside a relabel in flight it shows less, never more: a posture lowering whose relabel has not finished leaves the stored labels stale, the compile's holes mark them untrusted, and the directory shows no `w` while the create is refused. A widening's regions are in the spans already (`grants.py:416-420`), so its `w` shows as soon as the gate grants it. `Rights.reaches` was the first choice and was not taken, since it consults no hole.

- Reason: a creation is judged by the spans and the label at the create rung, never by the owner floor (`rights.py:946`), and a fresh child's label is its directory's unless a posture row sits beneath it. The owner of a directory holds `contribute` on its row through the owner floor, but may not create beneath it without `add` there; the rung on the row would show that owner a `w` the gate refuses.
- A posture row or a permission-map rule that closes one name beneath the directory is not seen: the directory shows `w`, and a create at that one name is refused. Linux has no such case. It is accepted as the one known gap, not hidden: `w` on a directory means "a fresh name beneath it is creatable", not "every name is".
- `x` on a directory is set in all three triplets on every directory shown, as the first cut decided: who may list it may enter it.

### 3. `find -executable` and `find -perm` run as the library's `find` over the listing's entries, with no index work; they are not in this cut.

- Reason: the library's `find` walks `List` pages already (`files.rs:310-`); with `can_read`, `can_write` and `executable` on each entry, `-readable`, `-writable`, `-executable` and `-perm` are predicates over fields the walk holds, at no request beyond the walk. The indexed `glob` is a path matcher; a column filter on it buys a caller nothing at the walk sizes a shell reaches, and adds index work the rebuild pays ten million times a day.
- Not in this cut because `find`'s expression table and its corpus cases are a separate landing's diff; the fields this cut carries are all it needs.

### 4. `chmod -v` and `chmod -c` print GNU's lines, with the old and new mode as the caller is shown them; they are not in this cut.

- The line: `mode of 'f' changed from 0666 (rw-rw-rw-) to 0777 (rwxrwxrwx)`, and with `-v` for no change, `mode of 'f' retained as 0666 (rw-rw-rw-)`. The octal is computed from the letters shown, so it agrees with `ls -l`. `-c` prints the changed line only.
- A mode whose `r` or `w` letters differ from what the caller is shown (`chmod 600` on a file shown `r--r--r--`) changes only the bit, and the line reports the letters as shown before and after, both computed from the caller's rights: `retained` when the bit did not change. Reason: the letters are never stored, so a line that echoed the asked `rw-------` would report a mode no later `ls -l` shows.
- Each operand then costs one `Stat` before its `Chmod`, only under `-v` or `-c`.
- Not in this cut because `-v` and `-c` are refused today with GNU's unserved-option words, which is truthful; the lines need only the mode string of decision 5.

### 5. The mode string is ten characters, built in one function of the shell crate from the kind, `executable`, `can_read` and `can_write`; the `Stat` reply and the `List` entry gain `readable` and `writable` booleans.

- The first character is `-` for a file and `d` for a directory. Each of the three triplets is the same: `r` from `readable`, `w` from `writable`, `x` from `executable` for a file and set for a directory. Reason: the first cut decided one mode for every class, as a mount with no permission bits shows.
- The members are named `readable` and `writable` in the machine, the WebAssembly wire (`crates/vfs-shell-wasm/src/wire.rs`), the native binding (`crates/vfs-core/src/shell_binding.rs`) and both hosts. A wire message that omits one decodes it as `false`, as `executable` decodes today (`wire.rs:200`).
- The reference host (`crates/vfs-shell/src/host/memory.rs`) answers `true` for both by default and gains `set_access(path, readable, writable)` for the machine's tests.
- The vfs host asks `stat` with `columns={"path", "kind", "size_bytes", "executable", "updated_at", "can_read", "can_write"}` and `ls` with `columns={"path", "kind", "executable", "can_read", "can_write"}`, and maps an unpopulated field to `false`.

### 6. `test -r` is `readable` and `test -w` is `writable`, under `test`, `[` and `[[`; `-O` and `-G` keep today's answer in this cut.

- Reason: `-r` and `-w` ask Linux's `access`, which this pair answers. `-O` asks whether the caller owns the file, which needs the row's `owner_id` and the caller's subject on the reply, a wire change of its own; `-G` asks about a file group vfs does not have. Both stay "exists" until a later cut decides them.

### 7. `ls -l` prints the mode column first, then one space, then today's columns: `-rw-rw-rw- file      notes.md`.

- Reason: GNU's mode column is the first column; a caller that reads `$1` as the mode reads it right. The columns after it are decision 7 of the program table's spec, built in a later landing; this cut keeps today's kind column so a reader that keys on it keeps working until then.
- `ls -l` costs the requests it costs today: one `List` page per directory and one `Stat` per operand (`standing_programs.rs:262-270` pins the count). `.` under `-la` takes the mode of the listed directory's `Stat`, which is asked already.
- `..` under `-la` costs one `Stat` of the parent, asked only with `-l` and `-a` together; at `/` it is `/` and costs none. Reason: its mode is the parent's rights, which no reply already carries, and GNU's `ls -la` reads the parent too. A mode guessed for `..` would show a right the gate may refuse.

## The cut built here

Built: decisions 1, 2, 5, 6 and 7, through every layer: the two fields in the database backend and the router's lowering, the two members on the wire, the native binding and both hosts, `test -r` and `test -w`, and `ls -l`'s mode column.

Left, each for its reason:

- `stat -c %A`: built after the `stat` program was merged, as one call of decision 5's mode function, with `%a` beside it (`crates/vfs-shell/src/programs/inspect.rs`, `crates/vfs-shell/tests/rights.rs`).
- `find -perm`, `-executable`, `-readable`, `-writable`: decision 3.
- `chmod -v` and `-c`: decision 4.
- `-O` and `-G`: decision 6.
- `ls -l`'s other columns: the program table's decision 7.

## The cost

- EXECUTED, [probes/listing_cost.py](probes/listing_cost.py), on SQLite in memory at `abbdd925`, one `ls` page of 1,000 files, steady state, the rights cache warm. The system actor: 3 statements (`BEGIN`, a 2-bind seek of the directory, a 6-bind page of children), 1,000 rows returned. A partial caller (`list` on the directory, `read` on one file in ten): 5 statements, the same two entry statements with the same binds after the rights fence's 2 (the revision stamp and the relabels), 1,000 rows returned; both entry statements already fetch `owner_id` and `everyone_level`. A caller who reads the whole mount and holds `contribute` on one file in ten: the same 5 statements, 1,000 rows, and neither entry statement fetches the rights columns, since no view is built.
- So under decision 1: the partial caller pays no statement, no bind and no row more; the read-whole caller pays two columns more in the two statements it already issues, and no statement; the system actor pays nothing. No statement grows with the page: the binds are 2 and 6 at 1,000 rows, as the page's keyset bounds them.
- READ, for Postgres: the listing statements are the same statements, and the view's predicate is the same (`rights.py:601-620`). The fields read only columns those statements already fetch under a view. In the whole-mount case the fetch gains `owner_id` and `everyone_level` and no statement, since the stamping view issues no range setting over a whole view (decision 1). The counted test runs on the Postgres leg in CI.
- EXECUTED after the build, `tests/storage/database/test_caller_rights.py::test_a_thousand_row_page_issues_the_same_statements_with_the_fields[sqlite]`: for the system actor, a partial caller and a whole-mount reader, a 1,000-row page issues the same number of statements with and without the two fields.
- INFERRED: two `holds` checks per returned row are two to four range lookups in memory, each a bisection over the caller's spans. A 1,000-row page is a few thousand lookups in one verb call, with no statement and no lock.
- The reference deployment's multipliers: per verb call, the fields cost in proportion to the rows returned, never to the corpus, and add no statement; per file write, nothing, since nothing is stored; per index visit, nothing; per lock, nothing, since no statement is added and none waits longer. The rows `ls` returns are already bounded by its page.

## Tests

Each was written and seen failing before its code. The tests marked as engine legs run on SQLite in memory and, in CI, on Postgres (`ENGINE_LEGS`, the `postgres` mark).

1. `tests/storage/database/test_caller_rights.py::test_ls_and_stat_show_each_rung_as_the_gate_judges_it`, an engine leg: a file and a directory granted at each of `list`, `read`, `add`, `contribute` and `read_write`, and a file the caller owns with no grant, give the pairs decisions 1 and 2 give through `ls` and `stat`; a bare row names both fields, as `False`.
2. `::test_a_call_that_does_not_name_the_fields_has_neither`, an engine leg: a default `ls` and `stat`, a projection without them, and `glob` and `tree` with them named, populate neither.
3. `::test_the_system_actor_and_a_whole_mount_reader_are_judged_per_row` and `::test_anonymous_is_shown_what_the_posture_gives_everyone`, engine legs.
4. `::test_each_field_agrees_with_what_a_write_then_does`, an engine leg: an overwrite of each file and a create of a fresh name beneath each directory succeed exactly where `can_write` is `True`, and a read of each file exactly where `can_read` is.
5. `::test_a_directory_inside_an_unfinished_lowering_shows_no_w`, an engine leg: a posture lowering committed with its relabel not run, the stored labels still at `add`; the directory shows no `w`, and the create beneath it is refused.
6. `::test_a_hidden_rows_owner_and_grants_change_nothing_a_list_or_road_caller_sees`, an engine leg, the leak test: two worlds differ in a hidden row's owner and in a third caller's grant on it, and a `list`-only caller and a road-only caller get identical rows from `ls` and `stat`, both fields included. A row hidden from a named caller always carries everyone's level `none`, since any higher level names it to every caller, so the label cannot differ between the worlds while the row stays hidden.
7. `::test_a_thousand_row_page_issues_the_same_statements_with_the_fields`, an engine leg: the counted test of "The cost".
8. `tests/base/test_caller_rights.py`, the router: a read-only mount, a mount that masks `write`, a permission-map rule and the trash view each show no `w` on rows the storage marked writable; a directory the router supplies between mounts shows `(True, False)`; a call that does not name the fields is left as the storage answered.
9. `crates/vfs-shell/tests/rights.rs`, over the reference host with `set_access`: `test -r` and `-w` under `test`, `[` and `[[`; `-O` and `-G` unchanged; `ls -l`'s mode column for files, executables and directories, operands, `-R`, `.` and `..` under `-la`, at `/`; the requests `ls -l` and `ls -la` ask.
10. `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: the `Stat` reply and an `Entries` entry carry both members across the wire, and a message without them decodes both `false`.
11. `tests/shell/test_caller_rights.py`, as a named caller on the in-memory storage through `cli`: `ls -l`'s mode column, and `test -r`, `test -w` and `[[ -w ]]` agreeing with what `cat` and `>` then do on a list-only, a read-only, a writable and an owned file, a directory with and without `add`, and a read-only mount.

## Scope

In: `src/vfs/storage/backends/database/{caller_rights,backend}.py`, `src/vfs/caller_rights.py`, `src/vfs/listing.py`, `src/vfs/base.py`, `src/vfs/models/entry.py`, `src/vfs/shell/host.py`, `crates/vfs-shell/src/{machine/mod.rs,machine/test.rs,machine/expand.rs,programs/mod.rs,programs/modes.rs,programs/files.rs,programs/inspect.rs,host/memory.rs}`, `crates/vfs-shell-wasm/src/wire.rs`, `crates/vfs-core/src/shell_binding.rs`, `documentation/reference/shell.md`, `documentation/reference/access-levels.md`. Out: `find`, `chmod -v` and `-c`, `stat -c` beyond `%A` and `%a`, `-O` and `-G`.

## Not checked

The probe ran on SQLite only; the Postgres statement count is read, not run here, and the engine legs run in CI. `/.vfs` itself answers `not_found` to `stat` and `ls` on a fresh in-memory storage, so the router test holds the trash view's rows and not the head.

## Answers to the review of 2026-12-09

- H1: decision 2's first line and its first bullet; test 5.
- H2: decision 1, the bullet on rows with no rights columns; tests 8 and 9.
- H3: decision 1, the bullet on `CALLER_FIELDS`; test 2.
- M1: decision 1, the router's lowering names the reserved space; test 8 holds the trash view's rows. `/.vfs` itself is not served as a row on a fresh storage ("Not checked").
- M2: test 6. The label cannot differ while the row stays hidden from a named caller; the test varies the owner and a third caller's grant instead.
- M3: every test is named by file and node; tests 4 and 5 hold the directory case against a real create on every engine leg and the relabel in flight. The router tests are in `tests/base/test_caller_rights.py`, beside the router's other tests under `tests/base/`; `tests/test_permissions.py` holds the permission map's unit tests and no router.
- L1: decision 1, the bullet on `Visibility.prepare`; test 7.
- L2: decision 1, the bullet on `ENTRY_ROW_QUERY_FIELDS`.
- L3: "The outcome wanted" and "One line".
- L4: decision 1, the router's lowering bullet.
- L5: "Scope", "Not checked", and `ops.py:182` in decision 1.

## One line

The shell shows `r` and `w` from what the gate would let the caller do and `x` from the stored bit, carried on the rows `ls` and `stat` already judge, so `test -w`, `test -r` and `ls -l` never show a caller a right the gate would refuse, except a fresh name closed by a posture row or a permission-map rule at that name, at no statement more.
