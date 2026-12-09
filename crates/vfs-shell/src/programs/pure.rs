//! Programs that are functions of their operands, their input and the line's
//! own variables: `basename`, `dirname`, `seq`, `nl`, `printenv`, `env` and
//! `which`. None asks its host anything but the files it is named. `which`
//! finds no file for a builtin of the shell, since none is at a path.
//!
//! Options are read as getopt reads them, a long option by any unique prefix.
//! An option GNU's program does not know prints GNU's message and a `Try`
//! line; one it knows and this library does not serve prints `option '-X' is
//! not supported`. Both exit with GNU's usage status: 1, but 2 for `printenv`
//! and `which` and 125 for `env`.
//!
//! `seq` and `nl` write through a buffer of [`CHUNK`] bytes and return to the
//! host's slice at each flush, so a long run is bounded by the line's budgets
//! and its slice, never held in one string.

use crate::machine::{Flow, io};

use super::{Prog, describe};

/// The status of a misuse for most of these programs.
const USAGE: i32 = 1;
/// The status `printenv` and `which` exit with on a misuse.
const USAGE_TWO: i32 = 2;
/// The status `env` exits with when it cannot do what it was asked.
const ENV_FAILED: i32 = 125;
/// Bytes a program gathers before it writes and returns to the slice.
pub const CHUNK: usize = 4096;
/// The widest `nl -w` GNU takes: C's `INT_MAX`.
const WIDEST: u64 = 2_147_483_647;

// ---------------------------------------------------------------------------
// Options
// ---------------------------------------------------------------------------

/// A long option: its name, the short letter it stands for (none when this library does not
/// serve it), and whether it takes a value. Listed in GNU's order, which its messages follow.
pub(super) struct Long {
    name: &'static str,
    letter: Option<char>,
    takes: bool,
}

pub(super) const fn long(name: &'static str, letter: char, takes: bool) -> Long {
    Long {
        name,
        letter: Some(letter),
        takes,
    }
}

pub(super) const fn unserved(name: &'static str) -> Long {
    Long {
        name,
        letter: None,
        takes: false,
    }
}

/// What a program takes: short flags, short options with a value, long names, the short forms
/// GNU's program knows that this one does not serve, and the status of a misuse.
pub(super) struct Forms {
    pub(super) flags: &'static str,
    pub(super) valued: &'static str,
    pub(super) long: &'static [Long],
    pub(super) unserved: &'static str,
    /// `seq` reads `-1` as a number, not an option.
    pub(super) numbers: bool,
    pub(super) status: i32,
}

pub(super) enum Misuse {
    Invalid(char),
    /// A message GNU follows with its `Try` line.
    Usage(String),
    Unserved(String),
}

pub(super) type Parsed = (Vec<(char, String)>, Vec<String>);

pub(super) fn getopt(args: &[String], forms: &Forms) -> Result<Parsed, Misuse> {
    let mut options = Vec::new();
    let mut operands = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        if arg == "--" {
            operands.extend(rest.by_ref().cloned());
            break;
        }
        if let Some(text) = arg.strip_prefix("--") {
            let (name, inline) = match text.split_once('=') {
                Some((name, value)) => (name, Some(value.to_owned())),
                None => (text, None),
            };
            let option = resolve(arg, name, forms.long)?;
            let Some(letter) = option.letter else {
                return Err(Misuse::Unserved(format!("--{}", option.name)));
            };
            let value = match (option.takes, inline) {
                (false, None) => String::new(),
                (false, Some(_)) => {
                    return Err(Misuse::Usage(format!(
                        "option '--{}' doesn't allow an argument",
                        option.name
                    )));
                }
                (true, Some(value)) => value,
                (true, None) => rest.next().cloned().ok_or_else(|| {
                    Misuse::Usage(format!("option '--{}' requires an argument", option.name))
                })?,
            };
            options.push((letter, value));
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
                    None => rest.next().cloned().ok_or_else(|| {
                        Misuse::Usage(format!("option requires an argument -- '{letter}'"))
                    })?,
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

/// The long option `name` names exactly or by a unique prefix, as getopt_long resolves it.
fn resolve<'f>(arg: &str, name: &str, table: &'f [Long]) -> Result<&'f Long, Misuse> {
    if let Some(exact) = table.iter().find(|option| option.name == name) {
        return Ok(exact);
    }
    let candidates: Vec<&Long> = table
        .iter()
        .filter(|option| option.name.starts_with(name))
        .collect();
    match candidates.as_slice() {
        [one] => Ok(one),
        [] => Err(Misuse::Usage(format!("unrecognized option '{arg}'"))),
        many => {
            let names: Vec<String> = many.iter().map(|o| format!("'--{}'", o.name)).collect();
            Err(Misuse::Usage(format!(
                "option '{arg}' is ambiguous; possibilities: {}",
                names.join(" ")
            )))
        }
    }
}

