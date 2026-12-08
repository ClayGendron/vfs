# 04: the shell tool and the file tools

Asked: how shell tools and file tools are named, described and answered in the harnesses models already know, so that `cli` and the verb tools are met as familiar. Read on 2026-12-08, at the commits in `refresh.log`: Codex, the OpenAI Agents SDK, Gemini CLI, opencode, the Anthropic Python SDK and Agent SDK, the MCP `filesystem` reference server, bash-tool and just-bash, DesktopCommanderMCP, deepagents, SWE-agent and mini-swe-agent; and four pages, each fetched as Markdown: Claude Code's tools reference, MCP page and hooks page (`code.claude.com/docs/en/{tools-reference,mcp,hooks}.md`) and the API's bash tool page (`platform.claude.com/docs/en/agents-and-tools/tool-use/bash-tool.md`). Code mode and tools as commands are covered by the [2026-11-23 memo](../../../2026-11-23-code-mode-prior-art/2026-11-23-code-mode-keeps-the-tool-catalog-out-of-the-context-and-vfs-can-add-search-and-authority-to-it.md) and its studies 04 and 05, cited here and not repeated.

Path prefixes: CX `codex/codex-rs/core/src`, GM `gemini-cli/packages/core/src`, OC `opencode/packages/core/src`, AS `anthropic-sdk-python/src/anthropic`, DA `deepagents/libs/deepagents/deepagents`, DC `DesktopCommanderMCP/src`, FS `servers/src/filesystem`. Every row and sentence is READ unless it says INFERRED.

## The answer

The field has one name for the argument that holds the command, and it is `command`: ten of twelve shell tools use it, one uses `cmd`, one an array `commands`, and none uses `line`. The ruled `cwd` and `timeout_ms` hold up: `timeout_ms` is the commonest timeout name and the only one that states its unit, and opencode records that models write `cwd` when its tool asks for `workdir`. The ruled result shape also holds up. Showing the exit code only when it is not zero has two precedents, and keeping `isError` for the call's own failure keeps a failed line's whole text in Claude Code, which cuts error results to 10,000 characters. Three things differ from the best-attested practice: every tool says "exit code", not "exit status"; most print a placeholder for empty output; and tools that cut output either keep the tail as well as the head or put the failure's reason first.

## 1. The argument that holds the command

| Tool | Command | Directory (default) | Timeout (default) | Between calls | Source |
|---|---|---|---|---|---|
| Codex `exec_command` | `cmd`, string | `workdir` (turn cwd) | one-shot form `timeout_ms` (10,000); live form `yield_time_ms` (10,000, range 250 to 30,000) | new process | CX `tools/handlers/shell_spec.rs:21-41`, `unified_exec/exec_command.rs:357-374`, `exec.rs:68` |
| OpenAI hosted `shell` | `commands`, array of strings | none | `timeout_ms` | not stated | `openai-agents-python/src/agents/tool.py:1466-1471` |
| Gemini `run_shell_command` | `command` | `dir_path` (project root) | none for the model; 300 s without output | new `bash -c` | GM `tools/definitions/dynamic-declaration-helpers.ts:99-112`, `config/config.ts:1321-1322` |
| opencode `shell` | `command` | `workdir` (current) | `timeout`, ms (120,000) | new process | OC `tool/plugin/shell.ts:31-76` |
| Claude Code `Bash` | `command` | none | `timeout`, ms (120,000; ceiling 600,000) | new process; `cd` carries over under rules | hooks page, "Bash"; tools reference, "Bash tool behavior" |
| Anthropic API `bash_20250124` | `command`, plus `restart` | none | the application's | one live shell | bash tool page, "Parameters", lines 41 and 311 |
| Anthropic SDK toolset `bash` | `command`, `restart` | none | `timeout_ms` (cap 295 s) | one live shell | AS `types/beta/beta_managed_agents_agent_toolset20260401_bash_input.py`, `lib/tools/agent_toolset.py:106,896-900` |
| bash-tool `bash` | `command` | fixed by the host, printed in the description | none | isolated; files persist | `bash-tool/src/tools/bash.ts:13-15,77-78`; `just-bash/packages/just-bash/AGENTS.npm.md:63` |
| DesktopCommander `start_process` | `command` | none | `timeout_ms`, required | live process by `pid` | DC `tools/schemas.ts:27-31` |
| deepagents `execute` | `command` | none | `timeout`, seconds (120) | new process | DA `middleware/filesystem.py:1586-1593`, `backends/local_shell.py:37` |
| mini-swe-agent `bash` | `command` | none | none (30 s in the environment) | new process | `mini-swe-agent/src/minisweagent/models/utils/actions_toolcall.py:14-24`, `README.md:48` |
| SWE-agent `bash` | `command` | none | none | live shell | `SWE-agent/sweagent/tools/commands.py:210-217` |

