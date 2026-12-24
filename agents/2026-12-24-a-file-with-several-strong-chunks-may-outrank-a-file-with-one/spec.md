# A file with several strong chunks may outrank a file with one

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It was checked against the branch of [a pending file is narrowed by its signature and ranked by its chunks](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md) at `fc3fcf1a`. It serves no roadmap story. It records a finding of [study 02](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/studies/02-what-lifting-the-cap-does-in-vfs.md), section 5, that the work it was made for does not act on.

## The outcome wanted

If evidence on more than one corpus shows it, a file that answers a query in several places ranks above a file that answers it as well in one place only. If the evidence does not show it, the rule stays as it is and this draft is closed with the numbers.

## Builds on

- [A file in a search answer carries every chunk the ranking holds](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/spec.md), specified and not built. Its decision 1 lets the lexical leg keep every chunk it ranked, which any rule that reads a second chunk needs. Its decision 4 keeps a file's score its best chunk's.
- The ranking harness, built on `dev`: `tests/ranking/`, with its golden set and its floors.

## Terms

- **Best-chunk rule**: a file's score is its best chunk's score. `MaxP` in `src/vfs/storage/ranking.py:217` names it.
- **Falling share**: the best chunk's score, plus a half of the second's, a quarter of the third's, and so on.
- **nDCG@10**: how well the first ten results match graded judgements, from 0 to 1.

## What the code does today

- Each leg gives a file its best chunk's score (`src/vfs/storage/backends/database/search.py:595`, `:712`, `:885`). The legs are then fused, a file at a time (`:927`).
- A file with one strong chunk and a file with six equally strong ones score the same, and the path breaks the tie.

## The problem

Study 02, section 5, scored the golden set under other rules: 40 queries, 200 documents, 1,540 chunks, the lexical leg alone.

| Rule | nDCG@10 |
|---|---:|
| Best chunk, as today | 0.7589 |
| Best two, summed | 0.7770 |
| Best three, summed | 0.7648 |
| Best five, summed | 0.7474 |
| All chunks, summed | 0.6269 |
| Best, with a falling share of the next | 0.7775 |

The falling share gained 0.019, and the harness's own paired test marked the gain significant. It is still too little to act on: 40 queries over one small corpus of the project's own documents. The table also shows the danger. Each chunk counted in full past the second lowers the result, because long files gain by their length.

Published work agrees that the best chunk is hard to beat ([study 01](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/studies/01-how-other-systems-return-several-passages-of-one-document.md), section 7).

## Choices this leaves

- **What would decide it.** The BEIR sets the harness can fetch, with many more queries, under the harness's paired test. A gain on one set and a loss on another is a reason to stop.
- **Which rule.** Best two summed and the falling share were within 0.001 of each other. The falling share has no cliff at a second chunk; the sum of two is simpler to state.
- **Where it applies.** To each leg before fusion, where scores are on the leg's own scale, or after it. A cosine is never near zero, so a share of the next chunks' cosines rewards any long file.
- **How a caller sees it.** A second aggregate beside `MaxP`, declared by a mount, leaves the default as it is while evidence is gathered.
- **The merge.** It scores a file by its best region too (`src/vfs/rerank.py:129`), so a mount's rule and the merge's could disagree.

## Tests

Written before the code. Counts and states, never clocks.

- Under the rule, of two files with an equal best chunk the one with a strong second ranks first.
- A file with one strong chunk ranks above a file with many weak ones, at a length of 1,000 chunks.
- The harness records the rule as an arm of its own beside the floors, and the default's pins do not change.

## Not checked

- The vector leg, both legs together, and the merge, under any of these rules.
- Any corpus but the golden set.
- Whether the gain holds for documents of another kind or length.

## One line

Counting a falling share of a file's next chunks gained 0.019 nDCG@10 on 40 queries, which is a reason to measure it on more and not yet a reason to change the order.
