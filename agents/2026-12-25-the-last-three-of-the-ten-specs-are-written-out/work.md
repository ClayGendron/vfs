# The last three of the ten specs are written out as plans and parts

Dated 2026-12-25, over `dev` at `0b0dbfda`. Nothing is built. This work wrote plans, specifications and reviews under `agents/`, with the probes that back their facts. It changed no file under `src/`, `tests/`, `crates/`, `documentation/` or `context/`, and it opened no pull request.

[The plan of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) names ten specs. Before this work seven of them were written out, and most of each is built. Three were not written out: the second half of spec 3, spec 9, and spec 10. [Where the ten stand](where-the-ten-stand.md) gives the state of each of the ten, read from `dev` on this day. This page says what was written for the three, how it was done, where each text stands after its reviews, and what is put for a ruling.

The one-line version: the three specs that had no plan now have four plans and 37 part specifications, each part reviewed twice and amended twice, and 55 choices of the plans wait for a ruling before a part is built.

## Terms

- *Written out*: a work directory that holds a `plan.md`, which cuts a spec into parts, and one `part-N-….md` for each part, each with a review file under `reviews/`. Specs 2, 4, 5 and 6 have this form, and it is the form followed here.
- *Round*: one review of a text by a reader that did not write it, and the amendment that answers it. No text here had more than two.
- *Hand-over sentence*: a sentence that one part needs another file to carry. The writer of one part edited no other file, so each such sentence was listed, and all were carried at the end.
- *Choice to confirm*: a point decided on the side that is additive or cheaper to reverse, and listed for a ruling, as [the spec template](../templates/spec.md) asks.

## What was written

| What is written out | Plan | Parts | Words of the plan | Words of the parts | Words of the reviews | Probe files |
|---|---|---|---|---|---|---|
| The second half of spec 3: a step that asks | [plan](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) | 9 | 10,103 | 88,344 | 55,902 | 121 |
| Spec 9, first half: search, grep and glob | [plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md) | 9 | 9,628 | 71,429 | 48,753 | 158 |
| Spec 9, second half: both engines at scale | [plan](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) | 9 | 8,596 | 78,163 | 53,362 | 171 |
| Spec 10: the surface, the docs and the release | [plan](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md) | 10 | 8,133 | 76,026 | 49,592 | 151 |

Part 1 of each plan is the plan itself, so the parts are numbered from 2. Spec 9 is written as two plans in two directories, because ranked search and the behaviour of the two engines share little code. That is a choice, and it is listed below.

## How it was done

1. **The ten were read first.** [Where the ten stand](where-the-ten-stand.md) records what each spec has on `dev`, which drafts opened since 2026-12-08 are in no plan, and which unmerged branches hold work that `dev` lacks.
2. **Each plan was written from the sources that the plan of 0.1.0 names for it, reviewed once, and amended.** All four reviews said "Not yet", with one to three Highs each. Every finding was taken in the amendment. A plan had one round and not two.
3. **Each part was written from its plan, reviewed, amended, reviewed again, and amended again.** Each review was made by a reader that had not written the text, from the files alone and never from a writer's summary, by the steps of the `spec_review` skill. A second review was held of every part, because every first review left a High or a Medium. No third review was held of any text.
4. **After the second amendment three things were done, with no review of them.** Each High and Medium of a second review was read against the amended text. The hand-over sentences were carried into the plans and the parts they name. The places where two parts then disagreed were settled, and each is listed below.
5. **Facts were run where they could be.** 601 probe files and their saved outputs stand beside the parts, and each claim about the tree is marked EXECUTED, READ or INFERRED. Postgres 16.16 with pgvector 0.8.0 ran on the machine. No other major version of Postgres was run, and no container could be started, so a fact about versions 15, 17, 18 or 19 is READ or stands under a part's "Not checked". The test suite, `scripts/ci.sh` and `scripts/docs.sh check` were not run, since nothing they read was changed.

The parts hold 313,962 words and their reviews 207,609.

## Where each part stands

Every first review said "Not yet". Of the 37 second reviews, 20 said "Fit to build" and 17 said "Not yet". A second review that said "Not yet" was answered by a second amendment and not by a third review, so those 17 parts stand on an amendment that no fresh reader has read. A second review that said "Fit to build" often left Lows, and those were amended too.

