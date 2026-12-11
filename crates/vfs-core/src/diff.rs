//! Bounded line-diff counting for file versions: exact `(lines_added, lines_removed)`
//! via byte-level prefix/suffix trimming and forward-only Myers O(ND).
//!
//! Lines terminate at `\n` (matching Unix `diff(1)`, Plan 9 `diff(1)`, `git diff`, and
//! `verify.rs`); a trailing `\n` does not invent an extra empty line, and `\r\n` stays
//! attached so CRLF-to-LF conversions count as line edits.
//!
//! Because only line counts are needed (never the edit script), Myers runs forward-only
//! with O(D) memory and zero trace storage: once the shortest edit distance `D` is found
//! between trimmed slices of lengths `n` and `m`,
//! `added = (D + m - n) / 2` and `removed = (D - (m - n)) / 2`.

use memchr::{memchr, memchr_iter, memrchr};
use rayon::prelude::*;

/// Default shortest-edit-distance cap (`added + removed`). Keeps worst-case work
/// bounded to ~17 ms off the GIL and ~32 KiB of scratch memory.
pub const DEFAULT_MAX_EDIT_DISTANCE: usize = 4_096;

/// Combined byte ceiling on the *post-trim* changed middle when both sides remain
/// non-empty, preventing huge line-vector allocations on multi-megabyte full rewrites
/// while keeping arbitrary-size appends, prepends, and small localized edits exact.
pub const DEFAULT_MAX_CHANGED_BYTES: usize = 2 * 1024 * 1024;

const PARALLEL_PAIR_THRESHOLD: usize = 16;
const PARALLEL_BYTE_THRESHOLD: usize = 64 * 1024;

/// Count `\n`-terminated lines in *bytes* (zero for empty; a trailing `\n` does not
/// add an empty trailing line).
pub fn count_lines(bytes: &[u8]) -> usize {
    if bytes.is_empty() {
        return 0;
    }
    let newlines = memchr_iter(b'\n', bytes).count();
    if bytes[bytes.len() - 1] == b'\n' { newlines } else { newlines + 1 }
}

/// Exact `(lines_added, lines_removed)` between *old* and *new*, or `None` when the
/// post-trim changed region exceeds `DEFAULT_MAX_CHANGED_BYTES` or shortest edit
/// distance exceeds `max_edit_distance`.
///
/// Pure creates, clears, identical bodies, and single-sided insertions/deletions
/// (including arbitrary-size appends and prepends) finish in O(N) byte scanning with
/// O(1) memory and are never capped by `max_edit_distance`.
pub fn line_diff_stats(old: &[u8], new: &[u8], max_edit_distance: usize) -> Option<(usize, usize)> {
    if old == new {
        return Some((0, 0));
    }
    let (old_mid, new_mid) = trim_byte_lines(old, new);
    if old_mid.is_empty() {
        return Some((count_lines(new_mid), 0));
    }
    if new_mid.is_empty() {
        return Some((0, count_lines(old_mid)));
    }
    if old_mid.len().saturating_add(new_mid.len()) > DEFAULT_MAX_CHANGED_BYTES {
        return None;
    }

    let a = split_lines(old_mid);
    let b = split_lines(new_mid);
    let n = a.len();
    let m = b.len();
    if max_edit_distance == 0 || n.abs_diff(m) > max_edit_distance {
        return None;
    }

    let ah: Vec<u64> = a.iter().map(|line| fnv1a_64(line)).collect();
    let bh: Vec<u64> = b.iter().map(|line| fnv1a_64(line)).collect();

    let limit = max_edit_distance.min(n + m);
    let mut v = vec![0usize; 2 * limit + 1];

    for d in 0..=limit {
        let lo = limit - d;
        let hi = limit + d;
        let mut idx = lo;
        while idx <= hi {
            let mut x = if idx == lo || (idx != hi && v[idx - 1] < v[idx + 1]) {
                v[idx + 1]
            } else {
                v[idx - 1] + 1
            };
            let mut y = x + limit - idx;
            while x < n && y < m && ah[x] == bh[y] && a[x] == b[y] {
                x += 1;
                y += 1;
            }
            v[idx] = x;
            if x >= n && y >= m {
                let added = (d + m - n) / 2;
                let removed = (d + n - m) / 2;
                return Some((added, removed));
            }
            idx += 2;
        }
    }
    None
}

