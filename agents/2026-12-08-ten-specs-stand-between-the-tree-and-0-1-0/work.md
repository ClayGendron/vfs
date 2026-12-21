# Ten specs stand between the tree and 0.1.0

Written on 2026-12-08 against `dev` at `03f24e16`. It folds every open work directory under `agents/` and every open story of [the roadmap](../../context/standards/roadmap.md) into ten specs. It is a plan, not a spec: each of the ten is written out as its own spec before it is built. Four rulings of 2026-12-08 shape it: the promise of 0.1.0 is fixed as the roadmap's three sentences state it; agents over MCP, host developers, pipelines and human approvers are all first-class at 0.1.0; there is no target date; and 0.1.0 ships without a beta, so the freeze and the fourteen-day hold are dropped. The fold was checked on the same day and found not yet to hold; [check.md](check.md) holds the findings, what was done with each, and the re-read that says the amended page holds.

## How it was made

Seven readers took the 261 work directories in batches and wrote one record for each, with its state checked against the code on `dev` and not taken from the spec's own first paragraph: [data/inventory.json](data/inventory.json). An eighth read the roadmap's 75 stories against the code and against rulings 1 to 74: [stories.md](stories.md) and [data/stories.json](data/stories.json). A ninth ran the product on an in-memory store and recorded what works: [today.md](today.md). The fold of each open directory into one of the ten is in [folded.md](folded.md), generated from the inventory.

## Where the tree stands

Of 261 work directories, 66 are built on `dev`, 153 are not built, 19 are built in part, 6 are held, and 17 are studies, references or superseded. About twenty specs whose first paragraph says "not built" are on `dev`, and several that say they wait on a branch are unblocked.

Of the roadmap's 75 stories, 12 are built, 29 are built in part and 34 are not built. The rulings add five pieces of work the roadmap has no story for.

What works today, run on `dev`: the file verbs on one mount, safe writes (version preconditions, a request key whose resend gets its first answer, a tampered body refused, 10,000-entry batches), rights judged on every row, and a bash shell with pipes, loops, functions, arithmetic and arrays and about 38 builtins.

What the promise names and the tree lacks whole: serving over MCP, the action log, the policy hook and every part of stopping and resuming a run, tools as files, programs running inside vfs, a stored session, and reading a file's earlier versions back.

## The ten

Each has a core and a full size. The core is what the promise is false without, together with whatever that work depends on, whatever rank the inventory gave the dependency. The full size adds the rest of what the spec folds. Each figure is the larger of two readings, one summed from the directories and one from the stories. Sizes are agent-weeks done in series, and rough. The order is the order of work.

| # | Spec | Core | Full | Roadmap stories | Open directories folded |
|---|---|---|---|---|---|
| 1 | vfs is served over MCP | 4 | 4.5 | M1, M2, I2, I6 | 7 |
| 2 | Every call is a row | 4.5 | 5.5 | H0, X7 | 4 |
| 3 | A step can be stopped, asked about and resumed | 7 | 9.5 | H1 to H4, H5 but for its guests, M3 | 10 |
| 4 | A session is stored and remembers | 3.5 | 6.5 | K10 | 5 |
| 5 | A tool is a file | 8 | 11 | T1, T3, T4, I3a, I3b, I4 | 7 |
| 6 | Programs run inside vfs | 7 | 11.5 | T5a, T5b, T6, the guests' half of H5 | 4 |
| 7 | A file's history is complete and a write is safe | 5 | 11.5 | K3, K5, K8 | 18 |
| 8 | The shell is bash, finished | 7 | 20 | F3 to F8 | 38 |
| 9 | Search and both engines hold at production scale | 4 | 18 | E1 to E6, K7, D2, D4, D7, H6 | 44 |
| 10 | The surface is written down, the docs run and the release is cut | 3.5 | 5 | K9, X3 to X6, D1, D6, R2, R4 to R9 | 16 |

The core adds to about 54 agent-weeks and the full to about 103. Three weeks of spec 6's core is wasiverse, which is built outside this repository. The shell programs that no spec covers are in neither figure until they are ruled. Twenty-five open directories are left for after 0.1.0; [folded.md](folded.md) lists them.