### The second half of spec 3: a step that asks

| Part | Round 1 | Round 2 | Review file |
|---|---|---|---|
| 2. [A question, an answer and a job are values that print, and a call is written down and read back](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-2-a-question-an-answer-and-a-job-are-values-that-print-and-a-call-is-written-down-and-read-back.md) | Not yet: 1 High, 2 Medium, 3 Low | Fit to build: 1 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-2-spec-review.md) |
| 3. [A job is a record in the root's database that one caller at a time may claim](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-3-a-job-is-a-record-in-the-roots-database-that-one-caller-at-a-time-may-claim.md) | Not yet: 1 High, 7 Low | Not yet: 1 High, 3 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-3-spec-review.md) |
| 4. [A policy that asks stops the call and stores it with its question and a preview](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-4-a-policy-that-asks-stops-the-call-and-stores-it-with-its-question-and-a-preview.md) | Not yet: 1 High, 3 Medium, 3 Low | Not yet: 1 Medium, 3 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-4-spec-review.md) |
| 5. [An answer carries the stored call out once, as its caller, in any process](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-5-an-answer-carries-the-stored-call-out-once-as-its-caller-in-any-process.md) | Not yet: 3 High, 3 Medium, 7 Low | Not yet: 2 Medium, 1 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-5-spec-review.md) |
| 6. [A session has policies of its own, and its jobs end with its turns](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-6-a-session-has-policies-of-its-own-and-its-jobs-end-with-its-turns.md) | Not yet: 1 High, 3 Medium, 3 Low | Not yet: 2 Medium | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-6-spec-review.md) |
| 7. [A line run again on its recorded replies does what it did, and says when it cannot](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-7-a-line-run-again-on-its-recorded-replies-does-what-it-did-and-says-when-it-cannot.md) | Not yet: 1 High, 5 Medium, 9 Low | Not yet: 1 Medium, 2 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-7-spec-review.md) |
| 8. [A line stops at the command that asks, and goes on from it](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-8-a-line-stops-at-the-command-that-asks-and-goes-on-from-it.md) | Not yet: 1 High, 4 Medium, 7 Low | Fit to build: 2 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-8-spec-review.md) |
| 9. [A tool and a connected server ask from inside a run](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-9-a-tool-and-a-connected-server-ask-from-inside-a-run.md) | Not yet: 1 High, 3 Medium, 6 Low | Not yet: 2 High, 2 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-9-spec-review.md) |
| 10. [Over MCP the question goes to the client, and the same call made again finishes](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/part-10-over-mcp-the-question-goes-to-the-client-and-the-same-call-made-again-finishes.md) | Not yet: 1 High, 3 Medium, 5 Low | Not yet: 1 Medium, 2 Low | [review](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/reviews/part-10-spec-review.md) |

The plan lists 13 choices to confirm, and its parts list 62 of their own.

What a second review that ended "Not yet" found, each answered in the second amendment and read against the amended text afterwards:

- Part 3: one High. A session's policy that judges only at a later stop was not recorded when a job stopped again, so the job could be answered without that policy. Decisions 2 and 11 now add the policy's name at each stop.
- Part 4: one Medium. A write that a policy makes for itself was counted as the running tool's own change, so a tool under a policy that logs and then asks could never be stopped. Decisions 6 and 12 leave a policy's own call out of what a running thing is told.
- Part 5: two Mediums. An answer recorded for one step outlived the versions it was given on, and a proof of rights that failed in passing on one mount of a batch spent the approval. Decision 12 drops an answer when its versions are replaced, and decisions 8 and 9 keep the approval where the failure may pass.
- Part 6: two Mediums. A replayed answer that left no stamp took the hold off a file the change had made, and a call that joined a job of another handle lost its own policies. Decision 8 keeps the stamps that hold a version, and decision 5 puts the names of a session's policies into the join.
- Part 7: one Medium. An open kept as bytes had no version, so an open cut in the middle could go on in another file's bytes. Decisions 4 and 7 keep the row's version and hash, or the body's own digest, with the first entry.
- Part 9: two Highs. A tool that changed could never be run by the same call, because the call joined the refused job, and a store that failed at the claim left a body free to run twice. Decision 9 puts the tool's fingerprint into the join, and decisions 2, 11 and 14 stop the run where the claim is not held.
- Part 10: one Medium. For a batch, the reply that leaves out the waiting job named one path and said nothing of the others. Decision 6 puts a fact on the whole call first.

