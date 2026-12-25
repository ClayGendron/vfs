# A principal has an optional display name, a sentence prints it, and every record keeps the id

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed once on 2026-12-25 and amended: every finding of [the review](reviews/part-3-spec-review.md) is answered in the text. Nothing is built. It is part 3 of [the plan](plan.md), which writes out spec 10 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). No story of [the roadmap](../../context/standards/roadmap.md) asks for it by name: it serves the ruling of 2026-12-12 and the promise to human approvers. It is converted from [the display-name spec](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md), whose four rulings it keeps and whose six open choices it closes. It rests on nothing that is not on `dev`. READ marks a fact read in the tree at `0b0dbfda`, EXECUTED one that a probe ran, INFERRED reasoning.

Four probes were written for it: [where an id is printed today](probes/part-3/part_3_where_an_id_is_printed_today.py) ([output](probes/part-3/part_3_where_an_id_is_printed_today_output.md)), [what the name rule admits](probes/part-3/part_3_what_the_name_rule_admits.py) ([output](probes/part-3/part_3_what_the_name_rule_admits_output.md)), [a name left out of equality](probes/part-3/part_3_a_name_left_out_of_equality.py) ([output](probes/part-3/part_3_a_name_left_out_of_equality_output.md)) and [what a prototype answers and stores](probes/part-3/part_3_what_a_prototype_answers_and_stores.py) ([output](probes/part-3/part_3_what_a_prototype_answers_and_stores_output.md)). The last one patches the field, the rule and the sentence into a copy of the package and runs it.

## The outcome wanted

A host builds a principal with an id and, when it has one, a display name. A sentence that says who a principal is prints the name. Everything that is stored, compared or read back by a program holds the id.

```python
>>> ada = Principal("u-4821", name="ada.lovelace")
>>> ada == Principal("u-4821")
True
>>> answer = fs.revoke("/plans", "u-4821", authority=Authority.of(ada))
>>> answer.errors[0].message
'Not found: no grant held by ada.lovelace'
>>> answer.errors[0].data["principal_id"]
'u-4821'
>>> print(fs.cli("whoami", authority=Authority.of(ada)).stdout, end="")
u-4821
```

- **Over MCP**, a host that sets `name_claim="preferred_username"` on the bundled verifier gets named principals from its tokens. A host that sets nothing sees no change.
- **Where two principals in one reply would print alike**, each is printed as its name with its id in brackets: `ada (u-1)`.

## Builds on

