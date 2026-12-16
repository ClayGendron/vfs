# A caller has a home at `/home`, and is shown its own part of everyone else's

A draft, written on 2026-12-15. It is not reviewed, and nothing is built. It is part 18 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it has no source among the earlier directories: the ruling of 2026-12-15 on the root's layout made it, and [part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md) records that ruling. Every claim about the tree below is read on the work branch, whose `src/` is that of `dev` at `c279eb26`, unless it names `dev` at `29591618`. `dev` at `29591618`, which builds the session spec, was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 1 on where `owner_segment` moves and who has a home, decision 2 on how a storage learns it is a root and why the home is compiled before the cache, decisions 3 and 4 argued without the session folder as precedent, decision 4's exemption from `posture_below_open`, decision 8's `HOME` modelled on `TMPDIR`, and decision 11's landing. The restated decisions and the new choice 7 have not been reviewed. The probe was run again on the merged tree with the default in-memory storage and printed what it printed before. Every answer quoted from a run is from [the probe](probes/part_18_what_a_caller_sees_of_its_own_home_and_of_a_file_shared_from_anothers.py), whose [output](probes/part_18_output.md) is beside it. The probe put this part's rule in place by hand, with a posture and three grants, and ran the rights that are built.

## The outcome wanted

A caller that nobody has granted anything has one place it may always write, and it is where an agent expects it:

```
$ echo $HOME
/home/ann
$ echo "draft" > ~/notes.md
$ ls /home
ann
```

Ann shares one file with Ben by a grant. Ben then sees that file, and nothing else of Ann's, wherever he looks:

```
$ ls /home                      # as ben
ann  ben
$ ls /home/ann/q3
plan.md
$ grep -r launch /              # finds /home/ann/q3/plan.md and none of ann's other files
```

A third caller sees neither Ann's home nor Ben's. One tree, the same path for everyone, and each caller shown its own part of it: the file system looks like Unix and behaves as a shared drive does. A host writes no grant for any of this.

## Builds on