### Spec 9, first half: search, grep and glob

| Part | Round 1 | Round 2 | Review file |
|---|---|---|---|
| 2. [The index of a mount is built with one call from either face](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) | Not yet: 3 Medium, 5 Low | Fit to build: 1 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-2-spec-review.md) |
| 3. [The embedder is named in one string and its vectors add no unrelated file](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) | Not yet: 1 High, 2 Medium, 6 Low | Fit to build: 1 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-3-spec-review.md) |
| 4. [The word ranking is exact and counts only what the caller can read now](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md) | Not yet: 4 Medium, 3 Low | Fit to build: 1 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-4-spec-review.md) |
| 5. [A search on Postgres does not depend on the planner's statistics](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-5-a-search-on-postgres-does-not-depend-on-the-planners-statistics.md) | Not yet: 1 High, 3 Medium, 3 Low | Not yet: 1 High, 2 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-5-spec-review.md) |
| 6. [A folder is read by its path range and a listed file by its path](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md) | Not yet: 3 High, 4 Medium, 5 Low | Not yet: 2 Medium | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-6-spec-review.md) |
| 7. [A search beneath a folder or over a list ranks what is inside it](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-7-a-search-beneath-a-folder-or-over-a-list-ranks-what-is-inside-it.md) | Not yet: 2 High, 4 Medium, 4 Low | Fit to build: 1 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-7-spec-review.md) |
| 8. [Grep reads a pattern as its matcher does and refuses one it cannot](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) | Not yet: 2 High, 2 Medium, 4 Low | Fit to build: 2 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-8-spec-review.md) |
| 9. [Grep and the index pass name a file they could not read and go on](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-9-grep-and-the-index-pass-name-a-file-they-could-not-read-and-go-on.md) | Not yet: 3 Medium, 4 Low | Fit to build: 1 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-9-spec-review.md) |
| 10. [Grep answers a page at a time and a shell line stops when its reader does](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-10-grep-answers-a-page-at-a-time-and-a-shell-line-stops-when-its-reader-does.md) | Not yet: 4 High, 4 Medium, 5 Low | Fit to build: 4 Low | [review](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/reviews/part-10-spec-review.md) |

The plan lists 12 choices to confirm, and its parts list 62 of their own.

What a second review that ended "Not yet" found, each answered in the second amendment and read against the amended text afterwards:

- Part 5: one High. The rung of a scope, chosen by a count taken without rights, changed the tier, the cut and the hits, so a caller with partial rights could learn how many hidden entries a scope holds. Decisions 6 and 7 give a partial caller the same window, cut and tier on either rung, and a prototype on SQLite showed the two answers equal.
- Part 6: two Mediums. A page of one folder's names read and sorted every match, and more than about 50 folders beside a floating glob were not walked. Decisions 7, 9 and 12 keep the head's span in a statement that stops at a limit, and write shared terms once.

### Spec 9, second half: both engines at scale

