# How clients treat a server

Asked: what the MCP clients in use on 2026-12-08 configure, limit, show to the model and ignore, so that `vfs serve` is built for the clients that exist and its documentation can show a working configuration for each. Read: shallow clones of `codex`, `gemini-cli`, `opencode`, `cline`, `inspector`, `typescript-sdk`, `python-sdk`, `langchain-mcp-adapters` and `openai-agents-python` (commits in `refresh.log`); Claude Code's MCP and environment-variable pages; the Anthropic MCP connector page; the Claude custom-connector help page; the VS Code MCP pages in the `microsoft/vscode-docs` repository; and the OpenAI Python SDK's type for the Responses `mcp` tool. No client was run against a server, so no claim is EXECUTED. Every claim is READ at the path, line or page cited unless marked INFERRED. Paths are relative to `/home/user`; pages were read on 2026-12-08.

## The answer

Every client read accepts a static bearer header or token, so a server that issues no tokens loses no client. The clients disagree on three things a server controls. They negotiate different revisions: most still open with the `initialize` handshake, and only some probe for 2026-07-28. They show the model different parts of a result: Codex replaces the text with `structuredContent` when it is present, while Gemini CLI, the LangChain adapter, the OpenAI Agents SDK by default and the Anthropic connector show only `content`. And they cut results at different sizes, all of them above 32,768 characters of Latin text but one of them at 2,000 lines. Text is the only part of a reply every client delivers. Resources are read by four command-line clients and by no hosted API.

## 1. Transports and configuration

A *stdio* server is a process the client starts. A *Streamable HTTP* server is a URL. *Legacy SSE* is the older HTTP transport with two endpoints.

| Client | stdio entry | HTTP entry with a bearer token | SSE |
|---|---|---|---|
| Claude Code | `claude mcp add <name> -- <command> [args]`; JSON under `mcpServers` with `command`, `args`, `env` (an entry with no `type` is stdio) | `claude mcp add --transport http <name> <url> --header "Authorization: Bearer …"`; JSON `type: "http"` (alias `streamable-http`), `url`, `headers` | yes, and WebSocket |
| Codex CLI | `[mcp_servers.<name>]` in `config.toml` with `command`, `args`, `env` | `url` and `bearer_token_env_var` (the name of an environment variable); also `http_headers`, `env_http_headers`. An inline `bearer_token` is refused | no |
| Gemini CLI | `mcpServers.<name>` in `settings.json` with `command`, `args`, `env`, `cwd` | `url` with `type: "http"`, and `headers`. `httpUrl` is deprecated. A `url` with no `type` is tried as HTTP first | `type: "sse"` |
| opencode | `mcp.servers.<name>` with `type: "local"`, `command` (an array), `environment` | `type: "remote"`, `url`, `headers`; `oauth: false` turns OAuth off | not found |
| Cline | `mcpServers.<name>` in `cline_mcp_settings.json` with `command`, `args`, `env` | `type: "streamableHttp"`, `url`, `headers` | `type: "sse"` |
| VS Code Copilot | `mcpServers.<name>` in `~/.copilot/mcp-config.json` or `.mcp.json` with `type: "stdio"`, `command`, `args`, `env` | `type: "http"`, `url`, `headers`; `tools` is an allow-list | `type: "sse"` |
| Inspector 2.18 | `mcp-inspector --cli <command> --method tools/list` | `--cli <url> --transport http --header "Authorization: Bearer …" --method …` | `--transport sse` |
| Claude connectors (claude.ai, Desktop, Cowork) | none | a public URL on port 443, reached from Anthropic's cloud; sign-in method "API key" sent as `Authorization: Bearer` | not stated |
| Anthropic Messages API | none | `mcp_servers[]` with `type: "url"`, an `https://` `url`, `name`, `authorization_token`, plus an `mcp_toolset` tool | yes |
| OpenAI Responses API | none | a tool of `type: "mcp"` with `server_label`, `server_url`, `authorization` or `headers` | not read |
| LangChain adapter 0.3.2 | `{"transport": "stdio", "command", "args"}` | `{"transport": "streamable_http", "url", "headers"}` or an `httpx.Auth` | yes |
| OpenAI Agents SDK | `MCPServerStdio(params={"command", "args"})` | `MCPServerStreamableHttp(params={"url", "headers"})` | yes |

