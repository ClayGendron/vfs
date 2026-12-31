//! Pressure harness: the real writer and the real search, over a stand-in for the four tables, held to a brute-force referee.
use ranker::{build::Build, search::Search};
use std::collections::BTreeMap;
use std::panic::{catch_unwind, AssertUnwindSafe};
#[derive(Clone)] pub struct Rng(u64);
impl Rng { fn n(&mut self) -> u64 { self.0 = self.0.wrapping_add(0x9E3779B97F4A7C15); let mut z = self.0; z = (z ^ (z >> 30)).wrapping_mul(0xBF58476D1CE4E5B9); z = (z ^ (z >> 27)).wrapping_mul(0x94D049BB133111EB); z ^ (z >> 31) }
  fn b(&mut self, m: u64) -> u64 { self.n() % m.max(1) } fn f(&mut self) -> f64 { (self.n() >> 11) as f64 / (1u64 << 53) as f64 } fn pick<'a, T>(&mut self, v: &'a [T]) -> &'a T { &v[self.b(v.len() as u64) as usize] } }
#[derive(Clone, Default)] pub struct Chunk { words: Vec<(u32, u32)>, dl: u32 }
#[derive(Clone)] pub struct File { path: String, chunks: Vec<Chunk>, dead: bool }
#[derive(Clone)] pub struct Segm { no: u32, first_range: u32, files: Vec<File> }
#[derive(Clone, Default)] pub struct Db { store: BTreeMap<i32, Vec<u8>>, words: BTreeMap<String, Vec<(i32, i32, Vec<u8>, Option<Vec<u8>>)>>, folders: BTreeMap<String, Vec<(i32, Vec<u8>)>>, info: Vec<u8>, files: Vec<(bool, String, u32, u32, u64, u32)>, stats: (i64, i64), dfs: BTreeMap<String, i64> }
fn half_of(d: u32) -> u16 { if d == 0 { return 0; } let e = 31 - d.leading_zeros() as i32; let m = (d as f64 / 2f64.powi(e) - 1.0) * 1024.0; let mut m = m.round_ties_even() as u32; let mut e = e; if m == 1024 { m = 0; e += 1; } if e + 15 >= 31 { return 31 << 10; } ((e + 15) as u16) << 10 | m as u16 }
struct Copy_ { b: Vec<u8> }
impl Copy_ { fn new() -> Self { let mut b = b"PGCOPY\n\xff\r\n\0".to_vec(); b.extend([0u8; 8]); Copy_ { b } } fn row(&mut self, f: &[&[u8]]) { self.b.extend((f.len() as i16).to_be_bytes()); for x in f { self.b.extend((x.len() as i32).to_be_bytes()); self.b.extend_from_slice(x); } } fn end(mut self) -> Vec<u8> { self.b.extend((-1i16).to_be_bytes()); self.b } }
fn rows(b: &[u8]) -> Vec<Vec<Option<Vec<u8>>>> { let mut at = 19; let mut o = vec![]; while at + 2 <= b.len() { let n = i16::from_be_bytes([b[at], b[at + 1]]); at += 2; if n < 0 { break; } let mut r = vec![]; for _ in 0..n { let l = i32::from_be_bytes(b[at..at + 4].try_into().unwrap()); at += 4; if l < 0 { r.push(None); } else { r.push(Some(b[at..at + l as usize].to_vec())); at += l as usize; } } o.push(r); } o }
fn sparse(dim: i32, v: &[(u32, f32)]) -> Vec<u8> { let mut b = vec![]; b.extend(dim.to_be_bytes()); b.extend((v.len() as i32).to_be_bytes()); b.extend([0u8; 4]); for x in v { b.extend(x.0.to_be_bytes()); } for x in v { b.extend(x.1.to_be_bytes()); } b }
fn ints(v: &[u32]) -> Vec<u8> { let mut b = vec![]; for x in [1i32, 0, 23, v.len() as i32, 1] { b.extend(x.to_be_bytes()); } for x in v { b.extend(4i32.to_be_bytes()); b.extend(x.to_be_bytes()); } b }
pub fn term(t: u32) -> String { format!("t{t:05}") }
/// Every chunk of a segment with its number.
fn numbered(s: &Segm) -> Vec<(u32, &Chunk, bool)> { let mut c = s.first_range as u64 * 16000 + 1; let mut o = vec![]; for f in &s.files { for k in &f.chunks { o.push((c as u32, k, f.dead)); c += 1; } } o }
fn mean(segs: &[Segm]) -> (i64, i64) { let (mut n, mut t) = (0, 0); for s in segs { for f in &s.files { if !f.dead { n += f.chunks.len() as i64; t += f.chunks.iter().map(|c| c.dl as i64).sum::<i64>(); } } } (n, t) }
fn streams(s: &Segm) -> [Vec<u8>; 3] {
  let all = numbered(s); let mut o = [Copy_::new(), Copy_::new(), Copy_::new()];
  for (i, r) in all.chunks(16000).enumerate() { let mut v = vec![0u8; 4]; for x in r { v.extend(half_of(x.1.dl).to_be_bytes()); } o[0].row(&[&(s.first_range + i as u32).to_be_bytes(), &(r.len() as i32).to_be_bytes(), &v]); }
  let mut p: BTreeMap<u32, Vec<(u32, u32)>> = Default::default(); for (c, k, _) in &all { for &(t, tf) in &k.words { p.entry(t).or_default().push((*c, tf)); } }
  for (t, v) in &p { if v.len() > 64 { for r in v.chunk_by(|a, b| (a.0 - 1) / 16000 == (b.0 - 1) / 16000) { let no = (r[0].0 - 1) / 16000; let h: Vec<(u32, f32)> = r.iter().map(|x| ((x.0 - 1) % 16000, (4096 * 7 + x.1.min(4095)) as f32)).collect(); o[1].row(&[term(*t).as_bytes(), &no.to_be_bytes(), &sparse(16000, &h)]); } }
    else { o[2].row(&[term(*t).as_bytes(), &s.no.to_be_bytes(), &ints(&v.iter().map(|x| x.0).collect::<Vec<_>>()), &ints(&v.iter().map(|x| 4096 * 7 + x.1.min(4095)).collect::<Vec<_>>())]); } }
  let [a, b, c] = o; [a.end(), b.end(), c.end()] }
