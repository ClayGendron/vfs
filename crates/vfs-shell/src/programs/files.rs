//! The file programs: `ls`, `find`, `cp`, `mv`, `rm`, `mkdir`, `rmdir` and `touch`,
//! written against the machine's own requests, so any host that answers
//! them serves these programs unchanged.

use std::collections::BTreeMap;

use super::modes::{Mode, effect};
use super::{
    ARGUMENT_STATUS, Forms, Misuse, Prog, answer, argument, describe, getopt, long, misuse,
    optional, unserved, usage,
};
use crate::machine::exec::sync_path;
use crate::machine::files::{list_all, list_page};
use crate::machine::{Entry, EntryKind, Flow, HostError, Reply, Request};

async fn list(prog: &mut Prog<'_>, path: &str) -> Result<Result<Vec<Entry>, HostError>, Flow> {
    let absolute = prog.abs(path);
    list_all(prog.sh, &absolute).await
}

fn join(base: &str, name: &str) -> String {
    if base.ends_with('/') {
        format!("{base}{name}")
    } else {
        format!("{base}/{name}")
    }
}

fn basename(path: &str) -> &str {
    path.trim_end_matches('/')
        .rsplit('/')
        .next()
        .unwrap_or(path)
}

/// The kind and size of what stands at `path`: `None` where nothing stands, and the host's error
/// where it could not look, which is never read as absence.
async fn lookup(
    prog: &mut Prog<'_>,
    path: &str,
) -> Result<Result<Option<(EntryKind, u64)>, HostError>, Flow> {
    let absolute = prog.abs(path);
    sync_path(prog.sh, &absolute).await?;
    Ok(
        match prog.request(Request::Stat { path: absolute }).await? {
            Reply::Stat { kind, size, .. } => Ok(Some((kind, size))),
            Reply::Error(HostError::NotFound) => Ok(None),
            Reply::Error(error) => Err(error),
            _ => Ok(None),
        },
    )
}

async fn done_or(prog: &mut Prog<'_>, request: Request) -> Result<Result<(), HostError>, Flow> {
    Ok(match prog.request(request).await? {
        Reply::Error(error) => Err(error),
        _ => Ok(()),
    })
}

// ---------------------------------------------------------------------------
// ls
// ---------------------------------------------------------------------------

/// The words `--classify` and `--color` take.
const WHEN: &[&[&str]] = &[
    &["always", "yes", "force"],
    &["never", "no", "none"],
    &["auto", "tty", "if-tty"],
];

/// `-1`, `-C`, `-x`, `-h`, `-N`, `-U`, `-f` and `--color` change nothing a pipe shows, so
/// they are taken and change nothing here.
pub(super) const LS: Forms = Forms {
    flags: "aARdrFpl1CxhNUf",
    valued: "",
    long: &[
        long("all", 'a', false),
        unserved("escape"),
        long("directory", 'd', false),
        unserved("dired"),
        unserved("full-time"),
        unserved("group-directories-first"),
        long("human-readable", 'h', false),
        unserved("inode"),
        unserved("kibibytes"),
        unserved("numeric-uid-gid"),
        unserved("no-group"),
        unserved("hide-control-chars"),
        long("reverse", 'r', false),
        unserved("size"),
        unserved("width"),
        long("almost-all", 'A', false),
        unserved("ignore-backups"),
        optional("classify", 'F'),
        unserved("file-type"),
        unserved("si"),
        unserved("dereference-command-line"),
        unserved("dereference-command-line-symlink-to-dir"),
        unserved("hide"),
        unserved("ignore"),
        unserved("indicator-style"),
        unserved("dereference"),
        long("literal", 'N', false),
        unserved("quote-name"),
        unserved("quoting-style"),
        long("recursive", 'R', false),
        unserved("format"),
        unserved("show-control-chars"),
        unserved("sort"),
        unserved("tabsize"),
        unserved("time"),
        unserved("time-style"),
        unserved("zero"),
        optional("color", 'C'),
        unserved("hyperlink"),
        unserved("block-size"),
        unserved("context"),
        unserved("author"),
    ],
    unserved: "St",
    numbers: false,
    stops: false,
    attached: "",
    status: 2,
};

pub async fn ls(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, mut operands) = match getopt(args, &LS) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &LS, error).await,
    };
    let (mut all, mut almost, mut recursive, mut directory, mut reverse, mut classify, mut slash) =
        (false, false, false, false, false, false, false);
    let mut long = false;
    for (flag, value) in &options {
        // A captured listing is no terminal, so `auto` marks nothing, as GNU's does.
        let when = match (flag, value.as_str()) {
            ('F' | 'C', "") => Ok("always"),
            ('F', _) => argument("classify", value, WHEN),
            ('C', _) => argument("color", value, WHEN),
            _ => Ok("always"),
        };
        let when = match when {
            Ok(word) => word,
            Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
        };
        match flag {
            'a' => all = true,
            'A' => almost = true,
            'R' => recursive = true,
            'd' => directory = true,
            'r' => reverse = true,
            'F' => classify = when == "always",
            'p' => slash = true,
            'l' => long = true,
            _ => {}
        }
    }
    if operands.is_empty() {
        operands.push(".".to_owned());
    }
    let mut status = 0;
    let mut files = Vec::new();
    let mut dirs = Vec::new();
    for operand in &operands {
        match prog.stat_mode(operand).await? {
            None => {
                prog.err(&format!(
                    "cannot access '{}': {}",
                    operand,
                    describe(HostError::NotFound)
                ))
                .await?;
                status = 2;
            }
            Some((mode, _)) if mode.kind == EntryKind::Directory && !directory => {
                dirs.push((operand.clone(), mode));
            }
            Some((mode, _)) => files.push((operand.clone(), mode)),
        }
    }
    let decorate = |name: &str, mode: Mode| -> String {
        let shown = match mode.kind {
            EntryKind::Directory if classify || slash => format!("{name}/"),
            EntryKind::File if classify && mode.executable => format!("{name}*"),
            _ => name.to_owned(),
        };
        if long {
            let (letters, kind) = (mode.letters(), kind_word(mode.kind));
            format!("{letters} {kind:<width$} {shown}", width = KIND_WIDTH)
        } else {
            shown
        }
    };
    let mut out = String::new();
    files.sort_by(|a, b| a.0.cmp(&b.0));
    if reverse {
        files.reverse();
    }
    for (name, mode) in &files {
        out.push_str(&decorate(name, *mode));
        out.push('\n');
    }
    dirs.sort_by(|a, b| a.0.cmp(&b.0));
    if reverse {
        dirs.reverse();
    }
    let headers = recursive || operands.len() > 1;
    let mut first = files.is_empty();
    let mut wrote = !out.is_empty();
    let mut queue: Vec<(String, Mode)> = dirs;
    while !queue.is_empty() {
        let (dir, here) = queue.remove(0);
        let absolute = prog.abs(&dir);
        crate::machine::exec::sync_path(prog.sh, &absolute).await?;
        // `.` and `..` are printed at their byte place among the names, which may come before them.
        let mut dots: Vec<(&str, Mode)> = if all {
            vec![
                (".", here),
                ("..", parent_mode(prog, &absolute, here, long).await?),
            ]
        } else {
            Vec::new()
        };
        let mut held = Vec::new();
        let mut held_bytes = 0usize;
        let mut subdirs = Vec::new();
        let mut after = None;
        let mut opened = false;
        loop {
            // Each page after the first is asked only when the reader asks for more.
            prog.out(out.as_bytes()).await?;
            out.clear();
            if wrote {
                prog.stdout_wanted().await?;
            }
            let (entries, next) = match list_page(prog.sh, &absolute, after.take()).await? {
                Ok(page) => page,
                Err(error) => {
                    let what = if opened {
                        "reading directory"
                    } else {
                        "cannot open directory"
                    };
                    prog.err(&format!("{what} '{dir}': {}", describe(error)))
                        .await?;
                    status = 2;
                    break;
                }
            };
            if !opened {
                opened = true;
                if headers {
                    if !first {
                        out.push('\n');
                    }
                    out.push_str(&format!("{dir}:\n"));
                }
                first = false;
            }
            for entry in entries {
                if !(all || almost || !entry.name.starts_with('.')) {
                    continue;
                }
                let mode = Mode::of_entry(&entry);
                if recursive && entry.kind == EntryKind::Directory {
                    subdirs.push((join(&dir, &entry.name), mode));
                }
                if reverse {
                    held_bytes = held_bytes
                        .saturating_add(entry.name.len())
                        .saturating_add(std::mem::size_of::<(String, Mode)>());
                    prog.sh.hub.borrow().fits(held_bytes)?;
                    held.push((entry.name, mode));
                    continue;
                }
                while let Some((dot, dot_mode)) =
                    dots.first().filter(|(dot, _)| *dot < entry.name.as_str())
                {
                    out.push_str(&decorate(dot, *dot_mode));
                    out.push('\n');
                    dots.remove(0);
                }
                out.push_str(&decorate(&entry.name, mode));
                out.push('\n');
            }
            wrote = wrote || !out.is_empty();
            match next {
                Some(next) => after = Some(next),
                None => break,
            }
        }
        if !opened {
            continue;
        }
        // A reversed listing begins with its last name, so it holds the whole directory first.
        held.extend(dots.drain(..).map(|(dot, mode)| (dot.to_owned(), mode)));
        held.sort_by(|a, b| a.0.cmp(&b.0));
        if reverse {
            held.reverse();
        }
        for (name, mode) in &held {
            out.push_str(&decorate(name, *mode));
            out.push('\n');
        }
        wrote = wrote || !out.is_empty();
        if reverse {
            subdirs.reverse();
        }
        for (offset, subdir) in subdirs.into_iter().enumerate() {
            queue.insert(offset, subdir);
        }
    }
    prog.out(out.as_bytes()).await?;
    Ok(status)
}

