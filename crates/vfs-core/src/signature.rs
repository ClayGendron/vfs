//! The gram signature of a body: a Bloom filter over its distinct trigrams.
//!
//! A signature says that a body cannot hold a trigram and is never wrong when it says so. The size
//! follows the body: six bits a distinct trigram rounded up to a multiple of 64, never under 512 bits
//! nor over 131,072, so the value's own length is the size and none is stored beside it. A trigram
//! sets three bits, taken from one 64-bit multiply of its packed key, so its hashes do not depend on
//! the body and a reader computes a pattern's once. Bit `p` is bit `p & 7` of byte `p >> 3`, counted
//! from the lowest, the order of Postgres's `get_bit` over `bytea`.

use std::cell::RefCell;

use crate::gram_fold::normalize_and_fold;
use crate::grams::GramExtractor;

/// Bits a distinct trigram adds to a signature.
pub const SIGNATURE_GRAM_BITS: usize = 6;
/// Bits a trigram sets.
pub const SIGNATURE_HASHES: usize = 3;
/// The smallest signature, in bits.
pub const SIGNATURE_FLOOR_BITS: usize = 512;
/// The largest signature, in bits.
pub const SIGNATURE_CAP_BITS: usize = 131_072;
/// The trigrams of one group a test asks for: leaving the rest out admits more bodies and never fewer.
pub const SIGNATURE_GROUP_GRAMS: usize = 16;

/// A signature's size in bits is a multiple of this.
pub const SIGNATURE_STEP_BITS: usize = 64;

// What a thread's two body buffers keep between calls: a larger body's room is given back.
const KEPT_BUFFER_BYTES: usize = 1 << 20;
const MULTIPLIER: u64 = 0x9E37_79B9_7F4A_7C15;

struct Scratch {
    extractor: GramExtractor,
    normalized: Vec<u8>,
    folded: Vec<u8>,
    grams: Vec<u32>,
}

thread_local! {
    // The extractor's bitset is 2 MiB, so a thread keeps one; a shared one would hold every other caller for a batch.
    static SCRATCH: RefCell<Scratch> = RefCell::new(Scratch {
        extractor: GramExtractor::new(),
        normalized: Vec::new(),
        folded: Vec::new(),
        grams: Vec::new(),
    });
}

/// Each raw body's signature, in order: all zero for a body whose folded bytes hold no trigram.
///
/// A body is newline-normalized and folded here, as the gram index folds it, and its bytes need not be
/// UTF-8. The batch runs on the calling thread alone, since a write calls this and may do so in a
/// forked child, where a parallel kernel never returns.
pub fn signatures(bodies: &[&[u8]]) -> Vec<Vec<u8>> {
    SCRATCH.with_borrow_mut(|scratch| {
        let Scratch { extractor, normalized, folded, grams } = scratch;
        let made = bodies
            .iter()
            .map(|body| {
                let len = normalize_and_fold(body, normalized, folded);
                extractor.unique_grams(&folded[..len], grams);
                signature_of(grams)
            })
            .collect();
        normalized.truncate(KEPT_BUFFER_BYTES);
        normalized.shrink_to(KEPT_BUFFER_BYTES);
        folded.truncate(KEPT_BUFFER_BYTES);
        folded.shrink_to(KEPT_BUFFER_BYTES);
        made
    })
}

/// The signature of one set of distinct packed trigrams.
pub fn signature_of(grams: &[u32]) -> Vec<u8> {
    let wanted = (grams.len() * SIGNATURE_GRAM_BITS).next_multiple_of(SIGNATURE_STEP_BITS);
    let mut bits = vec![0u8; wanted.clamp(SIGNATURE_FLOOR_BITS, SIGNATURE_CAP_BITS) / 8];
    let octets = bits.len();
    for hash in grams.iter().flat_map(|&gram| gram_hashes(gram)) {
        let at = position(hash, octets);
        bits[at >> 3] |= 1 << (at & 7);
    }
    bits
}

/// The hashes a gram plan asks a signature for: a group a branch, every hash of one group required.
///
/// A group asks for at most `SIGNATURE_GROUP_GRAMS` trigrams, taken evenly along its sorted keys, so that
/// they come from the whole of a long literal. Every first hash comes before any second, because a body that
/// lacks a trigram is refused soonest by another one.
pub fn signature_tests(plan: &[Vec<u32>]) -> Vec<Vec<u32>> {
    plan.iter()
        .map(|branch| {
            let mut grams = branch.clone();
            grams.sort_unstable();
            grams.dedup();
            let held = grams.len();
            if held > SIGNATURE_GROUP_GRAMS {
                grams = (0..SIGNATURE_GROUP_GRAMS).map(|at| grams[at * held / SIGNATURE_GROUP_GRAMS]).collect();
            }
            (0..SIGNATURE_HASHES).flat_map(|turn| grams.iter().map(move |&gram| gram_hashes(gram)[turn])).collect()
        })
        .collect()
}