fn dead_stream(segs: &[Segm]) -> Vec<u8> { let mut by: BTreeMap<u32, Vec<(u32, f32)>> = Default::default(); for s in segs { for (c, k, d) in numbered(s) { if d { by.entry((c - 1) / 16000).or_default().push(((c - 1) % 16000, k.dl as f32 + 1.0)); } } } let mut o = Copy_::new(); for (r, v) in by { o.row(&[&r.to_be_bytes(), &sparse(16000, &v)]); } o.end() }
fn file_stream(s: &Segm) -> (Vec<u8>, Vec<(bool, String, u32, u32, u64, u32)>) { let mut c = (s.first_range as u64 * 16000 + 1) as u32; let mut wb = 0u64; let mut o = Copy_::new(); let mut v = vec![]; for f in &s.files { let w: u32 = f.chunks.iter().map(|k| k.dl).sum(); let l = c.wrapping_add(f.chunks.len() as u32).wrapping_sub(1); if !f.chunks.is_empty() { o.row(&[f.path.as_bytes(), &c.to_be_bytes(), &l.to_be_bytes(), &wb.to_be_bytes(), &w.to_be_bytes()]); v.push((s.no == 0, f.path.clone(), c, l, wb, w)); } wb += w as u64; c = l.wrapping_add(1); } (o.end(), v) }
fn take(db: &mut Db, b: &Build) { for r in rows(&b.store.buf) { db.store.insert(i32::from_be_bytes(r[0].clone().unwrap().try_into().unwrap()), r[1].clone().unwrap()); }
  let i4 = |x: &Option<Vec<u8>>| i32::from_be_bytes(x.clone().unwrap().try_into().unwrap());
  for r in rows(&b.words.buf) { db.words.entry(String::from_utf8(r[0].clone().unwrap()).unwrap()).or_default().push((i4(&r[1]), i4(&r[2]), r[3].clone().unwrap(), r[4].clone())); }
  for r in rows(&b.folders.buf) { db.folders.entry(String::from_utf8(r[0].clone().unwrap()).unwrap()).or_default().push((i4(&r[1]), r[2].clone().unwrap())); } }
