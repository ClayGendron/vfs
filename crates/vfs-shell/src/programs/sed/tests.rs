//! Unit tests for the staged `sed` parser, compiler, and executor.

#![allow(
    clippy::unwrap_used,
    clippy::panic,
    clippy::indexing_slicing,
    clippy::arithmetic_side_effects
)]

use super::*;

const PEOPLE: &str = "name,age,city\nada,36,london\nalan,41,manchester\ngrace,85,new york\nlinus,28,helsinki\nmargaret,33,boston\n";
const NUMBERS: &str = "42\n7\n19\n7\n100\n3\n42\n8\n15\n7\n";
const LOG: &str = "INFO start\nERROR id=2 failed\nINFO id=3\nERROR id=4\n";

fn args(list: &[&str]) -> Vec<String> {
    list.iter().map(|arg| (*arg).to_owned()).collect()
}

fn sed_with(list: &[&str], stdin: &str, files: &[(&str, &str)]) -> SedOutput {
    let files: Files = files
        .iter()
        .map(|(name, text)| ((*name).to_owned(), Ok(text.as_bytes().to_vec())))
        .collect();
    run(&args(list), stdin.as_bytes(), &files)
}

fn sed(list: &[&str], stdin: &str) -> String {
    let output = sed_with(list, stdin, &[]);
    assert_eq!(
        output.stderr,
        b"",
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    String::from_utf8(output.stdout).unwrap()
}

fn error(list: &[&str]) -> (String, i32) {
    let output = sed_with(list, "", &[]);
    (String::from_utf8(output.stderr).unwrap(), output.status)
}

fn written(output: &SedOutput) -> Vec<(&str, &str)> {
    output
        .writes
        .iter()
        .map(|write| {
            (
                write.path.as_str(),
                std::str::from_utf8(&write.data).unwrap(),
            )
        })
        .collect()
}

#[test]
fn inputs_names_operands_stdin_and_read_targets() {
    let none = Files::new();
    let compiled = ParsedSed::parse(&args(&["p"]))
        .unwrap()
        .compile(&none, b"")
        .unwrap();
    assert_eq!(compiled.input_files(), ["-"]);
    let compiled = ParsedSed::parse(&args(&["-n", "1r extra\n2R more", "a", "-", "b"]))
        .unwrap()
        .compile(&none, b"")
        .unwrap();
    assert_eq!(compiled.input_files(), ["a", "-", "b", "extra", "more"]);
    let list = args(&["-f", "script.sed", "in.txt"]);
    let parsed = ParsedSed::parse(&list).unwrap();
    assert_eq!(parsed.script_files(), ["script.sed"]);
    let read = Files::from([("script.sed".to_owned(), Ok(b"1r extra\n".to_vec()))]);
    let compiled = parsed.compile(&read, b"").unwrap();
    assert_eq!(compiled.input_files(), ["in.txt", "extra"]);
    let refused = ParsedSed::parse(&args(&["s/a/b"]))
        .unwrap()
        .compile(&none, b"")
        .err()
        .unwrap();
    assert_eq!(
        refused.stderr,
        b"sed: -e expression #1, char 5: unterminated `s' command\n"
    );
    assert_eq!(refused.status, 1);
}

#[test]
fn script_errors_name_the_expression_and_character() {
    assert_eq!(
        error(&["k"]),
        (
            "sed: -e expression #1, char 1: unknown command: `k'\n".to_owned(),
            1
        )
    );
    assert_eq!(
        error(&["-e", "p", "-e", "s/x/y/q"]).0,
        "sed: -e expression #2, char 7: unknown option to `s'\n"
    );
    assert_eq!(
        error(&["/x/{p"]).0,
        "sed: -e expression #1, char 0: unmatched `{'\n"
    );
    assert_eq!(
        error(&["p}"]).0,
        "sed: -e expression #1, char 2: unexpected `}'\n"
    );
    assert_eq!(
        error(&["y/ab/c/"]).0,
        "sed: -e expression #1, char 7: strings for `y' command are different lengths\n"
    );
    assert_eq!(
        error(&["s/a/\\1/"]).0,
        "sed: -e expression #1, char 7: invalid reference \\1 on `s' command's RHS\n"
    );
    assert_eq!(
        error(&["0p"]).0,
        "sed: -e expression #1, char 2: invalid usage of line address 0\n"
    );
    assert_eq!(
        error(&["b nowhere"]).0,
        "sed: can't find label for jump to `nowhere'\n"
    );
    assert_eq!(error(&["s/\\(a\\)\\1/x/"]).1, 1);
    assert_eq!(error(&["-k", "p"]).1, 1);
    assert_eq!(error(&[]).1, 1);
}

#[test]
fn substitution_flags_and_occurrences() {
    assert_eq!(sed(&["s/-/+/2"], "a-b-c-d\n"), "a-b+c-d\n");
    assert_eq!(sed(&["s/-/+/2g"], "a-b-c-d\n"), "a-b+c+d\n");
    assert_eq!(sed(&["s/alpha/x/gI"], "Alpha ALPHA alpha\n"), "x x x\n");
    assert_eq!(sed(&["-n", "s/b/B/p"], "abc\nxyz\n"), "aBc\n");
    assert_eq!(
        sed(&["s/[a-z]*/<&>/g"], "hello world\n"),
        "<hello> <world>\n"
    );
    assert_eq!(sed(&["s/b*/X/g"], "abc\n"), "XaXcX\n");
    assert_eq!(sed(&["s/[0-9]/\\&&/"], "cost 5\n"), "cost &5\n");
    assert_eq!(sed(&["s|/usr|/opt|"], "/usr/bin\n"), "/opt/bin\n");
    assert_eq!(sed(&["s/,/\\n/g"], "a,b\n"), "a\nb\n");
    assert_eq!(sed(&["s/ /\\t/"], "a b\n"), "a\tb\n");
    assert_eq!(sed(&["s/\\t/<TAB>/"], "a\tb\n"), "a<TAB>b\n");
    assert_eq!(
        sed(
            &["s/^[[:space:]]*//;s/[[:space:]]*$//"],
            "  padded  \n\tx \n"
        ),
        "padded\nx\n"
    );
}

#[test]
fn groups_and_case_conversion() {
    assert_eq!(
        sed(&["s/\\(.*\\) \\(.*\\)/\\2, \\1/"], "john smith\n"),
        "smith, john\n"
    );
    assert_eq!(sed(&["-E", "s/(a+)(b)/\\2\\1/"], "aab\n"), "baa\n");
    assert_eq!(sed(&["s/\\w\\+/\\u&/g"], "hello world\n"), "Hello World\n");
    assert_eq!(sed(&["s/.*/\\U&/"], "hello\n"), "HELLO\n");
    assert_eq!(
        sed(&["-E", "s/(\\w+) (\\w+)/\\L\\1\\E \\2/"], "HELLO World\n"),
        "hello World\n"
    );
    assert_eq!(sed(&["s/.*/\\L\\u&/"], "hELLO\n"), "Hello\n");
    assert_eq!(sed(&["s/.*/\\u\\L&/"], "hELLO\n"), "hello\n");
    assert_eq!(sed(&["s/.*/\\l\\U&/"], "hello\n"), "HELLO\n");
    assert_eq!(
        sed(&["s/\\(x*\\)\\(.*\\)/\\u\\1\\2/"], "hello\n"),
        "Hello\n"
    );
    assert_eq!(sed(&["s/a+/X/g"], "a+b aab\n"), "Xb aab\n");
    assert_eq!(sed(&["s/a\\+/X/g"], "a+b aab\n"), "X+b Xb\n");
}

#[test]
fn empty_regex_reuses_the_last_one() {
    assert_eq!(sed(&["/foo/s//baz/g"], "foo bar foo\n"), "baz bar baz\n");
}

#[test]
fn addresses_ranges_and_steps() {
    assert_eq!(sed(&["-n", "1~2p"], NUMBERS), "42\n19\n100\n42\n15\n");
    assert_eq!(sed(&["-n", "0~3p"], NUMBERS), "19\n3\n15\n");
    assert_eq!(sed(&["-n", "0,/x/p"], "x\nx\ny\n"), "x\n");
    assert_eq!(sed(&["-n", "1,/x/p"], "x\nx\ny\n"), "x\nx\n");
    assert_eq!(sed(&["-n", "2,+1p"], NUMBERS), "7\n19\n");
    assert_eq!(sed(&["-n", "5,~4p"], NUMBERS), "100\n3\n42\n8\n");
    assert_eq!(
        sed(&["-n", "/ERROR/,/ERROR/p"], LOG),
        "ERROR id=2 failed\nINFO id=3\nERROR id=4\n"
    );
    assert_eq!(sed(&["-n", "3,1p"], NUMBERS), "19\n");
    assert_eq!(sed(&["-n", "/info/Ip"], LOG), "INFO start\nINFO id=3\n");
    assert_eq!(sed(&["-n", "\\,id=3,p"], LOG), "INFO id=3\n");
    assert_eq!(
        sed(&["-n", "/INFO/!p"], LOG),
        "ERROR id=2 failed\nERROR id=4\n"
    );
    assert_eq!(sed(&["-n", "$p"], NUMBERS), "7\n");
    assert_eq!(sed(&["2,4d"], "1\n2\n3\n4\n5\n"), "1\n5\n");
}

#[test]
fn blocks_labels_and_branches() {
    assert_eq!(
        sed(&["-n", "/ERROR/{s/ERROR //;p}"], LOG),
        "id=2 failed\nid=4\n"
    );
    assert_eq!(sed(&[":a;N;$!ba;s/\\n/,/g"], "1\n2\n3\n"), "1,2,3\n");
    assert_eq!(sed(&["s/x/y/;t;s/$/!/"], "x\nz\n"), "y\nz!\n");
    assert_eq!(sed(&["s/x/y/;T;s/$/!/"], "x\nz\n"), "y!\nz\n");
    assert_eq!(sed(&["-n", "2{p;p}"], "1\n2\n3\n"), "2\n2\n");
    assert_eq!(sed(&["$!{N};P;D"], "1\n2\n3\n"), "1\n2\n3\n");
}

#[test]
fn hold_space_and_multiline_commands() {
    assert_eq!(sed(&["-n", "1!G;h;$p"], "a\nb\nc\n"), "c\nb\na\n");
    assert_eq!(sed(&["N;s/\\n/+/"], "1\n2\n3\n4\n"), "1+2\n3+4\n");
    assert_eq!(sed(&["N;s/\\n/+/"], "1\n2\n3\n"), "1+2\n3\n");
    assert_eq!(sed(&["n;d"], "1\n2\n3\n"), "1\n3\n");
    assert_eq!(sed(&["$!N;P;D"], "1\n2\n3\n"), "1\n2\n3\n");
    assert_eq!(sed(&["x;G"], "a\nb\n"), "\na\na\nb\n");
    assert_eq!(sed(&["H;$!d;x"], "a\nb\n"), "\na\nb\n");
    assert_eq!(sed(&["z;s/^$/empty/"], "a\n"), "empty\n");
}

#[test]
fn text_commands() {
    assert_eq!(sed(&["1i\\top"], "a\nb\n"), "top\na\nb\n");
    assert_eq!(sed(&["1a after one"], "a\nb\n"), "a\nafter one\nb\n");
    assert_eq!(sed(&["2c replaced"], "a\nb\n"), "a\nreplaced\n");
    assert_eq!(sed(&["1,2c gone"], "a\nb\nc\n"), "gone\nc\n");
    assert_eq!(sed(&["a\\\n  two\\\nlines"], "x\n"), "x\n  two\nlines\n");
    assert_eq!(sed(&["-e", "a\\", "-e", "next"], "x\n"), "x\nnext\n");
    assert_eq!(sed(&["$a end"], "x"), "x\nend\n");
    assert_eq!(sed(&["1i\\  lead"], "x\n"), "  lead\nx\n");
}

#[test]
fn printing_commands() {
    assert_eq!(sed(&["-n", "/ERROR/="], LOG), "2\n4\n");
    assert_eq!(sed(&["1p"], "a\nb\n"), "a\na\nb\n");
    assert_eq!(sed(&["-n", "N;P"], "a\nb\n"), "a\n");
    assert_eq!(
        sed(&["-n", "l"], "a\tb\\\u{1}é\n"),
        "a\\tb\\\\\\001\\303\\251$\n"
    );
    let long = "x".repeat(100);
    assert_eq!(
        sed(&["-n", "l"], &format!("{long}\n")),
        format!("{}\\\n{}$\n", "x".repeat(69), "x".repeat(31))
    );
    assert_eq!(
        sed(&["-n", "l 0"], &format!("{long}\n")),
        format!("{long}$\n")
    );
    assert_eq!(sed(&["-n", "l 5"], "abcdefgh\n"), "abcd\\\nefgh$\n");
    assert_eq!(sed(&["y/abc/xyz/"], "aabbcc\n"), "xxyyzz\n");
    assert_eq!(sed(&["N;y/a\\nb/A B/"], "a\nb\n"), "A B\n");
}

#[test]
fn quitting() {
    assert_eq!(sed(&["2q"], "1\n2\n3\n"), "1\n2\n");
    assert_eq!(sed(&["2Q"], "1\n2\n3\n"), "1\n");
    let output = sed_with(&["q5"], "1\n2\n", &[]);
    assert_eq!((output.stdout, output.status), (b"1\n".to_vec(), 5));
    assert_eq!(sed_with(&["Q 3"], "1\n", &[]).status, 3);
    assert_eq!(sed(&["1{a after\nq}"], "1\n2\n"), "1\nafter\n");
}

#[test]
fn missing_trailing_newline_is_kept() {
    assert_eq!(sed(&["s/no/NO/"], "no newline"), "NO newline");
    assert_eq!(sed(&["p"], "a"), "a\na");
    let output = sed_with(&["", "one", "two"], "", &[("one", "a"), ("two", "b\n")]);
    assert_eq!(output.stdout, b"a\nb\n");
}

#[test]
fn null_data_separates_on_nul() {
    assert_eq!(sed(&["-z", "s/\\n/,/g"], "a\nb\n"), "a,b,");
    assert_eq!(sed(&["-z", "s/^/>/"], "a\0b\0"), ">a\0>b\0");
}

#[test]
fn files_streams_and_errors() {
    let files = [("a", "1\n2\n"), ("b", "3\n")];
    assert_eq!(sed_with(&["-n", "$=", "a", "b"], "", &files).stdout, b"3\n");
    assert_eq!(
        sed_with(&["-s", "-n", "$=", "a", "b"], "", &files).stdout,
        b"2\n1\n"
    );
    assert_eq!(
        sed_with(&["-s", "1F", "a", "b"], "", &files).stdout,
        b"a\n1\n2\nb\n3\n"
    );
    assert_eq!(
        sed_with(&["s/z/w/", "a", "-"], "z\n", &files).stdout,
        b"1\n2\nw\n"
    );
    let missing = sed_with(&["s/1/one/", "a", "gone"], "", &files);
    assert_eq!(missing.stdout, b"one\n2\n");
    assert_eq!(
        missing.stderr,
        b"sed: can't read gone: No such file or directory\n"
    );
    assert_eq!(missing.status, 2);
    let mut broken = Files::new();
    broken.insert("x".to_owned(), Err("Permission denied".to_owned()));
    let output = run(&args(&["p", "x"]), b"", &broken);
    assert_eq!(output.stderr, b"sed: can't read x: Permission denied\n");
    assert_eq!(output.status, 2);
}

#[test]
fn in_place_edits_each_file_separately() {
    let output = sed_with(&["-i", "1d;/boston/d", "p.csv"], "", &[("p.csv", PEOPLE)]);
    assert_eq!(output.stdout, b"");
    assert_eq!(
        written(&output),
        [(
            "p.csv",
            "ada,36,london\nalan,41,manchester\ngrace,85,new york\nlinus,28,helsinki\n"
        )]
    );
    let output = sed_with(
        &["-i", "1d", "one.md", "two.md"],
        "",
        &[
            ("one.md", "# alpha\nfirst\n"),
            ("two.md", "# beta\nsecond\n"),
        ],
    );
    assert_eq!(
        written(&output),
        [("one.md", "first\n"), ("two.md", "second\n")]
    );
    let output = sed_with(
        &["-i.bak", "s/alpha/ALPHA/g", "copy.md"],
        "",
        &[("copy.md", "# alpha\n")],
    );
    assert_eq!(
        written(&output),
        [("copy.md.bak", "# alpha\n"), ("copy.md", "# ALPHA\n")]
    );
    let output = sed_with(
        &["--in-place=old_*", "s/a/b/", "dir/f"],
        "",
        &[("dir/f", "a\n")],
    );
    assert_eq!(written(&output), [("dir/old_f", "a\n"), ("dir/f", "b\n")]);
}

#[test]
fn write_commands_fill_their_files() {
    let output = sed_with(&["-n", "s/ERROR/E/w errors.txt"], LOG, &[]);
    assert_eq!(output.stdout, b"");
    assert_eq!(
        written(&output),
        [("errors.txt", "E id=2 failed\nE id=4\n")]
    );
    let output = sed_with(&["-n", "/INFO/w info\n/never/w empty"], LOG, &[]);
    assert_eq!(
        written(&output),
        [("info", "INFO start\nINFO id=3\n"), ("empty", "")]
    );
    let output = sed_with(&["N;W first"], "a\nb\n", &[]);
    assert_eq!(written(&output), [("first", "a\n")]);
    assert_eq!(sed(&["-n", "w /dev/stdout"], "a\n"), "a\n");
}

#[test]
fn read_commands_queue_file_text() {
    let files = [("extra", "X\n"), ("lines", "L1\nL2\n")];
    assert_eq!(
        sed_with(&["1r extra"], "a\nb\n", &files).stdout,
        b"a\nX\nb\n"
    );
    assert_eq!(
        sed_with(&["R lines"], "a\nb\nc\n", &files).stdout,
        b"a\nL1\nb\nL2\nc\n"
    );
    assert_eq!(sed_with(&["r nothing"], "a\n", &files).stdout, b"a\n");
}

#[test]
fn options_and_script_sources() {
    assert_eq!(sed(&["-e", "s/a/b/", "-e", "s/b/c/"], "abc\n"), "cbc\n");
    assert_eq!(
        sed(&["--expression=s/a/b/", "--quiet", "-e", "p"], "a\n"),
        "b\n"
    );
    assert_eq!(sed(&["-nE", "s/(x)/[\\1]/p"], "x\ny\n"), "[x]\n");
    assert_eq!(sed(&["#n\np"], "a\n"), "a\n");
    assert_eq!(sed(&["p", "-n"], "a\n"), "a\n");
    assert_eq!(sed(&["--regexp-extended", "s/a{2}/X/"], "aaa\n"), "Xa\n");
    let output = sed_with(
        &["-f", "script.sed", "in"],
        "",
        &[
            ("script.sed", "s/alpha/A/\n/second/d\n"),
            ("in", "alpha\nsecond\n"),
        ],
    );
    assert_eq!(output.stdout, b"A\n");
    let output = sed_with(&["-f", "bad.sed"], "", &[("bad.sed", "p\nk\n")]);
    assert_eq!(
        output.stderr,
        b"sed: file bad.sed line 2: unknown command: `k'\n"
    );
    assert_eq!(
        sed_with(&["--version"], "", &[]).stdout,
        manuals::version("sed", manuals::DEFAULT_BRAND).into_bytes()
    );
}

#[test]
fn behaviour_checked_against_gnu_sed() {
    assert_eq!(sed(&["-n", "2,~2p"], "a\nb\nc\nd\ne\n"), "b\nc\nd\n");
    assert_eq!(sed(&["-n", "2,~0p"], "a\nb\nc\n"), "b\n");
    assert_eq!(sed(&["-n", "1,0p"], "a\nb\n"), "a\n");
    assert_eq!(sed(&["s/a\\{,2\\}/X/"], "aaa\n"), "Xa\n");
    assert_eq!(sed(&["-E", "s/a{,2}/X/"], "aaa\n"), "Xa\n");
    assert_eq!(sed(&["s/a\\x2a/X/"], "aa*\n"), "X*\n");
    assert_eq!(sed(&["#nfoo"], "a\n"), "");
    assert_eq!(sed(&["-e", "p", "-e", "#n"], "a\n"), "a\na\n");
    assert_eq!(sed(&["$a\\"], "a\n"), "a\n");
    assert_eq!(sed(&["a\\\n"], "a\n"), "a\n\n");
    assert_eq!(sed(&["c\\"], "a\n"), "");
    assert_eq!(sed(&["-n", "/x/{:a;N;ba}"], "a\n"), "");
    assert_eq!(sed(&["-z", "="], "a\0b\0"), concat!("1\0a\0", "2\0b\0"));
    assert_eq!(sed(&["-n", "l 1"], "ab\n"), "\\\na\\\nb$\n");
    assert_eq!(sed(&["s/a/b/ ; p"], "ab\n"), "bb\nbb\n");
    assert_eq!(sed(&["2!c X"], "1\n2\n3\n"), "X\n2\nX\n");
    assert_eq!(sed(&["s/x*/-/g"], "abc\n"), "-a-b-c-\n");
    assert_eq!(sed(&["s/b*/X/2"], "abc\n"), "aXc\n");
    assert_eq!(sed(&["s/x/y/;N;t;s/$/!/"], "1x\n2\n3\n"), "1y\n2!\n3\n");
    assert_eq!(
        error(&["1,p"]).0,
        "sed: -e expression #1, char 3: unexpected `,'\n"
    );
    assert_eq!(error(&["0~0p"]).1, 1);
    assert_eq!(error(&["b nowhere"]).1, 4);
    assert_eq!(error(&["-f", "gone.sed"]).1, 4);
    assert_eq!(error(&["-i", "p"]).1, 4);
    let output = sed_with(&["2s/x/y/;s//z/"], "a\n", &[]);
    assert_eq!(
        output.stderr,
        b"sed: -e expression #1, char 0: no previous regular expression\n"
    );
    assert_eq!(output.status, 1);
}

#[test]
fn unreadable_inputs_are_reported_when_reached() {
    let files = [("two", "b\n")];
    let output = sed_with(&["q", "-", "missing"], "a\n", &files);
    assert_eq!(
        (output.stdout, output.stderr, output.status),
        (b"a\n".to_vec(), Vec::new(), 0)
    );
    let output = sed_with(&["q5", "missing", "-"], "a\n", &files);
    assert_eq!(output.stdout, b"a\n");
    assert_eq!(output.status, 2);
    let output = sed_with(&["-n", "$p", "two", "missing"], "", &files);
    assert_eq!(output.stdout, b"b\n");
    assert_eq!(output.status, 2);
    let mut with_dir: Files = Files::new();
    with_dir.insert("two".to_owned(), Ok(b"b\n".to_vec()));
    with_dir.insert("d".to_owned(), Err("Is a directory".to_owned()));
    let output = run(&args(&["p", "two", "d", "two"]), b"", &with_dir);
    assert_eq!(output.stdout, b"b\nb\n");
    assert_eq!(output.stderr, b"sed: read error on d: Is a directory\n");
    assert_eq!(output.status, 4);
    let output = sed_with(&["-i", "p", "-"], "z\n", &[]);
    assert_eq!(
        output.stderr,
        b"sed: can't read -: No such file or directory\n"
    );
    assert_eq!(output.status, 2);
}

#[test]
fn separate_files_restart_ranges() {
    let files = [("three", "1\n2\n3\n")];
    assert_eq!(
        sed_with(&["-s", "-n", "2,4p", "three", "three"], "", &files).stdout,
        b"2\n3\n2\n3\n"
    );
    assert_eq!(
        sed_with(&["-s", "-n", "0,/1/p", "three", "three"], "", &files).stdout,
        b"1\n1\n"
    );
    assert_eq!(
        sed_with(&["-n", "0,/1/p", "three", "three"], "", &files).stdout,
        b"1\n"
    );
    assert_eq!(
        sed_with(&["-s", "N;s/\\n/+/", "three", "three"], "", &files).stdout,
        b"1+2\n3\n1+2\n3\n"
    );
}

#[test]
fn a_runaway_script_stops() {
    let output = sed_with(&[":a;ba"], "x\n", &[]);
    assert_eq!(output.status, 4);
    assert!(!output.stderr.is_empty());
}
