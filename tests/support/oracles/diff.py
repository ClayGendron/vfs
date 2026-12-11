"""Pure-Python reference oracle for ``crates/vfs-core/src/diff.rs``.

Not shipped in the wheel and never called at runtime: pins exact ``\\n``-line
diff counting via textbook O(NM) longest-common-subsequence dynamic programming.
"""

from __future__ import annotations


def split_diff_lines(text: str) -> list[str]:
    """Split *text* into ``\\n``-terminated lines (empty -> ``[]``)."""
    if not text:
        return []
    parts = text.split("\n")
    if text.endswith("\n"):
        return [f"{part}\n" for part in parts[:-1]]
    return [*(f"{part}\n" for part in parts[:-1]), parts[-1]]


def oracle_line_diff_stats(old: str, new: str) -> tuple[int, int]:
    """Exact ``(lines_added, lines_removed)`` via O(NM) LCS dynamic programming."""
    a = split_diff_lines(old)
    b = split_diff_lines(new)
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = dp[i + 1][j + 1] + 1 if a[i] == b[j] else max(dp[i + 1][j], dp[i][j + 1])
    lcs = dp[0][0]
    return (m - lcs, n - lcs)
