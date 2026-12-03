//! The gram plan: the 3-byte sequences a body must hold for the matcher to
//! find a line in it, read off the parse the matcher itself compiles.
//!
//! The walk turns the HIR into a bounded set of variants. Each variant is a
//! list of runs of text that every match of that variant holds, folded by the
//! gram fold so that one plan serves every case mode. The runs at a variant's
//! two ends may still join a neighbour; the runs inside stand alone. A plan is
//! one branch of grams per variant, and a body must hold every gram of at
//! least one branch. Where the walk cannot vouch for adjacency it breaks the
//! run, which requires less and is always sound; it never requires a gram the
//! matcher's reading does not guarantee.
//!
//! The rules, node by node: a literal is its folded text and joins its
//! neighbours. A class of at most `MAX_CLASS_MEMBERS` times the largest case
//! orbit's size is enumerated, folded and deduplicated: one member joins as a
//! literal, two to `MAX_CLASS_MEMBERS` fork a variant each, more break. A byte
//! class reads the same when every member is ASCII. A look-around adds no text
//! and keeps adjacency: in any match the text on its two sides is adjacent. A
//! repetition from 0 breaks; one from 1 or more stands alone, broken on both
//! sides. A capture is its body, a concatenation the product of its parts, an
//! alternation the union of its arms, each bounded by `MAX_VARIANT_WIDTH`. Each
//! run is newline-normalized as a body is, then cut into grams; a variant with
//! no gram leaves the whole plan unconstrained.

use std::collections::BTreeSet;

use regex_syntax::hir::{Class, Hir, HirKind, Literal};

use crate::gram_fold::{GRAM_FOLD_LARGEST_ORBIT, gram_fold};

/// A class forks at most this many members once folded; a larger one breaks the run.
pub const MAX_CLASS_MEMBERS: usize = 8;

/// The ceiling on variants at every step, the glob compiler's arm ceiling;
/// a node that would pass it breaks the run instead.
pub const MAX_VARIANT_WIDTH: usize = 64;

/// A class is enumerated only up to this many code points: the most that can fold to `MAX_CLASS_MEMBERS` keys.
const MAX_CLASS_ENUMERATED: usize = MAX_CLASS_MEMBERS * GRAM_FOLD_LARGEST_ORBIT;

/// One variant: runs of folded text. The first and last may join a neighbour; the others stand alone.
type Fragment = Vec<Vec<u8>>;

