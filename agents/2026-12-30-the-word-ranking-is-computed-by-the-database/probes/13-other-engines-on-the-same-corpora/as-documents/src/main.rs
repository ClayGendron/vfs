//! Writes a made corpus again as documents, for engines that take text or word counts and not postings.
//!
//!   as-documents CORPUS_DIR text|counts|columns [FROM TO]    COPY text rows on stdout: chunk, folder, body
//!
//! `columns` gives the seven counts and the filler as eight numbers in place of a body, from which `doc_text` in
//! `load_documents.py` makes the same text while an index is built. Every chunk keeps its number, its length and its count of each query word. The rest of its length is filler: one
//! filler word for each 200 places, since Postgres counts a word at most 255 times in one text. A folder is 100 chunks.
use std::fs::File;
use std::io::{BufReader, BufWriter, Read, Write};

const NAMES: [&str; 7] = ["commona", "commonb", "commonc", "middle", "scarce", "rareword", "fixedword"];
const FILLER: usize = 200;

fn i4(b: &[u8]) -> i32 { i32::from_be_bytes(b.try_into().unwrap()) }
/// The rows of one binary COPY file, each as its fields.
fn rows(path: String, mut f: impl FnMut(&[Vec<u8>])) {
    let mut r = BufReader::with_capacity(1 << 20, File::open(path).unwrap());
    let mut head = [0u8; 19];
    r.read_exact(&mut head).unwrap();
    let mut fields: Vec<Vec<u8>> = vec![];
    loop {
        let mut n = [0u8; 2];
        r.read_exact(&mut n).unwrap();
        let n = i16::from_be_bytes(n);
        if n < 0 { return; }
        fields.resize(n as usize, vec![]);
        for x in fields.iter_mut() {
            let mut len = [0u8; 4];
            r.read_exact(&mut len).unwrap();
            x.resize(i4(&len) as usize, 0);
            r.read_exact(x).unwrap();
        }
        f(&fields);
    }
}
fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (dir, counts, columns) = (&args[1], args[2] == "counts", args[2] == "columns");
    let mut dls: Vec<u16> = vec![];
    rows(format!("{dir}/ranges.copy"), |x| {
        let held = i4(&x[1]) as usize;
        dls.extend(x[3][4..].chunks(4).take(held).map(|v| f32::from_be_bytes(v.try_into().unwrap()) as u16));
    });
    let (from, to) = (args.get(3).map_or(1, |x| x.parse().unwrap()), args.get(4).map_or(dls.len(), |x| x.parse::<usize>().unwrap().min(dls.len())));
    // A word's count in a chunk is held in one byte a word.
    let mut tfs = vec![[0u8; 7]; to + 1 - from];
    rows(format!("{dir}/rows.copy"), |x| {
        let (w, c, tf) = (i4(&x[0]) as usize - 1, i4(&x[1]) as usize, i16::from_be_bytes(x[2][..].try_into().unwrap()));
        if c >= from && c <= to { tfs[c - from][w] = tf.try_into().unwrap(); }
    });
    let mut out = BufWriter::with_capacity(1 << 20, std::io::stdout().lock());
    let mut body = String::new();
    let mut longer = 0;
    for c in from..=to {
        let (tf, dl) = (tfs[c - from], dls[c - 1] as usize);
        let words = tf.iter().map(|&x| x as usize).sum::<usize>();
        longer += (words > dl) as u32;
        let rest = dl.saturating_sub(words);
        body.clear();
        if columns {
            for n in tf { body += &format!("{n}\t"); }
            body += &rest.to_string();
        } else if counts {
            body.push('{');
            for (w, &n) in tf.iter().enumerate().filter(|x| *x.1 > 0) { body += &format!("{}:{n}, ", w + 1); }
            for i in 0..rest.div_ceil(FILLER) { body += &format!("{}:{}, ", 100 + i, (rest - i * FILLER).min(FILLER)); }
            body.truncate(body.len().saturating_sub(2).max(1));
            body.push('}');
        } else {
            for (w, &n) in tf.iter().enumerate() { for _ in 0..n { body += NAMES[w]; body.push(' '); } }
            for i in 0..rest { body.push((b'a' + (i / FILLER) as u8) as char); body.push(' '); }
            body.pop();
        }
        writeln!(out, "{c}\t{}\t{body}", (c - 1) / 100).unwrap();
    }
    // The words are drawn one by one, so in a few very short chunks their counts add up to more than its length.
    eprintln!("{longer} of {} chunks are longer than the corpus says", to + 1 - from);
}
