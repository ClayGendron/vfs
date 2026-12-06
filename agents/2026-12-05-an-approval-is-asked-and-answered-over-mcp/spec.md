# A served call that needs approval asks its caller, and over MCP the caller is always an actor working for someone

A draft, written on 2026-12-05 from three rulings of that day. It is not reviewed, and nothing is built. The facts were read on `dev` at `64179203` and in the specs and the memo named below; nothing was run. It serves [roadmap story M3](../../context/standards/roadmap.md), whose criteria it changes. It is short on purpose: it states the rulings, the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed.

## The outcome wanted

A call made over MCP that a policy stops for approval returns at once to its caller with the question. The caller, which is the MCP client, gets the approval however it is built to, and makes the call again with the answer. vfs then carries the step out once and returns its result. Every change made over MCP is recorded as made by an actor working for the people the connection was made for, and never as made by those people themselves.

## The rulings

1. **Ruled on 2026-12-05: vfs is a kernel and not a central authority.** A step that needs approval tells its caller so, and the caller checks for approval before it continues. vfs does not establish that a person gave the answer. It serves no approval page, runs no sign-in of its own for an answer, and takes the caller's answer as the caller's system gives it. A system that needs more is built around vfs, on `fs.jobs` and `fs.resume`. The reason given with the ruling: vfs gives callers the means to govern every action, and the system around it decides how a person is put in the loop.
2. **Ruled on 2026-12-05: `Authority.of` means the subjects began the action, and `Authority.on_behalf_of` means an agent or something else began it for them. Over MCP every tool call is on behalf of.** The subject made the connection, and its agent, or the MCP client itself, begins the actions. `serve` therefore never builds `Authority.of` for a tool call: a token that names a person and no actor becomes that person as the subject and the MCP client as the actor. Over stdio the host's configured identity is the subject and the MCP client is the actor in the same way.
3. **Ruled on 2026-12-05: an answer that comes back through MCP's own exchange for the user's input is recorded as the subject's own, `Authority.of`.** It is the one thing over MCP that the subject began. No tool answers or resumes a job, since a tool is what the model calls; the answer travels only as the input the client returns with the call made again.
4. **Ruled on 2026-12-06: the actor of a call over MCP is the best signed name the request carries, and then a fixed one.** In order: the token's outer `act` claim, which the token edge reads today; failing that the token's `client_id`; failing that the fixed principal `service:mcp`, which is also what stdio is given unless the host names an actor. A host may pass a function that turns a `client_id` into a name a person can read, such as `service:claude-code`. Nothing a client reports about itself is ever the actor. The actor's kind is `service`, and no kind for an agent is added in 0.1.0. A study of that day, kept under `research/studies/` and cited as "F2", shows why: the `client_id` is the one authenticated name every token carries (F1, F20); the `act` claim means exactly this and almost no MCP client's token has one (F4, F5); the name a client sends as `clientInfo` is self-reported, and the protocol says it should not drive a security decision (F10); and every system read names the acting application by an identifier its own authority issued (F22 to F33). One fixed actor for every call, and a function the host must write with no default, were offered and not taken. Read from the ruling and to confirm: a token that names no person has the client as its subject, so the client is subject and actor both, which is a call the client began itself, and by ruling 7 of the write-up such a call is never interrupted; ruling 2's "never `Authority.of`" is read as speaking of a token that names a person.
5. **Ruled on 2026-12-06: the action log keeps the name and version a client reports about itself, as a label that is not verified.** It is one text column on a call's row, documented as self-reported, and it is never read for rights, for a policy or for the actor. The reason given: where a client registers itself anew on each connection its `client_id` is a random value (F36, F37), and the label is then the only readable sign of which product called. Keeping only what was verified was offered and not taken. The column is added to the action log's table by that spec.

These rule against the recommendation of [the research memo of 2026-12-05](research/2026-12-05-how-a-served-call-asks-a-person-and-not-its-agent-over-mcp.md), which took every approval on a page the host authenticates and counted no answer given on the agent's connection. The memo's facts about MCP, its SDKs and its clients stand and are used below. Its finding that vfs sees an agent's call and a person's answer as one authority followed from a plain token becoming `Authority.of`, which ruling 2 ends.