pub fn build(segs: &[Segm], tiers_from: usize) -> Db {
  let mut db = Db::default(); let mut done: Vec<Segm> = vec![];
  for (i, s) in segs.iter().enumerate() {
    let n: usize = s.files.iter().map(|f| f.chunks.len()).sum(); let last = s.first_range + (n.max(1) as u32 - 1) / 16000; done.push(s.clone()); let (c, t) = mean(&done);
    let mut b = Build::new(t as f64 / c.max(1) as f64, tiers_from, &[s.no, s.first_range, last]);
    if i > 0 { let g: std::collections::BTreeSet<u32> = done.iter().flat_map(|s| numbered(s).into_iter().filter(|x| x.2).map(|x| (x.0 - 1) >> 18)).collect(); let page = db.store.keys().last().map_or(0, |p| p + 1) as u32; let info = db.info.clone(); b.resume(&info, page, &g.into_iter().collect::<Vec<_>>()); }
    let [a, h, l] = streams(s); b.feed(0, &a); b.end(0); b.feed(1, &dead_stream(&done)); b.end(1); b.feed(2, &h); b.end(2); b.feed(3, &l); b.end(3); let (f, v) = file_stream(s); b.feed(4, &f); b.end(4); db.info = b.finish(); take(&mut db, &b); db.files.extend(v);
  }
  db.stats = mean(segs); for s in segs { for f in &s.files { if !f.dead { for k in &f.chunks { for w in &k.words { *db.dfs.entry(term(w.0)).or_default() += 1; } } } } } db }
fn texts(b: &[u8]) -> Vec<Vec<u8>> { let mut at = 20; let mut o = vec![]; while at < b.len() { let l = i32::from_be_bytes(b[at..at + 4].try_into().unwrap()) as usize; o.push(b[at + 4..at + 4 + l].to_vec()); at += 4 + l; } o }
fn nums(b: &[u8]) -> Vec<i32> { b.get(20..).unwrap_or(&[]).chunks(8).map(|x| i32::from_be_bytes(x[4..8].try_into().unwrap())).collect() }
impl Db {
  fn open(&self, s: &mut Search) { let p = s.params.clone(); let terms = texts(&p[0]); let all = p[1][0] == 1; let mut a = vec![]; a.extend(self.stats.0.to_be_bytes()); a.extend(self.stats.1.to_be_bytes()); for t in &terms { a.extend(self.dfs.get(std::str::from_utf8(t).unwrap()).copied().unwrap_or(0).to_be_bytes()); } s.feed(0, &a); s.feed(1, &self.info);
    let mut h = vec![]; for (o, t) in terms.iter().enumerate() { for w in self.words.get(std::str::from_utf8(t).unwrap()).into_iter().flatten() { let e = vec![]; let ti = if all { w.3.as_ref().unwrap_or(&e) } else { &e }; for x in [o as i32 + 1, w.0, w.2.len() as i32, ti.len() as i32] { h.extend(x.to_be_bytes()); } h.extend(&w.2); h.extend(ti); } } if !h.is_empty() { s.feed(2, &h); }
    if all { return; } let mut pl = vec![]; let fo = texts(&p[2]); let set: std::collections::BTreeSet<_> = fo.iter().collect(); for f in set { for x in self.folders.get(std::str::from_utf8(f).unwrap()).into_iter().flatten() { pl.extend(&x.1); } } if !pl.is_empty() { s.feed(3, &pl); }
    let (files, lo, hi) = (texts(&p[3]), texts(&p[4]), texts(&p[5])); if files.len() + lo.len() == 0 { return; } let mut v: Vec<(u64, u64, u64)> = vec![]; let fs: std::collections::BTreeSet<_> = files.iter().collect();
    for f in &self.files { if fs.contains(&f.1.as_bytes().to_vec()) { v.push(((f.2 as u64) << 32 | f.3 as u64, f.4, f.5 as u64)); } }
    for (l, h) in lo.iter().zip(&hi) { let mut b: Vec<_> = self.files.iter().filter(|f| f.0 && f.1.as_bytes() >= &l[..] && f.1.as_bytes() < &h[..]).collect(); b.sort_by(|x, y| (&x.1, x.2).cmp(&(&y.1, y.2))); if !b.is_empty() { let (x, y) = (b[0], b[b.len() - 1]); v.push(((x.2 as u64) << 32 | y.3 as u64, x.4, y.4 + y.5 as u64 - x.4)); } for f in &self.files { if !f.0 && f.1.as_bytes() >= &l[..] && f.1.as_bytes() < &h[..] { v.push(((f.2 as u64) << 32 | f.3 as u64, f.4, f.5 as u64)); } } }
    if !v.is_empty() { let arr = |f: &dyn Fn(&(u64, u64, u64)) -> u64| { let mut b = vec![0u8; 20]; for x in &v { b.extend(8i32.to_be_bytes()); b.extend(f(x).to_be_bytes()); } b }; s.feed(4, &arr(&|x| x.0)); s.feed(5, &arr(&|x| x.1)); s.feed(6, &arr(&|x| x.2)); } }
  fn read(&self, s: &mut Search) -> usize { let p: Vec<Vec<i32>> = s.params[..6].iter().map(|x| nums(x)).collect(); let mut n = 0; for (a, b) in p[4].iter().zip(&p[5]) { let mut o = vec![]; let mut some = false; for i in *a..=*b { let i = i as usize; if let Some(d) = self.store.get(&p[0][i - 1]) { some = true; for j in p[1][i - 1]..p[1][i] { let (x, l) = (p[2][j as usize - 1] as usize - 1, p[3][j as usize - 1] as usize); if x < d.len() { o.extend(&d[x..(x + l).min(d.len())]); } } } } n += o.len(); if some { s.feed(0, &o); } } n }
  fn wide(&self, s: &mut Search) { let mut h = vec![]; for (o, t) in texts(&s.params[6]).iter().enumerate() { for w in self.words.get(std::str::from_utf8(t).unwrap()).into_iter().flatten() { if let Some(t) = &w.3 { for x in [o as i32 + 1, w.0, t.len() as i32] { h.extend(x.to_be_bytes()); } h.extend(t); } } } if !h.is_empty() { s.feed(1, &h); } }
}
pub struct Got { pub out: Vec<(i64, i64)>, pub trips: usize, pub bytes: usize, pub notes: String }
/// `dbs`: which state answers trip 0, 1, 2, ... (the last one from there on).
pub fn ask(dbs: &[&Db], terms: &[String], k: usize, flags: u32, lo: &[String], hi: &[String]) -> Got { let v = |x: &[String]| x.iter().map(|s| s.as_bytes().to_vec()).collect::<Vec<_>>(); let mut s = Search::new(terms.to_vec(), k, flags, v(lo), v(hi)); let (mut trips, mut bytes) = (0, 0);
  loop { let db = dbs[trips.min(dbs.len() - 1)]; match s.asking() { 0 => break, 1 => db.open(&mut s), 3 => { bytes += db.read(&mut s); db.wide(&mut s); } _ => { bytes += db.read(&mut s); } } trips += 1; s.end(); }
  Got { out: s.out.chunks(16).map(|x| (i64::from_le_bytes(x[..8].try_into().unwrap()), i64::from_le_bytes(x[8..].try_into().unwrap()))).collect(), trips, bytes, notes: s.notes } }