Count: `command` 10, `cmd` 1, `commands` 1; `line`, `script`, `input` 0. All but one are a string.

Misnaming is recorded, not measured. opencode ships a repair step with a table of "tool names models carry over from other harnesses" (`bash` to its own `shell`) and a rename of `cwd` to `workdir`, with the reason that the stray argument was dropped and the command ran in the wrong directory (OC `plugin/tool-input-repair.ts:25-29,226-232`). mini-swe-agent has an error branch for a `bash` call with no `command` (`actions_toolcall.py:63-64`). No source gives a rate.

## 2. Working directory and state

Nine of twelve have no directory argument. Two use `workdir`, one `dir_path`, none `cwd`; the opencode repair shows `cwd` is what models reach for. Seven start each call fresh. The descriptions that say so are short: deepagents tells the model to use absolute paths and avoid `cd` (DA `middleware/filesystem.py:1694`); just-bash states that only file changes persist (`AGENTS.npm.md:63`). Claude Code's partial carry-over of `cd` needs a paragraph of rules and a reset notice in the result (tools reference, "What persists between commands").

## 3. Timeout

Of the seven that give the model a timeout, four name it `timeout_ms`, two `timeout` in milliseconds and one `timeout` in seconds. The bare name is the one whose unit differs between tools. Defaults: 120 s in three (Claude Code, opencode, deepagents), 10 s in Codex's one-shot form. Claude Code reduces a value above its ceiling instead of refusing it (hooks page, "Bash"). What the model reads when it fires: opencode, "Command timed out after N seconds", advice to rerun with a larger timeout, then an exit code line (OC `shell/result.ts:56-57`); deepagents, the same advice and the output so far, with exit code 124 (DA `backends/local_shell.py:695-712`); Codex, "command timed out after N milliseconds" above the output (CX `tools/mod.rs:145-152`).

## 4. How the result is shaped

| Tool | Streams | Exit code shown | Empty output | Non-zero exit is a tool error |
|---|---|---|---|---|
| Codex | merged | always: "Process exited with code N" in a header (CX `tools/context.rs:603-626`) | header only | yes in the older formatter (CX `tools/events.rs:415-419`) |
| Gemini | merged, after "Output:" | only when not 0: "Exit Code: N" (GM `tools/shell.ts:1162-1187`) | "(empty)" | no; "Error:" is for a spawn failure |
| opencode | merged | only when not 0 or signalled: "Exit code: N", as a last block; a signal reads 128 + n (OC `shell/result.ts:54-67`) | "(no output, exit code 0)" or "(no output)" (`:16`) | no |
| Claude Code | not stated | not stated | not stated | yes, except exit 1 from `grep`, `rg`, `find`, `diff`, `test`, `git diff` and four more (tools reference, "Output limits") |
| Anthropic SDK toolset | stdout then stderr; stderr first on failure (AS `agent_toolset.py:770-771`) | never as a number | "(no output)" (`:933`) | yes (`:932-933`); the API page advises the same (line 1465) |
| bash-tool | separate fields | always, `exitCode` (`bash-tool/src/types.ts:4-9`) | empty strings | no |
| DesktopCommander | merged | always: "Process completed with exit code N" (DC `terminal-manager.ts:694-696`) | "(No output produced)" | no (DC `tools/improved-process-tools.ts:238-273`) |
| deepagents | merged, stderr lines prefixed `[stderr]` (DA `backends/local_shell.py:628`) | always, last line: "[Command succeeded or failed with exit code N]" (DA `middleware/filesystem.py:3254-3256`) | `<no output>` | no; error status is for the tool's own failures (`:3368-3374`) |
| mini-swe-agent | merged | always, first: `<returncode>` (`config/default.yaml:118`) | empty tag | no |