## Builds on

- **The job and who may answer it, specified and not built.** A job may be answered by any one subject of kind `user` of the authority that made the call, as itself or with a service as its actor, and the job's actor is refused when it is not one of those people ([the job spec](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), the ruling above its choices). Rulings 2 and 3 meet it: the call's actor is the MCP client, which is refused as an answerer, and the answer arrives as the subject itself.
- **The served front, specified and not built.** [The serve spec](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md) derives an authority for every request and lists `cli` alone at `/mcp`.
- **MCP's exchange for input, read in the memo.** In the 2026-07-28 revision a server answers a tool call with a result that says input is required, with its questions and an opaque state, and the client makes the same call again with the answers and the state (the memo, sections 1.2 and 1.4). Nothing is held open.

## What the code and the specs hold today

- A token with no `act` claim becomes an authority whose actor is its subject (`src/vfs/authority.py:319`). Ruling 2 changes what `serve` does with such a token.
- Roadmap M3's criteria 1 and 2 already describe the exchange of ruling 1: the stopped call returns `input_required` with a signed state, and the call made again with its input resumes the run (`context/standards/roadmap.md:890–891`). Criterion 3 exposes `answer` and `resume` as two tools (`:892`), which ruling 3 ends.
- The serve spec's decision 5 passes the token's authority through unchanged, and neither served spec says anything of an interrupt.

## Decisions

1. **A stopped call returns at once with the question and a sealed state that names its job.** The state is treated as the caller's to forge: it is sealed by the server, bound to the caller's owner key and to the call's name and arguments, and expires. The job is stored before anything is returned, and it waits its lifetime, seven days by default, whether or not the client ever answers.
2. **The call made again with an answer resumes the job once.** The served front unseals the state, and calls `fs.resume` with the answer and `Authority.of` the subject. The line is not run again from its start: the job's own replay carries it on.
3. **A client that cannot be asked gets a complete refusal that says the step needs approval.** The job still waits, and the host's own code may answer it through `fs.resume`.
4. **The documentation says plainly what is and is not shown.** vfs records who the call was for, which actor made it, and that an answer came back through the client. It does not show that a person saw the question; a client set to answer by itself is that system's design.

## Not checked

- How rights are judged for an authority whose actor is an MCP client. Read on 2026-12-06 and not run: the rights check in `src/vfs/storage/backends/database/rights.py` reads the subjects, and reads the actor only to see the system and to record who made a grant; `authority_from_token` (`src/vfs/authority.py:281`) takes the actor from the outer `act` claim and otherwise makes the subject its own actor, and it reads no `client_id`.
- What names the actor, and its kind: ruled on 2026-12-06, as ruling 4.
- How long a `client_id` may be and what it may hold as a principal's name: one client's is a web address of some fifty characters. Whether the token edge's rules for a storable name take it was not run.
- Which subject answered when the authority holds more than one of kind `user`.
- Whether the clients studied show a question carried this way and make the call again: the memo ran no exchange against any client or SDK.
- What the agent's client is shown while the question is open, and after how long it gives up; the memo read limits of five to ten minutes for a call, which bear on a dialog left open.
- Nothing was run.

## Choices to confirm

1. **The name of the actor of a call made over MCP.** Ruled on 2026-12-06, as ruling 4.
2. **A session on `cli`. Ruled on 2026-12-05: a call over MCP uses no session** ([the spec for clipped output](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), ruling 7), and the model never carries a session id (its ruling 9). A `cli` call over MCP therefore has no guard that carries from one call to the next, as this choice first said. The text first written here: MCP carries no identity for a conversation (the memo, section 1.8), so a session can only be an argument of the tool; the memo's section 4 lays out the options. Without one, a `cli` call over MCP has no guard that carries from one call to the next.
3. **A switch by which a host refuses answers that come through the client.** Not taken, and additive: a host that builds its own approval step may want the client's answer refused.

## One line

A served call that needs approval hands the question to its caller and takes the caller's answer, and over MCP every call is made by an actor working for the people the connection was made for, with only the returned answer recorded as their own.
