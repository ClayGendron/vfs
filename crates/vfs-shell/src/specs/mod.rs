//! Option specifications and GNU `getopt_long` parsing shared across all library programs,
//! host option bridges, and manual generation.
//!
//! This module is pure data and parsing: it has zero dependency on `machine`, `manuals`, or
//! `programs`, so both `manuals` and `programs` read the same `CommandSpec` without cycles.

mod files;
mod search;
mod system;
mod text;

pub use files::{CHMOD, CP, FILE, LS, MKDIR, MV, RM, RMDIR, STAT, TOUCH, TREE};
pub use search::{GREP, SED, XARGS};
pub use system::{DATE, ENV, HOSTNAME, MAN, SLEEP, TIMEOUT, UNAME, WHICH, WHOAMI};
pub use text::{
    BASENAME, CAT, CUT, DIRNAME, HEAD, NL, PRINTENV, SEQ, SORT, TAIL, TEE, TR, UNIQ, WC,
};

/// Every library command that parses options through [`getopt`], in byte order of name.
pub const ALL: &[(&str, &CommandSpec)] = &[
    ("basename", &BASENAME),
    ("cat", &CAT),
    ("chmod", &CHMOD),
    ("cp", &CP),
    ("cut", &CUT),
    ("date", &DATE),
    ("dirname", &DIRNAME),
    ("env", &ENV),
    ("file", &FILE),
    ("grep", &GREP),
    ("head", &HEAD),
    ("hostname", &HOSTNAME),
    ("ls", &LS),
    ("man", &MAN),
    ("mkdir", &MKDIR),
    ("mv", &MV),
    ("nl", &NL),
    ("printenv", &PRINTENV),
    ("rm", &RM),
    ("rmdir", &RMDIR),
    ("sed", &SED),
    ("seq", &SEQ),
    ("sleep", &SLEEP),
    ("sort", &SORT),
    ("stat", &STAT),
    ("tail", &TAIL),
    ("tee", &TEE),
    ("timeout", &TIMEOUT),
    ("touch", &TOUCH),
    ("tr", &TR),
    ("tree", &TREE),
    ("uname", &UNAME),
    ("uniq", &UNIQ),
    ("wc", &WC),
    ("which", &WHICH),
    ("whoami", &WHOAMI),
    ("xargs", &XARGS),
];

/// Look up a command's [`CommandSpec`] by name (`None` for expression-parsed commands like `find`).
pub fn spec_of(name: &str) -> Option<&'static CommandSpec> {
    ALL.binary_search_by_key(&name, |(entry, _)| *entry)
        .ok()
        .and_then(|idx| ALL.get(idx).map(|(_, spec)| *spec))
}

/// Canonical key for a served option: either its short letter or, for long-only options,
/// its canonical long name. Zero sentinel characters.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub enum OptKey {
    Short(char),
    Long(&'static str),
}

/// A concrete CLI option form referenced by [`OptDoc`] when generating manuals.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
pub enum OptForm {
    Short(char),
    Long(&'static str),
}

/// One documented row in a command's generated `Options:` block.
#[derive(Clone, Copy, Debug)]
pub struct OptDoc {
    /// Concrete option forms shown on this row, each paired with its metavar (or `""`).
    pub forms: &'static [(OptForm, &'static str)],
    /// Description text; wrapped automatically to 80 columns by the manual renderer.
    pub doc: &'static str,
}

/// Build one [`OptDoc`] row for a command's generated `Options:` block.
pub const fn doc(forms: &'static [(OptForm, &'static str)], doc: &'static str) -> OptDoc {
    OptDoc { forms, doc }
}

/// A short option form with no explicit metavar (or whose metavar is carried by a paired long form).
pub const fn s(letter: char) -> (OptForm, &'static str) {
    (OptForm::Short(letter), "")
}

/// A short option form with an explicit metavar (`-I R`, `-i[SUFFIX]`).
pub const fn sv(letter: char, meta: &'static str) -> (OptForm, &'static str) {
    (OptForm::Short(letter), meta)
}

/// A long option form with no metavar (`--recursive`).
pub const fn l(name: &'static str) -> (OptForm, &'static str) {
    (OptForm::Long(name), "")
}

/// A long option form with a metavar (`--file=FILE` or `--color[=WHEN]`, derived from [`ArgKind`]).
pub const fn lv(name: &'static str, meta: &'static str) -> (OptForm, &'static str) {
    (OptForm::Long(name), meta)
}

