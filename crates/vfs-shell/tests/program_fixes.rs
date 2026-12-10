//! The library programs at the edges the corpus cannot record: what `find`
//! refuses in words, the modified times a host gives (`find -newer`, `stat
//! %y`, `date -r`), which the corpus forbids, `timeout -v` past its interval,
//! which needs a wait, `tree` on a missing operand, since `tree` is not
//! in the recorder's image, and `rg`, which is not a program here.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::{MemoryHost, Outcome};

/// 2023-11-14 22:13:20.123456 UTC, in microseconds.
const NOVEMBER: i64 = 1_700_000_000_123_456;

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/old.txt", b"old\n");
    host.add_file("/work/new.txt", b"new\n");
    host.add_file("/work/timeless.txt", b"no time\n");
    host.add_dir("/work/sub");
    host.add_file("/work/sub/newer.txt", b"newer\n");
    host.set_modified("/work/old.txt", NOVEMBER);
    host.set_modified("/work/new.txt", NOVEMBER + 60_000_000);
    host.set_modified("/work/sub", NOVEMBER + 1);
    host.set_modified("/work/sub/newer.txt", NOVEMBER + 120_000_000);
    host
}

fn run_on(host: &mut MemoryHost, source: &str) -> Outcome {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config.env = vec![("TZ".to_owned(), "UTC".to_owned())];
    host.run(source, config)
}

