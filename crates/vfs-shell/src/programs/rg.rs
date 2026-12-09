//! ripgrep's `rg`, as it prints when its output is not a terminal: the same
//! search the shell's `grep` runs, in ripgrep's grammar.
//!
//! Options served: `-e/--regexp PATTERN` (any number), `-F/--fixed-strings`,
//! `-i/--ignore-case`, `-S/--smart-case`, `-s/--case-sensitive`,
//! `-w/--word-regexp`, `-x/--line-regexp`, `-v/--invert-match`,
//! `-n/--line-number`, `-N/--no-line-number`, `-H/--with-filename`,
//! `-I/--no-filename`, `--heading`, `--no-heading`, `-l/--files-with-matches`,
//! `--files-without-match`, `-c/--count`, `-o/--only-matching`,
//! `-q/--quiet`, `-m/--max-count N`, `-A/--after-context N`,
//! `-B/--before-context N`, `-C/--context N`, `-g/--glob GLOB` (`!GLOB`
//! excludes; `{a,b}` alternates), `-t/--type TYPE`, `-T/--type-not TYPE`,
//! `-d/--max-depth N`, `--files`, `-./--hidden`, `--no-messages`.
//! Accepted and without effect, since they change nothing over the host's files:
//! `--no-ignore`, `-u/--unrestricted` (`-uu` also searches hidden files),
//! `-L/--follow`, `-a/--text`, `--color/--colour WHEN`, `--sort path`,
//! `-j/--threads N`, `-M/--max-columns N`. Refused as not supported, status 2:
//! `-P/--pcre2`, `-r/--replace`, `-f/--file`, `-U/--multiline`, `-z`,
//! `-0/--null`, `-b/--byte-offset`, `-p/--pretty`, `--json`, `--type-list`.
//!
//! With no path, `rg` searches its standard input when that input is piped or
//! redirected, and the working directory otherwise, naming files without a
//! leading `./`. A directory is walked in name order; a name beginning with `.`
//! is skipped unless `--hidden`; a file holding a NUL byte is skipped while
//! walking, and named as a binary match when it was given by name. Ignore
//! files (`.gitignore`, `.ignore`) are not read. A line is `PATH:` (when more
//! than one file can be searched), `LINE:` (with `-n`) and the text; a context
//! line takes `-` for `:`, and `--` separates groups that do not touch.
//! Status 0 when a line matched, 1 when none did, 2 on an error.

use super::Prog;
use super::{Forms, Misuse, getopt, long, unserved};
use crate::machine::files::list_all;
use crate::machine::pattern::{MatchOptions, Pattern};
use crate::machine::regex::Regex;
use crate::machine::{EntryKind, Flow};

/// The status of an error or a misuse.
const TROUBLE: i32 = 2;

// Letters standing for the long options with no short form.
const HEADING: char = '\u{1}';
const NO_HEADING: char = '\u{2}';
const FILES: char = '\u{3}';
const NO_IGNORE: char = '\u{4}';
const COLOR: char = '\u{5}';
const SORT: char = '\u{6}';
const WITHOUT_MATCH: char = '\u{7}';
const NO_MESSAGES: char = '\u{8}';

pub(super) const RG: Forms = Forms {
    flags: "FiSswxvnNHIlcoq.uLa",
    valued: "emABCgtTdjM",
    long: &[
        long("regexp", 'e', true),
        long("fixed-strings", 'F', false),
        long("ignore-case", 'i', false),
        long("smart-case", 'S', false),
        long("case-sensitive", 's', false),
        long("word-regexp", 'w', false),
        long("line-regexp", 'x', false),
        long("invert-match", 'v', false),
        long("line-number", 'n', false),
        long("no-line-number", 'N', false),
        long("with-filename", 'H', false),
        long("no-filename", 'I', false),
        long("heading", HEADING, false),
        long("no-heading", NO_HEADING, false),
        long("files-with-matches", 'l', false),
        long("files-without-match", WITHOUT_MATCH, false),
        long("count", 'c', false),
        long("only-matching", 'o', false),
        long("quiet", 'q', false),
        long("max-count", 'm', true),
        long("after-context", 'A', true),
        long("before-context", 'B', true),
        long("context", 'C', true),
        long("glob", 'g', true),
        long("type", 't', true),
        long("type-not", 'T', true),
        long("max-depth", 'd', true),
        long("maxdepth", 'd', true),
        long("files", FILES, false),
        long("hidden", '.', false),
        long("no-ignore", NO_IGNORE, false),
        long("unrestricted", 'u', false),
        long("follow", 'L', false),
        long("text", 'a', false),
        long("color", COLOR, true),
        long("colour", COLOR, true),
        long("sort", SORT, true),
        long("threads", 'j', true),
        long("max-columns", 'M', true),
        long("no-messages", NO_MESSAGES, false),
        unserved("pcre2"),
        unserved("replace"),
        unserved("file"),
        unserved("multiline"),
        unserved("null"),
        unserved("pretty"),
        unserved("json"),
        unserved("type-list"),
        unserved("search-zip"),
        unserved("byte-offset"),
    ],
    unserved: "PrfUz0pb",
    numbers: false,
    stops: false,
    attached: "",
    status: TROUBLE,
};