Sources: `https://code.claude.com/docs/en/mcp` ("Installing MCP servers", "Project scope"); `codex/codex-rs/config/src/mcp_types.rs:689-727` and `config/src/mcp_edit.rs:44-51`; `gemini-cli/docs/tools/mcp-server.md:156-181` and `packages/core/src/tools/mcp-client.ts:2464-2500`; `opencode/packages/schema/src/config.ts:89` and `schema/src/mcp.ts:26-71`; `cline/apps/vscode/src/services/mcp/schemas.ts:17-50`; `microsoft/vscode-docs` `docs/agents/reference/mcp-configuration.md` ("Configuration file", "Portable configuration"); `inspector/clients/cli/README.md:68-82` and `docs/mcp-server-configuration.md:138-143`; `https://support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp`; `https://platform.claude.com/docs/en/agents-and-tools/mcp-connector` ("MCP server configuration", "Limitations"); `raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/tool.py:115-190`; `langchain-mcp-adapters/langchain_mcp_adapters/sessions.py:82-192`; `openai-agents-python/src/agents/mcp/server.py:2273-2295`.

## 2. Auth over HTTP

- No client read insists on OAuth. Each takes a static header or token (table above).
- A client with no credential configured treats a 401 as a call to start OAuth. Claude Code marks the server as needing sign-in on 401 or 403 and follows a `WWW-Authenticate` header to the authorization server. Gemini CLI does the same and registers itself dynamically (`gemini-cli/docs/tools/mcp-server.md:292-308`). The TypeScript SDK calls its auth provider once, retries, and raises `UnauthorizedError` when there is no provider (`typescript-sdk/packages/client/src/client/streamableHttp.ts:162-165, 610-644`).
- A client with a configured header does not fall back. Claude Code reports the connection as failed when the configured `Authorization` header is rejected (same page, "Authenticate with remote MCP servers").
- Registration: Codex offers a client-ID metadata document (a URL that serves as the client id) when the authorization server advertises one, and otherwise registers dynamically (`codex/codex-rs/rmcp-client/src/oauth_client_registration.rs:53-58, 88-104`). The TypeScript SDK, opencode, VS Code, Claude Code and Claude connectors do the same or take a pre-registered client id (`typescript-sdk/packages/client/src/client/auth.ts:1352-1374`; `opencode/packages/core/src/mcp/oauth.ts:641-661`; `vscode-docs` `api/extension-guides/ai/mcp.md:110-121`).
- The two hosted APIs run no OAuth flow. The caller obtains the token and passes it in (`mcp-connector` page, "Authentication"; `tool.py:133-138`).

## 3. Revisions and sessions

| Client | Revision asked for |
|---|---|
| Codex CLI | 2025-06-18 by `initialize`; 2026-07-28 only behind a feature flag (`codex-rs/rmcp-client/src/protocol_mode.rs:16-36`; `core/src/config/mod.rs:2234-2240`) |
| TypeScript SDK 2.4.0 | `initialize` up to 2025-11-25 by default; a probe with `server/discover` for 2026-07-28 only when the host opts in (`packages/core/src/constants.ts:1-3`; `packages/client/src/client/client.ts:229-250`) |
| Python SDK | `mode="auto"` by default: probe, then fall back to `initialize` (`python-sdk/src/mcp/client/client.py:336`; `src/mcp-types/mcp_types/version.py:33-41`) |
| Claude Code | its v2 runtime asks HTTP and stdio servers whether they speak 2026-07-28 and uses it where they do (MCP page, "MCP client runtimes") |
| opencode | `protocol: "auto"` by default, with `"legacy"` and `"2026-07-28"` as pins (`schema/src/mcp.ts:19-24`) |
| Inspector | legacy by default; `--protocol-era legacy|auto|modern` (`docs/mcp-server-configuration.md:60, 143`) |
| Gemini CLI, Cline | TypeScript SDK 1.x (`gemini-cli/packages/core/package.json:34`; `cline/apps/vscode/package.json:474`), so the handshake revisions only. INFERRED from the SDK line, not from a trace |
| LangChain adapter | pinned to `mcp<2.0.0` (`pyproject.toml:17`), so the handshake revisions only. INFERRED likewise |

