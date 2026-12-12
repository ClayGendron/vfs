//! Disk-backed signal spike on the fixture tree described in stream.py.
//! Edges sorted by (target, source), one outgoing edge per file, no directory links.
use std::env;
use std::fs::{File, rename};
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::os::unix::fs::FileExt;
use std::path::Path;

fn number(reader: &mut impl Read) -> io::Result<f64> {
    let mut buf = [0; 8];
    reader.read_exact(&mut buf)?;
    Ok(f64::from_le_bytes(buf))
}

fn iterate(root: &Path, n: usize, metric: &str) -> io::Result<()> {
    let dirs = n / 10 + 5;
    let count = (dirs + n) as f64;
    let pr = metric == "PageRank";
    let mut isolated = if pr { 1.0 / count } else { 0.0 };
    let prev = root.join("rank");
    let mut seed = BufWriter::new(File::create(&prev)?);
    for _ in 0..n {
        seed.write_all(&isolated.to_le_bytes())?;
    }
    seed.flush()?;
    let iters = if metric == "InDegree" { 1 } else { 20 };
    for _ in 0..iters {
        let file = File::open(&prev)?;
        let mut links = BufReader::new(File::open(root.join("links"))?);
        let temp = root.join("part");
        let mut next = BufWriter::new(File::create(&temp)?);
        let missing: f64 = (0..dirs).map(|_| isolated).sum();
        let base = match metric {
            "PageRank" => ((1.0 - 0.85) + 0.85 * missing) / count,
            "Katz" => 1.0,
            "InDegree" => 0.0,
            _ => panic!("unknown measure"),
        };
        isolated = base;
        let mut cursor = 0;
        let mut sum = base;
        let mut buf = [0; 16];
        for _ in 0..n {
            links.read_exact(&mut buf)?;
            let target = u64::from_le_bytes(buf[..8].try_into().unwrap());
            let source = u64::from_le_bytes(buf[8..].try_into().unwrap());
            assert!(target >= cursor && target < n as u64 && source < n as u64);
            while cursor < target {
                next.write_all(&sum.to_le_bytes())?;
                sum = base;
                cursor += 1;
            }
            if metric == "InDegree" {
                sum += 1.0;
            } else {
                let mut val = [0; 8];
                file.read_exact_at(&mut val, source * 8)?;
                sum += f64::from_le_bytes(val) * if pr { 0.85 } else { 0.1 };
            }
        }
        while cursor < n as u64 {
            next.write_all(&sum.to_le_bytes())?;
            sum = base;
            cursor += 1;
        }
        next.flush()?;
        rename(temp, &prev)?;
    }
    Ok(())
}

fn mean(values: &[f64]) -> f64 {
    values.iter().rev().sum::<f64>() / values.len() as f64
}

fn tree(root: &Path, n: usize, metric: &str) -> io::Result<()> {
    // Four shared ancestors below root, then a directory for each ten files.
    let mut rank = BufReader::new(File::open(root.join("rank"))?);
    let mut groups = BufWriter::new(File::create(root.join("groups"))?);
    let mut values = [0.0_f64; 10];
    let total = (n + n / 10 + 5) as f64;
    for _ in 0..n / 10 {
        for v in &mut values {
            let raw = number(&mut rank)?;
            *v = match metric {
                "PageRank" => raw * total,
                "Katz" => raw - 1.0,
                _ => raw,
            }
            .ln_1p();
            groups.write_all(&v.to_le_bytes())?;
        }
        groups.write_all(&mean(&values).to_le_bytes())?;
    }
    groups.flush()?;
    let input = File::open(root.join("groups"))?;
    let mut top = 0.0;
    let mut buf = [0; 8];
    for i in (0..n / 10).rev() {
        input.read_exact_at(&mut buf, (i * 88 + 80) as u64)?;
        top += f64::from_le_bytes(buf);
    }
    top /= (n / 10) as f64;
    let mut parent = top;
    for _ in 0..4 {
        parent = 0.8 * top + 0.2 * parent;
    }
    let mut input = BufReader::new(input);
    let mut prior = BufWriter::new(File::create(root.join("prior"))?);
    let (mut lo, mut hi) = (f64::INFINITY, f64::NEG_INFINITY);
    for _ in 0..n / 10 {
        for v in &mut values {
            *v = number(&mut input)?;
        }
        let dir = 0.8 * number(&mut input)? + 0.2 * parent;
        for own in values {
            let x = 0.8 * own + 0.2 * dir;
            lo = lo.min(x);
            hi = hi.max(x);
            prior.write_all(&x.to_le_bytes())?;
        }
    }
    prior.flush()?;
    let mut raw = BufReader::new(File::open(root.join("prior"))?);
    let mut out = BufWriter::new(File::create(root.join("out"))?);
    for _ in 0..n {
        let x = number(&mut raw)?;
        let y = if hi > lo { (x - lo) / (hi - lo) } else { 0.0 };
        out.write_all(&y.to_le_bytes())?;
    }
    out.flush()
}

fn main() -> io::Result<()> {
    let a: Vec<String> = env::args().collect();
    let n: usize = a[2].parse().unwrap();
    let root = Path::new(&a[1]);
    iterate(root, n, &a[3])?;
    tree(root, n, &a[3])?;
    let status = std::fs::read_to_string("/proc/self/status")?;
    println!(
        "{}",
        status.lines().find(|s| s.starts_with("VmHWM:")).unwrap()
    );
    Ok(())
}
