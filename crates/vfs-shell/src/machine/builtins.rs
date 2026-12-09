//! The builtins: every name bash itself runs, run here with no request
//! except where the builtin touches a file or a stream.

use std::collections::BTreeMap;

use super::exec::{
    self, Ctx, Expanded, Flow, Index, Status, absolute, assign_array, assign_element,
    assign_scalar, call_function, resolve_nameref, run_program, set_value, subscript, write_or_die,
};
use super::expand::{self, Mode, expand_single, split_read};
use super::files::FileReader;
use super::io;
use super::printf;
use super::quote;
use super::shell::{Fd, Options, SHOPT_DEFAULTS, Shell};
use super::vars::{self, AssocMap, Value, Var};
use super::{EntryKind, HostError, Reply, Request};
use crate::manuals::{self, Reads};
use crate::syntax::ast::{AssignValue, List};
use crate::syntax::is_name;

const BUILTINS: &[&str] = &[
    ":",
    ".",
    "[",
    "alias",
    "bg",
    "bind",
    "break",
    "builtin",
    "caller",
    "cd",
    "command",
    "compgen",
    "complete",
    "compopt",
    "continue",
    "declare",
    "dirs",
    "disown",
    "echo",
    "enable",
    "eval",
    "exec",
    "exit",
    "export",
    "false",
    "fc",
    "fg",
    "getopts",
    "hash",
    "help",
    "history",
    "jobs",
    "kill",
    "let",
    "local",
    "logout",
    "mapfile",
    "popd",
    "printf",
    "pushd",
    "pwd",
    "read",
    "readarray",
    "readonly",
    "return",
    "set",
    "shift",
    "shopt",
    "source",
    "suspend",
    "test",
    "times",
    "trap",
    "true",
    "type",
    "typeset",
    "ulimit",
    "umask",
    "unalias",
    "unset",
    "wait",
];

const SPECIAL: &[&str] = &[
    "break", ":", ".", "continue", "eval", "exec", "exit", "export", "readonly", "return", "set",
    "shift", "times", "trap", "unset",
];

const KEYWORDS: &[&str] = &[
    "if", "then", "else", "elif", "fi", "case", "esac", "for", "select", "while", "until", "do",
    "done", "in", "function", "time", "{", "}", "!", "[[", "]]", "coproc",
];

pub fn is_builtin(name: &str) -> bool {
    BUILTINS.contains(&name)
}

/// Every name of bash's builtins, in byte order.
pub fn builtin_names() -> &'static [&'static str] {
    BUILTINS
}

/// Whether `name` is a reserved word of bash.
pub fn is_keyword(name: &str) -> bool {
    KEYWORDS.contains(&name)
}

/// A builtin of the shell: one of bash's own, or a name the line's table runs.
/// Either is a command word the shell runs itself, at no path.
fn is_shell_builtin(sh: &Shell, name: &str) -> bool {
    is_builtin(name) || sh.programs.contains_key(name)
}

pub fn is_special(name: &str) -> bool {
    SPECIAL.contains(&name)
}

/// Write text to standard output.
async fn out(sh: &mut Shell, text: &str) -> Result<(), Flow> {
    write_or_die(sh, 1, text.as_bytes()).await.map(|_| ())
}

async fn err(sh: &mut Shell, name: &str, message: &str) -> Result<(), Flow> {
    let line = sh.lineno;
    sh.error_text(&format!("bash: line {line}: {name}: {message}\n"))
        .await?;
    Ok(())
}

pub async fn run(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    words: Vec<String>,
    args: Vec<Expanded>,
) -> Status {
    let rest: Vec<String> = words.iter().skip(1).cloned().collect();
    if manuals::reads(name) == Reads::Help && rest.first().is_some_and(|word| word == "--help") {
        let text = manuals::manual_of(sh, name).unwrap_or_default();
        out(sh, &text).await?;
        return Ok(2);
    }
    match name {
        ":" | "true" => Ok(0),
        "help" => help(sh, &rest).await,
        "false" => Ok(1),
        "echo" => echo(sh, &rest).await,
        "printf" => printf_builtin(sh, &rest).await,
        "read" => read(sh, &rest).await,
        "mapfile" | "readarray" => mapfile(ctx, sh, name, &rest).await,
        "cd" => cd(sh, &rest).await,
        "pwd" => {
            if options(sh, name, &PWD_OPTIONS, &rest).await?.is_none() {
                return Ok(2);
            }
            let cwd = sh.cwd.clone();
            out(sh, &format!("{cwd}\n")).await?;
            Ok(0)
        }
        "declare" | "typeset" | "local" | "export" | "readonly" => {
            declare(ctx, sh, name, args).await
        }
        "unset" => unset(sh, &rest).await,
        "shift" => shift(sh, &rest).await,
        "getopts" => getopts(sh, &rest).await,
        "set" => set(sh, &rest).await,
        "shopt" => shopt(sh, &rest).await,
        "let" => {
            if rest.is_empty() {
                err(sh, "let", "expression expected").await?;
                return Ok(1);
            }
            let mut last = 0;
            for expr in &rest {
                last = match expand::eval_arith(ctx, sh, expr).await {
                    Ok(value) => value,
                    Err(Flow::Discard(code)) => return Ok(code),
                    Err(flow) => return Err(flow),
                };
            }
            Ok(i32::from(last == 0))
        }
        "return" => {
            let status = match rest.first() {
                Some(text) => match parse_status(text) {
                    Some(code) => code,
                    None => {
                        err(sh, "return", &format!("{text}: numeric argument required")).await?;
                        2
                    }
                },
                None => sh.last_status,
            };
            if sh.function_depth == 0 {
                err(
                    sh,
                    "return",
                    "can only `return' from a function or sourced script",
                )
                .await?;
                return Ok(2);
            }
            Err(Flow::Return(status & 0xff))
        }
        "exit" => {
            if rest.len() > 1 {
                err(sh, "exit", "too many arguments").await?;
                return Err(Flow::Exit(1));
            }
            let status = match rest.first() {
                Some(text) => match parse_status(text) {
                    Some(code) => code,
                    None => {
                        err(sh, "exit", &format!("{text}: numeric argument required")).await?;
                        return Ok(2);
                    }
                },
                None => sh.last_status,
            };
            Err(Flow::Exit(status & 0xff))
        }
        "break" | "continue" => {
            if sh.loop_depth == 0 {
                err(
                    sh,
                    name,
                    "only meaningful in a `for', `while', or `until' loop",
                )
                .await?;
                return Ok(0);
            }
            let count = match rest.first() {
                Some(text) => match text.parse::<i64>() {
                    Ok(n) if n >= 1 => u32::try_from(n).unwrap_or(u32::MAX),
                    // Bash says the count is out of range, and leaves the loop as `break 1` would.
                    Ok(_) => {
                        err(sh, name, &format!("{text}: loop count out of range")).await?;
                        sh.break_status = Some(1);
                        return Err(Flow::Break(1));
                    }
                    Err(_) => {
                        err(sh, name, &format!("{text}: numeric argument required")).await?;
                        return Err(Flow::Exit(2));
                    }
                },
                None => 1,
            };
            let count = count.min(sh.loop_depth);
            Err(if name == "break" {
                Flow::Break(count)
            } else {
                Flow::Continue(count)
            })
        }
        "test" => super::test::test_builtin(sh, "test", &rest).await,
        "[" => {
            if rest.last().map(String::as_str) != Some("]") {
                err(sh, "[", "missing `]'").await?;
                return Ok(2);
            }
            let inner = rest.get(..rest.len().saturating_sub(1)).unwrap_or_default();
            super::test::test_builtin(sh, "[", inner).await
        }
        "type" => type_builtin(sh, &rest).await,
        "command" => command(ctx, sh, &rest).await,
        "builtin" => {
            let Some((_, rest)) = options(sh, name, &BUILTIN_OPTIONS, &rest).await? else {
                return Ok(2);
            };
            let Some(target) = rest.first().cloned() else {
                return Ok(0);
            };
            if !is_shell_builtin(sh, &target) {
                err(sh, "builtin", &format!("{target}: not a shell builtin")).await?;
                return Ok(1);
            }
            if !is_builtin(&target) {
                return run_program(ctx, sh, &target, rest.clone()).await;
            }
            let words: Vec<String> = rest.clone();
            let args = words.iter().map(|w| Expanded::Field(w.clone())).collect();
            Box::pin(run(ctx, sh, &target, words, args)).await
        }
        "wait" => wait(sh, &rest).await,
        "kill" => {
            err(sh, "kill", "signals are not supported").await?;
            Ok(1)
        }
        "hash" => Ok(
            if options(sh, name, &HASH_OPTIONS, &rest).await?.is_some() {
                0
            } else {
                2
            },
        ),
        "umask" => umask(sh, &rest).await,
        "times" => {
            if options(sh, name, &TIMES_OPTIONS, &rest).await?.is_none() {
                return Ok(2);
            }
            out(sh, "0m0.000s 0m0.000s\n0m0.000s 0m0.000s\n").await?;
            Ok(0)
        }
        "caller" => {
            let depth = rest.first().and_then(|t| t.parse::<usize>().ok());
            let frames = sh.frames.clone();
            match depth {
                None => match frames.last() {
                    Some((_, line)) => {
                        // A call from the top level has no file name, as bash's has none.
                        let file = if frames.len() > 1 { "bash" } else { "NULL" };
                        out(sh, &format!("{line} {file}\n")).await?;
                        Ok(0)
                    }
                    None => Ok(1),
                },
                Some(n) => {
                    let index = frames.len().checked_sub(n.saturating_add(1));
                    let caller = index
                        .and_then(|i| i.checked_sub(1))
                        .and_then(|i| frames.get(i));
                    // A frame called from the top level is not answered, as bash's `-c` has none.
                    match (index.and_then(|i| frames.get(i)), caller) {
                        (Some((_, line)), Some((caller, _))) => {
                            out(sh, &format!("{line} {caller} bash\n")).await?;
                            Ok(0)
                        }
                        _ => Ok(1),
                    }
                }
            }
        }
        "dirs" => dirs(sh, &rest).await,
        "pushd" => pushd(sh, &rest).await,
        "popd" => popd(sh, &rest).await,
        "enable" | "bind" | "complete" | "compgen" | "compopt" | "history" | "fc" | "ulimit"
        | "logout" => {
            err(sh, name, "not supported in this shell").await?;
            Ok(1)
        }
        _ => {
            let reason = crate::syntax::REFUSED
                .iter()
                .find(|(refused, _)| *refused == name)
                .map_or("not supported in this shell", |(_, reason)| reason);
            err(sh, name, &format!("refused: {reason}")).await?;
            Err(Flow::Exit(2))
        }
    }
}