On the handshake revisions the TypeScript SDK opens the GET stream after `notifications/initialized` and treats a 405 as expected (`streamableHttp.ts:664-666, 1168-1173`). It sends `Mcp-Session-Id` only when the server issued one (`streamableHttp.ts:513-515`). The LangChain adapter opens a new session for each tool call by default (`client.py:85, 175`). A server with no sessions suits all three. INFERRED: no client read requires a session id.

## 4. Limits

| Client | Tool-call timeout by default | Start-up | Result size before a cut |
|---|---|---|---|
| Claude Code | about 28 hours; over HTTP 60 seconds to the first response byte; idle 5 minutes over HTTP, 30 over stdio | 30 s | 25,000 tokens or 50,000 characters, then the text is saved to a file and the model gets the path; an error result over about 11,000 characters keeps its first and last 5,000; 16 MiB per HTTP response |
| Codex CLI | 300 s | 30 s | 10,000 tokens per bundled model plus a 20% allowance, at 4 bytes a token. INFERRED: about 48,000 bytes |
| Gemini CLI | 600 s | the same timer | 40,000 characters for a single text part, then saved to a file |
| opencode | 12 hours | 30 s | 2,000 lines or 50 KiB for tool output. INFERRED that MCP results pass through this cut |
| Cline | 60 s, 1 to 3,600 | not read | not read |
| TypeScript SDK | 60 s | the same timer | none |
| Python SDK | none | none | none |
| LangChain adapter | HTTP 30 s, stream read 300 s | the same timers | none |
| OpenAI Agents SDK | 5 s session read timeout | the same timer | none |

Sources: Claude Code MCP page ("Time limits on MCP tool calls", "MCP output limits and warnings") and `env-vars` page (`MCP_TIMEOUT`, `MCP_TOOL_TIMEOUT`, `MAX_MCP_OUTPUT_TOKENS`); `codex-rs/codex-mcp/src/rmcp_client.rs:127-128`, `models-manager/models.json` (every `truncation_policy` is `tokens`, 10000), `utils/output-truncation/src/lib.rs:48-52`, `utils/string/src/truncate.rs:6`; `gemini-cli/packages/core/src/tools/mcp-client.ts:106`, `config/config.ts:487`, `scheduler/tool-executor.ts:268-300`; `opencode/packages/core/src/mcp/client.ts:77-80`, `core/src/tool-output.ts:13-14`; `cline/sdk/packages/shared/src/mcp.ts:10-12`; `typescript-sdk/packages/core-internal/src/shared/protocol.ts:113`; `python-sdk/src/mcp/client/session.py:408`; `langchain_mcp_adapters/sessions.py:53-57`; `openai-agents-python/src/agents/mcp/server.py:1977, 2144, 2322`.

Names and descriptions. Claude Code drops a tool whose full name, `mcp__<server>__<tool>`, passes 128 characters, and cuts a description at 4,096 characters when the tool loads at start and at 16,384 when it loads through search (MCP page, "Tools with names longer than 128 characters", "Tool search for MCP server authors"). Codex caps a model-facing name at 128 (`codex-rs/codex-mcp/src/tools.rs:267`). Gemini CLI shortens a name past 63 characters (`docs/tools/mcp-server.md:673-677`). Claude Code states that it sets no fixed cap on the number of tools. A 40-tool limit in Cursor was not confirmed.

