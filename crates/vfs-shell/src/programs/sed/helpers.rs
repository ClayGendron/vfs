use super::compile::*;
use super::exec::{Line, Range};
use super::*;

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// Each command's range state at the start of an input: only `0,/re/` starts open.
pub(super) fn fresh_ranges(program: &Program) -> Vec<Range> {
    program
        .cmds
        .iter()
        .map(|cmd| Range {
            active: cmd.first == Some(Addr::Line(0)),
            end: 0,
        })
        .collect()
}

pub(super) fn failure(message: &str, status: i32) -> SedOutput {
    SedOutput {
        stderr: format!("sed: {message}\n").into_bytes(),
        status,
        ..SedOutput::default()
    }
}

pub(super) fn usage_error(message: &str) -> SedOutput {
    SedOutput {
        stderr: format!("sed: {message}\n{}", usage()).into_bytes(),
        status: 1,
        ..SedOutput::default()
    }
}

/// The synopsis of `sed`, the first line of its manual.
pub const USAGE: &str = "Usage: sed [OPTION]... {script-only-if-no-other-script} [input-file]...\n";

/// The synopsis of `sed` and the pointer to its manual.
pub(super) fn usage() -> String {
    format!("{USAGE}Try 'sed --help' for more information.\n")
}

/// What `--help` and `--version` print: the manual, or the shell's version.
pub(super) fn answered(asked: &Misuse) -> SedOutput {
    let text = match (asked, manuals::entry("sed")) {
        (Misuse::Help, Some(manual)) => manuals::printed(manual),
        _ => manuals::version("sed", manuals::DEFAULT_BRAND),
    };
    SedOutput {
        stdout: text.into_bytes(),
        ..SedOutput::default()
    }
}

/// Join the script pieces and compile them.
pub(super) fn compile(
    options: &Options,
    files: &Files,
    stdin: &[u8],
) -> Result<Program, SedOutput> {
    let mut text: Vec<char> = Vec::new();
    let mut chunks = Vec::new();
    let mut expressions = 0usize;
    for source in &options.sources {
        let (body, origin) = match source {
            Source::Expr(body) => {
                expressions = expressions.saturating_add(1);
                (body.clone(), Origin::Expr(expressions))
            }
            Source::File(name) => {
                let bytes = if name == "-" {
                    Ok(stdin.to_vec())
                } else {
                    files
                        .get(name)
                        .cloned()
                        .unwrap_or_else(|| Err("No such file or directory".to_owned()))
                };
                match bytes {
                    Ok(bytes) => (
                        String::from_utf8_lossy(&bytes).into_owned(),
                        Origin::File(name.clone()),
                    ),
                    Err(error) => {
                        return Err(failure(&format!("couldn't open file {name}: {error}"), 4));
                    }
                }
            }
        };
        let mut body: Vec<char> = body.chars().collect();
        if matches!(origin, Origin::File(_)) && body.last() == Some(&'\n') {
            body.pop();
        }
        chunks.push(Chunk {
            start: text.len(),
            len: body.len(),
            origin,
        });
        text.extend(body);
        text.push('\n');
    }
    text.pop();
    let parser = Parser {
        text: &text,
        pos: 0,
        chunks: &chunks,
        extended: options.extended,
        sandbox: options.sandbox,
        program: Program {
            cmds: Vec::new(),
            regexes: Vec::new(),
            reads: Vec::new(),
            writes: Vec::new(),
            quiet: false,
        },
        open: Vec::new(),
        labels: Vec::new(),
    };
    parser.program()
}

/// A regex as the script wrote it, turned into the engine's extended syntax.
pub(super) fn translate_regex(pattern: &str, extended: bool) -> Result<String, String> {
    let chars: Vec<char> = pattern.chars().collect();
    let mut out = String::new();
    let mut at = 0usize;
    while let Some(&ch) = chars.get(at) {
        at = at.saturating_add(1);
        match ch {
            '\\' => {
                let Some(&next) = chars.get(at) else {
                    out.push('\\');
                    break;
                };
                at = at.saturating_add(1);
                if next.is_ascii_digit() && next != '0' {
                    return Err("back-references in a regex are not supported".to_owned());
                }
                match decode_escape(&chars, &mut at, next) {
                    Some(literal) => out.push(literal),
                    None => {
                        out.push('\\');
                        out.push(next);
                    }
                }
                if next == '{' && !extended && chars.get(at) == Some(&',') {
                    out.push('0');
                }
            }
            '[' => {
                out.push('[');
                at = copy_bracket(&chars, at, &mut out);
            }
            '{' if extended && chars.get(at) == Some(&',') => out.push_str("{0"),
            other => out.push(other),
        }
    }
    Ok(if extended { out } else { bre_to_ere(&out) })
}

