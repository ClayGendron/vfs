//! Signed feature hashing of lexical tokens and their bigrams using BLAKE2b-64.
//!
//! Matches `vfs.embedding.hashing.hash_embedding` bit-for-bit: each token and
//! each adjacent `"left right"` bigram hashes via unkeyed RFC 7693 BLAKE2b
//! (`digest_size = 8`) into `value % dimension` with sign `+1` when bit 63 is
//! set and `-1` otherwise, then L2-normalises (leaving the zero vector zero).

use rayon::prelude::*;

use crate::lexical::scan_terms;

const IV: [u64; 8] = [
    0x6a09_e667_f3bc_c908,
    0xbb67_ae85_84ca_a73b,
    0x3c6e_f372_fe94_f82b,
    0xa54f_f53a_5f1d_36f1,
    0x510e_527f_ade6_82d1,
    0x9b05_688c_2b3e_6c1f,
    0x1f83_d9ab_fb41_bd6b,
    0x5be0_cd19_137e_2179,
];

const SIGMA: [[usize; 16]; 12] = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
    [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4],
    [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13],
    [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9],
    [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11],
    [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5],
    [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0],
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15],
    [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3],
];

// Parameter block word 0 for unkeyed BLAKE2b with fanout=1, depth=1, digest_size=8.
const BLAKE2B_8_PARAM0: u64 = 0x0101_0008;

// Batches at or above this count fan out across rayon workers.
const PARALLEL_THRESHOLD: usize = 16;

#[inline(always)]
fn g(v: &mut [u64; 16], a: usize, b: usize, c: usize, d: usize, x: u64, y: u64) {
    v[a] = v[a].wrapping_add(v[b]).wrapping_add(x);
    v[d] = (v[d] ^ v[a]).rotate_right(32);
    v[c] = v[c].wrapping_add(v[d]);
    v[b] = (v[b] ^ v[c]).rotate_right(24);
    v[a] = v[a].wrapping_add(v[b]).wrapping_add(y);
    v[d] = (v[d] ^ v[a]).rotate_right(16);
    v[c] = v[c].wrapping_add(v[d]);
    v[b] = (v[b] ^ v[c]).rotate_right(63);
}

#[inline]
fn compress(h: &mut [u64; 8], block: &[u8; 128], counter: u128, last: bool) {
    let mut m = [0u64; 16];
    for (slot, chunk) in m.iter_mut().zip(block.chunks_exact(8)) {
        *slot = u64::from_le_bytes(chunk.try_into().expect("8 bytes"));
    }
    let mut v = [0u64; 16];
    v[..8].copy_from_slice(h);
    v[8..].copy_from_slice(&IV);
    v[12] ^= counter as u64;
    v[13] ^= (counter >> 64) as u64;
    if last {
        v[14] = !v[14];
    }
    for s in &SIGMA {
        g(&mut v, 0, 4, 8, 12, m[s[0]], m[s[1]]);
        g(&mut v, 1, 5, 9, 13, m[s[2]], m[s[3]]);
        g(&mut v, 2, 6, 10, 14, m[s[4]], m[s[5]]);
        g(&mut v, 3, 7, 11, 15, m[s[6]], m[s[7]]);
        g(&mut v, 0, 5, 10, 15, m[s[8]], m[s[9]]);
        g(&mut v, 1, 6, 11, 12, m[s[10]], m[s[11]]);
        g(&mut v, 2, 7, 8, 13, m[s[12]], m[s[13]]);
        g(&mut v, 3, 4, 9, 14, m[s[14]], m[s[15]]);
    }
    for i in 0..8 {
        h[i] ^= v[i] ^ v[i + 8];
    }
}

/// Unkeyed RFC 7693 BLAKE2b (`digest_size = 8`) returned as a little-endian `u64`.
#[inline]
pub(crate) fn blake2b_u64(input: &[u8]) -> u64 {
    let mut h = IV;
    h[0] ^= BLAKE2B_8_PARAM0;
    let mut offset = 0usize;
    while offset + 128 < input.len() {
        let block: &[u8; 128] = input[offset..offset + 128].try_into().expect("128 bytes");
        offset += 128;
        compress(&mut h, block, offset as u128, false);
    }
    let mut tail = [0u8; 128];
    let rem = &input[offset..];
    tail[..rem.len()].copy_from_slice(rem);
    compress(&mut h, &tail, input.len() as u128, true);
    h[0]
}

struct EmbedScratch {
    chars: Vec<char>,
    term: String,
    prev: String,
    bigram: String,
    buckets: Vec<i64>,
}

impl EmbedScratch {
    fn new(dimension: usize) -> Self {
        Self {
            chars: Vec::new(),
            term: String::new(),
            prev: String::new(),
            bigram: String::new(),
            buckets: vec![0i64; dimension],
        }
    }