/// Print a misuse as GNU's program prints it, and its status.
pub(super) async fn misuse(
    prog: &mut Prog<'_>,
    forms: &Forms,
    misuse: Misuse,
) -> Result<i32, Flow> {
    match misuse {
        Misuse::Invalid(letter) => {
            let message = format!("invalid option -- '{letter}'");
            usage(prog, &message, forms.status).await
        }
        Misuse::Usage(message) => usage(prog, &message, forms.status).await,
        Misuse::Unserved(form) => {
            prog.err(&format!("option '{form}' is not supported"))
                .await?;
            Ok(forms.status)
        }
    }
}

/// `name: message`, then GNU's pointer to `--help`, and `status`.
pub(super) async fn usage(prog: &mut Prog<'_>, message: &str, status: i32) -> Result<i32, Flow> {
    prog.err(message).await?;
    let hint = format!("Try '{} --help' for more information.\n", prog.name);
    prog.sh.error_text(&hint).await?;
    Ok(status)
}

// ---------------------------------------------------------------------------
// Output
// ---------------------------------------------------------------------------

/// Standard output gathered a chunk at a time: each full chunk is written, and the program
/// returns to the slice, so no width or count is ever held whole.
struct Sink {
    buffer: Vec<u8>,
}

impl Sink {
    fn new() -> Sink {
        Sink {
            buffer: Vec::with_capacity(CHUNK),
        }
    }

    async fn push(&mut self, prog: &mut Prog<'_>, bytes: &[u8]) -> Result<(), Flow> {
        self.buffer.extend_from_slice(bytes);
        if self.buffer.len() >= CHUNK {
            self.flush(prog).await?;
        }
        Ok(())
    }

    /// `count` copies of `byte`, a chunk at a time.
    async fn fill(&mut self, prog: &mut Prog<'_>, byte: u8, count: u64) -> Result<(), Flow> {
        let mut left = count;
        while left > 0 {
            let room = CHUNK.saturating_sub(self.buffer.len()).max(1);
            let take = usize::try_from(left).unwrap_or(room).min(room);
            self.buffer
                .resize(self.buffer.len().saturating_add(take), byte);
            left = left.saturating_sub(take as u64);
            if self.buffer.len() >= CHUNK {
                self.flush(prog).await?;
            }
        }
        Ok(())
    }

    async fn flush(&mut self, prog: &mut Prog<'_>) -> Result<(), Flow> {
        prog.out(&self.buffer).await?;
        self.buffer.clear();
        io::checkpoint(&prog.sh.hub).await?;
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// basename and dirname
// ---------------------------------------------------------------------------

const BASENAME: Forms = Forms {
    flags: "az",
    valued: "s",
    long: &[
        long("multiple", 'a', false),
        long("suffix", 's', true),
        long("zero", 'z', false),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "",
    numbers: false,
    status: USAGE,
};

pub async fn basename(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &BASENAME) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &BASENAME, error).await,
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
        [] => return usage(prog, "missing operand", USAGE).await,
        [name, given] if !multiple => {
            suffix = given.clone();
            vec![name]
        }
        [_, _, extra, ..] if !multiple => {
            return usage(prog, &format!("extra operand ‘{extra}’"), USAGE).await;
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
    long: &[
        long("zero", 'z', false),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "",
    numbers: false,
    status: USAGE,
};

pub async fn dirname(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &DIRNAME) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &DIRNAME, error).await,
    };
    if operands.is_empty() {
        return usage(prog, "missing operand", USAGE).await;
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
    long: &[
        unserved("format"),
        long("separator", 's', true),
        long("equal-width", 'w', false),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "f",
    numbers: true,
    status: USAGE,
};

pub async fn seq(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &SEQ) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &SEQ, error).await,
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
        let text = operand.trim_start();
        match text.parse::<i64>() {
            Ok(number) => numbers.push(i128::from(number)),
            Err(_) if text.parse::<f64>().is_ok_and(f64::is_nan) => {
                let message = format!(
                    "invalid \u{2018}not-a-number\u{2019} argument: \u{2018}{operand}\u{2019}"
                );
                return usage(prog, &message, USAGE).await;
            }
            Err(_) if gnu_reads_as_number(text) => {
                prog.err("only a decimal integer that fits 64 bits is supported")
                    .await?;
                return Ok(USAGE);
            }
            Err(_) => {
                let message = format!("invalid floating point argument: ‘{operand}’");
                return usage(prog, &message, USAGE).await;
            }
        }
    }
    let (first, step, last) = match numbers.as_slice() {
        [] => return usage(prog, "missing operand", USAGE).await,
        [last] => (1, 1, *last),
        [first, last] => (*first, 1, *last),
        [first, step, last] => (*first, *step, *last),
        _ => {
            let extra = operands.get(3).cloned().unwrap_or_default();
            return usage(prog, &format!("extra operand ‘{extra}’"), USAGE).await;
        }
    };
    if step == 0 {
        let given = operands.get(1).cloned().unwrap_or_default();
        let message = format!("invalid Zero increment value: ‘{given}’");
        return usage(prog, &message, USAGE).await;
    }
    let width = if equal {
        first.to_string().len().max(last.to_string().len())
    } else {
        0
    };
    let mut sink = Sink::new();
    let mut value = first;
    let mut any = false;
    while (step > 0 && value <= last) || (step < 0 && value >= last) {
        if any {
            sink.push(prog, separator.as_bytes()).await?;
        }
        any = true;
        sink.push(prog, padded(value, width).as_bytes()).await?;
        value = value.saturating_add(step);
    }
    if any {
        sink.push(prog, b"\n").await?;
    }
    sink.flush(prog).await?;
    Ok(0)
}

