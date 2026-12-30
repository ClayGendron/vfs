//! The SQLite counterpart: today's blocks, met one range of 16,000 numbers at a time, in the process that calls.
//!
//!   a-range-at-a-time SHAPE.db < queries.jsonl     one {"terms": [..], "k": 10, "lo": [..], "hi": [..]} a line
//!
//! It answers what `rank_words` answers on Postgres, in the same integers. It holds one range of sums, the best k,
//! the blocks of the ranges one statement reads, for each word six bytes a block of bounds, and two counts a range.
use rusqlite::{params, Connection, OpenFlags};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use std::io::BufRead;

const WIDTH: i64 = 16_000;
const UNIT: f64 = 4_294_967_296.0;
/// How many ranges one statement reads the blocks of.
const RANGES_A_STATEMENT: usize = 16;

fn varint(b: &[u8], at: &mut usize) -> u64 {
    let (mut v, mut shift) = (0u64, 0);
    loop { let x = b[*at]; *at += 1; v |= ((x & 127) as u64) << shift; if x < 128 { return v; } shift += 7; }
}
/// What a caller reaches of one range: null intervals where it is read whole.
#[derive(Default, Clone)]
struct Reach { intervals: Vec<(u16, u16)>, whole: bool, n: i64, total: i64 }
/// One block of one word: where it starts, and the bound of its weights over 4,095.
struct Bound { segment: i64, no: i64, first: i64, top: u16 }

fn peak_kb(key: &str) -> i64 {
    std::fs::read_to_string("/proc/self/status").unwrap().lines().find(|l| l.starts_with(key)).unwrap().split_whitespace().nth(1).unwrap().parse().unwrap()
}

