# Where the ten specs of 0.1.0 stand on 2026-12-25

This page says, for each of the ten specs that [the plan of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) names, where it is written out, what of it is built, and what is left. It was checked against `dev` at `0b0dbfda`.

READ marks a fact read in a file or in `git log`. A claim with no mark is READ in the page linked beside it, in the plan of 0.1.0, or in `git log`. EXECUTED marks a fact a command or a probe answered. "Built" means in the tree of `dev`. A *pull request* is written as its number, as in #133. A *choice* is a point a spec leaves for a ruling. A *side taken* is a choice that was built one way without a recorded ruling.

Four plans dated 2026-12-25 are being written at the time of this page: the second part of spec 3, two halves of spec 9, and spec 10. They are not read here. They were finished later on the same day, and [the page of this work](work.md) says where each of their parts stands.

State lines cannot be trusted alone. READ: the plans of specs 2 and 4, and specs of specs 1 and 3, still say "nothing is built", while #133, #135 and #130 built them.

## Spec 1: served over MCP

- **Written out:** as separate specs, with no plan page. READ: [serve](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), [the cli tool](../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md), [attested members](../2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/spec.md), [the token verifier](../2026-12-04-the-token-verifier-takes-a-set-of-keys-and-a-leeway-the-host-sets/spec.md), [reply text](../2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/spec.md), [structured answers](../2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/spec.md), [media](../2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/spec.md), [declared tools](../2026-12-10-the-wire-adapter-declares-the-mcp-tool-surface-schemas-and-hints/spec.md), [reading a reply back](../2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/spec.md), [`vfs serve`](../2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/spec.md).
- **Built:** all ten, by #125 and #130, with wire ceilings from #134. READ: `src/vfs/mcp/`. MCP resources and `vfs://` links were built and then removed; EXECUTED: `grep -rn "vfs://" src/vfs` finds none.
- **Left:** [a served request is given a session](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md), which waits on its choices only, since spec 4 is built; [old specs that still describe resources](../2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md), text only.
- **Not ruled:** each spec lists choices to confirm, and the sides taken are built. A six-part plan for running behind an agent gateway, not ruled, is on an unmerged branch (list b).

## Spec 2: every call is a row

- **Written out:** [the plan](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/plan.md), nine parts.
- **Built:** parts 2 to 9, by #133. READ: `src/vfs/call_log.py` and the tables `vfs_calls`, `vfs_rights_history` and `vfs_trash_history` in `src/vfs/models/rows.py`.
- **Left:** none of the plan. The `job_id` column is declared and stays empty until spec 3's second part. [A principal's display name](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md) is beside it and not built.
- **Not ruled:** nothing in the plan; six choices in the display-name spec, one of them which spec carries it.

## Spec 3: stop, ask, resume

- **Written out:** the first part, as [a policy judges each step](../2026-11-22-a-policy-judges-each-step/spec.md), [one rights judgement a verb](../2026-12-06-each-changing-verbs-rights-judgement-is-one-function-and-a-storage-answers-admits-with-it/spec.md), [one step class a verb](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md) and [a keyed call is judged again](../2026-12-06-a-keyed-call-sent-again-is-judged-by-the-policies-before-its-stored-answer-is-found/spec.md). The second part, asking and resuming, is being written.
- **Built:** the first part, by #130. READ: `src/vfs/decisions.py`, `steps.py`, `judging.py`. EXECUTED: a policy that denies a delete answers "Refused by a policy".
- **Left:** the second part whole: a policy that asks, the stored job, resume, cancel, preview, approval over MCP, a session's own policies. EXECUTED: a grep of `src/vfs` finds no job table, no interrupt and no `resume`. Specs 1, 2, 4 and 5, which it waited for, are built, so it waits only on its choices.
- **Not ruled:** a job's preview beside `plan=`; the exit code of a stopped stage; what a refused proof of rights answers; whether an `ask_user` tool ships.

## Spec 4: the session

- **Written out:** [the plan](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), ten parts.
- **Built:** parts 2 to 10, by #135, with stamps, turns, fork and rewind of files. READ: `src/vfs/session.py`, `rewind.py`, `kernel_store/`.
- **Left:** [what its reviews left](../2026-12-15-the-stored-session-closes-what-its-reviews-left/spec.md), findings F1 to F36, which waits on ten choices with a default each. What a rewind or a fork does to a waiting job waits on spec 3.
- **Not ruled:** those ten choices.

