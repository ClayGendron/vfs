# A stream that a line or an `exec` through a session prints past its reply is saved whole in the session's folder, the reply names its whole path, and a call with no session is told that nothing was saved

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is part 4 of [the plan for spec 4](plan.md), "A session is stored and remembers", whose table says it is done when "a stream a line through a session prints beyond its reply is saved under the folder's `output/` as a normal file, the reply names the whole path, and a line with no session is told that nothing was saved". It is converted from [clipped output is saved as a normal file in a temporary directory](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/spec.md), decisions 5, 6 and 9, its ruling 8 and its choice 3, and from ruling 14 of [the spec for `exec`](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md), under the plan's rulings 8 to 14 and 20. It rests on [part 2](part-2-a-session-is-made-for-a-principal-or-an-audience-and-stored-under-its-owner-id-and-its-id.md) and [part 3](part-3-a-sessions-folder-under-tmp-is-reached-only-through-that-session-is-in-no-index-and-ends-with-its-session.md), which are specified and not built, and on the cut of a `Run` and the verb `write`, which are built. Two probes were run for it on 2026-12-13 through the public API of `dev`: [the first](probes/part_4_what_a_reply_does_today_when_a_line_prints_past_its_budget.py) showed what a reply does today when a line or an `exec` prints past it, and [printed this](probes/part_4_what_a_reply_does_today_when_a_line_prints_past_its_budget_output.md); [the second](probes/part_4_what_saving_cut_output_costs_on_each_engine.py) counted the statements of the write this part adds on SQLite and on Postgres 16 and asked whether `search` returns a file beneath `/tmp` today, and [printed this](probes/part_4_what_saving_cut_output_costs_on_each_engine_output.md).

## The outcome wanted

- **A long output through a session is cut, and its whole is a file.** An agent working in the session `thread-7` of `ann` runs `grep -rn TODO /repo`, which prints 2 MB. `await session.cli(...)` returns a `Run` whose `stdout` holds the first lines of the output, at most 32,768 characters with the marker, and ends with one line: `[output truncated: 2063118 characters removed, 41020 rows remaining; stdout is saved whole in /tmp/ann/thread-7/output/k5v2p7m3q9x4c8d1n6b2r0t5wa.stdout.txt]`. The agent reads the rest with `tail -n 41020 /tmp/ann/thread-7/output/k5v2p7m3q9x4c8d1n6b2r0t5wa.stdout.txt`, `grep` or `sed -n`, as it reads any file.
- **Both streams are seen.** A line whose standard output is long and whose standard error holds three lines of errors returns the three lines whole, and the head of standard output.
- **`exec` is held the same way.** A tool run through `session.exec` that prints 140,000 characters is cut and saved by the same rule.
- **Nothing is saved where nothing was cut.** A line whose two streams fit the reply returns them whole and writes nothing.
- **A call with no session saves nothing, and says so wherever it is cut.** `fs.cli(...)` with no session returns its whole output, as today. Where a reply is drawn with a budget, over MCP or by `run.to_str(budget=...)`, its marker ends "nothing was saved: narrow the command or redirect it to a file".
- **The file is the session's alone.** No other session, of the same people or of others, no call with no session, no search, no listing and no trash path reaches it, and it ends with the session.

How it is seen: `run.saved` names the path the marker names, `await session.read(path)` returns the whole 2 MB, and `await other_session.read(path)` answers `vfs.not_found`.

## Builds on

