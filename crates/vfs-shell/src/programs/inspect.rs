//! The programs that describe files from what the host says of them: `stat`,
//! `file` and `tree`. Each asks the host's `Stat` and `List`, and `file`
//! reads a file's bytes; none asks for anything a row does not carry.
//!
//! `stat [-c FORMAT|--format=FORMAT|--printf=FORMAT] [-L] FILE...` serves the
//! sequences `%n` (the name), `%N` (the name, quoted where a shell needs it), `%s` (the size),
//! `%F` (`regular file`, `regular empty file` or `directory`), `%A` (the mode
//! `ls -l` prints), `%a` (its octal digits) and `%%`; with no format it prints
//! the name, the size and the kind. `%y` and `%Y` print the modified time the
//! host's `Stat` gives, `-` and `0` where it keeps none, as GNU prints a birth
//! time it does not know. No other time and no owner is carried, and `%x %X %z
//! %Z %U %G %u %g %i %h %b` are refused as not supported, as are `-f` and `-t`. A
//! directory's size is what the host gives, not GNU's block of 4096.
//!
//! `file [-b] [--mime-type] FILE...` names `directory`, `empty`, `ASCII
//! text`, `Unicode text, UTF-8 text` (each perhaps `, with CRLF line
//! terminators` or `, with no line terminators`), or `data` for bytes that are
//! not text; `--mime-type` names `inode/directory`, `inode/x-empty`,
//! `text/plain` or `application/octet-stream`. A name it cannot open prints
//! `cannot open` and the reason, and `file` still exits 0, as GNU's does.
//!
//! `tree [-a] [-d] [-L LEVEL] [-I PATTERN] [-P PATTERN] [--noreport]
//! [DIRECTORY...]` draws each directory (`.` when none is named) in name
//! order, a name starting with `.` left out unless `-a`, and reports the
//! directories below the roots and the files. A pattern is a glob of names,
//! `|` between alternatives; `-I` leaves out what matches, `-P` keeps the
//! files that match. A root that is missing prints `  [error opening dir]` and
//! makes the status 2; a file named as a root prints the same and counts as a file.

use super::Prog;
use super::clock::{file_time, split_micros};
use super::modes::Mode;
use super::{Forms, getopt, long, misuse, unserved, usage};
use crate::machine::files::list_all;
use crate::machine::pattern::{MatchOptions, Pattern};
use crate::machine::{EntryKind, Flow};

const USAGE: i32 = 1;

// ---------------------------------------------------------------------------
// stat
// ---------------------------------------------------------------------------

pub(super) const STAT: Forms = Forms {
    flags: "L",
    valued: "c",
    long: &[
        long("format", 'c', true),
        long("printf", '\u{1}', true),
        long("dereference", 'L', false),
        unserved("file-system"),
        unserved("terse"),
        unserved("cached"),
    ],
    unserved: "ft",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn stat(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &STAT) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &STAT, error).await,
    };
    let mut format: Option<String> = None;
    for (letter, value) in options {
        match letter {
            'c' => format = Some(format!("{value}\n")),
            '\u{1}' => format = Some(unescape(&value)),
            _ => {}
        }
    }
    if operands.is_empty() {
        return usage(prog, "missing operand", USAGE).await;
    }
    if let Some(spelled) = &format
        && let Some(unserved) = unserved_sequence(spelled)
    {
        prog.err(&format!(
            "the format sequence %{unserved} is not supported: the host's stat carries no times or owners"
        ))
        .await?;
        return Ok(USAGE);
    }
    let mut status = 0;
    for operand in operands {
        let Some(entry) = prog.stat_entry(&operand).await? else {
            prog.err(&format!(
                "cannot statx '{operand}': No such file or directory"
            ))
            .await?;
            status = 1;
            continue;
        };
        let (mode, size) = (entry.mode, entry.size);
        let kind_name = match mode.kind {
            EntryKind::Directory => "directory",
            EntryKind::File if size == 0 => "regular empty file",
            EntryKind::File => "regular file",
        };
        let text = match &format {
            Some(spelled) => {
                let facts = Facts {
                    name: &operand,
                    size,
                    kind: kind_name,
                    mode,
                    modified: entry.modified,
                };
                render_stat(spelled, &facts)
            }
            None => format!("  File: {operand}\n  Size: {size:<10}\t{kind_name}\n"),
        };
        prog.out(text.as_bytes()).await?;
    }
    Ok(status)
}

