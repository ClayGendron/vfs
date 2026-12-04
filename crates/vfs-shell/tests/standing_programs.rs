//! The standing table's pure programs and `ls -l`, at their edges: what each
//! prints for a form the recorded corpus does not reach, what an unserved
//! form answers, and how many requests `ls -l` asks.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::{MemoryHost, Outcome};

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_dir("/work/docs");
    host.add_file("/work/a.txt", b"alpha\n");
    host.add_file("/work/.hidden", b"");
    host.add_file("/work/docs/b.md", b"beta\n");
    host
}

fn run(source: &str) -> Outcome {
    let mut host = host();
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.env = vec![
        ("HOME".to_owned(), "/home/agent".to_owned()),
        ("TZ".to_owned(), "UTC".to_owned()),
    ];
    host.run(source, config)
}

fn out(source: &str) -> (String, String, i32) {
    let outcome = run(source);
    (
        String::from_utf8(outcome.stdout).unwrap(),
        String::from_utf8(outcome.stderr).unwrap(),
        outcome.status,
    )
}

fn stdout(source: &str) -> String {
    let (stdout, stderr, status) = out(source);
    assert_eq!((stderr.as_str(), status), ("", 0), "{source}");
    stdout
}

// ---------------------------------------------------------------------------
// basename and dirname
// ---------------------------------------------------------------------------

#[test]
fn basename_strips_trailing_slashes_and_a_suffix() {
    assert_eq!(stdout("basename /a/b/c.txt"), "c.txt\n");
    assert_eq!(stdout("basename /a/b/c.txt .txt"), "c\n");
    assert_eq!(stdout("basename a/b///"), "b\n");
    assert_eq!(stdout("basename /"), "/\n");
    assert_eq!(stdout("basename ///"), "/\n");
    assert_eq!(stdout("basename ''"), "\n");
    assert_eq!(stdout("basename .txt .txt"), ".txt\n");
    assert_eq!(stdout("basename dir/x.c/ .c"), "x\n");
}

#[test]
fn basename_takes_many_names_with_a_or_s() {
    assert_eq!(stdout("basename -a /x/one /y/two"), "one\ntwo\n");
    assert_eq!(stdout("basename -s .md a.md b/c.md"), "a\nc\n");
    assert_eq!(stdout("basename --suffix=.md a.md"), "a\n");
    assert_eq!(stdout("basename -z a/b | wc -c"), "2\n");
}

#[test]
fn basename_refuses_a_missing_or_extra_operand() {
    let (_, stderr, status) = out("basename");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "basename: missing operand\nTry 'basename --help' for more information.\n"
    );
    let (_, stderr, status) = out("basename a b c");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "basename: extra operand ‘c’\nTry 'basename --help' for more information.\n"
    );
}

#[test]
fn dirname_of_a_bare_name_and_of_the_root() {
    assert_eq!(stdout("dirname a"), ".\n");
    assert_eq!(stdout("dirname /"), "/\n");
    assert_eq!(stdout("dirname //"), "/\n");
    assert_eq!(stdout("dirname /a"), "/\n");
    assert_eq!(stdout("dirname /a/b/c"), "/a/b\n");
    assert_eq!(stdout("dirname a/b//"), "a\n");
    assert_eq!(stdout("dirname a//b"), "a\n");
    assert_eq!(stdout("dirname ''"), ".\n");
    assert_eq!(stdout("dirname x/y p"), "x\n.\n");
}

#[test]
fn an_unserved_or_unknown_option_is_answered_as_the_convention_says() {
    let (_, stderr, status) = out("dirname -q a");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "dirname: invalid option -- 'q'\nTry 'dirname --help' for more information.\n"
    );
    let (_, stderr, status) = out("nl -l 2");
    assert_eq!(status, 1);
    assert_eq!(stderr, "nl: option '-l' is not supported\n");
}

// ---------------------------------------------------------------------------
// seq
// ---------------------------------------------------------------------------

#[test]
fn seq_with_one_two_and_three_operands() {
    assert_eq!(stdout("seq 3"), "1\n2\n3\n");
    assert_eq!(stdout("seq 2 4"), "2\n3\n4\n");
    assert_eq!(stdout("seq 1 3 10"), "1\n4\n7\n10\n");
    assert_eq!(stdout("seq 5 -2 0"), "5\n3\n1\n");
    assert_eq!(stdout("seq -1 1"), "-1\n0\n1\n");
    assert_eq!(stdout("seq 0"), "");
    assert_eq!(stdout("seq 3 1"), "");
    assert_eq!(stdout("seq 1 -1 3"), "");
}

#[test]
fn seq_separates_and_pads() {
    assert_eq!(stdout("seq -s , 3"), "1,2,3\n");
    assert_eq!(stdout("seq -s '' 3"), "123\n");
    assert_eq!(stdout("seq -w 8 10"), "08\n09\n10\n");
    assert_eq!(stdout("seq -w -2 1"), "-2\n-1\n00\n01\n");
}

