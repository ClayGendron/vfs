//! Makes the postings of a few query words over N chunk numbers, in every stored shape the probes compare.
//!
//! Only the words a query names are made, so a corpus of 100,000,000 chunk numbers fits on one machine: what a
//! search costs follows its own words' postings and the per-range rows, and never the other words' postings.
//! Each file is a Postgres binary COPY stream. Every shape is written from the same (chunk, tf, dl) stream.
//!
//!   corpus-maker N SEED OUT [topical] [shapes=blocks,rows,arrays,ranges]
//!
//! A chunk's length is drawn from the quantiles of `dl_quantiles.txt` (real text). A word of density p is in a
//! chunk with probability 1-(1-p)^(dl/mean); its tf follows the shape real words show (`once_more`).
//! `topical` multiplies p by a factor drawn once for each run of 200 chunk numbers (a folder), mean one.
use std::fs::File;
use std::io::{BufWriter, Write};

const RANGE: u64 = 16_000;
const BLOCK: usize = 128;
const ARRAY_BLOCK: usize = 1_000;
const K1: f64 = 1.2;
const B: f64 = 0.75;
/// The declared reference length every stored bound is taken under; no corpus moves it.
const PIVOT: f64 = 256.0;

struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }
    fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1u64 << 53) as f64
    }
}

struct Copy(BufWriter<File>);
impl Copy {
    fn new(path: String) -> Self {
        let mut w = BufWriter::with_capacity(1 << 20, File::create(path).unwrap());
        w.write_all(b"PGCOPY\n\xff\r\n\0").unwrap();
        w.write_all(&[0u8; 8]).unwrap();
        Copy(w)
    }
    fn row(&mut self, fields: &[&[u8]]) {
        self.0.write_all(&(fields.len() as i16).to_be_bytes()).unwrap();
        for f in fields {
            self.0.write_all(&(f.len() as i32).to_be_bytes()).unwrap();
            self.0.write_all(f).unwrap();
        }
    }
    fn end(mut self) {
        self.0.write_all(&(-1i16).to_be_bytes()).unwrap();
        self.0.flush().unwrap();
    }
}

fn varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 {
        out.push(v as u8 | 0x80);
        v >>= 7;
    }
    out.push(v as u8);
}
fn array_i4(v: &[i32]) -> Vec<u8> {
    let mut o = Vec::with_capacity(20 + 8 * v.len());
    for x in [1i32, 0, 23, v.len() as i32, 1] {
        o.extend(x.to_be_bytes());
    }
    for x in v {
        o.extend(4i32.to_be_bytes());
        o.extend(x.to_be_bytes());
    }
    o
}
fn array_i2(v: &[i16]) -> Vec<u8> {
    let mut o = Vec::with_capacity(20 + 6 * v.len());
    for x in [1i32, 0, 21, v.len() as i32, 1] {
        o.extend(x.to_be_bytes());
    }
    for x in v {
        o.extend(2i32.to_be_bytes());
        o.extend(x.to_be_bytes());
    }
    o
}
fn sparse(ix: &[i32], v: &[f32]) -> Vec<u8> {
    let mut o = Vec::with_capacity(12 + 8 * v.len());
    for x in [RANGE as i32, v.len() as i32, 0] {
        o.extend(x.to_be_bytes());
    }
    ix.iter().for_each(|x| o.extend(x.to_be_bytes()));
    v.iter().for_each(|x| o.extend(x.to_be_bytes()));
    o
}
/// The chance that a word met `tf` times is met once more: the first step is the word's own, the rest are those
/// of 91 real words of one chunk in ten (0.65, then 0.75, then 0.80), measured by `real_stats.py`.
fn once_more(tf: u32, first: f64) -> f64 {
    match tf { 1 => first, 2 => 0.65, 3..=5 => 0.75, _ => 0.80 }
}
/// The stored number of one posting: 4096 times a bound on tf/(tf+norm) under the pivot length, plus tf itself.
fn packed(tf: u32, dl: u32) -> f32 {
    let u = tf as f64 / (tf as f64 + K1 * (1.0 - B + B * dl as f64 / PIVOT));
    ((u * 4095.0).ceil() * 4096.0 + tf.min(4095) as f64) as f32
}

