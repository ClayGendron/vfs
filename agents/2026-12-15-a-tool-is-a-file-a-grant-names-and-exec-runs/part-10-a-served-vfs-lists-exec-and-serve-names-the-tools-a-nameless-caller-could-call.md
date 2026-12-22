# A served vfs lists `exec`, and `serve` names the tools a caller with no name could call

A draft, written on 2026-12-15 against `dev` at `c279eb26`. `dev` moved to `29591618` that day, which builds the session spec, and was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: decision 4 is restated, so the description of `exec` says that output past the reply is cut and not saved. The merge did not change `src/vfs/mcp/serve.py`, `src/vfs/mcp/schemas.py`, `src/vfs/mcp/command.py`, `src/vfs/mounts.py` or `open_mounts`. The probes of parts 8, 9 and 10 were run again on the merged tree and printed what they printed before. The restated decision has not been reviewed; no choice is added. It was reviewed that day, "Not yet" ([the review](plan-reviews/part-10-plan-review.md)); this text answers every finding of that review, and the section "Answers to the review of 2026-12-15" names where. It has not been reviewed again as a spec; built on 2026-12-16 in `e7394b03` and review-fix commit `1df76d94` (`exec` on the served MCP surface and open-tool startup check in `src/vfs/mcp/serve.py`, `src/vfs/mcp/schemas.py`, `src/vfs/catalogue.py` and `src/vfs/base.py`, pinned by `tests/mcp/test_serve.py`, `tests/mcp/test_schemas.py` and `tests/mcp/test_command.py`); later changed by part 2 of [the rebuild plan](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/plan.md) (`13fbe93f`), where the callable rung is `read`. It is part 10 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It is written from ruling 11 of [the `exec` spec](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), which is ruling 57 of [the rulings write-up](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md), and from decisions 3 and 4 of [the catalogue posture spec](../2026-11-25-a-catalogue-posture-decides-who-may-see-and-who-may-call-a-tool/spec.md), of which the check at the start of a served vfs stands and the rung does not. [A probe](probes/part_10_what_serve_refuses_today_and_what_the_verbs_endpoint_lists.py) was run on `dev` for the facts below, and [its output](probes/part_10_output.md) is beside it.

## The outcome wanted

An agent that reaches vfs over MCP runs a tool or a stored script with the same verb a Python caller uses, and a host is never surprised by who may call a tool.

- The verbs endpoint, `/mcp/verbs`, lists `exec` wherever the served file system can run something.
- The description of `exec` tells an agent where tools are listed and how to read a tool's manual.
- `serve` does not start while a caller with no name could call a registered tool, unless the host passed `allow_open=True`.
- The refusal names the tools such a caller could call, and under `allow_open=True` every one of them is logged.

## Builds on

- **vfs served over MCP**, on `dev`: the two endpoints, the list of verbs made from `AGENT_OPS & fs.capabilities()`, and the check of open postures before either transport starts (`src/vfs/mcp/serve.py:232`, `:324`, `:452-471`).
- **[Part 5](part-5-exec-runs-a-registered-function-for-a-caller-who-holds-contribute-given-an-object.md)**, drafted and not built: a call of a tool needs `contribute` at its path, and `capabilities()` holds `exec` while a tool is registered. Its decisions 2 and 3 are relied on.
- **[Part 8](part-8-exec-runs-a-stored-script-in-a-new-shell-as-its-caller.md)**, drafted and not built: `capabilities()` holds `exec` wherever a mount serves `read` and does not mask it. Its decisions 1 and 3 are relied on. This part is built after parts 5 and 8, and the plan's line reads "Part 10 follows 5 and 8".
- **[Part 3](part-3-a-storage-answers-the-rung-a-caller-holds-at-each-of-many-paths-in-one-call.md)**, drafted and not built: `rungs_at`, the rung one caller holds at many paths, by its decisions 1, 2, 4 and 7.
- **[Part 4](part-4-a-registered-function-is-a-name-and-a-manual-in-vfs-bin-shown-by-the-callers-rung.md)**, drafted and not built: the names registered, read from the catalogue, by its decision 6, and who is asked for a rung, by its decision 14.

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
- **Every posture that gives a caller with no name `contribute` at a tool's path is an open posture today.** Run, on eight file systems, at the paths beneath `/.vfs` where a posture a host sets at `/bin` is stored, by part 2's decision 5:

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

