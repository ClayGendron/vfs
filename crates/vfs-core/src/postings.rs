//! Posting-list accumulation, the delta+varint blob codec, and the grep
//! candidate kernel.
//!
//! One gram's doc list is one blob: a varint count, then LEB128 varints of
//! the strictly positive deltas between consecutive ids. Docs must arrive
//! in strictly increasing id order, so each gram's deltas are encoded
//! incrementally as they arrive and peak memory is the compressed index,
//! never a raw id table. Draining is gram-ordered and byte-capped so the
//! host can insert bounded batches.
//!
//! The read side is one fused call, [`candidate_ids`]: the planner's chosen
//! blobs per AND-group come in rarest-first, and at most `cap` sorted
//! survivors go out — decode, AND, OR, allow-list intersect and cap all
//! happen here, so doc ids never materialize on the host until capped.
//! Decode refuses rather than guesses: every malformed-blob class
//! (truncated, over-wide or non-canonical varints, count mismatch,
//! non-positive delta, int64 wrap) is a [`PostingError`], never a wrong
//! candidate set.

use rayon::prelude::*;

use crate::gram_fold::normalize_and_fold;
use crate::grams::GramExtractor;

const GRAM_SPACE: usize = 1 << 24;
const RAW_PARALLEL_THRESHOLD: usize = 8;

// ceil(63 / 7): the widest canonical varint a legal value can need.
const MAX_VARINT_BYTES: usize = 9;

#[derive(Debug, PartialEq, Eq)]
pub enum PostingError {
    EmptyBlob,
    Truncated,
    OverWide,
    NonCanonical,
    CountMismatch { count: u64, held: u64 },
    NonPositiveDelta,
    Wrap,
}

impl std::fmt::Display for PostingError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::EmptyBlob => write!(f, "empty posting blob (a valid empty list is one zero byte)"),
            Self::Truncated => write!(f, "truncated varint at end of blob"),
            Self::OverWide => write!(f, "over-wide varint"),
            Self::NonCanonical => write!(f, "non-canonical varint spelling"),
            Self::CountMismatch { count, held } => write!(f, "count header says {count}, blob holds {held}"),
            Self::NonPositiveDelta => write!(f, "non-positive delta"),
            Self::Wrap => write!(f, "doc ids not monotone (int64 wrap)"),
        }
    }
}

impl std::error::Error for PostingError {}

#[derive(Debug, PartialEq, Eq)]
pub enum AddDocError {
    NonIncreasingDocId { doc_id: i64, last: i64 },
}

impl std::fmt::Display for AddDocError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::NonIncreasingDocId { doc_id, last } => {
                write!(f, "doc ids must be strictly increasing and positive; got {doc_id} after {last}")
            }
        }
    }
}

impl std::error::Error for AddDocError {}

struct GramList {
    gram: u32,
    last_id: i64,
    count: u32,
    deltas: Vec<u8>,
}

pub struct PostingsAccumulator {
    // gram -> index into `lists`, -1 when absent; direct index beats hashing
    // at this key-space size and makes the drain order the natural gram order.
    slots: Vec<i32>,
    lists: Vec<GramList>,
    extractor: GramExtractor,
    scratch: Vec<u32>,
    last_doc_id: i64,
}

impl PostingsAccumulator {
    pub fn new() -> Self {
        Self {
            slots: vec![-1i32; GRAM_SPACE],
            lists: Vec::new(),
            extractor: GramExtractor::new(),
            scratch: Vec::new(),
            last_doc_id: 0,
        }
    }

    fn post_grams(&mut self, doc_id: i64, grams: &[u32]) {
        for &gram in grams {
            let slot = &mut self.slots[gram as usize];
            if *slot < 0 {
                *slot = self.lists.len() as i32;
                self.lists.push(GramList { gram, last_id: 0, count: 0, deltas: Vec::new() });
            }
            let list = &mut self.lists[*slot as usize];
            append_varint(&mut list.deltas, (doc_id - list.last_id) as u64);
            list.last_id = doc_id;
            list.count += 1;
        }
        self.last_doc_id = doc_id;
    }

