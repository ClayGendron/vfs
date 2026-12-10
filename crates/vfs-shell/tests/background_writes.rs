//! Jobs that run at once and each write a file keep every byte they write: each file is
//! written once for each range of bytes, and no shell flushes a writer another shell owns.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

use shell::host::{MemoryHost, Outcome};

fn run_on(host: &mut MemoryHost, source: &str) -> Outcome {
    host.add_dir("/w");
    let mut config = host.config();
    config.cwd = "/w".to_owned();
    host.run(source, config)
}

fn run(source: &str) -> (MemoryHost, Outcome) {
    let mut host = MemoryHost::new();
    let outcome = run_on(&mut host, source);
    (host, outcome)
}

/// The `Write` requests the line asked for `path`, in order.
fn writes<'a>(outcome: &'a Outcome, path: &str) -> Vec<&'a str> {
    let needle = format!("Write {{ path: \"{path}\",");
    outcome
        .requests
        .iter()
        .filter(|request| request.contains(&needle))
        .map(String::as_str)
        .collect()
}

/// Each path holds its bytes and was written exactly once.
fn written_once(host: &MemoryHost, outcome: &Outcome, files: &[(&str, &str)]) {
    for (path, bytes) in files {
        assert_eq!(
            host.file(path),
            Some(bytes.as_bytes()),
            "{path}: {outcome:?}"
        );
        let asked = writes(outcome, path);
        assert_eq!(asked.len(), 1, "{path}: {asked:#?}");
        assert!(!asked[0].contains("data: []"), "{path}: {asked:#?}");
    }
}

#[test]
fn two_background_writers_to_two_files_each_write_their_file_once() {
    let source = "echo x > f1 & echo y > f2 & wait";
    let (host, outcome) = run(source);
    written_once(&host, &outcome, &[("/w/f1", "x\n"), ("/w/f2", "y\n")]);
    let mut host = MemoryHost::new();
    host.reverse_replies = true;
    let outcome = run_on(&mut host, source);
    written_once(&host, &outcome, &[("/w/f1", "x\n"), ("/w/f2", "y\n")]);
}

#[test]
fn three_background_writers_each_write_their_file_once() {
    let (host, outcome) = run("echo x > f1 & echo y > f2 & echo z > f3 & wait");
    written_once(
        &host,
        &outcome,
        &[("/w/f1", "x\n"), ("/w/f2", "y\n"), ("/w/f3", "z\n")],
    );
}

#[test]
fn writers_in_a_group_and_waited_by_pid_each_write_their_file_once() {
    let (host, outcome) = run("{ echo x > f1 & echo y > f2 & }; wait");
    written_once(&host, &outcome, &[("/w/f1", "x\n"), ("/w/f2", "y\n")]);
    let (host, outcome) = run("echo x > f1 & echo y > f2 & wait $!; wait");
    written_once(&host, &outcome, &[("/w/f1", "x\n"), ("/w/f2", "y\n")]);
}

#[test]
fn two_pipeline_stages_that_each_write_a_file_write_it_once() {
    let (host, outcome) = run("echo x > f1 | echo y > f2");
    written_once(&host, &outcome, &[("/w/f1", "x\n"), ("/w/f2", "y\n")]);
}

#[test]
fn two_background_appenders_to_one_file_keep_both_lines() {
    let (host, outcome) = run("echo x >> f & echo y >> f & wait");
    let mut lines: Vec<&[u8]> = host
        .file("/w/f")
        .unwrap()
        .split_inclusive(|b| *b == b'\n')
        .collect();
    lines.sort_unstable();
    assert_eq!(lines, [b"x\n".as_slice(), b"y\n"], "{outcome:?}");
    assert_eq!(writes(&outcome, "/w/f").len(), 2, "{outcome:?}");
}

#[test]
fn a_foreground_reader_after_wait_reads_what_the_job_wrote() {
    let (_, outcome) = run("echo x > f1 & echo y > f2 & wait; read -r v < f2; echo \"$v\"");
    assert_eq!(outcome.stdout, b"y\n", "{outcome:?}");
}

#[test]
fn a_refused_write_is_said_once_by_the_job_that_owns_it() {
    let mut host = MemoryHost::new();
    host.refuse_write = Some(("/w/f2".to_owned(), 0));
    let outcome = run_on(&mut host, "echo x > f1 & echo y > f2 & wait");
    let stderr = String::from_utf8(outcome.stderr.clone()).unwrap();
    assert_eq!(stderr.matches("f2").count(), 1, "{stderr}");
    assert_eq!(host.file("/w/f1"), Some(b"x\n".as_slice()), "{outcome:?}");
    assert_eq!(writes(&outcome, "/w/f2").len(), 1, "{outcome:?}");
}

#[test]
fn a_reader_of_a_file_whose_first_write_is_in_flight_waits_and_sends_no_second_write() {
    let (host, outcome) = run("echo x > f & test -e g; cat f; wait; cat f");
    written_once(&host, &outcome, &[("/w/f", "x\n")]);
    assert!(outcome.stdout.ends_with(b"x\n"), "{outcome:?}");
}

#[test]
fn a_reader_of_two_files_whose_writes_are_in_flight_reads_each_once_written() {
    let (host, outcome) = run("echo x > f & echo y > g & test -e h; cat f g; wait; cat f g");
    written_once(&host, &outcome, &[("/w/f", "x\n"), ("/w/g", "y\n")]);
    assert!(outcome.stdout.ends_with(b"x\ny\n"), "{outcome:?}");
}

#[test]
fn a_job_that_ends_sends_no_bytes_another_job_holds() {
    let (host, outcome) = run("{ echo a; test -e z; echo b; } > f & test -e y & wait");
    assert_eq!(host.file("/w/f"), Some(b"a\nb\n".as_slice()), "{outcome:?}");
    let asked = writes(&outcome, "/w/f");
    assert_eq!(asked.len(), 2, "{asked:#?}");
    assert!(asked[0].contains("data: []"), "{asked:#?}");
}

#[test]
fn cd_and_glob_sync_buffered_writes_before_stat() {
    // Two host round trips let `echo hi > /w/fresh &` pass `openable` (Stat file + Stat parent)
    // and enter its in-flight `Write`; with `reverse_replies`, an unsynced `Stat` in `cd`
    // would race ahead of the `Write` and report "No such file or directory".
    let mut host = MemoryHost::new();
    host.add_dir("/w");
    host.reverse_replies = true;
    let outcome = run_on(
        &mut host,
        "echo hi > /w/fresh & test -e /w/a; test -e /w/b; cd /w/fresh; wait",
    );
    let stderr = String::from_utf8(outcome.stderr).unwrap();
    assert!(
        stderr.contains("Not a directory"),
        "cd stat missed deferred write: {stderr:?}"
    );

    // Same for globbing `exists()` via Stat (literal segment after wildcard).
    let mut host = MemoryHost::new();
    host.add_dir("/w");
    host.add_dir("/w/sub");
    host.reverse_replies = true;
    let outcome = run_on(
        &mut host,
        "shopt -s nullglob; echo hi > /w/sub/fresh & test -e /w/a; test -e /w/b; echo /w/s*/fresh; wait",
    );
    assert_eq!(
        String::from_utf8(outcome.stdout).unwrap(),
        "/w/sub/fresh\n",
        "glob stat missed deferred write"
    );
    assert_eq!(host.file("/w/sub/fresh"), Some(b"hi\n".as_slice()));
}