/// The plan for `hir`: `None` when a body need hold no gram, else the branches, each its packed
/// grams in ascending order. No two branches are equal, and there are at most `MAX_VARIANT_WIDTH`.
pub fn gram_plan(hir: &Hir) -> Option<Vec<Vec<u32>>> {
    let mut branches: Vec<Vec<u32>> = Vec::new();
    for fragment in node(hir) {
        let mut grams = BTreeSet::new();
        for run in &fragment {
            for window in newline_normalized(run).windows(3) {
                grams.insert(u32::from(window[0]) << 16 | u32::from(window[1]) << 8 | u32::from(window[2]));
            }
        }
        if grams.is_empty() {
            return None;
        }
        let branch: Vec<u32> = grams.into_iter().collect();
        if !branches.contains(&branch) {
            branches.push(branch);
        }
    }
    Some(branches)
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// The variants of one node.
fn node(hir: &Hir) -> Vec<Fragment> {
    match hir.kind() {
        HirKind::Empty | HirKind::Look(_) => vec![identity()],
        HirKind::Literal(Literal(bytes)) => match std::str::from_utf8(bytes) {
            Ok(text) => vec![vec![gram_fold(text.as_bytes())]],
            Err(_) => vec![broken()],
        },
        HirKind::Class(Class::Unicode(class)) => {
            let count: usize = class.ranges().iter().map(|r| r.end() as usize - r.start() as usize + 1).sum();
            if count > MAX_CLASS_ENUMERATED {
                return vec![broken()];
            }
            members(class.ranges().iter().flat_map(|r| r.start()..=r.end()))
        }
        HirKind::Class(Class::Bytes(class)) => {
            if class.ranges().iter().any(|r| !r.end().is_ascii()) {
                return vec![broken()];
            }
            members(class.ranges().iter().flat_map(|r| (r.start()..=r.end()).map(char::from)))
        }
        HirKind::Repetition(repetition) => {
            if repetition.min == 0 {
                return vec![broken()];
            }
            node(&repetition.sub).into_iter().map(standing_alone).collect()
        }
        HirKind::Capture(capture) => node(&capture.sub),
        HirKind::Concat(parts) => parts.iter().fold(vec![identity()], |fragments, part| cross(fragments, node(part))),
        HirKind::Alternation(arms) => {
            let mut union: Vec<Fragment> = Vec::new();
            for arm in arms {
                union.extend(node(arm));
                if union.len() > MAX_VARIANT_WIDTH {
                    return vec![broken()];
                }
            }
            union
        }
    }
}

/// A class's variants: its members folded and deduplicated, one variant a key.
fn members(chars: impl Iterator<Item = char>) -> Vec<Fragment> {
    let mut keys: Vec<Vec<u8>> = Vec::new();
    for c in chars {
        let mut buffer = [0; 4];
        let key = gram_fold(c.encode_utf8(&mut buffer).as_bytes());
        if !keys.contains(&key) {
            keys.push(key);
        }
    }
    if keys.is_empty() || keys.len() > MAX_CLASS_MEMBERS {
        return vec![broken()];
    }
    keys.into_iter().map(|key| vec![key]).collect()
}

/// Every variant joined to every node variant, deduplicated; a product past the ceiling breaks the node instead.
fn cross(fragments: Vec<Fragment>, tails: Vec<Fragment>) -> Vec<Fragment> {
    let tails = if fragments.len() * tails.len() > MAX_VARIANT_WIDTH { vec![broken()] } else { tails };
    let mut out: Vec<Fragment> = Vec::new();
    for fragment in &fragments {
        for tail in &tails {
            let mut joined = fragment.clone();
            joined.last_mut().expect("a fragment holds a run").extend_from_slice(&tail[0]);
            joined.extend(tail[1..].iter().cloned());
            if !out.contains(&joined) {
                out.push(joined);
            }
        }
    }
    out
}

/// Requires nothing and keeps adjacency.
fn identity() -> Fragment {
    vec![Vec::new()]
}

/// Requires nothing and breaks adjacency on both sides.
fn broken() -> Fragment {
    vec![Vec::new(), Vec::new()]
}

/// The fragment with adjacency broken on both sides: its runs stand alone.
fn standing_alone(fragment: Fragment) -> Fragment {
    let mut out = vec![Vec::new()];
    out.extend(fragment);
    out.push(Vec::new());
    out
}

/// A body's newline normalization: `\r\n` and a lone `\r` each become `\n`.
fn newline_normalized(run: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(run.len());
    let mut at = 0;
    while at < run.len() {
        if run[at] == b'\r' {
            out.push(b'\n');
            if run.get(at + 1) == Some(&b'\n') {
                at += 1;
            }
        } else {
            out.push(run[at]);
        }
        at += 1;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::verify::Matcher;
    use regex_syntax::hir::{Capture, ClassBytes, ClassBytesRange};

    /// The plan the matcher keeps for `pattern`, its branches as a set.
    fn plan(pattern: &str, case_insensitive: bool) -> Option<BTreeSet<Vec<u32>>> {
        let matcher = Matcher::new(pattern, case_insensitive).expect("the pattern compiles");
        matcher.gram_plan().map(|branches| branches.iter().cloned().collect())
    }

    /// One branch: the grams of each run, which stand apart.
    fn branch(runs: &[&str]) -> Vec<u32> {
        let mut grams = BTreeSet::new();
        for run in runs {
            for w in run.as_bytes().windows(3) {
                grams.insert(u32::from(w[0]) << 16 | u32::from(w[1]) << 8 | u32::from(w[2]));
            }
        }
        grams.into_iter().collect()
    }

    fn one(runs: &[&str]) -> Option<BTreeSet<Vec<u32>>> {
        Some(BTreeSet::from([branch(runs)]))
    }

    fn each(texts: impl IntoIterator<Item = String>) -> Option<BTreeSet<Vec<u32>>> {
        Some(texts.into_iter().map(|text| branch(&[&text])).collect())
    }

    #[test]
    fn a_look_around_adds_no_text_and_keeps_adjacency() {
        assert_eq!(plan(r"\<kmalloc", false), one(&["kmalloc"]));
        assert_eq!(branch(&["kmalloc"]).len(), 5);
        assert_eq!(plan(r"\b(?:lantern)\b", false), one(&["lantern"]));
        assert_eq!(plan(r"i_count\>", false), one(&["i_count"]));
        assert_eq!(plan(r"\b{start}i_count", false), one(&["i_count"]));
    }

    #[test]
    fn a_class_too_large_to_enumerate_breaks() {
        assert_eq!(plan("[[:alpha:]]_count", false), one(&["_count"]));
        assert_eq!(plan("abc[0-9a-w]def", false), one(&["abc", "def"]));
    }

    #[test]
    fn a_small_class_forks_one_variant_a_member() {
        assert_eq!(plan("x[a[bc]]y", false), each(["xay", "xby", "xcy"].map(String::from)));
        assert_eq!(plan("abc[0-7]def", false), each((0..8).map(|d| format!("abc{d}def"))));
    }

    #[test]
    fn a_class_folds_before_it_is_counted() {
        assert_eq!(plan("abc[a-h]def", true), each(('a'..='h').map(|c| format!("abc{c}def"))));
        assert_eq!(plan("abc[a-i]def", true), one(&["abc", "def"]));
    }

    #[test]
    fn a_case_insensitive_letter_joins_as_text() {
        for (pattern, case_insensitive) in [("(?i)kelvin", false), ("kelvin", true), ("(?i-u)kelvin", false)] {
            assert_eq!(plan(pattern, case_insensitive), one(&["kelvin"]), "{pattern}");
        }
        assert_eq!(plan("\u{212A}elvin", false), one(&["kelvin"]));
    }

    #[test]
    fn a_repetition_from_zero_breaks() {
        assert_eq!(plan("foo(bar)*baz", false), one(&["foo", "baz"]));
    }

    #[test]
    fn a_repetition_from_one_stands_alone() {
        assert_eq!(plan("(abc)+def", false), one(&["abc", "def"]));
        assert_eq!(plan("abc(?:de){2}fgh", false), one(&["abc", "fgh"]));
    }

    #[test]
    fn a_repetition_the_parser_simplifies_is_a_literal() {
        assert_eq!(plan("xa{0}bcd", false), one(&["xbcd"]));
    }

    #[test]
    fn an_alternation_is_the_union_of_its_arms() {
        assert_eq!(plan("min|max", false), each(["min", "max"].map(String::from)));
        let arms: Vec<String> = (0..65).map(|i| format!("a{i:02}")).collect();
        let wide = plan(&format!("needle({})", arms[..64].join("|")), false).expect("a plan");
        assert_eq!(wide.len(), 64);
        assert!(wide.contains(&branch(&["needlea00"])));
        assert_eq!(plan(&format!("needle({})", arms.join("|")), false), one(&["needle"]));
    }

    #[test]
    fn a_product_past_the_ceiling_breaks_its_last_part() {
        assert_eq!(plan("[0-7][0-7]abcd", false).expect("a plan").len(), 64);
        assert_eq!(plan("[0-7][0-7][01]abcd", false), one(&["abcd"]));
    }

    #[test]
    fn a_variant_with_no_gram_leaves_the_plan_unconstrained() {
        assert_eq!(plan("foobar|ab", false), None);
        assert_eq!(plan("", false), None);
    }

    #[test]
    fn an_empty_group_keeps_adjacency() {
        assert_eq!(plan("abc()def", false), one(&["abcdef"]));
    }

    #[test]
    fn a_run_is_newline_normalized() {
        assert_eq!(plan(r"ab\rcd", false), one(&["ab\ncd"]));
        assert_eq!(branch(&["ab\ncd"]).len(), 3);
    }

    #[test]
    fn a_literal_that_is_not_utf8_breaks() {
        let byte = Hir::capture(Capture { index: 1, name: None, sub: Box::new(Hir::literal(vec![0xFF])) });
        let hir = Hir::concat(vec![Hir::literal(*b"abc"), byte, Hir::literal(*b"def")]);
        assert_eq!(gram_plan(&hir), Some(vec![branch(&["abc", "def"])]));
    }

    #[test]
    fn a_byte_class_with_a_member_above_ascii_breaks() {
        let class = ClassBytes::new([ClassBytesRange::new(b'x', b'x'), ClassBytesRange::new(0x80, 0x80)]);
        let hir = Hir::concat(vec![Hir::literal(*b"abc"), Hir::class(Class::Bytes(class)), Hir::literal(*b"def")]);
        assert_eq!(gram_plan(&hir), Some(vec![branch(&["abc", "def"])]));
    }
}
