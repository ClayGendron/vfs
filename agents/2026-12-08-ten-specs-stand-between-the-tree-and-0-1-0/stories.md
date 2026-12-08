# What stands between `dev` and 0.1.0, story by story

Read against `context/standards/roadmap.md` (trued 2026-11-22), rulings 1 to 74 of 2026-12-05 and 2026-12-06 in `agents/2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md`, the fifteen rulings of 2026-11-21 and 2026-11-22 in `agents/2026-11-22-the-specs-for-jobs-and-sessions/overview.md`, the ranking of 2026-11-26, and the code on `dev` at `03f24e16`. The clone is shallow (51 commits), so merged pull requests were read from the GitHub REST list, 17 to 124. One record per story is in `stories.json`, plus five records (`N-*`) for work the rulings added that the roadmap has no story for.

State was read from the code: public signatures through `uv run python -c`, names with `rg` over `src/` and `crates/`, and two probe scripts run through `fs.cli`. No test was run. "Part" means some acceptance criteria are met in code and some are not.

Counts: 80 records (75 roadmap, 5 new). By state: 12 built, 30 part, 38 unbuilt. Still open and in 0.1.0 (not built, ruled in or unclear): 61, of which 44 are gate `b`, 15 gate `f` and 2 other. Rough remaining effort on the page's scale (S 1, M 3, L 7.5, XL 15 agent-days): about 220 agent-days for the roadmap's open stories and about 40 more for the five new ones, about 52 agent-weeks in series.

## 1. The three promise sentences and what must still land

**1. Governed data access over SQLite or Postgres; every read, search and write passes one gate; every tool call is gated at its entry; the threat model says where the gate is a wall.**
The file half is true today. The tool half and the wall need:
- I2 serve() identity per request — unbuilt.
- I3a rights at many catalogue paths — part (single-path `holds` only).
- I3b tools under the ladder, now at `contribute` — unbuilt.
- T1 the `/.vfs/bin` view — part (writes beneath `/.vfs` refused; no view).
- T3 host tools through `exec` — part (`exec` built; no `@tool`).
- I6 `serve()` refuses the system actor — part.
- K3 integrity (salvage and repair acts) — part.
- R8 `SECURITY.md` and `THREAT_MODEL.md` — unbuilt.
- N-rights-history, a history row per rights change (ruling 16) — unbuilt.

**2. Agents reach it as `ls`, `cat`, `grep`, pipes and loops, from Python, from bash, from a Python or JavaScript guest, or over MCP, with glob, grep, ranked search and traverse built in.**
Python sync and async are true. Bash is mostly true. Guests and MCP are not. It needs:
- F3 pipe and `cli` criteria (chunk counts, `Session.cli` cwd) — part.
- F4 `move`/`copy(replace=)`, `trav` — part.
- F7 the language (Oils rate) — part.
- F8 the shell's follow-ups before the freeze — part (standing table, known failures, binary boundary, act-as-bash open).
- N-builtin-manuals — unbuilt.
- T5a the Python guest — unbuilt, now on wasiverse.
- T5b the JavaScript guest — unbuilt, in-or-out unclear.
- M1 the MCP adapter and `serve()` — unbuilt (wire adapter is open pull request 125).
- M2 `vfs serve` — unbuilt.
- E1, E2, E3, E5 search defaults and truth — unbuilt; E4 — part.

**3. Every body change versioned, every delete reversible; a session guards the write; a call can stop for a human with a preview and resume where it stopped; one permission structure for files and tools; every call a row.**
Deletes are reversible (the deletes chain landed). Writes take preconditions. Everything else is open:
- K8 `versions(path)` and `read(version=)` — unbuilt.
- K10 the session's read memory (`write_guard`) — part (handle only).
- N-sessions-stored-turns-rewind — part (handle only).
- H0 the action log — unbuilt.
- H1 the interrupt rule — part (decided in specs; no kind in code).
- H2 the preview — unbuilt; now the job spec's preview.
- H3 policy, interrupt and resume — unbuilt.
- H4 the durable line — unbuilt.
- H5 interrupts for tools, guests and MCP — unbuilt.
- I3b and T3 for "a file and a tool alike" — see sentence 1.