/// Whether GNU's `seq` reads `text` as a number: a decimal, an exponent, a hexadecimal form,
/// an infinity, or an integer too wide for 64 bits. Not-a-number is no number to GNU.
fn gnu_reads_as_number(text: &str) -> bool {
    if let Ok(number) = text.parse::<f64>() {
        return !number.is_nan();
    }
    let unsigned = text.trim_start_matches(['+', '-']);
    unsigned
        .strip_prefix("0x")
        .or_else(|| unsigned.strip_prefix("0X"))
        .is_some_and(|hex| {
            !hex.is_empty() && hex.chars().all(|c| c.is_ascii_hexdigit() || c == '.')
        })
}

/// `value` zero-padded after its sign to `width` characters; `width` is at most 20 here.
fn padded(value: i128, width: usize) -> String {
    let digits = value.unsigned_abs().to_string();
    let sign = if value < 0 { "-" } else { "" };
    let zeros = width
        .saturating_sub(sign.len())
        .saturating_sub(digits.len());
    format!("{sign}{}{digits}", "0".repeat(zeros))
}

// ---------------------------------------------------------------------------
// nl
// ---------------------------------------------------------------------------

const NL: Forms = Forms {
    flags: "p",
    valued: "bhfnwsvi",
    long: &[
        long("body-numbering", 'b', true),
        long("header-numbering", 'h', true),
        long("footer-numbering", 'f', true),
        long("starting-line-number", 'v', true),
        long("line-increment", 'i', true),
        long("no-renumber", 'p', false),
        unserved("join-blank-lines"),
        long("number-separator", 's', true),
        long("number-width", 'w', true),
        long("number-format", 'n', true),
        unserved("section-delimiter"),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "dl",
    numbers: false,
    status: USAGE,
};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Style {
    All,
    NonEmpty,
    None,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Format {
    Left,
    Right,
    Zeros,
}

/// How `nl` numbers, as its options set it.
struct Numbering {
    styles: [Style; 3],
    format: Format,
    width: u64,
    separator: String,
    start: i64,
    increment: i64,
    renumber: bool,
}

/// Where `nl` stands as it reads its files in turn.
struct Place {
    section: usize,
    number: i64,
    /// The last number printed was the widest; the next numbered line is an overflow.
    overflow: bool,
}

pub async fn nl(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, mut operands) = match getopt(args, &NL) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &NL, error).await,
    };
    let numbering = match numbering(options) {
        Ok(numbering) => numbering,
        Err((message, hint)) if hint => return usage(prog, &message, USAGE).await,
        Err((message, _)) => {
            prog.err(&message).await?;
            return Ok(USAGE);
        }
    };
    if operands.is_empty() {
        operands.push("-".to_owned());
    }
    let mut status = 0;
    let mut place = Place {
        section: 1,
        number: numbering.start,
        overflow: false,
    };
    let mut sink = Sink::new();
    for operand in &operands {
        let text = match prog.file(operand).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                sink.flush(prog).await?;
                prog.err(&format!("{operand}: {}", describe(error))).await?;
                status = 1;
                continue;
            }
        };
        let body = text.strip_suffix(b"\n").unwrap_or(&text);
        if text.is_empty() {
            continue;
        }
        for line in body.split(|b| *b == b'\n') {
            if !number_line(prog, &mut sink, &numbering, &mut place, line).await? {
                sink.flush(prog).await?;
                prog.err("line number overflow").await?;
                return Ok(1);
            }
        }
    }
    sink.flush(prog).await?;
    Ok(status)
}

