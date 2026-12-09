//! `-nt` and `-ot` compare the times the host gives for when each file last
//! changed, as bash compares modification times: equal times are neither
//! newer nor older, and a file that exists is newer than one that does not.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use shell::host::{MemoryHost, Outcome};

fn run(source: &str, setup: impl Fn(&mut MemoryHost)) -> Outcome {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/old", b"");
    host.add_file("/work/new", b"");
    host.add_file("/work/same", b"");
    setup(&mut host);
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    host.run(source, config)
}

/// Each test of the line printed as `0` or `1`, in order.
const LINE: &str = "for t in 'new -nt old' 'new -ot old' 'old -nt new' 'old -ot new' 'old -nt same' \
    'old -ot same' 'new -nt gone' 'gone -ot new' 'gone -nt new' 'new -ot gone' 'gone -nt none'; do \
    [ $t ]; printf %s $?; done; echo; [[ new -nt old ]]; echo $?; [[ old -ot new ]]; echo $?; \
    [[ old -nt new ]]; echo $?";

#[test]
fn a_later_time_is_newer_and_an_equal_time_is_neither() {
    let outcome = run(LINE, |host| {
        host.set_modified("/work/old", 1_700_000_000_000_000);
        host.set_modified("/work/same", 1_700_000_000_000_000);
        host.set_modified("/work/new", 1_700_000_000_000_001);
    });
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "01101100111\n0\n0\n1\n"
    );
    assert!(outcome.stderr.is_empty());
}

#[test]
fn files_whose_times_are_unknown_are_neither_newer_nor_older() {
    let outcome = run(LINE, |_| {});
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "11111100111\n1\n1\n1\n"
    );
}