## Spec 5: a tool is a file

- **Written out:** [the first plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md), nineteen parts, and [the rebuild plan](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/plan.md), which replaced where a tool's entry lives.
- **Built:** parts 2 to 19 of the first and 2 to 4 of the second, by #142 and #143. EXECUTED: a tool added in Python prints its manual from `/bin/greet` and runs as `greet bob`.
- **Left:** part 5 of the rebuild plan, connected servers' tools as entries beneath `/mcp`, held until connected servers are redesigned; [a shared argument graph is walked once](../2026-12-23-a-shared-argument-graph-is-walked-once/spec.md), waiting on its choice.
- **Not ruled:** twelve choices of the first plan, all with sides taken; the parts of the rebuild's choices that concern `/mcp`; seven choices in [what the review left](../2026-12-22-what-the-review-of-the-tool-branch-ruled-and-left/spec.md); the program limit and the engine start in [how many run at once](../2026-12-22-how-many-lines-and-tools-run-at-once/spec.md).

## Spec 6: programs

- **Written out:** [the plan](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/plan.md), fourteen parts.
- **Built:** parts 2 to 6, 9, 10, 11 and 13, by #147. Part 7 is withdrawn.
- **Left:** part 8, `sed` leaves the shell, waits on its choice 1. Part 12, a stored WebAssembly module, is reviewed twice and waits on whether it is in 0.1.0; EXECUTED: `stored_module_bytes` is nowhere in `src`. Part 14, a program that needs approval, waits on spec 3.
- **Left beside the plan:** a fork, a refused pattern, a stored SQLite database, a line's warnings and a word's manual, all in list (a). EXECUTED: `man greet` and `help greet` find no manual for a working tool.
- **Not ruled:** eight choices to confirm, among them parts 8 and 12. The Windows build is built; its next release waits on a choice of source.

## Spec 7: history and safe writes

