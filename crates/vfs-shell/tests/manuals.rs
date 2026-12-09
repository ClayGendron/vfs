//! Every name the shell runs has one manual, printed alike by `NAME --help`, `help NAME`
//! and `man NAME`, held to the option reader's table, to one layout and to a budget; and
//! `--version` prints the shell's own words.
#![allow(clippy::unwrap_used)]

use std::collections::BTreeSet;

use shell::manuals::{self, GROUPS, Kind, PENDING};
use shell::programs::NAMES;

/// The nine verbs of the vfs host with no Unix name.
const VERBS: &[&str] = &[
    "edit", "glob", "grant", "grants", "mkedge", "revoke", "rmedge", "search", "traverse",
];

/// The builtins of bash the shell runs, less `help` and the refused ones.
const BASH: &[&str] = &[
    ":",
    "[",
    "break",
    "builtin",
    "caller",
    "cd",
    "command",
    "continue",
    "declare",
    "dirs",
    "echo",
    "exit",
    "export",
    "false",
    "getopts",
    "hash",
    "kill",
    "let",
    "local",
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
    "test",
    "times",
    "true",
    "type",
    "typeset",
    "umask",
    "unset",
    "wait",
];

/// The keywords that open a construct.
const KEYWORDS: &[&str] = &[
    "!", "((", "[[", "case", "for", "function", "if", "select", "time", "until", "while", "{",
];

/// The words the shell refuses, at parse or when run.
const REFUSED: &[&str] = &[
    ".", "alias", "bg", "bind", "compgen", "complete", "compopt", "coproc", "disown", "enable",
    "eval", "exec", "fc", "fg", "history", "jobs", "logout", "source", "suspend", "trap", "ulimit",
    "unalias",
];

/// The group file each library name's entry lives in.
const LIBRARY: &[(&str, &[&str])] = &[
    (
        "text",
        &[
            "basename", "cat", "cut", "dirname", "head", "nl", "printenv", "seq", "sort", "tail",
            "tee", "tr", "uniq", "wc",
        ],
    ),
    (
        "files",
        &[
            "chmod", "cp", "file", "ls", "mkdir", "mv", "rm", "stat", "touch", "tree",
        ],
    ),
    ("search", &["find", "grep", "rg", "sed", "xargs"]),
    (
        "system",
        &[
            "date", "env", "hostname", "sleep", "timeout", "uname", "which", "whoami",
        ],
    ),
];

/// The group each name belongs in, by the build's parts.
fn home(name: &str) -> Option<&'static str> {
    if let Some((file, _)) = LIBRARY.iter().find(|(_, names)| names.contains(&name)) {
        return Some(file);
    }
    if name == "help" || name == "man" {
        return Some("shell");
    }
    if VERBS.contains(&name) {
        return Some("verbs");
    }
    if BASH.contains(&name) {
        return Some("bash");
    }
    if KEYWORDS.contains(&name) {
        return Some("keywords");
    }
    REFUSED.contains(&name).then_some("refused")
}

#[test]
fn every_name_has_one_entry() {
    let mut wanted: BTreeSet<&str> = NAMES.iter().copied().collect();
    wanted.extend(BASH);
    wanted.extend(KEYWORDS);
    wanted.extend(REFUSED);
    wanted.insert("help");
    wanted.insert("man");
    let mut seen = BTreeSet::new();
    for group in GROUPS {
        let names: Vec<&str> = group.manuals.iter().map(|m| m.name).collect();
        let mut sorted = names.clone();
        sorted.sort_unstable();
        assert_eq!(names, sorted, "{} is not in byte order", group.file);
        for name in names {
            assert!(seen.insert(name), "{name} has two entries");
            assert_eq!(home(name), Some(group.file), "{name} is in {}", group.file);
            assert!(
                wanted.contains(name) || VERBS.contains(&name) || PENDING.contains(&name),
                "{name} names nothing the shell runs"
            );
        }
    }
    for name in wanted {
        assert!(seen.contains(name), "{name} has no entry");
    }
    let kinds: Vec<(&str, Kind)> = GROUPS.iter().map(|g| (g.file, g.kind)).collect();
    assert!(kinds.contains(&("bash", Kind::Bash)));
    assert!(kinds.contains(&("keywords", Kind::Keywords)));
    assert!(kinds.contains(&("refused", Kind::Refused)));
}

#[test]
fn each_group_declares_its_stubs() {
    for group in GROUPS {
        let stubs = group.manuals.iter().filter(|m| manuals::is_stub(m)).count();
        assert_eq!(stubs, group.stubs, "{}", group.file);
    }
}
