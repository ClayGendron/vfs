# A file in a search answer carries every chunk the ranking holds, under one total for the answer

A draft, written on 2026-12-24. It was revised the same day after [its review](reviews/2026-12-24-spec-review.md), whose eight findings are answered below. It is built on its branch, and [As built](#as-built) holds where the build departed and what it measured. The draft was checked against the branch of [a pending file is narrowed by its signature and ranked by its chunks](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md) at `fc3fcf1a`, which holds all of `dev` at `58652417`. It serves no roadmap story. It answers [the brief](brief.md) and rests on two studies: [study 01](studies/01-how-other-systems-return-several-passages-of-one-document.md), how other systems return several passages of one document, and [study 02](studies/02-what-lifting-the-cap-does-in-vfs.md), what lifting the cap does in vfs.

## The outcome wanted

A `search` still answers one row a file, in the order it answers today. What a row carries changes.

- A file whose five chunks are among the best carries all five. No number of chunks is set for each file.
- An answer stays bounded. An answer of `limit` files carries at most six times `limit` chunks, whichever files they are in, and every file keeps its best one.
- A hit says how many of its file's chunks the ranking held, so a caller can see that some were left out.
- A file written a moment ago carries its ranked chunks as an indexed file does, not one region over the whole body.
- An agent's reply loses regions before it loses a file.

It is seen in counted tests: regions in an answer, chunk texts read, and files in a reply.

## Builds on

- The branch of the pending-file row, open as pull request #149 and not merged. This work is stacked on it and lands after it. It relies on that spec's words of a pending file, one document a chunk, and on its rule that words are valid only while they name the text the entry holds.
- The ranker and its aggregate, built on `dev`: `src/vfs/storage/ranking.py`.
- The search assembly, built on `dev`: `src/vfs/storage/backends/database/search.py`.
- The merge of several mounts, built on `dev`: `src/vfs/rerank.py`.
- The fitting of a reply, built on `dev`: `src/vfs/results/render.py`, `src/vfs/mcp/reply.py`.

Two drafts name the same files. [The row model builds every stored row](../2026-12-23-the-row-model-builds-every-stored-row/spec.md) rewrites how `_observe` builds a hit, and changes `entry.py`; whichever lands second takes the other's shape. [A partial caller's search counts only the text an entry holds now](../2026-12-23-a-partial-callers-search-counts-only-the-text-an-entry-holds-now/spec.md) changes `lexical.py`, and neither waits for the other.

## Terms

- **Chunk**: the piece of a file that is scored, at most 2,048 characters.
- **Region**: a chunk as a hit carries it, a `SearchRegion`: line bounds, score, text and preview. A **whole-document region** covers a whole body and has no text of its own.
- **Leg**: one way of scoring, by words (lexical) or by vectors.
- **Ranking depth**: the number of chunks a leg scores and keeps for one call.
- **Shown score**: a chunk's score as its region shows it, on the scale of the answer's file scores.
- **The total**: the most regions one answer may carry.
- **The law of the cut**: the rule that says which regions the total keeps, decision 3.
- **Pending file**: a live file no index segment holds. Its **words** are its terms counted a chunk at a time, stored when it was written.
- **Plain splitter**: `split_with_line_ranges` in `src/vfs/models/chunking.py:230`, which cuts on blank lines, lines and spaces and reads no grammar.
- **Place**: a chunk's number within its file, from 0.

## What the code does today

- `TOP_CHUNKS = 3` (`ranking.py:66`) is applied twice. The lexical leg stops keeping an entry's chunks at the constant (`search.py:596`). The assembly cuts to the mount's own setting (`search.py:502` to `505`). The vector leg keeps every chunk it ranked (`search.py:715`).
- So `MaxP(5)` on a mount with no vectors carries 3: the setting is read after the constant has cut (study 02, section 2).
- The texts of all of an answer's fused chunks are read before the cut (`search.py:485` to `487`). At limit 1,000 with both legs one call read 5,330 texts, 10.48 MB, to carry 30 KB (study 02, section 3).
- A pending file answers as one whole-document region. `_overlay_hits` keeps the best score alone, with the chunk id -1 (`search.py:885`), and three sites read an id below zero as "whole document" (`search.py:489`, `:983`, `:1017`).
- A pending body that is not UTF-8 raises `UnicodeDecodeError` out of `search`: `_overlay_bodies` and `_overlay` decode through `_text`, which refuses such bytes (`search.py:874`, `:807`; run for the review, its probe 2).
- The merge scores each region again and does not sort them (`rerank.py:349` to `353`).
- A reply keeps whole hits or drops them (`render.py`, `_WireFitter`, `cut_body(..., whole_blocks=True)`).
- `SearchRegion`'s docstring says the best region carries the entry's score (`entry.py:488`). With both legs that held for 519 of 1,000 files (study 02, section 5).

## The problem

The cap hides what the ranking found. About 60 per cent of the files in ordinary answers have more than three ranked chunks (study 02, section 4), and the fourth is dropped however well it scored.