/// The first sequence of a format that names a column the host's `Stat` does not carry.
fn unserved_sequence(format: &str) -> Option<char> {
    let mut chars = format.chars();
    while let Some(ch) = chars.next() {
        if ch == '%' {
            match chars.next() {
                Some('n' | 'N' | 's' | 'F' | 'A' | 'a' | 'y' | 'Y' | '%') | None => {}
                Some(other) => return Some(other),
            }
        }
    }
    None
}

/// What `stat` prints of one file.
struct Facts<'a> {
    name: &'a str,
    size: u64,
    kind: &'a str,
    mode: Mode,
    modified: Option<i64>,
}

fn render_stat(format: &str, facts: &Facts<'_>) -> String {
    let Facts {
        name,
        size,
        kind,
        mode,
        modified,
    } = facts;
    let mut out = String::new();
    let mut chars = format.chars();
    while let Some(ch) = chars.next() {
        if ch != '%' {
            out.push(ch);
            continue;
        }
        match chars.next() {
            Some('n') => out.push_str(name),
            Some('N') => out.push_str(&shell_escaped(name)),
            Some('s') => out.push_str(&size.to_string()),
            Some('F') => out.push_str(kind),
            Some('A') => out.push_str(&mode.letters()),
            // A time the host does not keep prints as GNU prints a birth time it does not know.
            Some('y') => out.push_str(&modified.map_or_else(|| "-".to_owned(), file_time)),
            Some('Y') => out.push_str(
                &modified
                    .map_or(0, |micros| split_micros(micros).0)
                    .to_string(),
            ),
            Some('a') => out.push_str(&format!("{:o}", mode.octal())),
            Some('%') => out.push('%'),
            Some(other) => {
                out.push('%');
                out.push(other);
            }
            None => out.push('%'),
        }
    }
    out
}

/// A `--printf` format's backslash escapes.
fn unescape(text: &str) -> String {
    let mut out = String::new();
    let mut chars = text.chars();
    while let Some(ch) = chars.next() {
        if ch != '\\' {
            out.push(ch);
            continue;
        }
        match chars.next() {
            Some('n') => out.push('\n'),
            Some('t') => out.push('\t'),
            Some('\\') => out.push('\\'),
            Some(other) => {
                out.push('\\');
                out.push(other);
            }
            None => out.push('\\'),
        }
    }
    out
}

// ---------------------------------------------------------------------------
// file
// ---------------------------------------------------------------------------

const MIME_TYPE: char = '\u{1}';

pub(super) const FILE: Forms = Forms {
    flags: "b",
    valued: "",
    long: &[
        long("brief", 'b', false),
        long("mime-type", MIME_TYPE, false),
        unserved("mime"),
        unserved("mime-encoding"),
        unserved("files-from"),
        unserved("separator"),
    ],
    unserved: "ifFzZLhkr0NnpsCcmeEdlPS",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

pub async fn file(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &FILE) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &FILE, error).await,
    };
    let brief = options.iter().any(|(letter, _)| *letter == 'b');
    let mime = options.iter().any(|(letter, _)| *letter == MIME_TYPE);
    if operands.is_empty() {
        prog.sh
            .error_text("Usage: file [-bchikLlNnprsSvzZ0] [--apple] [--extension] [--mime-encoding]\n            [--mime-type] [-e <testname>] [-F <separator>]  [-f <namefile>]\n            [-m <magicfiles>] [-P <parameter=value>] [--exclude-quiet]\n            <file> ...\n       file -C [-m <magicfiles>]\n       file [--help]\n")
            .await?;
        return Ok(USAGE);
    }
    let width = operands
        .iter()
        .map(|o| o.chars().count())
        .max()
        .unwrap_or(0);
    for operand in &operands {
        let described = match prog.stat(operand).await? {
            None => format!("cannot open `{operand}' (No such file or directory)"),
            Some((EntryKind::Directory, _, _)) => {
                if mime { "inode/directory" } else { "directory" }.to_owned()
            }
            Some(_) => match prog.file(operand).await? {
                Ok(bytes) => describe_bytes(&bytes, mime),
                Err(error) => format!("cannot open `{operand}' ({})", error.message()),
            },
        };
        let line = if brief {
            format!("{described}\n")
        } else {
            let pad = width.saturating_sub(operand.chars().count());
            format!("{operand}:{} {described}\n", " ".repeat(pad))
        };
        prog.out(line.as_bytes()).await?;
    }
    Ok(0)
}

