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
    assert_eq!(stdout(r"basename -z a/b | tr '\0' Z"), "bZ");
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
    for line in ["seq 1.5", "seq 1e2", "seq 0x10", "seq 99999999999999999999"] {
        let (stdout, stderr, status) = out(line);
        assert_eq!((stdout.as_str(), status), ("", 1), "{line}");
        assert_eq!(
            stderr, "seq: only a decimal integer that fits 64 bits is supported\n",
            "{line}"
        );
    }
}

#[test]
fn seq_reads_leading_blanks_as_gnu_does() {
    assert_eq!(stdout("seq ' 3'"), "1\n2\n3\n");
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
fn which_names_no_file_for_a_builtin() {
    assert_eq!(out("which ls sed"), (String::new(), String::new(), 1));
    assert_eq!(out("which nosuch ls"), (String::new(), String::new(), 1));
    assert_eq!(out("which"), (String::new(), String::new(), 0));
}

// ---------------------------------------------------------------------------
// ls -l
// ---------------------------------------------------------------------------

#[test]
fn ls_long_prints_the_mode_and_the_kind_the_rows_carry() {
    assert_eq!(
        stdout("ls -l"),
        "-rw-rw-rw- file      a.txt\ndrwxrwxrwx directory docs\n"
    );
    assert_eq!(
        stdout("ls -la"),
        concat!(
            "drwxrwxrwx directory .\n",
            "drwxrwxrwx directory ..\n",
            "-rw-rw-rw- file      .hidden\n",
            "-rw-rw-rw- file      a.txt\n",
            "drwxrwxrwx directory docs\n",
        )
    );
    assert_eq!(stdout("ls -l a.txt"), "-rw-rw-rw- file      a.txt\n");
    assert_eq!(stdout("ls -ld docs"), "drwxrwxrwx directory docs\n");
    assert_eq!(stdout("ls -al docs"), stdout("ls -l -a docs"));
}

#[test]
fn ls_long_asks_what_plain_ls_asks_and_one_stat_of_the_parent_under_all() {
    let plain = run("ls -a").requests;
    let long = run("ls -la").requests;
    assert_eq!(long.len(), plain.len() + 1, "{long:?}");
    assert!(long[0].contains("Stat"));
    assert!(long[1].contains("Stat"), "the parent, for the mode of ..");
    assert!(long[2].contains("List"));
    assert_eq!(run("ls -l").requests.len(), run("ls").requests.len());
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

// ---------------------------------------------------------------------------
// The forms the review found unpinned
// ---------------------------------------------------------------------------

#[test]
fn double_dash_ends_options_and_a_cluster_is_read_whole() {
    assert_eq!(stdout("basename -s .c -- -x.c"), "-x\n");
    assert_eq!(stdout(r"basename -az a b | tr '\0' Z"), "aZbZ");
    assert_eq!(stdout("seq -ws, 8 10"), "08,09,10\n");
    assert_eq!(stdout(r"dirname -z a/b | tr '\0' Z"), "aZ");
    assert_eq!(stdout("printenv -- HOME"), "/home/agent\n");
}

#[test]
fn printenv_and_which_answer_an_option_with_status_two() {
    let (_, stderr, status) = out("printenv -x");
    assert_eq!(status, 2);
    assert_eq!(
        stderr,
        "printenv: invalid option -- 'x'\nTry 'printenv --help' for more information.\n"
    );
    let (_, stderr, status) = out("which -a ls");
    assert_eq!(status, 2);
    assert_eq!(stderr, "which: option '-a' is not supported\n");
}

#[test]
fn long_options_take_a_unique_prefix_and_refuse_misuse() {
    assert_eq!(stdout("basename --mult a b"), "a\nb\n");
    assert_eq!(
        stdout("printf 'a\\n' | nl --number-w=3 --number-s=:"),
        "  1:a\n"
    );
    let (_, stderr, status) = out("nl --number=3 /dev/null");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "nl: option '--number=3' is ambiguous; possibilities: '--number-separator' \
         '--number-width' '--number-format'\nTry 'nl --help' for more information.\n"
    );
    let (_, stderr, status) = out("basename --zero=x a");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "basename: option '--zero' doesn't allow an argument\n\
         Try 'basename --help' for more information.\n"
    );
    let (_, stderr, status) = out("seq --mult 3");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "seq: unrecognized option '--mult'\nTry 'seq --help' for more information.\n"
    );
    let (_, stderr, status) = out("nl -w");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "nl: option requires an argument -- 'w'\nTry 'nl --help' for more information.\n"
    );
}