The closest precedents to a last line shown only when the status is not 0 are Gemini and opencode. deepagents has the bracketed last line, always. Every tool writes "exit code"; "exit status" appears in none. SWE-agent found that an empty observation confused the model and returns "Your command ran successfully and did not produce any output" (`SWE-agent/docs/background/aci.md:14`); five of the nine tools above print a placeholder. On `isError`, three of the nine treat a non-zero exit as a tool error and six do not; the API's own guidance sides with the three. One client fact bears on the ruling: Claude Code cuts an MCP result marked `isError` to its first and last 5,000 characters once it passes about 11,000, while a successful text result stays whole up to 50,000 characters (MCP page, "MCP output limits and warnings"). The ruled rule therefore keeps a failed line's 32,768 characters whole there (INFERRED).

## 5. Truncation

| Tool | Limit | Kept | Marker | Rest saved |
|---|---|---|---|---|
| Codex | 10,000 tokens at 4 bytes each; the model may pass `max_output_tokens` | head and tail halves | "…N tokens truncated…" in the middle; "Original token count" in the header (CX `unified_exec/mod.rs:75`; `codex/codex-rs/utils/string/src/truncate.rs:27-40,149-152`) | no |
| Gemini | 40,000 characters (GM `config/config.ts:487`) | first 20%, last 80% | a first line naming the file, then "... [N characters omitted] ..." (GM `utils/fileUtils.ts:814-834`) | yes, `tool-outputs/` |
| opencode | 2,000 lines or 50 KiB (OC `tool-output.ts:13-14`) | shell: head and tail halves | "[lines A-B of T cut (size); full output saved to FILE]" (OC `shell.ts:1220-1242`) | yes |
| Claude Code `Bash` | about 30,000 characters; 10,000 for a failure | success: a 2,000-character preview; failure: head and tail | not stated | success only (tools reference, "Output limits") |
| Anthropic SDK toolset | 30,000 characters | head, with stderr first on failure | "... [N lines truncated] Full output saved to: FILE", with how to read it (AS `agent_toolset.py:105,766-782,849-864`) | yes |
| bash-tool | 30,000 characters a stream | head | "[stdout truncated: N characters removed]" (`bash.ts:18,50-63`) | opt-in tee files |
| deepagents | 100,000 bytes in the shell; 80,000 characters before offload | head; offload shows head and tail | "... Output truncated at N bytes." (DA `backends/local_shell.py:632-634`) | yes (study 05 F16) |
| mini-swe-agent | 10,000 characters | first and last 5,000 | a count of elided characters and a warning that names the next move: `head`, `tail`, a narrower pattern, or a redirect to a file (`config/default.yaml:119-140`) | no |

vfs's 32,768 sits in the cluster of 30,000 to 40,000. vfs keeps a head of stdout then stderr, and its marker already says "narrow the command or redirect it to a file" (`src/vfs/results/execution.py:28,152-166`). Codex, Gemini, opencode, mini-swe-agent and Claude Code (for a failure) keep both ends; the Anthropic toolset keeps the head and moves stderr to the front. Only bash-tool and deepagents' shell keep a plain head.

## 6. The description

Lengths in words: Codex 21; opencode about 90; deepagents about 120; Gemini about 170; DesktopCommander about 220; bash-tool about 60 plus generated lists. The API's built-in bash tool costs 244 to 325 input tokens (bash tool page, "Pricing"). The parts, by how many carry them: what it runs and where (all); what comes back, field by field (Gemini, `dynamic-declaration-helpers.ts:48-57`); quote paths with spaces (opencode, deepagents); prefer the dedicated tools, with a bad example (opencode, deepagents); chain with `&&`, no newlines (deepagents); output is cut and where the rest is (opencode); the working directory and a sample of files (bash-tool). Only bash-tool lists the commands that exist, by category (`bash-tool/src/tools-prompt.ts:35`). None lists forbidden commands; Gemini forbids `&` and deepagents says to avoid shell `find` and `grep` (DA `middleware/filesystem.py:1681-1685`). Claude Code cuts an MCP tool's description at 4,096 characters, 2,048 before v2.1.296, and advises the critical words first (MCP page, "Tool search for MCP server authors").

## 7. Images and binary

