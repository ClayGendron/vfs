# Spec review: a wrong argument or keyword is refused and an answer prints what was asked

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. Read: [part 5](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md) whole, as an uncommitted draft over `0b0dbfda` (SHA-256 beginning `fae4b075e0bb`); [the plan](../plan.md) whole; the line of [part 4](../part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md) it quotes; the lines of the sibling parts that name part 5; the bullets and numbered lines of the keywords, sequences and bytes drafts it was converted from; its three saved probe outputs and the diff of the change that was tried; and the tree. Six questions came with it, with no answer and no expected verdict. Probes run, on in-memory SQLite alone, on the checkout and on a scratch copy with the saved diff applied (its missing module written from decision 8): a batch of ten rendered 1 MiB PDFs read as the MCP tool reads them; a ranged read with no `columns` over a sound and a damaged bytes file, with and without a `body_slice`; how often a caller's sequence is read; what a storage is handed for `edge_types`; the guard on unreadable bodies at 300 paths; every model of `vfs.__all__`; and one call of about twenty verbs, to find a construction the rule breaks. The first of the saved probes was run again on the checkout and on the copy and printed the saved output, but for one line of `cli` that met its deadline on the loaded machine, which says nothing about the product. The other two were read and not run again. The whole suite, `ty`, Postgres and the docs build were not run. The time box was 45 minutes; every step was reached inside it.

Labels: EXECUTED means a command was run for this review; READ means the cited file was read; INFERRED means reasoning.

## Questions put to the review, answered first

1. **Decision 19: no.** A PDF whose text is what the reply prints is now charged for bytes the reply never holds. Ten rendered 1 MiB PDFs in one batch answer ten rows today and three with the change; 3,145,755 bytes are loaded and none is sent (EXECUTED). This is H1.
2. **Decision 14: yes, `read_rows` is the one place that needs the change.** The trash view goes through it (READ, `src/vfs/storage/backends/database/point_reads.py:85`, by the address of each target). A read of a version and a read of an `/mcp` resource return `data` already (READ, `version_reads.py:689`, `directory.py:600`). Tool leaves, manuals and `/dev/null` hold text. A mount of another kind of storage is held by the contract of decision 21 alone, which is right.
3. **Decision 9: yes, the four doors are all of them.** The spec read the eight `**` constructions; this review also read the calls of `model_validate` under `src/` whose argument is no literal. Each of them builds from fields vfs names itself, the rows of `vfs_grants` and `vfs_memberships` among them, and every key is a field of its model (READ, `rights.py:1774`, `:1870`, `:2569`, `history.py:247`, `tool_edges.py:346`, `manual_search.py:276`, `views.py:348`). About twenty verbs, a copy across a mount and a grant given twice among them, ran in the copy with no refusal (EXECUTED).
4. **Decision 18: enough for the mask, not for the verdict or the byte budget.** `read_through` drops the bytes after the storage has loaded, hashed and charged them. A sound rendering of a damaged file is then refused where it is served today, and a batch over MCP ends early. This is M1. The edit in `read_rows` is right, and it is reached only by a caller of the storage itself: through the kernel, a profile with no `body_slice` takes `read_through` (READ, `src/vfs/storage/backends/database/drivers.py:406`).
5. **Decision 10: acceptable.** It is a plain break before the freeze, it raises where the mistake is made, and both ways left work: `from_payload` keeps the extra and the exact type a kept answer needs (READ, `replays.py:225`).
6. **Decision 6: two places still read the caller's object twice**, and one verb is a trap. A session's `edit` reads `paths` twice (EXECUTED: two iterations through a session, one on the file system), and its `delete` has the same shape (READ, `src/vfs/session_guard.py:390`, `:423`). A tool context's `_join_path_seq` walks an all-absolute sequence and hands on the original (READ, `src/vfs/tool_context.py:2269`). These are L1. `traverse` is L2. The log wrapper reads the caller's object after the call, for a count and a sample; nothing acts on it.

## Decisions, one line each

