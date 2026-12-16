//! The lexical (BM25) engine: the tokenizer, block postings, the builder
//! and the scorer.
//!
//! The tokenizer is a port of the host's reference tokenizer driven by the
//! host interpreter's own character classes (`lexical_tables.rs`, generated),
//! so the two cannot disagree on what a letter, a capital or a fold is.
//!
//! The builder streams documents once — scan, count, append each posting to
//! its term's open block, seal a block at `BLOCK_SIZE` — and at `finish`
//! fixes the corpus statistics, each term's idf and every block's true
//! maximum weight, then drains summary rows and block rows in term order.
//! The count is made in place, with one owned copy of each term. The scanner
//! hands each folded term over as a borrowed slice; an interner maps it to
//! its term list and clones it the first time the corpus shows it, never
//! again; the list carries the document being counted and the term's running
//! count in it; and once the scan has fixed the document's length, each list
//! the document reached appends one posting. No token is materialized and
//! no document's terms are sorted. The allocations that remain are the
//! vocabulary's first-sight cost, one string and three posting streams per
//! term new to the corpus, amortised over the corpus: a chunk costs what it
//! adds to the vocabulary, not what it holds. Beside them are the scanner's
//! parts vector, one a document, a term's block offsets when its first block
//! seals, the interner's table each time it doubles, a logarithm of the
//! vocabulary, and the first allocation of the vector of term lists and of
//! each of the builder's three reused buffers, four a builder. The
//! reallocations are the posting streams, the block offsets, the vector of
//! term lists and the three reused buffers growing, and the scanner's parts
//! vector when one run has more than four parts.
//!
//! Sealed blocks stay resident until `finish` (a block's true maximum needs
//! the final statistics); residency is per-term structure rather than blob
//! bytes — ~660 B per distinct term measured against ~4.5 B per posting when
//! each term's list sat in a map under its string — so an arena for the term
//! streams is the direction if a vocabulary outgrows memory, never a corpus
//! limit. Counting in place adds 24 B to a term's slot: 16 B for the pending
//! document and count on its list, 8 B for the slot index beside its string.
//! Under the growth slack of the list vector and the interner's table that
//! measured, on vocabularies of 200,000 to 400,000 terms of two postings
//! each, 31 to 48 B a term more than the map while feeding (80 B less at
//! 262,144 terms, where the map had doubled and the vector was exactly
//! full), and a peak in `finish` of 400 B a term while the sorted pairs and
//! the drained terms both exist, or of 464 while the pairs are built from a
//! list vector that has just doubled, against the map's 368 and 442.
//! The three reused buffers stay at their high-water marks until `finish`
//! returns; the largest is the scanner's, 4 B a character of the longest
//! document.
//!
//! The scorer decodes fetched blocks, accumulates BM25 per document in a
//! fixed order (terms by descending maximum, block order, posting order —
//! the same order the host's fallback uses, so sums are bit-identical),
//! skips blocks that cannot change the top-k, and ranks `score DESC, id ASC`.
//!
//! The overlay counts kernel (`overlay_postings`) runs the same scanner as
//! `tokenize` over a batch of live bodies and counts the query terms as it
//! goes — each folded term is handed to the counter as a borrowed slice,
//! so no token is materialized and no dictionary of the body is built; the
//! match against the query is a linear compare for a short query and a
//! hash lookup past `LINEAR_MATCH_TERMS`, exact on the folded term either
//! way. It reads the clock between documents, every `CHECK_EVERY` of them.
//!
//! Wire shapes: `doc_ids` is the gram codec's count-prefixed delta+varint
//! blob (deltas restart at each block, so a block decodes alone); `tfs` and
//! `dls` are plain LEB128 varints; a term's summary is, per block, the
//! varint delta of its first id from the previous block's and the block's
//! maximum weight as a little-endian `f64`.

use std::collections::HashMap;
use std::collections::hash_map::RandomState;
use std::hash::{BuildHasher, Hasher};

use rayon::prelude::*;

use crate::deadline::{CHECK_EVERY, Deadline};
use crate::lexical_tables::{ASSIGNED, CASEFOLD, DIGIT, LOWER, UPPER, WORD};

pub use crate::lexical_tables::{PYTHON_VERSION, UNICODE_VERSION};

pub const BLOCK_SIZE: usize = 128;
pub const BM25_K1: f64 = 1.2;
pub const BM25_B: f64 = 0.75;
const MIN_TERM_CHARS: usize = 2;
const MAX_TERM_BYTES: usize = 64;

/// Query terms up to which the overlay kernel compares each token linearly;
/// past it a hash map of the terms is built once per call.
const LINEAR_MATCH_TERMS: usize = 8;

/// Bit flags of `char_classes`, one byte per code point.
pub const CLASS_WORD: u8 = 1;
pub const CLASS_UPPER: u8 = 2;
pub const CLASS_LOWER: u8 = 4;
pub const CLASS_DIGIT: u8 = 8;
pub const CLASS_ASSIGNED: u8 = 16;

#[derive(Debug, PartialEq, Eq)]
pub enum LexicalError {
    NonIncreasingDocId { doc_id: i64, last: i64 },
    Sealed,
    TruncatedSummary,
    NonMonotoneSummary,
    IdfCount { given: usize, terms: usize },
}

impl std::fmt::Display for LexicalError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::NonIncreasingDocId { doc_id, last } => {
                write!(f, "doc ids must be strictly increasing and positive; got {doc_id} after {last}")
            }
            Self::Sealed => write!(f, "statistics are fixed; create a fresh builder"),
            Self::IdfCount { given, terms } => {
                write!(f, "one idf per vocabulary term is required; got {given} for {terms} terms")
            }
            Self::TruncatedSummary => write!(f, "truncated summary blob"),
            Self::NonMonotoneSummary => write!(f, "summary first ids not monotone"),
        }
    }
}

impl std::error::Error for LexicalError {}

// ---------------------------------------------------------------------------
// Tokenizer
// ---------------------------------------------------------------------------

fn in_ranges(table: &[(u32, u32)], ch: char) -> bool {
    let cp = ch as u32;
    table
        .binary_search_by(|&(lo, hi)| {
            if cp < lo {
                std::cmp::Ordering::Greater
            } else if cp > hi {
                std::cmp::Ordering::Less
            } else {
                std::cmp::Ordering::Equal
            }
        })
        .is_ok()
}

#[inline]
fn is_word(ch: char) -> bool {
    if ch.is_ascii() { ch.is_ascii_alphanumeric() || ch == '_' } else { in_ranges(&WORD, ch) }
}

#[inline]
fn is_upper(ch: char) -> bool {
    if ch.is_ascii() { ch.is_ascii_uppercase() } else { in_ranges(&UPPER, ch) }
}

#[inline]
fn is_lower(ch: char) -> bool {
    if ch.is_ascii() { ch.is_ascii_lowercase() } else { in_ranges(&LOWER, ch) }
}

#[inline]
fn is_digit(ch: char) -> bool {
    if ch.is_ascii() { ch.is_ascii_digit() } else { in_ranges(&DIGIT, ch) }
}

/// The host's `fold_content`: Turkic-i pre-fold, then the interpreter's
/// per-code-point casefold.
fn fold_into(raw: &[char], out: &mut String) {
    out.clear();
    for &ch in raw {
        if ch.is_ascii() {
            out.push(ch.to_ascii_lowercase());
            continue;
        }
        let ch = if ch == '\u{131}' || ch == '\u{130}' { 'i' } else { ch };
        match CASEFOLD.binary_search_by_key(&(ch as u32), |&(cp, _)| cp) {
            Ok(i) => out.push_str(CASEFOLD[i].1),
            Err(_) => out.push(ch),
        }
    }
}

/// Fold `raw` into `scratch` and hand it to `sink` when it passes the two
/// length rules: at least `MIN_TERM_CHARS` characters, at most `MAX_TERM_BYTES`.
fn emit(raw: &[char], scratch: &mut String, sink: &mut impl FnMut(&str)) {
    fold_into(raw, scratch);
    if scratch.chars().count() >= MIN_TERM_CHARS && scratch.len() <= MAX_TERM_BYTES {
        sink(scratch);
    }
}

fn case_boundary(piece: &[char], index: usize) -> bool {
    let previous = piece[index - 1];
    if is_lower(previous) || is_digit(previous) {
        return true;
    }
    is_upper(previous) && index + 1 < piece.len() && is_lower(piece[index + 1])
}

