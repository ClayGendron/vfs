# A session is stored under its owner and its id, and remembers what it was shown: the work in ten parts

A plan, written on 2026-12-12 against `dev` at `e1a5c77f`. It is not a spec, and nothing is built. It writes out spec 4 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A session is stored and remembers", as ten parts. Part 1 is this page. Each of parts 2 to 10 is a spec in this folder, written to [the spec template](../templates/spec.md) in the order below, and each reads this page first. The work is converted from five earlier specs, which stay as sources: [the session's row](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md), [clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), [what a session remembers](../2026-11-22-the-session-remembers-what-it-read/spec.md), [turns, rewind and fork](../2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one/spec.md) and [a rewind that puts files back](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md). [The overview of 2026-11-22](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) maps them, and [the first cut of the session spec](../2026-11-22-a-session-is-stored-named-and-forked/spec.md), the handle, is built. Thirty-one rulings of 2026-12-12 change the sources, and they are listed below with what each reverses. Spec 2 of the ten is not on `dev`: it is specified on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` at `2ab0bf04`, under `agents/2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/`, and is cited here by its part numbers.

## The outcome wanted

A host that runs a chat application passes vfs two ids it already has: the id of the conversation and the id of the user's message. vfs keeps everything else, in the database the host already runs, so the next request can be served by another process.

- The conversation's id names a session. `fs.session(authority, id)` is the same call on the first message and the hundredth, does no I/O, and has nothing to open or close.
- A session remembers each file version it was shown. A change to a file that moved on since is refused, and the host carries no version from a read to a write.
- A session has a folder of its own under `/tmp`. Output a shell line prints beyond what its reply holds is saved there as a normal file. No other session reads or writes that folder, the same owner's other sessions included.
- Each user message starts a turn. A session is rewound to before a turn, with or without the files it changed, and forked at one.
- No part of this relies on the host's agent framework to keep state. The same calls serve LangGraph, the Vercel AI SDK, AG-UI or a loop a host wrote itself.

## The one idea: a session is its owner and its id

The owner of a session is the whole authority it was made for: the actor and the people it acts for. `owner_key(authority)` is built and gives 64 hexadecimal characters for it (`src/vfs/authority.py:496-517`).

A session is named by its owner key and its id together. Two owners that say one id have two sessions, and neither reaches anything of the other's. Nothing is claimed and nothing is refused, because two owners never meet at one name.

| What a session keeps | Where | Named by |
|---|---|---|
| Its row, its people, its turns and what it was shown | the kernel store, in the root storage's own database | owner key and id, then an integer key |
| Its folder and the files in it | the mount, as ordinary rows | the path `/tmp/<owner key>/<id>` |
| The right to use the folder | nowhere: it is worked out on each call from the handle the call came through | the handle's own owner key and id |
| What it changed in each turn | the mount, written with the change | the session and the turn, on the change's own record |
| Its calls | the call log of spec 2 | `session_id` and `turn_id` on a call's row, read with the call's caller |

The folder is opened by one right that is never stored. A call made through a session's handle holds `read_write` at that session's own folder and nothing else beneath `/tmp`, whatever grants its people hold elsewhere. A call made through another session, or through no session, holds nothing beneath `/tmp`. The system authority is the one exception. A grant names a principal, and two sessions of one owner are the same principals, so no grant can tell them apart; the handle can.

This is not a second gate. The session's right is added to the caller's compiled rights before the one judgement of rights runs, and no verb tests a path beneath `/tmp` for itself. [The study of prior art](research/2026-12-12-a-right-that-comes-from-the-callers-session-and-is-never-stored.md) found the same shape in Linux keys, in Postgres, in SQL Server and in the Unix terminal, and found that the two closest, Linux keys and Postgres, keep the session's right inside the one function that decides permission.

## Rulings made on 2026-12-12

Each is written into the part that owns it as a decision with its reason.

