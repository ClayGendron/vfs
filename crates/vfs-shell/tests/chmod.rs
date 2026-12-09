//! `chmod`, `test -x` and `ls -F` over the reference host: every form of the mode language
//! against the bit before and after, each misuse and each unserved option, and the requests
//! each operand asks.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::{MemoryHost, Outcome};

fn host() -> MemoryHost {
    let mut host = MemoryHost::new();
    host.add_dir("/work/d");
    host.add_file("/work/plain", b"echo plain\n");
    host.add_executable("/work/run", b"echo run\n");
    host
}

fn run_on(host: &mut MemoryHost, source: &str) -> Outcome {
    let mut config = host.config();
    config.cwd = "/work".to_owned();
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

/// The requests of `outcome` that name `op`, without their keys.
fn asked(outcome: &Outcome, op: &str) -> Vec<String> {
    outcome
        .requests
        .iter()
        .filter_map(|r| r.split_once(' ').map(|(_, request)| request.to_owned()))
        .filter(|request| request.starts_with(op))
        .collect()
}

const TRY: &str = "Try 'chmod --help' for more information.\n";

// ---------------------------------------------------------------------------
// The mode language against the bit
// ---------------------------------------------------------------------------

#[test]
fn each_form_sets_clears_or_keeps_the_bit_of_a_file_with_and_without_it() {
    // (mode, the bit after on a file without it, the bit after on a file with it)
    let table = [
        ("755", true, true),
        ("644", false, false),
        ("0", false, false),
        ("5", false, false),
        ("4755", true, true),
        ("+x", true, true),
        ("-x", false, false),
        ("u+x", true, true),
        ("a-x", false, false),
        ("go+x", false, true),
        ("u=rw", false, false),
        ("a=rx", true, true),
        ("u=g", false, true),
        ("+X", false, true),
        ("u+x,g-w", true, true),
        ("-rwx", false, false),
    ];
    for (mode, from_plain, from_run) in table {
        let mut host = host();
        let outcome = run_on(&mut host, &format!("chmod -- {mode} plain run"));
        assert_eq!(
            (outcome.status, outcome.stderr.as_slice()),
            (0, b"".as_slice()),
            "{mode}"
        );
        assert_eq!(
            (host.executable("/work/plain"), host.executable("/work/run")),
            (Some(from_plain), Some(from_run)),
            "{mode}"
        );
    }
}

#[test]
fn an_option_style_mode_is_the_mode() {
    let mut host = host();
    let outcome = run_on(&mut host, "chmod -x run && chmod -rwx,u+x plain");
    assert_eq!(
        outcome.status,
        0,
        "{:?}",
        String::from_utf8_lossy(&outcome.stderr)
    );
    assert_eq!(host.executable("/work/run"), Some(false));
    assert_eq!(host.executable("/work/plain"), Some(true));
}

#[test]
fn an_option_that_opens_with_a_digit_is_an_octal_mode_after_its_operator() {
    let mut host = host();
    let outcome = run_on(&mut host, "chmod -0 plain run && chmod -0100 run");
    assert_eq!(
        (outcome.status, outcome.stderr.as_slice()),
        (0, b"".as_slice())
    );
    assert_eq!(host.executable("/work/run"), Some(false));
    assert_eq!(host.executable("/work/plain"), Some(false));
    assert_eq!(run_on(&mut host, "chmod +100 plain").status, 0);
    assert_eq!(host.executable("/work/plain"), Some(true));
}

#[test]
fn a_mode_that_decides_the_bit_is_one_chmod_for_each_operand() {
    let outcome = run_on(&mut host(), "chmod +x plain run");
    assert_eq!(
        asked(&outcome, "Chmod"),
        [
            "Chmod { path: \"/work/plain\", executable: true }",
            "Chmod { path: \"/work/run\", executable: true }",
        ]
    );
    assert!(asked(&outcome, "Stat").is_empty());
}

#[test]
fn a_mode_that_keeps_the_bit_is_one_stat_for_each_operand_and_no_chmod() {
    let outcome = run_on(&mut host(), "chmod go-w plain run");
    assert_eq!(outcome.status, 0);
    assert!(asked(&outcome, "Chmod").is_empty());
    assert_eq!(asked(&outcome, "Stat").len(), 2);
}

#[test]
fn a_write_earlier_in_the_line_lands_before_its_chmod() {
    let mut host = host();
    let outcome = run_on(
        &mut host,
        "printf 'echo hi\\n' > new.sh; chmod +x new.sh; test -x new.sh && echo yes",
    );
    assert_eq!(String::from_utf8(outcome.stdout).unwrap(), "yes\n");
    assert_eq!(host.file("/work/new.sh"), Some(b"echo hi\n".as_slice()));
    assert_eq!(host.executable("/work/new.sh"), Some(true));
}

#[test]
fn a_directory_operand_succeeds_and_changes_nothing() {
    assert_eq!(
        out("chmod +x d; echo $?"),
        ("0\n".to_owned(), String::new(), 0)
    );
    assert_eq!(out("chmod 644 d && test -x d && echo yes").0, "yes\n");
}

// ---------------------------------------------------------------------------
// Misuse, refusals and unserved options
// ---------------------------------------------------------------------------

#[test]
fn each_misuse_prints_gnus_words_and_exits_1() {
    let table = [
        ("chmod", "chmod: missing operand\n"),
        ("chmod +x", "chmod: missing operand after ‘+x’\n"),
        ("chmod -x", "chmod: missing operand\n"),
        ("chmod abc plain", "chmod: invalid mode: ‘abc’\n"),
        ("chmod 8 plain", "chmod: invalid mode: ‘8’\n"),
        ("chmod u+7 plain", "chmod: invalid mode: ‘u+7’\n"),
        ("chmod u+x, plain", "chmod: invalid mode: ‘u+x,’\n"),
        ("chmod -z plain", "chmod: invalid option -- 'z'\n"),
        ("chmod --zz plain", "chmod: unrecognized option '--zz'\n"),
    ];
    for (line, message) in table {
        let (stdout, stderr, status) = out(line);
        assert_eq!(
            (stdout.as_str(), stderr, status),
            ("", format!("{message}{TRY}"), 1),
            "{line}"
        );
    }
}

#[test]
fn each_unserved_option_is_refused_by_its_spelling() {
    for option in [
        "-R",
        "--recursive",
        "-c",
        "--changes",
        "-v",
        "--verbose",
        "--reference=run",
        "--preserve-root",
        "--no-preserve-root",
    ] {
        let mut host = host();
        let outcome = run_on(&mut host, &format!("chmod {option} +x plain"));
        assert_eq!(
            (String::from_utf8(outcome.stderr).unwrap(), outcome.status),
            (format!("chmod: option '{option}' is not supported\n"), 1),
            "{option}"
        );
        assert_eq!(host.executable("/work/plain"), Some(false), "{option}");
    }
}

#[test]
fn a_missing_file_is_reported_and_f_silences_it_with_the_status_still_1() {
    let mut host = host();
    let outcome = run_on(&mut host, "chmod +x nope plain");
    assert_eq!(
        (String::from_utf8(outcome.stderr).unwrap(), outcome.status),
        (
            "chmod: cannot access 'nope': No such file or directory\n".to_owned(),
            1
        )
    );
    assert_eq!(host.executable("/work/plain"), Some(true));
    for silent in ["-f", "--silent", "--quiet"] {
        assert_eq!(
            out(&format!("chmod {silent} +x nope; echo $?")),
            ("1\n".to_owned(), String::new(), 0),
            "{silent}"
        );
    }
    assert_eq!(
        out("chmod go-w nope").1,
        "chmod: cannot access 'nope': No such file or directory\n"
    );
}

#[test]
fn a_host_that_keeps_no_bit_answers_operation_not_supported() {
    let mut host = host();
    host.keeps_no_bit = true;
    let outcome = run_on(&mut host, "chmod +x plain");
    assert_eq!(
        (String::from_utf8(outcome.stderr).unwrap(), outcome.status),
        (
            "chmod: changing permissions of 'plain': Operation not supported\n".to_owned(),
            1
        )
    );
}

// ---------------------------------------------------------------------------
// test -x and ls -F
// ---------------------------------------------------------------------------

#[test]
fn test_x_reads_the_bit_and_a_directory_stays_executable() {
    let line =
        "for p in plain run d nope; do test -x $p && echo \"$p yes\" || echo \"$p no\"; done";
    assert_eq!(out(line).0, "plain no\nrun yes\nd yes\nnope no\n");
    assert_eq!(out("[ -x run ] && [[ -x run ]] && echo both").0, "both\n");
    assert_eq!(
        out("chmod -x run; test -x run || echo cleared").0,
        "cleared\n"
    );
}

#[test]
fn ls_classify_marks_an_executable_and_ls_p_does_not() {
    assert_eq!(out("ls -F").0, "d/\nplain\nrun*\n");
    assert_eq!(out("ls --classify run plain").0, "plain\nrun*\n");
    assert_eq!(out("ls -p").0, "d/\nplain\nrun\n");
    assert_eq!(out("ls -lF run").0, "-rwxrwxrwx file      run*\n");
    assert_eq!(out("ls").0, "d\nplain\nrun\n");
}

#[test]
fn copy_carries_the_bit_and_move_keeps_it() {
    let mut host = host();
    let outcome = run_on(
        &mut host,
        "cp run copied && mv run moved && cp plain plain2",
    );
    assert_eq!(outcome.status, 0);
    assert_eq!(host.executable("/work/copied"), Some(true));
    assert_eq!(host.executable("/work/moved"), Some(true));
    assert_eq!(host.executable("/work/plain2"), Some(false));
}

#[test]
fn a_copy_onto_a_file_takes_its_body_and_keeps_its_bit() {
    let mut host = host();
    host.add_file("/work/d/s", b"new\n");
    let outcome = run_on(
        &mut host,
        "cp plain run && cp run plain && mkdir e && cp -r d e && chmod +x e/d/s && echo old > e/d/s && cp -r d e",
    );
    assert_eq!(
        outcome.status,
        0,
        "{:?}",
        String::from_utf8_lossy(&outcome.stderr)
    );
    assert_eq!(host.file("/work/run"), Some(b"echo plain\n".as_slice()));
    assert_eq!(host.executable("/work/run"), Some(true));
    assert_eq!(host.executable("/work/plain"), Some(false));
    assert_eq!(host.file("/work/e/d/s"), Some(b"new\n".as_slice()));
    assert_eq!(host.executable("/work/e/d/s"), Some(true));
}

#[test]
fn an_overwrite_and_an_append_keep_the_bit() {
    let mut host = host();
    let outcome = run_on(&mut host, "echo one > run; echo two >> run");
    assert_eq!(outcome.status, 0);
    assert_eq!(host.file("/work/run"), Some(b"one\ntwo\n".as_slice()));
    assert_eq!(host.executable("/work/run"), Some(true));
}

#[test]
fn chmod_is_named_a_builtin_at_no_path() {
    assert_eq!(out("type chmod").0, "chmod is a shell builtin\n");
    assert_eq!(out("which chmod").0, "");
}

#[test]
fn chmod_respects_the_shells_umask() {
    let mut mem = host();
    let outcome = run_on(&mut mem, "umask 0111; chmod +x plain");
    assert_eq!(outcome.status, 0);
    assert_eq!(mem.executable("/work/plain"), Some(false));

    let outcome = run_on(&mut mem, "umask 0111; chmod -x run");
    assert_eq!(outcome.status, 0);
    assert_eq!(mem.executable("/work/run"), Some(true));

    let outcome = run_on(&mut mem, "umask 0111; chmod u+x plain");
    assert_eq!(outcome.status, 0);
    assert_eq!(mem.executable("/work/plain"), Some(true));

    let mut mem = host();
    let outcome = run_on(&mut mem, "umask 0022; chmod +x plain");
    assert_eq!(outcome.status, 0);
    assert_eq!(mem.executable("/work/plain"), Some(true));
}