| Part | Round 1 | Round 2 | Review file |
|---|---|---|---|
| 2. [An error line and its flag agree about a retry, and a time carries its zone](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-2-an-error-line-and-its-flag-agree-about-a-retry-and-a-time-carries-its-zone.md) | Not yet: 3 High, 2 Medium, 3 Low | Fit to build: 1 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-2-spec-review.md) |
| 3. [Every failure to reach a database is a classified answer on both drivers](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-3-every-failure-to-reach-a-database-is-a-classified-answer-on-both-drivers.md) | Not yet: 4 Medium, 6 Low | Fit to build: 3 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-3-spec-review.md) |
| 4. [A change of stored format says which side is older, and a store can be migrated](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-4-a-change-of-stored-format-says-which-side-is-older-and-a-store-can-be-migrated.md) | Not yet: 1 Medium, 5 Low | Fit to build: 3 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-4-spec-review.md) |
| 5. [A call cancelled, closed or carried across a fork leaves nothing half done](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md) | Not yet: 1 High, 2 Medium, 8 Low | Fit to build: 1 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-5-spec-review.md) |
| 6. [A listing at a mount point answers as ls does and asks each mounted root once](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md) | Not yet: 1 High, 5 Medium, 8 Low | Not yet: 1 High, 2 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-6-spec-review.md) |
| 7. [A slow mount costs a call a set time and is named](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-7-a-slow-mount-costs-a-call-a-set-time-and-is-named.md) | Not yet: 1 High, 2 Medium, 4 Low | Not yet: 1 Medium, 2 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-7-spec-review.md) |
| 8. [A topology verb waits only for a verb on the same subtree](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md) | Not yet: 1 High, 2 Medium, 2 Low | Not yet: 2 Medium | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-8-spec-review.md) |
| 9. [Ten thousand moves or copies are bounded statements, and every verb has a pin](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-9-ten-thousand-moves-or-copies-are-bounded-statements-and-every-verb-has-a-pin.md) | Not yet: 2 High, 5 Medium, 4 Low | Not yet: 1 Medium, 1 Low | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-9-spec-review.md) |
| 10. [A tree costs what it returns, whatever was deleted and however deep](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-10-a-tree-costs-what-it-returns-whatever-was-deleted-and-however-deep.md) | Not yet: 1 High, 3 Medium, 4 Low | Not yet: 1 High, 1 Medium | [review](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/reviews/part-10-spec-review.md) |

The plan lists 16 choices to confirm, and its parts list 59 of their own.

What a second review that ended "Not yet" found, each answered in the second amendment and read against the amended text afterwards:

- Part 6: one High. A listing read to its end lost the rows of live mount points, because which points had been told was judged from one page's rows. Decisions 9, 11 and 14 keep one set of told points for the call, and a probe of 3,200 such listings over 800 random trees lost no row.
- Part 7: one Medium. A dead mount whose driver gives up inside the time limit was never marked, so every call over the tree went on waiting for it. Decision 7 marks it on those failures too, run over asyncpg and psycopg.
- Part 8: two Mediums. An edit waited behind a relabel step for a batch that never named its file, and a posture change beside batches that follow one another failed after four attempts. Both were answered by a change of design in decisions 9 and 14: the row locks are taken as `FOR NO KEY UPDATE`, and a relabel step runs at `READ COMMITTED`. A saved probe shows both faults before the change and neither after it.
- Part 9: one Medium. A move or a copy of one directory by a named caller cost a count more than today, and the count gave up the stop at the first refusal. Decisions 8 and 9 let the count stop where today's read stops.
- Part 10: one High and one Medium. A whole call read in pages of 10,000 read the same rows again on every page, and on Postgres a large page could read the whole of its window. Decisions 6 to 11 make a whole call one statement for each stream with no pages, and a prototype visited 48,001 rows for 48,041 where the pages had visited over 100,000.

### Spec 10: the surface, the docs and the release