1. Decided 2026-12-12: turns, rewind and fork are part of 0.1.0, and vfs keeps every piece of a session's state. A host passes ids and nothing else. Reason: vfs must serve any agent framework, and a design that leans on one framework's checkpoints serves only that framework.
2. Decided 2026-12-12: a session is stored under its owner key and its id together, and its folder is `/tmp/<owner key>/<id>`. No call checks who holds an id, and no id is refused as taken by another owner. A session is carried to a changed set of people by a fork to the new authority, and the fork may keep the id. Reason: the global id existed so that `/tmp/<id>` named one folder, and it cost a check on every changing call that three reviews each found unsafe; and what protects the folder is the rule of ruling 9, which needs no id to be unique across owners.
3. Decided 2026-12-12: a session never refuses a change because the file was not shown to it. The kind `vfs.conflict.unread` is not made. `vfs.conflict.changed` stands. Reason: [the study of eight agent harnesses](research/2026-12-12-what-eight-agent-harnesses-do-with-a-file-the-agent-has-not-read.md) found one that refuses, one that asks a person and six that do neither, and the one that built the refusal as a stored record deleted it in April 2026.
4. Decided 2026-12-12: the record of what a session changed in a turn is written with the change, in the change's own transaction on the mount. Reason: a rewind that puts files back reads this record, and a row lost between a change and its record is a file the rewind silently leaves; spec 2 ruled that a record that must be certain is written with its change, by the mount.
5. Decided 2026-12-12: a session lives one year after its last use by default, and a host sets `session_lifetime` for less, for more, or for none. One year is the standard lifetime before vfs destroys anything for good by default. The trash's default becomes one year as well, which is [a spec of its own](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md). Reason: one figure a host can state, the figure the call log and the histories of spec 2 already keep, and a session with no lifetime leaves rows, stamps and files that nothing ever removes.
6. Decided 2026-12-12: the people a session was made for are stored in a table of their own, one row for each, and not as a list in one text column. Reason: "which sessions involve this person" is then one indexed query, the shape spec 2 ruled for a call's subjects and for the two histories.
7. Decided 2026-12-12: the argument that names where a rewind or a fork cuts is `before_turn`. The named turn is left out, and everything earlier is kept. Reason: a chat application holds the id of the message it throws away, a cut before the first turn can be said, and the name states both that the value is a turn and that the turn is excluded.
8. Decided 2026-12-12: a session's folder is kept. Reason: an agent needs one place where it is certain it may write, and the rest of a long output must be somewhere it can read.
9. Decided 2026-12-12: a session's folder is read and written only by calls made through that session. Another session of the same owner, a call with no session and a call over MCP reach nothing in it, by any verb, listing or search. No grant row is stored for a folder. A call that names a path beneath `/tmp` outside its own folder is refused, and the refusal names the path of the folder the call's session does have. Reason: temporary data must not pass from one conversation to another; a grant names people and so cannot separate two sessions of the same people; and a right worked out from the handle stores no row, changes no rights and adds nothing to a caller's rights as its sessions grow.
10. Decided 2026-12-12: no file beneath `/tmp` is indexed, and no search returns one. A session finds text in its own folder with `grep` and reads it with the file verbs. Reason: text that is in no index cannot be returned by a search of another session, whatever filter a search applies; and 600 to 1,200 files of cut output a day stay out of every index pass and out of the daily rebuild.
11. Decided 2026-12-12: only the system authority lists sessions and removes one. A named caller is refused both, its own sessions included. A call through a session may delete the files and the directories inside its folder, and never the folder itself, its owner's directory or `/tmp`; only the kernel makes and removes those. Reason: a listing and a removal are an operator's acts on a deployment, and a host that shows a person their conversations already runs code as the system; and a session's directories are the kernel's record of the session, not the session's own data.
12. Decided 2026-12-12: `fs.remove_session` leaves nothing of the session when it returns: its row, its people, its turns, what it was shown and the files of its folder are removed for good by that call, with no trash and no period in which it can be undone. Reason: a removal is an explicit act of the system authority, and temporary data that an operator removed must not stand anywhere a later read could reach it.
13. Decided 2026-12-12: no storage is mounted at or beneath `/tmp`. Every session's folder is in the root storage. Reason: the rule that closes a folder is applied inside the storage that holds it, so one storage holds them all and the rule is applied and tested in one place; a later spec may open it. This reverses the clipped output spec's decision 2.
14. Decided 2026-12-12: a session is stored under an owner id, not under the owner key. The owner id is readable, is made from the ids the application already provides, and is read off the authority a call is judged as; it is never an argument passed beside the authority. The actor's name is no part of it. The folder is `/tmp/<owner id>/<id>`. Reason: a path an agent reads and an operator types; an id that does not change when an agent is renamed; and a conversation id that arrives from a client reaches only the sessions of the caller the authority proves. This amends ruling 2, which stands in every other word.
15. Decided 2026-12-12: the principals a call acts for at once are a principal of a new kind, with one unique id that means exactly that set. It can never be named in a grant. It holds only what every one of its members holds, which is the rule built today for a set of subjects. It is specified and built in this work. Reason: an owner id must be one name, and a set of several principals has none today.
16. Decided 2026-12-12: a group is a principal a call can act for, and so can be a member of the new principal. It contributes what the group itself is granted, and by ruling 15 that can only narrow what the set holds.
17. Decided 2026-12-12: the people a session acts for are a party. A party of one is that one subject: it has no record, and its id is the subject's id. A party of several is a record vfs stores: an id vfs makes, and a row for each member. A party is not a principal. No call is judged as it, no grant names it, and it is a member of no group. A call for several people is judged member by member and holds what every member holds, as built. This replaces ruling 15, and it is the owner id of ruling 14: the folder is `/tmp/<party id>/<id>`. Reason: [the study](research/2026-12-12-how-other-systems-model-a-principal-a-group-and-several-people-in-one-call.md) found one principal a call in every system read and a set of people stored as a row with members in every chat system; rights need no change, and only the owner of a session needs the id.
18. Decided 2026-12-12: vfs stores a party's members and owns its id. The application names a party in one case only, to add a member or to remove one. Reason: a party is a concept of vfs, and an application that passes people on every call has no other use for the id.
19. Decided 2026-12-12: a call carries its people, and they must match. A call through a session reaches the party whose members are exactly the subjects of the call's authority. A call for other people is another party and another session. Reason: the people present are proven at the door on every call, as today; a call whose list is out of date finds no session and starts an empty one, where a session that supplied its own members would be judged for people who are no longer the whole room.
20. Decided 2026-12-12: a party holds many sessions, as a principal does. A member added to a party can read what every session of that party holds, in its folders and in what it was shown. A session that should share nothing is made for the new set of people, and vfs makes a party for that set. Reason: adding a person is a deliberate act, as joining a channel shows its history, and the other course stays open at no cost.
21. Decided 2026-12-12: one exact set of members has at most one party. An add or a remove that would make a second party of the same members is refused. Ruling 20 was given with duplicates allowed unless a problem was found, and two were: with two parties of the same members, a session id held by both names two sessions, and a new session has no party it belongs to by rule. Reason: with one party a set, a call's people name its party in one indexed read and nothing is picked.
22. Decided 2026-12-12: two parties may have the same members. A session is found by its people and its id together: it is the session of that id in a party whose members are exactly the call's subjects. A new session goes to the oldest party of its set, and a party is made when the set has none. An add or a remove is refused only when it would leave two parties of the same members each holding a session of the same id. This replaces ruling 21. Reason: [three readings](research/2026-12-12-what-a-list-of-principals-should-hold-read-for-identity-for-an-application-and-for-storage.md) found that ruling 21 strands a channel's sessions when a person leaves and the people who remain already have a party; finding a session by people and id together removes both problems ruling 21 was made for.
23. Decided 2026-12-12: vfs keeps a list of principals. Each has an id and a display name, so that who did a thing can be shown readably. A principal that has not been seen before is given a row on first sight and holds what anyone holds. The list is a spec of its own, outside this work, and it is not started until it is asked for. Reason: a name can only be shown if it is kept, and a row made on first sight leaves an application nothing to set up.
24. Decided 2026-12-12: vfs does not refuse a call because its principal was deleted. A principal that must be stopped is marked disabled by a method of its own, which the spec of the list decides. Reason: vfs authenticates nobody, and a check of the list on every call is a read of the kernel store on every call.
25. Decided 2026-12-12: no call is made as a group. A team's own work is done by a service principal that is a member of the group, named by a convention such as `sp:eng` for `group:eng`, and it holds the group's rights through a membership row that vfs guards: one call of the system authority makes the principal and the row, and neither is removed while the group stands. Other service principals join and leave the group by ordinary rows. This replaces ruling 16 and belongs to the spec of the list. Reason: a subject stays a person or a service principal, a process can be revoked alone, and a right held by a row can be audited and withdrawn where a right read from a name cannot; on `dev` at `9c41cb12` a service principal added to a group already reads and writes what the group holds and owns what it makes.
26. Decided 2026-12-13: a session is made for a party, and that is the first step of the API. One awaited call, `await fs.session(party=[ids], actor=id, id=...)`, finds the party and the session or makes them, and is the same call on the first message and on every later one. A party of one is made the same way. The people are plain ids; a verified token or an attested room is passed as `authority=` in their place. The session has an attribute `party` that holds the party's id and members, and a member is added and removed through it. A server that speaks MCP makes the session itself from the request. This replaces the outcome that making a session does no I/O, and the handle of `src/vfs/base.py:774`. Reason: a party's id is only known after a read, and an application that names people and a conversation should need no other object to start.
27. Decided 2026-12-13: a verb called directly on the file system with `authority=` stays, for set-up, for a batch job and for a call that has no conversation. Reason: a pipeline has no conversation, and nothing built is removed.
28. Decided 2026-12-13: a group's members are changed in batches by `add_members`, `remove_members` and `set_members`. `set_members` takes the whole list, works out the difference from the group's direct members, and writes only the adds and removes that differ. It belongs to the spec of the list of principals. Reason: an application syncs a group from its own directory, and a call per member is a round trip per member.
29. Decided 2026-12-13: the word team is not used for a group. The principal of ruling 25 is the group's service principal.
30. Decided 2026-12-13: the principals a session acts for are called an audience, and the word party is no longer used. Every ruling above that says party is read with audience in its place; the id's prefix is `audience:` and the session's attribute is `session.audience`. The word holds for a session nobody watches: a job that runs as one service principal has an audience of that one principal. The claim of a token that names the service the token is meant for is written as the token's audience in every page, and the arguments named `audience` at `src/vfs/mcp/auth.py:125` and `src/vfs/serve_options.py:83`, on `dev` at `9c41cb12`, keep their name. Reason: three readings that were given the two definitions without the words in use, and fifteen candidate words, each chose group for the set that rights are granted to and audience for the set a session acts for, each with party second; each placed team second for the group, so team reads as a group; and audience carries the reason for the rule, since the people who see the output are the people every read must be lawful for. Two of the three would choose party where a library also reads tokens, and vfs does; the word is chosen with that known, and the two uses are kept apart by always writing the token's.
31. Decided 2026-12-13: the actor is passed when a session is made, on every call that makes or finds one. The file system object holds no default actor. Reason: each line that makes a session then states in full who acts and for whom.