/// One word run's parts: split on underscores, then on case changes; a
/// digit-led piece stays whole.
fn identifier_parts<'a>(run: &'a [char], parts: &mut Vec<&'a [char]>) {
    parts.clear();
    for piece in run.split(|&c| c == '_') {
        if piece.is_empty() {
            continue;
        }
        if is_digit(piece[0]) {
            parts.push(piece);
            continue;
        }
        let mut start = 0;
        for index in 1..piece.len() {
            if is_upper(piece[index]) && case_boundary(piece, index) {
                parts.push(&piece[start..index]);
                start = index;
            }
        }
        parts.push(&piece[start..]);
    }
}

#[inline]
fn is_word_ascii(b: u8) -> bool {
    b.is_ascii_alphanumeric() || b == b'_'
}

#[inline]
fn emit_ascii(slice: &[u8], sink: &mut impl FnMut(&str)) {
    let len = slice.len();
    if !(MIN_TERM_CHARS..=MAX_TERM_BYTES).contains(&len) {
        return;
    }
    let mut buf = [0u8; MAX_TERM_BYTES];
    for (dst, &src) in buf[..len].iter_mut().zip(slice) {
        *dst = src.to_ascii_lowercase();
    }
    let term = std::str::from_utf8(&buf[..len]).expect("ascii");
    sink(term);
}

#[inline]
fn ascii_case_boundary(piece: &[u8], index: usize) -> bool {
    let previous = piece[index - 1];
    if previous.is_ascii_lowercase() || previous.is_ascii_digit() {
        return true;
    }
    previous.is_ascii_uppercase() && index + 1 < piece.len() && piece[index + 1].is_ascii_lowercase()
}

fn scan_terms_ascii(bytes: &[u8], mut sink: impl FnMut(&str)) {
    let mut parts: Vec<&[u8]> = Vec::new();
    let mut i = 0;
    while i < bytes.len() {
        if !is_word_ascii(bytes[i]) {
            i += 1;
            continue;
        }
        let start = i;
        let mut may_split = false;
        while i < bytes.len() && is_word_ascii(bytes[i]) {
            let b = bytes[i];
            may_split |= b == b'_' || b.is_ascii_uppercase();
            i += 1;
        }
        let run = &bytes[start..i];
        emit_ascii(run, &mut sink);
        if !may_split {
            continue;
        }
        parts.clear();
        for piece in run.split(|&c| c == b'_') {
            if piece.is_empty() {
                continue;
            }
            if piece[0].is_ascii_digit() {
                parts.push(piece);
                continue;
            }
            let mut pstart = 0;
            for index in 1..piece.len() {
                if piece[index].is_ascii_uppercase() && ascii_case_boundary(piece, index) {
                    parts.push(&piece[pstart..index]);
                    pstart = index;
                }
            }
            parts.push(&piece[pstart..]);
        }
        if parts.len() > 1 {
            for part in &parts {
                emit_ascii(part, &mut sink);
            }
        }
    }
}

/// The one scanner every tokenizer surface shares: each word run of
/// `content` folded and handed to `sink` as a borrowed term, then its parts
/// when there are more than one. `chars` and `scratch` are the caller's
/// reusable buffers; a term lives only for its `sink` call.
pub(crate) fn scan_terms(content: &str, chars: &mut Vec<char>, scratch: &mut String, mut sink: impl FnMut(&str)) {
    if content.is_ascii() {
        scan_terms_ascii(content.as_bytes(), sink);
        return;
    }
    chars.clear();
    chars.extend(content.chars());
    let mut parts: Vec<&[char]> = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        if !is_word(chars[i]) {
            i += 1;
            continue;
        }
        let start = i;
        while i < chars.len() && is_word(chars[i]) {
            i += 1;
        }
        let run = &chars[start..i];
        identifier_parts(run, &mut parts);
        emit(run, scratch, &mut sink);
        if parts.len() > 1 {
            for part in parts.iter() {
                emit(part, scratch, &mut sink);
            }
        }
    }
}

/// Folded terms in order, duplicates kept: each word run whole, and its
/// parts when there are more than one.
pub fn tokenize(content: &str) -> Vec<String> {
    let mut terms = Vec::new();
    scan_terms(content, &mut Vec::new(), &mut String::new(), |term| terms.push(term.to_owned()));
    terms
}

/// What one `overlay_postings` call counted: per query term in the caller's
/// order, the `(doc_id, tf, dl)` postings of the bodies holding it in the
/// order the bodies were given; the bodies counted; their summed token
/// count; and whether every body was reached before the deadline.
#[derive(Debug, PartialEq, Eq)]
pub struct OverlayOutcome {
    pub postings: Vec<Vec<(i64, u32, u32)>>,
    pub reached: u64,
    pub total_dl: u64,
    pub completed: bool,
}

/// The query terms' positions: a linear compare up to `LINEAR_MATCH_TERMS`,
/// a map built once past it. A term repeated in the query resolves to its
/// first position; the caller copies that position's tf to the others.
enum TermIndex<'a> {
    Linear(&'a [&'a str]),
    Mapped(HashMap<&'a str, usize>),
}

impl<'a> TermIndex<'a> {
    fn new(terms: &'a [&'a str]) -> Self {
        if terms.len() <= LINEAR_MATCH_TERMS {
            return Self::Linear(terms);
        }
        let mut mapped = HashMap::with_capacity(terms.len());
        for (position, &term) in terms.iter().enumerate() {
            mapped.entry(term).or_insert(position);
        }
        Self::Mapped(mapped)
    }

    fn position(&self, token: &str) -> Option<usize> {
        match self {
            Self::Linear(terms) => terms.iter().position(|&term| term == token),
            Self::Mapped(mapped) => mapped.get(token).copied(),
        }
    }
}

/// Tokenize and count a batch of live bodies for `terms`: the overlay's
/// query-time postings, without materializing a token or a dictionary.
///
/// Bodies are counted in the order given; the deadline is read before
/// every `CHECK_EVERY`th body, and a batch that reaches it stops there with
/// `completed` false and the postings of the bodies it did count.
pub fn overlay_postings(docs: &[(i64, &str)], terms: &[&str], deadline: Deadline) -> OverlayOutcome {
    let index = TermIndex::new(terms);
    let first_of: Vec<usize> = terms.iter().map(|term| index.position(term).expect("every term is its own")).collect();
    let mut postings: Vec<Vec<(i64, u32, u32)>> = vec![Vec::new(); terms.len()];
    let mut tfs = vec![0u32; terms.len()];
    let mut reached = 0u64;
    let mut total_dl = 0u64;
    let mut chars = Vec::new();
    let mut scratch = String::new();
    for (ordinal, &(doc_id, content)) in docs.iter().enumerate() {
        if ordinal % CHECK_EVERY == 0 && deadline.past() {
            return OverlayOutcome { postings, reached, total_dl, completed: false };
        }
        tfs.fill(0);
        let mut dl = 0u32;
        scan_terms(content, &mut chars, &mut scratch, |token| {
            dl += 1;
            if let Some(position) = index.position(token) {
                tfs[position] += 1;
            }
        });
        for (position, &first) in first_of.iter().enumerate() {
            let tf = tfs[first];
            if tf > 0 {
                postings[position].push((doc_id, tf, dl));
            }
        }
        reached += 1;
        total_dl += u64::from(dl);
    }
    OverlayOutcome { postings, reached, total_dl, completed: true }
}

/// The class flags of every code point (surrogates zero), for the host's
/// parity check against its own interpreter.
pub fn char_classes() -> Vec<u8> {
    let mut out = vec![0u8; 0x11_0000];
    for (table, flag) in [
        (&WORD[..], CLASS_WORD),
        (&UPPER[..], CLASS_UPPER),
        (&LOWER[..], CLASS_LOWER),
        (&DIGIT[..], CLASS_DIGIT),
        (&ASSIGNED[..], CLASS_ASSIGNED),
    ] {
        for &(lo, hi) in table {
            for cp in lo..=hi {
                out[cp as usize] |= flag;
            }
        }
    }
    out
}

/// The casefold map the tokenizer folds through.
pub fn casefolds() -> &'static [(u32, &'static str)] {
    &CASEFOLD
}

// ---------------------------------------------------------------------------
// Codec and formula
// ---------------------------------------------------------------------------

fn append_varint(out: &mut Vec<u8>, mut value: u64) {
    while value >= 0x80 {
        out.push((value & 0x7F) as u8 | 0x80);
        value >>= 7;
    }
    out.push(value as u8);
}

