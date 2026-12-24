# Touching regions of one file are joined into one span

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It was checked against the branch of [a pending file is narrowed by its signature and ranked by its chunks](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md) at `fc3fcf1a`. It serves no roadmap story. It records a finding of [study 02](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/studies/02-what-lifting-the-cap-does-in-vfs.md), section 6, that the work it was made for does not act on.

## The outcome wanted

When two ranked chunks of a file follow each other in its text, a reader of a `search` answer sees one span of lines and not two regions side by side. An answer says the same thing in fewer regions, and an agent's reply has room for more files or more of each file.

## Builds on

- [A file in a search answer carries every chunk the ranking holds](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/spec.md), specified and not built. It waits for it: with three regions a file there is little to join. It relies on that spec's decision 3, the law of the cut, decision 6, the count, and decision 10, which keeps a region to one chunk.

## Terms

- **Region**: one ranked chunk as a hit carries it, with its lines, score, text and preview.
- **Touching**: the second region starts no later than the line after the first ends.
- **Span**: the lines a run of touching regions covers together.

## What the code does today

- A region is one chunk with that chunk's score (`src/vfs/storage/backends/database/search.py:993`).
- Chunks of a file do not overlap in text. Two may share a line when a line was cut.
- The merge of several mounts scores each region's text as one document against the corpus's average chunk length (`src/vfs/rerank.py:320`).

## The problem

Each fact is from study 02, section 6, over 100 queries at limit 10 with no cap on a file's chunks.

- With the lexical leg, 7,815 regions held 4,225 touching pairs and would join to 3,590 spans, 54 per cent fewer.
- With both legs, 6,757 regions held 3,137 pairs and would join to 3,620 spans, 46 per cent fewer.
- That is about 3.6 spans a file.
- With three regions a file the saving is smaller: 2,590 to 2,037, and 2,611 to 2,176.

Joining does not bound an answer. A file whose every chunk ranks joins to one span of up to 2 MiB. A total is still needed.

These counts are without the total of the work above. Under it fewer regions are kept, so fewer touch, and the saving is not known.

## Choices this leaves

- **Where to join.** In the model, so every caller sees spans; or in the renderer alone, so the rows keep one region a chunk and only the text is shorter. The second leaves the merge, the count and the law as they are. The structured rows of a reply would then not match its text region for region.
- **A span's score.** The best of its parts is what the systems studied use ([study 01](../2026-12-24-a-file-in-a-search-answer-carries-every-chunk-the-ranking-holds/studies/01-how-other-systems-return-several-passages-of-one-document.md), section 8). A merge would then score a long span as one document and mark it down for its length.
- **What the count counts.** Chunks or spans, and the total likewise.
- **A span's preview.** One excerpt for the span saves the most text and may hide a second good match. One for each part saves only the locator lines.

## Tests

Written before the code. Counts and states, never clocks.

- Two touching regions come back as one span with the first's start and the second's end, and no line is repeated.
- Two regions with a line between them stay two.
- A span's score is its best part's, and spans of a file are best first.
- The order of files is the same with joining and without it, on one mount and after a merge.
- The number of files in a reply is never lower with joining than without it.

## Not checked

- The saving under a total of six regions a file asked for.
- How much of a reply's text joining saves, as against its count of regions.
- Whether readers or agents use a joined span better than two regions.

## One line

About half the regions of an uncapped answer touch another of the same file, and joining them is worth its own design because a span has no score of its own.
