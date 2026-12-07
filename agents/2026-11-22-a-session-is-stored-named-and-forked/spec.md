# A session is a handle asked for by authority and id, and nothing is opened or closed

A draft, first written on 2026-11-22 and rewritten on 2026-12-06 to the rulings of 2026-12-05 and cut to one pull request. It was reviewed fit to build on 2026-12-06 (`reviews/2026-12-06-spec-review.md`), and the review's ten Lows are written in. It was checked against the worktree at `a8861e6e`, whose `src/`, `tests/`, `crates/` and `pyproject.toml` equal `dev` at `57c61c88`. It serves roadmap story K10 at gate b, as rank 52 of [the ranked backlog](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md), which notes that it removes and renames public names and so precedes the beta freeze. It is spec 2 of the nine that [the overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) maps, and its first cut: the handle, its id and its owner key. The stored row, `exists`, `fs.sessions`, `fs.remove_session`, the expiry and the row a fork makes are the second cut, [a session's row is kept under an id unique across the file system](../2026-12-06-a-sessions-row-is-kept-under-an-id-unique-across-the-file-system/spec.md), which rests on this one. The text of every decision before the cut is at `git show a8861e6e:agents/2026-11-22-a-session-is-stored-named-and-forked/spec.md`, and the second cut cites it by number. Other specs cite this spec's decisions by their numbers at `a8861e6e`. Before the cut 6 is decision 7 here (`owner_key`), 7 is 5, 8 is 6, 9 is 11 as rewritten, 10 is 8 as rewritten by ruling 41, 11 is 9, 12 is 10, 23 is 12, 24 is 13 and 25 is 14; 13 to 22 and 27 to 28 are the second cut's, and 4 is specs 3 and 6's. This cut rests on the rulings tabled in [the write-up of 2026-12-05](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md): 3, 5, 11, 40, 41, 44 and 45. It rests on the seven studies under `research/` in this directory, and on one probe of 2026-12-06, `probes/probe_session_ids.py`, whose output is quoted beside each claim it supports.

## The outcome wanted

A host asks for a session with `fs.session(authority, id)` and gets a handle whose verbs are made as that authority. The call does no I/O and stores nothing. The id is a name the host chooses, or one vfs makes, and it is safe to use as the name of a folder, `/tmp/<id>`. There is nothing to open and nothing to close: `open_session`, `close`, `closed` and the context managers are gone from both faces. An anonymous caller owns no session, and asking for one raises. The owner of a session is worked out from its authority by one function, `owner_key`, which the stored row, the jobs and the action log all use. Once this cut lands, the second cut stores the row, and specs 3, 4 and 6 add `write_guard`, the turn and the policies to the handle.

## Builds on

- **The overview and the two guides.** [The overview](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md) lists the public names and the shared rules, rulings 10 and 11 among them: a session is a stored record and not a context manager, and its id may be the caller's or one vfs makes. The guide `documentation/how-to/keep-a-session-for-each-conversation.md` and the page `documentation/reference/planned-api/sessions-and-turns.md` describe the whole design, which is not built.
- **The kernel store: built.** `src/vfs/kernel_store/` is on `dev`. This cut uses none of it. The second cut does.
- **The paths module: built.** `validate_segment` (`src/vfs/paths.py:611-631`), `normalize_path` (`:530-552`) and `MAX_SEGMENT_LENGTH` (`:42`) are the rule decision 8 takes for an id.
- **The authority module: built.** `Authority`, `caller_for` (`src/vfs/authority.py:336-353`) and `subject_names` (`:254-256`).
- **[The spec for clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md): drafted, not reviewed.** It holds rulings 40 and 41 in full (its rulings 5 and 6), and gives each session the folder `/tmp/<id>` and `session.temp_path`. Neither is built here. Decision 8 makes every lawful id a lawful folder name, and the second cut frees an id only where that spec can end the folder first.
- **The read-memory spec, spec 3: drafted.** Its ruling of 2026-12-05 (`agents/2026-11-22-the-session-remembers-what-it-read/spec.md:745`) puts `write_guard=True` on `fs.session`. Decision 2 leaves that argument to spec 3's landing.
- **The policy spec, spec 6: drafted.** It puts `policies=` on `fs.session` (its decision 17). Decision 2 leaves that argument to spec 6's landing.
- **The turns spec, spec 4: drafted.** It adds `turn`, `parent`, `start_turn`, `rewind` and `fork` to the handle, and builds `fork(id, *, before=None, authority=None)` under ruling 11. Decision 11 states the rule for a fork to another owner, which spec 4 enforces. Its decision 3 takes the first draft's visible-ASCII rule for a turn id "so that the guide's one sentence about an id is true of both"; decision 8 here widens the session id by ruling 41, and whether a turn id follows is spec 4's to decide, since a turn id names no folder.
- **`context/specifications/archive/070-principal-scoped-sessions/spec.md`: landed 2026-09-06.** Its decision 4, that a session verb is the kernel's verb with the authority filled in, stands. Its decision 5, the context manager and "closed is final", is reversed by decision 12.
- **The retired record `context/decisions/063-a-session-never-widens-itself.md`,** read with `git show 3667fec2^:context/decisions/063-a-session-never-widens-itself.md`. Its rules 1, 2 and 4 bind and are kept by decision 4.
- **`documentation/maintainers/how-we-name.md`: published.** Decision 14 amends it, by ruling 5.

Build order: this cut, then the second cut, then specs 3 and 4 in their order; spec 6 may land at any point after this cut.

## Terms

- **Session.** vfs's side of one conversation: who the agent is, what it has been shown, and where its shell is. Once the second cut lands it is a stored record.
- **Handle.** The Python object `fs.session(...)` returns: an `AsyncSession` on the kernel, a `Session` on the synchronous face. It names a session and holds nothing a store does not.
- **Owner.** The authority a session is made for: its actor and its subjects.
- **Owner key.** 64 hexadecimal characters worked out from the owner by `owner_key`.
- **Id.** A session's name. By ruling 40 it is unique across the whole file system, so one id names at most one session.
- **Host.** The application code that holds the file system object. An agent never holds it.

## What the code does today

Read at `a8861e6e`. "Run" means the probe of 2026-12-06.

