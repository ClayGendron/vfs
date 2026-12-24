//! The gram index's case fold: one table, generated from the matcher's own
//! simple case orbits (`gram_fold_table.rs`).
//!
//! The index is one folded stream that serves both case modes, so the fold
//! must send every pair of code points the matcher equates under case
//! insensitivity to one key; a pair it kept apart would rule out a file the
//! matcher returns. It merges nothing more: a fold wider than the matcher
//! costs precision and ties the stream to tables the matcher does not read.
//! ASCII letters are lowered without a lookup, any other code point is
//! looked up, and bytes that are not a code point (a lone surrogate the host
//! encoded with `surrogatepass`) pass through unchanged. No image is longer
//! in UTF-8 than its source, so a folded body is never longer than the body.

use crate::gram_fold_table::{DIGEST, ENTRIES, LARGEST_ORBIT};

/// The most code points one case orbit holds.
pub const GRAM_FOLD_LARGEST_ORBIT: usize = LARGEST_ORBIT;

/// *data* with every code point replaced by its orbit's image.
pub fn gram_fold(data: &[u8]) -> Vec<u8> {
    let mut out = vec![0; data.len()];
    let written = gram_fold_into(data, &mut out);
    out.truncate(written);
    out
}

/// Fold *data* into the front of *out*, which holds at least `data.len()` bytes, and return the
/// bytes written: never more than `data.len()`, since no image is longer than its source.
pub fn gram_fold_into(data: &[u8], out: &mut [u8]) -> usize {
    if data.is_ascii() {
        for (dst, &src) in out[..data.len()].iter_mut().zip(data) {
            *dst = src.to_ascii_lowercase();
        }
        return data.len();
    }
    let mut at = 0;
    for chunk in data.utf8_chunks() {
        for c in chunk.valid().chars() {
            if c.is_ascii() {
                out[at] = c.to_ascii_lowercase() as u8;
                at += 1;
            } else {
                at += fold_char(c).encode_utf8(&mut out[at..]).len();
            }
        }
        let invalid = chunk.invalid();
        out[at..at + invalid.len()].copy_from_slice(invalid);
        at += invalid.len();
    }
    at
}

/// *raw* with every `\r\n` and lone `\r` made a `\n`, then folded, into the front of *fold_buf*; returns the bytes
/// written. The bytes stand as they are: *raw* need not be UTF-8. *norm_buf* is scratch.
pub fn normalize_and_fold(raw: &[u8], norm_buf: &mut Vec<u8>, fold_buf: &mut Vec<u8>) -> usize {
    let normalized: &[u8] = if memchr::memchr(b'\r', raw).is_some() {
        norm_buf.clear();
        norm_buf.reserve(raw.len());
        let mut i = 0;
        while i < raw.len() {
            if raw[i] == b'\r' {
                norm_buf.push(b'\n');
                i += if raw.get(i + 1) == Some(&b'\n') { 2 } else { 1 };
            } else {
                norm_buf.push(raw[i]);
                i += 1;
            }
        }
        norm_buf.as_slice()
    } else {
        raw
    };
    fold_buf.resize(normalized.len(), 0);
    gram_fold_into(normalized, fold_buf)
}

/// The table's digest, 16 lower-case hexadecimal digits: it changes exactly when the table does.
pub fn gram_fold_digest() -> &'static str {
    DIGEST
}

/// The table's entries, (source, image), ascending by source.
pub fn gram_fold_entries() -> &'static [(u32, u32)] {
    &ENTRIES
}

/// The image of one code point: itself where the table has no entry.
fn fold_char(c: char) -> char {
    let point = u32::from(c);
    match ENTRIES.binary_search_by_key(&point, |&(source, _)| source) {
        Ok(at) => char::from_u32(ENTRIES[at].1).expect("the generator writes scalar values"),
        Err(_) => c,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use regex_syntax::hir::{ClassUnicode, ClassUnicodeRange};

    fn orbit(c: char) -> Vec<char> {
        let mut class = ClassUnicode::new([ClassUnicodeRange::new(c, c)]);
        class.case_fold_simple();
        class.iter().flat_map(|range| range.start()..=range.end()).collect()
    }

    fn fnv1a(entries: &[(u32, u32)]) -> String {
        let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
        for (source, image) in entries {
            for byte in source.to_le_bytes().into_iter().chain(image.to_le_bytes()) {
                hash = (hash ^ u64::from(byte)).wrapping_mul(0x0000_0100_0000_01b3);
            }
        }
        format!("{hash:016x}")
    }

    /// Fails when the linked regex-syntax's case tables move and the table is not generated again.
    #[test]
    fn the_table_is_the_matchers_orbits_at_every_code_point() {
        let (mut moved, mut largest) = (0, 1);
        for c in (0..=0x10_FFFF_u32).filter_map(char::from_u32) {
            let members = orbit(c);
            largest = largest.max(members.len());
            let image = match members.iter().find(|member| member.is_ascii_alphabetic()) {
                Some(letter) => letter.to_ascii_lowercase(),
                None => *members.iter().min().unwrap(),
            };
            for &member in &members {
                assert_eq!(fold_char(member), image, "U+{:X} in the orbit of U+{:X}", u32::from(member), u32::from(c));
            }
            if image != c {
                moved += 1;
                assert!(image.len_utf8() <= c.len_utf8(), "U+{:X} folds longer", u32::from(c));
            }
        }
        assert_eq!(ENTRIES.len(), moved);
        assert_eq!(LARGEST_ORBIT, largest);
        assert!(ENTRIES.windows(2).all(|pair| pair[0].0 < pair[1].0), "entries ascend by source");
        assert_eq!(fnv1a(&ENTRIES), DIGEST);
    }

    #[test]
    fn ascii_lowers_and_other_cased_letters_take_their_image() {
        assert_eq!(gram_fold(b"Kmalloc_COUNT 42"), b"kmalloc_count 42");
        assert_eq!(gram_fold("\u{212A}elvin".as_bytes()), b"kelvin");
        assert_eq!(
            gram_fold("Stra\u{DF}e \u{130} \u{131} \u{FB01}".as_bytes()),
            "stra\u{DF}e \u{130} \u{131} \u{FB01}".as_bytes()
        );
    }

    #[test]
    fn folding_into_a_buffer_writes_the_folded_prefix() {
        let source = "\u{212A}elvin \u{212B}".as_bytes();
        let mut out = vec![0xAA; source.len() + 2];
        let written = gram_fold_into(source, &mut out);
        assert_eq!(&out[..written], "kelvin \u{C5}".as_bytes());
        assert_eq!(written, source.len() - 3);
        assert_eq!(out[written..], [0xAA; 5]);
    }

    #[test]
    fn bytes_that_are_not_a_code_point_pass_through() {
        let lone_surrogate = b"A\xED\xA0\x80B\xFFc";
        assert_eq!(gram_fold(lone_surrogate), b"a\xED\xA0\x80b\xFFc");
    }
}