Rulings 13, 14, 17 to 20 and 22 are not yet carried into the parts below or into part 2, which still say owner key. [The probe of a name for a set](probes/part_3_a_name_for_a_set_of_principals_as_one_path_segment.py) and [its output](probes/part_3_output.md) show one readable encoding that gave 469 hostile sets 469 different ids, each a lawful path segment.

Ruling 15 is replaced by ruling 17, ruling 16 by ruling 25 and ruling 21 by ruling 22. Ruling 14 stands and is read with ruling 17. Rulings 23 to 25 and 28 are for a spec of the list of principals that is not yet written. Ruling 26 changes the first bullet of the outcome wanted and is not yet carried into it. Ruling 30 is not yet carried into the reference or into rulings 17 to 26, which still say party. [The study of a principal, a group and several people in one call](research/2026-12-12-how-other-systems-model-a-principal-a-group-and-several-people-in-one-call.md) read eleven systems and ran vfs on `dev`.

[The reference on principals, groups, service principals and parties](reference-how-principals-groups-service-principals-and-parties-work.md) shows these rulings as code and output. Each example is marked as running on `dev`, as planned by a ruling, or as proposed there with no ruling; its section 10 lists the fifteen proposals.

## Rulings in force

Each was ruled before 2026-12-12 and stands, as amended by the rulings above where noted.