fn dlq(d: u32) -> f64 { let h = half_of(d); let (s, m) = (((h >> 10) & 31) as i32, (h & 1023) as f64); if s == 0 { 0.0 } else { ((1.0 + m / 1024.0) * 2f64.powi(s - 15)).round() } }
pub fn referee(segs: &[Segm], terms: &[String], k: usize, everything: bool, corpus: bool, lo: &[String], hi: &[String]) -> Vec<(i64, i64)> {
  let mut all = vec![]; for s in segs { let mut c = s.first_range as i64 * 16000 + 1; for f in &s.files { let see = !f.dead && (everything || lo.iter().zip(hi).any(|(l, h)| f.path >= *l && f.path < *h)); for k in &f.chunks { if !f.dead && (see || corpus) { all.push((c, k, see)); } c += 1; } } }
  let n = all.len() as f64; if n == 0.0 { return vec![]; } let avg = all.iter().map(|x| x.1.dl as i64).sum::<i64>() as f64 / n; let ids: Vec<Option<u32>> = terms.iter().map(|t| t[1..].parse().ok()).collect(); let mut df = vec![0f64; ids.len()]; for (_, k, _) in &all { for (i, t) in ids.iter().enumerate() { if k.words.iter().any(|w| Some(w.0) == *t) { df[i] += 1.0; } } }
  let idf: Vec<f64> = df.iter().map(|&d| if d == 0.0 { 0.0 } else { ((1.0 + (n - d + 0.5) / (d + 0.5)).ln() * 1048576.0 + 0.5).floor().max(1.0) / 1048576.0 }).collect();
  let mut o = vec![]; for (c, k, see) in &all { if !see { continue; } let mut s = 0i64; let mut hit = false; for (i, t) in ids.iter().enumerate() { if let Some(w) = k.words.iter().find(|w| Some(w.0) == *t) { hit = true; let tf = w.1 as f64; s += (idf[i] * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dlq(k.dl) / avg)) * 4294967296.0 + 0.5).floor() as i64; } } if hit { o.push((*c, s)); } }
  o.sort_by_key(|x| (-x.1, x.0)); o.truncate(k); o }