## 5. What reaches the model

| Client | Text | `structuredContent` | Other blocks | `isError` |
|---|---|---|---|---|
| Codex CLI | yes, unless structured content is present | serialized as JSON and sent in place of every content block | image and audio inline; a resource link or embedded resource as its JSON text | a failed-call flag on the output |
| Gemini CLI | yes, wrapped in an `untrusted_context` tag | ignored | image, audio and blobs inline; a link as "Resource Link: name at uri" | the result is replaced by an error message that quotes it |
| opencode | yes | kept as the tool's typed output; the model gets the content blocks. INFERRED that only Code Mode reads the typed output | media as files; a link as its URI | a tool failure carrying the text blocks |
| LangChain adapter | yes | placed in the message artifact, which the model does not see | image yes; audio raises | raised as a tool exception |
| OpenAI Agents SDK | yes | only when `use_structured_content=True`, and then in place of the text | images | the text is kept even when structured content is requested |
| Anthropic connector | `mcp_tool_result` with `content` and `is_error` | not in the documented block | not stated | `is_error` |
| Claude Code | yes | not stated | PNG, JPEG, GIF, WebP inline | the text becomes the tool's error message |
| Cline | the whole result object is returned to its tool layer; INFERRED that both parts reach the model | same | not traced | not traced |

Sources: `codex-rs/protocol/src/models.rs:2488-2524` and `protocol/src/models/mcp_content.rs:54-86`; `gemini-cli/packages/core/src/tools/mcp-tool.ts:455-478, 585-668`; `opencode/packages/core/src/mcp/client.ts:1168-1186`, `core/src/tool/mcp.ts:93-113`, `core/src/session/runner/to-llm-message.ts:143-156`; `langchain_mcp_adapters/tools.py:175-212, 268-285`; `openai-agents-python/src/agents/mcp/server.py:583-587` and `mcp/util.py:806-822`; `mcp-connector` page ("MCP tool result block"); Claude Code MCP page ("MCP output limits and warnings", "Images in tool results"); `cline/sdk/packages/core/src/extensions/mcp/tools.ts:29-45`.

Both SDK clients check a result against the tool's `outputSchema`. A tool that declares one and returns no `structuredContent`, or content that does not match, fails the call in the client (`typescript-sdk/packages/client/src/client/client.ts:2529-2552`; `python-sdk/src/mcp/client/session.py:1135-1144`).

## 6. Annotations

- Codex, in its default approval mode, runs a tool with `readOnlyHint: true` without asking, and asks for every other tool unless both `destructiveHint` and `openWorldHint` are false (`codex-rs/core/src/mcp_tool_call.rs:3111-3138`).
- Gemini CLI in plan mode offers for approval only tools with `readOnlyHint: true` (`packages/core/src/policy/policies/plan.toml:86-92`). `trust: true` skips every confirmation.
- Claude Code runs read-only tools in parallel and repeats a `readOnlyHint` or `idempotentHint` call once when a connection closes. Its own `_meta` key `anthropic/requiresUserInteraction` forces a prompt (MCP page, "Mark tools that are safe to call twice", "Require approval for a specific tool").
- The OpenAI `mcp` tool filters `allowed_tools` and `require_approval` by `read_only`, matched against `readOnlyHint` (`tool.py:49-61, 112`).
- Cline shows a read-only badge that calls the hint "not a guarantee" and approves by a per-server list of tool names (`apps/vscode/webview-ui/src/components/mcp/configuration/tabs/installed/server-row/McpToolRow.tsx:29-36`; `McpHub.ts:891-900`). VS Code warns against assuming the hint bypasses approval (`api/extension-guides/ai/mcp.md:90`).
- INFERRED: every client that uses an annotation uses it from any configured server. None checks it.

## 7. Resources

