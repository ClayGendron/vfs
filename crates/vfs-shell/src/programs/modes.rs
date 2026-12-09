//! `chmod`: GNU's mode language over the one bit a file keeps.
//!
//! A file keeps one executable bit, the user's execute bit. The new bit is the user's execute
//! bit of the mode GNU's `chmod` computes from `0755` when the bit is set and from `0644` when
//! it is not, under the umask the shell prints. Each operand is one host request: a `Chmod`
//! where the mode decides the bit, a `Stat` where the mode leaves the bit as it was.
//!
//! ```text
//! chmod +x s.sh        # one Chmod { executable: true }
//! chmod go-w s.sh      # one Stat: the bit is kept, and the file must exist
//! ```

use super::{CommandSpec, Prog, describe, getopt, long, misuse, unserved};
use crate::machine::exec::sync_path;
use crate::machine::{Entry, EntryKind, Flow, HostError, Reply, Request};

/// The bits a mode may name: the setuid, setgid and sticky bits and the nine permission bits.
const MODE_BITS: u32 = 0o7777;
const SET_UID: u32 = 0o4000;
const SET_GID: u32 = 0o2000;
const STICKY: u32 = 0o1000;
const USER: u32 = 0o700;
const GROUP: u32 = 0o070;
const OTHER: u32 = 0o007;
const READ: u32 = 0o444;
const WRITE: u32 = 0o222;
const EXECUTE: u32 = 0o111;
/// The one bit a file keeps: the user's execute bit.
const USER_EXECUTE: u32 = 0o100;

/// The mode a file with the bit is taken to have, and one without it.
const WITH_BIT: u32 = 0o755;
const WITHOUT_BIT: u32 = 0o644;

/// The umask the shell's `umask` prints.
const UMASK: u32 = 0o022;

/// `chmod`'s options in GNU's order; those it knows and this one does not serve are refused.
pub(super) const CHMOD: CommandSpec = CommandSpec {
    flags: "f",
    valued: "",
    long: &[
        unserved("changes"),
        unserved("dereference"),
        unserved("recursive"),
        unserved("no-dereference"),
        unserved("no-preserve-root"),
        unserved("preserve-root"),
        long("quiet", 'f', false),
        unserved("reference"),
        long("silent", 'f', false),
        unserved("verbose"),
    ],
    unserved: "Rcvh",
    numbers: false,
    stops: false,
    attached: "",
    unknown_as_unserved: false,
    status: 1,
};

/// The letters that open a mode written as an option, as GNU's `chmod -x` reads it.
const MODE_LETTERS: &str = "rwxXstugoa,+=01234567";

/// How one clause's value is taken.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Take {
    /// The letters' own bits.
    Ordinary,
    /// The execute bits, if any execute bit is set already.
    ExecuteIfAny,
    /// The bits one class already holds, copied to every class.
    Copy,
}

/// One action of a clause: an operator, the bits it names, and whom it affects.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Change {
    op: u8,
    take: Take,
    /// The classes the clause names; zero where it names none, so the umask decides.
    affected: u32,
    value: u32,
}

/// What a mode does to a file's one bit.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Effect {
    /// The mode sets the bit to this value whatever it was.
    Set(bool),
    /// The mode leaves the bit as it was.
    Keep,
}

/// What a name's mode is made of: its kind, its one stored bit, and what the caller may do.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Mode {
    pub kind: EntryKind,
    pub executable: bool,
    pub readable: bool,
    pub writable: bool,
}

impl Mode {
    pub fn of_entry(entry: &Entry) -> Mode {
        Mode {
            kind: entry.kind,
            executable: entry.executable,
            readable: entry.readable,
            writable: entry.writable,
        }
    }

    /// The mode as GNU's `%a` counts it: the triplet's digit in each of the three places.
    pub fn octal(self) -> u32 {
        let digit = self
            .letters()
            .chars()
            .skip(1)
            .zip([4, 2, 1])
            .filter(|(letter, _)| *letter != '-')
            .map(|(_, value)| value)
            .sum::<u32>();
        digit.saturating_mul(0o111)
    }