/// Whether an option takes a value, and whether that value is optional.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ArgKind {
    None,
    Required,
    /// Short: attached only (`-i[SUFFIX]`). Long: `--name[=VALUE]`.
    Optional,
}

/// What a declared long option does when matched.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum LongAction {
    Served { key: OptKey, arg: ArgKind },
    Unserved,
}

/// One long option entry in GNU's `struct option` order (preserving ambiguity possibility order).
#[derive(Clone, Copy, Debug)]
pub struct LongSpec {
    pub name: &'static str,
    pub action: LongAction,
}

/// A served long option mapped to a short option letter.
pub const fn long(name: &'static str, letter: char, takes: bool) -> LongSpec {
    LongSpec {
        name,
        action: LongAction::Served {
            key: OptKey::Short(letter),
            arg: if takes {
                ArgKind::Required
            } else {
                ArgKind::None
            },
        },
    }
}

/// A served long-only option with no short form, keyed by its canonical long name.
pub const fn long_only(name: &'static str, canonical: &'static str, takes: bool) -> LongSpec {
    LongSpec {
        name,
        action: LongAction::Served {
            key: OptKey::Long(canonical),
            arg: if takes {
                ArgKind::Required
            } else {
                ArgKind::None
            },
        },
    }
}

/// A served long option mapped to a short letter whose value is optional (`--name[=VALUE]`).
pub const fn optional(name: &'static str, letter: char) -> LongSpec {
    LongSpec {
        name,
        action: LongAction::Served {
            key: OptKey::Short(letter),
            arg: ArgKind::Optional,
        },
    }
}

/// A served long-only option whose value is optional (`--name[=VALUE]`).
pub const fn optional_long(name: &'static str, canonical: &'static str) -> LongSpec {
    LongSpec {
        name,
        action: LongAction::Served {
            key: OptKey::Long(canonical),
            arg: ArgKind::Optional,
        },
    }
}

/// A GNU long option recognized for refusal and ambiguity parity, not served by this library.
pub const fn unserved(name: &'static str) -> LongSpec {
    LongSpec {
        name,
        action: LongAction::Unserved,
    }
}

/// What a program takes: short flags, valued short options, attached-optional short options,
/// long options in GNU order, unserved short letters, parsing mode flags, misuse status,
/// and generated-manual option documentation.
#[derive(Clone, Copy, Debug)]
pub struct CommandSpec {
    pub flags: &'static str,
    pub valued: &'static str,
    pub long: &'static [LongSpec],
    pub unserved: &'static str,
    /// `seq` reads `-1` as a number, not an option.
    pub numbers: bool,
    /// Options end at the first operand, as GNU's `+` optstring ends them.
    pub stops: bool,
    /// Short options whose value is optional and only ever attached, as `sed -i[SUFFIX]`.
    pub attached: &'static str,
    /// Treat any unrecognized option as `Misuse::Unserved(arg)` (used by `man`).
    pub unknown_as_unserved: bool,
    pub status: i32,
    /// Documentation rows for every served option, rendered into the command's manual.
    pub docs: &'static [OptDoc],
}

impl CommandSpec {
    /// Look up the [`ArgKind`] of a served concrete form (`None` if unserved or unknown).
    pub fn arg_of(&self, form: OptForm) -> Option<ArgKind> {
        match form {
            OptForm::Short(letter) => {
                if self.flags.contains(letter) {
                    Some(ArgKind::None)
                } else if self.valued.contains(letter) {
                    Some(ArgKind::Required)
                } else if self.attached.contains(letter) {
                    Some(ArgKind::Optional)
                } else {
                    None
                }
            }
            OptForm::Long(name) => self.long.iter().find_map(|entry| {
                if entry.name != name {
                    return None;
                }
                match entry.action {
                    LongAction::Served { arg, .. } => Some(arg),
                    LongAction::Unserved => None,
                }
            }),
        }
    }
}

/// Result of resolving a `--NAME` token against a table plus built-in `--help` and `--version`.
#[derive(Clone, Copy, Debug)]
pub enum ResolvedLong<'f> {
    Help,
    Version,
    Declared(&'f LongSpec),
}

impl<'f> ResolvedLong<'f> {
    fn name(self) -> &'f str {
        match self {
            ResolvedLong::Help => "help",
            ResolvedLong::Version => "version",
            ResolvedLong::Declared(spec) => spec.name,
        }
    }
}

