//! GNU `grep`: basic, extended or fixed patterns over files, standard input
//! or, with `-r`, directory trees walked through the machine's requests.

use super::{
    ArgKind, CommandSpec, LongAction, Misuse, OptKey, Parsed, Prog, ResolvedLong, describe, long,
    long_only, optional_long, resolve, unserved,
};
use crate::machine::files::list_all;
use crate::machine::regex::{Regex, Spent, bre_to_ere};
use crate::machine::{EntryKind, Flow, HostError};

#[derive(Default)]
struct Options {
    extended: bool,
    fixed: bool,
    ignore_case: bool,
    invert: bool,
    count: bool,
    files_with: bool,
    files_without: bool,
    number: bool,
    only: bool,
    recursive: bool,
    word: bool,
    line: bool,
    quiet: bool,
    silent: bool,
    with_name: Option<bool>,
    max: Option<u64>,
    after: usize,
    before: usize,
    byte_offset: bool,
    null: bool,
}

/// Characters an extended expression treats specially.
const ERE_SPECIAL: &str = "\\.[]()*+?{}|^$";

/// What this grep answers to `--files-from`, which GNU's has not: the forms a host serves.
const FILES_FROM_UNSERVED: &str = "--files-from is read only by the forms the index serves \
    (-E -F -G -n -l -L -c -h -H -s -q -e -i -v -w -x -m -A -B -C -NUM --include --exclude); \
    write it as --files-from=FILE, and give other forms their files as operands";

fn escape_fixed(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        if ERE_SPECIAL.contains(ch) {
            out.push('\\');
        }
        out.push(ch);
    }
    out
}

/// How GNU's grep is called, printed before the `Try` line of a misuse.
const SYNOPSIS: &str = "Usage: grep [OPTION]... PATTERNS [FILE]...\n";

