//! Line-oriented streaming text programs: `cat`, `head`, `tail`, and `wc`.

use super::*;

// ---------------------------------------------------------------------------
// cat
// ---------------------------------------------------------------------------

pub async fn cat(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let operands = parsed.operands;
    let mut number = false;
    let mut nonblank = false;
    let mut squeeze = false;
    let mut ends = false;
    let mut tabs = false;
    let mut visible = false;
    for (key, _) in parsed.options {
        match key {
            OptKey::Short('n') => number = true,
            OptKey::Short('b') => nonblank = true,
            OptKey::Short('s') => squeeze = true,
            OptKey::Short('E') => ends = true,
            OptKey::Short('T') => tabs = true,
            OptKey::Short('v') => visible = true,
            OptKey::Short('A') => {
                visible = true;
                ends = true;
                tabs = true;
            }
            OptKey::Short('e') => {
                visible = true;
                ends = true;
            }
            OptKey::Short('t') => {
                visible = true;
                tabs = true;
            }
            _ => {}
        }
    }
    let plain = !(number || nonblank || squeeze || ends || tabs || visible);
    if prog.is_terminal_capture()
        && plain
        && operands.len() == 1
        && let Some(name) = operands.first()
        && name != "-"
        && !name.starts_with("/dev/")
        && !name.is_empty()
    {
        return match prog.cat_terminal_file(name).await? {
            Ok(()) => Ok(0),
            Err(error) => {
                prog.err(&format!("{}: {}", name, describe(error))).await?;
                Ok(1)
            }
        };
    }
    let mut status = 0;
    let mut line_number = 0u64;
    let mut last_blank = false;
    let mut at_line_start = true;
    for name in operands_or_stdin(operands) {
        if plain && name == "-" {
            loop {
                match prog.stdin_chunk().await? {
                    Ok(Some(chunk)) => prog.out(&chunk).await?,
                    Ok(None) => break,
                    Err(error) => {
                        prog.err(&format!("-: {}", describe(error))).await?;
                        status = 1;
                        break;
                    }
                }
            }
            continue;
        }
        let bytes = match read_operand(prog, &name).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                // GNU quotes a name a shell would misread; the empty name is the one met here.
                let shown = if name.is_empty() { "''" } else { name.as_str() };
                prog.err(&format!("{}: {}", shown, describe(error))).await?;
                status = 1;
                continue;
            }
        };
        if plain {
            prog.out(&bytes).await?;
            continue;
        }
        let mut out = Vec::new();
        for line in lines(&bytes) {
            let body = strip_newline(line);
            let has_newline = line.len() > body.len();
            let blank = body.is_empty() && has_newline;
            if squeeze && blank && last_blank {
                continue;
            }
            last_blank = blank;
            if at_line_start && (number && !nonblank || nonblank && !blank) {
                line_number = line_number.saturating_add(1);
                out.extend_from_slice(format!("{line_number:6}\t").as_bytes());
            }
            for &byte in body {
                if tabs && byte == b'\t' {
                    out.extend_from_slice(b"^I");
                } else if visible && byte != b'\t' {
                    show_byte(&mut out, byte);
                } else {
                    out.push(byte);
                }
            }
            if has_newline {
                if ends {
                    out.push(b'$');
                }
                out.push(b'\n');
            }
            at_line_start = has_newline;
        }
        prog.out(&out).await?;
    }
    Ok(status)
}

fn show_byte(out: &mut Vec<u8>, byte: u8) {
    match byte {
        0..=31 => {
            out.push(b'^');
            out.push(byte.wrapping_add(64));
        }
        127 => out.extend_from_slice(b"^?"),
        128..=159 => {
            out.extend_from_slice(b"M-^");
            out.push(byte.wrapping_sub(128).wrapping_add(64));
        }
        160..=254 => {
            out.extend_from_slice(b"M-");
            out.push(byte.wrapping_sub(128));
        }
        255 => out.extend_from_slice(b"M-^?"),
        _ => out.push(byte),
    }
}

// ---------------------------------------------------------------------------
// head and tail
// ---------------------------------------------------------------------------

/// A count for `head` and `tail`: how many, and whether it counts from the other end.
struct Count {
    value: u64,
    lines: bool,
    /// `head -n -N` (all but the last N) or `tail -n +N` (from line N).
    other_end: bool,
}

fn parse_size(text: &str) -> Option<u64> {
    let (digits, multiplier) = match text.find(|c: char| !c.is_ascii_digit()) {
        Some(at) => {
            let suffix = text.get(at..).unwrap_or_default();
            let multiplier: u64 = match suffix {
                "b" => 512,
                "k" | "K" | "KiB" => 1024,
                "kB" | "KB" => 1000,
                "M" | "MiB" => 1 << 20,
                "MB" => 1_000_000,
                "G" | "GiB" => 1 << 30,
                "GB" => 1_000_000_000,
                _ => return None,
            };
            (text.get(..at).unwrap_or_default(), multiplier)
        }
        None => (text, 1),
    };
    digits.parse::<u64>().ok()?.checked_mul(multiplier)
}