/// Every varint of `blob`, appended to `out`.
fn decode_varints(blob: &[u8], out: &mut Vec<u64>) {
    let mut value: u64 = 0;
    let mut shift = 0u32;
    for &byte in blob {
        value |= u64::from(byte & 0x7F) << shift.min(63);
        if byte & 0x80 == 0 {
            out.push(value);
            value = 0;
            shift = 0;
        } else {
            shift += 7;
        }
    }
}

/// The ids of a count-prefixed delta blob, appended to `out`.
fn decode_ids(blob: &[u8], scratch: &mut Vec<u64>, out: &mut Vec<i64>) {
    scratch.clear();
    decode_varints(blob, scratch);
    let mut id: i64 = 0;
    for &delta in scratch.iter().skip(1) {
        id = id.wrapping_add(delta as i64);
        out.push(id);
    }
}

/// The inverse of the builder's summary encoding: per block, the varint
/// delta of its first id and its maximum weight as a little-endian f64.
/// Refuses a blob that ends mid-block or whose first ids do not climb.
pub fn decode_summary(blob: &[u8]) -> Result<(Vec<i64>, Vec<f64>), LexicalError> {
    let mut firsts = Vec::new();
    let mut maxes = Vec::new();
    let mut position = 0usize;
    let mut first: i64 = 0;
    while position < blob.len() {
        let mut delta: u64 = 0;
        let mut shift = 0u32;
        loop {
            let Some(&byte) = blob.get(position) else {
                return Err(LexicalError::TruncatedSummary);
            };
            position += 1;
            delta |= u64::from(byte & 0x7F) << shift.min(63);
            if byte & 0x80 == 0 {
                break;
            }
            shift += 7;
        }
        let Some(raw) = blob.get(position..position + 8) else {
            return Err(LexicalError::TruncatedSummary);
        };
        position += 8;
        let next = first.wrapping_add(delta as i64);
        if !firsts.is_empty() && next <= first {
            return Err(LexicalError::NonMonotoneSummary);
        }
        first = next;
        firsts.push(first);
        maxes.push(f64::from_le_bytes(raw.try_into().expect("8 bytes")));
    }
    Ok((firsts, maxes))
}

/// Whether any inclusive interval in sorted, disjoint `intervals` overlaps `[lo, hi]`.
#[inline]
fn range_overlaps_intervals(intervals: &[(i64, i64)], lo: i64, hi: i64) -> bool {
    let idx = intervals.partition_point(|&(_, end)| end < lo);
    idx < intervals.len() && intervals[idx].0 <= hi
}

/// Count postings per term whose doc ids fall inside sorted, disjoint `visible_intervals`.
pub fn count_in_intervals(term_blocks: &[Vec<&[u8]>], visible_intervals: &[(i64, i64)]) -> Vec<u64> {
    if visible_intervals.is_empty() {
        return vec![0; term_blocks.len()];
    }
    let mut counts = Vec::with_capacity(term_blocks.len());
    let mut ids = Vec::new();
    let mut scratch = Vec::new();
    for blocks in term_blocks {
        let mut df = 0u64;
        for blob in blocks {
            ids.clear();
            decode_ids(blob, &mut scratch, &mut ids);
            let Some(&last) = ids.last() else {
                continue;
            };
            if !range_overlaps_intervals(visible_intervals, ids[0], last) {
                continue;
            }
            let mut iv = visible_intervals.partition_point(|&(_, end)| end < ids[0]);
            for &id in &ids {
                while iv < visible_intervals.len() && visible_intervals[iv].1 < id {
                    iv += 1;
                }
                if iv >= visible_intervals.len() {
                    break;
                }
                if id >= visible_intervals[iv].0 {
                    df += 1;
                }
            }
        }
        counts.push(df);
    }
    counts
}

/// The block numbers of a term that can still change a top-k.
///
/// A block competes when its maximum (plus `rest`, the summed maxima of
/// the other terms not yet fetched) clears `theta` on its own, or when
/// the best-scored candidate inside its id range would cross `theta`
/// with that lift. `candidates` is sorted, `scores` aligned with it; a
/// candidate before the first block lies in no block. When
/// `visible_intervals` is given (sorted, disjoint inclusive `[lo, hi]`
/// ranges), any block whose `[first_id, next_first - 1]` cannot overlap
/// any visible interval is pruned before checking `theta`.
pub fn competing_blocks(
    first_ids: &[i64],
    max_weights: &[f64],
    candidates: &[i64],
    scores: &[f64],
    theta: f64,
    rest: f64,
    visible_intervals: Option<&[(i64, i64)]>,
) -> Vec<usize> {
    if visible_intervals.is_some_and(<[(i64, i64)]>::is_empty) {
        return Vec::new();
    }
    let mut best = vec![f64::NEG_INFINITY; first_ids.len()];
    if !first_ids.is_empty() {
        for (&candidate, &score) in candidates.iter().zip(scores) {
            // The block whose first id is the last one <= candidate.
            let index = first_ids.partition_point(|&first| first <= candidate);
            if index > 0 {
                let slot = &mut best[index - 1];
                *slot = slot.max(score);
            }
        }
    }
    let mut out = Vec::new();
    for (block, (&max, &lift)) in max_weights.iter().zip(&best).enumerate() {
        if let Some(intervals) = visible_intervals {
            let block_lo = first_ids[block];
            let block_hi = first_ids.get(block + 1).map_or(i64::MAX, |&next| next - 1);
            if !range_overlaps_intervals(intervals, block_lo, block_hi) {
                continue;
            }
        }
        if max + rest >= theta || lift + max + rest >= theta {
            out.push(block);
        }
    }
    out
}

/// Per-query block selection: for every term's summary `(first_ids,
/// max_weights)`, the blocks that can still change the top-k, aligned to
/// the input order. Terms are taken in descending maximum (ties by input
/// position), each with `rest` the summed maxima of the terms after it —
/// the ones the caller has not fetched yet. A summary without blocks has
/// maximum zero and names nothing. When `visible_intervals` is given,
/// blocks outside all visible intervals are skipped.
pub fn select_blocks(
    summaries: &[(&[i64], &[f64])],
    candidates: &[i64],
    scores: &[f64],
    theta: f64,
    visible_intervals: Option<&[(i64, i64)]>,
) -> Vec<Vec<usize>> {
    if visible_intervals.is_some_and(<[(i64, i64)]>::is_empty) {
        return vec![Vec::new(); summaries.len()];
    }
    let maxima: Vec<f64> =
        summaries.iter().map(|(_, maxes)| maxes.iter().copied().fold(0.0, f64::max)).collect();
    let mut order: Vec<usize> = (0..summaries.len()).collect();
    order.sort_by(|&a, &b| maxima[b].total_cmp(&maxima[a]));
    let mut out = vec![Vec::new(); summaries.len()];
    for (position, &term) in order.iter().enumerate() {
        let rest = order[position + 1..].iter().map(|&later| maxima[later]).fold(0.0, |acc, m| acc + m);
        let (firsts, maxes) = summaries[term];
        out[term] = competing_blocks(firsts, maxes, candidates, scores, theta, rest, visible_intervals);
    }
    out
}

pub fn idf(df: u64, n_docs: u64) -> f64 {
    (1.0 + ((n_docs - df) as f64 + 0.5) / (df as f64 + 0.5)).ln()
}

/// One posting's contribution, in the host formula's operation order; a corpus
/// with no mean length takes the length ratio as 1, so the weight is total.
pub fn term_weight(tf: f64, dl: f64, avg_dl: f64, term_idf: f64) -> f64 {
    let norm = if avg_dl > 0.0 { BM25_K1 * (1.0 - BM25_B + BM25_B * dl / avg_dl) } else { BM25_K1 };
    term_idf * tf * (BM25_K1 + 1.0) / (tf + norm)
}

// ---------------------------------------------------------------------------
// Builder
// ---------------------------------------------------------------------------

/// Fast non-cryptographic hasher for internal term interning (drain order is sorted).
#[derive(Default)]
struct FxHasher(u64);

impl Hasher for FxHasher {
    #[inline]
    fn finish(&self) -> u64 {
        self.0
    }