/// `umask [-p] [-S] [MODE]`: set the shell's mask from an octal or symbolic MODE, or print it.
/// The mask is the shell's own: the file system gives each file its mode.
async fn umask(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, operands)) = options(sh, "umask", &UMASK_OPTIONS, args).await? else {
        return Ok(2);
    };
    let symbolic = flags.iter().any(|f| f == "-S");
    let Some(mode) = operands.first() else {
        let shown = shown_mask(sh.umask, symbolic);
        let text = match (flags.iter().any(|f| f == "-p"), symbolic) {
            (true, true) => format!("umask -S {shown}\n"),
            (true, false) => format!("umask {shown}\n"),
            _ => format!("{shown}\n"),
        };
        out(sh, &text).await?;
        return Ok(0);
    };
    let parsed = if mode.starts_with(|c: char| c.is_ascii_digit()) {
        u32::from_str_radix(mode, 8)
            .ok()
            .filter(|m| *m <= 0o7777)
            .map(|m| m & 0o777)
            .ok_or_else(|| format!("{mode}: octal number out of range"))
    } else {
        symbolic_mask(sh.umask, mode)
    };
    match parsed {
        Ok(mask) => {
            sh.umask = mask;
            // With -S bash prints the mask it set.
            if symbolic {
                out(sh, &format!("{}\n", shown_mask(mask, true))).await?;
            }
            Ok(0)
        }
        Err(message) => {
            err(sh, "umask", &message).await?;
            Ok(1)
        }
    }
}

/// The mask in octal, as `0022`, or symbolic, as `u=rwx,g=rx,o=rx`.
fn shown_mask(mask: u32, symbolic: bool) -> String {
    if !symbolic {
        return format!("{mask:04o}");
    }
    let perm = !mask & 0o777;
    let class = |shift: u32| {
        let bits = (perm >> shift) & 0o7;
        [(4, 'r'), (2, 'w'), (1, 'x')]
            .iter()
            .filter(|(bit, _)| bits & bit != 0)
            .map(|(_, c)| *c)
            .collect::<String>()
    };
    format!("u={},g={},o={}", class(6), class(3), class(0))
}

/// Apply a symbolic MODE such as `u=rwx,g-w` to the permissions a mask leaves, and give the
/// mask back; an unknown character is named in bash's words.
fn symbolic_mask(mask: u32, mode: &str) -> Result<u32, String> {
    let mut perm = !mask & 0o777;
    for clause in mode.split(',') {
        let mut chars = clause.chars().peekable();
        let mut who = 0u32;
        while let Some(c) = chars.peek().copied() {
            let bits = match c {
                'u' => 0o700,
                'g' => 0o070,
                'o' => 0o007,
                'a' => 0o777,
                _ => break,
            };
            who |= bits;
            chars.next();
        }
        if who == 0 {
            who = 0o777;
        }
        let mut applied = false;
        while let Some(op) = chars.next() {
            if !matches!(op, '+' | '-' | '=') {
                return Err(format!("`{op}': invalid symbolic mode operator"));
            }
            let mut bits = 0u32;
            while let Some(c) = chars.peek().copied() {
                bits |= match c {
                    'r' => 0o444,
                    'w' => 0o222,
                    'x' => 0o111,
                    '+' | '-' | '=' => break,
                    other => return Err(format!("`{other}': invalid symbolic mode character")),
                };
                chars.next();
            }
            let bits = bits & who;
            perm = match op {
                '+' => perm | bits,
                '-' => perm & !bits,
                _ => (perm & !who) | bits,
            };
            applied = true;
        }
        if !applied {
            return Err("`': invalid symbolic mode operator".to_owned());
        }
    }
    Ok(!perm & 0o777)
}

/// `help [-dms] [NAME]...`: the manual of each NAME, or with no NAME the names that have one.
async fn help(sh: &mut Shell, args: &[String]) -> Status {
    let mut short = false;
    let mut synopsis = false;
    let mut at = 0;
    while let Some(word) = args.get(at) {
        if word == "--" {
            at = at.saturating_add(1);
            break;
        }
        let Some(letters) = word.strip_prefix('-').filter(|l| !l.is_empty()) else {
            break;
        };
        if let Some(bad) = letters.chars().find(|c| !"dms".contains(*c)) {
            let shown = if letters.starts_with('-') {
                word.clone()
            } else {
                format!("-{bad}")
            };
            err(sh, "help", &format!("{shown}: invalid option")).await?;
            sh.error_text("help: usage: help [-dms] [NAME]...\n")
                .await?;
            return Ok(2);
        }
        short |= letters.contains('d');
        synopsis |= letters.contains('s');
        at = at.saturating_add(1);
    }
    let names = args.get(at..).unwrap_or_default();
    if names.is_empty() {
        let text = if short {
            manuals::listing_long(sh)
        } else {
            manuals::listing(sh)
        };
        out(sh, &text).await?;
        return Ok(0);
    }
    let mut matched = false;
    for name in names {
        let Some(manual) = manuals::manual_of(sh, name) else {
            continue;
        };
        matched = true;
        let text = if short {
            format!("{name} - {}\n", manuals::purpose(&manual))
        } else if synopsis {
            manuals::synopsis(&manual)
                .iter()
                .map(|line| format!("{name}: {line}\n"))
                .collect()
        } else {
            manual
        };
        out(sh, &text).await?;
    }
    if matched {
        return Ok(0);
    }
    let last = names.last().cloned().unwrap_or_default();
    let message = format!("no help topics match `{last}'.  Try `help' to list the builtins.");
    err(sh, "help", &message).await?;
    Ok(1)
}

fn tilde(sh: &Shell, path: &str) -> String {
    match sh.get_var("HOME") {
        Some(home)
            if !home.is_empty() && (path == home || path.starts_with(&format!("{home}/"))) =>
        {
            format!("~{}", path.get(home.len()..).unwrap_or_default())
        }
        _ => path.to_owned(),
    }
}

fn parse_status(text: &str) -> Option<i32> {
    let trimmed = text.trim();
    let value: i64 = trimmed.parse().ok()?;
    Some(i32::try_from(value & 0xff).unwrap_or(0))
}

// ---------------------------------------------------------------------------
// echo and printf
// ---------------------------------------------------------------------------

async fn echo(sh: &mut Shell, args: &[String]) -> Status {
    let mut newline = true;
    let mut escapes = sh.options.shopt("xpg_echo");
    let mut index = 0;
    if !(sh.options.posix && sh.options.shopt("xpg_echo")) {
        while let Some(arg) = args.get(index) {
            let Some(flags) = arg.strip_prefix('-') else {
                break;
            };
            if flags.is_empty() || !flags.chars().all(|c| matches!(c, 'n' | 'e' | 'E')) {
                break;
            }
            for flag in flags.chars() {
                match flag {
                    'n' => newline = false,
                    'e' => escapes = true,
                    _ => escapes = false,
                }
            }
            index = index.saturating_add(1);
        }
    }
    let mut bytes = Vec::new();
    for (n, arg) in args.iter().skip(index).enumerate() {
        if n > 0 {
            bytes.push(b' ');
        }
        if escapes {
            let (decoded, _, stop) = printf::expand_b(arg.as_bytes());
            bytes.extend_from_slice(&decoded);
            if stop {
                write_or_die(sh, 1, &bytes).await?;
                return Ok(0);
            }
        } else {
            bytes.extend_from_slice(arg.as_bytes());
        }
    }
    if newline {
        bytes.push(b'\n');
    }
    if !write_or_die(sh, 1, &bytes).await? {
        err(sh, "echo", "write error: Bad file descriptor").await?;
        return Ok(1);
    }
    Ok(0)
}

async fn printf_builtin(sh: &mut Shell, args: &[String]) -> Status {
    const USAGE: &str = "printf: usage: printf [-v var] format [arguments]\n";
    let mut rest = args;
    let mut target = None;
    if rest.first().map(String::as_str) == Some("-v") {
        target = rest.get(1).cloned();
        rest = rest.get(2..).unwrap_or_default();
        if target.is_none() {
            err(sh, "printf", "-v: option requires an argument").await?;
            sh.error_text(USAGE).await?;
            return Ok(2);
        }
    }
    if rest.first().map(String::as_str) == Some("--") {
        rest = rest.get(1..).unwrap_or_default();
    } else if let Some(option) = rest.first().filter(|f| f.starts_with('-') && f.len() > 1) {
        let option = option.clone();
        err(
            sh,
            "printf",
            &format!("{}: invalid option", option.get(..2).unwrap_or(&option)),
        )
        .await?;
        sh.error_text(USAGE).await?;
        return Ok(2);
    }
    let Some(format) = rest.first() else {
        sh.error_text(USAGE).await?;
        return Ok(2);
    };
    let needs_time = format.contains("%(");
    let now = if needs_time { host_time(sh).await? } else { 0 };
    let printed = printf::printf(format, rest.get(1..).unwrap_or_default(), now);
    sh.hub.borrow().fits(printed.bytes.len())?;
    for message in &printed.errors {
        err(sh, "printf", message).await?;
    }
    match target {
        Some(name) => {
            let text = String::from_utf8_lossy(&printed.bytes).into_owned();
            match parse_target(&name) {
                Some((base, Some(sub))) => {
                    let index = if sh.vars.get(&base).is_some_and(Var::is_assoc) {
                        Index::Key(sub)
                    } else {
                        Index::Number(super::arith::evaluate(sh, &sub).unwrap_or(0))
                    };
                    assign_element(sh, &base, index, text, false).await?;
                }
                Some((base, None)) => assign_scalar(sh, &base, text, false).await?,
                None => {
                    err(sh, "printf", &format!("`{name}': not a valid identifier")).await?;
                    return Ok(2);
                }
            }
        }
        None => {
            if !write_or_die(sh, 1, &printed.bytes).await? {
                err(sh, "printf", "write error: Bad file descriptor").await?;
                return Ok(1);
            }
        }
    }
    Ok(printed.status)
}

async fn host_time(sh: &mut Shell) -> Result<i64, Flow> {
    let key = sh.key();
    let reply = io::host_call(
        &sh.hub,
        key,
        Request::Value {
            kind: super::ValueKind::Time,
        },
    )
    .await?;
    Ok(match reply {
        Reply::Text(text) => text.trim().parse().unwrap_or(0),
        _ => 0,
    })
}

/// `name` or `name[sub]`.
fn parse_target(text: &str) -> Option<(String, Option<String>)> {
    if is_name(text) {
        return Some((text.to_owned(), None));
    }
    let open = text.find('[')?;
    let name = text.get(..open)?;
    let sub = text.get(open.saturating_add(1)..)?.strip_suffix(']')?;
    is_name(name).then(|| (name.to_owned(), Some(sub.to_owned())))
}

// ---------------------------------------------------------------------------
// Reading
// ---------------------------------------------------------------------------

/// One line of `fd`, without its newline, as a program reads an answer to its prompt; `None`
/// when the stream is at its end or `fd` is not open.
pub(crate) async fn read_answer(sh: &mut Shell, fd: u32) -> Result<Option<Vec<u8>>, Flow> {
    Ok(match read_record(sh, fd, Some(b'\n'), None).await? {
        Ok(Some(record)) if record.delimited || !record.bytes.is_empty() => Some(record.bytes),
        _ => None,
    })
}

/// What one read of a record found.
struct Record {
    bytes: Vec<u8>,
    /// The delimiter ended it, rather than the end of the stream or a count.
    delimited: bool,
    eof: bool,
}