- **A mount whose storage keeps no grants is reported as unverified, and refused.** `open_mounts` returns such a mount with no posture read (`src/vfs/mounts.py:704-705`), and `_check_open_postures` refuses it as it refuses an open posture (`serve.py:453-466`).
- **`open_mounts` stops when the mount table changed under it.** It compares the table before and after its awaits and raises `RuntimeError`, "mount topology changed while inspecting open postures" (`src/vfs/base.py:746-755`).
- **What `tools=` serves differs by transport.** Over HTTP, `cli` is served at `/mcp` unless `tools=` is `"verbs"` or a collection without `cli` (`serve.py:702-707`). Over stdio, `tools=None` serves `cli` alone (`serve.py:969-972`). No spelling of `tools=` means every verb but one.
- **`vfs serve` opens its file system from a URL** (`src/vfs/mcp/command.py:60`), and no flag registers a tool. A `ValueError` from `serve` exits 78 and a `RuntimeError` exits 1 (`command.py:66-69`).
- **No tool is registered on `dev`**, so nothing the check says names one.

## The problem

Two things change when a tool can be called over the wire.

The verbs endpoint is what a host serves to an agent that is given structured verbs. If `exec` is absent there, a tool a host registered cannot be called by that agent at all. If it is present, the endpoint can run things, which it could not before.

A tool is host code. It can act outside the file system: send a message, start a deployment. A posture that lets everyone write a file is a risk the host can see in its files; the same posture now lets anyone call every tool. The catalogue posture spec asked for a check at the start for this, at the rung `read`. The rung is now `contribute`, and the check that exists already refuses from `add`.

## Decisions

### The list at the verbs endpoint

1. **`exec` is listed at the verbs endpoint wherever `capabilities()` holds it.** No rule is added to `verb_tools`. By parts 5 and 8 the capabilities hold `exec` while a tool is registered, or a mount serves `read`, and `exec` is not masked; so a served file system with one ordinary mount lists it. Reason: ruling 57; and the plan's question of what "something can run" means is answered by the capabilities, which are the one place that says what the kernel can answer.
2. **A host keeps `exec` off the endpoint by the allowlist, or off the file system by a mask.** `tools=` that does not name `exec` leaves it unlisted and uncallable at the endpoint. A mount with `deny_ops=["exec"]` runs nothing beneath it, and a root that masks it runs no tool. A file system runs nothing, and lists no `exec`, only when every mount that serves `read` masks it. A collection that leaves `exec` out keeps it off the verbs and not off a line: `cli` at `/mcp` still starts a tool or a script by part 9, so a host that wants nothing run over the wire leaves out `cli` as well, or masks `exec` on every mount. Reason: both exist today and are the two ways a host narrows what is served.
3. **The verbs endpoint can run a stored script, and the documentation says so.** A caller who may read a file that carries the bit may run it through `exec`, as itself. A host that served the verbs endpoint in order to serve no shell leaves `exec` out of `tools=`. Reason: the change is real, and a host must be able to see it. It is choice 1.
4. **The description of `exec` says what it runs and how a tool is found.** It becomes: "Run the thing at `path`: a tool listed under `/bin`, or a stored file that carries the executable bit. `ls /bin` lists the tools, and `read` of a tool's path is its manual. `args` are the words handed to it; `arguments` is one object for a tool, in place of words. Output past the reply is cut and not saved: narrow it with head, tail or sed -n, or redirect it to a file." The last sentence is the one the served `cli` has at `29591618` (`src/vfs/mcp/line_tool.py:66-67`), since a call over MCP is made through no session and has no folder to save in. Reason: the description is what an agent reads before its first call, and the old one names "a registered capability", which is no term of vfs. Built, and changed on 2026-12-21: the description names a connected server's tools too, under `/mcp/<server>/tools`, and `ls /mcp` as the list of the servers, since `exec` runs those by part 12.
5. **The shape, the annotations and the reply of `exec` at the endpoint are as today.** `stdin` is base64 text, the answer is a `Run`, and the wire's budgets cut what a reply holds. Reason: the verb's wire shape was landed with the verb.
6. **A call over the wire is judged as any call.** Each request runs under its own authority, and `exec` proves that authority's rung by part 5 or part 8. The list shows `exec` to every caller the endpoint admits; whether a call runs is decided at the call.

### The check at the start