| Fact | How it is known |
|---|---|
| A session is made by `open_session(authority)`, which builds a new `AsyncSession` each time and takes no id. | Read, `src/vfs/base.py:676-684`, `src/vfs/sync.py:265-267`. |
| The handle holds three values: the file system, the authority and a closed flag. | Read, `src/vfs/session.py:61-66`. |
| A session is an `async` context manager. `close()` sets the flag, and a closed session never reopens; entering one raises `ValueError(CLOSED_SESSION_DETAIL)`. | Read, `src/vfs/session.py:73-89`. |
| Each of the 26 public coroutines of `AsyncSession`, the ops and `cli`, begins with a check of the flag, and a closed session answers `vfs.invalid`, "the session is closed and cannot reopen; open a new one". | Read, `src/vfs/session.py:42-49`, `:463-469`; `grep -c '_refuse_closed("'` counts 26. |
| The synchronous `Session` wraps an `AsyncSession` and repeats the lifecycle: `closed`, `close`, `__enter__`, `__exit__`, and the flag checked before `cli` and before each hop. | Read, `src/vfs/sync_session.py:45-74`, `:363-367`, `:395-399`. |
| The public names of a handle are the ops, `authority`, `cli`, `close` and `closed`, and a test pins that set and the return annotations. | Read, `tests/base/test_authority.py:316-325`. |
| A session verb has the kernel verb's signature without `authority`, `if_vid` and `if_vids`, pinned per op. | Read, `tests/base/test_authority.py:278-290`. |
| A call that names no authority runs as `default_authority`, or else as the anonymous caller. | Read, `src/vfs/authority.py:336-353`. |
| The anonymous authority's subject names are `('anon',)` and its actor `anon`. The system authority's are `()` and `system`. | Run. |
| `owner_subject` is `None` for the anonymous authority, "else every anonymous caller would own every anonymous row". | Read, `src/vfs/authority.py:259-270`. |
| A `Principal` accepts a `sub` that holds a lone surrogate. | Run: `Principal("ada\ud800")` is built. |
| `normalize_path` folds a path to NFC and strips the space around each segment. `validate_segment` refuses an empty or blank value, `/`, `.` and `..`, a NUL, a control character, a lone surrogate and seventeen format and bidi characters. | Read, `src/vfs/paths.py:530-552`, `:611-631`, `:168-172`, `:952-967`. |
| A storage mounted at `/tmp` would see `/tmp/.vfs` as its own `/.vfs`, which `check_target_path` refuses for `mkdir`: "Cannot mutate reserved metadata root '/.vfs'". `/tmp/.agents` passes. | Run. |
| The unauthenticated refusal hints "open a session with an authority, or configure a default". | Read, `src/vfs/result_errors.py:218-223`. |
| The naming page forbids a noun as a method name, with `session()` as its example, and lists `open_session()` under `open` and `close`. | Read, `documentation/maintainers/how-we-name.md:12`, `:35`. |
| Ruff's rule `A` is on, and `builtins-ignorelist` holds `range` alone. An argument named `id` fails `A002`. | Read, `pyproject.toml:120`, `:141-143`. |
| `src/vfs/base.py` is 3,222 lines and is held at that count. | Read, `tests/lint/allowlist.py:31`; `wc -l`. |
| `open_session` appears in 16 tracked files outside `src/`, `agents/` and `context/`: 8 test files and 8 pages. | Run at `a8861e6e`: `git grep -n open_session`; each is listed under "Scope" and "What the docs must say". |

## The problem

A chat application handles each message in a new request, often in another process. Today's session lives in one object in one process, so whatever it comes to hold is lost between two messages. The fix is to store the session and let any process ask for it by name, which the second cut does. This cut gives the handle the name to ask by.

Today's lifecycle also has nothing left to do. `close()` releases nothing, since a session holds no resource, and the closed flag costs 26 checks, two context managers and one refusal that protects no state.

By ruling 40 an id is unique across the whole file system, and by ruling 41 it may hold anything a vfs path allows, because each session will have a folder `/tmp/<id>` (the clipped-output spec, rulings 3 and 6). An id that is not one lawful path segment, or that normalisation would change, would name a folder other than its own. The rule for an id therefore has to be the path's own rule, fixed before anything is stored under it.

A unique id is also a name that another caller can take first. A host that lets a browser choose ids lets one caller claim the id another caller will use. The caller who takes it reaches nothing of the other's, since a session is tied to the authority it was made for (ruling 40), but the other's session is then refused. The research names a caller-chosen id as the hazard the studies return to most often (`research/history.md`, lineage 2). Decision 9 makes vfs's own ids unguessable, and the docs tell a host how to keep its own safe.

## Decisions

### 1. A session is a record the kernel keeps, and it is not a sixth first-class thing

Article 1 of the constitution allows five first-class things and requires each to have a path. A session has no path of its own and is none of them. It is a record the kernel keeps about calls, as a grant and a posture are records about rights. It is reached through methods of the file system and of the handle. It adds no entry kind and no primitive. The folder `/tmp/<id>` of the clipped-output spec is a directory of ordinary files that the session is given; it is not the session.

Reason: a session describes callers, not the tree.

### 2. `fs.session(authority=None, id=None)` returns a handle and does no I/O

```python
def session(self, authority: Authority | None = None, id: str | None = None) -> AsyncSession: ...
```

It is a plain method on both faces, never a coroutine, as `mounts()` is. `VirtualFileSystem.session` has the same parameters and returns a `Session`, with no hop to the loop thread. It issues no statement, awaits nothing and stores nothing.

- `authority=None` is resolved once, here, by `caller_for(authority, self._default_authority, op="session")`: the kernel's `default_authority`, or else the anonymous authority, which decision 5 refuses.
- `id=None` is filled in here with `new_session_id()` (decision 9).
- The checks are made by the handle's constructor, so a handle built directly is held to them too: `AsyncSession(fs, authority, id)` and `Session(fs, authority, id)`, all three required.
- A value of the wrong type raises `TypeError`: "authority must be an Authority, got <type name>" and "a session id is a str, got <type name>".
- An unlawful id (decision 8) and an anonymous authority (decision 5) raise `ValidationError` (`src/vfs/exceptions.py:57`), which carries a `Result` whose one error is of the kind `vfs.invalid`, as `MountError` carries one.
- **`write_guard` and `policies` are not arguments in this cut.** Spec 3 adds `write_guard: bool = True` in the landing that builds the guard, by ruling 3, and spec 6 adds `policies` in the landing that asks them. An argument that changed nothing would promise a refusal vfs does not yet make.

A refusal here is raised, not returned, because the call returns a handle and has no `Result` to give back. Each is a mistake in the host's code, as a bad `Principal` is.

