//! A file's words: what BM25 needs of its chunks, held in two values a write stores beside the text.
//!
//! `chunk_lengths` is a varint count of chunks, then each chunk's token count as a varint. `words` is
//! one record a distinct term, in the terms' byte order: a varint byte length, the term's UTF-8, a
//! varint count of the chunks that hold it, then for each of those the varint step from the position
//! before it (the first from 0) and the varint count of the term there. The terms are the lexical
//! index's own, from the same scanner, so a chunk counted from its file's words is the document the
//! index holds of that chunk.
//!
//! A reader walks a file's records once beside the query's terms in the same order and stops past the
//! last of them. The values come back from a table, so every length in them is checked against the
//! bytes that are there, and a value that breaks its own layout is refused by name.

use std::collections::{BTreeMap, HashMap};

use crate::deadline::{CHECK_EVERY, Deadline};
use crate::lexical::{OverlayOutcome, append_varint, scan_terms};
use crate::postings::{PostingError, Varints};

/// One file's words as they are stored.
#[derive(Debug, PartialEq, Eq)]
pub struct FileWords {
    pub chunk_lengths: Vec<u8>,
    pub words: Vec<u8>,
}

/// One file's stored words for a query, its chunks numbered as documents from `first`.
#[derive(Debug, Clone, Copy)]
pub struct WordsRow<'a> {
    pub first: i64,
    pub chunk_lengths: &'a [u8],
    pub words: &'a [u8],
}

/// A stored value that breaks its own layout, named by its row's first document.
#[derive(Debug, PartialEq, Eq)]
pub struct WordsError {
    pub first: i64,
    pub fault: PostingError,
}

impl std::fmt::Display for WordsError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "the words of the row at document {} are damaged: {}", self.first, self.fault)
    }
}

impl std::error::Error for WordsError {}

/// Each file's words, in order, from the texts of its chunks.
///
/// The batch runs on the calling thread alone, since a write calls this and may do so in a forked
/// child, where a parallel kernel never returns.
pub fn chunk_words(files: &[Vec<&str>]) -> Vec<FileWords> {
    let mut chars = Vec::new();
    let mut scratch = String::new();
    files.iter().map(|chunks| file_words(chunks, &mut chars, &mut scratch)).collect()
}