    /// GNU's ten characters: the kind, then one triplet three times, since every class of caller
    /// is shown the same; `x` is the stored bit for a file and set for a directory.
    pub fn letters(self) -> String {
        let (first, executes) = match self.kind {
            EntryKind::Directory => ('d', true),
            EntryKind::File => ('-', self.executable),
        };
        let triplet = [
            if self.readable { 'r' } else { '-' },
            if self.writable { 'w' } else { '-' },
            if executes { 'x' } else { '-' },
        ];
        std::iter::once(first)
            .chain(triplet.iter().copied().cycle().take(9))
            .collect()
    }
}

// ---------------------------------------------------------------------------
// The program
// ---------------------------------------------------------------------------

pub async fn chmod(prog: &mut Prog<'_>, args: &[String]) -> Result<i32, Flow> {
    // A word such as `-x` is a mode, as GNU's `chmod -x` reads it, until `--`.
    let mut pieces: Vec<String> = Vec::new();
    let mut words: Vec<String> = Vec::new();
    let mut rest = args.iter();
    while let Some(arg) = rest.next() {
        if arg == "--" {
            words.push(arg.clone());
            words.extend(rest.by_ref().cloned());
            break;
        }
        match arg.strip_prefix('-') {
            Some(letters) if letters.starts_with(|c: char| MODE_LETTERS.contains(c)) => {
                pieces.push(arg.clone());
            }
            _ => words.push(arg.clone()),
        }
    }
    let parsed = match getopt(&words, &CHMOD) {
        Ok(parsed) => parsed,
        Err(error) => return misuse(prog, &CHMOD, error).await,
    };
    let silent = !parsed.options.is_empty();
    let mut operands = parsed.operands;
    let from_operand = pieces.is_empty();
    let mode = if from_operand {
        if operands.is_empty() {
            return usage(prog, "missing operand").await;
        }
        operands.remove(0)
    } else {
        pieces.join(",")
    };
    if operands.is_empty() {
        let message = if from_operand {
            format!("missing operand after ‘{mode}’")
        } else {
            "missing operand".to_owned()
        };
        return usage(prog, &message).await;
    }
    let Some(effect) = effect_with_umask(&mode, prog.sh.umask) else {
        return usage(prog, &format!("invalid mode: ‘{mode}’")).await;
    };
    let mut status = 0;
    for operand in operands {
        let outcome = match effect {
            Effect::Set(executable) => {
                let path = prog.abs(&operand);
                sync_path(prog.sh, &path).await?;
                match prog.request(Request::Chmod { path, executable }).await? {
                    Reply::Error(error) => Err(error),
                    _ => Ok(()),
                }
            }
            Effect::Keep => match prog.stat(&operand).await? {
                Some(_) => Ok(()),
                None => Err(HostError::NotFound),
            },
        };
        if let Err(error) = outcome {
            status = 1;
            if !silent {
                prog.err(&refusal(&operand, error)).await?;
            }
        }
    }
    Ok(status)
}

// ---------------------------------------------------------------------------
// The mode language
// ---------------------------------------------------------------------------

/// What `mode` does to a file's one bit under the default umask, or `None` if invalid.
pub fn effect(mode: &str) -> Option<Effect> {
    effect_with_umask(mode, UMASK)
}