/// Read up to `delimiter` (kept out of the bytes), or `count` characters, from `fd`.
async fn read_record(
    sh: &mut Shell,
    fd: u32,
    delimiter: Option<u8>,
    count: Option<usize>,
) -> Result<Result<Option<Record>, HostError>, Flow> {
    let Some(source) = sh.fds.get(&fd).cloned() else {
        return Ok(Ok(None));
    };
    let mut bytes = Vec::new();
    let mut chars = 0usize;
    let mut pending = 0usize;
    let reached = |bytes: &Vec<u8>, chars: usize| {
        count.is_some_and(|n| chars >= n) && !bytes.is_empty() || count == Some(0)
    };
    match source {
        Fd::Buffer(buffer) => {
            let mut buffer = buffer.borrow_mut();
            loop {
                if reached(&bytes, chars) && !continues_utf8(buffer.rest()) {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: false,
                    })));
                }
                let Some(&byte) = buffer.rest().first() else {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: true,
                    })));
                };
                buffer.advance(1);
                if Some(byte) == delimiter {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: true,
                        eof: false,
                    })));
                }
                if byte & 0xc0 != 0x80 {
                    chars = chars.saturating_add(1);
                }
                bytes.push(byte);
                if count.is_some_and(|n| chars >= n) && !continues_utf8(buffer.rest()) {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: false,
                        eof: false,
                    })));
                }
            }
        }
        Fd::FileIn(reader) => loop {
            let next = reader.borrow().rest().first().copied();
            let byte = match next {
                Some(byte) => byte,
                None => {
                    let key = sh.key();
                    match FileReader::refill(&reader, &sh.hub, key).await? {
                        Ok(true) => continue,
                        Ok(false) => {
                            return Ok(Ok(Some(Record {
                                bytes,
                                delimited: false,
                                eof: true,
                            })));
                        }
                        Err(error) => return Ok(Err(error)),
                    }
                }
            };
            reader.borrow_mut().advance(1);
            if Some(byte) == delimiter {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: true,
                    eof: false,
                })));
            }
            if byte & 0xc0 != 0x80 {
                chars = chars.saturating_add(1);
            }
            bytes.push(byte);
            if count.is_some_and(|n| chars >= n) && !continues_utf8(reader.borrow().rest()) {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
        },
        Fd::PipeIn(end) => loop {
            if count == Some(0) {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
            let chunk = match delimiter {
                Some(d) if count.is_none() => end.read_until(d, usize::MAX).await,
                _ => end.read(1).await,
            };
            if chunk.is_empty() {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: true,
                })));
            }
            sh.hub
                .borrow()
                .fits(bytes.len().saturating_add(chunk.len()))?;
            for byte in chunk {
                if Some(byte) == delimiter {
                    return Ok(Ok(Some(Record {
                        bytes,
                        delimited: true,
                        eof: false,
                    })));
                }
                if byte & 0xc0 != 0x80 {
                    chars = chars.saturating_add(1);
                }
                pending = utf8_pending(byte, pending);
                bytes.push(byte);
            }
            if count.is_some_and(|n| chars >= n) && pending == 0 {
                return Ok(Ok(Some(Record {
                    bytes,
                    delimited: false,
                    eof: false,
                })));
            }
        },
        Fd::Terminal(_) | Fd::Null => Ok(Ok(Some(Record {
            bytes,
            delimited: false,
            eof: true,
        }))),
        Fd::PipeOut(_) | Fd::FileOut(_) => Ok(Ok(None)),
    }
}

fn continues_utf8(rest: &[u8]) -> bool {
    rest.first().is_some_and(|b| b & 0xc0 == 0x80)
}

fn char_count(bytes: &[u8]) -> usize {
    bytes.iter().filter(|b| **b & 0xc0 != 0x80).count()
}

/// The continuation bytes still owed after `byte`, given those owed before it.
fn utf8_pending(byte: u8, pending: usize) -> usize {
    match byte {
        0xc0..=0xdf => 1,
        0xe0..=0xef => 2,
        0xf0..=0xf7 => 3,
        0x80..=0xbf => pending.saturating_sub(1),
        _ => 0,
    }
}

async fn read(sh: &mut Shell, args: &[String]) -> Status {
    let mut raw = false;
    let mut array: Option<String> = None;
    let mut delimiter = Some(b'\n');
    let mut count: Option<usize> = None;
    let mut exact = false;
    let mut fd = 0u32;
    let mut names = Vec::new();
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        if names.is_empty() && arg.starts_with('-') && arg.len() > 1 && arg != "--" {
            let mut flags = arg.chars().skip(1);
            while let Some(flag) = flags.next() {
                let rest: String = flags.clone().collect();
                let mut value = || -> Option<String> {
                    if rest.is_empty() {
                        let v = args.get(index).cloned();
                        index = index.saturating_add(1);
                        v
                    } else {
                        Some(rest.clone())
                    }
                };
                match flag {
                    'r' => raw = true,
                    's' | 'e' | 'E' => {}
                    'a' => {
                        array = value();
                        break;
                    }
                    'd' => {
                        delimiter = Some(value().unwrap_or_default().bytes().next().unwrap_or(0));
                        break;
                    }
                    'n' | 'N' => {
                        let text = value().unwrap_or_default();
                        match text.parse::<usize>() {
                            Ok(n) => count = Some(n),
                            Err(_) => {
                                err(sh, "read", &format!("{text}: invalid number")).await?;
                                return Ok(1);
                            }
                        }
                        exact = flag == 'N';
                        break;
                    }
                    // The prompt shows only on a terminal, and no input here is one.
                    'p' => {
                        let _ = value();
                        break;
                    }
                    't' => {
                        let _ = value();
                        break;
                    }
                    'i' => {
                        let _ = value();
                        break;
                    }
                    'u' => {
                        let text = value().unwrap_or_default();
                        match text.parse::<u32>() {
                            Ok(n) => fd = n,
                            Err(_) => {
                                err(
                                    sh,
                                    "read",
                                    &format!("{text}: invalid file descriptor specification"),
                                )
                                .await?;
                                return Ok(1);
                            }
                        }
                        break;
                    }
                    other => {
                        err(sh, "read", &format!("-{other}: invalid option")).await?;
                        err_usage(sh, "read", "read [-Eers] [-a array] [-d delim] [-i text] [-n nchars] [-N nchars] [-p prompt] [-t timeout] [-u fd] [name ...]").await?;
                        return Ok(2);
                    }
                }
            }
            continue;
        }
        if arg == "--" && names.is_empty() {
            continue;
        }
        names.push(arg.clone());
    }
    for name in names.iter().chain(array.iter()) {
        if parse_target(name).is_none() {
            err(sh, "read", &format!("`{name}': not a valid identifier")).await?;
            return Ok(1);
        }
    }
    if exact {
        delimiter = None;
    }
    // Read a record, joining lines ended by a backslash when not raw.
    let mut text: Vec<u8> = Vec::new();
    let mut eof;
    let mut escaped_positions: Vec<usize> = Vec::new();
    let mut escape_next = false;
    loop {
        let record = match read_record(
            sh,
            fd,
            delimiter,
            count.map(|n| n.saturating_sub(char_count(&text))),
        )
        .await?
        {
            Ok(Some(record)) => record,
            Ok(None) => {
                err(
                    sh,
                    "read",
                    &format!("{fd}: invalid file descriptor: Bad file descriptor"),
                )
                .await?;
                return Ok(1);
            }
            Err(error) => {
                err(
                    sh,
                    "read",
                    &format!("read error: {fd}: {}", error.message()),
                )
                .await?;
                return Ok(1);
            }
        };
        eof = record.eof && !record.delimited;
        if raw || exact {
            text.extend_from_slice(&record.bytes);
            break;
        }
        // Process backslashes: a backslash escapes the next byte and is removed.
        let mut bytes = record.bytes.iter().copied().peekable();
        let mut continued = false;
        if escape_next && let Some(next) = bytes.next() {
            escaped_positions.push(text.len());
            text.push(next);
        }
        escape_next = false;
        while let Some(byte) = bytes.next() {
            if byte == b'\\' {
                match bytes.next() {
                    Some(next) => {
                        escaped_positions.push(text.len());
                        text.push(next);
                    }
                    None => {
                        if record.delimited && delimiter == Some(b'\n') {
                            continued = true;
                        } else if !record.delimited && !record.eof {
                            escape_next = true;
                            continued = true;
                        }
                    }
                }
            } else {
                text.push(byte);
            }
        }
        // A count is of characters after escapes, so a pair read short reads on.
        let cut = !record.delimited && !record.eof;
        if cut && count.is_some_and(|n| char_count(&text) < n) {
            continued = true;
        }
        if continued {
            continue;
        }
        break;
    }
    let line = String::from_utf8_lossy(&text).into_owned();
    let ifs = sh.ifs().unwrap_or_default();
    let ifs = if sh.vars.get("IFS").is_none() {
        " \t\n".to_owned()
    } else {
        ifs
    };
    if let Some(name) = array {
        let fields = if exact {
            vec![line]
        } else {
            split_escaped(&line, &ifs, 0, &escaped_positions)
        };
        let map: BTreeMap<i64, String> = fields
            .into_iter()
            .enumerate()
            .map(|(i, v)| (i64::try_from(i).unwrap_or(0), v))
            .collect();
        set_value(sh, &name, Value::Indexed(map))?;
        if let Some(var) = sh.vars.get_mut(&name) {
            var.attrs &= !vars::ASSOC;
        }
    } else if names.is_empty() {
        assign_scalar(sh, "REPLY", line, false).await?;
    } else if exact {
        let mut names_iter = names.iter();
        if let Some(first) = names_iter.next() {
            assign_scalar(sh, first, line, false).await?;
        }
        for name in names_iter {
            assign_scalar(sh, name, String::new(), false).await?;
        }
    } else {
        let fields = split_escaped(&line, &ifs, names.len(), &escaped_positions);
        for (n, name) in names.iter().enumerate() {
            let value = fields.get(n).cloned().unwrap_or_default();
            match parse_target(name) {
                Some((base, Some(sub))) => {
                    let index = if sh.vars.get(&base).is_some_and(Var::is_assoc) {
                        Index::Key(sub)
                    } else {
                        Index::Number(super::arith::evaluate(sh, &sub).unwrap_or(0))
                    };
                    assign_element(sh, &base, index, value, false).await?;
                }
                _ => assign_scalar(sh, name, value, false).await?,
            }
        }
    }
    Ok(i32::from(eof))
}

/// Split a read line, where escaped characters never delimit.
fn split_escaped(line: &str, ifs: &str, max: usize, escaped: &[usize]) -> Vec<String> {
    if escaped.is_empty() {
        return split_read(line, ifs, max);
    }
    // Replace escaped IFS characters by private-use stand-ins while splitting.
    let mut marked = String::new();
    let mut byte_index = 0usize;
    let mut stand_ins = BTreeMap::new();
    for ch in line.chars() {
        if escaped.contains(&byte_index) && ifs.contains(ch) {
            let stand_in = char::from_u32(
                0xF0000u32.saturating_add(u32::try_from(stand_ins.len()).unwrap_or(0)),
            )
            .unwrap_or(ch);
            stand_ins.insert(stand_in, ch);
            marked.push(stand_in);
        } else {
            marked.push(ch);
        }
        byte_index = byte_index.saturating_add(ch.len_utf8());
    }
    split_read(&marked, ifs, max)
        .into_iter()
        .map(|field| {
            field
                .chars()
                .map(|c| stand_ins.get(&c).copied().unwrap_or(c))
                .collect()
        })
        .collect()
}

async fn err_usage(sh: &mut Shell, name: &str, usage: &str) -> Result<(), Flow> {
    sh.error_text(&format!("{name}: usage: {usage}\n")).await?;
    Ok(())
}

/// The options a builtin of bash reads: its letters, those of them that take a value, and
/// bash's usage line for it after the builtin's name.
struct OptionTable {
    letters: &'static str,
    valued: &'static str,
    usage: &'static str,
}