    /// Extract `data`'s distinct grams and post `doc_id` on each of them.
    pub fn add_doc(&mut self, doc_id: i64, data: &[u8]) -> Result<(), AddDocError> {
        if doc_id <= self.last_doc_id {
            return Err(AddDocError::NonIncreasingDocId { doc_id, last: self.last_doc_id });
        }
        let mut scratch = std::mem::take(&mut self.scratch);
        self.extractor.unique_grams(data, &mut scratch);
        self.post_grams(doc_id, &scratch);
        self.scratch = scratch;
        Ok(())
    }

    /// Normalize newlines, case-fold, extract distinct grams (in parallel for larger batches),
    /// and post each raw UTF-8 document in strictly increasing `doc_id` order.
    pub fn add_raw_docs(&mut self, docs: &[(i64, &str)]) -> Result<(), AddDocError> {
        let mut prev = self.last_doc_id;
        for &(doc_id, _) in docs {
            if doc_id <= prev {
                return Err(AddDocError::NonIncreasingDocId { doc_id, last: prev });
            }
            prev = doc_id;
        }
        if docs.len() < RAW_PARALLEL_THRESHOLD {
            let mut norm_buf = Vec::new();
            let mut fold_buf = Vec::new();
            let mut scratch = std::mem::take(&mut self.scratch);
            for &(doc_id, raw) in docs {
                let len = normalize_and_fold(raw.as_bytes(), &mut norm_buf, &mut fold_buf);
                self.extractor.unique_grams(&fold_buf[..len], &mut scratch);
                self.post_grams(doc_id, &scratch);
            }
            self.scratch = scratch;
            return Ok(());
        }
        let extracted: Vec<(i64, Vec<u32>)> = docs
            .par_iter()
            .map_init(
                || (Vec::new(), Vec::new(), GramExtractor::new()),
                |(norm_buf, fold_buf, extractor), &(doc_id, raw)| {
                    let len = normalize_and_fold(raw.as_bytes(), norm_buf, fold_buf);
                    let mut grams = Vec::new();
                    extractor.unique_grams(&fold_buf[..len], &mut grams);
                    (doc_id, grams)
                },
            )
            .collect();
        for (doc_id, grams) in extracted {
            self.post_grams(doc_id, &grams);
        }
        Ok(())
    }

    /// Seal the accumulator into its gram-ordered drain.
    pub fn finish(mut self) -> DrainedPostings {
        self.lists.sort_unstable_by_key(|list| list.gram);
        DrainedPostings { lists: self.lists, cursor: 0 }
    }
}

impl Default for PostingsAccumulator {
    fn default() -> Self {
        Self::new()
    }
}

pub struct PostingRow {
    pub gram: u32,
    pub blob: Vec<u8>,
    pub doc_count: u32,
}

pub struct DrainedPostings {
    lists: Vec<GramList>,
    cursor: usize,
}

impl DrainedPostings {
    /// The next gram-ordered batch of encoded rows, sliced by accumulated
    /// blob bytes only (a batch always carries at least one row); `None`
    /// when exhausted. Drained rows release their delta buffers.
    pub fn next_batch(&mut self, byte_cap: usize) -> Option<Vec<PostingRow>> {
        let mut batch = Vec::new();
        let visited = self.visit_next_batch(byte_cap, |gram, count_hdr, deltas, doc_count| {
            let mut blob = Vec::with_capacity(count_hdr.len() + deltas.len());
            blob.extend_from_slice(count_hdr);
            blob.extend_from_slice(deltas);
            batch.push(PostingRow { gram, blob, doc_count });
        });
        visited.then_some(batch)
    }