/// What `mode` does to a file's one bit under `umask`, or `None` where GNU's `chmod` refuses it.
pub fn effect_with_umask(mode: &str, umask: u32) -> Option<Effect> {
    let changes = compile(mode)?;
    let with = adjust(WITH_BIT, &changes, umask) & USER_EXECUTE != 0;
    let without = adjust(WITHOUT_BIT, &changes, umask) & USER_EXECUTE != 0;
    Some(if with == without {
        Effect::Set(with)
    } else {
        Effect::Keep
    })
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

/// `chmod: message`, then GNU's pointer to `--help`, and status 1.
async fn usage(prog: &mut Prog<'_>, message: &str) -> Result<i32, Flow> {
    prog.err(message).await?;
    prog.sh
        .error_text("Try 'chmod --help' for more information.\n")
        .await?;
    Ok(1)
}

/// The words GNU's `chmod` prints for an operand the host refused.
fn refusal(operand: &str, error: HostError) -> String {
    match error {
        HostError::NotFound | HostError::NotADirectory => {
            format!("cannot access '{operand}': {}", describe(error))
        }
        HostError::PermissionDenied => {
            format!("changing permissions of '{operand}': Operation not permitted")
        }
        other => format!("changing permissions of '{operand}': {}", describe(other)),
    }
}

/// The changes `mode` names, octal or symbolic, or `None` where it is neither.
fn compile(mode: &str) -> Option<Vec<Change>> {
    let bytes = mode.as_bytes();
    if bytes.first().is_some_and(u8::is_ascii_digit) {
        return octal(bytes);
    }
    let mut changes = Vec::new();
    let mut rest = bytes;
    loop {
        let clause_starts = changes.len();
        let mut affected = 0;
        while let Some((letter, after)) = rest.split_first() {
            let Some(class) = who(*letter) else {
                break;
            };
            affected |= class;
            rest = after;
        }
        while let Some((&op, after)) = rest
            .split_first()
            .filter(|(b, _)| matches!(b, b'=' | b'+' | b'-'))
        {
            // Digits after an operator are an octal mode over every class, never beside a who letter.
            if after.first().is_some_and(|b| matches!(b, b'0'..=b'7')) {
                let (value, after) = octal_digits(after)?;
                if affected != 0 || after.first().is_some_and(|b| *b != b',') {
                    return None;
                }
                changes.push(Change {
                    op,
                    take: Take::Ordinary,
                    affected: MODE_BITS,
                    value,
                });
                rest = after;
                continue;
            }
            let (take, value, after) = action(after);
            changes.push(Change {
                op,
                take,
                affected,
                value,
            });
            rest = after;
        }
        // A clause holds at least one operator.
        if changes.len() == clause_starts {
            return None;
        }
        match rest.split_first() {
            None => return Some(changes),
            Some((b',', after)) => rest = after,
            Some(_) => return None,
        }
    }
}

/// The letters after one operator: how the value is taken, its bits, and what follows them.
fn action(bytes: &[u8]) -> (Take, u32, &[u8]) {
    let copied = match bytes.first() {
        Some(b'u') => Some(USER),
        Some(b'g') => Some(GROUP),
        Some(b'o') => Some(OTHER),
        _ => None,
    };
    if let Some(class) = copied {
        return (Take::Copy, class, bytes.get(1..).unwrap_or_default());
    }
    let mut take = Take::Ordinary;
    let mut value = 0;
    let mut rest = bytes;
    while let Some((letter, after)) = rest.split_first() {
        match letter {
            b'r' => value |= READ,
            b'w' => value |= WRITE,
            b'x' => value |= EXECUTE,
            b'X' => take = Take::ExecuteIfAny,
            b's' => value |= SET_UID | SET_GID,
            b't' => value |= STICKY,
            _ => break,
        }
        rest = after;
    }
    (take, value, rest)
}

/// The classes one `who` letter names.
fn who(letter: u8) -> Option<u32> {
    match letter {
        b'u' => Some(SET_UID | USER),
        b'g' => Some(SET_GID | GROUP),
        b'o' => Some(STICKY | OTHER),
        b'a' => Some(MODE_BITS),
        _ => None,
    }
}

/// An octal mode: digits `0` to `7`, at most `07777`, set whole.
fn octal(bytes: &[u8]) -> Option<Vec<Change>> {
    let (value, rest) = octal_digits(bytes)?;
    rest.is_empty().then_some(vec![Change {
        op: b'=',
        take: Take::Ordinary,
        affected: MODE_BITS,
        value,
    }])
}

/// The value of the octal digits that open `bytes`, and what follows them; `None` past `07777`.
fn octal_digits(bytes: &[u8]) -> Option<(u32, &[u8])> {
    let mut value: u32 = 0;
    let mut rest = bytes;
    while let Some((digit, after)) = rest.split_first() {
        let Some(digit) = char::from(*digit).to_digit(8) else {
            break;
        };
        value = value.checked_mul(8)?.checked_add(digit)?;
        if value > MODE_BITS {
            return None;
        }
        rest = after;
    }
    Some((value, rest))
}

/// The mode `changes` make of a file's mode `old`, as GNU's `mode_adjust` makes it.
fn adjust(old: u32, changes: &[Change], umask: u32) -> u32 {
    let mut mode = old & MODE_BITS;
    for change in changes {
        let mut value = change.value;
        match change.take {
            Take::Ordinary => {}
            Take::ExecuteIfAny => {
                if mode & EXECUTE != 0 {
                    value |= EXECUTE;
                }
            }
            Take::Copy => {
                value &= mode;
                let spread = |bits: u32| if value & bits != 0 { bits } else { 0 };
                value |= spread(READ) | spread(WRITE) | spread(EXECUTE);
            }
        }
        value &= if change.affected != 0 {
            change.affected
        } else {
            !umask
        };
        mode = match change.op {
            b'=' => {
                let kept = if change.affected != 0 {
                    !change.affected
                } else {
                    0
                };
                (mode & kept) | value
            }
            b'+' => mode | value,
            _ => mode & !value,
        };
    }
    mode & MODE_BITS
}

#[cfg(test)]
mod tests {
    use super::{Effect, UMASK, adjust, compile, effect};

    /// The mode GNU's `chmod` gives a file whose mode is `old`, under the default umask.
    fn mode_after(mode: &str, old: u32) -> Option<u32> {
        Some(adjust(old, &compile(mode)?, UMASK))
    }

    #[test]
    fn each_form_sets_clears_or_keeps_the_bit() {
        let table = [
            ("755", Effect::Set(true)),
            ("644", Effect::Set(false)),
            ("0", Effect::Set(false)),
            ("5", Effect::Set(false)),
            ("4755", Effect::Set(true)),
            ("+x", Effect::Set(true)),
            ("-x", Effect::Set(false)),
            ("u+x", Effect::Set(true)),
            ("a-x", Effect::Set(false)),
            ("go+x", Effect::Keep),
            ("u=rw", Effect::Set(false)),
            ("a=rx", Effect::Set(true)),
            ("u=g", Effect::Keep),
            ("+X", Effect::Keep),
            ("u+x,g-w", Effect::Set(true)),
            ("-rwx", Effect::Set(false)),
            ("=", Effect::Set(false)),
            ("u-w+x", Effect::Set(true)),
            ("o=u", Effect::Keep),
            ("+s", Effect::Keep),
            ("7777", Effect::Set(true)),
            ("+100", Effect::Set(true)),
            ("-0100", Effect::Set(false)),
            ("-0", Effect::Keep),
            ("=0", Effect::Set(false)),
            ("+7,u-x", Effect::Set(false)),
        ];
        for (mode, expected) in table {
            assert_eq!(effect(mode), Some(expected), "{mode}");
        }
    }

    #[test]
    fn each_mode_computes_what_gnu_computes() {
        let table = [
            ("+x", 0o644, 0o755),
            ("-x", 0o755, 0o644),
            ("=rx", 0o644, 0o555),
            ("u=g", 0o755, 0o555),
            ("u=g", 0o644, 0o444),
            ("+X", 0o644, 0o644),
            ("+X", 0o744, 0o755),
            ("go-r", 0o644, 0o600),
            // The umask keeps the group's and others' write bits: GNU's `r--rw-rw-`.
            ("-w", 0o666, 0o466),
            ("a+w", 0o644, 0o666),
            ("4755", 0o644, 0o4755),
            ("u+s,o+t", 0o644, 0o5644),
            ("=", 0o755, 0o000),
            ("g=u,o=", 0o755, 0o770),
        ];
        for (mode, old, new) in table {
            assert_eq!(mode_after(mode, old), Some(new), "{mode} from {old:o}");
        }
    }

    #[test]
    fn a_word_in_neither_form_is_no_mode() {
        for mode in [
            "", "abc", "8", "755x", "17777", "u", "u+x,", ",", "+z", "x", "u+x;", "u+gw", "10000",
            "u+7", "+7x", "+8", "+17777", "+7+x", "+7=", "-0700+x",
        ] {
            assert_eq!(effect(mode), None, "{mode:?}");
        }
    }
}
