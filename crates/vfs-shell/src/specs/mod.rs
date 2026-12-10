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

/// One long-option entry accepted by [`getopt_core`] and [`resolve_core`].
#[derive(Clone, Copy)]
struct LongEntry<'a, K> {
    name: &'a str,
    action: LongEntryAction<K>,
}

#[derive(Clone, Copy)]
enum LongEntryAction<K> {
    Served { key: K, arg: ArgKind },
    Unserved,
}

#[derive(Clone, Copy)]
enum ResolvedEntry<'a, K> {
    Help,
    Version,
    Declared(LongEntry<'a, K>),
}

impl<'a, K> ResolvedEntry<'a, K> {
    fn name(self) -> &'a str {
        match self {
            ResolvedEntry::Help => "help",
            ResolvedEntry::Version => "version",
            ResolvedEntry::Declared(entry) => entry.name,
        }
    }
}

fn same_entry<K: Eq>(a: ResolvedEntry<'_, K>, b: ResolvedEntry<'_, K>) -> bool {
    match (a, b) {
        (ResolvedEntry::Declared(x), ResolvedEntry::Declared(y)) => matches!(
            (x.action, y.action),
            (
                LongEntryAction::Served { key: kx, arg: ax },
                LongEntryAction::Served { key: ky, arg: ay }
            ) if kx == ky && ax == ay
        ),
        _ => false,
    }
}

fn resolve_core<'a, K: Copy + Eq>(
    arg: &str,
    name: &str,
    table: &[LongEntry<'a, K>],
) -> Result<ResolvedEntry<'a, K>, Misuse> {
    let every = || {
        table
            .iter()
            .copied()
            .map(ResolvedEntry::Declared)
            .chain([ResolvedEntry::Help, ResolvedEntry::Version])
    };
    if let Some(exact) = every().find(|option| option.name() == name) {
        return Ok(exact);
    }
    let candidates: Vec<ResolvedEntry<'a, K>> = every()
        .filter(|option| option.name().starts_with(name))
        .collect();
    let Some((&first, others)) = candidates.split_first() else {
        return Err(Misuse::Usage(format!("unrecognized option '{arg}'")));
    };
    let differing: Vec<ResolvedEntry<'a, K>> = others
        .iter()
        .copied()
        .filter(|&o| !same_entry(first, o))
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

struct Grammar<'a, K> {
    flags: &'a str,
    valued: &'a str,
    attached: &'a str,
    unserved: &'a str,
    long: &'a [LongEntry<'a, K>],
    numbers: bool,
    stops: bool,
    unknown_as_unserved: bool,
}

struct ParsedCore<K> {
    options: Vec<(K, Option<String>)>,
    operands: Vec<String>,
}

