# A tool is a file a grant names and `exec` runs: the work in nineteen parts

A plan, written on 2026-12-15 against `dev` at `c279eb26`. It is not a spec, nothing is built, and nothing here is reviewed. It writes out spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A tool is a file", as nineteen parts: this plan and eighteen specs, each a file of this directory written to [the template](../templates/spec.md). It was cut as fourteen; three rulings of 2026-12-15, recorded under "Rulings in force", added parts 15 to 18 and wrote part 2 again, and every address of a tool in this plan and its parts was changed that day from `/.vfs/bin` and `/.vfs/mcp` to `/bin` and `/mcp`. A line that records what a probe ran keeps the address it ran at. [A probe](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word.py) was run on `dev` for the facts below, and [its output](probes/plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word_output.md) is beside it. The session spec is in flight on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read`, read at `840e4a40`; its files are not on `dev`, so they are named here as code and not as links.

The parts are written from eight earlier directories, none of which was written to the rulings of 2026-12-06:

- [`exec` is the one verb that runs the thing at a path](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), the umbrella: fourteen rulings, nine decisions, and nine choices of which eight are ruled.
- [A registered host tool](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md): registration, the manual, the binding of words, the context, the return.
- [The meta root](../2026-11-25-the-meta-root-is-synthesized-and-refuses-every-write-beneath-it/spec.md): three landings, of which the first is on `dev`.
- [The program and skill views](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md): the served heads, the catalogue, and how a line finds a name.
- [A connected MCP server is a directory](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md).
- [The per-caller credential](../2026-11-25-a-mounted-server-is-called-with-the-credential-the-host-resolves-for-the-caller/spec.md).
- [A caller's rung at many catalogue paths](../2026-11-25-a-callers-rung-at-many-catalogue-paths-is-one-chunked-statement-per-budget-slice/spec.md).
- [The catalogue posture](../2026-11-25-a-catalogue-posture-decides-who-may-see-and-who-may-call-a-tool/spec.md), of which the startup check of a served vfs stands and the rung does not.

Each part reads its own source whole, checks every name, path and count against `dev`, and says which decisions it keeps, changes and drops. This plan fixes the cut, the order, what each part owns, and the choices that go to a ruling.

## The outcome wanted

A host that already runs vfs gives its agents tools without a second permission system.

- The root of a file system is laid out as a Unix machine's is: `bin`, `dev`, `home`, `mcp`, `tmp` and `trash`, beside what a host put there. No path a caller is shown holds `.vfs`.
- A host marks a Python function `@tool` and adds it to a file system by a call, `fs.add_tool(word_count)`. Marking the function lists nothing, and no constructor argument and no import adds one. From that call the tool's name is listed at `/bin/<name>`, `cat` of that path prints its manual and runs nothing, and `exec` of that path runs the function as the caller.
- `/bin` is never empty. Every word the shell runs, `grep`, `cat`, `sort` and the rest, is listed there with the manual its `--help` prints, and every caller is shown it and may run it. A program of wasiverse, `awk`, `jq`, `python3`, is listed the same way once spec 6 can run it. To a caller a word vfs ships and a tool its host added look the same: a name in `/bin`, a manual `cat` prints and `search` finds, and a thing `exec` runs.
- A host connects an MCP server under a name. Each tool of the server is a file under `/mcp/<server>/tools`, with the server's resources and prompts beside it, and `exec` of a tool's path sends one call to the server.
- A grant or a posture names a tool's path as it names a file's. `list` shows the name, `read` the manual, and `contribute` admits the call.
- A script stored in the tree with the executable bit runs as its caller, by `exec` of its path or by `./s.sh` in a line. It lends its caller nothing.
- In a line an agent types a tool's name and its options, `publish --target staging`, and `type publish` prints where the name was found.
- Every call of `exec` is one step a policy judges and one row of the call log, whose parent is the line's row when a line made the call.
- A connected server is called with the credential the host resolves for that caller, and never with another caller's.
- `search` with no path ranks a tool's manual beside a file, and an edge may name a tool, so a skill can say which tools it uses and a walk can answer what depends on one.
- A deleted file of any mount is found at `/trash` and the path it had. A caller with one name has a home at `/home`, and is shown there exactly what others shared with it.

## The one idea: a tool is a path

A tool has no API of its own for rights. It is a path, and the three rungs a caller can hold at that path give the three things a caller can do with it.

| What the caller does | The rung held at the tool's path | The verb |
|---|---|---|
| Sees the name | `list` | `ls`, `stat`, `tree`, `glob` |
| Reads the manual | `read` | `read`, and `--help` given to `exec` |
| Calls it | `contribute` | `exec` |

A name the caller cannot list answers exactly as a name that does not exist. A tool listed or read and held below `contribute` is refused with `vfs.permission_denied`, exit status 126. The rights are rows of the root storage's grants table, written by `grant` and `set_posture` as for any path. The probe ran this on `dev` at a path with no row beneath it: `set_posture /.vfs/bin read` gave three callers `read` at `/.vfs/bin/publish`, and a grant of `contribute` at that path raised one of them to `contribute`. Those paths beneath `/.vfs` are where the root storage keeps the rights of `/bin` and `/bin/publish`: part 2's decision 5 calls each the seam address of the path a caller names, and a grant verb sent at `/bin/publish` stores its row there.

Whoever serves the path runs the thing, and only a host's registration lends authority.

| The path is | What runs it | Whose authority the body has |
|---|---|---|
| `/bin/<tool>` | the kernel's tools directory, which binds the words and calls the host's function | the host's, as host code; it reaches vfs only through a context that acts as the caller |
| `/mcp/<server>/tools/<tool>` | the kernel's MCP directory, which binds the words and sends one call | the remote server's own |
| a path on a storage that declares `exec` | that storage, which judges the caller itself | the storage's own |
| a stored file on any other storage | the kernel, which reads the file as the caller | the caller's, and nothing more |

This is one judgement and not a second gate. A tool's rung is read by the same function that reads a file's, and no verb tests for itself whether a path lies beneath one of the root's views.

## Rulings in force

Each was made on 2026-12-06 and is recorded in [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md) under its number. A part carries each ruling it owns as a decision with the ruling's reason.

| Ruling | What it says | The part that carries it |
|---|---|---|
| 47, 53, 70 | A command word that spells a verb or a text utility is a builtin of the shell at no path. `/bin`, which the ruling named `/.vfs/bin`, holds only what `exec` runs. A tool named as a builtin is refused when it is registered. Ruling 53 is reversed by the ninth ruling of 2026-12-15, below: a word of the shell is still a builtin and is now listed in `/bin`. Rulings 47 and 70 stand. | 4, 9, 19 |
| 48, 49, 50, 55 | Four kinds of thing are executed, one verb named `exec` runs all four, and a mounted storage may serve `exec` for its own paths. | 5, 8, 12; the verb is on `dev` |
| 51 | `exec` takes words. A tool's schema is its option grammar, and `arguments={...}` is the same call as `--json '{...}'`. | 5, 6 |
| 52, 58, 64 | Calling a tool needs `contribute` at its own path. No mark lets `read` admit a call. A tool's rights follow the tree with no default of its own. | 4, 5 |
| 52, 59 | A script runs as the caller and needs `read` and the executable bit. The bit is asked for only when the file itself is the command: `bash s.sh` needs `read` alone. | 8, 9 |
| 56 | A call of `exec` sent twice runs twice. `exec` takes no request key in 0.1.0. A call to a connected server keeps its claim. | 5, 12 |
| 57 | `exec` is listed with the verbs served at `/mcp/verbs`. | 10 |
| 60 | `/.vfs/run` is retired. Of the run record only the claim before a call to a connected server stays. The blocks a tool call returns are normal files in the session's folder, or are left in the reply where there is no session. | 5, 12 |
| 61, 62, 65 | A tool's function is handed a context found by its type: `ToolContext` for a plain function, which is run in a thread, and `AsyncToolContext` for an `async` one. A mismatch is refused when the tool is decorated. | 7 |
| 67, 68 | A tool's manual is its docstring as written, with one row for each argument of the function's definition. No docstring is parsed. Another framework's tool object is not accepted, and no `jsonschema` dependency is added. | 4 |
| 63, 66, 69 | A waiting call's identity is the tool's name, manual and `version=`. A tool asks a question through its context. | not in this work: the second part of spec 3 |
| 54, 73 | `jq` is a builtin of the shell. wasiverse takes the place of wasi-python. Ruling 54 is reversed by the tenth ruling of 2026-12-15, below: `jq` and `sed` come from wasiverse. Ruling 73's open question, which programs are the shell's and which wasiverse's, is answered by it. | not in this work: spec 6, which part 19's decisions 18 to 21 bind |

Two rulings of the session spec bind this work. A session's folder is `/tmp/<owner id>/<id>` and is reached only by a call made through that session's handle (its rulings 9 and 14). Output beyond what a reply holds is saved there as a normal file, and its part 4, decision 14, says a tool call's streams are cut and saved by the same rule as a line's and leaves to this work how a block that is no text reaches a `Run`.

Two rulings were made on 2026-12-15, on the two questions part 12 put. A block of bytes a server's tool returns is saved as a file in the session's folder, so the session spec's sentence "No block is saved as a file of its own kind" is the text that changes. With no session the caller is answered one line that names the block's media type and size, and the bytes are not kept, which reverses the last clause of ruling 60. Part 12 carries both as its decision 22.

A third ruling of 2026-12-15 withdrew the skills view. A well-formed `SKILL.md` is all that identifies a skill, a skill's files are searched as any file is, and a command of the shell lets a caller see every skill it may read. Part 14 was written again to it.

A fourth ruling of 2026-12-15 settled choice 1 below. The host decides how a caller's credential is kept and how it is used; vfs defines the protocol the host's store follows and keeps no credential. The store is keyed on the call's authority and the server's resource, a credential is a bearer token or one named header, a set of subjects and the system are put to the store where they were refused, and the store is told when a credential it returned is refused. Part 13 carries it as its decisions 2, 5, 12 and 43, written from prior art read that day.

A fifth ruling of 2026-12-15 settled choice 6 below: ranked search over tools is in 0.1.0. A `search` that names no path returns a tool beside a file, `grep` and `glob` find a tool when their `paths` name a tool directory, and a manual is ranked by its words and by its vectors. Part 15 was written to it, and parts 4 and 11 name it where they said "`search` returns no tool".

A sixth ruling of 2026-12-15: an edge may name a tool, and the one rule between its two ends is the one every edge has, that both lie in one mount. Part 16 was written to it, and part 4's decision 16 names it where it refused every mutation at a tool's path.

A seventh ruling of 2026-12-15 laid out the root. A file system made with vfs looks like a normal one: what vfs serves is at Unix names at the root, `bin`, `dev`, `mcp`, `proc` and `trash` answered by the router and `home` and `tmp` held by the root storage; `/.vfs` is each storage's own tree and is shown at no face; each view is one for the whole file system and not one for each mount, so the trash of every mount is at `/trash`; and the file system behaves as a shared drive does, one tree with the same path for everyone and each caller shown its own part. Part 2 was written again to it and records the three layouts that were weighed, part 17 moves the trash, part 18 gives a caller a home, and every other part's addresses were changed. What a caller holding very many single-file grants costs each call was put to a measurement of its own, in [a work directory beside this one](../2026-12-15-a-caller-who-holds-many-single-file-grants/), which was running when this was written.

An eighth ruling of 2026-12-15: a tool reaches a file system by an explicit call and by nothing done in the background. `@tool` returns a descriptor and lists nothing, `add_tool` is the one call that puts a tool at `/bin`, and the constructor takes no keyword for tools, as it takes none for a connected server. The name `add_tool` stands, beside `add_mount`, `add_policy` and `add_member` (`src/vfs/base.py:446`, `:846`, `:2596` at `c279eb26`). `install_tool` and `bind_tool` were weighed and not taken: `install_extensions` already means a storage's database extensions (`src/vfs/base.py:646`), and part 6 uses "bound" for the words of a call. Part 4's decision 6 carries the ruling.

A ninth ruling of 2026-12-15: what vfs ships is in `/bin` with no call of a host, and what a host adds is beside it. Every word the shell runs itself, 48 names and one short spelling on `dev`, is an entry of `/bin` whose manual is the text its `--help` prints. This reverses ruling 53 of 2026-12-06. The eighth ruling stands for a host's own tool. The rule of rights was not ruled and is the side part 19 takes: every caller is shown a shipped entry and may run it, with no rights question, since it lends its caller nothing, and a host's tool keeps its rungs. Part 19 carries the ruling.

A tenth ruling of 2026-12-15, made after the branch `wasiverse-build` of the wasi-python repository was read at `923fbb2a`: a program of wasiverse is an entry of `/bin` as a word of the shell is; its manual is one text for each command word, which wasiverse ships in its release pinned by hash; and `sed` and `jq` come from wasiverse, which reverses ruling 54. wasiverse is built on that branch and not released: nine programs answering thirty command words, a catalogue that holds a one-sentence description and no manual, and a last independent review that reads "Does not land yet, but it is close". Spec 6 builds this, bound by part 19's decisions 18 to 21, and the manuals are a spec of that repository.

An eleventh ruling of 2026-12-15, on skills: a command checks whether a file is a well-formed skill and explains each piece that is not, and the documentation states how a skill is formatted. Part 14's decisions 17 to 22 carry it as `skills --check PATH...`, and its docs section carries the reference page. The same day ruled what a line of `skills` prints: the path and the description, with no field for the name, which is the last name of the path.

## What moved in the tree since the sources were checked

The 2026-11-25 sources were checked at `27f3d24d`, and the `exec` spec at `64179203`. Since then `dev` gained what those sources planned around, and each part reads its source with these in hand.

- **`exec` is a verb on all four faces**, with the signature the umbrella's decision 1 gives (`src/vfs/base.py:2440`). `run`, `RunStep` and `SupportsRun` are renamed: `ExecStep` is at `src/vfs/steps.py:703` and `SupportsExec` at `src/vfs/storage/protocol.py:567`.
- **A policy judges each step**, and answers allow or deny only (`src/vfs/decisions.py:39`). A policy that asks its caller, and the job that waits for the answer, are not built: they are the second part of spec 3.
- **Every call is a row.** The call log is on `dev`, with a call's id and its parent's (`src/vfs/call_ids.py:87`, `:123`).
- **The kernel store is built**, with a commit and a record written after it (`src/vfs/kernel_store/store.py:256`, `:268`). The claim before a call to a connected server has a store to be written to.
- **A file carries its executable bit**, set by `chmod` and by a write.
- **The shell of 0.1.0 is built with every command word a builtin.** Its default `PATH` is `/usr/bin:/bin` (`src/vfs/shell/host.py:153`), and no word is searched for on it.
- **vfs is served over MCP**, and the `mcp` extra holds the SDK (`pyproject.toml:70`). The wire adapter reads an MCP reply into an answer (`src/vfs/mcp/testing.py:81`) as well as writing one (`src/vfs/mcp/reply.py:163`), so a connected server's reply has a reader already.
- **The meta root's first landing is built**: a write beneath `/.vfs` outside the trash is `vfs.invalid`.
- **`dev` moved again on 2026-12-15, to `29591618`**, with the session work in one commit: a session is stored under its owner, its folder is `/tmp/<owner's segment>/<id>` in the root storage, `/tmp` takes no mount and is sealed out of every stored right, and `owner_segment` writes an owner id as one path segment. The work branch does not hold it: the commit was read for parts 2, 17 and 18 and was not merged, since a measurement was running on this checkout. The merge is owed before any part is built or reviewed again.
- **Not built, and planned around**: the job; `holds_all`, which the job spec's decision 18 was to bring; a key list sent as one bound array, which waits until after 0.1.0; and the run record, which ruling 60 retired.

## What the tree holds on `dev`

Run on 2026-12-15 by the probe, on a SQLite file system with one policy that records each `ExecStep`.

- **`/.vfs` is not a directory.** `ls /.vfs` and `stat /.vfs` answer `vfs.not_found` for the system and for a named caller, while `ls /.vfs/trash` succeeds and lists a deleted file. `/.vfs/bin`, `/.vfs/mcp`, `/.vfs/skills` and `/.agents` each answer `vfs.not_found`.
- **`/.agents` is still reserved in the code and serves nothing.** `AGENTS_ROOT`, `tool_path` and `skill_path` stand (`src/vfs/paths.py:60`, `:673`, `:682`), and a write at `/.agents/tools/word_count/TOOL.md` answered `vfs.not_found`.
- **`exec` runs nothing on a shipped storage.** A tool's path, a stored script with the bit and a missing path each answered `vfs.unsupported`, exit status 126, and the policy was shown no step. Words and an object together answered `vfs.invalid`, exit status 2.
- **The kernel asks no permission map for `exec`.** A test storage that serves `exec`, mounted beneath a root posture of `none`, ran it for a caller with no grant and for a caller with no name. That is the protocol as written: a storage that declares `exec` judges the caller itself (`src/vfs/storage/protocol.py:567`). The row `"exec": Needs("read")` of `VERB_RUNGS` (`src/vfs/ops.py:375`) is read by no judgement the probe reached.
- **A line runs no file.** In a directory holding `s.sh` with the bit set, `./s.sh` and `/work/s.sh` answered 127 "No such file or directory", `bash s.sh` and `sh s.sh` answered 127 "command not found", and a directory added to `PATH` changed nothing. `type grep` printed "grep is a shell builtin", and `hash` printed nothing.
- **`exec` is listed at `/mcp/verbs` only when the capabilities hold it** (`src/vfs/mcp/schemas.py:236`), and no shipped storage declares it.
- **None of the names exists.** `tool`, `Tool`, `ToolError`, `ToolContext`, `AsyncToolContext`, `Credential`, `CredentialResolver`, `add_tool`, `remove_tool`, `add_mcp`, `remove_mcp` and `holds_all` are absent from `src/`. The root storage has `holds` and `admits`.
- **A posture and a grant already name a tool's path.** On a default file system three callers each held `read_write` at `/.vfs/bin/publish`. After `set_posture / none` each held `none`; after `set_posture /.vfs/bin read` each held `read`; after a grant of `contribute` at the path its grantee held `contribute` and the others `read`.

## The nineteen parts

| Part | What is true when it is done | Written from |
|---|---|---|
| 1 | This plan. | the ten specs |
| [2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md) | The root keeps seven names: `bin`, `dev`, `mcp`, `proc` and `trash`, which the router answers and no storage stores, and `home` and `tmp`, which the root storage holds. No mount and no write is taken at a view. A storage's `/.vfs` is an address of the seam that no face shows. `/.agents` is an ordinary name. A WebAssembly module is sniffed as `application/wasm`. | the seventh ruling of 2026-12-15; the meta root, decisions 15 to 17 and 21 |
| [3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md) | A storage answers what one caller holds at many paths in one call, `rungs_at`, as a mapping from path to rung, in one statement for each budget slice. | the rung at many paths; the job spec's decision 18, whose `holds_all` it replaces for a catalogue |
| [4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md) | A function marked `@tool` and registered is a name and a manual at `/bin/<name>`. `stat`, `ls`, `tree`, scoped `glob` and `grep`, and `read` answer it by the caller's rung, and a name below `list` leaves no trace. Nothing runs. | the host tool, decisions on registration, names, the schema and the manual; the views, decisions 2 to 4 and 6 |
| [5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md) | `exec` of a tool's path runs the function for a caller who holds `contribute`, given an object: `arguments={...}`, or the words `--json '{...}'`. `--help` prints the manual at `read` and runs nothing. The return becomes a `Run`, a `ToolError` an exit status, and a deadline or a spent budget its own status. The call is one policy step and one log row. | the umbrella, decisions 2, 3, 5, 6, 7 and 9; the host tool, the run step, the return and the budgets |
| [6](part-6-the-words-of-a-call-are-bound-to-the-tools-schema-by-one-table.md) | The words of a call are bound to the tool's schema by one table: options, positional words, connected input, and `@path`. A word the grammar refuses is exit status 2 and names the option. | the host tool, the binding table, the input binding and the feeding rule |
| [7](part-7-a-tools-function-is-handed-a-context-that-carries-the-verbs-as-the-caller.md) | A tool's function is handed a context that carries the verbs as the caller, resolved from the directory the tool was run in, and names the caller, the directory, the environment and the session or `None`. | the host tool, the context; rulings 61, 62 and 65 |
| [8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md) | `exec` of a stored file runs it as the caller: `read`, then the bit, then its kind from its first bytes. A bash script starts a new shell on its text. An interpreter this process does not hold answers 126 with bash's words, and so does a WebAssembly module until spec 6. | the umbrella, decisions 3 to 5; the executable-bit spec's decision 5 |
| [9](part-9-a-line-finds-a-command-word-on-path-and-starts-it-by-one-call-of-exec.md) | In a line, a command word that is no function and no builtin is found on `PATH` and started by one call of `exec`. A word with a slash is run at that path. `type`, `command -v`, `which` and `hash` report what was found. `bash s.sh` and `sh s.sh` need `read` alone. | the umbrella, decision 8; the views, decisions 7 to 10 |
| [10](part-10-a-served-vfs-lists-exec-and-serve-names-the-tools-a-nameless-caller-could-call.md) | A served vfs lists `exec` at `/mcp/verbs` where something can run. `serve` refuses to start while a caller with no name could call a tool, which the check for an open posture does already, and the refusal names the tools. | ruling 57; the catalogue posture's startup check |
| [11](part-11-a-connected-mcp-server-is-a-directory-listed-and-read-by-the-callers-rung-and-nothing-is-called.md) | A connected MCP server is a directory: `/mcp/<server>/tools`, `resources` and `prompts`, each tool a manual rendered from the server's own description and schema, listed and read by the caller's rung. No tool is called. | the MCP directory, the three studies and the decisions on connection, snapshots, the catalogue, the manual and resources |
| [12](part-12-exec-of-a-connected-servers-tool-sends-one-call-behind-a-claim-committed-first-and-the-reply-is-a-run.md) | `exec` of a server's tool sends one call, behind a claim written and committed first. The reply becomes a `Run`, each failure has one classified answer, and a block that is no text reaches the caller by one stated rule. | the MCP directory, the send-once rule, the classification table and the blocks; ruling 60 |
| [13](part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md) | A connected server is called with the credential the host's store returns for the call's authority and the server's resource. Connections are pooled by the actor and its subjects, a 401 is one stated answer that the store is told of, and no credential is logged, rendered or handed to a tool. | the per-caller credential, all sixteen decisions |
| [14](part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md) | A skill is a directory whose `SKILL.md` is well-formed, wherever it is stored. `skills` in a line lists each one its caller may read, and a `glob` by name seeks an index. `skills --check` of a path prints `ok` or one line for each rule its manifest breaks, and a reference page states the format of a skill. No view is served. | the ruling of 2026-12-15, in place of the views' decisions 5 and 6 |
| [15](part-15-search-ranks-a-tools-manual-beside-a-file-by-its-words-and-by-its-vectors.md) | `search` ranks a tool's manual beside a file. Each of `/bin` and `/mcp` is one more answerer of the merge the kernel already runs across mounts, ranked by words and by vectors made off every call, and a tool below `read` is no document. | the fifth ruling of 2026-12-15; no earlier directory |
| [16](part-16-an-edge-may-name-a-tool-and-a-walk-reaches-it.md) | `mkedge` and `rmedge` take a tool's path as an end for a caller who holds `contribute` there, and `traverse` reaches a tool by an authored edge. The root storage holds one empty anchor row for each tool an edge names, at an address no face shows. | the sixth ruling of 2026-12-15; no earlier directory |
| [17](part-17-the-trash-is-one-view-at-trash-and-a-deleted-file-is-named-there-by-its-whole-path.md) | The trash of every mount is one view at `/trash`, and a deleted file is named there by its whole path. Each row stays in the storage that held it, and the router maps the address. | the seventh ruling of 2026-12-15; no earlier directory. It changes code that is on `dev`. |
| [18](part-18-a-caller-has-a-home-and-is-shown-its-own-part-of-everyone-elses.md) | A caller with one name holds `/home/<its segment>` by a rule that stores nothing, the kernel makes that directory at the caller's first write and closes `/home` to everyone else, `HOME` names it, and tests hold what the rights already show: each caller sees exactly the files shared with it. | the seventh ruling of 2026-12-15; no earlier directory |
| [19](part-19-the-shells-own-words-and-wasiverses-programs-are-in-bin-from-the-start-and-every-caller-may-run-them.md) | Every word the shell runs is an entry of `/bin` with the manual its `--help` prints. Every caller is shown it and may run it, with no rights question, and `exec` of its path runs the word. `which` prints its path and `type` still names it a builtin. What spec 6 must hold for a program of wasiverse is stated and not built. | the ninth and tenth rulings of 2026-12-15; reverses rulings 53 and 54 |

## The order, and what waits on what

The merge of `dev` at `29591618` is before everything, since it holds `/tmp`. Part 2 is first after it: its media type and `/.agents` stand alone, and its layout is what parts 4, 11, 17 and 18 build on. Parts 3 and 8 depend on nothing else in this work and may be built beside it.

- Part 17 follows part 2's layout and carries part 2's decision 4 in its own pull request, since a face cannot refuse the old address of the trash before the new one answers.
- Part 18 follows part 2's layout.
- Part 4 follows 2 and 3: the name it serves must be kept, and a listing of many tools is one `rungs_at`.
- Part 5 follows 4, part 6 follows 5, and part 7 follows 5. Parts 6 and 7 do not depend on each other.
- Part 9 follows 8 for a script and 6 for a tool typed with options.
- Part 10 follows 5 and 8.
- Part 11 follows 4, for the served head and the rule of visibility, and the three studies its source's decision 1 names are run before it is built.
- Part 12 follows 11 and 6, and the session spec's parts 3 and 4. Part 13 follows 12.
- Part 14 follows no other part. Its first pull request is the storage's alone.
- Part 15 follows 4 for registered tools and 11 for a server's, and 13 for a server that acts as its caller.
- Part 16 follows 3 and 4, and 11 for a server's tool.
- Part 19 follows 4 for the catalogue, 8 for the machine `exec` starts, and 9 for the lookup `which` reports. It lands as one pull request, so that no commit lists a word `exec` cannot run.

Parts 2 to 10 are the core of spec 5 without a connected server, and a host can ship tools when they land. Parts 11 to 13 are the connected server. Part 14 is the smallest and is the first to move if the release is short of time. Parts 15 and 16 add to what a tool is found and linked by and change no earlier part's build. Parts 17 and 18 are the root's layout beyond the names: they touch no tool, and the trash's move is the one part of this work that changes behaviour a test on `dev` holds today.

Four things outside this work bind the order.

- **The session spec.** The saving of a tool call's cut streams in a session's folder (part 5) needs the session's handle and its folder; whichever of the two lands second wires it, and until then cut output is left in the reply. Part 7's `ctx.session` is the session's id and no handle, which the kernel binds today; what a session's guard, its turn and its shell do for a call a tool makes is decided by whichever of part 7 and the session spec lands second. The session spec's part 5 runs `session.cli` through the session's guard and leaves `session.exec` forwarded; a call of `exec` made through a session is this work's to state, in part 5.
- **The second part of spec 3.** A tool that asks (`ctx.interrupt`), `approval=True`, the identity of a waiting call and an MCP server's elicitation each need the job. They are written there, on the seams parts 5, 7 and 12 leave and name.
- **Spec 6.** A stored WebAssembly program, `python3 s.py` and every program that comes from wasiverse. Part 8 answers 126 for each until then, and part 2 lands the media type spec 6 reads. Part 19's decisions 18 to 21 bind it: a wasiverse word is an entry of `/bin`, listed by the part that can run it and where its files are in the store, with a manual wasiverse ships, and that part removes the library's `sed`.
- **A manual for each command word, in wasiverse's release.** It is specified in the wasi-python repository, and spec 6 lists no wasiverse word until it ships.

## What each part owns

A name is made by one part and read by the others.

| Part | Names it makes | What it changes that exists |
|---|---|---|
| 2 | `RESERVED_ROOT_NAMES`, `seam_address` and `face_address`, in `src/vfs/paths.py`; `media.WASM`; the four streams listed at `/dev` | the mutation grammar and the mount path rule, which refuse the seven names; a listing of the root, which gains four bare rows; every face, which refuses a path beneath a meta root; removes `AGENTS_ROOT`, `tool_path`, `skill_path` and the manifest names from `src/vfs/paths.py`; `Skill.to_entries(at=...)` |
| 3 | `rungs_at`, `SupportsRungsAt` and the answer `Rungs` | the chunked rights read of the database storage |
| 4 | `tool`, `Tool`, `add_tool`, `remove_tool`, `tools()`, the catalogue, the manual's text, the extension's exports `SHELL_BUILTINS` and `SHELL_KEYWORDS`; it declares no cap in bytes on a registered tool | the router's read path for the head `/bin` |
| 5 | `ToolError`, the `deadline=` keyword of `tool`, `TOOL_CALL_RUNG`, `TOOL_INPUT_BYTES`, `TOOL_OUTPUT_BYTES`, `TOOL_WORKERS` and the count of places a plain function is admitted by, `TOOL_CHECK_OFFLOAD_VALUES` and `TOOL_CHECK_OFFLOAD_BYTES`, and the tool thread started in `src/vfs/offload.py` | the route of `exec` for a path the kernel serves, and `capabilities()`; the row for `exec` in `VERB_RUNGS` (`src/vfs/ops.py:375`) stays `read`, which is a stored file's rung |
| 6 | the binder in `src/vfs/binding.py`, its table and its refusals, the `stdin=` keyword of `tool` | the manual of part 4, which gains a `Usage:` line and an option on each row; the lines of part 5's check, which gain the option's spelling; obligation (b) of `SupportsExec` stands |
| 7 | `ToolContext`, `AsyncToolContext`, in `src/vfs/tool_context.py`; `ctx.session` as the session's id, with no handle | `hop_budget`, which is now also the ceiling of the depth of `exec`, a count of its own that a nested call adds to and gives back (`src/vfs/base.py` and its docstring); the place of part 5's count, which a nested plain call runs under; the guide's step 8 |
| 8 | the kernel's arm for a stored file, in `src/vfs/shell/scripts.py`; the keywords `name` and `args` of `run_line`; the context variable of a running line's ceilings; `current_exec_depth()` and `exec_depth()` in `src/vfs/deadline.py` | the route of `exec` for a storage that does not declare it; `capabilities()`, which holds `exec` where a mount serves `read`; the depth of `exec`, which a script adds to for as long as it runs and which takes no hop; the name the shell's machine prints its errors under, in `crates/vfs-shell` |
| 9 | the machine's requests `Lookup` and `Execute`; the kernel's `exec_streams` and `exec_takes_input`, which a line's host alone calls, and `LINE_METHODS` in `src/vfs/ops.py` | the shell's default `PATH`, `type`, `command`, `which`, `hash`, and the command words `bash` and `sh`; the host's two tables of refused names, which now answer a miss |
| 10 | the catalogue's `callable_by(authority)` | the description of `exec` at the verbs endpoint (`src/vfs/mcp/schemas.py:122`) and the check at the start of `serve` (`src/vfs/mcp/serve.py:452`), which gains one clause, a warning for each twenty tools and one `rungs_at` |
| 11 | `add_mcp` with its keywords `list_floor_ms=`, `catalogue_bytes=`, `resource_bytes=` and `in_flight=`, `remove_mcp`, `mcp_servers`, `MCP_IN_FLIGHT`, `MCP_LIST_FLOOR_MS`, `MCP_CONNECT_MS`, `MCP_LIST_PAGES`, `MCP_DESCRIPTOR_BYTES`, `MCP_CATALOGUE_BYTES`, `MCP_RESOURCE_BYTES`, `MCP_FRAME_BYTES`, `MCP_SNAPSHOT_OFFLOAD_BYTES`, `MANIFEST_DESCRIPTION_BUDGET`, `MANIFEST_CELL_BUDGET` | the router's read path for the head `/mcp` |
| 12 | the table `vfs_call_claims` of the kernel store and its format number, `MCP_BLOCK_LIMIT`, `SavedBlock`, and the record of each posted request's answer in the owner's transport | part 11's refusal of `exec` beneath `/mcp`, the `executable` of a server's tool, part 10's `callable_by`, which gains a server's tools, the answer of part 9's `exec_streams`, which gains the saved blocks, and the session spec's `Run.saved` |
| 13 | `Credential`, `CredentialRequest`, `CredentialStore`, in `src/vfs/credentials.py`; the keywords `credentials=` and `caller_connections=` of `add_mcp`; `MCP_CALLER_CONNECTIONS`, `MCP_POOL_SNAPSHOTS`, `MCP_LIVE_CREDENTIALS`, `MCP_CALLER_IDLE_MS` | part 11's one connection a server, which is one for each caller where the host gave a store; part 11's read, which waits for a caller's first open; the order of part 12's gates on such a server; part 12's `callable_by` |
| 14 | `manifest_head` and `ManifestHead`, in `src/vfs/skills.py`; the host program `skills`, with `SKILL_PAGE`, `SKILL_HEAD_BYTES` and `SKILL_FRONTMATTER_BYTES`; `LIVE_NAME_INDEX` | the index of the live rows on `(name, path)`, with `SCHEMA_FORMAT_VERSION` moved to 40; the equality a `glob` arm rides for a whole name, with `ARM_FIXED_BINDS` at 9; the `Router` protocol of the shell; the rung of `vfs.skills` |
| 15 | `src/vfs/manual_search.py`; the constructor's `tool_embedder=` and `tool_vectors=`; the keyword `embed=` of `add_mcp`; `TOOL_REGION_BYTES`, `MCP_EMBED_MANUALS`, `MCP_EMBED_FLOOR_MS`; `lexical_stats`, exported | the fan-out of `search`, which hands `merge_ranked` one answer more for each head a search reaches; part 4's decision 15 and part 11's decision 31, where each said `search` returns no tool |
| 16 | `src/vfs/tool_edges.py`; the anchor row | the `Edge` model's check, which admits a seam address; the kernel's gate of an edge batch and its pass over a walk's answer; the storage's walk, by two rules of the seam; part 4's decision 16 |
| 17 | `trash_address` and `seam_trash_address`, in `src/vfs/paths.py` | the address of a deleted row at every face, the default path of `destroy`, the words of three refusals, and the reach of a step at a trash head; no file under `src/vfs/storage/` |
| 18 | `home_of`; the constructor's `homes=`; `owner_segment`, moved to `src/vfs/paths.py` | the rows a root storage compiles a caller's rights from, which gain one; the write path, which makes a home and closes `/home` once; `HOME` of a line (`src/vfs/shell/host.py:152`) |
| 19 | the shipped kind of entry in the catalogue; the refusal of a grant at a shipped path; one machine for one command given as words | part 4's catalogue and its listing, which merge the shell's words in; part 8's selection for `exec`; part 9's table for `which`, `type -a` and `type -P`; `capabilities()`, which always holds `exec` |

## What each part rules that its source left

- **Part 2** rules which names the root keeps, which of them is listed when nothing is served there, what a face answers at a storage's `/.vfs`, where the root storage keeps the rights of a view, and what is done about a row a root storage already holds at a view's name. The name `run` is not kept, since ruling 60 retired the path the meta-root spec reserved it for.
- **Part 3** rules where the question for many paths is made, and its name. The source took `holds_all` from the job spec's decision 18, and the job is not built. The side taken: part 3 makes it as `rungs_at`, a method that answers a mapping and nothing else, on today's chunked key-list builder; the array bind replaces the builder later with no change of name, and the job builds its own aggregate on `rungs_at`.
- **Part 4** rules what a tool's `ls -l` line and its `stat` row show, with no bytes stored and no owner, and what the source's shipped manuals become now that `/bin` holds no builtin.
- **Part 5** rules what the kernel proves before a thing it serves is run, since the kernel asks no permission map for `exec` today; the size of the executor that runs plain functions; and what a reply says when a tool's output is cut and there is no session's folder, which is the umbrella's one choice not taken.
- **Part 6** rules what connected input does for a tool with no property that takes it.
- **Part 8** rules how `env` and the descriptors other than standard input pass from a line to a script through a verb whose arguments are data, which the umbrella lists as not checked.
- **Part 9** rules the default `PATH`. The views spec set it to `/.vfs/bin` when shipped programs lived there, and `dev` has `/usr/bin:/bin` with nothing searched for. It is `/bin`, which the root's layout makes the one directory only a host can fill.
- **Part 10** rules what "something can run" means for the list at `/mcp/verbs`: a registered tool, a connected server, or any storage that keeps the executable bit.
- **Part 12** rules how an image, an audio block or an embedded resource of a server's reply reaches a `Run`, which the session spec's part 4 leaves here.
- **Part 13** rules what a server configured with no store is called with.
- **Part 15** rules where a tool's row lands in a list merged with files, which the kernel's merge decides by the words a row shares with the query; a tool that matches by meaning alone is placed after every row that shares a word, unless a host passes a reranker of its own.
- **Part 16** rules where an edge at a tool is kept: in the storage's own edge table, between two rows, with an anchor row standing for the tool.
- **Part 17** rules what `destroy /trash` empties and what becomes of a deleted row of an outer storage beneath a mount point.
- **Part 18** rules who has a home, when its directory is made and by whom, and that `/home` is closed to everyone unless a host says otherwise.
- **Part 19** rules who may run what vfs ships, which no ruling said: every caller, with no rights question, and a grant at such a path is refused. It rules that `exec` of a word's path runs the word in one machine with its words unparsed, that a builtin of bash is not listed, and that a wasiverse word is listed only where it can be run.

## Cost at the reference deployment

The multiplier is the verb call: about 150,000 a day, about 20 a second at peak. No public figure gives the share that are `exec`. Each part states its own cost against these rules, and a part that breaks one is not fit to build.

- **A call of a tool proves one rung at one path.** That is the cost of a `read`'s judgement today: no statement for the system, and one authority resolution and one posture read for a named caller. It is never a scan of the catalogue.
- **A listing of `/bin` or of a server's tools is one `rungs_at`** for each budget slice of names, whatever the number of tools, and a listing sends no request to a connected server inside its refresh floor.
- **A call leaves one row of the call log**, as every verb call does, and one policy step.
- **No lock and no transaction is held across a tool's body or a server's reply.** A tool call lasts from milliseconds to minutes. The claim before a call to a connected server is written and committed before the call is sent, and the record after it is a second commit. A design that holds a row lock or an open transaction while a function or a remote server runs is rejected here, since every caller shares the one database.
- **A plain function runs on a thread of its own, admitted by a count of places** (part 5, decision 16), and a call that finds no place waits within its deadline or is refused; it never blocks the event loop the other 20 calls a second share.
- **A connected server's connections are bounded**: one supervisor a server without part 13, and a pool bounded by a stated constant with it. The bound is a figure a host may raise and is not a cap on the number of callers.
- **A stored script adds one read of its body** and one new instance of the shell machine, and the depth of `exec`, 16 by default, bounds a script that runs a script.
- **Nothing is added to an index pass, a rebuild or a write.** A tool is no row of a storage: its name and its manual are in the process that registered it. Two parts state an exception each and cost it. Part 16 stores one empty row for each tool an edge has named, which an index pass visits and finds no text in. Part 15 makes a manual's vector off every call, by one task of the process, and stores none.
- **A shipped entry of `/bin` costs no statement.** The 49 entries of the shell's words are read from the shell's own tables when a file system is made, a listing asks rungs for a host's tools alone, and a word typed bare makes no lookup and no `exec` (part 19).
- **A view of the root costs a listing no statement.** The four rows `ls /` gains are constants (part 2), a caller's home is one row of its own compile (part 18), and a trash path is mapped by string work and routed as the live path beneath it (part 17).

## Earlier decisions this work reverses

Each part repeats its own under the template's heading. The umbrella's section "What this reverses" lists the nine reversals rulings 47 to 60 made; the parts add these.

- **The host tool admits a call at `read`** (its decision 5). Ruling 52 makes it `contribute`, and part 5 carries it.
- **`/.vfs/bin` holds shipped programs, and `cat /.vfs/bin/grep` reads a manual** (the views, decisions 1 and 3). Ruling 53 leaves only what `exec` runs, and part 4 drops the shipped entries.
- **Install by ordinary writes into a directory on `PATH`** (the views, decision 11) stands for a script, and is no longer the way a shipped program arrives. Part 9 states it.
- **Blocks saved at `/.vfs/run/<id>/<i>`** (the MCP directory). Ruling 60 retires the path, and part 12 carries the replacement.
- **`holds_all` belongs to the job spec.** Part 3 makes the question for many paths, as `rungs_at`, and leaves the job its aggregate.
- **`/.agents/tools/<name>/TOOL.md` as a tool's address.** Part 2 removes the namespace and part 4 gives a tool its path.
- **A tool's address beneath `/.vfs`**, which this plan and every part took from the views spec. The seventh ruling of 2026-12-15 puts a tool at `/bin/<name>` and a server at `/mcp/<server>`, and part 2 carries it.
- **`/.vfs` as a directory a face lists**, which landing 1 of the meta-root spec began and part 2 was first written to finish. The same ruling keeps it for the seam alone.
- **The trash of each mount at that mount's own `/.vfs/trash`**, on `dev`. Part 17 moves the address a face takes and leaves the row where it is.
- **Ruling 53 of 2026-12-06, "`/.vfs/bin` holds only what `exec` runs"**, and with it "a command word of the shell is at no path" in this plan and in parts 4 and 9 as first written. The ninth ruling of 2026-12-15 lists every word of the shell in `/bin`, and part 19 carries it. A word is still a builtin, and a file never takes its place.
- **Ruling 54, `jq` built into the shell.** The tenth ruling of 2026-12-15 takes `jq` and `sed` from wasiverse. The `jq` spec of 2026-12-06 is not built.
- **A constructor that takes tools**, in the host-tool spec's batch and in part 4's `tools=` as first written. The eighth ruling of 2026-12-15 leaves `add_tool` as the one way a tool is added, and part 4's decision 6 carries it.
- **"`search` returns no tool"** and **"a mutation at a tool's path is `vfs.invalid`"**, in parts 4 and 11 as first written. The fifth and sixth rulings reverse them, for `search` and for the edge verbs alone, and parts 15 and 16 carry them.

## What is left out, and where it goes

- `ctx.interrupt`, `approval=True`, the identity of a waiting call by `version=`, and an MCP server's elicitation: the second part of spec 3.
- A stored WebAssembly program, the language guests and every wasiverse program: spec 6, bound by part 19's decisions 18 to 21.
- A manual for each command word of wasiverse: a spec of the wasi-python repository, which this work asks for and does not write.
- `jq` and `sed` as programs of wasiverse, by the tenth ruling of 2026-12-15: spec 6.
- A manual printed by each builtin, which the umbrella's choice 1 names as work ruling 53 leaves. It is the shell's and is on `dev`: `NAME --help`, `help NAME` and `man NAME` print it (`src/vfs/shell/manuals.py:1-10`). No part of this work changes a manual's text; part 19 serves the same text at the word's path in `/bin`.
- A request key for `exec`: ruling 56 leaves it out of 0.1.0.
- A tool that is another framework's object: ruling 68.
- A bare name on the default `PATH` for a connected server's tool. The MCP directory's choice 1 keeps the full path and lets a caller add the server's `tools` directory to its own `PATH`; part 11 carries it.
- Anything served at `/proc`, the mount table first. Part 2 keeps the name and serves nothing there.
- A directory for a group, a quota on a home, and what is done with a home whose owner no longer calls: a host's, by part 18's decision 10.
- A `destroy` that empties the trash of every mount in one call: part 17's choice 1.

## Choices to confirm

Each is put once, with the side this plan takes. The first three are the ones [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) list for spec 5.

1. **Per-principal credentials for a connected server.** Ruled on 2026-12-15: the host decides how each caller's credential is kept and how it is used to call a server. vfs defines the protocol the host's store follows, `CredentialStore`, and stores no credential. The store is asked on each call with the call's authority and the server's resource, so a host designs it around its principals, its actors and the server a credential is for, and it is told when the server refuses a credential it returned. A server connected with one credential and no store is called with that one. The side not taken is that vfs stores a credential for each principal, which makes vfs a secret store. Part 13 carries it.
2. **Whether the run record's status document is kept.** The side taken: it is not. The line's row in the call log holds its text, and each `exec` a line makes leaves a row whose parent is the line's.
3. **What a tool call's reply says when its blocks are cut and there is no session's folder.** The side taken: the blocks stay in the reply, the wire adapter's budgets decide what is cut, and the marker says that nothing was saved, as a line's does.
4. **How a block that is no text reaches a `Run`.** The side taken, for part 12 to prove or change: a text block is written to standard output; any other block is saved as a normal file in the session's folder and standard output holds one line naming its path and media type; with no session the line names the block's media type and size and says it was not kept.
5. **Whether skills are in 0.1.0.** Ruled on 2026-12-15: no view is served. A skill is a directory with a well-formed `SKILL.md`, and a command of the shell lists the skills a caller may read. That command is part 14, last, and it is the first part to move after the release if time is short.
6. **Whether ranked search over the tool catalogue is in 0.1.0.** Ruled on 2026-12-15: it is. `search` returns a tool beside a file with a path or without one, `grep` and `glob` find a tool when scoped to a tool directory, a manual is ranked by its words and its vectors, and an edge may name a tool. Parts 15 and 16 carry it. The side this plan first took was that it is not.
7. **The question for many paths is made by part 3 and not by the job, and is named `rungs_at`.** The side taken: part 3, under that name; part 3's own choice 1 gives the other side.
8. **The default `PATH` of a line.** The side taken, for part 9: `/bin` alone, the one directory only a host and vfs itself can fill, so a registered tool is found by its bare name and no file a caller planted runs for whoever types its name.
9. **Whether `/bin` and `/mcp` are listed when they are empty.** A skills directory was the third and is no directory since the ruling of 2026-12-15. The side taken: each is a directory of the root on every file system and is empty when nothing is registered, connected or configured, so `ls /bin` never answers an error and a `PATH` never names a directory that is missing. The other side lists a head only while it holds something, and `ls /` then differs from one file system to the next. It is part 2's choice 2.
10. **How the root is laid out.** Ruled on 2026-12-15: with Unix names at the root, and with `/.vfs` shown at no face. Part 2 records the two layouts not taken, everything beneath `/.vfs` and everything beneath one visible `/system`, and carries nine choices of its own beneath the ruling: whether `/proc` is kept and listed, what a face answers at the old address, where a view's grants are stored, what `/dev` answers outside a line, and whether a host is told where to put its mounts among them.
11. **Whether the trash is one view, and whether a caller has a home, in this work.** Ruled on 2026-12-15 with the layout: both are, as parts 17 and 18. Each stands apart from the tool parts and can be built after them. Part 17 changes behaviour that tests on `dev` hold, and part 18 waits on a measurement of what many single-file grants cost a caller.
12. **Who may run what vfs ships.** The ninth ruling lists the shell's words and did not say who is shown them. The side taken, for part 19: every caller, with no rights question, so that a host that closes its root hides its own tools and leaves every caller the shell. The other side gives a shipped entry the rungs of a host's tool, one rule for the whole of `/bin`, and a host that closes its root must then open `/bin` to give `sed` back.
13. **Where a program of wasiverse is listed.** The side taken, for spec 6: where its files are in the store the file system reads, and no verb call fetches one. The other sides list every word of the catalogue and refuse the run of an absent one, or fetch at the first `exec`.

## Not checked

- Parts 2 to 14 were each written, reviewed once with the verdict "Not yet", and answered in their text; none was reviewed again. Parts 15 to 18, the layout half of part 2, and every address changed on 2026-12-15 in parts 3 to 16 have not been reviewed at all.
- `dev` at `29591618` is not merged into the work branch. Every probe of this directory ran on `src/` as it stood at `c279eb26`.
- The measurement of a caller who holds many single-file grants had not reported when this was written, so nothing here or in part 18 rests on its result.
- The three studies the MCP directory's decision 1 puts before any build were not run: one owner of a connection on real stdio and streamable HTTP, on two Python versions, counting what a cancelled request and a killed server leave; a census of three or four real servers' catalogues against the binding rules; and negotiation with a server of an older protocol version and with one that keeps a session id.
- The share of verb calls that are `exec` is not known, and nothing here measured the cost of a call in counted statements.
- Nothing of the design was prototyped. The probe shows what `dev` answers today and nothing about what is planned.
- The session branch was read at `840e4a40`, where its part 3 is in progress. A change to its part 4, decision 14, or to how a handle carries its folder changes parts 5, 7 and 12.
- The sizes the ten specs give for spec 5, a core of 8 agent-weeks and 11 in full, were not divided among the parts.
- Part 19 has not been reviewed, and parts 4 and 9 as amended for it have not been reviewed again.
- wasiverse was read in its documents, its manifest and its reviews at `923fbb2a` of the branch `wasiverse-build`. None of its code was read, nothing of it was run, and the five commits after its last independent review were not checked against that review.
- No spec review was run on this plan.

## One line

A tool is a path beneath `/bin` or `/mcp` whose name needs `list`, whose manual needs `read` and whose call needs `contribute`; `exec` runs it, and a stored script, as the caller; the root is laid out as a Unix machine's and behaves as a shared drive; every word the shell runs, and every program of wasiverse once it can be run, is in `/bin` beside a host's tools and is every caller's to run; and the work is cut into nineteen parts, of which the root's names come first.
