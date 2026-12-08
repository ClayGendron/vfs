# The verbs are served as tools at a second address, each with a schema built from the parameter table and a reply that holds a page of the answer as text and as structure

A draft, written on 2026-12-08. It was reviewed once, on 2026-12-08, with the verdict "Not yet", and this text answers [that review](reviews/2026-12-08-spec-2-spec-review.md). Nothing is built. It was checked against `dev` at `c6a16bb4`. It is spec 2 of [the plan](plan.md): the address `/mcp/verbs`, and `tools="verbs"` over stdio, offer one tool for each served verb, and `tools=` given a collection of names offers a chosen subset. It rests on spec 1, [serve](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md), which carries the tools, and on the wire adapter built on `dev` (`src/vfs/mcp/adapter.py:69`).

## The outcome wanted

A program that knows which verb it wants calls that verb by name over MCP and gets the verb's answer back as data. It builds no command line and parses no text.

- The list at `/mcp/verbs` holds one tool for each of nineteen verbs, less any verb the file system does not declare. A default file system lists eighteen, every one but `exec`.
- Each tool has the verb's name, a closed input schema built from the verb's rows in the parameter table, four hints, and an output schema on the revisions that carry structure.
- A call is checked against the table before anything is dispatched. A bad argument is answered as an ordinary failed reply that names the argument.
- A reply holds a page of the answer: the first rows whose text fits in 32,768 characters, and never part of a row. The text is what those rows print. On the three newest revisions `structuredContent` holds exactly those rows. A reply that leaves rows out gives the key of the next page, or says how many rows it left out.
- Every call runs under the file system's deadline for a call, 30 seconds unless the host set another. A call that passes it is stopped and answered as timed out, and a change it was making has landed whole or not at all.
- A refused verb is a reply with `isError` true, the refusal in words, and the classified error's kind and data in the structure.
- The seven verbs of access and of removal for good are in no list and cannot be called by name at either address.

The target is [The MCP Server](../../documentation/reference/mcp-server.md), sections "The Two Tool Lists", "The Verb Tools" and "Errors", and "Why There Is a Second List" in [How VFS Is Served over MCP](../../documentation/explanation/how-vfs-is-served-over-mcp.md).

## Builds on

- [Spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md), written as a draft and read whole. It owns `serve`, the routes, the caller of a request, the body cap, the revisions served and the log record, and it owns the seam through which a tool list reaches the server. This spec relies on these, by spec 1's decision numbers:
  - **16, the seam.** `ToolCall(fs, name, arguments, caller, revision)`, `ToolReply(result, outcome)`, `ToolList(key, path, names, definitions, call)` and `VERBS_PATH`, declared in `src/vfs/mcp/tools.py`, and the builder `verbs_list(fs, names=None) -> ToolList | None`, which this spec supplies and `serve` calls once at start. `arguments` is always a mapping, empty when the request sent none or `null`. `call` is given only a name in `names`.
  - **17, the two helpers.** `tool_reply(answer, result) -> ToolReply` gives the outcome word of the call's record: `ok`, else the kind of the first error whose severity is neither `warning` nor `info`, else the kind of the first warning.
  - **10 and 27, the deadline.** `fs.shell_budgets` is a read-only mapping, and its `deadline_ms` is the line's deadline, 30,000 unless the host set another. Spec 1's decisions 35, 38, 40 and 41 take it as every tool call's deadline, a verb call's included by decision 25 here.
  - **8 and 18, the names `tools` takes.** `serve` checks a collection against `cli` and `VERB_TOOLS`, leaves out a name the file system does not offer, and refuses at start a list that was named and holds no tool.
  - **19, what stands around a handler.** A called name outside `names` is error `-32602`, `unknown tool`, with no handler run and no record. An exception out of a handler is answered `<name>: internal error; the call may or may not have run`, with the outcome `vfs.internal`. A list on 2026-07-28 is sent private with a lifetime of zero.
  - **24, the revisions.** Five are served, and a request that names none is answered in 2025-03-26.
  - **30 to 33, a `Run`'s reply.** It ends `[exit code: N]` when the exit is not 0, is `(no output)` when it would be empty, and loses standard output first when cut. Each holds for a reply of `exec`.
  - **32, the keyword.** `to_call_tool_result(answer, *, revision, projection=None, budget=RENDER_CHARACTER_BUDGET, structured=True)`. With `structured=False` no answer carries a structure.
  - **21, 34 and 41, the body cap, the record and the limits.** One record for each call, with `tool` and `outcome` (34). A request body over HTTP is at most 4 MiB, `REQUEST_BODY_BYTES` (21), and stdio has no body cap (41). Decision 41's table carries this spec's three limits, `PAYLOAD_BYTE_BUDGET`, `REPLY_ROWS` and `WIRE_PAGE_ROWS`, by decisions 16 and 18 here.
  - **2, the dependencies.** `jsonschema` stays installed as a direct requirement of `mcp`, and a test that imports it by name declares it in the dev group.
