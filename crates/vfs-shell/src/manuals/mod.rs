//! The manual of every name the shell runs, in one table compiled into the module.
//!
//! `NAME --help`, `help NAME` and `man NAME` print one text, read from here (or from a
//! host's configured manuals), so the three ways agree by construction. Each group of
//! names is a file of its own, holding its entries in byte order of name.
//!
//! ```text
//! $ help sort      # the manual of sort, status 0
//! $ sort --version # sort (shell) 0.1.0
//! ```

mod bash;
mod files;
mod keywords;
mod refused;
mod search;
mod shell;
mod system;
mod text;

use std::collections::{BTreeMap, BTreeSet};

use crate::specs::{self, ArgKind, CommandSpec, LongAction, OptForm};
use crate::syntax::{KEYWORDS, REFUSED};

/// The default brand printed in `NAME --version` when a host sets none.
pub const DEFAULT_BRAND: &str = "shell";

/// Read-only view of a shell's registered commands, builtins, and host-supplied manual
/// overrides, passed into [`manual_of`], [`listing`], and [`listing_long`] so `manuals`
/// has no dependency on `machine`.
pub struct ManualEnv<'a> {
    pub commands: Vec<&'a str>,
    pub builtins: &'a [&'a str],
    /// The builtins the line's caller does not hold: they have no manual and no listing.
    pub not_held: &'a BTreeSet<String>,
    pub host_manuals: &'a BTreeMap<String, String>,
    pub host_spellings: &'a BTreeMap<String, String>,
}

/// One name's manual. `follows` names the program whose options the name serves a subset
/// of, such as `GNU sed`, or is empty. For commands with a [`CommandSpec`], `text` holds
/// the usage/description header and `tail` holds the exit-status/examples trailer while
/// `Options:` and `Not served:` are rendered from the spec.
pub struct Manual {
    pub name: &'static str,
    pub follows: &'static str,
    pub text: &'static str,
    pub tail: &'static str,
}

/// Which heading of `help`'s listing a group's names fall under.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    /// Names of the line's program table: the library and `man`.
    Commands,
    /// bash's builtins, `help` among them.
    Bash,
    /// The keywords that open a construct.
    Keywords,
    /// The words this shell refuses.
    Refused,
}

/// One file of entries: its name, its kind, and its entries.
pub struct Group {
    pub file: &'static str,
    pub kind: Kind,
    pub manuals: &'static [Manual],
}

/// Every group of entries shipped by the crate.
pub const GROUPS: &[Group] = &[
    group("text", Kind::Commands, text::MANUALS),
    group("files", Kind::Commands, files::MANUALS),
    group("search", Kind::Commands, search::MANUALS),
    group("system", Kind::Commands, system::MANUALS),
    group("shell", Kind::Commands, shell::MANUALS),
    group("bash", Kind::Bash, bash::MANUALS),
    group("keywords", Kind::Keywords, keywords::MANUALS),
    group("refused", Kind::Refused, refused::MANUALS),
];

// ---------------------------------------------------------------------------
// Finding and printing a manual
// ---------------------------------------------------------------------------

/// The crate-shipped entry of `name`, matched exactly.
pub fn entry(name: &str) -> Option<&'static Manual> {
    GROUPS
        .iter()
        .flat_map(|group| group.manuals.iter())
        .find(|manual| manual.name == name)
}

/// The manual of `name` as the line prints it, for a name the line has: a name of its
/// program table, a keyword, or a builtin of bash or a refused word its caller holds.
/// Host-provided manuals supply host-only commands and override crate-shipped manuals.
pub fn manual_of(env: &ManualEnv<'_>, name: &str) -> Option<String> {
    let known = env.commands.contains(&name)
        || env.builtins.contains(&name)
        || KEYWORDS.contains(&name)
        || names_of(Kind::Keywords).any(|word| word == name)
        || names_of(Kind::Refused).any(|word| word == name);
    if !known || env.not_held.contains(name) {
        return None;
    }
    let spelled = env.host_spellings.get(name).map_or(name, String::as_str);
    if let Some(text) = env.host_manuals.get(spelled) {
        return Some(text.clone());
    }
    entry(spelled).map(printed)
}

/// The text an entry prints, rendering `Options:` and `Not served:` from [`CommandSpec`]
/// when the command has one.
pub fn printed(manual: &Manual) -> String {
    let Some(spec) = specs::spec_of(manual.name) else {
        return manual.text.to_owned();
    };
    let mut out = String::from(manual.text.trim_end_matches('\n'));
    out.push_str("\n\n");
    out.push_str(&render_spec(spec));
    if !manual.tail.is_empty() {
        out.push('\n');
        out.push_str(manual.tail);
    }
    out
}

