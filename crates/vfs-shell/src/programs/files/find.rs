//! GNU `find` expression parser, host-index bridge, and directory tree walker.

use super::*;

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
                    && matches!(prog.stat(&word).await?, Ok(Some(_)))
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
        let entry = match prog.stat_entry(reference).await? {
            Ok(Some(entry)) => entry,
            Ok(None) => {
                prog.err(&format!("‘{reference}’: {}", describe(HostError::NotFound)))
                    .await?;
                return Ok(1);
            }
            Err(error) => {
                prog.err(&format!("‘{reference}’: {}", describe(error)))
                    .await?;
                return Ok(1);
            }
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
        let entry = match prog.stat_entry(&start).await? {
            Ok(Some(entry)) => entry,
            Ok(None) => {
                prog.err(&format!("‘{start}’: {}", describe(HostError::NotFound)))
                    .await?;
                status = 1;
                continue;
            }
            Err(error) => {
                prog.err(&format!("‘{start}’: {}", describe(error))).await?;
                status = 1;
                continue;
            }
        };
        let visit = Visit {
            shown: start.clone(),
            kind: entry.mode.kind,
            size: entry.size,
            modified: entry.modified,
            empty: false,
        };
        if walk.run(prog, &expr, visit, &mut status).await? {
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
    async fn run(
        &self,
        prog: &mut Prog<'_>,
        expr: &Expr,
        start: Visit,
        status: &mut i32,
    ) -> Result<bool, Flow> {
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
                    self.push(prog, &mut stack, &shown, entries, depth, status)
                        .await?;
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
                self.push(prog, &mut stack, &visit.shown, entries, depth, status)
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
        status: &mut i32,
    ) -> Result<(), Flow> {
        let mut visits = Vec::with_capacity(entries.len());
        for entry in entries {
            let shown = join(parent, &entry.name);
            let (size, modified) = if entry.kind == EntryKind::File || self.needs_stat {
                match prog.stat_entry(&shown).await? {
                    Ok(Some(found)) => (found.size, found.modified),
                    Ok(None) => (0, None),
                    Err(error) => {
                        prog.err(&format!("‘{shown}’: {}", describe(error))).await?;
                        *status = 1;
                        continue;
                    }
                }
            } else {
                (0, None)
            };
            visits.push((
                Visit {
                    shown,
                    kind: entry.kind,
                    size,
                    modified,
                    empty: false,
                },
                depth.saturating_add(1),
                false,
            ));
        }
        stack.extend(visits.into_iter().rev());
        Ok(())
    }
}
