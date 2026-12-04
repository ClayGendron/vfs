//! Programs that are functions of their operands, their input and the line's
//! own variables: `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and
//! `which`. None asks its host anything but the files it is named.
//!
//! Options are read as getopt reads them. An option GNU's program does not
//! know prints GNU's `invalid option` and a `Try` line; one it knows and this
//! library does not serve prints `option '-X' is not supported`. Both exit 1.

use crate::machine::Flow;

use super::{Prog, describe};

/// The status of a misuse, as each of these programs exits on one.
const USAGE: i32 = 1;
/// The status `env` exits with when it cannot do what it was asked.
const ENV_FAILED: i32 = 125;
/// Bytes `seq` gathers before it writes, so a reader that stops early stops it soon.
const SEQ_CHUNK: usize = 4096;

// ---------------------------------------------------------------------------
// Options
// ---------------------------------------------------------------------------

/// What a program takes: short flags, short options with a value, long names, and the forms
/// GNU's program knows that this one does not serve.
struct Forms {
    flags: &'static str,
    valued: &'static str,
    long: &'static [(&'static str, char, bool)],
    unserved: &'static str,
    unserved_long: &'static [&'static str],
    /// `seq` reads `-1` as a number, not an option.
    numbers: bool,
}

enum Misuse {
    Invalid(char),
    Unrecognized(String),
    Missing(String),
    Unserved(String),
}

type Parsed = (Vec<(char, String)>, Vec<String>);

fn getopt(args: &[String], forms: &Forms) -> Result<Parsed, Misuse> {
    let mut options = Vec::new();
    let mut operands = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        if arg == "--" {
            operands.extend(rest.by_ref().cloned());
            break;
        }
        if let Some(long) = arg.strip_prefix("--") {
            let (name, inline) = match long.split_once('=') {
                Some((name, value)) => (name, Some(value.to_owned())),
                None => (long, None),
            };
            if forms.unserved_long.contains(&name) {
                return Err(Misuse::Unserved(format!("--{name}")));
            }
            let Some((_, letter, takes)) = forms.long.iter().find(|(n, _, _)| *n == name) else {
                return Err(Misuse::Unrecognized(arg.clone()));
            };
            let value = if *takes {
                match inline.or_else(|| rest.next().cloned()) {
                    Some(value) => value,
                    None => {
                        return Err(Misuse::Missing(format!(
                            "option '--{name}' requires an argument"
                        )));
                    }
                }
            } else {
                String::new()
            };
            options.push((*letter, value));
            continue;
        }
        let numeric = forms.numbers
            && arg
                .chars()
                .nth(1)
                .is_some_and(|c| c.is_ascii_digit() || c == '.');
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty() && !numeric) else {
            operands.push(arg.clone());
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            if forms.unserved.contains(letter) {
                return Err(Misuse::Unserved(format!("-{letter}")));
            }
            if forms.valued.contains(letter) {
                let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => match rest.next() {
                        Some(value) => value.clone(),
                        None => {
                            return Err(Misuse::Missing(format!(
                                "option requires an argument -- '{letter}'"
                            )));
                        }
                    },
                };
                options.push((letter, value));
                break;
            }
            if !forms.flags.contains(letter) {
                return Err(Misuse::Invalid(letter));
            }
            options.push((letter, String::new()));
        }
    }
    Ok((options, operands))
}

/// Print a misuse as GNU's program prints it, and its status.
async fn misuse(prog: &mut Prog<'_>, misuse: Misuse) -> Result<i32, Flow> {
    match misuse {
        Misuse::Invalid(letter) => usage(prog, &format!("invalid option -- '{letter}'")).await,
        Misuse::Unrecognized(arg) => usage(prog, &format!("unrecognized option '{arg}'")).await,
        Misuse::Missing(message) => usage(prog, &message).await,
        Misuse::Unserved(form) => {
            prog.err(&format!("option '{form}' is not supported"))
                .await?;
            Ok(USAGE)
        }
    }
}