No shell tool returns an image from a command's output; all return text. File reads do: Claude Code `Read` returns PNG, JPEG, GIF and WebP as visual content and refuses binary extensions with a suggested next step (tools reference, "Read tool behavior"); Gemini returns image, PDF and audio parts and answers "Cannot display content of binary file" (GM `utils/fileUtils.ts:647-649,744-761`); opencode attaches images and PDFs and refuses other binary (OC `tool/read-filesystem.ts:21-27`); the Anthropic toolset returns image and PDF blocks and an error for other non-UTF-8 files (AS `agent_toolset.py:1002-1023`). The MCP filesystem server has a separate `read_media_file` that returns an `image` or `audio` block, and an embedded `resource` with a blob for anything else (FS `server.ts:478-520`). Codex has a separate `view_image` tool (CX `tools/handlers/view_image_spec.rs:16-47`). The content blocks themselves are the subject of section 10 of `context/research/2026-10-15-the-agent-shell-prior-art-and-experiments.md`.

## 8. Annotations

The filesystem server sets all four hints on every tool: reads are read-only, idempotent, closed-world; `write_file` is destructive and idempotent; `edit_file` and `move_file` destructive and not idempotent; `append_file` neither (FS `server.ts:409-412,581-584,615-618,655-658,971-974`). Its read-only mode drops every tool not marked read-only (`:253-257,364`). Tools that can both read and write: DesktopCommander `start_process` sets `readOnlyHint` false, `destructiveHint` true, `openWorldHint` true (DC `server.ts:917-921`); Supabase `execute_sql` the same with `idempotentHint` false (`supabase-mcp/packages/mcp-server-supabase/src/tools/database-operation-tools.ts:315-318`); genai-toolbox flips its SQL tool to read-only when the source is read-only (`genai-toolbox/internal/tools/postgres/postgresexecutesql/postgresexecutesql.go:126-143`). Claude Code runs read-only tools in parallel and may repeat a read-only or idempotent call after a dropped connection (MCP page, "Mark tools that are safe to call twice").

## 9. File tools

| Harness | read | edit | glob and grep | Path key |
|---|---|---|---|---|
| Claude Code | `Read`: `offset`, `limit` | `Edit`: `old_string`, `new_string`, `replace_all` | `Glob`: `pattern`, `path`; `Grep`: `pattern`, `path`, `glob`, `output_mode` | `file_path` |
| deepagents | `read_file`: `offset`, `limit` | `edit_file`: same three | `glob`, `grep`: same; also `ls`, `delete` | `file_path` |
| Anthropic SDK toolset | `read`: `view_range` | `edit`: same three | `glob`, `grep`: `pattern`, `path` | `file_path` |
| Gemini | `read_file`: `start_line`, `end_line` | `replace`: `old_string`, `new_string`, `allow_multiple` | `glob`, `grep_search`; `list_directory` | `file_path`, `dir_path` |
| opencode | `read`: `offset`, `limit` | `edit`: `oldString`, `newString`, `replaceAll` | `glob`, `grep`: `pattern`, `path` | `path` |
| MCP filesystem | `read_text_file`: `head`, `tail` | `edit_file`: `edits` of `oldText`, `newText`; `dryRun` | `search_files`; `list_directory`, `directory_tree`, `move_file`: `source`, `destination` | `path` |
| DesktopCommander | `read_file`: `offset`, `length` | `edit_block`: `old_string`, `new_string` | `start_search` | `path`, `file_path` |

Sources: hooks page, tool input tables; DA `middleware/filesystem.py:1460-1582`; AS `agent_toolset.py:981-1162`; GM `tools/definitions/base-declarations.ts:16-69`; OC `tool/plugin/{read,edit,grep,glob}.ts:19-37`; FS `server.ts:70-222`; DC `tools/schemas.ts:59-211`. Codex has no file tools: it reads through the shell and writes with `apply_patch`, a grammar and not JSON (CX `tools/handlers/apply_patch_spec.rs:9-27`).

Converged: `pattern`, `content`, and `old_string` with `new_string` in five of seven; `replace_all` in three, with three other spellings. Split: `file_path` against `path`, and line `offset` with `limit` against line ranges. vfs matches on `path`, `pattern`, `content`, `replace_all`, and on the bare names `read`, `write`, `edit`, `glob`, `grep`, `ls`, `delete`. It differs in three places: `edit` takes `old` and `new`; `read` takes a byte `range`; `move` and `copy` take `src` and `dest` (`src/vfs/base.py:872-879,1138-1145,1488-1491`). For a mounting vfs this does not matter: a program reads the schema. A model pointed at `/mcp/verbs` would most likely misfire on `old_string` and on `offset` (INFERRED).