    /// Visit the next gram-ordered byte-capped batch without allocating per-row blobs.
    pub(crate) fn visit_next_batch(
        &mut self,
        byte_cap: usize,
        mut sink: impl FnMut(u32, &[u8], &[u8], u32),
    ) -> bool {
        if self.cursor >= self.lists.len() {
            return false;
        }
        let mut batch_bytes = 0usize;
        let mut emitted = false;
        let mut hdr = [0u8; 10];
        while self.cursor < self.lists.len() {
            let list = &mut self.lists[self.cursor];
            let hdr_len = encode_varint_buf(u64::from(list.count), &mut hdr);
            let blob_len = hdr_len + list.deltas.len();
            if emitted && batch_bytes + blob_len > byte_cap {
                break;
            }
            sink(list.gram, &hdr[..hdr_len], &list.deltas, list.count);
            list.deltas = Vec::new();
            batch_bytes += blob_len;
            emitted = true;
            self.cursor += 1;
        }
        emitted
    }
}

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

fn append_varint(out: &mut Vec<u8>, mut value: u64) {
    while value >= 0x80 {
        out.push((value & 0x7F) as u8 | 0x80);
        value >>= 7;
    }
    out.push(value as u8);
}

// ---------------------------------------------------------------------------
// The read side: streaming decode and the fused candidate kernel
// ---------------------------------------------------------------------------

/// A streaming varint reader with the codec's structural refusals.
pub(crate) struct Varints<'a> {
    blob: &'a [u8],
    pos: usize,
}

impl<'a> Varints<'a> {
    pub(crate) fn new(blob: &'a [u8]) -> Self {
        Self { blob, pos: 0 }
    }

    #[inline]
    pub(crate) fn next(&mut self) -> Result<Option<u64>, PostingError> {
        if self.pos >= self.blob.len() {
            return Ok(None);
        }
        let start = self.pos;
        let mut value: u64 = 0;
        let mut shift: u32 = 0;
        loop {
            let Some(&byte) = self.blob.get(self.pos) else {
                return Err(PostingError::Truncated);
            };
            self.pos += 1;
            if self.pos - start > MAX_VARINT_BYTES {
                return Err(PostingError::OverWide);
            }
            value |= u64::from(byte & 0x7F) << shift;
            if byte & 0x80 == 0 {
                if self.pos - start > 1 && byte == 0 {
                    return Err(PostingError::NonCanonical);
                }
                return Ok(Some(value));
            }
            shift += 7;
        }
    }

    /// The next value, where the layout says that one follows.
    #[inline]
    pub(crate) fn required(&mut self) -> Result<u64, PostingError> {
        self.next()?.ok_or(PostingError::Truncated)
    }

    /// The next *len* raw bytes.
    #[inline]
    pub(crate) fn take(&mut self, len: u64) -> Result<&'a [u8], PostingError> {
        let left = &self.blob[self.pos..];
        let taken = usize::try_from(len).ok().and_then(|len| left.get(..len)).ok_or(PostingError::Truncated)?;
        self.pos += taken.len();
        Ok(taken)
    }

    /// Step over *count* values: a value ends at its first byte under 0x80, so none is decoded.
    #[inline]
    pub(crate) fn skip(&mut self, count: u64) -> Result<(), PostingError> {
        let mut left = count;
        while left > 0 {
            let byte = self.blob.get(self.pos).ok_or(PostingError::Truncated)?;
            self.pos += 1;
            left -= u64::from(*byte < 0x80);
        }
        Ok(())
    }
}

/// The doc ids of one count-prefixed delta blob, streamed and validated.
struct Postings<'a> {
    varints: Varints<'a>,
    count: u64,
    seen: u64,
    last: i64,
}

impl<'a> Postings<'a> {
    fn new(blob: &'a [u8]) -> Result<Self, PostingError> {
        let mut varints = Varints::new(blob);
        let Some(count) = varints.next()? else {
            return Err(PostingError::EmptyBlob);
        };
        Ok(Self { varints, count, seen: 0, last: 0 })
    }

