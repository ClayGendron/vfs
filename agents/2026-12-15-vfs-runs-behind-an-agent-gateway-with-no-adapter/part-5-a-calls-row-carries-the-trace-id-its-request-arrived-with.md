# A call's row carries the trace id its request arrived with

A draft, written on 2026-12-15 and revised the same day after [its review](reviews/2026-12-15-part-5-spec-review.md), whose verdict was "Not yet"; every finding is applied, as listed under "Revised after review". Nothing is built. It was checked against `dev` at `c279eb26`; the branch's head, `020104d2`, changes nothing under `src/`, `tests/` or `documentation/` since that commit (EXECUTED: `git diff --stat c279eb26 HEAD -- src tests documentation` printed nothing). It is part 5 of [the plan for running vfs behind an agent gateway](plan.md), and it rules the choices that page assigns to part 5, with the plan review's changes of 2026-12-15 applied. It comes from lesson 7.5 of [the Solo.io research memo](../2026-12-15-solo-io-prior-art/2026-12-15-solo-io-governs-the-call-between-agent-and-tool-and-vfs-judges-the-rows-behind-it.md). It rests on the call log that [the call-log plan](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md) specified and that is built on `dev`. Every choice the rulings, the tree and the standards do not settle is taken on one side and listed under Choices to confirm.

## The outcome wanted

A call can be served over MCP from a request that carries a valid W3C trace context. Each call-log row of that call holds the trace id and the parent span id the request arrived with. An operator reads a trace id off a gateway's log or a tracing tool. With plain SQL, the operator then finds every `vfs_calls` row of that trace within a window of time.

- A request with no trace context stores nothing in the two columns, and its call is served as before.
- A request whose trace context is malformed or oversized also stores nothing, and its call is served as before.
- The two values are the client's word. They are not verified, and no rights check reads them, as with the `client` column.
- A direct Python caller can bind a trace context around its own calls, and those rows carry it too.

Said again: the gateway's record and vfs's record join on one key, the trace id, and that key decides nothing.

## Builds on

- **The plan.** It assigns this part the `vfs_calls` columns, the kernel format bump and the request-scoped context variable for the trace ([plan.md](plan.md), "What each part owns"), and the choices in its row of "Where each open choice is ruled". Decided by the plan: vfs emits no spans of its own.
- **The call log, built on `dev`.** `vfs_calls` has 36 columns at kernel format 3 (`src/vfs/models/kernel_rows.py:41`, `:100-142`). Each row is written behind the call by one background task, in single-row statements run by the driver's `executemany` (`src/vfs/kernel_store/calls.py:65-98`, `src/vfs/kernel_store/store.py:313-331`). This part keeps every decision of [the call log's part 5](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md). It relies on three of them. Every row is written behind (its decision 2). No index is made on `parent_call_id`, `session_id`, `job_id` or `request_key`, because each index is paid on every call (its decision 14). The `client` column is "not verified, and never read for rights" (its decisions 4 and 11, from ruling 72).
- **The request-scoped labels.** `client_scope` binds the client label in a context variable, and `CallLog.begin` reads it into the call (`src/vfs/call_ids.py:101-103`, `:172-184`, `src/vfs/call_log.py:568-585`). The trace follows the same path.
- **Parts 2, 3, 4 and 6 of this plan.** Parts 2, 3 and 4 are independent of this part, and parts 2 to 5 may be built in any order. Part 6 is built last, and its how-to page documents the trace id from this part's reference text ([plan.md](plan.md), "The order, and what waits on what"). Part 2 owns the order of work inside `_HTTPAuthMiddleware.__call__`, and this part does not change it (decision 6).

## Terms

- **W3C Trace Context.** The W3C standard for carrying a trace's identity across a request. Its `traceparent` field holds four dash-separated fields: `version`, `trace-id`, `parent-id` and `trace-flags`.
- **Trace id.** The 16-byte id of a whole distributed trace, written as 32 lowercase hexadecimal characters. Every hop of one trace shares it.
- **Parent span id.** The 8-byte id of the caller's span, written as 16 lowercase hexadecimal characters. The standard calls it `parent-id`. A span is one timed operation in a trace, such as a gateway's forwarding of one request.
- **Carrier.** The place a `traceparent` travels in. Here there are two: the HTTP request header `traceparent`, and the MCP request's `params._meta["traceparent"]`.
- **`_meta`.** The open map that every MCP request's params may carry, beside the method's own arguments.
- **`tracestate` and `baggage`.** Companion fields that carry vendor data and application data. This part ignores both.

## What the code does today

Each fact was read at `c279eb26` unless another source is named.

