//! Every name the shell runs has one manual, printed alike by `NAME --help`, `help NAME`
//! and `man NAME`, held to the option reader's table, to one layout and to a budget; and
//! `--version` prints the shell's own words.
#![allow(
    clippy::unwrap_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::string_slice,
    clippy::arithmetic_side_effects
)]

use std::collections::{BTreeMap, BTreeSet};

use shell::host::{MemoryHost, Outcome};
use shell::machine::ProgramKind;
use shell::manuals::{self, DEFAULT_BRAND, GROUPS, Kind, Manual};
use shell::programs::{self, ArgKind, CommandSpec, LongAction, NAMES, OptKey, PROGRAMS};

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
            "chmod", "cp", "file", "ls", "mkdir", "mv", "rm", "rmdir", "stat", "touch", "tree",
        ],
    ),
    ("search", &["find", "grep", "sed", "xargs"]),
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
            assert!(wanted.contains(name), "{name} names nothing the shell runs");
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

// ---------------------------------------------------------------------------
// Running lines
// ---------------------------------------------------------------------------

/// A world holding `/w/a.txt`, run from `/w`.
fn world() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/w");
    host.add_file("/w/a.txt", b"needle\nhay\n");
    host
}

fn run_on(host: &mut MemoryHost, source: &str) -> Outcome {
    let mut config = host.config();
    config.cwd = "/w".to_owned();
    host.run(source, config)
}

fn run(source: &str) -> Outcome {
    run_on(&mut world(), source)
}

/// Standard output, standard error and the status of a line.
fn texts(source: &str) -> (String, String, i32) {
    let outcome = run(source);
    (
        String::from_utf8(outcome.stdout).unwrap(),
        String::from_utf8(outcome.stderr).unwrap(),
        outcome.status,
    )
}

fn out(source: &str) -> String {
    texts(source).0
}

/// The manual of `name` as the line prints it.
fn manual(name: &str) -> String {
    manuals::printed(manuals::entry(name).unwrap())
}

/// Every entry shipped by the crate, with its group.
fn written() -> impl Iterator<Item = (&'static manuals::Group, &'static Manual)> {
    GROUPS
        .iter()
        .flat_map(|group| group.manuals.iter().map(move |m| (group, m)))
}

// ---------------------------------------------------------------------------
// The parser of a manual's forms
// ---------------------------------------------------------------------------

/// Whether a form takes a value: never, always, or only attached.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Takes {
    No,
    Yes,
    Optional,
}

/// What a manual's options block and `Not served` paragraph list.
#[derive(Default, Debug)]
struct Listed {
    forms: BTreeMap<String, Takes>,
    /// Forms whose text begins `on vfs, `.
    on_vfs: BTreeSet<String>,
    not_served: BTreeSet<String>,
    fixed_line: bool,
}

const FIXED: &str = "  Any option not listed here is refused.";

/// Read the forms of a manual's options block and of its `Not served` paragraph.
fn listed(manual: &str) -> Listed {
    let mut found = Listed::default();
    let mut lines = manual.lines().peekable();
    while let Some(line) = lines.next() {
        if line == "Options:" {
            while let Some(line) = lines.next_if(|line| !line.is_empty()) {
                option_line(line, &mut found);
            }
            lines.next_if(|line| line.is_empty());
            found.fixed_line = lines.next_if(|line| *line == FIXED).is_some();
        }
        if let Some(rest) = line.strip_prefix("Not served: ") {
            let mut text = rest.to_owned();
            while let Some(more) = lines.next_if(|line| line.starts_with("  ")) {
                text.push(' ');
                text.push_str(more.trim());
            }
            let text = text.strip_suffix('.').unwrap();
            found
                .not_served
                .extend(text.split(", ").map(|form| form.trim().to_owned()));
        }
    }
    found
}

/// One line of an options block: its forms, if it begins with one.
fn option_line(line: &str, found: &mut Listed) {
    let indent = line.len() - line.trim_start().len();
    let body = line.trim_start();
    if indent > 6 || !body.starts_with('-') {
        return;
    }
    let (forms, text) = match body.find("  ") {
        Some(at) => (&body[..at], body[at..].trim_start()),
        None => (body, ""),
    };
    let parsed: Vec<(String, Option<Takes>)> = forms.split(", ").map(form).collect();
    let named = parsed
        .iter()
        .filter(|(name, _)| name.starts_with("--"))
        .find_map(|(_, takes)| *takes);
    for (name, takes) in parsed {
        let takes = takes.or(if name.starts_with("--") { None } else { named });
        if text.starts_with("on vfs, ") {
            found.on_vfs.insert(name.clone());
        }
        found.forms.insert(name, takes.unwrap_or(Takes::No));
    }
}

