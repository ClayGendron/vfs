//! Column, deduplication, and character-translation programs: `cut`, `uniq`, and `tr`.

use super::*;

// ---------------------------------------------------------------------------
// cut
// ---------------------------------------------------------------------------

/// Ranges of a cut list, 1-based and inclusive; `None` as the end is open.
fn parse_list(text: &str) -> Result<Vec<(usize, Option<usize>)>, String> {
    let mut ranges = Vec::new();
    for piece in text.split([',', ' ']) {
        if piece.is_empty() {
            return Err("invalid byte, character or field list".to_owned());
        }
        let (start, end) = match piece.split_once('-') {
            Some((a, b)) => {
                let start = if a.is_empty() {
                    1
                } else {
                    a.parse::<usize>()
                        .map_err(|_| format!("invalid field value ‘{a}’"))?
                };
                let end = if b.is_empty() {
                    None
                } else {
                    Some(
                        b.parse::<usize>()
                            .map_err(|_| format!("invalid field value ‘{b}’"))?,
                    )
                };
                if a.is_empty() && b.is_empty() {
                    return Err("invalid range with no endpoint: -".to_owned());
                }
                (start, end)
            }
            None => {
                let n = piece
                    .parse::<usize>()
                    .map_err(|_| format!("invalid field value ‘{piece}’"))?;
                (n, Some(n))
            }
        };
        if start == 0 {
            return Err(if text.contains('-') {
                "fields and positions are numbered from 1".to_owned()
            } else {
                "fields are numbered from 1".to_owned()
            });
        }
        if end.is_some_and(|e| e < start) {
            return Err("invalid decreasing range".to_owned());
        }
        ranges.push((start, end));
    }
    Ok(ranges)
}

fn selected(ranges: &[(usize, Option<usize>)], position: usize) -> bool {
    ranges
        .iter()
        .any(|(start, end)| position >= *start && end.is_none_or(|e| position <= e))
}

pub async fn cut(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut mode: Option<char> = None;
    let mut list = String::new();
    let mut delimiter = '\t';
    let mut only_delimited = false;
    let mut complement = false;
    let mut output_delimiter: Option<String> = None;
    let operands = parsed.operands;
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short(flag @ ('b' | 'c' | 'f')) => {
                mode = Some(flag);
                list = value;
            }
            OptKey::Short('d') => {
                let mut chars = value.chars();
                let first = chars.next();
                if chars.next().is_some() {
                    let message = "the delimiter must be a single character";
                    return usage(prog, message, 1).await;
                }
                delimiter = first.unwrap_or('\0');
            }
            OptKey::Short('s') => only_delimited = true,
            OptKey::Long("complement") => complement = true,
            OptKey::Long("output-delimiter") => output_delimiter = Some(value),
            _ => {}
        }
    }
    let Some(mode) = mode else {
        prog.err("you must specify a list of bytes, characters, or fields")
            .await?;
        prog.err_raw("Try 'cut --help' for more information.\n")
            .await?;
        return Ok(1);
    };
    let ranges = match parse_list(&list) {
        Ok(ranges) => ranges,
        Err(message) => {
            prog.err(&message).await?;
            prog.err_raw("Try 'cut --help' for more information.\n")
                .await?;
            return Ok(1);
        }
    };
    let mut status = 0;
    for name in operands_or_stdin(operands) {
        let bytes = match read_operand(prog, &name).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                prog.err(&format!("{}: {}", name, describe(error))).await?;
                status = 1;
                continue;
            }
        };
        let mut out: Vec<u8> = Vec::new();
        for line in lines(&bytes) {
            let body = strip_newline(line);
            let pick = |position: usize| selected(&ranges, position) != complement;
            match mode {
                'b' => {
                    for (i, byte) in body.iter().enumerate() {
                        if pick(i.saturating_add(1)) {
                            out.push(*byte);
                        }
                    }
                }
                'c' => {
                    let text = String::from_utf8_lossy(body);
                    for (i, ch) in text.chars().enumerate() {
                        if pick(i.saturating_add(1)) {
                            let mut buffer = [0u8; 4];
                            out.extend_from_slice(ch.encode_utf8(&mut buffer).as_bytes());
                        }
                    }
                }
                _ => {
                    let text = String::from_utf8_lossy(body).into_owned();
                    if !text.contains(delimiter) {
                        if !only_delimited {
                            out.extend_from_slice(body);
                            out.push(b'\n');
                        }
                        continue;
                    }
                    let joiner = output_delimiter
                        .clone()
                        .unwrap_or_else(|| delimiter.to_string());
                    let fields: Vec<&str> = text.split(delimiter).collect();
                    let kept: Vec<&str> = fields
                        .iter()
                        .enumerate()
                        .filter(|(i, _)| pick(i.saturating_add(1)))
                        .map(|(_, f)| *f)
                        .collect();
                    out.extend_from_slice(kept.join(&joiner).as_bytes());
                }
            }
            out.push(b'\n');
        }
        prog.out(&out).await?;
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// uniq
// ---------------------------------------------------------------------------