Claude Code lists resources under `@`, attaches a referenced one, and gives the model tools to list and read them (MCP page, "Use MCP resources"). Gemini CLI does the same (`docs/tools/mcp-server.md:63-88`; `docs/tools/mcp-resources.md:6-29`). Codex gives the model three tools for resources and templates (`codex-rs/core/src/tools/handlers/mcp_resource.rs:45-51`). opencode lists and reads them (`opencode/packages/core/src/mcp/client.ts:941-954`). The Anthropic connector supports tool calls only (`mcp-connector` page, "Limitations"). The OpenAI type has no resource field. VS Code tells server authors to return content in a tool result and not to rely on resource discovery (`api/extension-guides/ai/mcp.md:96`).

## 8. Tool lists

- Claude Code defers every MCP tool by default: at start the model gets tool names and the server's `instructions`, and a tool's definition loads when a search finds it. A server marks a tool to load at start with `_meta["anthropic/alwaysLoad"]: true` (MCP page, "Scale with MCP tool search").
- Codex defers MCP tools when its search tool is on (`codex-rs/core/src/mcp_tool_exposure.rs:158-162`).
- Allow and deny lists: Codex `enabled_tools` and `disabled_tools` (`config/src/mcp_types.rs:291-297`); Gemini `includeTools` and `excludeTools`; VS Code `tools`; the two APIs' `allowed_tools` and toolset `configs`; the Agents SDK `tool_filter`.
- `list_changed` is honoured by Claude Code, Codex (`rmcp-client/src/tool_list_changes.rs:1-2, 62`), Gemini CLI (`mcp-client.ts:416-432`), opencode (`client.ts:458-461`) and Cline (`McpHub.ts:770`).

## 9. What a client says about itself

- `clientInfo` is a product name and version: `codex-mcp-client` with the title "Codex" (`codex-mcp/src/rmcp_client.rs:1493`), `gemini-cli-mcp-client` (`mcp-client.ts:2015`), `opencode` (`client.ts:439`), `Cline` (`McpHub.ts:469`).
- Codex puts `callId`, `threadId`, `sessionId` and a block of turn metadata in the `_meta` of a tool call (`codex-rs/core/src/mcp_tool_call.rs:1544-1585, 683-688, 1723-1755`). opencode adds `ai.opencode/sessionID` (`client.ts:966-972`). Gemini CLI sends only a progress token (`mcp-client.ts:1612-1617`). Cline sends no `_meta` (`McpHub.ts:1721-1727`).
- No client read sends the end user's identity. The keys that name a conversation differ by client and belong to no revision. This supports the ruling that nothing a client reports is trusted as the actor and that MCP names no conversation.

## 10. Cancellation

The TypeScript SDK sends `notifications/cancelled` on an abort or timeout under the handshake revisions. Under 2026-07-28 over Streamable HTTP it closes the request's response stream and sends no notification (`packages/core-internal/src/shared/protocol.ts:1537-1548`). Codex sends the notification when the caller's future is dropped (`codex-rs/rmcp-client/src/request_cancellation.rs:107-131`). The Python SDK sends it on a timeout (`src/mcp/shared/dispatcher.py:101`). Gemini CLI rejects the call locally on a user interrupt and passes no signal to the SDK request, so the server is not told (`mcp-tool.ts:424-453`; `mcp-client.ts:1612-1620`).

## What this means for vfs

