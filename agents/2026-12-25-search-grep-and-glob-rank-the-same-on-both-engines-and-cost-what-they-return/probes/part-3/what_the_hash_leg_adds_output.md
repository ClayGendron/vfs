Captured 2026-12-25 on `0b0dbfda` by `uv run python probes/part-3/what_the_hash_leg_adds.py, and then with --harness`.

## Four files, two words of one of them, and two words of none
- today, 'refunds invoice': [('/pay.md', 1.0), ('/boats.md', 0.0), ('/cats.md', 0.0), ('/rust.md', 0.0)]
- today, 'zebra quagga': [('/boats.md', 1.0), ('/cats.md', 0.554200923), ('/pay.md', 0.170935315), ('/rust.md', 0.0)]
- files, 'refunds invoice': [('/pay.md', 1.0)]
- files, 'zebra quagga': []
- parts, 'refunds invoice': [('/pay.md', 1.0)]
- parts, 'zebra quagga': []
## The golden corpus, the 64-dimension hash embedder
- SQLite, today: ndcg@10 0.7470; of 40 queries, 0 differ from the recorded hybrid pin; in the top tens, 8 files and 218 regions hold no word of the query
- SQLite, files: ndcg@10 0.7481; of 40 queries, 2 differ from the recorded hybrid pin; in the top tens, 0 files and 204 regions hold no word of the query
- SQLite, parts: ndcg@10 0.7465; of 40 queries, 30 differ from the recorded hybrid pin; in the top tens, 0 files and 0 regions hold no word of the query
- SQLite, today, the vector leg's weight alone: ndcg@10 0.1672
- SQLite, files, the vector leg's weight alone: ndcg@10 0.2122
- SQLite, parts, the vector leg's weight alone: ndcg@10 0.2805
- Postgres 16, today: ndcg@10 0.7470; of 40 queries, 0 differ from the recorded hybrid pin; in the top tens, 8 files and 218 regions hold no word of the query
- Postgres 16, files: ndcg@10 0.7481; of 40 queries, 2 differ from the recorded hybrid pin; in the top tens, 0 files and 204 regions hold no word of the query
- Postgres 16, parts: ndcg@10 0.7465; of 40 queries, 30 differ from the recorded hybrid pin; in the top tens, 0 files and 0 regions hold no word of the query
- Postgres 16, today, the vector leg's weight alone: ndcg@10 0.1672
- Postgres 16, files, the vector leg's weight alone: ndcg@10 0.2122
- Postgres 16, parts, the vector leg's weight alone: ndcg@10 0.2805
- today: the same ordered top ten on both engines: True
- files: the same ordered top ten on both engines: True
- parts: the same ordered top ten on both engines: True

## The arms the ranking harness records, the 256-dimension hash embedder, SQLite
- vector/hash, today: ndcg@10 0.3150, mrr@10 0.6540, recall@10 0.1394, recall@50 0.4907
- vector/hash, files: ndcg@10 0.3662, mrr@10 0.7338, recall@10 0.1828, recall@50 0.5752
- vector/hash, parts: ndcg@10 0.4037, mrr@10 0.7592, recall@10 0.2037, recall@50 0.5935
- fused/hash, today: ndcg@10 0.7692, mrr@10 0.9833, recall@10 0.4159, recall@50 0.7668
- fused/hash, files: ndcg@10 0.7693, mrr@10 0.9833, recall@10 0.4159, recall@50 0.7656
- fused/hash, parts: ndcg@10 0.7633, mrr@10 0.9833, recall@10 0.4091, recall@50 0.7498