/// Why option parsing stopped before producing [`Parsed`].
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Misuse {
    /// `--help` read as an option: the program prints its manual.
    Help,
    /// `--version` read as an option: the program prints the shell's version.
    Version,
    Invalid(char),
    /// A message GNU follows with its `Try` line.
    Usage(String),
    Unserved(String),
}

impl Misuse {
    /// The line GNU's program prints for this misuse, less its name.
    pub fn text(&self) -> String {
        match self {
            Misuse::Help => "--help".to_owned(),
            Misuse::Version => "--version".to_owned(),
            Misuse::Invalid(letter) => format!("invalid option -- '{letter}'"),
            Misuse::Usage(message) => message.clone(),
            Misuse::Unserved(form) => format!("option '{form}' is not supported"),
        }
    }
}

/// Parsed options and operands produced by [`getopt`].
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Parsed {
    /// Each option in the order typed: `Some(value)` when it carried an argument (even empty),
    /// or `None` for flags and optional-argument options given without a value.
    pub options: Vec<(OptKey, Option<String>)>,
    pub operands: Vec<String>,
}

impl Parsed {
    /// Whether `key` appeared at least once.
    pub fn has(&self, key: OptKey) -> bool {
        self.options.iter().any(|(k, _)| *k == key)
    }

    /// Whether short option `-letter` (or any long alias mapped to it) appeared.
    pub fn has_short(&self, letter: char) -> bool {
        self.has(OptKey::Short(letter))
    }

    /// Whether long-only option `--name` appeared.
    pub fn has_long(&self, name: &'static str) -> bool {
        self.has(OptKey::Long(name))
    }
}

/// Read `args` as GNU's `getopt_long` reads them: clustered flags, a value attached or in the
/// next word, `--` ending options, and a long option by any unique prefix.
pub fn getopt(args: &[String], spec: &CommandSpec) -> Result<Parsed, Misuse> {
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
            let resolved = match resolve(arg, name, spec.long) {
                Ok(entry) => entry,
                Err(_) if spec.unknown_as_unserved => {
                    return Err(Misuse::Unserved(arg.clone()));
                }
                Err(err) => return Err(err),
            };
            match resolved {
                ResolvedLong::Help => {
                    if inline.is_some() {
                        if spec.unknown_as_unserved {
                            return Err(Misuse::Unserved(arg.clone()));
                        }
                        return Err(Misuse::Usage(
                            "option '--help' doesn't allow an argument".to_owned(),
                        ));
                    }
                    return Err(Misuse::Help);
                }
                ResolvedLong::Version => {
                    if inline.is_some() {
                        if spec.unknown_as_unserved {
                            return Err(Misuse::Unserved(arg.clone()));
                        }
                        return Err(Misuse::Usage(
                            "option '--version' doesn't allow an argument".to_owned(),
                        ));
                    }
                    return Err(Misuse::Version);
                }
                ResolvedLong::Declared(option) => match option.action {
                    LongAction::Unserved => {
                        let given = inline.map(|value| format!("={value}")).unwrap_or_default();
                        return Err(Misuse::Unserved(format!("--{}{given}", option.name)));
                    }
                    LongAction::Served { key, arg: kind } => {
                        let value = match (kind, inline) {
                            (ArgKind::None, None) => None,
                            (ArgKind::None, Some(_)) => {
                                return Err(Misuse::Usage(format!(
                                    "option '--{}' doesn't allow an argument",
                                    option.name
                                )));
                            }
                            (ArgKind::Optional, value) => value,
                            (ArgKind::Required, Some(value)) => Some(value),
                            (ArgKind::Required, None) => {
                                Some(rest.next().cloned().ok_or_else(|| {
                                    Misuse::Usage(format!(
                                        "option '--{}' requires an argument",
                                        option.name
                                    ))
                                })?)
                            }
                        };
                        options.push((key, value));
                    }
                },
            }
            continue;
        }
        let numeric = spec.numbers
            && arg
                .chars()
                .nth(1)
                .is_some_and(|c| c.is_ascii_digit() || c == '.');
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty() && !numeric) else {
            operands.push(arg.clone());
            if spec.stops {
                operands.extend(rest.by_ref().cloned());
                break;
            }
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            if spec.unserved.contains(letter) {
                return Err(Misuse::Unserved(format!("-{letter}")));
            }
            let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
            if spec.attached.contains(letter) {
                let val = attached.filter(|text| !text.is_empty()).map(str::to_owned);
                options.push((OptKey::Short(letter), val));
                break;
            }
            if spec.valued.contains(letter) {
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => rest.next().cloned().ok_or_else(|| {
                        Misuse::Usage(format!("option requires an argument -- '{letter}'"))
                    })?,
                };
                options.push((OptKey::Short(letter), Some(value)));
                break;
            }
            if !spec.flags.contains(letter) {
                if spec.unknown_as_unserved {
                    return Err(Misuse::Unserved(arg.clone()));
                }
                return Err(Misuse::Invalid(letter));
            }
            options.push((OptKey::Short(letter), None));
        }
    }
    Ok(Parsed { options, operands })
}

