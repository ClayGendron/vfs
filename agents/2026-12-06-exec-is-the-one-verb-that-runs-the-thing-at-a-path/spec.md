# `exec` is the one verb that runs the thing at a path, the shell calls it like any other verb, and whoever serves the path runs it

A draft, written on 2026-12-06 from rulings of that day. It is not reviewed, and nothing is built. The facts were read and probed on the branch `the-rulings-of-2026-12-05-are-written-into-their-specs`, built on `dev` at `64179203`, and in [the memo of that day](research/2026-12-06-one-call-runs-every-kind-of-program-in-unix-and-a-separate-right-exists-only-where-someone-else-runs-the-code.md) and its four studies. It is short on purpose: it states the rulings, the decisions taken to carry them, what they reverse and the choices they leave, and it is written out in full before it is reviewed. It rules roadmap decision D63 and choice 2 of [the wire-adapter spec](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), which held the verb `run` for a session of its own.

The first cut, the rename of `run` to `exec` with words, input, a directory, an environment, two streams and an exit status for a path a mounted storage serves, is specified in [its own spec](../2026-12-06-run-is-renamed-exec-and-takes-words-and-input/spec.md).

## The outcome wanted

One verb runs the thing at a path, whatever kind of thing it is.

```python
fs.exec("/work/report.sh", ["2026"])                        # a script with the executable bit
fs.exec("/work/bin/upper.wasm", stdin=b"hi")                # a stored WebAssembly program
fs.exec("/.vfs/bin/word_count", ["--text", "two words"])    # a host tool
fs.exec("/.vfs/mcp/maps/tools/geocode", ["--q", "Paris"])   # a tool of a connected MCP server
```

The line `cat notes.txt | word_count > out.txt` makes three verb calls as its caller: `read`, then `exec("/.vfs/bin/word_count", [], stdin=...)` once the shell has found the name on `PATH`, then `write`. A caller who holds `read` at `/.vfs/bin/word_count` reads its manual and is refused its run; a caller who holds `contribute` there runs it. `fs.grep` is not reached through `exec`, and neither is `sort`.

## The rulings

All of 2026-12-06.

1. **The verbs are the file system API, and a command word in a line is not a program.** `grep` is a verb. In a line, a command word is a spelling of a verb (`cat` for `read`, `grep -r` for `grep`, `search`) or a text utility of the shell (`sort`, `head`), and neither is at a path or run by a verb. This corrected a first design that counted "shipped programs" as a kind to be run.
2. **Four kinds of thing are executed, and one design accounts for all four, following Linux, Unix and Plan 9:** a script with the executable bit, a stored WebAssembly program or language guest, a host tool, and a tool of a connected MCP server. The drafts before this reached the last two through `run` and left the first two to the shell alone.
3. **One verb runs all four. It is a verb that the shell calls like every other verb, and whoever serves the path runs it.** The first wording offered, a call "beside `cli`, above the verbs" that no storage serves, was turned down: the new call is a verb the shell calls like all the others. The sides not taken: two verbs, one for what runs as the caller and one for a tool; no verb, with everything typed in a line; and no verb, with a tool called by writes to a control file as Plan 9 drives a service.
4. **The verb is named `exec`.** `run` and `call` were offered and not taken.
5. **`exec` takes words, and a typed object is sugar.** Words are the one native shape, so every kind is reached the same way from Python and from a line. A tool's schema is its option grammar: the words are parsed against it into the typed object before the tool runs. `arguments={...}` is the same call as `--json '{...}'`. Words alone, and an object for a tool with words for the rest, were offered and not taken.
6. **Calling a host tool or an MCP server's tool needs `contribute` at the tool's own path.** `list` shows the tool's name and `read` shows its manual. A script and a stored program run as the caller and need `read` and the executable bit. `read` as enough to call, which the drafts held, and a new right outside the ladder were offered and not taken.
7. **`/.vfs/bin` holds only what `exec` runs.** It lists the host's tools and anything else `exec` can run by name. A spelling of a verb and a text utility are builtins of the shell: `type grep` answers "grep is a shell builtin", as bash answers for `cd`, and the builtin's own `--help`, or `help NAME`, prints its manual. A manual file for every command word, and a second served directory for the builtins' manuals, were offered and not taken.
8. **A filter every vfs wants is built into the shell, and `jq` is built in for 0.1.0.** The test given with the recommendation: a thing is built in when it needs only its words and its input, when every vfs wants the same one, and when vfs can carry it; it is kept apart, behind `exec`, when it lends authority, belongs to one deployment or one caller, brings its own runtime or must be replaceable as a file. Building `jq` in after 0.1.0, and keeping it a stored program for 0.2, were offered and not taken. The work is [a spec of its own](../2026-12-06-jq-is-built-into-the-shell-as-a-filter-every-line-can-use/spec.md).
9. **A mounted storage may serve `exec` for its own paths.** The protocol `SupportsRun` stays, renamed, with words and input. Deleting it, and deleting it until a storage needs it, were offered and not taken.
10. **A call of `exec` sent twice runs twice, for now.** `exec` takes no request key in 0.1.0, as `cli` takes none, and the documentation says so. A call to an MCP server keeps its claim (ruling 32 of the write-up), so a call whose outcome is unknown is recorded as in doubt. An optional key whose repeat returns the first result, and a key handed through to the tool, were offered and not taken; a key is additive.
11. **`exec` is listed with the verbs served over MCP.** It is a verb, and the list at `/mcp/verbs` holds it where the served file system can run something (ruling 29 of the write-up).
12. **No mark lets `read` admit a tool's call.** A tool that only reads is called at `contribute` like any other. A mark by which a host lowers one tool's rung to `read` was offered and not taken.
13. **The executable bit is asked for only when the file itself is the command.** `./s.py` and `exec("/work/s.py")` need `read` and the bit. `python3 s.py` and `bash s.sh` need `read` alone, as on Linux, where a script with no executable bit ran as `sh s.sh` and was refused as `./s.sh` (run on 2026-12-06, the first study). The reason given: an agent writes a file and then types `python3 script.py` with no `chmod` between, and the bit is a mark that a file is meant to be run, not a wall, since a script runs as the caller.
14. **`/.vfs/run` is retired, and of the run record only the claim stays.** The blocks a tool call returns follow the rule for a line's clipped output: with a session they are normal files in `/tmp/<session id>/output/`, and with no session the caller has them in the reply and nothing is saved. No second place for saved output is kept, with tables, a quota and an expiry of its own. What stays is the claim written before a call to a connected MCP server, so that a call whose outcome is unknown is recorded as in doubt (ruling 32 of the write-up).

