//! The programs that run another: `xargs`, `timeout` and `env` with a
//! command. Each hands the machine an argument vector, and the machine runs
//! it as a utility (`machine::children`): a builtin, a library program or a
//! host program by its first word, never a function, with its other words
//! intact. A name nothing answers to is reported by the program that asked,
//! with status 127; a path to a file or a directory, with 126.
//!
//! `xargs [OPTION]... [COMMAND [ARG]...]` serves `-n N`/`--max-args=N`,
//! `-I R`/`--replace[=R]` (`{}` when no `R`), `-0`/`--null`,
//! `-d D`/`--delimiter=D` (one character, or `\n`, `\t`, `\0`, `\\`),
//! `-r`/`--no-run-if-empty`, `-t`/`--verbose`, and `-P N`/`--max-procs=N`,
//! accepted and run one command at a time. The command is `echo` when none is
//! given. Items are split at blanks and newlines, with `'`, `"` and `\`
//! quoting, unless `-0` or `-d` names the one delimiter; under `-I` each line
//! is one item, read with the same quoting, its inner blanks kept. A batch
//! holds at most `-n` items and at most 128 KiB of arguments, and is built as
//! it runs. `-n` and `-I` together keep the later, with GNU's warning; `-n1`
//! after `-I` keeps the replacement. Each command's input is empty.
//! Status: 0, or 123 when a command exited 1 to 254, 124 when one exited 255
//! (which stops it), 127 when the command is not found, 1 on a misuse or an
//! unfinished quote. `-L`, `-s`, `-E`, `-a`, `-p`, `-x`, `-i` are not
//! supported.
//!
//! `timeout [OPTION] DURATION COMMAND [ARG]...` serves `-s SIGNAL`/`--signal`,
//! `-k DURATION`/`--kill-after`, `--preserve-status`, `--foreground` and
//! `-v`/`--verbose`; `-s` names a signal Linux knows, or is refused with 125, and
//! `-v` names it when the interval passes. A duration is a `sleep`
//! interval; 0 runs the command unbounded. The interval bounds what the command
//! and everything it starts wait on the host's clock, never a sibling pipeline
//! stage: a command that would wait past it is stopped
//! there, and `timeout` exits 124 (128 and the signal's number with `-s KILL` or
//! `--preserve-status`). Its verb
//! calls are bounded by the line's own deadline, not by the interval. Status
//! 125 on its own misuse, 127 when the command is not found.
//!
//! `env [--] [NAME=VALUE]... [COMMAND [ARG]...]` runs the command with each
//! `NAME` exported at `VALUE` in it alone; with no command it prints the
//! exported variables and the assignments, by name. Its options are those of
//! the `env` that prints, which serves none.

use super::Prog;
use super::clock::interval;
use super::pure;
use crate::machine::children::{self, Child};
use crate::machine::shell::Fd;
use crate::machine::{Ctx, Flow};

/// Bytes of arguments one batch of `xargs` may hold, the buffer GNU's reports on Linux.
pub const ARGV_BYTE_BUDGET: usize = 128 << 10;
/// `xargs` statuses, as GNU's: a command failed, a command exited 255, none found, a misuse.
const CHILD_FAILED: i32 = 123;
const CHILD_ABORTED: i32 = 124;
const NOT_FOUND: i32 = 127;
/// A path to a file or a directory, which is no command: 126, as for every program here.
const NOT_RUNNABLE: i32 = 126;
const XARGS_USAGE: i32 = 1;
/// GNU's warnings when `-I` and `-n` are both given: the later one wins.
const REPLACE_OVER_MAX_ARGS: &str = "warning: options --max-args and --replace/-I/-i are mutually exclusive, ignoring previous --max-args value";
const MAX_ARGS_OVER_REPLACE: &str = "warning: options --replace and --max-args/-n are mutually exclusive, ignoring previous --replace value";
/// `timeout` statuses, as GNU's: the interval passed, and its own failure.
const TIMED_OUT: i32 = 124;
const TIMEOUT_FAILED: i32 = 125;
/// `env`'s status when the command is not found.
const ENV_NOT_FOUND: i32 = 127;

// ---------------------------------------------------------------------------
// xargs
// ---------------------------------------------------------------------------

/// How `xargs` splits its input.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Split {
    Blanks,
    Delimiter(u8),
}