#[test]
fn nl_sections_take_their_own_styles_and_p_keeps_counting() {
    let sections = r"printf '\\:\\:\\:\nh\n\\:\\:\nb\n\\:\nf\n'";
    assert_eq!(
        stdout(&format!("{sections} | nl -hn -fa")),
        "\n       h\n\n     1\tb\n\n     1\tf\n"
    );
    assert_eq!(
        stdout(&format!("{sections} | nl -ha -fn")),
        "\n     1\th\n\n     1\tb\n\n       f\n"
    );
    assert_eq!(
        stdout(r"printf 'a\nb\n\\:\\:\nc\n' | nl -p"),
        "     1\ta\n     2\tb\n\n     3\tc\n"
    );
}

#[test]
fn nl_ends_each_files_last_line() {
    let mut host = host();
    host.add_file("/work/nonl", b"a\nb");
    host.add_file("/work/two", b"c\n");
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    let outcome = host.run("nl nonl two", config);
    assert_eq!(
        String::from_utf8(outcome.stdout).unwrap(),
        "     1\ta\n     2\tb\n     3\tc\n"
    );
}

#[test]
fn nl_stops_at_a_line_number_overflow() {
    let (stdout, stderr, status) = out(r"printf 'a\nb\n' | nl -v 9223372036854775807");
    assert_eq!(status, 1);
    assert_eq!(stdout, "9223372036854775807\ta\n");
    assert_eq!(stderr, "nl: line number overflow\n");
}

#[test]
fn nl_pads_any_width_through_the_budgeted_output() {
    for format in ["rn", "ln", "rz"] {
        let line = format!(r"printf 'a\n' | nl -n {format} -w 65536 | wc -c");
        assert_eq!(stdout(&line), "65539\n", "{line}");
    }
    let (_, stderr, status) = out(r"printf 'a\n' | nl -w 18446744073709551615");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "nl: invalid line number field width: \u{2018}18446744073709551615\u{2019}: \
         Value too large for defined data type\n"
    );
    assert_eq!(stdout("printf '' | nl -w 100000000"), "");
    let outcome = run(r"printf 'a\n' | nl -w 2147483647");
    assert_eq!(outcome.status, shell::machine::BUDGET_STATUS);
    assert!(outcome.stdout.len() as u64 <= shell::machine::OUTPUT_BYTES);
}

#[test]
fn seq_refuses_not_a_number_and_names_infinity_as_unserved() {
    for (line, word) in [("seq nan", "nan"), ("seq 1 NaN", "NaN")] {
        let (stdout, stderr, status) = out(line);
        assert_eq!((stdout.as_str(), status), ("", 1), "{line}");
        assert_eq!(
            stderr,
            format!(
                "seq: invalid \u{2018}not-a-number\u{2019} argument: \u{2018}{word}\u{2019}\n\
                 Try 'seq --help' for more information.\n"
            ),
            "{line}"
        );
    }
    for line in ["seq inf", "seq 1 INF", "seq 1 Infinity"] {
        let (_, stderr, status) = out(line);
        assert_eq!(status, 1, "{line}");
        assert_eq!(
            stderr, "seq: only a decimal integer that fits 64 bits is supported\n",
            "{line}"
        );
    }
}