/// The mode `ls` shows for `..` of the directory at `absolute`, whose own mode is `here`. Only a
/// long listing shows it, so only a long listing asks for the parent; the root is its own parent.
async fn parent_mode(
    prog: &mut Prog<'_>,
    absolute: &str,
    here: Mode,
    long: bool,
) -> Result<Mode, Flow> {
    let unshown = Mode {
        kind: EntryKind::Directory,
        executable: false,
        readable: false,
        writable: false,
    };
    if !long {
        return Ok(unshown);
    }
    let parent = match absolute.rsplit_once('/') {
        None => return Ok(here),
        Some(("", "")) => return Ok(here),
        Some(("", _)) => "/",
        Some((parent, _)) => parent,
    };
    Ok(prog
        .stat_mode(parent)
        .await?
        .map_or(unshown, |(mode, _)| mode))
}

/// The width of `ls -l`'s kind column: the longer of its two words.
const KIND_WIDTH: usize = 9;

/// The word `ls -l` prints for a kind: the kind the host's `ls` rows carry.
fn kind_word(kind: EntryKind) -> &'static str {
    match kind {
        EntryKind::Directory => "directory",
        EntryKind::File => "file",
    }
}

// ---------------------------------------------------------------------------
// find
// ---------------------------------------------------------------------------

/// GNU find's tests, options and actions this one does not serve: refused in words, by name.
const FIND_UNSERVED: &[&str] = &[
    "-amin",
    "-anewer",
    "-atime",
    "-cmin",
    "-cnewer",
    "-context",
    "-ctime",
    "-executable",
    "-fls",
    "-fprint",
    "-fprint0",
    "-fprintf",
    "-fstype",
    "-gid",
    "-group",
    "-ilname",
    "-inum",
    "-iregex",
    "-links",
    "-lname",
    "-ls",
    "-mmin",
    "-mtime",
    "-nogroup",
    "-nouser",
    "-perm",
    "-printf",
    "-readable",
    "-regex",
    "-samefile",
    "-uid",
    "-used",
    "-user",
    "-writable",
    "-xtype",
    "-daystart",
    "-follow",
    "-mount",
    "-xdev",
    "-noleaf",
    "-regextype",
    "-files0-from",
    "-ignore_readdir_race",
    "-noignore_readdir_race",
    "-warn",
    "-nowarn",
    ",",
];

/// What to type in place of the actions that run a command on each name.
const FIND_RUN_INSTEAD: &str = "run a command on each name with: find ... -print0 | xargs -0 \
    COMMAND, or find ... | while IFS= read -r f; do COMMAND \"$f\"; done";

/// The predicates that take a value, after which GNU suspects an unquoted pattern.
const FIND_VALUED: &[&str] = &[
    "-name",
    "-iname",
    "-path",
    "-ipath",
    "-wholename",
    "-iwholename",
    "-type",
    "-size",
    "-newer",
];

#[derive(Clone, Debug)]
enum Expr {
    True,
    Name(String, bool),
    Path(String, bool),
    Type(char),
    Empty,
    Print(bool),
    Not(Box<Expr>),
    And(Box<Expr>, Box<Expr>),
    Or(Box<Expr>, Box<Expr>),
    Prune,
    Quit,
    /// `-size`: how the size compares, its count, and the unit it is rounded up to.
    Size(std::cmp::Ordering, u64, u64),
    /// `-newer`: the reference's name and, once looked up, its modified time.
    Newer(String, Option<i64>),
}

struct FindParser<'a> {
    tokens: &'a [String],
    pos: usize,
    has_action: bool,
    depth_first: bool,
    /// Whether a test reads what only a stat gives: a directory's size or any modified time.
    needs_stat: bool,
    references: Vec<String>,
    /// A word in the expression that is no predicate, and the valued predicate before it.
    stray: Option<(String, String)>,
    /// `-help` or `-version` met as a primary: answered before any file is read.
    asked: Option<Misuse>,
}

impl FindParser<'_> {
    fn peek(&self) -> Option<&str> {
        self.tokens.get(self.pos).map(String::as_str)
    }

    fn next(&mut self) -> Option<String> {
        let token = self.tokens.get(self.pos).cloned();
        self.pos = self.pos.saturating_add(1);
        token
    }

    fn or(&mut self) -> Result<Expr, String> {
        let mut left = self.and()?;
        while matches!(self.peek(), Some("-o" | "-or")) {
            self.next();
            let right = self.and()?;
            left = Expr::Or(Box::new(left), Box::new(right));
        }
        Ok(left)
    }

    fn and(&mut self) -> Result<Expr, String> {
        let mut left = self.not()?;
        loop {
            match self.peek() {
                None | Some("-o" | "-or" | ")") => break,
                Some("-a" | "-and") => {
                    self.next();
                }
                _ => {}
            }
            let right = self.not()?;
            left = Expr::And(Box::new(left), Box::new(right));
        }
        Ok(left)
    }

    fn not(&mut self) -> Result<Expr, String> {
        if matches!(self.peek(), Some("!" | "-not")) {
            self.next();
            return Ok(Expr::Not(Box::new(self.not()?)));
        }
        self.primary()
    }

    fn primary(&mut self) -> Result<Expr, String> {
        let Some(token) = self.next() else {
            return Err("expected an expression".to_owned());
        };
        let mut value = |name: &str| {
            self.next()
                .ok_or_else(|| format!("missing argument to `{name}'"))
        };
        Ok(match token.as_str() {
            "(" => {
                let inner = self.or()?;
                if self.next().as_deref() != Some(")") {
                    return Err("invalid expression; I was expecting to find a ')' somewhere but did not see one.".to_owned());
                }
                inner
            }
            "-help" | "--help" | "-version" | "--version" => {
                let help = token.ends_with("help");
                self.asked = Some(if help { Misuse::Help } else { Misuse::Version });
                return Err(String::new());
            }
            "-name" => Expr::Name(value("-name")?, false),
            "-iname" => Expr::Name(value("-iname")?, true),
            "-path" | "-wholename" => Expr::Path(value(&token)?, false),
            "-ipath" | "-iwholename" => Expr::Path(value(&token)?, true),
            "-type" => {
                let kind = value("-type")?;
                match kind.as_str() {
                    "f" | "d" | "l" | "p" | "s" | "b" | "c" => {
                        Expr::Type(kind.chars().next().unwrap_or('f'))
                    }
                    _ => return Err(format!("Unknown argument to -type: {kind}")),
                }
            }
            "-empty" => Expr::Empty,
            "-print" => {
                self.has_action = true;
                Expr::Print(false)
            }
            "-print0" => {
                self.has_action = true;
                Expr::Print(true)
            }
            "-prune" => Expr::Prune,
            "-quit" => {
                self.has_action = true;
                Expr::Quit
            }
            "-true" => Expr::True,
            "-false" => Expr::Not(Box::new(Expr::True)),
            "-depth" | "-d" => {
                self.depth_first = true;
                Expr::True
            }
            "-maxdepth" | "-mindepth" => {
                let _ = value(&token)?;
                Expr::True
            }
            "-size" => {
                let size = size_test(&value("-size")?)?;
                self.needs_stat = true;
                size
            }
            "-newer" => {
                let reference = value("-newer")?;
                self.needs_stat = true;
                self.references.push(reference.clone());
                Expr::Newer(reference, None)
            }
            "-exec" | "-execdir" | "-ok" | "-okdir" => {
                return Err(format!(
                    "predicate '{token}' is not supported; {FIND_RUN_INSTEAD}"
                ));
            }
            "-delete" => {
                return Err(
                    "predicate '-delete' is not supported; remove what find names with: \
                     find ... -type f -print0 | xargs -0 rm --"
                        .to_owned(),
                );
            }
            other if FIND_UNSERVED.contains(&other) || is_newer_xy(other) => {
                return Err(format!("predicate '{other}' is not supported"));
            }
            other if !other.starts_with('-') => {
                self.stray = self
                    .pos
                    .checked_sub(3)
                    .and_then(|at| self.tokens.get(at))
                    .filter(|word| FIND_VALUED.contains(&word.as_str()))
                    .map(|predicate| (predicate.clone(), other.to_owned()));
                return Err(format!("paths must precede expression: `{other}'"));
            }
            other => return Err(format!("unknown predicate `{other}'")),
        })
    }
}