/// What a file's bytes are, as `file` names them.
fn describe_bytes(bytes: &[u8], mime: bool) -> String {
    if bytes.is_empty() {
        return if mime { "inode/x-empty" } else { "empty" }.to_owned();
    }
    let text = std::str::from_utf8(bytes).ok().filter(|text| {
        !text
            .chars()
            .any(|c| c.is_control() && !matches!(c, '\n' | '\r' | '\t' | '\u{c}' | '\u{1b}'))
    });
    let Some(text) = text else {
        return if mime {
            "application/octet-stream"
        } else {
            "data"
        }
        .to_owned();
    };
    if mime {
        return "text/plain".to_owned();
    }
    let mut name = if text.is_ascii() {
        "ASCII text".to_owned()
    } else {
        "Unicode text, UTF-8 text".to_owned()
    };
    if text.contains("\r\n") {
        name.push_str(", with CRLF line terminators");
    } else if !text.contains('\n') {
        name.push_str(", with no line terminators");
    }
    name
}

// ---------------------------------------------------------------------------
// tree
// ---------------------------------------------------------------------------

const NO_REPORT: char = '\u{1}';

pub(super) const TREE: Forms = Forms {
    flags: "ad",
    valued: "LIP",
    long: &[
        long("noreport", NO_REPORT, false),
        unserved("dirsfirst"),
        unserved("filelimit"),
        unserved("du"),
    ],
    unserved: "lfxRiqNQpugshDFvtcUrSnCAXJHTo",
    numbers: false,
    stops: false,
    attached: "",
    status: USAGE,
};

/// One directory being drawn: its entries, the next to draw, and the prefix of its lines.
struct Level {
    entries: Vec<(String, EntryKind)>,
    next: usize,
    path: String,
    prefix: String,
}

pub async fn tree(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, mut operands) = match getopt(args, &TREE) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &TREE, error).await,
    };
    let mut all = false;
    let mut dirs_only = false;
    let mut report = true;
    let mut depth: Option<usize> = None;
    let mut ignore: Vec<Pattern> = Vec::new();
    let mut keep: Vec<Pattern> = Vec::new();
    for (letter, value) in options {
        match letter {
            'a' => all = true,
            'd' => dirs_only = true,
            NO_REPORT => report = false,
            'L' => match value.parse::<usize>() {
                Ok(level) if level > 0 => depth = Some(level),
                _ => {
                    prog.err("Invalid level, must be greater than 0.").await?;
                    return Ok(USAGE);
                }
            },
            'I' => ignore.extend(alternatives(&value)),
            _ => keep.extend(alternatives(&value)),
        }
    }
    if operands.is_empty() {
        operands.push(".".to_owned());
    }
    let mut directories = 0u64;
    let mut files = 0u64;
    let mut errors = false;
    for root in operands {
        prog.out(root.as_bytes()).await?;
        // As tree's own source: a missing root is an error, and a file root counts as a file.
        match prog.stat(&root).await? {
            Some((EntryKind::Directory, _, _)) => {}
            found => {
                prog.out(b"  [error opening dir]\n").await?;
                if found.is_some() {
                    files = files.saturating_add(1);
                } else {
                    errors = true;
                }
                continue;
            }
        }
        prog.out(b"\n").await?;
        let mut stack = vec![Level {
            entries: listing(prog, &root, all, dirs_only, &ignore, &keep).await?,
            next: 0,
            path: root.clone(),
            prefix: String::new(),
        }];
        while let Some(level) = stack.last_mut() {
            let Some((name, kind)) = level.entries.get(level.next).cloned() else {
                stack.pop();
                continue;
            };
            level.next = level.next.saturating_add(1);
            let last = level.next == level.entries.len();
            let line = format!(
                "{}{}{}\n",
                level.prefix,
                if last { "└── " } else { "├── " },
                name
            );
            let path = format!("{}/{}", level.path.trim_end_matches('/'), name);
            let prefix = format!("{}{}", level.prefix, if last { "    " } else { "│   " });
            prog.out(line.as_bytes()).await?;
            if kind == EntryKind::File {
                files = files.saturating_add(1);
                continue;
            }
            directories = directories.saturating_add(1);
            if depth.is_some_and(|max| stack.len() >= max) {
                continue;
            }
            let entries = listing(prog, &path, all, dirs_only, &ignore, &keep).await?;
            stack.push(Level {
                entries,
                next: 0,
                path,
                prefix,
            });
        }
    }
    if report {
        let noun = |count: u64, one: &str, many: &str| {
            format!("{count} {}", if count == 1 { one } else { many })
        };
        let mut text = format!("\n{}", noun(directories, "directory", "directories"));
        if !dirs_only {
            text.push_str(&format!(", {}", noun(files, "file", "files")));
        }
        text.push('\n');
        prog.out(text.as_bytes()).await?;
    }
    Ok(if errors { 2 } else { 0 })
}