/// `name: message`, then GNU's pointer to `--help`.
async fn usage(prog: &mut Prog<'_>, message: &str) -> Result<i32, Flow> {
    prog.err(message).await?;
    let hint = format!("Try '{} --help' for more information.\n", prog.name);
    prog.sh.error_text(&hint).await?;
    Ok(USAGE)
}

// ---------------------------------------------------------------------------
// basename and dirname
// ---------------------------------------------------------------------------

const BASENAME: Forms = Forms {
    flags: "az",
    valued: "s",
    long: &[
        ("multiple", 'a', false),
        ("suffix", 's', true),
        ("zero", 'z', false),
    ],
    unserved: "",
    unserved_long: &["help", "version"],
    numbers: false,
};

pub async fn basename(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &BASENAME) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, error).await,
    };
    let mut multiple = false;
    let mut suffix = String::new();
    let mut end = '\n';
    for (letter, value) in options {
        match letter {
            'a' => multiple = true,
            's' => {
                multiple = true;
                suffix = value;
            }
            _ => end = '\0',
        }
    }
    let names: Vec<&String> = match operands.as_slice() {
        [] => return usage(prog, "missing operand").await,
        [name, given] if !multiple => {
            suffix = given.clone();
            vec![name]
        }
        [_, _, extra, ..] if !multiple => {
            return usage(prog, &format!("extra operand ‘{extra}’")).await;
        }
        all => all.iter().collect(),
    };
    let mut out = String::new();
    for name in names {
        out.push_str(&base_of(name, &suffix));
        out.push(end);
    }
    prog.out(out.as_bytes()).await?;
    Ok(0)
}

/// The last component of `name`, less `suffix` when it ends with it and is more than it.
pub fn base_of(name: &str, suffix: &str) -> String {
    if name.is_empty() {
        return String::new();
    }
    let trimmed = name.trim_end_matches('/');
    if trimmed.is_empty() {
        return "/".to_owned();
    }
    let base = trimmed.rsplit('/').next().unwrap_or(trimmed);
    match base.strip_suffix(suffix) {
        Some(stem) if !suffix.is_empty() && !stem.is_empty() => stem.to_owned(),
        _ => base.to_owned(),
    }
}

const DIRNAME: Forms = Forms {
    flags: "z",
    valued: "",
    long: &[("zero", 'z', false)],
    unserved: "",
    unserved_long: &["help", "version"],
    numbers: false,
};

pub async fn dirname(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &DIRNAME) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, error).await,
    };
    if operands.is_empty() {
        return usage(prog, "missing operand").await;
    }
    let end = if options.is_empty() { '\n' } else { '\0' };
    let mut out = String::new();
    for name in &operands {
        out.push_str(dir_of(name));
        out.push(end);
    }
    prog.out(out.as_bytes()).await?;
    Ok(0)
}

/// Everything of `name` before its last component: `.` for a bare name, `/` at the root.
pub fn dir_of(name: &str) -> &str {
    let trimmed = name.trim_end_matches('/');
    if trimmed.is_empty() {
        return if name.is_empty() { "." } else { "/" };
    }
    let Some((head, _)) = trimmed.rsplit_once('/') else {
        return ".";
    };
    let head = head.trim_end_matches('/');
    if head.is_empty() { "/" } else { head }
}

// ---------------------------------------------------------------------------
// seq
// ---------------------------------------------------------------------------

const SEQ: Forms = Forms {
    flags: "w",
    valued: "s",
    long: &[("separator", 's', true), ("equal-width", 'w', false)],
    unserved: "f",
    unserved_long: &["format", "help", "version"],
    numbers: true,
};