const PWD_OPTIONS: OptionTable = OptionTable {
    letters: "LP",
    valued: "",
    usage: "[-LP]",
};
const CD_OPTIONS: OptionTable = OptionTable {
    letters: "LPe",
    valued: "",
    usage: "[-L|[-P [-e]]] [-@] [dir]",
};
const UNSET_OPTIONS: OptionTable = OptionTable {
    letters: "fvn",
    valued: "",
    usage: "[-f] [-v] [-n] [name ...]",
};
const GETOPTS_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "optstring name [arg ...]",
};
const TIMES_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "",
};
const HASH_OPTIONS: OptionTable = OptionTable {
    letters: "dlrt",
    valued: "p",
    usage: "[-lr] [-p pathname] [-dt] [name ...]",
};
const WAIT_OPTIONS: OptionTable = OptionTable {
    letters: "nf",
    valued: "p",
    usage: "[-fn] [-p var] [id ...]",
};
const COMMAND_OPTIONS: OptionTable = OptionTable {
    letters: "pvV",
    valued: "",
    usage: "[-pVv] command [arg ...]",
};
const BUILTIN_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "[shell-builtin [arg ...]]",
};
const MAPFILE_OPTIONS: OptionTable = OptionTable {
    letters: "t",
    valued: "dnOsuCc",
    usage: "[-d delim] [-n count] [-O origin] [-s count] [-t] [-u fd] [-C callback] [-c quantum] [array]",
};
const UMASK_OPTIONS: OptionTable = OptionTable {
    letters: "pS",
    valued: "",
    usage: "[-p] [-S] [mode]",
};
const SHOPT_OPTIONS: OptionTable = OptionTable {
    letters: "pqsuo",
    valued: "",
    usage: "[-pqsu] [-o] [optname ...]",
};

// ---------------------------------------------------------------------------
// The directory stack
// ---------------------------------------------------------------------------

/// The directory stack as bash numbers it: the working directory, then the saved ones.
fn stack_of(sh: &Shell) -> Vec<String> {
    let mut stack = vec![sh.cwd.clone()];
    stack.extend(sh.dir_stack.iter().rev().cloned());
    stack
}

/// Keep every entry of `stack` but the first, which is the working directory.
fn keep_stack(sh: &mut Shell, stack: &[String]) {
    sh.dir_stack = stack.iter().skip(1).rev().cloned().collect();
}

/// The words of a stack builtin: its flags, its one `+N` or `-N` with the number, and its
/// other words.
struct StackWords {
    flags: Vec<String>,
    index: Option<(String, usize)>,
    operands: Vec<String>,
}

/// Read the words of `dirs`, `pushd` or `popd` as bash does: `--` ends the options, and
/// `pushd` ends them at its first operand too. A word that begins with `-` or `+` and is
/// neither a served flag nor `+N`, `-N` of a number that fits, is refused as an invalid number.
async fn stack_words(
    sh: &mut Shell,
    name: &str,
    args: &[String],
    served: &[&str],
    usage: &str,
) -> Result<Option<StackWords>, Flow> {
    let mut words = StackWords {
        flags: Vec::new(),
        index: None,
        operands: Vec::new(),
    };
    let mut rest = args.iter();
    for word in rest.by_ref() {
        if word == "--" {
            break;
        }
        if served.contains(&word.as_str()) {
            words.flags.push(word.clone());
            continue;
        }
        let signed = (word.starts_with('-') || word.starts_with('+')) && word.len() > 1;
        if !signed {
            words.operands.push(word.clone());
            if name == "pushd" {
                break;
            }
            continue;
        }
        match word.get(1..).unwrap_or_default().parse::<usize>() {
            Ok(n) if word.bytes().skip(1).all(|b| b.is_ascii_digit()) => {
                words.index = Some((word.clone(), n));
            }
            _ => {
                err(sh, name, &format!("{word}: invalid number")).await?;
                err_usage(sh, name, &format!("{name} {usage}")).await?;
                return Ok(None);
            }
        }
        if name == "pushd" {
            break;
        }
    }
    // After `--` the words of `pushd` and `popd` are operands; `dirs` reads none.
    if name != "dirs" {
        words.operands.extend(rest.cloned());
    }
    Ok(Some(words))
}

/// The entry `+N` counts from the left and `-N` from the right, or `None` past the stack.
fn stack_index(word: &str, n: usize, len: usize) -> Option<usize> {
    let n = Some(n).filter(|n| *n < len)?;
    if word.starts_with('-') {
        len.checked_sub(n)?.checked_sub(1)
    } else {
        Some(n)
    }
}

async fn print_stack(sh: &mut Shell) -> Result<(), Flow> {
    let shown: Vec<String> = stack_of(sh).iter().map(|d| tilde(sh, d)).collect();
    out(sh, &format!("{}\n", shown.join(" "))).await
}

/// An index past the stack: bash says the stack is empty when it holds only the working
/// directory, and names the index otherwise.
async fn stack_range(sh: &mut Shell, name: &str, word: &str) -> Status {
    let message = if sh.dir_stack.is_empty() {
        "directory stack empty".to_owned()
    } else {
        format!("{word}: directory stack index out of range")
    };
    err(sh, name, &message).await?;
    Ok(1)
}

/// `dirs [-clpv] [+N | -N]`: print the stack, one entry of it, or clear it.
async fn dirs(sh: &mut Shell, args: &[String]) -> Status {
    let served = ["-c", "-l", "-p", "-v"];
    let Some(words) = stack_words(sh, "dirs", args, &served, "[-clpv] [+N] [-N]").await? else {
        return Ok(2);
    };
    let has = |flag: &str| words.flags.iter().any(|a| a == flag);
    if has("-c") {
        sh.dir_stack.clear();
        return Ok(0);
    }
    let stack = stack_of(sh);
    let long = has("-l");
    let show = |sh: &Shell, dir: &String| if long { dir.clone() } else { tilde(sh, dir) };
    let numbered: Vec<(usize, String)> = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(i) => vec![(i, show(sh, stack.get(i).unwrap_or(&sh.cwd)))],
            None => {
                let bare = word.get(1..).unwrap_or_default().to_owned();
                return stack_range(sh, "dirs", &bare).await;
            }
        },
        None => (0..).zip(stack.iter().map(|d| show(sh, d))).collect(),
    };
    let text = if has("-v") {
        numbered
            .iter()
            .map(|(i, d)| format!("{i:2}  {d}\n"))
            .collect()
    } else if has("-p") || words.index.is_some() {
        numbered.iter().map(|(_, d)| format!("{d}\n")).collect()
    } else {
        let shown: Vec<&str> = numbered.iter().map(|(_, d)| d.as_str()).collect();
        format!("{}\n", shown.join(" "))
    };
    out(sh, &text).await?;
    Ok(0)
}

/// `pushd [-n] [DIR | +N | -N]`: save the working directory and change to DIR, rotate the
/// stack to its N-th entry, or with no word swap the first two entries.
async fn pushd(sh: &mut Shell, args: &[String]) -> Status {
    let Some(words) = stack_words(sh, "pushd", args, &["-n"], "[-n] [+N | -N | dir]").await? else {
        return Ok(2);
    };
    let no_cd = !words.flags.is_empty();
    let operand_count = words
        .operands
        .len()
        .saturating_add(usize::from(words.index.is_some()));
    if operand_count > 1 {
        err(sh, "pushd", "too many arguments").await?;
        return Ok(1);
    }
    let mut stack = stack_of(sh);
    let index = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(index) => Some(index),
            None => return stack_range(sh, "pushd", word).await,
        },
        None if words.operands.is_empty() && stack.len() < 2 => {
            err(sh, "pushd", "no other directory").await?;
            return Ok(1);
        }
        None if words.operands.is_empty() => {
            stack.swap(0, 1);
            Some(0)
        }
        None => None,
    };
    let dir = words.operands.first().cloned();
    let status = match (index, dir) {
        (Some(index), _) => {
            stack.rotate_left(index);
            let top = stack.first().cloned().unwrap_or_default();
            let status = cd(sh, &["--".to_owned(), top]).await?;
            if status == 0 {
                keep_stack(sh, &stack);
            }
            status
        }
        (None, Some(dir)) if no_cd => {
            sh.dir_stack.push(dir);
            0
        }
        (None, Some(dir)) => {
            let previous = sh.cwd.clone();
            let status = cd(sh, &["--".to_owned(), dir]).await?;
            if status == 0 {
                sh.dir_stack.push(previous);
            }
            status
        }
        (None, None) => 1,
    };
    if status == 0 {
        print_stack(sh).await?;
    }
    Ok(status)
}

/// `popd [-n] [+N | -N]`: take the first entry off the stack and change to the next, or take
/// off the N-th entry; `-n` takes off the second and stays.
async fn popd(sh: &mut Shell, args: &[String]) -> Status {
    let Some(words) = stack_words(sh, "popd", args, &["-n"], "[-n] [+N | -N]").await? else {
        return Ok(2);
    };
    if sh.dir_stack.is_empty() {
        err(sh, "popd", "directory stack empty").await?;
        return Ok(1);
    }
    let mut stack = stack_of(sh);
    let no_cd = !words.flags.is_empty();
    let index = match &words.index {
        Some((word, n)) => match stack_index(word, *n, stack.len()) {
            Some(index) => index,
            None => return stack_range(sh, "popd", word).await,
        },
        None => usize::from(no_cd),
    };
    let mut status = 0;
    if index == 0 {
        stack.remove(0);
        let top = stack.first().cloned().unwrap_or_default();
        status = cd(sh, &["--".to_owned(), top]).await?;
    } else {
        stack.remove(index);
    }
    keep_stack(sh, &stack);
    print_stack(sh).await?;
    Ok(status)
}

/// Read the options before the first operand or `--` as bash's builtins do, a cluster letter
/// by letter. The options come back one to a word with each value its own word, beside the
/// operands; an unknown letter is refused with bash's message and usage, and gives `None`.
async fn options(
    sh: &mut Shell,
    name: &str,
    table: &OptionTable,
    args: &[String],
) -> Result<Option<(Vec<String>, Vec<String>)>, Flow> {
    let mut words = Vec::new();
    let mut index = 0usize;
    while let Some(word) = args.get(index) {
        if word == "--" {
            index = index.saturating_add(1);
            break;
        }
        if !word.starts_with('-') || word == "-" {
            break;
        }
        index = index.saturating_add(1);
        for (at, letter) in word.char_indices().skip(1) {
            if table.valued.contains(letter) {
                let tail = word
                    .get(at..)
                    .and_then(|t| t.strip_prefix(letter))
                    .unwrap_or_default();
                let value = if !tail.is_empty() {
                    tail.to_owned()
                } else if let Some(next) = args.get(index) {
                    index = index.saturating_add(1);
                    next.clone()
                } else {
                    err(sh, name, &format!("-{letter}: option requires an argument")).await?;
                    refuse_usage(sh, name, table).await?;
                    return Ok(None);
                };
                words.push(format!("-{letter}"));
                words.push(value);
                break;
            }
            if !table.letters.contains(letter) {
                err(sh, name, &format!("-{letter}: invalid option")).await?;
                refuse_usage(sh, name, table).await?;
                return Ok(None);
            }
            words.push(format!("-{letter}"));
        }
    }
    Ok(Some((
        words,
        args.get(index..).unwrap_or_default().to_vec(),
    )))
}

async fn refuse_usage(sh: &mut Shell, name: &str, table: &OptionTable) -> Result<(), Flow> {
    let usage = format!("{name} {}", table.usage);
    err_usage(sh, name, usage.trim_end()).await
}