/// `-I`, `-a`, `-U`, `--color` and `--line-buffered` are taken and change nothing here.
/// `--files-from`, which GNU's grep has not, is answered in words when handed back to the library.
pub(super) const GREP: CommandSpec = CommandSpec {
    flags: "0123456789EFGiyvclLnorRwxqshHbIaUZ",
    valued: "efmABC",
    long: &[
        long("basic-regexp", 'G', false),
        long("extended-regexp", 'E', false),
        long("fixed-regexp", 'F', false),
        long("fixed-strings", 'F', false),
        unserved("perl-regexp"),
        long("after-context", 'A', true),
        long("before-context", 'B', true),
        unserved("binary-files"),
        long("byte-offset", 'b', false),
        long("context", 'C', true),
        optional_long("color", "color"),
        optional_long("colour", "color"),
        long("count", 'c', false),
        unserved("devices"),
        unserved("directories"),
        long("dereference-recursive", 'R', false),
        unserved("exclude"),
        unserved("exclude-from"),
        unserved("exclude-dir"),
        long("file", 'f', true),
        long("files-with-matches", 'l', false),
        long("files-without-match", 'L', false),
        unserved("group-separator"),
        unserved("include"),
        long("ignore-case", 'i', false),
        unserved("no-ignore-case"),
        unserved("initial-tab"),
        unserved("label"),
        long_only("line-buffered", "line-buffered", false),
        long("line-number", 'n', false),
        long("line-regexp", 'x', false),
        long("max-count", 'm', true),
        long("no-filename", 'h', false),
        unserved("no-group-separator"),
        long("no-messages", 's', false),
        long("null", 'Z', false),
        unserved("null-data"),
        long("only-matching", 'o', false),
        long("quiet", 'q', false),
        long("recursive", 'r', false),
        long("regexp", 'e', true),
        long("invert-match", 'v', false),
        long("silent", 'q', false),
        long("text", 'a', false),
        long("binary", 'U', false),
        long("with-filename", 'H', false),
        long("word-regexp", 'w', false),
        optional_long("files-from", "files-from"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 2,
};

pub async fn grep(prog: &mut Prog<'_>, parsed: Result<Parsed, Misuse>) -> Result<i32, Flow> {
    let mut options = Options::default();
    let mut patterns: Vec<String> = Vec::new();
    let mut pattern_given = false;
    let parsed = match parsed {
        Ok(parsed) => parsed,
        Err(error) => return grep_misuse(prog, error).await,
    };
    let mut operands = parsed.operands;
    // Adjacent digits are one context count, as GNU's `-NUM`.
    let mut context: Option<String> = None;
    for (key, value) in parsed.options {
        if let OptKey::Short(flag) = key
            && flag.is_ascii_digit()
        {
            let mut digits = context.take().unwrap_or_default();
            digits.push(flag);
            let n: usize = digits.parse().unwrap_or(usize::MAX);
            (options.after, options.before) = (n, n);
            context = Some(digits);
            continue;
        }
        context = None;
        let value = value.unwrap_or_default();
        match key {
            OptKey::Short('E') => options.extended = true,
            OptKey::Short('F') => options.fixed = true,
            OptKey::Short('G') => options.extended = false,
            OptKey::Short('i' | 'y') => options.ignore_case = true,
            OptKey::Short('v') => options.invert = true,
            OptKey::Short('c') => options.count = true,
            OptKey::Short('l') => options.files_with = true,
            OptKey::Short('L') => options.files_without = true,
            OptKey::Short('n') => options.number = true,
            OptKey::Short('o') => options.only = true,
            OptKey::Short('r' | 'R') => options.recursive = true,
            OptKey::Short('w') => options.word = true,
            OptKey::Short('x') => options.line = true,
            OptKey::Short('q') => options.quiet = true,
            OptKey::Short('s') => options.silent = true,
            OptKey::Short('h') => options.with_name = Some(false),
            OptKey::Short('H') => options.with_name = Some(true),
            OptKey::Short('b') => options.byte_offset = true,
            OptKey::Short('Z') => options.null = true,
            OptKey::Short('e') => {
                patterns.extend(value.split('\n').map(str::to_owned));
                pattern_given = true;
            }
            OptKey::Short('f') => match prog.file(&value).await? {
                Ok(bytes) => {
                    let text = String::from_utf8_lossy(&bytes).into_owned();
                    patterns.extend(text.lines().map(str::to_owned));
                    pattern_given = true;
                }
                Err(error) => {
                    prog.err(&format!("{}: {}", value, describe(error))).await?;
                    return Ok(2);
                }
            },
            OptKey::Short('m') => options.max = value.parse().ok(),
            OptKey::Short(flag @ ('A' | 'B' | 'C')) => {
                let n: usize = value.parse().unwrap_or(0);
                if flag != 'B' {
                    options.after = n;
                }
                if flag != 'A' {
                    options.before = n;
                }
            }
            // Only a host's indexed grep reads a list of paths; this one says which forms do.
            OptKey::Long("files-from") => {
                prog.err(FILES_FROM_UNSERVED).await?;
                return Ok(2);
            }
            _ => {}
        }
    }
    if !pattern_given {
        if operands.is_empty() {
            let hint = format!("{SYNOPSIS}Try 'grep --help' for more information.\n");
            prog.sh.error_text(&hint).await?;
            return Ok(2);
        }
        let first = operands.remove(0);
        patterns.extend(first.split('\n').map(str::to_owned));
    }
    let source = patterns
        .iter()
        .map(|p| {
            let body = if options.fixed {
                escape_fixed(p)
            } else if options.extended {
                p.clone()
            } else {
                bre_to_ere(p)
            };
            if options.line {
                format!("^({body})$")
            } else {
                format!("({body})")
            }
        })
        .collect::<Vec<_>>()
        .join("|");
    let regex = match Regex::new(&source, options.ignore_case) {
        Ok(regex) => regex,
        Err(message) => {
            let shown = message.get(..1).map(str::to_uppercase).unwrap_or_default()
                + message.get(1..).unwrap_or_default();
            prog.err(&shown).await?;
            return Ok(2);
        }
    };
    let explicit = !operands.is_empty();
    if operands.is_empty() {
        operands.push(if options.recursive {
            ".".to_owned()
        } else {
            "-".to_owned()
        });
    }
    // Every file to search, with the name it is shown by.
    let mut targets: Vec<(String, String)> = Vec::new();
    let mut status_error = false;
    for operand in &operands {
        if operand == "-" {
            targets.push(("-".to_owned(), "(standard input)".to_owned()));
            continue;
        }
        match prog.stat(operand).await? {
            Some((EntryKind::Directory, _, _)) => {
                if !options.recursive {
                    if !options.silent {
                        prog.err(&format!("{operand}: Is a directory")).await?;
                    }
                    status_error = true;
                    continue;
                }
                let shown_root = if !explicit && operand == "." {
                    String::new()
                } else {
                    operand.clone()
                };
                walk(prog, operand, &shown_root, &mut targets).await?;
            }
            Some(_) => targets.push((operand.clone(), operand.clone())),
            None => {
                if !options.silent {
                    prog.err(&format!("{operand}: No such file or directory"))
                        .await?;
                }
                status_error = true;
            }
        }
    }
    let show_name = options
        .with_name
        .unwrap_or(operands.len() > 1 || options.recursive);
    let mut any = false;
    let mut context_printed = false;
    for (path, shown) in targets {
        // GNU's `-l` and `-L` read a pipe to its end under `-m`.
        let settles = options.max.is_some() && !options.files_with && !options.files_without;
        let read = if path == "-" && (options.quiet || settles) {
            read_to_answer(prog, &regex, &options).await?
        } else {
            prog.file(&path).await?
        };
        let bytes = match read {
            Ok(bytes) => bytes,
            Err(error) => {
                if !options.silent {
                    prog.err(&format!("{}: {}", shown, describe(error))).await?;
                }
                status_error = true;
                continue;
            }
        };
        if bytes.contains(&0)
            && !options.count
            && !options.files_with
            && !options.files_without
            && !options.quiet
        {
            let matched = search(&regex, &options, &bytes, &shown, false).selected > 0;
            if matched {
                prog.out(format!("Binary file {shown} matches\n").as_bytes())
                    .await?;
                any = true;
            }
            continue;
        }
        let result = search(
            &regex,
            &options,
            &bytes,
            if show_name { &shown } else { "" },
            show_name,
        );
        if result.spent {
            prog.err(&format!(
                "{shown}: the pattern is too complex to match a line"
            ))
            .await?;
            status_error = true;
            continue;
        }
        if result.selected > 0 {
            any = true;
        }
        if options.quiet {
            if any {
                return Ok(0);
            }
            continue;
        }
        let after_name = if options.null { '\0' } else { ':' };
        let listed = if options.null { '\0' } else { '\n' };
        if options.files_with {
            if result.selected > 0 {
                prog.out(format!("{shown}{listed}").as_bytes()).await?;
            }
            continue;
        }
        if options.files_without {
            if result.selected == 0 {
                prog.out(format!("{shown}{listed}").as_bytes()).await?;
            }
            continue;
        }
        if options.count {
            let line = if show_name {
                format!("{}{}{}\n", shown, after_name, result.selected)
            } else {
                format!("{}\n", result.selected)
            };
            prog.out(line.as_bytes()).await?;
            continue;
        }
        // Under context, a separator also stands between the groups of two files.
        if context_printed && !result.output.is_empty() {
            prog.out(b"--\n").await?;
        }
        context_printed |= (options.after > 0 || options.before > 0) && !result.output.is_empty();
        prog.out(&result.output).await?;
    }
    if options.files_without {
        // `-L` succeeds when it names a file, in grep 3.5 and later.
    }
    if status_error && !(options.quiet && any) {
        return Ok(2);
    }
    Ok(if any { 0 } else { 1 })
}

/// Walk a directory tree, adding every file below it, in directory order.
async fn walk(
    prog: &mut Prog<'_>,
    root: &str,
    shown_root: &str,
    targets: &mut Vec<(String, String)>,
) -> Result<(), Flow> {
    let mut stack = vec![(root.to_owned(), shown_root.to_owned())];
    while let Some((dir, shown)) = stack.pop() {
        let absolute = prog.abs(&dir);
        let entries = match list_all(prog.sh, &absolute).await? {
            Ok(entries) => entries,
            Err(_) => continue,
        };
        let mut subdirs = Vec::new();
        for entry in entries {
            let path = format!("{}/{}", dir.trim_end_matches('/'), entry.name);
            let display = if shown.is_empty() {
                entry.name.clone()
            } else {
                format!("{}/{}", shown.trim_end_matches('/'), entry.name)
            };
            match entry.kind {
                EntryKind::Directory => subdirs.push((path, display)),
                EntryKind::File => targets.push((path, display)),
            }
        }
        for subdir in subdirs.into_iter().rev() {
            stack.push(subdir);
        }
    }
    Ok(())
}

/// Standard input up to the line that settles `-q` or `-m`, judged a chunk at a time, so a
/// writer with more to write ends as with SIGPIPE; `search` then reads only what is returned.
async fn read_to_answer(
    prog: &mut Prog<'_>,
    regex: &Regex,
    options: &Options,
) -> Result<Result<Vec<u8>, HostError>, Flow> {
    let goal = match (options.quiet, options.max) {
        (true, Some(max)) => max.min(1),
        (true, None) => 1,
        (false, max) => max.unwrap_or(u64::MAX),
    };
    // Trailing context prints after the last selected line only where lines are printed.
    let lines_out = !(options.quiet
        || options.count
        || options.files_with
        || options.files_without
        || options.only);
    let tail = if lines_out { options.after } else { 0 };
    let mut bytes = Vec::new();
    if goal == 0 {
        return Ok(Ok(bytes));
    }
    let mut judged = 0usize;
    let mut selected = 0u64;
    // The lines of trailing context still wanted once the goal is reached.
    let mut trailing: Option<usize> = None;
    loop {
        let chunk = match prog.stdin_chunk().await? {
            Ok(Some(chunk)) => chunk,
            Ok(None) => break,
            Err(error) => return Ok(Err(error)),
        };
        prog.sh
            .hub
            .borrow()
            .fits(bytes.len().saturating_add(chunk.len()))?;
        let mut from = bytes.len();
        bytes.extend_from_slice(&chunk);
        while let Some(at) = bytes
            .get(from..)
            .and_then(|r| r.iter().position(|b| *b == b'\n'))
        {
            let end = from.saturating_add(at);
            let line = bytes.get(judged..end).unwrap_or_default();
            (judged, from) = (end.saturating_add(1), end.saturating_add(1));
            if let Some(left) = trailing.as_mut() {
                *left = left.saturating_sub(1);
            } else {
                let text = String::from_utf8_lossy(line);
                let chars: Vec<char> = text.chars().collect();
                let Ok(matches) = line_matches(regex, options, &chars) else {
                    return Ok(Ok(bytes));
                };
                if !matches.is_empty() != options.invert {
                    selected = selected.saturating_add(1);
                }
                if selected >= goal {
                    trailing = Some(tail);
                }
            }
            if trailing == Some(0) {
                return Ok(Ok(bytes));
            }
        }
    }
    Ok(Ok(bytes))
}

struct Searched {
    selected: u64,
    output: Vec<u8>,
    /// A line the pattern could not be matched against within its budget.
    spent: bool,
}

/// The matches of a line: each a character range, honouring `-w`.
fn line_matches(
    regex: &Regex,
    options: &Options,
    chars: &[char],
) -> Result<Vec<(usize, usize)>, Spent> {
    let mut found = Vec::new();
    let mut from = 0usize;
    while from <= chars.len() {
        let Some(captures) = regex.find_at(chars, from)? else {
            break;
        };
        let Some(Some((start, end))) = captures.first().copied() else {
            break;
        };
        let accept = if options.word {
            let before = start
                .checked_sub(1)
                .and_then(|i| chars.get(i))
                .is_some_and(|c| is_word(*c));
            let after = chars.get(end).is_some_and(|c| is_word(*c));
            !before && !after && end > start
        } else {
            true
        };
        if accept {
            found.push((start, end));
        }
        from = if end > start {
            if accept { end } else { start.saturating_add(1) }
        } else {
            start.saturating_add(1)
        };
    }
    Ok(found)
}

fn is_word(ch: char) -> bool {
    ch.is_alphanumeric() || ch == '_'
}

fn search(regex: &Regex, options: &Options, bytes: &[u8], name: &str, show_name: bool) -> Searched {
    let text = String::from_utf8_lossy(bytes);
    let mut lines: Vec<&str> = text.split('\n').collect();
    if lines.last().is_some_and(|l| l.is_empty()) {
        lines.pop();
    }
    let mut out = Vec::new();
    let mut selected = 0u64;
    let mut spent = false;
    let mut last_printed: Option<usize> = None;
    let mut after_left = 0usize;
    let context = options.after > 0 || options.before > 0;
    // Where each line starts in the bytes, built only for `-b`.
    let starts: Vec<usize> = if options.byte_offset {
        std::iter::once(0)
            .chain(
                bytes
                    .iter()
                    .enumerate()
                    .filter(|(_, byte)| **byte == b'\n')
                    .map(|(at, _)| at.saturating_add(1)),
            )
            .collect()
    } else {
        Vec::new()
    };
    let prefix = |number: usize, separator: char, within: usize| -> String {
        let mut p = String::new();
        if show_name {
            p.push_str(name);
            p.push(if options.null { '\0' } else { separator });
        }
        if options.number {
            p.push_str(&number.to_string());
            p.push(separator);
        }
        if options.byte_offset {
            let start = starts.get(number.saturating_sub(1)).copied().unwrap_or(0);
            p.push_str(&start.saturating_add(within).to_string());
            p.push(separator);
        }
        p
    };
    for (index, line) in lines.iter().enumerate() {
        if options.max.is_some_and(|max| selected >= max) {
            if after_left > 0 && !options.only {
                // Trailing context still prints after the last match.
            } else {
                break;
            }
        }
        let chars: Vec<char> = line.chars().collect();
        let Ok(matches) = line_matches(regex, options, &chars) else {
            spent = true;
            break;
        };
        let is_match = !matches.is_empty() != options.invert;
        if is_match && !options.max.is_some_and(|max| selected >= max) {
            selected = selected.saturating_add(1);
            if options.count || options.files_with || options.files_without || options.quiet {
                continue;
            }
            if context {
                let start = index.saturating_sub(options.before);
                let from = match last_printed {
                    Some(last) if last.saturating_add(1) >= start => last.saturating_add(1),
                    Some(_) => {
                        out.extend_from_slice(b"--\n");
                        start
                    }
                    None => start,
                };
                // Under `-o` context lines are passed over, and only the separator shows.
                for (n, before_line) in lines.iter().enumerate().take(index).skip(from) {
                    if options.only {
                        continue;
                    }
                    out.extend_from_slice(
                        format!("{}{}\n", prefix(n.saturating_add(1), '-', 0), before_line)
                            .as_bytes(),
                    );
                }
            }
            if options.only {
                if !options.invert {
                    for (start, end) in matches {
                        if end > start {
                            let piece: String =
                                chars.get(start..end).unwrap_or_default().iter().collect();
                            let within: usize = chars
                                .get(..start)
                                .unwrap_or_default()
                                .iter()
                                .map(|ch| ch.len_utf8())
                                .sum();
                            out.extend_from_slice(
                                format!(
                                    "{}{}\n",
                                    prefix(index.saturating_add(1), ':', within),
                                    piece
                                )
                                .as_bytes(),
                            );
                        }
                    }
                }
            } else {
                out.extend_from_slice(
                    format!("{}{}\n", prefix(index.saturating_add(1), ':', 0), line).as_bytes(),
                );
            }
            last_printed = Some(index);
            after_left = options.after;
        } else if after_left > 0 && context {
            if !options.only {
                out.extend_from_slice(
                    format!("{}{}\n", prefix(index.saturating_add(1), '-', 0), line).as_bytes(),
                );
            }
            last_printed = Some(index);
            after_left = after_left.saturating_sub(1);
        } else if options.max.is_some_and(|max| selected >= max) {
            break;
        }
    }
    Searched {
        selected,
        output: out,
        spent,
    }
}

/// Print a misuse as GNU's grep prints it: its line, its synopsis and the `Try` line, status 2.
async fn grep_misuse(prog: &mut Prog<'_>, error: Misuse) -> Result<i32, Flow> {
    prog.err(&error.text()).await?;
    if !matches!(error, Misuse::Unserved(_)) {
        let hint = format!("{SYNOPSIS}Try 'grep --help' for more information.\n");
        prog.sh.error_text(&hint).await?;
    }
    Ok(GREP.status)
}

/// Every long option name declared by `GREP`.
pub fn grep_long_names() -> Vec<&'static str> {
    GREP.long.iter().map(|entry| entry.name).collect()
}

/// Result of parsing `grep` words for an indexed host, sharing `GREP`'s option table.
#[derive(Debug, PartialEq, Eq)]
pub enum GrepHostParse {
    /// Hand back to the shell library (non-recursive, misuse, `--help`/`--version`, or unserved option).
    HandBack,
    /// `--files-from` given more than once.
    FilesFromTwice,
    /// Recursive invocation with a library-only option or `-` beside directories.
    Walk { what: String, operands: Vec<String> },
    /// Parsed recursive or `--files-from` invocation ready for index-vs-scan planning.
    Parsed {
        patterns: Vec<String>,
        dialect: &'static str,
        options: Vec<&'static str>,
        with_name: Option<bool>,
        includes: Vec<String>,
        excludes: Vec<String>,
        operands: Vec<String>,
        files_from: Option<String>,
        counts: Vec<(char, String)>,
    },
}

fn grep_flag_setting(letter: char) -> Option<&'static str> {
    Some(match letter {
        'E' => "extended",
        'F' => "fixed",
        'G' => "basic",
        'i' | 'y' => "ignore_case",
        'n' => "number",
        'l' => "files_with",
        'L' => "files_without",
        'c' => "count",
        'r' | 'R' => "recursive",
        'h' => "no_name",
        'H' => "with_name",
        's' => "silent",
        'q' => "quiet",
        'w' => "word",
        'v' => "invert",
        'x' => "line",
        _ => return None,
    })
}

