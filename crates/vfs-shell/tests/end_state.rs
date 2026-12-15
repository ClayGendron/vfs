//! Where a line ended: the directory of its top-level shell and the scalars it
//! had exported, reported only by a line that ran to its end. A host keeps them
//! for a session's next line. The two names a host sets for every line, `PWD`
//! and `TMPDIR`, are neither counted nor reported.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::{MemoryHost, Outcome};
use shell::machine::{ENV_BYTES, EndState, HOST_SET};

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_dir("/work/notes");
    host
}

fn run_in(host: &mut MemoryHost, source: &str) -> Outcome {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.env = vec![
        ("HOME".to_owned(), "/".to_owned()),
        ("PWD".to_owned(), "/work".to_owned()),
        ("TMPDIR".to_owned(), "/tmp/ann/s1".to_owned()),
    ];
    host.run(source, config)
}

fn run(source: &str) -> Outcome {
    run_in(&mut host(), source)
}

fn end(source: &str) -> EndState {
    run(source).end.expect("a line that ran to its end")
}

fn pairs(list: &[(&str, &str)]) -> Vec<(String, String)> {
    list.iter()
        .map(|(name, value)| ((*name).to_owned(), (*value).to_owned()))
        .collect()
}

#[test]
fn a_done_line_reports_its_directory_and_exported_scalars() {
    let state = end("cd notes; export K=v; L=unexported; export -a LIST=(1 2); f() { :; }");
    assert_eq!(state.cwd, "/work/notes");
    assert_eq!(state.exported, Some(pairs(&[("HOME", "/"), ("K", "v")])));
    assert_eq!(state.bytes, 7);

    let unset = end("unset HOME");
    assert_eq!(unset.cwd, "/work");
    assert_eq!(unset.exported, Some(Vec::new()));
    assert_eq!(unset.bytes, 0);

    let exited = end("cd notes; export K=v; exit 3; cd /");
    assert_eq!(exited.cwd, "/work/notes");
    assert_eq!(exited.exported, Some(pairs(&[("HOME", "/"), ("K", "v")])));
    assert_eq!(run("cd notes; exit 3").status, 3);
}

#[test]
fn a_line_that_is_ended_reports_no_end() {
    let mut memory = host();
    let mut config = memory.config();
    config.cwd = "/work".to_owned();
    config.limits.loop_iterations = 10;
    let spent = memory.run("cd notes; while :; do :; done", config);
    assert!(spent.ended.is_some());
    assert_eq!(spent.end, None);

    let unparsed = run("cd notes; if");
    assert_eq!(unparsed.status, 2);
    assert_eq!(unparsed.end, None);
}

#[test]
fn variables_over_the_bound_are_counted_and_not_reported() {
    let at = ENV_BYTES - "HOME".len() - "/".len() - "K".len();
    let fits = end(&format!("export K=$(printf '%{at}s' x)"));
    assert_eq!(fits.bytes, ENV_BYTES as u64);
    assert_eq!(fits.exported.map(|kept| kept.len()), Some(2));

    let over = end(&format!("cd notes; export K=$(printf '%{}s' x)", at + 1));
    assert_eq!(over.bytes, ENV_BYTES as u64 + 1);
    assert_eq!(over.exported, None);
    assert_eq!(over.cwd, "/work/notes");
}

#[test]
fn a_subshell_does_not_move_the_reported_directory() {
    let state = end("(cd notes; export INNER=1; pwd); x=$(cd notes; pwd)");
    assert_eq!(state.cwd, "/work");
    assert_eq!(state.exported, Some(pairs(&[("HOME", "/")])));
}

#[test]
fn a_padded_cd_does_not_count_its_pwd() {
    assert_eq!(HOST_SET, ["PWD", "TMPDIR"]);
    let long = format!("/work/{}", "d".repeat(ENV_BYTES + 100));
    let mut memory = host();
    memory.add_dir(&long);
    let outcome = run_in(&mut memory, &format!("cd {long}; export TMPDIR=/elsewhere"));
    let state = outcome.end.expect("a line that ran to its end");
    assert_eq!(state.cwd, long);
    assert_eq!(state.exported, Some(pairs(&[("HOME", "/")])));
    assert_eq!(state.bytes, 5);
}