    #[inline]
    fn write(&mut self, bytes: &[u8]) {
        const K: u64 = 0x517c_c1b7_2722_0a95;
        let mut h = self.0;
        let mut chunks = bytes.chunks_exact(8);
        for chunk in &mut chunks {
            let word = u64::from_le_bytes(chunk.try_into().expect("8 bytes"));
            h = (h.rotate_left(5) ^ word).wrapping_mul(K);
        }
        let rem = chunks.remainder();
        if !rem.is_empty() {
            let mut tail = 0u64;
            for (i, &b) in rem.iter().enumerate() {
                tail |= u64::from(b) << (i * 8);
            }
            h = (h.rotate_left(5) ^ tail).wrapping_mul(K);
        }
        self.0 = h;
    }
}

#[derive(Clone)]
struct FxBuildHasher(u64);

impl FxBuildHasher {
    fn seeded() -> Self {
        Self(RandomState::new().hash_one(0u64))
    }
}

impl BuildHasher for FxBuildHasher {
    type Hasher = FxHasher;

    #[inline]
    fn build_hasher(&self) -> Self::Hasher {
        FxHasher(self.0)
    }
}

type FxMap<K, V> = HashMap<K, V, FxBuildHasher>;

#[inline]
fn encode_varint_buf(mut value: u64, buf: &mut [u8; 10]) -> usize {
    let mut i = 0;
    while value >= 0x80 {
        buf[i] = (value & 0x7F) as u8 | 0x80;
        value >>= 7;
        i += 1;
    }
    buf[i] = value as u8;
    i + 1
}

#[inline]
fn next_varint(blob: &[u8], pos: &mut usize) -> Option<u64> {
    if *pos >= blob.len() {
        return None;
    }
    let mut value: u64 = 0;
    let mut shift = 0u32;
    while *pos < blob.len() {
        let byte = blob[*pos];
        *pos += 1;
        value |= u64::from(byte & 0x7F) << shift.min(63);
        if byte & 0x80 == 0 {
            return Some(value);
        }
        shift += 7;
    }
    None
}

/// One term's postings: three byte streams holding every block back to
/// back, with each sealed block's end offsets, the open block's state, and
/// the term's running count in the document being counted.
struct TermList {
    df: u32,
    ids: Vec<u8>,
    tfs: Vec<u8>,
    dls: Vec<u8>,
    // (count, ids_end, tfs_end, dls_end) per sealed block.
    sealed: Vec<(u32, u32, u32, u32)>,
    open_count: u32,
    last_id: i64,
    // The document being counted and this term's occurrences in it so far.
    pending_doc: i64,
    pending_tf: u32,
}

impl TermList {
    /// An empty list. `pending_doc` starts at 0, which is no document: the
    /// builder accepts only positive ids, so a first occurrence always opens.
    fn new() -> Self {
        Self {
            df: 0,
            ids: Vec::new(),
            tfs: Vec::new(),
            dls: Vec::new(),
            sealed: Vec::new(),
            open_count: 0,
            last_id: 0,
            pending_doc: 0,
            pending_tf: 0,
        }
    }

    /// Count one occurrence in `doc_id`; true when it is the document's first.
    #[inline]
    fn count(&mut self, doc_id: i64) -> bool {
        if self.pending_doc == doc_id {
            self.pending_tf += 1;
            return false;
        }
        self.pending_doc = doc_id;
        self.pending_tf = 1;
        true
    }

    /// Post the counted document once its length is known.
    #[inline]
    fn post_pending(&mut self, dl: u32) {
        self.push(self.pending_doc, self.pending_tf, dl);
    }

    #[inline]
    fn push(&mut self, doc_id: i64, tf: u32, dl: u32) {
        append_varint(&mut self.ids, (doc_id - self.last_id) as u64);
        append_varint(&mut self.tfs, u64::from(tf));
        append_varint(&mut self.dls, u64::from(dl));
        self.last_id = doc_id;
        self.open_count += 1;
        self.df += 1;
        if self.open_count as usize == BLOCK_SIZE {
            self.seal();
        }
    }

    fn seal(&mut self) {
        self.sealed.push((self.open_count, self.ids.len() as u32, self.tfs.len() as u32, self.dls.len() as u32));
        self.open_count = 0;
        self.last_id = 0;
    }

    #[inline]
    fn block_count(&self) -> usize {
        self.sealed.len() + usize::from(self.open_count > 0)
    }

    #[inline]
    fn block_slices(&self, index: usize) -> (u32, &[u8], &[u8], &[u8]) {
        let (a, b, c) = if index == 0 {
            (0usize, 0usize, 0usize)
        } else {
            let (_, ia, ib, ic) = self.sealed[index - 1];
            (ia as usize, ib as usize, ic as usize)
        };
        let (count, ea, eb, ec) = if index < self.sealed.len() {
            let (cnt, ia, ib, ic) = self.sealed[index];
            (cnt, ia as usize, ib as usize, ic as usize)
        } else {
            (self.open_count, self.ids.len(), self.tfs.len(), self.dls.len())
        };
        (count, &self.ids.as_slice()[a..ea], &self.tfs.as_slice()[b..eb], &self.dls.as_slice()[c..ec])
    }
}

/// The streaming builder. `interner` maps each distinct term to its slot in
/// `lists` and holds the one owned copy of it; `touched` is the slots the
/// document being counted reached; `chars` and `scratch` are the scanner's
/// buffers. The three buffers are reused, so they allocate only to grow.
pub struct LexicalAccumulator {
    interner: FxMap<String, u32>,
    lists: Vec<TermList>,
    touched: Vec<u32>,
    chars: Vec<char>,
    scratch: String,
    n_docs: u64,
    total_dl: u64,
    last_doc_id: i64,
}

impl LexicalAccumulator {
    pub fn new() -> Self {
        Self {
            interner: HashMap::with_hasher(FxBuildHasher::seeded()),
            lists: Vec::new(),
            touched: Vec::new(),
            chars: Vec::new(),
            scratch: String::new(),
            n_docs: 0,
            total_dl: 0,
            last_doc_id: 0,
        }
    }

    /// How many distinct terms the corpus has shown so far.
    pub fn distinct_terms(&self) -> usize {
        self.interner.len()
    }

    /// Tokenize and post one document; returns its token count (`dl`).
    ///
    /// Each term is counted on its own list as the scanner emits it, and a
    /// term new to the corpus is cloned into the interner then, once. The
    /// postings wait for the scan to end, because each carries the length.
    pub fn add_doc(&mut self, doc_id: i64, content: &str) -> Result<u32, LexicalError> {
        if doc_id <= self.last_doc_id {
            return Err(LexicalError::NonIncreasingDocId { doc_id, last: self.last_doc_id });
        }
        let Self { interner, lists, touched, chars, scratch, .. } = self;
        let mut dl = 0u32;
        scan_terms(content, chars, scratch, |term| {
            dl += 1;
            let slot = match interner.get(term) {
                Some(&slot) => slot,
                None => {
                    // Loud, never a wrap that would hand two terms one list;
                    // the lists alone pass 500 GB before this can fire.
                    let slot = u32::try_from(lists.len()).expect("more distinct terms than a slot index holds");
                    lists.push(TermList::new());
                    interner.insert(term.to_owned(), slot);
                    slot
                }
            };
            if lists[slot as usize].count(doc_id) {
                touched.push(slot);
            }
        });
        for slot in touched.drain(..) {
            lists[slot as usize].post_pending(dl);
        }
        self.last_doc_id = doc_id;
        self.n_docs += 1;
        self.total_dl += u64::from(dl);
        Ok(dl)
    }

    /// Each distinct term held, with its document count, in term order: the order `finish` drains.
    pub fn vocabulary(&self) -> Vec<(String, u32)> {
        let mut terms: Vec<(String, u32)> =
            self.interner.iter().map(|(term, &slot)| (term.clone(), self.lists[slot as usize].df)).collect();
        terms.par_sort_unstable_by(|a, b| a.0.cmp(&b.0));
        terms
    }

    /// Fix the statistics and every term's idf, block maxima and summary.
    pub fn finish(self) -> DrainedLexical {
        let n_docs = self.n_docs;
        let avg_dl = if n_docs == 0 { 0.0 } else { self.total_dl as f64 / n_docs as f64 };
        self.drain(avg_dl, |_position, df| idf(u64::from(df), n_docs))
    }

    /// Fix every block's maximum under another corpus's mean length and one given idf per
    /// vocabulary term, in term order; the statistics it reports stay the fed documents' own.
    pub fn finish_under(self, avg_dl: f64, idfs: &[f64]) -> Result<DrainedLexical, LexicalError> {
        if idfs.len() != self.lists.len() {
            return Err(LexicalError::IdfCount { given: idfs.len(), terms: self.lists.len() });
        }
        Ok(self.drain(avg_dl, |position, _df| idfs[position]))
    }

