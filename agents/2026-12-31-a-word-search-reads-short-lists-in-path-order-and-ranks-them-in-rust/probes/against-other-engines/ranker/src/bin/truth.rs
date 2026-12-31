//! The true ranking of the made corpus: every chunk scored for every search, exact lengths, no index.
//!
//!   truth DIR K [CALLER]     CALLER: DIR/CALLER.txt, a line a run of 100 chunks the caller may read, its number from 0. All counts are then of those chunks. DIR/docs.bin, DIR/words22.txt, DIR/corpus_words.txt and DIR/searches.txt in; a line a search out: its name, a tab, the best K chunks
fn main() {
    let dir = std::env::args().nth(1).unwrap(); let k: usize = std::env::args().nth(2).unwrap().parse().unwrap(); let read = |n: &str| std::fs::read_to_string(format!("{dir}/{n}")).unwrap(); let docs = std::fs::read(format!("{dir}/docs.bin")).unwrap();
    let names: Vec<String> = read("words22.txt").lines().map(|l| l.split(' ').next().unwrap().into()).collect(); let who = std::env::args().nth(3).map(|c| { let mut v = vec![false; 10_000_000]; for l in read(&format!("{c}.txt")).lines() { v[l.parse::<usize>().unwrap()] = true; } v });
    let asks: Vec<(String, u32)> = read("searches.txt").lines().map(|l| { let (a, b) = l.split_once('\t').unwrap(); (a.into(), b.split(' ').map(|w| 1u32 << names.iter().position(|n| n == w).unwrap()).sum()) }).collect();
    let (mut at, mut n, mut words, mut from, mut seen, mut df) = (0usize, 0u32, 0u64, vec![(0usize, 0u32)], 0u64, vec![0u64; names.len()]); let part = docs.len() / 16;
    while at < docs.len() { if at >= from.len() * part { from.push((at, n)); } if who.as_ref().map_or(true, |w| w[n as usize / 100]) { seen += 1; words += docs[at] as u64 | (docs[at + 1] as u64) << 8; for x in docs[at + 3..at + 3 + 2 * docs[at + 2] as usize].chunks(2) { df[x[0] as usize] += 1; } } at += 3 + 2 * docs[at + 2] as usize; n += 1; }
    from.push((docs.len(), n)); let avg = words as f64 / seen as f64; let idf: Vec<f64> = df.iter().map(|&d| (1.0 + (seen as f64 - d as f64 + 0.5) / (d as f64 + 0.5)).ln()).collect();
    let next = std::sync::atomic::AtomicUsize::new(0); let best = std::sync::Mutex::new(vec![vec![]; asks.len()]);
    std::thread::scope(|s| for _ in 0..4 { s.spawn(|| loop {
        let p = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed); if p + 1 >= from.len() { break; } let ((mut at, mut c), end) = (from[p], from[p + 1].0); let mut mine: Vec<Vec<(f32, u32)>> = vec![vec![]; asks.len()]; let mut least = vec![0f32; asks.len()];
        while at < end {
            let dl = (docs[at] as u32 | (docs[at + 1] as u32) << 8) as f64; let m = docs[at + 2] as usize; let l = &docs[at + 3..at + 3 + 2 * m]; at += 3 + 2 * m; c += 1; if who.as_ref().is_some_and(|w| !w[(c - 1) as usize / 100]) { continue; } let norm = 1.2 * (0.25 + 0.75 * dl / avg); let mut w = [0f32; 22]; let mut has = 0u32;
            for x in l.chunks(2) { let tf = x[1] as f64; w[x[0] as usize] = (idf[x[0] as usize] * tf * 2.2 / (tf + norm)) as f32; has |= 1 << x[0]; }
            for (i, (_, want)) in asks.iter().enumerate() { let mut b = has & want; if b == 0 { continue; } let mut s = 0f32; while b != 0 { s += w[b.trailing_zeros() as usize]; b &= b - 1; } if s > least[i] { let v = &mut mine[i]; v.push((s, c)); if v.len() == 4 * k { v.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1))); v.truncate(k); least[i] = v[k - 1].0; } } }
        }
        let mut b = best.lock().unwrap(); for (a, m) in b.iter_mut().zip(mine) { a.extend(m); }
    }); });
    for ((name, _), mut v) in asks.iter().zip(best.into_inner().unwrap()) { v.sort_unstable_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1))); v.truncate(k); println!("{name}\t0\t0\t{}", v.iter().map(|x| x.1.to_string()).collect::<Vec<_>>().join(" ")); }
}
