//! The made corpus of 22 words over N chunks, drawn number for number as the corpus maker of the research draws it, written for two engines.
//!
//!   made N SEED DIR QUANTILES WORDS [PIECES [FROM]]     PIECES: in how many pieces the base is built, 1 unless said. FROM: a word of fewer postings in a piece is not held by weight there, 4,096 unless said. WORDS: a line a word, its name, its share of the chunks, and the chance that it is met once more
//!
//! In DIR: the tables of the design as COPY files (ten chunks a file, ten files a folder), only the postings by weight beside the plain lists,
//! and docs.bin for Lucene: a chunk's length (u16), how many of the words it holds (u8), and for each its number and how often (u8, u8).
use ranker::build::{Build, Posting};
use std::fs::File;
use std::io::{BufWriter, Write};
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 { self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15); let mut z = self.0; z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9); z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB); z ^ (z >> 31) }
    fn unit(&mut self) -> f64 { (self.next() >> 11) as f64 / (1u64 << 53) as f64 }
}
fn once_more(tf: u32, first: f64) -> f64 { match tf { 1 => first, 2 => 0.65, 3..=5 => 0.75, _ => 0.80 } }
fn main() {
    let a: Vec<String> = std::env::args().collect(); let n: u32 = a[1].parse().unwrap(); let mut rng = Rng(a[2].parse().unwrap()); let dir = &a[3];
    let quantiles: Vec<f64> = std::fs::read_to_string(&a[4]).unwrap().split_whitespace().map(|x| x.parse::<f64>().unwrap().max(1.0)).collect(); let mean = quantiles.iter().sum::<f64>() / quantiles.len() as f64;
    let words: Vec<(String, f64, f64)> = std::fs::read_to_string(&a[5]).unwrap().lines().map(|l| { let f: Vec<&str> = l.split_whitespace().collect(); (f[0].into(), f[1].parse().unwrap(), f[2].parse().unwrap()) }).collect();
    let out = |x: &str| BufWriter::with_capacity(1 << 22, File::create(format!("{dir}/{x}")).unwrap()); let mut docs = out("docs.bin");
    let mut lists: Vec<Vec<(u32, u16)>> = words.iter().map(|w| Vec::with_capacity((n as f64 * w.1 * 1.02) as usize + 100)).collect(); let mut lens: Vec<u16> = Vec::with_capacity(n as usize); let mut total = 0u64; let mut held = Vec::with_capacity(64);
    for c in 1..=n {
        let dl = quantiles[(rng.unit() * quantiles.len() as f64) as usize] as u32; total += dl as u64; lens.push(dl as u16); held.clear();
        for (i, w) in words.iter().enumerate() {
            if rng.unit() >= 1.0 - (1.0 - w.1.min(0.95)).powf(dl as f64 / mean) { continue; }
            let mut tf = 1u32; while tf < dl && rng.unit() < once_more(tf, w.2) { tf += 1; }
            lists[i].push((c, tf as u16)); held.push(i as u8); held.push(tf.min(255) as u8);
        }
        docs.write_all(&(dl as u16).to_le_bytes()).unwrap(); docs.write_all(&[(held.len() / 2) as u8]).unwrap(); docs.write_all(&held).unwrap();
    }
    docs.flush().unwrap(); drop(docs);
    let ranges = n.div_ceil(16000); let each = ranges.div_ceil(a.get(6).map_or(1, |x| x.parse().unwrap())); let segs: Vec<u32> = (0..ranges.div_ceil(each)).flat_map(|i| [i, i * each, ((i + 1) * each).min(ranges) - 1]).collect(); let mut b = Build::new(total as f64 / n as f64, a.get(7).map_or(4096, |x| x.parse().unwrap()), &segs); b.only_strong = true; b.lengths(&lens); let (mut store, mut wordy, mut df) = (out("store.copy"), out("words.copy"), out("corpus_words.txt"));
    let mut order: Vec<usize> = (0..words.len()).collect(); order.sort_by_key(|&i| &words[i].0);
    for i in order {
        let l = std::mem::take(&mut lists[i]); writeln!(df, "{}\t{}", words[i].0, l.len()).unwrap(); b.list(&words[i].0, l.into_iter().map(|(c, tf)| Posting { chunk: c, tf, dl: lens[c as usize - 1] }).collect());
        store.write_all(&b.store.buf).unwrap(); b.store.buf.clear(); wordy.write_all(&b.words.buf).unwrap(); b.words.buf.clear();
    }
    let mut f = out("files.txt"); let mut before = 0u64;
    for i in 0..n.div_ceil(10) { let (x, z) = (i * 10 + 1, ((i + 1) * 10).min(n)); let w: u64 = lens[x as usize - 1..z as usize].iter().map(|&x| x as u64).sum(); let p = format!("/{:03}/{:03}/{}", i / 10000, i / 10 % 1000, i % 10); b.file(p.as_bytes(), x, z, before, before + w); writeln!(f, "t\t{p}\t{x}\t{z}\t{before}\t{w}").unwrap(); before += w; }
    b.end(4); File::create(format!("{dir}/info.bin")).unwrap().write_all(&b.finish()).unwrap(); let end = (-1i16).to_be_bytes();
    store.write_all(&b.store.buf).unwrap(); store.write_all(&end).unwrap(); wordy.write_all(&b.words.buf).unwrap(); wordy.write_all(&end).unwrap(); let mut x = out("folders.copy"); x.write_all(&b.folders.buf).unwrap(); x.write_all(&end).unwrap();
    println!("{{\"chunks\": {n}, \"words\": {total}}}");
}