    /// Drain every term in term order, weighing its blocks under `weigh_avg_dl` and `term_idf(position, df)`.
    fn drain(self, weigh_avg_dl: f64, term_idf: impl Fn(usize, u32) -> f64 + Sync) -> DrainedLexical {
        let n_docs = self.n_docs;
        let avg_dl = if n_docs == 0 { 0.0 } else { self.total_dl as f64 / n_docs as f64 };
        let mut order: Vec<(String, u32)> = self.interner.into_iter().collect();
        order.par_sort_unstable_by(|a, b| a.0.cmp(&b.0));
        let lists = self.lists;
        let summaries: Vec<(f64, f64, Vec<u8>)> = order
            .par_iter()
            .enumerate()
            .map(|(position, &(_, slot))| {
                let list = &lists[slot as usize];
                let tidf = term_idf(position, list.df);
                let n_blocks = list.block_count();
                let mut summary = Vec::with_capacity(n_blocks * 12);
                let mut max_weight = 0.0f64;
                let mut previous_first = 0i64;
                for idx in 0..n_blocks {
                    let (_count, ids, tfs, dls) = list.block_slices(idx);
                    let mut id_pos = 0usize;
                    let first = next_varint(ids, &mut id_pos).expect("non-empty block") as i64;
                    let (mut tf_pos, mut dl_pos) = (0usize, 0usize);
                    let mut block_max = 0.0f64;
                    while let (Some(tf), Some(dl)) = (next_varint(tfs, &mut tf_pos), next_varint(dls, &mut dl_pos)) {
                        block_max = block_max.max(term_weight(tf as f64, dl as f64, weigh_avg_dl, tidf));
                    }
                    append_varint(&mut summary, (first - previous_first) as u64);
                    summary.extend_from_slice(&block_max.to_le_bytes());
                    previous_first = first;
                    max_weight = max_weight.max(block_max);
                }
                (tidf, max_weight, summary)
            })
            .collect();
        let mut slots: Vec<Option<TermList>> = lists.into_iter().map(Some).collect();
        let drained = order
            .into_iter()
            .zip(summaries)
            .map(|((term, slot), (tidf, max_weight, summary))| {
                let list = slots[slot as usize].take().expect("unique slot");
                DrainedTerm { term, df: list.df, idf: tidf, max_weight, summary, list }
            })
            .collect();
        DrainedLexical { n_docs, avg_dl, terms: drained, df_cursor: 0, block_cursor: 0, block_offset: 0 }
    }
}

impl Default for LexicalAccumulator {
    fn default() -> Self {
        Self::new()
    }
}

struct DrainedTerm {
    term: String,
    df: u32,
    idf: f64,
    max_weight: f64,
    summary: Vec<u8>,
    list: TermList,
}

/// One term's summary row: `(term, df, idf, max_weight, blocks)`.
pub struct SummaryRow {
    pub term: String,
    pub df: u32,
    pub idf: f64,
    pub max_weight: f64,
    pub blocks: Vec<u8>,
}

/// One block row: `(term, block_no, doc_count, doc_ids, tfs, dls)`.
pub struct BlockRow {
    pub term: String,
    pub block_no: u32,
    pub doc_count: u32,
    pub doc_ids: Vec<u8>,
    pub tfs: Vec<u8>,
    pub dls: Vec<u8>,
}

pub struct DrainedLexical {
    pub n_docs: u64,
    pub avg_dl: f64,
    terms: Vec<DrainedTerm>,
    df_cursor: usize,
    block_cursor: usize,
    block_offset: usize,
}

impl DrainedLexical {
    /// The next term-ordered batch of at most `row_cap` summary rows;
    /// `None` when exhausted.
    pub fn next_df_batch(&mut self, row_cap: usize) -> Option<Vec<SummaryRow>> {
        if self.df_cursor >= self.terms.len() {
            return None;
        }
        let end = (self.df_cursor + row_cap.max(1)).min(self.terms.len());
        let batch = self.terms[self.df_cursor..end]
            .iter_mut()
            .map(|t| SummaryRow {
                term: t.term.clone(),
                df: t.df,
                idf: t.idf,
                max_weight: t.max_weight,
                blocks: std::mem::take(&mut t.summary),
            })
            .collect();
        self.df_cursor = end;
        Some(batch)
    }

    /// Visit the next term-ordered batch of at most `row_cap` summary rows without cloning strings or blobs.
    #[cfg(feature = "python")]
    pub(crate) fn visit_next_df(
        &mut self,
        row_cap: usize,
        mut sink: impl FnMut(&str, u32, f64, f64, &[u8]),
    ) -> bool {
        if self.df_cursor >= self.terms.len() {
            return false;
        }
        let end = (self.df_cursor + row_cap.max(1)).min(self.terms.len());
        for t in &mut self.terms[self.df_cursor..end] {
            sink(&t.term, t.df, t.idf, t.max_weight, &t.summary);
            t.summary = Vec::new();
        }
        self.df_cursor = end;
        true
    }

    /// The next term-ordered batch of at most `row_cap` block rows; `None`
    /// when exhausted. A drained term releases its byte streams.
    pub fn next_batch(&mut self, row_cap: usize) -> Option<Vec<BlockRow>> {
        let mut batch = Vec::new();
        let visited = self.visit_next_blocks(row_cap, |term, block_no, doc_count, hdr, ids, tfs, dls| {
            let mut doc_ids = Vec::with_capacity(hdr.len() + ids.len());
            doc_ids.extend_from_slice(hdr);
            doc_ids.extend_from_slice(ids);
            batch.push(BlockRow {
                term: term.to_owned(),
                block_no,
                doc_count,
                doc_ids,
                tfs: tfs.to_vec(),
                dls: dls.to_vec(),
            });
        });
        visited.then_some(batch)
    }

    /// Visit the next term-ordered batch of at most `row_cap` block rows without intermediate allocations.
    pub(crate) fn visit_next_blocks(
        &mut self,
        row_cap: usize,
        mut sink: impl FnMut(&str, u32, u32, &[u8], &[u8], &[u8], &[u8]),
    ) -> bool {
        if self.block_cursor >= self.terms.len() {
            return false;
        }
        let row_cap = row_cap.max(1);
        let mut emitted = 0usize;
        let mut hdr = [0u8; 10];
        while self.block_cursor < self.terms.len() && emitted < row_cap {
            let term = &mut self.terms[self.block_cursor];
            let n_blocks = term.list.block_count();
            while self.block_offset < n_blocks && emitted < row_cap {
                let (count, ids, tfs, dls) = term.list.block_slices(self.block_offset);
                let hdr_len = encode_varint_buf(u64::from(count), &mut hdr);
                sink(&term.term, self.block_offset as u32, count, &hdr[..hdr_len], ids, tfs, dls);
                self.block_offset += 1;
                emitted += 1;
            }
            if self.block_offset >= n_blocks {
                term.list = TermList::new();
                self.block_cursor += 1;
                self.block_offset = 0;
            }
        }
        emitted > 0
    }
}

// ---------------------------------------------------------------------------
// Scorer
// ---------------------------------------------------------------------------

/// One fetched block: its query-term index, its summary maximum, its blobs.
pub struct ScoreBlock<'a> {
    pub term: usize,
    pub bound: f64,
    pub doc_ids: &'a [u8],
    pub tfs: &'a [u8],
    pub dls: &'a [u8],
}