- **Ownership**, on `dev`: a caller with exactly one subject owns the rows it makes, and a set of subjects, the system and a caller with no name own nothing (`owner_subject`, `src/vfs/authority.py:353-365`). An owner passes at its own row whatever is granted (the owner floor, `src/vfs/storage/grants.py:51`).
- **Grants**, on `dev`: "principal holds level at and below path_prefix", for a principal or a group, with the maximum over every row that covers a path (`grants.py:3-6`). A caller's compiled rights "grow with its grants, never with the number of other principals on the mount" (`grants.py:11-15`).
- **The road**, on `dev`: a directory a caller holds nothing at is shown bare where something beneath it is shown to that caller (`src/vfs/storage/backends/database/listings.py:96-98`).
- **How rights are compiled**, on `dev`: `resolve_authority` reads the caller's grant rows, adds a row for each posture change in flight, and hands the rows to `Resolution.compile` (`src/vfs/storage/backends/database/rights.py:342-398`, `:207-220`). At `29591618` that body is `_sealed_resolution` (`rights.py:462-502` there, the row for a posture change in flight at `:495`). Where the storage keeps session folders it seals `/tmp` out of the compile before the compile is cached under `RightsKey`, whose key is the subjects, their stamp and the relabels in flight (`rights.py:498-499`, `:299-304` there). `resolve_authority` then joins a call made through a session with its folder in memory, after the cache, since the folder depends on the session and the key does not hold it (`Resolution.through`, `rights.py:249-271`, `:448-459` there).
- **How a storage learns it is a root**, at `29591618`: the kernel calls `keep_session_folders()` once, at construction, on a root storage that is a `SupportsSessionFolders`; that sets `keeps_folders` and drops the rights cache (`src/vfs/base.py:562-567`, `src/vfs/storage/backends/database/backend.py:1566-1572` there). The fact is held by the storage object and not by the database (`documentation/maintainers/session-folders.md:17` there).
- **The owner's segment**, at `29591618`: `owner_segment` writes an owner id as one segment of a path so that two ids never give one segment; `ann` and `ada@example.com` are their own segments, and `auth0/ada` is `auth0%2Fada` (`src/vfs/session_folders.py:55-77` there). `TMP_ROOT` and `beneath_tmp` are defined in `src/vfs/paths.py` and re-exported from `vfs.session_folders` (`session_folders.py:21-22` there).
- **The session folder's make**, at `29591618`: the kernel makes `/tmp/<owner's segment>/<id>` in the root storage when a session's handle is opened, before any write, by calling `make_session_folder`, a member of `SupportsSessionFolders` (`src/vfs/base.py:1196-1201` there). The make reads what stands in its own transaction and writes only where nothing stands (`src/vfs/storage/backends/database/session_folders.py:1-14` there). Where `/tmp` has no posture yet, the make writes nothing; `_seal_tmp` makes `/tmp` and sets everyone's posture there to `none`, by the storage's own `mkdir` and `set_posture`, in transactions of their own, and the make runs again; a rival that lost the race finds the posture and goes on (`backend.py:1583-1600`, `:2084-2091` there). A root storage's compile seals `/tmp` out of every stored right (`rights.py:498-499` there).
- **The posture at `/tmp` and retention**, at `29591618`: a named caller's retention pass at a trash head is refused wherever a posture of the mount is below `read_write` (`posture_below_open`). The posture row at `/tmp` is left out of that test where the storage keeps folders (`src/vfs/storage/backends/database/trash.py:895-902` there), pinned by `tests/base/test_session_folder.py:606-622` there.
- **`TMPDIR`**, at `29591618`: the host adds `TMPDIR`, the caller's session folder, to the environment of every line from the caller's authority (`_with_tmpdir`, `src/vfs/shell/host.py:586-591` there). It is one of the variables in `HOST_SET`, "set for every line; a session never keeps one" (`host.py:164-165` there), a list the Rust crate declares (`crates/vfs-core/src/shell_binding.rs:53` there). `ENVIRONMENT` is a constant that seeds `START_STATE`, the state a session's shell starts with and keeps across lines (`host.py:153-158`, `:167` there).
- **Who owns a session**, at `29591618`: the owner id of a session is `system` for the system, the one principal's id for one principal, and an audience's id, `audience:<key>`, for several people (`owner_id_of`, `src/vfs/session_records.py:200-208` there). A caller with no name owns no session (`session_records.py:265-266` there).
- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: `/home` is one of the root's seven names (decision 1), no storage is mounted at or beneath it (decision 9), and its listing in `ls /` is this part's to rule (decision 10).

## Terms

- **Home.** The directory `/home/<owner's segment>` of the root storage, for a caller that has one.
- **A caller that has a home.** One whose authority has exactly one subject and is neither the system nor without a name: the callers `owner_subject` answers a name for.
- **Home rule.** The right a caller holds at and beneath its own home without a stored grant, by decision 2.
- **Shared.** Granted by a stored row, to a principal or a group, at a file or a directory.

## What the code does today

Run on 2026-12-15 by the probe, on the default file system. The system made `/home`, set its posture to `none`, and granted each of three callers `read_write` at `/home/<name>`, where no row was stored.

- **A grant at a path that holds no row does not let its holder make that path.** Ann's `write` of `/home/ann/notes.md` answered `vfs.not_found` at `/home`; with `parents=True` it answered `vfs.permission_denied` at `/home`; and her `mkdir /home/ann` answered `vfs.not_found` at `/home`. Her `stat` of `/home` and of `/home/ann` answered `vfs.not_found` at `/home`. Once the system had written the three directories, each owned by its caller, the same `write` succeeded with no parents.
- **A caller writes in its own home and nowhere else beneath `/home`.** Ann's write into `/home/ben` and her write of `/home/planted.md` each answered `vfs.permission_denied`.
- **An owner shares a file by a grant.** Ann's `grant` of `read` to Ben at `/home/ann/q3/plan.md` succeeded. Her `grant` to herself at `/home/ben` answered `vfs.not_found`.
- **The one who was shared a file is shown that file and the road to it.** As Ben: `ls /home` answered `/home/ann` and `/home/ben`; `ls /home/ann` answered `/home/ann/q3` alone; `ls /home/ann/q3` answered `plan.md` alone; `read` of the plan succeeded and `read` of `budget.md` beside it answered `vfs.not_found`. With no scope, `glob`, `grep` and `search` each answered `plan.md` and none of Ann's other three files, two of which hold the word searched for.
- **A caller who was shared nothing is shown nothing.** As Cat: `ls /home` answered `/home/cat` alone, `ls /home/ann` answered `vfs.not_found`, and the three pattern verbs answered no row.
- **An owner is not shown another's home.** As Ann: `ls /home` answered `/home/ann` alone.
- **A set of subjects is shown what every member holds.** As Ann and Ben together: `ls /home` answered `/home/ann`, and the listings and the pattern verbs answered the shared plan alone.
- **What a listing costs.** As Ben, warm, on SQLite with transaction control counted: `ls /home` issued 8 statements, and `ls /home/ann` and `ls /home/ann/q3` 6 each.
- **A line has no home.** `HOME` is `/` for every caller (`ENVIRONMENT`, `src/vfs/shell/host.py:151-156`), and `cd ~ && pwd` printed `/`, run by part 2's layout probe.

