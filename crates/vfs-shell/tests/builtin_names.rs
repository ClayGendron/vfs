//! A command word of the shell is a builtin, at no path: `type` and
//! `command` name it one, `type -p` and `type -P` print no file for it, and
//! `builtin` runs it past a function of the same name.
#![allow(clippy::unwrap_used)]

use shell::host::{MemoryHost, Outcome};

fn run(source: &str) -> Outcome {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    host.run(source, config)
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
    assert_eq!(outcome.requests.len(), 0, "{:?}", outcome.requests);
}

#[test]
fn builtin_runs_a_builtin_of_the_library_past_a_function() {
    let outcome = run("sort() { echo f; }; printf 'b\\na\\n' | builtin sort");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "a\nb\n");
    assert_eq!(outcome.status, 0);
}