/// Rank the documents of `blocks` by BM25: top `k` as `(id, score)`,
/// `score DESC, id ASC`. `candidates`, when given, is a sorted id set the
/// result is restricted to; `visible_intervals`, when given, is a sorted,
/// disjoint slice of inclusive `[lo, hi]` ranges the result is restricted
/// to. Blocks outside all visible intervals or unable to lift any document
/// into the top-k are skipped without a full decode.
pub fn score(
    blocks: &[ScoreBlock<'_>],
    idfs: &[f64],
    avg_dl: f64,
    k: usize,
    candidates: Option<&[i64]>,
    visible_intervals: Option<&[(i64, i64)]>,
) -> Vec<(i64, f64)> {
    if k == 0 || visible_intervals.is_some_and(<[(i64, i64)]>::is_empty) {
        return Vec::new();
    }
    // Terms by descending maximum (ties by index), blocks in given order.
    let mut term_bound: Vec<f64> = vec![f64::NEG_INFINITY; idfs.len()];
    for block in blocks {
        term_bound[block.term] = term_bound[block.term].max(block.bound);
    }
    let mut order: Vec<usize> = (0..idfs.len()).filter(|&t| term_bound[t] > f64::NEG_INFINITY).collect();
    order.sort_by(|&a, &b| term_bound[b].partial_cmp(&term_bound[a]).unwrap().then(a.cmp(&b)));
    let mut rest = vec![0.0f64; order.len() + 1];
    for i in (0..order.len()).rev() {
        rest[i] = rest[i + 1] + term_bound[order[i]];
    }
    let admits = |id: i64| candidates.is_none_or(|set| set.binary_search(&id).is_ok());

    let mut partial: HashMap<i64, f64> = HashMap::new();
    let mut theta = 0.0f64;
    let mut ids = Vec::new();
    let mut scratch = Vec::new();
    let mut tfs = Vec::new();
    let mut dls = Vec::new();
    for (position, &term) in order.iter().enumerate() {
        let remaining = rest[position + 1];
        let term_idf = idfs[term];
        for block in blocks.iter().filter(|b| b.term == term) {
            ids.clear();
            decode_ids(block.doc_ids, &mut scratch, &mut ids);
            let Some(&last_id) = ids.last() else {
                continue;
            };
            if let Some(intervals) = visible_intervals
                && !range_overlaps_intervals(intervals, ids[0], last_id)
            {
                continue;
            }
            if theta > 0.0 && block.bound + remaining < theta {
                let lift = block.bound + remaining;
                let competes = ids.iter().any(|id| partial.get(id).is_some_and(|&p| p + lift >= theta));
                if !competes {
                    continue;
                }
            }
            tfs.clear();
            dls.clear();
            decode_varints(block.tfs, &mut tfs);
            decode_varints(block.dls, &mut dls);
            if let Some(intervals) = visible_intervals {
                let mut iv = intervals.partition_point(|&(_, end)| end < ids[0]);
                for ((&id, &tf), &dl) in ids.iter().zip(&tfs).zip(&dls) {
                    while iv < intervals.len() && intervals[iv].1 < id {
                        iv += 1;
                    }
                    if iv >= intervals.len() {
                        break;
                    }
                    if id < intervals[iv].0 || !admits(id) {
                        continue;
                    }
                    *partial.entry(id).or_insert(0.0) += term_weight(tf as f64, dl as f64, avg_dl, term_idf);
                }
            } else {
                for ((&id, &tf), &dl) in ids.iter().zip(&tfs).zip(&dls) {
                    if !admits(id) {
                        continue;
                    }
                    *partial.entry(id).or_insert(0.0) += term_weight(tf as f64, dl as f64, avg_dl, term_idf);
                }
            }
        }
        if partial.len() >= k {
            let mut scores: Vec<f64> = partial.values().copied().collect();
            let nth = scores.len() - k;
            let (_, kth, _) = scores.select_nth_unstable_by(nth, |a, b| a.partial_cmp(b).unwrap());
            theta = *kth;
        }
    }
    let mut ranked: Vec<(i64, f64)> = partial.into_iter().collect();
    ranked.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap().then(a.0.cmp(&b.0)));
    ranked.truncate(k);
    ranked
}

#[cfg(test)]
mod tests {
    use super::*;

    fn drain(acc: LexicalAccumulator) -> (DrainedLexical, Vec<SummaryRow>, Vec<BlockRow>) {
        let mut drained = acc.finish();
        let mut summaries = Vec::new();
        while let Some(batch) = drained.next_df_batch(3) {
            summaries.extend(batch);
        }
        let mut rows = Vec::new();
        while let Some(batch) = drained.next_batch(2) {
            rows.extend(batch);
        }
        (drained, summaries, rows)
    }

    #[test]
    fn tokenizer_rules() {
        assert_eq!(tokenize("PostingsBuilder"), ["postingsbuilder", "postings", "builder"]);
        assert_eq!(tokenize("pthread_create"), ["pthread_create", "pthread", "create"]);
        assert_eq!(tokenize("HTTPServer"), ["httpserver", "http", "server"]);
        assert_eq!(tokenize("0x1f v2_0xFF"), ["0x1f", "v2_0xff", "v2", "0xff"]);
        assert_eq!(tokenize("a b getX x_y"), ["getx", "get", "x_y"]);
        assert_eq!(tokenize("İstanbul ısı STRASSE"), ["istanbul", "isi", "strasse"]);
        assert_eq!(tokenize(&"x".repeat(65)), Vec::<String>::new());
        assert_eq!(tokenize(&"é".repeat(33)), Vec::<String>::new());
    }

    // A body on every tokenizer rule: Turkic folds, casefold spellings, Greek,
    // camel case, digit-led pieces, underscores, over-cap terms, a short part.
    const MIXED_BODY: &str = "İstanbul ısı STRASSE Straße καλημέρα κόσμε XMLHttpRequest sha256Hash pthread_create \
        0x1f v2_0xFF getX a_b naïve café xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx \
        ééééééééééééééééééééééééééééééééé Foo_barBaz 1st";

    #[test]
    fn tokenize_output_is_unchanged() {
        let expected = [
            "istanbul", "isi", "strasse", "strasse", "καλημέρα", "κόσμε", "xmlhttprequest", "xml", "http", "request",
            "sha256hash", "sha256", "hash", "pthread_create", "pthread", "create", "0x1f", "v2_0xff", "v2", "0xff",
            "getx", "get", "a_b", "naïve", "café", "foo_barbaz", "foo", "bar", "baz", "1st",
        ];
        assert_eq!(tokenize(MIXED_BODY), expected);
        assert_eq!(tokenize(""), Vec::<String>::new());
    }

    /// The counting path spelled out: tokenize, count every token, read the query terms out.
    fn counted(docs: &[(i64, &str)], terms: &[&str]) -> (Vec<Vec<(i64, u32, u32)>>, u64) {
        let mut postings = vec![Vec::new(); terms.len()];
        let mut total_dl = 0u64;
        for &(doc_id, body) in docs {
            let tokens = tokenize(body);
            let dl = tokens.len() as u32;
            total_dl += u64::from(dl);
            for (position, term) in terms.iter().enumerate() {
                let tf = tokens.iter().filter(|token| token == term).count() as u32;
                if tf > 0 {
                    postings[position].push((doc_id, tf, dl));
                }
            }
        }
        (postings, total_dl)
    }

    #[test]
    fn overlay_postings_agrees_with_tokenize_counts() {
        let docs = [
            (7i64, MIXED_BODY),
            (3, "http request HTTP_REQUEST httpRequest and nothing else"),
            (90, ""),
            (12, "sha256Hash sha256hash sha256 café CAFÉ κόσμε"),
        ];
        let two = ["http", "café"];
        let twenty: Vec<&str> = [
            "http", "café", "sha256", "request", "κόσμε", "isi", "absent", "xml", "get", "foo", "bar", "baz", "1st",
            "0xff", "v2", "pthread", "create", "hash", "strasse", "nothing",
        ]
        .to_vec();
        for terms in [&two[..], &twenty[..]] {
            let (expected, total_dl) = counted(&docs, terms);
            let outcome = overlay_postings(&docs, terms, Deadline::never());
            assert_eq!(outcome.postings, expected);
            assert_eq!((outcome.reached, outcome.total_dl, outcome.completed), (4, total_dl, true));
        }
        // The twenty-term query takes the set path and finds every present term.
        let outcome = overlay_postings(&docs, &twenty, Deadline::never());
        assert_eq!(outcome.postings[6], Vec::<(i64, u32, u32)>::new());
        assert_eq!(outcome.postings[0], vec![(7, 1, 30), (3, 3, 11)]);
        assert_eq!(overlay_postings(&[], &two, Deadline::never()).postings, vec![Vec::new(), Vec::new()]);
    }

    #[test]
    fn overlay_postings_stops_between_documents_at_the_deadline() {
        let docs: Vec<(i64, &str)> = (1..=70).map(|id| (id, "alpha beta alpha")).collect();
        let passed = Deadline::at(std::time::Instant::now() - std::time::Duration::from_secs(1));
        let stopped = overlay_postings(&docs, &["alpha"], passed);
        assert_eq!((stopped.reached, stopped.total_dl, stopped.completed), (0, 0, false));
        assert_eq!(stopped.postings, vec![Vec::new()]);
        let ahead = Deadline::at(std::time::Instant::now() + std::time::Duration::from_secs(60));
        let finished = overlay_postings(&docs, &["alpha"], ahead);
        assert_eq!((finished.reached, finished.total_dl, finished.completed), (70, 210, true));
        assert_eq!(finished.postings[0].len(), 70);
        assert_eq!(finished.postings[0][69], (70, 2, 3));
    }

