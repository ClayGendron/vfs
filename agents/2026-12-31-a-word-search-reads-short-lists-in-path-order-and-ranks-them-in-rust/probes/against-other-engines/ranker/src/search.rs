//! One search, as a list of questions to the database. The caller sends each question and feeds back the bytes, until there is none left.
use crate::build::{be32, be64, near, BLOCK, GRID, PAGE, STRIPE, SUPER};
use crate::codec::*;

const UNIT: f64 = 4294967296.0;        // one is 2^32 in a score
const SPAN: usize = 1 << STRIPE;
const CODED: u16 = 0x8000;             // a length known by its class alone
const PART: u64 = 1 << 18;             // the bytes of one row of an answer, so neither side holds more
const SLACK: f64 = 1e-5;               // what sums of four-byte floats may lose

#[derive(Clone, Copy)]
struct P { chunk: u32, tf: u16, dl: u16 }
struct Seg { no: u32, first: u32, last: u32, lens: u64 }
struct Tiers { addr: u64, nt: usize, lo: Vec<u16>, hi: Vec<u16>, tmin: Vec<u16>, width: Vec<u32>, s0: u32, ns: u32, counts: Vec<u32>, offs: Vec<u64>, bytes: Vec<u64> }
/// A word's postings by weight, heaviest first: tier after tier, and inside a tier stripe after stripe, so a whole tier is one run of bytes.
struct Strong { s0: u32, tiers: Vec<StrongTier> }
struct StrongTier { lo: u16, hi: u16, addr: u64, counts: Vec<u32>, offs: Vec<u64> }
struct Big { seg: usize, df: u32, avg0: f64, first: u32, last: u32, d_addr: u64, h_addr: u64, h_n: u32, umax: u16, hb: Vec<u16>, sup: Vec<(u32, u32, u16)>, d_end: u32, t: Option<Tiers>, strong: Option<Strong>, ups: Vec<f64>, downs: Vec<f64>, depth: usize, here: bool, has: bool }
#[derive(Default)]
struct Word { all_df: u64, full: Vec<P>, bigs: Vec<Big>, seen: Vec<P>, live: u64, idf: f64, most: f64 }
#[derive(Clone, Copy)]
struct Blk { first: u32, univ: u32, n: u32, len: u32, off: u64 }
#[derive(Clone, Copy)]
enum Tag { Gone(usize), Lens(u32, u32), Super(usize, usize, usize), Dir(usize, usize, usize), Block(usize, usize, Blk), Best(usize, usize), Stripe(u32, usize, usize), Length(usize), Bits(usize, usize), Find(usize, usize, Blk), Count(usize, Blk), Strong(usize, usize, usize, usize, usize) }
#[derive(Clone, Copy, PartialEq, Debug)]
enum Stage { Open, Sampled, Strong, Final, Wide, Around, Count, Lists, Blocks, Lengths, Best, Sample, Main, Weigh, Look, LookAgain, Done }
#[derive(Clone, Copy, PartialEq)]
enum Kind { Absent, Known, Tier, Unseen }
#[derive(Clone, Copy)]
struct Slot { kind: Kind, tier: u8, big: u16, tf: u16, bit: u64 }
#[derive(Clone, Copy)]
struct Cand { chunk: u32, dl: u32, lo: f32, hi: f32 }

pub struct Search {
    terms: Vec<String>, k: usize, everything: bool, corpus: bool, tiers_from: u64, lo: Vec<Vec<u8>>, hi: Vec<Vec<u8>>, stage: Stage,
    segs: Vec<Seg>, edges: [u32; 9], gone: Vec<(u32, u32, u64)>, dead: Vec<u32>, words: Vec<Word>, vis: Vec<(u32, u32)>,
    n: i64, total: i64, avg: f64, lens: Vec<(u32, Vec<u16>)>, have_lens: bool,
    pieces: Vec<(u64, u32)>, tags: Vec<Tag>, groups: Vec<usize>, buf: Vec<u8>, part: usize,
    table: Vec<(f32, f32)>, cands: Vec<Cand>, slots: Vec<Slot>, theta: f64, sample: Vec<u8>, sample_tags: Vec<(u32, usize, usize, usize)>, cut: Vec<f64>, acc: Vec<i16>, scale: f64, again: u32, sure: f64, later: Vec<u32>, loose: Vec<f64>, plan: Option<Plan>, asked: u32, known: bool, spend: Option<Spend>, found: Vec<(u32, u16)>, counted: Vec<usize>, read: u64, scale16: f64, pub exact: bool, spent: [f64; 3], clock: std::time::Instant,
    pub out: Vec<u8>, pub params: Vec<Vec<u8>>, pub notes: String
}

/// One fixed budget for a search too large to read whole. `postings`: how many it may read, the heaviest of any word first. `keep`: how many
/// chunks it finds with them. `scored`: how many of those are scored again, by every word, from their own text. A search of at most `exact`
/// postings, over at most `slices` runs of chunks times words, is read whole and ranked exactly.
#[derive(Clone, Copy)]
pub struct Spend { pub postings: u64, pub keep: usize, pub scored: usize, pub exact: u64, pub slices: u64 }
/// The chunks whose text is read to tell a caller of part how common each word is among what they read.
const SAMPLED: u64 = 1024;

/// How many sampled chunks are of each kind: a kind is the tier of every word in the chunk, four bits a word.
const KINDS: usize = 16;
struct Kinds { shift: u32, keys: Vec<u64>, counts: Vec<u32>, held: usize }
impl Kinds {
    fn new(bits: usize) -> Self { let b = (bits + 1).clamp(5, 17) as u32; Kinds { shift: 64 - b, keys: vec![0; 1 << b], counts: vec![0; 1 << b], held: 0 } }
    #[inline(always)]
    fn add(&mut self, x: u64) {
        let mut i = (x.wrapping_mul(0x9E37_79B9_7F4A_7C15) >> self.shift) as usize;
        loop {
            if self.keys[i] == x { self.counts[i] += 1; return; }
            // A full table lets further kinds go: they would only have sharpened a guess.
            if self.keys[i] == 0 { if self.held + self.held / 7 < self.keys.len() { self.keys[i] = x; self.counts[i] = 1; self.held += 1; } return; }
            i = (i + 1) & (self.keys.len() - 1);
        }
    }
    fn rows(self) -> Vec<(u64, u32)> { self.keys.into_iter().zip(self.counts).filter(|x| x.0 != 0).collect() }
}

/// The tiers of one word in one stripe: where each list stands in the bytes at hand, and where its counts stand in the store.
struct Held<'a> { w: usize, g: usize, n: usize, ids: Vec<(usize, usize, usize)>, bits: Vec<u64>, d: &'a [u8] }

/// A word's tiers as the choice of depth sees them: the most and the least each is worth, and its bytes.
type Tier = Option<(Vec<f64>, Vec<f64>, Vec<f64>)>;
/// What the first stripes taught, kept until the guess is made again.
struct Plan { rows: Vec<(u64, u32)>, tiers: Vec<Tier>, full: Vec<bool>, share: f64 }
/// About the score that `due` chunks reach, from the scores met, best first. The rank asked for is a little deeper than the one due, so a
/// guess too high is rare. Above the fourth it is drawn on from the slope below at half its rise, because the best scores crowd together.
fn guessed(mids: &[(f64, u32)], due: f64) -> f64 {
    let at = |r: f64| -> f64 { let mut s = 0.0; for &(v, n) in mids { s += n as f64; if s >= r { return v; } } 0.0 };
    if due >= 4.0 { return at(1.25 * due + 2.0); }
    let (a, b) = (at(4.0), at(32.0)); if b == 0.0 { 0.0 } else { (a + (a - b) / 8f64.ln() / 2.0 * (4.0 / (3.0 * due)).ln()).min(mids[0].0) }
}

fn text_array(xs: &[&[u8]]) -> Vec<u8> {
    let mut o = Vec::with_capacity(20 + xs.iter().map(|x| x.len() + 4).sum::<usize>());
    if xs.is_empty() { for x in [0i32, 0, 25] { o.extend(x.to_be_bytes()); } return o; }
    for x in [1i32, 0, 25, xs.len() as i32, 1] { o.extend(x.to_be_bytes()); }
    for x in xs { o.extend((x.len() as i32).to_be_bytes()); o.extend_from_slice(x); }
    o
}
fn int_array(xs: &[i32]) -> Vec<u8> {
    let mut o = Vec::with_capacity(20 + 8 * xs.len());
    if xs.is_empty() { for x in [0i32, 0, 23] { o.extend(x.to_be_bytes()); } return o; }
    for x in [1i32, 0, 23, xs.len() as i32, 1] { o.extend(x.to_be_bytes()); }
    for x in xs { o.extend([0, 0, 0, 4]); o.extend(x.to_be_bytes()); }
    o
}
/// The numbers of a one-dimensional array without nulls, each `w` bytes.
fn items(b: &[u8], w: usize) -> impl Iterator<Item = &[u8]> { b.get(20..).unwrap_or(&[]).chunks(4 + w).map(|x| &x[4..]) }
/// A stored bound was taken under the average of its build. This is what it is worth under today's.
fn up(q: u16, avg0: f64, avg: f64) -> f64 { let x = 65535.0 / q as f64 - 1.0; 1.0 / (1.0 + x.max(0.0) * (avg0 / avg).min(1.0)) * (1.0 + 1e-12) }
fn down(q: u16, avg0: f64, avg: f64) -> f64 { if q == 0 { return 0.0; } let x = 65535.0 / q as f64 - 1.0; 1.0 / (1.0 + x * (avg0 / avg).max(1.0)) * (1.0 - 1e-12) }
/// One word's part of a score, as the referee works it out.
fn exact(idf: f64, tf: u32, dl: u32, avg: f64) -> i64 { let tf = tf as f64; (idf * tf * 2.2 / (tf + 1.2 * (1.0 - 0.75 + 0.75 * dl as f64 / avg)) * UNIT + 0.5).floor() as i64 }
/// What one occurrence of a word is worth, from how many of `n` chunks hold it.
fn idf(n: f64, df: f64) -> f64 { if df == 0.0 { 0.0 } else { ((1.0 + (n - df + 0.5) / (df + 0.5)).ln() * 1048576.0 + 0.5).floor().max(1.0) / 1048576.0 } }
#[cfg_attr(target_arch = "x86_64", target_feature(enable = "avx2,bmi1,bmi2,lzcnt,popcnt"))]
unsafe fn add_run_fast(d: &[u8], n: usize, v: u16, acc: &mut [u16]) { ef_each(d, n, SPAN as u32, |_, p| *acc.get_unchecked_mut(p as usize & (SPAN - 1)) += v) }
/// Adds one weight to every chunk of a run.
fn add_run(d: &[u8], n: usize, v: u16, acc: &mut [u16]) { if fast() { unsafe { add_run_fast(d, n, v, acc) } } else { ef_each(d, n, SPAN as u32, |_, p| acc[p as usize & (SPAN - 1)] += v) } }
/// The `k`-th greatest of some numbers, or 0 when there are fewer.
fn kth(v: &mut [f32], k: usize) -> f64 { if v.len() < k { return 0.0; } *v.select_nth_unstable_by(k - 1, |a, b| b.total_cmp(a)).1 as f64 }

