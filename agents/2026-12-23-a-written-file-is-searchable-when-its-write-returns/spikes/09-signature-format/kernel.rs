//! The spike's stand-in for the signature kernel vfs-core would hold. Built by signature.py with rustc; called by ctypes.
//! Not vfs code and not linked by it. `signature.py` holds the readable twin the two are asserted equal against.

use std::cell::RefCell;
use std::slice::from_raw_parts;

const MULTIPLIER: u64 = 0x9E37_79B9_7F4A_7C15;

thread_local! {
    static SEEN: RefCell<(Vec<u64>, Vec<u32>)> = RefCell::new((vec![0; 1 << 18], Vec::new()));
}

fn pair(gram: u32) -> (u32, u32) {
    let x = u64::from(gram).wrapping_mul(MULTIPLIER);
    ((x >> 32) as u32, x as u32 | 1)
}

fn place(h: u32, bits: u32) -> usize {
    ((u64::from(h) * u64::from(bits)) >> 32) as usize
}

/// The size in bits for `n` distinct grams: `tenths / 10` bits a gram up to 64 bits, or to a power of two, then clamped.
fn size(n: usize, tenths: u32, floor: u32, cap: u32, power: bool) -> u32 {
    let want = (n as u64 * u64::from(tenths)).div_ceil(10) as u32;
    let up = if power { want.max(1).next_power_of_two() } else { want.div_ceil(64) * 64 };
    up.clamp(floor, cap)
}

/// Writes the signature of one folded body into `out`, which holds `cap / 8` bytes, and returns its length in bytes.
///
/// # Safety
/// `body` covers `len` bytes and `out` covers `cap / 8`.
#[no_mangle]
pub unsafe extern "C" fn sig_build(
    body: *const u8, len: usize, tenths: u32, k: u32, floor: u32, cap: u32, power: u32, out: *mut u8,
) -> usize {
    let body = from_raw_parts(body, len);
    SEEN.with(|held| {
        let (seen, grams) = &mut *held.borrow_mut();
        grams.clear();
        for w in body.windows(3) {
            let g = u32::from(w[0]) << 16 | u32::from(w[1]) << 8 | u32::from(w[2]);
            if seen[(g >> 6) as usize] >> (g & 63) & 1 == 0 {
                seen[(g >> 6) as usize] |= 1 << (g & 63);
                grams.push(g);
            }
        }
        let bits = size(grams.len(), tenths, floor, cap, power != 0);
        let out = std::slice::from_raw_parts_mut(out, bits as usize / 8);
        out.fill(0);
        for g in grams.iter() {
            seen[(g >> 6) as usize] = 0;
            let (mut h, step) = pair(*g);
            for _ in 0..k {
                let at = place(h, bits);
                out[at >> 3] |= 1 << (at & 7);
                h = h.wrapping_add(step);
            }
        }
        out.len()
    })
}

/// Whether one signature admits a plan. `hashes` holds the hashes of every group end to end, `ends` where each group ends.
fn admits(bits: &[u8], hashes: &[u32], ends: &[u32]) -> bool {
    let (size, mut from) = (bits.len() as u32 * 8, 0);
    ends.iter().any(|end| {
        let group = &hashes[from..*end as usize];
        from = *end as usize;
        group.iter().all(|h| {
            let at = place(*h, size);
            bits[at >> 3] >> (at & 7) & 1 == 1
        })
    })
}

/// # Safety
/// Every pointer covers the length beside it.
#[no_mangle]
pub unsafe extern "C" fn sig_admits(bits: *const u8, len: usize, hashes: *const u32, count: usize, ends: *const u32, groups: usize) -> u32 {
    u32::from(admits(from_raw_parts(bits, len), from_raw_parts(hashes, count), from_raw_parts(ends, groups)))
}

/// Tests `rows` signatures held end to end, row `i` ending at `row_ends[i]`; writes one byte a row.
///
/// # Safety
/// Every pointer covers the length beside it, and `out` covers `rows`.
#[no_mangle]
pub unsafe extern "C" fn sig_scan(
    data: *const u8, row_ends: *const u64, rows: usize, hashes: *const u32, count: usize, ends: *const u32, groups: usize, out: *mut u8,
) {
    let row_ends = from_raw_parts(row_ends, rows);
    let data = from_raw_parts(data, row_ends.last().map_or(0, |e| *e as usize));
    let (hashes, ends) = (from_raw_parts(hashes, count), from_raw_parts(ends, groups));
    let out = std::slice::from_raw_parts_mut(out, rows);
    let mut from = 0;
    for (at, end) in row_ends.iter().enumerate() {
        out[at] = u8::from(admits(&data[from..*end as usize], hashes, ends));
        from = *end as usize;
    }
}