    #[test]
    fn overlay_postings_reads_the_deadline_before_every_64th_document() {
        // Guards: the clock read before the first document alone, or before every document.
        let docs: Vec<(i64, &str)> = (1..=200).map(|id| (id, "alpha beta alpha")).collect();
        let ahead = Deadline::at(std::time::Instant::now() + std::time::Duration::from_secs(60));
        let before = crate::deadline::clock_reads();
        let finished = overlay_postings(&docs, &["alpha"], ahead);
        assert_eq!((finished.reached, finished.completed), (200, true));
        let reads = crate::deadline::clock_reads() - before;
        assert_eq!(reads, 4, "one read before documents 0, 64, 128 and 192");
        let unbounded = overlay_postings(&docs, &["alpha"], Deadline::never());
        assert_eq!((unbounded.reached, crate::deadline::clock_reads() - before), (200, 4));
    }

    #[test]
    fn builder_blocks_and_summaries() {
        let mut acc = LexicalAccumulator::new();
        for id in 1..=(BLOCK_SIZE as i64 + 2) {
            acc.add_doc(id, if id % 2 == 0 { "foo bar foo" } else { "foo" }).unwrap();
        }
        assert!(acc.add_doc(3, "late").is_err());
        let (drained, summaries, rows) = drain(acc);
        assert_eq!(drained.n_docs, BLOCK_SIZE as u64 + 2);
        assert_eq!(summaries.iter().map(|s| s.term.as_str()).collect::<Vec<_>>(), ["bar", "foo"]);
        assert_eq!(summaries[1].df, BLOCK_SIZE as u32 + 2);
        // foo spans two blocks: a full one and a two-posting tail.
        let foo: Vec<&BlockRow> = rows.iter().filter(|r| r.term == "foo").collect();
        assert_eq!(foo.iter().map(|r| (r.block_no, r.doc_count)).collect::<Vec<_>>(), [(0, 128), (1, 2)]);
        // The tail block's deltas restart: its first id is absolute.
        let mut tail = Vec::new();
        decode_ids(&foo[1].doc_ids, &mut Vec::new(), &mut tail);
        assert_eq!(tail, [129, 130]);
        // Summary: (delta 1, f64) then (delta 128 — two varint bytes, f64).
        assert_eq!(summaries[1].blocks.len(), 1 + 8 + 2 + 8);
        let first_max = f64::from_le_bytes(summaries[1].blocks[1..9].try_into().unwrap());
        let second_max = f64::from_le_bytes(summaries[1].blocks[11..19].try_into().unwrap());
        assert_eq!(summaries[1].max_weight, first_max.max(second_max));
        // Both blocks hold a tf-2 posting, so their maxima agree.
        assert_eq!(first_max, second_max);
    }

    /// Guards against a term taking a second slot, against a term's running
    /// count carrying over from one document into the next, and against a
    /// document's length counting its distinct terms.
    #[test]
    fn builder_interns_a_term_once() {
        let mut acc = LexicalAccumulator::new();
        acc.add_doc(1, "alpha beta alpha gamma").unwrap();
        assert_eq!(acc.distinct_terms(), 3);
        acc.add_doc(2, "gamma beta alpha beta").unwrap();
        assert_eq!(acc.distinct_terms(), 3);
        let (_, summaries, rows) = drain(acc);
        let dfs: Vec<(&str, u32)> = summaries.iter().map(|s| (s.term.as_str(), s.df)).collect();
        assert_eq!(dfs, [("alpha", 2), ("beta", 2), ("gamma", 2)]);
        // Each term's one block holds both documents' counts and lengths, in
        // document order; a length is every token, four in each document.
        let decoded = |blob: &[u8]| {
            let mut values = Vec::new();
            decode_varints(blob, &mut values);
            values
        };
        let tfs: Vec<Vec<u64>> = rows.iter().map(|row| decoded(&row.tfs)).collect();
        assert_eq!(tfs, [[2, 1], [1, 2], [1, 1]]);
        let dls: Vec<Vec<u64>> = rows.iter().map(|row| decoded(&row.dls)).collect();
        assert_eq!(dls, [[4, 4], [4, 4], [4, 4]]);
    }

    /// Guards against the vocabulary leaving term order, against the given
    /// idfs being ignored or misaligned, against the reported statistics
    /// being the ones handed in, and against a short idf list being taken.
    #[test]
    fn finish_under_weighs_under_the_given_statistics() {
        let mut acc = LexicalAccumulator::new();
        acc.add_doc(1, "gamma alpha alpha").unwrap();
        acc.add_doc(2, "beta alpha").unwrap();
        assert_eq!(acc.vocabulary(), [("alpha".to_owned(), 2), ("beta".to_owned(), 1), ("gamma".to_owned(), 1)]);
        let mut short = LexicalAccumulator::new();
        short.add_doc(1, "gamma alpha").unwrap();
        assert_eq!(short.finish_under(9.0, &[1.0]).err(), Some(LexicalError::IdfCount { given: 1, terms: 2 }));
        let mut drained = acc.finish_under(9.0, &[0.5, 2.0, 3.0]).unwrap();
        assert_eq!((drained.n_docs, drained.avg_dl), (2, 2.5));
        let summaries = drained.next_df_batch(10).unwrap();
        let idfs: Vec<f64> = summaries.iter().map(|s| s.idf).collect();
        assert_eq!(idfs, [0.5, 2.0, 3.0]);
        // alpha's best posting is tf 2 in a three-token document, weighed under the given mean length.
        assert_eq!(summaries[0].max_weight, term_weight(2.0, 3.0, 9.0, 0.5));
        assert_eq!(summaries[1].max_weight, term_weight(1.0, 2.0, 9.0, 2.0));
    }

    #[test]
    fn scorer_ranks_and_skips_exactly() {
        let mut acc = LexicalAccumulator::new();
        let docs = ["alpha beta", "alpha alpha gamma", "beta beta beta", "gamma", "alpha beta gamma delta"];
        for (i, doc) in docs.iter().enumerate() {
            acc.add_doc(i as i64 + 1, doc).unwrap();
        }
        let (drained, summaries, rows) = drain(acc);
        let terms = ["alpha", "beta"];
        let idfs: Vec<f64> = terms.iter().map(|t| summaries.iter().find(|s| &s.term == t).unwrap().idf).collect();
        let bounds: HashMap<&str, f64> = summaries.iter().map(|s| (s.term.as_str(), s.max_weight)).collect();
        let blocks: Vec<ScoreBlock> = rows
            .iter()
            .filter_map(|r| {
                terms.iter().position(|t| *t == r.term).map(|term| ScoreBlock {
                    term,
                    bound: bounds[r.term.as_str()],
                    doc_ids: &r.doc_ids,
                    tfs: &r.tfs,
                    dls: &r.dls,
                })
            })
            .collect();
        let full = score(&blocks, &idfs, drained.avg_dl, 10, None, None);
        assert_eq!(full.len(), 4);
        assert!(full.windows(2).all(|w| w[0].1 >= w[1].1));
        let top1 = score(&blocks, &idfs, drained.avg_dl, 1, None, None);
        assert_eq!(top1, vec![full[0]]);
        let only = score(&blocks, &idfs, drained.avg_dl, 10, Some(&[3, 4]), None);
        assert_eq!(only.iter().map(|r| r.0).collect::<Vec<_>>(), [3]);
        assert_eq!(score(&blocks, &idfs, drained.avg_dl, 0, None, None), vec![]);
    }

    #[test]
    fn summary_round_trips_and_refuses_torn_blobs() {
        let mut blob = Vec::new();
        let firsts = [1i64, 129, 5000, 1 << 40];
        let maxes = [1.5f64, 0.25, 3.0, 1e-9];
        let mut previous = 0i64;
        for (&first, &weight) in firsts.iter().zip(&maxes) {
            append_varint(&mut blob, (first - previous) as u64);
            blob.extend_from_slice(&weight.to_le_bytes());
            previous = first;
        }
        assert_eq!(decode_summary(&blob).unwrap(), (firsts.to_vec(), maxes.to_vec()));
        assert_eq!(decode_summary(&[]).unwrap(), (vec![], vec![]));
        assert_eq!(decode_summary(&blob[..blob.len() - 1]).unwrap_err(), LexicalError::TruncatedSummary);
        assert_eq!(decode_summary(&[0x81]).unwrap_err(), LexicalError::TruncatedSummary);
        let mut flat = Vec::new();
        append_varint(&mut flat, 5);
        flat.extend_from_slice(&1.0f64.to_le_bytes());
        append_varint(&mut flat, 0);
        flat.extend_from_slice(&1.0f64.to_le_bytes());
        assert_eq!(decode_summary(&flat).unwrap_err(), LexicalError::NonMonotoneSummary);
    }