- **The rule for a principal's id**, on `dev`: `lawful_name`, `describe_name`, `principal_id` and the reserved names (`src/vfs/authority.py:140-185`), from [part 2 of spec 2](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-2-a-principal-name-is-one-every-engine-stores-and-every-listing-prints-on-one-line.md).
- **The path gate**, on `dev`: `validate_path` and `normalize_path`, which `authority.py` already imports (`authority.py:44`).
- **The token door and the bundled verifier**, on `dev`: `authority_from_token` (`authority.py:437`) and `PyJWTVerifier` (`src/vfs/mcp/auth.py:105`).
- **Sibling parts.** None is needed. The plan lands this part after parts 4, 5 and 2, and nothing here depends on that order. Part 2's `owner_id` holds an id and never a name, as the plan's ownership table says.
- **What builds on this.** The denial and the cancel of [spec 3's second part](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) are the sentences this was asked for. They are not on `dev`. That plan prints the id until this lands, and whichever lands second makes the call to `printed_name`.

## Terms

- *An id* is `Principal.sub`. *A name* here always means the display name, `Principal.name`.
- *A sentence* is text written for a reader: the `message` of an error, which every printed form of an answer repeats.
- *A place a program reads back* is a column, a field, a table cell or the output of a word, from which a value may be passed to another call.
- *Among* is the set of principals one reply may name.

## What the code does today

- `Principal` has the fields `sub`, `kind` and `scopes`, in that order, and is a frozen dataclass with slots (READ, `src/vfs/authority.py:187-201`). The system principal and the anonymous one are the only principals of their kinds, `system` and `anon` (READ, `authority.py:223-225`).
- **Every key of a caller is computed from named fields, never from the whole principal** (READ): the owner key from `sub` (`authority.py:653`), the id of a kept answer from `sub`, `kind` and `scopes` (`src/vfs/storage/request_keys.py:136-137`), the owner of an MCP session from `kind` and `sub` (`src/vfs/mcp/serve.py:599-600`), and the key of a pooled server connection from `sub` and `kind` (`src/vfs/mcp_servers/pool.py:136-137`). A new field changes none of them.
- One cache is keyed by an `Authority` itself, `_caller_fields` of the call log (READ, `src/vfs/call_log.py:866-877`). It holds ids, kinds and the owner key, and no name.
- **The first probe made 25 verb calls and lines, a change of an audience and a listing of sessions, and searched every answer for an id** (EXECUTED). Ids appear in these places:

| Where an id is seen | What kind of place |
|---|---|
| `versions`: `actor` and `subjects`, in the rows, the table and the shell's lines | read back |
| `grant`, `grants`, `add_member`: `principal_id` in the rows, the table and the shell's lines | read back |
| `whoami`, and `HOME` in `env` | read back |
| `SessionInfo`: `owner_id`, `actor` and `members` | read back |
| `revoke` of a grant that is not there: "no grant held by u-4821", with `data["principal_id"]` | a sentence |
| `remove_member` of no member: "u-9000 is not a direct member of group:eng", with `data["principal_id"]` | a sentence |
| A change of an audience that would leave a twin: "u-4821 has the same members and also holds t-1" | a session's owner id |

- Reading finds four more sentences that hold an id, all in `src/vfs/storage/backends/database/rights.py`: two refusals of `add_member` (lines 1835 and 1838), and two that quote an argument that is no lawful id (lines 1588 and 2517). A refused read or write names no principal (EXECUTED).
- `add_member` and `remove_member` belong to the system authority, which has no subject. So no person's `Principal` is at hand when their sentences are written.
- `authority_from_token` ignores a `name` claim, and says so in its docstring (READ, `authority.py:462-464`).

## The problem

An id from an identity provider, such as `u-4821` or a UUID, tells a reader nothing. The sentence a person or an agent most needs to read, who said no, would print one. The four audiences of 0.1.0 include human approvers, and `Principal` has no place for the word a person knows them by. A field can be added after the release, but the pages for jobs already show it, and the token door and the sentences must agree on one rule for it from the start.

## Decisions

### The field

### 1. `Principal` gains a fourth field, `name: str | None = None`, left out of equality and of the hash

`name: str | None = field(default=None, compare=False)`. It may be given by position or by keyword. `sub` keeps its spelling and gains no second one. Reason: ruling 3 says a name is never an identity, so two principals of one id and different names are one principal. The plan fixes the name, the place and the comparison.

What follows, EXECUTED on a prototype: a set given one id with and without a name keeps the first it was given. So a subject set never holds one person twice. The dataclass's own `repr` prints the name, and that is left so: a `repr` is for the developer.

### 2. A name is one segment of a path as a path keeps it, with no space, that is lawful as an id and is not reserved

One private function in `authority.py` holds the rule, `_name_refusal(value: object) -> str | None`. It returns why a value is no name, or `None`. It checks in this order, on the plain text (`str.__str__(value)`):

| Check | The words returned |
|---|---|
| Not a `str` | `is not a str` |
| Empty | `is empty` |
| Over `MAX_SEGMENT_LENGTH` (255) bytes in UTF-8, the count of characters read first | `is longer than 255 bytes in UTF-8` |
| Holds a plain space | `holds a space` |
| Fails `lawful_name`, holds `/`, fails `validate_path("/" + text)`, or `normalize_path("/" + text)` differs from it | `is not one segment of a path, written as a path keeps it` |
| Its `casefold()` is a key of `_RESERVED_NAMES` or `EVERYONE_NAME`, or begins with one of `_RESERVED_PREFIXES` | `is reserved` |

The number in the third row is written from the constant, which is imported from `vfs.paths`. The bytes are counted with `text.encode("utf-8", "surrogatepass")` and never with `byte_length`, which raises on a lone surrogate. So a lone surrogate reaches the fifth row and is refused there by `lawful_name`, and `_name_refusal` never raises. This matters at the door of decision 10: a signed token carries a lone surrogate through `PyJWTVerifier` unchanged (EXECUTED), and nothing around the door's call in `serve.py` catches an exception (READ, line 720). Reasons:

- **Both gates are needed.** `lawful_name` refuses 4,176 characters that a path segment keeps, the invisible ones among them. A segment refuses `/` and 1,134 characters not in the normal form NFC, all of which `lawful_name` keeps (EXECUTED). An id is still kept unnormalized; only a name is held to NFC.
- **The plain space is the only white space left to refuse.** Of the 29 characters Python calls white space, `lawful_name` lets through that one, inside a name (EXECUTED).
- **The length is the tighter of the plan's two bounds.** 255 bytes is never more than the 255 characters an id may have.
- **Reserved words are compared without case**, which refines the plan. "System" in "Denied by System" reads as the system. An id is compared by bytes, and a name is only ever read. Letters of another width or script that look like a reserved word are admitted, as they are in an id. A name proves nothing, and the id under `data` is what says who it was.
- `ada.lovelace`, `ada@example.com`, `O'Brien`, `山田太郎` and `auth0|5f7c` are names. `Ada Lovelace`, `ada/ops`, `..`, `System` and `group:eng` are not (EXECUTED). `.vfs` is admitted, because no path is made from a name.

### 3. A name that breaks the rule raises `ValueError` when the principal is built

The words are `f"a principal name {describe_name(self.name)} {why}"`, for example `a principal name 'Ada Lovelace' holds a space`. The check is the last of `__post_init__`, after the kind is known. A blank `name=""` is refused and is not read as no name. Reason: every other wrong field of a `Principal` is a `ValueError` there (`authority.py:203-222`), and `describe_name` already bounds what is echoed.

An accepted name is stored as its plain text, with `object.__setattr__(self, "name", str.__str__(self.name))`, so no later reader sees a subclass. A subclass of `str` can print other text than the text that was checked: one whose text is `ada` prints `system` in an f-string as given, and `ada` once stored so (EXECUTED).

### 4. The system and the anonymous principal take no name

`Principal("system", kind="system", name="nightly")` raises `ValueError` with `the system and the anonymous principal take no name`, checked before the rule of decision 2. `Authority.system()` and `Authority.anonymous()` gain no argument. Reason: a name must not hide that the system acted. The planned pages and decision 28 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md) give the system a name. Adding one later breaks nothing, and taking one away would (choice 1).