async fn mapfile(ctx: &Ctx<'_>, sh: &mut Shell, name: &str, args: &[String]) -> Status {
    let Some((flags, operands)) = options(sh, name, &MAPFILE_OPTIONS, args).await? else {
        return Ok(2);
    };
    let args = flags.as_slice();
    let mut trim = false;
    let mut count: Option<usize> = None;
    let mut skip = 0usize;
    let mut origin: Option<i64> = None;
    let mut delimiter = b'\n';
    let mut fd = 0u32;
    let mut callback: Option<String> = None;
    let mut quantum = 5000usize;
    let mut target = "MAPFILE".to_owned();
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        let mut value = || {
            let v = args.get(index).cloned().unwrap_or_default();
            index = index.saturating_add(1);
            v
        };
        match arg.as_str() {
            "-t" => trim = true,
            "-n" => {
                let text = value();
                match text.parse::<usize>() {
                    Ok(n) => count = Some(n).filter(|n| *n > 0),
                    Err(_) => {
                        err(sh, name, &format!("{text}: invalid line count")).await?;
                        return Ok(1);
                    }
                }
            }
            "-s" => skip = value().parse().unwrap_or(0),
            "-O" => origin = value().parse().ok(),
            "-d" => delimiter = value().bytes().next().unwrap_or(0),
            "-u" => fd = value().parse().unwrap_or(0),
            "-C" => callback = Some(value()),
            "-c" => quantum = value().parse().unwrap_or(5000).max(1),
            _ => {}
        }
    }
    if let Some(first) = operands.first() {
        target.clone_from(first);
    }
    if !is_name(&target) {
        err(sh, name, &format!("`{target}': not a valid identifier")).await?;
        return Ok(1);
    }
    if let Some(var) = sh.vars.get(&target) {
        if var.has(vars::READONLY) {
            let line = sh.lineno;
            sh.error_text(&format!("bash: line {line}: {target}: readonly variable\n"))
                .await?;
            return Ok(1);
        }
        if var.is_assoc() {
            err(sh, name, &format!("{target}: not an indexed array")).await?;
            return Ok(1);
        }
    }
    let mut map = match origin {
        Some(_) => match sh.vars.get(&target).and_then(|v| v.value.clone()) {
            Some(Value::Indexed(map)) => map,
            _ => BTreeMap::new(),
        },
        None => BTreeMap::new(),
    };
    let mut next = origin.unwrap_or(0);
    let mut read_lines = 0usize;
    let mut skipped = 0usize;
    loop {
        if count.is_some_and(|n| read_lines >= n) {
            break;
        }
        let record = match read_record(sh, fd, Some(delimiter), None).await? {
            Ok(Some(record)) => record,
            Ok(None) => {
                err(
                    sh,
                    name,
                    &format!("{fd}: invalid file descriptor: Bad file descriptor"),
                )
                .await?;
                return Ok(1);
            }
            Err(error) => {
                err(sh, name, &format!("read error: {fd}: {}", error.message())).await?;
                return Ok(1);
            }
        };
        if record.bytes.is_empty() && !record.delimited {
            break;
        }
        if skipped < skip {
            skipped = skipped.saturating_add(1);
            continue;
        }
        let mut line = String::from_utf8_lossy(&record.bytes).into_owned();
        if record.delimited && !trim {
            line.push(char::from(delimiter));
        }
        if let Some(callback) = &callback
            && read_lines.saturating_add(1).is_multiple_of(quantum)
        {
            let words = vec![callback.clone(), next.to_string(), line.clone()];
            let call: Vec<String> = callback
                .split_whitespace()
                .map(str::to_owned)
                .chain(words.into_iter().skip(1))
                .collect();
            if let Some(def) = sh
                .functions
                .get(call.first().map_or("", String::as_str))
                .cloned()
            {
                call_function(ctx, sh, &def, call).await?;
            }
        }
        map.insert(next, line);
        next = next.saturating_add(1);
        read_lines = read_lines.saturating_add(1);
        if !record.delimited {
            break;
        }
    }
    set_value(sh, &target, Value::Indexed(map))?;
    Ok(0)
}

// ---------------------------------------------------------------------------
// cd
// ---------------------------------------------------------------------------

async fn is_directory(sh: &mut Shell, path: &str) -> Result<Option<bool>, Flow> {
    let key = sh.key();
    let reply = io::host_call(
        &sh.hub,
        key,
        Request::Stat {
            path: path.to_owned(),
        },
    )
    .await?;
    Ok(match reply {
        Reply::Stat { kind, .. } => Some(kind == EntryKind::Directory),
        _ => None,
    })
}

async fn cd(sh: &mut Shell, args: &[String]) -> Status {
    let Some((_, operands)) = options(sh, "cd", &CD_OPTIONS, args).await? else {
        return Ok(2);
    };
    let rest: Vec<&String> = operands.iter().collect();
    if rest.len() > 1 {
        err(sh, "cd", "too many arguments").await?;
        return Ok(2);
    }
    let mut print = false;
    let target = match rest.first() {
        None => match sh.get_var("HOME") {
            Some(home) => home,
            None => {
                err(sh, "cd", "HOME not set").await?;
                return Ok(1);
            }
        },
        Some(arg) if arg.as_str() == "-" => match sh.get_var("OLDPWD") {
            Some(old) => {
                print = true;
                old
            }
            None => {
                err(sh, "cd", "OLDPWD not set").await?;
                return Ok(1);
            }
        },
        Some(arg) => (*arg).clone(),
    };
    if target.is_empty() {
        err(sh, "cd", "null directory").await?;
        return Ok(1);
    }
    let mut destination = None;
    if !target.starts_with('/')
        && !target.starts_with("./")
        && !target.starts_with("../")
        && target != "."
        && target != ".."
        && let Some(cdpath) = sh.get_var("CDPATH")
    {
        for entry in cdpath.split(':') {
            let candidate = if entry.is_empty() {
                format!("{}/{}", sh.cwd, target)
            } else {
                format!("{entry}/{target}")
            };
            let full = absolute(sh, &candidate);
            if is_directory(sh, &full).await? == Some(true) {
                if !entry.is_empty() {
                    print = true;
                }
                destination = Some(full);
                break;
            }
        }
    }
    let full = match destination {
        Some(full) => full,
        None => {
            let logical = if target.starts_with('/') {
                if target.starts_with("//") && !target.starts_with("///") {
                    format!("/{}", exec::normalize(&target))
                } else {
                    exec::normalize(&target)
                }
            } else {
                absolute(sh, &target)
            };
            match is_directory(sh, &exec::normalize(&logical)).await? {
                Some(true) => logical,
                Some(false) => {
                    err(sh, "cd", &format!("{target}: Not a directory")).await?;
                    return Ok(1);
                }
                None => {
                    // With `cdable_vars`, a name that is no directory names a variable holding one.
                    if sh.options.shopt("cdable_vars")
                        && is_name(&target)
                        && let Some(value) = sh.get_var(&target)
                    {
                        // The value names a directory as written: no `CDPATH`, no `-`.
                        let path = if value.starts_with('/') {
                            value.clone()
                        } else {
                            absolute(sh, &value)
                        };
                        if is_directory(sh, &exec::normalize(&path)).await? == Some(true) {
                            let status = Box::pin(cd(sh, &[path])).await?;
                            if status == 0 {
                                out(sh, &format!("{value}\n")).await?;
                            }
                            return Ok(status);
                        }
                    }
                    err(sh, "cd", &format!("{target}: No such file or directory")).await?;
                    return Ok(1);
                }
            }
        }
    };
    let old = sh.cwd.clone();
    sh.cwd = full.trim_start_matches("//").to_owned();
    if !sh.cwd.starts_with('/') {
        sh.cwd = full.clone();
    }
    let shown = full.replace("///", "/");
    sh.cwd = exec::normalize(&shown);
    let pwd = if shown.starts_with("//") && !shown.starts_with("///") {
        format!("/{}", sh.cwd)
    } else {
        sh.cwd.clone()
    };
    set_value(sh, "OLDPWD", Value::Scalar(old))?;
    set_value(sh, "PWD", Value::Scalar(pwd.clone()))?;
    if print {
        out(sh, &format!("{pwd}\n")).await?;
    }
    Ok(0)
}

// ---------------------------------------------------------------------------
// Declarations
// ---------------------------------------------------------------------------

