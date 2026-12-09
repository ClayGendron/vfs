//! The rest of the program table at its edges, over the reference host: `rg`,
//! whose expected text is ripgrep's documented output grammar when its output
//! is not a terminal (ripgrep is not in the recorder's image); the programs
//! that read the host's clock or its values (`date`, `sleep`, `timeout`,
//! `whoami`, `hostname`, `uname`), which the corpus forbids; and the forms of
//! `xargs`, `env`, `stat`, `file` and `tree` the corpus does not reach.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::{FIXED_TIME, MemoryHost, Outcome};

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/a.txt", b"alpha\nbeta\nAlpha beta\n");
    host.add_file("/work/src/main.py", b"import os\n# TODO fix\nprint(1)\n");
    host.add_file("/work/src/lib.rs", b"fn main() {}\n// TODO later\n");
    host.add_file("/work/src/deep/x.py", b"x = 1\ntodo = 2\n");
    host.add_file("/work/.hidden/h.txt", b"TODO hidden\n");
    host.add_file("/work/bin.dat", b"TODO\0\x01");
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
// rg
// ---------------------------------------------------------------------------

#[test]
fn rg_searches_the_tree_below_the_working_directory_without_a_heading() {
    assert_eq!(
        stdout("rg TODO"),
        "src/lib.rs:// TODO later\nsrc/main.py:# TODO fix\n"
    );
    assert_eq!(
        stdout("rg -n TODO"),
        "src/lib.rs:2:// TODO later\nsrc/main.py:2:# TODO fix\n"
    );
    assert_eq!(
        stdout("rg -n TODO ."),
        "./src/lib.rs:2:// TODO later\n./src/main.py:2:# TODO fix\n"
    );
    assert_eq!(stdout("rg -n TODO src/main.py"), "2:# TODO fix\n");
    assert_eq!(
        stdout("rg -N TODO src"),
        "src/lib.rs:// TODO later\nsrc/main.py:# TODO fix\n"
    );
}

#[test]
fn rg_prints_a_heading_when_asked() {
    assert_eq!(
        stdout("rg --heading -n TODO"),
        "src/lib.rs\n2:// TODO later\n\nsrc/main.py\n2:# TODO fix\n"
    );
    assert_eq!(stdout("rg --no-heading TODO src/lib.rs"), "// TODO later\n");
}

#[test]
fn rg_case_and_pattern_forms() {
    assert_eq!(stdout("rg -i todo src/deep"), "src/deep/x.py:todo = 2\n");
    assert_eq!(stdout("rg -S alpha a.txt"), "alpha\nAlpha beta\n");
    assert_eq!(stdout("rg -S Alpha a.txt"), "Alpha beta\n");
    assert_eq!(stdout("rg -w beta a.txt"), "beta\nAlpha beta\n");
    assert_eq!(out("rg -F 'a.' a.txt").2, 1);
    assert_eq!(stdout("rg -e alpha -e beta -c a.txt"), "3\n");
    assert_eq!(stdout("rg -v beta a.txt"), "alpha\n");
    assert_eq!(stdout(r"rg -o '\d' src/main.py"), "1\n");
    assert_eq!(stdout("rg -m 1 -n a a.txt"), "1:alpha\n");
}

#[test]
fn rg_lists_and_counts_by_file() {
    assert_eq!(stdout("rg -l TODO"), "src/lib.rs\nsrc/main.py\n");
    assert_eq!(stdout("rg -c TODO"), "src/lib.rs:1\nsrc/main.py:1\n");
    assert_eq!(
        stdout("rg --files src"),
        "src/deep/x.py\nsrc/lib.rs\nsrc/main.py\n"
    );
    assert_eq!(
        stdout("rg --files"),
        "a.txt\nbin.dat\nsrc/deep/x.py\nsrc/lib.rs\nsrc/main.py\n"
    );
}

#[test]
fn rg_filters_by_glob_and_type_and_skips_hidden_files() {
    assert_eq!(stdout("rg -l -g '*.py' TODO"), "src/main.py\n");
    assert_eq!(stdout("rg -l --glob '!*.py' TODO"), "src/lib.rs\n");
    assert_eq!(
        stdout("rg -l -t py -i todo"),
        "src/deep/x.py\nsrc/main.py\n"
    );
    assert_eq!(stdout("rg -l -t rust TODO"), "src/lib.rs\n");
    assert_eq!(stdout("rg -l -T py TODO"), "src/lib.rs\n");
    assert_eq!(
        stdout("rg -l -g '*.{rs,py}' TODO"),
        "src/lib.rs\nsrc/main.py\n"
    );
    assert_eq!(
        stdout("rg -l --hidden TODO"),
        ".hidden/h.txt\nsrc/lib.rs\nsrc/main.py\n"
    );
    assert_eq!(
        stdout("rg -l --max-depth 1 -i todo src"),
        "src/lib.rs\nsrc/main.py\n"
    );
}