pub async fn seq(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &SEQ) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, error).await,
    };
    let mut separator = "\n".to_owned();
    let mut equal = false;
    for (letter, value) in options {
        if letter == 's' {
            separator = value;
        } else {
            equal = true;
        }
    }
    let mut numbers = Vec::new();
    for operand in &operands {
        match operand.parse::<i64>() {
            Ok(number) => numbers.push(i128::from(number)),
            Err(_) if operand.trim().parse::<f64>().is_ok() => {
                prog.err("a number that is not an integer is not supported")
                    .await?;
                return Ok(USAGE);
            }
            Err(_) => {
                let message = format!("invalid floating point argument: ‘{operand}’");
                return usage(prog, &message).await;
            }
        }
    }
    let (first, step, last) = match numbers.as_slice() {
        [] => return usage(prog, "missing operand").await,
        [last] => (1, 1, *last),
        [first, last] => (*first, 1, *last),
        [first, step, last] => (*first, *step, *last),
        _ => {
            let extra = operands.get(3).cloned().unwrap_or_default();
            return usage(prog, &format!("extra operand ‘{extra}’")).await;
        }
    };
    if step == 0 {
        let given = operands.get(1).cloned().unwrap_or_default();
        return usage(prog, &format!("invalid Zero increment value: ‘{given}’")).await;
    }
    let width = if equal {
        first.to_string().len().max(last.to_string().len())
    } else {
        0
    };
    let mut chunk = String::new();
    let mut value = first;
    let mut any = false;
    while (step > 0 && value <= last) || (step < 0 && value >= last) {
        if any {
            chunk.push_str(&separator);
        }
        any = true;
        chunk.push_str(&padded(value, width));
        if chunk.len() >= SEQ_CHUNK {
            prog.out(chunk.as_bytes()).await?;
            chunk.clear();
        }
        value = value.saturating_add(step);
    }
    if any {
        chunk.push('\n');
    }
    prog.out(chunk.as_bytes()).await?;
    Ok(0)
}

/// `value` zero-padded after its sign to `width` characters.
fn padded(value: i128, width: usize) -> String {
    let digits = value.unsigned_abs().to_string();
    let sign = if value < 0 { "-" } else { "" };
    let room = width.saturating_sub(sign.len());
    format!("{sign}{digits:0>room$}")
}

// ---------------------------------------------------------------------------
// nl
// ---------------------------------------------------------------------------

const NL: Forms = Forms {
    flags: "p",
    valued: "bhfnwsvi",
    long: &[
        ("body-numbering", 'b', true),
        ("header-numbering", 'h', true),
        ("footer-numbering", 'f', true),
        ("number-format", 'n', true),
        ("number-width", 'w', true),
        ("number-separator", 's', true),
        ("starting-line-number", 'v', true),
        ("line-increment", 'i', true),
        ("no-renumber", 'p', false),
    ],
    unserved: "dl",
    unserved_long: &["section-delimiter", "join-blank-lines", "help", "version"],
    numbers: false,
};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Style {
    All,
    NonEmpty,
    None,
}

