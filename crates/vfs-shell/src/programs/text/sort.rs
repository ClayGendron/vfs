//! GNU `sort` key parser, comparators, and sorting program.

use super::*;

// ---------------------------------------------------------------------------
// sort
// ---------------------------------------------------------------------------

#[derive(Clone, Default)]
struct KeyOptions {
    numeric: bool,
    general: bool,
    human: bool,
    reverse: bool,
    fold: bool,
    blanks: bool,
    dictionary: bool,
    version: bool,
    month: bool,
}

#[derive(Clone)]
struct Key {
    start_field: usize,
    start_char: usize,
    end_field: Option<usize>,
    end_char: usize,
    options: KeyOptions,
    has_options: bool,
}

fn parse_key(spec: &str) -> Option<Key> {
    let (start, end) = match spec.split_once(',') {
        Some((a, b)) => (a, Some(b)),
        None => (spec, None),
    };
    let parse_pos = |text: &str| -> Option<(usize, usize, KeyOptions, bool)> {
        let digits_end = text
            .find(|c: char| !c.is_ascii_digit() && c != '.')
            .unwrap_or(text.len());
        let pos = text.get(..digits_end)?;
        let flags = text.get(digits_end..)?;
        let (field, char_index) = match pos.split_once('.') {
            Some((f, c)) => (f.parse().ok()?, c.parse().ok()?),
            None => (pos.parse().ok()?, 0),
        };
        let mut options = KeyOptions::default();
        for flag in flags.chars() {
            match flag {
                'n' => options.numeric = true,
                'g' => options.general = true,
                'h' => options.human = true,
                'r' => options.reverse = true,
                'f' => options.fold = true,
                'b' => options.blanks = true,
                'd' => options.dictionary = true,
                'V' => options.version = true,
                'M' => options.month = true,
                _ => return None,
            }
        }
        Some((field, char_index, options, !flags.is_empty()))
    };
    let (start_field, start_char, mut options, mut has_options) = parse_pos(start)?;
    if start_field == 0 {
        return None;
    }
    let (end_field, end_char) = match end {
        Some(end) => {
            let (field, char_index, end_options, end_has) = parse_pos(end)?;
            if end_has {
                has_options = true;
                options.numeric |= end_options.numeric;
                options.reverse |= end_options.reverse;
                options.fold |= end_options.fold;
                options.general |= end_options.general;
                options.human |= end_options.human;
                options.version |= end_options.version;
                options.month |= end_options.month;
            }
            (Some(field), char_index)
        }
        None => (None, 0),
    };
    Some(Key {
        start_field,
        start_char,
        end_field,
        end_char,
        options,
        has_options,
    })
}

/// The fields of a line: with a separator, split on it; without, each field takes its leading blanks.
fn sort_fields(line: &str, separator: Option<char>) -> Vec<(usize, usize)> {
    let chars: Vec<char> = line.chars().collect();
    let mut fields = Vec::new();
    match separator {
        Some(sep) => {
            let mut start = 0usize;
            for (i, c) in chars.iter().enumerate() {
                if *c == sep {
                    fields.push((start, i));
                    start = i.saturating_add(1);
                }
            }
            fields.push((start, chars.len()));
        }
        None => {
            let mut i = 0usize;
            while i < chars.len() {
                let start = i;
                while chars.get(i).is_some_and(|c| *c == ' ' || *c == '\t') {
                    i = i.saturating_add(1);
                }
                while chars.get(i).is_some_and(|c| *c != ' ' && *c != '\t') {
                    i = i.saturating_add(1);
                }
                fields.push((start, i));
            }
        }
    }
    fields
}