pub async fn xargs(ctx: &Ctx<'_>, prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut max_args: Option<usize> = None;
    let mut replace: Option<String> = None;
    let mut split = Split::Blanks;
    let mut skip_empty = false;
    let mut verbose = false;
    let mut index = 0usize;
    while let Some(arg) = args.get(index) {
        if arg == "--" {
            index = index.saturating_add(1);
            break;
        }
        if !arg.starts_with('-') || arg == "-" {
            break;
        }
        index = index.saturating_add(1);
        // Each option of the word: a long one, or each letter of a cluster, the last perhaps valued.
        let mut given: Vec<(char, Option<String>)> = Vec::new();
        if let Some(long) = arg.strip_prefix("--") {
            let (name, value) = match long.split_once('=') {
                Some((name, value)) => (name, Some(value.to_owned())),
                None => (long, None),
            };
            let letter = match name {
                "null" => '0',
                "delimiter" => 'd',
                "max-args" => 'n',
                "replace" => {
                    if max_args.take().is_some() {
                        prog.err(REPLACE_OVER_MAX_ARGS).await?;
                    }
                    replace = Some(value.unwrap_or_else(|| "{}".to_owned()));
                    continue;
                }
                "no-run-if-empty" => 'r',
                "verbose" => 't',
                "max-procs" => 'P',
                _ => {
                    return xargs_misuse(prog, &format!("unrecognized option '{arg}'")).await;
                }
            };
            given.push((letter, value));
        } else {
            for (at, letter) in arg.char_indices().skip(1) {
                if "nPId".contains(letter) {
                    let rest = arg.get(at.saturating_add(1)..).unwrap_or_default();
                    given.push((letter, (!rest.is_empty()).then(|| rest.to_owned())));
                    break;
                }
                given.push((letter, None));
            }
        }
        for (letter, attached) in given {
            match letter {
                '0' => split = Split::Delimiter(0),
                'r' => skip_empty = true,
                't' => verbose = true,
                'n' | 'P' | 'I' | 'd' => {
                    let text = match attached {
                        Some(text) => text,
                        None => {
                            let Some(text) = args.get(index).cloned() else {
                                let message = format!("option requires an argument -- '{letter}'");
                                return xargs_misuse(prog, &message).await;
                            };
                            index = index.saturating_add(1);
                            text
                        }
                    };
                    match letter {
                        'n' => match text.parse::<usize>() {
                            Ok(0) => {
                                let message = "value 0 for -n option should be >= 1";
                                return xargs_misuse(prog, message).await;
                            }
                            // `-n1` is what `-I` implies, so it keeps the replacement.
                            Ok(1) if replace.is_some() => {}
                            Ok(count) => {
                                if replace.take().is_some() {
                                    prog.err(MAX_ARGS_OVER_REPLACE).await?;
                                }
                                max_args = Some(count);
                            }
                            Err(_) => {
                                let message = format!("invalid number \"{text}\" for -n option");
                                return xargs_misuse(prog, &message).await;
                            }
                        },
                        'P' => {
                            if text.parse::<u64>().is_err() {
                                let message = format!("invalid number \"{text}\" for -P option");
                                return xargs_misuse(prog, &message).await;
                            }
                        }
                        'I' => {
                            if max_args.take().is_some() {
                                prog.err(REPLACE_OVER_MAX_ARGS).await?;
                            }
                            replace = Some(text);
                        }
                        _ => match delimiter(&text) {
                            Some(byte) => split = Split::Delimiter(byte),
                            None => {
                                prog.err(&format!(
                                    "Invalid input delimiter specification {text}: the delimiter must be either a single character or an escape sequence starting with \\."
                                ))
                                .await?;
                                return Ok(XARGS_USAGE);
                            }
                        },
                    }
                }
                'L' | 's' | 'E' | 'e' | 'a' | 'p' | 'x' | 'i' | 'l' => {
                    prog.err(&format!("option '-{letter}' is not supported"))
                        .await?;
                    return Ok(XARGS_USAGE);
                }
                other => {
                    return xargs_misuse(prog, &format!("invalid option -- '{other}'")).await;
                }
            }
        }
    }
    let mut command: Vec<String> = args.get(index..).unwrap_or_default().to_vec();
    if command.is_empty() {
        command.push("echo".to_owned());
    }
    let input = match prog.stdin_all().await? {
        Ok(input) => input,
        Err(error) => {
            prog.err(&format!("-: {}", super::describe(error))).await?;
            return Ok(XARGS_USAGE);
        }
    };
    // As GNU's, the items before an unmatched quote still run, and the status is then 1.
    let (items, unmatched) = match items(&input, split, replace.is_some()) {
        Ok(items) => (items, false),
        Err((quote, items)) => {
            prog.err(&format!(
                "unmatched {quote} quote; by default quotes are special to xargs unless you use the -0 option"
            ))
            .await?;
            if items.is_empty() {
                return Ok(XARGS_USAGE);
            }
            (items, true)
        }
    };
    let fixed: usize = command.iter().map(|w| w.len().saturating_add(1)).sum();
    let mut status = 0;
    let mut next = 0usize;
    let mut ran_any = false;
    // Each command is built as it runs, so memory holds one command beside the input.
    loop {
        let words: Vec<String> = match &replace {
            Some(token) => {
                let Some(item) = items.get(next) else {
                    break;
                };
                next = next.saturating_add(1);
                let replaced = command
                    .iter()
                    .skip(1)
                    .map(|w| w.replace(token.as_str(), item));
                command.iter().take(1).cloned().chain(replaced).collect()
            }
            None => {
                let mut batch: Vec<String> = Vec::new();
                let mut bytes = fixed;
                while let Some(item) = items.get(next) {
                    let size = item.len().saturating_add(1);
                    let full = max_args.is_some_and(|max| batch.len() >= max)
                        || (!batch.is_empty() && bytes.saturating_add(size) > ARGV_BYTE_BUDGET);
                    if full {
                        break;
                    }
                    bytes = bytes.saturating_add(size);
                    batch.push(item.clone());
                    next = next.saturating_add(1);
                }
                if batch.is_empty() && (ran_any || skip_empty) {
                    break;
                }
                command.iter().cloned().chain(batch).collect()
            }
        };
        ran_any = true;
        if verbose {
            prog.sh
                .error_text(&format!("{}\n", words.join(" ")))
                .await?;
        }
        let name = words.first().cloned().unwrap_or_default();
        match children::run(ctx, prog.sh, words, Some(Fd::Null), &[]).await? {
            Child::Refused { status, message } => {
                prog.err(&format!("{name}: {message}")).await?;
                return Ok(status);
            }
            Child::NotFound => {
                prog.err(&format!(
                    "failed to run command ‘{name}’: No such file or directory"
                ))
                .await?;
                return Ok(NOT_FOUND);
            }
            Child::NotACommand => {
                prog.err(&format!(
                    "failed to run command ‘{name}’: Permission denied"
                ))
                .await?;
                return Ok(NOT_RUNNABLE);
            }
            Child::Ran(0) => {}
            Child::Ran(255) => {
                prog.err(&format!("{name}: exited with status 255; aborting"))
                    .await?;
                return Ok(CHILD_ABORTED);
            }
            Child::Ran(_) => status = CHILD_FAILED,
        }
        if prog.sh.bounds.reached() {
            break;
        }
    }
    Ok(if unmatched { XARGS_USAGE } else { status })
}