Reason: overview ruling 10. A handle that costs nothing can be asked for at the top of every request.

### 3. The handle holds three values in this cut, and none of them changes

| Slot | Public as | What it is |
|---|---|---|
| `_fs` | nothing | the kernel |
| `_authority` | `authority` | the authority every call is made as |
| `_id` | `id` | the id, as given or as made |

- The classes keep their names, `AsyncSession` and `Session`, exported from `vfs`. `Session` keeps its slots `_facade` and `_session` and reads `authority` and `id` from the wrapped `AsyncSession`.
- No method replaces `authority` or `id`, and assigning either raises `AttributeError`. A host that wants other values asks for another handle.
- Two handles for one id are two objects. A handle compares and hashes by identity, as today.
- A handle is never pickled: `__reduce__` raises `TypeError`, "a session handle cannot be pickled; pass its authority and its id, and ask for the handle again with fs.session". What crosses a process boundary is the authority and the id.
- Several calls may run at once through one handle. Nothing on it is written after it is made.
- The handle carries every op and `cli`, and nothing that reaches a mount, the kernel or the kernel store.
- On a handle, `delete` is the file verb and nothing else. Removing a session is the second cut's `fs.remove_session`.
- Later cuts and specs add slots: the second cut `_ref`, the session's owner key and id worked out once; spec 3 `_write_guard`; spec 6 `_policies`; spec 4 `_turn` and `_parent`.

Reason: a handle that holds nothing a store does not can be dropped at any moment, and two processes cannot disagree about a session because of what one of them remembers.

### 4. A session stores no right, and every call is judged on the handle's authority at the time of the call

A call through a handle is the kernel's verb with the handle's authority filled in, and the kernel derives the caller's rights again on that call. A right taken away takes effect on the next call through every handle. A handle never widens: its authority is fixed when it is made, and a wider authority is a new handle, from a new proof, made by the host.

Reason: rules 1, 2 and 4 of the retired record on sessions, and decision 4 of the archived spec. A stored right would be a stale right.

### 5. An anonymous authority owns no session

`fs.session(Authority.anonymous(), ...)` raises `ValidationError` with the kind `vfs.invalid` and the detail "an anonymous caller owns no session; pass an authority that names the caller". So does `fs.session()` on a kernel with no `default_authority`, and `AsyncSession(fs, Authority.anonymous(), id)`.

Every anonymous caller is one principal, `anon`. If it owned sessions, every anonymous caller would be one owner, and the id would be the only thing between two of them. One caller could then read another's shell variables or its saved output. A host with callers it cannot name gives each a principal of its own, or works without a session, which the guide allows. The clipped-output spec relies on this rule (its decision 6).

Reason: it is the rule `owner_subject` already applies to rows (`src/vfs/authority.py:259-270`), for the same reason, applied to sessions.

### 6. The system authority owns sessions as one owner

`fs.session(Authority.system(), id)` is lawful. Every caller that holds the system authority is one owner. That is not the hazard of decision 5, because the system authority cannot be derived from anything on a wire: whoever holds it is the host itself.

Reason: one rule for every named authority.

### 7. The owner key is a SHA-256 over the actor and the subjects, and it is worked out by one function

```python
OWNER_KEY_DOMAIN: Final = "vfs.owner.v1"

def owner_key(authority: Authority) -> str:
    names = sorted(set(authority.subject_names))
    payload = json.dumps([OWNER_KEY_DOMAIN, authority.actor.sub, names], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8", "surrogatepass")).hexdigest()
```

It lives in `src/vfs/authority.py`, in the "Ownership" group beside `owner_for`, with `OWNER_KEY_DOMAIN` among the module's constants. By ruling 40 a session is tied to the authority it was made for: the second cut stores this key on the session's row and compares it on every use, and it is no longer half of the session's name. Spec 7 keys a job by it (its decision 7), and the action log keeps it on each row (`agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md:108`). It answers for every authority, the anonymous one included, because a job and a log row name whoever made the call; that an anonymous caller owns no session is decision 5, and not this function's. It lands in this cut because three specs need it and none of them should wait for the others.

- **Encoding.** A JSON array of three items: the domain string, the actor's `sub`, and the subjects' distinct `sub` values in sorted order. JSON quotes and escapes each name, so no two different owners produce the same text. Run: actor `a:b` for subject `c` and actor `a` for subject `b:c` give different keys.
- **`ensure_ascii=False` and `surrogatepass`.** Each character is kept as itself and the text is hashed as UTF-8, so a character outside the Basic Multilingual Plane and the surrogate pair that would encode it are two names with two keys; an ASCII escape writes both as one text, which the code review of 2026-12-06 found (its M1). A lone surrogate, which a `Principal` accepts, is encoded as its own three bytes and still has a key. EXECUTED: the key of `Principal("ada\ud800")` is 64 characters, `Principal(chr(0x1F600))` and `Principal(chr(0xD83D) + chr(0xDE00))` give 2 keys where the ASCII encoding gave 1, and the pinned literal below is unchanged, since an ASCII name's text is the same in both encodings.
- **Length.** 64 lowercase hexadecimal characters, always. A column that holds one is `BytewiseString(64)`.
- **Not secret.** Anyone who knows the names can work the key out. It is never accepted from a caller; it is only computed from an `Authority`.
- **What is in it.** The actor's `sub` and each subject's `sub`, and nothing else.
- **What is not.** A principal's `kind` and `scopes`: rights are granted to a `sub`, and a token renewed with other scopes is the same caller. Run: scopes are ignored. `provenance` and `source_identity`: the same caller proven at the edge or built in process is one owner. `narrowing`: it limits what a call may do, which decision 4 judges on each call, and does not change whose session it is.
- **Pinned.** `owner_key(Authority.of(Principal("ada")))` is `c89785ff169d1036d93fffc2def73fe29597cba670397ba904dc4cf1d0ccdd55` (run), and a test holds that literal so a change of encoding fails by name.

| Authority | Owner |
|---|---|
| a person acting as itself | its own, apart from every agent's |
| an agent acting for one person | that pair |
| the same agent acting for another person | another owner |
| an agent acting for a set | that agent and that exact set, in any order |
| the system authority | one owner, decision 6 |
| the anonymous authority | one key, which names jobs and log rows and never a session, decision 5 |

Reason: the overview's ownership rule, written once. A separator character joined between names would let two owners meet, and one studied project has an open bug from exactly that (`research/framework-session-stores.md`, section 1).

