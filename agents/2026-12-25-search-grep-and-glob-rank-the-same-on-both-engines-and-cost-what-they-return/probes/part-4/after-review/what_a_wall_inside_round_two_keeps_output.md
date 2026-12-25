# Output of `what_a_wall_inside_round_two_keeps.py`

Run on 2026-12-25 over `src/` as at `0b0dbfda` with `PYTHONPATH=.:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4:agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/after-review/what_a_wall_inside_round_two_keeps.py`.

```text
today
  whole caller, no wall: statements of round two 3, files 5, threads that scored ['MainThread', 'MainThread']
  whole caller, the wall passes in the first statement of round two: statements of round two 3, files 5, threads that scored ['MainThread', 'MainThread']
    record: Truncated: at the wall-time budget; narrow the query, add globs or ext filters, or scope with paths
  the same, scoped by a glob: statements of round two 3, files 0, threads that scored ['MainThread', 'MainThread']
    record: Truncated: at the wall-time budget; narrow the query, add globs or ext filters, or scope with paths
    record: Truncated: at the candidate window; narrow the query, add globs or ext filters, or scope with paths
  partial caller, no wall: statements of round two 0, files 5, threads that scored ['MainThread']
with decisions 9, 10, 12 and 16
  whole caller, no wall: statements of round two 3, files 5, threads that scored ['vfs-offload', 'vfs-offload']
  whole caller, the wall passes in the first statement of round two: statements of round two 1, files 5, threads that scored ['vfs-offload', 'vfs-offload']
    record: Truncated: at the wall-time budget; narrow the query, add globs or ext filters, or scope with paths
  the same, scoped by a glob: statements of round two 1, files 0, threads that scored ['vfs-offload', 'vfs-offload']
    record: Truncated: at the wall-time budget; narrow the query, add globs or ext filters, or scope with paths
    record: Truncated: at the candidate window; narrow the query, add globs or ext filters, or scope with paths
  partial caller, no wall: statements of round two 0, files 5, threads that scored ['vfs-offload']
```