struct Word {
    id: i32,
    name: String,
    p: f64,
    more: f64,
    df: u64,
    ids: Vec<u64>,
    tfs: Vec<u32>,
    dls: Vec<u32>,
    block_no: i32,
    bounds: Vec<(u64, f64)>,
    a: (Vec<i32>, Vec<i16>, Vec<i16>),
    a_no: i32,
    r: (Vec<i32>, Vec<f32>),
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let n: u64 = args[1].parse().unwrap();
    let mut rng = Rng(args[2].parse().unwrap());
    let out = &args[3];
    let topical = args.iter().any(|a| a == "topical");
    let shapes = args.iter().find_map(|a| a.strip_prefix("shapes=")).unwrap_or("blocks,rows,arrays,ranges").to_owned();
    let has = |s: &str| shapes.split(',').any(|x| x == s);
    let quantiles: Vec<f64> =
        std::fs::read_to_string(args.iter().find_map(|a| a.strip_prefix("dl=")).unwrap()).unwrap().split_whitespace().map(|x| x.parse::<f64>().unwrap().max(1.0)).collect();
    let mean = quantiles.iter().sum::<f64>() / quantiles.len() as f64;
    // name, share of chunks, chance of one more occurrence
    let spec = [("common_a", 0.1, 0.476), ("common_b", 0.1, 0.476), ("common_c", 0.1, 0.476), ("mid", 0.01, 0.42),
                ("scarce", 0.001, 0.36), ("rare", 0.0001, 0.36), ("fixed", 100.0 / n as f64, 0.36)];
    let mut words: Vec<Word> = spec.iter().enumerate().map(|(i, &(name, p, more))| Word {
        id: i as i32 + 1, name: name.into(), p, more, df: 0, ids: vec![], tfs: vec![], dls: vec![], block_no: 0,
        bounds: vec![], a: (vec![], vec![], vec![]), a_no: 0, r: (vec![], vec![]),
    }).collect();
    let file = |s: &str| format!("{out}/{s}.copy");
    let mut blocks = has("blocks").then(|| Copy::new(file("blocks")));
    let mut rows = has("rows").then(|| Copy::new(file("rows")));
    let mut arrays = has("arrays").then(|| Copy::new(file("arrays")));
    let mut ranges = has("ranges").then(|| (Copy::new(file("heavy")), Copy::new(file("ranges"))));
    let (mut total, mut range_dl): (u64, Vec<f32>) = (0, Vec::with_capacity(RANGE as usize));
    let mut factor = vec![1.0f64; words.len()];

