//! Turns a collection's words into the tables of the design, as COPY files.
//!
//!   index DIR [strong|all] [FROM]     FROM is how many postings a word needs to be held by weight as well, 4,096 unless said. `strong` leaves out what only the exact ranking of a large search reads. DIR/words.txt holds a line a chunk, in path order: its path, a tab, its words with a space between
use ranker::build::{Build, Posting};
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};
fn main() {
    let dir = std::env::args().nth(1).unwrap(); let mut read = BufReader::with_capacity(1 << 22, File::open(format!("{dir}/words.txt")).unwrap()); let mut line = String::new();
    let mut ids: HashMap<Box<str>, u32> = HashMap::new(); let mut lists: Vec<Vec<(u32, u16)>> = vec![]; let mut lens: Vec<u16> = vec![]; let mut files: Vec<(String, u32, u32, u64, u64)> = vec![]; let mut words = 0u64;
    while { line.clear(); read.read_line(&mut line).unwrap() > 0 } {
        let (path, text) = line.trim_end_matches('\n').split_once('\t').unwrap(); let c = lens.len() as u32 + 1; let mut n = 0u64;
        for t in text.split(' ').filter(|t| !t.is_empty()) {
            n += 1; let i = match ids.get(t) { Some(&i) => i, None => { let i = lists.len() as u32; ids.insert(t.into(), i); lists.push(vec![]); i } };
            let l = &mut lists[i as usize]; match l.last_mut() { Some(x) if x.0 == c => x.1 = x.1.saturating_add(1), _ => l.push((c, 1)) }
        }
        lens.push(n.min(65535) as u16); match files.last_mut() { Some(f) if f.0 == path => { f.2 = c; f.4 += n; } _ => files.push((path.into(), c, c, words, n)) } words += n;
    }
    let chunks = lens.len(); let out = |n: &str| BufWriter::with_capacity(1 << 20, File::create(format!("{dir}/{n}")).unwrap());
    let mut b = Build::new(words as f64 / chunks as f64, std::env::args().nth(3).map_or(4096, |x| x.parse().unwrap()), &[0, 0, (chunks as u32 - 1) / 16000]); let (mut store, mut wordy, mut df) = (out("store.copy"), out("words.copy"), out("corpus_words.txt")); b.only_strong = std::env::args().nth(2).as_deref() == Some("strong"); b.lengths(&lens);
    let mut terms: Vec<(Box<str>, u32)> = ids.into_iter().collect(); terms.sort_unstable(); let mut postings = 0u64;
    for (t, i) in &terms {
        let l = std::mem::take(&mut lists[*i as usize]); postings += l.len() as u64; writeln!(df, "{t}\t{}", l.len()).unwrap();
        b.list(t, l.into_iter().map(|(c, tf)| Posting { chunk: c, tf, dl: lens[c as usize - 1] }).collect());
        if b.store.buf.len() > 1 << 22 { store.write_all(&b.store.buf).unwrap(); b.store.buf.clear(); wordy.write_all(&b.words.buf).unwrap(); b.words.buf.clear(); }
    }
    let mut f = out("files.txt"); for (p, a, z, wb, w) in &files { b.file(p.as_bytes(), *a, *z, *wb, *wb + *w); writeln!(f, "t\t{p}\t{a}\t{z}\t{wb}\t{w}").unwrap(); } b.end(4);
    File::create(format!("{dir}/info.bin")).unwrap().write_all(&b.finish()).unwrap(); let end = (-1i16).to_be_bytes();
    store.write_all(&b.store.buf).unwrap(); store.write_all(&end).unwrap(); wordy.write_all(&b.words.buf).unwrap(); wordy.write_all(&end).unwrap(); let mut x = out("folders.copy"); x.write_all(&b.folders.buf).unwrap(); x.write_all(&end).unwrap();
    println!("{{\"chunks\": {chunks}, \"files\": {}, \"words\": {words}, \"distinct words\": {}, \"postings\": {postings}, \"mb only the exact ranking reads\": {:.1}}}", files.len(), terms.len(), b.tier_bytes as f64 / 1e6);
}
