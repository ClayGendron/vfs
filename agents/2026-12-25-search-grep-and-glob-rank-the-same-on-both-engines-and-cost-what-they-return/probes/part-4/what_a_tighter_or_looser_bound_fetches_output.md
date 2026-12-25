# Output of `what_a_tighter_or_looser_bound_fetches.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/what_a_tighter_or_looser_bound_fetches.py`.

```text
Two to three common words and one rare word, k=10 and k=1000

1 live segment(s), k=10
  queries: 50
  scorer cut: ids differ: 0
  overflowing slots: 122
  later blocks held: 12501
  shipped: {'ids differ': 37, 'scores differ past 1e-9': 37, 'later blocks fetched': 3655}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 5517}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 5517}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 5356}

1 live segment(s), k=1000
  queries: 50
  scorer cut: ids differ: 0
  overflowing slots: 122
  later blocks held: 12501
  shipped: {'ids differ': 36, 'scores differ past 1e-9': 36, 'later blocks fetched': 10439}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 12501}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 12501}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 12501}

8 live segment(s), k=10
  queries: 50
  scorer cut: ids differ: 0
  overflowing slots: 976
  later blocks held: 6097
  shipped: {'ids differ': 7, 'scores differ past 1e-9': 7, 'later blocks fetched': 3779}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6097}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 2807}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 2741}

8 live segment(s), k=1000
  queries: 50
  scorer cut: ids differ: 0
  overflowing slots: 976
  later blocks held: 6097
  shipped: {'ids differ': 49, 'scores differ past 1e-9': 49, 'later blocks fetched': 5834}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6097}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6097}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 6097}

Common words alone, the overlap bound beside the rest

1 live segment, k=10
  queries: 30
  scorer cut: ids differ: 0
  overflowing slots: 83
  later blocks held: 8393
  shipped: {'ids differ': 30, 'scores differ past 1e-9': 30, 'later blocks fetched': 2588}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8393}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8393}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8391}

1 live segment, k=1000
  queries: 30
  scorer cut: ids differ: 0
  overflowing slots: 83
  later blocks held: 8393
  shipped: {'ids differ': 20, 'scores differ past 1e-9': 20, 'later blocks fetched': 5750}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8393}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8393}
  overlap: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 8393}

One text many times, 3,000 in the base and as many in a delta; the k-th place is a tie, k=1500
  queries: 60
  scorer cut: ids differ: 0
  overflowing slots: 588
  later blocks held: 10572
  shipped: {'ids differ': 53, 'scores differ past 1e-9': 0, 'later blocks fetched': 5266}
  every other: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 10572}
  every other of the segment: {'ids differ': 4, 'scores differ past 1e-9': 0, 'later blocks fetched': 9537}
  every other of the segment, margin: {'ids differ': 0, 'scores differ past 1e-9': 0, 'later blocks fetched': 10572}
```