/// Parse `head`'s and `tail`'s options: the count, whether headers are forced or hidden, and operands.
async fn head_tail_options(
    prog: &mut Prog<'_>,
    args: &[String],
    tail: bool,
) -> Result<Result<(Count, Option<bool>, Vec<String>), i32>, Flow> {
    let mut count = Count {
        value: 10,
        lines: true,
        other_end: false,
    };
    let mut headers = None;
    let mut args = args;
    if let Some((legacy, rest)) = args.split_first().filter(|_| legacy_allowed(args, tail))
        && let Some((parsed, shown)) = legacy_count(legacy, tail)
    {
        count = parsed;
        headers = shown;
        args = rest;
    }
    let forms = if tail { &TAIL } else { &HEAD };
    let parsed = match getopt(args, forms) {
        Ok(parsed) => parsed,
        Err(Misuse::Invalid(digit)) if digit.is_ascii_digit() && tail => {
            prog.err(&format!("option used in invalid context -- {digit}"))
                .await?;
            return Ok(Err(1));
        }
        Err(Misuse::Invalid(digit)) if digit.is_ascii_digit() => {
            let message = format!("invalid trailing option -- {digit}");
            return Ok(Err(usage(prog, &message, 1).await?));
        }
        Err(error) => return Ok(Err(misuse(prog, forms, error).await?)),
    };
    for (key, value) in parsed.options {
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short(flag @ ('n' | 'c')) => {
                let (other_end, digits) = match (value.strip_prefix('-'), value.strip_prefix('+')) {
                    (Some(rest), _) => (!tail, rest.to_owned()),
                    (_, Some(rest)) => (tail, rest.to_owned()),
                    _ => (false, value.clone()),
                };
                match parse_size(&digits) {
                    Some(parsed) => {
                        count = Count {
                            value: parsed,
                            lines: flag == 'n',
                            other_end,
                        };
                    }
                    None => {
                        let what = if flag == 'n' { "lines" } else { "bytes" };
                        prog.err(&format!("invalid number of {what}: ‘{value}’"))
                            .await?;
                        return Ok(Err(1));
                    }
                }
            }
            OptKey::Short('q') => headers = Some(false),
            OptKey::Short('v') => headers = Some(true),
            OptKey::Short('f') if !value.is_empty() => {
                let modes: &[&[&str]] = &[&["descriptor"], &["name"]];
                if let Err(error) = argument("follow", &value, modes) {
                    return Ok(Err(usage(prog, &error.text(), ARGUMENT_STATUS).await?));
                }
            }
            _ => {}
        }
    }
    Ok(Ok((count, headers, operands_or_stdin(parsed.operands))))
}

/// Whether the first argument may be GNU's legacy count: always for `head`, and for `tail`
/// only when at most one file follows it.
fn legacy_allowed(args: &[String], tail: bool) -> bool {
    match args {
        [_] => true,
        [_, file] if tail => !(file.starts_with('-') && file.len() > 1),
        _ => !tail,
    }
}

/// GNU's legacy count `-N[bkm][cl][qv]`, and `+N` for `tail`: the count and any header choice.
fn legacy_count(arg: &str, tail: bool) -> Option<(Count, Option<bool>)> {
    let (other_end, text) = match (arg.strip_prefix('-'), arg.strip_prefix('+')) {
        (Some(text), _) => (false, text),
        (_, Some(text)) if tail => (true, text),
        _ => return None,
    };
    let end = text
        .find(|c: char| !c.is_ascii_digit())
        .unwrap_or(text.len());
    let (digits, letters) = text.split_at(end);
    let mut value: u64 = digits.parse().ok()?;
    let mut lines = true;
    let mut headers = None;
    for letter in letters.chars() {
        match letter {
            'b' => value = value.checked_mul(512)?,
            'k' => value = value.checked_mul(1024)?,
            'm' => value = value.checked_mul(1 << 20)?,
            'c' => lines = false,
            'l' => lines = true,
            'q' if !tail => headers = Some(false),
            'v' if !tail => headers = Some(true),
            'f' if tail => {}
            _ => return None,
        }
    }
    let count = Count {
        value,
        lines,
        other_end,
    };
    Some((count, headers))
}