/// Format one concrete option form from `spec`'s declared [`ArgKind`].
fn format_form(spec: &CommandSpec, (form, meta): (OptForm, &str)) -> String {
    let arg = spec.arg_of(form).unwrap_or(ArgKind::None);
    match form {
        OptForm::Short(letter) => match arg {
            ArgKind::Optional => format!("-{letter}[{meta}]"),
            ArgKind::Required if !meta.is_empty() => format!("-{letter} {meta}"),
            ArgKind::Required | ArgKind::None => format!("-{letter}"),
        },
        OptForm::Long(name) => match arg {
            ArgKind::None => format!("--{name}"),
            ArgKind::Required => format!("--{name}={meta}"),
            ArgKind::Optional => format!("--{name}[={meta}]"),
        },
    }
}

/// Word-wrap `text` into lines of at most `width` bytes.
fn wrap_words(text: &str, width: usize) -> Vec<String> {
    let mut lines = Vec::new();
    let mut line = String::new();
    for word in text.split(' ') {
        if !line.is_empty() && line.len().saturating_add(1).saturating_add(word.len()) > width {
            lines.push(std::mem::take(&mut line));
        }
        if !line.is_empty() {
            line.push(' ');
        }
        line.push_str(word);
    }
    if !line.is_empty() {
        lines.push(line);
    }
    lines
}

/// Render `rows` with description column `col` (at most 80 columns per line).
fn layout_rows(rows: &[(String, &str)], col: usize) -> Vec<String> {
    let width = 80usize.saturating_sub(col).max(16);
    let pad = " ".repeat(col);
    let mut out = Vec::new();
    for (left, doc) in rows {
        let wrapped = wrap_words(doc, width);
        if left.len().saturating_add(2) <= col {
            let gap = " ".repeat(col.saturating_sub(left.len()));
            if let Some((first, rest)) = wrapped.split_first() {
                out.push(format!("{left}{gap}{first}"));
                for line in rest {
                    out.push(format!("{pad}{line}"));
                }
            } else {
                out.push(left.clone());
            }
        } else {
            out.push(left.clone());
            for line in wrapped {
                out.push(format!("{pad}{line}"));
            }
        }
    }
    out
}

/// Render `Options:`, the fixed refusal line, and `Not served:` directly from `spec`.
fn render_spec(spec: &CommandSpec) -> String {
    let mut rows: Vec<(String, &str)> = Vec::with_capacity(spec.docs.len().saturating_add(2));
    for entry in spec.docs {
        let indent = match entry.forms.first() {
            Some((OptForm::Short(_), _)) => "  ",
            _ => "      ",
        };
        let joined = entry
            .forms
            .iter()
            .map(|form| format_form(spec, *form))
            .collect::<Vec<_>>()
            .join(", ");
        rows.push((format!("{indent}{joined}"), entry.doc));
    }
    rows.push(("      --help".to_owned(), "print this manual and exit"));
    rows.push((
        "      --version".to_owned(),
        "print the shell's version and exit",
    ));

    let mut candidates: Vec<usize> = rows
        .iter()
        .map(|(left, _)| left.len().saturating_add(2))
        .filter(|col| *col <= 46)
        .collect();
    candidates.sort_unstable();
    candidates.dedup();
    let best = candidates
        .into_iter()
        .map(|col| (layout_rows(&rows, col), col))
        .min_by_key(|(lines, col)| (lines.len(), *col))
        .map(|(lines, _)| lines)
        .unwrap_or_else(|| layout_rows(&rows, 17));

    let mut out = String::from("Options:\n");
    for line in best {
        out.push_str(&line);
        out.push('\n');
    }
    out.push_str("\n  Any option not listed here is refused.\n");

    let mut unserved: Vec<String> = spec.unserved.chars().map(|c| format!("-{c}")).collect();
    for entry in spec.long {
        if matches!(entry.action, LongAction::Unserved) {
            unserved.push(format!("--{}", entry.name));
        }
    }
    if !unserved.is_empty() {
        out.push('\n');
        let mut line = String::from("Not served:");
        let last = unserved.len().saturating_sub(1);
        for (idx, item) in unserved.iter().enumerate() {
            let suffix = if idx == last { "." } else { "," };
            let piece = format!("{item}{suffix}");
            if line.len().saturating_add(1).saturating_add(piece.len()) > 80 {
                out.push_str(&line);
                out.push('\n');
                line.clear();
                line.push_str("  ");
                line.push_str(&piece);
            } else {
                line.push(' ');
                line.push_str(&piece);
            }
        }
        out.push_str(&line);
        out.push('\n');
    }
    out
}

/// What `NAME --version` prints: the shell's configured brand and version, and for a name
/// that serves a subset of another program's options, a line saying so.
pub fn version(name: &str, brand: &str) -> String {
    let brand = if brand.is_empty() {
        DEFAULT_BRAND
    } else {
        brand
    };
    let mut text = format!("{name} ({brand}) {}\n", env!("CARGO_PKG_VERSION"));
    if let Some(manual) = entry(name).filter(|manual| !manual.follows.is_empty()) {
        text.push_str(&format!(
            "Serves a subset of the options of {}; '{name} --help' lists them.\n",
            manual.follows
        ));
    }
    text
}