### What a reply prints

### 5. `vfs.authority.printed_name` chooses between a name and an id, and it is the only code that does

```python
def printed_name(principal: Principal | str, among: Iterable[Principal]) -> str:
```

`principal` is a principal, or the id of one. `among` is every principal the reply may name; it may hold `principal` itself, and it is read once into a tuple. The answer is found in four steps:

1. The id is `principal`'s `sub`, or the string given, as plain text.
2. The name is the principal's own. Where it carries none, or a string was given, it is the one name that the principals of `among` with that id carry. Where they carry two different names, there is none, because neither can be preferred.
3. With no name, or a name equal to the id, the id is returned.
4. Otherwise the name is returned, and `f"{name} ({id})"` where a principal of another id in `among` has that name or has it as its id. The two are compared with `casefold()`.

It is in no `__all__`, so it is not the surface. Taking an id as well as a principal refines the plan's signature: a sentence often holds an id that came as an argument. Reasons for the rest: ruling 2 prints the name, and the id when there is none. Matrix asks that clashing names be told apart (cited in [the memo on a list of principals](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/research/2026-12-12-what-a-list-of-principals-should-hold-read-for-identity-for-an-application-and-for-storage.md)). A name that equals another principal's id is the worst clash, so it is bracketed too. A name holds no space, so in `ada (u-1)` the name ends at the first one.

EXECUTED on the prototype:

| `principal` | `among` | Printed |
|---|---|---|
| `u-1`, named `ada` | itself, and `u-2` named `bob` | `ada` |
| `u-3`, no name | itself, and `u-1` named `ada` | `u-3` |
| `u-1` named `ada`, then `u-9` named `Ada` | both | `ada (u-1)`, then `Ada (u-9)` |
| `u-1` named `ada`, then the id `ada` with no name | both | `ada (u-1)`, then `ada` |
| The string `u-1` | `u-1` named `ada` | `ada` |
| The string `u-1` | `u-1` named `ada`, and `u-1` named `lovelace` | `u-1` |
| The string `u-7` | nobody of that id | `u-7` |
| The system principal | nobody | `system` |