## 10. One tool or many

The numbers are in the earlier memo, section 3, and study 04, findings 22 to 25. In short: SWE-agent's designed interface beat a bare shell, 18.0% against 11.0% on SWE-bench Lite, and each gain came from bounding output. Later bash-only agents reverse it: mini-swe-agent claims over 74% on SWE-bench Verified with one `bash` tool (`README.md:28`), and "Is Bash All You Need?" reports bash alone ahead by 21.8 to 24.5 points with 19 to 72% fewer tokens. Vercel's 80% to 100% rests on about five queries. On context cost, one bash tool is 244 to 325 tokens, against about 140,000 for a real 1,107-tool catalog. Every shell in those comparisons had a full machine behind it. No source measures a shell with a fixed program table and no interpreter, which is what vfs has.

## What this means for vfs

1. **Name the wire argument `command`.** This disagrees with the ruled `line`: 10 of 12 tools say `command` and none says `line` (section 1), and a harness has had to repair a less familiar name in production. The evidence is a count and one recorded repair, not a measured error rate. The Python `fs.cli(line)` need not change. If `line` stays, accept `command` when `line` is absent and say so in the result, as opencode does.
2. **Keep `cwd`, default `/`.** It is the name models write unprompted (section 1). Say in one sentence that each call is a new shell and only files persist (section 2).
3. **Keep `timeout_ms`.** It is the commonest name and states its unit (section 3). State the default and the ceiling in the argument's description, reduce a larger value instead of refusing it, and let the host set both. 120,000 is the modal default; vfs's own figure belongs to the spike in study 07.
4. **Description, under 2,048 characters, critical words first** (section 6): what it is, one line of bash over a governed file tree, run as the caller; the list of programs that exist, since only bash-tool's shell is as restricted and it lists them; no interpreter and no network; each call fresh, `cwd`; what comes back, including the exit line and the cut marker; quote paths with spaces.
5. **Annotations**: `readOnlyHint` false, `destructiveHint` true, `idempotentHint` false, `openWorldHint` false, since a line reaches nothing outside the namespace. This is DesktopCommander's and Supabase's pattern for a tool that can do both, with the world closed (section 8). If `serve` gains a read-only mode, flip the first two, as genai-toolbox does.
6. **Keep `isError` for the call's own failure.** Six of nine tools do the same, and Claude Code would otherwise cut the text to 10,000 characters (section 4).
7. **Verbs keep their own names and arguments** (section 9). A page for models, if one is ever written, names the three differences.
8. **`cli` answers text alone.** No shell tool returns an image from a command; output that is not text is named by path and size, not decoded, and images belong to `read` on `/mcp/verbs` (section 7).

The three things in how results are shown that most affect recovery from a failed line:

- **The reason must survive the cut.** vfs keeps a head of stdout then stderr, so a failing line with long output loses its stderr. Put stderr first when the status is not 0, as the Anthropic toolset does, or keep a tail (section 5).
- **Say "exit code", and never answer with nothing.** `[exit code: N]` matches every surveyed tool; a line that exits 0 and prints nothing should read "(no output)" (section 4).
- **A refusal names the next move.** The time-out text gives the limit and says to pass a larger `timeout_ms`; "command not found" names what exists, which `src/vfs/shell/host.py:139-143` already does for five names; the cut marker keeps its redirect hint (sections 3 and 5).

## Not read or not checked

- Claude Code's own `Bash` description and the exact words of its results: the documentation gives the arguments and the limits, not the text.
- opencode no longer has a description file for its shell tool at this commit; the tool is named `shell` and its description is built in code, which is what was read. The clone's origin is `sst/opencode`; its `package.json` names `anomalyco/opencode`.
- `claude-agent-sdk-python` holds no tool input types; only a mention of `run_in_background` was found.
- The SWE-agent paper and the two 2026 interface papers were not opened; their figures are from the earlier study, which read them partly through search excerpts.
- No model was run. Whether `line` is in fact misnamed, and how often, is unmeasured.
- Word counts of descriptions are approximate; DesktopCommander's includes list markers.
- The OpenAI hosted shell tool was read only through the Agents SDK's types.

## One line

Call the argument `command`, keep `cwd` and `timeout_ms`, say "exit code", never return an empty answer, and make sure the reason for a failure survives the cut.