| Part | Round 1 | Round 2 | Review file |
|---|---|---|---|
| 2. [A readable row reports its owner and nothing shows an entry's id](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-2-a-readable-row-reports-its-owner-and-nothing-shows-an-entrys-id.md) | Not yet: 1 High, 6 Low | Fit to build: 1 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-2-spec-review.md) |
| 3. [A principal has an optional display name, a sentence prints it, and every record keeps the id](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-3-a-principal-has-an-optional-display-name-and-a-reply-prints-it.md) | Not yet: 2 Medium, 5 Low | Fit to build | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-3-spec-review.md) |
| 4. [Every op sits in one group in one order, and a storage implements small families and is mounted with `stat`, `ls` and `read` alone](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-4-every-op-sits-in-one-group-and-a-storage-implements-small-families.md) | Not yet: 2 Medium, 3 Low | Fit to build: 2 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-4-spec-review.md) |
| 5. [A wrong argument or keyword is refused and an answer prints what was asked](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-5-a-wrong-argument-or-keyword-is-refused-and-an-answer-prints-what-was-asked.md) | Not yet: 1 High, 1 Medium, 5 Low | Fit to build: 2 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-5-spec-review.md) |
| 6. [One checked page names every public name, and a second page says what a patch release may change](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md) | Not yet: 1 High, 4 Medium, 4 Low | Not yet: 2 Medium, 3 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-6-spec-review.md) |
| 7. [Every page and example runs or says why not, and the older docs tree is gone](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-7-every-page-and-example-runs-or-says-why-not-and-the-older-docs-tree-is-gone.md) | Not yet: 5 Medium, 6 Low | Fit to build: 2 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-7-spec-review.md) |
| 8. [The missing pages exist and every exported name has a docstring](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-8-the-missing-pages-exist-and-every-exported-name-has-a-docstring.md) | Not yet: 5 Medium, 6 Low | Fit to build: 1 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-8-spec-review.md) |
| 9. [A threat model and a disclosure policy exist and no log record holds a secret](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-9-a-threat-model-and-a-disclosure-policy-exist-and-no-log-record-holds-a-secret.md) | Not yet: 4 Medium, 3 Low | Not yet: 1 Medium, 2 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-9-spec-review.md) |
| 10. [The README, the standing pages and the old specs say what is ruled and built](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-10-the-readme-the-standing-pages-and-the-old-specs-say-what-is-ruled-and-built.md) | Not yet: 1 High, 3 Medium, 6 Low | Not yet: 1 Medium, 2 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-10-spec-review.md) |
| 11. [A wheel is proven on Postgres before it is published and again from the index](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/part-11-a-wheel-is-proven-on-postgres-before-it-is-published-and-again-from-the-index.md) | Not yet: 1 High, 3 Medium, 6 Low | Fit to build: 1 Low | [review](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/reviews/part-11-spec-review.md) |

The plan lists 14 choices to confirm, and its parts list 64 of their own.

What a second review that ended "Not yet" found, each answered in the second amendment and read against the amended text afterwards:

- Part 6: two Mediums. A default held by a named constant, such as a retention time of 365 days, could change with no line of the page changed, and a patch release could send a host's storage a value it had never seen. Decision 6 follows a constant to its value, and decisions 13 to 15 count such a value as asking more of a host.
- Part 9: one Medium. The logging page's own block, run by the test that runs every page, left nine library loggers quiet for the rest of the process and broke a standing test. Decision 11 saves and restores the levels around every page that is run.
- Part 10: one Medium. The rule that chose the README's sentence on a bad argument could choose a false one. Decision 4 now always writes the narrower sentence, which a probe over the arguments of all 28 verbs holds true.

## Settled after the second round, with no review

Each of these is an edit made once the reviews were over. Where it changed a part, a dated line at the foot of that part's review file says so.

