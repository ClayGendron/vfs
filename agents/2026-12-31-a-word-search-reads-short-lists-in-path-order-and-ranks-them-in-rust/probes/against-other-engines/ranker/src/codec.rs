//! One codec for every list of numbers: `l` low bits packed side by side, and the high parts in unary.
//! A list of `n` ascending numbers below `u` takes about 2 + log2(u/n) bits a number, and its size follows from n and u.

pub fn low_bits(n: usize, u: u32) -> u32 {
    let q = if n == 0 { 0 } else { u / n as u32 };
    if q < 2 { 0 } else { 31 - q.leading_zeros() }
}
pub fn ef_len(n: usize, u: u32) -> usize {
    if n == 0 { return 0; }
    let l = low_bits(n, u);
    (n * l as usize + 7) / 8 + (n + ((u - 1) >> l) as usize + 1 + 7) / 8
}
pub fn ef_put(out: &mut Vec<u8>, xs: &[u32], u: u32) {
    if xs.is_empty() { return; }
    let (n, l, at) = (xs.len(), low_bits(xs.len(), u), out.len());
    let lows = (n * l as usize + 7) / 8;
    out.resize(at + ef_len(n, u), 0);
    let o = &mut out[at..];
    for (i, &x) in xs.iter().enumerate() {
        debug_assert!(x < u);
        put_bits(o, i * l as usize, x & ((1u32 << l) - 1), l);
        let b = (x >> l) as usize + i;
        o[lows + b / 8] |= 1 << (b % 8);
    }
}
pub fn put_bits(o: &mut [u8], bit: usize, v: u32, w: u32) {
    let mut v = (v as u64) << (bit % 8);
    let mut at = bit / 8;
    let end = (bit + w as usize + 7) / 8;
    while at < end { o[at] |= v as u8; v >>= 8; at += 1; }
}
/// Eight bytes at `at`, with zeros past the end.
#[inline(always)]
pub fn word(b: &[u8], at: usize) -> u64 {
    if at + 8 <= b.len() { return unsafe { (b.as_ptr().add(at) as *const u64).read_unaligned() }.to_le(); }
    let mut t = [0u8; 8];
    if at < b.len() { let m = b.len() - at; t[..m].copy_from_slice(&b[at..]); }
    u64::from_le_bytes(t)
}
#[inline(always)]
pub fn get_bits(b: &[u8], bit: usize, w: u32) -> u32 {
    ((word(b, bit >> 3) >> (bit & 7)) & ((1u64 << w) - 1)) as u32
}
/// Every number of the list, in order, with its place.
#[inline(always)]
pub fn ef_each(b: &[u8], n: usize, u: u32, f: impl FnMut(usize, u32)) {
    if n == 0 { return; }
    let len = ef_len(n, u);
    assert!(b.len() >= len, "a list ends early");
    if b.len() >= len + 8 { return unsafe { ef_run(b.as_ptr(), n, u, f) }; }
    // The loop reads eight bytes at a time, so a list at the very end is read from a copy with room behind it.
    if len <= 504 { let mut t = [0u8; 512]; t[..len].copy_from_slice(&b[..len]); unsafe { ef_run(t.as_ptr(), n, u, f) } } else { let mut t = b[..len].to_vec(); t.resize(len + 8, 0); unsafe { ef_run(t.as_ptr(), n, u, f) } }
}
#[inline(always)]
unsafe fn ef_run(p: *const u8, n: usize, u: u32, mut f: impl FnMut(usize, u32)) {
    let l = low_bits(n, u); let mask = (1u64 << l) - 1; let bits = n + ((u - 1) >> l) as usize + 1;
    let high = p.add((n * l as usize + 7) / 8); let (mut i, mut at, mut low) = (0usize, 0usize, 0usize);
    while at < bits {
        let mut x = (high.add(at / 8) as *const u64).read_unaligned().to_le();
        if bits - at < 64 { x &= (1u64 << (bits - at)) - 1; }
        while x != 0 {
            let h = (at + x.trailing_zeros() as usize - i) as u32;
            f(i, (h << l) | (((p.add(low >> 3) as *const u64).read_unaligned().to_le() >> (low & 7)) & mask) as u32);
            i += 1; low += l as usize; x &= x - 1;
        }
        at += 64;
    }
}
/// Where `x` stands in the list, if it is there.
pub fn ef_find(b: &[u8], n: usize, u: u32, x: u32) -> Option<usize> { if fast() { unsafe { ef_find_fast(b, n, u, x) } } else { ef_seek(b, n, u, x) } }
/// Whether this processor has the instructions the wide loops are compiled for. Without them the same code runs, only slower.
#[cfg(target_arch = "x86_64")]
pub fn fast() -> bool { std::is_x86_feature_detected!("avx2") && std::is_x86_feature_detected!("bmi2") && std::is_x86_feature_detected!("bmi1") && std::is_x86_feature_detected!("lzcnt") && std::is_x86_feature_detected!("popcnt") }
#[cfg(not(target_arch = "x86_64"))]
pub fn fast() -> bool { false }
#[cfg_attr(target_arch = "x86_64", target_feature(enable = "bmi1,bmi2,lzcnt,popcnt"))]
unsafe fn ef_find_fast(b: &[u8], n: usize, u: u32, x: u32) -> Option<usize> { ef_seek(b, n, u, x) }
#[inline(always)]
fn ef_seek(b: &[u8], n: usize, u: u32, x: u32) -> Option<usize> {
    if n == 0 || x >= u { return None; }
    let l = low_bits(n, u);
    let high = &b[(n * l as usize + 7) / 8..ef_len(n, u)];
    let (h, low) = ((x >> l) as usize, x & ((1u32 << l) - 1));
    // The numbers with high part h stand between the h-th and the next zero bit.
    let (mut zeros, mut at) = (0usize, 0usize);
    let mut bit = 0usize;
    if h > 0 {
        loop {
            if at * 8 >= high.len() { return None; }
            let w = !word(high, at * 8);
            let c = w.count_ones() as usize;
            if zeros + c >= h {
                let mut w = w;
                for _ in 0..h - zeros - 1 { w &= w - 1; }
                bit = at * 64 + w.trailing_zeros() as usize + 1;
                break;
            }
            zeros += c; at += 1;
        }
    }
    let mut i = bit - h;
    while i < n && bit < high.len() * 8 && high[bit / 8] >> (bit % 8) & 1 == 1 {
        let v = get_bits(b, i * l as usize, l);
        if v == low { return Some(i); }
        if v > low { return None; }
        i += 1; bit += 1;
    }
    None
}
pub fn put_var(out: &mut Vec<u8>, mut v: u32) { while v >= 128 { out.push(v as u8 | 128); v >>= 7; } out.push(v as u8); }
#[inline(always)]
pub fn get_var(b: &[u8], at: &mut usize) -> u32 {
    let (mut v, mut s) = (0u32, 0);
    loop { let x = b[*at]; *at += 1; v |= ((x & 127) as u32) << s; if x < 128 { return v; } s += 7; }
}
pub fn u16_at(b: &[u8], at: usize) -> u16 { u16::from_le_bytes([b[at], b[at + 1]]) }
pub fn u32_at(b: &[u8], at: usize) -> u32 { u32::from_le_bytes(b[at..at + 4].try_into().unwrap()) }
pub fn u64_at(b: &[u8], at: usize) -> u64 { u64::from_le_bytes(b[at..at + 8].try_into().unwrap()) }
pub fn f64_at(b: &[u8], at: usize) -> f64 { f64::from_le_bytes(b[at..at + 8].try_into().unwrap()) }

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn lists_come_back() {
        let mut s = 7u64;
        for case in 0..3000 {
            let u = 1 + (case * 37 % 5000) as u32 * if case % 7 == 0 { 1000 } else { 1 };
            let mut xs: Vec<u32> = (0..case % 300).map(|_| { s = s.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407); (s >> 33) as u32 % u }).collect();
            xs.sort(); xs.dedup();
            let mut o = Vec::new(); ef_put(&mut o, &xs, u); assert_eq!(o.len(), ef_len(xs.len(), u));
            let mut back = Vec::new(); ef_each(&o, xs.len(), u, |_, x| back.push(x)); assert_eq!(xs, back);
            for x in 0..u.min(700) { assert_eq!(ef_find(&o, xs.len(), u, x), xs.iter().position(|&y| y == x)); }
        }
    }
}