Three notes on the figures. Spec 4's core is the session row, clipped output and read memory, which land in that order; turns, fork and rewind are its full size, since the promise does not name them and a ruling of 2026-11-22 does. Spec 6's core is the two guests, since the promise names a Python or JavaScript program running inside vfs; the generic WebAssembly host and `jq` are its full size. With no beta, 48 of the directories ranked "should" or "could" change a public name or an answer, about 35 agent-weeks; each was ranked to land before a freeze that no longer exists, so each is in 0.1.0 or is a breaking change after it, and that is put for a ruling below.

### 1. vfs is served over MCP

`serve()` and a `vfs serve` command put a vfs behind an MCP endpoint: `/mcp` offers one `cli` tool, `/mcp/verbs` offers the verbs, and every request runs as the caller its token names. A request with no credentials is refused unless the host allows anonymous callers, and serving a tree anyone can write is refused unless asked for.

Its value: an agent in any MCP client reaches a governed Postgres or SQLite store with no Python written, which is the first audience's whole way in.

Today: the wire adapter's first landing is open as pull request 125, which adds two work directories the inventory does not count: that landing's spec, and a draft that reads story M1's criteria through the rulings on serving. Nothing else exists: no `serve`, no command, and the token verifier has no caller. The serving specs predate rulings 27 to 30, 35, 42, 45 and 71 and are rewritten before they are built.

It folds: the adapter's four later landings (a verb's structured answer, media and links, the tool list and schemas, reading a reply back), serve, the `cli` tool, the command line, a key set and a leeway on the token verifier, the attested members of a room, a payload that never raises on stray bytes, a run read back from a damaged payload, and `serve()` refusing the system actor.

### 2. Every call is a row

Every verb call, reads included, leaves one row in a documented table in the database the host already runs: who, what, how many rows, how long. Every grant, revoke, posture and membership change leaves a history row in its own transaction, and a delete, a restore and a destroy keep their caller's name.

Its value: an operator answers "who did what, and who let them" with plain SQL, and points a dashboard at it. Everything in spec 3 that records a decision stands on it.

Today: nothing is built. The action log's spec was reviewed "Not yet", rewritten and is owed a fresh review, with eleven choices open and its cost not measured on the table as now ruled.

It folds: the action log, the rights history, the trash history, and the rule that the log never holds a secret.

### 3. A step can be stopped, asked about and resumed

A host hands vfs one policy function that allows, denies or asks about each step before it is dispatched, and a person can see what a change would do before saying yes. A step that asks becomes a stored question; when its caller answers, the job, the shell line, the tool or the MCP call continues from that step, in any process, and redoes nothing.

Its value: the fourth audience, a human approver, exists at all, and a long pipeline that needs one approval does not start again from the top.

Today: no code. There is no policy, interrupt, job, `resume` or preview. Seven specs wait on the policy spec alone. This is the largest block of unbuilt design, and it lands in two parts. The first is the policy that allows or denies, built together with the rights judgement as one function and the typed step classes, which it depends on; it unblocks the five other specs that wait on the policy. The second is the stored job, its resume, and the preview. The preview sits in the second part because its only design computes it once, when a job is stored; no directory designs a `plan=` argument on the verbs, and story H2's three criteria for one are open.

It folds: the policy that judges each step, the policy that asks its caller, a session's own policies, the typed step classes, the rights judgement as one function, the order of a keyed resend against a policy, the job that is interrupted and resumed, the preview of a change, the line that replays its replies, a host tool and a connected server asking from inside a run, the approval asked and answered over MCP, and the how-to that shows an approval in a host's own graph. A guest asking from inside a run is in spec 6, so that nothing here waits on wasiverse.

### 4. A session is stored and remembers

A session is a row under an id unique across the file system. It remembers each version its agent read, so a write over a file that changed since is refused without the developer carrying a version. Output a line prints beyond its reply is saved as a normal file in the session's own `/tmp` folder, and a chat application can mark turns, fork a session and rewind one.

Its value: read-then-write safety costs a host developer nothing, an agent can always get the rest of a long output, and an edited chat message can put the files back.

Today: a session is a handle; nothing is stored. The session row's spec is held after its third "Not yet" review, to land with clipped output, and read memory, turns, rewind and the job of spec 3 all wait on it.

It folds: the session row, read memory, clipped output, turns and fork, and rewind.

### 5. A tool is a file

