//! A listing comes a page at a time: `ls` asks the host for one page, writes
//! it, and asks the next only once its reader has taken the last, so a
//! listing costs one request a page consumed and a reader that leaves ends it.
//! Every count here is of requests and bytes, never of time.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::{MemoryHost, Outcome};
use shell::machine::{Entry, EntryKind, Limits, Machine, Reply, Request, Status, Stream};

/// The page size the vfs host lists with, so the counts here read as that host's.
const PAGE: usize = 1_000;

fn names(count: usize) -> Vec<String> {
    (0..count).map(|n| format!("f{n:05}")).collect()
}

fn world(names: &[String], page: Option<usize>) -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work/d");
    for name in names {
        host.add_file(&format!("/work/d/{name}"), b"");
    }
    host.list_page = page;
    host
}

fn run(host: &mut MemoryHost, source: &str) -> Outcome {
    run_sliced(host, source, None)
}

/// Slices a step may run before it yields: 1 makes every checkpoint hand control back, so a
/// count that held only for one order of the line's tasks fails under one of them.
const SLICES: [Option<u64>; 5] = [Some(1), Some(2), Some(3), Some(7), None];

fn run_sliced(host: &mut MemoryHost, source: &str, slice: Option<u64>) -> Outcome {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    if let Some(slice) = slice {
        config.limits.slice = slice;
    }
    host.run(source, config)
}

/// The `after` key of each `List` request the line asked, in order.
fn list_requests(outcome: &Outcome) -> Vec<String> {
    outcome
        .requests
        .iter()
        .filter(|request| request.contains("List {"))
        .cloned()
        .collect()
}

fn lines(names: &[String]) -> Vec<u8> {
    names
        .iter()
        .flat_map(|n| format!("{n}\n").into_bytes())
        .collect()
}

// ---------------------------------------------------------------------------
// Pages asked
// ---------------------------------------------------------------------------

#[test]
fn a_listing_of_ten_thousand_names_asks_ten_pages_each_after_the_last() {
    let all = names(10_000);
    for slice in SLICES {
        let mut host = world(&all, Some(PAGE));
        let outcome = run_sliced(&mut host, "ls d | wc -l", slice);
        assert_eq!(list_requests(&outcome).len(), 10, "slice {slice:?}");
    }
    let mut host = world(&all, Some(PAGE));
    let outcome = run(&mut host, "ls d | wc -l");
    assert_eq!(outcome.stdout, b"10000\n");
    assert_eq!(outcome.statuses, vec![vec![0, 0]]);
    let asked = list_requests(&outcome);
    assert_eq!(asked.len(), 10, "{asked:?}");
    assert!(asked[0].contains("after: None"), "{}", asked[0]);
    for (page, request) in asked.iter().enumerate().skip(1) {
        let last = &all[page * PAGE - 1];
        assert!(
            request.contains(&format!("after: Some(\"/work/d/{last}\")")),
            "{request}"
        );
    }
}

#[test]
fn a_reader_that_stops_ends_the_listing_after_one_page() {
    let all = names(10_000);
    for slice in SLICES {
        let mut host = world(&all, Some(PAGE));
        let line = "ls d | head -3; echo ${PIPESTATUS[@]}";
        let outcome = run_sliced(&mut host, line, slice);
        assert_eq!(
            outcome.stdout, b"f00000\nf00001\nf00002\n141 0\n",
            "slice {slice:?}"
        );
        assert_eq!(list_requests(&outcome).len(), 1, "slice {slice:?}");
    }
}

#[test]
fn a_while_read_loop_gets_every_name_once_in_order() {
    let all = names(10_000);
    for slice in SLICES {
        let mut host = world(&all, Some(PAGE));
        let line = "ls d | while IFS= read -r line; do printf '%s\\n' \"$line\"; done";
        let outcome = run_sliced(&mut host, line, slice);
        assert_eq!(outcome.stdout, lines(&all), "slice {slice:?}");
        assert!(outcome.stderr.is_empty());
        assert_eq!(outcome.statuses, vec![vec![0, 0]]);
        assert_eq!(list_requests(&outcome).len(), 10, "slice {slice:?}");
    }
}

#[test]
fn every_name_is_printed_whatever_the_pages_and_a_directory_is_listed_once_per_page() {
    let all = names(25);
    for page in [1, 2, 3, 24, 25, 26] {
        let mut host = world(&all, Some(page));
        let outcome = run(&mut host, "ls d");
        assert_eq!(outcome.stdout, lines(&all), "page {page}");
        assert_eq!(
            list_requests(&outcome).len(),
            all.len().div_ceil(page).max(1)
        );
    }
}

// ---------------------------------------------------------------------------
// The output does not depend on the pages
// ---------------------------------------------------------------------------