/// `-newerXY`, GNU's comparison of two kinds of time.
fn is_newer_xy(word: &str) -> bool {
    word.strip_prefix("-newer")
        .is_some_and(|kinds| kinds.len() == 2 && kinds.chars().all(|kind| "aBcmt".contains(kind)))
}

/// Read `-size`'s argument as GNU's find reads it: `[+-]N[cwbkMG]`, a bare `N` in 512-byte blocks.
fn size_test(text: &str) -> Result<Expr, String> {
    let Some(last) = text.chars().last() else {
        return Err("invalid null argument to -size".to_owned());
    };
    let unit = match last {
        'c' => Some(1),
        'w' => Some(2),
        'b' => Some(512),
        'k' => Some(1 << 10),
        'M' => Some(1 << 20),
        'G' => Some(1 << 30),
        digit if digit.is_ascii_digit() => None,
        other => return Err(format!("invalid -size type `{other}'")),
    };
    let digits = if unit.is_some() {
        text.get(..text.len().saturating_sub(1)).unwrap_or_default()
    } else {
        text
    };
    let (order, digits) = match digits.as_bytes().first() {
        Some(b'+') => (
            std::cmp::Ordering::Greater,
            digits.get(1..).unwrap_or_default(),
        ),
        Some(b'-') => (
            std::cmp::Ordering::Less,
            digits.get(1..).unwrap_or_default(),
        ),
        _ => (std::cmp::Ordering::Equal, digits),
    };
    // What C's strtoumax takes: blanks, then one `+`, then digits.
    let number = digits.trim_start();
    let number = number.strip_prefix('+').unwrap_or(number);
    match number.parse::<u64>() {
        Ok(count) if number.bytes().all(|byte| byte.is_ascii_digit()) => {
            Ok(Expr::Size(order, count, unit.unwrap_or(512)))
        }
        _ => Err(format!("Invalid argument `{text}' to -size")),
    }
}

/// Give each `-newer` the modified time its reference was found to have.
fn set_times(expr: &mut Expr, times: &BTreeMap<String, Option<i64>>) {
    match expr {
        Expr::Newer(reference, time) => *time = times.get(reference).copied().flatten(),
        Expr::Not(inner) => set_times(inner, times),
        Expr::And(a, b) | Expr::Or(a, b) => {
            set_times(a, times);
            set_times(b, times);
        }
        _ => {}
    }
}

struct Visit {
    shown: String,
    kind: EntryKind,
    size: u64,
    modified: Option<i64>,
    empty: bool,
}

/// What evaluating an expression asked of the walk beyond its truth.
#[derive(Default)]
struct Asked {
    prune: bool,
    quit: bool,
}

/// Evaluate the expression on one file: whether it is true, and what it printed.
fn evaluate(expr: &Expr, visit: &Visit, out: &mut Vec<u8>, asked: &mut Asked) -> bool {
    match expr {
        Expr::True => true,
        Expr::Name(pattern, nocase) => {
            let base = if visit.shown == "/" {
                "/"
            } else {
                basename(&visit.shown)
            };
            compile(pattern).matches(
                base,
                crate::machine::pattern::MatchOptions {
                    nocase: *nocase,
                    ..Default::default()
                },
            )
        }
        Expr::Path(pattern, nocase) => compile(pattern).matches(
            &visit.shown,
            crate::machine::pattern::MatchOptions {
                nocase: *nocase,
                ..Default::default()
            },
        ),
        Expr::Type(kind) => match kind {
            'f' => visit.kind == EntryKind::File,
            'd' => visit.kind == EntryKind::Directory,
            _ => false,
        },
        Expr::Empty => visit.empty,
        Expr::Print(zero) => {
            out.extend_from_slice(visit.shown.as_bytes());
            out.push(if *zero { 0 } else { b'\n' });
            true
        }
        Expr::Prune => {
            asked.prune = true;
            true
        }
        Expr::Quit => {
            asked.quit = true;
            true
        }
        Expr::Size(order, count, unit) => visit.size.div_ceil(*unit).cmp(count) == *order,
        // A time the host does not keep is neither newer nor older, as `test -nt` reads it.
        Expr::Newer(_, reference) => {
            matches!((visit.modified, reference), (Some(mine), Some(theirs)) if mine > *theirs)
        }
        Expr::Not(inner) => !evaluate(inner, visit, out, asked),
        Expr::And(a, b) => evaluate(a, visit, out, asked) && evaluate(b, visit, out, asked),
        Expr::Or(a, b) => evaluate(a, visit, out, asked) || evaluate(b, visit, out, asked),
    }
}

fn compile(pattern: &str) -> crate::machine::pattern::Pattern {
    let chars: Vec<(char, bool)> = pattern.chars().map(|c| (c, false)).collect();
    crate::machine::pattern::Pattern::compile(&chars, false)
}

/// One index-servable predicate extracted by [`parse_find_host`].
#[derive(Debug, PartialEq, Eq)]
pub struct FindHostTest {
    pub token: &'static str,
    pub reads: &'static str,
    pub value: String,
    pub nocase: bool,
}

/// Result of parsing `find` words for an indexed host, sharing `FindParser`.
#[derive(Debug, PartialEq, Eq)]
pub enum FindHostParse {
    /// Hand back to the shell library (misuse, `--help`/`--version`, or unsupported predicate).
    HandBack,
    /// Valid `find` expression that uses a predicate/operator the index cannot serve.
    Walk {
        starts: Vec<String>,
        token: &'static str,
    },
    /// Flat conjunction of index-servable predicates with depth bounds.
    Parsed {
        starts: Vec<String>,
        mindepth: usize,
        maxdepth: Option<usize>,
        tests: Vec<FindHostTest>,
    },
}

struct FindSplit {
    starts: Vec<String>,
    tokens: Vec<String>,
    min_depth: usize,
    max_depth: Option<usize>,
}

