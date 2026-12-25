# Output of `what_the_rule_moves_in_the_recorded_rankings.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/what_the_rule_moves_in_the_recorded_rankings.py`.

```text
golden set: 40 queries, 1540 chunks
  shipped: top tens that differ from the recorded 0, later blocks 38 of 38, {'ndcg@10': 0.7589, 'mrr@10': 0.9833, 'recall@10': 0.4134, 'recall@50': 0.7852}
  with the rule: top tens that differ from the recorded 0, later blocks 38 of 38, {'ndcg@10': 0.7589, 'mrr@10': 0.9833, 'recall@10': 0.4134, 'recall@50': 0.7852}
  fidelity check, shipped: holds
  fidelity check, with the rule: holds
```