## 2. Every story still open and still in 0.1.0

| Id | Promise | State | Size | Main thing it waits on |
|---|---|---|---|---|
| K3 | A changed body is an integrity error, never success | part | M | Salvage read (D59) and system repair (D58) specs built |
| K5 | A resent keyed call gets the first answer | part | M | The pinned replay-table spec |
| K7 (f) | Batches all-or-nothing; engine code on failures | part | M | Ruling on whether crash injection and derived verbs stay |
| K8 (f) | List and read back any version | unbuilt | L | Its two specs reviewed; ranking pulls it to must |
| K9 | One frozen list of public names | part | M | Ruling on `entry_id`; OpGroup and protocol-family specs |
| K10 | Session refuses a write over a moved file | part | L | Session row spec (held "Not yet") and read-memory spec rewritten to ruling 3 |
| H0 | Every call a row in a documented table | unbuilt | L | Action-log spec review; seven choices unruled; cost probe on the 37-column table |
| H1 | One written interrupt rule | part | S | Job and line-replay specs reviewed |
| H2 | A preview before a mutation | unbuilt | M | Ruling: job-spec preview only, or `plan=` on verbs too |
| H3 | A policy allows, denies or asks | unbuilt | L | Policy spec choice 19, then the judgement and step-class specs |
| H4 | A stopped line resumes, nothing twice | unbuilt | XL | H3, the job spec and the line-replay spec rewritten to rulings 4, 6-9, 12 |
| H5 | Tools, guests and MCP can ask | unbuilt | L | T3, T4, T5a; guest and elicitation halves have no spec |
| H6 (f) | A hung mount costs a bounded wait | part | M | Ruling: per-mount timeout or per-call deadline |
| I2 | Each served request runs as its caller | unbuilt | L | The serve spec rewritten to rulings 27, 29, 30, 35, 42, 45 |
| I3a | Rights at many tool paths in one statement | part | S | T1 and T3 |
| I3b | A tool is a path a grant can name | unbuilt | S | T3 (folded into the host-tool spec) |
| I4 (f) | Mounted servers called with the caller's credential | unbuilt | L | T4 |
| I6 | System default never silent; serve refuses system | part | S | I2 |
| D1 | README states the engine matrix, tested | unbuilt | S | Nothing |
| D2 | Schema mismatch has direction and a migration registry | unbuilt | M | D19 ruling; a spec |
| D4 | Every verb has a 10k statement pin | unbuilt | M | A spec |
| D6 (f) | Postgres leg green from the published wheel | unbuilt | S | A published beta |
| D7 (f) | Dropped connection retried once; engine how-tos | part | S | Nothing |
| E1 | One default local embedder, documented | unbuilt | S | D20 ruling |
| E2 | rebuild converges on a slow provider | unbuilt | M | A spec |
| E3 | Provider by name string | unbuilt | S | E1 |
| E4 | Same top ten on every engine | part | S | Nothing |
| E5 | No statistics leak; honest staleness trait | unbuilt | S | Nothing |
| E6 (f) | search reference and how-to | unbuilt | S | E1-E3 |
| F3 | Bounded pipes, Session.cli state | part | M | Session turns spec for cwd and history |
| F4 | GNU forms, `replace=`, `trav` | part | L | The `replace=` spec (deletes chain is on `dev`) |
| F5 (f) | README prints the shell's pass rates | part | S | Oils run |
| F6 (f) | xargs and find -exec | part | M | Its spec; jq question (ruling 73) |
| F7 | The language, with an Oils rate | part | S | Oils run |
| F8 | Standing table, known failures, binary wire, act as bash | part | XL | Act-as-bash spec written out and reviewed (group 6) |
| T1 | `/.vfs/bin` serves what `exec` runs | part | L | Views spec rewritten to rulings 53 and 60 |
| T3 | A registered function is a tool with a manual | part | L | Host-tool spec rewritten to rulings 61-70 and reviewed |
| T4 | An MCP server is a directory of tools | unbuilt | XL | Three spikes; T3; I4 |
| T5a | Python guest as the caller | unbuilt | L | wasiverse (ruling 73), built outside the repository |
| T5b | JavaScript guest as the caller | unbuilt | M | Ruling: D23 keeps it, the ranking moves it out |
| T6 | Stored WebAssembly programs and awk | unbuilt | XL | Ruling 73's split of builtins and wasiverse programs |
| M1 | Any MCP client connects; verbs plus `cli` | unbuilt | L | Pull request 125; serve spec; cli-tool spec |
| M2 | One command starts a server | unbuilt | M | M1; D24 |
| M3 (f) | Approval over MCP asked of the caller | unbuilt | M | H3, H4, M1 |
| X3 (f) | Notebook, pipeline and approval how-tos | part | M | H3 for the approval page |
| X4 (f) | Reference pages complete | part | S | D2 |
| X5 (f) | Install page and setup recipe | part | S | Nothing |
| X6 | Examples run in CI | part | S | Nothing |
| X7 | No secret in any log record | part | S | Nothing |
| R2 | Publish matrix proven green | part | S | A dispatch with the wasm32 target |
| R4 (f) | Legs from the published wheel | unbuilt | S | A published beta |
| R5 | Dated freeze, versioning page | unbuilt | S | Every `b` story |
| R6 | Root and standards describe the tree | part | S | Nothing (docs/ and mkdocs.yml still tracked) |
| R7 | AGENTS.md names three audiences | part | S | Nothing |
| R8 | SECURITY.md and THREAT_MODEL.md | unbuilt | S | Nothing |
| R9 (f) | One benchmark memo from the wheel | unbuilt | S | A published beta |
| N-rights-history | Rights changes leave history | unbuilt | M | Choice 13 (unstorable names), fresh review |
| N-tmp-and-clipped-output | Cut output saved under `/tmp/<session>` | unbuilt | M | Session row spec; marker wording; grant cost |
| N-sessions-stored-turns-rewind | Stored sessions, turns, fork, rewind | part | XL | Session row spec "Not yet"; four specs rewritten to rulings 3, 10, 11 |
| N-builtin-manuals | `help`, `--help`, `type` describe builtins | unbuilt | M | Nothing |
| N-wasiverse | One outside harness runs programs and guests | unbuilt | XL | A project outside this repository |

