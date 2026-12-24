//! Each diagnostic the machine prints carries the shell name it was started with, so a stored
//! script's errors begin with its path while a plain line's errors begin with `bash:`.
#![allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]

use shell::host::MemoryHost;

fn run_named(name: Option<&str>, source: &str, refuse_after: usize) -> String {
    let mut host = MemoryHost::new();
    host.add_dir("/work");
    host.add_file("/work/ro", b"fixed\n");
    host.refuse_write = Some(("/work/ro".to_owned(), refuse_after));
    host.refuse_program("blocked", 126, "Permission denied");
    let mut config = host.config();
    if let Some(shell_name) = name {
        config.name = shell_name.to_owned();
    }
    let outcome = host.run(source, config);
    String::from_utf8_lossy(&outcome.stderr).into_owned()
}

fn assert_all_lines_prefixed(stderr: &str, expected_prefix: &str, case: &str) {
    let lines: Vec<&str> = stderr.lines().collect();
    assert!(
        !lines.is_empty(),
        "{case}: expected diagnostic output, got empty stderr"
    );
    for line in lines {
        assert!(
            line.starts_with(expected_prefix),
            "{case}: expected prefix {expected_prefix:?}, got {line:?}"
        );
    }
}

#[test]
fn diagnostics_carry_the_configured_shell_name() {
    let cases = [
        ("unknown command", "\n\nnosuch\n", 0),
        ("path command not found", "/no/such/prog\n", 0),
        ("bad fd redirect", "echo hi >&3\n", 0),
        ("builtin error", "cd /nowhere\n", 0),
        ("test builtin error", "[ 1 -eq nope ]\n", 0),
        ("regex error", "p='['\n[[ a =~ $p ]]\n", 0),
        ("readonly assign", "readonly x=1\nx=2\n", 0),
        ("readonly read", "readonly x=1\nread x <<< hi\n", 0),
        ("unbound variable", "set -u\necho $missing\n", 0),
        ("param error", "echo ${missing:?boom}\n", 0),
        ("substring negative", "x=abc\necho ${x:0:-5}\n", 0),
        ("arithmetic error", "echo $((1 / 0))\n", 0),
        (
            "failglob error",
            "shopt -s failglob\necho /work/*.none\n",
            0,
        ),
        ("heredoc eof warning", "cat <<EOF\nhello", 0),
        ("refused redirect write", "echo hi > /work/ro\n", 0),
        (
            "refused end-of-run write",
            ": {fd}>/work/ro; echo hi >&$fd\n",
            1,
        ),
        ("refused host program", "blocked\n", 0),
        ("syntax error", "if true; then\n", 0),
        ("invalid identifier", "for 1bad in a; do :; done\n", 0),
        (
            "readonly function",
            "f() { :; }\ndeclare -rf f\nf() { :; }\n",
            0,
        ),
    ];

    for (label, source, refuse_after) in cases {
        let custom = run_named(Some("/work/s.sh"), source, refuse_after);
        assert_all_lines_prefixed(&custom, "/work/s.sh: ", label);

        let default = run_named(None, source, refuse_after);
        assert_all_lines_prefixed(&default, "bash: ", label);
    }
}
