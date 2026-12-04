//! A prototype of the gram walk of decision 2, over regex-syntax's HIR, with the fold of decision 4.
//! `walkproto table` prints the fold table, one "source image" pair of hexadecimal code points a line.
//! `walkproto digest` prints the table's size and its digest: 64-bit FNV-1a over each entry as two little-endian
//! 32-bit integers, source then image, in ascending order of source.
//! `walkproto hir` answers each line with the parsed form instead of the plan.
//! `walkproto plan [mutant]` reads lines "<0|1 case-insensitive> <pattern as hexadecimal UTF-8>" and answers
//! each with "REFUSED", "NONE", or the branches: packed grams joined by ",", branches joined by ";".
//! A mutant name makes one rule unsound on purpose, to show that a test catches it.
use regex_syntax::hir::{Class, ClassUnicode, ClassUnicodeRange, Hir, HirKind, Literal};
use std::collections::{BTreeSet, HashMap};
use std::io::{self, BufRead, Write};

const MAX_CLASS_MEMBERS: usize = 8;
const MAX_VARIANT_WIDTH: usize = 64;

/// One variant: runs of text. The first and last runs may still join a neighbour; the others stand alone.
type Fragment = Vec<Vec<u8>>;

fn orbit(c: char) -> Vec<char> {
    let mut class = ClassUnicode::new([ClassUnicodeRange::new(c, c)]);
    class.case_fold_simple();
    class.iter().flat_map(|r| (r.start() as u32..=r.end() as u32).filter_map(char::from_u32)).collect()
}

fn image(c: char) -> char {
    let members = orbit(c);
    match members.iter().find(|m| m.is_ascii_alphabetic()) {
        Some(letter) => letter.to_ascii_lowercase(),
        None => *members.iter().min().unwrap(),
    }
}

struct Walk {
    fold: HashMap<char, char>,
    largest_orbit: usize,
    mutant: String,
}

impl Walk {
    fn new(mutant: String) -> Self {
        let (mut fold, mut largest_orbit) = (HashMap::new(), 1);
        for c in (0..=0x10FFFFu32).filter_map(char::from_u32) {
            let members = orbit(c);
            largest_orbit = largest_orbit.max(members.len());
            if members.len() > 1 && image(c) != c {
                fold.insert(c, image(c));
            }
        }
        Self { fold, largest_orbit, mutant }
    }

    fn is(&self, mutant: &str) -> bool {
        self.mutant == mutant
    }

    fn folded(&self, c: char) -> char {
        if self.is("literals_fold_ascii_only") {
            return c.to_ascii_lowercase();
        }
        *self.fold.get(&c).unwrap_or(&c)
    }

    fn text(&self, s: &str) -> Vec<u8> {
        if self.is("literals_not_folded") {
            return s.as_bytes().to_vec();
        }
        s.chars().map(|c| self.folded(c)).collect::<String>().into_bytes()
    }

    fn class(&self, members: Vec<char>) -> Vec<Fragment> {
        let members: Vec<char> = members.into_iter().filter(|&c| c != '\n').collect();
        if members.len() > MAX_CLASS_MEMBERS * self.largest_orbit {
            return vec![brk()];
        }
        let mut keys: Vec<Vec<u8>> = Vec::new();
        for c in members {
            let key = self.text(&c.to_string());
            if !keys.contains(&key) {
                keys.push(key);
            }
        }
        if self.is("class_keeps_its_first_member") && keys.len() > 1 {
            keys.truncate(1);
        }
        if keys.len() > MAX_CLASS_MEMBERS && self.is("class_over_the_cap_keeps_eight") {
            keys.truncate(MAX_CLASS_MEMBERS);
        }
        if keys.is_empty() || keys.len() > MAX_CLASS_MEMBERS {
            return vec![brk()];
        }
        keys.into_iter().map(|key| vec![key]).collect()
    }

    fn node(&self, hir: &Hir) -> Vec<Fragment> {
        match hir.kind() {
            HirKind::Empty => vec![identity()],
            HirKind::Literal(Literal(bytes)) => match std::str::from_utf8(bytes) {
                Ok(s) => vec![vec![self.text(s)]],
                Err(_) => vec![brk()],
            },
            HirKind::Class(Class::Unicode(class)) => {
                let count: usize = class.ranges().iter().map(|r| r.end() as usize - r.start() as usize + 1).sum();
                if count > MAX_CLASS_MEMBERS * self.largest_orbit + 1 {
                    return vec![brk()];
                }
                let members = class.ranges().iter().flat_map(|r| (r.start() as u32..=r.end() as u32).filter_map(char::from_u32));
                self.class(members.collect())
            }
            HirKind::Class(Class::Bytes(class)) => {
                if class.ranges().iter().any(|r| r.end() > 0x7F) {
                    return vec![brk()];
                }
                self.class(class.ranges().iter().flat_map(|r| (r.start()..=r.end()).map(char::from)).collect())
            }
            HirKind::Look(_) => vec![identity()],
            HirKind::Repetition(rep) => {
                if rep.min == 0 && !self.is("optional_text_is_required") {
                    return vec![brk()];
                }
                let body = self.node(&rep.sub);
                if self.is("repeat_keeps_adjacency") {
                    return body;
                }
                body.into_iter().map(close).collect()
            }
            HirKind::Capture(capture) => self.node(&capture.sub),
            HirKind::Concat(parts) => {
                let mut fragments = vec![identity()];
                for part in parts {
                    fragments = cross(fragments, self.node(part));
                }
                fragments
            }
            HirKind::Alternation(arms) => {
                let mut out: Vec<Fragment> = Vec::new();
                for arm in arms {
                    out.extend(self.node(arm));
                    if out.len() > MAX_VARIANT_WIDTH {
                        return vec![brk()];
                    }
                    if self.is("alternation_keeps_its_first_arm") {
                        break;
                    }
                }
                out
            }
        }
    }