async fn xargs_misuse(prog: &mut Prog<'_>, message: &str) -> Result<i32, Flow> {
    super::usage(prog, message, XARGS_USAGE).await
}

/// The byte a `-d` names: one character, or a backslash escape.
fn delimiter(text: &str) -> Option<u8> {
    match text.as_bytes() {
        [byte] => Some(*byte),
        [b'\\', b'n'] => Some(b'\n'),
        [b'\\', b't'] => Some(b'\t'),
        [b'\\', b'0'] => Some(0),
        [b'\\', b'\\'] => Some(b'\\'),
        _ => None,
    }
}

/// The items of `xargs`'s input. In a line mode (`-I`) each line is one item, its leading
/// blanks dropped and its other blanks kept; quotes and backslashes are read in both modes. An
/// unfinished quote is the quote that is open.
/// The items of the input, or the quote left unmatched and the items before it.
fn items(
    input: &[u8],
    split: Split,
    lines: bool,
) -> Result<Vec<String>, (&'static str, Vec<String>)> {
    let text = String::from_utf8_lossy(input);
    if let Split::Delimiter(byte) = split {
        let mut items: Vec<String> = text.split(char::from(byte)).map(str::to_owned).collect();
        if items.last().is_some_and(String::is_empty) {
            items.pop();
        }
        return Ok(items);
    }
    let mut items = Vec::new();
    let mut current = String::new();
    let mut started = false;
    let mut chars = text.chars();
    while let Some(ch) = chars.next() {
        match ch {
            ' ' | '\t' if lines && started => current.push(ch),
            ' ' | '\t' | '\n' => {
                if started {
                    items.push(std::mem::take(&mut current));
                    started = false;
                }
            }
            '\'' | '"' => {
                started = true;
                loop {
                    match chars.next() {
                        Some(c) if c == ch => break,
                        Some('\n') | None => {
                            let quote = if ch == '\'' { "single" } else { "double" };
                            return Err((quote, items));
                        }
                        Some(c) => current.push(c),
                    }
                }
            }
            '\\' => {
                started = true;
                if let Some(next) = chars.next() {
                    current.push(next);
                }
            }
            other => {
                started = true;
                current.push(other);
            }
        }
    }
    if started {
        items.push(current);
    }
    Ok(items)
}