fn head(b: &[u8], tdir: &[u8], seg: usize, w: &mut Word, by_weight: bool) {
    if b[0] == 0 {
        let mut at = 1; let n = get_var(b, &mut at); let mut c = 0;
        for _ in 0..n { c += get_var(b, &mut at); let tf = get_var(b, &mut at) as u16; let dl = get_var(b, &mut at) as u16; w.full.push(P { chunk: c, tf, dl }); }
        return;
    }
    let (h_n, ns) = (u32_at(b, 40), u32_at(b, 44) as usize); let hb = (h_n as usize + 63) / 64; let s = 56 + 2 * hb;
    let t = if tdir.is_empty() || by_weight { None } else { Some(tiers(tdir)) }; let strong = if tdir.is_empty() || !by_weight { None } else { Some(strong(tdir)) };
    w.bigs.push(Big { seg, df: u32_at(b, 4), avg0: f64_at(b, 8), first: u32_at(b, 16), last: u32_at(b, 20), d_addr: u64_at(b, 24), h_addr: u64_at(b, 32), h_n, umax: u16_at(b, 48),
        hb: (0..hb).map(|i| u16_at(b, 56 + 2 * i)).collect(), sup: (0..ns).map(|i| (u32_at(b, s + 10 * i), u32_at(b, s + 10 * i + 4), u16_at(b, s + 10 * i + 8))).collect(), d_end: u32_at(b, s + 10 * ns), t, strong, ups: vec![], downs: vec![], depth: 0, here: false, has: b[1] == 1 });
}
fn strong(d: &[u8]) -> Strong {
    let nt = d[0] as usize; let (s0, ns) = (u32_at(d, 1), u32_at(d, 5) as usize); let mut at = 9 + 12 * nt;
    let tiers = (0..nt).map(|i| { let o = 9 + 12 * i; let counts: Vec<u32> = (0..ns).map(|_| get_var(d, &mut at)).collect(); let mut offs = vec![0u64]; for &n in &counts { offs.push(offs.last().unwrap() + ef_len(n as usize, SPAN as u32) as u64); } StrongTier { lo: u16_at(d, o), hi: u16_at(d, o + 2), addr: u64_at(d, o + 4), counts, offs } }).collect();
    Strong { s0, tiers }
}
fn tiers(tdir: &[u8]) -> Tiers {
        let nt = tdir[8] as usize; let f = |i: usize, o: usize| u16_at(tdir, 9 + 7 * i + o); let mut at = 9 + 7 * nt;
        let (s0, ns) = (u32_at(tdir, at), u32_at(tdir, at + 4)); at += 8;
        let width: Vec<u32> = (0..nt).map(|i| tdir[9 + 7 * i + 6] as u32).collect();
        let (mut counts, mut offs, mut bytes, mut o) = (Vec::with_capacity(nt * ns as usize), vec![0u64], vec![0u64; nt], 0u64);
        for _ in 0..ns { for i in 0..nt { let n = get_var(tdir, &mut at); let l = ef_len(n as usize, SPAN as u32) as u64; bytes[i] += l; o += l + (n as u64 * width[i] as u64 + 7) / 8; counts.push(n); } offs.push(o); }
        Tiers { addr: u64_at(tdir, 0), nt, lo: (0..nt).map(|i| f(i, 0)).collect(), hi: (0..nt).map(|i| f(i, 2)).collect(), tmin: (0..nt).map(|i| f(i, 4)).collect(), width, s0, ns, counts, offs, bytes }
}
impl Big {
    fn super_end(&self, i: usize) -> u32 { self.sup.get(i + 1).map_or(self.d_end, |s| s.1) }
    fn super_next(&self, i: usize) -> u32 { self.sup.get(i + 1).map_or(self.last + 1, |s| s.0) }
    fn blocks(&self, i: usize, dir: &[u8]) -> Vec<Blk> {
        let n = (self.df as usize - i * SUPER).min(SUPER); let nb = (n + BLOCK - 1) / BLOCK; let mut at = 0; let mut c = self.sup[i].0;
        let mut v: Vec<Blk> = (0..nb).map(|j| { c += get_var(dir, &mut at); let len = get_var(dir, &mut at); Blk { first: c, univ: 0, n: (n - j * BLOCK).min(BLOCK) as u32, len, off: 0 } }).collect();
        let next = self.super_next(i); let mut off = self.d_addr + self.sup[i].1 as u64 + self.sup[i].2 as u64;
        for j in 0..nb { v[j].univ = v.get(j + 1).map_or(next, |b| b.first) - v[j].first; v[j].off = off; off += v[j].len as u64; }
        v
    }
}
impl Blk {
    /// How often the word stands in the block's `i`-th chunk, and whether chunk `c` is in the block at all.
    fn find(&self, b: &[u8], c: u32) -> Option<u32> {
        let (n, w) = (self.n as usize, b[0] as u32); let b = &b[2..]; let i = ef_find(b, n, self.univ, c - self.first)?;
        let c = &b[ef_len(n, self.univ)..]; let cap = (1 << (w - 3)) - 1; let x = get_bits(c, i * w as usize, w) >> 3; if x < cap { return Some(x); }
        let mut at = (n * w as usize + 7) / 8; let mut tf = 0; for j in 0..=i { if get_bits(c, j * w as usize, w) >> 3 == cap { tf = get_var(c, &mut at); } }
        Some(tf)
    }
}