A Python function a host registers, and each tool of an MCP server a host connects, appear as files under `/.vfs`: `ls` lists them, `cat` shows a manual and never runs anything, and `exec` runs one as the caller. A grant names a tool as it names a file, calling one needs `contribute`, and a connected server is called with the credential the host resolves for that caller.

Its value: one permission structure governs a file and a tool alike, which is half of the promise's first sentence, and a host developer gets one approval flow for everything an agent can run.

Today: `exec` is routed and every shipped storage answers "unsupported". `ls /.vfs` answers "not found". `@tool`, `ToolContext` and `/.vfs/bin` do not exist. The host-tool spec is rewritten to rulings 47 to 70 before it is built.

It folds: the `exec` umbrella, the `/.vfs` root and its views, host tools, connected MCP servers as directories, rights at many tool paths in one statement, and the per-caller credential.

### 6. Programs run inside vfs

A Python script with numpy and pandas, a JavaScript program and a stored WebAssembly program each run inside vfs over the caller's files, with every file call judged as the caller and bounded by the line's budget.

Its value: numeric and tabular work has a home inside the gate, so an agent does not need a second, ungoverned place to run code.

Today: nothing is built, and this is the spec with the most risk. Its specs rest on wasi-python, which ruling 73 replaced with wasiverse, a project outside this repository that is itself unbuilt. Whether wasiverse can host QuickJS-NG is not known: the spike that asked it of wasi-python is superseded, and the study that asks it of wasiverse has no directory. Which programs are shell builtins and which come from wasiverse is not ruled, and `jq` is held on that.

It folds: the Python guest, the JavaScript guest, a study of whether wasiverse hosts QuickJS-NG, a guest that asks from inside a run and continues, the generic WebAssembly host, and `jq`.

### 7. A file's history is complete and a write is safe

A caller lists a file's earlier versions and reads any one back whole. A move or a copy can replace a file and can cross mounts. A damaged body is never served, and a host can salvage it. What every changing verb answers when sent twice is written down, and the trash empties itself in short slices.

Its value: "every body change is versioned and every delete is reversible" becomes something a caller can use, where today the version rows are written and nothing reads them.

Today: versions are stored and cannot be listed or read. Copy across mounts is refused, though the README assumes it. Nothing empties the trash, and `destroy` holds the mount's lock through a whole purge.

It folds: listing versions, reading a prior version with the seam that reads many versions at once, which spec 4's rewind then uses, the salvage read, hashes on every written row, the replay table, `replace=` on move and copy, the copy across mounts, append, a restore out of a deleted directory, and trash retention.

### 8. The shell is bash, finished

Every line an agent writes runs as bash runs it or is refused as bash would refuse it: the standing program table, `xargs` and `find -exec`, `eval`, `source` and `trap`, a manual from `help` and `--help`, listings that page through a pipe, and budgets that bound the whole line. The README states the measured pass rates.

Its value: an agent uses the interface it already knows and is not surprised, which is what keeps it from retrying in a loop.

Today: the language works. About 25 programs are missing, 120 recorded cases still fail, `eval`, `source` and `trap` are refused before a line runs, no builtin prints a manual, and `ls -l` prints a kind and a name only. This is the longest tail: 38 open directories, most a few days each. Of the missing programs, the standing spec covers twelve; `awk`, which the roadmap calls the largest hole at 331 measured uses, and fifteen others have no spec, and the roadmap's standing lean was to ship without `awk` and refuse it with a hint.

It folds: the rest of the program table, the known failures, the words the shell refused, the binary boundary, one option reader, the manuals, paging in pipes, the eight contracts of the shell review, and the published numbers.

Written out on 2026-12-09 as [the shell of 0.1.0 runs what agents type](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), which rules its two choices below and puts 26 of the 38 directories in 0.1.0, in eight landings.

### 9. Search and both engines hold at production scale

A read costs what it returns on both engines, a lock is held for a commit and no longer, every failure of the engine is a classified answer, and the index is built with one call from either face. The top ten is the same on SQLite and Postgres, and a change of stored format says which side is older and what to do.

Its value: the pipeline audience and every deployment at the reference scale. Without it the product is correct in a demo and slow or stuck on a real database.

It is written out in two parts that share little code and are reviewed through different lenses: search that ranks the same and well on both engines, and engines that hold at the reference scale. Whether the two parts are one spec or two is put for a ruling below.