fn split_find_args(args: &[String]) -> Result<FindSplit, String> {
    let split = args
        .iter()
        .position(|a| a.starts_with('-') && a.len() > 1 || a == "!" || a == "(")
        .unwrap_or(args.len());
    let mut starts: Vec<String> = args.get(..split).unwrap_or_default().to_vec();
    let mut tokens: Vec<String> = args.get(split..).unwrap_or_default().to_vec();
    if starts.is_empty() {
        starts.push(".".to_owned());
    }
    let mut max_depth: Option<usize> = None;
    let mut min_depth = 0usize;
    let mut index = 0usize;
    while index < tokens.len() {
        let token = tokens.get(index).cloned().unwrap_or_default();
        if token == "-maxdepth" || token == "-mindepth" {
            let value = tokens
                .get(index.saturating_add(1))
                .cloned()
                .unwrap_or_default();
            let Ok(number) = value.parse::<usize>() else {
                return Err(format!(
                    "Expected a positive decimal integer argument to {token}, but got ‘{value}’"
                ));
            };
            if token == "-maxdepth" {
                max_depth = Some(number);
            } else {
                min_depth = number;
            }
            tokens.drain(index..index.saturating_add(2).min(tokens.len()));
            continue;
        }
        index = index.saturating_add(1);
    }
    Ok(FindSplit {
        starts,
        tokens,
        min_depth,
        max_depth,
    })
}

fn flatten_find_expr(
    expr: &Expr,
    is_rightmost: bool,
    out: &mut Vec<FindHostTest>,
) -> Result<(), &'static str> {
    match expr {
        Expr::True => Ok(()),
        Expr::Name(value, nocase) => {
            out.push(FindHostTest {
                token: if *nocase { "-iname" } else { "-name" },
                reads: "name",
                value: value.clone(),
                nocase: *nocase,
            });
            Ok(())
        }
        Expr::Path(value, nocase) => {
            out.push(FindHostTest {
                token: if *nocase { "-ipath" } else { "-path" },
                reads: "path",
                value: value.clone(),
                nocase: *nocase,
            });
            Ok(())
        }
        Expr::Type(kind @ ('f' | 'd')) => {
            out.push(FindHostTest {
                token: "-type",
                reads: "type",
                value: kind.to_string(),
                nocase: false,
            });
            Ok(())
        }
        Expr::Type(_) => Err("-type"),
        Expr::Print(false) if is_rightmost => Ok(()),
        Expr::Print(false) => Err("-print"),
        Expr::Print(true) => Err("-print0"),
        Expr::Empty => Err("-empty"),
        Expr::Prune => Err("-prune"),
        Expr::Quit => Err("-quit"),
        Expr::Size(..) => Err("-size"),
        Expr::Newer(..) => Err("-newer"),
        Expr::Or(..) => Err("-o"),
        Expr::Not(inner) if matches!(inner.as_ref(), Expr::True) => Err("-false"),
        Expr::Not(_) => Err("!"),
        Expr::And(left, right) => {
            flatten_find_expr(left, false, out)?;
            flatten_find_expr(right, is_rightmost, out)
        }
    }
}

/// Parse `args` as `find` using `FindParser`, classifying the result for an indexed host.
pub fn parse_find_host(args: &[String]) -> FindHostParse {
    let Ok(FindSplit {
        starts,
        tokens,
        min_depth,
        max_depth,
    }) = split_find_args(args)
    else {
        return FindHostParse::HandBack;
    };
    let mut parser = FindParser {
        tokens: &tokens,
        pos: 0,
        has_action: false,
        depth_first: false,
        needs_stat: false,
        references: Vec::new(),
        stray: None,
        asked: None,
    };
    let expr = if tokens.is_empty() {
        Expr::True
    } else {
        match parser.or() {
            Ok(expr) if parser.pos >= tokens.len() => expr,
            _ => return FindHostParse::HandBack,
        }
    };
    if parser.asked.is_some() {
        return FindHostParse::HandBack;
    }
    if parser.depth_first {
        return FindHostParse::Walk {
            starts,
            token: "-depth",
        };
    }
    let mut tests = Vec::new();
    match flatten_find_expr(&expr, true, &mut tests) {
        Ok(()) => FindHostParse::Parsed {
            starts,
            mindepth: min_depth,
            maxdepth: max_depth,
            tests,
        },
        Err(token) => FindHostParse::Walk { starts, token },
    }
}

pub async fn find(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let FindSplit {
        starts,
        tokens,
        min_depth,
        max_depth,
    } = match split_find_args(args) {
        Ok(split) => split,
        Err(message) => {
            prog.err(&message).await?;
            return Ok(1);
        }
    };
    let mut parser = FindParser {
        tokens: &tokens,
        pos: 0,
        has_action: false,
        depth_first: false,
        needs_stat: false,
        references: Vec::new(),
        stray: None,
        asked: None,
    };
    let mut expr = if tokens.is_empty() {
        Expr::True
    } else {
        match parser.or() {
            Ok(expr) if parser.pos >= tokens.len() => expr,
            Ok(_) => {
                prog.err(&format!(
                    "paths must precede expression: `{}'",
                    tokens.get(parser.pos).cloned().unwrap_or_default()
                ))
                .await?;
                return Ok(1);
            }
            Err(_) if parser.asked.is_some() => {
                let asked = parser.asked.take().unwrap_or(Misuse::Help);
                return answer(prog, &asked).await;
            }
            Err(message) => {
                prog.err(&message).await?;
                // GNU suspects an unquoted pattern only when the stray word names an entry.
                if let Some((predicate, word)) = parser.stray.take()
                    && prog.stat(&word).await?.is_some()
                {
                    prog.err(&format!(
                        "possible unquoted pattern after predicate `{predicate}'?"
                    ))
                    .await?;
                }
                return Ok(1);
            }
        }
    };
    let mut times = BTreeMap::new();
    for reference in &parser.references {
        let Some(entry) = prog.stat_entry(reference).await? else {
            prog.err(&format!("‘{reference}’: No such file or directory"))
                .await?;
            return Ok(1);
        };
        times.insert(reference.clone(), entry.modified);
    }
    set_times(&mut expr, &times);
    let expr = if parser.has_action {
        expr
    } else {
        Expr::And(Box::new(expr), Box::new(Expr::Print(false)))
    };
    let walk = Walk {
        max_depth,
        min_depth,
        depth_first: parser.depth_first,
        needs_stat: parser.needs_stat,
    };
    let mut status = 0;
    for start in starts {
        let Some(entry) = prog.stat_entry(&start).await? else {
            prog.err(&format!("‘{start}’: No such file or directory"))
                .await?;
            status = 1;
            continue;
        };
        let visit = Visit {
            shown: start.clone(),
            kind: entry.mode.kind,
            size: entry.size,
            modified: entry.modified,
            empty: false,
        };
        if walk.run(prog, &expr, visit).await? {
            break;
        }
    }
    Ok(status)
}

/// How `find` walks each start point.
struct Walk {
    max_depth: Option<usize>,
    min_depth: usize,
    /// `-depth`: each directory is judged after what it holds.
    depth_first: bool,
    needs_stat: bool,
}

impl Walk {
    /// Walk one start point depth-first, entries in the order the host lists them; whether
    /// `-quit` ended the walk.
    async fn run(&self, prog: &mut Prog<'_>, expr: &Expr, start: Visit) -> Result<bool, Flow> {
        // Each visit, its depth, and whether what it holds is already on the stack.
        let mut stack: Vec<(Visit, usize, bool)> = vec![(start, 0, false)];
        while let Some((mut visit, depth, expanded)) = stack.pop() {
            let mut children = None;
            if !expanded {
                if visit.kind == EntryKind::Directory
                    && self.max_depth.is_none_or(|max| depth < max)
                {
                    children = list(prog, &visit.shown).await?.ok();
                }
                visit.empty = match visit.kind {
                    EntryKind::File => visit.size == 0,
                    EntryKind::Directory => match &children {
                        Some(entries) => entries.is_empty(),
                        None => match list(prog, &visit.shown).await? {
                            Ok(entries) => entries.is_empty(),
                            Err(_) => false,
                        },
                    },
                };
                if self.depth_first {
                    let shown = visit.shown.clone();
                    stack.push((visit, depth, true));
                    let entries = children.unwrap_or_default();
                    self.push(prog, &mut stack, &shown, entries, depth).await?;
                    continue;
                }
            }
            let mut out = Vec::new();
            let mut asked = Asked::default();
            if depth >= self.min_depth {
                evaluate(expr, &visit, &mut out, &mut asked);
            }
            prog.out(&out).await?;
            if asked.quit {
                return Ok(true);
            }
            if asked.prune {
                continue;
            }
            if let Some(entries) = children {
                self.push(prog, &mut stack, &visit.shown, entries, depth)
                    .await?;
            }
        }
        Ok(false)
    }

