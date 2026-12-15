# How other systems model a principal, a group and several people in one call, and what that means for the owner of a session

A research memo of 2026-12-12. It asks one question for rulings 14, 15 and 16 of [the plan](../plan.md): when one call is made for several people at once, what do established systems make of that set, and does any of them make it a principal? It was written because the three rulings were made in one sitting and their requirements were put in doubt the same day. It reads eleven systems and three standards, runs one probe against vfs on `dev` at `9c41cb12`, and ends with what the evidence supports for each ruling. It adds to [the study of a right that comes from the caller's session](2026-12-12-a-right-that-comes-from-the-callers-session-and-is-never-stored.md).

## Sources

Each clone sits beside this checkout and was at its upstream default branch on 2026-12-12, except the man-pages mirror, which stopped in 2021. Every clone is shallow, every one but PostgreSQL is sparse, and `git status` reported each one clean. Each license was read. Nothing was copied.

| Project | Commit | Date of commit | License | What was read |
|---|---|---|---|---|
| Linux man-pages (`mkerrisk/man-pages`) | `ae6b221` | 2021-09-02 | per page | `man7/credentials.7` |
| PostgreSQL (`postgres/postgres`) | `5338f87` | 2026-12-12 | PostgreSQL License | `doc/src/sgml/user-manag.sgml`, `doc/src/sgml/ref/set_role.sgml` |
| Kubernetes (`kubernetes/kubernetes`) | `b63bb47` | 2026-12-09 | Apache-2.0 | `staging/src/k8s.io/apiserver/pkg/endpoints/filters/impersonation/impersonation.go`, `constrained_impersonation.go` |
| SpiceDB (`authzed/spicedb`) | `6aacfc9` | 2026-12-10 | Apache-2.0 | `internal/namespace/test/testdata/schema/basic.zed`, `internal/graph/computed/computecheck_test.go` |
| OpenFGA (`openfga/openfga`) | `b97ce66` | 2026-12-11 | Apache-2.0 | `docs/list_objects/example_with_intersection_or_exclusion/example.md`, `docs/authzen/README.md` |
| Mattermost (`mattermost/mattermost`) | `f8cb102` | 2026-12-12 | AGPL-3.0 or commercial for the server, Apache-2.0 for `server/public/`; studied and not copied | `server/public/model/channel.go`, `server/channels/app/channel.go` |
| Zulip (`zulip/zulip`) | `4d376a1` | 2026-12-11 | Apache-2.0 | `zerver/models/recipients.py` |
| Rocket.Chat (`RocketChat/Rocket.Chat`) | `cc7df0b` | 2026-12-11 | MIT outside the `ee/` directories, which were not read | `apps/meteor/server/lib/rooms/createDirectRoom.ts`, `packages/models/src/models/Rooms.ts` |
| Matrix specification (`matrix-org/matrix-spec`) | `a083d4e` | 2026-12-09 | Apache-2.0 | `content/client-server-api/modules/dm.md`, `modules/history_visibility.md`, `content/client-server-api/_index.md` |
| Biscuit (`biscuit-auth/biscuit`) | `b0f8521` | 2026-12-11 | Apache-2.0 | `SPECIFICATIONS.md` |

Five things were read on the web and not in a clone. For each, the text read was a search engine's summary of the page, not the page itself, so the wording below is a summary and no quotation.

| Subject | Page |
|---|---|
| OAuth 2.0 Token Exchange, the `sub` and `act` claims | `https://www.rfc-editor.org/rfc/rfc8693` |
| A GitHub App acting for a user | `https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/choosing-permissions-for-a-github-app` |
| AWS session policies | `https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_temp_control-access_assumerole.html` |
| AWS Multi-party approval | `https://docs.aws.amazon.com/mpa/latest/userguide/how-it-works.html` |
| Glean's assistant in a Slack channel | `https://docs.glean.com/administration/platform/embedded-integrations/slackbot/admin-guide/manage-permissions-security`, `https://docs.glean.com/administration/platform/embedded-integrations/slackbot/admin-guide/enable-public-mode` |

Two Microsoft pages on Copilot in a Teams group chat could not be fetched, because their hosts are outside the network this study ran in. Nothing is claimed about Copilot below.

## The words, as the systems read use them

A **principal** is one identity that something authenticated: a Unix user id, a Postgres role, a Kubernetes user name, the `sub` of a token. A **group** is a named set of principals that an administrator keeps and that a grant can name. An **actor** is the program that makes a call for a principal. A **narrowing** is a limit on one call or one session that can only take rights away; OAuth calls it a scope, AWS a session policy, Biscuit an attenuation. A **room** is a place where several people are together, and every system read stores it as a thing with a list of members. A **party** is one side of an exchange: OpenID Connect's "relying party" and "authorized party" each name one program, and AWS's "Multi-party approval" names a vote in which each approver is still one principal. No system read uses "party" for several people acting together in one call.

## Finding 1: a call has one principal, in every system read

Linux gives a process one real user id and one effective user id (`man7/credentials.7:178-184`). Postgres gives a session one `session_user` and one `current_user` (`doc/src/sgml/ref/set_role.sgml:60-63`). Kubernetes reads one user name from the impersonation header, with `headers.Get`, and builds one `user.DefaultInfo` from it (`impersonation.go:218`, `:159-164`). OpenFGA says of a check that it "uses a single `user` field" (`docs/authzen/README.md:26`). A token under RFC 8693 has one `sub`.

No system read lets one call name two users as its subject. Kubernetes goes further and refuses a call that names groups and no user (`impersonation.go:269-270`).

## Finding 2: a group widens, and nobody calls as a group

A member of a group holds what the group was granted, on top of what the member holds alone. Linux checks a process's supplementary groups beside its user id, up to 65,536 of them (`man7/credentials.7:235-241`). Postgres says a role "inherits the privileges of roles it is a member of, by default" (`doc/src/sgml/user-manag.sgml:273`). Kubernetes carries a list of groups beside the one user (`impersonation.go:161`). In each case the group adds; it never takes away.

One system lets a caller act as a group, and that is Postgres, where "there isn't really any distinction between group roles and non-group roles" (`user-manag.sgml:395-396`). After `SET ROLE` to a group role "the database session has access to the privileges of the group role rather than the original login role, and any database objects created are considered owned by the group role" (`user-manag.sgml:407-410`), and the command "effectively drops all the privileges except for those which the target role directly possesses or inherits" (`ref/set_role.sgml:82-83`). So acting as a group, where it exists, is a way to give rights up for a while. It is a narrowing that happens to be spelled with a group's name.

## Finding 3: acting for someone is two names, a subject and an actor

Every system read that lets a program act for a person keeps two names and no more. Linux keeps the real and the effective user id. Postgres keeps `session_user` and `current_user`. Kubernetes replaces the request's user and writes both names to the log: "%v is impersonating %v" (`impersonation.go:165-170`). RFC 8693 keeps `sub` for the person and `act` for the program, and treats actors nested inside `act` as history. vfs reads a token the same way today (`src/vfs/authority.py:299-362` at `9c41cb12`).

What the pair may do differs by system, and there are three rules. Kubernetes impersonation and Postgres `SET ROLE` replace the caller's rights with the subject's. A GitHub App acting for a user holds only what both the app and the user hold. vfs gives the pair the subject's rights and gives the actor none of its own. Where an intersection appears, it is between one subject and its own actor or its own limit. It is never between two subjects.

## Finding 4: a limit that only takes away is common, and it belongs to the session

AWS computes a session's rights as the role's policy cut down by the session's policy, and states that a session policy grants nothing. A Biscuit token is a first block of rights and then blocks of checks, and it "cannot increase its rights with later blocks" (`SPECIFICATIONS.md:262-264`). Kubernetes is adding a mode in which an impersonator is allowed only named verbs (`constrained_impersonation.go:41-45`). vfs has the place for this and nothing in it yet: `Narrowing` is an enum with one member (`src/vfs/authority.py:108`).

## Finding 5: where several people are together, the set is a room, and a room is not a principal

All four chat systems store a conversation of several people as a row of its own with a list of members. None of them names that row in a grant, and none of them lets a call be made as it.

The id of the row is made in one of two ways. In the first, the id is worked out from the members. Mattermost sorts the user ids and takes a SHA-1 of them (`server/public/model/channel.go:610-619`), keeps a readable name beside it made from the sorted user names (`:593-601`), and allows from 3 to 8 people (`:34-35`). Zulip sorts the ids, joins them with commas and takes a SHA-1, "to support efficiently mapping from a set of users to the corresponding DirectMessageGroup object" (`zerver/models/recipients.py:137-140`, `:114-116`). Under this rule the same people always meet in the same place, and a different set of people is a different place.

In the second way, the id is the system's own and says nothing of the members. Rocket.Chat finds the room by asking for the one whose member list is exactly the given set (`packages/models/src/models/Rooms.ts:764-771`) and otherwise inserts a new row with a fresh id (`createDirectRoom.ts:189`, `:212`). A Matrix room has an id that outlives every change of members, and so Matrix needs a setting, `history_visibility`, for whether someone who joins sees what was said before (`modules/history_visibility.md:17-28`). That setting exists because an id that does not change with the members leaves the question of old content open.

## Finding 6: several principals joined into one is, in the industry, a rule about consent

The one place where products join several people into a single decision is approval. AWS Multi-party approval holds a request until M of N approvers have voted for it, and it judges the requester's own rights first. Each approver is one principal who casts one vote. The set of approvers can do something no member can do alone, and it is named in the policy that protects the operation.

That is the opposite of what rulings 15 and 16 describe. A set under ruling 15 can do less than any member, and no grant ever names it. The two ideas share a shape and differ in direction, and the first is what "multi-party" already means.

## Finding 7: an assistant in a shared channel is judged as one person, or by what is broadly shared

Glean's assistant in Slack answers privately to the person who asked and judges the answer by that person's rights. Its public mode posts an answer the whole channel can see and limits it to content that is broadly shared. These are the two answers an application can give when it has only single principals to work with: judge as the asker and show only the asker, or show everyone and read only what is open to all.

vfs gives a third answer that neither product can, because it carries the whole set into the judgement: a call for a room holds what every member holds. It is stricter than the first and more useful than the second. It follows from one plain rule, that what is shown to several people must be readable by each of them. No system read has it as a built-in. It is already built in vfs and it is sound.

## What vfs does today

The probe [`part_3_what_vfs_does_today_for_one_person_an_actor_a_group_and_a_room.py`](../probes/part_3_what_vfs_does_today_for_one_person_an_actor_a_group_and_a_room.py) builds one in-memory vfs on `dev` at `9c41cb12`. Everyone holds nothing at `/` and `read` at `/company`. `ann`, `bob` and `cy` are members of `group:eng`, which holds `read_write` at `/eng`. `ann` and `bob` each hold their own home, and each holds `read` at `/deals` by a grant of their own. Its output:

```text
caller                              company  eng      ann      bob      deals     owner of a new file    owner key
ann as herself                      read     read     read     -        read      'ann'                  833e086b1980
cy as himself                       read     read     -        -        -         'cy'                   2687ef34f263
helper-bot for ann (token sub+act)  read     read     read     -        read      'ann'                  72c31f3bdfdd
helper-bot for ann and bob          read     read     -        -        read      None                   946648a10f06
helper-bot for ann, bob and cy      read     read     -        -        -         None                   98b5f5067fc5
room-bot attests [ann, bob]         read     read     -        -        read      None                   e18586e626c7
anonymous                           read     -        -        -        -         None                   89ff3bda5eb2

A name that is a group, at each door:
  Principal("group:eng")         ValueError: a sub may not be '*' or start with 'group:': those name grant rows
  token {"sub": "group:eng"}     -> vfs.invalid, "invalid token identity"
  attest ["ann", "group:eng"]    -> vfs.invalid, "invalid attested members"

A grant to a name that is a set:
  ann+bob          success
  party:ann+bob    success
```

Five things follow from it.

- vfs already has the room. `Authority.on_behalf_of` and `authority_from_attestation` each make an authority whose subjects are several people (`src/vfs/authority.py:236`, `:365`), the code calls the result a "room authority" (`:366`), and the MCP server takes a room's members from a service (`src/vfs/mcp/serve.py:27-34`). vfs is the one system in this study whose call carries a set of subjects.
- A room holds what every member holds, and nothing else. `ann` and `bob` together read `/deals/q4.md` and neither one's home. With `cy` added they lose `/deals`.
- A room of people who are all in a group already holds what the group holds. All three rooms read `/eng/design.md`, with no group named among the subjects.
- A room owns nothing. `owner_subject` is `None` for every set (`src/vfs/authority.py:277-290`), so a file a room creates has no owner.
- The owner key changes with the actor. The same two people are `946648a1…` under one service and `e18586e6…` under another, because `owner_key` hashes the actor's name with the sorted subjects (`src/vfs/authority.py:504-522`).

A sixth fact concerns ruling 15. A grant to the string `party:ann+bob` succeeds today, because a grant may name any lawful principal id. If the set became a principal with an id of that form, a rule that it "is never named in a grant" would need a new refusal at every place a principal is named.

## What this means for vfs: six configurations

Each one below uses calls that exist on `dev` and were run by the probe, except the sixth.

**One person.** The application makes `Authority.of(Principal("ann"))`. `ann` holds what was granted to `ann`, what was granted to any group `ann` is in, and what everyone holds. Files `ann` creates are owned by `ann`.

**A program acting for one person.** The application verifies a token with `sub` set to `ann` and `act` naming `helper-bot`, and passes its claims to `authority_from_token`. The call holds exactly what `ann` holds. The program adds nothing and is written down beside the call. This is the common case, and it is the case every system in finding 3 has.

**A team.** The system runs `fs.add_member("group:eng", "ann")` for each member and `fs.grant("/eng", "group:eng", "read_write")` once. Each member calls as themselves and reads `/eng`. No call is ever made as `group:eng`. This is the group of finding 2.

**A service on its own.** A nightly job has a token with `sub` set to `nightly-ingest` and `kind` set to `service`, and a grant names `nightly-ingest`. It is one principal like any other.

**A room.** A chat service that holds the scope `vfs:attest-members` calls `authority_from_attestation(service, ["ann", "bob"])` for a channel where `ann` and `bob` are present. The call holds what both hold. When `cy` joins, the service attests three members, and the call holds what all three hold.

**A room kept to one team's material.** This is what ruling 16 reaches for, and vfs cannot do it today. A room of `ann` and `bob` reads `/deals/q4.md` because both were granted it. A room that should see only what `group:eng` holds would have to give that up. Finding 2 and finding 4 say what this is elsewhere: a narrowing on the session, spelled with a group's name. It is not a group that calls.

## What the evidence says about rulings 14, 15 and 16

**Ruling 14 is supported.** Storing a session under an id made from the ids the application provides, read off the authority and never passed beside it, matches every system read: storage belongs to the subject, and the actor is recorded and is no part of the name. For one subject the owner id is that subject's own id, made safe as one path segment.

**The first half of ruling 15 is supported: a set of people needs one id worked out from the set.** Finding 5 gives the reason. An id that does not change when the members change, such as a channel id the application passes, would leave the folder of `ann` and `bob` open to `cy` the moment `cy` joins, with clipped output in it from files `cy` cannot read. That is the leak the plan forbids, and it is the question Matrix needs a setting for. An id worked out from the sorted members, as Mattermost and Zulip do it, cannot leak that way: another set is another owner and another folder. vfs's `owner_key` is already this mechanism.

**The second half of ruling 15 is not supported: the set should not be a principal of a new kind.** No system read makes it one. In vfs it would be a principal that no grant may name, that holds nothing of its own, that owns no file and that no token can carry. Every property of a principal is switched off, and each one costs a refusal: `PrincipalKind`, the four gates that refuse a reserved name, and the 67 files of `src`, `tests` and `documentation` that hold the `group:` prefix. What remains is an id, and the id is needed in one place, the owner of a session. Rights need no change at all: they are judged member by member, as they are today.

The noun is already in the tree. vfs calls several people in one call a **room**. The owner id of a room is the room's id, worked out from its members. A room is where a session can live; it is not who a call is judged as.

**Ruling 16 is not supported as written, and it is separable.** No system read lets a call be made as a group except Postgres, where it is a way to give rights up. A room of people who share a group already holds what the group holds, so naming the group as a member adds only one behaviour: it removes what the people share outside the group. That is a narrowing, vfs has a type waiting for it, and nothing about storing a session needs it. It opens every door that refuses a `group:` name today. It belongs in a spec of its own, where "a session kept to what one group holds" can be decided beside the other narrowings.

**One choice stays open, and it is about form, not design.** The id of a room can be readable or a hash. The readable form joins the sorted, escaped member ids behind a reserved prefix and falls back to a hash past 255 bytes; [the naming probe](../probes/part_3_output.md) made 469 ids from hostile names with no clash. The hash form is what Mattermost and Zulip chose, with the names kept beside it; it has one shape and a fixed length, and part 2's row for each of a session's people already answers who is in it. The readable form reads better in a listing of `/tmp`. The hash form is shorter in every path and has one rule to test.

## Not checked

- No page on the web was read in full; the five subjects in the second sources table rest on a search engine's summary. RFC 8693's own text on `may_act` was not retrieved.
- Microsoft's Copilot in a Teams group chat, Slack's own assistant and any other assistant in a shared channel besides Glean's.
- Whether Mattermost makes a new channel when a person is added to a group message. It follows from the id being a hash of the members and was not read in the code.
- SpiceDB's check request and its subject type were not read; only that a schema may intersect two relations of one subject (`basic.zed:12`).
- The writing on compound principals in the access-control literature was not read again and nothing here rests on it.
- The probe ran on SQLite in memory only, and on no Postgres.
- What a room limited to a group would cost in the resolver was not measured.

## In one line

Every system read has one principal a call, groups that only add, a second name for the program, and a room as a row with members; vfs's rule that a room holds what every member holds is its own and sound, so the set needs an id for the owner of a session and nothing more.
