//! The builtins: every name bash itself runs, run here with no request
//! except where the builtin touches a file or a stream.

use std::collections::BTreeMap;

use super::exec::{
    self, Ctx, ExecOutcome, Expanded, Flow, Index, Runnable, Status, absolute, assign_array,
    assign_element, assign_scalar, call_function, execute_request, lookup_all_runnable,
    lookup_first_runnable, resolve_nameref, run_program, run_program_with_path,
    run_refused_builtin, set_value, subscript, write_or_die,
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
use crate::syntax::{KEYWORDS, is_name};

const BUILTINS: &[&str] = &[
    ":",
    ".",
    "[",
    "alias",
    "bash",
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
    "sh",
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

pub fn is_builtin(name: &str) -> bool {
    BUILTINS.contains(&name)
}

/// Every name of bash's builtins, in byte order.
pub fn builtin_names() -> &'static [&'static str] {
    BUILTINS
}

/// A builtin of the shell: one of bash's own, or a name the line's table runs.
/// Either is a command word the shell runs itself, at no path.
pub(crate) fn is_shell_builtin(sh: &Shell, name: &str) -> bool {
    is_held_builtin(sh, name) || sh.programs.contains_key(name)
}

/// A builtin of bash this shell's caller may run: one its line was not handed as refused.
pub(crate) fn is_held_builtin(sh: &Shell, name: &str) -> bool {
    is_builtin(name) && !sh.refused_builtins.contains(name)
}

pub fn is_special(name: &str) -> bool {
    SPECIAL.contains(&name)
}

/// Write text to standard output.
async fn out(sh: &mut Shell, text: &str) -> Result<(), Flow> {
    write_or_die(sh, 1, text.as_bytes()).await.map(|_| ())
}

async fn err(sh: &mut Shell, name: &str, message: &str) -> Result<(), Flow> {
    sh.error_line(&format!("{name}: {message}")).await?;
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
        let text = manuals::manual_of(&sh.manual_env(), name).unwrap_or_default();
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
                        sh.exec.break_status = Some(1);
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
            if sh.refused_builtins.contains(&target) {
                return run_refused_builtin(ctx, sh, &target, rest.clone()).await;
            }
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
        "bash" | "sh" => bash_builtin(sh, name, &rest).await,
        "wait" => wait(sh, &rest).await,
        "kill" => {
            err(sh, "kill", "signals are not supported").await?;
            Ok(1)
        }
        "hash" => hash_builtin(sh, &rest).await,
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
        let env = sh.manual_env();
        let text = if short {
            manuals::listing_long(&env)
        } else {
            manuals::listing(&env)
        };
        out(sh, &text).await?;
        return Ok(0);
    }
    let mut matched = false;
    for name in names {
        let Some(manual) = manuals::manual_of(&sh.manual_env(), name) else {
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

mod control;
mod declare;
mod nav;
mod read;

pub use control::run_select;
use control::{command, getopts, set, shift, shopt, type_builtin, wait};
use declare::{declare, unset};
use nav::{cd, dirs, popd, pushd};
pub(crate) use read::read_answer;
use read::{mapfile, read, read_record};

/// Read the options before the first operand or `--` as bash's builtins do, a cluster letter
/// by letter. The options come back one to a word with each value its own word, beside the
/// operands; an unknown letter is refused with bash's message and usage, and gives `None`.
pub(super) async fn options(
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

pub(super) async fn refuse_usage(
    sh: &mut Shell,
    name: &str,
    table: &OptionTable,
) -> Result<(), Flow> {
    let usage = format!("{name} {}", table.usage);
    err_usage(sh, name, usage.trim_end()).await
}

pub(super) async fn err_usage(sh: &mut Shell, name: &str, usage: &str) -> Result<(), Flow> {
    sh.error_text(&format!("{name}: usage: {usage}\n")).await?;
    Ok(())
}

/// The options a builtin of bash reads: its letters, those of them that take a value, and
/// bash's usage line for it after the builtin's name.
pub(super) struct OptionTable {
    pub(super) letters: &'static str,
    pub(super) valued: &'static str,
    pub(super) usage: &'static str,
}

pub(super) const PWD_OPTIONS: OptionTable = OptionTable {
    letters: "LP",
    valued: "",
    usage: "[-LP]",
};
pub(super) const CD_OPTIONS: OptionTable = OptionTable {
    letters: "LPe",
    valued: "",
    usage: "[-L|[-P [-e]]] [-@] [dir]",
};
pub(super) const UNSET_OPTIONS: OptionTable = OptionTable {
    letters: "fvn",
    valued: "",
    usage: "[-f] [-v] [-n] [name ...]",
};
pub(super) const GETOPTS_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "optstring name [arg ...]",
};
pub(super) const TIMES_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "",
};
pub(super) const HASH_OPTIONS: OptionTable = OptionTable {
    letters: "dlrt",
    valued: "p",
    usage: "[-lr] [-p pathname] [-dt] [name ...]",
};
pub(super) const WAIT_OPTIONS: OptionTable = OptionTable {
    letters: "nf",
    valued: "p",
    usage: "[-fn] [-p var] [id ...]",
};
pub(super) const COMMAND_OPTIONS: OptionTable = OptionTable {
    letters: "pvV",
    valued: "",
    usage: "[-pVv] command [arg ...]",
};
pub(super) const BUILTIN_OPTIONS: OptionTable = OptionTable {
    letters: "",
    valued: "",
    usage: "[shell-builtin [arg ...]]",
};
pub(super) const MAPFILE_OPTIONS: OptionTable = OptionTable {
    letters: "t",
    valued: "dnOsuCc",
    usage: "[-d delim] [-n count] [-O origin] [-s count] [-t] [-u fd] [-C callback] [-c quantum] [array]",
};
pub(super) const UMASK_OPTIONS: OptionTable = OptionTable {
    letters: "pS",
    valued: "",
    usage: "[-p] [-S] [mode]",
};
pub(super) const SHOPT_OPTIONS: OptionTable = OptionTable {
    letters: "pqsuo",
    valued: "",
    usage: "[-pqsu] [-o] [optname ...]",
};

/// `bash FILE [WORD...]` and `sh FILE [WORD...]`: run a file the caller may read, with no
/// executable bit or `#!` required. Every other form (`-c`, `-s`, options before `FILE`, or no
/// file) is refused with status 2 and words that say what to type instead.
async fn bash_builtin(sh: &mut Shell, name: &str, args: &[String]) -> Status {
    let mut rest = args;
    if let Some(first) = rest.first() {
        if first == "--" {
            rest = rest.get(1..).unwrap_or_default();
        } else if first == "-c"
            || (first.starts_with('-')
                && first.len() > 1
                && first.contains('c')
                && !first.starts_with("--"))
        {
            err(sh, name, "-c: not taken; type the line itself").await?;
            return Ok(2);
        } else if first == "-s" || first == "-" {
            err(
                sh,
                name,
                &format!("{first}: not taken; pass a file or type the line itself"),
            )
            .await?;
            return Ok(2);
        } else if first.starts_with('-') {
            err(
                sh,
                name,
                &format!("{first}: invalid option; set options inside the file with set"),
            )
            .await?;
            return Ok(2);
        }
    }
    let Some((file_arg, script_args)) = rest.split_first() else {
        err(sh, name, "a file is required; type the line itself").await?;
        return Ok(2);
    };
    if file_arg.is_empty() {
        err(sh, name, ": No such file or directory").await?;
        return Ok(127);
    }
    let full = absolute(sh, file_arg);
    if file_arg.len() > 1 && file_arg.ends_with('/') {
        return match sh.stat_path(&full).await? {
            Reply::Stat {
                kind: EntryKind::File,
                ..
            } => {
                err(sh, name, &format!("{file_arg}: Not a directory")).await?;
                Ok(126)
            }
            Reply::Stat {
                kind: EntryKind::Directory,
                ..
            } => {
                err(sh, name, &format!("{file_arg}: Is a directory")).await?;
                Ok(126)
            }
            Reply::Error(HostError::NotFound) => {
                err(sh, name, &format!("{file_arg}: No such file or directory")).await?;
                Ok(127)
            }
            Reply::Error(error) => {
                err(sh, name, &format!("{file_arg}: {}", error.message())).await?;
                Ok(126)
            }
            _ => {
                err(sh, name, &format!("{file_arg}: No such file or directory")).await?;
                Ok(127)
            }
        };
    }
    match execute_request(
        sh,
        name,
        full,
        script_args.to_vec(),
        true,
        Some(file_arg.clone()),
    )
    .await?
    {
        ExecOutcome::Ran(status) => Ok(status),
        ExecOutcome::Refused { status, message } => {
            err(sh, name, &format!("{file_arg}: {message}")).await?;
            Ok(status)
        }
        ExecOutcome::NotFound => {
            err(sh, name, &format!("{file_arg}: No such file or directory")).await?;
            Ok(127)
        }
        ExecOutcome::NotRunnable(reason) => {
            err(sh, name, &format!("{file_arg}: {}", reason.message())).await?;
            Ok(126)
        }
    }
}

/// `hash`: remembers nothing and reports what is found now on `PATH`.
async fn hash_builtin(sh: &mut Shell, args: &[String]) -> Status {
    let Some((flags, rest)) = options(sh, "hash", &HASH_OPTIONS, args).await? else {
        return Ok(2);
    };
    let mut show_targets = false;
    let mut clear_only = false;
    let mut list_format = false;
    let mut delete_or_path = false;
    let mut index = 0usize;
    while let Some(flag) = flags.get(index) {
        index = index.saturating_add(1);
        match flag.as_str() {
            "-t" => show_targets = true,
            "-r" => clear_only = true,
            "-l" => list_format = true,
            "-d" => delete_or_path = true,
            "-p" => {
                delete_or_path = true;
                index = index.saturating_add(1);
            }
            _ => {}
        }
    }
    if show_targets {
        if rest.is_empty() {
            err(sh, "hash", "-t: option requires an argument").await?;
            return Ok(1);
        }
        let multi = rest.len() > 1;
        let mut status = 0;
        for name in &rest {
            if KEYWORDS.contains(&name.as_str())
                || sh.functions.contains_key(name)
                || is_shell_builtin(sh, name)
            {
                err(sh, "hash", &format!("{name}: not found")).await?;
                status = 1;
                continue;
            }
            match lookup_first_runnable(sh, name, false).await? {
                Runnable::Found(Some(path)) => {
                    let line = if multi {
                        format!("{name}\t{path}\n")
                    } else {
                        format!("{path}\n")
                    };
                    out(sh, &line).await?;
                }
                Runnable::Found(None) => {
                    err(sh, "hash", &format!("{name}: not found")).await?;
                    status = 1;
                }
                Runnable::Refused(words) => {
                    err(sh, "hash", &format!("{name}: {words}")).await?;
                    status = 1;
                }
            }
        }
        return Ok(status);
    }
    if rest.is_empty() {
        if !clear_only && !delete_or_path && !list_format {
            out(sh, "hash: hash table empty\n").await?;
        }
        return Ok(0);
    }
    if delete_or_path {
        return Ok(0);
    }
    let mut status = 0;
    for name in &rest {
        if sh.functions.contains_key(name) || is_shell_builtin(sh, name) {
            continue;
        }
        let words = match lookup_first_runnable(sh, name, false).await? {
            Runnable::Found(Some(_)) => continue,
            Runnable::Found(None) => "not found".to_owned(),
            Runnable::Refused(words) => words,
        };
        err(sh, "hash", &format!("{name}: {words}")).await?;
        status = 1;
    }
    Ok(status)
}