async fn declare(ctx: &Ctx<'_>, sh: &mut Shell, name: &str, args: Vec<Expanded>) -> Status {
    let mut args = args.into_iter();
    args.next();
    let mut set_attrs: u16 = 0;
    let mut clear_attrs: u16 = 0;
    let mut print = false;
    let mut functions = false;
    let mut function_names = false;
    let mut global = false;
    let mut operands: Vec<Expanded> = Vec::new();
    let mut options_done = false;
    match name {
        "export" => set_attrs |= vars::EXPORT,
        "readonly" => set_attrs |= vars::READONLY,
        _ => {}
    }
    // Export and readonly serve only their own letters of declare's, as bash's do.
    let served = match name {
        "export" => Some(("fnp", "[-fn] [name[=value] ...] or export -p [-f]")),
        "readonly" => Some(("aAfnp", "[-aAf] [name[=value] ...] or readonly -p")),
        _ => None,
    };
    for arg in args {
        if let Expanded::Field(text) = &arg {
            if !options_done && text == "--" {
                options_done = true;
                continue;
            }
            if !options_done && (text.starts_with('-') || text.starts_with('+')) && text.len() > 1 {
                let adding = text.starts_with('-');
                for flag in text.chars().skip(1) {
                    if let Some((letters, usage)) = served
                        && !letters.contains(flag)
                    {
                        err(sh, name, &format!("-{flag}: invalid option")).await?;
                        err_usage(sh, name, &format!("{name} {usage}")).await?;
                        return Ok(2);
                    }
                    let bit = match flag {
                        'a' => vars::INDEXED,
                        'A' => vars::ASSOC,
                        'i' => vars::INTEGER,
                        'l' => vars::LOWER,
                        'u' => vars::UPPER,
                        'r' => vars::READONLY,
                        'x' => vars::EXPORT,
                        'n' if name == "export" => vars::EXPORT,
                        'n' if name == "readonly" => vars::READONLY,
                        'n' => vars::NAMEREF,
                        't' => vars::TRACE,
                        'c' => vars::CAPITALIZE,
                        'p' => {
                            print = true;
                            0
                        }
                        'f' => {
                            functions = true;
                            0
                        }
                        'F' => {
                            function_names = true;
                            0
                        }
                        'g' => {
                            global = true;
                            0
                        }
                        'I' => 0,
                        other => {
                            err(sh, name, &format!("-{other}: invalid option")).await?;
                            return Ok(2);
                        }
                    };
                    // `export -n` takes the export away; `readonly -n` only sets no read-only flag.
                    if name == "readonly" && flag == 'n' {
                        set_attrs &= !bit;
                    } else if adding && !(name == "export" && flag == 'n') {
                        set_attrs |= bit;
                    } else {
                        set_attrs &= !bit;
                        clear_attrs |= bit;
                    }
                }
                continue;
            }
        }
        options_done = true;
        operands.push(arg);
    }
    if name == "local" && sh.function_depth == 0 {
        err(sh, "local", "can only be used in a function").await?;
        return Ok(1);
    }
    // `local -` saves the set options, and the function's return restores them.
    if name == "local"
        && operands
            .iter()
            .any(|op| matches!(op, Expanded::Field(t) if t == "-"))
    {
        operands.retain(|op| !matches!(op, Expanded::Field(t) if t == "-"));
        let depth = sh.function_depth;
        if !sh.local_options.iter().any(|(d, _)| *d == depth) {
            let saved = Options::set_names()
                .iter()
                .filter_map(|name| Some((*name, sh.options.get_set_option(name)?)))
                .collect();
            sh.local_options.push((depth, saved));
        }
        if operands.is_empty() {
            return Ok(0);
        }
    }
    // With names, `export -p` and `readonly -p` act on them and print nothing.
    if print && matches!(name, "export" | "readonly") && !operands.is_empty() {
        print = false;
    }
    if (functions || function_names) && !print && set_attrs != 0 && !operands.is_empty() {
        return freeze_functions(sh, name, &operands, set_attrs).await;
    }
    if functions || function_names {
        let names_only = function_names && !print && !operands.is_empty();
        return print_functions(sh, &operands, function_names, names_only).await;
    }
    if operands.is_empty() {
        if print || set_attrs != 0 || matches!(name, "export" | "readonly") {
            return list_declarations(sh, name, set_attrs).await;
        }
        return list_declarations(sh, name, 0).await;
    }
    let local = (name == "local"
        || (sh.function_depth > 0 && matches!(name, "declare" | "typeset")))
        && !global;
    let flags = DeclareFlags {
        set_attrs,
        clear_attrs,
        print,
        local,
        global,
    };
    let mut status = 0;
    for operand in operands {
        let written = match &operand {
            Expanded::Field(text) => text.clone(),
            Expanded::Assign(assignment) => assignment.name.clone(),
        };
        let (var_name, value): (String, Option<Pending>) = match operand {
            Expanded::Assign(assignment) => {
                let pending = match &assignment.value {
                    AssignValue::Scalar(word) => Pending::Scalar(
                        expand_single(ctx, sh, word, Mode::Assignment).await?,
                        assignment.append,
                        assignment.index.clone(),
                    ),
                    AssignValue::Array(elements) => {
                        Pending::Array(elements.clone(), assignment.append)
                    }
                };
                (assignment.name.clone(), Some(pending))
            }
            Expanded::Field(text) => match text.split_once('=') {
                Some((lhs, rhs)) => {
                    let (lhs, append) = match lhs.strip_suffix('+') {
                        Some(base) => (base.to_owned(), true),
                        None => (lhs.to_owned(), false),
                    };
                    (lhs, Some(Pending::Scalar(rhs.to_owned(), append, None)))
                }
                None => (text, None),
            },
        };
        let hidden = flags.global.then(|| std::mem::take(&mut sh.vars.scopes));
        let outcome = declare_one(ctx, sh, name, &flags, &written, &var_name, value).await;
        // `declare -g` sees past every local, so its scopes are hidden while it binds.
        if let Some(scopes) = hidden {
            sh.vars.scopes = scopes;
        }
        let code = outcome?;
        if code != 0 {
            status = code;
        }
    }
    Ok(status)
}

/// How a `declare` binds each operand.
struct DeclareFlags {
    set_attrs: u16,
    clear_attrs: u16,
    print: bool,
    local: bool,
    global: bool,
}

/// One operand of `declare`, its value already expanded: its status.
async fn declare_one(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    flags: &DeclareFlags,
    written: &str,
    var_name: &str,
    value: Option<Pending>,
) -> Status {
    let DeclareFlags {
        set_attrs,
        clear_attrs,
        print,
        local,
        global,
    } = *flags;
    let mut status = 0;
    let (base, sub) = match parse_target(var_name) {
        Some(parts) => parts,
        None => {
            err(sh, name, &format!("`{written}': not a valid identifier")).await?;
            status = 1;
            return Ok(status);
        }
    };
    if print {
        match sh.vars.get(&base) {
            Some(var) => {
                let text = quote::declaration(&base, var);
                out(sh, &format!("{text}\n")).await?;
            }
            None => {
                err(sh, name, &format!("{base}: not found")).await?;
                status = 1;
            }
        }
        return Ok(status);
    }
    let existing = sh.vars.get(&base).cloned();
    if existing.as_ref().is_some_and(|v| v.has(vars::READONLY))
        && (value.is_some() || clear_attrs & vars::READONLY != 0)
    {
        err(sh, name, &format!("{base}: readonly variable")).await?;
        status = 1;
        return Ok(status);
    }
    if set_attrs & vars::ASSOC != 0
        && existing
            .as_ref()
            .is_some_and(|v| v.is_array() && !v.is_assoc())
    {
        err(
            sh,
            name,
            &format!("{base}: cannot convert indexed to associative array"),
        )
        .await?;
        status = 1;
        return Ok(status);
    }
    if set_attrs & vars::INDEXED != 0 && existing.as_ref().is_some_and(Var::is_assoc) {
        err(
            sh,
            name,
            &format!("{base}: cannot convert associative to indexed array"),
        )
        .await?;
        status = 1;
        return Ok(status);
    }
    // Make the variable where it belongs.
    if local {
        let current = sh.vars.get(&base).cloned();
        let here = sh.vars.is_local_here(&base);
        if let Some(var) = sh.vars.local(&base)
            && !here
            && let Some(current) = current
        {
            if sh.options.shopt("localvar_inherit") {
                *var = current;
            } else {
                var.attrs = current.attrs & (vars::EXPORT);
            }
        }
    } else if global && sh.vars.get(&base).is_none() {
        sh.vars.global.entry(base.clone()).or_insert(Var {
            value: None,
            attrs: 0,
        });
    } else {
        sh.vars.entry(&base);
    }
    let var = if global {
        sh.vars.global.get_mut(&base)
    } else {
        sh.vars.get_mut(&base)
    };
    if let Some(var) = var {
        var.attrs |= set_attrs & !vars::READONLY;
        var.attrs &= !(clear_attrs & !vars::INDEXED & !vars::ASSOC);
        if set_attrs & vars::LOWER != 0 {
            var.attrs &= !vars::UPPER;
        }
        if set_attrs & vars::UPPER != 0 {
            var.attrs &= !vars::LOWER;
        }
        if set_attrs & vars::ASSOC != 0 && var.value.is_none() {
            var.value = None;
        }
        if set_attrs & vars::INDEXED != 0
            && let Some(Value::Scalar(text)) = var.value.clone()
        {
            var.value = Some(Value::Indexed(BTreeMap::from([(0, text)])));
        }
    }
    match value {
        Some(Pending::Scalar(text, _, _)) if set_attrs & vars::NAMEREF != 0 && text == base => {
            let message = format!("{base}: nameref variable self references not allowed");
            err(sh, name, &message).await?;
            status = 1;
        }
        Some(Pending::Scalar(text, append, index)) => {
            if set_attrs & vars::NAMEREF != 0 {
                set_value(sh, &base, Value::Scalar(text))?;
            } else if let Some(sub) = sub.or_else(|| index.and_then(|w| w.static_text())) {
                let index = if sh.vars.get(&base).is_some_and(Var::is_assoc) {
                    Index::Key(sub)
                } else {
                    Index::Number(super::arith::evaluate(sh, &sub).unwrap_or(0))
                };
                assign_element(sh, &base, index, text, append).await?;
            } else if sh.vars.get(&base).is_some_and(|v| v.has(vars::ASSOC))
                && text.starts_with('(')
            {
                status = 1;
            } else {
                match assign_scalar(sh, &base, text, append).await {
                    Ok(()) => {}
                    Err(Flow::CommandFailed(code)) => status = code,
                    Err(Flow::Return(code)) => status = code,
                    Err(flow) => return Err(flow),
                }
            }
        }
        Some(Pending::Array(elements, append)) => {
            if sh.vars.get(&base).is_some_and(|v| v.has(vars::ASSOC))
                && sh.vars.get(&base).is_some_and(|v| v.value.is_none())
            {
                set_value(sh, &base, Value::Assoc(AssocMap::new()))?;
            }
            assign_array(ctx, sh, &base, &elements, append).await?;
        }
        None => {
            if set_attrs & vars::ASSOC != 0 && sh.vars.get(&base).is_some_and(|v| v.value.is_none())
            {
                // Declared, still unset.
            }
        }
    }
    if set_attrs & vars::READONLY != 0
        && let Some(var) = sh.vars.get_mut(&base)
    {
        var.attrs |= vars::READONLY;
    }
    Ok(status)
}

enum Pending {
    Scalar(String, bool, Option<crate::syntax::ast::Word>),
    Array(Vec<crate::syntax::ast::ArrayElement>, bool),
}

async fn list_declarations(sh: &mut Shell, name: &str, attrs: u16) -> Status {
    let mut lines = String::new();
    for var_name in sh.vars.names() {
        let Some(var) = sh.vars.get(&var_name) else {
            continue;
        };
        if attrs != 0 && var.attrs & attrs == 0 {
            continue;
        }
        if name == "export" && var.value.is_none() && !var.has(vars::EXPORT) {
            continue;
        }
        lines.push_str(&quote::declaration(&var_name, var));
        lines.push('\n');
    }
    out(sh, &lines).await?;
    Ok(0)
}

/// `readonly -f name`: the function can no longer be redefined or unset.
async fn freeze_functions(sh: &mut Shell, name: &str, operands: &[Expanded], attrs: u16) -> Status {
    let mut status = 0;
    for operand in operands {
        let Expanded::Field(function) = operand else {
            continue;
        };
        if !sh.functions.contains_key(function) {
            err(sh, name, &format!("{function}: not a function")).await?;
            status = 1;
        } else if attrs & vars::READONLY != 0 {
            sh.readonly_functions.insert(function.clone());
        }
    }
    Ok(status)
}

async fn print_functions(
    sh: &mut Shell,
    operands: &[Expanded],
    declarations: bool,
    names_only: bool,
) -> Status {
    let names: Vec<String> = if operands.is_empty() {
        sh.functions.keys().cloned().collect()
    } else {
        operands
            .iter()
            .map(|op| match op {
                Expanded::Field(text) => text.clone(),
                Expanded::Assign(a) => a.name.clone(),
            })
            .collect()
    };
    let mut status = 0;
    for name in names {
        match sh.functions.get(&name).cloned() {
            Some(def) => {
                let flags = if sh.readonly_functions.contains(&name) {
                    "fr"
                } else {
                    "f"
                };
                let text = if names_only {
                    format!("{name}\n")
                } else if declarations {
                    format!("declare -{flags} {name}\n")
                } else {
                    format!("{}\n", super::deparse::function(&def, &sh.source))
                };
                out(sh, &text).await?;
            }
            None => status = 1,
        }
    }
    Ok(status)
}