- **Build order: spec 3, then spec 1, then this spec**, as spec 1's "Builds on" states. Spec 1 lands with `VERB_TOOLS = ()` and a `verbs_list` that returns `None`, and this spec replaces both. Both specs change `src/vfs/mcp/adapter.py`, spec 1 first. The line numbers are today's. Spec 1 owns the import guard (`:34-38`), `_STATUS_LINE` and `_NO_OUTPUT` (`:59-60`), the signature with `structured` (`:69-75`), the local name `carries` (`:89`) and the `Run` branch (`:94-99`). This spec owns four changes after them: `PAYLOAD_BYTE_BUDGET` and `REPLY_ROWS` declared beside `PAYLOAD_ERROR_BUDGET` (`:49-50`), one keyword, `pageable: bool = False`, added to the signature after spec 1's `structured`, the branch for an answer that is not a `Run` (`:91-93`), and one new helper under `_shown_payload` (`:137-145`). It leaves `_shown_payload` and `_reply` (`:148-151`) as built. In `tests/mcp/test_adapter.py` this spec adds its nodes after spec 1's changes, edits none of spec 1's nodes, and edits one node built on `dev` (Tests). Spec 1's nodes there are the five that take `[exit code: N]` (`:133`, `:148`, `:171`, `:235`, `:343`), the one changed for `(no output)` (`:151`), the one renamed `test_the_core_admits_only_the_mcp_types_minor_whose_revisions_are_placed` (`:253`), the one deleted with the import guard (`:416`), and its three added nodes (spec 1's Tests).
- [The wire adapter's first landing](../2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/spec.md), built on `dev`. `to_call_tool_result` turns an answer into one reply with its text inside the budget (`src/vfs/mcp/adapter.py:69-99`). Its decision 14 names four later landings, and this spec carries two of them.
- [The wire adapter's source spec](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), decisions 2, 3, 6 and 9: the schema read from `PARAMS`, the hints, the byte allowance and the output schema. This spec restates what it keeps and names what it changes.
- [Listing pages](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), built on `dev`: `ls`, `tree` and `glob` take `after` and `limit`, and its ruled choice 1 says there is no kernel default page and each front passes its own page size (line 88 of that spec).
- [A payload never raises on bytes outside a row](../2026-12-04-a-payload-never-raises-on-bytes-outside-a-row/spec.md), a draft that is not built. Decision 17 carries it.
- Rulings 29, 30, 31 and 57 of [the hard specs ruled](../2026-12-05-the-hard-specs-are-ruled-in-part-and-what-each-group-still-needs/work.md): two lists, the verbs list for a program or a vfs that mounts it, `tools=` as `"cli"`, `"verbs"` or a collection of names, mounting a served vfs after 0.1.0, and `exec` listed with the verbs.
- The rulings of [the plan](plan.md): the `cli` reply carries text alone, both transports are built, and there is no `mcp` extra.
- Studies [01](research/studies/01-the-protocol-as-it-stands.md), [02](research/studies/02-the-python-sdk.md), [04](research/studies/04-the-shell-tool-and-the-file-tools.md), [05](research/studies/05-how-clients-treat-a-server.md) and [07](research/studies/07-what-the-tree-already-does.md).
- Three probes run on 2026-12-08 against this checkout, kept with their output in [experiments/04-the-verb-tools](research/studies/experiments/04-the-verb-tools/output.txt). The outputs are `output.txt`, `output2.txt` and `output3.txt`. Every measured figure below names its section there.

## Terms

- **Verb tool.** An MCP tool that calls one verb of the file system and nothing else.
- **Parameter table.** `PARAMS` in `src/vfs/params.py:208`: for each verb, one row for each argument, with its kind, whether it is required, its bounds, its choices, its default and a line of words.
- **Gate.** `param_violation` (`src/vfs/params.py:660`), the check the router runs on every verb call before dispatch (`src/vfs/base.py:2993`).
- **Payload.** The JSON-safe dictionary `Outcome.to_payload` returns (`src/vfs/results/envelope.py:317`): `success`, `ops`, `errors`, and the answer's rows.
- **Structured revision.** An MCP protocol revision whose replies carry `structuredContent`: 2025-06-18, 2025-11-25 and 2026-07-28 (`src/vfs/mcp/adapter.py:52`). The other two served, 2024-11-05 and 2025-03-26, carry text alone (`src/vfs/mcp/adapter.py:54`).
- **Page.** The rows of one reply: the first rows of the answer, in the answer's order, that the reply's budgets hold.
- **Hint.** One of the four tool annotations of MCP: `readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`.
- **Harness.** A client program that shows tool definitions and tool replies to the program that chooses the calls, and runs the calls it chooses.

## What the code does today

- The tree has 26 verbs, the names of the `Op` literal (`src/vfs/ops.py:38-65`). `ALL_OPS` holds them (`src/vfs/ops.py:129`), and a test pins that the public coroutines of the router are exactly those names (`tests/test_ops.py:336`).
- `PARAMS` has one tuple of rows for each of the 26 (`tests/test_params.py:41-43`), and a second test pins that every verb's Python signature matches its rows (`tests/test_params.py:46-51`). The module names three readers of the table: the gate, that drift test, and "the wire dialect's schema projection" (`src/vfs/params.py:1-14`). The third reader does not exist. Nothing in `src/`, `scripts/` or `tests/` reads a row's `doc`.
- No other description of a verb's arguments exists as data. The shell holds usage lines for nine programs (`src/vfs/shell/programs.py:44-55`), and they describe a program's option grammar, not a verb's arguments.
- `vfs.mcp` holds the adapter and the verifier and exports only `PyJWTVerifier` and `TokenVerifier` (`src/vfs/mcp/__init__.py:20-22`). There is no tool list, no schema and no handler.
- The adapter gives every answer that is not a `Run` its text and its verdict and no structure (`src/vfs/mcp/adapter.py:91-93`). Run: output section 5, "adapter today: structured_content is None: True".
- `DEVELOPER_OPS` is `destroy`, `set_posture`, `add_member`, `remove_member`, described as never registered on a tool surface (`src/vfs/ops.py:123`). `ALL_OPS - DEVELOPER_OPS` holds 22 names, and `grant`, `revoke` and `grants` are among them. Run: output section 1.
- A default file system declares 25 of the 26 verbs, `search` among them, and not `exec`. Run: output section 2. The database storage withholds `search` only on an engine with no vector distance (`src/vfs/storage/backends/database/backend.py:276-286`) and declares it with no embedder, as lexical search (`src/vfs/storage/backends/database/backend.py:294`).
- `exec` is a verb (`src/vfs/base.py:1933`). A storage that declares it runs the thing at the path. No shipped storage declares it, and where none serves the path the answer is `unsupported` with exit status 126. Run: output section 8, last two lines.
- `ls` with no `limit` returns every row and no key. Run: output section 5, "ls with no limit: rows 10000 next_after None". With `limit=1000` it returns 1,000 rows and `next_after`, and the text ends `more: after=/big/file-00999.txt`.
- A row's JSON is many times its drawn line. An `ls` row at the default columns is 463 bytes, and its line of text is 20 characters. The text budget shows 1,633 of 10,000 such rows, whose JSON is 756,087 bytes. All 10,000 are 4,630,050 bytes. Run: output section 5.
- The text of a write of many files is one summary line that draws no row (`src/vfs/results/render.py:1015-1030`). Run: output section 6, "write success: 10000 files (10000 created)" beside a payload of 2,780,053 bytes.
- `to_payload` raises `PydanticSerializationError` when an error's `data` holds bytes that are not UTF-8. Run: output section 7.
- Each changing verb was run onto a row that exists. `mkdir`, `restore`, `copy` and `move` refuse a held path with `vfs.exists`, for a file and for a directory, and the row there is kept. `mkedge` sent again for an edge that exists answers `updated`. `chmod` answers `updated` when the bit differs. Run: [output3.txt](research/studies/experiments/04-the-verb-tools/output3.txt), section 1.
- `grep` has no argument that bounds its rows: `max_count` is "matches per file" (`src/vfs/params.py:396`), and the review's probe 6 saw 5,000 rows for 5,000 matching files under `max_count=1`. `glob`'s `max_count` bounds the rows of the whole answer (`src/vfs/base.py:1642-1643`).
- No verb takes a deadline. The tree's deadline is a value, `Deadline` (`src/vfs/deadline.py:47`), made once at a stage's entry and read where time is cut (`src/vfs/deadline.py:1-19`). The matching stages of `grep`, `glob` and `search` each run under a wall of 10 seconds (`src/vfs/deadline.py:36`). A line runs under `Deadline.after(DEADLINE_SECONDS)`, which its machine checks between slices (`src/vfs/shell/host.py:203`, `:224`). A cancelled call leaves its storage whole, and a cancelled write has changed nothing or has landed whole ([Cancellation](../../documentation/maintainers/cancellation.md), "The rule").
- `src/vfs/results/render.py` is held at its exact line count, 1,119: "a module that grows fails" (`tests/lint/allowlist.py:10-11`, `:36`). Its cut reports the rows it showed for a listing alone (`src/vfs/results/cut.py:40-42`).
- A copy of an answer that holds its first rows draws and converts as any answer does. A listing of 1,000 rows with paths of 59 characters draws 60,999 characters; a copy with its first 503 rows and `next_after` set to the last of them draws 30,756 characters ending `more: after=<that path>`, converts to 503 rows, and the listing continued after that key returns the other 497. A warning added to a copy's `errors` is drawn as a `WARNING` line and leaves `success` true. Run: [output3.txt](research/studies/experiments/04-the-verb-tools/output3.txt), sections 2 and 3.
- The gate does not refuse an unknown argument name: `param_violation("read", {"path": "/a", "file_path": "/a"})` returns `None`. Run: output section 8. A Python caller cannot pass one, because the signature refuses it. A wire caller can.

## The problem

Six things stand between the tree and the page.

1. **There is no list.** The set the earlier spec planned, `ALL_OPS - DEVELOPER_OPS`, is not the page's set: it would serve `grant`, `revoke` and `grants`, and the page says no tool changes access.
2. **A schema can be derived, and nothing derives it.** The parameter table already holds every fact a schema needs. A second description written by hand would drift from the first, and the tree's coding standard names the table as the one place ([how we code](../../context/standards/how-we-code.md), section 3, "One ingress table").
3. **Clients differ in what schema they keep.** Codex keeps fifteen keywords of a schema and drops the rest on reading (`../codex/codex-rs/tools/src/json_schema/types.rs:40-71`), and strips every description from a schema whose compact JSON is over 5,000 bytes (`../codex/codex-rs/tools/src/json_schema/compaction.rs:17`). Gemini CLI validates arguments itself as draft-07 unless `$schema` names 2020-12 exactly (`../gemini-cli/packages/core/src/utils/schemaValidator.ts`). A schema must mean the same thing to all of them.
4. **A verb's answer reaches the wire as text alone.** The audience of this address is a program, and a program wants the rows.
5. **Nothing stops a verb call, and nothing bounds its answer.** A line has a deadline and a verb called alone has none. A `grep` returns a row for every matching file, and a listing takes any `limit`.
6. **The server validates nothing.** The SDK's low-level server runs a handler with whatever arguments arrive and sends whatever it returns ([study 02](research/studies/02-the-python-sdk.md), section 7). An unknown argument would reach a verb as a `TypeError`.

## Decisions

### The list

1. **Decided 2026-12-08: the served verbs are declared as `VERB_TOOLS`, a tuple of nineteen names in `src/vfs/mcp/verbs.py`, in this order: `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `write`, `edit`, `mkdir`, `move`, `copy`, `delete`, `restore`, `chmod`, `mkedge`, `rmedge`, `exec`.** The order is the page's, and it is the order of every list served. The reason for a declared tuple: no set the tree has equals the page's list (problem 1), and a list computed by subtraction serves a new verb the day it is added, before anyone has decided it should be served. The reason for the module: `vfs.ops` is a leaf that knows nothing of fronts, and `FRONT_METHODS` there names `cli` only to keep it out of the verbs (`src/vfs/ops.py:137`).

2. **Decided 2026-12-08: `NEVER_SERVED` is declared beside it as a frozenset of seven verbs: `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`, `destroy`.** Together the two sets are exactly `ALL_OPS`, and they share no name. A test holds both facts, so a verb added to the tree fails the suite until it is placed in one set. The page names five of the seven and `add_mount`. `add_mount` is a management method and not a verb (`src/vfs/ops.py:132-135`), so it needs no entry: no management method has parameter rows, and none can be listed. `remove_member` is placed here because it is `add_member`'s twin and one of `DEVELOPER_OPS` on `dev`. `grants` is placed here because the page's sentence is about access, the verb reads the access rules of a path, and leaving a tool out can be undone by adding it, where serving one cannot be undone without removing it. Both are findings against the page and are restated under "What the docs must say".

3. **Decided 2026-12-08: the list served is `verb_tools(capabilities, *, revision, names=None)`, a pure function that returns the tools of `VERB_TOOLS` whose name is in `capabilities` and, when `names` is given, in `names`, in the order of `VERB_TOOLS`.** `capabilities` is `fs.capabilities()` (`src/vfs/base.py:727-737`). The function takes no caller, so the list cannot differ between callers, which is what the page requires. A name in `names` that the file system does not declare is left out without an error, as a verb is under `tools="verbs"`. Which names `serve` accepts in a collection is spec 1's check, by its decisions 8 and 18, and `VERB_TOOLS` is the set it checks against.

   `verbs_list(fs, names=None) -> ToolList | None`, in the same module, is the builder that spec 1's decision 16 names, and `serve` calls it once at start. It reads `fs.capabilities()` in that one call. It calls `verb_tools` once for each of the three list shapes of decision 13, and returns `ToolList(key="verbs", path=VERBS_PATH, names=<the listed names in order>, definitions=<a lookup among the three shapes by revision>, call=call_verb)`. It returns `None` when no verb tool is listed. The capabilities are read at no request, which is spec 1's decision 16 and its choice 18: a mount added while the server runs is listed at the next start, and a verb whose mount was removed stays listed and answers the kernel's `unsupported`.

4. **Decided 2026-12-08: `exec` is offered, and on a default file system it is not listed.** Ruling 57 lists it with the verbs. On `dev` it is a verb that runs what a storage serves as runnable, and no shipped storage declares it, so decision 3 leaves it out of every list a shipped storage produces. It is a different thing from `cli`: `cli` runs a line of the shell's language, and `exec` runs one named thing with words, input and an environment, and takes no shell. Offering it costs nothing where no storage declares it, and where a host's storage does declare it, the host has chosen to serve it.

### The input schema

5. **Decided 2026-12-08: a tool's input schema is derived from the verb's rows in `PARAMS`, by `input_schema(op)` in `src/vfs/mcp/schemas.py`, and nothing but four element shapes is written out by hand.** The table is the one place the tree describes a verb's arguments as data, a drift test already ties it to the Python signatures, and its own docstring names this reader. The held spec that builds the table from one class for each verb keeps the table row for row, so a reader of `PARAMS` survives it. `input_schema` reads the rows in their declared order and returns a dictionary. It is built once for each verb, at first use, and held for the life of the process. The four element shapes of decision 7's table, for `entries`, `edits`, `pairs` and `edges`, are declared in `schemas.py`, since `PARAMS` holds only the kind's name for them. A test ties each to its class: the fields of `EditOperation` and of `TwoPathOperation`, the fields of `Edge` less `distance`, and four named fields of `Entry`.

6. **Decided 2026-12-08: `WITHHELD` is `frozenset({"authority", "provenance"})`, and a withheld row makes no property.** `authority` is the request's caller, which spec 1 builds and no client may send. `provenance` is an argument of `mkedge` alone, saying who made an edge, and the server stamps it (decision 14). No other row among the nineteen verbs is a value only a host may pass. Run: output section 3 lists what is withheld for each verb. Inside an entry of `write`, only `path`, `content`, `data` and `executable` are offered, so an entry's owner and dates cannot be sent. Withholding by a set has the fault that decision 1 refuses in a list: no kind marks a host-only row, so one added to a served verb would be offered with the suite green. A test therefore compares each tool's offered names with decision 11's table written out as literals, and a new row fails until it is placed in that table or in `WITHHELD`.

7. **Decided 2026-12-08: each kind of row becomes one wire value, by this table.**

| Kind in `PARAMS` | Schema | Python value handed to the verb |
|---|---|---|
| `path`, `str`, `vid`, `request_key` | `{"type": "string"}`, with `enum` where the row has choices | the string |
| `int` | `{"type": "integer"}` | the integer; a JSON boolean or a number with a fraction is refused |
| `bool` | `{"type": "boolean"}` | the boolean |
| `bytes` | `{"type": "string"}` | the bytes of standard padded base64 (RFC 4648 section 4), decoded strictly |
| `str_seq`, `path_seq` | `{"type": "array", "items": {"type": "string"}}` | a list of strings |
| `str_set` | the same | a frozenset of the strings |
| `range` | `{"type": "array", "items": {"type": "integer"}, "minItems": 2}` | a pair `(offset, length)`; a third element is refused |
| `dict`, `str_map`, `vids` | `{"type": "object"}` | the object as a dictionary; the gate checks its values |
| `entries` | an array of closed objects with `path` required and `content`, `data`, `executable` | a list of `Entry`; exactly one of `content` and `data` |
| `edits` | an array of closed objects with `old`, `new` required and `replace_all` | a list of `EditOperation` (`src/vfs/storage/replace.py:54`) |
| `pairs` | an array of closed objects with `src`, `dest` required | a list of `TwoPathOperation` (`src/vfs/ops.py:81`) |
| `edges` | an array of closed objects with `source`, `target`, `edge_type` required and `weight`, which is `{"type": "number"}` | a list of `Edge` (`src/vfs/models/edge.py:34`) |

The mark that requires a path to hold nothing is the string `"absent"` in Python already (`src/vfs/vid.py:33`), so `if_vid` and `if_vids` need no wire spelling of their own. The standard base64 alphabet is taken because it is the one MCP's own binary blocks use, and a value in the URL-safe alphabet is refused as `base64 text`. The tree writes a row's bytes out in the URL-safe alphabet (`src/vfs/models/entry.py:525`). This spec sends no bytes out, and choice 6 and the landing that reads a reply back write bytes in the alphabet this decision reads. The reason for a table with no choice in it: each kind has one JSON shape that every client read can produce, and the Python types are the ones the verb's signature already takes.

8. **Decided 2026-12-08: every schema holds for every client that was read, by six rules.**
   - The keywords used are `type`, `properties`, `required`, `additionalProperties`, `items`, `enum`, `minItems` and `description`, and no other. Each is kept by Codex and means the same in draft-07 and in 2020-12.
   - No schema carries `$schema`, `$ref`, `$defs`, `anyOf`, `oneOf`, `allOf`, `const`, `default`, `pattern`, `format`, `minimum`, `maximum`, `maxItems`, `uniqueItems`, `prefixItems` or `title`. Codex drops the bounds and the default on reading, so a bound or a default a row declares is said in the property's description and enforced by the gate.
   - The root is `{"type": "object", "properties": {...}, "additionalProperties": false}`, with `required` present only when a row is required. The SDK refuses a tool whose root lacks `"type": "object"` ([study 02](research/studies/02-the-python-sdk.md), section 7).
   - Every object the schema itself declares is closed with `additionalProperties: false`. The three free-form objects of decision 7's table are open, because their keys are the caller's.
   - `type` is always one string, never a list, and no property admits `null`. A property left out takes the verb's default.
   - A rule that joins two arguments, such as exactly one of `path` and `paths`, is not in the schema. It is said in the tool's description where it shapes a call, and the gate enforces it.

   The reason is the three readers of problem 3. A schema inside these rules loses nothing when Codex reads it, compiles under Gemini CLI's draft-07 validator, and is checked by a test against both drafts.

9. **Decided 2026-12-08: three budgets hold the size of the list, each pinned by a test.** A tool's input schema is at most 4,096 bytes of compact JSON, under the 5,000 at which Codex strips descriptions. A tool's description is at most 512 characters. The whole list, as the compact JSON of the `tools` array with every tool, hint and output schema, is at most 32,768 characters on every revision. Measured on a prototype that follows decisions 5 to 8: the largest schema is `grep`'s at 1,791 bytes, and the nineteen schemas with names and placeholder descriptions are 16,880 characters. Run: output section 3. The descriptions of decision 11, the hints and the output schemas add about 9,000 characters. The reason for a pinned total: a harness that does not defer tool definitions sends the list on every turn, and a row added to the table grows it silently.

10. **Decided 2026-12-08: a property's description is the row's `doc`, then the wire's own suffixes in a fixed order, and fourteen `doc` lines of `src/vfs/params.py` are reworded so that none names a Python thing.** The suffixes, in order: `Base64.` for a `bytes` row; `From <minimum> to <maximum>.` where the row has bounds; `Default <JSON value>.` where the row has a default; and for `limit` of `ls`, `tree` and `glob`, `Left out, a page of 1,000 rows is served, and a page holds at most 1,000.` The rewording changes no behaviour, because nothing reads `doc` today. The nine lines that say `None` or `b''` become:
   - `:195`, the roots: "the roots to look beneath; left out, every mount is reached, and an empty list finds nothing".
   - `:199`, `limit` of a listing: "most rows on one page".
   - `:232`, `max_depth`: "depth budget; left out, the depth is unbounded".
   - `:248`, `executable` of `write`: "single form: set or clear the file's executable bit; left out, the bit is kept".
   - `:359`, `kind`: "keep only rows of this kind; left out, both kinds are kept".
   - `:436`, `depth`: "hops from the nearest seed".
   - `:459`, `limit` of `traverse`: "nodes to return, nearest first".
   - `:472`, `stdin`: "the input; left out, no input is connected, and an empty value connects an empty input".
   - `:476`, `env`: "its environment, names to values; left out, none is handed".

   The lines for `depth` and for `limit` of `traverse` lose their second half and gain nothing: each has a default, 1 and 128, so on the wire an argument left out takes that default and the suffix says so. Five more wordings name a Python thing, by the review's probes 1 and 2, and are reworded with the nine: `or ABSENT` becomes `or the word absent`, on the rows of `if_vid` and `if_vids`; `validated Edge models` becomes `each edge as an object`; `EditOperation list` becomes `each edit as an object`; `(src, dest) pairs` becomes `each pair as an object with src and dest`; and `True sets` on `chmod`'s `executable` becomes `true sets, false clears`. A test holds that no description offered contains `None`, `b'`, `ABSENT`, `Edge`, `EditOperation`, `True` or `False`.

### The nineteen tools

11. **Decided 2026-12-08: each tool is one row of this table.** The name is the verb's name. The arguments are the verb's rows less `WITHHELD`, in the table's order. A name in bold is required by its row.

| Tool | Answer | Arguments offered | Withheld | Read-only | Destructive | Idempotent | Open world |
|---|---|---|---|---|---|---|---|
| `read` | rows | `path`, `paths`, `columns`, `range` | `authority` | true | false | true | false |
| `stat` | rows | `path`, `paths`, `columns` | `authority` | true | false | true | false |
| `ls` | rows, paged | `path`, `paths`, `after`, `limit`, `columns` | `authority` | true | false | true | false |
| `tree` | rows, paged | **`path`**, `max_depth`, `after`, `limit`, `columns` | `authority` | true | false | true | false |
| `glob` | rows, paged | **`pattern`**, `paths`, `ext`, `ext_not`, `globs_not`, `case_mode`, `kind`, `max_count`, `after`, `limit`, `columns` | `authority` | true | false | true | false |
| `grep` | rows | **`pattern`**, `paths`, `ext`, `ext_not`, `globs`, `globs_not`, `case_mode`, `fixed_strings`, `word_regexp`, `invert_match`, `before_context`, `after_context`, `output_mode`, `max_count`, `allow_scan`, `columns` | `authority` | true | false | true | false |
| `search` | ranking | **`query`**, `limit`, `paths`, `ext`, `ext_not`, `globs`, `globs_not`, `columns` | `authority` | true | false | true | false |
| `traverse` | graph | **`method`**, `path`, `paths`, `depth`, `edge_types`, `edge_types_not`, `minimal`, `limit`, `columns` | `authority` | true | false | true | false |
| `write` | changes | `entries`, `path`, `content`, `data`, `if_vid`, `if_vids`, `if_absent`, `append`, `parents`, `executable`, `request_key` | `authority` | false | true | false | false |
| `edit` | changes | `path`, `old`, `new`, `edits`, `paths`, `replace_all`, `if_vid`, `if_vids`, `request_key` | `authority` | false | true | false | false |
| `mkdir` | changes | **`path`**, `parents`, `exist_ok`, `request_key` | `authority` | false | false | false | false |
| `move` | changes | `src`, `dest`, `moves`, `if_vid`, `if_vids`, `request_key` | `authority` | false | true | false | false |
| `copy` | changes | `src`, `dest`, `copies`, `request_key` | `authority` | false | false | false | false |
| `delete` | changes | `path`, `paths`, `cascade`, `if_vid`, `if_vids`, `request_key` | `authority` | false | true | false | false |
| `restore` | changes | `path`, `paths`, `if_vid`, `if_vids`, `request_key` | `authority` | false | false | false | false |
| `chmod` | changes | `path`, `paths`, **`executable`** | `authority` | false | true | false | false |
| `mkedge` | edge changes | `edges`, `source`, `target`, `edge_type`, `request_key` | `authority`, `provenance` | false | true | false | false |
| `rmedge` | edge changes | `edges`, `source`, `target`, `edge_type`, `request_key` | `authority` | false | true | false | false |
| `exec` | run | **`path`**, `args`, `arguments`, `stdin`, `cwd`, `env` | `authority` | false | true | false | true |

   The answer column is the verb's entry in `ANSWERS` (`src/vfs/results/__init__.py:81-113`). No row among the nineteen is a callback or a connection handle, so `authority` and `provenance` are the whole of what is withheld. `allow_scan` of `grep` stays offered: the shell already passes it as true for every `grep` a `cli` line runs (`src/vfs/shell/served.py:164`), so withholding it here would close nothing.

   The descriptions are declared as `DESCRIPTIONS`, a mapping from each of the nineteen names to one string, in `src/vfs/mcp/verbs.py`:
   - `read`: "Read one file, or each file in paths. Send exactly one of path and paths. range reads part of each body."
   - `stat`: "Report what is recorded about one entry, or each in paths, without its body. Send exactly one of path and paths."
   - `ls`: "List the entries directly inside one directory, or inside each in paths. One directory is listed a page at a time: send after with the key of the last reply to get the next page."
   - `tree`: "List every entry beneath a directory, a page at a time. Send after with the key of the last reply to get the next page."
   - `glob`: "Find entries whose path matches a glob pattern, a page at a time. Send after with the key of the last reply to get the next page."
   - `grep`: "Find the lines that match a pattern in the files beneath paths."
   - `search`: "Rank the files that best answer a query written in words."
   - `traverse`: "Walk the edges between entries from one path, or from each in paths."
   - `write`: "Create or replace one file from path and content, or each file in entries. data is a file's bytes as base64, in place of content."
   - `edit`: "Replace old with new inside one file, or apply edits in order, to path or to each of paths."
   - `mkdir`: "Create a directory."
   - `move`: "Move one entry from src to dest, or each pair in moves."
   - `copy`: "Copy one entry from src to dest, or each pair in copies."
   - `delete`: "Delete one entry, or each in paths. A deleted entry can be brought back with restore."
   - `restore`: "Bring back one deleted entry, or each in paths."
   - `chmod`: "Set or clear the executable bit of one file, or each in paths."
   - `mkedge`: "Record an edge from source to target, or each edge in edges."
   - `rmedge`: "Remove the edge from source to target, or each edge in edges."
   - `exec`: "Run the thing at path and reply with what it printed and its exit code. stdin is bytes as base64."

   The reason for descriptions written out: a verb's docstring is written for a Python reader and names Python types, and one sentence for each verb is nineteen strings, which a test ties to `VERB_TOOLS`.

12. **Decided 2026-12-08: the hints are computed from the op classes and one declared set, every tool states all four, and each destructive hint was checked by running the verb onto a row that exists.** `readOnlyHint` is true exactly for `READ_OPS` (`src/vfs/ops.py:99-102`). `idempotentHint` is true exactly for `READ_OPS`. `destructiveHint` is true exactly for `DESTRUCTIVE_TOOLS`, declared in `src/vfs/mcp/verbs.py` as `write`, `edit`, `move`, `delete`, `chmod`, `mkedge`, `rmedge` and `exec`. `openWorldHint` is true for `exec` alone. The reasons, one for each hint:
   - Read-only follows the tree's own class, which the page promises: a client may run these without asking and several at once. `exec` is not in `READ_OPS` and is not read-only, although its rung is `read` (`src/vfs/ops.py:196`), because what it runs may change anything.
   - Destructive is false only for a tool that can add and cannot replace or remove, and three tools are that: `mkdir`, `restore` and `copy`. `mkdir` onto a held path is refused `vfs.exists`, and with `exist_ok` answers `unchanged`. `restore` onto a held path is refused `vfs.exists`. `copy` onto a held file and onto a held directory is refused `vfs.exists`, and the file there keeps its body. `mkedge` is destructive: sent for an edge that exists it answers `updated`, and it replaces the edge's weight and its provenance (`src/vfs/models/edge.py:30-31`), which decision 14 stamps `agent`. `chmod` answers `updated` on a file whose bit differs. `move` refuses a held destination and is destructive because the source path is gone after it. Run: [output3.txt](research/studies/experiments/04-the-verb-tools/output3.txt), section 1. Codex runs a tool without asking only when it is read-only, or when both the destructive and the open-world hint are false ([study 05](research/studies/05-how-clients-treat-a-server.md)), so a false value is a promise, and the default of MCP for a missing hint is true.
   - Idempotent is false on every changing tool. A harness repeats a call marked idempotent after a dropped connection ([study 05](research/studies/05-how-clients-treat-a-server.md)), and the tree declares no set of verbs whose repeat is safe: the first landing's choice L5 waits for one. A call repeated with the same `request_key` is safe by the verb's own contract, and that is the caller's tool, not a hint.
   - Open world is false for eighteen tools because a verb reads and writes the file system it is served from and reaches nothing else. `exec` runs what a storage serves, and nothing bounds what that reaches.

   Every tool states all four because the defaults of MCP differ by hint, and a client that fills a missing hint with its own default would not be told the truth.

13. **Decided 2026-12-08: the list is shaped by revision.** On 2024-11-05 a tool is `name`, `description` and `inputSchema`. From 2025-03-26 it also carries `annotations` with the four hints. On the three structured revisions it also carries `outputSchema` (decision 23). The SDK strips nothing by revision ([study 02](research/studies/02-the-python-sdk.md), section 2), and the wire types accept the later keys on the earliest revision. Run: output section 4. So `verb_tools` leaves them out itself. A request that names no revision is answered in 2025-03-26, by spec 1's decision 24, and so gets the hints and no output schema. The reason for leaving `outputSchema` off the two older revisions: both SDK clients fail a call whose tool declares an output schema and whose reply carries no structure (`../python-sdk/src/mcp/client/session.py:1118-1154`), and those revisions carry none.

### The call

14. **Decided 2026-12-08: a call is `async def call_verb(call: ToolCall) -> ToolReply` in `src/vfs/mcp/verbs.py`, the `call` of the list that `verbs_list` builds.** `ToolCall` and `ToolReply` are spec 1's types (its decision 16). The function takes the `ToolCall` whole, since `verbs_list` is its one user and the list's `call` is then the function itself. It does seven things in order, each once.
   - It checks `call.name in VERB_TOOLS` and raises `LookupError` otherwise, before it reads an argument. `PARAMS` holds rows for all 26 verbs (`tests/test_params.py:41-43`) and the file system has a method for each, so without this check nothing in this module would stand between a name and a never-served verb. Spec 1's decision 16 gives `call` only a listed name, so the error can only be a fault in the server, and spec 1's decision 19 answers it as one.
   - It turns `call.arguments` into the verb's Python arguments with `call_args(call.name, call.arguments)` (decision 15). A refusal there becomes the answer `refused(op, error)`, nothing is dispatched, and the last two steps run on that answer.
   - It bounds the rows the call asks for (decision 18). A refusal there is `refused(op, error)` in the same way.
   - For `mkedge` it sets `provenance="agent"`. Every call over MCP is made by an actor on behalf of its subjects, by the ruling of 2026-12-05 restated in decision 5 of [the earlier serve spec](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), and `agent` is the row's choice for a call an actor began (`src/vfs/params.py`, the `provenance` row of `mkedge`).
   - It calls `getattr(call.fs, call.name)(**arguments, authority=call.caller)` under the deadline of decision 25. The verb runs its own gate and its own rights checks as for any caller.
   - It builds the reply with `to_call_tool_result(answer, revision=call.revision, pageable=<whether decision 18 paged the call>)`, with `structured` left at its default of true.
   - It returns `tool_reply(answer, result)`, spec 1's helper, with the answer the verb gave and not the page cut from it, for a refused argument as for any answer.

   `call_verb` builds no authority, reads no token and holds no state between calls.

15. **Decided 2026-12-08: `call_args(op, arguments)` in `src/vfs/mcp/schemas.py` checks names, JSON types and the shape of each element, and it refuses with the verb's own failed answer.** It returns either a dictionary of Python arguments or one `ResultError`, and raises for no arguments a client can send: every refusal below is a returned value, the one for a value an element's class refuses included. On a refusal `call_verb` replies with `refused(op, error)` (`src/vfs/results/__init__.py:179-190`) through the adapter and `tool_reply`, and not with spec 1's `argument_error`, which is `cli`'s helper and carries no structure (spec 1's decision 17). So a bad argument has the same shape as any refusal of that verb: `isError` true, the error in words, and on a structured revision the error's kind in the structure. Every refusal is `classified(ErrorKind.invalid, detail=...)`, the kind the gate uses (`src/vfs/base.py:2993-3012`). The details are fixed:
   - `arguments` is always a mapping, empty when the request sent none or sent `null` (spec 1's decision 16). A request whose `arguments` is a string or a list is answered by the SDK before any handler runs (spec 1's decision 19), so `call_args` has no refusal for it.
   - An argument sent as `null` is an argument left out.
   - A name with no property, a withheld name included: `<op>: unknown argument "<name>"; the arguments are <a>, <b> and <c>`, with the name cut to 64 characters. The text a reader sees is `ERROR: Invalid: read: unknown argument "file_path"; the arguments are path, paths, columns and range — Fix the flagged parameter and retry. (retry: never)`. Run: output2, "refused text", which lacks the verb's name that this decision adds.
   - A value of the wrong JSON type: `<op>: <name> must be <shape>`, where the shape is one of `a string`, `an integer`, `true or false`, `an object`, `an array of strings`, `an array of two integers`, `an array of objects`, `base64 text`. The value is never echoed.
   - Inside an array of objects, checked in this order: `<op>: <name>[<index>] must be an object`; `<op>: <name>[<index>] has an unknown field "<field>"`; `<op>: <name>[<index>] needs <field>`; `<op>: <name>[<index>].<field> must be <shape>` for a field of the wrong JSON type, where `a number` joins the shapes for `weight` and a boolean is not a number; for an entry, `<op>: entries[<index>] takes exactly one of content and data`; and last `<op>: <name>[<index>].<field> is not accepted`, when the element's class refuses a value of the right type.
   - The last text is the answer to pydantic's `ValidationError`. `Entry` and `Edge` refuse some values of the right type, by the review's probe 2: an edge whose `source` is `/`, an `edge_type` of `fs` or `a/b`, a path that holds a NUL or is over 1,024 bytes. `call_args` builds each `Entry` and each `Edge` inside one `try`, names the first field of the error's first entry, and repeats none of the error's words, since they hold the value. `EditOperation` and `TwoPathOperation` accept any value as built, so for their fields the type check above is the only check.

   What `call_args` does not check is everything the gate checks: bounds, choices, the shape of a vid or a request key, and every rule that joins two arguments. Those reach the verb and come back as the gate's own refusal, such as `Exactly one of path or paths must be provided`. The reason for the split: the gate is one implementation shared with Python callers, and the wire adds only what a Python signature gives a Python caller for free, which is the refusal of an unknown name and of a value of the wrong type. The reason for a failed answer and not a protocol error: from revision 2025-11-25 MCP asks for a bad argument as a tool reply with `isError`, so that the caller can read it and correct the call ([study 01](research/studies/01-the-protocol-as-it-stands.md)), and the page says so.

### The answer

16. **Decided 2026-12-08: a reply holds a page of the answer, the first rows whose text fits, and the text and the structure are both made from that one page.** This is the first landing's choice L1 on its side (a), the side it recommended: the structure holds exactly the rows the text shows. It is taken here without a change to the renderer, by choosing the rows first and drawing them whole. `to_call_tool_result` keeps the signature that spec 1's decision 32 leaves and gains one keyword after `structured`: `pageable: bool = False`, true when the answer is one page of a listing in path order. For an answer that is not a `Run`, a new helper `_page`, under `_shown_payload`, does this:
   - **The rows considered.** `REPLY_ROWS: Final = 10_000` is declared in the adapter. Only the first `REPLY_ROWS` rows of an answer are considered. No row after them is drawn, converted or encoded, whatever the answer holds. 10,000 is the batch the Python verbs support, so the answer to such a batch is considered whole.
   - **A page of `k` rows** is `answer.model_copy(update=...)` holding the answer's first `k` rows, with the answer's own errors. When `k` is all the answer's rows, the page is the answer. When rows are left out and `pageable` is true and `k` is at least 1, the page's `next_after` is the path of its last row, and nothing else is added: a page may be short, and a key is always a row that was shown. Otherwise one warning is added to the page's errors: `classified(ErrorKind.truncated, severity=Severity.warning, detail=f"{n} rows are not in this reply, from {path} on", data={"vfs.elided": {"rows": n, "first": path}})`, where `n` counts every row of the answer the page lacks and `path` is the first of them. For `read` the detail ends `; a body too long for one reply is read in parts with range`.
   - **The search for `k`.** It starts at the rows considered. The page is drawn with `page.to_str(projection=projection, budget=None, max_errors=PAYLOAD_ERROR_BUDGET)`. When the text is within the budget and a structure is to be sent, the page is converted with `page.to_payload(max_errors=PAYLOAD_ERROR_BUDGET)` and encoded once as compact UTF-8 JSON, and the encoding must be within `PAYLOAD_BYTE_BUDGET`, declared in the adapter as `4 * 1024 * 1024`. A page that passes is the reply. On the first miss `k` becomes `max(1, min(k - 1, k * 15 * limit // (16 * size)))`, where `size` is what was measured and `limit` the budget it missed. On each later miss `k` is halved, and a miss at `k = 1` gives the page of no row. So a page is drawn at most `2 + ceil(log2(REPLY_ROWS))` times, 16, the rows drawn sum to at most three times `REPLY_ROWS`, and a page is converted only after its text has fit.
   - **No row fits.** When the first row alone does not fit, the page holds no row and the warning, and the reply never holds part of a row. A file whose text is over the budget is read in parts with `range`, and the warning says so. Should the errors alone pass the budget, the text is `page.to_str(budget=limit, ...)`, the renderer's own cut as built.
   - **A `Graph`** is whole or absent. `traverse` answers nodes and the edges between them, and a prefix of the nodes is not a walk. When the whole graph does not fit, the page holds no node and no edge, and the warning's record is `{"vfs.elided": {"nodes": <count>, "edges": <count>}}` with the detail `the walk does not fit in one reply; lower limit or depth`. With the default `limit` of 128 nodes a walk fits.
   - **The text** is the page's text, on every revision and with `structured=False`. When the page is the answer, it is `answer.to_str` as built. Run: [output3.txt](research/studies/experiments/04-the-verb-tools/output3.txt), section 2: one draw of 60,999 characters, a second of 503 rows in 30,756 characters ending `more: after=<key>`, and the next call returns the other 497 rows.
   - **The structure**, when `structured and carries`, is the page's payload with its keys in this order: `success`, `ops`, `next_after`, `errors`, then the lists. `to_payload` writes `next_after` last (run: output3, section 2, "keys in order"), and the adapter moves it, so a client that cuts the structure keeps the key and the warning. The lists are `rows` for a `Rows` and a `Ranking`, and `nodes` and `edges` for a `Graph`. Bytes are never carried: `to_payload` leaves a row's `data` out by default (`src/vfs/results/envelope.py:317-349`).
   - A `Run`, which is `exec`'s answer, takes the projection that spec 1's decisions 30 to 33 leave, unchanged here: the output its text showed, the warning when it was cut, standard output cut first, `[exit code: N]` as the last line when the exit is not 0, and `(no output)` for a silent success. A reply of `exec` and a reply of `cli` differ in one thing: `exec` carries the structure.
   - `isError` is `not answer.success`, as built. The warning does not change it.
   - On the two older revisions, and so on a request that names no revision, the reply is the page's text and the verdict.

   The reasons for this side and this way of building it:
   - It is the side the first landing recommended for 0.1.0, "because the verbs list's own reader is built after 0.1.0", and the side that can be widened later without breaking a caller. The whole answer as structure cannot be narrowed after a release.
   - A harness that shows the structure in place of the text sees the same rows either way ([study 05](research/studies/05-how-clients-treat-a-server.md), recommendation 4).
   - A changing verb's text is a summary that counts its rows and draws none (`src/vfs/results/render.py:1015-1030`). A page of those rows fits whole, so a write of 10,000 files still carries 10,000 rows with their vids, in 2,780,053 bytes (run: output section 6). The hole that the rows the text showed would have left is closed by the rule "the rows the text accounts for".
   - Choosing the rows before drawing needs no line of the renderer, which is held at its line count. The other way to the same side, a cut that reports which rows it showed, grows that file.
   - Every budget holds before the work it bounds: rows before drawing, text before conversion, and one encoding of at most `REPLY_ROWS` rows before a page is sent.

17. **Decided 2026-12-08: `to_payload` never raises on bytes outside a row, by four rules decided here, and the build's first commit builds them.** A verb's payload reaches a wire for the first time here, and `to_payload` raises `PydanticSerializationError` on bytes in an error's `data` today (run: output section 7). The rules come from [an earlier draft](../2026-12-04-a-payload-never-raises-on-bytes-outside-a-row/spec.md), which is not reviewed and was written against another commit. They are restated here, checked against `c6a16bb4`, and this decision is their owner; that draft is closed by it. The change is in `Outcome.to_payload` (`src/vfs/results/envelope.py:317-349`), a file of 939 lines with no entry in the line baseline.
   - Under the default, a `bytes` value anywhere in an error's `data`, or in an extra field of the answer, is replaced by the string `"[bytes <n>B]"`, where `<n>` is its length. Reason: a row's `data` is left out under the same default, and the size says what was left behind.
   - Under `include_bytes=True` such a value is written as URL-safe base64, the encoding a row's `data` takes (`src/vfs/models/entry.py:525`). Reason: one encoding for every byte `to_payload` writes.
   - The walk runs on the copy `to_payload` already builds. It visits the errors and the extra fields, goes into dictionaries and lists, and visits no row, so it is bounded by the errors, which the wire rolls to 100, and by the extra fields.
   - `from_payload` is unchanged. A placeholder reads back as a string.

   The draft's one choice, a placeholder or a refusal of the whole payload, is taken as the placeholder: it is additive, and the outbound half then never raises, as the inbound half never does.

18. **Decided 2026-12-08: the rows a call asks the kernel for are bounded by `WIRE_PAGE_ROWS = 1_000`, wherever a verb has an argument that bounds them, and a listing is continued with `after`.** `call_verb` applies the bound before the verb is called.
   - `ls` with no `paths`, `tree`, and `glob` with no `max_count`: a `limit` left out becomes 1,000, and a `limit` above 1,000 is lowered to 1,000. Lowering loses nothing, since the reply carries the key of the next page. These calls are the ones passed to the adapter with `pageable=True`.
   - `search` and `traverse`: a `limit` above 1,000 is refused, `classified(ErrorKind.invalid, detail="<op>: limit must be at most 1000 over MCP")`. Neither verb has a key, so a lowered `limit` would drop rows without saying so. Their defaults stand, 10 and 128.
   - `glob` with `max_count`: a `max_count` above 1,000 is refused in the same words, with `max_count` for `limit`. It bounds the rows of the whole answer (`src/vfs/base.py:1642-1643`), and `glob` refuses it beside `limit`.
   - `grep` has no argument that bounds its rows. Its answer is bounded by the kernel's own wall of 10 seconds for a matching stage, by the deadline of decision 25, and in the reply by `REPLY_ROWS`.
   - A batch form, which is many paths or many entries in one call, is bounded by the request's body. A batch `ls` takes no page, so each directory named answers every child, and the reply considers the first `REPLY_ROWS` rows.

   The reply's text ends `more: after=<key>` while rows may follow, and the structure carries the same key as `next_after`: both are read from the one page. The caller sends that key as `after` to get the next page. No cursor argument is added and no cursor is kept by the server: the key is a path, and any copy of the server continues from it. A page is cut in two places, by the kernel at the `limit` and by decision 16 at the budgets, and the key is right in both, since a listing's rows arrive in path order. The reasons:
   - The listing spec's ruled choice is that the kernel has no default page and each front passes its own. With none, a call that names no `limit` on a directory of 10,000 entries reads and draws all 10,000 (run: output section 5).
   - 1,000 rows is the page the listing spec named for a default. Its text fits the budget for paths of up to about 32 characters, and for longer paths decision 16 shortens the page.
   - A read must cost what it returns. A `limit` with no maximum would let one call ask the kernel for the whole corpus.
   - None of this bounds the corpus or a Python caller. Every row is still reached, a page at a time, and the Python verbs are unchanged.

   A batch reply holds one row for each path that was served and one error for each that was not, in one answer. `success` is false when any path failed, so `isError` is true while the rows that were served are still in the reply. Run: output section 5, "batch read: success False rows 2 errors 1".

19. **Decided 2026-12-08: a refused verb is a reply and never a protocol error, and the caller reads why in both views.** The text is the answer's text: one line for each error, with the kind's phrase, its hint and whether a retry helps. The structure's `errors` holds each classified error as `to_payload` writes it: `kind`, `message`, `severity`, `retryable`, and `path`, `source` and `data` where the error has them. Run: output section 8, the two "payload" lines. On the two older revisions the text is the whole reply. Which kind a caller meets is the kernel's decision and is not changed here: the anonymous caller meets `vfs.unauthenticated`, a named caller meets `vfs.not_found` for a path it may not see and `vfs.permission_denied` for a write it may not make where it can see the place (run: output section 8); the review's probe 3 saw `vfs.not_found` for a write beneath a prefix the caller cannot see. The test pins what the kernel gives. A tool that is not in the list served at an address, a never-served verb included, is spec 1's protocol error, `-32602` with the words `unknown tool` (its decision 19), and `call_verb` is not reached.

20. **Decided 2026-12-08: the seam is spec 1's decision 16, and this spec supplies one builder to it and decides nothing of its shape.** `verbs_list` returns a `ToolList` whose `definitions` is the lookup of decision 3 and whose `call` is `call_verb`. `call_verb` takes spec 1's `ToolCall` and returns spec 1's `ToolReply`, built by spec 1's `tool_reply` (its decision 17). So the outcome word of a call's record is spec 1's rule and not this spec's: `ok` for an answer with no error, else the kind of the first error that is not a warning, else the kind of the first warning. A bad argument is recorded as `vfs.invalid`. The warning of decision 16 is added to the page and not to the answer the verb gave, so a reply that left rows out and failed in no other way is recorded as `ok`. A call stopped at its deadline is recorded as `vfs.timeout` (decision 25). Spec 1 owns everything around the two functions, by its decision 19: `on_list_tools` and `on_call_tool`, the check that a called name is in `names`, the answer to an exception out of a handler, and the cache hint of a list on 2026-07-28. Its decision 34 owns the record. Neither `verbs.py` nor `schemas.py` imports the server, and `verbs.py` imports `tools.py` for the three types, `tool_reply` and `VERBS_PATH`.

### Size, modules and caches

21. **Decided 2026-12-08: the wire sets no limit on how many entries a call carries, and the body cap is the only bound.** Spec 1 refuses a request body over 4 MiB, its `REQUEST_BODY_BYTES`, with HTTP 413 before it is a tool call (its decisions 21, 22 and 41). This spec adds no count. 10,000 paths are 170,011 bytes and 10,000 one-character entries are 400,013 bytes (run: output section 6), so a 10,000-entry call fits whenever its bodies do. A write whose bodies sum past the cap is sent as several calls. A single body over the cap is written in parts with `append`, which takes `content` or `data`. The Python verbs keep their contract of 10,000 entries in one call unchanged, and nothing here bounds the corpus. Over stdio there is no body cap and the same code runs.
22. **Decided 2026-12-08: two modules hold the work.** `src/vfs/mcp/schemas.py` holds `WITHHELD`, the four element shapes, `input_schema`, `output_schema` and `call_args`. `src/vfs/mcp/verbs.py`, which spec 1 lands with two empty names, holds `VERB_TOOLS`, `NEVER_SERVED`, `DESTRUCTIVE_TOOLS`, `DESCRIPTIONS`, `WIRE_PAGE_ROWS`, `verb_tools`, `verbs_list` and `call_verb`. `schemas.py` is the twelfth file of the package, as spec 1's decision 6 counts it. `src/vfs/mcp/adapter.py` gains `PAYLOAD_BYTE_BUDGET`, `REPLY_ROWS`, the keyword `pageable` and the helper `_page`, in the four places that "Builds on" names, after spec 1's changes. `src/vfs/results/envelope.py` takes decision 17, and `src/vfs/params.py` the wordings of decision 10. No line of `src/vfs/results/render.py` or `src/vfs/results/cut.py` changes. `vfs.mcp` exports none of these names, by spec 1's decision 6: a host calls `serve`, and these are its parts.
23. **Decided 2026-12-08: `output_schema(op)` is one of four dictionaries, chosen by the verb's answer type.** Each is `{"type": "object", "properties": {...}, "required": ["success", "ops", "errors"]}` with `success` a boolean, `ops` an array of strings and `errors` an array of objects. The properties add `rows` and `next_after` for a `Rows`, `rows` and `legs` for a `Ranking`, `nodes` and `edges` for a `Graph`, and `stdout`, `stderr` and `exit_code` for a `Run`. The object is open, and only the three common names are required. The reason: MCP requires every reply of a tool with an output schema to match it, a failed reply and a cut reply included, and these three names are in every payload. A new field in a row then breaks no client's check.
24. **Decided 2026-12-08: everything that does not depend on a call is built once, and nothing is cached by request.** `input_schema` and `output_schema` are built once for each verb, at first use. `verbs_list` builds the three list shapes at start (decision 3), and a `tools/list` request is a lookup among them. `verb_tools` holds no cache of its own.
25. **Decided 2026-12-08: a verb call runs under the file system's deadline for a call, and a call that passes it is cancelled and answered `vfs.timeout`.** This answers what stops a verb call. Spec 1 decides the deadline for a line (its decision 27), and quotes this decision for a verb call where it takes the deadline as every call's stop over HTTP, the length of a stop's grace, the bound of the departure from Article 5 and a row of the limits (its decisions 35, 38, 40 and 41).
   - **The deadline** is `call.fs.shell_budgets["deadline_ms"]`, the budget that spec 1's decisions 10 and 27 add: 30,000 ms unless the host set another. One number bounds every tool call, a line and a verb alike. So the page's sentence "The deadline is what stops a call" holds at both addresses, and the grace of spec 1's decision 38, which is that number and five seconds, covers a verb call with no change. A verb tool takes no `timeout_ms`: its arguments are its verb's.
   - **Where it is applied.** `call_verb` makes `Deadline.after(deadline_ms / 1000)` once, before it calls the verb (`src/vfs/deadline.py:47`), and awaits the verb inside `asyncio.timeout(deadline.remaining())`. This is the tree's law for a bounded stage: one absolute instant made at the stage's entry (`src/vfs/deadline.py:1-19`). The verbs take no deadline argument, so the instant is enforced by cancelling the wait, as `asyncio.wait_for` already does for a storage's close (`src/vfs/base.py:621`). A line's deadline is checked by its machine between slices and so does not reach a verb that waits on storage (spec 1's decision 35). A verb awaited directly has no such gap.
   - **What the cancel does** is the tree's cancellation contract ([Cancellation](../../documentation/maintainers/cancellation.md)). A cancelled call leaves its storage whole. A cancelled write has changed nothing or has landed whole, never part, and the caller cannot know which. On SQLite the attempt in flight ends its statement and rolls back before the cancel is raised, so the reply follows the end of that attempt. A write that was admitted is therefore finished or not begun, in each storage it reached.
   - **The answer** is `refused(op, classified(ErrorKind.timeout, detail="the call's deadline passed"))`, through the adapter and `tool_reply` as any refusal. For a tool that is not read-only the error carries `data={"in_doubt": True}`, the key the error vocabulary gives a change that may have landed (`src/vfs/result_errors.py:64-68`). `isError` is true, the text begins `ERROR: Timed out: the call's deadline passed`, and the call's record carries `vfs.timeout`. A caller reads state before it sends a change again, or sends it again with the same `request_key`.
   - **What it does not bound.** The projection of decision 16 runs after the verb and outside the deadline. It is bounded by its own budgets.
   - **Cancellation and progress.** Over stdio a client's cancel reaches a verb call as it reaches a line, by spec 1's decision 36, under the same contract. Over HTTP nothing reaches a call that has started but this deadline and a stop of the server. No progress is sent on either transport.
   - **The constitution.** Article 5 says "Long-running ops expose progress and cancellation when the transport allows. MCP surfaces MUST carry them" (`context/standards/constitution.md:124`). This decision meets it for cancellation over stdio. It departs from it for progress on both transports and for cancellation over HTTP, where the transport as ruled holds no session and no stream. That is the departure spec 1's decision 40 names, which covers the verb tools for the same reason and is bounded the same way: no tool call outlasts the deadline. The condition under which that decision says the departure ends, a tool "whose run is not bounded by the call's deadline", does not arise.


## Cost

No statement, lock or stored row is added. Every figure is costed on the Python the wire adds around one verb call.

- **Per list.** `tools/list` is a lookup among three lists built once at start, each of at most nineteen tools and at most 32,768 characters, under 100 KB held in all. The capabilities are read once for each start of the server and at no request. A list costs the client that carries it about 26,000 characters on every turn where its harness does not defer definitions, which is the reason the page sends a harness to `/mcp` and its one tool.
- **Per verb call, the centre.** The reference deployment issues about 150,000 verb calls a day, about 5 a second and about 20 a second at peak. Were every one a verb tool, each would add: one pass over the argument names, at most sixteen; one clock read and one timeout scope; one verb call; one drawing of the page; one `to_payload`; one JSON encoding; and one `tool_reply`, which reads the answer's errors once. The median directory holds 2 files, and a 2-row listing's payload is 992 bytes (run: output2). So the centre is about 1 KB drawn once and encoded twice, once here to measure it and once by the SDK to send it: about 300 MB of JSON encoding a day across 150,000 calls.
- **Per verb call, a full page.** A listing asks the kernel for at most 1,001 rows. A page whose paths are long is drawn twice: 1,000 rows, then the 503 that fit (run: output3, section 2). Its 503 rows convert to 253,638 bytes. `to_payload` of 1,000 rows was measured at 3,025 profiled calls (run: output2).
- **Per verb call, the bound.** Whatever the answer holds, the wire draws a page at most 16 times, draws at most 30,000 rows in all, converts a page only after its text has fit, and encodes at most 10,000 rows at a time. Before these bounds the same call converted and encoded every row: about 640 MB of JSON for a `grep` of a word in a tenth of 10,000,000 files, and about 4.6 GB for a `tree` of the root with a `limit` of 10,000,000, by the review's arithmetic at 463 bytes a row. Now the `tree` asks the kernel for 1,001 rows, and the `grep`'s reply considers 10,000 rows, at most 4.6 MB encoded once.
- **What the kernel holds.** The wire does not bound what a verb builds where the verb has no argument for it. A `grep` that matches 1,000,000 files, a batch `ls` of a directory of 1,000,000 children and a `read` of 10,000 large files each build their whole answer in the kernel before the wire sees a row, as they do for a Python caller. The wall of 10 seconds on a matching stage and the deadline of decision 25 bound the time, and nothing in this spec bounds the rows. That is the kernel's profile, and a row bound on `grep` is a change to the verb.
- **Per verb call, the deadline.** At most `deadline_ms` of kernel work for each call, 30 seconds by default. At the peak of 20 calls a second, calls that all ran to the deadline would be 600 in flight, where today the number has no bound. A write cancelled at the deadline holds its locks until its rollback, which the cancel starts.
- **Per batch.** A 10,000-entry write returns a payload of 2,780,053 bytes (run: output section 6), inside both budgets, so a caller gets every row and every vid in one drawing and one encoding. In flight, one such call holds its decoded body of at most 4 MiB, its entries, its answer and its payload, an estimated 15 MB, for the length of the call. The nightly batch of the reference deployment is 100 calls of the Python verbs. Sent over HTTP at the median 4 KB body, 10,000 files are about ten calls under the body cap, which is a cost of that transport and not a limit of the store.
- **Validation of a batch.** `call_args` makes one type check for each element of an array and for each field of an element, builds one `Entry` or `Edge` for each element, and makes one base64 decode for each `bytes` value. It is linear in the body, which spec 1 has already bounded.
- **Per index visit, per corpus, per lock.** Nothing is added. A verb tool reads and writes through the verbs alone.

## Left as it is

- The verbs, their arguments, their gate, their rights checks and their answers. A tool adds no behaviour to a verb.
- The renderer and the text budget. This spec changes no arrangement and no line of `src/vfs/results/render.py` or `src/vfs/results/cut.py`. The cut of a `Run` is changed by spec 1's decision 33, which adds `fit_streams` to `render.py` and sets that module's entry in `MODULE_LINE_BASELINE` (`tests/lint/allowlist.py:36`) to its new count; this spec adds no line to it.
- The `cli` tool and its reply, which are spec 1's decisions 25 to 33.
- `DEVELOPER_OPS` in `src/vfs/ops.py`, which other fronts read.
- `allow_scan`, which stays the caller's argument with its default of false.
- The errors section of a text. A failed answer with no rows is printed as today, after its errors are rolled to 100 distinct keys.
- What a verb builds in the kernel. `grep` keeps its answer of one row for each matching file.

## Tests

`tests/mcp/test_schemas.py`:

- `test_every_offered_verb_has_a_schema_built_from_its_parameter_rows`, once for each of the nineteen: the property names are the verb's rows less `WITHHELD`, in order, and `required` is the rows marked required.
- `test_the_arguments_offered_are_the_table_written_out`: each tool's offered names equal a literal mapping in the test file, the table of decision 11, so a row added to `PARAMS` fails until it is placed there or in `WITHHELD`.
- `test_no_schema_names_a_withheld_argument`, over every schema and every nested object.
- `test_each_element_shape_matches_its_class`: the fields of `EditOperation`, of `TwoPathOperation`, of `Edge` less `distance`, and the four named fields of `Entry`.
- `test_every_schema_uses_only_the_keywords_every_client_keeps`: a walk of every schema finds only the eight keywords of decision 8, a `type` that is one string, and a root that is a closed object.
- `test_every_schema_is_valid_under_draft_07_and_under_2020_12`, with `jsonschema`'s two `check_schema` calls. `jsonschema` joins the dev group of `pyproject.toml`, as spec 1's decision 2 asks of a test that imports it.
- `test_each_schema_each_description_and_the_whole_list_stay_inside_their_budgets`, for each of the three list shapes.
- `test_no_description_names_a_python_thing`: none of the seven words of decision 10.
- `test_a_listing_limit_says_the_page_the_wire_serves`: the description of `limit` on `ls`, `tree` and `glob` ends with the suffix of decision 10, and on `search` and `traverse` does not.
- `test_call_args_turns_each_wire_value_into_its_python_value`, once for each row of decision 7's table.
- `test_call_args_refuses_an_unknown_argument_and_names_the_arguments`, with `authority`, `provenance` and an entry's `owner_id` among the cases.
- `test_call_args_refuses_a_wrong_json_type_without_echoing_the_value`, with a boolean sent as an integer, a string sent as a `weight`, and an integer sent as an edit's `old` among the cases.
- `test_call_args_refuses_what_an_elements_class_refuses_and_never_raises`: an edge whose `source` is `/`, an `edge_type` of `fs` and of `a/b`, an entry whose path holds a NUL, and one whose path is over 1,024 bytes; each is one `vfs.invalid` that names the element and the field and holds no part of the value.
- `test_call_args_refuses_base64_that_is_not_strict`, a value in the URL-safe alphabet among the cases.
- `test_a_null_argument_is_an_argument_left_out`.
- `test_a_schema_is_built_once_for_each_verb`: a spy on the builder counts one build across two reads.

`tests/mcp/test_verbs.py`:

- `test_the_tool_list_and_the_verbs_cannot_drift`: `set(VERB_TOOLS) | NEVER_SERVED == ALL_OPS`, the two share no name, `DEVELOPER_OPS` and `GRANT_OPS` are inside `NEVER_SERVED`, no name is in `FRONT_METHODS` or `MANAGEMENT_METHODS`, and `DESCRIPTIONS` and `DESTRUCTIVE_TOOLS` name only tools of the tuple.
- `test_the_list_is_the_offered_verbs_the_file_system_declares`: eighteen on a default file system, nineteen on one whose stub storage declares `exec`, each in the tuple's order.
- `test_a_collection_of_names_lists_exactly_those_tools_in_table_order`.
- `test_verbs_list_reads_the_capabilities_once_and_is_none_with_no_tool`: a spy counts one call of `fs.capabilities()` across the build, five lists and ten calls; the list's `key` is `verbs`, its `path` is `VERBS_PATH`, and its `names` equal the names of every shape.
- `test_the_hints_follow_the_op_classes`: read-only and idempotent exactly on `READ_OPS`, destructive exactly on `DESTRUCTIVE_TOOLS`, open world on `exec` alone, all four present on every tool.
- `test_a_tool_hinted_not_destructive_changes_no_row_that_exists`: `mkdir`, `restore` and `copy` are each called onto a held file and a held directory; each is refused `vfs.exists` or answers `unchanged`, and the vid and the body there, read as the system, are the same. `mkedge` onto an edge that exists answers `updated`, which is why it is in the set.
- `test_the_list_is_shaped_by_revision`: no hints on 2024-11-05, no output schema on the two older revisions, and every list passes `mcp_types.methods.serialize_server_result("tools/list", revision, ...)` on all five.
- `test_each_tool_round_trips`, once for each of the nineteen, `exec` against the stub storage: wire arguments in, the reply's text equal to the Python verb's `to_str` on a twin file system, the structure valid against the tool's output schema, and the reply passing `serialize_server_result("tools/call", revision, ...)` on all five revisions.
- `test_call_verb_refuses_a_name_outside_the_tuple`: each of the seven names of `NEVER_SERVED` raises `LookupError`, and a spy counts zero calls of any verb.
- `test_a_call_reaches_its_verb_once_with_the_callers_authority`: a spy counts one call of the verb and zero of any other, and the authority is the `ToolCall`'s caller.
- `test_a_reply_carries_the_outcome_word_of_its_answer`: `ok` for a served call, `vfs.invalid` for a bad argument, the refusal's kind for a refused verb, `vfs.timeout` for a call past its deadline, and `ok` for a reply that left rows out.
- `test_an_exec_reply_ends_with_its_exit_code_and_a_silent_one_says_no_output`, against the stub storage, with the structure present.
- `test_mkedge_is_stamped_agent_and_cannot_be_sent_a_provenance`.
- `test_a_listing_with_no_limit_is_served_one_page_and_continues_from_its_key`: 1,000 rows asked of the kernel, then the rest; the union of the pages is the directory and no path comes twice; the text's key and the structure's key are equal on every page.
- `test_a_limit_above_the_page_is_lowered_for_a_listing_and_refused_where_no_key_exists`: a spy sees `limit=1000` reach `ls`, `tree` and `glob`; `search`, `traverse` and `glob` with `max_count` above 1,000 are `vfs.invalid` with zero calls of the verb.
- `test_a_batch_listing_and_a_glob_with_max_count_take_no_default_page`.
- `test_a_bad_argument_is_answered_before_any_dispatch`: zero calls of the verb, `isError` true, the page's words in the text, and `vfs.invalid` as the kind in the structure.
- `test_a_refused_verb_carries_its_kind_and_data`: a stale `if_vid` gives `vfs.conflict` with the `vid` there now, and each of the three caller cases of decision 19 gives the kind the kernel gives.
- `test_a_batch_reply_holds_the_rows_served_and_the_errors_of_the_rest`.
- `test_a_write_of_ten_thousand_entries_is_one_call_and_returns_every_row`, marked `slow`: through `call_args` and `call_verb`, one call of the verb, 10,000 rows in the structure, no warning, one drawing and one encoding.
- `test_a_verb_call_past_its_deadline_is_cancelled_and_answered_timed_out`: a file system built with `shell_budgets={"deadline_ms": 50}` over a stub storage whose read waits on an event that is never set. The stub counts one `CancelledError`, the reply is `vfs.timeout` with `isError` true, and the next call is answered. No time is asserted.
- `test_a_write_past_its_deadline_is_whole_or_absent_and_says_in_doubt`: the same with a write that waits before its commit. The reply's error carries `in_doubt` true; read as the system, the file holds its old vid and body, or the new body whole; and a second write lands.
- `test_a_call_inside_its_deadline_is_not_cancelled`: the stub counts zero cancellations across each of the nineteen round trips.
- `test_a_verb_tool_never_returns_a_row_its_caller_may_not_see`: two named callers and one grant. For each of the eight read tools called as the caller without the grant, no path under the granted directory is in the text or the structure, counts included. For each changing tool, the call is refused and the row's vid, read as the system, is unchanged.
- `test_a_never_served_verb_is_an_unknown_tool_at_both_addresses`: through spec 1's server, each of the seven names, `cli` at `/mcp/verbs` and `add_mount` are answered with the protocol error at `/mcp` and at `/mcp/verbs`, with zero calls of any verb.

`tests/mcp/test_adapter.py`, added after spec 1's changes, none of which is edited here: the nodes at `:133`, `:148`, `:151`, `:171`, `:235` and `:343`, the node at `:253` as spec 1 renames it, the node at `:416` that spec 1 deletes, and spec 1's three added nodes:

- `test_a_page_is_the_rows_its_text_shows`: for a listing, a batch read, a search and a batch write, each over and under the budget, the rows of the structure are exactly the rows the text draws or counts, in the answer's order, and `structured=False` gives the same text and no structure.
- `test_a_cut_listing_carries_one_key_in_both_views_and_no_warning`: the text ends `more: after=<key>`, the structure's `next_after` is that key and is written before `rows`, and the listing continued from it returns the rest with no gap and no repeat.
- `test_an_answer_with_no_key_says_what_it_left_out`: the warning's record counts the rows the page lacks and names the first, in the text and in the structure, and `isError` is unchanged.
- `test_no_row_past_the_rows_considered_is_drawn_or_converted`: an answer of 25,000 rows; a spy on the row type counts at most 30,000 rows drawn, at most 16 drawings, and no conversion of a row past the 10,000th.
- `test_a_page_is_converted_only_after_its_text_fits`: spies count drawings and conversions; a page whose text missed is never converted.
- `test_a_payload_over_the_byte_allowance_shortens_the_page`: with the allowance lowered, the text and the structure still hold the same rows.
- `test_a_row_that_does_not_fit_alone_is_left_out_whole`: a `read` of one file longer than the budget replies no row, the warning naming the path and `range`, and no part of the body.
- `test_a_walk_that_does_not_fit_is_absent_and_says_so`.
- `test_a_reply_never_raises_on_bytes_in_an_errors_data`.

`tests/mcp/test_adapter.py`, edited: `test_an_answer_of_rows_is_its_budgeted_text_and_its_verdict` (`tests/mcp/test_adapter.py:302-310`), built on `dev`. On a structured revision an answer of rows now carries its structure, and a listing of 10,000 rows replies a page of whole rows where it replied the renderer's cut. The module docstring of `src/vfs/mcp/adapter.py`, lines 17 to 18, is rewritten to say so, and `scripts/docs.sh check` is run for it.

`tests/results/test_outcome.py`, added, for decision 17:

- `test_bytes_in_an_error_or_an_extra_never_raise`: `to_payload()` of an answer whose error `data` holds `b"\xff\xfe"` and whose extra field holds `b"abc"` returns `"[bytes 2B]"` and `"[bytes 3B]"` in their places.
- `test_include_bytes_carries_bytes_outside_a_row_as_base64`: under `include_bytes=True` the same values are their URL-safe base64.

The leak test, the paging test and the two deadline tests are parametrised over `ENGINE_LEGS` (`tests/support/server_schemas.py:69`) and open their storage with `server_storage` (`tests/support/server_schemas.py:81`), beside their SQLite case. The Postgres leg carries the `postgres` mark, which the collection hook deselects when `VFS_TEST_POSTGRES_URL` is unset (`tests/conftest.py:249-252`).

## Scope

In:

- The list of verb tools, their schemas, hints and descriptions, `verbs_list`, `call_args`, `call_verb`, the bound on the rows a call asks for, the deadline of a verb call, the page of a reply with its three budgets, the output schemas, the rewording of fourteen `doc` lines, and `jsonschema` in the dev group.
- The wire adapter's landing 2, a verb's structured answer, with its choice L1 taken on side (a) in decision 16, L3 taken as the byte allowance of that decision, and L4 left untaken: errors are not moved before rows.
- The wire adapter's landing 4, the tool list and schemas, with L5 taken in decision 12 and L6 taken as the table stands: `append` stays an argument of `write`.
- Of [the folded directories](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md): the wire adapter, in the two landings above, and a payload never raises on bytes outside a row, whose rules decision 17 decides.

Out:

- The server, the routes, the caller, the seam's types and helpers, the `cli` tool, the unknown-tool error, the body cap and the log record. They are spec 1's.
- The wire adapter's landing 3: media blocks, resource links and the `vfs://` codec. It stays with the source spec's decisions 7 and 8. A `read` of a file held as bytes replies with what its text prints today and carries no bytes in the structure.
- The wire adapter's landing 5: reading a reply back into an answer. It stays with the source spec's decisions 10 and 11 and with the work that mounts a served vfs, which ruling 31 places after 0.1.0.
- [A run read from a payload with a bad field](../2026-12-07-a-run-read-from-a-payload-with-a-bad-field-does-not-read-as-success/spec.md). It stays with landing 5: this spec writes a `Run` for `exec` and reads none.
- The first landing's choice L2, a ceiling on the errors section of a text. It stays open in that spec.
- A set of verbs whose repeat is safe, and an idempotent hint on any changing tool.
- A `grants` tool, and any tool that changes access.
- Progress, on either transport, and cancellation over HTTP. Decision 25 names the departure and bounds it by the deadline.
- A bound on the rows `grep` builds in the kernel, a page for a batch `ls`, and a prefix of a walk. Each is a change to a verb.
- A cut that reports which rows it showed, which the source spec's decision 4 planned inside the renderer.

## What the docs must say

Each sentence is in [The MCP Server](../../documentation/reference/mcp-server.md). The page is not edited here.

1. Line 315: "A verb the file system does not offer, such as `search` with no embedder, is not listed." The example is false on `dev`: `search` is declared with no embedder and answers by words alone. Buildable wording: "A verb the file system does not offer, such as `exec` where no storage runs anything, is not listed. A default file system lists eighteen tools."
2. Line 321: "`grant`, `revoke`, `set_posture`, `add_member`, `add_mount` and `destroy` are a host's calls and are never served." The tree has two more verbs the page neither offers nor excludes, `grants` and `remove_member`, and `add_mount` is not a verb. Buildable wording: "`grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member` and `destroy` are a host's calls and are never served, and neither is any call that adds or removes a mount."
3. Line 321: "No tool changes access or mounts." It holds for the verb tools. It does not hold for `cli` on `dev`, where the shell runs `grant` and `revoke` as programs (`src/vfs/shell/programs.py:228`, `241`). Buildable wording for this section: "No verb tool changes access or mounts." What a `cli` line may change is spec 1's decision 26, and point 14 of its "What the docs must say" words it for the page.
4. Line 317: "takes its verb's arguments, as Operations lists them, less the ones only a host may pass: `authority` is the request's caller and cannot be sent." Two more facts belong there: `mkedge` takes no `provenance`, and a value has a JSON form. Buildable wording to add: "`mkedge` takes no `provenance`: an edge made over MCP is recorded with the provenance `agent`. Bytes are sent as base64, a set as an array, and a pair as an object."
5. Line 317: "The reply's text is the text the verb's answer prints, cut to the same 32,768 characters". The reply is cut by whole rows, and the line says nothing of the structure or of pages. Buildable wording: "The reply holds the first rows of the answer whose text fits in the same 32,768 characters, and never part of a row. From revision 2025-06-18 it also carries exactly those rows as `structuredContent`. A reply that leaves rows out gives the key of the next page or says how many it left out. `ls`, `tree` and `glob` return at most 1,000 rows and a key, and `after` with that key returns the next rows. A file too long for one reply is read in parts with `range`."
6. Line 181: "`"verbs"` is every verb the file system offers". The file system also offers the seven verbs never served. Buildable wording: "`"verbs"` is every verb tool the file system offers".
7. The table under "Limits" needs three rows: the rows of one listing page, 1,000; the rows of one reply, 10,000; and the structured answer, 4 MiB. Its row "A line's deadline" becomes "A call's deadline", since decision 25 gives a verb call the same one.
8. Line 362: "A line that has started runs to its end or to its deadline, and its writes are kept. The deadline is what stops a call." The second sentence is true of a verb tool only by decision 25. Buildable wording to add: "A call of a verb tool runs under the same deadline. A call that passes it is stopped and answered as timed out, and a change it was making has landed whole or not at all; the reply says the change is in doubt."
9. Line 317, to add: "A `limit` above 1,000 is lowered to 1,000 for `ls`, `tree` and `glob`, and refused for `search` and `traverse`."

## Earlier decisions this reverses

- The first landing's decision 9, that an answer that is not a `Run` carries no structure. Its decision 14 planned the change, and decision 16 here makes it.
- The first landing's text for an answer of rows that does not fit, the renderer's cut with its marker (`src/vfs/mcp/adapter.py:91-93`). Decision 16 replies a page of whole rows, with a key or a warning.
- The source spec's decision 2 where it takes the tool set as `ALL_OPS - DEVELOPER_OPS`. Decisions 1 and 2 here declare the set.
- The source spec's decisions 4 and 5 in their means and not in their end. The structure holds exactly the rows the text shows, as they and the roadmap's M1 criterion 2 ([roadmap](../../context/standards/roadmap.md), line 870) say. The block indices of decision 4 and the `WireBudgets` of decision 5 are not built: decision 16 chooses the rows before it draws them. The criterion's "one `truncated` warning" holds for an answer with no key, and a listing carries its key in place of a warning.
- The roadmap's M1 criterion 1 where it takes the list by subtraction: the list is `VERB_TOOLS` met with the capabilities.
- Decision 7 of [the earlier serve spec](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md) in two parts: the provenance of `mkedge` is `agent` for every call, not `user` for some, and the page of a listing is 1,000 rows, not the text budget in rows.
- The source spec's decision 3 where its destructive set holds `revoke`, which is no longer served, and lacks `chmod`, `mkedge`, `rmedge` and `exec`.
- [The earlier draft on bytes outside a row](../2026-12-04-a-payload-never-raises-on-bytes-outside-a-row/spec.md) as the owner of its four rules. Decision 17 owns them.

## Not checked

- Spec 1 was read whole on 2026-12-08 and is quoted by decision number. It is a draft under amendment, and nothing of it is built, so no line here was run against its code.
- No client was run. What each client keeps of a schema and does with a hint was read in its source: Codex at `origin/main` on 2026-12-08, where the three schema files are identical to the commit in `research/studies/refresh.log`; Gemini CLI and the Python SDK at their logged commits; the TypeScript SDK at `origin/main`, which has moved past its logged commit. The checkouts were fetched and not moved.
- Whether Codex keeps `additionalProperties` given as a schema was not read, so no schema uses that form.
- The deadline of decision 25 was not run. That `asyncio.timeout` inside a handler of the SDK, which runs on anyio, cancels the verb and returns to the handler was read in the cancellation page's account of anyio and was not executed. The two deadline tests are what hold it, on both engines.
- What a batch whose paths lie in more than one mount has done when it is cancelled between two mounts was not read. Each storage's part is whole or absent by the contract, and the reply's `in_doubt` covers the batch.
- That a listing's rows arrive in path order on every page, a merged page of several mounts included, was read in the listing spec's rule and not run for `tree`.
- What the text of a `read` prints for a file held as bytes was not read.
- The final descriptions were not measured. The 26,000 characters of the whole list is the measured 16,880 plus an estimate, and the budget test is what holds it.
- The three probes ran on the in-memory SQLite storage alone. No engine leg was run, and no test file was run.
- The size of an errors section holding 100 distinct keys was not measured.
- The five rewordings of decision 10 that come from the review's probes were taken from the review and their rows were not read again.

## Choices to confirm

1. **What a verb's structure holds.** Taken: exactly the rows the reply's text shows or counts, which is the first landing's side (a) and the roadmap's M1 criterion 2. The other, side (b): every row of the answer up to 4 MiB, whatever the text shows. The taken side can be widened later without breaking a caller, and it keeps a harness that shows the structure in step with the text. Its cost is that a file longer than one reply is read in parts with `range`, and a page of long paths holds about 500 rows. Side (b) serves a program in fewer calls and cannot be narrowed after a release.
2. **`grants` is not served.** The other: serve it as a ninth read-only tool, so that a program can ask who may reach a path. Adding it later is additive.
3. **A listing page is at most 1,000 rows, and a `limit` above it is lowered for `ls`, `tree` and `glob` and refused for `search`, `traverse` and `glob`'s `max_count`.** The others: no default and no maximum, as the Python verbs; another size; or a refusal for the listings too.
4. **The destructive hint is false for `mkdir`, `restore` and `copy` alone, and the idempotent hint is true for the eight read tools alone.** The other: every changing tool is destructive, which makes Codex ask before `mkdir`.
5. **`exec` is marked open world.** The other: closed, as the other eighteen.
6. **A reply carries no file bytes.** The other: a `read` whose `columns` names `data` carries it as base64, as `write` accepts it, with the byte allowance as its bound.
7. **Fourteen `doc` lines of the parameter table are reworded.** The other: leave them, and let a description say `None`.
8. **An edge made over MCP is recorded with the provenance `agent`.** The other: `user` when the token names no actor.
9. **A verb call runs under the line's deadline, `deadline_ms`.** The others: a budget of its own with its own name and default; or no deadline, with the departure from Article 5 named and a verb call bounded by its arguments alone, which is the review's fix text.
10. **A reply considers the first 10,000 rows of an answer.** The other: another number, or none, which leaves the drawing in proportion to the answer.
11. **A reply never holds part of a row.** The other: the first landing's text for one row that does not fit, its head and the renderer's marker, with no row in the structure.

## One line

Nineteen verbs are served as tools whose schemas are read from the parameter table, whose arguments are checked before dispatch, whose calls end at a deadline, and whose replies hold one page of the answer as text and as the same rows of data.