Today: a user of the sync face cannot build the index, and the plain workaround deadlocks. On Postgres a partial caller's vector search sorts every chunk the caller can read, and a named caller's `tree` reads every deleted row. The mount's topology lock is held through a batch. A wrong password raises a raw driver error. A format change refuses every existing database with no way forward.

It folds: the six search stories, the scale faults of search and grep, the topology lock, classified connect errors, cancel and close races, the bound on a call across several mounts, listings at a mount point, statement pins for every verb at 10,000 entries, written for the key-list builder of today, and the schema's life across versions.

### 10. The surface is written down, the docs run and the release is cut

One list names every public name, argument, result field and protocol. Every page on the docs site runs against the tree. A threat model and a disclosure policy exist, the README's claims are true, and a wheel is published and proven on Postgres from the wheel.

Its value: a host developer can build on 0.1.0 and trust that what the pages show is what the code does.

Today: the version is 0.0.22, the one publish attempt since the rebuild failed, the README's install line names a version that is not published, three of seven how-to pages describe an API that does not exist, and the first tutorial's code is never run as a test.

It folds: the row's owner and the fate of `entry_id`, the storage protocols regrouped, the verb groups, docstrings to the house rules, the tutorials and how-tos, the engine matrix, the threat model, the publish matrix and the release notes. It also folds truing the standing pages to the rulings: AGENTS.md names two audiences and the roadmap three where four are ruled, the roadmap's gates assume a beta, it says "no mode bits" where `chmod` is built, and about twenty of its story criteria are overturned by rulings 1 to 74; [stories.md](stories.md) lists them.

## The order of work

Specs 1 and 2 and the first part of spec 3 start now. Spec 4 follows, then spec 5, then spec 6 and the second part of spec 3. Specs 7, 8 and 9 run beside the others throughout. Spec 10 is last, and its docs pages are written as each spec lands.

The edges between the ten, each read from a directory's or a story's own "depends on":

- Spec 1 serves the shell only once a line's deadline bounds the whole call, which is spec 8's and is ranked "must". Nothing else it needs is unbuilt.
- Spec 2 and the first part of spec 3 depend on nothing unbuilt.
- Spec 4 lands the session row and clipped output together, then read memory.
- Spec 5 follows the first part of spec 3, since a tool call is a step a policy judges.
- The second part of spec 3 follows spec 4, for the session row a job is stored under; spec 5, for a tool that asks; and specs 1 and 2, for the approval over MCP, which needs `serve()` and the action log.
- Spec 6 follows spec 5 and waits on wasiverse. Nothing in the other nine waits on spec 6.
- Spec 7's read of a prior version lands the seam spec 4's rewind uses, so rewind follows it. Spec 9's topology lock waits on spec 7's trash slices. The rest of spec 8's `sed` waits on spec 4's read memory.

Five pairs of directories each depend on the other and are built as one landing: the policy with the rights judgement as one function; the policy with the step classes; the job with the policy that asks its caller; `exec` with the host tool; and connected servers with the per-caller credential. Six more pairs overlap and are written out as one: in spec 9, the two specs on the cached potion test, the two on a close that raises `KeyError`, and "the server is too old" with "a refusal no retry helps"; in spec 8, the two on a shell word that fails with an input error, and the shell's file reads with what the shell shows from the caller's rights; in spec 7, the trash emptied unasked with retention in short slices.

## Found with no spec

The inventory and the check found these. No directory owns them, but for the two marked. Each is taken into the spec named.