/// Compute [`line_diff_stats`] for every `(old, new)` pair in order, running in parallel
/// across worker threads once the batch is large enough to amortize rayon dispatch.
pub fn line_diff_stats_batch(
    pairs: &[(&[u8], &[u8])],
    max_edit_distance: usize,
) -> Vec<Option<(usize, usize)>> {
    let total_bytes: usize = pairs.iter().map(|(a, b)| a.len().saturating_add(b.len())).sum();
    if pairs.len() >= PARALLEL_PAIR_THRESHOLD || total_bytes >= PARALLEL_BYTE_THRESHOLD {
        pairs.par_iter().map(|(a, b)| line_diff_stats(a, b, max_edit_distance)).collect()
    } else {
        pairs.iter().map(|(a, b)| line_diff_stats(a, b, max_edit_distance)).collect()
    }
}

#[inline]
fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut h: u64 = 0xcbf2_9ce4_8422_2325;
    for &b in bytes {
        h ^= u64::from(b);
        h = h.wrapping_mul(0x0100_0000_01b3);
    }
    h
}

fn split_lines(bytes: &[u8]) -> Vec<&[u8]> {
    if bytes.is_empty() {
        return Vec::new();
    }
    let mut out = Vec::new();
    let mut start = 0usize;
    for pos in memchr_iter(b'\n', bytes) {
        out.push(&bytes[start..=pos]);
        start = pos + 1;
    }
    if start < bytes.len() {
        out.push(&bytes[start..]);
    }
    out
}