- A session is a stored record and never a context manager. It is asked for with an authority and an id, and the same call names the same session whether or not it existed (the overview, rulings 10 and 11).
- An id may be given or made. A given id may hold anything one segment of a vfs path allows (the clipped output spec, ruling 6). The rule and the made id are built (`src/vfs/session_ids.py:41-80`).
- An anonymous caller owns no session, and the system authority is one owner (the first cut, decisions 5 and 6, built).
- A session stores no right. Every call is judged against its authority at the time of the call (the first cut, decision 4, built).
- Only a session is guarded, by one argument, `write_guard`, and a bare `fs.cli` line is not (the overview, ruling 16). Ruling 3 above leaves the guard one refusal.
- A turn is started with `start_turn(id)` (the overview, ruling 12). A rewind restores what earlier turns saw (ruling 13). A rewind that puts files back is all or nothing (ruling 20).
- `/tmp` is a special directory that exists in every vfs, a session has an attribute `temp_path`, and output is saved only where it was cut (the clipped output spec, rulings 1, 2 and 4).
- A call over MCP uses no session, and the session of a call is chosen in code and never by the model (the clipped output spec, rulings 7 and 9). A line with no session saves nothing (its choice 10).
- The name `fs.session` is kept (the overview, ruling 18).
- An order is a counter and never a clock, and a read adds no synchronous statement for any record (the overview, "Times and counters" and "Reads never write synchronously").

