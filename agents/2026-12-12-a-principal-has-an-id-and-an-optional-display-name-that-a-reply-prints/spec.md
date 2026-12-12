# A principal has an id and an optional display name, and a reply prints the name where there is one

A draft, written on 2026-12-12 from four rulings of that day. It is not written out, it is not reviewed, and nothing is built. The facts were read at `dev` `e1a5c77f`. It is listed in [the ten specs for 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) under "Found with no spec", so that it is written out before the release.

## The outcome wanted

A host builds a principal with an id and, when it has one, a display name. Where a reply of the command line or of a verb says who a principal is, it prints the display name, and the id when there is none. The id alone says who the principal is: it is what a grant names, what a record stores as the caller, and what is compared.

## The rulings

All of 2026-12-12.

1. Decided 2026-12-12: a principal has an id and an optional display name.
2. Decided 2026-12-12: where a reply names a principal, it prints the display name when there is one, and the id when there is none.
3. Decided 2026-12-12: a display name is never an identity. Two principals may hold the same one, and nothing compares it, keys a row by it or reads it for rights.
4. Decided 2026-12-12: a display name is compatible with a path and holds no space.

## What the code does today

- `Principal` holds `sub`, `kind` and `scopes`, and no name of any other sort (`src/vfs/authority.py:117-126`). `sub` is stored unchanged wherever a principal is named (`authority.py:120-121`).
- The owner key of an authority is computed from the `sub` values alone (`authority.py:496-517`).
- Three pages that describe designs not yet built already write `Principal("ada", name="Ada Lovelace")`: [Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md) at line 33, [Interrupt a Job and Ask a Person](../../documentation/how-to/interrupt-a-job-and-ask-a-person.md) at line 90, and [Rewind a Conversation and Put Its Files Back](../../documentation/how-to/rewind-a-conversation-and-put-its-files-back.md) at line 107. That name holds a space, which ruling 4 does not allow.
- [The overview of the job and session specs](../2026-11-22-the-specs-for-jobs-and-sessions/overview.md), ruling 8, has a denial and a cancel "name the principal that answered by its `name`, never by its id". No code carries a name to print.
- Part 2 of spec 2, on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, rules which `sub` values are admitted so that every engine stores one and every listing prints it on one line. It names a display name as out of its scope, with no spec.

## Choices this leaves

Each is asked before the spec is written out. None is taken here.

1. **The names of the two fields.** `id` in place of today's `sub`, or `sub` kept with `id` as a second spelling; and `name` or `display_name` for the other.
2. **The rule for a display name.** One segment of a vfs path with no white space, as a session id is checked (`src/vfs/session_ids.py:41-70`); or the rule part 2 of spec 2 sets for a `sub`.
3. **Whether a stored record keeps the display name.** A grant, a version, a row of the call log, of a history or of a session names its caller by id. A name kept beside it is the name at the time and may since have changed; a name not kept cannot be printed by a reader of the table.
4. **Where a display name comes from for a caller over MCP.** A claim of the token, or nothing.
5. **What a reply prints when two principals in it hold one display name.**
6. **Which of the ten specs carries it.** It changes a public name, which is spec 10's; spec 2's tables and spec 3's denial and cancel print a principal.

## Not checked

- Every place a reply prints a principal today was not listed.
- Nothing was run.

## One line

A principal gains an optional display name that a reply prints in place of its id, that is never an identity, and that holds nothing a path refuses and no space.