## Builds on

- **The prior art, read in the memo.** Unix, Linux and Plan 9 run every kind of program through one call that takes a path and words, with the kind decided inside by a table of handlers and the shell as the call's client. A right to run that is separate from the right to read exists only where a server runs the code. Every agent tool system studied has one generic call, and a call made from inside a code or shell door goes back through it.
- **The shell, built.** The shell machine starts a command by one request to its host that carries a name, the argument words, the working directory and a key, and is answered with two streams and a status (`src/vfs/shell/host.py:561`). `exec` is that convention made a verb and keyed on a path.
- **A verb a storage does not serve itself, specified and not built.** [Its spec](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md), decision 3: a storage's own declaration is preferred, and where there is none the kernel composes the verb from the storage's file operations.
- **The host tool, the tools directory and the MCP directory, specified and not built.** [The host-tool spec](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) supplies registration, the manual, the table that binds words to a schema (its decisions 6 to 8), the injected handle that acts as the caller, and the conversion of a return value to output. [The MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md) supplies the remote call and its claim. Both are written against `run` and are changed as said under "What this reverses".
- **The executable bit, specified and not built.** [Its spec](../2026-11-22-a-file-carries-its-executable-bit/spec.md): one stored bit, with read and write shown from rights.
- **The policy step and the action log, specified and not built.** A run of a tool is one step and leaves one row ([the policy spec](../2026-11-22-a-policy-judges-each-step/spec.md), `RunStep`; [the action log](../2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/spec.md), decisions 2 and 11).

## What the code does today

`run(path, *, arguments=None, authority=None)` is a routed verb, alone in `EXEC_OPS`, with the rung `read` (`src/vfs/ops.py:100`, `:184`; `src/vfs/base.py:1812`). Run on 2026-12-06 through the public API: on a default file system it answered `vfs.unsupported` at every path to every caller; with a storage that serves it mounted and the root posture at `none`, a named caller with no grant and a caller with no name each ran the tool, since the storage that holds a path judges it. In a line, `PATH` is set and never searched, `/.vfs/bin` does not exist, a stored script in command position answers 127, and `chmod` and `bash` are not found. The probes are under [research/probes/](research/probes/).

## Decisions

Each is taken to carry a ruling and is confirmed or changed when the spec is written out.

