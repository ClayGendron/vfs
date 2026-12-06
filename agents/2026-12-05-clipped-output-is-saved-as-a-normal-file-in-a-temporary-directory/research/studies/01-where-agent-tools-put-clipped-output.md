# Where clipped tool output goes: prior art, 2026-12-05

Labels: EXECUTED (ran something here), READ (source or doc, cited), INFERRED (reasoning). Web claims for Claude Code docs, the Anthropic API, Cursor, Manus, OpenAI docs and OpenHands came from a delegated web pass; they are READ at the URLs it cited and were not re-fetched by this pass.

## Sources studied

| Clone | Commit, date | License | Notes |
|---|---|---|---|
| claude-agent-sdk-python | 6a1d71e 2026-12-04 | MIT | refreshed to origin/main |
| codex | ae5fc446f 2026-12-05 | Apache-2.0 | refreshed to origin/main |
| gemini-cli | read at origin/main aafdfdfb5 2026-11-23 via `git show`; working tree is dirty (11 modified, ~590 deleted files at d42e3f1e7 2025-08-01), so it was NOT refreshed | Apache-2.0 | remote ref is from an earlier fetch, 12 days old |
| opencode | 0d0dd1997b 2026-12-05 | MIT | refreshed to origin/dev (its default) |
| deepagents | c35a68b1a 2026-12-05 | MIT | refreshed |
| deepagentsjs | 61b0f0e 2026-12-04 | MIT | refreshed |
| openai-agents-python | f5b9a6e 2026-12-05 | MIT | refreshed |
| modelcontextprotocol | e1effa02 2026-12-03 | MIT moving to Apache-2.0 (LICENSE says transition in progress) | refreshed |
| letta, just-bash, bashkit | refreshed (8816d3a85, e52a90a, 30f398f) but not studied for lack of time; just-bash's root has no LICENSE file at top level of `git ls-tree` | | |
| Claude Code CLI binary | v2.1.337, `~/.local/share/claude/versions/2.1.337` | proprietary | `strings` only, plus this machine's own transcripts |

Earlier memos: `context/research/2026-10-15-the-agent-shell-prior-art-and-experiments.md` covers output caps of the bash peers (just-bash 30,000 chars with a marker; bashkit 1 MiB with a flag) and the MCP content-block matrix, but nothing on spilling output to a file or on scratch directories. `context/research/2026-03-04-deepagents-analysis.md` predates `artifacts_root` (added 2026-04-07) and never mentions large-result eviction; its backend table is still right in shape. Its "grover" naming is stale.

---

## 1. Claude Code and the Agent SDK