7. **No second check of rights is added.** A call of a tool needs `contribute` at its path. On a storage that keeps grants, a caller with no name holds `contribute` only through a posture, and a posture of `add` or more at any prefix is already an open posture that `serve` refuses. A root that keeps no grants is refused as unverified, and decision 12 names its tools. So every file system on which a caller with no name could call a tool is refused at its start, without `allow_open=True`. Nothing is checked again afterwards (decision 13). Reason: run, on the eight file systems above; the catalogue posture spec's own check was needed because the rung was `read`, which the existing check does not refuse.
8. **The refusal names the tools a caller with no name could call.** Where `open_mounts` returns any mount, with postures or unverified, and tools are registered, the check asks the catalogue which tools the anonymous authority could call. The question is one function of the catalogue, `callable_by(authority)`: it applies part 4's decision 14 for who is asked, puts one `rungs_at` of the registered tools' paths, and compares each rung with part 5's `TOOL_CALL_RUNG`. `serve.py` calls it and holds no copy of either rule. The refusal then reads `refusing to serve anonymously writable mount(s): <details>; a caller with no name could call: <names>; pass allow_open=True to override`. The names are the tools' paths in name order, as `tools()` returns them, separated by a comma and a space. Where no tool could be called, the clause is absent and the refusal is today's to the letter. Reason: "anonymously writable mount" does not say that a deployment tool is open, and the host reads this message once.
9. **Under `allow_open=True` every such name is logged, twenty names a record.** Each record is a `WARNING` that reads `serving tools a caller with no name could call (<names>) because allow_open=True`. The records are logged by the module's logger, `vfs.mcp.serve`, which a handler on `vfs.mcp` receives, after the warnings for the mounts and before either transport starts. No record is logged where no tool could be called. Each record is bounded and no name is left out: 25 open tools are two records, and 10,000 are 500, once a start. Reason: `allow_open=True` is consent to what the warning says, and consent to open files is not consent to open tools unless the tools are named.
10. **The names are bounded in the refusal and never in the check.** The refusal holds the first 20 names, and after the twentieth the list ends `, and <count> more`. The check reads every registered name. Reason: a refusal of 10,000 names is read by nobody, and a refused start can be fixed and read again; a warned start is the host's only word, which is why decision 9 leaves no name out. A check that stopped at 20 would miss the 21st.
11. **The check is skipped where it has nothing to say.** Where `open_mounts` returns no mount, or no tool is registered, no `rungs_at` is asked. Once part 12 lands, its decision 27 reads this as "no tool is registered and no server is connected".
12. **A root that keeps no grants has every tool named, and a root that keeps grants and cannot answer has none.** Who is asked is part 4's decision 14. Where the root storage keeps no grants, every registered tool is callable by every caller: the mount is already an unverified finding of the check, and the clause and the warning name every registered tool, bounded as decisions 9 and 10 have it, with no `rungs_at` asked. Where the root storage keeps grants and does not answer `rungs_at`, no tool can be called by anyone, by part 5's decision 3, so nothing is named, nothing is added to the message, and the start is not stopped for it. A `rungs_at` that raises, that answers with `rungs` of `None`, or whose answer part 4's decision 13 refuses as incomplete, raises `RuntimeError`, "failed to inspect the tools a caller with no name could call on mount /: <the error>", with or without `allow_open`, as a failed inspection of a mount does today. Reason: an inspection that failed is not an inspection that found nothing, and a host on a root with no grants must not be told its tools were not checked when every one of them is open. Once part 12 lands, its decision 27 names every tool of every connected server beside the registered ones.
13. **The names are read once, and a catalogue that changed under the question stops the start.** The catalogue's snapshot is read before the question and compared after it, which is one test of identity since part 4's decision 6 swaps one immutable snapshot. A catalogue that changed meanwhile raises `RuntimeError`, "tool catalogue changed while inspecting open postures", with or without `allow_open`, as a changed mount table does. A tool registered after the check is not named, and nothing is checked again: after the start, a registration and a change of posture each take effect at the next call, as part 5 has it. Reason: a tool registered during the await is open and would stand in no warning; the check is a report to the host at one moment and never a grant or a refusal of a call. Once part 12 lands, its decision 27 keeps this comparison to the registrations alone: a server's tools are read from the snapshot each server holds when the question is put.
14. **The check is the same for both transports and takes no account of the transport's credentials.** A stdio transport and an HTTP transport that admits no caller without a token are checked alike. The check takes no account of the allowlist, of a mask of `exec` or of a policy either: a tool is named where the posture gives `contribute`, even on a file system whose root masks `exec`, because each of those can be lifted without a restart and a posture outlives them. Reason: the catalogue posture spec's decision 3; a posture outlives the transport it was first served on.
15. **A stored script is not part of the check.** A caller with no name who may read a file with the bit may run it, as itself, with the rights it holds, under the budgets a line has. What a script holds while it runs is not a right: it holds one turn of `lines` for up to its deadline, and the turns are the file system's and not a caller's; a call of `exec` over the wire runs to its end when its caller disconnects, as a `cli` call does. So on a host that serves the verbs without `cli`, a caller who may read a long-running script can hold the turns of every other caller, which a line at `/mcp` could always do. A host that wants no caller without a name to start a machine leaves `exec` out of `tools=` or keeps the bit off what everyone may read. Reason: a script lends its caller nothing, by part 8; what such a caller can do with `exec` it can do with the verbs one by one.
16. **A storage that declares `exec` is not looked into.** It judges its callers itself, and the check does not know what it serves.