/// File types `-t` and `-T` name, each with the globs of its files.
const TYPES: &[(&str, &[&str])] = &[
    ("c", &["*.c", "*.h"]),
    ("cpp", &["*.cpp", "*.cc", "*.cxx", "*.hpp", "*.hh", "*.h"]),
    ("css", &["*.css"]),
    ("csv", &["*.csv"]),
    ("go", &["*.go"]),
    ("html", &["*.html", "*.htm"]),
    ("java", &["*.java"]),
    ("js", &["*.js", "*.jsx", "*.mjs", "*.cjs"]),
    ("json", &["*.json"]),
    ("lua", &["*.lua"]),
    ("markdown", &["*.md", "*.markdown", "*.mdx"]),
    ("md", &["*.md", "*.markdown", "*.mdx"]),
    ("php", &["*.php"]),
    ("py", &["*.py", "*.pyi"]),
    ("python", &["*.py", "*.pyi"]),
    ("rb", &["*.rb"]),
    ("ruby", &["*.rb"]),
    ("rs", &["*.rs"]),
    ("rust", &["*.rs"]),
    ("sh", &["*.sh", "*.bash"]),
    ("sql", &["*.sql"]),
    ("swift", &["*.swift"]),
    ("toml", &["*.toml"]),
    ("ts", &["*.ts", "*.tsx", "*.mts", "*.cts"]),
    ("typescript", &["*.ts", "*.tsx", "*.mts", "*.cts"]),
    ("txt", &["*.txt"]),
    ("xml", &["*.xml"]),
    ("yaml", &["*.yaml", "*.yml"]),
];

#[derive(Default)]
struct Options {
    fixed: bool,
    /// `Some(true)` for `-i`, `Some(false)` for `-s`, `None` for smart case.
    case: Option<Option<bool>>,
    word: bool,
    line: bool,
    invert: bool,
    number: bool,
    with_name: Option<bool>,
    heading: bool,
    files_with: bool,
    files_without: bool,
    count: bool,
    only: bool,
    quiet: bool,
    max: Option<u64>,
    after: usize,
    before: usize,
    hidden: bool,
    files: bool,
    silent: bool,
    max_depth: Option<usize>,
}

/// What decides which walked files are searched: `-g` globs and `-t`/`-T` types.
#[derive(Default)]
struct Filter {
    include: Vec<Pattern>,
    exclude: Vec<Pattern>,
    types: Vec<Pattern>,
    types_not: Vec<Pattern>,
}

/// One file to search: the path it is read at and the name it is shown by.
struct Target {
    path: String,
    shown: String,
    /// Found by walking a directory, not named: a binary one is passed over in silence.
    walked: bool,
}