Built and not listed: K1, K2, K4, K6, L0, I1, D3, F1, F2, X1, X2, R1. K2, K6 and F2 have small follow-ups (S).

## 3. What the rulings moved, dropped or added

Moved out or dropped:
- T2, the `/.vfs/run` record: retired by ruling 60. Only the claim before a call to a connected MCP server stays (ruling 56). Cut output is a normal file instead (ruling 37).
- H0's read side `fs.calls`: dropped by ruling 19; the log is read with plain SQL.
- H0 as the resume ledger: dropped by ruling 13 and overview ruling 24; a stopped call resumes from the job and line-replay records.
- H3's `fs.answer`: dropped by overview ruling 6; `resume` is the only answering call.
- M3 criterion 3, `answer` and `resume` as MCP tools: dropped by ruling 36.
- K10's `strict=` and the 4,096-entry `SESSION_STAMPS`: replaced by `write_guard` (ruling 3). D51's stamp table inside `serve()`: answered no by rulings 42 and 45.
- K9 criterion 1, retiring `run`: reversed by rulings 49 and 50; `run` is `exec`.
- T3's LangChain `BaseTool` by shape: out of 0.1.0 by ruling 68.
- Mounting a served vfs at a path of another: after 0.1.0 (ruling 31).
- A policy that names other approvers: after 0.1.0 (ruling 8).
- `exec` and `set_posture` take no request key in 0.1.0 (rulings 1 and 56).
- The ranking (not ruled) also proposes moving T5b, attested provenance (D14), K7's crash injection and derived verbs, and the conformance battery split out of the freeze. None of these is ruled.
- R3 (cut an alpha) and D5 (MariaDB) stay out by D1 and the drop of 2026-11-20.

