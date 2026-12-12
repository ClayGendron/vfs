# What a list of principals should hold: three readings, for identity, for an application and for storage

A research memo of 2026-12-12. It asks one question for rulings 23 to 25 of [the plan](../plan.md): if vfs keeps a list of principals, each with an id and a display name, and makes a row for a principal the first time it is seen, what exactly should the list do? Three readings were made independently against `dev` at `9c41cb12`, each from one concern: the life of an identity, an application built on vfs, and the storage of vfs itself. Each skimmed prior art in the clones beside this checkout. It adds to [the study of a principal, a group and several people in one call](2026-12-12-how-other-systems-model-a-principal-a-group-and-several-people-in-one-call.md), whose sources table gives each clone's commit and license. The list of principals is work of its own and is not part of this work directory's spec; this memo is kept here until that work has a directory.

## What was read

| Project | What was read |
|---|---|
| PostgreSQL | `src/include/catalog/pg_authid.h:35`, `src/backend/catalog/pg_shdepend.c:706`, `:1592`, `doc/src/sgml/ref/drop_role.sgml:39`, `src/backend/commands/user.c:361-363` |
| Mattermost | `server/public/model/user.go:98`, `:1091-1099`, `server/public/model/bot.go:34-38`, `server/public/model/config.go:503` |
| Zulip | `zerver/models/users.py:546-582`, `zerver/actions/users.py:111-163`, `:484-502` |
| Matrix specification | `content/appendices.md:565-567`, `content/client-server-api/modules/instant_messaging.md:196-226` |
| Linux man-pages | `man5/passwd.5`, `man2/stat.2` |
| vfs at `9c41cb12` | `src/vfs/authority.py:538`, `src/vfs/models/rows.py:175`, `:871`, `:882-886`, `:903`, `src/vfs/storage/backends/database/rights.py:263-273` |

Fifteen of the cited lines were printed after the readings came back, and each held what was claimed of it. The rest were not checked a second time.

## What the prior art does

- Postgres keeps roles in one catalog and names them by number in every access list (`pg_authid.h:35`). It refuses to drop a role that anything still depends on (`drop_role.sgml:39`, `pg_shdepend.c:706`) and offers a command to hand what the role owns to another (`pg_shdepend.c:1592`). It reserves a name prefix for its own roles (`user.c:361-363`).
- Linux stores a number on the file and finds the name when the file is listed.
- Mattermost keeps a unique user name beside a free nickname and marks a user deleted with a time, never removing the row (`user.go:98`). A bot has a user id, a display name and an owner (`bot.go:34-38`).
- Zulip keeps a full name that is not unique and a flag for an active user (`users.py:573`). Deleting a user puts a stand-in in its place so that old messages still name someone (`actions/users.py:111`).
- Matrix says that display names which clash "MUST be disambiguated before showing them to the user" (`instant_messaging.md:200`).

## Where the three readings agree

1. The list is one table in the kernel store, keyed by the principal's id as a string compared bytewise. A mount keeps the string and joins to nothing. A number in place of the string cannot be shared between the kernel store and the database of each mount.
2. A display name is a label. It is not unique, no verb takes one as input, it is no part of a path, and it decides no right. Where there is no name the id is shown.
3. Making a row changes no right. A principal with no row holds what it holds today, and a grant or a membership may name an id that has never called.
4. A token does not overwrite a stored name. The first sight may fill an empty name; after that a rename is a call of the system authority. Otherwise a token issued before a rename puts the old name back.
5. A deleted principal leaves a marker for good, and its id is never used for another. A file keeps its owner's id. Ownership is not rewritten: one person owning a hundredth of ten million files is 100,000 rows in each mount, and the version rows beside them. Grants and memberships are removed mount by mount, in chunks, and the removal can be run again after a failure because the mark is made first.
6. A team's service principal holds the team's rights through something stored, never through the spelling of its name. A right that comes from a name has no row to revoke, no row in the history of rights, and cannot be withheld from one mount. The prefix `sp:` is reserved and no row is made for it on first sight, so an identity provider cannot give a team's rights by issuing that id.
7. A group has a row in the list too, for its name and its life. It is still no caller.
8. A first release leaves out a time of last sight, which is a write on every call; names that are unique; renaming an id; groups read from a token; and syncing a directory.

## Where they differ

- **Whether the list is a gate.** The reading for identity refuses every call that names a disabled or a deleted principal and refuses a call when the list cannot be read. The reading for an application refuses a disabled or deleted principal and holds that a missing row never fails a call. The reading for storage refuses to build any check on a call: it is a read of the kernel store on every call, and stopping a person is the application's work, since the application authenticates.
- **Where the team's link is kept.** For identity, on the principal's row, read by every mount as a membership; that reading doubted it itself, because the rights of a mount would then be worked out from the kernel store. For an application and for storage, a membership row in each mount, written by one call.
- **How a name is shown.** For identity, always the name with the id beside it. For an application, the id is added only where two principals share a name, which needs the whole list to decide.

## What the readings found in rulings already made

- Ruling 21, one party for one exact set of members, strands sessions. When a person leaves a channel the application removes that person from the party; if the people who remain already have a party, the removal is refused and the channel's sessions cannot be reached by the people left. Ruling 22 replaces it.
- The owner's floor outlives a delete. A deleted id that is still issued tokens keeps the rights of an owner on the files it made, unless a call for it is refused. Ruling 24 accepts this.
- A delete is not one transaction across the mounts. A failure part way leaves grants standing in some mounts until the delete is run again.
- An application that passes a new value as the subject of each request fills the list without bound, and nothing outside vfs caps it.
- A membership row is per mount, so a mount added after a team was made has no row for the team's service principal until one is written.

## The cost of making a row on first sight, as the reading for storage puts it

No call sends a statement for the list. Each process keeps a map of the ids it has seen, and an id that is new to the process is queued behind the call, the way a session's use is. The queue is flushed with one read by a list of ids and one insert of the ids that are missing, with `ON CONFLICT DO NOTHING`, the same text on both engines. At about 3,000 principals and eight processes that is at most 24,000 queued rows a day against 150,000 calls. A room of 64 people costs 64 lookups in the map, and on its first sight one read and one insert of 64 rows. Nothing here was run on either engine.

## Not checked

- No statement was run on SQLite or on Postgres.
- Slack, GitHub, Databricks, Entra, SCIM and Kubernetes were described from memory in the readings and are not relied on above.
- Whether a deferred task may be queued from a read verb under the kernel store's rules.
- What a delete costs across many mounts.
- Whether a display name with no space survives the names an identity provider holds, such as a given name and a family name.

## In one line

The three readings agree on one list in the kernel store that is a label and a marker and never a source of rights, and they differ only on whether a call is ever refused because of it.