/// Print one line as `nl` does; false when its number would overflow, before it prints.
async fn number_line(
    prog: &mut Prog<'_>,
    sink: &mut Sink,
    numbering: &Numbering,
    place: &mut Place,
    line: &[u8],
) -> Result<bool, Flow> {
    let delimiter = match line {
        b"\\:\\:\\:" => Some(0),
        b"\\:\\:" => Some(1),
        b"\\:" => Some(2),
        _ => None,
    };
    if let Some(next) = delimiter {
        place.section = next;
        if numbering.renumber {
            place.number = numbering.start;
            place.overflow = false;
        }
        sink.push(prog, b"\n").await?;
        return Ok(true);
    }
    let style = numbering
        .styles
        .get(place.section)
        .copied()
        .unwrap_or(Style::None);
    if style == Style::All || (style == Style::NonEmpty && !line.is_empty()) {
        if place.overflow {
            return Ok(false);
        }
        let digits = place.number.unsigned_abs().to_string();
        let sign: &[u8] = if place.number < 0 { b"-" } else { b"" };
        let length = (digits.len().saturating_add(sign.len())) as u64;
        let room = numbering.width.saturating_sub(length);
        match numbering.format {
            Format::Left => {
                sink.push(prog, sign).await?;
                sink.push(prog, digits.as_bytes()).await?;
                sink.fill(prog, b' ', room).await?;
            }
            Format::Right => {
                sink.fill(prog, b' ', room).await?;
                sink.push(prog, sign).await?;
                sink.push(prog, digits.as_bytes()).await?;
            }
            Format::Zeros => {
                sink.push(prog, sign).await?;
                sink.fill(prog, b'0', room).await?;
                sink.push(prog, digits.as_bytes()).await?;
            }
        }
        sink.push(prog, numbering.separator.as_bytes()).await?;
        match place.number.checked_add(numbering.increment) {
            Some(next) => place.number = next,
            None => place.overflow = true,
        }
    } else {
        let blank = numbering
            .width
            .saturating_add(numbering.separator.len() as u64);
        sink.fill(prog, b' ', blank).await?;
    }
    sink.push(prog, line).await?;
    sink.push(prog, b"\n").await?;
    Ok(true)
}

/// `nl`'s options read into how it numbers, or the message it refuses one with and whether
/// GNU follows that message with its `Try` line.
fn numbering(options: Vec<(char, String)>) -> Result<Numbering, (String, bool)> {
    let mut numbering = Numbering {
        styles: [Style::None, Style::NonEmpty, Style::None],
        format: Format::Right,
        width: 6,
        separator: "\t".to_owned(),
        start: 1,
        increment: 1,
        renumber: true,
    };
    for (letter, value) in options {
        let section = match letter {
            'h' => 0,
            'b' => 1,
            'f' => 2,
            'n' => {
                numbering.format = match value.as_str() {
                    "ln" => Format::Left,
                    "rn" => Format::Right,
                    "rz" => Format::Zeros,
                    _ => {
                        let message = format!("invalid line numbering format: ‘{value}’");
                        return Err((message, true));
                    }
                };
                continue;
            }
            'w' => {
                numbering.width = width(&value)?;
                continue;
            }
            's' => {
                numbering.separator = value;
                continue;
            }
            'v' | 'i' => {
                let Ok(n) = value.parse::<i64>() else {
                    let what = if letter == 'v' {
                        "starting line number"
                    } else {
                        "line number increment"
                    };
                    return Err((format!("invalid {what}: ‘{value}’"), true));
                };
                if letter == 'v' {
                    numbering.start = n;
                } else {
                    numbering.increment = n;
                }
                continue;
            }
            _ => {
                numbering.renumber = false;
                continue;
            }
        };
        let style = match value.as_str() {
            "a" => Style::All,
            "t" => Style::NonEmpty,
            "n" => Style::None,
            other if other.starts_with('p') => {
                return Err((
                    format!("option '-{letter} {other}' is not supported"),
                    false,
                ));
            }
            other => {
                return Err((format!("invalid line numbering style: ‘{other}’"), true));
            }
        };
        if let Some(slot) = numbering.styles.get_mut(section) {
            *slot = style;
        }
    }
    Ok(numbering)
}