Lifting the cap and doing nothing else is not safe. Only the ranking depth would then bound an answer. Five files of 2 MiB gave 4,000 regions and 7.91 MB, and the agent's reply held none of the five files (study 02, section 3). Ordinary answers lose files too: 127 of 1,000 with the lexical leg and 74 of 1,000 with both (study 02, section 4).

The multiplier is per verb call. `search` is under a tenth of 150,000 calls a day, so under 15,000 a day, and a read must cost in proportion to what it returns.

## The surface, before and after

| | Before | After |
|---|---|---|
| `MaxP` | `MaxP(chunks_per_entry: int = 3)` | `MaxP(chunks_per_entry: int \| None = None)` |
| `repr(MaxP())` | `MaxP(chunks_per_entry=3)` | `MaxP(chunks_per_entry=None)` |
| `SearchHit` | `score`, `regions` | `score`, `regions`, `region_count: int \| None = None` |
| `SearchRegion` | fields as they are | the same fields; the docstring is corrected |
| A pending file with words | one region, `content` is `None` | its ranked chunks, each with bounds, `content` and preview |
| A hit's header line | `/docs/b.md  #1` | `/docs/b.md  #1  regions=5/12`, only when 12 is more than 5 |

One answer to `lantern`, as text, before. The scores and lines illustrate the shape and were not run.

```text
/docs/b.md  #1
/docs/b.md:40-71
> the **lantern** room
/docs/b.md:1-39
> a **lantern** is lit
/docs/b.md:120-150
> each **lantern** has a number
/docs/a.md  #2
/docs/a.md:1-12
> one **lantern**
```

The same answer after. File b has twelve ranked chunks and the total kept five of them.

```text
/docs/b.md  #1  regions=5/12
/docs/b.md:40-71
> the **lantern** room
/docs/b.md:1-39
> a **lantern** is lit
/docs/b.md:120-150
> each **lantern** has a number
/docs/b.md:72-119
> trim the **lantern** at dusk
/docs/b.md:151-180
> the last **lantern**
/docs/a.md  #2
/docs/a.md:1-12
> one **lantern**
```

## Architecture

The tree holds no architecture page for `search`, so the diagram lives here. Solid boxes are built and change in place. Dashed boxes are planned by this spec.

```mermaid
flowchart TD
    legs["Lexical and vector legs: every chunk ranked"] --> fuse["_fuse and _order: files by best chunk"]
    overlay["Overlay: every chunk of a pending file, by place"] --> fuse
    maxp["MaxP: chunks_per_entry"] --> law
    factor["CHUNK_FACTOR times the limit"] --> law
    fuse --> law["chunks_within: the law of the cut"]
    law --> texts["_chunk_texts: the kept rows only"]
    law --> pieces["_pending_pieces: hash, then plain splitter"]
    texts --> observe["_observe: SearchHit with region_count"]
    pieces --> observe
    observe --> merge["merge_ranked: rescore, sort, cut"]
    law --> merge
    observe --> reply["_project_rows: shorten, then fit"]
    merge --> reply
    law --> reply
    classDef planned stroke-dasharray: 6 4
    class law,pieces,factor planned
```

It composes the Entry and Mount primitives. It adds no table, no column and no statement.

## Decisions

### 1. No cap for each file is set by default

`MaxP.__init__` (`ranking.py:222`) takes `chunks_per_entry: int | None = None`. `None` sets no number for a file. A mount may still declare one, and a value below 1 is refused with `ValueError` as today. `TOP_CHUNKS` is removed. The lexical leg appends every chunk it ranked (`search.py:596` loses its condition, and the docstring at `search.py:551` its mention). The declared setting is then the only cut for each file, applied once, where the total is.

Reason: the ruling is that a file with five of the best chunks carries five. Keeping the setting as an option follows prior art, where a number for each file is the caller's tool for variety: Gemini CLI has exactly this pair, a total of 100 and an optional number a file that is unset (study 01, section 5.3). The change also repairs `MaxP(5)`, which carries 3 on a lexical mount.

Not chosen: a higher default cap. Any number for each file still drops a chunk that outranks one it keeps in another file.

### 2. One total bounds the answer and follows the limit

An answer asked for `limit` files carries at most `CHUNK_FACTOR × limit` regions, 60 at the default limit of 10. The total is a module constant, `CHUNK_FACTOR: Final = 6` in `ranking.py` where `TOP_CHUNKS` stood, and no setting of a mount. It is not in `__all__`, as `TOP_CHUNKS` was not. The total comes from the limit asked for and not from the files found.

It is not a cap for each file: at limit 10 one file may hold 51 of the 60.

Reason: every system studied that drops the cap for each file keeps a total (study 01, sections 1 and 5). Applied to 100 ordinary answers, totals of 50 and of 64 lost no file from a reply and a total of 100 lost 77 and 45 of 1,000 (study 02, section 9). Every file needs its best region, so a constant cannot serve every limit; the total must follow it.

The name: in this code a budget is a whole amount (`SCAN_TIER_BUDGET`, `membership_budget`), so a budget of 6 would read as six chunks in all. A number that multiplies the limit is a factor (`VECTOR_DEPTH_FACTOR`, `search.py:172`).