1. **The signature.** `exec(path, args=(), *, arguments=None, stdin=None, cwd="/", env=None, authority=None)` on the four faces. `path` is a full path and is never searched for: name search is the shell's. `args` is a sequence of strings and does not hold the program's own name. `stdin=None` means not connected and `b""` means connected and empty. The result holds what was written to the two streams and an exit status, as a line's result does.
2. **`exec` takes the place of `run` in the verb list.** It is gated, it is one step for a policy, and it leaves one row in the action log, whose parent is the line's row when a line made the call. `run`, `EXEC_OPS` as named, `RunStep` and the row of `PARAMS` are renamed with it.
3. **Whoever serves the path runs it.**

| The path is | What runs it |
|---|---|
| `/.vfs/bin/<tool>` | the tools directory, which binds the words and calls the host's function |
| `/.vfs/mcp/<server>/tools/<tool>` | the MCP directory, which binds the words and sends the call to the server |
| a path on a storage that declares `exec` | that storage; `SupportsRun` is renamed and given the words and the input |
| a stored file on any other storage | the kernel, which reads the file with `read` as the caller and runs it as the caller |

4. **A stored file is run by its kind, read from its first bytes.** It must carry the executable bit, and one without it answers 126. A first line of `#!/bin/bash`, `#!/bin/sh` or `#!/usr/bin/env bash`, or no `#!` line, starts a new shell on the file's text as the same caller, as the executable-bit spec's decision 5 describes. The WebAssembly magic number starts the stored-program host where it is installed. An interpreter named by `#!` that this process does not hold answers 126 with bash's "bad interpreter". The existing hop budget bounds a script that runs a script.
5. **Authority comes from the final thing run, and only the host's registration lends any.** A script or a stored program runs as the caller and can only call verbs as the caller, `exec` included. Nothing a caller stores selects the host's authority. A tool's body runs as host code or on a remote server, and it reaches vfs only through the handle that acts as the caller (the host-tool spec, decision 10).
6. **Rights are proven before anything of the tool is shown.** For a stored file: `read` at the path, then the bit. For a tool: `contribute` at its path. A name the caller cannot list answers as a name that does not exist, 127; a tool listed or readable and held below `contribute` answers `vfs.permission_denied`, 126; `--help` and a `read` of the manual need `read` and run nothing. The proof is the root binding's, as the host-tool spec's decision 5 has it, with the rung changed.
7. **Words are bound to a tool's schema by the host-tool spec's table, and the policy is handed the parsed object.** `arguments={...}` is accepted for a thing that has a schema and is `vfs.invalid` for one that has none; given with `args`, it is `vfs.invalid`. A stored file is handed its words as they are.
8. **In a line, a command word that is not a function, a builtin, a spelling of a verb or a text utility is found on `PATH` and started by one call of `exec`, as the line's caller.** A word that holds a slash is run at that path. So `./s.sh` is a call of `exec`.
9. **The statuses are the shell's.** 127 for nothing found, 126 for found and not run, 2 for words the thing's grammar refuses, 124 for a deadline and 137 for a spent budget.

## What this reverses

- **The retirement of `run`, and the lean that kept it.** Archived specs 167 and 170 deleted `run` and `SupportsRun` for an argv form of `cli` and a private door (roadmap K9, criterion 1). D63 kept `run` as "the one verb that runs a tool". Ruling 3 keeps one public verb, renames it, and widens it from a tool to every kind that is executed; a storage's protocol for it stays, renamed.
- **The host-tool spec.** Its title and decision 4 name `run` and give it `arguments` as its one shape, with name search and flag binding in the shell; under rulings 4 and 5 the verb is `exec`, words are its native shape and the binding is done behind the verb. Its decision 4 refuses a shipped manual passed to `run`; under ruling 1 a spelling of a verb or a text utility is at no path that `exec` runs. Its decision 5 admits a call at `read`; under ruling 6 a call needs `contribute`.
- **The catalogue-posture spec.** [Its](../2026-11-25-a-catalogue-posture-decides-who-may-see-and-who-may-call-a-tool/spec.md) one line, "`read` admits its call", and its choice 1 are ruled again by ruling 6: `read` admits the manual and `contribute` the call. Its startup check on serving a tool that a caller with no name could run stands, read at the new rung.
- **The executable-bit spec.** Its decision 5 ends "Running a script as bash text inside the line is not the `run` verb, which runs a tool". Under ruling 3 a script in command position is a call of `exec`.
- **The roadmap's table of kinds.** Domain G gates a host tool and an MCP tool by `read` and lists "verb builtin" and "text program" among the kinds of tool. Rulings 1 and 6 change both.
- **D64, in part, and the program-directory spec.** D64 made `/.vfs/bin` one directory for the shipped programs and the host's tools, and [the program-directory spec](../2026-11-25-the-router-serves-the-program-and-skill-views-and-resolves-a-name-by-the-index/spec.md) has `cat /.vfs/bin/grep` read a shipped manual and `command -v grep` print `/.vfs/bin/grep`. Under ruling 7 the directory holds only what `exec` runs, `grep` is a builtin, and its manual is printed by the builtin.
- **The run record and its path.** [The MCP directory spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md) saves the blocks a tool call returns at `/.vfs/run/<id>/<i>`, owned by the caller, with a quota and an expiry; [the run-record spec](../2026-11-25-every-shell-call-leaves-a-run-record-as-rows-in-the-root-bindings-storage/spec.md) and roadmap story T2 design the store behind it; and [the meta-root spec](../2026-11-25-the-meta-root-is-synthesized-and-refuses-every-write-beneath-it/spec.md) reserves the head `run` under `/.vfs`. Under ruling 14 the path and the store are retired and saved blocks are normal files in the session's folder. Eighteen specs name the run record or its path, and each is read again when it is next opened.
- **D34 and T6, for `jq`.** They leave `jq` out of 0.1.0 and plan it for 0.2 as a stored program. Ruling 8 builds it into the shell for 0.1.0.
- **The words "program" in the shell reference.** `documentation/reference/shell.md` lists `grep`, `find` and the verbs with no Unix name under "The Programs". Under ruling 1 they are spellings of verbs.