    fn embed(&mut self, text: &str, dimension: usize) -> Vec<f64> {
        self.buckets.fill(0);
        self.prev.clear();
        let dim = dimension as u64;
        let buckets = &mut self.buckets;
        let prev = &mut self.prev;
        let bigram = &mut self.bigram;
        scan_terms(text, &mut self.chars, &mut self.term, |token| {
            let h = blake2b_u64(token.as_bytes());
            buckets[(h % dim) as usize] += if (h >> 63) != 0 { 1 } else { -1 };
            if !prev.is_empty() {
                bigram.clear();
                bigram.push_str(prev);
                bigram.push(' ');
                bigram.push_str(token);
                let bh = blake2b_u64(bigram.as_bytes());
                buckets[(bh % dim) as usize] += if (bh >> 63) != 0 { 1 } else { -1 };
            }
            prev.clear();
            prev.push_str(token);
        });
        let norm_sq: f64 = buckets.iter().map(|&w| (w as f64) * (w as f64)).sum();
        let norm = norm_sq.sqrt();
        let scale = if norm == 0.0 { 1.0 } else { norm };
        buckets.iter().map(|&w| (w as f64) / scale).collect()
    }
}

/// Signed BLAKE2b feature-hash unit vector over `text`'s tokens and bigrams.
pub fn hash_embedding(text: &str, dimension: usize) -> Result<Vec<f64>, String> {
    if dimension < 1 {
        return Err(format!("dimension must be positive, got {dimension}"));
    }
    let mut scratch = EmbedScratch::new(dimension);
    Ok(scratch.embed(text, dimension))
}

/// Batched :func:`hash_embedding`, parallelized across rayon workers for larger batches.
pub fn hash_embedding_batch(texts: &[&str], dimension: usize) -> Result<Vec<Vec<f64>>, String> {
    if dimension < 1 {
        return Err(format!("dimension must be positive, got {dimension}"));
    }
    if texts.len() < PARALLEL_THRESHOLD {
        let mut scratch = EmbedScratch::new(dimension);
        return Ok(texts.iter().map(|text| scratch.embed(text, dimension)).collect());
    }
    Ok(texts
        .par_iter()
        .map_init(|| EmbedScratch::new(dimension), |scratch, text| scratch.embed(text, dimension))
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blake2b_64_matches_reference_vectors() {
        // Cross-checked against Python hashlib.blake2b(x, digest_size=8).digest().
        assert_eq!(blake2b_u64(b"").to_le_bytes(), [0xe4, 0xa6, 0xa0, 0x57, 0x74, 0x79, 0xb2, 0xb4]);
        assert_eq!(blake2b_u64(b"abc").to_le_bytes(), [0xd8, 0xbb, 0x14, 0xd8, 0x33, 0xd5, 0x95, 0x59]);
        let one = vec![b'a'; 1];
        let under_128 = vec![b'a'; 127];
        let exact_128 = vec![b'a'; 128];
        let over_128 = vec![b'a'; 129];
        assert_eq!(blake2b_u64(&one).to_le_bytes(), [0x40, 0xf8, 0x9e, 0x39, 0x5b, 0x66, 0x42, 0x2f]);
        assert_eq!(blake2b_u64(&under_128).to_le_bytes(), [0x03, 0xd6, 0xa9, 0xbe, 0x11, 0xf3, 0xf1, 0x8a]);
        assert_eq!(blake2b_u64(&exact_128).to_le_bytes(), [0xf0, 0x66, 0x43, 0xfe, 0x9c, 0x7e, 0x18, 0xda]);
        assert_eq!(blake2b_u64(&over_128).to_le_bytes(), [0xe4, 0x62, 0x53, 0x5b, 0xb0, 0xc5, 0xa2, 0x99]);
    }

    #[test]
    fn empty_text_and_invalid_dimension() {
        assert_eq!(hash_embedding("", 8).unwrap(), vec![0.0; 8]);
        assert!(hash_embedding("x", 0).is_err());
        assert!(hash_embedding_batch(&["x"], 0).is_err());
    }

    #[test]
    fn batch_matches_single_across_parallel_threshold() {
        let samples: Vec<&str> = (0..32)
            .map(|i| if i % 3 == 0 { "" } else if i % 2 == 0 { "flush_cache ReadWriteLock" } else { "alpha beta gamma" })
            .collect();
        let batch = hash_embedding_batch(&samples, 64).unwrap();
        for (text, vec) in samples.iter().zip(&batch) {
            assert_eq!(vec, &hash_embedding(text, 64).unwrap());
        }
    }
}