/// One form and the value it names, if any.
fn form(text: &str) -> (String, Option<Takes>) {
    if let Some((name, _)) = text.split_once("[=") {
        return (name.to_owned(), Some(Takes::Optional));
    }
    if let Some((name, _)) = text.split_once('=') {
        return (name.to_owned(), Some(Takes::Yes));
    }
    if let Some((name, _)) = text.split_once('[') {
        return (name.to_owned(), Some(Takes::Optional));
    }
    if let Some((name, _)) = text.split_once(' ') {
        return (name.to_owned(), Some(Takes::Yes));
    }
    (text.to_owned(), None)
}

#[test]
fn the_parser_of_forms_reads_every_shape_of_an_option_line() {
    let text = "Usage: x [OPTION]...\nDo x.\n\nOptions:\n\
        \x20 -S SIZE, -T DIR        accepted and has no effect\n\
        \x20 -c, -C                 check\n\
        \x20 -k, --key=KEYDEF       sort by a key\n\
        \x20     --color[=WHEN]     colour\n\
        \x20 -t, --field-separator=SEP\n\
        \x20                        separate fields by SEP\n\
        \x20 -i[SUFFIX]             edit in place\n\
        \x20     --include=GLOB     on vfs, only files matching GLOB\n\
        \x20     --help             print this manual and exit\n\
        \n\
        \x20 Any option not listed here is refused.\n\
        \n\
        Not served: -R, --random-sort,\n\
        \x20 --merge.\n";
    let found = listed(text);
    let expected: BTreeMap<String, Takes> = [
        ("-S", Takes::Yes),
        ("-T", Takes::Yes),
        ("-c", Takes::No),
        ("-C", Takes::No),
        ("-k", Takes::Yes),
        ("--key", Takes::Yes),
        ("--color", Takes::Optional),
        ("-t", Takes::Yes),
        ("--field-separator", Takes::Yes),
        ("-i", Takes::Optional),
        ("--include", Takes::Yes),
        ("--help", Takes::No),
    ]
    .into_iter()
    .map(|(name, takes)| (name.to_owned(), takes))
    .collect();
    assert_eq!(found.forms, expected);
    assert!(found.fixed_line, "the fixed line closes the block");
    let open = listed(&text.replace("  Any option not listed here is refused.\n", ""));
    assert!(!open.fixed_line);
    assert_eq!(
        found.not_served,
        ["-R", "--random-sort", "--merge"]
            .into_iter()
            .map(str::to_owned)
            .collect()
    );
    assert_eq!(found.on_vfs, BTreeSet::from(["--include".to_owned()]));
}

/// The forms a reader's table serves, each with whether it takes a value, and the forms
/// it declares unserved.
fn declared(forms: &CommandSpec) -> (BTreeMap<String, Takes>, BTreeSet<String>) {
    let mut served = BTreeMap::new();
    for letter in forms.flags.chars() {
        served.insert(format!("-{letter}"), Takes::No);
    }
    for letter in forms.valued.chars() {
        served.insert(format!("-{letter}"), Takes::Yes);
    }
    for letter in forms.attached.chars() {
        served.insert(format!("-{letter}"), Takes::Optional);
    }
    let mut unserved: BTreeSet<String> = forms.unserved.chars().map(|c| format!("-{c}")).collect();
    for long in forms.long {
        let name = format!("--{}", long.name);
        match long.action {
            LongAction::Unserved => {
                unserved.insert(name);
            }
            LongAction::Served {
                arg: ArgKind::None, ..
            } => {
                served.insert(name, Takes::No);
            }
            LongAction::Served {
                arg: ArgKind::Required,
                ..
            } => {
                served.insert(name, Takes::Yes);
            }
            LongAction::Served {
                arg: ArgKind::Optional,
                ..
            } => {
                served.insert(name, Takes::Optional);
            }
        }
    }
    served.insert("--help".to_owned(), Takes::No);
    served.insert("--version".to_owned(), Takes::No);
    (served, unserved)
}

// ---------------------------------------------------------------------------
// The tests
// ---------------------------------------------------------------------------

#[test]
fn every_command_prints_one_manual_three_ways() {
    for name in NAMES {
        let ways: Vec<(String, String, i32)> = [
            format!("{name} --help </dev/null"),
            format!("help {name}"),
            format!("man {name}"),
        ]
        .iter()
        .map(|line| texts(line))
        .collect();
        let first = ways.first().unwrap();
        assert!(!first.0.is_empty(), "{name} --help printed nothing");
        for (line, (stdout, stderr, status)) in ["--help", "help", "man"].iter().zip(&ways) {
            assert_eq!(stdout, &first.0, "{name} by {line}");
            assert_eq!(stderr, "", "{name} by {line}");
            assert_eq!(*status, 0, "{name} by {line}");
        }
        assert_eq!(first.0, manual(name), "{name}");
    }
}