    /// Put a directory's entries on the stack, the first to be popped first.
    async fn push(
        &self,
        prog: &mut Prog<'_>,
        stack: &mut Vec<(Visit, usize, bool)>,
        parent: &str,
        entries: Vec<Entry>,
        depth: usize,
    ) -> Result<(), Flow> {
        for entry in entries.into_iter().rev() {
            let shown = join(parent, &entry.name);
            let (size, modified) = if entry.kind == EntryKind::File || self.needs_stat {
                prog.stat_entry(&shown)
                    .await?
                    .map_or((0, None), |found| (found.size, found.modified))
            } else {
                (0, None)
            };
            let visit = Visit {
                shown,
                kind: entry.kind,
                size,
                modified,
                empty: false,
            };
            stack.push((visit, depth.saturating_add(1), false));
        }
        Ok(())
    }
}

// ---------------------------------------------------------------------------
// cp and mv
// ---------------------------------------------------------------------------

/// The words `--update` takes; `all` and `older` copy as a plain `cp` does here.
const UPDATE: &[&[&str]] = &[&["all"], &["none"], &["none-fail"], &["older"]];

/// `-f`, `-p`, `-P`, `-L`, `-d` and `-u` are taken and change nothing here.
pub(super) const CP: Forms = Forms {
    flags: "rRanvfipPLdu",
    valued: "t",
    long: &[
        long("archive", 'a', false),
        unserved("attributes-only"),
        unserved("backup"),
        unserved("copy-contents"),
        unserved("debug"),
        long("dereference", 'L', false),
        long("force", 'f', false),
        long("interactive", 'i', false),
        unserved("link"),
        long("no-clobber", 'n', false),
        long("no-dereference", 'P', false),
        unserved("no-preserve"),
        unserved("no-target-directory"),
        unserved("one-file-system"),
        unserved("parents"),
        unserved("keep-directory-symlink"),
        optional("preserve", 'p'),
        long("recursive", 'r', false),
        unserved("remove-destination"),
        unserved("sparse"),
        unserved("reflink"),
        unserved("strip-trailing-slashes"),
        unserved("suffix"),
        unserved("symbolic-link"),
        long("target-directory", 't', true),
        optional("update", 'u'),
        long("verbose", 'v', false),
        unserved("context"),
    ],
    unserved: "Tl",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

/// `-u` is taken and changes nothing here.
pub(super) const MV: Forms = Forms {
    flags: "fnuvi",
    valued: "t",
    long: &[
        unserved("backup"),
        unserved("context"),
        unserved("debug"),
        unserved("exchange"),
        long("force", 'f', false),
        long("interactive", 'i', false),
        long("no-clobber", 'n', false),
        unserved("no-copy"),
        unserved("no-target-directory"),
        unserved("strip-trailing-slashes"),
        unserved("suffix"),
        long("target-directory", 't', true),
        optional("update", 'u'),
        long("verbose", 'v', false),
    ],
    unserved: "T",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

async fn copy_or_move(prog: &mut Prog<'_>, args: &[String], moving: bool) -> Result<i32, Flow> {
    let forms = if moving { &MV } else { &CP };
    let (options, operands) = match getopt(args, forms) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, forms, error).await,
    };
    let mut recursive = false;
    let mut no_clobber = false;
    let mut interactive = false;
    let mut refuse_existing = false;
    let mut verbose = false;
    let mut target_dir: Option<String> = None;
    for (flag, value) in options {
        match flag {
            'r' | 'R' | 'a' => recursive = true,
            'n' => (no_clobber, interactive) = (true, false),
            'i' => (no_clobber, interactive) = (false, true),
            'f' if moving => (no_clobber, interactive) = (false, false),
            'v' => verbose = true,
            't' => target_dir = Some(value),
            'u' if !value.is_empty() => match argument("update", &value, UPDATE) {
                Ok("none") => no_clobber = true,
                Ok("none-fail") => (no_clobber, refuse_existing) = (true, true),
                Ok(_) => {}
                Err(error) => return usage(prog, &error.text(), ARGUMENT_STATUS).await,
            },
            _ => {}
        }
    }
    let (sources, destination) = match target_dir {
        Some(dir) => {
            // An empty name is no directory; resolved, it would name the working directory.
            let reason = if dir.is_empty() {
                Some(HostError::NotFound)
            } else {
                match lookup(prog, &dir).await? {
                    Ok(Some((EntryKind::Directory, _))) => None,
                    Ok(Some(_)) => Some(HostError::NotADirectory),
                    Ok(None) => Some(HostError::NotFound),
                    Err(error) => Some(error),
                }
            };
            if let Some(reason) = reason {
                prog.err(&format!("target directory '{dir}': {}", describe(reason)))
                    .await?;
                return Ok(1);
            }
            (operands.clone(), dir)
        }
        None => {
            if operands.is_empty() {
                prog.err("missing file operand").await?;
                let name = prog.name.clone();
                prog.sh
                    .error_text(&format!("Try '{name} --help' for more information.\n"))
                    .await?;
                return Ok(1);
            }
            if operands.len() == 1 {
                let only = operands.first().cloned().unwrap_or_default();
                prog.err(&format!("missing destination file operand after '{only}'"))
                    .await?;
                let name = prog.name.clone();
                prog.sh
                    .error_text(&format!("Try '{name} --help' for more information.\n"))
                    .await?;
                return Ok(1);
            }
            let mut sources = operands.clone();
            let destination = sources.pop().unwrap_or_default();
            (sources, destination)
        }
    };
    // An empty destination names no file; resolved, it would name the working directory.
    let destination_kind = if destination.is_empty() {
        None
    } else {
        match lookup(prog, &destination).await? {
            Ok(found) => found.map(|(kind, _)| kind),
            Err(error) => {
                prog.err(&format!("cannot stat '{destination}': {}", describe(error)))
                    .await?;
                return Ok(1);
            }
        }
    };
    let into_dir = destination_kind == Some(EntryKind::Directory);
    // A name ending in `/` names a directory, so a file there is not looked through.
    if destination.ends_with('/') && destination_kind == Some(EntryKind::File) {
        let reason = describe(HostError::NotADirectory);
        prog.err(&format!("cannot stat '{destination}': {reason}"))
            .await?;
        return Ok(1);
    }
    if sources.len() > 1 && !into_dir {
        let message = match destination_kind {
            None => format!("target '{destination}': No such file or directory"),
            Some(_) => format!(
                "target '{destination}': {}",
                describe(HostError::NotADirectory)
            ),
        };
        prog.err(&message).await?;
        return Ok(1);
    }
    let mut status = 0;
    for source in sources {
        let target = if into_dir {
            join(&destination, basename(&source))
        } else {
            destination.clone()
        };
        if moving && (dot_or_dot_dot(&source).is_some() || prog.abs(&source) == "/") {
            prog.err(&format!(
                "cannot move '{source}' to '{target}': {}",
                describe(HostError::Busy)
            ))
            .await?;
            status = 1;
            continue;
        }
        let found = if source.is_empty() {
            None
        } else {
            prog.stat(&source).await?
        };
        let Some((kind, _, _)) = found else {
            prog.err(&format!(
                "cannot stat '{}': {}",
                source,
                describe(HostError::NotFound)
            ))
            .await?;
            status = 1;
            continue;
        };
        if kind == EntryKind::Directory && !moving && !recursive {
            prog.err(&format!("-r not specified; omitting directory '{source}'"))
                .await?;
            status = 1;
            continue;
        }
        let occupant = if target.is_empty() {
            None
        } else {
            match lookup(prog, &target).await? {
                Ok(found) => found.map(|(kind, _)| kind),
                Err(error) => {
                    prog.err(&format!("cannot stat '{target}': {}", describe(error)))
                        .await?;
                    status = 1;
                    continue;
                }
            }
        };
        // `-n` passes over an occupant quietly, save a directory over a file under `cp`.
        let dir_over_file =
            !moving && kind == EntryKind::Directory && occupant == Some(EntryKind::File);
        let quiet = no_clobber && !dir_over_file;
        if quiet && (occupant.is_some() || (moving && target.is_empty())) {
            if refuse_existing {
                prog.err(&format!("not replacing '{target}'")).await?;
                status = 1;
            }
            continue;
        }
        if target.ends_with('/') && occupant.is_none() && kind == EntryKind::File {
            let reason = describe(HostError::NotADirectory);
            let message = if moving {
                format!("cannot move '{source}' to '{target}': {reason}")
            } else {
                format!("cannot create regular file '{target}': {reason}")
            };
            prog.err(&message).await?;
            status = 1;
            continue;
        }
        let refused = match occupant {
            Some(occupant) => clash(prog, &source, kind, &target, occupant, moving).await?,
            None => None,
        };
        let refused = match refused {
            Some(message) => Some(message),
            None => refused_target(prog, &source, kind, &target, moving),
        };
        if let Some(message) = refused {
            prog.err(&message).await?;
            status = 1;
            continue;
        }
        let (from, to) = (prog.abs(&source), prog.abs(&target));
        if from == to {
            prog.err(&format!("'{source}' and '{target}' are the same file"))
                .await?;
            status = 1;
            continue;
        }
        if interactive && !moving && occupant == Some(EntryKind::Directory) {
            if !merge(prog, source, target).await? {
                status = 1;
            }
            continue;
        }
        if interactive && occupant.is_some() {
            let question = format!("{}: overwrite '{target}'? ", prog.name);
            if !confirm(prog, &question).await? {
                status = 1;
                continue;
            }
        }
        // A replacement was accepted only of a file seen at the target; any other occupant is refused.
        let replace = kind == EntryKind::File && occupant == Some(EntryKind::File);
        let request = if moving {
            Request::Move { from, to, replace }
        } else {
            Request::Copy {
                from,
                to,
                recursive: kind == EntryKind::Directory,
                replace,
            }
        };
        match done_or(prog, request).await? {
            Ok(()) => {
                if verbose {
                    let line = if moving {
                        format!("renamed '{source}' -> '{target}'\n")
                    } else {
                        format!("'{source}' -> '{target}'\n")
                    };
                    prog.out(line.as_bytes()).await?;
                }
            }
            Err(error) => {
                let verb = if moving {
                    "cannot move"
                } else {
                    "cannot create regular file"
                };
                let message = if moving {
                    format!("{verb} '{}' to '{}': {}", source, target, describe(error))
                } else {
                    format!("{verb} '{}': {}", target, describe(error))
                };
                prog.err(&message).await?;
                status = 1;
            }
        }
    }
    Ok(status)
}

