//! The writer: postings, lengths and dead numbers come in as COPY streams, and rows of the design's own tables go out as COPY streams.
use crate::codec::*;
use std::collections::BTreeMap;

pub const PAGE: u64 = 8000;            // the bytes of the store one row holds, so a row fills a page
pub const BLOCK: usize = 64;           // postings a block
pub const SUPER: usize = 4096;         // postings a superblock, which starts with its own list of blocks
pub const STRIPE: u32 = 17;            // bits of a chunk number inside a stripe of the tiers
pub const GRID: u32 = 18;              // bits of a chunk number inside one list of dead numbers
pub const INLINE: usize = 128;         // a word of no more postings in a segment stands in its own row
const FINEST: f64 = 1024.0;
const SHARES: [f64; 12] = [0.01, 0.02, 0.04, 0.07, 0.11, 0.16, 0.22, 0.30, 0.40, 0.55, 0.75, 1.0];

/// How near a posting is to the most a word can give, under one average length.
#[inline(always)]
pub fn near(tf: f64, dl: f64, avg: f64) -> f64 { tf / (tf + 0.3 + 0.9 * dl / avg) }

#[derive(Default)]
pub struct Rows { buf: Vec<u8>, at: usize, begun: bool }
impl Rows {
    pub fn feed(&mut self, b: &[u8]) { self.buf.drain(..self.at); self.at = 0; self.buf.extend_from_slice(b); }
    /// The next whole row, as the places of its fields.
    pub fn next(&mut self) -> Option<Vec<(usize, usize)>> {
        let b = &self.buf;
        if !self.begun { if b.len() < 19 { return None; } self.at = 19; self.begun = true; }
        let mut p = self.at;
        if p + 2 > b.len() { return None; }
        let n = i16::from_be_bytes([b[p], b[p + 1]]); p += 2;
        if n < 0 { return None; }
        let mut out = Vec::with_capacity(n as usize);
        for _ in 0..n {
            if p + 4 > b.len() { return None; }
            let l = i32::from_be_bytes(b[p..p + 4].try_into().unwrap()).max(0) as usize; p += 4;
            if p + l > b.len() { return None; }
            out.push((p, p + l)); p += l;
        }
        self.at = p; Some(out)
    }
    pub fn field(&self, f: (usize, usize)) -> &[u8] { &self.buf[f.0..f.1] }
}
pub fn be32(b: &[u8]) -> u32 { u32::from_be_bytes(b[..4].try_into().unwrap()) }
pub fn be64(b: &[u8]) -> u64 { u64::from_be_bytes(b[..8].try_into().unwrap()) }
fn half(h: u16) -> u16 {
    let (s, m) = (((h >> 10) & 31) as i32, (h & 1023) as f64);
    if s == 0 { 0 } else { ((1.0 + m / 1024.0) * 2f64.powi(s - 15)).round() as u16 }
}

fn classes(edges: &[u32; 9]) -> Vec<u8> { (0..65536u32).map(|d| (edges[1..8].iter().filter(|&&e| e <= d).count()) as u8).collect() }

/// Rows of a table on their way out.
pub struct Out { pub buf: Vec<u8> }
impl Default for Out { fn default() -> Self { let mut buf = b"PGCOPY\n\xff\r\n\0".to_vec(); buf.extend([0u8; 8]); Out { buf } } }
impl Out {
    fn row(&mut self, fields: &[Option<&[u8]>]) {
        self.buf.extend((fields.len() as i16).to_be_bytes());
        for f in fields { match f { Some(b) => { self.buf.extend((b.len() as i32).to_be_bytes()); self.buf.extend_from_slice(b); } None => self.buf.extend((-1i32).to_be_bytes()) } }
    }
}

#[derive(Clone, Copy)]
pub struct Posting { pub chunk: u32, pub tf: u16, pub dl: u16 }
pub struct Seg { pub no: u32, pub first: u32, pub last: u32, pub first_range: u32, pub last_range: u32, pub lens: u64 }