#[test]
fn every_manual_lists_what_its_reader_declares() {
    let mut held = 0;
    for (_, entry) in written() {
        let Some(forms) = programs::declared(entry.name) else {
            continue;
        };
        let found = listed(entry.text);
        let (served, unserved) = declared(forms);
        let listed: BTreeMap<String, Takes> = found
            .forms
            .iter()
            .filter(|(form, _)| !found.on_vfs.contains(*form))
            .map(|(form, takes)| (form.clone(), *takes))
            .collect();
        assert_eq!(listed, served, "{}: the options block", entry.name);
        assert_eq!(found.not_served, unserved, "{}: Not served", entry.name);
        assert!(found.fixed_line, "{}: the fixed line", entry.name);
        held += 1;
    }
    assert!(held > 0, "no library manual was held");
}

/// The value each value name is run with.
const VALUES: &[(&str, &str)] = &[
    ("NAME", "sort"),
    ("FILE", "/w/a.txt"),
    ("DIR", "/w"),
    ("N", "1"),
    ("STRING", "x"),
    ("WORD", "x"),
    ("VAR", "v"),
    ("ARRAY", "a"),
    ("FORMAT", "%s"),
    ("PATTERN", "*.txt"),
    ("GLOB", "*.txt"),
    ("MODE", "644"),
    ("OPTNAME", "nullglob"),
    ("SIGNAL", "TERM"),
    ("TYPE", "f"),
    ("DEPTH", "1"),
    ("SIZE", "1k"),
    ("TIME", "1"),
    ("PROMPT", "p"),
    ("DELIM", ","),
    ("R", "x"),
    ("DURATION", "1"),
];

/// The value a form's value name stands for, read from the options line it is on.
fn value_of(manual: &str, form: &str) -> String {
    let block = manual
        .lines()
        .skip_while(|line| *line != "Options:")
        .take_while(|line| !line.is_empty());
    for line in block {
        let body = line.trim_start();
        if line.len() - body.len() > 6 || !body.starts_with('-') {
            continue;
        }
        let forms = body.split("  ").next().unwrap_or_default();
        for spelled in forms.split(", ") {
            let (name, value) = match spelled.split_once(['=', ' ', '[']) {
                Some((name, value)) => (name, value.trim_matches(['[', ']', '='])),
                None => (spelled, ""),
            };
            if name == form && !value.is_empty() {
                let found = VALUES.iter().find(|(named, _)| *named == value);
                return found
                    .map(|(_, value)| (*value).to_owned())
                    .unwrap_or_else(|| panic!("no value for the value name {value} of {form}"));
            }
        }
    }
    String::new()
}

/// Whether standard error says the line refused `form`.
fn refused(stderr: &str, form: &str) -> bool {
    stderr.contains(&format!("{form}: invalid option"))
        || stderr.contains(&format!("{form}: invalid number"))
        || (stderr.contains("not supported") && stderr.contains(form))
        || stderr.contains(&format!("unknown predicate `{form}'"))
        || stderr.contains(&format!(
            "invalid option -- '{}'",
            form.trim_start_matches('-')
        ))
}

#[test]
fn every_listed_form_of_a_builtin_runs_as_its_manual_says() {
    let mut ran: BTreeMap<&str, usize> = BTreeMap::new();
    let mut wrong = Vec::new();
    for (group, entry) in written() {
        let line = |form: &str, value: &str| match entry.name {
            "find" => format!("find /w {form} {value}"),
            _ => format!("( {} {form} {value} ) </dev/null", entry.name),
        };
        if group.kind != Kind::Bash && entry.name != "find" {
            continue;
        }
        let found = listed(entry.text);
        for form in found.forms.keys() {
            let value = value_of(entry.text, form);
            let (_, stderr, _) = texts(&line(form, &value));
            *ran.entry(group.file).or_default() += 1;
            if refused(&stderr, form) {
                wrong.push(format!("{}: served {form} refused: {stderr}", entry.name));
            }
        }
        for form in &found.not_served {
            let (_, stderr, _) = texts(&line(form, ""));
            *ran.entry(group.file).or_default() += 1;
            if !refused(&stderr, form) {
                wrong.push(format!("{}: unserved {form} ran: {stderr}", entry.name));
            }
        }
        if found.fixed_line {
            let (_, stderr, _) = texts(&line("-Z", ""));
            *ran.entry(group.file).or_default() += 1;
            if !refused(&stderr, "-Z") {
                wrong.push(format!("{}: -Z ran: {stderr}", entry.name));
            }
        }
    }
    assert_eq!(wrong, Vec::<String>::new());
    assert!(ran.values().sum::<usize>() > 200, "expected forms to run");
}