/// GNU's words for a target no transfer may reach whatever stands there: an empty name, which
/// would resolve to the working directory, and a directory's own subtree.
fn refused_target(
    prog: &Prog<'_>,
    source: &str,
    kind: EntryKind,
    target: &str,
    moving: bool,
) -> Option<String> {
    let directory = kind == EntryKind::Directory;
    if target.is_empty() {
        let busy = describe(HostError::Busy);
        let missing = describe(HostError::NotFound);
        return Some(match (moving, directory) {
            (true, true) => format!("cannot move '{source}' to '': {busy}"),
            (true, false) => format!("cannot overwrite directory '' with non-directory '{source}'"),
            (false, true) => format!("cannot create directory '': {missing}"),
            (false, false) => format!("cannot create regular file '': {missing}"),
        });
    }
    let (from, to) = (prog.abs(source), prog.abs(target));
    let inside = format!("{}/", from.trim_end_matches('/'));
    if !directory || from == to || !to.starts_with(&inside) {
        return None;
    }
    Some(if moving {
        format!("cannot move '{source}' to a subdirectory of itself, '{target}'")
    } else {
        format!("cannot copy a directory, '{source}', into itself, '{target}'")
    })
}

/// GNU's words for a target whose occupant this transfer may not replace: a directory and a
/// file never replace one another, and a moved directory replaces only an empty one.
async fn clash(
    prog: &mut Prog<'_>,
    source: &str,
    kind: EntryKind,
    target: &str,
    occupant: EntryKind,
    moving: bool,
) -> Result<Option<String>, Flow> {
    Ok(match (kind, occupant) {
        (EntryKind::Directory, EntryKind::File) => Some(format!(
            "cannot overwrite non-directory '{target}' with directory '{source}'"
        )),
        (EntryKind::File, EntryKind::Directory) => Some(format!(
            "cannot overwrite directory '{target}' with non-directory '{source}'"
        )),
        (EntryKind::Directory, EntryKind::Directory) if moving => {
            let absolute = prog.abs(target);
            sync_path(prog.sh, &absolute).await?;
            match list_page(prog.sh, &absolute, None).await? {
                Ok((entries, _)) if entries.is_empty() => None,
                Ok(_) => Some(HostError::NotEmpty),
                Err(error) => Some(error),
            }
            .map(|reason| format!("cannot overwrite '{target}': {}", describe(reason)))
        }
        _ => None,
    })
}

/// `cp -ri` onto a directory that exists: copy each entry into it, asking before a file that
/// exists there is replaced, as GNU cp merges. False when any entry was kept or failed.
fn merge<'a, 's: 'a>(
    prog: &'a mut Prog<'s>,
    source: String,
    target: String,
) -> crate::machine::io::Task<'a, Result<bool, Flow>> {
    Box::pin(async move {
        let entries = match list(prog, &source).await? {
            Ok(entries) => entries,
            Err(error) => {
                prog.err(&format!("cannot access '{source}': {}", describe(error)))
                    .await?;
                return Ok(false);
            }
        };
        let mut whole = true;
        for entry in entries {
            let (from, to) = (join(&source, &entry.name), join(&target, &entry.name));
            let occupant = match lookup(prog, &to).await? {
                Ok(found) => found.map(|(kind, _)| kind),
                Err(error) => {
                    prog.err(&format!("cannot stat '{to}': {}", describe(error)))
                        .await?;
                    whole = false;
                    continue;
                }
            };
            let refused = match occupant {
                Some(occupant) => clash(prog, &from, entry.kind, &to, occupant, false).await?,
                None => None,
            };
            if let Some(message) = refused {
                prog.err(&message).await?;
                whole = false;
                continue;
            }
            match (entry.kind, occupant) {
                (EntryKind::Directory, Some(_)) => whole &= merge(prog, from, to).await?,
                (_, Some(_)) if !confirm(prog, &format!("cp: overwrite '{to}'? ")).await? => {
                    whole = false;
                }
                _ => {
                    let request = Request::Copy {
                        from: prog.abs(&from),
                        to: prog.abs(&to),
                        recursive: entry.kind == EntryKind::Directory,
                        replace: occupant.is_some(),
                    };
                    if let Err(error) = done_or(prog, request).await? {
                        prog.err(&format!(
                            "cannot create regular file '{to}': {}",
                            describe(error)
                        ))
                        .await?;
                        whole = false;
                    }
                }
            }
        }
        Ok(whole)
    })
}

pub async fn cp(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    copy_or_move(prog, args, false).await
}

pub async fn mv(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    copy_or_move(prog, args, true).await
}

// ---------------------------------------------------------------------------
// rm, mkdir, touch
// ---------------------------------------------------------------------------

