//! Writes the corpus maker's blocks and ranges as a SQLite file in the shape the kernel reads.
//!
//!   from-copy CORPUS_DIR OUT.db [files] [dead]
//!
//! `files` adds ten chunks a file, ten files a folder, in path order. `dead` kills every tenth number of every range.
use rusqlite::{params, Connection};
use std::io::{BufReader, Read};

struct Copy(BufReader<std::fs::File>);
impl Copy {
    fn new(path: String) -> Self { let mut r = BufReader::with_capacity(1 << 20, std::fs::File::open(path).unwrap()); r.read_exact(&mut [0u8; 19]).unwrap(); Copy(r) }
    fn row(&mut self) -> Option<Vec<Vec<u8>>> {
        let mut n = [0u8; 2]; self.0.read_exact(&mut n).unwrap();
        let n = i16::from_be_bytes(n); if n < 0 { return None; }
        Some((0..n).map(|_| { let mut l = [0u8; 4]; self.0.read_exact(&mut l).unwrap(); let mut v = vec![0u8; i32::from_be_bytes(l) as usize]; self.0.read_exact(&mut v).unwrap(); v }).collect())
    }
}
fn int(b: &[u8]) -> i64 { b.iter().fold(0, |a, &x| a << 8 | x as i64) }
fn varints(b: &[u8]) -> Vec<u64> {
    let (mut out, mut v, mut s) = (vec![], 0u64, 0);
    for &x in b { v |= ((x & 127) as u64) << s; s += 7; if x < 128 { out.push(v); v = 0; s = 0; } }
    out
}
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let db = Connection::open(&a[2]).unwrap();
    db.execute_batch("pragma journal_mode=off; pragma synchronous=off;
        create table segments(segment integer primary key, first_range int, last_range int);
        create table ranges(range_no integer primary key, n int, total_dl int, dls blob);
        create table dead(range_no integer primary key, n int, total_dl int, dls blob);
        create table files(base int, path text, first_chunk int, last_chunk int, primary key(base, path, first_chunk)) without rowid;
        create table words(term text, segment int, df int, bounds blob, primary key(term, segment)) without rowid;
        create table postings(term text, segment int, block_no int, first_chunk int, last_chunk int, doc_ids blob, tfs blob, dls blob, primary key(term, segment, block_no)) without rowid;
        begin").unwrap();
    let mut c = Copy::new(format!("{}/ranges.copy", a[1]));
    let (mut last, mut chunks) = (0, 0);
    while let Some(r) = c.row() {
        let n = int(&r[1]) as usize; last = int(&r[0]); chunks += n;
        let dls: Vec<u8> = r[3][4..].chunks(4).take(n).flat_map(|x| (f32::from_be_bytes(x.try_into().unwrap()) as u16).to_le_bytes()).collect();
        if a.iter().any(|x| x == "dead") {
            let (mut gone, mut sum) = (vec![0u8; 32_000], 0i64);
            for p in (0..n).step_by(10) { let dl = u16::from_le_bytes([dls[2 * p], dls[2 * p + 1]]); sum += dl as i64; gone[2 * p..2 * p + 2].copy_from_slice(&(dl + 1).to_le_bytes()); }
            db.prepare_cached("insert into dead values (?,?,?,?)").unwrap().execute(params![last, n.div_ceil(10) as i64, sum, gone]).unwrap();
        }
        db.prepare_cached("insert into ranges values (?,?,?,?)").unwrap().execute(params![last, n as i64, int(&r[2]), dls]).unwrap();
    }
    db.execute("insert into segments values (0, 0, ?)", [last]).unwrap();
    let mut c = Copy::new(format!("{}/blocks.copy", a[1]));
    let mut words: std::collections::BTreeMap<String, (i64, Vec<u8>)> = Default::default();
    while let Some(r) = c.row() {
        let term = String::from_utf8(r[1].clone()).unwrap();
        let ids = varints(&r[4]); let first = ids[1]; let end: u64 = ids[1..].iter().sum();
        let top = varints(&r[5]).iter().zip(varints(&r[6])).map(|(&tf, dl)| (tf as f64 / (tf as f64 + 1.2 * (0.25 + 0.75 * dl as f64 / 256.0)) * 4095.0).ceil() as u16).max().unwrap();
        db.prepare_cached("insert into postings values (?,0,?,?,?,?,?,?)").unwrap().execute(params![term, int(&r[2]), first as i64, end as i64, r[4], r[5], r[6]]).unwrap();
        let w = words.entry(term).or_default(); w.0 += int(&r[3]); w.1.extend((first as i32).to_le_bytes()); w.1.extend(top.to_le_bytes());
    }
    for (t, (df, b)) in words { db.execute("insert into words values (?,0,?,?)", params![t, df, b]).unwrap(); }
    if a.iter().any(|x| x == "files") {
        for f in 0..chunks / 10 { db.prepare_cached("insert into files values (1,?,?,?)").unwrap().execute(params![format!("/d{:07}/f{}", f / 10, f % 10), (f * 10 + 1) as i64, (f * 10 + 10) as i64]).unwrap(); }
    }
    db.execute_batch("commit; analyze").unwrap();
}
