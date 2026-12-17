# Spec review: a line's `skills` lists every skill its caller may read, found by the `SKILL.md` its directory holds

Reviewed: [part 14](../part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md), as last changed at commit `f6a2edf3` and read in the lane at that commit, SHA-256 beginning `c36bf5b4748f`, on 2026-12-17. The review was made by a reader that did not write the part or its answers. It is the first review of the text that answers [the review of 2026-12-17](part-14-plan-review-3.md); that review's findings were read to check each answer against the tree, and were not taken as evidence. Read with it: [AGENTS.md](../../../AGENTS.md) whole; [the plan](../plan.md) at its lines that name part 14; [part 18](../part-18-a-caller-has-a-home-and-is-shown-its-own-part-of-everyone-elses.md) at its decisions on `/home`. The tree read is the lane's, where parts 2 to 12 and 17 are built.

Probes run on Python 3.13 and SQLite in memory, from the lane through its wrapper, which imports the lane's `src/`; scratch files are outside the tree. Probe A: `glob("SKILL.md", kind="file", columns={path, kind, source, size_bytes})` as a named caller, with no root, at `/team` (a mount), at `/trash` after a delete and at `/proc`; `stat(paths=...)` of directories, a file, a missing path and a mount's root; a second `stat` of each directory's `SKILL.md`, one of which is a directory named `SKILL.md`; a `stat` that joins a file path with `SKILL.md`; a batch `read` with `range=(0, 8192)` across two mounts. Probe B: a batch `read` of 100 manifests of about 60,000 bytes each with `range=(0, 65536)`, under `verb_ceilings(read_bytes=PAYLOAD_BYTE_BUDGET)`, the ceiling `wire_ceilings()` sets for a line run by the MCP line tool (`src/vfs/mcp/line_tool.py:168`, `src/vfs/mcp/verb_tool.py:142-153`). Nothing was run on Postgres.

The box was 45 minutes; every step was reached. Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## The review of 2026-12-17, each finding as it now stands

1. H1, a manifest stored as bytes: answered. EXECUTED probe A: `glob` and `stat` answer `source` where `columns` names it, `text` for a manifest written as `content=` and `bytes` for one written as `data=`. Decision 10a drops such a row before the `read`, decision 19's third fault names it, decision 20 reads none, and the tests of decisions 11 and 19 hold the case.
2. M1, a root at a view: answered. READ `src/vfs/paths.py:737-744`, `view_name` names `bin`, `dev`, `mcp`, `proc` and `trash`. EXECUTED probe A: `glob` scoped at `/trash` answers the deleted manifest and at `/proc` answers `vfs.not_found`, so the rule that no call is made for such a root keeps both out. READ part 18: `/home` is a directory of the root storage and no view, so the how-to's `/home/ann/skills/...` stays listable.
3. M2, the shared pool: answered. READ `src/vfs/offload.py:193-207`, `shell_pool` is `SHELL_WORKERS`, the core count; READ `src/vfs/shell/host.py:722-737`, a host program runs in `_answered` on the event loop after the step that hopped to `shell_pool` has returned, so the program's own hop cannot wait on its own line.
4. L1 to L6: each fix text is in the part where the answers say. L2's restated lines were spot-read and hold (`skills.py:33`, `:35-42`, `:159`; `reads.py:969`; `pathterms.py:89`; `rows.py:150`; `programs.py:313`; `manuals.py:25`; `budgets.py:20-23`; `test_code_shape.py:70`, `:90`, `:95`), but for two lines cited "at `29591618`" that the lane has moved: L2 below.

## Decisions, one line each

1. Decision 1: holds.
2. Decision 2: holds.
3. Decision 3: holds.
4. Decision 4: holds; EXECUTED probe A, a mount's root `/team` is answered by `stat` as a directory and `glob` scoped there answers `/team/SKILL.md`.
5. Decision 5: holds.
6. Decision 6: holds.
7. Decision 7: holds; `-n 0` is now a misuse.
8. Decision 8: holds; READ the shell's `Router.read` takes one positional path and `Router.glob` no `after` or `columns` (`src/vfs/shell/invocation.py:98-148`), which the Scope names.
9. Decision 9: holds; its second `read` is cut under the wire ceiling and decision 10 says what follows.
10. Decision 10: holds.
11. Decision 10a: holds (probe A).
12. Decision 11: holds.
13. Decision 12: holds (probe A).
14. Decision 13: holds by reading.
15. Decision 14: holds; READ `ARM_FIXED_BINDS` is also charged by the grep scope's root arms (`src/vfs/storage/backends/database/scope.py:349`), where a ninth bind only narrows the chunk.
16. Decision 15: holds.
17. Decision 16: holds; the lane's note that the storage's half is its own first commit agrees with it.
18. Decision 17: holds.
19. Decision 18: holds.
20. Decision 19: holds; a `SKILL.md` that is a directory is a case it does not name: L1.
21. Decision 20: its `read` has no rule for an answer the wire ceiling cut: M1. Its title says three calls and its body pages the `read`: L3.
22. Decision 21: holds, given M1's answer.
23. Decision 22: holds.

