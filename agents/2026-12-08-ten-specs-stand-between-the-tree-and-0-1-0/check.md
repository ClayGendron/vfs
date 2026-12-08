# Check of "Ten specs stand between the tree and 0.1.0"

Checked on 2026-12-08 against `dev` at `03f24e16` and branch `claude/ten-specs-to-0-1-0-17966894654671` at `4bacce90`, read-only. Evidence is the plan's own JSON, the roadmap, the rulings write-up of 2026-12-05, the code, and short probes on the in-memory store. No test suite was run.

Verdict: Does not hold yet. The fold is complete as bookkeeping (every open directory and every open story has a home, and the sums recompute), but three things that 0.1.0 needs are wrong or homeless in the text: the JavaScript guest is put to the owner as optional though the fixed promise names it, the preview of a mutation has no design and is placed in the wrong half of spec 3, and the order of work misses edges that put the approver audience behind wasiverse.

## High

H1. The JavaScript guest is listed as an owner's choice, but ruling 1 fixes the promise, and sentence 2 names "a Python or JavaScript program running inside vfs". The inventory ranks the JavaScript guest `must`. The work it needs under ruling 73 has no home: the superseded spike (`2026-11-25-a-spike-asks-whether-the-wasi-python-runner-can-host-quickjs`) says the question is now whether wasiverse hosts QuickJS, which is a new study. Smallest change: strike "whether the JavaScript guest stays in 0.1.0" from spec 6's choices, add "a study of whether wasiverse hosts QuickJS-NG" to spec 6's folds, and name the JavaScript guest in spec 6's core.

