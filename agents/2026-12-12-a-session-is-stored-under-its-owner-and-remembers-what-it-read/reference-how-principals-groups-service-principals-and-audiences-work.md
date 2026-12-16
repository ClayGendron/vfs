# How principals, groups, service principals and audiences work: a reference with examples

A reference written on 2026-12-12 and revised on 2026-12-13, against `dev` at `9c41cb12`. It is not a spec and nothing in it is newly built. It puts in one place how the four things are meant to work, with code and output, so that a difference in understanding shows as a wrong example. It follows [the plan](plan.md), rulings 14, 17 to 20 and 22 to 32. Rulings 17 to 26 say "party" where this reference says "audience", by ruling 30.

Every example carries one of three marks.

- **Runs today.** The code runs on `dev` and the output shown was printed by [the probe](probes/reference_examples_that_run_on_dev.py).
- **Planned.** A ruling decides it and it is not built. The output shown is what the design gives.
- **Proposed.** No ruling decides it. This reference picked an answer so that the example is whole, and [section 10](#10-what-this-reference-decided-that-no-ruling-has) lists every such pick by number.

## 1. The four things in one table

| | Person | Service principal | Group | Audience |
|---|---|---|---|---|
| What it is | someone the application signed in | a program with an identity of its own | a named set that grants are given to | the people one session acts for |
| Example id | `ann`, `u_8f3k` | `nightly-ingest`, `sp:eng` | `group:eng` | `audience:7` |
| Who makes the id | the application | the application | the system authority | vfs |
| Can be the subject of a call | yes | yes | no | no; its members are |
| Can be named in a grant | yes | yes | yes | no |
| Has members | no | no | people, service principals, groups | people, service principals |
| What membership does | | | a member gains what the group holds | a call holds only what every member holds |
| Owns the files it makes | yes | yes | no | no; the file has no owner |
| Has sessions | yes | yes | no | yes |

Two words go with the table. The **subject** of a call is who the call is judged as. The **actor** is the program that made the call. A person at a terminal is both. An agent working for a person is the actor, and the person is the subject.

The one idea to hold on to: a group adds and an audience narrows. A person in a group can do more. People in an audience can, together, do less.

## 2. A session is the first step

An application starts by making a session, for one principal or for an audience of several. Everything a conversation does goes through that session. Planned by rulings 26 and 32.

```python
from vfs import AsyncVirtualFileSystem

fs = AsyncVirtualFileSystem()

session = await fs.session("thread-7", principal="ann")                               # one person
session = await fs.session("thread-7", principal="ann", actor="helper-bot")           # an agent for one person
session = await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")    # several people

await session.read("/eng/design.md")
await session.cli("grep -r budget /eng")
```

- **`principal`** is the one principal the session acts for, as a plain id.
- **`audience`** is the list of principals the session acts for, when there are several. It is always a list of ids. The application never makes, names or passes an audience: it passes the people, and vfs finds the audience of exactly those people or makes it. `audience=["ann"]` is the same session as `principal="ann"`: an audience of one is still an audience.
- **`actor`** is the program making the calls. Left out, the one person is their own actor. For several people it must be given.
- **The first argument** is the conversation's id, which the application already has.
- **The call is the same on the first message and the hundredth.** The first time it makes the audience and the session. Every later time it finds them.

The session knows its audience:

```python
session.audience.id        # "ann" for one person; "audience:1" for several, made by vfs
session.audience.members   # ("ann", "bob")
```

**A direct call stays.** A verb called on `fs` with `authority=` is kept for work that has no conversation: set-up by the system authority, a batch job, a one-off call (ruling 27). Section 3 uses direct calls, because they run today and show the rule of rights with nothing else in the way.

**A server that speaks MCP makes the session itself**, from the request it receives. Nothing above is written by the application in that case.

## 3. A principal: a person or a service principal

### 3.1 A person calls as themselves. Runs today.

```python
from vfs import Authority, Principal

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

### 3.2 A program acts for a person. Runs today.

```python
for_ann = Authority.on_behalf_of({Principal("ann")}, actor=Principal("helper-bot", kind="service"))
```

```text
subjects=['ann'] actor='helper-bot' provenance='constructed' owner_subject='ann'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
```

The call holds exactly what `ann` holds. The program adds nothing of its own. A file it creates is owned by `ann`, and the program's name is kept beside the version it wrote. Through a session this is `fs.session(id, principal="ann", actor="helper-bot")`.

### 3.3 vfs does not sign anyone in

vfs authenticates nobody. The application decides who is calling and tells vfs. vfs believes it. Everything in this reference is about what vfs does once it has been told who is calling. [Section 7](#7-when-identity-arrives-as-a-token) covers the one case where the telling is done with a token.

### 3.4 The list of principals. Planned by ruling 23; the details are proposed.

vfs keeps one row for each principal it has seen: its id, its kind, and a display name.

```python
session = await fs.session("thread-7", principal="u_8f3k")     # first sight: the row is made
await fs.set_principal("u_8f3k", display_name="ann", authority=Authority.system())
await fs.principals(authority=Authority.system())
```

```text
id        kind     display_name  created_at        deleted_at
u_8f3k    user     ann           2026-12-12 09:14  -
```

- **First sight.** The first call that names an id, as a member of an audience or as an actor, makes its row. The row is written behind the call, so no call waits for it and no call fails because of it.
- **A row changes no right.** A principal with a row and a principal without one hold the same.
- **The id is what everything stores.** Grants, memberships, file owners and session folders hold the id. A display name is a label on the row and is stored nowhere else.
- **A display name is not unique** and is never accepted where an id is expected. Two people may both be `ann`.
- **A display name is set by the system authority**, with `fs.set_principal`, or in bulk with `fs.set_principals`. An application calls it when a person signs up and when they are renamed.

### 3.5 Who did this. The first half runs today.

Today the history of a file gives ids:

```python
await fs.versions("/eng/report.md", authority=Authority.system())
```

```text
version 2: subjects=['ann'] actor='ann'
version 1: subjects=['sp:eng'] actor='nightly-ingest'
```

A listing row carries no owner and no actor today. With the list, the same history reads (proposed):

```text
version 2: by ann-lee (u_8f3k)
version 1: by eng (sp:eng) via nightly-ingest
```

The id is always shown beside the name, because names can clash and an agent must not act on a name. Where a principal has no name, or its name is its id, the id is shown alone.

### 3.6 Deleting a principal. Planned by ruling 24; the details are proposed.

```python
await fs.delete_principal("u_8f3k", authority=Authority.system())
```

- Its grants and its memberships are removed in every mount.
- Its row stays and is marked deleted. The id is never given to anyone else.
- Files it made keep its id as their owner. Ownership is not rewritten.
- **A later call for that id is not refused.** It is judged like any call: it holds what everyone holds, and it still holds an owner's rights on the files it made. Stopping a person from calling is the application's work, since the application signs people in.
- History shows it as `ann-lee (u_8f3k, deleted)`.

A way to mark a principal disabled, so that vfs itself refuses it, is not designed. Ruling 24 leaves it to a method of its own.

## 4. A group

A group is how many principals are given the same rights. Only its name is special: it starts with `group:`.

### 4.1 Setting one up. Runs today.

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

### 4.2 Members in batches. Planned by ruling 28.

```python
await fs.add_members("group:eng", ["cy", "dee", "eli"], authority=system)
await fs.remove_members("group:eng", ["bob"], authority=system)
await fs.set_members("group:eng", ["ann", "cy", "fay"], authority=system)
```

```text
add_members     added: cy, dee, eli        already members: -
remove_members  removed: bob               not members: -
set_members     added: fay                 removed: dee, eli            unchanged: ann, cy
```

- **`set_members` writes only the difference.** It reads the group's direct members, adds the ids that are missing and removes the ids that are not in the list. A member that is already right is not touched.
- **All three take a list of any length.** A list of 10,000 ids is written in bounded chunks, not one statement that grows with the list.
- **A list may hold groups**, since a group can be a member of a group.
- **`set_members` never removes the group's own service principal** of section 5.2 (proposed).
- **Only the system authority calls them**, and each acts on one mount, picked by `path=`, as `add_member` does.

### 4.3 What a group is not. Runs today.

```text
Principal("group:eng") -> ValueError: a sub may not be '*' or start with 'group:': those name grant rows
add_member("ann", "bob") -> vfs.invalid
```

No call is made as a group (ruling 25). A person has no members. Work that belongs to a group as a whole is done by the group's service principal, in section 5.

### 4.4 Who may change rights. Runs today.

```text
ann, who holds read_write there, grants /home/ann to bob -> ok
bob then: /home/ann/notes.md: read
ann revokes it -> ok
bob then: /home/ann/notes.md: vfs.not_found
bob, who holds nothing there, grants /home/ann to zed -> vfs.not_found
ann adds a member to group:eng -> vfs.permission_denied
```

A caller that holds `read_write` at a path may grant and revoke there, so nobody grants more than they hold. Only the system authority changes who is in a group.

### 4.5 Files owned by a group

"Owned by the group" in vfs means the files sit in a folder the group holds `read_write` at. Every member can read, edit, delete and re-share them, and nothing changes when the person who made a file leaves. The owner recorded on each file is whoever created it; the group's grant is what lets its members manage it.

## 5. A service principal

A service principal is a program with an identity of its own. To vfs it is a principal like a person, with `kind` set to `service`.

### 5.1 One process, one service principal. Runs today.

```python
ingest = Authority.of(Principal("nightly-ingest", kind="service"))
await fs.add_member("group:eng", "nightly-ingest", authority=system)
```

```text
subjects=['nightly-ingest'] actor='nightly-ingest' provenance='constructed' owner_subject='nightly-ingest'
before any row : /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
add_member("group:eng", "nightly-ingest") -> ok
as a member    : /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
remove_member("group:eng", "nightly-ingest") -> ok
after removal  : /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
```

The process holds what the group holds and nothing of any person's. It keeps running when people leave. Removing its one row stops it, and the group is not touched.

### 5.2 A group's own service principal. The rights run today; the guard is planned by ruling 25.

A group has one service principal that stands for the group itself, named by convention `sp:<group name>`. The application uses it to say "this is the group's work, not one person's and not one process's".

Today it is an ordinary member:

```python
await fs.add_member("group:eng", "sp:eng", authority=system)
for_group = Authority.on_behalf_of({Principal("sp:eng", kind="service")},
                                   actor=Principal("nightly-ingest", kind="service"))
await fs.write(path="/eng/report.md", content="nightly numbers\n", authority=for_group)
```

```text
subjects=['sp:eng'] actor='nightly-ingest' provenance='constructed' owner_subject='sp:eng'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
write /eng/report.md -> ok
ann edits /eng/report.md -> ok
```

The subject is the group's principal and the actor is the real process, so the history says both: the group's work, done by `nightly-ingest`. Through a session this is `fs.session(id, principal="sp:eng", actor="nightly-ingest")`.

With ruling 25 one call makes it, and vfs guards it (the call's name is proposed):

```python
await fs.add_group_principal("group:eng", display_name="eng", authority=system)
await fs.remove_member("group:eng", "sp:eng", authority=system)
await fs.delete_principal("sp:eng", authority=system)
```

```text
add_group_principal("group:eng")         -> ok: principal sp:eng (service, "eng"), member of group:eng
remove_member("group:eng", "sp:eng")     -> vfs.invalid: sp:eng is the service principal of group:eng
delete_principal("sp:eng")               -> vfs.invalid: sp:eng is the service principal of group:eng
```

- **The name gives nothing.** `sp:eng` holds the group's rights because of its membership row. A caller that arrives as `sp:other` with no row holds what everyone holds.
- **It lives as long as the group.** It is retired when the group is deleted, and not before.
- **Other service principals come and go.** `nightly-ingest` is added and removed with ordinary rows, as in 5.1.

### 5.3 Which one to use

| The work | Use | Why |
|---|---|---|
| One process that may need to be cut off alone | its own service principal, a member of the group | removing one row stops it |
| Work that is the group's, whoever runs it | the group's service principal as the subject, the process as the actor | files are owned by `sp:eng` and the history still names the process |
| An agent helping one person | the person as the subject, the agent as the actor | the agent holds exactly what the person holds |

## 6. An audience

An audience is the people a session acts for. It exists because an agent in a shared conversation shows its output to everyone there, so it may read only what every one of them may read.

### 6.1 What several people hold together. Runs today.

The rule of rights is built. Shown here with direct calls:

```python
room = Authority.on_behalf_of({Principal("ann"), Principal("bob")}, actor=Principal("room-bot", kind="service"))
```

```text
for ['ann']
  subjects=['ann'] actor='room-bot' provenance='constructed' owner_subject='ann'
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
for ['ann', 'bob']
  subjects=['ann', 'bob'] actor='room-bot' provenance='constructed' owner_subject=None
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: read
for ['ann', 'bob', 'sp:eng']
  subjects=['ann', 'bob', 'sp:eng'] actor='room-bot' provenance='constructed' owner_subject=None
  /company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
for ['ann', 'zed']
  subjects=['ann', 'zed'] actor='room-bot' provenance='constructed' owner_subject=None
  /company/handbook.md: read | /eng/design.md: vfs.not_found | /home/ann/notes.md: vfs.not_found | /deals/q4.md: vfs.not_found
ann and bob write /eng/minutes.md -> ok
```

Four things to read off it.

- `ann` and `bob` together read `/deals/q4.md`, which each was granted, and not `ann`'s home, which only `ann` holds.
- Adding `zed`, who holds nothing, leaves only what everyone holds.
- Adding the group's service principal `sp:eng` keeps the call to what the group holds: `/deals` is gone. This is how a conversation is kept to one group's material, with nothing new to build.
- A file written for several people has no owner. The folder's grants govern it.

### 6.2 An audience of one. Planned by rulings 17 and 26.

```python
session = await fs.session("thread-7", principal="ann")
```

```text
session.id                 thread-7
session.audience.id        ann
session.audience.members   ('ann',)
folder                     /tmp/ann/thread-7
```

An audience of one has no record of its own. Its id is the person's id.

### 6.3 An audience of several. Planned by rulings 17 to 20, 22 and 26.

```python
session = await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")
```

```text
session.id                 thread-42
session.audience.id        audience:1          (made by this call)
session.audience.members   ('ann', 'bob')
folder                     /tmp/audience:1/thread-42
```

- **vfs makes the id.** The application never chooses it and never passes it. It names the people, and reads the id off `session.audience` when it wants it.
- **The people named must match.** vfs reaches the audience whose members are exactly the people named.
- **An audience holds many sessions.** A second conversation of the same two people, `thread-43`, lands in `audience:1` beside the first.
- **An audience is no principal.** It is not judged, it is in no grant, and it is in no group.

```text
fs.grant("/eng", "audience:1", "read")      -> vfs.invalid
fs.add_member("group:eng", "audience:1")    -> vfs.invalid
fs.session("x", principal="audience:1")     -> vfs.invalid
```

### 6.4 Someone joins. Planned by ruling 20.

`cy` joins the channel. The application chooses one of two things.

**Share what is there.** The application adds `cy` through the session it already has. From then on it names all three.

```python
session = await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")
await session.audience.add_member("cy")

# every later request
session = await fs.session("thread-42", audience=["ann", "bob", "cy"], actor="room-bot")
```

```text
session.audience.id        audience:1
session.audience.members   ('ann', 'bob', 'cy')
folder                     /tmp/audience:1/thread-42      (the same folder, with what was in it)
rights                     what ann, bob and cy all hold
```

Adding a member shares every session of that audience, `thread-43` included. `cy` can read files under `/tmp/audience:1` that were made from data `cy` may not read directly. Adding a person is a deliberate act, like inviting someone to a channel with its history.

**Share nothing.** The application does not add `cy`. It simply names three people.

```python
session = await fs.session("thread-42", audience=["ann", "bob", "cy"], actor="room-bot")
```

```text
session.audience.id        audience:2          (made by this call)
session.audience.members   ('ann', 'bob', 'cy')
folder                     /tmp/audience:2/thread-42      (empty)
```

`audience:1` is untouched. It is reached again only by naming exactly `ann` and `bob`.

### 6.5 Someone leaves. Planned by rulings 20 and 22.

```python
session = await fs.session("thread-42", audience=["ann", "bob", "cy"], actor="room-bot")
await session.audience.remove_member("cy")
```

```text
session.audience.id        audience:1
session.audience.members   ('ann', 'bob')
rights                     what ann and bob both hold      (wider than before)
```

`cy` can no longer reach anything of `audience:1`. Two audiences may now have the same members, and that is allowed: a session is found by its people and its id together.

| Audiences | Naming `ann` and `bob` with | Reaches |
|---|---|---|
| `audience:1` {ann, bob} holds `thread-42`; `audience:3` {ann, bob} holds `thread-50` | `thread-42` | `audience:1` |
| the same | `thread-50` | `audience:3` |
| the same | `thread-99`, a new conversation | `audience:1`, the oldest audience of that set |

One change is refused: an add or a remove that would leave two audiences of the same members each holding a session with the same id. Had `audience:3` also held a `thread-42`, the removal above would have answered:

```text
session.audience.remove_member("cy")  -> vfs.exists: audience:3 has the same members and also holds thread-42
```

### 6.6 The list is out of date. Planned by ruling 19.

`cy` was added to `audience:1`, and the application then names only `ann` and `bob`.

```python
session = await fs.session("thread-42", audience=["ann", "bob"], actor="room-bot")
```

```text
session.audience.id        audience:4          (made by this call)
folder                     /tmp/audience:4/thread-42      (empty)
```

The call is not refused and it reaches nothing of `audience:1`. It fails safe: a wrong list of people starts an empty session and can never open one that belongs to other people.

## 7. When identity arrives as a token

Sections 2 to 6 need no token. An application that runs in one process and already knows who its user is names the people directly. A token matters in one situation: vfs sits behind a network service, and the service learns who is calling from each request.

### 7.1 What a request token is

1. **A person signs in with an identity provider**, such as Okta, Entra or Auth0. The application never sees the password.
2. **The provider issues a token.** It is a short signed document of claims. `sub` is the person's id. `iss` is the provider. `aud` is the application it is meant for. `exp` is when it stops being valid. `scope` is what it may be used for.
3. **Every request carries it**, in the header `Authorization: Bearer <token>`.
4. **The application verifies it**: the provider's signature, the expiry and the audience. Only after that are the claims believed.
5. **When an agent acts for a person, the token names both.** `sub` is the person and `act` is the agent. The provider issues such a token when the agent exchanges the person's token for one of its own.

A request token is the proof, on one request, of who is calling and which program is calling for them.

### 7.2 What `authority_from_token` does. Runs today.

It turns claims that the application has already verified into the people and the actor of a call. It is one fixed, safe mapping, so that no application writes its own.

```python
from vfs.authority import authority_from_token

claims = verifier.verify(request.headers["Authorization"])     # the application's check, not vfs's
authority = authority_from_token(claims)
session = await fs.session(request.conversation_id, authority=authority)    # planned
```

```text
claims: {'sub': 'ann', 'scope': 'files', 'act': {'sub': 'helper-bot', 'kind': 'service'}, 'name': 'Ann Lee'}
subjects=['ann'] actor='helper-bot' provenance='edge' owner_subject='ann'
/company/handbook.md: read | /eng/design.md: read | /home/ann/notes.md: read | /deals/q4.md: read
{"sub": "group:eng"} -> vfs.invalid
```

- `sub` becomes the one person and `act` becomes the actor.
- `groups` and `name` in the token are ignored. Who is in a group is decided by vfs's own rows, never by a token.
- A reserved name, such as a `group:` id, is refused.
- It verifies nothing. It must be given only claims that a verifier accepted.

### 7.3 How useful it is

| The application | What it uses |
|---|---|
| Runs in one process and knows its user, such as a web application with its own login | `fs.session(id, principal=user.id)`; no token function at all |
| A network service that receives bearer tokens | `authority_from_token`, once per request |
| The MCP server that ships with vfs | uses it internally; the developer configures a verifier and writes no code |
| A chat service telling vfs who is in a channel over the network | `authority_from_attestation`, below |

It is a narrow tool. Most applications built in process never call it. It exists so that the few that receive tokens all read them the same way.

### 7.4 A service vouching for several people. Runs today.

A token names one person. A channel has several. Over a network, a trusted service that holds the scope `vfs:attest-members` tells vfs who is present:

```python
service = authority_from_token(verifier.verify(service_token))
room = authority_from_attestation(service, ["ann", "bob"])
session = await fs.session(thread.id, authority=room)        # planned
```

```text
attested by room-bot: subjects=['ann', 'bob'] actor='room-bot' provenance='attested' owner_subject=None
a service without the scope -> vfs.permission_denied
```

In process, `fs.session(id, audience=["ann", "bob"], actor="room-bot")` says the same thing with no token.

## 8. Four applications and how each is configured

### 8.1 A personal assistant: each person talks to their own agent

Nothing is set up in vfs for a person. Each request (planned):

```python
session = await fs.session(conversation.id, principal=user.id, actor="assistant")
reply = await session.cli(tool_call.line)
```

What vfs holds afterwards: a row in the list for the person and one for `assistant`, and the session under `/tmp/<person id>/<conversation id>`.

### 8.2 A company workspace with groups

Run once by the system authority, and again when the organisation changes. The single calls run today; `set_members` is planned.

```python
system = Authority.system()
await fs.set_posture("/", "none", authority=system)
await fs.set_posture("/company", "read", authority=system)
for name, people in directory.groups():                       # the application's own source of truth
    await fs.grant(f"/{name}", f"group:{name}", "read_write", authority=system)
    await fs.set_members(f"group:{name}", people, authority=system)
for person in directory.people():
    await fs.grant(f"/home/{person.id}", person.id, "read_write", authority=system)
    await fs.set_principal(person.id, display_name=person.handle, authority=system)
```

Running the same script again after a change writes only what differs. A new person needs no call until they are given something: before that they hold what everyone holds.

### 8.3 A chat product with channels

Each request names who is in the channel (planned):

```python
session = await fs.session(thread.id, audience=channel.member_ids, actor="room-bot")
reply = await session.cli(tool_call.line)
```

| Event in the application | What the application calls | What vfs does |
|---|---|---|
| First message in a thread | nothing extra | makes the audience and the session |
| A person joins, history shared | `await session.audience.add_member(id)`, then names them from then on | the same sessions, now for one more person, with narrower rights |
| A person joins, history not shared | names them from then on | a new audience and empty sessions for the new set of people |
| A person leaves | `await session.audience.remove_member(id)`, then stops naming them | that person reaches nothing of the audience; rights widen |
| The channel is for one group's work | includes `sp:<group name>` in `audience` | the calls are kept to what the group holds |
| A one-to-one chat | `principal=user.id` | no audience record; the session is the person's own |

### 8.4 A nightly job for a group

Set up once. `add_group_principal` is planned; until it is built the line is `fs.add_member("group:eng", "sp:eng", authority=system)`, which runs today.

```python
await fs.add_group_principal("group:eng", display_name="eng", authority=system)
```

Each run (planned):

```python
session = await fs.session(f"ingest-{run.date}", principal="sp:eng", actor="nightly-ingest")
await session.write(path="/eng/report.md", content=report)
```

| Event | What the application calls | Result |
|---|---|---|
| The person who wrote the job leaves | nothing | the job runs on; nothing was theirs |
| The job must be stopped | stops running it | the group and its files are untouched |
| The group is dissolved | deletes the group | `sp:eng` is retired with it |

## 9. What is built and what is not

| Thing | State on `dev` at `9c41cb12` |
|---|---|
| A person or a service principal as subject; a program as actor | built |
| Groups, nesting, grants, postures, who may change them | built |
| Several people in one call holding what all hold | built |
| The history of a file naming subjects and actor by id | built |
| The token and attestation doors | built |
| A session handle from `fs.session(authority, id)`, with no I/O | built, and stores nothing; replaced by ruling 26 |
| `await fs.session(id, principal=, actor=)`, `await fs.session(id, audience=[...], actor=)` and `session.audience` | planned in this work, rulings 26 and 32 |
| A session's row, its folder under `/tmp`, what it remembers | planned in this work |
| An audience record, its id, adding and removing members | planned in this work, rulings 17 to 20 and 22 |
| `add_members`, `remove_members`, `set_members` | planned, ruling 28 |
| The list of principals, display names, delete | planned as a spec of its own, rulings 23 and 24 |
| A group's service principal and its guard | planned with the list, ruling 25 |
| A principal marked disabled | not designed |

## 10. What this reference decided that no ruling has

Each line is a pick made so that an example could be written. Any of them can be overturned by number.

1. A display name is 1 to 64 characters of letters, digits, `.`, `_` and `-`, with no space. It follows the earlier statement that a display name fits in a path and has no space.
2. A display name is set only by the system authority, with `fs.set_principal` or `fs.set_principals`. Nothing sets it from a call or from a token.
3. A principal is shown as `name (id)`, and as the id alone where it has no name or the two are equal.
4. Naming an id in a grant or a membership makes its row in the list, as a call does.
5. A deleted principal's row stays and is never made live again by a call. Its calls are judged like any other.
6. A group has a row in the list, for its display name.
7. `audience:` is a reserved prefix: no principal, no grant and no member of a group may carry it. `sp:` is a convention and is not reserved, since the name gives no right.
8. An audience's id is `audience:` and a number that is never used twice.
9. `session.audience.add_member`, `session.audience.remove_member` and `session.audience.set_members` may be called by whoever holds the session. The application that names a session's people is already trusted to say who they are.
10. An audience's members are people and service principals, never a group and never an audience. A conversation is kept to a group's material by the group's service principal as a member.
11. An audience that shrinks to one member keeps its id and its sessions.
12. A group's service principal is made by `fs.add_group_principal(group)`, and a group is deleted by a call of its own that retires it.
13. In a path, a person's id is escaped where it holds a character a path segment cannot, so `auth0|5f7c` is stored under `/tmp/auth0%7C5f7c`.
14. In `fs.session`, `principal`, the members of `audience` and `actor` are plain ids. A bare string given as `audience` is refused as `vfs.invalid`, so that a name is never read letter by letter. `actor` may be left out for one person, who is then their own actor, and must be given for several. `authority=` is given in place of both, never beside them.
15. `set_members` never removes a group's own service principal, and the three batch calls report what was added, removed and left alone.

## In one line

An application makes a session for a principal or for an audience; a person or a service principal is who a call is judged as, a group adds to what its members hold, an audience narrows a shared session to what all its people hold, and the list of principals only gives each id a name.
