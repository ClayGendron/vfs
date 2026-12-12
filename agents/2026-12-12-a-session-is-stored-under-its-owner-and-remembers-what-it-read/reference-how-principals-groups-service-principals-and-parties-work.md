# How principals, groups, service principals and parties work: a reference with examples

A reference written on 2026-12-12 against `dev` at `9c41cb12`. It is not a spec and nothing in it is newly built. It puts in one place how the four things are meant to work, with code and output, so that a difference in understanding shows as a wrong example. It follows [the plan](plan.md), rulings 14, 17 to 20 and 22 to 25.

Every example carries one of three marks.

- **Runs today.** The code runs on `dev` and the output shown was printed by [the probe](probes/reference_examples_that_run_on_dev.py).
- **Planned.** A ruling decides it and it is not built. The output shown is what the design gives.
- **Proposed.** No ruling decides it. This reference picked an answer so that the example is whole, and [section 9](#9-what-this-reference-decided-that-no-ruling-has) lists every such pick by number.

## 1. The four things in one table

| | Person | Service principal | Group | Party |
|---|---|---|---|---|
| What it is | someone the application signed in | a program with an identity of its own | a named set that grants are given to | the people one session acts for |
| Example id | `ann`, `u_8f3k` | `nightly-ingest`, `sp:eng` | `group:eng` | `party:7` |
| Who makes the id | the application | the application | the system authority | vfs |
| Can be the subject of a call | yes | yes | no | no; its members are |
| Can be named in a grant | yes | yes | yes | no |
| Has members | no | no | people, service principals, groups | people, service principals |
| What membership does | | | a member gains what the group holds | a call holds only what every member holds |
| Owns the files it makes | yes | yes | no | no; the file has no owner |
| Has sessions | yes | yes | no | yes |

Two words go with the table. The **subject** of a call is who the call is judged as. The **actor** is the program that made the call. A person at a terminal is both. An agent working for a person is the actor, and the person is the subject.

The one idea to hold on to: a group adds and a party narrows. A person in a group can do more. People in a party can, together, do less.

## 2. A principal: a person or a service principal

### 2.1 A person calls as themselves. Runs today.

```python
from vfs import AsyncVirtualFileSystem, Authority, Principal

fs = AsyncVirtualFileSystem()
ann = Authority.of(Principal("ann"))
await fs.read("/home/ann/notes.md", authority=ann)
await fs.write(path="/home/ann/todo.md", content="buy milk\n", authority=ann)
```

```text
subjects=['ann'] actor='ann' provenance='constructed' owner_subject='ann'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
write /home/ann/todo.md -> ok
a stranger: /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
anonymous : /company/handbook.md: read | /eng/design.md: vfs.unauthenticated | /home/ann/notes.md: vfs.unauthenticated | /deals/q4.md: vfs.unauthenticated
```

A principal vfs has never heard of, `zed` here, is not refused. It holds what everyone holds, which in this set-up is `read` at `/company`. A path it may not see answers `vfs.not_found`, so it learns nothing of what exists.

### 2.2 A program acts for a person. Runs today.

The application verifies a token and passes its claims. `sub` is the person and `act` is the program.

```python
from vfs.authority import authority_from_token

for_ann = authority_from_token({"sub": "ann", "act": {"sub": "helper-bot", "kind": "service"}})
```

```text
subjects=['ann'] actor='helper-bot' provenance='edge' owner_subject='ann'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
```

The call holds exactly what `ann` holds. The program adds nothing of its own. A file it creates is owned by `ann`, and the program's name is kept beside the version it wrote.

### 2.3 vfs does not sign anyone in

vfs authenticates nobody. The application decides who is calling and hands vfs an `Authority`. vfs believes it. Everything below is about what vfs does once it has been told who is calling.

### 2.4 The list of principals. Planned by ruling 23; the details are proposed.

vfs keeps one row for each principal it has seen: its id, its kind, and a display name.

```python
ann = Authority.of(Principal("u_8f3k", display_name="ann"))      # proposed: the name rides in at the door
await fs.read("/company/handbook.md", authority=ann)             # first sight: the row is made
await fs.principals(authority=Authority.system())
```

```text
id        kind     display_name  created_at        deleted_at
u_8f3k    user     ann           2026-12-12 09:14  -
```

- **First sight.** The first call that names an id, as a subject or as an actor, makes its row. The row is written behind the call, so no call waits for it and no call fails because of it.
- **A row changes no right.** A principal with a row and a principal without one hold the same.
- **The id is what everything stores.** Grants, memberships, file owners and session folders hold the id. A display name is a label on the row and is stored nowhere else.
- **A display name is not unique** and is never accepted as input. Two people may both be `ann`. No verb takes a display name where an id is expected.
- **The name is set once at the door** and is changed afterwards only by the system authority. A token issued before a rename would otherwise put the old name back.

```python
await fs.set_principal("u_8f3k", display_name="ann-lee", authority=Authority.system())
```

### 2.5 Who did this. The first half runs today.

Today the history of a file gives ids:

```python
await fs.versions("/eng/report.md", authority=Authority.system())
```

```text
version 2: subjects=['ann'] actor='ann' provenance='constructed'
version 1: subjects=['sp:eng'] actor='nightly-ingest' provenance='edge'
```

A listing row carries no owner and no actor today. With the list, the same history reads (proposed):

```text
version 2: by ann-lee (u_8f3k)
version 1: by eng-team (sp:eng) via nightly-ingest
```

The id is always shown beside the name, because names can clash and an agent must not act on a name. Where a principal has no name, or its name is its id, the id is shown alone.

### 2.6 Deleting a principal. Planned by ruling 24; the details are proposed.

```python
await fs.delete_principal("u_8f3k", authority=Authority.system())
```

- Its grants and its memberships are removed in every mount.
- Its row stays and is marked deleted. The id is never given to anyone else.
- Files it made keep its id as their owner. Ownership is not rewritten.
- **A later call for that id is not refused.** It is judged like any call: it holds what everyone holds, and it still holds an owner's rights on the files it made. Stopping a person from calling is the application's work, since the application signs people in.
- History shows it as `ann-lee (u_8f3k, deleted)`.

A way to mark a principal disabled, so that vfs itself refuses it, is not designed. Ruling 24 leaves it to a method of its own.

## 3. A group

A group is how a team is given rights. Only its name is special: it starts with `group:`.

### 3.1 Setting one up. Runs today.

```python
system = Authority.system()
await fs.set_posture("/", "none", authority=system)            # everyone holds nothing
await fs.set_posture("/company", "read", authority=system)     # everyone reads /company
await fs.grant("/eng", "group:eng", "read_write", authority=system)
await fs.add_member("group:eng", "ann", authority=system)
await fs.add_member("group:eng", "bob", authority=system)
await fs.add_member("group:staff", "group:eng", authority=system)   # a group inside a group
await fs.grant("/company", "group:staff", "read_write", authority=system)
```

Each of those answered `ok`. Then `ann`, calling as herself:

```text
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
write /company/handbook.md (through group:staff, which group:eng is in) -> ok
```

What `ann` holds is the sum of four things: what was granted to `ann`, what was granted to `group:eng`, what was granted to any group that `group:eng` is in, and what everyone holds. vfs walks up the chain and adds.

### 3.2 What a group is not. Runs today.

```text
Principal("group:eng") -> ValueError: a sub may not be '*' or start with 'group:': those name grant rows
authority_from_token({"sub": "group:eng"}) -> vfs.invalid
add_member("ann", "bob") -> vfs.invalid
```

No call is made as a group (ruling 25). A person has no members. Work that belongs to a team is done by a service principal in the group, in section 4.

### 3.3 Who may change rights. Runs today.

```text
ann, who holds read_write there, grants /home/ann to bob -> ok
bob then: /home/ann/notes.md: read
ann revokes it -> ok
bob then: /home/ann/notes.md: vfs.not_found
bob, who holds nothing there, grants /home/ann to zed -> vfs.not_found
ann adds a member to group:eng -> vfs.permission_denied
```

A caller that holds `read_write` at a path may grant and revoke there, so nobody grants more than they hold. Only the system authority changes who is in a group. Membership is stored in each mount, so `add_member(..., path="/eng")` picks the mount it is written to.

### 3.4 Team-owned files

"Owned by the team" in vfs means the files sit in a folder the team's group holds `read_write` at. Every member can read, edit, delete and re-share them, and nothing changes when the person who made a file leaves. The owner recorded on each file is whoever created it; the group's grant is what lets the team manage it.

## 4. A service principal

A service principal is a program with an identity of its own. To vfs it is a principal like a person, with `kind` set to `service`.

### 4.1 One process, one service principal. Runs today.

```python
ingest = authority_from_token({"sub": "nightly-ingest", "kind": "service"})
await fs.add_member("group:eng", "nightly-ingest", authority=system)
```

```text
subjects=['nightly-ingest'] actor='nightly-ingest' provenance='edge' owner_subject='nightly-ingest'
before any row : /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
add_member("group:eng", "nightly-ingest") -> ok
as a member    : /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
remove_member("group:eng", "nightly-ingest") -> ok
after removal  : /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
```

The process holds what the team holds and nothing of any person's. It keeps running when people leave. Removing its one row stops it, and the group is not touched.

### 4.2 The team's own service principal. The rights run today; the guard is planned by ruling 25.

A team has one service principal that stands for the team itself, named by convention `sp:<team>`. The application uses it to say "this is the team's work, not one person's and not one process's".

Today it is an ordinary member:

```python
await fs.add_member("group:eng", "sp:eng", authority=system)
team = authority_from_token({"sub": "sp:eng", "kind": "service",
                             "act": {"sub": "nightly-ingest", "kind": "service"}})
await fs.write(path="/eng/report.md", content="nightly numbers\n", authority=team)
```

```text
subjects=['sp:eng'] actor='nightly-ingest' provenance='edge' owner_subject='sp:eng'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
write /eng/report.md -> ok
ann edits /eng/report.md -> ok
```

The subject is the team's principal and the actor is the real process, so the history says both: the team's work, done by `nightly-ingest`.

With ruling 25 one call makes it, and vfs guards it (the call's name is proposed):

```python
await fs.add_team_principal("group:eng", display_name="eng-team", authority=system)
await fs.remove_member("group:eng", "sp:eng", authority=system)
await fs.delete_principal("sp:eng", authority=system)
```

```text
add_team_principal("group:eng")          -> ok: principal sp:eng (service, "eng-team"), member of group:eng
remove_member("group:eng", "sp:eng")     -> vfs.invalid: sp:eng is the team principal of group:eng
delete_principal("sp:eng")               -> vfs.invalid: sp:eng is the team principal of group:eng
```

- **The name gives nothing.** `sp:eng` holds the team's rights because of its membership row. A caller that arrives as `sp:other` with no row holds what everyone holds.
- **It lives as long as the group.** It is retired when the group is deleted, and not before.
- **Other service principals come and go.** `nightly-ingest` is added and removed with ordinary rows, as in 4.1.

### 4.3 Which one to use

| The work | Use | Why |
|---|---|---|
| One process that may need to be cut off alone | its own service principal, a member of the group | removing one row stops it |
| Work that is the team's, whoever runs it | the team principal as the subject, the process as the actor | files are owned by `sp:eng` and the history still names the process |
| An agent helping one person | the person as the subject, the agent as the actor | the agent holds exactly what the person holds |

## 5. A party

A party is the people a session acts for. It exists because an agent in a shared conversation shows its output to everyone there, so it may read only what every one of them may read.

### 5.1 Several people in one call. Runs today.

A trusted service tells vfs who is present:

```python
from vfs.authority import authority_from_attestation

bot = authority_from_token({"sub": "room-bot", "kind": "service", "scope": "vfs:attest-members"})
room = authority_from_attestation(bot, ["ann", "bob"])
```

```text
attest ['ann']
  subjects=['ann'] actor='room-bot' provenance='attested' owner_subject='ann'
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
attest ['ann', 'bob']
  subjects=['ann', 'bob'] actor='room-bot' provenance='attested' owner_subject=None
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: read
attest ['ann', 'bob', 'sp:eng']
  subjects=['ann', 'bob', 'sp:eng'] actor='room-bot' provenance='attested' owner_subject=None
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
attest ['ann', 'zed']
  subjects=['ann', 'zed'] actor='room-bot' provenance='attested' owner_subject=None
  /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
ann and bob write /eng/minutes.md -> ok
```

Four things to read off it.

- `ann` and `bob` together read `/deals/q4.md`, which each was granted, and not `ann`'s home, which only `ann` holds.
- Adding `zed`, who holds nothing, leaves only what everyone holds.
- Adding the team principal `sp:eng` keeps the call to what the team holds: `/deals` is gone. This is how a conversation is kept to one team's material, with nothing new to build.
- A file written for several people has no owner. The folder's grants govern it.

This much is the rule of rights, and it does not change. What is planned is where such a call's session is stored.

### 5.2 A party of one. Planned by ruling 17.

A session for one person is stored under that person's id. There is no party record.

```python
session = fs.session(Authority.of(Principal("ann")), "thread-7")
await session.cli("grep -r budget /company")
```

```text
session   thread-7
party     ann
folder    /tmp/ann/thread-7
```

### 5.3 A party of several. Planned by rulings 17 to 20 and 22.

The application passes the people and the conversation's id, exactly as today. vfs finds the party or makes one.

```python
room = authority_from_attestation(bot, ["ann", "bob"])
session = fs.session(room, "thread-42")
await session.cli("grep -r budget /eng")
```

```text
session   thread-42
party     party:1     members: ann, bob     (made by this call)
folder    /tmp/party:1/thread-42
```

- **vfs makes the id.** The application never chooses it and never passes it on a call.
- **A call carries its people, and they must match.** vfs reaches the party whose members are exactly the people on the call.
- **A party holds many sessions.** A second conversation of the same two people, `thread-43`, lands in `party:1` beside the first.
- **A party is no principal.** It is not judged, it is in no grant, and it is in no group.

```text
fs.grant("/eng", "party:1", "read")      -> vfs.invalid
Principal("party:1")                     -> ValueError
fs.add_member("group:eng", "party:1")    -> vfs.invalid
```

### 5.4 Someone joins. Planned by ruling 20.

`cy` joins the channel. The application chooses one of two things.

**Share what is there.** The application adds `cy` to the party. The session, its folder and what it remembers are now reachable by calls for all three.

```python
party = await fs.party_of(["ann", "bob"], session="thread-42", authority=system)     # proposed name
await fs.add_party_member(party.id, "cy", authority=system)                          # proposed name
room = authority_from_attestation(bot, ["ann", "bob", "cy"])
session = fs.session(room, "thread-42")
```

```text
party     party:1     members: ann, bob, cy
folder    /tmp/party:1/thread-42      (the same folder, with what was in it)
rights    what ann, bob and cy all hold
```

Adding a member shares every session of that party, `thread-43` included. `cy` can read files under `/tmp/party:1` that were made from data `cy` may not read directly. Adding a person is a deliberate act, like inviting someone to a channel with its history.

**Share nothing.** The application does not add `cy`. It simply calls for three people.

```python
room = authority_from_attestation(bot, ["ann", "bob", "cy"])
session = fs.session(room, "thread-42")
```

```text
party     party:2     members: ann, bob, cy     (made by this call)
folder    /tmp/party:2/thread-42      (empty)
```

`party:1` is untouched. It is reached again only by a call for exactly `ann` and `bob`.

### 5.5 Someone leaves. Planned by rulings 20 and 22.

```python
await fs.remove_party_member("party:1", "cy", authority=system)
```

```text
party     party:1     members: ann, bob
rights    what ann and bob both hold      (wider than before)
```

`cy` can no longer reach anything of `party:1`. Two parties may now have the same members, and that is allowed: a session is found by its people and its id together.

| Parties | A call for `ann` and `bob` with | Reaches |
|---|---|---|
| `party:1` {ann, bob} holds `thread-42`; `party:3` {ann, bob} holds `thread-50` | `thread-42` | `party:1` |
| the same | `thread-50` | `party:3` |
| the same | `thread-99`, a new conversation | `party:1`, the oldest party of that set |

One change is refused: an add or a remove that would leave two parties of the same members each holding a session with the same id. Had `party:3` also held a `thread-42`, the removal above would have answered:

```text
remove_party_member("party:1", "cy")  -> vfs.exists: party:3 has the same members and also holds thread-42
```

### 5.6 The list is out of date. Planned by ruling 19.

`cy` was added to `party:1`, and the application then makes a call that still names only `ann` and `bob`.

```text
party     party:4     members: ann, bob     (made by this call)
folder    /tmp/party:4/thread-42      (empty)
```

The call is not refused and it reaches nothing of `party:1`. It fails safe: a wrong list of people starts an empty session and can never open one that belongs to other people.

## 6. Four applications and how each is configured

### 6.1 A personal assistant: each person talks to their own agent

Nothing is set up in vfs for a person. Each request:

```python
claims = verify(request.token)                                   # the application's own check
authority = authority_from_token(claims, default_actor=Principal("assistant", kind="service"))
session = fs.session(authority, request.conversation_id)
reply = await session.cli(tool_call.line)
```

All of this runs today except the session's stored row and folder. What vfs holds afterwards (planned): a principal row for the person and one for `assistant`, the session under `/tmp/<person id>/<conversation id>`.

### 6.2 A company workspace with teams

Run once by the system authority, and again when the organisation changes. Runs today.

```python
system = Authority.system()
await fs.set_posture("/", "none", authority=system)
await fs.set_posture("/company", "read", authority=system)
for team, people in {"eng": ["ann", "bob"], "sales": ["cy", "dee"]}.items():
    await fs.grant(f"/{team}", f"group:{team}", "read_write", authority=system)
    for person in people:
        await fs.add_member(f"group:{team}", person, authority=system)
        await fs.grant(f"/home/{person}", person, "read_write", authority=system)
```

A person moving team is one `remove_member` and one `add_member`. A new person needs no call until they are given something: before that they hold what everyone holds.

### 6.3 A chat product with channels

Each request names who is present in the channel. The first two lines run today; the session's party is planned.

```python
service = authority_from_token(verify(service_token))            # holds the scope vfs:attest-members
room = authority_from_attestation(service, channel.member_ids)
session = fs.session(room, thread.id)
reply = await session.cli(tool_call.line)
```

| Event in the application | What the application calls | What vfs does |
|---|---|---|
| First message in a thread | nothing extra | makes the party and the session |
| A person joins, history shared | `add_party_member` | the same sessions, now for one more person, with narrower rights |
| A person joins, history not shared | nothing extra | a new party and empty sessions for the new set of people |
| A person leaves | `remove_party_member` | that person reaches nothing of the party; rights widen |
| The channel is for one team's work | include `sp:<team>` among the members | the call is kept to what the team holds |
| A one-to-one chat | `Authority.of` or a token | no party; the session is the person's own |

A server that speaks MCP passes the members the same way, in `params._meta["dev.vfs/members"]`, and that runs today.

### 6.4 A nightly job for a team

Set up once. The second line runs today. `add_team_principal` is planned, and until it is built the first line is `fs.add_member("group:eng", "sp:eng", authority=system)`.

```python
await fs.add_team_principal("group:eng", display_name="eng-team", authority=system)
await fs.add_member("group:eng", "nightly-ingest", authority=system)       # only if the job also calls as itself
```

Each run:

```python
team = authority_from_token({"sub": "sp:eng", "kind": "service",
                             "act": {"sub": "nightly-ingest", "kind": "service"}})
await fs.write(path="/eng/report.md", content=report, authority=team)
```

| Event | What the application calls | Result |
|---|---|---|
| The person who wrote the job leaves | nothing | the job runs on; nothing was theirs |
| The job must be stopped | stop issuing its token, and `remove_member` if it was a member | the team and its files are untouched |
| The team is dissolved | delete the group | `sp:eng` is retired with it |

## 7. What happens when

| Event | The application | vfs |
|---|---|---|
| A person signs in for the first time | passes their id, and a display name if it has one | makes a row; the person holds what everyone holds |
| A person is renamed | `set_principal(id, display_name=...)` | one row changes; every stored id is untouched |
| A person leaves | stops signing them in; `delete_principal(id)` | removes their grants and memberships; keeps their files, their id and a marked row |
| A person is granted something before ever calling | `grant(path, id, level)` | writes the grant and makes the row |
| A process is retired | stops its token; removes its membership rows | nothing else changes |
| A conversation gains or loses a person | section 5.4 and 5.5 | as there |

## 8. What is built and what is not

| Thing | State on `dev` at `9c41cb12` |
|---|---|
| A person or a service principal as subject; a program as actor | built |
| Groups, nesting, grants, postures, who may change them | built |
| Several people in one call holding what all hold | built |
| The history of a file naming subjects and actor by id | built |
| A session handle | built, and stores nothing yet |
| A session's row, its folder under `/tmp`, what it remembers | planned in this work |
| A party record, its id, adding and removing members | planned in this work, rulings 17 to 20 and 22 |
| The list of principals, display names, delete | planned as a spec of its own, rulings 23 and 24 |
| The team principal's guard | planned with the list, ruling 25 |
| A principal marked disabled | not designed |

## 9. What this reference decided that no ruling has

Each line is a pick made so that an example could be written. Any of them can be overturned by number.

1. A display name is 1 to 64 characters of letters, digits, `.`, `_` and `-`, with no space. It follows the earlier statement that a display name fits in a path and has no space.
2. A display name arrives at the door, as `Principal(id, display_name=...)`, fills an empty name once, and is changed afterwards only by `fs.set_principal`.
3. A principal is shown as `name (id)`, and as the id alone where it has no name or the two are equal.
4. Naming an id in a grant or a membership makes its row, as a call does.
5. A deleted principal's row stays and is never made live again by a call. Its calls are judged like any other.
6. A group has a row in the list, for its display name.
7. `party:` is a reserved prefix: no principal, no grant and no member of a group may carry it. `sp:` is a convention and is not reserved, since the name gives no right.
8. A party's id is `party:` and a number that is never used twice.
9. The calls are `fs.party_of`, `fs.add_party_member` and `fs.remove_party_member`, for the system authority only.
10. A party's members are people and service principals, never a group and never a party. A conversation is kept to a team's material by the team principal as a member.
11. A party that shrinks to one member keeps its id and its sessions.
12. The team principal is made by `fs.add_team_principal(group)`, and a group is deleted by a call of its own that retires it.
13. In a path, a person's id is escaped where it holds a character a path segment cannot, so `auth0|5f7c` is stored under `/tmp/auth0%7C5f7c`.

## In one line

A person or a service principal calls, a group adds to what its members hold, a party narrows a shared session to what all its people hold, and the list of principals only gives each id a name.