## Cost

- **The list** costs nothing more: it reads the capabilities, as today.
- **A call of `exec` over the wire** costs what parts 5 and 8 give, and one reply.
- **The check at the start** runs once for each start of `serve`. With `N` tools registered and a mount returned by `open_mounts`, it is one `rungs_at` of `N` paths: the reads of one resolution of the caller with no name, cold at a start, and `ceil((N + 3) / B)` posture reads for a budget of `B` keys, which for 10,000 tools is one on Postgres and on SQLite and eleven on the generic floor. On a root that keeps no grants it is no statement. Where no mount is returned it is nothing. Under `allow_open=True` it logs one record for each twenty names.
- **Nothing is added to a verb call, a write, an index pass or a rebuild**, and no lock is taken.

## Left as it is

- **`open_mounts`, `allow_open` and the words of the refusal for an open mount.** One clause and the warnings of the tools are added.
- **`verb_tools`**, and how a transport's allowlist narrows it.
- **The `/mcp` endpoint**, which serves `cli` alone.
- **The refusal of a router whose default authority is the system.**
- **Who may see `exec` in the list.** Every caller the endpoint admits sees every listed verb, as today.

## Tests

Each is written and seen failing before the code.

- `tests/mcp/test_schemas.py::test_exec_is_listed_where_the_capabilities_hold_it`: listed for a file system with one mount that serves `read`; not listed with `deny_ops=["exec"]` on that mount; not listed where `tools=` leaves it out. With two mounts, the root masked and `/data` not: `exec` is listed.
- `tests/mcp/test_serve.py::test_exec_left_out_of_the_allowlist_is_an_unknown_tool`: a call of `exec` where `tools=` leaves it out is refused as an unknown tool.
- `tests/mcp/test_serve.py::test_a_mask_on_the_root_leaves_another_mounts_scripts_running`: the root masked and `/data` not; a script beneath `/data` runs and one beneath `/` answers 126.
- `tests/mcp/test_schemas.py::test_the_description_of_exec_names_the_tools_directory`: the text of decision 4.
- `tests/mcp/test_serve.py::test_a_served_exec_runs_a_stored_script_as_the_request_authority`: over the wire, a script run by a caller who may read it answers its streams and its status; the same call by a caller below `read` answers as a missing path does; `stdin` sent as base64 reaches the script.
- `tests/mcp/test_serve.py::test_a_served_exec_calls_a_tool_at_contribute`: a caller at `read` is refused, 126, and one at `contribute` runs the function once.
- `tests/mcp/test_serve.py::test_serve_refuses_each_posture_that_lets_a_nameless_caller_call_a_tool`: the eight file systems of the table, each with a tool registered: `serve` raises before either transport starts for exactly the rows `open_mounts` reports, and the message names the tool for exactly the rows where the caller holds `contribute`.
- `tests/mcp/test_serve.py::test_the_refusal_and_the_warning_read_to_the_letter`: the whole text of each, for one tool and for three, with the clause before "pass allow_open=True to override" and the names in name order; with no tool callable, the refusal is today's text.
- `tests/mcp/test_serve.py::test_allow_open_logs_every_callable_tool`: the records are received by a handler on `vfs.mcp`, after the mounts' warnings; 25 open tools give two records that hold 25 names; none where no tool is registered; none where the open posture gives less than `contribute` at every tool.
- `tests/mcp/test_serve.py::test_the_refusal_holds_twenty_names_and_a_count`: 25 tools open; the refusal holds 20 names and ", and 5 more".
- `tests/mcp/test_serve.py::test_the_check_asks_one_rungs_at_for_every_tool`, marked `slow`: 10,000 registered names under an open head; a spy counts one call of `rungs_at` holding 10,000 paths, and no `holds`, `stat` or `ls`.
- `tests/mcp/test_serve.py::test_a_failed_rungs_at_stops_the_start_even_with_allow_open`: one case where `rungs_at` raises and one where it answers `rungs` of `None`; each raises `RuntimeError` with the words of decision 12.
- `tests/mcp/test_serve.py::test_a_root_without_grants_names_every_tool`: the refusal holds each registered name, and a spy counts zero calls of `rungs_at`.
- `tests/mcp/test_serve.py::test_a_root_with_grants_and_no_rungs_at_names_nothing_and_starts`: no clause, no warning of tools, and the transport is reached.
- `tests/mcp/test_serve.py::test_no_rights_are_read_where_the_check_has_nothing_to_say`: zero calls of `rungs_at` where no posture is open, and zero where a posture is open and no tool is registered.
- `tests/mcp/test_serve.py::test_a_tool_registered_during_the_check_stops_the_start`: a `rungs_at` that registers a tool while it is awaited; `RuntimeError` with the words of decision 13, with and without `allow_open`.
- `tests/mcp/test_serve.py::test_each_transport_names_the_tools_alike`: the same refusal through `http_app`, through stdio, and over an HTTP transport that admits no caller without a token; and the same with `exec` masked on the root, left out of `tools=`, and denied by a policy.
- `tests/mcp/test_serve.py::test_a_readable_script_does_not_stop_the_start`: `/` at `read` and a stored script with the bit; no refusal and no warning.
- `tests/mcp/test_serve.py::test_a_storage_that_declares_exec_is_asked_nothing`: a spy on a mounted storage's `exec`, `holds` and `rungs_at` counts zero calls from the check.
- `tests/base/test_tools.py::test_callable_by_reads_one_rule_of_who_is_asked_and_one_rung`: `callable_by` answers the names at `TOOL_CALL_RUNG` or above for a named caller and for none, on each of the three roots of part 4's decision 14.
- `tests/mcp/test_command.py::test_the_command_line_exits_78_with_the_tools_named`: the test patches `open_kernel` to return a file system built with `tools=`, since no flag registers a tool; the tools are named on standard error and nothing is written to standard output.

