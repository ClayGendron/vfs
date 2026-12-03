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
//!
//! The walk's work is linear in the pattern's length. Every run but a variant's
//! last is a link of one chain the walk shares among its variants, interned so
//! that equal runs after equal links are one link; a step copies only the runs
//! it touches, never a variant's whole past.

use std::collections::{BTreeSet, HashMap, HashSet};
use std::rc::Rc;

use regex_syntax::hir::{Class, Hir, HirKind, Literal};

use crate::gram_fold::{GRAM_FOLD_LARGEST_ORBIT, gram_fold};
use crate::grams::gram_key;

/// A class forks at most this many members once folded; a larger one breaks the run.
pub const MAX_CLASS_MEMBERS: usize = 8;

/// The ceiling on variants at every step, the glob compiler's arm ceiling;
/// a node that would pass it breaks the run instead.
pub const MAX_VARIANT_WIDTH: usize = 64;

/// A class is enumerated only up to this many code points: the most that can fold to `MAX_CLASS_MEMBERS` keys.
const MAX_CLASS_ENUMERATED: usize = MAX_CLASS_MEMBERS * GRAM_FOLD_LARGEST_ORBIT;

/// One variant: runs of folded text. Every run but `last` is in the chain from `closed`, newest
/// first. The oldest run and `last` may join a neighbour; the others stand alone.
struct Fragment {
    closed: Option<usize>,
    last: Vec<u8>,
}

/// One closed run and the link before it.
struct Link {
    before: Option<usize>,
    run: Rc<[u8]>,
}

