//! `--` ends a builtin's options: a word after it is an operand, never read
//! again as an option. Each answer is bash's, words and status.
//! A `shopt` listing is padded to twenty columns, as the recorded bash 5.3 pads it.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::MemoryHost;

fn run(source: &str) -> (String, String, i32) {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/two.txt", b"a\nb\n");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    let outcome = host.run(source, config);
    (
        String::from_utf8(outcome.stdout).unwrap(),
        String::from_utf8(outcome.stderr).unwrap(),
        outcome.status,
    )
}

#[test]
fn unset_reads_a_dash_word_after_double_dash_as_a_name() {
    let (stdout, _, status) = run("x=1; f(){ :; }; unset -- -f x; echo \"${x-unset}\"; type -t f");
    assert_eq!((stdout.as_str(), status), ("unset\nfunction\n", 0));
}

#[test]
fn command_runs_a_dash_word_after_double_dash_as_the_command() {
    let (stdout, stderr, status) = run("command -- -v ls");
    assert_eq!(stdout, "");
    assert_eq!(stderr, "bash: line 1: -v: command not found\n");
    assert_eq!(status, 127);
}

#[test]
fn shopt_reads_a_dash_word_after_double_dash_as_an_option_name() {
    let (stdout, stderr, status) = run("shopt -- -s extglob");
    assert_eq!(
        stderr,
        "bash: line 1: shopt: -s: invalid shell option name\n"
    );
    assert_eq!(stdout, "extglob             \toff\n");
    assert_eq!(status, 1);
    let (stdout, _, status) = run("shopt -s -- extglob; shopt extglob");
    assert_eq!((stdout.as_str(), status), ("extglob             \ton\n", 0));
}

#[test]
fn wait_reads_a_dash_word_after_double_dash_as_a_job() {
    let (_, stderr, status) = run("wait -- -n");
    assert_eq!(
        stderr,
        "bash: line 1: wait: `-n': not a pid or valid job spec\n"
    );
    assert_eq!(status, 1);
}

#[test]
fn mapfile_reads_a_dash_word_after_double_dash_as_the_array() {
    let (_, stderr, status) = run("mapfile -- -t arr < two.txt");
    assert_eq!(
        stderr,
        "bash: line 1: mapfile: `-t': not a valid identifier\n"
    );
    assert_eq!(status, 1);
    let (stdout, _, status) = run("mapfile -t -- arr < two.txt; echo \"${arr[*]}\"");
    assert_eq!((stdout.as_str(), status), ("a b\n", 0));
}