/// How many lines the synopsis takes.
fn synopsis_lines(text: &str) -> usize {
    text.lines()
        .take_while(|line| line.starts_with("Usage: ") || line.starts_with("  or:  "))
        .count()
}

/// The parts of a manual in their order, and the lines of its description.
fn parts(name: &str, text: &str) -> Vec<&'static str> {
    let mut found = Vec::new();
    let blocks: Vec<&str> = text.split("\n\n").collect();
    for (at, block) in blocks.iter().enumerate() {
        let part = if at == 0 {
            "synopsis"
        } else if block.starts_with("Options:") {
            "options"
        } else if block.starts_with("  Any option not listed here is refused.") {
            "fixed"
        } else if block.starts_with("Not served: ") {
            "not served"
        } else if block.starts_with("Exit status: ") {
            assert!(block.lines().count() <= 3, "{name}: exit status");
            "exit status"
        } else if block.starts_with("Example:") || block.starts_with("Examples:") {
            "example"
        } else {
            let most = if name == "grep" { 7 } else { 6 };
            assert!(block.lines().count() <= most, "{name}: description");
            "description"
        };
        found.push(part);
    }
    found
}

const ORDER: &[&str] = &[
    "synopsis",
    "description",
    "options",
    "fixed",
    "not served",
    "exit status",
    "example",
];

/// The checks every printed manual meets: ASCII, 80 columns, no trailing space, one
/// final newline.
fn shaped(name: &str, text: &str) {
    assert!(text.is_ascii(), "{name}: not ASCII");
    assert!(
        text.ends_with('\n') && !text.ends_with("\n\n"),
        "{name}: end"
    );
    for line in text.lines() {
        assert!(line.len() <= 80, "{name}: {line}");
        assert_eq!(line.trim_end(), line, "{name}: trailing space");
    }
}

#[test]
fn every_manual_keeps_the_layout_and_the_budget() {
    for (group, entry) in written() {
        let name = entry.name;
        let mut host = world();
        let printed = run_on(&mut host, &format!("help '{name}'"));
        let text = String::from_utf8(printed.stdout).unwrap();
        assert_eq!(text, entry.text, "{name}: help prints the entry");
        shaped(name, &text);
        let mut lines = text.lines();
        assert!(
            lines
                .next()
                .unwrap()
                .starts_with(&format!("Usage: {name} "))
                || text.starts_with(&format!("Usage: {name}\n")),
            "{name}: line 1"
        );
        let purpose = manuals::purpose(&text);
        let refused = group.kind == Kind::Refused;
        let most = if refused { 2 } else { 1 };
        let head = text.split("\n\n").next().unwrap().lines().count();
        let wrapped = head - synopsis_lines(&text);
        assert!(
            wrapped <= most && purpose.ends_with('.'),
            "{name}: {purpose}"
        );
        assert!(refused || purpose.len() <= 68, "{name}: {purpose}");
        let found = parts(name, &text);
        let mut at = 0;
        for part in &found {
            let next = ORDER.iter().position(|o| o == part).unwrap();
            assert!(next >= at, "{name}: {part} out of order in {found:?}");
            at = next;
        }
        let (bytes, count) = if name == "grep" {
            (3072, 42)
        } else {
            (2048, 36)
        };
        assert!(text.len() <= bytes, "{name}: {} bytes", text.len());
        assert!(text.lines().count() <= count, "{name}: lines");
        help_and_version_lines(name, &text);
    }
    let alone = out("help");
    assert!(alone.len() <= 2048, "help alone: {} bytes", alone.len());
}

/// The `--help` and `--version` lines a manual ends its options with, by what the name reads.
fn help_and_version_lines(name: &str, text: &str) {
    let lines: Vec<&str> = text.lines().collect();
    let help = lines.iter().position(|l| l.starts_with("      --help "));
    let version = lines.iter().position(|l| l.starts_with("      --version "));
    match manuals::reads(name) {
        manuals::Reads::Both => {
            let (help, version) = (help.unwrap(), version.unwrap());
            assert_eq!(version, help + 1, "{name}");
            assert!(lines[help].contains("print this manual and exit"), "{name}");
            assert!(
                lines[version].ends_with("print the shell's version and exit"),
                "{name}"
            );
        }
        manuals::Reads::Help => {
            assert!(
                lines[help.unwrap()].ends_with("print this manual and exit 2"),
                "{name}"
            );
            assert_eq!(version, None, "{name}");
        }
        manuals::Reads::Neither => {
            assert_eq!((help, version), (None, None), "{name}");
        }
    }
}