fn getopt_core<K: Copy + Eq>(
    args: &[String],
    grammar: &Grammar<'_, K>,
    short_key: impl Fn(char) -> K,
) -> Result<ParsedCore<K>, Misuse> {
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
            let resolved = match resolve_core(arg, name, grammar.long) {
                Ok(entry) => entry,
                Err(_) if grammar.unknown_as_unserved => {
                    return Err(Misuse::Unserved(arg.clone()));
                }
                Err(err) => return Err(err),
            };
            match resolved {
                ResolvedEntry::Help => {
                    if inline.is_some() {
                        if grammar.unknown_as_unserved {
                            return Err(Misuse::Unserved(arg.clone()));
                        }
                        return Err(Misuse::Usage(
                            "option '--help' doesn't allow an argument".to_owned(),
                        ));
                    }
                    return Err(Misuse::Help);
                }
                ResolvedEntry::Version => {
                    if inline.is_some() {
                        if grammar.unknown_as_unserved {
                            return Err(Misuse::Unserved(arg.clone()));
                        }
                        return Err(Misuse::Usage(
                            "option '--version' doesn't allow an argument".to_owned(),
                        ));
                    }
                    return Err(Misuse::Version);
                }
                ResolvedEntry::Declared(option) => match option.action {
                    LongEntryAction::Unserved => {
                        let given = inline.map(|value| format!("={value}")).unwrap_or_default();
                        return Err(Misuse::Unserved(format!("--{}{given}", option.name)));
                    }
                    LongEntryAction::Served { key, arg: kind } => {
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
        let numeric = grammar.numbers
            && arg
                .chars()
                .nth(1)
                .is_some_and(|c| c.is_ascii_digit() || c == '.');
        let Some(cluster) = arg.strip_prefix('-').filter(|c| !c.is_empty() && !numeric) else {
            operands.push(arg.clone());
            if grammar.stops {
                operands.extend(rest.by_ref().cloned());
                break;
            }
            continue;
        };
        for (at, letter) in cluster.char_indices() {
            if grammar.unserved.contains(letter) {
                return Err(Misuse::Unserved(format!("-{letter}")));
            }
            let attached = cluster.get(at.saturating_add(letter.len_utf8())..);
            if grammar.attached.contains(letter) {
                let val = attached.filter(|text| !text.is_empty()).map(str::to_owned);
                options.push((short_key(letter), val));
                break;
            }
            if grammar.valued.contains(letter) {
                let value = match attached.filter(|text| !text.is_empty()) {
                    Some(text) => text.to_owned(),
                    None => rest.next().cloned().ok_or_else(|| {
                        Misuse::Usage(format!("option requires an argument -- '{letter}'"))
                    })?,
                };
                options.push((short_key(letter), Some(value)));
                break;
            }
            if !grammar.flags.contains(letter) {
                if grammar.unknown_as_unserved {
                    return Err(Misuse::Unserved(arg.clone()));
                }
                return Err(Misuse::Invalid(letter));
            }
            options.push((short_key(letter), None));
        }
    }
    Ok(ParsedCore { options, operands })
}

/// Read `args` as GNU's `getopt_long` reads them: clustered flags, a value attached or in the
/// next word, `--` ending options, and a long option by any unique prefix.
pub fn getopt(args: &[String], spec: &CommandSpec) -> Result<Parsed, Misuse> {
    let long: Vec<LongEntry<'_, OptKey>> = spec
        .long
        .iter()
        .map(|entry| LongEntry {
            name: entry.name,
            action: match entry.action {
                LongAction::Served { key, arg } => LongEntryAction::Served { key, arg },
                LongAction::Unserved => LongEntryAction::Unserved,
            },
        })
        .collect();
    let grammar = Grammar {
        flags: spec.flags,
        valued: spec.valued,
        attached: spec.attached,
        unserved: spec.unserved,
        long: &long,
        numbers: spec.numbers,
        stops: spec.stops,
        unknown_as_unserved: spec.unknown_as_unserved,
    };
    let parsed = getopt_core(args, &grammar, OptKey::Short)?;
    Ok(Parsed {
        options: parsed.options,
        operands: parsed.operands,
    })
}

/// The long option `name` names exactly or by a unique prefix, as `getopt_long` resolves it:
/// a prefix of names that stand for one served option is no ambiguity, and GNU's list of
/// possibilities leaves out a name that stands for the same option as the first.
pub fn resolve<'f>(
    arg: &str,
    name: &str,
    table: &'f [LongSpec],
) -> Result<ResolvedLong<'f>, Misuse> {
    let entries: Vec<LongEntry<'f, OptKey>> = table
        .iter()
        .map(|entry| LongEntry {
            name: entry.name,
            action: match entry.action {
                LongAction::Served { key, arg } => LongEntryAction::Served { key, arg },
                LongAction::Unserved => LongEntryAction::Unserved,
            },
        })
        .collect();
    match resolve_core(arg, name, &entries)? {
        ResolvedEntry::Help => Ok(ResolvedLong::Help),
        ResolvedEntry::Version => Ok(ResolvedLong::Version),
        ResolvedEntry::Declared(matched) => {
            let found = table
                .iter()
                .find(|entry| entry.name == matched.name)
                .ok_or_else(|| Misuse::Usage(format!("unrecognized option '{arg}'")))?;
            Ok(ResolvedLong::Declared(found))
        }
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

#[derive(Clone, Copy, PartialEq, Eq)]
enum DynKey<'a> {
    Short(char),
    Key(&'a str),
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
    let long: Vec<LongEntry<'_, DynKey<'_>>> = longs
        .iter()
        .map(|&(name, key, takes)| LongEntry {
            name,
            action: LongEntryAction::Served {
                key: DynKey::Key(key),
                arg: if takes {
                    ArgKind::Required
                } else {
                    ArgKind::None
                },
            },
        })
        .collect();
    let grammar = Grammar {
        flags,
        valued,
        attached: "",
        unserved: "",
        long: &long,
        numbers: false,
        stops: false,
        unknown_as_unserved: false,
    };
    match getopt_core(args, &grammar, DynKey::Short) {
        Ok(ParsedCore { options, operands }) => ParsedOptions::Ok {
            options: options
                .into_iter()
                .map(|(k, v)| {
                    let key = match k {
                        DynKey::Short(c) => c.to_string(),
                        DynKey::Key(s) => s.to_owned(),
                    };
                    (key, v.unwrap_or_default())
                })
                .collect(),
            operands,
        },
        Err(Misuse::Help) => ParsedOptions::Help,
        Err(Misuse::Version) => ParsedOptions::Version,
        Err(other) => ParsedOptions::Misuse(other.text()),
    }
}