    /// The next id, or `None` once the blob is exhausted and its count agrees.
    #[inline]
    fn next(&mut self) -> Result<Option<i64>, PostingError> {
        let Some(delta) = self.varints.next()? else {
            if self.seen != self.count {
                return Err(PostingError::CountMismatch { count: self.count, held: self.seen });
            }
            return Ok(None);
        };
        let delta = delta as i64;
        if delta < 1 {
            return Err(PostingError::NonPositiveDelta);
        }
        // Positive deltas keep true ids monotone and positive; an int64 wrap
        // always passes through a non-positive value, so sign is the check.
        self.last = self.last.wrapping_add(delta);
        if self.last <= 0 {
            return Err(PostingError::Wrap);
        }
        self.seen += 1;
        Ok(Some(self.last))
    }

    fn collect(mut self) -> Result<Vec<i64>, PostingError> {
        let mut out = Vec::with_capacity(self.count as usize);
        while let Some(id) = self.next()? {
            out.push(id);
        }
        Ok(out)
    }
}

/// Decode a posting blob to its doc ids, refusing corruption.
pub fn decode_postings(blob: &[u8]) -> Result<Vec<i64>, PostingError> {
    Postings::new(blob)?.collect()
}

/// The grep candidate kernel: at most `cap` sorted survivors, plus the
/// uncapped count so the host can report the truncation.
///
/// Each group is an AND over its blobs, rarest-first as the planner chose
/// them: the first blob is decoded once and every later blob streams
/// against the shrinking survivor set, so nothing but the rarest list ever
/// materializes. Groups OR together (sorted, deduplicated), then meet
/// `allow` (a sorted scoped allow-list) when given. An empty group
/// nominates nothing. Every blob is fully validated even when the
/// intersection is already empty — a corrupt row is refused, never hidden
/// by a lucky short-circuit on the merge.
pub fn candidate_ids(
    groups: &[Vec<&[u8]>],
    allow: Option<&[i64]>,
    cap: usize,
) -> Result<(Vec<i64>, usize), PostingError> {
    let mut union: Vec<i64> = Vec::new();
    let mut merged_groups = 0usize;
    for group in groups {
        let Some((first, rest)) = group.split_first() else {
            continue;
        };
        let mut survivors = decode_postings(first)?;
        for blob in rest {
            survivors = intersect_stream(&survivors, blob)?;
        }
        if !survivors.is_empty() {
            union.extend_from_slice(&survivors);
            merged_groups += 1;
        }
    }
    // One group's survivors are already sorted and unique; only a real
    // union needs the sort.
    if merged_groups > 1 {
        union.sort_unstable();
        union.dedup();
    }
    if let Some(allow) = allow {
        union = intersect_sorted(&union, allow);
    }
    let total = union.len();
    union.truncate(cap);
    Ok((union, total))
}

/// The survivors of `current` that also appear in `blob`, streamed.
fn intersect_stream(current: &[i64], blob: &[u8]) -> Result<Vec<i64>, PostingError> {
    let mut postings = Postings::new(blob)?;
    let mut kept = Vec::with_capacity(current.len());
    let mut pos = 0usize;
    while let Some(id) = postings.next()? {
        while pos < current.len() && current[pos] < id {
            pos += 1;
        }
        if pos < current.len() && current[pos] == id {
            kept.push(id);
            pos += 1;
        }
    }
    Ok(kept)
}

