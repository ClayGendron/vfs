# A served request is given a session made from its authority, and the model never chooses it

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is work found while [spec 4 of the ten specs](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md) was written, and it is outside that spec's ten parts. It rests on [part 2 of that spec](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md), which is not built.

## The outcome wanted

A client that reaches vfs over MCP gets the things a session gives a caller in process: a folder for cut output, a memory of what it was shown, and turns. The server makes the session from the request. The client's model passes no session id as a tool argument and cannot name another conversation's session.

How it is seen: two `cli` calls of one MCP transport session, the first of which prints more than its reply holds, and the second of which reads the saved file by the path the first reply named.

## Builds on

- **Part 2 of spec 4, specified and not built.** Relied on: its decision 2, `await fs.session(id, authority=authority)` makes or finds the session of the authority's subjects; its decision 5, a call for other people reaches another session. This spec is built after parts 2 to 4 of spec 4.
- **The served door, built.** Each request carries its own authority (`src/vfs/mcp/serve.py:640`), and the SDK serves a transport session only to the user that opened it: `_session_owner` binds it to the request's subjects and actor (`serve.py:561-569`).
- **The room's members, built.** A service that holds the scope to attest members passes them in `params._meta["dev.vfs/members"]` (`serve.py:96`, `:27-34`).

## What the code does today

Read at `63e83d8d`.

- A `cli` call at `/mcp` runs "with zero session handle and zero saved clipped-output file" (`src/vfs/mcp/line_tool.py:5-7`).
- The plan of spec 4 keeps two earlier rulings in force: a call over MCP uses no session, and the session of a call is chosen in code and never by the model. Its ruling 26 of 2026-12-13 adds that a server that speaks MCP makes the session itself from the request.

## The problem

The two rulings meet only if the server chooses the session. No part of spec 4 says which id the server uses, so a call over MCP stays without a session, and what spec 4 builds is out of reach of every client that is not in process.

## Decisions

### 1. The session's id is the MCP transport's session id, and its people are the request's authority

For a request that arrives in a transport session, the server calls `await fs.session(<the transport's session id>, authority=<the request's authority>)` and runs the tool through the handle. The owner id is worked out by part 2: the one subject, or the audience of the attested members.

Reason: the transport's session id is made by the server, is bound to the user that opened it, and is the only id of a conversation the server holds that the model did not write.

### 2. A request with no transport session uses no session

A stateless request, and a request over `stdio` with no session id, run as today: no handle, no folder, and the reply says that nothing was saved, as part 4 of spec 4 words it.

Reason: an id the server would have to invent for each request names a session of one call, which keeps nothing.

### 3. No tool argument names a session

No tool's schema gains a session id or a turn id. A turn over MCP is a decision of the spec that builds turns for a served client and is not made here.

Reason: the ruling in force. An id in a tool's arguments is written by the model.

## Tests

- `tests/mcp/test_serve_sessions.py::test_two_calls_of_one_transport_session_share_one_stored_session`: the listing by the system authority shows one row whose id is the transport's.
- `::test_a_second_user_with_the_same_transport_id_reaches_another_session`: the leak test. The owner id differs, and the first user's folder is not read.
- `::test_a_stateless_request_makes_no_session`: zero rows.
- `::test_no_tool_schema_names_a_session`: a walk over every declared tool's input schema.

## Scope

In: `src/vfs/mcp/serve.py`, `src/vfs/mcp/line_tool.py`, the tests above, and the serving pages.

Out: turns, rewind and fork for a served client; a session for a mounted remote vfs.

## Not checked

- Where the SDK exposes the transport's session id to a tool handler was not read.
- Whether a transport session outlives the process, and what a client that reconnects is given, was not read.
- Nothing was run.
- This spec has not been reviewed.

## One line

Over MCP the server makes the session from the transport's session id and the request's authority, and a request with neither uses none.
