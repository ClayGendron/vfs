//! The manual of every name the shell runs, in one table compiled into the module.
//!
//! `NAME --help`, `help NAME` and `man NAME` print one text, read from here, so the three
//! ways agree by construction. Each group of names is a file of its own, holding its
//! entries in byte order of name, the count of entries still a stub, and the count of
//! forms the tests run for its entries.
//!
//! ```text
//! $ help sort      # the manual of sort, status 0
//! $ sort --version # sort (vfs shell) 0.1.0
//! ```

mod bash;
mod files;
mod keywords;
mod refused;
mod search;
mod shell;
mod system;
mod text;
mod verbs;

use crate::machine::is_keyword;
use crate::machine::shell::Shell;
use crate::machine::{builtin_names, is_builtin};

/// One name's manual. `follows` names the program whose options the name serves a subset
/// of, such as `GNU sed`, or is empty.
pub struct Manual {
    pub name: &'static str,
    pub follows: &'static str,
    pub text: &'static str,
}

/// The text of an entry whose manual is not written yet; it prints as one line saying so.
pub const STUB: &str = "";

/// The names of programs being added to the library, whose entries are written before they
/// are; each is held like any other once it is a name of the library.
pub const PENDING: &[&str] = &[
    "date", "file", "hostname", "rg", "sleep", "stat", "timeout", "tree", "uname", "whoami",
    "xargs",
];

/// Which heading of `help`'s listing a group's names fall under.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    /// Names of the line's program table: the library, `man`, and the host's verbs.
    Commands,
    /// bash's builtins, `help` among them.
    Bash,
    /// The keywords that open a construct.
    Keywords,
    /// The words this shell refuses.
    Refused,
}

/// One file of entries: its name, its kind, its entries, how many are stubs, and how many
/// forms the tests run for them.
pub struct Group {
    pub file: &'static str,
    pub kind: Kind,
    pub manuals: &'static [Manual],
    pub stubs: usize,
    pub forms_run: usize,
}

/// Every group of entries.
pub const GROUPS: &[Group] = &[
    group(
        "text",
        Kind::Commands,
        text::MANUALS,
        text::STUBS,
        text::FORMS_RUN,
    ),
    group(
        "files",
        Kind::Commands,
        files::MANUALS,
        files::STUBS,
        files::FORMS_RUN,
    ),
    group(
        "search",
        Kind::Commands,
        search::MANUALS,
        search::STUBS,
        search::FORMS_RUN,
    ),
    group(
        "system",
        Kind::Commands,
        system::MANUALS,
        system::STUBS,
        system::FORMS_RUN,
    ),
    group(
        "shell",
        Kind::Commands,
        shell::MANUALS,
        shell::STUBS,
        shell::FORMS_RUN,
    ),
    group(
        "verbs",
        Kind::Commands,
        verbs::MANUALS,
        verbs::STUBS,
        verbs::FORMS_RUN,
    ),
    group(
        "bash",
        Kind::Bash,
        bash::MANUALS,
        bash::STUBS,
        bash::FORMS_RUN,
    ),
    group(
        "keywords",
        Kind::Keywords,
        keywords::MANUALS,
        keywords::STUBS,
        keywords::FORMS_RUN,
    ),
    group(
        "refused",
        Kind::Refused,
        refused::MANUALS,
        refused::STUBS,
        refused::FORMS_RUN,
    ),
];

// ---------------------------------------------------------------------------
// Finding and printing a manual
// ---------------------------------------------------------------------------

/// The entry of `name`, matched exactly.
pub fn entry(name: &str) -> Option<&'static Manual> {
    GROUPS
        .iter()
        .flat_map(|group| group.manuals.iter())
        .find(|manual| manual.name == name)
}

/// Whether `manual` is a stub.
pub fn is_stub(manual: &Manual) -> bool {
    manual.text == STUB
}

/// The manual of `name` as the line prints it, for a name the line has: a name of its
/// program table, a builtin of bash, a keyword, or a refused word.
pub fn manual_of(sh: &Shell, name: &str) -> Option<String> {
    let known = sh.programs.contains_key(name)
        || is_builtin(name)
        || is_keyword(name)
        || names_of(Kind::Keywords).any(|word| word == name)
        || names_of(Kind::Refused).any(|word| word == name);
    known.then(|| entry(name)).flatten().map(printed)
}

/// The text an entry prints: its own, or for a stub one line and the lines of `--help`
/// and `--version` the name reads.
pub fn printed(manual: &Manual) -> String {
    if !is_stub(manual) {
        return manual.text.to_owned();
    }
    let name = manual.name;
    let mut text = format!("{name}: the manual of {name} is not written yet.\n");
    match reads(name) {
        Reads::Both => {
            text.push_str("\nOptions:\n");
            text.push_str("      --help     print this manual and exit\n");
            text.push_str("      --version  print the shell's version and exit\n");
        }
        Reads::Help => {
            text.push_str("\nOptions:\n");
            text.push_str("      --help     print this manual and exit 2\n");
        }
        Reads::Neither => {}
    }
    text
}

/// The first line of `name`'s manual and a newline when it is a synopsis, or nothing.
pub fn usage_line(name: &str) -> String {
    entry(name)
        .and_then(|manual| manual.text.lines().next())
        .filter(|line| line.starts_with("Usage: "))
        .map(|line| format!("{line}\n"))
        .unwrap_or_default()
}

/// What `NAME --version` prints: the shell's own name and version, and for a name that
/// serves a subset of another program's options, a line saying so.
pub fn version(name: &str) -> String {
    let mut text = format!("{name} (vfs shell) {}\n", env!("CARGO_PKG_VERSION"));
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
    if is_keyword(name) || crate::syntax::REFUSED.iter().any(|(word, _)| *word == name) {
        return Reads::Neither;
    }
    if !is_builtin(name) {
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
pub fn listing(sh: &Shell) -> String {
    let mut text =
        String::from("'help NAME', 'NAME --help' or 'man NAME' prints the manual of NAME.\n");
    for (heading, names) in headed(sh) {
        text.push('\n');
        text.push_str(heading);
        text.push('\n');
        text.push_str(&wrapped(&names));
    }
    text
}

/// What `help -d` alone prints: `NAME - PURPOSE` for each name of the listing.
pub fn listing_long(sh: &Shell) -> String {
    let mut text = String::new();
    for (_, names) in headed(sh) {
        for name in names {
            let line = manual_of(sh, name).map(|manual| purpose(&manual));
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

const fn group(
    file: &'static str,
    kind: Kind,
    manuals: &'static [Manual],
    stubs: usize,
    forms_run: usize,
) -> Group {
    Group {
        file,
        kind,
        manuals,
        stubs,
        forms_run,
    }
}

/// The four headings and their names, each in byte order.
fn headed(sh: &Shell) -> Vec<(&'static str, Vec<&str>)> {
    let commands: Vec<&str> = sh.programs.keys().map(String::as_str).collect();
    let mut bash: Vec<&str> = vec!["help"];
    bash.extend(names_of(Kind::Bash).filter(|name| builtin_names().contains(name)));
    bash.sort_unstable();
    vec![
        ("Commands:", commands),
        ("Builtins of bash:", bash),
        ("Keywords:", names_of(Kind::Keywords).collect()),
        ("Refused by this shell:", names_of(Kind::Refused).collect()),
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