/// Copy a bracket expression from just after its `[`, turning `\n` and `\t` into their characters.
pub(super) fn copy_bracket(chars: &[char], start: usize, out: &mut String) -> usize {
    let mut at = start;
    if chars.get(at) == Some(&'^') {
        out.push('^');
        at = at.saturating_add(1);
    }
    if chars.get(at) == Some(&']') {
        out.push(']');
        at = at.saturating_add(1);
    }
    while let Some(&ch) = chars.get(at) {
        at = at.saturating_add(1);
        match ch {
            ']' => {
                out.push(']');
                return at;
            }
            '[' if matches!(chars.get(at), Some(':' | '.' | '=')) => {
                let delim = chars.get(at).copied().unwrap_or(':');
                out.push('[');
                out.push(delim);
                at = at.saturating_add(1);
                while let Some(&inner) = chars.get(at) {
                    at = at.saturating_add(1);
                    out.push(inner);
                    if inner == delim && chars.get(at) == Some(&']') {
                        out.push(']');
                        at = at.saturating_add(1);
                        break;
                    }
                }
            }
            '\\' => match chars.get(at) {
                Some('n') => {
                    out.push('\n');
                    at = at.saturating_add(1);
                }
                Some('t') => {
                    out.push('\t');
                    at = at.saturating_add(1);
                }
                _ => out.push('\\'),
            },
            other => out.push(other),
        }
    }
    at
}

/// The character GNU's escapes `\a \f \n \r \t \v \cX \dNNN \oNNN \xHH` stand for; `at` is just after the letter.
pub(super) fn decode_escape(chars: &[char], at: &mut usize, letter: char) -> Option<char> {
    match letter {
        'a' => Some('\u{7}'),
        'f' => Some('\u{c}'),
        'n' => Some('\n'),
        'r' => Some('\r'),
        't' => Some('\t'),
        'v' => Some('\u{b}'),
        'c' => {
            let next = chars.get(*at).copied().filter(char::is_ascii)?;
            *at = at.saturating_add(1);
            let code = u32::from(next.to_ascii_uppercase()) ^ 0x40;
            char::from_u32(code)
        }
        'd' => radix(chars, at, 10, 3),
        'o' => radix(chars, at, 8, 3),
        'x' => radix(chars, at, 16, 2),
        _ => None,
    }
}

pub(super) fn radix(chars: &[char], at: &mut usize, base: u32, most: usize) -> Option<char> {
    let mut value = 0u32;
    let mut digits = 0usize;
    while digits < most {
        let Some(digit) = chars.get(*at).and_then(|c| c.to_digit(base)) else {
            break;
        };
        value = value.saturating_mul(base).saturating_add(digit);
        *at = at.saturating_add(1);
        digits = digits.saturating_add(1);
    }
    if digits == 0 {
        None
    } else {
        char::from_u32(value)
    }
}

/// An `s` replacement as `match_slash` left it, split into text, groups and case changes.
pub(super) fn parse_replacement(raw: &str) -> Vec<Part> {
    let chars: Vec<char> = raw.chars().collect();
    let mut parts = Vec::new();
    let mut text = String::new();
    let mut at = 0usize;
    let flush = |text: &mut String, parts: &mut Vec<Part>| {
        if !text.is_empty() {
            parts.push(Part::Text(std::mem::take(text)));
        }
    };
    while let Some(&ch) = chars.get(at) {
        at = at.saturating_add(1);
        if ch == '&' {
            flush(&mut text, &mut parts);
            parts.push(Part::Group(0));
            continue;
        }
        if ch != '\\' {
            text.push(ch);
            continue;
        }
        let Some(&next) = chars.get(at) else {
            text.push('\\');
            break;
        };
        at = at.saturating_add(1);
        if let Some(digit) = next.to_digit(10) {
            flush(&mut text, &mut parts);
            parts.push(Part::Group(usize::try_from(digit).unwrap_or(0)));
            continue;
        }
        let case = match next {
            'L' => Some(CaseOp::Lower),
            'U' => Some(CaseOp::Upper),
            'l' => Some(CaseOp::LowerNext),
            'u' => Some(CaseOp::UpperNext),
            'E' => Some(CaseOp::End),
            _ => None,
        };
        if let Some(op) = case {
            flush(&mut text, &mut parts);
            parts.push(Part::Case(op));
            continue;
        }
        text.push(decode_escape(&chars, &mut at, next).unwrap_or(next));
    }
    flush(&mut text, &mut parts);
    parts
}

/// Append the replacement for one match, applying GNU's case conversions.
pub(super) fn expand(parts: &[Part], chars: &[char], caps: &Captures, out: &mut String) {
    let mut mode: Option<Case> = None;
    let mut once: Option<Case> = None;
    for part in parts {
        match part {
            Part::Text(text) => push_cased(out, text.chars(), mode, &mut once),
            Part::Group(group) => {
                if let Some(Some((start, end))) = caps.get(*group) {
                    let piece = chars.get(*start..*end).unwrap_or_default();
                    push_cased(out, piece.iter().copied(), mode, &mut once);
                }
            }
            Part::Case(op) => match op {
                CaseOp::Lower => {
                    mode = Some(Case::Lower);
                    once = None;
                }
                CaseOp::Upper => {
                    mode = Some(Case::Upper);
                    once = None;
                }
                CaseOp::LowerNext => once = Some(Case::Lower),
                CaseOp::UpperNext => once = Some(Case::Upper),
                CaseOp::End => {
                    mode = None;
                    once = None;
                }
            },
        }
    }
}

