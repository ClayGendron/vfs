# Output of `what_a_worker_holds_while_it_sorts.py`

Run on 2026-12-25 over `src/` as at `0b0dbfda` with `uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review/what_a_worker_holds_while_it_sorts.py`.

```text
the middle of nine runs, and the least
chunks 294,912; blocks 234,375
  a Python loop over the chunks: 5,301, 4,490
  dict(scored): 1,034, 314
  sorted(score_of): 1,079, 48
  the kernel's reading of the blocks: 888, 30
chunks 1,179,648; blocks 937,500
  a Python loop over the chunks: 24,543, 20,766
  dict(scored): 1,306, 1
  sorted(score_of): 679, 6
  the kernel's reading of the blocks: 1,809, 28
```

The turns of the Python loop grow with its length, so the event loop is served while it runs. Those of the other three do not grow with theirs, so each keeps the interpreter's lock from its start to its end. The least of nine runs is near none.