/// The plan for `hir`: `None` when a body need hold no gram, else the branches, each its packed
/// grams in ascending order. No two branches are equal, and there are at most `MAX_VARIANT_WIDTH`.
pub fn gram_plan(hir: &Hir) -> Option<Vec<Vec<u32>>> {
    walked(hir).0
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// The plan for `hir` and the walk's work: the run bytes it copied or hashed, plus one for each run it touched.
fn walked(hir: &Hir) -> (Option<Vec<Vec<u32>>>, usize) {
    let mut walk = Walk::default();
    let fragments = walk.node(hir);
    let mut branches: Vec<Vec<u32>> = Vec::new();
    let mut seen: HashSet<Vec<u32>> = HashSet::new();
    for fragment in &fragments {
        let mut grams = BTreeSet::new();
        for run in walk.chain(fragment.closed).map(|run| &run[..]).chain([&fragment.last[..]]) {
            for window in newline_normalized(run).windows(3) {
                grams.insert(gram_key(window));
            }
        }
        if grams.is_empty() {
            return (None, walk.work);
        }
        let branch: Vec<u32> = grams.into_iter().collect();
        if seen.insert(branch.clone()) {
            branches.push(branch);
        }
    }
    (Some(branches), walk.work)
}

/// The closed runs of every variant, interned, and the work spent so far.
#[derive(Default)]
struct Walk {
    links: Vec<Link>,
    index: HashMap<(Option<usize>, Rc<[u8]>), usize>,
    work: usize,
}

impl Walk {
    /// The variants of one node.
    fn node(&mut self, hir: &Hir) -> Vec<Fragment> {
        match hir.kind() {
            HirKind::Empty | HirKind::Look(_) => vec![open(Vec::new())],
            HirKind::Literal(Literal(bytes)) => match std::str::from_utf8(bytes) {
                Ok(text) => vec![open(gram_fold(text.as_bytes()))],
                Err(_) => vec![self.broken()],
            },
            HirKind::Class(Class::Unicode(class)) => {
                let count: usize = class.ranges().iter().map(|r| r.end() as usize - r.start() as usize + 1).sum();
                if count > MAX_CLASS_ENUMERATED {
                    return vec![self.broken()];
                }
                self.members(class.ranges().iter().flat_map(|r| r.start()..=r.end()))
            }
            HirKind::Class(Class::Bytes(class)) => {
                if class.ranges().iter().any(|r| !r.end().is_ascii()) {
                    return vec![self.broken()];
                }
                self.members(class.ranges().iter().flat_map(|r| (r.start()..=r.end()).map(char::from)))
            }
            HirKind::Repetition(repetition) => {
                if repetition.min == 0 {
                    return vec![self.broken()];
                }
                let fragments = self.node(&repetition.sub);
                fragments.into_iter().map(|fragment| self.standing_alone(fragment)).collect()
            }
            HirKind::Capture(capture) => self.node(&capture.sub),
            HirKind::Concat(parts) => {
                let mut fragments = vec![open(Vec::new())];
                for part in parts {
                    let tails = self.node(part);
                    fragments = self.cross(fragments, tails);
                }
                fragments
            }
            HirKind::Alternation(arms) => {
                let mut union: Vec<Fragment> = Vec::new();
                for arm in arms {
                    union.extend(self.node(arm));
                    if union.len() > MAX_VARIANT_WIDTH {
                        return vec![self.broken()];
                    }
                }
                union
            }
        }
    }

    /// A class's variants: its members folded and deduplicated, one variant a key.
    fn members(&mut self, chars: impl Iterator<Item = char>) -> Vec<Fragment> {
        let mut keys: Vec<Vec<u8>> = Vec::new();
        for c in chars {
            let mut buffer = [0; 4];
            let key = gram_fold(c.encode_utf8(&mut buffer).as_bytes());
            if !keys.contains(&key) {
                keys.push(key);
            }
        }
        if keys.is_empty() || keys.len() > MAX_CLASS_MEMBERS {
            return vec![self.broken()];
        }
        keys.into_iter().map(open).collect()
    }

    /// Every variant joined to every node variant, deduplicated; a product past the ceiling breaks the node instead.
    fn cross(&mut self, fragments: Vec<Fragment>, tails: Vec<Fragment>) -> Vec<Fragment> {
        let tails = if fragments.len() * tails.len() > MAX_VARIANT_WIDTH { vec![self.broken()] } else { tails };
        let tails: Vec<(Vec<Rc<[u8]>>, Vec<u8>)> = tails.into_iter().map(|tail| (self.runs(tail.closed), tail.last)).collect();
        // The variants on the left are distinct, and one tail keeps them so: only a fork can repeat a variant.
        let forks = tails.len() > 1;
        let mut seen: HashSet<(Option<usize>, Vec<u8>)> = HashSet::new();
        let mut out: Vec<Fragment> = Vec::new();
        for Fragment { closed, mut last } in fragments {
            for (at, (runs, tail_last)) in tails.iter().enumerate() {
                let mut joined = if at + 1 < tails.len() { self.copied(&last) } else { std::mem::take(&mut last) };
                let fragment = match runs.split_first() {
                    None => {
                        self.work += tail_last.len();
                        joined.extend_from_slice(tail_last);
                        Fragment { closed, last: joined }
                    }
                    Some((first, rest)) => {
                        self.work += first.len();
                        joined.extend_from_slice(first);
                        let mut link = self.close(closed, Rc::from(joined));
                        for run in rest {
                            link = self.close(Some(link), Rc::clone(run));
                        }
                        Fragment { closed: Some(link), last: self.copied(tail_last) }
                    }
                };
                if !forks || seen.insert((fragment.closed, self.copied(&fragment.last))) {
                    out.push(fragment);
                }
            }
        }
        out
    }

    /// The fragment with adjacency broken on both sides: its runs stand alone.
    fn standing_alone(&mut self, fragment: Fragment) -> Fragment {
        let runs = self.runs(fragment.closed);
        let mut link = self.close(None, Rc::from(&[][..]));
        for run in runs {
            link = self.close(Some(link), run);
        }
        link = self.close(Some(link), Rc::from(fragment.last));
        Fragment { closed: Some(link), last: Vec::new() }
    }

    /// Requires nothing and breaks adjacency on both sides.
    fn broken(&mut self) -> Fragment {
        Fragment { closed: Some(self.close(None, Rc::from(&[][..]))), last: Vec::new() }
    }

    /// The link for `run` closed after `before`, the same link wherever the same runs were closed.
    fn close(&mut self, before: Option<usize>, run: Rc<[u8]>) -> usize {
        self.work += run.len() + 1;
        let Walk { links, index, .. } = self;
        *index.entry((before, Rc::clone(&run))).or_insert_with(|| {
            links.push(Link { before, run });
            links.len() - 1
        })
    }

    /// The closed runs from `link`, oldest first.
    fn runs(&mut self, link: Option<usize>) -> Vec<Rc<[u8]>> {
        let mut runs: Vec<Rc<[u8]>> = self.chain(link).cloned().collect();
        self.work += runs.len();
        runs.reverse();
        runs
    }

    /// The closed runs from `link`, newest first.
    fn chain(&self, mut link: Option<usize>) -> impl Iterator<Item = &Rc<[u8]>> {
        std::iter::from_fn(move || {
            let at = &self.links[link?];
            link = at.before;
            Some(&at.run)
        })
    }

    /// A counted copy of a run.
    fn copied(&mut self, run: &[u8]) -> Vec<u8> {
        self.work += run.len() + 1;
        run.to_vec()
    }
}

/// One run that may join a neighbour on either side.
fn open(run: Vec<u8>) -> Fragment {
    Fragment { closed: None, last: run }
}

/// A body's newline normalization: `\r\n` and a lone `\r` each become `\n`. Must equal the body side's
/// `normalize_content` in `vfs.models.code_grams`: a run that normalizes otherwise requires grams no body holds.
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
                grams.insert(gram_key(w));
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

    /// The walk's work on `shape` repeated `n` times.
    fn work(shape: &str, n: usize) -> usize {
        walked(&regex_syntax::parse(&shape.repeat(n)).expect("the pattern parses")).1
    }

    #[test]
    fn the_walks_work_is_linear_in_the_patterns_length() {
        let works = ["[ab]c", "(?:ab|cd)e", "[0-7][xy]q"].map(|shape| (shape, work(shape, 400), work(shape, 800)));
        assert!(works.iter().all(|&(_, at_n, at_2n)| at_2n * 10 <= at_n * 22), "{works:?}");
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
    fn a_run_normalizes_newlines_as_a_body_does() {
        assert_eq!(newline_normalized(b"a\r\nb\rc\nd\r\r\n"), b"a\nb\nc\nd\n\n");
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