/// The query's postings over files' stored words, a document a chunk: `first` plus its position.
///
/// The outcome is the overlay kernel's, with chunks for bodies: `reached` and `total_dl` count
/// chunks. The deadline is read before every `CHECK_EVERY`th row, so a file is counted whole or not
/// at all, and `completed` says whether every row was.
pub fn overlay_words(rows: &[WordsRow<'_>], terms: &[&str], deadline: Deadline) -> Result<OverlayOutcome, WordsError> {
    let mut wanted: BTreeMap<&[u8], Vec<usize>> = BTreeMap::new();
    for (position, term) in terms.iter().enumerate() {
        wanted.entry(term.as_bytes()).or_default().push(position);
    }
    let wanted: Vec<(&[u8], Vec<usize>)> = wanted.into_iter().collect();
    let postings = vec![Vec::new(); terms.len()];
    let mut outcome = OverlayOutcome { postings, reached: 0, total_dl: 0, completed: true };
    let mut lengths = Vec::new();
    for (ordinal, row) in rows.iter().enumerate() {
        if ordinal % CHECK_EVERY == 0 && deadline.past() {
            outcome.completed = false;
            return Ok(outcome);
        }
        count_row(row, &wanted, &mut lengths, &mut outcome).map_err(|fault| WordsError { first: row.first, fault })?;
    }
    Ok(outcome)
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

fn file_words(chunks: &[&str], chars: &mut Vec<char>, scratch: &mut String) -> FileWords {
    let mut chunk_lengths = Vec::new();
    append_varint(&mut chunk_lengths, chunks.len() as u64);
    let mut held: HashMap<String, Vec<(usize, u64)>> = HashMap::new();
    for (at, chunk) in chunks.iter().enumerate() {
        let mut length = 0u64;
        scan_terms(chunk, chars, scratch, |term| {
            length += 1;
            match held.get_mut(term) {
                Some(counts) => match counts.last_mut() {
                    Some((last, tf)) if *last == at => *tf += 1,
                    _ => counts.push((at, 1)),
                },
                None => {
                    held.insert(term.to_owned(), vec![(at, 1)]);
                }
            }
        });
        append_varint(&mut chunk_lengths, length);
    }
    let mut records: Vec<(String, Vec<(usize, u64)>)> = held.into_iter().collect();
    records.sort_unstable_by(|a, b| a.0.cmp(&b.0));
    let mut words = Vec::new();
    for (term, counts) in &records {
        append_varint(&mut words, term.len() as u64);
        words.extend_from_slice(term.as_bytes());
        append_varint(&mut words, counts.len() as u64);
        let mut last = 0;
        for &(at, tf) in counts {
            append_varint(&mut words, (at - last) as u64);
            append_varint(&mut words, tf);
            last = at;
        }
    }
    FileWords { chunk_lengths, words }
}

/// Add one row to *outcome*. `lengths` is the caller's reusable buffer.
fn count_row(
    row: &WordsRow<'_>,
    wanted: &[(&[u8], Vec<usize>)],
    lengths: &mut Vec<u32>,
    outcome: &mut OverlayOutcome,
) -> Result<(), PostingError> {
    lengths.clear();
    let mut stored = Varints::new(row.chunk_lengths);
    let count = stored.next()?.ok_or(PostingError::EmptyBlob)?;
    while let Some(length) = stored.next()? {
        lengths.push(narrow(length)?);
    }
    if lengths.len() as u64 != count {
        return Err(PostingError::CountMismatch { count, held: lengths.len() as u64 });
    }
    let mut records = Varints::new(row.words);
    let mut asked = wanted;
    while let Some(size) = records.next()? {
        let term = records.take(size)?;
        asked = &asked[asked.partition_point(|(sought, _)| *sought < term)..];
        let Some((sought, positions)) = asked.first() else { break };
        let pairs = records.required()?;
        if *sought != term {
            records.skip(pairs.checked_mul(2).ok_or(PostingError::OverWide)?)?;
            continue;
        }
        let mut at = 0u64;
        for pair in 0..pairs {
            let step = records.required()?;
            if pair > 0 && step == 0 {
                return Err(PostingError::NonPositiveDelta);
            }
            at = at.checked_add(step).ok_or(PostingError::Wrap)?;
            let tf = narrow(records.required()?)?;
            let held = PostingError::CountMismatch { count, held: at };
            let dl = *usize::try_from(at).ok().and_then(|at| lengths.get(at)).ok_or(held)?;
            for &position in positions {
                outcome.postings[position].push((row.first.wrapping_add(at as i64), tf, dl));
            }
        }
    }
    outcome.reached += count;
    outcome.total_dl += lengths.iter().map(|&length| u64::from(length)).sum::<u64>();
    Ok(())
}

fn narrow(value: u64) -> Result<u32, PostingError> {
    u32::try_from(value).map_err(|_| PostingError::OverWide)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::lexical::overlay_postings;

    const FILES: [&[&str]; 4] =
        [&["alpha beta alpha", "", "beta HTTPServer"], &[], &["gamma"], &["café beta", "beta beta alpha"]];

    fn made() -> Vec<FileWords> {
        chunk_words(&FILES.iter().map(|chunks| chunks.to_vec()).collect::<Vec<_>>())
    }

    fn rows(made: &[FileWords]) -> Vec<WordsRow<'_>> {
        let mut first = 1;
        let numbered = made.iter().zip(FILES).map(|(file, chunks)| {
            let row = WordsRow { first, chunk_lengths: &file.chunk_lengths, words: &file.words };
            first += chunks.len() as i64;
            row
        });
        numbered.collect()
    }

    #[test]
    fn a_file_is_its_lengths_and_its_terms_in_byte_order() {
        let made = made();
        assert_eq!(made[0].chunk_lengths, [3, 3, 0, 4]);
        let records: [&[u8]; 5] = [
            b"\x05alpha\x01\x00\x02",
            b"\x04beta\x02\x00\x01\x02\x01",
            b"\x04http\x01\x02\x01",
            b"\x0ahttpserver\x01\x02\x01",
            b"\x06server\x01\x02\x01",
        ];
        assert_eq!(made[0].words, records.concat());
        assert_eq!(made[1], FileWords { chunk_lengths: vec![0], words: Vec::new() });
    }

    #[test]
    fn a_query_counts_the_chunks_as_the_overlay_counts_their_texts() {
        let made = made();
        let chunks = FILES.iter().flat_map(|chunks| chunks.iter());
        let texts: Vec<(i64, &str)> = chunks.enumerate().map(|(at, text)| (at as i64 + 1, *text)).collect();
        for terms in [&["beta", "alpha", "beta"][..], &["http"], &["alp", "zeta"], &[]] {
            let counted = overlay_words(&rows(&made), terms, Deadline::never()).unwrap();
            assert_eq!(counted, overlay_postings(&texts, terms, Deadline::never()));
        }
    }

    #[test]
    fn the_deadline_is_read_before_every_64th_row_and_a_stopped_call_says_so() {
        let made = made();
        let many = vec![rows(&made)[0]; 200];
        let ahead = Deadline::at(std::time::Instant::now() + std::time::Duration::from_secs(60));
        let before = crate::deadline::clock_reads();
        let counted = overlay_words(&many, &["alpha"], ahead).unwrap();
        assert_eq!((counted.reached, counted.completed), (600, true));
        assert_eq!(crate::deadline::clock_reads() - before, 4);
        let passed = Deadline::at(std::time::Instant::now() - std::time::Duration::from_secs(1));
        let stopped = overlay_words(&many, &["alpha"], passed).unwrap();
        assert_eq!((stopped.reached, stopped.total_dl, stopped.completed), (0, 0, false));
    }

    #[test]
    fn every_cut_of_a_row_is_refused_or_read_and_never_panics() {
        let made = made();
        let whole = rows(&made)[0];
        for cut in 0..whole.words.len() {
            let _ = overlay_words(&[WordsRow { words: &whole.words[..cut], ..whole }], &["server"], Deadline::never());
        }
        for cut in 0..whole.chunk_lengths.len() {
            let torn = WordsRow { chunk_lengths: &whole.chunk_lengths[..cut], ..whole };
            let refused = overlay_words(&[torn], &["server"], Deadline::never()).unwrap_err();
            assert!(refused.to_string().starts_with("the words of the row at document 1 are damaged"));
        }
    }
}