## What the tree holds on `dev`

Read at `e1a5c77f`.

- **The handle is built.** `fs.session(authority=None, id=None)` returns an `AsyncSession` with no I/O (`src/vfs/base.py:774-791`). The handle holds three slots, its authority, its file system and its id (`src/vfs/session.py:66`), and forwards every verb, `cli` and `exec` (`session.py:95-472`). The synchronous face has its twin (`src/vfs/sync_session.py:34`).
- **A vid and its precondition are built.** `write` takes `if_vid` and `if_vids` (`src/vfs/base.py:1198-1199`).
- **An earlier version is read whole.** `read` takes `version` (`src/vfs/base.py:970`) and `versions` lists them (`base.py:1046`).
- **The kernel store is built and holds one table.** `query`, `commit`, `upsert_rows`, `delete_where`, `put_behind`, `drain`, `register_destroyer` and `destroy_expired` are at `src/vfs/kernel_store/store.py:231`, `:243`, `:298`, `:353`, `:404`, `:446`, `:460` and `:466`. `KERNEL_FORMAT_VERSION` is 1 and the family holds `vfs_kernel_meta` alone (`src/vfs/models/kernel_rows.py:27`, `:54-70`).
- **A host's policies are built on the file system,** and none on a session (`src/vfs/base.py:805-824`).
- **A line's output has a budget and no place to save what is cut.** `output_bytes` bounds a line (`src/vfs/shell/budgets.py:70`). No `/tmp` directory is special, no `TMPDIR` is set, and the served line tool states that it saves no clipped output (`src/vfs/mcp/line_tool.py:7`).
- **Nothing of a session is stored.** No table, no stamp, no turn, no `write_guard`, no `temp_path`, no `start_turn`, `rewind`, `fork`, `sessions` or `remove_session`.
- **The pages describe the design of before these rulings.** [The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md) and the guides [Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md) and [Rewind a Conversation and Put Its Files Back](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md) state the global id, both refusals, `before=` and a session that does not expire.

## The ten parts

Each sentence is what is true when the part is done.

| # | Part | What is true when it is done | Converted from |
|---|---|---|---|
| 1 | The plan | This page is accepted, and every choice the five sources leave is assigned to the part that rules it. | none |
| 2 | A session's row | A call through a handle stores its session behind it under its owner key and its id, with one row for each of its people; a handle asks whether its own session is stored; only the system authority lists sessions and removes one, at once; and a session unused for a year is removed by `destroy`. | the session's row, decisions 1 to 3, 8 to 14, 16 and 18 |
| 3 | A session's folder | `/tmp` is a directory only the kernel changes, a session's folder is `/tmp/<owner key>/<id>`, only calls made through the session reach it and no grant is stored for it, nothing in it is indexed, a call that names another folder beneath `/tmp` is told where its own is, a line is told the folder, and the folder ends with its session. | clipped output, decisions 1 to 4, 7 and 8 |
| 4 | Cut output is a file | A stream a line through a session prints beyond its reply is saved under the folder's `output/` as a normal file, the reply names the whole path, and a line with no session is told that nothing was saved. | clipped output, decisions 5, 6 and 9 |
| 5 | What a session was shown | A session keeps the version of each file it was shown, a read writes that behind, a change through the session is sent with the version shown, and a change to a file that moved on is refused as `vfs.conflict.changed`. | what a session remembers |
| 6 | Turns | `start_turn` stores a turn at once, everything a handle does is filed under a turn, a session keeps its shell's directory and exported variables from one line to the next, and a call's row names its turn. | turns, decisions 1 to 11, 20 to 22 and 25 |
| 7 | A rewind of memory | `rewind(before_turn=)` removes that turn and every later one with what they were shown, puts the shell where the last kept turn left it, and changes no file. | turns, decisions 12 to 15 |
| 8 | A fork | `fork(id, before_turn=, authority=)` makes a new session that holds the turns before the cut, what they were shown and the shell's state, shares every file, and may belong to a new owner that shares a person with the old. | turns, decisions 16 to 19; the session's row, decision 17 |
| 9 | What a session changed | Every entry a session changes in a turn is recorded in the change's own transaction on the mount, with what it was before, so that no change of a session is ever missing from its record. | a rewind that puts files back, decisions 1 to 4 |
| 10 | A rewind puts files back | `rewind(before_turn=, files=True)` puts back every file the session changed in the removed turns, all or nothing, only where nobody else changed it since, and `preview=True` reports the same and changes nothing. | a rewind that puts files back, decisions 5 to 18 |

