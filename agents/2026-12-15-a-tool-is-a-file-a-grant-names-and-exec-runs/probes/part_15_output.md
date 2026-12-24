# Output of the probe for part 15

Run on 2026-12-15 on the work branch at `b314ac02`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, with `uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_15_what_search_answers_today_and_what_one_more_answerer_of_the_merge_hands_over.py`, on Python 3.13 and SQLite in memory. No Postgres leg was run. Nothing is asserted: the output is the finding.

wrote three files: success=True

## What `search` answers on `dev`

- search with no paths, as the system: success=True, failures=[], rows=[('/docs/publishing.md', 1.0), ('/data/reports/q3.md', 1.0)]
- its legs: ['merge', 'mounts']; lexical_stats on the kernel's answer: None
- search scoped to /.vfs: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- search scoped to /.vfs/bin: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- search scoped to /.vfs/bin/publish: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- search scoped to /.vfs/mcp: success=False, failures=[('vfs.not_found', '/.vfs')], rows=[]
- search with no paths, as ann: success=True, failures=[], rows=[('/docs/publishing.md', 1.0), ('/data/reports/q3.md', 1.0)]
- the merge record of two mounts: {'mounts': ['/', '/data'], 'depth': 30, 'rerankers': ['BM25Rerank()'], 'statistics': 'union', 'candidates': 2, 'duplicates': 0}

## What the root storage ranks by, and what one search costs it

- the root storage's embedder: HashEmbeddingProvider, a provider: True
- its model_id and dimension: hash/blake2b-tokens-bigrams@64, 64
- its ranker: Ranker(signals=(), fusion=Convex({'vector': 0.5, 'lexical': 0.5}), aggregate=MaxP(chunks_per_entry=3))
- statements of one warm search on the root storage, as ann: 9 (BEGIN SELECT SELECT SELECT SELECT SELECT SELECT SELECT SELECT)
- the storage's own answer carries lexical_stats: {'n_docs': 0, 'avg_dl': 0.0, 'terms': {}}
- and legs: ['fused', 'fusion', 'lexical', 'signals', 'vector']

## The functions a ranker of manuals would call

- tokenize of a manual's first line: ['count', 'the', 'words', 'of', 'text']
- idf of a term in 1 of 3 documents: 0.9808; one posting's weight: 0.9808
- unit_cosine(1.0), unit_cosine(-1.0): 1.0, 0.0
- min_max of two scores: {'a': 0.0, 'b': 1.0}
- the default fusion: Convex({'vector': 0.5, 'lexical': 0.5})

## A sketch: three manuals ranked in memory, and handed to the kernel's merge

- the words leg alone: [('/.vfs/bin/publish', 1.8846)]
- the vector leg alone: [('/.vfs/bin/publish', 0.7074), ('/.vfs/bin/word_count', 0.6601), ('/.vfs/mcp/maps/tools/geocode', 0.5)]
- embedding three manuals cost 56 tokens by the provider's own count
- the sketch's own answer: success=True, failures=[], rows=[('/.vfs/bin/publish', 0.8537), ('/.vfs/bin/word_count', 0.3301), ('/.vfs/mcp/maps/tools/geocode', 0.25)]
- the root storage's own answer: success=True, failures=[], rows=[('/docs/publishing.md', 1.0)]
- the merged rows: [('/docs/publishing.md', 1.0), ('/.vfs/bin/publish', 0.7547), ('/.vfs/bin/word_count', 0.0), ('/.vfs/mcp/maps/tools/geocode', 0.0)]
- the merge's records: []
- the merge's legs: ['merge', 'mounts']
- a manual's row carries a content_hash: [None, None, None]
