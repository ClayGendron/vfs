# Brief: a file in a search answer carries every chunk the ranking holds

Written on 2026-12-24. The work is built on the branch of [a pending file is narrowed by its signature and ranked by its chunks](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md), which is not yet merged to `dev`; its pull request is stacked on that one.

## The request

`search` scores every chunk and then groups the chunks by file. A file's score is its best chunk's, and a file carries at most its three best chunks as regions. The request: keep the grouping by file, and remove the cap on how many chunks one file carries. A file with five chunks among the best carries all five.

## The rulings

- The answer stays one row a file. Rows of chunks were offered and not chosen.
- No cap for each file on its chunks.
- The work is researched before it is built.
- It lands as a pull request of its own, stacked on the pull request of the pending-file row.

## What is known before the research

- The cap is `TOP_CHUNKS = 3` in `src/vfs/storage/ranking.py`. It is applied twice: where the lexical leg resolves chunks to entries (`_entries_for_chunks` in `src/vfs/storage/backends/database/search.py`, the constant itself), and where the answer is assembled (`ranker.aggregate.chunks_per_entry`, a `MaxP` whose default is the constant). The vector leg keeps every chunk it ranked.
- The lexical leg scores a depth of `FUSION_K = 1000` chunks a query, and four times that on the wide rung's second probe. The vector leg fetches ten chunks for each entry asked for and never fewer than a hundred.
- A region carries its chunk's line bounds and text. A chunk is at most 2,048 characters.
- A pending file answers as one region of the whole document, and has no chunk rows.

## What the research must settle

1. What bounds an answer once the cap for each file is gone: the number of regions, the bytes of their text, the statements that fetch them, and what an agent reads through the MCP reply. The worst case and the ordinary case, counted.
2. What other retrieval systems do when several passages of one document rank: what they return, how they bound it, and what they let a caller set.
3. Whether a file's score should stay its best chunk's once it carries many. The request does not ask for a change; the research says what is known.
4. What happens to a pending file, which has no chunk rows.
5. What the tests, the docs and the public surface (`MaxP`, `TOP_CHUNKS`, the `regions` field) say today, and so what changes.