- 1, a table for `cli`: holds; the plan rules it.
- 2, the check first: holds (READ, both bodies; EXECUTED in the saved output).
- 3, `cwd=None`: holds; each face keeps what its signature says.
- 4, `limits` and `env`: holds.
- 5, a `bytearray`: holds; loosening later breaks no one.
- 6, one tuple before the gate: holds; L1 and L2 for where.
- 7, annotations and three neighbours: holds.
- 8, one rule that names the key: holds. The 30 models are the 31 of `vfs.__all__` less `ResultError`, and `parent_dir` is the one computed field (EXECUTED).
- 9, four doors: holds (question 3).
- 10, a storage's own field: holds (question 5).
- 11, a generator's error passes: holds.
- 12, what stays open: holds.
- 13, `path:count`: holds; the plan rules it. L5 for a docstring it makes false.
- 14, the choice in `read_rows`: holds (question 2).
- 15, the mask of a text file: holds.
- 16, the notes: holds.
- 17, the bytes are hashed: holds for a whole read; M1 for a ranged one.
- 18, a range cuts the text: does not hold in `read_through` (M1).
- 19, the wire: does not hold (H1).
- 20, the printed form: holds.
- 21, the storage contract: holds.

## Acceptance criteria, countable as written

- Tests 1 to 5 and 7 to 10: countable; each names a kind, a message, a statement count or an annotation.
- Test 6: countable, and it names no verb (L2).
- Tests 11 to 15: countable. The list read from `vfs.__all__` makes a later model join.
- Test 16: the count of 25 holds: 30 lines less the five it names (EXECUTED, the saved list counted against its own exceptions).
- Tests 17 to 19: countable.
- Tests 20, 21 and 23: countable.
- Test 22: countable; it lacks the damaged file and the budget (M1).
- Test 24: its batch of 300 does not pass the guard it is meant to pass (L3).
- Test 25: counts statements for 1 and 10,000 files; good.
- Tests 26 and 27: the first and the third part of 27 fall with H1.
- None names a clock. Those said to pass today are named, and the rest would fail before the code.

## The diagram and the scope

- The diagram: none, and the template for a spec under `agents/` asks for none. A note.
- The scope: one pull request, though a wide one. The five changes share `params.py`, `base.py` and the results package, and the plan rules them one part.
- Depends on: part 4, specified and not built, landing first. The sentence quoted from it is there, as part of its decision 3 (READ). Parts 2, 3, 6 and 7 follow; part 2 relies on the refusal of `entry_id` as decision 8 gives it (READ).

## Scale and the production posture

- The tuple: per verb call, one pass over the argument. Bounded by the argument.
- The keyword check: per model built in code, a comparison of keys. No statement.
- The default read in statements: none added, on both engines, at 1 and 10,000 files; the chunking is `membership_budget` (READ, the saved output).
- The default read in bytes, over MCP: bytes loaded and thrown away, per verb call (H1).
- The default read in bytes, in process: a batch of 10,000 bytes files holds every body at once. The page does not multiply it (L4).
- The guard: the arithmetic of 127 and 255 is right; what is counted is misnamed (L3).
- Locks: none taken or held longer.

## Constitution and AGENTS.md checks

- Primitives: the spec works on Entry and on the rows and answers that report one. No sixth is added.
- `AGENTS.md`: no numpy, no scale cap, no pure-Python hot path, imports at the top, counts and never clocks. "A read must cost in proportion to what it returns" is broken by decision 19 (H1).
- No comment or docstring is told to name a spec.

## Premortem

- An agent that reads a folder of PDFs in one call gets a third of them after the upgrade, with a warning about bytes it never saw. This is H1.
- A third-party storage that cuts no range starts to refuse ranges of a rendering it served. This is M1.
- A keyword passed through `**fields` raises in production where no test built it. The sites under `src/` were read and run (question 3), and the build runs the suite. Clean.

## Findings, most severe first

