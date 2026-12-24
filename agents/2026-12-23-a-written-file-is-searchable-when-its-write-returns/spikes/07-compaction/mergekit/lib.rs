//! The merge kernels the tree does not have, as a prototype behind a C ABI (called through ctypes).
//!
//! Three jobs, all single-threaded so that seconds are CPU seconds: decode posting rows to loose pairs, encode
//! sorted loose rows to blobs and blocks, and merge segments' sorted rows while dropping dead ids. A caller
//! passes packed columns; an answer is an `Out`, whose columns the caller reads and then frees.

const BLOCK: usize = 128;
const K1: f64 = 1.2;
const B: f64 = 0.75;

fn put(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 {
        out.push((v as u8 & 0x7f) | 0x80);
        v >>= 7;
    }
    out.push(v as u8);
}

fn get(data: &[u8], at: &mut usize) -> u64 {
    let (mut v, mut shift) = (0u64, 0);
    loop {
        let byte = data[*at];
        *at += 1;
        v |= u64::from(byte & 0x7f) << shift;
        if byte & 0x80 == 0 {
            return v;
        }
        shift += 7;
    }
}

/// Decode one count-prefixed delta blob onto `ids`, keeping what `dead` (a bitmap over ids) does not name.
fn ids_of(data: &[u8], mut keep: impl FnMut(usize, i64)) {
    let mut at = 0;
    let count = get(data, &mut at) as usize;
    let mut id = 0i64;
    for i in 0..count {
        id += get(data, &mut at) as i64;
        keep(i, id);
    }
}

fn is_dead(dead: &[u8], id: i64) -> bool {
    dead.get(id as usize >> 3).is_some_and(|byte| byte >> (id & 7) & 1 == 1)
}

/// Packed answer columns: `key` (gram, or term ordinal), `no` (block), `count`, `weight`, and byte columns with ends.
#[derive(Default)]
pub struct Out {
    key: Vec<u32>,
    no: Vec<u32>,
    count: Vec<u32>,
    ends: [Vec<u64>; 3],
    data: [Vec<u8>; 3],
    df_key: Vec<u32>,
    df: Vec<u32>,
    idf: Vec<f64>,
    max_weight: Vec<f64>,
    summary_ends: Vec<u64>,
    summary: Vec<u8>,
}

impl Out {
    fn posting(&mut self, gram: u32, ids: &[i64]) {
        if ids.is_empty() {
            return;
        }
        let data = &mut self.data[0];
        put(data, ids.len() as u64);
        let mut last = 0;
        for &id in ids {
            put(data, (id - last) as u64);
            last = id;
        }
        self.key.push(gram);
        self.count.push(ids.len() as u32);
        self.ends[0].push(data.len() as u64);
    }

    fn term(&mut self, key: u32, rows: &[(i64, u32, u32)], avg_dl: f64, n_docs: f64) {
        if rows.is_empty() {
            return;
        }
        let df = rows.len() as f64;
        let idf = (1.0 + (n_docs - df + 0.5) / (df + 0.5)).ln();
        let (mut term_max, mut prev_first) = (0f64, 0i64);
        for (no, block) in rows.chunks(BLOCK).enumerate() {
            put(&mut self.data[0], block.len() as u64);
            let (mut last, mut max) = (0, 0f64);
            for &(id, tf, dl) in block {
                put(&mut self.data[0], (id - last) as u64);
                last = id;
                put(&mut self.data[1], u64::from(tf));
                put(&mut self.data[2], u64::from(dl));
                let norm = K1 * (1.0 - B + B * f64::from(dl) / avg_dl);
                max = max.max(idf * f64::from(tf) * (K1 + 1.0) / (f64::from(tf) + norm));
            }
            self.key.push(key);
            self.no.push(no as u32);
            self.count.push(block.len() as u32);
            for i in 0..3 {
                self.ends[i].push(self.data[i].len() as u64);
            }
            put(&mut self.summary, (block[0].0 - prev_first) as u64);
            self.summary.extend_from_slice(&max.to_le_bytes());
            prev_first = block[0].0;
            term_max = term_max.max(max);
        }
        self.df_key.push(key);
        self.df.push(rows.len() as u32);
        self.idf.push(idf);
        self.max_weight.push(term_max);
        self.summary_ends.push(self.summary.len() as u64);
    }
}

