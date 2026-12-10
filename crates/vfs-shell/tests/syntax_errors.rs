//! A line that does not parse names where it went wrong, what the failing rule wanted there,
//! and whether its text ended too soon.
#![allow(clippy::unwrap_used, clippy::panic, clippy::indexing_slicing)]

mod support;

use shell::syntax::{EXPECTED, ParseError, ParseLimits, SyntaxError, parse};

/// A malformed line and what its error names: line, column, offset, expected, incomplete.
type Row = (&'static str, u32, u32, u32, &'static [&'static str], bool);

fn syntax_error(source: &str) -> SyntaxError {
    match parse(source, &ParseLimits::default()) {
        Err(ParseError::Syntax(error)) => error,
        other => panic!("{source:?} gave {other:?}"),
    }
}

#[test]
fn each_malformed_line_names_its_place_what_was_expected_and_whether_it_ended_too_soon() {
    let table: &[Row] = &[
        ("echo hi\necho 'x", 2, 8, 15, &["'"], true),
        ("echo 'abc", 1, 10, 9, &["'"], true),
        ("echo \"x", 1, 8, 7, &["\""], true),
        ("echo $(ls", 1, 10, 9, &[")"], true),
        ("ls |", 1, 5, 4, &["<command>"], true),
        ("a && && b", 1, 6, 5, &["<command>"], false),
        ("echo )", 1, 6, 5, &["<end of command>"], false),
        ("if true; then echo", 1, 19, 18, &["fi"], true),
        ("while true; done", 1, 13, 12, &["do"], false),
    ];
    for (source, line, column, offset, expected, incomplete) in table {
        let error = syntax_error(source);
        assert_eq!(
            (
                error.at.line,
                error.at.column,
                error.at.offset,
                error.expected,
                error.incomplete
            ),
            (*line, *column, *offset, *expected, *incomplete),
            "{source:?}"
        );
    }
}

#[test]
fn every_syntax_error_in_the_corpus_names_an_expectation() {
    let limits = ParseLimits::default();
    let mut empty = Vec::new();
    for case in support::load_cases() {
        if let Err(ParseError::Syntax(error)) = parse(&case.source, &limits)
            && (error.expected.is_empty()
                || error.expected.iter().any(|want| !EXPECTED.contains(want)))
        {
            empty.push(case.name.clone());
        }
    }
    assert!(
        empty.is_empty(),
        "no expectation of the vocabulary: {empty:?}"
    );
}

#[test]
fn a_line_is_incomplete_exactly_where_bash_says_its_text_ended() {
    let limits = ParseLimits::default();
    let mut wrong = Vec::new();
    for case in support::load_cases() {
        if !case.name.starts_with("syntax-errors/") {
            continue;
        }
        let Err(ParseError::Syntax(error)) = parse(&case.source, &limits) else {
            continue;
        };
        let stderr = String::from_utf8_lossy(&case.record.stderr);
        let ended = stderr.contains("unexpected end of file") || stderr.contains("unexpected EOF");
        if error.incomplete != ended {
            wrong.push(format!("{}: incomplete {}", case.name, error.incomplete));
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
}

#[test]
fn a_here_document_inside_backquotes_is_a_refusal() {
    let source = "echo `cat <<E\nx\nE\n`";
    assert!(
        matches!(
            parse(source, &ParseLimits::default()),
            Err(ParseError::Refused(..))
        ),
        "{:?}",
        parse(source, &ParseLimits::default())
    );
}

#[test]
fn a_word_bash_takes_only_from_the_same_line_ends_at_the_newline_token() {
    let table: &[(&str, &[&str])] = &[
        ("echo >", &["<word>"]),
        ("cat <", &["<word>"]),
        ("cat <<<", &["<word>"]),
        ("cat <<", &["<word>"]),
        ("for", &["<name>"]),
        ("select", &["<name>"]),
        ("case", &["<word>"]),
        ("function", &["<name>"]),
    ];
    for (source, expected) in table {
        let error = syntax_error(source);
        let end = u32::try_from(source.len()).unwrap();
        assert_eq!(
            (
                error.message.as_str(),
                error.at.offset,
                error.expected,
                error.incomplete
            ),
            (
                "syntax error near unexpected token `newline'",
                end,
                *expected,
                false
            ),
            "{source:?}"
        );
    }
}

#[test]
fn syntax_parser_accepts_refused_words_and_machine_rejects_them() {
    let limits = ParseLimits::default();
    for source in [
        "exec ls",
        "if true; then eval echo hi; fi",
        "echo $(source script.sh)",
        "f() { trap 'echo x' EXIT; }",
    ] {
        assert!(
            parse(source, &limits).is_ok(),
            "syntax::parse should not enforce runtime policy on {source:?}"
        );
        let err = shell::machine::Machine::new(source, shell::machine::Config::default())
            .err()
            .unwrap_or_else(|| panic!("Machine::new must refuse {source:?}"));
        assert!(
            matches!(
                err,
                shell::machine::StartError::Parse(ParseError::Refused(..))
            ),
            "{source:?} gave {err:?}"
        );
    }
}