/// A count of `uniq`'s: blanks, an optional `+` and decimal digits, as GNU reads one; a
/// count too large for a `usize` is read as the largest.
fn uniq_count(text: &str) -> Option<usize> {
    let text = text.trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r']);
    let text = text.strip_prefix('+').unwrap_or(text);
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    Some(text.parse().unwrap_or(usize::MAX))
}

pub async fn uniq(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut counted = false;
    let mut repeated = false;
    let mut unique_only = false;
    let mut ignore_case = false;
    let mut skip_fields = 0usize;
    let mut skip_chars = 0usize;
    let mut compare_chars: Option<usize> = None;
    let mut all_repeated = false;
    // How `--all-repeated` sets groups apart: `none`, `prepend` or `separate`.
    let mut delimit = "none";
    let operands = parsed.operands;
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short('c') => counted = true,
            OptKey::Short('d') => repeated = true,
            OptKey::Short('D') if !value.is_empty() => {
                let methods: &[&[&str]] = &[&["none"], &["prepend"], &["separate"]];
                match argument("all-repeated", &value, methods) {
                    Ok(method) => (all_repeated, delimit) = (true, method),
                    Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
                }
            }
            OptKey::Short('D') => all_repeated = true,
            OptKey::Short('u') => unique_only = true,
            OptKey::Short('i') => ignore_case = true,
            _ => {
                let (slot, what) = match key {
                    OptKey::Short('f') => (&mut skip_fields, "fields to skip"),
                    OptKey::Short('s') => (&mut skip_chars, "bytes to skip"),
                    _ => (compare_chars.insert(0), "bytes to compare"),
                };
                let Some(count) = uniq_count(&value) else {
                    prog.err(&format!("{value}: invalid number of {what}"))
                        .await?;
                    return Ok(1);
                };
                *slot = count;
            }
        }
    }
    let input = operands.first().cloned().unwrap_or_else(|| "-".to_owned());
    let bytes = match read_operand(prog, &input).await? {
        Ok(bytes) => bytes,
        Err(error) => {
            prog.err(&format!("{}: {}", input, describe(error))).await?;
            return Ok(1);
        }
    };
    let text = String::from_utf8_lossy(&bytes).into_owned();
    let mut items: Vec<&str> = text.split('\n').collect();
    if items.last().is_some_and(|l| l.is_empty()) {
        items.pop();
    }
    let key = |line: &str| -> String {
        let mut rest = line;
        for _ in 0..skip_fields {
            if rest.is_empty() {
                break;
            }
            rest = rest.trim_start_matches([' ', '\t']);
            rest = rest.trim_start_matches(|c: char| c != ' ' && c != '\t');
        }
        let mut key: String = rest.chars().skip(skip_chars).collect();
        if let Some(n) = compare_chars {
            key = key.chars().take(n).collect();
        }
        if ignore_case {
            key = key.to_lowercase();
        }
        key
    };
    let mut groups: Vec<(usize, Vec<&str>)> = Vec::new();
    for line in items {
        match groups.last_mut() {
            Some((count, members))
                if members.first().is_some_and(|first| key(first) == key(line)) =>
            {
                *count = count.saturating_add(1);
                members.push(line);
            }
            _ => groups.push((1, vec![line])),
        }
    }
    let mut out = String::new();
    for (count, members) in groups {
        if repeated && count < 2 || unique_only && count > 1 || all_repeated && count < 2 {
            continue;
        }
        if all_repeated {
            if delimit == "prepend" || delimit == "separate" && !out.is_empty() {
                out.push('\n');
            }
            for member in members {
                out.push_str(member);
                out.push('\n');
            }
            continue;
        }
        let first = members.first().copied().unwrap_or_default();
        if counted {
            out.push_str(&format!("{count:7} {first}\n"));
        } else {
            out.push_str(first);
            out.push('\n');
        }
    }
    match operands.get(1) {
        Some(path) => {
            if let Err(error) = prog.write_file(path, out.into_bytes()).await? {
                prog.err(&format!("{}: {}", path, describe(error))).await?;
                return Ok(1);
            }
        }
        None => prog.out(out.as_bytes()).await?,
    }
    Ok(0)
}