## Cost

- **A call of `exec` from a line** is one `stat` for each directory of `PATH` searched until the name is found, one gated call, one policy step and one log row. A spelling of a verb or a text utility costs none of these beyond the verb it calls. At the reference deployment's 150,000 verb calls a day the share that are `exec` is not known; the code-mode memo found single tool calls gain nothing from a line, so a tool is called directly at least as often as it is typed.
- **A stored file** adds one `read` of its body and, for a script, a new instance of the shell machine.
- **The proof of a tool's rung** is the host-tool spec's cost section unchanged: one authority resolution and one posture read of four keys for a named caller, none for the system.

## Not checked

- What `exec` costs in counted statements beside a builtin, and what share of calls it is.
- How `env` and the descriptors other than standard input pass from a line to a script, which the executable-bit spec's decision 5 requires, through a verb whose arguments are data.
- Whether `contribute` at a path where nothing can be written reads oddly in `grants` and in the shell's `ls -l`, and what a grant of `contribute` at the root then lends: every tool, to every writer.
- What a tool of an MCP server does with connected input, since no tool call carries bytes (the memo, section 4); the host-tool spec's decision 8 binds it to a property or refuses it.
- Whether a storage that declares `exec` can be told apart from one that lies, and what the derived-verb spec's rule against a retry by derivation means for a stored script on such a storage.
- Nothing of the design was prototyped.

## Choices to confirm

1. **What `/.vfs/bin` holds.** Ruled on 2026-12-06, as ruling 7: only what `exec` runs. It leaves one piece of work, since a builtin has no manual anywhere today: run on that day, `search --help` printed its usage, and `grep --help`, `cat --help` and `sort --help` were each refused as an unknown option, `help` answered "not supported in this shell", and `type grep` printed `/usr/bin/grep`.
2. **A filter every vfs wants is built into the shell, and `jq` is one.** Ruled on 2026-12-06, as ruling 8.
3. **A storage may serve `exec` itself.** Ruled on 2026-12-06, as ruling 9.
4. **A call of `exec` sent twice.** Ruled on 2026-12-06, as ruling 10: it runs twice, for now.
5. **The executable bit is asked for by `exec` alone, or also by a guest that is handed a file.** Ruled on 2026-12-06, as ruling 13: by `exec` alone. Linux added a check so that `./s.sh` and `sh s.sh` can answer alike; it is not taken.
6. **Whether `exec` is listed at `/mcp/verbs`.** Ruled on 2026-12-06, as ruling 11: it is.
7. **A tool that only reads.** Ruled on 2026-12-06, as ruling 12: no mark.
8. **What is left of the run record.** Ruled on 2026-12-06, as ruling 14: the claim alone, and `/.vfs/run` is retired. Read from that ruling and to confirm: the status document that named the program behind each stage of a pipeline is not kept, since the line's row in the action log holds its text and each `exec` a line makes leaves a row whose parent is the line's.
9. **Where a tool call's blocks go when no session's folder can take them and the reply cannot hold them.** Not taken. Ruling 14 leaves them in the reply; the wire-adapter's budgets then decide what is cut, and the marker says that nothing was saved, as a line's does (ruling 46).

## One line

`exec` runs the thing at a path, be it a script, a stored program, a host tool or an MCP server's tool; it takes words, the shell calls it like any other verb, whoever serves the path runs it, and only a tool, which lends an authority that is not the caller's, needs more than `read`.