/// Whether a body with these *bits* may hold every trigram of some group of *tests*.
///
/// An empty value is no signature and rules nothing out.
pub fn signature_admits(bits: &[u8], tests: &[Vec<u32>]) -> bool {
    let held = |hash: &u32| {
        let at = position(*hash, bits.len());
        bits[at >> 3] >> (at & 7) & 1 == 1
    };
    bits.is_empty() || tests.iter().any(|group| group.iter().all(held))
}

fn gram_hashes(gram: u32) -> [u32; SIGNATURE_HASHES] {
    let product = u64::from(gram).wrapping_mul(MULTIPLIER);
    let (high, step) = ((product >> 32) as u32, product as u32 | 1);
    std::array::from_fn(|turn| high.wrapping_add(step.wrapping_mul(turn as u32)))
}

/// A hash onto the bits of a signature of *octets* bytes: `(hash * octets * 8) >> 32`.
fn position(hash: u32, octets: usize) -> usize {
    ((u64::from(hash) * octets as u64) >> 29) as usize
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::grams::gram_key;

    #[test]
    fn the_hashes_of_three_trigrams_are_the_formats_own() {
        let cases = [
            (&b"abc"[..], 6_382_179, [2_337_689_775, 1_285_117_646, 232_545_517], [2_229, 1_225, 221]),
            (&b"ret"[..], 7_497_076, [3_368_289_905, 450_005_238, 1_826_687_867], [3_212, 429, 1_742]),
            ("日".as_bytes(), 15_112_101, [255_212_431, 2_219_218_968, 4_183_225_505], [243, 2_116, 3_989]),
        ];
        for (raw, key, hashes, at_512_bytes) in cases {
            assert_eq!(gram_key(raw), key);
            assert_eq!(gram_hashes(key), hashes);
            assert_eq!(hashes.map(|hash| position(hash, 512)), at_512_bytes);
        }
    }

    #[test]
    fn one_trigram_sets_three_bits_of_the_smallest_size() {
        let made = signatures(&[b"abc"]).remove(0);
        let set: Vec<(usize, u8)> = made.iter().copied().enumerate().filter(|(_, byte)| *byte != 0).collect();
        assert_eq!((made.len(), set), (64, vec![(3, 0x08), (19, 0x02), (34, 0x40)]));
    }

    #[test]
    fn the_size_follows_the_distinct_trigrams_between_its_bounds() {
        for (grams, bits) in [(0, 512), (85, 512), (86, 576), (1_112, 6_720), (20_000, 120_000), (30_000, 131_072)] {
            let keys: Vec<u32> = (0..grams).collect();
            assert_eq!(signature_of(&keys).len() * 8, bits);
        }
    }

    #[test]
    fn a_body_with_no_trigram_sets_no_bit_and_raw_bytes_are_signed() {
        let made = signatures(&[b"", b"ab", b"a\r\n", b"ABC", b"\xff\xfe\x00"]);
        assert!(made[..3].iter().all(|bits| *bits == [0u8; 64]));
        assert_eq!(made[3], signatures(&[b"abc"])[0]);
        assert_ne!(made[4], [0u8; 64]);
    }

    #[test]
    fn a_plan_passes_where_one_group_passes_whole() {
        let bits = signatures(&[b"alpha beta"]).remove(0);
        let keys = |text: &[u8]| text.windows(3).map(gram_key).collect::<Vec<u32>>();
        let admits = |plan: &[Vec<u32>]| signature_admits(&bits, &signature_tests(plan));
        assert!(admits(&[keys(b"alpha")]));
        assert!(!admits(&[keys(b"gamma")]));
        assert!(admits(&[keys(b"gamma"), keys(b"beta")]));
        assert!(!admits(&[[keys(b"beta"), keys(b"gamma")].concat()]));
        assert!(signature_admits(&[], &signature_tests(&[keys(b"gamma")])));
    }

    #[test]
    fn a_group_asks_for_a_spread_of_its_grams_and_every_first_hash_first() {
        let tests = signature_tests(&[(0..100).rev().collect(), vec![7, 7]]);
        assert_eq!(tests[0].len(), SIGNATURE_GROUP_GRAMS * SIGNATURE_HASHES);
        assert_eq!(tests[0][..3], [gram_hashes(0)[0], gram_hashes(6)[0], gram_hashes(12)[0]]);
        assert_eq!(tests[0][15], gram_hashes(93)[0]);
        assert_eq!(tests[0][16], gram_hashes(0)[1]);
        assert_eq!(tests[1], gram_hashes(7));
    }
}
