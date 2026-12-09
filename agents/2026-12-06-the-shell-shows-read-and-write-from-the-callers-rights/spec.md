# The shell shows read and write from the caller's rights, and `ls -l` prints GNU's mode column

A spec first drafted on 2026-12-06 and written out on 2026-12-09, when its four open items were decided against the tree at `abbdd925`. It is not reviewed, and nothing of it is built. It is the second cut of [the executable-bit spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md), whose first cut is built in this tree. It builds decision 5 of [the shell's file reads](../2026-11-22-shell-file-reads-and-metadata/spec.md) and its `-r` and `-w` predicates. It serves roadmap story F8 and D66, and it answers the column order that decision 7 of [the spec for the rest of the program table](../2026-12-04-the-shell-runs-the-rest-of-the-program-table/spec.md) waits on. The probe is under [probes/](probes/).

## The outcome wanted

`test -r f` and `test -w f` say whether a `read` and a `write` of `f` by the caller would pass the gate, as Linux's `access` call answers "may I read or write this". `ls -l` prints GNU's ten-character mode column first, so a caller that reads the columns by position reads them right. Later pieces read the same letters: `stat -c %A`, `find -perm`, `find -executable`, and `chmod -v` and `-c`. A mode shown to a caller never shows a right the gate would refuse that caller.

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
- `can_write` on a file: the caller holds `contribute` on the row with the owner floor (`Visibility.holds(mapping, "contribute")`), the rung a plain overwrite is judged at (`ops.py:171`). An append needs only `add`; `can_write` does not claim it, so `-w` may be false where `>>` would pass, and never true where a write would be refused. On a directory: decision 2.
- They join `DERIVED_FIELDS` (`reads.py:125`), are not in any default projection, and are populated on a bare row too: a row the caller holds only `list` on shows `can_read=False` and `can_write=False` beside its path and kind. A row read through a projection that does not name them carries neither, as today.
- Reason: the view judges each row at its own rung already, from `owner_id` and `everyone_level`, which every viewed statement fetches. Two more `holds` checks per returned row add no statement and no row. A field of the rung's name was the other choice. It was not taken, because a directory's `w` is not the rung held on its row (decision 2), and a rung would make every reader map ladder names to letters.
- Reason for opt-in: `ls`, `stat`, `read` and `glob` serve agents about three calls in four; a field no caller asked for would change every rendered row and every default answer. The shell asks for them; a Python caller may.
- The read-whole case: where `_viewed` passes no view today and the call names either field, a view is built when `resolution.whole` is false, so the rows carry `owner_id` and `everyone_level`. Its rights at `list` are whole, so its predicate adds nothing to any statement (`Visibility.narrow` returns the statement unchanged, `rights.py:614-620`). `Visibility.prepare` issues nothing when the view's rights are whole, since the range branch whose plan it tunes is never built then; this saves Postgres's `SET LOCAL jit = off` in that case. Where `resolution.whole` holds (the system actor, or a caller granted `read_write` on the whole mount) both fields are `True` with no view.
- The router lowers `can_write` to `False` on every row of a mount whose capabilities lack `write`, and on a row whose path a permission map refuses to `write` (`check_writable_composed`, `base.py:3058-3060`). Reason: the gate the shell's write meets is the router's before the storage's, so a `w` the router would refuse is a lie. The check is in memory over the mount's maps, once per returned row.
- A storage that is not the database backend populates neither field. The shell host then shows both as `False`, as the file-reads spec's decision 5 says ("maps an unknown value to false"). Reason: a right the host cannot show is not shown.

### 2. `w` on a directory means the caller may create a fresh name directly beneath it: `can_write` on a directory row is `Rights.reaches` at the `add` rung over the directory's path and label, with no owner floor; the router's lowering of decision 1 applies.

- Reason: a creation is judged by the spans and the label at the create rung, never by the owner floor (`rights.py:946`), and a fresh child's label is its directory's unless a posture row sits beneath it. The owner of a directory holds `contribute` on its row through the owner floor, but may not create beneath it without `add` there; the rung on the row would show that owner a `w` the gate refuses.
- A posture row that closes one name beneath the directory is not seen: the directory shows `w`, and a create at that one name is refused. Linux has no such case. It is accepted as a known gap, not hidden: `w` on a directory means "a fresh name beneath it is creatable", not "every name is".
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

Built: decisions 1, 2, 5, 6 and 7, through every layer: the derived fields in the database backend and the router's lowering, the two members on the wire, the native binding and both hosts, `test -r` and `test -w`, and `ls -l`'s mode column.

Left, each for its reason:

- `stat -c %A`: the `stat` program is built on `wt/programs` and not merged here. Its `%A` is one call of decision 5's mode function and lands with or after that branch.
- `find -perm`, `-executable`, `-readable`, `-writable`: decision 3.
- `chmod -v` and `-c`: decision 4.
- `-O` and `-G`: decision 6.
- `ls -l`'s other columns: the program table's decision 7.

## The cost

- EXECUTED, [probes/listing_cost.py](probes/listing_cost.py), on SQLite in memory at `abbdd925`, one `ls` page of 1,000 files, steady state, the rights cache warm. The system actor: 3 statements (`BEGIN`, a 2-bind seek of the directory, a 6-bind page of children), 1,000 rows returned. A partial caller (`list` on the directory, `read` on one file in ten): 5 statements, the same two entry statements with the same binds after the rights fence's 2 (the revision stamp and the relabels), 1,000 rows returned; both entry statements already fetch `owner_id` and `everyone_level`. A caller who reads the whole mount and holds `contribute` on one file in ten: the same 5 statements, 1,000 rows, and neither entry statement fetches the rights columns, since no view is built.
- So under decision 1: the partial caller pays no statement, no bind and no row more; the read-whole caller pays two columns more in the two statements it already issues, and no statement; the system actor pays nothing. No statement grows with the page: the binds are 2 and 6 at 1,000 rows, as the page's keyset bounds them.
- READ, for Postgres: the listing statements are the same statements, and the view's predicate is the same (`rights.py:601-620`). The fields read only columns those statements already fetch under a view. In the read-whole case the fetch gains `owner_id` and `everyone_level` and no statement, since `prepare` issues nothing for a whole view (decision 1).
- INFERRED: two `holds` checks per returned row are two to four range lookups in memory, each a bisection over the caller's spans. A 1,000-row page is a few thousand lookups in one verb call, with no statement and no lock.
- The reference deployment's multipliers: per verb call, the fields cost in proportion to the rows returned, never to the corpus, and add no statement; per file write, nothing, since nothing is stored; per index visit, nothing; per lock, nothing, since no statement is added and none waits longer. The rows `ls` returns are already bounded by its page.

## Tests

Each is written and seen failing before its code.

1. `tests/storage/database/test_ladder.py`, on the in-memory storage: for one file and one directory, under `list`, `read`, `add`, `contribute` and `read_write`, as a named caller, as the owner with no grant, and as anonymous under an open posture, `stat` and `ls` with `columns` naming both fields return the pairs decisions 1 and 2 give; a bare row carries both `False`; a call that does not name them populates neither.
2. The same file: a caller who reads the whole mount and holds `contribute` on part of it gets `can_write` per row, and the system actor gets `True` on every row.
3. `tests/storage/test_conformance.py`, on every engine leg (SQLite here, Postgres in CI): one `ls` page as a partial caller issues the same number of statements with and without the two fields, and as a read-whole caller too; the fields agree with a `write` of each row, run and rolled back by the refusal.
4. `tests/test_base.py` or the router's mount tests: a read-only mount, a mount that masks `write`, and a permission map that refuses a path each return `can_write=False` on rows the storage marked writable.
5. `crates/vfs-shell/tests/` over the reference host with `set_access`: `test -r`, `test -w`, `[ -r ]`, `[[ -w ]]` follow the two members; `ls -l` prints `-rw-rw-rw-`, `-r--r--r--`, `----------`, `-rwxrwxrwx`, `drwxrwxrwx` and `dr-xr-xr-x` before today's columns; `ls -l` asks the same requests as before, and `ls -la` one `Stat` more, of the parent.
6. `crates/vfs-shell-wasm/tests/wire_roundtrip.rs`: the `Stat` reply and an `Entries` entry carry both members across the wire, and a message without them decodes both `false`.
7. `tests/shell/test_host.py`, as a named caller on the in-memory storage: `test -r`, `test -w` and `ls -l` agree with what `cat` and `>` then do on a list-only, a read-only, a writable and an owned file, and on a read-only mount.

## One line

The shell shows `r` and `w` from what the gate would let the caller do and `x` from the stored bit, carried on the rows `ls` and `stat` already judge, so `test -w`, `test -r` and `ls -l` never show a caller a right the gate would refuse, at no statement more.