- **`vfs_calls` has no trace column.** The `client` column is its 26th, a `String(255)` (`src/vfs/models/kernel_rows.py:128`). The format is 3, and the store refuses any other format with `vfs.unavailable.schema` (`src/vfs/models/kernel_rows.py:41`, `src/vfs/kernel_store/store.py:796`, `:860-870`).
- **A call's labels are read when it begins.** `CallLog.begin` builds the `Call` with `session_id`, `request_key` and `client` (`src/vfs/call_log.py:568-585`). `finish` copies them into the row (`src/vfs/call_log.py:653-692`, `client` at `:679`). `begin_id_only`, used with `log=False`, carries no label (`src/vfs/call_log.py:561-566`).
- **`vfs.call_ids` imports no vfs module.** The lint holds it to the lowest rung (`tests/lint/test_code_shape.py:66`, `:105`). It imports the standard library and `python-ulid` only (`src/vfs/call_ids.py:9-24`).
- **The served tool handler binds the client label.** `on_call_tool` wraps the whole tool call in `client_scope(_client_label(ctx))` (`src/vfs/mcp/serve.py:787-792`). `_client_label` reads the client's reported name from the MCP session (`src/vfs/mcp/serve.py:744-754`).
- **The handler can reach the HTTP request's headers.** `_request_auth_for` reads `ctx.request.scope` to find what the middleware stored there (`src/vfs/mcp/serve.py:484-490`). The middleware sets that key on the ASGI scope before the MCP app runs and removes it after (`src/vfs/mcp/serve.py:649-654`). So `ctx.request` is the request that carried this message, and its `scope["headers"]` holds its raw headers. The middleware already walks the same list for `authorization` and `content-length` (`src/vfs/mcp/serve.py:561`, `:626`). Over stdio, `ctx.request` is `None`.
- **The handler can reach `_meta`.** `ctx.meta` is read today for `dev.vfs/members` (`src/vfs/mcp/serve.py:508-509`). In `mcp-types` 2.3.0 it is a `TypedDict` with `extra_items=Any`, an open map (`mcp_types/_types.py:80-97`, read in the downloaded wheel).
- **A verb run by a served line inherits the line's labels.** `test_a_served_call_names_the_client` asserts that the inner `read` of a served `cat` line carries the line's client label (`tests/mcp/test_serve.py:2491-2544`, the assertion at `:2543-2544`).
- **The MCP specification reserves `traceparent` in `_meta`.** Revision 2026-07-28 lists `traceparent`, `tracestate` and `baggage` as an exception to its key-prefix rule, "reserved for OpenTelemetry trace context propagation", whose values "MUST follow W3C Trace Context" (`docs/specification/2026-07-28/basic/index.mdx:359`, `:420-453` in `modelcontextprotocol/modelcontextprotocol` at `583690b`). SEP-414, which added it, is marked Final (`seps/414-request-meta.md:3`). The specification says nothing on which carrier wins when an HTTP header and `_meta` disagree.
- **The MCP Python SDK reads `_meta` only, and only for its own span.** In `mcp` 2.3.0, a client injects `traceparent` into `_meta` inside its own client span (`mcp/shared/jsonrpc_dispatcher.py:384-397`). A server installs `OpenTelemetryMiddleware` by default (`mcp/server/lowlevel/server.py:445-451`). That middleware opens a server span parented on `extract_trace_context(ctx.meta)` (`mcp/server/_otel.py:35-42`, `mcp/shared/_otel.py:44-60`). The span records nothing unless the host installs an OpenTelemetry SDK. Nothing in the SDK reads the `traceparent` HTTP header.
- **agentgateway puts the same value in both carriers.** It stamps the upstream request's `traceparent`, `tracestate` and `baggage` headers into `_meta`, overwriting any value there; its comment calls `_meta` "the only trace carrier for stdio upstreams" (`crates/agentgateway/src/mcp/upstream/mod.rs:125-141` at `17c9baa`, Apache-2.0). Its log record for each request carries `trace.id` and `span.id`. The trace id comes from its outgoing span, else the incoming one; the span id is its outgoing span's, the span vfs receives as its parent (`crates/agentgateway/src/telemetry/log.rs:1943-1951`, `:2052-2053`). It also logs `mcp.method.name`, `gen_ai.tool.name`, `mcp.session.id` and `jwt.sub` (`log.rs:2054`, `:2094-2110`).
- **The OpenTelemetry API is reachable only through the `mcp` extra.** `mcp` 2.3.0 depends on `opentelemetry-api` 1.46.1 (`uv.lock`, the `[[package]] name = "mcp"` entry). vfs's core dependencies do not include it. Its `TraceContextTextMapPropagator` accepts spaces and tabs around the value and admits up to 512 characters (`opentelemetry/trace/propagation/tracecontext.py:23-27`, `:46-72` in the downloaded wheel). `opentelemetry.propagate.extract` uses whichever propagators the host's environment configures.
- **No token id is read.** `PyJWTVerifier` leaves `jti` to "the door" and does not verify it (`src/vfs/mcp/auth.py:69-80`). Nothing in `src/vfs` reads `jti` (EXECUTED: a search of `src/vfs` for `jti` returned only those two lines). The verified claims are kept on `RequestAuth.verified_claims` (`src/vfs/mcp/serve.py:139-143`, `:699`).

## The problem

A gateway logs each tool call with a trace id. vfs logs the same call in `vfs_calls` with no key the gateway knows. An operator who asks "what did this agent's turn do to the data" must join the two records by time and caller. At the reference deployment's peak of about 20 verb calls a second, one actor's calls inside a one-second window are not one call. That join is a guess.

The gateway already sends the key. Over HTTP it arrives as a `traceparent` header. Over stdio and through the MCP SDK it arrives in `_meta`. vfs reads neither.

## Decisions

### 1. Two columns, `trace_id` and `parent_span_id`

`vfs_calls` gains two nullable columns, placed directly after `client`:

| Column | Type | Null | What it holds |
|---|---|---|---|
| `trace_id` | `BytewiseString(32)` | yes | The W3C trace id the call's request arrived with, as 32 lowercase hexadecimal characters; null when none was valid. Not verified, and never read for rights. |
| `parent_span_id` | `BytewiseString(16)` | yes | The W3C parent id (the caller's span id) from the same `traceparent`, as 16 lowercase hexadecimal characters; null exactly when `trace_id` is null. Not verified, and never read for rights. |

The table goes from 36 to 38 columns. The two are null together or set together.

- **Both, not the trace id alone.** The trace id names the whole trace. The parent span id names the hop that reached vfs. With agentgateway in front, the parent span id equals the `span.id` of the gateway's own log record (`log.rs:1951`). So `trace_id` finds the trace, and `parent_span_id` finds the exact gateway record. The second costs 17 bytes a row.
- **Text, not bytes.** Every tracing tool and agentgateway's log print a trace id as lowercase hex. As text the column takes the pasted value with no conversion on either engine. That keeps the call log's rule that it is read with plain SQL (call-log plan, ruling 19). Bytes would save about 24 bytes a row and cost every query a `decode(…, 'hex')` on Postgres and an `x'…'` literal on SQLite. This differs from `call_id`, which is 16 bytes because it joins to other 16-byte ids of the tree (call-log plan, ruling of 2026-12-12). A trace id joins only to text outside the tree. Listed under Choices to confirm.
- **`BytewiseString`.** It pins `COLLATE "C"` on Postgres (`src/vfs/models/rows.py:175-200`), as `job_id` and `vid` do (`src/vfs/models/kernel_rows.py:126`, `:138`). The values are ASCII, so its byte length equals its character length.
- **The sampled flag is not stored.** `trace-flags` is checked as two lowercase hexadecimal characters and then dropped. No question asked of the log reads it. A column can be added later. Listed under Choices to confirm.
- **The lengths are named once.** `vfs.call_ids` declares `TRACE_ID_HEX = 32` and `SPAN_ID_HEX = 16`, and `kernel_rows.py` uses them. `kernel_rows.py` already imports from a lower module (`src/vfs/models/kernel_rows.py:39`).

### 2. The parse rules

`parse_traceparent(value: object) -> TraceContext | None` is total. It never raises, and it answers `None` for anything it does not admit. The rules follow the W3C header format (`spec/20-http_request_header_format.md:71-117`, `:228-243`, at `acab820b`):

- **A string, at most 512 characters.** Anything that is not a `str`, and any string over `MAX_TRACEPARENT_CHARS = 512`, gives `None` before any other check. Reason: W3C tells a receiver to "only disallow prohibitively large headers" so that a future version can grow (`:232`). 512 is the cap the OpenTelemetry propagator uses (`tracecontext.py:27`). The parse reads at most the first 56 characters whatever the length.
- **No whitespace is trimmed.** The ABNF has none (`:73-96`). An HTTP server removes optional whitespace around a field value before the header reaches the ASGI scope (RFC 9110, section 5.5), so a value with surrounding space is a value vfs refuses.
- **Lowercase hexadecimal only.** Each field is `HEXDIGLC` (`:74`), and "vendors MUST ignore the `traceparent` when the `parent-id` is invalid (for example, if it contains non-lowercase hex characters)" (`:117`). An uppercase character gives `None`. Reason: a stored value then equals the value every tracing tool prints, and a join is exact.
- **The version.** Two lowercase hexadecimal characters followed by `-`. `ff` is forbidden (`:83-86`) and gives `None`.
- **Version `00` exactly.** The value is exactly 55 characters: `00-` + 32 + `-` + 16 + `-` + 2. Anything after the flags gives `None`. This is the strict reading of `version-format` (`:92-96`), and the OpenTelemetry propagator refuses the same (`tracecontext.py:68-70`).
- **A higher version.** Any version from `01` to `fe` is read as W3C says (`:234-238`). The value is at least 55 characters. The trace id is the 32 characters after the first dash, followed by `-`. The parent id is the 16 characters after that, followed by `-`. The flags are 2 characters, followed by the end of the value or by `-`. Nothing after them is read (`:243`). Each field is lowercase hexadecimal here too. W3C asks only for hex in a higher version (`:236-237`); vfs keeps the version-00 rule so that a stored value equals the printed one and a join stays exact. This is a departure, on the stricter side.
- **All-zero ids.** A trace id of 32 zeros or a parent id of 16 zeros gives `None` (`:103`, `:111`, `:115`).
- **`tracestate` and `baggage` are never read.** W3C forbids reading `tracestate` when `traceparent` failed (`:249`). This part has no use for either when it succeeds, so neither is parsed or stored.
- **Nothing is logged.** A refused value is not a fault. A client could otherwise fill the process log one request at a time.

`TraceContext` is a `NamedTuple` of `trace_id: str` and `parent_span_id: str`.

### 3. A stdlib parser in `vfs.call_ids`, not the OpenTelemetry API

The parser is about thirty lines of the standard library, in `src/vfs/call_ids.py`. No dependency is added, to the core or to the `mcp` extra. This keeps the plan's rule of no new core dependency, and the plan review's fifth change does not arise.

- **Reach.** `vfs.call_ids` may import no vfs module and no third-party package but `python-ulid` (`tests/lint/test_code_shape.py:105`). A direct Python caller with no `mcp` extra needs the parser too (decision 9). `opentelemetry-api` is reached only transitively, through `mcp`.
- **Strictness.** The OpenTelemetry propagator trims spaces and tabs (`tracecontext.py:24`). vfs refuses them, so that what it stores is exactly what the standard defines.
- **Host-independence.** `opentelemetry.propagate.extract` follows the propagators a host's environment configures. The same request could then store different values under two configurations.
- **Not the ambient span.** Reading the current OpenTelemetry span inside the handler would give the SDK's own server span when a host installs an OpenTelemetry SDK (`mcp/server/_otel.py:35-42`), and the caller's span when it does not. `parent_span_id` would then mean two things.

### 4. The trace is a request-scoped context variable beside `client_scope`

`src/vfs/call_ids.py` gains, beside `_CURRENT_CLIENT` and `client_scope` (`:103`, `:172-184`):

- `_CURRENT_TRACE: ContextVar[TraceContext | None]`, default `None`.
- `trace_scope(traceparent: str | None)`, a context manager. It binds `parse_traceparent(traceparent)` for the block and restores the earlier value on exit. A value that does not parse binds `None`, so an outer trace is not kept inside a block whose own carrier was bad.
- `current_trace() -> TraceContext | None`.
- `bind_trace(trace: TraceContext | None)`, the context manager that binds an already-parsed value. `trace_scope` is built on it, and the served tool handler uses it so that a carrier is parsed once (decision 5).
- `parse_traceparent`, `TraceContext`, `TRACE_ID_HEX`, `SPAN_ID_HEX` and `MAX_TRACEPARENT_CHARS`.

`Call` gains `trace: TraceContext | None = None` (`src/vfs/call_ids.py:82-94`). `CallLog.begin` sets `trace=current_trace()` beside `client=_validated_client()` (`src/vfs/call_log.py:575-582`). `finish` writes `"trace_id"` and `"parent_span_id"` from it, or `None` for both, beside `"client"` (`src/vfs/call_log.py:679`). `begin_id_only` is unchanged: with `log=False` no row is written, so there is nothing to carry.

The value is read once, when the call begins, as every other label is. No check is made at `finish`: a parsed value is already lowercase hex of the right length.

### 5. Over MCP, the header first and `_meta` second

`src/vfs/mcp/serve.py` gains `_trace_of(ctx) -> TraceContext | None`. `on_call_tool` binds its answer beside the client label, as `with client_scope(_client_label(ctx)), bind_trace(_trace_of(ctx)):` (`src/vfs/mcp/serve.py:792`). `_trace_of` returns the parse of the first carrier that parses, in this order, so each carrier is parsed at most once:

1. **The HTTP header.** It is read from `ctx.request.scope["headers"]` when `ctx.request` is not `None`. Names compare in ASCII lowercase, as the middleware compares `authorization` (`:626`), and W3C makes the name case-insensitive. Exactly one `traceparent` header is admitted. With two or more, the header carrier is skipped. Reason: `traceparent` has one value, and two disagreeing values name no one parent. The bytes are decoded as ASCII, and a value that does not decode is skipped.
2. **`params._meta["traceparent"]`.** It is read from `ctx.meta` when that is a mapping and the value is a `str`. Any other value is skipped.

When neither parses, the scope binds `None`.

- **Why the header wins.** A gateway that knows nothing of MCP, such as a plain Envoy route, writes or restarts the trace in the header and passes the body through. W3C names "restart trace" as what a front gate into a secure network does (`:368`). With `_meta` first, vfs would store the client's own trace, which such a gateway replaced, and the gateway's record would not join. agentgateway writes the same value to both carriers (`upstream/mod.rs:125-141`), so for it the order does not matter. Listed under Choices to confirm.
- **What the order costs.** A client that instruments its HTTP library sends a header whose parent is its HTTP span, and a `_meta` whose parent is its MCP span. The trace id is the same in both. vfs stores the HTTP span as the parent. The SDK's own server span, which reads `_meta`, then names a different parent. The reference page says so.
- **A bad header does not hide a good `_meta`.** Each carrier is parsed on its own, and the first valid one is taken. vfs propagates nothing, so the W3C rule to restart a trace on a bad header has nothing to act on here.
- **Only `tools/call` is read.** `on_list_tools` leaves no row, so it reads no trace.

### 6. The header is read after authentication, in the tool handler, and the middleware is unchanged

The trace is read in `on_call_tool`, which runs only after `_HTTPAuthMiddleware` has admitted the request (`src/vfs/mcp/serve.py:621-655`). An unauthenticated request is refused before any trace is read. `_HTTPAuthMiddleware.__call__` is not edited, and the order of its steps is part 2's. Reason: the handler can already reach the request's headers through `ctx.request.scope` (`:484-490`), so no value needs to pass from the middleware to the handler. The middleware is the only place that knows the request before the MCP SDK's task runs. Reading there would mean a second key on the scope and an edit to code another part owns.

### 7. Over stdio, `_meta` is the carrier

A stdio request has no headers, so `ctx.request` is `None` and only `_meta` is read. This rules the plan's choice. Reason: the MCP specification reserves `_meta["traceparent"]` for exactly this (revision 2026-07-28, `basic/index.mdx:420-428`). The MCP Python SDK's client fills it inside its own span (`jsonrpc_dispatcher.py:392-395`). agentgateway fills it for stdio upstreams (`upstream/mod.rs:125-127`). The same code path serves both transports.

### 8. A shell line's row and the verb rows beneath it share the trace

A served `cli` call binds the trace around the whole line. Every call that begins inside it reads the same context variable: the line's row, each verb row the line runs, and each verb a program run by `exec` calls. All carry the same `trace_id` and `parent_span_id`. This rules the plan's choice.

- **Reason.** vfs emits no spans, so a verb has no span id of its own to give. The caller's span is the parent of everything vfs did for that request. `parent_call_id` already tells the line's row from the rows beneath it.
- **Precedent.** The client label reaches the inner verbs the same way today (`tests/mcp/test_serve.py:2543-2544`). A task the line creates copies the context it was created in, as `asyncio` does for every task.

### 9. A direct Python caller binds a trace with `vfs.trace_scope`

`trace_scope` is exported from `vfs` and added to `vfs.__all__`. A host that serves vfs inside its own web service passes its request's header:

```python
with vfs.trace_scope(request.headers.get("traceparent")):
    await fs.read(path="/reports/q3.md", authority=caller)
```

Every call made in the block, on any file system of the process, carries the parsed trace. A value that does not parse binds nothing. Reason: the Python face is vfs's first interface, and an in-process host has the same trace to join as a gateway. Listed under Choices to confirm.

**The sync face needs no change.** It submits each call through `asyncio.run_coroutine_threadsafe` (`src/vfs/sync.py:1010-1017`), which schedules through `call_soon_threadsafe`; that copies the calling thread's context, and the call's task is created inside the copy, so a `trace_scope` opened by a sync caller reaches the call as every other context variable does. The review executed this on CPython 3.11, 3.13 and 3.14 ([the review](reviews/2026-12-15-part-5-spec-review.md), H1). `test_a_sync_call_inside_trace_scope_stores_its_trace` pins it.

### 10. The trace is recorded and never read for rights

No rights check, policy, judge, listing filter or `Authority` reads `current_trace()`, `Call.trace` or the two columns. A malformed, absent, duplicated or oversized `traceparent` changes no answer, no refusal and no status code. The only thing that differs is whether two columns of a row are null. This is the plan's rule "nothing a client sends is trusted for rights", with the `client` column as precedent. A client can send any well-formed trace id, including one copied from another caller's trace. The reference page says so.

### 11. No index on `trace_id`

No index is made on `trace_id` or `parent_span_id`. A lookup by trace is an operator's query through `ix_vfs_calls_started_at`, inside a window of time, and the reference page shows it that way.

- **Reason.** Every tracing tool shows a trace's start time beside its id, so the operator has a window. At the reference deployment's peak of 20 calls a second, a ten-minute window holds about 12,000 rows, read through the time index. At the working-hours mean of about 5 calls a second it holds about 3,000; at the 24-hour mean about 1,000.
- **What an index would cost.** About 55 million entries a year on 55 million rows, written on every flush. A trace id is random, so each of a flush's 1,024 entries lands on a different leaf page. The time index and the call id index both grow at one edge. The arithmetic is under Cost.
- **Precedent.** The call log's part 5, decision 14, refused indexes on `parent_call_id`, `session_id`, `job_id` and `request_key` for the same reason: each index is paid on every one of 150,000 calls a day.
- **Without a window.** A query by trace id alone reads the whole table. The page says so in a sentence.

A partial index `WHERE trace_id IS NOT NULL` is the additive way back on both engines. Listed under Choices to confirm.

### 12. The kernel format goes from 3 to 4

`KERNEL_FORMAT_VERSION` becomes 4 (`src/vfs/models/kernel_rows.py:41`). A store of format 3 is refused at first touch with `vfs.unavailable.schema`, and the refusal names the tables to drop (`src/vfs/kernel_store/store.py:796`, `:860-870`). Nothing migrates, by the plan's rule "pre-release, so no migration".

### 13. vfs emits no spans, and leaves the SDK's own span as it is

Decided by the plan. vfs creates no span, sets no span attribute and configures no tracer. It neither adds nor removes the MCP SDK's default `OpenTelemetryMiddleware` (`mcp/server/lowlevel/server.py:445-451`). That middleware records a server span only when the host installs an OpenTelemetry SDK. The reference page says so: a host that wants vfs's requests in its trace view configures OpenTelemetry, and the SDK's span carries the tool name.

### 14. The token's `jti` is not stored in this part

The trace id is stored, and the token id is not. This rules the plan review's new choice on the side that adds less and is cheaper to reverse.

- **A token id names a token, not a call.** A bearer token is reused for every request until it expires. One `jti` then names many calls, and the lookup it serves is by caller over a time window, which `ix_vfs_calls_actor` already serves.
- **It is absent where a trace is not.** Stdio and a direct Python call carry no token. `jti` is optional in a JWT (RFC 7519, section 4.1.7), and `PyJWTVerifier` does not require it (`src/vfs/mcp/auth.py:69-80`).
- **Its owner is part 4.** Reading a claim off the verified token belongs to `_authenticate_bearer` and the identity mapping, which this plan gives to part 4 ([plan.md](plan.md), "What each part owns").

A `token_id` column beside `trace_id` would be additive. Listed under Choices to confirm.

### 15. Where the code lives

- **`src/vfs/call_ids.py`.** `TraceContext`, the three constants, `parse_traceparent`, `_CURRENT_TRACE`, `trace_scope`, `current_trace`, and the `trace` field of `Call`. Its module docstring adds one sentence on the trace.
- **`src/vfs/call_log.py`.** `begin` reads the trace, and `finish` writes the two columns.
- **`src/vfs/models/kernel_rows.py`.** The two columns after `client`, and the format at 4.
- **`src/vfs/mcp/serve.py`.** `_trace_of`, and the one `with` line in `on_call_tool`. The module docstring adds one sentence: a served call records the `traceparent` it arrived with, header first, and never reads it for rights.
- **`src/vfs/__init__.py`.** `trace_scope` exported.
- **`src/vfs/kernel_store/calls.py`.** Unchanged: it writes whatever keys a record holds.

## Cost

Named by the multiplier each rides on. The rows standing are the call-log plan's: about 150,000 calls a day and about 55 million rows a year ([the call-log plan](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md), "Cost at the reference deployment"). Byte figures are arithmetic and were not measured.

| What | Per | Figure |
|---|---|---|
| A statement before the call returns | verb call | None. The row is written behind, as every row is. |
| Reading the trace at the edge | served `tools/call` | One walk of the request's header list, which the middleware already walks twice, and one look in `_meta`. One parse that reads at most 56 characters, after a length check against 512. One context-variable set and reset. No allocation grows with the request. |
| Reading the trace in the kernel | verb call | One `ContextVar.get` in `begin`, for a direct call too. |
| Bytes in a traced row | verb call | About 50: 32 + 16 characters and two length bytes, on SQLite (record header) and on Postgres (short varlena headers). |
| Bytes in an untraced row | verb call | Two record-header bytes on SQLite. None on Postgres: the null bitmap of a 38-column row is the same 5 bytes as for 36. |
| Rows standing | corpus | About 55 million a year. At every call traced, 55 million × 50 bytes is about 2.75 GB a year. Against the 551 to 597 bytes a call that the call log's probe measured, that is 8 to 9% more. At no call traced it is about 110 MB on SQLite and nothing on Postgres. |
| A flush | 1,024 calls | Still two statements. The call row's single-row insert binds 38 parameters where it bound 36, at any flush size; 38 is far under SQLite's 32,766 variables and asyncpg's 32,767. |
| An index on `trace_id`, not made | corpus, and per flush | Not made (decision 11). Had it been made: about 55 to 60 bytes an entry on either engine, so about 3.0 to 3.3 GB a year. And on every flush, 1,024 entries on random leaf pages. |
| A lookup by trace | operator query | Through `ix_vfs_calls_started_at`: about 12,000 rows for a ten-minute window at peak, about 3,000 at the working-hours mean and about 1,000 at the 24-hour mean. Without a window: the whole table, 55 million rows at a year. |
| A lock | everyone | None that a caller waits on. The flush holds the kernel store's writer for its own length, as today. |

Per index visit and per batch: nothing. A batch call is one row, as today. A rebuild writes no call row.

## Left as it is

- **`_HTTPAuthMiddleware`.** Unchanged (decision 6). Its order of steps is part 2's.
- **`authority_from_token`, `_authenticate_bearer` and the identity mapping.** Part 4's. No claim is read here.
- **The `client` column and `_client_label`.** Unchanged.
- **The answer a caller gets.** No answer gains a field. vfs sends no `traceparent` back and adds no response header.
- **`vfs_versions`, `vfs_trash_history` and `vfs_rights_history`.** They name their call by `call_id`, and the trace is reached through the call's row. No mount table gains a trace column. Reason: a mount's tables hold the certain record, and a client's unverified word does not belong there.
- **The MCP SDK's `OpenTelemetryMiddleware`.** Left as the SDK installs it (decision 13).

## Tests

Each is written and seen failing before the code that passes it. Each counts or compares values, never time.

In `tests/test_call_ids.py`, new, beside `tests/test_session_ids.py` in style:

- `test_a_version_00_traceparent_gives_its_trace_id_and_parent_span_id`, with W3C's example `00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01`, and the same with flags `00`.
- `test_each_malformed_traceparent_gives_nothing`, parametrized over a named table. The table holds: uppercase hex in each of the four fields; an all-zero trace id; an all-zero parent id; version `ff`; version `00` with `-x` after the flags; 54 characters; a missing dash; a non-hex flag; a leading space; a trailing tab; a non-ASCII character; the empty string; and `None`, `b"…"`, `1` and `["…"]`. Every case answers `None` and none raises.
- `test_a_higher_version_is_read_by_its_first_four_fields`. `01-…-01` (55 characters) and `cc-…-01-future` parse to their ids. `01-…-01x` and a 54-character `01-…` give `None`.
- `test_a_traceparent_over_512_characters_gives_nothing`. A future-version value of 513 characters gives `None`, and the same prefix at 512 characters parses.
- `test_trace_scope_binds_restores_and_binds_nothing_for_a_bad_value`. A nested valid scope restores the outer one on exit. A nested malformed scope binds `None` inside it and restores the outer one after.

In `tests/test_call_log.py`, on a file system over SQLite, with the clocks replaced as its other tests do:

- `test_a_call_inside_trace_scope_stores_its_trace_id_and_parent_span_id`. One `read` inside the scope and one outside. The first row holds both values and the second holds two nulls.
- `test_a_malformed_traceparent_stores_nothing_and_changes_no_answer`. The same `read` under each malformed value of the parser's table gives an `Outcome` equal to the one with no scope, and a row whose two columns are null.
- `test_a_verb_inside_a_traced_line_carries_the_lines_trace`. A `cli` line `cat /a.md && ls /` inside the scope leaves five rows (`cli`, `stat`, `read`, `stat`, `ls`) with one `trace_id` and one `parent_span_id`, and the four verb rows name the line's row as parent.
- `test_a_traceparent_changes_no_rights_decision`. A refused read by an anonymous caller and an admitted read by a grantee, each run with no scope, with a valid scope and with a malformed scope. Each kind of caller gets the same error kind or the same rows, all three times. This is the leak test.
- `test_a_sync_call_inside_trace_scope_stores_its_trace`. The sync face's `read` inside the scope leaves a row that carries it, and a `read` after the block leaves a row with two nulls. It fails first because the two columns and `trace_scope` do not exist; the sync face itself is not changed (decision 9).
- `test_call_log_handles_empty_json_paths_and_unlawful_client_defensively` (`:926`) is left as it is. The parser's own cases are in `tests/test_call_ids.py`.

In `tests/mcp/test_serve.py`, in the style of `test_a_served_call_names_the_client` (`:2491`), with its helpers `_init_with_client_info`, `_post_rpc` and a reader beside `_served_call_clients`:

- `test_a_served_call_stores_the_traceparent_header`. One `read` on `/mcp/verbs`, and one `cat` line on `/mcp`, each with a `traceparent` header. The `read` row, the `cli` row and every inner verb row hold the header's two ids.
- `test_a_served_call_stores_the_meta_traceparent_over_stdio`. A server from `_build_server(..., transport="stdio")` over memory streams, as `:1244-1262` builds one. `ClientSession.call_tool("read", ..., meta={"traceparent": ...})` leaves a row holding the two ids.
- `test_the_header_wins_over_meta_and_meta_fills_in_for_a_bad_header`. A valid header and a different valid `_meta` store the header's ids. A malformed header and a valid `_meta` store `_meta`'s ids.
- `test_a_bad_or_absent_traceparent_stores_nothing_and_fails_nothing`. Six served calls, each answered 200 with `isError` false: no carrier; an uppercase header; two `traceparent` headers; a 513-character header; a `_meta` value that is a number; and a `_meta` value of version `ff`. Six rows, each with both columns null. `_post_rpc`'s `headers` parameter widens to a sequence of name and value pairs, which `httpx` sends as repeated headers, so the duplicate-header case sends two `traceparent` fields (`tests/mcp/test_serve.py:127-145`).
- `test_an_unauthenticated_request_with_a_traceparent_is_refused_before_any_row`. A missing bearer with a valid `traceparent` is answered 401 as today, and the call log holds no row for it.

In `tests/kernel_store/test_calls.py`, on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres (the `BOTH_ENGINES` parameter its tests use; this is the Postgres leg of the schema change):

- `test_a_flush_of_1024_traced_calls_sends_two_statements_and_keeps_both_ids`. 1,024 records with distinct trace ids, half with subjects. Two statements are counted, and every `trace_id` and `parent_span_id` reads back exactly as put.
- `test_a_kernel_store_of_the_earlier_format_is_refused` (`:301`) holds the bump unchanged: it downgrades to `KERNEL_FORMAT_VERSION - 1`, which becomes 3.

In `tests/models/test_kernel_rows.py`:

- `KERNEL_FORMAT_VERSION == 4` (`:45`).
- `test_the_call_tables_keep_all_columns_types_and_five_indexes` (`:48`) lists `trace_id` and `parent_span_id` after `client`, counts 38 columns, and keeps its five indexes. That no index names `trace_id` is part of the same assertion.

In `tests/documentation/test_record_pages.py`, no new test. The existing tests hold the page's column table in order (`:183-204`) and run the new query fence on both engines (`:211`).

The test helpers that build a full call record add the two keys as `None`: `tests/test_call_log_losses.py:272`, `:743`, `tests/test_call_log_text.py:155`, `tests/test_call_log_lifetime.py:141` and `tests/kernel_store/test_calls.py:75`.

## Scope

In:

- `src/vfs/call_ids.py`, `src/vfs/call_log.py`, `src/vfs/models/kernel_rows.py`, `src/vfs/mcp/serve.py`, `src/vfs/__init__.py`.
- `tests/test_call_ids.py`, new. `tests/test_call_log.py`, `tests/mcp/test_serve.py`, `tests/kernel_store/test_calls.py`, `tests/models/test_kernel_rows.py`, and the record helpers named above.
- `tests/support/records_run.py`: agent-7's line `cat /reports/q3.md && ls /reports` (`:143`) runs inside `trace_scope("00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01")`, so that the page's new query returns rows.
- `documentation/reference/call-log.md` and `documentation/reference/python-api/sessions.md`.

Out:

- **Emitting spans, an exporter or a sampling rule.** The plan's "Not in this plan".
- **Storing `jti` or any other claim.** Decision 14; part 4 owns the claims.
- **The order of work in `_HTTPAuthMiddleware`.** Part 2.
- **The how-to page for a gateway in front of vfs.** Part 6 writes it and cites this part's reference text.
- **`tracestate`, `baggage` and the sampled flag.** Not read (decisions 1 and 2).
- **A trace on `vfs_jobs`, turns or sessions.** They are not part of this plan.

## What the docs must say

- **`documentation/reference/call-log.md`, the `vfs_calls` table.** Two rows after `client`, in the page's shape. `trace_id`: text, yes, "W3C trace id, 32 lowercase hexadecimal characters, from the request's `traceparent`; client-supplied, not verified and never read for rights; null when absent or invalid." `parent_span_id`: text, yes, "W3C parent id (the caller's span id), 16 lowercase hexadecimal characters, from the same `traceparent`; null exactly when `trace_id` is null."
- **The paragraph on `client`** (`:446`) gains a paragraph of its own on the trace. It covers: where the trace comes from (the `traceparent` header, else `_meta["traceparent"]`, else `vfs.trace_scope`); that the header wins and why; that a bad, absent, duplicated or over-512-character value stores nothing and fails nothing; that a line and its verbs share one trace; that any client can send any well-formed trace id, so the column decides nothing and proves nothing; that vfs emits no spans, and a host that wants a span configures OpenTelemetry, for which the MCP SDK records one.
- **"How values are stored."** The two columns are lowercase hex text, so a trace id copied from a tracing tool is compared as it is, on both engines.
- **"Indexes."** Unchanged. A sentence says that no index serves a lookup by trace.
- **A new query, "Every call of one trace".** `WHERE trace_id = :trace_id AND started_at BETWEEN :since AND :until ORDER BY started_at, call_id`, with the rows it returns from the records run: the `cli` row and its four verb rows. A sentence says that without a window the query reads the whole table.
- **"The promise"** is unchanged. It already allows columns to change before the first release.
- **`documentation/reference/python-api/sessions.md`** gains `::: vfs.trace_scope`. Its docstring says what it binds, that a bad value binds nothing, and that the value is recorded and never read for rights.
- **`documentation/maintainers/kernel-store.md`.** Unchanged. It names the format constant without its value (`:42`).

## Not checked

- **The published W3C Recommendation was not read.** `www.w3.org` did not resolve from this session, and fetching it needs that host allowed in the session's network settings. The rules were read from the editor's source at `w3c/trace-context@acab820b`: `spec/20-http_request_header_format.md` and `spec/30-processing-model.md`. That source is the working draft and may differ in wording from the dated Recommendation. Its privacy and security sections were not found under the file names tried and were not read.
- **Nothing was built or run.** The Rust extension was not built, and no test was run. Every claim about the tree was read.
- **That `ctx.request` is the request that carried each message** is inferred from the middleware's set-and-remove of its scope key and from the passing auth tests. A stateful session's later requests were not traced through the SDK.
- **That uvicorn's HTTP parser trims whitespace around a header value** is taken from RFC 9110, section 5.5, and was not run.
- **agentgateway's behaviour when it does not sample a request** (whether it still forwards the incoming `traceparent`) was not traced. Its outgoing span is set only for sampled requests (`log.rs:1945-1951`).
- **The byte figures** are arithmetic from the engines' row formats, not measured. The index figure is an estimate.
- **The SDK and OpenTelemetry sources** were read in the wheels pinned by `uv.lock` (`mcp` 2.3.0, `mcp-types` 2.3.0, `opentelemetry-api` 1.46.1), downloaded to a scratch directory. They are not installed in this checkout.
- **That the records run's other example queries keep their shown rows** once agent-7's line is traced was not run. None of them is known to select the two new columns.
- **This spec's own probes.** That the sync face carries the caller's context was executed by the review, not by this spec; the spec relies on the review's probe.

## Choices to confirm

1. **Which carrier wins when both are valid.** The options are the HTTP header first, or `_meta` first. Taken: the header first, with `_meta` used when the header is absent or invalid. Reason: a gateway that knows nothing of MCP restarts the trace in the header and leaves the body alone, and only the header then joins its record. The other side matches the MCP SDK's own span parent. Reversing it is one line and one test.
2. **Text or bytes.** The options are lowercase hex text (48 characters a row), or 16 and 8 raw bytes (24 bytes a row). Taken: text. Reason: plain SQL with a pasted value on both engines. Before the first release the type can change with one format bump.
3. **An index on `trace_id`.** The options are none, a full index, or a partial index `WHERE trace_id IS NOT NULL`. Taken: none, with lookups through the time index and a window. Reason: per-flush cost on random leaf pages, and about 3 GB a year saved. Adding an index later is additive.
4. **`jti` beside, instead of, or not at all.** Taken: not stored. "Instead of" is refused, because a token id names a token and not a call, and stdio has no token. "Beside" is additive and belongs with part 4's claims, or with a later spec.
5. **A public `vfs.trace_scope`.** The options are public in `vfs.__all__`, or kept in `vfs.call_ids` for vfs's own use. Taken: public. Reason: an in-process host has the same join to make as a gateway. Before the first release the name can be withdrawn at no cost to any user.
6. **The sampled flag.** The options are to drop it or to store it as a small integer column. Taken: dropped. Adding the column later is additive.
7. **The 512-character cap.** The options are 512, as OpenTelemetry uses, or 55, which admits only version `00` and its exact length. Taken: 512. Reason: W3C asks a receiver to admit future versions and to refuse only prohibitively large values.

## Revised after review

Each finding of [the review of 2026-12-15](reviews/2026-12-15-part-5-spec-review.md), and how it was applied.

- **H1, the sync face already carries the caller's context.** Applied with the review's fix text. Decision 9's paragraph now says the sync face needs no change. `src/vfs/sync.py` left decision 15 and Scope. The sync test's failing-first reason was corrected, and the Not-checked line on the sync face was replaced.
- **M1, the how-to page is part 6's, and parts 2 to 5 are built in any order.** Applied with the review's fix text in Builds on and in Scope's "Out".
- **L1, the traced-line test's row count.** Applied with the review's fix text: a named line, five rows, four verb rows naming the line's row.
- **L2, the duplicate-header helper.** Applied with the review's fix text: `_post_rpc` takes a sequence of header pairs.
- **L3, the higher-version rule is stricter than W3C.** Applied with the review's fix text, as a named departure in decision 2.
- **L4, the window figure.** Applied with the review's fix text, in decision 11 and in Cost.
- **The unranked note on parsing twice.** Taken as a better fix than leaving `bind_trace` unused. `_traceparent_of` became `_trace_of`, which returns the parsed `TraceContext` and is bound with `bind_trace`, so a carrier is parsed once and `bind_trace` has a user.

## One line

A call served over MCP stores the W3C trace id and parent span id its request arrived with, read from the `traceparent` header or else from `_meta["traceparent"]` by a strict stdlib parser, in two nullable text columns of `vfs_calls` that no rights check reads and no index serves, at kernel format 4.