/// The entries of a directory `tree` draws, in name order.
async fn listing(
    prog: &mut Prog<'_>,
    path: &str,
    all: bool,
    dirs_only: bool,
    ignore: &[Pattern],
    keep: &[Pattern],
) -> Result<Vec<(String, EntryKind)>, Flow> {
    let absolute = prog.abs(path);
    let entries = list_all(prog.sh, &absolute).await?.unwrap_or_default();
    let matches = |patterns: &[Pattern], name: &str| {
        patterns
            .iter()
            .any(|p| p.matches(name, MatchOptions::default()))
    };
    let mut kept: Vec<(String, EntryKind)> = entries
        .into_iter()
        .filter(|entry| all || !entry.name.starts_with('.'))
        .filter(|entry| !dirs_only || entry.kind == EntryKind::Directory)
        .filter(|entry| !matches(ignore, &entry.name))
        .filter(|entry| {
            keep.is_empty() || entry.kind == EntryKind::Directory || matches(keep, &entry.name)
        })
        .map(|entry| (entry.name, entry.kind))
        .collect();
    kept.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(kept)
}

/// The globs of a `-I` or `-P` pattern, `|` between them.
fn alternatives(pattern: &str) -> Vec<Pattern> {
    pattern
        .split('|')
        .map(|glob| {
            let chars: Vec<(char, bool)> = glob.chars().map(|c| (c, false)).collect();
            Pattern::compile(&chars, false)
        })
        .collect()
}

/// `name` as coreutils' shell-escape quoting prints it: as it stands when no shell would read it
/// otherwise, in double quotes when it holds only a `'`, else in single quotes, and each control
/// character as a `$'\ooo'` piece.
fn shell_escaped(name: &str) -> String {
    let safe = |(at, c): (usize, char)| {
        c.is_alphanumeric()
            || (!c.is_ascii() && !c.is_control())
            || "%+,-./:@_".contains(c)
            || (at > 0 && (c == '~' || c == '#'))
    };
    if !name.is_empty() && name.char_indices().all(safe) {
        return name.to_owned();
    }
    if name.contains('\'')
        && !name
            .chars()
            .any(|c| c.is_control() || "$`\"\\!".contains(c))
    {
        return format!("\"{name}\"");
    }
    let mut out = String::new();
    let mut plain = String::new();
    let flush = |plain: &mut String, out: &mut String| {
        if !plain.is_empty() {
            out.push_str(&format!("'{}'", plain.replace('\'', "'\\''")));
            plain.clear();
        }
    };
    for c in name.chars() {
        if c.is_control() {
            flush(&mut plain, &mut out);
            let escaped = match c {
                '\n' => "\\n".to_owned(),
                '\t' => "\\t".to_owned(),
                other => format!("\\{:03o}", u32::from(other)),
            };
            out.push_str(&format!("$'{escaped}'"));
        } else {
            plain.push(c);
        }
    }
    flush(&mut plain, &mut out);
    if out.is_empty() { "''".to_owned() } else { out }
}