### 6. The warning of a `revoke` that found no grant prints the name, and it is the one sentence on the tree that can

`revoke_rows` in `rights.py` (line 1719) writes `no grant held by {printed_name(principal, (*authority.subjects, authority.actor))}`. `data["principal_id"]` stays the id. The name appears only where the principal named is one the call itself carries, since vfs keeps no names. For any other id the words are the words of today.

The other sentences keep the id, each for its reason:

- **`add_member` and `remove_member`**: the caller is the system, which carries no named principal, so a call to the function could never print a name.
- **The two that quote an unlawful argument**: the text is no principal.
- **The audience's twin** (`src/vfs/kernel_store/sessions.py:754`): it names a session by its owner id and its id, the two halves a host passes back to find it.

### 7. A place a program reads back keeps the id

These print and hold the id, name or no name: `whoami`, `HOME`, the `versions` and `grants` words, every row of a rights verb, `actor` and `subjects` of a version, `SessionInfo` and `AudienceChange`, part 2's `owner_id` with the owner column of `ls -l` and `stat -c %U`, every `data` field of an error, and every log record. `src/vfs/results/render.py` does not change: its tables print columns, and its error lines repeat a message already written. Reason: a line may hand `$(whoami)` to `grant`, and the plan rules it so (its choice 6).

### 8. An error whose sentence prints a name carries the id under `data`

`revoke` does so today. It is the rule for every later sentence, those of spec 3's second part among them. Reason: a name is not unique, and the brackets of decision 5 can tell apart only the principals in the reply. The id under `data` is what says who it was.

### 9. No column stores a name, and a stored sentence keeps the words it was written with

No table gains a column, and no column that names a principal ever holds a name. This refines the plan's first wording, "No table keeps it", which the plan's row has followed since 2026-12-25: no table keeps a name as a fact about a principal, and a stored sentence may hold one. Three things already store sentences: the call log keeps the message of a failed call and what a line printed (`call_log.py:691-693`), a call with a `request_key` keeps its whole answer for `replay_hours`, and a session keeps its shell's exported variables (`src/vfs/models/kernel_rows.py:306`), which a line may set from what a command printed. The `revoke` of decision 6 is a warning, so the call log keeps no message for it, and the shell's `revoke` prints other words (EXECUTED). Of the three, then, only the kept answer holds that sentence by itself. A name printed in such a sentence stays in it. That is a record of what was said and not of who the principal is, and `data` beside it, where the answer is kept, holds the id. A call sent again returns the kept words, and the `vfs.replayed` record that every resend adds, even when the name has changed since (EXECUTED on SQLite and on Postgres 16), because the name is no part of the key or of the fingerprint (READ, `request_keys.py:67-80`, and `src/vfs/storage/backends/database/backend.py:1398`, where the fingerprint is of the path and the id).

So a principal rebuilt from a stored id has no name. A sentence written later from a record, such as a finished job's denial asked for a second time, prints the id unless the first sentence itself was kept. Spec 3's second part decides which.

### Where a name comes from

### 10. The door reads a name from the claim it is told to, and from none by default

`authority_from_token(claims, *, default_actor=None, name_claim: str | None = None)`. With `name_claim=None` the door is as today, a `name` claim ignored. With a claim named, the subject's name is `claims[name_claim]`, and the name of an actor made from `act` is `act[name_claim]`. The claim is a key of the object itself, compared exactly, with no path into nested objects.

- **A value that breaks decision 2 is dropped, and the caller is served with no name.** A name proves nothing, so a bad one refuses nothing. The kept id is printed in its place.
- **Each drop writes one `DEBUG` record** on the `vfs.authority` logger: `"the %r claim of a verified token %s, so its principal has no display name"`, with the claim's name and the words of decision 2. It never holds the value. An absent claim writes nothing. The level and the logger are those of `caller_for` (`authority.py:586`).
- **The name is read after the identity is accepted**, so it changes no refusal.
- **A `name_claim` that is not `None` or a string with a character other than white space raises `ValueError`**, `name_claim must be None or a nonblank string`, before the claims are read, as a wrong `default_actor` does.

An actor named by `client_id`, by `actor_for_client` or by the built-in `service:mcp` has no name, and neither has a room member that a service attests: each arrives as an id alone.