## Acceptance criteria, countable as written

Every named test is countable as written, with these notes.

1. `test_skills_lists_no_deleted_skill_and_nothing_beneath_a_view`: countable; its "no call of `glob` or `read`" is read from a spy.
2. `test_skills_check_prints_ok_or_one_line_a_fault`: countable; it holds no directory named `SKILL.md` beneath a directory checked (L1).
3. `test_a_check_is_three_calls_for_many_paths`: countable at fifty paths; it holds no case where the `read` is cut (M1).
4. `test_skills_is_two_calls_a_page`: countable; the count of hops to `shell_pool` and none to `offload_pool` is a spy on `call_offloaded`'s pool argument.
5. The remaining tests are as the review of 2026-12-17 found them, with H1, M1 and L4 to L6 now held.

## The tests and the scope

- Scope: two pull requests, the first the storage's half alone, green as scoped. The second names the shell's `Router`, `GuardedVerbs` (READ `src/vfs/session_guard.py:66`, a `Protocol` over `Router`), the glossary page and the tests.
- Depends on: nothing unbuilt. Part 19 reads `PROGRAMS` whole and part 18's `/home` is no view, so neither collides.
- Every decision has a test, but for M1's cut `read` and L1's directory named `SKILL.md`.

## Scale and the production posture

- Per verb call: a listing is two calls a page of 100, one seek of the name index a page after decisions 14 and 15; 2,000 to 5,000 listings a day at 300 skills is 12,000 to 30,000 calls, under a fifth of the day's 150,000. Holds.
- Per file write: one index entry a row made, deleted or renamed, about 1,050,000 a day, no hot row; the 10,000-file batch gains no statement and no bind. Holds.
- Per index visit, per corpus, per lock: nothing; `glob`, `stat` and `read` are reads and wait on no writer. Holds.
- Both engines and their caps: the ninth bind is charged in `ARM_FIXED_BINDS`, so a chunk stays inside SQLite's 32,766 and asyncpg's 32,767. The Postgres plan is held by a named test and was run by nobody.
- Shared work outside the database: a page's parse is on `shell_pool`, a line's cost delaying only other lines. INFERRED: PyYAML's constructor holds the interpreter lock in turns, so a page written to be slow still shares the loop's time with every caller, as `grep`'s verify stage does; the part's "Not checked" says so. No rank.
- The wire: a line run by the MCP line tool reads under a 4 MiB `read_bytes` ceiling and a 1,000-item `batch_items` ceiling. The listing's `read` of heads is at most 800 KiB a page; its second `read` and the check's `read` reach 6.4 MiB and are cut (probe B), which decision 10 answers for the listing and nothing answers for the check: M1.
- No designed cap: `SKILL_PAGE`, `SKILL_HEAD_BYTES` and `SKILL_FRONTMATTER_BYTES` are a page and a budget on one untrusted text.

## Constitution and AGENTS.md checks

- Primitives: Namespace and Entry through public verbs, and an index. The constitution was not opened, so no article is claimed as checked.
- AGENTS.md: no new dependency; no numpy; imports at the top kept by the layer move; counts, never clocks; `assert` validates nothing.
- Form: impersonal; each paragraph one line; no open question outside "Choices to confirm", whose eleven entries each take a side or name a ruling.

## Premortem

The part was built as written and failed. The three most likely ways, each INFERRED from what was run.

1. An agent in a host's MCP line runs `glob -t f SKILL.md /team | skills --check --files-from=-` over a hundred manifests with long bodies. The `read` is cut at 4 MiB; the build prints nothing for the 31 manifests left out, every line it prints is `ok`, and the status is 0. The agent reports every skill well-formed. This is M1.
2. A directory holds a directory named `SKILL.md` by mistake. `skills --check` of the parent answers a row of kind `directory` from the second `stat`, and one build reads it as a manifest and gets `vfs.wrong_kind`, which decision 20 makes trouble, while another prints "holds no SKILL.md". This is L1.
3. A builder reads "at most three calls for any number of paths" and writes one `read` of every manifest, unpaged. This is L3.

## Findings, most severe first