async fn unset(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, operands)) = options(sh, "unset", &UNSET_OPTIONS, args).await? else {
        return Ok(2);
    };
    let functions = flags.iter().any(|f| f == "-f");
    let variables = flags.iter().any(|f| f == "-v");
    let nameref = flags.iter().any(|f| f == "-n");
    let mut status = 0;
    for arg in &operands {
        if functions && !variables {
            if sh.readonly_functions.contains(arg) {
                err(
                    sh,
                    "unset",
                    &format!("{arg}: cannot unset: readonly function"),
                )
                .await?;
                status = 1;
                continue;
            }
            sh.functions.remove(arg);
            continue;
        }
        match parse_target(arg) {
            Some((base, Some(sub))) => {
                let base = resolve_nameref(sh, &base);
                if let Some(var) = sh.vars.get(&base)
                    && var.has(vars::READONLY)
                {
                    err(
                        sh,
                        "unset",
                        &format!("{base}: cannot unset: readonly variable"),
                    )
                    .await?;
                    status = 1;
                    continue;
                }
                let is_assoc = sh.vars.get(&base).is_some_and(Var::is_assoc);
                if sub == "@" || sub == "*" {
                    sh.vars.unset(&base);
                    continue;
                }
                let index = if is_assoc {
                    None
                } else {
                    Some(super::arith::evaluate(sh, &sub).unwrap_or(0))
                };
                if let Some(var) = sh.vars.get_mut(&base) {
                    match (&mut var.value, index) {
                        (Some(Value::Assoc(map)), _) => {
                            map.remove(&sub);
                        }
                        (Some(Value::Indexed(map)), Some(mut n)) => {
                            if n < 0 {
                                n = map
                                    .keys()
                                    .next_back()
                                    .map_or(0, |k| k.saturating_add(1))
                                    .saturating_add(n);
                            }
                            map.remove(&n);
                        }
                        (Some(Value::Scalar(_)), Some(0)) => {
                            var.value = None;
                        }
                        _ => {}
                    }
                }
            }
            Some((base, None)) => {
                let target = if nameref {
                    base.clone()
                } else {
                    resolve_nameref(sh, &base)
                };
                if let Some(var) = sh.vars.get(&target) {
                    if var.has(vars::READONLY) {
                        err(
                            sh,
                            "unset",
                            &format!("{target}: cannot unset: readonly variable"),
                        )
                        .await?;
                        status = 1;
                        continue;
                    }
                    let footprint = var.footprint();
                    sh.hub.borrow_mut().release(footprint);
                    sh.vars.unset(&target);
                } else if !variables && sh.functions.contains_key(&target) {
                    if sh.readonly_functions.contains(&target) {
                        let message = format!("{target}: cannot unset: readonly function");
                        err(sh, "unset", &message).await?;
                        status = 1;
                        continue;
                    }
                    sh.functions.remove(&target);
                } else {
                    sh.vars.unset(&target);
                }
            }
            None => {
                // Without -v bash tries such a NAME as a function, which is no error.
                if variables {
                    err(sh, "unset", &format!("`{arg}': not a valid identifier")).await?;
                    status = 1;
                }
            }
        }
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// Positional parameters and options
// ---------------------------------------------------------------------------

async fn shift(sh: &mut Shell, args: &[String]) -> Status {
    let count = match args.first() {
        Some(text) => match text.parse::<i64>() {
            Ok(n) if n >= 0 => usize::try_from(n).unwrap_or(usize::MAX),
            Ok(_) => {
                err(sh, "shift", &format!("{text}: shift count out of range")).await?;
                return Ok(1);
            }
            Err(_) => {
                err(sh, "shift", &format!("{text}: numeric argument required")).await?;
                return Ok(2);
            }
        },
        None => 1,
    };
    if count > sh.positional.len() {
        if sh.options.shopt("shift_verbose") {
            err(sh, "shift", &format!("{count}: shift count out of range")).await?;
        }
        return Ok(1);
    }
    sh.positional.drain(..count);
    Ok(0)
}

async fn getopts(sh: &mut Shell, args: &[String]) -> Status {
    let Some((mut args, operands)) = options(sh, "getopts", &GETOPTS_OPTIONS, args).await? else {
        return Ok(2);
    };
    args.extend(operands);
    let args = args.as_slice();
    let (Some(spec), Some(name)) = (args.first().cloned(), args.get(1).cloned()) else {
        err(sh, "getopts", "usage: getopts optstring name [arg ...]").await?;
        return Ok(2);
    };
    let params: Vec<String> = if args.len() > 2 {
        args.get(2..).unwrap_or_default().to_vec()
    } else {
        sh.positional.clone()
    };
    let silent = spec.starts_with(':');
    let spec_chars: Vec<char> = spec.trim_start_matches(':').chars().collect();
    let mut optind: usize = sh
        .get_var("OPTIND")
        .and_then(|v| v.parse().ok())
        .unwrap_or(1)
        .max(1);
    if sh.getopts_char > 0 && optind != sh.getopts_optind {
        sh.getopts_char = 0;
    }
    let finish = |sh: &mut Shell, optind: usize| {
        sh.getopts_optind = optind;
        sh.set_plain("OPTIND", &optind.to_string());
    };
    let Some(current) = params.get(optind.saturating_sub(1)).cloned() else {
        sh.getopts_char = 0;
        finish(sh, optind);
        assign_scalar(sh, &name, "?".to_owned(), false).await?;
        return Ok(1);
    };
    if sh.getopts_char == 0 {
        if current == "--" {
            sh.getopts_char = 0;
            finish(sh, optind.saturating_add(1));
            assign_scalar(sh, &name, "?".to_owned(), false).await?;
            return Ok(1);
        }
        if !current.starts_with('-') || current == "-" {
            finish(sh, optind);
            assign_scalar(sh, &name, "?".to_owned(), false).await?;
            return Ok(1);
        }
        sh.getopts_char = 1;
    }
    let chars: Vec<char> = current.chars().collect();
    let Some(&option) = chars.get(sh.getopts_char) else {
        sh.getopts_char = 0;
        finish(sh, optind.saturating_add(1));
        return Box::pin(getopts(sh, args)).await;
    };
    sh.getopts_char = sh.getopts_char.saturating_add(1);
    let at_end = sh.getopts_char >= chars.len();
    if at_end {
        sh.getopts_char = 0;
        optind = optind.saturating_add(1);
    }
    let position = spec_chars.iter().position(|c| *c == option && *c != ':');
    match position {
        None => {
            finish(sh, optind);
            if silent {
                assign_scalar(sh, &name, "?".to_owned(), false).await?;
                set_value(sh, "OPTARG", Value::Scalar(option.to_string()))?;
            } else {
                getopts_complain(sh, &format!("illegal option -- {}", option)).await?;
                assign_scalar(sh, &name, "?".to_owned(), false).await?;
                sh.vars.unset("OPTARG");
            }
            Ok(0)
        }
        Some(at) => {
            let takes_argument = spec_chars.get(at.saturating_add(1)) == Some(&':');
            if takes_argument {
                let argument = if !at_end {
                    let rest: String = chars
                        .get(sh.getopts_char..)
                        .unwrap_or_default()
                        .iter()
                        .collect();
                    sh.getopts_char = 0;
                    optind = optind.saturating_add(1);
                    Some(rest)
                } else {
                    let value = params.get(optind.saturating_sub(1)).cloned();
                    if value.is_some() {
                        optind = optind.saturating_add(1);
                    }
                    value
                };
                finish(sh, optind);
                match argument {
                    Some(argument) => {
                        set_value(sh, "OPTARG", Value::Scalar(argument))?;
                        assign_scalar(sh, &name, option.to_string(), false).await?;
                    }
                    None => {
                        if silent {
                            assign_scalar(sh, &name, ":".to_owned(), false).await?;
                            set_value(sh, "OPTARG", Value::Scalar(option.to_string()))?;
                        } else {
                            getopts_complain(
                                sh,
                                &format!("option requires an argument -- {}", option),
                            )
                            .await?;
                            assign_scalar(sh, &name, "?".to_owned(), false).await?;
                            sh.vars.unset("OPTARG");
                        }
                    }
                }
            } else {
                finish(sh, optind);
                assign_scalar(sh, &name, option.to_string(), false).await?;
                sh.vars.unset("OPTARG");
            }
            Ok(0)
        }
    }
}

/// A getopts diagnostic, named by `$0` as bash names it, and silenced by `OPTERR=0`.
async fn getopts_complain(sh: &mut Shell, message: &str) -> Result<(), Flow> {
    if sh.get_var("OPTERR").is_some_and(|v| v.trim() == "0") {
        return Ok(());
    }
    let text = format!("{}: {message}\n", sh.arg0);
    sh.error_text(&text).await?;
    Ok(())
}

async fn set(sh: &mut Shell, args: &[String]) -> Status {
    if args.is_empty() {
        let mut lines = String::new();
        for name in sh.vars.names() {
            if let Some(var) = sh.vars.get(&name)
                && let Some(Value::Scalar(text)) = &var.value
            {
                lines.push_str(&format!("{}={}\n", name, quote::trace(text)));
            }
        }
        out(sh, &lines).await?;
        return Ok(0);
    }
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        if arg == "--" {
            sh.positional = args.get(index..).unwrap_or_default().to_vec();
            return Ok(0);
        }
        if arg == "-" {
            sh.options.xtrace = false;
            sh.options.verbose = false;
            if index < args.len() {
                sh.positional = args.get(index..).unwrap_or_default().to_vec();
            }
            return Ok(0);
        }
        let (on, flags) = match arg.strip_prefix('-') {
            Some(flags) => (true, flags),
            None => match arg.strip_prefix('+') {
                Some(flags) => (false, flags),
                None => {
                    sh.positional = args
                        .get(index.saturating_sub(1)..)
                        .unwrap_or_default()
                        .to_vec();
                    return Ok(0);
                }
            },
        };
        for flag in flags.chars() {
            if flag == 'o' {
                match args.get(index) {
                    Some(name) => {
                        index = index.saturating_add(1);
                        match sh.options.set_option(name) {
                            Some(slot) => *slot = on,
                            None => {
                                err(sh, "set", &format!("{name}: invalid option name")).await?;
                                return Ok(2);
                            }
                        }
                    }
                    None => {
                        list_set_options(sh, on).await?;
                    }
                }
                continue;
            }
            match Options::letter_name(flag).and_then(|name| sh.options.set_option(name)) {
                Some(slot) => *slot = on,
                None => {
                    if flag != 'H' {
                        err(sh, "set", &format!("-{flag}: invalid option")).await?;
                        return Ok(2);
                    }
                }
            }
        }
    }
    Ok(0)
}

async fn list_set_options(sh: &mut Shell, verbose: bool) -> Result<(), Flow> {
    let mut lines = String::new();
    for name in Options::set_names() {
        let on = sh.options.get_set_option(name).unwrap_or(false);
        if verbose {
            lines.push_str(&format!(
                "{:<15}\t{}\n",
                name,
                if on { "on" } else { "off" }
            ));
        } else {
            lines.push_str(&format!("set {}o {}\n", if on { "-" } else { "+" }, name));
        }
    }
    out(sh, &lines).await
}