// ---------------------------------------------------------------------------
// tr
// ---------------------------------------------------------------------------

/// Expand a `tr` set: escapes, ranges, classes and `[c*n]` repeats.
fn tr_set(text: &str) -> Result<Vec<char>, String> {
    let chars: Vec<char> = text.chars().collect();
    let mut out: Vec<char> = Vec::new();
    let mut index = 0usize;
    let read_char = |index: &mut usize| -> Option<char> {
        let ch = *chars.get(*index)?;
        *index = index.saturating_add(1);
        if ch != '\\' {
            return Some(ch);
        }
        let Some(&next) = chars.get(*index) else {
            return Some('\\');
        };
        *index = index.saturating_add(1);
        Some(match next {
            'n' => '\n',
            't' => '\t',
            'r' => '\r',
            'a' => '\u{7}',
            'b' => '\u{8}',
            'f' => '\u{c}',
            'v' => '\u{b}',
            '\\' => '\\',
            '0'..='7' => {
                let mut value = next.to_digit(8).unwrap_or(0);
                for _ in 0..2 {
                    match chars.get(*index).and_then(|c| c.to_digit(8)) {
                        Some(d) => {
                            value = value.saturating_mul(8).saturating_add(d);
                            *index = index.saturating_add(1);
                        }
                        None => break,
                    }
                }
                char::from_u32(value).unwrap_or('\0')
            }
            other => other,
        })
    };
    while index < chars.len() {
        if chars.get(index) == Some(&'[') && chars.get(index.saturating_add(1)) == Some(&':') {
            let rest: String = chars
                .get(index.saturating_add(2)..)
                .unwrap_or_default()
                .iter()
                .collect();
            if let Some(end) = rest.find(":]") {
                let name = rest.get(..end).unwrap_or_default();
                let members: Vec<char> = (0u8..=127)
                    .map(char::from)
                    .filter(|c| crate::machine::pattern::named_class(name, *c))
                    .collect();
                if members.is_empty()
                    && !matches!(
                        name,
                        "alpha"
                            | "digit"
                            | "alnum"
                            | "upper"
                            | "lower"
                            | "space"
                            | "blank"
                            | "punct"
                            | "print"
                            | "graph"
                            | "cntrl"
                            | "xdigit"
                    )
                {
                    return Err(format!("invalid character class ‘{name}’"));
                }
                out.extend(members);
                index = index
                    .saturating_add(2)
                    .saturating_add(end)
                    .saturating_add(2);
                continue;
            }
        }
        if chars.get(index) == Some(&'[') && chars.get(index.saturating_add(2)) == Some(&'*') {
            let rest: String = chars
                .get(index.saturating_add(3)..)
                .unwrap_or_default()
                .iter()
                .collect();
            if let Some(end) = rest.find(']') {
                let ch = chars.get(index.saturating_add(1)).copied().unwrap_or(' ');
                let count: usize = rest.get(..end).unwrap_or_default().parse().unwrap_or(0);
                out.extend(std::iter::repeat_n(
                    ch,
                    count.max(if count == 0 { 0 } else { 1 }),
                ));
                if count == 0 {
                    out.push('\u{F8FF}');
                }
                index = index
                    .saturating_add(3)
                    .saturating_add(end)
                    .saturating_add(1);
                continue;
            }
        }
        let Some(ch) = read_char(&mut index) else {
            break;
        };
        if chars.get(index) == Some(&'-') && index.saturating_add(1) < chars.len() {
            let mut probe = index.saturating_add(1);
            if let Some(end) = read_char(&mut probe) {
                if end < ch {
                    return Err(format!(
                        "range-endpoints of ‘{ch}-{end}’ are in reverse collating sequence order"
                    ));
                }
                let (a, b) = (u32::from(ch), u32::from(end));
                out.extend((a..=b).filter_map(char::from_u32));
                index = probe;
                continue;
            }
        }
        out.push(ch);
    }
    Ok(out)
}