No test of this part is marked as waiting, since parts 5 and 8 are built first.

## Scope

In: `src/vfs/mcp/serve.py` (the clause, the warnings and the comparison of the catalogue); `src/vfs/catalogue.py` (`callable_by`); `src/vfs/mcp/schemas.py` (the description of `exec`); `documentation/how-to/expose-over-mcp.md`; and the tests named.

Out:

- Any change to `open_mounts`, to the rungs it reports, or to `allow_open`.
- A check after the start, or at `add_tool`.
- The tools of a connected MCP server: part 12 adds their paths to the same clause and the same warning, where it makes them callable. Part 11 lists them and calls none.
- A notification to a connected client that the list of tools changed.
- A rung for `exec` in the list: the list is not filtered by caller.

## What the docs must say

- `documentation/how-to/expose-over-mcp.md:75`: `exec` is among the verbs listed; what it runs; that the verbs endpoint can therefore run a stored script as its caller; and that `tools=` without `exec` keeps it off the verbs. In these words: "`exec` is listed at `/mcp/verbs` under `tools=None` and `tools="verbs"`, and over stdio only under `tools="verbs"` or a collection that names it. A collection that leaves `exec` out keeps it off the verbs; a line at `/mcp` still runs a tool or a script, so a host that wants nothing run over the wire leaves out `cli` as well, or masks `exec` on every mount. There is no spelling for every verb but `exec`; the mask is the short way." A mount that masks `exec` runs nothing beneath it, and a file system lists no `exec` only when every mount that serves `read` masks it.
- The same page, at `:45` and `:204`: an open posture also opens every registered tool it covers; the refusal and the warning name them; `set_posture("/bin", "read", authority=Authority.system())` shows every tool's manual to everyone and lets nobody without a grant call one. "The check is made once, at the start. A posture opened or a tool registered afterwards takes effect at the next call and is not reported; restart the server to have it checked." And what a script holds while it runs: a turn of `lines`, for up to its deadline, whoever started it.
- The docstring of `serve` (`src/vfs/mcp/serve.py:250-310`): one sentence on the tools named at the start. `scripts/docs.sh check` is run, since a docstring and a page change.

