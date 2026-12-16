# What eight agent harnesses do with a file the agent has not read

A research memo of 2026-12-12. It asks one question for [the plan](../plan.md): when an agent edits or overwrites a file it has not read in the conversation, does the harness refuse? The draft of [what a session remembers](../../2026-11-22-the-session-remembers-what-it-read/spec.md) refused, with the kind `vfs.conflict.unread`.

## Sources

Six clones, each made on 2026-12-12 at the default branch's head, beside this checkout. Each license was read after cloning. Nothing was copied.

| Project | Commit | Date of commit | License |
|---|---|---|---|
| pi (`badlogic/pi-mono`) | `771646c` | 2026-12-12 | MIT |
| Gemini CLI (`google-gemini/gemini-cli`) | `2ecf9dc` | 2026-12-11 | Apache-2.0 |
| Cline (`cline/cline`) | `e75f316` | 2026-12-11 | Apache-2.0 |
| aider (`Aider-AI/aider`) | `5dc9490` | 2026-05-22 | Apache-2.0 |
| goose (`block/goose`) | `b87aff2` | 2026-12-11 | Apache-2.0 |
| opencode (`anomalyco/opencode`) | `c542d43e` | 2026-12-12 | MIT |

Two more were not read as source on this day. Codex is taken from [the study of 2026-11-22](../../2026-11-22-a-session-is-stored-named-and-forked/research/coding-agent-sessions.md), read then at `104d2564`. Claude Code is closed source, and what is said of it is read from the descriptions of its `Edit` and `Write` tools as a session of 2026-12-12 presented them.

## What each does

| Harness | An edit of a file not read | An overwrite of a file not read | What guards an edit |
|---|---|---|---|
| Claude Code | Refused by the tool's own description; a note of the same session says an edit inside the working directory no longer needs a read | Refused | A prior read, and the old text |
| opencode | Allowed | Allowed | `oldString` must match exactly once |
| Codex | Allowed | Allowed | The patch's context lines must match |
| pi | Allowed | Allowed | Each `oldText` must match one region |
| Gemini CLI | Allowed | Allowed | `old_string` must match exactly one occurrence |
| Cline | Allowed | Allowed | The search block must match; the model is told to read again a file the user changed |
| goose | Allowed | Allowed | The prompt advises reading before editing |
| aider | A person is asked | A person is asked | The search block must match |

- **pi.** The edit tool's description states only that every `oldText` must match a unique region of the file (`packages/coding-agent/src/core/tools/edit.ts:146-147`). The write tool "creates the file if it doesn't exist, overwrites if it does" in its description's words (`write.ts:51-52`). Neither file names a read.
- **Gemini CLI.** The edit tool hashes the file's content to see whether the file changed during its own attempt to correct a failed edit (`packages/core/src/tools/edit.ts:578-592`). That is one call checking its own work, and no record of an earlier read is kept. A search of the tool definitions and prompts found no rule that a file be read before it is edited.
- **Cline.** A tracker records when the model read a file, when it edited it and when the user edited it. Its own comment says the record is used to tell the model that a change occurred and to read the file again before changing it, and that it fixed diff edits failing on a file modified since it was read (`apps/vscode/src/core/context/context-tracking/FileContextTracker.ts:10-15`). It is a notice and not a refusal. Where the notice reaches the model was not found.
- **aider.** A file must be added to the chat before it is edited. An edit to a file that was not added asks the person "Allow edits to file that has not been added to the chat?" (`aider/coders/base_coder.py:2226-2231`).
- **goose.** The developer extension's instructions end "always reading before editing" (`crates/goose/src/agents/platform_extensions/developer/mod.rs:69`). A search of the crates for a refusal of an unread file found none; the tool's code was not read line by line.
- **opencode.** The edit tool requires that `oldString` match exactly once unless `replaceAll` is set (`packages/core/src/tool/plugin/edit.ts:25-29`), and the write tool overwrites an existing file (`packages/core/src/tool/plugin/write.ts:48-54`). The study of 2026-11-22 holds the history: a record of each read, kept in memory by session and path with a modification time, refused an unread file and a changed one from 2025 until it was deleted on 2026-04-16, after false refusals on restart, on undo, after a formatter ran and after the agent's own shell wrote a file. No such record is in the tree at `c542d43e`.

## What it means for a session

1. **Six of eight do not refuse, one asks a person, and one refuses.** The refusal of an unread file is not the practice of the field.
2. **The guard every harness keeps is the edit's own.** An edit states the text it replaces, and a file that does not hold that text is not changed. vfs's `edit` has the same guard.
3. **The one harness that built the refusal as a stored record removed it.** Its failures were of the record, held in memory and compared by time. A refusal for a file that changed, compared by version and stored with the session, has none of them; that is the half of the guard vfs keeps.
4. **A harness works in one person's working tree, with a version control system beneath it.** vfs is one store with many writers. So "changed since it was shown" matters more in vfs than in any harness read here, and "not shown" matters as little.

## Not checked

- Claude Code's behaviour was not run. Its row rests on tool descriptions alone.
- Codex was not read again after 2026-11-22.
- goose's and Cline's tool code was searched and not read whole.
- No harness was run.

## One line

Only one of eight harnesses refuses a change to a file the agent has not read, so a session refuses only a change to a file that moved on since it was shown.