pub(super) fn push_cased(
    out: &mut String,
    chars: impl Iterator<Item = char>,
    mode: Option<Case>,
    once: &mut Option<Case>,
) {
    for ch in chars {
        match once.take().or(mode) {
            Some(Case::Upper) => out.extend(ch.to_uppercase()),
            Some(Case::Lower) => out.extend(ch.to_lowercase()),
            None => out.push(ch),
        }
    }
}

/// The text of `a`, `i` or `c` with its escapes resolved: a backslash before any other character drops.
pub(super) fn unescape_text(raw: &[char]) -> String {
    let mut out = String::new();
    let mut at = 0usize;
    while let Some(&ch) = raw.get(at) {
        at = at.saturating_add(1);
        if ch != '\\' {
            out.push(ch);
            continue;
        }
        let Some(&next) = raw.get(at) else {
            break;
        };
        at = at.saturating_add(1);
        out.push(decode_escape(raw, &mut at, next).unwrap_or(next));
    }
    out
}

/// One side of a `y` command, with `\\`, `\n` and the other escapes resolved.
pub(super) fn unescape_y(raw: &str) -> Vec<char> {
    let chars: Vec<char> = raw.chars().collect();
    let mut out = Vec::new();
    let mut at = 0usize;
    while let Some(&ch) = chars.get(at) {
        at = at.saturating_add(1);
        if ch != '\\' {
            out.push(ch);
            continue;
        }
        let Some(&next) = chars.get(at) else {
            out.push('\\');
            break;
        };
        at = at.saturating_add(1);
        match next {
            '\\' => out.push('\\'),
            _ => match decode_escape(&chars, &mut at, next) {
                Some(decoded) => out.push(decoded),
                None => {
                    out.push('\\');
                    out.push(next);
                }
            },
        }
    }
    out
}

pub(super) fn split_lines(bytes: &[u8], delim: char, unit: usize) -> Vec<Line> {
    let text = String::from_utf8_lossy(bytes);
    let mut lines = Vec::new();
    let mut rest: &str = &text;
    while !rest.is_empty() {
        match rest.split_once(delim) {
            Some((line, after)) => {
                lines.push(Line {
                    text: line.to_owned(),
                    chomped: true,
                    unit,
                });
                rest = after;
            }
            None => {
                lines.push(Line {
                    text: rest.to_owned(),
                    chomped: false,
                    unit,
                });
                break;
            }
        }
    }
    lines
}

/// The `l` command's view of the pattern space: escapes for the unprintable, wrapped at `width`.
pub(super) fn list(text: &str, width: usize, delim: char) -> String {
    let mut out = String::new();
    let mut column = 0usize;
    for byte in text.bytes() {
        let piece = match byte {
            b'\\' => "\\\\".to_owned(),
            0x07 => "\\a".to_owned(),
            0x08 => "\\b".to_owned(),
            0x0c => "\\f".to_owned(),
            b'\n' => "\\n".to_owned(),
            b'\r' => "\\r".to_owned(),
            b'\t' => "\\t".to_owned(),
            0x0b => "\\v".to_owned(),
            0x20..=0x7e => char::from(byte).to_string(),
            _ => format!("\\{byte:03o}"),
        };
        if width > 0 && column.saturating_add(piece.len()) > width.saturating_sub(1) {
            out.push_str("\\\n");
            column = 0;
        }
        column = column.saturating_add(piece.len());
        out.push_str(&piece);
    }
    out.push('$');
    out.push(delim);
    out
}

/// Where `-i` with `suffix` keeps the original: a `*` in the suffix stands for the file's name.
pub(super) fn backup_name(name: &str, suffix: &str) -> String {
    if !suffix.contains('*') {
        return format!("{name}{suffix}");
    }
    let (dir, base) = match name.rsplit_once('/') {
        Some((dir, base)) => (format!("{dir}/"), base),
        None => (String::new(), name),
    };
    let replaced = suffix.replace('*', base);
    if replaced.contains('/') {
        replaced
    } else {
        format!("{dir}{replaced}")
    }
}

pub(super) fn capitalize(message: &str) -> String {
    let mut chars = message.chars();
    match chars.next() {
        Some(first) => first.to_uppercase().chain(chars).collect(),
        None => String::new(),
    }
}

pub(super) fn push_char(bytes: &mut Vec<u8>, ch: char) {
    let mut buffer = [0u8; 4];
    bytes.extend_from_slice(ch.encode_utf8(&mut buffer).as_bytes());
}