## Earlier decisions this reverses

- **The catalogue posture spec's decision 3**, where the catalogue is open at the start if a tool's everyone rung is `read` or above. The rung is `contribute`, by ruling 52, and a posture that gives it is refused by the check for an open mount (decision 7).
- **The catalogue posture spec's decision 3**, where the subtree `/bin` is taken out of the mount's inventory and given to a test of its own. It stays in the mount's inventory; the tools are named beside it (decision 8).
- **The catalogue posture spec's decision 4**, where the question is `holds_all` at `read` with `per_path=True`, and a change of the registrations during the check stops the start. The question is `rungs_at`; a change of the registrations during the check still stops the start (decisions 8 and 13).
- **The plan's row for this part**, which said `serve` refuses to start while a caller with no name could call a tool. It does already; this part makes the refusal name the tools.

## Answers to the review of 2026-12-15

[The review](plan-reviews/part-10-plan-review.md) said "Not yet", with one High finding, four Medium and ten Low. Each is answered here.

- **H1, a root that cannot answer `rungs_at`.** Decision 12 tells the two roots of part 4's decision 14 apart: every tool is named on a root that keeps no grants, with no `rungs_at`; nothing is named and the start goes on where grants are kept and `rungs_at` is not answered. Decisions 7, 8 and 11 say when the check runs. Two tests replace one.
- **M1, a mask on the root.** Decision 2, the page, and a test with two mounts.
- **M2, names past the twentieth.** Decision 9 logs every name, twenty a record; decision 10 bounds the refusal alone.
- **M3, promises with no test.** A test is named for decision 2 on two mounts, the second half of decision 11, and decisions 13, 14, 15 and 16; the command line's test patches `open_kernel`.
- **M4, a tool registered during the check.** Decision 13 compares the catalogue's snapshot and stops the start, as `open_mounts` does for the mount table; the reversal entry is corrected.
- **L1 to L10.** The whole words of the refusal and of the warning, in decisions 8 to 10; the cost with the resolution and the generic floor; the two shapes of a failed `rungs_at`, in decision 12; the build order and the test that moved to `test_serve.py`; the allowlist, the mask and the policies, in decision 14; what `tools=` leaves running and what stdio lists, in decision 2 and the page; "at its start", in decision 7 and the page; `callable_by`, in decision 8 and Scope; what a script holds while it runs, in decision 15; and the reason for the wider side, in choice 1.

## Not checked

- Nothing of the design was built. The probe shows what `open_mounts` reports for a posture at a tool's path, and no tool was registered.
- That no way other than a posture gives a caller with no name a rung was read from the grants model and run for the eight cases; a grant to a group that holds everyone was not looked for.
- A file system with a second mount at or beneath `/.vfs` was not run.
- What a connected client does when `exec` appears in a list it had read without it was not tried.
- The Postgres leg was not run.
- That `callable_by` can sit in the catalogue's module and be reached from `serve.py` without an import against the ladder was not read.
- The text as revised has not been reviewed again.

## Choices to confirm

1. **Whether `exec` is listed at the verbs endpoint on every served file system.** The side taken: it is, wherever the capabilities hold it, which after part 8 is wherever a mount serves `read` (decisions 1 and 3). It is the wider side, and the dearer to reverse after a release, since a verb taken off a list breaks a client that learned it. It is taken because ruling 57 lists `exec` with the verbs, and because part 8's decision 3 makes every mount that serves `read` able to run something: a list narrower than the capabilities would be a second rule of what can run. Before the first release either side costs the same to change. The other side lists it only while a tool is registered or a server is connected, so a host that serves plain files over the verbs endpoint serves nothing that runs unless it asks.
2. **Whether the check names the tools.** The side taken: it does, by one `rungs_at` at the start, with every name logged under `allow_open=True` (decisions 8 and 9). The other side leaves the message for an open mount as it is, which is no new code and says nothing of tools.
3. **Whether `add` at a tool's path, which admits no call, should stop the start.** The side taken: it does, as any open posture does today, and no tool is named for it (decision 7).

## One line

`exec` is listed at `/mcp/verbs` wherever the file system can run something, and the check `serve` already makes for an open posture, which refuses every posture that lets a caller with no name call a tool, now names those tools.