- A user of the sync face cannot build the index: `rebuild` and `refresh` are async storage methods on neither face, and `asyncio.run(storage.rebuild())` beside a `VirtualFileSystem` deadlocks. Spec 9.
- On SQLite a name holding an unpaired surrogate raises `UnicodeEncodeError` out of a verb. Spec 9.
- `remove_mount` deletes the mount-point directory after its lock is released, and a `close()` during its cleanup is not handled. Spec 9.
- The order of a keyed resend against a policy, "look the key up first, or judge first", was to be decided before the stored answer was built, and the stored answer is built. A directory in spec 3 owns the decision; it is listed because it is late.
- A script that exists and is marked executable answers "No such file or directory" when run from the shell, and `bash` is not a command, where ruling 59 has `bash s.sh` and `python3 s.py` run as commands. Spec 5 for the script and `bash`, spec 6 for `python3`.
- `str()` of a grep count answer drops the counts. Spec 10.
- The default hash embedder ranks second a document that shares no word with the query. Spec 9.
- The shell's `cat` prints a docx as raw zip bytes. Spec 8.
- The doc test patterns point at `docs/` and the pages live under `documentation/`, so pages may go unrun. Spec 10.
- The renderer prints a kind's retry class and ignores the error's `retryable` flag, so a refusal no retry helps reads "Retry shortly". Fixing it reverses an archived rule and two pinned tests. A directory in spec 9 owns it; it is listed because of what it reverses.
- `grants` and `grant` disagree on one row: the listing answers `revision=None` and the grant answers `revision=4`. Spec 9, beside the time zone on an answer.
- `KernelStore.upsert_rows` holds the event loop about 200 ms on a full flush of a wide kind, and the session and job kinds are the first to meet it. Spec 4; it is not sized, and is in neither of spec 4's figures.
- Ranked search over the tool catalogue is named by the rulings write-up of 2026-12-05 and by the code-mode study, and has no spec; the roadmap has no story for it. Spec 5.
- `awk`, `rev`, `comm`, `paste`, `column`, `readlink`, `realpath`, `ln`, `du`, `df`, `yes`, `md5sum`, `sha256sum`, `base64`, `man` and `less` answer 127 and no spec covers them. Spec 8 for those ruled builtins, spec 6 for those ruled to come from wasiverse.
- The study of whether wasiverse hosts QuickJS-NG. Spec 6.
- The preview of a change has no design beyond the job's own. Spec 3.
- Added 2026-12-12: a batch write records one version row a file with the caller on each, and no row says which files one call wrote or that a night's batches were one job. [A directory](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md) owns it and is not written out. Spec 2 for the id of the call on a version row, spec 7 if the caller is to be written once a write; it is listed so that the design is revisited before the release.
- A decision of the sync session twin is recorded on a closed pull request only, about twenty specs' first paragraphs say "not built" of work that is on `dev`, and a tokenizer change can lose search results until the next rebuild. Spec 10 for the first two, spec 9 for the third.
- Added 2026-12-12: a principal holds a `sub` and no display name, and three pages of designs not yet built already pass one. Ruled on 2026-12-12: a principal has an id and an optional display name, a reply prints the name where there is one and the id where there is none, the name is never an identity, and it holds nothing a path refuses and no space. [A directory](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) owns it and is not written out. Spec 10 for the public name; spec 2's tables and spec 3's denial and cancel print a principal.
- Added 2026-12-12: the trash keeps a deleted file 90 days by default, where a session, a row of the call log and a row of a history are each kept a year. Ruled on 2026-12-12: a year is the standard lifetime before anything is destroyed for good, the trash included. [A directory](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md) owns it. Spec 7, whose retention is built.
- Added 2026-12-21: a path deleted, written again and deleted again holds two deleted rows, and only the newest can be listed, read or restored; an application's Undo of the first delete restores the wrong file. Ruled on 2026-12-21: the fix is in 0.1.0, and the application using vfs is not required to keep a key for a deletion. Part 2 of [the plan for what remains of spec 7](../2026-12-21-a-files-history-is-complete-and-a-write-is-safe/plan.md) owns it, [a spec](../2026-12-21-a-files-history-is-complete-and-a-write-is-safe/part-2-every-deletion-of-a-path-is-listed-in-the-trash-and-can-be-restored-the-older-ones-under-a-dated-name.md) reviewed "Fit to build": every deletion is listed in the trash, the older ones under a dated name, and each is restored by its path. It supersedes the parked draft of a restore that names a vid, and it leaves two things to parts 4 and 5 of that plan, neither ruled into 0.1.0: [grep and search over older deleted rows](../2026-12-21-a-files-history-is-complete-and-a-write-is-safe/part-4-grep-and-search-in-the-trash-reach-every-deleted-row-and-a-dated-trash-path-can-be-searched.md) and [the versions of a deleted file at its trash path](../2026-12-21-a-files-history-is-complete-and-a-write-is-safe/part-5-the-versions-of-a-deleted-file-are-listed-at-its-trash-path.md). Spec 7.
- Added 2026-12-21: `src/vfs/storage/backends/database/lexical.py:325` to `:329` slices row-value triples at a third of the membership budget, 10,889 on Postgres, above the 7,274 at which the review of pull request 129 measured `versions()` failing (its finding `CA-1`). It predates that pull request and was not probed; whether a search can ask for that many posting blocks in one statement is not known. No directory owns it. It is recorded in [the first record of spec 7](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/work-remaining-after-the-2026-12-10-review.md), "Outside this pull request". Spec 9.