    #[test]
    fn competing_blocks_lift_by_the_best_candidate_inside() {
        let firsts = [1i64, 129, 257, 385];
        let maxes = [0.5f64, 2.0, 0.5, 0.5];
        assert_eq!(competing_blocks(&firsts, &maxes, &[], &[], 0.0, 0.0, None), vec![0, 1, 2, 3]);
        let candidates = [130i64, 300];
        let scores = [0.1f64, 1.7];
        assert_eq!(competing_blocks(&firsts, &maxes, &candidates, &scores, 2.1, 0.0, None), vec![1, 2]);
        assert_eq!(competing_blocks(&firsts, &maxes, &candidates, &scores, 2.25, 0.0, None), Vec::<usize>::new());
        assert_eq!(competing_blocks(&firsts, &maxes, &candidates, &scores, 2.25, 0.3, None), vec![1, 2]);
        // A candidate before the first block lies in no block; one on a
        // boundary belongs to the block it starts.
        assert_eq!(competing_blocks(&[100], &[1.0], &[5], &[9.0], 5.0, 0.0, None), Vec::<usize>::new());
        assert_eq!(competing_blocks(&[100], &[1.0], &[100], &[9.0], 5.0, 0.0, None), vec![0]);
        assert_eq!(competing_blocks(&[], &[], &[1], &[1.0], 0.0, 0.0, None), Vec::<usize>::new());
    }

    #[test]
    fn select_blocks_orders_terms_by_maximum_and_answers_in_input_order() {
        // Term a (max 2.0) is fetched first with rest = 0.5 + 0.0; term b
        // (max 0.5) after it with rest = 0; the empty term c contributes
        // nothing and names nothing.
        let a: (&[i64], &[f64]) = (&[1, 129], &[2.0, 1.0]);
        let b: (&[i64], &[f64]) = (&[1], &[0.5]);
        let c: (&[i64], &[f64]) = (&[], &[]);
        let selected = select_blocks(&[b, a, c], &[130], &[0.1], 2.4, None);
        // a's block 1: 1.0 + 0.5 rest < 2.4 alone, lifted 0.1 + 1.0 + 0.5 < 2.4 -> out;
        // a's block 0: 2.0 + 0.5 >= 2.4 -> in. b's block 0: 0.5 < 2.4, lift 0.1 -> out.
        assert_eq!(selected, vec![Vec::<usize>::new(), vec![0], Vec::<usize>::new()]);
        assert_eq!(select_blocks(&[], &[1], &[1.0], 0.0, None), Vec::<Vec<usize>>::new());
    }

    #[test]
    fn interval_pruned_select_score_and_count_match_explicit_candidates() {
        let mut acc = LexicalAccumulator::new();
        for id in 1..=512i64 {
            let body = match id % 4 {
                0 => "alpha beta alpha",
                1 => "alpha gamma",
                2 => "beta delta",
                _ => "gamma delta alpha",
            };
            acc.add_doc(id, body).unwrap();
        }
        let (drained, summaries, rows) = drain(acc);
        let alpha_sum = summaries.iter().find(|s| s.term == "alpha").unwrap();
        let beta_sum = summaries.iter().find(|s| s.term == "beta").unwrap();
        let (a_firsts, a_maxes) = decode_summary(&alpha_sum.blocks).unwrap();
        let (b_firsts, b_maxes) = decode_summary(&beta_sum.blocks).unwrap();
        // Two disjoint intervals with a hole carved in the middle, skipping middle blocks.
        let intervals = [(10i64, 40i64), (350i64, 420i64)];
        let picked = select_blocks(
            &[(&a_firsts, &a_maxes), (&b_firsts, &b_maxes)],
            &[],
            &[],
            0.0,
            Some(&intervals),
        );
        // Alpha has 384 postings (3 blocks): firsts are 1, 172, 342 -> block 1 [172..341] must be pruned.
        assert!(!picked[0].contains(&1), "middle block outside intervals must be skipped: {:?}", picked[0]);
        assert!(picked[0].contains(&0) && picked[0].contains(&2));
        // Empty visible intervals select nothing and score nothing.
        assert_eq!(
            select_blocks(&[(&a_firsts, &a_maxes)], &[], &[], 0.0, Some(&[])),
            vec![Vec::<usize>::new()]
        );

        let terms = ["alpha", "beta"];
        let idfs = [alpha_sum.idf, beta_sum.idf];
        let bounds: HashMap<&str, f64> = summaries.iter().map(|s| (s.term.as_str(), s.max_weight)).collect();
        let blocks: Vec<ScoreBlock> = rows
            .iter()
            .filter_map(|r| {
                terms.iter().position(|t| *t == r.term).map(|term| ScoreBlock {
                    term,
                    bound: bounds[r.term.as_str()],
                    doc_ids: &r.doc_ids,
                    tfs: &r.tfs,
                    dls: &r.dls,
                })
            })
            .collect();
        let explicit: Vec<i64> = (10..=40).chain(350..=420).collect();
        let by_intervals = score(&blocks, &idfs, drained.avg_dl, 25, None, Some(&intervals));
        let by_candidates = score(&blocks, &idfs, drained.avg_dl, 25, Some(&explicit), None);
        assert_eq!(by_intervals, by_candidates);
        // Intersection of candidates and visible_intervals must match set intersection.
        let narrow = [12i64, 25, 200, 360, 415, 500];
        let both = score(&blocks, &idfs, drained.avg_dl, 25, Some(&narrow), Some(&intervals));
        let narrow_vis = [12i64, 25, 360, 415];
        assert_eq!(both, score(&blocks, &idfs, drained.avg_dl, 25, Some(&narrow_vis), None));
        assert_eq!(score(&blocks, &idfs, drained.avg_dl, 25, None, Some(&[])), vec![]);

        let alpha_blobs: Vec<&[u8]> = rows.iter().filter(|r| r.term == "alpha").map(|r| r.doc_ids.as_slice()).collect();
        let beta_blobs: Vec<&[u8]> = rows.iter().filter(|r| r.term == "beta").map(|r| r.doc_ids.as_slice()).collect();
        let dfs = count_in_intervals(&[alpha_blobs.clone(), beta_blobs.clone()], &intervals);
        let expected_alpha = explicit.iter().filter(|&&id| id % 4 != 2).count() as u64;
        let expected_beta = explicit.iter().filter(|&&id| id % 4 == 0 || id % 4 == 2).count() as u64;
        assert_eq!(dfs, vec![expected_alpha, expected_beta]);
        assert_eq!(count_in_intervals(&[alpha_blobs, beta_blobs], &[]), vec![0, 0]);
    }

    #[test]
    fn term_weight_is_total_at_a_zero_mean_length() {
        for tf in [1.0, 3.0] {
            for dl in [0.0, 7.0] {
                let weight = term_weight(tf, dl, 0.0, 2.5);
                assert!(weight.is_finite());
                assert_eq!(weight, 2.5 * tf * (BM25_K1 + 1.0) / (tf + BM25_K1));
            }
        }
        let norm = BM25_K1 * (1.0 - BM25_B + BM25_B * 7.0 / 9.0);
        assert_eq!(term_weight(3.0, 7.0, 9.0, 2.5), 2.5 * 3.0 * (BM25_K1 + 1.0) / (3.0 + norm));
    }

    #[test]
    fn ascii_fast_path_matches_unicode_scanner() {
        let long = "a".repeat(65);
        let cases = [
            "",
            "a",
            "__",
            "_a_",
            "a_b",
            "PostingsBuilder pthread_create HTTPServer IOError2 UTF8Decoder 2faCode a1B2",
            "foo__bar___baz123ABC_xyz",
            long.as_str(),
        ];
        for sample in cases {
            let ascii_tokens = tokenize(sample);
            // Append a non-ASCII separator to force the Unicode Vec<char> scanner path.
            let unicode_sample = format!("{sample} \u{2014}");
            let unicode_tokens = tokenize(&unicode_sample);
            assert_eq!(ascii_tokens, unicode_tokens, "sample {sample:?}");
        }
    }
}