pub async fn head(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (count, headers, operands) = match head_tail_options(prog, args, false).await? {
        Ok(parsed) => parsed,
        Err(status) => return Ok(status),
    };
    let show_headers = headers.unwrap_or(operands.len() > 1);
    let mut status = 0;
    let mut first = true;
    for name in operands {
        // Standard input is read only as far as it is needed.
        let bytes = if name == "-" && !count.other_end {
            let mut bytes = Vec::new();
            let mut failed = None;
            loop {
                if enough(&bytes, &count) {
                    break;
                }
                match prog.stdin_chunk().await? {
                    Ok(Some(chunk)) => bytes.extend_from_slice(&chunk),
                    Ok(None) => break,
                    Err(error) => {
                        failed = Some(error);
                        break;
                    }
                }
            }
            if let Some(error) = failed {
                prog.err(&format!(
                    "error reading 'standard input': {}",
                    describe(error)
                ))
                .await?;
                status = 1;
                continue;
            }
            bytes
        } else {
            match read_operand(prog, &name).await? {
                Ok(bytes) => bytes,
                Err(error) => {
                    let message = if error == HostError::IsADirectory {
                        format!("error reading '{name}': Is a directory")
                    } else {
                        format!("cannot open '{}' for reading: {}", name, describe(error))
                    };
                    prog.err(&message).await?;
                    status = 1;
                    continue;
                }
            }
        };
        if show_headers {
            let shown = if name == "-" {
                "'standard input'".to_owned()
            } else {
                name.clone()
            };
            let header = format!("{}==> {} <==\n", if first { "" } else { "\n" }, shown);
            prog.out(header.as_bytes()).await?;
        }
        first = false;
        let selected = head_select(&bytes, &count);
        prog.out(&selected).await?;
    }
    Ok(status)
}

fn enough(bytes: &[u8], count: &Count) -> bool {
    if count.lines {
        u64::try_from(bytes.iter().filter(|b| **b == b'\n').count()).unwrap_or(u64::MAX)
            >= count.value
    } else {
        bytes.len() as u64 >= count.value
    }
}

fn head_select(bytes: &[u8], count: &Count) -> Vec<u8> {
    let n = usize::try_from(count.value).unwrap_or(usize::MAX);
    if count.lines {
        let all = lines(bytes);
        let keep = if count.other_end {
            all.len().saturating_sub(n)
        } else {
            n.min(all.len())
        };
        all.get(..keep).unwrap_or_default().concat()
    } else {
        let keep = if count.other_end {
            bytes.len().saturating_sub(n)
        } else {
            n.min(bytes.len())
        };
        bytes.get(..keep).unwrap_or_default().to_vec()
    }
}

pub async fn tail(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (count, headers, operands) = match head_tail_options(prog, args, true).await? {
        Ok(parsed) => parsed,
        Err(status) => return Ok(status),
    };
    let show_headers = headers.unwrap_or(operands.len() > 1);
    let mut status = 0;
    let mut first = true;
    for name in operands {
        let bytes = match read_operand(prog, &name).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                let message = if error == HostError::IsADirectory {
                    format!("error reading '{name}': Is a directory")
                } else {
                    format!("cannot open '{}' for reading: {}", name, describe(error))
                };
                prog.err(&message).await?;
                status = 1;
                continue;
            }
        };
        if show_headers {
            let shown = if name == "-" {
                "standard input".to_owned()
            } else {
                name.clone()
            };
            let header = format!("{}==> {} <==\n", if first { "" } else { "\n" }, shown);
            prog.out(header.as_bytes()).await?;
        }
        first = false;
        let n = usize::try_from(count.value).unwrap_or(usize::MAX);
        let selected = if count.lines {
            let all = lines(&bytes);
            let from = if count.other_end {
                n.saturating_sub(1).min(all.len())
            } else {
                all.len().saturating_sub(n)
            };
            all.get(from..).unwrap_or_default().concat()
        } else {
            let from = if count.other_end {
                n.saturating_sub(1).min(bytes.len())
            } else {
                bytes.len().saturating_sub(n)
            };
            bytes.get(from..).unwrap_or_default().to_vec()
        };
        prog.out(&selected).await?;
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// wc
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Default)]
struct Counts {
    lines: u64,
    words: u64,
    chars: u64,
    bytes: u64,
    longest: u64,
}

fn count(bytes: &[u8]) -> Counts {
    let text = String::from_utf8_lossy(bytes);
    let mut counts = Counts {
        bytes: bytes.len() as u64,
        ..Counts::default()
    };
    let mut in_word = false;
    let mut width = 0u64;
    for ch in text.chars() {
        counts.chars = counts.chars.saturating_add(1);
        match ch {
            '\n' => {
                counts.lines = counts.lines.saturating_add(1);
                counts.longest = counts.longest.max(width);
                width = 0;
            }
            '\t' => width = (width / 8).saturating_add(1).saturating_mul(8),
            _ => width = width.saturating_add(1),
        }
        if ch.is_whitespace() {
            in_word = false;
        } else if !in_word {
            in_word = true;
            counts.words = counts.words.saturating_add(1);
        }
    }
    counts.longest = counts.longest.max(width);
    counts
}