unsafe fn view<'a, T>(ptr: *const T, len: usize) -> &'a [T] {
    if len == 0 { &[] } else { std::slice::from_raw_parts(ptr, len) }
}

fn cell<'a>(ends: &[u64], data: &'a [u8], i: usize) -> &'a [u8] {
    &data[if i == 0 { 0 } else { ends[i - 1] as usize }..ends[i] as usize]
}

/// Posting rows to loose `(gram, id)` pairs in key order; the caller sizes the outputs by the summed counts.
#[no_mangle]
pub unsafe extern "C" fn explode(n: usize, key: *const u32, ends: *const u64, data: *const u8, len: usize, out_key: *mut u32, out_id: *mut i64) -> usize {
    let (key, ends, data) = (view(key, n), view(ends, n), view(data, len));
    let mut at = 0;
    for i in 0..n {
        ids_of(cell(ends, data, i), |_, id| {
            *out_key.add(at) = key[i];
            *out_id.add(at) = id;
            at += 1;
        });
    }
    at
}

/// Sorted loose gram rows to posting rows.
#[no_mangle]
pub unsafe extern "C" fn encode_grams(n: usize, key: *const u32, id: *const i64) -> *mut Out {
    let (key, id) = (view(key, n), view(id, n));
    let mut out = Out::default();
    let mut at = 0;
    while at < n {
        let end = at + key[at..].iter().take_while(|&&k| k == key[at]).count();
        out.posting(key[at], &id[at..end]);
        at = end;
    }
    Box::into_raw(Box::new(out))
}

/// Loose `(gram, id)` pairs to one packed row a file: `key` is the file, the blob its grams ascending.
#[no_mangle]
pub unsafe extern "C" fn pack_files(n: usize, key: *const u32, id: *const i64) -> *mut Out {
    let mut pairs: Vec<(i64, u32)> = view(id, n).iter().copied().zip(view(key, n).iter().copied()).collect();
    pairs.sort_unstable();
    let mut out = Out::default();
    for file in pairs.chunk_by(|a, b| a.0 == b.0) {
        let grams: Vec<i64> = file.iter().map(|p| i64::from(p.1) + 1).collect();
        out.posting(file[0].0 as u32, &grams);
    }
    Box::into_raw(Box::new(out))
}

/// How many of the packed rows hold every one of the sorted grams `want`.
#[no_mangle]
pub unsafe extern "C" fn files_holding(n: usize, ends: *const u64, data: *const u8, len: usize, want: *const i64, wanted: usize) -> usize {
    let (ends, data, want) = (view(ends, n), view(data, len), view(want, wanted));
    let mut held = 0;
    for i in 0..n {
        let row = cell(ends, data, i);
        let (mut at, mut gram, mut next) = (0, 0i64, 0);
        for _ in 0..get(row, &mut at) {
            gram += get(row, &mut at) as i64;
            if gram >= want[next] {
                if gram > want[next] {
                    break;
                }
                next += 1;
                if next == wanted {
                    held += 1;
                    break;
                }
            }
        }
    }
    held
}

/// Sorted loose term rows (the term as its ordinal) to blocks and summaries under the given statistics.
#[no_mangle]
pub unsafe extern "C" fn encode_terms(n: usize, key: *const u32, id: *const i64, tf: *const u32, dl: *const u32, avg_dl: f64, n_docs: f64) -> *mut Out {
    let (key, id, tf, dl) = (view(key, n), view(id, n), view(tf, n), view(dl, n));
    let mut out = Out::default();
    let mut rows = Vec::new();
    let mut at = 0;
    while at < n {
        rows.clear();
        let first = key[at];
        while at < n && key[at] == first {
            rows.push((id[at], tf[at], dl[at]));
            at += 1;
        }
        out.term(first, &rows, avg_dl, n_docs);
    }
    Box::into_raw(Box::new(out))
}