/// The long option `name` names exactly or by a unique prefix, as `getopt_long` resolves it:
/// a prefix of names that stand for one served option is no ambiguity, and GNU's list of
/// possibilities leaves out a name that stands for the same option as the first.
pub fn resolve<'f>(
    arg: &str,
    name: &str,
    table: &'f [LongSpec],
) -> Result<ResolvedLong<'f>, Misuse> {
    let every = || {
        table
            .iter()
            .map(ResolvedLong::Declared)
            .chain([ResolvedLong::Help, ResolvedLong::Version])
    };
    if let Some(exact) = every().find(|option| option.name() == name) {
        return Ok(exact);
    }
    let candidates: Vec<ResolvedLong<'f>> = every()
        .filter(|option| option.name().starts_with(name))
        .collect();
    let Some((&first, others)) = candidates.split_first() else {
        return Err(Misuse::Usage(format!("unrecognized option '{arg}'")));
    };
    let differing: Vec<ResolvedLong<'f>> = others
        .iter()
        .copied()
        .filter(|&o| !same(first, o))
        .collect();
    if differing.is_empty() {
        return Ok(first);
    }
    let names: Vec<String> = std::iter::once(first)
        .chain(differing)
        .map(|o| format!("'--{}'", o.name()))
        .collect();
    Err(Misuse::Usage(format!(
        "option '{arg}' is ambiguous; possibilities: {}",
        names.join(" ")
    )))
}

/// Whether two resolved long options stand for the same served option.
fn same(a: ResolvedLong<'_>, b: ResolvedLong<'_>) -> bool {
    match (a, b) {
        (ResolvedLong::Declared(x), ResolvedLong::Declared(y)) => {
            matches!(
                (x.action, y.action),
                (
                    LongAction::Served { key: kx, arg: ax },
                    LongAction::Served { key: ky, arg: ay }
                ) if kx == ky && ax == ay
            )
        }
        _ => false,
    }
}

/// The word `value` names among `groups`, as GNU's argmatch reads an option's argument:
/// exactly, or by a prefix whose words all stand in one group, named by its first word.
pub fn argument(
    option: &str,
    value: &str,
    groups: &[&[&'static str]],
) -> Result<&'static str, Misuse> {
    let named = |test: &dyn Fn(&str) -> bool| -> Vec<&'static str> {
        groups
            .iter()
            .filter(|words| words.iter().any(|word| test(word)))
            .filter_map(|words| words.first().copied())
            .collect()
    };
    let exact = named(&|word| word == value);
    let found = if exact.is_empty() {
        named(&|word| !value.is_empty() && word.starts_with(value))
    } else {
        exact
    };
    let problem = match found.as_slice() {
        [one] => return Ok(one),
        [] => "invalid",
        _ => "ambiguous",
    };
    let mut text = format!(
        "{problem} argument \u{2018}{value}\u{2019} for \u{2018}--{option}\u{2019}\nValid arguments are:"
    );
    for words in groups {
        let quoted: Vec<String> = words
            .iter()
            .map(|w| format!("\u{2018}{w}\u{2019}"))
            .collect();
        text.push_str(&format!("\n  - {}", quoted.join(", ")));
    }
    Err(Misuse::Usage(text))
}

// ---------------------------------------------------------------------------
// Dynamic option parsing for host-defined builtins (exported to Python)
// ---------------------------------------------------------------------------

/// Result of parsing a host-defined program's options with GNU `getopt_long` semantics.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ParsedOptions {
    Ok {
        options: Vec<(String, String)>,
        operands: Vec<String>,
    },
    Help,
    Version,
    Misuse(String),
}

enum ResolvedDyn<'a> {
    Help,
    Version,
    Option {
        name: &'a str,
        key: &'a str,
        takes: bool,
    },
}

