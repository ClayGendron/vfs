//! A command word of the shell is a builtin, at no path: `type` and
//! `command` name it one, `type -p` and `type -P` print no file for it, and
//! `builtin` runs it past a function of the same name, as the plain word runs.
#![allow(clippy::unwrap_used)]

use shell::host::{MemoryHost, Outcome};
use shell::machine::{Config, ProgramKind};

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_program("shout", shout);
    host
}

fn config(host: &MemoryHost) -> Config {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config
        .programs
        .push(("shout".to_owned(), ProgramKind::Host));
    config
}

fn run(source: &str) -> Outcome {
    let mut host = host();
    let config = config(&host);
    host.run(source, config)
}

fn texts(outcome: Outcome) -> (String, String, i32) {
    (
        String::from_utf8(outcome.stdout).unwrap(),
        String::from_utf8(outcome.stderr).unwrap(),
        outcome.status,
    )
}

fn shout(args: &[String], input: &[u8]) -> (Vec<u8>, Vec<u8>, i32) {
    let mut out = input.to_ascii_uppercase();
    for arg in args {
        out.extend_from_slice(arg.as_bytes());
        out.push(b'\n');
    }
    (out, b"shout: done\n".to_vec(), 3)
}

#[test]
fn a_builtin_of_the_library_is_named_a_builtin() {
    let outcome = run(
        "type sort; type -t sort; type -a sort; command -v sort; command -V sort; \
         type -p sort; echo $?; type -P sort; echo $?; type -p echo; echo $?",
    );
    assert_eq!(
        String::from_utf8(outcome.stdout).unwrap(),
        "sort is a shell builtin\nbuiltin\nsort is a shell builtin\nsort\n\
         sort is a shell builtin\n0\n1\n0\n"
    );
    assert_eq!(
        outcome.requests.len(),
        2,
        "only type -a and type -P search PATH: {:?}",
        outcome.requests
    );
    assert!(outcome.requests.iter().all(|r| r.contains("Lookup {")));
}

#[test]
fn builtin_runs_a_builtin_of_the_library_past_a_function() {
    let outcome = run("sort() { echo f; }; printf 'b\\na\\n' | builtin sort");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "a\nb\n");
    assert_eq!(outcome.status, 0);
}

#[test]
fn builtin_runs_a_builtin_with_its_words_as_the_plain_word_runs_it() {
    let setup = "printf 'b\\na\\n' > f; ";
    let plain = "sort -r < f; grep -c z f; echo $?; printf 'q\\n' | shout x y 2>&1; echo $?";
    let through_builtin = "sort() { :; }; grep() { :; }; shout() { :; }; \
        builtin sort -r < f; builtin grep -c z f; echo $?; \
        printf 'q\\n' | builtin shout x y 2>&1; echo $?";
    let expected = (
        "b\na\n0\n1\nQ\nx\ny\nshout: done\n3\n".to_owned(),
        String::new(),
        0,
    );
    assert_eq!(texts(run(&format!("{setup}{plain}"))), expected);
    assert_eq!(texts(run(&format!("{setup}{through_builtin}"))), expected);
}

#[test]
fn type_with_p_or_cap_p_finds_no_file_and_says_nothing() {
    let outcome = run(
        "type -P if; echo $?; f() { :; }; type -P f; echo $?; type -P echo; echo $?; \
         type -p nosuch; echo $?",
    );
    assert_eq!(
        texts(outcome),
        ("1\n1\n1\n1\n".to_owned(), String::new(), 0)
    );
}

#[test]
fn the_last_of_t_p_and_cap_p_decides_how_type_answers_and_cap_p_holds() {
    let outcome = run(
        "type -p -t cd; type -t -p cd; echo $?; f() { :; }; type -P -t f; echo $?; \
         type -P -p f; echo $?",
    );
    assert_eq!(
        texts(outcome),
        ("builtin\n0\n1\n1\n".to_owned(), String::new(), 0)
    );
}

#[test]
fn a_name_the_host_does_not_mount_is_no_builtin() {
    let mut host = host();
    let mut config = config(&host);
    config.programs.retain(|(name, _)| name != "sort");
    let outcome = host.run(
        "type sort; echo $?; command -v sort; echo $?; builtin sort; echo $?",
        config,
    );
    assert_eq!(
        texts(outcome),
        (
            "1\n1\n1\n".to_owned(),
            "bash: line 1: type: sort: not found\n\
             bash: line 1: builtin: sort: not a shell builtin\n"
                .to_owned(),
            0
        )
    );
}
