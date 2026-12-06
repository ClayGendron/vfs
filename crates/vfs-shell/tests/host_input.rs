//! What a program the host runs is told about its standard input, and what it takes of it: a
//! start says whether the input is directly connected to the command that started the program,
//! and the machine reads that input only for a program whose host says it reads.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
#![allow(clippy::arithmetic_side_effects)]

use shell::host::{MemoryHost, Outcome};

fn deaf(_args: &[String], _input: &[u8]) -> (Vec<u8>, Vec<u8>, i32) {
    (b"p\n".to_vec(), Vec::new(), 0)
}

fn count(_args: &[String], input: &[u8]) -> (Vec<u8>, Vec<u8>, i32) {
    (format!("{}\n", input.len()).into_bytes(), Vec::new(), 0)
}

fn run(source: &str) -> Outcome {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/f", b"one\ntwo\n");
    host.add_file("/work/empty", b"");
    host.add_program_without_input("p", deaf);
    host.add_program("count", count);
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    host.run(source, config)
}

/// Whether each start of `p` in `source` was told its input is directly connected, in order.
fn piped(source: &str) -> Vec<bool> {
    let outcome = run(source);
    let stderr = String::from_utf8_lossy(&outcome.stderr);
    assert!(stderr.is_empty(), "{source}: {stderr}");
    outcome
        .requests
        .iter()
        .filter(|r| r.contains("Start") && r.contains("name: \"p\""))
        .map(|r| r.contains("piped: true"))
        .collect()
}

// ---------------------------------------------------------------------------
// A start says whether the input is directly connected
// ---------------------------------------------------------------------------

#[test]
fn a_stage_after_the_first_and_a_command_with_its_own_input_are_piped() {
    for source in [
        "echo x | p",
        "p < f",
        "p <<< x",
        "p <<EOF\nx\nEOF",
        "p <<EOF\nEOF",
        "p < empty",
        "p <> f",
        "p </dev/null < f",
        "p 0>/dev/null < f",
        "p 3< f 0>&3",
        "echo x | p 0>&0",
        "p 3< f <&3",
        "{ p <&3; } 3< f",
        "echo x | command p",
        "shopt -s lastpipe; echo x | p",
        "echo x | cat | p",
    ] {
        assert_eq!(piped(source), [true], "{source}");
    }
}

#[test]
fn a_command_with_no_pipe_of_its_own_is_not_piped() {
    for source in [
        "p",
        "p | cat",
        "p </dev/null",
        "p <&-",
        "p < f </dev/null",
        "echo x | p </dev/null",
        "echo x | p <&-",
        "p 0>/dev/null",
        "p 0>>out",
        "p 0>&1",
        "p <&1",
        "echo x | p 0>/dev/null",
        "p < f 0>/dev/null",
        "echo x | echo \"$(p)\"",
        "echo x | while read l; do p; done",
        "echo x | { p; }",
        "echo x | (p)",
        "f() { p; }; echo x | f",
        "{ p; } < f",
        "echo x | if true; then p; fi",
    ] {
        assert_eq!(piped(source), [false], "{source}");
    }
}

#[test]
fn each_start_carries_its_own_mark() {
    assert_eq!(piped("echo x | p; p; p < f"), [true, false, true]);
    assert_eq!(piped("f() { p; p < f; }; echo x | f"), [false, true]);
}

// ---------------------------------------------------------------------------
// The machine reads the input only for a program that reads
// ---------------------------------------------------------------------------

#[test]
fn a_program_that_does_not_read_leaves_the_input_to_the_next_reader() {
    let outcome = run("printf 'a\\nb\\nc\\n' | while read l; do p; echo \"$l\"; done");
    assert_eq!(
        String::from_utf8_lossy(&outcome.stdout),
        "p\na\np\nb\np\nc\n"
    );
    let outcome = run("printf 'a\\nb\\n' | { p; cat; }");
    assert_eq!(String::from_utf8_lossy(&outcome.stdout), "p\na\nb\n");
}

#[test]
fn a_program_that_does_not_read_is_fed_no_bytes() {
    let outcome = run("printf 'a\\nb\\n' | p");
    let feeds: Vec<&String> = outcome
        .requests
        .iter()
        .filter(|r| r.contains("Feed"))
        .collect();
    assert!(!feeds.is_empty());
    for feed in feeds {
        assert!(feed.contains("data: []"), "{feed}");
        assert!(feed.contains("eof: true"), "{feed}");
    }
}

#[test]
fn a_program_that_reads_is_fed_the_whole_input() {
    let outcome = run("x=$(printf %070000d 0); echo $x | count; printf 'a\\nb\\n' | count");
    assert_eq!(String::from_utf8_lossy(&outcome.stdout), "70001\n4\n");
}