Reshaped:
- The action log (H0): every row written behind, reads included, kept a year, with argument text, line text and 8,192-character stream heads, three tables, a client label column, and losses recorded (rulings 2, 13 to 26, 33, 72).
- Interrupts (H1, H3, H4): no memory snapshot (overview ruling 2), so the D60 lean "memory" is not taken; a line is saved as inputs plus a journal of replies. One waiting interrupt per job (overview ruling 4). The call's user subjects answer, or system; no rung is asked (rulings 6 and 9). A call naming no person fails (ruling 7). A job lapses after 7 days (ruling 4).
- Tools (T1, T3, I3b): one verb `exec` runs four kinds of thing; calling a tool needs `contribute`; `/.vfs/bin` holds only what `exec` runs; builtins are not files; a tool gets `ToolContext` or `AsyncToolContext`; plain `def` tools run in a thread (rulings 47 to 70).
- Serving (I2, M1): two tool lists, `/mcp` (cli) and `/mcp/verbs`; 401 without credentials unless `allow_anonymous=True`; every call on behalf of; the actor from `act`, then `client_id`, then `service:mcp`; never a session over MCP (rulings 27 to 30, 35, 42, 44, 45, 71).
- Guests (T5a, T6): wasiverse is a core dependency in place of wasi-python (ruling 73).