/// A field width for `nl -w`, from 1 to GNU's widest, with GNU's messages past either end.
fn width(value: &str) -> Result<u64, (String, bool)> {
    let digits = !value.is_empty() && value.bytes().all(|b| b.is_ascii_digit());
    match value.parse::<u64>() {
        Ok(0) => Err((
            format!("invalid line number field width: ‘{value}’: Numerical result out of range"),
            false,
        )),
        Ok(n) if n <= WIDEST => Ok(n),
        _ if digits => Err((
            format!(
                "invalid line number field width: ‘{value}’: Value too large for defined data type"
            ),
            false,
        )),
        _ => Err((format!("invalid line number field width: ‘{value}’"), true)),
    }
}

// ---------------------------------------------------------------------------
// printenv, env and which
// ---------------------------------------------------------------------------

const PRINTENV: Forms = Forms {
    flags: "",
    valued: "",
    long: &[unserved("null"), unserved("help"), unserved("version")],
    unserved: "0",
    numbers: false,
    status: USAGE_TWO,
};

pub async fn printenv(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let names = match getopt(args, &PRINTENV) {
        Ok((_, names)) => names,
        Err(error) => return misuse(prog, &PRINTENV, error).await,
    };
    print_exported(prog, &names).await
}

async fn print_exported(prog: &mut Prog<'_>, names: &[String]) -> Result<i32, Flow> {
    let exported = prog.sh.exported();
    let mut out = String::new();
    let mut status = 0;
    if names.is_empty() {
        for (name, value) in &exported {
            out.push_str(&format!("{name}={value}\n"));
        }
    }
    for name in names {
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

const ENV: Forms = Forms {
    flags: "",
    valued: "",
    long: &[
        unserved("ignore-environment"),
        unserved("null"),
        unserved("unset"),
        unserved("chdir"),
        unserved("split-string"),
        unserved("debug"),
        unserved("help"),
        unserved("version"),
    ],
    unserved: "i0uCSv",
    numbers: false,
    status: ENV_FAILED,
};

pub async fn env(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    match getopt(args, &ENV) {
        Ok((_, operands)) if operands.is_empty() => print_exported(prog, &[]).await,
        Ok(_) => {
            prog.err("an argument is not supported; env prints the exported variables")
                .await?;
            Ok(ENV_FAILED)
        }
        Err(error) => misuse(prog, &ENV, error).await,
    }
}

const WHICH: Forms = Forms {
    flags: "",
    valued: "",
    long: &[],
    unserved: "as",
    numbers: false,
    status: USAGE_TWO,
};

/// `which NAME...` prints the file each NAME runs. A command word of the shell
/// is a builtin, at no path, so no NAME has a file: it prints nothing and exits
/// 1 when any NAME was given, 0 when none was.
pub async fn which(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    match getopt(args, &WHICH) {
        Ok((_, names)) => Ok(i32::from(!names.is_empty())),
        Err(error) => misuse(prog, &WHICH, error).await,
    }
}

#[cfg(test)]
mod tests {
    use super::{base_of, dir_of, gnu_reads_as_number, padded, width};

    #[test]
    fn names_at_their_edges() {
        assert_eq!(base_of("a/b.tar.gz", ".gz"), "b.tar");
        assert_eq!(base_of("//", ""), "/");
        assert_eq!(dir_of("///a//"), "/");
        assert_eq!(dir_of("a/"), ".");
        assert_eq!(padded(-3, 4), "-003");
        assert_eq!(padded(12, 1), "12");
    }

    #[test]
    fn numbers_at_their_edges() {
        assert!(gnu_reads_as_number("-0x1F"));
        assert!(!gnu_reads_as_number("0x"));
        assert!(!gnu_reads_as_number("x"));
        assert!(!gnu_reads_as_number("NaN"));
        assert!(gnu_reads_as_number("Infinity"));
        assert_eq!(width("2147483647"), Ok(2_147_483_647));
        assert!(width("0").is_err());
        assert_eq!(
            width("w"),
            Err(("invalid line number field width: ‘w’".to_owned(), true))
        );
    }
}