pub async fn nl(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, mut operands) = match getopt(args, &NL) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, error).await,
    };
    let mut styles = [Style::None, Style::NonEmpty, Style::None];
    let mut format = "rn".to_owned();
    let mut width: usize = 6;
    let mut separator = "\t".to_owned();
    let mut start: i64 = 1;
    let mut increment: i64 = 1;
    let mut renumber = true;
    for (letter, value) in options {
        let section = match letter {
            'h' => 0,
            'b' => 1,
            'f' => 2,
            'n' if ["ln", "rn", "rz"].contains(&value.as_str()) => {
                format = value;
                continue;
            }
            'n' => return usage(prog, &format!("invalid line numbering format: ‘{value}’")).await,
            'w' => match value.parse::<usize>() {
                Ok(n) if n > 0 => {
                    width = n;
                    continue;
                }
                _ => {
                    return usage(prog, &format!("invalid line number field width: ‘{value}’"))
                        .await;
                }
            },
            's' => {
                separator = value;
                continue;
            }
            'v' | 'i' => match value.parse::<i64>() {
                Ok(n) => {
                    if letter == 'v' {
                        start = n;
                    } else {
                        increment = n;
                    }
                    continue;
                }
                Err(_) => {
                    let what = if letter == 'v' {
                        "starting line number"
                    } else {
                        "line number increment"
                    };
                    return usage(prog, &format!("invalid {what}: ‘{value}’")).await;
                }
            },
            _ => {
                renumber = false;
                continue;
            }
        };
        let style = match value.as_str() {
            "a" => Style::All,
            "t" => Style::NonEmpty,
            "n" => Style::None,
            other if other.starts_with('p') => {
                prog.err(&format!("option '-{letter} {other}' is not supported"))
                    .await?;
                return Ok(USAGE);
            }
            other => {
                return usage(prog, &format!("invalid line numbering style: ‘{other}’")).await;
            }
        };
        if let Some(slot) = styles.get_mut(section) {
            *slot = style;
        }
    }
    if operands.is_empty() {
        operands.push("-".to_owned());
    }
    let mut status = 0;
    let mut text = Vec::new();
    for operand in &operands {
        match prog.file(operand).await? {
            Ok(bytes) => text.extend_from_slice(&bytes),
            Err(error) => {
                prog.err(&format!("{operand}: {}", describe(error))).await?;
                status = 1;
            }
        }
    }
    let blank = " ".repeat(width.saturating_add(separator.len()));
    let mut section = 1;
    let mut number = start;
    let mut out = Vec::new();
    let mut lines = text.split(|b| *b == b'\n').peekable();
    while let Some(line) = lines.next() {
        if line.is_empty() && lines.peek().is_none() {
            break;
        }
        let delimiter = match line {
            b"\\:\\:\\:" => Some(0),
            b"\\:\\:" => Some(1),
            b"\\:" => Some(2),
            _ => None,
        };
        if let Some(next) = delimiter {
            section = next;
            if renumber {
                number = start;
            }
            out.push(b'\n');
            continue;
        }
        let style = styles.get(section).copied().unwrap_or(Style::None);
        if style == Style::All || (style == Style::NonEmpty && !line.is_empty()) {
            out.extend_from_slice(numbered(number, width, &format).as_bytes());
            out.extend_from_slice(separator.as_bytes());
            number = number.saturating_add(increment);
        } else {
            out.extend_from_slice(blank.as_bytes());
        }
        out.extend_from_slice(line);
        out.push(b'\n');
    }
    prog.out(&out).await?;
    Ok(status)
}

/// A line number in the field `nl -n` names: `ln` left, `rn` right, `rz` right with zeros.
fn numbered(number: i64, width: usize, format: &str) -> String {
    match format {
        "ln" => format!("{number:<width$}"),
        "rz" => padded(i128::from(number), width),
        _ => format!("{number:>width$}"),
    }
}

// ---------------------------------------------------------------------------
// printenv, env and which
// ---------------------------------------------------------------------------

pub async fn printenv(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    if let Some(option) = args.iter().find(|arg| arg.starts_with('-')) {
        prog.err(&format!("option '{option}' is not supported"))
            .await?;
        return Ok(2);
    }
    let exported = prog.sh.exported();
    let mut out = String::new();
    let mut status = 0;
    if args.is_empty() {
        for (name, value) in &exported {
            out.push_str(&format!("{name}={value}\n"));
        }
    }
    for name in args {
        match exported.iter().find(|(n, _)| n == name) {
            Some((_, value)) => {
                out.push_str(value);
                out.push('\n');
            }
            None => status = 1,
        }
    }
    prog.out(out.as_bytes()).await?;
    Ok(status)
}

pub async fn env(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    if !args.is_empty() {
        prog.err("an argument is not supported; env prints the exported variables")
            .await?;
        return Ok(ENV_FAILED);
    }
    printenv(prog, args).await
}

pub async fn which(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    if let Some(option) = args.iter().find(|arg| arg.starts_with('-')) {
        prog.err(&format!("option '{option}' is not supported"))
            .await?;
        return Ok(2);
    }
    let mut out = String::new();
    let mut status = 0;
    for name in args {
        if prog.sh.programs.contains_key(name) {
            out.push_str(&format!("/usr/bin/{name}\n"));
        } else {
            status = 1;
        }
    }
    prog.out(out.as_bytes()).await?;
    Ok(status)
}

#[cfg(test)]
mod tests {
    use super::{base_of, dir_of, padded};

    #[test]
    fn names_at_their_edges() {
        assert_eq!(base_of("a/b.tar.gz", ".gz"), "b.tar");
        assert_eq!(base_of("//", ""), "/");
        assert_eq!(dir_of("///a//"), "/");
        assert_eq!(dir_of("a/"), ".");
        assert_eq!(padded(-3, 4), "-003");
        assert_eq!(padded(12, 1), "12");
    }
}