## The problem

Principals reach vfs in a token. There is no table of users, so no moment at which a host could make each one a place to write and grant it. Under a posture that closes the root, which is the posture a deployment holding an enterprise's data wants, a new caller can write nowhere until someone writes a grant with that caller's name in it. A host with a thousand users writes a thousand grants or opens a directory to everyone. And the shell an agent is given has `HOME=/`, so `~`, `cd` and every habit built on them mean nothing.

The second half of the problem is already solved, and nothing says so. A drive is useful because one person can hand a file to another without moving it and the other can find it without being told where it is. The run above shows that the rights on `dev` do exactly that. What is missing is a place for it to happen that every caller has, and tests that hold it.

## Decisions

1. **A caller that has a home has it at `/home/<owner's segment>`.** Ruled 2026-12-15, with the root's layout. The segment is `owner_segment` of the caller's one subject, the rule built at `29591618` for `/tmp/<owner's segment>`. It moves to `src/vfs/paths.py` so that both read one function, and `vfs.session_folders` re-exports it, as it already re-exports `TMP_ROOT` and `beneath_tmp` (`src/vfs/session_folders.py:21-22` at `29591618`). A set of subjects, the system and a caller with no name have no home. A home follows `owner_subject` and not a session's owner id: one principal has the same segment in both, so ann's folders are beneath `/tmp/ann` and her home is `/home/ann`, while the system's sessions have folders beneath `/tmp/system` and an audience's beneath `/tmp/audience:<key>`, and neither has a home (`owner_id_of`, `src/vfs/session_records.py:200-208` at `29591618`). Reason: these are the callers that own what they make, and the rest own nothing for reasons that hold here too: a home for a caller with no name would be one home for every such caller, and an audience is a session's owner, not a caller. Precedent: `owner_subject` (`authority.py:353-365`; `:402-413` at `29591618`).
2. **The home rule is one grant row that is compiled and not stored.** The kernel tells its root storage that it is a root once, at construction, by a member beside `keep_session_folders`, `keep_homes()`, which sets `keeps_homes` and drops the rights cache as `keep_session_folders` does (`src/vfs/base.py:562-567`, `src/vfs/storage/backends/database/backend.py:1566-1572` at `29591618`). It is called on a root that keeps session folders and on one that does not, since both keep homes. Where a storage keeps homes and its caller has a home, the compile in `_sealed_resolution` adds `GrantRow(<subject>, <home>, "read_write")` to the rows it hands `Resolution.compile` (`rights.py:462-502` at `29591618`). The row is made from the authority alone, so it costs no statement. It is compiled before the cache because it depends only on the subjects, which are the cache's key (`RightsKey`, `rights.py:241-246`; `:299-304` at `29591618`), so a cached compile stays good for as long as it is today. A session's folder is joined after the cache because it depends on the session, which the key does not hold (`rights.py:448-459` at `29591618`). There is no session narrowing (`Narrowing` holds `NONE` alone, `src/vfs/authority.py:114-117`): a call made through a session holds its owner's home as any call of that owner does, and its folder besides. `grants` does not list the row. Reason: the caller's name is known only when it calls, so there is no earlier moment to store a row at; and a rule that every compile applies cannot be forgotten for one user. Precedent: the row the compile adds for a posture change in flight (`rights.py:393`; `:495` at `29591618`), and the seal of `/tmp`, which the compile applies to every caller before the cache (`rights.py:498-499` at `29591618`). It is choice 3.
3. **The kernel makes a home the first time its owner writes there, and no read makes one.** Run: a grant at a path that holds no row does not let its holder make that path. So where a mutation by a caller at or beneath its own home finds no row at the home, the kernel first makes `/home`, where that is absent, and the home directory, as the system, in the transaction that writes; the home's row is owned by the caller and `/home` by nobody. Then the write is judged as any write is, so a deeper directory that is missing still needs `parents=True`. A `stat` or an `ls` of a caller's own home that holds no row answers a bare directory and an empty listing, written nowhere. Reason: a read never writes; and a first `echo x > ~/notes.md` that failed for want of a directory the caller is not allowed to make would be a rule nobody could guess. The make is at the first write, and not at a moment of its own as a session's folder is: a session's folder is made when its handle is opened, but no caller opens a home, so a first write is the first moment the kernel knows a home is wanted. A home is made for a person and never ended, so there is no life to claim and no rival make of another life to lose to, which the folder's separate transactions and its retry exist for. A make at the first write costs nothing for a caller who never writes, and most callers of a read-heavy day never do. The session folder's make is not a precedent: it is eager, runs in transactions of its own, and seals first in others.
4. **`/home` is closed to everyone the first time a home is made, unless a host has said otherwise.** In the transaction that first makes `/home`, where no posture row stands at `/home`, the kernel writes one: `none`. A host that sets a posture at `/home`, before or after, has the one it set. Reason: a fresh mount starts at `read_write` for everyone (`src/vfs/base.py:2582`), and under it every home would be every caller's to read and write; a home is private until its owner shares from it. The row is written when no row is stored beneath `/home`, so no row is relabelled, and it is written in the transaction that writes, beside the two directories, so a home is never made beneath an open `/home`. The posture row at `/home` is left out of `posture_below_open` where the storage keeps homes, as the row at `/tmp` is where it keeps folders (`src/vfs/storage/backends/database/trash.py:895-902` at `29591618`), so the first home made on an open root does not refuse every named caller's `destroy()` at a trash head. Reason for the exemption: the kernel wrote the row itself, and a host that left its root open did not choose to close its retention pass. It is choice 2.
5. **What a caller is shown beneath `/home` is what its rights answer today, and tests hold it.** Its own home whole; of another's, each file or directory shared with it or with a group it is in, and the road to each; of everyone else's, nothing, and no sign that a home is there. A `glob`, `grep` or `search` that names no scope answers a shared file among the caller's own. So "shared with me" is `ls /home`, and "everything shared with me" is `glob '/home/*/**'`. No view is added for it. Reason: run, every one of these holds on `dev`; a second address for a shared file would be a second thing to keep true.
6. **An owner shares by the grant verbs, and a share is a stored row.** `grant` and `revoke` at a file or a directory beneath a caller's home are admitted for that caller by the home rule, as they are admitted today for a caller who holds `read_write` there (`grant_refusal`, `rights.py:983-1024`). The grantee is a principal or a group, at any level a grant may carry. Reason: run. What a caller with very many such rows costs each call was measured in [a work directory of its own](../2026-12-15-a-caller-who-holds-many-single-file-grants/research.md), and is not this part's to rule. It found that point reads stay flat while the rights cache holds the caller, and that the unindexed scan of `grep` and `search`, the road of `ls`, the cold compile and the visible set each grow with the caller's one-file grants, from between 100 and 1,000 grants on. Three changes that keep every answer the same remove most of that growth.
7. **`ls /` lists `/home` for the system and for every caller that has a home.** It is a bare row where no row is stored, beside the four of part 2's decision 10, and the stored row where one is. `ls /home` of a caller whose home holds no row lists that home, bare, beside what is shared with it. Reason: `cd ~` must not fail on a file system where the caller has written nothing.
8. **`HOME` of a line is the caller's home.** `HOME` is modelled on `TMPDIR` (`_with_tmpdir`, `src/vfs/shell/host.py:586-591` at `29591618`). A function beside `_with_tmpdir` sets it for every line from the caller's authority: the home of a caller that has one, and `/` for any other. `HOME` joins the crate's `HOST_SET` (`crates/vfs-core/src/shell_binding.rs:53` at `29591618`), so a session never keeps one and an `export HOME=` lasts the line. `HOME` leaves `ENVIRONMENT`, the constant that seeds `START_STATE` (`host.py:153-158`, `:167` at `29591618`). A line still starts in the `cwd` it is given, `/` by default. Reason: `~` is how a shell names the one place a caller may always write; and a value that depends on the caller cannot sit in a constant start state that a session keeps across lines. It is choice 4, and how it is set is choice 7.
9. **Homes are a file system's, and a host turns them off.** The constructor takes `homes: bool = True`. With `False` the kernel does not call `keep_homes()` on its root storage, so no row is added to a compile, no home is made, no posture is written and `HOME` is `/`; `/home` is still a name the root keeps, and a host that makes directories there governs them by its own grants. Reason: a host that already maps its users to directories of its own should not have a second place they may write. It is choice 1.
10. **A home has no quota, no group and no end.** No limit is set on what a home holds. No directory is made for a group: a shared place is a directory a host makes and grants to a group, in a mount or in the root. Nothing happens to a home when its owner stops calling, since vfs is told of no such event; the files stay, owned as they were, and the system reaches them as it reaches any row. Reason: each is a policy a host holds and vfs has no fact to decide it by.
11. **The work lands as one pull request, after part 2's layout.** It carries `keep_homes`, the row in the compile, the make, the posture and its exemption from `posture_below_open`, the bare rows, `HOME` and its place in the crate's `HOST_SET`, the move of `owner_segment`, the constructor keyword and the tests. It runs `scripts/ci.sh`, `scripts/docs.sh check` and the Postgres leg through the `db_test` skill, since the compile and a write change, and `cargo test -p vfs-core`, since `HOST_SET` changes.

## Cost

| Addition | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| One row in a caller's compile | per compile that misses the cache | one `GrantRow` among the caller's own; no statement | constant |
| The home's make | once for each caller, ever | the reads the write's parent check already makes, and at most three writes: the posture, `/home` and the home | 1,000 callers make 1,000 homes over the life of a deployment |
| The posture at `/home` | once for a root storage, ever | one row | constant |
| A bare row for a home or for `/home` | per `ls /`, `ls /home` and `stat` of an unmade home | constant rows merged under a page's frontier; no statement | at most `limit + 1` rows sorted |
| `HOME` | per line | one string | constant |

A write beneath a home that is made costs what it costs today: the parent check finds the home's row and nothing more is asked. No statement is added to a read. No statement grows with the number of callers, since each compile holds its own caller's one row. No lock is taken beyond the write's own. The make writes the posture row and two directories in the writer's transaction, so two first writes by one caller at once are one unique-key race on the home's path, which the write path already resolves for any path. Run: `ls /home` costs a caller who was shared one file 8 statements with transaction control counted. What it costs a caller who was shared thousands is answered by the measurement named in decision 6: the road of an `ls` grows with the caller's grants, and drawing it from the owner's own prefixes and a join to the grant rows brings it back to a few statements. The exemption of `/home` from `posture_below_open` adds one bound to a read that already runs once for each retention pass.

## Left as it is

- **The rights model**, whole: rows only widen, a posture labels rows, an owner passes at its own row, and a set of subjects holds what every member holds.
- **The grant verbs**, their gate and the rows they write.
- **The road** and every listing rule.
- **`/tmp`** and the session's folder: the session spec's, built at `29591618`, with its make, its seal, its folder join and `TMPDIR`.
- **A mount**, which holds a host's data under the grants the host writes. No home is made in a mount.
- **A line's `cwd`**, which a host passes.

## Tests

Each is written first and seen failing, except those marked as a pin of behaviour that holds today. Counts and states, never clocks. A conformance row runs on the memory and SQLite legs, and on Postgres where `VFS_TEST_POSTGRES_URL` is set.

- `tests/test_paths.py`: `home_of` answers `/home/ann` for one subject `ann`, `/home/auth0%2Fada` for `auth0/ada`, and `None` for a set of two, for the system and for a caller with no name.
- A grants conformance row, in `tests/support/grants_contract.py`, under a root posture of `none`: a caller's first `write` of `/home/<it>/notes.md` with no parents succeeds and leaves `/home` owned by nobody, the home owned by the caller, and one posture row, `none`, at `/home`; a second caller's first write writes no second posture row. Counted with the statement spy of `tests/support/statements.py`: a write beneath a made home issues what the same write issues today.
- The same row: two first writes by one caller at once leave one home; a first write where a host set `/home` to `read` leaves that posture.
- `tests/storage/database/test_rights.py`: the compile of a caller that has a home holds its home at `read_write` with no grant row stored; the compile of a set of two subjects, of the system and of a caller with no name holds no such span; a storage that was not told `keep_homes()` adds none, whether or not it keeps session folders; the compile is served from the cache on the second call; and a call through a session of that caller holds both its home and its folder.
- `tests/base/test_homes.py`, the retention pass, modelled on `tests/base/test_session_folder.py:606-622` at `29591618`: on a root set to `read_write`, a named caller's `destroy()` destroys an expired deleted file; a first write into a home then writes the posture `none` at `/home`; and the same caller's `destroy()` still succeeds and destroys the next expired file.
- `tests/base/test_homes.py`, new, the shared drive: the listings, reads and pattern verbs of the probe for an owner, for the one a file was shared with, for a third caller and for a set of the first two, each answering exactly what the probe answered. A pin of behaviour that holds today, for everything but the home rule itself.
- The same file: an owner's `grant` and `revoke` beneath its home succeed with no stored grant to the owner; its `grant` at another's home answers `vfs.not_found`; its write into another's home and into `/home` itself answer `vfs.permission_denied`.
- The same file, before a home is made: `stat` of a caller's own home answers a bare directory, `ls` of it answers no row and no error, `ls /home` lists it, `ls /` lists `/home`, and no statement writes.
- The same file, a share to a group: a file granted to `group:eng` is shown to a member and not to another caller.
- `tests/shell/test_host.py`: `echo $HOME` prints the caller's home, `cd ~ && pwd` prints it before anything is written there, `echo x > ~/notes.md` makes the home, and for a set of two subjects `HOME` is `/`. Through a session, `export HOME=/x; echo $HOME` prints `/x`, and the next line of the same session prints the caller's home again, as `TMPDIR` is held today.
- `tests/base/test_homes.py`, `homes=False`: no span, no make, `HOME` is `/`, and a write beneath `/home` is judged by stored grants alone.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`; the Postgres leg through the `db_test` skill; `cargo test -p vfs-core`.

## Scope

In: `src/vfs/paths.py` (`home_of`, and `owner_segment` moved from `session_folders.py`); `src/vfs/session_folders.py` (the re-export of `owner_segment`); `src/vfs/storage/protocol.py` and `src/vfs/storage/backends/database/backend.py` (`keep_homes`); `src/vfs/storage/backends/database/rights.py` (the row in the compile); the write path of `src/vfs/storage/backends/database/` (the make and the posture); `src/vfs/storage/backends/database/trash.py` (the exemption of `/home` from `posture_below_open`); `src/vfs/base.py` and `src/vfs/sync.py` (the constructor keyword, the call of `keep_homes` and the bare rows); `src/vfs/shell/host.py` (`HOME`); `crates/vfs-shell` and `crates/vfs-core` (`HOME` in `HOST_SET`); the tests named; and the documentation named below.

Out, and where each goes:

- `/home` as a name of the root and the refusal of a mount there: part 2.
- What a caller who holds very many single-file grants costs a call, and what would make it cheaper: [the measurement](../2026-12-15-a-caller-who-holds-many-single-file-grants/research.md). It found that point reads stay flat while the caller's rights are cached, and that the unindexed scan, the road, the cold compile and the visible set grow with the caller's one-file grants. It recommends three changes that keep every answer the same; building them is work of its own.
- A directory for a group, a quota, and what is done with a home whose owner is gone: a host's, by decision 10.
- A home in a storage of its own, mounted at `/home`: not built. It is choice 5.
- Sharing with everyone from inside a home, by a posture an owner sets: not built. A posture is a developer's verb (`base.py:2584`), and whether an owner may set one beneath its own home is a ruling of its own.

## What the docs must say

- A new page, `documentation/how-to/give-each-caller-a-home.md`: what a home is and who has one; that it is made by the first write; that `/home` is closed to everyone by one posture row a host may replace; how a caller shares a file and what the other caller then sees, with the listings above; that a group's shared place is a directory the host grants; and `homes=False`.
- `documentation/explanation/the-root-of-a-file-system.md`, part 2's new page: the line for `/home`.
- `documentation/reference/shell.md`: `HOME` and `~`, and that the host sets `HOME` for every line as it sets `TMPDIR`.
- `documentation/maintainers/session-folders.md:7` at `29591618`, which names `owner_segment` in `vfs.session_folders`: it is defined in `vfs.paths` and re-exported there, and a home is made by the same rule.
- `documentation/reference/access-levels.md`: the home rule beside the owner floor, as the two rights no stored row gives.
- The docstrings of `AsyncVirtualFileSystem` (the keyword), of `resolve_authority` and of `owner_subject`.

## Earlier decisions this reverses

- **`HOME=/` for every caller** (`src/vfs/shell/host.py:152`), and `HOME` as a variable of `ENVIRONMENT` that a session keeps (`host.py:153-158` at `29591618`), by decision 8.
- **"A fresh mount starts at `read_write`"** (`base.py:2582`), for the one directory `/home` of a root, by decision 4.
- **`owner_segment` as a name of the session module**, at `29591618`, by decision 1: it moves to `vfs.paths` and is re-exported from `vfs.session_folders`, where it was.

## Not checked

- No test was run and nothing was built. The text has not been reviewed.
- The probe granted each caller its home by a stored row. That a row added to the compile behaves as that stored row did is read from `Resolution.compile`, which takes rows and does not ask where they came from; it was not run.
- How the write path learns that a missing parent is the caller's own home, and whether the make can sit in the transaction that writes on both engines without a second round trip, was not read. The folder make at `29591618` was read and does not answer it, since it runs in transactions of its own.
- `owner_segment`, the seal of `/tmp`, the folder join, `keep_session_folders`, `TMPDIR` and the exemption of `/tmp` from `posture_below_open` were read in the code at `29591618`; the rules this part adds beside them were not run.
- Whether a named caller's retention pass, once `/home` is exempt from `posture_below_open`, reaches deleted rows beneath other callers' homes was not read; at `29591618` the same pass takes no root beneath `/tmp` (`src/vfs/storage/backends/database/trash.py:709` there), and whether `/home` needs that bound too is open.
- Whether `HOME` can join `HOST_SET` without a change to the shell's own handling of `~` in `crates/vfs-shell` was not read.
- Whether a posture row written at `/home` where a host has set one at `/` behaves as the probe's `set_posture` did was run only on a default file system.
- The statement counts are from SQLite alone, with transaction control counted, for a caller who was shared one file.
- Whether `grants` should list the home rule was not weighed against what it lists today for an owner.
- What an everyone-level posture set inside a home does to `ls /home` for other callers was not run.

## Choices to confirm

1. **Whether homes are on unless a host turns them off.** The side taken: on (decision 9). The other side is off unless asked for, so a host that never thought about homes has no place a caller may write that it did not grant.
2. **Whether `/home` is closed to everyone by default.** The side taken: closed, by one posture row the kernel writes when the first home is made (decision 4). The other side leaves `/home` at whatever the root's posture gives, so a file system open to everyone has homes open to everyone.
3. **Whether the home rule is a compiled row or a stored grant.** The side taken: compiled (decision 2). The other side stores a grant when the home is made, which `grants` then lists and a host can revoke for one caller, at the cost of a row for each caller and a home that a `revoke` can orphan.
4. **Whether a line starts in the caller's home.** The side taken: it starts where the host says, `/` by default, and `HOME` names the home (decision 8). The other side makes the default `cwd` the home, as a login does.
5. **Whether a storage may be mounted at `/home`.** The side taken: no; homes are rows of the root storage (part 2's decision 9). The other side lets a host keep homes in a database of their own, which needs the home rule and the make in a storage that is not the root.
6. **Whether a service has a home.** The side taken: any caller with one named subject has one, of kind `user` or `service` (decision 1). The other side gives one to a `user` alone.
7. **How a line's `HOME` is set.** The side taken: host-set, as `TMPDIR` is, for every line from the caller's authority, and named in the crate's `HOST_SET`, so a session never keeps it (decision 8). The other side makes `HOME` an ordinary variable a session keeps, seeded once from the caller; a session stored before this part lands would then lack it, and a session of an audience would carry whichever value it first kept.

## One line

A caller with one name holds its own directory at `/home` by a rule that stores nothing, the kernel makes that directory at its first write and closes `/home` to everyone else, and the rights already built show each other caller exactly the files shared with it.
