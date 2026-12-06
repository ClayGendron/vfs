# The hard outstanding specs after the rulings of 2026-12-05: what is ruled, and the work each group still needs

Written on 2026-12-05 against `dev` at `64179203`, on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs`. It is a map of work, not a spec: it says which of the hard outstanding specs were walked through and ruled on that day, where each ruling is recorded, and what each group of specs still needs before it can be built. The branch holds this page, the rulings written into the specs and guides that own them, and the drafted action-log spec. It changes no file under `src/`, `tests/` or `crates/`. No pull request is open for it.

## Picking this up

- Read where `main`, `dev` and this branch stand, and merge `origin/dev` first if `dev` has moved. At the push the branch was 0 commits behind `dev`.
- The branch changes `documentation/`, so `scripts/docs.sh check`, or the pull request's `Docs site` workflow, is its gate before it reaches `dev`. It was not run. `tests/lint` passed on every commit.
- A spec is ready to build when three things are done: the rulings that touch it are written through its decisions and tests, its citations are trued against `dev` as it stands, and a fresh reader's spec review ends "Fit to build" (`.claude/skills/spec_review/SKILL.md`). None of the specs named below has had that review since the rulings.
- A ruling is recorded where its spec lists the choice, as a paragraph that begins "Ruled on 2026-12-05". Each such paragraph names the decisions and tests that owe a rewrite and says it wins where they differ until then.

## Where the ranked backlog stands

The ranking is `agents/2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md`, drawn against `dev` at `1a5c247f`, and its states are stale. Read from the subjects of the commits `dev` has gained since, and not checked item by item:

- On `dev` in full: ranks 1 to 5, 9 to 11, 14, 15, 20 to 22, 32, 40 to 42, 44, 45, 75 to 77, 98 to 100, 108 and 109.
- On `dev` in part: rank 7 (the subtree range is on `dev`; the vector index is pull request 84), rank 8 (the relabel fix is built; the lock itself is not, and its spec review stands at "not yet"), rank 33 (landing 1 of 3), rank 34 (landing 1 of 2), rank 35 (landing 1; the rest is `agents/2026-12-04-the-shell-runs-the-rest-of-the-program-table/`), rank 59 (landing 1 of 3) and rank 96 (`edit` and `tree`).
- Open and ready, each reviewed "Lands" and green on its head: pull request 64 (rank 6), pull request 84 (the vector index on every supported Postgres version) and pull request 109 (a cost test that counted while a background statistics pass ran).
- Rank 110 was decided against: pull request 103 was closed on decision D, and its spec on `dev`, `agents/2026-11-21-the-sync-session-twin-imports-nothing-above-it/spec.md`, still reads as work to do.

About eighty ranked items remain. Most are small or medium. The difficulty sits in the seven groups below.

## The rulings of 2026-12-05

| # | Ruling | Recorded in |
|---|---|---|
| 1 | Eleven verbs are keyed, and `set_posture` takes no request key in 0.1.0. | The three replay specs, under "The twelfth verb" |
| 2 | The action log is one row for every verb call, reads included, on by default, kept 30 days, in a documented table. | The action-log spec, decision 1 |
| 3 | Only a session is guarded, by one argument, `write_guard`, `True` for both refusals or `False` for neither. Every session defaults to `True`, the system authority's included. A bare `fs.cli` line is not guarded. `strict=` is gone, and so is the setting that kept one refusal. | The read-memory spec, above its choices |
| 4 | A waiting job lapses after 7 days by default. | The job spec, decision 36 |
| 5 | The name `fs.session` is kept, and the naming page gains the one exception. | The session spec, choice 1 |
| 6 | An approval belongs to the people the call was made for: any one subject of kind `user` of the authority that made the call answers, as itself or through a service, and the first answer decides. The job's actor never answers when it is not one of those people. Nobody outside the call answers, whatever is held on the paths. No rung is asked of the answerer. | The job spec, above its choices |
| 7 | A call whose authority names no person is never interrupted: its step fails, and no job is stored. | The same paragraph |
| 8 | A policy that names other approvers is left for after 0.1.0. | The same paragraph |
| 9 | The system authority may answer any job, an approval included, and its answer is recorded as the system's. | The same paragraph |
| 10 | A rewind that puts files back is all or nothing. A rollback that passed its plan and then failed partway stops, reports, and undoes nothing it had put back. | The rewind spec, choice 1 |
| 11 | A session is carried over when its set of people changes, by `session.fork(id, authority=new)`, and the two owners share at least one subject. | The session spec, choice 3, and the turns spec, above its choices |
| 12 | A cancelled line returns the output it had printed before its stop, by a walk of its journal; a walk that cannot replay does not stop the cancel. | The line-replay spec, choice 5 |
| 13 | The action log writes every row behind, a change's as a read's. It is a record for analytics that may lose rows; nothing resumes from it; a record that must be certain is written by the mount with its change. | The action-log spec, decision 3 and choice 1 |
| 14 | A row the action log loses is recorded where a reader of its table can see it. The form is not decided. | The action-log spec, decision 16 and choice 6 |
| 15 | The action log's rows are kept a year by default, against ruling 2's 30 days. A host sets `log_lifetime` for less or more. | The action-log spec, decisions 1 and 19 |
| 16 | The history of rights changes is kept by the mount, in the transaction of the change, and it is built for 0.1.0. | `agents/2026-12-05-a-rights-change-leaves-a-history-row-in-its-own-transaction/spec.md`, decision 1 and choice 1 |
| 17 | A row of the action log holds the arguments of its call, a shell line's text under a generous bound, and the message of its error, so that the log serves tracing as well as counting. A grant's row holds its principal and level. | The action-log spec, choices 3 and 4, against its decision 12 |
| 18 | `add_mount`, `remove_mount` and `update_mount` each leave a row in the action log. | The action-log spec, choice 12 |
| 19 | The action log is read with plain SQL from a documented table, and no `fs.calls` is made. | The action-log spec, choice 2 and decision 20 |
| 20 | A body is never copied into the action log: a write's or an edit's content is named by its size, and the row names the version the call left. | The action-log spec, decision 12 |
| 21 | A host may keep the action log and leave the text out, by `log_text=False`. | The action-log spec, decision 17 |
| 22 | Every text value of a row is cut at 8,192 characters, on a measurement of recorded shell lines; a line's row also holds the first 8,192 characters of each stream it printed. | The action-log spec, decision 12, and `probes/output.md` |
| 23 | The record of a loss is a row for each writer and a row for each episode of loss, with no column on `vfs_calls`, as the study recommends; many kernels write one table. | The action-log spec, decision 16, and its `research/` memo |
| 24 | The log's tables are named `vfs_calls`, `vfs_call_writers` and `vfs_call_losses`. | The action-log spec, choices 9 and 14 |
| 25 | A raised call's row holds the exception's class name and none of its text. | The action-log spec, decision 9 and choice 19 |
| 26 | The subjects are JSON text in one column; a call that changed one entry names its version on its own row; a shell line's text has a column of its own. | The action-log spec, choices 10, 13 and 17 |
| 27 | Over HTTP a request with no credentials is refused with a 401, unless the host passes `allow_anonymous=True`. | The serve spec, decision 5 |
| 28 | The `cli` tool's starting directory is `cwd`, as the Python method's is. | The cli-tool spec, decision 1 |

| 29 | A served vfs has two tool lists at two addresses: `cli` alone at `/mcp` for an agent, and the verbs and never `cli` at `/mcp/verbs` for a vfs that mounts it. | The serve spec, decision 6 |
| 30 | No argument is added to say which list stdio serves: `tools="cli"`, `tools="verbs"` or a collection of names. Requests with no token are let in by `allow_anonymous`. | The serve spec, decisions 5 and 6 |
| 31 | Mounting a served vfs at a path of another is built after 0.1.0. | Its own spec, choice 1 |
| 32 | A shell line writes no claim before it runs: its run record is written once, after the line ends. A call to a connected MCP server keeps its claim. | The run-record spec, decision 3 |
| 33 | The log keeps the head of what a line printed, file text included, and says so: the copy outlives `destroy` of the file, is read by whoever may read the log, and `log_text=False` is the switch against it. | The action-log spec, decision 12 and choice 24 |

| 34 | vfs is a kernel and not a central authority: a step that needs approval asks its caller, and the caller's answer is taken. vfs serves no approval page and does not establish that a person answered. | The spec for an approval over MCP, ruling 1 |
| 35 | `Authority.of` means the subjects began the action; `Authority.on_behalf_of` means an agent or something else began it. Over MCP every tool call is on behalf of, and `serve` never builds `Authority.of` for one. | The same spec, ruling 2; the serve spec, decision 5 |
| 36 | An answer that comes back through MCP's exchange for the user's input is recorded as the subject's own. No tool answers or resumes a job. | The same spec, ruling 3 |
| 37 | Output a shell line prints beyond what its reply holds is saved as a normal file. This takes the side the run-record spec's choice 1 did not: ordinary entries, and a file only where output was cut. Where the file lives is rulings 38 to 40. | The spec for clipped output, `agents/2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md`, ruling 1 |
| 38 | `/tmp` is a special directory, as `/.vfs` is: it exists in every vfs, and the kernel sets the rights and postures at it, which no caller can change. | The same spec, ruling 2 |
| 39 | Each session has a folder of its own, `/tmp/<session id>`. The authority the session was made for holds `read_write` there by a grant on that folder, and `session.temp_path` names it. One grant per caller with its sessions beneath was ruled against. | The same spec, rulings 3 and 4 |
| 40 | A session id is unique across the whole vfs, and a session is tied to the authority it was made for. This reverses the session spec's name of owner and id together. | The same spec, ruling 5; the session spec's opening note |
| 41 | A session id may hold anything a vfs path allows. | The same spec, ruling 6 |
| 42 | A call over MCP uses no session. First ruled the other way that day, as a session by default, and ruled again once the protocol was read: MCP names no conversation and says a connection or a process is not one. | The same spec, ruling 7; the approvals spec, choice 2 |
| 43 | How long a temporary file lives is decided later; for now they are normal files. | The same spec, ruling 8 |
| 44 | The session of a served call is chosen in code, and never by the model: `cli` takes no session argument and no result asks the model to carry an id. | The same spec, ruling 9 |
| 45 | Never a session over MCP: `serve` takes no rule that names one, and a host that wants sessions calls `fs.session` in its own server code. | The same spec, ruling 7 and choice 9 |
| 46 | A line with no session saves no clipped output, which is every line over MCP. Its marker says to narrow the command or redirect it. The clients that speak MCP save an oversized result on their own side. | The same spec, decision 6 and choice 10 |

Where the work paused on 2026-12-05. Two branches were still being written when the session paused, each answering a review that said "Not yet": `the-action-log-spec-answers-its-review` and `the-rights-history-spec-answers-its-review`. Each is merged into this branch when it lands, and each spec then owes a fresh review. Open for a ruling: what a rights change answers when a caller's name cannot be stored on Postgres (the rights-history review, M2); whether a registered tool's arguments are kept whole in the log (the action-log review, H4); the name of the actor of a call made over MCP, and a session on `cli` (the spec for an approval over MCP, choices 1 and 2). Not walked through: groups 5 to 7. Landed after the pause: the action-log spec's answer to its review is merged, and no worktree is left. Its table is now 37 columns, with `entry_id` added so that a call's row joins to exactly the version it wrote. Its choices 20 to 23 are not taken and want a ruling: three cases in which a window can still read complete when calls were lost (a writer that never lands a flush; a call made after the writer's last write; a host clock stepped backwards), and a registered tool's arguments kept whole. Its new probe puts the buffer's worst case at 171 MiB for one caller in plain text and at 1,709 MiB when every waiting row is a different caller of 64 long subjects and the text holds a character past U+FFFF: the subjects are not shed with the text, and that case is made, not observed. The rewritten loss mechanism was reasoned from the code and nothing of it was run. Both specs owe a fresh review. Also landed: the rights-history spec's answer to its review is merged; its choice 13 holds the four options for a name that cannot be stored, and leans to refusing such a name where an authority is built. Found by its probe and owned by no spec unless that option is ruled: on SQLite today a subject whose name holds an unpaired surrogate raises `UnicodeEncodeError` out of the verb, where a classified result is owed (the rights-history spec, decision 15). The spec cut from it now keeps a table of its own, `vfs_trash_history`, which is a larger design than the column it began with and is not ruled.

Held, and not ruled: the verb `run`, its name and its place, wants a session of its own (the wire-adapter spec, choice 2). Held on the same footing: the design of the run record (`vfs_kernel_runs`, `vfs_kernel_run_pages`, `vfs_kernel_run_owners`) wants a session of its own, and its spec is built by nobody until then. The questions that session starts from: whether a record is written for every shell line or only for a line whose output was cut, now that the action log holds each line's text and the first 8,192 characters of its output; whether `log_text=False` reaches it; what the per-stage status file is for when the output was not cut; whether a cut output is better stored at all than run again; and whether a line may return before its record commits, since `LineResult.call_id` is set only after the write and so, on SQLite behind a batch, a line that only reads runs at once and then waits about 21 seconds to return (the store's four tries of five seconds, read and not measured; the spec's choice 8). Ruling 32 stands whatever that session decides. That session began on 2026-12-05 with ruling 37, which answers the first and fourth of those questions: a file is saved only for a line whose output was cut, and it is a normal file. Two places were weighed: a pre-defined path that acts as a temporary directory seen only by its session, and a place the host decides. The memo of that day reads how nine agent tools and ten operating systems and databases place temporary space, and finds the two are one design there: a fixed name the program uses, resolved to a place the operator chose, scoped by an identity the system already tracks. Rulings 38 to 43 followed, and a short spec holds them with the decisions taken to carry them. Three things that spec shows and leaves for a ruling or a design: what the marker of a line that saves nothing says in words, now that rulings 45 and 46 give every line over MCP no session and no saved file; that a grant for each session is 2,000 to 5,000 rights changes a day at the reference deployment, where `AGENTS.md` assumes a few, and that a caller's compiled rights grow with each folder until its session is removed; and that a session's folder must be destroyed, never only deleted, before its id is free, or a later session with the same id could restore the old files from the trash. The session spec, the run-record spec and the `cli` tool's spec each open with a note of what the rulings change and are not rewritten. Found and not done: no spec makes a storage out of a served vfs, which is the use the verbs list is for; it is drafted as `agents/2026-12-05-a-served-vfs-is-mounted-at-a-path-of-another-and-its-files-appear-there/spec.md`.

The overview, `agents/2026-11-22-the-specs-for-jobs-and-sessions/overview.md`, lists them after its fifteen earlier rulings. The two guides under `documentation/how-to/` and the two pages under `documentation/reference/planned-api/` were changed to say what rulings 3 to 9, 11 and 12 say.

## Group 1: jobs and sessions

Seven specs, none reviewed, written against a branch of 2026-11-22. Their two foundations, the kernel store and the vid, are on `dev`. Build order: the policy spec, the job spec, the line-replay spec on one line; the session spec, the read-memory spec, the turns spec, the rewind spec on the other.

| Spec, under `agents/` | What the rulings leave to rewrite |
|---|---|
| `2026-11-22-a-policy-judges-each-step` | Ruling 7 where a policy interrupts a call that names no person. Its choices 9 and 10 name spec 7 and spec 8 and are re-read after those are rewritten. |
| `2026-11-22-a-job-is-interrupted-and-resumed` | Rulings 4 and 6 to 9: decisions 7, 17, 18, 26, 30 and 31, the tools half of decision 17, the tests that name the rung, and choices 1, 2, 9 and 13. A listing for a person is read by subject, which needs an index or a table of a job's subjects. |
| `2026-11-22-an-interrupted-line-replays-its-replies` | Ruling 12: decisions 17 and 22, and `test_a_cancel_ends_the_job_and_walks_nothing`. Spec 7's decision 29 is amended with it. Every mention of a strict bare line follows ruling 3. |
| `2026-11-22-a-session-is-stored-named-and-forked` | Rulings 3, 5 and 11: the signature of `fs.session`, the rule for a changed subject set, and every `strict`. |
| `2026-11-22-the-session-remembers-what-it-read` | Ruling 3: decisions 9, 16, 17 and 18, the tests that name `strict` or a bare line's refusal, and choices 5 and 7. A bare line now runs through the plain router and keeps no table of stamps, which removes work from the spec. |
| `2026-11-22-a-session-works-in-turns-and-rewinds-or-forks-at-one` | Ruling 11: `fork` takes `authority=`, with the shared-subject rule and the tests of lineage. |
| `2026-11-22-a-rewind-puts-a-sessions-files-back` | Ruling 10: decision 10 and its verdict table, and the tests of a rollback that leaves an entry. |

Also owed: the guide `documentation/how-to/rewind-a-conversation-and-put-its-files-back.md` still shows one file left and two put back, against ruling 10; both jobs guides were edited by hand and want one read from top to bottom for an example that no longer matches its text; and `documentation/maintainers/how-we-name.md` takes the exception of ruling 5 when the session spec is built.

The other choices these seven specs list for the owner, about sixty, were read and none was found to need a ruling: the side each spec takes stands.

## Group 2: safe retries

`2026-11-25-request-key-is-an-argument-of-every-keyed-verb-at-the-router`, `2026-11-25-a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back` and `2026-11-25-every-mutating-verb-sent-twice-answers-as-a-pinned-replay-table-says`. Ruling 1 closes the one choice they left open. The first step of the chain, a commit that answers in doubt, is on `dev`. Left: each trued against `dev` (they were checked against `27f3d24d`) and reviewed. Their other choices to confirm were not put to the owner; each has a side taken.

## Group 3: the action log

Drafted on 2026-12-05 as `agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md`, with its probes beside it. It is not reviewed. Three things stand before a review.

- **Seven choices stand on the side the spec took and are not ruled**: 5, 7, 8, 11, 15, 16 and 18. Each is internal or can be added to later. The other twelve are ruled (rulings 13, 14 and 17 to 26). The spec's decisions are rewritten to rulings 13 to 23, and it lists seven new choices (13 to 19) that the rewrite took a side on. Its SQLite probes ran on the first draft's 26 columns with no text; the table is now 36 columns and most of its bytes are text, so its cost figures want a new probe before a review. The run-record spec carries a second paragraph: its decisions 4, 5 and 7 said a line's text and streams stay out of the log's table, and ruling 22 puts them in.
- **Ruling 13 is written into four of the five documents it contradicted**: the run-record spec (choice 4, against its decisions 2 and 3), the spec for a connected MCP server (choice 3, against its decision 11), the overview (its line on a change's records, and rulings 24 and 25), and the kernel-store spec (`spec.md:174`). The run-record spec and the connected-server spec each owe a rewrite of the decisions their paragraph names: each writes its own claim and completion in the kernel store, keyed by the log's call id. Roadmap story H0, with decisions D52 and D53, is not changed; the action-log spec lists what it reverses there, and the roadmap's state line is its build's to change.
- **Found while drafting, and owing specs of their own:** `KernelStore.upsert_rows` holds the event loop about 200 ms for a full flush of a wide kind, which the session and job kinds will meet; `src/vfs/base.py` stands exactly at its line ceiling, so the spec that gives back the lines its records added lands first; and `owner_key` is specified by the session spec and is not on `dev`.

## The groups not yet walked through

No choice of these was put to the owner. Each spec lists its own under "Choices to confirm".

- **Group 4, serving over MCP.** `2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget`, `2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount`, `2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire`, and the `vfs serve` command, which has no spec. The token edge, the door token, the renderer and the verb budget they rest on are on `dev`. Names here freeze at 0.1.0. Interrupts and sessions on the wire have no spec either, and rulings 6 to 9 are its starting point.
- **Group 5, tools and guests.** `2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index`, `2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run`, `2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller`, `2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts` (the largest single item, which opens with three spikes) and `2026-11-25-a-mounted-server-is-called-with-the-credential-the-host-resolves-for-the-caller`. A tool that interrupts follows rulings 6 to 9.
- **Group 6, shell hardening.** `2026-11-22-shell-runtime-termination` (a line given a 0.3 second deadline was measured ending at 4.06 seconds), `2026-11-22-a-served-grep-hands-its-matches-to-the-line-a-page-at-a-time`, `2026-11-22-a-file-carries-its-executable-bit` and `2026-11-22-the-shell-acts-as-bash-where-it-refused`. The last three run from 370 to 1,750 words for work sized large or larger: each is written out as a full spec before it is reviewed.
- **Group 7, locks, moves and history.** `2026-11-21-the-topology-lock-is-held-for-a-commit` (reviewed "not yet" on 2026-12-04), `2026-11-25-move-and-copy-take-replace-and-a-move-keeps-the-moved-file`, `2026-11-25-a-cross-mount-file-copy-is-a-read-on-one-mount-and-a-write-on-the-other`, `2026-11-25-a-files-replaced-versions-are-listed-newest-first-in-pages-with-who-wrote-each` and `2026-11-25-the-trash-retention-pass-reclaims-in-short-slices-one-transaction-each`.
- **Before the freeze, small to build and not reversible after:** `2026-11-25-a-readable-row-reports-its-owner-and-no-row-reports-the-entrys-id`, `2026-11-25-every-routed-op-sits-in-one-group-and-every-face-lists-the-verbs-in-that-order`, `2026-11-25-the-storage-protocols-are-regrouped-into-families-before-the-freeze` and `2026-11-21-search-and-grep-agree-over-rows-in-hand`.
- **Required by the roadmap and with no spec:** the schema's life across versions, the tutorials and reference, the release and trust documents, ranked search over tools, search defaults and pins, and scale pins per verb.

## Loose ends

- Pull requests 64, 84 and 109 wait for a merge. Pull request 64 carries one Low write-in from its third read: the leak test at `tests/storage/database/test_engine.py:1017` could compare the engine's code to its two exact mappings.
- Decision D for the sync session twin is recorded on closed pull request 103 and not in the spec or beside the allowlist entry on `dev`.
- The branch `the-action-log-is-specified` holds the action-log spec alone and is merged into this one.

## Not checked

Which ranked items are on `dev` was read from commit subjects. No spec was trued against `dev` on this branch. No Postgres claim of the action-log spec was run. `scripts/docs.sh check` was not run on the guides as edited.

## One line

Twenty-six rulings are written into their specs; the seven jobs-and-sessions specs and the three replay specs owe a rewrite to them, a truing against `dev` and a review each; the action log is rewritten to its rulings, with seven choices (5, 7, 8, 11, 15, 16 and 18) standing on the side the spec took and its cost unmeasured for the table as now decided; a history of rights changes is drafted as a spec of its own and ruled into 0.1.0; and four groups have not yet been put to the owner.
