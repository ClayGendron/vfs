//! Reads the word index vfs built over real files, numbers its chunks again, and writes the whole design's tables.
//!
//!   from-index STORE.db OUT few=8 changed=0.05 deltas=4 seed=1 keep=/a/,/b/
//!
//! Every file is in the base, in path order. A share `changed` of the files was then written again with the same
//! words: their base numbers are dead, and each is held once more by one of `deltas` partial passes, whose numbers
//! start at the next range. OUT gets Postgres binary COPY files of the new shape and of today's blocks over the same
//! `keep` leaves out every file not under one of its folders. OUT also gets the same
//! numbers in `shape.db`, the SQLite counterpart: today's blocks with a bound a block, and the per-range rows.
use rusqlite::{params, Connection, OpenFlags};
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufWriter, Write};

const RANGE: usize = 16_000;
const BLOCK: usize = 128;

struct Rng(u64);
impl Rng {
    fn unit(&mut self) -> f64 {
        self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        ((z ^ (z >> 31)) >> 11) as f64 / (1u64 << 53) as f64
    }
}
struct Copy(BufWriter<File>, u64);
impl Copy {
    fn new(out: &str, name: &str) -> Self {
        let mut w = BufWriter::with_capacity(1 << 20, File::create(format!("{out}/{name}.copy")).unwrap());
        w.write_all(b"PGCOPY\n\xff\r\n\0\0\0\0\0\0\0\0\0").unwrap();
        Copy(w, 0)
    }
    fn row(&mut self, fields: &[&[u8]]) {
        self.1 += 1;
        self.0.write_all(&(fields.len() as i16).to_be_bytes()).unwrap();
        for f in fields {
            self.0.write_all(&(f.len() as i32).to_be_bytes()).unwrap();
            self.0.write_all(f).unwrap();
        }
    }
    fn end(mut self) { self.0.write_all(&(-1i16).to_be_bytes()).unwrap(); self.0.flush().unwrap(); }
}
fn varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 { out.push(v as u8 | 0x80); v >>= 7; }
    out.push(v as u8);
}
fn read_varint(b: &[u8], at: &mut usize) -> u64 {
    let (mut v, mut shift) = (0u64, 0);
    loop { let x = b[*at]; *at += 1; v |= ((x & 127) as u64) << shift; if x < 128 { return v; } shift += 7; }
}
fn array_i4(v: &[i32]) -> Vec<u8> {
    let mut o = Vec::with_capacity(20 + 8 * v.len());
    for x in [1i32, 0, 23, v.len() as i32, 1] { o.extend(x.to_be_bytes()); }
    for x in v { o.extend(4i32.to_be_bytes()); o.extend(x.to_be_bytes()); }
    o
}
fn sparse(ix: &[i32], v: &[f32]) -> Vec<u8> {
    let mut o = Vec::with_capacity(12 + 8 * v.len());
    for x in [RANGE as i32, v.len() as i32, 0] { o.extend(x.to_be_bytes()); }
    ix.iter().for_each(|x| o.extend(x.to_be_bytes()));
    v.iter().for_each(|x| o.extend(x.to_be_bytes()));
    o
}
/// An IEEE half: exact for whole numbers to 2,048.
fn half(x: u32) -> u16 {
    if x == 0 { return 0; }
    assert!(x <= 2048);
    let e = 31 - x.leading_zeros();
    (((e + 15) << 10) | (((x << 10) >> e) & 0x3ff)) as u16
}
/// 4096 times a bound on tf/(tf+norm) under the declared length, plus tf.
fn packed(tf: u32, dl: u32) -> u32 {
    let u = tf as f64 / (tf as f64 + 1.2 * (0.25 + 0.75 * dl as f64 / 256.0));
    (u * 4095.0).ceil() as u32 * 4096 + tf.min(4095)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let opt = |k: &str, d: f64| args.iter().find_map(|a| a.strip_prefix(k)).map_or(d, |v| v.parse::<f64>().unwrap());
    let (few, changed, deltas, seed) = (opt("few=", 8.0), opt("changed=", 0.0), opt("deltas=", 0.0) as usize, opt("seed=", 1.0));
    let out = &args[2];
    let db = Connection::open_with_flags(&args[1], OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();

    // The files in path order, and the old chunk numbers of each.
    let mut files: Vec<(String, Vec<(i64, u32)>)> = vec![];
    let mut q = db.prepare("select e.path, d.chunk_id, d.dl from vfs_lex_docs d join vfs_entries e on e.entry_id = d.entry_id order by e.path, d.chunk_id").unwrap();
    let mut rows = q.query([]).unwrap();
    let keep: Option<Vec<&str>> = args.iter().find_map(|a| a.strip_prefix("keep=")).map(|x| x.split(',').collect());
    while let Some(r) = rows.next().unwrap() {
        let path: String = r.get(0).unwrap();
        if keep.as_ref().is_some_and(|k| !k.iter().any(|x| path.starts_with(x))) { continue; }
        if files.last().map_or(true, |f| f.0 != path) { files.push((path, vec![])); }
        files.last_mut().unwrap().1.push((r.get(1).unwrap(), r.get(2).unwrap()));
    }
    let mut rng = Rng(seed as u64);
    let pass: Vec<usize> = files.iter().map(|_| if deltas > 0 && rng.unit() < changed { 1 + (rng.unit() * deltas as f64) as usize } else { 0 }).collect();

    let sqlite = Connection::open(format!("{out}/shape.db")).unwrap();
    sqlite.execute_batch("pragma journal_mode=off; pragma synchronous=off;
        create table segments(segment integer primary key, first_range int, last_range int);
        create table ranges(range_no integer primary key, n int, total_dl int, dls blob);
        create table dead(range_no integer primary key, n int, total_dl int, dls blob);
        create table files(base int, path text, first_chunk int, last_chunk int, primary key(base, path, first_chunk)) without rowid;
        create table words(term text, segment int, df int, bounds blob, primary key(term, segment)) without rowid;
        create table postings(term text, segment int, block_no int, first_chunk int, last_chunk int, doc_ids blob, tfs blob, dls blob, primary key(term, segment, block_no)) without rowid;
        begin").unwrap();
    let names = ["segments", "ranges", "dead", "files", "heavy", "light", "blocks"];
    let mut c: HashMap<&str, Copy> = names.iter().map(|&n| (n, Copy::new(out, n))).collect();

    // New numbers, segment by segment: old chunk -> (segment, number), a chunk of a changed file twice.
    let mut new: HashMap<i64, Vec<(usize, i32)>> = HashMap::new();
    let mut lengths: Vec<Vec<(i32, u32)>> = vec![vec![]; deltas + 1];
    let mut dead: HashMap<usize, (Vec<i32>, Vec<f32>)> = HashMap::new();
    let mut next_range = 0usize;
    let mut ranges_of = vec![];
    for s in 0..=deltas {
        let mut at = next_range * RANGE;
        let mut before = 0i64;
        for ((path, chunks), &p) in files.iter().zip(&pass) {
            if s > 0 && p != s { continue; }
            let first = at as i32 + 1;
            for &(old, dl) in chunks {
                at += 1;
                new.entry(old).or_default().push((s, at as i32));
                lengths[s].push((at as i32, dl));
                if s == 0 && p > 0 {
                    let d = dead.entry((at - 1) / RANGE).or_default();
                    d.0.push(((at - 1) % RANGE) as i32); d.1.push(dl as f32 + 1.0);
                }
            }
            let words: i64 = chunks.iter().map(|x| x.1 as i64).sum();
            c.get_mut("files").unwrap().row(&[&[(s == 0) as u8], path.as_bytes(), &first.to_be_bytes(), &(at as i32).to_be_bytes(), &before.to_be_bytes(), &(words as i32).to_be_bytes()]);
            before += words;
            sqlite.execute("insert into files values (?,?,?,?)", params![(s == 0) as i32, path, first, at as i32]).unwrap();
        }
        let last = if at == next_range * RANGE { next_range } else { (at - 1) / RANGE };
        c.get_mut("segments").unwrap().row(&[&(s as i32).to_be_bytes(), &(next_range as i32).to_be_bytes(), &(last as i32).to_be_bytes()]);
        sqlite.execute("insert into segments values (?,?,?)", params![s as i64, next_range as i64, last as i64]).unwrap();
        for no in next_range..=last {
            let held: Vec<u32> = lengths[s].iter().filter(|x| (x.0 as usize - 1) / RANGE == no).map(|x| x.1).collect();
            let mut v: Vec<u8> = vec![];
            v.extend((RANGE as i16).to_be_bytes()); v.extend(0i16.to_be_bytes());
            (0..RANGE).for_each(|i| v.extend(half(held.get(i).copied().unwrap_or(0)).to_be_bytes()));
            let sum: i64 = held.iter().map(|&x| x as i64).sum();
            c.get_mut("ranges").unwrap().row(&[&(no as i32).to_be_bytes(), &(held.len() as i32).to_be_bytes(), &sum.to_be_bytes(), &v]);
            let blob: Vec<u8> = held.iter().flat_map(|&x| (x as u16).to_le_bytes()).collect();
            sqlite.execute("insert into ranges values (?,?,?,?)", params![no as i64, held.len() as i64, sum, blob]).unwrap();
        }
        ranges_of.push((next_range, last - next_range + 1));
        next_range = last + 1;
    }
    for (no, (ix, v)) in &dead {
        let sum = v.iter().map(|&x| x as i64 - 1).sum::<i64>();
        c.get_mut("dead").unwrap().row(&[&(*no as i32).to_be_bytes(), &(ix.len() as i32).to_be_bytes(), &sum.to_be_bytes(), &sparse(ix, v)]);
        let mut blob = vec![0u8; RANGE * 2];
        ix.iter().zip(v).for_each(|(&i, &x)| blob[i as usize * 2..][..2].copy_from_slice(&(x as u16).to_le_bytes()));
        sqlite.execute("insert into dead values (?,?,?,?)", params![*no as i64, ix.len() as i64, sum, blob]).unwrap();
    }

    // The postings, word by word.
    let mut q = db.prepare("select term, doc_ids, tfs, dls from vfs_lex_postings order by term, block_no").unwrap();
    let mut rows = q.query([]).unwrap();
    let mut held: Vec<Vec<(i32, u32, u32)>> = vec![vec![]; deltas + 1];
    let mut word = String::new();
    let mut total = 0u64;
    let mut put = |word: &str, held: &mut Vec<Vec<(i32, u32, u32)>>| {
        for (s, list) in held.iter_mut().enumerate().filter(|(_, l)| !l.is_empty()) {
            list.sort_unstable();
            total += list.len() as u64;
            let seg = (s as i32).to_be_bytes();
            if list.len() as f64 <= few * ranges_of[s].1 as f64 {
                let (a, b): (Vec<i32>, Vec<i32>) = list.iter().map(|&(n, tf, dl)| (n, packed(tf, dl) as i32)).unzip();
                c.get_mut("light").unwrap().row(&[word.as_bytes(), &seg, &(list.len() as i32).to_be_bytes(), &array_i4(&a), &array_i4(&b)]);
            } else {
                for part in list.chunk_by(|x, y| (x.0 - 1) / RANGE as i32 == (y.0 - 1) / RANGE as i32) {
                    let no = (part[0].0 - 1) / RANGE as i32;
                    let (a, b): (Vec<i32>, Vec<f32>) = part.iter().map(|&(n, tf, dl)| ((n - 1) % RANGE as i32, packed(tf, dl) as f32)).unzip();
                    let top = b.iter().copied().fold(0.0, f32::max);
                    c.get_mut("heavy").unwrap().row(&[word.as_bytes(), &no.to_be_bytes(), &(part.len() as i32).to_be_bytes(), &top.to_be_bytes(), &sparse(&a, &b)]);
                }
            }
            let mut bounds = vec![];
            for (no, part) in list.chunks(BLOCK).enumerate() {
                let (mut ids, mut tfs, mut dls, mut last) = (vec![], vec![], vec![], 0);
                varint(&mut ids, part.len() as u64);
                for &(n, tf, dl) in part { varint(&mut ids, (n - last) as u64); last = n; varint(&mut tfs, tf as u64); varint(&mut dls, dl as u64); }
                let top = part.iter().map(|&(_, tf, dl)| packed(tf, dl) / 4096).max().unwrap();
                bounds.extend(part[0].0.to_le_bytes()); bounds.extend((top as u16).to_le_bytes());
                c.get_mut("blocks").unwrap().row(&[&(s as i32 + 1).to_be_bytes(), word.as_bytes(), &(no as i32).to_be_bytes(), &(part.len() as i32).to_be_bytes(), &ids, &tfs, &dls]);
                sqlite.prepare_cached("insert into postings values (?,?,?,?,?,?,?,?)").unwrap().execute(params![word, s as i64, no as i64, part[0].0, last, ids, tfs, dls]).unwrap();
            }
            sqlite.prepare_cached("insert into words values (?,?,?,?)").unwrap().execute(params![word, s as i64, list.len() as i64, bounds]).unwrap();
            list.clear();
        }
    };
    while let Some(r) = rows.next().unwrap() {
        let term: String = r.get(0).unwrap();
        if term != word { put(&word, &mut held); word = term; }
        let (ids, tfs, dls): (Vec<u8>, Vec<u8>, Vec<u8>) = (r.get(1).unwrap(), r.get(2).unwrap(), r.get(3).unwrap());
        let (mut i, mut j, mut k, mut id) = (0, 0, 0, 0u64);
        for _ in 0..read_varint(&ids, &mut i) {
            id += read_varint(&ids, &mut i);
            let (tf, dl) = (read_varint(&tfs, &mut j) as u32, read_varint(&dls, &mut k) as u32);
            for &(s, n) in new.get(&(id as i64)).into_iter().flatten() { held[s].push((n, tf, dl)); }
        }
    }
    put(&word, &mut held);
    sqlite.execute_batch("commit; analyze").unwrap();
    println!("{{\"files\": {}, \"changed\": {}, \"ranges\": {next_range}, \"postings\": {total}, \"rows\": {{{}}}}}", files.len(), pass.iter().filter(|&&p| p > 0).count(),
        names.iter().map(|n| format!("\"{n}\": {}", c[n].1)).collect::<Vec<_>>().join(", "));
    c.into_values().for_each(Copy::end);
}