fn apply_grep_flag(
    letter: char,
    dialect: &mut &'static str,
    with_name: &mut Option<bool>,
    options: &mut Vec<&'static str>,
    walked: &mut Option<char>,
) -> bool {
    if matches!(letter, 'o' | 'b' | 'Z' | 'a' | 'I' | 'U') {
        *walked = walked.or(Some(letter));
        return true;
    }
    let Some(setting) = grep_flag_setting(letter) else {
        return false;
    };
    match setting {
        "extended" => *dialect = "extended",
        "fixed" => *dialect = "fixed",
        "basic" => *dialect = "basic",
        "no_name" => *with_name = Some(false),
        "with_name" => *with_name = Some(true),
        other => {
            if !options.contains(&other) {
                options.push(other);
            }
        }
    }
    true
}

/// Parse `args` as `grep` using `GREP`'s own long-option table and prefix resolver,
/// additionally handling host-only `--include=GLOB`, `--exclude=GLOB`, and `--files-from=FILE`.
pub fn parse_grep_host(args: &[String]) -> GrepHostParse {
    let mut options: Vec<&'static str> = Vec::new();
    let mut dialect: &'static str = "basic";
    let mut with_name: Option<bool> = None;
    let mut patterns: Vec<String> = Vec::new();
    let mut includes: Vec<String> = Vec::new();
    let mut excludes: Vec<String> = Vec::new();
    let mut operands: Vec<String> = Vec::new();
    let mut files_from: Option<String> = None;
    let mut counts: Vec<(char, String)> = Vec::new();
    let mut digits: Option<String> = None;
    let mut walked: Option<char> = None;
    let mut done = false;
    let mut rest = args.iter();

    while let Some(word) = rest.next() {
        if done || !word.starts_with('-') || word == "-" {
            operands.push(word.clone());
            continue;
        }
        if word == "--" {
            done = true;
            continue;
        }
        if let Some(text) = word.strip_prefix("--") {
            let (name, inline) = match text.split_once('=') {
                Some((n, v)) => (n, Some(v.to_owned())),
                None => (text, None),
            };
            let Ok(resolved) = resolve(word, name, GREP.long) else {
                return GrepHostParse::HandBack;
            };
            digits = None;
            let ResolvedLong::Declared(option) = resolved else {
                return GrepHostParse::HandBack;
            };
            if option.name == "files-from" {
                let Some(value) = inline else {
                    return GrepHostParse::HandBack;
                };
                if files_from.is_some() {
                    return GrepHostParse::FilesFromTwice;
                }
                files_from = Some(value);
                continue;
            }
            if option.name == "include" {
                let Some(value) = inline else {
                    return GrepHostParse::HandBack;
                };
                if !excludes.is_empty() {
                    return GrepHostParse::HandBack;
                }
                includes.push(value);
                continue;
            }
            if option.name == "exclude" {
                let Some(value) = inline else {
                    return GrepHostParse::HandBack;
                };
                excludes.push(value);
                continue;
            }
            let LongAction::Served { key, arg: kind } = option.action else {
                return GrepHostParse::HandBack;
            };
            match key {
                OptKey::Long("color") => continue,
                OptKey::Long("line-buffered") => {
                    if inline.is_some() {
                        return GrepHostParse::HandBack;
                    }
                    continue;
                }
                OptKey::Long(_) => return GrepHostParse::HandBack,
                OptKey::Short(letter) => {
                    if kind != ArgKind::None {
                        let value = match inline {
                            Some(v) => v,
                            None => match rest.next() {
                                Some(v) => v.clone(),
                                None => return GrepHostParse::HandBack,
                            },
                        };
                        match letter {
                            'e' => patterns.extend(value.split('\n').map(str::to_owned)),
                            'f' => {
                                walked = walked.or(Some('f'));
                                patterns.push(value);
                            }
                            'm' | 'A' | 'B' | 'C' => counts.push((letter, value)),
                            _ => return GrepHostParse::HandBack,
                        }
                    } else {
                        if inline.is_some() {
                            return GrepHostParse::HandBack;
                        }
                        if !apply_grep_flag(
                            letter,
                            &mut dialect,
                            &mut with_name,
                            &mut options,
                            &mut walked,
                        ) {
                            return GrepHostParse::HandBack;
                        }
                    }
                }
            }
            continue;
        }
        let Some(cluster) = word.strip_prefix('-') else {
            operands.push(word.clone());
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            if letter.is_ascii_digit() {
                let mut acc = digits.take().unwrap_or_default();
                acc.push(letter);
                counts.push(('N', acc.clone()));
                digits = Some(acc);
                continue;
            }
            digits = None;
            if matches!(letter, 'e' | 'f' | 'm' | 'A' | 'B' | 'C') {
                let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
                let value = match attached.filter(|t| !t.is_empty()) {
                    Some(t) => t.to_owned(),
                    None => match rest.next() {
                        Some(v) => v.clone(),
                        None => return GrepHostParse::HandBack,
                    },
                };
                match letter {
                    'e' => patterns.extend(value.split('\n').map(str::to_owned)),
                    'f' => {
                        walked = walked.or(Some('f'));
                        patterns.push(value);
                    }
                    _ => counts.push((letter, value)),
                }
                break;
            }
            if !apply_grep_flag(
                letter,
                &mut dialect,
                &mut with_name,
                &mut options,
                &mut walked,
            ) {
                return GrepHostParse::HandBack;
            }
        }
    }

    if !options.contains(&"recursive") && files_from.is_none() {
        return GrepHostParse::HandBack;
    }
    if patterns.is_empty() {
        if operands.is_empty() {
            return GrepHostParse::HandBack;
        }
        let first = operands.remove(0);
        patterns.extend(first.split('\n').map(str::to_owned));
    }
    if operands.iter().any(|op| op == "-") {
        if files_from.is_some() || operands.len() == 1 {
            return GrepHostParse::HandBack;
        }
        return GrepHostParse::Walk {
            what: "- beside a directory".to_owned(),
            operands,
        };
    }
    if let Some(ch) = walked {
        if files_from.is_some() || !includes.is_empty() || !excludes.is_empty() {
            return GrepHostParse::HandBack;
        }
        return GrepHostParse::Walk {
            what: format!("-{ch}"),
            operands,
        };
    }
    GrepHostParse::Parsed {
        patterns,
        dialect,
        options,
        with_name,
        includes,
        excludes,
        operands,
        files_from,
        counts,
    }
}