### 8. An id is one lawful segment of a vfs path, unchanged by normalisation, of at most 255 bytes, and not `.vfs` or `.agents`

Ruling 41: a session id may hold anything a vfs path allows. The rule is the path's own rule for one segment, applied so that `/tmp/<id>` is exactly the folder of that id.

```python
SESSION_ID_MAX_BYTES: Final = MAX_SEGMENT_LENGTH   # 255 UTF-8 bytes

def check_session_id(id: object) -> str: ...
```

`check_session_id` returns the id unchanged, or raises, checking in this order:

- **`TypeError`** for anything that is not a `str`: an integer, a `UUID`, `bytes`. Coercing with `str()` would make `123` and `"123"` one session without the host having said so.
- **`ValidationError`, `vfs.invalid`,** for an id longer than 255 UTF-8 bytes, `MAX_SEGMENT_LENGTH`, its lone surrogates counted at three bytes each: "a session id is at most 255 bytes in UTF-8, and this one is longer". The length is checked first and its detail repeats nothing of the id, so no later clause reads more than 255 bytes and a refusal that repeats an id is bounded by that length: the normalisation refusal repeats the id twice, as escaped text, and a 253-byte id gave a message of 1,332 characters (the code review of 2026-12-06, its L2, and the second review's L1).
- **`ValidationError`, `vfs.invalid`,** for an id that `validate_segment(id, "a session id")` refuses: empty or blank, holding `/`, exactly `.` or `..`, or holding a NUL, a control character, a lone surrogate or one of the format and bidi characters a path refuses. The detail is the message `validate_segment` gives, which names the rule and the character.
- **`ValidationError`, `vfs.invalid`,** for an id that `normalize_path("/tmp/" + id)` would change: one not in NFC, or with space at either end. The detail is "a session id must be written as a path keeps it: <repr of id> becomes <repr of the normalised segment>". It is refused and not normalised, because a host compares the id it passed with `session.id`, and the two must be the same text.
- **`ValidationError`, `vfs.invalid`,** for the id `.vfs`: "a session id may not be '.vfs', the name of a mount's reserved tree". A host may mount a storage at `/tmp` (the clipped-output spec, choice 1), and that storage refuses its own `/.vfs` as a folder. Run.
- **`ValidationError`, `vfs.invalid`,** for the id `.agents`: "a session id may not be '.agents', the name of a mount's tools and skills". A storage mounted at `/tmp` reads `/tmp/.agents` as its own `/.agents` (`src/vfs/paths.py:56`, `:728-741`). Refusing it is the side that can be lifted later (choice 8).

What passes, run: `conv_123`, a UUID, `user:42`, `a b`, `café` in NFC, `会話`, an emoji, `.x`, `*`, `it's`, and 255 ASCII characters: 11. What is refused, run: `user:42/conv:7`, the empty string, ` a`, `a `, a newline, a NUL, a zero-width space, `café` in NFD, `.`, `..`, `.vfs`, `.agents`, 256 ASCII characters, and 128 `é` (256 bytes): 14.

- **Compared byte for byte.** Nothing is trimmed, folded or coerced after the check. `Conv_1` and `conv_1` are two sessions.
- **One session per id.** By ruling 40 an id names at most one session in the file system, whoever asks. Nothing is stored in this cut, so two handles of two authorities with one id are both made; the second cut refuses the second at its first stored record.
- **A quoted id.** An id may hold a character a shell reads, such as a space or `*`, and an agent quotes the path of such a folder (the clipped-output spec, ruling 6).
- **Where it lives.** `SESSION_ID_MAX_BYTES`, `check_session_id` and `new_session_id` are in a new module, `src/vfs/session_ids.py`. It imports `vfs.paths`, `vfs.results` and `vfs.exceptions`, and sits on a rung of its own, `("vfs.session_ids",)`, added to the ladder between the rung of `vfs.params` and `vfs.exceptions` (`tests/lint/test_code_shape.py:69-77`) and the rung of `vfs.kernel_store` (`:78`). Units that share a rung may not import each other, so it cannot sit beside `vfs.exceptions`, which it imports; one rung below the kernel store, the store may import it in the second cut.

Reason: ruling 41, and the folder of rulings 3 and 39. The first draft's visible-ASCII rule was ruled against; the clipped-output spec's choice 8 read the ruling as visible ASCII less `/`, `.` and `..`, and this decision reads it as written (choice 2).

### 9. A made id is `ses_` and 26 characters from 128 random bits

```python
def new_session_id() -> str:
    return "ses_" + base64.b32encode(secrets.token_bytes(16)).decode("ascii").rstrip("=").lower()
```

30 characters, from the operating system's secure generator. Run: 100,000 made, 100,000 distinct, each 30 characters, each lawful under decision 8. Its uniqueness rests on the 128 bits and on no clock, so two processes that make ids at one moment do not meet.

The prefix reserves nothing: a host may pass an id that begins `ses_`. Spec 4's `fork` with no id takes its id from this function.

Reason: by ruling 40 an id is a name other callers can take, so an id vfs makes is one no caller can guess. Two studied projects had four defects from a time inside an id (`research/framework-session-stores.md`, lesson 3).

### 10. The same call returns the same session whether or not it exists, and no call asks to create one

There is no create and no open. `fs.session(authority, id)` is both, by overview ruling 10. Because the call does no I/O, it cannot know whether the id is taken by another authority. The second cut answers that at the first record that would store something: the id is refused there with `vfs.exists`, and nothing of the other session is read or shown. This answers the clipped-output spec's first item under "Not checked".

Reason: a handle that is free to ask for is what lets a stateless request handler begin with it.

### 11. A changed set of people is another owner, and the session is carried over by a fork to a new id

An agent acts for two people in a group chat, and a third joins. The authority of the next request has three subjects, so its owner key differs. By ruling 40 the id the conversation used belongs to the session made for the first two, so the new authority cannot use it: the second cut refuses it at the first stored record (decision 10).

By ruling 11 the host carries the session over: `earlier.fork(new_id, authority=new_authority)`, where `earlier` is a handle of the old authority and `new_id` is an id not in use. Spec 4 builds `fork`; this decision fixes the rule it enforces.

- **Share a subject.** The fork is allowed only when `set(old.subject_names) & set(new.subject_names)` is not empty: the two authorities name at least one subject in common, compared by `sub`. A session is never handed to people none of whom were in it.
- **The system authority.** It has no subjects, so it shares none: a system session is never carried to another owner, and no session is carried to the system authority (choice 5).
- **The anonymous authority.** It owns no session, so it is never a target (decision 5).
- **What is carried and what is not** is spec 4's: what the session was shown, its shell state and its turns, and no waiting job.
- Every call through the new session is judged on the new authority's rights, as every call is (decision 4). A stamp is not a right.

Reason: ruling 11, written to ruling 40. The first draft gave the new set a new and empty session under the same id, which ruling 40 makes impossible.

### 12. `open_session`, `close`, the context managers and the closed refusals are removed, and nothing replaces them

Removed from `AsyncSession`: `closed`, `close`, `__aenter__`, `__aexit__`, `_close_now`, `_refuse_closed` and its 26 call sites. Removed from `src/vfs/session.py`: `CLOSED_SESSION_DETAIL`, `closed_refusal` and the banner "The closed fact". Removed from `Session`: `closed`, `close`, `__enter__`, `__exit__`, and the checks of the flag in `cli` and `_result`. Removed from both file systems: `open_session`.

No alias is kept, by overview ruling 15. `fs.session(authority)` with no id is what `fs.open_session(authority)` was: a handle whose verbs carry the authority.

The module docstrings of `src/vfs/session.py` and `src/vfs/sync_session.py` and the class docstrings say what a handle is now, with the example `s = fs.session(Authority.of(Principal("alice")), "conv_123")`.

Reason: a session holds no resource of the process, so there was nothing to close. Two wire protocols learned that a session tied to an object's or a connection's life ends whenever a stateless handler returns (`research/wire-protocol-sessions.md`, lesson 1).

### 13. After its file system is closed, a handle answers as the file system does

| Call | On a closed file system |
|---|---|
| `fs.session(...)` | returns a handle; it reads no state |
| a verb through a handle | the kernel's own refusal, `vfs.unavailable.backend`, "the filesystem is closed"; on the synchronous face, the facade's closed fact, as its own verbs answer |
| `cli` through a handle | whatever `fs.cli` answers on that face |

The handle has no closed state of its own.

Reason: one closed fact, the kernel's, in place of two.

### 14. `documentation/maintainers/how-we-name.md` gains one exception, for `session()`

Ruling 5. The page forbade `session()` because the name hid that the thing had to be closed. Nothing is made by the call any more, and nothing has to be closed. The amendment, exactly:

Under "Nouns", the second item becomes:

> - **A noun is never a method name by itself, with one exception.** A method called `posture()` does not say whether it reads the posture or sets it. The exception is a method that takes what names one thing and returns a handle to it, and does nothing else: it stores nothing, reads nothing, and returns nothing that must be closed. `session(authority, id)` is that method.

Under "Methods", one row is added after "Plural noun":

> | Singular noun, with what names it | The method returns a handle to the one thing, and does no work | `session()` |

Under "The verbs", the row for `open` and `close` becomes:

> | `open`, `close` | The thing holds resources of this process and must be closed | `close()` |

The second cut adds `remove_session()` to the row for `add` and `remove`, with the method it names. Spec 4 adds `start`.

Reason: the rule exists so that a name does not hide work or a duty. This name hides neither.

### 15. The argument `id` is allowed past ruff's builtins rule

`builtins-ignorelist = ["id", "range"]` under `[tool.ruff.lint.flake8-builtins]` in `pyproject.toml`, with the comment "The read verb's byte range and a session's id are spelled as the public arguments." The argument is `id` on `fs.session`, on both handle constructors and on `check_session_id`, and the public name is `session.id`, so the argument is spelled as the property is.

Reason: `A002` refuses an argument named `id` today, and renaming the public argument to dodge a lint rule would make the guides' `fs.session(authority, id)` false.

### 16. The unauthenticated hint names the fix that is left

The hint of `ErrorKind.unauthenticated` at `src/vfs/result_errors.py:221` becomes "This mount's posture needs a name: pass an authority, or configure a default." Opening a session is no longer a step a caller takes, and passing `authority=` to the verb, or asking for a session with one, is the fix.

Reason: a hint must name a call that exists.

## Cost

This cut adds no statement and no structure that grows.

- **Per verb call, about 150,000 a day.** `fs.session` does no I/O: one call of `caller_for`, `check_session_id` over at most 255 bytes, and, with no id, 16 random bytes. A verb through a handle loses the closed flag's check and issues the statements the direct call issues, no more.
- **Per file write, per index visit, per batch, per corpus, per lock.** Nothing. No lock is taken and nothing is stored.
- **Memory.** A handle holds three references.

## Left as it is

- **The stored row, `exists`, `fs.sessions`, `fs.remove_session`, `session_lifetime`, the refusal of a taken id and the row a fork makes.** The second cut.
- **`write_guard` and the stamps.** Spec 3.
- **`policies`.** Spec 6.
- **The turn, `start_turn`, `rewind` and `fork`.** Spec 4.
- **The folder `/tmp/<id>`, `session.temp_path` and `TMPDIR`.** The clipped-output spec.
- **A session over MCP.** By rulings 44 and 45 a served call's session is chosen in code, never by the model, and `serve` takes no rule that names one. A host that wants sessions behind its own server calls `fs.session` there. Nothing in this cut reads a session from a request.
- **A view of sessions in the namespace.**
- **The scripts under `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/`,** which call `open_session`. They belong to a finished study and no gate runs them.
- **`documentation/maintainers/mounts.md`,** whose sentences about a session still hold.

## Tests

Each is written and seen failing before the code. None reads a clock. "Statements" are counted by a `before_cursor_execute` listener on the root storage's engine, leaving out `BEGIN`, `COMMIT`, `PRAGMA`, `SAVEPOINT`, `RELEASE` and `ROLLBACK`.

The id, in `tests/test_session_ids.py`:

- `test_a_lawful_id_comes_back_unchanged`: the 11 ids decision 8 lists as passing each return unchanged from `check_session_id`.
- `test_an_unlawful_id_is_refused`, one case for each of the 14 refused ids decision 8 lists: each raises `ValidationError` whose `result.errors` holds 1 error of the kind `vfs.invalid`.
- `test_an_id_that_is_no_str_is_a_type_error`: `123`, a `uuid.UUID` and `b"conv"` each raise `TypeError`. 3 cases.
- `test_an_id_names_its_own_folder`: for each lawful id, `check_session_id(id) == id`, `normalize_path("/tmp/" + id) == "/tmp/" + id` and `Path("/tmp/" + id).name == id`. 11 cases; it fails today on the import of `vfs.session_ids`.
- `test_an_id_over_the_limit_is_refused_by_its_length_and_never_echoed`: five ids over 255 bytes, four of them a million characters long (a leading space, slashes, plain, lone surrogates) and 128 `é`, each refused by the length rule with a message under 200 characters that does not hold the id. 5 cases.
- `test_a_refusal_echoes_at_most_the_longest_lawful_id_twice`: a 255-byte id with a leading space is refused by the normalisation rule with a message under 710 characters.
- `test_a_made_id_is_thirty_lawful_characters`: 1,000 calls of `new_session_id` give 1,000 distinct ids, each 30 characters, each beginning `ses_`, each passing `check_session_id`.

The owner key, in `tests/test_authority.py`:

- `test_the_owner_key_is_64_hex_characters`.
- `test_the_owner_key_ignores_order_kind_scopes_and_repeats`: one set given in two orders, with two kinds and two sets of scopes, gives 1 key.
- `test_a_joined_subject_is_another_owner`: an agent for `{ada}` and for `{ada, grace}` give 2 keys.
- `test_names_that_join_alike_do_not_collide`: actor `a:b` for `c` and actor `a` for `b:c` give 2 keys.
- `test_the_owner_key_takes_any_name`: a `sub` with a lone surrogate gives 64 characters.
- `test_a_surrogate_pair_is_not_the_character_it_encodes`: `Principal(chr(0x1F600))` and `Principal(chr(0xD83D) + chr(0xDE00))` give 2 keys; a string literal would join the two escapes into one character, so the pair is built with `chr`.
- `test_every_authority_has_an_owner_key`: the anonymous and the system authority each give 64 characters, and the two differ.
- `test_the_owner_key_is_pinned`: `owner_key(Authority.of(Principal("ada")))` equals the literal of decision 7.

The handle, in `tests/base/test_session_handle.py`:

- `test_asking_for_a_session_issues_no_statement`: on a kernel over a SQLite file, two calls of `fs.session(ALICE, "c")` and one of `fs.session(ALICE)` issue 0 statements, return 3 distinct objects, and the first two have `id == "c"`.
- `test_a_session_with_no_id_is_given_one`: `fs.session(ALICE).id` passes `check_session_id` and begins `ses_`.
- `test_an_anonymous_authority_owns_no_session`: `fs.session(Authority.anonymous(), "c")`, `fs.session()` on a kernel with no default, `session()` on a kernel whose default is the anonymous authority, `AsyncSession(fs, Authority.anonymous(), "c")`, and on the synchronous face `sync_fs.session(Authority.anonymous(), "c")`, `sync_fs.session()` and `Session(sync_fs, Authority.anonymous(), "c")` each raise `ValidationError` with 1 error of the kind `vfs.invalid`. 7 raises. With `default_authority=ALICE`, `fs.session().authority` is `ALICE`.
- `test_the_system_authority_owns_a_session`: `fs.session(Authority.system(), "c").authority.is_system` is true.
- `test_a_wrong_type_is_refused`: `fs.session("alice")` and `fs.session(ALICE, 7)` each raise `TypeError`. 2 raises.
- `test_an_unlawful_id_is_refused_by_the_handle`: `fs.session(ALICE, "a/b")` and `Session(sync_fs, ALICE, ".vfs")` each raise `ValidationError`.
- `test_a_handle_offers_no_way_to_change_itself`: assigning `authority` or `id` raises `AttributeError`, on both faces. 4 raises.
- `test_a_handle_is_never_pickled`: `pickle.dumps` and `copy.copy` of a handle each raise `TypeError`, on both faces. 4 raises.
- `test_a_right_taken_away_binds_the_next_call_through_a_handle`: one handle reads a file under a grant, the grant is revoked, and the same handle's next read is refused. 1 success, then 1 refusal, with 1 handle made.
- `test_delete_on_a_handle_is_the_file_verb`: `session.delete()` and `session.delete(path=None)` each answer `vfs.invalid` with the verb's own message. 2 refusals.
- `test_a_handle_on_a_closed_file_system_answers_as_the_file_system`, per op of `ALL_OPS`: after `await fs.close()`, `fs.session(ALICE, "c")` returns a handle, the verb answers `vfs.unavailable.backend`, and the storage records 0 calls. It replaces `tests/base/test_authority.py::test_a_closed_session_refuses_and_dispatches_nothing` and `::test_closed_is_final`, which are deleted.

Changed tests:

- `tests/base/test_authority.py::test_a_session_verb_is_the_direct_call_with_the_authority_filled_in` (`:264-275`): `s = routed.session(ALICE, "c")` with no `async with`; asserts `s.authority == ALICE and s.id == "c"`.
- `tests/base/test_authority.py::test_session_verbs_take_no_identity_argument` (`:278-290`): unchanged.
- `tests/base/test_authority.py::test_a_session_cannot_reach_a_mount` (`:316-325`): the public names of both faces are `ALL_OPS | {"authority", "cli", "id"}`, and the return annotations allowed are `Result`, `LineResult`, `Authority` and `str`. Neither face has `close`, `closed`, `__enter__`, `__exit__`, `__aenter__` or `__aexit__`.
- `tests/base/test_authority.py::test_a_session_needs_no_default_on_the_filesystem` (`:328-333`): `fs.session(ALICE)` with no `async with`.
- `tests/test_sync.py::test_the_constructors_and_the_context_managers_are_twins` (`:341-350`): `SESSION_COROUTINES` counts `len(ALL_OPS) + 1`, for `cli`; `session` is a twin on both faces as `mounts` is; the two lines that pair the session's context managers go.
- `tests/test_sync.py::test_a_sync_session_verb_is_the_facade_call_with_the_authority_filled_in` (`:841-856`): `s = routed.session(ALICE, "c")`; asserts `s.authority == ALICE and s.id == "c"`.
- `tests/test_sync.py::test_a_closed_sync_session_refuses_and_dispatches_nothing` (`:858-879`) becomes `test_a_sync_handle_on_a_closed_facade_answers_as_the_facade`, per op: after `fs.close()`, the handle's verb equals the facade's own verb on the closed facade, and the storage records 0 calls.
- `tests/test_sync.py::test_sync_closed_is_final` (`:892-898`) is deleted.
- `tests/test_package.py::test_the_session_lifecycle_is_gone`: neither file system class has `open_session`, and `vfs.session` has neither `CLOSED_SESSION_DETAIL` nor `closed_refusal`, and `KIND_CONTRACTS[ErrorKind.unauthenticated].hint` holds no "open a session": 5 things looked for, 0 found.
- `tests/lint/test_code_shape.py`: the ladder holds `("vfs.session_ids",)` on its own rung between those of `vfs.exceptions` and `vfs.kernel_store`, and the existing ladder test passes with the new module's imports.
- Every other caller under "Scope" is rewritten to `fs.session(...)` with no `with` and keeps what it asserts.

The gate's `uv run ruff check src/ tests/` exits 0 with an argument named `id` in `src/vfs/base.py`.

## Scope

One pull request, green at its end.

In, the code:

- `src/vfs/session_ids.py`, new: decisions 8 and 9.
- `src/vfs/session.py`: decisions 2, 3, 5 and 12; the constructor `AsyncSession(fs, authority, id)` and its checks; `id`; `__reduce__`.
- `src/vfs/sync_session.py`: the same for `Session(fs, authority, id)`.
- `src/vfs/base.py`: `session` in place of `open_session` (`:676-684`). The line count changes by a handful; its entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:31`) is set to the new count in the same commit, by ruling 74.
- `src/vfs/sync.py`: `session` in place of `open_session` (`:265-267`).
- `src/vfs/authority.py`: `OWNER_KEY_DOMAIN` and `owner_key` (decision 7).
- `src/vfs/result_errors.py:221`: decision 16.
- `pyproject.toml:141-143`: decision 15.
- `tests/lint/test_code_shape.py:77-78`: the rung `("vfs.session_ids",)` between `vfs.exceptions`'s and `vfs.kernel_store`'s.

In, the tests: the new and changed tests under "Tests", and each caller, file by file, as `git grep -n "open_session\|\.closed is\|closed_refusal\|CLOSED_SESSION_DETAIL"` lists them at `a8861e6e`:

| File | What it becomes |
|---|---|
| `tests/base/test_authority.py:270-271`, `:293-303`, `:306-313`, `:316-325`, `:331` | as "Tests" says |
| `tests/base/test_dispatch.py:2158`, `:2167` | `fs.session(Authority.system())`, with no `with` |
| `tests/base/test_gates.py:324` | `fs.session(ADA)`, with no `async with` |
| `tests/base/test_listing_cursor.py:422` | `fs.session(SYSTEM)` |
| `tests/base/test_mounts.py:471` | `fs.session(Authority.system())`, with no `async with` |
| `tests/shell/test_budgets.py:112`, `:223`, `:243` | `fs.session(ADA)` |
| `tests/shell/test_host.py:933-945` | the session's `close` goes, and the fifth result is `await fs.session(ADA).cli("if")`, a line the parser refuses, so the successes `[True, False, False, False, False]` and the exit codes of 2 stay as they are |
| `tests/shell/test_host.py:979-984` | renamed `test_a_session_runs_a_line_as_its_authority`; the two lines from the close on go |
| `tests/shell/test_host.py:990` | `session = fs.session(ADA)`, with no `with` |
| `tests/shell/test_host.py:994-1002` | `fs.session(ADA)`; the closed session's line and its assertion go, and the closed facade's stay |
| `tests/test_sync.py:345`, `:848-850`, `:858-879`, `:888`, `:892-898`, `:982`, `:990` | as "Tests" says, and `fs.session(ALICE)` with no `with` elsewhere |

In, the docs: every page under "What the docs must say".

Out: everything under "Left as it is".

As built, three small departures. `src/vfs/session_ids.py` holds a fourth name, `session_refusal(detail)`, the one builder of the `ValidationError` a session raises, which the anonymous refusal in `src/vfs/session.py` uses too, so the refusal's shape has one owner; it is not in `vfs.__all__`. `VirtualFileSystem.session` asks the kernel's `session` for the handle and wraps its authority and id, so the default and the made id are resolved in one place, at the cost of one more handle object and no I/O. `tests/shell/test_host.py::test_a_closed_facade_answers_a_line_with_a_classified_refusal` keeps the session's line and asserts it equals the closed facade's, which pins decision 13 for `cli` on the synchronous face.

## What the docs must say

- **A session is vfs's side of one conversation, and the object is a handle.** Asking for one costs nothing and stores nothing.
- **There is nothing to close.** No `with`, no `close()`.
- **The id is a name, unique across the file system, and safe as a folder name.** It may hold anything one segment of a vfs path may hold, written as a path keeps it, up to 255 bytes; it may not be `.`, `..`, `.vfs` or `.agents`. It is kept exactly as given. With no id, vfs makes one that no one can guess.
- **A session is tied to the authority it was made for.** Another authority that uses its id is refused and reaches nothing. So an id is not a secret, and it is also not free for anyone to take: let vfs make the id, or make it from something the caller cannot choose, such as the conversation's own server-side id. A host that passes an id straight from a browser lets one caller take the id another will use.
- **When the people a session acts for change, fork it to a new id with the new authority.** The two must share at least one person.
- **An anonymous caller owns no session.**
- **A session stores no right.** Every call is judged at the time of the call.
- **A session over MCP is chosen in the host's own server code,** never by the model, and `serve` names none.

Pages, each changed:

| Page | Change |
|---|---|
| docstrings of `AsyncVirtualFileSystem.session`, `VirtualFileSystem.session`, `AsyncSession`, `Session`, their `id` and `authority` | the content of the reference pages |
| docstrings of `check_session_id`, `new_session_id`, `SESSION_ID_MAX_BYTES`, `owner_key` and `OWNER_KEY_DOMAIN` | `check_session_id`, `new_session_id`, `SESSION_ID_MAX_BYTES`, `owner_key` and `OWNER_KEY_DOMAIN` are not added to `vfs.__all__`, and no API page pulls them; their docstrings are read in the source. The docs export reads `vfs.__all__` alone (`scripts/docs_export.py:159-166`), so the new module adds no name it must place, and `AsyncVirtualFileSystem.session`, `VirtualFileSystem.session` and the two handles' `id` reach the reference through `::: vfs.AsyncVirtualFileSystem`, `::: vfs.VirtualFileSystem`, `::: vfs.AsyncSession` and `::: vfs.Session`. |
| `documentation/reference/python-api/sessions.md` | opens: "A session is vfs's side of one conversation. `fs.session(authority, id)` returns a handle to it, and the handle has every call the file system has, made as that authority. `AsyncSession` has calls you `await`, and `Session` has the same calls as plain ones. There is nothing to open and nothing to close." |
| `documentation/reference/glossary.md:145-157`, `glossary.json:52-56` | the paragraph at `:151` becomes: "A session belongs to the caller it was made for. Its id is unique across the file system, so another caller who passes the same id is refused and reaches nothing of it." The summary in `glossary.json` gains `"types": ["AsyncSession", "Session"]`. |
| `documentation/maintainers/how-we-name.md` | decision 14 |
| `documentation/tutorials/control-who-can-access-files.md:71`, `:78`, `:83-84`, `:87`, `:203` | the new hint; "Ask for a session for each of two people"; `fs.session(...)` twice; the summary line names `fs.session` |
| `documentation/how-to/keep-a-session-for-each-conversation.md:45`, `:47`, `:251`, `:272`, `:274` | the id rule of decision 8 in place of visible ASCII; ":47" says a session belongs to the authority it was made for and another caller with the same id is refused; ":251" says the same of two owners; ":272" forks to a new id, `earlier.fork(new_id, authority=new_authority)`; ":274" says why a browser's id is not safe as it comes, as above |
| `documentation/reference/planned-api/sessions-and-turns.md:3`, `:18`, `:37`, `:41-46`, `:204`, `:234` | the same rules; the row at `:204` is split into a session id (decision 8) and a turn id (spec 4's rule, unchanged); the row at `:234` says "Anything one segment of a path may hold. Ruled on 2026-12-05." |
| `documentation/explanation/how-jobs-sessions-and-turns-fit-together.md:43-47` | the heading becomes "Why an Id Is Unique and Tied to Its Caller"; the session is stored under its id, which is unique across the file system, and tied to the authority it was made for; a caller who passes another's id is refused and reaches nothing; ids from a browser are chosen by the host, as the guide says |
| `documentation/reference/planned-api/sessions-and-turns.md:92` | a turn id follows spec 4's rule, which is unchanged; the sentence no longer says it is the session id's rule |
| `documentation/reference/planned-api/index.md:50` | unchanged: it already maps `open_session` to `fs.session(authority, id)` |
| `docs/how-to/run-calls-as-a-principal.md:31-48` | "Or ask for a session", `s = fs.session(alice)` with two awaited calls; the paragraph and fence about a closed session go |
| `docs/reference/session.md` | construction by `fs.session`; the attributes `authority` and `id`; no lifecycle section; no closed refusal; its first heading `# \`AsyncSession\`` kept, which `tests/test_sync.py:939` reads |
| `docs/reference/sync.md:87-108` | the same for `Session`; its first heading kept, which `tests/test_sync.py:938` reads |
| `docs/reference/api.md:16`, `:24` | `session(authority=None, id=None)`; the new hint |
| `docs/reference/glossary.md:51`, `:63` | the new entry, without "Closed is final"; the new hint |
| `docs/how-to/share-a-folder-with-grants.md:131`, `docs/explanation/open-in-process-loud-at-the-edge.md:43` | the new hint |

## Earlier decisions this reverses

- **Decision 5 of the archived spec on principal-scoped sessions:** a session is opened as a context manager, and closed is final. Reversed by decision 12.
- **The naming page's rule** that `session()` is not a method name, and the naming work of 2026-11-16 that renamed it `open_session`. Reversed by decision 14, by ruling 5.
- **This spec's first draft, in five places, by rulings 40 and 41.** Its title and its decision 6 stored a session under its owner key and its id together, so that another authority with the same id reached a session of its own; now an id names one session in the file system, and the owner key is recorded with it (decision 7). Its decision 9 gave a changed set of people a new and empty session under the same id; now that id is refused to them and the carry is a fork to a new id (decision 11). Its decision 10 allowed visible ASCII only and said an id is never joined into a path; now an id is one lawful path segment and names a folder (decision 8). Its choice 4 on the alphabet is ruled by ruling 41. Its `strict=` argument is gone, by ruling 3, and `write_guard` arrives with spec 3.
- **`MANAGEMENT_METHODS`** is not changed by this cut. The second cut adds two names.

## Not checked

- **The second cut's design.** Its statements, its refusal of a taken id and its costs are in its own spec, and were not run.
- **The docs site.** `scripts/docs.sh check` was not run, and the docs export was not read for the new module's names.
- **Whether any page under `docs/` or `documentation/` names a session's lifecycle in words this spec's grep did not catch,** such as "close the session". The grep was of the names in the code.
- **Whether a host's id with a space or `*` is quoted correctly by every place that prints a path,** which matters once the clipped-output spec prints `/tmp/<id>`.
- **The Postgres leg.** This cut issues no statement.

## Choices to confirm

1. **The cut.** Taken: two pull requests, this handle first and the stored row second, as the first draft's two landings were. The other side is one pull request for both, which would put about thirty statement tests on two engines into the same review as twenty files of callers.
2. **Ruling 41 read as written. Ruled on 2026-12-05** (ruling 41; the clipped-output spec's ruling 6, which ruled the portable filename set and that set with five more characters against): an id is any lawful segment of a vfs path, Unicode and inner spaces included. The clipped-output spec's choice 8, which read the ruling as visible ASCII less `/`, `.` and `..`, is that spec's older text and owes a line saying so.
3. **An id that normalisation would change is refused, not normalised.** Taken: refused, so `session.id` is always the text the host passed. Normalising it is the other side, and can be added later.
4. **`write_guard` and `policies` arrive with specs 3 and 6.** Taken: neither is an argument in this cut, so no argument promises a guard or a review that is not built. The other side is both arguments now, refusing a non-default value until their specs land.
5. **The system authority and a carry.** Taken: by the shared-subject rule as written, a session of the system authority is never forked to another owner, and no session is forked to the system authority. Allowing either can be added later.
6. **An anonymous caller.** Taken, as in the first draft: an anonymous authority owns no session, and asking raises. The other side is one owner shared by every anonymous caller.
7. **A handle refuses pickling by its own `TypeError`.** Taken, so the message names what to send instead. The other side is whatever error pickling the kernel happens to raise.
8. **The id `.agents` is refused, as `.vfs` is.** Taken: refused, because a storage mounted at `/tmp` reads `/tmp/.agents` as its own `/.agents`, the root of its tools and skills, and a session's folder there would let its caller write a tool's or a skill's unit into that storage. Refusing is the side that can be widened later: an id refused today can be allowed without breaking an id in use, and an id allowed today cannot be refused without breaking one.

## One line

`fs.session(authority, id)` returns a handle that does no I/O, needs no closing, and carries an id that is one lawful path segment unique across the file system, and `owner_key` ties a session, a job and a log row to the authority that made it.
