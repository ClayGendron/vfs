# A right that comes from the caller's session and is never stored: prior art in Unix, Linux, Plan 9, Postgres, SQL Server and Kubernetes

A research memo of 2026-12-12. It asks one question for ruling 9 of [the plan](../plan.md): a call made through a session holds `read_write` at that session's own folder under `/tmp`, by a rule worked out from the handle and stored nowhere. Is that a second gate beside the judgement of rights, and has any system that guards shared data done the same? It adds to [the study of temporary space of 2026-12-05](../../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/research/studies/02-temporary-space-in-operating-systems-and-databases.md), which asked where temporary space lives and not how it is guarded.

## Sources

Each clone was made or refreshed on 2026-12-12, beside this checkout. Each license was read. Nothing was copied.

| Project | Commit | Date of commit | License | What was read |
|---|---|---|---|---|
| PostgreSQL (`postgres/postgres`) | `5338f87` | 2026-12-12 | PostgreSQL License | `src/backend/catalog/aclchk.c`, `src/include/utils/rel.h`, `src/backend/storage/buffer/bufmgr.c`, `doc/src/sgml/ref/create_function.sgml` |
| Linux (`torvalds/linux`), a sparse clone | `c7e6e95` | 2026-12-11 | GPL-2.0, studied and not copied | `security/keys/permission.c`, `Documentation/security/keys/core.rst`, `fs/proc/base.c`, `fs/proc/self.c`, `Documentation/filesystems/proc.rst`, `drivers/tty/tty_io.c`, `drivers/tty/tty_jobctrl.c` |
| Plan 9 (`plan9foundation/plan9`), a sparse clone | `ed1a9c2` | 2025-10-28 | MIT | `lib/namespace`, `sys/man/2/fork`, `sys/man/3/dup`, `sys/man/3/env` |
| Linux man-pages (`mkerrisk/man-pages`, a mirror that stopped in 2021) | `ae6b221` | 2021-09-02 | per page | `man4/tty.4`, `man2/open.2`, `man7/unix.7`, `man7/keyrings.7`, `man7/credentials.7` |
| Kubernetes (`kubernetes/kubernetes`), a sparse clone | `b63bb47` | 2026-12-09 | Apache-2.0 | `plugin/pkg/auth/authorizer/node/node_authorizer.go` |
| SQL Server documentation (`MicrosoftDocs/sql-docs`) | `ca50182` | 2026-12-11 | CC BY 4.0 | `docs/relational-databases/tables/tables.md` |

## What was found

Five shapes, the closest first.

### 1. A right from the caller's session, added inside the one check

- **Linux keys.** A key's permission mask has four classes: possessor, user, group and other (`Documentation/security/keys/core.rst:203-204`). A caller possesses a key when it has a searchable link to it from one of its own keyrings (`core.rst:1140-1142`), and one of those keyrings is the session's (`core.rst:141`). The one function that decides a key's permission picks the user, group or other bits and then, where the key is possessed, adds the possessor bits (`security/keys/permission.c:55-83`). The right of the session is one more input to the one check. The man page states the same: possessor is "an additional category" beside the usual three (`man7/keyrings.7:76-78`, `:313-314`).
- **Postgres.** The function that returns a role's rights on a schema has a branch for the session's own temporary schema: it reads no stored access list and returns every ordinary right on the schema when the role may create temporary tables in the database (`src/backend/catalog/aclchk.c:3632`, `:3674-3681`). The data of another session's temporary table is refused to every caller, with "cannot access temporary tables of other sessions" (`src/backend/storage/buffer/bufmgr.c:800-802`, `:1298-1300`, `:1394-1396`). That refusal is held at each entry point of the buffer manager, and the comment above the test says that any new entry point must do the same (`src/include/utils/rel.h:692-707`).
- **SQL Server.** A local temporary table is "visible only to the current connection for the user" and is dropped when the connection ends (`docs/relational-databases/tables/tables.md:41`).

### 2. One name that means the caller's own thing