/// When `rm` asks before it removes: never, before each entry (`-i`), or once (`-I`).
#[derive(Clone, Copy, PartialEq, Eq)]
enum Ask {
    Never,
    Always,
    Once,
}

/// What an interactive walk did with one entry and what lies beneath it.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Walked {
    Removed,
    /// Kept because a question about it was declined.
    Kept,
    /// Kept because descent into it, or into a directory beneath it, was declined: GNU rm asks
    /// about no directory above it.
    Skipped,
    Failed,
}

/// `--interactive[=WHEN]` stands for no short letter, so it reads as `W`.
pub(super) const RM: Forms = Forms {
    flags: "dfirvIR",
    valued: "",
    long: &[
        long("dir", 'd', false),
        long("force", 'f', false),
        optional("interactive", 'W'),
        unserved("one-file-system"),
        unserved("no-preserve-root"),
        unserved("preserve-root"),
        long("recursive", 'r', false),
        long("verbose", 'v', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

pub async fn rm(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &RM) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &RM, error).await,
    };
    let (mut force, mut recursive, mut verbose, mut empty_dirs) = (false, false, false, false);
    let mut ask = Ask::Never;
    for (flag, value) in options {
        match flag {
            'f' => (force, ask) = (true, Ask::Never),
            'r' | 'R' => recursive = true,
            'v' => verbose = true,
            'd' => empty_dirs = true,
            'i' => (force, ask) = (false, Ask::Always),
            'I' => (force, ask) = (false, Ask::Once),
            _ => match value.as_str() {
                "" | "always" | "yes" => (force, ask) = (false, Ask::Always),
                "once" => (force, ask) = (false, Ask::Once),
                "never" | "no" | "none" => ask = Ask::Never,
                _ => {
                    let message = format!("invalid argument '{value}' for '--interactive'");
                    return usage(prog, &message, 1).await;
                }
            },
        }
    }
    if operands.is_empty() {
        if force {
            return Ok(0);
        }
        prog.err("missing operand").await?;
        prog.sh
            .error_text("Try 'rm --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    if ask == Ask::Once && (recursive || operands.len() > 3) {
        let count = operands.len();
        let plural = if count == 1 { "" } else { "s" };
        let how = if recursive { " recursively" } else { "" };
        if !confirm(prog, &format!("rm: remove {count} argument{plural}{how}? ")).await? {
            return Ok(0);
        }
    }
    let mut status = 0;
    for operand in operands {
        // An empty operand names no file; resolved, it would name the working directory.
        if operand.is_empty() {
            if !force {
                prog.err("cannot remove '': No such file or directory")
                    .await?;
                status = 1;
            }
            continue;
        }
        if let Some(shown) = dot_or_dot_dot(&operand) {
            prog.err(&format!(
                "refusing to remove '.' or '..' directory: skipping '{shown}'"
            ))
            .await?;
            status = 1;
            continue;
        }
        if recursive && prog.abs(&operand) == "/" {
            let shown = if operand == "//" {
                "'//' (same as '/')".to_owned()
            } else if operand.bytes().all(|byte| byte == b'/') {
                "'/'".to_owned()
            } else {
                format!("'{operand}' (same as '/')")
            };
            prog.err(&format!(
                "it is dangerous to operate recursively on {shown}"
            ))
            .await?;
            prog.err("use --no-preserve-root to override this failsafe")
                .await?;
            status = 1;
            continue;
        }
        let (kind, size) = match lookup(prog, &operand).await? {
            Ok(Some(found)) => found,
            Ok(None) => {
                if !force {
                    prog.err(&format!(
                        "cannot remove '{}': {}",
                        operand,
                        describe(HostError::NotFound)
                    ))
                    .await?;
                    status = 1;
                }
                continue;
            }
            Err(error) => {
                prog.err(&format!("cannot remove '{}': {}", operand, describe(error)))
                    .await?;
                status = 1;
                continue;
            }
        };
        if kind == EntryKind::Directory && recursive && ask == Ask::Always {
            if walk(prog, operand, verbose).await? == Walked::Failed {
                status = 1;
            }
            continue;
        }
        if kind == EntryKind::Directory && !recursive {
            let empty = matches!(list(prog, &operand).await?, Ok(entries) if entries.is_empty());
            if !(empty_dirs && empty) {
                prog.err(&format!("cannot remove '{operand}': Is a directory"))
                    .await?;
                status = 1;
                continue;
            }
        }
        if ask == Ask::Always && !confirm(prog, &prompt(&operand, kind, size)).await? {
            continue;
        }
        if remove(prog, &operand, kind, recursive, verbose).await? == Walked::Failed {
            status = 1;
        }
    }
    Ok(status)
}

/// The operand as GNU rm names it when its last component is `.` or `..`: trailing slashes
/// cut to one. `None` for any other operand.
fn dot_or_dot_dot(operand: &str) -> Option<String> {
    let trimmed = operand.trim_end_matches('/');
    let last = trimmed.rsplit('/').next().unwrap_or(trimmed);
    if trimmed.is_empty() || (last != "." && last != "..") {
        return None;
    }
    Some(if trimmed.len() == operand.len() {
        operand.to_owned()
    } else {
        format!("{trimmed}/")
    })
}

/// The question `rm -i` asks before it removes one entry.
fn prompt(shown: &str, kind: EntryKind, size: u64) -> String {
    match kind {
        EntryKind::Directory => format!("rm: remove directory '{shown}'? "),
        EntryKind::File if size == 0 => format!("rm: remove regular empty file '{shown}'? "),
        EntryKind::File => format!("rm: remove regular file '{shown}'? "),
    }
}

/// Ask on standard error and read one line of standard input: yes when it begins with `y`.
async fn confirm(prog: &mut Prog<'_>, question: &str) -> Result<bool, Flow> {
    prog.sh.error_text(question).await?;
    let answer = crate::machine::read_answer(prog.sh, 0).await?;
    Ok(answer.is_some_and(|line| matches!(line.first(), Some(b'y' | b'Y'))))
}

/// Remove one entry, reporting it under `-v` and its failure on standard error.
async fn remove(
    prog: &mut Prog<'_>,
    shown: &str,
    kind: EntryKind,
    recursive: bool,
    verbose: bool,
) -> Result<Walked, Flow> {
    let path = prog.abs(shown);
    match done_or(prog, Request::Remove { path, recursive }).await? {
        Ok(()) => {
            if verbose {
                let line = if kind == EntryKind::Directory {
                    format!("removed directory '{shown}'\n")
                } else {
                    format!("removed '{shown}'\n")
                };
                prog.out(line.as_bytes()).await?;
            }
            Ok(Walked::Removed)
        }
        Err(error) => {
            prog.err(&format!("cannot remove '{}': {}", shown, describe(error)))
                .await?;
            Ok(Walked::Failed)
        }
    }
}

/// `rm -ri` on one directory: ask to descend, ask for each entry beneath it, then ask for the
/// directory itself, removing each entry alone so a kept child keeps its parent. A directory
/// with a child that failed, or one it was not let descend into, is not asked about, as GNU rm
/// skips it.
fn walk<'a, 's: 'a>(
    prog: &'a mut Prog<'s>,
    shown: String,
    verbose: bool,
) -> crate::machine::io::Task<'a, Result<Walked, Flow>> {
    Box::pin(async move {
        let entries = match list(prog, &shown).await? {
            Ok(entries) => entries,
            Err(error) => {
                prog.err(&format!("cannot remove '{}': {}", shown, describe(error)))
                    .await?;
                return Ok(Walked::Failed);
            }
        };
        if !entries.is_empty() {
            if !confirm(prog, &format!("rm: descend into directory '{shown}'? ")).await? {
                return Ok(Walked::Skipped);
            }
            let (mut failed, mut skipped) = (false, false);
            for entry in entries {
                let child = join(&shown, &entry.name);
                let walked = match entry.kind {
                    EntryKind::Directory => walk(prog, child, verbose).await?,
                    EntryKind::File => match lookup(prog, &child).await? {
                        Ok(found) => {
                            let size = found.map_or(0, |(_, size)| size);
                            if confirm(prog, &prompt(&child, EntryKind::File, size)).await? {
                                remove(prog, &child, EntryKind::File, false, verbose).await?
                            } else {
                                Walked::Kept
                            }
                        }
                        Err(error) => {
                            prog.err(&format!("cannot remove '{}': {}", child, describe(error)))
                                .await?;
                            Walked::Failed
                        }
                    },
                };
                failed |= walked == Walked::Failed;
                skipped |= walked == Walked::Skipped;
            }
            if failed {
                return Ok(Walked::Failed);
            }
            if skipped {
                return Ok(Walked::Skipped);
            }
        }
        if !confirm(prog, &prompt(&shown, EntryKind::Directory, 0)).await? {
            return Ok(Walked::Kept);
        }
        remove(prog, &shown, EntryKind::Directory, false, verbose).await
    })
}