fn key_text(line: &str, key: &Key, separator: Option<char>, blanks: bool) -> String {
    let chars: Vec<char> = line.chars().collect();
    let fields = sort_fields(line, separator);
    let skip_blanks = |mut at: usize| {
        while chars.get(at).is_some_and(|c| *c == ' ' || *c == '\t') {
            at = at.saturating_add(1);
        }
        at
    };
    let start = match fields.get(key.start_field.saturating_sub(1)) {
        Some((s, e)) => {
            let base = if blanks || key.options.blanks {
                skip_blanks(*s)
            } else {
                *s
            };
            if key.start_char > 0 {
                base.saturating_add(key.start_char.saturating_sub(1))
                    .min(*e)
            } else {
                base
            }
        }
        None => chars.len(),
    };
    let end = match key.end_field {
        None => chars.len(),
        Some(field) => match fields.get(field.saturating_sub(1)) {
            Some((s, e)) => {
                if key.end_char == 0 {
                    *e
                } else {
                    let base = if blanks || key.options.blanks {
                        skip_blanks(*s)
                    } else {
                        *s
                    };
                    base.saturating_add(key.end_char).min(*e)
                }
            }
            None => chars.len(),
        },
    };
    chars
        .get(start..end.max(start))
        .unwrap_or_default()
        .iter()
        .collect()
}

fn numeric_value(text: &str) -> f64 {
    let trimmed = text.trim_start_matches([' ', '\t']);
    let mut end = 0usize;
    let mut seen_digit = false;
    let mut seen_point = false;
    for (i, c) in trimmed.char_indices() {
        if i == 0 && c == '-' {
            end = i.saturating_add(1);
            continue;
        }
        if c.is_ascii_digit() {
            seen_digit = true;
            end = i.saturating_add(1);
        } else if c == '.' && !seen_point {
            seen_point = true;
            end = i.saturating_add(1);
        } else {
            break;
        }
    }
    if !seen_digit {
        return 0.0;
    }
    trimmed
        .get(..end)
        .and_then(|t| t.parse::<f64>().ok())
        .unwrap_or(0.0)
}

fn human_value(text: &str) -> f64 {
    let trimmed = text.trim();
    let number = numeric_value(trimmed);
    let suffix = trimmed
        .trim_start_matches(|c: char| c.is_ascii_digit() || c == '.' || c == '-')
        .chars()
        .next();
    let power = match suffix {
        Some('K' | 'k') => 1,
        Some('M') => 2,
        Some('G') => 3,
        Some('T') => 4,
        Some('P') => 5,
        Some('E') => 6,
        _ => 0,
    };
    number * 1024f64.powi(power)
}

fn compare_keys(a: &str, b: &str, options: &KeyOptions) -> Ordering {
    let ordering = if options.numeric {
        numeric_value(a)
            .partial_cmp(&numeric_value(b))
            .unwrap_or(Ordering::Equal)
    } else if options.general {
        let parse = |t: &str| t.trim().parse::<f64>().unwrap_or(f64::NEG_INFINITY);
        parse(a).partial_cmp(&parse(b)).unwrap_or(Ordering::Equal)
    } else if options.human {
        human_value(a)
            .partial_cmp(&human_value(b))
            .unwrap_or(Ordering::Equal)
    } else if options.version {
        version_compare(a, b)
    } else if options.month {
        month_of(a).cmp(&month_of(b))
    } else {
        let prepare = |t: &str| -> String {
            let mut out: String = if options.dictionary {
                t.chars()
                    .filter(|c| c.is_alphanumeric() || c.is_whitespace())
                    .collect()
            } else {
                t.to_owned()
            };
            if options.fold {
                out = out.to_uppercase();
            }
            out
        };
        prepare(a).as_bytes().cmp(prepare(b).as_bytes())
    };
    if options.reverse {
        ordering.reverse()
    } else {
        ordering
    }
}

