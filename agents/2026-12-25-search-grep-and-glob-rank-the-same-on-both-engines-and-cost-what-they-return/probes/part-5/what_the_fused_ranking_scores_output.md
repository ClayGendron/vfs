# nDCG@10 of the golden set by hash width

Output of [what_the_fused_ranking_scores.py](what_the_fused_ranking_scores.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in schemas of its own that were dropped. 

- 200 documents, 40 queries, the default ranker Ranker(signals=(), fusion=Convex({'vector': 0.5, 'lexical': 0.5}), aggregate=MaxP(chunks_per_entry=None))
- SQLite, hash:64: words 0.7589, fused as built 0.7470, fused under part 3's rule 0.7481
- Postgres, hash:64: words 0.7589, fused as built 0.7470, fused under part 3's rule 0.7481
- SQLite, hash:256: words 0.7589, fused as built 0.7692, fused under part 3's rule 0.7693
- Postgres, hash:256: words 0.7589, fused as built 0.7692, fused under part 3's rule 0.7693
