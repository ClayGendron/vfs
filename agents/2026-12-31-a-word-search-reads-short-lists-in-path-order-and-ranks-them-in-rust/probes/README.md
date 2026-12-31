# How the probes of the spec were run

Each script stands beside its output. They run on the harness of [the research](../../2026-12-30-the-word-ranking-is-computed-by-the-database/probes/14-whose-statistics-and-rival-designs/contest.py), from its directory, against Postgres 18 with the corpus `c100m` loaded: 100,000,000 made-up chunks in 10,000,000 files, one million folders of ten files, seven words and nothing else. The machine has four cores and was shared with another test at the time, so a time is a guide and a count is exact. Every table of times is the middle of a few warm runs.

- `CONTEST_DESIGNS` names a directory that holds the built designs. `kernel` is the prototype of the research. `faster` is the same with [one change](who-may-read/best_for_part.diff): a word's kept list of best postings serves a caller who reads part of the store too.
- `PLAIN` names the directory of `plain.py`. `SCRATCH` names a directory where the SQLite copy is kept.

| Probe | What it asks | Answer |
|---|---|---|
| [plain.py](the-kernel-over-plain-statements/plain.py) | The same Rust kernel, unchanged, over SQLite and over plain statements on Postgres through asyncpg | [SQLite](the-kernel-over-plain-statements/plain_sqlite.jsonl) 48 of 48 and [Postgres](the-kernel-over-plain-statements/plain_pg.jsonl) 48 of 48 the same as with stored functions |
| [almost_all.py](who-may-read/almost_all.py) | A caller who reads everything but some folders or files | [output](who-may-read/almost_all.jsonl): one common word takes 320 to 1,200 ms, the one slow case |
| [best_for_part.py](who-may-read/best_for_part.py) | That case with the one change | [output](who-may-read/best_for_part.jsonl): 2 to 65 ms with up to 2,500 changed files, 28 of 28 the same |
| [holes.py](who-may-read/holes.py) | Changed files cut out by chunk number and not by path | [output](who-may-read/holes.jsonl): 8 of 8 the same; at 42,000 files about half the time |
| [places_kept.py](who-may-read/places_kept.py) | The places of the private folders kept in the host, those of changed files read by each search | [output](who-may-read/places_kept.jsonl): 20 of 20 the same |
| [three_ways_become_one_set.py](who-may-read/three_ways_become_one_set.py) | Whether posture rows, grants and owners become one set of ranges that admits what `Rights.admits` admits. It needs no database | [output](who-may-read/three_ways_become_one_set.txt): 630,000 files judged, none wrong |
| [up_to_sixteen_words.py](many-words/up_to_sixteen_words.py) | 8 to 20 common words, on the corpus `w20` | [output](many-words/up_to_sixteen_words.jsonl): under 0.7 s, 125 MB sent and 38 MB held up to 16 words |
| [slices_of_a_question.py](many-words/slices_of_a_question.py) | How large one question to the store grows | [output](many-words/slices_of_a_question.jsonl): up to 138,458 slices, and up to 104 MB |
| [sentence.py](a-sentence/sentence.py) | Makes a corpus of 100,000,000 chunks whose words are as common as those of a real sentence | the schema `sentence` |
| [flat.py](a-sentence/flat.py) | A sentence of 1 to 22 words: every word at once, against rare words first | [output](a-sentence/flat.jsonl): 1 to 1,279 ms, against 71 to 82 from ten words on, for a caller of everything, before the sample |
| [counting.py](a-sentence/counting.py) | Counting common words exactly for a caller of part | [output](a-sentence/counting.jsonl): up to 561 ms over 10,000 folders |
| [sample_by_text.py](a-sentence/sample_by_text.py) | Counting words in the text of 1,024 chunks | [output](a-sentence/sample_by_text.jsonl): 32 to 36 ms for 4 to 64 words |
| [fewer_words.py](a-sentence/fewer_words.py), [rare_words_lead.py](a-sentence/rare_words_lead.py), [the_rule.py](a-sentence/the_rule.py) | What each shorter way does to the quality of labelled searches | [one](a-sentence/fewer_words.jsonl), [two](a-sentence/rare_words_lead.jsonl), [three](a-sentence/the_rule.jsonl) |
| [against-other-engines/](against-other-engines/) | The design against Lucene, Tantivy, bm25s, FTS5 and three extensions of Postgres, on six labelled collections and on 100,000,000 made-up chunks | [the write-up](../how-it-compares-on-real-text.md) |
| [cold.py](texts-from-disk/cold.py) | How long the texts of found chunks take from memory and from the disk | [output](texts-from-disk/cold.jsonl): 1,000 texts 4 and 87 ms |
| [base_in_pieces.py](a-base-in-pieces/base_in_pieces.py) | The base built as 64 or 128 pieces in path order | [64](a-base-in-pieces/base_in_pieces.jsonl) and [128](a-base-in-pieces/base_in_pieces_128.jsonl). The rows for `seven` differ because the cut base was given no table of rare words, and two of the seven are rare |
| [pieces_heavy.py](a-base-in-pieces/pieces_heavy.py) | The same without those two words | [output](a-base-in-pieces/pieces_heavy.jsonl): 264 of 264 the same |

The rule that `flat.py`, `fewer_words.py`, `rare_words_lead.py` and `the_rule.py` led to, rare words first and twelve words at most, was dropped after the runs of `against-other-engines/`.

In [against-other-engines/](against-other-engines/) `engines.py` runs every engine, `quality.py` and `times.py` read what it wrote, `is_it_right.py` compares the design with `reference.py`, a plain scorer, and `ways_to_spend.py` compares rules without a database. `labelled.py` and `handbook.py` make the labelled collections, `made.py` drives the made-up one, `LuceneBench.java` and `LuceneMade.java` are Lucene's side, and `ranker/` is the Rust of the design as it was measured. The collections themselves are not kept here. In the outputs `vfs-A-B` is the design with a budget of A postings and B texts scored, `vfs-exact` reads every posting, and `rule-1400` is the first rule. `handbook_budgets.jsonl` is of an index that holds words by weight from 64 postings, as a small stand-in for a large store, and `handbook_quality.jsonl` of one from 4,096, so the same run differs between the two.

The scripts of [the pressure test](../reviews/2026-12-31-pressure-test-of-the-design.md) stand in [pressure/](pressure/), and their outputs in [pressure/out/](pressure/out/). `pt.rs` and its `pt_modes.rs` are a program of the prototype's crate: they run its real writer and search over tables held in memory, and compare each answer with a scoring of every posting. They build against the prototype's source and not alone.