pub async fn rg(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (parsed, mut operands) = match getopt(args, &RG) {
        Ok(parsed) => parsed,
        Err(misuse) => return refuse(prog, args, misuse).await,
    };
    let mut options = Options::default();
    let mut filter = Filter::default();
    let mut patterns: Vec<String> = Vec::new();
    let mut given = false;
    let mut unrestricted = 0u32;
    for (letter, value) in parsed {
        match letter {
            'e' => {
                patterns.push(value);
                given = true;
            }
            'F' => options.fixed = true,
            'i' => options.case = Some(Some(true)),
            's' => options.case = Some(Some(false)),
            'S' => options.case = Some(None),
            'w' => options.word = true,
            'x' => options.line = true,
            'v' => options.invert = true,
            'n' => options.number = true,
            'N' => options.number = false,
            'H' => options.with_name = Some(true),
            'I' => options.with_name = Some(false),
            HEADING => options.heading = true,
            NO_HEADING => options.heading = false,
            'l' => options.files_with = true,
            WITHOUT_MATCH => options.files_without = true,
            'c' => options.count = true,
            'o' => options.only = true,
            'q' => options.quiet = true,
            '.' => options.hidden = true,
            FILES => options.files = true,
            NO_MESSAGES => options.silent = true,
            'u' => {
                unrestricted = unrestricted.saturating_add(1);
                options.hidden |= unrestricted >= 2;
            }
            'm' | 'A' | 'B' | 'C' | 'd' => {
                let Ok(number) = value.parse::<u64>() else {
                    prog.err(&format!("invalid value '{value}' for a count"))
                        .await?;
                    return Ok(TROUBLE);
                };
                let count = usize::try_from(number).unwrap_or(usize::MAX);
                match letter {
                    'm' => options.max = Some(number),
                    'A' => options.after = count,
                    'B' => options.before = count,
                    'C' => {
                        options.after = count;
                        options.before = count;
                    }
                    _ => options.max_depth = Some(count),
                }
            }
            'g' => match value.strip_prefix('!') {
                Some(glob) => filter.exclude.extend(globs(glob)),
                None => filter.include.extend(globs(&value)),
            },
            't' | 'T' => {
                let Some((_, list)) = TYPES.iter().find(|(name, _)| *name == value) else {
                    prog.err(&format!("unrecognized file type: {value}"))
                        .await?;
                    return Ok(TROUBLE);
                };
                let compiled = list.iter().map(|glob| compile(glob));
                if letter == 't' {
                    filter.types.extend(compiled);
                } else {
                    filter.types_not.extend(compiled);
                }
            }
            _ => {}
        }
    }
    if !given && !options.files {
        if operands.is_empty() {
            prog.err("ripgrep requires at least one pattern to execute a search")
                .await?;
            return Ok(TROUBLE);
        }
        patterns.push(operands.remove(0));
    }
    let explicit = !operands.is_empty();
    if !explicit {
        operands.push(if prog.sh.piped && !options.files {
            "-".to_owned()
        } else {
            ".".to_owned()
        });
    }
    let mut status_error = false;
    let mut targets = Vec::new();
    let mut walked = false;
    for operand in &operands {
        if operand == "-" {
            targets.push(Target {
                path: "-".to_owned(),
                shown: "<stdin>".to_owned(),
                walked: false,
            });
            continue;
        }
        match prog.stat(operand).await? {
            Some((EntryKind::Directory, _, _)) => {
                walked = true;
                let shown = if explicit {
                    operand.clone()
                } else {
                    String::new()
                };
                walk(prog, &options, &filter, operand, &shown, &mut targets).await?;
            }
            Some(_) => targets.push(Target {
                path: operand.clone(),
                shown: operand.clone(),
                walked: false,
            }),
            None => {
                if !options.silent {
                    prog.err(&format!(
                        "{operand}: No such file or directory (os error 2)"
                    ))
                    .await?;
                }
                status_error = true;
            }
        }
    }
    if options.files {
        let mut listing = String::new();
        for target in &targets {
            listing.push_str(&target.shown);
            listing.push('\n');
        }
        prog.out(listing.as_bytes()).await?;
        return Ok(if status_error {
            TROUBLE
        } else {
            i32::from(targets.is_empty())
        });
    }
    let regex = match matcher(&patterns, &options) {
        Ok(regex) => regex,
        Err(message) => {
            prog.err(&format!("regex parse error: {message}")).await?;
            return Ok(TROUBLE);
        }
    };
    let single = operands.len() == 1 && !walked;
    let show_name = options.with_name.unwrap_or(!single);
    let mut any = false;
    let mut printed_group = false;
    for target in targets {
        let bytes = match prog.file(&target.path).await? {
            Ok(bytes) => bytes,
            Err(error) => {
                if !options.silent {
                    prog.err(&format!("{}: {}", target.shown, error.message()))
                        .await?;
                }
                status_error = true;
                continue;
            }
        };
        let binary = bytes.iter().position(|byte| *byte == 0);
        if binary.is_some() && target.walked {
            continue;
        }
        let found = search(&regex, &options, &bytes, binary);
        let Ok(found) = found else {
            prog.err(&format!(
                "{}: the pattern is too complex to match a line",
                target.shown
            ))
            .await?;
            status_error = true;
            continue;
        };
        if found.selected > 0 {
            any = true;
        }
        if options.quiet {
            if any {
                return Ok(0);
            }
            continue;
        }
        let text = render(
            &options,
            &target,
            show_name,
            &found,
            binary,
            &mut printed_group,
        );
        prog.out(text.as_bytes()).await?;
    }
    if status_error && !(options.quiet && any) {
        return Ok(TROUBLE);
    }
    Ok(i32::from(!any))
}