/// Which of `--help` and `--version` a name reads as an option.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Reads {
    /// A program of the line's table: both, each with status 0.
    Both,
    /// A builtin of bash that reads options: `--help` alone, with status 2.
    Help,
    /// A keyword, a word refused when the line is parsed, or a builtin that reads no option.
    Neither,
}

/// Which of `--help` and `--version` `name` reads.
pub fn reads(name: &str) -> Reads {
    let keyword = KEYWORDS.contains(&name) || names_of(Kind::Keywords).any(|word| word == name);
    if keyword || REFUSED.iter().any(|(word, _)| *word == name) {
        return Reads::Neither;
    }
    let builtin = name == "help"
        || names_of(Kind::Bash).any(|word| word == name)
        || names_of(Kind::Refused).any(|word| word == name);
    if !builtin {
        return Reads::Both;
    }
    if NO_OPTIONS.contains(&name) {
        Reads::Neither
    } else {
        Reads::Help
    }
}

/// The builtins of bash that read no option, so `--help` is an operand to them.
pub const NO_OPTIONS: &[&str] = &[":", "[", "echo", "false", "test", "true"];

// ---------------------------------------------------------------------------
// The listing
// ---------------------------------------------------------------------------

/// What `help` alone prints: the names with a manual, in four groups, names only.
pub fn listing(env: &ManualEnv<'_>) -> String {
    let mut text =
        String::from("'help NAME', 'NAME --help' or 'man NAME' prints the manual of NAME.\n");
    for (heading, names) in headed(env) {
        text.push('\n');
        text.push_str(heading);
        text.push('\n');
        text.push_str(&wrapped(&names));
    }
    text
}

/// What `help -d` alone prints: `NAME - PURPOSE` for each name of the listing.
pub fn listing_long(env: &ManualEnv<'_>) -> String {
    let mut text = String::new();
    for (_, names) in headed(env) {
        for name in names {
            let line = manual_of(env, name).map(|manual| purpose(&manual));
            text.push_str(&format!("{name} - {}\n", line.unwrap_or_default()));
        }
    }
    text
}

/// A manual's purpose: the lines after the synopsis up to the first blank line, joined by a
/// space. It is one line but for a refused word, whose reason may wrap onto a second.
pub fn purpose(manual: &str) -> String {
    let lines: Vec<&str> = manual
        .lines()
        .skip_while(|line| line.starts_with("Usage: ") || line.starts_with("  or:  "))
        .take_while(|line| !line.is_empty())
        .collect();
    lines.join(" ")
}

/// A manual's synopsis: its usage lines, each without `Usage: ` or `  or:  `.
pub fn synopsis(manual: &str) -> Vec<String> {
    let mut lines = manual.lines();
    let Some(first) = lines.next().and_then(|line| line.strip_prefix("Usage: ")) else {
        return Vec::new();
    };
    std::iter::once(first)
        .chain(lines.map_while(|line| line.strip_prefix("  or:  ")))
        .map(str::to_owned)
        .collect()
}

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

const fn group(file: &'static str, kind: Kind, manuals: &'static [Manual]) -> Group {
    Group {
        file,
        kind,
        manuals,
    }
}

/// The four headings and their names, each in byte order.
fn headed<'a>(env: &ManualEnv<'a>) -> Vec<(&'static str, Vec<&'a str>)> {
    let commands: Vec<&'a str> = env.commands.clone();
    let mut bash: Vec<&'a str> = vec!["help"];
    let held = |name: &&str| !env.not_held.contains(*name);
    for name in names_of(Kind::Bash).filter(held) {
        if env.builtins.contains(&name) {
            bash.push(name);
        }
    }
    bash.sort_unstable();
    vec![
        ("Commands:", commands),
        ("Builtins of bash:", bash),
        ("Keywords:", names_of(Kind::Keywords).collect()),
        (
            "Refused by this shell:",
            names_of(Kind::Refused).filter(held).collect(),
        ),
    ]
}

fn names_of(kind: Kind) -> impl Iterator<Item = &'static str> {
    GROUPS
        .iter()
        .filter(move |group| group.kind == kind)
        .flat_map(|group| group.manuals.iter().map(|manual| manual.name))
}

/// Names separated by one space, each line indented two spaces and at most 80 columns.
fn wrapped(names: &[&str]) -> String {
    let mut text = String::new();
    let mut line = String::new();
    for name in names {
        if !line.is_empty() && line.len().saturating_add(1).saturating_add(name.len()) > 80 {
            text.push_str(&line);
            text.push('\n');
            line.clear();
        }
        if line.is_empty() {
            line.push_str("  ");
        } else {
            line.push(' ');
        }
        line.push_str(name);
    }
    if !line.is_empty() {
        text.push_str(&line);
        text.push('\n');
    }
    text
}