// ---------------------------------------------------------------------------
// timeout
// ---------------------------------------------------------------------------

pub async fn timeout(ctx: &Ctx<'_>, prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut preserve = false;
    let mut verbose = false;
    let mut signal = "TERM".to_owned();
    let mut index = 0usize;
    while let Some(arg) = args.get(index) {
        if arg == "--" {
            index = index.saturating_add(1);
            break;
        }
        if !arg.starts_with('-') || arg == "-" {
            break;
        }
        index = index.saturating_add(1);
        let name = arg.split_once('=').map_or(arg.as_str(), |(name, _)| name);
        match name {
            "--preserve-status" => preserve = true,
            "--foreground" => {}
            "-v" | "--verbose" => verbose = true,
            "-s" | "--signal" if !arg.contains('=') => {
                signal = args.get(index).cloned().unwrap_or_default();
                index = index.saturating_add(1);
            }
            "--signal" => signal = arg.split_once('=').map_or("", |(_, v)| v).to_owned(),
            "-k" => index = index.saturating_add(1),
            "--kill-after" if !arg.contains('=') => {
                index = index.saturating_add(1);
            }
            "--kill-after" => {}
            _ if arg.starts_with("-s") && arg.len() > 2 => {
                signal = arg.get(2..).unwrap_or_default().to_owned();
            }
            _ if arg.starts_with("-k") && arg.len() > 2 => {}
            _ if arg.starts_with("--") => {
                return timeout_misuse(prog, &format!("unrecognized option '{arg}'")).await;
            }
            _ => {
                let letter = arg.chars().nth(1).unwrap_or('-');
                return timeout_misuse(prog, &format!("invalid option -- '{letter}'")).await;
            }
        }
    }
    let Some((signal, number)) = signal_of(&signal) else {
        return timeout_misuse(prog, &format!("‘{signal}’: invalid signal")).await;
    };
    let rest = args.get(index..).unwrap_or_default();
    let [duration, command @ ..] = rest else {
        let hint = format!("Try '{} --help' for more information.\n", prog.name);
        prog.sh.error_text(&hint).await?;
        return Ok(TIMEOUT_FAILED);
    };
    let Some(millis) = interval(duration) else {
        return timeout_misuse(prog, &format!("invalid time interval ‘{duration}’")).await;
    };
    if command.is_empty() {
        let hint = format!("Try '{} --help' for more information.\n", prog.name);
        prog.sh.error_text(&hint).await?;
        return Ok(TIMEOUT_FAILED);
    }
    let bound = (millis > 0).then(|| prog.sh.bounds.open(millis));
    let ran = children::run(ctx, prog.sh, command.to_vec(), None, &[]).await;
    if bound.is_some() {
        prog.sh.bounds.close();
    }
    let reached = bound.is_some_and(|bound| bound.reached());
    match ran? {
        Child::Refused { status, message } => {
            let name = command.first().cloned().unwrap_or_default();
            prog.err(&format!("{name}: {message}")).await?;
            Ok(status)
        }
        Child::NotFound => {
            let name = command.first().cloned().unwrap_or_default();
            prog.err(&format!(
                "failed to run command ‘{name}’: No such file or directory"
            ))
            .await?;
            Ok(NOT_FOUND)
        }
        Child::NotACommand => {
            let name = command.first().cloned().unwrap_or_default();
            prog.err(&format!(
                "failed to run command ‘{name}’: Permission denied"
            ))
            .await?;
            Ok(NOT_RUNNABLE)
        }
        Child::Ran(_) if reached => {
            if verbose {
                let name = command.first().cloned().unwrap_or_default();
                prog.err(&format!("sending signal {signal} to command ‘{name}’"))
                    .await?;
            }
            // KILL cannot be caught, so the command dies of it, as `--preserve-status` reports any.
            Ok(if preserve || number == SIGKILL {
                SIGNALLED.saturating_add(number)
            } else {
                TIMED_OUT
            })
        }
        Child::Ran(status) => Ok(status),
    }
}