### 11. The bundled verifier carries the setting, and the server reads it from the verifier

`PyJWTVerifier` takes `name_claim: str | None = None`, keyword only, in both overloads. It is checked with `_nonblank("name_claim", ...)` when given, kept in a slot, and read through a property `name_claim`. `verify_token` does not use it and returns the claims as today.

A helper in `src/vfs/mcp/auth.py`, `name_claim_of(verifier: object) -> str | None`, returns the verifier's `name_claim` attribute, or `None` when it has none. A value that is neither `None` nor a nonblank string raises `ValueError` through `_nonblank`. `HttpTransport.__post_init__` calls it, so a wrong value fails when the settings are built, and `_HTTPAuthMiddleware` calls it once when it is made and passes the answer to the door at line 720.

The protocol `TokenVerifier` keeps its one method. Its docstring gains: "A verifier may also have a `name_claim` attribute, the claim that holds a caller's display name." It gains also: "A verifier that wraps another must give the attribute itself; vfs reads it from the verifier it was handed and from nothing inside it." Reason for no new member: one would refuse every verifier a host has written, because `HttpTransport` checks the protocol with `isinstance` (`serve.py:191`).

### 12. The pages recommend `preferred_username`, and say why `name` seldom serves

The usual OpenID Connect claim `name` holds a full name with a space, which decision 2 drops. `preferred_username` usually holds a short form with none (INFERRED, from general knowledge of the claims). The page says that a full name is dropped, and that a host with only full names writes a verifier that returns a claim of its own, such as `ada.lovelace`.

## Cost

- **Per verb call**, 150,000 a day: no statement, no stored byte and no lock. Building a principal with no name costs one comparison with `None`. Building one with a name costs one pass over at most 255 bytes.
- **Per sentence that prints a principal**: two passes over `among`, which for one authority is at most 65 principals, `MAX_SUBJECTS` and the actor. `revoke` calls it only when no grant was found.
- **Per batch**: nothing. No verb of 10,000 paths builds a principal or calls the function for a path.
- **On both engines**: the statements of `revoke` are the ones of today. No read waits on anything new.

## Left as it is

- **`Authority.on_behalf_of`, `of` and `in_session`** pass the principals they are given, names included. `fs.session(principal=..., audience=..., actor=...)` takes ids, so its principals have no name; a host that wants names passes `authority=`.
- **Rights.** Nothing that judges reads a name. A policy sees it on the step's authority and must not decide by it, which the docstring says.
- **A kept list of principals**, ruling 23 of [the sessions plan](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), is not begun by this and not closed by it. If it is built, it gives names to ids that carry none, and `printed_name` is where it joins.

## Tests

Each is written first and fails on `0b0dbfda`, except where a line says it is a guard.

In `tests/test_authority.py`:

1. `test_a_display_name_is_no_part_of_a_principals_identity`: equality, the hash, `frozenset` of one id with two names (one member), `owner_key`, `request_id_of` and the authority's own equality are the same with a name, without one and with another.
2. `test_a_display_name_is_one_path_segment_with_no_space`: parametrized over the admitted and refused cases of decision 2, 255 and 256 bytes in one-byte and three-byte characters and `"a\ud800b"` among them; each refusal's whole message is compared, and that of the lone surrogate is the fifth row's. A bare `pytest.raises(ValueError)` would not do, because `UnicodeEncodeError` is one.
3. `test_every_white_space_and_invisible_character_is_refused_in_a_display_name`: over every code point that `str.isspace` or `_REFUSED` names.
4. `test_a_reserved_word_is_refused_as_a_display_name_in_any_case`: `system`, `System`, `ANON`, `*`, `Group:eng`, `audience:1`, and a `str` subclass whose `casefold`, `startswith` and `__eq__` lie. A subclass whose text is lawful is accepted, and `type(principal.name) is str`.
5. `test_the_system_and_the_anonymous_principal_take_no_display_name`.
6. `test_a_name_survives_copy_and_pickle`, for a named principal inside an authority.
7. `test_printed_name_prints_the_name_and_falls_back_to_the_id`: the table of decision 5, row by row, and `among` given as a generator.
8. `test_the_token_door_reads_a_name_only_from_the_claim_it_is_told`: no argument, the claim present, absent, on `act`, and on a direct service token.
9. `test_a_name_claim_that_breaks_the_rule_is_dropped_and_the_caller_is_served`: parametrized over a full name, a number, a list, `System`, 256 bytes and `"a\ud800b"`. The authority equals the one with no claim, its subject's name is `None`, and there is one `DEBUG` record without the value.
10. `test_the_token_door_refuses_a_name_claim_that_names_nothing`: `""`, `" "` and `7` raise `ValueError`.