fn out(source: &str) -> (String, String, i32) {
    let outcome = run_on(&mut host(), source);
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
// find
// ---------------------------------------------------------------------------

/// GNU's tests, options and actions this find does not serve, each with what follows it.
const UNSERVED: &[&str] = &[
    "-amin 1",
    "-anewer x",
    "-atime 1",
    "-cmin 1",
    "-cnewer x",
    "-context x",
    "-ctime 1",
    "-executable",
    "-fls x",
    "-fprint x",
    "-fprint0 x",
    "-fprintf x y",
    "-fstype x",
    "-gid 0",
    "-group x",
    "-ilname x",
    "-inum 1",
    "-iregex x",
    "-links 1",
    "-lname x",
    "-ls",
    "-mmin 1",
    "-mtime 1",
    "-newermt x",
    "-nogroup",
    "-nouser",
    "-perm 644",
    "-printf %p",
    "-readable",
    "-regex x",
    "-samefile x",
    "-uid 0",
    "-used 1",
    "-user x",
    "-writable",
    "-xtype f",
    "-daystart",
    "-follow",
    "-mount",
    "-xdev",
    "-noleaf",
    "-regextype posix-egrep",
    "-files0-from x",
    "-ignore_readdir_race",
    "-noignore_readdir_race",
    "-warn",
    "-nowarn",
];

#[test]
fn find_refuses_a_gnu_predicate_it_does_not_serve_in_words_before_walking() {
    for form in UNSERVED {
        let name = form.split(' ').next().unwrap();
        let mut host = host();
        let outcome = run_on(&mut host, &format!("find . -type f {form} -print"));
        assert_eq!(
            String::from_utf8(outcome.stderr).unwrap(),
            format!("find: predicate '{name}' is not supported\n"),
            "{form}"
        );
        assert_eq!((outcome.stdout.as_slice(), outcome.status), (&b""[..], 1));
        assert!(
            !outcome.requests.iter().any(|r| r.contains("List")),
            "{form} walked before its refusal: {:?}",
            outcome.requests
        );
    }
}

#[test]
fn find_says_what_to_type_in_place_of_exec_and_delete() {
    let run = "; run a command on each name with: find ... -print0 | xargs -0 COMMAND, \
        or find ... | while IFS= read -r f; do COMMAND \"$f\"; done\n";
    for action in ["-exec", "-execdir", "-ok", "-okdir"] {
        let (stdout, stderr, status) = out(&format!("find . -name '*.txt' {action} cat {{}} ';'"));
        assert_eq!(
            stderr,
            format!("find: predicate '{action}' is not supported{run}")
        );
        assert_eq!((stdout.as_str(), status), ("", 1));
    }
    let (stdout, stderr, status) = out("find . -name '*.txt' -delete");
    assert_eq!(
        stderr,
        "find: predicate '-delete' is not supported; remove what find names with: \
         find ... -type f -print0 | xargs -0 rm --\n"
    );
    assert_eq!((stdout.as_str(), status), ("", 1));
    assert_eq!(stdout_of_host_after("find . -name old.txt -delete"), 4);
}

/// How many files stand under `/work` after `source` runs.
fn stdout_of_host_after(source: &str) -> usize {
    let mut host = host();
    run_on(&mut host, source);
    let outcome = run_on(&mut host, "find . -type f | wc -l");
    String::from_utf8(outcome.stdout)
        .unwrap()
        .trim()
        .parse()
        .unwrap()
}

#[test]
fn find_keeps_gnus_words_for_a_name_gnu_does_not_know() {
    let (_, stderr, status) = out("find . -bogus");
    assert_eq!(
        (stderr.as_str(), status),
        ("find: unknown predicate `-bogus'\n", 1)
    );
}

#[test]
fn find_newer_compares_the_hosts_modified_times() {
    let mut names: Vec<String> = stdout("find . -newer old.txt")
        .lines()
        .map(str::to_owned)
        .collect();
    names.sort();
    assert_eq!(names, ["./new.txt", "./sub", "./sub/newer.txt"]);
    assert_eq!(stdout("find . -type f -newer new.txt"), "./sub/newer.txt\n");
    // A time the host does not keep is newer than nothing, and nothing is newer than it.
    assert_eq!(stdout("find . -newer timeless.txt"), "");
    assert_eq!(stdout("find timeless.txt -newer old.txt"), "");
    let (stdout, stderr, status) = out("find . -newer nosuch");
    assert_eq!(
        (stdout.as_str(), stderr.as_str(), status),
        ("", "find: ‘nosuch’: No such file or directory\n", 1)
    );
}

// ---------------------------------------------------------------------------
// stat and date
// ---------------------------------------------------------------------------

#[test]
fn stat_prints_the_modified_time_the_host_gives() {
    assert_eq!(
        stdout("stat -c '%n|%y|%Y' old.txt sub"),
        "old.txt|2023-11-14 22:13:20.123456000 +0000|1700000000\n\
         sub|2023-11-14 22:13:20.123457000 +0000|1700000000\n"
    );
    // GNU's words for a time it does not know, as its `%w` and `%W` print an unknown birth.
    assert_eq!(stdout("stat -c '%y|%Y' timeless.txt"), "-|0\n");
    let (_, stderr, status) = out("stat -c %x old.txt");
    assert_eq!(status, 1);
    assert!(stderr.contains("%x is not supported"), "{stderr}");
}

#[test]
fn date_prints_a_files_modified_time() {
    assert_eq!(stdout("date -r old.txt"), "Tue Nov 14 22:13:20 UTC 2023\n");
    assert_eq!(stdout("date -r old.txt +%s.%N"), "1700000000.123456000\n");
    assert_eq!(stdout("date -r old.txt +%3N"), "123\n");
    assert_eq!(
        stdout("date --reference=old.txt -u '+%F %T'"),
        "2023-11-14 22:13:20\n"
    );
    let (_, stderr, status) = out("date -r nosuch");
    assert_eq!(
        (stderr.as_str(), status),
        ("date: nosuch: No such file or directory\n", 1)
    );
    let (_, stderr, status) = out("date -r old.txt -d now");
    assert_eq!(
        (stderr.as_str(), status),
        (
            "date: the options to specify dates for printing are mutually exclusive\n\
             Try 'date --help' for more information.\n",
            1
        )
    );
    let (_, stderr, status) = out("date -r timeless.txt");
    assert_eq!(
        (stderr.as_str(), status),
        (
            "date: the host keeps no modified time for timeless.txt\n",
            1
        )
    );
}

// ---------------------------------------------------------------------------
// timeout and tree
// ---------------------------------------------------------------------------

#[test]
fn timeout_verbose_names_the_signal_it_sends() {
    let cases = [
        ("timeout -v 1 sleep 5", "TERM", 124),
        ("timeout --verbose -s 9 1 sleep 5", "KILL", 137),
        ("timeout -v -s kill 1 sleep 5", "KILL", 137),
        ("timeout -v --signal=SIGINT 1 sleep 5", "INT", 124),
        ("timeout -v -sHUP 1 sleep 5", "HUP", 124),
    ];
    for (source, signal, wanted) in cases {
        let (_, stderr, status) = out(source);
        assert_eq!(
            (stderr, status),
            (
                format!("timeout: sending signal {signal} to command ‘sleep’\n"),
                wanted
            ),
            "{source}"
        );
    }
    assert_eq!(
        out("timeout -v 5 sleep 1"),
        (String::new(), String::new(), 0)
    );
}

/// `tree` is not in the recorder's image: its source (`tree.c` returns 2 when `errors` is set,
/// `list.c` counts a missing operand as an error and prints `  [error opening dir]`) is the oracle.
#[test]
fn tree_reports_a_missing_operand_with_status_two() {
    let (stdout, _, status) = out("tree nosuch");
    assert_eq!(
        (stdout.as_str(), status),
        ("nosuch  [error opening dir]\n\n0 directories, 0 files\n", 2)
    );
    let (stdout, _, status) = out("tree sub nosuch");
    assert_eq!(status, 2);
    assert!(stdout.contains("nosuch  [error opening dir]\n"), "{stdout}");
}

// ---------------------------------------------------------------------------
// rg is not a program
// ---------------------------------------------------------------------------

#[test]
fn rg_answers_as_any_name_that_is_not_a_program() {
    for form in [
        "{} needle",
        "{} --help",
        "type {}",
        "command -v {}",
        "which {}",
        "man {}",
        "help {}",
    ] {
        let rg = out(&form.replace("{}", "rg"));
        let absent = out(&form.replace("{}", "zzabsent"));
        let as_absent = (
            rg.0.replace("rg", "zzabsent"),
            rg.1.replace("rg", "zzabsent"),
            rg.2,
        );
        assert_eq!(as_absent, absent, "{form}");
        assert_ne!(rg.2, 0, "{form}");
    }
    assert_eq!(
        out("rg needle"),
        (
            String::new(),
            "bash: line 1: rg: command not found\n".to_owned(),
            127
        )
    );
}

// ---------------------------------------------------------------------------
// An empty operand
// ---------------------------------------------------------------------------

#[test]
fn an_empty_operand_never_names_the_working_directory() {
    let mut host = host();
    host.add_dir("/work/e");
    let mut config = host.config();
    config.cwd = "/work/e".to_owned();
    let outcome = host.run(
        "rmdir ''; echo $?; mkdir -p ''; echo $?; touch ''; echo $?; chmod +x ''; echo $?",
        config,
    );
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "1\n1\n1\n1\n");
    assert!(
        !outcome.requests.iter().any(|r| r.contains("path: \"\"")),
        "{:?}",
        outcome.requests
    );
    let after = run_on(&mut host, "ls -d e");
    assert_eq!(String::from_utf8(after.stdout).unwrap(), "e\n");
}