#[test]
fn rg_context_lines_use_a_dash_and_groups_a_separator() {
    assert_eq!(
        stdout("rg -n -A 1 TODO src/main.py"),
        "2:# TODO fix\n3-print(1)\n"
    );
    assert_eq!(
        stdout("rg -n -B 1 TODO src"),
        "src/lib.rs-1-fn main() {}\nsrc/lib.rs:2:// TODO later\n--\nsrc/main.py-1-import os\nsrc/main.py:2:# TODO fix\n"
    );
    assert_eq!(
        stdout("rg -C 5 -n beta a.txt"),
        "1-alpha\n2:beta\n3:Alpha beta\n"
    );
}

#[test]
fn rg_searches_its_input_when_it_is_piped() {
    assert_eq!(stdout("printf 'one\\ntwo\\n' | rg -n tw"), "2:two\n");
    assert_eq!(stdout("rg tw <<< two"), "two\n");
}

#[test]
fn rg_reports_errors_and_misuse_with_status_two() {
    let (stdout, stderr, status) = out("rg TODO nope");
    assert_eq!((stdout.as_str(), status), ("", 2));
    assert_eq!(stderr, "rg: nope: No such file or directory (os error 2)\n");
    let (_, stderr, status) = out("rg");
    assert_eq!(status, 2);
    assert_eq!(
        stderr,
        "rg: ripgrep requires at least one pattern to execute a search\n"
    );
    let (_, stderr, status) = out("rg --bogus x");
    assert_eq!(
        (stderr.as_str(), status),
        ("rg: unrecognized flag --bogus\n", 2)
    );
    let (_, stderr, status) = out("rg -P x");
    assert_eq!(
        (stderr.as_str(), status),
        ("rg: flag -P is not supported\n", 2)
    );
    let (stdout, _, status) = out("rg -q TODO");
    assert_eq!((stdout.as_str(), status), ("", 0));
}

#[test]
fn rg_names_a_binary_file_it_was_given() {
    assert_eq!(
        stdout("rg TODO bin.dat"),
        "binary file matches (found \"\\0\" byte around offset 4)\n"
    );
}

// ---------------------------------------------------------------------------
// The host's clock and values
// ---------------------------------------------------------------------------

#[test]
fn date_prints_the_host_clock_in_gnu_forms() {
    // 1_700_000_000 is Tue Nov 14 22:13:20 UTC 2023.
    assert_eq!(FIXED_TIME, 1_700_000_000);
    assert_eq!(stdout("date"), "Tue Nov 14 22:13:20 UTC 2023\n");
    assert_eq!(stdout("date -u"), "Tue Nov 14 22:13:20 UTC 2023\n");
    assert_eq!(stdout("date +%s"), "1700000000\n");
    assert_eq!(stdout("date '+%Y-%m-%d %H:%M:%S'"), "2023-11-14 22:13:20\n");
    assert_eq!(stdout("date +%F_%T"), "2023-11-14_22:13:20\n");
    assert_eq!(
        stdout("date '+%a %b %e %j %Z %%'"),
        "Tue Nov 14 318 UTC %\n"
    );
    assert_eq!(stdout("date -I"), "2023-11-14\n");
    assert_eq!(stdout("date -Iseconds"), "2023-11-14T22:13:20+00:00\n");
    assert_eq!(stdout("date -u +%Y%m%d"), "20231114\n");
    assert_eq!(stdout("date -d @0 +%F"), "1970-01-01\n");
    assert_eq!(stdout("date -d '2024-02-29 12:00:00' +%s"), "1709208000\n");
    assert_eq!(stdout("date -d 2024-02-29 +%A"), "Thursday\n");
    assert_eq!(stdout("date -d yesterday +%F"), "2023-11-13\n");
    assert_eq!(stdout("date -d '2 days ago' +%F"), "2023-11-12\n");
    assert_eq!(stdout("date -d tomorrow +%F"), "2023-11-15\n");
}

#[test]
fn date_refuses_what_it_cannot_read() {
    let (_, stderr, status) = out("date -d 'next blue moon'");
    assert_eq!(status, 1);
    assert_eq!(stderr, "date: invalid date ‘next blue moon’\n");
    let (_, stderr, status) = out("date -r a.txt");
    assert_eq!(status, 1);
    assert_eq!(stderr, "date: option '-r' is not supported\n");
    let (_, stderr, status) = out("date +%s extra");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "date: extra operand ‘extra’\nTry 'date --help' for more information.\n"
    );
}