/// Print a misuse as ripgrep does, status 2.
async fn refuse(prog: &mut Prog<'_>, args: &[String], misuse: Misuse) -> Result<i32, Flow> {
    let message = match misuse {
        Misuse::Help | Misuse::Version => return super::answer(prog, &misuse).await,
        Misuse::Invalid(letter) => format!("unrecognized flag -{letter}"),
        Misuse::Unserved(form) => format!("flag {form} is not supported"),
        Misuse::Usage(text) => {
            let named = args
                .iter()
                .find(|arg| text.contains(arg.as_str()) && arg.starts_with('-'));
            match named {
                Some(arg) if text.starts_with("unrecognized") => {
                    format!("unrecognized flag {arg}")
                }
                _ => text,
            }
        }
    };
    prog.err(&message).await?;
    Ok(TROUBLE)
}

/// Walk `root` in name order, depth first, adding each file the filter keeps.
async fn walk(
    prog: &mut Prog<'_>,
    options: &Options,
    filter: &Filter,
    root: &str,
    shown_root: &str,
    targets: &mut Vec<Target>,
) -> Result<(), Flow> {
    let mut stack = vec![Visit::Directory(root.to_owned(), shown_root.to_owned(), 0)];
    while let Some(visit) = stack.pop() {
        let (dir, shown, depth) = match visit {
            Visit::File(target) => {
                targets.push(target);
                continue;
            }
            Visit::Directory(dir, shown, depth) => (dir, shown, depth),
        };
        if options.max_depth.is_some_and(|max| depth >= max) {
            continue;
        }
        let absolute = prog.abs(&dir);
        let Ok(entries) = list_all(prog.sh, &absolute).await? else {
            continue;
        };
        let mut found = Vec::new();
        for entry in entries {
            if entry.name.starts_with('.') && !options.hidden {
                continue;
            }
            let path = format!("{}/{}", dir.trim_end_matches('/'), entry.name);
            let display = if shown.is_empty() {
                entry.name.clone()
            } else {
                format!("{}/{}", shown.trim_end_matches('/'), entry.name)
            };
            let relative = display
                .strip_prefix(shown_root)
                .map_or(display.as_str(), |rest| rest.trim_start_matches('/'));
            match entry.kind {
                EntryKind::Directory if !matched(&filter.exclude, relative) => {
                    found.push(Visit::Directory(path, display, depth.saturating_add(1)));
                }
                EntryKind::File if kept(filter, relative) => found.push(Visit::File(Target {
                    path,
                    shown: display,
                    walked: true,
                })),
                _ => {}
            }
        }
        stack.extend(found.into_iter().rev());
    }
    Ok(())
}

/// What the walk has still to visit: a directory to list, with its depth, or a file found.
enum Visit {
    Directory(String, String, usize),
    File(Target),
}

/// Whether a walked file passes the globs and the types.
fn kept(filter: &Filter, relative: &str) -> bool {
    if matched(&filter.exclude, relative) {
        return false;
    }
    if !filter.include.is_empty() && !matched(&filter.include, relative) {
        return false;
    }
    if !filter.types.is_empty() && !matched(&filter.types, relative) {
        return false;
    }
    !matched(&filter.types_not, relative)
}