- **Part 2, a unit of this conversion: specified, reviewed, not built.** Relied on: its decision 2, `await fs.session(id, principal=..., actor=...)`, `audience=[...]` or `authority=...` returns the handle; its decision 3, the owner id; its decision 8, a handle holds a `SessionRef` that names a session by its owner id and its id, never by a key; its decisions 12 and 14, `fs.remove_session` and the expiry run each ending by name while the row is closing, and part 3 appends the ending of folders. Nothing of this part is a row of the kernel store.
- **Part 3, a unit of this conversion: drafted, not built.** Relied on, outside its decisions 12 to 15, which are being aligned with part 2: decision 1, the folder `/tmp/<owner's segment>/<id>` in the root storage; 2, its longest path; 4, the handle's authority carries `session_folder`, set only by the kernel's `session`; 5, a root that keeps no folders gives none; 6 and 7, every stored right stops at `/tmp`, and a call through a session holds `read_write` beneath its own folder alone; 8, every op at another folder answers as for a path that is not there; 9, a session cannot make, destroy or remake its folder; 16, nothing beneath `/tmp` is indexed or searched; 17, `TMPDIR`; 18, a keyed resend is answered only inside its session. Part 3 leaves `output/` and the saving of cut output to this part and reserves no name inside a folder.
- **[Part 5](part-5-a-session-keeps-the-version-of-each-file-it-was-shown-and-a-change-to-a-file-that-moved-on-is-refused-as-changed.md), a unit of this conversion: drafted, not built.** Its decision 14 splits the kernel's `cli` into a private body that takes a router, so that `session.cli` runs the line through the session's guard, and forwards `session.exec` as today. Nothing of it is relied on. The save of decision 4 follows whichever body the kernel's `cli` has when this part lands.
- **The cut of a `Run`, built.** `Run.to_str(budget=...)` and `fit_run` keep the head of `stdout + stderr` by whole lines and end it with one marker line (`src/vfs/results/execution.py:140-170`, `:195-213`), drawn by `fit_output` and `_marker` (`src/vfs/results/render.py:430-453`, `:822-825`) over `cut_body` (`src/vfs/results/cut.py`). The served `cli` tool draws a `Run` the same way (`src/vfs/mcp/reply.py:266-370`).
- **The verb `write`, built.** `if_absent` only creates and refuses a path that holds a row with `exists`; `parents` makes missing parents; both apply to every entry of a batch (`src/vfs/base.py:1238-1250`).
- **`exec`, built.** `fs.exec` routes to the storage that serves the path and lifts its answer to a `Run` with `run_of` (`src/vfs/base.py:2339-2395`, `src/vfs/results/execution.py:279-304`). **Decided 2026-12-06** (the `exec` spec's ruling 14): the blocks a tool call returns follow the rule for a line's clipped output.
- **[A served request is given a session made from its authority](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md), specified and not built.** Until it is built a call over MCP uses no session (the plan's "Rulings in force"). Its decision 2 says a request with no session is told that nothing was saved "as part 4 of spec 4 words it"; decision 10 here words it.

Build order: after part 3, in the same track (the plan, "The order"). If part 5 lands first, the save follows part 5's private body of `cli`; if after, part 5 keeps it there.

## Terms

- **The reply** of a `cli` or an `exec` call is the `Run` it returns.
- **Cut.** A stream is cut when the reply holds its head and not its whole.
- **The share** of a stream is the characters of the reply it may take, its marker included (decision 2).
- **Saved.** A cut stream is saved when its whole stands as a file in the session's folder before the reply is returned.
- **The stem** is the part of a saved file's name before `.stdout.txt` or `.stderr.txt`, one for both files of one call.
- **The outermost call** is a `cli` or an `exec` that no line is running: the call context names no line (`src/vfs/decisions.py:239-243`).

## What the code does today

Read at `63e83d8d`, and run where a line says so.

- **A line's reply holds everything it printed, up to `output_bytes`.** The host gathers each stream's bytes and builds the `Run` from them whole, decoded as UTF-8 with invalid bytes replaced (`src/vfs/shell/host.py:405-416`, `:440-448`). `fs.cli` returns it (`src/vfs/base.py:2303-2324`) and the handle's `cli` forwards to it (`src/vfs/session.py:435-438`). Run: `seq 1 20000` through a handle returned 108,894 characters of standard output; `str(run)` printed all of them, with no marker.
- **`output_bytes` ends a line; it does not cut a reply.** It is 16 MiB of both streams together (`crates/vfs-shell/src/machine/mod.rs:61-62`, `:77`). The chunk that passes it is refused and the line ends with a budget fault (`crates/vfs-shell/src/machine/io.rs:256-266`), status 137, and the host adds one sentence to standard error (`src/vfs/shell/host.py:437-439`). Run with the budget lowered to 100,000: the `Run` held 98,345 characters of standard output and the sentence.
- **A reply is cut only where it is drawn with a budget.** `Run.to_str(budget=N)` keeps the head of `stdout + stderr` and one marker line (`src/vfs/results/execution.py:155-163`). The budget of 32,768 characters is declared "for a caller that opts in" (`src/vfs/results/cut.py:29-30`). The served `cli` tool draws every reply at that budget (`src/vfs/mcp/budgets.py:97`, `src/vfs/mcp/reply.py:294`). Run: each long line was cut there to about 32,765 characters.
- **The cut hides standard error behind a long standard output.** The head is of the two streams joined, standard output first, and a line of standard error is shown only when all of standard output is (`src/vfs/results/execution.py:198-200`). Run: for `seq 1 9000; seq 1 9000 >&2`, for the line `output_bytes` ended, and for an `exec` whose tool printed "tool: 3 rows skipped" on standard error, the last line of standard error was in neither the text of `to_str(budget=32768)` nor the served reply.
- **The marker's hint.** It is "narrow the command or redirect it to a file" for `cli` and none for `exec` (`src/vfs/results/execution.py:30`, `:204`; `src/vfs/mcp/reply.py:279`, `:700-703`). Run: `[output truncated: 76241 characters removed, 13248 rows remaining; narrow the command or redirect it to a file]`, and for `exec`, `[output truncated: 110229 characters removed, 6889 rows remaining]`. Nothing says whether anything was kept.
- **Nothing is saved anywhere.** The served line tool states it, "with zero session handle and zero saved clipped-output file" (`src/vfs/mcp/line_tool.py:5-7`), and its description ends "Use head, tail or sed -n to narrow large output." (`line_tool.py:54-68`). Run: after every case, `ls /tmp` as the system answered `vfs.not_found`.
- **`exec` through a handle is `fs.exec` with the handle's authority** (`src/vfs/session.py:440-451`). Run: a tool's 142,893 characters came back whole in `run.stdout`. A storage's own stream fields reach the caller through `_OWN_FIELDS` (`src/vfs/results/execution.py:47`, `:299-304`). Neither `cli` nor `exec` takes a request key (`src/vfs/base.py:2303-2311`, `:2339-2348`).
- **A line sends no `exec`** (`src/vfs/shell/host.py`, searched), and is marked by `decisions.in_line` (`host.py:284`, `:292`).
- **A write of a long body costs what a short one does.** Run: a write by a named caller into a folder it holds, with `if_absent` and `parents`, was 19 statements on Postgres 16 and 23 on SQLite for 40,000 characters, 108,129, 1 MiB and 16 MiB alike; 22 and 26 or 27 for the first, which made `output/`; 19 and 23 for two entries in one call; 6 and 7 for a refused `vfs.exists`, which wrote nothing. The body is kept once, in `vfs_content`. On SQLite a statistics step ran beside some saves and added 4 to 15 statements.
- **`search` returns a file beneath `/tmp` today.** Run on both engines: a word in the saved files was returned to the system, to `ann`, and to `bob`, who holds `/` and nothing at the folder. Part 3's decision 16 closes this.

## The problem

The plan's ruling 8 keeps a session's folder so that "the rest of a long output must be somewhere it can read". Nothing puts it there. On `dev` a reply is either whole or cut and lost.

Whole is the case for a host that calls `fs.cli` or a handle in process: the agent's context is handed up to 16 MiB. The one measurement there is, in [the memo of 2026-12-05](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/research/2026-12-05-where-clipped-output-lives-and-what-a-temporary-directory-is.md), found that 4 to 8 shell calls in a thousand print past about 30,000 characters, with a mean of 108,129 characters, about 27,000 tokens, and a largest of 7,969,074. Cut and lost is the case over MCP and for any host that draws a reply with a budget: the agent learns that the output was cut, and the only way back to the rest is to run the command again, which a `grep -r` over 10,000,000 files does at the cost of the first run.

At the reference deployment that is at most 600 to 1,200 lines a day, each of which fills a context or is run twice. The cut also hides standard error behind a long standard output, so the line that says why a command failed is the first thing it removes.

## Decisions

### 1. Output is saved only by a call through a session, and only when the kernel cut its reply

**Decided 2026-12-05** (the source's ruling 1 and its choice 10, kept in force by the plan's "Rulings in force"): output a line prints beyond what its reply holds is saved as a normal file, only where output was cut, and a line with no session saves nothing. **Decided 2026-12-05** (the source's rulings 7 and 9, in force): a call over MCP uses no session, and the session of a call is chosen in code and never by the model.

- **A call through a session** is a `cli` or an `exec` whose authority carries a folder, `authority.session_folder` (part 3, decision 4). Only the kernel's `session` sets it, so only a handle's calls carry it. No argument of `cli` or `exec`, no variable of a line and no word of the model names it.
- **The kernel cuts and saves only at the outermost call.** A `cli` or an `exec` made while a line runs, which `decisions.current_context().via` shows, is part of that line's output and is neither cut nor saved by itself; the line's own reply is. `vfs.shell.run_line`, called directly, cuts and saves nothing.
- **A call with no session is not cut by the kernel.** Its reply holds everything, as today, and it is cut only where a caller draws it with a budget (decision 10).
- **A root storage that keeps no folders** gives a handle no folder (part 3, decision 5), so its calls are calls with no session here.

Reason: the rulings. A file is written only for a reply that was cut, and a reply through a session is cut by the kernel because only the kernel can write the file before the reply names it.

### 2. The reply of a call through a session holds at most 32,768 characters of its two streams, and a short stream is kept whole

```python
REPLY_CHARACTERS: Final = RENDER_CHARACTER_BUDGET   # 32,768, in vfs.results.execution
```

- **When nothing is cut.** When `len(stdout) + len(stderr)` is at most `REPLY_CHARACTERS`, the reply is returned as it is and nothing is written.
- **The shares.** Otherwise each stream is given a share. A stream of at most half the budget, 16,384 characters, is kept whole, and the other stream's share is the budget less it. When both are longer than half, each share is half.
- **A stream longer than its share is cut** to its share by decision 3. So a reply holds at most 32,768 characters of streams, markers included, and the facts after them, which no budget cuts (`src/vfs/results/execution.py:163-164`).
- **The same budget for `cli` and `exec`.** `exec`'s streams are a program's streams as a line's are.
- **No argument sets it.** A host that draws a reply with a smaller budget cuts it further, and the marker it draws names the saved files (decision 9).

Reason: 32,768 characters is the budget vfs already declares for an answer's text and the one the served tool draws at; it sits just above the measured threshold of about 30,000 characters, so the plan's figure of cut lines holds. The shares keep a short standard error whole beside a long standard output, which today's cut drops (run). A budget named in a call is additive and can be added when a host asks for one.

### 3. A cut stream keeps its first whole lines and ends with one marker line

- **The head** is the longest run of the stream's first lines that fits its share less its marker line, each line whole with its newline, cut by `cut_body` with the marker reserved at its widest, as `fit_output` cuts (`src/vfs/results/render.py:445-450`). A first line longer than the share by itself is left out whole, and the head is then empty.
- **The marker** is drawn by the function that draws today's, `[output truncated: N characters removed, R rows remaining; <hint>]` (`render.py:822-825`), with the hint of decision 9, and is the stream's last line, with its newline. N and R count what the head leaves out of that stream.
- **R is what `tail` reads.** The head is whole lines, so `tail -n R <path>` of the saved file prints exactly the rows the reply left out.
- **A stream of both cuts.** When both streams are cut, `stdout` ends with its marker and `stderr` with its own, and `str(run)` prints the head of standard output, its marker, the head of standard error, its marker, then the facts.

Reason: one cut rule with the renderer, so the counts in a marker mean what they mean today. The head alone is kept because the file holds the rest and the marker says how many rows to ask `tail` for; Claude Code previews the first 2 KB, and OpenHands keeps a head and a tail ([study 01](../2026-12-05-clipped-output-is-saved-as-a-normal-file-in-a-temporary-directory/research/studies/01-where-agent-tools-put-clipped-output.md)).

### 4. The kernel's `cli` and `exec` save after the call ends and before the reply is returned

```python
async def _with_saved_output(self, run: Run, who: Authority) -> Run: ...   # vfs.base, private
```

- **Where.** The kernel's `cli` calls it on the `Run` its body returns (`src/vfs/base.py:2323` today, part 5's private body once built). The kernel's `exec` calls it on the `Run` that `run_of` returns (`base.py:2395`), with `who = caller_for(authority, self._default_authority, op="exec")`. Each calls it only at the outermost call and only when `who.session_folder` is set. The handle forwards as today and changes nothing.
- **What it does.** (1) The cut of decisions 2 and 3 is worked out in memory, by `reply_cut(run, budget=REPLY_CHARACTERS)` in `vfs.results.execution`, a pure function. No cut ends it, and the `Run` is returned unchanged. (2) One stem is made (decision 6). (3) One `write` call saves every cut stream (decisions 5 and 8). (4) The reply is built by `with_cut(run, cuts, saved=..., refusal=...)` in `vfs.results.execution`: each cut stream is its head and its marker, and `saved` names the files written (decision 9).
- **Not against the line's budgets.** The line has ended when the save starts, so the save spends none of its deadline, its verb calls or its fuel.
- **A cancel** during the save is raised as a cancel. The write commits or it does not; a file it left is named by no reply, stands in the session's own folder and ends with it.
- **The synchronous face** calls the kernel through `_await`, so it saves as the asynchronous one does.

Reason: the source's decision 5, "names it only once the file can be read". The kernel holds both the whole streams and the authority, and is the last code the reply passes through before the caller.

### 5. Each cut stream is one file, so a call saves one file or two, in one `write` call

- A stream that was cut is saved; a stream that was not cut is not saved, even when the other stream was.
- When both streams are cut, both files are written by one `write` call of two entries, in one transaction of the root storage, so both stand or neither does.

Reason: a `Run` keeps the two streams apart, so a saved stream read back is exactly that stream, and `wc -l` or `grep -c` on it answers for it alone. One file of both would need a divider that a program can also print, and a `Run` keeps no order between the streams. Run: two entries in one call cost what one does on both engines.

### 6. A saved file is `<folder>/output/<stem>.stdout.txt` or `<stem>.stderr.txt`, and the stem is 26 random characters

```python
OUTPUT_DIRECTORY: Final = "output"                     # in vfs.session_folders, part 3's module
def new_output_stem() -> str: ...                        # 26 lower-case characters from 128 random bits
def output_path(folder: str, stem: str, stream: Literal["stdout", "stderr"]) -> str: ...
```

- **The directory** is `output`, directly beneath the folder: `/tmp/ann/thread-7/output/`. It is made by the first save with `parents=True`, and by any later save that finds it gone.
- **The stem** is made by `new_output_stem()`, written as `new_session_id` writes its 128 bits, with no prefix (`src/vfs/session_ids.py:74-83`). Both files of one call share it, so `k5v2...wa.stdout.txt` and `k5v2...wa.stderr.txt` pair.
- **The extension is `.txt`.** The file is text (decision 7), and every reader of an extension takes `.txt` as text.
- **The longest path.** The longest folder is 516 bytes (part 3, decision 2), so the longest saved path is 516 + 8 bytes of `/output/` + 26 + 11 bytes of `.stdout.txt`, 561 bytes of the 1,024 a path may hold (`src/vfs/paths.py:41`).
- **`output` is reserved by nothing.** A session may write, list, delete or replace anything in it, as anywhere in its folder (part 3, decision 9). A save never replaces a file (decision 8), and a save that finds `output` is no directory fails as decision 11 says.

Reason: the source's decision 5, "under `<temp_path>/output/`", which keeps the kernel's files apart from the agent's own. The source named the file by the call's id, and no call id exists on `dev`, so the stem is made with no read, no counter and no clock, and two processes cannot make the same one. Claude Code and Gemini CLI name their saved output `.txt` (study 01).

### 7. A saved file holds the whole stream as the reply's `Run` holds it

- **The body** is the stream's text as the `Run` holds it, UTF-8 with invalid bytes replaced (`src/vfs/shell/host.py:443-444`), written as `content`. The reply's head is a prefix of it, character for character.
- **Its size** is bounded by `output_bytes`: a line's two streams together hold at most 16 MiB and the budget's sentence (`crates/vfs-shell/src/machine/mod.rs:77`). An `exec` is bounded by what its storage returns.
- **A line `output_bytes` ended** is saved with what it printed before it ended, its sentence on standard error included.

Reason: a text body is what `cat`, `grep`, `sed -n` and `read` with a range read as text; a body of raw bytes would be held as bytes and would not be what `grep` reads on the scan side. The bytes that are not UTF-8 are already replaced in the reply, so the file and the reply agree everywhere. Run: a 1 MiB body was read back whole, and `grep` found a word on its last line.

### 8. The save is one ordinary `write` by the call's own authority, which only creates

```python
await self.write(entries, if_absent=True, parents=True, authority=who)
```

- **By the call's own authority,** the one whose folder it is, never the system. It holds `read_write` beneath its folder and nothing else beneath `/tmp` (part 3, decisions 6 and 7), so a save cannot land in another session's folder, and cannot make or remake the folder itself, which no caller but the kernel makes (part 3, decision 9).
- **`if_absent=True`.** A save never replaces a file that stands; a name that stands is refused `vfs.exists` and the save fails (decision 11). Run: refused in 6 statements on Postgres and 7 on SQLite, nothing written.
- **`parents=True`** makes `output` when it is missing. A `parents` write beneath a folder that was ended is refused, since the folder's own point is held at `read` alone (part 3, decisions 7 and 8).
- **No request key.** The save leaves no kept answer.
- **An ordinary verb call.** It passes the gate and the host's policies as any `write` does, so a host sees it as one write step and may refuse it. It is the kernel's `write`, not a call of the handle's guard (part 5, decision 14), so part 5 stamps nothing for it. It runs inside the call the handle forwarded, so whatever parts 6 and 9 bind around a forwarded call covers the save as it covers the line; this part reads and sets none of it.

Reason: the plan binds the save to the session's own right and to a normal file. One write path means one gate, one rule of rights and one record for every file in a folder, whoever made it. The source wrote "as the system"; ruling 9 removed the grant that made that necessary, and a write as the system would be a write no rule of the folder binds.

### 9. The words of the marker

| Case | The hint after "`[output truncated: N characters removed, R rows remaining; `" |
|---|---|
| a stream cut through a session and saved | `stdout is saved whole in <path>]`, or `stderr is saved whole in <path>]` |
| a stream cut through a session whose save failed (decision 11), `cli` | `stdout was not saved (<kind>): narrow the command or redirect it to a file]` |
| the same, `exec` | `stdout was not saved (<kind>)]` |
| a `cli` reply with no saved stream, cut where it is drawn | `nothing was saved: narrow the command or redirect it to a file]` |
| an `exec` reply with no saved stream, cut where it is drawn | `nothing was saved]` |
| a reply with saved streams, cut again where it is drawn | `stdout is saved whole in <path>]`, or `stdout is saved whole in <path>, and stderr in <path>]` |

- **The path is whole,** from `/`, and written as a line would need it: as it is when it holds only the characters a shell word keeps unquoted (ASCII letters and digits and `_@%+=:,./-`), and in single quotes, each `'` written `'"'"'`, when it holds any other. So an id that holds a space or a character above ASCII is pasted into a line as it is printed. `run.saved` holds the path unquoted.
- **The kind** is the error kind's value, such as `vfs.permission_denied`, and never the error's message.
- **The counts** are drawn as today, with no separator in the numbers.
- **`run_hint(run) -> str`** in `vfs.results.execution` gives the last three rows; `fit_run` (`execution.py:204`) and the served projection (`src/vfs/mcp/reply.py:279`) both take their hint from it, so a reply drawn in process and over MCP says the same.
- **`LINE_HINT`** keeps its name and takes the words of the fourth row. **`EXEC_HINT: Final = "nothing was saved"`** is added beside it.
- **A marker counts what its own cut left out.** A renderer that cuts a reply the kernel already cut counts against the reply it was handed, so its N and R are of that reply, and its hint names the files that hold the whole streams.

Reason: the source's decisions 5 and 6, that the marker names the whole path, or says nothing was saved and to narrow the command or redirect it. The first half of the marker is today's. The quoting is that of the shell the path is pasted into. Every tool that saves names the path in one fixed line (the memo, point 6).

### 10. A call with no session is told that nothing was saved, wherever its reply is cut

**Decided 2026-12-05** (the source's choice 10, in force): a line with no session saves nothing, and its marker says so.

- **In process.** `fs.cli` and `fs.exec` with no session return the whole reply, as today; nothing is cut, so nothing is told. `run.to_str(budget=...)` draws the marker of decision 9's fourth or fifth row.
- **Over MCP.** Every reply of the served `cli` tool and of a served `exec` that is cut draws the same marker. The `cli` tool's description ends "Output past the reply is cut and not saved: narrow it with head, tail or sed -n, or redirect it to a file." in place of "Use head, tail or sed -n to narrow large output." (`src/vfs/mcp/line_tool.py:66-67`). The module's docstring, "zero saved clipped-output file", stays true (`line_tool.py:5-7`).
- **A served call through a session,** once the served-request spec is built, is cut by the kernel first; the projection then cuts only what the reply's facts and status line leave no room for, and its marker names the saved files (decision 9, last row). That spec changes the description.

Reason: the ruling. The description is read before a line is written, so a model that knows its output is not kept redirects a long command to a file in its first line rather than its second.

### 11. A save that fails returns the cut reply, says so in its marker, and adds one warning

- **When a save fails** (a refusal of the write, an unavailable storage, `exists` for a stem that stands, or `output` that is no directory), the reply is cut as if it had been saved, each cut stream's marker takes the "not saved" hint of decision 9, `saved` is empty, and the `Run` gains one error of severity `warning`: the write's own kind, at the path of the first file it did not write, with the detail "the cut output of this call was not saved".
- **The call's `success`, `exit_code` and `statuses` do not change.** The line ran as written.
- **Nothing is retried,** and no other place is tried.

Reason: the source's decision 5, "a save that fails returns the clipped text with the reason", which opencode does (study 01). The reply's size must not depend on whether a write succeeded: the host sized its context for the budget. A warning is the channel a `Run` already uses for a thing vfs refused while the call itself ran (`src/vfs/results/execution.py:63-68`).

### 12. `Run.saved` names the saved files, and only the kernel sets it

```python
class SavedStream(BaseModel, frozen=True):      # vfs.results.execution, exported from vfs.results and vfs
    stream: Literal["stdout", "stderr"]
    path: str                                    # the whole path, unquoted
    characters_removed: int                      # N of the stream's marker
    rows_remaining: int                          # R of the stream's marker

class Run(Outcome):
    saved: tuple[SavedStream, ...] = ()
```

- **Empty** for every reply but one the kernel cut and saved; in the order standard output, standard error.
- **A storage cannot set it.** The kernel's `exec` sets `saved` to `()` on the `Run` that `run_of` returns, before `_with_saved_output`, and `"saved"` does not join `_OWN_FIELDS` (`src/vfs/results/execution.py:47`). So a mounted storage cannot name a path in the caller's folder as a file the kernel wrote.
- **`stdout` and `stderr`** keep their meaning for every call with no session. Their docstrings gain: through a session, when the stream passed its share of the reply, its head and one marker line, and the whole is the file `saved` names.
- **The payload** carries `saved` as a list of objects, and `from_payload` reads it back. The served projection rebuilds the `Run` it shows from its fitted streams (`src/vfs/mcp/reply.py:310-317`) and carries no `saved` until the served-request spec gives a served call a session.

Reason: code that reads a `Run` finds the path without reading the marker out of the text, where a printed line may read like one, which is the rule `fit_output` already states (`render.py:435-438`); and the renderer needs it to name the files when it cuts again.

### 13. A saved file lives as long as its session's folder

**Decided 2026-12-05** (the source's ruling 8, "how long a file there lives is decided later; for now they are normal files"), decided here.

- **No age of its own.** A saved file stands until its session deletes it or the session ends. A session ends by `fs.remove_session` or by its lifetime, one year after its last use by default (part 2, decision 10, by the plan's ruling 5), and its folder ends with it (the plan's ruling 12, part 3).
- **A file the session deleted** stands in the trash until the trash's retention or the end of the folder, whichever is first (part 3: a folder's purge takes what the session deleted itself).

Reason: a saved file is named in a reply the host keeps in its transcript, and a file that went while its session lives breaks that reply. vfs runs nothing between calls, so an age of its own would need a pass of its own. The prior art's clocks (7 days in opencode, 30 in Claude Code, the thread or the container elsewhere, by the memo) are the lifetime of the conversation's record, which here is the session's. A shorter age can be added; a removed file cannot be had back.

### 14. The blocks a tool call returns are saved by the same rule, as the streams of `exec`'s `Run`

**Decided 2026-12-06** (the `exec` spec's ruling 14): the blocks a tool call returns follow the rule for a line's clipped output.

- A tool call is an `exec`, and its answer reaches the caller as a `Run` (`src/vfs/base.py:2395`). What its storage puts in that `Run`'s streams is cut and saved by decisions 2 to 12, with no rule of its own.
- No block is saved as a file of its own kind. How a block that is no text reaches a `Run`, as a line of a stream or not at all, is the spec of the MCP directory's, which is not built.

Reason: the ruling asks for one rule and no second place. A `Run` is the one shape every program's answer takes here, and the save reads nothing else.

### 15. What a saved file could leak, to whom, and the test that shows it cannot

| Who | Could reach a saved file by | Why it cannot | The test |
|---|---|---|---|
| another session of the same people | `read`, `cat`, `grep -r /`, `glob`, `ls`, `tree`, `stat`, `copy` of the path its reply never named | its handle carries another folder, and every stored right stops at `/tmp` (part 3, decisions 6 and 7) | `tests/base/test_saved_output_leak.py::test_no_other_session_of_the_same_people_reaches_a_saved_file` |
| a call with no session, the anonymous caller, a call over MCP | the same, and the served `cli` tool | it holds nothing beneath `/tmp` (part 3, decision 7) | `::test_no_call_with_no_session_reaches_a_saved_file` |
| a search, by any caller, the system included | `search` of a word in the file | nothing beneath `/tmp` is nominated or indexed (part 3, decision 16; today it is, run) | `::test_no_search_returns_a_saved_file_before_or_after_an_index_pass` |
| a listing from above | `ls /tmp/<owner>`, `tree /`, `glob /tmp/**` by another session | a listing shows only the caller's own folder (part 3, decision 8) | `::test_no_listing_of_another_session_names_a_saved_file` |
| the trash | `read`, `ls` or `restore` of the trash path of a saved file the session deleted | a trash path is judged at the path it addresses (part 3, decision 8), and the purge of a folder takes its deleted rows | `::test_a_deleted_saved_file_is_reached_only_through_its_session_and_ends_with_it` |
| a keyed resend | a keyed `copy` or `move` of a saved file sent again through another session | the save sends no key and leaves no kept answer, and a kept answer is owned by its session (part 3, decision 18) | `::test_a_save_leaves_no_kept_answer_and_a_keyed_copy_is_not_answered_to_another_session` |
| a session made again under a removed name | the path a reply of the removed session named | the folder is ended before the name is freed (part 2, decision 14), and the stem cannot be guessed | `::test_a_session_made_again_under_a_removed_name_finds_no_saved_file_of_the_old` |
| a line of the same session | a `TMPDIR` or a `cd` it set, to send the save elsewhere | the save's path is read from the authority's folder and never from the line | `tests/base/test_saved_output.py::test_a_line_cannot_choose_where_its_output_is_saved` |
| a mounted storage | a `saved` it put in its `exec` answer | the kernel clears it (decision 12) | `::test_a_storages_exec_answer_cannot_claim_a_saved_file` |

Accepted by design, each named:

- **The marker shows the folder's path,** so the owner's segment (a principal's id, such as an email, or `audience:` and a number) and the session's id, to the reader of the session's own reply.
- **A member added to an audience** reads every saved file of that audience's sessions, output from before it joined included. **Decided 2026-12-12** (the plan's ruling 20). `::test_a_member_added_to_an_audience_reads_its_saved_files_and_other_people_do_not`.
- **A handle kept across a removal and a remaking** of its name saves into the new folder, of the same owner (part 2, decision 8).
- **The host's own policies** see the write and its body. They are no caller.
- **No quota.** A session may save 16 MiB a line, as it may write the same with `>`; no cap is designed (`AGENTS.md`, "Never design toward a hard scale cap").

Reason: ruling 9, "temporary data must not pass from one conversation to another", applied to the one file this part writes, with a test for each way a file is found.

### 16. Where the code lives

| File | What it gains |
|---|---|
| `src/vfs/results/execution.py` | `REPLY_CHARACTERS`, `EXEC_HINT`, the new words of `LINE_HINT`, `SavedStream`, `Run.saved`, `StreamCut`, `reply_cut`, `with_cut`, `run_hint`; `fit_run` takes its hint from `run_hint` |
| `src/vfs/results/render.py` | `_marker` is used by `with_cut`, so it is named for that use and stays private to the package's results |
| `src/vfs/session_folders.py`, part 3's new module | `OUTPUT_DIRECTORY`, `new_output_stem`, `output_path`, and the quoting of a path for a marker |
| `src/vfs/base.py` | `_with_saved_output`, called by `cli` and `exec`; `exec` clears a storage's `saved` |
| `src/vfs/mcp/reply.py` | the hint of `_project_run` and `_refit_run_streams` from `run_hint` |
| `src/vfs/mcp/line_tool.py` | the last sentence of `CLI_DESCRIPTION` |
| `src/vfs/results/__init__.py`, `src/vfs/__init__.py` | `SavedStream` exported |

`vfs.session_folders` gains only the standard library's `secrets`, `base64` and `shlex`. No statement of this part is in `vfs.base` beyond the one call of `write`, and no error kind is added.

## Cost

Agent verb calls are about 150,000 a day, file writes about 1,050,000 a day, index visits about 11,000,000 a day, and sessions about 1,280,000 standing at a year (`AGENTS.md`, the reference deployment; part 2, "Cost").

- **The plan's figure, checked.** The memo measured 4 to 8 shell calls in a thousand past about 30,000 characters, and applied that share to all 150,000 verb calls: 600 to 1,200 a day. It is a ceiling, since only a share of the calls are lines or `exec`, and since the budget here, 32,768 characters, is a little above the measured threshold. A cut call saves one file, or two when both streams pass their shares; standard error past 16,384 characters is rare, so the files are about one a cut call and at most 2,400 a day.
- **Per verb call, 150,000 a day: no statement.** A `cli` or `exec` through a session adds two lengths and one comparison in memory. A call with no session adds nothing.
- **Per cut call, at most 1,200 a day:** one `write` of one or two entries, 19 statements on Postgres and 23 on SQLite, 22 and 26 to 27 for a session's first save (run): about 23,000 statements a day at the ceiling, whatever the body's size (run, 40,000 characters to 16 MiB). Bytes: 65 to 130 MB a day at the measured mean; one call at most 16 MiB.
- **Per file write:** at most 1,200 more writes a day beside 1,050,000, about 0.1%.
- **Per index visit:** the next partial pass stamps each saved file as a body the index does not take (part 3, decision 16): at most 2,400 visits a day of 11,000,000. The rebuild visits none. **Per batch:** none; a batch is never cut.
- **Rows and bytes standing.** A saved file lives as long as its session (decision 13), at least a year, so at the ceiling about 438,000 files stand, and at most as many `output` directories: about 9% more rows than the 10,000,000 files, nearer 4% at the low end, and 24 to 47 GB of bodies, about 1% of the deployment's 3 to 7 TB.
- **Per corpus.** A folder's files go with it in part 3's slices of 1,000 rows (part 3, decision 14).
- **Per lock.** On Postgres a save inserts rows under names no other caller writes and bumps its parent directory's row, which only another save of the same session into the same directory waits on, for one commit; a read never waits. On SQLite a save waits for the file's one writer, as any write does, so a cut line that only read waits, on SQLite alone, behind a batch's commit; reads beside it do not wait. That is the price of naming a file only once it can be read, paid by at most 8 lines in a thousand.
- **Memory.** The `Run` already holds both streams, up to 16 MiB; the cut adds heads of at most 32,768 characters.

## Left as it is

- **`output_bytes`** and what a line does past it: it ends the line at 16 MiB, and what it printed before is saved.
- **A call with no session from Python** returns its whole output. Cutting it would change the reply of every pipeline that reads a line's output in code.
- **The served projection's budgets** and its structured payload, which carries no `saved` until a served call has a session.
- **`vfs.shell.run_line`** called directly, which no session reaches.
- **What a session's folder is, who reaches it, and how it ends:** part 3. **Which calls leave a stamp:** part 5. **Whether a save is recorded as a change of the session's turn and put back by a rewind:** parts 9 and 10.
- **The trash's retention** of a saved file a session deleted.
- **`RENDER_CHARACTER_BUDGET`** keeps its value, and `to_str` without a budget keeps cutting nothing.
- **The marker of a listing and of `versions`**, which have hints of their own (`src/vfs/results/versions.py:308`).

## Tests

Each is written before the code and seen failing. The kernel's tests run on SQLite and, where `VFS_TEST_POSTGRES_URL` is set, on Postgres; a node named "Postgres leg" runs there alone. No test reads a clock: characters, rows, files, writes and statements are counted.

- `tests/results/test_execution.py::test_a_run_within_the_reply_is_not_cut`, `::test_a_stream_of_at_most_half_the_reply_is_kept_whole_and_the_other_takes_the_rest`, `::test_two_long_streams_are_each_cut_to_half_the_reply`, `::test_a_cut_stream_keeps_whole_lines_and_ends_with_its_marker`, `::test_the_rows_a_marker_counts_are_the_rows_tail_reads_from_the_whole_stream`, `::test_each_marker_reads_as_decided` (decision 9's six rows, word for word), `::test_a_path_a_shell_word_keeps_is_printed_bare_and_any_other_is_single_quoted`, `::test_a_run_with_saved_streams_cut_again_names_every_saved_path`, `::test_saved_round_trips_through_the_payload`.
- `tests/test_session_folders.py::test_a_thousand_output_stems_are_a_thousand_different_and_each_twenty_six_characters`, `::test_the_longest_output_path_is_561_bytes_and_lawful`.
- `tests/base/test_saved_output.py::test_a_line_through_a_session_past_the_reply_saves_the_stream_whole_in_one_write`: one `write` counted, the file equal to the whole stream, the reply within `REPLY_CHARACTERS`, `saved` naming the marker's path.
- `::test_both_streams_past_their_shares_are_saved_in_one_write_as_two_files`, `::test_a_line_within_the_reply_writes_nothing`, `::test_a_pipeline_and_a_line_ended_by_output_bytes_save_what_they_printed`, `::test_a_line_with_no_session_is_returned_whole_and_writes_nothing`, `::test_exec_through_a_session_saves_its_cut_streams`, `::test_exec_with_no_session_is_returned_whole`, `::test_a_call_made_inside_a_line_is_neither_cut_nor_saved`.
- `::test_a_save_that_fails_returns_the_cut_reply_with_one_warning_and_the_call_keeps_its_status`, driven by a line that makes `$TMPDIR/output` a file, and by a policy that refuses writes beneath `/tmp`.
- `::test_a_save_never_replaces_a_file_that_stands`, with the stem fixed by a seam; `::test_a_line_cannot_choose_where_its_output_is_saved`, by a line that sets `TMPDIR=/tmp/bob/x`; `::test_a_storages_exec_answer_cannot_claim_a_saved_file`.
- `::test_the_save_is_one_write_step_a_policy_sees`, `::test_a_save_after_the_sessions_folder_was_ended_makes_nothing_and_says_so`, `::test_a_root_that_keeps_no_folders_cuts_and_saves_nothing`, and, marked `slow`, `::test_a_line_that_prints_sixteen_mib_is_saved_in_the_statements_of_one_write`.
- `tests/base/test_saved_output_leak.py`: the nodes of decision 15. Each saves a body with a secret word through a session's long line, asks as its case says, and counts the answers that hold the word, the stem or the path: zero. Postgres leg: the same nodes.
- Postgres leg: `tests/base/test_saved_output.py::test_a_read_and_a_search_return_while_a_save_is_open`, by the system, a named caller and the anonymous caller, the save held open by a seam and seen in `pg_locks`.
- `tests/mcp/test_reply.py::test_a_cut_cli_reply_says_nothing_was_saved`, `::test_a_cut_exec_reply_says_nothing_was_saved`; `tests/mcp/test_line_tool.py::test_the_cli_description_says_output_past_the_reply_is_not_saved`.
- `tests/test_sync.py::test_the_synchronous_face_saves_as_the_asynchronous_one`; `tests/test_package.py`: `SavedStream` exported.
- The tests that pin today's marker words are updated: `tests/shell/test_host.py:1445`, and the pins in `tests/results/test_execution.py`, `tests/results/test_render.py` and `tests/mcp/test_reply.py`.

## Scope

In: the files of decision 16, the tests above, and the pages below.

Out:

- The folder, its right, its making and its ending, `TMPDIR`, and the index rule beneath `/tmp`: part 3.
- A served call with a session, and the description of a served `cli` tool that has one: [the served-request spec](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md).
- How a block that is no text becomes part of a `Run`: the MCP directory's spec.
- A reply budget a host or a call sets, a quota of saved output, and an age for a saved file shorter than its session's: none is made; each is additive.
- A save of output a line printed before a deadline or a cancel ended it, beyond what the `Run` holds: the `Run` holds what was printed, and that is saved.
- The shell's crate: `output_bytes` and the machine are unchanged.

## What the docs must say

- **[The Shell](../../documentation/reference/shell.md),** "The Result": a line through a session returns at most 32,768 characters of its streams; a stream past its share keeps its head and one marker line that names the file holding its whole; the row `saved` in the table; a line with no session returns everything and saves nothing. "Budgets": `output_bytes` bounds a saved file too.
- **[Results](../../documentation/reference/python-api/results.md):** the sentence at its line 318 takes the new hint, "nothing was saved: narrow the command or redirect it to a file", and `exec`'s, "nothing was saved"; `SavedStream` is shown beside `Run`, so the exported name is on a page.
- **[The planned API page](../../documentation/reference/planned-api/sessions-and-turns.md),** "The Shell": what is cut, where the file is, its name, that it lives as long as the session and that only the session reaches it; the "designed and not yet built" notice comes off the section when this part lands.
- **[Keep a Session for Each Conversation](../../documentation/how-to/keep-a-session-for-each-conversation.md):** one example of a long line through a session and the read of its saved file.
- **Docstrings:** `Run` and its streams, `Run.saved`, `SavedStream`, `Run.to_str`, `fit_run`, `LINE_HINT`, `EXEC_HINT`, `REPLY_CHARACTERS`; `cli` and `exec` on the file system and the handle, both faces.

## Earlier decisions this reverses

- **The source's decision 5, in two places:** the file named by the call's id, and written as the system. Decisions 6 and 8: a random stem, and the call's own authority.
- **The source's decision 9, in part:** a file there "is indexed with the storage it lies in". The plan's ruling 10, carried by part 3's decision 16. Its other half, versioned and trashed as any file, stands.
- **The source's ruling 8 and its choice 3:** the lifetime, the extension and one file or two, which it left open. Decisions 13, 6 and 5.
- **The `exec` spec's ruling 14, in its path:** `/tmp/<session id>/output/` is `/tmp/<owner's segment>/<id>/output/`, by the plan's ruling 14 and part 3's decision 1.
- **The words of today's marker** (`src/vfs/results/execution.py:30`, `:204`; `documentation/reference/python-api/results.md:318`): "narrow the command or redirect it to a file" for `cli` and no hint for `exec`. Decision 9.
- **`RENDER_CHARACTER_BUDGET` as a budget only "for a caller that opts in"** (`src/vfs/results/cut.py:29-30`): the kernel now cuts a call through a session to it. Decision 2.

## Not checked

- Nothing of `src/` was changed. The shares, the markers, the stem, `saved` and the save were not prototyped; the save was stood in for by a `write` of the same shape, by a caller granted the folder in place of part 3's right.
- Postgres 16 alone was run, of the versions 15 to 19 the deployment names.
- The share of cut lines for vfs's own callers; the 4 to 8 in a thousand is one harness on one machine.
- How long a 16 MiB save holds SQLite's writer, and its peak memory.
- Whether two saves of one session at once wait on each other or retry at `output`'s row, on either engine.
- That a host's policy sees the save as one write step was read from the gate, not run.
- The quoting of decision 9 over hostile owner segments and ids.
- Whether a test or a page pins the served output schema, which `Run.saved` changes.
- Parts 5, 6 and 9 were read only where cited; part 3 was read as it stood on 2026-12-13, and nothing here rests on its decisions 12 to 15.

## One line

A `cli` or an `exec` through a session returns at most 32,768 characters of its streams, keeps a short stream whole, cuts a long one to its first whole lines and one marker that names its whole path, and saves that stream whole, before it returns, as `output/<26 random characters>.stdout.txt` or `.stderr.txt` in the session's own folder by one ordinary `write` of the session's own right, where it lives as long as the session and no one else reaches it; a call with no session saves nothing and says so wherever it is cut.