impl Search {
    pub fn new(terms: Vec<String>, k: usize, flags: u32, lo: Vec<Vec<u8>>, hi: Vec<Vec<u8>>) -> Self {
        let (everything, corpus, tiers_from) = (flags & 1 == 1, flags & 2 == 2, if flags & 4 == 4 { 0 } else { 60_000 });
        let mut s = Search { terms, k, everything, corpus, tiers_from, lo, hi, stage: Stage::Open, segs: vec![], edges: [0; 9], gone: vec![], dead: vec![], words: vec![], vis: vec![], n: 0, total: 0, avg: 0.0, lens: vec![], have_lens: false,
            pieces: vec![], tags: vec![], groups: vec![], buf: vec![], part: 0, table: vec![], cands: vec![], slots: vec![], theta: 0.0, sample: vec![], sample_tags: vec![], cut: vec![], acc: vec![], scale: 0.0, again: 0, sure: 0.0, later: vec![], loose: vec![], plan: None, asked: 1, known: false, spend: None, found: vec![], counted: vec![], read: 0, scale16: 0.0, exact: true, spent: [0.0; 3], clock: std::time::Instant::now(), out: vec![], params: vec![], notes: String::new() };
        s.open(); s
    }
    /// Before the first question is sent.
    pub fn follow(&mut self, s: Spend) { self.spend = Some(s); self.params[6] = vec![1]; }
    /// How many postings a search must have to visit before it reads the tiers, where it has no budget.
    pub fn tiers_above(&mut self, n: u64) { self.tiers_from = n; }
    fn tick(&mut self, what: &str) { let t = std::time::Instant::now(); self.notes.push_str(&format!("[{} {:.2} ms] ", what, (t - self.clock).as_secs_f64() * 1000.0)); self.clock = t; }
    pub fn asking(&self) -> u32 { match self.stage { Stage::Done => 0, Stage::Open => 1, Stage::Wide => 3, Stage::Sampled => 4, Stage::Final => 5, _ => 2 } }
    fn open(&mut self) {
        // A path range that is one folder or one file is looked up by its name; any other shape is two seeks among the files.
        let (mut folders, mut files, mut lo, mut hi): (Vec<&[u8]>, Vec<&[u8]>, Vec<&[u8]>, Vec<&[u8]>) = Default::default();
        for (a, b) in self.lo.iter().zip(&self.hi) {
            let n = a.len();
            if a >= b { continue; }
            if n > 0 && b.len() == n && a[n - 1] == b'/' && b[n - 1] == b'0' && a[..n - 1] == b[..n - 1] { folders.push(&a[..n - 1]); }
            else if b.len() == n + 1 && b[n] == 1 && a[..] == b[..n] { files.push(a); } else { lo.push(a); hi.push(b); }
        }
        let terms: Vec<&[u8]> = self.terms.iter().map(|t| t.as_bytes()).collect();
        self.params = vec![text_array(&terms), vec![self.everything as u8], text_array(&folders), text_array(&files), text_array(&lo), text_array(&hi), vec![0]];
    }
    // ---- questions -------------------------------------------------------------------------------------------------------------
    fn want(&mut self, addr: u64, len: usize, tag: Tag) { self.pieces.push((addr, len as u32)); self.tags.push(tag); }
    /// The pieces asked for, as slices of rows of the store: a row once, then its slices.
    fn ask(&mut self, stage: Stage) {
        self.stage = stage; self.buf.clear(); self.part = 0;
        if self.pieces.is_empty() && stage != Stage::Wide { return self.answered(); }
        self.asked += 1; if self.groups.last() != Some(&self.pieces.len()) { self.groups.push(self.pieces.len()); }
        let (mut page, mut first, mut off, mut len, mut a, mut b): (Vec<i32>, Vec<i32>, Vec<i32>, Vec<i32>, Vec<i32>, Vec<i32>) = Default::default();
        let mut from = 0;
        for &to in &self.groups {
            a.push(page.len() as i32 + 1); let mut on = -1i64;
            for &(addr, l) in &self.pieces[from..to] {
                let (mut addr, mut l) = (addr, l as u64);
                while l > 0 {
                    let (p, o) = ((addr / PAGE) as i64, addr % PAGE); let m = l.min(PAGE - o);
                    if p != on { page.push(p as i32); first.push(off.len() as i32 + 1); on = p; off.push(o as i32 + 1); len.push(m as i32); }
                    else if *off.last().unwrap() as u64 + *len.last().unwrap() as u64 == o + 1 { *len.last_mut().unwrap() += m as i32; }
                    else { off.push(o as i32 + 1); len.push(m as i32); }
                    addr += m; l -= m;
                }
            }
            b.push(page.len() as i32); from = to;
        }
        first.push(off.len() as i32 + 1);
        self.notes.push_str(&format!("{:?}: {} bytes in {} pieces, {} slices of {} rows, {} parts; ", stage, self.pieces.iter().map(|p| p.1 as u64).sum::<u64>(), self.pieces.len(), off.len(), page.len(), a.len()));
        self.params = [page, first, off, len, a, b].iter().map(|v| int_array(v)).collect(); if stage == Stage::Wide { let t: Vec<&[u8]> = self.terms.iter().map(|t| t.as_bytes()).collect(); self.params.push(text_array(&t)); self.params.push(vec![self.spend.is_some() as u8]); } self.tick("asked for");
    }
    /// One column of the first answer, or one part of a later one.
    pub fn feed(&mut self, column: usize, b: &[u8]) {
        if self.stage == Stage::Open { return self.opened(column, b); }
        if self.stage == Stage::Main { self.main_part(b); self.part += 1; return; }
        if self.stage == Stage::Blocks || self.stage == Stage::Count { return self.blocks_part(b); }
        if self.stage == Stage::Wide && column == 1 { return self.tiers_came(b); }
        self.buf.extend_from_slice(b);
    }
    pub fn end(&mut self) {
        self.tick("asked and fed");
        if self.stage == Stage::Open { self.plan(); } else if matches!(self.stage, Stage::Sampled | Stage::Final) { let b = std::mem::take(&mut self.buf); if self.stage == Stage::Final { self.finish(&b) } else { self.weighed(&b) } } else {
            if !matches!(self.stage, Stage::Main | Stage::Blocks | Stage::Count) { let want: u64 = self.pieces.iter().map(|p| p.1 as u64).sum(); assert_eq!(want, self.buf.len() as u64, "the store gave fewer bytes than its lists name"); }
            self.answered();
        }
    }
    fn answered(&mut self) {
        let (pieces, tags) = (std::mem::take(&mut self.pieces), std::mem::take(&mut self.tags)); self.groups.clear(); let buf = std::mem::take(&mut self.buf); let mut at = 0;
        let each: Vec<(Tag, std::ops::Range<usize>)> = tags.into_iter().zip(pieces).map(|(t, p)| { let r = at..at + p.1 as usize; at = r.end; (t, r) }).collect();
        match self.stage {
            Stage::Lists => self.lists(&buf, each),
            Stage::Strong => self.find(&buf, each),
            Stage::Blocks => self.gather(),
            Stage::Wide => self.widened(&buf, each),
            Stage::Around => self.around(&buf, each),
            Stage::Count => self.counted(),
            Stage::Lengths => self.lengths(&buf, each),
            Stage::Best => self.best(&buf, each),
            Stage::Sample => self.sampled(buf, each),
            Stage::Main => if self.later.is_empty() { self.weigh() } else { self.raise() },
            Stage::Weigh | Stage::Look | Stage::LookAgain => self.looked(&buf, each),
            _ => unreachable!(),
        }
    }
    // ---- the first answer ------------------------------------------------------------------------------------------------------
    fn opened(&mut self, column: usize, b: &[u8]) {
        match column {
            0 => { self.n = be64(b) as i64; self.total = be64(&b[8..]) as i64; self.words = b[16..].chunks(8).map(|x| Word { all_df: be64(x), ..Default::default() }).collect(); }
            1 => {
                let ns = u32_at(b, 0) as usize; let mut at = 4;
                for _ in 0..ns { self.segs.push(Seg { no: u32_at(b, at), first: u32_at(b, at + 4), last: u32_at(b, at + 8), lens: u64_at(b, at + 12) }); at += 20; }
                for i in 0..9 { self.edges[i] = u32_at(b, at + 4 * i); } at += 36;
                let ng = u32_at(b, at) as usize; at += 4;
                for i in 0..ng { self.gone.push((u32_at(b, at + 16 * i), u32_at(b, at + 16 * i + 4), u64_at(b, at + 16 * i + 8))); }
                if self.everything { self.vis = self.segs.iter().map(|s| (s.first, s.last)).collect(); }
            }
            2 => {
                let mut at = 0; let mut got = vec![];
                while at < b.len() { let (o, no, l, t) = (be32(&b[at..]) as usize, be32(&b[at + 4..]), be32(&b[at + 8..]) as usize, be32(&b[at + 12..]) as usize); at += 16; got.push((o - 1, self.segs.iter().position(|s| s.no == no).unwrap(), at, l, t)); at += l + t; }
                got.sort();
                for (o, seg, at, l, t) in got { head(&b[at..at + l], &b[at + l..at + l + t], seg, &mut self.words[o], self.spend.is_some()); }
            }
            3 => self.buf.extend_from_slice(b),   // places of 24 bytes: first, last, words before, words through
            _ => { // three arrays of the files met one by one: first and last in one number, words before, words
                self.sample.extend(items(b, 8).map(be64).flat_map(|v| v.to_le_bytes()));
            }
        }
    }
    fn plan(&mut self) {
        if !self.everything {
            let more = std::mem::take(&mut self.sample); let n = more.len() / 24;
            let places = std::mem::take(&mut self.buf);
            let mut v: Vec<(u32, u32, u64, u64)> = places.chunks(24).map(|p| (u32_at(p, 0), u32_at(p, 4), u64_at(p, 8), u64_at(p, 16))).collect();
            for i in 0..n { let (fl, wb, w) = (u64_at(&more, 8 * i), u64_at(&more, 8 * (n + i)), u64_at(&more, 8 * (2 * n + i))); v.push(((fl >> 32) as u32, fl as u32, wb, wb + w)); }
            v.sort_unstable_by_key(|x| (x.0, std::cmp::Reverse(x.1)));
            let (mut chunks, mut words, mut seg) = (0i64, 0i64, 0usize); let mut end: (u32, u64) = (0, 0);
            for (f, l, wb, we) in v {
                if l < f || l <= end.0 { continue; }
                while seg + 1 < self.segs.len() && self.segs[seg + 1].first <= f { seg += 1; }
                // Places that overlap are one, so no chunk under two of them is counted twice.
                if f <= end.0 { chunks += (l - end.0) as i64; words += (we - end.1) as i64; } else { chunks += (l - f + 1) as i64; words += (we - wb) as i64; }
                match self.vis.last_mut() { Some(x) if f <= x.1 + 1 && x.0 >= self.segs[seg].first => x.1 = l, _ => self.vis.push((f, l)) }
                end = (l, we);
            }
            if !self.corpus { self.n = chunks; self.total = words; }
        }
        if self.vis.is_empty() || self.n <= 0 { self.stage = Stage::Done; return; }
        let vis: u64 = self.vis.iter().map(|v| (v.1 - v.0 + 1) as u64).sum(); let all: u64 = self.segs.iter().map(|s| (s.last - s.first + 1) as u64).sum();
        let postings: u64 = self.words.iter().flat_map(|w| &w.bigs).map(|b| b.df as u64).sum::<u64>() * vis / all.max(1);
        if self.everything && self.words.len() == 1 && !self.words[0].bigs.is_empty() && self.start_best(false) { return; }
        if self.spend.is_some() { return self.weigh_up(vis); }
        if self.everything && postings > self.tiers_from && self.words.iter().any(|w| w.bigs.iter().any(|b| b.t.is_some())) { return self.start_tiers(); }
        self.start_lists(vis);
    }
    // ---- one budget for a search too large to read whole: the heaviest postings of any word find, and the text of what they find is scored ----
    fn weigh_up(&mut self, readable: u64) {
        let (sp, m) = (self.spend.unwrap(), self.words.len() as u64); let slices = if self.everything { 0 } else { self.vis.len() as u64 * m };
        if self.everything || self.corpus {
            for w in &mut self.words { w.most = w.all_df as f64 / self.n as f64; }
            if self.words.iter().map(|w| w.all_df).sum::<u64>() <= sp.exact && slices <= sp.slices { return self.start_lists(readable); }
            return if self.everything { self.spend_now() } else { self.ask_wide() };
        }
        if readable * m <= sp.exact && slices <= sp.slices { return self.start_lists(readable); }
        let n = SAMPLED.min(readable); let (mut v, mut before) = (0, 0u64); let mut some = vec![];
        for j in 0..n { let at = (2 * j + 1) * readable / (2 * n); while before + (self.vis[v].1 - self.vis[v].0 + 1) as u64 <= at { before += (self.vis[v].1 - self.vis[v].0 + 1) as u64; v += 1; } some.push((self.vis[v].0 as u64 + at - before) as i32); }
        self.params = vec![int_array(&some)]; self.stage = Stage::Sampled; self.buf.clear(); self.asked += 1; self.tick("asked for a sample");
    }
    fn ask_wide(&mut self) { self.want_gone(!self.corpus); self.ask(Stage::Wide); }
    /// How many texts came, and how many of them hold each word.
    fn weighed(&mut self, b: &[u8]) {
        let sp = self.spend.unwrap(); let of = u32_at(b, 0).max(1) as f64; let mut held = 0.0; for (i, w) in self.words.iter_mut().enumerate() { w.most = (u32_at(b, 4 + 4 * i) as f64).max(0.5) / of; held += w.most; }
        let readable: u64 = self.vis.iter().map(|v| (v.1 - v.0 + 1) as u64).sum();
        // One word: its ready-made best list, less what the caller may not read, if enough is left.
        if self.words.len() == 1 && self.words[0].bigs.iter().all(|b| !b.hb.is_empty()) && !self.words[0].bigs.is_empty() { let n = self.n as f64; self.avg = self.total as f64 / n; let w = &mut self.words[0]; w.idf = idf(n, (w.most * n).min(w.all_df as f64)); self.lengths_table(); self.notes.push_str("counted []; "); self.exact = false; if self.start_best(false) { return; } self.exact = true; }
        if held * readable as f64 <= sp.exact as f64 && self.vis.len() as u64 * self.words.len() as u64 <= sp.slices { self.start_lists(readable) } else { self.ask_wide() }
    }
    /// Which runs of postings are read: whatever is worth most, until the budget is spent. A run too large for what is left closes its word, and smaller ones of others still follow.
    fn spend_now(&mut self) {
        let sp = self.spend.unwrap(); self.exact = false; let n = self.n as f64; self.avg = self.total as f64 / n.max(1.0); let whole = self.everything || self.corpus;
        for w in &mut self.words { w.idf = idf(n, if whole { w.all_df as f64 } else { (w.most * n).min(w.all_df as f64) }); } self.lengths_table();
        if self.everything { self.want_gone(false); }
        let last = self.segs.iter().map(|s| (s.last.max(1) - 1) >> STRIPE).max().unwrap_or(0); let open: Vec<bool> = (0..=last).map(|s| self.read_in(s) > 0).collect();
        let mut runs: Vec<(f64, usize, usize, usize, u64)> = vec![];
        for (w, x) in self.words.iter().enumerate() { let gain = x.idf * 2.2; for (g, b) in x.bigs.iter().enumerate() { match &b.strong {
            None => runs.push((gain * up(b.umax, b.avg0, self.avg), w, g, usize::MAX, b.df as u64)),
            Some(s) => for (y, t) in s.tiers.iter().enumerate() { let n = t.counts.iter().enumerate().filter(|(i, _)| open[s.s0 as usize + i]).map(|(_, &n)| n as u64).sum(); if n > 0 { runs.push((gain * (up(t.hi, b.avg0, self.avg) + down(t.lo, b.avg0, self.avg)) / 2.0, w, g, y, n)); } }
        } } }
        runs.sort_by(|a, b| b.0.total_cmp(&a.0).then((a.1, a.2, a.3).cmp(&(b.1, b.2, b.3)))); let mut closed = std::collections::HashSet::new(); let mut take = vec![];
        for (_, w, g, y, n) in runs { if closed.contains(&(w, g)) { continue; } if self.read > 0 && self.read + n > sp.postings { closed.insert((w, g)); continue; } self.read += n; take.push((w, g, y)); }
        take.sort_unstable();
        // A word read whole is counted. The others keep the count told by the sample.
        let counted: Vec<usize> = (0..self.words.len()).filter(|&w| !whole && self.words[w].bigs.iter().enumerate().all(|(g, _)| !closed.contains(&(w, g)))).collect();
        self.notes.push_str(&format!("counted {:?}; ", counted)); self.counted = counted;
        for (w, g, y) in take { let b = &self.words[w].bigs[g];
            if y == usize::MAX { let (a, l) = (b.d_addr, b.d_end); self.want(a, l as usize, Tag::Super(w, g, usize::MAX)); continue; }
            let s = b.strong.as_ref().unwrap(); let t = &s.tiers[y]; let mut i = 0; let mut ask = vec![];
            while i < t.counts.len() { if !open[s.s0 as usize + i] || t.counts[i] == 0 { i += 1; continue; } let from = i; while i < t.counts.len() && open[s.s0 as usize + i] && t.offs[i + 1] - t.offs[from] < PART { i += 1; } i = i.max(from + 1); ask.push((t.addr + t.offs[from], (t.offs[i] - t.offs[from]) as usize, from, i)); }
            for (a, l, from, to) in ask { self.want(a, l, Tag::Strong(w, g, y, from, to)); }
        }
        let mut from = 0u64; for (i, p) in self.pieces.iter().enumerate() { from += p.1 as u64; if from > PART { self.groups.push(i + 1); from = 0; } }
        self.notes.push_str(&format!("{} postings to read; ", self.read)); self.ask(Stage::Strong);
    }
    fn find(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        for (tag, r) in &each { match *tag { Tag::Gone(i) => self.take_gone(i, &buf[r.clone()]), Tag::Super(w, g, _) => self.whole_list(w, g, &buf[r.clone()]), _ => {} } }
        self.cut_short_lists(); let n = self.n as f64;
        for w in &mut self.words { let full = std::mem::take(&mut w.full); w.seen.extend(full); w.seen.sort_unstable_by_key(|p| p.chunk); }

        let counted = std::mem::take(&mut self.counted); if !counted.is_empty() {
            let mut df: Vec<u64> = self.words.iter().map(|w| w.seen.len() as u64).collect(); let mut by: std::collections::BTreeMap<u32, Vec<(usize, usize, usize)>> = Default::default(); let mut mask = vec![0u64; SPAN / 64];
            for (tag, r) in &each { if let Tag::Strong(w, g, y, a, z) = *tag { if counted.contains(&w) { let s = self.words[w].bigs[g].strong.as_ref().unwrap(); let t = &s.tiers[y]; for i in a..z { if t.counts[i] > 0 { by.entry(s.s0 + i as u32).or_default().push((w, t.counts[i] as usize, r.start + (t.offs[i] - t.offs[a]) as usize)); } } } } }
            for (s, lists) in by { self.stripe_mask(s, &mut mask); for (w, n, o) in lists { let mut live = 0u64; ef_each(&buf[o..o + ef_len(n, SPAN as u32)], n, SPAN as u32, |_, p| live += mask[p as usize / 64 & (SPAN / 64 - 1)] >> (p % 64) & 1); df[w] += live; } }
            for w in counted { self.words[w].idf = idf(n, df[w] as f64); }
        }
        self.tick("lists decoded"); let sp = self.spend.unwrap(); let keep = sp.keep.max(self.k); let sc = 30000.0 / self.words.iter().map(|w| w.idf * 2.2).sum::<f64>().max(1e-9); self.scale16 = sc;
        // What each stripe was given: what a posting adds, how many there are, and where they stand.
        let mut by: std::collections::BTreeMap<u32, Vec<(u16, usize, usize)>> = Default::default();
        for (tag, r) in each { if let Tag::Strong(w, g, y, a, z) = tag { let x = &self.words[w]; let b = &x.bigs[g]; let s = b.strong.as_ref().unwrap(); let t = &s.tiers[y]; let v = (x.idf * 2.2 * (up(t.hi, b.avg0, self.avg) + down(t.lo, b.avg0, self.avg)) / 2.0 * sc + 0.5) as u16;
            for i in a..z { if t.counts[i] > 0 { by.entry(s.s0 + i as u32).or_default().push((v, t.counts[i] as usize, r.start + (t.offs[i] - t.offs[a]) as usize)); } } } }
        for w in &self.words { let mut on = u32::MAX; for p in &w.seen { let s = (p.chunk - 1) >> STRIPE; if s != on { on = s; by.entry(s).or_default(); } } }
        let (mut acc, mut mask, mut got, mut least) = (vec![0u16; SPAN], vec![0u64; SPAN / 64], Vec::<(u16, u32)>::new(), 1u16); let mut at = vec![0usize; self.words.len()];
        for (s, lists) in by {
            acc.fill(0); for (v, n, o) in lists { add_run(&buf[o..o + ef_len(n, SPAN as u32)], n, v, &mut acc); }
            for (w, x) in self.words.iter().enumerate() { let g = x.idf * 2.2 * sc; while at[w] < x.seen.len() && (x.seen[at[w]].chunk - 1) >> STRIPE == s { let p = &x.seen[at[w]]; let (a, b) = self.bounds(p); acc[(p.chunk - 1) as usize & (SPAN - 1)] += (g * (a as f64 + b as f64) / 2.0 + 0.5) as u16; at[w] += 1; } }
            self.stripe_mask(s, &mut mask); let base = (s << STRIPE) + 1;
            for (i, v) in acc.chunks(64).enumerate() { if mask[i] != 0 && v.iter().fold(0, |a, &x| a.max(x)) >= least { for (j, &x) in v.iter().enumerate() { if x >= least && mask[i] >> j & 1 == 1 { got.push((x, base + (i * 64 + j) as u32)); } } } }
            // Of equal weights the lower number is kept, so a chunk met later must weigh more.
            if got.len() > 4 * keep { got.select_nth_unstable_by(keep - 1, |a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1))); got.truncate(keep); least = got[keep - 1].0.saturating_add(1); }
        }
        got.sort_unstable_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1))); got.truncate(keep); self.found = got.into_iter().map(|(v, c)| (c, v)).collect(); self.tick("found");
        if self.found.is_empty() { self.stage = Stage::Done; return; }
        let mut some: Vec<i32> = self.found.iter().take(sp.scored).map(|f| f.0 as i32).collect(); some.sort_unstable(); self.params = vec![int_array(&some)]; self.stage = Stage::Final; self.buf.clear(); self.asked += 1;
    }
    /// For each word, how many of the texts hold it, and then each one: its chunk, how often, and the length of the chunk.
    fn finish(&mut self, b: &[u8]) {
        let scored = self.spend.unwrap().scored.min(self.found.len()); let mut score: std::collections::HashMap<u32, i64> = self.found[..scored].iter().map(|f| (f.0, 0)).collect(); let mut at = 0;
        for w in &self.words { let n = u32_at(b, at) as usize; at += 4; for _ in 0..n { if let Some(s) = score.get_mut(&u32_at(b, at)) { *s += exact(w.idf, u32_at(b, at + 4), u32_at(b, at + 8), self.avg); } at += 12; } }
        let mut got: Vec<(u32, i64)> = score.into_iter().collect(); got.sort_unstable_by_key(|g| (-g.1, g.0)); let last = got.last().map_or(0, |g| g.1);
        got.extend(self.found[scored..].iter().map(|&(c, v)| (c, ((v as f64 / self.scale16 * UNIT) as i64).min(last)))); got.truncate(self.k);
        for (c, s) in got { self.out.extend((c as i64).to_le_bytes()); self.out.extend(s.to_le_bytes()); } self.stage = Stage::Done; self.tick("scored");
    }
    // ---- what is read as it stands: every posting the caller may read ----------------------------------------------------------
    fn want_gone(&mut self, with_lengths: bool) {
        let mut v = 0;
        for i in 0..self.gone.len() {
            let (g, n, addr) = self.gone[i]; let (a, b) = ((g << GRID) + 1, (g + 1) << GRID);
            while v < self.vis.len() && self.vis[v].1 < a { v += 1; }
            if v < self.vis.len() && self.vis[v].0 <= b { self.want(addr, ef_len(n as usize, 1 << GRID) + if with_lengths { 2 * n as usize } else { 0 }, Tag::Gone(i)); }
        }
    }
    fn take_gone(&mut self, i: usize, b: &[u8]) {
        let (g, n, _) = self.gone[i]; let base = (g << GRID) + 1; let ids = ef_len(n as usize, 1 << GRID); let at = self.dead.len();
        self.dead.reserve(n as usize); let dead = &mut self.dead; ef_each(b, n as usize, 1 << GRID, |_, x| dead.push(base + x));
        if b.len() > ids { let mut v = 0; for j in 0..n as usize { let c = self.dead[at + j]; while v < self.vis.len() && self.vis[v].1 < c { v += 1; } if v < self.vis.len() && self.vis[v].0 <= c { self.n -= 1; self.total -= u16_at(b, ids + 2 * j) as i64; } } }
    }
    fn lens_at(&self, chunk: u32) -> u64 { let s = &self.segs[self.segs.partition_point(|s| s.first <= chunk) - 1]; s.lens + 2 * (chunk - s.first) as u64 }
    /// The share of some chunk numbers that the caller reads.
    fn reach(&self, a: u32, b: u32) -> f64 { let v = self.vis.partition_point(|x| x.1 < a); self.vis[v..].iter().take_while(|x| x.0 <= b).map(|x| (x.1.min(b) - x.0.max(a) + 1) as f64).sum::<f64>() / (b - a + 1) as f64 }
    /// Whether the caller reads most of every stripe it touches at all. Tiers are read by whole stripes, so scattered folders are better off with the lists.
    fn packed(&self) -> bool {
        let (mut read, mut met, mut on) = (0u64, 0u64, u32::MAX); for &(a, b) in &self.vis { read += (b - a + 1) as u64; let (x, y) = ((a - 1) >> STRIPE, (b - 1) >> STRIPE); met += (y - x) as u64 + (x != on) as u64; on = y; }
        read as f64 > 0.6 * (met * SPAN as u64) as f64
    }
    fn start_lists(&mut self, vis: u64) {
        self.want_gone(!self.everything && !self.corpus);
        if vis <= 4096 { self.have_lens = true; for i in 0..self.vis.len() { let (a, b) = self.vis[i]; let at = self.lens_at(a); self.want(at, 2 * (b - a + 1) as usize, Tag::Lens(a, b)); } }
        let mut need = vec![]; let (mut whole, mut some) = (0u64, 0f64);
        for w in 0..self.words.len() { for g in 0..self.words[w].bigs.len() {
            let b = &self.words[w].bigs[g]; let mut v = self.vis.partition_point(|x| x.1 < b.first);
            for s in 0..b.sup.len() {
                let (a, z) = (b.sup[s].0, b.super_next(s) - 1); while v < self.vis.len() && self.vis[v].1 < a { v += 1; }
                let (mut u, mut places, mut held) = (v, 0u32, 0u64);
                while u < self.vis.len() && self.vis[u].0 <= z { places += 1; held += (self.vis[u].1.min(z) - self.vis[u].0.max(a) + 1) as u64; u += 1; }
                if places > 0 { let l = b.super_end(s) - b.sup[s].1; whole += l as u64; some += l as f64 * ((places as f64 + held as f64 * 64.0 / (z - a + 1) as f64) / 64.0).min(1.0); need.push((w, g, s)); }
            }
        } }
        // A caller of much reads the tiers, like a caller of everything: the lists would be more bytes, or more postings than are held at once.
        let (mut held, mut tiers) = (0u64, 0u64); for w in &self.words { for b in &w.bigs { let x = self.reach(b.first, b.last); held += (b.df as f64 * x) as u64; tiers += (b.df as f64 * 1.1) as u64; } }
        if self.spend.is_none() && !self.everything && self.words.iter().any(|w| w.bigs.iter().any(|b| b.has)) && ((self.tiers_from == 0 && self.pieces.len() + need.len() > 0) || held > 3_000_000 || some > 1.5 * tiers as f64 + 1e6 || (held > 400_000 && self.packed())) { self.have_lens = false; self.pieces.clear(); self.tags.clear(); self.want_gone(!self.corpus); return self.ask(Stage::Wide); }
        // One more round trip and a slice a block is worth it when it leaves out enough.
        let all = whole as f64 - some < 150_000.0 + need.len() as f64 * 300.0;
        for (w, g, s) in need { let b = &self.words[w].bigs[g]; let (at, l, d) = (b.d_addr + b.sup[s].1 as u64, b.super_end(s) - b.sup[s].1, b.sup[s].2); if all { self.want(at, l as usize, Tag::Super(w, g, s)); } else { self.want(at, d as usize, Tag::Dir(w, g, s)); } }
        self.ask(Stage::Lists);
    }
    /// The readable live postings of one block, added to its word's. `v` is where in the intervals the last block of the word stopped.
    #[inline(always)]
    fn take_block(vis: &[(u32, u32)], v: &mut usize, dead: &[u32], out: &mut Vec<P>, b: &Blk, d: &[u8]) {
        let end = b.first + b.univ - 1; if *v > 0 && vis[*v - 1].1 >= b.first { *v = 0; } while *v < vis.len() && vis[*v].1 < b.first { *v += 1; }
        if *v == vis.len() || vis[*v].0 > end { return; }
        let n = b.n as usize; let (width, extra) = (d[0] as u32, d[1]); let d = &d[2..]; let mut ids = [0u32; BLOCK]; ef_each(d, n, b.univ, |i, x| ids[i & (BLOCK - 1)] = b.first + x); let ids = &ids[..n];
        let codes = &d[ef_len(n, b.univ)..]; let cap = (1 << (width - 3)) - 1; let w = width as usize; let mut esc = (n * w + 7) / 8; let mut read = 0;
        let mut g = dead.partition_point(|&x| x < b.first); let mut u = *v;
        while u < vis.len() && vis[u].0 <= end {
            let from = if vis[u].0 <= b.first { 0 } else { ids.partition_point(|&c| c < vis[u].0) }; let to = if vis[u].1 >= end { n } else { ids.partition_point(|&c| c <= vis[u].1) };
            if extra > 0 { while read < from { if get_bits(codes, read * w, width) >> 3 == cap { get_var(codes, &mut esc); } read += 1; } }
            for i in from..to {
                let y = get_bits(codes, i * w, width); let mut tf = y >> 3; if tf == cap { tf = get_var(codes, &mut esc); }
                while g < dead.len() && dead[g] < ids[i] { g += 1; }
                if g < dead.len() && dead[g] == ids[i] { continue; }
                out.push(P { chunk: ids[i], tf: tf as u16, dl: CODED | (y & 7) as u16 });
            }
            read = to; u += 1;
        }
    }
    fn lists(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        let mut v = 0;
        for (tag, r) in each {
            let d = &buf[r];
            match tag {
                Tag::Gone(i) => self.take_gone(i, d),
                Tag::Lens(a, _) => self.lens.push((a, d.chunks(2).map(|x| u16_at(x, 0)).collect())),
                Tag::Super(w, g, s) => { let b = &self.words[w].bigs[g]; let base = b.d_addr + b.sup[s].1 as u64; let bs = b.blocks(s, d); for k in &bs { Self::take_block(&self.vis, &mut v, &self.dead, &mut self.words[w].seen, k, &d[(k.off - base) as usize..][..k.len as usize]); } }
                Tag::Dir(w, g, s) => {
                    let bs = self.words[w].bigs[g].blocks(s, d); let mut v = self.vis.partition_point(|x| x.1 < bs[0].first);
                    for k in bs { while v < self.vis.len() && self.vis[v].1 < k.first { v += 1; } if v < self.vis.len() && self.vis[v].0 < k.first + k.univ { self.want(k.off, k.len as usize, Tag::Block(w, g, k)); } }
                }
                Tag::Block(w, _, k) => Self::take_block(&self.vis, &mut v, &self.dead, &mut self.words[w].seen, &k, d),
                _ => unreachable!(),
            }
        }
        if !self.pieces.is_empty() {
            let mut from = 0u64; for (i, p) in self.pieces.iter().enumerate() { from += p.1 as u64; if from > PART { self.groups.push(i + 1); from = 0; } }
            return self.ask(Stage::Blocks);
        }
        self.gather();
    }
    /// The blocks of one part, read as they arrive.
    fn blocks_part(&mut self, b: &[u8]) {
        let (from, to) = (if self.part == 0 { 0 } else { self.groups[self.part - 1] }, self.groups[self.part]); self.part += 1; let (mut at, mut v) = (0, 0); let mut few = vec![];
        for i in from..to { let l = self.pieces[i].1 as usize; let d = &b[at..at + l]; at += l;
            match self.tags[i] {
                Tag::Block(w, _, k) => Self::take_block(&self.vis, &mut v, &self.dead, &mut self.words[w].seen, &k, d),
                Tag::Count(w, k) => { few.clear(); Self::take_block(&self.vis, &mut v, &self.dead, &mut few, &k, d); self.words[w].live += few.len() as u64; }
                _ => unreachable!(),
            }
        }
        assert_eq!(at, b.len(), "the store gave other bytes than its lists name");
    }
    fn gather(&mut self) {
        // The small lists that came with the words, cut to what may be read.
        for w in 0..self.words.len() {
            let full = std::mem::take(&mut self.words[w].full); let (vis, dead) = (&self.vis, &self.dead);
            let keep = full.into_iter().filter(|p| { let v = vis.partition_point(|x| x.1 < p.chunk); v < vis.len() && vis[v].0 <= p.chunk && dead.binary_search(&p.chunk).is_err() });
            if self.words[w].seen.is_empty() { self.words[w].seen = keep.collect(); } else { let mut s = std::mem::take(&mut self.words[w].seen); s.extend(keep); s.sort_unstable_by_key(|p| p.chunk); self.words[w].seen = s; }
        }
        for w in &mut self.words { w.live = w.seen.len() as u64; }
        self.tick("decoded"); self.weights(!self.everything && !self.corpus);
        if self.have_lens { let lens = std::mem::take(&mut self.lens); for w in &mut self.words { let mut i = 0; for p in &mut w.seen { while i + 1 < lens.len() && lens[i + 1].0 <= p.chunk { i += 1; } if p.dl & CODED != 0 { p.dl = lens[i].1[(p.chunk - lens[i].0) as usize]; } } } }
        self.rank_lists();
    }
    /// The statistics are known: what one occurrence of each word is worth.
    fn weights(&mut self, counted: bool) {
        self.avg = self.total as f64 / self.n.max(1) as f64; let n = self.n as f64;
        for w in &mut self.words { let df = if counted { w.live as f64 } else { w.all_df as f64 }; w.idf = idf(n, df); }
        self.lengths_table();
    }
    fn lengths_table(&mut self) {
        self.table = (0..32 * 8).map(|i| { let (tf, c) = ((i >> 3) as f64, i & 7); (near(tf, (self.edges[c + 1].max(1) - 1) as f64, self.avg) as f32, near(tf, self.edges[c] as f64, self.avg) as f32) }).collect();
    }
    #[inline(always)]
    fn bounds(&self, p: &P) -> (f32, f32) {
        if p.dl & CODED == 0 { let x = near(p.tf as f64, p.dl as f64, self.avg) as f32; return (x, x); }
        if p.tf < 32 { return self.table[(p.tf as usize) << 3 | (p.dl & 7) as usize]; }
        let c = (p.dl & 7) as usize; (near(p.tf as f64, (self.edges[c + 1] - 1) as f64, self.avg) as f32, near(p.tf as f64, self.edges[c] as f64, self.avg) as f32)
    }
    fn rank_lists(&mut self) {
        let m = self.words.len(); let mut at = vec![0usize; m]; let (mut lo, mut hi) = (vec![0f32; SPAN], vec![0f32; SPAN]); let mut met: Vec<u32> = vec![]; let mut cands: Vec<Cand> = vec![];
        loop {
            let Some(s) = (0..m).filter_map(|w| self.words[w].seen.get(at[w])).map(|p| (p.chunk - 1) >> STRIPE).min() else { break };
            for w in 0..m {
                let g = (self.words[w].idf * 2.2) as f32; let seen = &self.words[w].seen;
                while at[w] < seen.len() && (seen[at[w]].chunk - 1) >> STRIPE == s { let p = &seen[at[w]]; let x = (p.chunk - 1) as usize & (SPAN - 1); let (a, b) = self.bounds(p); if hi[x] == 0.0 { met.push(x as u32); } lo[x] += g * a; hi[x] += g * b; at[w] += 1; }
            }
            for x in met.drain(..) { let i = x as usize; cands.push(Cand { chunk: (s << STRIPE) + x + 1, dl: 0, lo: lo[i], hi: hi[i] }); lo[i] = 0.0; hi[i] = 0.0; }
            if cands.len() > 400_000.max(8 * self.k) { Self::prune(&mut cands, self.k, 0.0); }
        }
        self.tick("added"); Self::prune(&mut cands, self.k, 0.0); cands.sort_unstable_by_key(|c| c.chunk); self.cands = cands;
        if !self.have_lens { for i in 0..self.cands.len() { let c = self.cands[i].chunk; if (0..m).any(|w| self.of(w, c).map_or(false, |p| p.dl & CODED != 0)) { let a = self.lens_at(c); self.want(a, 2, Tag::Length(i)); } } }
        self.ask(Stage::Lengths);
    }
    fn prune(cands: &mut Vec<Cand>, k: usize, least: f64) { let mut v: Vec<f32> = cands.iter().map(|c| c.lo).collect(); let t = (kth(&mut v, k).max(least) * (1.0 - SLACK)) as f32; cands.retain(|c| c.hi >= t); }
    fn of(&self, w: usize, chunk: u32) -> Option<P> { let s = &self.words[w].seen; s.binary_search_by_key(&chunk, |p| p.chunk).ok().map(|i| s[i]) }
    fn lengths(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        for (tag, r) in each { if let Tag::Length(i) = tag { self.cands[i].dl = u16_at(&buf[r], 0) as u32; } }
        let got = self.cands.iter().map(|c| (c.chunk, (0..self.words.len()).filter_map(|w| self.of(w, c.chunk).map(|p| exact(self.words[w].idf, p.tf as u32, if p.dl & CODED == 0 { p.dl as u32 } else { c.dl }, self.avg))).sum::<i64>())).collect();
        self.done(got);
    }
    fn done(&mut self, mut got: Vec<(u32, i64)>) {
        got.retain(|g| g.1 > 0); got.sort_unstable_by_key(|g| (-g.1, g.0)); got.truncate(self.k);
        for (c, s) in got { self.out.extend((c as i64).to_le_bytes()); self.out.extend(s.to_le_bytes()); }
        self.stage = Stage::Done;
    }
    // ---- one word for a caller of everything: its best postings stand first ----------------------------------------------------
    fn start_best(&mut self, all: bool) -> bool {
        if self.avg == 0.0 { self.weights(false); }
        let bigs = &self.words[0].bigs; let mut v: Vec<(u16, usize, usize)> = bigs.iter().enumerate().flat_map(|(g, b)| b.hb.iter().enumerate().map(move |(i, &q)| (q, g, i))).collect();
        v.sort_unstable_by(|a, b| b.0.cmp(&a.0).then(a.1.cmp(&b.1)).then(a.2.cmp(&b.2)));
        let due = self.k + self.k / 8 + 64 + if self.gone.is_empty() { 0 } else { self.k / 8 };
        if v.len() * 64 < due { return false; }
        let mut take = vec![0usize; bigs.len()]; for (i, x) in v.iter().enumerate() { if !all && i * 64 >= due { break; } take[x.1] = take[x.1].max(x.2 + 1); }
        self.want_gone(!self.everything);
        for (g, t) in take.into_iter().enumerate() { let b = &self.words[0].bigs[g]; let (a, n) = (b.h_addr, (t * 64).min(b.h_n as usize)); self.want(a, 8 * n, Tag::Best(g, n)); }
        self.ask(Stage::Best); true
    }
    fn best(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        let (mut got, mut left, mut more) = (vec![], 0f64, false); self.dead.clear(); let (n, total) = (self.n, self.total); let mut each = each; if let Some(x) = each.iter().position(|x| !matches!(x.0, Tag::Gone(_))) { for (tag, r) in each.drain(..x) { if let Tag::Gone(i) = tag { self.take_gone(i, &buf[r]); } } }
        if !self.everything { self.avg = self.total as f64 / self.n.max(1) as f64; } let idf = self.words[0].idf; let vis = std::mem::take(&mut self.vis); let sees = |c: u32| self.everything || { let v = vis.partition_point(|y| y.1 < c); v < vis.len() && vis[v].0 <= c };
        for (tag, r) in each { match tag {
            Tag::Best(g, n) => {
                for x in buf[r].chunks(8) { let c = u32_at(x, 0); if self.dead.binary_search(&c).is_err() && sees(c) { got.push((c, exact(idf, u16_at(x, 4) as u32, u16_at(x, 6) as u32, self.avg))); } }
                let b = &self.words[0].bigs[g]; if n < b.df as usize { left = left.max(up(*b.hb.get(n / 64).unwrap_or(b.hb.last().unwrap()), b.avg0, self.avg)); } more |= n < b.h_n as usize;
            }
            _ => unreachable!(),
        } }
        for p in &self.words[0].full { if self.dead.binary_search(&p.chunk).is_err() && sees(p.chunk) { got.push((p.chunk, exact(idf, p.tf as u32, p.dl as u32, self.avg))); } }
        self.vis = vis; got.sort_unstable_by_key(|g| (-g.1, g.0));
        if left == 0.0 || (got.len() >= self.k && got[self.k - 1].1 as f64 > (idf * 2.2 * left * UNIT) * (1.0 + 1e-9) + 1.0) { return self.done(got); }
        (self.n, self.total) = (n, total); if more && self.start_best(true) { return; }
        self.dead.clear(); if !self.everything { return self.ask_wide(); }
        if self.words[0].bigs.iter().any(|b| b.t.is_some()) { self.start_tiers() } else { self.start_lists(u64::MAX) }
    }
    // ---- the same for a caller of part who reads much: first, how many live chunks they read hold each word ---------------------
    fn tiers_came(&mut self, b: &[u8]) {
        let mut at = 0; while at < b.len() { let (o, no, l) = (be32(&b[at..]) as usize - 1, be32(&b[at + 4..]), be32(&b[at + 8..]) as usize); at += 12; let seg = self.segs.iter().position(|s| s.no == no).unwrap(); if l > 0 { if let Some(x) = self.words[o].bigs.iter_mut().find(|x| x.seg == seg) { if self.spend.is_some() { x.strong = Some(strong(&b[at..at + l])) } else { x.t = Some(tiers(&b[at..at + l])) } } } at += l; }
    }
    fn cut_short_lists(&mut self) {
        for w in 0..self.words.len() { let full = std::mem::take(&mut self.words[w].full); let (vis, dead) = (&self.vis, &self.dead); self.words[w].full = full.into_iter().filter(|p| { let v = vis.partition_point(|x| x.1 < p.chunk); v < vis.len() && vis[v].0 <= p.chunk && dead.binary_search(&p.chunk).is_err() }).collect(); }
    }
    /// Whether some chunk numbers are read whole with none dead (2), in part (1) or not at all (0).
    fn cover(&self, v: &mut usize, a: u32, z: u32) -> u8 {
        while *v < self.vis.len() && self.vis[*v].1 < a { *v += 1; }
        if *v == self.vis.len() || self.vis[*v].0 > z { return 0; }
        let g = self.dead.partition_point(|&x| x < a); if self.vis[*v].0 <= a && self.vis[*v].1 >= z && (g == self.dead.len() || self.dead[g] > z) { 2 } else { 1 }
    }
    fn widened(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        for (tag, r) in each { if let Tag::Gone(i) = tag { self.take_gone(i, &buf[r]); } }
        self.cut_short_lists(); self.known = true;
        if self.n <= 0 { self.stage = Stage::Done; return; }
        if self.spend.is_some() { return self.spend_now(); }
        if self.corpus { return self.start_tiers(); }
        for w in 0..self.words.len() { self.words[w].live = self.words[w].full.len() as u64; for g in 0..self.words[w].bigs.len() {
            if self.words[w].bigs[g].t.is_none() { self.words[w].bigs[g].here = true; let b = &self.words[w].bigs[g]; let (a, l) = (b.d_addr, b.d_end); self.want(a, l as usize, Tag::Super(w, g, usize::MAX)); continue; }
            let mut v = 0;
            for x in 0..self.words[w].bigs[g].sup.len() { let b = &self.words[w].bigs[g]; match self.cover(&mut v, b.sup[x].0, b.super_next(x) - 1) { 0 => {} 2 => self.words[w].live += (b.df as u64 - (x * SUPER) as u64).min(SUPER as u64), _ => { let (a, l) = (b.d_addr + b.sup[x].1 as u64, b.sup[x].2); self.want(a, l as usize, Tag::Dir(w, g, x)); } } }
        } }
        self.ask(Stage::Around);
    }
    fn around(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        for (tag, r) in each { match tag {
            Tag::Super(w, g, _) => { self.whole_list(w, g, &buf[r]); }
            Tag::Dir(w, g, x) => { let mut v = 0; for k in self.words[w].bigs[g].blocks(x, &buf[r]) { match self.cover(&mut v, k.first, k.first + k.univ - 1) { 0 => {} 2 => self.words[w].live += k.n as u64, _ => self.want(k.off, k.len as usize, Tag::Count(w, k)) } } }
            _ => unreachable!(),
        } }
        let mut from = 0u64; for (i, p) in self.pieces.iter().enumerate() { from += p.1 as u64; if from > PART { self.groups.push(i + 1); from = 0; } }
        self.ask(Stage::Count);
    }
    fn counted(&mut self) { for w in &mut self.words { w.live += w.seen.len() as u64; } self.start_tiers(); }
    /// Every readable live posting of a word that has no tiers in a segment.
    fn whole_list(&mut self, w: usize, g: usize, d: &[u8]) {
        let b = &self.words[w].bigs[g]; let bs: Vec<Blk> = (0..b.sup.len()).flat_map(|s| b.blocks(s, &d[b.sup[s].1 as usize..])).collect(); let base = b.d_addr; let mut v = 0;
        for k in &bs { Self::take_block(&self.vis, &mut v, &self.dead, &mut self.words[w].seen, k, &d[(k.off - base) as usize..][..k.len as usize]); }
    }
    // ---- several words for a caller of much: the best tiers of each, and the rest looked up -------------------------------------
    fn start_tiers(&mut self) {
        if self.avg == 0.0 { self.weights(!self.everything && !self.corpus); }
        let avg = self.avg; let mut stripes = vec![];
        for w in &mut self.words {
            w.most = w.bigs.iter().map(|b| up(b.umax, b.avg0, avg)).chain(w.full.iter().map(|p| near(p.tf as f64, p.dl as f64, avg))).fold(0.0, f64::max) * w.idf * 2.2;
            for b in &mut w.bigs { if let Some(t) = &b.t { stripes.extend(t.s0..t.s0 + t.ns); let g = w.idf * 2.2; b.ups = t.hi.iter().map(|&q| g * up(q, b.avg0, avg)).collect(); b.downs = t.lo.iter().map(|&q| g * down(q, b.avg0, avg)).collect(); b.depth = t.nt; } }
        }
        stripes.sort_unstable(); stripes.dedup(); stripes.retain(|&s| self.read_in(s) > 0);
        if !self.known { self.want_gone(false); }
        // The short lists alone may already fix the least score that counts.
        let rest: f64 = self.words.iter().filter(|w| !w.bigs.is_empty()).map(|w| w.most).sum();
        let floor = self.floor(true); if floor > rest * (1.0 + SLACK) && (self.known || (self.everything && self.gone.is_empty())) { self.theta = floor; self.cut = self.words.iter().map(|w| w.most * (1.0 + SLACK)).collect(); self.short_only(); return; }
        for w in 0..self.words.len() { for g in 0..self.words[w].bigs.len() { let b = &self.words[w].bigs[g]; if b.t.is_none() && !b.here { let (a, l) = (b.d_addr, b.d_end); self.want(a, l as usize, Tag::Super(w, g, usize::MAX)); } } }
        // A few stripes, spread by how much of them the caller reads.
        let mut sums = vec![]; let mut sum = 0u64; for &s in &stripes { sum += self.read_in(s); sums.push(sum); }
        let few = (stripes.len() / 16).clamp(2, 8); let mut some: Vec<u32> = (0..few).map(|i| { let at = (2 * i + 1) as u64 * sum / (2 * few) as u64; stripes[sums.partition_point(|&x| x <= at).min(stripes.len() - 1)] }).collect(); some.dedup();
        for s in some { self.want_stripe(s, true); }
        self.ask(Stage::Sample);
    }
    /// How many chunk numbers of a stripe the caller reads.
    fn read_in(&self, s: u32) -> u64 { let (a, b) = (((s as u64) << STRIPE) + 1, ((s as u64) + 1) << STRIPE); let v = self.vis.partition_point(|x| (x.1 as u64) < a); self.vis[v..].iter().take_while(|x| x.0 as u64 <= b).map(|x| (x.1 as u64).min(b) - (x.0 as u64).max(a) + 1).sum() }
    fn want_stripe(&mut self, s: u32, all: bool) {
        for w in 0..self.words.len() { for g in 0..self.words[w].bigs.len() { let b = &self.words[w].bigs[g]; if let Some(t) = &b.t { if s >= t.s0 && s < t.s0 + t.ns {
            let i = (s - t.s0) as usize; let l = if all { (t.offs[i + 1] - t.offs[i]) as usize } else { let n = b.depth; t.counts[i * t.nt..i * t.nt + n].iter().map(|&n| ef_len(n as usize, SPAN as u32)).sum() };
            let a = t.addr + t.offs[i]; if l > 0 { self.want(a, l, Tag::Stripe(s, w, g)); }
        } } } }
    }
    /// The k-th best score that the complete lists alone promise.
    fn floor(&self, short: bool) -> f64 {
        let lists: Vec<(f32, &Vec<P>)> = self.words.iter().filter(|w| !short || w.bigs.is_empty()).map(|w| ((w.idf * 2.2) as f32, if short { &w.full } else { &w.seen })).collect();
        let mut v: Vec<(u32, f32)> = lists.iter().flat_map(|(g, l)| l.iter().map(move |p| (p.chunk, g * self.bounds(p).0))).filter(|x| self.dead.binary_search(&x.0).is_err()).collect();
        if v.len() < self.k { return 0.0; }
        v.sort_unstable_by_key(|x| x.0); let mut s: Vec<f32> = vec![]; let mut on = 0; for (c, x) in v { if c == on { *s.last_mut().unwrap() += x; } else { s.push(x); on = c; } }
        kth(&mut s, self.k) * (1.0 - SLACK)
    }
    /// Only chunks of the short lists can rank. Every other word is looked up for them.
    fn short_only(&mut self) {
        self.pieces.clear(); self.tags.clear(); for w in &mut self.words { let full = std::mem::take(&mut w.full); w.seen.extend(full); w.seen.sort_unstable_by_key(|p| p.chunk); }
        let mut all: Vec<u32> = self.words.iter().filter(|w| w.bigs.is_empty()).flat_map(|w| w.seen.iter().map(|p| p.chunk)).collect(); all.sort_unstable(); all.dedup();
        for c in all { self.add(c, None); }
        self.loose = self.cut.clone(); self.weigh();
    }
    fn stripe_mask(&self, s: u32, m: &mut [u64]) {
        let (a, b) = (((s as u64) << STRIPE) + 1, ((s as u64) + 1) << STRIPE);
        if self.everything { m.fill(!0); } else {
            m.fill(0); let mut v = self.vis.partition_point(|x| (x.1 as u64) < a);
            while v < self.vis.len() && self.vis[v].0 as u64 <= b { let (x, y) = ((self.vis[v].0 as u64).max(a) - a, (self.vis[v].1 as u64).min(b) - a); let (i, j) = ((x / 64) as usize, (y / 64) as usize); let (p, q) = (!0u64 << (x % 64), !0u64 >> (63 - y % 64)); if i == j { m[i] |= p & q; } else { m[i] |= p; m[i + 1..j].fill(!0); m[j] |= q; } v += 1; }
        }
        let mut g = self.dead.partition_point(|&x| (x as u64) < a); while g < self.dead.len() && self.dead[g] as u64 <= b { let x = self.dead[g] as u64 - a; m[(x / 64) as usize] &= !(1 << (x % 64)); g += 1; }
    }
    fn sampled(&mut self, buf: Vec<u8>, each: Vec<(Tag, std::ops::Range<usize>)>) {
        for (tag, r) in &each { match *tag {
            Tag::Gone(i) => self.take_gone(i, &buf[r.clone()]),
            Tag::Super(w, g, _) => self.whole_list(w, g, &buf[r.clone()]),
            Tag::Stripe(s, w, g) => self.sample_tags.push((s, w, g, r.start)),
            _ => unreachable!(),
        } }
        self.sample = buf;
        self.cut_short_lists(); self.known = true; for w in &mut self.words { let full = std::mem::take(&mut w.full); w.seen.extend(full); w.seen.sort_unstable_by_key(|p| p.chunk); }
        self.tick("sample decoded"); self.choose();
    }
    /// From a few whole stripes: about where the k-th score will stand, and how deep each word is worth reading.
    fn choose(&mut self) {
        let m = self.words.len().min(KINDS); let mut stripes: Vec<u32> = self.sample_tags.iter().map(|t| t.0).collect(); stripes.sort_unstable(); stripes.dedup();
        let mut mask = vec![0u64; SPAN / 64]; let mut kinds = Kinds::new(4 * m); let mut keys = vec![0u64; SPAN]; let mut seen = 0u64;
        // The least a tier is worth in any segment: a tier has other edges in each. A posting outside the tiers counts as the best tier it reaches.
        let least: Vec<Vec<f64>> = self.words.iter().map(|w| { let mut l: Vec<f64> = vec![]; for b in &w.bigs { for (x, &d) in b.downs.iter().enumerate() { if x < l.len() { l[x] = l[x].min(d); } else { l.push(d); } } } l }).collect();
        for &s in &stripes {
            self.stripe_mask(s, &mut mask); keys.fill(0);
            let base = s << STRIPE; seen += self.read_in(s);
            for &(_, w, g, at) in self.sample_tags.iter().filter(|t| t.0 == s && t.1 < m) {
                let t = self.words[w].bigs[g].t.as_ref().unwrap(); let i = (s - t.s0) as usize; let mut o = at;
                for x in 0..t.nt { let n = t.counts[i * t.nt + x] as usize; let v = (x as u64 + 1) << (4 * w); ef_each(&self.sample[o..], n, SPAN as u32, |_, p| keys[p as usize & (SPAN - 1)] |= v); o += ef_len(n, SPAN as u32); }
            }
            for w in 0..m { let l = &self.words[w].seen; let g = self.words[w].idf * 2.2; let most = self.words[w].most; let mut i = l.partition_point(|p| p.chunk <= base); while i < l.len() && l[i].chunk <= base + SPAN as u32 { let a = self.bounds(&l[i]).0; let q = if least[w].is_empty() { ((a as f64 * g / most * 15.0) as u64).clamp(1, 15) } else { least[w].iter().position(|&x| x <= a as f64 * g * (1.0 - SLACK)).map_or(0, |x| x as u64 + 1) }; keys[(l[i].chunk - 1) as usize & (SPAN - 1)] |= q << (4 * w); i += 1; } }
            for (i, x) in keys.chunks(64).enumerate() { let mut l = mask[i]; while l != 0 { let j = l.trailing_zeros() as usize; if x[j] != 0 { kinds.add(x[j]); } l &= l - 1; } }
        }
        self.tick("kinds"); let all: u64 = self.vis.iter().map(|v| (v.1 - v.0 + 1) as u64).sum(); let share = (seen as f64 / all as f64).min(1.0);
        // What a tier is worth: under its word's first segment, which holds nearly all of it.
        let tiers: Vec<Tier> = self.words.iter().map(|w| { let b = w.bigs.iter().filter(|b| b.t.is_some()).max_by_key(|b| b.df)?; let t = b.t.as_ref().unwrap();
            let bytes = (0..t.nt).map(|i| w.bigs.iter().filter_map(|b| b.t.as_ref()).map(|t| *t.bytes.get(i).unwrap_or(&0) as f64).sum()).collect(); Some((b.ups.clone(), b.downs.clone(), bytes)) }).collect();
        let most = &self.words.iter().map(|w| w.most).collect::<Vec<_>>(); let full: Vec<bool> = tiers.iter().map(|t| t.is_none()).collect();
        let part = |w: usize, x: u64| -> usize { (x >> (4 * w) & 15) as usize };
        let rows = kinds.rows();
        let mut mids: Vec<(f64, u32)> = rows.iter().map(|&(x, n)| ((0..m).map(|w| match (part(w, x), &tiers[w]) { (0, _) => 0.0, (t, Some(v)) => { let t = (t - 1).min(v.0.len() - 1); (v.0[t] + v.1[t]) / 2.0 } (q, None) => (q as f64 + 0.5) / 15.0 * most[w] }).sum::<f64>(), n)).collect();
        mids.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
        let due = self.k as f64 * share;
        let guess = guessed(&mids, due);
        if self.theta == 0.0 {
            // What the chunks met so far promise for certain, for the case that the guess was too high.
            let mut lows: Vec<(f64, u32)> = rows.iter().map(|&(x, n)| ((0..m).map(|w| match (part(w, x), &tiers[w]) { (0, _) => 0.0, (t, Some(_)) => least[w].get(t - 1).copied().unwrap_or(0.0), (1, None) => 0.0, (q, None) => q as f64 / 15.0 * most[w] }).sum::<f64>(), n)).collect();
            lows.sort_unstable_by(|a, b| b.0.total_cmp(&a.0)); let mut s = 0; self.sure = lows.iter().find(|x| { s += x.1 as usize; s >= self.k }).map_or(0.0, |x| x.0 * (1.0 - SLACK)).max(self.floor(false));
            self.theta = guess.max(self.sure);
        }
        let bytes = self.pick(&rows, &tiers, &full, share); self.loose = self.cut.clone();
        // Much to read: an eighth of it first, for a better guess. The statements left must still suffice for a second try.
        self.plan = if self.again == 0 && self.theta > self.sure && bytes > 1e6 && self.asked <= 3 { Some(Plan { rows, tiers, full, share }) } else { None };
        self.tick("picked"); self.start_main(&stripes); self.tick("sample stripes");
    }
    /// The least score guessed again from the stripes read so far, and with it how deep the rest is read.
    fn raise(&mut self) {
        let m = self.words.len(); let p = self.plan.take().unwrap(); let rest = std::mem::take(&mut self.later);
        let left: u64 = rest.iter().map(|&s| self.read_in(s)).sum(); let all: u64 = self.vis.iter().map(|v| (v.1 - v.0 + 1) as u64).sum(); let share = 1.0 - left as f64 / all as f64;
        let mut mids: Vec<(f64, u32)> = self.cands.iter().enumerate().map(|(i, c)| { let open: f64 = (0..m).filter(|w| self.slots[i * m + w].kind == Kind::Unseen).map(|w| self.cut[w]).sum(); ((c.lo as f64 + c.hi as f64 - open) / 2.0, 1) }).collect();
        mids.sort_unstable_by(|a, b| b.0.total_cmp(&a.0)); let guess = guessed(&mids, self.k as f64 * share); self.theta = self.theta.max(guess); self.trim();
        self.pick(&p.rows, &p.tiers, &p.full, p.share); for (l, &c) in self.loose.iter_mut().zip(&self.cut) { *l = l.max(c); }
        self.over(rest);
    }
    /// Gives back how many bytes the depth it chose is expected to read.
    fn pick(&mut self, rows: &[(u64, u32)], tiers: &[Tier], full: &[bool], share: f64) -> f64 {
        let m = self.words.len(); let step = rows.len() / 4096 + 1; let theta = self.theta;
        // What a look costs, told in bytes of a stream: 3.3 us of the server's time a slice, against 14 ns a byte sent and read.
        let price = (500.0, 650.0);
        // depth[w] tiers are read. What stays unread is worth at most the best tier left out.
        let mut depth: Vec<usize> = tiers.iter().map(|t| t.as_ref().map_or(0, |t| t.0.len())).collect();
        let left = |w: usize, d: usize| -> f64 { tiers[w].as_ref().map_or(0.0, |t| t.0.get(d).copied().unwrap_or(0.0)) };
        let cost = |depth: &[usize]| -> f64 {
            if (0..m).map(|w| left(w, depth[w])).sum::<f64>() >= theta * (1.0 - 4.0 * SLACK) { return f64::INFINITY; }
            let mut c: f64 = (0..m).filter(|&w| !full[w]).map(|w| tiers[w].as_ref().unwrap().2[..depth[w]].iter().sum::<f64>()).sum::<f64>() * 1.3; let mut looks = 0.0;
            for (x, n) in rows.iter().step_by(step) {
                let (mut hi, mut open) = (0.0, 0u32);
                for w in 0..m.min(KINDS) { let t = (x >> (4 * w) & 15) as usize; match &tiers[w] { None => if t > 0 { hi += (t as f64 + 0.5) / 15.0 * self.words[w].most }, Some(v) => if t > 0 && t <= depth[w] { hi += v.0[(t - 1).min(v.0.len() - 1)] } else if depth[w] < v.0.len() { hi += v.0[depth[w]]; open += 1; } } }
                if hi >= theta { looks += *n as f64 * (price.0 + price.1 * open as f64); }
            }
            c += looks * step as f64 / share; c
        };
        let mut now = cost(&depth);
        if theta > 0.0 { loop {
            let mut best = (now, usize::MAX, 0);
            for w in 0..m.min(KINDS) { if full[w] { continue; } for by in [1usize, 2, 4] { if depth[w] >= by { depth[w] -= by; let c = cost(&depth); if c < best.0 { best = (c, w, by); } depth[w] += by; } } }
            if best.1 == usize::MAX { break; }
            depth[best.1] -= best.2; now = best.0;
        } }
        self.cut = (0..m).map(|w| if full[w] { 0.0 } else { left(w, depth[w]) }).collect();
        self.deepen();
        self.notes.push_str(&format!("least {:.4}, depth {:?}; ", theta, depth));
        (0..m).filter(|&w| !full[w]).map(|w| tiers[w].as_ref().unwrap().2[..depth[w]].iter().sum::<f64>()).sum()
    }
    /// How many tiers of a word are read in each segment: those that can give more than its cut.
    fn deepen(&mut self) { for (w, &c) in self.words.iter_mut().zip(&self.cut) { for b in &mut w.bigs { b.depth = b.ups.iter().filter(|&&u| u > c).count(); } } }
    fn start_main(&mut self, done: &[u32]) {
        self.scale = 30000.0 / self.words.iter().map(|w| w.most).sum::<f64>().max(1e-9); self.cands.clear(); self.slots.clear();
        let mut stripes: Vec<u32> = self.words.iter().flat_map(|w| w.bigs.iter().filter_map(|b| b.t.as_ref()).flat_map(|t| t.s0..t.s0 + t.ns)).chain(self.words.iter().flat_map(|w| w.seen.iter().map(|p| (p.chunk - 1) >> STRIPE))).collect(); stripes.sort_unstable(); stripes.dedup(); stripes.retain(|&s| self.read_in(s) > 0);
        self.acc = vec![0; SPAN];
        // The stripes of the sample are here already, whole.
        let sample = std::mem::take(&mut self.sample); let tags = std::mem::take(&mut self.sample_tags);
        for &s in done { let l: Vec<_> = tags.iter().filter(|t| t.0 == s).map(|t| (t.1, t.2, &sample[t.3..])).collect(); self.stripe(s, &l, true); }
        self.sample = sample; self.sample_tags = tags;
        stripes.retain(|s| done.binary_search(s).is_err());
        if self.plan.is_some() && stripes.len() >= 24 { let (a, b): (Vec<_>, Vec<_>) = stripes.into_iter().enumerate().partition(|(i, _)| i % 8 == 3); stripes = a.into_iter().map(|x| x.1).collect(); self.later = b.into_iter().map(|x| x.1).collect(); }
        self.over(stripes);
    }
    fn over(&mut self, stripes: Vec<u32>) {
        let mut from = 0u64;
        for s in stripes {
            let n = self.pieces.len(); self.want_stripe(s, false);
            if self.pieces.len() == n { self.stripe(s, &[], false); continue; }
            from += self.pieces[n..].iter().map(|p| p.1 as u64).sum::<u64>(); if from > PART { self.groups.push(self.pieces.len()); from = 0; }
        }
        self.ask(Stage::Main);
    }
    fn main_part(&mut self, b: &[u8]) {
        let (from, to) = (if self.part == 0 { 0 } else { self.groups[self.part - 1] }, self.groups[self.part]); let mut at = 0; let mut i = from;
        let want: u64 = self.pieces[from..to].iter().map(|p| p.1 as u64).sum(); assert_eq!(want, b.len() as u64, "the store gave fewer bytes than its lists name");
        while i < to {
            let Tag::Stripe(s, _, _) = self.tags[i] else { unreachable!() }; let mut l = vec![];
            while i < to { let Tag::Stripe(x, w, g) = self.tags[i] else { unreachable!() }; if x != s { break; } l.push((w, g, &b[at..at + self.pieces[i].1 as usize])); at += self.pieces[i].1 as usize; i += 1; }
            self.stripe(s, &l, false);
        }
    }
    fn stripe(&mut self, s: u32, lists: &[(usize, usize, &[u8])], all: bool) {
        let mut acc = std::mem::take(&mut self.acc);
        let least = if self.theta > 0.0 { ((self.theta * (1.0 - SLACK) * self.scale).floor() as i16).max(1) } else { 1 };
        let t0 = std::time::Instant::now();
        let hits = if fast() { unsafe { self.add_fast(s, lists, all, &mut acc, least) } } else { self.add_up(s, lists, all, &mut acc, least) };
        self.acc = acc; let t1 = std::time::Instant::now(); self.spent[0] += (t1 - t0).as_secs_f64() * 1e3; self.spent[2] += hits.len() as f64;
        if hits.is_empty() { return; }
        let mut mask = vec![0u64; SPAN / 64]; self.stripe_mask(s, &mut mask); let base = s << STRIPE;
        let lists: Vec<Held> = lists.iter().map(|&(w, g, d)| {
            let b = &self.words[w].bigs[g]; let t = b.t.as_ref().unwrap(); let i = (s - t.s0) as usize; let c = &t.counts[i * t.nt..][..t.nt]; let mut o = 0;
            let ids: Vec<(usize, usize, usize)> = c.iter().map(|&n| { let l = ef_len(n as usize, SPAN as u32); o += l; (o - l, l, n as usize) }).collect(); let mut a = (t.addr + t.offs[i] + o as u64) * 8;
            let bits = (0..t.nt).map(|y| { a += (c[y] as u64 * t.width[y] as u64 + 7) / 8 * 8; a - (c[y] as u64 * t.width[y] as u64 + 7) / 8 * 8 }).collect(); Held { w, g, n: if all { t.nt } else { b.depth }, ids, bits, d }
        }).collect();
        for x in hits { if mask[(x / 64) as usize] >> (x % 64) & 1 == 1 { self.add(base + x + 1, Some((&lists, all))); } }
        self.spent[1] += t1.elapsed().as_secs_f64() * 1e3;
        if self.cands.len() > 60_000.max(6 * self.k) { let mut v: Vec<f32> = self.cands.iter().map(|c| c.lo).collect(); let t = kth(&mut v, self.k); self.keep(t); if self.cands.len() > 30_000.max(3 * self.k) { self.theta = self.theta.max(t * (1.0 - SLACK)); } }
    }
    #[cfg_attr(target_arch = "x86_64", target_feature(enable = "avx2,bmi1,bmi2,lzcnt,popcnt"))]
    unsafe fn add_fast(&self, s: u32, lists: &[(usize, usize, &[u8])], all: bool, acc: &mut [i16], least: i16) -> Vec<u32> { self.add_up(s, lists, all, acc, least) }
    /// The greatest score each chunk of a stripe can have, and the chunks where that is enough.
    #[inline(always)]
    fn add_up(&self, s: u32, lists: &[(usize, usize, &[u8])], all: bool, acc: &mut [i16], least: i16) -> Vec<u32> {
        let sc = self.scale; let unread: Vec<i16> = (0..self.words.len()).map(|w| if all { 0 } else { (self.cut[w] * sc).ceil() as i16 }).collect();
        acc.fill(unread.iter().sum());
        for &(w, g, d) in lists {
            let b = &self.words[w].bigs[g]; let t = b.t.as_ref().unwrap(); let i = (s - t.s0) as usize; let n = if all { t.nt } else { b.depth }; let mut o = 0;
            for x in 0..n { let c = t.counts[i * t.nt + x] as usize; let l = ef_len(c, SPAN as u32); let v = ((b.ups[x] * sc).ceil() as i16 - unread[w]).max(0); ef_each(&d[o..o + l], c, SPAN as u32, |_, p| unsafe { *acc.get_unchecked_mut(p as usize & (SPAN - 1)) += v }); o += l; }
        }
        let base = s << STRIPE;
        for (v, w) in self.words.iter().enumerate() { let mut i = w.seen.partition_point(|p| p.chunk <= base); while i < w.seen.len() && w.seen[i].chunk <= base + SPAN as u32 { acc[(w.seen[i].chunk - 1) as usize & (SPAN - 1)] += (((self.bounds(&w.seen[i]).1 as f64 * w.idf * 2.2).min(w.most) * sc * (1.0 + 1e-6)).ceil() as i16 - unread[v]).max(0); i += 1; } }
        let mut out = vec![];
        for (i, v) in acc.chunks(64).enumerate() { if v.iter().fold(i16::MIN, |a, &x| a.max(x)) >= least { for (j, &x) in v.iter().enumerate() { if x >= least { out.push((i * 64 + j) as u32); } } } }
        out
    }
    /// A chunk that may rank: what is known of each word in it.
    fn add(&mut self, chunk: u32, from: Option<(&[Held], bool)>) {
        let m = self.words.len(); let (mut lo, mut hi) = (0f64, 0f64); let at = self.slots.len(); let x = (chunk - 1) & (SPAN as u32 - 1);
        for w in 0..m {
            let word = &self.words[w]; let gain = word.idf * 2.2; let mut slot = Slot { kind: Kind::Absent, tier: 0, big: 0, tf: 0, bit: 0 };
            if let Some(p) = self.of(w, chunk) { let (a, b) = self.bounds(&p); lo += gain * a as f64; hi += gain * b as f64; slot.kind = Kind::Known; slot.tf = p.tf; }
            else if let Some(g) = word.bigs.iter().position(|b| chunk >= b.first && chunk <= b.last && (b.t.is_some() || from.is_none())) {
                let b = &word.bigs[g]; slot.big = g as u16; let mut unread = true;
                if let (Some((lists, all)), Some(t)) = (from, &b.t) {
                    unread = !all && b.depth < t.nt;
                    if let Some(l) = lists.iter().find(|l| l.w == w && l.g == g) {
                        for y in 0..l.n { let (o, e, c) = l.ids[y]; if let Some(j) = ef_find(&l.d[o..o + e], c, SPAN as u32, x) { slot.kind = Kind::Tier; slot.tier = y as u8; slot.bit = l.bits[y] + j as u64 * t.width[y] as u64; lo += b.downs[y]; hi += b.ups[y]; break; } }
                    }
                }
                if slot.kind == Kind::Absent && unread { slot.kind = Kind::Unseen; hi += self.cut[w]; }
            }
            self.slots.push(slot);
        }
        if hi < self.theta * (1.0 - SLACK) { self.slots.truncate(at); return; }
        self.cands.push(Cand { chunk, dl: 0, lo: lo as f32, hi: hi as f32 });
    }
    fn keep(&mut self, least: f64) {
        let (m, t) = (self.words.len(), (least * (1.0 - SLACK)) as f32); let mut o = 0;
        for i in 0..self.cands.len() { if self.cands[i].hi >= t { self.cands[o] = self.cands[i]; self.slots.copy_within(i * m..i * m + m, o * m); o += 1; } }
        self.cands.truncate(o); self.slots.truncate(o * m);
    }
    /// Drops what cannot rank. The k-th best of what is promised so far is proven, whatever becomes of the guess.
    fn trim(&mut self) {
        let mut v: Vec<f32> = self.cands.iter().map(|c| c.lo).collect(); if v.len() >= self.k { self.sure = self.sure.max(kth(&mut v, self.k) * (1.0 - SLACK)); }
        self.keep(self.theta.max(self.sure));
    }
    /// The guess was too high, and it shows: fewer chunks than asked for can still reach it.
    fn too_high(&self) -> bool { self.again == 0 && self.theta > self.sure && self.cands.len() < self.k }
    fn once_more(&mut self) {
        self.again = 1; self.plan = None; self.later.clear(); self.theta = self.sure; self.notes.push_str("again; "); self.pieces.clear(); self.tags.clear();
        if self.sample_tags.is_empty() { self.cands.clear(); self.slots.clear(); }
        if self.theta == 0.0 { self.cut = vec![0.0; self.words.len()]; self.loose = self.cut.clone(); self.deepen(); let mut done: Vec<u32> = self.sample_tags.iter().map(|t| t.0).collect(); done.sort_unstable(); done.dedup(); self.start_main(&done) } else { self.choose() }
    }
    /// Bounds drawn again from what is known, and the chunks that still can rank.
    fn sharpen(&mut self) {
        let m = self.words.len();
        for i in 0..self.cands.len() {
            let dl = self.cands[i].dl; let (mut lo, mut hi) = (0f64, 0f64);
            for w in 0..m {
                let gain = self.words[w].idf * 2.2; let s = &mut self.slots[i * m + w];
                match s.kind {
                    Kind::Absent => {}
                    Kind::Unseen => hi += self.loose[w],
                    Kind::Known => { let x = gain * near(s.tf as f64, dl as f64, self.avg); lo += x; hi += x; }
                    Kind::Tier => { // which counts give this tier at this length
                        let b = &self.words[w].bigs[s.big as usize]; let t = b.t.as_ref().unwrap(); let (y, norm) = (s.tier as usize, 0.3 + 0.9 * dl as f64 / b.avg0);
                        let q = |tf: u32| (near(tf as f64, dl as f64, b.avg0) * 65535.0) as u16; let l = t.lo[y] as f64 / 65535.0; let mut a = ((norm * l / (1.0 - l)).floor() as u32).saturating_sub(1).max(t.tmin[y] as u32); while q(a) < t.lo[y] { a += 1; }
                        let mut z = a; while z + 1 <= t.tmin[y] as u32 + (1u32 << t.width[y]) - 1 && q(z + 1) < t.hi[y] { z += 1; }
                        if a == z { s.kind = Kind::Known; s.tf = a as u16; }
                        lo += gain * near(a as f64, dl as f64, self.avg); hi += gain * near(z as f64, dl as f64, self.avg);
                    }
                }
            }
            self.cands[i].lo = lo as f32; self.cands[i].hi = hi as f32;
        }
        self.trim();
    }
    fn weigh(&mut self) {
        self.trim();
        if self.too_high() { return self.once_more(); }
        let n = self.cands.len(); self.notes.push_str(&format!("stripes {:?}; {} may rank; ", self.spent, n));
        for i in 0..self.cands.len() { let a = self.lens_at(self.cands[i].chunk); self.want(a, 2, Tag::Length(i)); }
        if self.again > 0 || self.slots.iter().filter(|s| s.kind == Kind::Unseen).count() <= 400 { self.want_dirs(); }
        self.ask(Stage::Weigh);
    }
    fn want_dirs(&mut self) {
        let m = self.words.len(); let mut need = vec![];
        for (i, c) in self.cands.iter().enumerate() { for w in 0..m { let s = &mut self.slots[i * m + w]; if s.kind == Kind::Unseen { let b = &self.words[w].bigs[s.big as usize]; let x = b.sup.partition_point(|x| x.0 <= c.chunk); if x == 0 || c.chunk > b.last { s.kind = Kind::Absent; } else { need.push((w, s.big as usize, x - 1)); } } } }
        need.sort_unstable(); need.dedup();
        for (w, g, x) in need { let b = &self.words[w].bigs[g]; let (a, l) = (b.d_addr + b.sup[x].1 as u64, b.sup[x].2); self.want(a, l as usize, Tag::Dir(w, g, x)); }
    }
    fn looked(&mut self, buf: &[u8], each: Vec<(Tag, std::ops::Range<usize>)>) {
        let m = self.words.len(); let mut dirs: std::collections::HashMap<(usize, usize, usize), Vec<Blk>> = Default::default();
        for (tag, r) in each { let d = &buf[r]; match tag {
            Tag::Length(i) => self.cands[i].dl = u16_at(d, 0) as u32,
            Tag::Dir(w, g, x) => { dirs.insert((w, g, x), self.words[w].bigs[g].blocks(x, d)); }
            Tag::Bits(i, w) => { let s = &mut self.slots[i * m + w]; let t = self.words[w].bigs[s.big as usize].t.as_ref().unwrap(); s.tf = t.tmin[s.tier as usize] + get_bits(d, (s.bit % 8) as usize, t.width[s.tier as usize]) as u16; s.kind = Kind::Known; }
            Tag::Find(i, w, k) => { let c = self.cands[i].chunk; let s = &mut self.slots[i * m + w]; match k.find(d, c) { Some(tf) => { s.kind = Kind::Known; s.tf = tf as u16; } None => s.kind = Kind::Absent } }
            _ => unreachable!(),
        } }
        self.sharpen(); if self.too_high() { return self.once_more(); }
        for i in 0..self.cands.len() { for w in 0..m { let s = self.slots[i * m + w]; if s.kind == Kind::Tier { let t = self.words[w].bigs[s.big as usize].t.as_ref().unwrap(); let wd = t.width[s.tier as usize] as u64; self.want(s.bit / 8, ((s.bit % 8 + wd + 7) / 8) as usize, Tag::Bits(i, w)); } } }
        let open = self.slots.iter().any(|s| s.kind == Kind::Unseen);
        if open && dirs.is_empty() { self.want_dirs(); return self.ask(Stage::Look); }
        if open {
            for w in 0..m { for i in 0..self.cands.len() { let s = self.slots[i * m + w]; if s.kind == Kind::Unseen { let c = self.cands[i].chunk; let b = &self.words[w].bigs[s.big as usize]; let x = b.sup.partition_point(|x| x.0 <= c); let Some(bs) = (if x == 0 { None } else { dirs.get(&(w, s.big as usize, x - 1)) }) else { self.slots[i * m + w].kind = Kind::Absent; continue };
                let k = bs[bs.partition_point(|k| k.first <= c) - 1]; self.want(k.off, k.len as usize, Tag::Find(i, w, k)); } } }
        }
        if !self.pieces.is_empty() { return self.ask(Stage::LookAgain); }
        // Every count and length left is known.
        let got: Vec<(u32, i64)> = self.cands.iter().enumerate().map(|(i, c)| (c.chunk, (0..m).filter(|w| self.slots[i * m + w].kind == Kind::Known).map(|w| exact(self.words[w].idf, self.slots[i * m + w].tf as u32, c.dl, self.avg)).sum())).collect();
        let mut v: Vec<i64> = got.iter().map(|g| g.1).filter(|&s| s > 0).collect(); v.sort_unstable_by(|a, b| b.cmp(a)); let last = v.get(self.k - 1).copied();
        // The least score was a guess. When the k-th best stands under it, a chunk may have been passed over: once more, from a score that is sure.
        if self.theta > 0.0 && last.map_or(true, |s| (s as f64) < self.theta * UNIT) && self.again == 0 {
            self.sure = self.sure.max(last.map_or(0.0, |s| s as f64 / UNIT * (1.0 - 1e-9))); return self.once_more();
        }
        self.done(got);
    }
}
