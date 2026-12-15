# A served vfs lists `exec`, and `serve` names the tools a caller with no name could call

A draft, written on 2026-12-15 against `dev` at `c279eb26`. It is not reviewed and not built. It is part 10 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from ruling 11 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which is ruling 57 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), and from decisions 3 and 4 of [the catalogue posture spec](../2026-11-25-a-catalogue-posture-decides-who-may-see-and-who-may-call-a-tool/spec.md), of which the check at the start of a served vfs stands and the rung does not. [A probe](probes/part_10_what_serve_refuses_today_and_what_the_verbs_endpoint_lists.py) was run on `dev` for the facts below, and [its output](probes/part_10_output.md) is beside it.

## The outcome wanted

An agent that reaches vfs over MCP runs a tool or a stored script with the same verb a Python caller uses, and a host is never surprised by who may call a tool.

- The verbs endpoint, `/mcp/verbs`, lists `exec` wherever the served file system can run something.
- The description of `exec` tells an agent where tools are listed and how to read a tool's manual.
- `serve` does not start while a caller with no name could call a registered tool, unless the host passed `allow_open=True`.
- The refusal, and the warning that takes its place under `allow_open=True`, name each tool such a caller could call.

## Builds on

- **vfs served over MCP**, on `dev`: the two endpoints, the list of verbs made from `AGENT_OPS & fs.capabilities()`, and the check of open postures before either transport starts (`src/vfs/mcp/serve.py:232`, `:324`, `:452-471`).
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: a call of a tool needs `contribute` at its path, and `capabilities()` holds `exec` while a tool is registered. This part is built after it.
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: `capabilities()` holds `exec` wherever a mount serves `read` and does not mask it.
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`, the rung one caller holds at many paths.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the names registered, read from the catalogue.

## Terms

- **A caller with no name**: the anonymous authority, `Authority.anonymous()`. It holds what the everyone posture gives and no grant.
- **An open posture**: a prefix whose posture lets everyone add, contribute or write, as `open_mounts` reports it (`src/vfs/base.py:738-756`).
- **The verbs endpoint**: `/mcp/verbs`, which serves one MCP tool for each verb the file system can answer.
- **The allowlist**: the `tools=` setting of a transport, a collection of verb names.

## What the code does today

Each fact is cited at `c279eb26`, or was run that day by the probe.

- **The verbs endpoint lists `exec` only when the capabilities hold it.** `verb_tools` lists `AGENT_OPS & capabilities`, less what an allowlist leaves out (`src/vfs/mcp/schemas.py:236-247`). Run: `exec` is in `AGENT_OPS`, a default file system's capabilities do not hold it, and 22 tools were listed; with `exec` added to the capabilities, 23 were.
- **`exec` has its MCP shape already.** Run: its input holds `path`, `args`, `arguments`, `stdin`, `cwd` and `env`, with `path` required and `stdin` as base64 text. Its annotations say it is not read-only, may destroy, and reaches an open world (`schemas.py:214-215`). Its description is "Execute a registered capability or executable at `path` with optional `arguments`, `stdin`, and `env`" (`schemas.py:122`).
- **`serve` refuses an open posture before either transport starts.** `_check_open_postures` asks `open_mounts`, raises `ValueError` naming each mount and prefix, and under `allow_open=True` logs one `WARNING` for each mount instead (`serve.py:452-471`).
- **`open_mounts` reports every prefix whose posture lets everyone add, contribute or write**, on every mount, whatever is stored beneath it.
- **Every posture that gives a caller with no name `contribute` at a tool's path is an open posture today.** Run, on eight file systems:

    | The postures | A caller with no name holds `contribute` at `/.vfs/bin/publish` | `open_mounts` reports |
    |---|---|---|
    | none set, a default file system | yes | `/` at `read_write` |
    | `/` at `read` | no | nothing |
    | `/` at `read`, `/.vfs/bin` at `contribute` | yes | `/.vfs/bin` at `contribute` |
    | `/` at `read`, the tool's path at `contribute` | yes | the tool's path at `contribute` |
    | `/` at `read`, the tool's path at `add` | no | the tool's path at `add` |
    | `/` at `read`, `/.vfs` at `read_write` | yes | `/.vfs` at `read_write` |
    | `/` at `contribute`, `/.vfs/bin` at `read` | no | `/` at `contribute` |
    | `/` at `none`, the tool's path at `read` | no | nothing |

- **No tool is registered on `dev`**, so nothing the check says names one.

## The problem

Two things change when a tool can be called over the wire.

The verbs endpoint is what a host serves to an agent that is given structured verbs. If `exec` is absent there, a tool a host registered cannot be called by that agent at all. If it is present, the endpoint can run things, which it could not before.

A tool is host code. It can act outside the file system: send a message, start a deployment. A posture that lets everyone write a file is a risk the host can see in its files; the same posture now lets anyone call every tool. The catalogue posture spec asked for a check at the start for this, at the rung `read`. The rung is now `contribute`, and the check that exists already refuses from `add`.

## Decisions

### The list at the verbs endpoint

1. **`exec` is listed at the verbs endpoint wherever `capabilities()` holds it.** No rule is added to `verb_tools`. By parts 5 and 8 the capabilities hold `exec` while a tool is registered, or a mount serves `read`, and `exec` is not masked; so a served file system with one ordinary mount lists it. Reason: ruling 57; and the plan's question of what "something can run" means is answered by the capabilities, which are the one place that says what the kernel can answer.
2. **A host keeps `exec` off the endpoint by the allowlist, or off the file system by a mask.** `tools=` that does not name `exec` leaves it unlisted and uncallable at the endpoint. A root mounted with `deny_ops=["exec"]` runs nothing for anyone. Reason: both exist today and are the two ways a host narrows what is served.
3. **The verbs endpoint can run a stored script, and the documentation says so.** A caller who may read a file that carries the bit may run it through `exec`, as itself. A host that served the verbs endpoint in order to serve no shell leaves `exec` out of `tools=`. Reason: the change is real, and a host must be able to see it. It is choice 1.
4. **The description of `exec` says what it runs and how a tool is found.** It becomes: "Run the thing at `path`: a tool listed under `/.vfs/bin`, or a stored file that carries the executable bit. `ls /.vfs/bin` lists the tools, and `read` of a tool's path is its manual. `args` are the words handed to it; `arguments` is one object for a tool, in place of words." Reason: the description is what an agent reads before its first call, and the old one names "a registered capability", which is no term of vfs.
5. **The shape, the annotations and the reply of `exec` at the endpoint are as today.** `stdin` is base64 text, the answer is a `Run`, and the wire's budgets cut what a reply holds. Reason: the verb's wire shape was landed with the verb.
6. **A call over the wire is judged as any call.** Each request runs under its own authority, and `exec` proves that authority's rung by part 5 or part 8. The list shows `exec` to every caller the endpoint admits; whether a call runs is decided at the call.

### The check at the start

7. **No second check of rights is added.** A call of a tool needs `contribute` at its path. A caller with no name holds `contribute` only through a posture, and a posture of `add` or more at any prefix is already an open posture that `serve` refuses. So every file system on which a caller with no name could call a tool is refused today, without `allow_open=True`. Reason: run, on the eight file systems above; the catalogue posture spec's own check was needed because the rung was `read`, which the existing check does not refuse.
8. **The refusal names the tools a caller with no name could call.** Where the check finds an open posture and tools are registered, it asks the root storage one `rungs_at` of the registered tools' paths, as the anonymous authority, and reads the names held at `contribute` or above. The `ValueError` then ends with one more clause: "a caller with no name could call: `/.vfs/bin/publish`, ...". Reason: "anonymously writable mount" does not say that a deployment tool is open, and the host reads this message once.
9. **Under `allow_open=True` the same names are logged, in one `WARNING` of their own on `vfs.mcp`.** It is logged after the warnings for the mounts and before either transport starts. Reason: `allow_open=True` is consent to what the warning says, and consent to open files is not consent to open tools unless the tools are named.
10. **The names are bounded in the message and never in the check.** The message holds the first 20 names in order and the count of the rest. The check reads every registered name. Reason: a message of 10,000 names is read by nobody, and a check that stopped at 20 would miss the 21st.
11. **The check is skipped where it has nothing to say.** With no open posture, or no tool registered, no `rungs_at` is asked.
12. **A root storage that cannot answer `rungs_at` is reported as unverified.** Where tools are registered and the root storage does not declare `rungs_at`, the message says the tools could not be checked. A `rungs_at` that fails raises `RuntimeError` naming the root mount, with or without `allow_open`, as a failed inspection of a mount does today. Reason: an inspection that failed is not an inspection that found nothing.
13. **The names are read once.** A tool registered while the check runs, or after it, is not named, and nothing is checked again. After the start, a registration and a change of posture each take effect at the next call, as part 5 has it. Reason: the check is a warning to the host at one moment and never a grant or a refusal of a call.
14. **The check is the same for both transports and takes no account of the transport's credentials.** A stdio transport and an HTTP transport that admits no caller without a token are checked alike. Reason: the catalogue posture spec's decision 3; a posture outlives the transport it was first served on.
15. **A stored script is not part of the check.** A caller with no name who may read a file with the bit may run it, as itself, with the rights it holds, under the budgets a line has. Reason: a script lends its caller nothing, by part 8; what such a caller can do with `exec` it can do with the verbs one by one.
16. **A storage that declares `exec` is not looked into.** It judges its callers itself, and the check does not know what it serves.

## Cost

- **The list** costs nothing more: it reads the capabilities, as today.
- **A call of `exec` over the wire** costs what parts 5 and 8 give, and one reply.
- **The check at the start** runs once for each start of `serve`. With `N` tools registered and an open posture found, it is one `rungs_at` of `N` paths, which part 3 gives as one statement for each budget slice of `N + 3` posture keys: one statement for 10,000 tools on Postgres. With no open posture it is nothing.
- **Nothing is added to a verb call, a write, an index pass or a rebuild**, and no lock is taken.

## Left as it is

- **`open_mounts`, `allow_open` and the words of the refusal for an open mount.** One clause and one warning are added.
- **`verb_tools`**, and how a transport's allowlist narrows it.
- **The `/mcp` endpoint**, which serves `cli` alone.
- **The refusal of a router whose default authority is the system.**
- **Who may see `exec` in the list.** Every caller the endpoint admits sees every listed verb, as today.

## Tests

Each is written and seen failing before the code.

- `tests/mcp/test_schemas.py::test_exec_is_listed_where_the_capabilities_hold_it`: listed for a file system with one mount that serves `read`; not listed with `deny_ops=["exec"]` on that mount; not listed where `tools=` leaves it out, and a call of it there is refused as an unknown tool.
- `tests/mcp/test_schemas.py::test_the_description_of_exec_names_the_tools_directory`: the text of decision 4.
- `tests/mcp/test_serve.py::test_a_served_exec_runs_a_stored_script_as_the_request_authority`: over the wire, a script run by a caller who may read it answers its streams and its status; the same call by a caller below `read` answers as a missing path does; `stdin` sent as base64 reaches the script.
- `tests/mcp/test_serve.py::test_a_served_exec_calls_a_tool_at_contribute`: a caller at `read` is refused, 126, and one at `contribute` runs the function once. It waits on part 5 and is marked so.
- `tests/mcp/test_serve.py::test_serve_refuses_each_posture_that_lets_a_nameless_caller_call_a_tool`: the eight file systems of the table, each with a tool registered: `serve` raises before either transport starts for exactly the rows `open_mounts` reports, and the message names the tool for exactly the rows where the caller holds `contribute`.
- `tests/mcp/test_serve.py::test_allow_open_logs_the_callable_tools_once`: one `WARNING` on `vfs.mcp` that names the tools, after the mounts' warnings; none where no tool is registered; none where the open posture gives less than `contribute` at every tool.
- `tests/mcp/test_serve.py::test_the_message_holds_twenty_names_and_a_count`: 25 tools open; the message holds 20 names and "and 5 more".
- `tests/mcp/test_serve.py::test_the_check_asks_one_rungs_at_for_every_tool`, marked `slow`: 10,000 registered names under an open head; a spy counts one call of `rungs_at` holding 10,000 paths, and no `holds`, `stat` or `ls`.
- `tests/mcp/test_serve.py::test_a_failed_rungs_at_stops_the_start_even_with_allow_open`, and `test_a_root_without_rungs_at_is_reported_unverified`.
- `tests/mcp/test_serve.py::test_no_rights_are_read_where_no_posture_is_open`: a spy on the root storage counts zero calls of `rungs_at`.
- `tests/mcp/test_command.py`: the command line exits 78 with the tools named on standard error, and writes nothing to standard output, where it exits 78 today for an open mount.

## Scope

In: `src/vfs/mcp/serve.py` (the clause, the warning and the one `rungs_at`); `src/vfs/mcp/schemas.py` (the description of `exec`); `documentation/how-to/expose-over-mcp.md`; and the tests named.

Out:

- Any change to `open_mounts`, to the rungs it reports, or to `allow_open`.
- A check after the start, or at `add_tool`.
- The tools of a connected MCP server: part 11 adds their paths to the same clause and the same warning.
- A notification to a connected client that the list of tools changed.
- A rung for `exec` in the list: the list is not filtered by caller.

## What the docs must say

- `documentation/how-to/expose-over-mcp.md:75`: `exec` is among the verbs listed; what it runs; that the verbs endpoint can therefore run a stored script as its caller; and that `tools=` without `exec` serves the verbs with nothing run.
- The same page, at `:45` and `:204`: an open posture also opens every registered tool it covers; the refusal and the warning name them; `set_posture("/.vfs/bin", "read", authority=Authority.system())` shows every tool's manual to everyone and lets nobody without a grant call one.
- The docstring of `serve` (`src/vfs/mcp/serve.py:249-300`): one sentence on the tools named at the start.

## Earlier decisions this reverses

- **The catalogue posture spec's decision 3**, where the catalogue is open at the start if a tool's everyone rung is `read` or above. The rung is `contribute`, by ruling 52, and a posture that gives it is refused by the check for an open mount (decision 7).
- **The catalogue posture spec's decision 3**, where the subtree `/.vfs/bin` is taken out of the mount's inventory and given to a test of its own. It stays in the mount's inventory; the tools are named beside it (decision 8).
- **The catalogue posture spec's decision 4**, where the question is `holds_all` at `read` with `per_path=True`, and a change of the registrations during the check stops the start. The question is `rungs_at`, and the names are read once (decisions 8 and 13).
- **The plan's row for this part**, which said `serve` refuses to start while a caller with no name could call a tool. It does already; this part makes the refusal name the tools.

## Not checked

- Nothing of the design was built. The probe shows what `open_mounts` reports for a posture at a tool's path, and no tool was registered.
- That no way other than a posture gives a caller with no name a rung was read from the grants model and run for the eight cases; a grant to a group that holds everyone was not looked for.
- A file system with a second mount at or beneath `/.vfs` was not run.
- What a connected client does when `exec` appears in a list it had read without it was not tried.
- The Postgres leg was not run.
- No spec review was run on this part.

## Choices to confirm

1. **Whether `exec` is listed at the verbs endpoint on every served file system.** The side taken: it is, wherever the capabilities hold it, which after part 8 is wherever a mount serves `read` (decisions 1 and 3). The other side lists it only while a tool is registered or a server is connected, so a host that serves plain files over the verbs endpoint serves nothing that runs unless it asks.
2. **Whether the check names the tools.** The side taken: it does, by one `rungs_at` at the start (decisions 8 and 9). The other side leaves the message for an open mount as it is, which is no new code and says nothing of tools.
3. **Whether `add` at a tool's path, which admits no call, should stop the start.** The side taken: it does, as any open posture does today, and no tool is named for it (decision 7).

## One line

`exec` is listed at `/mcp/verbs` wherever the file system can run something, and the check `serve` already makes for an open posture, which refuses every posture that lets a caller with no name call a tool, now names those tools.