/// GNU's refusal of a key that orders by two kinds at once, among -g, -h, -M, -n, and -d
/// or -V; the message names every letter of the key but -b and -r.
fn incompatible(options: &KeyOptions) -> Option<String> {
    let kinds = [
        options.general,
        options.human,
        options.month,
        options.numeric,
        options.version || options.dictionary,
    ];
    if kinds.iter().filter(|kind| **kind).count() < 2 {
        return None;
    }
    let letters: String = [
        ('d', options.dictionary),
        ('f', options.fold),
        ('g', options.general),
        ('h', options.human),
        ('M', options.month),
        ('n', options.numeric),
        ('V', options.version),
    ]
    .iter()
    .filter(|(_, set)| *set)
    .map(|(letter, _)| *letter)
    .collect();
    Some(format!("options '-{letters}' are incompatible"))
}

/// The month a key names by its first three letters after its blanks, in any case: 1 for
/// JAN to 12 for DEC, and 0 for anything else, which sorts first.
fn month_of(text: &str) -> usize {
    const MONTHS: [&str; 12] = [
        "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
    ];
    let name = text.trim_start_matches([' ', '\t']);
    let Some(head) = name.get(..3) else {
        return 0;
    };
    MONTHS
        .iter()
        .position(|month| month.eq_ignore_ascii_case(head))
        .map_or(0, |at| at.saturating_add(1))
}

fn version_compare(a: &str, b: &str) -> Ordering {
    let pieces = |t: &str| -> Vec<(bool, String)> {
        let mut out: Vec<(bool, String)> = Vec::new();
        for c in t.chars() {
            let digit = c.is_ascii_digit();
            match out.last_mut() {
                Some((d, s)) if *d == digit => s.push(c),
                _ => out.push((digit, c.to_string())),
            }
        }
        out
    };
    let (pa, pb) = (pieces(a), pieces(b));
    for (x, y) in pa.iter().zip(pb.iter()) {
        let ordering = if x.0 && y.0 {
            x.1.parse::<u128>()
                .unwrap_or(0)
                .cmp(&y.1.parse::<u128>().unwrap_or(0))
        } else {
            x.1.cmp(&y.1)
        };
        if ordering != Ordering::Equal {
            return ordering;
        }
    }
    pa.len().cmp(&pb.len())
}