fn resolve_dyn<'a>(
    arg: &str,
    name: &str,
    longs: &'a [(&'a str, &'a str, bool)],
) -> Result<ResolvedDyn<'a>, String> {
    let entry_of = |idx: usize| -> Option<(&'a str, &'a str, bool, bool)> {
        if let Some(&(n, k, t)) = longs.get(idx) {
            Some((n, k, t, false))
        } else if idx == longs.len() {
            Some(("help", "help", false, true))
        } else if idx == longs.len().saturating_add(1) {
            Some(("version", "version", false, true))
        } else {
            None
        }
    };
    let total = longs.len().saturating_add(2);
    let to_resolved = |(n, k, t, builtin): (&'a str, &'a str, bool, bool)| -> ResolvedDyn<'a> {
        if builtin {
            if n == "help" {
                ResolvedDyn::Help
            } else {
                ResolvedDyn::Version
            }
        } else {
            ResolvedDyn::Option {
                name: n,
                key: k,
                takes: t,
            }
        }
    };
    for idx in 0..total {
        if let Some(entry) = entry_of(idx)
            && entry.0 == name
        {
            return Ok(to_resolved(entry));
        }
    }
    let mut candidates = Vec::new();
    for idx in 0..total {
        if let Some(entry) = entry_of(idx)
            && entry.0.starts_with(name)
        {
            candidates.push(entry);
        }
    }
    let Some((first, others)) = candidates.split_first() else {
        return Err(format!("unrecognized option '{arg}'"));
    };
    let same_entry = |a: &(&str, &str, bool, bool), b: &(&str, &str, bool, bool)| -> bool {
        !a.3 && !b.3 && a.1 == b.1 && a.2 == b.2
    };
    let differing: Vec<_> = others.iter().filter(|o| !same_entry(first, o)).collect();
    if differing.is_empty() {
        return Ok(to_resolved(*first));
    }
    let names: Vec<String> = std::iter::once(first)
        .chain(differing)
        .map(|o| format!("'--{}'", o.0))
        .collect();
    Err(format!(
        "option '{arg}' is ambiguous; possibilities: {}",
        names.join(" ")
    ))
}

/// Parse `args` using GNU `getopt_long` rules against a dynamically supplied option table.
/// Each entry in `longs` is `(long_name, key, takes_value)`. Short options map to their
/// single-character string key; `--help` and `--version` are recognized automatically.
pub fn parse_options(
    args: &[String],
    flags: &str,
    valued: &str,
    longs: &[(&str, &str, bool)],
) -> ParsedOptions {
    let mut options: Vec<(String, String)> = Vec::new();
    let mut operands: Vec<String> = Vec::new();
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
            let resolved = match resolve_dyn(arg, name, longs) {
                Ok(entry) => entry,
                Err(message) => return ParsedOptions::Misuse(message),
            };
            match resolved {
                ResolvedDyn::Help => {
                    if inline.is_some() {
                        return ParsedOptions::Misuse(
                            "option '--help' doesn't allow an argument".to_owned(),
                        );
                    }
                    return ParsedOptions::Help;
                }
                ResolvedDyn::Version => {
                    if inline.is_some() {
                        return ParsedOptions::Misuse(
                            "option '--version' doesn't allow an argument".to_owned(),
                        );
                    }
                    return ParsedOptions::Version;
                }
                ResolvedDyn::Option { name, key, takes } => {
                    let value = match (takes, inline) {
                        (false, None) => String::new(),
                        (false, Some(_)) => {
                            return ParsedOptions::Misuse(format!(
                                "option '--{name}' doesn't allow an argument"
                            ));
                        }
                        (true, Some(value)) => value,
                        (true, None) => match rest.next() {
                            Some(value) => value.clone(),
                            None => {
                                return ParsedOptions::Misuse(format!(
                                    "option '--{name}' requires an argument"
                                ));
                            }
                        },
                    };
                    options.push((key.to_owned(), value));
                }
            }
            continue;
        }
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty()) else {
            operands.push(arg.clone());
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
            if valued.contains(letter) {
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => match rest.next() {
                        Some(text) => text.clone(),
                        None => {
                            return ParsedOptions::Misuse(format!(
                                "option requires an argument -- '{letter}'"
                            ));
                        }
                    },
                };
                options.push((letter.to_string(), value));
                break;
            }
            if !flags.contains(letter) {
                return ParsedOptions::Misuse(format!("invalid option -- '{letter}'"));
            }
            options.push((letter.to_string(), String::new()));
        }
    }
    ParsedOptions::Ok { options, operands }
}