Not chosen: a keyword of `MaxP` for the factor. No ruling asks for it, the merge would ignore it since a file system holds no ranker, and the bound of an answer would then depend on how many mounts were asked.

Not chosen: a total of bytes, since a chunk's size is not known until it is read and 128 KiB still lost files; and a total of drawn characters, which ties the storage to one renderer (study 02, section 9).

### 3. The law of the cut

Three rules, in this order.

1. A declared `chunks_per_entry` keeps that many of each file's best chunks.
2. Every file keeps its best chunk.
3. What is left of the total goes to the remaining chunks with the highest shown scores in the whole answer. Equal scores go to the file ranked higher, then to the chunk earlier in its file's own best-first order.

So, with no `chunks_per_entry` declared, no region left out has a higher shown score than a kept region that is not its file's best.

One function holds it, in `ranking.py` under a banner of its own: `chunks_within(scores: Sequence[Sequence[float]], total: int) -> list[int]`. Each inner sequence is one file's shown scores, best first, and the files are in answer order. It returns how many each file keeps. A count is enough, because each file's list is best first, so what is kept is always its first chunks. A score that is not a number ranks below every number. When all fit it returns every length and sorts nothing. When the files with a chunk outnumber *total*, each keeps one.

The storage calls it straight after `ordered` is settled and before `wanted` is built (`search.py:484` and `485`). The shown scores are worked out there, by the ratio `_observe` uses today (`search.py:1013` to `1016`), and handed on to `_observe`, so a score is worked out once. Only kept chunks have their texts read, their previews cut and their regions built.

Reason: the best chunk of each file is what put the file in the answer, so an answer without it does not explain itself. Past that, the highest score wins, which is the ruling. Cutting on scores alone bounds the rows, the bytes and the previews together, and also ends the reading of texts no region carries.

Two results are accepted. The lowest file of the whole candidate union has a shown score of 0, because `_order` scales by the union's range (`search.py:968`); all its regions show 0, and it keeps only its best when the total binds. And a file that answers whole after the cut, because a chunk was gone or a body had changed, frees places that are not handed out again; handing them out would need a second read.

Not chosen: spending the total from the first file down, as zoekt does with its match limit. The first file can take all of it: 50 of 50 went to one file (study 01, section 5.1). No system studied reserves each file's best and then spends by global rank, so this law is vfs's own (study 01, section 8).

### 4. A file's score stays its best chunk's

`_fuse`, `_order` and each leg's score are unchanged. On one mount the order and the scores of files are what they were: 100 of 100 queries were equal with the cap lifted (study 02, section 5).

Reason: the best chunk is the rule with the strongest record in the studies read (study 01, section 7). The sum of all a file's chunks was measured here and ranked worse: nDCG@10 of 0.627 against 0.759, since a long file then wins by its length (study 02, section 5).

Not chosen: the best chunk plus a falling share of the next ones. It gained 0.019 on 40 queries, too little evidence to change the order for. It is [a draft of its own](../2026-12-24-a-file-with-several-strong-chunks-may-outrank-a-file-with-one/spec.md).

### 5. Regions stay best first, after a merge too

`_scaled_rows` (`rerank.py:341`) sorts each row's regions by the score the stages gave them, highest first, ties in the order the mount gave. `merge_ranked` then trims to the limit and applies `chunks_within` to the rows that are left, on the merged shown scores, at `CHUNK_FACTOR × limit`.

The one constant serves the storage and the merge, so an answer has one bound however many mounts gave it.