No part is the pages alone. Each part trues its own sections of the planned API page and the two guides as it lands, and removes the "designed and not yet built" notice from a section once what it describes is built.

## The order, and what waits on what

- Part 2 is first. Every other part stores its records under the row. It waits for spec 2's part 2, the rule for a principal's name, to land on `dev`: a session's row stores names as given.
- Parts 3 and 4 follow part 2, in that order. They land as one track: the row, the folder and the saved output.
- Part 5 follows part 2 and shares no code with parts 3 and 4, so the two tracks can be built side by side. Until part 6 lands, every stamp is filed under turn number 0.
- Part 6 follows part 5. Parts 7 and 8 follow part 6. Part 8 also follows part 3, for the folder a fork is given.
- Part 9 follows part 6, and waits for spec 2's part 5 to land on `dev`: the record of a change rides beside the id of the call that made it, which that part adds to a version's row.
- Part 10 follows parts 7 and 9.
- The job of spec 3's second part is not built. Parts 7 and 8 state what a rewind and a fork do to a session's waiting jobs, and the spec that builds the job carries it out.

Each part is one pull request that leaves the tree green.

## What each part owns

A name, a table or a rule is decided by exactly one part. Every other part cites it and does not decide it again.

- **Part 2** owns `vfs_sessions` and `vfs_session_subjects`, the key of a session, when the row is first written, `fs.sessions`, `session.exists`, `fs.remove_session`, `session_lifetime` and its default, the expiry and its destroyer, and the order in which a removed session's dependent rows are reclaimed.
- **Part 3** owns the rules of `/tmp`, the right a call through a session holds there and how it joins the caller's compiled rights, the refusal for a path beneath `/tmp` that is not the call's own folder and its words, the test that walks every op the kernel serves and shows that none reaches another session's folder, the form of the owner's segment of the path, `session.temp_path`, when the folder is made, what a host may mount at `/tmp`, the shell's `TMPDIR`, which directories beneath `/tmp` a session's own calls may remove (ruling 11), and how a folder is ended for good, before the mark of its session's row (part 2, decision 14).
- **Part 4** owns the names of the saved files, the words of the marker in a reply, what a line with no session is told, and how long a saved file lives.
- **Part 5** owns `vfs_session_stamps`, which calls leave a stamp and for how many rows, the write behind, how a session fills in a precondition, `write_guard`, the kind `vfs.conflict.changed` and its words, the bound on what one session remembers, and the session of a line run through a handle.
- **Part 6** owns `vfs_session_turns`, the rule for a turn id, `start_turn`, `turns`, the turn a handle files its records under, the shell state a session keeps, and what fills `turn_id` on a call's row.
- **Part 7** owns `rewind` without files, what it removes, what it does to waiting jobs, and that it cannot be undone.
- **Part 8** owns `fork`, the lineage columns, what is copied, shared and left behind, and the rule for a fork to another owner.
- **Part 9** owns where the session and the turn are written on a mount, what a storage reports of each entry a mutation changed, and what of this record a `destroy` removes.
- **Part 10** owns the walk that undoes a session's changes, the rule that an entry is put back only as the session left it, the report, the preview, and how the policies see a rollback.

## What each part rules that its source left