**A.** Large results are written to a file; the model gets a preview and the path.
- EXECUTED: 28 transcripts of this project contain the marker; 247 files sit under `~/.claude/projects/<project-slug>/<session-id>/tool-results/`, named like `b0uucgdn3.txt`, also `webfetch-<ts>-<id>.pdf`.
- READ (code.claude.com/docs/en/tools-reference.md#output-limits): Bash inline up to about 30,000 chars; above, path plus up to 2,000-char preview; saved file capped at 64 MiB; a failing command gets a head-and-tail excerpt of about 10,000 chars and no file.
- READ (code.claude.com/docs/en/mcp.md): MCP results over `MAX_MCP_OUTPUT_TOKENS` (default 25,000) or 50,000 chars are replaced by a message naming the file; a server can raise the per-tool threshold with `_meta["anthropic/maxResultSizeChars"]`, ceiling 500,000.
- READ (claude-agent-sdk-python `src/claude_agent_sdk/__init__.py:222-225, 459-468` at 6a1d71e): the SDK's `ToolAnnotations(maxResultSizeChars=N)` is "the size, in characters, up to which Claude Code keeps this tool's result inline instead of persisting it to a file and showing a preview", sent as `_meta["anthropic/maxResultSizeChars"]` "because MCP clients drop annotation fields they do not know".

**B.** Location fixed by the product: `~/.claude/projects/<project-slug>/<session-id>/tool-results/`. Scope: one session (directory per session id), but readable by any process of the same OS user (INFERRED; plain files). EXECUTED (binary strings): the directory is created with mode 448 (0o700); the code refuses a path that is a symlink or has more than one link ("tool result path has another name; not persisted"); a `truncatedAtBytes` field records a cap on what is saved. Lifetime: READ (claude-directory.md) deleted with the transcript after `cleanupPeriodDays` (default 30). The user, not the model or the app, sets the thresholds (`BASH_MAX_OUTPUT_LENGTH`, `bashOutputMaxChars`, `MAX_MCP_OUTPUT_TOKENS`). READ (CHANGELOG): v2.1.265 a 1 GB cap on saved results; `--no-session-persistence` removes them on exit.

**C.** EXECUTED (transcript): `<persisted-output>\nOutput too large (84.4KB). Full output saved to: /Users/.../tool-results/bi0n0jiqy.txt\n\nPreview (first 2KB):\n...\n...\n</persisted-output>`. EXECUTED (binary): the template `Output too large (${size}). Full output saved to: ${filepath}`.

**D.** Scratchpad. EXECUTED (this session's own system prompt): "Scratchpad directory: /private/tmp/claude-501/<project>/<session-id>/scratchpad — always use it for temporary files ... session-specific, isolated from the project". And: "A reboot or routine cleanup can clear it, so anything the user will want to keep belongs somewhere durable instead." READ (claude-directory.md): per-session, moved by `CLAUDE_CODE_TMPDIR`, deleted with the session transcript, only for claude.ai sign-ins. EXECUTED (binary): the CLI refuses a temp folder that is a symlink or owned by another account and tells the user to "set CLAUDE_CODE_TMPDIR to a folder only you can write". Background tasks: READ (SDK `types.py:1655-1673`) a `TaskNotificationMessage` carries `output_file`; READ (CHANGELOG v2.1.277) the TaskOutput tool was removed and the model reads the output file with Read.

**E.** READ (CHANGELOG): v2.1.2 "Changed large bash command outputs to be saved to disk instead of truncated, allowing Claude to read the full content"; v2.1.51 threshold lowered from 100K to 50K chars to cut context; v2.1.5 added `CLAUDE_CODE_TMPDIR`; v2.1.89 hook output over 10,000 chars spilled too; v2.1.304 Bash output joined the session `tool-results` folder; v2.1.325 the model was told the scratchpad can be cleared. READ: issue anthropics/claude-code#17944 quotes the marker and reports `BASH_MAX_OUTPUT_LENGTH` being ignored.

## 2. Anthropic API tools

**Memory tool.** READ (platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool): client-side; commands view, create, str_replace, insert, delete, rename; `/memories` is "a prefix that your handler maps onto real storage"; the developer must reject paths outside it. Injected wording: "IMPORTANT: ALWAYS VIEW YOUR MEMORY DIRECTORY BEFORE DOING ANYTHING ELSE." and "ASSUME INTERRUPTION: Your context window might be reset at any moment". `view` truncates over 16,000 chars; docs advise the developer to cap sizes and "Periodically delete memory files". INFERRED: this is the API's one case of a fixed model-visible path whose storage and scope the developer decides.

**Code execution.** READ (code-execution-tool doc): a new container per request unless the container id is passed back; `expires_at`, expiry "30 days after creation"; 5 GiB disk; stdout/stderr returned; files left in `$OUTPUT_DIR` come back as `file_id`s for the Files API; oversized output fails as `output_file_too_large` rather than truncating.

**Context editing.** READ (build-with-claude/context-editing): `clear_tool_uses` "replaces each cleared result with placeholder text indicating to Claude that it was removed"; defaults trigger 100,000 tokens, keep 3; the API stores nothing, the client keeps history. Exact placeholder string: not found.

## 3. OpenAI Codex CLI

**A.** Exec output is middle-truncated (head and tail kept) and the rest is dropped. READ `codex-rs/utils/output-truncation/src/lib.rs:54-79`; `models-manager/models.json:15-18` default policy tokens 10,000; `core/src/unified_exec/mod.rs:75-77` `DEFAULT_MAX_OUTPUT_TOKENS` 10,000 and a 1 MiB capture buffer; the model may pass `max_output_tokens` per call (`code-mode-protocol/src/description.rs:40`). User config `tool_output_token_limit` (`config/src/config_toml.rs:355`, applied in `models-manager/src/model_info.rs:33-44`).

**B.** Exec output: nothing saved (READ: no "saved to" path outside `hooks/`). Hook output only: READ `hooks/src/output_spill.rs:12-13, 45-58, 128-135`: over 2,500 tokens, written to `<OS temp_dir>/hook_outputs/<thread_id>/<uuid>.txt`; scope one thread; no cleanup code found (INFERRED: left to the OS temp reaper).

**C.** READ: `Warning: truncated output (original token count: N)\nTotal output lines: M\n\n<head>…K tokens truncated…<tail>`; hook spill footer `Full hook output saved to: <path>`.

**D.** No named scratch directory. READ (`core/src/config/mod.rs:4793-4803`; `cloud-client/src/activation.rs:219-220, 458-459`): the sandbox treats `$TMPDIR` and `/tmp` as writable roots unless `exclude_tmpdir_env_var` / `exclude_slash_tmp`.

**E.** READ (openai/codex#7867, via web pass): the old prompt said "Command line output will be truncated after 10 kilobytes or 256 lines"; removed in PR #7941 (Dec 2025); v0.60 raised the default to 10k tokens.

## 4. Gemini CLI (origin/main aafdfdfb5, not refreshed)

**A.** Shell output only: over `truncateToolOutputThreshold` (default 40,000 chars, `packages/core/src/config/config.ts:487`) the full text is saved and the model gets head 20% plus tail 80%. READ `packages/core/src/scheduler/tool-executor.ts:227-243`. A later masking pass replaces old tool output in history with a file pointer (`context/processors/toolMaskingProcessor.ts:122-137`).

**B.** READ `packages/core/src/utils/fileUtils.ts:839-866`: `<projectTempDir>/tool-outputs/session-<id>/<tool>_<callId>.txt`; `projectTempDir` = `~/.gemini/tmp/<project-identifier>` (`config/storage.ts:24, 195-197, 230-234`). Fixed by product. Note: the executor passes `this.context.promptId` into the `sessionId` parameter (tool-executor.ts:237), so the subfolder is keyed by prompt id (INFERRED from the call). Cleanup: READ `packages/cli/src/utils/sessionCleanup.ts:86-97, 115-120`: tool-outputs deleted with a session's artifacts, only when the user enables `general.sessionRetention` (maxAge). No size cap on the saved file found.

**C.** READ fileUtils.ts:828: `Output too large. Showing first {h} and last {t} characters. For full output see: {path}` then `... [{n} characters omitted] ...`. Masking: `<tool_output_masked>\n[Tool {type} string ({MB}MB, {lines} lines) masked to preserve context window. Full string saved to: {path}]`.

**D.** READ `packages/core/src/prompts/snippets.legacy.ts:674`: "redirect stdout and stderr to temp files in the project's temporary directory. For example: 'command > <temp_dir>/out.log'". Sandboxed prompts mention "the project directory or system temp directory" (snippets.ts:448-476). Scope: project, per user, under `~/.gemini/tmp`.

## 5. opencode (origin/dev 0d0dd1997b)

**A/B.** READ `packages/core/src/tool-output.ts:13-16, 68-149`: any tool result over 2,000 lines or 50 KiB is cut to its start and the full text written to `<Global.data>/tool-output/tool_<id>` (`~/.local/share/opencode/tool-output`, `packages/util/src/global-roots.ts:5`, `global.ts:12`). Scope: every session and project of that OS user, one flat folder (INFERRED from the single directory). Lifetime: 7-day retention swept by a background cleanup (`RETENTION`, `cleanup`). User config `tool_output: {max_lines, max_bytes}` (`packages/schema/src/config/tool-output.ts`). If the write fails the preview is still returned with the reason (commit 51fcace74a). Shell keeps its own per-shell output file and reports `fullOutputPath` (`tool/plugin/shell.ts:95-96, 236`). MCP binary resources are saved to a file too (`tool/mcp.ts:179`).

**C.** READ tool-output.ts:122-124: `[showing lines 1-{n} of {total}; full output saved to {file}]` (or `full output could not be saved: {reason}`). Shell tool description (shell.ts:52-53): "When output is large, the full result is saved to a file and a truncated preview is returned." "Rely on automatic truncation unless filtering the output is more useful."

**D.** No scratch directory found in core (looked for temp/scratch in `packages/core/src`).

**E.** READ (removed `packages/opencode`, at 44b6938b2ad^, `tool/truncation`): earlier marker "The tool call succeeded but the output was truncated. Full output saved to: {file}\nUse the Task tool to have explore agent process this file with Grep and Read (with offset/limit). Do NOT read the full file yourself". Commits: 8118690839 (2026-09-24) "show line counts when tool output is truncated"; 7392bd4567 (2026-11-11) "show the start of tool output that exceeds the limit" (it previously could show the tail). Bodies empty; no rationale text.

## 6. LangChain deepagents (Python c35a68b1a; JS 61b0f0e)

**A.** Any tool result over `tool_token_limit_before_evict` (default 20,000 tokens, 4 chars a token) is written to the agent's own filesystem backend and replaced by a head+tail preview and the path. READ `libs/deepagents/deepagents/middleware/filesystem.py:1203, 2008, 1967-1971`; `_message_eviction.py:260-279`. Human messages over 50,000 tokens likewise. Excluded: ls, glob, grep, read_file, edit_file, write_file, delete, with reasons (filesystem.py:1838-1867: tools that truncate themselves should prompt a narrower query; read_file re-reading would loop).

**B.** Path `{artifacts_root}/large_tool_results/{sanitized tool_call_id}` (filesystem.py:2105-2108). Summarization offloads go to `{artifacts_root}/conversation_history/{uuid}.md`; binary blobs to `{artifacts_root}/blobs/<sha256>`. The developer chooses where that lands, in two ways:
1. `CompositeBackend(default, routes={prefix: backend}, artifacts_root="/")` (backends/composite.py:228-283): longest-prefix routing; `artifacts_root` moves all middleware offloads (added 753ee567f, 2026-04-07, #2490; it replaced summarization's `history_path_prefix`, summarization.py:761).
2. The backend picked for that prefix sets scope and lifetime: `StateBackend` (default, graph.py:732) "Files persist within a conversation thread but not across threads" (state.py:39-43), checkpointed; `StoreBackend(namespace=lambda rt: ...)` "persist across all threads", scoped by the developer's namespace factory, e.g. `(rt.server_info.user.identity, "filesystem")` (store.py:111-138); a sandbox or local filesystem backend puts it on disk.
Example from the middleware docstring (filesystem.py:1980-1984): `CompositeBackend(default=StateBackend(), routes={"/memories/": StoreBackend(namespace=...)})`. No cleanup of evicted files in either backend (INFERRED: state dies with the thread; store entries live until deleted). If the write fails the original message is kept (`_message_eviction.py:276-277`). JS mirrors it (`libs/deepagents/src/middleware/fs.ts:2447` `toolTokenLimitBeforeEvict = 20000`).

**C.** READ `_message_eviction.py:31-40`: "Tool result too large, the result of this tool call {id} was saved in the filesystem at this path: {path}" ... "make sure to only read part of the result at a time" ... "specifying an offset and limit". Grep tool description (filesystem.py:1676): "Offloaded large tool results live under the artifacts root (`/large_tool_results/` by default); grep that directory to search them".

**D.** No separate scratch directory; the default StateBackend tree is itself thread-scoped scratch (INFERRED). The 2026-03-04 memo's example routes `/temp/` to StateBackend.

**E.** `artifacts_root` commit has no body. Exclusion comment above is the written rationale.

## 7. Cursor

READ (cursor.com/blog/dynamic-context-discovery, 2026-01-06): "we instead write the output to a file and give the agent the ability to read it"; agent may `tail` it; chat history becomes a searchable file after summarization; MCP tool descriptions synced to a folder per server (46.9% fewer tokens); terminal output synced to the local filesystem. Reason: truncation "can lead to data loss". Location, scope and cleanup: not found.

## 8. Manus

READ (manus.im blog, 2025-07-18): file system as "the ultimate context ... unlimited in size, persistent by nature"; compression restorable: content dropped "as long as the URL is preserved", a document's contents omitted "if its path remains available in the sandbox". Reason: "overly aggressive compression inevitably leads to information loss". Location is the per-task sandbox VM (INFERRED); lifetime not found.

## 9. OpenAI containers and Agents SDK

READ (developers.openai.com code interpreter guide): "A container expires if it is not used for 20 minutes", data then "discarded ... and not recoverable"; files cited as `container_file_citation`. READ (shell tool guide): "`/mnt/data` is always present and is the supported path for user-downloadable artifacts"; `max_output_length` echoed in `shell_call_output`. READ (openai-agents-python `src/agents/run_internal/tool_actions.py:565-623`): local shell output is sliced `output_text[:max_output_length]` (head only, rest dropped, min of requested and returned limit); sandbox PTY output is truncated by tokens (`sandbox/session/pty_output.py:157`). No saving found.

## 10. MCP (2026-07-28)

READ `docs/specification/2026-07-28/server/tools.mdx:456-476`: "A tool MAY return links to Resources ... the tool will return a URI that can be subscribed to or fetched by the client"; links "are not guaranteed to appear in the results of a `resources/list` request". READ `changelog.mdx:12`: protocol-level sessions and `Mcp-Session-Id` removed; "Servers that need cross-call state use explicit, server-minted handles passed as ordinary tool arguments" (SEP-2567). The earlier memo (2026-10-15 section 10) found no client fetches a resource link; not re-verified.

## 11. OpenHands SDK

READ (OpenHands/software-agent-sdk main, `openhands-sdk/openhands/sdk/utils/truncate.py`, terminal `definition.py`, `conversation/state.py`): head and tail kept, `MAX_CMD_OUTPUT_SIZE` 30,000; full output saved to `<persistence_dir>/observations/{tool}_output_{hash}.txt` (content-addressed, not rewritten if present); dropped when the conversation has no `persistence_dir`. Marker: "<response clipped><NOTE>Due to the max output limit, only part of the full response has been shown to you. The complete output has been saved to {file_path} - you can use other tools to view the full content (truncated part starts around line {line_num}).</NOTE>"

Letta, just-bash, bashkit: not studied this pass.