fn search(db: &Connection, q: &Value) -> rusqlite::Result<Value> {
    // Every statement of one search reads one snapshot.
    let _one = db.unchecked_transaction()?;
    assert!(q["k"].as_u64().is_some_and(|k| k > 0), "a search asks for one chunk or more");
    assert!(q["everything"].as_bool() == Some(true) || (q["lo"].is_array() && q["hi"].is_array()), "a search names the path ranges it reads, or everything");
    let everything = q["everything"].as_bool() == Some(true);
    let terms: Vec<&str> = q["terms"].as_array().unwrap().iter().map(|x| x.as_str().unwrap()).collect();
    let k = q["k"].as_u64().unwrap() as usize;
    // The caller's deadline is looked at before every statement that reads blocks.
    let deadline = q["timeout_ms"].as_u64().map(|ms| std::time::Instant::now() + std::time::Duration::from_millis(ms));
    let mut statements = 0;
    // 1. What the caller reaches.
    let mut reach: BTreeMap<i64, Reach> = BTreeMap::new();
    let mut facts = db.prepare_cached("select range_no, n, total_dl from ranges")?;
    let rows: Vec<(i64, i64, i64)> = facts.query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))?.collect::<Result<_, _>>()?;
    statements += 1;
    if everything {
        for (no, n, total) in rows { reach.insert(no, Reach { whole: true, n, total, ..Default::default() }); }
    } else {
        // Path ranges that touch, overlap or nest are one range, so no file under two of them is counted twice.
        let mut asked: Vec<(&str, &str)> = q["lo"].as_array().unwrap().iter().zip(q["hi"].as_array().unwrap()).map(|(a, b)| (a.as_str().unwrap(), b.as_str().unwrap())).filter(|(a, b)| a < b).collect();
        asked.sort_unstable();
        let mut merged: Vec<(&str, &str)> = vec![];
        for (a, b) in asked { match merged.last_mut() { Some(x) if a <= x.1 => x.1 = x.1.max(b), _ => merged.push((a, b)) } }
        let grants = Value::Array(merged.iter().map(|(a, b)| json!([a, b])).collect()).to_string();
        let mut spans: Vec<(i64, i64)> = vec![];
        for sql in [
            "select (select first_chunk from files where base = 1 and path >= g.value ->> 0 and path < g.value ->> 1 order by path, first_chunk limit 1),
                    (select last_chunk from files where base = 1 and path >= g.value ->> 0 and path < g.value ->> 1 order by path desc, first_chunk desc limit 1) from json_each(?) g",
            "select f.first_chunk, f.last_chunk from json_each(?) g cross join files f where f.base = 0 and f.path >= g.value ->> 0 and f.path < g.value ->> 1",
        ] {
            let mut s = db.prepare_cached(sql)?;
            let mut rows = s.query([&grants])?;
            while let Some(r) = rows.next()? {
                if let (Some(a), Some(b)) = (r.get::<_, Option<i64>>(0)?, r.get::<_, Option<i64>>(1)?) { spans.push((a, b)); }
            }
            statements += 1;
        }
        spans.sort_unstable();
        for (a, b) in spans {
            for no in (a - 1) / WIDTH..=(b - 1) / WIDTH {
                let r = reach.entry(no).or_default();
                r.intervals.push((((a - 1).max(no * WIDTH) - no * WIDTH) as u16, (b.min((no + 1) * WIDTH) - no * WIDTH) as u16));
            }
        }
        for (no, n, total) in rows {
            if let Some(r) = reach.get_mut(&no) {
                r.n = n; r.total = total;
                r.whole = r.intervals.iter().map(|x| (x.1 - x.0) as i64).sum::<i64>() == n;
            }
        }
    }
    let mut dead: BTreeMap<i64, (i64, i64)> = BTreeMap::new();
    let mut s = db.prepare_cached("select range_no, n, total_dl from dead")?;
    let mut rows = s.query([])?;
    while let Some(r) = rows.next()? { if reach.contains_key(&r.get(0)?) { dead.insert(r.get(0)?, (r.get(1)?, r.get(2)?)); } }
    statements += 1;
    // One byte a position: whether the caller reads it now.
    let readable = |no: i64, into: &mut Vec<u8>| {
        into.clear(); into.resize(WIDTH as usize, 0);
        let r = &reach[&no];
        if r.whole { into.fill(1); } else { for &(a, b) in &r.intervals { into[a as usize..b as usize].fill(1); } }
        if dead.contains_key(&no) {
            let d: Vec<u8> = db.prepare_cached("select dls from dead where range_no = ?").unwrap().query_row([no], |x| x.get(0)).unwrap();
            for (i, x) in into.iter_mut().enumerate() { if d[2 * i] | d[2 * i + 1] != 0 { *x = 0; } } }
    };
    let counted = |no: i64| !reach[&no].whole || dead.contains_key(&no);

    // 2. The bounds of the words, and the blocks of each range they reach.
    let mut bounds: Vec<Vec<Bound>> = vec![];
    let mut dfs = vec![0i64; terms.len()];
    let mut met: BTreeMap<i64, Vec<(usize, usize, usize)>> = BTreeMap::new();
    for (w, term) in terms.iter().enumerate() {
        let mut list = vec![];
        let mut s = db.prepare_cached("select w.segment, w.df, w.bounds, s.last_range from words w join segments s using (segment) where term = ? order by s.first_range")?;
        let mut rows = s.query([term])?;
        statements += 1;
        let any_counted = reach.keys().any(|&no| counted(no)) || !everything;
        while let Some(r) = rows.next()? {
            let (segment, df, blob): (i64, i64, Vec<u8>) = (r.get(0)?, r.get(1)?, r.get(2)?);
            if !any_counted { dfs[w] += df; }
            for (no, b) in blob.chunks(6).enumerate() {
                list.push(Bound { segment, no: no as i64, first: i32::from_le_bytes(b[..4].try_into().unwrap()) as i64, top: u16::from_le_bytes(b[4..].try_into().unwrap()) });
            }
        }
        // A block reaches from its first number to the next block's first number, or to its segment's end.
        for i in 0..list.len() {
            let from = (list[i].first - 1) / WIDTH;
            let to = match list.get(i + 1) { Some(x) if x.segment == list[i].segment => (x.first - 2).max(list[i].first - 1) / WIDTH, _ => i64::MAX };
            for (&no, _) in reach.range(from..=if to == i64::MAX { from.max(last_range(db, list[i].segment)?) } else { to }) {
                let of = met.entry(no).or_default();
                match of.iter_mut().find(|x| x.0 == w) { Some(x) => x.2 = i, None => of.push((w, i, i)) }
            }
        }
        bounds.push(list);
    }

    // The postings of one range, given to `f` as (word, position, tf, length).
    let mut fetched = 0u64;
    let mut most_held = 0usize;
    let mut meet = |nos: &[i64], f: &mut dyn FnMut(i64, usize, usize, u32, u32), end: &mut dyn FnMut(i64)| -> rusqlite::Result<usize> {
        if deadline.is_some_and(|d| std::time::Instant::now() >= d) { return Err(rusqlite::Error::InvalidQuery); }
        let mut wanted = vec![];
        for (at, no) in nos.iter().enumerate() {
            for &(w, a, b) in met.get(no).map_or(&[][..], |x| x) {
                for x in &bounds[w][a..=b] { wanted.push(json!([at, w, terms[w], x.segment, x.no])); }
            }
        }
        let mut s = db.prepare_cached("select j.value ->> 0, j.value ->> 1, p.doc_ids, p.tfs, p.dls from json_each(?) j cross join postings p on p.term = j.value ->> 2 and p.segment = j.value ->> 3 and p.block_no = j.value ->> 4")?;
        let mut rows = s.query([Value::Array(wanted).to_string()])?;
        let mut current = 0usize;
        while let Some(r) = rows.next()? {
            let (at, w): (usize, usize) = (r.get(0)?, r.get(1)?);
            while current < at { end(nos[current]); current += 1; }
            let (ids, tfs, dls) = (r.get_ref(2)?.as_blob()?, r.get_ref(3)?.as_blob()?, r.get_ref(4)?.as_blob()?);
            fetched += 1; most_held = most_held.max(ids.len() + tfs.len() + dls.len());
            let base = nos[at] * WIDTH;
            let (mut i, mut j, mut l, mut id) = (0, 0, 0, 0i64);
            for _ in 0..varint(ids, &mut i) {
                id += varint(ids, &mut i) as i64;
                let (tf, dl) = (varint(tfs, &mut j) as u32, varint(dls, &mut l) as u32);
                if id > base && id <= base + WIDTH { f(nos[at], w, (id - base - 1) as usize, tf, dl); }
            }
        }
        while current < nos.len() { end(nos[current]); current += 1; }
        Ok(1)
    };

    // 3. The statistics of what the caller reads.
    let (mut n, mut total) = (0i64, 0i64);
    let mut bits = vec![];
    let mut to_count = vec![];
    let mut lengths = db.prepare_cached("select dls from ranges where range_no = ?")?;
    for (&no, r) in &reach {
        let gone = dead.get(&no).map_or((0, 0), |d| (d.0, d.1));
        if r.whole { n += r.n - gone.0; total += r.total - gone.1; } else {
            readable(no, &mut bits);
            let dls: Vec<u8> = lengths.query_row([no], |x| x.get(0))?;
            statements += 1;
            for (i, x) in dls.chunks(2).enumerate() { if bits[i] == 1 { n += 1; total += u16::from_le_bytes([x[0], x[1]]) as i64; } }
        }
        if counted(no) { if met.contains_key(&no) { to_count.push(no); } }
    }
    let ever_counted = reach.keys().any(|&no| counted(no)) || !everything;
    if ever_counted {
        let whole: Vec<i64> = met.keys().copied().filter(|&no| !counted(no)).collect();
        for part in to_count.chunks(RANGES_A_STATEMENT).chain(whole.chunks(RANGES_A_STATEMENT)) {
            let mut held = i64::MIN;
            statements += meet(part, &mut |no, w, p, _, _| {
                if no != held { readable(no, &mut bits); held = no; }
                dfs[w] += bits[p] as i64;
            }, &mut |_| {})?;
        }
    }
    let avg = total as f64 / n.max(1) as f64;
    let idfs: Vec<f64> = dfs.iter().map(|&df| if df == 0 { 0.0 } else { ((1.0 + (n as f64 - df as f64 + 0.5) / (df as f64 + 0.5)).ln() * 1_048_576.0 + 0.5).floor().max(1.0) / 1_048_576.0 }).collect();
    let norms: Vec<f64> = (0..=4096).map(|dl| 1.2 * (1.0 - 0.75 + 0.75 * dl as f64 / avg)).collect();

    // 4. The ranking: ranges by falling bound.
    let scale = (avg / 256.0).max(1.0) * 2.2 / 4095.0 * UNIT * (1.0 + 1e-9);
    let mut order: Vec<(f64, i64)> = met.iter().map(|(&no, of)| (of.iter().map(|&(w, a, b)| idfs[w] * scale * bounds[w][a..=b].iter().map(|x| x.top).max().unwrap() as f64).sum(), no)).collect();
    order.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    let sums = std::cell::RefCell::new(vec![0i64; WIDTH as usize]);
    let mut best: Vec<(i64, i64)> = Vec::with_capacity(2 * k + WIDTH as usize);
    let mut theta = 1i64;
    let (mut visited, mut at) = (0, 0);
    // The first statement reads one range, so the second already knows a k-th score.
    let mut width = 1;
    while at < order.len() {
        let nos: Vec<i64> = order[at..].iter().take(width).filter(|x| x.0 + terms.len() as f64 >= theta as f64).map(|x| x.1).collect();
        if nos.is_empty() { break; }
        at += nos.len(); visited += nos.len(); width = (width * 2).min(RANGES_A_STATEMENT);
        statements += meet(&nos, &mut |_, w, p, tf, dl| {
            let tf = tf as f64;
            sums.borrow_mut()[p] += (idfs[w] * tf * 2.2 / (tf + norms[dl as usize]) * UNIT + 0.5).floor() as i64;
        }, &mut |no| {
            readable(no, &mut bits);
            for (p, x) in sums.borrow_mut().iter_mut().enumerate() {
                if *x >= theta && bits[p] == 1 { best.push((-*x, no * WIDTH + p as i64 + 1)); }
                *x = 0;
            }
            if best.len() > k { best.select_nth_unstable(k - 1); best.truncate(k); theta = theta.max(best.iter().map(|x| -x.0).min().unwrap()); }
        })?;
    }
    best.sort_unstable();
    Ok(json!({"statistics": {"n": n, "total_dl": total, "dfs": dfs}, "rows": best.iter().map(|x| json!([x.1, -x.0])).collect::<Vec<_>>(),
        "counts": {"statements": statements, "ranges_reached": reach.len(), "ranges_counted": to_count.len(), "ranges_visited": visited, "blocks_fetched": fetched, "blocks_of_the_words": bounds.iter().map(Vec::len).sum::<usize>()}}))
}
fn last_range(db: &Connection, segment: i64) -> rusqlite::Result<i64> {
    db.prepare_cached("select last_range from segments where segment = ?")?.query_row(params![segment], |r| r.get(0))
}

fn main() {
    let db = Connection::open_with_flags(std::env::args().nth(1).unwrap(), OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
    db.execute_batch("pragma cache_size = -2000").unwrap();
    for line in std::io::stdin().lock().lines() {
        let q: Value = serde_json::from_str(&line.unwrap()).unwrap();
        let (before, t) = (peak_kb("VmRSS"), std::time::Instant::now());
        let mut a = match search(&db, &q) {
            Err(rusqlite::Error::InvalidQuery) => { println!("{}", json!({"stopped_after_ms": t.elapsed().as_millis() as u64})); continue; }
            answered => answered.unwrap(),
        };
        a["counts"]["ms"] = json!((t.elapsed().as_secs_f64() * 1e4).round() / 10.0);
        a["counts"]["process_mb_before"] = json!((before as f64 / 102.4).round() / 10.0);
        a["counts"]["process_mb_peak"] = json!((peak_kb("VmHWM") as f64 / 102.4).round() / 10.0);
        println!("{a}");
    }
}