- **A step that asks, part 3.** `JobWork.replaces_journal`, its `ValueError` and its test were taken out. Part 3 kept the flag for part 7, and part 7 as amended gives the journal's encoding a cut of its own, so nothing would have used it.
- **A step that asks, part 9.** The refusal for a process that does not hold a tool no longer says `resume where it is installed`. An agent reads that refusal over MCP, and the plan rules that text an agent reads never invites it to resume.
- **A step that asks, part 10.** One bullet and one test were added to decision 6. A tool that changed after a stop answers `vfs.conflict` with its job still waiting, and the client would have been asked the same question three times. Such a refusal is now sent without the job and is not asked about.
- **A step that asks, the plan.** Three more sentences say what [spec 6's part 14](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-14-a-program-that-needs-an-approval-is-stopped-asked-about-and-continues.md) must hold when it is revised. That part is not edited here.
- **The surface, parts 3, 6, 7 and 11.** Five sentences that quoted the plan's earlier text were brought into line with the plan as corrected.
- **The surface, the plan.** One row lists the public names that the first half of spec 9 adds, beside the row for the second half.
- **Search, the plan.** The ruling on how deep a search goes now says that a deeper probe starts only in the first half of the call's time, as part 7 decides.
- **The engines, part 4.** Two sentences were added to the account of `migrate`. Part 3 claims a shared-memory database in `_first_touch`, and `migrate` proves the database without a first touch, so it made no claim. It now makes the same one.
- **Search, parts 4 and 9.** One bullet and one clause say how each meets a part of the engines' plan: the side of the visible set that the engines' part 10 leaves as it is, and the names the engines' part 5 gives the three steps of a slice.
- **Every review file.** Two headings were brought to the wording of [the review template](../templates/review.md), and phrases that named the writer of a spec now name the spec. No finding, verdict or disposition was changed.

## Handed over and not carried

A sentence is listed here where the file it names has decided otherwise, or is outside this work.

- **To the surface's part 10, from its parts 2, 4, 6 and 8: five sentences.** They ask the README to list the storage families, the roadmap's lines for K9, X3 and X4 to be edited, the head of the derived-verbs spec to say that its choices are ruled, and `AGENTS.md` to name the command that writes the surface page. Part 10 decides that the README lists no families, that the roadmap gets one dated note at its head and no other edit, that a spec that is not built gets no sentence, and that it changes one section of `AGENTS.md`. Part 10 stands. The record that the derived-verbs choices are ruled is part 4's decision 15.
- **To a step that asks, part 4, from part 3: the words for a call whose job is being carried on.** The handed sentence told the caller to resume the job once its lease has ended. An agent reads those words. Part 4's words stand: `the same call is being carried on; send it again shortly`. Where the process that carried the job on has died, they are not exact, and a host ends such a job from its own code, as part 10's decision 6 says.
- **To a step that asks, part 5, from part 10: what a second claim answers when a storage is away.** The handed sentence would change what a row of part 5's decision 9 answers. The case stays under part 10's "Not checked".
- **To search, part 7, from part 5: that no field follows the rung of a scope.** Part 7 chooses the rung by the entries the caller may read and lists part 5's rule among the decisions it reverses, so nothing is open.
- **To `context/standards/roadmap.md`, story E4, from search's part 5.** The roadmap is not edited by this work. The surface's part 10 puts a note at its head that the ten specs supersede it.
- **To `documentation/maintainers/kernel-store.md`, from a step that asks, part 3.** The count of destroyers is corrected by part 3's own docs change when it is built.
- **To the engines' part 10, from search's part 4: that `_visible_corpus` passes the live side.** Part 10 keeps `"both"`, which is today's set, because a side on one of the two functions that count would let them count different sets. Search's part 4 takes deleted files out of a partial caller's counts by a term of its own in both functions, so the two compose.
- **To pull request 140, from the engines' part 4.** Its branch holds a format number that `dev` gives to other tables. Whichever of the two lands second takes the next free number. The engines' plan says so, and the pull request is not edited.

## Put for a ruling

Nothing here was asked while the work ran. Each point was decided on the side that is cheaper to reverse, and each waits for a ruling before the part that rests on it is built.

### The scope of this work

1. **Specifications only, or the build as well.** This work wrote specifications and built no code. The other reading is that the three specs were to be built. Taken: specifications only, because a part is built from a ruled spec, and 55 choices of the plans are not ruled.
2. **A plan and its parts, or single specs.** Specs 2, 4, 5 and 6 are a plan with parts, and spec 1 is ten single specs with no plan. Taken: a plan with parts.
3. **Spec 9 as one plan or two.** Taken: two, built side by side. Both plans list it as their own choice.
4. **How much a part holds.** A part here runs to between 5,000 and 12,000 words, with its probes. The parts of spec 6 are of that size. If a shorter form is wanted, the decisions and the tests of each part are what a builder needs, and the rest is evidence.

### The choices of the plans

Each plan lists its choices under "Choices to confirm", with both sides and the reason for the side taken: [a step that asks](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md), [search](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md), [the engines](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) and [the surface](../2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/plan.md). There are 55 in all. Each part lists its own under the same heading, 247 in all, and most of those are small. The ones below are the hardest to reverse once 0.1.0 is tagged, because each fixes a public name, a stored table, or a promise of the release.

A step that asks:

- A resumed call is the call made again, and not the stored step dispatched (choice 5).
- Who answered is kept with the job, for 7 days after it stops, and not in the call log for a year (choice 6). A deployment that must prove its approvals needs the other side.
- A client of an MCP revision before 2026-07-28 is not asked (choice 9).
- A line, a tool or a program whose resume died is ended in doubt and never run again (choice 13).

Search:

- Which statistics a caller with partial rights is scored under, and whether the path-ordered numbering of pull request 140 is in 0.1.0 (choice 1). Several parts are built after that pull request is merged or closed.
- The default local embedder is potion (choice 2).
- `grep` gains the public arguments `after` and `limit` (choice 8).
- A store embedded by a hash never answers a file that shares no word with the query (choice 4).

The engines:

- A mount has a time limit of 30 seconds when none is given (choices 2 and 3).
- An error's line follows its retry flag, which reverses an archived rule (choice 6), and three child kinds of `vfs.unavailable` are added before the names freeze (choice 7).
- A call whose connection was cut before its commit is run once more by vfs (choice 9).
- The stored `depth` column is in 0.1.0 (choice 12), and `migrate()` with a registry of steps ships with it (choice 5).
- A transaction pooler in front of Postgres is not served in 0.1.0 (choice 14).

The surface:

- No row shows `entry_id`, which reverses the roadmap's K9 (choice 1).
- The dated freeze is replaced by one generated page and the rule that 0.1.x adds and never renames or removes (choice 2), and 0.1.x may not change the stored format (choice 3).
- The smallest storage has `stat`, `ls` and `read`, and not `tree` (choice 4).
- The roadmap gets a note that the ten specs supersede it, and its text is left (choice 7).
- The ten documented tables are part of the surface (choice 14).
- The classifier of 0.1.0 is Beta (choice 11), and the 0.0.x releases on the index are left as they are (choice 9).

### What the reading of the ten found

5. **The rest of spec 7 is written out only on an unmerged branch.** `origin/a-files-history-is-complete-and-a-write-is-safe` holds a seven-part plan for it, reviewed "Fit to build". `dev` does not hold it. It is not written out again here. Put for a ruling: whether that branch's plan is the one to build.
6. **About forty drafts opened since 2026-12-08 are in no plan.** [Where the ten stand](where-the-ten-stand.md) lists them under "List a". The four plans take in those that their sources name, and each plan says which. The rest are not placed inside or outside 0.1.0 by this work.
7. **Pull request 140 is open, and three plans meet it.** The surface's part 4 changes the same files and is built after it. Search's choice 1 turns on it. It and the engines' part 10 each take the next free number of the stored format. Put for a ruling: merge it or close it before those parts are built.
8. **Spec 6's part 14 needs a revision before it is built.** The plan for a step that asks says what it must hold, under "Outside this work".
9. **State lines at the head of older specs are not to be trusted.** Several say "nothing is built" of work that is on `dev`. The surface's part 10 corrects them.

### Acts that only a person can make

10. Private vulnerability reporting is off on the repository on this day (READ, the surface's part 9). `SECURITY.md` as specified points to it, so it is turned on before part 9 is merged.
11. The older site on GitHub Pages is taken down in the repository's settings after the surface's part 7 removes its workflow.
12. The 0.0.x releases on the index are yanked or left. The surface's plan leaves them and corrects the README, which says they are yanked.

### The order of building

13. Each plan gives its own order under "The order, and what waits on what". Across the plans, three waits were found: the surface's part 4 after pull request 140, the surface's part 8 after search's part 2, and spec 6's part 14 after parts 5 and 8 of a step that asks. The four plans are otherwise independent, and no order among them is fixed here. The surface's part 11 is the release and lands last of all.

## What this work did not do

- It built nothing, ran no gate, and opened no pull request.
- It held no third review. The 17 parts whose second review said "Not yet" were amended and then read against that review, and no fresh reader has read those amendments. The edits listed under "Settled after the second round" are in the same state. Two of those amendments changed a design and not a sentence: the engines' part 8, whose row locks changed their level and whose relabel step changed its isolation, and the engines' part 10, whose whole call became one statement with no pages. Each has a saved probe that shows the fault and its cure, and each is the first to read again before it is built. The review of a part's build reads the spec with the diff, and is the next reader of each.
- It ran no Postgres but 16, and did not build the docs site.
- It edited no spec written before this day. What an older spec must change is said in the plan that needs it.