1. **H1. A default read over MCP loads bytes it does not send, and answers fewer files than today** ([Decision 19](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#19-over-mcp-the-bytes-follow-the-rules-they-follow-when-they-are-named), and the first entry of Choices to confirm).
   - The defect: only an image or a sound within the media budget reaches a reply. For every other bytes file the body is fetched, hashed, charged to the batch's 4 MiB and dropped. Ten rendered 1 MiB PDFs answer ten rows with their text today, and three with the change (EXECUTED). One such file read alone has no bound at all, by the page's own Cost section.
   - Consequence if built: the commonest document batch loses answers, and every read of a PDF, an office file or a video moves its whole body into the server for nothing. `test_ranged_batch_read_and_column_specific_sizing_under_wire_read_bytes` says in its docstring that unrequested bodies never cause a false truncation, and the change turns that round. The side taken is not the reversible one: an image shown by default can be added after the freeze, and cannot be taken away. "One line in the MCP tool" is not so either, since naming columns there would take the image from a read of an `/mcp` resource, which shows it today (READ, `src/vfs/mcp_servers/directory.py:602`).
   - Fix text, in place of decision 19: "Over MCP a `read` with no `columns` keeps the columns it has today. `VerbCeilings` (`src/vfs/deadline.py`) gains `default_data: bool = True`, which says whether a read that names no column fetches the bytes too. `verb_ceilings` takes it, and a nested block may only turn it off. `wire_ceilings()` in `src/vfs/mcp/verb_tool.py` turns it off, and `read_rows` adds `data` only where it is true. A tool's own calls run under `no_reply_ceilings`, so they read as any caller in process does. A read of a version and of an `/mcp` resource does not pass through `read_rows` and does not change. A caller over MCP that wants an image names `columns`, as today. Reason: a reply holds no byte of any other file, so loading them costs the call and tells the caller nothing, and showing an image by default can be added later."
   - What follows: the entry under Choices to confirm takes this side, and names the image as what is given up; Scope gains `src/vfs/deadline.py` and `src/vfs/mcp/verb_tool.py`; the 4 MiB sentence of "The bound" goes; the third test of 27 stands unchanged; test 26 becomes `tests/mcp/test_tools.py::test_a_batch_of_rendered_documents_reads_whole_and_loads_no_bytes`, which counts the rows and spies that no statement of the call joins `vfs_blobs`, with a second case that naming `data` still shows an image.
2. **M1. Where a storage cuts nothing, a ranged read with no `columns` loads, hashes and charges the bytes before dropping them** ([Decision 18](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#18-a-ranged-read-with-no-columns-still-cuts-the-text)).
   - The defect: `read_through` sends the storage a whole read with no `columns` and drops `data` from what comes back. On a profile with no `body_slice`, a range of a rendering whose bytes are damaged is served today and refused as `vfs.unavailable.integrity` with the change; nine rendered 1 MiB PDFs ranged over MCP answer nine rows today and three with it (both EXECUTED). An engine cut answers as before in both cases. "That stays" and "what a program is handed does not change" are then false for such a storage, because a program's read has a ceiling of its own (READ, `src/vfs/programs/door.py:560`).
   - Closes with: the storage is asked by name, and a test for each case. Fix text, for the second bullet: "`read_through`, for a storage that cuts nothing itself, asks for its columns by name when `columns` is `None`: every field of `EntryRow` but `data`, `populated`, `can_read`, `can_write` and the three range fields, held as one constant in `src/vfs/storage/slicing.py` and worked out from `EntryRow.model_fields`, so a field added later joins it. The bytes are then never loaded, hashed or charged." On the checkout a ranged read that names those columns gives the same rows, masks and errors as one that names none, for a text file and a bytes file (EXECUTED).
   - Test 22 gains: "On a profile with no `body_slice`, through the kernel, a range of the rendering of a file whose bytes are damaged is served with `range_verified` false, and a batch under a read ceiling that its renderings fit is not cut."
3. **L1. A session's guard and a tool context read the caller's sequence before the verb does** ([Decision 6](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#6-any-sequence-of-strings-is-taken-and-is-made-a-tuple-once-before-the-gate-judges-it)). The guard takes the vids it holds from one reading and the file system changes the files of another. Fix text, after the table: "The session guard's `edit` and `delete` read `paths` through `as_tuple` as their first statement, since the guard looks up what the session holds for the same paths the verb then changes. `_join_path_seq` in `src/vfs/tool_context.py` does the same before it looks for a relative path, and returns the tuple."
4. **L2. In `traverse` the place named is too late** (the same decision). `edge_types` and `edge_types_not` go into `kwargs`, which is built before `call` and is what the storage is sent (READ, `src/vfs/base.py:3556`). Read "directly before it builds the `call` mapping", the storage is handed the `deque`; the tried change does this (EXECUTED). Fix text: "In `traverse` this comes before `kwargs` is built, since `kwargs` is what the storage is handed." And test 6: "over every argument of the table above, on the file system, and for `edit` and `delete` on a session".
5. **L3. The leak test's batch does not pass the guard, and the Cost section misnames what is counted** ([Tests](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#tests) 24, and Cost). The guard spends a bind for each path the caller's grants cover, not for each that needs judging: 300 paths that are all unreadable cost four binds and keep it on, and 150 readable with 150 unreadable turn it off (EXECUTED). Fix text, for Cost: "With two tables it stops when the caller's grants cover more than about 127 of the batch's paths and not all of them, where it stopped at about 255." For test 24: "alone, and in a batch of 150 files the caller may read beside 150 it may not, which turns the guard off".
6. **L4. The memory of a 10,000-file batch in process is not multiplied** ([Cost](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#cost)). Fix text, in place of the last sentence of "The bound": "In process nothing bounds a batch, as nothing does for text, and the sum is larger: 10,000 bytes files at 0.3 to 0.7 MB are 3 to 7 GB held at once, where their renderings alone were held before. A pipeline that wants the text names `columns`, or reads in smaller batches, and the docstring of `read` says so: 'A batch holds every body it returns in memory; name ``columns`` to leave the bytes out.'"
7. **L5. A docstring is left false** ([What the docs must say](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#what-the-docs-must-say)). `_render_grep` says that the `files` and `count` modes "render the same way". Fix text: "The docstring of `_render_grep` says that a hit of the mode `files` prints its path, and one of the mode `count` prints `path:count`."

## Checked and found clean

- Every citation of the tree that was opened holds: `params.py:477` and `:483`, `call_log.py:923`, `base.py:2106`, `:3702`, `:3733`, `:4024`, `:4045`, `:4146`, `envelope.py:193`, `:407`, `:445`, `:1150`, `render.py:1006` and `:1303`, `execution.py:549`, `replays.py:692`, `reads.py:158` and `:1257`, `slicing.py:103` and `:155`, `transport.py:370` and `:398`, `session_records.py:420` (READ).
- The tests named as changed or standing exist under the names given (EXECUTED, a search).
- An entry's own dump validates back from a mapping and from JSON, an edge's and an answer's do too, and a part inside a payload stays lenient (EXECUTED in the copy).
- No contradiction with the plan's rulings on `cli`, keywords, sequences or the count was found. H1's fix departs from no ruling: the plan rules that `read` returns the bytes and says nothing of the wire's default but its cost row, whose bound does not hold for one file.
- A guess a builder would make, beside the findings: none found.
- A note: a default read marks a session's stamps by the row's vid and not by its body, so what a session holds does not change (READ, `src/vfs/session_guard.py:724`).

## Disposition

2026-12-25, after round 1.

**H1**: taken in decision 19, Cost, Tests 26, 28 and 29, Scope, the docs and Choices to confirm: over MCP a read with no `columns` keeps today's columns, by `default_data` on `VerbCeilings`, which `wire_ceilings()` turns off. One departure: the switch is read in `read_through` and not in `read_rows`, so that a storage of another kind is spared the load as well, and it asks for the columns by the constant of M1. One correction: a read of a version shows no image over MCP today, because its row names no media type (EXECUTED, `probes/part-5/what_a_read_over_mcp_loads_output.md`). `test_ranged_batch_read_and_column_specific_sizing_under_wire_read_bytes` stands unchanged, seen passing in the copy, and leaves test 27.

**M1**: taken in decision 18 and Test 22 as the fix text has it, the constant being `TEXT_COLUMNS` in `src/vfs/storage/slicing.py`: the bytes are never loaded, hashed or charged. EXECUTED through the kernel with no `body_slice`: a damaged document's rendering is served, and ten documents under a ceiling answer ten rows. The storage contract of decision 21 gains a sentence on a range with no `columns`.

**L1**: taken in decision 6 as written, with Test 6 over a session and a tool context. EXECUTED: one walk each.

**L2**: taken in decision 6 as written, and in Test 6. EXECUTED: the storage is handed a tuple.

**L3**: taken in Cost and Test 24 as written. EXECUTED again: 150 readable beside 150 unreadable lose the guard with two body tables, and keep it with one.

**L4**: taken in Cost and in the docstring of `read` as written. The sentence on MCP says that a default read loads no bytes body, which follows H1.

**L5**: taken in What the docs must say as written.

## Round 2

Dated 2026-12-25, the last round. The amended text (SHA-256 beginning `55c8cff34eff`) was read whole from the working tree against round 1 and its Disposition, with the second diff and the fourth probe's output. Three things were run. The fourth probe ran again on the scratch copy with both diffs applied, and printed the saved output line for line. A throwaway probe on the checkout compared a read that names the fourteen `TEXT_COLUMNS` with one that names nothing: 252 pairs each on SQLite, on SQLite with no `body_slice` and on Postgres 16, over text, bytes, empty, missing and deleted files, directories and `/dev/null`, for three callers, both settings of `verify`, whole and ranged. None differed in rows, masks or errors. Six shell lines ran under the wire's ceilings in the copy, `cat` of an image into a pipe and `cp` of one among them, and still had their bytes. The whole suite, `ty` and the docs build were not run. The labels are those of the first paragraph.

- **H1: closed.** A default read over MCP answers ten documents of ten, loads no bytes body and names `vfs_blobs` in no statement (EXECUTED).
- **M1: closed.** `TEXT_COLUMNS` is asked for by name, so nothing is loaded, hashed or charged. The answers equal those of a read that names nothing (EXECUTED, the 252 pairs), and Test 22 holds the damaged file and the ceiling.
- **L1: closed.** One walk by `edit` and by `delete` on a session (EXECUTED); `_join_path_seq` returns its tuple (READ, the second diff).
- **L2: closed.** The storage is handed a tuple for `edge_types` (EXECUTED).
- **L3, L4, L5: closed.** Cost, Test 24 and the docstrings hold the fix text (READ), and 150 readable beside 150 unreadable lose the guard with two body tables (EXECUTED).

**The departures, judged.**

- **The switch is read in `read_through` and not in `read_rows`: sound, and better than the fix text.** `dispatch_storage` is the one place a kernel's `read` reaches a storage (READ, `src/vfs/storage/dispatch.py:39`), so a storage of any kind is spared the load.
- **The correction on a read of a version: right.** It returns its body and shows no image, before and after (EXECUTED). The gate refuses a `version` beside a `range` (READ, `src/vfs/params.py:185`), so asking for `TEXT_COLUMNS` on every ranged read cannot take a version's bytes away.
- **The constant and part 2: they agree.** The owner that part 2 adds to `EntryRow` joins the default columns and `TEXT_COLUMNS` alike, since the second is worked out from the model (READ, part 2, decisions 2 and 3).

**The questions, where the amendment changed the answer.**

- Question 1 no longer stands: the default read over MCP loads no bytes.
- Question 4: yes, the two edits are enough, for masks, verdicts and byte budgets.
- Question 6: no face or guard is left that acts on a second reading. The log wrapper still reads the caller's object for a count and a sample.
- Questions 2, 3 and 5 stand as round 1 answered them.

**L6 (new, Low). The new sentence of the MCP tool `read` promises bytes that no reply holds** ([What the docs must say](../part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md#what-the-docs-must-say)). "Name data in `columns` for them" tells an agent that the raw bytes of a PDF will come. A row on the wire never holds `data` (READ, `src/vfs/mcp/schemas.py:575`), so the agent pays for the load that decision 19 avoids and gets nothing. Fix text: "With no `columns` the raw bytes of a file are left out; name data in `columns` to be shown a supported image or sound." And for `documentation/how-to/expose-over-mcp.md`: "Over `/mcp/verbs`, a `read` with no `columns` leaves the raw bytes of a file out. Name `data` in `columns` to see a supported image: within the budget it comes as an image block. The bytes of any other file are never in a reply."

**L7 (new, Low). The plan's cost row for this part still says that a default read carries the body over MCP** ([the plan](../plan.md), the table of costs, the row that begins "A `read` of a bytes file now carries its body"). It says that "the served read ceiling of 4 MB bounds a reply over MCP", which decision 19 replaced, so the entry under Choices to confirm that the plan "does not speak of a default over MCP" is not quite true either. Fix text, for the plan's row: "In process, a `read` of a bytes file now carries its body: 0.3 to 0.7 MB at the mean. Over MCP a `read` with no `columns` loads no bytes, as today". And for the last sentence of that entry: "The plan rules that `read` returns the bytes, and names MCP only in its row of costs."

No guess a builder would have to make was found in the amended decisions.

Disposition of round 2, on 2026-12-25: **L6** is taken in What the docs must say, the tool's sentence as written, and the page's sentence with one departure: it names a sound beside an image, because an `audio/*` body within the budget comes as an audio block (READ, `src/vfs/mcp/reply.py:866` and `:936`), so "the bytes of any other file are never in a reply" would be false with the image alone; **L7** is taken in Choices to confirm as written, and the plan's own row of costs is still to be corrected in the plan; no third round is held.

## Verdict

Not yet: H1 and M1. On the uncommitted draft whose SHA-256 begins `fae4b075e0bb`.

Round 2, 2026-12-25: Fit to build. H1, M1 and L1 to L5 are closed; L6 and L7 stand, each with its fix text. On the uncommitted draft whose SHA-256 begins `55c8cff34eff`.
