# Output of `round_two_against_every_block.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/round_two_against_every_block.py`.

```text
Two terms, one later block each over one id range, maxima 3.0 and 1.0, theta 3.5, no candidate in range
  shipped kernel: [[0], []]  every other: [[0], [0]]

spread corpus, 12000 chunks, 1 live segment(s), k=10
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 351
  later blocks held: 16317
  shipped: {'ids differ': 120, 'scores differ past 1e-9': 120, 'later blocks fetched': 5065}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}

spread corpus, 12000 chunks, 1 live segment(s), k=1000
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 351
  later blocks held: 16317
  shipped: {'ids differ': 82, 'scores differ past 1e-9': 82, 'later blocks fetched': 11289}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 16317}

spread corpus, 12000 chunks, 4 live segment(s), k=10
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 1404
  later blocks held: 8340
  shipped: {'ids differ': 97, 'scores differ past 1e-9': 95, 'later blocks fetched': 6495}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8340}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8331}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8331}

spread corpus, 12000 chunks, 4 live segment(s), k=1000
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 1404
  later blocks held: 8340
  shipped: {'ids differ': 120, 'scores differ past 1e-9': 120, 'later blocks fetched': 7185}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8340}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8340}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8340}

tied corpus, 6000 chunks, 1 live segment(s), k=10
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 348
  later blocks held: 6461
  shipped: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 2673}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6459}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6459}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6459}

tied corpus, 6000 chunks, 1 live segment(s), k=1000
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 348
  later blocks held: 6461
  shipped: {'ids differ': 67, 'scores differ past 1e-9': 79, 'later blocks fetched': 4253}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6461}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6461}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6461}

tied corpus, 6000 chunks, 4 live segment(s), k=10
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 77
  later blocks held: 129
  shipped: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 129}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}

tied corpus, 6000 chunks, 4 live segment(s), k=1000
  queries: 120
  scorer cut: ids differ: 0
  overflowing slots: 77
  later blocks held: 129
  shipped: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 129}
  every other of the segment: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 128}
```