async fn shopt(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, names)) = options(sh, "shopt", &SHOPT_OPTIONS, args).await? else {
        return Ok(2);
    };
    let mut set_on = None;
    let mut quiet = false;
    let mut print = false;
    let mut set_style = false;
    for flag in &flags {
        match flag.as_str() {
            "-s" => set_on = Some(true),
            "-u" => set_on = Some(false),
            "-q" => quiet = true,
            "-p" => print = true,
            "-o" => set_style = true,
            _ => {}
        }
    }
    let mut status = 0;
    if set_style {
        for name in &names {
            match set_on {
                Some(on) => match sh.options.set_option(name) {
                    Some(slot) => *slot = on,
                    None => {
                        err(sh, "shopt", &format!("{name}: invalid option name")).await?;
                        status = 1;
                    }
                },
                None => {
                    let on = sh.options.get_set_option(name);
                    match on {
                        Some(on) => {
                            if !quiet {
                                let text = if print {
                                    format!("set {}o {}\n", if on { "-" } else { "+" }, name)
                                } else {
                                    format!("{:<20}\t{}\n", name, if on { "on" } else { "off" })
                                };
                                out(sh, &text).await?;
                            }
                            if !on {
                                status = 1;
                            }
                        }
                        None => {
                            err(sh, "shopt", &format!("{name}: invalid option name")).await?;
                            status = 1;
                        }
                    }
                }
            }
        }
        return Ok(status);
    }
    let all: Vec<&str> = SHOPT_DEFAULTS.iter().map(|(name, _)| *name).collect();
    let selected: Vec<String> = if names.is_empty() {
        all.iter().map(|s| (*s).to_owned()).collect()
    } else {
        names.clone()
    };
    for name in selected {
        let Some(known) = all.iter().find(|n| **n == name).copied() else {
            err(sh, "shopt", &format!("{name}: invalid shell option name")).await?;
            status = 1;
            continue;
        };
        match set_on {
            Some(on) => {
                if names.is_empty() {
                    continue;
                }
                sh.options.shopt.insert(known, on);
            }
            None => {
                let on = sh.options.shopt(known);
                if names.is_empty() && !print && quiet {
                    continue;
                }
                if !quiet {
                    let text = if print {
                        format!("shopt {} {}\n", if on { "-s" } else { "-u" }, known)
                    } else {
                        format!("{:<20}\t{}\n", known, if on { "on" } else { "off" })
                    };
                    out(sh, &text).await?;
                }
                if !on {
                    status = 1;
                }
            }
        }
    }
    if set_on.is_some() && names.is_empty() {
        // `shopt -s` alone lists the options that are on.
        for name in all {
            let on = sh.options.shopt(name);
            if Some(on) == set_on {
                out(
                    sh,
                    &format!("{:<20}\t{}\n", name, if on { "on" } else { "off" }),
                )
                .await?;
            }
        }
        return Ok(0);
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// type, command, wait
// ---------------------------------------------------------------------------

/// `type`: a keyword, a function or a builtin, and a builtin is either bash's
/// own or a name the line's table runs, at no path. `-p` prints only a file
/// and `-P` counts only a file, and no command word of the shell is one. As in
/// bash, the last of `-t`, `-p` and `-P` decides what is printed, and `-P` holds.
async fn type_builtin(sh: &mut Shell, args: &[String]) -> Status {
    let mut terse = false;
    let mut all = false;
    let mut quiet = false;
    let mut path_forced = false;
    let mut no_functions = false;
    let mut names = Vec::new();
    // Options come first and a cluster is read flag by flag; `-type`, `-path`, `-all` are bash's.
    let mut rest = args.iter();
    for arg in rest.by_ref() {
        let letters = match arg.as_str() {
            "--" => "",
            "-type" => "t",
            "-path" => "p",
            "-all" => "a",
            word => match word.strip_prefix('-').filter(|l| !l.is_empty()) {
                Some(letters) => letters,
                None => {
                    names.push(word.to_owned());
                    break;
                }
            },
        };
        if letters.is_empty() {
            break;
        }
        for letter in letters.chars() {
            match letter {
                't' => (terse, quiet) = (true, false),
                'a' => all = true,
                'p' => (terse, quiet) = (false, true),
                'P' => (terse, quiet, path_forced) = (false, true, true),
                'f' => no_functions = true,
                other => {
                    err(sh, "type", &format!("-{other}: invalid option")).await?;
                    err_usage(sh, "type", "type [-afptP] name [name ...]").await?;
                    return Ok(2);
                }
            }
        }
    }
    names.extend(rest.cloned());
    let mut status = 0;
    for name in names {
        let mut found = false;
        if KEYWORDS.contains(&name.as_str()) && !path_forced {
            if !quiet {
                out(
                    sh,
                    &if terse {
                        "keyword\n".to_owned()
                    } else {
                        format!("{name} is a shell keyword\n")
                    },
                )
                .await?;
            }
            found = true;
            if !all {
                continue;
            }
        }
        if let Some(def) = sh.functions.get(&name).cloned()
            && !path_forced
            && !no_functions
        {
            if !quiet {
                let text = if terse {
                    "function\n".to_owned()
                } else {
                    format!(
                        "{name} is a function\n{}\n",
                        super::deparse::function(&def, &sh.source)
                    )
                };
                out(sh, &text).await?;
            }
            found = true;
            if !all {
                continue;
            }
        }
        if is_shell_builtin(sh, &name) && !path_forced {
            if !quiet {
                out(
                    sh,
                    &if terse {
                        "builtin\n".to_owned()
                    } else {
                        format!("{name} is a shell builtin\n")
                    },
                )
                .await?;
            }
            found = true;
        }
        if !found {
            if !terse && !quiet {
                err(sh, "type", &format!("{name}: not found")).await?;
            }
            status = 1;
        }
    }
    Ok(status)
}

async fn command(ctx: &Ctx<'_>, sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, rest)) = options(sh, "command", &COMMAND_OPTIONS, args).await? else {
        return Ok(2);
    };
    let mut describe = None;
    for flag in &flags {
        match flag.as_str() {
            "-v" => describe = Some(false),
            "-V" => describe = Some(true),
            _ => {}
        }
    }
    if let Some(verbose) = describe {
        let source = sh.source.clone();
        let mut found = rest.is_empty();
        for name in &rest {
            let line = if sh.functions.contains_key(name) {
                if verbose {
                    format!(
                        "{name} is a function\n{}\n",
                        sh.functions
                            .get(name)
                            .map(|d| super::deparse::function(d, &source))
                            .unwrap_or_default()
                    )
                } else {
                    format!("{name}\n")
                }
            } else if KEYWORDS.contains(&name.as_str()) {
                if verbose {
                    format!("{name} is a shell keyword\n")
                } else {
                    format!("{name}\n")
                }
            } else if is_shell_builtin(sh, name) {
                if verbose {
                    format!("{name} is a shell builtin\n")
                } else {
                    format!("{name}\n")
                }
            } else {
                if verbose {
                    err(sh, "command", &format!("{name}: not found")).await?;
                }
                continue;
            };
            found = true;
            out(sh, &line).await?;
        }
        // One name found is success, as bash counts it.
        return Ok(i32::from(!found));
    }
    let Some(name) = rest.first().cloned() else {
        return Ok(0);
    };
    if is_builtin(&name) {
        let args = rest.iter().map(|w| Expanded::Field(w.clone())).collect();
        return Box::pin(run(ctx, sh, &name, rest, args)).await;
    }
    run_program(ctx, sh, &name, rest).await
}

async fn wait(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, targets)) = options(sh, "wait", &WAIT_OPTIONS, args).await? else {
        return Ok(2);
    };
    let args = flags.as_slice();
    let mut any = false;
    let mut store: Option<String> = None;
    let mut index = 0;
    while let Some(arg) = args.get(index) {
        index = index.saturating_add(1);
        match arg.as_str() {
            "-n" => any = true,
            "-f" => {}
            "-p" => {
                store = args.get(index).cloned();
                index = index.saturating_add(1);
            }
            _ => {}
        }
    }
    let jobs = sh.jobs.clone();
    let pids: Vec<u32> = if targets.is_empty() {
        jobs.iter().map(|job| job.pid).collect()
    } else {
        let mut pids = Vec::new();
        for target in &targets {
            let pid = if let Some(number) = target.strip_prefix('%') {
                number
                    .parse::<usize>()
                    .ok()
                    .and_then(|n| jobs.iter().find(|j| j.id == n))
                    .map(|j| j.pid)
            } else if let Ok(pid) = target.parse::<u32>() {
                Some(pid)
            } else {
                err(
                    sh,
                    "wait",
                    &format!("`{target}': not a pid or valid job spec"),
                )
                .await?;
                return Ok(1);
            };
            match pid {
                Some(pid) if sh.hub.borrow().job_status.contains_key(&pid) => pids.push(pid),
                _ => {
                    err(
                        sh,
                        "wait",
                        &format!("pid {target} is not a child of this shell"),
                    )
                    .await?;
                    return Ok(127);
                }
            }
        }
        pids
    };
    let hub = sh.hub.clone();
    let mut status = 0;
    if any {
        let done = std::future::poll_fn(|_| {
            let hub = hub.borrow();
            match pids.iter().find_map(|pid| {
                hub.job_status
                    .get(pid)
                    .copied()
                    .flatten()
                    .map(|s| (*pid, s))
            }) {
                Some(found) => std::task::Poll::Ready(Some(found)),
                None if pids.is_empty() => std::task::Poll::Ready(None),
                None => std::task::Poll::Pending,
            }
        })
        .await;
        return match done {
            Some((pid, code)) => {
                if let Some(name) = store {
                    set_value(sh, &name, Value::Scalar(pid.to_string()))?;
                }
                sh.jobs.retain(|job| job.pid != pid);
                Ok(code)
            }
            None => Ok(127),
        };
    }
    for pid in &pids {
        let code =
            std::future::poll_fn(
                |_| match hub.borrow().job_status.get(pid).copied().flatten() {
                    Some(code) => std::task::Poll::Ready(code),
                    None => std::task::Poll::Pending,
                },
            )
            .await;
        status = code;
        if let Some(name) = &store {
            set_value(sh, name, Value::Scalar(pid.to_string()))?;
        }
    }
    if targets.is_empty() {
        sh.jobs.clear();
        return Ok(0);
    }
    sh.jobs.retain(|job| !pids.contains(&job.pid));
    Ok(status)
}

/// `select name in words; do list; done`: a menu on standard error, a choice from standard input.
pub async fn run_select(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    name: &str,
    items: Vec<String>,
    body: &List,
) -> Status {
    let mut status = 0;
    loop {
        let mut menu = String::new();
        for (index, item) in items.iter().enumerate() {
            menu.push_str(&format!("{}) {}\n", index.saturating_add(1), item));
        }
        sh.error_text(&menu).await?;
        let prompt = sh.get_var("PS3").unwrap_or_else(|| "#? ".to_owned());
        sh.error_text(&prompt).await?;
        let record = match read_record(sh, 0, Some(b'\n'), None).await? {
            Ok(Some(record)) => record,
            Ok(None) => return Ok(1),
            Err(error) => {
                err(sh, "select", &format!("read error: 0: {}", error.message())).await?;
                return Ok(1);
            }
        };
        if record.eof && record.bytes.is_empty() {
            sh.error_text("\n").await?;
            return Ok(1);
        }
        let reply = String::from_utf8_lossy(&record.bytes).into_owned();
        set_value(sh, "REPLY", Value::Scalar(reply.clone()))?;
        let choice = reply
            .trim()
            .parse::<usize>()
            .ok()
            .and_then(|n| n.checked_sub(1))
            .and_then(|n| items.get(n))
            .cloned();
        assign_scalar(sh, name, choice.unwrap_or_default(), false).await?;
        match exec::exec_list(ctx, sh, body).await {
            Ok(code) => status = code,
            Err(Flow::Break(_)) => return Ok(status),
            Err(Flow::Continue(_)) => {}
            Err(flow) => return Err(flow),
        }
        if record.eof {
            return Ok(status);
        }
    }
}

/// Keep unused helpers referenced for future builtins.
#[allow(dead_code)]
fn unused(ctx: &Ctx<'_>, sh: &mut Shell, word: &crate::syntax::ast::Word) {
    let _ = (ctx, sh, word, subscript);
}