pub struct Build {
    avg: f64, tiers_from: usize, pub segs: Vec<Seg>, edges: [u32; 9], class: Vec<u8>, lens: BTreeMap<u32, Vec<u16>>, gone: Vec<(u32, u32, u64)>,
    grid: (u32, Vec<u32>, Vec<u16>), rows: Rows, stream: Vec<u8>, base: u64, term: Vec<u8>, seg: usize, list: Vec<Posting>,
    pub store: Out, pub words: Out, pub folders: Out, stack: Vec<(Vec<u8>, u32, u32, u64, u64)>, folder_seg: u32,
    /// Of a pass: the dead lists it writes again. Nothing else that stands is written.
    only: Option<Vec<u32>>, old: Vec<Seg>,
    /// Leaves out the tiers that only the exact ranking reads, or says how many bytes they are.
    pub only_strong: bool, pub tier_bytes: u64,
}
impl Build {
    pub fn new(avg: f64, tiers_from: usize, segs: &[u32]) -> Self {
        let segs = segs.chunks(3).map(|s| Seg { no: s[0], first: s[1] * 16000 + 1, last: 0, first_range: s[1], last_range: s[2], lens: 0 }).collect();
        Build { avg, tiers_from, segs, edges: [0; 9], class: vec![], lens: BTreeMap::new(), gone: vec![], grid: (u32::MAX, vec![], vec![]), rows: Rows::default(), stream: vec![], base: 0, term: vec![], seg: 0, list: vec![],
            store: Out::default(), words: Out::default(), folders: Out::default(), stack: vec![], folder_seg: u32::MAX, only: None, old: vec![], only_strong: false, tier_bytes: 0 }
    }
    /// Goes on after what stands: `info` as `finish` gave it, the first free page, and the grids where a number has died since.
    pub fn resume(&mut self, info: &[u8], page: u32, grids: &[u32]) {
        let u32_at = |i: usize| u32::from_le_bytes(info[i..i + 4].try_into().unwrap()); let u64_at = |i: usize| u64::from_le_bytes(info[i..i + 8].try_into().unwrap());
        let n = u32_at(0) as usize; let mut at = 4;
        for _ in 0..n { self.old.push(Seg { no: u32_at(at), first: u32_at(at + 4), last: u32_at(at + 8), first_range: 0, last_range: 0, lens: u64_at(at + 12) }); at += 20; }
        for i in 0..9 { self.edges[i] = u32_at(at); at += 4; } self.class = classes(&self.edges);
        let n = u32_at(at) as usize; at += 4; for _ in 0..n { if !grids.contains(&u32_at(at)) { self.gone.push((u32_at(at), u32_at(at + 4), u64_at(at + 8))); } at += 16; }
        self.base = page as u64 * PAGE; self.only = Some(grids.to_vec());
    }
    fn put(&mut self, b: &[u8]) -> u64 {
        let at = self.base + self.stream.len() as u64;
        self.stream.extend_from_slice(b);
        let whole = self.stream.len() / PAGE as usize;
        for i in 0..whole { let no = (self.base / PAGE) as i32 + i as i32; self.store.row(&[Some(&no.to_be_bytes()), Some(&self.stream[i * PAGE as usize..(i + 1) * PAGE as usize])]); }
        self.stream.drain(..whole * PAGE as usize); self.base += whole as u64 * PAGE;
        at
    }
    fn seg_of(&self, chunk: u32) -> usize { let r = (chunk - 1) / 16000; self.segs.partition_point(|s| s.first_range <= r) - 1 }
    pub fn feed(&mut self, what: u32, b: &[u8]) {
        self.rows.feed(b);
        while let Some(f) = self.rows.next() {
            let get = |i: usize| self.rows.field(f[i]);
            match what {
                0 => { // range_no, n, dls
                    let (r, n) = (be32(get(0)), be32(get(1)) as usize);
                    let v: Vec<u16> = get(2)[4..].chunks(2).take(n).map(|x| half(u16::from_be_bytes([x[0], x[1]]))).collect();
                    let b: Vec<u8> = v.iter().flat_map(|d| d.to_le_bytes()).collect(); let a = self.put(&b); let s = self.seg_of(r * 16000 + 1); let s = &mut self.segs[s];
                    if s.last == 0 { s.lens = a; s.last = s.first - 1; } s.last += n as u32;
                    self.lens.insert(r, v);
                }
                1 => { // range_no, held: the dead, each with its length plus one
                    let (r, h) = (be32(get(0)), get(1)); let n = be32(&h[4..]) as usize;
                    let got: Vec<(u32, u16)> = (0..n).map(|i| (r * 16000 + 1 + be32(&h[12 + 4 * i..]), f32::from_be_bytes(h[12 + 4 * n + 4 * i..][..4].try_into().unwrap()) as u16 - 1)).collect();
                    for (c, dl) in got { if self.only.as_ref().is_some_and(|g| !g.contains(&((c - 1) >> GRID))) { continue; } if (c - 1) >> GRID != self.grid.0 { self.end_grid(); self.grid.0 = (c - 1) >> GRID; } self.grid.1.push((c - 1) & ((1 << GRID) - 1)); self.grid.2.push(dl); }
                }
                2 => { // term, range_no, held
                    let (r, h) = (be32(get(1)), get(2)); let n = be32(&h[4..]) as usize; let seg = self.seg_of(r * 16000 + 1);
                    let term = get(0).to_vec(); let dls = &self.lens[&r];
                    let got: Vec<Posting> = (0..n).map(|i| { let p = be32(&h[12 + 4 * i..]); Posting { chunk: r * 16000 + 1 + p, tf: (f32::from_be_bytes(h[12 + 4 * n + 4 * i..][..4].try_into().unwrap()) as u32 & 4095) as u16, dl: dls[p as usize] } }).collect();
                    if term != self.term || seg != self.seg { self.end_term(); self.term = term; self.seg = seg; }
                    self.list.extend(got);
                }
                3 => { // term, segment, chunks, packed
                    let (c, p) = (get(2), get(3)); let n = (c.len() - 20) / 8;
                    let mut got: Vec<Posting> = (0..n).map(|i| { let chunk = be32(&c[24 + 8 * i..]); Posting { chunk, tf: (be32(&p[24 + 8 * i..]) & 4095) as u16, dl: self.lens[&((chunk - 1) / 16000)][((chunk - 1) % 16000) as usize] } }).collect();
                    got.sort_by_key(|x| x.chunk);
                    let term = get(0).to_vec(); let seg = self.seg_of(got[0].chunk);
                    self.end_term(); self.term = term; self.seg = seg; self.list = got;
                }
                _ => { // path, first_chunk, last_chunk, words_before, words: files in chunk order
                    let (path, first, last, wb, w) = (get(0).to_vec(), be32(get(1)), be32(get(2)), be64(get(3)), be32(get(4)));
                    self.file(&path, first, last, wb, wb + w as u64);
                }
            }
        }
    }
    /// The lengths of every chunk, straight from memory in place of a stream.
    pub fn lengths(&mut self, all: &[u16]) {
        for (r, v) in all.chunks(16000).enumerate() { let b: Vec<u8> = v.iter().flat_map(|d| d.to_le_bytes()).collect(); let a = self.put(&b); let s = self.seg_of(r as u32 * 16000 + 1); let s = &mut self.segs[s]; if s.last == 0 { s.lens = a; s.last = s.first - 1; } s.last += v.len() as u32; self.lens.insert(r as u32, v.to_vec()); }
        self.end(0);
    }
    /// One word's postings, straight from memory: a list in each segment that holds it.
    pub fn list(&mut self, term: &str, mut list: Vec<Posting>) {
        for s in 1..self.segs.len() { let at = list.partition_point(|p| p.chunk < self.segs[s].first); let rest = list.split_off(at); self.term = term.as_bytes().to_vec(); self.seg = s - 1; self.list = std::mem::replace(&mut list, rest); self.end_term(); }
        self.term = term.as_bytes().to_vec(); self.seg = self.segs.len() - 1; self.list = list; self.end_term();
    }
    /// A stream has ended: whatever it left open is written.
    pub fn end(&mut self, what: u32) {
        match what {
            0 => {
                if self.only.is_none() {
                // Eight classes of length, equal steps in what one occurrence is worth, between the shortest and the longest chunk but a thousandth.
                let mut by = vec![0u64; 65536]; for v in self.lens.values() { for &d in v { by[d as usize] += 1; } }
                let all: u64 = by.iter().sum(); let at = |share: f64| { let mut sum = 0; by.iter().position(|&n| { sum += n; sum as f64 >= share * all as f64 }).unwrap_or(0) as f64 };
                let (most, least) = (near(1.0, at(0.001), self.avg), near(1.0, at(0.999), self.avg)); self.edges = [65536; 9]; self.edges[0] = 0;
                for i in 1..8 { let w = most - (most - least) * i as f64 / 8.0; self.edges[i] = ((self.avg * (1.0 / w - 1.3) / 0.9).ceil() as u32).clamp(self.edges[i - 1] + 1, 65535); }
                self.class = classes(&self.edges);
                }
                let here = self.base + self.stream.len() as u64; for s in &mut self.segs { if s.last == 0 { s.last = s.first - 1; s.lens = here; } }
            }
            1 => self.end_grid(),
            2 | 3 => { self.end_term(); self.term.clear(); }
            _ => self.close(&[]),
        }
        self.rows = Rows::default();
    }
    pub fn finish(&mut self) -> Vec<u8> {
        if !self.stream.is_empty() { let no = (self.base / PAGE) as i32; let last = std::mem::take(&mut self.stream); self.store.row(&[Some(&no.to_be_bytes()), Some(&last)]); }
        self.segs.append(&mut self.old); self.segs.sort_by_key(|s| s.first); self.gone.sort_unstable();
        let mut m = vec![]; m.extend((self.segs.len() as u32).to_le_bytes());
        for s in &self.segs { for x in [s.no, s.first, s.last] { m.extend(x.to_le_bytes()); } m.extend(s.lens.to_le_bytes()); }
        for e in self.edges { m.extend(e.to_le_bytes()); }
        m.extend((self.gone.len() as u32).to_le_bytes());
        for (g, n, a) in &self.gone { m.extend(g.to_le_bytes()); m.extend(n.to_le_bytes()); m.extend(a.to_le_bytes()); }
        m
    }
    fn end_grid(&mut self) {
        let (g, ids, lens) = std::mem::replace(&mut self.grid, (u32::MAX, vec![], vec![]));
        if ids.is_empty() { return; }
        let mut b = vec![]; ef_put(&mut b, &ids, 1 << GRID); b.extend(lens.iter().flat_map(|d| d.to_le_bytes()));
        let at = self.put(&b); self.gone.push((g, ids.len() as u32, at));
    }
    fn end_term(&mut self) {
        let list = std::mem::take(&mut self.list);
        if list.is_empty() { return; }
        let mut head = vec![]; let (mut tdir, mut strong) = (None, None);
        if list.len() <= INLINE {
            head.push(0); put_var(&mut head, list.len() as u32); let mut at = 0;
            for p in &list { put_var(&mut head, p.chunk - at); put_var(&mut head, p.tf as u32); put_var(&mut head, p.dl as u32); at = p.chunk; }
        } else {
            let q: Vec<u16> = list.iter().map(|p| (near(p.tf as f64, p.dl as f64, self.avg) * 65535.0) as u16).collect();
            let df = list.len(); let (first, last) = (list[0].chunk, list[df - 1].chunk);
            // The postings in chunk order: blocks of 64, and a list of blocks before every 64 of them.
            let (mut supers, mut end, mut d_addr) = (vec![], 0u32, None);
            for (i, s) in list.chunks(SUPER).enumerate() {
                let next_super = list.get((i + 1) * SUPER).map_or(last + 1, |p| p.chunk);
                let (mut dir, mut body) = (vec![], vec![]); let mut before = s[0].chunk;
                for (j, b) in s.chunks(BLOCK).enumerate() {
                    let next = s.get((j + 1) * BLOCK).map_or(next_super, |p| p.chunk);
                    // A count that does not fit beside its length's class stands behind the codes, in the width that makes the block smallest.
                    let size = |c: u32| b.len() as u32 * (3 + c) + b.iter().filter(|p| p.tf as u32 >= (1 << c) - 1).map(|p| if p.tf < 128 { 8 } else { 16 }).sum::<u32>();
                    let c = (1..=5).min_by_key(|&c| size(c)).unwrap(); let (w, cap) = (3 + c, (1u32 << c) - 1);
                    let start = body.len(); body.extend([w as u8, 0]);
                    ef_put(&mut body, &b.iter().map(|p| p.chunk - b[0].chunk).collect::<Vec<_>>(), next - b[0].chunk);
                    let at = body.len(); body.resize(at + (b.len() * w as usize + 7) / 8, 0);
                    for (x, p) in b.iter().enumerate() { put_bits(&mut body[at..], x * w as usize, (p.tf as u32).min(cap) << 3 | self.class[p.dl as usize] as u32, w); }
                    let esc = body.len(); for p in b { if p.tf as u32 >= cap { put_var(&mut body, p.tf as u32); } }
                    put_var(&mut dir, b[0].chunk - before); before = b[0].chunk;
                    body[start + 1] = (body.len() - esc) as u8; put_var(&mut dir, (body.len() - start) as u32);
                }
                supers.push((s[0].chunk, end, dir.len() as u16)); end += (dir.len() + body.len()) as u32; let a = self.put(&dir); d_addr.get_or_insert(a); self.put(&body);
            }
            let d_addr = d_addr.unwrap();
            // The best postings, best first, whole.
            let h_n = df.min(8192).min((df / 16).max(256));
            let mut by = vec![0u32; 65536]; for &x in &q { by[x as usize] += 1; }
            let (mut least, mut held) = (65535, by[65535] as usize); while held < h_n { least -= 1; held += by[least] as usize; }
            let mut best: Vec<u32> = (0..df as u32).filter(|&i| q[i as usize] as usize >= least).collect();
            best.sort_by(|&a, &b| q[b as usize].cmp(&q[a as usize]).then(a.cmp(&b))); best.truncate(h_n);
            let mut h = vec![]; for &i in &best { let p = list[i as usize]; h.extend(p.chunk.to_le_bytes()); h.extend(p.tf.to_le_bytes()); h.extend(p.dl.to_le_bytes()); }
            let h_addr = self.put(&h);
            if df >= self.tiers_from { if !self.only_strong && (df as u64) * 512 >= (last - first + 1) as u64 { let a = self.written(); tdir = Some(self.tiers(&list, &q)); self.tier_bytes += self.written() - a + tdir.as_ref().unwrap().len() as u64; } strong = Some(self.strong(&list, &q)); }
            head.extend([1, tdir.is_some() as u8, 0, 0]); head.extend((df as u32).to_le_bytes()); head.extend(self.avg.to_le_bytes());
            head.extend(first.to_le_bytes()); head.extend(last.to_le_bytes()); head.extend(d_addr.to_le_bytes()); head.extend(h_addr.to_le_bytes());
            head.extend((h_n as u32).to_le_bytes()); head.extend((supers.len() as u32).to_le_bytes()); head.extend((q[best[0] as usize] + 1).to_le_bytes()); head.extend([0u8; 6]);
            for i in (0..h_n).step_by(64) { head.extend((q[best[i] as usize] + 1).to_le_bytes()); }
            for (f, o, l) in supers { head.extend(f.to_le_bytes()); head.extend(o.to_le_bytes()); head.extend(l.to_le_bytes()); }
            head.extend(end.to_le_bytes());
        }
        let no = self.segs[self.seg].no as i32; let df = list.len() as i32;
        self.words.row(&[Some(&self.term), Some(&no.to_be_bytes()), Some(&df.to_be_bytes()), Some(&head), tdir.as_deref(), strong.as_deref()]);
    }
    fn written(&self) -> u64 { self.base + self.stream.len() as u64 }
    /// The same postings by weight: tier after tier, the heaviest first, and in a tier stripe after stripe. The numbers alone, no counts, so a tier is one run of bytes.
    fn strong(&mut self, list: &[Posting], q: &[u16]) -> Vec<u8> {
        let mut by = vec![0u32; 65536]; for &x in q { by[x as usize] += 1; }
        // The top of a long list is cut finer: its best 1,024, twice as many, and so on up to a hundredth, and from there by the shares.
        let n = list.len() as f64; let ends: Vec<f64> = (0..).map(|i| FINEST * (1u64 << i) as f64).take_while(|&x| x < 0.75 * SHARES[0] * n).chain(SHARES.iter().map(|s| s * n - 0.5)).collect();
        let (mut tier_of, mut made) = (vec![0u8; 65536], vec![]); let (mut sum, mut share, mut open) = (0u64, 0, None);
        for x in (0..65536usize).rev() { if by[x] == 0 { continue; } let hi = *open.get_or_insert(x as u16); tier_of[x] = made.len() as u8; sum += by[x] as u64;
            if sum as f64 >= ends[share] { made.push((x as u16, hi)); open = None; while share < ends.len() - 1 && sum as f64 >= ends[share] { share += 1; } } }
        let (s0, s1) = ((list[0].chunk - 1) >> STRIPE, (list[list.len() - 1].chunk - 1) >> STRIPE); let ns = (s1 - s0 + 1) as usize; let mut ids: Vec<Vec<Vec<u32>>> = vec![vec![vec![]; ns]; made.len()];
        for (p, &x) in list.iter().zip(q) { ids[tier_of[x as usize] as usize][((p.chunk - 1 >> STRIPE) - s0) as usize].push((p.chunk - 1) & ((1 << STRIPE) - 1)); }
        let mut d = vec![made.len() as u8]; d.extend(s0.to_le_bytes()); d.extend((ns as u32).to_le_bytes()); let mut counts = vec![];
        for (t, stripes) in ids.iter().enumerate() { let mut addr = None; for v in stripes { put_var(&mut counts, v.len() as u32); let mut b = vec![]; ef_put(&mut b, v, 1 << STRIPE); let a = self.put(&b); addr.get_or_insert(a); } d.extend(made[t].0.to_le_bytes()); d.extend((made[t].1.saturating_add(1)).to_le_bytes()); d.extend(addr.unwrap().to_le_bytes()); }
        d.extend(counts); d
    }
    /// The same postings again, cut into tiers of like weight inside stripes of 131,072 chunk numbers, best tier first.
    fn tiers(&mut self, list: &[Posting], q: &[u16]) -> Vec<u8> {
        let mut by = vec![0u32; 65536]; for &x in q { by[x as usize] += 1; }
        let (mut tier_of, mut made) = (vec![0u8; 65536], vec![]); // (lo, hi) of each tier
        let (mut sum, mut share, mut open) = (0u64, 0, None);
        for x in (0..65536usize).rev() {
            if by[x] == 0 { continue; }
            let hi = *open.get_or_insert(x as u16 + 1);
            tier_of[x] = made.len() as u8; sum += by[x] as u64;
            if sum as f64 >= SHARES[share] * list.len() as f64 - 0.5 { made.push((x as u16, hi)); open = None; while share < 11 && sum as f64 >= SHARES[share] * list.len() as f64 - 0.5 { share += 1; } }
        }
        let nt = made.len(); let (mut lo, mut hi) = (vec![u16::MAX; nt], vec![0u16; nt]);
        for (p, &x) in list.iter().zip(q) { let t = tier_of[x as usize] as usize; lo[t] = lo[t].min(p.tf); hi[t] = hi[t].max(p.tf); }
        let width: Vec<u32> = (0..nt).map(|t| 32 - ((hi[t] - lo[t]) as u32).leading_zeros()).collect();
        let (s0, s1) = ((list[0].chunk - 1) >> STRIPE, (list[list.len() - 1].chunk - 1) >> STRIPE);
        let (mut counts, mut at, mut addr) = (vec![], 0usize, None);
        for s in s0..=s1 {
            let mut ids: Vec<Vec<u32>> = vec![vec![]; nt]; let mut tfs: Vec<Vec<u16>> = vec![vec![]; nt];
            while at < list.len() && (list[at].chunk - 1) >> STRIPE == s { let t = tier_of[q[at] as usize] as usize; ids[t].push((list[at].chunk - 1) & ((1 << STRIPE) - 1)); tfs[t].push(list[at].tf); at += 1; }
            let mut b = vec![];
            for v in &ids { put_var(&mut counts, v.len() as u32); ef_put(&mut b, v, 1 << STRIPE); }
            for t in 0..nt { let o = b.len(); b.resize(o + (tfs[t].len() * width[t] as usize + 7) / 8, 0); for (i, &x) in tfs[t].iter().enumerate() { put_bits(&mut b[o..], i * width[t] as usize, (x - lo[t]) as u32, width[t]); } }
            let a = self.put(&b); addr.get_or_insert(a);
        }
        let mut d = vec![]; d.extend(addr.unwrap().to_le_bytes()); d.push(nt as u8);
        for t in 0..nt { d.extend(made[t].0.to_le_bytes()); d.extend(made[t].1.to_le_bytes()); d.extend(lo[t].to_le_bytes()); d.push(width[t] as u8); }
        d.extend(s0.to_le_bytes()); d.extend((s1 - s0 + 1).to_le_bytes()); d.extend(counts);
        d
    }
    /// Files arrive in path order inside a segment, so the files under one folder are one run, open until a file outside it comes.
    pub fn file(&mut self, path: &[u8], first: u32, last: u32, wb: u64, we: u64) {
        let seg = self.segs[self.seg_of(first)].no;
        if seg != self.folder_seg { self.close(&[]); self.folder_seg = seg; }
        self.close(path);
        for i in 0..path.len() {
            if path[i] == b'/' && !self.stack.iter().any(|s| s.0.len() == i) { self.stack.push((path[..i].to_vec(), first, last, wb, we)); }
        }
        for s in &mut self.stack { s.1 = s.1.min(first); s.2 = s.2.max(last); s.4 = s.4.max(we); }
    }
    fn close(&mut self, path: &[u8]) {
        while let Some(s) = self.stack.last() {
            let n = s.0.len();
            if path.len() > n && path[..n] == s.0[..] && path[n] == b'/' { break; }
            let s = self.stack.pop().unwrap(); let mut p = vec![];
            p.extend(s.1.to_le_bytes()); p.extend(s.2.to_le_bytes()); p.extend(s.3.to_le_bytes()); p.extend(s.4.to_le_bytes());
            self.folders.row(&[Some(&s.0), Some(&(self.folder_seg as i32).to_be_bytes()), Some(&p)]);
        }
    }
}