pub async fn sort(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut global = KeyOptions::default();
    let mut keys: Vec<Key> = Vec::new();
    let mut separator: Option<char> = None;
    let mut unique = false;
    let mut stable = false;
    let mut checks: Vec<char> = Vec::new();
    let mut output: Option<String> = None;
    let mut zero = false;
    let operands = parsed.operands;
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short('n') => global.numeric = true,
            OptKey::Short('g') => global.general = true,
            OptKey::Short('h') => global.human = true,
            OptKey::Short('r') => global.reverse = true,
            OptKey::Short('f') => global.fold = true,
            OptKey::Short('b') => global.blanks = true,
            OptKey::Short('d') => global.dictionary = true,
            OptKey::Short('V') => global.version = true,
            OptKey::Short('M') => global.month = true,
            OptKey::Short('u') => unique = true,
            OptKey::Short('s') => stable = true,
            OptKey::Short('c') if !value.is_empty() => {
                let words: &[&[&str]] = &[&["quiet", "silent"], &["diagnose-first"]];
                match argument("check", &value, words) {
                    Ok("quiet") => checks.push('C'),
                    Ok(_) => checks.push('c'),
                    Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
                }
            }
            OptKey::Short(flag @ ('c' | 'C')) => checks.push(flag),
            OptKey::Short('z') => zero = true,
            OptKey::Short('k') => match parse_key(&value) {
                Some(key) => keys.push(key),
                None => {
                    prog.err(&format!(
                        "invalid number at field start: invalid count at start of ‘{value}’"
                    ))
                    .await?;
                    return Ok(2);
                }
            },
            OptKey::Short('t') => separator = value.chars().next(),
            OptKey::Short('o') => output = Some(value),
            _ => {}
        }
    }
    let check = !checks.is_empty();
    let quiet = checks.contains(&'C');
    let refusal = if checks.contains(&'c') && quiet {
        Some("options '-cC' are incompatible".to_owned())
    } else if let (Some(extra), Some(letter)) = (operands.get(1), checks.last()) {
        Some(format!(
            "extra operand '{extra}' not allowed with -{letter}"
        ))
    } else {
        std::iter::once(&global)
            .chain(keys.iter().map(|key| &key.options))
            .find_map(incompatible)
    };
    if let Some(message) = refusal {
        prog.err(&message).await?;
        return Ok(2);
    }
    let mut all_lines: Vec<String> = Vec::new();
    let mut origins: Vec<String> = Vec::new();
    let terminator = if zero { b'\0' } else { b'\n' };
    for name in operands_or_stdin(operands) {
        let bytes = match read_operand(prog, &name).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                prog.err(&format!("cannot read: {}: {}", name, describe(error)))
                    .await?;
                return Ok(2);
            }
        };
        let text = String::from_utf8_lossy(&bytes).into_owned();
        let mut pieces: Vec<&str> = text.split(char::from(terminator)).collect();
        if pieces.last().is_some_and(|last| last.is_empty()) {
            pieces.pop();
        }
        for piece in pieces {
            all_lines.push(piece.to_owned());
            origins.push(name.clone());
        }
    }
    let compare = |a: &str, b: &str| -> Ordering {
        if keys.is_empty() {
            let ordering = compare_keys(
                &if global.blanks {
                    a.trim_start().to_owned()
                } else {
                    a.to_owned()
                },
                &if global.blanks {
                    b.trim_start().to_owned()
                } else {
                    b.to_owned()
                },
                &global,
            );
            if ordering != Ordering::Equal || stable || unique {
                return ordering;
            }
        } else {
            for key in &keys {
                let options = if key.has_options {
                    key.options.clone()
                } else {
                    KeyOptions {
                        reverse: global.reverse,
                        ..global.clone()
                    }
                };
                let options = if key.has_options && global.reverse && !key.options.reverse {
                    KeyOptions {
                        reverse: false,
                        ..options
                    }
                } else {
                    options
                };
                let ka = key_text(a, key, separator, global.blanks);
                let kb = key_text(b, key, separator, global.blanks);
                let ordering = compare_keys(&ka, &kb, &options);
                if ordering != Ordering::Equal {
                    return ordering;
                }
            }
            if stable || unique {
                return Ordering::Equal;
            }
        }
        // The last resort: the whole lines, byte by byte.
        let ordering = a.as_bytes().cmp(b.as_bytes());
        if global.reverse {
            ordering.reverse()
        } else {
            ordering
        }
    };
    if check {
        for (i, pair) in all_lines.windows(2).enumerate() {
            if let [a, b] = pair {
                let ordering = compare(a, b);
                if ordering == Ordering::Greater || (unique && ordering == Ordering::Equal) {
                    if quiet {
                        return Ok(1);
                    }
                    let origin = origins
                        .get(i.saturating_add(1))
                        .cloned()
                        .unwrap_or_default();
                    let shown = if origin == "-" {
                        "-".to_owned()
                    } else {
                        origin
                    };
                    prog.err(&format!(
                        "{}:{}: disorder: {}",
                        shown,
                        i.saturating_add(2),
                        b
                    ))
                    .await?;
                    return Ok(1);
                }
            }
        }
        return Ok(0);
    }
    all_lines.sort_by(|a, b| compare(a, b));
    if unique {
        all_lines.dedup_by(|b, a| compare(a, b) == Ordering::Equal);
    }
    let mut out = Vec::new();
    for line in all_lines {
        out.extend_from_slice(line.as_bytes());
        out.push(terminator);
    }
    match output {
        Some(path) => {
            if let Err(error) = prog.write_file(&path, out).await? {
                prog.err(&format!("open failed: {}: {}", path, describe(error)))
                    .await?;
                return Ok(2);
            }
        }
        None => prog.out(&out).await?,
    }
    Ok(0)
}