/// The sorted intersection of two sorted, deduplicated id lists.
fn intersect_sorted(left: &[i64], right: &[i64]) -> Vec<i64> {
    let mut out = Vec::with_capacity(left.len().min(right.len()));
    let (mut i, mut j) = (0usize, 0usize);
    while i < left.len() && j < right.len() {
        match left[i].cmp(&right[j]) {
            std::cmp::Ordering::Less => i += 1,
            std::cmp::Ordering::Greater => j += 1,
            std::cmp::Ordering::Equal => {
                out.push(left[i]);
                i += 1;
                j += 1;
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::grams::gram_key;

    fn encode_reference(doc_ids: &[i64]) -> Vec<u8> {
        let mut out = Vec::new();
        append_varint(&mut out, doc_ids.len() as u64);
        let mut prev = 0i64;
        for &id in doc_ids {
            append_varint(&mut out, (id - prev) as u64);
            prev = id;
        }
        out
    }

    fn drain_all(drained: &mut DrainedPostings, byte_cap: usize) -> Vec<PostingRow> {
        let mut rows = Vec::new();
        while let Some(batch) = drained.next_batch(byte_cap) {
            rows.extend(batch);
        }
        rows
    }

    #[test]
    fn blobs_match_reference_codec_in_gram_order() {
        let mut acc = PostingsAccumulator::new();
        acc.add_doc(3, b"abc").unwrap();
        acc.add_doc(200, b"bcd").unwrap();
        acc.add_doc(1_000_000, b"abc").unwrap();
        let rows = drain_all(&mut acc.finish(), usize::MAX);
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].gram, gram_key(b"abc"));
        assert_eq!(rows[0].blob, encode_reference(&[3, 1_000_000]));
        assert_eq!(rows[0].doc_count, 2);
        assert_eq!(rows[1].gram, gram_key(b"bcd"));
        assert_eq!(rows[1].blob, encode_reference(&[200]));
    }

    #[test]
    fn refuses_non_increasing_doc_ids() {
        let mut acc = PostingsAccumulator::new();
        acc.add_doc(5, b"abc").unwrap();
        assert!(acc.add_doc(5, b"xyz").is_err());
        assert!(acc.add_doc(4, b"xyz").is_err());
        let mut fresh = PostingsAccumulator::new();
        assert!(fresh.add_doc(0, b"abc").is_err());
        assert!(fresh.add_doc(-3, b"abc").is_err());
    }

    #[test]
    fn byte_cap_slices_batches_but_never_starves() {
        let mut acc = PostingsAccumulator::new();
        acc.add_doc(1, b"abcdefgh").unwrap();
        let mut drained = acc.finish();
        let mut total = 0;
        while let Some(batch) = drained.next_batch(1) {
            assert_eq!(batch.len(), 1, "cap below one blob still yields one row");
            total += batch.len();
        }
        assert_eq!(total, 6);
    }

    #[test]
    fn empty_and_short_docs_post_nothing() {
        let mut acc = PostingsAccumulator::new();
        acc.add_doc(1, b"").unwrap();
        acc.add_doc(2, b"ab").unwrap();
        let mut drained = acc.finish();
        assert!(drained.next_batch(1024).is_none());
    }

    fn varint(value: u64) -> Vec<u8> {
        let mut out = Vec::new();
        append_varint(&mut out, value);
        out
    }

    #[test]
    fn decode_round_trips_the_reference_encoder() {
        for ids in [vec![], vec![1], vec![3, 200, 1 << 62], (1..300).collect::<Vec<i64>>(), vec![i64::MAX]] {
            assert_eq!(decode_postings(&encode_reference(&ids)).unwrap(), ids);
        }
        assert_eq!(decode_postings(&[0]).unwrap(), Vec::<i64>::new());
    }

    #[test]
    fn decode_refuses_every_malformed_class() {
        assert_eq!(decode_postings(b"").unwrap_err(), PostingError::EmptyBlob);
        assert_eq!(decode_postings(&[0x01, 0x81]).unwrap_err(), PostingError::Truncated);
        let mut wide = vec![0x01];
        wide.extend([0x80; 10]);
        wide.push(0x01);
        assert_eq!(decode_postings(&wide).unwrap_err(), PostingError::OverWide);
        let mut minimal = varint(1);
        minimal.extend([0x85, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x80, 0x01]);
        assert_eq!(decode_postings(&minimal).unwrap_err(), PostingError::OverWide);
        assert_eq!(decode_postings(&[0x01, 0x81, 0x00]).unwrap_err(), PostingError::NonCanonical);
        assert_eq!(decode_postings(&[0x02, 0x01]).unwrap_err(), PostingError::CountMismatch { count: 2, held: 1 });
        assert_eq!(decode_postings(&[0x02, 0x01, 0x00]).unwrap_err(), PostingError::NonPositiveDelta);
        let mut wrap = varint(2);
        wrap.extend(varint(i64::MAX as u64));
        wrap.extend(varint(i64::MAX as u64));
        assert_eq!(decode_postings(&wrap).unwrap_err(), PostingError::Wrap);
    }

    #[test]
    fn candidates_and_or_allow_and_cap() {
        let a = encode_reference(&[1, 2, 3, 5, 8, 13]);
        let b = encode_reference(&[2, 3, 8, 21]);
        let c = encode_reference(&[3, 8, 34]);
        let d = encode_reference(&[40, 41]);
        let groups: Vec<Vec<&[u8]>> = vec![vec![&a, &b, &c], vec![&d], vec![]];
        assert_eq!(candidate_ids(&groups, None, 100).unwrap(), (vec![3, 8, 40, 41], 4));
        assert_eq!(candidate_ids(&groups, Some(&[8, 9, 41]), 100).unwrap(), (vec![8, 41], 2));
        // The cap slices after the allow-list meets the union; the count is pre-cap.
        assert_eq!(candidate_ids(&groups, Some(&[3, 8, 41]), 2).unwrap(), (vec![3, 8], 3));
        assert_eq!(candidate_ids(&groups, None, 0).unwrap(), (vec![], 4));
        // Overlapping groups deduplicate; an empty first blob empties its group.
        let overlap: Vec<Vec<&[u8]>> = vec![vec![&a], vec![&b]];
        assert_eq!(candidate_ids(&overlap, None, 100).unwrap().0, vec![1, 2, 3, 5, 8, 13, 21]);
        let none = encode_reference(&[]);
        let emptied: Vec<Vec<&[u8]>> = vec![vec![&none, &a]];
        assert_eq!(candidate_ids(&emptied, None, 100).unwrap(), (vec![], 0));
        assert_eq!(candidate_ids(&[], None, 100).unwrap(), (vec![], 0));
    }

    #[test]
    fn a_corrupt_later_blob_is_refused_even_when_survivors_are_empty() {
        let none = encode_reference(&[]);
        let groups: Vec<Vec<&[u8]>> = vec![vec![&none, &[0x02, 0x01][..]]];
        assert_eq!(candidate_ids(&groups, None, 10).unwrap_err(), PostingError::CountMismatch { count: 2, held: 1 });
    }

    #[test]
    fn add_raw_docs_matches_add_doc_across_parallel_threshold() {
        let docs: Vec<(i64, String)> = (1..=20)
            .map(|i| (i, format!("LineOne_{i}\r\nKmalloc_COUNT\r\u{212A}elvin_body_{i}\n")))
            .collect();
        let mut raw_acc = PostingsAccumulator::new();
        let views: Vec<(i64, &str)> = docs.iter().map(|(id, s)| (*id, s.as_str())).collect();
        raw_acc.add_raw_docs(&views).unwrap();
        let mut ref_acc = PostingsAccumulator::new();
        for (id, text) in &docs {
            let norm = text.replace("\r\n", "\n").replace('\r', "\n");
            let folded = crate::gram_fold::gram_fold(norm.as_bytes());
            ref_acc.add_doc(*id, &folded).unwrap();
        }
        let raw_rows: Vec<(u32, Vec<u8>, u32)> = raw_acc
            .finish()
            .next_batch(usize::MAX)
            .unwrap()
            .into_iter()
            .map(|r| (r.gram, r.blob, r.doc_count))
            .collect();
        let ref_rows: Vec<(u32, Vec<u8>, u32)> = ref_acc
            .finish()
            .next_batch(usize::MAX)
            .unwrap()
            .into_iter()
            .map(|r| (r.gram, r.blob, r.doc_count))
            .collect();
        assert_eq!(raw_rows, ref_rows);
    }
}