1. **M1. The check's `read` has no rule for an answer the wire ceiling cut, and the cut is reached by a hundred manifests of ordinary length** (decision 20; `test_a_check_is_three_calls_for_many_paths`). EXECUTED probe B: a batch `read` of 100 manifests of about 60,000 bytes with `range=(0, 65536)`, under the `read_bytes` ceiling the MCP line tool sets for every line (`PAYLOAD_BYTE_BUDGET`, 4 MiB), answers 69 rows, no error, and one warning `vfs.budget_exhausted.truncated`. Decision 20 reads to `SKILL_FRONTMATTER_BYTES`, which takes the body with the frontmatter, so the case needs an average manifest past 42 KB a page; decision 10 says what a cut `read` does for the listing, and decision 20 says nothing, so the 31 paths left out have no answer. Consequence if built: a build that follows the text prints no line for them, and decision 17's status 0 "where every path is `ok`" is printed over paths never judged. Closes with this text in decision 20: "A `read` that answers a `truncated` warning left paths out: the program reads the manifests that have no row and no error in a further `read`, as decision 10 does, and where a `read` of one manifest is still cut it prints the verb's words for that path and the status is 2." With a case in `test_a_check_is_three_calls_for_many_paths`, or a test of its own, under a `read_bytes` ceiling that cuts the check's `read`. Answerable by the text: the side is decision 10's.
2. **L1. A `SKILL.md` that is a directory is unnamed in the check** (decisions 19 and 20). EXECUTED probe A: the second `stat` of `/s/d/SKILL.md`, where that path is a directory, answers a row of kind `directory` and no error. Decision 19 answers "holds no `SKILL.md`" for a directory with none the caller may see, and decision 20 reads every manifest the second `stat` answered with `source` `text` (a directory's row answers `text`, probe A), so a build may `read` it and meet `vfs.wrong_kind`, which decision 20 makes trouble. The listing is untouched, since `glob` is asked for `kind="file"`. Fix text in decision 20: "A `SKILL.md` the second `stat` answers as a directory is no manifest: the directory given is answered `holds no SKILL.md` and nothing is read." With the case in `test_skills_check_prints_ok_or_one_line_a_fault`. Answerable by the text.
3. **L2. Two lines cited "at `29591618`" have moved in the lane** ("What the code does today" is said to be restated at `018683f8`). READ: `beneath_tmp` is at `src/vfs/paths.py:1020`, not `:833`; `GuardedVerbs` is at `src/vfs/session_guard.py:66`, a `Protocol` over `Router`, not `:63`, and its `read` is at `:287`. Fix text: restate the two citations at the lane's lines, in decision 12, the Cost's "Through a session" and the Scope.
4. **L3. Decision 20's title says three calls, and its body pages the `read`.** "A check is at most three calls for any number of paths" stands beside "`read(...)`, each `SKILL_PAGE` paths a call", and the Cost says "one `read` for each hundred manifests". Fix text for the title: "A check is two calls of `stat` and one `read` a hundred manifests, made as the caller"; the test's name may stay, since it checks fifty.
5. **L4. The plan's lines on part 14 lag the answers.** READ `plan.md:140` says `skills` lists nothing beneath `/tmp` and does not name the views decision 12 now keeps out; `plan.md:210` names `manifest_head`, `ManifestHead` and the three constants, and not `manifest_faults` or `ManifestFault`, which decision 18 makes public. Fix text: `plan.md:140` gains "or beneath a view of the root"; `plan.md:210` gains `manifest_faults` and `ManifestFault`.

## Checked and found clean

- The four findings of the review of 2026-12-17 that ranked High or Medium are answered where the answers say, each checked against the tree (above).
- `glob` and `stat` answer `source` and `size_bytes` where `columns` names them, across two mounts and at a mount's root (probe A).
- `stat(paths=...)` answers a directory, a file and a missing path in one call, and a missing path as `vfs.not_found` naming it (probe A).
- A `stat` that joins a file path with `SKILL.md` answers `vfs.wrong_kind` naming the file and not the path asked (probe A), which is why decision 20 asks a directory's manifest in a call of its own.
- A batch `read` with a range across two mounts answers each row; with no `columns` it carries the body and `source` (probe A).
- `shell_pool` is the pool the line's machine steps on and no verb hops to, so decision 8's hop delays only other lines (READ `offload.py:193-207`, `host.py:722-737`).
- `/home`, by part 18, is no view, so decision 12 does not keep the homes' skills out.
- Every multiplier of AGENTS.md: the listing is per verb call and by candidates; the index is per write and bounded; nothing is per index visit, per corpus or per lock; no read waits on a writer.

## Disposition

Answered in the part on 2026-12-17, in its section "Answers to the third review of 2026-12-17"; each finding was checked against the lane's tree and needed no ruling. The answers have not been reviewed again.

- M1: decision 20 reads the manifests a cut `read` left out in a further `read`, as decision 10 does, and prints the verb's words, status 2, for a manifest whose `read` alone is still cut; the Cost names it, and `test_a_check_is_three_calls_for_many_paths` gains the case under a `read_bytes` ceiling.
- L1: decision 20 answers a `SKILL.md` the second `stat` answers as a directory as `holds no SKILL.md` and reads nothing; `test_skills_check_prints_ok_or_one_line_a_fault` gains the case.
- L2: decision 12, the Scope and the Cost cite `src/vfs/paths.py:1020` and `src/vfs/session_guard.py:66`, `:287-304` and `:656-660`, at `018683f8`.
- L3: decision 20's title is "A check is two calls of `stat` and one `read` a hundred manifests, made as the caller".
- L4: `plan.md` names the views beside `/tmp` in its line on what `skills` leaves out, and `manifest_faults` and `ManifestFault` in part 14's row.

## Verdict

Not yet: M1. On `f6a2edf3`, read in the lane at that commit, SHA-256 beginning `c36bf5b4748f`.