/// A corpus: `n` chunks of base, `passes` partial ones, words of many densities, and a share of dead files.
pub fn corpus(r: &mut Rng, n: usize, passes: usize, nterms: usize, flat: bool) -> Vec<Segm> {
  let dens: Vec<f64> = (0..nterms).map(|i| if i % 5 == 0 { 0.2 + 0.7 * r.f() } else if i % 5 == 1 { 0.03 * r.f() } else { r.f().powi(6) }).collect(); let dead = *r.pick(&[0.0, 0.0, 0.05, 0.5, 1.0]); let mut out = vec![]; let mut range = 0u32; let names = ["a", "a-b", "a.b", "b", "ab", "c", "~", "é"];
  for p in 0..=passes { let m = if p == 0 { n } else { 1 + r.b(n as u64 / 10 + 40) as usize }; let mut paths: Vec<String> = vec![]; let mut left = m as i64; let mut files = vec![];
    while left > 0 { let d = r.b(4); let mut s = String::new(); for _ in 0..d { s += "/"; s += r.pick(&names); } s += &format!("/f{}", r.b(1 << 40)); if !s.starts_with('/') { s = format!("/{s}"); } paths.push(s); left -= 1 + r.b(20) as i64; } paths.sort(); paths.dedup();
    let kill = if p < passes || r.b(3) == 0 { dead } else { 0.0 };
    let mut made = 0; let np = paths.len(); for (i, path) in paths.into_iter().enumerate() { let c = if i + 1 == np { m - made } else { ((r.b(20) + 1) as usize).min(m - made) }; made += c; let chunks = (0..c).map(|_| { let words: Vec<(u32, u32)> = dens.iter().enumerate().filter_map(|(i, &d)| if r.f() < d { Some((i as u32, if flat { 1 } else if r.b(200) == 0 { 1 + r.b(5000) as u32 } else { 1 + (r.f().powi(4) * 30.0) as u32 })) } else { None }).collect(); let extra = if flat { 100 } else { r.b(1500) as u32 }; let dl = if flat { 100 } else if r.b(50) == 0 && words.is_empty() { 0 } else { words.iter().map(|w| w.1).sum::<u32>() / 3 + extra }; Chunk { words: words.into_iter().map(|w| (w.0, w.1.min(4095))).collect(), dl: dlq(dl) as u32 } }).collect(); files.push(File { path, chunks, dead: r.f() < kill }); }
    out.push(Segm { no: p as u32, first_range: range, files }); range += (m as u32 - 1) / 16000 + 1 + if r.b(4) == 0 { r.b(40) as u32 } else { 0 }; }
  out }
pub fn grants(r: &mut Rng, segs: &[Segm]) -> (Vec<String>, Vec<String>) { let paths: Vec<&String> = segs.iter().flat_map(|s| s.files.iter().map(|f| &f.path)).collect(); let (mut lo, mut hi) = (vec![], vec![]); for _ in 0..*r.pick(&[1, 1, 2, 5, 30, 300]) { let p = *r.pick(&paths); let q = *r.pick(&paths); let (a, b) = match r.b(8) { 0 => (p.clone(), format!("{p}\x01")), 1 | 2 => { let v: Vec<usize> = p.char_indices().filter(|x| x.1 == '/').map(|x| x.0).collect(); let c = *r.pick(&v); (format!("{}/", &p[..c]), format!("{}0", &p[..c])) } 3 => (p.min(q).clone(), p.max(q).clone()), 4 => (p.max(q).clone(), p.min(q).clone()), 5 => (p.clone(), p.clone()), 6 => (String::from("/"), p.clone()), _ => (p.clone(), String::from("/~")) }; lo.push(a); hi.push(b); if r.b(5) == 0 { let i = r.b(lo.len() as u64) as usize; lo.push(lo[i].clone()); hi.push(hi[i].clone()); } } (lo, hi) }
fn quiet<T>(f: impl FnOnce() -> T) -> Result<T, String> { catch_unwind(AssertUnwindSafe(f)).map_err(|e| e.downcast_ref::<String>().cloned().or(e.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default()) }
mod modes { include!("../../modes.rs"); }
fn main() { modes::main() }