H2. The preview has a weak home. Sentence 3 promises a preview of what the world will look like if the person says yes. No open directory designs it. Story H2's only spec is the job spec, which computes the preview once, when a job is stored. H2's open criteria (`plan=True` on twelve verbs, a diff-shaped rendering, an apply that carries the plan's vids) are in no spec's "It folds" text. Yet the order of work puts "the policy with allow, deny and preview first", in the first part of spec 3, ahead of the stored job. Smallest change: add "the preview (H2), which no directory yet designs" to spec 3's folds, move it to the second part with the job unless D37 is ruled the other way, and size it (H2 is M).

H3. The order of work misses edges, and one of them puts the fourth audience behind an outside project. Story H5 (interrupts for every tool kind, in spec 3) depends on T5a and T5b (roadmap §5, H5 "Depends on"), and its open criteria include "guest asks", so the second part of spec 3 waits on spec 6, which waits on wasiverse. The plan says that part follows only 4 and 5. Smallest change: move H5's guest half into spec 6, and state the remaining edges (listed under M3).

## Medium

M1. "Core" is defined as must, but core work depends on should and could work, and two cores include could or unruled items. The `must` policy spec depends on two `held`/`should` specs (one judgement function per verb, one step class per verb). K10 (`must`) depends on the session row (`held`/`should`), which is held for clipped output (`should`). The `exec` umbrella (`must`) depends on T4 and, through T4, on I4 (both `should`). The `must` prior-version read depends on the rewind's `read_versions` seam (`could`, spec 4). Spec 4's core of 5 weeks includes turns, fork and rewind (inventory: `could`, and not in the promise). Spec 6's core of 8 includes T6 and wasiverse (both `unclear`). The table's figures survive only because they take the story-based sum. Smallest change: in folded.md, promote the named prerequisites to core, mark spec 4's turns and rewind and spec 6's T6 as full, and recompute.

M2. The no-beta ruling changes 53 open `should` or `could` directories, about 43 agent-weeks. Each was ranked on "lands before the beta freeze". With no beta, 0.1.0 is the freeze. Each of these then either goes into 0.1.0 or becomes a breaking change after it. The plan lists only "what replaces the dated freeze" under spec 10. Smallest change: add one ruling to put to the owner: is a name-changing `should` part of 0.1.0, or may 0.1.x change names?

M3. More edges that the order of work leaves out. Spec 1 needs `shell-runtime-termination` from spec 8 (`must`: "must close before the shell is served over MCP"). The second part of spec 3 needs spec 1 and spec 2 (the approval over MCP depends on serve and on the action log). Spec 7's prior-version read needs spec 4's rewind seam. Spec 9's topology lock waits on spec 7's trash slices. Spec 8's `sed` waits on spec 4's read memory. M1's idempotent hint waits on spec 7's replay table. So "1, 2 and the first part of 3 depend on nothing unbuilt" is false for spec 1, and "7, 8 and 9 depend on little" hides three edges. Smallest change: list these edges in the order of work.

M4. 25 shell programs are missing, and only about 12 have a home. The rest of the program table covers date, whoami, hostname, uname, sleep, timeout, env, stat, file, tree, rg and xargs. These have no spec: `awk`, which the roadmap calls the largest hole at 331 measured uses, and rev, comm, paste, column, readlink, realpath, ln, du, df, yes, md5sum, sha256sum, base64, man and less. diff and cmp are after 0.1.0. Spec 8's promise, "runs as bash runs it", is not true without them. Smallest change: widen spec 6's ruling-73 choice to "which of the 25 missing programs ship in 0.1.0, and which are builtins and which come from wasiverse", and name `awk` there.

M5. Found broken, with no home. (a) `grants` and `grant` disagree on one row: `revision=None` against `revision=4` (today.md; the time-zone half is in spec 9, the revision half is in nothing). (b) `KernelStore.upsert_rows` holds the event loop about 200 ms on a full flush (the rulings write-up, Group 3, "owing specs of their own"). The sessions and jobs of specs 3 and 4 meet it, and no directory exists. (c) Ranked search over the tool catalogue: the write-up lists it as "required by the roadmap and with no spec", and the code-mode study recommends it. (d) Writing a document does not render it. Render-at-write is placed after 0.1.0, and the plan does not say so. Smallest change: add (a) and (b) to "Found with no spec" under specs 9 and 4, and write (c) and (d) into "After 0.1.0" with the reason, or into spec 5.

M6. The derived verbs are left out of K7's choice. Spec 9 puts only crash injection to the owner. `2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it` (after 0.1.0) has two open choices that fix a backend's minimum surface, which "should be ruled before the freeze". Spec 10's protocol regroup decides the same surface. Spec 9's case-insensitive glob depends on it. Smallest change: add "derived verbs for a thin backend" to the choices of spec 10, beside the protocol regroup.

M7. The roadmap and AGENTS.md are not trued to the rulings, and no spec says so. AGENTS.md names two audiences and the roadmap three; ruling 2 says four. The roadmap's §2 gates assume a beta. stories.md §5 lists about twenty criteria the rulings overturn. Pull request 125 adds a draft (`2026-12-07-story-m1s-criteria-are-read-through-the-rulings-on-serving`) that asks whether to rewrite M1 in place. R7 is in spec 10's table but not in its text. Smallest change: add "AGENTS.md and the roadmap trued to the four rulings, or the roadmap retired in favour of the ten specs" to spec 10's folds.

M8. Spec 9 is two specs. It holds 44 directories and up to 18 weeks, and its statement packs four ideas: costs, locks, classified engine errors, and top-ten parity with the schema's life. Search quality (E1 to E6, the embedder, scoring and scope pins) shares little code with engine concurrency (locks, close races, connect errors, the schema lifecycle), and the two are reviewed by different lenses. Smallest change: split it into "search ranks the same and well on both engines" and "both engines hold at production scale". That makes eleven specs. If ten is firm, no other merge is clean, so keep eleven.

## Low

L1. "122 recorded cases still fail" is 120: `tests/shell/known_failures.txt` lists 120, and `documentation/reference/shell.md` says 3,249 of 3,369 pass.

L2. "Found with no spec" lists two items a directory already owns. The order of a keyed resend against a policy is `2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found` (spec 3). The ignored `retryable` flag is `2026-12-03-a-refusal-that-no-retry-helps-does-not-read-retry-shortly` (spec 9).

L3. Six duplicate or overlapping pairs are not named, though their notes say to fold them. In spec 9: the two cached-potion test specs, the two close/KeyError specs, and "server too old" with "refusal no retry helps". In spec 8: the two EIO shell-word specs, and `shell-file-reads-and-metadata` with `the-shell-shows-read-and-write-from-the-callers-rights`. In spec 7: "trash emptied unasked" with "retention in short slices".

L4. Spec 1's folds text omits "a payload never raises on bytes", "a run read from a payload", and I6's open criterion (serve refuses the system actor).

L5. `depends_on` holds five two-way pairs: policy with judgement function, policy with step classes, job with policy-may-ask, `exec` with host tool, and T4 with I4. Each pair is built together. The plan should say so where it names an order.

L6. The "full" column is not core plus should. For specs 4 and 6, full equals core, because the story-based figure is taken for both columns, so the should work there is hidden.

L7. Work left by records marked built, superseded or study, with no home. The sync session twin's decision D is recorded on a closed pull request only. A pin test may be wanted from `changing-a-mount-restores-nothing-it-refuses`. Search can lose results after a tokenizer change (`grep-reads-a-pattern-as-its-matcher-does`, choice 4). About twenty stale spec headers have no owner.

L8. Ruling 59 implies `bash s.sh` and `python3 s.py` run as commands. Today `bash` is not a command. Neither spec 5 nor spec 6 names this.

L9. Choices the plan omits: the words of the marker for a line that saves nothing; destroying a session's folder before its id is reused (clipped output); and what a tool call's reply says when its blocks are cut and there is no session folder (`exec` leftovers).

L10. `2026-11-21-a-key-list-is-one-array-bind` is after 0.1.0, but it is story D4's only spec, and its notes say it lands before D4's pins because it changes their formulas. Spec 9 should say the pins are written for the current builder.

L11. Roadmap §1.3 says "no mode bits", and `chmod` is built. H3's LangGraph how-to criterion is in no folds text. `jq` would be spec 8's, not spec 6's, if ruled a builtin.

L12. Pull request 125's branch adds two work directories that the inventory does not have: the adapter's first-landing spec, and the M1 criteria draft. Neither is counted in spec 1's seven.

## Checked and found right

- `data/mapping.json` covers exactly the 178 directories whose state is `unbuilt` (153), `part` (19) or `held` (6), and no other.
- The per-spec counts match the table: 7, 4, 10, 5, 7, 4, 18, 38, 44, 16, with 25 after.
- The inventory totals match: 66 built, and 17 studies, references or superseded.
- Every open story whose `still_in_0_1_0` is not `no` appears in a spec's table row, or for the five ruling-added stories in a spec's prose.
- The size table recomputes. Spec-based core from `must` and full from `must`+`should`, against the story-based sum, taking the larger, gives 4, 4.5, 7.5, 5, 8, 8, 5, 7, 4, 3.5 for the core (sum 56.5) and 4.5, 5.5, 9.5, 5, 11, 8, 11.5, 20, 18, 5 for the full (sum 98).
- Run on dev: `ls /.vfs` answers not found while `/.vfs/trash` lists. `rebuild` and `refresh` are on neither face. `read` has no `version=`, and there is no `versions` verb. `move` has no `replace=`. `exec` answers unsupported. The version is 0.0.22. There is no `[project.scripts]`, and no `serve`, `ToolContext` or `@tool` in `src/`.
- `destroy` at the trash head takes the mount's serialization lock (`serialize(session, tables.lock)` in `trash.py`), then purges every expired root in the same transaction.
- Seven directories depend on the policy spec.
- Pull request 125 is open as a draft, on `claude/the-wire-adapter-projects-an-answer-to-mcp-blocks` at `9b650d54`. It adds `src/vfs/mcp/adapter.py` and the projection of an answer's text and a line's shown output to one reply, with a code review that says it lands.
- The 25 missing programs and the three of seven how-tos describing an unbuilt API match today.md.

## Disposition

Written on 2026-12-08, after each finding was checked against the roadmap, the inventory and the code. Every High and Medium was confirmed. [work.md](work.md) is amended; the mapping and [folded.md](folded.md) are unchanged, since no directory moved between specs.

- H1, taken. The roadmap's second sentence names "a Python or JavaScript program running inside vfs". The choice is struck from spec 6, the JavaScript guest is in its core, and the study of whether wasiverse hosts QuickJS-NG is in its folds and under "Found with no spec".
- H2, taken. The preview is named in spec 3's folds and moved to its second part, with the reason. Whether the verbs also take `plan=`, which would let it land with the first part, stays a choice.
- H3, taken. Story H5's dependency line names T5a and T5b. A guest that asks from inside a run is moved to spec 6, and the order of work says nothing in the other nine waits on spec 6.
- M1, taken. The core is redefined as what the promise is false without, together with what that work depends on. Spec 4's core is 3.5 (the session row, clipped output, read memory) and its full 6.5; spec 6's core is 7 (the two guests, the study, the guests' half of H5, and three weeks of wasiverse outside the repository) and its full 11.5; spec 3's core is 7. The totals are about 54 and 103. The need column of folded.md is left as the inventory's reading, which its first paragraph says it is.
- M2, taken, with the count recomputed. Counted by the inventory's own `freezes_surface` field, 48 open directories ranked "should" or "could" change a name or an answer, about 35 agent-weeks; the check's 53 and 43 counted on the rank's stated reason. The ruling is put first under the choices.
- M3, taken. The order of work lists each edge.
- M4, taken. The sixteen programs with no spec are named under spec 8 and "Found with no spec", and which ship is a choice. They are not made a "must": the roadmap's standing lean on `awk` is to ship without it and refuse with a hint.
- M5, taken. The revision on a listed grant, the event loop held by a full flush, and ranked search over the tool catalogue are under "Found with no spec". Render-at-write is under a new section on what waits until after 0.1.0.
- M6, taken, under spec 10's choices.
- M7, taken, in spec 10's folds and choices.
- M8, taken in part. Spec 9 is written out in two parts, as spec 3 is, and whether it is one spec or two is put for a ruling. The count stays at ten until that ruling, because the count was set as a constraint on the plan.
- L1, taken: 120. L2, taken: the two items say a directory owns them and why they are still listed. L3 and L5, taken: the pairs are named under the order of work. L4, taken. L6, answered by M1. L7 and L8, taken under "Found with no spec". L9, taken under the choices of specs 4 and 5. L10, taken in spec 9's folds. L11, taken in part: the how-to is in spec 3's folds and "no mode bits" in spec 10's; `jq` stays in spec 6 until the split is ruled. L12, taken in spec 1.

## Re-read of the ten-spec plan after its amendment

Read on 2026-12-08: `work.md` at commit `ac42fd85` on branch `claude/ten-specs-to-0-1-0-17966894654671`, and the Disposition section of `check.md`. Each finding was judged from the plan's own text, not from the disposition. The figures were recomputed from `data/inventory.json`, `data/mapping.json` and `data/stories.json`, and the new claims were checked against `context/standards/roadmap.md` and the rulings write-up of 2026-12-05. No test suite was run, and nothing in the checkout or in git was changed.

## The earlier findings

H1, answered. Spec 6 names the JavaScript guest in its core, which is now 7 weeks for the two guests, the QuickJS-NG study, the guests' half of H5 and three weeks of wasiverse. Its folds include "a study of whether wasiverse hosts QuickJS-NG". Its choices say "Whether the JavaScript guest stays is not a choice", and a fallback "if wasiverse cannot host QuickJS-NG" is put as a choice. That fallback is consistent with the fixed promise only if it means how the guest is hosted, never whether it ships.

H2, answered. Spec 3's folds name "the preview of a change". The "Today" paragraph places the preview in the second part, with the reason (its only design computes it when a job is stored) and the fact that no directory designs `plan=`. Choice D37 is put with its consequence for the order.

H3, answered. Spec 3's table row reads "H5 but for its guests", and spec 6's row reads "the guests' half of H5". Spec 3's folds say a guest asking from inside a run is in spec 6. The order of work says nothing in the other nine waits on spec 6. That matches the roadmap: H5 depends on T5a and T5b, and T5a's "H5 adds the guest's asks".

M1, answered. The core is redefined to include what core work depends on, whatever its rank. Spec 3's first part names the judgement function and the step classes it is built with. Spec 4's core is the session row, clipped output and read memory: 3 + 7.5 + 7.5 days, 3.6 weeks against the table's 3.5. Spec 4's full adds turns and rewind, 33 days or 6.6 weeks against 6.5. Spec 6's full is core 7 plus T6 at 3 and jq at 1.5, 11.5. Spec 7 lands the seam the rewind uses. Spec 5's core of 8 already includes T4 and I4 through the story sum. folded.md keeps the inventory's ranks, and its first paragraph says so.

M2, answered. The count of 48 directories and 34.5 agent-weeks recomputes from `freezes_surface`. The ruling is put first, for all ten specs.

M3, answered. The edges are listed: spec 1 on spec 8's deadline, spec 3's second part on specs 1, 2, 4 and 5, rewind after spec 7's seam, the topology lock on spec 7's slices, and `sed` on read memory. The five two-way pairs are named as single landings. No listed edge contradicts a spec's own section.

M4, answered. The sixteen programs are named in spec 8's "Today" and under "Found with no spec", with a home that depends on the builtin-or-wasiverse ruling. The choice is under spec 8, `awk` first. The figures state that these programs are in neither total, which is honest; the core will rise if any is ruled in.

M5, answered in part. The grant revision, the event loop held by `upsert_rows`, ranked search over the tool catalogue and render-at-write each have a home. But "Ranked search over the tool catalogue is required by the roadmap" is not supported by the roadmap: no tool-search criterion is in it. The source is the 2026-12-05 write-up's list "Required by the roadmap and with no spec" and the code-mode study's recommendation, so the earlier check carried the same wording. Smallest change: "named by the rulings write-up of 2026-12-05 and recommended by the code-mode study; the roadmap has no story for it". With that wording it is a should for spec 5, not a promise item.

M6, answered. The derived verbs are under "What waits until after 0.1.0", with their two choices ruled together with spec 10's protocols, and are listed under spec 10's choices.

M7, answered. Spec 10's folds name the truing of AGENTS.md's audiences, the beta gates, "no mode bits" and the overturned criteria. Spec 10's choices put "trued in place or retired".

M8, taken in part, as intended. Spec 9's text says it is written out in two parts, and the one-or-two question is under its choices. Nothing in spec 9's folds is lost by the count of ten. The folds do not say which part holds the index build from either face or the schema's life across versions, both of which a reader could place in either part. That is a writing-out detail, not a missing home.

## What the amendment broke or left loose

The figures add up. Core: 4 + 4.5 + 7 + 3.5 + 8 + 7 + 5 + 7 + 4 + 3.5 = 53.5, stated as about 54. Full: 4.5 + 5.5 + 9.5 + 6.5 + 11 + 11.5 + 11.5 + 20 + 18 + 5 = 103, stated as about 103.

Low. Spec 3's "Today" says the first part "unblocks seven specs". Two of the seven that depend on the policy spec (the judgement function and the step classes) are built inside that first part, so it unblocks five.

Low. The `upsert_rows` stall is given to spec 4 but is not sized in spec 4's core. It is small, and the figure is rough.

Low, voice. The new sentence "A fresh reader checked the fold" and "The readers and the check found these" name a reader. "The owner's ruling" and "without the developer carrying a version" were already in the first version, the latter quoting the promise. Under the rule for `agents/` (no human, developer or agent mentioned), "the check of the same day found" and "Choices that need a ruling" would be cleaner. No "I", "we" or "you" appears.

Low. "What ships if wasiverse cannot host QuickJS-NG" should be worded as "how the JavaScript guest is hosted if wasiverse cannot host QuickJS-NG", so that it does not read as reopening H1.

## Verdict

Holds, 2026-12-08. Every High and Medium finding is answered, M5 in part through one unsupported attribution that changes no placement, and the totals of about 54 and 103 recompute. Four Lows remain: the "seven" count in spec 3, the unsized `upsert_rows` fix, the voice of "reader" and "owner", and the wording of the QuickJS-NG fallback.

The five findings the re-read left standing are taken in the commit that adds it: the tool-catalogue search is sourced to the write-up and the study and not to the roadmap, the first part of spec 3 unblocks five other specs, the event-loop stall is marked as unsized, the two new sentences that named a reader are reworded, and spec 6's choice asks what hosts the JavaScript guest, not whether it ships.