#[test]
fn sleep_asks_its_host_to_wait_and_never_waits_itself() {
    let mut host = host();
    let outcome = run_on(&mut host, "sleep 2; sleep 0.5s; sleep 1m; date +%s");
    assert_eq!(outcome.status, 0);
    let waits: Vec<&String> = outcome
        .requests
        .iter()
        .filter(|r| r.contains("Wait"))
        .collect();
    assert_eq!(waits.len(), 3, "{:?}", outcome.requests);
    assert_eq!(
        String::from_utf8(outcome.stdout).unwrap(),
        format!("{}\n", FIXED_TIME + 62)
    );
    assert_eq!(host.waited_millis(), 62_500);
}

#[test]
fn sleep_refuses_a_bad_interval_and_a_missing_operand() {
    let (_, stderr, status) = out("sleep x");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "sleep: invalid time interval ‘x’\nTry 'sleep --help' for more information.\n"
    );
    let (_, stderr, status) = out("sleep");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "sleep: missing operand\nTry 'sleep --help' for more information.\n"
    );
    assert_eq!(out("sleep 0").2, 0);
}

#[test]
fn timeout_bounds_what_its_command_waits() {
    let mut host = host();
    let outcome = run_on(&mut host, "timeout 1 sleep 5; echo $?");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "124\n");
    assert_eq!(host.waited_millis(), 1_000);
    let mut host = self::host();
    let outcome = run_on(&mut host, "timeout 5 sleep 1; echo $?");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "0\n");
    assert_eq!(host.waited_millis(), 1_000);
    assert_eq!(stdout("timeout 5 echo hi"), "hi\n");
    assert_eq!(stdout("timeout 5 cat a.txt | head -n 1"), "alpha\n");
    assert_eq!(out("timeout 5 false").2, 1);
    let mut host = self::host();
    let outcome = run_on(&mut host, "timeout 2 bash_nothing; echo $?");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "127\n");
    let mut host = self::host();
    let outcome = run_on(
        &mut host,
        "timeout 3 xargs -n 1 sleep <<< '1 1 1 1'; echo $?",
    );
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "124\n");
    assert_eq!(host.waited_millis(), 3_000);
}

#[test]
fn timeout_refuses_its_own_misuse_with_125() {
    let (_, stderr, status) = out("timeout x true");
    assert_eq!(status, 125);
    assert_eq!(
        stderr,
        "timeout: invalid time interval ‘x’\nTry 'timeout --help' for more information.\n"
    );
    let (_, _, status) = out("timeout 5");
    assert_eq!(status, 125);
    assert_eq!(out("timeout -s KILL 1 true").2, 0);
    assert_eq!(out("timeout -k 1 1 true").2, 0);
    assert_eq!(out("timeout --preserve-status 1 true").2, 0);
}

#[test]
fn whoami_prints_the_principal_its_host_names() {
    assert_eq!(stdout("whoami"), "agent\n");
    let mut host = host();
    host.user = None;
    let outcome = run_on(&mut host, "whoami");
    assert_eq!(outcome.status, 1);
    assert_eq!(
        String::from_utf8(outcome.stderr).unwrap(),
        "whoami: cannot find name for user ID 1000\n"
    );
}

#[test]
fn hostname_and_uname_print_the_names_the_host_gives() {
    assert_eq!(stdout("hostname"), "reference\n");
    assert_eq!(stdout("uname"), "reference\n");
    assert_eq!(stdout("uname -s"), "reference\n");
    assert_eq!(stdout("uname -n"), "reference\n");
    assert_eq!(stdout("uname -m"), "wasm32\n");
    assert_eq!(
        stdout("uname -a"),
        "reference reference 0.1.0 shell wasm32 reference\n"
    );
    assert_eq!(stdout("uname -sm"), "reference wasm32\n");
    let outcome = run_on(&mut host(), "uname -m");
    assert!(!outcome.requests.iter().any(|r| r.contains("Value")));
}

// ---------------------------------------------------------------------------
// xargs and env with a command
// ---------------------------------------------------------------------------