/// Trim identical leading and trailing complete `\n`-terminated lines directly on raw
/// bytes so unchanged outer regions allocate zero line slices.
fn trim_byte_lines<'a>(old: &'a [u8], new: &'a [u8]) -> (&'a [u8], &'a [u8]) {
    let min_len = old.len().min(new.len());
    let mut pref = 0usize;
    while pref + 8 <= min_len && old[pref..pref + 8] == new[pref..pref + 8] {
        pref += 8;
    }
    while pref < min_len && old[pref] == new[pref] {
        pref += 1;
    }
    let line_pref = if pref == old.len() && pref == new.len() {
        pref
    } else {
        memrchr(b'\n', &old[..pref]).map_or(0, |pos| pos + 1)
    };

    let old_rem = &old[line_pref..];
    let new_rem = &new[line_pref..];

    let rem_min = old_rem.len().min(new_rem.len());
    let mut suff = 0usize;
    while suff + 8 <= rem_min
        && old_rem[old_rem.len() - suff - 8..old_rem.len() - suff]
            == new_rem[new_rem.len() - suff - 8..new_rem.len() - suff]
    {
        suff += 8;
    }
    while suff < rem_min && old_rem[old_rem.len() - suff - 1] == new_rem[new_rem.len() - suff - 1] {
        suff += 1;
    }

    let mut line_suff = suff;
    if line_suff > 0 {
        let old_cut = old_rem.len() - line_suff;
        let new_cut = new_rem.len() - line_suff;
        let ok_old = old_cut == 0 || old_rem[old_cut - 1] == b'\n';
        let ok_new = new_cut == 0 || new_rem[new_cut - 1] == b'\n';
        if !(ok_old && ok_new) {
            line_suff = match memchr(b'\n', &old_rem[old_cut..]) {
                Some(pos) => line_suff - (pos + 1),
                None => 0,
            };
        }
    }

    (&old_rem[..old_rem.len() - line_suff], &new_rem[..new_rem.len() - line_suff])
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Exact O(NM) DP LCS reference oracle for small inputs.
    fn oracle_diff(old: &[u8], new: &[u8]) -> (usize, usize) {
        let a = split_lines(old);
        let b = split_lines(new);
        let n = a.len();
        let m = b.len();
        let mut dp = vec![vec![0usize; m + 1]; n + 1];
        for i in (0..n).rev() {
            for j in (0..m).rev() {
                dp[i][j] = if a[i] == b[j] {
                    dp[i + 1][j + 1] + 1
                } else {
                    dp[i + 1][j].max(dp[i][j + 1])
                };
            }
        }
        let lcs = dp[0][0];
        (m - lcs, n - lcs)
    }

    #[test]
    fn count_lines_matches_unix_law() {
        assert_eq!(count_lines(b""), 0);
        assert_eq!(count_lines(b"a"), 1);
        assert_eq!(count_lines(b"a\n"), 1);
        assert_eq!(count_lines(b"a\nb"), 2);
        assert_eq!(count_lines(b"a\nb\n"), 2);
        assert_eq!(count_lines(b"\n"), 1);
        assert_eq!(count_lines(b"\n\n"), 2);
        assert_eq!(count_lines("a\u{2028}b\x0cc".as_bytes()), 1);
    }

    #[test]
    fn exact_cases_including_single_line_and_empty_edges() {
        type Case<'a> = (&'a [u8], &'a [u8], (usize, usize));
        let cases: &[Case<'_>] = &[
            (b"", b"", (0, 0)),
            (b"", b"a\nb\n", (2, 0)),
            (b"a\nb\n", b"", (0, 2)),
            (b"a\nb\n", b"a\nb\n", (0, 0)),
            (b"a\nc\n", b"a\nb\nc\n", (1, 0)),
            (b"a\nb\nc\n", b"a\nc\n", (0, 1)),
            (b"a\nb", b"a\nb\nb", (1, 0)),
            (b"a\nb\n", b"a\nb\nb\n", (1, 0)),
            (b"a\n", b"a", (1, 1)),
            (b"a", b"a\n", (1, 1)),
            (b"a\r\n", b"a\n", (1, 1)),
            (b"xb\n", b"yb\n", (1, 1)),
            (b"x", b"yx", (1, 1)),
            ("a\u{2028}".as_bytes(), "a\u{2028}b".as_bytes(), (1, 1)),
            (b"a\x0cb\n", b"a\x0cb\nc\n", (1, 0)),
        ];
        for &(old, new, expected) in cases {
            assert_eq!(oracle_diff(old, new), expected, "oracle mismatch on ({old:?}, {new:?})");
            assert_eq!(
                line_diff_stats(old, new, DEFAULT_MAX_EDIT_DISTANCE),
                Some(expected),
                "kernel mismatch on ({old:?}, {new:?})"
            );
        }
    }

    #[test]
    fn adversarial_repetitive_lines_stay_exact() {
        let old = "line1\nline2\n".repeat(450);
        let new = "line1\nchanged\n".repeat(450);
        assert_eq!(line_diff_stats(old.as_bytes(), new.as_bytes(), DEFAULT_MAX_EDIT_DISTANCE), Some((450, 450)));
    }

    #[test]
    fn large_append_past_changed_byte_cap_is_still_exact() {
        let base = "record line padding text here 0123456789\n".repeat(60_000); // > 2.4 MiB
        let mut appended = base.clone();
        appended.push_str("tail line\n");
        assert_eq!(line_diff_stats(base.as_bytes(), appended.as_bytes(), DEFAULT_MAX_EDIT_DISTANCE), Some((1, 0)));
    }

    #[test]
    fn respects_max_edit_distance_and_changed_byte_caps() {
        let old = "line1\nline2\n".repeat(20);
        let new = "line1\nchanged\n".repeat(20);
        assert_eq!(line_diff_stats(old.as_bytes(), new.as_bytes(), 39), None);
        assert_eq!(line_diff_stats(old.as_bytes(), new.as_bytes(), 40), Some((20, 20)));

        let big_old = "a".repeat(DEFAULT_MAX_CHANGED_BYTES / 2 + 100);
        let big_new = "b".repeat(DEFAULT_MAX_CHANGED_BYTES / 2 + 100);
        assert_eq!(line_diff_stats(big_old.as_bytes(), big_new.as_bytes(), DEFAULT_MAX_EDIT_DISTANCE), None);
    }

    #[test]
    fn zero_max_edit_distance_does_not_panic() {
        assert_eq!(line_diff_stats(b"a\n", b"a\n", 0), Some((0, 0)));
        assert_eq!(line_diff_stats(b"", b"a\n", 0), Some((1, 0)));
        assert_eq!(line_diff_stats(b"a\n", b"", 0), Some((0, 1)));
        assert_eq!(line_diff_stats(b"a\n", b"b\n", 0), None);
        assert_eq!(line_diff_stats(b"a\nb\n", b"a\nc\n", 0), None);
    }

    #[test]
    fn batch_matches_single_across_sequential_and_parallel_paths() {
        let pairs_owned: Vec<(String, String)> = (0..32)
            .map(|i| (format!("a\nline {i}\nc\n"), format!("a\nedit {i}\nextra\nc\n")))
            .collect();
        let refs: Vec<(&[u8], &[u8])> = pairs_owned.iter().map(|(a, b)| (a.as_bytes(), b.as_bytes())).collect();
        let small = line_diff_stats_batch(&refs[..4], DEFAULT_MAX_EDIT_DISTANCE);
        let large = line_diff_stats_batch(&refs, DEFAULT_MAX_EDIT_DISTANCE);
        assert_eq!(small, vec![Some((2, 1)); 4]);
        assert_eq!(large, vec![Some((2, 1)); 32]);
    }

    #[test]
    fn exhaustive_small_strings_match_dp_oracle() {
        let atoms = ["", "a", "b", "\n", "a\n", "b\n", "a\nb", "a\nb\n", "a\na\n", "b\na"];
        for &old in &atoms {
            for &new in &atoms {
                let want = oracle_diff(old.as_bytes(), new.as_bytes());
                assert_eq!(
                    line_diff_stats(old.as_bytes(), new.as_bytes(), DEFAULT_MAX_EDIT_DISTANCE),
                    Some(want),
                    "old={old:?} new={new:?}"
                );
            }
        }
    }
}