const TREE_LINE: &str = "ls; ls -a; ls -A; ls -r; ls -R; ls -F; ls -p; ls -ra t; ls t t/s; \
    ls -a t/s; echo *; echo t/*; find . | sort; grep -r x . | sort; cp -r t c && ls -R c; \
    rm -r c; ls; rm t/s/e 2>&1; ls t/e* 2>&1";

fn tree(page: Option<usize>) -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    for name in [
        "-x", " sp", "#h", ".h", "B", "Z", "_u", "a", "z", "~t", "\u{e9}", "t/s/e", "t/s/-f",
        "t/s/.g", "t/b", "t/.c", "t/-d",
    ] {
        host.add_file(&format!("/work/{name}"), b"x\n");
    }
    host.add_dir("/work/t/s/e");
    host.add_dir("/work/t/empty");
    host.list_page = page;
    host
}

#[test]
fn output_is_the_same_whatever_the_listing_pages() {
    let whole = run(&mut tree(None), TREE_LINE);
    assert!(whole.stdout.starts_with(b" sp\n#h\n-x\n"), "{whole:?}");
    for (page, slice) in [1, 2, 3].into_iter().flat_map(|p| SLICES.map(|s| (p, s))) {
        let paged = run_sliced(&mut tree(Some(page)), TREE_LINE, slice);
        assert_eq!(
            String::from_utf8_lossy(&paged.stdout),
            String::from_utf8_lossy(&whole.stdout),
            "page {page}"
        );
        assert_eq!(paged.stderr, whole.stderr, "page {page}");
        assert_eq!(paged.status, whole.status, "page {page}");
        assert!(list_requests(&paged).len() > list_requests(&whole).len());
    }
}

#[test]
fn ls_a_puts_dot_and_dot_dot_at_their_byte_place_across_pages() {
    for page in [None, Some(1), Some(2)] {
        let outcome = run(&mut tree(page), "ls -a");
        assert_eq!(
            String::from_utf8_lossy(&outcome.stdout),
            " sp\n#h\n-x\n.\n..\n.h\nB\nZ\n_u\na\nt\nz\n~t\n\u{e9}\n",
            "page {page:?}"
        );
    }
}

// ---------------------------------------------------------------------------
// A host whose key does not advance
// ---------------------------------------------------------------------------

/// Run `source`, answering every `List` with one entry and the key it was asked with.
fn run_with_a_stuck_key(source: &str) -> Outcome {
    let mut host = MemoryHost::new();
    host.add_dir("/work/d");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.limits = Limits::default();
    let mut machine = Machine::new(source, config).unwrap();
    let mut outcome = Outcome::default();
    let mut replies = Vec::new();
    for _ in 0..1_000 {
        let step = machine.step(std::mem::take(&mut replies));
        for (stream, bytes) in step.output {
            match stream {
                Stream::Stdout => outcome.stdout.extend_from_slice(&bytes),
                Stream::Stderr => outcome.stderr.extend_from_slice(&bytes),
            }
        }
        for (key, request) in step.requests {
            outcome.requests.push(format!("{key} {request:?}"));
            let reply = match &request {
                Request::List { after, .. } => Reply::Entries {
                    entries: vec![Entry {
                        name: "n".to_owned(),
                        kind: EntryKind::File,
                        executable: false,
                        readable: true,
                        writable: true,
                    }],
                    next: Some(after.clone().unwrap_or_else(|| "/work/d/n".to_owned())),
                },
                other => host.answer_keyed(&key, other),
            };
            replies.push((key, reply));
        }
        match step.status {
            Status::Running => {}
            Status::Done(status) | Status::Ended(_, status) => {
                outcome.status = status;
                return outcome;
            }
        }
    }
    panic!("the line asked pages without end: {outcome:?}");
}

#[test]
fn a_page_whose_key_does_not_advance_ends_the_listing() {
    let outcome = run_with_a_stuck_key("ls d");
    assert_eq!(outcome.stdout, b"n\n");
    assert_eq!(
        String::from_utf8_lossy(&outcome.stderr),
        "ls: reading directory 'd': Invalid argument\n"
    );
    assert_eq!(outcome.status, 2);
    assert_eq!(list_requests(&outcome).len(), 2);
}

#[test]
fn a_walk_whose_key_does_not_advance_ends_and_does_not_loop() {
    let outcome = run_with_a_stuck_key("echo d/*; find d | head -1");
    assert_eq!(outcome.status, 0, "{outcome:?}");
}

// ---------------------------------------------------------------------------
// A host that does not page
// ---------------------------------------------------------------------------

#[test]
fn a_host_that_answers_in_one_page_is_asked_once() {
    let all = names(2_500);
    let mut host = world(&all, None);
    let outcome = run(&mut host, "ls d | wc -l");
    assert_eq!(outcome.stdout, b"2500\n");
    assert_eq!(list_requests(&outcome).len(), 1);
}