- **The Unix terminal.** `/dev/tty` is "a synonym for the controlling terminal of a process, if any" (`man4/tty.4:36`), and Linux resolves it from the calling task (`drivers/tty/tty_io.c:1832-1842`). A session in Unix is the set of processes of one login, and what a process may do with the terminal follows from its place in the session: a process outside the foreground group of its own controlling terminal is signalled and not served (`drivers/tty/tty_jobctrl.c:33-45`, `man7/credentials.7:132`). The file's mode bits say nothing of this.
- **Linux `/proc`.** `/proc/self` is resolved from the caller (`fs/proc/self.c:11-16`). A file under `/proc/<pid>` is opened only when the caller may trace the target, a test of the relation between two processes that the file's mode bits do not hold (`fs/proc/base.c:423`, `:445`, `:733-742`). The mount option `hidepid=invisible` hides other users' processes altogether (`Documentation/filesystems/proc.rst:2400-2417`).
- **Plan 9.** `/fd/n` is file descriptor n "in the current process" (`sys/man/3/dup`, lines 22 to 24), and the files of `/env` differ from one process group to another once a group has split its environment (`sys/man/3/env`, lines 35 to 36).

### 3. Isolation by name space: another session cannot name the place

- **Plan 9.** Every process has a name space, shared with its parent or copied from it (`sys/man/2/fork`, lines 59 to 61). The standard name space binds `/usr/$user/tmp` over `/tmp` (`lib/namespace:42`). The temporary space is separate for each user and shared by every session of that user.
- **Linux.** A mount name space gives a service or a login its own `/tmp`. The study of 2026-12-05 reads `PrivateTmp=` and `pam_namespace`, sections 2.

### 4. The handle is the right

- **A Unix file descriptor.** A file opened with `O_TMPFILE` is an "unnamed temporary regular file" (`man2/open.2:796`): no path leads to it, and only a holder of the descriptor reaches it. A descriptor can be handed to another process over a socket (`man7/unix.7:478`), and the receiver then reads the file whatever its own rights at the path would have been.

### 5. A rule made for one case, beside the general grants

- **Kubernetes.** The node authorizer answers a request from a node's agent from a graph of what is bound to that node: a secret is readable only when a pod on that node uses it (`plugin/pkg/auth/authorizer/node/node_authorizer.go:44-51`). No role binding stores this. It runs in the same chain of authorizers as the general, stored rules.

## What it means for ruling 9

1. **The shape is old and common.** A right that follows from the session a caller is in, and is stored in no access list, is in Unix job control, in Linux keys, in Postgres and in SQL Server.
2. **In the two closest cases it is not a second gate.** Linux keys and Postgres put the session's right inside the one function that already decides permission. vfs does the same when the hole over `/tmp` and the cover over the session's folder are added to the caller's compiled rights before the one judgement runs, and no verb tests a path beneath `/tmp` for itself.
3. **Where the rule is held at many entry points, each new one must repeat it.** Postgres's comment says so of its buffer manager. The answer for vfs is the same single judgement, and a test that walks every op the kernel serves and shows another session's folder is not reached through any of them.
4. **A per-user temporary space does not separate sessions.** Plan 9's `/tmp` is per user, and so was a grant for each owner. Linux keys, Postgres and SQL Server separate by session.
5. **An implicit name is a hazard, and an explicit path is not.** Postgres searches the temporary schema first by default, and its manual warns that a function running with its owner's rights must put that schema last or another object can stand in for the one it meant (`doc/src/sgml/ref/create_function.sgml:797`). A session's folder is an absolute path that holds the owner key and the id, a line is told it in `TMPDIR`, and no shorter name resolves to it.
6. **Hidden is stronger than refused.** `hidepid=invisible` and Postgres's per-session alias both keep a caller from learning what other sessions exist. The refusal of ruling 9 answers as for a path that is not there.
7. **Who names the session is the boundary.** In every system read, the kernel or the server makes the session and a program cannot claim another's. In vfs a host's code names the session with `fs.session(authority, id)`, and a model never does. The rule separates one conversation's agent from another's. It does not protect a session from the host's own code, which holds the system authority in any case.

## Not checked

- Nothing was run on any of the systems.
- Linux's mount name spaces, `PrivateTmp=` and `pam_namespace` were not read again; they are taken from the study of 2026-12-05.
- The man-pages mirror is of 2021. The pages read describe interfaces that have not changed in what is cited, which was not confirmed against a current copy.
- MariaDB's temporary tables were searched for in its documentation clone and the statement was not found.
- Windows, macOS and the phone systems were not read.
- How vfs's own range algebra composes a hole over `/tmp` with a grant at `/` and with the floor a row's owner holds. Part 3 probes it.

## One line

A right that comes from the caller's session and is stored nowhere is how Linux keys, Postgres, SQL Server and the Unix terminal already work, and the two closest keep it inside the one permission check, which is where vfs puts it.