#[test]
fn help_lists_the_four_groups() {
    let outcome = run("help");
    assert_eq!(outcome.status, 0);
    assert!(outcome.requests.is_empty(), "{:?}", outcome.requests);
    let text = String::from_utf8(outcome.stdout).unwrap();
    let mut blocks = text.split("\n\n");
    assert_eq!(
        blocks.next().unwrap(),
        "'help NAME', 'NAME --help' or 'man NAME' prints the manual of NAME."
    );
    let mut commands: Vec<&str> = NAMES.to_vec();
    commands.sort_unstable();
    let mut bash: Vec<&str> = BASH.to_vec();
    bash.push("help");
    bash.sort_unstable();
    let wanted: [(&str, Vec<&str>); 4] = [
        ("Commands:", commands),
        ("Builtins of bash:", bash),
        ("Keywords:", KEYWORDS.to_vec()),
        ("Refused by this shell:", REFUSED.to_vec()),
    ];
    for (heading, names) in wanted {
        let block = blocks.next().unwrap();
        let mut lines = block.lines();
        assert_eq!(lines.next().unwrap(), heading);
        let mut listed = Vec::new();
        for line in lines {
            assert!(line.starts_with("  ") && line.len() <= 80, "{line}");
            listed.extend(line.trim_start().split(' '));
        }
        assert_eq!(listed, names, "{heading}");
    }
    assert_eq!(blocks.next(), None);
    assert!(!text.contains(" awk"));
}

#[test]
fn help_and_man_answer_as_bash_and_man_db() {
    let man = manual("man");
    let help = manual("help");
    assert_eq!(texts("help man nosuch"), (man.clone(), String::new(), 0));
    let none = |name: &str| {
        format!(
            "bash: line 1: help: no help topics match `{name}'.  Try `help' to list the builtins.\n"
        )
    };
    assert_eq!(texts("help nosuch"), (String::new(), none("nosuch"), 1));
    assert_eq!(
        texts("help nosuch1 nosuch2"),
        (String::new(), none("nosuch2"), 1)
    );
    assert_eq!(texts("help then"), (String::new(), none("then"), 1));
    for word in KEYWORDS.iter().chain(REFUSED) {
        let (stdout, _, status) = texts(&format!("help '{word}'"));
        assert_eq!((stdout, status), (manual(word), 0), "help {word}");
    }
    assert_eq!(
        out("help -d man"),
        format!("man - {}\n", manuals::purpose(&man))
    );
    let synopsis = manuals::synopsis(&help);
    assert!(!synopsis.is_empty());
    let lines: String = synopsis
        .iter()
        .map(|line| format!("help: {line}\n"))
        .collect();
    assert_eq!(out("help -s help"), lines);
    assert_eq!(out("help -m man"), man);
    assert_eq!(
        texts("help -x"),
        (
            String::new(),
            "bash: line 1: help: -x: invalid option\nhelp: usage: help [-dms] [NAME]...\n"
                .to_owned(),
            2
        )
    );
    assert_eq!(texts("help --help"), (help.clone(), String::new(), 2));
    for name in ["cd", "type", "command"] {
        let (stdout, stderr, status) = texts(&format!("{name} --help"));
        assert_eq!((stderr.as_str(), status), ("", 2), "{name}");
        assert_eq!(stdout, manual(name), "{name}");
    }
    assert_eq!(
        texts("echo --help"),
        ("--help\n".to_owned(), String::new(), 0)
    );
    assert_eq!(out("man 1 man"), out("help man"));
    assert_eq!(out("man help"), out("help help"));
    for name in ["awk", "1"] {
        assert_eq!(
            texts(&format!("man {name}")),
            (String::new(), format!("No manual entry for {name}\n"), 16)
        );
    }
    assert_eq!(
        texts("man"),
        (
            String::new(),
            "What manual page do you want?\nFor example, try 'man man'.\n".to_owned(),
            1
        )
    );
    assert_eq!(
        texts("man -k man"),
        (
            String::new(),
            "man: option '-k' is not supported\n".to_owned(),
            1
        )
    );
}

