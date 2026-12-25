# Output of `a_mounts_top_against_every_block.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/a_mounts_top_against_every_block.py`.

```text
sqlite
  2 segments, k=10, shipped: differs on 20 of 40, later blocks 928, statements 40
  2 segments, k=10, every other: differs on 0 of 40, later blocks 1409, statements 40
  2 segments, k=10, every other of the segment, margin: differs on 0 of 40, later blocks 1330, statements 40
  2 segments, k=1000, shipped: differs on 27 of 40, later blocks 1223, statements 40
  2 segments, k=1000, every other: differs on 0 of 40, later blocks 1478, statements 40
  2 segments, k=1000, every other of the segment, margin: differs on 0 of 40, later blocks 1478, statements 40
postgres
  2 segments, k=10, shipped: differs on 20 of 40, later blocks 928, statements 40
  2 segments, k=10, every other: differs on 0 of 40, later blocks 1409, statements 40
  2 segments, k=10, every other of the segment, margin: differs on 0 of 40, later blocks 1330, statements 40
  2 segments, k=1000, shipped: differs on 27 of 40, later blocks 1223, statements 40
  2 segments, k=1000, every other: differs on 0 of 40, later blocks 1478, statements 40
  2 segments, k=1000, every other of the segment, margin: differs on 0 of 40, later blocks 1478, statements 40
the store test's corpus, sqlite, one head block
  k=1, shipped: differs [True, True, True], later blocks [13, 19, 26]
  k=10, shipped: differs [True, True, True], later blocks [13, 19, 26]
  k=100, shipped: differs [True, True, True], later blocks [13, 19, 26]
  k=1, every other of the segment, margin: differs [False, False, False], later blocks [18, 27, 36]
  k=10, every other of the segment, margin: differs [False, False, False], later blocks [18, 27, 36]
  k=100, every other of the segment, margin: differs [False, False, False], later blocks [18, 27, 36]
a scoped search by a whole caller, sqlite
  a window of 3 and six rewritten files that held the word, today: [] [{'leg': 'vector', 'reason': 'no_provider'}, {'window': 3, 'found': 0}]
  a window of 3 and six rewritten files that held the word, with the term: ['/s/live.txt'] [{'leg': 'vector', 'reason': 'no_provider'}]
```