pub async fn wc(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let operands = parsed.operands;
    let (mut l, mut w, mut c, mut m, mut big) = (false, false, false, false, false);
    for (key, _) in parsed.options {
        match key {
            OptKey::Short('l') => l = true,
            OptKey::Short('w') => w = true,
            OptKey::Short('c') => c = true,
            OptKey::Short('m') => m = true,
            _ => big = true,
        }
    }
    if !(l || w || c || m || big) {
        l = true;
        w = true;
        c = true;
    }
    let columns = [l, w, m, c, big].iter().filter(|x| **x).count();
    let named = !operands.is_empty();
    let operands = operands_or_stdin(operands);
    let mut results: Vec<(Option<Counts>, String)> = Vec::new();
    let mut status = 0;
    let mut total_size = 0u64;
    let mut any_stream = false;
    for name in &operands {
        if name == "-" {
            any_stream = true;
        }
        if name.is_empty() {
            prog.err("invalid zero-length file name").await?;
            status = 1;
            continue;
        }
        match read_operand(prog, name).await? {
            Ok(bytes) => {
                total_size = total_size.saturating_add(bytes.len() as u64);
                results.push((Some(count(&bytes)), name.clone()));
            }
            Err(error) => {
                prog.err(&format!("{}: {}", name, describe(error))).await?;
                status = 1;
                if error == HostError::IsADirectory {
                    results.push((Some(Counts::default()), name.clone()));
                } else {
                    results.push((None, name.clone()));
                }
            }
        }
    }
    let width = if columns == 1 && operands.len() <= 1 {
        1
    } else {
        let digits = total_size.to_string().len();
        if any_stream {
            digits.max(7)
        } else {
            digits.max(1)
        }
    };
    let format = |counts: &Counts, name: Option<&str>| -> String {
        let mut fields = Vec::new();
        for (on, value) in [
            (l, counts.lines),
            (w, counts.words),
            (m, counts.chars),
            (c, counts.bytes),
            (big, counts.longest),
        ] {
            if on {
                fields.push(format!("{value:>width$}"));
            }
        }
        let mut line = fields.join(" ");
        if let Some(name) = name {
            line.push(' ');
            line.push_str(name);
        }
        line.push('\n');
        line
    };
    let mut total = Counts::default();
    let mut out = String::new();
    for (counts, name) in &results {
        let Some(counts) = counts else { continue };
        total.lines = total.lines.saturating_add(counts.lines);
        total.words = total.words.saturating_add(counts.words);
        total.chars = total.chars.saturating_add(counts.chars);
        total.bytes = total.bytes.saturating_add(counts.bytes);
        total.longest = total.longest.max(counts.longest);
        out.push_str(&format(counts, if named { Some(name) } else { None }));
    }
    if operands.len() > 1 {
        out.push_str(&format(&total, Some("total")));
    }
    prog.out(out.as_bytes()).await?;
    Ok(status)
}

// ---------------------------------------------------------------------------
// tee
// ---------------------------------------------------------------------------

pub async fn tee(prog: &mut Prog<'_>, parsed: Parsed) -> Result<i32, Flow> {
    let modes: &[&[&str]] = &[&["warn"], &["warn-nopipe"], &["exit"], &["exit-nopipe"]];
    for (_, value) in parsed.options.iter().filter(|(key, value)| {
        *key == OptKey::Short('p') && value.as_deref().is_some_and(|v| !v.is_empty())
    }) {
        if let Err(error) = argument("output-error", value.as_deref().unwrap_or(""), modes) {
            return usage(prog, &error.text(), ARGUMENT_STATUS).await;
        }
    }
    let append = parsed.has_short('a');
    let files = parsed.operands;
    let mut bytes = Vec::new();
    let mut status = 0;
    loop {
        match prog.stdin_chunk().await? {
            Ok(Some(chunk)) => {
                prog.out(&chunk).await?;
                bytes.extend_from_slice(&chunk);
            }
            Ok(None) => break,
            Err(error) => {
                prog.err(&format!("'standard input': {}", describe(error)))
                    .await?;
                status = 1;
                break;
            }
        }
    }
    for file in files {
        let absolute = prog.abs(&file);
        prog.sync_path(&absolute).await?;
        let reply = prog
            .request(crate::machine::Request::Write {
                path: absolute,
                data: bytes.clone(),
                mode: if append {
                    crate::machine::WriteMode::Append
                } else {
                    crate::machine::WriteMode::Truncate
                },
            })
            .await?;
        if let crate::machine::Reply::Error(error) = reply {
            prog.err(&format!("{}: {}", file, describe(error))).await?;
            status = 1;
        }
    }
    Ok(status)
}