#[test]
fn no_reader_takes_an_option_as_an_operand() {
    let created = |line: &str, path: &str| {
        let mut host = world();
        let outcome = run_on(&mut host, line);
        (
            String::from_utf8(outcome.stderr).unwrap(),
            outcome.status,
            host.exists(path),
        )
    };
    for line in [
        "touch -d x f",
        "touch -dx f",
        "touch --date x f",
        "touch -t 202601010000 f",
        "touch -r a.txt f",
        "touch --time atime f",
        "touch -cd x f",
    ] {
        let (stderr, status, made) = created(line, "/w/f");
        assert!(stderr.contains("is not supported"), "{line}: {stderr}");
        assert_eq!((status, made), (1, false), "{line}");
        let mut host = world();
        run_on(&mut host, line);
        for word in ["x", "202601010000", "atime", "/w/x", "/w/atime"] {
            assert!(
                !host.exists(&format!("/w/{word}")) && !host.exists(word),
                "{line}"
            );
        }
    }
    assert_eq!(
        texts("touch --nosuch f"),
        (
            String::new(),
            "touch: unrecognized option '--nosuch'\nTry 'touch --help' for more information.\n"
                .to_owned(),
            1
        )
    );
    assert_eq!(created("touch -am f", "/w/f"), (String::new(), 0, true));
    for line in [
        "mkdir -m 755 d",
        "mkdir -m755 d",
        "mkdir --mode=755 d",
        "mkdir -pm 755 d",
    ] {
        // The mode is served and checked: every valid mode gives the same directory here.
        assert_eq!(created(line, "/w/d"), (String::new(), 0, true), "{line}");
        assert!(!created(line, "/w/755").2, "{line}");
    }
    let (_, status, made) = created("tee -ai t < /dev/null", "/w/t");
    assert_eq!((status, made), (0, true));
    assert!(!created("tee -ai t < /dev/null", "/w/-ai").2);
    assert!(created("tee -- --x < /dev/null", "/w/--x").2);
    assert!(!created("tee -- --x < /dev/null", "/w/--").2);
    assert!(created("tee - < /dev/null", "/w/-").2);
    // `--output-error` takes its value only after `=`, so `warn` is a file, as in GNU's tee.
    let (stderr, status, made) = created("tee --output-error warn < /dev/null", "/w/warn");
    assert_eq!((stderr.as_str(), status, made), ("", 0, true));
    assert!(!created("tee --output-error warn < /dev/null", "/w/--output-error").2);
    for name in ["sort", "cat", "ls"] {
        let operand = if name == "ls" { "" } else { " a.txt" };
        let (_, stderr, _) = texts(&format!("{name} --nosuch{operand}"));
        assert_eq!(
            stderr,
            format!(
                "{name}: unrecognized option '--nosuch'\nTry '{name} --help' for more information.\n"
            )
        );
    }
    let (stderr, status, made) = created("touch --date=x f", "/w/f");
    assert_eq!(
        (stderr.as_str(), status, made),
        ("touch: option '--date=x' is not supported\n", 1, false)
    );
    for line in [
        "grep --max-count 1 needle a.txt",
        "grep --regexp needle a.txt",
    ] {
        assert_eq!(
            texts(line),
            ("needle\n".to_owned(), String::new(), 0),
            "{line}"
        );
    }
    for (line, path) in [
        ("touch --version", "/w/--version"),
        ("tee --version < /dev/null", "/w/--version"),
    ] {
        let mut host = world();
        let outcome = run_on(&mut host, line);
        let name = line.split(' ').next().unwrap();
        assert_eq!(
            String::from_utf8(outcome.stdout).unwrap(),
            manuals::version(name, DEFAULT_BRAND)
        );
        assert_eq!(outcome.status, 0);
        assert!(!host.exists(path), "{line}");
    }
    assert_eq!(texts("ls -lh / >/dev/null").2, 0);
    assert_eq!(texts("cp -p a.txt b").2, 0);
}

#[test]
fn a_help_word_is_the_manual_as_an_option_and_the_value_as_a_value() {
    assert_eq!(texts("grep --help"), (manual("grep"), String::new(), 0));
    assert_eq!(texts("grep -x --help"), (manual("grep"), String::new(), 0));
    assert_eq!(
        out("printf 'a --help b\\n' | grep -e --help"),
        "a --help b\n"
    );
    assert_eq!(
        texts("head -n --help"),
        (
            String::new(),
            "head: invalid number of lines: ‘--help’\n".to_owned(),
            1
        )
    );
    assert_eq!(
        texts("find . -name --help"),
        (String::new(), String::new(), 0)
    );
    assert_eq!(texts("find . -help"), (manual("find"), String::new(), 0));
    assert_eq!(texts("find --help"), (manual("find"), String::new(), 0));
    assert_eq!(
        texts("find . -version").0,
        manuals::version("find", DEFAULT_BRAND)
    );
    assert_eq!(texts("env sort --help"), (manual("sort"), String::new(), 0));
    assert_eq!(texts("env --help"), (manual("env"), String::new(), 0));
    assert_eq!(texts("sed --he"), (manual("sed"), String::new(), 0));
    assert_eq!(texts("sort --he"), (manual("sort"), String::new(), 0));
}