#[test]
fn xargs_runs_each_batch_as_a_command_word() {
    assert_eq!(stdout("printf 'a b\\nc\\n' | xargs echo"), "a b c\n");
    assert_eq!(stdout("printf 'a b\\nc\\n' | xargs"), "a b c\n");
    assert_eq!(stdout("printf 'a b c' | xargs -n 2 echo"), "a b\nc\n");
    assert_eq!(
        stdout("printf 'a.txt\\nsrc/lib.rs\\n' | xargs grep -l TODO"),
        "src/lib.rs\n"
    );
    assert_eq!(
        stdout("printf 'x y\\nz\\n' | xargs -I {} echo [{}]"),
        "[x y]\n[z]\n"
    );
    assert_eq!(
        stdout("printf 'a b\\0c\\0' | xargs -0 -n 1 echo"),
        "a b\nc\n"
    );
    assert_eq!(stdout("printf 'a,b' | xargs -d , -n 1 echo"), "a\nb\n");
    assert_eq!(stdout("printf '' | xargs echo none"), "none\n");
    assert_eq!(stdout("printf '' | xargs -r echo none"), "");
    assert_eq!(stdout("echo \"'a b' c\" | xargs -n 1"), "a b\nc\n");
    assert_eq!(stdout("echo a b | xargs -P 4 -n 1 echo"), "a\nb\n");
}

#[test]
fn xargs_reports_a_failed_child_and_a_missing_command() {
    let (stdout, stderr, status) = out("echo a | xargs -t echo");
    assert_eq!(
        (stdout.as_str(), stderr.as_str(), status),
        ("a\n", "echo a\n", 0)
    );
    assert_eq!(out("echo a b | xargs -n 1 false").2, 123);
    let (_, stderr, status) = out("echo a | xargs nosuch");
    assert_eq!(status, 127);
    assert_eq!(
        stderr,
        "xargs: failed to run command ‘nosuch’: No such file or directory\n"
    );
    assert_eq!(out("f() { :; }; echo a | xargs f").2, 127);
}

#[test]
fn env_runs_a_command_with_its_assignments() {
    assert_eq!(stdout("env X=1 printenv X"), "1\n");
    assert_eq!(
        stdout("X=0; env X=2 Y=3 printenv X Y; echo $X"),
        "2\n3\n0\n"
    );
    assert_eq!(stdout("env echo hi"), "hi\n");
    assert_eq!(stdout("env -- echo hi"), "hi\n");
    let (_, stderr, status) = out("env nosuch");
    assert_eq!(status, 127);
    assert_eq!(stderr, "env: ‘nosuch’: No such file or directory\n");
}

// ---------------------------------------------------------------------------
// stat, file and tree
// ---------------------------------------------------------------------------

#[test]
fn stat_prints_formats_from_the_hosts_stat() {
    assert_eq!(
        stdout("stat -c '%n %s %F' a.txt src"),
        "a.txt 22 regular file\nsrc 4096 directory\n"
    );
    assert_eq!(stdout("stat --format=%s a.txt"), "22\n");
    let (_, stderr, status) = out("stat nope");
    assert_eq!(status, 1);
    assert_eq!(
        stderr,
        "stat: cannot statx 'nope': No such file or directory\n"
    );
    let text = stdout("stat a.txt");
    assert!(text.starts_with("  File: a.txt\n  Size: 22 "), "{text}");
}

#[test]
fn file_names_what_the_first_bytes_are() {
    assert_eq!(
        stdout("file a.txt src bin.dat"),
        "a.txt:   ASCII text\nsrc:     directory\nbin.dat: data\n"
    );
    assert_eq!(stdout("file -b a.txt"), "ASCII text\n");
    let mut host = host();
    host.add_file("/work/e", b"");
    let outcome = run_on(&mut host, "file e");
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "e: empty\n");
}

#[test]
fn tree_draws_the_directory() {
    assert_eq!(
        stdout("tree src"),
        "src\n├── deep\n│   └── x.py\n├── lib.rs\n└── main.py\n\n1 directory, 3 files\n"
    );
    assert_eq!(
        stdout("tree -L 1 src"),
        "src\n├── deep\n├── lib.rs\n└── main.py\n\n1 directory, 2 files\n"
    );
    assert_eq!(stdout("tree -d src"), "src\n└── deep\n\n1 directory\n");
    assert_eq!(stdout("tree --noreport src/deep"), "src/deep\n└── x.py\n");
}

#[test]
fn an_xargs_child_starts_with_its_own_empty_input() {
    fn shout(args: &[String], input: &[u8]) -> (Vec<u8>, Vec<u8>, i32) {
        (
            format!("{} {}\n", args.join(","), input.len()).into_bytes(),
            Vec::new(),
            0,
        )
    }
    let mut host = host();
    host.add_program("shout", shout);
    let mut config = host.config();
    config.cwd = "/work".to_owned();
    config
        .programs
        .push(("shout".to_owned(), shell::machine::ProgramKind::Host));
    let outcome = host.run("printf 'a b' | xargs shout", config);
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "a,b 0\n");
    let start = outcome
        .requests
        .iter()
        .find(|r| r.contains("Start"))
        .unwrap();
    assert!(start.contains("piped: false"), "{start}");
}