/// Whether any glob matches: one without a `/` matches the last component, at any depth.
fn matched(patterns: &[Pattern], relative: &str) -> bool {
    let base = relative.rsplit('/').next().unwrap_or(relative);
    patterns.iter().any(|pattern| {
        pattern.matches(base, MatchOptions::default())
            || pattern.matches(relative, MatchOptions::default())
    })
}

/// The patterns one `-g` glob stands for: each `{a,b}` alternative, and a leading `**/` as none.
fn globs(glob: &str) -> Vec<Pattern> {
    let mut spelled = vec![glob.to_owned()];
    while let Some(index) = spelled
        .iter()
        .position(|g| g.contains('{') && g.contains('}'))
    {
        let text = spelled.remove(index);
        let (Some(open), Some(close)) = (text.find('{'), text.find('}')) else {
            spelled.push(text);
            break;
        };
        if close < open {
            spelled.push(text.replacen('}', "", 1));
            continue;
        }
        let head = text.get(..open).unwrap_or_default();
        let body = text.get(open.saturating_add(1)..close).unwrap_or_default();
        let tail = text.get(close.saturating_add(1)..).unwrap_or_default();
        for choice in body.split(',') {
            spelled.push(format!("{head}{choice}{tail}"));
        }
    }
    let mut patterns = Vec::new();
    for text in spelled {
        if let Some(rest) = text.strip_prefix("**/") {
            patterns.push(compile(rest));
        }
        patterns.push(compile(&text));
    }
    patterns
}

fn compile(glob: &str) -> Pattern {
    let chars: Vec<(char, bool)> = glob.chars().map(|c| (c, false)).collect();
    Pattern::compile(&chars, false)
}

/// The expression every pattern joins into, ripgrep's syntax read as an extended one.
fn matcher(patterns: &[String], options: &Options) -> Result<Regex, String> {
    let nocase = match options.case {
        Some(Some(nocase)) => nocase,
        Some(None) => !patterns.iter().any(|p| p.chars().any(char::is_uppercase)),
        None => false,
    };
    let source = patterns
        .iter()
        .map(|pattern| {
            let body = if options.fixed {
                escape(pattern)
            } else {
                classes(pattern)
            };
            if options.line {
                format!("^({body})$")
            } else {
                format!("({body})")
            }
        })
        .collect::<Vec<_>>()
        .join("|");
    Regex::new(&source, nocase)
}

/// `\d` and `\D`, which the shell's expressions spell as bracket classes.
fn classes(pattern: &str) -> String {
    let mut out = String::new();
    let mut chars = pattern.chars();
    while let Some(ch) = chars.next() {
        if ch != '\\' {
            out.push(ch);
            continue;
        }
        match chars.next() {
            Some('d') => out.push_str("[0-9]"),
            Some('D') => out.push_str("[^0-9]"),
            Some(other) => {
                out.push('\\');
                out.push(other);
            }
            None => out.push('\\'),
        }
    }
    out
}

fn escape(text: &str) -> String {
    let mut out = String::new();
    for ch in text.chars() {
        if "\\.[]()*+?{}|^$".contains(ch) {
            out.push('\\');
        }
        out.push(ch);
    }
    out
}

/// One line printed: its number, whether it matched, and its text or a match.
struct Line {
    number: usize,
    matched: bool,
    text: String,
}

struct Found {
    selected: u64,
    /// The lines to print, each group of touching lines a run of its own.
    groups: Vec<Vec<Line>>,
}

