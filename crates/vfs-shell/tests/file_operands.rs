//! A file command that could not look at, list or remove part of what it was given says so on
//! standard error and ends non-zero: a failed lookup is never read as absence, and a walk that
//! left part of a tree behind never reports success.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use shell::host::MemoryHost;
use shell::machine::{HostError, Machine, Reply, Request, Status, Stream};

/// What a line printed, the status it ended with, and every request it sent.
struct Ran {
    stdout: String,
    stderr: String,
    status: i32,
    requests: Vec<Request>,
}

impl Ran {
    fn removes(&self) -> Vec<&Request> {
        self.requests
            .iter()
            .filter(|request| matches!(request, Request::Remove { .. }))
            .collect()
    }
}

fn world() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/w/tree/broken");
    host.add_file("/w/tree/a.txt", b"alpha\n");
    host.add_file("/w/tree/broken/b.txt", b"beta\n");
    host.add_file("/w/x.txt", b"x\n");
    host
}

/// Run `source` in `/w` with `stdin`, answering a request `fails` picks with an input/output
/// error and every other one from the memory host.
fn run(source: &str, stdin: &[u8], fails: impl Fn(&Request) -> bool) -> (Ran, MemoryHost) {
    let mut host = world();
    let mut config = host.config();
    config.cwd = "/w".to_owned();
    config.stdin = stdin.to_vec();
    let mut machine = Machine::new(source, config).unwrap();
    let mut ran = Ran {
        stdout: String::new(),
        stderr: String::new(),
        status: 0,
        requests: Vec::new(),
    };
    let mut replies = Vec::new();
    loop {
        let step = machine.step(std::mem::take(&mut replies));
        for (stream, bytes) in step.output {
            let text = String::from_utf8_lossy(&bytes).into_owned();
            match stream {
                Stream::Stdout => ran.stdout.push_str(&text),
                Stream::Stderr => ran.stderr.push_str(&text),
            }
        }
        for (key, request) in step.requests {
            let reply = if fails(&request) {
                Reply::Error(HostError::Io)
            } else {
                host.answer_keyed(&key, &request)
            };
            ran.requests.push(request);
            replies.push((key, reply));
        }
        match step.status {
            Status::Running => {}
            Status::Done(status) | Status::Ended(_, status) => {
                ran.status = status;
                return (ran, host);
            }
        }
    }
}

fn stat_of(path: &'static str) -> impl Fn(&Request) -> bool {
    move |request| matches!(request, Request::Stat { path: asked } if asked == path)
}

// ---------------------------------------------------------------------------
// A failed lookup is not absence
// ---------------------------------------------------------------------------

#[test]
fn rm_f_reports_a_failed_lookup_and_removes_nothing() {
    for source in ["rm -f x.txt; echo st=$?", "rm x.txt; echo st=$?"] {
        let (ran, host) = run(source, b"", stat_of("/w/x.txt"));
        assert_eq!(ran.stdout, "st=1\n", "{source}");
        assert_eq!(
            ran.stderr, "rm: cannot remove 'x.txt': Input/output error\n",
            "{source}"
        );
        assert!(ran.removes().is_empty(), "{source}");
        assert!(host.exists("/w/x.txt"));
    }
}

#[test]
fn rm_f_still_passes_over_an_absent_operand_quietly() {
    let (ran, _) = run("rm -f nope x.txt; echo st=$?", b"", |_| false);
    assert_eq!(ran.stdout, "st=0\n");
    assert_eq!(ran.stderr, "");
    assert_eq!(ran.removes().len(), 1);
}

// ---------------------------------------------------------------------------
// A walk that left part of a tree behind says so
// ---------------------------------------------------------------------------

#[test]
fn rm_r_reports_a_removal_the_host_refused() {
    let (ran, host) = run("rm -rf tree; echo st=$?", b"", |request| {
        matches!(request, Request::Remove { .. })
    });
    assert_eq!(ran.stdout, "st=1\n");
    assert_eq!(ran.stderr, "rm: cannot remove 'tree': Input/output error\n");
    assert!(host.exists("/w/tree/a.txt"));
}

#[test]
fn rm_ri_reports_a_directory_it_could_not_list_and_keeps_every_parent() {
    let yes = b"y\ny\ny\ny\ny\ny\n";
    let (ran, host) = run(
        "rm -ri tree; echo st=$?",
        yes,
        |request| matches!(request, Request::List { path, .. } if path == "/w/tree/broken"),
    );
    assert_eq!(ran.stdout, "st=1\n");
    assert!(
        ran.stderr
            .contains("rm: cannot remove 'tree/broken': Input/output error\n"),
        "{}",
        ran.stderr
    );
    let removed: Vec<&Request> = ran.removes();
    assert_eq!(
        removed,
        [&Request::Remove {
            path: "/w/tree/a.txt".to_owned(),
            recursive: false
        }]
    );
    assert!(host.exists("/w/tree/broken/b.txt"));
    assert!(host.exists("/w/tree"));
}

#[test]
fn rm_ri_reports_a_child_it_could_not_look_at_and_neither_asks_about_it_nor_removes_it() {
    let yes = b"y\ny\ny\ny\ny\ny\n";
    let (ran, host) = run("rm -ri tree; echo st=$?", yes, stat_of("/w/tree/a.txt"));
    assert_eq!(ran.stdout, "st=1\n");
    assert!(
        ran.stderr
            .contains("rm: cannot remove 'tree/a.txt': Input/output error\n"),
        "{}",
        ran.stderr
    );
    assert!(
        !ran.stderr
            .contains("remove regular empty file 'tree/a.txt'"),
        "{}",
        ran.stderr
    );
    assert!(host.exists("/w/tree/a.txt"));
    assert!(host.exists("/w/tree"));
    assert!(ran.removes().iter().all(|request| !matches!(
        request,
        Request::Remove { path, .. } if path == "/w/tree" || path == "/w/tree/a.txt"
    )));
}

// ---------------------------------------------------------------------------
// A recursive copy never puts a file over a directory or a directory over a file
// ---------------------------------------------------------------------------

#[test]
fn cp_r_keeps_a_directory_that_stands_where_the_tree_has_a_file() {
    let (ran, host) = run(
        "mkdir -p into/a.txt/kept; cp -r tree/. into; echo st=$?",
        b"",
        |_| false,
    );
    assert_eq!(ran.stdout, "st=1\n", "{}", ran.stderr);
    assert!(host.exists("/w/into/a.txt/kept"));
    assert_eq!(host.file("/w/into/a.txt"), None);
    assert_eq!(host.file("/w/into/broken/b.txt"), None);
}

#[test]
fn mkdir_p_makes_nothing_beneath_a_file() {
    let (ran, host) = run("mkdir -p x.txt/sub/deeper; echo st=$?", b"", |_| false);
    assert_eq!(ran.stdout, "st=1\n", "{}", ran.stderr);
    assert!(ran.stderr.contains("Not a directory"), "{}", ran.stderr);
    assert_eq!(host.file("/w/x.txt"), Some(&b"x\n"[..]));
    assert!(!host.exists("/w/x.txt/sub"));
}