`test_verified_claims_build_the_expected_authority[4-ignored-claims]` stands and gains the assertion that the subject's name is `None`, since equality no longer shows it.

In `tests/support/grants_contract.py`, in `GrantsContract`, so that it runs on SQLite and on the Postgres leg:

11. `test_a_revoke_of_no_grant_names_the_caller_by_name_and_keeps_the_id`: a named person who may revoke is told `no grant held by ada.lovelace` with the id in `data`. With no name, and for an id the caller does not carry, the message holds the id.
19. `test_a_keyed_revoke_sent_again_under_a_new_name_returns_the_kept_words`: a caller named `ada.lovelace` revokes a grant that is not there with a `request_key`. The same id, named `ada.king`, sends the same call with the same key. The second answer's `errors` are those of the first and one `vfs.replayed` record after them, so its message holds `ada.lovelace` and its `data` the id. The same call with another key says `ada.king`. It is numbered last so that no other test moves.

In `tests/base/test_display_names.py`, new:

12. `test_no_column_that_names_a_principal_holds_a_display_name`: on a file SQLite, a named person with a named service writes, edits, grants, makes a session, moves a file to the trash and runs a line, with no `request_key`, and the call log is flushed. Two named people and the service also share one session, so that an audience is stored. Every text column of every table is then searched: no name is in any. The test lists the tables that must hold a row, and each does: `vfs_entries`, `vfs_versions`, `vfs_version_subjects`, `vfs_grants`, `vfs_principal_revisions`, `vfs_rights_history`, `vfs_rights_history_subjects`, `vfs_trash_history`, `vfs_trash_history_subjects`, `vfs_sessions`, `vfs_audience_members`, `vfs_calls` and `vfs_call_subjects`. These calls fill all of them (EXECUTED). `vfs_memberships` and `vfs_principal_closure` are written by the system alone and `vfs_call_claims` by a connected server's call, and the test names the three as left out.
13. `test_every_place_a_program_reads_back_prints_the_id`: `whoami`, `versions` and `grants` as words, the `actor` and `subjects` of a version, and `SessionInfo`, for a named caller.
14. `test_a_display_name_gives_no_right`: a leak test. A caller whose name is another principal's id is refused that principal's file, and the file is in none of its listings.

Tests 12 to 14 fail today because `Principal` takes no `name`. Once the field exists they are guards.

In `tests/mcp/test_auth.py`:

15. `test_the_verifier_keeps_the_claim_that_holds_a_display_name`: the default is `None`, a given one is read back, and a blank one raises `ValueError`.

In `tests/mcp/test_serve.py`:

16. `test_http_names_a_caller_from_the_verifiers_name_claim`: with a verifier that has the attribute, the authority the storage sees carries the name, and `whoami` still prints the id. With `CallbackVerifier`, which has no such attribute, it carries none.
17. `test_an_http_transport_refuses_a_verifier_whose_name_claim_is_blank`: `ValueError` before any storage is touched.
18. `test_a_caller_renamed_between_requests_keeps_its_mcp_session`: two tokens of one `sub` with two names are served by one legacy session.

No existing test is known to break (INFERRED: no test compares the `repr` or the fields of a `Principal`, by a search of `tests/`).

## Scope

One pull request, green at its end.

In:

- `src/vfs/authority.py`: the field, `_name_refusal`, `printed_name` in a group of its own after the principal, the door's argument, and the docstrings.
- `src/vfs/mcp/auth.py` and `src/vfs/mcp/serve.py`: decision 11.
- `src/vfs/storage/backends/database/rights.py`: the one sentence of decision 6.
- The tests above, and the pages below.

Out:

- **The sentences of a denial and a cancel, `documentation/reference/planned-api/jobs-and-interrupts.md` and `documentation/how-to/interrupt-a-job-and-ask-a-person.md`**: spec 3's second part. Those pages write `Ada Lovelace`, which this part's constructor refuses, print "a principal" where the ruling prints the id, and give `Authority.system` a name.
- **`owner_id` on a row, `ls -l` and `stat -c %U`**: part 2.
- **A flag of `vfs serve` for the claim, and a name beside `--as`**: not built (choice 2).
- **Names for attested room members and for the actor of a `client_id`**: no spec. Each needs a new shape on the wire or of a host's function.
- **A stored list of principals, or a rename**: the spec that ruling 23 leaves to be asked for.
- **The surface page and a glossary term**: parts 6 and 8.

## What the docs must say

- **`Principal`'s docstring**: what `name` is, its rule in one sentence, that it is never compared, stored as an identity or read for rights, that two principals may share one, and that `whoami`, rows and records give the id.
- **`authority_from_token`'s docstring**: `name_claim`, what is dropped, and that a `name` claim is ignored unless named.
- **`PyJWTVerifier`'s and `TokenVerifier`'s docstrings**: decision 11, with its sentence on a verifier that wraps another in `TokenVerifier`'s.
- **`documentation/reference/python-api/authority.md`**: a section "Display Names" before "Lawful Names", with the rule, a block that builds `Principal("u-4821", name="ada.lovelace")` and asserts it equals `Principal("u-4821")`, the brackets, and the list of places that keep the id. The paragraph on the verifier gains `name_claim`.
- **`documentation/how-to/expose-over-mcp.md`**: one paragraph under "Per-Request Authentication and Actor Derivation", on `name_claim` and decision 12. It also says: "A verifier that wraps another must give the attribute itself; vfs reads it from the verifier it was handed and from nothing inside it." No code block of the page changes.
- **`documentation/reference/shell.md:171`**: "`whoami` prints the id of the principal the line runs as."
- **`documentation/reference/planned-api/index.md:33`**: the row "Principals" goes, since `name` is built and `Authority.system` takes none.

## Earlier decisions this reverses

- Decision 28 of [the job source](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md): a name may hold spaces, and the system may have one. Its decision 27: a principal with no name is "a principal", and no `sub` is in any record. The rulings of 2026-12-12 replace the first and the third, and decisions 4 and 8 the others.
- The verified-token spec's rule that a display `name` is never copied from a token ([its case 4](../2026-11-25-a-verified-token-becomes-an-authority-at-the-edge-and-nowhere-else/spec.md)). It still holds where no claim is named.
- Two picks of [the reference on principals](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/reference-how-principals-groups-service-principals-and-audiences-work.md), section 10, which that page says no ruling made: that nothing sets a name from a call or a token, and that a principal is always shown as `name (id)`.

## Not checked

- On Postgres only the `revoke` of no grant was run, with a key and on version 16. No statement changes, and tests 11 and 19 run there on every version CI has.
- What common identity providers put in `preferred_username` was not looked up. The specification of OpenID Connect was not read for this.
- A pickle of a `Principal` made by an earlier build restores with no `name` set, and reading it raises `AttributeError` (EXECUTED on the prototype). vfs pickles none (READ, a search of `src/vfs`), so nothing is done for a host that kept one.
- The docs site was not built.

## Choices to confirm

1. **Whether the system authority may carry a name**, such as "Nightly cleanup", as the planned pages show. Yes, or no. Taken: no. It can be added in a later release, and until then a reader always knows that the system acted.
2. **Whether `vfs serve` takes the claim as a flag.** A `--name-claim` flag with a variable, or the Python setting alone. Taken: the Python setting alone. A flag is part of the surface and can be added at any time.
3. **Whether a `revoke` that found nothing prints the caller's own name in place of the id it typed.** The name, by ruling 2 read as written, or the id, as an echo of the argument. Taken: the name, with the id in `data`. Going back changes one line and the wording of a message, which is not part of the surface.
4. **Whether a reserved word is refused in any case.** `System` and `Anon` refused, or only the exact spellings. Taken: any case. A refusal can be loosened in a patch release, and a name once admitted cannot be refused in one.
5. **Whether a full name with a space is dropped or repaired.** Dropped, with the id printed, or changed to `Ada.Lovelace`. Taken: dropped. A repaired name is one nobody chose, and a repair can be added later.

## One line

A principal may carry a display name that a sentence prints and nothing compares, stores as an identity or trusts, and every place a program reads back keeps the id.