#[test]
fn version_is_the_shells_own() {
    let crate_version = env!("CARGO_PKG_VERSION");
    for name in NAMES {
        let (stdout, stderr, status) = texts(&format!("{name} --version </dev/null"));
        let entry = manuals::entry(name).unwrap();
        let mut wanted = format!("{name} ({DEFAULT_BRAND}) {crate_version}\n");
        if !entry.follows.is_empty() {
            wanted.push_str(&format!(
                "Serves a subset of the options of {}; '{name} --help' lists them.\n",
                entry.follows
            ));
        }
        assert_eq!(
            (stdout.as_str(), stderr.as_str(), status),
            (wanted.as_str(), "", 0),
            "{name}"
        );
        for line in [format!("{name} --help"), format!("{name} --version")] {
            let (stdout, stderr, _) = texts(&format!("{line} </dev/null"));
            for banned in ["Free Software Foundation", "GPL", "GNU sed) 4"] {
                assert!(
                    !stdout.contains(banned) && !stderr.contains(banned),
                    "{line}"
                );
            }
        }
    }
}

#[test]
fn a_refused_manual_names_the_reason_the_shell_prints() {
    for entry in GROUPS
        .iter()
        .filter(|group| group.kind == Kind::Refused)
        .flat_map(|group| group.manuals.iter())
    {
        let name = entry.name;
        let line = match name {
            "coproc" => "coproc true".to_owned(),
            _ => format!("{name} x"),
        };
        let (_, stderr, status) = texts(&line);
        assert_ne!(status, 0, "{name} ran");
        let reason = shell::syntax::REFUSED
            .iter()
            .find(|(word, _)| *word == name)
            .map_or("not supported in this shell", |(_, reason)| reason);
        if name != "coproc" {
            assert!(stderr.contains(reason), "{name}: {stderr}");
        }
        let purpose = manuals::purpose(entry.text);
        assert!(
            name == "coproc" || purpose.contains(reason),
            "{name}: {purpose}"
        );
        assert!(purpose.starts_with("Refused by this shell: "), "{name}");
    }
    assert_eq!(texts("help eval").2, 0);
}

#[test]
fn a_manual_sends_no_request() {
    for line in [
        "help sort",
        "sort --help",
        "man sort",
        "help",
        "help -d",
        "sort --version",
    ] {
        let outcome = run(line);
        assert_eq!(outcome.status, 0, "{line}");
        assert!(!outcome.stdout.is_empty(), "{line}");
        assert!(
            outcome.requests.is_empty(),
            "{line}: {:?}",
            outcome.requests
        );
    }
}

#[test]
fn every_listed_form_of_xargs_and_timeout_runs() {
    let mut wrong = Vec::new();
    let mut ran = 0;
    for name in ["xargs", "timeout"] {
        let text = manual(name);
        for form in listed(&text).forms.keys() {
            if form == "--help" || form == "--version" {
                continue;
            }
            let value = value_of(&text, form);
            let line = match name {
                "xargs" => format!("xargs {form} {value} echo </dev/null"),
                _ => format!("timeout {form} {value} 1 true"),
            };
            let (_, stderr, _) = texts(&line);
            ran += 1;
            if refused(&stderr, form) || stderr.contains("unrecognized option") {
                wrong.push(format!("{line}: {stderr}"));
            }
        }
    }
    assert_eq!(wrong, Vec::<String>::new());
    assert!(ran > 10, "{ran} forms run");
}

#[test]
fn the_manuals_of_stat_and_ls_name_what_the_programs_serve() {
    let text = manual("stat");
    let takes = text.split("FORMAT takes").nth(1).unwrap();
    let listed = takes.split('.').next().unwrap();
    for sequence in ["%n", "%N", "%s", "%F", "%A", "%a", "%y", "%Y", "%U"] {
        let (_, _, status) = texts(&format!("stat -c {sequence} /w/a.txt"));
        assert_eq!(
            status == 0,
            listed.contains(sequence),
            "stat -c {sequence}: status {status}, manual lists: {listed}"
        );
    }
    let (stdout, _, _) = texts("ls -l /w");
    assert!(stdout.starts_with("-rw"), "{stdout}");
    let l = manual("ls");
    let line = l.lines().find(|line| line.starts_with("  -l ")).unwrap();
    assert!(line.contains("mode"), "{line}");
}

