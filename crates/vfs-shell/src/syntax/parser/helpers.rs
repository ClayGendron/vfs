//! Parser token lookahead, quoting utilities, and diagnostic helpers.

use super::*;

// ---------------------------------------------------------------------------
// Internal helpers
// ---------------------------------------------------------------------------

pub(super) fn is_meta(byte: u8) -> bool {
    matches!(byte, b'\n' | b';' | b'&' | b'|' | b'(' | b')' | b'<' | b'>')
}

/// Whether `text` is a shell name: a letter or underscore, then word characters.
pub fn is_name(text: &str) -> bool {
    let mut chars = text.chars();
    match chars.next() {
        Some(first) if first.is_ascii_alphabetic() || first == '_' => {}
        _ => return false,
    }
    chars.all(|ch| ch.is_ascii_alphanumeric() || ch == '_')
}

pub(super) fn flush(literal: &mut Vec<u8>, parts: &mut Vec<WordPart>) {
    if literal.is_empty() {
        return;
    }
    let text = String::from_utf8_lossy(literal).into_owned();
    literal.clear();
    parts.push(WordPart::Literal(text));
}

pub(super) fn param_part(param: Param, span: Span) -> WordPart {
    WordPart::Param(Box::new(ParamExp {
        param,
        indirect: false,
        op: ParamOp::Plain,
        span,
    }))
}

pub(super) fn plain(param: Param, _start: u32, span: Span) -> ParamExp {
    ParamExp {
        param,
        indirect: false,
        op: ParamOp::Plain,
        span,
    }
}

pub(super) fn default_kind(byte: u8) -> DefaultKind {
    match byte {
        b'=' => DefaultKind::Assign,
        b'?' => DefaultKind::Error,
        b'+' => DefaultKind::Alternative,
        _ => DefaultKind::Use,
    }
}

/// A here-document delimiter with its quotes removed.
pub(super) fn delimiter_text(word: &Word) -> String {
    let mut out = String::new();
    for part in &word.parts {
        match part {
            WordPart::Literal(text) | WordPart::Single(text) | WordPart::AnsiC(text) => {
                out.push_str(text)
            }
            WordPart::Escaped(ch) => out.push(*ch),
            WordPart::Double(inner) => {
                for piece in inner {
                    if let WordPart::Literal(text) = piece {
                        out.push_str(text);
                    }
                }
            }
            WordPart::Param(expansion) => {
                out.push('$');
                if let Param::Named(name) = &expansion.param {
                    out.push_str(name);
                }
            }
            _ => {}
        }
    }
    out
}

pub(super) fn is_unary_test(op: &str) -> bool {
    matches!(
        op,
        "-a" | "-b"
            | "-c"
            | "-d"
            | "-e"
            | "-f"
            | "-g"
            | "-h"
            | "-k"
            | "-p"
            | "-r"
            | "-s"
            | "-t"
            | "-u"
            | "-w"
            | "-x"
            | "-G"
            | "-L"
            | "-N"
            | "-O"
            | "-S"
            | "-z"
            | "-n"
            | "-o"
            | "-v"
            | "-R"
    )
}

pub(super) fn is_binary_test(op: &str) -> bool {
    matches!(
        op,
        "==" | "="
            | "!="
            | "=~"
            | "-eq"
            | "-ne"
            | "-lt"
            | "-le"
            | "-gt"
            | "-ge"
            | "-ef"
            | "-nt"
            | "-ot"
    )
}

/// What `expect_reserved` names as wanted for `word`.
pub(super) fn reserved_expected(word: &str) -> &'static [&'static str] {
    match word {
        "then" => &["then"],
        "fi" => &["fi"],
        "do" => &["do"],
        "done" => &["done"],
        _ => &["}"],
    }
}