#[test]
fn timeout_refuses_a_signal_linux_does_not_know_and_reports_kill_as_the_command_died_of_it() {
    for given in ["BOGUS", "99", "sigfoo"] {
        let mut host = host();
        let outcome = run_on(&mut host, &format!("timeout -s {given} 1 sleep 5"));
        assert_eq!(
            (String::from_utf8(outcome.stderr).unwrap(), outcome.status),
            (
                format!(
                    "timeout: ‘{given}’: invalid signal\nTry 'timeout --help' for more information.\n"
                ),
                125
            )
        );
        assert_eq!(host.waited_millis(), 0, "{given} ran its command");
    }
    assert_eq!(out("timeout -s 0 1 true").2, 0);
    assert_eq!(out("timeout -s KILL 1 sleep 5").2, 137);
    assert_eq!(out("timeout -s 9 1 sleep 5").2, 137);
    assert_eq!(out("timeout -s INT 1 sleep 5").2, 124);
    assert_eq!(out("timeout --preserve-status -s INT 1 sleep 5").2, 130);
    assert_eq!(out("timeout --preserve-status 1 sleep 5").2, 143);
}

#[test]
fn rmdir_p_on_an_absolute_operand_tries_the_root_last() {
    let mut host = host();
    host.add_dir("/q/a/b");
    let outcome = run_on(&mut host, "rmdir -p /q/a/b");
    assert_eq!(
        (String::from_utf8(outcome.stderr).unwrap(), outcome.status),
        (
            "rmdir: failed to remove directory '/': Device or resource busy\n".to_owned(),
            1
        )
    );
    let after = run_on(&mut host, "ls -d /q");
    assert_eq!(after.status, 2);
}

#[test]
fn xargs_and_timeout_share_gnu_option_parsing() {
    assert_eq!(
        out("printf 'a b\\n' | xargs --max-a=1 echo"),
        ("a\nb\n".to_owned(), String::new(), 0)
    );
    assert_eq!(
        out("printf 'a\\n' | xargs --no-run echo"),
        ("a\n".to_owned(), String::new(), 0)
    );
    let (_, err, status) = out("printf 'a\\n' | xargs --max echo");
    assert_eq!(status, 1);
    assert!(err.contains("ambiguous"), "expected ambiguous: {err}");
    let (help_out, _, help_status) = out("xargs -r --help");
    assert_eq!(help_status, 0);
    assert!(help_out.starts_with("Usage: xargs "));

    assert_eq!(
        out("timeout --sig=KILL 1 true"),
        (String::new(), String::new(), 0)
    );
    assert_eq!(
        out("timeout -vs KILL 1 true"),
        (String::new(), String::new(), 0)
    );
    let (t_help, _, t_status) = out("timeout -v --help");
    assert_eq!(t_status, 0);
    assert!(t_help.starts_with("Usage: timeout "));
}