## What waits until after 0.1.0

Twenty-five open directories follow the release; [folded.md](folded.md) lists each. Those a reader of the promise might expect in 0.1.0, and why each waits:

- A document written as bytes is not rendered when it is written: its text is found after the next index pass, not at once. The roadmap gates render-at-write at 0.2 and its argument is additive.
- `diff` and `cmp`. The roadmap keeps them out of the 0.1.0 program table, and ruling 73 makes them candidates for wasiverse.
- A crash injected at every mutating statement. The roadmap's cut list moves it out and keeps the pin on a batch with one bad row.
- The verbs the kernel derives for a backend that only reads and writes. The build can follow, but its two open choices fix a backend's smallest surface, so they are ruled with spec 10's protocols.
- A key list sent as one bound array. It changes no name; spec 9's statement pins are written for the builder of today and change with it.
- A served vfs mounted at a path of another, and a session narrowed by a profile. A restore that names a version waited here until 2026-12-21, when the need behind it was ruled into 0.1.0 under spec 7 as a deletion restored by its path.

## Choices that need the owner's ruling

Each blocks the spec named. They are put once, when that spec is written out. The first is not one spec's.

- All ten: with no beta, whether the 48 directories that change a name or an answer and are ranked "should" or "could" are part of 0.1.0, or whether a 0.1.x release may change a public name.

- Spec 1: what "open" means for the tree `serve()` refuses; whether `python -m vfs.mcp` ships beside `vfs serve`; the words of the exit status line, the bound on `mcp-types` and the keys of the cut warning, from pull request 125.
- Spec 2: the action log's choices 5, 7, 8, 11, 15, 16 and 18, taken by the spec and never ruled, and 20 to 23; a principal name that cannot be stored on Postgres.
- Spec 3: whether the job's preview is the whole of the preview or the verbs also take `plan=`, which also decides whether the preview can land with the first part; the exit code of a stopped shell stage; what a caller is answered when a rights proof refuses; whether vfs ships an `ask_user` tool.
- Spec 4: whether turns, fork and rewind are in 0.1.0, which a ruling of 2026-11-22 says and the promise does not name; the session row's two standing findings; whether a session's folder is destroyed before its id is used again; the words of the marker for a line that saves nothing; per-session grants at 2,000 to 5,000 rights changes a day against the few a day the reference deployment assumes.
- Spec 5: per-principal credentials for a connected server; whether the run record's status document is kept; what a tool call's reply says when its blocks are cut and there is no session folder.
- Spec 6: which programs are builtins and which come from wasiverse; whether the generic WebAssembly host is in 0.1.0 or 0.2; how 0.1.0 depends on a project outside the repository, and what hosts the JavaScript guest if wasiverse cannot host QuickJS-NG. Whether the JavaScript guest ships is not a choice: the promise names it and the promise is fixed.
- Spec 7: who is recorded as the creator of a file's first version.
- Spec 8: whether acting as bash for `eval`, `source` and `trap` is in the core or the full size; which of the sixteen programs with no spec ship in 0.1.0, `awk` first, and whether each is a builtin or comes from wasiverse.
- Spec 9: whether it is written out as one spec or as two, search and engines, which would make eleven; a mount's `timeout=` or a call's `deadline=`; the default local embedder; whether crash injection at every mutating statement stays in 0.1.0; the shape of the schema's life across versions.
- Spec 10: whether any row shows `entry_id`, where the roadmap and three specs disagree; with no beta, what replaces the dated freeze; the smallest surface of a backend, where the derived verbs and the regrouped protocols decide the same thing; whether the roadmap is trued to the rulings in place or retired in favour of the ten specs, and whether AGENTS.md's two audiences become four.

## One line

Ten specs, about 54 agent-weeks at their core and 103 in full: serve it, record it, stop and resume it, remember it, run tools and programs in it, finish its history, its shell and its scale, then write it down and ship it.
