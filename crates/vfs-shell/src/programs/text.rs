//! The text programs: `cat`, `head`, `tail`, `wc`, `cut`, `sort`, `uniq`,
//! `tr` and `tee`, each a transform of its input that prints what GNU
//! coreutils prints.

use std::cmp::Ordering;

use super::{
    ARGUMENT_STATUS, CommandSpec, Misuse, OptKey, Parsed, Prog, argument, describe, getopt, long,
    long_only, misuse, optional, unserved, usage,
};
use crate::machine::{EntryKind, Flow, HostError};

/// The operands, or standard input when there are none.
fn operands_or_stdin(operands: Vec<String>) -> Vec<String> {
    if operands.is_empty() {
        vec!["-".to_owned()]
    } else {
        operands
    }
}

/// Read one operand; a directory is an error, as reading one is.
async fn read_operand(prog: &mut Prog<'_>, name: &str) -> Result<Result<Vec<u8>, HostError>, Flow> {
    if name != "-"
        && !name.starts_with("/dev/")
        && let Some((EntryKind::Directory, _, _)) = prog.stat(name).await?
    {
        return Ok(Err(HostError::IsADirectory));
    }
    prog.file(name).await
}

/// Lines of `bytes`, each with its newline if it had one.
fn lines(bytes: &[u8]) -> Vec<&[u8]> {
    bytes.split_inclusive(|b| *b == b'\n').collect()
}

fn strip_newline(line: &[u8]) -> &[u8] {
    line.strip_suffix(b"\n").unwrap_or(line)
}

// ---------------------------------------------------------------------------
// cat
// ---------------------------------------------------------------------------

/// `-u` is taken and changes nothing here.
pub(super) const CAT: CommandSpec = CommandSpec {
    flags: "AbeEnstTuv",
    valued: "",
    long: &[
        long("number-nonblank", 'b', false),
        long("number", 'n', false),
        long("squeeze-blank", 's', false),
        long("show-nonprinting", 'v', false),
        long("show-ends", 'E', false),
        long("show-tabs", 'T', false),
        long("show-all", 'A', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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

pub(super) const HEAD: CommandSpec = CommandSpec {
    flags: "qv",
    valued: "cn",
    long: &[
        long("bytes", 'c', true),
        long("lines", 'n', true),
        long("quiet", 'q', false),
        long("silent", 'q', false),
        long("verbose", 'v', false),
        unserved("zero-terminated"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

/// `-f`, `-F` and `--follow` are taken: a file here does not grow while it is read.
pub(super) const TAIL: CommandSpec = CommandSpec {
    flags: "qvfF",
    valued: "cn",
    long: &[
        long("bytes", 'c', true),
        optional("follow", 'f'),
        long("lines", 'n', true),
        unserved("max-unchanged-stats"),
        unserved("pid"),
        long("quiet", 'q', false),
        unserved("retry"),
        long("silent", 'q', false),
        unserved("sleep-interval"),
        long("verbose", 'v', false),
        unserved("zero-terminated"),
        unserved("debug"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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

pub(super) const WC: CommandSpec = CommandSpec {
    flags: "lwcmL",
    valued: "",
    long: &[
        long("bytes", 'c', false),
        long("chars", 'm', false),
        long("lines", 'l', false),
        unserved("debug"),
        unserved("files0-from"),
        long("max-line-length", 'L', false),
        long("words", 'w', false),
        unserved("total"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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

/// `-n` is taken and changes nothing here. `--complement` and `--output-delimiter` have no
/// short letter and read as `C` and `O`.
pub(super) const CUT: CommandSpec = CommandSpec {
    flags: "sn",
    valued: "bcdf",
    long: &[
        long("bytes", 'b', true),
        long("characters", 'c', true),
        long("delimiter", 'd', true),
        long("fields", 'f', true),
        long("only-delimited", 's', false),
        long_only("output-delimiter", "output-delimiter", true),
        long_only("complement", "complement", false),
        unserved("zero-terminated"),
        unserved("whitespace-delimited"),
        unserved("no-partial"),
    ],
    unserved: "z",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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
        prog.sh
            .error_text("Try 'cut --help' for more information.\n")
            .await?;
        return Ok(1);
    };
    let ranges = match parse_list(&list) {
        Ok(ranges) => ranges,
        Err(message) => {
            prog.err(&message).await?;
            prog.sh
                .error_text("Try 'cut --help' for more information.\n")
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

/// `-S` and `-T` take their value and change nothing here.
pub(super) const SORT: CommandSpec = CommandSpec {
    flags: "nghrfbdVMuscCz",
    valued: "ktoST",
    long: &[
        long("ignore-leading-blanks", 'b', false),
        optional("check", 'c'),
        unserved("compress-program"),
        unserved("debug"),
        long("dictionary-order", 'd', false),
        long("ignore-case", 'f', false),
        unserved("files0-from"),
        long("general-numeric-sort", 'g', false),
        unserved("ignore-nonprinting"),
        long("key", 'k', true),
        unserved("merge"),
        long("month-sort", 'M', false),
        long("numeric-sort", 'n', false),
        long("human-numeric-sort", 'h', false),
        long("version-sort", 'V', false),
        unserved("random-sort"),
        unserved("random-source"),
        unserved("sort"),
        long("output", 'o', true),
        long("reverse", 'r', false),
        long("stable", 's', false),
        unserved("batch-size"),
        long("buffer-size", 'S', true),
        long("field-separator", 't', true),
        long("temporary-directory", 'T', true),
        long("unique", 'u', false),
        long("zero-terminated", 'z', false),
        unserved("parallel"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
};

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

// ---------------------------------------------------------------------------
// uniq
// ---------------------------------------------------------------------------

/// `--all-repeated[=METHOD]` is `-D`, with GNU's `none`, `prepend` and `separate`.
pub(super) const UNIQ: CommandSpec = CommandSpec {
    flags: "cdDui",
    valued: "fsw",
    long: &[
        long("count", 'c', false),
        long("repeated", 'd', false),
        optional("all-repeated", 'D'),
        unserved("group"),
        long("ignore-case", 'i', false),
        long("unique", 'u', false),
        long("skip-fields", 'f', true),
        long("skip-chars", 's', true),
        long("check-chars", 'w', true),
        unserved("zero-terminated"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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

/// GNU's `tr` ends its options at the first set.
pub(super) const TR: CommandSpec = CommandSpec {
    flags: "cCdst",
    valued: "",
    long: &[
        long("complement", 'c', false),
        long("delete", 'd', false),
        long("squeeze-repeats", 's', false),
        long("truncate-set1", 't', false),
    ],
    unserved: "",
    numbers: false,
    stops: true,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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
        prog.sh
            .error_text("Try 'tr --help' for more information.\n")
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
        prog.sh
            .error_text("Try 'tr --help' for more information.\n")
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

// ---------------------------------------------------------------------------
// tee
// ---------------------------------------------------------------------------

/// `-i`, `-p` and `--output-error` are taken and change nothing here.
pub(super) const TEE: CommandSpec = CommandSpec {
    flags: "aip",
    valued: "",
    long: &[
        long("append", 'a', false),
        long("ignore-interrupts", 'i', false),
        optional("output-error", 'p'),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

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
        crate::machine::exec::sync_path(prog.sh, &absolute).await?;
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