/// Merge posting rows ordered by `(gram, segment)`: `segment[i]` picks row i's dead bitmap (`dead_ends` cuts `dead`).
#[no_mangle]
pub unsafe extern "C" fn merge_grams(n: usize, key: *const u32, segment: *const u32, ends: *const u64, data: *const u8, len: usize, segments: usize, dead_ends: *const u64, dead: *const u8, dead_len: usize) -> *mut Out {
    let (key, segment, ends, data) = (view(key, n), view(segment, n), view(ends, n), view(data, len));
    let (dead_ends, dead) = (view(dead_ends, segments), view(dead, dead_len));
    let mut out = Out::default();
    let mut ids: Vec<i64> = Vec::new();
    let mut at = 0;
    while at < n {
        ids.clear();
        let gram = key[at];
        while at < n && key[at] == gram {
            let map = cell(dead_ends, dead, segment[at] as usize);
            ids_of(cell(ends, data, at), |_, id| if !is_dead(map, id) { ids.push(id) });
            at += 1;
        }
        if !ids.is_sorted() {
            ids.sort_unstable();
        }
        out.posting(gram, &ids);
    }
    Box::into_raw(Box::new(out))
}

/// Merge block rows ordered by `(term, segment, block_no)` under one dead bitmap over chunk ids, reweighing every block.
#[no_mangle]
pub unsafe extern "C" fn merge_terms(n: usize, key: *const u32, id_ends: *const u64, ids: *const u8, ids_len: usize, tf_ends: *const u64, tfs: *const u8, tfs_len: usize, dl_ends: *const u64, dls: *const u8, dls_len: usize, dead: *const u8, dead_len: usize, avg_dl: f64, n_docs: f64) -> *mut Out {
    let key = view(key, n);
    let (id_ends, ids) = (view(id_ends, n), view(ids, ids_len));
    let (tf_ends, tfs) = (view(tf_ends, n), view(tfs, tfs_len));
    let (dl_ends, dls) = (view(dl_ends, n), view(dls, dls_len));
    let dead = view(dead, dead_len);
    let mut out = Out::default();
    let mut rows: Vec<(i64, u32, u32)> = Vec::new();
    let mut at = 0;
    while at < n {
        rows.clear();
        let term = key[at];
        while at < n && key[at] == term {
            let (tf, dl) = (cell(tf_ends, tfs, at), cell(dl_ends, dls, at));
            let (mut tf_at, mut dl_at) = (0, 0);
            ids_of(cell(id_ends, ids, at), |_, id| {
                let row = (id, get(tf, &mut tf_at) as u32, get(dl, &mut dl_at) as u32);
                if !is_dead(dead, id) {
                    rows.push(row);
                }
            });
            at += 1;
        }
        if !rows.is_sorted() {
            rows.sort_unstable();
        }
        out.term(term, &rows, avg_dl, n_docs);
    }
    Box::into_raw(Box::new(out))
}

/// Column `which` of an answer: its pointer, with its length in elements written to `len`.
#[no_mangle]
pub unsafe extern "C" fn column(out: *const Out, which: u32, len: *mut usize) -> *const u8 {
    let out = &*out;
    macro_rules! give { ($v:expr) => {{ *len = $v.len(); $v.as_ptr() as *const u8 }}; }
    match which {
        0 => give!(out.key),
        1 => give!(out.no),
        2 => give!(out.count),
        3..=5 => give!(out.ends[which as usize - 3]),
        6..=8 => give!(out.data[which as usize - 6]),
        9 => give!(out.df_key),
        10 => give!(out.df),
        11 => give!(out.idf),
        12 => give!(out.max_weight),
        13 => give!(out.summary_ends),
        _ => give!(out.summary),
    }
}

#[no_mangle]
pub unsafe extern "C" fn release(out: *mut Out) {
    drop(Box::from_raw(out));
}