`_sole_answer` applies the same cut as the merge, always. An answer that was asked for the limit already holds the law, so the cut changes nothing there. An answer that was asked for the depth, three times the limit (`base.py:5528`), can hold three times the total, and the cut brings it to the bound. The merge cannot tell the two apart and has no need to: `_grep_dispatches` counts the mounts that may answer and then sends no call to one whose set of paths is empty, so a lone answer asked for the depth can arrive with no other beside it (the review's probe 4).

Reason for the order: a hit's contract is best first, and a cut that keeps a file's first regions is right only on a sorted list. With the cap lifted, 108 of 400 merged hits on lexical mounts and 327 of 400 with both legs were not best first (study 02, section 5).

What moves: the merge rescores more chunks, so the order of merged files can move. Uncapped, nDCG@10 went from 0.7524 to 0.7544 with the lexical leg and from 0.7346 to 0.7424 with both, and the order was the same for 39 of 40 and 25 of 40 queries (study 02, section 5). `tests/fixtures/ranking/vfs_native/top10_merge.json` and the `merge/rerank` numbers of `tests/fixtures/ranking/baselines.json` are recorded again, and the commit message gives nDCG@10 before and after.

Accepted: a file whose regions hold no word of the query scores 0 on all of them after the rescoring, so it carries only its first when the total binds.

Not chosen: document order inside a file. It reads well, but it hides which region earned the hit and breaks the prefix the cut rests on.

### 6. A hit counts the regions it could have carried

`SearchHit` gains `region_count: int | None = None`: how many of the file's chunks the ranking held, of which `regions` carries the best. It is counted after the legs are fused and before either cut of decision 3. `None` means the producer did not say, as for any field of a row. It counts chunks within the ranking depth and not every chunk of the file that matches; the docstring says so. A file that answers with a whole-document region counts 1. The merge carries each mount's number through unchanged.

Three places write it: `_observe`, with the field added to the mask at `search.py:499`; `manual_hit`, always 1 (`src/vfs/manual_search.py:247`), with the field added to `_HIT_FIELDS` at `:81`; and the wire's copy of the row, which follows the model.

As text, `_render_search` (`render.py:1347`) adds `  regions=5/12` to the end of the header line, the regions drawn over the count. It does so only where regions are drawn and the count is higher. `region_count` joins the right-aligned fields (`render.py:1063`). It does not join `_SEARCH_LINE_LEVEL_FIELDS`, so asking for it by name draws the table.

Reason: near half of ordinary answers are cut by a total of 64 (study 02, section 9), so a warning on each would be noise, and a silent cut would hide a fact. A count beside the hit says it where it is true. The name follows `GrepHit.count`; `ranked_regions` was refused because beside `regions` it reads as a second collection.

### 7. A pending file with valid words carries its ranked chunks

`_overlay` keeps, for each entry counted from its words, the number of its first document. A document's place is its number less that one, since a file's documents are consecutive (`search.py:788`, `src/vfs/models/fresh.py:104`). `_overlay_hits` appends every scored document of an entry in place of keeping the first. All of them are already scored, so nothing more is ranked.

Decisions 2 and 3 cover pending files as they cover indexed ones.

After the cut and the read of the bodies (`search.py:494` and `495`), a new `_pending_pieces` runs in one hop on the call's executor. `_overlay_bodies` returns the bodies as read, and `_pending_pieces` hashes and decodes them. For each answering file with kept places it does three things.

1. It hashes the body as read with `content_digest` (`src/vfs/models/version.py:90`) and compares it with the entry's `content_hash`, which is the hash its valid words name.
2. It cuts the body with `split_with_line_ranges` at its defaults, the call the words were made by (`fresh.py:233`).
3. It takes piece n for place n: its text, its first line and its last.

A body whose hash differs, or that has no piece at a kept place, answers with one whole-document region at the file's best score, as today. So does a pending file with no words: one of a bulk write, one past the words' limits, one cut inside a run, and every file on the generic floor. A file with text extracted from bytes also answers whole. Its `content_hash` is the hash of the bytes and never of the text, so the comparison cannot pass; that is the safe side.

A body that is not UTF-8 is decoded with each bad byte replaced and answers whole. `_text` (`search.py:874`) decodes that way, so `_overlay` counts such a body the same way where it has no words, and `_resplit_bodies` answers from one the same way. This is a repair: today such a body raises from `search`, with words and without, so one damaged row ends every call that reaches it.

The hop consults the call's deadline before each body. A body not reached answers whole, and the wall is recorded as at the call's other stages (`_record_wall`).

The three sites that read an id below zero read a named type instead. `ChunkPart` is a `NamedTuple` of `kind` and `number`; `kind` is an `IntEnum`, `PartKind`, with `indexed`, `pending` and `whole`. An indexed chunk's number is its row id, a pending chunk's its place, and a whole document's 0. It is hashable and ordered, which the sorts and the fusion's keys need (`search.py:964`, `ranking.py:437`). `_chunk_texts` still takes plain ids: the caller hands it the indexed ones.

Reason: without this a file goes from one region to dozens when a pass runs, with no change to its text. The scores exist and the body is already read, so what it adds is one hash and one split of each answering body. The hash check is needed because the body is read after the words, and a region must never show lines its score was not earned on.

Accepted, and said in the docstring: the lines of a pending file's regions are the plain splitter's. They can differ after the next pass, which cuts by grammar where the file has one; 3,939 of 4,726 files were cut differently (study 02, section 7). The count can change with them.

This departs from decision 28 of [the pending-file spec](../2026-12-24-a-pending-file-is-narrowed-by-its-signature-and-ranked-by-its-chunks/spec.md), which kept the one whole-document region and left this for later work.

Not chosen: storing line bounds with the words. It adds bytes to every write to save a split that only an answering file pays.

### 8. A reply loses regions before it loses a file

`_project_rows` (`src/vfs/mcp/reply.py:381`) fits the answer as today. Where every row is kept, nothing more happens, so a reply that fits costs what it costs now. Where a row was dropped and the answer is a `Ranking`, the answer is shortened and fitted again.

Shortening is the law of the cut at a lower total: `chunks_within` over the scores the regions show. The best region of each file stays, and the others leave lowest score first. The new total is worked out from the fit before it.

Where the text passed its budget and the projection draws no regions, nothing is shortened and the answer is fitted as today, since fewer regions free no text. A table on a text-only revision is not shortened either, since nothing there could say so.

1. Where the drawn text passed its budget, the total is the regions held, times the text budget, over the drawn length, rounded down.
2. Where the text was within its budget, the structured rows were what did not fit, and the total is half the regions held.
3. It is never under one region for each file that has any, and always at least one lower than the regions held.

The law cuts to that total and the answer is fitted again, until every row stays or each file has one region. Where one region each does not fit, files leave from the end as today. Each total is lower than the last, so it ends.

The drawn length is that of the whole text, the errors and the note included, since that is what the fitter holds against the budget (`render.py:747`). `FittedAnswer` gains `drawn: int = 0` to carry it, and nothing else in the fitter changes.

Both budgets are honoured, because each try is the real fit with a new `BlockAcceptor` over the bytes left after the errors. The text budget is 32,768 characters and the structured one 4 MiB. The text and the structured rows are drawn from one shortened answer, so they agree. The path with no structured content (`reply.py:412`) shortens by the same helper with no acceptor.

A shortened reply says so in two records.

- The hit's header shows `regions=5/12`. That is the text's record. A shortened hit with no `region_count` is given the number it held, and its mask names the field, so its header speaks too. A projection that draws the table or no regions has no such header.
- The structured warning's `vfs.elided` gains `regions`, how many regions left the rows the reply still holds. For a `Ranking` the reserve for that warning (`reply.py:449`) counts the key at its widest.

No marker line is drawn for regions alone. It would say "0 rows remaining" and advise a lower limit on about three replies in four at limit 20, which is the noise decision 6 refuses. Where files leave, the marker is drawn as today.

Reason: at limit 20 the total of 120 overflowed the reply for 36 of 50 answers of the lexical leg and 38 of 50 of both, and at limit 50 for every one (the review's probe 1). A file dropped from the end is a result the agent never learns of, while a region dropped is still counted on its header. The real fit is used in place of arithmetic because the room for the marker, the errors and the warning is worked out in the fitter, and a second copy of it would drift.

Not chosen: a search by halves for the highest total that fits. It took 9 and 10 fits at limits 20 and 50 where scaling took 3 and 4, and kept one or two per cent more regions: 2,973 against 2,928, and 3,708 against 3,657. Not chosen: cutting lines inside a hit in the fitter. The text and the structured rows would then disagree.

### 9. The docstrings and pages say what is true

`SearchRegion`'s docstring no longer says that the best region carries the entry's score. It says: a region's score is on the scale of its entry's score, regions are best first, and the best may show less than the entry, because an entry can earn its score by words in one chunk and by meaning in another. The comment at `search.py:1012`, `_scaled_rows`' docstring and the pages below are checked against the same fact.

Reason: a caller who compares a region's score with the hit's reads a wrong result as a defect.

### 10. Regions that touch are not joined

A region stays one indexed chunk with that chunk's score.

Reason: the merge scores a region as one document against the average chunk length, and the count and the law count chunks. A joined span has no score of its own. Joining would cut regions by 46 to 54 per cent (study 02, section 6), so it is worth its own work: [a draft of its own](../2026-12-24-touching-regions-of-one-file-are-joined-into-one-span/spec.md).

## Cost

Everything here is per verb call, at under 15,000 searches a day.

| At limit 10 | Today | After |
|---|---|---|
| Regions in an answer | at most 30 | at most 60 |
| Chunk texts read | mean 25.9 lexical, 30.2 both; at most 1,000 and 1,016 seen in the worst file | at most 60 |
| Text carried | at most about 60 KB of ASCII | at most about 120 KB of ASCII |
| Statements | 9 or 10 | the same |
| Previews cut | at most 30, one to two milliseconds (`src/vfs/results/preview.py:106`) | at most 60, two to four by proportion |

- **Rows a day.** At most 60 × 15,000 = 900,000 chunk rows, against about 390,000 to 450,000 today. Each is read by primary key.
- **Statement growth.** The kept ids go through `chunked(..., membership_budget)` as now (`search.py:985`). At limit 1,000, the most the wire allows, they are at most 6,000, one statement at the 32,668-key chunk. A larger limit adds pages and no wider statement.
- **A limit of 1,000.** An answer can hold 6,000 regions, where today it holds 3,000. Its assembly runs on the event loop, as today. A run of 4,000 regions held the loop 73 ms (study 02, section 3), so about 110 ms by proportion. This is stated and not repaired here.
- **Kept chunks before the cut.** The legs now hold every ranked chunk of each entry in memory: at most 4,000 from the lexical leg, and from the vector leg at most four times the larger of 100 and ten times the limit. The vector leg holds that today.
- **Pending files that answer.** One hash and one split of each, at most `limit` files of at most 256 KiB, the words' own limit. That is 2.5 MiB at limit 10, off the event loop, and 256 KiB of prose took 12 ms in one run for this spec. The bodies are read today. At limit 1,000 it could be 250 MiB, and the deadline bounds it.
- **The reply's fits.** Each fit is a whole drawing of the answer, and a serializing of its rows, on the event loop. A reply that fits takes one, as today; none of 100 overflowed at limit 10. A shortened one took 2.2 on average and 3 at most at limit 20, and 3.1 on average and 4 at most at limit 50. An answer of 4,000 regions at limit 1,000 took 2 (the review's probes 1 and 7). Halving, for the byte budget, took 6 on that last answer. Errors take part of the text and do not shrink with the regions: with 17,000 characters of them it took up to 8. Each fit draws fewer regions than the one before.
- **The merge.** Each mount sends at most six times its depth, 180 regions at limit 10 and 1,536 at the 256-row fan-out cap. The merge tokenizes all of them on the event loop as today, at most twice today's number.
- **Locks.** None. No write changes and no read waits on anything new.

## Left as it is

- The depth of each leg, `FUSION_K` and the vector factors. The total cuts what is shown and not what is ranked.
- `to_str(budget=...)`, which cuts a long text by lines inside a hit. It serves a person at a terminal and has no structured rows to agree with.
- An entry that is pending for the words and already has chunk rows with vectors can carry both kinds of region, and they may cover the same lines. Today it carries the chunks and the whole document.
- The event loop's hold at a limit of 1,000, named under Cost.
- Search over MCP servers' tools: a tool's manual stays one region.

## Tests

Each is written first and seen failing. Each counts and none reads a clock.

### New

`tests/storage/test_ranking.py`, class `TestChunksWithin` and `TestRanker`:

- `test_every_file_keeps_its_best_when_the_total_is_smaller_than_the_files`
- `test_the_rest_of_the_total_goes_to_the_highest_scores_of_the_whole_answer`: over generated lists, no score left out is higher than a kept one that is not its file's first.
- `test_equal_scores_go_to_the_higher_file_then_the_earlier_chunk`
- `test_a_total_that_holds_everything_keeps_everything`
- `test_a_score_that_is_not_a_number_is_kept_last`
- `test_maxp_refuses_a_cap_below_one_and_takes_none_for_no_cap`

`tests/storage/database/test_search.py`, class `TestTheTotal`, on SQLite. A test that needs another total sets the constant `CHUNK_FACTOR` where `search.py` reads it:

- `test_a_file_with_five_strong_chunks_carries_five`
- `test_a_declared_cap_is_the_only_cut_for_each_file`: `MaxP(5)` on a mount with no embedder carries 5 regions, which is 3 today.
- `test_one_large_file_that_holds_every_top_chunk_leaves_each_other_file_its_best`: one file of just under 2 MiB and nine small ones, built as `spikes/02/worst.py` builds them. It counts 10 files, 60 regions, 51 in the large file, and 60 ids handed to `_chunk_texts` (1,000 regions with the cap lifted alone).
- `test_the_kept_regions_are_the_best_of_the_same_search_with_no_binding_total`: the answer equals the law applied to the regions of the same search with the constant set very high.
- `test_the_order_and_scores_of_files_do_not_depend_on_the_total`
- `test_region_count_is_the_chunks_ranked_before_any_cut`
- `test_an_entry_answered_whole_counts_one_region`

`tests/support/storage_contract.py`, run by SQLite and by the Postgres leg: `test_an_answer_holds_at_most_six_regions_a_file_asked_for`, in both the pending and the indexed state, with the bounds of each region holding the word asked for.

`tests/storage/database/test_fresh.py`:

- `test_a_pending_file_answers_with_the_chunks_that_ranked`: each region's `content` is the live body's own lines at its bounds and holds the word.
- `test_a_pending_file_without_words_answers_as_one_whole_document`
- `test_a_body_altered_behind_the_store_answers_whole`
- `test_a_body_that_is_not_utf8_answers_whole`, once for a file with words and once for one without. The bytes are set in the table. Both raise today. On SQLite alone, since a Postgres text column refuses such bytes.
- `test_a_copied_file_of_extracted_text_answers_whole`
- `test_the_pending_split_leaves_the_event_loop`, by thread id, and `test_only_the_files_that_answer_are_split`, by calls of the splitter.
- `test_a_spent_deadline_splits_no_body`: zero splits, whole regions, and the wall's record.
- `test_pending_and_indexed_chunks_share_one_total`

`tests/test_rerank.py`, class `TestMergeRanked`:

- `test_regions_are_best_first_after_the_rescoring`
- `test_the_merged_answer_holds_the_law_at_the_callers_limit`
- `test_a_lone_answer_is_cut_to_the_total`: one answer with more than six times the limit in regions.
- `test_a_lone_answer_within_the_total_is_unchanged`
- `test_a_file_with_no_word_of_the_query_keeps_only_its_first_when_the_total_binds`
- `test_the_merge_carries_each_mounts_region_count`

`tests/base/test_search_merge.py`:

- `test_a_mount_asked_alone_for_the_depth_answers_within_the_total`: mounts `/x` and `/y` under a root that serves no search, `search(limit=2, globs=("/x/f1.md",))`. The storage at `/x` is asked for 6 rows, `/y` is sent no call, and the answer holds at most 12 regions. `/x/f1.md` holds at least 13 chunks with the word, so the storage answers with more than 12 regions and the merge cuts them to 12.

`tests/results/test_render.py`, class `TestSearchRendering`:

- `test_the_header_counts_regions_only_when_some_are_left_out`
- `test_no_region_count_is_drawn_without_regions`
- `test_a_fit_reports_the_length_it_was_measured_by`: `drawn` is the whole text's length, errors included, whether or not the text was cut.

`tests/mcp/test_reply.py`:

- `test_a_search_reply_loses_regions_before_a_file`: ten files and 60 regions of full previews. It counts 10 rows, fewer than 60 regions, each file's best present, no region left out scoring above a kept one that is not a best, equal regions in text and in structured rows, no marker line, a `regions=` part on each shortened header, and `vfs.elided` with `regions`.
- `test_files_leave_from_the_end_only_when_one_region_each_does_not_fit`
- `test_a_search_reply_that_fits_is_fitted_once`: one call of `fit_result`; and at most 4 for the case above.
- `test_the_byte_budget_shortens_a_reply_whose_text_draws_no_regions`: no marker, a structured warning, every row kept.
- `test_a_shortened_hit_with_no_count_is_given_the_number_it_held`
- `test_a_text_only_reply_is_shortened_the_same_way`
- `test_a_text_that_draws_no_regions_is_fitted_once`: one fit, and the rows and their regions as today.
- `test_a_table_on_a_text_only_revision_is_not_shortened`: one fit, and the rows and their regions as today.

`tests/mcp/test_tools.py`, through the client session: `test_the_search_tool_keeps_every_file_beside_one_large_one`. The worst-case corpus above answers with ten of ten files in the reply, where the cap lifted alone gives nine.

### Changed

- `tests/storage/test_ranking.py`, `test_defaults_identity_and_repr`: the new default and repr.
- `tests/storage/database/test_search.py`, `test_a_long_entry_carries_its_best_chunks_with_distinct_bounds` and `test_an_entry_with_one_chunk_gone_answers_whole`: both read `TOP_CHUNKS`. Their body splits into 4 chunks, under the 6 that limit 1 allows, so they expect all 4. The bounds are distinct and no longer asserted to be sorted. The second still ends in one whole region.
- `tests/storage/database/test_search.py`, the cases that expect `content` to be `None` for a pending file: `test_a_never_indexed_store_serves_from_live_text` and `test_an_overlay_hit_spans_its_whole_body_and_previews_the_best_window`. A one-chunk file now carries its text.
- `tests/storage/database/test_vector_leg.py`, `test_a_long_entry_carries_several_chunks_from_the_vector_leg`: all 4 chunks of its body, the bounds distinct and not asserted to be sorted.
- `tests/storage/database/test_fresh.py`, `test_the_answer_is_one_region_of_the_live_body`: replaced by the first two new cases there.
- `tests/storage/database/test_search.py`, `test_columns_narrow_the_mask_and_identity_stays`: the new field.
- `tests/results/test_rows.py:87` and `tests/storage/database/test_replays.py:887`: the new field.
- `tests/ranking/test_harness.py`: `test_the_merge_ordered_top10_pin_holds_on_two_sqlite_mounts`, recorded again with `VFS_RANKING_REPIN=1` and `-n 0`. `top10.json` and `top10_hybrid.json` must not change.

The races that expect one whole region, `tests/storage/database/test_races.py:1411` and `:2013`, and `test_search.py:1402` do not change. In each a rival's pass removes the ranked chunk before its text is read, and such an entry still answers whole.

### The gate

`scripts/ci.sh`, the Postgres leg on the versions CI runs, and `scripts/docs.sh check`, each with exit status 0.

## Scope

In, as one landing, in this order. Steps 1 and 2 are one commit, since the merge's pin moves with the first; each commit is green.

1. `src/vfs/storage/ranking.py` and `src/vfs/storage/backends/database/search.py`: decisions 1 to 4.
2. `src/vfs/rerank.py` and the merge fixtures: decision 5.
3. `src/vfs/models/entry.py`, `src/vfs/manual_search.py`, `src/vfs/results/render.py`: decisions 6 and 9.
4. `search.py`: decision 7.
5. `src/vfs/results/render.py`, `src/vfs/mcp/reply.py`: decision 8.
6. The pages below.

Out:

- Joining touching regions, and any other rule for a file's score: the two drafts named in decisions 10 and 4.
- A setting for the total, on a mount or on a call. None has been asked for.
- The crate. No Rust changes.

## What the docs must say

- `documentation/reference/python-api/results.md`, lines 39 and 96: a hit carries as many of its file's chunks as rank among the answer's best, `region_count` says how many were ranked, and a region's score may be below its hit's.
- `documentation/reference/glossary.md`, lines 179 and 185, and `glossary.json` where it holds the same text.
- The docstrings the ranking page draws: `MaxP`, `Ranker` and the `rerank` module's, with the total and the law in words.
- `search`'s docstring in `src/vfs/base.py:3438`: an answer carries at most six regions for each row asked for, fewer where a mount declares a number for each file, and a merge applies the same total.
- `SearchHit` and `SearchRegion`, the module docstring of `search.py` (lines 53 to 55 and 67 to 73), and `_observe`, `_fuse` and `_overlay`.

## Earlier decisions this reverses

- The default of three chunks an entry, `TOP_CHUNKS` in `ranking.py:66`.
- Decision 28 of the pending-file spec, and its "Left as it is" line on the region a pending file answers with.

## Not checked

- The counts in the decisions are the studies' and the review's, made by spikes and probes on SQLite before the build. The counts of the build are under [As built](#as-built).
- The total fits a reply at limit 10. At limit 20 about three replies in four are shortened, and keep about three regions in four; at limit 50 all are, and keep about three in ten.
- A real embedding model, and a corpus of the reference size (study 02, section 10).
- The figures in decision 5 are with no total. The merge's nDCG@10 at a total of 60 is under [As built](#as-built).
- Whether an agent does better work with more regions of a file. Vespa's own guidance says that returning every chunk lowers quality (study 01, section 8); the total is the answer given to that here.

## As built

Where the build departed from the decisions, with its reason, and what it measured. The decisions above are left as they were written.

### Departures

- Decision 3: beside `chunks_within`, `ranking.py` holds `regions_within`, which applies the counts to the hits of an answer. The merge and the reply both cut hits, and one helper keeps the law in one place. `best_first`, the sort key that puts a score that is not a number last, is shared with the merge.
- Decision 7: `_chunk_texts` answers each chunk as the small type that a pending chunk also takes, text and two line numbers, and not as a database row. A region then reads its text one way whatever it came from. The count of ids it is asked for is unchanged.
- Decision 7: a body is decoded in the same hop that hashes and cuts it, files without words included, so an answer with a pending file always takes one hop.
- Decision 8: the loop is one step, `_shortened`, which answers a shorter answer or nothing. The two paths, with structured content and without, each repeat it with their own fit.
- Decision 8: a fit that clips the errors alone also reports `drawn`. An answer whose errors leave little room can take more fits than the four of the worst measured case: 57 fits were the most the code review saw, for two files of 500 regions beside 30,000 characters of errors, and 0.21 s the longest. Each fit still holds at least one region fewer than the last.
- Tests: the body of the two changed cases in `test_search.py` splits into 5 chunks and not 4. Its chunks reach down to the score of the lowest file, so a region there may show 0.
- Tests: `test_a_chunk_the_body_does_not_have_answers_whole`, `test_a_body_that_is_not_utf8_answers_whole_when_its_chunk_is_gone`, `test_regions_whose_scores_are_not_numbers_come_last` and `test_a_shortened_search_reply_keeps_both_budgets_beside_its_errors` are added. Each covers a branch the list above leaves out.
- `test_the_search_tool_keeps_every_file_beside_one_large_one` runs an index pass first. The large file is past the limits of the pending words, so before a pass it answers with one whole region.

### Measured

On SQLite, over this repository's own 4,751 files and 100 queries, by `spikes/02/built.py`, before the change and after it. Every query of both runs answered the same files in the same order with the same scores. A reply is the MCP reply at its default budgets.

| Legs and limit | Regions an answer, before: median, p90, max | After | Files with more than three, after | Files lost from replies, before | After | Replies shortened, after | Regions kept in replies, after | Most fits of one reply, after |
|---|---|---|---|---|---|---|---|---|
| Lexical, 10 | 26, 29, 30 | 60, 60, 60 | 517 of 1,000 | 0 | 0 | 0 | 5,147 of 5,147 | 1 |
| Lexical, 20 | 51, 56, 60 | 117, 120, 120 | 962 of 2,000 | 0 | 0 | 77 | 7,758 of 10,078 | 5 |
| Lexical, 50 | 123, 134, 140 | 256, 300, 300 | 2,236 of 5,000 | 1,844 | 0 | 99 | 7,258 of 24,093 | 5 |
| Both, 10 | 27, 29, 30 | 59, 60, 60 | 506 of 1,000 | 0 | 0 | 0 | 5,103 of 5,103 | 1 |
| Both, 20 | 53, 57, 59 | 114, 120, 120 | 1,026 of 2,000 | 0 | 0 | 74 | 8,164 of 10,290 | 4 |
| Both, 50 | 129, 139, 145 | 261, 300, 300 | 2,446 of 5,000 | 1,903 | 0 | 99 | 7,853 of 25,224 | 5 |

At limit 50 a file was lost from 99 of 100 replies before, on either pair of legs, and from none after.

One file of just under 2 MiB beside nine small ones, at limit 10:

| | Before | After |
|---|---|---|
| Regions in the answer | 12 | 60 |
| Regions of the large file | 3 | 51 |
| Chunk rows read, lexical leg | 12 | 60 |
| Chunk rows read, both legs | 103 | 60 |
| Files in the reply | 10 | 10 |

The count with both legs falls because the texts of every fused chunk were read before the cut, and only the carried ones are now.

The merge over two mounts, nDCG@10 at limit 10 on the native golden set: 0.7524 to 0.7544 with the lexical leg, and 0.7346 to 0.7422 with both. The recorded baseline, taken at limit 50, goes from 0.7531 to 0.7544. The first ten files of one query of forty moved, and `top10_merge.json` records it. `top10.json` and `top10_hybrid.json` did not move. A hit whose regions were not best first after a merge: 17 before on the lexical leg and 149 on both, none after.

## One line

A file in a search answer carries every chunk that ranks among the answer's best, under one total of six a file asked for, each file keeps its best, the hit says how many were ranked, and a reply loses regions before it loses a file.