/// Linux's signals by name and number, as GNU's `timeout -s` reads them.
const SIGNALS: &[(&str, i32)] = &[
    ("HUP", 1),
    ("INT", 2),
    ("QUIT", 3),
    ("ILL", 4),
    ("TRAP", 5),
    ("ABRT", 6),
    ("IOT", 6),
    ("BUS", 7),
    ("FPE", 8),
    ("KILL", 9),
    ("USR1", 10),
    ("SEGV", 11),
    ("USR2", 12),
    ("PIPE", 13),
    ("ALRM", 14),
    ("TERM", 15),
    ("STKFLT", 16),
    ("CHLD", 17),
    ("CONT", 18),
    ("STOP", 19),
    ("TSTP", 20),
    ("TTIN", 21),
    ("TTOU", 22),
    ("URG", 23),
    ("XCPU", 24),
    ("XFSZ", 25),
    ("VTALRM", 26),
    ("PROF", 27),
    ("WINCH", 28),
    ("IO", 29),
    ("POLL", 29),
    ("PWR", 30),
    ("SYS", 31),
];
const SIGKILL: i32 = 9;
/// A command a signal ended exits 128 and the signal's number.
const SIGNALLED: i32 = 128;
/// The highest number GNU's `timeout -s` takes, Linux's last real-time signal.
const LAST_SIGNAL: i32 = 64;

/// A signal as `timeout -v` names it, upper case and no `SIG`, with its number; `None` for a
/// name or number Linux does not know.
fn signal_of(given: &str) -> Option<(String, i32)> {
    if let Ok(number) = given.parse::<i32>() {
        if !(0..=LAST_SIGNAL).contains(&number) {
            return None;
        }
        let name = SIGNALS.iter().find(|(_, n)| *n == number);
        return Some((
            name.map_or_else(|| number.to_string(), |(name, _)| (*name).to_owned()),
            number,
        ));
    }
    let upper = given.to_ascii_uppercase();
    let bare = upper.strip_prefix("SIG").unwrap_or(&upper);
    SIGNALS
        .iter()
        .find(|(name, _)| *name == bare)
        .map(|(name, number)| ((*name).to_owned(), *number))
}

async fn timeout_misuse(prog: &mut Prog<'_>, message: &str) -> Result<i32, Flow> {
    super::usage(prog, message, TIMEOUT_FAILED).await
}

// ---------------------------------------------------------------------------
// env with a command
// ---------------------------------------------------------------------------

pub async fn env(ctx: &Ctx<'_>, prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    let mut rest = args;
    if let [first, tail @ ..] = rest
        && first == "--"
    {
        rest = tail;
    } else if rest.first().is_some_and(|first| first.starts_with('-')) {
        return pure::env(prog, args).await;
    }
    let mut exports: Vec<(String, String)> = Vec::new();
    let mut at = 0usize;
    for word in rest {
        let Some((name, value)) = word.split_once('=') else {
            break;
        };
        exports.push((name.to_owned(), value.to_owned()));
        at = at.saturating_add(1);
    }
    let command = rest.get(at..).unwrap_or_default();
    if command.is_empty() {
        if exports.is_empty() {
            return pure::env(prog, &[]).await;
        }
        let mut shown = prog.sh.exported();
        for (name, value) in &exports {
            shown.retain(|(n, _)| n != name);
            shown.push((name.clone(), value.clone()));
        }
        shown.sort();
        let mut text = String::new();
        for (name, value) in shown {
            text.push_str(&format!("{name}={value}\n"));
        }
        prog.out(text.as_bytes()).await?;
        return Ok(0);
    }
    let name = command.first().cloned().unwrap_or_default();
    match children::run(ctx, prog.sh, command.to_vec(), None, &exports).await? {
        Child::Refused { status, message } => {
            prog.err(&format!("{name}: {message}")).await?;
            Ok(status)
        }
        Child::NotFound => {
            prog.err(&format!("‘{name}’: No such file or directory"))
                .await?;
            Ok(ENV_NOT_FOUND)
        }
        Child::NotACommand => {
            prog.err(&format!("‘{name}’: Permission denied")).await?;
            Ok(NOT_RUNNABLE)
        }
        Child::Ran(status) => Ok(status),
    }
}