#[test]
fn seq_refuses_a_zero_step_and_a_bad_number() {
    let (stdout, stderr, status) = out("seq 1 0 3");
    assert_eq!((stdout.as_str(), status), ("", 1));
    assert_eq!(
        stderr,
        "seq: invalid Zero increment value: ‘0’\nTry 'seq --help' for more information.\n"
    );
    let (_, stderr, status) = out("seq x");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "seq: invalid floating point argument: ‘x’\nTry 'seq --help' for more information.\n"
    );
    let (_, stderr, status) = out("seq 1.5");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "seq: a number that is not an integer is not supported\n"
    );
}

#[test]
fn seq_stops_where_its_reader_stops_and_at_the_output_budget() {
    assert_eq!(stdout("seq 1000000000000 | head -2"), "1\n2\n");
    let mut host = host();
    let mut config = host.config();
    config.limits.output_bytes = 1000;
    let outcome = host.run("seq 1000000000000", config);
    assert_eq!(outcome.status, shell::machine::BUDGET_STATUS);
    assert!(outcome.stdout.len() <= 1000);
}

// ---------------------------------------------------------------------------
// nl
// ---------------------------------------------------------------------------

#[test]
fn nl_numbers_lines_that_are_not_empty() {
    assert_eq!(
        stdout("printf 'a\\n\\nb\\n' | nl"),
        "     1\ta\n       \n     2\tb\n"
    );
    assert_eq!(stdout("printf '' | nl"), "");
    assert_eq!(stdout("printf '\\n\\n' | nl"), "       \n       \n");
    assert_eq!(stdout("printf 'tail' | nl"), "     1\ttail\n");
}

#[test]
fn nl_forms() {
    assert_eq!(
        stdout("printf 'a\\n\\nb\\n' | nl -ba"),
        "     1\ta\n     2\t\n     3\tb\n"
    );
    assert_eq!(stdout("printf 'a\\n' | nl -b n"), "       a\n");
    assert_eq!(
        stdout("printf 'a\\nb\\n' | nl -w 2 -s ': ' -v 9 -i 3"),
        " 9: a\n12: b\n"
    );
    assert_eq!(stdout("printf 'a\\n' | nl -n ln"), "1     \ta\n");
    assert_eq!(stdout("printf 'a\\n' | nl -n rz"), "000001\ta\n");
    assert_eq!(
        stdout("nl a.txt docs/b.md"),
        "     1\talpha\n     2\tbeta\n"
    );
}

#[test]
fn nl_refuses_a_missing_file_and_numbers_the_rest() {
    let (stdout, stderr, status) = out("nl nope a.txt");
    assert_eq!(status, 1);
    assert_eq!(stdout, "     1\talpha\n");
    assert_eq!(stderr, "nl: nope: No such file or directory\n");
}

// ---------------------------------------------------------------------------
// printenv and which
// ---------------------------------------------------------------------------

#[test]
fn printenv_prints_exported_variables_only() {
    assert_eq!(stdout("printenv HOME"), "/home/agent\n");
    assert_eq!(stdout("x=1; printenv x; echo $?"), "1\n");
    assert_eq!(stdout("export x=1; printenv x"), "1\n");
    assert_eq!(stdout("printenv"), "HOME=/home/agent\nPWD=/work\nTZ=UTC\n");
    assert_eq!(stdout("env"), "HOME=/home/agent\nPWD=/work\nTZ=UTC\n");
    let (_, stderr, status) = out("env X=1 true");
    assert_eq!(status, 125);
    assert_eq!(
        stderr,
        "env: an argument is not supported; env prints the exported variables\n"
    );
}

#[test]
fn which_names_the_programs_of_the_table() {
    assert_eq!(stdout("which ls sed"), "/usr/bin/ls\n/usr/bin/sed\n");
    let (stdout, _, status) = out("which nosuch ls");
    assert_eq!((stdout.as_str(), status), ("/usr/bin/ls\n", 1));
}

// ---------------------------------------------------------------------------
// ls -l
// ---------------------------------------------------------------------------

#[test]
fn ls_long_prints_the_kind_the_rows_carry() {
    assert_eq!(stdout("ls -l"), "file      a.txt\ndirectory docs\n");
    assert_eq!(
        stdout("ls -la"),
        "directory .\ndirectory ..\nfile      .hidden\nfile      a.txt\ndirectory docs\n"
    );
    assert_eq!(stdout("ls -l a.txt"), "file      a.txt\n");
    assert_eq!(stdout("ls -ld docs"), "directory docs\n");
    assert_eq!(stdout("ls -al docs"), stdout("ls -l -a docs"));
}

#[test]
fn ls_long_asks_what_plain_ls_asks_and_nothing_per_row() {
    let plain = run("ls -a").requests;
    let long = run("ls -la").requests;
    assert_eq!(long, plain);
    assert_eq!(long.len(), 2, "{long:?}");
    assert!(long[0].contains("Stat"));
    assert!(long[1].contains("List"));
}

#[test]
fn ls_still_refuses_an_option_it_does_not_know() {
    let (_, stderr, status) = out("ls -t");
    assert_eq!(status, 2);
    assert_eq!(
        stderr,
        "ls: invalid option -- 't'\nTry 'ls --help' for more information.\n"
    );
}