- **Part 2:** when a session is first stored now that no call claims an id; what a listing shows the system authority; what an expired row answers; how often `last_used_at` is moved.
- **Part 3:** whether the owner's segment is the whole key or a shorter form; whether the folder is made with the row or at first use; whether a file in the folder is versioned and goes to the trash as any other; how an index pass and a rebuild pass over `/tmp`; how the rule holds against a grant at `/`, against the floor a row's owner holds, at a trash path and where a host mounts a storage of its own at `/tmp`.
- **Part 4:** one file or two for a line's two streams; the extension; whether the blocks a tool call returns are saved the same way.
- **Part 5:** whether a listing, a glob, a grep or a search leaves stamps now that no refusal reads "not shown"; what a stamp the session has forgotten means; whether an append is held to a stamp; the size of the bound.
- **Part 6:** the characters of a turn id; what two handles of one session in two turns do; whether the shell's history is kept.
- **Part 7:** what a rewind to a turn the session does not have answers; what a handle in a removed turn is answered.
- **Part 8:** what a fork to an id its new owner already uses answers; whether a fork is given anything of its parent's folder.
- **Part 9:** whether the record is a column on a version's row, a table of the mount, or both; what is recorded for an entry that has no version, a directory or an edge.
- **Part 10:** how a made entry that stands where an older step needs the path is moved aside; whether a rollback is one step to a policy; what a destroyed version costs a rollback.

## Cost at the reference deployment

Sessions are 2 to 5 a person a day for 1,000 people, about 3,500 a day, and agent verb calls about 150,000 a day, of which about 37,500 change something (the session's row spec, "Cost").

- **The check that is not built.** The source read one row on every changing call and wrote a claim or a touch on some: about 37,500 reads and up to 48,000 writes a day. Ruling 2 removes all of it.
- **Grants.** The source made one grant row for each subject of each session that ran a line, 2,000 to 5,000 rights changes a day, each with a row of rights history under spec 2. Ruling 9 stores none. A call through a session carries one span more in its compiled rights, and a caller's rights do not grow with its sessions.
- **Rows standing at a year.** About 3,500 sessions a day is about 1,300,000 session rows standing, each with its turns and its stamps. Part 2 costs the row and its removal, and part 5 the stamps, which are the larger.
- **A lock.** No part takes a lock that a read waits behind. In part 2 no call through a handle waits on the kernel store at all: a use is written behind, on the store's own task.

## Earlier decisions this reverses

- **The clipped output spec, rulings 3 and 5 of 2026-12-05:** a grant on a path of the session's own, and an id unique across the whole vfs. Rulings 9 and 2. Its decision 4, a grant row for each subject of a session, falls with them.
- **The first cut of the session spec, decision 4:** every call through a handle is judged against its authority alone. Ruling 9 adds the one right a handle gives, at its own folder, and takes away every stored right beneath `/tmp`.
- **The session's row spec, decisions 4 to 7 and 15:** the check of a changing call, the claim, the refusal `vfs.exists` for an id another owner holds, the requirement on a save under `/tmp/<id>`, and the order of freeing an id. Ruling 2. Its decision 2, subjects as one text column, is reversed by ruling 6. Its decisions 12 and 14 and its choice 3, a named caller lists and removes its own sessions, are reversed by ruling 11.
- **The overview's ruling 16 and the read memory spec's decision 12:** `write_guard` as two refusals, and the kind `vfs.conflict.unread`. Ruling 3.
- **The ruling of 2026-11-23 on `session_lifetime`:** a session never expires unless a host sets a lifetime. Ruling 5.
- **The turns spec, decisions 12 and 16:** the argument `before`, and "there is no fork to another owner". Rulings 7 and 2.
- **The rewind spec, decisions 3 and 4:** `vfs_session_changes` in the kernel store, written after the change commits. Ruling 4.
- **The trash's 90 days** (`src/vfs/storage/backends/database/retention.py:66`). Ruling 5, in its own spec.

## Not checked

- Nothing was run. No statement of any part was probed on either engine.
- How a right that is not stored joins a caller's compiled rights was read from the grants module's docstring, which describes covers and holes over ranges of paths (`src/vfs/storage/grants.py:11-29`), and was not run. Whether a hole over `/tmp` holds against a grant at `/` and against the floor a row's owner holds was not read.
- The longest folder path is 5 bytes of `/tmp/`, 64 of the key, one separator and 255 of the id, 325 bytes, under the 1,024 a path may hold (`src/vfs/paths.py:41`). What is left for a file's own name beneath it was not worked out against the shell's programs.
- Whether spec 2's parts land on `dev` as written. Parts 6 and 9 name its columns `turn_id` and `call_id` from its branch at `2ab0bf04`.
- The five sources were read for their decisions and their tables. Their tests, costs and "Not checked" sections were not read line by line; each part reads its own source whole.
- No part has been reviewed.

## One line

A session is its owner and its id, kept in the host's own database with what it was shown, its turns and what it changed, with a folder under `/tmp`, and it is rewound and forked by the turn.