Added, with no roadmap story:
- A history row for every rights change, in the change's transaction (ruling 16).
- `/tmp` as a special directory, one folder per session with a `read_write` grant, `session.temp_path`, and cut output saved there (rulings 37 to 41, 43).
- Sessions stored under a vfs-wide unique id, with turns, `fork(id, authority=)` and an all-or-nothing rewind (rulings 10, 11, 40, 41; overview rulings 10 to 14). The ranking had already taken all five session specs into 0.1.0.
- `jq` built into the shell (ruling 54), held until the split between builtins and wasiverse programs is ruled (ruling 73).
- Manuals for builtins (`help`, `--help`), which ruling 53 rests on.
- A stored executable bit and `chmod` (D66), already built (#117).

## 4. Owner decisions still open that block a story

- D2: is final the held-beta bar alone, or the bar plus every `f` story? Blocks the final gate.
- D12: exit code of a stopped shell stage. Blocks H4 and H5.
- D14: attested provenance in 0.1.0 or later. Blocks I1's last part.
- D15: what "open" means for `serve()`'s refusal. Blocks I2.
- D16: per-principal credentials for a mounted server. Blocks I4.
- D19: schema lifecycle shape and the corruption kind. Blocks D2.
- D20: default local embedder. Blocks E1, E3, E6.
- D24: ship `vfs serve` and `python -m vfs.mcp`. Blocks M2.
- D36: creation attribution on the v1 row. Blocks K8.
- D37 and H2: is the job's preview the whole of H2, or do verbs also take `plan=`? Blocks H2.
- D65: does vfs ship an `ask_user` tool. Blocks T3's guide.
- T5b in or out: D23 says in, the ranking says after 0.1.0.
- `entry_id` public or not: K9 says on `stat`, three specs say no row carries it. Blocks K9.
- Per-mount `timeout=` or per-call `deadline=`. Blocks H6.
- K7: do crash injection and derived verbs stay in 0.1.0.
- Ruling 73's split: which programs are shell builtins and which come from wasiverse. Holds `jq`, F6, T5a, T6.
- Policy spec choice 19: what the caller is answered when a rights proof refuses. Blocks H3.
- Rights-history choice 13 and review M2: a principal name that cannot be stored on Postgres.
- Action-log choices 5, 7, 8, 11, 15, 16, 18 (taken, not ruled) and 20 to 23 (three loss windows; tool arguments kept whole).
- Session row spec: held at "Not yet" after its third review (one High, one Medium).
- Clipped output: the marker's words for a line that saves nothing; per-session grants at 2,000 to 5,000 rights changes a day against the "few a day" `AGENTS.md` assumes; destroying a session folder before its id is reused.
- `exec` spec leftovers: whether the run record's status document is kept; what a reply says when its blocks are cut and there is no session folder.
- Groups 4 to 7 of the write-up (serving, tools and guests, shell hardening, locks moves and history): their specs' choices were never put to the owner.
- F8 item 6: the roadmap gates act-as-bash before the freeze; the ranking says it need not hold the freeze.

## 5. Contradictions between the roadmap, the rulings and the code

- The roadmap leans D60 to "memory". Overview ruling 2 says nothing saved is a memory snapshot. The line-replay spec takes a third road, a journal of replies.
- H3 and D44 have `fs.answer` per ask. Overview ruling 6 says `resume` is the only answering call.
- H4 and D40 surface two parallel asks in one stop. Overview ruling 4 allows one waiting interrupt per job.
- H0 makes the log the checkpointer, with synchronous effect rows, `fs.calls` and 30 days. Rulings 13, 15 and 19 make it write-behind analytics, kept a year, read with SQL. The ranking's choice 6 also says 30 days.
- D45 and D62 give answering to rung holders. Ruling 6 gives it to the call's user subjects, with no rung.
- K9 says retire `run` and `ALL_OPS` has 24 or 25 members. The code has `exec` and 26 ops (`chmod`, `destroy` and `exec` are new).
- K9 criterion 3 puts `entry_id` on `stat` and `ls`. `EntryRow` has no `entry_id` (the vid is the identity), and a spec says no row reports it. Not ruled.
- K10 has `strict=` and `SESSION_STAMPS`. Ruling 3 has `write_guard=True` on every session.
- I2 criterion 3 serves anonymous over HTTP. Ruling 27 answers 401 unless `allow_anonymous=True`.
- I3b says `read` admits a tool's call. Ruling 52 says `contribute`.
- D64 puts shipped programs and tools in one `/.vfs/bin`. Ruling 53 keeps only `exec` targets there; `type grep` says "shell builtin" in code.
- D34 and T6 keep `jq` out of 0.1.0. Ruling 54 puts it in, and ruling 73 holds that.
- T5a names wasi-python. Ruling 73 names wasiverse.
- Overview ruling 3 says tools are `async` only. Ruling 62 accepts a plain `def`.
- T2 rows for `/.vfs/run` vs ruling 60, which retires it.
- §1.3 says "no mode bits". The code stores an executable bit and `chmod` sets it (#117).
- H6 gives a call `deadline=`. The reviewed multi-mount spec gives a mount `timeout=`.
- X7 and H0 say no body is ever logged. Ruling 33 keeps the head of a line's output, file text included.
- The roadmap's counts are stale: schema format 28 (code: 32), 25 verbs (26), "sweep" in H0 and T1 criteria (`destroy` since 2026-12-03), and its K5 row is partly updated to 2026-12-06 while its §2 gate line is not.
- `AGENTS.md` still names two audiences; the roadmap names three (R7).
- The README's Status section cites 4,564 tests; PR 108 reports 9,619.

## One line

Twelve of 75 roadmap stories are built; 56 of them and 5 new items remain for 0.1.0, 44 of the 61 gate `b`; the heaviest are interrupts and jobs, sessions, the action log, tools through `exec`, the MCP front and the shell's follow-ups; and the roadmap page contradicts about twenty rulings, so it needs truing before it can drive ten specs.