    for id in 1..=n {
        if topical && (id - 1) % 200 == 0 {
            // A folder's own share of each word: half the folders hold little of it, a few hold most.
            for f in factor.iter_mut() {
                let u = rng.unit();
                *f = if u < 0.6 { 0.15 } else if u < 0.9 { 1.2 } else { 5.5 };
            }
        }
        let dl = quantiles[(rng.unit() * quantiles.len() as f64) as usize] as u32;
        total += dl as u64;
        let slot = ((id - 1) % RANGE) as i32;
        range_dl.push(dl as f32);
        for (w, f) in words.iter_mut().zip(&factor) {
            if rng.unit() >= 1.0 - (1.0 - (w.p * f).min(0.95)).powf(dl as f64 / mean) {
                continue;
            }
            let mut tf = 1u32;
            while tf < dl && rng.unit() < once_more(tf, w.more) { tf += 1; }
            w.df += 1;
            if let Some(c) = rows.as_mut() {
                c.row(&[&w.id.to_be_bytes(), &(id as i32).to_be_bytes(), &(tf as i16).to_be_bytes(), &(dl as i16).to_be_bytes()]);
            }
            w.ids.push(id); w.tfs.push(tf); w.dls.push(dl);
            if w.ids.len() == BLOCK { seal(w, &mut blocks); }
            w.a.0.push(id as i32); w.a.1.push(tf as i16); w.a.2.push(dl as i16);
            if w.a.0.len() == ARRAY_BLOCK { seal_array(w, &mut arrays); }
            w.r.0.push(slot); w.r.1.push(packed(tf, dl));
        }
        if slot as u64 == RANGE - 1 || id == n {
            let no = ((id - 1) / RANGE) as i32;
            if let Some((heavy, docs)) = ranges.as_mut() {
                for w in words.iter_mut().filter(|w| !w.r.0.is_empty()) {
                    let top = w.r.1.iter().copied().fold(0.0, f32::max);
                    heavy.row(&[&w.id.to_be_bytes(), &no.to_be_bytes(), &(w.r.0.len() as i32).to_be_bytes(), &top.to_be_bytes(), &sparse(&w.r.0, &w.r.1)]);
                }
                let held = range_dl.len();
                range_dl.resize(RANGE as usize, 0.0);
                let mut v = Vec::with_capacity(4 + 4 * RANGE as usize);
                v.extend((RANGE as i16).to_be_bytes()); v.extend(0i16.to_be_bytes());
                range_dl.iter().for_each(|x| v.extend(x.to_be_bytes()));
                let sum: f64 = range_dl.iter().map(|&x| x as f64).sum();
                docs.row(&[&no.to_be_bytes(), &(held as i32).to_be_bytes(), &(sum as i64).to_be_bytes(), &v]);
            }
            range_dl.clear();
            words.iter_mut().for_each(|w| { w.r.0.clear(); w.r.1.clear(); });
        }
    }
    let avg = total as f64 / n as f64;
    let mut summary = has("blocks").then(|| Copy::new(file("df")));
    for w in words.iter_mut() {
        if !w.ids.is_empty() { seal(w, &mut blocks); }
        if !w.a.0.is_empty() { seal_array(w, &mut arrays); }
        if let Some(c) = summary.as_mut() {
            // The summary of today's index: per block, the first id's delta and the exact greatest weight.
            let idf = (1.0 + ((n - w.df) as f64 + 0.5) / (w.df as f64 + 0.5)).ln();
            let (mut bytes, mut last) = (vec![], 0);
            for &(first, most) in &w.bounds { varint(&mut bytes, first - last); last = first; bytes.extend((most * idf).to_le_bytes()); }
            c.row(&[w.name.as_bytes(), &(w.df as i32).to_be_bytes(), &idf.to_be_bytes(), &bytes]);
        }
    }
    println!("{{\"n\": {n}, \"avg_dl\": {avg}, \"total_dl\": {total}, \"df\": {{{}}}}}", words.iter().map(|w| format!("\"{}\": {}", w.name, w.df)).collect::<Vec<_>>().join(", "));
    for c in [blocks, rows, arrays, summary].into_iter().flatten() { c.end(); }
    if let Some((a, b)) = ranges { a.end(); b.end(); }
}

fn seal(w: &mut Word, blocks: &mut Option<Copy>) {
    if let Some(c) = blocks.as_mut() {
        let (mut ids, mut tfs, mut dls) = (vec![], vec![], vec![]);
        varint(&mut ids, w.ids.len() as u64);
        let mut last = 0;
        for &id in &w.ids { varint(&mut ids, id - last); last = id; }
        w.tfs.iter().for_each(|&x| varint(&mut tfs, x as u64));
        w.dls.iter().for_each(|&x| varint(&mut dls, x as u64));
        c.row(&[&1i32.to_be_bytes(), w.name.as_bytes(), &w.block_no.to_be_bytes(), &(w.ids.len() as i32).to_be_bytes(), &ids, &tfs, &dls]);
    }
    // The greatest weight without its idf, under the mean of the quantiles (the corpus mean to one part in a thousand).
    let most = w.tfs.iter().zip(&w.dls).map(|(&tf, &dl)| tf as f64 * (K1 + 1.0) / (tf as f64 + K1 * (1.0 - B + B * dl as f64 / 239.6))).fold(0.0, f64::max);
    w.bounds.push((w.ids[0], most * 1.001));
    w.block_no += 1;
    w.ids.clear(); w.tfs.clear(); w.dls.clear();
}
fn seal_array(w: &mut Word, arrays: &mut Option<Copy>) {
    if let Some(c) = arrays.as_mut() {
        c.row(&[&w.id.to_be_bytes(), &w.a_no.to_be_bytes(), &w.a.0[0].to_be_bytes(), &w.a.0.last().unwrap().to_be_bytes(), &array_i4(&w.a.0), &array_i2(&w.a.1), &array_i2(&w.a.2)]);
    }
    w.a_no += 1;
    w.a.0.clear(); w.a.1.clear(); w.a.2.clear();
}
