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
//! The walk's work is linear in the pattern's length. A variant is one rope of
//! bytes and breaks, a break ending a run, and every step joins two ropes in
//! constant time, however deep the nesting beneath them. Equal variants are
//! found by a hash of the rope and confirmed by a comparison that skips what the
//! two share, so a fork that folds back to one variant copies nothing.

use std::collections::hash_map::RandomState;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::hash::BuildHasher;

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

/// The prime the rope hash is taken modulo, 2^61 - 1.
const MODULUS: u64 = (1 << 61) - 1;

/// A break's symbol in the rope hash; a byte's is its value plus one.
const BREAK_SYMBOL: u64 = 257;

/// The variant that holds nothing and joins on both sides: a concatenation's start.
const EMPTY: usize = 0;

/// The variant that requires nothing and breaks adjacency on both sides.
const BROKEN: usize = 1;

/// One piece of a variant's rope. The runs at the rope's two ends may join a neighbour; the others stand alone.
enum Piece {
    Text(Box<[u8]>),
    Break,
    Join(usize, usize),
}

/// A rope node, with its length in bytes and breaks and its polynomial hash.
struct Node {
    piece: Piece,
    len: usize,
    hash: u64,
    power: u64,
}

/// The plan for `hir`: `None` when a body need hold no gram, else the branches, each its packed
/// grams in ascending order. No two branches are equal, and there are at most `MAX_VARIANT_WIDTH`.
pub fn gram_plan(hir: &Hir) -> Option<Vec<Vec<u32>>> {
    walked(hir).0
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// The plan for `hir` and the walk's work: the bytes it hashed, compared or read, plus one for each node it made or visited.
fn walked(hir: &Hir) -> (Option<Vec<Vec<u32>>>, usize) {
    let mut walk = Walk::new();
    let variants = walk.node(hir);
    let mut branches: Vec<Vec<u32>> = Vec::new();
    let mut seen: HashSet<Vec<u32>> = HashSet::new();
    for &variant in &variants {
        let grams = walk.grams(variant);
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

/// The ropes of every variant, the hash's base, and the work spent so far.
struct Walk {
    nodes: Vec<Node>,
    base: u64,
    work: usize,
}

impl Walk {
    /// A walk holding the empty and the broken variant, with a base drawn afresh so that no pattern is built to collide.
    /// A hash only proposes a pair and the comparison decides it, so no plan depends on the draw.
    fn new() -> Self {
        let base = 2 + RandomState::new().hash_one(MODULUS) % (MODULUS - 3);
        let empty = Node { piece: Piece::Text(Box::default()), len: 0, hash: 0, power: 1 };
        let broken = Node { piece: Piece::Break, len: 1, hash: BREAK_SYMBOL, power: base };
        Walk { nodes: vec![empty, broken], base, work: 0 }
    }

    /// The variants of one node.
    fn node(&mut self, hir: &Hir) -> Vec<usize> {
        match hir.kind() {
            HirKind::Empty | HirKind::Look(_) => vec![EMPTY],
            HirKind::Literal(Literal(bytes)) => match std::str::from_utf8(bytes) {
                Ok(text) => vec![self.text(gram_fold(text.as_bytes()))],
                Err(_) => vec![BROKEN],
            },
            HirKind::Class(Class::Unicode(class)) => {
                let count: usize = class.ranges().iter().map(|r| r.end() as usize - r.start() as usize + 1).sum();
                if count > MAX_CLASS_ENUMERATED {
                    return vec![BROKEN];
                }
                self.members(class.ranges().iter().flat_map(|r| r.start()..=r.end()))
            }
            HirKind::Class(Class::Bytes(class)) => {
                if class.ranges().iter().any(|r| !r.end().is_ascii()) {
                    return vec![BROKEN];
                }
                self.members(class.ranges().iter().flat_map(|r| (r.start()..=r.end()).map(char::from)))
            }
            HirKind::Repetition(repetition) => {
                if repetition.min == 0 {
                    return vec![BROKEN];
                }
                let variants = self.node(&repetition.sub);
                variants.into_iter().map(|variant| self.standing_alone(variant)).collect()
            }
            HirKind::Capture(capture) => self.node(&capture.sub),
            HirKind::Concat(parts) => {
                let mut variants = vec![EMPTY];
                for part in parts {
                    let tails = self.node(part);
                    variants = self.cross(variants, tails);
                }
                variants
            }
            HirKind::Alternation(arms) => {
                let mut union: Vec<usize> = Vec::new();
                for arm in arms {
                    union.extend(self.node(arm));
                    if union.len() > MAX_VARIANT_WIDTH {
                        return vec![BROKEN];
                    }
                }
                union
            }
        }
    }

    /// A class's variants: its members folded and deduplicated, one variant a key.
    fn members(&mut self, chars: impl Iterator<Item = char>) -> Vec<usize> {
        let mut keys: Vec<Vec<u8>> = Vec::new();
        for c in chars {
            let mut buffer = [0; 4];
            let key = gram_fold(c.encode_utf8(&mut buffer).as_bytes());
            if !keys.contains(&key) {
                keys.push(key);
            }
        }
        if keys.is_empty() || keys.len() > MAX_CLASS_MEMBERS {
            return vec![BROKEN];
        }
        keys.into_iter().map(|key| self.text(key)).collect()
    }

    /// Every variant joined to every node variant, deduplicated; a product past the ceiling breaks the node instead.
    fn cross(&mut self, variants: Vec<usize>, tails: Vec<usize>) -> Vec<usize> {
        let tails = if variants.len() * tails.len() > MAX_VARIANT_WIDTH { vec![BROKEN] } else { tails };
        // The variants on the left are distinct, and one tail keeps them so: only a fork can repeat a variant.
        let forks = tails.len() > 1;
        let mut seen = HashMap::new();
        let mut out: Vec<usize> = Vec::new();
        for &variant in &variants {
            for &tail in &tails {
                let joined = self.join(variant, tail);
                if !forks || self.first_seen(&mut seen, joined) {
                    out.push(joined);
                }
            }
        }
        out
    }

    /// The variant with adjacency broken on both sides: its runs stand alone.
    fn standing_alone(&mut self, variant: usize) -> usize {
        let opened = self.join(BROKEN, variant);
        self.join(opened, BROKEN)
    }

    /// A rope of one run of folded text.
    fn text(&mut self, bytes: Vec<u8>) -> usize {
        if bytes.is_empty() {
            return EMPTY;
        }
        self.work += bytes.len() + 1;
        let (mut hash, mut power) = (0, 1);
        for &byte in &bytes {
            hash = (multiply(hash, self.base) + u64::from(byte) + 1) % MODULUS;
            power = multiply(power, self.base);
        }
        self.push(Node { len: bytes.len(), piece: Piece::Text(bytes.into_boxed_slice()), hash, power })
    }

    /// The rope of `left` followed by `right`, in constant time.
    fn join(&mut self, left: usize, right: usize) -> usize {
        let (a, b) = (&self.nodes[left], &self.nodes[right]);
        if a.len == 0 {
            return right;
        }
        if b.len == 0 {
            return left;
        }
        self.work += 1;
        let hash = (multiply(a.hash, b.power) + b.hash) % MODULUS;
        let node = Node { piece: Piece::Join(left, right), len: a.len + b.len, hash, power: multiply(a.power, b.power) };
        self.push(node)
    }

    fn push(&mut self, node: Node) -> usize {
        self.nodes.push(node);
        self.nodes.len() - 1
    }

    /// Whether no rope equal to `rope` is in `seen` yet; records it if so.
    fn first_seen(&mut self, seen: &mut HashMap<(usize, u64), Vec<usize>>, rope: usize) -> bool {
        let key = (self.nodes[rope].len, self.nodes[rope].hash);
        let earlier = seen.remove(&key).unwrap_or_default();
        let fresh = !earlier.iter().any(|&other| self.same(other, rope));
        let bucket = seen.entry(key).or_insert(earlier);
        if fresh {
            bucket.push(rope);
        }
        fresh
    }

    /// Whether two ropes spell the same bytes and breaks. A node both reach at the same offset is skipped whole.
    fn same(&mut self, a: usize, b: usize) -> bool {
        if a == b {
            return true;
        }
        if (self.nodes[a].len, self.nodes[a].hash) != (self.nodes[b].len, self.nodes[b].hash) {
            return false;
        }
        let (mut left, mut right) = (vec![a], vec![b]);
        let (mut left_at, mut right_at) = (0, 0);
        while let (Some(&x), Some(&y)) = (left.last(), right.last()) {
            self.work += 1;
            if x == y && left_at == 0 && right_at == 0 {
                left.pop();
                right.pop();
                continue;
            }
            let (x_len, y_len) = (self.nodes[x].len, self.nodes[y].len);
            match (&self.nodes[x].piece, &self.nodes[y].piece) {
                (&Piece::Join(p, q), Piece::Join(..)) if x_len >= y_len => expand(&mut left, p, q),
                (&Piece::Join(p, q), Piece::Text(_) | Piece::Break) => expand(&mut left, p, q),
                (_, &Piece::Join(p, q)) => expand(&mut right, p, q),
                (x_piece, y_piece) => {
                    let n = (x_len - left_at).min(y_len - right_at);
                    let equal = match (x_piece, y_piece) {
                        (Piece::Text(s), Piece::Text(t)) => s[left_at..left_at + n] == t[right_at..right_at + n],
                        (Piece::Break, Piece::Break) => true,
                        _ => false,
                    };
                    if !equal {
                        return false;
                    }
                    self.work += n;
                    (left_at, right_at) = (left_at + n, right_at + n);
                    if left_at == x_len {
                        left.pop();
                        left_at = 0;
                    }
                    if right_at == y_len {
                        right.pop();
                        right_at = 0;
                    }
                }
            }
        }
        left.is_empty() && right.is_empty()
    }

    /// The grams of a variant's runs, each newline-normalized as a body is.
    fn grams(&mut self, variant: usize) -> BTreeSet<u32> {
        let mut grams = BTreeSet::new();
        let mut run: Vec<u8> = Vec::new();
        let mut pending = vec![variant];
        while let Some(at) = pending.pop() {
            self.work += 1;
            match &self.nodes[at].piece {
                Piece::Join(left, right) => pending.extend([*right, *left]),
                Piece::Text(bytes) => {
                    self.work += bytes.len();
                    run.extend_from_slice(bytes);
                }
                Piece::Break => cut(&mut grams, &mut run),
            }
        }
        cut(&mut grams, &mut run);
        grams
    }
}

/// Push a node's two halves so that `left` is read first.
fn expand(stack: &mut Vec<usize>, left: usize, right: usize) {
    stack.pop();
    stack.extend([right, left]);
}

/// Cut a finished run into grams and start the next.
fn cut(grams: &mut BTreeSet<u32>, run: &mut Vec<u8>) {
    for window in newline_normalized(run).windows(3) {
        grams.insert(gram_key(window));
    }
    run.clear();
}

/// The product of two residues modulo `MODULUS`.
fn multiply(a: u64, b: u64) -> u64 {
    (u128::from(a) * u128::from(b) % u128::from(MODULUS)) as u64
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

    /// The walk's work on `pattern`.
    fn work(pattern: &str) -> usize {
        walked(&regex_syntax::parse(pattern).expect("the pattern parses")).1
    }

    /// Each shape at n and 2n: repeated, forking back to one variant, and nested to the left and the right.
    /// Re-joining a nested node's runs at each level, or copying an open run at a fork that folds back, is quadratic.
    #[test]
    fn the_walks_work_is_linear_in_the_patterns_length() {
        let shapes: [(&str, fn(usize) -> String); 10] = [
            ("[ab]c", |n| "[ab]c".repeat(20 * n)),
            ("(?:ab|cd)e", |n| "(?:ab|cd)e".repeat(20 * n)),
            ("[0-7][xy]q", |n| "[0-7][xy]q".repeat(20 * n)),
            ("(?:ab|AB)", |n| "(?:ab|AB)".repeat(20 * n)),
            ("(?:aq.br|AQ.BR)", |n| "(?:aq.br|AQ.BR)".repeat(20 * n)),
            ("((X)X)+ in [ab]c", |n| "(?:".repeat(n) + &"[ab]c[ab]c)+".repeat(n)),
            ("(X(X)+)+ in ab.cd", |n| "(?:ab.cd".repeat(n) + &")+".repeat(n)),
            ("((X)X) in abcd", |n| "(".repeat(n) + &"abcd)".repeat(n)),
            ("(X(X)) in abcd", |n| "(abcd".repeat(n) + &")".repeat(n)),
            ("(X(X)) in ab.cd", |n| "(ab.cd".repeat(n) + &")".repeat(n)),
        ];
        let works = shapes.map(|(shape, pattern)| (shape, work(&pattern(20)), work(&pattern(40))));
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
        let folding = "(?:ab|AB)(?:cd|CD)(?:ef|EF)(?:gh|GH)(?:ij|IJ)(?:kl|KL)(?:mn|MN)(?:op|OP)";
        assert_eq!(plan(folding, false), one(&["abcdefghijklmnop"]));
        let closing = "(?:aq.br|AQ.BR)(?:cq.dr|CQ.DR)(?:eq.fr|EQ.FR)(?:gq.hr|GQ.HR)(?:iq.jr|IQ.JR)(?:kq.lr|KQ.LR)(?:mq.nr|MQ.NR)(?:oq.pr|OQ.PR)";
        assert_eq!(plan(closing, false), one(&["aq", "brcq", "dreq", "frgq", "hriq", "jrkq", "lrmq", "nroq", "pr"]));
        assert_eq!(plan("[0-3](?:x|xy)(?:yz|z)[a-e]qqq", false).expect("a plan").len(), 60);
    }

    #[test]
    fn a_product_past_the_ceiling_breaks_its_last_part() {
        assert_eq!(plan("[0-7][0-7]abcd", false).expect("a plan").len(), 64);
        assert_eq!(plan("[0-7][0-7][01]abcd", false), one(&["abcd"]));
        assert_eq!(plan("[0-7][0-7](?:abc|ABC)", false), None);
    }

    #[test]
    fn the_comparison_decides_where_the_hash_collides() {
        let mut walk = Walk::new();
        let (abc, abd, ab) = (walk.text(b"abc".to_vec()), walk.text(b"abd".to_vec()), walk.text(b"ab".to_vec()));
        let broken = walk.join(ab, BROKEN);
        let (a, bc, c) = (walk.text(b"a".to_vec()), walk.text(b"bc".to_vec()), walk.text(b"c".to_vec()));
        let (left, right) = (walk.join(a, bc), walk.join(ab, c));
        for (x, y, equal) in [(abc, abd, false), (abc, broken, false), (left, right, true)] {
            walk.nodes[y].hash = walk.nodes[x].hash;
            assert_eq!(walk.same(x, y), equal);
        }
        let mut seen = HashMap::new();
        assert!(walk.first_seen(&mut seen, abc) && walk.first_seen(&mut seen, abd));
    }

    #[test]
    fn a_variant_with_no_gram_leaves_the_plan_unconstrained() {
        assert_eq!(plan("foobar|ab", false), None);
        assert_eq!(plan("", false), None);
    }

    #[test]
    fn an_empty_group_keeps_adjacency() {
        assert_eq!(plan("abc()def", false), one(&["abcdef"]));
        assert_eq!(plan("abc(?:d.efg)hij", false), one(&["abcd", "efghij"]));
        // A capture is not flattened, so the run after its break reaches the join as the tail's open end.
        assert_eq!(plan("abc(d.efg)hij", false), one(&["abcd", "efghij"]));
    }

    #[test]
    fn a_run_is_newline_normalized() {
        assert_eq!(plan(r"ab\rcd", false), one(&["ab\ncd"]));
        assert_eq!(branch(&["ab\ncd"]).len(), 3);
    }

    #[test]
    fn a_run_normalizes_newlines_as_a_body_does() {
        assert_eq!(newline_normalized(b"a\r\nb\rc\nd\r\r\n"), b"a\nb\nc\nd\n\n");
        for byte in (0..=255u8).filter(|&byte| byte != b'\r') {
            assert_eq!(newline_normalized(&[byte]), [byte]);
        }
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