/// `-m MODE` is taken and its mode is not applied: a directory here has no mode bits.
pub(super) const MKDIR: Forms = Forms {
    flags: "pv",
    valued: "m",
    long: &[
        long("mode", 'm', true),
        long("parents", 'p', false),
        long("verbose", 'v', false),
        unserved("context"),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

pub async fn mkdir(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &MKDIR) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &MKDIR, error).await,
    };
    // The mode is checked as `chmod` reads it and not applied: a directory here keeps none.
    if let Some((_, mode)) = options
        .iter()
        .find(|(flag, mode)| *flag == 'm' && effect(mode).is_none())
    {
        prog.err(&format!("invalid mode \u{2018}{mode}\u{2019}"))
            .await?;
        return Ok(1);
    }
    let parents = options.iter().any(|(flag, _)| *flag == 'p');
    let verbose = options.iter().any(|(flag, _)| *flag == 'v');
    if operands.is_empty() {
        prog.err("missing operand").await?;
        prog.sh
            .error_text("Try 'mkdir --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    let mut status = 0;
    for operand in operands {
        let path = prog.abs(&operand);
        match done_or(prog, Request::Mkdir { path, parents }).await? {
            Ok(()) => {
                if verbose {
                    prog.out(format!("mkdir: created directory '{operand}'\n").as_bytes())
                        .await?;
                }
            }
            Err(error) => {
                // GNU names the ancestor that is a file, where `-p` meets one.
                let shown = match error {
                    HostError::NotADirectory if parents => file_ancestor(prog, &operand)
                        .await?
                        .unwrap_or_else(|| operand.clone()),
                    _ => operand.clone(),
                };
                prog.err(&format!(
                    "cannot create directory ‘{}’: {}",
                    shown,
                    describe(error)
                ))
                .await?;
                status = 1;
            }
        }
    }
    Ok(status)
}

/// The first ancestor of `operand`, as written, that is a file.
async fn file_ancestor(prog: &mut Prog<'_>, operand: &str) -> Result<Option<String>, Flow> {
    for (index, _) in operand.match_indices('/') {
        let prefix = operand.get(..index).unwrap_or_default();
        if prefix.is_empty() {
            continue;
        }
        if let Ok(Some((EntryKind::File, _))) = lookup(prog, prefix).await? {
            return Ok(Some(prefix.to_owned()));
        }
    }
    Ok(None)
}

/// `rmdir`'s `--ignore-fail-on-non-empty`, which has no short form.
const IGNORE_NON_EMPTY: char = '\u{1}';

pub(super) const RMDIR: Forms = Forms {
    flags: "pv",
    valued: "",
    long: &[
        long("ignore-fail-on-non-empty", IGNORE_NON_EMPTY, false),
        long("parents", 'p', false),
        long("verbose", 'v', false),
    ],
    unserved: "",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

/// GNU `rmdir`: remove each empty directory, and under `-p` each ancestor named in turn.
pub async fn rmdir(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &RMDIR) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &RMDIR, error).await,
    };
    let has = |letter: char| options.iter().any(|(flag, _)| *flag == letter);
    let (parents, verbose, ignore) = (has('p'), has('v'), has(IGNORE_NON_EMPTY));
    if operands.is_empty() {
        return usage(prog, "missing operand", 1).await;
    }
    let mut status = 0;
    for operand in operands {
        let mut shown = operand.trim_end_matches('/').to_owned();
        if shown.is_empty() {
            shown = operand.clone();
        }
        let mut first = true;
        loop {
            let named = if first {
                operand.as_str()
            } else {
                shown.as_str()
            };
            if verbose {
                prog.out(format!("rmdir: removing directory, '{named}'\n").as_bytes())
                    .await?;
            }
            match remove_empty(prog, &shown).await? {
                Ok(()) => {}
                Err(HostError::NotEmpty) if ignore => break,
                Err(error) => {
                    let what = if first { "" } else { "directory " };
                    prog.err(&format!(
                        "failed to remove {what}'{named}': {}",
                        describe(error)
                    ))
                    .await?;
                    status = 1;
                    break;
                }
            }
            first = false;
            // `-p` removes `a/b/c`, then `a/b`, then `a`, as GNU cuts the last name each time.
            match shown.rfind('/') {
                Some(at) if parents && at > 0 => {
                    shown.truncate(at);
                    let kept = shown.trim_end_matches('/').len().max(1);
                    shown.truncate(kept);
                }
                // An absolute operand's last parent is the root, which GNU also tries.
                Some(0) if parents && shown.len() > 1 => shown.truncate(1),
                _ => break,
            }
        }
    }
    Ok(status)
}

/// Remove `path` when it is an empty directory, learned from one page of its listing.
async fn remove_empty(prog: &mut Prog<'_>, path: &str) -> Result<Result<(), HostError>, Flow> {
    // GNU's rmdir is refused `.` as invalid, and `..`, which holds the working directory, as full.
    match path.rsplit('/').next().unwrap_or(path) {
        "." => return Ok(Err(HostError::Invalid)),
        ".." => return Ok(Err(HostError::NotEmpty)),
        _ => {}
    }
    let absolute = prog.abs(path);
    if absolute == "/" {
        return Ok(Err(HostError::Busy));
    }
    match lookup(prog, path).await? {
        Err(error) => return Ok(Err(error)),
        Ok(None) => return Ok(Err(HostError::NotFound)),
        Ok(Some((EntryKind::File, _))) => return Ok(Err(HostError::NotADirectory)),
        Ok(Some((EntryKind::Directory, _))) => {}
    }
    sync_path(prog.sh, &absolute).await?;
    match list_page(prog.sh, &absolute, None).await? {
        Ok((entries, _)) if entries.is_empty() => {}
        Ok(_) => return Ok(Err(HostError::NotEmpty)),
        Err(error) => return Ok(Err(error)),
    }
    done_or(
        prog,
        Request::Remove {
            path: absolute,
            recursive: false,
        },
    )
    .await
}

/// `-a`, `-m`, `-f` and `-h` are taken and change nothing here: a file here keeps one time.
pub(super) const TOUCH: Forms = Forms {
    flags: "acfhm",
    valued: "",
    long: &[
        unserved("time"),
        long("no-create", 'c', false),
        unserved("date"),
        unserved("reference"),
        long("no-dereference", 'h', false),
    ],
    unserved: "drt",
    numbers: false,
    stops: false,
    attached: "",
    status: 1,
};

pub async fn touch(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let (options, operands) = match getopt(args, &TOUCH) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &TOUCH, error).await,
    };
    let no_create = options.iter().any(|(flag, _)| *flag == 'c');
    if operands.is_empty() {
        prog.err("missing file operand").await?;
        prog.sh
            .error_text("Try 'touch --help' for more information.\n")
            .await?;
        return Ok(1);
    }
    let mut status = 0;
    for operand in operands {
        if no_create && prog.stat(&operand).await?.is_none() {
            continue;
        }
        let path = prog.abs(&operand);
        if let Err(error) = done_or(prog, Request::Touch { path }).await? {
            prog.err(&format!("cannot touch '{}': {}", operand, describe(error)))
                .await?;
            status = 1;
        }
    }
    Ok(status)
}