/// Search a file's text, ending at its first NUL byte when it has one.
fn search(
    regex: &Regex,
    options: &Options,
    bytes: &[u8],
    binary: Option<usize>,
) -> Result<Found, crate::machine::regex::Spent> {
    let end = binary.unwrap_or(bytes.len());
    let text = String::from_utf8_lossy(bytes.get(..end).unwrap_or_default());
    let mut lines: Vec<&str> = text.split('\n').collect();
    if lines.last().is_some_and(|l| l.is_empty()) {
        lines.pop();
    }
    let context = binary.is_none() && (options.after > 0 || options.before > 0);
    let mut groups: Vec<Vec<Line>> = Vec::new();
    let mut last: Option<usize> = None;
    let mut after_left = 0usize;
    let mut selected = 0u64;
    for (index, line) in lines.iter().enumerate() {
        let full = options.max.is_some_and(|max| selected >= max);
        if full && after_left == 0 {
            break;
        }
        let chars: Vec<char> = line.chars().collect();
        let matches = matches_of(regex, options, &chars)?;
        let is_match = !matches.is_empty() != options.invert;
        if is_match && !full {
            selected = selected.saturating_add(1);
            if context {
                let start = index.saturating_sub(options.before);
                let from = match last {
                    Some(at) if at.saturating_add(1) >= start => at.saturating_add(1),
                    _ => {
                        groups.push(Vec::new());
                        start
                    }
                };
                for (n, before) in lines.iter().enumerate().take(index).skip(from) {
                    push(&mut groups, n, false, (*before).to_owned());
                }
            } else if groups.is_empty() {
                groups.push(Vec::new());
            }
            if options.only && !options.invert {
                for (start, end) in matches {
                    let piece: String = chars.get(start..end).unwrap_or_default().iter().collect();
                    push(&mut groups, index, true, piece);
                }
            } else {
                push(&mut groups, index, true, (*line).to_owned());
            }
            last = Some(index);
            after_left = if context { options.after } else { 0 };
        } else if after_left > 0 {
            push(&mut groups, index, false, (*line).to_owned());
            last = Some(index);
            after_left = after_left.saturating_sub(1);
        }
    }
    Ok(Found { selected, groups })
}

fn push(groups: &mut Vec<Vec<Line>>, index: usize, matched: bool, text: String) {
    if groups.is_empty() {
        groups.push(Vec::new());
    }
    if let Some(group) = groups.last_mut() {
        group.push(Line {
            number: index.saturating_add(1),
            matched,
            text,
        });
    }
}

/// The matches of one line, as character ranges, honouring `-w`.
fn matches_of(
    regex: &Regex,
    options: &Options,
    chars: &[char],
) -> Result<Vec<(usize, usize)>, crate::machine::regex::Spent> {
    let mut found = Vec::new();
    let mut from = 0usize;
    while from <= chars.len() {
        let Some(captures) = regex.find_at(chars, from)? else {
            break;
        };
        let Some(Some((start, end))) = captures.first().copied() else {
            break;
        };
        let word = |at: Option<usize>| {
            at.and_then(|i| chars.get(i))
                .is_some_and(|c| c.is_alphanumeric() || *c == '_')
        };
        let accept =
            !options.word || (end > start && !word(start.checked_sub(1)) && !word(Some(end)));
        if accept && end > start || accept && !options.only {
            found.push((start, end));
        }
        from = if end > start && accept {
            end
        } else {
            start.saturating_add(1)
        };
    }
    Ok(found)
}

/// What one file prints, in ripgrep's grammar.
fn render(
    options: &Options,
    target: &Target,
    show_name: bool,
    found: &Found,
    binary: Option<usize>,
    printed_group: &mut bool,
) -> String {
    let mut out = String::new();
    if options.files_without {
        if found.selected == 0 {
            out.push_str(&target.shown);
            out.push('\n');
        }
        return out;
    }
    if found.selected == 0 {
        return out;
    }
    if options.files_with {
        out.push_str(&target.shown);
        out.push('\n');
        return out;
    }
    if options.count {
        if show_name {
            out.push_str(&format!("{}:{}\n", target.shown, found.selected));
        } else {
            out.push_str(&format!("{}\n", found.selected));
        }
        return out;
    }
    if let Some(offset) = binary {
        let name = if show_name {
            format!("{}: ", target.shown)
        } else {
            String::new()
        };
        out.push_str(&format!(
            "{name}binary file matches (found \"\\0\" byte around offset {offset})\n"
        ));
        return out;
    }
    let context = options.after > 0 || options.before > 0;
    if options.heading && show_name {
        if *printed_group {
            out.push('\n');
        }
        out.push_str(&target.shown);
        out.push('\n');
    }
    let mut first = true;
    for group in &found.groups {
        if context && *printed_group && !(options.heading && first) {
            out.push_str("--\n");
        }
        first = false;
        for line in group {
            let mark = if line.matched { ':' } else { '-' };
            if show_name && !options.heading {
                out.push_str(&target.shown);
                out.push(mark);
            }
            if options.number {
                out.push_str(&line.number.to_string());
                out.push(mark);
            }
            out.push_str(&line.text);
            out.push('\n');
        }
        *printed_group = true;
    }
    out
}