#[test]
fn the_manuals_of_find_date_cp_and_mv_match_what_the_programs_serve() {
    let date_text = manual("date");
    let takes = date_text.split("FORMAT takes").nth(1).unwrap();
    let date_listed: BTreeSet<&str> = takes
        .split('.')
        .next()
        .unwrap()
        .split_whitespace()
        .collect();
    for letter in ('a'..='z').chain('A'..='Z') {
        let token = format!("%{letter}");
        let (stdout, _, status) = texts(&format!("date -d @0 +{token}"));
        let served = status == 0 && stdout != format!("{token}\n");
        assert_eq!(
            served,
            date_listed.contains(token.as_str()),
            "date +{token}: served={served}, manual lists: {date_listed:?}"
        );
    }

    let find_listed = listed(&manual("find"));
    for predicate in [
        "-name",
        "-iname",
        "-path",
        "-wholename",
        "-ipath",
        "-iwholename",
        "-type",
        "-empty",
        "-size",
        "-newer",
        "-true",
        "-false",
        "-print",
        "-print0",
        "-prune",
        "-quit",
        "-depth",
        "-d",
        "-maxdepth",
        "-mindepth",
    ] {
        assert!(
            find_listed.forms.contains_key(predicate),
            "find manual omits served predicate {predicate}"
        );
    }

    for name in ["cp", "mv"] {
        let text = manual(name);
        let interactive = text
            .lines()
            .find(|line| line.contains("-i, --interactive"))
            .unwrap();
        assert!(
            !interactive.contains("no effect") && interactive.contains("prompt"),
            "{name} manual misdescribes -i: {interactive}"
        );
    }
    let mv_text = manual("mv");
    let force = mv_text
        .lines()
        .find(|line| line.contains("-f, --force"))
        .unwrap();
    assert!(
        !force.contains("no effect"),
        "mv manual misdescribes -f: {force}"
    );
}

#[test]
fn host_config_drives_brand_manuals_and_spellings() {
    let mut host = world();
    let mut config = host.config();
    config.cwd = "/w".to_owned();
    config.brand = "acme shell".to_owned();
    let walk_manual = "Usage: walk PATH\nWalk a custom host graph.\n".to_owned();
    let custom_grep =
        "Usage: grep [OPTION]... PATTERNS [FILE]...\nCustom host grep manual.\n".to_owned();
    config.programs.push(("walk".to_owned(), ProgramKind::Host));
    config.programs.push(("wk".to_owned(), ProgramKind::Host));
    config
        .host_manuals
        .push(("walk".to_owned(), walk_manual.clone()));
    config
        .host_manuals
        .push(("grep".to_owned(), custom_grep.clone()));
    config
        .host_spellings
        .push(("wk".to_owned(), "walk".to_owned()));

    let help_alias = host.run("help wk", config.clone());
    let man_alias = host.run("man wk", config.clone());
    assert_eq!(
        (help_alias.stdout, help_alias.status),
        (walk_manual.as_bytes().to_vec(), 0)
    );
    assert_eq!(
        (man_alias.stdout, man_alias.status),
        (walk_manual.as_bytes().to_vec(), 0)
    );

    let grep_help = host.run("grep --help", config.clone());
    let help_grep = host.run("help grep", config.clone());
    assert_eq!(
        (grep_help.stdout, grep_help.status),
        (custom_grep.as_bytes().to_vec(), 0)
    );
    assert_eq!(
        (help_grep.stdout, help_grep.status),
        (custom_grep.as_bytes().to_vec(), 0)
    );

    let version = host.run("sort --version", config);
    assert_eq!(
        (String::from_utf8(version.stdout).unwrap(), version.status),
        (manuals::version("sort", "acme shell"), 0)
    );
}

#[test]
fn programs_table_declares_every_program_without_sentinel_keys() {
    let table_names: Vec<&str> = PROGRAMS.iter().map(|def| def.name).collect();
    assert_eq!(table_names, NAMES, "PROGRAMS and NAMES must match 1:1");
    for pair in table_names.windows(2) {
        assert!(
            pair[0] < pair[1],
            "PROGRAMS must be sorted: {:?} >= {:?}",
            pair[0],
            pair[1]
        );
    }
    for def in PROGRAMS {
        if def.name == "find" {
            assert!(
                def.spec.is_none(),
                "find uses expression grammar, not getopt"
            );
            continue;
        }
        let spec = def
            .spec
            .unwrap_or_else(|| panic!("{} must declare a CommandSpec", def.name));
        for entry in spec.long {
            if let LongAction::Served {
                key: OptKey::Short(flag),
                ..
            } = entry.action
            {
                assert!(
                    flag.is_ascii_graphic(),
                    "{}: --{} uses non-printable sentinel OptKey::Short({flag:?})",
                    def.name,
                    entry.name
                );
            }
        }
    }
}