1. **Test the first release against five clients.** Claude Code, Codex CLI and Gemini CLI, each over stdio and over HTTP with a static bearer token; the Inspector CLI as the scripted client, once with `--protocol-era legacy` and once with `modern`; and the Python SDK client in the test suite. These cover both revisions, both transports and the ways a result reaches a model (sections 1, 3, 5).
2. **Serve the handshake revisions and 2026-07-28.** Codex by default, Gemini CLI, Cline and the LangChain adapter open with `initialize`; Claude Code, opencode and the Python SDK probe for 2026-07-28 (section 3).
3. **Issue no session id and answer GET with 405.** No client needs either, and one adapter opens a session per call (section 3). This supports the ruling that a call uses no session.
4. **Make the text complete, and add no `structuredContent` to `cli`.** Codex would show the model the JSON in place of the text, and four clients would not show it at all (section 5). On `/mcp/verbs`, where the reader is a vfs, a structured envelope is safe only if the text says the same thing. Declare an `outputSchema` only where every successful reply matches it, because SDK clients fail the call otherwise.
5. **Keep the 32,768-character budget.** It sits under every default cut for Latin text: 50,000 characters, about 48,000 bytes, 40,000 characters and 50 KiB (section 4). Two cases pass a cut. A reply of more than 2,000 short lines is cut by opencode. INFERRED: text at about one token a character passes Claude Code's 25,000 tokens. Both leave the reply readable, since the client saves the whole text to a file.
6. **Keep refusals short.** Claude Code trims an `isError` text past about 11,000 characters (section 4). The ruling that a non-zero exit is not `isError` keeps long program output out of that trim.
7. **Hold the `cli` deadline at 30 seconds by default.** It is under every default tool timeout but the Agents SDK's 5 seconds, which the docs must say to raise. A `timeout_ms` above 60 seconds outlives the 60-second default of Cline and the TypeScript SDK, and over HTTP outlives Claude Code's first-byte timer unless the response has started (section 4).
8. **Write server `instructions` and mark `cli` to load at start.** In Claude Code a one-tool list is deferred like any other, and the model first sees only the tool's name and the instructions. Put the words a model would search for in the first lines, under 4,096 characters, and set `anthropic/alwaysLoad` on `cli` (section 8). Twenty-one verbs at `/mcp/verbs` meet no cap that was read.
9. **Annotate the verbs honestly and leave `cli` unannotated.** `readOnlyHint: true` on the read verbs lets Codex skip approval, lets Gemini's plan mode offer them and lets Claude Code run them in parallel. `cli` can write, so it carries no read-only or idempotent hint (section 6).
10. **Leave resources out of the first release.** Four command-line clients read them, the hosted APIs do not, and VS Code advises tool results instead (section 7). The verbs already read files under the same rights.
11. **Treat a closed response stream and `notifications/cancelled` as the same cancel, and rely on the deadline.** One client tells the server nothing on interrupt (section 10).
12. **Send a 401 that a client can act on.** A client with no header starts OAuth discovery on a 401 (section 2). The reply should name the host's protected-resource metadata when the host has an authorization server, and the docs should say that otherwise the fix is the header.
13. **Document one snippet per client**, in the shapes of section 1: Claude Code (`claude mcp add` and `.mcp.json`), Codex (`bearer_token_env_var`), Gemini CLI, opencode (with `oauth: false`), Cline, VS Code, the Inspector command, the two API request shapes and the Python client. Say that Claude connectors and both APIs need a public HTTPS address.

## Not read or not checked

- `cursor.com`, `code.visualstudio.com` and `developers.openai.com` are refused by the network policy. Cursor is known here only from a search summary; its 40-tool limit and its config keys are unconfirmed. ChatGPT's developer mode was not read. VS Code was read from its documentation repository, not its site.
- Claude Code is closed source. What it does with `structuredContent`, with resource links, and on an interrupt of a plain tool call is not stated on its page.
- Claude Desktop extensions and Roo Code were not read.
- The revisions Gemini CLI, Cline and the LangChain adapter negotiate are inferred from their SDK pins. Codex's use of the GET stream, and Cline's path from a result to the model, were not traced.
- No client was run against a server. The spike in study 07 is the place to confirm items 3, 4 and 8.

## One line

Every client takes a static bearer token and every client delivers text, so `vfs serve` should speak both revisions without sessions, answer in complete text within 32,768 characters, describe itself in server instructions, and leave structured content and resources for later.