pub async fn tr(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let mut delete = false;
    let mut squeeze = false;
    let mut complement = false;
    let mut truncate = false;
    let sets = parsed.operands;
    for (key, _) in parsed.options {
        match key {
            OptKey::Short('d') => delete = true,
            OptKey::Short('s') => squeeze = true,
            OptKey::Short('t') => truncate = true,
            _ => complement = true,
        }
    }
    let wanted = if delete && squeeze {
        2
    } else if delete || (squeeze && sets.len() < 2) {
        1
    } else {
        2
    };
    if sets.len() < wanted {
        let message = match sets.last() {
            None => "missing operand".to_owned(),
            Some(last) if delete => format!(
                "missing operand after ‘{last}’\nTwo strings must be given when both deleting and squeezing repeats."
            ),
            Some(last) => format!(
                "missing operand after ‘{last}’\nTwo strings must be given when translating."
            ),
        };
        prog.err(&message).await?;
        prog.err_raw("Try 'tr --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    if sets.len() > wanted {
        let mut message = format!(
            "extra operand ‘{}’",
            sets.get(wanted).cloned().unwrap_or_default()
        );
        if delete && !squeeze && wanted == 1 {
            message.push_str(
                "\nOnly one string may be given when deleting without squeezing repeats.",
            );
        }
        prog.err(&message).await?;
        prog.err_raw("Try 'tr --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    let mut first = match tr_set(sets.first().map_or("", String::as_str)) {
        Ok(set) => set,
        Err(message) => {
            prog.err(&message).await?;
            return Ok(1);
        }
    };
    let mut second = match sets.get(1).map(|s| tr_set(s)).transpose() {
        Ok(set) => set.unwrap_or_default(),
        Err(message) => {
            prog.err(&message).await?;
            return Ok(1);
        }
    };
    let repeats = second.contains(&'\u{F8FF}');
    if truncate && !delete && !repeats && !second.is_empty() {
        if complement {
            // The complement in byte order, cut as any SET1 is, then read plainly.
            first = (0u8..=255)
                .map(char::from)
                .filter(|c| !first.contains(c))
                .take(second.len())
                .collect();
            complement = false;
        } else {
            first.truncate(second.len());
        }
    }
    let bytes = match prog.stdin_all().await? {
        Ok(bytes) => bytes,
        Err(error) => {
            prog.err(&format!("read error: {}", describe(error)))
                .await?;
            return Ok(1);
        }
    };
    let text = String::from_utf8_lossy(&bytes);
    let in_first = |c: char| first.contains(&c) != complement;
    let mut out = String::new();
    let mut last: Option<char> = None;
    if delete {
        let squeeze_set = second.clone();
        for c in text.chars() {
            if in_first(c) {
                continue;
            }
            if squeeze && squeeze_set.contains(&c) && last == Some(c) {
                continue;
            }
            out.push(c);
            last = Some(c);
        }
    } else if sets.len() == 1 {
        for c in text.chars() {
            if squeeze && in_first(c) && last == Some(c) {
                continue;
            }
            out.push(c);
            last = Some(c);
        }
    } else {
        let filler = second.iter().position(|c| *c == '\u{F8FF}');
        if let Some(at) = filler {
            let ch = at
                .checked_sub(1)
                .and_then(|i| second.get(i))
                .copied()
                .unwrap_or(' ');
            let need = first.len().saturating_sub(second.len().saturating_sub(1));
            let mut expanded: Vec<char> = second.get(..at).unwrap_or_default().to_vec();
            expanded.extend(std::iter::repeat_n(ch, need));
            expanded.extend(second.get(at.saturating_add(1)..).unwrap_or_default());
            second = expanded;
        }
        let map = |c: char| -> char {
            if complement {
                return second.last().copied().unwrap_or(c);
            }
            match first.iter().rposition(|x| *x == c) {
                Some(at) => second.get(at).or(second.last()).copied().unwrap_or(c),
                None => c,
            }
        };
        let upper_lower = sets.first().is_some_and(|s| s.contains("[:lower:]"))
            && sets.get(1).is_some_and(|s| s.contains("[:upper:]"));
        let lower_upper = sets.first().is_some_and(|s| s.contains("[:upper:]"))
            && sets.get(1).is_some_and(|s| s.contains("[:lower:]"));
        for c in text.chars() {
            let mapped = if upper_lower && c.is_ascii_lowercase() {
                c.to_ascii_uppercase()
            } else if lower_upper && c.is_ascii_uppercase() {
                c.to_ascii_lowercase()
            } else if in_first(c) {
                map(c)
            } else {
                c
            };
            if squeeze && second.contains(&mapped) && last == Some(mapped) && in_first(c) {
                continue;
            }
            out.push(mapped);
            last = Some(mapped);
        }
    }
    prog.out(out.as_bytes()).await?;
    Ok(0)
}
