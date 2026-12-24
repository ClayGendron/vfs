//! The candidate filters over real files and real grep plans: bytes stored and false candidates, against the exact floor.
//!
//! A third argument picks another run: `sizes`, `hashes`, `widths` or `cpu`.
//!
//!     rustc --edition 2021 -O -C target-cpu=native -o $SCRATCH/formats formats.rs && $SCRATCH/formats $SCRATCH tier > results/formats.jsonl
//!
//! Reads what data.py wrote. One JSON line a format. Asserts for every format, pattern and file that a file the real
//! matcher found is a candidate, so a filter that ever loses a match stops the run. Filters are written from their
//! published descriptions: Bloom, blocked Bloom, xor, 3-wise binary fuse, and a sorted hash set coded Golomb-Rice.

use std::collections::{BTreeMap, HashMap};
use std::fmt::Write as _;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::time::Instant;

const TIERS: [usize; 5] = [100, 1_000, 2_500, 10_000, 25_000];

// --- hashes -----------------------------------------------------------------------------------------------------------

fn mix(mut x: u64) -> u64 {
    x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^ (x >> 31)
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Hash {
    /// One 32-bit multiply; hash i adds i times a second odd multiply of the key.
    Fib,
    /// One 64-bit multiply split into two 32-bit halves, then double hashing.
    Fib64,
    /// A full 64-bit finalizer split into two halves, then double hashing.
    Mix,
    /// k independent finalizers: the ideal random hash the others are held against.
    Ideal,
    /// The same under another seed, to show how far two ideal hashes stand apart by luck alone.
    Seeded(u32),
}

impl Hash {
    fn at(self, gram: u32, i: u32) -> u32 {
        match self {
            Hash::Fib => gram.wrapping_mul(0x9E37_79B1).wrapping_add(i.wrapping_mul(gram.wrapping_mul(0x85EB_CA77) | 1)),
            Hash::Fib64 => {
                let x = u64::from(gram).wrapping_mul(0x9E37_79B9_7F4A_7C15);
                ((x >> 32) as u32).wrapping_add(i.wrapping_mul(x as u32 | 1))
            }
            Hash::Mix => {
                let x = mix(u64::from(gram) + 0x9E37_79B9_7F4A_7C15);
                ((x >> 32) as u32).wrapping_add(i.wrapping_mul(x as u32 | 1))
            }
            Hash::Ideal => (mix(u64::from(gram) ^ mix(u64::from(i) + 77)) >> 32) as u32,
            Hash::Seeded(s) => (mix(u64::from(gram) ^ mix(u64::from(i) + 1_000 * u64::from(s) + 5_000)) >> 32) as u32,
        }
    }
}

/// A 32-bit hash onto `0..m` by its high bits; for a power of two these are the top bits themselves.
fn reduce(h: u32, m: u32) -> u32 {
    ((u64::from(h) * u64::from(m)) >> 32) as u32
}

// --- formats ----------------------------------------------------------------------------------------------------------

#[derive(Clone, Copy, Debug)]
enum Size {
    Fixed(u32),
    /// The smallest power of two at or above `tenths / 10` bits a gram, within the floor and the cap.
    Pow2 { tenths: u32, floor: u32, cap: u32 },
    /// `tenths / 10` bits a gram, rounded up to `step` bits.
    Fine { tenths: u32, floor: u32, cap: u32, step: u32 },
}

impl Size {
    fn bits(self, n: usize) -> u32 {
        match self {
            Size::Fixed(m) => m,
            Size::Pow2 { tenths, floor, cap } => {
                ((n as u32 * tenths).div_ceil(10)).max(1).next_power_of_two().clamp(floor, cap)
            }
            Size::Fine { tenths, floor, cap, step } => {
                (n as u32 * tenths).div_ceil(10).div_ceil(step).max(1).saturating_mul(step).clamp(floor, cap)
            }
        }
    }
    fn name(self) -> String {
        match self {
            Size::Fixed(m) => format!("fixed-{m}"),
            Size::Pow2 { tenths, floor, cap } => format!("pow2-{}-{floor}-{cap}", f64::from(tenths) / 10.0),
            Size::Fine { tenths, floor, cap, step } => {
                format!("fine{step}-{}-{floor}-{cap}", f64::from(tenths) / 10.0)
            }
        }
    }
}

#[derive(Clone, Copy, Debug)]
enum Format {
    Exact,
    Bloom { k: u32, size: Size, hash: Hash },
    /// Bloom with k chosen a row, 1 to 3, from the bits a gram the cap left it.
    Adaptive { size: Size },
    Blocked { k: u32, size: Size, block: u32 },
    Peeled { fuse: bool, width: u32 },
    Golomb { p: u32 },
}

const NO_CAP: u32 = 1 << 26;

impl Format {
    fn name(self) -> String {
        match self {
            Format::Exact => "exact-forward".into(),
            Format::Bloom { k, size, hash } => format!("bloom-k{k}-{}-{hash:?}", size.name()).to_lowercase(),
            Format::Adaptive { size } => format!("adaptive-{}", size.name()),
            Format::Blocked { k, size, block } => format!("blocked{block}-k{k}-{}", size.name()),
            Format::Peeled { fuse, width } => format!("{}-{width}bit", if fuse { "fuse" } else { "xor" }),
            Format::Golomb { p } => format!("golomb-{p}bit"),
        }
    }
}

struct Built {
    bytes: Vec<u8>,
    m: u32,
    seed: u64,
    seg: u32,
    segs: u32,
    /// Bits stored, where `bytes` is not the stored form.
    stored: usize,
}

fn varint(mut v: u32) -> usize {
    let mut n = 1;
    while v >= 128 {
        v >>= 7;
        n += 1;
    }
    n
}

fn spots(fuse: bool, b: &Built, h: u64) -> [u32; 3] {
    let (a, c, d) = (h as u32, (h >> 21) as u32, (h >> 42) as u32);
    if fuse {
        // A window of three neighbouring segments, one spot in each.
        let first = reduce((h >> 32) as u32, b.segs);
        let mask = b.seg - 1;
        [first * b.seg + (a & mask), (first + 1) * b.seg + (c & mask), (first + 2) * b.seg + (d & mask)]
    } else {
        [reduce(a, b.seg), b.seg + reduce(h.rotate_left(21) as u32, b.seg), 2 * b.seg + reduce(h.rotate_left(42) as u32, b.seg)]
    }
}

fn print_of(h: u64, width: u32) -> u16 {
    ((mix(h ^ 0x5bd1_e995) >> 11) & ((1u64 << width) - 1)) as u16
}

fn peel(fuse: bool, width: u32, grams: &[u32]) -> Built {
    let n = grams.len().max(1) as f64;
    let mut b = Built { bytes: vec![], m: 0, seed: 0, seg: 0, segs: 0, stored: 0 };
    if fuse {
        b.seg = 1 << ((n.ln() / 3.33f64.ln() + 2.25).floor().max(2.0) as u32).min(18);
        let factor = if n <= 1.0 { 0.0 } else { (0.875 + 0.25 * 1e6f64.ln() / n.ln()).max(1.125) };
        b.segs = ((n * factor / f64::from(b.seg)).ceil() as u32).saturating_sub(2).max(1);
        b.m = (b.segs + 2) * b.seg;
    } else {
        b.seg = ((1.23 * n + 32.0) / 3.0).ceil() as u32;
        b.m = 3 * b.seg;
    }
    loop {
        let hashed: Vec<u64> = grams.iter().map(|g| mix(u64::from(*g) ^ mix(b.seed + 1))).collect();
        let mut count = vec![0u32; b.m as usize];
        let mut folded = vec![0u32; b.m as usize];
        for (i, h) in hashed.iter().enumerate() {
            for s in spots(fuse, &b, *h) {
                count[s as usize] += 1;
                folded[s as usize] ^= i as u32;
            }
        }
        let mut ready: Vec<u32> = (0..b.m).filter(|s| count[*s as usize] == 1).collect();
        let mut order = Vec::with_capacity(grams.len());
        while let Some(s) = ready.pop() {
            if count[s as usize] != 1 {
                continue;
            }
            let i = folded[s as usize];
            order.push((i, s));
            for t in spots(fuse, &b, hashed[i as usize]) {
                count[t as usize] -= 1;
                folded[t as usize] ^= i;
                if count[t as usize] == 1 {
                    ready.push(t);
                }
            }
        }
        if order.len() < grams.len() {
            b.seed += 1;
            assert!(b.seed < 200, "no peeling order in 200 seeds");
            continue;
        }
        let mut table = vec![0u16; b.m as usize];
        for (i, s) in order.into_iter().rev() {
            let h = hashed[i as usize];
            table[s as usize] = 0;
            let others = spots(fuse, &b, h).iter().fold(0, |x, t| x ^ table[*t as usize]);
            table[s as usize] = print_of(h, width) ^ others;
        }
        b.bytes = table.iter().flat_map(|v| v.to_le_bytes()).collect();
        b.stored = (b.m * width) as usize + 24;
        return b;
    }
}

/// ln 2 times the bits a gram, held to 1..=3.
fn best_k(m: u32, n: usize) -> u32 {
    ((0.693 * f64::from(m) / n.max(1) as f64).round() as u32).clamp(1, 3)
}

impl Format {
    fn build(self, grams: &[u32]) -> Built {
        let mut b = Built { bytes: vec![], m: 0, seed: 0, seg: 0, segs: 0, stored: 0 };
        match self {
            Format::Adaptive { size } => {
                let k = best_k(size.bits(grams.len()), grams.len());
                let mut held = Format::Bloom { k, size, hash: Hash::Fib64 }.build(grams);
                held.seg = k;
                held.stored += 8;
                return held;
            }
            Format::Exact => {
                let mut last = 0;
                for g in grams {
                    b.stored += 8 * varint(g - last);
                    last = *g;
                }
            }
            Format::Bloom { k, size, hash } => {
                b.m = size.bits(grams.len());
                b.bytes = vec![0; (b.m / 8) as usize];
                for g in grams {
                    for i in 0..k {
                        let at = reduce(hash.at(*g, i), b.m);
                        b.bytes[(at >> 3) as usize] |= 1 << (at & 7);
                    }
                }
                b.stored = b.m as usize;
            }
            Format::Blocked { k, size, block } => {
                b.m = size.bits(grams.len()).max(block).div_ceil(block) * block;
                b.bytes = vec![0; (b.m / 8) as usize];
                for g in grams {
                    for at in block_spots(*g, k, b.m, block) {
                        b.bytes[(at >> 3) as usize] |= 1 << (at & 7);
                    }
                }
                b.stored = b.m as usize;
            }
            Format::Peeled { fuse, width } => return peel(fuse, width, grams),
            Format::Golomb { p } => {
                b.m = (grams.len() as u32) << p;
                let mut held: Vec<u32> = grams.iter().map(|g| reduce(Hash::Mix.at(*g, 0), b.m)).collect();
                held.sort_unstable();
                held.dedup();
                let mut last = 0;
                for h in &held {
                    b.stored += ((h - last) >> p) as usize + 1 + p as usize;
                    last = *h;
                }
                b.stored += 16;
                b.bytes = held.iter().flat_map(|v| v.to_le_bytes()).collect();
            }
        }
        b
    }

    fn holds(self, b: &Built, g: u32) -> bool {
        match self {
            Format::Exact => unreachable!(),
            Format::Adaptive { size } => Format::Bloom { k: b.seg, size, hash: Hash::Fib64 }.holds(b, g),
            Format::Bloom { k, hash, .. } => (0..k).all(|i| {
                let at = reduce(hash.at(g, i), b.m);
                b.bytes[(at >> 3) as usize] >> (at & 7) & 1 == 1
            }),
            Format::Blocked { k, block, .. } => {
                block_spots(g, k, b.m, block).all(|at| b.bytes[(at >> 3) as usize] >> (at & 7) & 1 == 1)
            }
            Format::Peeled { fuse, width } => {
                let h = mix(u64::from(g) ^ mix(b.seed + 1));
                let read = |t: u32| u16::from_le_bytes([b.bytes[t as usize * 2], b.bytes[t as usize * 2 + 1]]);
                spots(fuse, b, h).iter().fold(0, |x, t| x ^ read(*t)) == print_of(h, width)
            }
            Format::Golomb { .. } => {
                let (want, n) = (reduce(Hash::Mix.at(g, 0), b.m), b.bytes.len() / 4);
                let read = |i: usize| u32::from_le_bytes(b.bytes[i * 4..i * 4 + 4].try_into().unwrap());
                let (mut lo, mut hi) = (0, n);
                while lo < hi {
                    let mid = (lo + hi) / 2;
                    if read(mid) < want { lo = mid + 1 } else { hi = mid }
                }
                lo < n && read(lo) == want
            }
        }
    }

    /// The published chance that one absent gram passes, for a file of `n` grams.
    fn theory(self, n: f64, b: &Built) -> f64 {
        match self {
            Format::Exact => 0.0,
            Format::Adaptive { size } => Format::Bloom { k: b.seg, size, hash: Hash::Fib64 }.theory(n, b),
            Format::Bloom { k, .. } | Format::Blocked { k, .. } => {
                (1.0 - (f64::from(k) * n * (-1.0 / f64::from(b.m)).ln_1p()).exp()).powi(k as i32)
            }
            Format::Peeled { width, .. } => 0.5f64.powi(width as i32),
            Format::Golomb { p } => 0.5f64.powi(p as i32),
        }
    }
}

fn block_spots(g: u32, k: u32, m: u32, block: u32) -> impl Iterator<Item = u32> {
    let x = mix(u64::from(g) + 0x9E37_79B9_7F4A_7C15);
    let base = reduce((x >> 32) as u32, m / block) * block;
    let bits = block.trailing_zeros();
    (0..k).map(move |i| base + ((x >> (i * bits)) as u32 & (block - 1)))
}

// --- data -------------------------------------------------------------------------------------------------------------

struct File {
    grams: Vec<u32>,
    stored: u64,
    prose: bool,
}

fn files(dir: &str, name: &str) -> Vec<File> {
    let all = std::fs::read(format!("{dir}/{name}.bin")).unwrap();
    let facts = std::fs::read_to_string(format!("{dir}/{name}.txt")).unwrap();
    let mut seen = vec![0u64; 1 << 18];
    let (mut at, mut out) = (0, vec![]);
    for line in facts.lines() {
        let f: Vec<usize> = line.split(' ').map(|v| v.parse().unwrap()).collect();
        let body = &all[at..at + f[0]];
        at += f[0];
        let mut grams = vec![];
        for w in body.windows(3) {
            let g = u32::from(w[0]) << 16 | u32::from(w[1]) << 8 | u32::from(w[2]);
            if seen[(g >> 6) as usize] >> (g & 63) & 1 == 0 {
                seen[(g >> 6) as usize] |= 1 << (g & 63);
                grams.push(g);
            }
        }
        for g in &grams {
            seen[(g >> 6) as usize] = 0;
        }
        grams.sort_unstable();
        out.push(File { grams, stored: f[1] as u64, prose: f[2] == 1 });
    }
    out
}

fn catalogue() -> Vec<Format> {
    use Format::*;
    use Hash::*;
    let mut out = vec![Exact];
    for m in [2048, 4096, 8192, 16384] {
        for k in 1..=4 {
            out.push(Bloom { k, size: Size::Fixed(m), hash: Mix });
        }
    }
    for tenths in [25, 40, 60, 80, 100, 120, 160] {
        for k in 1..=5 {
            out.push(Bloom { k, size: Size::Fine { tenths, floor: 64, cap: NO_CAP, step: 64 }, hash: Mix });
        }
    }
    for tenths in [15, 20, 25, 30, 40, 50, 60, 80] {
        for k in 1..=4 {
            out.push(Bloom { k, size: Size::Pow2 { tenths, floor: 512, cap: NO_CAP }, hash: Mix });
        }
    }
    for cap in [4096, 8192, 16384, 32768] {
        for (tenths, k) in [(25, 1), (40, 2), (60, 3), (80, 3)] {
            out.push(Bloom { k, size: Size::Fine { tenths, floor: 512, cap, step: 64 }, hash: Mix });
        }
    }
    for hash in [Fib, Fib64, Ideal] {
        for (k, tenths) in [(1, 25), (1, 40), (2, 40), (2, 60), (3, 60), (3, 80), (4, 80), (4, 100)] {
            out.push(Bloom { k, size: Size::Fine { tenths, floor: 64, cap: NO_CAP, step: 64 }, hash });
        }
        out.push(Bloom { k: 1, size: Size::Pow2 { tenths: 25, floor: 512, cap: NO_CAP }, hash });
    }
    for block in [64, 512] {
        for (k, tenths) in [(2, 40), (2, 60), (3, 60), (3, 80), (4, 100)] {
            out.push(Blocked { k, size: Size::Fine { tenths, floor: 64, cap: NO_CAP, step: 64 }, block });
        }
    }
    for width in [4, 8, 16] {
        out.push(Peeled { fuse: false, width });
        out.push(Peeled { fuse: true, width });
    }
    for p in [2, 3, 4, 6, 8] {
        out.push(Golomb { p });
    }
    out
}

/// Floors, caps and sizes about the chosen ratio, for the size rule and for the files the index gate refuses.
fn sizes() -> Vec<Format> {
    let hash = Hash::Fib64;
    let mut out = vec![];
    for floor in [64, 128, 256, 512, 1024, 2048] {
        out.push(Format::Bloom { k: 3, size: Size::Fine { tenths: 60, floor, cap: NO_CAP, step: 64 }, hash });
    }
    for step in [8, 64, 256, 512, 1024] {
        out.push(Format::Bloom { k: 3, size: Size::Fine { tenths: 60, floor: 512, cap: NO_CAP, step }, hash });
    }
    for cap in [16_384, 24_576, 32_768, 40_960, 49_152, 57_344, 65_536, 131_072, 262_144, NO_CAP] {
        for tenths in [40, 50, 60, 80] {
            out.push(Format::Bloom { k: 3, size: Size::Fine { tenths, floor: 512, cap, step: 64 }, hash });
        }
        out.push(Format::Bloom { k: 2, size: Size::Fine { tenths: 60, floor: 512, cap, step: 64 }, hash });
        out.push(Format::Bloom { k: 1, size: Size::Fine { tenths: 60, floor: 512, cap, step: 64 }, hash });
        out.push(Format::Adaptive { size: Size::Fine { tenths: 60, floor: 512, cap, step: 64 } });
    }
    for (tenths, k) in [(45, 3), (50, 2), (50, 4), (55, 3), (65, 3), (70, 3), (70, 4)] {
        out.push(Format::Bloom { k, size: Size::Fine { tenths, floor: 512, cap: NO_CAP, step: 64 }, hash });
    }
    out
}

/// Each hash over 20,000 grams drawn from the corpus as often as files hold them: the share of absent ones that pass.
fn hashes(held: &[File]) {
    let part = &held[..5_000];
    let all: Vec<u32> = held[5_000..].iter().flat_map(|f| f.grams.iter().copied()).collect();
    let mut drawn: Vec<u32> = (0..20_000u64).map(|i| all[(mix(i + 9) % all.len() as u64) as usize]).collect();
    drawn.sort_unstable();
    drawn.dedup();
    let mut list = vec![Hash::Fib, Hash::Fib64, Hash::Mix, Hash::Ideal];
    list.extend((0..12).map(Hash::Seeded));
    for (k, tenths) in [(1, 25), (1, 60), (2, 60), (3, 60), (3, 80)] {
        for hash in &list {
            let format = Format::Bloom { k, size: Size::Fine { tenths, floor: 512, cap: NO_CAP, step: 64 }, hash: *hash };
            let (mut absent, mut passed, mut hoped, mut set, mut ideal) = (0u64, 0u64, 0.0, 0u64, 0.0);
            for file in part {
                let b = format.build(&file.grams);
                let f = format.theory(file.grams.len() as f64, &b);
                set += b.bytes.iter().map(|v| u64::from(v.count_ones())).sum::<u64>();
                ideal += f64::from(b.m) * f.powf(1.0 / f64::from(k));
                let mut at = 0;
                for g in &drawn {
                    while at < file.grams.len() && file.grams[at] < *g { at += 1 }
                    if at < file.grams.len() && file.grams[at] == *g { continue }
                    absent += 1;
                    hoped += f;
                    passed += u64::from(format.holds(&b, *g));
                }
            }
            println!("{{\"hash\":\"{hash:?}\",\"k\":{k},\"bits_a_gram\":{},\"absent\":{absent},\"measured\":{:.5},\"theory\":{:.5},\"bits_set_over_ideal\":{:.5}}}",
                f64::from(tenths) / 10.0, passed as f64 / absent as f64, hoped / absent as f64, set as f64 / ideal);
        }
    }
}

// --- the run ----------------------------------------------------------------------------------------------------------

/// Sums over the files of one tier for one pattern.
#[derive(Clone, Copy, Default)]
struct Cell {
    candidates: u64,
    falses: u64,
    false_bytes: u64,
    /// False candidates expected of an ideal hash given how many grams each file really lacks.
    given: f64,
    /// The same if every gram of a group were absent and independent.
    naive: f64,
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (dir, name) = (&args[1], &args[2]);
    let held = files(dir, name);
    let plans: Vec<Vec<Vec<u32>>> = std::fs::read_to_string(format!("{dir}/plans.txt")).unwrap().lines()
        .map(|l| l.split(';').map(|g| g.split(',').map(|v| v.parse().unwrap()).collect()).collect()).collect();
    let truth = if name == "tier" { std::fs::read(format!("{dir}/truth.bin")).unwrap() } else { vec![0; plans.len() * held.len()] };
    let ids: BTreeMap<u32, usize> = plans.iter().flatten().flatten().map(|g| (*g, 0)).collect::<BTreeMap<_, _>>()
        .into_keys().enumerate().map(|(i, g)| (g, i)).collect();
    let asked: Vec<u32> = ids.keys().copied().collect();
    let groups: Vec<Vec<Vec<usize>>> = plans.iter().map(|p| p.iter().map(|g| g.iter().map(|v| ids[v]).collect()).collect()).collect();
    let present: Vec<Vec<bool>> = held.iter().map(|f| asked.iter().map(|g| f.grams.binary_search(g).is_ok()).collect()).collect();
    if args.get(3).map(String::as_str) == Some("widths") {
        return widths(&held, &plans, &groups, &asked, &present);
    }
    if args.get(3).map(String::as_str) == Some("cpu") {
        return cpu(dir, name, &held, &plans);
    }
    if args.get(3).map(String::as_str) == Some("hashes") {
        return hashes(&held);
    }
    let tiers: Vec<usize> = if name == "tier" { TIERS.to_vec() } else { vec![held.len()] };
    let list = if args.get(3).map(String::as_str) == Some("sizes") { sizes() } else { catalogue() };
    let (next, compared) = (AtomicUsize::new(0), AtomicU64::new(0));
    std::thread::scope(|s| {
        for _ in 0..3 {
            s.spawn(|| loop {
                let at = next.fetch_add(1, Ordering::Relaxed);
                let Some(format) = list.get(at) else { return };
                println!("{}", evaluate(*format, &held, &groups, &asked, &present, &truth, &tiers, &compared));
            });
        }
    });
    eprintln!("{} (format, pattern, file) comparisons against the matcher's truth, none lost", compared.load(Ordering::Relaxed));
}

#[allow(clippy::too_many_arguments)]
fn evaluate(
    format: Format, held: &[File], groups: &[Vec<Vec<usize>>], asked: &[u32], present: &[Vec<bool>], truth: &[u8],
    tiers: &[usize], compared: &AtomicU64,
) -> String {
    let mut cells = vec![vec![Cell::default(); tiers.len()]; groups.len()];
    let mut stored = vec![[0u64; 2]; tiers.len()];
    let (mut absent, mut passed, mut hoped, mut set, mut ideal_set) = (0u64, 0u64, 0.0, 0u64, 0.0);
    let mut passes = vec![false; asked.len()];
    let mut most = 0;
    for (at, file) in held.iter().enumerate() {
        let b = format.build(&file.grams);
        let f = format.theory(file.grams.len() as f64, &b);
        let here = b.stored.div_ceil(8);
        most = most.max(here);
        for (i, g) in asked.iter().enumerate() {
            let has = present[at][i];
            passes[i] = if matches!(format, Format::Exact) { has } else { format.holds(&b, *g) };
            assert!(passes[i] || !has, "{} lost a gram", format.name());
            if !has {
                absent += 1;
                passed += u64::from(passes[i]);
                hoped += f;
            }
        }
        if let Format::Bloom { k, .. } = format {
            set += b.bytes.iter().map(|v| u64::from(v.count_ones())).sum::<u64>();
            ideal_set += f64::from(b.m) * f.powf(1.0 / f64::from(k));
        }
        let from = tiers.iter().position(|t| at < *t).unwrap();
        for t in from..tiers.len() {
            stored[t][usize::from(file.prose)] += here as u64;
        }
        for (p, plan) in groups.iter().enumerate() {
            let exact = plan.iter().any(|g| g.iter().all(|i| present[at][*i]));
            let nominated = plan.iter().any(|g| g.iter().all(|i| passes[*i]));
            assert!(nominated || truth[p * held.len() + at] == 0, "{} lost a match", format.name());
            let (mut miss, mut plain) = (1.0, 1.0);
            if !exact {
                for g in plan {
                    miss *= 1.0 - f.powi(g.iter().filter(|i| !present[at][**i]).count() as i32);
                    plain *= 1.0 - f.powi(g.len() as i32);
                }
            }
            for c in &mut cells[p][from..] {
                c.candidates += u64::from(nominated);
                if !exact {
                    c.falses += u64::from(nominated);
                    c.false_bytes += u64::from(nominated) * file.stored;
                    c.given += 1.0 - miss;
                    c.naive += 1.0 - plain;
                }
            }
        }
    }
    compared.fetch_add((groups.len() * held.len()) as u64, Ordering::Relaxed);
    let mut out = String::new();
    write!(out, "{{\"format\":\"{}\",\"largest\":{most},\"gram_fpr\":{:.5},\"gram_theory\":{:.5},\"bits_set\":{set},\"bits_ideal\":{ideal_set:.0},",
        format.name(), passed as f64 / absent as f64, hoped / absent as f64).unwrap();
    write!(out, "\"stored\":{:?},\"cells\":[", stored).unwrap();
    for (p, row) in cells.iter().enumerate() {
        let text: Vec<String> = row.iter().map(|c| format!("[{},{},{},{:.2},{:.2}]", c.candidates, c.falses, c.false_bytes, c.given, c.naive)).collect();
        write!(out, "{}[{}]", if p > 0 { "," } else { "" }, text.join(",")).unwrap();
    }
    out + "]}"
}

/// How many grams of a group to test, and which: false candidates, and the bit tests an early-stopping reader makes.
fn widths(held: &[File], plans: &[Vec<Vec<u32>>], groups: &[Vec<Vec<usize>>], asked: &[u32], present: &[Vec<bool>]) {
    let mut df: HashMap<usize, u32> = HashMap::new();
    for row in present {
        for (i, has) in row.iter().enumerate() {
            *df.entry(i).or_default() += u32::from(*has);
        }
    }
    let size = Size::Fine { tenths: 80, floor: 512, cap: NO_CAP, step: 64 };
    let formats = [
        Format::Bloom { k: 1, size: Size::Pow2 { tenths: 25, floor: 512, cap: NO_CAP }, hash: Hash::Fib },
        Format::Bloom { k: 3, size, hash: Hash::Fib64 },
    ];
    for format in formats {
        let built: Vec<Vec<bool>> = held.iter().map(|f| {
            let b = format.build(&f.grams);
            asked.iter().map(|g| format.holds(&b, *g)).collect()
        }).collect();
        for pick in ["key-order", "rarest", "spread"] {
            for width in [1, 2, 4, 8, 16, 32, 1_000] {
                let mut line = String::new();
                for (p, plan) in groups.iter().enumerate() {
                    let chosen: Vec<Vec<usize>> = plan.iter().enumerate().map(|(gi, g)| {
                        let mut g = g.clone();
                        match pick {
                            "rarest" => g.sort_by_key(|i| df[i]),
                            // Every nth gram in hash order: a choice with no statistics and no key-order bias.
                            "spread" => { let raw = &plans[p][gi]; g.sort_by_key(|i| Hash::Mix.at(raw[raw.iter().position(|r| *r == asked[*i]).unwrap()], 0)) }
                            _ => {}
                        }
                        g.truncate(width);
                        g
                    }).collect();
                    let (mut falses, mut tests) = (0u64, 0u64);
                    for (at, row) in built.iter().enumerate() {
                        let mut hit = false;
                        for g in &chosen {
                            let ok = g.iter().all(|i| { tests += 1; row[*i] });
                            if ok { hit = true; break }
                        }
                        falses += u64::from(hit && !plan.iter().any(|g| g.iter().all(|i| present[at][*i])));
                    }
                    let terms: usize = chosen.iter().map(Vec::len).sum();
                    write!(line, "{}[{falses},{tests},{terms}]", if p > 0 { "," } else { "" }).unwrap();
                }
                println!("{{\"format\":\"{}\",\"pick\":\"{pick}\",\"width\":{width},\"cells\":[{line}]}}", format.name());
            }
        }
    }
}

/// Nanoseconds on one thread: to take a body's distinct grams, to build each filter from them, to test one row.
fn cpu(dir: &str, name: &str, held: &[File], plans: &[Vec<Vec<u32>>]) {
    let all = std::fs::read(format!("{dir}/{name}.bin")).unwrap();
    let facts = std::fs::read_to_string(format!("{dir}/{name}.txt")).unwrap();
    let part = &held[..5_000.min(held.len())];
    let mut seen = vec![0u64; 1 << 18];
    let (mut at, mut total, start) = (0, 0usize, Instant::now());
    for line in facts.lines().take(part.len()) {
        let size: usize = line.split(' ').next().unwrap().parse().unwrap();
        let mut grams = Vec::with_capacity(2048);
        for w in all[at..at + size].windows(3) {
            let g = u32::from(w[0]) << 16 | u32::from(w[1]) << 8 | u32::from(w[2]);
            if seen[(g >> 6) as usize] >> (g & 63) & 1 == 0 {
                seen[(g >> 6) as usize] |= 1 << (g & 63);
                grams.push(g);
            }
        }
        grams.iter().for_each(|g| seen[(g >> 6) as usize] = 0);
        total += grams.len();
        at += size;
    }
    println!("{{\"step\":\"extract\",\"ns_a_file\":{},\"grams\":{total}}}", start.elapsed().as_nanos() / part.len() as u128);
    let fine = |tenths| Size::Fine { tenths, floor: 512, cap: NO_CAP, step: 64 };
    let list = [
        Format::Bloom { k: 1, size: Size::Pow2 { tenths: 25, floor: 512, cap: NO_CAP }, hash: Hash::Fib },
        Format::Bloom { k: 1, size: Size::Fixed(4096), hash: Hash::Fib },
        Format::Bloom { k: 1, size: Size::Fixed(8192), hash: Hash::Fib },
        Format::Bloom { k: 2, size: fine(60), hash: Hash::Fib64 },
        Format::Bloom { k: 3, size: fine(80), hash: Hash::Fib64 },
        Format::Bloom { k: 4, size: fine(100), hash: Hash::Fib64 },
        Format::Blocked { k: 3, size: fine(80), block: 512 },
        Format::Peeled { fuse: false, width: 8 },
        Format::Peeled { fuse: true, width: 8 },
        Format::Golomb { p: 6 },
    ];
    for format in list {
        let start = Instant::now();
        let built: Vec<Built> = part.iter().map(|f| format.build(&f.grams)).collect();
        let build = start.elapsed().as_nanos() / part.len() as u128;
        let (mut hits, start) = (0usize, Instant::now());
        for plan in plans {
            for b in &built {
                hits += usize::from(plan.iter().any(|g| g.iter().all(|v| format.holds(b, *v))));
            }
        }
        let test = start.elapsed().as_nanos() as f64 / (plans.len() * built.len()) as f64;
        println!("{{\"step\":\"{}\",\"build_ns_a_file\":{build},\"test_ns_a_row\":{test:.1},\"hits\":{hits}}}", format.name());
    }
}