- **Written out:** [the overview](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/overview.md), seven pieces and twenty specs. What remains is written out only on the unmerged branch `a-files-history-is-complete-and-a-write-is-safe`, as a seven-part plan reviewed "Fit to build".
- **Built:** all twenty specs, by #129.
- **Left, from that branch (READ):** part 2, every deletion of a path is listed and can be restored; part 3, `glob` over both sides of the trash pages without loss; parts 4 and 5, `grep`, `search` and `versions` in the trash; part 6, [a year's retention](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md); part 7, a destroyed file's search rows leave. EXECUTED: after two deletions of one path, `ls /trash/w` lists one, `versions` of it answers "Not found", and `trash_days` is 90.
- **Not ruled:** whether parts 4 and 5 are in 0.1.0; which branches carry parts 3, 6 and 7; eight choices of part 2.

## Spec 8: the shell

- **Written out:** [the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), eight landings over 26 work directories. Its decision 7 places twelve more after 0.1.0.
- **Built:** all eight landings and two added ones, by #127.
- **Left:** nothing the scope spec requires. Nine drafts of 2026-12-09 call themselves not needed for 0.1.0 (list a). EXECUTED: `tests/shell/known_failures.txt` has 40 lines and 38 cases.
- **Not ruled:** four choices to confirm: which programs follow, the shell's own thread pool, `find -exec`, and the causes of the known failures.

## Spec 9: search and both engines

- **Written out:** no plan on `dev`; two are being written. 44 older directories fold into it, by [the folding page](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/folded.md).
- **Built towards it (READ, `git log`):** #131 and #134 bounds; #137 rights at scale; #143 the listing index; #148 the groups closure and traversal; #149 [pending files](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md); #150 [every ranked chunk](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/spec.md); #151 [grammars in a worker process](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md).
- **Left:** most of the folded work. EXECUTED: neither public file-system class has `rebuild` or `refresh`; a wrong Postgres password escapes as a raw `InvalidPasswordError`; a pattern with a very large repeat count raises `OverflowError` out of `grep`; one stored body that is not UTF-8 fails a whole rebuild on SQLite; the second round of a ranked search leaves out a block it needs.
- **Not ruled:** `timeout=` or `deadline=`; a default local embedder; crash injection; how long a schema lives; twelve choices in [the freshness study](../2026-12-23-a-written-file-is-searchable-when-its-write-returns/research.md); which form of path-ordered search returns, if any (#140 is open).

## Spec 10: surface, docs, release

- **Written out:** no; being written.
- **Built towards it:** #126, #128, #132, #136 and #141; tutorials, how-to pages and reference pages exist under `documentation/`.
- **Left:** the release itself. READ: the version is `0.0.22`; there is no `SECURITY.md`; `README.md` still says that serving and mounting over MCP are not built. The final version waits on the other nine.
- **Not ruled:** whether `entry_id` is shown; what replaces the freeze; the smallest storage surface; the roadmap's fate; and, for all ten, which of the 48 "should" and "could" directories stay in 0.1.0.

## List a: opened since 2026-12-08, not built, in no plan

Decided from the tree by grep, reading or probe, except the lines marked "own word", which rest on the draft's own state line. "No plan" means none on `dev`.

- Spec 1: [old specs that describe resources](../2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md); [a served request is given a session](../2026-12-13-a-served-request-is-given-a-session-made-from-its-authority/spec.md).
- Spec 2: [a display name](../2026-12-12-a-principal-has-an-id-and-an-optional-display-name-that-a-reply-prints/spec.md).
- Spec 3: [a policy is shown the storage's objects](../2026-12-12-a-policy-is-shown-the-objects-the-storage-is-handed/spec.md), own word.
- Spec 3: [an approved exec judges each call](../2026-12-17-an-approved-exec-judges-each-call-its-script-makes/spec.md).
- Spec 4: [the session's review findings](../2026-12-15-the-stored-session-closes-what-its-reviews-left/spec.md).
- Spec 5: [a shared argument graph](../2026-12-23-a-shared-argument-graph-is-walked-once/spec.md).
- Spec 6: [a word's manual](../2026-12-17-man-and-help-print-the-manual-of-a-word-in-bin/spec.md); [a fork is refused](../2026-12-22-a-file-system-carried-across-a-fork-is-refused-and-never-hangs/spec.md); [a stored SQLite database](../2026-12-22-a-stored-sqlite-database-keeps-another-callers-save-and-is-never-stored-half-changed/spec.md); [`vfs sh` shows warnings](../2026-12-22-vfs-sh-shows-the-warnings-of-a-line/spec.md).
- Spec 7: [a year in the trash](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md); [a batch move's statements](../2026-12-13-a-batch-move-sends-a-number-of-statements-that-does-not-grow-with-its-files/spec.md), also spec 9; [a bytes file read without columns](../2026-12-13-a-read-of-a-bytes-file-returns-its-body-when-no-columns-are-named/spec.md), also spec 10. EXECUTED: such a read answers neither text nor bytes.
- Spec 8, each its own draft: [a failure's hint](../2026-12-09-a-failures-hint-and-its-place-are-true-for-the-line-that-failed/spec.md); [an ended line](../2026-12-09-a-line-that-is-ended-is-ended-everywhere/spec.md); [GNU option forms](../2026-12-09-a-program-reads-the-options-gnus-reads-and-prints-what-gnus-prints-in-the-forms-still-left/spec.md); [long input](../2026-12-09-a-program-that-takes-a-long-input-reads-it-as-it-goes-and-a-files-time-is-shown/spec.md); [`cp` and `mv` onto a target](../2026-12-09-cp-and-mv-onto-an-occupied-target-replace-in-one-verb-call-and-merge-a-directory-as-gnu-does/spec.md); [the directory stack](../2026-12-09-the-directory-stack-and-a-temporary-assignment-answer-as-bash-and-each-manual-line-is-run/spec.md); [lines per caller](../2026-12-09-the-lines-of-one-router-are-bounded-per-caller-and-a-library-programs-own-loop-draws-on-a-budget/spec.md); [the Rust gates](../2026-12-09-the-rust-gates-cover-every-crate-on-a-named-toolchain/spec.md); [the known failures](../2026-12-09-the-shell-language-matches-bash-in-the-forms-the-known-failures-list-still-holds/spec.md).
- Spec 9, `grep`: [a refused pattern](../2026-12-22-a-pattern-grep-cannot-read-is-refused-as-invalid-input/spec.md); [a file the index refuses](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md), own word.
- Spec 9, ranking: [the partial caller's counts](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md), own word; [the scorer's blocks](../2026-12-23-the-scorer-visits-each-block-once/spec.md); [the second round](../2026-12-23-the-second-round-of-a-ranked-search-fetches-every-block-its-top-can-need/spec.md); [several strong chunks](../2026-12-24-a-file-with-several-strong-chunks-may-outrank-a-file-with-one/spec.md), own word; [touching regions](../2026-12-24-touching-regions-of-one-file-are-joined-into-one-span/spec.md), own word.
- Spec 9, the index pass: [a body that is not text](../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md); [splitting outside the writer](../2026-12-24-the-pass-splits-text-outside-sqlites-writer-transaction/spec.md); [YAML as plain text](../2026-12-24-yaml-is-split-as-plain-text/spec.md).
- Spec 9, engines: [a deep text window](../2026-12-16-a-deep-text-window-reads-only-its-own-bytes/spec.md), own word; [generic plans](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md); [the row model](../2026-12-23-the-row-model-builds-every-stored-row/spec.md); [SQLAlchemy 2.1](../2026-12-23-vfs-runs-on-sqlalchemy-2-1/spec.md).
- Spec 10: [a verb's arguments stated once](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md), of which only a test is built; [the vector-page tests](../2026-12-19-the-vector-page-tests-pass-under-coverage-of-one-module/spec.md), EXECUTED: two of four fail under one module's coverage and all pass without it; [the close-out-of-budget test](../2026-12-24-the-close-out-of-budget-test-holds-on-a-slow-postgres-leg/spec.md).

[The files one call changed](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md) says "nothing is built", but spec 2 built its substance: versions carry an indexed `call_id`.

## List b: unmerged remote branches with work directories `dev` lacks

EXECUTED: `git diff --name-only --diff-filter=A origin/dev...BRANCH -- agents` for each remote branch held locally.

- `a-files-history-is-complete-and-a-write-is-safe` (and an earlier copy ending in `-2026-12-21`): the plan of spec 7's remainder. `claude/gifted-allen-vvp3zd` is its ancestor and holds four of its specs in their first form.
- `claude/sleepy-maxwell-b7867n`: a different eight-spec plan for spec 1, with rulings dated 2026-12-08 that `dev` does not follow, and a served local folder that `dev` names nowhere; also a budget refusal that names the budget (spec 8).
- `vfs-behind-an-agent-gateway-specs`: the gateway plan (spec 1) and a prior-art study, which `claude/zen-turing-k45e79` also holds.
- `claude/pensive-pasteur-uxfqb3`: ten directories on spec 9's performance, among them the transaction pooler, the worker pool and a scale benchmark.
- `perf/arch-3-path-ordered-search` (#140, open): thirteen directories on path-ordered search, several built there (spec 9).
- `claude/evaluate-path-ordered-search`: an evaluation of #140, which finds the numbering right and the change as it stands not fit to merge.
- `a-tool-is-a-file-a-grant-names-and-exec-runs`, `a-writer-beside-a-commands-first-touch-adds-no-statement`, `claude/dazzling-cannon-bjunkf` with its `-part-4-wip` branch, and `claude/determined-fermat-ed3zl3`: two drafts, a search with no path and a scoped search at a hidden file (specs 5 and 9), which `dev` does not hold.
- `claude/kind-keller-2rolsb`: a host that closes its root (spec 5), eight first makes at once (spec 9), and an order of merging.
- `claude/cool-dijkstra-cxradg`: an unavailable error that no retry clears (spec 9).
- `claude/practical-feynman-q0y1cn` (#152, a draft): a pull request's tests finish in five minutes (spec 10).
- `claude/affectionate-hopper-e054qu`: a review of #131.
- `research/reference-scale-20261212`: measurements at the reference scale (spec 9).
- `claude/vigilant-volta-x1u8a4`: a load test of the shell (spec 8).

## The ten in one table

| Spec | Written out | Built | Left |
|---|---|---|---|
| 1 MCP | ten specs, no plan | all ten | a session for a request; old text; gateway plan not ruled |
| 2 calls | yes | all | nothing of the plan |
| 3 ask | first part; second being written | first part | the second part |
| 4 session | yes | all | review findings; waiting jobs |
| 5 tools | yes, two plans | all but one part | server tools beneath `/mcp` |
| 6 programs | yes | nine parts | parts 8, 12, 14 and side specs |
| 7 history | yes; remainder on a branch | all twenty specs | six parts on that branch |
| 8 shell | yes | all landings | drafts outside 0.1.0 |
| 9 search, engines | being written | eight pull requests towards it | most of it |
| 10 release | being written | groundwork | most of it |

## One line

Eight of the ten are built in the main; what stands before 0.1.0 is the asking half of spec 3, a remainder of specs 6 and 7, and specs 9 and 10.