    fn plan(&self, hir: &Hir) -> Option<Vec<Vec<u32>>> {
        let mut branches: Vec<Vec<u32>> = Vec::new();
        for fragment in self.node(hir) {
            let mut grams = BTreeSet::new();
            for run in &fragment {
                let run = if self.is("runs_keep_carriage_returns") { run.clone() } else { normalized(run) };
                for window in run.windows(3) {
                    grams.insert((window[0] as u32) << 16 | (window[1] as u32) << 8 | window[2] as u32);
                }
            }
            if grams.is_empty() {
                return None;
            }
            let branch: Vec<u32> = grams.into_iter().collect();
            if !branches.contains(&branch) {
                branches.push(branch);
            }
        }
        Some(branches)
    }
}

fn identity() -> Fragment {
    vec![Vec::new()]
}

fn brk() -> Fragment {
    vec![Vec::new(), Vec::new()]
}

fn close(fragment: Fragment) -> Fragment {
    let mut out = vec![Vec::new()];
    out.extend(fragment);
    out.push(Vec::new());
    out
}

fn concat(head: &Fragment, tail: &Fragment) -> Fragment {
    let mut out = head.clone();
    out.last_mut().unwrap().extend_from_slice(&tail[0]);
    out.extend(tail[1..].iter().cloned());
    out
}

fn cross(fragments: Vec<Fragment>, node: Vec<Fragment>) -> Vec<Fragment> {
    let node = if fragments.len() * node.len() > MAX_VARIANT_WIDTH { vec![brk()] } else { node };
    let mut out: Vec<Fragment> = Vec::new();
    for fragment in &fragments {
        for tail in &node {
            let joined = concat(fragment, tail);
            if !out.contains(&joined) {
                out.push(joined);
            }
        }
    }
    out
}

/// A body's newline normalization: `\r\n` and a lone `\r` each become `\n`.
fn normalized(run: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(run.len());
    let mut i = 0;
    while i < run.len() {
        if run[i] == b'\r' {
            out.push(b'\n');
            if run.get(i + 1) == Some(&b'\n') {
                i += 1;
            }
        } else {
            out.push(run[i]);
        }
        i += 1;
    }
    out
}

fn parse(pattern: &str, case_insensitive: bool) -> Result<Hir, String> {
    regex_syntax::ParserBuilder::new()
        .case_insensitive(case_insensitive)
        .multi_line(true)
        .dot_matches_new_line(false)
        .build()
        .parse(pattern)
        .map_err(|err| err.to_string())
}

fn unhex(text: &str) -> String {
    let bytes: Vec<u8> = (0..text.len()).step_by(2).map(|i| u8::from_str_radix(&text[i..i + 2], 16).unwrap()).collect();
    String::from_utf8(bytes).unwrap()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let walk = Walk::new(args.get(2).cloned().unwrap_or_default());
    let stdout = io::stdout();
    let mut out = io::BufWriter::new(stdout.lock());
    if args[1] == "table" || args[1] == "digest" {
        let mut entries: Vec<(u32, u32)> = walk.fold.iter().map(|(&s, &i)| (s as u32, i as u32)).collect();
        entries.sort();
        if args[1] == "digest" {
            let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
            for (source, image) in &entries {
                for byte in source.to_le_bytes().into_iter().chain(image.to_le_bytes()) {
                    hash = (hash ^ u64::from(byte)).wrapping_mul(0x0000_0100_0000_01b3);
                }
            }
            writeln!(out, "entries: {}; largest orbit: {}; digest: {hash:016x}", entries.len(), walk.largest_orbit).unwrap();
            return;
        }
        for (source, image) in entries {
            writeln!(out, "{source:X} {image:X}").unwrap();
        }
        return;
    }
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let (flag, pattern) = line.split_once(' ').unwrap();
        let answer = match parse(&unhex(pattern), flag == "1") {
            Err(_) => "REFUSED".to_string(),
            Ok(hir) if args[1] == "hir" => format!("{:?}", hir.kind()),
            Ok(hir) => match walk.plan(&hir) {
                None => "NONE".to_string(),
                Some(branches) => {
                    let texts: Vec<String> = branches.iter().map(|b| b.iter().map(u32::to_string).collect::<Vec<_>>().join(",")).collect();
                    texts.join(";")
                }
            },
        };
        writeln!(out, "{answer}").unwrap();
        out.flush().unwrap();
    }
}
