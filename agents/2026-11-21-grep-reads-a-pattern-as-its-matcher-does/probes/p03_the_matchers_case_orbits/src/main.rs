use regex_syntax::hir::{ClassUnicode, ClassUnicodeRange};
use std::time::Instant;

fn orbit(c: char) -> Vec<char> {
    let mut class = ClassUnicode::new([ClassUnicodeRange::new(c, c)]);
    class.case_fold_simple();
    class.iter().flat_map(|r| (r.start() as u32..=r.end() as u32).filter_map(char::from_u32)).collect()
}

fn rep(c: char) -> char {
    let o = orbit(c);
    let min = *o.iter().min().unwrap();
    if min.is_ascii_uppercase() { min.to_ascii_lowercase() } else { min }
}

fn main() {
    let start = Instant::now();
    let (mut moved, mut in_orbit, mut max_orbit, mut widest) = (0u32, 0u32, 0usize, ' ');
    let mut reps = std::collections::BTreeSet::new();
    let mut grows = 0u32;
    let mut out = String::new();
    for cp in 0..=0x10FFFFu32 {
        let Some(c) = char::from_u32(cp) else { continue };
        let o = orbit(c);
        if o.len() > 1 {
            in_orbit += 1;
            let r = rep(c);
            reps.insert(r);
            if r != c {
                moved += 1;
                if r.len_utf8() > c.len_utf8() { grows += 1; }
                out.push_str(&format!("{:X} {:X}\n", cp, r as u32));
            }
            if o.len() > max_orbit { max_orbit = o.len(); widest = c; }
            // closure: every member has the same representative
            for &m in &o { assert_eq!(rep(m), r, "orbit not closed at {:X}", cp); }
        }
    }
    println!("code points in an orbit of more than one: {in_orbit}");
    println!("orbits: {}", reps.len());
    println!("code points the fold moves (table entries): {moved}");
    println!("entries whose image is longer in UTF-8: {grows}");
    println!("largest orbit: {max_orbit} at U+{:X} {:?}", widest as u32, orbit(widest));
    println!("seconds for the whole scan, unoptimized or not: {:.2}", start.elapsed().as_secs_f64());
    std::fs::write(std::env::args().nth(1).unwrap(), out).unwrap();
}
