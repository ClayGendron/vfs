# Output of `what_hidden_text_moves_under_a_rank_only_fusion.py`

Run on 2026-12-25 over `src/` as at `0b0dbfda` with `PYTHONPATH=.:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review/what_hidden_text_moves_under_a_rank_only_fusion.py`.

```text
kernel and fusion, 3000 queries: other fused scores when only the maxima move {'today': 15, 'decision 12': 0}; bounds under a weight 0
sqlite, today: bounds without the hidden file [0.168577, 0.121996], with it [0.210005, 0.146589], equal False, under a weight 0
sqlite, today: over a base of no words, bounds under a weight 1 of 1
sqlite, amended: bounds without the hidden file [0.231793, 0.231793], with it [0.231793, 0.231793], equal True, under a weight 0
sqlite, amended: over a base of no words, bounds under a weight 0 of 1
postgres, today: bounds without the hidden file [0.168577, 0.121996], with it [0.210005, 0.146589], equal False, under a weight 0
postgres, today: over a base of no words, bounds under a weight 1 of 1
postgres, amended: bounds without the hidden file [0.231793, 0.231793], with it [0.231793, 0.231793], equal True, under a weight 0
postgres, amended: over a base of no words, bounds under a weight 0 of 1
```
